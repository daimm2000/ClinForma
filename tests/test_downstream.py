import dataclasses
import itertools
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import polars as pl
import pytest

from clinforma import downstream as ds
from clinforma.paths import REPO_ROOT, meds_dataset_dir

T0 = datetime(2150, 1, 1)


def labels(rows):
    return pl.DataFrame({"subject_id": [r[0] for r in rows], "prediction_time": [T0.replace(day=r[1]) for r in rows],
                         "label": [r[2] for r in rows]},
                        schema={"subject_id": pl.Int64, "prediction_time": pl.Datetime("us"), "label": pl.Boolean})


def fake_meds(root: Path) -> Path:
    for split in ds.SPLITS:
        (root / "data" / split).mkdir(parents=True)
        pl.DataFrame({"subject_id": [1]}).write_parquet(root / "data" / split / "0.parquet")
    return root


# Each shard holds its own subjects (as in MEDS). Reference: 3 rows per shard; "wide" adds a row and flips one
# label per shard; "broken" fails in ACES.
BASE = {"train": 0, "tuning": 10, "held_out": 20}
OUTPUT = {
    "reference": lambda split: labels([(BASE[split] + 1, 1, True), (BASE[split] + 2, 1, False),
                                       (BASE[split] + 3, 1, False)]),
    "wide": lambda split: labels([(BASE[split] + 1, 1, True), (BASE[split] + 2, 1, True), (BASE[split] + 3, 1, False),
                                  (BASE[split] + 4, 2, False)]),
}


def fake_run(cfg: str, shard: Path) -> pl.DataFrame:
    name = cfg.strip()
    if name == "broken":
        raise ValueError("ACES could not parse it")
    return OUTPUT[name](shard.parent.name)


def task_dir(root: Path, names) -> Path:
    (root / "configs").mkdir(parents=True)
    for n in names:
        (root / "configs" / f"{n}.yaml").write_text(n + "\n")
    return root


def test_safe_name():
    assert ds.safe_name("adaptive@gemini") == "adaptive_gemini" and ds.safe_name("fixed") == "fixed"


def test_data_shards_lists_every_split(tmp_path):
    shards = ds.data_shards(fake_meds(tmp_path))
    assert [(s, n) for s, n, _ in shards] == [("train", "0"), ("tuning", "0"), ("held_out", "0")]
    with pytest.raises(SystemExit):
        ds.data_shards(tmp_path / "nothing")


def test_make_labels_writes_label_folders_with_reference_held_out(tmp_path):
    meds = fake_meds(tmp_path / "meds")
    work = tmp_path / "work"
    summary = ds.make_labels(meds, task_dir(tmp_path / "task", ["reference", "wide", "broken"]), work, run=fake_run,
                             log=lambda *_: None)
    # train and tuning from the definition, held_out from the reference
    assert pl.read_parquet(work / "tasks" / "wide" / "train" / "0.parquet").height == 4
    held = pl.read_parquet(work / "tasks" / "wide" / "held_out" / "0.parquet")
    assert held.height == 3 and held.columns == ["subject_id", "prediction_time", "boolean_value"]
    assert not (work / "tasks" / "broken").exists()
    rows = {r["definition"]: r for r in summary.iter_rows(named=True)}
    assert rows["broken"]["error"] == "ValueError"
    wide = rows["wide"]                    # the exact counts, which stay in WORK: keys unless named rows
    assert (wide["rows"], wide["keys"], wide["positives"], wide["subjects"]) == (12, 12, 6, 12)
    assert (wide["train_keys"], wide["train_positives"], wide["shared"], wide["agree"]) == (4, 2, 9, 6)
    assert (wide["tuning_rows"], wide["tuning_positive_rows"], wide["held_out_rows"]) == (4, 2, 4)
    ref = rows["reference"]
    assert (ref["keys"], ref["shared"], ref["agree"], ref["held_out_positive_rows"]) == (9, 9, 9, 1)
    assert (work / "labels_summary.csv").exists()
    # the published table: every count of these few rows is from 1 to 9, so every definition is withheld
    out = {r["definition"]: r for r in ds.published(summary.to_dicts())}
    assert all(out[d][c] == ds.WITHHELD for d in ("reference", "wide") for c in ds.COUNTS)
    assert out["broken"]["error"] == "ValueError" and out["broken"]["rows"] is None


