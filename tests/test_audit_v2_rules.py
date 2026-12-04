"""Auditor v2: record structures, facts, statements, schemas and the writer's code checks (pure; no LLM, no ACES)."""

from collections import Counter
from datetime import datetime, timedelta

import pytest
from pydantic import ValidationError

from clinforma.agents.schemas import AuditPatient, TimelineEvent
from clinforma.variants.audit_v2 import rules as R
from clinforma.variants.audit_v2.schemas import (RecordAuditOut, RecordPatient, RuleUse, WaveReviewOut,
                                                 WaveVerdict)

HA, HD, DIED = "HOSPITAL_ADMISSION//EW EMER.//EMERGENCY ROOM", "HOSPITAL_DISCHARGE//HOME", "HOSPITAL_DISCHARGE//DIED"
IA, ID = "ICU_ADMISSION//Medical Intensive Care Unit (MICU)", "ICU_DISCHARGE//Medical Intensive Care Unit (MICU)"
IA2, ID2 = "ICU_ADMISSION//Coronary Care Unit (CCU)", "ICU_DISCHARGE//Coronary Care Unit (CCU)"
LAB = "LAB//RESULT//50912//mg/dL"
B = ("2080-01-01 00:00", "MEDS_BIRTH")
KIND_CODES = {"hospital": (HA, HD), "icu": (IA, ID)}
KC = frozenset({HA, HD, DIED, IA, ID, IA2, ID2, LAB, "MEDS_BIRTH", "MEDS_DEATH"})


