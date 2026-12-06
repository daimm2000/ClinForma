import errno
import json
import os
import shutil
from fractions import Fraction
from pathlib import Path

import pytest

from clinforma.agents.profiles import load_profiles
from clinforma.audit import AuditReport
from clinforma.eval import describe, fulldata
from clinforma.eval.describe import Run, TaskInfo
from clinforma.eval.rescore import rescore_batch
from clinforma.eval.rows import read_rows
from clinforma.paths import REPO_ROOT, runs_dir
from clinforma.spec import TaskSpec
from clinforma.state import ConfigVersion, RunState

DEV = REPO_ROOT / "eval" / "tasks" / "dev"
M8F = REPO_ROOT / "results" / "eval" / "dev-m8f"


def report(passed, total=4, ok=True):
    return AuditReport(ok=ok, n_patients=total, n_passed=passed)


def state(system, final="cfg: final", tested=(), repair_rounds=0, triage=None, pre=None, max_rounds=3):
    """A saved state; ``tested`` lists (config, report) pairs in the order the run checked them."""
    configs = [ConfigVersion(version=i + 1, yaml=y, by=system, reason="test_config", audit=r)
               for i, (y, r) in enumerate(tested)]
    return RunState(run_id="r", system=system, request="q", spec=TaskSpec(request="q"), final_config=final,
                    configs=configs, audit_reports=[r for _, r in tested], repair_rounds=repair_rounds,
                    triage=triage, pre_audit_config=pre if pre is not None else (tested[0][0] if tested else None),
                    meta={"caps": {"max_repair_rounds": max_rounds}})


def run(label, task, idx, status, st=None, **kw):
    row = {"system": label.split("-")[0], "label": label, "task_id": task, "run_index": idx, "status": status,
           "correct": status == "correct", "runs": status != "failed", "run_id": f"{label}-{task}-{idx}"}
    row.update(kw)
    return Run(row, st)


# ---------------------------------------------------------------------------
# Pieces
# ---------------------------------------------------------------------------

def test_same_config_ignores_surrounding_whitespace_and_yaml_layout():
    assert describe.same_config("a: 1\nb: 2\n", "  a: 1\nb: 2")
    assert describe.same_config("a: 1\nb: 2", "b: 2\na: 1")              # the same mapping
    assert not describe.same_config("a: 1", "a: 2")
    assert not describe.same_config("a: [", "a: 1") and describe.same_config(None, None)
    assert not describe.same_config("a: 1", None)


def test_untested_and_silent_for_the_single_agent():
    tested = [("A", report(4)), ("B", report(3))]
    wrong = "runs_but_wrong"
    assert describe.untested(run("single", "t", 0, wrong, state("single", "B", tested))) is None
    assert describe.untested(run("single", "t", 0, wrong, state("single", "B\n", tested))) is None
    assert describe.untested(run("single", "t", 0, wrong, state("single", "A", tested))) is None   # tested, earlier
    assert describe.untested(run("single", "t", 0, wrong, state("single", "C", tested))) == "never tested"
    assert describe.untested(run("single", "t", 0, wrong, state("single", "C"))) == "never tested"
    assert describe.untested(run("single", "t", 0, "failed", state("single", None))) is None
    assert describe.untested(run("single", "t", 0, "failed")) is None    # no saved state
    assert describe.tested_earlier(run("single", "t", 0, wrong, state("single", "A", tested))) is True
    assert describe.tested_earlier(run("single", "t", 0, wrong, state("single", "B", tested))) is False
    assert describe.tested_earlier(run("single", "t", 0, wrong, state("single", "C", tested))) is False
    # silent: a wrong final config whose own last self-test passed every patient
    assert describe.is_silent(run("single", "t", 0, wrong, state("single", "A", tested))) is True
    assert describe.is_silent(run("single", "t", 0, wrong, state("single", "B", tested))) is False
    assert describe.is_silent(run("single", "t", 0, wrong, state("single", "C", tested))) is False   # untested
    assert describe.is_silent(run("single", "t", 0, "correct", state("single", "A", tested))) is False
    assert describe.is_silent(run("single", "t", 0, wrong, state("single", "A"))) is False           # no self-test
    assert describe.is_silent(run("single", "t", 0, wrong)) is None
    # the last test of the final config counts, not an earlier one
    retested = [("A", report(4)), ("B", report(3)), ("A", report(3))]
    assert describe.is_silent(run("single", "t", 0, wrong, state("single", "A", retested))) is False


def test_silent_for_the_audit_is_the_auditor_s_last_report():
    wrong = "runs_but_wrong"
    assert describe.is_silent(run("fixed", "t", 0, wrong, state("fixed", "B", [("A", report(3)), ("B", report(4))])))
    assert not describe.is_silent(run("adaptive", "t", 0, wrong, state("adaptive", "B", [("B", report(3))])))
    assert describe.is_silent(run("adaptive", "t", 0, wrong, state("adaptive", "B"))) is False       # never audited
    assert describe.is_silent(run("fixed", "t", 0, wrong, state("fixed", "B", [("B", report(4, ok=False))]))) is False


def test_ran_into_the_repair_cap():
    assert describe.ran_into_repair_cap(run("fixed", "t", 0, "correct", stopped="repair_cap")) is True
    assert describe.ran_into_repair_cap(run("adaptive", "t", 0, "correct", stopped="audit_pass")) is False
    failing = [("A", report(3))] * 4
    assert describe.ran_into_repair_cap(run("single", "t", 0, "correct", state("single", "A", failing, 3))) is True
    assert describe.ran_into_repair_cap(run("single", "t", 0, "correct", state("single", "A", failing[:3], 2))) is False
    passing = failing[:3] + [("A", report(4))]
    assert describe.ran_into_repair_cap(run("single", "t", 0, "correct", state("single", "A", passing, 3))) is False
    assert describe.ran_into_repair_cap(run("single", "t", 0, "correct", state("single", "A", failing[:2], 1,
                                                                                max_rounds=1))) is True
    assert describe.ran_into_repair_cap(run("single", "t", 0, "correct")) is None
    # the single agent's ablation system `single-aligned` tests its own config, as the single agent does
    aligned = run("single-aligned", "t", 0, "correct", state("single-aligned", "A", failing, 3), system="single-aligned")
    assert aligned.system == "single-aligned" and describe.ran_into_repair_cap(aligned) is True


# ---------------------------------------------------------------------------
# Outcome table
# ---------------------------------------------------------------------------

def test_outcome_table():
    tested = [("A", report(2)), ("B", report(4))]
    runs = [
        run("single", "t1", 0, "runs_but_wrong", state("single", "B", tested), stopped="finish"),     # silent
        run("single", "t1", 1, "runs_but_wrong", state("single", "C", tested), stopped="finish"),     # untested
        run("single", "t2", 0, "runs_but_wrong", state("single", "C"), stopped="step_cap"),           # never tested
        run("single", "t2", 1, "correct", state("single", "A", tested), stopped="finish"),        # tested earlier
        run("single", "t3", 0, "failed", state("single", None), stopped="error"),
        run("fixed", "t1", 0, "runs_but_wrong", state("fixed", "B", tested), stopped="audit_pass"),   # silent
        run("fixed", "t1", 1, "runs_but_wrong", state("fixed", "A", tested[:1] * 4), stopped="repair_cap"),
        run("fixed", "t2", 0, "correct", None, stopped="audit_pass"),                                 # no state
    ]
    out = describe.outcome_table(runs, ["single", "fixed"])
    s, f = out["single"], out["fixed"]
    assert (s["runs"], s["correct"], s["runs_but_wrong"], s["failed"]) == (5, 1, 3, 1)
    assert s["stopped"] == {"error": 1, "finish": 3, "step_cap": 1}
    assert (s["silent"], s["silent_runs"]) == (1, [["t1", 0]])
    assert (s["untested"], s["untested_wrong"], s["tested_earlier"]) == (2, 2, 1)
    assert s["untested_runs"] == [["t1", 1, "runs_but_wrong"], ["t2", 0, "runs_but_wrong"]]
    assert (f["runs"], f["correct"], f["runs_but_wrong"], f["silent"], f["no_state"]) == (3, 1, 2, 1, 1)
    assert f["silent_runs"] == [["t1", 0]] and "untested" not in f
    assert f["stopped"] == {"audit_pass": 2, "repair_cap": 1}


# ---------------------------------------------------------------------------
# The auditor as a gate
# ---------------------------------------------------------------------------

def test_gate_table_for_the_audit():
    passed, failed = [("A", report(4))], [("A", report(3))]
    runs = [
        run("fixed", "t1", 0, "correct", state("fixed", "A", passed), audited=True, pre_audit_status="runs_but_wrong"),
        run("fixed", "t2", 0, "runs_but_wrong", state("fixed", "A", passed), audited=True, pre_audit_status="correct"),
        run("fixed", "t3", 0, "correct", state("fixed", "A", failed * 4), audited=True, pre_audit_status="correct",
            stopped="repair_cap"),
        run("fixed", "t4", 0, "runs_but_wrong", state("fixed", "A"), audited=False,
            pre_audit_status="runs_but_wrong"),                                    # never audited: its own row
        run("fixed", "t5", 0, "correct", state("fixed", "A", passed), audited=True, pre_audit_status=None),
        run("fixed", "t6", 0, "runs_but_wrong", state("fixed", "A", failed), audited=True,
            pre_audit_status="runs_but_wrong", stopped="repair_cap"),
        run("fixed", "t7", 0, "correct", state("fixed", "A", passed)),            # an old row: neither field
    ]
    g = describe.gate_table(runs, ["fixed"])["fixed"]
    assert (g["kind"], g["runs"], g["checked"], g["not_checked"], g["unknown"]) == ("audit", 7, 6, 1, 0)
    assert g["before_after"] == {"correct": {"correct": 1, "runs_but_wrong": 1, "failed": 0},
                                 "runs_but_wrong": {"correct": 1, "runs_but_wrong": 1, "failed": 0},
                                 "failed": {"correct": 1, "runs_but_wrong": 0, "failed": 0}}
    assert (g["pre_status_not_recorded"], g["pre_status_assumed_failed"]) == (1, 1)
    assert (g["repaired"], g["regressed"]) == (2, 1)
    # the never-audited wrong run is in no denominator
    assert (g["wrong_final"], g["wrong_final_passed"], g["wrong_final_unknown"]) == (2, 1, 0)
    assert (g["correct_final"], g["correct_final_repair_cap"]) == (4, 1)


