"""Uncertainty for timings.

Solve times are heavily skewed (most puzzles are quick, a few take 100x
longer) and some solves give up at the time limit, so we only know they took
*at least* that long. A mean with a standard error would be misleading on both
counts. Instead we report the **median** with a **distribution-free
confidence interval** built from order statistics:

If x(1) <= ... <= x(n) are the sorted timings, the interval [x(j), x(n+1-j)]
contains the true median with probability 1 - 2·P(B <= j-1), where
B ~ Binomial(n, 1/2). This holds for any distribution, needs no random
resampling, and handles give-ups naturally: they sort after every completed
solve, and any number that depends on one is shown as a lower bound ("≥").

With few puzzles 95% isn't reachable (5 puzzles gives at most 93.75%), so the
actual confidence level is always reported alongside the interval.
"""
import math

import numpy as np


def _binom_cdf_half(k, n):
    """P(B <= k) for B ~ Binomial(n, 1/2)."""
    if k < 0:
        return 0.0
    return sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n


def median_ci(values, censored=None, level=0.95):
    """Median and confidence interval for the median.

    values:   timings in seconds (for a give-up, the time it ran before giving up).
    censored: optional booleans, True where the value is only a lower bound.
    Returns a dict with n, median, lo, hi, level (the confidence actually
    achieved), n_censored, and median_censored / lo_censored / hi_censored:
    True means that number is only a lower bound and should read "≥ value".
    Give-ups are ordered after every completed solve. Returns None if empty.
    """
    x = np.asarray(values, dtype=float)
    n = len(x)
    if n == 0:
        return None
    c = np.zeros(n, bool) if censored is None else np.asarray(censored, dtype=bool)
    order = np.lexsort((x, c))  # completed solves first (sorted), then give-ups
    x, c = x[order], c[order]
    mid = n // 2
    if n % 2:
        median, median_c = float(x[mid]), bool(c[mid])
    else:
        median, median_c = float((x[mid - 1] + x[mid]) / 2), bool(c[mid - 1] or c[mid])
    j = 1
    for jj in range(1, n // 2 + 1):
        if 1 - 2 * _binom_cdf_half(jj - 1, n) >= level:
            j = jj
        else:
            break
    achieved = 1 - 2 * _binom_cdf_half(j - 1, n)
    return {"n": n, "median": median, "lo": float(x[j - 1]), "hi": float(x[n - j]),
            "level": achieved, "n_censored": int(c.sum()), "median_censored": median_c,
            "lo_censored": bool(c[j - 1]), "hi_censored": bool(c[n - j])}


def fmt_ci(ci, fmt):
    """'1.2 ms – 3.4 ms', with ≥ on ends that are only lower bounds."""
    lo = ("≥" if ci["lo_censored"] else "") + fmt(ci["lo"])
    hi = ("≥" if ci["hi_censored"] else "") + fmt(ci["hi"])
    return f"{lo} – {hi}"


def fmt_median(ci, fmt):
    return ("≥" if ci["median_censored"] else "") + fmt(ci["median"])


def achieved_level(n, level=0.95):
    """Confidence the interval reaches with n samples (for notes and headers)."""
    ci = median_ci(np.arange(n, dtype=float), level=level) if n else None
    return ci["level"] if ci else 0.0
