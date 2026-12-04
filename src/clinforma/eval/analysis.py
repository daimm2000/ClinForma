"""The confirmatory analysis of the held-out evaluation (docs/analysis_plan.md §5 and §6).

Pure functions over per-task values. A per-task value is the mean of an outcome over the task's kept runs;
shares of correct runs are held as exact fractions, so that ties between sign patterns are counted as ties.

- ``sign_flip_p``: the exact two-sided sign-flip test over tasks (with one run and a yes/no outcome it is
  the exact sign test).
- ``testable``, ``holm``, ``decide``: which members of the family can be rejected at all, Holm's step-down
  procedure over those, and the verdict for each member.
- ``newcombe10``, ``difference``, ``non_inferior``: the interval for a difference in correctness, centred on
  the difference in mean correctness, and the non-inferiority check of H3.
- ``accuracy_interval``, ``t_interval``, ``ratio_interval``: the descriptive intervals of §6.

Nothing here reads a file: the callers build the per-task values from score rows.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction

from clinforma.eval.stats import wilson

ALPHA = Fraction(1, 20)
MARGIN = Fraction(-1, 5)            # non-inferiority margin: 20 points
MAX_VALUES = 20                     # 2^20 sign patterns; the design has at most 15 tasks
FLOAT_TOLERANCE = 1e-9
Z95 = 1.959963984540054


# ---------------------------------------------------------------------------
# The exact sign-flip test
# ---------------------------------------------------------------------------

def sign_flip_p(values: Sequence[Fraction | int | float]) -> tuple[Fraction, int]:
    """(p, k): the exact two-sided sign-flip p-value over the k non-zero values.

    The statistic is the sum of the values. p is the share of the 2^k sign patterns whose absolute sum is at
    least the observed one. Fractions and integers are compared exactly; if any value is a float, sums are
    compared with a tolerance of 1e-9. No non-zero value gives (1, 0).
    """
    kept = [v for v in values if v != 0]
    k = len(kept)
    if k == 0:
        return Fraction(1), 0
    if k > MAX_VALUES:
        raise ValueError(f"{k} non-zero values: the exact test enumerates 2^k sign patterns (at most 2^{MAX_VALUES})")
    exact = all(isinstance(v, (Fraction, int)) and not isinstance(v, bool) for v in kept)
    if exact:
        denominator = math.lcm(*(Fraction(v).denominator for v in kept))
        kept = [int(Fraction(v) * denominator) for v in kept]
        tolerance = 0
    else:
        kept = [float(v) for v in kept]
        tolerance = FLOAT_TOLERANCE
    sums = [0]
    for v in kept:
        sums = [s + v for s in sums] + [s - v for s in sums]
    observed = abs(sum(kept))
    return Fraction(sum(1 for s in sums if abs(s) >= observed - tolerance), 2 ** k), k


def smallest_p(k: int) -> Fraction:
    """The smallest p-value the test can give with k non-zero values."""
    return Fraction(2, 2 ** k) if k > 0 else Fraction(1)


def testable(k: int, alpha: Fraction = ALPHA) -> bool:
    """A member can be rejected only if its smallest attainable p-value is at most alpha (k of at least 6)."""
    return smallest_p(k) <= alpha


# ---------------------------------------------------------------------------
# Holm and the verdicts
# ---------------------------------------------------------------------------

def _holm(pvalues: Mapping[str, Fraction | float], alpha: Fraction | float) -> dict[str, tuple[bool, float | None]]:
    """name -> (rejected, the level it was read at; None when the procedure had stopped before it)."""
    order = sorted(pvalues, key=lambda name: pvalues[name])          # stable: equal p-values keep their order
    m = len(order)
    out: dict[str, tuple[bool, float | None]] = {}
    stopped = False
    for i, name in enumerate(order):
        if stopped:
            out[name] = (False, None)
            continue
        level = Fraction(alpha) / (m - i) if isinstance(alpha, Fraction) else alpha / (m - i)
        value = pvalues[name]
        # an exact p-value is compared exactly; a float is compared with the level as a float (.05 <= .05)
        rejected = value <= level if isinstance(value, (Fraction, int)) else value <= float(level)
        out[name] = (rejected, float(level))
        stopped = not rejected
    return out


def holm(pvalues: Mapping[str, Fraction | float], alpha: Fraction | float = ALPHA) -> dict[str, bool]:
    """Holm's step-down procedure: name -> rejected, at family-wise error rate alpha."""
    return {name: rejected for name, (rejected, _) in _holm(pvalues, alpha).items()}


