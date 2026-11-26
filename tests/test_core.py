import numpy as np
import pytest

from sudoku_pnp import puzzle as pz
from sudoku_pnp.backends import available_backends, get_backend

BACKENDS = available_backends()


@pytest.mark.parametrize("name", BACKENDS)
@pytest.mark.parametrize("b", [2, 3, 4])
def test_solves_and_checks(name, b):
    be = get_backend(name)
    rng = np.random.default_rng(b)
    for _ in range(5):
        sol = pz.make_solution(b, rng)
        assert be.check(sol, b)
        puz = pz.make_puzzle(sol, 0.4, rng)
        r = be.time_solve(puz, b, limit=10)
        assert r["status"] == "solved"
        assert be.check(r["grid"], b)
        assert ((puz == 0) | (r["grid"] == puz)).all(), "clues must be kept"
        assert r["seconds"] > 0


@pytest.mark.parametrize("name", BACKENDS)
def test_check_catches_swap_and_blank(name):
    be = get_backend(name)
    sol = pz.make_solution(3, 1)
    bad = sol.copy()
    bad[0, 0], bad[0, 5] = bad[0, 5], bad[0, 0]
    assert not be.check(bad, 3)
    blank = sol.copy()
    blank[4, 4] = 0
    assert not be.check(blank, 3)


@pytest.mark.parametrize("name", BACKENDS)
def test_traces_match_counts(name):
    be = get_backend(name)
    rng = np.random.default_rng(7)
    sol = pz.make_solution(3, rng)
    puz = pz.make_puzzle(sol, 0.5, rng)
    t = be.solve_trace(puz, 3)
    ev = t["events"]
    assert t["status"] == "solved"
    assert (ev[:, 0] != 2).sum() == t["steps"]
    assert (ev[:, 0] == 2).sum() == t["backtracks"]
    c = be.check_trace(t["grid"], 3)
    assert c["ok"] and c["looks"] == 81 and len(c["events"]) == 81


@pytest.mark.skipif("cpp" not in BACKENDS, reason="C++ backend not built")
def test_backends_take_identical_steps():
    cpp, py = get_backend("cpp"), get_backend("python")
    rng = np.random.default_rng(3)
    for b in (2, 3, 4):
        for _ in range(3):
            puz = pz.make_puzzle(pz.make_solution(b, rng), 0.45, rng)
            a = cpp.time_solve(puz, b, limit=20, min_time=0)
            p = py.time_solve(puz, b, limit=60, min_time=0)
            if a["status"] == p["status"] == "solved":
                assert a["steps"] == p["steps"] and a["backtracks"] == p["backtracks"]
                assert (a["grid"] == p["grid"]).all()
            ta, tp = cpp.solve_trace(puz, b, 50_000), py.solve_trace(puz, b, 50_000)
            assert np.array_equal(ta["events"], tp["events"])


@pytest.mark.skipif("cpp" not in BACKENDS, reason="C++ backend not built")
def test_check_traces_agree():
    cpp, py = get_backend("cpp"), get_backend("python")
    sol = pz.make_solution(4, 11)
    sol[2, 1], sol[2, 9] = sol[2, 9], sol[2, 1]
    a, p = cpp.check_trace(sol, 4), py.check_trace(sol, 4)
    assert not a["ok"] and not p["ok"]
    assert np.array_equal(a["events"], p["events"])


def test_timeout_is_reported():
    be = get_backend()
    rng = np.random.default_rng(0)
    puz = pz.make_puzzle(pz.make_solution(5, rng), 0.7, rng)
    r = be.time_solve(puz, 5, limit=0.05)
    assert r["status"] in ("timeout", "solved")


# ---------------------------------------------------------------- smart solver
@pytest.mark.parametrize("name", BACKENDS)
@pytest.mark.parametrize("b", [2, 3, 4])
def test_smart_solves(name, b):
    be = get_backend(name)
    rng = np.random.default_rng(100 + b)
    for frac in (0.3, 0.6, 0.9):
        puz = pz.make_puzzle(pz.make_solution(b, rng), frac, rng)
        r = be.time_solve(puz, b, limit=10, solver="smart")
        assert r["status"] == "solved"
        assert be.check(r["grid"], b)
        assert ((puz == 0) | (r["grid"] == puz)).all()


