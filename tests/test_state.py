"""A run's saved state loads as the run kept it, while the auditor's output is still checked."""
import pytest
from pydantic import ValidationError

from clinforma.agents.schemas import AuditorOutR5, AuditPatient
from clinforma.spec import TaskSpec
from clinforma.state import RunState

EVENTS = [{"time": "2170-03-01 08:00", "code": "HOSPITAL_ADMISSION//EW EMER.//EMERGENCY ROOM", "value": None}]
TWICE = [{"prediction_time": "2170-03-01 08:00", "label": True}, {"prediction_time": "2170-03-01 08:00", "label": True}]


def patient(expected):
    return {"probes": [], "note": "two trigger events in one minute", "events": EVENTS, "expected": expected}


def test_a_repeated_expected_row_is_refused_in_the_auditors_output():
    with pytest.raises(ValidationError, match="distinct prediction times"):
        AuditPatient.model_validate(patient(TWICE))
    with pytest.raises(ValidationError, match="distinct prediction times"):
        AuditorOutR5.model_validate({"patients": [patient([])] * 3 + [{**patient(TWICE), "criteria": [1]}]})


def test_a_saved_state_with_a_corrected_row_given_twice_loads(tmp_path):
    # An expectation_error verdict writes the auditor's corrected rows with model_copy, unvalidated; when the config
    # gives one row twice (two trigger events in one minute), so do the corrected rows, and the audit passes.
    ok = AuditPatient.model_validate(patient([TWICE[0]]))
    state = RunState(run_id="t", system="adaptive", request="r", spec=TaskSpec(request="r"),
                     audit_patients=[ok, ok.model_copy(update={"expected": ok.expected * 2})])
    loaded = RunState.load(state.save(tmp_path))
    assert [len(p.expected) for p in loaded.audit_patients] == [1, 2]
    assert loaded.model_dump() == state.model_dump()
