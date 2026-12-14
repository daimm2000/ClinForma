import re

import pytest

from clinforma.eval.check_task import load_task
from clinforma.eval.mutation import mutants
from clinforma.eval.scorer import score_run
from clinforma.eval.simulated_user import SimulatedUser
from clinforma.llm import FakeBackend, LLMConfig
from clinforma.orchestrator import run_system
from clinforma.paths import REPO_ROOT
from clinforma.spec import FIXED_KEYS
from clinforma.trace import read_trace
from clinforma.state import Caps
from tests.test_audit import hidden_as_audit
from tests.test_orchestrator import QUESTION

HF = REPO_ROOT / "eval" / "tasks" / "dev" / "hf_readmission_30d"
PROFILES = ["cardiology", "critical_care", "lab", "nephrology", "pharmacy"]


class Scripted:
    """Answers by node: the schema title and the role line of the system prompt."""

    def __init__(self, task, wrong, right):
        self.task, self.wrong, self.right = task, wrong, right
        self.n = {"impl": 0, "spec_steps": 0}
        self.seen = []

    def __call__(self, system, prompt, schema):
        title = schema.get("title")
        role = next((line for line in system.splitlines() if line.startswith("# Your role")), "")
        self.seen.append((title, role))
        if title == "TriageOut":
            return {"keys": [{"key": k, "settled": k != "outcome.boundary", "stated": "as in the request"}
                             for k in FIXED_KEYS],
                    "concepts": [{"name": "heart_failure", "description": "HF diagnosis", "role": "inclusion",
                                  "owner": "cardiology"}],
                    "selected": [{"specialist": "cardiology", "reason": "heart failure"}],
                    "skipped": [{"specialist": p, "reason": "not needed"} for p in PROFILES if p != "cardiology"]}
        if title == "ProposalOut":  # planner, or a specialist without concepts
            if "planner" in role:
                return {"fields": [{"key": "outcome.boundary", "value": "day 30 counts", "source": "default"},
                                   {"key": "codes.heart_failure", "value": "stolen", "source": "default"}],
                        "questions": [QUESTION],
                        "not_asked": [{"key": "codes.heart_failure", "reason": "the cardiologist decides it"}]}
            return {"fields": [], "questions": []}
        if title == "ProposalOutStep":  # a specialist's tool loop
            self.n["spec_steps"] += 1
            if self.n["spec_steps"] % 2 == 1:
                return {"thought": "look up", "action": "lookup_codes", "args": {"query": "heart failure"}}
            return {"thought": "done", "action": "finish", "args": {},
                    "final": {"fields": [{"key": "codes.heart_failure", "value": "^DIAGNOSIS//ICD//(9CM//428|10CM//I50)",
                                          "source": "agent", "evidence": ["DIAGNOSIS//ICD//10CM//I5023"]}],
                              "questions": []}}
        if title == "ImplementerOut":
            self.n["impl"] += 1
            return {"config_yaml": self.wrong if self.n["impl"] == 1 else self.right, "notes": ""}
        if title == "AuditorOut":
            return {"patients": [p.model_dump() for p in hidden_as_audit(self.task)]}
        if title == "AuditReviewOut":
            idx = [int(i) for i in re.findall(r"^## Patient #(\d+)", prompt, re.M)]
            return {"verdicts": [{"patient": i, "category": "config_bug", "key": "outcome.boundary",
                                  "explanation": "day 30 should count"} for i in idx]}
        if title == "ReviewOut":
            return {"issues": []}
        if title == "CriteriaOut":  # r5: the auditor's reading lists nothing (r5's own tests: tests/agents/test_critique)
            return {"criteria": []}
        if title == "CritiqueOut":  # r5: so its check finds nothing
            return {"checks": [], "findings": []}
        if title == "ConfigReviewOut":  # r6 step B: the reviewers find nothing (own tests: tests/agents/test_config_review)
            return {"issues": []}
        raise AssertionError(f"unexpected call {title} {role}")


@pytest.fixture(scope="module")
def task():
    return load_task(HF)


@pytest.fixture(scope="module")
def wrong(task):
    return next(m for m in mutants(task.reference_yaml) if m.id.startswith("flip_inclusive:windows.target.end_inclusive")).yaml


