"""The descriptive tables of a batch (docs/analysis_plan.md §11): counts, no tests.

    python -m clinforma.eval.describe results/eval/<name> [--coverage FILE] [--no-aces] [--demo-preview] [--per-task]

writes ``describe.json`` and ``describe.md`` into the batch folder and prints the Markdown. One function per table:

- ``outcome_table``: per system, correct, runs but wrong and failed; how each run stopped; *silent* runs (the final
  config runs, is wrong, and its last check passed every audit patient: the auditor's last report for the fixed
  workflow and the adaptive graph, the last ``test_config`` self-test of the final config for the single agent);
  and, for the single agent, *untested* runs (it never tested its final config), with the runs that finished with
  a config they had tested but not with the config they tested last counted apart;
- ``gate_table``: the auditor as a gate. Status before the audit against final status, repaired and regressed runs,
  the share of wrong final configs that passed the audit, and the share of correct final configs that ran into the
  repair cap. For the single agent the same table runs from its first self-tested config and is labelled
  "self-test". Runs that were never audited or self-tested have their own row, outside the denominators;
- ``clarification_per_task``: must-ask answers received (key-matched) under any carrying key and under the must-ask
  key alone, decisions asked about (patient-grounded recall) and unscorable questions, as the confirmatory analysis
  computes them (``confirm.clarification``: the mean over underspecified tasks of the per-task mean, over the runs
  of H2 and the runs that analysis uses), so that describe.md and confirm.md give the same numbers (plan §3, §4,
  §6, §11);
- ``clarification_table``: questions per run on underspecified and on fully specified tasks, must-ask answers
  received (key-matched) under any carrying key and under the must-ask key alone as means per run (labelled so),
  questions under an unmatched key, answers received only through a carrying key, precision; and, when the batch
  folder has ``coverage.jsonl``, the columns read from it: both patient-grounded recalls per run, unscorable
  questions over every scored run, questions filed under a must-ask key whose patient does not cover it, correct runs
  that received a must-ask answer only through questions that did not cover it, and the S2a and S2b flags (not
  computed in a folder scored on the full data when the records' flags read the demo statuses, as those an older
  ``fullscore apply`` copied: ``s2_not_computed`` gives the reason and the command,
  ``confirm.s2_not_from_these_rows``);
- ``cost_table``: tokens per run split into specialist calls and all other calls, specialists called per task,
  model seconds next to wall-clock seconds, calls and list-price dollars;
- ``routing_table``: for each adaptive run, the specialists triage selected against the profiles that the task's
  ``clinical_areas`` map to (``PROFILE_TERMS``);
- ``groups_table``: correctness per system and the split of differing tasks per pair of systems within each group
  of tasks (``GROUPINGS``); ``decision_table``: per must-ask decision, a default or a non-default answer against
  received and against correct on the hidden patients that show it;
- ``other_table``: the other metrics of the brief (audit quality, row overlap, latency, list-price dollars);
- only in a folder scored on the full data (``fulldata.scored_on_full_data``): ``demo_preview_table``, per system the
  runs by their status on the demo data (``demo_status``) against their status on the full data, and among the runs
  the demo data call correct the share correct on the full data, the only table with a demo-based status; and
  ``full_overlap_table``, for the runs that run but are wrong on the full data, per system the median Jaccard index
  of the rows and of the keys and the median share of shared keys with the same label, the runs at 0.99 or above,
  and the runs per band of the numbers of rows only the reference or only the config has (plan §11). The scores
  file writes no count and no index for a comparison with a count from 1 to 9, or linked to one
  (``fullscore.linked_withheld``): such a run is counted as withheld, the medians and the runs at 0.99 or above are
  over the other runs, and the table says how many were withheld. Under S1 the scores file writes no overlap.

Everything is read from the score rows, except what the rows cannot hold: what the last check of a run said, which
config it tested last, and what triage selected come from the run's saved state (``results/runs/<run_id>``); group
membership comes from the task set (``tasks.yaml``, ``must_ask.yaml``, the reference's rows on the demo data); a
hidden patient *shows* a must-ask decision when ``reference.yaml`` and ``alternatives/<key>.yaml`` give it different
rows, and whether a run is correct on it comes from evaluating its final config again. A field that a row does not
hold (a batch scored before the field existed) is reported as not recorded: rescore the batch first
(``python -m clinforma.eval.rescore``). A rescored batch is described with the task folders its ``rescore.json``
names.

For a held-out batch the Markdown, the JSON and what is printed hold aggregate tables only: no task id, key name,
question, request, patient or area of a task, and no value per task (CLAUDE.md hard rule 2; ``_heldout_safe``). The
lists of tasks become counts, and the routing gives its totals. The per-task tables (the routing per task of plan
§11, the silent and untested runs, the tasks of each group, the decisions left out, the task folders not found) go,
with ``--per-task``, into ``describe_tasks.md``, whose first line says that it is for Howie's eyes only
(``rows.FOR_HOWIE``); nothing of it is printed. ``--no-aces`` skips the two parts that run ACES (the reference's
size on the demo data, and the per-decision table).

Once ``lock.json`` gives R (``eval/lock.py``), cells with a run index of R or more are not used (plan §2): their rows
are left out of every table (``lock.confirmatory_rows``), and describe.md says R and how many rows it left out
(``lock_r``, ``rows_beyond_lock``).

A run that ended in a system failure (its row's ``failure_class``) is failed and not correct in every table, whatever
its config earned (plan §9, ``Run.status``), as confirm and the report count it.

Correctness is the folder's (``fulldata.check``, plan §3): in a folder that ``fullscore apply`` wrote, every status
here is the full data's, and nothing is stamped. Any other folder holds correctness on the demo data and the hidden
patients: a held-out one is refused (exit 3; the message names the commands that score it on the full data) unless
``--demo-preview`` is given, and for any such folder ``describe.json`` gets ``"preview"`` as its first key and
``describe.md`` (which is also what is printed) starts with ``fulldata.PREVIEW_STAMP``. A held-out folder that holds
run index 1 or 2 is described only once the confirmatory data are locked, with ``lock.json`` in it (exit 3 before;
``lock.needs_lock``, plan §2: until the lock no table that includes those run indices is built).
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from fractions import Fraction
from itertools import combinations
from pathlib import Path

import yaml

from clinforma.eval import confirm as cf
from clinforma.eval import fulldata
from clinforma.eval import lock as data_lock
from clinforma.eval.check_task import TaskFolder, load_task
from clinforma.eval.errors import FULL_COUNTS, scored_against, task_folder
from clinforma.eval.rows import (FOR_HOWIE, Cell, cell, for_howie, is_heldout, library_messages_silenced, load_rows,
                                 rescore_info, stamped, stamped_json)
from clinforma.eval.stats import quantile
from clinforma.paths import runs_dir
from clinforma.audit import AuditReport
from clinforma.state import Caps, RunState, is_single_agent

DESCRIBE_JSON = "describe.json"
DESCRIBE_MD = "describe.md"
TASKS_MD = "describe_tasks.md"
"""Held-out batch, ``--per-task``: the per-task tables that describe.md leaves out, for Howie's eyes only; its first
line is ``FOR_HOWIE`` (``rows.FOR_HOWIE``)."""
EXIT_REFUSED = 3                    # refused before anything was described or written
COVERAGE = "coverage.jsonl"
"""Package 3's file in the batch folder (``python -m clinforma.eval.coverage``): one line per scored run. Read here:
``label``, ``task_id``, ``run_index``, ``patient_recall``, ``patient_recall_h2``, ``n_unscorable``,
``n_filed_not_covering``, ``received_uncovered``, ``s2a`` and ``s2b``; a field that is None (a run without a saved
state) is not recorded."""

STATUSES = ("correct", "runs_but_wrong", "failed")
SPECIALIST = "specialist:"          # the role prefix of a specialist's calls (scorer.SPECIALIST_ROLE)

# Plan §11, routing: an area maps to a profile when, read as below, it equals one of the profile's terms.
PROFILE_TERMS: dict[str, tuple[str, ...]] = {
    "cardiology": ("cardiology", "cardiac", "cardiovascular", "heart"),
    "critical_care": ("critical care", "intensive care", "icu"),
    "lab": ("lab", "laboratory", "laboratory medicine", "clinical chemistry"),
    "nephrology": ("nephrology", "renal", "kidney"),
    "pharmacy": ("pharmacy", "pharmacology", "medication", "medications"),
}

LARGE_REFERENCE = (20, 3)           # plan §11: at least 20 demo rows, with at least 3 of each label


# ---------------------------------------------------------------------------
# What the tables read
# ---------------------------------------------------------------------------

@dataclass
class Run:
    """One scored run: its score row and, when its run folder is still there, its saved state."""

    row: dict
    state: RunState | None = None

    @property
    def cell(self) -> Cell:
        return cell(self.row)

    @property
    def label(self) -> str:
        return self.cell[0]

    @property
    def system(self) -> str:
        return self.row["system"]

    @property
    def task_id(self) -> str:
        return self.row["task_id"]

    @property
    def run_index(self) -> int:
        return self.row.get("run_index", 0)

    @property
    def system_failure(self) -> bool:
        """The run ended in a system failure (plan §9): failed and not correct, whatever its config earned."""
        return self.row.get("failure_class") in cf.SYSTEM_FAILURE_CLASSES

    @property
    def status(self) -> str:
        """The status every table counts: failed for a run that ended in a system failure (plan §9), else the row's;
        as ``confirm.run_from_row`` and ``report.counted_status`` count it."""
        return "failed" if self.system_failure else self.row["status"]


@dataclass
class TaskInfo:
    """What the task set says about one task: the groups of plan §11 are functions of it."""

    task_id: str
    must_ask: list[str] = field(default_factory=list)
    type: str | None = None
    clinical_areas: list[str] = field(default_factory=list)
    resembles_guide_example: bool | None = None
    changed_after_first_pass: str | None = None
    defaults: dict[str, str] = field(default_factory=dict)
    ref_rows: int | None = None             # the reference's rows on the demo data (None: not computed)
    ref_positive: int | None = None

    @property
    def underspecified(self) -> bool:
        return bool(self.must_ask)

    @property
    def large_reference(self) -> bool | None:
        """At least 20 demo rows with at least 3 of each label; None when the rows were not computed."""
        if self.ref_rows is None or self.ref_positive is None:
            return None
        rows, each = LARGE_REFERENCE
        return self.ref_rows >= rows and self.ref_positive >= each and self.ref_rows - self.ref_positive >= each


def same_config(a: str | None, b: str | None) -> bool:
    """True when two configs are the same text up to surrounding whitespace, or parse to the same YAML."""
    if a is None or b is None:
        return a is b
    if a.strip() == b.strip():
        return True
    try:
        return yaml.safe_load(a) == yaml.safe_load(b)
    except yaml.YAMLError:
        return False


def last_checked_config(state: RunState) -> str | None:
    """The config of the run's last audit round or self-test: the last config that carries a report."""
    return next((c.yaml for c in reversed(state.configs) if c.audit is not None), None)


