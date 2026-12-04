from clinforma.eval import adaptivity as ad
from clinforma.eval.check_task import load_task
from clinforma.paths import REPO_ROOT

DEV = REPO_ROOT / "eval" / "tasks" / "dev"


# ---------------------------------------------------------------------------
# Which specialists a task needs (the rule of section a)
# ---------------------------------------------------------------------------

def test_a_code_family_names_the_specialist_whose_profile_covers_it():
    assert ad.code_profiles("^ICU_ADMISSION//.*") == {"critical_care"}
    assert ad.code_profiles("ICU_DISCHARGE//Medical Intensive Care Unit (MICU)") == {"critical_care"}
    assert ad.code_profiles("PROCEDURE//START//225792") == {"critical_care"}
    assert ad.code_profiles("^INFUSION//START//221906//.*") == {"critical_care"}
    assert ad.code_profiles("LAB//RESULT//50983//mEq/L") == {"lab"}
    assert ad.code_profiles("ICU_CHART//220645//mEq/L") == {"lab"}
    assert ad.code_profiles(r"^Weight \(Lbs\)") == {"lab"}                       # a vital sign
    assert ad.code_profiles("LAB//RESULT//50912//mg/dL") == {"lab", "nephrology"}  # serum creatinine
    assert ad.code_profiles("^LAB//RESULT//(50912|52546)//.*") == {"lab", "nephrology"}
    assert ad.code_profiles("^MEDICATION//START//Furosemide.*") == {"pharmacy"}


def test_admission_discharge_death_and_demographic_codes_are_the_planner_s():
    for code in ("^HOSPITAL_ADMISSION//.*", "HOSPITAL_DISCHARGE//DIED", "MEDS_DEATH", "MEDS_BIRTH.*", "GENDER//F",
                 "^TRANSFER_TO//.*"):
        assert ad.code_profiles(code) == set(), code


def test_a_diagnosis_maps_by_its_icd_codes_and_both_versions_count():
    assert ad.code_profiles("^DIAGNOSIS//ICD//(9CM//428|10CM//I50)") == {"cardiology"}
    assert ad.code_profiles("DIAGNOSIS//ICD//10CM//I5023") == {"cardiology"}
    assert ad.code_profiles("^DIAGNOSIS//ICD//10CM//(I110|I13[02])") == {"cardiology"}
    assert ad.code_profiles("^DIAGNOSIS//ICD//9CM//4273") == {"cardiology"}        # 427.3x, atrial fibrillation
    assert ad.code_profiles("^DIAGNOSIS//ICD//10CM//(N17|N18[0-9])") == {"nephrology"}
    assert ad.code_profiles("^DIAGNOSIS//ICD//9CM//(584|585)") == {"nephrology"}
    assert ad.code_profiles("DIAGNOSIS//ICD//10CM//Z992") == {"nephrology"}        # dialysis status
    assert ad.code_profiles("^DIAGNOSIS//ICD//10CM//(A41|R652)") == {"critical_care"}   # sepsis
    assert ad.code_profiles("^DIAGNOSIS//ICD//9CM//99592") == {"critical_care"}
    assert ad.code_profiles("^DIAGNOSIS//ICD//10CM//I50.*|^DIAGNOSIS//ICD//9CM//584") == {"cardiology", "nephrology"}
    assert ad.code_profiles("PROCEDURE//ICD//9CM//3995") == {"nephrology"}          # hemodialysis
    assert ad.code_profiles("^PROCEDURE//ICD//10PCS//5A19.*") == {"critical_care"}  # ventilation
    assert ad.code_profiles("^PROCEDURE//ICD//10PCS//02.*") == {"cardiology"}       # heart and great vessels


def test_a_code_no_rule_covers_is_unmapped():
    assert ad.code_profiles("^DIAGNOSIS//ICD//10CM//I63") is None      # stroke: not a disease of the heart
    assert ad.code_profiles("^DIAGNOSIS//ICD//10CM//E11") is None      # diabetes: no profile
    assert ad.code_profiles("^DIAGNOSIS//ICD//9CM//250") is None
    assert ad.code_profiles("DRG//APR//720") is None
    assert ad.code_profiles("SUBJECT_FLUID_OUTPUT//226559//ml") is None
    # one mapped code is enough for the pattern
    assert ad.code_profiles("^DIAGNOSIS//ICD//10CM//(I50|E11)") == {"cardiology"}


REFERENCE = """
predicates:
  admission: {code: {regex: "^HOSPITAL_ADMISSION//.*"}}
  hf: {code: {regex: "^DIAGNOSIS//ICD//(9CM//428|10CM//I50)"}}
  output_low: {code: "SUBJECT_FLUID_OUTPUT//226559//ml", value_max: 100}
  drugs: {code: {any: ["MEDICATION//START//Furosemide//UNK", "MEDICATION//START//Bumetanide//UNK"]}}
  either: {expr: "or(hf, drugs)"}
patient_demographics:
  male: {code: GENDER//M}
trigger: admission
"""


def test_the_relevant_specialists_come_from_the_reference_s_codes_and_the_threshold_keys():
    rel = ad.relevance(REFERENCE, ["cohort.trigger", "codes.output.threshold"])
    assert rel["relevant"] == ["cardiology", "lab", "pharmacy"]
    assert rel["because"]["cardiology"] == ["^DIAGNOSIS//ICD//(9CM//428|10CM//I50)"]
    assert rel["because"]["pharmacy"] == ["MEDICATION//START//Bumetanide//UNK", "MEDICATION//START//Furosemide//UNK"]
    # a value bound is a threshold, and the frozen key list gives thresholds to the lab specialist
    assert rel["because"]["lab"] == ["a value bound (predicate output_low)", "codes.output.threshold"]
    assert rel["unmapped"] == ["SUBJECT_FLUID_OUTPUT//226559//ml"]
    assert ad.relevance("predicates:\n  a: {code: MEDS_DEATH}\n", ["cohort.trigger"]) == {
        "relevant": [], "because": {}, "unmapped": []}


def test_a_reference_that_cannot_be_read_gives_no_relevant_set():
    rel = ad.relevance("predicates: [", [])
    assert rel["relevant"] is None and "reference.yaml" in rel["error"]


def test_the_development_tasks_need_the_specialist_of_their_domain():
    got = {t: ad.task_relevance(load_task(DEV / t))["relevant"] for t in
           ("hf_readmission_30d", "meds_dev_hyponatremia", "meds_dev_mortality_in_icu", "readmission_30d_plain")}
    assert got == {"hf_readmission_30d": ["cardiology"], "meds_dev_hyponatremia": ["lab"],
                   "meds_dev_mortality_in_icu": ["critical_care"], "readmission_30d_plain": []}
