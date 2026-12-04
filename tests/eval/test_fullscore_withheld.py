"""What the scores file withholds so that no count from 1 to 9 leaves the cluster, nor anything that narrows it
(eval/fullscore.py, ``withhold``; analysis plan §3: "Every count from 1 to 9 leaves the cluster as '1-9'").

- A task's reference writes its sizes. Its per-split counts add up to its totals, and the two kinds of S1 span add
  up to their number: written as they are, one banded cell next to exact ones is their difference
  (``withhold_splits``, ``withhold_span_kinds``). The tests enumerate every small case and check, as an attacker who
  knows the rule would, that the published values never determine a count from 1 to 9: neither a cell nor a sum of
  cells (the rows of two splits are a count too).
- A config that is not its task's reference writes no size, and its comparison with the reference only when no cell
  of it and none of its own counts is from 1 to 9, nor those of an entry linked to it (``comparison_small``,
  ``linked_withheld``). Review G1, finding 0: an identity between a config's rows, the reference's rows and the
  counts of their comparison gave a count from 1 to 9 back, and so did the rows S1 leaves out. The tests solve every
  identity as the attacker: over every world of a grid, the worlds that the scores file writes the same way give
  each protected count every value from 1 to 9 that the worlds with the same base give it, the base being what the
  references' written entries and the equal flags tell, whatever the rule for configs. Each part of the rule (the
  config's own counts, the keys, the links between entries) has a test with teeth: without it, the same attacker
  narrows a count; and so does the attacker of the rule before the review."""

import dataclasses
import itertools
import json
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import polars as pl
import pytest

from clinforma.eval import fullscore as fs

SPLITS = ("train", "tuning", "held_out")


def entry(rows: tuple[int, int, int], positives: tuple[int, int, int] = (0, 0, 0),
          subjects: tuple[int, int, int] | None = None) -> dict:
    """A raw reference entry as score_configs gives it, with the per-split counts of each size."""
    subjects = rows if subjects is None else subjects
    sizes = {"n_rows": rows, "n_subjects": subjects, "n_positive": positives}
    return {"reference": True, "runs": True, **{f: sum(v) for f, v in sizes.items()},
            "splits": {sp: {f: sizes[f][i] for f in sizes} for i, sp in enumerate(SPLITS)},
            "one_label": False, "digest": "d", "equal": True}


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
        s1 = fs.publish(fs.withhold_span_kinds({"n_spans": h + i, "n_spans_hospital": h, "n_spans_icu": i}))
        return s1["n_spans"], s1["n_spans_hospital"], s1["n_spans_icu"]

    assert_no_small_count_is_determined(published, cases(2), kinds)
    assert published((1200, 140)) == (1340, 1200, 140)                 # no small kind: both written
    assert published((1200, 4)) == (1204, None, None)


# ---------------------------------------------------------------------------
# What each entry writes
# ---------------------------------------------------------------------------

def row_counts(common: int, only_ref: int, only_cfg: int, differs: int) -> dict:
    """``row_diff``'s counts when each side has one row per patient and prediction time: a key both sides have
    holds a row both have (the same label) or a label change; a key of one side holds a row only that side has."""
    n_ref, n_cfg = common + only_ref + differs, common + only_cfg + differs
    return {"n_reference": n_ref, "n_config": n_cfg, "common": common, "only_reference": only_ref,
            "only_config": only_cfg, "label_differs": differs, "keys_reference": n_ref, "keys_config": n_cfg,
            "keys_shared": common + differs, "keys_agree": common}


def sizes(rows: int, positives: int, subjects: int | None = None, split: str = "train") -> dict:
    """A raw entry's sizes: every row in one split (``split``), one subject per row unless ``subjects``."""
    one = {"n_rows": rows, "n_subjects": rows if subjects is None else subjects, "n_positive": positives}
    zero = {"n_rows": 0, "n_subjects": 0, "n_positive": 0}
    return {**one, "splits": {sp: one if sp == split else zero for sp in SPLITS},
            "one_label": rows > 0 and positives in (0, rows)}


def reference_entry(rows: int, positives: int = 0, digest: str = "R") -> dict:
    """A raw reference entry as score_configs gives it."""
    c = row_counts(rows, 0, 0, 0)
    return {"reference": True, "runs": True, **sizes(rows, positives), "digest": digest,
            **fs._comparison(c, digest, digest), "cells": fs.comparison_cells(c),
            **fs._comparison(c, digest + "1", digest + "1", "_s1")}


