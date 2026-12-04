import json
import logging

import pytest

from clinforma.eval import report, rows
from clinforma.paths import REPO_ROOT


def row(system, task, run_index=0, **kw):
    return {"system": system, "task_id": task, "run_index": run_index, "status": "correct", **kw}


def write(folder, items):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in items))
    return folder


def test_cell_uses_the_label_before_the_system_and_run_index_zero_by_default():
    assert rows.cell({"system": "adaptive", "task_id": "t", "run_index": 2}) == ("adaptive", "t", 2)
    assert rows.cell({"system": "adaptive", "label": "adaptive-no-answers", "task_id": "t"}) == ("adaptive-no-answers", "t", 0)
    assert rows.cell({"system": "adaptive", "label": None, "task_id": "t"}) == ("adaptive", "t", 0)


def test_read_rows_keeps_every_row_and_takes_a_folder_or_a_file(tmp_path):
    items = [row("single", "a"), row("single", "a", tokens=5), row("fixed", "a")]
    batch = write(tmp_path / "b", items)
    assert rows.read_rows(batch) == rows.read_rows(batch / "scores.jsonl") == items
    assert rows.read_rows(tmp_path / "missing") == []


def test_load_rows_keeps_the_last_row_of_each_cell_and_warns_once_with_the_count(tmp_path, capsys):
    # --force appends a second row for a run that was already scored (findings M2, F11)
    items = [row("single", "a", tokens=1), row("fixed", "a"), row("single", "a", tokens=2), row("single", "b"),
             row("single", "a", run_index=1), row("single", "a", tokens=3)]
    batch = write(tmp_path / "b", items)
    got = rows.load_rows(batch)
    assert [(rows.cell(r), r.get("tokens")) for r in got] == [
        (("fixed", "a", 0), None), (("single", "b", 0), None), (("single", "a", 1), None), (("single", "a", 0), 3)]
    err = capsys.readouterr().err
    assert err.count("\n") == 1 and "2 duplicate" in err          # one line, the count only
    assert "single" not in err and '"a"' not in err                # never the cells: they name held-out tasks
    assert rows.duplicates(batch) == [("single", "a", 0)]


def test_load_rows_says_it_once_when_one_command_loads_a_batch_several_times(tmp_path, capsys):
    batch = write(tmp_path / "b", [row("single", "a", tokens=1), row("single", "a", tokens=2)])
    assert rows.load_rows(batch) == report.load_rows(batch) == rows.load_rows(batch / "scores.jsonl")
    assert capsys.readouterr().err.count("1 duplicate") == 1      # the rows, then the report built from them
    with (batch / "scores.jsonl").open("a") as f:                 # the batch runner redoes the run once more
        f.write(json.dumps(row("single", "a", tokens=3)) + "\n")
    assert rows.load_rows(batch) == [row("single", "a", tokens=3)]
    assert "2 duplicate" in capsys.readouterr().err               # another count is news
    other = write(tmp_path / "c", [row("single", "a"), row("single", "a")])
    assert len(rows.load_rows(other)) == 1
    assert capsys.readouterr().err.count("1 duplicate") == 1      # and so is another batch


def test_load_rows_is_silent_without_duplicates_and_empty_without_a_file(tmp_path, capsys):
    batch = write(tmp_path / "b", [row("single", "a"), row("single", "a", label="single-noq")])
    assert len(rows.load_rows(batch)) == 2 and rows.duplicates(batch) == []
    assert rows.load_rows(tmp_path / "nothing") == [] and rows.duplicates(tmp_path / "nothing") == []
    assert capsys.readouterr().err == ""


def test_a_malformed_line_fails_loudly_instead_of_shrinking_a_denominator(tmp_path):
    batch = write(tmp_path / "b", [row("single", "a")])
    with (batch / "scores.jsonl").open("a") as f:
        f.write('{"system": "fixed", "task_id"\n\n')
    with pytest.raises(ValueError, match="scores.jsonl: line 2"):
        rows.load_rows(batch)


CUT = '{"system": "single", "task_id": "b", "run_in'          # a runner was stopped while it wrote this row


