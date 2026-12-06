"""The decision catalogue (r3 P1, multi-agent systems only): code decides which items apply, their keys, coverage
and when their questions are asked; LLMs only tag the request's shape and draft the questions."""
import copy
import random
import threading
from types import SimpleNamespace

import pytest

from clinforma.agents import catalogue, workflow
from clinforma.agents.catalogue import (allowed, applicable, cover, draft_problems, normalize, quote_found, render,
                                        settles)
from clinforma.agents.profiles import load_profiles
from clinforma.agents.questions import QuestionDesk, ScriptedUser
from clinforma.agents.schemas import Concept, ProposalOut, QuestionDraft, TeamQuestionDraft, TriageOut
from clinforma.agents.toolkit import Context
from clinforma.agents.workflow import PLANNER, ask_round, proposal_problems, question_queue, question_tier
from clinforma.llm import Budget, FakeBackend, LLMClient, LLMConfig, LLMValidationError
from clinforma.spec import FIXED_KEYS, TaskSpec
from clinforma.state import Caps, RunState
from clinforma.trace import Trace
from tests.test_orchestrator import QUESTION

PROFILES = ["cardiology", "critical_care", "lab", "nephrology", "pharmacy"]
KC = frozenset(e["code"] for e in QUESTION["patient"]["events"])   # the example patient's codes
REQUEST = ("Predict 30-day readmission at the hospital discharge of every stay; readmissions of any type count. "
           "Keep stays discharged to hospice.")


def q(key, item=None):
    d = copy.deepcopy(QUESTION)
    d["key"] = key
    if item:
        d["item"] = item
    return d


def record(kind="other", discharge=False, labs=(), concepts=(), called=None):
    """A run state's triage record (as ``workflow._initial`` writes it)."""
    t = {"keys": [{"key": k, "settled": True, "stated": "as in the request"} for k in FIXED_KEYS],
         "concepts": [{"name": n, "description": n, "role": r, "owner": o} for n, r, o in concepts],
         "selected": [], "skipped": [], "outcome_kind": kind, "predicts_at_discharge": discharge,
         "lab_value_concepts": list(labs)}
    if called is not None:
        t["called"] = called
    return t


def triage_reply(**shape):
    reply = {"keys": [{"key": k, "settled": True, "stated": "as in the request"} for k in FIXED_KEYS],
             "concepts": [], "selected": [],
             "skipped": [{"specialist": p, "reason": "not needed"} for p in PROFILES]}
    return {**reply, **shape}


def make_ctx(request=REQUEST, tri=None, cap=4, user=None):
    state = RunState(run_id="t", system="adaptive", request=request, spec=TaskSpec(request=request))
    state.triage = tri
    trace = Trace(None)
    return Context(llm=SimpleNamespace(budget=Budget(None)), tools=None,
                   desk=QuestionDesk(user or ScriptedUser({}), cap=cap, trace=trace), trace=trace, caps=Caps(),
                   state=state)


def fake_llm(c, respond):
    seen = []

    def r(system, prompt, schema):
        seen.append((schema.get("title"), prompt))
        return respond(schema.get("title"), prompt)

    c.llm = LLMClient(LLMConfig(provider="fake", model="fake"), budget=Budget(None), trace=c.trace, use_cache=False,
                      backend=FakeBackend(r))
    return seen


def events(c, kind):
    return [{k: v for k, v in r.items() if k not in ("ts", "elapsed_s", "kind")}
            for r in c.trace.records if r["kind"] == kind]


@pytest.fixture
def kc(monkeypatch):
    """The example patients' codes stand in for the demo vocabulary (these tests need no demo data)."""
    monkeypatch.setattr(workflow, "known_codes", lambda: KC)


# ---------------------------------------------------------------------------
# Applicability and the table
# ---------------------------------------------------------------------------

def ids(items):
    return [i.id for i in items]


def test_every_entry_cites_a_source_and_has_a_valid_key():
    from clinforma.spec import parse_key
    assert [e.id for e in catalogue.TABLE] == ["death_record", "readmission_definition", "hospice", "transfer",
                                               "against_advice", "lab_measured", "lab_threshold"]
    for e in catalogue.TABLE:
        assert e.source and e.keywords and e.text and e.hint
        parse_key(e.key.format(c="sodium"))
    assert [e.id for e in catalogue.TABLE if e.reserve] == ["death_record", "readmission_definition"]


def test_items_follow_triage_tags():
    assert applicable(record()) == [] and applicable(None) == []
    death = applicable(record("death", discharge=True))
    assert ids(death) == ["death_record", "hospice", "transfer", "against_advice"]    # hospice first for a death
    assert [(i.key, i.owner, i.reserve) for i in death][0] == ("outcome.event", PLANNER, True)
    readm = applicable(record("readmission", discharge=True))
    assert ids(readm) == ["readmission_definition", "transfer", "hospice", "against_advice"]   # transfers first
    assert [i.key for i in readm] == ["outcome.event", "cohort.exclusion.transfer", "cohort.exclusion.hospice",
                                      "cohort.exclusion.against_advice"]
    # a composite outcome gets the readmission definition only (both would be filed under outcome.event); exits and
    # exclusion windows never get a death record
    assert ids(applicable(record("death_or_readmission"))) == ["readmission_definition"]
    assert ids(applicable(record("other", discharge=True))) == ["transfer", "hospice", "against_advice"]
    assert applicable(record("death"))[0].id == "death_record" and len(applicable(record("death"))) == 1