def run(system, task, wrong, tmp_path):
    script = Scripted(task, wrong, task.reference_yaml)
    state = run_system(system, task.request, user=SimulatedUser(task.hidden_spec),
                       llm_cfg=LLMConfig(provider="fake", model="fake"), caps=Caps(), task_id=task.task_id,
                       use_cache=False, tools_backend="local", run_dir=tmp_path / system, backend=FakeBackend(script))
    return state, script


@pytest.mark.demo_data
def test_adaptive_repairs_a_config_bug(task, wrong, tmp_path):
    state, script = run("adaptive", task, wrong, tmp_path)
    assert state.status == "done" and state.stopped == "audit_pass", state.error
    assert state.triage["called"] == ["cardiology"]
    roles = {r for _, r in script.seen}
    assert not any("critical-care" in r for r in roles)                  # skipped specialists never run
    spec = state.spec.fields
    assert spec["codes.heart_failure"].value.startswith("^DIAGNOSIS")    # the planner may not write it
    assert spec["codes.heart_failure"].owner == "cardiology"
    assert spec["outcome.boundary"].source.value == "user"
    assert [q.draft.key for q in state.questions] == ["outcome.boundary"]
    assert state.repair_rounds == 1 and len(state.audit_reports) == 2
    assert not state.audit_reports[0].all_passed and state.audit_reports[1].all_passed
    assert state.final_config == task.reference_yaml and state.pre_audit_config == wrong
    s = score_run(task, state)
    assert s.status == "correct" and s.repaired is True and s.audit_agree == 1.0
    nodes = [n.node for n in state.nodes]
    assert nodes[:4] == ["triage", "proposals", "questions", "implement+audit"] and "repair 1" in nodes  # r6: no r5 review
    reviews = [r for r in read_trace(tmp_path / "adaptive") if r["kind"] == "review"]
    assert len(reviews) == 1 and reviews[0]["round"] == 1
    assert {v["category"] for v in reviews[0]["verdicts"]} == {"config_bug"}
    assert {v["sent_to"] for v in reviews[0]["verdicts"]} == {"implementer"}


@pytest.mark.demo_data
def test_fixed_runs_every_specialist_and_reviews(task, wrong, tmp_path):
    state, script = run("fixed", task, wrong, tmp_path)
    assert state.stopped == "audit_pass", state.error
    assert state.triage["called"] == PROFILES
    reviews = [r for t, r in script.seen if t == "ReviewOut"]
    assert len(reviews) == len(PROFILES)
    assert not any(t == "AuditReviewOut" for t, _ in script.seen)      # fixed does not classify failures
    assert score_run(task, state).status == "correct"
    reviews = [r for r in read_trace(tmp_path / "fixed") if r["kind"] == "review"]
    assert [(r["by"], r["round"], r["issues"]) for r in reviews] == [("specialists", 1, [])]


HF_RX = "^DIAGNOSIS//ICD//(9CM//428|10CM//I50)"
HF_QUESTION = {
    "key": "codes.heart_failure", "question": "Do hypertensive heart disease codes with heart failure (I11.0) count?",
    "alternatives": ["only ICD-9 428 and ICD-10 I50 count", "I11.0 counts too"],
    "patient": {"note": "coded I11.0 only, readmitted 10 days after discharge", "events": [
        {"time": "2170-01-01 08:00", "code": "HOSPITAL_ADMISSION//EW EMER.//EMERGENCY ROOM", "value": None},
        {"time": "2170-01-05 08:00", "code": "DIAGNOSIS//ICD//10CM//I110", "value": None},
        {"time": "2170-01-05 08:00", "code": "HOSPITAL_DISCHARGE//HOME", "value": None},
        {"time": "2170-01-15 08:00", "code": "HOSPITAL_ADMISSION//EW EMER.//EMERGENCY ROOM", "value": None}]},
    "outcomes": ["excluded", "positive"],
}


