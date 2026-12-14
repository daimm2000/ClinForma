"""r6 step B: two independent reviews of the final config and one judged revision (adaptive graph only)."""

from collections import defaultdict

import pytest

from clinforma.agents import config_review as cr
from clinforma.agents import workflow
from clinforma.agents.schemas import AuditPatient, ConfigIssue, ConfigReviewOut
from clinforma.audit import AuditReport, PatientResult
from clinforma.eval.check_task import load_task
from clinforma.eval.mutation import mutants
from clinforma.eval.scorer import score_run
from clinforma.eval.simulated_user import SimulatedUser
from clinforma.llm import FakeBackend, LLMConfig
from clinforma.orchestrator import run_system
from clinforma.state import Caps
from clinforma.trace import read_trace
from tests.test_audit import hidden_as_audit
from tests.test_workflow import HF, Scripted

PATIENT = AuditPatient(note="a readmission on day 30", events=[{"time": "2150-01-01 00:00", "code": "MEDS_BIRTH"}],
                       expected=[])
SOURCES = {"request": ["Predict readmission within 30 days of it, for adults."], "answer": ["Yes, day 30 counts."],
           "spec": ["- outcome.window [confirmed]: 30 days after discharge"], "conventions": ["A death is the record."],
           "guide": ["An admission exactly at day 30 counts."]}


def issue(quote, source="request", codes=("MEDS_BIRTH",)):
    p = AuditPatient.model_validate({**PATIENT.model_dump(),
                                     "events": [{"time": "2150-01-01 00:00", "code": c} for c in codes]})
    return ConfigIssue(issue="the config drops day 30", source=source, quote=quote, proposed_action="include day 30",
                       patient=p)


def report(passed, ok=True):
    return AuditReport(ok=ok, n_patients=len(passed), n_passed=sum(passed),
                       results=[PatientResult(index=i, subject_id=i, passed=x) for i, x in enumerate(passed)])


# ---------------------------------------------------------------------------
# Code checks
# ---------------------------------------------------------------------------

def test_a_quote_must_be_found_in_the_source_it_names():
    assert cr.quote_problems([issue("within 30 days of it")], SOURCES) == []
    assert cr.quote_problems([issue("Within 30 days, of it!")], SOURCES) == []           # case and punctuation
    assert "not in the answer" in cr.quote_problems([issue("within 30 days of it", "answer")], SOURCES)[0]
    assert "not in the request" in cr.quote_problems([issue("within 31 days of it")], SOURCES)[0]
    assert "at least 3 words" in cr.quote_problems([issue("30 days")], SOURCES)[0]
    assert cr.quote_problems([issue("exactly at day 30 counts", "guide")], SOURCES) == []
    assert cr.quote_problems([issue("a death is the record", "conventions")], SOURCES) == []


def test_a_patient_must_use_codes_of_the_demo_vocabulary():
    known = {"MEDS_BIRTH", "HOSPITAL_ADMISSION//EW EMER."}
    assert cr.code_problems([issue("within 30 days of it")], known) == []
    errs = cr.code_problems([issue("within 30 days of it", codes=("MEDS_BIRTH", "MADE_UP//X"))], known)
    assert errs == ["issues[0].patient: codes not in the demo vocabulary: MADE_UP//X"]
    good, bad = issue("within 30 days of it"), issue("within 31 days of it")
    assert cr.valid_issues([bad, good], SOURCES, known) == [good]


def test_an_issue_is_shown_only_when_the_config_gets_its_patient_wrong():
    assert cr.classify(report([False])) == "shown"
    assert cr.classify(report([True])) == "refuted"
    assert cr.classify(report([], ok=False)) == "unverifiable"
    assert cr.classify(AuditReport(ok=True)) == "unverifiable"


def test_the_gate_keeps_a_revision_only_when_it_runs_loses_nothing_and_fixes_an_applied_issue():
    before = report([True, True, False])
    assert cr.gate_problems(before, report([True, True, True]), report([True]), True) == []
    assert cr.gate_problems(before, report([True, True, True]), report([True]), False) == [
        "the revision does not run on the demo data"]
    assert cr.gate_problems(before, report([True, False, True]), report([True]), True) == [
        "the revision loses the auditor's test patients [1]"]
    assert cr.gate_problems(before, report([], ok=False), report([True]), True) == [
        "the revision does not run on the auditor's test patients"]
    assert cr.gate_problems(before, report([True, True, False]), report([False, False]), True) == [
        "the revision gives the quoted rows to no applied issue's patient"]
    assert cr.gate_problems(before, report([True, True, False]), report([False, True]), True) == []