def test_a_cut_last_line_is_ignored_with_one_warning_that_names_no_cell(tmp_path, capsys):
    # it has no attempt record (the runner writes the row first), so its cell is not settled and is run again
    batch = write(tmp_path / "b", [row("single", "a"), row("fixed", "a")])
    with (batch / "scores.jsonl").open("a") as f:
        f.write(CUT)
    assert rows.read_rows(batch) == rows.load_rows(batch) == [row("single", "a"), row("fixed", "a")]
    err = capsys.readouterr().err
    assert err.count("\n") == 1 and "line 3" in err and "cut short" in err       # once per file in a process
    assert '"b"' not in err and "run_in" not in err                              # never the line: it names a task
    assert rows.cut_last_line(batch) == 3 and rows.cut_last_line(tmp_path / "missing") is None


def test_only_an_unclosed_last_line_counts_as_cut(tmp_path):
    batch = write(tmp_path / "b", [row("single", "a")])
    with (batch / "scores.jsonl").open("a") as f:
        f.write(json.dumps(row("fixed", "a")))                  # complete, only its newline is missing: a row
    assert rows.read_rows(batch) == [row("single", "a"), row("fixed", "a")] and rows.cut_last_line(batch) is None
    with (batch / "scores.jsonl").open("a") as f:
        f.write("\n" + CUT + "\n")                              # closed by a newline: a malformed line, not a cut one
    with pytest.raises(ValueError, match="scores.jsonl: line 3"):
        rows.read_rows(batch)
    assert rows.cut_last_line(batch) is None


def test_set_aside_cut_line_moves_the_cut_line_to_a_file_of_its_own(tmp_path):
    batch = write(tmp_path / "b", [row("single", "a")])
    kept = (batch / "scores.jsonl").read_bytes()
    with (batch / "scores.jsonl").open("a") as f:
        f.write(CUT)
    assert rows.set_aside_cut_line(batch) == 2
    assert (batch / "scores.jsonl").read_bytes() == kept                 # what was there before the cut line
    assert (batch / "scores.jsonl.cut").read_text() == CUT + "\n"         # kept, not deleted
    assert rows.set_aside_cut_line(batch) is None and (batch / "scores.jsonl").read_bytes() == kept
    (batch / "scores.jsonl").write_text(CUT)                              # the first line itself was cut
    assert rows.set_aside_cut_line(batch / "scores.jsonl") == 1
    assert (batch / "scores.jsonl").read_text() == "" and (batch / "scores.jsonl.cut").read_text() == CUT + "\n" + CUT + "\n"
    assert rows.set_aside_cut_line(tmp_path / "missing") is None and not (tmp_path / "missing").exists()


def test_report_load_rows_delegates(tmp_path, capsys):
    batch = write(tmp_path / "b", [row("single", "a", tokens=1), row("single", "a", tokens=2)])
    assert report.load_rows(batch) == [row("single", "a", tokens=2)]
    assert "1 duplicate" in capsys.readouterr().err


def test_rows_written_before_the_new_score_fields_still_load():
    # the tracked development batches were scored before run_error, audited, calls_cached, ... existed
    old = rows.load_rows(REPO_ROOT / "results" / "eval" / "dev-m8f")
    assert len(old) == 24 and all("status" in r and "calls_cached" not in r for r in old)
    assert rows.duplicates(REPO_ROOT / "results" / "eval" / "dev-m8f") == []


@pytest.mark.parametrize("task_set, name, expected", [
    ("dev", "dev-m8f", False), ("heldout", "formal", True), (None, "formal", True),
    ("eval/tasks/heldout", "formal", True), ("/somewhere/else/tasks", "formal", False),
    ("dev", "heldout-3runs", True), ("dev", "dev-m8f-rescored", False)])
def test_is_heldout(tmp_path, task_set, name, expected):
    r = row("single", "a")
    if task_set is not None:
        r["task_set"] = task_set
    assert rows.is_heldout([r], tmp_path / name) is expected


def test_is_heldout_counts_one_heldout_row_and_handles_no_rows(tmp_path):
    assert rows.is_heldout([row("single", "a", task_set="dev"), row("single", "b", task_set="heldout")]) is True
    assert rows.is_heldout([]) is False and rows.is_heldout([], tmp_path / "heldout") is True