def is_checked(run: Run) -> bool | None:
    """Whether the run was audited (fixed, adaptive) or self-tested (single); None when neither the row nor a saved
    state says. The rule is the scorer's: an audit report, or a recorded pre-audit config."""
    if run.row.get("audited") is not None:
        return bool(run.row["audited"])
    if run.state is None:
        return None
    return bool(run.state.audit_reports) or run.state.pre_audit_config is not None


def final_config_check(run: Run) -> AuditReport | None:
    """The last check of the run's final config (plan §11): the auditor's last report for the fixed workflow and
    the adaptive graph; for the single agent the last self-test of the final config itself, None when it never
    tested that config. None as well without a saved state or without any report."""
    st = run.state
    if st is None or not st.audit_reports:
        return None
    if not is_single_agent(run.system):
        return st.audit_reports[-1]
    if not st.final_config:
        return None
    return next((c.audit for c in reversed(st.configs) if c.audit is not None and same_config(c.yaml, st.final_config)),
                None)


def untested(run: Run) -> str | None:
    """Whether a run never tested its final config: "never tested" when no check ran on a config equal to the final
    one; None when it did, when the run has no final config, or without a saved state."""
    st = run.state
    if st is None or not st.final_config:
        return None
    if any(c.audit is not None and same_config(c.yaml, st.final_config) for c in st.configs):
        return None
    return "never tested"


def tested_earlier(run: Run) -> bool | None:
    """The final config was tested, but it is not the config tested last (the single agent can finish with an
    earlier config, and a run stopped at the token cap returns the config that passed the most patients). None
    without a saved state or a final config."""
    st = run.state
    if st is None or not st.final_config:
        return None
    last = last_checked_config(st)
    return untested(run) is None and last is not None and not same_config(last, st.final_config)


def final_passed_check(run: Run) -> bool | None:
    """Whether the final config passed its last check on every audit patient (``final_config_check``); False when
    it had no check, None without a saved state."""
    if run.state is None:
        return None
    rep = final_config_check(run)
    return rep is not None and rep.all_passed


def is_silent(run: Run) -> bool | None:
    """The final config runs, is wrong, and its last check passed every audit patient (plan §11). A single-agent
    run that never tested its final config is untested, never silent. None without a saved state."""
    if run.status != "runs_but_wrong":
        return False
    return final_passed_check(run)


def ran_into_repair_cap(run: Run) -> bool | None:
    """The run stopped at the repair cap with its last check still failing. The fixed workflow and the adaptive
    graph record it as ``stopped: repair_cap``; for the single agent: it used every ``test_config`` call (one plus
    the cap of repair rounds) and its last self-test did not pass every patient."""
    if not is_single_agent(run.system):
        return run.row.get("stopped") == "repair_cap"
    st = run.state
    if st is None:
        return None
    cap = (st.meta.get("caps") or {}).get("max_repair_rounds", Caps().max_repair_rounds)
    return bool(st.audit_reports) and st.repair_rounds >= cap and not st.audit_reports[-1].all_passed


def task_shares(runs: Iterable[Run]) -> dict[str, Fraction]:
    """Per task: the share of its runs that are correct, as an exact fraction."""
    by: dict[str, list[bool]] = defaultdict(list)
    for r in runs:
        by[r.task_id].append(r.status == "correct")
    return {t: Fraction(sum(v), len(v)) for t, v in by.items()}


def _by_label(runs: list[Run], labels: list[str]) -> dict[str, list[Run]]:
    return {lab: [r for r in runs if r.label == lab] for lab in labels}


def _stat(values: Iterable[float | None]) -> dict:
    """Mean of the recorded values: {"mean", "n" (recorded), "missing" (not recorded)}; mean None when none is."""
    values = list(values)
    got = [float(v) for v in values if v is not None]
    return {"mean": sum(got) / len(got) if got else None, "n": len(got), "missing": len(values) - len(got)}


def _total(values: Iterable[int | None]) -> dict:
    """Sum of the recorded values: {"sum", "n", "missing"}; sum None when none is recorded."""
    values = list(values)
    got = [int(v) for v in values if v is not None]
    return {"sum": sum(got) if got else None, "n": len(got), "missing": len(values) - len(got)}


def _quantiles(values: Iterable[float | None]) -> dict:
    got = [float(v) for v in values if v is not None]
    nan = lambda x: None if x is None or math.isnan(x) else x                                   # noqa: E731
    return {"median": nan(quantile(got, 0.5)), "p90": nan(quantile(got, 0.9)),
            "mean": sum(got) / len(got) if got else None, "n": len(got)}


# ---------------------------------------------------------------------------
# Outcome table
# ---------------------------------------------------------------------------

def outcome_table(runs: list[Run], labels: list[str]) -> dict:
    """Per label: correct, runs but wrong, failed; how the runs stopped; silent runs; untested single-agent runs.

    Silent and untested need the saved state; runs without one are counted in ``no_state`` and in neither.
    """
    out = {}
    for lab, rs in _by_label(runs, labels).items():
        status = Counter(r.status for r in rs)
        silent = [r for r in rs if is_silent(r)]
        entry = {
            "system": rs[0].system if rs else None,
            "runs": len(rs), **{s: status.get(s, 0) for s in STATUSES},
            "system_failures": sum(r.system_failure for r in rs),           # in "failed" whatever their status
            "stopped": dict(sorted(Counter(r.row.get("stopped") or "not recorded" for r in rs).items())),
            "silent": len(silent),
            "silent_runs": [[r.task_id, r.run_index] for r in silent],
            "no_state": sum(r.state is None for r in rs),
        }
        if is_single_agent(entry["system"]):
            unt = [r for r in rs if untested(r)]
            entry["untested"] = len(unt)
            entry["untested_wrong"] = sum(r.status == "runs_but_wrong" for r in unt)
            entry["untested_runs"] = [[r.task_id, r.run_index, r.status] for r in unt]
            entry["tested_earlier"] = sum(tested_earlier(r) is True for r in rs)
        out[lab] = entry
    return out


# ---------------------------------------------------------------------------
# The auditor as a gate
# ---------------------------------------------------------------------------

def gate_table(runs: list[Run], labels: list[str]) -> dict:
    """Per label: before the audit (or the first self-test) against the final status, over the runs that were
    checked; the other runs in their own counts, outside every denominator.

    ``before_after[before][after]`` counts runs. A row whose ``pre_audit_status`` is None although the run was
    audited counts as failed before the audit (plan §3) and is counted in ``pre_status_assumed_failed``; a row
    without the field is counted in ``pre_status_not_recorded`` and left out of the table.
    """
    out = {}
    for lab, rs in _by_label(runs, labels).items():
        system = rs[0].system if rs else None
        checked = [r for r in rs if is_checked(r) is True]
        matrix = {b: {a: 0 for a in STATUSES} for b in STATUSES}
        not_recorded = assumed = 0
        for r in checked:
            if "pre_audit_status" not in r.row:
                not_recorded += 1
                continue
            before = r.row["pre_audit_status"]
            if before is None:
                before, assumed = "failed", assumed + 1
            matrix[before][r.status] += 1
        wrong = [r for r in checked if r.status == "runs_but_wrong"]
        correct = [r for r in checked if r.status == "correct"]
        out[lab] = {
            "system": system,
            "kind": None if system is None else "self-test" if is_single_agent(system) else "audit",    # None: no run
            "runs": len(rs),
            "checked": len(checked),
            "not_checked": sum(is_checked(r) is False for r in rs),
            "unknown": sum(is_checked(r) is None for r in rs),
            "before_after": matrix,
            "pre_status_not_recorded": not_recorded,
            "pre_status_assumed_failed": assumed,
            "repaired": sum(matrix[b]["correct"] for b in ("runs_but_wrong", "failed")),
            "regressed": sum(matrix["correct"][a] for a in ("runs_but_wrong", "failed")),
            "wrong_final": len(wrong),
            "wrong_final_passed": sum(final_passed_check(r) is True for r in wrong),
            "wrong_final_unknown": sum(final_passed_check(r) is None for r in wrong),
            "correct_final": len(correct),
            "correct_final_repair_cap": sum(ran_into_repair_cap(r) is True for r in correct),
            "correct_final_unknown": sum(ran_into_repair_cap(r) is None for r in correct),
        }
    return out


# ---------------------------------------------------------------------------
# Clarification
# ---------------------------------------------------------------------------

def _underspecified(run: Run, tasks: dict[str, TaskInfo]) -> bool:
    info = tasks.get(run.task_id)
    return info.underspecified if info is not None else bool(run.row.get("must_ask"))


def read_coverage(path: str | Path) -> dict[Cell, dict] | None:
    """Package 3's ``coverage.jsonl`` by cell; None when the file does not exist."""
    p = Path(path)
    if not p.is_file():
        return None
    out = {}
    for line in p.read_text().splitlines():
        if line.strip():
            rec = json.loads(line)
            out[(rec["label"], rec["task_id"], rec.get("run_index", 0))] = rec
    return out


