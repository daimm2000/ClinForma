import pytest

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
    # each version tag is of the kind named just before it: procedure 39.95 (hemodialysis) beside a diagnosis is
    # not read as a diagnosis 399.x, which would be a disease of the heart
    assert ad.code_profiles("^DIAGNOSIS//ICD//9CM//(5845|5849)|^PROCEDURE//ICD//9CM//3995") == {"nephrology"}
    assert ad.code_profiles("^(DIAGNOSIS//ICD//9CM//584|PROCEDURE//ICD//9CM//3995)") == {"nephrology"}
    assert ad.code_profiles("^DIAGNOSIS//ICD//9CM//V4511|^PROCEDURE//ICD//9CM//(3995|5498)") == {"nephrology"}
    assert ad.code_profiles("^PROCEDURE//ICD//9CM//3995|^DIAGNOSIS//ICD//9CM//428") == {"cardiology", "nephrology"}
    assert ad.code_profiles("^DIAGNOSIS//ICD//10CM//N17|^PROCEDURE//ICD//10PCS//02") == {"cardiology", "nephrology"}
    # both kinds where the pattern leaves the kind open: an alternation of the two, or no kind at all
    assert ad.code_profiles("^(DIAGNOSIS|PROCEDURE)//ICD//9CM//3995") == {"cardiology", "nephrology"}
    assert ad.code_profiles("^(PROCEDURE|DIAGNOSIS)//ICD//(9CM//3995|10PCS//5A19)") == {
        "cardiology", "critical_care", "nephrology"}
    assert ad.code_profiles("^.*//ICD//9CM//3995") == {"cardiology", "nephrology"}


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


def mk_state(system, *, fields=(), questions=(), called=None, reports=(), repair_rounds=0, usage=None, run_id="r",
             stopped=None):
    spec = TaskSpec(request="q")
    for key, by in fields:
        spec.set(key, "v", status=FieldStatus.CONFIRMED, decided_by=by,
                 source=FieldSource.USER if by == "user" else FieldSource.AGENT)
    triage = None if called is None else {"selected": [{"specialist": c, "reason": "-"} for c in called],
                                          "skipped": [], "concepts": [], "keys": [], "called": list(called),
                                          "policy": system}
    return RunState(run_id=run_id, system=system, request="q", spec=spec, questions=list(questions), triage=triage,
                    audit_reports=list(reports), repair_rounds=repair_rounds, usage=usage or {}, stopped=stopped)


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


# The token cap stops an adaptive run inside repair round 1, after the auditor's review and the question of the
# owner it consulted: workflow.run_adaptive counts a round only at its end, so the saved state says repair_rounds 0.
STOPPED_QUESTIONS = [asked("outcome.boundary", "planner"), asked("codes.heart_failure", "cardiology")]
STOPPED_TRACE = [answer("planner", "outcome.boundary"), audit(1),
                 {"kind": "review", "by": "auditor", "round": 1, "verdicts": [
                     {"patient": 2, "category": "spec_ambiguity", "key": "codes.heart_failure",
                      "sent_to": "cardiology (owner of the field)"}]},
                 answer("cardiology", "codes.heart_failure")]
STOPPED_REPORTS = (AuditReport(ok=True, n_patients=6, n_passed=3),)


