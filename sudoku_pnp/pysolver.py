"""Pure-Python backend. Same algorithm, same step counts and same return
values as the C++ backend, so the two can be compared directly.

Why not NumPy for the solver? Depth-first search is a chain of decisions where
each guess depends on the one before, so there is nothing to vectorise; NumPy
calls on single numbers are slower than plain Python ints. Checking, on the
other hand, looks at every row, column and box independently, so `check` and
`time_check` here use a vectorised NumPy check. (`check_trace` walks the same
single pass as the C++ checker, one square at a time, for the animation.)
"""
import time

import numpy as np

from .pysmart import Smart
from .timing import measure

SOLVERS = ("naive", "smart")


def _check_solver(solver):
    if solver not in SOLVERS:
        raise ValueError("solver must be 'naive' or 'smart'")


def _solve_smart(g, b, deadline_ns=None):
    S = Smart(b, deadline_ns=deadline_ns)
    status = S.solve(g)
    g[:] = S.g
    return status, S.steps, S.backs, S.deductions, S.restarts


def _flat(grid, b):
    n = b * b
    a = np.asarray(grid)
    if a.size != n * n:
        raise ValueError("grid must contain N*N cells")
    g = [int(v) for v in a.ravel()]
    if min(g) < 0 or max(g) > n:
        raise ValueError("cell value out of range")
    return g


