"""r5: the auditor's review of the spec against the request's words (agents/critique.py and its nodes in
agents/workflow.py), adaptive graph only."""

from collections import defaultdict
from types import SimpleNamespace

import pytest

from clinforma import prompts
from clinforma.agents import critique
from clinforma.agents.questions import NO_PREFERENCE
from clinforma.agents.schemas import (
    AuditPatientR5,
    CriteriaOut,
    CriterionCheck,
    CriterionWords,
    CritiqueFinding,
    CritiqueOut,
    FieldValue,
    KeptField,
    QualifierTest,
    QuestionDraft,
    RevisionOut,
)
from clinforma.eval.check_task import load_task
from clinforma.eval.mutation import mutants
from clinforma.eval.scorer import score_run
from clinforma.spec import FieldSource, FieldStatus, TaskSpec
from clinforma.state import Caps
from clinforma.trace import read_trace
from tests.test_audit import hidden_as_audit
from tests.test_workflow import CENSORING, HF, Scripted, run_adaptive_script

REQUEST = ("Predict readmission. Make one prediction at the hospital discharge of every admission (not only the "
           "first per patient).\nThe outcome is any new hospital admission, of any type, after the discharge and "
           "within 30 days of it.")


# ---------------------------------------------------------------------------
# Quotes
# ---------------------------------------------------------------------------

def test_a_quote_is_the_words_of_a_text_whatever_the_case_punctuation_and_line_breaks():
    assert critique.quote_in("within 30 days of it", [REQUEST])
    assert critique.quote_in("Within 30 days of it.", [REQUEST])
    assert critique.quote_in("of any type after the discharge", [REQUEST])          # comma left out
    assert critique.quote_in("first per patient).\nThe outcome", [REQUEST])         # across a line break
    assert critique.quote_in("“every admission (not only the first”", [REQUEST])  # curly quotes


def test_a_quote_may_leave_words_out_with_an_ellipsis_but_keeps_their_order():
    assert critique.quote_in("any new hospital admission ... within 30 days", [REQUEST])
    assert critique.quote_in("any new hospital admission…within 30 days", [REQUEST])
    assert not critique.quote_in("within 30 days ... any new hospital admission", [REQUEST])


def test_a_paraphrase_a_single_word_or_another_text_is_not_a_quote():
    assert not critique.quote_in("within thirty days of the discharge", [REQUEST])
    assert not critique.quote_in("readmission", [REQUEST])                          # fewer than 2 words
    assert critique.quote_in("any", [REQUEST], min_words=1)                          # a qualifier may be one word
    assert not critique.quote_in("...", [REQUEST])
    assert critique.quote_in("leave them out", [REQUEST, "Leave them out, please."])
    assert not critique.quote_in("leave them out", [REQUEST])


def test_the_words_a_criterion_may_quote_are_the_request_and_the_answers_but_not_no_preference():
    asked = [SimpleNamespace(answer="Day 30 counts."), SimpleNamespace(answer=NO_PREFERENCE)]
    assert critique.user_texts("the request", asked) == ["the request", "Day 30 counts."]


# ---------------------------------------------------------------------------
# What each step sees
# ---------------------------------------------------------------------------

def spec_with(**fields) -> TaskSpec:
    """fields: key (dots as __) -> (value, source[, decided_by])"""
    spec = TaskSpec(request=REQUEST)
    for k, v in fields.items():
        value, source, *by = v
        spec.set(k.replace("__", "."), value, status=FieldStatus.CONFIRMED, source=FieldSource(source),
                 decided_by=by[0] if by else "planner", rationale="because I said so", evidence=["CODE//X"],
                 owner="planner")
    return spec


def test_the_check_sees_each_value_but_not_its_source_owner_rationale_or_evidence():
    spec = spec_with(outcome__window=("30 days after discharge", "request"), codes__hf=("I50", "user"))
    text = critique.spec_values_text(spec, {"codes.hf": ["DIAGNOSIS//ICD//10CM//I50"]}, lambda k: (0, k))
    assert "- outcome.window: 30 days after discharge" in text
    assert "codes that implement the user's answer: DIAGNOSIS//ICD//10CM//I50" in text
    for hidden in ("source", "owner", "request", "because I said so", "CODE//X", "confirmed"):
        assert hidden not in text


