"""r3 (multi-agent only): code's window checks, the removal of vacuous value bounds, the no-preference keep rule for
cohort restrictions, the same-description twin check and the team conventions."""
import copy
from pathlib import Path

import pytest

from clinforma import prompts
from clinforma.agents import codesets, team_checks
from clinforma.agents.questions import NO_PREFERENCE, QuestionDesk, ScriptedUser
from clinforma.agents.schemas import QuestionDraft
from clinforma.agents.workflow import (
    RESHOW_NOTE,
    STRICT_NOTE,
    answered_examples_text,
    apply_answer,
    keep_rule_applies,
    kept_alternative,
    node_implement,
    sys_prompt,
)
from clinforma.spec import FieldSource, FieldStatus
from tests.agents.test_resolve import CONFIG, ctx
from tests.test_orchestrator import QUESTION

pytestmark = pytest.mark.demo_data

# --------------------------------------------------------------------------- window checks (team_checks)

STAY = """predicates:
  admission: {code: {regex: "^HOSPITAL_ADMISSION//"}}
  discharge: {code: {regex: "^HOSPITAL_DISCHARGE//"}}
  death: {code: MEDS_DEATH}
trigger: admission
windows:
%s
"""


def windows(**named: str) -> str:
    return STAY % "".join(f"  {n}: {v}\n" for n, v in named.items())


def test_one_period_with_two_flags_is_flagged():
    two = windows(gap="{start: trigger, end: start + 24h, start_inclusive: False, end_inclusive: True, "
                      "has: {death: '(None, 0)'}}",
                  early="{start: trigger, end: start + 24h, start_inclusive: True, end_inclusive: True, "
                        "has: {discharge: '(None, 0)'}}")
    errs = team_checks.one_period_two_flags(two)
    assert len(errs) == 1 and "`gap`" in errs[0] and "`early`" in errs[0] and "cover the same period" in errs[0]
    same = two.replace("start_inclusive: False", "start_inclusive: True")
    assert team_checks.one_period_two_flags(same) == []
    # a window that must hold no second trigger leaves the trigger event itself out
    no_second = two.replace("has: {death: '(None, 0)'}", "has: {admission: '(None, 0)'}")
    assert team_checks.one_period_two_flags(no_second) == []


def test_windows_from_the_record_start_or_without_constraints_are_not_compared():
    # the first-stay pattern: a history window to the trigger and a first-only window, with different flags
    first = windows(input="{start: null, end: trigger, start_inclusive: True, end_inclusive: True, "
                          "has: {death: '(None, 0)'}}",
                    first_only="{start: null, end: trigger, start_inclusive: True, end_inclusive: False, "
                               "has: {discharge: '(None, 0)'}}")
    assert team_checks.one_period_two_flags(first) == []
    plain = windows(a="{start: trigger, end: start + 24h, start_inclusive: False, end_inclusive: True}",
                    b="{start: trigger, end: start + 24h, start_inclusive: True, end_inclusive: True, "
                      "has: {discharge: '(None, 0)'}}")
    assert team_checks.one_period_two_flags(plain) == []


def test_a_meds_dev_style_config_is_not_flagged():
    cfg = windows(input="{start: null, end: trigger + 24h, start_inclusive: True, end_inclusive: True, "
                        "index_timestamp: end}",
                  gap="{start: input.end, end: start + 24h, start_inclusive: False, end_inclusive: True, "
                      "has: {discharge: '(None, 0)', death: '(None, 0)'}}",
                  target="{start: gap.end, end: start -> discharge, start_inclusive: False, end_inclusive: True, "
                         "label: death}")
    assert team_checks.strict_problems(cfg) == [] and team_checks.advice_problems(cfg, ["r"]) == []


def test_history_up_to_the_trigger_minute_is_advice():
    # "no earlier discharge": a discharge at the admission's own minute (a back-to-back transfer) counts as both
    cfg = windows(prior="{start: null, end: trigger, start_inclusive: True, end_inclusive: True, "
                        "has: {discharge: '(None, 0)'}}",
                  stay="{start: trigger, end: start -> discharge, start_inclusive: True, end_inclusive: True, "
                       "label: death}")
    errs = team_checks.history_at_trigger(cfg)
    assert len(errs) == 1 and "`prior`" in errs[0] and "`stay`" in errs[0]
    assert team_checks.history_at_trigger(cfg.replace("end: trigger, start_inclusive: True, end_inclusive: True",
                                                      "end: trigger, start_inclusive: True, end_inclusive: False")) == []
    assert team_checks.strict_problems(cfg) == [] and errs == team_checks.advice_problems(cfg, ["r"])


