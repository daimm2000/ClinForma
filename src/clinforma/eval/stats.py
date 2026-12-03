"""Small statistics for the results table (brief §5.6): Wilson intervals, exact sign test, quantiles."""

from __future__ import annotations

import math
from collections.abc import Sequence


def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    """Wilson score interval for k successes out of n (95% by default). (nan, nan) when n == 0."""
    if n <= 0:
        return (math.nan, math.nan)
    p = k / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, center - half), min(1.0, center + half))


def sign_test(b: int, c: int) -> float:
    """Exact two-sided sign test on discordant pairs (b: only A right, c: only B right). 1.0 when b + c == 0."""
    n = b + c
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def quantile(xs: Sequence[float], q: float) -> float:
    """Linear-interpolation quantile (numpy's default); nan for an empty sequence."""
    v = sorted(x for x in xs if x is not None and not (isinstance(x, float) and math.isnan(x)))
    if not v:
        return math.nan
    pos = (len(v) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    return v[lo] + (v[hi] - v[lo]) * (pos - lo)


def median_iqr(xs: Sequence[float]) -> tuple[float, float, float]:
    return quantile(xs, 0.5), quantile(xs, 0.25), quantile(xs, 0.75)


def mean(xs: Sequence[float | None]) -> float:
    v = [x for x in xs if x is not None]
    return sum(v) / len(v) if v else math.nan
