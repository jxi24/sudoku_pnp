"""Timing helpers.

Python's time.perf_counter_ns() has nanosecond resolution on Linux and macOS
(and ~100 ns on Windows), unlike a browser clock, which is deliberately rounded.
Even so, a single call can be shorter than the clock's overhead, so quick jobs
are repeated in doubling batches until the batch takes at least `min_time`.
"""
import time


def measure(fn, min_time=0.02):
    """Return (seconds_per_call, repeats) for calling fn() repeatedly."""
    min_ns = int(min_time * 1e9)
    reps = 1
    while True:
        t0 = time.perf_counter_ns()
        for _ in range(reps):
            fn()
        elapsed = time.perf_counter_ns() - t0
        if elapsed >= min_ns or reps >= 1 << 30:
            return elapsed / reps / 1e9, reps
        reps *= 2


def fmt_time(seconds):
    """Human-friendly duration: ns, µs, ms or s."""
    if seconds < 1e-6:
        return f"{seconds * 1e9:.0f} ns"
    if seconds < 1e-3:
        us = seconds * 1e6
        return f"{us:.1f} µs" if us < 10 else f"{us:.0f} µs"
    if seconds < 1:
        ms = seconds * 1e3
        return f"{ms:.2f} ms" if ms < 10 else f"{ms:.1f} ms" if ms < 100 else f"{ms:.0f} ms"
    return f"{seconds:.2f} s"