def T(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%d %H:%M")


def ev(*pairs):
    return R.timed([TimelineEvent(time=t, code=c) for t, c in pairs])


def events(*pairs):
    return [{"time": t, "code": c, "value": None} for t, c in pairs]


# ---------------------------------------------------------------------------------------------- structures

@pytest.mark.parametrize("kind", ["hospital", "icu"])
def test_death_without_discharge(kind):
    a, e = KIND_CODES[kind]
    assert R.open_death(ev(B, ("2150-01-10 08:00", a), ("2150-01-12 08:00", "MEDS_DEATH")), kind) == (
        T("2150-01-10 08:00"), T("2150-01-12 08:00"))
    # near miss: the death is followed by the stay's end record
    assert R.open_death(ev(B, ("2150-01-10 08:00", a), ("2150-01-12 08:00", "MEDS_DEATH"),
                           ("2150-01-12 08:30", e)), kind) is None
    # the end record at the death's minute also closes the stay
    assert R.open_death(ev(B, ("2150-01-10 08:00", a), ("2150-01-12 08:00", "MEDS_DEATH"),
                           ("2150-01-12 08:00", e)), kind) is None
    # the stay ended before the death
    assert R.open_death(ev(B, ("2150-01-10 08:00", a), ("2150-01-11 08:00", e),
                           ("2150-01-12 08:00", "MEDS_DEATH")), kind) is None
    assert R.open_death(ev(B, ("2150-01-12 08:00", "MEDS_DEATH")), kind) is None             # no admission
    assert R.open_death(ev(B, ("2150-01-10 08:00", a)), kind) is None                         # no death
    # the latest admission before the death counts: an earlier closed stay does not matter
    assert R.open_death(ev(B, ("2150-01-01 08:00", a), ("2150-01-03 08:00", e), ("2150-01-10 08:00", a),
                           ("2150-01-12 08:00", "MEDS_DEATH")), kind) == (T("2150-01-10 08:00"), T("2150-01-12 08:00"))


def test_records_of_one_kind_ignore_the_other_kind():
    # an ICU death whose record has only a hospital discharge after it is a rule-A record for ICU stays
    icu = ev(B, ("2160-03-01 06:00", HA), ("2160-03-01 10:00", IA), ("2160-03-05 03:00", "MEDS_DEATH"),
             ("2160-03-05 03:00", DIED))
    assert R.has_record("A", "death_without_discharge", "icu", icu)
    assert not R.has_record("A", "death_without_discharge", "hospital", icu)
    # a second ICU admission while the first ICU stay is open; the hospital stay is single
    two = ev(B, ("2160-03-01 06:00", HA), ("2160-03-01 10:00", IA), ("2160-03-02 20:00", IA2),
             ("2160-03-05 10:00", ID), ("2160-03-07 10:00", ID2), ("2160-03-09 10:00", HD))
    assert R.admitted_again_while_open(two, "icu") and not R.admitted_again_while_open(two, "hospital")


@pytest.mark.parametrize("kind", ["hospital", "icu"])
def test_admitted_again_while_open(kind):
    a, e = KIND_CODES[kind]
    assert R.admitted_again_while_open(ev(B, ("2150-01-10 08:00", a), ("2150-01-11 14:00", a),
                                          ("2150-01-15 08:00", e)), kind)
    # near miss: two admissions at the same minute
    assert not R.admitted_again_while_open(ev(B, ("2150-01-10 08:00", a), ("2150-01-10 08:00", a),
                                              ("2150-01-15 08:00", e)), kind)
    # near miss: an end record closes stay 1 before the second admission, or at its minute
    assert not R.admitted_again_while_open(ev(B, ("2150-01-10 08:00", a), ("2150-01-11 08:00", e),
                                              ("2150-01-11 14:00", a), ("2150-01-15 08:00", e)), kind)
    assert not R.admitted_again_while_open(ev(B, ("2150-01-10 08:00", a), ("2150-01-11 14:00", e),
                                              ("2150-01-11 14:00", a), ("2150-01-15 08:00", e)), kind)
    # a death between the admissions
    assert not R.admitted_again_while_open(ev(B, ("2150-01-10 08:00", a), ("2150-01-11 08:00", "MEDS_DEATH"),
                                              ("2150-01-11 14:00", a)), kind)
    assert not R.admitted_again_while_open(ev(B, ("2150-01-10 08:00", a), ("2150-01-15 08:00", e)), kind)


@pytest.mark.parametrize("kind", ["hospital", "icu"])
def test_first_stay_records(kind):
    a, e = KIND_CODES[kind]
    handover = ev(B, ("2150-01-10 08:00", a), ("2150-01-15 10:00", e), ("2150-01-15 10:00", a),
                  ("2150-01-20 10:00", e))
    overlap = ev(B, ("2150-01-10 08:00", a), ("2150-01-13 08:00", a), ("2150-01-15 10:00", e),
                 ("2150-01-20 10:00", e))
    second = ev(B, ("2150-01-10 08:00", a), ("2150-01-15 10:00", e), ("2150-01-16 10:00", e))
    assert R.first_stay(handover, kind) == (T("2150-01-10 08:00"), T("2150-01-15 10:00"))
    assert R.has_record("C", "admitted_at_discharge_minute", kind, handover)
    assert not R.has_record("C", "admitted_again_while_open", kind, handover)
    assert not R.has_record("C", "second_discharge", kind, handover)
    assert R.has_record("C", "admitted_again_while_open", kind, overlap)
    assert not R.has_record("C", "admitted_at_discharge_minute", kind, overlap)
    assert R.has_record("C", "second_discharge", kind, second) and R.second_end(second, kind) == T("2150-01-16 10:00")
    assert not R.has_record("C", "admitted_again_while_open", kind, second)
    # near miss: the handover is on a later stay, not on the first stay
    later = ev(B, ("2150-01-10 08:00", a), ("2150-01-15 10:00", e), ("2150-02-01 08:00", a),
               ("2150-02-05 10:00", e), ("2150-02-05 10:00", a), ("2150-02-09 10:00", e))
    assert not R.has_record("C", "admitted_at_discharge_minute", kind, later)
    # an admission between the two end records makes the second one an ordinary end record
    assert R.second_end(ev(B, ("2150-01-10 08:00", a), ("2150-01-15 10:00", e), ("2150-01-15 12:00", a),
                           ("2150-01-16 10:00", e)), kind) is None
    # no end record after the first admission: no first stay
    assert R.first_stay(ev(B, ("2150-01-10 08:00", a)), kind) is None
    assert not R.has_record("C", "admitted_at_discharge_minute", kind, ev(B, ("2150-01-10 08:00", a)))


def test_structure_messages_name_the_kind():
    assert R.structure_message(2, "A", "death_without_discharge", "icu") == (
        "patients[2] (rule A, ICU stay): no death during an open ICU stay with no ICU end record after it")
    assert R.structure_message(0, "B", "admitted_again_while_open", "hospital") == (
        "patients[0] (rule B, hospital stay): no second hospital admission while the first hospital stay is open")


# ---------------------------------------------------------------------------------------------- facts

def first_wave():
    return [
        AuditPatient(probes=[], note="at end", events=events(B, ("2150-01-10 08:00", HA), ("2150-01-15 10:00", HD),
                                                             ("2150-01-25 10:00", "MEDS_DEATH")),
                     expected=[{"prediction_time": "2150-01-15 10:00", "label": False}]),
        AuditPatient(probes=[], note="inside icu", events=events(B, ("2160-03-01 06:00", HA), ("2160-03-01 10:00", IA),
                                                                 ("2160-03-04 10:00", ID), ("2160-03-06 10:00", HD)),
                     expected=[{"prediction_time": "2160-03-02 10:00", "label": False}]),
        AuditPatient(probes=[], note="excluded", events=events(B, ("2150-01-10 08:00", HA)), expected=[]),
    ]


def test_facts_anchors_gate_and_death_after():
    f = R.compute_facts(first_wave())
    assert (f.n_patients, f.n_rows) == (3, 2)
    assert f.anchor_set("hospital") == {"at_end", "inside"} and f.anchor_set("icu") == {"inside"}
    assert f.anchors["hospital"] == Counter({"at_end": 1, "inside": 1})
    assert f.every_stay is None
    assert f.death_after_min == timedelta(days=10)
    two = first_wave() + [AuditPatient(probes=[], note="two stays", events=events(
        B, ("2150-01-10 08:00", HA), ("2150-01-15 10:00", HD), ("2150-03-10 08:00", HA), ("2150-03-15 10:00", HD)),
        expected=[{"prediction_time": "2150-01-15 10:00", "label": False},
                  {"prediction_time": "2150-03-15 10:00", "label": False}])]
    assert R.compute_facts(two).every_stay == 3
    # two admissions but one row: not the gate
    one = first_wave() + [two[-1].model_copy(update={"expected": two[-1].expected[:1]})]
    assert R.compute_facts(one).every_stay is None


def test_facts_text():
    text = R.facts_text(R.compute_facts(first_wave()))
    assert text.splitlines() == [
        "# Facts from the team's other test patients (computed by code)",
        "- 3 patients with 2 expected rows; the config passed all of them.",
        "- Where prediction times sit: inside a hospital stay (1 row); at a hospital end record (1 row); "
        "inside an ICU stay (1 row).",
        "- Rows for more than one stay of one patient: none.",
        "- The earliest death after a prediction time that still kept its row came 10 days after it.",
    ]
    f = R.Facts(n_patients=1, n_rows=0, every_stay=4)
    lines = R.facts_text(f).splitlines()
    assert lines[2] == "- Where prediction times sit: neither inside a stay nor at a stay's end record."
    assert lines[3] == ("- Rows for more than one stay of one patient: yes (patient #4), so the spec samples every "
                        "stay and rule C does not apply.")
    assert len(lines) == 4


def test_fmt_delta():
    assert [R.fmt_delta(timedelta(minutes=m)) for m in (2850, 13800, 4320, 1440, 60, 30, 61)] == [
        "47 hours 30 minutes", "230 hours", "3 days", "1 day", "1 hour", "30 minutes", "1 hour 1 minute"]


def test_mentions_stays():
    assert R.mentions_stays("the index admission's discharge time") == "admission"
    assert R.mentions_stays("each ICU stay") == "ICU"
    assert R.mentions_stays("code HOSPITAL_DISCHARGE//DIED") == "HOSPITAL_DISCHARGE"
    for word in ("readmitted", "discharged", "inpatient", "hospitalization", "admitted", "intensive care", "stays"):
        assert R.mentions_stays(f"x {word} y") is not None, word
    for text in ("sodium below 135 mEq/L", "drug administered", "ICU_CHART//220645//mEq/L", "outstayed", ""):
        assert R.mentions_stays(text) is None, text


# ---------------------------------------------------------------------------------------------- statements

def rp(**kw):
    base = {"rule": "A", "record": "death_without_discharge", "stay": "hospital", "probes": [], "note": "n",
            "events": events(B, ("2150-01-10 08:00", HA), ("2150-01-12 08:00", "MEDS_DEATH"), ("2150-01-11 08:00", LAB))}
    return RecordPatient.model_validate({**base, **kw})


def test_holds_checks_only_existence():
    p = rp(sample_at=["2150-01-15 10:00"], no_sample_at=["2150-01-16 10:00"])
    assert R.holds([("2150-01-15 10:00", True)], p)
    assert R.holds([("2150-01-15 10:00", False), ("2150-01-15 10:00", False), ("2150-02-01 00:00", True)], p)
    assert not R.holds([], p)
    assert not R.holds([("2150-01-15 10:00", True), ("2150-01-16 10:00", False)], p)
    none = rp(no_samples=True)
    assert R.holds([], none) and not R.holds([("2150-01-15 10:00", False)], none)
    only_not = rp(no_sample_at=["2150-01-16 10:00"])
    assert R.holds([], only_not) and R.holds([("2150-01-15 10:00", True)], only_not)


# ---------------------------------------------------------------------------------------------- schemas

def test_record_patient_validators():
    assert rp(sample_at=["2150-01-11 08:00"]).sample_at == ["2150-01-11 08:00"]
    bad = [
        {"sample_at": ["2150-13-11 08:00"]},                                   # not a time
        {"sample_at": ["2150-01-11 08:00", "2150-01-11 08:00"]},              # not distinct
        {"sample_at": ["2150-01-11 08:00"], "no_sample_at": ["2150-01-11 08:00"]},   # not disjoint
        {"no_samples": True, "sample_at": ["2150-01-11 08:00"]},              # no_samples with a list
        {},                                                                     # no statement
        {"sample_at": ["2150-01-11 08:00"], "probes": ["not.a.key"]},
        {"sample_at": ["2150-01-11 08:00"], "rule": "D"},
        {"sample_at": ["2150-01-11 08:00"], "record": "something_else"},
        {"sample_at": ["2150-01-11 08:00"], "stay": "ward"},
        {"sample_at": ["2150-01-11 08:00"], "events": []},
        {"sample_at": ["2150-01-11 08:00"], "label": True},                   # extra field
    ]
    for kw in bad:
        with pytest.raises(ValidationError):
            rp(**kw)


def test_audit_out_and_verdict_validators():
    p = rp(no_samples=True).model_dump()
    rules = [{"rule": x, "applies": True, "reason": "r"} for x in "ABC"]
    assert len(RecordAuditOut.model_validate({"rules": rules, "patients": [p] * 8}).patients) == 8
    with pytest.raises(ValidationError):
        RecordAuditOut.model_validate({"rules": rules, "patients": [p] * 9})
    with pytest.raises(ValidationError):
        RuleUse.model_validate({"rule": "A", "applies": True})
    assert WaveVerdict(patient=0, verdict="drop", key="outcome.boundary", reason="r").verdict == "drop"
    for kw in ({"key": "nonsense"}, {"verdict": "expectation_error"}):
        with pytest.raises(ValidationError):
            WaveVerdict.model_validate({"patient": 0, "verdict": "config_bug", "key": "timing.gap", "reason": "r", **kw})
    assert WaveReviewOut.model_validate({"verdicts": []}).verdicts == []


# ---------------------------------------------------------------------------------------------- writer checks

AT_END = R.Facts(n_patients=7, n_rows=6, anchors={"hospital": Counter({"at_end": 6}), "icu": Counter()},
                 death_after_min=timedelta(hours=230))
INSIDE = R.Facts(n_patients=9, n_rows=7, anchors={"hospital": Counter({"inside": 6}), "icu": Counter({"inside": 7})},
                 every_stay=7, death_after_min=timedelta(minutes=2850))


def good_at_end() -> dict:
    """A first-admission task predicted at discharge: A, C apply; B does not."""
    return {
        "rules": [{"rule": "A", "applies": True, "reason": "stays"}, {"rule": "B", "applies": False, "reason": "no"},
                  {"rule": "C", "applies": True, "reason": "first admission"}],
        "patients": [
            {"rule": "A", "record": "death_without_discharge", "stay": "hospital", "probes": ["cohort.trigger"],
             "note": "dies in hospital", "events": events(B, ("2150-01-10 08:00", HA), ("2150-01-11 08:00", LAB),
                                                          ("2150-01-12 08:00", "MEDS_DEATH")), "no_samples": True},
            {"rule": "C", "record": "admitted_at_discharge_minute", "stay": "hospital", "probes": ["cohort.sampling"],
             "note": "handover", "events": events(B, ("2150-01-10 08:00", HA), ("2150-01-15 10:00", HD),
                                                  ("2150-01-15 10:00", HA), ("2150-01-20 10:00", HD)),
             "sample_at": ["2150-01-15 10:00"]},
            {"rule": "C", "record": "admitted_again_while_open", "stay": "hospital", "probes": ["cohort.sampling"],
             "note": "overlap", "events": events(B, ("2150-01-10 08:00", HA), ("2150-01-13 08:00", HA),
                                                 ("2150-01-15 10:00", HD), ("2150-01-20 10:00", HD)),
             "sample_at": ["2150-01-15 10:00"]},
            {"rule": "C", "record": "second_discharge", "stay": "hospital", "probes": ["cohort.sampling"],
             "note": "two discharges", "events": events(B, ("2150-01-10 08:00", HA), ("2150-01-15 10:00", HD),
                                                        ("2150-01-16 10:00", HD)),
             "sample_at": ["2150-01-15 10:00"], "no_sample_at": ["2150-01-16 10:00"]},
        ]}


def good_inside() -> dict:
    """An every-stay task predicted inside an ICU stay: A and B apply; C does not."""
    return {
        "rules": [{"rule": "A", "applies": True, "reason": "stays"}, {"rule": "B", "applies": True, "reason": "gap"},
                  {"rule": "C", "applies": False, "reason": "every stay"}],
        "patients": [
            {"rule": "A", "record": "death_without_discharge", "stay": "icu", "probes": ["outcome.window"],
             "note": "dies in the ICU", "events": events(B, ("2160-03-01 06:00", HA), ("2160-03-01 10:00", IA),
                                                         ("2160-03-05 03:00", "MEDS_DEATH"), ("2160-03-05 03:00", DIED)),
             "sample_at": ["2160-03-02 10:00"]},
            {"rule": "B", "record": "admitted_again_while_open", "stay": "icu", "probes": ["timing.gap"],
             "note": "second ICU admission", "events": events(
                 B, ("2160-03-01 06:00", HA), ("2160-03-01 10:00", IA), ("2160-03-02 20:00", IA2),
                 ("2160-03-05 10:00", ID), ("2160-03-07 10:00", ID2), ("2160-03-09 10:00", HD)),
             "no_sample_at": ["2160-03-02 10:00"]},
        ]}


def msgs(data: dict, facts: R.Facts, stays: str | None = "admission") -> list[str]:
    return R.writer_messages(RecordAuditOut.model_validate(data), facts, stays, KC)


def test_good_outputs_have_no_problems():
    assert msgs(good_at_end(), AT_END) == []
    assert msgs(good_inside(), INSIDE) == []
    # without anchors of the patient's kind, statements are not checked
    assert msgs(good_inside(), R.Facts(n_patients=1, every_stay=0)) == []


def edit(data: dict, i: int | None = None, **kw) -> dict:
    data = {**data, "patients": [dict(p) for p in data["patients"]]}
    if i is None:
        data.update(kw)
    else:
        data["patients"][i].update(kw)
    return data


def test_rules_level_messages():
    d = good_at_end()
    assert "rules: give exactly one entry for each of A, B and C" in msgs(edit(d, rules=d["rules"][:2]), AT_END)
    assert "rules: give exactly one entry for each of A, B and C" in msgs(edit(d, rules=d["rules"] + d["rules"][:1]), AT_END)
    no_a = edit(d, rules=[{**d["rules"][0], "applies": False}] + d["rules"][1:], patients=d["patients"][1:])
    assert msgs(no_a, AT_END, stays="discharge") == ["rule A applies: the spec mentions stays ('discharge')"]
    assert msgs(edit(good_inside(), rules=[good_inside()["rules"][0], good_inside()["rules"][1],
                                           {"rule": "C", "applies": True, "reason": "x"}]), INSIDE) == [
        "rule C does not apply: the team's other test patients expect rows for more than one stay of one patient, "
        "so the spec samples every stay",
        "rule C applies but no patient tests it"]
    b_applies = edit(d, rules=[d["rules"][0], {"rule": "B", "applies": True, "reason": "x"}, d["rules"][2]])
    assert msgs(b_applies, AT_END) == ["rule B applies but no patient tests it"]
    inside = good_inside()
    b_declined = edit(inside, rules=[inside["rules"][0], {"rule": "B", "applies": False, "reason": "x"}, inside["rules"][2]])
    assert msgs(b_declined, INSIDE) == ["rule B does not apply but patients[1] tests it"]
    two_c = edit(d, patients=d["patients"][:3])
    assert msgs(two_c, AT_END) == ["rule C needs one patient for each record: admitted_at_discharge_minute, "
                                   "admitted_again_while_open, second_discharge (missing: second_discharge)"]


def test_record_and_structure_messages():
    d = good_at_end()
    assert msgs(edit(d, 0, record="second_discharge"), AT_END) == [
        "patients[0]: record second_discharge does not belong to rule A"]
    alive = events(B, ("2150-01-10 08:00", HA), ("2150-01-11 08:00", LAB), ("2150-01-12 08:00", HD))
    assert msgs(edit(d, 0, events=alive), AT_END) == [
        "patients[0] (rule A, hospital stay): no death during an open hospital stay with no hospital end record after it"]
    tidy = events(B, ("2150-01-10 08:00", HA), ("2150-01-15 10:00", HD), ("2150-02-15 10:00", HA), ("2150-02-20 10:00", HD))
    assert msgs(edit(d, 1, events=tidy), AT_END) == [
        "patients[1] (rule C, hospital stay): no hospital admission at the minute of the first hospital stay's end record"]
    assert msgs(edit(d, 2, events=tidy), AT_END) == [
        "patients[2] (rule C, hospital stay): no hospital admission between the first hospital admission and its end "
        "record"]
    assert msgs(edit(d, 3, events=tidy, no_sample_at=["2150-01-16 10:00"]), AT_END) == [
        "patients[3] (rule C, hospital stay): no second hospital end record after the first stay's end record without "
        "an admission between"]
    inside = good_inside()
    single = events(B, ("2160-03-01 06:00", HA), ("2160-03-01 10:00", IA), ("2160-03-05 10:00", ID), ("2160-03-09 10:00", HD))
    assert msgs(edit(inside, 1, events=single), INSIDE) == [
        "patients[1] (rule B, ICU stay): no second ICU admission while the first ICU stay is open"]


def test_statement_messages():
    inside, d = good_inside(), good_at_end()
    assert msgs(edit(inside, 0, sample_at=[], no_samples=True), INSIDE) == [
        "patients[0] (rule A): predictions sit inside the ICU stay, so state sample_at with times after the admission "
        "and before the death"]
    assert msgs(edit(inside, 0, sample_at=["2160-03-06 10:00"]), INSIDE)[0].startswith(
        "patients[0] (rule A): predictions sit inside the ICU stay")
    # the death 41 h after the prediction time, less than the 47.5 h the team's patients show
    assert msgs(edit(inside, 0, sample_at=["2160-03-03 10:00"]), INSIDE) == [
        "patients[0] (rule A): put the death at least 47 hours 30 minutes after the prediction time; the team's other "
        "patients show that an earlier death can leave the stay out"]
    assert msgs(edit(d, 0, no_samples=False, sample_at=["2150-01-11 08:00"]), AT_END) == [
        "patients[0] (rule A): predictions sit at hospital end records, so state the death time in sample_at or "
        "no_sample_at, or state no_samples"]
    assert msgs(edit(d, 0, no_samples=False, no_sample_at=["2150-01-12 08:00"]), AT_END) == []
    assert msgs(edit(inside, 1, no_sample_at=[], sample_at=["2160-03-02 10:00"]), INSIDE) == [
        "patients[1] (rule B): state no_sample_at or no_samples"]
    assert msgs(edit(d, 1, sample_at=[], no_sample_at=["2150-01-20 10:00"]), AT_END) == [
        "patients[1] (rule C): state sample_at for the first stay's sample",
        "patients[1] (rule C): sample_at must hold the first stay's end record time 2150-01-15 10:00"]
    assert msgs(edit(d, 2, sample_at=["2150-01-20 10:00"]), AT_END) == [
        "patients[2] (rule C): sample_at must hold the first stay's end record time 2150-01-15 10:00"]
    assert msgs(edit(d, 3, no_sample_at=[]), AT_END) == [
        "patients[3] (rule C): no_sample_at must hold the second end record time 2150-01-16 10:00"]
    c_inside = R.Facts(n_patients=1, n_rows=1, anchors={"hospital": Counter({"inside": 1}), "icu": Counter()})

    def of2(data):
        return [m for m in msgs(data, c_inside) if m.startswith("patients[2]")]
    assert of2(edit(d, 2, sample_at=["2150-01-11 08:00"])) == []
    assert of2(edit(d, 2, sample_at=["2150-01-16 08:00"])) == [
        "patients[2] (rule C): sample_at times must fall inside the first stay"]


def test_v1_wording_messages():
    d = good_at_end()
    unknown = events(B, ("2150-01-10 08:00", "HOSPITAL_ADMISSION//MADE UP"), ("2150-01-11 08:00", LAB),
                     ("2150-01-12 08:00", "MEDS_DEATH"))
    assert ("patients[0]: codes not in the demo vocabulary: HOSPITAL_ADMISSION//MADE UP. Use exact codes from the "
            "spec's evidence or the data reference.") in msgs(edit(d, 0, events=unknown), AT_END)
    static_unknown = events(B, ("2150-01-10 08:00", HA), ("2150-01-12 08:00", "MEDS_DEATH")) + [
        {"time": None, "code": "GENDER", "value": None}]
    assert msgs(edit(d, 0, events=static_unknown), AT_END) == []        # static unknown codes are dropped, not refused
    late_birth = events(("2079-06-01 08:00", LAB), B, ("2150-01-10 08:00", HA), ("2150-01-12 08:00", "MEDS_DEATH"))
    assert msgs(edit(d, 0, events=late_birth), AT_END) == ["patients[0]: the first event must be MEDS_BIRTH"]
    short = events(B, ("2150-01-10 08:00", HA), ("2150-01-12 08:00", "MEDS_DEATH"))
    assert msgs(edit(d, 0, events=short), AT_END) == ["patients[0]: use 4-15 events"]
    long = events(B, ("2150-01-10 08:00", HA), *[(f"2150-01-11 0{h}:00", LAB) for h in range(9)],
                  *[(f"2150-01-11 1{h}:00", LAB) for h in range(5)], ("2150-01-12 08:00", "MEDS_DEATH"))
    assert msgs(edit(d, 0, events=long), AT_END) == ["patients[0]: use 4-15 events"]
