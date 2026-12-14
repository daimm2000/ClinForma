"""Spec-write ownership and the round-robin question queue (code decides who may write and what is asked)."""
import copy
from types import SimpleNamespace

import pytest

from clinforma.agents.questions import NO_PREFERENCE, QuestionDesk, ScriptedUser
from clinforma.agents.schemas import ProposalOut, QuestionDraft
from clinforma.agents.toolkit import Context
from clinforma.agents.workflow import PLANNER, apply_answer, apply_proposal, ask_round, confirm_all, may_write
from clinforma.llm import Budget
from clinforma.spec import FieldSource, FieldStatus, TaskSpec
from clinforma.state import Caps, RunState
from clinforma.trace import Trace
from tests.test_orchestrator import QUESTION


def ctx(user=None, cap=4):
    state = RunState(run_id="t", system="adaptive", request="r", spec=TaskSpec(request="r"))
    return Context(llm=SimpleNamespace(budget=Budget(None)), tools=None,
                   desk=QuestionDesk(user or ScriptedUser({}), cap=cap), trace=Trace(None), caps=Caps(), state=state)


def fv(key, value, source="agent"):
    return {"key": key, "value": value, "source": source}


def q(key, alt=("a", "b")):
    d = copy.deepcopy(QUESTION)
    d["key"], d["alternatives"] = key, list(alt)
    return QuestionDraft.model_validate(d)


def test_fixed_keys_belong_to_the_planner():
    c = ctx()
    assert may_write(c, "outcome.boundary", PLANNER)
    assert not may_write(c, "outcome.boundary", "cardiology")
    ignored = apply_proposal(c, ProposalOut(fields=[fv("outcome.window", "30 days")]), "cardiology")
    assert ignored == ["outcome.window"] and c.state.spec.get("outcome.window") is None


def test_parametric_keys_belong_to_their_owner_or_first_proposer():
    c = ctx()
    c.state.spec.ensure("codes.heart_failure", owner="cardiology")
    assert apply_proposal(c, ProposalOut(fields=[fv("codes.heart_failure", "x")]), PLANNER) == ["codes.heart_failure"]
    apply_proposal(c, ProposalOut(fields=[fv("codes.heart_failure", "^DIAGNOSIS//ICD//10CM//I50")]), "cardiology")
    assert c.state.spec.get("codes.heart_failure").value == "^DIAGNOSIS//ICD//10CM//I50"
    # an unowned key goes to whoever proposes it first
    apply_proposal(c, ProposalOut(fields=[fv("codes.creatinine", "LAB//50912")]), "lab")
    assert c.state.spec.get("codes.creatinine").owner == "lab"
    assert not may_write(c, "codes.creatinine", "nephrology")


def test_user_answers_are_never_overwritten():
    c = ctx()
    apply_answer(c, "outcome.boundary", "day 30?", "day 30 counts", PLANNER)
    f = c.state.spec.get("outcome.boundary")
    assert f.source == FieldSource.USER and f.status == FieldStatus.CONFIRMED
    apply_proposal(c, ProposalOut(fields=[fv("outcome.boundary", "day 30 does not count")]), PLANNER)
    assert c.state.spec.get("outcome.boundary").value == "day 30 counts"


def test_no_preference_confirms_the_proposed_value():
    c = ctx()
    apply_proposal(c, ProposalOut(fields=[fv("outcome.censoring", "label 0", "default")]), PLANNER)
    apply_answer(c, "outcome.censoring", "?", NO_PREFERENCE, PLANNER)
    f = c.state.spec.get("outcome.censoring")
    assert f.value == "label 0" and f.status == FieldStatus.CONFIRMED and f.source == FieldSource.DEFAULT


def test_ask_round_asks_by_tier_skips_answered_keys_and_stops_at_the_cap():
    asked = []

    class User:
        def ask(self, d):
            asked.append(d.key)
            return "a"

    c = ctx(User(), cap=3)
    apply_answer(c, "timing.gap", "?", "no gap", PLANNER)               # already answered: skipped
    props = [(PLANNER, ProposalOut(questions=[q("outcome.boundary"), q("timing.gap"), q("outcome.censoring")])),
             ("cardiology", ProposalOut(questions=[q("codes.heart_failure"), q("cohort.inclusion.heart_failure")]))]
    n = ask_round(c, props)
    # tier 1 (code sets and criteria) round-robin, then tier 2 (the structure keys), until the cap
    assert asked == ["codes.heart_failure", "cohort.inclusion.heart_failure", "outcome.boundary"] and n == 3
    assert c.desk.remaining == 0 and len(c.state.questions) == 3
    confirm_all(c)
    assert all(f.status == FieldStatus.CONFIRMED for f in c.state.spec.fields.values())


