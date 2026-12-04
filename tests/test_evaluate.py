"""The batch runner (experiments/evaluate.py) on fake runs.

No system runs here. ``command`` is replaced by a small script that plays ``python -m clinforma.run``: it makes a
run folder the way the orchestrator leaves one, writes (or does not write) a score file, prints a log and exits.
What a cell does on each attempt comes from a JSON plan keyed ``<label>/<task>/r<run index>``; the classes are
decided by the real ``clinforma.eval.failures``.
"""

import fcntl
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import yaml

from clinforma.eval import confirm, failures, fulldata, lock, provenance
from clinforma.eval.report import summarize
from clinforma.paths import REPO_ROOT

FAKE_RUN = r'''
import hashlib, json, os, shutil, signal, sys, time
from datetime import datetime
from pathlib import Path

plan_file, label, system, task, run_index, attempt, score_out = sys.argv[1:8]
plan = json.loads(Path(plan_file).read_text())
steps = plan.get(f"{label}/{task}/r{run_index}") or plan.get("*") or ["complete"]
step = steps[min(int(attempt), len(steps)) - 1]
step = {"end": step} if isinstance(step, str) else step
end = step["end"]
# "limit_reply": the provider sends its limit message as if it were the model's reply. llm.py caches it like any
# reply, so while those cache entries exist every later attempt replays them, whatever the provider would say now.
limit_keys = [hashlib.sha256(f"{label}/{task}/{run_index}/{i}".encode()).hexdigest() for i in range(3)]
limit_files = [Path(os.environ.get("CLINFORMA_CACHE_DIR", ".cache/llm")) / k[:2] / f"{k}.json" for k in limit_keys]
replayed = all(f.exists() for f in limit_files)
if replayed:
    end = "limit_reply"
with open(Path(plan_file).with_name("started.log"), "a") as f:
    f.write(f"{label}/{task}/r{run_index}/a{attempt}\n")
print(f"fake run {label} {task} r{run_index} attempt {attempt}: {end}", flush=True)
time.sleep(step.get("sleep", 0))
if end == "sigint":                       # Ctrl-C reaches the run: Python dies of SIGINT
    os.kill(os.getpid(), signal.SIGINT)
    time.sleep(30)
if end == "vanish":                       # died before the run folder existed
    sys.exit(1)
if end == "spend_cap":
    print("clinforma.llm.SpendCapReached: MAX_USD 5.0 reached")
    sys.exit(1)

ENDS = {
    "complete": ("done", "audit_pass", None),
    "budget": ("done", "budget", "token cap 600000 reached (601234 tokens)"),
    "validation": ("failed", "error", "LLMValidationError: planner: no valid reply after 3 attempts: 1 validation error"),
    "limit": ("failed", "error", "LLMError: giving up after 4 attempts: claude CLI error (success): You've hit your "
                                 "limit - resets 3pm"),
    "reject": ("failed", "error", "LLMError: claude CLI error (error_during_execution): Prompt is too long"),
    "reject2": ("failed", "error", "LLMError: claude CLI error (error_during_execution): Invalid request"),
    "limit_reply": ("failed", "error", "LLMValidationError: planner: no valid reply after 3 attempts: - (root): "
                                       "Invalid JSON: expected value at line 1 column 1"),
    "crash": ("failed", "crash", "KeyError: 'window'"),
    "unscored": ("done", "audit_pass", None),
    "killed": ("running", None, None),
}
status, stopped, error = ENDS[end]
error = step.get("error", error)          # another message for the same ending
run_id = f"{datetime.now():%Y%m%d-%H%M%S}-{system}-{task}-r{run_index}-{os.urandom(2).hex()}"
run_dir = Path(os.environ["CLINFORMA_RUNS_DIR"]) / run_id
run_dir.mkdir(parents=True)
calls, cached = step.get("calls", 4), step.get("cached", 0)
if end == "limit_reply":
    calls = 0
with open(run_dir / "trace.jsonl", "w") as f:
    f.write(json.dumps({"kind": "run_start"}) + "\n")
    if end == "limit_reply":
        for key, entry in zip(limit_keys, limit_files):
            f.write(json.dumps({"kind": "llm_call", "role": "planner", "cached": replayed, "cache_key": key[:16],
                                "output": "You've hit your limit - resets 3pm"}) + "\n")
            entry.parent.mkdir(parents=True, exist_ok=True)
            entry.write_text("{}")
    for i in range(calls):
        f.write(json.dumps({"kind": "llm_call", "role": "planner" if i == 0 else "implementer", "cached": i < cached,
                            "cache_key": os.urandom(8).hex(), "output": {"ok": True}}) + "\n")
    if end != "killed":
        f.write(json.dumps({"kind": "run_end", "status": status, "stopped": stopped, "error": error}) + "\n")
(run_dir / "state.json").write_text(json.dumps({"status": status, "stopped": stopped, "error": error}))
if end == "killed":
    os.kill(os.getpid(), signal.SIGKILL)
if end == "crash":                        # "in_model_call": raised inside llm.py's backend call, else in system code
    frame = ('  File "/x/clinforma/llm.py", line 593, in _backend_call\n    return self.backend.call(system, prompt)\n'
             if step.get("in_model_call") else '  File "/x/agents/workflow.py", line 10, in run\n    w["window"]\n')
    print("Traceback (most recent call last):\n" + frame + error)
    sys.exit(1)
if end == "unscored" or step.get("no_score"):      # the run ended, then its process died while scoring
    print('Traceback (most recent call last):\n  File "/x/eval/scorer.py", line 5, in score_run\nValueError: boom')
    sys.exit(1)
outcome = step.get("status", "correct" if end == "complete" else "failed")
row = {"task_id": task, "system": system, "run_id": run_id, "run_index": int(run_index), "status": outcome,
       "correct": outcome == "correct", "runs": outcome != "failed", "demo_equal": outcome == "correct",
       "hidden_equal": outcome == "correct", "jaccard": 1.0, "demo_rows": 81, "demo_positive": 21, "ref_rows": 81,
       "ref_positive": 21, "hidden_failed": 0, "error": None if outcome != "failed" else "no config",
       "must_ask": ["outcome.boundary"], "asked": ["outcome.boundary"],
       "asked_matched": {"outcome.boundary": "outcome.boundary"}, "n_questions": 1, "n_rejected": 0, "recall": 1.0,
       "precision": 1.0, "audit_n": 7, "audit_agree": 1.0, "pre_audit_correct": True, "repaired": False,
       "regressed": False, "repair_rounds": 0, "tokens_in": 9000, "tokens_out": 1000, "tokens": 10000, "calls": calls,
       "usd_list": 0.03, "usd_billed": 0.0, "seconds": 1.5, "llm_seconds": 3.0, "stopped": stopped}
Path(score_out).parent.mkdir(parents=True, exist_ok=True)
Path(score_out).write_text(json.dumps(row))
if step.get("lose_folder"):               # scored, but the run folder is gone when the runner looks
    shutil.rmtree(run_dir)
sys.exit(0 if status == "done" else 1)
'''

# Plays one saved development run again: copies its run folder and writes its score, as clinforma.run would.
REPLAY_RUN = r'''
import json, os, shutil, sys
from pathlib import Path

source, score_out, returncode = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])
dest = Path(os.environ["CLINFORMA_RUNS_DIR"]) / source.name
shutil.copytree(source, dest)
score = json.loads((source / "score.json").read_text())
score.pop("details", None)
score_out.parent.mkdir(parents=True, exist_ok=True)
score_out.write_text(json.dumps(score))
print("run folder:", dest)
sys.exit(returncode)
'''
SAVED_RUNS = REPO_ROOT / "results" / "runs"

# Plays the scoring of one saved state (``evaluate.py --score-saved``): FAKE_SCORE in the environment says how it ends.
FAKE_SCORE = r'''
import json, os, sys
from pathlib import Path

run_dir, task_dir, score_out = map(Path, sys.argv[1:4])
mode = os.environ.get("FAKE_SCORE", "ok")
print(f"fake scoring of {run_dir.name} for {task_dir.name}: {mode}", flush=True)
if mode == "fail":
    print("Traceback (most recent call last):\nValueError: boom again")
    sys.exit(1)
state, parts = json.loads((run_dir / "state.json").read_text()), run_dir.name.split("-")
row = {"task_id": task_dir.name, "system": parts[2], "run_id": "another-run" if mode == "wrong_run" else run_dir.name,
       "run_index": int(parts[-2][1:]), "status": "correct", "correct": True, "runs": True, "demo_equal": True,
       "hidden_equal": True, "jaccard": 1.0, "demo_rows": 81, "demo_positive": 21, "ref_rows": 81, "ref_positive": 21,
       "hidden_failed": 0, "error": state["error"], "must_ask": ["outcome.boundary"], "asked": ["outcome.boundary"],
       "asked_matched": {"outcome.boundary": "outcome.boundary"}, "n_questions": 1, "n_rejected": 0, "recall": 1.0,
       "precision": 1.0, "audit_n": 7, "audit_agree": 1.0, "pre_audit_correct": True, "repaired": False,
       "regressed": False, "repair_rounds": 0, "tokens_in": 9000, "tokens_out": 1000, "tokens": 10000, "calls": 4,
       "usd_list": 0.03, "usd_billed": 0.0, "seconds": 1.5, "llm_seconds": 3.0, "stopped": state["stopped"]}
(run_dir / "score.json").write_text(json.dumps({**row, "details": {"hidden_diffs": {}}}))
score_out.parent.mkdir(parents=True, exist_ok=True)
score_out.write_text(json.dumps(row))
'''


NO_RESULTS = Path(__file__) / "a-test-writes-no-real-results"      # below a file: nothing can be created there


def no_real_run(*args, **kwargs):
    raise AssertionError("a test must not start a real run (python -m clinforma.run)")


def load_evaluate():
    """The runner as a module that can start no real run and write nothing into the repository's results folder,
    whatever a test or a bug in the runner's command line does. The lab puts a fake run and a tmp folder in their
    place."""
    spec = importlib.util.spec_from_file_location("evaluate", REPO_ROOT / "experiments" / "evaluate.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["evaluate"] = mod          # dataclasses resolve annotations through sys.modules
    spec.loader.exec_module(mod)
    mod.command, mod.RESULTS = no_real_run, NO_RESULTS
    return mod


def cell(rec: dict) -> tuple:
    return (rec.get("label") or rec["system"], rec["task_id"], rec.get("run_index", 0))


def jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []


class Lab:
    """One batch in a tmp folder: fake task folders, the config, the plan for the fake runs."""

    def __init__(self, tmp_path, monkeypatch, capsys, kind="dev", tasks=("t1", "t2"), systems=("single", "fixed")):
        self.ev = ev = load_evaluate()
        self.tmp, self.capsys, self.monkeypatch = tmp_path, capsys, monkeypatch
        self.tasks = tmp_path / "tasks" / kind
        for t in tasks:
            (self.tasks / t).mkdir(parents=True)
            (self.tasks / t / "request.md").write_text(f"Predict {t}.\n")
        self.plan_file = tmp_path / "plan.json"
        self.plan({})
        fake = tmp_path / "fake_run.py"
        fake.write_text(FAKE_RUN)
        cli = tmp_path / "claude"
        cli.write_text('#!/bin/sh\necho "9.9.9 (Fake Code)"\n')
        cli.chmod(0o755)
        self.cfg = {"name": "b", "task_set": str(self.tasks), "runs": 1, "workers": 1,
                    "llm": {"provider": "claude_code", "model": None, "effort": None},
                    "caps": {"token_cap": 600000, "max_questions": 4, "max_repair_rounds": 3}, "tools": "mcp",
                    "systems": list(systems)}
        self.out = tmp_path / "results" / "b"
        monkeypatch.setattr(ev, "RESULTS", tmp_path / "results")
        monkeypatch.setattr(ev, "ENV_FILE", tmp_path / "no.env")
        monkeypatch.setattr(ev, "command", lambda job, cfg, score_out: [
            sys.executable, str(fake), str(self.plan_file), job.entry.label, job.entry.system, job.task_id,
            str(job.run_index), str(job.attempt), str(score_out)])
        scorer = tmp_path / "fake_score.py"
        scorer.write_text(FAKE_SCORE)
        monkeypatch.setattr(ev, "score_command", lambda run_dir, task_dir, score_out: [
            sys.executable, str(scorer), str(run_dir), str(task_dir), str(score_out)])
        real_report = ev.write_report               # the figures are tested in tests/eval/test_report.py
        monkeypatch.setattr(ev, "write_report", lambda *a, **k: real_report(*a, **{**k, "figures": False}))
        for key, value in {"CLINFORMA_RUNS_DIR": tmp_path / "runs", "CLINFORMA_CACHE_DIR": tmp_path / "cache",
                           "CLAUDE_CLI": cli, "LLM_PROVIDER": "claude_code", "LLM_MODEL": "model-x",
                           "LLM_EFFORT": "low", "DISABLE_AUTOUPDATER": "1"}.items():
            monkeypatch.setenv(key, str(value))
        if kind == "heldout":                       # the real checks need the tags of the real repository
            self.checks(frozen=True, kit=True)

    def plan(self, cells: dict) -> None:
        self.plan_file.write_text(json.dumps(cells))

    def checks(self, frozen, kit) -> None:
        """Replace the two git checks: True / False, or an exception to raise."""
        def answer(value):
            def check(*args, **kwargs):
                if isinstance(value, Exception):
                    raise value
                return value
            return check
        self.monkeypatch.setattr(self.ev.provenance, "frozen_paths_unchanged", answer(frozen))
        self.monkeypatch.setattr(self.ev.provenance, "kit_unchanged_since", answer(kit))

    def manifest(self) -> str:
        """Write MANIFEST.sha256 for the task folder as ``shasum -a 256`` would; returns the manifest's digest."""
        files = sorted(p for p in self.tasks.rglob("*") if p.is_file() and p.name != "MANIFEST.sha256")
        text = "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  ./{p.relative_to(self.tasks).as_posix()}\n"
                       for p in files)
        (self.tasks / "MANIFEST.sha256").write_text(text)
        return hashlib.sha256(text.encode()).hexdigest()

    def run(self, *argv, **cfg) -> tuple[int, str]:
        path = self.tmp / "config.yaml"
        path.write_text(yaml.safe_dump({**self.cfg, **cfg}, sort_keys=False))
        code = self.ev.main(["--config", str(path), *argv])
        return code, self.capsys.readouterr().out

    def score(self) -> tuple[int, str]:
        """``--score-unscored`` on the batch folder."""
        code = self.ev.main(["--score-unscored", str(self.out)])
        return code, self.capsys.readouterr().out

    def rows(self, name="b") -> list[dict]:
        return jsonl(self.tmp / "results" / name / "scores.jsonl")

    def attempts(self, name="b") -> list[dict]:
        return jsonl(self.tmp / "results" / name / "attempts.jsonl")

    def of(self, label, task, run_index=0, name="b") -> list[dict]:
        return [a for a in self.attempts(name) if cell(a) == (label, task, run_index)]

    def started(self) -> list[str]:
        path = self.tmp / "started.log"
        return path.read_text().split() if path.exists() else []

    def resolved(self, name="b") -> dict:
        return yaml.safe_load((self.tmp / "results" / name / "config.resolved.yaml").read_text())

    def logs(self, pattern="*") -> list[str]:
        return sorted(p.name for p in (self.out / "logs").glob(pattern))

    def ran_on_dec_6(self) -> None:
        """Move the batch's attempts to Dec 6, 2026 (the lock refuses a time before the last attempt ended), so that
        a time of the plan's calendar can be the time of the lock whatever day the tests run."""
        path = self.out / "attempts.jsonl"
        path.write_text("".join(json.dumps({**r, "started": "2026-12-06T10:00:00"} if failures.is_attempt(r) else r)
                                + "\n" for r in jsonl(path)))

    def lock(self, *argv) -> tuple[int, str]:
        """``python -m clinforma.eval.lock`` on the batch folder, with the clock of the lock at Dec 14, 2026."""
        self.monkeypatch.setattr(lock, "clock", lambda: lock.parse_time("2026-12-14T09:00"))
        code = lock.main([str(self.out), *argv])
        return code, self.capsys.readouterr().out


@pytest.fixture(autouse=True)
def before_dec_12(monkeypatch):
    """The clock of the lock, which the runner reads for Dec 12, 23:59 (``lock.LATEST``), at a time before it, so that
    no test depends on the day it runs. A test moves it with ``monkeypatch.setattr(lock, "clock", ...)``."""
    monkeypatch.setattr(lock, "clock", lambda: lock.parse_time("2026-12-06T10:00"))


@pytest.fixture
def make_lab(tmp_path, monkeypatch, capsys):
    return lambda **kw: Lab(tmp_path, monkeypatch, capsys, **kw)


@pytest.fixture
def lab(make_lab):
    return make_lab()


# ---------------------------------------------------------------------------------------------- first attempts

def test_first_attempts_score_every_cell_and_leave_one_attempt_record_each(lab):
    code, out = lab.run(workers=2)
    assert code == 0
    assert "4 runs to do: 4 first attempts, 0 reruns (0 cells already scored)" in out
    rows, attempts = lab.rows(), lab.attempts()
    grid = [("fixed", "t1", 0), ("fixed", "t2", 0), ("single", "t1", 0), ("single", "t2", 0)]
    assert sorted(cell(r) for r in rows) == sorted(cell(a) for a in attempts) == grid
    assert all(r["attempt"] == 1 and r["failure_class"] == "complete" and r["returncode"] == 0 for r in rows)
    assert all(r["task_set"] == lab.cfg["task_set"] and r["status"] == "correct" for r in rows)
    assert all(a["attempt"] == 1 and a["class"] == "complete" and a["scored"] is True for a in attempts)
    assert lab.logs() == ["fixed__t1__r0.a1.log", "fixed__t2__r0.a1.log", "single__t1__r0.a1.log",
                          "single__t2__r0.a1.log"]
    assert not (lab.out / "errors.jsonl").exists()                  # crash records no longer go there
    assert json.loads((lab.out / "summary.json").read_text())["labels"] == ["single", "fixed"]
    assert "| single | 2 | 2/2 = 100%" in out and "### Per task" in (lab.out / "table.md").read_text()
    # the rows hold correctness on the demo data: the report is a preview and says so first (analysis plan §3)
    assert (lab.out / "table.md").read_text().startswith(fulldata.PREVIEW_STAMP)
    assert list(json.loads((lab.out / "summary.json").read_text()))[0] == "preview"
    assert out.index(fulldata.PREVIEW_STAMP) < out.index("| single | 2 |")

    code, out = lab.run()                                           # the same command again: nothing is left
    assert code == 0 and "0 runs to do: 0 first attempts, 0 reruns (4 cells already scored)" in out
    assert len(lab.started()) == 4 and len(lab.rows()) == 4 and len(lab.resolved()["sessions"]) == 1


def test_an_attempt_record_holds_the_cell_the_class_the_run_and_the_log(make_lab):
    lab = make_lab(tasks=("t1",))
    lab.plan({"single/t1/r0": [{"end": "complete", "calls": 5, "cached": 3}], "fixed/t1/r0": ["vanish"]})
    before = datetime.now()
    code, out = lab.run()
    assert code == 1
    kept, lost = lab.attempts()
    assert {k: kept[k] for k in ("label", "system", "task_id", "run_index", "attempt", "class", "scored",
                                 "returncode", "session")} == {
        "label": "single", "system": "single", "task_id": "t1", "run_index": 0, "attempt": 1, "class": "complete",
        "scored": True, "returncode": 0, "session": 1}
    assert (lab.tmp / "runs" / kept["run_id"] / "state.json").exists() and kept["run_id"] == lab.rows()[0]["run_id"]
    assert (kept["calls"], kept["calls_cached"], kept["calls_cached_cross_run"], kept["retries"]) == (5, 3, 3, 0)
    assert (kept["stopped"], kept["error"], kept["end_role"]) == ("audit_pass", None, "implementer")
    assert before <= datetime.fromisoformat(kept["started"]) <= datetime.now() and 0 < kept["seconds"] < 60
    assert Path(kept["log"]) == lab.out / "logs" / "single__t1__r0.a1.log"
    assert "fake run single t1 r0 attempt 1: complete" in Path(kept["log"]).read_text()
    assert (lost["class"], lost["scored"], lost["returncode"], lost["run_id"]) == ("infra_missing", False, 1, None)
    assert lost["calls_cached_cross_run"] is None and lost["calls"] is None and lost["error"] is None
    assert "interrupted" not in lost and "repeat_of" not in lost
    assert "single t1 r0: correct" in out and "fixed t1 r0: infra_missing, attempt 1, no score row" in out


