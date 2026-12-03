import pytest

from clinforma.tools.lookup_codes import known_codes, lookup_codes

pytestmark = pytest.mark.demo_data


def test_creatinine_serum_result_in_top5():
    res = lookup_codes("creatinine")
    codes = [m["code"] for m in res["matches"][:5]]
    assert "LAB//RESULT//50912//mg/dL" in codes
    top = next(m for m in res["matches"] if m["code"] == "LAB//RESULT//50912//mg/dL")
    assert top["unit"] == "mg/dL" and top["count"] > 0 and top["value_p50"] is not None


def test_icd_fragment_matches_code_text_case_insensitively():
    res = lookup_codes("i50", limit=50)
    assert res["matches"], "expected heart-failure ICD-10 codes"
    assert all("I50" in m["code"] for m in res["matches"])


def test_limit_and_total_matches():
    res = lookup_codes("heart", limit=3)
    assert len(res["matches"]) == 3
    assert res["total_matches"] >= 3


def test_unknown_query_returns_no_matches():
    assert lookup_codes("zzqqxx-not-a-code")["matches"] == []


def test_regex_mode_and_prefix_filter():
    res = lookup_codes("^DIAGNOSIS//ICD//(9CM//428|10CM//I50)", limit=100)
    assert res["total_matches"] == len(res["matches"]) > 5
    assert all(m["code"].startswith("DIAGNOSIS//ICD//") for m in res["matches"])
    res2 = lookup_codes("heart failure", prefix="DIAGNOSIS", limit=100)
    assert res2["matches"] and all(m["code"].startswith("DIAGNOSIS//") for m in res2["matches"])


def test_bad_regex_reports_error_instead_of_raising():
    res = lookup_codes("^DIAGNOSIS//(", limit=5)
    assert res["matches"] == [] and res["error"]


def test_known_codes_contains_birth_and_death():
    assert {"MEDS_BIRTH", "MEDS_DEATH", "GENDER//F"} <= known_codes()
