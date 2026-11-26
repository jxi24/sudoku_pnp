"""Benchmark: solve and check times as the grid grows, and a sweep over the
fraction of blank squares. Results are filled in place, one puzzle at a time,
so a live chart (see live.py) can redraw them while the run is in progress."""
import contextlib
import math
import sys

import numpy as np

from . import puzzle as pz
from .stats import achieved_level, fmt_ci, fmt_median, median_ci
from .timing import fmt_time

SOLVE_COLORS = {"naive": "#3557c7", "smart": "#8a3fc4"}
CHECK_COLOR = "#1e8c5a"
BACKEND_STYLE = {"cpp": "-", "python": "--"}
LAYOUT = dict(left=0.11, right=0.97, top=0.88, bottom=0.10)  # fixed, so live redraws don't jump


def _new_rec():
    return {"solve": [], "censored": [], "steps": [], "deds": [], "restarts": [], "timeouts": 0,
            "skipped": False}


def empty_results(backends, solvers, sizes):
    names = [be.name for be in backends]
    return {
        "solve": {(n, s): {size: _new_rec() for size in sizes} for n in names for s in solvers},
        "check": {n: {size: [] for size in sizes} for n in names},
    }


def run_bench(backends, solvers, sizes, runs=10, blank=0.5, limit=2.0, min_time=0.02,
              seed=None, progress=True, skip_hopeless=True, results=None, lock=None,
              status=None, stop=None, after_each=None):
    """Every backend and solver gets the same puzzles.

    If a backend+solver gives up on every puzzle at one size, it is skipped at
    the larger sizes: it would only spend `limit` seconds per puzzle giving up.
    Checking is timed once per backend per puzzle (it doesn't depend on the solver).

    For live charts: pass `results` from empty_results() to have it filled in
    place, a `lock` held while writing, a `status(text)` callback, a `stop`
    threading.Event to end early, and/or `after_each()` called after each puzzle.
    """
    rng = np.random.default_rng(seed)
    lock = lock or contextlib.nullcontext()
    combos = [(be, s) for be in backends for s in solvers]
    if results is None:
        results = empty_results(backends, solvers, sizes)
    solve, check = results["solve"], results["check"]
    hopeless = set()
    total = len(sizes) * runs * len(combos)
    done = 0

    def say(text):
        if status:
            status(text)
        if progress:
            print(f"\r  {text:<70}", end="", file=sys.stderr, flush=True)

    for n in sizes:
        b = pz.box_size(n)
        with lock:
            for key in hopeless:
                solve[key][n]["skipped"] = True
        for run in range(runs):
            sol = pz.make_solution(b, rng)
            puz = pz.make_puzzle(sol, blank, rng)
            solved_grid = {}
            for be, s in combos:
                done += 1
                if stop is not None and stop.is_set():
                    return results
                if (be.name, s) in hopeless:
                    continue
                say(f"[{done}/{total}] {be.name} {s}: {n}×{n} puzzle {run + 1} of {runs}")
                r = be.time_solve(puz, b, limit=limit, min_time=min_time, solver=s)
                with lock:
                    rec = solve[(be.name, s)][n]
                    rec["solve"].append(r["seconds"])
                    rec["steps"].append(r["steps"])
                    rec["deds"].append(r["deductions"])
                    rec["restarts"].append(r["restarts"])
                    rec["censored"].append(r["status"] != "solved")
                    if r["status"] != "solved":
                        rec["timeouts"] += 1
                if r["status"] == "solved":
                    solved_grid[be.name] = r["grid"]
                if after_each:
                    after_each()
            for be in backends:
                grid = solved_grid.get(be.name, sol)
                t = be.time_check(grid, b, min_time=min_time)["seconds"]
                with lock:
                    check[be.name][n].append(t)
            if after_each:
                after_each()
        with lock:
            for key in solve:
                rec = solve[key][n]
                if skip_hopeless and rec["solve"] and rec["timeouts"] == len(rec["solve"]):
                    hopeless.add(key)
    say("Finished.")
    if progress:
        print("\r" + " " * 74 + "\r", end="", file=sys.stderr)
    return results


def solve_ci(rec):
    return median_ci(rec["solve"], rec["censored"])