class CodesQuestion(Scripted):
    """The cardiologist asks which codes count; the user's answer is resolved into codes by the cardiologist."""

    def __init__(self, task, wrong, right):
        super().__init__(task, wrong, right)
        self.prompts: dict[str, list[str]] = {}

    def __call__(self, system, prompt, schema):
        title = schema.get("title")
        self.prompts.setdefault(title, []).append(prompt)
        if title == "ProposalOutStep" and self.n["spec_steps"] % 2 == 1:   # the specialist's finish step
            self.n["spec_steps"] += 1
            self.seen.append((title, ""))
            return {"thought": "done", "action": "finish", "args": {},
                    "final": {"fields": [{"key": "codes.heart_failure", "value": HF_RX, "source": "agent",
                                          "evidence": ["DIAGNOSIS//ICD//10CM//I5023"]}],
                              "questions": [HF_QUESTION]}}
        if title == "ResolveOutStep":
            self.seen.append((title, ""))
            if "lookup_codes" not in prompt.split("# Answered code sets to resolve", 1)[1]:
                return {"thought": "check", "action": "lookup_codes", "args": {"query": "I50", "prefix": "DIAGNOSIS"}}
            return {"thought": "done", "action": "finish", "args": {},
                    "final": {"code_sets": [{"key": "codes.heart_failure", "codes": [HF_RX],
                                             "left_out": ["DIAGNOSIS//ICD//10CM//I110: hypertensive, not counted"]}]}}
        return super().__call__(system, prompt, schema)


@pytest.mark.demo_data
@pytest.mark.parametrize("system", ["fixed", "adaptive"])
def test_an_answered_code_set_reaches_the_implementer_and_the_auditor(task, wrong, tmp_path, system):
    script = CodesQuestion(task, wrong, task.reference_yaml)
    state = run_system(system, task.request, user=SimulatedUser(task.hidden_spec),
                       llm_cfg=LLMConfig(provider="fake", model="fake"), caps=Caps(), task_id=task.task_id,
                       use_cache=False, tools_backend="local", run_dir=tmp_path / system, backend=FakeBackend(script))
    assert state.stopped == "audit_pass", state.error
    assert "codes.heart_failure" in [q.draft.key for q in state.questions]
    nodes = [n.node for n in state.nodes]
    assert nodes.index("questions") < nodes.index("resolve") < nodes.index("implement+audit")
    assert state.meta["resolved_codes"] == {"codes.heart_failure": [HF_RX]}
    assert state.meta["resolved_left_out"] == {"codes.heart_failure": ["DIAGNOSIS//ICD//10CM//I110"]}
    line = f"codes that implement the user's answer (use exactly these for this field): {HF_RX}"
    assert line in script.prompts["ImplementerOut"][0] and line in script.prompts["AuditorOut"][0]
    assert not [r for r in read_trace(tmp_path / system) if r["kind"] == "lint"]   # the reference conforms


class Variant(Scripted):
    """The implementer gets it right at once; the auditor gets patient #0 wrong; the review blames ``category``."""

    def __init__(self, task, category):
        super().__init__(task, task.reference_yaml, task.reference_yaml)
        self.category = category
        self.feedback = []

    def __call__(self, system, prompt, schema):
        title = schema.get("title")
        if title == "AuditorOut":
            ps = [p.model_dump() for p in hidden_as_audit(self.task)]
            ps[0]["expected"][0]["label"] = not ps[0]["expected"][0]["label"]
            return {"patients": ps}
        if title == "AuditReviewOut":
            v = {"patient": 0, "category": self.category, "key": "outcome.boundary", "explanation": "x"}
            if self.category == "expectation_error":
                v["corrected_expected"] = [e.model_dump() for e in hidden_as_audit(self.task)[0].expected]
            return {"verdicts": [v]}
        if title == "ProposalOut" and "# Audit finding for your fields" in prompt:
            self.feedback.append(prompt)
        return super().__call__(system, prompt, schema)


def run_variant(task, category, tmp_path):
    script = Variant(task, category)
    state = run_system("adaptive", task.request, user=SimulatedUser(task.hidden_spec),
                       llm_cfg=LLMConfig(provider="fake", model="fake"), caps=Caps(), task_id=task.task_id,
                       use_cache=False, tools_backend="local", run_dir=tmp_path, backend=FakeBackend(script))
    return state, script


