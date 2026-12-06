"""The `single-aligned` ablation arm: the single agent with the multi-agent systems' general improvements (r2 hand-off,
r3 catalogue, keep rule, bound removal, window checks, team conventions), each on the team's own rules."""
import copy

import pytest

from clinforma import prompts
from clinforma.agents import single_aligned as sa
from clinforma.agents.catalogue import applicable
from clinforma.agents.questions import NO_PREFERENCE, QuestionDesk, ScriptedUser
from clinforma.agents.schemas import QuestionDraft, ShapeOut, SingleAlignedFinal
from clinforma.agents.toolkit import Context
from clinforma.agents.workflow import RESHOW_NOTE, STRICT_NOTE, resolved_codes
from clinforma.eval.check_task import load_task
from clinforma.eval.simulated_user import SimulatedUser
from clinforma.llm import Budget, FakeBackend, LLMClient, LLMConfig, LLMError, ToolArgError
from clinforma.orchestrator import _policies, run_system
from clinforma.spec import FieldSource, TaskSpec
from clinforma.state import SYSTEMS, Caps, RunState, is_single_agent
from clinforma.tools.client import ToolClient
from clinforma.tools.lookup_codes import known_codes
from clinforma.trace import Trace, read_trace
from tests.agents.test_r3_checks import BE, HB, MEASURED, TWO_FLAGS
from tests.agents.test_resolve import ANSWER, GLUCOSE, RIGHT, WRONG
from tests.test_audit import hidden_as_audit
from tests.test_orchestrator import HF, QUESTION

pytestmark = pytest.mark.demo_data

DEATH_AT_DISCHARGE = {"concepts": [], "outcome_kind": "death", "predicts_at_discharge": True, "lab_value_concepts": []}
SODIUM = {"concepts": [{"name": "sodium", "description": "serum sodium", "role": "outcome"}], "outcome_kind": "lab",
          "predicts_at_discharge": False, "lab_value_concepts": ["sodium"]}


def make(replies: dict[str, list], answers: dict | None = None, request: str = "r", cap: int = 4):
    """A context whose fake model answers by reply schema (ShapeOut, SingleAlignedFinalStep, ResolveOutStep, ...),
    each list in order, its last reply repeated."""
    state = RunState(run_id="t", system="single-aligned", request=request, spec=TaskSpec(request=request))
    trace = Trace(None)
    queues = {k: list(v) for k, v in replies.items()}
    seen = []

    def respond(system, prompt, schema):
        title = schema.get("title")
        seen.append((title, system, prompt))
        q = queues[title]
        return q.pop(0) if len(q) > 1 else q[0]

    llm = LLMClient(LLMConfig(provider="fake", model="fake"), budget=Budget(None), trace=trace, use_cache=False,
                    backend=FakeBackend(respond))
    desk = QuestionDesk(ScriptedUser(answers or {}), cap=cap, known_codes=known_codes(), trace=trace)
    return Context(llm=llm, tools=ToolClient("local"), desk=desk, trace=trace, caps=Caps(), state=state), seen


def question(key, item=None, alternatives=("leave them out", "keep them"), outcomes=("excluded", "negative")):
    d = copy.deepcopy(QUESTION)
    d.update(key=key, question=f"About {key}?", alternatives=list(alternatives), outcomes=list(outcomes))
    if item:
        d["item"] = item
    return d


def final(**kw) -> SingleAlignedFinal:
    return SingleAlignedFinal.model_validate({"spec": [], "config_yaml": "x", "summary": "s", **kw})


def items_for(shape: dict):
    return applicable(sa.shape_record(ShapeOut.model_validate(shape)))


def kinds(c, kind):
    return [r for r in c.trace.records if r["kind"] == kind]


# --------------------------------------------------------------------------- registration and prompts

def test_the_arm_is_a_system_of_its_own_and_a_single_agent():
    assert "single-aligned" in SYSTEMS and "single-aligned" in _policies()
    assert is_single_agent("single") and is_single_agent("single-aligned") and not is_single_agent("adaptive")
    with pytest.raises(ValueError, match="only the single agent takes notes"):
        run_system("single-aligned", "Predict something.", user=None, notes="specialist")


