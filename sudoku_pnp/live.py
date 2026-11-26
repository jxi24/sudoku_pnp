"""Live, updating charts.

The benchmark runs in a background thread and fills its results in place.
The main thread owns the matplotlib window and redraws a few times a second.
The C++ backend releases Python's global interpreter lock while it solves, so
the window stays responsive even during a long solve. (The Python backend
shares the lock, so its window updates a little less smoothly.)

`record_gif` does the same without a window: it redraws after every puzzle
and saves each redraw as a frame of an animated GIF.
"""
import threading

from .bench import LAYOUT

NON_INTERACTIVE = {"agg", "pdf", "ps", "svg", "cairo", "template", "pgf"}


def can_show():
    import matplotlib.pyplot as plt

    return plt.get_backend().lower() not in NON_INTERACTIVE


def show_live(draw, work, figsize=(9.5, 6), interval_ms=300, title="Sudoku benchmark",
              on_done=None, join_timeout=10.0):
    """Open a window and keep redrawing while `work` runs in a thread.

    draw(ax, status_or_None) redraws the chart from the shared results.
    work(lock=, status=, stop=) runs the benchmark, holding `lock` while writing.
    on_done(fig, error, stopped) runs on the main thread when work finishes.
    Closing the window stops the run after the current puzzle.
    Returns a dict with keys done, error, stopped.
    """
    import matplotlib.pyplot as plt

    lock = threading.Lock()
    stop = threading.Event()
    state = {"status": "Starting…", "done": False, "error": None, "finished": False}

    def set_status(text):
        state["status"] = text

    def target():
        try:
            work(lock=lock, status=set_status, stop=stop)
        except Exception as exc:  # shown in the window and re-raised by the caller
            state["error"] = exc
        finally:
            state["done"] = True

    fig, ax = plt.subplots(figsize=figsize)
    fig.subplots_adjust(**LAYOUT)
    try:
        fig.canvas.manager.set_window_title(title)
    except Exception:
        pass

    def tick():
        if state["finished"]:
            return
        done = state["done"]
        if state["error"] is not None:
            status = f"Stopped by an error: {state['error']}"
        elif done:
            status = None
        else:
            status = "Running: " + state["status"] + "   (close the window to stop)"
        with lock:
            draw(ax, status)
        fig.subplots_adjust(**LAYOUT)
        fig.canvas.draw_idle()
        if done:
            state["finished"] = True
            timer.stop()
            if on_done:
                on_done(fig, state["error"], stop.is_set())

    timer = fig.canvas.new_timer(interval=interval_ms)
    timer.add_callback(tick)
    fig.canvas.mpl_connect("close_event", lambda _e: stop.set())
    worker = threading.Thread(target=target, daemon=True)
    worker.start()
    timer.start()
    tick()
    plt.show()

    stop.set()
    if not state["done"]:
        print("\nWindow closed: finishing the current puzzle, then stopping…")
        worker.join(timeout=join_timeout)
    return {"done": state["done"], "error": state["error"], "stopped": not state["finished"]}


def record_gif(draw, work, path, figsize=(9.5, 6), fps=4, hold=3.0, dpi=90):
    """Run `work` in this thread, saving a GIF frame after every puzzle.

    work(status=, after_each=) runs the benchmark; after_each() is called
    after every puzzle. Returns the figure, showing the final chart.
    """
    import matplotlib.pyplot as plt
    from matplotlib.animation import PillowWriter

    fig, ax = plt.subplots(figsize=figsize)
    state = {"status": "Starting…"}
    writer = PillowWriter(fps=fps)
    frames = 0
    with writer.saving(fig, path, dpi=dpi):
        def frame():
            nonlocal frames
            draw(ax, "Running: " + state["status"])
            fig.subplots_adjust(**LAYOUT)
            writer.grab_frame()
            frames += 1

        frame()
        work(status=lambda t: state.__setitem__("status", t), after_each=frame)
        draw(ax, None)
        fig.subplots_adjust(**LAYOUT)
        for _ in range(max(1, int(hold * fps))):
            writer.grab_frame()
            frames += 1
    print(f"Saved {frames} frames to {path}")
    return fig