@dataclass(frozen=True)
class Member:
    """One member of the confirmatory family.

    ``p`` and ``k`` come from ``sign_flip_p``; for a member with two comparisons (H2) give the larger p and
    the smaller k. ``estimate`` is the member's estimate, ``claimed`` the side of zero the claim puts it on.
    ``condition`` is the member's extra condition (plan §5): None when it has none.
    """

    name: str
    p: Fraction | float
    k: int
    estimate: Fraction | float
    claimed: str = "above"              # "above" or "below" zero
    condition: bool | None = None


@dataclass(frozen=True)
class Decision:
    verdict: str                        # see VERDICTS
    rejected: bool
    level: float | None                 # the level the member's p-value was read at; None if it was not read


VERDICTS = ("not testable", "supported", "rejected, condition not met", "contradicted", "not rejected")


def decide(members: Sequence[Member], alpha: Fraction = ALPHA) -> dict[str, Decision]:
    """The verdict for every member (plan §5).

    Members that cannot be rejected are removed before any p-value is read. Holm runs over the rest. A
    rejected member is *supported* when its estimate is on the claimed side of zero and its extra condition
    holds, *contradicted* when the estimate is not on the claimed side, and otherwise rejected with its
    condition not met. A rejection in the unclaimed direction is a rejection in the Holm order.
    """
    if any(m.claimed not in ("above", "below") for m in members):
        raise ValueError("claimed must be 'above' or 'below'")
    out = {m.name: Decision("not testable", False, None) for m in members if not testable(m.k, alpha)}
    in_family = [m for m in members if m.name not in out]
    read = _holm({m.name: m.p for m in in_family}, alpha)
    for m in in_family:
        rejected, level = read[m.name]
        if not rejected:
            verdict = "not rejected"
        elif not (m.estimate > 0 if m.claimed == "above" else m.estimate < 0):
            verdict = "contradicted"
        elif m.condition is False:
            verdict = "rejected, condition not met"
        else:
            verdict = "supported"
        out[m.name] = Decision(verdict, rejected, level)
    return out


# ---------------------------------------------------------------------------
# Difference in correctness between two systems
# ---------------------------------------------------------------------------

def newcombe10(a: int, b: int, c: int, d: int, z: float = Z95) -> tuple[float, float]:
    """Newcombe's interval for a difference of paired proportions (1998, method 10), as (low, high).

    The table is a = both right, b = only the first, c = only the second, d = both wrong; the difference is
    (b - c) / n. The Wilson limits of the two proportions are combined with the correlation phi, whose
    numerator ad - bc is reduced by n/2 (not below zero) when it is positive.
    """
    n = a + b + c + d
    if n == 0:
        raise ValueError("empty table")
    p1, p2 = (a + b) / n, (a + c) / n
    l1, u1 = _wilson(a + b, n, z)
    l2, u2 = _wilson(a + c, n, z)
    numerator = a * d - b * c
    denominator = (a + b) * (c + d) * (a + c) * (b + d)
    if denominator == 0:
        phi = 0.0
    else:
        if numerator > 0:
            numerator = max(numerator - n / 2, 0.0)
        phi = numerator / math.sqrt(denominator)
    theta = p1 - p2
    dl1, du1, dl2, du2 = p1 - l1, u1 - p1, p2 - l2, u2 - p2
    low = theta - math.sqrt(max(0.0, dl1 * dl1 - 2 * phi * dl1 * du2 + du2 * du2))
    high = theta + math.sqrt(max(0.0, du1 * du1 - 2 * phi * du1 * dl2 + dl2 * dl2))
    return low, high


def _wilson(k: float, n: float, z: float = Z95) -> tuple[float, float]:
    """The Wilson score interval without clamping (``stats.wilson`` clamps to 0..1, which is the same here)."""
    p = k / n
    denominator = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denominator
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denominator
    return centre - half, centre + half


@dataclass(frozen=True)
class Difference:
    """A difference in correctness, first system minus second (plan §6)."""

    mean_difference: Fraction               # (a) the difference in mean share of correct runs: the estimate
    majority_difference: Fraction           # (b) the difference in the share of tasks right in most runs
    low: float                              # the 95% interval, centred on (a)
    high: float
    table: tuple[int, int, int, int]        # majority outcomes: both, only the first, only the second, neither
    split: tuple[int, int]                  # tasks with a higher, and with a lower, share for the first system
    n_tasks: int


def _most(share: Fraction) -> bool:
    """Right in most runs: more than half of them (with two runs, both)."""
    return share > Fraction(1, 2)


