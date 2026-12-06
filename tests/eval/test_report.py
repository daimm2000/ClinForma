import importlib.util
import json
import sys
from pathlib import Path

import pytest

from clinforma.eval import fulldata
from clinforma.eval.report import crashed_runs, markdown, per_task_markdown, replays_another_run, summarize, write_report
from clinforma.paths import REPO_ROOT


def row(system, task, status, **kw):
    r = {"system": system, "task_id": task, "task_set": "dev", "run_index": 0, "status": status,
         "correct": status == "correct",
         "runs": status != "failed", "must_ask": ["outcome.boundary"], "recall": 1.0, "precision": 0.5,
         "n_questions": 2, "n_rejected": 0, "audit_agree": 0.9, "pre_audit_correct": False, "repaired": False,
         "regressed": False, "repair_rounds": 1, "tokens": 100_000, "calls": 10, "seconds": 60.0, "usd_list": 0.4,
         "usd_billed": 0.0, "stopped": "audit_pass"}
    r.update(kw)
    return r


ROWS = [row("single", "a", "correct", pre_audit_correct=True), row("single", "b", "runs_but_wrong"),
        row("single", "c", "failed", tokens=50_000),
        row("adaptive", "a", "correct", repaired=True), row("adaptive", "b", "correct", repaired=True),
        row("adaptive", "c", "runs_but_wrong")]


def test_summary_counts_and_paired_test():
    s = summarize(ROWS, order=["single", "adaptive"])
    assert s["labels"] == ["single", "adaptive"]
    single, adaptive = s["systems"]["single"], s["systems"]["adaptive"]
    assert (single["correct"], single["n_runs"], adaptive["correct"]) == (1, 3, 2)
    assert single["failed"] == pytest.approx(1 / 3) and adaptive["runs_but_wrong"] == pytest.approx(1 / 3)
    assert adaptive["repaired"] == 2 and adaptive["pre_audit_wrong"] == 3 and single["pre_audit_right"] == 1
    assert single["tokens_median"] == 100_000
    (p,) = s["paired"]
    assert (p["only_a"], p["only_b"], p["tasks"]) == (0, 1, 3) and p["p"] == 1.0
    md = markdown(s, "dev")
    assert "| single | 3 | 1/3 = 33%" in md and "| adaptive | 3 | 2/3 = 67%" in md


def table_lines(md: str) -> list[str]:
    """The lines of the table: header, separator, one line per system."""
    return [line for line in md.splitlines() if line.startswith("|")]


def test_recall_column_is_named_by_plan_with_the_unmatched_questions_beside_it():
    md = markdown(summarize(ROWS, order=["single", "adaptive"]))
    header = table_lines(md)[0]
    assert header.startswith("| System |")
    assert "Must-ask answers received (key-matched)" in header and "Clar. recall" not in header
    assert "| Questions under an unmatched key |" in header
    assert all(line.count("|") == header.count("|") for line in table_lines(md)[:4])
    assert "| 100% | – | 50% |" in md                                   # rows scored before n_unmatched existed
    rows = [dict(r, n_unmatched=1) for r in ROWS[:3]] + ROWS[3:]
    s = summarize(rows, order=["single", "adaptive"])
    assert (s["systems"]["single"]["unmatched"], s["systems"]["single"]["questions_total"]) == (3, 6)
    assert s["systems"]["adaptive"]["unmatched"] is None
    assert "| 100% | 3 of 6 | 50% |" in markdown(s)


def test_write_report_files(tmp_path):
    (tmp_path / "scores.jsonl").write_text("\n".join(json.dumps(r) for r in ROWS) + "\n")
    write_report(tmp_path, order=["single", "adaptive"], per_task=True)
    md = (tmp_path / "table.md").read_text()
    assert "### Per task" in md and "| b | wrong" in md
    assert json.loads((tmp_path / "summary.json").read_text())["systems"]["adaptive"]["correct"] == 2
    for f in ("fig_correctness.png", "fig_outcomes.png", "fig_questions_cost.png"):
        assert (tmp_path / f).stat().st_size > 10_000


