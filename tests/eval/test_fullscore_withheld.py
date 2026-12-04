"""What the scores file withholds so that no count from 1 to 9 can be given back by addition (eval/fullscore.py,
``withhold``; analysis plan §3: "Every count from 1 to 9 leaves the cluster as '1-9'").

The per-split counts add up to their totals, and the two kinds of S1 span add up to their number. Written as they
are, one banded cell next to exact ones is their difference. The tests enumerate every small case and check, as an
attacker who knows the rule would, that the published values never determine a count from 1 to 9: neither a cell
nor a sum of cells (the rows of two splits are a count too)."""

import itertools
from collections import defaultdict

from clinforma.eval import fullscore as fs

SPLITS = ("train", "tuning", "held_out")


def entry(rows: tuple[int, int, int], positives: tuple[int, int, int] = (0, 0, 0),
          subjects: tuple[int, int, int] | None = None) -> dict:
    """A raw config entry as score_configs gives it, with the per-split counts of each size."""
    subjects = rows if subjects is None else subjects
    sizes = {"n_rows": rows, "n_subjects": subjects, "n_positive": positives}
    return {"reference": False, "runs": True, **{f: sum(v) for f, v in sizes.items()},
            "splits": {sp: {f: sizes[f][i] for f in sizes} for i, sp in enumerate(SPLITS)},
            "one_label": False, "digest": "d", "equal": False}


def published_rows(rows: tuple[int, int, int], trigger_elsewhere: bool) -> tuple:
    """The published n_rows total and per-split cells for raw per-split rows. ``trigger_elsewhere``: the positives
    have a count from 1 to 9 in tuning, so the rule fires whatever the rows are."""
    e = fs.publish(fs.withhold_splits(entry(rows, positives=(0, 1, 0) if trigger_elsewhere else (0, 0, 0))))
    return (e["n_rows"], *(e["splits"][sp]["n_rows"] for sp in SPLITS))


SUMS = {"total": lambda t, u, h: t + u + h, "train": lambda t, u, h: t, "tuning": lambda t, u, h: u,
        "held_out": lambda t, u, h: h, "train+tuning": lambda t, u, h: t + u, "train+held_out": lambda t, u, h: t + h,
        "tuning+held_out": lambda t, u, h: u + h}
"""Every count the three split cells make: each cell, each sum of two, and the total."""


ENUMERATED, CHECKED = 60, 45
"""Every raw case whose cells sum to at most ENUMERATED is enumerated, and every case summing to at most CHECKED is
checked: a case that shares a published output with a checked one sums to at most CHECKED + 9 (a total is exact, or
a range of nine values above an exact train count), so it is among the enumerated cases."""


def cases(n_cells: int) -> list[tuple]:
    return [c for c in itertools.product(range(ENUMERATED + 1), repeat=n_cells) if sum(c) <= ENUMERATED]


def assert_no_small_count_is_determined(published, raw_cases, sums) -> None:
    """For every checked raw case: each count from 1 to 9 among ``sums`` takes at least two values over the raw cases
    that give the same published output, so the output does not tell it."""
    by = defaultdict(list)
    for case in raw_cases:
        by[published(case)].append(case)
    for out, same in by.items():
        for name, f in sums.items():
            values = {f(*c) for c in same}
            for c in same:
                assert not (sum(c) <= CHECKED and 1 <= f(*c) <= 9 and len(values) == 1), (name, c, out)


def test_no_per_split_count_from_1_to_9_can_be_given_back_by_addition():
    raw_cases = cases(3)
    for elsewhere in (False, True):
        assert_no_small_count_is_determined(lambda c: published_rows(c, elsewhere), raw_cases, SUMS)


def test_without_a_count_from_1_to_9_every_split_is_written_exactly():
    e = fs.publish(fs.withhold_splits(entry((2000, 250, 0), positives=(120, 30, 0))))
    assert (e["n_rows"], e["n_positive"]) == (2250, 150)
    assert e["splits"]["tuning"] == {"n_rows": 250, "n_subjects": 250, "n_positive": 30}
    assert e["splits"]["held_out"] == {"n_rows": 0, "n_subjects": 0, "n_positive": 0}


def test_a_small_split_withholds_tuning_and_held_out_and_keeps_train():
    raw = entry((2000, 250, 5), positives=(120, 30, 0))
    e = fs.publish(fs.withhold_splits(raw))
    assert e["splits"]["train"] == {"n_rows": 2000, "n_subjects": 2000, "n_positive": 120}   # plan §13 reads it
    for sp in ("tuning", "held_out"):                     # every size, also the positives (no count of 1 to 9)
        assert e["splits"][sp] == {"n_rows": None, "n_subjects": None, "n_positive": None}, sp
    assert (e["n_rows"], e["n_subjects"], e["n_positive"]) == (2255, 2255, 150)            # totals stay exact
    assert raw["splits"]["held_out"]["n_rows"] == 5                                      # the raw entry is not changed


