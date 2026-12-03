import json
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
    wide = rows["wide"]
    assert (wide["rows"], wide["positives"], wide["subjects"], wide["train_rows"]) == (12, 6, 12, 4)
    assert wide["shared_rows"] == 9 and wide["jaccard"] == pytest.approx(9 / 12)
    assert wide["label_agreement"] == pytest.approx(6 / 9)
    assert rows["reference"]["jaccard"] == 1.0 and rows["reference"]["label_agreement"] == 1.0
    assert (work / "labels_summary.csv").exists()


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


def test_summarize_reads_the_best_trial_and_renders_markdown(tmp_path):
    work = tmp_path
    pl.DataFrame([{"definition": "reference", "rows": 10, "subjects": 9, "positives": 2, "prevalence": 0.2,
                   "train_rows": 8, "train_prevalence": 0.25, "shared_rows": 10, "jaccard": 1.0,
                   "label_agreement": 1.0, "error": None},
                  {"definition": "adaptive", "rows": 12, "subjects": 9, "positives": 3, "prevalence": 0.25,
                   "train_rows": 9, "train_prevalence": 0.3, "shared_rows": 10, "jaccard": 10 / 12,
                   "label_agreement": 0.9, "error": None},
                  {"definition": "single", "error": "ValueError"}], infer_schema_length=None
                 ).write_csv(work / "labels_summary.csv")
    for name, runs in (("reference", {"2026-12-01_10-00-00": 0.71, "2026-12-02_10-00-00": 0.80}),
                       ("adaptive", {"2026-12-02_10-00-00": 0.74})):
        for stamp, test_auc in runs.items():
            d = work / f"tab_{name}" / "model" / stamp
            d.mkdir(parents=True)
            pl.DataFrame({"trial_name": ["1", "2"], "tuning_auc": [0.6, 0.9], "test_auc": [0.5, test_auc]}
                         ).write_parquet(d / "sweep_results_summary.parquet")
    df = ds.summarize(work)
    assert df["definition"].to_list() == ["reference", "adaptive", "single"]
    assert df.row(0, named=True)["test_auc"] == 0.80  # the latest model run, best tuning AUC
    md = ds.markdown(df, "task")
    assert "| reference | 10 | 2 | 20.0% | 10 | 1.00 | 100.0% | 0.900 | 0.800 |" in md
    assert "| single | ACES failed (ValueError) |" in md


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
    assert (row["rows"], row["shared_rows"], row["jaccard"], row["label_agreement"]) == (2, 1, 1.0, 1.0)