def clarification_table(runs: list[Run], labels: list[str], tasks: dict[str, TaskInfo],
                        coverage: dict[Cell, dict] | None = None, s2_reason: str | None = None) -> dict:
    """Per label: questions, the two key-matched recalls, unmatched keys, carrier-only answers, precision; and the
    columns read from ``coverage.jsonl`` when ``coverage`` is given (None: "not computed"). Recalls are over the
    runs on underspecified tasks, counts over all runs. ``correct_runs_received_uncovered`` counts the correct runs
    that received a must-ask answer only through questions that did not cover the decision (plan §11), whatever
    the answer; ``s2b`` counts those among them whose decision has a non-default answer (plan §8). With
    ``s2_reason`` (``confirm.s2_not_from_these_rows``: the records' S2 flags read other statuses than these rows'),
    ``s2a`` and ``s2b`` are None: not computed, as in confirm."""
    out = {}
    for lab, rs in _by_label(runs, labels).items():
        under = [r for r in rs if _underspecified(r, tasks)]
        full = [r for r in rs if not _underspecified(r, tasks)]
        entry = {
            "runs_underspecified": len(under),
            "runs_fully_specified": len(full),
            "questions_per_run_underspecified": _stat(r.row.get("n_questions", 0) for r in under),
            "questions_per_run_fully_specified": _stat(r.row.get("n_questions", 0) for r in full),
            "recall_any_key": _stat(r.row.get("recall") for r in under),
            "recall_must_ask_key": _stat(r.row.get("recall_one_key") for r in under),
            "questions": sum(r.row.get("n_questions", 0) for r in rs),
            "unmatched": _total(r.row.get("n_unmatched") for r in rs),
            "carrier_only": _total(r.row.get("n_carrier_credits") for r in under),
            "precision": _stat(r.row.get("precision") for r in rs if r.row.get("n_questions")),
            "rejected": sum(r.row.get("n_rejected", 0) for r in rs),
            "coverage": None,
        }
        if coverage is not None:
            cov = [coverage.get(r.cell) for r in rs]
            under_cov = [coverage.get(r.cell) for r in under]
            correct_cov = [coverage.get(r.cell) for r in rs if r.status == "correct"]
            uncovered = (c.get("received_uncovered") if c else None for c in correct_cov)
            entry["coverage"] = {
                "patient_recall": _stat(c.get("patient_recall") if c else None for c in under_cov),
                "patient_recall_h2": _stat(c.get("patient_recall_h2") if c else None for c in under_cov),
                "unscorable": _total(c.get("n_unscorable") if c else None for c in cov),
                "filed_not_covering": _total(c.get("n_filed_not_covering") if c else None for c in cov),
                "correct_runs_received_uncovered": _total(None if u is None else int(bool(u)) for u in uncovered),
                "s2a": None if s2_reason else sum(1 for c in cov if c and c.get("s2a")),
                "s2b": None if s2_reason else sum(1 for c in cov if c and c.get("s2b")),
                "missing": sum(c is None for c in cov),
            }
        out[lab] = entry
    return out


def clarification_per_task(batch: Path, rows: list[dict], coverage: dict[Cell, dict] | None,
                           runs_below: int | None = None) -> dict:
    """The clarification measures as the confirmatory analysis computes them, on the runs it uses: one definition
    (``confirm.clarification``), so that the two reports give the same numbers (plan §3, §4, §6, §11).

    The runs are those of ``confirm.select``: run indices below R (``runs_below``, at most the R of ``lock.json``;
    else the lock's R once the batch is locked; else the largest R whose cells are all settled, ``confirm.choose_runs``;
    ``confirm.given_runs``), and the task and run index pairs that every system has. Only for a batch with one label
    per system single, fixed and adaptive; for any other batch (an ablation) ``computed`` is False and ``reason`` says
    why. Means are floats with the exact fraction beside them (``mean_exact``), as in confirm.json. The coverage
    records are those describe reads: the batch's own ``coverage.jsonl``, which confirm reads, unless ``--coverage``
    names another file.
    """
    by_system: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        by_system[r.get("system")].add(cell(r)[0])
    labels = tuple(next(iter(by_system[s])) for s in cf.SYSTEMS if len(by_system.get(s, ())) == 1)
    if sorted(by_system, key=str) != sorted(cf.SYSTEMS) or len(set(labels)) != len(cf.SYSTEMS):
        return {"computed": False, "reason": "the batch does not have one label per system single, fixed and adaptive"}
    runs, rule = cf.given_runs(runs_below, data_lock.lock_r(batch))
    inputs = cf.read_batch(batch, labels, interim=runs_below == 1, runs=runs)
    if runs is None:
        runs, rule = inputs.runs, cf.SETTLED_RULE        # confirm.choose_runs, as read_batch chose it
    sel = cf.select(inputs.rows, labels, runs, inputs.crashed, inputs.unresolved)
    return {"computed": True, "runs": runs, "runs_rule": rule, **cf.jsonable(cf.clarification(sel, coverage))}


# ---------------------------------------------------------------------------
# Cost
# ---------------------------------------------------------------------------

def _token_measure(rs: list[Run]) -> str:
    """``spent`` (plan §3: without the replays within a run) when every row holds it per role, else ``metered``."""
    if rs and all(r.row.get("tokens_spent") is not None and r.row.get("tokens_spent_by_role") is not None for r in rs):
        return "spent"
    return "metered"


def _split(row: dict, measure: str) -> tuple[int, int] | None:
    by_role = row.get("tokens_spent_by_role" if measure == "spent" else "tokens_by_role")
    if by_role is None:
        return None
    spec = sum(n for role, n in by_role.items() if role.startswith(SPECIALIST))
    return spec, sum(by_role.values()) - spec


def _n_specialists(row: dict) -> int | None:
    if row.get("n_specialists") is not None:
        return row["n_specialists"]
    by_role = row.get("tokens_by_role")
    return None if by_role is None else sum(1 for role, n in by_role.items() if role.startswith(SPECIALIST) and n > 0)


def _usd_list(rs: list[Run]) -> dict:
    """The list-price dollars per run and in total, without the replays within a run (``confirm.spent``)."""
    usd = [cf.spent(r.row, "usd_list") for r in rs]
    return {**_quantiles(usd), "total": sum(x or 0.0 for x in usd)}


def cost_table(runs: list[Run], labels: list[str]) -> dict:
    """Per label: tokens per run and their split into specialist calls and the rest, specialists called per task,
    model and wall-clock seconds, calls and list-price dollars, as far as the rows hold them.

    Calls, model seconds and list-price dollars leave out the replies the run's cache replayed for a request the same
    run had already made (``calls_spent``, ``llm_seconds_spent``, ``usd_list_spent``, read as confirm reads them,
    ``confirm.spent``); a row without them (scored before they existed, or its trace unread) gives its metered
    values, and ``cost_rows_metered`` counts those rows."""
    out = {}
    for lab, rs in _by_label(runs, labels).items():
        measure = _token_measure(rs)
        tokens = [r.row.get("tokens_spent") if measure == "spent" else r.row.get("tokens") for r in rs]
        splits = [_split(r.row, measure) for r in rs]
        per_task: dict[str, list[int]] = defaultdict(list)
        missing_specialists = 0
        for r in rs:
            n = _n_specialists(r.row)
            if n is None:
                missing_specialists += 1
            else:
                per_task[r.task_id].append(n)
        task_means = [sum(v) / len(v) for v in per_task.values()]
        spec_sum = sum(s for s, _ in (x for x in splits if x))
        all_sum = sum(s + o for s, o in (x for x in splits if x))
        out[lab] = {
            "runs": len(rs),
            "measure": measure,
            "tokens": _quantiles(tokens),
            "specialist_tokens": _stat(x[0] if x else None for x in splits),
            "other_tokens": _stat(x[1] if x else None for x in splits),
            "specialist_share": spec_sum / all_sum if all_sum else None,
            "specialists_per_task": {"mean": sum(task_means) / len(task_means) if task_means else None,
                                     "min": min(task_means) if task_means else None,
                                     "max": max(task_means) if task_means else None,
                                     "tasks": len(task_means), "runs_missing": missing_specialists},
            "llm_seconds": _quantiles(cf.spent(r.row, "llm_seconds") for r in rs),
            "seconds": _quantiles(r.row.get("seconds") for r in rs),
            "calls": _quantiles(cf.spent(r.row, "calls") for r in rs),
            "usd_list": _usd_list(rs),
            "cost_rows_metered": sum(any(r.row.get(f) is None for f in cf.SPENT.values()) for r in rs),
            "runs_at_token_cap": sum(r.row.get("stopped") == "budget" for r in rs),
            "runs_without_a_call": sum(not r.row.get("calls") for r in rs),
        }
    return out


def _metered_note(cost: dict, labels: list[str]) -> str:
    """How many runs give their metered calls, model seconds and dollars (a row scored before the fields without
    the replays existed); empty when none does."""
    n = sum(cost[lab].get("cost_rows_metered", 0) for lab in labels)
    return (f" ({n} run{'s' if n != 1 else ''} scored before that split, or without a readable trace, give "
            f"{'their' if n != 1 else 'its'} metered values)") if n else ""


# ---------------------------------------------------------------------------
# Routing
# ---------------------------------------------------------------------------

def normalize_area(area: str) -> str:
    """Lower-cased, underscores and hyphens read as spaces, runs of spaces as one."""
    return " ".join(str(area).lower().replace("_", " ").replace("-", " ").split())


def map_area(area: str) -> str | None:
    """The profile an area maps to: the profile one of whose terms the area equals (plan §11); None otherwise."""
    a = normalize_area(area)
    return next((p for p, terms in PROFILE_TERMS.items() if a in terms), None)


def mapped_profiles(areas: Iterable[str]) -> tuple[list[str], list[str]]:
    """(profiles the areas map to, areas that map to none), both sorted."""
    areas = list(areas)
    return sorted({p for a in areas if (p := map_area(a))}), sorted(a for a in areas if map_area(a) is None)


def selected_profiles(state: RunState | None) -> list[str] | None:
    """The specialists triage selected (sorted); None without a saved state or a triage."""
    if state is None or not state.triage:
        return None
    return sorted({s.get("specialist") for s in state.triage.get("selected") or [] if s.get("specialist")})


def routing_table(runs: list[Run], tasks: dict[str, TaskInfo]) -> dict:
    """For every adaptive label and task: the profiles the task's areas map to, and the runs grouped by what triage
    selected; each group with the profiles in both sets, selected only, and mapped only. A task whose runs all
    selected the same profiles has one group; runs that disagree are in groups of their own."""
    adaptive = [r for r in runs if r.system == "adaptive"]
    labels = list(dict.fromkeys(r.label for r in adaptive))
    entries, totals = [], {}
    for lab in labels:
        tot = Counter()
        for task_id in sorted({r.task_id for r in adaptive if r.label == lab}):
            info = tasks.get(task_id)
            mapped, unmapped = mapped_profiles(info.clinical_areas if info else [])
            groups: dict[tuple | None, list[int]] = {}
            for r in sorted((r for r in adaptive if r.label == lab and r.task_id == task_id), key=lambda r: r.run_index):
                sel = selected_profiles(r.state)
                groups.setdefault(tuple(sel) if sel is not None else None, []).append(r.run_index)
            out_groups = []
            for sel, idx in groups.items():
                g = {"runs": idx, "selected": list(sel) if sel is not None else None}
                if sel is not None:
                    g.update(both=sorted(set(sel) & set(mapped)), selected_only=sorted(set(sel) - set(mapped)),
                             mapped_only=sorted(set(mapped) - set(sel)))
                    for k in ("both", "selected_only", "mapped_only"):
                        tot[k] += len(g[k]) * len(idx)
                    tot["runs"] += len(idx)
                else:
                    tot["runs_without_triage"] += len(idx)
                out_groups.append(g)
            entries.append({"label": lab, "task_id": task_id, "areas_known": info is not None, "mapped": mapped,
                            "unmapped_areas": unmapped, "agree": len(groups) == 1, "groups": out_groups})
        totals[lab] = {k: tot.get(k, 0) for k in ("runs", "both", "selected_only", "mapped_only",
                                                  "runs_without_triage")}
    return {"labels": labels, "tasks": entries, "totals": totals}


