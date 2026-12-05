"""Full-data scoring (eval/fullscore.py): export, labels, compare and apply.

Synthetic MEDS shards stand in for full MIMIC-IV in the unit tests; the public demo stands in for it in the tests
marked ``demo_data``, where a config's full-data result must equal its demo-based one.
"""

import json
import re
import stat
from datetime import datetime, timedelta
from pathlib import Path

import polars as pl
import pytest
import yaml

from clinforma.audit import AuditReport
from clinforma.eval import fulldata
from clinforma.eval import fullscore as fs
from clinforma.eval.rows import read_rows
from clinforma.paths import REPO_ROOT, demo_data_path, meds_dataset_dir, runs_dir
from clinforma.spec import TaskSpec
from clinforma.state import RunState
from clinforma.tools.aces_runner import AcesError

DEV = REPO_ROOT / "eval" / "tasks" / "dev"
PLAIN = DEV / "readmission_30d_plain"
T0 = datetime(2150, 1, 1)


def at(day: int, hour: int = 0, minute: int = 0) -> datetime:
    return T0 + timedelta(days=day, hours=hour, minutes=minute)


def quiet(*_):
    pass


# ---------------------------------------------------------------------------
# A synthetic MEDS dataset: four shards, six subjects; subject 3 has two hospital stays that meet at one minute
# ---------------------------------------------------------------------------

H_IN, H_OUT = "HOSPITAL_ADMISSION//EW EMER.", "HOSPITAL_DISCHARGE//HOME"
SHARDS = {("train", "0"): [1, 2], ("train", "1"): [3, 4], ("tuning", "0"): [5], ("held_out", "0"): [6]}
SPAN = (3, at(8), at(15))           # subject 3: from the admission before the shared minute to the discharge after


def events_of(sid: int) -> list[tuple]:
    ev = [(sid, None, "GENDER//F"), (sid, at(0), H_IN), (sid, at(1), H_OUT)]
    if sid == 3:
        ev += [(3, at(8), H_IN), (3, at(9, 10), H_OUT), (3, at(9, 10), H_IN), (3, at(15), H_OUT)]
    return ev


def fake_meds(root: Path) -> Path:
    for (split, shard), sids in SHARDS.items():
        (root / "data" / split).mkdir(parents=True, exist_ok=True)
        ev = [e for s in sids for e in events_of(s)]
        pl.DataFrame({"subject_id": [e[0] for e in ev], "time": [e[1] for e in ev], "code": [e[2] for e in ev],
                      "numeric_value": [None] * len(ev)},
                     schema={"subject_id": pl.Int64, "time": pl.Datetime("us"), "code": pl.Utf8,
                             "numeric_value": pl.Float32}).write_parquet(root / "data" / split / f"{shard}.parquet")
    (root / "metadata").mkdir(parents=True)
    (root / "metadata" / "dataset.json").write_text(json.dumps({
        "dataset_name": "SYNTHETIC", "dataset_version": "0.1", "etl_name": "test", "etl_version": "1",
        "meds_version": "0.4.1", "created_at": "2150-01-01T00:00:00", "raw_source_id_columns": ["hadm_id"]}))
    return root


REFERENCE_ROWS = [(1, at(1), False), (2, at(1), True), (3, at(1), False), (3, at(10), True), (4, at(1), False),
                  (5, at(1), True), (6, at(1), False)]


def _replace(rows, old, new):
    return [new if r == old else r for r in rows]


OUTPUTS = {
    "reference": REFERENCE_ROWS,
    "same_rows": REFERENCE_ROWS,                                                       # another text, the same rows
    "missing_row": [r for r in REFERENCE_ROWS if r != (4, at(1), False)],              # one row less
    "label_flip": _replace(REFERENCE_ROWS, (1, at(1), False), (1, at(1), True)),        # one label differs
    "duplicate": REFERENCE_ROWS + [(2, at(1), True)],                                   # one row twice
    "span_only": _replace(REFERENCE_ROWS, (3, at(10), True), (3, at(11), True)),       # differs inside S1's span only
}
ROWS_OF = {**OUTPUTS, "flip_again": OUTPUTS["label_flip"],                           # alternatives' texts
           "ref_again": REFERENCE_ROWS,
           "all_false": [(s, at(1), False) for s in range(1, 7)],                    # one label only
           "all_true": [(s, at(1), True) for s in range(1, 7)],
           "no_rows": []}
STOPS = ("oom", "aces_oom", "numpy_oom", "aces_numpy_oom", "disk", "slow", "half", "late_own")
"""Configs whose labels job stops (plan §9): for memory, time or the file system on every shard, and "half", which
runs out of memory on the train shards, fails with an error of its own on held_out and gives the reference's rows on
tuning; "late_own" runs out of memory on held_out (the first failed shard in sorted order) and fails with an error
of its own on train."""
CONFIGS = {name: f"kind: {name}\n" for name in [*ROWS_OF, "broken", *STOPS]}
CONFIGS["same_rows"] = "# the reference's rows, written another way\nkind: same_rows\n"


class _ArrayMemoryError(MemoryError):
    """What numpy raises when an array cannot be allocated: a MemoryError whose name is not a built-in one."""


def sha(name: str) -> str:
    return fs.config_sha(CONFIGS[name])


def frame(rows) -> pl.DataFrame:
    return pl.DataFrame({"subject_id": [r[0] for r in rows], "prediction_time": [r[1] for r in rows],
                         "label": [r[2] for r in rows]},
                        schema={"subject_id": pl.Int64, "prediction_time": pl.Datetime("us"), "label": pl.Boolean})


def fake_run(cfg: str, shard: Path) -> pl.DataFrame:
    """What ACES would give on one shard: the config's rows of the shard's subjects."""
    kind = re.search(r"kind: (\w+)", cfg)[1]
    if kind == "broken" or (kind == "half" and shard.parent.name == "held_out"):
        raise ValueError("could not read value 10002930 at 2150-01-02 10:00")   # a message that quotes data
    if kind == "oom" or (kind == "half" and shard.parent.name == "train"):
        raise MemoryError()
    if kind == "aces_oom":                              # as aces_runner wraps what ACES raised
        try:
            raise MemoryError()
        except MemoryError as e:
            raise AcesError(f"MemoryError: {e}") from e
    if kind == "numpy_oom":
        raise _ArrayMemoryError("Unable to allocate 3.20 GiB for an array with shape (430000000,)")
    if kind == "aces_numpy_oom":                        # numpy's memory error inside ACES's error
        try:
            raise _ArrayMemoryError("Unable to allocate 3.20 GiB for an array with shape (430000000,)")
        except MemoryError as e:
            raise AcesError(f"{type(e).__name__}: {e}") from e
    if kind == "late_own" and shard.parent.name == "held_out":
        raise MemoryError()
    if kind == "late_own" and shard.parent.name == "train":
        raise KeyError("subject 10002930")
    if kind == "disk":
        raise OSError(28, "No space left on device")
    if kind == "slow":
        raise TimeoutError("the shard took too long")
    subjects = set(pl.read_parquet(shard, columns=["subject_id"])["subject_id"].to_list())
    return frame([r for r in ROWS_OF.get(kind, REFERENCE_ROWS) if r[0] in subjects])


def write_export(root: Path, finals: dict[str, str | None], reference: str = "reference", task: str = "t1",
                 pres: dict[str, str | None] | None = None, alternatives: dict[str, str] | None = None) -> Path:
    """An export folder as ``fs.export`` writes it: one run per entry of ``finals`` (label -> config name), and the
    task's ``alternatives`` (key -> config name; None: an export made before alternatives were exported)."""
    pres = pres or {}
    texts = {CONFIGS[reference]} | {CONFIGS[n] for n in [*finals.values(), *pres.values()] if n}
    task_entry = {"folder": f"eval/tasks/dev/{task}", "reference": sha(reference)}
    if alternatives is not None:
        task_entry["alternatives"] = {k: sha(n) for k, n in alternatives.items()}
        texts |= {CONFIGS[n] for n in alternatives.values()}
    manifest = {
        "format": fs.FORMAT, "batch": "synthetic", "batch_path": "results/eval/synthetic", "git_commit": "abc1234",
        "exported_at": "2026-12-04T10:00:00", "heldout": False, "run_limit": None, "task_root": None,
        "tasks": {task: task_entry},
        "runs": [{"label": label, "system": label.split("-")[0], "task_id": task, "run_index": 0, "run_id": f"r-{label}",
                  "audited": label in pres, "final": sha(final) if final else None,
                  "pre_audit": sha(pres[label]) if pres.get(label) else None} for label, final in finals.items()],
    }
    fs.write_export(root, manifest, {fs.config_sha(t): t for t in texts})
    return root


ALL = {"single": "reference", "fixed": "same_rows", "adaptive": "missing_row", "single-b": "label_flip",
       "fixed-b": "duplicate", "adaptive-b": "span_only", "single-c": "broken", "fixed-c": None}


@pytest.fixture
def synthetic(tmp_path):
    meds = fake_meds(tmp_path / "meds")
    export = write_export(tmp_path / "export", ALL)
    return meds, export, tmp_path / "work"


def store(work: Path, meds: Path) -> Path:
    """The folder of the current label version in ``work``: the rows, error marks and attempts (``fs.label_store``)."""
    return fs.label_store(work, meds)


# ---------------------------------------------------------------------------
# Pieces
# ---------------------------------------------------------------------------

def test_small_counts_are_written_as_a_range():
    assert [fs.small(n) for n in (0, 1, 5, 9, 10, 12345)] == [0, "1-9", "1-9", "1-9", 10, 12345]
    assert fs.small(None) is None


def test_config_sha_is_the_sha256_of_the_text():
    import hashlib
    assert fs.config_sha("a: 1\n") == hashlib.sha256(b"a: 1\n").hexdigest()
    assert fs.config_sha("a: 1\n") != fs.config_sha("a: 1")


def test_error_type_keeps_the_kind_and_never_the_message():
    try:
        try:
            raise KeyError("subject 10002930")
        except KeyError as k:
            raise AcesError(f"KeyError: {k}") from k
    except AcesError as e:
        assert fs.error_type(e) == "AcesError(KeyError)"
    assert fs.error_type(AcesError("ConfigError: no window sets `label: <predicate>`")) == "AcesError(ConfigError)"
    assert fs.error_type(AcesError("10002930: a message without a type")) == "AcesError"
    assert fs.error_type(ValueError("10002930 at 2150-01-02")) == "ValueError"


def test_slices_split_the_configs_between_array_tasks():
    shas = sorted(fs.config_sha(str(i)) for i in range(7))
    parts = [fs.select_configs(shas, part=fs.parse_slice(f"{i}/3")) for i in range(3)]
    assert sorted(s for p in parts for s in p) == shas and sum(map(len, parts)) == 7
    assert fs.select_configs(list(reversed(shas))) == shas
    assert fs.select_configs(shas, only=[shas[2][:10], shas[0]]) == [shas[0], shas[2]]
    for bad in ("3/3", "-1/3", "1", "a/b", "0/0"):
        with pytest.raises(ValueError):
            fs.parse_slice(bad)
    with pytest.raises(fs.FullScoreError):
        fs.select_configs(shas, only=["ffffffffffffffffffff"])
    with pytest.raises(fs.FullScoreError):
        fs.select_configs(shas, only=[""])                                 # a prefix that names every config


def test_row_diff_cancels_equal_rows_and_pairs_what_is_left_at_one_prediction_time():
    ref = fs.as_rows(frame([(1, at(1), True), (1, at(1), False), (2, at(1), True), (2, at(1), True),
                            (3, at(1), True)]))
    cfg = fs.as_rows(frame([(1, at(1), True), (1, at(1), True), (2, at(1), False), (4, at(1), False)]))
    d = fs.row_diff(ref, cfg)
    # at 1: [T, F] against [T, T]: one T cancels, F and T are a label change. At 2: [T, T] against [F]: one pair
    # and one row only the reference has. 3 only in the reference, 4 only in the config.
    assert (d["only_reference"], d["only_config"], d["label_differs"], d["common"]) == (2, 1, 2, 1)
    assert (d["n_reference"], d["n_config"]) == (5, 4)
    # unique keys, a key positive when any of its rows is: shared 1 and 2, agreeing on 1
    assert (d["keys_reference"], d["keys_config"], d["keys_shared"], d["keys_agree"]) == (3, 3, 2, 1)
    same = fs.row_diff(ref, ref)
    assert (same["only_reference"], same["only_config"], same["label_differs"], same["common"]) == (0, 0, 0, 5)
    empty = fs.as_rows(frame([]))
    assert fs.row_diff(empty, empty)["common"] == 0 and fs.row_diff(ref, empty)["only_reference"] == 5


def test_overlap_indices_are_floored_to_three_decimals():
    assert fs.floor3(99999, 100000) == 0.999                    # 0.99999: rounded down, never up to 1.0
    assert fs.floor3(999, 1000) == 0.999                        # whole numbers: no float error makes it 0.998
    assert (fs.floor3(6, 7), fs.floor3(1, 3), fs.floor3(2, 3), fs.floor3(3, 4)) == (0.857, 0.333, 0.666, 0.75)
    assert (fs.floor3(7, 7), fs.floor3(0, 7)) == (1.0, 0.0)
    assert all(fs.floor3(n - 1, n) < 1.0 for n in (2, 10, 1001, 10**6, 10**9))   # 1.0 only for equal sets


def test_the_comparison_writes_floored_indices_and_1_only_for_equal_sets():
    from collections import Counter
    c = Counter(n_reference=100000, n_config=99999, common=99999, only_reference=1, only_config=0, label_differs=0,
                keys_reference=100000, keys_config=99999, keys_shared=99999, keys_agree=99998)
    out = fs._comparison(c, "a", "b", "_s1")
    assert (out["jaccard_rows_s1"], out["jaccard_keys_s1"], out["label_agreement_s1"]) == (0.999, 0.999, 0.999)
    same = Counter(n_reference=12, n_config=12, common=12, keys_reference=12, keys_config=12, keys_shared=12,
                   keys_agree=12)
    out = fs._comparison(same, "a", "a")
    assert (out["equal"], out["jaccard_rows"], out["jaccard_keys"], out["label_agreement"]) == (True, 1.0, 1.0, 1.0)


def test_rows_in_a_span_are_left_out_from_its_start_to_its_end():
    from clinforma.eval.scorer import Span
    rows = fs.as_rows(frame([(3, at(8), True), (3, at(15), False), (3, at(15, 0, 1), True), (4, at(10), True)]))
    kept = fs.without_spans(rows, [Span(*SPAN)])
    assert kept.rows() == [(3, at(15, 0, 1), True), (4, at(10), True)]
    assert fs.without_spans(rows, []).height == 4


# ---------------------------------------------------------------------------
# Export (development Mac)
# ---------------------------------------------------------------------------

@pytest.fixture
def runs(tmp_path, monkeypatch):
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    return tmp_path / "runs"


REF = (PLAIN / "reference.yaml").read_text()
WRONG, OTHER, BIG = "kind: wrong\n", "kind: other\n", "kind: big\n"
AUDIT = [AuditReport(ok=True, n_patients=1, n_passed=1)]


def save(run_id: str, final: str | None, pre: str | None = None, audited: bool = False, system: str = "single",
         task_id: str = PLAIN.name):
    RunState(run_id=run_id, system=system, request="q", task_id=task_id, spec=TaskSpec(request="q"),
             final_config=final, pre_audit_config=pre, audit_reports=AUDIT if audited or pre else [],
             status="done").save(runs_dir() / run_id)


def row(label: str, run_index: int = 0, **kw) -> dict:
    """A score row of the current scorer (demo-based), with the batch runner's keys."""
    base = {"task_id": PLAIN.name, "system": label.split("-")[0], "label": label, "task_set": "dev",
            "run_id": f"r-{label}-{run_index}", "run_index": run_index, "status": "correct", "correct": True,
            "runs": True, "demo_equal": True, "hidden_equal": True, "jaccard": 1.0, "audited": False,
            "pre_audit_status": "correct", "pre_audit_correct": True, "repaired": False, "regressed": False,
            "hidden_runs": True, "hidden_pass": True, "pre_audit_hidden_runs": True, "pre_audit_hidden_pass": True,
            "tokens": 100, "calls": 1, "seconds": 1.0, "returncode": 0}
    base.update(kw)
    return base