@pytest.mark.demo_data
def test_adaptive_corrects_a_wrong_expectation_without_touching_the_config(task, tmp_path):
    state, script = run_variant(task, "expectation_error", tmp_path)
    assert state.stopped == "audit_pass", state.error
    assert script.n["impl"] == 1                     # no config repair
    assert state.audit_patients[0].expected == hidden_as_audit(task)[0].expected
    assert state.final_config == task.reference_yaml
    assert score_run(task, state).status == "correct"
    review = next(r for r in read_trace(tmp_path) if r["kind"] == "review")
    assert review["verdicts"][0]["sent_to"] == "auditor (expectation corrected)"


def _rows(expected):
    return sorted((e.prediction_time, e.label) for e in expected)


def _opened(run_dir):
    return [r for r in read_trace(run_dir) if r["kind"] == "ambiguity_open"]


@pytest.mark.demo_data
def test_adaptive_sends_a_spec_ambiguity_back_to_the_owner(task, tmp_path):
    state, script = run_variant(task, "spec_ambiguity", tmp_path)
    # outcome.boundary is a fixed key, so the planner gets the feedback. It has nothing new to ask (the user
    # answered outcome.boundary before), so r4 puts the spec back and the config stands: patient #0, which the
    # spec does not decide, takes the config's rows and the audit passes. Before r4 the loop ran to the cap.
    assert len(script.feedback) == state.repair_rounds == 1
    assert "outcome.boundary (patient #0)" in script.feedback[0]
    assert state.stopped == "audit_pass" and script.n["impl"] == 1
    assert state.final_config == task.reference_yaml == state.pre_audit_config
    assert _rows(state.audit_patients[0].expected) == _rows(hidden_as_audit(task)[0].expected)
    assert score_run(task, state).status == "correct"
    sent = [r["verdicts"][0]["sent_to"] for r in read_trace(tmp_path) if r["kind"] == "review"]
    assert sent == ["planner (owner of the field)"]
    [opened] = _opened(tmp_path)
    assert (opened["round"], opened["patients"], opened["keys"]) == (1, [0], ["outcome.boundary"])
    assert opened["owners"] == ["planner"] and opened["asked"] == 0 and opened["not_opened"] == []


CENSORING = {**QUESTION, "key": "outcome.censoring",
             "question": "Does a death before the readmission end the follow-up?",
             "alternatives": ["a death ends the follow-up", "a death does not end the follow-up"]}


class OwnerAsks(Variant):
    """Variant (a spec ambiguity on patient #0) whose planner, consulted after the audit, asks about
    outcome.censoring; keeps the implementer's prompts."""

    def __init__(self, task):
        super().__init__(task, "spec_ambiguity")
        self.impl_prompts = []

    def __call__(self, system, prompt, schema):
        title = schema.get("title")
        if title == "ImplementerOut":
            self.impl_prompts.append(prompt)
        out = super().__call__(system, prompt, schema)
        if title == "ProposalOut" and "# Audit finding for your fields" in prompt:
            out = {**out, "questions": [CENSORING]}
        return out


class NoPreferenceOn(SimulatedUser):
    """The simulated user, with no preference on one key."""

    def __init__(self, hidden, key):
        super().__init__(hidden)
        self.no_preference_key = key

    def ask(self, question):
        from clinforma.agents.questions import NO_PREFERENCE

        return NO_PREFERENCE if question.key == self.no_preference_key else super().ask(question)


def run_adaptive_script(script, task, tmp_path, user=None, caps=None):
    return run_system("adaptive", task.request, user=user or SimulatedUser(task.hidden_spec),
                      llm_cfg=LLMConfig(provider="fake", model="fake"), caps=caps or Caps(), task_id=task.task_id,
                      use_cache=False, tools_backend="local", run_dir=tmp_path, backend=FakeBackend(script))


@pytest.mark.demo_data
def test_an_answer_after_the_audit_revises_the_spec_and_the_config(task, tmp_path):
    script = OwnerAsks(task)
    state = run_adaptive_script(script, task, tmp_path)
    assert [q.draft.key for q in state.questions] == ["outcome.boundary", "outcome.censoring"]
    assert state.spec.get("outcome.censoring").source.value == "user"          # the answer stands
    # round 1: the user answered, so the implementer follows the revised spec (as before r4); round 2: patient #0
    # still fails and the planner has nothing new to ask, so it is left open.
    assert script.n["impl"] == 2 and "The spec was revised after the audit" in script.impl_prompts[1]
    assert [(r["round"], r["asked"], r["patients"]) for r in _opened(tmp_path)] == [(2, 0, [0])]
    assert state.stopped == "audit_pass" and state.repair_rounds == 2 and len(script.feedback) == 2