def test_make_labels_needs_a_working_reference(tmp_path):
    meds = fake_meds(tmp_path / "meds")
    with pytest.raises(SystemExit):
        ds.make_labels(meds, task_dir(tmp_path / "t1", ["wide"]), tmp_path / "w1", run=fake_run, log=lambda *_: None)
    t2 = task_dir(tmp_path / "t2", ["wide"])
    (t2 / "configs" / "reference.yaml").write_text("broken\n")
    with pytest.raises(SystemExit):
        ds.make_labels(meds, t2, tmp_path / "w2", run=fake_run, log=lambda *_: None)


def test_export_copies_reference_and_final_configs(tmp_path, monkeypatch):
    runs = tmp_path / "runs"
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(runs))
    batch = tmp_path / "batch"
    batch.mkdir()
    rows = []
    for system, final in (("single", "trigger: a\n"), ("adaptive@gemini", None)):
        run_id = f"r-{ds.safe_name(system)}"
        (runs / run_id).mkdir(parents=True)
        (runs / run_id / "state.json").write_text(json.dumps({"final_config": final}))
        rows.append({"run_id": run_id, "system": system.split("@")[0], "label": system, "task_id": "readmission_30d_plain",
                     "task_set": "dev", "run_index": 0, "status": "correct" if final else "failed"})
    rows.append({**rows[0], "task_id": "other_task"})
    (batch / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    out = tmp_path / "out"
    m = ds.export(batch, "readmission_30d_plain", out)
    cfg = out / "configs"
    ref = REPO_ROOT / "eval" / "tasks" / "dev" / "readmission_30d_plain" / "reference.yaml"
    assert (cfg / "reference.yaml").read_text() == ref.read_text()
    assert (cfg / "single.yaml").read_text() == "trigger: a\n" and not (cfg / "adaptive_gemini.yaml").exists()
    assert m["definitions"]["adaptive_gemini"]["skipped"] and json.loads((out / "manifest.json").read_text()) == m
    with pytest.raises(SystemExit):
        ds.export(batch, "no_such_task", out)


def exact(name: str, keys: int, positives: int, shared: int | None = None, agree: int | None = None,
          train_keys: int | None = None, train_positives: int | None = None, subjects: int | None = None,
          tuning: tuple[int, int] = (500, 100), held_out: tuple[int, int] = (500, 100)) -> dict:
    """An exact row of labels_summary.csv: by default every key in the train split, one subject each, and equal to
    the reference (``shared`` and ``agree`` its keys); ``tuning`` and ``held_out``: (rows, positive rows)."""
    shared = keys if shared is None else shared
    return {"definition": name, "rows": keys, "keys": keys, "subjects": keys if subjects is None else subjects,
            "positives": positives, "train_keys": keys if train_keys is None else train_keys,
            "train_positives": positives if train_positives is None else train_positives, "shared": shared,
            "agree": shared if agree is None else agree, "tuning_rows": tuning[0], "tuning_positive_rows": tuning[1],
            "held_out_rows": held_out[0], "held_out_positive_rows": held_out[1], "error": None}


def sweep(work: Path, name: str, runs: dict[str, float], tuning=(0.6, 0.9)) -> None:
    for stamp, test_auc in runs.items():
        d = work / f"tab_{name}" / "model" / stamp
        d.mkdir(parents=True)
        pl.DataFrame({"trial_name": ["1", "2"], "tuning_auc": list(tuning), "test_auc": [0.5, test_auc]}
                     ).write_parquet(d / "sweep_results_summary.parquet")


def test_summarize_reads_the_best_trial_and_renders_markdown(tmp_path):
    work = tmp_path
    pl.DataFrame([exact("reference", 4000, 800, train_keys=3000, train_positives=600, subjects=3500),
                  exact("adaptive", 4100, 830, shared=3900, agree=3850, train_keys=3080, train_positives=620,
                        subjects=3580),
                  {"definition": "single", "error": "ValueError"}], infer_schema_length=None
                 ).write_csv(work / "labels_summary.csv")
    sweep(work, "reference", {"2026-12-01_10-00-00": 0.71, "2026-12-02_10-00-00": 0.80})
    sweep(work, "adaptive", {"2026-12-02_10-00-00": 0.7449999})
    rows = ds.summarize(work)
    assert [r["definition"] for r in rows] == ["reference", "adaptive", "single"]
    ref, ada = rows[0], rows[1]
    assert ref["test_auc"] == 0.80 and ada["test_auc"] == 0.744  # the latest model run, best tuning AUC; floored
    assert (ref["rows"], ref["subjects"], ref["positives"], ref["prevalence"]) == (4000, 3500, 800, 0.2)
    assert (ref["train_rows"], ref["train_prevalence"], ref["shared_rows"], ref["jaccard"]) == (3000, 0.2, 4000, 1.0)
    assert (ada["shared_rows"], ada["jaccard"], ada["label_agreement"]) == (3900, 0.928, 0.987)   # 3900/4200, 3850/3900
    md = ds.markdown(rows, "task")
    assert "| reference | 4000 | 800 | 20.0% | 4000 | 1.000 | 100.0% | 0.900 | 0.800 |" in md
    assert "| adaptive | 4100 | 830 | 20.2% | 3900 | 0.928 | 98.7% | 0.900 | 0.744 |" in md
    assert "| single | ACES failed (ValueError) |" in md
    ds.write_csv(rows, work / "downstream.csv")
    written = pl.read_csv(work / "downstream.csv")
    assert written.columns == list(ds.COLUMNS) and written["rows"].to_list() == [4000, 4100, None]


def test_summarize_refuses_a_summary_written_before_the_rule(tmp_path):
    pl.DataFrame([{"definition": "reference", "rows": 10, "positives": 2, "error": None}]).write_csv(
        tmp_path / "labels_summary.csv")
    with pytest.raises(SystemExit, match="run labels again"):
        ds.summarize(tmp_path)


def test_a_definition_with_a_cell_from_1_to_9_shows_withheld_in_every_count_and_index(tmp_path):
    ref = exact("reference", 4000, 800)
    rows = [ref, exact("fixed", 4004, 800, shared=4000),             # 4 keys only it has
            exact("same", 4000, 800),                               # the reference's labels
            exact("flip", 4000, 806, agree=3994)]                     # 6 label changes
    out = {r["definition"]: r for r in ds.published(rows)}
    for d in ("fixed", "flip"):
        assert all(out[d][c] == ds.WITHHELD for c in ds.COUNTS), d
        assert (out[d]["tuning_auc"], out[d]["error"]) == (None, None)            # no model yet: none
    assert (out["same"]["rows"], out["same"]["jaccard"], out["same"]["label_agreement"]) == (4000, 1.0, 1.0)
    assert out["reference"]["rows"] == 4000
    assert ds.withheld(rows) == {"fixed", "flip"}


def test_a_reference_with_a_cell_from_1_to_9_withholds_every_definition():
    rows = [exact("reference", 4000, 3995), exact("same", 4000, 3995), exact("x", 5000, 4000, shared=4000)]
    assert ds.withheld(rows) == {"reference", "same", "x"}                        # 5 negative keys
    assert all(r[c] == ds.WITHHELD for r in ds.published(rows) for c in ds.COUNTS)


def test_the_aucs_are_floored_and_withheld_over_few_rows_of_one_class():
    rows = [exact("reference", 4000, 800, held_out=(500, 100)), exact("x", 4000, 800, tuning=(500, 3)),
            exact("y", 4000, 800, tuning=(500, 495))]
    for r in rows:
        r.update(tuning_auc=0.9876, test_auc=0.75)
    out = {r["definition"]: r for r in ds.published(rows)}
    assert (out["reference"]["tuning_auc"], out["reference"]["test_auc"]) == (0.987, 0.75)
    assert out["x"]["tuning_auc"] == ds.WITHHELD and out["y"]["tuning_auc"] == ds.WITHHELD   # 3 positive, 5 negative
    assert out["x"]["test_auc"] == 0.75 and out["x"]["rows"] == 4000                       # the rest stays
    rows[0]["held_out_positive_rows"] = 7                                    # the reference's test labels: every test AUC
    assert all(r["test_auc"] == ds.WITHHELD for r in ds.published(rows))
    assert ds.floor_auc(float("nan")) is None and ds.floor_auc(0.7) == 0.7 and ds.floor_auc(0.99999) == 0.999


def test_labels_refuses_a_work_folder_inside_the_repo(tmp_path):
    with pytest.raises(SystemExit):
        ds.main(["labels", "--meds-root", str(tmp_path), "--task-dir", str(tmp_path), "--work", str(REPO_ROOT / "x")])


@pytest.mark.demo_data
def test_make_labels_on_the_demo_with_aces(tmp_path):
    task = tmp_path / "task"
    (task / "configs").mkdir(parents=True)
    ref = REPO_ROOT / "eval" / "tasks" / "dev" / "readmission_30d_plain" / "reference.yaml"
    (task / "configs" / "reference.yaml").write_text(ref.read_text())
    summary = ds.make_labels(meds_dataset_dir(), task, tmp_path / "work", log=lambda *_: None, workers=2)
    row = summary.row(0, named=True)
    assert (row["definition"], row["rows"], row["positives"]) == ("reference", 95, 15)
    for split in ds.SPLITS:
        assert (tmp_path / "work" / "tasks" / "reference" / split / "0.parquet").exists()


def test_overlap_counts_duplicate_rows_once(tmp_path):
    for name, rows in (("reference", [(1, 1, True)]), ("dup", [(1, 1, True), (1, 1, True)])):
        d = tmp_path / "raw" / name / "train"
        d.mkdir(parents=True)
        ds._as_labels(labels(rows)).write_parquet(d / "0.parquet")
    row = ds.label_summary(tmp_path, ["dup"]).row(0, named=True)
    assert (row["rows"], row["keys"], row["positives"], row["shared"], row["agree"]) == (2, 1, 1, 1, 1)


def test_the_published_outputs_of_a_real_run_hold_no_count_from_1_to_9(tmp_path, capsys, monkeypatch):
    """labels and summarize on synthetic shards: what they print and write is the published table, and none of its
    counts is from 1 to 9 (labels_summary.csv, which stays in WORK, holds the exact counts)."""
    import functools
    monkeypatch.setattr(ds, "make_labels", functools.partial(ds.make_labels, run=fake_run, log=lambda *_: None))
    meds = fake_meds(tmp_path / "meds")
    work = tmp_path / "work"
    task = task_dir(tmp_path / "task", ["reference", "wide"])
    assert ds.main(["labels", "--meds-root", str(meds), "--task-dir", str(task), "--work", str(work)]) == 0
    shown = capsys.readouterr().out
    assert "| reference | withheld | withheld |" in shown and "| wide | withheld |" in shown
    assert pl.read_csv(work / "labels_summary.csv")["keys"].to_list() == [9, 12]
    out = tmp_path / "out"
    assert ds.main(["summarize", "--work", str(work), "--out", str(out)]) == 0
    table = pl.read_csv(out / "downstream.csv", infer_schema_length=0)
    for c in ds.COUNTS:
        assert set(table[c].to_list()) == {ds.WITHHELD}, c
    assert "| wide | withheld | withheld | withheld |" in (out / "downstream.md").read_text()


# ---------------------------------------------------------------------------
# The attacker (the rule of the scores file, eval/fullscore.py; review G1)
# ---------------------------------------------------------------------------

SMALL = set(range(1, 10))


def reference_row(rows: list[dict]) -> str:
    """The base of a world with definitions beside the reference: the reference's row as the rule publishes it (as
    the attacker of the scores file takes the reference's written entry as known)."""
    return json.dumps(ds.published(rows)[0], sort_keys=True)


def narrowings(worlds, rows_of, protected, rule=None, base=None) -> tuple[list, int]:
    """As tests/eval/test_fullscore_withheld.py: for every world and every protected count of it from 1 to 9, the
    values from 1 to 9 the count takes over the worlds that ``rule`` (default ``ds.published``) writes the same way,
    against those it takes over the worlds with the same base (``base`` of the world's exact rows; default: every
    world). Returns the (world, count) pairs that the published table narrows, and the number of pairs checked."""
    rule, base = rule or ds.published, base or (lambda rows: "")
    seen = []
    for w in worlds:
        rows = rows_of(w)
        seen.append((w, json.dumps(rule(rows), sort_keys=True), base(rows), protected(w)))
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
    """A definition against the reference, by key (one subject each, every key in the train split): the keys both
    have with the same label (``same_pos``, ``same_neg``), with another (``down``: positive for the reference;
    ``up``: the other way), only the reference has (``ref_pos``, ``ref_neg``) and only the definition has
    (``def_pos``, ``def_neg``)."""
    same_pos: int = 0
    same_neg: int = 0
    ref_pos: int = 0
    ref_neg: int = 0
    def_pos: int = 0
    def_neg: int = 0
    down: int = 0
    up: int = 0

    def sizes(self) -> tuple[int, int, int, int, int]:
        """(the keys both have, the reference's keys and positives, the definition's keys and positives)."""
        shared = self.same_pos + self.same_neg + self.down + self.up
        return (shared, shared + self.ref_pos + self.ref_neg, self.same_pos + self.down + self.ref_pos,
                shared + self.def_pos + self.def_neg, self.same_pos + self.up + self.def_pos)

    def rows(self) -> list[dict]:
        shared, rk, rp, dk, dp = self.sizes()
        return [exact("reference", rk, rp), exact("x", dk, dp, shared=shared, agree=self.same_pos + self.same_neg)]

    def protected(self) -> dict[str, int]:
        """The counts the table must not give back or narrow: the comparison's cells, the definition's keys,
        positives and negatives, and the reference's."""
        shared, rk, rp, dk, dp = self.sizes()
        return {"same_label": self.same_pos + self.same_neg, "other_label": self.down + self.up,
                "only_reference": self.ref_pos + self.ref_neg, "only_definition": self.def_pos + self.def_neg,
                "x_keys": dk, "x_positive": dp, "x_negative": dk - dp, "reference_keys": rk,
                "reference_positive": rp, "reference_negative": rk - rp}


def own_only(rows):
    """The rule without the comparison's cells: a definition is withheld for its own cells only."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(ds, "comparison_cells", lambda row, ref: {})
        return ds.published(rows)


def test_no_identity_over_a_comparison_gives_back_or_narrows_a_count_from_1_to_9():
    """Every world of a definition against the reference with up to 13 keys in each of four cells (the keys both
    have, only the reference has, only the definition has, the label changes; the reference's keys negative): the
    published table narrows no count from 1 to 9. Without the comparison's cells in the rule, a definition that adds
    5 keys to the reference's 10 writes 15 keys beside the reference's 10, and the 5 come back."""
    worlds = [Pair(same_neg=c, ref_neg=r, def_neg=x, up=d) for c, r, x, d in itertools.product(range(14), repeat=4)]
    found, checked = narrowings(worlds, Pair.rows, Pair.protected, base=reference_row)
    assert not found and checked > 50_000
    found, _ = narrowings(worlds, Pair.rows, Pair.protected, rule=own_only, base=reference_row)
    assert (Pair(same_neg=10, def_neg=5), "only_definition") in found


def test_the_definition_s_own_counts_are_cells_of_the_rule():
    """With labels: a definition can keep 5 of the reference's 10 negative keys that only it has besides 10 positive
    ones both have, its comparison's cells all 0 or at least 10; its own counts are cells of the rule. Every world of
    a grid of the eight cells passes; without the definition's own cells the attacker reads its 5 negatives."""
    grid = (0, 5, 10)
    worlds = [Pair(cp, cn, rp, rn, xp, xn, d, u)
              for cp, cn, rp, rn, d, u in itertools.product(grid, repeat=6)
              for xp, xn in itertools.product((0, 3, 10), repeat=2)]
    found, checked = narrowings(worlds, Pair.rows, Pair.protected, base=reference_row)
    assert not found and checked > 5000

    def no_own(rows):
        with pytest.MonkeyPatch.context() as mp:
            real = ds.own_cells
            mp.setattr(ds, "own_cells", lambda row: real(row) if row["definition"] == "reference" else {})
            return ds.published(rows)

    found, _ = narrowings(worlds, Pair.rows, Pair.protected, rule=no_own, base=reference_row)
    assert (Pair(same_pos=10, same_neg=5, ref_pos=5, ref_neg=5), "x_negative") in found


def test_a_reference_with_a_cell_from_1_to_9_withholds_every_comparison_with_it():
    """The comparison of another definition gives the reference's keys back (its Jaccard index with its keys and
    the keys both have), and with them its positives within the definition's: a reference with 5 positive keys that
    another definition keeps, every cell of that definition 0 or at least 10, would have its positives narrowed if
    that definition were written."""
    grid = (0, 3, 5, 10, 20)
    worlds = [Pair(cp, cn, rp, 0, xp, 0, 0, 0) for cp, cn, rp, xp in itertools.product(grid, repeat=4)]
    found, checked = narrowings(worlds, Pair.rows, Pair.protected, base=reference_row)
    assert not found and checked > 100

    def unlinked(rows):
        with pytest.MonkeyPatch.context() as mp:
            real = ds.own_cells
            mp.setattr(ds, "own_cells", lambda row: {} if row["definition"] == "reference" else real(row))
            out = ds.published(rows)
        mine = ds.published([rows[0], {**rows[0], "definition": "copy"}])[0]   # the reference as it is withheld alone
        return [mine, *out[1:]]

    found, _ = narrowings(worlds, Pair.rows, Pair.protected, rule=unlinked, base=reference_row)
    assert (Pair(same_pos=5, same_neg=20, def_pos=10), "reference_positive") in found


SPLIT_CELLS = ("train_positive", "train_negative", "other_positive", "other_negative")


def test_no_count_of_a_split_from_1_to_9_can_be_given_back():
    """A definition's keys in the train split and outside it, by label: the table writes its keys, positives, train
    keys and train share of positives, which give each of the four cells and every sum of them back; any cell from 1
    to 9 withholds them. Without the cells outside train in the rule, a definition with 5 negative keys outside the
    train split, every other count large, writes them."""
    grid = (0, 3, 5, 10, 20)
    worlds = list(itertools.product(grid, repeat=4))

    def rows_of(w):
        tp, tn, op, on = w
        ref = exact("reference", tp + tn + op + on, tp + op, train_keys=tp + tn, train_positives=tp)
        return [ref]

    def protected(w):
        tp, tn, op, on = w
        cells = dict(zip(SPLIT_CELLS, w))
        return {**cells, "train": tp + tn, "other": op + on, "positive": tp + op, "negative": tn + on,
                "keys": tp + tn + op + on}

    found, checked = narrowings(worlds, rows_of, protected)
    assert not found and checked > 50

    def totals_only(rows):
        with pytest.MonkeyPatch.context() as mp:
            real = ds.own_cells
            mp.setattr(ds, "own_cells", lambda row: {k: v for k, v in real(row).items() if not k.startswith("other")})
            return ds.published(rows)

    found, _ = narrowings(worlds, rows_of, protected, rule=totals_only)
    assert ((10, 10, 10, 3), "other_negative") in found


def test_subjects_and_the_keys_beyond_one_per_subject_are_cells_of_the_rule():
    """A definition's subjects and its keys beyond one per subject are counts too: the table writes both its keys
    and its subjects, so either from 1 to 9 withholds them."""
    worlds = [(keys, subjects) for keys in range(0, 40) for subjects in range(min(keys, 1), keys + 1)]

    def rows_of(w):
        keys, subjects = w
        return [exact("reference", keys, 0, subjects=subjects)]

    protected = lambda w: {"subjects": w[1], "beyond_one": w[0] - w[1]}         # noqa: E731
    found, checked = narrowings(worlds, rows_of, protected)
    assert not found and checked > 100

    def no_subjects(rows):
        with pytest.MonkeyPatch.context() as mp:
            real = ds.own_cells
            mp.setattr(ds, "own_cells", lambda row: {k: v for k, v in real(row).items()
                                                     if k not in ("subjects", "keys_beyond_one_per_subject")})
            return ds.published(rows)

    found, _ = narrowings(worlds, rows_of, protected, rule=no_subjects)
    assert ((30, 25), "beyond_one") in found and ((30, 4), "subjects") in found