def test_gate_table_for_the_self_test():
    failing = [("A", report(3))] * 4
    runs = [
        run("single", "t1", 0, "runs_but_wrong", state("single", "A", failing, 3), audited=True,
            pre_audit_status="runs_but_wrong"),
        run("single", "t2", 0, "correct", state("single", "A", failing, 3), audited=True, pre_audit_status="correct"),
        run("single", "t3", 0, "correct", state("single", "A", failing[:3] + [("A", report(4))], 3), audited=True,
            pre_audit_status="runs_but_wrong"),
        run("single", "t4", 0, "runs_but_wrong", state("single", "B", [("A", report(4))]), audited=True,
            pre_audit_status="runs_but_wrong"),                      # passed, but the final config is not the tested one
        run("single", "t5", 0, "runs_but_wrong", state("single", "B"), audited=False,
            pre_audit_status="runs_but_wrong"),                      # never self-tested
        run("single", "t6", 0, "correct", None),                     # no state, no field: unknown
    ]
    g = describe.gate_table(runs, ["single"])["single"]
    assert (g["kind"], g["checked"], g["not_checked"], g["unknown"]) == ("self-test", 4, 1, 1)
    assert (g["repaired"], g["regressed"]) == (1, 0)
    assert (g["wrong_final"], g["wrong_final_passed"]) == (2, 0)
    assert (g["correct_final"], g["correct_final_repair_cap"]) == (2, 1)


def test_a_system_failure_is_failed_and_not_correct_in_the_outcome_and_the_gate_tables():
    # plan §9: a run that ended in a system failure is failed and not correct, whatever its config earned; the
    # report (report.counted_status) and confirm (confirm.run_from_row) count it so
    from clinforma.eval import confirm
    from clinforma.eval.report import counted_status
    passed = [("A", report(4))]
    runs = [
        run("fixed", "t1", 0, "runs_but_wrong", state("fixed", "A", passed), audited=True,
            pre_audit_status="runs_but_wrong", failure_class="system_error", stopped="audit_pass"),
        run("fixed", "t2", 0, "correct", state("fixed", "A", passed), audited=True, pre_audit_status="correct",
            failure_class="system_error", stopped="audit_pass"),
        run("fixed", "t3", 0, "correct", state("fixed", "A", passed), audited=True, pre_audit_status="correct",
            failure_class="complete", stopped="audit_pass"),
    ]
    o = describe.outcome_table(runs, ["fixed"])["fixed"]
    assert (o["runs"], o["correct"], o["runs_but_wrong"], o["failed"], o["system_failures"]) == (3, 1, 0, 2, 2)
    assert o["failed"] == sum(counted_status(r.row) == "failed" for r in runs)
    assert o["silent"] == 0                     # a failed run is not a wrong run whose check passed
    g = describe.gate_table(runs, ["fixed"])["fixed"]
    assert g["before_after"] == {"correct": {"correct": 1, "runs_but_wrong": 0, "failed": 1},
                                 "runs_but_wrong": {"correct": 0, "runs_but_wrong": 0, "failed": 1},
                                 "failed": {"correct": 0, "runs_but_wrong": 0, "failed": 0}}
    after = [(confirm.run_from_row(r.row).before, confirm.run_from_row(r.row).status) for r in runs]
    assert after == [("runs_but_wrong", "failed"), ("correct", "failed"), ("correct", "correct")]
    assert (g["repaired"], g["regressed"]) == (0, 1)
    assert (g["wrong_final"], g["wrong_final_passed"], g["correct_final"]) == (0, 0, 1)
    assert describe.task_shares(runs) == {"t1": 0, "t2": 0, "t3": 1}
    # the demo preview of a folder scored on the full data: failed on either data, not a demo-correct run that the
    # full data turned into a failure
    t = describe.demo_preview_table([run("fixed", "t2", 0, "correct", demo_status="correct",
                                         failure_class="system_error")], ["fixed"])["fixed"]
    assert t["demo_by_full"]["failed"]["failed"] == 1 and t["demo_correct"] == 0


# ---------------------------------------------------------------------------
# Clarification
# ---------------------------------------------------------------------------

def test_clarification_table():
    tasks = {"u": TaskInfo("u", ["k1", "k2"]), "f": TaskInfo("f", [])}
    runs = [
        run("fixed", "u", 0, "correct", n_questions=3, recall=1.0, recall_one_key=0.5, n_unmatched=1,
            n_carrier_credits=1, precision=2 / 3, n_rejected=1),
        run("fixed", "u", 1, "runs_but_wrong", n_questions=2, recall=0.5, recall_one_key=0.5, n_unmatched=0,
            n_carrier_credits=0, precision=0.5),
        run("fixed", "f", 0, "correct", n_questions=1, recall=None, n_unmatched=1, precision=0.0),
        run("fixed", "f", 1, "correct", n_questions=0, recall=None, precision=None),   # an old row: no n_unmatched
    ]
    c = describe.clarification_table(runs, ["fixed"], tasks)["fixed"]
    assert (c["runs_underspecified"], c["runs_fully_specified"]) == (2, 2)
    assert c["questions_per_run_underspecified"] == {"mean": 2.5, "n": 2, "missing": 0}
    assert c["questions_per_run_fully_specified"] == {"mean": 0.5, "n": 2, "missing": 0}
    assert c["recall_any_key"] == {"mean": 0.75, "n": 2, "missing": 0}
    assert c["recall_must_ask_key"] == {"mean": 0.5, "n": 2, "missing": 0}
    assert c["unmatched"] == {"sum": 2, "n": 3, "missing": 1} and c["questions"] == 6
    assert c["carrier_only"] == {"sum": 1, "n": 2, "missing": 0}
    assert c["precision"]["n"] == 3 and c["precision"]["mean"] == pytest.approx((2 / 3 + 0.5) / 3)
    assert c["rejected"] == 1 and c["coverage"] is None
    # a task the batch could not describe falls back on the row's must_ask
    alone = describe.clarification_table([run("fixed", "x", 0, "correct", must_ask=["k"], recall=0.0)], ["fixed"], {})
    assert alone["fixed"]["runs_underspecified"] == 1


def test_clarification_reads_the_coverage_file(tmp_path):
    lines = [{"label": "fixed", "task_id": "u", "run_index": 0, "patient_recall": 1.0, "patient_recall_h2": 1.0,
              "n_questions": 3, "n_unscorable": 1, "n_filed_not_covering": 1, "received_uncovered": ["k"],
              "won": ["k"], "s2a": False, "s2b": True},
             {"label": "fixed", "task_id": "u", "run_index": 1, "patient_recall": 0.5, "patient_recall_h2": 1.0,
              "n_questions": 2, "n_unscorable": 1, "n_filed_not_covering": 0, "received_uncovered": ["k"],
              "won": ["k"], "s2a": True, "s2b": False},
             # a correct run that filed a question that does not cover the decision but received the answer through
             # another question that does: it is not counted (package 2 counted it from n_filed_not_covering)
             {"label": "fixed", "task_id": "u", "run_index": 2, "patient_recall": 1.0, "patient_recall_h2": 1.0,
              "n_questions": 2, "n_unscorable": 0, "n_filed_not_covering": 1, "received_uncovered": [], "won": [],
              "s2a": False, "s2b": False},
             # a default answer received only through a question that does not cover it: counted, but not in S2b
             {"label": "fixed", "task_id": "u", "run_index": 3, "patient_recall": 0.0, "patient_recall_h2": 0.0,
              "n_questions": 1, "n_unscorable": 0, "n_filed_not_covering": 1, "received_uncovered": ["d"],
              "won": [], "s2a": False, "s2b": False},
             # written before received_uncovered existed
             {"label": "fixed", "task_id": "u", "run_index": 4, "patient_recall": 1.0, "patient_recall_h2": 1.0,
              "n_questions": 1, "n_unscorable": 0, "n_filed_not_covering": 0, "s2a": False, "s2b": False}]
    path = tmp_path / describe.COVERAGE
    path.write_text("".join(json.dumps(x) + "\n" for x in lines))
    cov = describe.read_coverage(path)
    assert describe.read_coverage(tmp_path / "none.jsonl") is None and set(cov) == {("fixed", "u", i) for i in range(5)}
    runs = [run("fixed", "u", 0, "correct", recall=1.0), run("fixed", "u", 1, "runs_but_wrong", recall=0.5),
            run("fixed", "u", 2, "correct", recall=1.0), run("fixed", "u", 3, "correct", recall=1.0),
            run("fixed", "u", 4, "correct", recall=1.0), run("fixed", "u", 5, "correct", recall=1.0)]
    c = describe.clarification_table(runs, ["fixed"], {"u": TaskInfo("u", ["k"])}, cov)["fixed"]["coverage"]
    assert c["patient_recall"] == {"mean": 0.7, "n": 5, "missing": 1}
    assert c["patient_recall_h2"] == {"mean": 0.8, "n": 5, "missing": 1}
    assert c["unscorable"] == {"sum": 2, "n": 5, "missing": 1} and c["filed_not_covering"]["sum"] == 3
    # correct runs 0, 2, 3, 4 and 5: 0 and 3 received an answer only through questions that did not cover it; 4
    # predates the field and 5 is not in the file; the wrong run 1 is not counted
    assert c["correct_runs_received_uncovered"] == {"sum": 2, "n": 3, "missing": 2}
    assert (c["s2a"], c["s2b"], c["missing"]) == (1, 1, 1)


# ---------------------------------------------------------------------------
# Cost
# ---------------------------------------------------------------------------

def test_cost_table():
    runs = [
        run("fixed", "t1", 0, "correct", tokens=300, tokens_spent=250, calls=10, seconds=40.0, llm_seconds=90.0,
            usd_list=0.3, n_specialists=5,
            tokens_spent_by_role={"specialist:lab": 150, "planner": 50, "auditor": 50},
            tokens_by_role={"specialist:lab": 200, "planner": 50, "auditor": 50}),
        run("fixed", "t2", 0, "correct", tokens=100, tokens_spent=100, calls=4, seconds=20.0, llm_seconds=30.0,
            usd_list=0.1, n_specialists=3, stopped="budget",
            tokens_spent_by_role={"specialist:cardiology": 50, "planner": 50}, tokens_by_role={}),
        run("adaptive", "t1", 0, "correct", tokens=80, calls=3, seconds=10.0, llm_seconds=12.0, usd_list=0.05,
            tokens_by_role={"specialist:lab": 30, "triage": 50}),               # an older row: metered only
        run("adaptive", "t1", 1, "correct", tokens=60, tokens_spent=60, calls=0, seconds=5.0, llm_seconds=0.0,
            usd_list=0.0, n_specialists=0, tokens_spent_by_role={"triage": 60}, tokens_by_role={"triage": 60}),
    ]
    out = describe.cost_table(runs, ["fixed", "adaptive"])
    f, a = out["fixed"], out["adaptive"]
    assert f["measure"] == "spent" and f["tokens"]["median"] == 175 and f["tokens"]["mean"] == 175
    assert f["specialist_tokens"] == {"mean": 100, "n": 2, "missing": 0}
    assert f["other_tokens"] == {"mean": 75, "n": 2, "missing": 0} and f["specialist_share"] == pytest.approx(200 / 350)
    assert f["specialists_per_task"] == {"mean": 4.0, "min": 3.0, "max": 5.0, "tasks": 2, "runs_missing": 0}
    assert (f["llm_seconds"]["mean"], f["seconds"]["mean"], f["calls"]["mean"]) == (60.0, 30.0, 7.0)
    assert f["usd_list"]["total"] == pytest.approx(0.4) and f["runs_at_token_cap"] == 1
    # one row without the split per role spent: the label falls back on the metered measure throughout
    assert a["measure"] == "metered" and a["tokens"]["mean"] == 70
    assert a["specialist_tokens"]["mean"] == 15 and a["other_tokens"]["mean"] == 55
    assert a["specialists_per_task"]["mean"] == 0.5 and a["runs_without_a_call"] == 1