def test_show_gives_repository_relative_paths(tmp_path):
    ev = load_evaluate()
    assert ev.show(ev.ROOT / "results" / "eval" / "dev" / "logs" / "x.a1.log") == "results/eval/dev/logs/x.a1.log"
    assert ev.show(Path.home() / "llm-cache") == "~/llm-cache"          # no user name in a tracked file
    assert ev.show("/somewhere/else") == "/somewhere/else"


def test_job_order_is_run_index_then_task_then_system(lab):
    code, _ = lab.run(runs=2)
    assert code == 0
    assert lab.started() == ["single/t1/r0/a1", "fixed/t1/r0/a1", "single/t2/r0/a1", "fixed/t2/r0/a1",
                             "single/t1/r1/a1", "fixed/t1/r1/a1", "single/t2/r1/a1", "fixed/t2/r1/a1"]
    assert [cell(a) for a in lab.attempts()] == [(s, t, i) for i in (0, 1) for t in ("t1", "t2")
                                                 for s in ("single", "fixed")]


def test_only_systems_and_only_tasks_narrow_the_grid(lab):
    code, out = lab.run("--only-systems", "fixed", "--only-tasks", "t2")
    assert code == 0 and lab.started() == ["fixed/t2/r0/a1"]
    session = lab.resolved()["sessions"][0]
    assert session["only_systems"] == ["fixed"] and session["only_tasks"] == ["t2"]
    assert json.loads((lab.out / "summary.json").read_text())["labels"] == ["fixed"]


# ---------------------------------------------------------------------------------------------- reruns

def test_an_infrastructure_ending_appends_no_score_row_and_is_run_again(lab):
    lab.plan({"fixed/t1/r0": ["limit", "complete"]})
    code, out = lab.run()
    assert code == 1 and "attempts this session: complete 3, infra 1" in out and "cells: scored 3, rerun 1" in out
    assert len(lab.rows()) == 3 and ("fixed", "t1", 0) not in {cell(r) for r in lab.rows()}
    [first] = lab.of("fixed", "t1")
    assert first["class"] == "infra" and first["scored"] is True and "hit your limit" in first["error"]
    assert (first["stopped"], first["returncode"], first["end_role"]) == ("error", 1, "implementer")
    assert (lab.out / "scores" / "fixed__t1__r0.a1.json").exists()      # what the run wrote stays on disk

    code, out = lab.run()
    assert code == 0 and "1 runs to do: 0 first attempts, 1 reruns (3 cells already scored)" in out
    [row] = [r for r in lab.rows() if cell(r) == ("fixed", "t1", 0)]
    assert row["attempt"] == 2 and row["failure_class"] == "complete" and row["run_index"] == 0
    assert [(a["attempt"], a["class"], a["session"]) for a in lab.of("fixed", "t1")] == [(1, "infra", 1),
                                                                                         (2, "complete", 2)]
    assert lab.logs("fixed__t1__r0*") == ["fixed__t1__r0.a1.log", "fixed__t1__r0.a2.log"]   # nothing overwritten
    assert "attempt 1: limit" in (lab.out / "logs" / "fixed__t1__r0.a1.log").read_text()
    assert "attempt 2: complete" in (lab.out / "logs" / "fixed__t1__r0.a2.log").read_text()
    assert lab.started()[4:] == ["fixed/t1/r0/a2"]


def test_a_run_that_left_nothing_is_run_again(make_lab):
    lab = make_lab(tasks=("t1",), systems=("single",))
    lab.plan({"single/t1/r0": ["vanish", "killed", "complete"]})
    assert [lab.run()[0] for _ in range(3)] == [1, 1, 0]
    first, second, third = lab.attempts()
    assert (first["class"], first["run_id"]) == ("infra_missing", None)
    # a killed run reports no run id: its folder is found by name and time, and its trace is still read
    assert second["class"] == "infra_missing" and second["returncode"] == -9 and second["calls"] == 4
    assert json.loads((lab.tmp / "runs" / second["run_id"] / "state.json").read_text())["status"] == "running"
    assert third["class"] == "complete" and third["attempt"] == 3 and third["run_id"] != second["run_id"]
    assert [r["attempt"] for r in lab.rows()] == [3]


def test_a_killed_run_is_told_from_an_older_folder_of_the_same_cell(make_lab):
    lab = make_lab(tasks=("t1",), systems=("single",))
    lab.plan({"single/t1/r0": [{"end": "killed", "sleep": 1.2}]})
    # an unscored folder of the same cell that an earlier process left, stamped inside the attempt's time window
    old = lab.tmp / "runs" / f"{datetime.now() + timedelta(seconds=1):%Y%m%d-%H%M%S}-single-t1-r0-0000"
    old.mkdir(parents=True)
    (old / "state.json").write_text(json.dumps({"status": "running"}))
    lab.run()
    [a] = lab.attempts()
    assert a["run_id"] not in (None, old.name) and a["calls"] == 4 and a["class"] == "infra_missing"


def test_a_scored_run_whose_folder_is_gone_is_classified_from_its_row(make_lab):
    lab = make_lab(tasks=("t1",), systems=("single",))
    lab.plan({"single/t1/r0": [{"end": "complete", "lose_folder": True}]})
    code, _ = lab.run()
    [a], [row] = lab.attempts(), lab.rows()
    assert code == 0 and (a["class"], a["stopped"], a["calls"], a["run_id"]) == ("complete", "audit_pass", None, row["run_id"])


def test_a_cell_gets_three_attempts_and_no_more(lab):
    lab.plan({"fixed/t1/r0": ["limit"]})
    codes = [lab.run()[0] for _ in range(3)]
    assert codes == [1, 1, 0]                                   # after the third attempt this command has nothing left
    assert [(a["attempt"], a["class"]) for a in lab.of("fixed", "t1")] == [(1, "infra"), (2, "infra"), (3, "infra")]
    assert lab.logs("fixed__t1__r0*") == [f"fixed__t1__r0.a{n}.log" for n in (1, 2, 3)]
    code, out = lab.run()
    assert code == 0 and "0 runs to do" in out and "exhausted 1" in out
    assert len(lab.started()) == 4 + 2 and ("fixed", "t1", 0) not in {cell(r) for r in lab.rows()}


def test_an_exhausted_cell_runs_again_only_with_retry_exhausted_and_is_stamped(lab):
    # Howie, Dec 4: a limit on retries warns and stamps; an exhausted cell is run again only when that is asked for
    lab.plan({"fixed/t1/r0": ["limit", "limit", "limit", "limit", "complete"]})
    assert [lab.run()[0] for _ in range(3)] == [1, 1, 0]
    code, out = lab.run()                                       # out of attempts: not run again by itself
    assert code == 0 and "0 runs to do" in out and "--retry-exhausted" in out and "WARNING: --retry" not in out
    code, out = lab.run("--retry-exhausted")                    # one more attempt per command, stamped
    assert code == 0 and "1 runs to do: 0 first attempts, 1 reruns" in out
    assert "WARNING: --retry-exhausted: 1 cells that are out of attempts" in out and "cells: scored 3, exhausted 1" in out
    retry = lab.of("fixed", "t1")[-1]
    assert (retry["attempt"], retry["class"], retry["retry_exhausted"]) == (4, "infra", True)
    assert lab.resolved()["sessions"][-1]["retry_exhausted"] == 1
    code, out = lab.run("--retry-exhausted")
    assert code == 0 and "cells: scored 4" in out
    [row] = [r for r in lab.rows() if cell(r) == ("fixed", "t1", 0)]
    assert (row["attempt"], row["retry_exhausted"]) == (5, True) and lab.of("fixed", "t1")[-1]["retry_exhausted"]
    assert not [r for r in lab.rows() + lab.attempts() if r.get("retry_exhausted") and cell(r) != ("fixed", "t1", 0)]
    assert "retry_exhausted" not in lab.resolved()["sessions"][0]
    code, out = lab.run("--retry-exhausted")                    # nothing is exhausted any more
    assert code == 0 and "0 runs to do" in out and "no cell is out of attempts" in out


def test_the_warning_about_cells_out_of_attempts_names_the_flag_that_runs_them(lab):
    # --force runs an exhausted cell again as well: the warning names the flag given, and the cells it runs again
    # are not listed as cells that are not run again (review finding 6)
    lab.plan({"fixed/t1/r0": ["limit", "limit", "limit", "complete"], "single/t2/r0": ["crash"]})
    assert [lab.run()[0] for _ in range(3)] == [1, 1, 0]
    code, out = lab.run("--dry-run")                            # neither flag: listed, and not run again
    assert "cells without a score that are not run again: crash_system 1, exhausted 1" in out and "WARNING" not in out
    code, out = lab.run("--dry-run", "--retry-exhausted")
    assert "WARNING: --retry-exhausted: 1 cells that are out of attempts" in out
    assert "cells without a score that are not run again: crash_system 1\n" in out
    code, out = lab.run("--dry-run", "--force", "--retry-exhausted")
    assert "WARNING: --force and --retry-exhausted: 1 cells that are out of attempts" in out
    code, out = lab.run("--force")
    assert code == 0 and "WARNING: --force: 1 cells that are out of attempts" in out
    assert "--retry-exhausted" not in out.split("WARNING: --force: ")[1].split("\n")[0]
    assert "not run again" not in out                           # --force runs every cell again
    assert (lab.of("fixed", "t1")[-1]["retry_exhausted"], lab.of("fixed", "t1")[-1]["forced"]) == (True, True)


def test_a_heldout_extension_retries_an_exhausted_cell_without_showing_how_many(make_lab):
    lab = make_lab(kind="heldout", tasks=("aki_stage2",))
    lab.manifest()
    assert lab.run()[0] == 0
    lab.plan({"single/aki_stage2/r1": ["limit", "limit", "limit", "complete"]})
    assert [lab.run("--runs", "2")[0] for _ in range(3)] == [1, 1, 0]   # the extension: settled counts only
    code, out = lab.run("--runs", "2", "--retry-exhausted")
    assert code == 0 and "WARNING: --retry-exhausted: cells that are out of attempts" in out
    named = out.replace("--retry-exhausted", "").replace("stamped retry_exhausted", "")   # the flag and the stamp
    assert not [word for word in SHOWN + HIDDEN if word in named]
    assert lab.attempts()[-1]["retry_exhausted"] is True and lab.rows()[-1]["retry_exhausted"] is True


def test_the_last_attempt_is_announced(lab):
    lab.plan({"fixed/t1/r0": ["limit"]})
    outs = [lab.run()[1] for _ in range(3)]
    assert "last attempt" not in outs[0] and "last attempt" not in outs[1]
    assert "1 queued cells are on their last attempt" in outs[2]


NO_REPLY = {"end": "limit", "calls": 0}                 # the provider was down from the first model call on
REPLAY_ONLY = {"end": "limit", "calls": 3, "cached": 3}  # a rerun that replayed its cached calls and got nothing new


def test_attempts_without_a_fresh_model_reply_do_not_use_up_the_cell(make_lab):
    lab = make_lab(tasks=("t1", "t2"), systems=("single",))
    lab.plan({"single/t1/r0": [NO_REPLY, NO_REPLY, NO_REPLY, "complete"],
              "single/t2/r0": [{"end": "limit", "calls": 3}, REPLAY_ONLY, REPLAY_ONLY, REPLAY_ONLY, "complete"]})
    codes = [lab.run()[0] for _ in range(5)]
    assert codes == [2, 2, 2, 1, 0]                     # three resumes while the provider was down cost nothing
    assert [(a["attempt"], a["class"], a["counted"]) for a in lab.of("single", "t1")] == [
        (1, "infra", False), (2, "infra", False), (3, "infra", False), (4, "complete", True)]
    assert [(a["attempt"], a["class"], a["counted"]) for a in lab.of("single", "t2")] == [
        (1, "infra", True), (2, "infra", False), (3, "infra", False), (4, "infra", False), (5, "complete", True)]
    assert sorted((r["task_id"], r["attempt"]) for r in lab.rows()) == [("t1", 4), ("t2", 5)]


def test_an_outage_with_early_resumes_exhausts_no_cell(make_lab):
    lab = make_lab(tasks=("t1", "t2", "t3", "t4"), systems=("single", "fixed"))
    lab.plan({"single/t1/r0": ["complete"], "*": [NO_REPLY]})       # the outage starts after the first cell
    outs = [lab.run(workers=2)]
    lab.plan({"*": [NO_REPLY]})
    outs += [lab.run(workers=2), lab.run(workers=2)]                # two resumes before the provider is back
    lab.plan({})
    outs.append(lab.run(workers=2))
    assert [code for code, _ in outs] == [2, 2, 2, 0]
    cells = [line for _, out in outs for line in out.splitlines() if line.startswith("cells:")]
    assert len(cells) == 4 and not [line for line in cells if "exhausted" in line] and cells[-1] == "cells: scored 8"
    assert len(lab.rows()) == 8
    assert max(a["attempt"] for a in lab.attempts()) == 4 and not [a for a in lab.attempts() if a["class"] == "infra"
                                                                   and a["counted"]]


def test_a_cell_that_never_gets_a_reply_stops_at_the_limit_on_all_attempts(make_lab):
    lab = make_lab(tasks=("t1",), systems=("single",))
    lab.plan({"single/t1/r0": [NO_REPLY]})
    outs = [lab.run() for _ in range(7)]
    assert [code for code, _ in outs] == [1, 1, 1, 1, 1, 0, 0]
    assert len(lab.started()) == 6 == lab.ev.failures.MAX_TOTAL_ATTEMPTS and lab.rows() == []
    assert "1 queued cells are on their last attempt" in outs[5][1] and "last attempt" not in outs[4][1]
    assert "0 runs to do" in outs[6][1] and "cells: exhausted 1" in outs[6][1]
    assert [a["counted"] for a in lab.attempts()] == [False] * 6


def test_a_run_that_left_no_folder_is_not_a_counted_attempt(make_lab):
    lab = make_lab(tasks=("t1",), systems=("single",))
    lab.plan({"single/t1/r0": ["vanish", "vanish", "vanish", "killed", "complete"]})
    assert [lab.run()[0] for _ in range(5)] == [1, 1, 1, 1, 0]
    assert [(a["class"], a["counted"]) for a in lab.attempts()] == [
        ("infra_missing", False)] * 3 + [("infra_missing", True), ("complete", True)]   # the killed run had replies


def test_the_same_error_at_the_same_place_twice_is_a_system_error(lab):
    lab.plan({"single/t1/r0": ["reject"]})
    code, _ = lab.run()                 # single/t1 fails first; the three other cells then get fresh replies
    assert code == 1 and lab.of("single", "t1")[0]["class"] == "infra"
    code, out = lab.run()
    assert code == 0
    [row] = [r for r in lab.rows() if cell(r) == ("single", "t1", 0)]
    assert (row["attempt"], row["failure_class"], row["status"], row["correct"]) == (2, "system_error", "failed", False)
    last = lab.attempts()[-1]
    assert (last["class"], last["repeat_of"], last["attempt"]) == ("system_error", 1, 2)
    assert "0 runs to do" in lab.run()[1] and len(lab.started()) == 5


def test_the_same_crash_at_the_same_place_twice_is_a_system_crash(lab):
    # a crash leaves no score row but a saved state: repeated while the provider worked, it is the system's own
    # failure, and as it has no row it is crash_system (review finding 1/4)
    lab.plan({"single/t1/r0": [{"end": "crash", "error": "RuntimeError: the reply stream ended early",
                                "in_model_call": True}],
              "fixed/t2/r0": [{"end": "crash", "error": "MemoryError"}]})
    code, out = lab.run()               # the other cells get fresh replies in between
    assert code == 1 and [a["class"] for a in lab.of("single", "t1")] == ["infra"]
    assert [a["class"] for a in lab.of("fixed", "t2")] == ["infra_missing"]
    code, out = lab.run()
    assert code == 0 and "crash_system 2" in out
    for label, task in (("single", "t1"), ("fixed", "t2")):
        last = lab.of(label, task)[-1]
        assert (last["class"], last["repeat_of"], last["attempt"], last["scored"]) == ("crash_system", 1, 2, False)
    assert len(lab.rows()) == 2 and {cell(r) for r in lab.rows()} == {("fixed", "t1", 0), ("single", "t2", 0)}
    code, out = lab.run()
    assert code == 0 and "0 runs to do" in out and len(lab.started()) == 6


def test_a_provider_crash_before_any_model_call_returned_is_run_again_not_a_system_crash(lab):
    # no model call returned in either attempt, so they did not end at one role (plan §9): no repeated failure,
    # however equal the two errors are, although the other cells got fresh replies in between (review finding 5)
    step = {"end": "crash", "error": "UnknownApiResponseError: Failed to parse response as JSON", "in_model_call": True,
            "calls": 0}
    lab.plan({"single/t1/r0": [step, step, "complete"]})
    assert [lab.run()[0] for _ in range(3)] == [1, 1, 0]
    assert [(a["class"], a["end_role"], a.get("repeat_of")) for a in lab.of("single", "t1")] == [
        ("infra", None, None), ("infra", None, None), ("complete", "implementer", None)]
    [row] = [r for r in lab.rows() if cell(r) == ("single", "t1", 0)]
    assert (row["attempt"], row["failure_class"]) == (3, "complete")


def test_proof_that_the_provider_worked_can_come_from_the_same_session(lab):
    lab.plan({"single/t2/r0": ["reject"]})
    lab.run("--only-tasks", "t2", "--only-systems", "single")       # the failing cell alone
    assert [a["class"] for a in lab.attempts()] == ["infra"]
    code, _ = lab.run()                 # t1 runs first and gets fresh replies, then single/t2 fails as before
    assert lab.started()[1:] == ["single/t1/r0/a1", "fixed/t1/r0/a1", "single/t2/r0/a2", "fixed/t2/r0/a1"]
    assert [a["class"] for a in lab.of("single", "t2")] == ["infra", "system_error"] and code == 0


@pytest.mark.parametrize("steps", [["limit", "limit"], ["reject", "reject2"]])
def test_a_repeated_outage_or_a_different_error_stays_an_infrastructure_failure(lab, steps):
    lab.plan({"single/t1/r0": steps})
    lab.run()
    code, _ = lab.run()
    assert code == 1 and [a["class"] for a in lab.of("single", "t1")] == ["infra", "infra"]
    assert len(lab.rows()) == 3


def test_the_same_error_twice_without_proof_that_the_provider_worked_stays_infra(make_lab):
    lab = make_lab(tasks=("t1",), systems=("single",))          # no other cell ran in between
    lab.plan({"single/t1/r0": ["reject"]})
    assert [lab.run()[0] for _ in range(3)] == [1, 1, 0]
    assert [a["class"] for a in lab.attempts()] == ["infra", "infra", "infra"] and lab.rows() == []


def test_limit_messages_cached_as_replies_are_set_aside_so_that_the_rerun_asks_again(make_lab):
    lab = make_lab(tasks=("t1", "t2"), systems=("single",))
    lab.plan({"single/t1/r0": ["limit_reply", "complete"]})
    code, out = lab.run()
    [first] = lab.of("single", "t1")
    assert code == 1 and (first["class"], first["limit_replies"], first["cache_entries_set_aside"]) == ("infra", True, 3)
    assert (first["calls"], first["calls_fresh"], first["counted"]) == (3, 0, False)    # no model reply came back
    assert "3 response-cache entries that held a provider limit message were set aside" in out
    cache = lab.tmp / "cache"
    assert not list(cache.glob("*/*.json")) and len(list(cache.glob("*/*.json.limit-reply"))) == 3
    code, out = lab.run()       # with the entries still in the cache, this attempt would replay them and fail again
    assert code == 0 and "set aside" not in out
    assert [(a["attempt"], a["class"]) for a in lab.of("single", "t1")] == [(1, "infra"), (2, "complete")]
    assert "cache_entries_set_aside" not in lab.of("single", "t1")[1] and lab.of("single", "t2")[0]["limit_replies"] is False


