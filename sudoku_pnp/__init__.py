"""Sudoku and P vs NP: a visual depth-first solver and single-pass checker."""
from .backends import available_backends, get_backend
from .puzzle import make_puzzle, make_solution

__all__ = ["available_backends", "get_backend", "make_puzzle", "make_solution"]
__version__ = "0.1.0"