def test_a_total_whose_part_outside_train_is_small_is_written_as_the_range_of_its_values():
    e = fs.publish(fs.withhold_splits(entry((2000, 3, 2), positives=(100, 0, 1))))
    assert (e["n_rows"], e["n_positive"]) == ("2001-2009", "101-109")
    assert e["splits"]["train"]["n_rows"] == 2000 and fs.band(2001, 2009) == "2001-2009" and fs.band(1, 9) == fs.SMALL
    small = fs.publish(fs.withhold_splits(entry((4, 3, 0))))           # a small train cell: the total stays exact
    assert (small["n_rows"], small["splits"]["train"]["n_rows"]) == ("1-9", "1-9")
    big = fs.publish(fs.withhold_splits(entry((5, 3, 4))))
    assert (big["n_rows"], big["splits"]["train"]["n_rows"]) == (12, "1-9")


def test_no_span_count_from_1_to_9_can_be_given_back_by_addition():
    kinds = {"total": lambda h, i: h + i, "hospital": lambda h, i: h, "icu": lambda h, i: i}

    def published(case):
        h, i = case
        s1 = fs.publish(fs.withhold_span_kinds({"n_spans": h + i, "n_spans_hospital": h, "n_spans_icu": i,
                                                "n_subjects_with_span": h + i}))
        return s1["n_spans"], s1["n_spans_hospital"], s1["n_spans_icu"]

    assert_no_small_count_is_determined(published, cases(2), kinds)
    assert published((1200, 140)) == (1340, 1200, 140)                 # no small kind: both written
    assert published((1200, 4)) == (1204, None, None)


def test_an_alternative_s_entry_repeats_its_config_s_withheld_sizes_never_the_exact_ones():
    small, plain = entry((2000, 3, 2), positives=(100, 0, 1)), entry((2000, 250, 30), positives=(100, 20, 11))
    raw = {"t1": {"reference": "r", "reference_runs": True, "configs": {"r": {**plain, "reference": True}, "a": small},
                  "alternatives": {"k.small": {"sha": "a", "runs": True, "n_rows": 2005, "n_subjects": 2005,
                                               "n_positive": 101, "equal": False, "equal_s1": False},
                                   "k.broken": {"sha": "b", "runs": False, "error_type": "ValueError"}}}}
    out = fs.publish(fs.withhold(raw))["t1"]
    assert out["configs"]["a"]["n_rows"] == out["alternatives"]["k.small"]["n_rows"] == "2001-2009"
    assert out["alternatives"]["k.small"]["n_positive"] == "101-109"
    assert out["alternatives"]["k.broken"] == {"sha": "b", "runs": False, "error_type": "ValueError"}
    assert out["configs"]["r"]["splits"]["held_out"] == {"n_rows": 30, "n_subjects": 30, "n_positive": 11}
    assert raw["t1"]["alternatives"]["k.small"]["n_rows"] == 2005                    # the raw result is not changed


def test_compare_writes_the_withheld_cells_as_null_and_says_why(tmp_path):
    from tests.eval.test_fullscore import fake_meds, fake_run, quiet, sha, write_export
    meds = fake_meds(tmp_path / "meds")
    export = write_export(tmp_path / "export", {"single": "reference"}, alternatives={"a.same": "ref_again"})
    work = tmp_path / "work"
    fs.make_rows(meds, export, work, run=fake_run, log=quiet)
    doc = fs.compare(meds, export, work, tmp_path / "s.json", log=quiet)
    ref = doc["tasks"]["t1"]["configs"][sha("reference")]
    assert ref["splits"]["held_out"] == ref["splits"]["tuning"] == {"n_rows": None, "n_subjects": None,
                                                                    "n_positive": None}
    assert ref["splits"]["train"] == {"n_rows": "1-9", "n_subjects": "1-9", "n_positive": "1-9"}
    assert doc["s1"]["n_spans_hospital"] is None and doc["s1"]["n_spans_icu"] is None   # one span: hospital
    assert doc["withheld"] == fs.WITHHELD and "from 1 to 9" in doc["withheld"] and "null" in doc["withheld"]
    raw = fs.score_configs(meds, export, work)              # the raw result keeps every exact count
    assert raw["tasks"]["t1"]["configs"][sha("reference")]["splits"]["held_out"]["n_rows"] == 1