# ---------------------------------------------------------------------------------------------- plan §9

def batch(folder: Path, rows: list[dict], attempts=(), full: bool = False) -> Path:
    """A batch folder: score rows, the runner's attempt records (a string is written as it is), and with ``full``
    the file and the field that ``fullscore apply`` writes."""
    folder.mkdir(parents=True, exist_ok=True)
    rows = [dict(r, full_equal=r["correct"]) for r in rows] if full else rows
    (folder / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    if attempts:
        (folder / "attempts.jsonl").write_text(
            "".join((a if isinstance(a, str) else json.dumps(a)) + "\n" for a in attempts))
    if full:
        (folder / fulldata.PROVENANCE).write_text(json.dumps({"scores": {"dataset": fulldata.FULL_BUILD}}))
    return folder


def attempt(label: str, task: str, cls: str, n: int = 1, **kw) -> dict:
    return {"label": label, "system": label, "task_id": task, "run_index": 0, "attempt": n, "class": cls, **kw}


def test_a_system_error_row_is_failed_and_not_correct():
    # single a and b end on a system failure after a config that scores correct: incorrect runs (plan §9)
    rows = [row("single", "a", "correct", failure_class="system_error", pre_audit_correct=True),
            row("single", "b", "correct", failure_class="system_error", repaired=True),
            row("single", "c", "correct", failure_class="complete"),
            row("adaptive", "a", "correct"), row("adaptive", "b", "correct"), row("adaptive", "c", "correct")]
    s = summarize(rows, order=["single", "adaptive"])
    single = s["systems"]["single"]
    assert (single["n_runs"], single["correct"], single["system_error_rows"]) == (3, 1, 2)
    assert single["failed"] == pytest.approx(2 / 3) and single["runs_but_wrong"] == 0
    assert (single["repaired"], single["pre_audit_wrong"]) == (0, 2)       # b was wrong before and failed after
    assert (single["regressed"], single["pre_audit_right"]) == (1, 1)      # a was right before and failed after
    assert s["systems"]["adaptive"]["system_error_rows"] == 0
    (p,) = s["paired"]
    assert (p["only_a"], p["only_b"]) == (0, 2)
    assert "| single | 3 | 1/3 = 33%" in markdown(s)
    matrix = per_task_markdown(rows, s["labels"])
    assert "| a | failed, system_error (q 2, rec 100%, 100k) | correct (q 2, rec 100%, 100k) |" in matrix


def test_a_crashed_cell_without_a_row_counts_as_failed_in_its_systems_denominator(tmp_path):
    attempts = [attempt("single", "d", "crash_system"),                    # no row: an incorrect run (plan §9)
                attempt("single", "a", "infra"), attempt("single", "a", "complete", 2),      # its row counts once
                attempt("adaptive", "d", "infra"),                         # no row yet: may be rerun, not a run
                attempt("adaptive", "e", "unscored"),                      # to be scored from its saved state
                attempt("adaptive", "f", "crash_system"),
                attempt("adaptive", "f", "infra", 2, interrupted=True),    # the keyboard's: not held against it
                '{"label": "adaptive", "task_id": "g", "cla']              # a line a killed runner cut short
    d = batch(tmp_path / "dev-x", ROWS, attempts)
    crashed = crashed_runs(d, ROWS)
    assert [(r["label"], r["task_id"], r["status"], r["correct"]) for r in crashed] == [
        ("adaptive", "f", "failed", False), ("single", "d", "failed", False)]
    summary = write_report(d, order=["single", "adaptive"], per_task=True, figures=False)
    single, adaptive = summary["systems"]["single"], summary["systems"]["adaptive"]
    assert (single["n_runs"], single["n_tasks"], single["correct"], single["crash_system_cells"]) == (4, 4, 1, 1)
    assert single["failed"] == pytest.approx(2 / 4) and single["runs_but_wrong"] == pytest.approx(1 / 4)
    assert (adaptive["n_runs"], adaptive["correct"], adaptive["crash_system_cells"]) == (4, 2, 1)
    assert single["tokens_median"] == 100_000 and single["questions_total"] == 6      # a crash has no row to count
    table = (d / "table.md").read_text()
    assert "| single | 4 | 1/4 = 25%" in table and "| adaptive | 4 | 2/4 = 50%" in table
    assert "| d | failed, crash_system, no row | – |" in table
    assert crashed_runs(tmp_path / "no-attempts", ROWS) == []


def test_a_crash_that_ended_after_the_time_of_the_lock_is_not_counted(tmp_path):
    # a lock made after Dec 12, 23:59 is recorded then; an attempt that ended later is outside the confirmatory data
    late = attempt("single", "d", "crash_system", started="2026-12-12T23:50:00-05:00", seconds=1200.0)
    d = batch(tmp_path / "dev-x", ROWS, [late])
    assert [(r["label"], r["task_id"]) for r in crashed_runs(d, ROWS)] == [("single", "d")]
    (d / "lock.json").write_text(json.dumps({"locked_at": "2026-12-12T23:59:00-05:00", "condition": "deadline",
                                             "R": 3}))
    assert crashed_runs(d, ROWS) == []


def test_a_cell_counts_as_crashed_by_its_last_attempt_and_only_without_a_row(tmp_path):
    # plan §9 and C4: the last attempt the keyboard did not end decides; a cell with a score row is that row
    no_index = {"label": "single", "system": "single", "task_id": "e", "attempt": 1, "class": "crash_system"}
    attempts = [attempt("single", "h", "infra"), attempt("single", "h", "crash_system", 2),       # crashed at last
                attempt("single", "i", "crash_system"), attempt("single", "i", "infra", 2),      # may be rerun
                attempt("single", "b", "crash_system"),                    # single b has a row: the row counts
                {"label": "single", "system": "single", "task_id": "c", "class": "crash_system"},   # run 0, has a row
                no_index]                                                  # a record without run_index is run 0
    d = batch(tmp_path / "dev-x", ROWS, attempts)
    assert [(r["label"], r["task_id"], r["run_index"]) for r in crashed_runs(d, ROWS)] == [
        ("single", "e", 0), ("single", "h", 0)]
    single = write_report(d, order=["single", "adaptive"], figures=False)["systems"]["single"]
    assert (single["n_runs"], single["crash_system_cells"], single["correct"]) == (5, 2, 1)


def heldout_three_runs(tmp_path: Path) -> Path:
    """A held-out batch (a scratch folder whose name and task set say so) with run indices 0 to 2 of two systems on
    two tasks, and a crashed cell without a row at run indices 1 and 2."""
    task_set = str(tmp_path / "heldout")                  # never the name "heldout" alone (CLAUDE.md hard rule 2)
    rows = [row(s, t, "correct" if i < 2 else "runs_but_wrong", run_index=i, task_set=task_set)
            for i in range(3) for t in ("a", "b") for s in ("single", "adaptive")]
    attempts = [attempt("single", "c", "crash_system", run_index=1), attempt("adaptive", "c", "crash_system", run_index=2)]
    return batch(tmp_path / "heldout-x", rows, attempts)


def test_the_report_of_a_heldout_batch_with_later_runs_waits_for_the_lock(tmp_path):
    # plan §2: until the lock no table that includes run index 1 or 2 is built and their score rows are not read;
    # every caller of write_report (the runner, --table, rescore, fullscore apply) gets the refusal
    from clinforma.eval.lock import LockRefused
    d = heldout_three_runs(tmp_path)
    with pytest.raises(LockRefused, match="not locked yet"):
        write_report(d, figures=False)
    assert not (d / "summary.json").exists() and not (d / "table.md").exists()


def test_the_report_of_a_locked_heldout_batch_uses_the_run_indices_below_r(tmp_path):
    d = heldout_three_runs(tmp_path)
    (d / "lock.json").write_text(json.dumps({"locked_at": "2026-12-10T08:00:00-05:00", "R": 2}))
    s = write_report(d, order=["single", "adaptive"], figures=False)
    single, adaptive = s["systems"]["single"], s["systems"]["adaptive"]
    assert (single["n_runs"], single["correct"], single["crash_system_cells"]) == (5, 4, 1)     # run index 2 left out
    assert (adaptive["n_runs"], adaptive["correct"], adaptive["crash_system_cells"]) == (4, 4, 0)
    assert (s["lock_r"], s["rows_beyond_lock"]) == (2, 4)
    assert "R = 2 (lock.json): run indices 2 and above are not used (analysis plan §2)" in (d / "table.md").read_text()


def test_a_note_in_the_attempt_log_is_no_attempt_of_any_cell(tmp_path):
    # the lock of the confirmatory data writes a note into attempts.jsonl (eval/lock.py); a record with "kind" is
    # no attempt (failures.is_attempt), whatever else it carries, so it neither adds a crashed cell nor hides one
    from clinforma.eval import failures, lock
    note = lock._note({"locked_at": "2026-12-10T12:00:00-05:00", "condition": "settled", "R": 1,
                       "written_at": "2026-12-10T12:00:05-05:00"})
    assert not failures.is_attempt(note)
    attempts = [attempt("single", "d", "crash_system"),
                dict(note, label="single", system="single", task_id="d", run_index=0),     # after d's crash
                note,
                dict(note, label="adaptive", system="adaptive", task_id="g", run_index=0, **{"class": "crash_system"})]
    d = batch(tmp_path / "dev-x", ROWS, attempts)
    assert [(r["label"], r["task_id"]) for r in crashed_runs(d, ROWS)] == [("single", "d")]
    summary = write_report(d, order=["single", "adaptive"], figures=False)
    assert summary["systems"]["single"]["crash_system_cells"] == 1
    assert summary["systems"]["adaptive"]["crash_system_cells"] == 0 and summary["systems"]["adaptive"]["n_runs"] == 3


def test_time_quantiles_leave_out_rows_that_replay_another_runs_calls():
    # a revision replayed from its source batch's cache did not wait for the model: its seconds are not a time
    # (a row without the count predates it and is measured; a count of 0 replays nothing)
    rows = [row("single", t, "correct", seconds=s, attempt=1, calls_cached_cross_run=x)
            for t, s, x in (("a", 10.0, 0), ("b", 20.0, None), ("c", 1.0, 3), ("d", 30.0, 0))]
    s = summarize(rows)["systems"]["single"]
    assert (s["seconds_p50"], s["time_rows"], s["rows_replayed"], s["n_runs"]) == (20.0, 3, 1, 4)
    assert "(no row comes from a rerun; 1 row that replays another run's calls left out)" in markdown(summarize(rows))
    assert not replays_another_run({"calls_cached_cross_run": True})
    assert replays_another_run({"calls_cached_cross_run": 2}) and not replays_another_run({})


def test_time_quantiles_use_first_attempt_rows_only():
    # a rerun replays from the response cache the calls its earlier attempt got: its seconds leave them out
    # (a first attempt without a time is not one of the rows behind the quantiles)
    rows = [row("single", t, "correct", seconds=s, attempt=n)
            for t, s, n in (("a", 10.0, 1), ("b", 20.0, 1), ("c", 30.0, None), ("d", 1000.0, 2), ("e", None, 1))]
    s = summarize(rows)["systems"]["single"]
    assert (s["seconds_p50"], s["seconds_p90"]) == (20.0, pytest.approx(28.0))
    assert (s["time_rows"], s["rows_from_reruns"], s["n_runs"]) == (3, 1, 5)
    md = markdown(summarize(rows))
    assert "| Time p50 / p90 (s), first attempts |" in table_lines(md)[0]
    assert "Time p50 / p90 use first-attempt rows only (1 row from a rerun left out)" in md


def test_the_notes_say_the_table_is_the_operational_view_and_where_reported_numbers_come_from():
    md = markdown(summarize(ROWS, order=["single", "adaptive"]))
    assert "This table is the operational view of the batch" in md
    assert "python -m clinforma.eval.confirm" in md and "python -m clinforma.eval.describe" in md
    assert "system_error" in md and "crash_system" in md


# ---------------------------------------------------------------------------------------------- the guard

def test_a_preview_carries_the_stamp_at_the_top_of_everything_it_writes_and_prints(tmp_path):
    d = batch(tmp_path / "dev-x", ROWS)
    summary = write_report(d, order=["single", "adaptive"], per_task=True, figures=False)
    assert (d / "table.md").read_text().startswith(fulldata.PREVIEW_STAMP + "\n")
    written = json.loads((d / "summary.json").read_text())
    assert list(written)[0] == "preview" and written["preview"] == summary["preview"] == fulldata.PREVIEW_STAMP
    assert markdown(summary, "dev-x").startswith(fulldata.PREVIEW_STAMP + "\n")        # what the runner prints
    assert markdown(summary, "dev-x", batch=d).startswith(fulldata.PREVIEW_STAMP + "\n")
    assert markdown(summarize(ROWS)).startswith(fulldata.PREVIEW_STAMP)      # no provenance known: a preview


def test_a_folder_scored_on_the_full_data_carries_no_stamp(tmp_path):
    d = batch(tmp_path / "heldout-full", ROWS, full=True)
    summary = write_report(d, order=["single", "adaptive"], figures=False)
    assert summary["preview"] is None and json.loads((d / "summary.json").read_text())["preview"] is None
    for text in ((d / "table.md").read_text(), markdown(summary, "x"), markdown(summary, "x", batch=d)):
        assert "DEMO PREVIEW" not in text and text.startswith("## ")
    (d / fulldata.PROVENANCE).unlink()                                     # rows alone do not make it full data
    assert markdown(summary, "x", batch=d, demo_preview=True).startswith(fulldata.PREVIEW_STAMP)


def test_a_heldout_folder_not_scored_on_the_full_data_is_stamped_by_default_and_refused_on_request(tmp_path):
    # The batch runner, rescore and fullscore apply write this table for every folder they make (their calls stay
    # as they are), so by default a held-out preview is stamped; a caller that reports results refuses it.
    d = batch(tmp_path / "heldout-x", ROWS)
    summary = write_report(d, order=["single", "adaptive"], figures=False)
    assert summary["preview"] == fulldata.PREVIEW_STAMP
    assert (d / "table.md").read_text().startswith(fulldata.PREVIEW_STAMP)
    for name in ("table.md", "summary.json"):
        (d / name).unlink()
    with pytest.raises(fulldata.DemoPreviewRefused):
        write_report(d, order=["single", "adaptive"], figures=False, demo_preview=False)
    assert not (d / "table.md").exists() and not (d / "summary.json").exists()
    with pytest.raises(fulldata.DemoPreviewRefused):
        markdown(summary, "x", batch=d, demo_preview=False)


def test_write_report_gives_its_stamp_to_the_figures(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr("clinforma.eval.figures.write_figures", lambda d, s, title="", demo_preview=False:
                        seen.append(demo_preview) or [])
    write_report(batch(tmp_path / "heldout-x", ROWS), figures=True)
    write_report(batch(tmp_path / "dev-y", ROWS), figures=True, demo_preview=False)
    assert seen == [True, False]


NO_RESULTS = Path(__file__) / "a-test-writes-no-real-results"      # below a file: nothing can be created there


def no_real_run(*args, **kwargs):
    raise AssertionError("a test must not start a real run (python -m clinforma.run)")


def load_evaluate():
    """The runner as a module that can start no real run and write nothing into the repository's results folder,
    whatever a test or a bug in the runner does (the guard of tests/test_evaluate.py): ``command`` raises and
    ``RESULTS`` lies below a file. The function that builds a run's command line, which these tests check, is kept
    as ``build_command``; it only returns a list and starts nothing."""
    spec = importlib.util.spec_from_file_location("evaluate", REPO_ROOT / "experiments" / "evaluate.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["evaluate"] = mod          # dataclasses resolve annotations through sys.modules
    spec.loader.exec_module(mod)
    mod.build_command = mod.command
    mod.command, mod.RESULTS = no_real_run, NO_RESULTS
    return mod


def test_the_runner_as_these_tests_load_it_can_start_no_real_run_and_write_no_real_results():
    ev = load_evaluate()
    job = ev.Job(ev.parse_systems(["single"])[0], Path("t1"), "t1", 0)
    with pytest.raises(AssertionError, match="real run"):
        ev.command(job, {}, Path("s.json"))
    assert ev.RESULTS.parent.is_file()
    with pytest.raises(OSError):                # nothing can be created below a file
        ev.RESULTS.mkdir(parents=True)
    assert ev.build_command(job, {}, Path("s.json"))[1:3] == ["-m", "clinforma.run"]


def test_evaluate_builds_one_command_per_run_with_shared_caps():
    ev = load_evaluate()
    entries = ev.parse_systems(["single", {"label": "adaptive-noq", "system": "adaptive", "caps": {"max_questions": 0}},
                                {"label": "fixed@gemini", "system": "fixed", "llm": {"provider": "gemini"}}])
    cfg = {"llm": {"provider": "claude_code", "effort": "low"}, "caps": {"token_cap": 600000, "max_questions": 4},
           "tools": "mcp"}
    task = REPO_ROOT / "eval" / "tasks" / "dev" / "hf_readmission_30d"
    cmds = [ev.build_command(ev.Job(e, task, task.name, 0), cfg, Path("/tmp/s.json")) for e in entries]
    assert all(c[c.index("--token-cap") + 1] == "600000" for c in cmds)
    assert cmds[0][cmds[0].index("--max-questions") + 1] == "4"
    assert cmds[1][cmds[1].index("--max-questions") + 1] == "0" and cmds[1][cmds[1].index("--system") + 1] == "adaptive"
    assert cmds[2][cmds[2].index("--provider") + 1] == "gemini" and cmds[2][cmds[2].index("--effort") + 1] == "low"
    with pytest.raises(SystemExit):
        ev.parse_systems(["single", "single"])
    assert [p.name for p in ev.task_dirs("dev")] == sorted(p.name for p in ev.task_dirs("dev"))


def test_evaluate_passes_the_user_mode_only_when_set():
    ev = load_evaluate()
    entries = ev.parse_systems(["adaptive", {"label": "adaptive-no-answers", "system": "adaptive", "user": "no-answers"}])
    task = REPO_ROOT / "eval" / "tasks" / "dev" / "hf_readmission_30d"
    cmds = [ev.build_command(ev.Job(e, task, task.name, 0), {"caps": {"max_questions": 4}}, Path("/tmp/s.json"))
            for e in entries]
    assert "--user" not in cmds[0]
    assert cmds[1][cmds[1].index("--user") + 1] == "no-answers"
    assert cmds[0][cmds[0].index("--max-questions") + 1] == cmds[1][cmds[1].index("--max-questions") + 1] == "4"
    with pytest.raises(SystemExit):
        ev.parse_systems([{"system": "adaptive", "user": "silent"}])


def test_after_runs_only_jobs_whose_paired_run_is_scored():
    # An ablation run replays its paired formal run from the response cache, so it must never run first.
    ev = load_evaluate()
    [e] = ev.parse_systems([{"label": "adaptive-no-answers", "system": "adaptive", "user": "no-answers"}])
    jobs = [ev.Job(e, Path(t), t, i) for t in ("a", "b") for i in (0, 1)]
    rows = [{"system": "adaptive", "label": "adaptive", "task_id": "a", "run_index": 0},
            {"system": "fixed", "label": "fixed", "task_id": "b", "run_index": 0}]
    ready, waiting = ev.split_after(jobs, rows)
    assert [(j.task_id, j.run_index) for j in ready] == [("a", 0)]
    assert sorted((j.task_id, j.run_index) for j in waiting) == [("a", 1), ("b", 0), ("b", 1)]
    assert ev.split_after(jobs, []) == ([], jobs)
