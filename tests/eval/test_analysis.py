"""The confirmatory analysis (docs/analysis_plan.md §5, §6): the plan's test vectors and the rules around them."""

import math
from fractions import Fraction as F
from itertools import product

import pytest

from clinforma.eval import analysis as an
from clinforma.eval.stats import sign_test


# --- the exact sign-flip test ------------------------------------------------------------------------------

def test_sign_flip_plan_vectors():
    assert an.sign_flip_p([F(1)] * 6 + [F(-1, 3)]) == (F(4, 128), 7)
    assert an.sign_flip_p([F(1, 3)] * 7 + [F(-1)] * 2) == (F(1), 9)
    assert an.sign_flip_p([F(1)] * 8 + [F(-1)]) == (F(20, 512), 9)


def test_sign_flip_drops_zeros_and_handles_no_values():
    assert an.sign_flip_p([]) == (F(1), 0)
    assert an.sign_flip_p([F(0), 0, F(0)]) == (F(1), 0)
    assert an.sign_flip_p([F(1), F(0), F(1)]) == (F(1, 2), 2)          # two non-zero values: 2 of 4 patterns


@pytest.mark.parametrize("b, c", [(6, 0), (8, 1), (9, 1), (10, 2), (12, 3), (5, 5), (0, 7), (3, 1)])
def test_sign_flip_is_the_exact_sign_test_for_yes_no_values(b, c):
    p, k = an.sign_flip_p([F(1)] * b + [F(-1)] * c)
    assert k == b + c and float(p) == pytest.approx(sign_test(b, c), abs=1e-12)


def test_sign_flip_is_exact_where_floats_would_tie_wrongly():
    # thirds do not add up exactly in floating point; with fractions every tie counts
    values = [F(1, 3), F(1, 3), F(1, 3), F(-1)]
    p, _ = an.sign_flip_p(values)
    brute = sum(1 for s in product((1, -1), repeat=4) if abs(sum(si * v for si, v in zip(s, values))) >= 0)
    assert p == F(brute, 16) == 1                                        # the observed sum is 0


def test_sign_flip_on_floats_uses_a_tolerance():
    p, k = an.sign_flip_p([0.1 + 0.2, 0.3, -0.3])                        # 0.1 + 0.2 != 0.3 in floats
    exact, _ = an.sign_flip_p([F(3, 10), F(3, 10), F(-3, 10)])
    assert k == 3 and p == exact
    with pytest.raises(ValueError):
        an.sign_flip_p([F(1)] * 25)                                      # more patterns than the design can need


def test_smallest_p_and_testable():
    assert [an.testable(k) for k in (0, 5, 6, 15)] == [False, False, True, True]
    assert an.smallest_p(6) == F(2, 64) and an.smallest_p(5) == F(2, 32) and an.smallest_p(0) == 1


# --- Holm and the verdicts -----------------------------------------------------------------------------------

def test_holm_plan_vector():
    assert an.holm({"a": F(1, 10000), "b": F(3, 100), "c": F(4, 100)}) == {"a": True, "b": False, "c": False}


def test_holm_steps_down_and_stops():
    assert an.holm({"a": 0.01, "b": 0.02, "c": 0.04}) == {"a": True, "b": True, "c": True}
    assert an.holm({"a": 0.02, "b": 0.02}) == {"a": True, "b": True}     # .02 <= .025, then .02 <= .05
    assert an.holm({"a": 0.03, "b": 0.001, "c": 0.9}) == {"a": False, "b": True, "c": False}
    assert an.holm({"a": 0.05}) == {"a": True} and an.holm({}) == {}


def test_decide_removes_untestable_members_before_holm():
    members = [
        an.Member("P", p=F(3, 100), k=9, estimate=F(1, 5)),
        an.Member("H1", p=F(1), k=1, estimate=F(0)),                     # cannot be rejected: removed
        an.Member("H3", p=F(1, 1000), k=15, estimate=-0.4, claimed="below", condition=True),
    ]
    out = an.decide(members)
    assert out["H1"].verdict == "not testable" and out["H1"].level is None
    # two testable members: H3 is read at .025, then P at .05
    assert out["H3"].verdict == "supported" and out["H3"].level == pytest.approx(0.025)
    assert out["P"].verdict == "supported" and out["P"].level == pytest.approx(0.05)


def test_decide_direction_and_conditions():
    out = an.decide([
        an.Member("P", p=F(1, 1000), k=10, estimate=F(-1, 5)),                        # rejected the other way
        an.Member("H1", p=F(1, 1000), k=8, estimate=F(1, 10), condition=False),      # rejected, guard fails
        an.Member("H2", p=F(1, 2), k=7, estimate=F(1, 10), condition=True),
    ])
    assert out["P"].verdict == "contradicted"
    assert out["H1"].verdict == "rejected, condition not met"
    assert out["H2"].verdict == "not rejected"
    # a rejection in the unclaimed direction still counts in the Holm order: H1 was read at .025
    assert out["H1"].level == pytest.approx(0.025)


def test_decide_a_zero_estimate_is_not_the_claimed_direction():
    out = an.decide([an.Member("P", p=F(1, 1000), k=6, estimate=F(0))])
    assert out["P"].verdict == "contradicted"


# --- intervals -------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("table, lo, hi", [
    ((11, 0, 0, 4), -15.05, 15.05),
    ((6, 1, 1, 7), -20.24, 20.24),
    ((8, 2, 1, 4), -17.70, 29.83),
])
def test_newcombe_plan_vectors(table, lo, hi):
    got = an.newcombe10(*table)
    assert round(100 * got[0], 2) == lo and round(100 * got[1], 2) == hi