def test_a_constraint_on_the_trigger_codes_is_no_history():
    # a discharge-triggered config that leaves out stays ending in death: the died discharge is the trigger itself
    cfg = """predicates:
  discharge: {code: {regex: "^HOSPITAL_DISCHARGE//"}}
  died: {code: HOSPITAL_DISCHARGE//DIED}
  admission: {code: {regex: "^HOSPITAL_ADMISSION//"}}
trigger: discharge
windows:
  input: {start: null, end: trigger, start_inclusive: True, end_inclusive: True, has: {died: '(None, 0)'}}
  target: {start: trigger, end: start + 30d, start_inclusive: True, end_inclusive: True, label: admission}
"""
    assert team_checks.history_at_trigger(cfg) == []


def test_no_dev_reference_config_is_flagged():
    """Gate: the dev references and their alternatives (eleven of the tasks are MEDS-DEV configs) trip no window
    check and carry no value bound that code would remove."""
    dev = Path(__file__).resolve().parents[2] / "eval" / "tasks" / "dev"
    n = 0
    for f in sorted(dev.glob("*/reference*.yaml")) + sorted(dev.glob("*/alternatives/*.yaml")):
        task = f.parent.parent if f.parent.name == "alternatives" else f.parent
        text, request = f.read_text(), (task / "request.md").read_text()
        assert team_checks.strict_problems(text) == [], f
        assert team_checks.advice_problems(text, [request]) == [], f
        assert codesets.strippable_bounds(text) == [], f
        assert team_checks.stay_end_windows(text) == [], f
        n += 1
    assert n >= 40


# --------------------------------------------------------------------------- L5 (r5, adaptive only): code settles

ICU_STAY = """predicates:
  icu_in: {code: {regex: "^ICU_ADMISSION//"}}
  icu_out: {code: {regex: "^ICU_DISCHARGE//"}}
  hosp_out: {code: {regex: "^HOSPITAL_DISCHARGE//"}}
  death: {code: MEDS_DEATH}
trigger: icu_in
windows:
  early: {start: trigger, end: start + 24h, start_inclusive: True, end_inclusive: True, has: {%s}}
"""


def test_l5_a_window_from_the_trigger_minute_that_only_forbids_the_stays_end_is_flagged():
    early = "{start: trigger, end: start + 48h, start_inclusive: True, end_inclusive: True, has: {%s}}"
    flagged = lambda has, **more: team_checks.stay_end_windows(windows(early=early % has, **more))  # noqa: E731
    assert flagged("discharge: '(None, 0)'") == ["early"]
    assert flagged("discharge: '(None, 0)', death: '(None, 0)'") == ["early"]
    assert flagged("death: '(None, 0)'") == []                                   # no discharge: nothing to end
    assert flagged("discharge: '(None, 0)', admission: '(None, 0)'") == []       # forbids another event too
    assert flagged("discharge: '(1, None)'") == []                                # requires, does not forbid
    assert flagged("discharge: '(None, 0)'", other="{start: trigger, end: start + 48h, start_inclusive: False, "
                   "end_inclusive: True, has: {death: '(None, 0)'}}") == []        # L1's case: one period, two flags
    has = "has: {discharge: '(None, 0)'}"
    for w in (f"{{start: trigger, end: start + 48h, start_inclusive: False, end_inclusive: True, {has}}}",
              f"{{start: trigger, end: start -> discharge, start_inclusive: True, end_inclusive: True, {has}}}",
              f"{{start: trigger, end: start + 48h, start_inclusive: True, end_inclusive: True, {has}, label: death}}",
              f"{{start: null, end: trigger, start_inclusive: True, end_inclusive: True, {has}}}"):
        assert team_checks.stay_end_windows(windows(w=w)) == [], w
    assert team_checks.stay_end_windows(windows(early=early % "discharge: '(None, 0)'").replace(
        "trigger: admission", "trigger: discharge")) == []                        # no stay starts at the trigger
    # an ICU stay ends with an ICU discharge; a hospital discharge is another kind of stay
    assert team_checks.stay_end_windows(ICU_STAY % "icu_out: '(None, 0)', death: '(None, 0)'") == ["early"]
    assert team_checks.stay_end_windows(ICU_STAY % "hosp_out: '(None, 0)'") == []


