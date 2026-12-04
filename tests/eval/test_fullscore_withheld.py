"""What the scores file withholds so that no count from 1 to 9 can be given back by addition (eval/fullscore.py,
``withhold``; analysis plan §3: "Every count from 1 to 9 leaves the cluster as '1-9'").

The per-split counts add up to their totals, and the two kinds of S1 span add up to their number. Written as they
are, one banded cell next to exact ones is their difference. The tests enumerate every small case and check, as an
attacker who knows the rule would, that the published values never determine a count from 1 to 9: neither a cell
nor a sum of cells (the rows of two splits are a count too).

A config's comparison with its reference (``withhold_comparison``; finding A-1): an overlap index next to one exact
count, or the config's sizes next to the reference's, would narrow a count of rows only one side has, or of label
changes, from 1 to 9. The tests check, again as the attacker, that what is written tells nothing more about such a
count than the reference's sizes do, and pin what stays open."""

import dataclasses
import itertools
import json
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


# ---------------------------------------------------------------------------
# A config's comparison with its reference (fs.withhold_comparison): the residual channels of finding A-1
# ---------------------------------------------------------------------------

def row_counts(common: int, only_ref: int, only_cfg: int, differs: int) -> dict:
    """``row_diff``'s counts when each side has one row per patient and prediction time: a key both sides have
    holds a row both have (the same label) or a label change; a key of one side holds a row only that side has."""
    n_ref, n_cfg = common + only_ref + differs, common + only_cfg + differs
    return {"n_reference": n_ref, "n_config": n_cfg, "common": common, "only_reference": only_ref,
            "only_config": only_cfg, "label_differs": differs, "keys_reference": n_ref, "keys_config": n_cfg,
            "keys_shared": common + differs, "keys_agree": common}


@dataclasses.dataclass(frozen=True)
class World:
    """One config against its task's reference, in rows (one per patient and prediction time). Outside the S1
    spans: the rows both have with the same label (``common``), the rows only the reference has (``ref``), only the
    config has (``cfg``), and the label changes (``diff``); ``*_at``: the same at the spans' keys, which S1 leaves
    out of both sides; ``held``: rows both have, in the held_out split. The reference's rows are negative; the
    config is positive at its label changes, and the rows only it has lie in tuning, so that a size of the config,
    if it were written, would tell a count."""
    common: int = 0
    ref: int = 0
    cfg: int = 0
    diff: int = 0
    common_at: int = 0
    ref_at: int = 0
    cfg_at: int = 0
    diff_at: int = 0
    held: int = 0

    def comparisons(self) -> tuple[dict, dict]:
        """``row_diff``'s counts, strict and under S1."""
        both = self.common + self.held
        return (row_counts(both + self.common_at, self.ref + self.ref_at, self.cfg + self.cfg_at,
                           self.diff + self.diff_at),
                row_counts(both, self.ref, self.cfg, self.diff))

    def counts(self) -> dict[str, int]:
        """The config's counts as compare counts them (before the band), strict and under S1."""
        out = {}
        for x, c in zip(fs.COMPARISONS, self.comparisons()):
            out.update({f"n_only_reference{x}": c["only_reference"], f"n_only_config{x}": c["only_config"],
                        f"n_label_differs{x}": c["label_differs"]})
        return out


def _size(rows: int, positives: int = 0) -> dict:
    return {"n_rows": rows, "n_subjects": rows, "n_positive": positives}


def reference_entry(w: World) -> dict:
    n_ref, removed = w.comparisons()[0]["n_reference"], w.common_at + w.ref_at + w.diff_at
    return {"reference": True, "runs": True, **_size(n_ref),
            "splits": {"train": _size(n_ref - w.held), "tuning": _size(0), "held_out": _size(w.held)},
            "one_label": n_ref > 0, "digest": "R", **fs._comparison(row_counts(n_ref, 0, 0, 0), "R", "R"),
            "n_rows_removed_s1": removed, "digest_s1": "R1",
            **fs._comparison(row_counts(n_ref - removed, 0, 0, 0), "R1", "R1", "_s1")}


