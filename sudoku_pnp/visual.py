"""Animated solver and checker, drawn with matplotlib.

The backend (C++ or Python) records every step of the search up front;
this module just plays those steps back at the chosen speed.
"""
import math
import textwrap

import numpy as np
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from matplotlib.widgets import Button

from . import puzzle as pz
from .backends import get_backend
from .stats import median_ci
from .timing import fmt_time

REPEATS = 7  # repeat quick timings this many times to show run-to-run spread


def timed(measure, first=None):
    """Time something repeatedly and describe the result with its spread.

    measure() returns seconds. If the first measurement is quick (< 0.2 s),
    it's repeated REPEATS times in total and the median is reported with a
    confidence interval; slow ones are reported once. Returns (median, text).
    """
    times = [first if first is not None else measure()]
    if times[0] < 0.2:
        times += [measure() for _ in range(REPEATS - 1)]
    if len(times) == 1:
        return times[0], fmt_time(times[0])
    ci = median_ci(times)
    return ci["median"], (f"{fmt_time(ci['median'])} (repeat runs: {fmt_time(ci['lo'])}–"
                          f"{fmt_time(ci['hi'])}, {ci['level']:.0%} CI)")

SYM = "123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmn"  # up to 49×49
SPEEDS = [1, 2, 5, 15, 40, 120, 500, 3000, 25000, 200000]  # steps per second
SIZES = [4, 9, 16, 25]
WHY = {1: "row", 2: "column", 3: "box"}


def _rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


INK, PENCIL, BAD, TICK, RULE = "#1f2a44", "#3557c7", "#d9406b", "#1e8c5a", "#c9d3e0"
WHITE, PINK, GREEN, RED = _rgb("#ffffff"), _rgb("#fde3ea"), _rgb("#dcf3e7"), _rgb("#d9406b")
YELLOW = _rgb("#fff1b8")
UNIT = {2: "row", 3: "column", 4: "box"}


def plural(n, word):
    """plural(1, 'guess') -> '1 guess'; plural(3, 'guess') -> '3 guesses'."""
    if n == 1:
        return f"1 {word}"
    return f"{n:,} {word}" + ("es" if word.endswith("s") else "s")


def sym(v):
    return SYM[v - 1] if v else ""