def test_lab_items_belong_to_the_concepts_owner_or_the_planner():
    labs = record("lab", labs=["sodium", "not_a_concept"], concepts=[("sodium", "outcome", "lab")])
    items = applicable(labs)
    assert [(i.id, i.key, i.owner, i.reserve) for i in items] == [
        ("lab_measured:sodium", "cohort.inclusion.sodium_measured", "lab", False),
        ("lab_threshold:sodium", "codes.sodium.threshold", "lab", False)]
    # the run did not call that specialist: the planner owns the items
    assert {i.owner for i in applicable({**labs, "called": ["cardiology"]})} == {PLANNER}


def test_old_triage_records_validate_and_the_reply_schema_requires_the_shape():
    old = triage_reply()
    t = TriageOut.model_validate(old)
    assert (t.outcome_kind, t.predicts_at_discharge, t.lab_value_concepts) == ("other", False, [])
    assert applicable(t) == []
    assert {"outcome_kind", "predicts_at_discharge", "lab_value_concepts"} <= set(TriageOut.model_json_schema()["required"])
    tagged = TriageOut.model_validate(triage_reply(outcome_kind="readmission", predicts_at_discharge=True))
    assert ids(applicable(tagged))[0] == "readmission_definition"


def test_the_in_hospital_death_exclusion_is_tier_3():
    assert question_tier("cohort.exclusion.in_hospital_death") == 3
    assert question_tier("cohort.exclusion.early_death") == 1          # a stay that ends early stays tier 1


# ---------------------------------------------------------------------------
# Keys, quotes, coverage and the 3 + 3 allowance
# ---------------------------------------------------------------------------

READM = applicable(record("readmission", discharge=True))
LAB = applicable(record("lab", labs=["sodium"], concepts=[("sodium", "outcome", "lab")]))


def test_code_files_only_extra_drafts_under_the_items_key():
    p = ProposalOut.model_validate({"questions": [
        q("outcome.boundary"),
        q("cohort.exclusion.discharged_to_hospice", "hospice"),           # among the first 3: keeps its key
        q("outcome.window", "no_such_item"),                               # a mark not on the checklist: cleared
        q("cohort.exclusion.planned_readmission", "readmission_definition"),   # extra, a criterion: keeps its key
        q("cohort.exclusion.transfer")]})                                  # extra under the item's key: marked
    n = normalize(p, READM)
    assert [x.key for x in n.questions] == ["outcome.boundary", "cohort.exclusion.discharged_to_hospice",
                                            "outcome.window", "cohort.exclusion.planned_readmission",
                                            "cohort.exclusion.transfer"]
    assert [x.item for x in n.questions] == [None, "hospice", None, "readmission_definition", "transfer"]
    assert normalize(n, READM) == n                                        # idempotent
    # a range or criterion question is never moved to the cut-off key, also as an extra draft
    lab = ProposalOut.model_validate({"questions": [q("codes.sodium"), q("timing.gap"), q("outcome.boundary"),
                                                    q("cohort.inclusion.sodium_range", "lab_threshold:sodium"),
                                                    q("cohort.inclusion.sodium_count", "lab_measured:sodium")]})
    n = normalize(lab, LAB)
    assert [x.key for x in n.questions][3:] == ["cohort.inclusion.sodium_range", "cohort.inclusion.sodium_measured"]
    assert [x.item for x in n.questions][3:] == ["lab_threshold:sodium", "lab_measured:sodium"]


def test_a_moved_extra_draft_takes_the_proposers_field_along():
    # r3 review: the field under the draft's old key moved with it (no open key left, no second value in the spec)
    p = ProposalOut.model_validate({
        "fields": [{"key": "cohort.exclusion.hospice_discharge", "value": "exclude", "source": "default",
                    "rationale": "usual"}],
        "questions": [q("outcome.boundary"), q("cohort.sampling"), q("outcome.censoring"),
                      q("cohort.exclusion.hospice_discharge", "hospice")]})
    n = normalize(p, READM)
    assert n.questions[3].key == "cohort.exclusion.hospice"
    assert [f.key for f in n.fields] == ["cohort.exclusion.hospice"]
    # a field already under the item's key wins
    both = ProposalOut.model_validate({**p.model_dump(), "fields": p.model_dump()["fields"] + [
        {"key": "cohort.exclusion.hospice", "value": "keep", "source": "default", "rationale": "usual"}]})
    assert [(f.key, f.value) for f in normalize(both, READM).fields] == [("cohort.exclusion.hospice", "keep")]
    # a criterion is never moved to the outcome key
    death = applicable(record("death", discharge=True))
    d = ProposalOut.model_validate({"questions": [q("outcome.boundary"), q("cohort.sampling"), q("outcome.censoring"),
                                                  q("cohort.exclusion.dead_at_discharge", "death_record")]})
    assert normalize(d, death).questions[3].key == "cohort.exclusion.dead_at_discharge"