def test_a_run_stopped_inside_its_first_repair_round_keeps_the_round_of_its_questions():
    st = mk_state("adaptive", questions=STOPPED_QUESTIONS, reports=STOPPED_REPORTS, stopped="budget")
    assert st.repair_rounds == 0 and ad.began_repair(st)
    q = ad.run_questions(st, HF, STOPPED_TRACE)
    assert [x["round"] for x in q] == [0, 1]                    # the trace says when, whatever repair_rounds says
    a = ad.audit_facts(st, STOPPED_TRACE, q)
    assert a["repair"] is True and a["recorded"] is True
    assert a["consultations"] == [{"round": 1, "owner": "cardiology", "asked": True}]
    assert [(v["route"], v["owner"], v["asked"]) for v in a["verdicts"]] == [("specialist", "cardiology", True)]
    assert [(x["key"], x["received"]) for x in a["repair_questions"]] == [("codes.heart_failure",
                                                                         ["codes.heart_failure"])]
    # without its trace the round of each question is not known, as for a run that finished a repair round, and
    # neither are its reviews: the auditor may have reviewed the round's failures before the run stopped
    q = ad.run_questions(st, HF, None)
    assert [x["round"] for x in q] == [None, None]
    a = ad.audit_facts(st, None, q)
    assert a["repair"] is True and a["recorded"] is False
    assert (a["review_rounds"], a["verdicts"], a["consultations"], a["repair_questions"]) == (None, None, None, None)
    # a trace that holds no review of that round says that the run stopped before the auditor's review came back
    early = mk_state("adaptive", questions=STOPPED_QUESTIONS[:1], reports=STOPPED_REPORTS, stopped="budget")
    a = ad.audit_facts(early, STOPPED_TRACE[:2], ad.run_questions(early, HF, STOPPED_TRACE[:2]))
    assert a["repair"] is True and a["recorded"] is True
    assert (a["review_rounds"], a["verdicts"], a["consultations"], a["repair_questions"]) == (0, [], [], [])
    # the fixed workflow's specialists review in every repair round, after the implementer: the same holds
    fixed = mk_state("fixed", reports=STOPPED_REPORTS, stopped="budget")
    assert ad.expected_reviews(fixed) == set() and ad.unfinished_review(fixed) == ("specialists", 1)
    assert ad.audit_facts(fixed, None, [])["recorded"] is False
    assert ad.audit_facts(fixed, [audit(1)], [])["recorded"] is True
    assert ad.unfinished_review(st) == ("auditor", 1)
    # a run that began no repair round asked every question before the audit: its state alone says so, when it has
    # no trace or a trace whose answers do not match its questions
    for ended in (mk_state("adaptive", questions=STOPPED_QUESTIONS, reports=STOPPED_REPORTS, stopped="repair_cap"),
                  mk_state("adaptive", questions=STOPPED_QUESTIONS,
                           reports=[AuditReport(ok=True, n_patients=6, n_passed=6)], stopped="budget"),
                  mk_state("adaptive", questions=STOPPED_QUESTIONS, stopped="budget")):    # stopped before the audit
        assert not ad.began_repair(ended)
        assert [x["round"] for x in ad.run_questions(ended, HF, None)] == [0, 0]
        assert [x["round"] for x in ad.run_questions(ended, HF, STOPPED_TRACE[1:])] == [0, 0]  # a trace that differs
        assert ad.audit_facts(ended, None, ad.run_questions(ended, HF, None))["repair"] is False
        assert ad.unfinished_review(ended) is None
    # a config that broke on the patients goes back to the implementer: that too begins a repair round, but the
    # adaptive graph sends it there unreviewed, so there is no review to miss and no trace is needed
    broke = mk_state("adaptive", reports=[AuditReport(ok=False, error="x", n_patients=6)], stopped="error")
    assert ad.began_repair(broke) and ad.unfinished_review(broke) is None
    assert ad.audit_facts(broke, None, [])["repair"] is True and ad.audit_facts(broke, None, [])["recorded"] is True
    # the fixed workflow has its specialists review the revised config all the same
    broke_fixed = mk_state("fixed", reports=[AuditReport(ok=False, error="x", n_patients=6)], stopped="error")
    assert ad.unfinished_review(broke_fixed) == ("specialists", 1)
    assert ad.audit_facts(broke_fixed, None, [])["recorded"] is False
    # a run that finished round 1 and stopped inside round 2 may hold round 2's review as well
    later = mk_state("adaptive", reports=[*STOPPED_REPORTS, *STOPPED_REPORTS], repair_rounds=1, stopped="budget")
    assert ad.unfinished_review(later) == ("auditor", 2) and ad.expected_reviews(later) == {("auditor", 1)}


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
    # the rows that choose it are those of the labels compared: every adaptive label and the fixed label sections
    # d and e pair them with (the first); every label when the batch pairs none
    systems = {"single": "single", "fixed": "fixed", "adaptive": "adaptive", "fixed-b": "fixed",
               "adaptive-b": "adaptive"}
    assert ad.measure_labels(list(systems), systems) == ["fixed", "adaptive", "adaptive-b"]
    assert ad.measure_labels(["single", "adaptive", "adaptive-b"], systems) == ["single", "adaptive", "adaptive-b"]
    assert ad.measure_labels(["single", "fixed"], systems) == ["single", "fixed"]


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


# ---------------------------------------------------------------------------
# The tables of a batch (sections a to e), on synthetic runs
# ---------------------------------------------------------------------------

from clinforma.eval import describe as ds  # noqa: E402

PLAIN = load_task(DEV / "readmission_30d_plain")
TASKS = {"hf_readmission_30d": HF, "readmission_30d_plain": PLAIN}
ROLES = {"triage": 10, "planner": 50, "implementer": 40, "auditor": 20}


def mk_run(system, task_id, idx, *, status="correct", pre="correct", called=None, fields=(), questions=(),
           by_role=None, reports=(AuditReport(ok=True, n_patients=4, n_passed=4),), repair_rounds=0,
           failure_class=None, calls=6, received=None, label=None, stopped=None):
    label = label or system
    by_role = dict(ROLES if by_role is None else by_role)
    row = {"system": system, "label": label, "task_id": task_id, "run_index": idx, "run_id": f"{label}-{task_id}-{idx}",
           "status": status, "pre_audit_status": pre, "audited": bool(reports), "failure_class": failure_class,
           "calls": calls, "tokens": sum(by_role.values()), "tokens_by_role": by_role,
           "tokens_spent": sum(by_role.values()), "tokens_spent_by_role": by_role, "stopped": stopped}
    if received is not None:
        row["asked_received"] = received
    st = mk_state(system, fields=fields, questions=questions, called=called, reports=reports,
                  repair_rounds=repair_rounds, run_id=row["run_id"], stopped=stopped)
    return ds.Run(row, st)


def facts(*runs, traces=None, coverage=None):
    traces = traces or {}
    return [ad.run_facts(r, TASKS.get(r.task_id), traces.get(r.row["run_id"]), "spent", coverage) for r in runs]


def relevance():
    return {t: ad.task_relevance(task) for t, task in TASKS.items()}


def test_selection_counts_the_relevant_specialists_each_adaptive_run_called():
    fs = facts(mk_run("adaptive", "hf_readmission_30d", 0, called=["cardiology"]),
               mk_run("adaptive", "hf_readmission_30d", 1, called=["cardiology", "lab"]),
               mk_run("adaptive", "hf_readmission_30d", 2, called=[]),
               mk_run("adaptive", "readmission_30d_plain", 0, called=["critical_care"]),
               mk_run("fixed", "hf_readmission_30d", 0, called=["cardiology", "critical_care", "lab", "nephrology",
                                                                  "pharmacy"]))
    sel = ad.selection_table(fs, ["adaptive", "fixed"], relevance())
    hf, plain = sel["tasks"]
    assert (hf["task_id"], hf["relevant"], hf["relevant_called"], hf["missed"], hf["not_relevant"]) == (
        "hf_readmission_30d", ["cardiology"], 2, 1, 1)
    assert hf["n_called"] == {"0": 1, "1": 1, "2 or more": 1}
    assert [r["called"] for r in hf["runs"]] == [["cardiology"], ["cardiology", "lab"], []]
    assert (plain["relevant"], plain["relevant_called"], plain["missed"], plain["not_relevant"]) == ([], 0, 0, 1)
    t = sel["totals"]["adaptive"]
    assert (t["runs"], t["runs_recorded"], t["relevant"], t["relevant_called"], t["missed"], t["not_relevant"]) == (
        4, 4, 3, 2, 1, 2)
    assert t["n_called"] == {"0": 1, "1": 2, "2 or more": 1} and t["runs_all_relevant_called"] == 3
    assert list(sel["totals"]) == ["adaptive"]                                     # the fixed workflow calls all