def test_library_messages_are_silenced_inside_the_block_only(caplog):
    # ACES logs warnings that quote the config it runs; for a held-out batch they must not reach the console
    log = logging.getLogger("aces.query")
    with rows.library_messages_silenced():
        log.warning("No valid rows found for the trigger event 'a_heldout_predicate'. Exiting.")
        log.error("an error that quotes a held-out task")
    with rows.library_messages_silenced(False):
        log.warning("shown: the batch is not held-out")
    log.warning("shown again after the block")
    assert [r.getMessage() for r in caplog.records] == ["shown: the batch is not held-out", "shown again after the block"]


def test_library_messages_come_back_after_a_failure_and_an_outer_setting_is_kept(caplog):
    log = logging.getLogger("aces.query")
    with pytest.raises(RuntimeError):
        with rows.library_messages_silenced():
            raise RuntimeError("scoring failed")
    log.warning("shown after a failure")
    logging.disable(logging.INFO)                     # someone else's setting: put back as it was
    try:
        with rows.library_messages_silenced():
            pass
        assert logging.root.manager.disable == logging.INFO
    finally:
        logging.disable(logging.NOTSET)
    assert [r.getMessage() for r in caplog.records] == ["shown after a failure"]


def test_rescore_info_is_what_a_rescoring_recorded_about_its_batch(tmp_path):
    assert rows.rescore_info(tmp_path) is None                    # a batch scored by its own runs
    info = {"task_root": "eval/tasks/dev", "variant": {"same_minute_free": True, "excluded_demo_subjects": [7]}}
    (tmp_path / rows.RESCORE_INFO).write_text(json.dumps(info))
    assert rows.RESCORE_INFO == "rescore.json" and rows.rescore_info(tmp_path) == info
    (tmp_path / rows.RESCORE_INFO).write_text("[]")
    assert rows.rescore_info(tmp_path) is None


# ---------------------------------------------------------------------------------------------- the preview stamp

STAMP = "DEMO PREVIEW, not a result: a test stamp."


def test_stamped_puts_the_stamp_first_and_leaves_a_full_data_output_alone():
    assert rows.stamped("| System |\n", STAMP) == f"{STAMP}\n\n| System |\n"
    assert rows.stamped("| System |\n", STAMP).startswith(STAMP)
    assert rows.stamped("| System |\n", None) == "| System |\n"


def test_a_file_for_howie_s_eyes_says_so_first():
    assert rows.FOR_HOWIE.startswith("FOR HOWIE'S EYES ONLY") and "\n" not in rows.FOR_HOWIE
    assert rows.for_howie("# Table\n").splitlines()[:3] == [rows.FOR_HOWIE, "", "# Table"]
    got = rows.for_howie_json(rows.stamped_json({"tasks": ["t"], rows.FOR_HOWIE_KEY: "old"}, STAMP))
    assert list(got) == [rows.FOR_HOWIE_KEY, "preview", "tasks"] and got[rows.FOR_HOWIE_KEY] == rows.FOR_HOWIE


def test_stamped_json_gives_the_preview_key_first():
    obj = {"labels": ["single"], "preview": "an old stamp"}
    got = rows.stamped_json(obj, STAMP)
    assert list(got) == ["preview", "labels"] and got["preview"] == STAMP
    assert rows.stamped_json({"labels": []}, None) == {"labels": []} and rows.PREVIEW_KEY == "preview"


def test_stamp_report_stamps_the_table_and_the_summary_that_write_report_wrote(tmp_path):
    batch = write(tmp_path / "dev-x", [row("single", "a", correct=True, runs=True, tokens=1, calls=1, seconds=1.0)])
    report.write_report(batch, figures=False)
    table, summary = (batch / "table.md").read_text(), json.loads((batch / "summary.json").read_text())
    rows.stamp_report(batch, None)                                # a full-data folder: nothing changes
    assert (batch / "table.md").read_text() == table
    rows.stamp_report(batch, STAMP)
    assert (batch / "table.md").read_text() == f"{STAMP}\n\n{table}"
    stamped = json.loads((batch / "summary.json").read_text())
    assert list(stamped)[0] == "preview" and stamped["preview"] == STAMP and stamped["systems"] == summary["systems"]
    rows.stamp_report(batch, STAMP)                               # twice: still one stamp
    assert (batch / "table.md").read_text().count(STAMP) == 1
    rows.stamp_report(tmp_path / "empty", STAMP)                  # no report: nothing to stamp, nothing written
    assert not (tmp_path / "empty").exists()