def config_entry(counts: dict, rows: int, positives: int = 0, subjects: int | None = None, digest: str = "X",
                 ref_digest: str = "R") -> dict:
    """A raw entry of a config that is not its task's reference, as score_configs gives it: ``counts`` are
    ``row_diff``'s; no S1 span, so the S1 comparison is the strict one. Equal rows give the reference's digest."""
    equal = not (counts["only_reference"] or counts["only_config"] or counts["label_differs"])
    d = ref_digest if equal else digest
    return {"reference": False, "runs": True, **sizes(rows, positives, subjects), "digest": d,
            **fs._comparison(counts, d, ref_digest), "cells": fs.comparison_cells(counts),
            **fs._comparison(counts, d + "1", ref_digest + "1", "_s1")}


def task(reference: dict, configs: dict, ref: str = "r") -> dict:
    return {"reference": ref, "reference_runs": True, "configs": {ref: reference, **configs}}


def written(tasks: dict) -> dict:
    return fs.publish(fs.withhold(tasks))


def test_a_reference_writes_its_sizes_and_any_other_config_none():
    raw = {"t": task(reference_entry(4000, 700), {
        "x": config_entry(row_counts(3900, 100, 250, 0), 4150, 690),                 # nothing small: written
        "b": {"reference": False, "runs": False, "error_type": "ValueError"}})}
    raw["t"]["configs"]["x"]["equal_alternatives"] = raw["t"]["configs"]["x"]["equal_alternatives_s1"] = []
    doc = written(raw)["t"]["configs"]
    ref, x = doc["r"], doc["x"]
    assert set(ref) == set(fs.REFERENCE_FIELDS) - {"equal_alternatives", "equal_alternatives_s1"}
    assert (ref["n_rows"], ref["n_positive"], ref["one_label"], ref["comparison_withheld"]) == (4000, 700, False, False)
    assert (ref["n_only_reference"], ref["jaccard_rows"], ref["equal_s1"]) == (0, 1.0, True)
    assert set(x) == set(fs.CONFIG_FIELDS)
    assert (x["n_only_reference"], x["n_only_config"], x["n_label_differs"], x["comparison_withheld"]) == (
        100, 250, 0, False)
    assert x["jaccard_rows"] == fs.floor3(3900, 4250) and (x["equal"], x["equal_s1"]) == (False, False)
    for e in (ref, x):                          # nothing under S1 but equal_s1 and equal_alternatives_s1
        assert not {k for k in e if k.endswith("_s1")} - {"equal_s1", "equal_alternatives_s1"}
        assert "cells" not in e and "n_rows_removed_s1" not in e and "digest_s1" not in e
    assert doc["b"] == {"reference": False, "runs": False, "error_type": "ValueError"}
    assert "n_rows" in raw["t"]["configs"]["x"] and "cells" in raw["t"]["configs"]["x"]   # the raw entry stays


TRIGGERS = [*(("cell", c) for c in fs.CELLS),
            *(("count", (part, f)) for part in ("total", *SPLITS) for f in ("n_rows", "n_subjects", "n_positive",
                                                                          "negatives"))]


@pytest.mark.parametrize("kind,name", TRIGGERS, ids=[str(t[1]) for t in TRIGGERS])
def test_each_cell_and_each_count_of_the_config_from_1_to_9_withholds_its_comparison(kind, name):
    """Every cell of the comparison and every count of the config (rows, subjects, positives, negatives; in all and
    per split) is a cell of the rule on its own: at 5, beside counts that are 0 or at least 10, the comparison is
    withheld; at 50 it is written."""
    def raw(value: int) -> dict:
        cells = {c: 100 for c in fs.CELLS}
        split = {"n_rows": 300, "n_subjects": 200, "n_positive": 100}
        e = {"reference": False, "runs": True, "n_rows": 900, "n_subjects": 600, "n_positive": 300,
             "splits": {sp: dict(split) for sp in SPLITS}, "one_label": False, "digest": "X", "equal": False,
             "n_only_reference": 100, "n_only_config": 100, "n_label_differs": 100, "jaccard_rows": 0.333,
             "jaccard_keys": 0.5, "label_agreement": 0.5, "equal_s1": False, "cells": cells}
        if kind == "cell":
            cells[name] = value
        else:
            part, f = name
            counts = e if part == "total" else e["splits"][part]
            if f == "negatives":
                counts["n_positive"] = counts["n_rows"] - value
            else:
                counts[f] = value
        return {"t": task(reference_entry(1000, 400), {"x": e})}

    small, plain = (written(raw(v))["t"]["configs"]["x"] for v in (5, 50))
    assert small["comparison_withheld"] is True and plain["comparison_withheld"] is False
    assert all(small[f] is None for f in fs.COMPARED if f != "equal") and small["equal"] is False
    assert (plain["n_only_reference"], plain["jaccard_rows"]) == (100, 0.333)


