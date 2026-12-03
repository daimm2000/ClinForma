import pytest

from clinforma.agents.schemas import AuditPatient
from clinforma.audit import run_audit
from clinforma.eval.check_task import load_task
from clinforma.paths import REPO_ROOT
from clinforma.tools.client import ToolClient

HF = REPO_ROOT / "eval" / "tasks" / "dev" / "hf_readmission_30d"


def hidden_as_audit(task):
    return [AuditPatient(probes=p.probes, note=p.note, events=[e.model_dump(exclude={"text"}) for e in p.events],
                         expected=[{"prediction_time": e.prediction_time.strftime("%Y-%m-%d %H:%M"), "label": e.label}
                                   for e in p.expected])
            for p in task.timelines.patients]


@pytest.mark.demo_data
def test_reference_passes_its_own_patients_and_flags_a_wrong_expectation():
    task = load_task(HF)
    patients = hidden_as_audit(task)
    with ToolClient("local") as tc:
        rep = run_audit(task.reference_yaml, patients, tc)
        assert rep.ok and rep.all_passed, rep.summary()
        flipped = [p.model_copy(deep=True) for p in patients]
        target = next(i for i, p in enumerate(flipped) if p.expected)
        flipped[target].expected[0].label = not flipped[target].expected[0].label
        rep2 = run_audit(task.reference_yaml, flipped, tc)
    assert rep2.ok and rep2.n_passed == rep2.n_patients - 1
    bad = rep2.failures()[0]
    assert bad.index == target and "expected" in bad.diff


@pytest.mark.demo_data
def test_invalid_patients_and_broken_config():
    task = load_task(HF)
    bad = [AuditPatient(probes=[], note="n", events=[{"time": "2170-01-01 00:00", "code": "NOT_A_CODE"}], expected=[])]
    with ToolClient("local") as tc:
        rep = run_audit(task.reference_yaml, bad, tc)
        assert not rep.ok and "NOT_A_CODE" in rep.error
        rep2 = run_audit("predicates: {}\n", hidden_as_audit(task), tc)
    assert not rep2.ok and "config failed" in rep2.error