def test_a_low_tier_checklist_item_does_not_take_a_first_draft_from_a_higher_open_key():
    # dev-r3b, readmission_30d_plain: the transfer item drafted first, the window's end set aside for the budget
    from clinforma.agents.workflow import first_draft_problems
    p = ProposalOut.model_validate({
        "questions": [q("outcome.event", "readmission_definition"), q("cohort.sampling"),
                      q("cohort.exclusion.transfer", "transfer")],
        "not_asked": [{"key": "outcome.boundary", "reason": "question budget"}]})
    errs = first_draft_problems(normalize(p, READM), READM)
    assert len(errs) == 1 and "cohort.exclusion.transfer" in errs[0] and "outcome.boundary" in errs[0]
    # the item as an extra draft, after the open key: fine
    ok = ProposalOut.model_validate({"questions": [q("outcome.event", "readmission_definition"), q("cohort.sampling"),
                                                   q("outcome.boundary"), q("cohort.exclusion.transfer", "transfer")]})
    assert first_draft_problems(normalize(ok, READM), READM) == []
    # nothing of a higher tier set aside (another tier-3 item is): the item may take a first draft
    spare = ProposalOut.model_validate({
        "questions": [q("outcome.event", "readmission_definition"), q("cohort.exclusion.transfer", "transfer")],
        "not_asked": [{"key": "cohort.exclusion.against_advice", "reason": "question budget"},
                      {"key": "cohort.exclusion.in_hospital_death", "reason": "question budget"}]})
    assert first_draft_problems(normalize(spare, READM), READM) == []
    assert first_draft_problems(normalize(p, []), []) == []          # no checklist: r2's rules only


def test_a_measurement_item_only_for_a_lab_outcome():
    # r3 review: for a trigger or a criterion ("a lactate above 2"), no patient's label depends on the measurement
    t = record("death", labs=["lactate", "sodium"], concepts=[("lactate", "inclusion", "lab"),
                                                              ("sodium", "outcome", "lab")])
    assert [i.id for i in applicable(t) if i.entry.applies == "lab"] == [
        "lab_measured:sodium", "lab_threshold:lactate", "lab_threshold:sodium"]


def test_or_greater_states_a_cut_off():
    threshold = next(i for i in LAB if i.id == "lab_threshold:sodium")
    request = "Predict a sodium of 145 mEq/L or greater in the next 24 hours."
    assert settles(threshold, "a sodium of 145 mEq/L or greater", request) is None


def test_a_quote_settles_an_item_only_with_the_requests_words_and_a_keyword():
    readm, transfer = READM[0], READM[1]
    assert quote_found("READMISSIONS of any type, count", REQUEST)
    assert settles(readm, "readmissions of any type count", REQUEST) is None
    assert settles(readm, "readmissions of any kind count", REQUEST).startswith("the quote is not in the request")
    assert settles(readm, "Predict 30-day readmission", REQUEST).startswith("the quote does not settle it")
    assert settles(transfer, "readmissions of any type count", REQUEST).startswith("the quote does not settle it")
    threshold = LAB[1]
    lab_request = "Predict a sodium below 135 mEq/L, or a low sodium, below normal, in the next 24 hours."
    assert settles(threshold, "a sodium below 135 mEq/L", lab_request) is None
    assert settles(threshold, "a low sodium", lab_request).startswith("the quote does not settle it")
    assert settles(threshold, "below normal", lab_request) == "the quote gives no cut-off value"


def test_no_label_depends_on_it_is_never_accepted_for_a_checklist_item():
    items = READM[:1]
    p = ProposalOut.model_validate({"not_asked": [{"key": "outcome.event", "reason": "no patient's label depends on it"}]})
    errs, uncovered, _ = cover(items, p, REQUEST, allowance=4)
    assert ids(uncovered) == ["readmission_definition"]
    assert "a reason that no label depends on it is not accepted" in errs[0]
    settled = ProposalOut.model_validate({**p.model_dump(),
                                          "settled": [{"item": "readmission_definition", "quote": "of any type"}]})
    assert cover(items, settled, REQUEST, allowance=4) == ([], [], {"readmission_definition": "of any type"})
    drafted = ProposalOut.model_validate({"questions": [q("outcome.event")]})
    assert cover(items, normalize(drafted, items), REQUEST, allowance=4)[0] == []