def test_the_answers_name_the_key_and_mark_no_preference():
    draft = SimpleNamespace(key="outcome.boundary", question="Does day 30 count?")
    text = critique.answers_text([SimpleNamespace(draft=draft, answer="Yes."),
                                  SimpleNamespace(draft=draft, answer=NO_PREFERENCE)])
    assert "- [outcome.boundary] Does day 30 count?\n  user: Yes." in text
    assert "user: no preference (the usual definition holds)" in text
    assert critique.answers_text([]) == "(no question was asked)"


def test_the_reading_sees_no_spec_and_the_check_no_guide_on_encoding():
    reading = critique.reading_system()
    assert "Your role: auditor, reading the request on your own" in reading
    assert "# Decision-point keys" not in reading and "Usual defaults" not in reading
    check = critique.critique_system()
    assert "Your role: auditor, checking the spec" in check
    assert "Usual defaults when nothing settles a decision" in check
    assert "Request wording and the inclusive flags" in check
    assert prompts.load("team_conventions") in check and "# Decision-point keys" in check
    assert "## 2. Common decisions" not in check and "## 3. Traps" not in check
    assert prompts.load("data_guide").splitlines()[0] not in check


# ---------------------------------------------------------------------------
# Code checks of the reading and of the check
# ---------------------------------------------------------------------------

def words_(quote, *qualifiers):
    return CriterionWords(quote=quote, qualifiers=list(qualifiers))


def test_a_criterion_that_quotes_how_a_no_preference_answer_is_shown_is_dropped_without_a_retry():
    o = CriteriaOut(criteria=[words_(critique.NO_PREFERENCE_SHOWN), words_("no preference"),
                              words_("within 30 days of it", "within 30 days")])
    errs, kept = critique.criteria_problems(o, [REQUEST])
    assert errs == [] and [c.quote for c in kept.criteria] == ["within 30 days of it"]


def test_a_reading_keeps_quoted_criteria_and_the_qualifiers_that_are_their_words():
    o = CriteriaOut(criteria=[words_("any new hospital admission, of any type, after the discharge", "of any type",
                                     "after the discharge", "within 30 days"),
                              words_("within a month of the discharge")])
    errs, kept = critique.criteria_problems(o, [REQUEST])
    assert errs == ["criteria[0]: the qualifier 'within 30 days' is not words of its quote",
                    "criteria[1]: not the exact words of the request or of an answer: 'within a month of the discharge'"]
    assert [(c.quote, c.qualifiers) for c in kept.criteria] == [
        ("any new hospital admission, of any type, after the discharge", ["of any type", "after the discharge"])]


def qtest(kept=True, spec="no row"):
    """A qualifier's test patient: the spec gives it the words' row, or another one."""
    return QualifierTest(patient="a transfer 1 h before the discharge", words="label 0", without="no row",
                         spec="label 0" if kept else spec)


def test_code_keeps_a_qualifier_only_when_its_patient_gets_the_same_row_from_the_spec_as_from_the_words():
    def chk(*tests):
        return CriterionCheck(criterion=1, keys=["outcome.window"], tests=list(tests), how="-")
    assert critique.follows(chk(qtest(), qtest())) and critique.follows(chk())
    assert critique.dropped(chk(qtest(), qtest(False))) == [1]
    assert not critique.follows(chk(qtest(False, "label 1"))) and not critique.follows(chk(qtest(False, "a row at another time")))
    with pytest.raises(ValueError):  # the words fix the time
        QualifierTest(patient="p", words="a row at another time", without="label 0", spec="label 0")