# ---------------------------------------------------------------------------
# Groups
# ---------------------------------------------------------------------------

def _yes_no(value: bool | None, yes: str, no: str) -> str:
    return "not given" if value is None else (yes if value else no)


GROUPINGS: tuple[tuple[str, Callable[[TaskInfo], str]], ...] = (
    ("specification", lambda t: "underspecified" if t.underspecified else "fully specified"),
    ("task type", lambda t: t.type or "not given"),
    ("the guide's worked example", lambda t: _yes_no(t.resembles_guide_example, "resembles it", "does not")),
    ("changed after the first pass", lambda t: "not given" if t.changed_after_first_pass is None else
     ("definition changed" if t.changed_after_first_pass == "definition" else "definition not changed")),
    ("reference on the demo data", lambda t: "not computed" if t.large_reference is None else
     ("at least 20 rows, at least 3 of each label" if t.large_reference else "smaller")),
)
"""Plan §11's groups of tasks: (grouping, the group a task belongs to)."""


def groups_table(runs: list[Run], labels: list[str], tasks: dict[str, TaskInfo]) -> list[dict]:
    """For every grouping and group: per label the tasks, the mean share of correct runs, correct runs, and tasks
    solved (right in most runs); per pair of labels the tasks with a higher and with a lower share of correct runs
    for the first (tasks both ran)."""
    shares = {lab: task_shares(rs) for lab, rs in _by_label(runs, labels).items()}
    counts = {lab: Counter((r.task_id, r.status == "correct") for r in rs) for lab, rs in _by_label(runs, labels).items()}
    known = sorted({r.task_id for r in runs})
    out = []
    for grouping, of in GROUPINGS:
        members: dict[str, list[str]] = defaultdict(list)
        for t in known:
            members[of(tasks[t]) if t in tasks else "task not described"].append(t)
        for group in sorted(members):
            ts = members[group]
            per_label = {}
            for lab in labels:
                s = [shares[lab][t] for t in ts if t in shares[lab]]
                right = sum(counts[lab][(t, True)] for t in ts)
                total = right + sum(counts[lab][(t, False)] for t in ts)
                per_label[lab] = {"tasks": len(s), "mean_share": float(sum(s, Fraction(0)) / len(s)) if s else None,
                                  "correct_runs": right, "runs": total,
                                  "solved": sum(1 for v in s if v > Fraction(1, 2))}
            pairs = []
            for a, b in combinations(labels, 2):
                common = [t for t in ts if t in shares[a] and t in shares[b]]
                pairs.append({"a": a, "b": b, "tasks": len(common),
                              "a_higher": sum(shares[a][t] > shares[b][t] for t in common),
                              "a_lower": sum(shares[a][t] < shares[b][t] for t in common)})
            out.append({"grouping": grouping, "group": group, "tasks": ts, "per_label": per_label, "pairs": pairs})
    return out


# ---------------------------------------------------------------------------
# Per must-ask decision
# ---------------------------------------------------------------------------

def decision_table(runs: list[Run], labels: list[str], tasks: dict[str, TaskInfo],
                   showing: dict[tuple[str, str], set[int] | None],
                   failing: dict[str, set[int] | None], with_keys: bool = True) -> dict:
    """Per must-ask decision: its answer (default or non-default, ``tasks.yaml``) against received (the row's
    ``asked_received``, any carrying key) and against correct on the hidden patients that show it.

    ``showing[(task, key)]`` holds the hidden patients that show the decision, None when its alternative did not
    run (the decision is then left out and listed). ``failing[run_id]`` holds the hidden patients on which the run's
    final config gets other rows than expected, None when the config does not run (correct on none). A decision
    that no hidden patient shows gives no "correct" value. ``with_keys=False`` (held-out) leaves out the per-decision
    list, which names the keys.
    """
    def cross() -> dict:
        return {"run_decisions": 0, "received": 0, "received_unknown": 0, "correct": 0, "correct_unknown": 0,
                "received_correct": 0, "received_wrong": 0, "missed_correct": 0, "missed_wrong": 0}

    by_answer = {ans: {lab: cross() for lab in labels} for ans in ("default", "non-default", "not given")}
    decisions, left_out = [], []
    for task_id in sorted({r.task_id for r in runs}):
        info = tasks.get(task_id)
        if info is None:
            continue
        for key in info.must_ask:
            shows = showing.get((task_id, key))
            if (task_id, key) not in showing or shows is None:
                left_out.append([task_id, key] if with_keys else task_id)
                continue
            answer = info.defaults.get(key) or "not given"
            per_label = {}
            for lab in labels:
                c = cross()
                for r in (r for r in runs if r.label == lab and r.task_id == task_id):
                    c["run_decisions"] += 1
                    got = r.row.get("asked_received")
                    received = None if got is None else key in got
                    if shows and r.row.get("run_id") in failing:
                        fails = failing[r.row["run_id"]]
                        correct = False if fails is None else not (fails & shows)
                    else:
                        correct = None
                    c["received"] += received is True
                    c["received_unknown"] += received is None
                    c["correct"] += correct is True
                    c["correct_unknown"] += correct is None
                    if received is not None and correct is not None:
                        c[("received" if received else "missed") + ("_correct" if correct else "_wrong")] += 1
                per_label[lab] = c
                for k, v in c.items():
                    by_answer[answer][lab][k] += v
            decisions.append({"task_id": task_id, "key": key, "answer": answer, "showing_patients": len(shows),
                              "per_label": per_label})
    out = {"by_answer": {a: v for a, v in by_answer.items() if any(c["run_decisions"] for c in v.values())},
           "n_decisions": len(decisions), "left_out": left_out}
    if with_keys:
        out["decisions"] = decisions
    return out


# ---------------------------------------------------------------------------
# Other metrics of the brief
# ---------------------------------------------------------------------------

def other_table(runs: list[Run], labels: list[str], gate: dict | None = None) -> dict:
    """Per label: audit quality (agreement of the reference with the auditor's expected rows; repaired; regressed),
    row overlap with the reference (Jaccard, over runs whose config runs), latency at the median and the 90th
    percentile, and list-price dollars.

    The row overlap and the statuses behind repaired and regressed are the folder's (plan §3): on full MIMIC-IV in
    a folder that ``fullscore apply`` wrote (its ``jaccard`` is the full data's rows, per variant), on the demo
    data and the hidden patients otherwise, a preview. On the full data the mean leaves out the runs whose index the
    scores file withholds (``overlap_withheld``), counted in ``jaccard_withheld``."""
    gate = gate or gate_table(runs, labels)
    out = {}
    for lab, rs in _by_label(runs, labels).items():
        g = gate[lab]
        matrix = g["before_after"]
        out[lab] = {
            "audit_agree": _stat(r.row.get("audit_agree") for r in rs),
            "repaired": g["repaired"], "wrong_before": sum(sum(matrix[b].values()) for b in ("runs_but_wrong", "failed")),
            "regressed": g["regressed"], "right_before": sum(matrix["correct"].values()),
            "jaccard": _stat(r.row.get("jaccard") for r in rs if r.row.get("runs") and not overlap_withheld(r.row)),
            "jaccard_withheld": sum(bool(r.row.get("runs")) and overlap_withheld(r.row) for r in rs),
            "seconds": _quantiles(r.row.get("seconds") for r in rs),
            "usd_list": _usd_list(rs),
            "usd_billed_total": sum(r.row.get("usd_billed") or 0.0 for r in rs),
        }
    return out


# ---------------------------------------------------------------------------
# The full data (only in a folder that fullscore apply wrote)
# ---------------------------------------------------------------------------

WITHHELD = "withheld"
BANDS = ("0", "10-99", "100-999", "1000 or more", WITHHELD)
"""The bands of a number of rows that only one side has (plan §11). The scores file writes no count from 1 to 9 of
a comparison, nor any other count of it (plan §3; ``fullscore.linked_withheld``): such a run is in the band
withheld, as is a count an older scores file wrote as "1-9"."""
NEAR = 0.99                         # plan §11: the runs at 0.99 or above
NOT_RECORDED = "not recorded"


def band(value: object) -> str:
    """The band of a number of rows as the scores file gives it: an exact count (0, or 10 and more), or "1-9" in
    an older scores file, which is withheld now."""
    if value == "1-9":
        return WITHHELD
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return NOT_RECORDED
    for low, name in ((1000, "1000 or more"), (100, "100-999"), (10, "10-99"), (1, WITHHELD)):
        if value >= low:
            return name
    return "0"


def overlap_withheld(row: dict) -> bool:
    """Whether the full-data scores withheld the run's comparison: a count of it, or of a comparison linked to it,
    is from 1 to 9 (``full_comparison_withheld``; ``fullscore.linked_withheld``, analysis plan §3). A row from an
    older scores file has no such field: then a count of its comparison (the folder's variant) is "1-9" and its
    indices are null; one that wrote both is read."""
    x = "_s1" if row.get("full_variant") == "s1" else ""
    if not x and row.get("full_comparison_withheld") is not None:
        return bool(row["full_comparison_withheld"])
    return (any(row.get(f + x) == "1-9" for f in FULL_COUNTS) and row.get("jaccard") is None
            and row.get(f"full_jaccard_keys{x}") is None and row.get(f"full_label_agreement{x}") is None)


WITHHELD_WHY = ("a count of its comparison with the reference (rows or keys both have, only one has, or with "
                "another label) or of its config (rows, subjects, positives, negatives, in all or in a split) is "
                "from 1 to 9, or of a comparison linked to it (the same config in another task, or the same rows), "
                "and the scores file then gives none of its counts and indices (analysis plan §3)")
S1_NOT_WRITTEN = "Under S1 the scores file writes no count and no index (analysis plan §3)."


def demo_preview_table(runs: list[Run], labels: list[str]) -> dict:
    """Per label: the runs by their status on the demo data and the hidden patients (``demo_status``, which
    ``fullscore apply`` keeps) against their status on the full data and the hidden patients (``status``); and,
    among the runs whose demo status is correct, how many are correct on the full data (plan §11). This is the only
    table in which a demo-based status appears. A run that ended in a system failure is failed on both sides
    (plan §9): the data did not decide it."""
    out = {}
    for lab, rs in _by_label(runs, labels).items():
        cross = {d: {f: 0 for f in STATUSES} for d in (*STATUSES, NOT_RECORDED)}
        demo_of = {id(r): "failed" if r.system_failure else r.row.get("demo_status") for r in rs}
        for r in rs:
            demo = demo_of[id(r)]
            cross[demo if demo in STATUSES else NOT_RECORDED][r.status] += 1
        if not sum(cross[NOT_RECORDED].values()):
            del cross[NOT_RECORDED]
        demo_correct = [r for r in rs if demo_of[id(r)] == "correct"]
        out[lab] = {"runs": len(rs), "demo_by_full": cross, "demo_correct": len(demo_correct),
                    "demo_correct_full_correct": sum(r.status == "correct" for r in demo_correct)}
    return out


