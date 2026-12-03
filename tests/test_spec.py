import pytest
from pydantic import ValidationError

from clinforma.spec import (
    FIXED_KEYS,
    FieldSource,
    FieldStatus,
    HiddenSpec,
    MustAskItem,
    TaskSpec,
    Timelines,
    default_owner,
    is_valid_key,
    match_key,
    parse_key,
)


def test_fixed_keys_valid_and_owned():
    for k in FIXED_KEYS:
        assert is_valid_key(k)
        assert parse_key(k) == (k, None)
    assert default_owner("outcome.boundary") == "planner"
    assert default_owner("outcome.event") == "specialist"


def test_parametric_keys():
    assert parse_key("codes.heart_failure.threshold") == ("codes.threshold", "heart_failure")
    assert parse_key("codes.heart_failure") == ("codes", "heart_failure")
    assert parse_key("cohort.inclusion.adult") == ("cohort.inclusion", "adult")
    assert default_owner("codes.creatinine.threshold") == "lab"
    assert default_owner("cohort.exclusion.early_death") == "planner"


@pytest.mark.parametrize("bad", ["cohort.inclusion.Heart Failure", "outcome", "codes.", "timing.gap.length", "cohort.inclusion.1abc", ""])
def test_invalid_keys(bad):
    assert not is_valid_key(bad)


def test_match_key():
    cands = {"codes.heart_failure": ["hf", "chf"], "outcome.boundary": [], "cohort.inclusion.adult": ["age"]}
    assert match_key("codes.hf", cands) == "codes.heart_failure"
    assert match_key("codes.heart_failure_codes", cands) == "codes.heart_failure"
    assert match_key("codes.diabetes", cands) is None
    assert match_key("outcome.boundary", cands) == "outcome.boundary"
    assert match_key("outcome.window", cands) is None
    assert match_key("cohort.inclusion.age", cands) == "cohort.inclusion.adult"
    # family must agree
    assert match_key("cohort.inclusion.heart_failure", cands) is None
    assert match_key("not a key", cands) is None


def test_file_models_validate():
    HiddenSpec(task_id="t", fields={"outcome.boundary": {"value": "inclusive", "note": "Day 30 counts."}})
    with pytest.raises(ValidationError):
        HiddenSpec(task_id="t", fields={"outcome.bound": {"value": 1, "note": "xxx"}})
    with pytest.raises(ValidationError):
        MustAskItem(key="codes.Heart", answer="x")
    ok = {"subject_id": 9000001, "events": [{"time": "2170-01-01 00:00", "code": "MEDS_BIRTH"}],
          "expected": [{"prediction_time": "2170-01-02 08:00", "label": True}], "probes": ["outcome.boundary"]}
    tl = Timelines(patients=[ok])
    assert tl.patients[0].expected[0].prediction_time.hour == 8
    with pytest.raises(ValidationError):
        Timelines(patients=[{**ok, "subject_id": 100}])
    with pytest.raises(ValidationError):
        Timelines(patients=[ok, ok])
    with pytest.raises(ValidationError):
        Timelines(patients=[{**ok, "probes": ["outcome.day30"]}])


def test_taskspec_set_and_log():
    s = TaskSpec(request="Predict 30-day readmission")
    s.ensure("outcome.boundary")
    assert s.open_keys() == ["outcome.boundary"]
    s.set("outcome.boundary", "inclusive", status=FieldStatus.CONFIRMED, source=FieldSource.USER, decided_by="user",
          rationale="asked")
    assert s.open_keys() == []
    log = s.decision_log()
    assert log[0]["decided_by"] == "user" and log[0]["source"] == "user"
    assert "outcome.boundary" in s.render()
    assert TaskSpec.model_validate_json(s.model_dump_json()) == s


def test_keys_doc_up_to_date():
    from clinforma.paths import REPO_ROOT
    from clinforma.spec import keys_markdown

    doc = (REPO_ROOT / "docs" / "decision_point_keys.md").read_text()
    assert doc == keys_markdown(), "regenerate: python -m clinforma.spec --markdown > docs/decision_point_keys.md"
    for k in FIXED_KEYS:
        assert f"`{k}`" in doc