@pytest.mark.demo_data
def test_a_no_preference_reply_after_the_audit_leaves_the_ambiguity_open(task, tmp_path):
    script = OwnerAsks(task)
    state = run_adaptive_script(script, task, tmp_path, user=NoPreferenceOn(task.hidden_spec, "outcome.censoring"))
    assert [q.draft.key for q in state.questions] == ["outcome.boundary", "outcome.censoring"]   # asked, counted
    f = state.spec.get("outcome.censoring")
    assert f is None or (f.source.value != "user" and "no preference" not in (f.rationale or ""))  # put back
    assert [(r["round"], r["asked"], r["patients"]) for r in _opened(tmp_path)] == [(1, 1, [0])]
    assert script.n["impl"] == 1 and state.stopped == "audit_pass" and state.repair_rounds == 1
    assert state.final_config == task.reference_yaml


@pytest.mark.demo_data
def test_with_no_question_left_the_ambiguity_stays_open(task, tmp_path):
    script = OwnerAsks(task)
    state = run_adaptive_script(script, task, tmp_path, caps=Caps(max_questions=1))
    assert [q.draft.key for q in state.questions] == ["outcome.boundary"]
    f = state.spec.get("outcome.censoring")
    assert f is None or f.source.value != "user"
    assert [(r["round"], r["asked"], r["patients"]) for r in _opened(tmp_path)] == [(1, 0, [0])]
    assert script.n["impl"] == 1 and state.stopped == "audit_pass"


class AmbiguityAndBug(Scripted):
    """The first config gets day 30 wrong (patients #0 and #11 fail: config bugs); the auditor gets patient #1
    wrong, and the review calls that a spec ambiguity. Keeps the implementer's prompts."""

    def __init__(self, task, wrong):
        super().__init__(task, wrong, task.reference_yaml)
        self.impl_prompts = []

    def __call__(self, system, prompt, schema):
        title = schema.get("title")
        if title == "AuditorOut":
            ps = [p.model_dump() for p in hidden_as_audit(self.task)]
            ps[1]["expected"][0]["label"] = not ps[1]["expected"][0]["label"]
            return {"patients": ps}
        if title == "AuditReviewOut":
            idx = [int(i) for i in re.findall(r"^## Patient #(\d+)", prompt, re.M)]
            return {"verdicts": [{"patient": i, "category": "spec_ambiguity" if i == 1 else "config_bug",
                                  "key": "outcome.boundary", "explanation": "x"} for i in idx]}
        if title == "ImplementerOut":
            self.impl_prompts.append(prompt)
        return super().__call__(system, prompt, schema)


@pytest.mark.demo_data
def test_a_config_bug_beside_an_open_ambiguity_reaches_the_implementer_alone(task, wrong, tmp_path):
    script = AmbiguityAndBug(task, wrong)
    state = run_adaptive_script(script, task, tmp_path)
    assert state.stopped == "audit_pass" and state.repair_rounds == 1 and script.n["impl"] == 2
    fix = script.impl_prompts[1]
    assert "## Patient #0 (" in fix and "## Patient #11 (" in fix and "## Patient #1 (" not in fix
    assert "The spec was revised after the audit" not in fix
    assert [(r["round"], r["patients"]) for r in _opened(tmp_path)] == [(1, [1])]
    assert state.final_config == task.reference_yaml and score_run(task, state).status == "correct"