def config_entry(w: World) -> dict:
    strict, s1 = w.comparisons()
    n_cfg, positives, alone = strict["n_config"], w.diff + w.diff_at, w.cfg + w.cfg_at
    differ = [any(c[k] for k in ("only_reference", "only_config", "label_differs")) for c in (strict, s1)]
    digest, digest_s1 = "X" if differ[0] else "R", "X1" if differ[1] else "R1"     # equal rows, equal digests
    return {"reference": False, "runs": True, **_size(n_cfg, positives),
            "splits": {"train": _size(n_cfg - alone - w.held, positives), "tuning": _size(alone),
                       "held_out": _size(w.held)},
            "one_label": n_cfg > 0 and positives in (0, n_cfg), "digest": digest,
            **fs._comparison(strict, digest, "R"),
            "n_rows_removed_s1": w.common_at + w.cfg_at + w.diff_at, "digest_s1": digest_s1,
            **fs._comparison(s1, digest_s1, "R1", "_s1")}


def raw_task(w: World) -> dict:
    """The world's task as ``score_configs`` gives it (exact counts): its reference ``r`` and its config ``x``."""
    return {"t": {"reference": "r", "reference_runs": True, "configs": {"r": reference_entry(w), "x": config_entry(w)}}}


def written(w: World) -> str:
    """The world's task as the scores file writes it: all an attacker reads of it."""
    return json.dumps(fs.publish(fs.withhold(raw_task(w)))["t"], sort_keys=True)


def test_a_count_from_1_to_9_withholds_its_comparison_s_indices_and_every_size_of_the_config():
    strict_only = World(common=4000, cfg=1500, ref_at=3, common_at=20)     # 3 rows only the reference has, at spans
    s1_only = World(common=4000, cfg=1500, ref=3, ref_at=40, common_at=20)  # 43 rows strictly, 3 under S1
    both = World(common=4000, cfg=1500, diff=2, common_at=20)               # 2 label changes, outside the spans
    plain = World(common=4000, cfg=1500, ref=12, ref_at=40, common_at=20)   # no count from 1 to 9
    for w, small in ((strict_only, {""}), (s1_only, {"_s1"}), (both, {"", "_s1"}), (plain, set())):
        task = raw_task(w)
        raw = task["t"]["configs"]["x"]
        x = fs.publish(fs.withhold(task))["t"]["configs"]["x"]
        for sfx in fs.COMPARISONS:
            for f in fs.INDICES:
                assert x[f + sfx] == (None if sfx in small else raw[f + sfx]), (w, f + sfx)
        for f in ("n_rows", "n_subjects", "n_positive", "n_rows_removed_s1", "one_label"):
            assert x[f] == (None if small else raw[f]), (w, f)
        assert all(v is None for c in x["splits"].values() for v in c.values()) is bool(small)
        assert {k: x[k] for k in w.counts()} == fs.publish(w.counts())        # the counts stay, banded
        assert (x["equal"], x["equal_s1"], x["digest"], x["digest_s1"]) == (False, False, "X", "X1")
        assert task == raw_task(w)                                            # the raw result is not changed
    ref = fs.publish(fs.withhold(raw_task(strict_only)))["t"]["configs"]["r"]
    assert (ref["n_rows"], ref["n_rows_removed_s1"], ref["one_label"], ref["jaccard_rows"]) == (4023, 23, True, 1.0)