def difference(x: Sequence[Fraction], y: Sequence[Fraction]) -> Difference:
    """The difference in correctness between two systems from their per-task shares of correct runs.

    ``x`` and ``y`` hold one share per task, in the same task order. The interval runs from (a) - w_low to
    (a) + w_high, where the widths are the distances from (b) to the limits of Newcombe's interval on the
    table of majority outcomes. With one run per task (a) equals (b) and the interval is Newcombe's.
    """
    if len(x) != len(y) or not x:
        raise ValueError("two non-empty sequences with one share per task, in the same order")
    x, y = [Fraction(v) for v in x], [Fraction(v) for v in y]
    n = len(x)
    mx, my = [_most(v) for v in x], [_most(v) for v in y]
    table = (sum(1 for p, q in zip(mx, my) if p and q), sum(1 for p, q in zip(mx, my) if p and not q),
             sum(1 for p, q in zip(mx, my) if q and not p), sum(1 for p, q in zip(mx, my) if not p and not q))
    mean_diff = sum(x, Fraction(0)) / n - sum(y, Fraction(0)) / n
    majority_diff = Fraction(table[1] - table[2], n)
    low, high = newcombe10(*table)
    centre = float(mean_diff)
    return Difference(mean_diff, majority_diff, centre - (float(majority_diff) - low),
                      centre + (high - float(majority_diff)), table,
                      (sum(1 for p, q in zip(x, y) if p > q), sum(1 for p, q in zip(x, y) if p < q)), n)


def non_inferior(x: Sequence[Fraction], y: Sequence[Fraction], margin: Fraction = MARGIN) -> bool:
    """The non-inferiority check of H3 for the first system against the second (plan §5).

    Shown when the lower limit of the interval, unrounded, is above the margin, or when the two systems have
    the same share of correct runs on every task.
    """
    if all(Fraction(p) == Fraction(q) for p, q in zip(x, y)) and len(x) == len(y) and x:
        return True
    return difference(x, y).low > float(margin)


# ---------------------------------------------------------------------------
# Descriptive intervals
# ---------------------------------------------------------------------------

def accuracy_interval(shares: Sequence[Fraction | float]) -> tuple[float | None, float | None]:
    """The Wilson 95% interval for a mean of per-task shares, with n = the number of tasks (plan §6)."""
    if not shares:
        return None, None
    return wilson(float(sum(shares)), len(shares), Z95)


def _betacf(a: float, b: float, x: float) -> float:
    """Continued fraction for the incomplete beta function (modified Lentz)."""
    tiny = 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = 1.0 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 400):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c
        c = c if abs(c) > tiny else tiny
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c
        c = c if abs(c) > tiny else tiny
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-14:
            break
    return h


def _betainc(a: float, b: float, x: float) -> float:
    """The regularized incomplete beta function I_x(a, b)."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return front * _betacf(a, b, x) / a
    return 1.0 - front * _betacf(b, a, 1.0 - x) / b


def _t_cdf(t: float, df: int) -> float:
    tail = 0.5 * _betainc(df / 2.0, 0.5, df / (df + t * t))
    return 1.0 - tail if t >= 0 else tail


def t_critical(df: int, level: float = 0.95) -> float:
    """The two-sided critical value of Student's t (the 97.5% point for level .95)."""
    if df < 1:
        raise ValueError("df must be at least 1")
    target = 1.0 - (1.0 - level) / 2.0
    lo, hi = 0.0, 1e3
    for _ in range(200):
        mid = (lo + hi) / 2.0
        lo, hi = (mid, hi) if _t_cdf(mid, df) < target else (lo, mid)
    return (lo + hi) / 2.0


def t_interval(values: Sequence[float | Fraction]) -> tuple[float | None, float | None, float | None]:
    """(mean, low, high): the t interval over tasks for a mean of per-task values.

    With fewer than two values, or when all values are equal, the mean is given and no interval (plan §6).
    """
    if not values:
        return None, None, None
    v = [float(x) for x in values]
    n = len(v)
    m = sum(v) / n
    if n < 2 or max(v) - min(v) <= 1e-12 * max(1.0, abs(m)):          # equal up to rounding in the input
        return m, None, None
    sd = math.sqrt(sum((x - m) ** 2 for x in v) / (n - 1))
    half = t_critical(n - 1) * sd / math.sqrt(n)
    return m, m - half, m + half


def ratio_interval(log_x: Sequence[float], log_y: Sequence[float]) -> tuple[float | None, float | None, float | None]:
    """(ratio, low, high): the geometric-mean ratio first to second from per-task mean log values (plan §6)."""
    if len(log_x) != len(log_y):
        raise ValueError("one value per task for each system, in the same order")
    m, lo, hi = t_interval([a - b for a, b in zip(log_x, log_y)])
    return (None if m is None else math.exp(m), None if lo is None else math.exp(lo), None if hi is None else math.exp(hi))