def test_a_config_whose_rows_equal_the_reference_s_writes_its_comparison_whatever_its_counts():
    """Its comparison (0, 0, 0 and 1.0) tells nothing that its equal flag does not, even when the reference has a
    count from 1 to 9 (its own sizes are the reference's, which are written)."""
    for rows in (4000, 5):
        doc = written({"t": task(reference_entry(rows, 0), {"x": config_entry(row_counts(rows, 0, 0, 0), rows)})})
        x = doc["t"]["configs"]["x"]
        assert (x["equal"], x["comparison_withheld"], x["n_only_reference"], x["jaccard_rows"]) == (True, False, 0, 1.0)
        assert "n_rows" not in x and doc["t"]["configs"]["r"]["n_rows"] == fs.small(rows)


def test_a_config_without_a_comparison_writes_none_and_says_nothing_was_withheld():
    raw = {"t": {"reference": "r", "reference_runs": False, "configs": {
        "r": {"reference": True, "runs": False, "error_type": "ValueError"},
        "x": {**config_entry(row_counts(3, 0, 0, 0), 3), **fs._comparison(None, "X", None), "cells": None,
              **fs._comparison(None, "X1", None, "_s1")}}}}
    x = written(raw)["t"]["configs"]["x"]
    assert x["comparison_withheld"] is None and x["equal"] is None and "n_rows" not in x
    assert fs.linked_withheld(raw) == set()


def test_the_alternatives_block_holds_no_size():
    raw = {"t": {**task(reference_entry(4000), {"a": config_entry(row_counts(3996, 4, 0, 0), 3996)}),
                 "alternatives": {"k.small": {"sha": "a", "runs": True, "equal": False, "equal_s1": False,
                                              "n_rows": 3996},             # an older raw form: not written
                                  "k.broken": {"sha": "b", "runs": False, "error_type": "ValueError"}}}}
    out = written(raw)["t"]["alternatives"]
    assert out == {"k.small": {"sha": "a", "runs": True, "equal": False, "equal_s1": False},
                   "k.broken": {"sha": "b", "runs": False, "error_type": "ValueError"}}


# ---------------------------------------------------------------------------
# The attacker (review G1, finding 0)
# ---------------------------------------------------------------------------

SMALL = set(range(1, 10))


def base_of(doc: dict) -> str:
    """What the attacker knows whatever the rule for configs: each task's reference as written, every entry's equal
    flags, and which entries of a task have the same rows (their digests)."""
    out = {}
    for t, x in doc.items():
        same = defaultdict(list)
        for s, e in x["configs"].items():
            same[e.get("digest")].append(s)
        out[t] = {"reference": x["configs"][x["reference"]],
                  "equal": {s: (e.get("equal"), e.get("equal_s1")) for s, e in x["configs"].items()},
                  "same_rows": sorted(sorted(g) for d, g in same.items() if d)}
    return json.dumps(out, sort_keys=True)


def narrowings(worlds, tasks_of, protected, rule=None) -> tuple[list, int]:
    """The attacker's test. For every world and every protected count of it from 1 to 9: the values from 1 to 9 the
    count takes over the worlds that ``rule`` (default ``fs.withhold``) writes the same way, against those it takes
    over the worlds with the same base (``base_of``). Returns the (world, count) pairs that the written values
    narrow, and the number of pairs checked."""
    seen = []
    for w in worlds:
        tasks = tasks_of(w)
        doc = written(tasks)
        view = doc if rule is None else fs.publish(rule(tasks))
        seen.append((w, json.dumps(view, sort_keys=True), base_of(doc), protected(w)))
    by_view, by_base = defaultdict(lambda: defaultdict(set)), defaultdict(lambda: defaultdict(set))
    for _, v, b, q in seen:
        for name, value in q.items():
            by_view[v][name].add(value)
            by_base[b][name].add(value)
    found, checked = [], 0
    for w, v, b, q in seen:
        for name, value in q.items():
            if value in SMALL:
                checked += 1
                if by_view[v][name] & SMALL != by_base[b][name] & SMALL:
                    found.append((w, name))
    return found, checked


