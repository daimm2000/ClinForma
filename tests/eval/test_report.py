import importlib.util
import json
import sys
from pathlib import Path

import pytest

from clinforma.eval.report import markdown, summarize, write_report
from clinforma.paths import REPO_ROOT


def row(system, task, status, **kw):
    r = {"system": system, "task_id": task, "run_index": 0, "status": status, "correct": status == "correct",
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


def test_recall_column_is_named_by_plan_with_the_unmatched_questions_beside_it():
    md = markdown(summarize(ROWS, order=["single", "adaptive"]))
    header = md.splitlines()[0]
    assert "Must-ask answers received (key-matched)" in header and "Clar. recall" not in header
    assert "| Questions under an unmatched key |" in header
    assert all(line.count("|") == header.count("|") for line in md.splitlines()[:4])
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