def test_a_test_patient_must_get_another_row_when_its_qualifier_is_left_out(spec):
    same = QualifierTest(patient="a readmission 10 days after the discharge", words="label 1", without="label 1",
                         spec="label 1")
    o = CritiqueOut(checks=[CriterionCheck(criterion=1, keys=["outcome.window"], tests=[same], how="-"),
                            *checks((2, [], [True]))])
    errs, kept = critique.critique_problems(o, spec, [REQUEST], CRITERIA)
    assert errs == ["checks: C1, 'within 30 days': its patient gets label 1 with the qualifier and without it, so it "
                    "does not test the qualifier; take a patient on the side of its limit where leaving it out "
                    "changes the row"]
    assert critique.follows(kept.checks[0])          # after the retries, a weak test still counts as it stands


def finding(key, kind="misread", quote="within 30 days of it", fix="(prediction time, +30 days]"):
    return CritiqueFinding(key=key, kind=kind, quote=quote, problem="a readmission on day 30 is labelled wrong",
                           fix=fix)


CRITERIA = [words_("within 30 days of it", "within 30 days"), words_("any new hospital admission", "any")]


def checks(*rows):
    """rows: (criterion, keys, kept), with one test per qualifier: kept or not"""
    return [CriterionCheck(criterion=i, keys=list(k), tests=[qtest(x) for x in kept], how="-") for i, k, kept in rows]


@pytest.fixture
def spec():
    return spec_with(outcome__window=("from the discharge to 14 days later", "request", "triage"),
                     cohort__exclusion__in_hospital_death=("left out; numeric records only", "agent"),
                     outcome__boundary=("Day 30 counts.", "user"),
                     cohort__exclusion__hospice=("kept in", "default", "code"))


def test_findings_that_quote_the_words_they_claim_stand(spec):
    o = CritiqueOut(checks=checks((1, ["outcome.window", "not a key"], [False]), (2, [], [False])),
                    findings=[finding("outcome.window"),
                              finding("cohort.exclusion.in_hospital_death", "unsupported_addition",
                                      "numeric records only", "left out"),
                              finding("cohort.inclusion.adult", "missing", "any new hospital admission")])
    errs, kept = critique.critique_problems(o, spec, [REQUEST], CRITERIA)
    assert errs == []
    assert [f.key for f in kept.findings] == ["outcome.window", "cohort.exclusion.in_hospital_death",
                                              "cohort.inclusion.adult"]
    assert kept.checks[0].keys == ["outcome.window"]                     # an invalid key is dropped


def test_code_drops_what_does_not_hold_and_says_why(spec):
    o = CritiqueOut(
        checks=checks((1, ["outcome.window"], [True]), (2, [], [True])),
        findings=[finding("outcome.window", quote="within a month of discharge"),          # a paraphrase
                  finding("timing.gap"),                                                   # no such field
                  finding("outcome.window", "missing"),                                    # it exists
                  finding("outcome.boundary"),                                             # the user's answer
                  finding("cohort.exclusion.hospice"),                                     # code's keep decision
                  finding("cohort.exclusion.in_hospital_death", "unsupported_addition",    # not the field's words
                          "within 30 days of it")])
    errs, kept = critique.critique_problems(o, spec, [REQUEST], CRITERIA)
    assert kept.findings == [] and len(errs) == 6
    joined = " | ".join(errs)
    assert "not the exact words of the request or of an answer: 'within a month of discharge'" in joined
    assert "the spec has no field timing.gap" in joined and "not missing" in joined
    assert "outcome.boundary holds the user's answer" in joined
    assert "cohort.exclusion.hospice holds the user's answer" in joined
    assert "not the exact words of the value of cohort.exclusion.in_hospital_death" in joined


def test_every_criterion_is_checked_once_with_one_value_per_qualifier(spec):
    o = CritiqueOut(checks=checks((1, ["outcome.window"], [True, True]), (1, [], [True]), (3, [], [])))
    errs, kept = critique.critique_problems(o, spec, [REQUEST], CRITERIA)
    assert errs == ["checks: C1 has 1 qualifiers, so `tests` needs as many, not 2",
                    "checks: C1 is checked twice", "checks: there is no criterion C3 (C1 to C2)",
                    "checks: check every criterion; missing C2"]
    assert [c.criterion for c in kept.checks] == [1]