def test_question_budget_holds_only_once_the_whole_allowance_is_drafted():
    budget = [{"key": k.key, "reason": "question budget"} for k in READM]
    four = ProposalOut.model_validate({"questions": [q(k) for k in ("outcome.boundary", "outcome.censoring",
                                                                    "cohort.sampling", "outcome.window")],
                                       "not_asked": budget})
    errs, uncovered, _ = cover(READM, four, REQUEST, allowance=6)
    assert len(uncovered) == 4 and "'question budget' holds only once you have drafted 6 questions" in errs[0]
    six = four.model_copy(update={"questions": four.questions + [TeamQuestionDraft.model_validate(q(k)) for k in
                                                                 ("timing.gap", "timing.input_window")]})
    assert cover(READM, six, REQUEST, allowance=6)[:2] == ([], [])
    assert cover(READM, four, REQUEST, allowance=0)[:2] == ([], [])        # the question cap is used up


def test_three_plus_three_drafts_and_extras_only_for_checklist_items(kc):
    first = [q("outcome.boundary"), q("outcome.censoring"), q("cohort.sampling")]

    def norm(*extra):
        return normalize(ProposalOut.model_validate({"questions": first + list(extra)}), READM)

    ok = norm(q("outcome.event"), q("cohort.exclusion.hospice"), q("cohort.exclusion.transfer"))
    assert draft_problems(ok, READM) == [] and proposal_problems(ok, 6) == []
    plain = norm(q("outcome.window"))
    assert draft_problems(plain, READM) == ["beyond your first 3 questions, only questions for a checklist item are "
                                            "allowed (set `item` to its id): questions[3] (outcome.window)"]
    seven = norm(q("outcome.event"), q("cohort.exclusion.hospice"), q("cohort.exclusion.transfer"),
                 q("cohort.exclusion.against_advice"))
    assert "ask at most 6 questions: your first 3 and at most 3 more for checklist items" in draft_problems(seven, READM)
    twice = norm(q("outcome.event"), q("cohort.exclusion.planned", "readmission_definition"))
    assert draft_problems(twice, READM) == ["questions[3] and questions[4] both answer checklist item "
                                            "readmission_definition: keep one"]
    # without a checklist the r2 limit holds
    assert draft_problems(plain, []) == [] and proposal_problems(plain, 3) == ["ask at most 3 questions"]
    # code's repair keeps the first 3 and at most 3 extra drafts of items not drafted before
    kept = allowed(norm(q("outcome.window"), q("outcome.event"), q("cohort.exclusion.planned", "readmission_definition"),
                        q("cohort.exclusion.hospice"), q("cohort.exclusion.transfer"),
                        q("cohort.exclusion.against_advice")).questions)
    assert [x.key for x in kept] == ["outcome.boundary", "outcome.censoring", "cohort.sampling", "outcome.event",
                                     "cohort.exclusion.hospice", "cohort.exclusion.transfer"]
    assert [x.key for x in allowed(plain.questions)] == ["outcome.boundary", "outcome.censoring", "cohort.sampling"]


def test_the_checklist_text():
    text = render(READM, 6)
    assert text.startswith("# Your checklist")
    assert "- `readmission_definition` (key `outcome.event`): which admissions count as a readmission" in text
    assert "'question budget' holds only once you have drafted 6 questions" in text
    assert "Beyond your first 3 questions you may draft up to 3 more, only for these items" in text
    assert "`codes.sodium.threshold`): the `sodium` cut-off" in render(LAB, 5)
    assert "'question budget' holds now" in render(READM, 0)


# ---------------------------------------------------------------------------
# Proposers
# ---------------------------------------------------------------------------

def test_the_planner_sees_its_checklist_and_covers_it_with_drafts_and_quotes(kc):
    c = make_ctx(tri=record("readmission", discharge=True, called=[]))
    reply = {"questions": [q("outcome.boundary"), q("outcome.censoring"), q("cohort.sampling"),
                           q("cohort.exclusion.transfer_out", "transfer"), q("cohort.exclusion.against_advice")],
             "settled": [{"item": "readmission_definition", "quote": "readmissions of any type count"},
                         {"item": "hospice", "quote": "Keep stays discharged to hospice."}]}
    seen = fake_llm(c, lambda title, prompt: reply)
    out = workflow.node_planner(c)
    assert len(seen) == 1
    prompt = seen[0][1]
    assert "# Your checklist" in prompt and "- `readmission_definition` (key `outcome.event`)" in prompt
    assert "'question budget' holds only once you have drafted 6 questions" in prompt
    assert [x.key for x in out.questions] == ["outcome.boundary", "outcome.censoring", "cohort.sampling",
                                              "cohort.exclusion.transfer", "cohort.exclusion.against_advice"]
    assert events(c, "catalogue_drafts") == [{"by": "planner", "drafts": [
        {"item": "transfer", "key": "cohort.exclusion.transfer", "extra": True},
        {"item": "against_advice", "key": "cohort.exclusion.against_advice", "extra": True}]}]
    assert events(c, "catalogue_settled") == [{"by": "planner", "items": [
        {"item": "readmission_definition", "quote": "readmissions of any type count"},
        {"item": "hospice", "quote": "Keep stays discharged to hospice."}]}]
    assert events(c, "catalogue_uncovered") == []