def test_a_limit_that_lasts_is_not_turned_into_a_system_error(make_lab):
    lab = make_lab(tasks=("t1", "t2"), systems=("single",))
    lab.plan({"single/t1/r0": ["limit_reply", "limit_reply", "complete"]})
    # t2 gets fresh replies between t1's two attempts, and both end on the same validation error at the same role:
    # the repeat rule would call that a failure of the system, but the rejected replies were limit messages
    assert [lab.run()[0] for _ in range(3)] == [1, 1, 0]
    assert [(a["class"], a["counted"]) for a in lab.of("single", "t1")] == [("infra", False), ("infra", False),
                                                                           ("complete", True)]
    assert sorted((r["task_id"], r["failure_class"], r["attempt"]) for r in lab.rows()) == [
        ("t1", "complete", 3), ("t2", "complete", 1)]


def test_set_aside_limit_replies_renames_only_the_named_cache_entries(tmp_path):
    ev = load_evaluate()
    keys = ["ab" + "0" * 62, "ab" + "1" * 62, "cd" + "2" * 62]
    for key in keys:
        (tmp_path / key[:2]).mkdir(exist_ok=True)
        (tmp_path / key[:2] / f"{key}.json").write_text(key)
    named = [keys[0][:16], keys[2][:16], "ef" + "3" * 14, "*", "ab", "../" + "a" * 13, None]
    assert ev.set_aside_limit_replies(tmp_path, named) == 2
    assert sorted(p.name for p in tmp_path.glob("*/*")) == sorted(
        [f"{keys[0]}.json.limit-reply", f"{keys[1]}.json", f"{keys[2]}.json.limit-reply"])
    assert (tmp_path / "ab" / f"{keys[0]}.json.limit-reply").read_text() == keys[0]     # renamed, not deleted
    assert ev.set_aside_limit_replies(tmp_path, named) == 0                             # nothing left to rename
    assert ev.set_aside_limit_replies(tmp_path / "no-cache", [keys[1][:16]]) == 0


def test_the_real_response_cache_replays_a_limit_message_until_it_is_set_aside(tmp_path):
    """The same on llm.py itself: its client, its cache, and the trace the classifier reads."""
    from pydantic import BaseModel

    from clinforma.eval import failures
    from clinforma.llm import FakeBackend, LLMClient, LLMConfig, LLMValidationError
    from clinforma.trace import Trace

    class Reply(BaseModel):
        code: str

    def attempt(name, replies):
        run_dir, backend = tmp_path / name, FakeBackend(replies)
        client = LLMClient(LLMConfig(provider="fake", model="fake"), backend=backend, trace=Trace(run_dir),
                           cache_root=tmp_path / "cache", retry_delays=(0,))
        try:
            client.structured("planner", "system", "prompt", Reply)
            state = {"status": "done", "stopped": "finish", "error": None}
        except LLMValidationError as e:
            state = {"status": "failed", "stopped": "error", "error": f"{type(e).__name__}: {e}"}
        (run_dir / "state.json").write_text(json.dumps(state))
        return failures.read_run_end(run_dir), backend

    limit = "You've hit your limit · resets 3pm (America/New_York)"
    first, backend = attempt("a1", [limit] * 3)
    # the second retry repeats the first one's prompt, so the run itself replays its second reply from the cache
    assert first.limit_replies and len(backend.calls) == 2 and (first.calls, first.calls_cached, first.calls_fresh) == (3, 1, 0)
    again, backend = attempt("a2", [{"code": "A"}])             # the provider works again ...
    assert again.limit_replies and backend.calls == [] and again.calls_cached == 3      # ... and is never asked
    assert again.limit_reply_keys == first.limit_reply_keys and len(first.limit_reply_keys) == 2
    assert load_evaluate().set_aside_limit_replies(tmp_path / "cache", first.limit_reply_keys) == 2
    third, backend = attempt("a3", [{"code": "A"}])
    assert (third.stopped, len(backend.calls), third.calls_fresh, third.limit_replies) == ("finish", 1, 1, False)


def test_budget_and_validation_endings_keep_their_row_with_the_class(lab):
    lab.plan({"single/t1/r0": ["budget"], "fixed/t1/r0": ["validation"]})
    code, out = lab.run()
    assert code == 0 and "attempts this session: complete 2, budget 1, system_error 1" in out
    by = {cell(r): r for r in lab.rows()}
    assert by[("single", "t1", 0)]["failure_class"] == "budget" and by[("single", "t1", 0)]["returncode"] == 0
    assert by[("fixed", "t1", 0)]["failure_class"] == "system_error" and by[("fixed", "t1", 0)]["returncode"] == 1
    assert by[("fixed", "t1", 0)]["status"] == "failed"
    assert "0 runs to do" in lab.run()[1]                       # a system error is never run again


def test_a_system_crash_is_recorded_once_and_never_run_again(lab):
    lab.plan({"single/t1/r0": ["crash"]})
    code, out = lab.run()
    assert code == 0 and "crash_system 1" in out and "counts as an incorrect run" in out
    [a] = lab.of("single", "t1")
    assert (a["class"], a["scored"], a["error"], a["stopped"]) == ("crash_system", False, "KeyError: 'window'", "crash")
    assert (lab.tmp / "runs" / a["run_id"]).is_dir() and len(lab.rows()) == 3
    code, out = lab.run()
    assert code == 0 and "0 runs to do" in out and len(lab.started()) == 4


def test_a_system_crash_that_quotes_a_status_number_or_a_limit_is_never_run_again(lab):
    # rerun as a provider failure, it would replay its cache and crash the same way until the cell is dropped
    lab.plan({"single/t1/r0": [{"end": "crash", "error": "ValueError: cohort window of 429 days is longer than the record"}],
              "fixed/t1/r0": [{"end": "crash", "error": "RuntimeError: step limit reached"}],
              "single/t2/r0": [{"end": "crash", "error": "RuntimeError: the reply stream ended early (503)",
                                "in_model_call": True}, "complete"]})
    code, out = lab.run()
    assert code == 1 and "crash_system 2" in out
    assert [a["class"] for a in lab.of("single", "t1")] == [a["class"] for a in lab.of("fixed", "t1")] == ["crash_system"]
    assert [a["class"] for a in lab.of("single", "t2")] == ["infra"]        # raised inside the model call: the provider
    code, out = lab.run()
    assert code == 0 and lab.started()[4:] == ["single/t2/r0/a2"]


def test_a_run_that_ended_but_was_not_scored_is_not_run_again(lab):
    lab.plan({"single/t1/r0": ["unscored"]})
    code, out = lab.run()
    assert code == 1 and "unscored 1" in out and lab.of("single", "t1")[0]["class"] == "unscored"
    code, out = lab.run()
    assert code == 1 and "0 runs to do" in out and len(lab.started()) == 4      # it waits for a re-score


def test_a_log_left_by_a_runner_that_died_is_kept_aside(lab):
    (lab.out / "logs").mkdir(parents=True)
    (lab.out / "logs" / "single__t1__r0.a1.log").write_text("left by a killed runner\n")
    lab.run()
    assert lab.logs("single__t1__r0*") == ["single__t1__r0.a1.log", "single__t1__r0.a1.orphan1.log"]
    assert (lab.out / "logs" / "single__t1__r0.a1.orphan1.log").read_text() == "left by a killed runner\n"
    assert "fake run single t1 r0 attempt 1" in (lab.out / "logs" / "single__t1__r0.a1.log").read_text()


def test_a_score_file_left_by_an_orphaned_attempt_is_not_this_attempts_score(make_lab):
    lab = make_lab(tasks=("t1",), systems=("single",))
    stale = lab.out / "scores" / "single__t1__r0.a1.json"       # a runner died before it recorded this attempt
    stale.parent.mkdir(parents=True)
    stale.write_text(json.dumps({"task_id": "t1", "system": "single", "run_id": "gone", "run_index": 0,
                                 "status": "correct", "correct": True, "stopped": "audit_pass"}))
    lab.plan({"single/t1/r0": ["vanish"]})                      # the new attempt 1 leaves nothing at all
    code, _ = lab.run()
    [a] = lab.attempts()
    assert code == 1 and (a["class"], a["scored"], a["run_id"]) == ("infra_missing", False, None)
    assert lab.rows() == [] and not stale.exists()


def test_a_cut_short_last_line_does_not_swallow_the_next_record(lab):
    lab.out.mkdir(parents=True)
    (lab.out / "attempts.jsonl").write_text('{"label": "single", "task_id": "t1", "run_in')     # no newline
    code, _ = lab.run()
    assert code == 0 and len(lab.ev.load_attempts(lab.out)) == 4
    assert lab.ev.load_attempts(lab.tmp / "nowhere") == []


CUT_ROW = '{"task_id": "t2", "system": "fixed", "run_id": "20261206-100000-fixed-t2-r0-ab12", "run_in'


def test_a_cut_last_score_row_is_ignored_and_set_aside_before_the_next_row(lab):
    # a runner stopped while it wrote fixed/t2's row: the row has no attempt record, so the cell is run again
    # (review finding 1/12: every resume, --table and --score-unscored stopped on a traceback)
    lab.plan({"fixed/t2/r0": ["limit", "complete"]})
    assert lab.run()[0] == 1
    with (lab.out / "scores.jsonl").open("a") as f:
        f.write(CUT_ROW)
    code, out = lab.run("--dry-run")                        # read, and left as it is
    assert code == 0 and "1 runs to do: 0 first attempts, 1 reruns (3 cells already scored)" in out
    assert (lab.out / "scores.jsonl").read_text().endswith('"run_in') and "WARNING: line 4 of" not in out
    code, out = lab.run()
    [warning] = [line for line in out.splitlines() if line.startswith("WARNING: line 4 of")]
    assert code == 0 and "scores.jsonl.cut" in warning and "t2" not in warning and "fixed" not in warning
    assert (lab.out / "scores.jsonl.cut").read_text() == CUT_ROW + "\n"
    assert sorted(cell(r) for r in lab.rows()) == [("fixed", "t1", 0), ("fixed", "t2", 0), ("single", "t1", 0),
                                                   ("single", "t2", 0)]
    assert lab.resolved()["sessions"][-1]["scores_line_set_aside"] == 4
    assert lab.run("--table", str(lab.out))[0] == 0


def test_table_and_score_unscored_read_past_a_cut_last_row(lab):
    lab.plan({"single/t1/r0": ["unscored"]})
    lab.run()
    with (lab.out / "scores.jsonl").open("a") as f:
        f.write(CUT_ROW)
    code = lab.ev.main(["--table", str(lab.out)])
    captured = lab.capsys.readouterr()
    assert code == 0 and "| single |" in captured.out and "line 4" in captured.err and "run_in" not in captured.err
    assert (lab.out / "scores.jsonl").read_text().endswith('"run_in')       # the table appends nothing
    code, out = lab.score()
    assert code == 0 and "scored from the saved state: 1" in out and "WARNING: line 4 of" in out
    assert len(lab.rows()) == 4 and lab.resolved()["scored_later"][0]["scores_line_set_aside"] == 4


def test_a_run_that_cannot_be_started_is_an_attempt_without_a_run(make_lab):
    lab = make_lab(tasks=("t1",), systems=("single",))
    lab.monkeypatch.setattr(lab.ev, "command", lambda job, cfg, score_out: [str(lab.tmp / "no-such-python"), "-m", "x"])
    code, out = lab.run()
    assert code == 1
    [a] = lab.attempts()
    assert (a["class"], a["returncode"], a["run_id"], a["scored"]) == ("infra_missing", None, None, False)
    assert "could not be started: FileNotFoundError" in (lab.out / "logs" / "single__t1__r0.a1.log").read_text()


def test_an_attempt_that_cannot_be_recorded_is_reported_and_run_again(lab):
    real = lab.ev._append
    lab.monkeypatch.setattr(lab.ev, "_append", lambda path, rec: (_ for _ in ()).throw(OSError(28, "No space left"))
                            if path.name == "attempts.jsonl" and rec["task_id"] == "t2" else real(path, rec))
    code, out = lab.run()
    assert code == 1 and "2 attempts could not be recorded" in out and "No space left" in out
    assert sorted(cell(a) for a in lab.attempts()) == [("fixed", "t1", 0), ("single", "t1", 0)]
    assert lab.resolved()["sessions"][0]["stop"] == "runner_error"
    lab.monkeypatch.setattr(lab.ev, "_append", real)
    code, out = lab.run()                   # their rows were written before the records: the cells are settled
    assert code == 0 and "0 runs to do" in out and len(lab.rows()) == 4


# ---------------------------------------------------------------------------------------------- stopping

def test_two_infrastructure_endings_in_a_row_stop_the_batch_with_exit_code_2(make_lab):
    lab = make_lab(tasks=("t1", "t2", "t3"), systems=("single",))
    lab.plan({"single/t1/r0": ["limit", "complete"], "single/t2/r0": ["vanish", "complete"]})
    code, out = lab.run()
    assert code == 2
    assert "provider looks unavailable" in out and "python scripts/preflight.py" in out
    assert f"{lab.out}/attempts.jsonl" in out
    assert lab.started() == ["single/t1/r0/a1", "single/t2/r0/a1"]          # t3 never started
    assert lab.rows() == [] and [a["class"] for a in lab.attempts()] == ["infra", "infra_missing"]
    session = lab.resolved()["sessions"][0]
    assert session["stop"] == "provider_unavailable" and session["exit_code"] == 2

    code, out = lab.run()                                                    # later, the same command resumes
    assert code == 0 and "3 runs to do: 1 first attempts, 2 reruns (0 cells already scored)" in out
    assert sorted((a["task_id"], a["attempt"], a["class"]) for a in lab.attempts()) == [
        ("t1", 1, "infra"), ("t1", 2, "complete"), ("t2", 1, "infra_missing"), ("t2", 2, "complete"),
        ("t3", 1, "complete")]


def test_infrastructure_endings_that_are_not_in_a_row_do_not_stop_the_batch(make_lab):
    lab = make_lab(tasks=("t1", "t2", "t3"), systems=("single",))
    lab.plan({"single/t1/r0": ["limit"], "single/t3/r0": ["limit"]})
    code, out = lab.run()
    assert code == 1 and "provider looks unavailable" not in out and len(lab.started()) == 3
    assert lab.resolved()["sessions"][0]["stop"] is None


def test_the_breaker_counts_endings_in_completion_order_across_workers(make_lab):
    lab = make_lab(tasks=("t1", "t2", "t3", "t4"), systems=("single",))
    lab.plan({"single/t1/r0": ["limit"], "single/t2/r0": [{"end": "complete", "sleep": 1.5}],
              "single/t3/r0": ["vanish"]})
    code, out = lab.run(workers=2)
    assert code == 2
    # t1 and t3 ended one after the other while t2 was running; t2 was allowed to finish, t4 never started
    assert [a["task_id"] for a in lab.attempts()] == ["t1", "t3", "t2"]
    assert "single/t4/r0/a1" not in lab.started() and [r["task_id"] for r in lab.rows()] == ["t2"]


def test_max_usd_stops_the_batch(make_lab):
    lab = make_lab(tasks=("t1", "t2", "t3"), systems=("single",))
    lab.plan({"single/t1/r0": ["spend_cap"]})
    code, out = lab.run()
    assert code == 1 and "MAX_USD reached" in out and "provider looks unavailable" not in out
    assert lab.started() == ["single/t1/r0/a1"] and lab.attempts()[0]["class"] == "infra"
    assert lab.resolved()["sessions"][0]["stop"] == "max_usd"


def wait_that_interrupts(lab, times: int):
    """Stand-in for ``concurrent.futures.wait``: Ctrl-C arrives ``times`` times once the first run has started."""
    real, left = lab.ev.wait, [times]

    def fake(futures, *args, **kwargs):
        if left[0]:
            deadline = time.time() + 20
            while not lab.started() and time.time() < deadline:
                time.sleep(0.01)
            left[0] -= 1
            raise KeyboardInterrupt
        return real(futures, *args, **kwargs)
    lab.monkeypatch.setattr(lab.ev, "wait", fake)


def test_ctrl_c_starts_no_new_runs_and_lets_the_running_one_finish(make_lab):
    lab = make_lab(tasks=("t1", "t2", "t3"), systems=("single",))
    lab.plan({"single/t1/r0": [{"end": "complete", "sleep": 0.5}]})
    wait_that_interrupts(lab, 1)
    code, out = lab.run()
    assert code == 1 and "interrupted" in out
    assert lab.started() == ["single/t1/r0/a1"] and [a["class"] for a in lab.attempts()] == ["complete"]
    assert lab.resolved()["sessions"][0]["stop"] == "interrupted"
    assert lab.run()[0] == 0 and len(lab.rows()) == 3


def test_a_second_ctrl_c_stops_the_running_run_and_that_attempt_does_not_count(make_lab):
    lab = make_lab(tasks=("t1", "t2"), systems=("single",))
    lab.plan({"single/t1/r0": [{"end": "complete", "sleep": 60}, "complete"]})
    wait_that_interrupts(lab, 2)
    t0 = time.time()
    code, out = lab.run()
    assert code == 1 and time.time() - t0 < 30
    [a] = lab.attempts()
    assert (a["class"], a["interrupted"], a["returncode"], a["scored"]) == ("infra_missing", True, -15, False)
    assert a["counted"] is False
    code, out = lab.run()                                       # no Ctrl-C this time
    assert code == 0 and "2 runs to do: 1 first attempts, 1 reruns" in out
    assert [(a["attempt"], a["class"]) for a in lab.of("single", "t1")] == [(1, "infra_missing"), (2, "complete")]


def test_an_attempt_interrupted_from_the_keyboard_does_not_use_up_an_attempt(lab):
    lab.plan({"fixed/t1/r0": ["sigint", "sigint", "sigint", "limit", "limit", "limit", "complete"]})
    codes = [lab.run()[0] for _ in range(7)]
    mine = lab.of("fixed", "t1")
    assert [(a["attempt"], a["class"], a.get("interrupted", False)) for a in mine] == [
        (1, "infra_missing", True), (2, "infra_missing", True), (3, "infra_missing", True),
        (4, "infra", False), (5, "infra", False), (6, "infra", False)]
    assert mine[0]["returncode"] == -2
    assert codes == [1, 1, 1, 1, 1, 0, 0] and len(lab.started()) == 4 + 5       # three counted attempts, then none


def test_interrupted_attempts_do_not_trip_the_breaker(make_lab):
    lab = make_lab(tasks=("t1", "t2", "t3"), systems=("single",))
    lab.plan({"single/t1/r0": ["sigint"], "single/t2/r0": ["sigint"]})
    code, out = lab.run()
    assert code == 1 and "provider looks unavailable" not in out and len(lab.started()) == 3


# ---------------------------------------------------------------------------------------------- one runner per folder

def test_a_second_runner_on_the_same_batch_folder_is_refused(lab):
    assert lab.run()[0] == 0 and not (lab.out / ".runner.lock").exists()    # a session leaves no lock file behind
    other = os.open(lab.out / ".runner.lock", os.O_RDWR | os.O_CREAT)       # another runner is at work
    fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        code, out = lab.run("--runs", "2")
        assert code == 3 and "another runner is working on" in out and "runs to do" not in out
        assert len(lab.started()) == 4 and len(lab.resolved()["sessions"]) == 1
        code, out = lab.run("--runs", "2", "--dry-run")                     # looking is allowed
        assert code == 0 and "4 runs to do" in out
    finally:
        os.close(other)
    code, out = lab.run("--runs", "2")
    assert code == 0 and len(lab.rows()) == 8 and not (lab.out / ".runner.lock").exists()