def test_a_criterion_whose_fields_drop_a_qualifier_needs_a_finding_on_one_of_them(spec):
    o = CritiqueOut(checks=checks((1, ["outcome.window"], [False]), (2, [], [False])),
                    findings=[finding("cohort.inclusion.adult", "missing", "any new hospital admission")])
    errs, kept = critique.critique_problems(o, spec, [REQUEST], CRITERIA)
    assert errs == ["C1: for 'within 30 days' the words give label 0 and the spec no row, but no finding names one "
                    "of its fields (outcome.window): add that finding; or, if a finding on another field explains "
                    "it, add that field to the criterion's keys; or correct the test if the spec does give that "
                    "patient the row the words give"]
    assert len(kept.findings) == 1                                   # nothing to drop: the retry adds the finding
    o.findings.append(finding("outcome.window"))
    assert critique.critique_problems(o, spec, [REQUEST], CRITERIA)[0] == []


def test_code_takes_one_qualifier_out_of_its_criterion_and_keeps_every_other_word():
    quote = "an event after the discharge and within 7 days of the admission, of any kind"
    assert critique.without_qualifier(quote, "after the discharge") == \
        "an event and within 7 days of the admission, of any kind"
    assert critique.without_qualifier(quote, "Within 7 Days of the admission") == "an event after the discharge and, of any kind"
    assert critique.without_qualifier(quote, "of any kind") == "an event after the discharge and within 7 days of the admission"
    assert critique.without_qualifier("a value \u2264 7.5 mmol/L (any \u201clab\u201d)", 'any "lab"') == "a value \u2264 7.5 mmol/L"
    assert critique.without_qualifier("a value \u2264 7.5 mmol/L", "\u2264 7.5") == "a value mmol/L"
    assert critique.without_qualifier(quote, "before the discharge") is None
    assert critique.without_qualifier(quote, "after ... admission") is None


def test_findings_go_to_the_owner_with_their_words_and_fix():
    text = critique.findings_text([finding("outcome.window")])
    assert text == ("- outcome.window (misread): a readmission on day 30 is labelled wrong\n"
                    "  the words: \"within 30 days of it\"\n  suggested fix: (prediction time, +30 days]")


def test_the_check_sees_the_criteria_with_numbered_qualifiers_and_the_words_without_each():
    assert critique.criteria_list_text(CRITERIA) == (
        'C1. "within 30 days of it"\n    qualifiers: (1) "within 30 days"\n    without (1): "of it"\n'
        'C2. "any new hospital admission"\n    qualifiers: (1) "any"\n    without (1): "new hospital admission"')
    assert critique.criteria_list_text([words_("no limit here")]).endswith("qualifiers: (none)")


# ---------------------------------------------------------------------------
# The owner's revision
# ---------------------------------------------------------------------------

QUESTION_DRAFT = QuestionDraft.model_validate(CENSORING)


def fv(key, value="v"):
    return FieldValue(key=key, value=value, source="request")


def test_a_revision_answers_every_reviewed_field_once_and_nothing_else():
    keys = {"outcome.window", "outcome.event"}
    ok = RevisionOut(fields=[fv("outcome.window")], kept=[KeptField(key="outcome.event", reason="the words say so")])
    assert critique.revision_problems(ok, keys) == []
    bad = RevisionOut(fields=[fv("outcome.window"), fv("outcome.window"), fv("cohort.trigger")],
                      questions=[QUESTION_DRAFT])
    errs = " | ".join(critique.revision_problems(bad, keys))
    assert "answer every reviewed field, in fields (revised) or in kept: outcome.event" in errs
    assert "not cohort.trigger" in errs and "once, in fields or in kept: outcome.window" in errs
    assert "a question may only be about a reviewed field, not outcome.censoring" in errs