def test_r4_snapshot_restore_and_answered_keys():
    import threading
    from types import SimpleNamespace

    from clinforma.agents.schemas import ExpectedLabel
    from clinforma.agents.workflow import answered_since, restore_spec, rows_as_expected, spec_snapshot
    from clinforma.spec import FieldSource, FieldStatus, TaskSpec

    def put(spec, key, value, source, status=FieldStatus.CONFIRMED):
        spec.set(key, value, status=status, source=source, decided_by="user" if source == FieldSource.USER else "planner")

    spec = TaskSpec(request="predict 30-day readmission")
    put(spec, "outcome.boundary", "day 30 counts", FieldSource.USER)
    put(spec, "outcome.window", "30 days", FieldSource.DEFAULT)
    meta = {"resolved_codes": {"codes.hf": ["A"]}, "catalogue_extra_asked": 1}
    ctx = SimpleNamespace(state=SimpleNamespace(spec=spec, meta=meta), lock=threading.RLock())
    snap = spec_snapshot(ctx)
    # an owner's change, a no-preference keep and a re-resolved code set: no answer from the user
    put(spec, "outcome.window", "60 days", FieldSource.DEFAULT, status=FieldStatus.PROPOSED)
    meta["no_preference_kept"] = {"cohort.exclusion.transfer": "kept"}
    meta["resolved_codes"]["codes.hf"].append("B")
    meta["catalogue_extra_asked"] = 2                      # a question was asked: the counter stays
    assert answered_since(ctx, snap) == []
    restore_spec(ctx, snap)
    assert ctx.state.spec is spec and spec.get("outcome.window").value == "30 days"
    assert spec.get("outcome.window").status == FieldStatus.CONFIRMED
    assert meta == {"resolved_codes": {"codes.hf": ["A"]}, "catalogue_extra_asked": 2}
    put(spec, "outcome.censoring", "a death ends the follow-up", FieldSource.USER)
    put(spec, "outcome.boundary", "day 30 does not count", FieldSource.USER)
    assert answered_since(ctx, snap) == ["outcome.boundary", "outcome.censoring"]
    rows = rows_as_expected([("2150-01-02 08:00", True), ("2150-01-05 08:00", False)])
    assert rows == [ExpectedLabel(prediction_time="2150-01-02 08:00", label=True),
                    ExpectedLabel(prediction_time="2150-01-05 08:00", label=False)]
    assert rows_as_expected([]) == [] and rows_as_expected([("2150-01-02 08:00", True)] * 2) is None


class Recording(Scripted):
    """Scripted, keeping the prompt of every auditor call."""

    def __init__(self, task, wrong, right):
        super().__init__(task, wrong, right)
        self.auditor_prompts = []

    def __call__(self, system, prompt, schema):
        if schema.get("title") == "AuditorOut":
            self.auditor_prompts.append(prompt)
        return super().__call__(system, prompt, schema)


@pytest.mark.demo_data
@pytest.mark.parametrize("system", ["adaptive", "fixed"])
def test_the_auditor_gets_the_example_patient_of_each_answered_question(task, wrong, tmp_path, system):
    """Revision r1 (after run 0): each answered question's example patient goes to the auditor, who makes it a
    test patient with the rows the answer implies (an answer that the config ignores then fails the audit)."""
    script = Recording(task, wrong, task.reference_yaml)
    state = run_system(system, task.request, user=SimulatedUser(task.hidden_spec),
                       llm_cfg=LLMConfig(provider="fake", model="fake"), caps=Caps(), task_id=task.task_id,
                       use_cache=False, tools_backend="local", run_dir=tmp_path / system, backend=FakeBackend(script))
    assert [q.draft.key for q in state.questions] == ["outcome.boundary"]
    assert len(script.auditor_prompts) == 1
    p = script.auditor_prompts[0]
    assert "# Answered questions and their example patients" in p
    assert "## Question 1 [outcome.boundary]: Does a readmission exactly 30 days after discharge count?" in p
    assert "2170-04-03 08:00" in p and "HOSPITAL_ADMISSION//EW EMER.//EMERGENCY ROOM" in p
    assert "alternative 1: day 30 counts (the patient: positive)" in p
    assert f"the user's answer: {state.questions[0].answer}" in p