BLOCK = """predicates:
  admission: {code: {regex: "^HOSPITAL_ADMISSION//.*"}}
  discharge: {code: {regex: "^HOSPITAL_DISCHARGE//.*"}}
  death: {code: MEDS_DEATH}
trigger: admission
windows:
  input:
    start: null
    end: trigger + 24h
    start_inclusive: True
    end_inclusive: True
    index_timestamp: end
  early_end:  # the stay lasts 48 hours
    start: trigger
    end: start + 48h
    start_inclusive: True   # from the admission
    end_inclusive: True
    has:
      discharge: (None, 0)
      death: (None, 0)
  target:
    start: input.end
    end: start -> discharge
    start_inclusive: False
    end_inclusive: True
    label: death
"""


def test_l5_code_changes_only_that_flag_and_keeps_the_rest_of_the_text():
    import yaml

    assert team_checks.stay_end_windows(BLOCK) == ["early_end"]
    out = team_checks.open_start(BLOCK, ["early_end"])
    assert out == BLOCK.replace("start_inclusive: True   # from", "start_inclusive: False   # from")
    flow = windows(early="{start: trigger, end: start + 48h, start_inclusive: True, end_inclusive: True, "
                         "has: {discharge: '(None, 0)'}}")
    want = yaml.safe_load(flow)
    want["windows"]["early"]["start_inclusive"] = False
    assert yaml.safe_load(team_checks.open_start(flow, ["early"])) == want     # written again from its parsed form


def test_l5_code_settles_the_flag_in_the_adaptive_graph_only(monkeypatch):
    from clinforma.agents import workflow

    assert workflow.SETTLE_STAY_END is False                       # r6: off by default
    monkeypatch.setattr(workflow, "SETTLE_STAY_END", True)
    c, seen = ctx([{"config_yaml": BLOCK, "notes": ""}])
    out = node_implement(c)
    assert "start_inclusive: False   # from the admission" in out
    assert [r["windows"] for r in c.trace.records if r["kind"] == "stay_end_settled"] == [["early_end"]]
    assert c.state.configs[-1].by == "code" and c.state.configs[-1].yaml == out
    for system, on in (("fixed", True), ("adaptive", False)):
        monkeypatch.setattr(workflow, "SETTLE_STAY_END", on)
        c, seen = ctx([{"config_yaml": BLOCK, "notes": ""}])
        c.state.system = system
        assert node_implement(c) == BLOCK
        assert not [r for r in c.trace.records if r["kind"] == "stay_end_settled"]


AFTER_DISCHARGE = """predicates:
  discharge: {code: {regex: "^HOSPITAL_DISCHARGE//"}}
  dead: {code: {regex: "^(MEDS_DEATH|HOSPITAL_DISCHARGE//DIED)$"}}
trigger: discharge
windows:
  target: {start: trigger, end: start + 30d, start_inclusive: False, end_inclusive: True, label: dead}
"""


