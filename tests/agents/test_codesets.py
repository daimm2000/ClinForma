"""Code sets checked by code: resolved answers, the conformance lint and the value-bound lints (r2; review fixes)."""
import pytest

from clinforma.agents.codesets import (
    conformance_problems,
    entry_problems,
    expand,
    group_matches,
    kind,
    left_out_codes,
    lint,
    never_matches_problems,
    predicate_matches,
    vacuous_bound_problems,
)

pytestmark = pytest.mark.demo_data

GLUCOSE = ["LAB//RESULT//50931//mg/dL", "LAB//RESULT//50809//mg/dL", "ICU_CHART//225664//UNK"]


def cfg(code_yaml: str, extra: str = "") -> str:
    return f"predicates:\n  glucose:\n    code: {code_yaml}\n{extra}trigger: admission\n"


def preds(**named: str) -> str:
    """A config whose predicates are given as YAML flow mappings."""
    return "predicates:\n" + "".join(f"  {n}: {v}\n" for n, v in named.items()) + "trigger: x\n"


def test_entries_must_name_demo_codes():
    assert entry_problems(GLUCOSE + ["^LAB//RESULT//(50931|50809)//"]) == []
    errs = entry_problems(["LAB//RESULT//99999//mg/dL", "finger-stick glucose", "^NOPE//"])
    assert len(errs) == 1 and "'LAB//RESULT//99999//mg/dL'" in errs[0] and "'finger-stick glucose'" in errs[0]
    assert expand(["^LAB//RESULT//(50931|50809)//mg/dL$"]) == set(GLUCOSE[:2])


def test_icd_sets_must_be_prefix_regexes():
    # a list of the demo's codes misses the category's other codes on the full data
    errs = entry_problems(["DIAGNOSIS//ICD//10CM//I5023"])
    assert len(errs) == 1 and "prefix regexes" in errs[0]
    assert entry_problems(["^DIAGNOSIS//ICD//(9CM//428|10CM//I50)"]) == []


def test_predicate_matches_follow_aces_code_forms():
    text = ("predicates:\n  a: {code: LAB//RESULT//50931//mg/dL}\n"
            "  b: {code: {any: [ICU_CHART//225664//UNK, NOT//A//CODE]}}\n"
            "  c: {code: {regex: 'RESULT//50809//'}}\n  d: {expr: 'or(a, b)'}\ntrigger: a\n")
    pm = predicate_matches(text)
    assert pm == {"a": {GLUCOSE[0]}, "b": {GLUCOSE[2]}, "c": {GLUCOSE[1]}}
    assert predicate_matches("not: [valid") == {}


def test_or_predicates_match_the_union_of_their_inputs():
    text = preds(a="{code: LAB//RESULT//50931//mg/dL}", b="{code: LAB//RESULT//50809//mg/dL}",
                 c="{code: ICU_CHART//225664//UNK}", ab="{expr: 'or(a, b)'}", abc="{expr: 'or(ab, c)'}",
                 both="{expr: 'and(a, c)'}", mixed="{expr: 'or(a, both)'}", loop="{expr: 'or(a, loop)'}")
    gm = group_matches(text)
    assert gm["ab"] == set(GLUCOSE[:2]) and gm["abc"] == set(GLUCOSE)
    assert "both" not in gm and "mixed" not in gm and "loop" not in gm   # and() is not a code set


def test_kinds_keep_start_and_end_apart():
    assert kind("LAB//RESULT//50931//mg/dL") == "LAB" and kind("ICU_CHART//225664//UNK") == "ICU_CHART"
    assert kind("PROCEDURE//START//225792") == "PROCEDURE//START" and kind("MEDS_DEATH") == "MEDS_DEATH"