@pytest.mark.parametrize("name", BACKENDS)
def test_smart_trace_counts(name):
    be = get_backend(name)
    rng = np.random.default_rng(8)
    puz = pz.make_puzzle(pz.make_solution(4, rng), 0.7, rng)
    t = be.solve_trace(puz, 4, solver="smart")
    kinds = t["events"][:, 0]
    assert t["status"] == "solved"
    assert (kinds == 0).sum() == t["steps"]
    assert (kinds == 3).sum() == t["deductions"]
    assert (kinds == 5).sum() == t["backtracks"]
    assert (kinds == 6).sum() == t["restarts"]


def test_smart_is_repeatable():
    be = get_backend()
    rng = np.random.default_rng(12)
    puz = pz.make_puzzle(pz.make_solution(4, rng), 0.6, rng)
    a = be.solve_trace(puz, 4, solver="smart")
    b = be.solve_trace(puz, 4, solver="smart")
    assert np.array_equal(a["events"], b["events"])


@pytest.mark.skipif("cpp" not in BACKENDS, reason="C++ backend not built")
def test_smart_backends_agree_including_restarts():
    cpp, py = get_backend("cpp"), get_backend("python")
    rng = np.random.default_rng(9)
    for b in (2, 3, 4):
        for frac in (0.3, 0.6, 0.9):
            puz = pz.make_puzzle(pz.make_solution(b, rng), frac, rng)
            ta, tp = cpp.solve_trace(puz, b, solver="smart"), py.solve_trace(puz, b, solver="smart")
            assert ta["status"] == tp["status"]
            assert np.array_equal(ta["events"], tp["events"])
    # find a 25x25 puzzle that needs a few restarts and compare it too
    rng = np.random.default_rng(21)
    for _ in range(200):
        puz = pz.make_puzzle(pz.make_solution(5, rng), rng.uniform(0.5, 0.7), rng)
        a = cpp.time_solve(puz, 5, limit=0, min_time=0, solver="smart")
        if 1 <= a["restarts"] <= 3:
            p = py.time_solve(puz, 5, limit=0, min_time=0, solver="smart")
            for k in ("status", "steps", "backtracks", "deductions", "restarts"):
                assert a[k] == p[k]
            assert (a["grid"] == p["grid"]).all()
            return
    pytest.skip("no puzzle with 1-3 restarts found")


@pytest.mark.parametrize("name", BACKENDS)
def test_smart_beats_naive_on_16x16(name):
    be = get_backend(name)
    rng = np.random.default_rng(4)
    puz = pz.make_puzzle(pz.make_solution(4, rng), 0.5, rng)
    s = be.time_solve(puz, 4, limit=20, min_time=0, solver="smart")
    n = be.time_solve(puz, 4, limit=0.5, min_time=0, solver="naive")
    assert s["status"] == "solved"
    assert s["steps"] < n["steps"]


def test_unknown_solver_rejected():
    for name in BACKENDS:
        with pytest.raises(ValueError):
            get_backend(name).time_solve(pz.make_solution(2, 0), 2, solver="psychic")


# ---------------------------------------------------------------- live charts
def test_bench_fills_results_in_place_and_stops():
    import threading

    from sudoku_pnp import bench

    be = [get_backend()]
    res = bench.empty_results(be, ["smart"], [4, 9])
    seen = []
    stop = threading.Event()

    def after_each():
        seen.append(sum(len(r["solve"]) for d in res["solve"].values() for r in d.values()))
        if len(seen) == 3:
            stop.set()

    bench.run_bench(be, ["smart"], [4, 9], runs=5, limit=1, progress=False, results=res,
                    after_each=after_each, stop=stop, status=lambda t: None)
    assert seen[0] == 1 and seen == sorted(seen)          # grows one puzzle at a time
    assert len(res["solve"][(be[0].name, "smart")][4]["solve"]) < 5  # stopped early