def test_every_entry_but_the_reference_follows_the_rule_and_an_alternative_repeats_its_config_s_sizes():
    small, plain = World(common=4000, ref=4), World(common=3964, ref=40)     # one reference: 4,004 rows
    broken = {"reference": False, "runs": False, "error_type": "ValueError"}
    alt = {"runs": True, "n_rows": 1, "n_subjects": 1, "n_positive": 0, "equal": False, "equal_s1": False}
    raw = {"t": {"reference": "r", "reference_runs": True, "second_reference": "g",
                 "configs": {"r": reference_entry(small), "a": config_entry(small), "g": config_entry(small),
                             "s": config_entry(plain), "b": broken},
                 "alternatives": {"k.small": {"sha": "a", **alt}, "k.plain": {"sha": "s", **alt},
                                  "k.broken": {"sha": "b", "runs": False, "error_type": "ValueError"}}}}
    out = fs.publish(fs.withhold(raw))["t"]
    c = out["configs"]
    assert (c["r"]["n_rows"], c["r"]["jaccard_rows"]) == (4004, 1.0)               # the reference keeps its sizes
    for s in ("a", "g"):                                                      # an alternative, a second reference
        assert (c[s]["n_rows"], c[s]["jaccard_rows"], c[s]["n_only_reference"]) == (None, None, "1-9"), s
    assert (c["s"]["n_rows"], c["s"]["jaccard_rows"]) == (3964, fs.floor3(3964, 4004))    # a system's: nothing small
    assert out["alternatives"]["k.small"] == {"sha": "a", **alt, "n_rows": None, "n_subjects": None,
                                              "n_positive": None}
    assert (out["alternatives"]["k.plain"]["n_rows"], c["b"], out["alternatives"]["k.broken"]) == (
        3964, broken, raw["t"]["alternatives"]["k.broken"])
    unscored = {"t": {"reference": "r", "reference_runs": False, "configs": {
        "r": {"reference": True, "runs": False, "error_type": "ValueError"},
        "x": {**config_entry(small), **fs._comparison(None, "X", None), **fs._comparison(None, "X1", None, "_s1")}}}}
    assert fs.publish(fs.withhold(unscored))["t"]["configs"]["x"]["n_rows"] == 4000    # nothing compared: as before


MARGIN = 18
"""Every world whose union of rows is at most the sweep's size is checked against every world of at most that size
plus MARGIN: a world written as a checked one differs in its small count only (at most 8, twice for label changes)."""

PAIRS = [  # the small count, the exact count beside it (the third count is 0), its values, and the largest union
    ("ref", "cfg", (10, 1500), 3000),   # A-1: only the reference's beside only the config's, by a Jaccard index
    ("diff", "ref", (10, 1500), 3000),  # A-1: label changes beside only the reference's, by the label agreement
    ("cfg", "ref", (10,), 600), ("ref", "diff", (10,), 600), ("diff", "cfg", (10,), 600), ("cfg", "diff", (10,), 600),
    ("ref", None, (0,), 600), ("cfg", None, (0,), 600), ("diff", None, (0,), 600),
]


def rule(e: dict) -> dict:
    """What ``withhold`` does to one config entry."""
    return fs.withhold_splits(fs.withhold_comparison(e))


def sweep(small: str, exact: str | None, value: int, size: int, written_entry=rule) -> tuple[dict, list]:
    """Every world of the pair without S1 spans: what is written of it (the reference's rows, the config's entry)
    -> the values of the small count; and the checked worlds (a union of at most ``size`` rows) with what is
    written of them."""
    groups, checked = defaultdict(set), []
    for b in range(1, 10):
        for common in itertools.count():
            w = World(common=common, **{small: b, **({exact: value} if exact else {})})
            union = common + w.ref + w.cfg + 2 * w.diff
            if union > size + MARGIN:
                break
            out = (fs.small(w.comparisons()[0]["n_reference"]),
                   json.dumps(fs.publish(written_entry(config_entry(w))), sort_keys=True))
            groups[out].add(b)
            if union <= size:
                checked.append((w, out))
    return groups, checked


def left_by_the_reference(w: World, small: str, exact: str | None) -> set[int]:
    """The values the reference's rows leave a small count (not closed: the reference keeps its sizes). They are the
    rows both keep unchanged plus those only the reference has plus the label changes, so with the other of the last
    two exact, the small one is at most the reference's rows minus it."""
    if {small, exact} == {"ref", "diff"}:
        return set(range(1, min(9, w.comparisons()[0]["n_reference"] - getattr(w, exact)) + 1))
    return set(range(1, 10))