def test_exchange_gives_per_role_fields_questions_must_ask_answers_and_tokens():
    a = mk_run("adaptive", "hf_readmission_30d", 0, called=["cardiology"],
               fields=[("cohort.trigger", "planner"), ("timing.gap", "planner"), ("codes.heart_failure", "cardiology"),
                       ("outcome.boundary", "user")],
               questions=[asked("outcome.boundary", "planner"),
                          asked("codes.hf", "cardiology", NOTES["codes.heart_failure"]),
                          asked("cohort.exclusion.pregnancy", "planner", NO_PREFERENCE)],
               by_role={**ROLES, "specialist:cardiology": 30})
    failed = mk_run("adaptive", "hf_readmission_30d", 1, called=["cardiology"], status="failed",
                    failure_class="system_error", fields=[("cohort.trigger", "planner")],
                    by_role={**ROLES, "specialist:cardiology": 1000})
    ex = ad.exchange_table(facts(a, failed), ["adaptive"])["adaptive"]
    assert (ex["runs"], ex["runs_with_state"], ex["token_runs"]) == (2, 2, 1)
    assert ex["left_out_of_tokens"] == {"system_failure": 1, "no_reply": 0, "not_recorded": 0}
    assert list(ex["roles"]) == ["triage", "planner", "specialist:cardiology", "implementer", "auditor", "user"]
    p, c, u = ex["roles"]["planner"], ex["roles"]["specialist:cardiology"], ex["roles"]["user"]
    assert (p["fields"], p["questions"], p["received"], p["unmatched"], p["tokens"]) == (3, 2, 1, 1, 50)
    assert (c["fields"], c["questions"], c["received"], c["unmatched"], c["tokens"], c["runs_with_calls"]) == (
        1, 1, 1, 0, 30, 1)
    assert c["tokens_per_run"] == 30.0 and u["fields"] == 1 and u["questions"] == 0


def test_audit_counts_verdicts_routes_consultations_and_the_gate():
    qs = [asked("outcome.boundary", "planner"), asked("codes.heart_failure", "cardiology")]
    trace = [answer("planner", "outcome.boundary"), audit(1),
             {"kind": "review", "by": "auditor", "round": 1, "verdicts": [
                 {"patient": 0, "category": "config_bug", "key": "outcome.window", "sent_to": "implementer"},
                 {"patient": 2, "category": "spec_ambiguity", "key": "codes.heart_failure",
                  "sent_to": "cardiology (owner of the field)"},
                 {"patient": 3, "category": "spec_ambiguity", "key": "codes.heart_failure",
                  "sent_to": "cardiology (owner of the field)"}]},
             answer("cardiology", "codes.heart_failure"), audit(2)]
    reports = (AuditReport(ok=True, n_patients=6, n_passed=3), AuditReport(ok=True, n_patients=6, n_passed=6))
    repaired = mk_run("adaptive", "hf_readmission_30d", 0, pre="runs_but_wrong", questions=qs, reports=reports,
                      repair_rounds=1, called=["cardiology"])
    old = mk_run("adaptive", "hf_readmission_30d", 1, status="runs_but_wrong", reports=reports, repair_rounds=1,
                 called=["cardiology"])
    clean = mk_run("adaptive", "readmission_30d_plain", 0, status="failed", pre="failed", called=[])
    fs = facts(repaired, old, clean, traces={repaired.row["run_id"]: trace, old.row["run_id"]: [audit(1), audit(2)]})
    au = ad.audit_table(fs, ["adaptive"])
    t = au["totals"]["adaptive"]
    assert (t["runs"], t["audited"], t["rounds"], t["failing"], t["reviews_not_recorded"]) == (3, 3, 5, 6, 1)
    assert t["verdicts"] == {"config_bug": 1, "spec_ambiguity": 2, "expectation_error": 0, "other": 0}
    assert t["routes"] == {"implementer": 1, "auditor": 0, "planner": 0, "specialist": 2, "not recorded": 0}
    assert (t["consultations"], t["consultations_specialist"], t["consultations_asked"]) == (1, 1, 1)
    assert (t["verdicts_led_to_question"], t["repair_questions"], t["repair_received"]) == (2, 1, 1)
    assert (t["repaired"], t["regressed"]) == (1, 1)
    gate = ds.gate_table([f.run for f in fs], ["adaptive"])["adaptive"]
    assert (gate["repaired"], gate["regressed"]) == (t["repaired"], t["regressed"])
    assert [(e["task_id"], e["runs"], e["repaired"]) for e in au["tasks"]] == [
        ("hf_readmission_30d", 2, 1), ("readmission_30d_plain", 1, 0)]


