from datetime import datetime

import polars as pl

from clinforma.eval.compare import compare_rows, df_to_rows, jaccard, row_counter

T1 = datetime(2150, 1, 1, 8, 0)
T2 = datetime(2150, 2, 1, 8, 0)


def _df(rows):
    return pl.DataFrame(rows, schema={"subject_id": pl.Int64, "prediction_time": pl.Datetime("us"), "label": pl.Boolean},
                        orient="row")


def test_equal_rows():
    d = compare_rows(_df([(1, T1, True), (1, T2, False)]), {(1, T1): True, (1, T2): False})
    assert d.equal and d.summary() == "match"


def test_missing_extra_wrong_label():
    d = compare_rows(_df([(1, T1, False), (2, T1, True)]), {(1, T1): True, (1, T2): False})
    assert d.wrong_label == [(1, T1, True, False)]
    assert d.missing == [(1, T2, False)]
    assert d.extra == [(2, T1, True)]
    assert not d.equal


def test_duplicate_rows_are_a_difference():
    # ACES can emit two rows with the same (subject, prediction_time); a dict would hide one
    d = compare_rows(_df([(1, T1, False), (1, T1, False)]), {(1, T1): False})
    assert not d.equal
    assert d.duplicates == [(1, T1, 2, 1)]
    assert "duplicate" in d.summary()


def test_compare_two_outputs_with_same_duplicates():
    a = _df([(1, T1, False), (1, T1, False), (2, T2, True)])
    assert compare_rows(a, row_counter(a)).equal


def test_jaccard_multiset():
    a = _df([(1, T1, True), (1, T2, False)])
    b = _df([(1, T1, True), (1, T2, True)])
    assert jaccard(row_counter(a), row_counter(a)) == 1.0
    assert abs(jaccard(row_counter(a), row_counter(b)) - 1 / 3) < 1e-9
    assert jaccard(row_counter(_df([])), row_counter(_df([]))) == 1.0


def test_df_to_rows_roundtrip():
    assert df_to_rows(_df([(1, T1, True)])) == {(1, T1): True}
    assert df_to_rows(_df([])) == {}
