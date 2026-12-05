"""r2: the owner turns an answered code set into codes, and the implementer's config is checked against them."""
import pytest

from clinforma.agents.profiles import load_profiles
from clinforma.agents.questions import NO_PREFERENCE, QuestionDesk, ScriptedUser
from clinforma.agents.toolkit import Context
from clinforma.agents.workflow import (
    RESOLVE_STEPS,
    answered_code_keys,
    apply_answer,
    node_implement,
    node_resolve,
    render_spec,
    resolved_codes,
)
from clinforma.llm import Budget, FakeBackend, LLMClient, LLMConfig
from clinforma.spec import FieldSource, TaskSpec
from clinforma.state import Caps, RunState
from clinforma.tools.client import ToolClient
from clinforma.trace import Trace
from tests.agents.test_ownership import q

pytestmark = pytest.mark.demo_data

ANSWER = ("Glucose means the serum and whole-blood glucose lab results and also the bedside finger-stick glucose "
          "charted in the ICU.")
GLUCOSE = ["LAB//RESULT//50931//mg/dL", "LAB//RESULT//50809//mg/dL", "ICU_CHART//225664//UNK"]


def ctx(replies):
    state = RunState(run_id="t", system="adaptive", request="r", spec=TaskSpec(request="r"))
    trace = Trace(None)
    seen = []

    def respond(system, prompt, schema):
        seen.append((schema.get("title"), prompt))
        return replies[min(len(seen), len(replies)) - 1]

    llm = LLMClient(LLMConfig(provider="fake", model="fake"), budget=Budget(None), trace=trace, use_cache=False,
                    backend=FakeBackend(respond))
    user = ScriptedUser({"codes.glucose": ANSWER, "codes.glucose.threshold": "below 70",
                         "codes.potassium": NO_PREFERENCE})
    c = Context(llm=llm, tools=ToolClient("local"), desk=QuestionDesk(user, cap=4), trace=trace, caps=Caps(),
                state=state)
    return c, seen


def answer(c, key, owner="lab"):
    c.state.spec.ensure(key, owner=owner)
    ans, _ = c.desk.ask(q(key), owner)
    apply_answer(c, key, "?", ans, owner)


def finish(codes):
    return {"thought": "done", "action": "finish", "args": {},
            "final": {"code_sets": [{"key": "codes.glucose", "codes": codes, "left_out": []}]}}


def test_the_owner_turns_an_answered_code_set_into_codes():
    c, seen = ctx([{"thought": "find the finger stick", "action": "lookup_codes", "args": {"query": "glucose finger"}},
                   finish(["LAB//RESULT//50931//mg/dL", "finger-stick glucose"]),       # not a code: rejected
                   finish(GLUCOSE)])
    for k in ("codes.glucose", "codes.glucose.threshold", "codes.potassium"):
        answer(c, k)
    assert answered_code_keys(c) == ["codes.glucose"]       # not a threshold, not a no-preference answer
    assert node_resolve(c, load_profiles()) == 1
    assert resolved_codes(c) == {"codes.glucose": GLUCOSE}
    titles = [t for t, _ in seen]
    assert titles == ["ResolveOutStep"] * 3
    assert "# Answered code sets to resolve" in seen[0][1] and f"The user's answer: {ANSWER}" in seen[0][1]
    assert "ICU_CHART//225664//UNK" in seen[1][1]           # the lookup's result is in the next step's prompt
    assert "'finger-stick glucose'" in seen[2][1]           # the rejection said why
    f = c.state.spec.get("codes.glucose")
    assert f.value == ANSWER and f.source == FieldSource.USER  # the answer itself is never overwritten
    assert (f"codes that implement the user's answer (use exactly these for this field): {', '.join(GLUCOSE)}"
            in render_spec(c))
    assert node_resolve(c, load_profiles()) == 0 and len(seen) == 3   # resolved once
    assert [r["by"] for r in c.trace.records if r["kind"] == "resolve"] == ["specialist:lab"]


def test_codes_the_owner_left_out_are_kept_for_the_lint():
    c, _ = ctx([{"thought": "done", "action": "finish", "args": {},
                 "final": {"code_sets": [{"key": "codes.glucose", "codes": GLUCOSE[:2],
                                          "left_out": ["ICU_CHART//225664//UNK: a chart value, not a lab result"]}]}}])
    answer(c, "codes.glucose")
    assert node_resolve(c, load_profiles()) == 1
    assert c.state.meta["resolved_left_out"] == {"codes.glucose": ["ICU_CHART//225664//UNK"]}


def test_a_forced_final_with_a_bad_entry_is_not_kept_or_tried_again():
    bad = finish(["LAB//RESULT//50931//mg/dL", "finger-stick glucose"])
    forced = {"code_sets": [{"key": "codes.glucose", "codes": ["LAB//RESULT//50931//mg/dL", "finger-stick glucose"],
                             "left_out": []}]}
    c, seen = ctx([bad] * RESOLVE_STEPS + [forced])
    answer(c, "codes.glucose")
    assert node_resolve(c, load_profiles()) == 0 and len(seen) == RESOLVE_STEPS + 1
    assert resolved_codes(c) == {}                    # a trimmed set would be applied as the whole answer
    assert answered_code_keys(c) == [] and node_resolve(c, load_profiles()) == 0
    assert len(seen) == RESOLVE_STEPS + 1             # the same answer is not resolved again


def test_icd_codes_listed_one_by_one_are_sent_back():
    c, seen = ctx([finish(["DIAGNOSIS//ICD//10CM//I5023"]), finish(["^DIAGNOSIS//ICD//(9CM//428|10CM//I50)"])])
    answer(c, "codes.glucose")
    assert node_resolve(c, load_profiles()) == 1 and "prefix regexes" in seen[1][1]
    assert resolved_codes(c) == {"codes.glucose": ["^DIAGNOSIS//ICD//(9CM//428|10CM//I50)"]}