def print_table(results, sizes, blank):
    cols = [("Backend", "<8"), ("Solver", "<7"), ("Grid", ">6"), ("Blanks", ">7"),
            ("Median solve", ">13"), ("CI", ">22"), ("Guesses", ">15"),
            ("Median check", ">13"), ("CI", ">20"), ("Solving is", ">15"), ("Gave up", ">9")]
    head = "".join(f"{name:{fmt}}" for name, fmt in cols)
    print(head)
    print("-" * len(head))
    levels = set()
    for (bname, solver), data in results["solve"].items():
        for n in sizes:
            d = data[n]
            grid, blanks = f"{n}×{n}", round(blank * n * n)
            cc = median_ci(results["check"][bname][n])
            check_cols = [fmt_time(cc["median"]), fmt_ci(cc, fmt_time)] if cc else ["", ""]
            if d["skipped"]:
                row = [bname, solver, grid, blanks, "not run", "", ""] + check_cols + ["", "skipped"]
            elif not d["solve"]:
                continue
            else:
                sc = solve_ci(d)
                levels.add(round(sc["level"], 4))
                ge = "≥" if sc["median_censored"] else ""
                ratio = f"{ge}{sc['median'] / cc['median']:,.0f}×" if cc else ""
                guesses = f"{ge}{float(np.median(d['steps'])):,.0f}"
                row = [bname, solver, grid, blanks, fmt_median(sc, fmt_time), fmt_ci(sc, fmt_time),
                       guesses] + check_cols + [ratio, f"{d['timeouts']}/{len(d['solve'])}"]
            print("".join(f"{str(v):{fmt}}" for v, (_, fmt) in zip(row, cols)))
    print()
    print_ci_note(levels)
    print("≥ marks a number that depends on a solve that gave up, so it's only a lower bound.")
    print("Solving is …×: how many times slower the median solve is than the median check.")
    print("skipped: gave up on every puzzle at a smaller size, so not run (use --no-skip to force).")
    print("Guesses (median): for the naive solver, every number tried; for the smart solver, only")
    print("the guesses it made when logic ran out.")


def print_ci_note(levels):
    if not levels:
        return
    shown = ", ".join(f"{lv:.1%}" for lv in sorted(levels))
    print("CI: distribution-free confidence interval for the median, from the sorted timings")
    print(f"    (no assumptions about their shape). Confidence actually reached: {shown}.")
    if min(levels) < 0.95:
        print("    Fewer than 6 puzzles can't reach 95%; use more runs for tighter, surer intervals.")


def _time_axis(ax):
    from matplotlib.ticker import FuncFormatter, LogLocator

    ax.set_yscale("log")
    ax.yaxis.set_major_locator(LogLocator(base=10))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _p: fmt_time(v)))
    ax.grid(True, which="major", color="#c9d3e0", lw=0.8)


def _err(ax, x, ci, color, top):
    """Vertical 95% CI bar; an open (lower-bound) top end gets an arrow up to `top`."""
    hi = top if ci["hi_censored"] else ci["hi"]
    ax.plot([x, x], [ci["lo"], hi], color=color, lw=1.6, alpha=0.75, solid_capstyle="butt")
    ax.plot([x], [ci["lo"]], marker="_", ms=10, mew=1.6, color=color, alpha=0.75)
    ax.plot([x], [hi], marker="^" if ci["hi_censored"] else "_", ms=7 if ci["hi_censored"] else 10,
            mew=1.6, color=color, alpha=0.75)