def test_the_runs_hold_the_lock_of_their_batch_folder(lab):
    real, seen = subprocess.Popen, []

    def popen(cmd, **kwargs):
        if any(str(part).endswith("fake_run.py") for part in cmd):      # a run, not git or the claude CLI
            [fd] = kwargs["pass_fds"]                   # the run inherits the lock's descriptor
            seen.append((os.fstat(fd).st_ino == (lab.out / ".runner.lock").stat().st_ino,
                         lab.ev.BatchLock(lab.out).acquire()))  # ... and nobody else gets the lock meanwhile
        return real(cmd, **kwargs)
    lab.monkeypatch.setattr(lab.ev.subprocess, "Popen", popen)
    assert lab.run()[0] == 0 and seen == [(True, False)] * 4


def test_the_batch_lock_lasts_while_a_run_that_inherited_it_is_alive(tmp_path):
    ev = load_evaluate()
    lock = ev.BatchLock(tmp_path)
    assert lock.acquire() and not ev.BatchLock(tmp_path).acquire()
    run = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], pass_fds=(lock.fd,))
    os.close(lock.fd)                   # the runner is killed: its descriptor closes, nothing is cleaned up
    try:
        assert not ev.BatchLock(tmp_path).acquire()             # its run goes on, and with it the lock
    finally:
        run.kill()
        run.wait()
    again = ev.BatchLock(tmp_path)
    assert again.acquire() and (tmp_path / ".runner.lock").exists()
    again.release()
    assert again.fd is None and not (tmp_path / ".runner.lock").exists()
    again.release()                                             # releasing twice is harmless
    assert ev.BatchLock(tmp_path / "no-such-folder").acquire() is False


def test_a_lock_file_that_its_holder_removed_is_not_the_lock(tmp_path):
    ev = load_evaluate()
    first = ev.BatchLock(tmp_path)
    assert first.acquire()
    late = os.open(tmp_path / ".runner.lock", os.O_RDWR)        # a runner that opened the file just before ...
    first.release()                                             # ... its holder removed it and let go
    fcntl.flock(late, fcntl.LOCK_EX | fcntl.LOCK_NB)            # a lock on a file that is no longer in the folder
    try:
        second = ev.BatchLock(tmp_path)
        assert second.acquire() and os.fstat(second.fd).st_ino == (tmp_path / ".runner.lock").stat().st_ino
        assert os.fstat(second.fd).st_ino != os.fstat(late).st_ino
        second.release()
    finally:
        os.close(late)


def test_a_runner_that_opened_the_lock_file_before_its_holder_removed_it_locks_the_new_file(tmp_path, monkeypatch):
    ev = load_evaluate()
    first = ev.BatchLock(tmp_path)
    assert first.acquire()
    real, asked = fcntl.flock, []

    def flock_after_the_holder_left(fd, operation):
        if not asked:                   # the second runner has opened the file; only now its holder removes it
            first.release()
        asked.append(fd)
        return real(fd, operation)
    monkeypatch.setattr(ev.fcntl, "flock", flock_after_the_holder_left)
    second = ev.BatchLock(tmp_path)
    assert second.acquire() and len(asked) == 2                 # the lock on the removed file was given up
    monkeypatch.undo()
    assert os.fstat(second.fd).st_ino == (tmp_path / ".runner.lock").stat().st_ino
    assert not ev.BatchLock(tmp_path).acquire()                 # so a third runner finds the folder locked
    second.release()


def test_a_new_batch_that_another_runner_started_meanwhile_is_refused(lab):
    real = lab.ev.plan_jobs

    def plan_then_lose_the_race(*args, **kwargs):
        planned = real(*args, **kwargs)
        lab.out.mkdir(parents=True, exist_ok=True)      # another runner starts and ends between plan and lock
        (lab.out / "attempts.jsonl").write_text(json.dumps(record("single", "t1", 0, 1, "complete")) + "\n")
        return planned
    lab.monkeypatch.setattr(lab.ev, "plan_jobs", plan_then_lose_the_race)
    code, out = lab.run()
    assert code == 3 and "another runner" in out and lab.started() == []
    assert not (lab.out / "config.resolved.yaml").exists() and not (lab.out / ".runner.lock").exists()


# ---------------------------------------------------------------------------------------------- --force, --dry-run

def test_force_runs_scored_cells_of_a_development_batch_again(lab):
    lab.run()
    code, out = lab.run("--force")
    assert code == 0 and "4 runs to do" in out
    assert sorted(r["attempt"] for r in lab.rows()) == [1, 1, 1, 1, 2, 2, 2, 2]
    assert len(lab.logs()) == 8 and all(a.get("forced") for a in lab.attempts()[4:])
    assert [r.get("forced") for r in lab.rows()] == [None] * 4 + [True] * 4     # a row carries its attempt's stamp
    assert "0 runs to do" in lab.run()[1]


def test_force_on_a_heldout_batch_warns_and_stamps_what_it_runs(make_lab):
    # Howie, Dec 4: a process rule warns and stamps instead of refusing; the formal run's rows stay in the file
    lab = make_lab(kind="heldout", tasks=("aki_stage2",))
    lab.manifest()
    assert lab.run()[0] == 0
    code, out = lab.run("--force")
    assert code == 0 and "WARNING: --force on a held-out batch" in out and "2 runs to do: 0 first attempts, 2 reruns" in out
    assert not [word for word in HIDDEN if word in out]
    assert [a.get("forced") for a in lab.attempts()] == [None, None, True, True]
    assert [(r["attempt"], r.get("forced")) for r in lab.rows()] == [(1, None), (1, None), (2, True), (2, True)]
    assert lab.resolved()["sessions"][-1]["force"] is True and "force" not in lab.resolved()["sessions"][0]
    assert "0 runs to do" in lab.run()[1]


def test_dry_run_lists_the_jobs_of_a_development_batch_and_writes_nothing(lab):
    code, out = lab.run("--dry-run")
    assert code == 0 and "4 runs to do" in out and "  single t1 r0\n" in out and "  fixed t2 r0\n" in out
    assert lab.started() == [] and not lab.out.exists()
    lab.plan({"fixed/t1/r0": ["limit"]})
    lab.run()
    before = sorted(p.name for p in lab.out.rglob("*"))
    code, out = lab.run("--dry-run")
    assert code == 0 and "1 runs to do: 0 first attempts, 1 reruns" in out and "  fixed t1 r0 (attempt 2)\n" in out
    assert sorted(p.name for p in lab.out.rglob("*")) == before and len(lab.resolved()["sessions"]) == 1


def test_dry_run_of_a_heldout_batch_shows_counts_and_the_checks_only(make_lab):
    lab = make_lab(kind="heldout", tasks=("aki_stage2", "sepsis_onset"))
    digest = lab.manifest()
    code, out = lab.run("--dry-run")
    assert code == 0 and "4 runs to do: 4 first attempts, 0 reruns" in out and digest[:12] in out
    assert "aki_stage2" not in out and "sepsis_onset" not in out and not lab.out.exists() and lab.started() == []
    (lab.tasks / "aki_stage2" / "request.md").write_text("edited after the freeze\n")
    code, out = lab.run("--dry-run")
    assert code == 3 and "1 changed, 0 missing, 0 unlisted" in out and "aki_stage2" not in out


# ---------------------------------------------------------------------------------------------- held-out batches

HIDDEN = ("aki_stage2", "sepsis_onset", "hit your limit", "Predict")


def test_a_heldout_batch_prints_counts_only_and_records_where_it_came_from(make_lab):
    lab = make_lab(kind="heldout", tasks=("aki_stage2", "sepsis_onset"))
    digest = lab.manifest()
    lab.plan({"fixed/aki_stage2/r0": ["limit", "complete"]})
    code, out = lab.run()
    assert code == 1
    assert not [word for word in HIDDEN if word in out]
    # no demo-based report from the first session on (analysis plan §3): counts, and the way to the full data
    assert "[4/4] complete 3, infra 1" in out and "attempts this session: complete 3, infra 1" in out
    assert "cells: scored 3, rerun 1" in out and "| System" not in out
    assert not (lab.out / "table.md").exists() and not (lab.out / "summary.json").exists()
    assert "No report is built or printed for a held-out batch" in out and "fullscore export" in out
    session = lab.resolved()["sessions"][0]
    assert session["heldout"] is True and session["manifest_sha256"] == digest
    assert session["frozen_paths_unchanged"] is True and session["kit_unchanged_since_heldout_freeze"] is True
    assert session["frozen_paths_changed"] == session["kit_paths_changed"] == session["tags_not_found"] == []
    assert "provenance_warnings" not in session
    assert session["checks_at_end"] == "same" and "WARNING" not in out
    code, out = lab.run()
    assert code == 0 and not [word for word in HIDDEN if word in out]
    assert len(lab.rows()) == 4 and lab.resolved()["sessions"][1]["manifest_sha256"] == digest


@pytest.mark.parametrize("breakage, words", [
    ("manifest", "1 changed, 0 missing, 0 unlisted"),
    ("no_manifest", "no MANIFEST.sha256"),
])
def test_a_heldout_batch_is_refused_when_its_task_folder_does_not_match_its_manifest(make_lab, breakage, words):
    lab = make_lab(kind="heldout", tasks=("aki_stage2",))
    lab.manifest()
    if breakage == "manifest":
        (lab.tasks / "aki_stage2" / "request.md").write_text("edited after the freeze\n")
    else:
        (lab.tasks / "MANIFEST.sha256").unlink()
    code, out = lab.run()
    assert code == 3 and "held-out batch refused" in out and words in out
    assert lab.started() == [] and not lab.out.exists() and "aki_stage2" not in out


NAMES = [f"src/clinforma/agents/a{i}.py" for i in range(7)]


@pytest.mark.parametrize("breakage, words, key, names_key", [
    ("frozen", "the systems' code differs from the system-freeze tag in: " + ", ".join(NAMES[:5]) + " and 2 more",
     "frozen_paths_unchanged", "frozen_paths_changed"),
    ("kit", "the task-authoring kit differs from the heldout-freeze tag in: " + ", ".join(NAMES[:5]) + " and 2 more",
     "kit_unchanged_since_heldout_freeze", "kit_paths_changed"),
    # a tag that does not exist yet is not found, which is no failed check (review finding 4)
    ("no_tag", "git tag heldout-freeze not found (not created yet, or not fetched): the task-authoring kit is not "
     "compared with it", "kit_unchanged_since_heldout_freeze", "kit_paths_changed"),
    ("git_fails", "git tag heldout-freeze: git did not run: FileNotFoundError", "kit_unchanged_since_heldout_freeze",
     "kit_paths_changed"),
])
def test_a_heldout_batch_whose_code_or_kit_differs_runs_with_a_loud_warning(make_lab, monkeypatch, breakage, words,
                                                                             key, names_key):
    # a process rule warns and stamps instead of refusing (Howie, Dec 4): the session records what differs
    lab = make_lab(kind="heldout", tasks=("aki_stage2",))
    lab.manifest()
    monkeypatch.setattr(lab.ev.provenance, "changed_paths", lambda rev, paths: NAMES)
    if breakage == "frozen":
        lab.checks(frozen=False, kit=True)
    elif breakage == "kit":
        lab.checks(frozen=True, kit=False)
    elif breakage == "no_tag":
        lab.checks(frozen=True, kit=provenance.TagNotFound("git tag heldout-freeze not found"))
    else:
        lab.checks(frozen=True, kit=ValueError("git did not run: FileNotFoundError"))
    code, out = lab.run("--dry-run")
    assert code == 0 and f"WARNING: held-out batch: {words}" in out and not lab.out.exists()
    assert "The batch would run all the same; nothing is recorded." in out and "records it" not in out
    code, out = lab.run()
    assert code == 0 and f"WARNING: held-out batch: {words}" in out
    assert "The batch runs all the same: the session entry of config.resolved.yaml records it" in out
    assert len(lab.rows()) == 2 and "aki_stage2" not in out
    code, out = lab.run()                                       # nothing is left to run: no session entry
    assert code == 0 and "This command goes on all the same; nothing is recorded." in out
    assert len(lab.resolved()["sessions"]) == 1
    verified = next(line for line in out.splitlines() if line.startswith("held-out batch: task manifest verified"))
    assert ("unchanged since heldout-freeze" in verified) is (breakage == "frozen")
    assert ("unchanged since system-freeze" in verified) is (breakage != "frozen")
    assert ("authoring kit not compared: tag heldout-freeze not found" in verified) is (breakage == "no_tag")
    session, unknown = lab.resolved()["sessions"][0], breakage in ("no_tag", "git_fails")
    assert session[key] is (None if unknown else False)
    assert session[names_key] == (None if unknown else NAMES)
    assert session["tags_not_found"] == (["heldout-freeze"] if breakage == "no_tag" else [])
    assert session["provenance_warnings"] == [words] and session["checks_at_end"] == "same"


def test_the_real_checks_run_when_nothing_replaces_them(make_lab, monkeypatch):
    lab = make_lab(kind="heldout", tasks=("aki_stage2",))
    lab.manifest()
    calls = []
    monkeypatch.setattr(lab.ev.provenance, "frozen_paths_unchanged", lambda tag: calls.append(("frozen", tag)) or True)
    monkeypatch.setattr(lab.ev.provenance, "kit_unchanged_since", lambda rev: calls.append(("kit", rev)) or True)
    assert lab.run("--dry-run")[0] == 0
    assert calls == [("frozen", "system-freeze"), ("kit", "heldout-freeze")]


def test_a_heldout_batch_does_not_continue_on_a_changed_task_set(make_lab):
    lab = make_lab(kind="heldout", tasks=("aki_stage2",))
    lab.manifest()
    lab.plan({"fixed/aki_stage2/r0": ["limit", "complete"]})
    assert lab.run()[0] == 1
    (lab.tasks / "aki_stage2" / "request.md").write_text("a reference fix after the freeze\n")
    lab.manifest()                                              # a new, valid manifest: the folder verifies again
    code, out = lab.run()
    assert code == 3 and "task set changed" in out and len(lab.started()) == 2 and len(lab.resolved()["sessions"]) == 1


def test_a_heldout_batch_folder_is_not_continued_with_another_task_set(make_lab):
    lab = make_lab(kind="heldout", tasks=("aki_stage2", "sepsis_onset"))
    lab.manifest()
    assert lab.run()[0] == 0
    dev = lab.tmp / "tasks" / "dev"             # the operator repeats the command and forgets --task-set heldout
    for t in ("d1", "d2"):
        (dev / t).mkdir(parents=True)
        (dev / t / "request.md").write_text("a development task\n")
    names = ("scores.jsonl", "attempts.jsonl", "config.resolved.yaml")
    kept = {n: (lab.out / n).read_bytes() for n in names}
    for argv in ((), ("--force",), ("--dry-run",)):
        code, out = lab.run(*argv, task_set=str(dev))
        assert code == 3 and "holds a held-out batch" in out and "runs to do" not in out
        assert not [word for word in HIDDEN if word in out]
    assert len(lab.started()) == 4 and {n: (lab.out / n).read_bytes() for n in names} == kept
    assert not (lab.out / "table.md").exists()
    (lab.out / "config.resolved.yaml").unlink()                 # the rows alone still say what the folder holds
    assert lab.run(task_set=str(dev))[0] == 3 and len(lab.started()) == 4


def test_batch_is_heldout_reads_the_config_the_sessions_and_the_rows():
    ev = load_evaluate()
    assert not ev.batch_is_heldout({}, [])
    assert not ev.batch_is_heldout({"task_set": "dev", "sessions": [{"heldout": False}]}, [{"task_set": "dev"}, {}])
    assert ev.batch_is_heldout({"task_set": "heldout"}, [])
    assert ev.batch_is_heldout({"task_set": "/somewhere/heldout/batch2"}, [])
    assert ev.batch_is_heldout({"task_set": "eval/tasks/formal", "sessions": [{"heldout": False}, {"heldout": True}]}, [])
    assert ev.batch_is_heldout({}, [{"task_set": "dev"}, {"task_set": "eval/tasks/heldout"}])


def test_a_heldout_batch_checks_its_provenance_again_at_the_end(make_lab, monkeypatch):
    lab = make_lab(kind="heldout", tasks=("aki_stage2",), systems=("single",))
    lab.manifest()
    answers = iter([True, False])                               # a frozen file is edited while the batch runs
    monkeypatch.setattr(lab.ev.provenance, "frozen_paths_unchanged", lambda tag: next(answers))
    monkeypatch.setattr(lab.ev.provenance, "changed_paths", lambda rev, paths: ["src/clinforma/run.py"])
    code, out = lab.run()
    assert code == 0 and "WARNING: the provenance checks" in out and "system-freeze tag in: src/clinforma/run.py" in out
    at_end = lab.resolved()["sessions"][0]["checks_at_end"]
    assert at_end["frozen_paths_unchanged"] is False and len(at_end["problems"]) == 1
    assert at_end["frozen_paths_changed"] == ["src/clinforma/run.py"]
    assert lab.resolved()["sessions"][0]["frozen_paths_unchanged"] is True


def test_a_heldout_batch_notes_an_unpinned_cli_and_a_used_cache(make_lab, monkeypatch):
    lab = make_lab(kind="heldout", tasks=("aki_stage2",), systems=("single",))
    lab.manifest()
    monkeypatch.delenv("DISABLE_AUTOUPDATER")
    monkeypatch.setattr(lab.ev.provenance, "git_state", lambda: {"commit": "c" * 40, "dirty": True})
    (lab.tmp / "cache" / "ab").mkdir(parents=True)
    (lab.tmp / "cache" / "ab" / "abcd.json").write_text("{}")
    code, out = lab.run()
    assert code == 0 and "DISABLE_AUTOUPDATER" in out and "1 entries" in out and "tracked files are modified" in out
    assert "response cache is not empty" in out
    session = lab.resolved()["sessions"][0]
    assert (session["cache_entries_start"], session["git_commit"], session["git_dirty"]) == (1, "c" * 40, True)


# ---------------------------------------------------------------------------------------------- cells and the table

ZERO = {"planned": 0, "scored": 0, "system_error": 0, "system_error_correct": 0, "rows_from_reruns": 0,
        "crash_system": 0, "exhausted": 0, "unscored": 0, "rerun": 0, "new": 0, "waiting": 0}


def summary_of(lab, name="b") -> dict:
    return json.loads((lab.tmp / "results" / name / "summary.json").read_text())


def test_the_report_says_which_planned_cells_the_table_does_not_count(lab):
    # single/t2 dies in system code: no score row. fixed/t1 ends on a validation failure after a config that scores
    # correct: a system_error row with correct true. Under the analysis plan (§9) both are incorrect runs, and the
    # table counts them so (report.py).
    lab.plan({"single/t2/r0": ["crash"], "fixed/t1/r0": [{"end": "validation", "status": "correct"}]})
    code, out = lab.run()
    assert code == 0 and "| single | 2 | 1/2 = 50%" in out and "| fixed | 2 | 1/2 = 50%" in out
    summary = summary_of(lab)
    assert set(summary) == {"preview", "labels", "systems", "paired", "cells"} and summary["systems"]["fixed"]["n_runs"] == 2
    assert summary["cells"] == {"runs": 1, "tasks": 2, "rows_not_planned": 0, "labels": {
        "single": {**ZERO, "planned": 2, "scored": 1, "crash_system": 1},
        "fixed": {**ZERO, "planned": 2, "scored": 2, "system_error": 1, "system_error_correct": 1}}}
    missing = "WARNING: cells without a score row: 1 of 4 planned (single: crash_system 1)."
    wrong = "WARNING: system_error rows that are scored correct: 1 (fixed 1)."
    table = (lab.out / "table.md").read_text()
    for line in (missing, wrong):
        assert line in out and line in table
    assert table.index("### Per task") < table.index(missing) < table.index(wrong) and "Note: score rows from a rerun" not in out
    # the lines say what the table does with them (plan §9, report.py), and never the opposite
    assert "The table counts a crash_system cell as a failed run" in table
    assert "the table counts these rows as failed" in table
    assert "counts score rows only" not in table and "counts these rows as correct" not in table

    (lab.out / "summary.json").unlink()                         # --table writes the same block and the same lines
    assert lab.ev.main(["--table", str(lab.out)]) == 0
    assert summary_of(lab) == summary and (lab.out / "table.md").read_text() == table
    assert missing in lab.capsys.readouterr().out