@dataclasses.dataclass(frozen=True)
class Pair:
    """One config against its task's reference, one row per patient and prediction time, by label: the rows both
    have with the same label (``common_pos``, ``common_neg``), the rows only the reference has (``ref_pos``,
    ``ref_neg``), only the config has (``cfg_pos``, ``cfg_neg``), and the label changes (``down``: positive for the
    reference and negative for the config; ``up``: the other way)."""
    common_pos: int = 0
    common_neg: int = 0
    ref_pos: int = 0
    ref_neg: int = 0
    cfg_pos: int = 0
    cfg_neg: int = 0
    down: int = 0
    up: int = 0

    def cells(self) -> dict[str, int]:
        return {"common": self.common_pos + self.common_neg, "only_reference": self.ref_pos + self.ref_neg,
                "only_config": self.cfg_pos + self.cfg_neg, "label_differs": self.down + self.up}

    def reference(self) -> tuple[int, int]:
        """Its rows and positives."""
        c = self.cells()
        return c["common"] + c["only_reference"] + c["label_differs"], self.common_pos + self.ref_pos + self.down

    def config(self) -> tuple[int, int]:
        c = self.cells()
        return c["common"] + c["only_config"] + c["label_differs"], self.common_pos + self.cfg_pos + self.up

    def tasks(self) -> dict:
        c, (rows, positives) = self.cells(), self.config()
        counts = row_counts(c["common"], c["only_reference"], c["only_config"], c["label_differs"])
        return {"t": task(reference_entry(*self.reference()), {"x": config_entry(counts, rows, positives)})}

    def protected(self) -> dict[str, int]:
        """The counts the scores file must not give back or narrow: the comparison's cells (the keys are the rows
        here) and the config's rows, positives and negatives."""
        rows, positives = self.config()
        return {**self.cells(), "config_rows": rows, "config_positive": positives,
                "config_negative": rows - positives}


def item_14(tasks: dict) -> dict:
    """The rule before review G1 (item 14), for the tests with teeth: every config wrote its sizes and its strict and
    S1 comparisons, banded, and withheld its sizes and indices only when a count of rows only one side has, or of
    label changes, was from 1 to 9."""
    out = {}
    for t, x in tasks.items():
        configs = {}
        for s, e in x["configs"].items():
            e = {k: v for k, v in e.items() if k != "cells"}
            if not e.get("reference") and e.get("runs") and any(fs._is_small(e[f]) for f in fs.DIFF_COUNTS):
                e.update({f: None for f in (*fs.INDICES, *fs.SIZES, "one_label", "splits")})
            configs[s] = e
        out[t] = {**x, "configs": configs}
    return out


TOTALS = 13


def test_no_identity_over_a_comparison_gives_back_or_narrows_a_count_from_1_to_9():
    """Every world of one config against its reference with up to 13 rows in each cell (the rows both have, only
    the reference has, only the config has, the label changes; the reference's rows negative): what the scores file
    writes tells no count from 1 to 9 of the comparison or of the config more than the reference's written entry and
    the equal flags do. The rule before the review gave some back: finding 0's case, a config that keeps 5 of the
    reference's 15 rows, was "1-9" beside the 10 rows only the reference has and the reference's 15."""
    worlds = [Pair(common_neg=c, ref_neg=r, cfg_neg=x, up=d)
              for c, r, x, d in itertools.product(range(TOTALS + 1), repeat=4)]
    found, checked = narrowings(worlds, Pair.tasks, Pair.protected)
    assert not found and checked > 50_000
    found, _ = narrowings(worlds, Pair.tasks, Pair.protected, rule=item_14)
    assert (Pair(common_neg=5, ref_neg=10), "config_rows") in found
    assert (Pair(common_neg=5, ref_neg=10), "common") in found