def test_one_exact_count_beside_one_from_1_to_9_tells_nothing_more_at_any_union_of_up_to_3000_rows():
    """Finding A-1: with one exact count beside one from 1 to 9, a floor3 index places their sum in a window of
    union/1000 rows, and a window's edge can fall inside the band, whatever the union. For each count in turn as the
    small one, beside each other one exact, and every union of rows up to 3,000 for the two cases of A-1 (so every
    index the floor gives there; up to 600 for the others), the attacker who knows the rule, the reference's rows
    and the exact count learns no more than the reference's rows tell (``left_by_the_reference``, which is 1 to 9
    unless the config keeps fewer than 9 of the reference's rows unchanged)."""
    for small, exact, values, size in PAIRS:
        for value in values:
            groups, checked = sweep(small, exact, value, size)
            assert len(checked) >= 9 * (size - 2 * value - 18), (small, exact, value)
            for w, out in checked:
                assert groups[out] == left_by_the_reference(w, small, exact), (small, exact, value, w)


def test_with_its_indices_written_the_same_attacker_narrows_the_count():
    """The test above has teeth: with the indices written (the config's sizes still withheld), the floor of an index
    narrows the small count at many unions, as finding A-1 says."""
    def indices_written(e: dict) -> dict:
        return {**rule(e), **{f + x: e[f + x] for f in fs.INDICES for x in fs.COMPARISONS}}

    for small, exact in (("ref", "cfg"), ("diff", "ref")):
        groups, checked = sweep(small, exact, 1500, 3000, indices_written)
        narrowed = [w for w, out in checked if groups[out] != left_by_the_reference(w, small, exact)]
        assert len(narrowed) > len(checked) // 2, (small, exact)


def with_count(w: World, name: str, v: int) -> World | None:
    """A world in which the count ``name`` (from 1 to 9 in ``w``) is ``v`` and everything else the scores file
    writes stays: the rows move between the count and the rows both keep unchanged, outside the spans and at their
    keys, so that the reference's rows and the rows S1 leaves out of it stay. None when too few rows can move."""
    part = {"n_only_reference": "ref", "n_only_config": "cfg", "n_label_differs": "diff"}[name.removesuffix("_s1")]
    out, at = getattr(w, part), getattr(w, part + "_at")
    if name.endswith("_s1"):              # the part outside the spans; the strict count stays as it is written
        new_out, new_at = v, (out + at - v if out + at >= 10 else min(at, 9 - v))
    else:                                 # the strict count; its S1 part stays 0, or from 1 to 9
        new_out = min(out, v)
        new_at = v - new_out
    changes = {part: new_out, part + "_at": new_at}
    if part != "cfg":                     # a reference's row moves: the rows both keep unchanged take it up
        changes.update(common=w.common - (new_out - out), common_at=w.common_at - (new_at - at))
    return dataclasses.replace(w, **changes) if min(changes.values()) >= 0 else None


def test_sizes_splits_and_s1_tell_nothing_more_about_a_count_from_1_to_9():
    """Every world of a grid with S1 spans, splits (rows in held_out: 0, or from 1 to 9, which withholds the
    reference's other splits) and counts that are 0, from 1 to 9 or 10 and more, strictly and under S1, in which
    the config keeps at least 8 of the reference's rows unchanged outside the spans and at their keys: for each
    count from 1 to 9, worlds that the scores file writes the same way have it at 1, 5 and 9 (the values a count
    can take form a range). So the config's sizes, splits and S1 counts, the rows S1 leaves out and one label only
    add nothing to what the reference's sizes tell."""
    checked = 0
    for (common, common_at), held in itertools.product(((8, 8), (8, 30), (30, 8)), (0, 3)):
        for ref, ref_at, diff, diff_at in itertools.product((0, 1, 9, 12), repeat=4):
            for cfg, cfg_at in ((0, 0), (4, 0), (3, 12)):
                w = World(common, ref, cfg, diff, common_at, ref_at, cfg_at, diff_at, held)
                out = written(w)
                for name, value in w.counts().items():
                    if not 1 <= value <= 9:
                        continue
                    checked += 1
                    for v in (1, 5, 9):
                        other = with_count(w, name, v)
                        assert other is not None and other.counts()[name] == v, (w, name, v)
                        assert written(other) == out, (w, name, v)
    assert checked > 5000


