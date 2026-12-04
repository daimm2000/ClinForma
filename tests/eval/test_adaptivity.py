from clinforma.agents.questions import NO_PREFERENCE, AskedQuestion
from clinforma.agents.schemas import QuestionDraft
from clinforma.audit import AuditReport
from clinforma.eval import adaptivity as ad
from clinforma.eval.check_task import load_task
from clinforma.paths import REPO_ROOT
from clinforma.spec import FieldSource, FieldStatus, TaskSpec
from clinforma.state import RunState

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


# ---------------------------------------------------------------------------
# What one run did (from its score row, saved state and trace)
# ---------------------------------------------------------------------------

HF = load_task(DEV / "hf_readmission_30d")
NOTES = {k: f.note for k, f in HF.hidden_spec.fields.items()}


def asked(key, by, answer=None):
    draft = QuestionDraft(key=key, question=f"About {key}?", alternatives=["yes", "no"],
                          patient={"note": "p", "events": [{"time": "2150-01-01 00:00", "code": "MEDS_BIRTH"}]},
                          outcomes=["positive", "negative"])
    return AskedQuestion(draft=draft, asked_by=by, answer=NOTES.get(key, NO_PREFERENCE) if answer is None else answer)


def mk_state(system, *, fields=(), questions=(), called=None, reports=(), repair_rounds=0, usage=None, run_id="r"):
    spec = TaskSpec(request="q")
    for key, by in fields:
        spec.set(key, "v", status=FieldStatus.CONFIRMED, decided_by=by,
                 source=FieldSource.USER if by == "user" else FieldSource.AGENT)
    triage = None if called is None else {"selected": [{"specialist": c, "reason": "-"} for c in called],
                                          "skipped": [], "concepts": [], "keys": [], "called": list(called),
                                          "policy": system}
    return RunState(run_id=run_id, system=system, request="q", spec=spec, questions=list(questions), triage=triage,
                    audit_reports=list(reports), repair_rounds=repair_rounds, usage=usage or {})


def answer(by, key, text="..."):
    return {"kind": "answer", "asked_by": by, "key": key, "answer": text}


def test_a_field_counts_for_the_agent_whose_value_stands_in_the_final_spec():
    st = mk_state("adaptive", fields=[("cohort.trigger", "planner"), ("outcome.boundary", "user"),
                                      ("codes.heart_failure", "cardiology"), ("cohort.inclusion.heart_failure", "cardiology"),
                                      ("timing.gap", "triage"), ("cohort.sampling", "single")])
    assert ad.final_fields(st) == {"planner": 1, "user": 1, "specialist:cardiology": 2, "triage": 1, "single": 1}
    assert ad.final_fields(None) is None


def test_the_specialists_a_run_called_are_triage_s_record():
    assert ad.called_specialists(mk_state("adaptive", called=["lab"])) == ["lab"]
    assert ad.called_specialists(mk_state("adaptive", called=[])) == []
    assert ad.called_specialists(mk_state("single")) is None and ad.called_specialists(None) is None


def test_each_question_is_credited_to_its_asker_with_the_must_ask_decision_its_answer_carries():
    qs = [asked("outcome.boundary", "planner"), asked("codes.hf", "cardiology", NOTES["codes.heart_failure"]),
          asked("timing.gap", "planner"), asked("cohort.sampling", "planner", NO_PREFERENCE)]
    out = ad.run_questions(mk_state("adaptive", questions=qs), HF, None)
    assert [(q["role"], q["key"], q["matched"], q["received"], q["round"]) for q in out] == [
        ("planner", "outcome.boundary", "outcome.boundary", ["outcome.boundary"], 0),
        ("specialist:cardiology", "codes.hf", "codes.heart_failure", ["codes.heart_failure"], 0),
        ("planner", "timing.gap", "timing.gap", [], 0),                     # not a must-ask decision
        ("planner", "cohort.sampling", "cohort.sampling", [], 0)]           # "No preference" carries nothing
    # without the task folder nothing is matched or received
    assert [(q["matched"], q["received"]) for q in ad.run_questions(mk_state("adaptive", questions=qs[:1]), None, None)
            ] == [(None, None)]


def audit(rnd):
    return {"kind": "audit", "by": "auditor", "round": rnd}


def test_a_question_asked_after_an_audit_round_belongs_to_the_repair_round_that_follows_it():
    qs = [asked("outcome.boundary", "planner"), asked("codes.heart_failure", "cardiology")]
    trace = [answer("planner", "outcome.boundary"), audit(1),
             {"kind": "review", "by": "auditor", "round": 1, "verdicts": []},
             answer("cardiology", "codes.heart_failure"), audit(2)]
    st = mk_state("adaptive", questions=qs, repair_rounds=1)
    assert [q["round"] for q in ad.run_questions(st, HF, trace)] == [0, 1]
    # a trace written before the review was recorded still has its audit rounds
    old = [e for e in trace if e["kind"] != "review"]
    assert [q["round"] for q in ad.run_questions(st, HF, old)] == [0, 1]
    # without its trace an adaptive run with a repair round cannot say when it asked
    assert [q["round"] for q in ad.run_questions(st, HF, None)] == [None, None]
    # nor when the trace does not hold every answer
    assert [q["round"] for q in ad.run_questions(st, HF, trace[1:])] == [None, None]
    # the fixed workflow asks nothing in its repair rounds
    assert [q["round"] for q in ad.run_questions(mk_state("fixed", questions=qs, repair_rounds=2), HF, None)] == [0, 0]


