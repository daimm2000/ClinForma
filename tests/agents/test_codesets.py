"""Code sets checked by code: resolved answers, the conformance lint and the vacuous-bound lint (r2)."""
import pytest

from clinforma.agents.codesets import (
    conformance_problems,
    entry_problems,
    expand,
    lint,
    predicate_matches,
    vacuous_bound_problems,
)

pytestmark = pytest.mark.demo_data

GLUCOSE = ["LAB//RESULT//50931//mg/dL", "LAB//RESULT//50809//mg/dL", "ICU_CHART//225664//UNK"]


def cfg(code_yaml: str, extra: str = "") -> str:
    return f"predicates:\n  glucose:\n    code: {code_yaml}\n{extra}trigger: admission\n"


def test_entries_must_name_demo_codes():
    assert entry_problems(GLUCOSE + ["^LAB//RESULT//(50931|50809)//"]) == []
    errs = entry_problems(["LAB//RESULT//99999//mg/dL", "finger-stick glucose", "^NOPE//"])
    assert len(errs) == 1 and "'LAB//RESULT//99999//mg/dL'" in errs[0] and "'finger-stick glucose'" in errs[0]
    assert expand(["^LAB//RESULT//(50931|50809)//mg/dL$"]) == set(GLUCOSE[:2])


def test_predicate_matches_follow_aces_code_forms():
    text = ("predicates:\n  a: {code: LAB//RESULT//50931//mg/dL}\n"
            "  b: {code: {any: [ICU_CHART//225664//UNK, NOT//A//CODE]}}\n"
            "  c: {code: {regex: 'RESULT//50809//'}}\n  d: {expr: 'or(a, b)'}\ntrigger: a\n")
    pm = predicate_matches(text)
    assert pm == {"a": {GLUCOSE[0]}, "b": {GLUCOSE[2]}, "c": {GLUCOSE[1]}}
    assert predicate_matches("not: [valid") == {}


def test_conformance_flags_a_lost_answer():
    # held-out r1 H08 (adaptive): the answer counted the finger-stick chart glucose; the config used the serum
    # and whole-blood chart items instead
    wrong = cfg('{regex: "^(LAB//RESULT//(50931|50809)//mg/dL|ICU_CHART//(220621|226537)//mg/dL)$"}')
    errs = conformance_problems(wrong, {"codes.glucose": GLUCOSE})
    assert len(errs) == 1
    assert "leaves out ICU_CHART//225664//UNK" in errs[0]
    assert "also matches ICU_CHART//220621//mg/dL, ICU_CHART//226537//mg/dL" in errs[0]
    right = cfg('{regex: "^(LAB//RESULT//(50931|50809)//mg/dL|ICU_CHART//225664//UNK)$"}')
    assert conformance_problems(right, {"codes.glucose": GLUCOSE}) == []
    none = cfg("LAB//RESULT//51222//g/dL")
    assert "no predicate matches any of them" in conformance_problems(none, {"codes.glucose": GLUCOSE})[0]


def test_conformance_ignores_codes_of_other_families():
    both = cfg('{regex: "^(LAB//RESULT//(50931|50809)//mg/dL|ICU_CHART//225664//UNK|MEDS_DEATH)$"}')
    assert conformance_problems(both, {"codes.glucose": GLUCOSE}) == []
    assert conformance_problems(both, {}) == []


def test_vacuous_lower_bound_is_flagged():
    # held-out r1 H09 (adaptive): "at least one hemoglobin measured" written with value_min 0
    numeric_only = cfg("LAB//RESULT//51222//g/dL", "    value_min: 0\n    value_min_inclusive: True\n")
    errs = vacuous_bound_problems(numeric_only)
    assert len(errs) == 1 and "`glucose` has value_min 0" in errs[0]
    assert vacuous_bound_problems(cfg("LAB//RESULT//51222//g/dL", "    value_min: 7\n")) == []
    assert vacuous_bound_problems(cfg("LAB//RESULT//51222//g/dL", "    value_min: 0\n    value_max: 7\n")) == []
    assert vacuous_bound_problems(cfg("LAB//RESULT//51222//g/dL")) == []
    assert lint(numeric_only) == errs
