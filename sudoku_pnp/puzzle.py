"""Random puzzle generation with NumPy.

A valid solved grid is built from a fixed pattern, then shuffled (rows within
bands, bands, columns within stacks, stacks, and the digits themselves), which
keeps it valid. A puzzle is made by blanking a fraction of squares at random,
so some puzzles may have more than one solution; the checker only cares that
the rules are followed.
"""
import math

import numpy as np


def box_size(n):
    """Grid side N (4, 9, 16, ...) -> box size b."""
    b = math.isqrt(n)
    if b * b != n or not 2 <= b <= 7:
        raise ValueError("grid size must be 4, 9, 16, 25, 36 or 49")
    return b


def make_solution(b, rng=None):
    rng = np.random.default_rng(rng)
    n = b * b
    rows = np.concatenate([band * b + rng.permutation(b) for band in rng.permutation(b)])
    cols = np.concatenate([stack * b + rng.permutation(b) for stack in rng.permutation(b)])
    digits = rng.permutation(n) + 1
    R = rows[:, None]
    C = cols[None, :]
    pattern = (b * (R % b) + R // b + C) % n
    return digits[pattern].astype(np.int8)


def make_puzzle(solution, blank_fraction=0.5, rng=None):
    rng = np.random.default_rng(rng)
    p = solution.copy().ravel()
    k = int(round(blank_fraction * p.size))
    p[rng.choice(p.size, size=k, replace=False)] = 0
    return p.reshape(solution.shape)