def test_calls_model_seconds_and_price_leave_out_the_replays_within_the_run():
    """``calls_spent``, ``llm_seconds_spent`` and ``usd_list_spent`` are read as confirm reads them; a row scored
    before they existed gives its metered values, and the rows that did are counted."""
    runs = [
        run("fixed", "t1", 0, "correct", calls=10, calls_spent=6, llm_seconds=90.0, llm_seconds_spent=50.0,
            usd_list=0.3, usd_list_spent=0.2, audited=False),
        run("fixed", "t2", 0, "correct", calls=4, llm_seconds=30.0, usd_list=0.1, audited=False),     # an older row
    ]
    c = describe.cost_table(runs, ["fixed"])["fixed"]
    assert (c["calls"]["mean"], c["llm_seconds"]["mean"]) == (5.0, 40.0)
    assert c["usd_list"]["mean"] == pytest.approx(0.15) and c["usd_list"]["total"] == pytest.approx(0.3)
    assert c["cost_rows_metered"] == 1
    o = describe.other_table(runs, ["fixed"])["fixed"]
    assert o["usd_list"]["total"] == pytest.approx(0.3)


# ---------------------------------------------------------------------------
# Routing
# ---------------------------------------------------------------------------

def test_the_profile_terms_are_the_plan_s_and_name_every_profile():
    assert set(describe.PROFILE_TERMS) == set(load_profiles())
    assert describe.map_area("Cardiology") == "cardiology" and describe.map_area("heart") == "cardiology"
    assert describe.map_area("critical_care") == describe.map_area("Intensive-Care") == "critical_care"
    assert describe.map_area("ICU") == "critical_care"
    assert describe.map_area("laboratory_medicine") == describe.map_area("Clinical  Chemistry") == "lab"
    assert describe.map_area("kidney") == "nephrology" and describe.map_area("medications") == "pharmacy"
    assert describe.map_area("general medicine") is None and describe.map_area("cardiac surgery") is None
    assert describe.map_area("labs") is None                          # equality, not containment
    assert describe.mapped_profiles(["renal", "general medicine", "kidney", "heart"]) == (
        ["cardiology", "nephrology"], ["general medicine"])


def test_routing_table_groups_runs_that_disagree():
    tasks = {"t1": TaskInfo("t1", clinical_areas=["Cardiology", "renal", "general medicine"]),
             "t2": TaskInfo("t2", clinical_areas=["laboratory medicine"])}

    def tri(*names):
        return {"selected": [{"specialist": n, "reason": "r"} for n in names], "skipped": []}

    runs = [run("adaptive", "t1", 0, "correct", state("adaptive", triage=tri("cardiology"))),
            run("adaptive", "t1", 1, "correct", state("adaptive", triage=tri("cardiology"))),
            run("adaptive", "t1", 2, "correct", state("adaptive", triage=tri("lab", "cardiology"))),
            run("adaptive", "t2", 0, "correct", state("adaptive", triage=tri("lab"))),
            run("adaptive", "t2", 1, "failed", state("adaptive", triage=None)),
            run("single", "t1", 0, "correct", state("single")),            # not an adaptive run
            run("adaptive-no-answers", "t2", 0, "correct", state("adaptive", triage=tri()))]
    r = describe.routing_table(runs, tasks)
    assert r["labels"] == ["adaptive", "adaptive-no-answers"]
    t1, t2, ab = r["tasks"]
    assert (t1["mapped"], t1["unmapped_areas"], t1["agree"]) == (["cardiology", "nephrology"], ["general medicine"], False)
    assert t1["groups"] == [
        {"runs": [0, 1], "selected": ["cardiology"], "both": ["cardiology"], "selected_only": [], "mapped_only": ["nephrology"]},
        {"runs": [2], "selected": ["cardiology", "lab"], "both": ["cardiology"], "selected_only": ["lab"],
         "mapped_only": ["nephrology"]}]
    assert t2["groups"][1] == {"runs": [1], "selected": None}
    assert ab["groups"] == [{"runs": [0], "selected": [], "both": [], "selected_only": [], "mapped_only": ["lab"]}]
    assert r["totals"]["adaptive"] == {"runs": 4, "both": 4, "selected_only": 1, "mapped_only": 3,
                                       "runs_without_triage": 1}


# ---------------------------------------------------------------------------
# Groups and decisions
# ---------------------------------------------------------------------------

def test_the_large_reference_group_needs_20_rows_and_3_of_each_label():
    assert TaskInfo("t", ref_rows=20, ref_positive=3).large_reference is True
    assert TaskInfo("t", ref_rows=20, ref_positive=17).large_reference is True
    assert TaskInfo("t", ref_rows=19, ref_positive=5).large_reference is False
    assert TaskInfo("t", ref_rows=20, ref_positive=2).large_reference is False
    assert TaskInfo("t", ref_rows=20, ref_positive=18).large_reference is False       # 2 negatives
    assert TaskInfo("t").large_reference is None


def test_groups_table():
    tasks = {"a": TaskInfo("a", ["k"], "readmission", [], True, "definition", ref_rows=30, ref_positive=5),
             "b": TaskInfo("b", ["k"], "mortality", [], False, "unchanged", ref_rows=10, ref_positive=5),
             "c": TaskInfo("c", [], "mortality", [], False, "request", ref_rows=50, ref_positive=10)}
    runs = [run("single", "a", 0, "correct"), run("single", "a", 1, "runs_but_wrong"),
            run("single", "b", 0, "correct"), run("single", "b", 1, "correct"),
            run("single", "c", 0, "failed"), run("single", "c", 1, "failed"),
            run("fixed", "a", 0, "correct"), run("fixed", "a", 1, "correct"),
            run("fixed", "b", 0, "runs_but_wrong"), run("fixed", "b", 1, "correct"),
            run("fixed", "c", 0, "correct"), run("fixed", "c", 1, "runs_but_wrong")]
    assert describe.task_shares(runs[:6]) == {"a": Fraction(1, 2), "b": Fraction(1), "c": Fraction(0)}
    out = {(g["grouping"], g["group"]): g for g in describe.groups_table(runs, ["single", "fixed"], tasks)}
    assert set(out) == {("specification", "underspecified"), ("specification", "fully specified"),
                        ("task type", "readmission"), ("task type", "mortality"),
                        ("the guide's worked example", "resembles it"), ("the guide's worked example", "does not"),
                        ("changed after the first pass", "definition changed"),
                        ("changed after the first pass", "definition not changed"),
                        ("reference on the demo data", "at least 20 rows, at least 3 of each label"),
                        ("reference on the demo data", "smaller")}
    under = out[("specification", "underspecified")]
    assert under["tasks"] == ["a", "b"]
    assert under["per_label"]["single"] == {"tasks": 2, "mean_share": 0.75, "correct_runs": 3, "runs": 4, "solved": 1}
    assert under["per_label"]["fixed"] == {"tasks": 2, "mean_share": 0.75, "correct_runs": 3, "runs": 4, "solved": 1}
    assert under["pairs"] == [{"a": "single", "b": "fixed", "tasks": 2, "a_higher": 1, "a_lower": 1}]
    mort = out[("task type", "mortality")]
    assert mort["tasks"] == ["b", "c"] and mort["pairs"][0]["a_higher"] == 1 and mort["pairs"][0]["a_lower"] == 1
    assert out[("reference on the demo data", "smaller")]["tasks"] == ["b"]
    assert out[("changed after the first pass", "definition changed")]["tasks"] == ["a"]
    # a task without a description is in a group of its own
    lone = describe.groups_table([run("single", "z", 0, "correct")], ["single"], {})
    assert {g["group"] for g in lone} == {"task not described"}


def test_decision_table():
    tasks = {"a": TaskInfo("a", ["k1", "k2", "k3"], defaults={"k1": "default", "k2": "non-default", "k3": "default"}),
             "c": TaskInfo("c", [])}
    showing = {("a", "k1"): {1, 2}, ("a", "k2"): set(), ("a", "k3"): None}
    runs = [run("fixed", "a", 0, "correct", asked_received=["k1", "k2"]),
            run("fixed", "a", 1, "runs_but_wrong", asked_received=["k2"]),
            run("fixed", "a", 2, "failed", asked_received=[]),
            run("fixed", "a", 3, "runs_but_wrong"),                        # an old row: received not recorded
            run("fixed", "c", 0, "correct")]
    failing = {"fixed-a-0": set(), "fixed-a-1": {2, 7}, "fixed-a-2": None, "fixed-a-3": {7}}
    d = describe.decision_table(runs, ["fixed"], tasks, showing, failing)
    assert d["n_decisions"] == 2 and d["left_out"] == [["a", "k3"]]
    k1 = d["decisions"][0]
    assert (k1["key"], k1["answer"], k1["showing_patients"]) == ("k1", "default", 2)
    assert k1["per_label"]["fixed"] == {"run_decisions": 4, "received": 1, "received_unknown": 1, "correct": 2,
                                        "correct_unknown": 0, "received_correct": 1, "received_wrong": 0,
                                        "missed_correct": 0, "missed_wrong": 2}
    k2 = d["decisions"][1]["per_label"]["fixed"]                  # no hidden patient shows k2: no correct value
    assert (k2["received"], k2["correct"], k2["correct_unknown"]) == (2, 0, 4)
    assert set(d["by_answer"]) == {"default", "non-default"}
    assert d["by_answer"]["default"]["fixed"]["run_decisions"] == 4
    # held-out: no key anywhere
    h = describe.decision_table(runs, ["fixed"], tasks, showing, failing, with_keys=False)
    assert "decisions" not in h and h["left_out"] == ["a"] and h["by_answer"] == d["by_answer"]
    assert "k1" not in json.dumps(h) and "k3" not in json.dumps(h)


def test_other_table():
    runs = [run("fixed", "a", 0, "correct", audit_agree=1.0, jaccard=1.0, seconds=10.0, usd_list=0.2,
                audited=True, pre_audit_status="runs_but_wrong"),
            run("fixed", "b", 0, "runs_but_wrong", audit_agree=0.5, jaccard=0.5, seconds=30.0, usd_list=0.4,
                audited=True, pre_audit_status="correct"),
            run("fixed", "c", 0, "failed", runs=False, audit_agree=None, jaccard=None, seconds=20.0, usd_list=0.0,
                audited=True, pre_audit_status="failed")]
    o = describe.other_table(runs, ["fixed"])["fixed"]
    assert o["audit_agree"] == {"mean": 0.75, "n": 2, "missing": 1} and o["jaccard"]["mean"] == 0.75
    assert (o["repaired"], o["wrong_before"], o["regressed"], o["right_before"]) == (1, 2, 1, 1)
    assert o["seconds"]["median"] == 20.0 and o["seconds"]["p90"] == pytest.approx(28.0)
    assert o["usd_list"]["total"] == pytest.approx(0.6)