def write_batch(folder: Path, rows: list[dict], systems=("single", "fixed", "adaptive")) -> Path:
    folder.mkdir(parents=True)
    (folder / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (folder / "config.resolved.yaml").write_text(
        yaml.safe_dump({"name": folder.name, "task_set": "dev", "systems": list(systems), "runs": 2}, sort_keys=False))
    return folder


@pytest.fixture
def batch(tmp_path, runs):
    """Six runs on the plain readmission task, as the demo-based scorer scored them."""
    save("r-single-0", REF)                                     # right, never audited
    save("r-fixed-0", OTHER, pre=WRONG, system="fixed")         # audited: wrong before, other after
    save("r-adaptive-0", BIG, system="adaptive")                # runs on the demo, not on the full data
    save("r-adaptive-1", None, system="adaptive")               # no config
    save("r-fixed-1", REF, audited=True, system="fixed")        # audited, its first audited config was not saved
    save("r-single-1", WRONG, pre=REF)                          # right before the audit, wrong after
    rows = [
        row("single"),
        row("fixed", audited=True, pre_audit_status="runs_but_wrong", pre_audit_correct=False, repaired=True,
            pre_audit_hidden_pass=False),
        row("adaptive", status="runs_but_wrong", correct=False, demo_equal=False, jaccard=0.5,
            pre_audit_status="runs_but_wrong", pre_audit_correct=False),
        row("adaptive", 1, status="failed", correct=False, runs=False, demo_equal=None, hidden_equal=None,
            jaccard=None, pre_audit_status="failed", pre_audit_correct=False, hidden_runs=None, hidden_pass=None,
            pre_audit_hidden_runs=None, pre_audit_hidden_pass=None),
        row("fixed", 1, audited=True, pre_audit_status="failed", pre_audit_correct=False, repaired=True,
            pre_audit_hidden_runs=None, pre_audit_hidden_pass=None),
        row("single", 1, status="runs_but_wrong", correct=False, demo_equal=False, hidden_equal=False,
            hidden_pass=False, audited=True, regressed=True),
    ]
    return write_batch(tmp_path / "eval" / "dev-x", rows)


ALTS = {p.stem: p.read_text() for p in sorted((PLAIN / "alternatives").glob("*.yaml"))}


def test_export_writes_each_distinct_config_once_with_a_manifest(tmp_path, batch, capsys):
    out = tmp_path / "export"
    m = fs.export(batch, out)
    assert set(ALTS) == {"cohort.sampling", "outcome.boundary"}
    shas = {fs.config_sha(t) for t in (REF, WRONG, OTHER, BIG, *ALTS.values())}
    assert {p.stem for p in (out / "configs").glob("*.yaml")} == shas
    for p in (out / "configs").glob("*.yaml"):
        assert fs.config_sha(p.read_text()) == p.stem
    assert json.loads((out / "manifest.json").read_text()) == m
    assert m["batch"] == "dev-x" and m["heldout"] is False and m["run_limit"] is None and m["task_root"] is None
    assert m["tasks"] == {PLAIN.name: {"folder": f"eval/tasks/dev/{PLAIN.name}", "reference": fs.config_sha(REF),
                                       "alternatives": {k: fs.config_sha(v) for k, v in ALTS.items()},
                                       "alternatives_other": []}}
    by = {(r["label"], r["run_index"]): r for r in m["runs"]}
    assert len(by) == 6 and by[("single", 0)]["run_id"] == "r-single-0"
    assert (by[("single", 0)]["final"], by[("single", 0)]["pre_audit"], by[("single", 0)]["audited"]) == (
        fs.config_sha(REF), None, False)
    assert (by[("fixed", 0)]["final"], by[("fixed", 0)]["pre_audit"]) == (fs.config_sha(OTHER), fs.config_sha(WRONG))
    assert (by[("adaptive", 1)]["final"], by[("adaptive", 1)]["pre_audit"]) == (None, None)
    assert (by[("fixed", 1)]["audited"], by[("fixed", 1)]["pre_audit"]) == (True, None)
    assert fs.task_configs(m) == {PLAIN.name: sorted(shas)}
    fs.print_export(m, out)
    shown = capsys.readouterr().out
    assert PLAIN.name in shown and "6 distinct configs" in shown and "2 alternatives" in shown
    assert fulldata.HELDOUT_EXPORT not in shown               # a development export is committed (the README)


def test_export_takes_no_alternative_from_a_task_without_the_folder(tmp_path, batch):
    import shutil
    root = tmp_path / "tasks"
    shutil.copytree(PLAIN, root / PLAIN.name, ignore=shutil.ignore_patterns("alternatives"))
    (batch / "rescore.json").write_text(json.dumps({"task_root": str(root), "variant": {}}))
    m = fs.export(batch, tmp_path / "export")
    assert m["tasks"][PLAIN.name]["alternatives"] == {}
    assert fs.task_configs(m)[PLAIN.name] == sorted({fs.config_sha(t) for t in (REF, WRONG, OTHER, BIG)})


def test_export_keeps_the_runs_below_the_limit_and_refuses_a_lost_run(tmp_path, batch, runs):
    m = fs.export(batch, tmp_path / "e1", run_limit=1)
    assert m["run_limit"] == 1 and {r["run_index"] for r in m["runs"]} == {0} and len(m["runs"]) == 3
    with pytest.raises(fs.FullScoreError, match="non-empty|not empty"):
        fs.export(batch, tmp_path / "e1")
    (runs / "r-fixed-1" / "state.json").unlink()
    with pytest.raises(fs.FullScoreError, match="1 row"):
        fs.export(batch, tmp_path / "e2")


def test_export_takes_the_reference_from_the_task_folders_the_batch_was_scored_against(tmp_path, batch):
    import shutil
    root = tmp_path / "corrected"
    shutil.copytree(PLAIN, root / PLAIN.name)
    (root / PLAIN.name / "reference.yaml").write_text(REF + "# corrected\n")
    (batch / "rescore.json").write_text(json.dumps({"task_root": str(root), "variant": {}}))
    m = fs.export(batch, tmp_path / "export")
    assert m["tasks"][PLAIN.name]["reference"] == fs.config_sha(REF + "# corrected\n")
    assert m["task_root"] == str(root.resolve())


def test_export_of_a_heldout_batch_prints_counts_only(tmp_path, batch, capsys):
    held = tmp_path / "eval" / "heldout-x"
    batch.rename(held)
    assert fs.main(["export", str(held), "--out", str(tmp_path / "export"), "--runs", "1"]) == 0    # before the lock
    shown = capsys.readouterr().out
    assert PLAIN.name not in shown and "r-single" not in shown and "outcome.boundary" not in shown
    assert "1 task" in shown and "3 runs" in shown and "6 distinct configs" in shown
    assert fulldata.HELDOUT_EXPORT in shown                   # held-out references and configs: never committed


def three_runs(tmp_path: Path, name: str = "heldout-x") -> Path:
    """A batch with run indices 0 to 2 of the three systems on the plain task, each run saved; held-out when its
    folder's name says so (a scratch folder with synthetic rows: CLAUDE.md hard rule 2)."""
    rows = []
    for i in range(3):
        for system in ("single", "fixed", "adaptive"):
            save(f"r-{system}-{i}", REF, system=system)
            rows.append(row(system, i))
    return write_batch(tmp_path / "eval" / name, rows)


LOCKED_R2 = {"locked_at": "2026-12-10T08:00:00-05:00", "condition": "settled", "R": 2}


def test_export_of_a_heldout_batch_with_later_runs_keeps_run_index_0_before_the_lock_unless_asked(tmp_path, runs,
                                                                                                 capsys):
    # plan §2 and ROADMAP W9: no full-data scoring of run index 1 or 2 before the lock. Decided Dec 4 (review G1,
    # rigid rule f): run index 0 alone stays the default, without a refusal; --later-runs exports the later run
    # indices too, beyond the plan, with a warning, and the manifest records it (the scores file copies it)
    held = three_runs(tmp_path)
    assert fs.main(["export", str(held), "--out", str(tmp_path / "e0")]) == 0
    m = json.loads((tmp_path / "e0" / "manifest.json").read_text())
    assert m["run_limit"] == 1 and {r["run_index"] for r in m["runs"]} == {0} and len(m["runs"]) == 3
    assert m[fs.BEYOND_PLAN] == [] and m["run_limit_rule"] == fs.LIMIT_BEFORE_LOCK
    shown = capsys.readouterr().out
    assert "note: run index 0 alone: before the lock" in shown and "--later-runs" in shown
    assert fs.main(["export", str(held), "--out", str(tmp_path / "e2"), "--runs", "2"]) == 2
    err = capsys.readouterr().err
    assert "not locked yet" in err and "run index 0 alone" in err and "--later-runs" in err
    assert not (tmp_path / "e2").exists()
    assert fs.main(["export", str(held), "--out", str(tmp_path / "e1"), "--runs", "1"]) == 0
    m = json.loads((tmp_path / "e1" / "manifest.json").read_text())
    assert m["run_limit"] == 1 and {r["run_index"] for r in m["runs"]} == {0} and m[fs.BEYOND_PLAN] == []
    capsys.readouterr()
    assert fs.main(["export", str(held), "--out", str(tmp_path / "eall"), "--later-runs"]) == 0
    m = json.loads((tmp_path / "eall" / "manifest.json").read_text())
    assert m["run_limit"] is None and {r["run_index"] for r in m["runs"]} == {0, 1, 2} and len(m["runs"]) == 9
    note = ("the export holds the configs of run index 1 and 2 of a held-out batch before its confirmatory data were "
            "locked (export --later-runs): analysis plan §2 scores them on the full data only after the lock")
    assert m[fs.BEYOND_PLAN] == [note] and m["run_limit_rule"] == fs.LIMIT_LATER_RUNS
    assert f"warning: {note}" in capsys.readouterr().out
    assert fs.main(["export", str(held), "--out", str(tmp_path / "e2l"), "--runs", "2", "--later-runs"]) == 0
    m = json.loads((tmp_path / "e2l" / "manifest.json").read_text())
    assert m["run_limit"] == 2 and {r["run_index"] for r in m["runs"]} == {0, 1} and m[fs.BEYOND_PLAN] == [note]
    assert fs.main(["export", str(held), "--out", str(tmp_path / "e00"), "--runs", "0", "--later-runs"]) == 2
    (held / "lock.json").write_text(json.dumps(LOCKED_R2))         # after the lock the flag changes nothing
    assert fs.main(["export", str(held), "--out", str(tmp_path / "elock"), "--later-runs"]) == 0
    m = json.loads((tmp_path / "elock" / "manifest.json").read_text())
    assert m["run_limit"] == 2 and m[fs.BEYOND_PLAN] == [] and m["run_limit_rule"] == "lock.json"


def test_the_flag_for_later_runs_scores_them_beyond_the_plan_and_every_step_says_so(tmp_path, runs):
    # the export's note reaches the scores file (compare copies the manifest's beyond_plan first)
    held = three_runs(tmp_path)
    m = fs.export(held, tmp_path / "e", later_runs=True)
    meds, work = fake_meds(tmp_path / "meds"), tmp_path / "work"
    fs.make_rows(meds, tmp_path / "e", work, run=lambda cfg, shard: frame(REFERENCE_ROWS), log=quiet)
    doc = fs.compare(meds, tmp_path / "e", work, tmp_path / "s.json", log=quiet)
    assert doc[fs.BEYOND_PLAN] == m[fs.BEYOND_PLAN] and len(doc[fs.BEYOND_PLAN]) == 1


def test_export_of_a_locked_batch_takes_the_run_indices_below_r(tmp_path, runs, capsys):
    held = three_runs(tmp_path)
    (held / "lock.json").write_text(json.dumps(LOCKED_R2))
    assert fs.main(["export", str(held), "--out", str(tmp_path / "e")]) == 0
    m = json.loads((tmp_path / "e" / "manifest.json").read_text())
    assert m["run_limit"] == 2 and {r["run_index"] for r in m["runs"]} == {0, 1} and len(m["runs"]) == 6
    capsys.readouterr()
    assert fs.main(["export", str(held), "--out", str(tmp_path / "e3"), "--runs", "3"]) == 2
    assert "beyond R = 2" in capsys.readouterr().err and not (tmp_path / "e3").exists()


LOCKED_AT_LATEST = {"locked_at": "2026-12-12T23:59:00-05:00", "condition": "deadline", "R": 2}


def with_a_late_rerun(folder: Path) -> None:
    """The fixed run at run index 1 becomes a rerun (attempt 2) that started before Dec 12, 23:59 and ended after
    it; every other row is a first attempt that ended on Dec 6. The attempt log says so."""
    rows = [dict(r, attempt=2 if (r["label"], r["run_index"]) == ("fixed", 1) else 1) for r in read_rows(folder)]
    (folder / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    early = {"started": "2026-12-06T10:00:00-05:00", "seconds": 5.0}
    records = [{"label": r["label"], "task_id": r["task_id"], "run_index": r["run_index"], "attempt": 1,
                "class": "infra" if r["attempt"] == 2 else "complete", **early} for r in rows]
    records.append({"label": "fixed", "task_id": PLAIN.name, "run_index": 1, "attempt": 2, "class": "complete",
                    "started": "2026-12-12T23:50:00-05:00", "seconds": 1200.0})
    (folder / "attempts.jsonl").write_text("".join(json.dumps(a) + "\n" for a in records))


def test_export_and_apply_leave_out_an_attempt_that_ended_after_the_lock(tmp_path, runs, capsys):
    # a lock made after Dec 12, 23:59 is recorded then; an attempt that ended later is outside the confirmatory data
    # (lock.after_lock), with its row, as the run indices at R or above are
    held = three_runs(tmp_path)
    with_a_late_rerun(held)
    (held / "lock.json").write_text(json.dumps(LOCKED_AT_LATEST))
    assert fs.main(["export", str(held), "--out", str(tmp_path / "e")]) == 0
    m = json.loads((tmp_path / "e" / "manifest.json").read_text())
    assert m["run_limit"] == 2 and len(m["runs"]) == 5 and ("fixed", 1) not in {
        (r["label"], r["run_index"]) for r in m["runs"]}
    held2, scores = _all_runs_scored(tmp_path / "b", runs)
    with_a_late_rerun(held2)
    (held2 / "lock.json").write_text(json.dumps(LOCKED_AT_LATEST))
    out = tmp_path / "eval" / "heldout-x-full"
    assert fs.main(["apply", str(held2), "--scores", str(scores), "--out", str(out)]) == 0
    assert ("fixed", 1) not in {(r["label"], r["run_index"]) for r in read_rows(out)} and len(read_rows(out)) == 5
    info = json.loads((out / fs.PROVENANCE).read_text())
    assert (info["rows"], info["left_out"], info["left_out_after_lock"]) == (5, 3, 1)
    copied = [json.loads(x) for x in (out / "attempts.jsonl").read_text().splitlines()]
    assert len(copied) == 6 and all(a["attempt"] == 1 for a in copied)       # the late rerun stays behind
    assert "1 row from after the lock left out" in capsys.readouterr().out


DEV_TASKS = sorted(p.name for p in DEV.iterdir() if (p / "request.md").is_file())
SECOND_SAME = REF + "# the second reference, written apart: the reference's rows\n"


def dev_root(tmp_path: Path, *parts: str) -> Path:
    """A copy of the development task root at tmp_path/<parts>, with a folder that is not a task (no request.md) and
    a second reference for the plain task."""
    import shutil
    root = tmp_path.joinpath(*parts)
    shutil.copytree(DEV, root)
    (root / "drafts").mkdir()
    (root / "drafts" / "reference.yaml").write_text("kind: draft\n")
    (root / PLAIN.name / "reference_g.yaml").write_text(SECOND_SAME)
    return root


def test_export_of_a_task_root_takes_each_task_s_references_and_alternatives(tmp_path, capsys):
    root = dev_root(tmp_path, "tasks")
    out = tmp_path / "export"
    m = fs.export_references(root, out)
    assert sorted(m["tasks"]) == DEV_TASKS and len(DEV_TASKS) == 15
    assert m["runs"] == [] and m["references_only"] is True and m["batch"] is None and m["run_limit"] is None
    assert m["heldout"] is False and m["task_root"] == str(root.resolve())
    assert m["tasks"][PLAIN.name] == {"folder": str((root / PLAIN.name).resolve()), "reference": fs.config_sha(REF),
                                      "second_reference": fs.config_sha(SECOND_SAME),
                                      "alternatives": {k: fs.config_sha(v) for k, v in ALTS.items()},
                                      "alternatives_other": []}
    for t in DEV_TASKS:
        assert m["tasks"][t]["reference"] == fs.config_sha((DEV / t / "reference.yaml").read_text())
        assert m["tasks"][t]["alternatives"] == {p.stem: fs.config_sha(p.read_text())
                                                 for p in (DEV / t / "alternatives").glob("*.yaml")}
        assert t == PLAIN.name or m["tasks"][t]["second_reference"] is None
    texts = {p.stem: p.read_text() for p in (out / "configs").glob("*.yaml")}
    assert all(fs.config_sha(t) == s for s, t in texts.items())
    assert set(texts) == {s for v in fs.task_configs(m).values() for s in v} and fs.config_sha(SECOND_SAME) in texts
    from tests.test_evaluate import load_evaluate                    # the batch runner's rule for task folders
    assert [p.name for p in load_evaluate().task_dirs(str(root))] == sorted(m["tasks"])
    manifest, configs = fs.read_export(out)                           # what labels and compare read
    assert manifest == m and set(configs) == set(texts)
    fs.print_export(m, out)
    shown = capsys.readouterr().out
    assert "exported 15 tasks, 0 runs" in shown and "1 second reference" in shown and PLAIN.name in shown


def test_export_of_a_heldout_task_root_shows_counts_only(tmp_path, capsys):
    root = dev_root(tmp_path, "heldout", "tasks")                     # a path part named heldout
    assert fs.main(["export", "--tasks", str(root), "--out", str(tmp_path / "export")]) == 0
    shown = capsys.readouterr().out
    assert "15 tasks" in shown and "1 second reference" in shown
    for name in [*DEV_TASKS, *ALTS, "drafts", "reference_g"]:
        assert name not in shown, name
    assert json.loads((tmp_path / "export" / "manifest.json").read_text())["heldout"] is True


def with_stray_alternatives(folder: Path) -> None:
    """Files in a task's alternatives/ that are no alternative (review A-8): hidden ones, among them what macOS
    writes next to a file copied to another file system (not UTF-8), and ones not named <must-ask key>.yaml."""
    alts = folder / "alternatives"
    (alts / "._outcome.boundary.yaml").write_bytes(b"\x00\x05\x16\x07\x00\x02\x00\x00Mac OS X        \xff")
    (alts / ".draft.yaml").write_text(REF)
    (alts / "notes.yaml").write_text(REF + "# a note\n")
    (alts / "outcome.boundary.yml").write_text(REF)


def test_export_takes_as_alternatives_only_the_files_named_for_a_must_ask_key(tmp_path, capsys):
    root = dev_root(tmp_path, "tasks")
    with_stray_alternatives(root / PLAIN.name)
    m = fs.export_references(root, tmp_path / "export")
    plain = m["tasks"][PLAIN.name]
    assert plain["alternatives"] == {k: fs.config_sha(v) for k, v in ALTS.items()}
    assert plain["alternatives_other"] == ["notes.yaml", "outcome.boundary.yml"]       # what check_task warns about
    assert all(m["tasks"][t]["alternatives_other"] == [] for t in DEV_TASKS if t != PLAIN.name)
    assert fs.config_sha(REF + "# a note\n") not in fs.read_export(tmp_path / "export")[1]
    fs.print_export(m, tmp_path / "export")
    shown = capsys.readouterr().out
    assert "2 other files in alternatives/ left out" in shown and "notes.yaml, outcome.boundary.yml" in shown
    held = dev_root(tmp_path, "heldout", "tasks")                     # held-out: their number only
    with_stray_alternatives(held / PLAIN.name)
    assert fs.main(["export", "--tasks", str(held), "--out", str(tmp_path / "held")]) == 0
    shown = capsys.readouterr().out
    assert "2 other files in alternatives/ left out" in shown and "notes" not in shown and PLAIN.name not in shown


def test_a_batch_export_takes_the_same_alternatives_and_apply_finds_them(tmp_path, batch):
    import shutil
    root = tmp_path / "tasks"
    shutil.copytree(PLAIN, root / PLAIN.name)
    with_stray_alternatives(root / PLAIN.name)
    (batch / "rescore.json").write_text(json.dumps({"task_root": str(root), "variant": {}}))
    m = fs.export(batch, tmp_path / "export")
    assert m["tasks"][PLAIN.name]["alternatives"] == {k: fs.config_sha(v) for k, v in ALTS.items()}
    assert m["tasks"][PLAIN.name]["alternatives_other"] == ["notes.yaml", "outcome.boundary.yml"]
    doc = scores_for(m, {fs.config_sha(REF): entry(True, reference=True), fs.config_sha(OTHER): entry(False),
                         fs.config_sha(WRONG): entry(False), fs.config_sha(BIG): entry(None, runs=False)})
    (tmp_path / "s.json").write_text(json.dumps(doc))
    fs.apply_scores(batch, tmp_path / "s.json", tmp_path / "out", figures=False)     # the alternatives match


def test_export_refuses_a_task_whose_must_ask_keys_cannot_be_read(tmp_path):
    root = dev_root(tmp_path, "tasks")
    (root / PLAIN.name / "must_ask.yaml").write_text("- key: [not, a, key]\n")
    with pytest.raises(fs.FullScoreError, match="1 task folder whose must_ask.yaml is missing or cannot be read"):
        fs.export_references(root, tmp_path / "e1")
    (root / PLAIN.name / "must_ask.yaml").unlink()
    (root / "hf_readmission_30d" / "must_ask.yaml").write_text("- key: outcome.boundary\n  answr: typo\n")
    with pytest.raises(fs.FullScoreError, match="2 task folders whose must_ask.yaml"):    # every one counted
        fs.export_references(root, tmp_path / "e2")
    assert not (tmp_path / "e1").exists() and not (tmp_path / "e2").exists()


def test_a_task_root_is_heldout_by_a_part_of_its_path_before_or_after_symlinks(tmp_path):
    real, dev = tmp_path / "heldout" / "tasks", tmp_path / "dev"
    real.mkdir(parents=True)
    dev.mkdir()
    (tmp_path / "links").mkdir()
    (tmp_path / "links" / "mytasks").symlink_to(real, target_is_directory=True)     # resolved: a heldout part
    (tmp_path / "links" / "heldout").symlink_to(dev, target_is_directory=True)      # named heldout
    assert fs.task_root_heldout(real) and fs.task_root_heldout(tmp_path / "links" / "mytasks")
    assert fs.task_root_heldout(tmp_path / "links" / "heldout") and not fs.task_root_heldout(dev)


def test_an_unexpected_error_on_a_heldout_task_root_shows_its_type_only(tmp_path, capsys):
    root = dev_root(tmp_path, "heldout")
    (root / PLAIN.name / "reference.yaml").write_bytes(b"\xff\xfekind: x\n")           # not UTF-8
    assert fs.main(["export", "--tasks", str(root), "--out", str(tmp_path / "e")]) == 1
    err = capsys.readouterr().err
    assert "UnicodeDecodeError" in err and "not shown" in err and "0xff" not in err and PLAIN.name not in err
    dev = dev_root(tmp_path, "dev")
    (dev / PLAIN.name / "reference.yaml").write_bytes(b"\xff\xfekind: x\n")
    with pytest.raises(UnicodeDecodeError):                           # development tasks: the error as it is
        fs.main(["export", "--tasks", str(dev), "--out", str(tmp_path / "e2")])


def test_export_of_a_heldout_task_root_stays_outside_the_repository(tmp_path, monkeypatch):
    root = dev_root(tmp_path, "heldout")
    monkeypatch.setattr(fs, "REPO_ROOT", tmp_path)                    # as if tmp_path were the repository
    with pytest.raises(fs.FullScoreError, match="outside the repository"):
        fs.export_references(root, tmp_path / "results" / "fullscore" / "heldout-refs")
    assert not (tmp_path / "results").exists()
    fs.export_references(dev_root(tmp_path, "dev"), tmp_path / "results" / "fullscore" / "dev-refs")   # dev: allowed


def test_export_of_a_task_root_refuses_what_it_cannot_use(tmp_path):
    with pytest.raises(fs.FullScoreError, match="no task folder"):
        fs.export_references(tmp_path / "nothing", tmp_path / "e0")
    root = dev_root(tmp_path, "tasks")
    (root / PLAIN.name / "reference.yaml").unlink()
    with pytest.raises(fs.FullScoreError, match="1 task folder without a reference.yaml"):
        fs.export_references(root, tmp_path / "e1")
    assert not (tmp_path / "e1").exists()
    for argv in (["export", "--out", str(tmp_path / "e2")],                                     # neither
                 ["export", str(tmp_path), "--tasks", str(root), "--out", str(tmp_path / "e2")],  # both
                 ["export", "--tasks", str(root), "--runs", "1", "--out", str(tmp_path / "e2")]):
        with pytest.raises(SystemExit):
            fs.main(argv)


# ---------------------------------------------------------------------------
# Labels (cluster)
# ---------------------------------------------------------------------------

def test_labels_write_each_config_s_rows_per_shard_and_resume(synthetic):
    meds, export, work = synthetic
    calls = []

    def run(cfg, shard):
        calls.append((re.search(r"kind: (\w+)", cfg)[1], shard.parent.name, shard.stem))
        return fake_run(cfg, shard)

    res = fs.make_rows(meds, export, work, run=run, log=quiet)
    assert res["configs"] == 7 and res["shards"] == 4 and res["written"] == 24 and res["failed"] == 4
    for name in OUTPUTS:
        for split, shard in SHARDS:
            df = pl.read_parquet(store(work, meds) / "rows" / sha(name) / split / f"{shard}.parquet")
            assert df.columns == ["subject_id", "prediction_time", "boolean_value"]
    assert pl.read_parquet(store(work, meds) / "rows" / sha("duplicate") / "train" / "0.parquet").height == 3
    assert not (store(work, meds) / "rows" / sha("broken")).exists() or not list((store(work, meds) / "rows" / sha("broken")).rglob("*.parquet"))
    errors = json.loads((store(work, meds) / "errors.json").read_text())
    assert errors == {sha("broken"): {"error_type": "ValueError", "n_shards_failed": 4, "error_types": ["ValueError"],
                                      "infrastructure": False}}
    assert not list(work.rglob("*.tmp"))
    # again: only the config that failed runs again; then a lost shard is written again, and a stray temporary file
    # (a job killed while writing) is not taken for a written shard
    calls.clear()
    assert fs.make_rows(meds, export, work, run=run, log=quiet)["written"] == 0
    assert sorted(calls) == sorted(("broken", s, n) for s, n in SHARDS)
    (store(work, meds) / "rows" / sha("reference") / "train" / "1.parquet").unlink()
    (store(work, meds) / "rows" / sha("reference") / "train" / ".1.parquet.123.tmp").write_bytes(b"cut off")
    calls.clear()
    assert fs.make_rows(meds, export, work, run=run, log=quiet, only=[sha("reference")])["written"] == 1
    assert calls == [("reference", "train", "1")]
    assert (store(work, meds) / "rows" / sha("reference") / "train" / "1.parquet").is_file()


def test_a_config_that_runs_again_loses_its_error(synthetic):
    meds, export, work = synthetic
    fs.make_rows(meds, export, work, run=fake_run, log=quiet, only=[sha("broken")])
    assert sha("broken") in json.loads((store(work, meds) / "errors.json").read_text())

    def fixed(cfg, shard):
        return fake_run(cfg.replace("broken", "reference"), shard)

    fs.make_rows(meds, export, work, run=fixed, log=quiet, only=[sha("broken")])
    assert json.loads((store(work, meds) / "errors.json").read_text()) == {}


def test_array_tasks_each_label_their_slice(synthetic):
    meds, export, work = synthetic
    done = [fs.make_rows(meds, export, work, run=fake_run, log=quiet, part=(i, 3))["configs"] for i in range(3)]
    assert sum(done) == 7
    assert set(json.loads((store(work, meds) / "errors.json").read_text())) == {sha("broken")}
    raw = fs.score_configs(meds, export, work)                     # every slice done: compare can run
    assert raw["tasks"]["t1"]["configs"][sha("same_rows")]["equal"] is True


def test_labels_refuse_a_work_folder_inside_the_repository(tmp_path):
    with pytest.raises(SystemExit):
        fs.main(["labels", "--meds-root", str(tmp_path), "--export", str(tmp_path), "--work", str(REPO_ROOT / "x")])
    with pytest.raises(SystemExit):
        fs.main(["compare", "--meds-root", str(tmp_path), "--export", str(tmp_path), "--work", str(REPO_ROOT / "x"),
                 "--out", str(tmp_path / "s.json")])


def test_the_export_s_configs_must_match_their_names(synthetic):
    meds, export, work = synthetic
    (export / "configs" / f"{sha('reference')}.yaml").write_text("kind: label_flip\n")
    with pytest.raises(fs.FullScoreError, match="does not match"):
        fs.make_rows(meds, export, work, run=fake_run, log=quiet)


def test_a_change_of_what_labels_the_rows_labels_every_config_again(synthetic, monkeypatch):
    """Review G1, finding 1: the rows are kept per label version, the fingerprint of what labels them (the labelling
    code, ACES and the packages it runs on, the dataset build). The same version reuses every shard; a change of any
    part labels every config again, compare reads the current version's rows only, and the scores file says which
    version it read."""
    meds, export, work = synthetic
    calls, lines = [], []

    def run(cfg, shard):
        calls.append(re.search(r"kind: (\w+)", cfg)[1])
        return fake_run(cfg, shard)

    fs.make_rows(meds, export, work, run=run, log=quiet)
    assert len(calls) == 7 * 4
    first = store(work, meds)
    assert first.parent == work / fs.LABELS and (first / fs.VERSION).is_file()
    version = json.loads((first / fs.VERSION).read_text())
    assert version["version"] == first.name and version["packages"]["es-aces"] == "0.8.2"
    assert set(version["code"]) >= {"fullscore._rows_job", "downstream._as_labels", "downstream._run_aces",
                                    "tools/aces_runner.py"}
    calls.clear()                                     # the same version: only the config that failed is tried again
    assert fs.make_rows(meds, export, work, run=run, log=quiet)["already_written"] == 6 * 4 and set(calls) == {"broken"}
    assert fs.compare(meds, export, work, work.parent / "s.json", log=quiet)["labels"]["version"] == first.name
    real = fs._as_labels
    changes = {
        "the labelling code": lambda: monkeypatch.setattr(fs, "_as_labels", lambda df: real(df)),
        "ACES or a package it runs on": lambda: monkeypatch.setattr(
            fs, "label_packages", lambda: {**version["packages"], "es-aces": "0.8.3"}),
        "the dataset build": lambda: (meds / "metadata" / "dataset.json").write_text(json.dumps(
            {**json.loads((meds / "metadata" / "dataset.json").read_text()), "created_at": "2150-02-01T00:00:00"})),
    }
    seen = {first.name}
    for what, change in changes.items():
        change()
        new = store(work, meds)
        assert new.name not in seen, what
        seen.add(new.name)
        with pytest.raises(fs.FullScoreError, match=f"label version {new.name}"):
            fs.score_configs(meds, export, work)                         # the old rows are not read
        calls.clear()
        res = fs.make_rows(meds, export, work, run=run, log=lines.append)
        assert len(calls) == 7 * 4 and res["already_written"] == 0, what
        assert any(f"label version {new.name}" in line for line in lines), lines
        doc = fs.compare(meds, export, work, work.parent / "s.json", log=quiet)
        assert doc["labels"]["version"] == new.name and doc["tasks"]["t1"]["configs"][sha("same_rows")]["equal"]
    assert sorted(p.name for p in (work / fs.LABELS).iterdir()) == sorted(seen)      # older versions stay, unread


# ---------------------------------------------------------------------------
# Compare (cluster)
# ---------------------------------------------------------------------------

def test_compare_scores_every_config_of_a_task_against_its_reference(synthetic):
    meds, export, work = synthetic
    fs.make_rows(meds, export, work, run=fake_run, log=quiet)
    raw = fs.score_configs(meds, export, work)
    assert raw["dataset"]["n_shards"] == 4 and raw["dataset"]["n_subjects"] == 6
    assert raw["dataset"]["dataset_name"] == "SYNTHETIC" and "created_at" not in raw["dataset"]
    assert raw["s1"] == {"n_spans": 1, "n_spans_hospital": 1, "n_spans_icu": 0}
    task = raw["tasks"]["t1"]
    assert task["reference"] == sha("reference") and task["reference_runs"] is True
    c = task["configs"]
    assert set(c) == {sha(n) for n in [*OUTPUTS, "broken"]}

    ref = c[sha("reference")]
    assert ref["reference"] is True and ref["runs"] is True and ref["equal"] is True and ref["equal_s1"] is True
    assert (ref["n_rows"], ref["n_subjects"], ref["n_positive"]) == (7, 6, 3) and "n_rows_removed_s1" not in ref
    assert (ref["jaccard_rows"], ref["jaccard_keys"], ref["label_agreement"]) == (1.0, 1.0, 1.0)

    same = c[sha("same_rows")]                                      # another text, the same rows
    assert same["reference"] is False and same["equal"] is True and same["digest"] == ref["digest"]
    assert (same["n_only_reference"], same["n_only_config"], same["n_label_differs"]) == (0, 0, 0)

    miss = c[sha("missing_row")]
    assert miss["equal"] is False and miss["digest"] != ref["digest"] and miss["equal_s1"] is False
    assert (miss["n_only_reference"], miss["n_only_config"], miss["n_label_differs"]) == (1, 0, 0)
    assert miss["jaccard_keys"] == 0.857 and miss["label_agreement"] == 1.0          # 6/7, rounded down
    assert miss["jaccard_rows"] == 0.857
    assert miss["cells"] == {"common": 6, "only_reference": 1, "only_config": 0, "label_differs": 0, "keys_agree": 6,
                             "keys_disagree": 0, "keys_only_reference": 1, "keys_only_config": 0}

    flip = c[sha("label_flip")]
    assert flip["equal"] is False and (flip["n_only_reference"], flip["n_only_config"], flip["n_label_differs"]) == (
        0, 0, 1)
    assert flip["jaccard_keys"] == 1.0 and flip["label_agreement"] == 0.857
    assert flip["jaccard_rows"] == 0.75 and flip["n_positive"] == 4

    dup = c[sha("duplicate")]                                       # rows are multisets: one row twice is a difference
    assert dup["equal"] is False and (dup["n_only_reference"], dup["n_only_config"], dup["n_label_differs"]) == (0, 1, 0)
    assert (dup["n_rows"], dup["n_subjects"]) == (8, 6) and dup["jaccard_keys"] == 1.0 and dup["label_agreement"] == 1.0

    span = c[sha("span_only")]                                      # S1 leaves the difference out of both sides
    assert span["equal"] is False and (span["n_only_reference"], span["n_only_config"]) == (1, 1)
    assert span["equal_s1"] is True and "digest_s1" not in span                # raw: S1's digest is kept apart
    assert (span["n_only_reference_s1"], span["n_only_config_s1"], span["n_label_differs_s1"]) == (0, 0, 0)
    assert span["jaccard_keys_s1"] == 1.0                                     # raw only: never written

    broken = c[sha("broken")]
    assert broken == {"reference": False, "runs": False, "error_type": "ValueError"}


def test_compare_writes_aggregates_only_with_small_counts_as_a_range(synthetic, tmp_path):
    meds, export, work = synthetic
    fs.make_rows(meds, export, work, run=fake_run, log=quiet)
    out = tmp_path / "out" / "full_scores.json"
    doc = fs.compare(meds, export, work, out, log=quiet)
    assert json.loads(out.read_text()) == doc
    assert doc["format"] == fs.FORMAT and doc["export"]["batch"] == "synthetic" and doc["attempt"] == 1
    assert doc["export"]["git_commit"] == "abc1234" and doc["manifest"]["runs"]
    assert doc["dataset"]["n_shards"] == 4 and doc["dataset"]["n_subjects"] == "1-9"
    ref = doc["tasks"]["t1"]["configs"][sha("reference")]
    assert (ref["n_rows"], ref["n_positive"], ref["n_only_reference"], ref["equal"]) == ("1-9", "1-9", 0, True)
    assert doc["s1"]["n_spans"] == "1-9" and doc["s1"]["n_spans_icu"] is None      # one hospital span: kinds withheld
    assert_no_small_counts(doc)
    # the salt: made once, owner-only, and written nowhere else
    salt = (work / ".salt").read_text().strip()
    assert stat.S_IMODE((work / ".salt").stat().st_mode) == 0o600 and len(salt) == 64
    assert salt not in out.read_text() and salt[:16] not in out.read_text()
    again = fs.compare(meds, export, work, tmp_path / "again.json", log=quiet)
    assert again["tasks"] == doc["tasks"] and (work / ".salt").read_text().strip() == salt


def test_compare_withholds_the_comparison_of_a_config_with_a_count_from_1_to_9(synthetic, tmp_path):
    """Review G1, finding 0: a config that is not the reference writes no size, and its comparison only when no
    count of it is from 1 to 9 (here every config has at most 8 rows, so every one that differs is withheld); a
    config with the reference's rows writes 0, 0, 0 and 1.0; the reference keeps its sizes; nothing under S1 but the
    equal flags."""
    meds, export, work = synthetic
    fs.make_rows(meds, export, work, run=fake_run, log=quiet)
    doc = fs.compare(meds, export, work, tmp_path / "s.json", log=quiet)
    c = doc["tasks"]["t1"]["configs"]
    ref, same, miss, span = (c[sha(n)] for n in ("reference", "same_rows", "missing_row", "span_only"))
    assert (ref["n_rows"], ref["jaccard_rows"], ref["comparison_withheld"]) == ("1-9", 1.0, False)   # sizes kept
    assert (same["n_only_reference"], same["jaccard_rows"], same["comparison_withheld"]) == (0, 1.0, False)
    for e in (miss, span):
        assert e["comparison_withheld"] is True and e["equal"] is False and e["digest"], e     # what stays
        assert all(e[f] is None for f in fs.COMPARED if f != "equal"), e
    assert span["equal_s1"] is True                                   # equal under S1: the flag stays
    for e in (same, miss, span):
        assert not {*fs.SIZES, "splits", "one_label", "n_rows_removed_s1", "digest_s1"} & set(e), e
        assert not {k for k in e if k.endswith("_s1")} - {"equal_s1", "equal_alternatives_s1"}, e
    assert doc["withheld"] == fs.WITHHELD and "comparison_withheld" in doc["withheld"]


def test_a_digest_tells_equality_only(synthetic, tmp_path):
    meds, export, work = synthetic
    fs.make_rows(meds, export, work, run=fake_run, log=quiet)
    other = tmp_path / "work2"
    fs.make_rows(meds, export, other, run=fake_run, log=quiet)
    a = fs.score_configs(meds, export, work)["tasks"]["t1"]["configs"]
    b = fs.score_configs(meds, export, other)["tasks"]["t1"]["configs"]
    assert a[sha("reference")]["digest"] != b[sha("reference")]["digest"]        # another salt
    assert {k: v["equal"] for k, v in a.items() if v["runs"]} == {k: v["equal"] for k, v in b.items() if v["runs"]}
    # the same rows in another task: another digest (keyed with the task, review G1 finding 0)
    two = write_export(tmp_path / "two", {"single": "label_flip"}, task="t2")
    fs.make_rows(meds, two, work, run=fake_run, log=quiet)
    t2 = fs.score_configs(meds, two, work)["tasks"]["t2"]["configs"]
    assert t2[sha("reference")]["digest"] != a[sha("reference")]["digest"]
    assert t2[sha("reference")]["equal"] is True and t2[sha("label_flip")]["equal"] is False


def test_compare_refuses_labels_that_are_not_complete(synthetic):
    meds, export, work = synthetic
    fs.make_rows(meds, export, work, run=fake_run, log=quiet)
    (store(work, meds) / "rows" / sha("missing_row") / "tuning" / "0.parquet").unlink()
    with pytest.raises(fs.FullScoreError, match="1 of the 7 configs"):
        fs.score_configs(meds, export, work)


def test_without_a_working_reference_nothing_is_compared(tmp_path):
    meds = fake_meds(tmp_path / "meds")
    export = write_export(tmp_path / "export", {"single": "reference", "fixed": "label_flip"}, reference="broken")
    fs.make_rows(meds, export, tmp_path / "work", run=fake_run, log=quiet)
    task = fs.score_configs(meds, export, tmp_path / "work")["tasks"]["t1"]
    assert task["reference_runs"] is False
    assert task["configs"][sha("broken")] == {"reference": True, "runs": False, "error_type": "ValueError"}
    flip = task["configs"][sha("label_flip")]
    assert flip["runs"] is True and flip["n_rows"] == 7 and flip["equal"] is None and flip["equal_s1"] is None


def test_compare_counts_rows_subjects_and_positives_per_split(synthetic, tmp_path):
    meds, export, work = synthetic
    fs.make_rows(meds, export, work, run=fake_run, log=quiet)
    c = fs.score_configs(meds, export, work)["tasks"]["t1"]["configs"]
    ref = c[sha("reference")]                   # train: subjects 1 to 4 (5 rows, 2 positive); tuning 5; held_out 6
    assert ref["splits"] == {"train": {"n_rows": 5, "n_subjects": 4, "n_positive": 2},
                             "tuning": {"n_rows": 1, "n_subjects": 1, "n_positive": 1},
                             "held_out": {"n_rows": 1, "n_subjects": 1, "n_positive": 0}}
    assert list(ref["splits"]) == ["train", "tuning", "held_out"] and ref["one_label"] is False
    assert c[sha("duplicate")]["splits"]["train"] == {"n_rows": 6, "n_subjects": 4, "n_positive": 3}
    for e in (e for e in c.values() if e["runs"]):
        for f in ("n_rows", "n_subjects", "n_positive"):
            assert sum(v[f] for v in e["splits"].values()) == e[f]
    assert "splits" not in c[sha("broken")]
    doc = fs.compare(meds, export, work, tmp_path / "s.json", log=quiet)
    ref = doc["tasks"]["t1"]["configs"][sha("reference")]
    assert ref["splits"]["train"] == {"n_rows": "1-9", "n_subjects": "1-9", "n_positive": "1-9"}
    assert ref["splits"]["held_out"] == {"n_rows": None, "n_subjects": None, "n_positive": None}   # withheld
    assert "splits" not in doc["tasks"]["t1"]["configs"][sha("duplicate")]           # not the reference: no size
    assert_no_small_counts(doc)


def test_compare_says_when_a_config_gives_one_label_only(tmp_path):
    meds = fake_meds(tmp_path / "meds")
    export = write_export(tmp_path / "export", {"single": "all_false", "fixed": "no_rows", "adaptive": "duplicate",
                                                "single-b": "all_true"})
    fs.make_rows(meds, export, tmp_path / "work", run=fake_run, log=quiet)
    c = fs.score_configs(meds, export, tmp_path / "work")["tasks"]["t1"]["configs"]
    assert (c[sha("all_false")]["one_label"], c[sha("all_false")]["n_positive"]) == (True, 0)        # no positive
    assert (c[sha("all_true")]["one_label"], c[sha("all_true")]["n_positive"]) == (True, 6)          # no negative
    assert (c[sha("no_rows")]["one_label"], c[sha("no_rows")]["n_rows"]) == (False, 0)     # no rows: counted apart
    assert c[sha("no_rows")]["splits"]["tuning"] == {"n_rows": 0, "n_subjects": 0, "n_positive": 0}
    assert c[sha("duplicate")]["one_label"] is False


ALTERNATIVES = {"outcome.boundary": "flip_again", "cohort.sampling": "broken", "codes.x": "ref_again",
                "timing.s1": "span_only"}


def test_compare_says_which_alternatives_give_a_config_s_rows(tmp_path):
    meds = fake_meds(tmp_path / "meds")
    export = write_export(tmp_path / "export", ALL, alternatives=ALTERNATIVES)
    work = tmp_path / "work"
    assert fs.make_rows(meds, export, work, run=fake_run, log=quiet)["configs"] == 9     # labels runs them too
    task = fs.score_configs(meds, export, work)["tasks"]["t1"]
    alts = task["alternatives"]
    assert list(alts) == sorted(ALTERNATIVES)
    assert alts["cohort.sampling"] == {"sha": sha("broken"), "runs": False, "error_type": "ValueError"}
    assert alts["codes.x"] == {"sha": sha("ref_again"), "runs": True, "equal": True, "equal_s1": True}   # no size
    assert (alts["outcome.boundary"]["equal"], alts["outcome.boundary"]["equal_s1"]) == (False, False)
    assert (alts["timing.s1"]["equal"], alts["timing.s1"]["equal_s1"]) == (False, True)
    c = task["configs"]
    assert set(c) == {sha(n) for n in [*OUTPUTS, "broken", "flip_again", "ref_again"]}   # each scored like any config
    flip = c[sha("label_flip")]          # a run's final config whose rows an alternative gives (another text)
    assert (flip["equal_alternatives"], flip["equal_alternatives_s1"]) == (["outcome.boundary"], ["outcome.boundary"])
    ref = c[sha("reference")]
    assert (ref["equal_alternatives"], ref["equal_alternatives_s1"]) == (["codes.x"], ["codes.x", "timing.s1"])
    assert c[sha("same_rows")]["equal_alternatives"] == ["codes.x"]
    span = c[sha("span_only")]           # the alternative's own text: it gives its own rows
    assert (span["equal_alternatives"], span["equal_alternatives_s1"]) == (["timing.s1"], ["codes.x", "timing.s1"])
    for name in ("missing_row", "duplicate"):
        assert (c[sha(name)]["equal_alternatives"], c[sha(name)]["equal_alternatives_s1"]) == ([], [])
    assert c[sha("broken")] == {"reference": False, "runs": False, "error_type": "ValueError"}   # no rows to compare
    doc = fs.compare(meds, export, work, tmp_path / "s.json", log=quiet)
    assert doc["tasks"]["t1"]["alternatives"]["codes.x"] == alts["codes.x"]
    assert doc["tasks"]["t1"]["configs"][sha("flip_again")]["equal_alternatives"] == ["outcome.boundary"]
    assert_no_small_counts(doc)
    # an export made before alternatives were exported: nothing about them in the scores
    task = fs.score_configs(meds, write_export(tmp_path / "old", ALL), work)["tasks"]["t1"]
    assert "alternatives" not in task and not any("equal_alternatives" in e for e in task["configs"].values())


# ---------------------------------------------------------------------------
# Scoring-job failures (plan §9, "Scoring on the full data")
# ---------------------------------------------------------------------------

STOPPED = {"single": "reference", "fixed": "oom", "adaptive": "aces_oom", "single-b": "numpy_oom", "fixed-b": "disk",
           "adaptive-b": "slow", "single-c": "half", "fixed-c": "broken"}
JOB_STOPS = ("oom", "aces_oom", "numpy_oom", "disk", "slow")          # failures of the job, not of the config


class Killed(BaseException):
    """What Slurm's kill for memory or time is to a labels call: it stops at once and records nothing."""


def _raised(kind: str) -> Exception:
    try:
        fake_run(CONFIGS[kind], Path("train") / "0.parquet")
    except Exception as e:
        return e
    raise AssertionError(f"{kind} ran")


def test_memory_time_and_file_system_errors_are_failures_of_the_job():
    for kind in JOB_STOPS:
        assert fs.infrastructure_error(_raised(kind)), kind
    assert not fs.infrastructure_error(_raised("broken"))
    assert not fs.infrastructure_error(AcesError("ConfigError: no window sets `label: <predicate>`"))
    try:
        try:
            raise KeyError("subject 10002930")
        except KeyError as k:
            raise AcesError(f"KeyError: {k}") from k
    except AcesError as e:
        assert not fs.infrastructure_error(e)
    assert fs.infrastructure_error(AcesError("MemoryError: "))          # the runner's own wrapping, without a cause
    # a recorded kind, by name: the built-in MemoryError and OSError and their subclasses, bare or inside AcesError
    for kind in ("MemoryError", "OSError", "TimeoutError", "FileNotFoundError", "PermissionError",
                 "AcesError(MemoryError)", "AcesError(TimeoutError)"):
        assert fs.infrastructure_kind(kind), kind
    for kind in ("ValueError", "KeyError", "AcesError", "AcesError(KeyError)", "ComputeError", fs.JOB_STOPPED_TWICE,
                 ""):
        assert not fs.infrastructure_kind(kind), kind
    # numpy's memory error inside ACES's error: its name is no built-in one, so only the exception's cause tells
    e = _raised("aces_numpy_oom")
    assert isinstance(e, AcesError) and isinstance(e.__cause__, _ArrayMemoryError)
    assert fs.error_type(e) == "AcesError(_ArrayMemoryError)" and fs.infrastructure_error(e)
    assert not fs.infrastructure_kind(fs.error_type(e))


def test_labels_take_a_failure_of_the_job_from_its_cause_and_a_config_s_own_error_first(tmp_path):
    meds = fake_meds(tmp_path / "meds")
    export = write_export(tmp_path / "export", {"single": "reference", "fixed": "aces_numpy_oom",
                                                "adaptive": "late_own"})
    work = tmp_path / "work"
    fs.make_rows(meds, export, work, run=fake_run, log=quiet)
    errors = json.loads((store(work, meds) / "errors.json").read_text())
    assert errors[sha("aces_numpy_oom")] == {"error_type": "AcesError(_ArrayMemoryError)", "n_shards_failed": 4,
                                             "error_types": ["AcesError(_ArrayMemoryError)"], "infrastructure": True}
    # out of memory on held_out, the first failed shard in sorted order, and an error of its own on train: its own
    assert errors[sha("late_own")] == {"error_type": "KeyError", "n_shards_failed": 3,
                                       "error_types": ["KeyError", "MemoryError"], "infrastructure": False}
    with pytest.raises(fs.RepeatNeeded) as e:
        fs.score_configs(meds, export, work)
    assert e.value.configs == [sha("aces_numpy_oom")]                 # "late_own" does not run: no repeat


def _attempt(folder: Path, name: str) -> dict:
    """The attempt record of a config in the folder of the label version."""
    return json.loads((folder / "attempts" / f"{sha(name)}.json").read_text())


def test_labels_record_whether_a_config_stopped_for_the_job_or_for_an_error_of_its_own(tmp_path):
    meds = fake_meds(tmp_path / "meds")
    export = write_export(tmp_path / "export", STOPPED)
    work = tmp_path / "work"
    res = fs.make_rows(meds, export, work, run=fake_run, log=quiet)
    assert (res["configs"], res["configs_failed"], res["configs_stopped"]) == (8, 7, 5)
    errors = json.loads((store(work, meds) / "errors.json").read_text())
    assert errors[sha("oom")] == {"error_type": "MemoryError", "n_shards_failed": 4, "error_types": ["MemoryError"],
                                  "infrastructure": True}
    assert {k: (errors[sha(k)]["error_type"], errors[sha(k)]["infrastructure"]) for k in JOB_STOPS} == {
        "oom": ("MemoryError", True), "aces_oom": ("AcesError(MemoryError)", True),
        "numpy_oom": ("_ArrayMemoryError", True), "disk": ("OSError", True), "slow": ("TimeoutError", True)}
    # out of memory on the two train shards and an error of its own on held_out: the config's own error decides
    assert errors[sha("half")] == {"error_type": "ValueError", "n_shards_failed": 3,
                                   "error_types": ["MemoryError", "ValueError"], "infrastructure": False}
    assert errors[sha("broken")]["infrastructure"] is False
    # every config that had shards to label records the highest attempt of a labels call that labelled it
    assert all(_attempt(store(work, meds), n) == {"attempt": 1} for n in STOPPED.values())
    fs.make_rows(meds, export, work, run=fake_run, log=quiet, only=[sha("oom")], attempt=2)
    assert _attempt(store(work, meds), "oom") == {"attempt": 2} and _attempt(store(work, meds), "disk") == {"attempt": 1}
    fs.make_rows(meds, export, work, run=fake_run, log=quiet)
    assert _attempt(store(work, meds), "oom") == {"attempt": 2}
    fs.make_rows(meds, export, work, run=fake_run, log=quiet, only=[sha("reference")], attempt=2)
    assert _attempt(store(work, meds), "reference") == {"attempt": 1}                # nothing left to label: no new attempt
    with pytest.raises(fs.FullScoreError, match="attempt"):
        fs.make_rows(meds, export, work, run=fake_run, log=quiet, attempt=0)


def test_compare_attempt_1_writes_partial_scores_when_the_job_stopped_and_gives_the_repeat(tmp_path, capsys):
    """Decided Dec 4 (review G1, rigid rule d): the configs whose labels job stopped are pending, never equal, and
    the scores of every other config are written, in a file stamped partial; the repeat is written next to it, and
    compare exits with code 3."""
    meds = fake_meds(tmp_path / "meds")
    export = write_export(tmp_path / "export", STOPPED)
    work = tmp_path / "work"
    fs.make_rows(meds, export, work, run=fake_run, log=quiet)
    out = tmp_path / "fullscore" / "dev-x" / "full_scores.json"
    with pytest.raises(fs.RepeatNeeded, match="5 of the 8 configs") as e:
        fs.compare(meds, export, work, out, log=quiet)
    assert e.value.configs == sorted(sha(n) for n in JOB_STOPS)        # "half" and "broken" do not run: no repeat
    doc = json.loads(out.read_text())
    assert (doc["partial"], doc["n_pending"], doc["attempt"], e.value.scores) == (True, 5, 1, out)
    c = doc["tasks"]["t1"]["configs"]
    for n in JOB_STOPS:
        assert c[sha(n)] == {"reference": False, "runs": None, "pending": True, "pending_reason": "repeat"}, n
    assert c[sha("reference")]["runs"] is True and c[sha("half")] == {"reference": False, "runs": False,
                                                                     "error_type": "ValueError"}
    assert doc["tasks"]["t1"]["reference_runs"] is True and "reference_pending" not in doc["tasks"]["t1"]
    assert_no_small_counts(doc)
    repeat = tmp_path / "fullscore" / "dev-x" / "full_scores.repeat.sh"
    assert e.value.path == repeat and e.value.commands == [ln for ln in repeat.read_text().splitlines()
                                                           if ln.startswith(("JOB=", "sbatch "))]
    labels, then = e.value.commands
    assert labels.startswith("JOB=$(sbatch --parsable --mem=192G --time=16:00:00 --array=0-4 --export=ALL,NAME=dev-x,")
    assert labels.endswith(f" {fs.LABELS_JOB})") and "ATTEMPT=2" in labels and "SCORES=" not in labels
    only = re.search(r",ONLY=([0-9a-f:]+),", labels)[1].split(":")
    assert all(len(p) >= 12 for p in only) and fs.select_configs(fs.read_export(export)[1], only) == e.value.configs
    assert then.startswith("sbatch --dependency=afterany:${JOB%%;*} --export=ALL,NAME=dev-x,")
    assert then.endswith(f",SCORES={out.resolve()},ATTEMPT=2 {fs.COMPARE_JOB}")
    for cmd in (labels, then):
        assert (f",EXPORT_DIR={export.resolve()}," in cmd and f",MEDS_ROOT={meds.resolve()}," in cmd
                and f",FS_WORK={work.resolve()}," in cmd)
    # the command line: exit code 3, and on stdout the number of configs and the commands; the partial scores file
    argv = ["compare", "--meds-root", str(meds), "--export", str(export), "--work", str(work), "--out", str(out),
            "--name", "dev-x"]
    assert fs.main(argv) == 3
    shown = capsys.readouterr().out
    assert "5 configs" in shown and labels in shown and then in shown and str(repeat) in shown
    assert f"compare --attempt 1 wrote partial scores to {out}: the labels of 5 of the 8 configs" in shown
    assert "warning: the scores are partial: 5 configs pending, never equal" in shown
    assert json.loads(out.read_text())["partial"] is True and repeat.is_file()
    assert fs.main([*argv, "--attempt", "0"]) == 2


def test_compare_attempt_2_counts_a_config_that_stopped_again_as_not_running(tmp_path):
    meds = fake_meds(tmp_path / "meds")
    export = write_export(tmp_path / "export", STOPPED)
    work = tmp_path / "work"
    fs.make_rows(meds, export, work, run=fake_run, log=quiet)
    with pytest.raises(fs.RepeatNeeded, match="5 of the 8 configs stopped for memory, time or the file system and "
                                              "no labels call of --attempt 2 or more has labelled them") as e:
        fs.score_configs(meds, export, work, attempt=2)               # the repeat has not run: they are pending
    assert e.value.attempt == 2 and e.value.raw["pending"]["repeat"] == sorted(sha(n) for n in JOB_STOPS)

    def repeat(cfg, shard):              # four times the memory and time: "slow" finishes, the others stop again
        return fake_run(cfg.replace("slow", "reference"), shard)

    fs.make_rows(meds, export, work, run=repeat, log=quiet, only=[sha(n) for n in JOB_STOPS], attempt=2)
    lines = []
    doc = fs.compare(meds, export, work, tmp_path / "s.json", log=lines.append, attempt=2)
    assert doc["attempt"] == 2 and json.loads((tmp_path / "s.json").read_text()) == doc
    assert (doc["partial"], doc["n_pending"], doc[fs.BEYOND_PLAN]) == (False, 0, [])
    twice = sorted(sha(n) for n in ("oom", "aces_oom", "numpy_oom", "disk"))
    named = fs.sha_prefixes(twice, fs.task_configs(doc["manifest"])["t1"])
    assert (f"4 configs whose labels job stopped twice for memory, time or the file system count as not running "
            f"(JobStoppedTwice; analysis plan §9: the job is repeated once): {', '.join(named)}. Beyond the plan, at "
            "your request and recorded in the scores: compare --stopped-twice-pending leaves them pending; labels "
            "--attempt 3 or --relabel labels them again") in lines
    c = doc["tasks"]["t1"]["configs"]
    for n in ("oom", "aces_oom", "numpy_oom", "disk"):
        assert c[sha(n)] == {"reference": False, "runs": False, "error_type": "JobStoppedTwice"}, n
    assert fs.JOB_STOPPED_TWICE == "JobStoppedTwice"
    assert c[sha("slow")]["runs"] is True and c[sha("slow")]["equal"] is True       # what the finished job gives
    assert c[sha("half")] == c[sha("broken")] == {"reference": False, "runs": False, "error_type": "ValueError"}
    assert_no_small_counts(doc)
    # beyond plan §9 at the user's request: pending instead of not running, partial, recorded; no repeat to run
    lines.clear()
    doc = fs.compare(meds, export, work, tmp_path / "s.json", log=lines.append, attempt=2, stopped_twice_pending=True)
    c = doc["tasks"]["t1"]["configs"]
    assert (doc["partial"], doc["n_pending"]) == (True, 4) and not fs.repeat_path(tmp_path / "s.json").exists()
    for s in twice:
        assert c[s] == {"reference": False, "runs": None, "pending": True, "pending_reason": "stopped_twice"}
    assert doc[fs.BEYOND_PLAN] == ["4 configs whose labels job stopped twice for memory, time or the file system "
                                   "left pending instead of not running (compare --stopped-twice-pending): analysis "
                                   "plan §9 counts them as not running"]
    assert any(line.startswith("warning: 4 configs whose labels job stopped twice") and named[0] in line
               for line in lines), lines
    argv = ["compare", "--meds-root", str(meds), "--export", str(export), "--work", str(work), "--out",
            str(tmp_path / "s2.json"), "--attempt", "2"]
    assert fs.main([*argv, "--stopped-twice-pending"]) == 0                  # partial, and no repeat: exit code 0
    assert json.loads((tmp_path / "s2.json").read_text())["n_pending"] == 4
    assert fs.main(argv) == 0 and json.loads((tmp_path / "s2.json").read_text())["partial"] is False


def test_a_shard_without_rows_or_error_is_a_killed_job_repeated_once(tmp_path):
    meds = fake_meds(tmp_path / "meds")
    export = write_export(tmp_path / "export", ALL)
    work = tmp_path / "work"
    fs.make_rows(meds, export, work, run=fake_run, log=quiet)
    (store(work, meds) / "rows" / sha("missing_row") / "tuning" / "0.parquet").unlink()       # its array task was killed
    with pytest.raises(fs.RepeatNeeded, match="1 of the 7 configs") as e:
        fs.score_configs(meds, export, work)
    assert e.value.configs == [sha("missing_row")]

    def killed(cfg, shard):
        raise Killed()

    with pytest.raises(Killed):                                        # the repeat is killed too
        fs.make_rows(meds, export, work, run=killed, log=quiet, only=[sha("missing_row")], attempt=2)
    c = fs.score_configs(meds, export, work, attempt=2)["tasks"]["t1"]["configs"]
    assert c[sha("missing_row")] == {"reference": False, "runs": False, "error_type": fs.JOB_STOPPED_TWICE}
    assert c[sha("label_flip")]["runs"] is True and c[sha("broken")]["error_type"] == "ValueError"
    # the killed repeat submitted again does not label it a third time, and compare --attempt 1 asks for no repeat
    res = fs.make_rows(meds, export, work, run=killed, log=quiet, only=[sha("missing_row")], attempt=2)
    assert (res["configs_not_labelled_again"], res["configs_stopped_twice"], res["written"], res["failed"]) == (
        1, 1, 0, 0)
    assert fs.score_configs(meds, export, work)["tasks"]["t1"]["configs"][sha("missing_row")]["error_type"] == (
        fs.JOB_STOPPED_TWICE)


def test_a_config_is_repeated_once_whatever_is_submitted_again(tmp_path):
    """Plan §9: the labels job is repeated once, and the run's outcome is what the finished repeat gives. Once the
    repeat has labelled a config whose labels are not complete, a labels call of a lower attempt (the first job's
    command submitted again, or another round that shares the work folder) does not label it, a config that stopped
    again is not labelled by the repeat's command submitted again either, and compare counts it as not running
    whatever its --attempt. Only the repeat's own command labels again a config whose error is its own (a broken
    environment mended)."""
    meds = fake_meds(tmp_path / "meds")
    export = write_export(tmp_path / "export", STOPPED)
    work = tmp_path / "work"
    fs.make_rows(meds, export, work, run=fake_run, log=quiet)
    calls, lines = [], []

    def recorded(f):
        def run(cfg, shard):
            calls.append(re.search(r"kind: (\w+)", cfg)[1])
            return f(cfg, shard)
        return run

    def repeat(cfg, shard):   # four times the memory and time: "slow" finishes, "disk" meets an error of its own,
        return fake_run(cfg.replace("slow", "reference").replace("disk", "broken"), shard)   # the others stop again

    fs.make_rows(meds, export, work, run=recorded(fake_run), log=quiet)     # before the repeat the first job resumes
    assert set(calls) == {*JOB_STOPS, "half", "broken"}
    assert all(_attempt(store(work, meds), n) == {"attempt": 1} for n in JOB_STOPS)
    fs.make_rows(meds, export, work, run=repeat, log=quiet, only=[sha(n) for n in JOB_STOPS], attempt=2)
    twice = ("oom", "aces_oom", "numpy_oom")
    marks = {n: (store(work, meds) / "errors" / f"{sha(n)}.json").read_text() for n in (*twice, "disk")}
    doc = fs.compare(meds, export, work, tmp_path / "s.json", log=quiet)          # compare --attempt 1 again
    c = doc["tasks"]["t1"]["configs"]
    for n in twice:
        assert c[sha(n)] == {"reference": False, "runs": False, "error_type": fs.JOB_STOPPED_TWICE}, n
    assert c[sha("disk")] == {"reference": False, "runs": False, "error_type": "ValueError"}   # what the repeat gave
    assert c[sha("slow")]["equal"] is True and doc["attempt"] == 1
    assert not fs.repeat_path(tmp_path / "s.json").exists()
    calls.clear()
    res = fs.make_rows(meds, export, work, run=recorded(fake_run), log=lines.append)   # the first job submitted again
    assert set(calls) == {"half", "broken"}                  # errors of their own, never repeated: tried again
    assert (res["configs_not_labelled_again"], res["configs_stopped_twice"], res["configs_failed"]) == (4, 3, 6)
    assert any(line.startswith("not labelled again: 4 configs that the repeat labelled") for line in lines), lines
    assert {n: (store(work, meds) / "errors" / f"{sha(n)}.json").read_text() for n in (*twice, "disk")} == marks   # marks stay
    calls.clear()
    res = fs.make_rows(meds, export, work, run=recorded(repeat), log=quiet, only=[sha(n) for n in JOB_STOPS],
                       attempt=2)                                                   # the repeat submitted again
    assert set(calls) == {"disk"} and (res["configs_not_labelled_again"], res["configs_stopped_twice"]) == (3, 3)
    assert {n: (store(work, meds) / "errors" / f"{sha(n)}.json").read_text() for n in (*twice, "disk")} == marks
    assert all(_attempt(store(work, meds), n) == {"attempt": 2} for n in (*twice, "disk"))
    assert fs.score_configs(meds, export, work, attempt=2)["tasks"]["t1"]["configs"][sha("oom")]["error_type"] == (
        fs.JOB_STOPPED_TWICE)
    assert doc[fs.BEYOND_PLAN] == []                                    # within plan §9: nothing to record


def test_a_config_is_labelled_beyond_its_repeat_only_when_asked_with_a_warning_and_a_record(tmp_path):
    """Decided Dec 4: a process rule warns and stamps instead of refusing. --relabel labels again a config that the
    repeat left as it left it, and --attempt 3 or more is a further try; each warns, is recorded per config, and the
    scores file lists it under beyond_plan, which the export's own notes precede."""
    meds = fake_meds(tmp_path / "meds")
    export = write_export(tmp_path / "export", STOPPED)
    manifest = json.loads((export / "manifest.json").read_text())
    (export / "manifest.json").write_text(json.dumps({**manifest, fs.BEYOND_PLAN: ["a note of the export"]}))
    work = tmp_path / "work"
    fs.make_rows(meds, export, work, run=fake_run, log=quiet)
    fs.make_rows(meds, export, work, run=fake_run, log=quiet, only=[sha(n) for n in JOB_STOPS], attempt=2)
    calls, lines = [], []

    def recorded(cfg, shard):
        calls.append(re.search(r"kind: (\w+)", cfg)[1])
        return fake_run(cfg, shard)

    res = fs.make_rows(meds, export, work, run=recorded, log=lines.append, only=[sha("oom")], attempt=2)
    assert not calls and res["configs_not_labelled_again"] == 1               # by default, as the repeat left it
    assert any("--relabel labels them again" in line for line in lines)
    lines.clear()
    res = fs.make_rows(meds, export, work, run=recorded, log=lines.append, only=[sha("oom")], attempt=2,
                       relabel=True)
    assert set(calls) == {"oom"} and (res["configs_relabelled"], res["configs_not_labelled_again"]) == (1, 0)
    assert any(line.startswith("warning: labelled again with --relabel: 1 config that the repeat had labelled")
               for line in lines), lines
    assert _attempt(store(work, meds), "oom") == {"attempt": 2, "relabelled": True}
    calls.clear()
    lines.clear()
    fs.make_rows(meds, export, work, run=recorded, log=lines.append, only=[sha("disk")], attempt=3)
    assert set(calls) == {"disk"} and _attempt(store(work, meds), "disk") == {"attempt": 3}
    assert any(line.startswith("warning: --attempt 3 goes beyond analysis plan §9, which repeats the labels job once")
               for line in lines), lines
    assert _attempt(store(work, meds), "oom") == {"attempt": 2, "relabelled": True}            # the record stays
    lines.clear()
    doc = fs.compare(meds, export, work, tmp_path / "s.json", log=lines.append, attempt=3)
    c = doc["tasks"]["t1"]["configs"]
    assert c[sha("oom")]["error_type"] == c[sha("disk")]["error_type"] == fs.JOB_STOPPED_TWICE      # stopped again
    assert doc["attempt"] == 3 and doc[fs.BEYOND_PLAN] == [
        "a note of the export",
        "compare ran with --attempt 3: analysis plan §9 repeats the labels job once (--attempt 2)",
        "the labels of 1 config come from a labels call with --attempt 3 or more (3 at most): analysis plan §9 "
        "repeats the labels job once",
        "1 config labelled again with labels --relabel after the repeat: analysis plan §9 repeats the labels job once"]
    assert any(line.startswith("warning: --attempt 3 goes beyond analysis plan §9") for line in lines), lines


def test_compare_leaves_no_older_scores_file_at_out_and_moves_a_repeat_that_ran_aside(tmp_path):
    """A file at --out is what the last compare to it wrote, and only a repeat still to run is at <scores>.repeat.sh
    (review A-4): an older scores file is moved aside when compare starts, so a compare that ends with exit code 3
    leaves its partial scores there and a refusal leaves none; a repeat is moved aside once compare writes scores
    that need none."""
    meds = fake_meds(tmp_path / "meds")
    export = write_export(tmp_path / "export", ALL)
    work, out = tmp_path / "work", tmp_path / "fullscore" / "x" / "full_scores.json"
    fs.make_rows(meds, export, work, run=fake_run, log=quiet)
    first = fs.compare(meds, export, work, out, log=quiet)
    (store(work, meds) / "rows" / sha("missing_row") / "tuning" / "0.parquet").unlink()       # an array task killed in a later round
    with pytest.raises(fs.RepeatNeeded):
        fs.compare(meds, export, work, out, log=quiet)
    partial = json.loads(out.read_text())
    assert partial["partial"] is True and partial["tasks"]["t1"]["configs"][sha("missing_row")]["pending"] is True
    assert fs.repeat_path(out).is_file()
    aside = list(out.parent.glob("full_scores.before-*.json"))
    assert len(aside) == 1 and json.loads(aside[0].read_text()) == first
    assert re.fullmatch(r"full_scores\.before-\d{8}T\d{6}\.json", aside[0].name)
    with pytest.raises(fs.RepeatNeeded, match="no labels call of --attempt 2 or more has labelled them"):
        fs.compare(meds, export, work, out, log=quiet, attempt=2)        # the repeat has not run: partial again
    assert json.loads(out.read_text())["partial"] is True and fs.repeat_path(out).is_file()     # still to run
    with pytest.raises(fs.FullScoreError, match="no labels call has started on them"):
        fs.compare(meds, write_export(tmp_path / "other", {"single": "flip_again"}), work, out, log=quiet)
    assert not out.exists() and fs.repeat_path(out).is_file()                   # a refusal: no scores, the repeat stays
    fs.make_rows(meds, export, work, run=fake_run, log=quiet, only=[sha("missing_row")], attempt=2)
    doc = fs.compare(meds, export, work, out, log=quiet, attempt=2)
    assert json.loads(out.read_text()) == doc and doc["partial"] is False and not fs.repeat_path(out).exists()
    assert len(list(out.parent.glob("full_scores.repeat.before-*.sh"))) == 1
    assert len(list(out.parent.glob("full_scores.before-*.json"))) == 3
    # moved aside twice in one second: neither file is written over
    for _ in range(2):
        fs.compare(meds, export, work, out, log=quiet, attempt=2)
    assert len(list(out.parent.glob("full_scores.before-*.json"))) == 5


def test_a_refusal_or_the_repeat_writes_its_reason_to_the_error_file(tmp_path, monkeypatch, capsys):
    """guard.py keeps a job's output private, so a refusal (exit code 2) and the repeat (exit code 3) write their
    message, which names counts, folders and config shas only, to --error-file (review A-5). The file is removed when
    the call starts; an error that is not a refusal (its message may quote data) writes none."""
    meds = fake_meds(tmp_path / "meds")
    export = write_export(tmp_path / "export", ALL)
    work, out, err = tmp_path / "work", tmp_path / "s" / "full_scores.json", tmp_path / "status" / "job.error.txt"
    common = ["--meds-root", str(meds), "--export", str(export), "--work", str(work), "--error-file", str(err)]
    compare = ["compare", *common, "--out", str(out)]
    assert fs.main(compare) == 2
    assert err.read_text().startswith("FullScoreError: the labels of 7 of the 7 configs are not complete and no "
                                      "labels call has started on them")
    assert fs.main(["labels", *common, "--only", "f" * 64]) == 2 and "names 0 configs" in err.read_text()
    make_rows = fs.make_rows
    monkeypatch.setattr(fs, "make_rows", lambda *a, **k: make_rows(*a, **k, run=fake_run, log=quiet))
    assert fs.main(["labels", *common]) == 0 and not err.exists()
    assert fs.main(compare) == 0 and not err.exists() and out.is_file()
    (store(work, meds) / "rows" / sha("missing_row") / "tuning" / "0.parquet").unlink()
    assert fs.main(compare) == 3
    text = err.read_text()
    assert text.startswith("RepeatNeeded: the labels of 1 of the 7 configs stopped for memory, time or the file "
                           "system") and str(fs.repeat_path(out.resolve())) in text
    with pytest.raises(SystemExit):
        fs.main(["labels", "--meds-root", str(meds), "--export", str(export), "--work", str(REPO_ROOT / "x"),
                 "--error-file", str(err)])
    assert "outside the repository" in err.read_text()
    capsys.readouterr()

    def crash(*_, **__):
        raise ValueError("could not read value 10002930 at 2150-01-02 10:00")

    monkeypatch.setattr(fs, "compare", crash)
    with pytest.raises(ValueError):
        fs.main(compare)
    assert not err.exists()


def test_an_attempt_below_one_is_refused_and_one_above_two_is_allowed_with_a_warning(tmp_path, monkeypatch,
                                                                                      capsys):
    """Plan §9: the labels job is repeated once, so --attempt is 1 (the first job) or 2 (its repeat). Below 1 is no
    attempt: labels and compare refuse it (exit code 2), with the reason in --error-file as other refusals, and
    labels labels nothing. Above 2 is a further try beyond the plan, allowed with a warning (decided Dec 4)."""
    assert fs.MAX_ATTEMPT == 2
    assert fs.check_attempt(1, "labels") is None and fs.check_attempt(2, "compare") is None
    assert fs.check_attempt(3, "labels").startswith("--attempt 3 goes beyond analysis plan §9")
    meds = fake_meds(tmp_path / "meds")
    export = write_export(tmp_path / "export", ALL)
    work, out, err = tmp_path / "work", tmp_path / "s" / "full_scores.json", tmp_path / "status" / "job.error.txt"
    common = ["--meds-root", str(meds), "--export", str(export), "--work", str(work), "--error-file", str(err)]
    assert fs.main(["labels", *common, "--attempt", "0"]) == 2
    assert err.read_text().startswith("FullScoreError: --attempt is 1 for the first labels job and 2 for its repeat "
                                      "(or more, for a try beyond analysis plan §9), not 0")
    assert not work.exists()
    assert fs.main(["compare", *common, "--out", str(out), "--attempt", "0"]) == 2
    assert err.read_text().startswith("FullScoreError: --attempt is 1 for the first compare and 2 after the repeat of "
                                      "the labels job (or more, for a try beyond analysis plan §9), not 0")
    assert not out.exists() and not fs.repeat_path(out).exists()
    make_rows = fs.make_rows
    monkeypatch.setattr(fs, "make_rows", lambda *a, **k: make_rows(*a, **k, run=fake_run))
    capsys.readouterr()
    assert fs.main(["labels", *common, "--attempt", "3"]) == 0 and not err.exists()
    assert "warning: --attempt 3 goes beyond analysis plan §9" in capsys.readouterr().out
    assert fs.main(["compare", *common, "--out", str(out), "--attempt", "3"]) == 0
    doc = json.loads(out.read_text())
    assert doc["attempt"] == 3 and len(doc[fs.BEYOND_PLAN]) == 2 and "warning: --attempt 3" in capsys.readouterr().out


def test_compare_refuses_configs_that_no_labels_call_has_started_on(tmp_path, capsys):
    """A config without rows, without an error mark and without a recorded attempt was never labelled (the labels
    job has not run for it, or still runs): compare refuses, at any --attempt, instead of asking for a repeat that would
    be its first try."""
    meds = fake_meds(tmp_path / "meds")
    export = write_export(tmp_path / "export", ALL)
    work, out = tmp_path / "work", tmp_path / "fullscore" / "x" / "full_scores.json"
    argv = ["compare", "--meds-root", str(meds), "--export", str(export), "--work", str(work), "--out", str(out)]
    for attempt in (1, 2):
        with pytest.raises(fs.FullScoreError, match="labels of 7 of the 7 configs are not complete and no labels call "
                                                    "has started on them") as e:
            fs.compare(meds, export, work, out, log=quiet, attempt=attempt)
        assert not isinstance(e.value, fs.RepeatNeeded)
        assert fs.main([*argv, "--attempt", str(attempt)]) == 2
        assert "no labels call has started on them" in capsys.readouterr().err
    assert not out.exists() and not fs.repeat_path(out).exists()
    fs.make_rows(meds, export, work, run=fake_run, log=quiet, part=(0, 3))         # one array task of three has run
    with pytest.raises(fs.FullScoreError, match="labels of 4 of the 7 configs are not complete and no labels"):
        fs.score_configs(meds, export, work)
    for i in (1, 2):
        fs.make_rows(meds, export, work, run=fake_run, log=quiet, part=(i, 3))
    assert fs.score_configs(meds, export, work)["tasks"]["t1"]["configs"][sha("broken")]["error_type"] == "ValueError"


def test_a_reference_that_stops_twice_leaves_the_batch_unscored(tmp_path, batch):
    export = tmp_path / "export"
    fs.export(batch, export)
    meds, work, scores = fake_meds(tmp_path / "meds"), tmp_path / "work", tmp_path / "s.json"

    def run(cfg, shard):                       # the reference runs out of memory; every other config gives rows
        if cfg == REF:
            raise MemoryError()
        return frame(REFERENCE_ROWS)

    fs.make_rows(meds, export, work, run=run, log=quiet)
    with pytest.raises(fs.RepeatNeeded, match="1 of the"):
        fs.compare(meds, export, work, scores, log=quiet)
    fs.make_rows(meds, export, work, run=run, log=quiet, only=[fs.config_sha(REF)], attempt=2)
    task = fs.compare(meds, export, work, scores, log=quiet, attempt=2)["tasks"][PLAIN.name]
    assert task["reference_runs"] is False
    assert task["configs"][fs.config_sha(REF)] == {"reference": True, "runs": False,
                                                   "error_type": fs.JOB_STOPPED_TWICE}
    # its task's runs are left out (rule e, below); the batch's one task: nothing is left to apply
    with pytest.raises(fs.FullScoreError, match="the reference of every task of the batch .1 task. did not run"):
        fs.apply_scores(batch, scores, tmp_path / "out", figures=False)
    assert not (tmp_path / "out").exists()


def test_sha_prefixes_grow_until_each_names_one_config():
    a, b, c = "abcdef0123456789" + "a" * 48, "abcdef0123456789" + "b" * 48, "f" * 64
    assert fs.sha_prefixes([c, a], [a, b, c]) == [a[:17], c[:12]]
    assert fs.select_configs([a, b, c], fs.sha_prefixes([a, b], [a, b, c])) == [a, b]
    assert fs.sha_prefixes([a], [a, b, c], length=20) == [a[:20]]


def test_the_repeat_asks_four_times_the_labels_job_s_memory_and_time(tmp_path):
    assert fs.job_resources(fs.LABELS_JOB) == ("48G", "04:00:00")
    assert [fs.scale_memory(m) for m in ("48G", "500M", "1T", "4096")] == ["192G", "2000M", "4T", "16384"]
    assert [fs.scale_time(t) for t in ("04:00:00", "8:00:00", "30", "45:30", "1-00:00:00", "2-12", "0-06:30")] == [
        "16:00:00", "1-08:00:00", "02:00:00", "03:02:00", "4-00:00:00", "10-00:00:00", "1-02:00:00"]
    for bad in ("", "abc", "1:2:3:4"):
        with pytest.raises(ValueError):
            fs.scale_time(bad)
    script = tmp_path / "job.sbatch"
    script.write_text("#!/bin/bash\n#SBATCH --time=01:00:00\n")
    with pytest.raises(fs.FullScoreError, match="--mem"):
        fs.job_resources(script)


# ---------------------------------------------------------------------------
# References only: export --tasks, then labels and compare as for a batch, then refs (Mac)
# ---------------------------------------------------------------------------

REF_TASKS = {                    # task -> (reference, second reference, alternatives)
    "t1": ("reference", "same_rows", {"a.equal": "ref_again", "a.differs": "label_flip", "a.broken": "broken"}),
    "t2": ("all_false", "missing_row", {}),          # one label only; the two references differ
    "t3": ("broken", None, {"b.span": "span_only"}),  # the reference does not run
    "t4": ("no_rows", None, {}),                      # the reference gives no row
    "t5": ("reference", "span_only", {}),             # the two references differ outside S1 only
}


def write_refs_export(root: Path, tasks: dict = REF_TASKS, heldout: bool = False) -> Path:
    """An export folder as ``fs.export_references`` writes it."""
    texts, entries = set(), {}
    for t, (ref, second, alts) in tasks.items():
        texts |= {CONFIGS[ref], *(CONFIGS[n] for n in alts.values()), *([CONFIGS[second]] if second else [])}
        entries[t] = {"folder": f"eval/tasks/{'heldout' if heldout else 'dev'}/{t}", "reference": sha(ref),
                      "second_reference": sha(second) if second else None,
                      "alternatives": {k: sha(n) for k, n in alts.items()}}
    manifest = {"format": fs.FORMAT, "batch": None, "batch_path": None, "references_only": True,
                "git_commit": "abc1234", "exported_at": "2026-12-05T10:00:00", "heldout": heldout, "run_limit": None,
                "task_root": f"eval/tasks/{'heldout' if heldout else 'dev'}", "tasks": entries, "runs": []}
    fs.write_export(root, manifest, {fs.config_sha(t): t for t in texts})
    return root


@pytest.fixture
def ref_scores(tmp_path):
    """The scores file of the references-only export of REF_TASKS on the synthetic shards, and its held-out twin."""
    meds, work = fake_meds(tmp_path / "meds"), tmp_path / "work"
    out = {}
    for heldout in (False, True):
        export = write_refs_export(tmp_path / f"export-{heldout}", heldout=heldout)
        fs.make_rows(meds, export, work, run=fake_run, log=quiet)
        out[heldout] = tmp_path / f"scores-{heldout}.json"
        fs.compare(meds, export, work, out[heldout], log=quiet)
    return out


def test_refs_gives_each_reference_its_size_and_checks_its_second_reference_and_alternatives(tmp_path, ref_scores):
    report = fs.write_references(ref_scores[False], tmp_path / "refs")
    assert json.loads((tmp_path / "refs" / "references.json").read_text()) == report
    t = report["tasks"]
    assert list(t) == sorted(REF_TASKS) and report["heldout"] is False
    r1 = t["t1"]["reference"]
    assert (r1["runs"], r1["n_rows"], r1["n_subjects"], r1["n_positive"], r1["n_positive_train"]) == (
        True, "1-9", "1-9", "1-9", "1-9")
    assert (r1["share_positive"], r1["one_label"], r1["no_rows"]) == (None, False, False)
    assert "n_rows_removed_s1" not in r1                                   # not written for any entry
    assert r1["splits"]["held_out"] == {"n_rows": None, "n_subjects": None, "n_positive": None}    # withheld
    assert t["t2"]["reference"]["one_label"] is True and t["t4"]["reference"]["no_rows"] is True
    assert t["t3"]["reference"] == {"sha": sha("broken"), "runs": False, "error_type": "ValueError"}
    assert t["t1"]["second_reference"] == {
        "exists": True, "sha": sha("same_rows"), "runs": True, "equal": True, "equal_s1": True,
        "comparison_withheld": False, "n_only_reference": 0, "n_only_second": 0, "n_label_differs": 0}
    t5 = t["t5"]["second_reference"]                     # 1 row only on each side: withheld
    assert (t5["equal"], t5["equal_s1"], t5["comparison_withheld"]) == (False, True, True)
    assert (t5["n_only_reference"], t5["n_only_second"], t5["n_label_differs"]) == (None, None, None)
    assert t["t3"]["second_reference"] == {"exists": False}
    alts = t["t1"]["alternatives"]
    assert alts["a.equal"] == {"sha": sha("ref_again"), "runs": True, "equal": True, "equal_s1": True,
                               "changes_no_row": True}                         # no size: not the reference
    assert (alts["a.differs"]["equal"], alts["a.differs"]["changes_no_row"]) == (False, False)
    assert report["scores"]["withheld"] == fs.WITHHELD
    assert alts["a.broken"] == {"sha": sha("broken"), "runs": False, "error_type": "ValueError",
                                "changes_no_row": None}
    assert t["t3"]["alternatives"]["b.span"]["equal"] is None              # its reference did not run
    assert report["counts"] == {
        "tasks": 5, "references_ran": 4, "references_not_run": 1, "references_pending": 0, "references_no_rows": 1,
        "references_one_label": 1, "second_references": 3, "second_references_not_run": 0,
        "second_references_pending": 0, "references_differ": 2, "references_differ_s1": 1, "alternatives": 4,
        "alternatives_not_run": 1, "alternatives_pending": 0, "alternatives_equal_reference": 1}


def test_refs_for_development_tasks_prints_the_tables(tmp_path, ref_scores, capsys):
    assert fs.main(["refs", "--scores", str(ref_scores[False]), "--out", str(tmp_path / "dev-refs")]) == 0
    shown = capsys.readouterr().out
    assert "t1" in shown and "a.equal" in shown and "| Task |" in shown
    md = (tmp_path / "dev-refs" / "references.md").read_text()
    assert md.splitlines()[0].startswith("Development tasks") and "changes no row on the full data" in md
    for text in (md, shown):         # no alternative's size; the second reference's counts withheld (1 row a side)
        assert "| t1 | a.differs | yes | no |  |" in text
        assert "| t1 | a.equal | yes | yes | its other answer changes no row on the full data |" in text
        assert "| t5 | yes | yes | no | withheld | withheld | withheld | yes |" in text
        assert "Rows S1 leaves out" not in text and "| One label only |" in text
    assert "Only the references' sizes are written." in md


def test_refs_for_heldout_tasks_prints_counts_only_and_marks_its_files_for_howie(tmp_path, ref_scores, capsys):
    out = tmp_path / "heldout-refs"
    assert fs.main(["refs", "--scores", str(ref_scores[True]), "--out", str(out)]) == 0
    shown = capsys.readouterr().out
    for name in [*REF_TASKS, "a.equal", "a.differs", "a.broken", "b.span"]:
        assert name not in shown, name
    lines = shown.splitlines()
    assert ("references: 5; ran: 4; did not run: 1; with no rows: 1; with one label only (no positive, or no "
            "negative): 1") in lines
    assert ("second references (reference_g.yaml): 3; ran: 3; did not run: 0; differ from the reference: 2 (under "
            "S1: 1)") in lines
    assert ("alternatives: 4; did not run: 1; give the reference's rows (their other answer changes no row on the "
            "full data): 1") in lines
    assert not any("|" in line for line in lines)
    for f in ("references.md", "references.json"):
        first = (out / f).read_text().splitlines()[0]
        assert "For Howie" in first and "held-out per-task values" in first, f
    assert json.loads((out / "references.json").read_text())["tasks"]["t1"]["reference"]["runs"] is True


def test_refs_shows_what_is_pending_and_the_steps_beyond_the_plan(tmp_path):
    """A partial scores file (compare, review G1 rigid rule d) and steps beyond the plan reach the refs report: its
    first lines say so, a pending reference, second reference or alternative is neither run nor not run, and the
    tables say pending."""
    ref = {"reference": True, "runs": True, "n_rows": 2250, "n_subjects": 2000, "n_positive": 150,
           "splits": {"train": {"n_rows": 2000, "n_subjects": 1800, "n_positive": 120}}, "one_label": False,
           "equal": True, "equal_s1": True}
    pend = {"reference": False, "runs": None, "pending": True, "pending_reason": "repeat"}
    doc = {"partial": True, "n_pending": 3, fs.BEYOND_PLAN: ["compare ran with --attempt 3", "another step"],
           "tasks": {"a": {"reference": "r", "reference_runs": True, "configs": {"r": ref, "g": pend},
                           "alternatives": {"k": {"sha": "p", "runs": None, "pending": True}}},
                     "b": {"reference": "x", "reference_runs": None, "reference_pending": True,
                           "configs": {"x": {**pend, "reference": True}}}},
           "manifest": {"tasks": {"a": {"folder": "f/a", "second_reference": "g"},
                                  "b": {"folder": "f/b", "second_reference": None}},
                        "heldout": False, "task_root": "eval/tasks/dev"},
           "export": {"heldout": False}}
    report = fs.references_report(doc)
    c = report["counts"]
    assert (c["references_ran"], c["references_not_run"], c["references_pending"]) == (1, 0, 1)
    assert (c["second_references_pending"], c["alternatives_pending"], c["alternatives_not_run"]) == (1, 1, 0)
    lines = fs.references_lines(report)
    assert lines[:3] == ["beyond the analysis plan, as asked for: compare ran with --attempt 3",
                         "beyond the analysis plan, as asked for: another step",
                         "PARTIAL: 3 configs of the scores file are pending (their labels job waits for the repeat, "
                         "analysis plan §9): references 1, second references 1, alternatives 1"]
    tables = "\n".join(fs.references_tables(report))
    assert "| b | pending | - |" in tables and "| a | yes | pending |" in tables and "| a | k | pending |" in tables


def test_refs_read_each_count_where_it_is_written_and_any_heldout_mark(tmp_path):
    """The reference's positives in the train split come from the split, not the total (plan §13); a second
    reference compared with a reference that did not run differs from nothing; any one held-out mark (the manifest,
    the export, the task root or the output folder) makes the report held-out."""
    import copy
    ref = {"reference": True, "runs": True, "n_rows": 2250, "n_subjects": 2000, "n_positive": 150,
           "splits": {"train": {"n_rows": 2000, "n_subjects": 1800, "n_positive": 120},
                      "tuning": {"n_rows": 250, "n_subjects": 200, "n_positive": 30},
                      "held_out": {"n_rows": 0, "n_subjects": 0, "n_positive": 0}},
           "one_label": False, "equal": True, "equal_s1": True, "n_rows_removed_s1": 20}
    second = {**ref, "reference": False, "equal": None, "equal_s1": None, "n_only_reference": None,
              "n_only_config": None, "n_label_differs": None}
    doc = {"tasks": {"a": {"reference": "r", "reference_runs": True, "configs": {"r": ref}},
                     "b": {"reference": "x", "reference_runs": False,
                           "configs": {"x": {"reference": True, "runs": False, "error_type": "ValueError"},
                                       "g": second}}},
           "manifest": {"tasks": {"a": {"folder": "f/a", "second_reference": None},
                                  "b": {"folder": "f/b", "second_reference": "g"}},
                        "heldout": False, "task_root": "eval/tasks/dev"},
           "export": {"heldout": False}}
    report = fs.references_report(doc)
    assert report["tasks"]["a"]["reference"]["n_positive_train"] == 120 and report["heldout"] is False
    c = report["counts"]
    assert (c["second_references"], c["references_differ"], c["references_differ_s1"]) == (1, 0, 0)
    for mark in (lambda d: d["manifest"].update(heldout=True), lambda d: d["export"].update(heldout=True),
                 lambda d: d["manifest"].update(task_root="eval/tasks/heldout")):
        d = copy.deepcopy(doc)
        mark(d)
        assert fs.references_report(d)["heldout"] is True
    assert fs.references_report(doc, out=tmp_path / "heldout-refs")["heldout"] is True


def test_share_positive_comes_from_the_published_counts_only():
    assert fs.share_positive(700, 5000) == 0.14 and fs.share_positive(0, 5000) == 0.0
    for pos, rows in (("1-9", 5000), ("1-9", "1-9"), (0, 0), (None, None), (3, "1-9")):
        assert fs.share_positive(pos, rows) is None
    assert fs.share_text(700, 5000) == "14.00%" and fs.share_text("1-9", 5000) == "<= 0.18%"
    assert fs.share_text(0, 0) == "-" and fs.share_text("1-9", "1-9") == "-"
    # a total written as a range (fs.withhold_splits): the lowest and the highest share the counts allow
    assert fs.share_positive("13-21", 95) is None and fs.share_text("13-21", 95) == "13.68% to 22.11%"
    assert fs.share_text(150, "2001-2009") == "7.47% to 7.50%" and fs.share_text("1-9", "2001-2009") == "0.05% to 0.45%"
    assert fs.share_text(None, 95) == "-" and fs.share_text("13-21", None) == "-" and fs.share_text(3, "1-9") == "-"


def assert_no_split_given_back(doc: dict) -> None:
    """In every config entry that ran, the per-split counts are all exact (0, or 10 and more), or the tuning and
    held_out counts are withheld: never a banded cell next to exact ones that sum to a total (analysis plan §3)."""
    for task in doc["tasks"].values():
        for e in (e for e in task["configs"].values() if e["runs"] and "splits" in e):
            if not all(isinstance(v, int) for c in e["splits"].values() for v in c.values()):
                assert all(v is None for sp, c in e["splits"].items() if sp != "train" for v in c.values()), e


def assert_no_small_counts(doc: dict) -> None:
    """Every whole number outside the embedded manifest is 0 or at least 10, except the structural ones (the number
    of pending configs counts configs, not patients or rows)."""
    structural = {"format", "n_shards", "run_limit", "attempt", "n_pending"}

    def walk(x, key=None):
        if isinstance(x, dict):
            for k, v in x.items():
                if k != "manifest":
                    walk(v, k)
        elif isinstance(x, list):
            for v in x:
                walk(v, key)
        elif isinstance(x, int) and not isinstance(x, bool) and key not in structural:
            assert x == 0 or x >= 10, (key, x)
    walk(doc)


# ---------------------------------------------------------------------------
# Apply (development Mac)
# ---------------------------------------------------------------------------

def scores_for(manifest: dict, entries: dict[str, dict], reference_runs: bool = True) -> dict:
    """A scores document as compare writes it, with the given entries for the configs of the plain task."""
    return {"format": fs.FORMAT, "created": "2026-12-05T10:00:00", "code_commit": "def5678",
            "labels": {"version": "0123456789abcdef", "packages": {"es-aces": "0.8.2"}, "python": "3.12"},
            "dataset": {"dataset_name": "MIMIC-IV", "dataset_version": "3.1:0.5.0", "etl_name": "MEDS_transforms",
                        "etl_version": "0.7.4", "meds_version": "0.4.1", "n_shards": 366, "n_subjects": 364627},
            "export": {"batch": manifest["batch"], "git_commit": manifest["git_commit"]},
            "s1": {"n_spans": 1000, "n_spans_hospital": 900, "n_spans_icu": 100},
            "tasks": {PLAIN.name: {"reference": manifest["tasks"][PLAIN.name]["reference"],
                                   "reference_runs": reference_runs, "configs": entries}},
            "manifest": manifest}


def entry(equal: bool | None, equal_s1: bool | None = None, runs: bool = True, reference: bool = False, **kw) -> dict:
    """A config entry as compare writes it: ``kw`` sets raw values (exact counts) before the rule and the band
    (``fs.comparison_small``, ``fs.written_entry``, ``fs.publish``). Not equal: 12 rows only the reference has and 3
    label changes, so the comparison is withheld; with ``n_label_differs=0`` it is written. The S1 counts are raw
    only: the scores file writes equal_s1 alone."""
    if not runs:
        return {"reference": reference, "runs": False, "error_type": kw.get("error_type", "AcesError(MemoryError)")}
    equal_s1 = equal if equal_s1 is None else equal_s1
    out = {"reference": reference, "runs": True, "n_rows": 5000, "n_subjects": 4000, "n_positive": 700,
           "one_label": False, "digest": "x", "equal": equal, "n_only_reference": 0 if equal else 12,
           "n_only_config": 0, "n_label_differs": 0 if equal else 3, "jaccard_rows": 1.0 if equal else 0.99,
           "jaccard_keys": 1.0 if equal else 0.995, "label_agreement": 1.0 if equal else 0.998,
           "equal_s1": equal_s1, "n_only_reference_s1": 0 if equal_s1 else 12, "n_only_config_s1": 0,
           "n_label_differs_s1": 0, "jaccard_rows_s1": 1.0 if equal_s1 else 0.99,
           "jaccard_keys_s1": 1.0 if equal_s1 else 0.995, "label_agreement_s1": 1.0}
    out.update(kw)
    if equal is not None:
        common = out["n_rows"] - out["n_only_config"] - out["n_label_differs"]
        out["cells"] = {"common": common, "only_reference": out["n_only_reference"],
                        "only_config": out["n_only_config"], "label_differs": out["n_label_differs"],
                        "keys_agree": common, "keys_disagree": out["n_label_differs"],
                        "keys_only_reference": out["n_only_reference"], "keys_only_config": out["n_only_config"]}
    return fs.publish(fs.written_entry(out, fs.comparison_small(out) and out["equal"] is False))


@pytest.fixture
def scored(tmp_path, batch):
    """The batch, its export, and a scores file: REF equals the reference; OTHER equals it under S1 only; WRONG
    differs; BIG does not run on the full data."""
    m = fs.export(batch, tmp_path / "export")
    doc = scores_for(m, {fs.config_sha(REF): entry(True, reference=True), fs.config_sha(OTHER): entry(False, True),
                         fs.config_sha(WRONG): entry(False), fs.config_sha(BIG): entry(None, runs=False)})
    path = tmp_path / "full_scores.json"
    path.write_text(json.dumps(doc))
    return batch, path, doc


def test_apply_rescores_every_row_from_the_full_data_and_keeps_the_demo_values(tmp_path, scored):
    batch, scores, _ = scored
    out = tmp_path / "eval" / "dev-x-full"
    info, rows = fs.apply_scores(batch, scores, out, figures=False)
    by = {(r["label"], r["run_index"]): r for r in read_rows(out)}
    assert len(by) == 6 and [r["run_id"] for r in rows] == [r["run_id"] for r in read_rows(batch)]

    single = by[("single", 0)]                       # right on the full data and on the hidden patients
    assert (single["status"], single["correct"], single["runs"], single["full_equal"], single["full_runs"]) == (
        "correct", True, True, True, True)
    assert (single["pre_audit_status"], single["pre_audit_correct"], single["repaired"], single["regressed"]) == (
        "correct", True, False, False)
    assert single["demo_status"] == "correct" and single["jaccard"] == 1.0 and single["demo_jaccard"] == 1.0

    fixed = by[("fixed", 0)]                         # right on the demo, wrong on the full data
    assert (fixed["demo_status"], fixed["demo_correct"], fixed["status"], fixed["correct"]) == (
        "correct", True, "runs_but_wrong", False)
    assert (fixed["full_equal"], fixed["full_equal_s1"], fixed["full_comparison_withheld"]) == (False, True, True)
    assert fixed["full_n_label_differs"] is None and fixed["jaccard"] is None and fixed["demo_jaccard"] == 1.0
    assert (fixed["full_n_only_reference"], fixed["full_jaccard_keys"], fixed["full_label_agreement"]) == (
        None, None, None)                                                   # withheld: 3 label changes
    assert (fixed["full_jaccard_keys_s1"], fixed["full_label_agreement_s1"]) == (None, None)   # never written
    assert (fixed["pre_audit_status"], fixed["pre_audit_correct"], fixed["full_pre_audit_equal"]) == (
        "runs_but_wrong", False, False)
    assert (fixed["repaired"], fixed["regressed"], fixed["demo_repaired"]) == (False, False, True)

    big = by[("adaptive", 0)]                        # runs on the demo, not on the full data
    assert (big["demo_status"], big["status"], big["runs"], big["demo_runs"]) == ("runs_but_wrong", "failed", False, True)
    assert (big["full_runs"], big["full_error_type"], big["full_equal"], big["jaccard"]) == (
        False, "AcesError(MemoryError)", None, None)
    assert big["pre_audit_status"] == "failed"       # never audited: the pre-audit config is the final one

    none = by[("adaptive", 1)]                       # no config
    assert (none["status"], none["full_runs"], none["full_equal"], none["pre_audit_status"]) == (
        "failed", None, None, "failed")

    unsaved = by[("fixed", 1)]                       # audited, its first audited config not saved: failed before
    assert (unsaved["status"], unsaved["pre_audit_status"], unsaved["repaired"]) == ("correct", "failed", True)

    hidden_wrong = by[("single", 1)]                 # the full data agrees, a hidden patient does not
    assert (hidden_wrong["full_equal"], hidden_wrong["status"]) == (False, "runs_but_wrong")
    assert (hidden_wrong["pre_audit_status"], hidden_wrong["regressed"]) == ("correct", True)
    assert (hidden_wrong["full_variant"], info["variant"]) == ("strict", "strict")

    prov = json.loads((out / fs.PROVENANCE).read_text())
    assert prov == info and prov["source"].endswith("dev-x") and prov["rows"] == 6
    assert prov["scores"]["dataset"]["dataset_version"] == "3.1:0.5.0" and prov["scores"]["code_commit"] == "def5678"
    assert prov["scores"]["labels"]["version"] == "0123456789abcdef"            # the label version the scores read
    assert prov["scores"]["full_data"] is True and fulldata.check(out) is None      # the accepted full build
    assert prov["crosstab"]["fixed"] == {"correct": {"runs_but_wrong": 1, "correct": 1}}
    assert prov["crosstab"]["adaptive"] == {"runs_but_wrong": {"failed": 1}, "failed": {"failed": 1}}
    assert prov["changed"]["status"] == 2 and prov["status_changes"] and prov["status_changes_count"] == 2
    assert {(c["label"], c["task_id"], c["run_index"]) for c in prov["status_changes"]} == {
        ("fixed", PLAIN.name, 0), ("adaptive", PLAIN.name, 0)}
    assert (out / "summary.json").is_file() and (out / "table.md").is_file()
    assert (out / "config.resolved.yaml").read_text() == (batch / "config.resolved.yaml").read_text()


def test_apply_under_s1_compares_without_the_same_minute_spans(tmp_path, scored):
    batch, scores, _ = scored
    info, rows = fs.apply_scores(batch, scores, tmp_path / "s1", s1=True, figures=False)
    fixed = next(r for r in rows if (r["label"], r["run_index"]) == ("fixed", 0))
    assert (fixed["status"], fixed["full_equal"], fixed["full_equal_s1"], fixed["jaccard"]) == (
        "correct", False, True, None)                    # no overlap is written under S1
    assert fixed["full_variant"] == info["variant"] == "s1"


def test_apply_writes_null_where_the_scores_file_withholds_a_comparison(tmp_path, batch):
    """A config whose comparison has a count from 1 to 9 has no count and no index in the scores file
    (fs.linked_withheld): its rows' jaccard, full_n_*, full_jaccard_keys and full_label_agreement are null and
    full_comparison_withheld is true; a config without such a count keeps them. Under S1 nothing is written."""
    m = fs.export(batch, tmp_path / "export")
    doc = scores_for(m, {fs.config_sha(REF): entry(True, reference=True),
                         fs.config_sha(OTHER): entry(False, n_label_differs=0),      # 12 rows only the reference has
                         fs.config_sha(WRONG): entry(False),                         # and 3 label changes
                         fs.config_sha(BIG): entry(None, runs=False)})
    wrong_entry = doc["tasks"][PLAIN.name]["configs"][fs.config_sha(WRONG)]
    assert "n_rows" not in wrong_entry and wrong_entry["comparison_withheld"] is True
    (tmp_path / "s.json").write_text(json.dumps(doc))
    for s1 in (False, True):
        _, rows = fs.apply_scores(batch, tmp_path / "s.json", tmp_path / f"out-{s1}", s1=s1, figures=False)
        by = {(r["label"], r["run_index"]): r for r in rows}
        fixed, wrong = by[("fixed", 0)], by[("single", 1)]                           # OTHER, WRONG
        assert (fixed["full_comparison_withheld"], wrong["full_comparison_withheld"]) == (False, True)
        assert (fixed["jaccard"], fixed["full_jaccard_keys"], fixed["full_label_agreement"]) == (
            (None, 0.995, 0.998) if s1 else (0.99, 0.995, 0.998))
        assert (fixed["full_n_only_reference"], fixed["full_n_label_differs"]) == (12, 0)
        assert (wrong["jaccard"], wrong["full_jaccard_keys"], wrong["full_label_agreement"]) == (None, None, None)
        assert (wrong["full_n_only_reference"], wrong["full_n_label_differs"]) == (None, None)
        assert (wrong["full_jaccard_keys_s1"], wrong["full_n_label_differs_s1"]) == (None, None)


def test_apply_copies_the_runner_s_logs_and_how_the_rows_were_scored(tmp_path, scored):
    batch, scores, _ = scored
    attempts = [{"label": "single", "task_id": PLAIN.name, "run_index": i, "class": "ok"} for i in (0, 1)]
    (batch / "attempts.jsonl").write_text("".join(json.dumps(a) + "\n" for a in attempts))
    (batch / "rescore.json").write_text(json.dumps({"task_root": None, "variant": {"same_minute_free": False}}))
    out = tmp_path / "copy"
    fs.apply_scores(batch, scores, out, figures=False)
    assert (out / "attempts.jsonl").read_text() == (batch / "attempts.jsonl").read_text()
    assert (out / "rescore.json").read_text() == (batch / "rescore.json").read_text()


def test_apply_carries_over_no_file_computed_from_demo_statuses(tmp_path, scored, capsys):
    # coverage.jsonl's S2 flags read the status of the run's row (eval/coverage.py), which in the source is the demo
    # data's: it stays behind, and coverage runs on the new folder (ROADMAP W7.4). What apply copies holds no status:
    # the runner's logs, the batch config, rescore.json (the task folders and the variant the rows were scored with)
    batch, scores, _ = scored
    cov = {"preview": "DEMO PREVIEW", "label": "fixed", "task_id": PLAIN.name, "run_index": 0, "patient_recall": 1.0,
           "s2a": False, "s2b": True, "s2a_data": "demo"}
    (batch / "coverage.jsonl").write_text(json.dumps(cov) + "\n")
    (batch / "attempts.jsonl").write_text(json.dumps({"label": "single", "task_id": PLAIN.name, "run_index": 0,
                                                      "class": "complete"}) + "\n")
    (batch / "rescore.json").write_text(json.dumps({"task_root": None, "variant": {"same_minute_free": False}}))
    out = tmp_path / "out"
    assert fs.main(["apply", str(batch), "--scores", str(scores), "--out", str(out)]) == 0
    assert not (out / "coverage.jsonl").exists()
    assert sorted(p.name for p in out.iterdir() if not p.name.startswith("fig_")) == [
        "attempts.jsonl", "config.resolved.yaml", fs.PROVENANCE, "rescore.json", "scores.jsonl", "summary.json",
        "table.md"]
    assert json.loads((out / fs.PROVENANCE).read_text())["not_copied"] == ["coverage.jsonl"]
    shown = capsys.readouterr().out
    assert f"python -m clinforma.eval.coverage {out}" in shown and "demo" in shown


def with_alternatives(doc: dict) -> dict:
    """The scores of the plain task with its two alternatives: cohort.sampling runs and gives OTHER's rows (and
    WRONG's under S1); outcome.boundary does not run."""
    t, alts = doc["tasks"][PLAIN.name], doc["manifest"]["tasks"][PLAIN.name]["alternatives"]
    t["alternatives"] = {                       # OTHER's sizes, withheld (3 label changes), are repeated
        "cohort.sampling": {"sha": alts["cohort.sampling"], "runs": True, "n_rows": None, "n_subjects": None,
                            "n_positive": None, "equal": False, "equal_s1": False},
        "outcome.boundary": {"sha": alts["outcome.boundary"], "runs": False, "error_type": "AcesError(KeyError)"}}
    for e in t["configs"].values():
        if e["runs"]:
            e.update(equal_alternatives=[], equal_alternatives_s1=[])
    t["configs"][fs.config_sha(OTHER)].update(equal_alternatives=["cohort.sampling"],
                                              equal_alternatives_s1=["cohort.sampling"])
    t["configs"][fs.config_sha(WRONG)]["equal_alternatives_s1"] = ["cohort.sampling"]
    return doc


def test_apply_writes_which_alternatives_give_the_final_config_s_rows(tmp_path, scored):
    batch, scores, doc = scored
    scores.write_text(json.dumps(with_alternatives(doc)))
    info, rows = fs.apply_scores(batch, scores, tmp_path / "out", figures=False)
    by = {(r["label"], r["run_index"]): r for r in read_rows(tmp_path / "out")}
    pair = {k: (r["full_equal_alternatives"], r["full_equal_alternatives_s1"]) for k, r in by.items()}
    assert pair[("fixed", 0)] == (["cohort.sampling"], ["cohort.sampling"])    # an alternative gives its rows
    assert pair[("single", 0)] == pair[("fixed", 1)] == ([], [])                # none does
    assert pair[("single", 1)] == ([], ["cohort.sampling"])                     # under S1 only
    assert pair[("adaptive", 0)] == (None, None)                                # did not run on the full data
    assert pair[("adaptive", 1)] == (None, None)                                # no final config
    assert info["alternatives_not_run"] == {PLAIN.name: 1}
    assert json.loads((tmp_path / "out" / fs.PROVENANCE).read_text())["alternatives_not_run"] == {PLAIN.name: 1}
    held = batch.parent / "heldout-x"                                           # held-out: a total, no task named
    batch.rename(held)
    info, _ = fs.apply_scores(held, scores, tmp_path / "heldout-x-full", figures=False)
    assert info["alternatives_not_run"] == 1


def test_alternatives_not_run_are_counted_per_task_and_as_a_total_for_heldout(tmp_path, scored):
    scored_tasks = {"t1": {"alternatives": {"a": {"runs": False}, "b": {"runs": False}, "c": {"runs": True}}},
                    "t2": {"alternatives": {"a": {"runs": True}}}, "t3": {"configs": {}}}
    assert fs.alternatives_not_run(scored_tasks, ["t3", "t1", "t2"]) == {"t1": 2, "t2": 0, "t3": None}
    batch, scores, doc = scored
    doc = with_alternatives(doc)
    alts = doc["tasks"][PLAIN.name]["alternatives"]
    alts["cohort.sampling"] = {"sha": alts["cohort.sampling"]["sha"], "runs": False, "error_type": "MemoryError"}
    for e in doc["tasks"][PLAIN.name]["configs"].values():
        if e["runs"]:
            e.update(equal_alternatives=[], equal_alternatives_s1=[])
    scores.write_text(json.dumps(doc))
    assert fs.apply_scores(batch, scores, tmp_path / "dev-full", figures=False)[0]["alternatives_not_run"] == {
        PLAIN.name: 2}
    held = batch.parent / "heldout-x"
    batch.rename(held)
    info, _ = fs.apply_scores(held, scores, tmp_path / "heldout-x-full", figures=False)
    assert info["alternatives_not_run"] == 2                  # both of the one task's: the total, not a count of tasks


def test_apply_without_alternatives_in_the_scores_writes_none(tmp_path, scored):
    batch, scores, _ = scored                        # the scores have no alternatives for the task: an older export
    info, rows = fs.apply_scores(batch, scores, tmp_path / "out", figures=False)
    assert all(r["full_equal_alternatives"] is None and r["full_equal_alternatives_s1"] is None for r in rows)
    assert info["alternatives_not_run"] == {PLAIN.name: None}


def test_apply_refuses_alternatives_that_changed_since_the_export(tmp_path, batch):
    import shutil
    root = tmp_path / "tasks"
    shutil.copytree(PLAIN, root / PLAIN.name)
    (batch / "rescore.json").write_text(json.dumps({"task_root": str(root), "variant": {}}))
    m = fs.export(batch, tmp_path / "export")
    doc = scores_for(m, {fs.config_sha(REF): entry(True, reference=True), fs.config_sha(OTHER): entry(False),
                         fs.config_sha(WRONG): entry(False), fs.config_sha(BIG): entry(None, runs=False)})
    (tmp_path / "s.json").write_text(json.dumps(doc))
    fs.apply_scores(batch, tmp_path / "s.json", tmp_path / "before", figures=False)
    (root / PLAIN.name / "alternatives" / "outcome.boundary.yaml").write_text(ALTS["outcome.boundary"] + "# edited\n")
    with pytest.raises(fs.FullScoreError, match="alternatives"):
        fs.apply_scores(batch, tmp_path / "s.json", tmp_path / "after", figures=False)


def test_apply_copies_the_lock_record_of_the_confirmatory_data(tmp_path, scored):
    batch, scores, _ = scored
    fs.apply_scores(batch, scores, tmp_path / "unlocked", figures=False)
    assert not (tmp_path / "unlocked" / "lock.json").exists()
    lock = {"locked_at": "2026-12-10T08:00:00", "runs": 3, "reason": "every cell settled; reference check closed"}
    (batch / "lock.json").write_text(json.dumps(lock))
    out = tmp_path / "locked"
    fs.apply_scores(batch, scores, out, figures=False)
    assert (out / "lock.json").read_text() == (batch / "lock.json").read_text()


def test_apply_keeps_the_fields_the_tables_read(tmp_path, scored):
    batch, scores, _ = scored
    _, rows = fs.apply_scores(batch, scores, tmp_path / "out", figures=False)
    for r in rows:
        for f in ("demo_status", "demo_correct", "status", "jaccard", "full_jaccard_keys", "full_label_agreement",
                  "full_n_only_reference", "full_n_only_config", "full_n_label_differs"):
            assert f in r, f


def test_apply_follows_the_export_s_run_limit(tmp_path, batch):
    m = fs.export(batch, tmp_path / "export", run_limit=1)
    doc = scores_for(m, {fs.config_sha(REF): entry(True, reference=True), fs.config_sha(OTHER): entry(False),
                         fs.config_sha(WRONG): entry(False), fs.config_sha(BIG): entry(None, runs=False)})
    (tmp_path / "s.json").write_text(json.dumps(doc))
    attempts = [{"label": "single", "task_id": PLAIN.name, "run_index": i, "class": "ok"} for i in (0, 1)]
    (batch / "attempts.jsonl").write_text("".join(json.dumps(a) + "\n" for a in attempts))
    info, rows = fs.apply_scores(batch, tmp_path / "s.json", tmp_path / "out", figures=False)
    assert {r["run_index"] for r in rows} == {0} and info["left_out"] == 3
    assert yaml.safe_load((tmp_path / "out" / "config.resolved.yaml").read_text())["runs"] == 1
    assert [json.loads(x)["run_index"] for x in (tmp_path / "out" / "attempts.jsonl").read_text().splitlines()] == [0]


def test_apply_refuses_configs_that_changed_since_the_export(tmp_path, scored, runs):
    batch, scores, _ = scored
    state = RunState.load(runs / "r-single-0" / "state.json")
    state.final_config = REF + "# edited\n"
    state.save(runs / "r-single-0")
    with pytest.raises(fs.FullScoreError, match="1 run"):
        fs.apply_scores(batch, scores, tmp_path / "out", figures=False)
    assert not (tmp_path / "out").exists()


def test_apply_refuses_a_config_without_a_score(tmp_path, scored):
    batch, scores, doc = scored
    del doc["tasks"][PLAIN.name]["configs"][fs.config_sha(WRONG)]
    scores.write_text(json.dumps(doc))
    with pytest.raises(fs.FullScoreError, match="no score"):
        fs.apply_scores(batch, scores, tmp_path / "out", figures=False)


def test_apply_refuses_a_batch_whose_every_reference_did_not_run_on_the_full_data(tmp_path, scored):
    batch, scores, doc = scored
    doc["tasks"][PLAIN.name]["reference_runs"] = False
    scores.write_text(json.dumps(doc))
    with pytest.raises(fs.FullScoreError, match="the reference of every task of the batch .1 task. did not run"):
        fs.apply_scores(batch, scores, tmp_path / "out", figures=False)
    assert not (tmp_path / "out").exists()


def second_task_without_reference(tmp_path: Path, batch: Path, doc: dict) -> tuple[str, Path]:
    """The batch with a second development task, run once by each system with its reference as the final config,
    whose reference did not run on the full data (compare: JobStoppedTwice); its runner's log holds an attempt of
    every run of both tasks and a note of the whole batch. Returns the task and the scores file."""
    second = next(t for t in DEV_TASKS if t != PLAIN.name)
    ref2 = (DEV / second / "reference.yaml").read_text()
    extra = []
    for system in ("single", "fixed", "adaptive"):
        save(f"r2-{system}-0", ref2, system=system, task_id=second)
        extra.append(row(system, task_id=second, run_id=f"r2-{system}-0"))
    rows = read_rows(batch) + extra
    (batch / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    attempts = [{"label": r["label"], "task_id": r["task_id"], "run_index": r["run_index"], "class": "complete"}
                for r in rows]
    attempts.append({"kind": "note", "at": "2026-12-06T10:00:00-05:00"})
    (batch / "attempts.jsonl").write_text("".join(json.dumps(a) + "\n" for a in attempts))
    m = fs.export(batch, tmp_path / "export2")
    plain = doc["tasks"][PLAIN.name]
    doc = {**doc, "manifest": m, "tasks": {
        PLAIN.name: {**plain, "reference": m["tasks"][PLAIN.name]["reference"]},
        second: {"reference": m["tasks"][second]["reference"], "reference_runs": False,
                 "configs": {fs.config_sha(ref2): {"reference": True, "runs": False,
                                                   "error_type": fs.JOB_STOPPED_TWICE}}}}}
    path = tmp_path / "s2.json"
    path.write_text(json.dumps(doc))
    return second, path


def test_apply_leaves_out_the_runs_of_a_task_whose_reference_did_not_run_and_applies_the_others(tmp_path, scored,
                                                                                                capsys):
    """Decided Dec 4 (review G1, rigid rule e): a task whose reference did not run on the full data no longer stops
    the batch. apply writes the other tasks' runs with their full-data verdicts and leaves that task's runs out of
    the folder (its score rows and its runner's records, so that every analysis leaves the task out: plan §13 counts
    such a reference as a defect of the task, never as a failure of a system); fullscore.json records them
    (reference_did_not_run) and the step (beyond_plan), apply prints the count, and every tool stamps the folder."""
    batch, _, doc = scored
    second, scores = second_task_without_reference(tmp_path, batch, doc)
    out = tmp_path / "eval" / "dev-x-full"
    assert fs.main(["apply", str(batch), "--scores", str(scores), "--out", str(out)]) == 0
    rows = read_rows(out)
    assert len(rows) == 6 and {r["task_id"] for r in rows} == {PLAIN.name}
    assert {(r["label"], r["run_index"]): r["status"] for r in rows}[("single", 0)] == "correct"
    attempts = [json.loads(x) for x in (out / "attempts.jsonl").read_text().splitlines()]
    assert {a.get("task_id") for a in attempts} == {PLAIN.name, None} and len(attempts) == 7    # the note stays
    info = json.loads((out / fs.PROVENANCE).read_text())
    assert info["reference_did_not_run"] == {"tasks": 1, "rows": 3, "task_ids": [second]}
    assert (info["rows"], info["source_rows"], info["left_out"], info["left_out_after_lock"]) == (6, 9, 0, 0)
    note = ("the runs of 1 task whose reference did not run on the full data (3 rows) are left out of this folder, "
            "and every analysis leaves the task out: analysis plan §13 counts such a reference as a defect of the "
            "task, corrected before the batch")
    assert info[fs.BEYOND_PLAN] == [note] and info["partial"] is False
    shown = capsys.readouterr().out
    assert (f"warning: the reference of 1 task did not run on the full data: its 3 rows are left out of {out}, and "
            "every analysis leaves the task out (analysis plan §13: a defect of the task; correct it, then export, "
            f"label, compare and apply again): {second}") in shown
    assert fulldata.check(out) == "\n".join([fulldata.BEYOND_PLAN_STAMP, f"- {note}"])
    assert fulldata.scored_on_full_data(out)                      # a result, labelled by what produced it


def test_apply_to_a_heldout_batch_counts_the_tasks_whose_reference_did_not_run_and_names_none(tmp_path, scored,
                                                                                               capsys):
    batch, _, doc = scored
    second, scores = second_task_without_reference(tmp_path, batch, doc)
    held = batch.rename(batch.parent / "heldout-x")
    out = tmp_path / "eval" / "heldout-x-full"
    assert fs.main(["apply", str(held), "--scores", str(scores), "--out", str(out)]) == 0
    info = json.loads((out / fs.PROVENANCE).read_text())
    assert info["heldout"] is True
    assert info["reference_did_not_run"] == {"tasks": 1, "rows": 3, "task_ids": []}
    assert info["run_limit"] == 1 and info["left_out"] == 3                 # before the lock: run index 0 alone
    assert {(r["task_id"], r["run_index"]) for r in read_rows(out)} == {(PLAIN.name, 0)}
    shown = capsys.readouterr().out
    assert "warning: the reference of 1 task did not run on the full data: its 3 rows are left out" in shown
    assert second not in shown and second not in json.dumps(info)


PENDING_ENTRY = {"reference": False, "runs": None, "pending": True, "pending_reason": "repeat"}


def test_apply_carries_pending_configs_through_and_counts_none_of_their_runs_as_correct(tmp_path, scored):
    """Decided Dec 4 (review G1, rigid rule d): compare writes partial scores, and apply carries a pending config
    through: its run is failed and not correct, neither repaired nor regressed, and the folder is partial, which
    every tool stamps (fulldata.PARTIAL_STAMP) and which is not a result."""
    batch, scores, doc = scored
    configs = doc["tasks"][PLAIN.name]["configs"]
    configs[fs.config_sha(OTHER)] = PENDING_ENTRY                          # fixed 0's final config
    configs[fs.config_sha(WRONG)] = PENDING_ENTRY                          # fixed 0's first audited config
    scores.write_text(json.dumps({**doc, "partial": True, "n_pending": 2}))
    out = tmp_path / "eval" / "dev-x-full"
    info, rows = fs.apply_scores(batch, scores, out, figures=False)
    by = {(r["label"], r["run_index"]): r for r in rows}
    fixed = by[("fixed", 0)]
    assert (fixed["full_pending"], fixed["full_pre_audit_pending"], fixed["status"], fixed["correct"]) == (
        True, True, "failed", False)
    assert (fixed["runs"], fixed["full_runs"], fixed["full_equal"], fixed["jaccard"]) == (False, None, None, None)
    assert (fixed["pre_audit_status"], fixed["repaired"], fixed["regressed"]) == ("failed", False, False)
    single = by[("single", 1)]                                             # final WRONG pending, first audited REF
    assert (single["full_pending"], single["full_pre_audit_pending"], single["pre_audit_correct"]) == (
        True, False, True)
    assert single["regressed"] is False                                    # unknown while its final is pending
    assert by[("single", 0)]["full_pending"] is False and by[("single", 0)]["status"] == "correct"
    assert info["partial"] is True and info["scores"]["partial"] is True and info["scores"]["n_pending"] == 2
    assert info["pending"] == {"rows": 2, "alternatives": 0,
                               "runs": [{"label": "fixed", "task_id": PLAIN.name, "run_index": 0},
                                        {"label": "single", "task_id": PLAIN.name, "run_index": 1}]}
    assert json.loads((out / fs.PROVENANCE).read_text())["partial"] is True
    assert fulldata.full_build_rows(out) and not fulldata.scored_on_full_data(out)
    assert (out / "table.md").read_text().startswith(fulldata.PARTIAL_STAMP)
    assert fulldata.check(out).split("\n")[1].startswith("Pending rows: 2; pending alternatives: 0.")


def test_apply_over_partial_scores_leaves_every_run_of_a_task_with_a_pending_reference_pending(tmp_path, batch,
                                                                                              capsys):
    """A task whose reference waits for the repeat has nothing to compare with yet: compare writes its other configs
    without a comparison and the reference pending, and apply leaves every run of the task pending, never wrong."""
    export = tmp_path / "export"
    fs.export(batch, export)
    meds, work, scores = fake_meds(tmp_path / "meds"), tmp_path / "work", tmp_path / "s.json"

    def run(cfg, shard):                       # the reference runs out of memory; every other config gives rows
        if cfg == REF:
            raise MemoryError()
        return frame(REFERENCE_ROWS)

    fs.make_rows(meds, export, work, run=run, log=quiet)
    with pytest.raises(fs.RepeatNeeded, match="1 of the"):
        fs.compare(meds, export, work, scores, log=quiet)
    task = json.loads(scores.read_text())["tasks"][PLAIN.name]
    assert (task["reference_runs"], task["reference_pending"]) == (None, True)
    assert task["configs"][fs.config_sha(REF)] == {"reference": True, "runs": None, "pending": True,
                                                   "pending_reason": "repeat"}
    assert task["configs"][fs.config_sha(OTHER)]["runs"] is True and task["configs"][fs.config_sha(OTHER)]["equal"] is None
    assert all(a == {"sha": a["sha"], "runs": True, "equal": None, "equal_s1": None}
               for a in task["alternatives"].values())
    out = tmp_path / "eval" / "dev-x-full"
    assert fs.main(["apply", str(batch), "--scores", str(scores), "--out", str(out)]) == 0
    rows = read_rows(out)
    with_config = [r for r in rows if r["full_runs"] is not None or r["full_pending"]]
    assert len(with_config) == 5 and all(r["full_pending"] and r["status"] == "failed" for r in with_config)
    assert not any(r["correct"] for r in rows)
    shown = capsys.readouterr().out
    assert "warning: partial scores: 5 rows and 0 alternatives pending" in shown


def test_apply_needs_rows_that_record_the_hidden_result_apart(tmp_path, scored):
    batch, scores, _ = scored
    rows = read_rows(batch)
    for r in rows[:2]:
        del r["pre_audit_hidden_pass"]
    (batch / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    with pytest.raises(fs.FullScoreError, match="rescore"):
        fs.apply_scores(batch, scores, tmp_path / "out", figures=False)


def test_apply_never_writes_over_a_batch_or_applies_twice(tmp_path, scored):
    batch, scores, _ = scored
    out = tmp_path / "out"
    out.mkdir()
    (out / "x").write_text("x")
    with pytest.raises(fs.FullScoreError):
        fs.apply_scores(batch, scores, out, figures=False)
    with pytest.raises(fs.FullScoreError):
        fs.apply_scores(batch, scores, batch / "inside", figures=False)
    fs.apply_scores(batch, scores, tmp_path / "once", figures=False)
    with pytest.raises(fs.FullScoreError, match="already"):
        fs.apply_scores(tmp_path / "once", scores, tmp_path / "twice", figures=False)


def _all_runs_scored(tmp_path: Path, runs) -> tuple[Path, Path]:
    """A batch with run indices 0 to 2 exported whole as a development batch (before the rule of the lock, or by an
    older export), its scores file, and its attempt log; then renamed held-out (a scratch folder)."""
    dev = three_runs(tmp_path, "dev-x")
    m = fs.export(dev, tmp_path / "export")
    scores = tmp_path / "s.json"
    scores.write_text(json.dumps(scores_for(m, {fs.config_sha(REF): entry(True, reference=True)})))
    attempts = [{"label": "single", "task_id": PLAIN.name, "run_index": i, "class": "complete"} for i in range(3)]
    (dev / "attempts.jsonl").write_text("".join(json.dumps(a) + "\n" for a in attempts))
    return dev.rename(dev.parent / "heldout-x"), scores


def test_apply_to_a_heldout_batch_with_later_runs_keeps_run_index_0_until_the_lock(tmp_path, runs, capsys):
    # plan §2: until the lock the score rows of run index 1 and 2 are not read; apply keeps run index 0 alone
    held, scores = _all_runs_scored(tmp_path, runs)
    out = tmp_path / "eval" / "heldout-x-full"
    assert fs.main(["apply", str(held), "--scores", str(scores), "--out", str(out)]) == 0
    assert {r["run_index"] for r in read_rows(out)} == {0}
    info = json.loads((out / fs.PROVENANCE).read_text())
    assert (info["rows"], info["run_limit"], info["left_out"]) == (3, 1, 6)
    assert info["run_limit_rule"].startswith("before the lock") and info[fs.BEYOND_PLAN] == []
    assert [json.loads(x)["run_index"] for x in (out / "attempts.jsonl").read_text().splitlines()] == [0]
    assert yaml.safe_load((out / "config.resolved.yaml").read_text())["runs"] == 1
    assert not (out / "lock.json").exists()
    shown = capsys.readouterr().out
    assert "6 rows at or above run index 1 left out (before the lock" in shown
    assert "apply --later-runs reads them too, beyond analysis plan §2" in shown


def test_apply_with_later_runs_reads_them_before_the_lock_with_a_warning_and_a_stamp(tmp_path, runs, capsys):
    """Decided Dec 4 (review G1, rigid rule f): apply --later-runs keeps the run indices the export holds before the
    lock too, beyond analysis plan §2: it warns, fullscore.json records the step (beyond_plan), and every tool
    stamps the folder; its tables still wait for the lock (lock.needs_lock)."""
    held, scores = _all_runs_scored(tmp_path, runs)
    out = tmp_path / "eval" / "heldout-x-full"
    assert fs.main(["apply", str(held), "--scores", str(scores), "--out", str(out), "--later-runs"]) == 0
    assert {r["run_index"] for r in read_rows(out)} == {0, 1, 2}
    info = json.loads((out / fs.PROVENANCE).read_text())
    assert (info["rows"], info["run_limit"], info["left_out"]) == (9, None, 0)
    assert info["run_limit_rule"] == fs.LIMIT_LATER_RUNS
    note = ("the score rows of run index 1 and 2 of a held-out batch (6 rows) were read before its confirmatory data "
            "were locked (apply --later-runs): analysis plan §2 reads them only after the lock")
    assert info[fs.BEYOND_PLAN] == [note]
    assert [json.loads(x)["run_index"] for x in (out / "attempts.jsonl").read_text().splitlines()] == [0, 1, 2]
    shown = capsys.readouterr().out
    assert f"warning: {note}" in shown
    assert fulldata.check(out, demo_preview=True) == "\n".join([fulldata.BEYOND_PLAN_STAMP, f"- {note}"])
    from clinforma.eval import lock as data_lock
    assert data_lock.needs_lock(out, heldout=True)                 # the tables of the folder wait for the lock
    assert info["report"] == fs.REPORT_WAITS and not (out / "summary.json").exists()
    assert f"wrote scores.jsonl and {fs.PROVENANCE}; the report (summary.json, table.md) waits for the lock" in shown
    # a locked batch: R decides, and the flag adds nothing
    (held / "lock.json").write_text(json.dumps(LOCKED_R2))
    out2 = tmp_path / "eval" / "heldout-x-full2"
    assert fs.main(["apply", str(held), "--scores", str(scores), "--out", str(out2), "--later-runs"]) == 0
    info = json.loads((out2 / fs.PROVENANCE).read_text())
    assert (info["run_limit"], info["run_limit_rule"], info[fs.BEYOND_PLAN]) == (2, fs.LIMIT_LOCK, [])
    assert info["report"] == fs.REPORT_WRITTEN and (out2 / "summary.json").is_file()


def test_apply_to_a_locked_batch_takes_the_run_indices_below_r(tmp_path, runs, capsys):
    held, scores = _all_runs_scored(tmp_path, runs)
    (held / "lock.json").write_text(json.dumps(LOCKED_R2))
    out = tmp_path / "eval" / "heldout-x-full"
    assert fs.main(["apply", str(held), "--scores", str(scores), "--out", str(out)]) == 0
    assert {r["run_index"] for r in read_rows(out)} == {0, 1}
    info = json.loads((out / fs.PROVENANCE).read_text())
    assert (info["rows"], info["run_limit"], info["left_out"]) == (6, 2, 3)
    assert info["run_limit_rule"] == "R of the lock (lock.json)"
    assert [json.loads(x)["run_index"] for x in (out / "attempts.jsonl").read_text().splitlines()] == [0, 1]
    assert (out / "lock.json").read_text() == (held / "lock.json").read_text()
    assert json.loads((out / "summary.json").read_text())["systems"]["single"]["n_runs"] == 2
    assert "3 rows at or above run index 2 left out (R of the lock" in capsys.readouterr().out


# The demo build, as compare records it when the jobs are tested with MEDS_ROOT=$C/data/mimiciv_demo (README)
DEMO_BUILD = {"dataset_name": "MIMIC-IV", "dataset_version": "2.2:0.5.0", "etl_name": "MEDS_transforms",
              "etl_version": "0.7.4", "meds_version": "0.4.1", "n_shards": 3, "n_subjects": 100}


def test_apply_with_scores_of_another_build_writes_a_preview_and_says_so(tmp_path, scored, capsys):
    # ROADMAP W2c.1: a folder made from scores of the demo build (or any build but the accepted one) must not pass
    # as a result. Apply does not refuse it, so the jobs can still be tested on the demo build.
    batch, scores, doc = scored
    scores.write_text(json.dumps({**doc, "dataset": DEMO_BUILD}))
    out = tmp_path / "eval" / "dev-x-full"
    assert fs.main(["apply", str(batch), "--scores", str(scores), "--out", str(out)]) == 0
    shown = capsys.readouterr().out
    [line] = [x for x in shown.splitlines() if "accepted full build" in x]
    assert f"{out} is a preview, not a result" in line and fulldata.described(fulldata.FULL_BUILD) in line
    info = json.loads((out / fs.PROVENANCE).read_text())
    assert info["scores"]["full_data"] is False and info["scores"]["dataset"] == DEMO_BUILD
    stamp = fulldata.check(out)
    assert stamp.startswith(fulldata.PREVIEW_STAMP + "\n") and fulldata.described(DEMO_BUILD) in stamp
    assert (out / "table.md").read_text().startswith(stamp + "\n\n## ")
    assert json.loads((out / "summary.json").read_text())["preview"] == stamp


def test_a_heldout_batch_applied_from_another_build_is_refused_by_the_next_tool(tmp_path, scored, capsys):
    from tests.test_evaluate import load_evaluate

    batch, scores, doc = scored
    held = batch.parent / "heldout-x"
    batch.rename(held)
    scores.write_text(json.dumps({**doc, "dataset": DEMO_BUILD}))
    out = tmp_path / "eval" / "heldout-x-full"
    assert fs.main(["apply", str(held), "--scores", str(scores), "--out", str(out)]) == 0      # apply goes on
    assert "is a preview, not a result" in capsys.readouterr().out
    ev = load_evaluate()
    assert ev.main(["--table", str(out)]) == 3                  # the next tool: refused without --demo-preview
    refused = capsys.readouterr().out
    assert fulldata.described(DEMO_BUILD) in refused and fulldata.PREVIEW_OPTION in refused
    assert f"fullscore apply {fs._shown(held)}" in refused       # how to score it on the accepted build
    assert ev.main(["--table", str(out), fulldata.PREVIEW_OPTION]) == 0
    assert capsys.readouterr().out.startswith(fulldata.PREVIEW_STAMP + "\n" + fulldata.other_build(out))


def test_apply_on_a_heldout_batch_prints_counts_per_system_only(tmp_path, scored, capsys):
    batch, scores, _ = scored
    held = batch.parent / "heldout-x"
    batch.rename(held)
    assert fs.main(["apply", str(held), "--scores", str(scores), "--out", str(tmp_path / "heldout-x-full")]) == 0
    shown = capsys.readouterr().out
    assert PLAIN.name not in shown and "r-single" not in shown and "fixed" in shown
    assert "demo" in shown and "full" in shown
    # fullscore.json names no task either (review A-9): the status changes are counted, not listed
    prov = (tmp_path / "heldout-x-full" / fs.PROVENANCE).read_text()
    assert PLAIN.name not in prov and "r-single" not in prov
    info = json.loads(prov)
    assert info["status_changes"] == [] and info["status_changes_count"] == 2 and info["heldout"] is True


# ---------------------------------------------------------------------------
# On the demo: the demo stands in for the full data, so the full-data result must equal the demo-based one
# ---------------------------------------------------------------------------

@pytest.mark.demo_data
def test_compare_on_the_demo_writes_no_subject_id_and_no_timestamp(tmp_path):
    from clinforma.eval.mutation import mutants

    ref = REF
    flip = next(m.yaml for m in mutants(ref) if m.id.startswith("flip_inclusive:windows.target.end_inclusive"))
    texts = {"reference": ref, "flip": flip, "broken": "predicates: {}\n"}
    manifest = {"format": fs.FORMAT, "batch": "demo-check", "batch_path": "x", "git_commit": "abc",
                "exported_at": "2026-12-04T10:00:00", "heldout": False, "run_limit": None, "task_root": None,
                "tasks": {"t": {"folder": "x", "reference": fs.config_sha(ref)}},
                "runs": [{"label": k, "system": "single", "task_id": "t", "run_index": 0, "run_id": k, "audited": False,
                          "final": fs.config_sha(v), "pre_audit": None} for k, v in texts.items()]}
    export = fs.write_export(tmp_path / "export", manifest, {fs.config_sha(v): v for v in texts.values()})
    work = tmp_path / "work"
    fs.make_rows(meds_dataset_dir(), export, work, workers=2, log=quiet)
    out = tmp_path / "full_scores.json"
    doc = fs.compare(meds_dataset_dir(), export, work, out, log=quiet)
    c = doc["tasks"]["t"]["configs"]
    # 15 positives, 12 in train: an exact total would give the 3 outside train back, so it is a range
    assert c[fs.config_sha(ref)]["n_rows"] == 95 and c[fs.config_sha(ref)]["n_positive"] == "13-21"
    assert c[fs.config_sha(flip)]["runs"] is True and c[fs.config_sha("predicates: {}\n")]["runs"] is False
    assert_no_small_counts(doc)
    assert_no_split_given_back(doc)

    text = out.read_text()
    events = pl.read_parquet(demo_data_path(), columns=["subject_id", "time"])
    for sid in events["subject_id"].unique().to_list():
        assert not re.search(rf"(?<![0-9a-f]){sid}(?![0-9a-f])", text), sid
    times = {t for t in events["time"].drop_nulls().to_list()}
    assert not re.search(r"(?<!\d)2[1-2]\d\d-\d\d-\d\d", text)            # the demo's shifted years: 21xx-22xx
    for t in list(times)[:2000]:
        for shown in (t.isoformat(), str(t), t.strftime("%Y-%m-%d %H:%M"), str(int(t.timestamp()))):
            assert shown not in text


@pytest.mark.demo_data
def test_per_split_counts_on_the_demo_give_the_reference_s_rows_by_the_split_of_their_subject(tmp_path):
    from clinforma.tools.aces_runner import run_aces_df

    manifest = {"format": fs.FORMAT, "batch": None, "batch_path": None, "git_commit": "abc", "references_only": True,
                "exported_at": "2026-12-04T10:00:00", "heldout": False, "run_limit": None, "task_root": "x",
                "tasks": {"t": {"folder": "x", "reference": fs.config_sha(REF), "second_reference": None,
                                "alternatives": {}}}, "runs": []}
    export = fs.write_export(tmp_path / "export", manifest, {fs.config_sha(REF): REF})
    fs.make_rows(meds_dataset_dir(), export, tmp_path / "work", log=quiet)
    ref = fs.score_configs(meds_dataset_dir(), export, tmp_path / "work")["tasks"]["t"]["configs"][fs.config_sha(REF)]
    # apart from the labels step: the reference on all demo patients at once, each row in its subject's split
    rows = run_aces_df(REF, demo_data_path())
    split_of = {sid: split for split, _, fp in fs.sorted_shards(meds_dataset_dir())
                for sid in pl.read_parquet(fp, columns=["subject_id"])["subject_id"].unique().to_list()}
    expected = {}
    for split in ("train", "tuning", "held_out"):
        part = rows.filter(pl.col("subject_id").is_in([s for s, sp in split_of.items() if sp == split]))
        expected[split] = {"n_rows": part.height, "n_subjects": part["subject_id"].n_unique(),
                           "n_positive": int(part["label"].sum())}
    assert ref["splits"] == expected and (ref["n_rows"], ref["n_positive"]) == (95, 15)
    assert all(v["n_rows"] > 0 for v in expected.values())


@pytest.mark.demo_data
def test_references_only_on_the_demo_from_export_to_refs(tmp_path):
    root = dev_root(tmp_path, "tasks")          # the plain task's second reference gives the reference's rows
    hf = root / "hf_readmission_30d"            # this one does not: 85 rows on the demo against the reference's 81
    (hf / "reference_g.yaml").write_text((hf / "alternatives" / "outcome.censoring.yaml").read_text())
    export, work, scores = tmp_path / "export", tmp_path / "work", tmp_path / "full_scores.json"
    fs.export_references(root, export)
    fs.make_rows(meds_dataset_dir(), export, work, workers=2, log=quiet)
    fs.compare(meds_dataset_dir(), export, work, scores, log=quiet)
    report = fs.write_references(scores, tmp_path / "refs")
    assert report["counts"] == {
        "tasks": 15, "references_ran": 15, "references_not_run": 0, "references_pending": 0, "references_no_rows": 0,
        "references_one_label": 0, "second_references": 2, "second_references_not_run": 0,
        "second_references_pending": 0, "references_differ": 1, "references_differ_s1": 1, "alternatives": 28,
        "alternatives_not_run": 0, "alternatives_pending": 0,
        "alternatives_equal_reference": 5}      # on the demo: two of the heart-failure task's, one of the plain
                                                # task's, two of the MEDS-DEV tasks of Dec 5
    plain, hf_r = report["tasks"][PLAIN.name], report["tasks"]["hf_readmission_30d"]
    # 15 positives, 12 of them in train (3 in held_out): the total is the range above the exact train count
    assert (plain["reference"]["n_rows"], plain["reference"]["n_positive"]) == (95, "13-21")
    assert (plain["reference"]["n_positive_train"], plain["reference"]["share_positive"]) == (12, None)
    assert plain["second_reference"]["equal"] is True
    assert plain["alternatives"]["outcome.boundary"]["changes_no_row"] is True
    assert plain["alternatives"]["cohort.sampling"]["changes_no_row"] is False
    assert hf_r["second_reference"]["equal"] is False and hf_r["second_reference"]["n_only_second"] != 0
    hypo = report["tasks"]["meds_dev_hyponatremia"]["reference"]          # 5 positives: banded, the share a bound
    assert (hypo["n_rows"], hypo["n_positive"], hypo["share_positive"]) == (77, "1-9", None)
    md = (tmp_path / "refs" / "references.md").read_text()
    assert "<= 11.69%" in md and "13.68% to 22.11%" in md                # 9/77; 13/95 to 21/95
    assert_no_split_given_back(json.loads(scores.read_text()))


def _demo_batch(tmp_path: Path, monkeypatch, same_minute_free: bool) -> tuple[Path, Path]:
    """A dev batch on an every-admission task (reference: admission-triggered), rescored by the current scorer:
    four runs whose configs give the reference's rows, rows that differ only in S1's span, rows that differ, and
    no rows (a config that does not run). Returns the rescored batch and its task root."""
    import shutil

    from clinforma.eval import rescore
    from tests.eval.test_scorer import ADMISSION_TRIGGERED, DISCHARGE_TRIGGERED

    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    root = tmp_path / "tasks"
    if not root.exists():
        shutil.copytree(PLAIN, root / PLAIN.name)
        (root / PLAIN.name / "reference.yaml").write_text(ADMISSION_TRIGGERED)
        wrong = ADMISSION_TRIGGERED.replace("end: start + 30d", "end: start + 10d")
        assert wrong != ADMISSION_TRIGGERED
        for label, final, pre in (("single", ADMISSION_TRIGGERED, None), ("fixed", DISCHARGE_TRIGGERED, wrong),
                                  ("adaptive", wrong, ADMISSION_TRIGGERED), ("single-b", "predicates: {}\n", None)):
            save(f"r-{label}-0", final, pre=pre, system=label.split("-")[0])
        rows = [{"task_id": PLAIN.name, "system": label.split("-")[0], "label": label, "task_set": "dev",
                 "run_id": f"r-{label}-0", "run_index": 0, "status": "failed", "correct": False}
                for label in ("single", "fixed", "adaptive", "single-b")]
        write_batch(tmp_path / "eval" / "src", rows, systems=("single", "fixed", "adaptive", "single-b"))
    out = tmp_path / "eval" / ("rescored-s1" if same_minute_free else "rescored")
    rescore.rescore_batch(tmp_path / "eval" / "src", out, task_root=root, same_minute_free=same_minute_free,
                          figures=False)
    return out, root


@pytest.mark.demo_data
def test_with_the_demo_as_the_full_data_every_verdict_stays_the_same(tmp_path, monkeypatch):
    strict, _ = _demo_batch(tmp_path, monkeypatch, same_minute_free=False)
    s1, _ = _demo_batch(tmp_path, monkeypatch, same_minute_free=True)
    export = tmp_path / "export"
    m = fs.export(strict, export)
    assert m["task_root"] == str((tmp_path / "tasks").resolve())
    work = tmp_path / "work"
    fs.make_rows(meds_dataset_dir(), export, work, workers=2, log=quiet)
    scores = tmp_path / "full_scores.json"
    fs.compare(meds_dataset_dir(), export, work, scores, log=quiet)

    _, rows = fs.apply_scores(strict, scores, tmp_path / "eval" / "full", figures=False)
    _, rows_s1 = fs.apply_scores(s1, scores, tmp_path / "eval" / "full-s1", s1=True, figures=False)
    for folder in ("full", "full-s1"):              # scores of the demo build: the folders are previews, not results
        stamp = fulldata.check(tmp_path / "eval" / folder)
        assert stamp.startswith(fulldata.PREVIEW_STAMP + "\n") and "MIMIC-IV 2.2:0.5.0" in stamp
    for r in rows + rows_s1:
        assert r["full_equal" if r["full_variant"] == "strict" else "full_equal_s1"] == r["demo_equal"], r["label"]
        assert (r["status"], r["correct"], r["runs"]) == (r["demo_status"], r["demo_correct"], r["demo_runs"])
        assert (r["pre_audit_status"], r["pre_audit_correct"]) == (r["demo_pre_audit_status"],
                                                                   r["demo_pre_audit_correct"])
        assert (r["repaired"], r["regressed"]) == (r["demo_repaired"], r["demo_regressed"])
        x = "_s1" if r["full_variant"] == "s1" else ""
        if r["demo_jaccard"] is None:
            assert r["jaccard"] is None
        elif x:                     # S1: the scores file writes no index and no count
            assert r["jaccard"] is None and r["full_jaccard_keys_s1"] is None and r["full_n_only_config_s1"] is None
        elif r["jaccard"] is None:  # withheld: a count of the comparison or of the config is from 1 to 9
            assert r["full_comparison_withheld"] is True, r["label"]
            assert all(r[f"full_{c}"] is None for c in fs.DIFF_COUNTS), r["label"]
            assert r["full_jaccard_keys"] is None and r["full_label_agreement"] is None
        else:                       # the full data's index is rounded down to 3 decimals, the demo's to nearest at 4
            assert -0.00005 <= r["demo_jaccard"] - r["jaccard"] < 0.00105, (r["jaccard"], r["demo_jaccard"])
            assert (r["jaccard"] == 1.0) == (r["demo_jaccard"] == 1.0)
    fixed = next(r for r in rows if r["label"] == "fixed")
    fixed_s1 = next(r for r in rows_s1 if r["label"] == "fixed")
    assert (fixed["full_equal"], fixed_s1["full_equal_s1"]) == (False, True)          # finding CV1, both ways
    assert {r["status"] for r in rows} >= {"runs_but_wrong", "failed"}
    # the task's alternatives ran with the rest: every final config that ran gets the keys whose rows it gives
    alts = json.loads(scores.read_text())["tasks"][PLAIN.name]["alternatives"]
    assert set(alts) == set(ALTS) and all(a["runs"] for a in alts.values())
    for r in rows + rows_s1:
        for x in ("", "_s1"):
            assert (r["full_equal_alternatives" + x] is None) == (not r["full_runs"]), r["label"]
            assert set(r["full_equal_alternatives" + x] or []) <= set(ALTS)