def test_a_died_discharge_in_a_label_after_discharge_is_advice_unless_named():
    errs = team_checks.died_discharge_label(AFTER_DISCHARGE, ["Predict death within 30 days after discharge."])
    assert len(errs) == 1 and "`dead`" in errs[0] and "MEDS_DEATH" in errs[0]
    assert team_checks.died_discharge_label(AFTER_DISCHARGE, ["r", "count a discharge disposition of died"]) == []
    death_record = AFTER_DISCHARGE.replace('{regex: "^(MEDS_DEATH|HOSPITAL_DISCHARGE//DIED)$"}', "MEDS_DEATH")
    assert team_checks.died_discharge_label(death_record, ["r"]) == []
    # a combined outcome (readmission or death) is left alone
    combined = AFTER_DISCHARGE.replace('{regex: "^(MEDS_DEATH|HOSPITAL_DISCHARGE//DIED)$"}',
                                       '{regex: "^(MEDS_DEATH|HOSPITAL_DISCHARGE//DIED|HOSPITAL_ADMISSION//.*)$"}')
    assert team_checks.died_discharge_label(combined, ["r"]) == []
    # a death during the stay (prediction at admission, window up to the discharge) is not this convention's
    in_stay = windows(stay="{start: trigger, end: start -> discharge, start_inclusive: True, end_inclusive: True, "
                           "label: died}").replace(
        "  death: {code: MEDS_DEATH}\n", "  died: {code: {regex: '^(MEDS_DEATH|HOSPITAL_DISCHARGE//DIED)$'}}\n")
    assert team_checks.died_discharge_label(in_stay, ["r"]) == []
    # an outcome window that starts at a discharge step is after the stay
    stepped = windows(input="{start: trigger, end: start -> discharge, start_inclusive: True, end_inclusive: True}",
                      target="{start: input.end, end: start + 30d, start_inclusive: False, end_inclusive: True, "
                             "label: died}").replace(
        "  death: {code: MEDS_DEATH}\n", "  died: {code: {regex: '^(MEDS_DEATH|HOSPITAL_DISCHARGE//DIED)$'}}\n")
    assert len(team_checks.died_discharge_label(stepped, ["r"])) == 1


@pytest.mark.parametrize("text,named", [
    ("Predict death within 30 days after discharge.", False),
    ("death within 30 days of hospital discharge", False),
    ("count a discharge disposition of died", True),
    ("patients discharged dead are excluded", True),
    ("those who died at discharge", True),
    ("use the discharge status", True),
    # r3 review: a disposition named only to set it aside
    ("Go by the recorded time of death, not the discharge disposition", False),
    ("any death counts, regardless of discharge location", False),
    ("count the discharge disposition too, not only the death record", True),
])
def test_names_disposition(text, named):
    assert team_checks.names_disposition([text]) is named


def test_l3_is_off_once_the_user_answered_which_records_count():
    words = ["Predict death within 30 days after discharge."]
    assert len(team_checks.advice_problems(AFTER_DISCHARGE, words)) == 1
    assert team_checks.advice_problems(AFTER_DISCHARGE, words, outcome_answered=True) == []


def test_an_alive_at_the_trigger_constraint_is_no_history():
    # r3 review: md_pdmort_32d's reference with a target from the trigger's minute gives the reference's rows; L2's
    # advice (end the history before the trigger) moved the in-hospital deaths at the discharge minute into the label
    cfg = """predicates:
  hospital_discharge: {code: {regex: "^HOSPITAL_DISCHARGE//.*"}}
  death: {code: {regex: "MEDS_DEATH.*"}}
trigger: hospital_discharge
windows:
  input: {start: null, end: trigger, start_inclusive: True, end_inclusive: True, index_timestamp: end,
          has: {death: '(None, 0)'}}
  target: {start: trigger, end: start + 32d, start_inclusive: True, end_inclusive: True, label: death}
"""
    assert team_checks.history_at_trigger(cfg) == []
    # an earlier admission is still history
    admitted = cfg.replace("  death: {", "  admission: {code: {regex: \"^HOSPITAL_ADMISSION//\"}}\n  death: {").replace(
        "has: {death: '(None, 0)'}", "has: {death: '(None, 0)', admission: '(None, 0)'}")
    errs = team_checks.history_at_trigger(admitted)
    assert len(errs) == 1 and "`admission`" in errs[0] and "`death`" not in errs[0]


# --------------------------------------------------------------------------- the implementer's checks

HB = CONFIG.replace('glucose: {{code: {{regex: "{rx}"}}}}',
                    'glucose: {{code: "LAB//RESULT//51222//g/dL", value_min: 0, value_min_inclusive: true}}').format()
BE = CONFIG.replace('glucose: {{code: {{regex: "{rx}"}}}}',
                    'glucose: {{code: "LAB//RESULT//50802//mEq/L", value_min: -30}}').format()
TWO_FLAGS = """predicates:
  admission: {code: {regex: "^HOSPITAL_ADMISSION//.*"}}
  discharge: {code: {regex: "^HOSPITAL_DISCHARGE//.*"}}
  death: {code: MEDS_DEATH}
trigger: admission
windows:
  gap:
    start: trigger
    end: start + 24h
    start_inclusive: False
    end_inclusive: True
    has:
      death: (None, 0)
  early:
    start: trigger
    end: start + 24h
    start_inclusive: True
    end_inclusive: True
    has:
      discharge: (None, 0)
  target:
    start: gap.end
    end: start + 7d
    start_inclusive: False
    end_inclusive: True
    label: death
    index_timestamp: start
"""