def draw_bench(ax, results, sizes, blank, limit=None, status=None):
    """Draw (or redraw) the benchmark chart on ax from results so far.
    Faint dots: individual puzzles. Points and lines: medians.
    Bars: 95% confidence intervals for the median."""
    ax.clear()
    many = len(results["solve"]) > 2
    lo = []
    top = (limit or 1.0) * 2.2
    levels = set()
    for (bname, solver), data in results["solve"].items():
        color, ls = SOLVE_COLORS.get(solver, "#3557c7"), BACKEND_STYLE.get(bname, "-")
        dx = 0.07 if solver == "smart" else -0.07 if len(results["solve"]) > 1 else 0.0
        idx, ys = [], []
        for k, n in enumerate(sizes):
            d = data[n]
            if not d["solve"]:
                continue
            ax.scatter([k + dx] * len(d["solve"]), d["solve"], s=14, color=color, alpha=0.22, lw=0)
            ci = solve_ci(d)
            levels.add(round(ci["level"], 4))
            if len(d["solve"]) > 1:
                _err(ax, k + dx, ci, color, top)
            idx.append(k + dx)
            ys.append(ci["median"])
            lo.append(min(d["solve"]))
            if ci["median_censored"]:
                ax.plot([k + dx], [ci["median"]], marker="^", ms=11, color=color, ls="none")
            if not many or bname == "cpp":
                tag = fmt_median(ci, fmt_time)
                off, ha = ((0, 10), "right") if solver == "naive" else ((10, -3), "left")
                if len(results["solve"]) == 1:
                    off, ha = (8, -3), "left"
                ax.annotate(tag, (k + dx, ci["median"]), textcoords="offset points", xytext=off,
                            ha=ha, fontsize=8.5, color=color)
        if idx:
            ax.plot(idx, ys, ls, marker="o", color=color, lw=2.5, label=f"Solving: {solver} ({bname})")
    for bname, data in results["check"].items():
        idx, ys = [], []
        for k, n in enumerate(sizes):
            if not data[n]:
                continue
            ci = median_ci(data[n])
            if len(data[n]) > 1:
                _err(ax, k, ci, CHECK_COLOR, top)
            idx.append(k)
            ys.append(ci["median"])
            lo.append(ci["lo"])
            if not many or bname == "cpp":
                ax.annotate(fmt_time(ci["median"]), (k, ci["median"]), textcoords="offset points",
                            xytext=(0, -16), ha="center", fontsize=8.5, color=CHECK_COLOR)
        if idx:
            ax.plot(idx, ys, BACKEND_STYLE.get(bname, "-"), marker="o", color=CHECK_COLOR, lw=2.5,
                    label=f"Checking ({bname})")
    _time_axis(ax)
    ax.set_xticks(list(range(len(sizes))), [f"{n}×{n}" for n in sizes])
    ax.set_xlim(-0.4, len(sizes) - 0.6)
    if lo:
        ax.set_ylim(min(lo) / 3, max(top * 1.4, ax.get_ylim()[1] if not limit else 0))
    if limit:
        ax.axhline(limit, color="#d9406b", ls=":", lw=1.2)
        ax.annotate(f"gives up at {fmt_time(limit)}", (len(sizes) - 0.6, limit), xytext=(-4, -11),
                    textcoords="offset points", ha="right", fontsize=8, color="#d9406b")
    ax.set_xlabel(f"Grid size ({blank:.0%} of squares blank)")
    ax.set_ylabel("Time per puzzle (log scale: each line is 10×)")
    lv = min(levels) if levels else 0.95
    title = "Cleverness pushes the wall back; checking stays cheap"
    sub = status or (f"Points: medians.  Bars: {lv:.1%} confidence intervals.  "
                     "▲ = includes give-ups, so only a lower bound")
    ax.set_title(f"{title}\n{sub}", fontsize=11)
    if ax.get_legend_handles_labels()[0]:
        ax.legend(loc="upper left", fontsize=9)


def plot(results, sizes, blank, path=None, show=True, limit=None):
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(9.5, 6))
    draw_bench(ax, results, sizes, blank, limit)
    fig.subplots_adjust(**LAYOUT)
    if path:
        fig.savefig(path, dpi=150)
        print(f"Chart saved to {path}")
    if show:
        plt.show()
    return fig


def write_csv(results, sizes, path):
    import csv

    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["backend", "solver", "grid", "run", "solve_seconds", "gave_up", "guesses",
                    "deductions", "restarts", "check_seconds"])
        for (bname, solver), data in results["solve"].items():
            for n in sizes:
                d = data[n]
                checks = results["check"][bname][n]
                rows = zip(d["solve"], d["censored"], d["steps"], d["deds"], d["restarts"])
                for k, (s, cen, st, dd, rr) in enumerate(rows):
                    c = f"{checks[k]:.9g}" if k < len(checks) else ""
                    w.writerow([bname, solver, n, k + 1, f"{s:.9g}", int(cen), st, dd, rr, c])
    print(f"Raw timings saved to {path}")


def sizes_ok(sizes):
    for n in sizes:
        b = math.isqrt(n)
        if b * b != n or not 2 <= b <= 7:
            raise SystemExit(f"Grid size {n} isn't supported. Use 4, 9, 16, 25, 36 or 49.")