def test_the_prompts_carry_the_team_conventions_and_the_plain_single_agent_does_not():
    system = sa.system_prompt()
    conv = prompts.load("team_conventions")
    assert system.startswith(prompts.load("single_agent")) and prompts.load("single_aligned") in system
    assert system.index(prompts.load("aces_guide")) < system.index(conv) < system.index(prompts.keys_text())
    assert conv not in prompts.system_prompt("single_agent")
    resolve = sa.resolve_system_prompt()
    assert "You write the config from these codes later" in resolve and "The implementer" not in resolve
    assert "{" not in resolve.split("\n\n", 3)[0] and "prefix regexes" in resolve and conv in resolve
    assert set(sa.PROMPTS) <= set(prompts.hashes(sa.PROMPTS))


def test_the_evaluation_runner_and_the_run_command_accept_the_arm(tmp_path):
    from tests.test_notes_ablation import _evaluate_module
    ev = _evaluate_module()
    entries = ev.parse_systems(["single", "single-aligned", "fixed", "adaptive"])
    assert [(e.label, e.system) for e in entries][1] == ("single-aligned", "single-aligned")
    job = ev.Job(entries[1], HF, HF.name, 0)
    cmd = ev.command(job, {"tools": "mcp", "caps": {"token_cap": 600000, "max_questions": 4}}, tmp_path / "s.json")
    assert cmd[cmd.index("--system") + 1] == "single-aligned" and "--notes" not in cmd
    with pytest.raises(SystemExit, match="only the single agent takes notes"):
        ev.parse_systems([{"label": "x", "system": "single-aligned", "notes": "specialist"}])
    from clinforma import run
    with pytest.raises(SystemExit):
        run.main(["--system", "single-aligned", "--task", str(HF), "--notes", "specialist"])


# --------------------------------------------------------------------------- the request's shape and the checklist

def test_the_shape_tags_pick_the_checklist():
    c, seen = make({"ShapeOut": [SODIUM]})
    items = sa.node_shape(c)
    assert [(i.id, i.key) for i in items] == [("lab_measured:sodium", "cohort.inclusion.sodium_measured"),
                                              ("lab_threshold:sodium", "codes.sodium.threshold")]
    assert seen[0][1] == sa.shape_system_prompt() and seen[0][2] == "# Request\nr"
    assert c.state.meta["shape"]["concepts"][0]["owner"] == "single" and c.state.triage is None
    assert [r["items"][0]["id"] for r in kinds(c, "catalogue_items")] == ["lab_measured:sodium"]

    c, _ = make({"ShapeOut": [DEATH_AT_DISCHARGE]})
    assert [i.id for i in sa.node_shape(c)] == ["death_record", "hospice", "transfer", "against_advice"]


def test_a_lab_tag_that_is_no_concept_is_dropped_and_a_reply_that_never_validates_leaves_no_checklist():
    c, _ = make({"ShapeOut": [{**SODIUM, "lab_value_concepts": ["hyponatremia", "sodium"]}]})
    assert [i.id for i in sa.node_shape(c)] == ["lab_measured:sodium", "lab_threshold:sodium"]
    assert [r["dropped"] for r in kinds(c, "shape_repaired")] == [["hyponatremia"]]
    c, _ = make({"ShapeOut": ["not json"]})
    assert sa.node_shape(c) == [] and len(kinds(c, "shape_failed")) == 1


REQUEST = "Predict death within 30 days of discharge, by the recorded time of death."