def test_the_cost_of_skipping_is_what_the_paired_fixed_run_got_from_the_skipped_specialists():
    everyone = ["cardiology", "critical_care", "lab", "nephrology", "pharmacy"]
    fixed = mk_run("fixed", "hf_readmission_30d", 0, called=everyone,
                   fields=[("codes.heart_failure", "cardiology"), ("codes.loop_diuretic", "pharmacy"),
                           ("cohort.trigger", "planner")],
                   questions=[asked("outcome.censoring", "lab"), asked("outcome.boundary", "planner")],
                   by_role={**ROLES, "specialist:cardiology": 30, "specialist:lab": 40, "specialist:pharmacy": 25,
                            "specialist:critical_care": 0})
    adaptive = mk_run("adaptive", "hf_readmission_30d", 0, called=["cardiology"],
                      fields=[("codes.heart_failure", "cardiology"), ("cohort.trigger", "planner")],
                      questions=[asked("outcome.boundary", "planner")], by_role={**ROLES, "specialist:cardiology": 30})
    alone = mk_run("adaptive", "hf_readmission_30d", 1, called=["cardiology"])           # no fixed run 1
    sk = ad.skip_table(facts(fixed, adaptive, alone), ["fixed", "adaptive"])
    (task,) = sk["tasks"]
    (pair,) = task["pairs"]
    assert pair["skipped"] == ["critical_care", "lab", "nephrology", "pharmacy"]
    assert pair["fixed_tokens_on_skipped"] == 65
    assert pair["fields_lacking"] == ["codes.loop_diuretic"] and pair["questions_lacking"] == ["outcome.censoring"]
    assert pair["decisions_lacking"] == ["outcome.censoring"]
    t = sk["totals"]["adaptive"]
    assert (t["pairs"], t["unpaired"], t["fixed_tokens_on_skipped"], t["pairs_field_lacking"],
            t["pairs_question_lacking"], t["pairs_decision_lacking"]) == (1, 1, 65, 1, 1, 1)


def test_the_paired_table_lists_the_tasks_where_adaptive_and_fixed_differ():
    hf = "hf_readmission_30d"
    a0 = mk_run("adaptive", hf, 0, called=["cardiology"], received=["outcome.boundary"])
    f0 = mk_run("fixed", hf, 0, status="runs_but_wrong", received=["outcome.boundary"])
    a1 = mk_run("adaptive", hf, 1, called=["cardiology"], received=["outcome.boundary"])
    f1 = mk_run("fixed", hf, 1, received=["outcome.boundary", "outcome.censoring"])
    p0 = mk_run("adaptive", "readmission_30d_plain", 0, called=[], received=[])
    q0 = mk_run("fixed", "readmission_30d_plain", 0, received=[])
    cov = {("adaptive", hf, 0): {"run_id": a0.row["run_id"], "covered": ["outcome.boundary"]},
           ("fixed", hf, 0): {"run_id": "another run", "covered": []}}
    pt = ad.paired_table(facts(a0, f0, a1, f1, p0, q0, coverage=cov), ["fixed", "adaptive"])
    assert [(p["task_id"], p["run_index"], p["differs"]) for p in pt["pairs"]] == [
        (hf, 0, ["correctness"]), (hf, 1, ["received"]), ("readmission_30d_plain", 0, [])]
    first = pt["pairs"][0]
    assert (first["adaptive"]["correct"], first["fixed"]["correct"], first["adaptive"]["n_called"]) == (True, False, 1)
    assert first["adaptive"]["covered"] == ["outcome.boundary"] and first["fixed"]["covered"] is None  # stale record
    (cand,) = pt["candidates"]
    assert (cand["task_id"], cand["adaptive_only_correct"], cand["fixed_only_correct"]) == (hf, 1, 0)
    assert cand["received_only_fixed"] == ["outcome.censoring"] and cand["received_only_adaptive"] == []
    assert pt["totals"]["adaptive"] == {"pairs": 3, "unpaired": 0, "adaptive_correct": 3, "fixed_correct": 2,
                                        "token_pairs": 3, "adaptive_tokens_per_run": 120.0,
                                        "fixed_tokens_per_run": 120.0, "adaptive_only_correct": 1,
                                        "fixed_only_correct": 0, "differ_in_received": 1, "differ_in_covered": 0,
                                        "candidate_tasks": 1}


# ---------------------------------------------------------------------------
# The command: a batch folder in, adaptivity.md and adaptivity.json out
# ---------------------------------------------------------------------------

import json  # noqa: E402
import subprocess  # noqa: E402

from clinforma.eval import fulldata  # noqa: E402

SECRET_WORDS = ("hf_readmission_30d", "readmission_30d_plain", "outcome.boundary", "codes.heart_failure",
                "DIAGNOSIS//ICD")                    # task ids, must-ask keys, a code of hf's reference


def batch_runs(idx=0):
    hf = "hf_readmission_30d"
    qs = [asked("outcome.boundary", "planner"), asked("codes.heart_failure", "cardiology")]
    everyone = ["cardiology", "critical_care", "lab", "nephrology", "pharmacy"]
    return [mk_run("adaptive", hf, idx, called=["cardiology"], questions=qs, received=["codes.heart_failure",
                                                                                         "outcome.boundary"],
                   fields=[("codes.heart_failure", "cardiology"), ("outcome.boundary", "user")],
                   by_role={**ROLES, "specialist:cardiology": 30}),
            mk_run("fixed", hf, idx, status="runs_but_wrong", called=everyone, questions=qs[:1],
                   received=["outcome.boundary"], fields=[("codes.heart_failure", "cardiology")],
                   by_role={**ROLES, "specialist:cardiology": 30, "specialist:lab": 40}),
            mk_run("single", hf, idx, called=None, questions=qs[:1], received=["outcome.boundary"],
                   by_role={"single": 90}, reports=()),
            mk_run("adaptive", "readmission_30d_plain", idx, called=[], received=[]),
            mk_run("fixed", "readmission_30d_plain", idx, called=everyone, received=[])]