def test_after_the_retries_code_keeps_only_the_reviewed_fields_and_one_question_each():
    keys = {"outcome.window", "outcome.censoring"}
    r = RevisionOut(fields=[fv("outcome.window", "first"), fv("outcome.window", "second"), fv("cohort.trigger")],
                    kept=[KeptField(key="outcome.window", reason="x"), KeptField(key="timing.gap", reason="x")],
                    questions=[QUESTION_DRAFT, QUESTION_DRAFT])
    out = critique.revision_fallback(r, keys)
    assert [(f.key, f.value) for f in out.fields] == [("outcome.window", "first")]
    assert out.kept == [] and len(out.questions) == 1


# ---------------------------------------------------------------------------
# The test patients cover the criteria
# ---------------------------------------------------------------------------

def patient(*criteria):
    return AuditPatientR5(note="n", events=[{"time": "2100-01-01 00:00", "code": "MEDS_BIRTH"}], expected=[],
                          criteria=list(criteria))


def test_every_criterion_needs_a_patient_and_the_numbers_must_exist():
    assert critique.coverage_problems([patient(1), patient(2, 3)], 3) == []
    errs = critique.coverage_problems([patient(1), patient(4)], 3)
    assert errs == ["criteria are numbered 1 to 3; there is no 4",
                    "each criterion needs at least one patient that tests it; none tests C2, C3"]


def test_no_patient_tests_the_input_window_and_any_row_tests_the_prediction_time():
    window = {1: ["timing.input_window"], 2: ["timing.prediction_time", "timing.input_window"], 3: ["outcome.window"]}
    row = patient(3).model_copy(update={"expected": [["2100-01-01 12:00", False]]})
    assert critique.coverage_problems([row], 3, window) == []
    assert critique.uncovered([patient(3)], 3, window) == [2]                     # no patient has a row
    assert critique.uncovered([row], 3, {}) == [1, 2]                             # keys unknown: every one is tested
    assert critique.uncovered([row], 4, {**window, 4: []}) == [4]                 # a criterion without a field


def test_the_patients_see_each_criterion_with_its_qualifiers_and_fields_and_a_note_carries_its_words():
    assert critique.criteria_text(CRITERIA, {1: ["outcome.window"]}) == (
        'C1. "within 30 days of it" (qualifiers: "within 30 days") (keys: outcome.window)\n'
        'C2. "any new hospital admission" (qualifiers: "any") (no field)')
    assert critique.tag_note("a note", [2, 1, 9], CRITERIA) == \
        'a note [tests the words: "within 30 days of it"; "any new hospital admission"]'
    assert critique.tag_note("a note", [], CRITERIA) == "a note"
    assert critique.tag_note("n", [1], [words_("x " * 100)]).endswith('..."]')


# ---------------------------------------------------------------------------
# In a run of the adaptive graph (scripted model)
# ---------------------------------------------------------------------------

WINDOW_FIX = "REVISED: from the discharge, exclusive, to 30 days after it, inclusive"


@pytest.fixture(autouse=True)
def review_on(monkeypatch):
    """r5's review of the spec is off by default from r6 (Decisions, "Adaptive r6"); its own tests switch it on."""
    from clinforma.agents import workflow
    monkeypatch.setattr(workflow, "REVIEW_SPEC", True)


@pytest.fixture(scope="module")
def task():
    return load_task(HF)


@pytest.fixture(scope="module")
def wrong(task):
    return next(m for m in mutants(task.reference_yaml)
                if m.id.startswith("flip_inclusive:windows.target.end_inclusive")).yaml