def run_sweep(backend, solver, size, fractions, runs=5, limit=2.0, seed=None, progress=True,
              rows=None, lock=None, status=None, stop=None, after_each=None):
    """Solve time as the fraction of blank squares changes, at one grid size.
    `rows` (a list) is filled in place; see run_bench for the live-chart hooks."""
    rng = np.random.default_rng(seed)
    lock = lock or contextlib.nullcontext()
    b = pz.box_size(size)
    rows = [] if rows is None else rows
    for frac in fractions:
        row = {"blank": frac, "times": [], "censored": [], "gave_up": 0, "runs": runs,
               "median": None, "ci": None}
        with lock:
            rows.append(row)
        for run in range(runs):
            if stop is not None and stop.is_set():
                return rows
            text = f"{size}×{size}, {frac:.0%} blank: puzzle {run + 1} of {runs}"
            if status:
                status(text)
            if progress:
                print(f"\r  {text:<60}", end="", file=sys.stderr, flush=True)
            puz = pz.make_puzzle(pz.make_solution(b, rng), frac, rng)
            r = backend.time_solve(puz, b, limit=limit, min_time=0.005, solver=solver)
            with lock:
                row["times"].append(r["seconds"])
                row["censored"].append(r["status"] != "solved")
                row["gave_up"] += r["status"] != "solved"
                row["ci"] = median_ci(row["times"], row["censored"])
                row["median"] = row["ci"]["median"]
            if after_each:
                after_each()
    if status:
        status("Finished.")
    if progress:
        print("\r" + " " * 64 + "\r", end="", file=sys.stderr)
    return rows


def print_sweep(rows, size, solver, limit):
    print(f"{size}×{size}, {solver} solver (gives up after {limit:g} s)\n")
    print(f"{'Blank':>6}{'Median solve':>14}{'CI':>24}{'Gave up':>9}   ")
    levels = set()
    for r in rows:
        if not r["times"]:
            continue
        ci = r["ci"]
        levels.add(round(ci["level"], 4))
        bar = "█" * max(1, int(round(4 * (math.log10(max(ci["median"], 1e-7)) + 7))))
        print(f"{r['blank']:>6.0%}{fmt_median(ci, fmt_time):>14}{fmt_ci(ci, fmt_time):>24}"
              f"{r['gave_up']:>5}/{len(r['times']):<3}  {bar}")
    print()
    print_ci_note(levels)
    print("≥ marks a number that depends on a solve that gave up, so it's only a lower bound.")
    print("The bar shows the median on a log scale: every 4 blocks is 10× slower.")


def draw_sweep(ax, rows, size, solver, limit, fractions, status=None):
    from matplotlib.ticker import PercentFormatter

    ax.clear()
    color = SOLVE_COLORS[solver]
    done = [r for r in rows if r["times"]]
    top = limit * 2.2
    step = (fractions[1] - fractions[0]) if len(fractions) > 1 else 0.05
    xs, lows, highs, meds = [], [], [], []
    for r in done:
        ax.scatter([r["blank"]] * len(r["times"]), r["times"], color=color, alpha=0.25, s=18, lw=0)
        ci = r["ci"]
        xs.append(r["blank"])
        meds.append(ci["median"])
        lows.append(ci["lo"])
        highs.append(top if ci["hi_censored"] else ci["hi"])
        if ci["median_censored"]:
            ax.plot([r["blank"]], [ci["median"]], marker="^", ms=11, color=color, ls="none")
    if done:
        ax.fill_between(xs, lows, highs, color=color, alpha=0.13, lw=0,
                        label=f"{min(r['ci']['level'] for r in done):.1%} CI for the median")
        for x, r in zip(xs, done):
            if len(r["times"]) > 1:
                _err(ax, x, r["ci"], color, top)
        ax.plot(xs, meds, "-o", color=color, lw=2.5, label="Median")
    ax.axhline(limit, color="#d9406b", ls=":", lw=1.5, label=f"Gives up at {fmt_time(limit)}")
    _time_axis(ax)
    ax.xaxis.set_major_formatter(PercentFormatter(1.0))
    pad = (fractions[-1] - fractions[0]) * 0.04 if len(fractions) > 1 else step
    ax.set_xlim(fractions[0] - pad, fractions[-1] + pad)
    all_lo = [min(r["times"]) for r in done]
    ax.set_ylim(min(all_lo) / 3 if all_lo else 1e-6, top * 1.4)
    ax.set_xlabel("Fraction of squares left blank")
    ax.set_ylabel("Time to solve (log scale)")
    sub = status or ("Dots: puzzles.  Line: medians.  Band and bars: confidence intervals.  "
                     "▲ = only a lower bound")
    ax.set_title(f"Easy, then hard, then easy again: {size}×{size}, {solver} solver\n{sub}", fontsize=11)
    ax.legend(loc="upper left", fontsize=9)


def plot_sweep(rows, size, solver, limit, fractions, path=None, show=True):
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(9.5, 5.5))
    draw_sweep(ax, rows, size, solver, limit, fractions)
    fig.subplots_adjust(**LAYOUT)
    if path:
        fig.savefig(path, dpi=150)
        print(f"Chart saved to {path}")
    if show:
        plt.show()
    return fig