def test_the_config_s_own_counts_are_cells_of_the_rule():
    """With labels: the reference's positives minus the rows only it has and the label changes are positives that
    the config keeps, and once its comparison is written its rows are known, so its positives would tell its
    negatives. Every world of a grid of the eight cells by label passes; without the config's own counts in the rule,
    a config that keeps 5 of the reference's 15 positives (and drops the 10 others, every count 0 or at least 10) has
    its positives narrowed to 5 or more."""
    grid = (0, 5, 10)
    worlds = [Pair(cp, cn, rp, rn, xp, xn, d, u)
              for cp, cn, rp, rn, d, u in itertools.product(grid, repeat=6)
              for xp, xn in itertools.product((0, 3, 10), repeat=2)]
    found, checked = narrowings(worlds, Pair.tasks, Pair.protected)
    assert not found and checked > 5000
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(fs, "config_counts", lambda e: [])
        found, _ = narrowings(worlds, Pair.tasks, Pair.protected)
    assert (Pair(common_pos=5, common_neg=10, ref_pos=10), "config_positive") in found


def test_a_count_of_keys_from_1_to_9_is_a_cell_of_the_rule_too():
    """Rows are multisets: a config can add few patient-time keys with many rows each, so that every count of rows
    is 0 or at least 10 while the keys only it has are from 1 to 9. The Jaccard index of the keys would give them
    back; the keys are cells of the rule, and without them the attacker reads them."""
    def tasks_of(w):
        common, only_ref, keys, rows = w                # the config's rows only it has: ``rows`` at ``keys`` keys
        counts = {**row_counts(common, only_ref, rows, 0), "keys_config": common + keys}
        return {"t": task(reference_entry(common + only_ref), {"x": config_entry(counts, common + rows, 0,
                                                                                 subjects=common + keys)})}

    worlds = [(100, only_ref, keys, rows) for only_ref in (0, 10, 20) for rows in (0, *range(10, 31))
              for keys in range(min(rows, 12) + 1) if (keys == 0) == (rows == 0)]
    protected = lambda w: {"keys_only_config": w[2], "only_config": w[3]}      # noqa: E731
    found, checked = narrowings(worlds, tasks_of, protected)
    assert not found and checked > 500
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(fs, "CELLS", tuple(c for c in fs.CELLS if not c.startswith("keys")))
        found, _ = narrowings(worlds, tasks_of, protected)
    assert ((100, 10, 3, 30), "keys_only_config") in found


def test_an_entry_linked_to_one_with_a_count_from_1_to_9_is_withheld_with_it():
    """The same config in two tasks has the same rows in both, and two configs with the same rows in one task have
    the same counts: one written comparison gives the config's rows (the reference's minus the rows only it has plus
    those only the config has), and in the other task the rows only the config has minus the rows only that
    reference has are then known. Here both references have 20 rows; x keeps ``c1`` of the first's and ``c2`` of
    the second's, and y is another config with x's rows in the first task. Every world passes; without the links,
    or with the config link alone (y is written and gives x's rows), the attacker narrows the second comparison."""
    def tasks_of(w):
        n, c1, c2 = w
        x1 = config_entry(row_counts(c1, 20 - c1, n - c1, 0), n, digest="X1", ref_digest="R1")
        x2 = config_entry(row_counts(c2, 20 - c2, n - c2, 0), n, digest="X2", ref_digest="R2")
        return {"t1": task(reference_entry(20, digest="R1"), {"x": x1, "y": dict(x1)}),
                "t2": task(reference_entry(20, digest="R2"), {"x": x2})}

    worlds = [(n, c1, c2) for n in range(36) for c1 in (0, 10, 20) for c2 in range(21) if c1 <= n and c2 <= n]

    def protected(w):
        n, c1, c2 = w
        return {"config_rows": n, "t1.common": c1, "t1.only_config": n - c1, "t1.only_reference": 20 - c1,
                "t2.common": c2, "t2.only_config": n - c2, "t2.only_reference": 20 - c2}

    found, checked = narrowings(worlds, tasks_of, protected)
    assert not found and checked > 1000
    for links in (lambda t, s, e: [], lambda t, s, e: [("config", s)]):
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(fs, "_links", links)
            found, _ = narrowings(worlds, tasks_of, protected)
        assert ((25, 10, 20), "t2.only_config") in found          # 15 and 10 written in t1: 5 in t2, or more


def test_digests_are_keyed_per_task():
    """Equal rows give equal digests within a task only: across tasks an equal digest would link an entry to
    another task's, which the links of the rule do not follow (``fs.task_digest``)."""
    salt = bytes(32)
    a, b = fs.task_digest(salt, "t1", "d" * 64), fs.task_digest(salt, "t2", "d" * 64)
    assert a != b and a == fs.task_digest(salt, "t1", "d" * 64) and len(a) == 64
    assert fs.task_digest(bytes([1] * 32), "t1", "d" * 64) != a                   # and with the salt