def test_each_checklist_item_needs_a_question_a_quote_of_the_request_or_the_used_up_budget():
    items = items_for(DEATH_AT_DISCHARGE)
    c, _ = make({}, request=REQUEST, cap=3)
    errs, uncovered, _ = sa.checklist_cover(c, final(), items)
    assert [i.id for i in uncovered] == ["death_record", "hospice", "transfer", "against_advice"]
    assert "ask the user with ask_user" in errs[0] and "not accepted for a checklist item" in errs[0]

    c.desk.ask(QuestionDraft.model_validate(question("cohort.exclusion.hospice")), "single")   # under its key
    c.state.meta["catalogue_asked_items"] = {"transfer": "cohort.exclusion.transfer_out"}       # marked by the tool
    reason = [{"key": "cohort.exclusion.against_advice", "reason": "no patient's label depends on it"}]
    f = final(settled=[{"item": "death_record", "quote": "the recorded time of death"}], not_asked=reason)
    errs, uncovered, settled = sa.checklist_cover(c, f, items)
    assert [i.id for i in uncovered] == ["against_advice"] and settled == {"death_record": "the recorded time of death"}

    budget = [{"key": "cohort.exclusion.against_advice", "reason": "question budget"}]
    errs, uncovered, _ = sa.checklist_cover(c, final(not_asked=budget), items)
    assert "only once all 3 questions are used" in errs[0] and "death_record" in errs[0]
    for k in ("outcome.boundary", "outcome.censoring"):
        c.desk.ask(QuestionDraft.model_validate(question(k)), "single")
    assert c.desk.remaining == 0
    f = final(settled=[{"item": "death_record", "quote": "death within 30 days"}], not_asked=budget)
    errs, uncovered, _ = sa.checklist_cover(c, f, items)                 # the budget now holds; the quote names no record
    assert [i.id for i in uncovered] == ["death_record"] and "the quote does not settle it" in errs[0]


# --------------------------------------------------------------------------- answers

def test_ask_user_marks_checklist_items_and_applies_the_keep_rule():
    c, _ = make({}, answers={})
    items = items_for(SODIUM)
    tool = sa.ask_tool(c, items)
    out = tool.run({**MEASURED.model_dump(), "item": "lab_measured:sodium"})
    assert out["answer"] == NO_PREFERENCE and out["questions_left"] == 3
    assert MEASURED.alternatives[1] in out["code decided"]                 # the example patient stays in
    f = c.state.spec.get(MEASURED.key)
    assert f.decided_by == "code" and f.value == MEASURED.alternatives[1]
    assert sa.asked_items(c) == {"lab_measured:sodium": MEASURED.key}
    assert [(r["item"], r["extra"]) for r in kinds(c, "catalogue_asked")] == [("lab_measured:sodium", False)]

    out = tool.run(question("codes.sodium.threshold", item="not_an_item"))   # marked by its key, not the bad id
    assert "code decided" not in out and "lab_threshold:sodium" in sa.asked_items(c)
    assert tool.run(question("outcome.boundary", outcomes=("negative", "negative"))).startswith("REJECTED")
    with pytest.raises(ToolArgError):
        tool.run({**question("outcome.boundary"), "why": "extra field"})
    # code's keep decision stands in the final spec; the agent's other fields are written as the plain arm writes them
    sa.apply_spec(c, final(spec=[{"key": MEASURED.key, "value": "leave them out", "source": "default"},
                                 {"key": "outcome.window", "value": "30 days", "source": "request"}]))
    assert c.state.spec.get(MEASURED.key).value == MEASURED.alternatives[1]
    assert c.state.spec.get("outcome.window").source == FieldSource.REQUEST


def finish_codes(key, codes, left_out=()):
    return {"thought": "done", "action": "finish", "args": {},
            "final": {"code_sets": [{"key": key, "codes": codes, "left_out": list(left_out)}]}}