def _median_near(values: list) -> dict:
    """The median of the recorded values, how many are recorded (``n``) and not (``missing``), and how many are at
    0.99 or above."""
    got = [float(v) for v in values if isinstance(v, (int, float)) and not isinstance(v, bool)]
    med = quantile(got, 0.5) if got else None
    return {"median": None if med is None or math.isnan(med) else med, "n": len(got),
            "missing": len(values) - len(got), "at_least_0_99": sum(v >= NEAR for v in got)}


def full_overlap_table(runs: list[Run], labels: list[str]) -> dict:
    """Per label, over the runs that run but are wrong on the full data: the median Jaccard index of the rows
    (``jaccard``, which ``fullscore apply`` sets from the full data) and of the patient and prediction-time keys
    (``full_jaccard_keys``), the median share of shared keys with the same label (``full_label_agreement``), each
    with the number of runs at 0.99 or above; and the runs per band of the numbers of rows that only the reference
    (``full_n_only_reference``) or only the config (``full_n_only_config``) has (plan §11). A row of the S1 variant
    (``full_variant`` "s1") is read from its ``_s1`` fields, which the scores file no longer writes (``s1`` counts
    such runs). The indices are over the runs whose indices the scores file gives; ``withheld`` counts the others
    (``overlap_withheld``), which are in the band withheld."""
    out = {}
    for lab, rs in _by_label(runs, labels).items():
        wrong = [r for r in rs if r.status == "runs_but_wrong"]
        sfx = ["_s1" if r.row.get("full_variant") == "s1" else "" for r in wrong]
        hidden = [overlap_withheld(r.row) for r in wrong]
        shown = [(r, x) for r, x, h in zip(wrong, sfx, hidden) if not h]
        entry = {"runs": len(wrong), "withheld": sum(hidden), "s1": sum(map(bool, sfx)),
                 "jaccard_rows": _median_near([r.row.get("jaccard") for r, _ in shown]),
                 "jaccard_keys": _median_near([r.row.get(f"full_jaccard_keys{x}") for r, x in shown]),
                 "label_agreement": _median_near([r.row.get(f"full_label_agreement{x}") for r, x in shown])}
        for side in ("reference", "config"):
            count = Counter(WITHHELD if h else band(r.row.get(f"full_n_only_{side}{x}"))
                            for r, x, h in zip(wrong, sfx, hidden))
            entry[f"only_{side}"] = {b: count.get(b, 0) for b in (*BANDS, NOT_RECORDED)
                                     if b != NOT_RECORDED or count.get(b)}
        out[lab] = entry
    return out


# ---------------------------------------------------------------------------
# Reading a batch
# ---------------------------------------------------------------------------

def load_state(run_id: str | None) -> RunState | None:
    """The saved state of a run; None when the row names no run or its folder holds no readable state."""
    if not run_id:
        return None
    path = runs_dir() / run_id / "state.json"
    try:
        return RunState.load(path) if path.is_file() else None
    except (OSError, ValueError):
        return None


def label_order(batch: Path, rows: list[dict]) -> list[str]:
    """The labels in the order of the batch config, then any other label in order of appearance."""
    from clinforma.eval.rescore import label_order as config_order

    path = batch / "config.resolved.yaml"
    config = yaml.safe_load(path.read_text()) if path.is_file() else None
    seen = list(dict.fromkeys(cell(r)[0] for r in rows))
    order = config_order(config if isinstance(config, dict) else None) or []
    return [lab for lab in order if lab in seen] + [lab for lab in seen if lab not in order]


def task_folders(rows: list[dict], task_root: Path | None = None, heldout: bool = True) -> dict[str, Path]:
    """Per task id: its folder, from the rescoring's task root or from the task set of the task's first row that
    names one (a crash placeholder may name none, ``confirm.crash_placeholder``). Only in a held-out batch does a
    task whose rows name no task set get a folder of the held-out set (``errors.task_folder``); in any other batch
    it gets none, so that nothing under eval/tasks/heldout is looked at (CLAUDE.md hard rule 2)."""
    sets: dict[str, str | None] = {}
    for r in rows:
        if sets.get(r["task_id"]) is None:
            sets[r["task_id"]] = r.get("task_set")
    if task_root:
        return {t: task_root / t for t in sets}
    return {t: task_folder(s, t) for t, s in sets.items() if s is not None or heldout}


def read_tasks_yaml(folder: Path) -> dict:
    """The task set's ``tasks.yaml`` next to the task folders; {} when there is none."""
    path = folder.parent / "tasks.yaml"
    data = yaml.safe_load(path.read_text()) if path.is_file() else None
    return data if isinstance(data, dict) else {}


def task_info(task: TaskFolder, entry: dict | None, reference_rows: bool = True) -> TaskInfo:
    """What ``tasks.yaml`` says about the task, its must-ask keys, and (``reference_rows``) the reference's rows on
    the demo data, strict (no row left out)."""
    entry = entry if isinstance(entry, dict) else {}
    info = TaskInfo(task.task_id, [m.key for m in task.must_ask], entry.get("type"),
                    [str(a) for a in entry.get("clinical_areas") or []], entry.get("resembles_guide_example"),
                    entry.get("changed_after_first_pass"),
                    {str(k): str(v) for k, v in (entry.get("defaults") or {}).items()})
    if reference_rows:
        from clinforma.eval.scorer import prepare

        ref = prepare(task).ref_demo
        info.ref_rows, info.ref_positive = sum(ref.values()), sum(n for (_, _, lab), n in ref.items() if lab)
    return info


def failing_patients(task: TaskFolder, final_config: str | None) -> set[int] | None:
    """The hidden patients on which a final config gets other rows than expected; None when it does not run."""
    from clinforma.eval.scorer import evaluate_config, prepare

    ev = evaluate_config(prepare(task), final_config)
    return {int(s) for s in ev.hidden_diffs} if ev.runs else None


def describe_batch(batch: str | Path, coverage: str | Path | None = None, aces: bool = True,
                   runs_below: int | None = None) -> dict:
    """Every table of one batch, as plain data (the content of ``describe.json``).

    The tables count the runs that confirm counts (``confirm.counted_rows``, plan §2 and §9): run indices below R,
    the task and run index pairs that every system has, and a crashed cell as a failed run; ``selection`` says how
    many were left out. A crashed cell without a saved state (``confirm.crash_placeholder``) counts in the outcome,
    the gate, the groups and the other metrics, and in none of the tables of what a run did (questions, cost,
    routing, decisions), whose values it does not have, as ``report.summarize_label`` counts it. When confirm counts
    no run (no task keeps a run index for all three systems), every table is empty and ``selection`` says why.

    ``runs_below`` gives R (1: run index 0 alone, as the slides read a folder that holds later run indices): only the
    rows below it are read. By default R is the R of ``lock.json``, else the largest R whose cells are all settled.
    ``n_rows`` counts the rows of scores.jsonl read (below the lock's R, and below ``runs_below``)."""
    batch = Path(batch)
    rows = load_rows(batch)
    if not rows:
        raise ValueError(f"no rows in {batch / 'scores.jsonl'}")
    every = len(rows)
    rows, lock_r = data_lock.confirmatory_rows(batch, rows)     # plan §2: run indices R and above are not used
    beyond_lock = every - len(rows)
    if runs_below is not None:
        rows = [r for r in rows if cell(r)[2] < runs_below]
    if not rows:
        raise ValueError(f"no rows below R = {lock_r} of {batch / data_lock.LOCK}" if lock_r else
                         f"no rows below run index {runs_below} in {batch / 'scores.jsonl'}")
    heldout = is_heldout(rows, batch) or bool((rescore_info(batch) or {}).get("heldout"))
    counted = cf.counted_rows(batch, runs=runs_below)          # plan §9: the runs that confirm counts (maybe none)
    labels = label_order(batch, rows)
    runs = [Run(r, load_state(r.get("run_id"))) for r in counted.rows]
    real = [r for r in runs if not r.row.get("no_row")]        # without crash placeholders: nothing of them is known
    root, _ = scored_against(batch)
    folders = task_folders(counted.rows, root, heldout)
    loaded = {t: load_task(f) for t, f in folders.items() if f.is_dir()}
    sets = {f.parent: read_tasks_yaml(f) for f in folders.values()}
    tasks = {t: task_info(task, sets[folders[t].parent].get(t), reference_rows=aces) for t, task in loaded.items()}
    cov_path = Path(coverage) if coverage else batch / COVERAGE
    cov = read_coverage(cov_path)
    full = fulldata.scored_on_full_data(batch, rows)
    s2_reason = cf.s2_not_from_these_rows(batch, list(cov.values()) if cov is not None else None, full)

    gate = gate_table(runs, labels)
    desc = {
        "batch": batch.name,
        "heldout": heldout,
        "labels": labels,
        "n_rows": len(rows),
        "n_counted": len(counted.rows),
        "selection": counted.record(heldout),
        "lock_r": lock_r,
        "rows_beyond_lock": beyond_lock,
        "n_without_state": sum(r.state is None for r in runs),
        "tasks_not_found": sorted({r["task_id"] for r in counted.rows} - set(loaded)),     # folder missing or unknown
        "tasks_yaml": bool(any(sets.values())),
        "coverage": str(cov_path.name) if cov is not None else None,
        "rows_missing_fields": _missing_fields([r for r in counted.rows if not r.get("no_row")]),
        "outcome": outcome_table(runs, labels),
        "gate": gate,
        "clarification": clarification_table(real, labels, tasks, cov, s2_reason),
        "clarification_per_task": clarification_per_task(batch, rows, cov, runs_below),
        "cost": cost_table(real, labels),
        "routing": routing_table(real, tasks),
        "groups": groups_table(runs, labels, tasks),
        "decisions": None,
        "other": other_table(runs, labels, gate),
        "full_data": full,
        "demo_preview": None,
        "full_overlap": None,
        "s2_not_computed": s2_reason,
    }
    if desc["full_data"]:           # plan §11: two tables that exist only once the runs are scored on the full data
        desc["demo_preview"] = demo_preview_table(runs, labels)
        desc["full_overlap"] = full_overlap_table(runs, labels)
    if aces:
        from clinforma.eval.scorer import showing_patients

        showing = {(t, k): v for t, task in loaded.items() for k, v in showing_patients(task).items()}
        failing = {r.row["run_id"]: failing_patients(loaded[r.task_id], r.state.final_config)
                   for r in runs if r.state is not None and r.task_id in loaded and r.row.get("run_id")}
        desc["decisions"] = decision_table(real, labels, tasks, showing, failing, with_keys=not heldout)
    return desc