def test_no_preference_answers_carry_no_example_patient():
    from types import SimpleNamespace

    from clinforma.agents.questions import NO_PREFERENCE, AskedQuestion
    from clinforma.agents.schemas import QuestionDraft
    from clinforma.agents.workflow import answered_examples_text
    from tests.test_orchestrator import QUESTION

    q = QuestionDraft.model_validate(QUESTION)
    desk = SimpleNamespace(asked=[AskedQuestion(draft=q, asked_by="planner", answer=NO_PREFERENCE),
                                  AskedQuestion(draft=q, asked_by="planner", answer="Day 30 counts.")])
    state = SimpleNamespace(meta={})
    text = answered_examples_text(SimpleNamespace(desk=desk, state=state))
    assert text.count("## Question") == 1 and text.startswith("## Question 2 [outcome.boundary]")
    assert answered_examples_text(SimpleNamespace(desk=SimpleNamespace(asked=desk.asked[:1]), state=state)) == ""


def test_shared_reference_reads_age_bounds_and_key_names_from_the_request():
    """Revision r1: the age bound follows the request's year rule and is not a question; parametric keys use the
    fewest plain words. The checklist of discharge groups and outcome records is the planner's (as the specialists'
    notes always were), while the usual defaults stay in the reference that every system reads."""
    from clinforma import prompts

    guide = prompts.load("aces_guide")
    assert "Age at a boundary" in guide and "(trigger - N x 365d, trigger]" in guide
    assert "it is not a\nquestion for the user" in guide
    assert "both inclusive, `has: birth: (None, 0)`" not in guide
    assert "By kind of task" not in guide and "Which to ask" in guide
    keys = prompts.keys_text()
    assert "under `outcome.event`" in keys and "`cohort.exclusion.hospice`" not in keys
    planner = prompts.system_prompt("planner")
    assert "(admission - 6570 days, admission]" in planner
    assert "`cohort.exclusion.hospice`" in planner and "`cohort.exclusion.transfer`" in planner
    single = prompts.system_prompt("single_agent")
    assert "Age at a boundary" in single and "the reference's \"Which to ask\"" in single
    assert "`cohort.exclusion.transfer`" not in single and "HOSPITAL_DISCHARGE//HOSPICE" not in single
    assert "hospice,\ntransfer and against-advice discharges stay in" in single


@pytest.mark.parametrize("key, tier", [
    ("outcome.event", 1), ("outcome.window", 1), ("timing.gap", 1), ("codes.sodium", 1), ("codes.sodium.threshold", 1),
    ("cohort.inclusion.sodium_measured", 1), ("cohort.exclusion.prior_hyponatremia", 1), ("cohort.exclusion.dialysis", 1),
    ("cohort.inclusion.ckd_stage", 1), ("cohort.inclusion.icu_transfer", 1), ("cohort.exclusion.in_hospital_death", 3),
    ("cohort.sampling", 2), ("outcome.boundary", 2), ("outcome.censoring", 2), ("cohort.trigger", 2),
    ("cohort.exclusion.hospice", 3), ("cohort.exclusion.transfer", 3), ("cohort.exclusion.acute_hospital_transfer", 3),
    ("cohort.exclusion.against_advice", 3), ("cohort.inclusion.adult", 3), ("cohort.inclusion.age", 3)])
def test_question_tiers_follow_the_reference_order(key, tier):
    from clinforma.agents.workflow import question_tier
    assert question_tier(key) == tier


def test_the_question_round_asks_by_tier_then_round_robin(monkeypatch):
    """dev-r1f, meds_dev_hyponatremia: the round-robin gave the planner's day-48 question a place and the lab's third
    question (an earlier low sodium) none; by tier, the lab's three come first."""
    from types import SimpleNamespace

    from clinforma.agents import workflow
    from clinforma.agents.schemas import ProposalOut, QuestionDraft

    def q(key):
        return QuestionDraft.model_validate({**QUESTION, "key": key})

    planner = ProposalOut(questions=[q("outcome.boundary"), q("cohort.sampling"), q("cohort.exclusion.hospice")])
    lab = ProposalOut(questions=[q("codes.sodium"), q("cohort.inclusion.sodium_measured"),
                                 q("cohort.exclusion.prior_hyponatremia")])
    asked = []

    class Desk:
        remaining = 4

        def ask(self, draft, by):
            asked.append((by, draft.key))
            self.remaining -= 1
            return "an answer", None

    ctx = SimpleNamespace(desk=Desk(), state=SimpleNamespace(spec=SimpleNamespace(get=lambda key: None)),
                          sync=lambda: None)
    monkeypatch.setattr(workflow, "apply_answer", lambda *a, **k: None)
    assert workflow.ask_round(ctx, [("planner", planner), ("lab", lab)]) == 4
    assert asked == [("lab", "codes.sodium"), ("lab", "cohort.inclusion.sodium_measured"),
                     ("lab", "cohort.exclusion.prior_hyponatremia"), ("planner", "outcome.boundary")]