def test_an_answered_code_set_comes_back_as_checked_codes():
    steps = [{"thought": "find the finger stick", "action": "lookup_codes", "args": {"query": "glucose finger"}},
             finish_codes("codes.glucose", ["LAB//RESULT//50931//mg/dL", "finger-stick glucose"]),   # not a code
             finish_codes("codes.glucose", GLUCOSE)]
    c, seen = make({"ResolveOutStep": steps}, answers={"codes.glucose": ANSWER, "codes.glucose.threshold": "below 70",
                                                      "codes.potassium": NO_PREFERENCE})
    tool = sa.ask_tool(c, [])
    out = tool.run(question("codes.glucose", alternatives=("serum only", "serum and finger stick")))
    assert out["answer"] == ANSWER
    assert out["codes that implement the user's answer (use exactly these for this field)"] == GLUCOSE
    assert resolved_codes(c) == {"codes.glucose": GLUCOSE} and [t for t, _, _ in seen] == ["ResolveOutStep"] * 3
    assert seen[0][1] == sa.resolve_system_prompt()
    assert "# Answered code sets to resolve" in seen[0][2] and f"The user's answer: {ANSWER}" in seen[0][2]
    assert "'finger-stick glucose'" in seen[2][2]                          # the rejection said why
    assert [r["by"] for r in kinds(c, "resolve")] == ["single"]
    for k in ("codes.glucose.threshold", "codes.potassium"):              # a cut-off and no preference: no resolve
        assert "codes that implement" not in str(tool.run(question(k)))
    assert len(seen) == 3


def test_a_failed_resolve_still_gives_the_answer():
    c, _ = make({"ResolveOutStep": [LLMError("provider down")]}, answers={"codes.glucose": ANSWER})
    out = sa.ask_tool(c, []).run(question("codes.glucose"))
    assert out["answer"] == ANSWER and "codes that implement the user's answer (use exactly these for this field)" \
        not in out and [r["key"] for r in kinds(c, "resolve_failed")] == ["codes.glucose"]


def test_a_same_description_twin_must_be_in_the_answer_or_left_out():
    steps = [finish_codes("codes.creatinine", ["LAB//RESULT//50912//mg/dL"]),
             finish_codes("codes.creatinine", ["LAB//RESULT//50912//mg/dL"], ["LAB//RESULT//51081//mg/dL: urine"])]
    c, seen = make({"ResolveOutStep": steps}, answers={"codes.creatinine": "Serum creatinine only."})
    out = sa.ask_tool(c, []).run(question("codes.creatinine"))
    assert "51081" in seen[1][2]
    assert out["codes that implement the user's answer (use exactly these for this field)"] == ["LAB//RESULT//50912//mg/dL"]
    assert c.state.meta["resolved_left_out"] == {"codes.creatinine": ["LAB//RESULT//51081//mg/dL"]}


def test_a_checklist_question_about_a_small_group_of_stays_is_queued_and_asked_at_the_finish_if_a_slot_remains():
    c, _ = make({}, answers={"cohort.inclusion.sodium_measured": "Leave them out."}, cap=4)
    items = items_for(DEATH_AT_DISCHARGE) + items_for(SODIUM)
    tool = sa.ask_tool(c, items)
    for item in ("hospice", "transfer", "against_advice"):
        assert tool.run(question(f"cohort.exclusion.{item}", item=item)).startswith("QUEUED")
    assert c.desk.asked == [] and [e["item"] for e in sa.queued(c)] == ["hospice", "transfer", "against_advice"]
    assert tool.run(question("cohort.exclusion.hospice", item="hospice")).startswith("REJECTED")   # queued once
    assert tool.run(question("cohort.exclusion.transfer", item="transfer",
                             outcomes=("negative", "negative"))).startswith("REJECTED")       # an invalid question
    assert len(c.desk.rejected) == 2
    out = tool.run(question("cohort.inclusion.sodium_measured", item="lab_measured:sodium"))  # tier 1: asked now
    assert out["answer"] == "Leave them out." and c.desk.remaining == 3
    # a queued question covers its item, and its key, without counting as a question used
    f = final(spec=[{"key": "cohort.exclusion.hospice", "value": "kept", "source": "default"}])
    assert [i.id for i in sa.checklist_cover(c, f, items)[1]] == ["death_record", "lab_threshold:sodium"]
    assert sa.coverage(c, f) == []
    budget = final(not_asked=[{"key": "outcome.censoring", "reason": "question budget"}])
    assert "only 1 of 4 questions are used" in sa.coverage(c, budget)[0]
    # at the finish: two extras at most, in order; the third stays queued and covered
    lines = sa.ask_queued(c)
    assert len(lines) == 2 and lines[0].startswith("- [cohort.exclusion.hospice]") and "code decided" in lines[0]
    assert [q.draft.key for q in c.desk.asked][1:] == ["cohort.exclusion.hospice", "cohort.exclusion.transfer"]
    assert c.state.meta["catalogue_extra_asked"] == 2 and [e["item"] for e in sa.queued(c)] == ["against_advice"]
    assert sa.ask_queued(c) == [] and c.desk.remaining == 1
    assert "against_advice" not in [i.id for i in sa.checklist_cover(c, final(), items)[1]]