def test_an_item_already_asked_leaves_the_checklist(kc):
    c = make_ctx(tri=record("readmission", discharge=True, called=[]))
    c.desk.ask(QuestionDraft.model_validate(q("cohort.exclusion.hospice")), PLANNER)
    assert ids(workflow.catalogue_items(c, PLANNER)) == ["readmission_definition", "transfer", "against_advice"]
    assert workflow.catalogue_items(c, "lab") == []


def test_a_planner_final_that_leaves_items_uncovered_is_accepted_and_traced(kc):
    c = make_ctx(tri=record("readmission", discharge=True, called=[]))
    reply = {"questions": [q("outcome.boundary")],
             "not_asked": [{"key": "outcome.event", "reason": "no patient's label depends on it"}],
             "settled": [{"item": "hospice", "quote": "hospice discharges are kept"},          # not the request's words
                         {"item": "transfer", "quote": "Predict 30-day readmission"}]}         # says nothing of transfers
    seen = fake_llm(c, lambda title, prompt: reply)
    out = workflow.node_planner(c)             # rejected on every attempt: kept by code, no loop and no crash
    assert len(seen) == 3
    retry = seen[1][1]
    assert "checklist items not covered: readmission_definition (outcome.event); transfer" in retry
    assert "is not accepted for a checklist item" in retry
    assert "the quote is not in the request" in retry and "the quote does not settle it" in retry
    assert [x.key for x in out.questions] == ["outcome.boundary"]
    assert events(c, "catalogue_uncovered") == [{"by": "planner", "items": ["readmission_definition", "transfer",
                                                                             "hospice", "against_advice"]}]
    assert [e["role"] for e in events(c, "check_fallback")] == ["planner"]


def test_a_specialist_forced_final_after_the_step_cap_is_accepted_and_traced(kc):
    c = make_ctx(request="Predict a low sodium in the next 24 hours.",
                 tri=record("lab", labs=["sodium"], concepts=[("sodium", "outcome", "lab")], called=["lab"]))
    final = {"questions": [q("codes.sodium"), q("cohort.inclusion.sodium_measured")]}    # the cut-off is never covered

    def respond(title, prompt):
        if title == "ProposalOutStep":
            return {"thought": "done", "action": "finish", "args": {}, "final": final}
        return final

    seen = fake_llm(c, respond)
    concept = Concept(name="sodium", description="serum sodium", role="outcome", owner="lab")
    out = workflow.node_specialist(c, load_profiles()["lab"], [concept])
    assert len(seen) == workflow.SPECIALIST_STEPS + 1
    assert "REJECTED: checklist items not covered: lab_threshold:sodium (codes.sodium.threshold)." in seen[-1][1]
    assert "# Your checklist" in seen[0][1] and "`lab_measured:sodium`" in seen[0][1]
    assert [(x.key, x.item) for x in out.questions] == [("codes.sodium", None),
                                                        ("cohort.inclusion.sodium_measured", "lab_measured:sodium")]
    assert events(c, "catalogue_uncovered") == [{"by": "specialist:lab", "items": ["lab_threshold:sodium"]}]


def test_triage_tags_the_shape_and_code_repairs_only_a_lab_name_that_is_not_a_concept():
    c = make_ctx(request="Predict a low sodium in the next 24 hours.")
    shape = {"concepts": [{"name": "sodium", "description": "serum sodium", "role": "outcome", "owner": "lab"}],
             "selected": [{"specialist": "lab", "reason": "sodium"}],
             "skipped": [{"specialist": p, "reason": "not needed"} for p in PROFILES if p != "lab"],
             "outcome_kind": "lab", "lab_value_concepts": ["sodium", "serum_sodium"]}
    seen = fake_llm(c, lambda title, prompt: triage_reply(**shape))
    out = workflow.node_triage(c, load_profiles())
    assert len(seen) == 3 and "lab_value_concepts must name concepts listed in concepts, not serum_sodium" in seen[1][1]
    assert out.lab_value_concepts == ["sodium"] and out.outcome_kind == "lab"
    assert events(c, "triage_shape_repaired") == [{"dropped": ["serum_sodium"]}]
    c = make_ctx()
    broken = triage_reply(**shape)
    broken["keys"] = broken["keys"][:-1]
    fake_llm(c, lambda title, prompt: broken)
    with pytest.raises(LLMValidationError):                 # any other problem still fails the run, as before
        workflow.node_triage(c, load_profiles())


