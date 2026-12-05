"""r2: the owner turns an answered code set into codes, and the implementer's config is checked against them."""
import pytest

from clinforma.agents.profiles import load_profiles
from clinforma.agents.questions import NO_PREFERENCE, QuestionDesk, ScriptedUser
from clinforma.agents.toolkit import Context
from clinforma.agents.workflow import (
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
    assert f"codes that implement the answer (use exactly these): {', '.join(GLUCOSE)}" in render_spec(c)
    assert node_resolve(c, load_profiles()) == 0 and len(seen) == 3   # resolved once
    assert [r["by"] for r in c.trace.records if r["kind"] == "resolve"] == ["specialist:lab"]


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