def test_no_queued_question_is_asked_at_the_forced_final():
    c, _ = make({"SingleAlignedFinalStep": [{"thought": "t", "action": "lookup_codes", "args": {"query": "x"}}],
                 "SingleAlignedFinal": [{"spec": [], "config_yaml": "x", "summary": "s"}]})
    assert not sa.forced_final(c)
    c.caps = Caps(max_tool_steps=1)
    res = c.llm.tool_loop("single", "s", "t", [sa.lookup_tool(c)], SingleAlignedFinal, max_steps=1,
                          accept=lambda f: "forced" if sa.forced_final(c) else None)
    assert res.stopped == "step_cap" and [s["observation"] for s in res.steps][-1] == "forced"


# --------------------------------------------------------------------------- configs

def test_code_checks_at_finish_are_shown_once():
    c, _ = make({})
    c.state.meta["resolved_codes"] = {"codes.glucose": GLUCOSE}
    msg = sa.config_problems(c, final(config_yaml=WRONG))
    assert msg.startswith(sa.ADVICE_NOTE) and "leaves out ICU_CHART//225664//UNK" in msg
    assert sa.config_problems(c, final(config_yaml=WRONG)) is None         # finishing again keeps it
    assert sa.config_problems(c, final(config_yaml=RIGHT)) is None

    c, _ = make({})
    assert "has value_min -30" in sa.config_problems(c, final(config_yaml=BE))   # can be negative: advice only


def test_a_window_check_needs_words_of_the_request_to_be_kept():
    c, _ = make({})
    assert sa.config_problems(c, final(config_yaml=TWO_FLAGS)).startswith(STRICT_NOTE)
    assert sa.config_problems(c, final(config_yaml=TWO_FLAGS)).startswith(RESHOW_NOTE)
    assert sa.config_problems(c, final(config_yaml=TWO_FLAGS)) is None
    request = "Predict death in the first week, excluding deaths after the first day of the stay."
    c, _ = make({}, request=request)
    kept = [{"check": "gap", "quote": "excluding deaths after the first day"}]
    assert sa.config_problems(c, final(config_yaml=TWO_FLAGS, kept=kept)) is None


def test_test_config_runs_the_patients_without_a_vacuous_bound():
    patients = [{"probes": [], "note": "no glucose", "events": [
        {"time": "2170-01-01 08:00", "code": "HOSPITAL_ADMISSION//EW EMER.//EMERGENCY ROOM", "value": None}],
        "expected": [{"prediction_time": "2170-01-02 08:00", "label": False}]}]
    c, _ = make({})
    out = sa.test_tool(c).run({"config_yaml": HB, "patients": patients})
    assert out.startswith("Code removed the value bound of glucose") and "1/1 patients pass" in out
    assert "value_min" not in c.state.configs[-1].yaml and c.state.configs[-1].audit.all_passed
    assert [r["predicates"] for r in kinds(c, "bound_removed")] == [["glucose"]]
    c, _ = make({}, request="Predict a numeric hemoglobin result below 7 g/dL.")
    out = sa.test_tool(c).run({"config_yaml": HB, "patients": patients})
    assert not out.startswith("Code removed") and "value_min" in c.state.configs[-1].yaml


# --------------------------------------------------------------------------- end to end

READM_AT_DISCHARGE = {"concepts": [{"name": "heart_failure", "description": "heart failure", "role": "inclusion"}],
                      "outcome_kind": "readmission", "predicts_at_discharge": True, "lab_value_concepts": []}