def test_conformance_flags_a_lost_answer():
    # held-out r1 H08 (adaptive): the answer counted a chart glucose item; the config used two other chart items
    wrong = cfg('{regex: "^(LAB//RESULT//(50931|50809)//mg/dL|ICU_CHART//(220621|226537)//mg/dL)$"}')
    errs = conformance_problems(wrong, {"codes.glucose": GLUCOSE})
    assert len(errs) == 1 and "the answer's ICU_CHART codes" in errs[0]
    assert "leaves out ICU_CHART//225664//UNK" in errs[0]
    assert "also matches ICU_CHART//220621//mg/dL, ICU_CHART//226537//mg/dL" in errs[0]
    right = cfg('{regex: "^(LAB//RESULT//(50931|50809)//mg/dL|ICU_CHART//225664//UNK)$"}')
    assert conformance_problems(right, {"codes.glucose": GLUCOSE}) == []
    none = cfg("LAB//RESULT//51222//g/dL")
    assert "no predicate matches any of them" in conformance_problems(none, {"codes.glucose": GLUCOSE})[0]


def test_conformance_flags_a_source_the_config_never_uses():
    lab_only = cfg('{regex: "^LAB//RESULT//(50931|50809)//mg/dL$"}')
    errs = conformance_problems(lab_only, {"codes.glucose": GLUCOSE})
    assert errs == ["codes.glucose: the user's answer counts ICU_CHART//225664//UNK, and no predicate matches any "
                    "of them"]


def test_conformance_ignores_codes_of_other_families():
    both = cfg('{regex: "^(LAB//RESULT//(50931|50809)//mg/dL|ICU_CHART//225664//UNK|MEDS_DEATH)$"}')
    assert conformance_problems(both, {"codes.glucose": GLUCOSE}) == []
    assert conformance_problems(both, {}) == []


def test_a_set_split_into_predicates_joined_by_or_conforms():
    # the MEDS-DEV pattern: one predicate per source, joined by or()
    split = preds(glucose_serum="{code: LAB//RESULT//50931//mg/dL}", glucose_wb="{code: LAB//RESULT//50809//mg/dL}",
                  glucose_lab="{expr: 'or(glucose_serum, glucose_wb)'}", glucose_poc="{code: ICU_CHART//225664//UNK}",
                  glucose="{expr: 'or(glucose_lab, glucose_poc)'}")
    assert conformance_problems(split, {"codes.glucose": GLUCOSE}) == []
    unjoined = preds(glucose_serum="{code: LAB//RESULT//50931//mg/dL}",
                     glucose_wb="{code: LAB//RESULT//50809//mg/dL}", glucose_poc="{code: ICU_CHART//225664//UNK}")
    errs = conformance_problems(unjoined, {"codes.glucose": GLUCOSE})
    assert len(errs) == 1 and "the answer's LAB codes" in errs[0]


def test_two_ends_of_an_event_may_be_used_apart():
    icu = {"codes.icu": ["^ICU_ADMISSION//", "^ICU_DISCHARGE//"]}
    stay = preds(icu_admission="{code: {regex: '^ICU_ADMISSION//'}}", icu_discharge="{code: {regex: '^ICU_DISCHARGE//'}}")
    assert conformance_problems(stay, icu) == []
    assert conformance_problems(preds(icu_admission="{code: {regex: '^ICU_ADMISSION//'}}"), icu) == []
    vent = {"codes.ventilation": ["PROCEDURE//START//225792", "PROCEDURE//END//225792"]}
    assert conformance_problems(preds(vent_start="{code: PROCEDURE//START//225792}"), vent) == []


def test_a_broader_predicate_for_another_field_is_not_flagged():
    # the trigger uses the answered admission types; the outcome counts any admission
    emergency = {"codes.emergency_admission": ["^HOSPITAL_ADMISSION//(EW EMER\\.|DIRECT EMER\\.|URGENT)//"]}
    both = preds(emergency_admission="{code: {regex: '^HOSPITAL_ADMISSION//(EW EMER\\.|DIRECT EMER\\.|URGENT)//'}}",
                 admission="{code: {regex: '^HOSPITAL_ADMISSION//'}}")
    assert conformance_problems(both, emergency) == []
    # a stay end over every discharge does not stand for a death set that includes a discharge code
    death = {"codes.in_hospital_death": ["MEDS_DEATH", "HOSPITAL_DISCHARGE//DIED"]}
    right = preds(death="{code: {regex: '^(MEDS_DEATH|HOSPITAL_DISCHARGE//DIED)$'}}",
                  discharge="{code: {regex: '^HOSPITAL_DISCHARGE//'}}")
    assert conformance_problems(right, death) == []
    # but a config that only has the broader predicate ignores the answer
    only_broad = preds(admission="{code: {regex: '^HOSPITAL_ADMISSION//'}}")
    errs = conformance_problems(only_broad, emergency)
    assert len(errs) == 1 and "`admission` also matches HOSPITAL_ADMISSION//AMBULATORY OBSERVATION//PACU" in errs[0]