def test_a_batch_with_every_cell_scored_at_the_first_attempt_adds_no_line(lab):
    code, out = lab.run()
    assert code == 0 and "WARNING" not in out and "Note:" not in out
    assert summary_of(lab)["cells"]["labels"] == {label: {**ZERO, "planned": 2, "scored": 2} for label in ("single", "fixed")}
    last = "| t2 | correct (q 1, rec 100%, 10k) | correct (q 1, rec 100%, 10k) |"
    assert (lab.out / "table.md").read_text().rstrip().endswith(last)       # the per-task matrix, and nothing after it


def test_rows_of_reruns_are_counted_next_to_the_time_columns(lab):
    lab.plan({"fixed/t1/r0": ["limit", "complete"], "fixed/t2/r0": ["limit", "complete"]})
    code, out = lab.run()
    assert code == 1 and "WARNING: cells without a score row: 2 of 4 planned (fixed: rerun 2)." in out
    code, out = lab.run()
    note = "Note: score rows from a rerun (attempt > 1): 2 (fixed 2)."
    assert code == 0 and note in out and "Time p50 / p90" in out.split(note)[1] and "WARNING" not in out
    assert note in (lab.out / "table.md").read_text()
    assert summary_of(lab)["cells"]["labels"]["fixed"] == {**ZERO, "planned": 2, "scored": 2, "rows_from_reruns": 2}


def test_the_cells_cover_the_whole_grid_of_the_batch(make_lab):
    lab = make_lab(systems=("adaptive",))
    lab.plan({"adaptive/t1/r1": ["limit", "complete"]})
    code, out = lab.run("--only-tasks", "t2", "--runs", "2")    # one task of two: the other cells are planned too
    assert code == 0 and "cells: scored 2" in out
    assert "WARNING: cells without a score row: 2 of 4 planned (adaptive: new 2)." in out
    assert summary_of(lab)["cells"] == {"runs": 2, "tasks": 2, "rows_not_planned": 0,
                                        "labels": {"adaptive": {**ZERO, "planned": 4, "scored": 2, "new": 2}}}
    code, out = lab.run()                                       # the config's one run: the batch still has two
    assert code == 1 and summary_of(lab)["cells"]["runs"] == 2
    assert "WARNING: cells without a score row: 1 of 4 planned (adaptive: rerun 1)." in out

    ablation = {"name": "b-ablation", "after": "b", "runs": 2,
                "systems": [{"label": "adaptive-no-answers", "system": "adaptive", "user": "no-answers"}]}
    code, out = lab.run(**ablation)                             # t1 r1 of the formal batch has not run yet
    assert code == 0 and "WARNING: cells without a score row: 1 of 4 planned (adaptive-no-answers: waiting 1)." in out
    assert summary_of(lab, "b-ablation")["cells"]["labels"]["adaptive-no-answers"] == {**ZERO, "planned": 4, "scored": 3,
                                                                                       "waiting": 1}


def test_the_cell_lines_of_a_heldout_batch_hold_counts_only(make_lab):
    lab = make_lab(kind="heldout", tasks=("aki_stage2", "sepsis_onset"))
    lab.manifest()
    lab.plan({"single/sepsis_onset/r0": ["crash"], "fixed/aki_stage2/r0": ["unscored"]})
    code, out = lab.run()
    line = "WARNING: cells without a score row: 2 of 4 planned (single: crash_system 1; fixed: unscored 1)."
    assert code == 1 and line not in out and not (lab.out / "table.md").exists()     # a session shows counts only
    assert lab.ev.main(["--table", str(lab.out)]) == 3          # demo-based rows of a held-out batch: refused
    assert "fullscore export" in lab.capsys.readouterr().out and not (lab.out / "table.md").exists()
    assert lab.ev.main(["--table", str(lab.out), "--demo-preview"]) == 0   # the task folder is read for the grid
    again, table = lab.capsys.readouterr().out, (lab.out / "table.md").read_text()
    assert line in again and line in table and table.startswith(fulldata.PREVIEW_STAMP)
    assert again.startswith(fulldata.PREVIEW_STAMP)
    assert not [word for word in HIDDEN if word in again + table + (lab.out / "summary.json").read_text()]