class Reviews(Scripted):
    """The reading lists "within 30 days of it" (and a paraphrase, which code drops); the check finds that
    outcome.window does not keep it; the planner revises the window; the test patients cover the criterion."""

    def __init__(self, task, wrong, findings=None, revision=None):
        super().__init__(task, wrong, task.reference_yaml)
        self.calls = defaultdict(list)
        self.findings = findings if findings is not None else [
            {"key": "outcome.window", "kind": "misread", "quote": "within 30 days of it",
             "problem": "the window is not the 30 days the request names", "fix": WINDOW_FIX}]
        self.revision = revision if revision is not None else {
            "fields": [{"key": "outcome.window", "value": WINDOW_FIX, "source": "request"}], "kept": [],
            "questions": []}

    def __call__(self, system, prompt, schema):
        title = schema.get("title")
        self.calls[title].append((system, prompt))
        if title == "CriteriaOut":
            return {"criteria": [{"quote": "within 30 days of it", "qualifiers": ["within 30 days"]},
                                 {"quote": "a month after the stay", "qualifiers": []}]}
        if title == "CritiqueOut":
            return {"checks": [{"criterion": 1, "keys": ["outcome.window"],
                                "tests": [{"patient": "a readmission 30 days and 1 hour after the discharge",
                                           "words": "label 0", "without": "label 1",
                                           "spec": "label 1" if self.findings else "label 0"}],
                                "how": "the window drops the 30 days"}],
                    "findings": self.findings}
        if title == "RevisionOut":
            return self.revision
        if title == "AuditorOutR5":
            ps = [p.model_dump() for p in hidden_as_audit(self.task)]
            ps[0]["criteria"] = [1]
            return {"patients": ps}
        return super().__call__(system, prompt, schema)


def kinds(run_dir, kind):
    return [r for r in read_trace(run_dir) if r["kind"] == kind]


@pytest.mark.demo_data
def test_the_owner_revises_a_reviewed_field_before_the_config_and_the_patients_are_written(task, wrong, tmp_path):
    script = Reviews(task, wrong)
    state = run_adaptive_script(script, task, tmp_path)
    assert state.stopped == "audit_pass", state.error
    nodes = [n.node for n in state.nodes]
    assert nodes.index("questions") < nodes.index("critique") < nodes.index("implement+audit")
    # the reading sees no spec; code dropped the paraphrase after the retries
    _, read_prompt = script.calls["CriteriaOut"][0]
    assert "# Request" in read_prompt and "# Questions asked and the user's answers" in read_prompt
    assert "outcome.window" not in read_prompt and "spec" not in read_prompt.lower()
    assert len(script.calls["CriteriaOut"]) == 3 and kinds(tmp_path, "criteria_dropped")
    # the check: values only, the criteria with their qualifiers, the usual definitions, no guide on encoding
    (system, prompt), = script.calls["CritiqueOut"]
    assert "- outcome.window: " in prompt
    assert 'C1. "within 30 days of it"\n    qualifiers: (1) "within 30 days"' in prompt
    assert "source:" not in prompt and "owner:" not in prompt and "evidence" not in prompt
    assert "Usual defaults when nothing settles a decision" in system and "## 3. Traps" not in system
    meta = state.meta["critique"]
    assert [c["quote"] for c in meta["criteria"]] == ["within 30 days of it"]
    assert meta["checks"][0]["tests"][0]["spec"] == "label 1"
    assert kinds(tmp_path, "critique")[0]["checks"][0]["follows"] is False
    assert meta["revised"] == ["outcome.window"] and meta["kept"] == [] and meta["asked"] == 0
    # the planner revised its field; nothing else changed
    assert state.spec.fields["outcome.window"].value == WINDOW_FIX
    assert state.spec.fields["outcome.window"].status == FieldStatus.CONFIRMED
    (rev_system, rev_prompt), = script.calls["RevisionOut"]
    assert "Your role: planner, revising your fields" in rev_system
    assert "# The auditor's review of your fields\n- outcome.window (misread)" in rev_prompt
    # the config and the test patients follow the revised spec and the review's criteria
    assert WINDOW_FIX in script.calls["ImplementerOut"][0][1]
    (_, audit_prompt), = script.calls["AuditorOutR5"]
    assert WINDOW_FIX in audit_prompt
    assert 'C1. "within 30 days of it" (qualifiers: "within 30 days") (keys: outcome.window)' in audit_prompt
    assert critique.COVERAGE_NOTE in audit_prompt and "AuditorOut" not in script.calls
    assert state.audit_patients[0].note.endswith('[tests the words: "within 30 days of it"]')
    assert kinds(tmp_path, "audit_criteria")[0]["untested"] == []
    rev, = kinds(tmp_path, "critique_revision")
    assert rev["by"] == "planner" and rev["revised"] == ["outcome.window"]
    assert score_run(task, state).status == "correct"