def test_tokens_per_role_take_the_plan_s_measure_when_every_row_holds_it():
    row = {"tokens": 120, "tokens_spent": 100, "calls": 3, "tokens_by_role": {"planner": 70, "specialist:lab": 50},
           "tokens_spent_by_role": {"planner": 50, "specialist:lab": 50}}
    assert ad.token_measure([row]) == "spent"
    assert ad.token_measure([row, {"tokens": 5, "tokens_by_role": {"planner": 5}}]) == "metered"
    assert ad.run_tokens(row, None, "spent") == (100, {"planner": 50, "specialist:lab": 50})
    assert ad.run_tokens(row, None, "metered") == (120, {"planner": 70, "specialist:lab": 50})
    st = mk_state("fixed", usage={"total": {"tokens": 9}, "by_role": {"planner": {"tokens": 9, "calls": 1}}})
    assert ad.run_tokens({"tokens": 9}, st, "metered") == (9, {"planner": 9})      # a row without the split
    assert ad.run_tokens({"tokens": 9}, None, "metered") == (9, None)


def test_the_audit_record_of_an_adaptive_run():
    reports = [AuditReport(ok=True, n_patients=6, n_passed=2), AuditReport(ok=False, error="broke", n_patients=6),
               AuditReport(ok=True, n_patients=6, n_passed=6)]
    qs = [asked("outcome.boundary", "planner"), asked("codes.heart_failure", "cardiology")]
    trace = [answer("planner", "outcome.boundary"), audit(1),
             {"kind": "review", "by": "auditor", "round": 1, "verdicts": [
                 {"patient": 0, "category": "config_bug", "key": "outcome.window", "sent_to": "implementer"},
                 {"patient": 2, "category": "spec_ambiguity", "key": "codes.heart_failure",
                  "sent_to": "cardiology (owner of the field)"},
                 {"patient": 3, "category": "spec_ambiguity", "key": "outcome.boundary",
                  "sent_to": "planner (owner of the field)"},
                 {"patient": 4, "category": "expectation_error", "key": "outcome.censoring",
                  "sent_to": "auditor (expectation corrected)"}]},
             answer("cardiology", "codes.heart_failure"), audit(2), audit(3)]
    st = mk_state("adaptive", questions=qs, reports=reports, repair_rounds=2)
    a = ad.audit_facts(st, trace, ad.run_questions(st, HF, trace))
    assert (a["rounds"], a["rounds_not_run"], a["failing"], a["recorded"]) == (3, 1, 4, True)
    assert [(v["round"], v["category"], v["route"], v["owner"]) for v in a["verdicts"]] == [
        (1, "config_bug", "implementer", None), (1, "spec_ambiguity", "specialist", "cardiology"),
        (1, "spec_ambiguity", "planner", "planner"), (1, "expectation_error", "auditor", None)]
    assert a["consultations"] == [{"round": 1, "owner": "cardiology", "asked": True},
                                  {"round": 1, "owner": "planner", "asked": False}]
    assert [(q["key"], q["received"]) for q in a["repair_questions"]] == [("codes.heart_failure", ["codes.heart_failure"])]
    assert a["issues"] == []


def test_the_audit_record_of_a_fixed_run_holds_the_specialists_reviews():
    st = mk_state("fixed", reports=[AuditReport(ok=True, n_patients=5, n_passed=4)] * 2, repair_rounds=1)
    trace = [audit(1), {"kind": "review", "by": "specialists", "round": 1,
              "issues": [{"by": "lab", "key": "codes.sodium", "problem": "x"}, {"by": "nephrology", "key": None,
                                                                              "problem": "y"}]}]
    a = ad.audit_facts(st, trace, [])
    assert a["verdicts"] == [] and [(i["round"], i["role"]) for i in a["issues"]] == [
        (1, "specialist:lab"), (1, "specialist:nephrology")]
    assert a["review_rounds"] == 1


def test_without_a_trace_the_reviews_of_a_repaired_run_are_not_recorded():
    st = mk_state("adaptive", reports=[AuditReport(ok=True, n_patients=5, n_passed=4)] * 2, repair_rounds=1)
    a = ad.audit_facts(st, None, [])
    assert a["recorded"] is False and a["verdicts"] is None and a["consultations"] is None
    # nor with a trace written before the reviews were recorded (December 3, before 13:21)
    qs = [asked("outcome.boundary", "planner")]
    st.questions = qs
    trace = [audit(1), answer("planner", "outcome.boundary"), audit(2)]
    c = ad.audit_facts(st, trace, ad.run_questions(st, HF, trace))
    assert c["recorded"] is False and c["verdicts"] is None and c["review_rounds"] is None
    assert [q["key"] for q in c["repair_questions"]] == ["outcome.boundary"]       # the audit rounds still say when
    # a round whose config failed on the patients has no review to record
    broke = mk_state("adaptive", reports=[AuditReport(ok=False, error="x", n_patients=5),
                                          AuditReport(ok=True, n_patients=5, n_passed=5)], repair_rounds=1)
    assert ad.audit_facts(broke, [audit(1), audit(2)], [])["recorded"] is True
    fixed = mk_state("fixed", reports=[AuditReport(ok=False, error="x", n_patients=5)] * 2, repair_rounds=1)
    assert ad.audit_facts(fixed, [audit(1), audit(2)], [])["recorded"] is False     # the fixed workflow reviews always
    clean = mk_state("adaptive", reports=[AuditReport(ok=True, n_patients=5, n_passed=5)])
    b = ad.audit_facts(clean, None, [])                     # nothing to review: no trace needed
    assert b["recorded"] is True and b["verdicts"] == [] and b["consultations"] == []
    assert ad.audit_facts(None, None, None) is None