def test_the_initial_round_keeps_the_shape_and_asks_the_catalogue_drafts(kc):
    asked = []

    class User:
        def ask(self, d):
            asked.append((type(d).__name__, d.key))
            return "an answer"

    c = make_ctx(user=User())
    planner = {"questions": [q("outcome.boundary"), q("cohort.sampling"), q("cohort.exclusion.transfer"),
                             q("outcome.event", "readmission_definition"), q("cohort.exclusion.hospice"),
                             q("cohort.exclusion.against_advice")]}

    def respond(title, prompt):
        if title == "TriageOut":
            return triage_reply(outcome_kind="readmission", predicts_at_discharge=True)
        assert title == "ProposalOut" and "# Your checklist" in prompt
        return planner

    fake_llm(c, respond)
    workflow._initial(c, adaptive=True)
    t = c.state.triage
    assert (t["outcome_kind"], t["predicts_at_discharge"], t["lab_value_concepts"], t["called"]) == (
        "readmission", True, [], [])
    assert [i["id"] for i in events(c, "catalogue_items")[0]["items"]] == [
        "readmission_definition", "transfer", "hospice", "against_advice"]
    # the user sees plain QuestionDrafts; the extras come after the first 3 drafts, by tier: the readmission
    # definition (tier 1) takes the last slot, ahead of the hospice and against-advice extras (tier 3)
    assert asked == [("QuestionDraft", "outcome.boundary"), ("QuestionDraft", "cohort.sampling"),
                     ("QuestionDraft", "cohort.exclusion.transfer"), ("QuestionDraft", "outcome.event")]
    assert [(e["item"], e["tier"], e["extra"]) for e in events(c, "catalogue_asked")] == [
        ("transfer", 3, False), ("readmission_definition", 1, True)]
    assert len(events(c, "question")) == 4 and all("item" not in e["question"] for e in events(c, "question"))
    assert c.state.meta["catalogue_extra_asked"] == 1


# ---------------------------------------------------------------------------
# Scheduling
# ---------------------------------------------------------------------------

class Desk:
    """Accepts every question (the order is what these tests check)."""

    def __init__(self, cap):
        self.cap, self.asked = cap, []

    @property
    def remaining(self):
        return self.cap - len(self.asked)

    def ask(self, draft, by):
        assert type(draft) is QuestionDraft            # the user never sees the catalogue mark
        self.asked.append((by, draft.key))
        return "an answer", None


def desk_ctx(cap, meta=None):
    return SimpleNamespace(desk=Desk(cap), trace=Trace(None), lock=threading.RLock(), sync=lambda: None,
                           state=SimpleNamespace(spec=SimpleNamespace(get=lambda key: None),
                                                 meta={} if meta is None else meta))


@pytest.fixture
def no_apply(monkeypatch):
    monkeypatch.setattr(workflow, "apply_answer", lambda *a, **k: None)


def P(*drafts):
    return ProposalOut.model_validate({"questions": [q(*d) if isinstance(d, tuple) else q(d) for d in drafts]})


def test_an_extra_draft_only_takes_a_slot_the_first_drafts_left(no_apply):
    planner = P("outcome.boundary", "cohort.sampling", "cohort.inclusion.adult", ("outcome.event", "readmission_definition"))
    c = desk_ctx(4)
    assert ask_round(c, [(PLANNER, planner), ("lab", P("codes.sodium"))]) == 4
    assert c.desk.asked == [("lab", "codes.sodium"), (PLANNER, "outcome.boundary"), (PLANNER, "cohort.sampling"),
                            (PLANNER, "cohort.inclusion.adult")]           # never displaces a first draft
    assert events(c, "catalogue_asked") == []
    c = desk_ctx(4)
    assert ask_round(c, [(PLANNER, planner), ("lab", P())]) == 4
    assert c.desk.asked[-1] == (PLANNER, "outcome.event")                  # the slot the first drafts left
    assert events(c, "catalogue_asked") == [{"by": PLANNER, "item": "readmission_definition", "key": "outcome.event",
                                             "tier": 1, "extra": True}]
    assert c.state.meta["catalogue_extra_asked"] == 1


def test_an_extra_tier_1_lab_draft_never_goes_ahead_of_another_proposers_first_drafts(no_apply):
    lab = P("codes.sodium", "cohort.exclusion.prior_low_sodium", "cohort.inclusion.adult",
            ("codes.sodium.threshold", "lab_threshold:sodium"))
    planner = P("timing.gap", "outcome.boundary")
    c = desk_ctx(4)
    assert ask_round(c, [(PLANNER, planner), ("lab", lab)]) == 4
    assert c.desk.asked == [(PLANNER, "timing.gap"), ("lab", "codes.sodium"), ("lab", "cohort.exclusion.prior_low_sodium"),
                            (PLANNER, "outcome.boundary")]                 # the planner's tier-2 draft keeps its slot
    assert events(c, "catalogue_asked") == [] and c.state.meta.get("catalogue_extra_asked", 0) == 0
    c = desk_ctx(6)
    assert ask_round(c, [(PLANNER, planner), ("lab", lab)]) == 6
    assert c.desk.asked[3:] == [(PLANNER, "outcome.boundary"), ("lab", "cohort.inclusion.adult"),
                                ("lab", "codes.sodium.threshold")]         # after the tier-3 first draft too
    assert events(c, "catalogue_asked") == [{"by": "lab", "item": "lab_threshold:sodium",
                                             "key": "codes.sodium.threshold", "tier": 1, "extra": True}]