def test_a_vacuous_bound_is_removed_by_code_without_a_call():
    c, seen = ctx([{"config_yaml": HB, "notes": ""}])
    out = node_implement(c)
    assert len(seen) == 1 and "value_min" not in out and "LAB//RESULT//51222//g/dL" in out
    assert [r["predicates"] for r in c.trace.records if r["kind"] == "bound_removed"] == [["glucose"]]
    assert c.state.configs[-1].by == "code" and c.state.configs[-1].yaml == out
    # the request asks for numeric results: the bound stays, and nothing is shown
    c, seen = ctx([{"config_yaml": HB, "notes": ""}])
    c.state.request = "Predict a numeric hemoglobin result below 7 g/dL."
    assert node_implement(c) == HB and len(seen) == 1


def test_a_negative_bound_on_a_quantity_that_can_be_negative_is_only_advice():
    assert codesets.strippable_bounds(BE) == [] and len(codesets.vacuous_bound_problems(BE)) == 1
    c, seen = ctx([{"config_yaml": BE, "notes": ""}])
    assert node_implement(c) == BE and len(seen) == 2 and "has value_min -30" in seen[1][1]


def test_a_strict_check_needs_words_of_the_request_to_be_kept():
    c, seen = ctx([{"config_yaml": TWO_FLAGS, "notes": ""}])
    assert node_implement(c) == TWO_FLAGS and len(seen) == 3          # shown, shown once more, then accepted
    assert STRICT_NOTE in seen[1][1] and RESHOW_NOTE in seen[2][1]
    assert [r["again"] for r in c.trace.records if r["kind"] == "lint"] == [[], [team_checks.strict_problems(TWO_FLAGS)[0]]]

    kept = [{"check": "gap", "quote": "excluding deaths after the first day"}]
    c, seen = ctx([{"config_yaml": TWO_FLAGS, "notes": "", "kept": kept}])
    c.state.request = "Predict death in the first week, excluding deaths after the first day of the stay."
    assert node_implement(c) == TWO_FLAGS and len(seen) == 1          # kept with the request's words: not shown

    unfounded = [{"check": "gap", "quote": "the user wants this"}]
    c, seen = ctx([{"config_yaml": TWO_FLAGS, "notes": "", "kept": unfounded}])
    assert node_implement(c) == TWO_FLAGS and len(seen) == 3          # words code does not find: shown again


def test_a_kept_entry_must_name_a_flagged_window():
    from clinforma.agents.schemas import KeptCheck
    from clinforma.agents.workflow import _justified
    problem = team_checks.strict_problems(TWO_FLAGS)[0]
    words = ["Predict death in the first week, excluding deaths after the first day of the stay."]
    quote = "excluding deaths after the first day"
    assert _justified(problem, [KeptCheck(check="gap", quote=quote)], words)
    # r3 review: the message's own word `kept` is not a window name
    assert not _justified(problem, [KeptCheck(check="kept as asked", quote=quote)], words)


@pytest.mark.parametrize("text,numeric", [
    ("Count only sodium results that have a value.", True),
    ("A result without a value does not count as measured.", True),
    ("Use numeric results only.", True),
    ("a sodium with a value below 135 mEq/L", False),
    ("a creatinine with a value of 2 or more", False),
    ("Predict a low sodium in the next 24 hours.", False),
])
def test_numeric_words(text, numeric):
    from clinforma.agents.workflow import _numeric
    assert _numeric([text]) is numeric


# --------------------------------------------------------------------------- the no-preference keep rule

def draft(key, question, alternatives, outcomes):
    d = copy.deepcopy(QUESTION)
    d.update(key=key, question=question, alternatives=list(alternatives), outcomes=list(outcomes))
    return QuestionDraft.model_validate(d)


MEASURED = draft("cohort.inclusion.sodium_measured", "Must a stay have a sodium result in the outcome window?",
                 ["leave out stays with no sodium result", "keep them, labelled negative"], ["excluded", "negative"])