# ---------------------------------------------------------------------------
# A real development batch
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def m8f(tmp_path_factory):
    """dev-m8f rescored with the current scorer into a scratch folder (the committed rows predate newer fields)."""
    if not runs_dir().is_dir():
        pytest.skip("no saved runs (results/runs)")
    out = tmp_path_factory.mktemp("eval") / "dev-m8f"
    info, _ = rescore_batch(M8F, out, figures=False)
    if info["missing_run"]:
        pytest.skip("saved runs of dev-m8f are missing")
    return out


@pytest.fixture(scope="module")
def m8f_desc(m8f):
    return describe.describe_batch(m8f)


@pytest.mark.demo_data
def test_dev_m8f_outcome(m8f_desc):
    o = m8f_desc["outcome"]
    assert m8f_desc["labels"] == ["single", "fixed", "adaptive"] and m8f_desc["n_without_state"] == 0
    assert [o[s]["correct"] for s in ("single", "fixed", "adaptive")] == [4, 6, 6]    # plan, header
    assert all(o[s]["runs"] == 8 and o[s]["failed"] == 0 for s in o)
    assert o["single"]["stopped"] == {"finish": 8} and o["fixed"]["stopped"] == {"audit_pass": 7, "repair_cap": 1}
    assert [o[s]["silent"] for s in ("single", "fixed", "adaptive")] == [4, 1, 2]
    assert o["single"]["untested_runs"] == [["readmission_30d_plain", 1, "correct"]]
    assert (o["single"]["untested_wrong"], o["single"]["tested_earlier"]) == (0, 0)


@pytest.mark.demo_data
def test_dev_m8f_gate(m8f_desc):
    g = m8f_desc["gate"]
    assert g["single"]["kind"] == "self-test" and g["fixed"]["kind"] == g["adaptive"]["kind"] == "audit"
    assert all(g[s]["checked"] == 8 and g[s]["not_checked"] == g[s]["unknown"] == 0 for s in g)
    assert all(g[s]["pre_status_not_recorded"] == g[s]["pre_status_assumed_failed"] == 0 for s in g)
    assert (g["single"]["repaired"], g["single"]["regressed"]) == (1, 0)
    assert (g["fixed"]["wrong_final"], g["fixed"]["wrong_final_passed"]) == (2, 1)
    assert (g["adaptive"]["wrong_final"], g["adaptive"]["wrong_final_passed"]) == (2, 2)
    assert all(g[s]["correct_final_repair_cap"] == 0 for s in g)


@pytest.mark.demo_data
def test_dev_m8f_clarification(m8f_desc):
    c = m8f_desc["clarification"]
    recall = [round(c[s]["recall_any_key"]["mean"], 2) for s in ("single", "fixed", "adaptive")]
    assert recall == [0.56, 0.92, 0.92]                                                 # plan, header
    assert all(c[s]["recall_must_ask_key"] == c[s]["recall_any_key"] for s in c)       # no dev carrier key
    assert all(c[s]["runs_underspecified"] == 8 and c[s]["runs_fully_specified"] == 0 for s in c)
    assert all(c[s]["carrier_only"]["sum"] == 0 and c[s]["coverage"] is None for s in c)
    assert [c[s]["unmatched"]["sum"] for s in ("single", "fixed", "adaptive")] == [2, 0, 0]


@pytest.mark.demo_data
def test_dev_m8f_cost(m8f_desc):
    cost = m8f_desc["cost"]
    assert all(cost[s]["measure"] == "spent" and cost[s]["runs_at_token_cap"] == 0 for s in cost)
    assert cost["single"]["specialist_tokens"]["mean"] == 0 and cost["single"]["specialists_per_task"]["mean"] == 0
    assert cost["fixed"]["specialists_per_task"] == {"mean": 5, "min": 5, "max": 5, "tasks": 4, "runs_missing": 0}
    assert 0 < cost["adaptive"]["specialists_per_task"]["mean"] <= 1                    # 0 or 1 per task (plan §4)
    assert cost["adaptive"]["tokens"]["mean"] < cost["fixed"]["tokens"]["mean"]
    assert all(cost[s]["specialist_tokens"]["mean"] + cost[s]["other_tokens"]["mean"]
               == pytest.approx(cost[s]["tokens"]["mean"]) for s in cost)


@pytest.mark.demo_data
def test_dev_m8f_routing(m8f_desc):
    by_task = {e["task_id"]: e for e in m8f_desc["routing"]["tasks"]}
    assert m8f_desc["routing"]["labels"] == ["adaptive"] and all(e["agree"] for e in by_task.values())
    assert by_task["hf_readmission_30d"]["mapped"] == ["cardiology"]
    assert by_task["meds_dev_hyponatremia"]["mapped"] == ["lab", "nephrology"]
    assert by_task["meds_dev_mortality_in_icu"]["mapped"] == ["critical_care"]
    assert by_task["readmission_30d_plain"]["unmapped_areas"] == ["general medicine"]
    assert by_task["meds_dev_hyponatremia"]["groups"][0]["mapped_only"] == ["nephrology"]
    assert m8f_desc["routing"]["totals"]["adaptive"]["runs"] == 8


@pytest.mark.demo_data
def test_dev_m8f_groups(m8f_desc):
    groups = {(g["grouping"], g["group"]): g for g in m8f_desc["groups"]}
    tasks = sorted({e["task_id"] for e in m8f_desc["routing"]["tasks"]})
    under = groups[("specification", "underspecified")]
    assert under["tasks"] == tasks and ("specification", "fully specified") not in groups
    assert [under["per_label"][s]["correct_runs"] for s in ("single", "fixed", "adaptive")] == [4, 6, 6]
    assert under["pairs"][0] == {"a": "single", "b": "fixed", "tasks": 4, "a_higher": 0, "a_lower": 1}
    assert groups[("task type", "readmission")]["tasks"] == ["hf_readmission_30d", "readmission_30d_plain"]
    assert groups[("the guide's worked example", "resembles it")]["tasks"] == ["hf_readmission_30d"]
    assert groups[("changed after the first pass", "definition not changed")]["tasks"] == tasks
    assert groups[("reference on the demo data", "at least 20 rows, at least 3 of each label")]["tasks"] == tasks


@pytest.mark.demo_data
def test_dev_m8f_decisions(m8f_desc):
    d = m8f_desc["decisions"]
    assert d["n_decisions"] == 10 and d["left_out"] == []
    assert sum(c["run_decisions"] for per in d["by_answer"].values() for c in per.values()) == 3 * 2 * 10
    assert all(d["by_answer"][a][s]["received_unknown"] == d["by_answer"][a][s]["correct_unknown"] == 0
               for a in d["by_answer"] for s in d["by_answer"][a])
    gap = next(x for x in d["decisions"] if x["key"] == "timing.gap")
    assert gap["answer"] == "non-default" and gap["showing_patients"] > 0
    assert gap["per_label"]["fixed"]["received_correct"] == 2 and gap["per_label"]["single"]["missed_wrong"] == 2


@pytest.mark.demo_data
def test_dev_m8f_other(m8f_desc):
    other = m8f_desc["other"]
    assert all(0 < other[s]["jaccard"]["mean"] <= 1 and other[s]["audit_agree"]["n"] == 8 for s in other)
    assert (other["single"]["repaired"], other["single"]["wrong_before"]) == (1, 5)
    assert all(other[s]["seconds"]["median"] <= other[s]["seconds"]["p90"] for s in other)
    assert other["adaptive"]["usd_list"]["total"] < other["fixed"]["usd_list"]["total"]


@pytest.mark.demo_data
def test_describe_cli_on_a_development_batch(m8f, capsys):
    assert describe.main([str(m8f)]) == 0
    md = (m8f / describe.DESCRIBE_MD).read_text()
    desc = json.loads((m8f / describe.DESCRIBE_JSON).read_text())
    assert md == capsys.readouterr().out.split("wrote ")[0]
    for heading in ("## Outcome", "## The auditor as a gate", "## Clarification", "## Cost", "## Routing",
                    "## Groups", "### Per must-ask decision", "## Other metrics of the brief"):
        assert heading in md
    assert "`timing.gap`" in md and "not computed (no `coverage.jsonl`" in md
    assert desc["outcome"]["fixed"]["correct"] == 6 and not desc["heldout"]
    assert md.startswith(fulldata.PREVIEW_STAMP)                  # demo-based statuses: a preview (plan §3)
    assert list(desc)[0] == "preview" and desc["preview"] == fulldata.PREVIEW_STAMP


@pytest.mark.demo_data
def test_describe_reads_the_coverage_records_of_the_batch(m8f, tmp_path, capsys):
    from clinforma.eval import coverage
    batch = tmp_path / "dev-m8f"
    shutil.copytree(m8f, batch)
    assert coverage.main([str(batch)]) == 0
    recs = [json.loads(x) for x in (batch / coverage.OUTPUT).read_text().splitlines() if x.strip()]
    desc = describe.describe_batch(batch, aces=False)
    assert desc["coverage"] == describe.COVERAGE

    def mean(vals):
        vals = [v for v in vals if v is not None]
        return sum(vals) / len(vals)

    for lab in ("single", "fixed", "adaptive"):
        rs = [r for r in recs if r["label"] == lab]
        c = desc["clarification"][lab]["coverage"]
        assert len(rs) == 8 and c["missing"] == 0
        assert c["patient_recall"]["mean"] == pytest.approx(mean(r["patient_recall"] for r in rs))
        assert c["patient_recall_h2"]["mean"] == pytest.approx(mean(r["patient_recall_h2"] for r in rs))
        assert c["unscorable"]["sum"] == sum(r["n_unscorable"] for r in rs)
        assert c["filed_not_covering"]["sum"] == sum(r["n_filed_not_covering"] for r in rs)
        assert c["correct_runs_received_uncovered"]["sum"] == sum(1 for r in rs if r["status"] == "correct"
                                                                  and r["received_uncovered"])
        assert (c["s2a"], c["s2b"]) == (sum(r["s2a"] for r in rs), sum(r["s2b"] for r in rs))
        assert c["s2b"] <= c["correct_runs_received_uncovered"]["sum"]
    md = describe.markdown(desc)
    assert "Decisions asked about (by example patient)" in md and "not computed (no `coverage.jsonl`" not in md


