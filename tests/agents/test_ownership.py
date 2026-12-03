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


def test_ask_round_is_round_robin_skips_answered_keys_and_stops_at_the_cap():
    asked = []

    class User:
        def ask(self, d):
            asked.append(d.key)
            return "a"

    c = ctx(User(), cap=3)
    apply_answer(c, "outcome.censoring", "?", "label 0", PLANNER)       # already answered: skipped
    props = [(PLANNER, ProposalOut(questions=[q("outcome.boundary"), q("outcome.censoring"), q("timing.gap")])),
             ("cardiology", ProposalOut(questions=[q("codes.heart_failure"), q("cohort.inclusion.heart_failure")]))]
    n = ask_round(c, props)
    assert asked == ["outcome.boundary", "codes.heart_failure", "cohort.inclusion.heart_failure"] and n == 3
    assert c.desk.remaining == 0 and len(c.state.questions) == 3
    confirm_all(c)
    assert all(f.status == FieldStatus.CONFIRMED for f in c.state.spec.fields.values())


def test_planner_must_ask_or_explain_every_open_key():
    from clinforma.agents.workflow import node_planner, open_planner_keys
    from clinforma.llm import FakeBackend, LLMClient, LLMConfig, LLMValidationError

    c = ctx()
    c.state.triage = {"keys": [{"key": "outcome.boundary", "settled": False}, {"key": "cohort.sampling", "settled": False},
                               {"key": "outcome.window", "settled": True}]}
    apply_answer(c, "cohort.sampling", "?", "first stay only", PLANNER)      # answered: no longer open
    assert open_planner_keys(c) == ["outcome.boundary"]
    silent = {"fields": [{"key": "outcome.boundary", "value": "day 30 counts", "source": "default"}], "questions": []}
    explained = {**silent, "not_asked": [{"key": "outcome.boundary", "reason": "question budget"}]}
    seen = []
    replies = [silent, silent, silent, explained]

    def respond(system, prompt, schema):
        seen.append(prompt)
        return replies[len(seen) - 1]

    c.llm = LLMClient(LLMConfig(provider="fake", model="fake"), budget=Budget(None), trace=c.trace, use_cache=False,
                      backend=FakeBackend(respond))
    with pytest.raises(LLMValidationError, match="open keys outcome.boundary"):
        node_planner(c)
    assert "# Open keys you own" in seen[0] and "- outcome.boundary" in seen[0]
    assert node_planner(c).not_asked[0].key == "outcome.boundary"
