"""Command line: sudoku-pnp {watch,bench,info,explain}."""
import argparse
import time

SIZE_CHOICES = [4, 9, 16, 25, 36, 49]


def _parser():
    p = argparse.ArgumentParser(
        prog="sudoku-pnp",
        description="A visual Sudoku solver and checker that explains the P vs NP problem.",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    w = sub.add_parser("watch", help="animate the solver, then the checker")
    w.add_argument("--size", type=int, choices=SIZE_CHOICES, default=9, help="grid side (default 9)")
    w.add_argument("--blank", type=float, default=0.5, help="fraction of squares left blank (default 0.5)")
    w.add_argument("--backend", choices=["auto", "cpp", "python"], default="auto")
    w.add_argument("--solver", choices=["naive", "smart"], default="naive",
                   help="naive: reading order, try every number; smart: logic first, guess when stuck")
    w.add_argument("--speed", type=int, default=3, help="speed level 0-9 (default 3)")
    w.add_argument("--seed", type=int, help="random seed for a repeatable puzzle")
    w.add_argument("--max-events", type=int, default=1_000_000, help="longest solve to animate")
    w.add_argument("--save", metavar="FILE.gif", help="record to a GIF instead of opening a window")
    w.add_argument("--fps", type=int, default=20)
    w.add_argument("--max-frames", type=int, default=900)

    b = sub.add_parser("bench", help="time many solves and checks at each grid size")
    b.add_argument("--sizes", type=int, nargs="+", default=[4, 9, 16, 25, 36, 49], metavar="N",
                   help="grid sides to test (default 4 9 16 25 36 49)")
    b.add_argument("--solver", choices=["naive", "smart", "both"], default="both")
    b.add_argument("--runs", type=int, default=10,
                   help="puzzles per size (default 10; at least 6 for 95%% confidence intervals)")
    b.add_argument("--blank", type=float, default=0.5)
    b.add_argument("--limit", type=float, default=2.0, help="give up on a solve after this many seconds")
    b.add_argument("--min-time", type=float, default=0.02,
                   help="repeat quick jobs until they total this many seconds, then average")
    b.add_argument("--backend", choices=["auto", "cpp", "python", "both"], default="auto")
    b.add_argument("--seed", type=int)
    b.add_argument("--no-skip", action="store_true",
                   help="run every size even after a solver gave up on every puzzle at a smaller one")
    b.add_argument("--plot", metavar="FILE.png", default="bench.png", help="where to save the chart")
    b.add_argument("--csv", metavar="FILE.csv", help="also save every individual timing")
    b.add_argument("--no-show", action="store_true", help="don't open a chart window")
    b.add_argument("--no-live", action="store_true",
                   help="draw the chart once at the end instead of updating it live")
    b.add_argument("--record", metavar="FILE.gif",
                   help="save the chart building up, puzzle by puzzle, as an animated GIF")

    sw = sub.add_parser("sweep", help="solve time vs. fraction of blank squares at one size")
    sw.add_argument("--size", type=int, choices=SIZE_CHOICES, default=25)
    sw.add_argument("--solver", choices=["naive", "smart"], default="smart")
    sw.add_argument("--backend", choices=["auto", "cpp", "python"], default="auto")
    sw.add_argument("--from", dest="lo", type=float, default=0.2, help="lowest blank fraction (default 0.2)")
    sw.add_argument("--to", dest="hi", type=float, default=0.9, help="highest blank fraction (default 0.9)")
    sw.add_argument("--step", type=float, default=0.05)
    sw.add_argument("--runs", type=int, default=6,
                    help="puzzles per blank fraction (default 6, the fewest that reach 95%% confidence)")
    sw.add_argument("--limit", type=float, default=2.0)
    sw.add_argument("--seed", type=int)
    sw.add_argument("--plot", metavar="FILE.png", default="sweep.png")
    sw.add_argument("--no-show", action="store_true", help="don't open a chart window")
    sw.add_argument("--no-live", action="store_true",
                    help="draw the chart once at the end instead of updating it live")
    sw.add_argument("--record", metavar="FILE.gif",
                    help="save the chart building up, puzzle by puzzle, as an animated GIF")

    sub.add_parser("info", help="show available backends and clock resolution")
    sub.add_parser("explain", help="print the plain-language explanation")
    return p


def main(argv=None):
    args = _parser().parse_args(argv)

    if args.cmd == "explain":
        from .explain import EXPLANATION
        print(EXPLANATION)
        return 0

    if args.cmd == "info":
        from .backends import available_backends, get_backend
        names = available_backends()
        print("Backends available:", ", ".join(names))
        if "cpp" not in names:
            print("  (C++ backend not built: install a C++17 compiler and run `pip install -e .`)")
        info = time.get_clock_info("perf_counter")
        print(f"Python perf_counter resolution: {info.resolution * 1e9:g} ns ({info.implementation})")
        if "cpp" in names:
            print(f"C++ steady_clock tick:          {get_backend('cpp').clock_resolution_ns():g} ns")
        return 0

    if args.cmd == "watch":
        if args.save:
            import matplotlib
            matplotlib.use("Agg")
        from .visual import Demo, run
        kw = dict(size=args.size, blank=args.blank, backend=args.backend, speed=args.speed,
                  seed=args.seed, max_events=args.max_events, solver=args.solver)
        if args.save:
            demo = Demo(interactive=False, **kw)
            frames = demo.save_gif(args.save, fps=args.fps, max_frames=args.max_frames)
            print(f"Saved {frames} frames to {args.save}")
        else:
            run(**kw)
        return 0

    if args.cmd == "sweep":
        return _sweep(args)

    if args.cmd == "bench":
        return _bench(args)
    return 1


def _mode(args):
    """'record', 'live' or 'static', choosing the matplotlib backend to match."""
    import matplotlib

    if args.record or args.no_show:
        matplotlib.use("Agg")
    if args.record:
        return "record"
    if args.no_show or args.no_live:
        return "static"
    from .live import can_show

    if not can_show():
        print("(No chart window available here, so the chart is drawn once at the end.)")
        return "static"
    return "live"


def _bench(args):
    from . import bench, live
    from .backends import available_backends, get_backend

    bench.sizes_ok(args.sizes)
    names = available_backends() if args.backend == "both" else [args.backend]
    backends = [get_backend(n) for n in names]
    solvers = ["naive", "smart"] if args.solver == "both" else [args.solver]
    print(f"Backends: {', '.join(be.name for be in backends)} | solvers: {', '.join(solvers)} | "
          f"sizes: {args.sizes} | {args.runs} runs each | {args.blank:.0%} blank | "
          f"give up after {args.limit:g} s\n")
    mode = _mode(args)
    results = bench.empty_results(backends, solvers, args.sizes)

    def work(**hooks):
        bench.run_bench(backends, solvers, args.sizes, args.runs, args.blank, args.limit,
                        args.min_time, args.seed, progress=(mode != "live"),
                        skip_hopeless=not args.no_skip, results=results, **hooks)

    def draw(ax, status):
        bench.draw_bench(ax, results, args.sizes, args.blank, args.limit, status)

    def report(fig=None):
        bench.print_table(results, args.sizes, args.blank)
        if args.csv:
            bench.write_csv(results, args.sizes, args.csv)
        if args.plot:
            if fig is None:
                fig = bench.plot(results, args.sizes, args.blank, show=False, limit=args.limit)
            fig.savefig(args.plot, dpi=150)
            print(f"Chart saved to {args.plot}")

    if mode == "record":
        report(live.record_gif(draw, work, args.record))
    elif mode == "live":
        print("A chart window will update as each puzzle finishes. Close it to stop early.\n")
        st = live.show_live(draw, work, title="Sudoku benchmark",
                            on_done=lambda fig, err, stopped: report(fig),
                            join_timeout=args.limit + 5)
        if st["stopped"]:
            print("Stopped early. Results so far:\n")
            report()
        if st["error"]:
            raise st["error"]
    else:
        work()
        report()
        if not args.no_show:
            bench.plot(results, args.sizes, args.blank, show=True, limit=args.limit)
    return 0


def _sweep(args):
    import numpy as np

    from . import bench, live
    from .backends import get_backend

    be = get_backend(args.backend)
    fracs = [round(float(f), 4) for f in np.arange(args.lo, args.hi + 1e-9, args.step)]
    mode = _mode(args)
    rows = []

    def work(**hooks):
        bench.run_sweep(be, args.solver, args.size, fracs, args.runs, args.limit, args.seed,
                        progress=(mode != "live"), rows=rows, **hooks)

    def draw(ax, status):
        bench.draw_sweep(ax, rows, args.size, args.solver, args.limit, fracs, status)

    def report(fig=None):
        bench.print_sweep(rows, args.size, args.solver, args.limit)
        if args.plot:
            if fig is None:
                fig = bench.plot_sweep(rows, args.size, args.solver, args.limit, fracs, show=False)
            fig.savefig(args.plot, dpi=150)
            print(f"Chart saved to {args.plot}")

    if mode == "record":
        report(live.record_gif(draw, work, args.record, figsize=(9.5, 5.5)))
    elif mode == "live":
        print("A chart window will update as each puzzle finishes. Close it to stop early.\n")
        st = live.show_live(draw, work, figsize=(9.5, 5.5), title="Sudoku sweep",
                            on_done=lambda fig, err, stopped: report(fig),
                            join_timeout=args.limit + 5)
        if st["stopped"]:
            print("Stopped early. Results so far:\n")
            report()
        if st["error"]:
            raise st["error"]
    else:
        work()
        report()
        if not args.no_show:
            bench.plot_sweep(rows, args.size, args.solver, args.limit, fracs, show=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