def test_among_the_extras_the_death_record_goes_ahead_of_the_readmission_definition(no_apply):
    planner = P("outcome.boundary", "cohort.sampling", "outcome.censoring",
                ("outcome.event", "readmission_definition"), ("outcome.event", "death_record"))
    lab = P("codes.sodium", "cohort.exclusion.prior_low_sodium", "cohort.inclusion.adult",
            ("codes.sodium.threshold", "lab_threshold:sodium"))
    proposals = [(PLANNER, planner), ("lab", lab)]
    # the extras by tier, round-robin; the two reserve items trade places, the lab's extra keeps its place
    assert [(by, m["item"]) for by, _, m in question_queue(proposals)[6:]] == [
        (PLANNER, "death_record"), ("lab", "lab_threshold:sodium"), (PLANNER, "readmission_definition")]
    assert all(not m["extra"] for _, _, m in question_queue(proposals)[:6] if m)
    c = desk_ctx(10)
    assert ask_round(c, proposals) == 8                                    # 6 first drafts and 2 extras
    assert [e["item"] for e in events(c, "catalogue_asked")] == ["death_record", "lab_threshold:sodium"]


def test_at_most_two_extra_drafts_are_asked_per_run_reserve_items_or_not(no_apply):
    planner = P("outcome.boundary", "cohort.sampling", "outcome.censoring", ("cohort.exclusion.hospice", "hospice"),
                ("cohort.exclusion.transfer", "transfer"), ("cohort.exclusion.against_advice", "against_advice"))
    meta = {}
    c = desk_ctx(10, meta)
    assert ask_round(c, [(PLANNER, planner)]) == 5                          # no reserve item among them
    assert [k for _, k in c.desk.asked][3:] == ["cohort.exclusion.hospice", "cohort.exclusion.transfer"]
    assert meta["catalogue_extra_asked"] == workflow.MAX_EXTRA_ASKED == 2
    again = [(PLANNER, P("timing.gap", "outcome.window", "timing.input_window",
                         ("outcome.event", "readmission_definition"))),
             ("lab", P("codes.sodium", "cohort.inclusion.sodium_measured", "cohort.exclusion.prior_hyponatremia",
                       ("codes.sodium.threshold", "lab_threshold:sodium")))]
    c = desk_ctx(10, meta)                                                 # a later round of the same run
    assert ask_round(c, again) == 6                                        # every first draft; neither extra
    assert events(c, "catalogue_asked") == [] and meta["catalogue_extra_asked"] == 2
    meta = {"catalogue_extra_asked": 1}                                    # one extra asked earlier in the run
    c = desk_ctx(10, meta)
    assert ask_round(c, again) == 7
    assert c.desk.asked[-1] == (PLANNER, "outcome.event") and meta["catalogue_extra_asked"] == 2


# The no-change rule: with at most 3 drafts per proposer, the r3 queue asks what r2 asked, in r2's order.

def r2_asked(proposals, remaining):
    """r2's rule: the round-robin queue (by each proposer's ranking), stable-sorted by question_tier, asked until the
    cap (every question is accepted here)."""
    queue = []
    depth = max((len(p.questions) for _, p in proposals), default=0)
    for rank in range(depth):
        for by, p in proposals:
            if rank < len(p.questions):
                queue.append((by, p.questions[rank].key))
    queue.sort(key=lambda item: question_tier(item[1]))
    return queue[:max(0, remaining)]


POOL = ["outcome.event", "outcome.window", "timing.gap", "codes.sodium", "codes.sodium.threshold",
        "cohort.inclusion.sodium_measured", "cohort.exclusion.prior_hyponatremia", "cohort.exclusion.in_hospital_death",
        "cohort.sampling", "outcome.boundary", "outcome.censoring", "cohort.trigger", "timing.prediction_time",
        "cohort.exclusion.hospice", "cohort.exclusion.transfer", "cohort.exclusion.against_advice",
        "cohort.inclusion.adult", "codes.heart_failure", "cohort.inclusion.heart_failure", "codes.icu"]
MARKS = ["death_record", "readmission_definition", "hospice", "transfer", "lab_threshold:sodium",
         "lab_measured:sodium"]