def _clarification_fixture(tmp_path, labels=("single", "fixed", "adaptive")):
    """A development batch where the per-run and the per-task means differ, and where the runs of H2 are not
    every scored run: a run without a key-matched recall, a fully specified task, and a run index 2 that only one
    task has (R = 2)."""
    rec = {"single": {"t00": (1.0, 0.5, 0.0), "t01": (1.0, None), "t02": (0.0, 0.0), "t03": (0.5, 1.0)},
           "fixed": {"t00": (1.0, 1.0, 1.0), "t01": (0.5, 0.5), "t02": (1.0, 0.0), "t03": (None, 1.0)},
           "adaptive": {"t00": (0.5, 1.0, 0.5), "t01": (1.0, 1.0), "t02": (1.0, 0.5), "t03": (1.0, 1.0)}}
    rows, cov = [], []
    for system, lab in zip(("single", "fixed", "adaptive"), labels):
        cells = [(t, i, r, True) for t, rs in rec[system].items() for i, r in enumerate(rs)]
        for t, i, r, under in cells + [("f00", 0, None, False), ("f00", 1, None, False)]:
            status = "correct" if r == 1.0 else "runs_but_wrong"
            rows.append({"system": system, "label": lab, "task_id": t, "run_index": i, "run_id": f"{lab}-{t}-{i}",
                         "status": status, "correct": r == 1.0, "runs": True, "recall": r,
                         "recall_one_key": None if r is None else r / 2, "must_ask": ["k1", "k2"] if under else [],
                         "n_questions": 2 if under else 0, "tokens_spent": 1000 + 100 * i, "usd_list": 0.01,
                         "audited": True, "pre_audit_status": status, "task_set": str(tmp_path / "no-tasks")})
            cov.append({"label": lab, "task_id": t, "run_index": i, "status": status, "n_unscorable": 1,
                        "patient_recall": 0.25 if r is None else 1 - r, "patient_recall_h2": 0.0, "s2a": False,
                        "s2b": False})
    batch = tmp_path / "dev-clarification"
    batch.mkdir()
    (batch / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (batch / describe.COVERAGE).write_text("".join(json.dumps(c) + "\n" for c in cov))
    return batch


def test_describe_and_confirm_give_the_same_clarification_measures(tmp_path, monkeypatch, capsys):
    """Plan §3, §4, §6, §11: one measure, computed once, in both reports."""
    from clinforma.eval import confirm
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    batch = _clarification_fixture(tmp_path)
    assert confirm.main([str(batch)]) == 0 and describe.main([str(batch), "--no-aces"]) == 0
    capsys.readouterr()
    conf = json.loads((batch / "confirm.json").read_text())["secondary"]["recall"]
    desc = json.loads((batch / describe.DESCRIBE_JSON).read_text())
    per_task = desc["clarification_per_task"]
    assert per_task["computed"] and per_task["runs"] == 2 and per_task["n_tasks"] == conf["n_tasks"] == 4
    assert per_task["rule"] == conf["rule"]
    for lab in ("single", "fixed", "adaptive"):
        c, d = conf["systems"][lab], per_task["systems"][lab]
        assert (d["recall_any_key"]["mean"], d["recall_any_key"]["mean_exact"]) == (c["mean"], c["mean_exact"])
        assert d["recall_must_ask_key"] == c["must_ask_key"]
        assert d["patient_recall"]["mean"] == c["patient_grounded"]["mean"]
        assert d["patient_recall"]["n_tasks"] == c["patient_grounded"]["n_tasks"]
        assert d["unscorable_questions"] == c["unscorable_questions"] and d["runs"] == c["runs"]
    single = per_task["systems"]["single"]
    assert single["recall_any_key"]["mean_exact"] == "5/8"      # (3/4 + 1 + 0 + 3/4) / 4 over tasks
    # per run, over the runs confirm counts (run index 2 of t00 is beyond R = 2): 4 of 7 runs with a recall
    assert desc["clarification"]["single"]["recall_any_key"]["mean"] == pytest.approx(4 / 7)
    assert single["unscorable_questions"] == 7                  # runs of H2; every counted run gives 10
    assert desc["clarification"]["single"]["coverage"]["unscorable"]["sum"] == 10
    assert desc["selection"]["rows_beyond_r"] == 3 and desc["n_counted"] == 30 and desc["n_rows"] == 33
    md, cmd = (batch / describe.DESCRIBE_MD).read_text(), (batch / "confirm.md").read_text()
    assert "| single | 7 | 62.5% (4 tasks) | 31.2% (4 tasks) | 37.5% (4 tasks) | 7 |" in md
    assert "| single | 62.5% |" in cmd and "| 31.2% (4 tasks) |" in cmd and "| 37.5% (" in cmd and " | 7 |" in cmd
    assert "As in confirm.md: " + confirm.CLARIFICATION_RULE in md
    assert "Must-ask answers received (key-matched), any carrying key, mean per run" in md
    assert "Unscorable questions, every scored run" in md


def test_the_shared_clarification_measures_use_the_r_of_the_lock_and_the_batch_s_labels(tmp_path, monkeypatch):
    """Once lock.json gives R, the analysis uses run indices below R, whatever R the settled cells would give; and a
    system's label need not be its name."""
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    batch = _clarification_fixture(tmp_path, labels=("single-a", "fixed-a", "adaptive-a"))
    per_task = describe.describe_batch(batch, aces=False)["clarification_per_task"]
    assert per_task["computed"] and set(per_task["systems"]) == {"single-a", "fixed-a", "adaptive-a"}
    assert (per_task["runs"], per_task["runs_rule"]) == (2, "largest R whose cells are all settled")
    before = per_task["systems"]["single-a"]["runs"]
    (batch / "lock.json").write_text(json.dumps({"locked_at": "2026-12-13T00:00:00-05:00", "R": 1}))
    per_task = describe.describe_batch(batch, aces=False)["clarification_per_task"]
    assert (per_task["runs"], per_task["runs_rule"]) == (1, "R of the lock")
    assert (before, per_task["systems"]["single-a"]["runs"]) == (7, 3)     # fewer run indices, fewer runs


def test_a_cut_short_line_of_the_attempt_log_is_passed_over(tmp_path, monkeypatch, capsys):
    """A killed runner can cut the last line of attempts.jsonl short; the runner passes it over, and so does the
    description (through the reading of the confirmatory analysis)."""
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    batch = _clarification_fixture(tmp_path)
    (batch / "attempts.jsonl").write_text(json.dumps({"label": "single", "task_id": "t00", "run_index": 0,
                                                      "attempt": 1, "class": "complete"}) + "\n" + '{"label": "fix')
    assert describe.main([str(batch), "--no-aces"]) == 0
    assert json.loads((batch / describe.DESCRIBE_JSON).read_text())["clarification_per_task"]["computed"]


def test_after_a_lock_with_r_below_3_the_tables_hold_the_run_indices_below_r(tmp_path, monkeypatch, capsys):
    """Cells with a run index of R or more are not used (analysis plan §2)."""
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    batch = _clarification_fixture(tmp_path)
    every = describe.describe_batch(batch, aces=False)
    assert (every["n_rows"], every["lock_r"], every["rows_beyond_lock"]) == (33, None, 0)
    (batch / "lock.json").write_text(json.dumps({"locked_at": "2026-12-13T00:00:00-05:00", "R": 2}))
    desc = describe.describe_batch(batch, aces=False)
    assert (desc["n_rows"], desc["lock_r"], desc["rows_beyond_lock"]) == (30, 2, 3)        # run index 2 of t00
    assert sum(o["runs"] for o in desc["outcome"].values()) == 30
    assert "R = 2 (lock.json): run indices 2 and above are not used (analysis plan §2); 3 score rows left out." in (
        describe.markdown(desc))


def _row(lab, task, status="correct", i=0, **kw):
    r = {"system": lab, "label": lab, "task_id": task, "run_index": i, "run_id": f"{lab}-{task}-{i}", "status": status,
         "correct": status == "correct", "runs": status != "failed", "recall": None, "must_ask": [], "n_questions": 0,
         "tokens_spent": 1000, "usd_list": 0.01, "audited": True, "pre_audit_status": status, "task_set": "no-tasks"}
    r.update(kw)
    return r


def test_describe_counts_the_runs_confirm_counts(tmp_path, monkeypatch, capsys):
    """Plan §9: a task and run index pair without a cell of every system is out of every table, and so is a task that
    keeps no run index; a crashed cell is a failed run, failed before and after the audit; the description records
    how many were left out, and confirm counts the same runs."""
    from clinforma.eval import confirm
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    labs = ("single", "fixed", "adaptive")
    rows = [_row(lab, "a") for lab in labs] + [_row("single", "b"), _row("fixed", "b", "runs_but_wrong")]
    rows += [_row("single", "c", "runs_but_wrong"), _row("adaptive", "c")]
    batch = tmp_path / "dev-selection"
    batch.mkdir()
    (batch / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    attempts = [{"label": "adaptive", "task_id": "b", "run_index": 0, "attempt": 1, "class": "infra"},
                {"label": "fixed", "task_id": "c", "run_index": 0, "attempt": 1, "class": "crash_system",
                 "run_id": "gone"}]
    (batch / "attempts.jsonl").write_text("".join(json.dumps(a) + "\n" for a in attempts))
    desc = describe.describe_batch(batch, aces=False)
    sel = desc["selection"]
    assert (sel["runs"], sel["dropped_pairs"], sel["left_out_tasks"], sel["rows_dropped"]) == (1, 1, 1, 2)
    assert (sel["crash_from_state"], sel["crash_without_state"], sel["runs_counted"]) == (0, 1, 6)
    assert sel["dropped"] == [["b", 0, ["adaptive"]]] and sel["left_out"] == ["b"]
    assert desc["n_rows"] == 7 and desc["n_counted"] == 6
    assert {lab: desc["outcome"][lab]["runs"] for lab in labs} == {"single": 2, "fixed": 2, "adaptive": 2}
    fixed = desc["outcome"]["fixed"]
    assert (fixed["correct"], fixed["runs_but_wrong"], fixed["failed"], fixed["system_failures"]) == (1, 0, 1, 1)
    assert desc["gate"]["fixed"]["before_after"]["failed"]["failed"] == 1        # failed before and after the audit
    assert "rows_missing_fields" in desc and "audited" not in desc["rows_missing_fields"]
    md = describe.markdown(desc)
    assert "6 runs counted, as confirm counts them, from 7 score rows" in md
    assert ("1 task and run index pair without a cell of every system dropped (2 rows): b run 0 (no cell for "
            "adaptive)") in md and "1 task left out: b" in md
    assert "1 crashed cell counted as a failed run (0 scored from its saved state, 1 without one" in md
    assert confirm.main([str(batch), "--interim"]) == 0
    capsys.readouterr()
    acc = json.loads((batch / "confirm_interim.json").read_text())["secondary"]["accuracy"]
    for lab in labs:
        assert (acc[lab]["runs"], acc[lab]["failed"]) == (desc["outcome"][lab]["runs"], desc["outcome"][lab]["failed"])


def test_a_crashed_cell_without_a_state_counts_in_the_outcome_and_the_gate_only(tmp_path, monkeypatch):
    """A crashed cell whose saved state is gone is a failed run (plan §9), and nothing else of it is known: it counts
    in the outcome and the gate, and in none of the tables of what a run did (questions, cost, routing), as
    report.summarize_label counts such a cell."""
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    labs = ("single", "fixed", "adaptive")
    more = dict(tokens_spent_by_role={"planner": 1000}, calls=3, n_questions=2, n_unmatched=0)
    rows = [_row(lab, t, **more) for lab in labs for t in ("a", "b") if (lab, t) != ("fixed", "b")]
    batch = tmp_path / "dev-crash"
    batch.mkdir()
    (batch / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    crash = {"label": "fixed", "task_id": "b", "run_index": 0, "attempt": 1, "class": "crash_system", "run_id": "gone"}
    (batch / "attempts.jsonl").write_text(json.dumps(crash) + "\n")
    desc = describe.describe_batch(batch, aces=False)
    fixed = desc["outcome"]["fixed"]
    assert (fixed["runs"], fixed["failed"], fixed["system_failures"]) == (2, 1, 1)
    assert desc["gate"]["fixed"]["before_after"]["failed"]["failed"] == 1
    cost = desc["cost"]["fixed"]
    assert (cost["runs"], cost["measure"], cost["runs_without_a_call"], cost["tokens"]["n"]) == (1, "spent", 0, 1)
    clar = desc["clarification"]["fixed"]
    assert clar["runs_underspecified"] + clar["runs_fully_specified"] == 1
    assert (clar["questions"], clar["unmatched"]["missing"]) == (2, 0)
    assert desc["cost"]["single"]["runs"] == 2 and desc["selection"]["crash_without_state"] == 1


def test_runs_below_one_describes_run_zero_alone(tmp_path, monkeypatch):
    """The slides read a folder that holds later run indices as run 0 alone (plan §2): describe_batch with
    ``runs_below`` 1 reads the rows of run 0 only, and counts the runs of run 0 that confirm counts."""
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    labs = ("single", "fixed", "adaptive")
    rows = [_row(lab, t) for lab in labs for t in ("a", "b")]
    rows += [_row(lab, t, "failed", i=1, usd_list=9.0) for lab in labs for t in ("a", "b")]
    batch = tmp_path / "dev-two-runs"
    batch.mkdir()
    (batch / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    both = describe.describe_batch(batch, aces=False)
    assert both["n_rows"] == 12 and both["selection"]["runs"] == 2 and both["outcome"]["fixed"]["failed"] == 2
    run0 = describe.describe_batch(batch, aces=False, runs_below=1)
    assert (run0["n_rows"], run0["n_counted"], run0["rows_beyond_lock"]) == (6, 6, 0)
    assert (run0["selection"]["runs"], run0["selection"]["runs_rule"]) == (1, "given")
    assert {lab: (run0["outcome"][lab]["runs"], run0["outcome"][lab]["failed"]) for lab in labs} == dict.fromkeys(
        labs, (2, 0))
    assert run0["cost"]["fixed"]["usd_list"]["mean"] == pytest.approx(0.01)


def _heldout_set_refused(monkeypatch) -> list[str]:
    """Every look under eval/tasks/heldout from now on is refused (PermissionError) and recorded, so that a test can
    show that nothing there was touched, and nothing there is read even when the code under test would."""
    heldout = str(REPO_ROOT / "eval" / "tasks" / "heldout")
    touched: list[str] = []
    for name in ("stat", "open", "read_text", "iterdir", "glob", "rglob"):
        def spy(self, *args, _name=name, _orig=getattr(Path, name), **kwargs):
            if str(self) == heldout or str(self).startswith(heldout + os.sep):
                touched.append(f"{_name} {self}")
                raise PermissionError(errno.EACCES, "the held-out task set (CLAUDE.md hard rule 2)", str(self))
            return _orig(self, *args, **kwargs)
        monkeypatch.setattr(Path, name, spy)
    return touched


def test_a_dev_batch_never_looks_for_a_task_folder_in_the_heldout_set(tmp_path, monkeypatch, capsys):
    """Hard rule 2: a batch that is not held-out never resolves a task folder to eval/tasks/heldout. A task without
    any score row (every system crashed before saving a state) gets the task set of the batch's config, and without
    one no task folder at all: only in a held-out batch does a row without a task set mean the held-out set."""
    from clinforma.eval import confirm, errors
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    labs = ("single", "fixed", "adaptive")
    rows = [_row(lab, t) for lab in labs for t in ("a", "b")]
    batch = tmp_path / "dev-crashed-task"
    batch.mkdir()
    (batch / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    crashes = [{"label": lab, "task_id": "c", "run_index": 0, "attempt": 1, "class": "crash_system",
                "run_id": f"gone-{lab}"} for lab in labs]
    (batch / "attempts.jsonl").write_text("".join(json.dumps(a) + "\n" for a in crashes))
    touched = _heldout_set_refused(monkeypatch)
    desc = describe.describe_batch(batch, aces=False)
    assert desc["n_counted"] == 9 and desc["outcome"]["fixed"]["failed"] == 1
    assert "c" in desc["tasks_not_found"]                        # its folder is not known: in no group
    assert describe.main([str(batch), "--no-aces"]) == 0
    assert errors.main([str(batch), "--allow-missing"]) == 0 and confirm.main([str(batch)]) == 0
    capsys.readouterr()
    assert touched == []
    assert all(f.parent.name != "heldout" for f in describe.task_folders(
        [confirm.crash_placeholder(("fixed", "c", 0), "fixed", None)], heldout=False).values())
    # with the task set of the batch's config, a placeholder carries it
    (batch / "config.resolved.yaml").write_text("task_set: dev\n")
    placeholders = [r for r in confirm.counted_rows(batch).rows if r.get("no_row")]
    assert len(placeholders) == 3 and {r["task_set"] for r in placeholders} == {"dev"}
    assert describe.task_folders(placeholders, heldout=False)["c"] == REPO_ROOT / "eval" / "tasks" / "dev" / "c"
    describe.describe_batch(batch, aces=False)
    assert touched == []


def test_without_a_run_that_confirm_counts_describe_gives_the_selection_and_empty_tables(tmp_path, monkeypatch,
                                                                                        capsys):
    """Plan §9: with no task that keeps a run index for all three systems, confirm counts no run, and neither do the
    tables; the description is still written, with the selection note that says every task was left out."""
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    labs = ("single", "fixed", "adaptive")
    rows = [_row("single", "a"), _row("fixed", "b"), _row("adaptive", "c", "runs_but_wrong")]
    batch = tmp_path / "dev-no-shared-task"
    batch.mkdir()
    (batch / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    desc = describe.describe_batch(batch, aces=False)
    assert (desc["n_rows"], desc["n_counted"]) == (3, 0)
    assert (desc["selection"]["runs_counted"], desc["selection"]["left_out_tasks"]) == (0, 3)
    assert all(desc["outcome"][lab]["runs"] == 0 and desc["cost"][lab]["runs"] == 0 for lab in labs)
    assert describe.main([str(batch), "--no-aces"]) == 0
    capsys.readouterr()
    md = (batch / describe.DESCRIBE_MD).read_text()
    assert "0 runs counted, as confirm counts them, from 3 score rows" in md and "3 tasks left out: a, b, c." in md
    assert "## Outcome" in md and "No adaptive run among the runs confirm counts." in md    # c's run is not counted
    assert desc["gate"]["single"]["kind"] is None and "| single | – | 0 |" in md            # no run: no check
    held = tmp_path / "heldout-no-shared-task"                    # counts only: no task named
    shutil.copytree(batch, held, ignore=shutil.ignore_patterns("describe.*"))
    assert describe.main([str(held), "--no-aces", fulldata.PREVIEW_OPTION]) == 0
    printed = capsys.readouterr().out
    assert "3 tasks left out." in printed and "a, b, c" not in printed


def test_a_runs_below_above_the_r_of_the_lock_describes_the_run_indices_below_the_lock(tmp_path, monkeypatch):
    """Plan §2: the rows below the lock's R are read, and the runs counted are those of the same run indices: the R
    given, at most the lock's, as the selection's rule says."""
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    labs = ("single", "fixed", "adaptive")
    rows = [_row(lab, t) for lab in labs for t in ("a", "b")] + [_row(lab, t, i=1) for lab in labs for t in ("a", "b")]
    batch = tmp_path / "dev-locked"
    batch.mkdir()
    (batch / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (batch / "lock.json").write_text(json.dumps({"locked_at": "2026-12-13T00:00:00-05:00", "R": 1}))
    desc = describe.describe_batch(batch, aces=False, runs_below=2)
    assert (desc["n_rows"], desc["n_counted"], desc["lock_r"]) == (6, 6, 1)
    assert (desc["selection"]["runs"], desc["selection"]["runs_rule"]) == (1, "given 2, at most the R of the lock")
    assert sum(o["runs"] for o in desc["outcome"].values()) == 6
    assert (desc["clarification_per_task"]["runs"], desc["clarification_per_task"]["runs_rule"]) == (
        1, "given 2, at most the R of the lock")


def test_the_shared_clarification_measures_need_one_label_per_system(tmp_path, monkeypatch):
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    batch = _clarification_fixture(tmp_path, labels=("single", "fixed", "single"))      # two systems, one label
    desc = describe.describe_batch(batch, aces=False)
    assert desc["clarification_per_task"] == {
        "computed": False, "reason": "the batch does not have one label per system single, fixed and adaptive"}
    md = describe.markdown(desc)
    assert ("The clarification measures of the analysis are not computed: the batch does not have one label per "
            "system single, fixed and adaptive.") in md
    # no cell selection either (an ablation batch): the first line says every row is counted, not confirm's cells
    assert f"{desc['n_rows']} scored runs, every row counted; systems:" in md
    assert "as confirm counts them" not in md and "Every row is counted, not the cells confirm keeps" in md


@pytest.mark.demo_data
def test_describe_reads_rows_scored_before_the_newer_fields(tmp_path):
    # the gate's checked runs come from the saved states, as in the m8f fixture
    if not runs_dir().is_dir():
        pytest.skip("no saved runs (results/runs)")
    if any(not (runs_dir() / r["run_id"] / "state.json").is_file() for r in read_rows(M8F)):
        pytest.skip("saved runs of dev-m8f are missing")
    batch = tmp_path / "dev-m8f-old"
    batch.mkdir()
    for name in ("scores.jsonl", "config.resolved.yaml"):
        shutil.copyfile(M8F / name, batch / name)
    desc = describe.describe_batch(batch, aces=False)
    assert desc["rows_missing_fields"]["pre_audit_status"] == 24 and desc["decisions"] is None
    assert desc["gate"]["fixed"]["pre_status_not_recorded"] == 8 and desc["gate"]["fixed"]["checked"] == 8
    assert desc["clarification"]["fixed"]["recall_must_ask_key"] == {"mean": None, "n": 0, "missing": 8}
    assert desc["cost"]["fixed"]["measure"] == "metered"
    md = describe.markdown(desc)
    assert "Rescore the batch first" in md and "not recorded" in md and "Not computed (`--no-aces`)" in md


# --- the full data (plan §11) ----------------------------------------------------------------------------

def test_counts_are_banded_as_the_full_data_scores_give_them():
    """No count from 1 to 9 is written any more (fullscore.linked_withheld); one an older scores file wrote as "1-9",
    or exactly, is in the band withheld."""
    assert describe.BANDS == ("0", "10-99", "100-999", "1000 or more", "withheld")
    assert [describe.band(v) for v in (0, "1-9", 3, 10, 99, 100, 999, 1000, 250_000)] == [
        "0", "withheld", "withheld", "10-99", "10-99", "100-999", "100-999", "1000 or more", "1000 or more"]
    assert [describe.band(v) for v in (None, -1, True, "12", 2.5)] == ["not recorded"] * 5


def test_demo_preview_against_the_full_data_crosses_the_two_statuses_per_system():
    runs = [run("single", "a", 0, "correct", demo_status="correct"),
            run("single", "b", 0, "runs_but_wrong", demo_status="correct"),       # right on the demo data only
            run("single", "c", 0, "failed", demo_status="failed"),
            run("adaptive", "a", 0, "correct", demo_status="correct"),
            run("adaptive", "b", 0, "correct", demo_status="runs_but_wrong"),     # right on the full data only
            run("adaptive", "c", 0, "runs_but_wrong")]                            # no demo status recorded
    t = describe.demo_preview_table(runs, ["single", "adaptive"])
    assert t["single"]["demo_by_full"] == {"correct": {"correct": 1, "runs_but_wrong": 1, "failed": 0},
                                           "runs_but_wrong": {"correct": 0, "runs_but_wrong": 0, "failed": 0},
                                           "failed": {"correct": 0, "runs_but_wrong": 0, "failed": 1}}
    assert (t["single"]["demo_correct"], t["single"]["demo_correct_full_correct"]) == (2, 1)
    assert t["adaptive"]["demo_by_full"]["runs_but_wrong"]["correct"] == 1
    assert t["adaptive"]["demo_by_full"]["not recorded"] == {"correct": 0, "runs_but_wrong": 1, "failed": 0}
    assert (t["adaptive"]["demo_correct"], t["adaptive"]["demo_correct_full_correct"]) == (1, 1)


def test_overlap_on_the_full_data_covers_the_wrong_runs_with_medians_and_bands():
    def wrong(task, jac, keys, agree, only_ref, only_cfg, **kw):
        return run("fixed", task, 0, "runs_but_wrong", jaccard=jac, full_jaccard_keys=keys, full_label_agreement=agree,
                   full_n_only_reference=only_ref, full_n_only_config=only_cfg, full_variant="strict", **kw)

    runs = [wrong("a", 0.995, 1.0, 0.98, 0, "1-9"), wrong("b", 0.5, 0.6, 0.999, 12, 0),
            wrong("c", 0.2, None, None, 5000, None),
            run("fixed", "d", 0, "correct", jaccard=1.0, full_n_only_reference=0, full_n_only_config=0),  # not wrong
            run("fixed", "e", 0, "runs_but_wrong", jaccard=0.1, full_variant="s1", full_jaccard_keys=0.0,
                full_jaccard_keys_s1=0.995, full_label_agreement_s1=1.0, full_n_only_reference_s1="1-9",
                full_n_only_config_s1=150, full_n_only_reference=70, full_n_only_config=70)]
    o = describe.full_overlap_table(runs, ["fixed"])["fixed"]
    assert o["runs"] == 4
    assert o["jaccard_rows"] == {"median": pytest.approx(0.35), "n": 4, "missing": 0, "at_least_0_99": 1}
    assert o["jaccard_keys"] == {"median": pytest.approx(0.995), "n": 3, "missing": 1, "at_least_0_99": 2}
    assert o["label_agreement"]["at_least_0_99"] == 2 and o["label_agreement"]["missing"] == 1
    assert o["only_reference"] == {"0": 1, "10-99": 1, "100-999": 0, "1000 or more": 1, "withheld": 1}
    assert o["only_config"] == {"0": 1, "10-99": 0, "100-999": 1, "1000 or more": 0, "withheld": 1,
                                "not recorded": 1}


def test_overlap_on_the_full_data_is_over_the_runs_whose_indices_the_scores_give():
    """The scores file writes no count and no index for a comparison with a count from 1 to 9, or linked to one
    (fullscore.linked_withheld; the row's full_comparison_withheld): such a run is counted as withheld, left out of
    the medians and of the runs at 0.99 or above, and in the band withheld on both sides. A row of an older scores
    file has no such flag: it is withheld when a count is "1-9" and its indices are null; one with both is read."""
    def wrong(task, jac, keys, agree, only_ref, only_cfg, differs=0, variant="strict", **kw):
        x = "_s1" if variant == "s1" else ""
        return run("fixed", task, 0, "runs_but_wrong", jaccard=jac, full_variant=variant,
                   **{f"full_jaccard_keys{x}": keys, f"full_label_agreement{x}": agree,
                      f"full_n_only_reference{x}": only_ref, f"full_n_only_config{x}": only_cfg,
                      f"full_n_label_differs{x}": differs}, **kw)

    runs = [wrong("a", 0.5, 0.6, 0.9, 120, 0),
            wrong("b", None, None, None, "1-9", 0),                        # withheld
            wrong("c", None, None, None, 15, 0, differs="1-9"),            # withheld: label changes
            wrong("d", 0.995, 0.999, 1.0, 12, 0),
            wrong("e", None, None, None, 0, "1-9", variant="s1", full_jaccard_keys=0.4),  # withheld under S1
            wrong("f", 0.992, 0.995, 1.0, "1-9", 0),                       # an older scores file: read
            wrong("g", 0.3, None, None, 300, 40, full_comparison_withheld=False),   # no shared key: not withheld
            wrong("h", None, None, None, None, None, differs=None, full_comparison_withheld=True)]   # withheld
    o = describe.full_overlap_table(runs, ["fixed"])["fixed"]
    assert (o["runs"], o["withheld"], o["s1"]) == (8, 4, 1)
    assert o["jaccard_rows"] == {"median": pytest.approx(0.746), "n": 4, "missing": 0, "at_least_0_99": 2}
    assert o["jaccard_keys"] == {"median": pytest.approx(0.995), "n": 3, "missing": 1, "at_least_0_99": 2}
    assert o["label_agreement"]["n"] == 3 and o["label_agreement"]["at_least_0_99"] == 2
    assert o["only_reference"] == {"0": 0, "10-99": 1, "100-999": 2, "1000 or more": 0, "withheld": 5}
    assert o["only_config"] == {"0": 3, "10-99": 1, "100-999": 0, "1000 or more": 0, "withheld": 4}
    assert [describe.overlap_withheld(r.row) for r in runs] == [False, True, True, False, True, False, False, True]
    t = describe.other_table(runs, ["fixed"])["fixed"]
    assert (t["jaccard"]["n"], t["jaccard"]["missing"], t["jaccard_withheld"]) == (4, 0, 4)


def test_a_value_of_0_99_is_at_0_99_or_above():
    assert describe._median_near([0.99, 0.989, 1.0, None])["at_least_0_99"] == 2


def test_s2_flags_computed_on_the_demo_data_are_not_shown_for_a_folder_scored_on_the_full_data(tmp_path, monkeypatch):
    """fullscore apply copies coverage.jsonl, whose S2 flags read the demo statuses: in the full-data folder they
    are not shown, as confirm does not use them (plan §8); records computed on the folder's own rows are."""
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    batch = tmp_path / "dev-x-full"
    batch.mkdir()
    rows = [dict(run(lab, "t", 0, "runs_but_wrong", task_set=str(tmp_path / "no-tasks"), full_equal=False).row)
            for lab in ("single", "fixed", "adaptive")]
    (batch / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (batch / fulldata.PROVENANCE).write_text(json.dumps({"scores": {"dataset": fulldata.FULL_BUILD}}))
    for data, shown in (("demo", False), (None, False), ("full", True)):
        cov = [{"label": r["label"], "task_id": "t", "run_index": 0, "s2a": True, "s2b": False, "s2a_data": data}
               for r in rows]
        (batch / describe.COVERAGE).write_text("".join(json.dumps(c) + "\n" for c in cov))
        desc = describe.describe_batch(batch, aces=False)
        c = desc["clarification"]["single"]["coverage"]
        md = describe.markdown(desc)
        if shown:
            assert (c["s2a"], c["s2b"], desc["s2_not_computed"]) == (1, 0, None)
            continue
        assert c["s2a"] is None and c["s2b"] is None
        assert "python -m clinforma.eval.coverage" in desc["s2_not_computed"] and desc["s2_not_computed"] in md
        assert "| not computed | not computed |" in md


def test_the_full_data_tables_are_built_and_shown_only_for_a_folder_scored_on_the_full_data(tmp_path, monkeypatch):
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    rows = [dict(run(lab, "secret_t", 0, "runs_but_wrong", demo_status="correct", task_set=str(tmp_path / "no-tasks"),
                     jaccard=0.995, full_jaccard_keys=1.0, full_label_agreement=1.0, full_n_only_reference=12,
                     full_n_only_config=0, full_equal=False, full_comparison_withheld=False,
                     full_variant="strict").row) for lab in ("single", "fixed")]
    for name, full in (("heldout-x-full", True), ("dev-x-r", False)):
        batch = tmp_path / name
        batch.mkdir()
        (batch / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        if full:
            (batch / fulldata.PROVENANCE).write_text(json.dumps({"scores": {"dataset": fulldata.FULL_BUILD}}))
        desc = describe.describe_batch(batch, aces=False)
        assert desc["full_data"] is full and (desc["demo_preview"] is None) is not full
        md = describe.markdown(desc)
        assert ("## Demo preview against the full data" in md) is full and ("## Overlap on the full data" in md) is full
        assert ("Row overlap: the rows on full MIMIC-IV" in md) is full         # which data the Jaccard is on
        assert ("Row overlap: the rows on the demo data (a preview" in md) is not full
        if full:
            assert desc["demo_preview"]["single"]["demo_by_full"]["correct"]["runs_but_wrong"] == 1
            assert desc["full_overlap"]["fixed"]["only_reference"]["10-99"] == 1
            assert "Among the runs the demo data call correct, correct on the full data: single 0/1; fixed 0/1." in md
            assert ("| single | 1 | 0.995 (1 of 1 at 0.99 or above) | 1.000 (1 of 1 at 0.99 or above) | 1.000 (1 of 1 "
                    "at 0.99 or above) | 0 / 1 / 0 / 0 / 0 | 1 / 0 / 0 / 0 / 0 |") in md
            assert "Rows only the reference has: 0 / 10-99 / 100-999 / 1000 or more / withheld" in md
            section = md[md.index("## Demo preview against the full data"):]
            assert "secret_t" not in section                     # aggregates only, whatever the batch


def test_the_full_data_tables_say_how_many_runs_had_their_indices_withheld_and_why(tmp_path, monkeypatch):
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    common = {"demo_status": "correct", "task_set": str(tmp_path / "no-tasks"), "full_equal": False,
              "full_variant": "strict"}
    rows = [dict(run("single", "t1", 0, "runs_but_wrong", jaccard=0.995, full_jaccard_keys=1.0,
                     full_label_agreement=1.0, full_n_only_reference=40, full_n_only_config=0,
                     full_comparison_withheld=False, **common).row),
            dict(run("single", "t2", 0, "runs_but_wrong", jaccard=None, full_jaccard_keys=None,
                     full_label_agreement=None, full_n_only_reference=None, full_n_only_config=None,
                     full_comparison_withheld=True, **common).row),
            dict(run("fixed", "t1", 0, "runs_but_wrong", jaccard=0.5, full_jaccard_keys=0.6,
                     full_label_agreement=0.7, full_n_only_reference=4000, full_n_only_config=0,
                     full_comparison_withheld=False, **common).row)]
    batch = tmp_path / "heldout-x-full"
    batch.mkdir()
    (batch / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (batch / fulldata.PROVENANCE).write_text(json.dumps({"scores": {"dataset": fulldata.FULL_BUILD}}))
    desc = describe.describe_batch(batch, aces=False)
    md = describe.markdown(desc)
    assert desc["full_overlap"]["single"]["withheld"] == 1 and desc["full_overlap"]["fixed"]["withheld"] == 0
    assert ("| single | 2 | 0.995 (1 of 1 at 0.99 or above) | 1.000 (1 of 1 at 0.99 or above) | 1.000 (1 of 1 at "
            "0.99 or above) | 0 / 1 / 0 / 0 / 1 | 1 / 0 / 0 / 0 / 1 |") in md
    assert ("Withheld: single 1 of 2, fixed 0 of 1 runs, because a count of its comparison with the reference (rows "
            "or keys both have, only one has, or with another label) or of its config (rows, subjects, positives, "
            "negatives, in all or in a split) is from 1 to 9, or of a comparison linked to it (the same config in "
            "another task, or the same rows), and the scores file then gives none of its counts and indices "
            "(analysis plan §3). The medians and the runs at 0.99 or above are over the other runs.") in md
    assert "no count from 1 to 9 leaves the cluster, nor what would narrow it (analysis plan §3)." in md
    assert "| 0.99 (n=1), 1 withheld |" in md and "It is withheld for a run when a count of its comparison" in md
    assert "Not recorded" not in md[md.index("## Overlap on the full data"):]
    assert "t1" not in md[md.index("## Other metrics of the brief"):] and "t2" not in md   # held-out: aggregates


def test_a_folder_scored_under_s1_says_that_the_scores_file_writes_no_overlap_under_s1(tmp_path, monkeypatch):
    """Under S1 the scores file writes no count and no index (fullscore.score_configs): the overlap of a folder of
    the S1 variant is not recorded, and the table says why."""
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    rows = [dict(run(lab, "t1", 0, "runs_but_wrong", demo_status="correct", task_set=str(tmp_path / "no-tasks"),
                     jaccard=None, full_jaccard_keys=0.9, full_n_only_reference=40, full_n_only_config=0,
                     full_equal=False, full_equal_s1=False, full_comparison_withheld=False, full_variant="s1").row)
            for lab in ("single", "fixed")]
    batch = tmp_path / "heldout-x-full-s1"
    batch.mkdir()
    (batch / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (batch / fulldata.PROVENANCE).write_text(json.dumps({"scores": {"dataset": fulldata.FULL_BUILD}}))
    desc = describe.describe_batch(batch, aces=False)
    o = desc["full_overlap"]["single"]
    assert (o["runs"], o["withheld"], o["s1"], o["jaccard_keys"]["n"]) == (1, 0, 1, 0)   # the strict index unread
    assert o["only_reference"]["not recorded"] == 1 and o["only_config"]["not recorded"] == 1
    md = describe.markdown(desc)
    assert ("Not recorded: single 1 (only reference); single 1 (only config); fixed 1 (only reference); fixed 1 "
            "(only config). Under S1 the scores file writes no count and no index (analysis plan §3).") in md


def test_a_heldout_batch_with_later_runs_waits_for_the_lock(tmp_path, capsys, monkeypatch):
    batch = tmp_path / "heldout-x"
    batch.mkdir()
    rows = [{"task_id": "secret_t", "system": "single", "run_id": f"r{i}", "run_index": i, "status": "correct",
             "correct": True, "task_set": "dev"} for i in (0, 1)]
    (batch / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert describe.main([str(batch), "--demo-preview"]) == 3             # run index 1 stays unseen until the lock
    refusal = capsys.readouterr()
    assert "python -m clinforma.eval.lock" in refusal.err and "secret_t" not in refusal.out + refusal.err
    assert not (batch / describe.DESCRIBE_MD).exists()
    (batch / "lock.json").write_text(json.dumps({"locked_at": "2026-12-10T00:00:00-05:00", "condition": "settled", "R": 3}))

    def reached(*args, **kwargs):
        raise RuntimeError("the description was reached")

    monkeypatch.setattr(describe, "describe_batch", reached)
    assert describe.main([str(batch), "--demo-preview"]) == 1             # past the lock, on to the description
    assert "RuntimeError" in capsys.readouterr().err


SECRET = ("secret_a", "secret_b")


def _heldout_fixture(tmp_path):
    """A held-out batch of three systems, two tasks and two run indices, locked with R = 2; no task folder and no
    saved state, so every table that names tasks has something to name."""
    rows = [{"system": system, "label": system, "task_id": t, "run_index": i, "run_id": f"{system}-{t}-{i}",
             "status": status, "correct": status == "correct", "runs": True, "recall": 1.0, "recall_one_key": 0.5,
             "must_ask": ["k1"], "n_questions": 1, "tokens_spent": 1000, "usd_list": 0.01, "audited": True,
             "pre_audit_status": status, "task_set": str(tmp_path / "no-tasks" / "heldout")}
            for system in ("single", "fixed", "adaptive") for t in SECRET for i, status in
            enumerate(("correct", "runs_but_wrong"))]
    batch = tmp_path / "heldout-x"
    batch.mkdir()
    (batch / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (batch / "lock.json").write_text(json.dumps({"locked_at": "2026-12-13T00:00:00-05:00", "R": 2}))
    return batch


def test_a_heldout_batch_names_no_task_and_gives_no_per_task_value(tmp_path, monkeypatch, capsys):
    """For a held-out batch describe.md, describe.json and what is printed hold aggregate tables only; with
    --per-task the per-task tables (plan §11: routing per task) go to describe_tasks.md, which says in its first
    line that it is for Howie's eyes only, and of which nothing is printed."""
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    batch = _heldout_fixture(tmp_path)
    assert describe.main([str(batch), "--demo-preview", "--no-aces"]) == 0
    printed = capsys.readouterr()
    md, raw = (batch / describe.DESCRIBE_MD).read_text(), (batch / describe.DESCRIBE_JSON).read_text()
    assert not [t for t in SECRET if t in md + raw + printed.out + printed.err]
    assert not (batch / describe.TASKS_MD).exists()
    desc = json.loads(raw)
    assert desc["n_tasks_not_found"] == 2 and "tasks_not_found" not in desc
    assert desc["routing"]["n_tasks"] == 2 and "tasks" not in desc["routing"]
    assert desc["routing"]["totals"]["adaptive"]["runs_without_triage"] == 4
    assert all("tasks" not in g and g["n_tasks"] == 2 for g in desc["groups"])
    assert "silent_runs" not in desc["outcome"]["single"] and "untested_runs" not in desc["outcome"]["single"]
    assert "Held-out batch: aggregate tables only" in md and "--per-task" in md
    assert describe.main([str(batch), "--demo-preview", "--no-aces", "--per-task"]) == 0
    printed = capsys.readouterr()
    assert not [t for t in SECRET if t in printed.out + printed.err] and describe.TASKS_MD in printed.out
    howie = (batch / describe.TASKS_MD).read_text()
    assert howie.splitlines()[0].startswith(describe.FOR_HOWIE) and "secret_a" in howie and "secret_b" in howie
    assert (batch / describe.DESCRIBE_MD).read_text() == md
    dev = _clarification_fixture(tmp_path)                          # a development batch shows its tasks anyway
    assert describe.main([str(dev), "--no-aces", "--per-task"]) == 0 and not (dev / describe.TASKS_MD).exists()


@pytest.mark.demo_data
def test_a_heldout_batch_shows_no_key_question_request_or_patient(m8f, tmp_path, capsys):
    """A batch the rows call held-out gives aggregate tables only: no task, key, question, request or patient."""
    root = tmp_path / "tasks"
    shutil.copytree(DEV, root)
    batch = tmp_path / "heldout-copy"
    batch.mkdir()
    rows = [dict(r, task_set=str(root)) for r in read_rows(m8f)]
    (batch / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    shutil.copyfile(m8f / "config.resolved.yaml", batch / "config.resolved.yaml")
    assert describe.main([str(batch)]) == 3                     # demo-based: refused without --demo-preview
    refusal = capsys.readouterr()
    assert "fullscore export" in refusal.err and "hf_readmission_30d" not in refusal.out + refusal.err
    assert not (batch / describe.DESCRIBE_MD).exists()
    assert describe.main([str(batch), "--demo-preview"]) == 3     # it holds run index 1: not before the lock
    assert "clinforma.eval.lock" in capsys.readouterr().err and not (batch / describe.DESCRIBE_MD).exists()
    (batch / "lock.json").write_text(json.dumps({"locked_at": "2026-12-10T00:00:00-05:00", "condition": "settled",
                                                 "R": 3}))
    assert describe.main([str(batch), "--demo-preview"]) == 0
    printed = capsys.readouterr()
    assert printed.out.startswith(fulldata.PREVIEW_STAMP)
    md = (batch / describe.DESCRIBE_MD).read_text()
    text = md + (batch / describe.DESCRIBE_JSON).read_text() + printed.out + printed.err
    assert "Held-out batch: aggregate tables only" in md
    assert not [t for t in {r["task_id"] for r in rows} if t in text]
    secrets = set()
    for r in rows:
        secrets |= set(r["must_ask"]) | set(r["asked"]) | {v for v in r["asked_matched"].values() if v}
        st = RunState.load(runs_dir() / r["run_id"])
        secrets |= {q.draft.question for q in st.questions} | {q.answer for q in st.questions}
        secrets.add(" ".join(st.request.split()[:8]))
    secrets.discard("No preference; use the usual definition.")
    assert secrets and not [s for s in secrets if s in text]
    desc = json.loads((batch / describe.DESCRIBE_JSON).read_text())
    assert desc["heldout"] and "decisions" not in desc["decisions"] and desc["decisions"]["n_decisions"] == 10