@pytest.mark.demo_data
def test_r5s_review_of_the_spec_runs_only_when_switched_on(task, wrong, tmp_path, monkeypatch):
    from clinforma.agents import workflow
    monkeypatch.setattr(workflow, "REVIEW_SPEC", True)
    state, _ = run("adaptive", task, wrong, tmp_path)
    assert [n.node for n in state.nodes][:5] == ["triage", "proposals", "questions", "critique", "implement+audit"]


def _desk_round(monkeypatch, system, proposals):
    from types import SimpleNamespace

    from clinforma.agents import workflow
    asked = []

    class Desk:
        remaining = 4

        def ask(self, draft, by):
            asked.append(draft.key)
            self.remaining -= 1
            return "an answer", None

    import threading
    ctx = SimpleNamespace(desk=Desk(), sync=lambda: None, lock=threading.Lock(),
                          state=SimpleNamespace(system=system, meta={}, spec=SimpleNamespace(get=lambda key: None)))
    monkeypatch.setattr(workflow, "apply_answer", lambda *a, **k: None)
    workflow.ask_round(ctx, proposals)
    return asked


def test_r6_the_icu_code_set_question_is_asked_last_in_the_adaptive_graph_only(monkeypatch):
    """heldout-rev4: `codes.icu` (settled by the usual definition, every ICU care unit) was asked first and the
    transfer exclusion, a must-ask decision, found no slot. The adaptive graph now asks it only when a slot is left;
    the fixed workflow keeps r4's order."""
    from clinforma.agents import workflow
    from clinforma.agents.schemas import ProposalOut, QuestionDraft

    def q(key):
        return QuestionDraft.model_validate({**QUESTION, "key": key})

    proposals = [("critical_care", ProposalOut(questions=[q("codes.icu")])),
                 ("planner", ProposalOut(questions=[q("outcome.event"), q("cohort.exclusion.in_hospital_death"),
                                                    q("cohort.exclusion.hospice"), q("cohort.exclusion.transfer")]))]
    assert _desk_round(monkeypatch, "fixed", proposals) == [
        "codes.icu", "outcome.event", "cohort.exclusion.in_hospital_death", "cohort.exclusion.hospice"]
    assert _desk_round(monkeypatch, "adaptive", proposals) == [   # the transfer exclusion gets the slot
        "outcome.event", "cohort.exclusion.in_hospital_death", "cohort.exclusion.hospice", "cohort.exclusion.transfer"]
    monkeypatch.setattr(workflow, "ASK_SETTLED_LAST", False)
    assert _desk_round(monkeypatch, "adaptive", proposals)[0] == "codes.icu"
    few = [("critical_care", ProposalOut(questions=[q("codes.icu")])),
           ("planner", ProposalOut(questions=[q("outcome.event")]))]
    monkeypatch.setattr(workflow, "ASK_SETTLED_LAST", True)
    assert _desk_round(monkeypatch, "adaptive", few) == ["outcome.event", "codes.icu"]   # still asked if a slot is left


def test_r6_question_queue_moves_only_the_named_keys_to_the_end():
    from clinforma.agents.schemas import ProposalOut, QuestionDraft
    from clinforma.agents.workflow import question_queue

    def q(key):
        return QuestionDraft.model_validate({**QUESTION, "key": key})

    proposals = [("a", ProposalOut(questions=[q("codes.icu"), q("outcome.event")])),
                 ("b", ProposalOut(questions=[q("cohort.sampling")]))]
    plain = [d.key for _, d, _ in question_queue(proposals)]
    moved = [d.key for _, d, _ in question_queue(proposals, frozenset({"codes.icu"}))]
    assert plain[0] == "codes.icu" and moved == [k for k in plain if k != "codes.icu"] + ["codes.icu"]