def test_table_without_a_grid_says_that_missing_cells_are_not_counted(tmp_path, capsys):
    ev = load_evaluate()
    rows = [json.loads(line) for line in
            (REPO_ROOT / "results" / "eval" / "dev-m8f" / "scores.jsonl").read_text().splitlines()[:6]]
    (tmp_path / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    real = ev.write_report
    ev.write_report = lambda *a, **k: real(*a, **{**k, "figures": False})
    assert ev.main(["--table", str(tmp_path)]) == 0             # no config.resolved.yaml: what was planned is unknown
    note = "Note: the planned grid of this folder is not known"
    assert note in capsys.readouterr().out and note in (tmp_path / "table.md").read_text()
    assert "cells" not in json.loads((tmp_path / "summary.json").read_text())
    (tmp_path / "config.resolved.yaml").write_text(yaml.safe_dump({"name": "x", "task_set": str(tmp_path / "gone"),
                                                                   "runs": 1, "systems": ["single"]}))
    assert ev.main(["--table", str(tmp_path)]) == 0 and note in capsys.readouterr().out      # its task folder is gone


def test_cell_counts_and_the_lines_made_from_them():
    ev = load_evaluate()
    states = {("single", "a", 0): "scored", ("fixed", "a", 0): "scored", ("single", "b", 0): "crash_system",
              ("fixed", "b", 0): "new", ("single", "a", 1): "exhausted", ("fixed", "a", 1): "new",
              ("single", "b", 1): "unscored", ("fixed", "b", 1): "rerun"}
    rows = [{"label": "single", "task_id": "a", "run_index": 0, "failure_class": "system_error", "correct": True},
            {"label": "single", "task_id": "a", "run_index": 0, "failure_class": "complete", "correct": True, "attempt": 2},
            {"system": "fixed", "task_id": "a", "failure_class": "system_error", "correct": False, "attempt": 3},
            {"label": "other", "task_id": "z", "run_index": 0}]
    counts = ev.cell_counts(states, rows, waiting={("fixed", "b", 0), ("fixed", "b", 1)})
    assert counts == {      # the last row of a cell is the one that counts; only a cell that is new can be waiting
        "single": {**ZERO, "planned": 4, "scored": 1, "rows_from_reruns": 1, "crash_system": 1, "exhausted": 1, "unscored": 1},
        "fixed": {**ZERO, "planned": 4, "scored": 1, "system_error": 1, "rows_from_reruns": 1, "rerun": 1, "new": 1,
                  "waiting": 1}}
    cells = {"runs": 2, "tasks": 2, "rows_not_planned": 1, "labels": counts}
    missing, reruns = ev.cells_notes(cells)
    assert missing.startswith("WARNING: cells without a score row: 6 of 8 planned (single: crash_system 1, exhausted 1, "
                              "unscored 1; fixed: rerun 1, new 1, waiting 1).")
    assert "analysis plan §9" in missing and reruns.startswith("Note: score rows from a rerun (attempt > 1): 2 (single 1, fixed 1).")
    assert "Time p50 / p90 leave these rows out" in reruns and "understate" not in reruns
    counts["fixed"]["system_error_correct"] = 1
    assert [line.split(":")[1] for line in ev.cells_notes(cells)] == [
        " cells without a score row", " system_error rows that are scored correct", " score rows from a rerun (attempt > 1)"]
    assert ev.cells_notes({"runs": 1, "tasks": 1, "rows_not_planned": 0, "labels": {"single": {**ZERO, "planned": 1, "scored": 1}}}) == []


def test_resolved_grid_is_none_when_the_plan_cannot_be_rebuilt(tmp_path):
    ev = load_evaluate()
    (tmp_path / "t1").mkdir()
    (tmp_path / "t1" / "request.md").write_text("x\n")
    good = {"task_set": str(tmp_path), "systems": ["single", {"label": "f2", "system": "fixed"}], "runs": 1,
            "sessions": [{"runs": 1}, {"runs": 3}]}
    entries, tasks, runs = ev.resolved_grid(good)
    assert [e.label for e in entries] == ["single", "f2"] and [t.name for t in tasks] == ["t1"] and runs == 3
    for bad in ({}, {**good, "systems": None}, {**good, "systems": ["no-such-system"]}, {**good, "systems": [{"label": "x"}]},
                {**good, "task_set": str(tmp_path / "gone")}, {**good, "task_set": None},
                {"task_set": str(tmp_path), "systems": ["single"]}):
        assert ev.resolved_grid(bad) is None, bad


# ---------------------------------------------------------------------------------------------- no report

# what a session of the extension must not show: classes, outcomes, the table
SHOWN = ("complete", "budget", "system_error", "crash_system", "exhausted", "infra,", "infra ", "| System", "Correct",
         "runs_but_wrong", "### Per task")


def test_the_extension_of_a_heldout_batch_builds_and_prints_no_report(make_lab):
    lab = make_lab(kind="heldout", tasks=("aki_stage2", "sepsis_onset"))
    lab.manifest()
    code, out = lab.run()                                       # run index 0: no demo-based report (plan §3)
    assert code == 0 and "| System |" not in out and "cells: scored 4" in out
    assert not (lab.out / "table.md").exists() and not (lab.out / "summary.json").exists()
    assert "fullscore export" in out and "goes beyond" not in out

    lab.plan({"fixed/aki_stage2/r1": ["limit", "complete"], "single/sepsis_onset/r2": ["crash"],
              "fixed/sepsis_onset/r2": ["budget"], "*": [{"end": "complete", "status": "runs_but_wrong"}]})
    code, out = lab.run("--runs", "3")                          # the extension (analysis plan §2)
    assert code == 1 and len(lab.rows()) == 4 + 6
    assert not [word for word in SHOWN + HIDDEN if word in out]
    assert "[8/8] settled 7, not settled 1" in out and "attempts this session: settled 7, not settled 1" in out
    assert "cells: settled 11, not settled 1" in out and "No report is built" in out and "goes beyond" in out
    assert f"python -m clinforma.eval.lock {lab.ev.show(lab.out)}" in out and not (lab.out / "snapshots").exists()
    shown = lab.ev.show(lab.out)                                # until the lock only run index 0 is scored (§2)
    assert f"python -m clinforma.eval.rescore {shown} --out {shown}-r0 --runs 1" in out
    assert f"python -m clinforma.eval.fullscore export {shown}-r0 --runs 1" in out
    assert fulldata.PREVIEW_OPTION not in out and f"rescore {shown} --out {shown}-r;" not in out
    assert fulldata.HELDOUT_EXPORT in out                      # the export is never committed

    code, out = lab.run("--runs", "3")                          # the rerun settles the last cell
    assert code == 0 and "cells: settled 12, not settled 0" in out
    assert "(11 cells already settled)" in out and "scored" not in out          # 10 rows and a crash: one number
    code, again = lab.run()                                     # the first command again: still nothing is built
    assert code == 0 and not [word for word in SHOWN + HIDDEN if word in out + again]
    code, asked = lab.run("--no-report")                        # asked for as well: the reason is still the plan's
    assert code == 0 and "analysis plan" in asked and "clinforma.eval.lock" in asked and "(--no-report)" not in asked
    assert not (lab.out / "table.md").exists()

    assert lab.ev.main(["--table", str(lab.out)]) == 3           # demo-based: refused, before the lock as after it
    assert "fullscore export" in lab.capsys.readouterr().out and not (lab.out / "table.md").exists()
    # Howie, Dec 4: before the lock the table is built all the same, as an exploratory one, and says so (plan §2)
    assert lab.ev.main(["--table", str(lab.out), "--demo-preview"]) == 0     # out of habit, before the lock
    shown, table = lab.capsys.readouterr().out, (lab.out / "table.md").read_text()
    assert "WARNING" in shown and "python -m clinforma.eval.lock" in shown and "lock.json" in shown
    for text in (shown, table):                                 # in the header, after the preview stamp
        head, _, body = text.partition("| System |")
        assert body and text.startswith(fulldata.PREVIEW_STAMP) and lab.ev.BEFORE_LOCK in head
    summary = json.loads((lab.out / "summary.json").read_text())
    assert list(summary)[:2] == ["preview", "before_lock"] and summary["before_lock"] == lab.ev.BEFORE_LOCK
    assert summary["systems"]["fixed"]["n_runs"] == 6           # every run index the folder holds
    assert not list(lab.out.glob("fig_*")) and not [word for word in HIDDEN if word in shown]
    assert lab.ev.main(["--table", str(lab.out), "--after-lock", "--demo-preview"]) == 0     # the flag is no lock
    assert lab.ev.BEFORE_LOCK in lab.capsys.readouterr().out

    lab.ran_on_dec_6()
    assert lab.lock("--now", "2026-12-08T09:00")[0] == 1                    # the reference check is still open
    code, out = lab.lock("--now", "2026-12-10T00:00")                       # every cell settled, and Dec 9 passed
    assert code == 0 and "R = 3" in out and (lab.out / "lock.json").exists()
    assert lab.ev.main(["--table", str(lab.out), "--after-lock"]) == 3       # demo-based: refused all the same
    assert "fullscore export" in lab.capsys.readouterr().out
    asked, forced = [], lab.ev.write_report                    # the figures the table asks for (none: a preview)
    lab.monkeypatch.setattr(lab.ev, "write_report", lambda *a, **k: asked.append(k.get("figures")) or forced(*a, **k))
    assert lab.ev.main(["--table", str(lab.out), "--demo-preview"]) == 0     # a preview, after the lock
    assert asked == [False]
    summary = json.loads((lab.out / "summary.json").read_text())
    assert summary["systems"]["fixed"]["n_runs"] == 6 and "before_lock" not in summary
    shown = lab.capsys.readouterr().out
    assert shown.startswith(fulldata.PREVIEW_STAMP) and "| System |" in shown and lab.ev.BEFORE_LOCK not in shown
    assert lab.ev.BEFORE_LOCK not in (lab.out / "table.md").read_text()
    assert lab.ev.main(["--table", str(lab.out), "--after-lock", "--demo-preview"]) == 0     # still accepted
    lab.capsys.readouterr()
    rows, attempts = lab.rows(), lab.attempts()
    code, out = lab.run("--runs", "3")                          # nothing is left to run: the lock only warns
    assert code == 0 and "WARNING" in out and "is locked" in out and "0 runs to do" in out
    assert lab.rows() == rows and lab.attempts() == attempts


def test_a_table_before_the_lock_of_a_folder_scored_on_the_full_data_is_stamped_exploratory(make_lab):
    lab = make_lab(kind="heldout", tasks=("aki_stage2", "sepsis_onset"))
    lab.manifest()
    assert lab.run()[0] == 0 and lab.run("--runs", "2")[0] == 0         # run indices 0 and 1, no lock
    lab.monkeypatch.setattr(lab.ev.fulldata, "check", lambda *a, **k: None)     # as if fullscore apply wrote it
    assert lab.ev.main(["--table", str(lab.out)]) == 0
    shown, table = lab.capsys.readouterr().out, (lab.out / "table.md").read_text()
    assert table.startswith(lab.ev.BEFORE_LOCK) and shown.startswith(lab.ev.BEFORE_LOCK) and "WARNING" in shown
    summary = json.loads((lab.out / "summary.json").read_text())
    assert list(summary)[:2] == ["preview", "before_lock"] and summary["preview"] is None
    assert summary["systems"]["fixed"]["n_runs"] == 4 and not list(lab.out.glob("fig_*"))   # no figure: no stamp


def test_after_a_lock_with_r_below_3_no_table_counts_a_later_run_index(lab):
    """Cells with a run index of R or more are not used (analysis plan §2). The report is built from the folder's
    files, so --table refuses a locked folder that holds such cells and names the copy that leaves them out."""
    lab.plan({"single/t1/r1": ["unscored"]})
    assert lab.run("--runs", "3")[0] == 1                      # one cell of run index 1 ended unscored
    table = (lab.out / "table.md").read_text()
    lab.ran_on_dec_6()
    code, out = lab.lock("--now", "2026-12-13T00:00")
    assert code == 1 and "--leave-unscored" in out             # at the deadline the lock waits for the scoring
    code, out = lab.lock("--now", "2026-12-13T00:00", "--leave-unscored")
    assert code == 0 and "R = 1" in out
    assert lab.ev.main(["--table", str(lab.out)]) == 3
    refusal, shown = lab.capsys.readouterr().out, lab.ev.show(lab.out)
    assert "R = 1" in refusal and "analysis plan §2" in refusal and "| System |" not in refusal
    assert f"python -m clinforma.eval.rescore {shown} --out {shown}-r --runs 1" in refusal
    assert (lab.out / "table.md").read_text() == table


def test_a_table_after_a_lock_with_r_below_3_says_which_run_indices_it_holds(lab):
    lab.plan({"single/t1/r0": ["limit"]})
    assert lab.run()[0] == 1                                    # one rerun is due; runs 1 and 2 never ran
    lab.ran_on_dec_6()
    assert lab.lock("--now", "2026-12-13T00:00")[0] == 0
    assert lab.ev.main(["--table", str(lab.out)]) == 0
    out = lab.capsys.readouterr().out
    assert "| System |" in out and "R = 1 (lock.json): run indices 1 and above are not used (analysis plan §2)" in out


def test_the_table_of_a_development_batch_needs_no_lock(lab):
    assert lab.run()[0] == 0 and lab.run("--runs", "2")[0] == 0         # a development batch hides nothing
    assert lab.ev.main(["--table", str(lab.out)]) == 0
    assert "| single | 4 |" in lab.capsys.readouterr().out


def test_a_locked_batch_runs_reruns_and_scores_with_a_warning_and_stamps_after_lock(lab):
    # Howie, Dec 4: the lock warns and stamps instead of refusing; an attempt after it is outside the confirmatory data
    lab.plan({"single/t1/r0": ["limit", "complete"], "fixed/t1/r0": ["unscored"]})
    assert lab.run()[0] == 1                                    # one rerun is due, one cell ended unscored
    lab.ran_on_dec_6()
    before = (lab.out / "attempts.jsonl").read_text()
    code, out = lab.lock("--now", "2026-12-13T00:00", "--leave-unscored")      # Dec 12, 23:59 has passed
    assert code == 0 and "R = 1" in out                         # run indices 1 and 2 were never run
    note = lab.attempts()[-1]
    assert (lab.out / "attempts.jsonl").read_text().startswith(before) and note["kind"] == "lock"
    locked = f"WARNING: {lab.ev.show(lab.out)} is locked (lock.json, 2026-12-12T23:59:00-05:00)"
    code, out = lab.run("--dry-run")
    assert code == 0 and locked in out and "analysis plan (§2)" in out and "1 runs to do: 0 first attempts, 1 reruns" in out
    assert len(lab.started()) == 4
    code, out = lab.run()
    assert code == 1 and locked in out and "stamped after_lock" in out                 # the unscored cell is left
    late = lab.attempts()[-1]
    assert (late["class"], late["attempt"], late["after_lock"]) == ("complete", 2, True)
    assert lab.resolved()["sessions"][-1]["after_lock"] is True and "after_lock" not in lab.resolved()["sessions"][0]
    assert [r.get("after_lock") for r in lab.rows()] == [None, None, True]
    code, out = lab.score()
    assert code == 0 and locked in out and "stamped after_lock" in out
    assert lab.rows()[-1]["after_lock"] is True and lab.rows()[-1]["scored_later"]
    assert lab.resolved()["scored_later"][-1]["after_lock"] is True
    # the rerun ended after the time of the lock: the lock leaves it out of the confirmatory data, with its row
    path = lab.out / "attempts.jsonl"
    path.write_text("".join(json.dumps({**r, "started": "2026-12-14T10:00:00"} if r.get("after_lock") else r) + "\n"
                            for r in jsonl(path)))
    assert lock.after_lock(lab.out) == {("single", "t1", 0, 2)}
    used, r = lock.confirmatory_rows(lab.out, lab.rows())
    assert r == 1 and ("single", "t1", 0) not in {cell(x) for x in used}
    assert lab.ev.main(["--table", str(lab.out)]) == 3          # its table would count that attempt: refused
    assert "after the time of the lock" in lab.capsys.readouterr().out


def test_a_row_scored_after_the_lock_stays_outside_the_confirmatory_data(lab):
    """Review finding 1 (probe test_p5). A cell of run index 0 ends unscored and its saved state cannot be scored; the
    lock, after Dec 12, 23:59, leaves it (--leave-unscored, R = 1). A later --score-unscored scores it after all: the
    run ended before the lock, but the lock's R and counts were taken without the row, so every reader leaves it
    out, and --table refuses the folder that holds it instead of counting it."""
    lab.plan({"fixed/t1/r0": ["unscored"]})
    assert lab.run()[0] == 1
    lab.ran_on_dec_6()
    lab.monkeypatch.setenv("FAKE_SCORE", "fail")
    assert lab.score()[0] == 1                                  # the saved state cannot be scored: left at the lock
    code, out = lab.lock("--now", "2026-12-13T00:00", "--leave-unscored")
    info = json.loads((lab.out / "lock.json").read_text())
    assert code == 0 and (info["R"], info["unscored_left"]) == (1, 1)
    used, r = lock.confirmatory_rows(lab.out, lab.rows())
    assert r == 1 and len(used) == 3 and lock.beyond_lock(lab.out) == (1, 0)
    lab.monkeypatch.delenv("FAKE_SCORE")
    code, out = lab.score()                                     # scored after the lock: it warns and stamps
    assert code == 0 and "stamped after_lock" in out and "outside the confirmatory data" in out
    shown = lab.ev.show(lab.out)
    copy = f"python -m clinforma.eval.rescore {shown} --out {shown}-r --runs 1"
    closing = out.split("unscored cells:")[1]                   # the closing lines name the copy, not --table
    assert copy in closing and "--table" not in closing
    [late] = [x for x in lab.rows() if cell(x) == ("fixed", "t1", 0)]
    assert late["after_lock"] is True and late["scored_later"]
    assert lock.confirmatory_rows(lab.out, lab.rows()) == (used, 1)
    assert lock.without_after_lock(lab.out, lab.rows()) == used and lock.beyond_lock(lab.out) == (1, 1)
    inputs = confirm.read_batch(lab.out)                        # the confirmatory analysis reads it as the lock did
    assert late not in inputs.rows and ("fixed", "t1", 0) in inputs.unscored
    assert lab.ev.main(["--table", str(lab.out)]) == 3          # its table would count the row: refused
    refusal = lab.capsys.readouterr().out
    assert "scored after it" in refusal and "| System |" not in refusal and copy in refusal


def test_the_lock_note_is_no_attempt_for_the_runner(lab):
    lab.plan({"single/t1/r0": ["limit"]})
    assert lab.run()[0] == 1
    attempts = lab.ev.load_attempts(lab.out)
    entries, tasks, runs = lab.ev.resolved_grid(lab.resolved())
    jobs, states = lab.ev.plan_jobs(entries, tasks, runs, lab.ev.load_rows(lab.out), attempts)
    with open(lab.out / "attempts.jsonl", "a") as f:
        f.write(json.dumps({"kind": "lock", "at": "2026-12-10T00:00:00-05:00", "R": 1}) + "\n")
    assert lab.ev.load_attempts(lab.out) == attempts            # the note is skipped as the log is read
    noted = lab.ev.plan_jobs(entries, tasks, runs, lab.ev.load_rows(lab.out), lab.attempts())
    assert noted[1] == states and [(j.task_id, j.attempt) for j in noted[0]] == [(j.task_id, j.attempt) for j in jobs]
    assert states == failures.grid_states(states, {cell(r) for r in lab.rows()}, lab.attempts())


def test_table_waits_while_a_runner_is_at_work_on_the_folder(lab):
    assert lab.run()[0] == 0
    holder = lab.ev.BatchLock(lab.out)
    assert holder.acquire()
    try:
        assert lab.ev.main(["--table", str(lab.out)]) == 3
        assert "another runner is working" in lab.capsys.readouterr().out
    finally:
        holder.release()
    assert lab.ev.main(["--table", str(lab.out)]) == 0 and not (lab.out / ".runner.lock").exists()


def test_no_report_skips_the_report_of_a_development_batch(lab):
    code, out = lab.run("--no-report")
    assert code == 0 and "| System |" not in out and "No report is built" in out and "--table" in out
    assert not (lab.out / "summary.json").exists() and not (lab.out / "table.md").exists()
    assert "single t1 r0: correct" in out and "cells: scored 4" in out       # a development batch hides nothing else
    code, out = lab.run()
    assert "| System |" in out and (lab.out / "table.md").exists()


# ---------------------------------------------------------------------------------------------- Dec 12, 23:59

AFTER_DEC_12 = lock.parse_time("2026-12-13T00:00")


CUTOFF = "WARNING: Dec 12, 23:59 (New York) has passed"


def test_a_heldout_batch_after_dec_12_2359_runs_with_a_warning_and_stamps_its_attempts(make_lab, monkeypatch):
    """The confirmatory data are locked on Dec 12, 23:59 at the latest (analysis plan §2). Howie (Dec 4): a date warns
    and stamps instead of refusing. An attempt that starts after it ends after it, and the lock leaves it out of the
    confirmatory data with its row; a run that ended unscored before it is still scored, and that is no attempt."""
    lab = make_lab(kind="heldout", tasks=("aki_stage2",))
    lab.manifest()
    lab.plan({"single/aki_stage2/r0": ["unscored"], "fixed/aki_stage2/r0": ["limit", "complete"]})
    assert lab.run()[0] == 1                                    # before it: one cell ended unscored, one rerun is due
    monkeypatch.setattr(lock, "clock", lambda: AFTER_DEC_12)
    code, out = lab.run("--dry-run")
    assert code == 0 and CUTOFF in out and "1 runs to do: 0 first attempts, 1 reruns" in out
    code, out = lab.run()
    assert code == 1 and out.count(CUTOFF) == 1 and "stamped after_cutoff" in out
    assert not [word for word in HIDDEN if word in out]
    first, second, late = lab.attempts()
    assert (late["class"], late["after_cutoff"]) == ("complete", True) and "after_cutoff" not in first | second
    [row] = lab.rows()
    assert row["after_cutoff"] is True and lab.resolved()["sessions"][-1]["attempts_after_cutoff"] == 1
    code, out = lab.score()                                     # scoring runs nothing
    assert code == 0 and len(lab.rows()) == 2 and "after_cutoff" not in lab.rows()[-1]
    # the lock leaves the attempt that started after Dec 12, 23:59 out of the confirmatory data, with its row
    path = lab.out / "attempts.jsonl"
    path.write_text("".join(json.dumps({**r, "started": "2026-12-13T00:05:00" if r.get("after_cutoff")
                                        else "2026-12-06T10:00:00"}) + "\n" for r in jsonl(path)))
    code, out = lab.lock()
    assert code == 0 and json.loads((lab.out / "lock.json").read_text())["attempts_after_lock"] == 1
    used, r = lock.confirmatory_rows(lab.out, lab.rows())
    assert r == 1 and [(x["system"], x.get("after_cutoff")) for x in used] == [("single", None)]


def test_a_session_that_reaches_dec_12_2359_goes_on_and_stamps_what_starts_after_it(make_lab, monkeypatch):
    lab = make_lab(kind="heldout", tasks=("aki_stage2", "sepsis_onset"))
    lab.manifest()
    early = lock.parse_time("2026-12-12T23:00")
    monkeypatch.setattr(lock, "clock", lambda: early if not lab.started() else AFTER_DEC_12)   # once a run has started
    code, out = lab.run()                                       # one worker: the next runs start after it
    assert code == 0 and len(lab.started()) == 4 and out.count(CUTOFF) == 1
    assert [a.get("after_cutoff") for a in lab.attempts()] == [None, True, True, True]
    assert [r.get("after_cutoff") for r in lab.rows()] == [None, True, True, True]
    session = lab.resolved()["sessions"][-1]
    assert session["stop"] is None and session["attempts_after_cutoff"] == 3
    assert not [word for word in HIDDEN if word in out]


def test_a_development_batch_has_no_dec_12_deadline(lab, monkeypatch):
    monkeypatch.setattr(lock, "clock", lambda: AFTER_DEC_12)
    assert lab.run()[0] == 0 and len(lab.started()) == 4


def test_no_report_on_a_heldout_batch_shows_counts_by_class_during_run_0(make_lab):
    lab = make_lab(kind="heldout", tasks=("aki_stage2",))
    lab.manifest()
    lab.plan({"single/aki_stage2/r0": ["crash"], "fixed/aki_stage2/r0": ["unscored"]})
    code, out = lab.run("--no-report")
    assert code == 1 and not [word for word in HIDDEN if word in out]
    assert "[2/2] crash_system 1, unscored 1" in out and "cells: crash_system 1, unscored 1" in out
    assert "crash_system: the run died on an error of the system" in out
    assert "--score-unscored" in out                            # the operator must know that a re-score is due
    assert not (lab.out / "summary.json").exists()


def test_a_heldout_session_of_run_0_shows_its_attempts_and_cells_by_class(make_lab):
    # a cell that is run again and again must be visible while run 0 runs (review finding 1/11); a task never is
    lab = make_lab(kind="heldout", tasks=("aki_stage2",))
    lab.manifest()
    lab.plan({"fixed/aki_stage2/r0": ["limit"], "single/aki_stage2/r0": ["validation"]})
    outs = [lab.run() for _ in range(4)]
    assert [code for code, _ in outs] == [1, 1, 0, 0]
    assert not [word for _, out in outs for word in HIDDEN if word in out]
    first, second, third, fourth = (out for _, out in outs)
    assert "[2/2] system_error 1, infra 1" in first and "cells: scored 1, rerun 1" in first
    assert "1 runs to do: 0 first attempts, 1 reruns (1 cells already scored)" in second
    assert "attempts this session: infra 1" in second and "cells: scored 1, rerun 1" in second
    assert "cells: scored 1, exhausted 1" in third and "exhausted: every attempt ended" in third
    assert "cells without a score that are not run again: exhausted 1" in fourth and "0 runs to do" in fourth


def test_a_first_heldout_session_that_names_runs_above_1_shows_settled_counts_only(make_lab):
    # run indices 1 and 2 stay unseen until the lock (plan §2), also when the first session already names them
    # (an operator slip: the plan runs run 0 first; review finding 3)
    lab = make_lab(kind="heldout", tasks=("aki_stage2",))
    lab.manifest()
    lab.plan({"single/aki_stage2/r1": ["validation"], "fixed/aki_stage2/r2": ["crash"]})
    code, out = lab.run("--runs", "3")
    assert code == 0 and not [word for word in SHOWN + HIDDEN if word in out]
    assert "6 runs to do: 6 first attempts, 0 reruns (0 cells already settled)" in out
    assert "[6/6] settled 6, not settled 0" in out and "attempts this session: settled 6, not settled 0" in out
    assert "cells: settled 6, not settled 0" in out
    code, out = lab.run("--runs", "2")                          # fewer runs named: the batch still holds run index 2
    assert code == 0 and "cells: settled 6, not settled 0" in out and not [w for w in SHOWN + HIDDEN if w in out]


def test_extended_compares_the_runs_with_those_of_the_first_session():
    ev = load_evaluate()
    assert ev.first_runs({}) is None and not ev.extended({}, 3)                 # a new batch has no first session yet
    one = {"runs": 1, "sessions": [{"runs": 1}]}
    assert ev.first_runs(one) == 1 and not ev.extended(one, 1) and ev.extended(one, 3)
    grown = {"runs": 1, "sessions": [{"runs": 1}, {"runs": 3}]}
    assert ev.extended(grown, 1) and ev.extended(grown, 3)                      # once extended, always
    assert ev.first_runs({"sessions": [{"runs": 2}, {"runs": 3}]}) == 2         # no top-level key: the first session
    assert ev.first_runs({"runs": 2}) == 2 and not ev.extended({"runs": 2}, 2) and not ev.extended({"runs": 3}, 1)


# ---------------------------------------------------------------------------------------------- --score-unscored

def test_score_unscored_scores_the_saved_state_and_adds_the_row(lab):
    lab.plan({"single/t1/r0": ["unscored"], "fixed/t1/r0": [{"end": "budget", "no_score": True}],
              "fixed/t2/r0": ["limit", {"end": "validation", "no_score": True}]})
    assert lab.run()[0] == 1
    code, out = lab.run()                                       # the rerun of fixed/t2 ends unscored as well
    assert code == 1 and "unscored 3" in out and f"--score-unscored {lab.ev.show(lab.out)}" in out
    attempts, started = (lab.out / "attempts.jsonl").read_bytes(), lab.started()

    code, out = lab.score()
    assert code == 0 and "unscored cells: 3; scored from the saved state: 3; left: 0" in out
    assert f"python experiments/evaluate.py --table {lab.ev.show(lab.out)}" in out
    assert "single t1 r0 (attempt 1): complete" in out and "fixed t2 r0 (attempt 2): system_error" in out
    rows = {cell(r): r for r in lab.rows()}
    assert len(lab.rows()) == len(rows) == 4
    one = rows[("single", "t1", 0)]
    assert {k: one[k] for k in ("label", "task_set", "returncode", "attempt", "failure_class", "status")} == {
        "label": "single", "task_set": lab.cfg["task_set"], "returncode": 1, "attempt": 1,
        "failure_class": "complete", "status": "correct"}
    assert one["run_id"] == lab.of("single", "t1")[0]["run_id"]             # the run that was not scored
    assert datetime.fromisoformat(one["scored_later"]) <= datetime.now()
    assert rows[("fixed", "t1", 0)]["failure_class"] == "budget"
    assert (rows[("fixed", "t2", 0)]["failure_class"], rows[("fixed", "t2", 0)]["attempt"]) == ("system_error", 2)
    assert "scored_later" not in rows[("single", "t2", 0)]                  # the run that scored itself
    assert (lab.out / "attempts.jsonl").read_bytes() == attempts and lab.started() == started   # no run, no attempt
    assert lab.logs("*.score.log") == ["fixed__t1__r0.a1.score.log", "fixed__t2__r0.a2.score.log",
                                       "single__t1__r0.a1.score.log"]
    assert "fake scoring" in (lab.out / "logs" / "single__t1__r0.a1.score.log").read_text()
    [entry] = lab.resolved()["scored_later"]
    assert (entry["cells"], entry["scored"]) == (3, 3) and entry["git_commit"] == provenance.git_state()["commit"]
    assert datetime.fromisoformat(entry["at"]) <= datetime.now() and len(lab.resolved()["sessions"]) == 2
    assert not (lab.out / ".runner.lock").exists()

    code, out = lab.run()                                       # the batch's own command: the report, nothing to run
    assert code == 0 and "0 runs to do" in out and "cells: scored 4" in out and "| fixed | 2 |" in out
    assert lab.score()[0] == 0 and len(lab.rows()) == 4 and len(lab.resolved()["scored_later"]) == 1


def test_a_row_scored_later_carries_the_label_and_the_user_mode_of_its_entry(make_lab):
    lab = make_lab(tasks=("t1",), systems=[{"label": "adaptive-no-answers", "system": "adaptive", "user": "no-answers"}])
    lab.plan({"adaptive-no-answers/t1/r0": ["unscored"]})
    assert lab.run()[0] == 1 and lab.score()[0] == 0
    [row] = lab.rows()
    assert (row["label"], row["system"], row["user"]) == ("adaptive-no-answers", "adaptive", "no-answers")
    assert lab.logs("*.score.log") == ["adaptive-no-answers__t1__r0.a1.score.log"]


@pytest.mark.parametrize("stamp", ["retry_exhausted", "forced"])
def test_a_row_scored_later_carries_the_stamps_of_its_attempt(lab, stamp):
    # a row carries the stamps of its attempt, also when --score-unscored writes it after the run (review finding 2)
    if stamp == "retry_exhausted":                              # out of attempts, then retried: it ends unscored
        lab.plan({"fixed/t1/r0": ["limit", "limit", "limit", "unscored"]})
        assert [lab.run()[0] for _ in range(3)] == [1, 1, 0]
        assert lab.run("--retry-exhausted")[0] == 1
    else:                                                       # a system crash, run again by --force: unscored
        lab.plan({"fixed/t1/r0": ["crash", "unscored"]})
        assert lab.run()[0] == 0
        assert lab.run("--force")[0] == 1
    last = lab.of("fixed", "t1")[-1]
    assert (last["class"], last[stamp]) == ("unscored", True)
    assert lab.score()[0] == 0
    [row] = [r for r in lab.rows() if cell(r) == ("fixed", "t1", 0)]
    assert (row["attempt"], row["failure_class"], row[stamp]) == (last["attempt"], "complete", True)
    assert row["scored_later"] and not [k for k in lab.ev.STAMPS if k != stamp and k in row]


def test_a_saved_state_that_cannot_be_scored_stays_unscored(lab):
    lab.plan({"single/t1/r0": ["unscored"]})
    assert lab.run()[0] == 1
    lab.monkeypatch.setenv("FAKE_SCORE", "fail")
    code, out = lab.score()
    assert code == 1 and "unscored cells: 1; scored from the saved state: 0; left: 1" in out
    assert "left: 1 (0 without a saved state, 1 whose scoring failed: see " in out and "logs/*.score.log)" in out
    assert "single t1 r0 (attempt 1): not scored" in out and "single__t1__r0.a1.score.log" in out
    assert len(lab.rows()) == 3 and "scored_later" not in lab.resolved()
    assert "boom again" in (lab.out / "logs" / "single__t1__r0.a1.score.log").read_text()
    stale = {"run_id": lab.of("single", "t1")[0]["run_id"], "status": "correct", "stopped": "audit_pass"}
    (lab.out / "scores" / "single__t1__r0.a1.json").write_text(json.dumps(stale))
    code, out = lab.score()                                     # a score file that this scoring did not write
    assert code == 1 and len(lab.rows()) == 3 and not (lab.out / "scores" / "single__t1__r0.a1.json").exists()
    lab.monkeypatch.setenv("FAKE_SCORE", "wrong_run")           # a score of another run is not this cell's
    code, out = lab.score()
    assert code == 1 and len(lab.rows()) == 3 and "left: 1" in out
    assert lab.logs("single__t1__r0.a1.score*") == [                        # the earlier logs are kept
        "single__t1__r0.a1.score.log", "single__t1__r0.a1.score.orphan1.log", "single__t1__r0.a1.score.orphan2.log"]
    assert lab.run()[0] == 1 and len(lab.started()) == 4        # and the cell is still never run again


def test_an_unscored_cell_without_its_run_folder_is_left(lab):
    lab.plan({"single/t1/r0": ["unscored"]})
    assert lab.run()[0] == 1
    shutil.rmtree(lab.tmp / "runs" / lab.of("single", "t1")[0]["run_id"])
    code, out = lab.score()
    assert code == 1 and "left: 1 (1 without a saved state, 0 whose scoring failed" in out
    assert "single t1 r0 (attempt 1): not scored: no saved state" in out
    assert lab.logs("*.score.log") == [] and len(lab.rows()) == 3


def test_score_unscored_on_a_heldout_batch_checks_the_task_set_and_prints_counts_only(make_lab):
    lab = make_lab(kind="heldout", tasks=("aki_stage2", "sepsis_onset"))
    lab.manifest()
    lab.plan({"single/aki_stage2/r0": ["unscored"]})
    assert lab.run()[0] == 1
    request = lab.tasks / "aki_stage2" / "request.md"
    text = request.read_text()
    request.write_text("Predict something else.\n")             # the task is no longer the one that was run
    code, out = lab.score()
    assert code == 3 and "held-out batch refused" in out and "task set" in out and len(lab.rows()) == 3
    lab.manifest()                                              # and a new manifest is another task set
    code, out = lab.score()
    assert code == 3 and "changed since the first session" in out and len(lab.rows()) == 3
    request.write_text(text)
    lab.manifest()
    lab.checks(frozen=False, kit=True)                          # a warning, not a refusal
    lab.monkeypatch.setenv("FAKE_SCORE", "fail")
    code, out = lab.score()                                     # why a cell is left: as counts, without its name
    assert code == 1 and "WARNING: held-out batch: the systems' code differs from the system-freeze tag in: " in out
    # the warning names the record that keeps it: the scored_later entry, not a session entry (review finding 6)
    assert ("The scoring goes on all the same: if a cell is scored, the scored_later entry of config.resolved.yaml "
            "records it") in out and "session entry" not in out
    assert "left: 1 (0 without a saved state, 1 whose scoring failed" in out and len(lab.rows()) == 3
    assert not [word for word in HIDDEN if word in out] and "scored_later" not in lab.resolved()
    lab.checks(frozen=True, kit=True)
    lab.monkeypatch.delenv("FAKE_SCORE")
    code, out = lab.score()
    assert code == 0 and "unscored cells: 1; scored from the saved state: 1; left: 0\n" in out
    assert not [word for word in HIDDEN + ("complete", "correct") if word in out]       # counts, and nothing else
    assert "No report is built here" in out and "own command" not in out and "--table" not in out
    assert len(lab.rows()) == 4 and lab.rows()[-1]["failure_class"] == "complete"
    [entry] = lab.resolved()["scored_later"]
    assert entry["manifest_sha256"] == lab.resolved()["sessions"][0]["manifest_sha256"]
    assert entry["frozen_paths_unchanged"] is True and entry["kit_unchanged_since_heldout_freeze"] is True
    lab.checks(frozen=False, kit=True)
    code, out = lab.score()                                     # nothing is left to score: nothing is written
    assert code == 0 and "This command goes on all the same; nothing is recorded." in out
    assert "records it" not in out and len(lab.resolved()["scored_later"]) == 1


def test_score_unscored_is_refused_while_a_runner_holds_the_folder(lab):
    lab.plan({"single/t1/r0": ["unscored"]})
    assert lab.run()[0] == 1
    holder = lab.ev.BatchLock(lab.out)
    assert holder.acquire()
    code, out = lab.score()
    assert code == 3 and "another runner" in out and len(lab.rows()) == 3
    holder.release()
    assert lab.score()[0] == 0 and len(lab.rows()) == 4 and not (lab.out / ".runner.lock").exists()


def test_score_unscored_with_nothing_to_score_changes_nothing(lab):
    code, out = lab.score()
    assert code == 3 and "no results folder" in out             # the batch has not run yet
    assert lab.run()[0] == 0
    before = {p.name: p.read_bytes() for p in lab.out.iterdir() if p.is_file()}
    code, out = lab.score()
    assert code == 0 and "unscored cells: 0" in out
    assert {p.name: p.read_bytes() for p in lab.out.iterdir() if p.is_file()} == before
    (lab.out / "config.resolved.yaml").unlink()                 # nothing says which cells the batch planned
    code, out = lab.score()
    assert code == 3 and "config.resolved.yaml" in out


def test_unscored_attempts_are_the_last_records_of_the_unscored_cells():
    ev = load_evaluate()
    attempts = [record("single", "a", 0, 1, "infra", calls=1), record("single", "a", 0, 2, "unscored", run_id="r2"),
                record("fixed", "a", 0, 1, "unscored", run_id="r3"), record("fixed", "b", 0, 1, "crash_system"),
                record("fixed", "b", 1, 1, "unscored", run_id="r5")]
    states = {("fixed", "b", 1): "unscored", ("single", "a", 0): "unscored", ("fixed", "a", 0): "scored",
              ("fixed", "b", 0): "crash_system"}
    assert [(r["label"], r["attempt"], r["run_id"]) for r in ev.unscored_attempts(states, attempts)] == [
        ("fixed", 1, "r5"), ("single", 2, "r2")]                # in the order of the plan


def test_manifest_changed_compares_with_the_first_session_that_has_one():
    ev = load_evaluate()
    assert not ev.manifest_changed([], {"manifest_sha256": "a"})                # no session yet
    assert not ev.manifest_changed([{"manifest_sha256": "a"}, {"manifest_sha256": "b"}], {"manifest_sha256": "a"})
    assert ev.manifest_changed([{}, {"manifest_sha256": "a"}], {"manifest_sha256": "b"})
    assert not ev.manifest_changed([{"manifest_sha256": "a"}], {"manifest_sha256": None})   # unreadable: refused apart
    assert not ev.manifest_changed([{}], {"manifest_sha256": "b"})


def test_score_command_starts_this_script_on_one_saved_state(monkeypatch):
    ev = load_evaluate()
    cmd = ev.score_command(Path("/runs/r1"), Path("/tasks/t1"), Path("/out/s.json"))
    assert cmd[0] == sys.executable and Path(cmd[1]) == REPO_ROOT / "experiments" / "evaluate.py"
    assert cmd[2:] == ["--score-saved", "/runs/r1", "/tasks/t1", "/out/s.json"]
    seen = []
    monkeypatch.setattr(ev, "score_saved", lambda *paths: seen.append(paths))
    assert ev.main(cmd[2:]) == 0 and seen == [(Path("/runs/r1"), Path("/tasks/t1"), Path("/out/s.json"))]
    # It is no option of the batch command, so that nothing else can ever run in its place.
    for argv in (["--name", "x", *cmd[2:]], ["--score-saved", "/runs/r1"], [*cmd[2:], "--dry-run"],
                 ["--dry-run", "--score-saved", "/runs/r1", "/tasks/t1"]):
        with pytest.raises(SystemExit) as e:
            ev.main(argv)
        assert e.value.code == 3 and len(seen) == 1


def test_the_runner_as_these_tests_load_it_can_start_no_real_run_and_write_no_real_results(capsys):
    ev = load_evaluate()
    job = ev.Job(ev.parse_systems(["single"])[0], Path("t1"), "t1", 0)
    with pytest.raises(AssertionError, match="real run"):
        ev.command(job, {}, Path("s.json"))
    assert ev.RESULTS.parent.is_file()          # below a file: nothing can be created there
    with pytest.raises(OSError):                # a batch that a broken command line started by mistake ends here
        ev.main([])
    assert "runs to do" in capsys.readouterr().out and not ev.RESULTS.exists()


def saved_reference_run(run_dir: Path, task_dir: Path, **fields) -> None:
    """Save the state of a run that ended with the task's reference config."""
    from clinforma.eval.check_task import load_task
    from clinforma.spec import TaskSpec
    from clinforma.state import RunState
    task = load_task(task_dir)
    RunState(run_id=run_dir.name, system="single", request=task.request, task_id=task.task_id,
             spec=TaskSpec(request=task.request), final_config=task.reference_yaml, status="done",
             stopped="audit_pass", usage={"total": {"tokens": 10, "calls": 2}}, **fields).save(run_dir)


DEV_TASK = REPO_ROOT / "eval" / "tasks" / "dev" / "hf_readmission_30d"


@pytest.mark.demo_data
def test_score_saved_writes_what_the_run_itself_would_have_written(tmp_path):
    ev = load_evaluate()
    run_dir, score_out = tmp_path / "runs" / "r1", tmp_path / "scores" / "x.json"
    saved_reference_run(run_dir, DEV_TASK, run_index=2)
    ev.score_saved(run_dir, DEV_TASK, score_out)
    row = json.loads(score_out.read_text())
    assert (row["status"], row["run_id"], row["run_index"], row["system"]) == ("correct", "r1", 2, "single")
    assert (row["task_id"], row["tokens"], row["calls"], row["stopped"]) == ("hf_readmission_30d", 10, 2, "audit_pass")
    assert "details" not in row and "details" in json.loads((run_dir / "score.json").read_text())


@pytest.mark.demo_data
def test_score_unscored_with_the_real_scorer_from_the_command_line(tmp_path, monkeypatch, capsys):
    ev = load_evaluate()
    tasks, out = tmp_path / "tasks", tmp_path / "results" / "b"
    shutil.copytree(DEV_TASK, tasks / DEV_TASK.name)
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    saved_reference_run(tmp_path / "runs" / "r1", DEV_TASK)
    out.mkdir(parents=True)
    (out / "config.resolved.yaml").write_text(yaml.safe_dump(
        {"name": "b", "task_set": str(tasks), "runs": 1, "systems": ["single"], "sessions": [{"runs": 1}]}))
    (out / "attempts.jsonl").write_text(json.dumps(
        record("single", DEV_TASK.name, 0, 1, "unscored", run_id="r1", returncode=-9, calls=2, session=1)) + "\n")
    assert ev.main(["--score-unscored", str(out)]) == 0
    assert "scored from the saved state: 1; left: 0" in capsys.readouterr().out
    [row] = jsonl(out / "scores.jsonl")
    assert (row["status"], row["failure_class"], row["attempt"], row["returncode"], row["label"]) == (
        "correct", "complete", 1, -9, "single")
    assert row["run_id"] == "r1" and row["task_set"] == str(tasks) and "details" not in row


# ---------------------------------------------------------------------------------------------- config.resolved.yaml

def test_config_resolved_keeps_the_first_content_and_gains_a_session_per_invocation(lab, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-not-to-be-stored")
    monkeypatch.setenv("GEMINI_API_KEY", "gm-not-to-be-stored")
    lab.plan({"fixed/t1/r0": ["limit", "complete"]})
    code, out1 = lab.run(workers=2)
    first = lab.resolved()
    assert {k: first[k] for k in lab.cfg} == {**lab.cfg, "workers": 2}
    assert datetime.fromisoformat(first["started"]) <= datetime.now()
    [s] = first["sessions"]
    assert (s["runs"], s["workers"], s["queued_first"], s["queued_reruns"]) == (1, 2, 4, 0)
    assert s["llm"] == {label: {"provider": "claude_code", "model": "model-x", "effort": "low"}
                        for label in ("single", "fixed")}
    assert s["cli_version_start"] == s["cli_version_end"] == "9.9.9 (Fake Code)"
    state = provenance.git_state()
    assert s["git_commit"] == state["commit"] and s["git_dirty"] in (True, False)
    assert s["cache_dir"] == str(lab.tmp / "cache") and s["cache_dir_from_env"] is True
    assert s["cache_entries_start"] == 0
    assert s["attempts"] == {"complete": 3, "infra": 1} and s["stop"] is None and s["exit_code"] == 1
    assert s["heldout"] is False and "manifest_sha256" not in s
    assert datetime.fromisoformat(first["started"]) <= datetime.fromisoformat(s["started"]) <= datetime.fromisoformat(s["ended"])

    code, out2 = lab.run(workers=1)
    second = lab.resolved()
    assert {k: v for k, v in second.items() if k != "sessions"} == {k: v for k, v in first.items() if k != "sessions"}
    assert second["sessions"][0] == s and len(second["sessions"]) == 2
    later = second["sessions"][1]
    assert (later["workers"], later["queued_first"], later["queued_reruns"], later["exit_code"]) == (1, 0, 1, 0)
    assert later["attempts"] == {"complete": 1}

    lab.run()                                                   # nothing to run: no session
    assert len(lab.resolved()["sessions"]) == 2
    text = (lab.out / "config.resolved.yaml").read_text() + out1 + out2
    assert "not-to-be-stored" not in text
    assert not list(lab.out.glob("*.tmp"))


def test_the_session_is_on_record_before_the_first_run_starts(lab):
    real, seen = lab.ev.command, []

    def command(job, cfg, score_out):       # called just before each run is started
        seen.append(lab.resolved()["sessions"])
        return real(job, cfg, score_out)
    lab.monkeypatch.setattr(lab.ev, "command", command)
    assert lab.run()[0] == 0 and len(seen) == 4
    for [session] in seen:                  # a runner that is killed mid-batch has still said where it came from
        assert session["ended"] is None and session["cli_version_start"] == "9.9.9 (Fake Code)"
        assert session["git_commit"] == provenance.git_state()["commit"]
        assert session["llm"]["single"]["model"] == "model-x" and session["queued_first"] == 4
    assert lab.resolved()["sessions"][0]["ended"] is not None


def test_resolved_llm_follows_the_config_then_the_environment_like_a_run(monkeypatch):
    ev = load_evaluate()
    for key, value in {"LLM_PROVIDER": "claude_code", "LLM_MODEL": "model-x", "LLM_EFFORT": "low",
                       "GEMINI_MODEL": "gem-y", "GEMINI_THINKING_LEVEL": "high"}.items():
        monkeypatch.setenv(key, value)
    entries = ev.parse_systems(["single", {"label": "fixed@gemini", "system": "fixed", "llm": {"provider": "gemini"}},
                                {"label": "adaptive-hi", "system": "adaptive", "llm": {"effort": "high"}}])
    cfg = {"llm": {"provider": None, "model": None, "effort": None}}
    assert ev.resolved_llm(entries, cfg) == {
        "single": {"provider": "claude_code", "model": "model-x", "effort": "low"},
        "fixed@gemini": {"provider": "gemini", "model": "gem-y", "effort": "high"},
        "adaptive-hi": {"provider": "claude_code", "model": "model-x", "effort": "high"}}
    assert ev.resolved_llm(entries[:1], {"llm": {"model": "model-z"}})["single"]["model"] == "model-z"
    assert ev.resolved_llm(entries[:1], {})["single"]["provider"] == "claude_code"


def test_an_existing_config_resolved_without_sessions_keeps_its_content(lab):
    lab.out.mkdir(parents=True)
    old = {**lab.cfg, "started": "2026-12-03T13:21:27.856881"}
    (lab.out / "config.resolved.yaml").write_text(yaml.safe_dump(old, sort_keys=False))
    lab.run()
    now = lab.resolved()
    assert {k: v for k, v in now.items() if k != "sessions"} == old and len(now["sessions"]) == 1


def test_a_config_resolved_that_cannot_be_read_stops_the_command(lab):
    lab.out.mkdir(parents=True)
    (lab.out / "config.resolved.yaml").write_text("sessions: [unclosed\n")
    code, out = lab.run()
    assert code == 3 and "cannot be read" in out and lab.started() == []
    assert (lab.out / "config.resolved.yaml").read_text() == "sessions: [unclosed\n"


def test_a_changed_config_is_only_a_warning_for_a_development_batch(lab):
    lab.plan({"fixed/t1/r0": ["limit", "complete"]})
    lab.run()
    code, out = lab.run(caps={**lab.cfg["caps"], "token_cap": 1})
    assert code == 0 and "differs from the first session of this batch: caps" in out and len(lab.rows()) == 4


@pytest.mark.parametrize("change", ["caps", "model"])
def test_a_changed_config_or_model_is_refused_for_a_heldout_batch(make_lab, monkeypatch, change):
    lab = make_lab(kind="heldout", tasks=("aki_stage2",))
    lab.manifest()
    lab.plan({"fixed/aki_stage2/r0": ["limit", "complete"]})
    lab.run()
    if change == "model":
        monkeypatch.setenv("LLM_MODEL", "model-y")
    code, out = lab.run(**({"caps": {**lab.cfg["caps"], "token_cap": 1}} if change == "caps" else {}))
    assert code == 3 and "held-out batch refused" in out
    assert ("caps" if change == "caps" else "provider, model or effort of") in out
    assert len(lab.started()) == 2 and len(lab.resolved()["sessions"]) == 1
    if change == "caps":                                        # runs and workers may change between sessions
        assert lab.run(workers=2)[0] == 0


def test_a_cache_dir_in_the_env_file_is_reported_because_it_has_no_effect(lab, monkeypatch):
    (lab.tmp / "no.env").write_text("CLINFORMA_CACHE_DIR=/fresh/cache\nCLINFORMA_RUNS_DIR=/elsewhere\n"
                                    "GEMINI_API_KEY=gm-not-to-be-printed\n")
    monkeypatch.delenv("CLINFORMA_CACHE_DIR")
    monkeypatch.delenv("DISABLE_AUTOUPDATER")
    code, out = lab.run()
    assert code == 0 and ".env sets CLINFORMA_CACHE_DIR, which has no effect" in out
    assert ".env sets CLINFORMA_RUNS_DIR" not in out            # set in the process environment too: that one counts
    assert "not-to-be-printed" not in out and "/fresh/cache" not in out
    assert "DISABLE_AUTOUPDATER" not in out                     # a note for held-out batches only
    session = lab.resolved()["sessions"][0]
    assert session["cache_dir"] == ".cache/llm" and session["cache_dir_from_env"] is False


def test_a_cli_that_changed_during_the_session_is_reported(lab):
    cli = lab.tmp / "claude"
    cli.write_text(f'#!/bin/sh\necho x >> "{lab.tmp}/cli_calls"\necho "9.9.$(wc -l < "{lab.tmp}/cli_calls" | tr -d " ")"\n')
    code, out = lab.run()
    session = lab.resolved()["sessions"][0]
    assert (session["cli_version_start"], session["cli_version_end"]) == ("9.9.1", "9.9.2")
    assert "claude CLI changed during this session: 9.9.1 -> 9.9.2" in out
    lab.plan({"*": ["complete"]})
    code, out = lab.run("--force")
    assert "claude CLI differs from the previous session: 9.9.2 -> 9.9.3" in out


# ---------------------------------------------------------------------------------------------- snapshots, --table

def test_raising_runs_snapshots_the_report_of_the_earlier_runs(lab):
    lab.plan({"fixed/t1/r0": ["limit", "complete"]})
    lab.run()
    lab.run()                                                   # a resume at the same number of runs: no snapshot
    assert not (lab.out / "snapshots").exists() and len(lab.rows()) == 4
    (lab.out / "fig_correctness.png").write_bytes(b"the figure of one run")
    kept = ("summary.json", "table.md", "fig_correctness.png", "scores.jsonl", "attempts.jsonl", "config.resolved.yaml")
    before = {name: (lab.out / name).read_bytes() for name in kept}

    code, out = lab.run("--runs", "3")
    snap = lab.out / "snapshots" / "runs1"
    assert code == 0 and "snapshots/runs1" in out
    assert {name: (snap / name).read_bytes() for name in kept} == before
    assert json.loads((lab.out / "summary.json").read_text())["systems"]["single"]["n_runs"] == 6
    assert json.loads((snap / "summary.json").read_text())["systems"]["single"]["n_runs"] == 2

    (snap / "table.md").write_text("kept as it was")
    lab.run("--runs", "3")                                      # resumed at the same number: nothing new
    lab.run("--runs", "4")
    assert sorted(p.name for p in (lab.out / "snapshots").iterdir()) == ["runs1", "runs3"]
    assert (snap / "table.md").read_text() == "kept as it was"
    assert json.loads((lab.out / "snapshots" / "runs3" / "summary.json").read_text())["systems"]["single"]["n_runs"] == 6


def test_a_resume_with_fewer_runs_plans_every_run_index_the_batch_has(make_lab):
    # after the extension (--runs 3), the command of run index 0 typed again planned run index 0 alone, said that
    # every cell was settled and exited 0 while a cell of run index 1 was due (review finding 1/6)
    lab = make_lab(tasks=("t1",))
    assert lab.run()[0] == 0                                    # run index 0
    lab.plan({"fixed/t1/r1": ["limit", "limit", "complete"]})
    code, out = lab.run("--runs", "3")
    assert code == 1 and [a["class"] for a in lab.of("fixed", "t1", 1)] == ["infra"]
    code, out = lab.run("--dry-run")
    assert code == 0 and "1 runs to do: 0 first attempts, 1 reruns" in out and "  fixed t1 r1 (attempt 2)" in out
    note = "note: this batch has run indices 0 to 2 (runs 3 in an earlier session), and all of them are planned"
    code, out = lab.run()                                       # the cell fails again: not finished
    assert code == 1 and note in out and "1 runs to do: 0 first attempts, 1 reruns (5 cells already scored)" in out
    assert [a["class"] for a in lab.of("fixed", "t1", 1)] == ["infra", "infra"]
    assert lab.resolved()["sessions"][-1]["runs"] == 3 and lab.resolved()["runs"] == 1
    code, out = lab.run()
    assert code == 0 and [a["class"] for a in lab.of("fixed", "t1", 1)] == ["infra", "infra", "complete"]
    assert len(lab.rows()) == 6 and "0 runs to do" in lab.run()[1]


def test_lowering_runs_snapshots_nothing(lab):
    lab.plan({"fixed/t1/r0": ["limit", "complete"]})
    assert lab.run("--runs", "2")[0] == 1
    code, out = lab.run()                                       # the config's one run again; one rerun is due
    assert code == 0 and "1 runs to do" in out and "runs raised" not in out
    assert not (lab.out / "snapshots").exists()


def test_snapshot_never_replaces_an_existing_one(tmp_path):
    ev = load_evaluate()
    (tmp_path / "table.md").write_text("first")
    (tmp_path / "summary.json").write_text("{}")
    assert ev.snapshot(tmp_path, 1) == tmp_path / "snapshots" / "runs1"
    (tmp_path / "table.md").write_text("second")
    assert ev.snapshot(tmp_path, 1) is None
    assert (tmp_path / "snapshots" / "runs1" / "table.md").read_text() == "first"
    assert ev.snapshot(tmp_path / "empty", 1) is None and not (tmp_path / "empty").exists()     # nothing to keep


def test_a_snapshot_can_be_rebuilt_with_table(lab):
    lab.run()
    lab.run("--runs", "2")
    snap = lab.out / "snapshots" / "runs1"
    (snap / "summary.json").unlink()
    assert lab.ev.main(["--table", str(snap)]) == 0
    assert json.loads((snap / "summary.json").read_text())["labels"] == ["single", "fixed"]


def test_table_on_a_snapshot_keeps_the_batch_name_as_the_heading(lab):
    lab.run()
    lab.run("--runs", "2")
    snap = lab.out / "snapshots" / "runs1"
    before = (snap / "table.md").read_bytes()
    stamp = f"{fulldata.PREVIEW_STAMP}\n\n## b\n"
    assert before.startswith(stamp.encode())
    assert lab.ev.main(["--table", str(snap)]) == 0
    assert (snap / "table.md").read_bytes() == before           # not "## runs1": the folder's name is not the batch's
    assert lab.capsys.readouterr().out.startswith(stamp)


def test_table_keeps_the_configured_system_order(make_lab):
    lab = make_lab(tasks=("t1",), systems=("single", "fixed", "adaptive"))      # alphabetical would be adaptive first
    lab.run()
    (lab.out / "summary.json").unlink()
    (lab.out / "table.md").unlink()
    assert lab.ev.main(["--table", str(lab.out)]) == 0
    out = lab.capsys.readouterr().out
    assert json.loads((lab.out / "summary.json").read_text())["labels"] == ["single", "fixed", "adaptive"]
    assert out.index("| single |") < out.index("| fixed |") < out.index("| adaptive |")
    assert "### Per task" in (lab.out / "table.md").read_text()                 # a development batch shows the tasks
    assert len(lab.started()) == 3 and len(lab.resolved()["sessions"]) == 1     # --table runs nothing


def test_table_treats_a_path_through_a_heldout_folder_as_heldout(make_lab):
    lab = make_lab(kind="heldout", tasks=("aki_stage2",))
    lab.manifest()
    lab.run()
    assert lab.cfg["task_set"] != "heldout" and {r["task_set"] for r in lab.rows()} == {lab.cfg["task_set"]}
    assert lab.ev.main(["--table", str(lab.out), "--per-task"]) == 3   # held-out, demo-based: refused
    assert lab.ev.main(["--table", str(lab.out), "--per-task", "--demo-preview"]) == 0
    assert "### Per task" in (lab.out / "table.md").read_text()         # only when asked for
    assert lab.ev.main(["--table", str(lab.out), "--demo-preview"]) == 0
    assert "### Per task" not in (lab.out / "table.md").read_text()
    assert "aki_stage2" not in lab.capsys.readouterr().out


def test_table_of_a_folder_without_a_resolved_config_reads_the_rows(tmp_path, capsys):
    ev = load_evaluate()
    rows = [{**json.loads(line), "task_set": "heldout"} for line in
            (REPO_ROOT / "results" / "eval" / "dev-m8f" / "scores.jsonl").read_text().splitlines()[:6]]
    (tmp_path / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    real = ev.write_report
    ev.write_report = lambda *a, **k: real(*a, **{**k, "figures": False})
    assert ev.main(["--table", str(tmp_path)]) == 3 and not (tmp_path / "table.md").exists()    # held-out rows
    assert ev.main(["--table", str(tmp_path), "--demo-preview"]) == 0
    assert "### Per task" not in (tmp_path / "table.md").read_text() and rows[0]["task_id"] not in capsys.readouterr().out
    assert ev.main(["--table", str(tmp_path / "missing")]) == 3


def test_table_reads_heldout_from_the_resolved_config_when_the_rows_do_not_say(tmp_path, capsys):
    ev = load_evaluate()
    rows = [{k: v for k, v in json.loads(line).items() if k != "task_set"} for line in    # rows that do not say
            (REPO_ROOT / "results" / "eval" / "dev-m8f" / "scores.jsonl").read_text().splitlines()[:6]]
    (tmp_path / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (tmp_path / "config.resolved.yaml").write_text(yaml.safe_dump(
        {"name": "formal", "task_set": str(tmp_path / "tasks" / "heldout"), "runs": 1, "systems": ["single", "fixed", "adaptive"]}))
    real = ev.write_report
    ev.write_report = lambda *a, **k: real(*a, **{**k, "figures": False})
    assert ev.main(["--table", str(tmp_path)]) == 3                     # the config says held-out
    assert ev.main(["--table", str(tmp_path), "--demo-preview"]) == 0
    assert "### Per task" not in (tmp_path / "table.md").read_text() and rows[0]["task_id"] not in capsys.readouterr().out
    assert ev.main(["--table", str(tmp_path), "--per-task", "--demo-preview"]) == 0
    assert "### Per task" in (tmp_path / "table.md").read_text() and rows[0]["task_id"] not in capsys.readouterr().out


def test_task_base_and_heldout_task_set():
    ev = load_evaluate()
    assert ev.task_base("dev") == ev.ROOT / "eval" / "tasks" / "dev"
    assert ev.task_base("eval/tasks/dev") == ev.ROOT / "eval" / "tasks" / "dev" and ev.task_base("/x/y") == Path("/x/y")
    assert ev.heldout_task_set("heldout") and ev.heldout_task_set("eval/tasks/heldout")
    assert ev.heldout_task_set("/somewhere/heldout/batch2")
    assert not ev.heldout_task_set("dev") and not ev.heldout_task_set("eval/tasks/dev")
    assert not ev.heldout_task_set("/somewhere/heldout-like") and not ev.heldout_task_set(None)


# ---------------------------------------------------------------------------------------------- after

def test_after_waits_until_the_paired_cell_has_a_score_row(make_lab):
    lab = make_lab(systems=("adaptive",))
    lab.plan({"adaptive/t1/r0": ["limit", "complete"]})
    assert lab.run()[0] == 1                                    # the formal batch: t1 ended on a limit, t2 is scored
    ablation = {"name": "b-ablation", "after": "b",
                "systems": [{"label": "adaptive-no-answers", "system": "adaptive", "user": "no-answers"}]}
    code, out = lab.run(**ablation)
    assert code == 0 and "1 runs wait" in out and "1 runs to do: 1 first attempts, 0 reruns" in out
    [row] = lab.rows("b-ablation")
    assert (row["task_id"], row["label"], row["user"]) == ("t2", "adaptive-no-answers", "no-answers")
    assert lab.run()[0] == 0                                    # the formal rerun settles t1
    code, out = lab.run(**ablation)
    assert code == 0 and "runs wait" not in out and sorted(r["task_id"] for r in lab.rows("b-ablation")) == ["t1", "t2"]


# ---------------------------------------------------------------------------------------------- saved runs

def replay(lab, rows: list[dict]) -> None:
    """Make the runner's command play saved development runs again (their folders are not in git)."""
    if not all((SAVED_RUNS / r["run_id"] / "score.json").exists() for r in rows):
        pytest.skip("the saved development runs are not on this machine")
    by_cell = {cell(r): r for r in rows}
    script = lab.tmp / "replay_run.py"
    script.write_text(REPLAY_RUN)

    def command(job, cfg, score_out):
        row = by_cell[(job.entry.label, job.task_id, job.run_index)]
        return [sys.executable, str(script), str(SAVED_RUNS / row["run_id"]), str(score_out), str(row["returncode"])]
    lab.monkeypatch.setattr(lab.ev, "command", command)


def test_the_runner_reproduces_a_saved_development_batch(make_lab):
    original = jsonl(REPO_ROOT / "results" / "eval" / "dev-m8f" / "scores.jsonl")
    lab = make_lab(tasks=sorted({r["task_id"] for r in original}), systems=("single", "fixed", "adaptive"))
    replay(lab, original)
    code, out = lab.run(runs=2, workers=3)
    assert code == 0
    old, new = {cell(r): r for r in original}, {cell(r): r for r in lab.rows()}
    assert set(new) == set(old) and len(lab.rows()) == len(original) == 24
    for key, row in old.items():                        # every field an old row has keeps its value
        assert {k: new[key][k] for k in row if k != "task_set"} == {k: v for k, v in row.items() if k != "task_set"}
        assert (new[key]["attempt"], new[key]["failure_class"]) == (1, "complete")
    attempts = {cell(a): a for a in lab.attempts()}
    assert all(a["class"] == "complete" and a["calls"] == old[key]["calls"] for key, a in attempts.items())
    # 29 calls, 14 from the cache: 12 repeat the run's own calls, 2 were written by an earlier process
    fixed = attempts[("fixed", "meds_dev_hyponatremia", 0)]
    assert (fixed["calls"], fixed["calls_cached"], fixed["calls_cached_cross_run"]) == (29, 14, 2)
    summary = json.loads((lab.out / "summary.json").read_text())
    expected = summarize(original, order=["single", "fixed", "adaptive"])
    assert summary["labels"] == expected["labels"] == ["single", "fixed", "adaptive"]
    for label in summary["labels"]:
        for k in ("n_runs", "n_tasks", "correct", "tokens_median"):
            assert summary["systems"][label][k] == expected["systems"][label][k]
    assert lab.resolved()["sessions"][0]["first_attempts_replaying_cache"] > 0 and "replayed model replies" in out


def test_the_runner_keeps_a_saved_validation_failure_as_a_system_error(make_lab):
    [row] = [r for r in jsonl(REPO_ROOT / "results" / "eval" / "dev-ablation" / "scores.jsonl")
             if r["label"] == "adaptive-no-questions"]
    lab = make_lab(tasks=(row["task_id"],), systems=({"label": "adaptive-no-questions", "system": "adaptive",
                                                      "caps": {"max_questions": 0}},))
    replay(lab, [row])
    code, out = lab.run()
    assert code == 0                                    # a system error is a result: the cell is settled
    [new], [a] = lab.rows(), lab.attempts()
    assert (new["failure_class"], new["status"], new["returncode"], new["error"]) == ("system_error", "failed", 1, "no config")
    assert a["class"] == "system_error" and a["end_role"] == "planner" and a["stopped"] == "error"
    assert a["error"].startswith("LLMValidationError: planner: no valid reply after 3 attempts")


def test_an_after_batch_reports_how_many_runs_replayed_the_paired_batch(make_lab, monkeypatch):
    lab = make_lab(systems=("adaptive",))
    lab.run()
    ablation = {"name": "b-ablation", "after": "b",
                "systems": [{"label": "adaptive-no-answers", "system": "adaptive", "user": "no-answers"}]}
    lab.plan({"adaptive-no-answers/t1/r0": [{"end": "complete", "cached": 2}]})     # t2 replays nothing
    code, out = lab.run(**ablation)
    assert code == 0 and "paired with b: 1 of 2 first attempts replayed replies from the response cache" in out
    assert "response cache differs" not in out
    assert lab.resolved("b-ablation")["sessions"][0]["first_attempts_replaying_cache"] == 1


def test_an_after_batch_on_another_response_cache_is_pointed_out(make_lab, monkeypatch):
    lab = make_lab(systems=("adaptive",))
    lab.run()
    monkeypatch.setenv("CLINFORMA_CACHE_DIR", str(lab.tmp / "another-cache"))
    code, out = lab.run(name="b-ablation", after="b",
                        systems=[{"label": "adaptive-no-answers", "system": "adaptive", "user": "no-answers"}])
    assert code == 0 and "the response cache differs from the one batch b used" in out
    assert str(lab.tmp / "cache") in out and "paired with b: 0 of 2" in out


# ---------------------------------------------------------------------------------------------- planning

def record(label, task, run_index, attempt, cls, **extra) -> dict:
    return {"label": label, "task_id": task, "run_index": run_index, "attempt": attempt, "class": cls, **extra}


def test_plan_jobs_queues_new_cells_and_reruns_in_grid_order():
    ev = load_evaluate()
    entries, tasks = ev.parse_systems(["single", "fixed"]), [Path("a"), Path("b")]
    rows = [{"system": "single", "task_id": "a", "run_index": 0}]              # an old row: no label, no attempt
    attempts = [record("fixed", "a", 0, 1, "infra"), record("single", "b", 0, 1, "infra", calls=4),
                record("single", "b", 0, 2, "infra", calls=4), record("single", "b", 0, 3, "infra_missing", calls=2),
                record("fixed", "b", 0, 1, "crash_system"), record("single", "a", 1, 1, "unscored"),
                record("fixed", "a", 1, 1, "infra_missing", interrupted=True)]
    jobs, states = ev.plan_jobs(entries, tasks, 2, rows, attempts)
    assert states == {("single", "a", 0): "scored", ("fixed", "a", 0): "rerun", ("single", "b", 0): "exhausted",
                      ("fixed", "b", 0): "crash_system", ("single", "a", 1): "unscored", ("fixed", "a", 1): "rerun",
                      ("single", "b", 1): "new", ("fixed", "b", 1): "new"}
    assert list(states) == [(s, t, i) for i in (0, 1) for t in ("a", "b") for s in ("single", "fixed")]
    assert [(j.entry.label, j.task_id, j.run_index, j.attempt) for j in jobs] == [
        ("fixed", "a", 0, 2), ("fixed", "a", 1, 2), ("single", "b", 1, 1), ("fixed", "b", 1, 1)]
    forced, _ = ev.plan_jobs(entries, tasks, 1, rows, attempts, force=True)
    assert [(j.entry.label, j.task_id, j.attempt) for j in forced] == [("single", "a", 1), ("fixed", "a", 2),
                                                                      ("single", "b", 4), ("fixed", "b", 2)]
    assert [j.retry_exhausted for j in forced] == [False, False, True, False]   # --force runs it again: marked so
    retried, again = ev.plan_jobs(entries, tasks, 2, rows, attempts, retry_exhausted=True)
    assert again == states and [j for j in retried if not j.retry_exhausted] == jobs    # the rest as without it
    assert [(j.entry.label, j.task_id, j.run_index, j.attempt, j.retry_exhausted) for j in retried] == [   # grid order
        ("fixed", "a", 0, 2, False), ("single", "b", 0, 4, True), ("fixed", "a", 1, 2, False),
        ("single", "b", 1, 1, False), ("fixed", "b", 1, 1, False)]


def test_plan_jobs_counts_only_attempts_that_got_a_fresh_reply():
    ev = load_evaluate()
    entries, tasks = ev.parse_systems(["single"]), [Path("a"), Path("b"), Path("c")]
    down = [record("single", "a", 0, n, "infra", calls=0, calls_cached=0) for n in (1, 2, 3)]
    replayed = [record("single", "b", 0, 1, "infra", calls=3, calls_cached=0)] + [
        record("single", "b", 0, n, "infra", calls=3, calls_cached=3) for n in (2, 3)]
    capped = [record("single", "c", 0, n, "infra_missing", calls=None) for n in range(1, 7)]
    jobs, states = ev.plan_jobs(entries, tasks, 1, [], down + replayed + capped)
    assert states == {("single", "a", 0): "rerun", ("single", "b", 0): "rerun", ("single", "c", 0): "exhausted"}
    assert [(j.task_id, j.attempt) for j in jobs] == [("a", 4), ("b", 4)]


def test_batch_conflicts_names_what_changed_since_the_first_session():
    ev = load_evaluate()
    cfg = {"task_set": "dev", "llm": {"provider": "claude_code"}, "caps": {"token_cap": 1}, "tools": "mcp",
           "systems": ["single"], "runs": 1, "workers": 2}
    llm = {"single": {"provider": "claude_code", "model": "m", "effort": "low"}}
    resolved = {**cfg, "started": "t", "sessions": [{"llm": llm}]}
    assert ev.batch_conflicts({}, cfg, llm) == []                                   # a new batch
    assert ev.batch_conflicts(resolved, {**cfg, "runs": 3, "workers": 1}, llm) == []
    assert ev.batch_conflicts(resolved, {**cfg, "caps": {"token_cap": 2}, "after": "x"}, llm) == ["caps", "after"]
    changed = {"single": {**llm["single"], "model": "other"}, "fixed": llm["single"]}
    assert ev.batch_conflicts(resolved, cfg, changed) == ["the provider, model or effort of single"]
    assert ev.batch_conflicts({**cfg, "started": "t"}, cfg, changed) == []          # an old file: no model on record


def test_runs_before_is_the_largest_number_of_runs_a_session_used():
    ev = load_evaluate()
    assert ev.runs_before({}) == 0
    assert ev.runs_before({"runs": 2}) == 2                                         # a file from before sessions
    assert ev.runs_before({"runs": 1, "sessions": [{"runs": 1}, {"runs": 3}, {"runs": 2}]}) == 3


def test_guidance_says_what_the_open_cells_mean_and_what_to_do_next():
    ev = load_evaluate()
    assert ev.guidance({"scored": 4}, None, "results/eval/b") == []
    # a session that shows settled counts only says nothing about classes, except that a re-score is due
    blind = ev.guidance({"crash_system": 1, "exhausted": 1, "unscored": 1, "rerun": 1}, None, "x", blind=True)
    assert [line.split(":")[0] for line in blind] == ["unscored", "Run the same command again for the cells that are left."]
    assert ev.guidance({"scored": 3, "rerun": 1}, None, "x") == ["Run the same command again for the cells that are left."]
    [line] = ev.guidance({"new": 2}, "provider_unavailable", "results/eval/b")
    assert "results/eval/b/attempts.jsonl" in line and "Howie" not in line
    assert "python scripts/preflight.py" in line and "live reply" in line       # analysis plan §9
    [line] = ev.guidance({"new": 2}, "provider_unavailable", "results/eval/heldout", heldout=True)
    assert "results/eval/heldout/attempts.jsonl" in line and "names held-out tasks: for Howie's eyes only" in line
    assert "MAX_USD" in ev.guidance({"new": 2}, "max_usd", "x")[0]
    assert "interrupted" in ev.guidance({"new": 2}, "interrupted", "x")[0]
    lines = ev.guidance({"crash_system": 1, "exhausted": 1, "unscored": 1}, None, "x")
    assert [line.split(":")[0] for line in lines] == ["crash_system", "exhausted", "unscored"]
    assert "the same command with --retry-exhausted" in lines[1] and "retry_exhausted" in lines[1]
    assert "python experiments/evaluate.py --score-unscored x" in lines[2] == blind[0]


def test_exit_code_tells_settled_from_open_and_unavailable():
    ev = load_evaluate()
    settled = {("s", "a", 0): "scored", ("s", "b", 0): "crash_system", ("s", "c", 0): "exhausted"}
    assert ev.exit_code(None, settled) == 0
    assert ev.exit_code(None, {**settled, ("s", "d", 0): "rerun"}) == 1
    assert ev.exit_code(None, {**settled, ("s", "d", 0): "new"}) == 1
    assert ev.exit_code(None, {**settled, ("s", "d", 0): "unscored"}) == 1
    assert ev.exit_code(None, {**settled, ("s", "d", 0): "new"}, waiting={("s", "d", 0)}) == 0
    assert ev.exit_code("max_usd", settled) == 1 and ev.exit_code("interrupted", settled) == 1
    assert ev.exit_code("provider_unavailable", settled) == 2


def test_a_bad_command_line_or_config_is_exit_code_3_not_2(lab, capsys):
    with pytest.raises(SystemExit) as e:
        lab.ev.main(["--no-such-flag"])
    assert e.value.code == 3
    capsys.readouterr()
    with pytest.raises(SystemExit) as e:
        lab.ev.main(["--help"])
    assert e.value.code == 0 and "Exit codes: 0" in capsys.readouterr().out
    code, out = lab.run(systems=["single", "single"])
    assert code == 3 and "labels must be unique" in out
    code, out = lab.run(task_set=str(lab.tmp / "no-such-folder"))
    assert code == 3 and "no task folder" in out and lab.started() == []
