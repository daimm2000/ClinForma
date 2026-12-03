import math

import pytest

from clinforma.eval.stats import mean, median_iqr, quantile, sign_test, wilson


def test_wilson_matches_known_values():
    lo, hi = wilson(8, 15)                       # 53% at n = 15: about +-23 points (brief §5.6)
    assert lo == pytest.approx(0.3009, abs=1e-3) and hi == pytest.approx(0.7520, abs=1e-3)
    assert wilson(0, 10)[0] == pytest.approx(0.0, abs=1e-12) and wilson(10, 10)[1] == pytest.approx(1.0)
    assert all(math.isnan(x) for x in wilson(0, 0))


def test_sign_test_is_exact_and_two_sided():
    assert sign_test(0, 0) == 1.0
    assert sign_test(5, 0) == pytest.approx(2 / 32)
    assert sign_test(1, 6) == sign_test(6, 1) == pytest.approx(2 * 8 / 128)
    assert sign_test(3, 3) == 1.0


def test_quantiles_ignore_missing_values():
    assert quantile([1, 2, 3, 4], 0.5) == 2.5
    assert quantile([], 0.5) != quantile([], 0.5)          # nan
    assert median_iqr([1, 2, 3, 4, 5]) == (3, 2, 4)
    assert mean([1, None, 3]) == 2