IN_HOSPITAL = draft("cohort.exclusion.in_hospital_death", "Are stays that end in death in the hospital left out?",
                    ["leave them out", "keep them"], ["excluded", "negative"])


def test_no_preference_on_a_restriction_keeps_the_patient_in():
    assert kept_alternative(MEASURED) == 1
    assert kept_alternative(IN_HOSPITAL) is None                       # a usual exclusion: r2's rule
    assert kept_alternative(draft("codes.sodium", "Which sodium?", ["serum", "serum and blood gas"],
                                  ["excluded", "negative"])) is None   # never a code set
    assert kept_alternative(draft("cohort.exclusion.dialysis", "?", ["a", "b"], ["positive", "negative"])) is None

    c, _ = ctx([{}])
    c.desk = QuestionDesk(ScriptedUser({}), cap=4)
    c.state.spec.set(MEASURED.key, MEASURED.alternatives[0], status=FieldStatus.PROPOSED, source=FieldSource.DEFAULT,
                     decided_by="lab")
    apply_answer(c, MEASURED.key, MEASURED.question, NO_PREFERENCE, "lab", draft=MEASURED)
    f = c.state.spec.get(MEASURED.key)
    assert f.value == MEASURED.alternatives[1] and f.decided_by == "code" and f.source == FieldSource.DEFAULT
    assert [r["key"] for r in c.trace.records if r["kind"] == "no_preference_kept"] == [MEASURED.key]

    c.state.spec.set(IN_HOSPITAL.key, "leave them out", status=FieldStatus.PROPOSED, source=FieldSource.DEFAULT,
                     decided_by="planner")
    apply_answer(c, IN_HOSPITAL.key, IN_HOSPITAL.question, NO_PREFERENCE, "planner", draft=IN_HOSPITAL)
    assert c.state.spec.get(IN_HOSPITAL.key).value == "leave them out"


def test_the_keep_rule_is_a_whitelist():
    assert keep_rule_applies("cohort.inclusion.potassium_measured") and keep_rule_applies("cohort.exclusion.hospice")
    assert keep_rule_applies("cohort.exclusion.acute_hospital_transfer")
    assert keep_rule_applies("cohort.exclusion.against_advice") and keep_rule_applies("cohort.exclusion.ama")
    # a stay that ends before the prediction time, under a free key name: r2's rule (the proposer's value stands)
    assert not keep_rule_applies("cohort.exclusion.icu_end_before_prediction")
    assert not keep_rule_applies("cohort.exclusion.trauma") and not keep_rule_applies("cohort.inclusion.adults")
    assert not keep_rule_applies("codes.potassium") and not keep_rule_applies("timing.gap")
    hospice = draft("cohort.exclusion.hospice", "Are hospice discharges left out?", ["leave them out", "keep them"],
                    ["excluded", "positive"])
    assert kept_alternative(hospice) == 1


def test_the_keep_rule_never_overrides_the_request():
    # the request's words: a quote code accepted for the key's checklist item, or a key triage stated
    for decided_by, settled in (("lab", {MEASURED.key: "stays with no sodium measured are left out"}),
                                ("triage", {})):
        c, _ = ctx([{}])
        c.state.meta["catalogue_settled"] = settled
        c.state.spec.set(MEASURED.key, MEASURED.alternatives[0], status=FieldStatus.PROPOSED,
                         source=FieldSource.REQUEST, decided_by=decided_by)
        apply_answer(c, MEASURED.key, MEASURED.question, NO_PREFERENCE, "lab", draft=MEASURED)
        assert c.state.spec.get(MEASURED.key).value == MEASURED.alternatives[0]
        assert not [r for r in c.trace.records if r["kind"] == "no_preference_kept"]


def test_a_proposers_own_request_label_does_not_stop_the_keep_rule():
    # r3 review: a proposer's unverified "source: request" (r2's H09 failure was such a label) is not the request
    c, _ = ctx([{}])
    c.state.spec.set(MEASURED.key, MEASURED.alternatives[0], status=FieldStatus.PROPOSED, source=FieldSource.REQUEST,
                     decided_by="lab")
    apply_answer(c, MEASURED.key, MEASURED.question, NO_PREFERENCE, "lab", draft=MEASURED)
    assert c.state.spec.get(MEASURED.key).value == MEASURED.alternatives[1]


