"""The demo runtime: a run in a thread that waits for the UI's answers, replay files and UI tables."""
import json
import time

import pytest

from clinforma.eval.check_task import load_task
from clinforma.live import (LiveRun, audit_rows, cohort_summary, cost_summary, load_replay, progress, save_replay,
                            spec_rows, state_at, triage_rows)
from clinforma.llm import FakeBackend, LLMConfig
from clinforma.state import Caps
from tests.test_workflow import HF, Scripted


@pytest.fixture(scope="module")
def task():
    return load_task(HF)


def wait_for(cond, timeout=60):
    t0 = time.time()
    while not cond():
        assert time.time() - t0 < timeout, "timed out"
        time.sleep(0.05)


@pytest.mark.demo_data
def test_live_run_pauses_for_the_ui_and_replays(task, tmp_path):
    from clinforma.eval.mutation import mutants

    wrong = next(m for m in mutants(task.reference_yaml)
                 if m.id.startswith("flip_inclusive:windows.target.end_inclusive")).yaml
    run = LiveRun("adaptive", task.request, llm_cfg=LLMConfig(provider="fake", model="fake"), caps=Caps(),
                  tools_backend="local", backend=FakeBackend(Scripted(task, wrong, task.reference_yaml)),
                  run_dir=tmp_path / "run").start()
    wait_for(lambda: run.pending is not None)
    q = run.pending.draft
    assert q.key == "outcome.boundary" and run.running
    assert [s for s, st in progress(run.events, "adaptive") if st == "done"] == ["triage", "proposals"]
    assert run.answer(q.alternatives[0]) and not run.answer("twice")
    wait_for(lambda: not run.running)
    assert run.error is None and run.state.stopped == "audit_pass"
    st = run.snapshot()
    assert st.questions[0].answer == q.alternatives[0]
    assert [s for s, x in progress(run.events, "adaptive") if x == "done"] == \
        ["triage", "proposals", "questions", "implement+audit", "repair", "done"]

    # UI tables
    keys = [r["key"] for r in spec_rows(st)]
    assert keys[0] == "cohort.trigger" and "codes.heart_failure" in keys
    called, skipped = triage_rows(st)
    assert [c["specialist"] for c in called] == ["cardiology"] and len(skipped) == 4
    first, last = audit_rows(st, 0), audit_rows(st, -1)
    assert any(r["pass"] == "FAIL" for r in first) and all(r["pass"] == "PASS" for r in last)
    coh = cohort_summary(st)
    assert coh["samples"] > 0 and 0 < coh["prevalence"] < 1
    assert cost_summary(st, run.events)["llm calls"] == sum(e["kind"] == "llm_call" for e in run.events)

    # replay: demo rows are dropped, synthetic patients and counts stay
    rep = load_replay(save_replay(run.run_dir, tmp_path / "replay"))
    assert rep.state.final_config == st.final_config and len(rep.events) == len(run.events)
    text = (tmp_path / "replay" / "trace.jsonl").read_text()
    assert all(not (json.loads(x).get("result") or {}).get("rows") for x in text.splitlines()
               if json.loads(x)["kind"] == "tool_call")
    assert state_at(rep, 0)["triage"] is False and state_at(rep, len(rep.events))["done"] is True
    assert state_at(rep, len(rep.events))["audits"] == 2


@pytest.mark.demo_data
def test_cancel_stops_a_run_waiting_for_an_answer(task, tmp_path):
    run = LiveRun("adaptive", task.request, llm_cfg=LLMConfig(provider="fake", model="fake"), caps=Caps(),
                  tools_backend="local", backend=FakeBackend(Scripted(task, task.reference_yaml, task.reference_yaml)),
                  run_dir=tmp_path / "run").start()
    wait_for(lambda: run.pending is not None)
    run.cancel()
    wait_for(lambda: not run.running)
    assert run.error and "stopped" in run.error


def test_review_rows_show_each_verdict_and_its_route():
    from clinforma.live import review_rows

    events = [
        {"kind": "review", "round": 1, "by": "auditor", "verdicts": [
            {"patient": 4, "category": "expectation_error", "key": "cohort.inclusion.adult",
             "explanation": "born 6571 days before", "sent_to": "auditor"},
            {"patient": 5, "category": "spec_ambiguity", "key": "outcome.censoring", "explanation": "unclear",
             "sent_to": "planner"}]},
        {"kind": "review", "round": 2, "by": "specialists",
         "issues": [{"by": "cardiology", "key": None, "problem": "I11.0 missing"}]},
        {"kind": "audit", "round": 1},
    ]
    assert review_rows(events, 1) == [
        {"#": 5, "verdict": "expectation error", "key": "cohort.inclusion.adult", "why": "born 6571 days before",
         "sent to": "auditor"},
        {"#": 6, "verdict": "spec ambiguity", "key": "outcome.censoring", "why": "unclear", "sent to": "planner"}]
    assert review_rows(events, 2) == [{"#": None, "verdict": "review by cardiology", "key": "general",
                                       "why": "I11.0 missing", "sent to": "implementer"}]
    assert review_rows(events, 3) == []


def test_audit_patients_are_numbered_from_1_on_screen():
    """The tiles, the table of every patient and the failure review all count from 1, so Patient 1 is the
    first question's patient (Question 1); the run itself keeps the 0-based index."""
    from types import SimpleNamespace as NS

    from clinforma.demo_ui import audit_tiles_html

    res = [NS(index=i, passed=True, probes=["outcome.boundary"], note=f"note {i}", expected=[], actual=[])
           for i in range(2)]
    rep = NS(results=res, n_passed=2, n_patients=2, ok=True)
    html = audit_tiles_html(rep)
    assert "<span>Patient 1</span>" in html and "<span>Patient 2</span>" in html and "Patient 0" not in html
    st = NS(audit_reports=[rep])
    assert [r["#"] for r in audit_rows(st, 0)] == [1, 2]


def test_the_tracker_shows_the_resolve_step_only_when_it_ran():
    ran = [{"kind": "node", "node": n} for n in ("triage", "proposals", "questions", "resolve")]
    assert progress(ran, "adaptive")[2:5] == [("questions", "done"), ("resolve", "done"), ("implement+audit", "active")]
    skipped = [{"kind": "node", "node": n} for n in ("triage", "proposals", "questions")]
    assert progress(skipped, "fixed")[3:5] == [("resolve", "todo"), ("implement+audit", "active")]