CONFIG = """predicates:
  admission: {{code: {{regex: "^HOSPITAL_ADMISSION//.*"}}}}
  glucose: {{code: {{regex: "{rx}"}}}}
trigger: admission
windows:
  input:
    start: null
    end: trigger + 24h
    start_inclusive: True
    end_inclusive: True
    index_timestamp: end
  target:
    start: input.end
    end: start + 24h
    start_inclusive: False
    end_inclusive: True
    label: glucose
"""
WRONG = CONFIG.format(rx="^(LAB//RESULT//(50931|50809)//mg/dL|ICU_CHART//(220621|226537)//mg/dL)$")
RIGHT = CONFIG.format(rx="^(LAB//RESULT//(50931|50809)//mg/dL|ICU_CHART//225664//UNK)$")


def test_the_implementer_is_shown_a_lost_answer_once():
    c, seen = ctx([{"config_yaml": WRONG, "notes": ""}, {"config_yaml": RIGHT, "notes": ""}])
    c.state.meta["resolved_codes"] = {"codes.glucose": GLUCOSE}
    assert node_implement(c) == RIGHT
    assert len(seen) == 2 and "Code checked your config" in seen[1][1] and "leaves out ICU_CHART//225664//UNK" in seen[1][1]
    assert [len(r["problems"]) for r in c.trace.records if r["kind"] == "lint"] == [1]

    c, seen = ctx([{"config_yaml": WRONG, "notes": ""}])        # the implementer keeps its config: accepted
    c.state.meta["resolved_codes"] = {"codes.glucose": GLUCOSE}
    assert node_implement(c) == WRONG and len(seen) == 2

    c, seen = ctx([{"config_yaml": WRONG, "notes": ""}])        # nothing resolved: no lint
    assert node_implement(c) == WRONG and len(seen) == 1


def test_a_lint_is_shown_once_per_run_and_after_the_audit_problem():
    c, seen = ctx([{"config_yaml": WRONG, "notes": ""}])
    c.state.meta["resolved_codes"] = {"codes.glucose": GLUCOSE}
    assert node_implement(c) == WRONG and len(seen) == 2       # shown, and the config is kept
    assert node_implement(c, problem="AUDIT: patient #1 differs", prev=WRONG) == WRONG
    assert len(seen) == 3 and "AUDIT: patient #1 differs" in seen[2][1] and "Code checked" not in seen[2][1]

    c, seen = ctx([{"config_yaml": WRONG, "notes": ""}, {"config_yaml": RIGHT, "notes": ""}])
    c.state.meta["resolved_codes"] = {"codes.glucose": GLUCOSE}
    assert node_implement(c, problem="AUDIT: patient #1 differs", prev=RIGHT) == RIGHT
    follow_up = seen[1][1].split("# Problem", 1)[1]
    assert follow_up.index("AUDIT: patient #1 differs") < follow_up.index("Code checked")   # appended, not replaced
    assert "return it unchanged" in follow_up


def test_a_lint_rewrite_that_does_not_run_falls_back_to_the_config_that_ran():
    broken = "predicates: {}\n"
    c, seen = ctx([{"config_yaml": WRONG, "notes": ""}, {"config_yaml": broken, "notes": ""},
                   {"config_yaml": broken, "notes": ""}])
    c.state.meta["resolved_codes"] = {"codes.glucose": GLUCOSE}
    assert node_implement(c) == WRONG and len(seen) == 3
    assert [r["kind"] for r in c.trace.records if r["kind"] in ("lint", "lint_reverted")] == ["lint", "lint_reverted"]

    c, seen = ctx([{"config_yaml": broken, "notes": ""}, {"config_yaml": RIGHT, "notes": ""}])
    assert node_implement(c, problem="AUDIT: patient #2 differs", prev=RIGHT) == RIGHT
    assert "ACES error" in seen[1][1] and "meant to fix:\nAUDIT: patient #2 differs" in seen[1][1]


def test_the_multi_agent_implementer_vacuous_bound_is_removed_by_code():
    # r2 showed it as a lint; r3 removes it (tests/agents/test_r3_checks.py)
    hb = CONFIG.replace('glucose: {{code: {{regex: "{rx}"}}}}',
                        'glucose: {{code: "LAB//RESULT//51222//g/dL", value_min: 0, value_min_inclusive: true}}')
    hb = hb.format()
    c, seen = ctx([{"config_yaml": hb, "notes": ""}])
    assert "value_min" not in node_implement(c) and len(seen) == 1


def test_a_specialists_forced_final_keeps_its_valid_questions():
    from clinforma.agents.schemas import Concept
    from clinforma.agents.workflow import SPECIALIST_STEPS, node_specialist

    good = q("codes.glucose").model_dump()
    bad = {**q("codes.potassium").model_dump(), "outcomes": ["positive", "positive"]}  # the answer changes no label
    step = {"thought": "done", "action": "finish", "args": {}, "final": {"fields": [], "questions": [good, bad]}}
    c, seen = ctx([step] * SPECIALIST_STEPS + [{"fields": [], "questions": [good, bad]}])
    out = node_specialist(c, load_profiles()["lab"], [Concept(name="glucose", description="glucose",
                                                              role="inclusion", owner="lab")])
    assert len(seen) == SPECIALIST_STEPS + 1 and [x.key for x in out.questions] == ["codes.glucose"]
    assert [r["n"] for r in c.trace.records if r["kind"] == "questions_dropped"] == [1]