def _prepare(g, b):
    n = b * b
    rows, cols, boxes, empties = [0] * n, [0] * n, [0] * n, []
    for i, v in enumerate(g):
        r, c = divmod(i, n)
        x = (r // b) * b + c // b
        if v:
            bit = 1 << v
            if (rows[r] | cols[c] | boxes[x]) & bit:
                return None
            rows[r] |= bit
            cols[c] |= bit
            boxes[x] |= bit
        else:
            empties.append((i, r, c, x))
    return rows, cols, boxes, empties


def _solve(g, b, deadline_ns=None):
    """Depth-first search, in place on list g. Returns (status, steps, backtracks)."""
    prep = _prepare(g, b)
    if prep is None:
        return "invalid", 0, 0
    rows, cols, boxes, E = prep
    n = b * b
    M = len(E)
    k = steps = backs = it = 0
    clock = time.perf_counter_ns
    while 0 <= k < M:
        i, r, c, x = E[k]
        v = g[i]
        if v:
            bit = 1 << v
            rows[r] ^= bit
            cols[c] ^= bit
            boxes[x] ^= bit
            g[i] = 0
        used = rows[r] | cols[c] | boxes[x]
        placed = False
        for val in range(v + 1, n + 1):
            steps += 1
            bit = 1 << val
            if not used & bit:
                rows[r] |= bit
                cols[c] |= bit
                boxes[x] |= bit
                g[i] = val
                placed = True
                break
        if placed:
            k += 1
        else:
            k -= 1
            backs += 1
        it += 1
        if deadline_ns is not None and not it & 4095 and clock() > deadline_ns:
            return "timeout", steps, backs
    return ("solved" if k == M else "no solution"), steps, backs


def time_solve(puzzle, b, limit=2.0, min_time=0.02, solver="naive"):
    _check_solver(solver)
    g0 = _flat(puzzle, b)
    g = list(g0)
    t0 = time.perf_counter_ns()
    deadline = t0 + int(limit * 1e9) if limit and limit > 0 else None
    deds = rsts = 0
    if solver == "smart":
        status, steps, backs, deds, rsts = _solve_smart(g, b, deadline)
        again = lambda: _solve_smart(list(g0), b)
    else:
        status, steps, backs = _solve(g, b, deadline)
        again = lambda: _solve(list(g0), b)
    secs = (time.perf_counter_ns() - t0) / 1e9
    reps = 1
    if status == "solved" and secs < min_time:
        secs, reps = measure(again, min_time)
    return {
        "status": status, "steps": steps, "backtracks": backs, "deductions": deds,
        "restarts": rsts, "seconds": secs, "repeats": reps,
        "grid": np.array(g, dtype=np.int8).reshape(b * b, b * b),
    }


def solve_trace(puzzle, b, max_events=1_000_000, solver="naive"):
    """Same search, recording rows of (kind, idx, val, why, left).
    Naive: kind 0 = fits, 1 = clashes (why 1/2/3 = row/col/box), 2 = dead end.
    Smart: see pysmart.py."""
    _check_solver(solver)
    if solver == "smart":
        events = []
        S = Smart(b, events=events, max_events=max_events)
        status = S.solve(_flat(puzzle, b))
        if S.stop:
            status = "truncated"
        n = b * b
        return {
            "status": status, "steps": S.steps, "backtracks": S.backs,
            "deductions": S.deductions, "restarts": S.restarts,
            "events": np.array(events, dtype=np.int32).reshape(-1, 5),
            "grid": np.array(S.g, dtype=np.int8).reshape(n, n),
        }
    g = _flat(puzzle, b)
    n = b * b
    prep = _prepare(g, b)
    events = []
    steps = backs = 0
    status = "invalid"
    if prep is not None:
        rows, cols, boxes, E = prep
        M = len(E)
        k = 0
        status = None
        while 0 <= k < M and status is None:
            i, r, c, x = E[k]
            v = g[i]
            if v:
                bit = 1 << v
                rows[r] ^= bit
                cols[c] ^= bit
                boxes[x] ^= bit
                g[i] = 0
            placed = False
            for val in range(v + 1, n + 1):
                steps += 1
                bit = 1 << val
                why = 1 if rows[r] & bit else 2 if cols[c] & bit else 3 if boxes[x] & bit else 0
                if len(events) >= max_events:
                    status = "truncated"
                    break
                if not why:
                    rows[r] |= bit
                    cols[c] |= bit
                    boxes[x] |= bit
                    g[i] = val
                    placed = True
                    events.append((0, i, val, 0, M - k - 1))
                    break
                events.append((1, i, val, why, M - k))
            if status:
                break
            if placed:
                k += 1
            else:
                backs += 1
                if len(events) >= max_events:
                    status = "truncated"
                    break
                events.append((2, i, 0, 0, M - k))
                k -= 1
        if status is None:
            status = "solved" if k == M else "no solution"
    return {
        "status": status, "steps": steps, "backtracks": backs, "deductions": 0, "restarts": 0,
        "events": np.array(events, dtype=np.int32).reshape(-1, 5),
        "grid": np.array(g, dtype=np.int8).reshape(n, n),
    }


def check(grid, b):
    """Vectorised NumPy check: every row, column and box sorted must be 1..N."""
    n = b * b
    g = np.asarray(grid).reshape(n, n)
    target = np.arange(1, n + 1)
    if not (np.sort(g, axis=1) == target).all():
        return False
    if not (np.sort(g, axis=0) == target[:, None]).all():
        return False
    boxes = g.reshape(b, b, b, b).transpose(0, 2, 1, 3).reshape(n, n)
    return bool((np.sort(boxes, axis=1) == target).all())


def time_check(grid, b, min_time=0.02):
    g = np.ascontiguousarray(grid).reshape(b * b, b * b)
    ok = check(g, b)
    secs, reps = measure(lambda: check(g, b), min_time)
    return {"ok": ok, "seconds": secs, "repeats": reps}


def check_trace(grid, b):
    """Single pass, one square at a time: rows of (kind, idx, val, other, where).
    kind 0 = fine, 1 = duplicate (where 1/2/3 = row/col/box), 2 = blank."""
    g = _flat(grid, b)
    n = b * b
    row_seen = [dict() for _ in range(n)]
    col_seen = [dict() for _ in range(n)]
    box_seen = [dict() for _ in range(n)]
    events = []
    ok = True
    for i, v in enumerate(g):
        r, c = divmod(i, n)
        x = (r // b) * b + c // b
        if not 1 <= v <= n:
            events.append((2, i, v, -1, 0))
            ok = False
            break
        for where, seen in ((1, row_seen[r]), (2, col_seen[c]), (3, box_seen[x])):
            if v in seen:
                events.append((1, i, v, seen[v], where))
                ok = False
                break
        if not ok:
            break
        row_seen[r][v] = col_seen[c][v] = box_seen[x][v] = i
        events.append((0, i, v, -1, 0))
    return {"ok": ok, "looks": len(events),
            "events": np.array(events, dtype=np.int32).reshape(-1, 5)}


def clock_resolution_ns():
    return time.get_clock_info("perf_counter").resolution * 1e9