def test_end_to_end_on_the_hf_task(tmp_path):
    task = load_task(HF)
    ref = task.reference_yaml
    patients = [p.model_dump() for p in hidden_as_audit(task)]
    spec = [{"key": "outcome.boundary", "value": "day 30 counts", "source": "user", "rationale": "asked", "evidence": []}]
    quote = "any new hospital admission, of any type"
    steps = [
        {"thought": "codes", "action": "lookup_codes", "args": {"query": "heart failure", "prefix": "DIAGNOSIS"}},
        {"thought": "boundary", "action": "ask_user", "args": QUESTION},
        *({"thought": item, "action": "ask_user", "args": question(f"cohort.exclusion.{item}", item=item)}
          for item in ("transfer", "hospice", "against_advice")),
        {"thought": "run", "action": "run_config", "args": {"config_yaml": ref}},
        {"thought": "test", "action": "test_config", "args": {"config_yaml": ref, "patients": patients}},
        {"thought": "done", "action": "finish", "args": {}, "final": {"spec": spec, "config_yaml": ref, "summary": "s"}},
        *[{"thought": "quote", "action": "finish", "args": {},
           "final": {"spec": spec, "config_yaml": ref, "summary": "s", "settled": [
               {"item": "readmission_definition", "quote": quote}]}}] * 2,     # the queued answers, then accepted
    ]
    backend = FakeBackend(lambda system, prompt, schema: READM_AT_DISCHARGE if schema.get("title") == "ShapeOut"
                          else steps.pop(0))
    state = run_system("single-aligned", task.request, user=SimulatedUser(task.hidden_spec),
                       llm_cfg=LLMConfig(provider="fake", model="fake"), caps=Caps(), task_id=task.task_id,
                       use_cache=False, tools_backend="local", run_dir=tmp_path / "run", backend=backend)
    assert state.status == "done" and state.stopped == "finish" and state.system == "single-aligned"
    assert state.final_config == ref and not steps
    # the three exclusions were queued; at the finish code asked two (the extras limit) in the slots left
    assert [q.draft.key for q in state.questions] == ["outcome.boundary", "cohort.exclusion.transfer",
                                                      "cohort.exclusion.hospice"]
    assert {k: f.decided_by for k, f in state.spec.fields.items() if k.startswith("cohort.exclusion.")} == {
        "cohort.exclusion.transfer": "code", "cohort.exclusion.hospice": "code"}
    trace = read_trace(tmp_path / "run")
    assert [r["item"] for r in trace if r["kind"] == "catalogue_queued"] == ["transfer", "hospice", "against_advice"]
    assert [(r["item"], r["extra"]) for r in trace if r["kind"] == "catalogue_asked"] == [("transfer", True),
                                                                                          ("hospice", True)]
    assert [r["items"] for r in trace if r["kind"] == "catalogue_queued_unasked"] == [["against_advice"]]
    assert sa.QUEUED_NOTE in backend.calls[-1]["prompt"]
    assert state.meta["catalogue_settled"] == {"outcome.event": quote}
    assert state.meta["llm"]["cache_scope"] == "single-aligned" and "team_conventions" in state.meta["prompts"]
    assert prompts.load("team_conventions") in backend.calls[1]["system"]
    assert "# Your checklist" in backend.calls[1]["prompt"] and "`readmission_definition`" in backend.calls[1]["prompt"]
    rejected = backend.calls[-1]["prompt"]
    assert "checklist items not covered: readmission_definition (outcome.event)" in rejected
    assert [n.node for n in state.nodes] == ["shape", "single"]


def test_the_batch_config_is_rev3_with_the_arm_beside_the_three_systems():
    import yaml
    from clinforma.paths import REPO_ROOT

    def load(name):
        return yaml.safe_load((REPO_ROOT / "experiments" / name).read_text())

    mine, rev3 = load("single_aligned.yaml"), load("rev3.yaml")
    assert mine["systems"] == ["single", "single-aligned", "fixed", "adaptive"] and rev3["systems"][0] == "single"
    same = ("task_set", "runs", "workers", "llm", "caps", "tools")
    assert {k: mine[k] for k in same} == {k: rev3[k] for k in same}
    assert set(mine) == set(rev3) and mine["name"] == "heldout-single-aligned" and mine["runs"] == 1