def test_newcombe_published_example():
    # a worked example from the method's literature, recomputed independently during the plan's review
    lo, hi = an.newcombe10(14, 5, 0, 22)
    assert round(lo, 4) == 0.0115 and round(hi, 4) == 0.2265


def _shares(table, runs=1):
    """Per-task shares of correct runs for two systems from (both, only x, only y, neither), every run alike."""
    a, b, c, d = table
    x = [F(1)] * (a + b) + [F(0)] * (c + d)
    y = [F(1)] * a + [F(0)] * b + [F(1)] * c + [F(0)] * d
    return x, y


def test_difference_with_one_run_is_newcombe():
    x, y = _shares((8, 2, 1, 4))
    d = an.difference(x, y)
    assert d.mean_difference == F(1, 15) == d.majority_difference
    assert (round(100 * d.low, 2), round(100 * d.high, 2)) == (-17.70, 29.83)
    assert d.table == (8, 2, 1, 4) and d.split == (2, 1)


def test_difference_is_centred_on_the_mean_difference():
    # three runs: x is right in 2 of 3 runs on every task, y in 3 of 3 on ten tasks and 0 of 3 on five
    x = [F(2, 3)] * 15
    y = [F(1)] * 10 + [F(0)] * 5
    d = an.difference(x, y)
    assert d.mean_difference == F(2, 3) - F(2, 3) == 0
    assert d.majority_difference == F(5, 15)                      # x solves all 15 in most runs, y solves 10
    lo, hi = an.newcombe10(10, 5, 0, 0)
    assert d.low == pytest.approx(0 - (5 / 15 - lo)) and d.high == pytest.approx(0 + (hi - 5 / 15))
    assert d.split == (5, 10)                                    # tasks with a higher / a lower share for x


def test_majority_means_more_than_half():
    assert an.difference([F(1, 2)], [F(0)]).table == (0, 0, 0, 1)        # 1 of 2 runs is not "most"
    assert an.difference([F(2, 3)], [F(1, 3)]).table == (0, 1, 0, 0)


def test_non_inferiority_with_one_run_and_15_tasks_follows_the_stated_rule():
    """Plan §5: passed when no task differs, or b >= 2c with b >= 1, except b=2, c=1 with a in (1, 11)."""
    n = 15
    for b in range(n + 1):
        for c in range(n + 1 - b):
            for a in range(n + 1 - b - c):
                x, y = _shares((a, b, c, n - a - b - c))
                rule = (b == 0 and c == 0) or (b >= 2 * c and b >= 1 and not (b == 2 and c == 1 and a in (1, 11)))
                assert an.non_inferior(x, y) is rule, (a, b, c)


def test_non_inferiority_same_shares_on_every_task_pass_at_any_accuracy():
    for right in (0, 1, 14, 15):
        x = [F(1)] * right + [F(0)] * (15 - right)
        assert an.non_inferior(x, list(x))
        assert an.difference(x, list(x)).low < -0.20                  # the interval alone would not pass
    assert an.non_inferior([F(2, 3)] * 15, [F(2, 3)] * 15)


def test_non_inferiority_uses_the_unrounded_limit():
    x, y = _shares((1, 2, 1, 11))                                     # lower limit -20.52 points
    assert not an.non_inferior(x, y)
    x, y = _shares((6, 1, 1, 7))                                      # -20.24
    assert not an.non_inferior(x, y)
    x, y = _shares((5, 2, 1, 7))
    assert an.non_inferior(x, y) is (an.difference(x, y).low > -0.20)


def test_wilson_over_tasks():
    lo, hi = an.accuracy_interval([F(1)] * 12 + [F(0)] * 3)
    assert (round(lo, 4), round(hi, 4)) == (0.5481, 0.9295)          # Wilson for 12 of 15
    lo2, hi2 = an.accuracy_interval([F(2, 3)] * 15)                    # shares need not be whole
    assert lo2 < 2 / 3 < hi2 and an.accuracy_interval([]) == (None, None)


@pytest.mark.parametrize("df, t", [(1, 12.7062), (4, 2.7764), (9, 2.2622), (14, 2.1448), (30, 2.0423)])
def test_t_critical_values(df, t):
    assert an.t_critical(df) == pytest.approx(t, abs=2e-4)


def test_t_interval():
    m, lo, hi = an.t_interval([1.0, 2.0, 3.0, 4.0, 5.0])
    assert m == 3.0 and lo == pytest.approx(3 - 2.7764 * math.sqrt(2.5 / 5), abs=1e-3)
    assert hi == pytest.approx(3 + 2.7764 * math.sqrt(2.5 / 5), abs=1e-3)
    assert an.t_interval([0.25, 0.25, 0.25]) == (0.25, None, None)   # all equal: the value and no interval
    assert an.t_interval([0.5]) == (0.5, None, None) and an.t_interval([]) == (None, None, None)


def test_token_ratio():
    # per-task mean log tokens; a constant ratio of one half gives the ratio and no interval
    x = [math.log(100.0), math.log(200.0), math.log(400.0)]
    y = [v + math.log(2.0) for v in x]
    ratio, lo, hi = an.ratio_interval(x, y)
    assert ratio == pytest.approx(0.5) and lo is None and hi is None
    ratio, lo, hi = an.ratio_interval([math.log(100.0), math.log(100.0), math.log(400.0)], y)
    assert lo < ratio < hi and ratio == pytest.approx(math.exp((math.log(0.5) + math.log(0.25) + math.log(0.5)) / 3))