def test_record_gif(tmp_path):
    import matplotlib

    matplotlib.use("Agg")
    from PIL import Image

    from sudoku_pnp import bench, live

    be = [get_backend()]
    res = bench.empty_results(be, ["naive", "smart"], [4, 9])

    def work(**h):
        bench.run_bench(be, ["naive", "smart"], [4, 9], runs=2, limit=1, progress=False,
                        results=res, **h)

    path = tmp_path / "live.gif"
    live.record_gif(lambda ax, st: bench.draw_bench(ax, res, [4, 9], 0.5, 1.0, st), work,
                    str(path), fps=4, hold=0.5)
    assert Image.open(path).n_frames > 4


def test_sweep_rows_fill_in_place():
    from sudoku_pnp import bench

    rows = []
    bench.run_sweep(get_backend(), "smart", 9, [0.3, 0.6], runs=2, limit=1, progress=False, rows=rows)
    assert [r["blank"] for r in rows] == [0.3, 0.6]
    assert all(len(r["times"]) == 2 and r["median"] > 0 for r in rows)


# ---------------------------------------------------------------- uncertainty
def test_median_ci_levels_match_hand_calculation():
    from sudoku_pnp.stats import achieved_level

    assert achieved_level(5) == pytest.approx(1 - 2 / 32)          # [x1, x5]
    assert achieved_level(6) == pytest.approx(1 - 2 / 64)          # [x1, x6]
    assert achieved_level(10) == pytest.approx(1 - 2 * 11 / 1024)  # [x2, x9]


def test_median_ci_picks_order_statistics():
    from sudoku_pnp.stats import median_ci

    ci = median_ci([5, 1, 9, 3, 7, 2, 8, 4, 10, 6])  # order shouldn't matter
    assert (ci["median"], ci["lo"], ci["hi"]) == (5.5, 2, 9)
    assert not (ci["median_censored"] or ci["lo_censored"] or ci["hi_censored"])
    assert median_ci([]) is None


def test_median_ci_treats_give_ups_as_lower_bounds():
    from sudoku_pnp.stats import median_ci

    # 3 quick solves, 3 give-ups at the 2 s limit: median is only "at least"
    ci = median_ci([0.001, 0.002, 0.003, 2.0, 2.0, 2.0], [0, 0, 0, 1, 1, 1])
    assert ci["median_censored"] and ci["hi_censored"] and not ci["lo_censored"]
    assert ci["median"] == pytest.approx((0.003 + 2.0) / 2)
    # a give-up recorded slightly *below* a completed time still sorts after it
    ci = median_ci([1.9, 1.95, 1.99], [0, 0, 1])
    assert ci["hi_censored"] and ci["hi"] == 1.99 and not ci["median_censored"]


def test_median_ci_coverage_by_simulation():
    """The interval should contain the true median at least as often as claimed,
    even for skewed, heavy-tailed data like solve times."""
    from sudoku_pnp.stats import median_ci

    rng = np.random.default_rng(0)
    true_median = 1.0  # lognormal(0, 2) has median exp(0) = 1
    for n in (6, 10, 20):
        hits = 0
        trials = 2000
        for _ in range(trials):
            ci = median_ci(rng.lognormal(0, 2, n))
            hits += ci["lo"] <= true_median <= ci["hi"]
        claimed = median_ci(np.ones(n))["level"]
        assert hits / trials >= claimed - 0.02


def test_bench_records_which_solves_gave_up():
    from sudoku_pnp import bench

    be = [get_backend()]
    res = bench.run_bench(be, ["naive"], [25], runs=2, blank=0.6, limit=0.05, progress=False)
    rec = res["solve"][(be[0].name, "naive")][25]
    assert len(rec["censored"]) == 2 and rec["timeouts"] == sum(rec["censored"])