class Demo:
    def __init__(self, size=9, blank=0.5, backend="auto", speed=3, seed=None,
                 interactive=True, max_events=1_000_000, solver="naive"):
        self.solver = solver
        self.backend = get_backend(backend)
        self.rng = np.random.default_rng(seed)
        self.blank = blank
        self.speed = max(0, min(len(SPEEDS) - 1, speed))
        self.max_events = max_events
        self.interactive = interactive

        # Layout in inches from the bottom edge. The window reserves 1.35 in at the
        # bottom for buttons; a recorded GIF has no buttons, so it drops that band.
        pad = 1.35 if interactive else 0.0
        height = 8.45 + pad
        self.fig = plt.figure(figsize=(8, height), facecolor="#eef2f6")
        y = lambda inches: (inches + pad) / height  # noqa: E731
        try:
            self.fig.canvas.manager.set_window_title("Sudoku and P vs NP")
        except Exception:
            pass
        self.ax = self.fig.add_axes([0.08, y(1.72), 0.84, 6.08 / height])
        self.title = self.fig.text(0.5, y(8.12), "", ha="center", va="center",
                                   fontsize=14, weight="bold", color=INK)
        self.caption = self.fig.text(0.08, y(1.53), "", va="top", fontsize=11, color=INK)
        self.tally = self.fig.text(0.08, y(0.80), "", va="top", fontsize=10, color=INK,
                                   family="monospace")
        self.fig.text(0.08, y(0.12), "Colours: yellow = guess   white = worked out or pencilled in   "
                      "pink = clash / dead end   green = checked OK   red = duplicate found",
                      fontsize=8, color="#5b6680")
        self.buttons = {}
        if interactive:
            self._make_buttons()
            self.fig.canvas.mpl_connect("key_press_event", self._on_key)
            self.timer = self.fig.canvas.new_timer(interval=33)
            self.timer.add_callback(self._tick)
            self.timer.start()
        self.new_puzzle(size)

    # ------------------------------------------------------------------ setup
    def new_puzzle(self, size=None):
        size = size or self.N
        self.b = pz.box_size(size)
        self.N = n = self.b * self.b
        self.solution = pz.make_solution(self.b, self.rng)
        self.puzzle = pz.make_puzzle(self.solution, self.blank, self.rng)
        self.grid = self.puzzle.copy()
        self.mode = "idle"
        self.playing = False
        self.events = None
        self.result = None
        self.pos = 0
        self.acc = 0.0
        self.solved = False
        self.guesses = self.backs = self.looks = self.deds = self.restarts = 0

        ax = self.ax
        ax.clear()
        ax.set_xlim(0, n)
        ax.set_ylim(n, 0)
        ax.set_aspect("equal")
        ax.axis("off")
        self.bg = np.ones((n, n, 3))
        self.im = ax.imshow(self.bg, extent=(0, n, n, 0), interpolation="nearest", zorder=0)
        for k in range(n + 1):
            thick = k % self.b == 0
            kw = dict(color=INK if thick else RULE, lw=2.6 if thick else 0.6,
                      zorder=2 if thick else 1, clip_on=False, solid_capstyle="projecting")
            ax.plot([0, n], [k, k], **kw)
            ax.plot([k, k], [0, n], **kw)
        fs = 250 / n
        self.texts = []
        for i in range(n * n):
            r, c = divmod(i, n)
            v = int(self.grid.flat[i])
            self.texts.append(ax.text(c + 0.5, r + 0.54, sym(v), ha="center", va="center",
                                      fontsize=fs, color=INK if v else PENCIL,
                                      weight="bold" if v else "normal", zorder=3))
        self.cursor = Rectangle((0, 0), 1, 1, fill=False, ec=PENCIL, lw=2.5, zorder=4, visible=False)
        ax.add_patch(self.cursor)
        self.title.set_text(f"{n}×{n} Sudoku: checking is easy, solving is hard ({self.solver} solver)")
        blanks = int((self.puzzle == 0).sum())
        digits = blanks * math.log10(n)
        self._cap = (f"A fresh {n}×{n} puzzle with {blanks} blank squares (bold = clues). "
                     f"Filling them every possible way gives about 10^{digits:.0f} combinations; "
                     f"a full check is always {n * n:,} looks. Press Solve (or space).")
        self._render()

    def _restyle_texts(self):
        for i, t in enumerate(self.texts):
            given = bool(self.puzzle.flat[i])
            t.set_color(INK if given else PENCIL)
            t.set_weight("bold" if given else "normal")

    def _show_grid(self):
        for i, t in enumerate(self.texts):
            t.set_text(sym(int(self.grid.flat[i])))
        self._restyle_texts()
        self.bg[:] = 1.0

    # ---------------------------------------------------------------- actions
    def start_solve(self):
        if self.solved or self.mode == "solving":
            return
        res = self.backend.solve_trace(self.puzzle, self.b, self.max_events, self.solver)
        self.result, self.events, self.pos = res, res["events"], 0
        self.mode = "solving"
        self.guesses = self.backs = self.deds = self.restarts = 0
        self.bg[:] = 1.0

    def start_check(self):
        if self.mode == "solving":
            return
        if (self.grid == 0).any():
            self._cap = "There are still blank squares. Solve the puzzle first (or press Skip)."
            return
        res = self.backend.check_trace(self.grid, self.b)
        self.result, self.events, self.pos = res, res["events"], 0
        self.mode = "checking"
        self.looks = 0
        self.bg[:] = 1.0
        self._restyle_texts()

    def toggle(self):
        if self.playing:
            self.playing = False
        else:
            if self.events is None:
                if not self.solved:
                    self.start_solve()
                else:
                    self.start_check()
            if self.events is not None:
                self.playing, self.acc = True, 1.0
        self._render()

    def check(self):
        self.playing = False
        self.events = None
        self.mode = "idle"
        self.start_check()
        if self.events is not None:
            self.playing, self.acc = True, 1.0
        self._render()

    def step(self):
        self.playing = False
        if self.events is None and not self.solved:
            self.start_solve()
        if self.events is not None:
            self._process(1)
        self._render()

    def skip(self):
        if self.solved:
            return
        self.playing, self.events, self.mode = False, None, "idle"
        self.cursor.set_visible(False)
        res = self.backend.time_solve(self.puzzle, self.b, limit=15, solver=self.solver)
        self.guesses, self.backs = res["steps"], res["backtracks"]
        self.deds, self.restarts = res["deductions"], res["restarts"]
        if res["status"] == "solved":
            self.grid = np.asarray(res["grid"]).reshape(self.N, self.N).copy()
            self.solved = True
            self._show_grid()
            extra = (f", {plural(res['deductions'], 'deduction')} and {plural(res['restarts'], 'restart')}"
                     if self.solver == "smart" else "")
            _, took = timed(lambda: self.backend.time_solve(self.puzzle, self.b, limit=15,
                                                            solver=self.solver)["seconds"],
                            first=res["seconds"])
            self._cap = (f"Done in {took} with no animation "
                         f"({self.backend.name} backend, {self.solver} solver): {plural(res['steps'], 'guess')}, "
                         f"{plural(res['backtracks'], 'dead end')}{extra}. Now press Check.")
        else:
            self._cap = (f"The solver gave up after 15 seconds and {res['steps']:,} guesses. "
                         "That's the explosion in action. Try fewer blanks, a smaller grid"
                         + (", or the smart solver (press x)." if self.solver == "naive" else ", or many more blanks."))
        self._render()

    def mistake(self):
        if (self.grid == 0).any():
            self._cap = "Solve the puzzle first, then sneak in a mistake."
            self._render()
            return
        self.playing, self.events, self.mode = False, None, "idle"
        self.cursor.set_visible(False)
        n = self.N
        r = int(self.rng.integers(n))
        a, c = (int(x) for x in self.rng.choice(n, size=2, replace=False))
        g = self.grid
        g[r, a], g[r, c] = g[r, c], g[r, a]
        self._show_grid()
        for col in (a, c):
            self.texts[r * n + col].set_weight("normal")
            self.texts[r * n + col].set_color(PENCIL)
        self._cap = (f"Two squares in row {r + 1} were quietly swapped. The row still looks fine. "
                     "Will the checker notice? Press Check.")
        self._render()

    def change_speed(self, delta):
        self.speed = max(0, min(len(SPEEDS) - 1, self.speed + delta))
        self._render()

    def toggle_solver(self):
        self.solver = "smart" if self.solver == "naive" else "naive"
        self.playing, self.events, self.mode = False, None, "idle"
        self.solved = False
        self.grid = self.puzzle.copy()
        self.guesses = self.backs = self.looks = self.deds = self.restarts = 0
        self.cursor.set_visible(False)
        self._show_grid()
        self.title.set_text(f"{self.N}×{self.N} Sudoku: checking is easy, solving is hard ({self.solver} solver)")
        if self.solver == "smart":
            self._cap = ("Smart solver: it reasons like a person first (only number that fits, only place "
                         "for a number) and only guesses when stuck, in the most troublesome square. "
                         "Press Solve.")
        else:
            self._cap = ("Naive solver: square by square in reading order, try 1, 2, 3… and back up "
                         "on a dead end. Press Solve.")
        self._render()

    def cycle_size(self):
        i = SIZES.index(self.N) if self.N in SIZES else 0
        self.new_puzzle(SIZES[(i + 1) % len(SIZES)])

    # ------------------------------------------------------------- playback
    def _process(self, count):
        if self.events is None:
            return
        end = min(self.pos + count, len(self.events))
        if end > self.pos:
            chunk = self.events[self.pos:end].tolist()
            apply = self._apply_solve if self.mode == "solving" else self._apply_check
            for ev in chunk:
                apply(ev)
            self.pos = end
            self._caption_for(chunk[-1])
        if self.pos >= len(self.events):
            self._finish()

    def _apply_solve(self, ev):
        kind, i, v, _why, _left = ev
        r, c = divmod(i, self.N)
        t = self.texts[i]
        smart = self.solver == "smart"
        if not smart:
            if kind == 0:
                self.guesses += 1
                t.set_text(sym(v)); t.set_color(PENCIL); self.bg[r, c] = WHITE
            elif kind == 1:
                self.guesses += 1
                t.set_text(sym(v)); t.set_color(BAD); self.bg[r, c] = PINK
            else:
                self.backs += 1
                t.set_text(""); self.bg[r, c] = PINK
        else:
            if kind == 0:  # guess
                self.guesses += 1
                t.set_text(sym(v)); t.set_color(PENCIL); self.bg[r, c] = YELLOW
            elif kind == 3:  # deduction
                self.deds += 1
                t.set_text(sym(v)); t.set_color(PENCIL); self.bg[r, c] = WHITE
            elif kind == 2:  # erase while undoing
                t.set_text(""); self.bg[r, c] = WHITE
            elif kind == 4:  # contradiction
                self.bg[r, c] = PINK
            elif kind == 5:  # dead end
                self.backs += 1
                self.bg[r, c] = PINK
            elif kind == 6:  # restart
                self.restarts += 1
                self.bg[:] = 1.0
        if kind != 6:
            self.cursor.set_xy((c, r))
            self.cursor.set_edgecolor(PENCIL)
            self.cursor.set_visible(True)

    def _apply_check(self, ev):
        kind, i, _v, other, _where = ev
        n = self.N
        r, c = divmod(i, n)
        self.looks += 1
        if kind == 0:
            self.bg[r, c] = GREEN
            self.cursor.set_xy((c, r))
            self.cursor.set_edgecolor(TICK)
            self.cursor.set_visible(True)
        elif kind == 1:
            for j in (i, other):
                self.bg[j // n, j % n] = RED
                self.texts[j].set_color("white")
            self.cursor.set_visible(False)
        else:
            self.bg[r, c] = PINK
            self.cursor.set_visible(False)

    def _caption_for(self, ev):
        kind, i, v, x, where = ev
        r, c = divmod(i, self.N)
        at = f"Row {r + 1}, column {c + 1}"
        s = sym(v)
        if self.mode == "solving" and self.solver == "smart":
            if kind == 0:
                opts = x // 4
                self._cap = (f"{at}: no logic left, so guess. This square has {opts} options and the "
                             f"most trouble around it. Try {s}.")
            elif kind == 3:
                if x == 1:
                    self._cap = f"{at}: {s} is the only number that fits here."
                else:
                    self._cap = f"{at}: this is the only place in its {UNIT[x]} where a {s} can go."
            elif kind == 4:
                if x == 1:
                    self._cap = f"{at}: no number fits here any more, so the last guess was wrong."
                else:
                    self._cap = f"There’s nowhere left in this {UNIT[x]} for a {s}, so the last guess was wrong."
            elif kind == 2:
                self._cap = "Undoing everything that followed the wrong guess."
            elif kind == 5:
                self._cap = f"{at}: every option here failed. Undo, and change an earlier guess."
            elif kind == 6:
                self._cap = (f"Restart #{v}: too many dead ends, which usually means a bad early guess. "
                             "Wipe every guess and start again, choosing differently and avoiding "
                             "the rows, columns and boxes that caused trouble.")
        elif self.mode == "solving":
            if kind == 0:
                self._cap = f"{at}: {s} fits, for now. Move on. ({where} blanks left)"
            elif kind == 1:
                self._cap = f"{at}: {s} won’t work, there’s already a {s} in that {WHY[x]}. Try the next one."
            else:
                self._cap = f"{at}: nothing fits here! An earlier guess must be wrong. Erase, step back, and change it."
        else:
            if kind == 0:
                self._cap = (f"{at}: {s}. Has its row, column or box already had a {s}? "
                             "No. Tick it off in all three tallies and move on.")
            elif kind == 1:
                self._cap = (f"Caught it! {at} has a {s}, but its {WHY[where]} already had one. "
                             f"Not a valid answer, found after only {self.looks:,} looks.")
            else:
                self._cap = f"{at} is empty, so this isn’t a finished answer."

    def _finish(self):
        mode = self.mode
        self.playing, self.events, self.mode = False, None, "idle"
        self.cursor.set_visible(False)
        res = self.result
        if mode == "solving":
            if res["status"] == "solved":
                self.solved = True
                self.grid = np.asarray(res["grid"]).reshape(self.N, self.N).copy()
                self._show_grid()
                _, took = timed(lambda: self.backend.time_solve(self.puzzle, self.b, limit=30,
                                                                solver=self.solver)["seconds"])
                extra = f", {plural(self.deds, 'deduction')}" if self.solver == "smart" else ""
                self._cap = (f"Solved! {plural(self.guesses, 'guess')}, {plural(self.backs, 'dead end')}{extra}. "
                             f"Without the animation the {self.backend.name} backend does the same "
                             f"work in {took}. Now press Check.")
            elif res["status"] == "truncated":
                self._cap = (f"The animation stopped after {self.max_events:,} steps: too many to "
                             "watch. Press Skip to let it run flat out, or try fewer blanks.")
            else:
                self._cap = "This puzzle has no solution."
        elif mode == "checking" and res["ok"]:
            _, took = timed(lambda: self.backend.time_check(self.grid, self.b)["seconds"])
            self._cap = (f"Every row, column and box checks out: a valid answer. One pass, one look "
                         f"per square: {self.looks:,} looks, versus {self.guesses:,} guesses to solve "
                         f"it. Without animation the check takes {took}.")

    def _render(self):
        self.im.set_data(self.bg)
        self.caption.set_text(textwrap.fill(self._cap, 92))
        self.tally.set_text(
            f"Solver guesses: {self.guesses:>12,}   dead ends: {self.backs:,}"
            + (f"   deductions: {self.deds:,}   restarts: {self.restarts:,}" if self.solver == "smart" else "")
            + "\n"
            f"Checker looks:  {self.looks:>12,}   (a full check is {self.N * self.N:,})\n"
            f"Backend: {self.backend.name:<7} Solver: {self.solver:<6} Speed: {SPEEDS[self.speed]:,} steps/sec"
        )
        if self.interactive:
            label = "Pause" if self.playing else ("Resume" if self.events is not None else
                                                  ("Check" if self.solved else "Solve"))
            self.buttons["play"].label.set_text(label)
            self.fig.canvas.draw_idle()

    def _tick(self):
        if not self.playing:
            return
        self.acc += SPEEDS[self.speed] * 0.033
        count = int(self.acc)
        self.acc -= count
        if count:
            self._process(count)
            self._render()

    # --------------------------------------------------------------- controls
    def _make_buttons(self):
        rows = [
            [("New", "new", lambda: self.new_puzzle()), ("Size", "size", self.cycle_size),
             ("Solve", "play", self.toggle), ("Step", "step", self.step),
             ("Skip to answer", "skip", self.skip)],
            [("Check", "check", self.check), ("Sneak in a mistake", "mistake", self.mistake),
             ("Naive / smart", "solver", self.toggle_solver),
             ("Slower", "slower", lambda: self.change_speed(-1)),
             ("Faster", "faster", lambda: self.change_speed(1))],
        ]
        for y, row in zip((0.085, 0.025), rows):
            w = 0.84 / len(row)
            for k, (label, key, fn) in enumerate(row):
                bax = self.fig.add_axes([0.08 + k * w + 0.005, y, w - 0.01, 0.05])
                btn = Button(bax, label, color="white", hovercolor="#e2e9fb")
                btn.label.set_fontsize(9)
                btn.on_clicked(lambda _e, fn=fn: fn())
                self.buttons[key] = btn

    def _on_key(self, e):
        actions = {
            " ": self.toggle, "right": self.step, "up": lambda: self.change_speed(1),
            "+": lambda: self.change_speed(1), "down": lambda: self.change_speed(-1),
            "-": lambda: self.change_speed(-1), "n": lambda: self.new_puzzle(), "s": self.skip,
            "c": self.check, "m": self.mistake, "z": self.cycle_size, "x": self.toggle_solver,
        }
        if e.key in actions:
            actions[e.key]()

    # -------------------------------------------------------------- recording
    def save_gif(self, path, fps=20, max_frames=900, pause=1.5):
        """Record solve-then-check to an animated GIF (no window needed)."""
        from matplotlib.animation import PillowWriter

        writer = PillowWriter(fps=fps)
        dt = 1 / fps
        hold = int(pause * fps)
        phase = "solve"
        self.start_solve()
        self.playing = True
        frames = 0
        with writer.saving(self.fig, path, dpi=90):
            while frames < max_frames:
                if self.playing:
                    self.acc += SPEEDS[self.speed] * dt
                    count = int(self.acc)
                    self.acc -= count
                    if count:
                        self._process(count)
                self._render()
                writer.grab_frame()
                frames += 1
                if not self.playing:
                    hold -= 1
                    if hold > 0:
                        continue
                    if phase == "solve" and self.solved:
                        phase = "check"
                        hold = int(pause * fps * 2)
                        self.start_check()
                        self.playing = True
                    else:
                        break
        return frames


def run(**kwargs):
    demo = Demo(**kwargs)
    plt.show()
    return demo
