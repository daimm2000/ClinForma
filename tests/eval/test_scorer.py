import pytest

from clinforma.agents.questions import AskedQuestion, RejectedQuestion
from clinforma.agents.schemas import QuestionDraft
from clinforma.eval.check_task import load_task
from clinforma.eval.mutation import mutants
from clinforma.eval.scorer import clarification, score_run
from clinforma.paths import REPO_ROOT
from clinforma.spec import TaskSpec
from clinforma.state import RunState
from tests.test_audit import hidden_as_audit

HF = REPO_ROOT / "eval" / "tasks" / "dev" / "hf_readmission_30d"


def asked(key):
    d = QuestionDraft(key=key, question="?", alternatives=["a", "b"],
                      patient={"note": "n", "events": [{"time": "2170-01-01 00:00", "code": "MEDS_BIRTH"}]},
                      outcomes=["positive", "negative"])
    return AskedQuestion(draft=d, asked_by="planner", answer="x")


def state(task, config, **kw):
    return RunState(run_id="r1", system="single", request=task.request, task_id=task.task_id,
                    spec=TaskSpec(request=task.request), final_config=config, status="done", **kw)


@pytest.fixture(scope="module")
def task():
    return load_task(HF)


@pytest.fixture(scope="module")
def wrong_config(task):
    # the day-30 boundary flip changes a hidden patient's label
    m = next(m for m in mutants(task.reference_yaml) if m.id.startswith("flip_inclusive:windows.target.end_inclusive"))
    return m.yaml


@pytest.mark.demo_data
def test_reference_is_correct(task):
    s = score_run(task, state(task, task.reference_yaml, usage={"total": {"tokens": 10, "calls": 2}}))
    assert s.status == "correct" and s.correct and s.demo_equal and s.hidden_equal and s.jaccard == 1.0
    assert s.demo_rows == s.ref_rows > 0 and s.tokens == 10 and s.calls == 2


@pytest.mark.demo_data
def test_mutant_runs_but_wrong(task, wrong_config):
    s = score_run(task, state(task, wrong_config))
    assert s.status == "runs_but_wrong" and s.runs and not s.hidden_equal and s.hidden_failed >= 1
    assert s.details["hidden_diffs"]


@pytest.mark.demo_data
@pytest.mark.parametrize("config", [None, "predicates: {}\n"])
def test_failed(task, config):
    s = score_run(task, state(task, config))
    assert s.status == "failed" and not s.runs and s.error


@pytest.mark.demo_data
def test_audit_quality_and_repair(task, wrong_config):
    st = state(task, task.reference_yaml, pre_audit_config=wrong_config, audit_patients=hidden_as_audit(task),
               questions=[asked("outcome.boundary"), asked("cohort.sampling")],
               rejected_questions=[RejectedQuestion(draft={}, asked_by="x", reason="same label")])
    s = score_run(task, st)
    assert s.audit_n == len(task.timelines.patients) and s.audit_agree == 1.0
    assert s.pre_audit_correct is False and s.repaired is True and s.regressed is False
    assert s.n_questions == 2 and s.n_rejected == 1
    assert s.recall == pytest.approx(1 / 3) and s.precision == pytest.approx(1 / 2)


def test_clarification_matching(task):
    matched, recall, precision = clarification(task, ["codes.hf", "outcome.censoring", "timing.gap"])
    assert matched["codes.hf"] == "codes.heart_failure"
    assert recall == pytest.approx(2 / 3) and precision == pytest.approx(2 / 3)
    assert clarification(task, []) == ({}, 0.0, None)