@pytest.mark.demo_data
def test_a_revision_cannot_touch_a_field_that_was_not_reviewed(task, wrong, tmp_path):
    script = Reviews(task, wrong, revision={
        "fields": [{"key": "outcome.window", "value": WINDOW_FIX, "source": "request"},
                   {"key": "cohort.trigger", "value": "CHANGED", "source": "request"}], "kept": [], "questions": []})
    state = run_adaptive_script(script, task, tmp_path)
    assert len(script.calls["RevisionOut"]) == 3                   # rejected by the check, then repaired by code
    assert state.spec.fields["outcome.window"].value == WINDOW_FIX
    assert state.spec.fields["cohort.trigger"].value != "CHANGED"


@pytest.mark.demo_data
def test_a_finding_on_the_users_answer_is_refused_and_no_owner_is_consulted(task, wrong, tmp_path):
    script = Reviews(task, wrong, findings=[
        {"key": "outcome.boundary", "kind": "misread", "quote": "within 30 days of it", "problem": "p", "fix": "f"}])
    state = run_adaptive_script(script, task, tmp_path)
    assert state.stopped == "audit_pass", state.error
    assert "RevisionOut" not in script.calls and state.meta["critique"]["findings"] == []
    assert state.spec.fields["outcome.boundary"].source == FieldSource.USER
    assert any("outcome.boundary holds the user's answer" in p for r in kinds(tmp_path, "critique_dropped")
               for p in r["problems"])


KEEP_AND_ASK = {"fields": [], "kept": [{"key": "outcome.censoring", "reason": "the request does not say"}],
                "questions": [CENSORING]}
CENSORING_FINDING = [{"key": "outcome.censoring", "kind": "misread", "quote": "within 30 days of it",
                      "problem": "a death inside the 30 days", "fix": "a death ends the follow-up"}]


@pytest.mark.demo_data
def test_an_owner_may_ask_about_a_reviewed_field_while_a_slot_is_left(task, wrong, tmp_path):
    script = Reviews(task, wrong, findings=CENSORING_FINDING, revision=KEEP_AND_ASK)
    state = run_adaptive_script(script, task, tmp_path)
    assert [q.draft.key for q in state.questions] == ["outcome.boundary", "outcome.censoring"]
    assert state.spec.fields["outcome.censoring"].source == FieldSource.USER
    assert state.meta["critique"]["asked"] == 1 and state.meta["critique"]["kept"] == ["outcome.censoring"]


@pytest.mark.demo_data
def test_without_a_slot_the_owners_question_is_not_asked(task, wrong, tmp_path):
    script = Reviews(task, wrong, findings=CENSORING_FINDING, revision=KEEP_AND_ASK)
    state = run_adaptive_script(script, task, tmp_path, caps=Caps(max_questions=1))
    assert [q.draft.key for q in state.questions] == ["outcome.boundary"]
    assert state.spec.fields["outcome.censoring"].source != FieldSource.USER
    assert state.meta["critique"]["asked"] == 0


@pytest.mark.demo_data
def test_the_fixed_workflow_has_no_review(task, wrong, tmp_path):
    from clinforma.eval.simulated_user import SimulatedUser
    from clinforma.llm import FakeBackend, LLMConfig
    from clinforma.orchestrator import run_system

    script = Reviews(task, wrong)
    state = run_system("fixed", task.request, user=SimulatedUser(task.hidden_spec),
                       llm_cfg=LLMConfig(provider="fake", model="fake"), caps=Caps(), task_id=task.task_id,
                       use_cache=False, tools_backend="local", run_dir=tmp_path, backend=FakeBackend(script))
    assert state.stopped == "audit_pass", state.error
    assert not {"CriteriaOut", "CritiqueOut", "AuditorOutR5"} & set(script.calls)
    assert "critique" not in state.meta and "critique" not in [n.node for n in state.nodes]