# ---------------------------------------------------------------------------
# The real pipeline: synthetic shards, labels and compare (the cases of finding 0)
# ---------------------------------------------------------------------------

T0 = datetime(2150, 1, 1)
H_IN, H_OUT = "HOSPITAL_ADMISSION//EW EMER.", "HOSPITAL_DISCHARGE//HOME"
SUBJECTS = list(range(1, 101))
SHARDS = {("train", "0"): SUBJECTS[:40], ("train", "1"): SUBJECTS[40:70], ("tuning", "0"): SUBJECTS[70:85],
          ("held_out", "0"): SUBJECTS[85:]}


def at(day: int, hour: int = 0) -> datetime:
    return T0 + timedelta(days=day, hours=hour)


def events(sid: int) -> list[tuple]:
    out = [(sid, at(0), H_IN), (sid, at(1), H_OUT)]
    if sid == 7:                      # two hospital stays that meet at one minute: an S1 span from day 8 to day 15
        out += [(7, at(8), H_IN), (7, at(9, 10), H_OUT), (7, at(9, 10), H_IN), (7, at(15), H_OUT)]
    return out


REF = [(s, at(1), s % 3 == 0) for s in SUBJECTS]
REF_NEGATIVE = [(s, at(1), False) for s in SUBJECTS]
ROWS = {
    "ref": REF,
    "keeps_five": REF[:5],                       # A: 5 of the reference's 100 rows, every count of rows 0 or >= 10
    "small_ref": REF[:5],                        # R: a reference of 5 rows ...
    "big_alt": REF,                              # ... and an alternative of 100 that holds them
    "ref_neg": REF_NEGATIVE,
    # B: 80 of the reference's rows, 12 rows of its own and 3 more in subject 7's S1 span: S1 leaves 3 rows out of
    # the config and none of the reference
    "cfg_b": REF_NEGATIVE[20:] + [(s, at(2), False) for s in SUBJECTS[40:52]]
             + [(7, at(10), False), (7, at(11), False), (7, at(12), False)],
}
TEXT = {k: f"kind: {k}\n" for k in ROWS}
SHA = {k: fs.config_sha(t) for k, t in TEXT.items()}


def run(cfg: str, shard: Path) -> pl.DataFrame:
    rows = ROWS[cfg.split("kind: ")[1].strip()]
    subjects = set(pl.read_parquet(shard, columns=["subject_id"])["subject_id"].to_list())
    rows = [r for r in rows if r[0] in subjects]
    return pl.DataFrame({"subject_id": [r[0] for r in rows], "prediction_time": [r[1] for r in rows],
                         "label": [r[2] for r in rows]},
                        schema={"subject_id": pl.Int64, "prediction_time": pl.Datetime("us"), "label": pl.Boolean})


def meds(root: Path) -> Path:
    for (split, shard), sids in SHARDS.items():
        (root / "data" / split).mkdir(parents=True, exist_ok=True)
        ev = [e for s in sids for e in events(s)]
        pl.DataFrame({"subject_id": [e[0] for e in ev], "time": [e[1] for e in ev], "code": [e[2] for e in ev],
                      "numeric_value": [None] * len(ev)},
                     schema={"subject_id": pl.Int64, "time": pl.Datetime("us"), "code": pl.Utf8,
                             "numeric_value": pl.Float32}).write_parquet(root / "data" / split / f"{shard}.parquet")
    (root / "metadata").mkdir(parents=True, exist_ok=True)
    (root / "metadata" / "dataset.json").write_text(json.dumps({"dataset_name": "SYN", "dataset_version": "0"}))
    return root


def export(root: Path, tasks: dict[str, tuple[str, dict[str, str]]], finals: dict[str, tuple[str, str]]) -> Path:
    """An export: per task its reference and alternatives (key -> config), and one run per final (label -> task and
    config); references only when there is no run."""
    manifest = {"format": fs.FORMAT, "batch": "syn" if finals else None, "batch_path": "x" if finals else None,
                "git_commit": "abc", "exported_at": "t", "heldout": False, "run_limit": None,
                "task_root": None if finals else "eval/tasks/dev", "references_only": not finals,
                "tasks": {t: {"folder": f"x/{t}", "reference": SHA[ref], "alternatives": {k: SHA[a] for k, a in
                                                                                          alts.items()},
                              **({} if finals else {"second_reference": None})}
                          for t, (ref, alts) in tasks.items()},
                "runs": [{"label": label, "system": "single", "task_id": t, "run_index": 0, "run_id": label,
                          "audited": False, "final": SHA[cfg], "pre_audit": None}
                         for label, (t, cfg) in finals.items()]}
    names = {ref for ref, _ in tasks.values()} | {a for _, alts in tasks.values() for a in alts.values()} | {
        cfg for _, cfg in finals.values()}
    return fs.write_export(root, manifest, {SHA[n]: TEXT[n] for n in names})


