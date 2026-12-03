import pytest
from pydantic import ValidationError

from clinforma.agents.questions import NO_PREFERENCE, QuestionDesk, ScriptedUser
from clinforma.agents.schemas import AuditPatient, FieldValue, QuestionDraft
from clinforma.eval.check_task import load_task
from clinforma.eval.simulated_user import SimulatedUser
from clinforma.paths import REPO_ROOT
from clinforma.trace import Trace

HF = REPO_ROOT / "eval" / "tasks" / "dev" / "hf_readmission_30d"


def q(key="outcome.boundary", outcomes=("positive", "negative"), alts=("day 30 counts", "day 30 does not count"),
      code="HOSPITAL_DISCHARGE//HOME"):
    return QuestionDraft(
        key=key, question="Is a readmission on exactly day 30 positive?", alternatives=list(alts),
        patient={"note": "readmitted exactly 30 days after discharge",
                 "events": [{"time": "2170-03-04 08:00", "code": code}]},
        outcomes=list(outcomes))


def test_question_schema_rejects_bad_key_and_time():
    with pytest.raises(ValidationError):
        q(key="outcome.day30")
    with pytest.raises(ValidationError):
        QuestionDraft(key="outcome.boundary", question="?", alternatives=["a", "b"],
                      patient={"note": "n", "events": [{"time": "March 4", "code": "MEDS_BIRTH"}]},
                      outcomes=["positive", "negative"])


def test_desk_accepts_and_answers():
    user = ScriptedUser({"outcome.boundary": "Day 30 counts."})
    tr = Trace()
    desk = QuestionDesk(user, cap=2, known_codes=frozenset({"HOSPITAL_DISCHARGE//HOME"}), trace=tr)
    ans, err = desk.ask(q(), "planner")
    assert (ans, err) == ("Day 30 counts.", None)
    assert desk.asked_keys() == ["outcome.boundary"] and desk.remaining == 1
    assert [r["kind"] for r in tr.records] == ["question", "answer"]


@pytest.mark.parametrize("kwargs, reason", [
    ({"outcomes": ("negative", "negative")}, "would not change a label"),
    ({"alts": ("same", "Same")}, "must be different"),
    ({"code": "HOSPITAL_DISCHARGE//NOWHERE"}, "not in the demo vocabulary"),
])
def test_desk_rejects_invalid(kwargs, reason):
    desk = QuestionDesk(ScriptedUser(), cap=4, known_codes=frozenset({"HOSPITAL_DISCHARGE//HOME"}))
    ans, err = desk.ask(q(**kwargs), "single")
    assert ans is None and reason in err
    assert desk.asked == [] and len(desk.rejected) == 1


def test_desk_cap_and_repeats():
    desk = QuestionDesk(ScriptedUser(), cap=1)
    assert desk.ask(q(), "a")[0] == NO_PREFERENCE
    _, err = desk.ask(q(), "a")
    assert "cap" in err and "already asked" in err


def test_simulated_user_uses_hidden_notes():
    task = load_task(HF)
    user = SimulatedUser(task.hidden_spec)
    assert user.ask(q()) == task.hidden_spec.fields["outcome.boundary"].note
    assert user.ask(q(key="cohort.exclusion.dialysis")) == NO_PREFERENCE
    assert [e["matched_key"] for e in user.log] == ["outcome.boundary", None]


def test_uninformative_user_gives_no_preference_but_logs_the_match():
    # The "no answers" ablation: every question is answered, but no answer carries information.
    task = load_task(HF)
    user = SimulatedUser(task.hidden_spec, informative=False)
    assert user.ask(q()) == NO_PREFERENCE
    assert user.ask(q(key="cohort.exclusion.dialysis")) == NO_PREFERENCE
    assert [e["matched_key"] for e in user.log] == ["outcome.boundary", None]
    assert SimulatedUser(task.hidden_spec).informative is True


def test_audit_patient_and_field_value_validation():
    p = AuditPatient(probes=["outcome.boundary"], note="n",
                     events=[{"time": "2170-03-04 08:00", "code": "MEDS_BIRTH"}],
                     expected=[{"prediction_time": "2170-03-04 08:00", "label": True}])
    assert p.expected[0].label is True
    with pytest.raises(ValidationError):
        AuditPatient(probes=[], note="n", events=[{"time": "2170-03-04 08:00", "code": "X"}],
                     expected=[{"prediction_time": "2170-03-04 08:00", "label": True},
                               {"prediction_time": "2170-03-04 08:00", "label": False}])
    with pytest.raises(ValidationError):
        FieldValue(key="timing.when", value="v", source="default")
