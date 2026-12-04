import json
import logging
import shutil
from collections import Counter
from pathlib import Path

import pytest
import yaml

from clinforma.eval import fulldata, rescore
from clinforma.eval.check_task import load_task
from clinforma.eval.rows import FOR_HOWIE, FOR_HOWIE_KEY, cell, read_rows
from clinforma.eval.scorer import Score
from clinforma.paths import REPO_ROOT, runs_dir
from clinforma.spec import TaskSpec
from clinforma.state import RunState

DEV = REPO_ROOT / "eval" / "tasks" / "dev"
PLAIN = DEV / "readmission_30d_plain"
TARGET_EXCLUSIVE = "    start_inclusive: False\n    end_inclusive: False\n    label: admission"
TARGET_INCLUSIVE = "    start_inclusive: False\n    end_inclusive: True\n    label: admission"
SAME_MINUTE = 10002930          # the public demo subject of finding CV1

# The tracked development batches, scored before the newer Score fields existed: 113 rows.
DEV_BATCHES = ("dev", "dev-ablation", "dev-m8b", "dev-m8c", "dev-m8d", "dev-m8e", "dev-m8f", "dev-scope")


def old_row(run_id, label, **kw):
    """A row as the batch runner wrote it before the newer Score fields existed."""
    row = {"task_id": PLAIN.name, "system": label.split("-")[0], "run_id": run_id, "run_index": 0,
           "status": "runs_but_wrong", "correct": False, "runs": True, "demo_equal": True, "hidden_equal": False,
           "must_ask": ["cohort.sampling", "outcome.boundary"], "n_questions": 0, "recall": 0.0, "precision": None,
           "tokens": 0, "calls": 0, "seconds": 0.0, "stopped": None,
           "label": label, "task_set": "dev", "returncode": 0}
    row.update(kw)
    return row