def write_batch(tmp_path, monkeypatch, name, runs, *, full=False, traces=None):
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    batch = tmp_path / name
    batch.mkdir()
    rows = []
    for r in runs:
        row = {**r.row, "task_set": "dev"}
        if full:
            row["full_equal"] = row["status"] == "correct"
        rows.append(row)
        folder = tmp_path / "runs" / row["run_id"]
        folder.mkdir(parents=True)
        r.state.save(folder)
        for rec in (traces or {}).get(row["run_id"], []):
            with open(folder / "trace.jsonl", "a") as fh:
                fh.write(json.dumps(rec) + "\n")
    (batch / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    if full:
        (batch / fulldata.PROVENANCE).write_text(json.dumps({"scores": {"dataset": fulldata.FULL_BUILD}}))
    return batch


def spy_figure(monkeypatch):
    """(the text of every figure the command saves, the stamps it puts on them), filled as figures are drawn."""
    import matplotlib.text

    from clinforma.eval import figures

    texts, stamps = [], []
    save, stamp = figures._save, figures._stamp

    def saving(fig, path):
        texts.append(" | ".join(t.get_text() for t in fig.findobj(matplotlib.text.Text) if t.get_text()))
        save(fig, path)

    def stamping(fig, s):
        stamps.append(s)
        stamp(fig, s)

    monkeypatch.setattr(figures, "_save", saving)
    monkeypatch.setattr(figures, "_stamp", stamping)
    return texts, stamps


def test_one_token_measure_serves_every_system_and_is_stated_in_the_tables_and_on_the_figure(
        tmp_path, monkeypatch, capsys):
    runs = batch_runs(0) + batch_runs(1)
    for r in runs:                                   # the meter counts the replays within a run as well
        r.row["tokens"] *= 2
        r.row["tokens_by_role"] = {k: 2 * v for k, v in r.row["tokens_by_role"].items()}

    def scored(name):                                # the same runs, saved once: only the score rows differ
        folder = tmp_path / name
        folder.mkdir()
        (folder / "scores.jsonl").write_text("".join(json.dumps({**r.row, "task_set": "dev"}) + "\n" for r in runs))
        return folder

    batch = write_batch(tmp_path, monkeypatch, "dev-t", runs)
    desc = ad.adaptivity_batch(batch)
    pair = desc["paired"]["pairs"][0]
    assert (desc["token_measure"], desc["token_measure_labels"], desc["token_measure_rows"],
            desc["rows_without_spent"], desc["other_rows_without_spent"]) == ("spent", ["adaptive", "fixed"], 8, 0, 0)
    assert (pair["task_id"], pair["run_index"], pair["adaptive"]["tokens"], pair["fixed"]["tokens"]) == (
        "hf_readmission_30d", 0, 150, 190)
    # a single-agent run lacks the spent measure: the measure is chosen on the labels compared, whose rows all hold
    # it, so the pairs stay on spent, as describe's cost table and confirm give the two; that run is left out of
    # the single agent's tokens
    del runs[2].row["tokens_spent"], runs[2].row["tokens_spent_by_role"]
    desc = ad.adaptivity_batch(scored("dev-s"))
    pair, totals = desc["paired"]["pairs"][0], desc["paired"]["totals"]["adaptive"]
    assert (desc["token_measure"], desc["rows_without_spent"], desc["other_rows_without_spent"]) == ("spent", 0, 1)
    assert (pair["adaptive"]["tokens"], pair["fixed"]["tokens"]) == (150, 190)
    assert (totals["adaptive_tokens_per_run"], totals["fixed_tokens_per_run"]) == (135, 155)
    cost = ds.cost_table([ds.Run(r.row) for r in runs], desc["labels"])
    assert (cost["adaptive"]["measure"], cost["fixed"]["measure"]) == ("spent", "spent")
    single = desc["exchange"]["single"]
    assert (single["token_runs"], single["left_out_of_tokens"]["not_recorded"]) == (1, 1)
    assert single["roles"]["single"]["tokens_per_run"] == 90
    md = ad.markdown(desc)
    assert "Tokens: spent for every system" in md
    assert "every score row of the labels compared (adaptive, fixed) holds it" in md
    assert "1 score row of the other labels lacks it and is left out of the tokens (section b: not recorded)" in md
    assert ("**single**: 2 runs, 2 with a saved state; tokens (spent) over 1 runs; left out of the tokens: not "
            "recorded 1.") in md
    # the fixed run of hf r1 lacks the spent measure too (its trace was missing at scoring): metered for every
    # system, so a pair never sets one measure against the other
    del runs[6].row["tokens_spent"], runs[6].row["tokens_spent_by_role"]
    batch = scored("dev-u")
    desc = ad.adaptivity_batch(batch)
    pair = desc["paired"]["pairs"][0]
    assert (desc["token_measure"], desc["rows_without_spent"], desc["other_rows_without_spent"]) == ("metered", 1, 1)
    assert (pair["adaptive"]["tokens"], pair["fixed"]["tokens"]) == (300, 380)
    assert desc["exchange"]["adaptive"]["roles"]["planner"]["tokens_per_run"] == 100        # metered, as fixed's
    assert desc["exchange"]["single"]["token_runs"] == 2                                   # the meter has both
    texts, _ = spy_figure(monkeypatch)
    assert ad.main([str(batch)]) == 0
    md = (batch / ad.ADAPTIVITY_MD).read_text()
    assert "Tokens: metered for every system" in md
    assert "1 of 8 score rows of the labels compared (adaptive, fixed) lack the spent measure" in md
    assert "Tokens per run (mean, metered)" in md                                          # section b
    assert "Fixed tokens on the skipped specialists (metered)" in md                       # section d
    assert "| Tokens (metered) | Fixed |" in md                                            # section e
    (text,) = texts
    assert "Tokens per run (metered; mean over the pairs)" in text


def test_a_development_batch_gives_every_section_marked_as_a_demo_preview(tmp_path, monkeypatch, capsys):
    batch = write_batch(tmp_path, monkeypatch, "dev-x", batch_runs())
    assert ad.main([str(batch)]) == 0
    md, js = (batch / ad.ADAPTIVITY_MD).read_text(), json.loads((batch / ad.ADAPTIVITY_JSON).read_text())
    assert md.startswith(fulldata.PREVIEW_STAMP) and list(js)[0] == "preview"
    for head in ("## a. Which specialists took part", "## b. What was exchanged", "## c. Audit-driven consultation",
                 "## d. The cost of skipping", "## e. Adaptive and fixed side by side"):
        assert head in md
    assert "hf_readmission_30d" in md and "Candidates for when the adaptive graph helps" in md
    assert js["produced_by"]["format"] == ad.FORMAT and "commit" in js["produced_by"]
    assert js["paired"]["totals"]["adaptive"]["adaptive_only_correct"] == 1
    assert js["selection"]["totals"]["adaptive"]["relevant_called"] == 1
    out = capsys.readouterr().out
    assert out.startswith(fulldata.PREVIEW_STAMP) and f"wrote {batch / ad.ADAPTIVITY_MD}" in out


def test_a_heldout_batch_not_scored_on_the_full_data_is_refused_and_its_preview_gives_counts_only(
        tmp_path, monkeypatch, capsys):
    batch = write_batch(tmp_path, monkeypatch, "heldout-x", batch_runs())
    assert ad.main([str(batch)]) == ad.EXIT_REFUSED
    assert not (batch / ad.ADAPTIVITY_MD).exists() and "refused" in capsys.readouterr().err
    texts, stamps = spy_figure(monkeypatch)
    assert ad.main([str(batch), "--demo-preview"]) == 0
    md, text = (batch / ad.ADAPTIVITY_MD).read_text(), (batch / ad.ADAPTIVITY_JSON).read_text()
    out = capsys.readouterr()
    (figure,) = texts
    for word in SECRET_WORDS:
        assert word not in md + text + out.out + out.err + figure
    assert md.startswith(fulldata.PREVIEW_STAMP) and json.loads(text)["counts_only"] is True
    assert "aggregate tables only" in md and "| adaptive |" in md
    # the figure is over all tasks (a figure per task would give a value per task), stamped as a preview
    assert json.loads(text)["figure"] == ad.FIGURE and json.loads(text)["figure_per_task"] is False
    assert "all 2 tasks (n=2)" in figure and stamps == [fulldata.PREVIEW_STAMP]
    assert not (batch / ad.TASKS_MD).exists()


def test_a_heldout_batch_scored_on_the_full_data_stays_aggregate_and_its_per_task_tables_are_for_howie(
        tmp_path, monkeypatch, capsys):
    """As describe does it: adaptivity.md, adaptivity.json, the figure and what is printed name no task, key or code
    of a held-out batch, scored on the full data or not; --per-task writes the per-task tables into
    adaptivity_tasks.md, whose first line says that it is for Howie's eyes only, which git ignores, and of which
    nothing is printed."""
    batch = write_batch(tmp_path, monkeypatch, "heldout-x-full", batch_runs(), full=True)
    texts, stamps = spy_figure(monkeypatch)
    assert ad.main([str(batch)]) == 0
    md, text = (batch / ad.ADAPTIVITY_MD).read_text(), (batch / ad.ADAPTIVITY_JSON).read_text()
    out = capsys.readouterr()
    (figure,) = texts
    for word in SECRET_WORDS:
        assert word not in md + text + out.out + out.err + figure
    js = json.loads(text)
    assert not md.startswith(fulldata.PREVIEW_STAMP) and "on full MIMIC-IV" in md and js["full_data"] is True
    assert js["counts_only"] is True and "relevance" not in js and "tasks" not in js["paired"]
    assert js["figure"] == ad.FIGURE and js["figure_per_task"] is False and stamps == [None]
    assert "aggregate tables only" in md and f"`--per-task` writes them into {ad.TASKS_MD}" in md
    assert not (batch / ad.TASKS_MD).exists()
    assert ad.main([str(batch), "--per-task"]) == 0
    out = capsys.readouterr()
    assert not [w for w in SECRET_WORDS if w in out.out + out.err] and ad.TASKS_MD in out.out
    assert (batch / ad.ADAPTIVITY_MD).read_text() == md
    howie = (batch / ad.TASKS_MD).read_text()
    assert howie.splitlines()[0] == ad.FOR_HOWIE and "| adaptive | hf_readmission_30d |" in howie
    assert "Why each task needs them:" in howie and "### Candidates for when the adaptive graph helps" in howie
    # git keeps it out of the repository, as describe_tasks.md
    assert "results/eval/*/adaptivity_tasks.md" in (REPO_ROOT / ".gitignore").read_text().splitlines()
    ignored = subprocess.run(["git", "-C", str(REPO_ROOT), "check-ignore", "-q",
                              f"results/eval/heldout-x-full/{ad.TASKS_MD}"], capture_output=True)
    assert ignored.returncode in (0, 128)                  # 0: ignored; 128: not a git checkout


def test_per_task_on_a_development_batch_writes_nothing_more(tmp_path, monkeypatch, capsys):
    batch = write_batch(tmp_path, monkeypatch, "dev-p", batch_runs())
    assert ad.main([str(batch), "--per-task"]) == 0
    assert not (batch / ad.TASKS_MD).exists() and "hf_readmission_30d" in (batch / ad.ADAPTIVITY_MD).read_text()
    assert f"{ad.ADAPTIVITY_MD} of a development batch gives the per-task tables itself" in capsys.readouterr().out


def test_a_heldout_batch_before_its_lock_is_described_with_a_warning_and_a_stamp(tmp_path, monkeypatch, capsys):
    batch = write_batch(tmp_path, monkeypatch, "heldout-y-full", batch_runs(0) + batch_runs(1), full=True)
    _, stamps = spy_figure(monkeypatch)
    assert ad.main([str(batch)]) == 0
    err = capsys.readouterr().err
    md, js = (batch / ad.ADAPTIVITY_MD).read_text(), json.loads((batch / ad.ADAPTIVITY_JSON).read_text())
    assert "warning:" in err and "lock.json" in err
    assert md.startswith(ad.PROCESS_STAMP) and js["process_warnings"] and js["n_rows"] == 10
    (stamp,) = stamps                                        # the figure is stamped too
    assert stamp is not None and ad.PROCESS_STAMP in stamp and (batch / ad.FIGURE).is_file()


def test_runs_keeps_the_run_indices_below_n(tmp_path, monkeypatch, capsys):
    batch = write_batch(tmp_path, monkeypatch, "dev-y", batch_runs(0) + batch_runs(1))
    assert ad.main([str(batch), "--runs", "1"]) == 0
    js = json.loads((batch / ad.ADAPTIVITY_JSON).read_text())
    assert (js["n_rows"], js["runs_limit"], js["rows_beyond_runs"]) == (5, 1, 5)
    assert "--runs 1" in (batch / ad.ADAPTIVITY_MD).read_text()


def test_a_heldout_batch_that_fails_shows_only_the_type_of_the_error(tmp_path, monkeypatch, capsys):
    batch = write_batch(tmp_path, monkeypatch, "heldout-z", batch_runs())

    def boom(*a, **k):
        raise ValueError("hf_readmission_30d broke")

    monkeypatch.setattr(ad, "adaptivity_batch", boom)
    assert ad.main([str(batch), "--demo-preview"]) == 1
    err = capsys.readouterr().err
    assert "ValueError" in err and "hf_readmission_30d" not in err


def test_the_command_runs_on_a_copy_of_a_development_batch(tmp_path, monkeypatch, capsys):
    from clinforma.eval.rows import load_rows
    from clinforma.paths import runs_dir

    m8f = REPO_ROOT / "results" / "eval" / "dev-m8f"
    rows = load_rows(m8f)
    if not all((runs_dir() / r["run_id"] / "state.json").is_file() for r in rows):
        pytest.skip("the saved development runs are not in this checkout (results/runs)")
    batch = tmp_path / "dev-m8f"
    batch.mkdir()
    for name in ("scores.jsonl", "config.resolved.yaml"):
        (batch / name).write_text((m8f / name).read_text())
    assert ad.main([str(batch)]) == 0
    js = json.loads((batch / ad.ADAPTIVITY_JSON).read_text())
    assert js["n_rows"] == 24 and js["n_without_state"] == 0
    assert js["selection"]["totals"]["adaptive"]["runs_recorded"] == 8
    assert js["paired"]["totals"]["adaptive"]["pairs"] == 8
    assert set(js["exchange"]["fixed"]["roles"]) >= {"planner", "implementer", "auditor", "specialist:lab"}
    assert (batch / ad.FIGURE).is_file() and (batch / ad.FIGURE).with_suffix(".pdf").is_file()
    assert js["figure"] == ad.FIGURE and ad.FIGURE in (batch / ad.ADAPTIVITY_MD).read_text()


def test_repaired_and_regressed_say_when_the_rows_do_not_record_the_status_before_the_audit(tmp_path, monkeypatch):
    runs = batch_runs()
    del runs[0].row["pre_audit_status"]                     # a row scored before the field existed
    batch = write_batch(tmp_path, monkeypatch, "dev-z", runs)
    assert ad.main([str(batch)]) == 0
    md = (batch / ad.ADAPTIVITY_MD).read_text()
    assert "| adaptive | 2 | 2 | 2 | 0 | 0 | 0 | 0 (1 not recorded) | 0 (1 not recorded) |" in md
    assert "| System | Task | Runs | Audit rounds | Failing patient results | Reviews not recorded |" in md
    assert "| adaptive | hf_readmission_30d | 1 | 1 | 0 | 0 |" in md


def test_the_figure_sets_each_task_s_adaptive_runs_beside_the_fixed_ones(tmp_path, monkeypatch):
    runs = batch_runs(0) + batch_runs(1)
    runs[5].row["status"] = "runs_but_wrong"                # adaptive hf r1: wrong, so hf is 1 of 2 against 0 of 2
    batch = write_batch(tmp_path, monkeypatch, "dev-f", runs)
    desc = ad.adaptivity_batch(batch)
    rows = ad.figure_data(desc)
    assert [(r["task_id"], r["pairs"], r["adaptive_correct"], r["fixed_correct"]) for r in rows] == [
        ("hf_readmission_30d", 2, 0.5, 0.0), ("readmission_30d_plain", 2, 1.0, 1.0)]
    assert (rows[0]["adaptive_tokens"], rows[0]["fixed_tokens"]) == (150, 190)
    path = ad.write_figure(desc, tmp_path / ad.FIGURE, fulldata.PREVIEW_STAMP)
    assert path.is_file() and path.with_suffix(".pdf").is_file()
    # over all tasks (a held-out batch's figure): one row, whose table view is the totals of section e
    (row,) = ad.figure_data(desc, per_task=False)
    assert (row["task_id"], row["tasks"], row["pairs"], row["adaptive_correct"], row["fixed_correct"]) == (
        None, 2, 4, 0.75, 0.5)
    t = desc["paired"]["totals"]["adaptive"]
    assert (t["adaptive_correct"], t["fixed_correct"], t["pairs"]) == (3, 2, 4)
    assert (row["adaptive_tokens"], row["fixed_tokens"]) == (t["adaptive_tokens_per_run"], t["fixed_tokens_per_run"])
    assert (row["adaptive_tokens"], row["fixed_tokens"]) == (135, 155)
    assert ad.write_figure(desc, tmp_path / "all.png", None, per_task=False).is_file()
    assert ad.figure_data({**desc, "paired": {"pairs": [], "fixed_label": None, "candidates": [], "totals": {}}}) == []
    assert ad.write_figure({**desc, "paired": {"pairs": [], "fixed_label": None, "candidates": [], "totals": {}}},
                           tmp_path / "none.png", None) is None


def test_runs_1_keeps_a_heldout_batch_before_its_lock_within_the_rule(tmp_path, monkeypatch, capsys):
    batch = write_batch(tmp_path, monkeypatch, "heldout-w-full", batch_runs(0) + batch_runs(1), full=True)
    assert ad.main([str(batch), "--runs", "1"]) == 0
    md, js = (batch / ad.ADAPTIVITY_MD).read_text(), json.loads((batch / ad.ADAPTIVITY_JSON).read_text())
    assert "warning:" not in capsys.readouterr().err
    assert not md.startswith(ad.PROCESS_STAMP) and js["process_warnings"] == [] and js["n_rows"] == 5


def test_section_c_counts_the_repair_round_a_run_stopped_in(tmp_path, monkeypatch, capsys):
    run = mk_run("adaptive", "hf_readmission_30d", 0, called=["cardiology"], questions=STOPPED_QUESTIONS,
                 reports=STOPPED_REPORTS, status="runs_but_wrong", pre="runs_but_wrong", stopped="budget")
    batch = write_batch(tmp_path, monkeypatch, "dev-budget", [run], traces={run.row["run_id"]: STOPPED_TRACE})
    assert ad.main([str(batch)]) == 0
    t = json.loads((batch / ad.ADAPTIVITY_JSON).read_text())["audit"]["totals"]["adaptive"]
    assert (t["runs_with_repair"], t["consultations"], t["consultations_asked"], t["verdicts_led_to_question"],
            t["repair_questions"], t["repair_received"]) == (1, 1, 1, 1, 1, 1)
    md = (batch / ad.ADAPTIVITY_MD).read_text()
    assert "| adaptive | 1 | 1 | 1 | 0 | 3 | 1 | 0 | 0 |" in md                   # a run with a repair round
    assert "| adaptive | 0 | 0 / 1 / 0 / 0 | 0 / 0 / 0 / 1 | 0 / 1 | 1 | 1 | 1, 1 with a must-ask answer |" in md
    # the same run without its trace: its reviews and the round of its questions are not recorded, not zero
    run = mk_run("adaptive", "hf_readmission_30d", 1, called=["cardiology"], questions=STOPPED_QUESTIONS,
                 reports=STOPPED_REPORTS, status="runs_but_wrong", pre="runs_but_wrong", stopped="budget")
    batch = write_batch(tmp_path, monkeypatch, "dev-budget-untraced", [run])
    assert ad.main([str(batch)]) == 0
    t = json.loads((batch / ad.ADAPTIVITY_JSON).read_text())["audit"]["totals"]["adaptive"]
    assert (t["runs_with_repair"], t["reviews_not_recorded"], t["runs_repair_questions_unknown"]) == (1, 1, 1)
    md = (batch / ad.ADAPTIVITY_MD).read_text()
    assert ("| adaptive | 1 | 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 | 0 / 0 | 0 | 0 | 0 (1 not recorded), 0 with a must-ask "
            "answer |") in md
    assert "1 fixed or adaptive runs have no trace" in md


def test_unknown_must_ask_answers_and_runs_without_a_partner_are_named_beside_the_pairs(tmp_path, monkeypatch, capsys):
    ghost, hf = "no_such_dev_task", "hf_readmission_30d"
    everyone = ["cardiology", "critical_care", "lab", "nephrology", "pharmacy"]
    runs = [mk_run("adaptive", ghost, 0, called=["cardiology"]),       # no task folder: answers cannot be scored
            mk_run("fixed", ghost, 0, called=everyone, questions=[asked("codes.heart_failure", "lab")]),
            mk_run("adaptive", hf, 0, called=["cardiology"]),          # its fixed run is missing
            mk_run("adaptive", hf, 1, called=["cardiology"]),
            mk_run("fixed", hf, 1, called=everyone)]
    batch = write_batch(tmp_path, monkeypatch, "dev-w", runs)
    assert ad.main([str(batch)]) == 0
    js = json.loads((batch / ad.ADAPTIVITY_JSON).read_text())
    t = js["skipping"]["totals"]["adaptive"]
    assert (t["pairs"], t["unpaired"], t["pairs_decision_lacking"], t["pairs_decision_unknown"]) == (2, 1, 0, 1)
    assert [(e["task_id"], e["decisions_lacking"]) for e in js["skipping"]["tasks"]] == [(hf, []), (ghost, None)]
    md = (batch / ad.ADAPTIVITY_MD).read_text()
    skipping, paired = md.split("## d.")[1].split("## e.")
    assert "| adaptive | 2 (1 run without a partner) | 0 (0 per pair) | 0 | 1 | 0 (1 not recorded) |" in skipping
    assert f"| adaptive | {ghost} | 1 |" in skipping and skipping.count("| not recorded |") == 1
    assert f"| adaptive | {hf} | 1 |" in skipping and "| none |" in skipping
    assert "| adaptive | 2 (1 run without a partner) |" in paired
    # a task some of whose pairs have unknown answers gives those it knows and how many it does not
    assert ad._decisions_cell({"decisions_lacking": ["outcome.censoring"], "pairs_decision_unknown": 1}) == (
        "outcome.censoring (1 pair not recorded)")
    assert ad._decisions_cell({"decisions_lacking": None, "pairs_decision_unknown": 2}) == "not recorded"


def test_runs_without_a_saved_state_are_named_beside_the_counts_they_are_missing_from(tmp_path, monkeypatch, capsys):
    runs = batch_runs()
    batch = write_batch(tmp_path, monkeypatch, "dev-v", runs)
    (tmp_path / "runs" / runs[1].row["run_id"] / "state.json").unlink()        # the fixed run of hf
    assert ad.main([str(batch)]) == 0
    md = (batch / ad.ADAPTIVITY_MD).read_text()
    assert "| fixed | 2 (1 without a saved state) | 1 | 1 |" in md                 # section c
    assert "| adaptive | 2 (1 not recorded) |" in md                              # section d: the pair
    js = json.loads((batch / ad.ADAPTIVITY_JSON).read_text())
    assert js["audit"]["totals"]["fixed"]["runs_repair_questions_unknown"] == 1