def test_the_reviewer_prompt_names_its_lens_and_the_boundaries():
    for lens, (title, text) in cr.LENSES.items():
        system = workflow.sys_prompt("config_review", repl={"{lens_title}": title, "{lens}": text})
        assert f"# Your role: config reviewer ({title})" in system and text in system
        assert "{lens" not in system
        assert "do not change an inclusive flag merely because events in the same minute are plausible" in system
    assert "fallible proposals" in workflow.sys_prompt("implementer_review")
    assert {"config_review", "implementer_review"} <= set(workflow.all_prompt_names())


# ---------------------------------------------------------------------------
# The round in the adaptive graph (live demo data, scripted model)
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def review_on(monkeypatch):
    """Step B is off by default after heldout-rev6b; these tests switch it on."""
    monkeypatch.setattr(workflow, "REVIEW_CONFIG", True)


def test_step_b_is_off_by_default():
    import importlib
    assert importlib.reload(workflow).REVIEW_CONFIG is False


@pytest.fixture(scope="module")
def task():
    return load_task(HF)


@pytest.fixture(scope="module")
def wrong(task):
    """Day 30 left out of the outcome window: the hidden patients 0 and 11 catch it, the others do not."""
    return next(m for m in mutants(task.reference_yaml)
                if m.id.startswith("flip_inclusive:windows.target.end_inclusive")).yaml


@pytest.fixture(scope="module")
def loses_adult(task):
    """Day 30 counts again, but the age boundary moves: hidden patient 9 (index 8 of the audit) gets it wrong."""
    return next(m for m in mutants(task.reference_yaml)
                if m.id == "flip_inclusive:windows.adult.start_inclusive").yaml


class Reviewed(Scripted):
    """The auditor writes the hidden patients that the wrong config passes, so the audit passes it. The meaning
    reviewer shows day 30 on hidden patient 0; the ACES reviewer raises one issue the config already gets right
    (hidden patient 1) and one whose quote is nowhere (dropped after the retries). The implementer applies issue 1
    and returns ``revision``."""

    def __init__(self, task, wrong, revision, meaning=True):
        super().__init__(task, wrong, task.reference_yaml)
        self.revision, self.meaning = revision, meaning
        self.calls = defaultdict(list)
        self.hidden = hidden_as_audit(task)

    def _issue(self, i, quote, source="request"):
        return {"issue": "the config gives other rows here", "source": source, "quote": quote,
                "proposed_action": "count a readmission exactly 30 days after the discharge",
                "patient": self.hidden[i].model_dump()}

    def __call__(self, system, prompt, schema):
        title = schema.get("title")
        self.calls[title].append((system, prompt))
        if title == "AuditorOut":
            return {"patients": [p.model_dump() for i, p in enumerate(self.hidden) if i not in (0, 11)]}
        if title == "ConfigReviewOut":
            if "config reviewer (meaning)" in system:
                return {"issues": [self._issue(0, "within 30 days of it")] if self.meaning else []}
            return {"issues": [self._issue(1, "within 30 days of it"),
                               self._issue(1, "a sentence that appears in no source", "guide")]}
        if title == "ConfigRevisionOut":
            n = prompt.count("\n# Issue ")
            return {"decisions": [{"issue": k, "decision": "applied" if k == 1 else "rejected", "reason": "-"}
                                  for k in range(1, n + 1)],
                    "config_yaml": self.revision, "notes": "day 30 counts"}
        return super().__call__(system, prompt, schema)


def run(task, script, tmp_path, system="adaptive"):
    state = run_system(system, task.request, user=SimulatedUser(task.hidden_spec),
                       llm_cfg=LLMConfig(provider="fake", model="fake"), caps=Caps(), task_id=task.task_id,
                       use_cache=False, tools_backend="local", run_dir=tmp_path / system, backend=FakeBackend(script))
    return state, [r for r in read_trace(tmp_path / system) if r["kind"] in ("config_review", "config_revision")]


