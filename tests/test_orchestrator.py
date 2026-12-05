import json

import pytest

from clinforma.eval.check_task import load_task
from clinforma.eval.scorer import score_run
from clinforma.eval.simulated_user import SimulatedUser
from clinforma.llm import FakeBackend, LLMConfig
from clinforma.orchestrator import run_system
from clinforma.paths import REPO_ROOT
from clinforma.state import Caps, RunState
from clinforma.trace import read_trace
from tests.test_audit import hidden_as_audit

HF = REPO_ROOT / "eval" / "tasks" / "dev" / "hf_readmission_30d"
QUESTION = {
    "key": "outcome.boundary", "question": "Does a readmission exactly 30 days after discharge count?",
    "alternatives": ["day 30 counts", "day 30 does not count"],
    "patient": {"note": "readmitted exactly 30 days after discharge", "events": [
        {"time": "2170-03-04 08:00", "code": "HOSPITAL_DISCHARGE//HOME", "value": None},
        {"time": "2170-04-03 08:00", "code": "HOSPITAL_ADMISSION//EW EMER.//EMERGENCY ROOM", "value": None}]},
    "outcomes": ["positive", "negative"],
}


def single_script(task, final_config):
    patients = [p.model_dump() for p in hidden_as_audit(task)]
    spec = [{"key": "outcome.boundary", "value": "day 30 counts", "source": "user", "rationale": "asked", "evidence": []}]
    return [
        {"thought": "find HF codes", "action": "lookup_codes", "args": {"query": "heart failure", "prefix": "DIAGNOSIS"}},
        {"thought": "boundary is open", "action": "ask_user", "args": QUESTION},
        {"thought": "same label question", "action": "ask_user",
         "args": {**QUESTION, "key": "outcome.censoring", "outcomes": ["negative", "negative"]}},
        {"thought": "draft", "action": "run_config", "args": {"config_yaml": "predicates: {}\n"}},
        {"thought": "fixed", "action": "run_config", "args": {"config_yaml": final_config}},
        {"thought": "test", "action": "test_config", "args": {"config_yaml": final_config, "patients": patients}},
        {"thought": "done", "action": "finish", "args": {},
         "final": {"spec": spec, "config_yaml": final_config, "summary": "HF readmission"}},
    ]


@pytest.mark.demo_data
def test_single_end_to_end_with_fake_llm(tmp_path):
    task = load_task(HF)
    backend = FakeBackend(single_script(task, task.reference_yaml))
    state = run_system("single", task.request, user=SimulatedUser(task.hidden_spec),
                       llm_cfg=LLMConfig(provider="fake", model="fake"), caps=Caps(), task_id=task.task_id,
                       use_cache=False, tools_backend="local", run_dir=tmp_path / "run", backend=backend)
    assert state.status == "done" and state.stopped == "finish"
    assert [q.draft.key for q in state.questions] == ["outcome.boundary"]
    assert state.questions[0].answer == task.hidden_spec.fields["outcome.boundary"].note
    assert len(state.rejected_questions) == 1
    assert state.pre_audit_config == task.reference_yaml and state.audit_reports[0].all_passed
    assert state.spec.fields["outcome.boundary"].source.value == "user"
    # the answer to the boundary question reached the next prompt
    assert task.hidden_spec.fields["outcome.boundary"].note in backend.calls[2]["prompt"]
    # checkpoint and trace
    saved = RunState.load(tmp_path / "run")
    assert saved.final_config == task.reference_yaml and saved.usage["total"]["calls"] == 7
    kinds = {r["kind"] for r in read_trace(tmp_path / "run")}
    assert {"run_start", "llm_call", "tool_call", "tool_step", "question", "answer", "audit", "node", "run_end"} <= kinds
    s = score_run(task, state)
    assert s.status == "correct" and s.recall == pytest.approx(1 / 3) and s.precision == 1.0
    assert s.audit_agree == 1.0 and s.repaired is False and s.regressed is False


@pytest.mark.demo_data
def test_budget_stop_returns_best_config(tmp_path):
    task = load_task(HF)
    backend = FakeBackend(single_script(task, task.reference_yaml))
    state = run_system("single", task.request, user=SimulatedUser(task.hidden_spec),
                       llm_cfg=LLMConfig(provider="fake", model="fake"), caps=Caps(token_cap=1),
                       task_id=task.task_id, use_cache=False, tools_backend="local", run_dir=tmp_path / "r", backend=backend)
    assert state.stopped == "budget" and state.status == "done"
    assert len(backend.calls) == 1 and state.final_config is None


@pytest.mark.demo_data
def test_single_agent_sees_the_vacuous_bound_lint_once(tmp_path):
    """r2's shared lint: a value bound that every recorded value passes only drops results without a number; the
    single agent is told once at finish and may keep its config by finishing again."""
    task = load_task(HF)
    cfg = task.reference_yaml.replace("predicates:\n", "predicates:\n  hb: {code: LAB//RESULT//51222//g/dL, value_min: 0}\n", 1)
    script = single_script(task, cfg)
    backend = FakeBackend(script + [script[-1]])
    state = run_system("single", task.request, user=SimulatedUser(task.hidden_spec),
                       llm_cfg=LLMConfig(provider="fake", model="fake"), caps=Caps(), task_id=task.task_id,
                       use_cache=False, tools_backend="local", run_dir=tmp_path / "run", backend=backend)
    assert state.stopped == "finish" and state.final_config == cfg
    lint = [r for r in read_trace(tmp_path / "run") if r["kind"] == "lint"]
    assert len(lint) == 1 and "`hb` has value_min 0" in lint[0]["problems"][0]
    assert "Code checked your config" in backend.calls[-1]["prompt"]
