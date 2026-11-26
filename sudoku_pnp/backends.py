"""Pick the compiled C++ backend when it was built, else the Python one.
Both expose the same functions with the same return values."""
import numpy as np

from . import pysolver

try:
    from . import _sudoku_cpp
except ImportError:  # extension not built
    _sudoku_cpp = None


class Backend:
    def __init__(self, name, module):
        self.name = name
        self._m = module

    @staticmethod
    def _arr(grid):
        return np.ascontiguousarray(grid, dtype=np.int8)

    def time_solve(self, puzzle, b, limit=2.0, min_time=0.02, solver="naive"):
        return self._m.time_solve(self._arr(puzzle), b, limit, min_time, solver)

    def solve_trace(self, puzzle, b, max_events=1_000_000, solver="naive"):
        return self._m.solve_trace(self._arr(puzzle), b, max_events, solver)

    def check(self, grid, b):
        return bool(self._m.check(self._arr(grid), b))

    def time_check(self, grid, b, min_time=0.02):
        return self._m.time_check(self._arr(grid), b, min_time)

    def check_trace(self, grid, b):
        return self._m.check_trace(self._arr(grid), b)

    def clock_resolution_ns(self):
        return self._m.clock_resolution_ns()

    def __repr__(self):
        return f"<Backend {self.name}>"


def available_backends():
    return (["cpp"] if _sudoku_cpp is not None else []) + ["python"]


def get_backend(name="auto"):
    if name in ("auto", "cpp"):
        if _sudoku_cpp is not None:
            return Backend("cpp", _sudoku_cpp)
        if name == "cpp":
            raise RuntimeError(
                "The C++ backend isn't built. Install a C++17 compiler and run "
                "`pip install -e .` again, or use --backend python."
            )
    if name in ("auto", "python"):
        return Backend("python", pysolver)
    raise ValueError(f"unknown backend {name!r}")