def write_batch(folder, rows, systems=("single", "fixed", "adaptive")):
    folder.mkdir(parents=True)
    (folder / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (folder / "config.resolved.yaml").write_text(
        yaml.safe_dump({"name": folder.name, "task_set": "dev", "systems": list(systems)}, sort_keys=False))
    return folder


def save_run(run_id, task, config, system):
    RunState(run_id=run_id, system=system, request=task.request, task_id=task.task_id,
             spec=TaskSpec(request=task.request), final_config=config, status="done").save(runs_dir() / run_id)


def snapshot(folder):
    return {p.name: p.read_bytes() for p in folder.iterdir()}


def log_like_aces(monkeypatch):
    """Make loading a task log what ACES logs while it runs a config: a warning that quotes a predicate."""
    real = rescore.load_task

    def load(folder):
        logging.getLogger("aces.query").warning("No valid rows found for the trigger event 'a_quoted_predicate'.")
        return real(folder)

    monkeypatch.setattr(rescore, "load_task", load)


@pytest.fixture
def runs(tmp_path, monkeypatch):
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    return tmp_path / "runs"


@pytest.fixture
def batch(tmp_path, runs):
    """Two saved runs on the plain readmission task and one row whose run folder is gone."""
    task = load_task(PLAIN)
    assert TARGET_EXCLUSIVE in task.reference_yaml
    save_run("r-right", task, task.reference_yaml, "adaptive")
    save_run("r-wrong", task, task.reference_yaml.replace(TARGET_EXCLUSIVE, TARGET_INCLUSIVE), "single")
    return write_batch(tmp_path / "eval" / "dev-x", [
        old_row("r-right", "adaptive"),                                   # stale, as after a reference fix
        old_row("r-wrong", "single", user="no-answers", requeued=True),   # keys only the batch runner knows
        old_row("r-gone", "fixed")])


# ---------------------------------------------------------------------------
# Pieces
# ---------------------------------------------------------------------------

def test_changed_fields_compares_only_the_score_fields_the_old_row_had():
    old = {"status": "failed", "correct": False, "tokens": 5, "label": "a", "returncode": 1, "details": {"x": 1}}
    new = {"status": "correct", "correct": True, "tokens": 5, "label": "b", "returncode": 0, "audited": False}
    assert rescore.changed_fields(old, new) == ["status", "correct"]
    assert rescore.changed_fields(old, dict(old)) == []


def test_changes_are_counted_per_field_in_score_order_and_per_label():
    res = rescore.Rescored(changes=[
        rescore.Change(("b", "t1", 0), "correct", False, True),
        rescore.Change(("b", "t1", 0), "status", "failed", "correct"),
        rescore.Change(("a", "t2", 1), "status", "failed", "runs_but_wrong")])
    assert list(res.changed().items()) == [("status", 2), ("correct", 1)]
    assert res.changed_by_label() == {"a": {"status": 1}, "b": {"status": 1, "correct": 1}}
    assert rescore.Rescored().changed() == {} and rescore.Rescored().changed_by_label() == {}


def test_label_order_follows_the_batch_config():
    systems = ["single", {"label": "adaptive-no-answers", "system": "adaptive", "user": "no-answers"}, {"system": "fixed"}]
    assert rescore.label_order({"systems": systems}) == ["single", "adaptive-no-answers", "fixed"]
    assert rescore.label_order({}) is None and rescore.label_order(None) is None


def test_config_for_keeps_only_the_kept_labels_in_the_planned_systems():
    systems = ["single", {"label": "adaptive-no-answers", "system": "adaptive", "user": "no-answers"}, "fixed"]
    config = {"name": "x", "systems": list(systems), "runs": 3}
    assert rescore.config_for(config, None) is config
    assert rescore.config_for(config, ["fixed", "adaptive-no-answers"]) == {"name": "x", "systems": systems[1:], "runs": 3}
    assert config["systems"] == systems                                   # the source's config is left as it was


def test_task_dir_follows_the_task_set_unless_a_root_is_given(tmp_path):
    row = {"task_id": "t1", "task_set": "dev"}
    assert rescore.task_dir(row) == DEV / "t1"
    assert rescore.task_dir({"task_id": "t1", "task_set": str(tmp_path)}) == tmp_path / "t1"
    assert rescore.task_dir({"task_id": "t1", "task_set": "heldout"}, tmp_path / "copy") == tmp_path / "copy" / "t1"


def test_saved_state_is_missing_without_a_run_id_or_a_state_file(runs):
    (runs / "r1").mkdir(parents=True)
    assert rescore.saved_state("r1") is None and rescore.saved_state(None) is None and rescore.saved_state("") is None
    (runs / "r1" / "state.json").write_text("{}")
    assert rescore.saved_state("r1") == runs / "r1" / "state.json"


def test_missing_task_folders_lists_only_what_the_rows_to_rescore_need(tmp_path, runs):
    (runs / "r1").mkdir(parents=True)
    (runs / "r1" / "state.json").write_text("{}")
    rows = [old_row("r1", "single", task_set=str(tmp_path / "a")), old_row("r1", "adaptive", task_set=str(tmp_path / "a")),
            old_row("r-gone", "fixed", task_set=str(tmp_path / "b"))]            # no saved run: needs no task folder
    assert rescore.missing_task_folders(rows) == [tmp_path / "a" / PLAIN.name]
    assert rescore.missing_task_folders(rows, DEV) == []


@pytest.mark.parametrize("task_set, source, out, root, expected", [
    ("dev", "dev-x", "dev-x-r1", None, False),
    ("heldout", "formal", "formal-r1", None, True),             # held-out rows
    ("dev", "heldout", "x", None, True),                        # a held-out name on the source ...
    ("dev", "dev-x", "heldout-r1", None, True),                 # ... or on the new folder
    ("dev", "dev-x", "dev-x-r1", "eval/tasks/heldout", True),   # task folders under a heldout folder
    ("dev", "dev-x", "dev-x-r1", "tasks-copy", False)])
def test_counts_only(tmp_path, task_set, source, out, root, expected):
    rows = [{"system": "single", "task_id": "t", "task_set": task_set}]
    root = tmp_path / root if root else None
    assert rescore.counts_only(rows, tmp_path / source, tmp_path / out, root) is expected


@pytest.mark.demo_data
def test_rescore_row_gives_the_current_score_and_keeps_what_the_runner_added(runs):
    task = load_task(PLAIN)
    save_run("r1", task, task.reference_yaml, "single")
    old = old_row("r1", "single", user="no-answers", note="kept", details={"per patient": "dropped"},
                  demo_subjects_excluded=1)
    new = rescore.rescore_row(old, task, RunState.load(runs / "r1"))
    assert (new["status"], new["correct"], new["run_id"]) == ("correct", True, "r1") and "details" not in new
    assert "demo_subjects_excluded" not in new                    # a retired field: S1 leaves out spans now
    assert list(new)[:len(rescore.SCORE_FIELDS)] == list(rescore.SCORE_FIELDS)
    assert (new["label"], new["task_set"], new["returncode"], new["user"], new["note"]) == (
        "single", "dev", 0, "no-answers", "kept")


def test_rescore_refuses_to_write_into_the_source_or_a_folder_in_use(tmp_path, capsys):
    src = write_batch(tmp_path / "dev-x", [old_row("r1", "single")])
    before = snapshot(src)
    taken = tmp_path / "taken"
    taken.mkdir()
    (taken / "table.md").write_text("an earlier result")
    for out in (src, src / "again", taken):
        with pytest.raises(SystemExit):
            rescore.main([str(src), "--out", str(out)])
    with pytest.raises(SystemExit):
        rescore.main([str(tmp_path / "no-such-batch"), "--out", str(tmp_path / "new")])
    with pytest.raises(SystemExit):
        rescore.main([str(src), "--out", str(tmp_path / "new"), "--only-labels", "adaptive"])   # no such rows
    capsys.readouterr()
    with pytest.raises(SystemExit):
        rescore.main([str(src), "--out", str(tmp_path / "new"), "--only-labels", "single", "adaptve"])   # a typo
    assert "adaptve" in capsys.readouterr().err
    assert snapshot(src) == before and snapshot(taken) == {"table.md": b"an earlier result"}
    assert not (tmp_path / "new").exists() and not (src / "again").exists()


# ---------------------------------------------------------------------------
# A batch end to end
# ---------------------------------------------------------------------------

@pytest.mark.demo_data
def test_main_rescores_every_row_into_a_new_folder(batch, tmp_path, capsys, monkeypatch, caplog):
    log_like_aces(monkeypatch)
    before = snapshot(batch)
    out = tmp_path / "eval" / "dev-x-r1"
    out.mkdir()                                                           # an empty folder is accepted
    assert rescore.main([str(batch), "--out", str(out)]) == 0
    assert snapshot(batch) == before                                      # the source is never written to

    old, new = read_rows(batch), read_rows(out)
    assert [cell(r) for r in new] == [cell(r) for r in old]
    right, wrong, gone = new
    assert (right["status"], right["correct"], right["hidden_equal"]) == ("correct", True, True)
    assert (wrong["status"], wrong["correct"], wrong["hidden_equal"]) == ("runs_but_wrong", False, False)
    assert set(Score.model_fields) - {"details"} <= set(right) and "details" not in right
    assert right["audited"] is False and right["pre_audit_correct"] is True
    assert (right["demo_spans_excluded"], right["ref_rows_excluded"], right["demo_rows_excluded"]) == (0, 0, 0)
    # what the batch runner added stays
    assert (wrong["label"], wrong["task_set"], wrong["returncode"], wrong["user"], wrong["requeued"]) == (
        "single", "dev", 0, "no-answers", True)
    assert gone == old[2]                                                 # no saved run: copied as it was

    assert (out / "config.resolved.yaml").read_bytes() == (batch / "config.resolved.yaml").read_bytes()
    info = json.loads((out / "rescore.json").read_text())
    assert (info["rows"], info["rescored"], info["missing_run"], info["left_out"]) == (3, 2, 1, 0)
    assert info["changed"] == {"status": 1, "correct": 1, "hidden_equal": 1}
    assert info["changed_by_label"] == {"adaptive": {"status": 1, "correct": 1, "hidden_equal": 1}}
    assert info["variant"] == {"same_minute_free": False, "excluded_demo_spans": []}
    assert info["verdict_changes"] == [
        {"label": "adaptive", "task_id": PLAIN.name, "run_index": 0, "old": "runs_but_wrong", "new": "correct"}]
    assert "verdict_changes_count" not in info and not (out / "logs").exists()      # a development batch: the list
    assert info["only_labels"] is None and info["task_root"] is None and info["heldout"] is False

    summary = json.loads((out / "summary.json").read_text())
    assert summary["labels"] == ["single", "fixed", "adaptive"]            # the order of the batch config
    assert summary["systems"]["adaptive"]["correct"] == 1
    assert "### Per task" in (out / "table.md").read_text()
    # demo-based verdicts: the report is a preview (analysis plan §3), and says so first
    assert summary["preview"] == fulldata.PREVIEW_STAMP and list(summary)[0] == "preview"
    assert (out / "table.md").read_text().startswith(fulldata.PREVIEW_STAMP)
    printed = capsys.readouterr()
    assert printed.out.startswith(fulldata.PREVIEW_STAMP)
    assert "rescored 2 of 3 rows" in printed.out and "status 1, correct 1, hidden_equal 1" in printed.out
    assert "adaptive readmission_30d_plain r0: status runs_but_wrong -> correct" in printed.out
    assert "1 row" in printed.err and "copied unchanged" in printed.err
    assert "a_quoted_predicate" in caplog.text                            # a development batch hides nothing


@pytest.mark.demo_data
def test_only_labels_keeps_and_rescores_only_those_rows(batch, tmp_path):
    out = tmp_path / "eval" / "dev-x-adaptive"
    info, res = rescore.rescore_batch(batch, out, only_labels=["adaptive", "fixed"], figures=False)
    assert [cell(r)[0] for r in read_rows(out)] == ["adaptive", "fixed"]
    assert (info["rows"], info["rescored"], info["missing_run"], info["left_out"]) == (2, 1, 1, 1)
    assert info["only_labels"] == ["adaptive", "fixed"] and [c.field for c in res.changes] == ["status", "correct", "hidden_equal"]
    config = yaml.safe_load((out / "config.resolved.yaml").read_text())       # the new batch plans what it holds
    assert (config["name"], config["task_set"], config["systems"]) == ("dev-x", "dev", ["fixed", "adaptive"])
    assert json.loads((out / "summary.json").read_text())["labels"] == ["fixed", "adaptive"]


@pytest.mark.demo_data
def test_a_heldout_batch_prints_counts_only(batch, tmp_path, capsys, monkeypatch, caplog):
    """Held-out rows, with the task folders taken from --task-root: nothing printed names a task."""
    log_like_aces(monkeypatch)
    root = tmp_path / "tasks"
    shutil.copytree(PLAIN, root / PLAIN.name)
    must = yaml.safe_load((root / PLAIN.name / "must_ask.yaml").read_text())
    (root / PLAIN.name / "must_ask.yaml").write_text(yaml.safe_dump(must[:1]))      # so the two folders differ
    src = write_batch(tmp_path / "eval" / "formal", [dict(r, task_set="heldout") for r in read_rows(batch)])
    out = tmp_path / "eval" / "formal-r1"
    assert rescore.main([str(src), "--out", str(out), "--task-root", str(root)]) == 0
    printed = capsys.readouterr()
    assert PLAIN.name not in printed.out + printed.err and "runs_but_wrong -> correct" not in printed.out
    assert "a_quoted_predicate" not in caplog.text                        # nor does a library message quote a config
    assert "rescored 2 of 3 rows" in printed.out and "must_ask 2" in printed.out
    # held-out results are reported on the full data: no demo-based report, and the way to the full data
    assert "| adaptive |" not in printed.out and not (out / "table.md").exists() and not (out / "summary.json").exists()
    assert printed.out.startswith(fulldata.PREVIEW_STAMP) and "no report" in printed.out
    assert f"fullscore export {out}" in printed.out and f"fullscore apply {out}" in printed.out
    assert fulldata.HELDOUT_EXPORT in printed.out              # the export is never committed
    new = read_rows(out)
    assert new[0]["must_ask"] == [must[0]["key"]] and new[0]["task_set"] == "heldout"   # the folder under --task-root
    info = json.loads((out / "rescore.json").read_text())
    assert info["heldout"] is True and Path(info["task_root"]) == root.resolve() and info["changed"]["must_ask"] == 2
    assert info["report"] is False
    # the rows whose status changed name held-out tasks: rescore.json, which may be committed, gets their number; the
    # list goes to logs/ (git ignores results/eval/*/logs/), its first key saying whose eyes it is for
    assert "verdict_changes" not in info and info["verdict_changes_count"] == 1
    assert PLAIN.name not in (out / "rescore.json").read_text()
    listed = json.loads((out / "logs" / "verdict_changes.json").read_text())
    assert list(listed)[0] == FOR_HOWIE_KEY and listed[FOR_HOWIE_KEY] == FOR_HOWIE
    assert listed["verdict_changes"] == [
        {"label": "adaptive", "task_id": PLAIN.name, "run_index": 0, "old": "runs_but_wrong", "new": "correct"}]
    assert f"1 row changed status: listed in {out / 'logs' / 'verdict_changes.json'}, for Howie's eyes" in printed.out
    preview = tmp_path / "eval" / "formal-r2"                              # asked for: a stamped preview, no figure
    assert rescore.main([str(src), "--out", str(preview), "--task-root", str(root), "--demo-preview"]) == 0
    printed = capsys.readouterr()
    assert "| adaptive |" in printed.out and PLAIN.name not in printed.out + printed.err
    table = (preview / "table.md").read_text()
    assert table.startswith(fulldata.PREVIEW_STAMP) and "### Per task" not in table
    assert not list(preview.glob("fig_*")) and json.loads((preview / "rescore.json").read_text())["report"] is True


@pytest.mark.demo_data
def test_a_batch_named_after_the_heldout_set_is_treated_as_heldout(batch, tmp_path, capsys):
    held = batch.with_name("heldout-x")
    shutil.copytree(batch, held)
    assert rescore.main([str(held), "--out", str(tmp_path / "eval" / "heldout-x-r1")]) == 0
    printed = capsys.readouterr()
    assert PLAIN.name not in printed.out + printed.err and "status 1" in printed.out


def test_missing_task_folders_stop_the_rescoring_before_anything_is_written(tmp_path, runs, capsys):
    (runs / "r1").mkdir(parents=True)
    (runs / "r1" / "state.json").write_text("{}")
    nowhere = tmp_path / "no-tasks"
    for name, shown in (("dev-y", True), ("heldout-y", False)):
        src = write_batch(tmp_path / name, [old_row("r1", "single", task_set=str(nowhere))])
        with pytest.raises(SystemExit):
            rescore.main([str(src), "--out", str(tmp_path / f"{name}-r1")])
        err = capsys.readouterr().err
        assert "1 task folder" in err and (PLAIN.name in err) is shown
        assert not (tmp_path / f"{name}-r1").exists()


def test_an_unexpected_failure_on_a_heldout_batch_shows_no_details(tmp_path, runs, monkeypatch, capsys):
    (runs / "r1").mkdir(parents=True)
    (runs / "r1" / "state.json").write_text("{}")
    root = tmp_path / "tasks"
    (root / PLAIN.name).mkdir(parents=True)

    def boom(folder):
        raise ValueError(f"hidden_spec.yaml of {folder.name}: a secret detail")

    monkeypatch.setattr(rescore, "load_task", boom)
    src = write_batch(tmp_path / "heldout-z", [old_row("r1", "single")])
    assert rescore.main([str(src), "--out", str(tmp_path / "heldout-z-r1"), "--task-root", str(root)]) == 1
    printed = capsys.readouterr()
    assert "secret" not in printed.out + printed.err and PLAIN.name not in printed.out + printed.err
    assert "ValueError" in printed.err and not (tmp_path / "heldout-z-r1").exists()
    dev = write_batch(tmp_path / "dev-z", [old_row("r1", "single")])
    with pytest.raises(ValueError, match="a secret detail"):                 # a dev batch fails in full view
        rescore.main([str(dev), "--out", str(tmp_path / "dev-z-r1"), "--task-root", str(root)])


def test_first_missing_is_the_topmost_folder_that_writing_would_create(tmp_path):
    assert rescore._first_missing(tmp_path) is None
    assert rescore._first_missing(tmp_path / "a") == tmp_path / "a"
    assert rescore._first_missing(tmp_path / "a" / "b" / "c") == tmp_path / "a"
    (tmp_path / "a" / "b").mkdir(parents=True)
    assert rescore._first_missing(tmp_path / "a" / "b" / "c") == tmp_path / "a" / "b" / "c"


def test_discard_takes_back_what_was_written_and_nothing_else(tmp_path):
    (tmp_path / "kept.txt").write_text("someone else's")
    out = tmp_path / "new" / "dev-x-r1"
    (out / "figures").mkdir(parents=True)
    (out / "scores.jsonl").write_text("{}")
    rescore._discard(out, created=tmp_path / "new")               # made by the writing: gone with its parent
    assert sorted(p.name for p in tmp_path.iterdir()) == ["kept.txt"]
    (out / "figures").mkdir(parents=True)
    (out / "scores.jsonl").write_text("{}")
    rescore._discard(out, created=None)                           # it was there, empty: emptied, and kept
    assert out.is_dir() and not any(out.iterdir())
    rescore._discard(tmp_path / "never-made", created=tmp_path / "never-made")   # nothing to take back is fine


@pytest.mark.parametrize("name, error, raised", [
    ("dev-y", RuntimeError("the report failed"), RuntimeError),
    ("dev-y", KeyboardInterrupt(), KeyboardInterrupt),
    ("heldout-y", RuntimeError("the report failed on a held-out task"), rescore.Withheld)])
def test_a_report_that_fails_leaves_no_half_written_folder_and_the_same_command_works_again(
        tmp_path, runs, monkeypatch, name, error, raised):
    """The rows are written before the report is built; a failure there must not block the retry."""
    src = write_batch(tmp_path / name, [old_row("r-gone", "fixed")])         # no saved run: copied, nothing is scored
    before = snapshot(src)
    new = tmp_path / "eval" / f"{name}-r1"                                    # neither it nor its parent exists
    empty = tmp_path / f"{name}-empty"
    empty.mkdir()
    real = rescore.write_report

    def fail_after_writing(folder, **kwargs):
        (Path(folder) / "summary.json").write_text("{}")
        raise error

    monkeypatch.setattr(rescore, "write_report", fail_after_writing)
    for out in (new, empty):                                      # a held-out report only as a preview
        with pytest.raises(raised):
            rescore.rescore_batch(src, out, figures=False, demo_preview=True)
    assert not new.exists() and not new.parent.exists()           # what the call made is gone
    assert empty.is_dir() and not any(empty.iterdir())            # a folder that was there is empty again
    assert snapshot(src) == before
    monkeypatch.setattr(rescore, "write_report", real)
    for out in (new, empty):
        info, _ = rescore.rescore_batch(src, out, figures=False, demo_preview=True)
        assert (info["rows"], info["missing_run"]) == (1, 1)
        assert {"scores.jsonl", "rescore.json", "summary.json", "table.md"} <= {p.name for p in out.iterdir()}


# ---------------------------------------------------------------------------
# The batch runner's own logs: the only trace of a run that left no score row
# ---------------------------------------------------------------------------

def crash(label, run_index=0, **kw):
    """A line of the batch runner's crash log."""
    return {"label": label, "task_id": PLAIN.name, "run_index": run_index, "returncode": 1, "seconds": 3.5,
            "log": f"results/eval/dev-x/logs/{label}__{PLAIN.name}__r{run_index}.log", "at": "2026-12-06T10:00:00", **kw}


def attempt(label, run_index=0, cls="crash_system", n=1):
    """A line of a runner that records every attempt of a run."""
    return {"label": label, "task_id": PLAIN.name, "run_index": run_index, "attempt": n, "class": cls}


def old_analysis(label):
    """A record of the error analysis from when it still wrote under the crash log's name."""
    return {"run_id": "r1", "system": label, "task_id": PLAIN.name, "task_set": "dev", "run_index": 0,
            "status": "failed", "category": "failed", "causes": {}, "shared": []}


def lines(records):
    return "".join(json.dumps(r) + "\n" for r in records)


def test_runner_records_are_the_runner_s_lines_only(tmp_path):
    assert rescore.RUNNER_LOGS == ("attempts.jsonl", "errors.jsonl")
    assert "``errors.jsonl``, the crash log of batches run before\n  attempts.jsonl existed" in rescore.__doc__
    assert rescore.runner_records(tmp_path, "errors.jsonl") == []                 # no such log
    kept = [crash("single"), crash("fixed", 1)]
    (tmp_path / "errors.jsonl").write_text(
        lines([kept[0], old_analysis("adaptive")]) + '[1, 2]\n\n' + lines([kept[1]]) + '{"label": "fixed", "task_')
    # not the earlier error analysis, not a line that is no record, not the line a killed runner cut short
    assert rescore.runner_records(tmp_path, "errors.jsonl") == kept
    assert rescore.runner_records(tmp_path, "errors.jsonl", only_labels=["fixed", "adaptive"]) == kept[1:]
    assert rescore.runner_records(tmp_path, "errors.jsonl", only_labels=[]) == []


def test_without_row_counts_the_cells_the_runner_names_that_have_no_score_row():
    rows = [old_row("r1", "single"), old_row("r2", "adaptive-no-answers")]
    records = [crash("single"),                                   # redone since: it has a row
               crash("fixed"), attempt("fixed"),                  # one cell, named twice
               attempt("adaptive-no-answers", 1, "infra"), attempt("adaptive-no-answers", 1, "infra", n=2),
               {"note": "not a run"}, {"label": "fixed"}]
    assert rescore.without_row(records, rows) == 2
    assert rescore.without_row([], rows) == 0 and rescore.without_row(records[:1], rows) == 0


def test_the_runner_s_logs_come_along_and_the_runs_without_a_row_are_counted(tmp_path, runs, capsys):
    rows = [old_row("r-gone-1", "single"), old_row("r-gone-2", "adaptive")]       # no saved runs: nothing is scored
    crashes = [crash("single"), crash("fixed")]                   # single was redone and scored; fixed never was
    attempts = [attempt("fixed"), attempt("adaptive", 1, "infra"), attempt("adaptive", 1, "infra", n=2)]
    for name, shown in (("dev-x", True), ("heldout-x", False)):
        src = write_batch(tmp_path / name, rows)
        (src / "errors.jsonl").write_text(lines(crashes))
        (src / "attempts.jsonl").write_text(lines(attempts))
        if not shown:                                 # run index 1 of a held-out batch is read after the lock only
            (src / "lock.json").write_text(json.dumps({"locked_at": "2026-12-10T00:00:00-05:00", "R": 3}))
        before = snapshot(src)
        out = tmp_path / f"{name}-r1"
        assert rescore.main([str(src), "--out", str(out)]) == 0
        assert snapshot(src) == before
        assert [json.loads(x) for x in (out / "errors.jsonl").read_text().splitlines()] == crashes
        assert [json.loads(x) for x in (out / "attempts.jsonl").read_text().splitlines()] == attempts
        assert json.loads((out / "rescore.json").read_text())["runs_without_row"] == 2   # fixed r0, adaptive r1
        printed = capsys.readouterr()
        assert "2 runs" in printed.out and "no score row" in printed.out
        assert (PLAIN.name in printed.out) is shown and PLAIN.name not in printed.err


def test_only_labels_keeps_the_runner_s_lines_of_those_labels(tmp_path, runs):
    src = write_batch(tmp_path / "dev-x", [old_row("r-gone-1", "single"), old_row("r-gone-2", "adaptive")])
    (src / "errors.jsonl").write_text(lines([crash("single", 1), crash("fixed"), crash("adaptive", 1)]))
    out = tmp_path / "dev-x-single"
    info, _ = rescore.rescore_batch(src, out, only_labels=["single"], figures=False)
    assert [json.loads(x) for x in (out / "errors.jsonl").read_text().splitlines()] == [crash("single", 1)]
    assert info["runs_without_row"] == 1 and not (out / "attempts.jsonl").exists()


LOCK_NOTE = {"kind": "lock", "at": "2026-12-10T00:00:00-05:00", "condition": "settled", "R": 1}


def test_a_note_in_the_attempt_log_comes_along_and_names_no_run(tmp_path, runs):
    src = write_batch(tmp_path / "dev-x", [old_row("r-gone-1", "single")])
    (src / "attempts.jsonl").write_text(lines([attempt("fixed"), LOCK_NOTE]))
    assert rescore.runner_records(src, "attempts.jsonl", only_labels=["single"]) == [LOCK_NOTE]   # the whole batch's
    assert rescore.without_row([dict(LOCK_NOTE, label="fixed", task_id="t", run_index=0)], []) == 0
    out = tmp_path / "dev-x-single"
    info, _ = rescore.rescore_batch(src, out, only_labels=["single"], figures=False)
    assert [json.loads(x) for x in (out / "attempts.jsonl").read_text().splitlines()] == [LOCK_NOTE]
    assert info["runs_without_row"] == 0


def heldout_with_later_runs(tmp_path, name="heldout-x"):
    """A held-out batch of run indices 0 and 1 (no saved runs: the rows are copied), whose runner's log holds an
    attempt of each run index and the note of a lock, and whose config planned three runs."""
    src = write_batch(tmp_path / name, [old_row("r-gone-1", "single"), old_row("r-gone-2", "fixed", run_index=1)])
    config = yaml.safe_load((src / "config.resolved.yaml").read_text())
    config.update(runs=1, sessions=[{"runs": 1}, {"runs": 3}])
    (src / "config.resolved.yaml").write_text(yaml.safe_dump(config, sort_keys=False))
    (src / "attempts.jsonl").write_text(lines([attempt("single", 0, "complete"), attempt("adaptive", 1), LOCK_NOTE]))
    return src


def test_before_the_lock_a_heldout_batch_with_later_runs_is_rescored_at_run_index_0_alone(tmp_path, runs, capsys):
    """Until the lock the score rows of run index 1 and 2 are not read (plan §2): a rescoring of a held-out batch
    that holds them is refused unless --runs 1 keeps run index 0 alone; nothing of the later runs comes along."""
    src = heldout_with_later_runs(tmp_path)
    before = snapshot(src)
    for argv in ((), ("--demo-preview",), ("--runs", "2")):
        out = tmp_path / "heldout-x-r"
        with pytest.raises(SystemExit) as stop:
            rescore.main([str(src), "--out", str(out), *argv])
        err = capsys.readouterr().err
        assert stop.value.code == 2 and "--runs 1" in err and f"python -m clinforma.eval.lock {src}" in err
        assert not out.exists() and PLAIN.name not in err
    out = tmp_path / "heldout-x-r0"
    assert rescore.main([str(src), "--out", str(out), "--runs", "1", "--demo-preview"]) == 0
    printed = capsys.readouterr().out
    assert "run indices below 1 only (--runs 1): the rows at run index 1 or above are left out" in printed
    assert PLAIN.name not in printed and "before the lock" not in printed
    assert [cell(r)[2] for r in read_rows(out)] == [0]
    assert [json.loads(x) for x in (out / "attempts.jsonl").read_text().splitlines()] == [
        attempt("single", 0, "complete"), LOCK_NOTE]                    # the attempt of run index 1 stays behind
    config = yaml.safe_load((out / "config.resolved.yaml").read_text())
    assert config["runs"] == 1 and config["sessions"] == [{"runs": 1}, {"runs": 1}]     # the grid it holds
    info = json.loads((out / "rescore.json").read_text())
    assert (info["runs"], info["runs_from"], info["left_out_runs"], info["source_rows"]) == (1, "--runs", None, 1)
    assert info["runs_without_row"] == 0 and info["report"] is True and info["report_waits_for_lock"] is False
    assert (out / "table.md").read_text().startswith(fulldata.PREVIEW_STAMP) and snapshot(src) == before
    (src / "lock.json").write_text("{}")                     # a lock.json that gives no R is no lock
    with pytest.raises(SystemExit):
        rescore.main([str(src), "--out", str(tmp_path / "heldout-x-r9")])
    assert "--runs 1" in capsys.readouterr().err


def test_after_the_lock_a_rescoring_keeps_the_run_indices_below_r(tmp_path, runs, capsys):
    """Cells with a run index of R or more are not used (plan §2): the rescoring keeps the run indices below R of the
    lock unless --runs asks for fewer, and refuses more. The lock's file comes along."""
    src = heldout_with_later_runs(tmp_path)
    (src / "lock.json").write_text(json.dumps({"locked_at": "2026-12-13T00:00:00-05:00", "condition": "deadline",
                                               "R": 1}))
    out = tmp_path / "heldout-x-r"
    assert rescore.main([str(src), "--out", str(out), "--demo-preview"]) == 0
    printed = capsys.readouterr().out
    assert "run indices below 1 only (R of the lock): the rows at run index 1 or above are left out" in printed
    info = json.loads((out / "rescore.json").read_text())
    assert (info["runs"], info["runs_from"]) == (1, "lock.json") and [cell(r)[2] for r in read_rows(out)] == [0]
    assert (out / "lock.json").read_bytes() == (src / "lock.json").read_bytes()
    with pytest.raises(SystemExit):
        rescore.main([str(src), "--out", str(tmp_path / "heldout-x-r2"), "--runs", "2"])
    assert "--runs 2 goes beyond R = 1 of the lock" in capsys.readouterr().err
    (src / "lock.json").write_text(json.dumps({"locked_at": "2026-12-10T00:00:00-05:00", "condition": "settled", "R": 3}))
    out = tmp_path / "heldout-x-r3"
    assert rescore.main([str(src), "--out", str(out), "--demo-preview"]) == 0
    assert "before the lock" not in capsys.readouterr().out
    assert [cell(r)[2] for r in read_rows(out)] == [0, 1] and not list(out.glob("fig_*"))
    info = json.loads((out / "rescore.json").read_text())
    assert (info["runs"], info["runs_from"], info["report"], info["report_waits_for_lock"]) == (3, "lock.json", True, False)
    assert yaml.safe_load((out / "config.resolved.yaml").read_text())["sessions"] == [{"runs": 1}, {"runs": 3}]
    run0 = write_batch(tmp_path / "heldout-y", [old_row("r-gone-1", "single")])     # run index 0 alone: no lock needed
    assert rescore.main([str(run0), "--out", str(tmp_path / "heldout-y-r1"), "--demo-preview"]) == 0
    assert (tmp_path / "heldout-y-r1" / "table.md").exists()


EARLY = {"started": "2026-12-06T10:00:00-05:00", "seconds": 5.0}
LATE = {"started": "2026-12-12T23:50:00-05:00", "seconds": 1200.0}      # started before Dec 12, 23:59, ended after


def test_the_attempts_that_ended_after_the_lock_stay_behind_with_their_rows(tmp_path, runs, capsys):
    """A lock made after Dec 12, 23:59 is recorded then, and an attempt that ended later is outside the confirmatory
    data (lock.after_lock): the rescoring leaves its row and its record behind, and counts the rows. So is a row that
    --score-unscored added after the lock (stamped after_lock): its run ended before the lock, so the attempt's
    record goes into the copy, as the lock saw it (ended unscored), and the row stays behind."""
    src = write_batch(tmp_path / "heldout-y", [old_row("r-gone-1", "single", attempt=1),
                                              old_row("r-gone-2", "fixed", attempt=2),
                                              old_row("r-gone-3", "adaptive", attempt=1, after_lock=True,
                                                      scored_later="2026-12-14T10:00:00")])
    records = [dict(attempt("single", 0, "complete"), **EARLY), dict(attempt("fixed", 0, "infra"), **EARLY),
               dict(attempt("fixed", 0, "complete", n=2), **LATE), dict(attempt("adaptive", 0, "unscored"), **EARLY)]
    (src / "attempts.jsonl").write_text(lines(records + [LOCK_NOTE]))
    (src / "lock.json").write_text(json.dumps({"locked_at": "2026-12-12T23:59:00-05:00", "condition": "deadline",
                                               "R": 1}))
    out = tmp_path / "heldout-y-r"
    assert rescore.main([str(src), "--out", str(out), "--demo-preview"]) == 0
    printed = capsys.readouterr().out
    assert "2 rows from after the lock left out" in printed and "scored after it (stamped after_lock)" in printed
    assert [r["run_id"] for r in read_rows(out)] == ["r-gone-1"]
    assert [json.loads(x) for x in (out / "attempts.jsonl").read_text().splitlines()] == (
        records[:2] + records[3:] + [LOCK_NOTE])
    info = json.loads((out / "rescore.json").read_text())
    assert (info["left_out_after_lock"], info["source_rows"], info["rows"]) == (2, 1, 1)
    plain = write_batch(tmp_path / "dev-y", [old_row("r-gone-1", "single", attempt=1)])      # no lock: nothing left
    info, _ = rescore.rescore_batch(plain, tmp_path / "dev-y-r", figures=False)
    assert info["left_out_after_lock"] == 0


def test_runs_keeps_the_run_indices_below_it_in_a_development_batch(tmp_path, runs, capsys):
    src = write_batch(tmp_path / "dev-x", [old_row("r-gone-1", "single"), old_row("r-gone-2", "fixed", run_index=1),
                                            old_row("r-gone-3", "fixed", run_index=2)])
    (src / "errors.jsonl").write_text(lines([crash("single", 2)]))
    out = tmp_path / "dev-x-r2"
    assert rescore.main([str(src), "--out", str(out), "--runs", "2"]) == 0
    printed = capsys.readouterr().out
    assert "run indices below 2 only (--runs 2): 1 row at run index 2 or above left out" in printed
    info = json.loads((out / "rescore.json").read_text())
    assert (info["runs"], info["left_out_runs"], info["source_rows"], info["runs_without_row"]) == (2, 1, 2, 0)
    assert [cell(r)[2] for r in read_rows(out)] == [0, 1] and not (out / "errors.jsonl").exists()
    with pytest.raises(SystemExit):
        rescore.main([str(src), "--out", str(tmp_path / "dev-x-r0"), "--runs", "0"])
    assert "--runs 0" in capsys.readouterr().err
    full = tmp_path / "dev-x-all"                                     # without --runs and without a lock: every row
    info, _ = rescore.rescore_batch(src, full, figures=False)
    assert info["runs"] is None and info["left_out_runs"] == 0 and len(read_rows(full)) == 3


def test_an_earlier_error_analysis_under_the_crash_log_s_name_is_not_taken_for_crashes(tmp_path, runs, capsys):
    # dev-ablation and dev-m8f still hold that analysis as errors.jsonl (finding M1)
    src = write_batch(tmp_path / "dev-x", [old_row("r-gone-1", "single")])
    (src / "errors.jsonl").write_text(lines([old_analysis("single"), old_analysis("fixed")]))
    out = tmp_path / "dev-x-r1"
    assert rescore.main([str(src), "--out", str(out)]) == 0
    assert not (out / "errors.jsonl").exists() and "no score row" not in capsys.readouterr().out
    assert json.loads((out / "rescore.json").read_text())["runs_without_row"] == 0


# ---------------------------------------------------------------------------
# The same-minute-free variant (finding CV1)
# ---------------------------------------------------------------------------

# One task in two structures: every admission, predicted at its discharge, positive on a readmission within 30 days.
EVERY_ADMISSION = """
predicates:
  admission: {{code: {{regex: "^HOSPITAL_ADMISSION//.*"}}}}
  discharge: {{code: {{regex: "^HOSPITAL_DISCHARGE//.*"}}}}
trigger: {trigger}
windows:
  index_stay:
    start: {start}
    end: {end}
    start_inclusive: True
    end_inclusive: True
    index_timestamp: end
  target:
    start: index_stay.end
    end: start + 30d
    start_inclusive: False
    end_inclusive: True
    label: admission
"""
ADMISSION_TRIGGERED = EVERY_ADMISSION.format(trigger="admission", start="trigger", end="start -> discharge")
DISCHARGE_TRIGGERED = EVERY_ADMISSION.format(trigger="discharge", start="end <- admission", end="trigger")
ONE_STAY = {"patients": [{
    "subject_id": 9000901, "probes": ["outcome.window"], "note": "one stay, no readmission",
    "events": [{"time": "2150-01-10 08:00", "code": "HOSPITAL_ADMISSION//EW EMER.//EMERGENCY ROOM"},
               {"time": "2150-01-15 10:00", "code": "HOSPITAL_DISCHARGE//HOME"},
               {"time": "2150-06-01 09:00", "code": "LAB//RESULT//50912//mg/dL", "value": 1.0}],
    "expected": [{"prediction_time": "2150-01-15 10:00", "label": False}]}]}


@pytest.mark.demo_data
def test_same_minute_free_flips_a_run_that_was_wrong_only_by_its_structure(tmp_path, runs, capsys):
    root = tmp_path / "tasks"
    shutil.copytree(PLAIN, root / PLAIN.name)
    (root / PLAIN.name / "reference.yaml").write_text(ADMISSION_TRIGGERED)      # the template structure
    (root / PLAIN.name / "timelines.yaml").write_text(yaml.safe_dump(ONE_STAY, sort_keys=False))
    save_run("r-discharge", load_task(root / PLAIN.name), DISCHARGE_TRIGGERED, "fixed")
    src = write_batch(tmp_path / "eval" / "dev-cv1", [
        old_row("r-discharge", "fixed", demo_equal=False, hidden_equal=True, task_set=str(root))])

    strict = tmp_path / "eval" / "dev-cv1-strict"
    info, _ = rescore.rescore_batch(src, strict, figures=False)
    [row] = read_rows(strict)
    assert (row["status"], row["demo_equal"], row["hidden_equal"]) == ("runs_but_wrong", False, True)
    assert info["changed"] == {} and info["variant"] == {"same_minute_free": False, "excluded_demo_spans": []}
    assert info["verdict_changes"] == []

    free = tmp_path / "eval" / "dev-cv1-smf"
    assert rescore.main([str(src), "--out", str(free), "--same-minute-free"]) == 0
    printed = capsys.readouterr().out
    assert "the rows in 1 span of 1 demo subject left out of the demo comparison; 1 row changed status" in printed
    [flipped] = read_rows(free)
    assert (flipped["status"], flipped["demo_equal"], flipped["jaccard"]) == ("correct", True, 1.0)
    assert flipped["demo_spans_excluded"] == 1 and flipped["ref_rows"] == flipped["demo_rows"] < row["ref_rows"]
    assert flipped["ref_rows_excluded"] == row["ref_rows"] - flipped["ref_rows"] > 0
    assert flipped["demo_rows_excluded"] == row["demo_rows"] - flipped["demo_rows"] > 0
    info = json.loads((free / "rescore.json").read_text())
    assert info["variant"] == {"same_minute_free": True, "excluded_demo_spans": [
        {"subject_id": SAME_MINUTE, "start": "2197-04-07 06:56:00", "end": "2197-04-15 12:01:00", "kind": "hospital"}]}
    assert info["verdict_changes"] == [
        {"label": "fixed", "task_id": PLAIN.name, "run_index": 0, "old": "runs_but_wrong", "new": "correct"}]
    assert info["changed"] == {"status": 1, "correct": 1, "demo_equal": 1}
    assert info["changed_by_label"] == {"fixed": {"status": 1, "correct": 1, "demo_equal": 1}}


# ---------------------------------------------------------------------------
# Regression: the development batches
# ---------------------------------------------------------------------------

@pytest.mark.demo_data
def test_rescoring_the_development_batches_reproduces_their_rows():
    """Every Score field of all 113 development rows comes back as it was scored, with three intended exceptions:
    the pre-audit fields of runs that were never audited (finding M3), an audit agreement that was 0.0
    because the reference could not run on the audit patients (finding M7), and the recall of the run whose
    user withheld every answer (plan §3: received is read from the logged answers)."""
    if not runs_dir().is_dir():
        pytest.skip("no saved runs (results/runs)")
    differing, unexpected, total = Counter(), [], Counter()
    for name in DEV_BATCHES:
        old = read_rows(REPO_ROOT / "results" / "eval" / name)
        res = rescore.rescore_rows(old)
        if res.missing_run:
            pytest.skip(f"{name}: {res.missing_run} of its saved runs are not in results/runs")
        new = {cell(r): r for r in res.rows}
        for c in res.changes:
            differing[(name, c.field)] += 1
            never_audited = c.field in ("pre_audit_correct", "repaired", "regressed") and new[c.cell]["audited"] is False
            could_not_run = c.field == "audit_agree" and c.old == 0.0 and c.new is None
            withheld = c.field == "recall" and new[c.cell].get("user") == "no-answers" and c.new == 0.0
            if not (never_audited or could_not_run or withheld):
                unexpected.append((name, c))
        total["rows"] += len(old)
        for k in ("calls", "calls_cached", "calls_cached_within_run", "tokens_replayed_within_run"):
            total[k] += sum(r[k] for r in res.rows)
            total[(name, k)] = sum(r[k] for r in res.rows)
        assert all(r["tokens_spent"] == r["tokens"] - r["tokens_replayed_within_run"] for r in res.rows)
        assert all(sum(r["tokens_spent_by_role"].values()) == r["tokens_spent"] for r in res.rows)
    assert total["rows"] == 113 and unexpected == []
    assert dict(differing) == {("dev-ablation", "pre_audit_correct"): 1, ("dev-ablation", "repaired"): 1,
                               ("dev-ablation", "regressed"): 1, ("dev-ablation", "recall"): 1}
    # finding M8's figures, from the same traces
    assert (total["calls_cached_within_run"], total["tokens_replayed_within_run"]) == (20, 214_314)
    assert (total[("dev-m8f", "calls")], total[("dev-m8f", "calls_cached")]) == (230, 67)