def synthetic_sets():
    hand = [
        ([(PLANNER, P("outcome.boundary", "cohort.sampling", "cohort.exclusion.hospice")),
          ("lab", P("codes.sodium", "cohort.inclusion.sodium_measured", "cohort.exclusion.prior_hyponatremia"))], 4),
        # catalogue-marked drafts among the first 3 (reserve items included) keep their keys and tiers
        ([(PLANNER, P(("outcome.event", "readmission_definition"), "outcome.boundary",
                      ("cohort.exclusion.discharged_to_hospice", "hospice"))),
          ("lab", P(("cohort.inclusion.sodium_range", "lab_threshold:sodium")))], 4),
        ([(PLANNER, P(("codes.death", "death_record"), "cohort.trigger", "cohort.exclusion.in_hospital_death")),
          ("cardiology", P("codes.heart_failure")), ("lab", P())], 3),
        ([(PLANNER, P()), ("lab", P())], 4),
        ([(PLANNER, P("outcome.boundary"))], 0),
    ]
    rnd = random.Random(1207)
    for _ in range(60):
        keys = rnd.sample(POOL, len(POOL))
        props = []
        for by in rnd.sample([PLANNER, "lab", "cardiology", "critical_care"], rnd.randint(1, 4)):
            drafts = []
            for _ in range(rnd.randint(0, 3)):
                key = keys.pop()
                drafts.append((key, rnd.choice(MARKS)) if rnd.random() < 0.3 else key)
            props.append((by, P(*drafts)))
        hand.append((props, rnd.randint(0, 4)))
    return hand


@pytest.mark.parametrize("n", range(65))
def test_with_no_extra_drafts_the_round_asks_what_r2_asked_in_r2s_order(n, no_apply):
    proposals, remaining = synthetic_sets()[n]
    assert all(len(p.questions) <= workflow.MAX_PROPOSER_QUESTIONS for _, p in proposals)
    c = desk_ctx(remaining)
    assert ask_round(c, proposals) == len(c.desk.asked)
    assert c.desk.asked == r2_asked(proposals, remaining)
    assert all(not e["extra"] for e in events(c, "catalogue_asked"))
    assert c.state.meta.get("catalogue_extra_asked", 0) == 0


# Position decides, not key: with extra drafts added, the first drafts are still asked as r2 asks them, and the
# extras (their keys are their items' keys, as normalize files them) only fill the slots left, at most 2 per run.

EXTRAS = {PLANNER: [("outcome.event", "readmission_definition"), ("cohort.exclusion.hospice", "hospice"),
                    ("cohort.exclusion.transfer", "transfer"), ("cohort.exclusion.against_advice", "against_advice")],
          "lab": [("codes.sodium.threshold", "lab_threshold:sodium"),
                  ("cohort.inclusion.sodium_measured", "lab_measured:sodium")],
          "cardiology": [("codes.potassium.threshold", "lab_threshold:potassium")],
          "critical_care": [("codes.lactate.threshold", "lab_threshold:lactate")]}


def sets_with_extras():
    rnd = random.Random(1214)
    taken = {k for drafts in EXTRAS.values() for k, _ in drafts}
    sets = []
    for _ in range(40):
        keys = rnd.sample([k for k in POOL if k not in taken], len(POOL) - len(taken))
        props = []
        for by in rnd.sample(list(EXTRAS), rnd.randint(1, 4)):
            pool = EXTRAS[by]
            if by == PLANNER and rnd.random() < 0.5:                       # a death outcome: the death record
                pool = [("outcome.event", "death_record")] + pool[1:]
            extras = rnd.sample(pool, rnd.randint(0, min(catalogue.MAX_EXTRA, len(pool))))
            n = workflow.MAX_PROPOSER_QUESTIONS if extras else rnd.randint(0, workflow.MAX_PROPOSER_QUESTIONS)
            firsts = [(keys.pop(), rnd.choice(MARKS)) if rnd.random() < 0.3 else keys.pop() for _ in range(n)]
            props.append((by, P(*firsts, *extras)))
        sets.append((props, rnd.randint(0, 12), rnd.randint(0, workflow.MAX_EXTRA_ASKED)))
    return sets


@pytest.mark.parametrize("n", range(40))
def test_extra_drafts_never_displace_a_first_draft(n, no_apply):
    proposals, remaining, before = sets_with_extras()[n]
    first = workflow.MAX_PROPOSER_QUESTIONS
    meta = {"catalogue_extra_asked": before}                               # extras asked earlier in the run
    c = desk_ctx(remaining, meta)
    assert ask_round(c, proposals) == len(c.desk.asked)
    head = r2_asked([(by, SimpleNamespace(questions=p.questions[:first])) for by, p in proposals], remaining)
    assert c.desk.asked[:len(head)] == head
    extras = [(by, d.key) for by, p in proposals for d in p.questions[first:]]
    tail = c.desk.asked[len(head):]
    assert set(tail) <= set(extras)
    assert len(tail) == min(remaining - len(head), workflow.MAX_EXTRA_ASKED - before, len(extras))
    assert [question_tier(k) for _, k in tail] == sorted(question_tier(k) for _, k in tail)
    assert meta["catalogue_extra_asked"] == before + len(tail)
    assert [e["item"] for e in events(c, "catalogue_asked") if e["extra"]] == [
        d.item for by, k in tail for b, p in proposals if b == by for d in p.questions[first:] if d.key == k]