@pytest.fixture
def scored(tmp_path, monkeypatch):
    """compare's scores file and raw result for each case of finding 0 on synthetic shards."""
    monkeypatch.setattr(fs, "code_commit", lambda: "abc1234")
    root, work = meds(tmp_path / "meds"), tmp_path / "work"
    cases = {
        "A": export(tmp_path / "a", {"t": ("ref", {})}, {"single": ("t", "keeps_five")}),
        "R": export(tmp_path / "r", {"t": ("small_ref", {"k.alt": "big_alt"})}, {}),
        "B": export(tmp_path / "b", {"t": ("ref_neg", {})}, {"single": ("t", "cfg_b")}),
    }
    out = {}
    for name, ex in cases.items():
        fs.make_rows(root, ex, work, run=run, log=lambda *_: None)
        doc = fs.compare(root, ex, work, tmp_path / f"{name}.json", log=lambda *_: None)
        out[name] = (json.loads((tmp_path / f"{name}.json").read_text()), fs.score_configs(root, ex, work))
        assert out[name][0] == doc
    return out


def solved(doc: dict) -> dict[str, int]:
    """The attacker on a written scores file: every identity between a written reference's rows, a config's rows and
    a written comparison (the rows both have, the config's rows, the reference's rows), and between the strict and
    the S1 counts and the rows S1 leaves out of the config and of the reference, solved wherever its terms are
    exact."""
    def exact(x):
        return x if isinstance(x, int) and not isinstance(x, bool) else None

    out = {}
    for t, x in doc["tasks"].items():
        ref = x["configs"][x["reference"]]
        n_ref, ref_removed = exact(ref.get("n_rows")), exact(ref.get("n_rows_removed_s1"))
        for s, e in x["configs"].items():
            if e.get("reference") or not e.get("runs"):
                continue
            name = f"{t}.{s[:8]}"
            only_ref, only_cfg, differs = (exact(e.get(f)) for f in fs.DIFF_COUNTS)
            rows, removed = exact(e.get("n_rows")), exact(e.get("n_rows_removed_s1"))
            if None not in (n_ref, only_ref, only_cfg, differs):
                out[f"{name}.common"] = n_ref - only_ref - differs
                out[f"{name}.rows"] = n_ref - only_ref + only_cfg
            if None not in (rows, only_ref, only_cfg):
                out[f"{name}.reference_rows"] = rows - only_cfg + only_ref
            s1 = [exact(e.get(f + "_s1")) for f in ("n_only_config", "n_only_reference")]
            if None not in (only_ref, only_cfg, *s1):
                moved = (only_cfg - only_ref) - (s1[0] - s1[1])      # the rows S1 leaves out: config's - reference's
                if ref_removed is not None:
                    out[f"{name}.removed_s1"] = ref_removed + moved
                if removed is not None:
                    out[f"{name}.reference_removed_s1"] = removed - moved
    return out


def item_14_doc(raw: dict, removed: dict[str, int] | None = None) -> dict:
    """The scores file that the rule before the review would have written from ``raw``, with the rows S1 leaves out
    of the entries ``removed`` gives (sha -> rows), which it wrote and the raw result no longer counts."""
    tasks = item_14(raw["tasks"])
    for x in tasks.values():
        for s, e in x["configs"].items():
            if s in (removed or {}) and (e.get("reference") or e.get("n_rows") is not None):
                e["n_rows_removed_s1"] = removed[s]
    return {"tasks": fs.publish(tasks)}