@pytest.mark.demo_data  # looks codes up in the demo vocabulary
def test_planner_must_ask_or_explain_every_open_key():
    from clinforma.agents.workflow import node_planner, open_planner_keys
    from clinforma.llm import FakeBackend, LLMClient, LLMConfig, LLMValidationError

    c = ctx()
    c.state.triage = {"keys": [{"key": "outcome.boundary", "settled": False}, {"key": "cohort.sampling", "settled": False},
                               {"key": "outcome.window", "settled": True}]}
    apply_answer(c, "cohort.sampling", "?", "first stay only", PLANNER)      # answered: no longer open
    assert open_planner_keys(c) == ["outcome.boundary"]
    silent = {"fields": [{"key": "outcome.boundary", "value": "day 30 counts", "source": "default"}], "questions": []}
    explained = {**silent, "not_asked": [{"key": "outcome.boundary", "reason": "no demo stay ends on day 30"}]}
    seen = []
    replies = [silent, silent, silent, explained]

    def respond(system, prompt, schema):
        seen.append(prompt)
        return replies[len(seen) - 1]

    c.llm = LLMClient(LLMConfig(provider="fake", model="fake"), budget=Budget(None), trace=c.trace, use_cache=False,
                      backend=FakeBackend(respond))
    kept = node_planner(c)                     # rejected on every attempt: kept by code, not a failed run
    assert len(seen) == 3 and "open keys outcome.boundary" in seen[1]
    assert kept.not_asked == [] and kept.fields[0].value == "day 30 counts"
    assert [r["role"] for r in c.trace.records if r["kind"] == "check_fallback"] == ["planner"]
    assert "# Open keys you own" in seen[0] and "- outcome.boundary" in seen[0]
    assert node_planner(c).not_asked[0].key == "outcome.boundary"


def _fake_llm(c, replies):
    from clinforma.llm import FakeBackend, LLMClient, LLMConfig

    seen = []

    def respond(system, prompt, schema):
        seen.append(prompt)
        return replies[min(len(seen), len(replies)) - 1]

    c.llm = LLMClient(LLMConfig(provider="fake", model="fake"), budget=Budget(None), trace=c.trace, use_cache=False,
                      backend=FakeBackend(respond))
    return seen


def test_question_budget_is_a_reason_only_once_the_questions_are_used():
    from clinforma.agents.questions import coverage_problems
    from clinforma.agents.schemas import NotAsked

    budget = [NotAsked(key="timing.gap", reason="question budget")]
    assert coverage_problems(["outcome.boundary"], budget, ["timing.gap"], 3) == [
        "not_asked gives 'question budget' for timing.gap, but only 1 of 3 questions are used: ask about the most "
        "label-changing of these keys, or give for each the reason no patient's label depends on it"]
    assert coverage_problems(["a", "b", "c"], budget, ["timing.gap"], 3) == []
    assert coverage_problems([], [NotAsked(key="timing.gap", reason="no stay ends inside a gap")], ["timing.gap"], 3) == []
    assert coverage_problems([], [], ["timing.gap", "timing.gap"], 3)[0].startswith("open keys timing.gap: for each")


@pytest.mark.demo_data  # looks codes up in the demo vocabulary
def test_planner_budget_claim_counts_what_the_shared_cap_has_left():
    from clinforma.agents.workflow import node_planner
    from clinforma.llm import LLMValidationError

    c = ctx(cap=4)
    c.state.triage = {"keys": [{"key": "timing.gap", "settled": False}]}
    claim = {"fields": [fv("timing.gap", "no gap", "default")], "questions": [],
             "not_asked": [{"key": "timing.gap", "reason": "question budget"}]}
    seen = _fake_llm(c, [claim])
    assert node_planner(c).not_asked[0].reason == "question budget"     # kept by code after the retries
    assert len(seen) == 3 and "only 0 of 3 questions are used" in seen[1]
    c.desk.cap = 0                                    # the shared cap is used up: the claim holds
    seen.clear()
    assert node_planner(c).not_asked[0].reason == "question budget" and len(seen) == 1