def test_a_later_proposal_does_not_overwrite_codes_keep_decision():
    from clinforma.agents.schemas import ProposalOut
    from clinforma.agents.workflow import apply_proposal
    c, _ = ctx([{}])
    c.desk = QuestionDesk(ScriptedUser({}), cap=4)
    c.state.spec.set(MEASURED.key, MEASURED.alternatives[0], status=FieldStatus.PROPOSED, source=FieldSource.DEFAULT,
                     decided_by="lab", owner="lab")
    apply_answer(c, MEASURED.key, MEASURED.question, NO_PREFERENCE, "lab", draft=MEASURED)
    again = ProposalOut.model_validate({"fields": [{"key": MEASURED.key, "value": MEASURED.alternatives[0],
                                                    "source": "default", "rationale": "repair round"}]})
    apply_proposal(c, again, "lab")
    f = c.state.spec.get(MEASURED.key)
    assert f.value == MEASURED.alternatives[1] and f.decided_by == "code"


@pytest.mark.parametrize("key", ["cohort.exclusion.transfers", "cohort.exclusion.transferred_out",
                                 "cohort.exclusion.against_medical_advice", "cohort.exclusion.self_discharge",
                                 "cohort.inclusion.sodium_measurement", "cohort.exclusion.hospice_discharges"])
def test_the_keep_rule_matches_word_stems(key):
    from clinforma.agents.workflow import question_tier
    assert keep_rule_applies(key)
    if key.startswith("cohort.exclusion"):
        assert question_tier(key) == 3


def test_a_real_answer_beats_the_keep_rule():
    c, _ = ctx([{}])
    c.state.spec.set(MEASURED.key, MEASURED.alternatives[1], status=FieldStatus.PROPOSED, source=FieldSource.DEFAULT,
                     decided_by="lab")
    apply_answer(c, MEASURED.key, MEASURED.question, "leave out stays with no sodium result", "lab", draft=MEASURED)
    f = c.state.spec.get(MEASURED.key)
    assert f.source == FieldSource.USER and "leave out" in f.value


def test_the_auditor_sees_a_kept_no_preference_answer():
    c, _ = ctx([{}])
    c.desk = QuestionDesk(ScriptedUser({MEASURED.key: NO_PREFERENCE, IN_HOSPITAL.key: NO_PREFERENCE}), cap=4)
    for d in (MEASURED, IN_HOSPITAL):
        ans, _ = c.desk.ask(d, "lab")
        apply_answer(c, d.key, d.question, ans, "lab", draft=d)
    text = answered_examples_text(c)
    assert "the patient stays in: keep them, labelled negative" in text and IN_HOSPITAL.key not in text


# --------------------------------------------------------------------------- twins and conventions

def test_a_same_description_twin_must_be_in_the_set_or_left_out():
    errs = codesets.twin_problems(["LAB//RESULT//50912//mg/dL"], [])
    assert len(errs) == 1 and "51081" in errs[0]
    assert codesets.twin_problems(["LAB//RESULT//50912//mg/dL"], ["LAB//RESULT//51081//mg/dL: urine"]) == []
    assert codesets.twin_problems(["LAB//RESULT//50931//mg/dL", "LAB//RESULT//50809//mg/dL"], []) == []


def test_team_conventions_reach_the_team_and_not_the_single_agent():
    conv = prompts.load("team_conventions")
    for role in ("planner", "implementer", "auditor"):
        assert conv in sys_prompt(role)
    assert conv not in prompts.system_prompt("single_agent")
    assert "team_conventions" not in prompts.NOTES_SOURCES


# --------------------------------------------------------------------------- grounding of kept checks

def test_a_quote_is_found_despite_case_punctuation_and_one_word_in_ten():
    from clinforma.agents.grounding import quote_found
    request = "Predict death in the first week, excluding deaths after the first day of the stay."
    assert quote_found("excluding deaths after the first day", [request])
    assert quote_found("Excluding deaths -- after the FIRST day!", [request])
    assert quote_found("death in the first week excluding deaths after a first day of the stay", [request])
    assert not quote_found("patients who die early are left out", [request])          # a paraphrase
    assert not quote_found("first month", [request]) and quote_found("first week", [request])   # short: exact
    assert not quote_found("", [request]) and quote_found("the answer's words", ["r", "The answer's words."])