def test_compare_writes_nothing_that_gives_back_a_count_of_finding_0(scored):
    """Case A: a config with 5 of the reference's 100 rows; case R: a reference of 5 rows beside an alternative of
    100 that holds them; case B: S1 leaves 3 rows out of a config and none out of the reference, every count of the
    comparison 10 or more. The scores file writes no size of a config that is not the reference and nothing under S1
    but the equal flags, and every identity it leaves solvable gives 0 or at least 10. The rule before the review,
    on the same raw results, gives 5, 5 and 3 back."""
    for name, (doc, _) in scored.items():
        for x in doc["tasks"].values():
            for e in x["configs"].values():
                if not e.get("reference"):
                    assert not {*fs.SIZES, "splits", "one_label"} & set(e), (name, e)
                assert not {k for k in e if k.endswith("_s1")} - {"equal_s1", "equal_alternatives_s1"}, (name, e)
            for a in x.get("alternatives", {}).values():
                assert set(a) <= set(fs.ALTERNATIVE_FIELDS), (name, a)
        assert set(doc["s1"]) == {"n_spans", "n_spans_hospital", "n_spans_icu"}
        assert not {k: v for k, v in solved(doc).items() if v in SMALL}, (name, solved(doc))
    a, r, b = (scored[n][0]["tasks"]["t"] for n in "ARB")
    x = a["configs"][SHA["keeps_five"]]
    assert (x["comparison_withheld"], x["n_only_reference"], x["jaccard_rows"], x["equal"]) == (True, None, None, False)
    assert solved(item_14_doc(scored["A"][1]))[f"t.{SHA['keeps_five'][:8]}.rows"] == 5
    ref, alt = r["configs"][SHA["small_ref"]], r["configs"][SHA["big_alt"]]
    assert (ref["n_rows"], alt["comparison_withheld"], alt["n_only_config"]) == ("1-9", True, None)
    assert r["alternatives"] == {"k.alt": {"sha": SHA["big_alt"], "runs": True, "equal": False, "equal_s1": False}}
    assert solved(item_14_doc(scored["R"][1]))[f"t.{SHA['big_alt'][:8]}.reference_rows"] == 5
    cfg = b["configs"][SHA["cfg_b"]]
    assert (cfg["comparison_withheld"], cfg["n_only_reference"], cfg["n_only_config"], cfg["n_label_differs"]) == (
        False, 20, 15, 0)
    assert solved(scored["B"][0]) == {f"t.{SHA['cfg_b'][:8]}.common": 80, f"t.{SHA['cfg_b'][:8]}.rows": 95}
    raw_b = scored["B"][1]["tasks"]["t"]["configs"][SHA["cfg_b"]]
    assert (raw_b["n_only_config"], raw_b["n_only_config_s1"]) == (15, 12)      # 3 rows of its own in the span
    before = solved(item_14_doc(scored["B"][1], removed={SHA["cfg_b"]: 3, SHA["ref_neg"]: 0}))
    assert before[f"t.{SHA['cfg_b'][:8]}.removed_s1"] == 3


def test_compare_writes_the_withheld_cells_as_null_and_says_why(tmp_path):
    from tests.eval.test_fullscore import fake_meds, fake_run, quiet, sha, write_export
    meds_root = fake_meds(tmp_path / "meds")
    ex = write_export(tmp_path / "export", {"single": "reference", "fixed": "missing_row"},
                      alternatives={"a.same": "ref_again"})
    work = tmp_path / "work"
    fs.make_rows(meds_root, ex, work, run=fake_run, log=quiet)
    doc = fs.compare(meds_root, ex, work, tmp_path / "s.json", log=quiet)
    c = doc["tasks"]["t1"]["configs"]
    ref, miss, alt = c[sha("reference")], c[sha("missing_row")], c[sha("ref_again")]
    assert ref["splits"]["held_out"] == ref["splits"]["tuning"] == {"n_rows": None, "n_subjects": None,
                                                                    "n_positive": None}
    assert ref["splits"]["train"] == {"n_rows": "1-9", "n_subjects": "1-9", "n_positive": "1-9"}
    assert (miss["comparison_withheld"], miss["n_only_reference"], miss["jaccard_rows"]) == (True, None, None)
    assert (alt["comparison_withheld"], alt["n_only_reference"], alt["jaccard_rows"]) == (False, 0, 1.0)   # equal
    assert doc["s1"]["n_spans_hospital"] is None and doc["s1"]["n_spans_icu"] is None   # one span: hospital
    assert doc["withheld"] == fs.WITHHELD and "from 1 to 9" in doc["withheld"] and "null" in doc["withheld"]
    raw = fs.score_configs(meds_root, ex, work)              # the raw result keeps every exact count
    assert raw["tasks"]["t1"]["configs"][sha("reference")]["splits"]["held_out"]["n_rows"] == 1
    assert raw["tasks"]["t1"]["configs"][sha("missing_row")]["cells"]["only_reference"] == 1