@pytest.mark.demo_data
def test_a_shown_issue_is_judged_and_a_revision_that_passes_the_gate_is_kept(task, wrong, tmp_path):
    script = Reviewed(task, wrong, task.reference_yaml)
    state, events = run(task, script, tmp_path)
    assert state.stopped == "audit_pass", state.error
    assert state.pre_audit_config == wrong and state.final_config == task.reference_yaml
    assert len(script.calls["ConfigReviewOut"]) > 2  # two reviewers, and the ACES reviewer's retries
    lenses = {t for s, _ in script.calls["ConfigReviewOut"] for t, _ in cr.LENSES.values()
              if f"# Your role: config reviewer ({t})" in s}
    assert lenses == {"meaning", "ACES semantics"}
    review, revision = events
    assert review["raised"] == {"semantic": 1, "aces": 1} and review["shown"] == 1     # the unfound quote is dropped
    assert sorted(i["verdict"] for i in review["issues"]) == ["refuted", "shown"]
    (_, prompt), = script.calls["ConfigRevisionOut"]
    assert prompt.count("\n# Issue ") == 1 and "within 30 days of it" in prompt and "the config produced" in prompt
    assert revision["kept"] is True and revision["problems"] == []
    assert state.audit_reports[-1].all_passed and state.configs[-1].yaml == task.reference_yaml
    assert [n.node for n in state.nodes][-1] == "config review"
    assert "revision kept" in state.nodes[-1].summary
    assert score_run(task, state).status == "correct"


@pytest.mark.demo_data
def test_a_revision_that_loses_an_audit_patient_is_refused(task, wrong, loses_adult, tmp_path):
    state, events = run(task, Reviewed(task, wrong, loses_adult), tmp_path)
    assert state.stopped == "audit_pass" and state.final_config == wrong
    revision = events[-1]
    assert revision["kind"] == "config_revision" and revision["kept"] is False
    assert revision["problems"] == ["the revision loses the auditor's test patients [8]"]
    assert state.audit_reports[-1].all_passed and len(state.audit_reports) == 1    # the refused revision is not audited
    assert "refused by code" in state.nodes[-1].summary


@pytest.mark.demo_data
def test_without_a_shown_issue_the_implementer_is_not_called(task, wrong, tmp_path):
    script = Reviewed(task, wrong, task.reference_yaml, meaning=False)
    state, events = run(task, script, tmp_path)
    assert state.final_config == wrong and "ConfigRevisionOut" not in script.calls
    assert [e["kind"] for e in events] == ["config_review"] and events[0]["shown"] == 0


@pytest.mark.demo_data
def test_the_fixed_workflow_and_the_switch_off_run_no_review(task, wrong, tmp_path, monkeypatch):
    script = Reviewed(task, wrong, task.reference_yaml)
    run(task, script, tmp_path, system="fixed")
    assert "ConfigReviewOut" not in script.calls
    monkeypatch.setattr(workflow, "REVIEW_CONFIG", False)
    script = Reviewed(task, wrong, task.reference_yaml)
    state, events = run(task, script, tmp_path)
    assert "ConfigReviewOut" not in script.calls and events == [] and state.final_config == wrong
    assert "config review" not in [n.node for n in state.nodes]


@pytest.mark.demo_data  # looks codes up in the demo vocabulary
def test_a_review_that_never_parses_leaves_no_issue(monkeypatch):
    class LLM:
        def structured(self, *a, **k):
            raise workflow.LLMValidationError("no valid reply")

    class Trace:
        def __init__(self):
            self.events = []

        def event(self, kind, **kw):
            self.events.append(kind)

    monkeypatch.setattr(workflow, "base_prompt", lambda ctx, title: "# Request\n-")
    monkeypatch.setattr(workflow, "review_sources", lambda ctx: SOURCES)
    ctx = type("C", (), {"llm": LLM(), "trace": Trace(), "state": type("S", (), {"configs": []})()})()
    out = workflow.node_config_review(ctx, "aces", "trigger: x", [PATIENT], report([True]))
    assert out == ConfigReviewOut(issues=[]) and ctx.trace.events == ["config_review_unavailable"]