@pytest.mark.demo_data  # looks codes up in the demo vocabulary
def test_proposal_fallback_drops_only_the_invalid_questions():
    from clinforma.agents.workflow import node_planner

    c = ctx(cap=4)
    c.state.triage = {"keys": [{"key": "timing.gap", "settled": False}]}
    same = q("outcome.boundary").model_dump()
    same["outcomes"] = ["negative", "negative"]
    reply = {"fields": [fv("timing.gap", "no gap", "default")],
             "questions": [same, q("outcome.censoring").model_dump()], "not_asked": []}
    seen = _fake_llm(c, [reply])
    out = node_planner(c)
    assert len(seen) == 3 and [x.key for x in out.questions] == ["outcome.censoring"]
    assert [r["n"] for r in c.trace.records if r["kind"] == "questions_dropped"] == [1]


@pytest.mark.demo_data  # looks codes up in the demo vocabulary
def test_specialist_must_ask_or_explain_its_defaults():
    from clinforma.agents.profiles import load_profiles
    from clinforma.agents.workflow import node_specialist

    c = ctx()
    measured = fv("cohort.inclusion.sodium_measured", "not required", "default")
    silent = {"fields": [measured], "questions": []}
    seen = _fake_llm(c, [silent])
    assert node_specialist(c, load_profiles()["lab"], []).questions == []    # kept by code after the retries
    assert len(seen) == 3 and "open keys cohort.inclusion.sodium_measured" in seen[1]
    asked = {"fields": [measured], "questions": [q("cohort.inclusion.sodium_measured").model_dump()]}
    _fake_llm(c, [asked])
    assert node_specialist(c, load_profiles()["lab"], []).questions[0].key == "cohort.inclusion.sodium_measured"


def test_single_agent_finish_needs_its_defaults_covered():
    from clinforma.agents.schemas import SingleAgentFinal
    from clinforma.agents.single_agent import final_coverage

    c = ctx(user=ScriptedUser({}), cap=4)
    c.desk.ask(q("outcome.boundary"), "single")
    final = SingleAgentFinal(spec=[fv("outcome.boundary", "day 30 counts", "default"),
                                   fv("cohort.sampling", "every stay", "default"),
                                   fv("outcome.window", "30 days", "request")],
                             config_yaml="x", summary="s")
    errs = final_coverage(c, final)
    assert errs == ["open keys cohort.sampling: for each, ask the user with ask_user (3 questions left) or list it "
                    "in not_asked with the reason no patient's label depends on it (or 'question budget')"]
    claimed = SingleAgentFinal.model_validate({**final.model_dump(),
                                               "not_asked": [{"key": "cohort.sampling", "reason": "question budget"}]})
    assert "only 1 of 4 questions are used" in final_coverage(c, claimed)[0]
    for k in ("cohort.trigger", "outcome.censoring", "timing.gap"):
        c.desk.ask(q(k), "single")
    assert final_coverage(c, claimed) == []


@pytest.mark.demo_data  # looks codes up in the demo vocabulary
def test_only_answers_carry_the_users_authority():
    from clinforma.agents.questions import user_source_problems
    from clinforma.agents.schemas import FieldValue
    from clinforma.agents.workflow import node_planner

    fields = [FieldValue(key="cohort.sampling", value="every stay", source="user"),
              FieldValue(key="outcome.boundary", value="day 30 counts", source="user")]
    assert user_source_problems(fields, {"outcome.boundary"}) == [
        "source 'user' on cohort.sampling, but the user was not asked about it: use request, default or agent "
        "(a value that follows from an answer to another key is 'agent')"]
    assert user_source_problems(fields, {"outcome.boundary", "cohort.sampling"}) == []

    c = ctx()
    claimed = {"fields": [fv("cohort.sampling", "every stay", "user")], "questions": [q("cohort.sampling").model_dump()]}
    seen = _fake_llm(c, [claimed])
    kept = node_planner(c)
    assert len(seen) == 3 and "source 'user' on cohort.sampling" in seen[1]
    # a reply kept by code that still claims it is written as a default, so the question is still asked
    apply_proposal(c, kept, PLANNER)
    assert c.state.spec.get("cohort.sampling").source == FieldSource.DEFAULT
    asked = []
    c.desk = QuestionDesk(ScriptedUser({}), cap=4)
    c.desk.user.ask = lambda qd: asked.append(qd.key) or "every stay"
    ask_round(c, [(PLANNER, ProposalOut.model_validate(claimed))])
    assert asked == ["cohort.sampling"]


def test_single_agent_may_not_claim_an_unasked_answer():
    from clinforma.agents.schemas import SingleAgentFinal
    from clinforma.agents.single_agent import final_coverage

    c = ctx()
    final = SingleAgentFinal(spec=[fv("outcome.event", "sodium below 135 in the chosen codes", "user")],
                             config_yaml="x", summary="s")
    assert final_coverage(c, final)[0].startswith("source 'user' on outcome.event")
