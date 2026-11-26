"""Builds the optional C++ backend. If it can't compile, the package still
installs and falls back to the pure-Python/NumPy backend."""
import sys

from pybind11.setup_helpers import Pybind11Extension, build_ext
from setuptools import setup

extra = ["/O2"] if sys.platform == "win32" else ["-O3"]

ext_modules = [
    Pybind11Extension(
        "sudoku_pnp._sudoku_cpp",
        ["src/cpp/solver.cpp"],
        cxx_std=17,
        extra_compile_args=extra,
    )
]


class OptionalBuildExt(build_ext):
    def run(self):
        try:
            super().run()
        except Exception as exc:  # no compiler, etc.
            self._warn(exc)

    def build_extension(self, ext):
        try:
            super().build_extension(ext)
        except Exception as exc:
            self._warn(exc)

    @staticmethod
    def _warn(exc):
        print(
            "\n*** The C++ backend could not be built:\n"
            f"***   {exc}\n"
            "*** sudoku-pnp will use the pure-Python/NumPy backend instead.\n",
            file=sys.stderr,
        )


setup(ext_modules=ext_modules, cmdclass={"build_ext": OptionalBuildExt})