def test_left_out_codes_are_read_from_the_owners_notes():
    notes = ["ICU_CHART//225664//UNK: bedside values are not lab results",
             "HOSPITAL_DISCHARGE//HOME HEALTH CARE (not home)", "^LAB//RESULT//50809//: whole blood"]
    assert left_out_codes(notes) == ["HOSPITAL_DISCHARGE//HOME HEALTH CARE", "ICU_CHART//225664//UNK",
                                     "LAB//RESULT//50809//mg/dL"]
    assert left_out_codes(["no code here"]) == []


def test_a_code_the_answer_leaves_out_is_flagged_on_the_exact_match():
    # the mirror of H08: the answer counts lab results only, and the config adds the chart item
    lab = {"codes.glucose": ["LAB//RESULT//50931//mg/dL"]}
    dropped = {"codes.glucose": ["ICU_CHART//225664//UNK"]}
    mixed = cfg('{regex: "^(LAB//RESULT//50931//mg/dL|ICU_CHART//225664//UNK)$"}')
    errs = conformance_problems(mixed, lab, dropped)
    assert errs == ["codes.glucose: predicate `glucose` matches exactly the answer's LAB codes but also matches "
                    "ICU_CHART//225664//UNK, which the answer leaves out"]
    assert conformance_problems(mixed, lab) == []                           # without the owner's notes: silent
    clean = preds(glucose="{code: LAB//RESULT//50931//mg/dL}",
                  any_glucose="{code: {regex: '^(LAB//RESULT//50931//mg/dL|ICU_CHART//225664//UNK)$'}}")
    assert conformance_problems(clean, lab, dropped) == []                  # one clean exact match is enough


def test_vacuous_lower_bound_is_flagged():
    # held-out r1 H09 (adaptive): "at least one hemoglobin measured" written with value_min 0
    numeric_only = cfg("LAB//RESULT//51222//g/dL", "    value_min: 0\n    value_min_inclusive: True\n")
    errs = vacuous_bound_problems(numeric_only)
    assert len(errs) == 1 and "`glucose` has value_min 0" in errs[0]
    assert vacuous_bound_problems(cfg("LAB//RESULT//51222//g/dL", "    value_min: 7\n")) == []
    assert vacuous_bound_problems(cfg("LAB//RESULT//51222//g/dL", "    value_min: 0\n    value_max: 7\n")) == []
    assert vacuous_bound_problems(cfg("LAB//RESULT//51222//g/dL")) == []
    assert lint(numeric_only) == errs


def test_an_omitted_inclusive_flag_is_strict_as_in_aces():
    # ICU_CHART//220045//bpm has demo values down to 0: "value_min: 0" without the flag drops the zeros
    strict = cfg("ICU_CHART//220045//bpm", "    value_min: 0\n")
    assert vacuous_bound_problems(strict, aces_flag_default=True) == []
    assert len(vacuous_bound_problems(cfg("ICU_CHART//220045//bpm", "    value_min: 0\n    value_min_inclusive: true\n"),
                                      aces_flag_default=True)) == 1
    assert len(vacuous_bound_problems(cfg("ICU_CHART//220045//bpm", "    value_min: -1\n"), aces_flag_default=True)) == 1
    # the single agent's finish check keeps r2's reading (an omitted flag is inclusive): its code path is r2's
    assert len(vacuous_bound_problems(strict)) == 1


def test_a_value_bound_on_codes_without_values_never_matches():
    dx = cfg("DIAGNOSIS//ICD//10CM//I5023", "    value_min: 1\n")
    errs = never_matches_problems(dx)
    assert len(errs) == 1 and "never matches" in errs[0]
    assert never_matches_problems(cfg("LAB//RESULT//51222//g/dL", "    value_max: 7\n")) == []
    assert never_matches_problems(cfg("DIAGNOSIS//ICD//10CM//I5023")) == []
    assert errs[0] in lint(dx)