NEWER_FIELDS = ("audited", "pre_audit_status", "recall_one_key", "n_unmatched", "n_carrier_credits", "asked_received",
                "tokens_by_role", "tokens_spent", "tokens_spent_by_role", "n_specialists")
"""Score fields some tables read that rows scored before they existed lack."""


def _missing_fields(rows: list[dict]) -> dict[str, int]:
    return {f: n for f in NEWER_FIELDS if (n := sum(f not in r for r in rows))}


# ---------------------------------------------------------------------------
# Markdown
# ---------------------------------------------------------------------------

def _cell(x) -> str:
    return str(x).replace("|", "\\|").replace("\n", " ")


def _table(header: list[str], rows: list[list]) -> list[str]:
    return (["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
            + ["| " + " | ".join(_cell(c) for c in r) + " |" for r in rows] + [""])


def _num(x, fmt: str = "{:.2f}") -> str:
    return "–" if x is None or (isinstance(x, float) and math.isnan(x)) else fmt.format(x)


def _mean_cell(s: dict, fmt: str = "{:.2f}") -> str:
    """A mean with how many runs it is over, and how many did not record the value."""
    if s["n"] == 0:
        return "not recorded" if s["missing"] else "–"
    text = f"{_num(s['mean'], fmt)} (n={s['n']})"
    return text + (f", {s['missing']} not recorded" if s["missing"] else "")


def _sum_cell(s: dict) -> str:
    if s["n"] == 0:
        return "not recorded" if s["missing"] else "0"
    return str(s["sum"]) + (f" ({s['missing']} not recorded)" if s["missing"] else "")


def _frac(k: int, n: int) -> str:
    return f"{k}/{n}" if n else "–"


def _ksplit(x: float | None) -> str:
    return "–" if x is None else f"{x / 1000:.0f}k"


def _runs(items: list[list]) -> str:
    return "; ".join(f"{t} r{i}" + (f" ({', '.join(map(str, rest))})" if rest else "") for t, i, *rest in items)


def markdown(desc: dict) -> str:
    labels = desc["labels"]
    sel = desc.get("selection")
    if sel and sel.get("computed"):
        counted = f"{desc['n_counted']} runs counted, as confirm counts them, from {desc['n_rows']} score rows"
    else:           # no cell selection (an ablation batch; or a file made before it existed): every row
        counted = f"{desc['n_rows']} scored runs" + (", every row counted" if sel else "")
    out = [f"# Descriptive tables: {desc['batch']}", "",
           f"{counted}; systems: {', '.join(labels)}. Counts only; no test is made here (docs/analysis_plan.md §11)."
           + (HELDOUT_NOTE if desc["heldout"] else ""), ""]
    notes = []
    chosen = cf.selection_note(desc.get("selection"))
    if chosen:
        notes.append(chosen)
    r, beyond = desc.get("lock_r"), desc.get("rows_beyond_lock") or 0
    if r is not None and (r < data_lock.MAX_RUNS or beyond):
        notes.append(f"R = {r} (lock.json): run indices {r} and above are not used (analysis plan §2); {beyond} score "
                     f"row{'' if beyond == 1 else 's'} left out.")
    if desc["n_without_state"]:
        notes.append(f"{desc['n_without_state']} runs have no saved state: silent, untested, the last check and "
                     "routing are not known for them.")
    if desc["rows_missing_fields"]:
        notes.append("Rows scored before some fields existed lack them (rows without the field): "
                     + ", ".join(f"`{f}` {n}" for f, n in desc["rows_missing_fields"].items())
                     + ". Rescore the batch first (`python -m clinforma.eval.rescore`).")
    not_found = desc["n_tasks_not_found"] if "n_tasks_not_found" in desc else len(desc["tasks_not_found"])
    if not_found:
        notes.append(f"{not_found} task folders were not found; their tasks are in no group.")
    if not desc["tasks_yaml"]:
        notes.append("No `tasks.yaml` next to the task folders: the groups other than the specification are not given.")
    out += [f"- {n}" for n in notes] + ([""] if notes else [])

    # Outcome
    out += ["## Outcome", ""]
    rows = []
    for lab in labels:
        o = desc["outcome"][lab]
        stopped = ", ".join(f"{k} {v}" for k, v in o["stopped"].items())
        unt = (f"{o['untested']} ({o['untested_wrong']} wrong)" if "untested" in o else "n/a")
        rows.append([lab, o["runs"], o["correct"], o["runs_but_wrong"], o["failed"], stopped, o["silent"], unt,
                     o["no_state"]])
    out += _table(["System", "Runs", "Correct", "Runs but wrong", "Failed", "Stopped", "Silent", "Untested",
                   "No saved state"], rows)
    out += ["Silent: the final config runs, is wrong, and its last check passed every audit patient (the auditor's "
            "last report; for the single agent the last self-test of its final config). Untested (single agent): "
            "the run never tested its final config; such a run is listed here and is never silent. A run that ended "
            "in a system failure is failed and not correct here and in every table below, whatever its config "
            "earned (analysis plan §9)" + "".join(
                f"; {lab}: {desc['outcome'][lab]['system_failures']}" for lab in labels
                if desc["outcome"][lab].get("system_failures")) + ".", ""]
    for lab in labels:
        o = desc["outcome"][lab]
        if o.get("silent_runs"):
            out.append(f"- {lab}, silent: {_runs(o['silent_runs'])}")
        if o.get("untested_runs"):
            out.append(f"- {lab}, untested: {_runs(o['untested_runs'])}")
        if o.get("tested_earlier"):
            out.append(f"- {lab}: {o['tested_earlier']} runs finished with a config they had tested, but not with the "
                       "config they tested last")
    out.append("")

    # Gate
    out += ["## The auditor as a gate", ""]
    rows = []
    for lab in labels:
        g = desc["gate"][lab]
        m = g["before_after"]
        rows.append([lab, g["kind"] or "–", g["checked"],
                     *(f"{m[b]['correct']} / {m[b]['runs_but_wrong']} / {m[b]['failed']}" for b in STATUSES),
                     g["repaired"], g["regressed"],
                     _frac(g["wrong_final_passed"], g["wrong_final"]) + (f" ({g['wrong_final_unknown']} unknown)"
                                                                         if g["wrong_final_unknown"] else ""),
                     _frac(g["correct_final_repair_cap"], g["correct_final"]) + (
                         f" ({g['correct_final_unknown']} unknown)" if g["correct_final_unknown"] else ""),
                     g["not_checked"] + g["unknown"]])
    out += _table(["System", "Check", "Checked runs", "Before correct → final correct / wrong / failed",
                   "Before wrong → final correct / wrong / failed", "Before failed → final correct / wrong / failed",
                   "Repaired", "Regressed", "Wrong final configs that passed the check",
                   "Correct final configs that ran into the repair cap", "Never checked (own row)"], rows)
    gnotes = []
    for lab in labels:
        g = desc["gate"][lab]
        if g["pre_status_not_recorded"]:
            gnotes.append(f"{lab}: {g['pre_status_not_recorded']} checked runs have no `pre_audit_status` in their "
                          "row and are not in the table.")
        if g["pre_status_assumed_failed"]:
            gnotes.append(f"{lab}: {g['pre_status_assumed_failed']} audited runs whose first audited config was not "
                          "saved count as failed before the audit (plan §3).")
        if g["unknown"]:
            gnotes.append(f"{lab}: for {g['unknown']} runs neither the row nor a saved state says whether they were "
                          "checked.")
    out += ["The self-test rows run from the single agent's first self-tested config to its final config. A wrong "
            "final config passed the check when its last check passed every audit patient (for the single agent: "
            "the last self-test of the final config itself; a final config it never tested did not pass). Runs "
            "never audited or self-tested are counted in the last column only."] + [f"- {n}" for n in gnotes] + [""]

    # Clarification
    out += ["## Clarification", ""]
    rows = []
    for lab in labels:
        c = desc["clarification"][lab]
        rows.append([lab, c["runs_underspecified"], _mean_cell(c["questions_per_run_underspecified"], "{:.1f}"),
                     c["runs_fully_specified"], _mean_cell(c["questions_per_run_fully_specified"], "{:.1f}"),
                     _mean_cell(c["recall_any_key"]), _mean_cell(c["recall_must_ask_key"]),
                     f"{_sum_cell(c['unmatched'])} of {c['questions']}", _sum_cell(c["carrier_only"]),
                     _mean_cell(c["precision"]), c["rejected"]])
    out += _clarification_per_task_markdown(desc.get("clarification_per_task"), labels)
    out += _table(["System", "Runs (underspecified)", "Questions per run", "Runs (fully specified)",
                   "Questions per run", "Must-ask answers received (key-matched), any carrying key, mean per run",
                   "... under the must-ask key alone, mean per run", "Questions under an unmatched key",
                   "Must-ask answers received only through a carrying key", "Precision (descriptive)",
                   "Rejected questions"], rows)
    if desc["coverage"] is None:
        out += ["Decisions asked about (by example patient): not computed (no `coverage.jsonl` in the batch folder).",
                ""]
    else:
        rows = []
        for lab in labels:
            cv = desc["clarification"][lab]["coverage"]
            rows.append([lab, _mean_cell(cv["patient_recall"]), _mean_cell(cv["patient_recall_h2"]),
                         _sum_cell(cv["unscorable"]), _sum_cell(cv["filed_not_covering"]),
                         _sum_cell(cv["correct_runs_received_uncovered"]),
                         *("not computed" if cv[k] is None else cv[k] for k in ("s2a", "s2b")), cv["missing"]])
        out += _table(["System", "Decisions asked about (by example patient), mean per run",
                       "... with unscorable questions counted as for H2 (plan §5), mean per run",
                       "Unscorable questions, every scored run",
                       "Questions under a must-ask key whose patient has a row and does not cover it",
                       "Correct runs that received a must-ask answer only through questions that did not cover it",
                       "S2a: wrong runs possibly lost", "S2b: correct runs possibly won (non-default answer)",
                       "Runs not in coverage.jsonl"], rows)
        if desc.get("s2_not_computed"):
            out += [f"S2a and S2b: {desc['s2_not_computed']}.", ""]
    out += ["Received is read from the logged answers: the answer contains the decision's sentence (plan §3). "
            "The columns marked per run are means over the runs on underspecified tasks, and every scored run is "
            "counted in the other columns: descriptive figures beside the measures above, which the analysis uses.",
            ""]

    # Cost
    out += ["## Cost", ""]
    rows = []
    for lab in labels:
        c = desc["cost"][lab]
        t = c["tokens"]
        sp = c["specialists_per_task"]
        rows.append([lab, c["measure"], f"{_ksplit(t['median'])} / {_ksplit(t['mean'])}",
                     _ksplit(c["specialist_tokens"]["mean"]) if c["specialist_tokens"]["n"] else "not recorded",
                     _ksplit(c["other_tokens"]["mean"]) if c["other_tokens"]["n"] else "not recorded",
                     _num(c["specialist_share"], "{:.0%}"),
                     f"{_num(sp['mean'], '{:.1f}')} ({_num(sp['min'], '{:.1f}')}–{_num(sp['max'], '{:.1f}')})",
                     f"{_num(c['llm_seconds']['mean'], '{:.0f}')} / {_num(c['seconds']['mean'], '{:.0f}')}",
                     _num(c["calls"]["mean"], "{:.1f}"),
                     f"{_num(c['usd_list']['mean'])} / {_num(c['usd_list']['total'])}",
                     c["runs_at_token_cap"], c["runs_without_a_call"]])
    out += _table(["System", "Token measure", "Tokens per run, median / mean", "Specialist calls (mean)",
                   "All other calls (mean)", "Specialist share", "Specialists called per task, mean (min–max)",
                   "Model s / wall-clock s (mean)", "Calls (mean)", "$ list per run / total", "Runs at the token cap",
                   "Runs without a call"], rows)
    out += ["Token measure `spent`: the plan's measure (§3), without the replies the run's cache returned for a "
            "request the same run had already made; `metered`: every reply as metered (rows scored before the split "
            "per role existed). Model seconds, calls and dollars leave out the same replays"
            + _metered_note(desc["cost"], labels)
            + ". Model seconds add up the model calls, which run in parallel in the adaptive graph's proposals and "
            "in sequence in the fixed workflow.", ""]

    # Routing
    out += ["## Routing (adaptive runs)", ""] + _routing_markdown(desc["routing"], _no_adaptive_run(desc))

    # Groups
    out += ["## Groups", ""]
    rows = []
    for g in desc["groups"]:
        cells = []
        for lab in labels:
            p = g["per_label"][lab]
            cells.append(f"{_num(p['mean_share'])} ({p['correct_runs']}/{p['runs']} runs; solved {p['solved']}/"
                         f"{p['tasks']})" if p["tasks"] else "–")
        pairs = "; ".join(f"{p['a']} vs {p['b']}: {p['a_higher']} higher, {p['a_lower']} lower" for p in g["pairs"])
        rows.append([g["grouping"], g["group"], g["n_tasks"] if "n_tasks" in g else len(g["tasks"]), *cells, pairs])
    out += _table(["Grouping", "Group", "Tasks", *labels, "Differing tasks per pair (first system higher, lower)"],
                  rows)
    out += ["Per system: the mean over tasks of the share of correct runs, the correct runs, and the tasks solved "
            "(right in most runs).", ""]
    dec = desc["decisions"]
    out += ["### Per must-ask decision", ""]
    if dec is None:
        out += ["Not computed (`--no-aces`).", ""]
    else:
        rows = []
        for answer, per in dec["by_answer"].items():
            for lab in labels:
                c = per[lab]
                rows.append([answer, lab, c["run_decisions"], _frac(c["received"], c["run_decisions"]),
                             _frac(c["correct"], c["run_decisions"] - c["correct_unknown"]),
                             f"{c['received_correct']} / {c['received_wrong']} / {c['missed_correct']} / "
                             f"{c['missed_wrong']}"])
        out += _table(["Answer", "System", "Run × decision", "Received (any carrying key)",
                       "Correct on the hidden patients that show it",
                       "Received & correct / received & wrong / not received & correct / not received & wrong"], rows)
        out.append(f"{dec['n_decisions']} must-ask decisions. A hidden patient shows a decision when `reference.yaml` "
                   "and `alternatives/<key>.yaml` give it different rows; a decision no hidden patient shows has no "
                   "correct value.")
        if "n_left_out" in dec:
            if dec["n_left_out"]:
                out.append(f"Left out because the alternative did not run: {dec['n_left_out']}.")
        elif dec["left_out"]:
            out.append(f"Left out because the alternative did not run: {len(dec['left_out'])} "
                       + (": " + ", ".join(" ".join(x) for x in dec["left_out"]) if "decisions" in dec else
                          "(tasks " + ", ".join(sorted(set(dec["left_out"]))) + ")"))
        out.append("")
        if "decisions" in dec:
            rows = []
            for d in dec["decisions"]:
                cells = [f"{c['received']}/{c['run_decisions']} received, {c['correct']}/"
                         f"{c['run_decisions'] - c['correct_unknown']} correct" for c in
                         (d["per_label"][lab] for lab in labels)]
                rows.append([d["task_id"], f"`{d['key']}`", d["answer"], d["showing_patients"], *cells])
            out += _table(["Task", "Decision", "Answer", "Hidden patients that show it", *labels], rows)

    # Other
    out += ["## Other metrics of the brief", ""]
    rows = []
    for lab in labels:
        o = desc["other"][lab]
        rows.append([lab, _mean_cell(o["audit_agree"]), _frac(o["repaired"], o["wrong_before"]),
                     _frac(o["regressed"], o["right_before"]),
                     _mean_cell(o["jaccard"]) + (f", {o['jaccard_withheld']} withheld" if o.get("jaccard_withheld")
                                                 else ""),
                     f"{_num(o['seconds']['median'], '{:.0f}')} / {_num(o['seconds']['p90'], '{:.0f}')}",
                     f"{_num(o['usd_list']['mean'])} / {_num(o['usd_list']['total'])}"])
    out += _table(["System", "Audit agreement (reference on the auditor's patients)", "Repaired / wrong before",
                   "Regressed / right before", "Row overlap with the reference (Jaccard)",
                   "Latency p50 / p90 (s)", "$ list per run / total"], rows)
    out += [("Row overlap: the rows on full MIMIC-IV (the folder is scored on the full data). It is withheld for a "
              f"run when {WITHHELD_WHY}; the mean is over the other runs." if desc.get("full_data")
             else "Row overlap: the rows on the demo data (a preview, analysis plan §3)."), ""]
    out += _full_data_markdown(desc, labels)
    return "\n".join(out).rstrip() + "\n"


HELDOUT_NOTE = (" Held-out batch: aggregate tables only; no task is named and no value is given per task. The per-task "
                "tables (the routing per task of plan §11, and the tasks behind the counts here) are for Howie's eyes "
                f"only: `--per-task` writes them into {TASKS_MD}.")

ROUTING_RULE = ("An area is lower-cased, underscores and hyphens are read as spaces, and it maps to a profile when it "
                "equals one of the profile's terms (plan §11). The table compares two vocabularies; it does not say "
                "whether a choice was right.")


def _routing_totals(routing: dict) -> list[str]:
    return [f"- {lab}: over {tot['runs']} runs, profile-runs in both sets {tot['both']}, selected only "
            f"{tot['selected_only']}, mapped only {tot['mapped_only']}"
            + (f"; {tot['runs_without_triage']} runs without a triage" if tot["runs_without_triage"] else "")
            for lab, tot in routing["totals"].items()]


def _no_adaptive_run(desc: dict) -> str:
    """What the routing section says without an adaptive run: with confirm's cell selection, the batch may still
    hold adaptive runs that it does not count."""
    counted = (desc.get("selection") or {}).get("computed")
    return f"No adaptive run {'among the runs confirm counts' if counted else 'in this batch'}."


def _routing_markdown(routing: dict, none: str = "No adaptive run in this batch.") -> list[str]:
    """The routing section: per task and run group (plan §11), or, for a held-out description (``_heldout_safe``),
    the totals and counts alone; ``none`` without an adaptive run (``_no_adaptive_run``)."""
    if "tasks" not in routing:
        if not routing["n_tasks"]:
            return [none, ""]
        counts = (f"- {routing['n_tasks']} tasks; tasks whose runs disagree: {routing['tasks_disagreeing']}; tasks "
                  f"without clinical areas in `tasks.yaml`: {routing['tasks_without_areas']}; areas that map to no "
                  f"profile: {routing['n_unmapped_areas']}")
        return (_routing_totals(routing) + [counts, "", f"The routing per task names held-out tasks: `--per-task` "
                                            f"writes it into {TASKS_MD}, for Howie's eyes only. " + ROUTING_RULE, ""])
    if not routing["tasks"]:
        return [none, ""]
    rows = []
    for e in routing["tasks"]:
        for g in e["groups"]:
            runs = "all" if e["agree"] else ", ".join(f"r{i}" for i in g["runs"])
            if g["selected"] is None:
                rows.append([e["label"], e["task_id"], runs, ", ".join(e["mapped"]) or "–", "no triage", "", "", ""])
                continue
            rows.append([e["label"], e["task_id"], runs, ", ".join(e["mapped"]) or "–",
                         ", ".join(g["selected"]) or "–", ", ".join(g["both"]) or "–",
                         ", ".join(g["selected_only"]) or "–", ", ".join(g["mapped_only"]) or "–"])
    out = _table(["System", "Task", "Runs", "Mapped from clinical_areas", "Selected by triage", "Both",
                  "Selected only", "Mapped only"], rows) + _routing_totals(routing)
    unmapped = sorted({a for e in routing["tasks"] for a in e["unmapped_areas"]})
    no_info = sorted({e["task_id"] for e in routing["tasks"] if not e["areas_known"]})
    if unmapped:
        out.append("- Areas that map to no profile: " + ", ".join(unmapped))
    if no_info:
        out.append("- Tasks without clinical areas in `tasks.yaml`: " + ", ".join(no_info))
    return out + ["", ROUTING_RULE, ""]


def tasks_markdown(desc: dict) -> str:
    """``describe_tasks.md``: the per-task tables of a held-out batch, which describe.md and describe.json leave out
    (``_heldout_safe``): the routing per task (plan §11), the silent and untested runs, the tasks of each group, the
    decisions left out, and the task folders not found. ``desc`` is the description before ``_heldout_safe``. For
    Howie's eyes only: ``main`` puts ``rows.FOR_HOWIE`` on its first line, and none of it is printed."""
    out = [f"# Per-task tables: {desc['batch']}", "",
           "The tasks behind the counts of describe.md, and the routing per task (docs/analysis_plan.md §11).", "",
           "## Routing per task (adaptive runs)", ""] + _routing_markdown(desc["routing"], _no_adaptive_run(desc))
    runs = []
    for lab in desc["labels"]:
        o = desc["outcome"][lab]
        if o.get("silent_runs"):
            runs.append(f"- {lab}, silent: {_runs(o['silent_runs'])}")
        if o.get("untested_runs"):
            runs.append(f"- {lab}, untested: {_runs(o['untested_runs'])}")
    out += ["## Silent and untested runs", ""] + (runs or ["None."]) + [""]
    out += ["## Tasks per group", ""] + _table(["Grouping", "Group", "Tasks"], [
        [g["grouping"], g["group"], ", ".join(g["tasks"]) or "–"] for g in desc["groups"]])
    dec = desc.get("decisions") or {}
    left = sorted({" ".join(x) if isinstance(x, list) else str(x) for x in dec.get("left_out") or []})
    out += ["## Must-ask decisions left out (the alternative did not run)", "", ", ".join(left) or "None.", ""]
    out += ["## Task folders not found", "", ", ".join(desc["tasks_not_found"]) or "None.", ""]
    return "\n".join(out).rstrip() + "\n"


def _share_cell(s: dict | None) -> str:
    if s is None:
        return "not computed (no `coverage.jsonl`)"
    return "–" if s["mean"] is None else f"{float(s['mean']) * 100:.1f}% ({s['n_tasks']} tasks)"


def _clarification_per_task_markdown(c: dict | None, labels: list[str]) -> list[str]:
    """The clarification measures as confirm.md gives them; one line when they are not computed."""
    if not c:
        return []
    if not c["computed"]:
        return [f"The clarification measures of the analysis are not computed: {c['reason']}.", ""]
    by_label = c["systems"]
    rows = [[lab, by_label[lab]["runs"], _share_cell(by_label[lab]["recall_any_key"]),
             _share_cell(by_label[lab]["recall_must_ask_key"]), _share_cell(by_label[lab]["patient_recall"]),
             "not computed" if by_label[lab]["unscorable_questions"] is None else by_label[lab]["unscorable_questions"]]
            for lab in labels if lab in by_label]
    return (_table(["System", "Runs", "Must-ask answers received (key-matched), any carrying key",
                    "... under the must-ask key alone", "Decisions asked about (by example patient)",
                    "Unscorable questions in these runs"], rows)
            + [f"As in confirm.md: {c['rule']}; run indices 0 to {c['runs'] - 1} ({c['runs_rule']}), the task and "
               "run index pairs that every system has.", ""])


def _near_cell(s: dict) -> str:
    """A median near 1 with three decimals (0.995 is not 0.99), and how many of its runs are at 0.99 or above."""
    return "–" if not s["n"] else f"{_num(s['median'], '{:.3f}')} ({s['at_least_0_99']} of {s['n']} at 0.99 or above)"


def _full_data_markdown(desc: dict, labels: list[str]) -> list[str]:
    """The two tables of a folder scored on the full data (plan §11); nothing for any other folder."""
    if not desc.get("demo_preview") or not desc.get("full_overlap"):
        return []
    out = ["## Demo preview against the full data", ""]
    rows = []
    for lab in labels:
        d = desc["demo_preview"][lab]
        rows += [[lab, demo, *(d["demo_by_full"][demo][f] for f in STATUSES)] for demo in d["demo_by_full"]]
    out += _table(["System", "Status on the demo data", "Full data: correct", "Full data: runs but wrong",
                   "Full data: failed"], rows)
    share = "; ".join(f"{lab} {_frac(d['demo_correct_full_correct'], d['demo_correct'])}"
                      for lab, d in ((lab, desc["demo_preview"][lab]) for lab in labels))
    out += ["Status on the demo data: on the 100 demo patients and the hidden patients; on the full data: on full "
            "MIMIC-IV and the hidden patients. This is the only table with a demo-based status (analysis plan §11). "
            f"Among the runs the demo data call correct, correct on the full data: {share}.", ""]
    out += ["## Overlap on the full data", ""]
    rows = []
    for lab in labels:
        o = desc["full_overlap"][lab]
        rows.append([lab, o["runs"], _near_cell(o["jaccard_rows"]), _near_cell(o["jaccard_keys"]),
                     _near_cell(o["label_agreement"]),
                     " / ".join(str(o["only_reference"].get(b, 0)) for b in BANDS),
                     " / ".join(str(o["only_config"].get(b, 0)) for b in BANDS)])
    out += _table(["System", "Runs but wrong", "Jaccard of the rows (median)", "Jaccard of the keys (median)",
                   "Same label on shared keys (median)", f"Rows only the reference has: {' / '.join(BANDS)}",
                   f"Rows only the config has: {' / '.join(BANDS)}"], rows)
    missing = [f"{lab} {desc['full_overlap'][lab][side][NOT_RECORDED]} ({side.replace('_', ' ')})"
               for lab in labels for side in ("only_reference", "only_config")
               if desc["full_overlap"][lab][side].get(NOT_RECORDED)]
    withheld = ", ".join(f"{lab} {desc['full_overlap'][lab].get('withheld', 0)} of {desc['full_overlap'][lab]['runs']}"
                         for lab in labels)
    s1 = any(desc["full_overlap"][lab].get("s1") for lab in labels)
    out += ["For the runs that run but are wrong on the full data. Keys are patient and prediction time; no count "
            "from 1 to 9 leaves the cluster, nor what would narrow it (analysis plan §3)."
            + (f" Not recorded: {'; '.join(missing)}." if missing else "") + (f" {S1_NOT_WRITTEN}" if s1 else ""),
            f"Withheld: {withheld} runs, because {WITHHELD_WHY}. The medians and the runs at 0.99 or above are over "
            "the other runs.", ""]
    return out


def _heldout_safe(desc: dict) -> dict:
    """The description of a held-out batch as describe.json, describe.md and stdout give it: aggregate tables only.
    No task, decision or area of a task is named and no value is given per task (CLAUDE.md hard rule 2): each list of
    tasks becomes its count (``n_tasks_not_found``; ``n_tasks`` of a group; ``n_left_out`` of the decisions), the
    silent and untested runs keep their counts, and the routing keeps its totals and counts (``n_tasks``,
    ``tasks_disagreeing``, ``tasks_without_areas``, ``n_unmapped_areas``). The per-decision list is left out already
    (``decision_table``). The per-task tables go to ``describe_tasks.md`` (``tasks_markdown``), for Howie's eyes
    only. A copy: ``desc`` is not changed."""
    out = dict(desc)
    out.pop("tasks_not_found", None)
    out["n_tasks_not_found"] = len(desc.get("tasks_not_found") or [])
    out["outcome"] = {lab: {k: v for k, v in o.items() if k not in ("silent_runs", "untested_runs")}
                      for lab, o in desc["outcome"].items()}
    entries = desc["routing"].get("tasks") or []
    out["routing"] = {"labels": desc["routing"]["labels"], "totals": desc["routing"]["totals"],
                      "n_tasks": len({e["task_id"] for e in entries}),
                      "tasks_disagreeing": sum(not e["agree"] for e in entries),
                      "tasks_without_areas": len({e["task_id"] for e in entries if not e["areas_known"]}),
                      "n_unmapped_areas": len({a for e in entries for a in e["unmapped_areas"]})}
    out["groups"] = [{**{k: v for k, v in g.items() if k != "tasks"}, "n_tasks": len(g["tasks"])}
                     for g in desc["groups"]]
    if desc.get("decisions"):
        dec = desc["decisions"]
        out["decisions"] = {**{k: v for k, v in dec.items() if k not in ("decisions", "left_out")},
                            "n_left_out": len(dec.get("left_out") or [])}
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m clinforma.eval.describe", description=__doc__.split("\n\n")[0])
    ap.add_argument("batch", help="a batch folder, e.g. results/eval/heldout")
    ap.add_argument("--coverage", metavar="FILE", help=f"package 3's per-run coverage (default: BATCH/{COVERAGE})")
    ap.add_argument("--no-aces", action="store_true",
                    help="skip what runs ACES: the reference's size on the demo data and the per-decision table")
    ap.add_argument(fulldata.PREVIEW_OPTION, action="store_true", dest="demo_preview",
                    help="describe a held-out folder that is not scored on the full data, as a preview: the files "
                         "and the output then start with the preview stamp (analysis plan §3)")
    ap.add_argument("--per-task", action="store_true",
                    help=f"held-out batch: also write {TASKS_MD}, the per-task tables (routing per task, the tasks "
                         "behind the counts), for Howie's eyes only; nothing of it is printed")
    args = ap.parse_args(argv)
    batch = Path(args.batch)
    if not (batch / "scores.jsonl").is_file():
        ap.error(f"no scores.jsonl in {batch}")
    rows = load_rows(batch)
    heldout = is_heldout(rows, batch) or bool((rescore_info(batch) or {}).get("heldout"))
    try:
        stamp = fulldata.check(batch, rows, heldout=heldout, demo_preview=args.demo_preview)
    except fulldata.DemoPreviewRefused as e:          # names folders and commands only
        print(f"refused: {e}", file=sys.stderr)
        return EXIT_REFUSED
    if data_lock.needs_lock(batch, heldout, rows):    # the later run indices stay unseen until the lock (plan §2)
        print(f"refused: {data_lock.lock_first(batch)}", file=sys.stderr)
        return EXIT_REFUSED
    try:
        with library_messages_silenced(heldout):
            desc = describe_batch(batch, args.coverage, aces=not args.no_aces)
    except Exception as e:
        if not heldout:
            raise
        print(f"error: the description failed ({type(e).__name__}); the details are not shown for a held-out batch",
              file=sys.stderr)
        return 1
    every = desc
    if heldout:
        desc = _heldout_safe(desc)
    desc = stamped_json(desc, stamp)
    (batch / DESCRIBE_JSON).write_text(json.dumps(desc, indent=1, default=str) + "\n")
    md = stamped(markdown(desc), stamp)
    (batch / DESCRIBE_MD).write_text(md)
    print(md, end="")
    print(f"wrote {batch / DESCRIBE_MD} and {batch / DESCRIBE_JSON}")
    if heldout and args.per_task:       # names held-out tasks: for Howie's eyes only, and not printed
        (batch / TASKS_MD).write_text(for_howie(stamped(tasks_markdown(every), stamp)))
        print(f"wrote {batch / TASKS_MD}: the per-task tables, for Howie's eyes only (not printed)")
    elif args.per_task:
        print(f"--per-task: {DESCRIBE_MD} of a development batch gives the per-task tables itself")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