def test_one_label_only_is_withheld_with_the_sizes_because_it_would_narrow_a_count():
    """A config that labels every row negative changes the label of each of the reference's positives that it keeps,
    so the reference's positives minus the label changes are the positives among the rows only the reference has:
    here 1,005 - 1,000 = 5, and one label only would put that count from 5 to 9. Withheld, any labels of the rows
    both keep fit, and every value from 1 to 9 does."""
    def task(only_ref: int, pos_common: int, pos_ref: int, pos_diff: int) -> dict:
        common = 10 - only_ref                     # the reference: 1,010 rows, 1,005 of them positive
        n_cfg, cfg_pos = common + 1000, pos_common + (1000 - pos_diff)
        c = row_counts(common, only_ref, 0, 1000)
        ref = {"reference": True, "runs": True, **_size(1010, pos_common + pos_ref + pos_diff), "one_label": False,
               "digest": "R", "equal": True, "equal_s1": True}
        cfg = {"reference": False, "runs": True, **_size(n_cfg, cfg_pos), "one_label": cfg_pos in (0, n_cfg),
               "digest": "X", **fs._comparison(c, "X", "R"), "digest_s1": "X1", **fs._comparison(c, "X1", "R1", "_s1")}
        return {"t": {"reference": "r", "reference_runs": True, "configs": {"r": ref, "x": cfg}}}

    def one_label_written(tasks: dict) -> dict:
        out = fs.withhold(tasks)
        out["t"]["configs"]["x"]["one_label"] = tasks["t"]["configs"]["x"]["one_label"]
        return out

    worlds = [(v, pc, pr, 1005 - pc - pr) for v in range(1, 10) for pc in range(0, 11 - v) for pr in range(v + 1)
              if 0 <= 1005 - pc - pr <= 1000]
    for withhold, values in ((fs.withhold, set(range(1, 10))), (one_label_written, {5, 6, 7, 8, 9})):
        def shown(world):
            return json.dumps(fs.publish(withhold(task(*world))), sort_keys=True)
        target = shown((5, 0, 5, 1000))            # every row of the config negative
        assert {w[0] for w in worlds if shown(w) == target} == values


def test_what_the_rule_leaves_open():
    """Not closed (``fullscore`` module docstring): the reference keeps its sizes (plan §11) and the digests stay.

    - The reference's rows are the rows a config keeps unchanged plus those only the reference has plus the label
      changes: for a config that keeps fewer than 9 of them unchanged (its keys mostly differ, as with a wrong
      prediction time), the reference's rows narrow a count from 1 to 9.
    - The same at the spans' keys, with the rows S1 leaves out of the reference: for a config that drops or
      relabels the reference's rows at the spans (the case S1 is for), they narrow a count under S1.
    - An entry whose sizes are withheld and whose digest equals that of an entry that writes its sizes (another
      task's reference, or a config without a small count there) has them given back."""
    near_disjoint = World(common=0, ref=1000, diff=3)          # every other part is fixed by an exact count
    assert {d for d in range(1, 10) for c in range(20)
            if written(World(common=c, ref=1000, diff=d)) == written(near_disjoint)} == {1, 2, 3}

    drops_spans = World(common=40, ref=5, ref_at=30)           # 35 rows only the reference has: 30 at the spans
    assert {v for v in range(1, 10) for c in range(30, 51) for c_at in range(11)
            if written(World(common=c, ref=v, ref_at=35 - v, common_at=c_at)) == written(drops_spans)} == set(
        range(5, 10))

    a = raw_task(World(common=996, ref=4))["t"]                # a config: the reference's rows but 4
    b = raw_task(World(common=996))["t"]                       # another task, whose reference has the config's rows
    b["configs"]["r"].update(digest="X", digest_s1="X1")
    doc = fs.publish(fs.withhold({"a": a, "b": b}))
    x, ref_a, ref_b = doc["a"]["configs"]["x"], doc["a"]["configs"]["r"], doc["b"]["configs"]["r"]
    assert (x["n_rows"], x["n_only_reference"], x["n_only_config"], x["n_label_differs"]) == (None, "1-9", 0, 0)
    assert x["digest"] == ref_b["digest"] and ref_a["n_rows"] - ref_b["n_rows"] == 4
