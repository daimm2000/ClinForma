"""The confirmatory analysis of a batch (docs/analysis_plan.md §2-§9 and §14).

    python -m clinforma.eval.confirm BATCH [--runs R] [--interim] [--out DIR] [--s1 DIR] [--s3 DIR]
        [--unresolved LABEL:TASK:RUN ...] [--labels SINGLE FIXED ADAPTIVE] [--list] [--demo-preview]

It reads the batch's score rows (``rows.load_rows``), and when they exist its ``attempts.jsonl`` (the batch
runner's record of every attempt) and ``coverage.jsonl`` (patient-grounded coverage, one object per scored run).
It writes ``confirm.json`` (everything, machine-readable) and ``confirm.md`` (the hypothesis table, the secondary
comparisons and the sensitivity table) into the batch folder or ``--out``; with ``--interim``, ``confirm_interim.*``.
All statistics come from ``eval/analysis.py``.

Which runs are used (plan §2, §9)
- Run indices 0..R-1. With ``lock.json`` in the folder (``eval/lock.py``: the lock of the confirmatory data), R is
  the lock's: ``--runs`` may only repeat it (beyond R the cells are not used, and below R the analysis is not the
  confirmatory one and would overwrite it; ``--interim`` analyses run 0). Without it, R is the largest of 3, 2, 1 for which every cell
  with a lower run index is *settled*: it has a score row, or the attempt log shows that it was attempted (at the
  lock such a cell is a system crash or unresolved), or it is named with ``--unresolved``. ``--interim`` uses run
  0 only, and rows, attempts and coverage of later run indices are dropped as they are read.
- A held-out batch is analysed only once its confirmatory data are locked: without ``lock.json`` in the folder it
  reads, the analysis is refused (exit 3) unless it is ``--interim`` (run 0, plan §14). The lock is taken on the
  batch the runner wrote; ``rescore`` and ``fullscore apply`` copy ``lock.json`` into the folders they write.
- The attempt log's notes (the lock's, ``{"kind": ...}``) are no attempts and are skipped as the log is read
  (``failures.attempt_records``). A line that is not a JSON object (a runner killed while writing it) is passed
  over as the batch runner passes it over, and counted (``attempt_log_lines_skipped``; ``lock.read_log``).
- A system failure is an incorrect, failed run: a row whose ``failure_class`` is ``system_error``, and a cell
  without a row whose last attempt is ``crash_system``. It is left out of the token comparison.
- A task and run index for which a system has no usable cell is dropped for all three systems and listed. A
  task that keeps no run index leaves every analysis. S4 puts back the dropped pairs whose missing cells are all
  unresolved, with those cells counted as incorrect.

The four members (plan §4, §5)
- P: share of correct runs, adaptive minus single, all tasks; claimed above zero.
- H1: over the task's fixed and adaptive runs, the share that run but are wrong before the audit minus the share
  after it; claimed above zero. Extra condition: failed final configs not more than failed configs before. Not
  computed when a row does not record ``audited``.
- H2: mean key-matched recall on underspecified tasks, fixed minus single and adaptive minus single; p is the
  larger p-value and k the smaller k. Extra condition: both differences above zero on ``patient_recall_h2``
  (``coverage.jsonl``) on the same tasks and runs; without that file the condition is "not computed" and a
  rejected H2 is "rejected, condition not computed", never "supported".
- H3: mean log ``tokens_spent``, adaptive minus fixed; claimed below zero, so its split counts the tasks with fewer
  tokens first (fewer-more). Extra condition: the non-inferiority check (``analysis.non_inferior``) on all tasks.
  ``--interim`` gives no non-inferiority verdict.

The clarification measures (plan §3, §5, §6, §11) are defined once, in ``clarification``, and ``describe`` reports
them from it: key-matched recall under any carrying key and under the must-ask key alone, and patient-grounded
recall, each the mean over underspecified tasks of the per-task mean over the runs of H2; and the unscorable
questions of those same runs, per system.

Held-out batches (``rows.is_heldout``) show counts and aggregate results only, on stdout and in both files: no
task id, no per-task value. ``--list`` writes the task lists into the files (never to stdout); the files then say in
their first line (``confirm.json``: its first key) that they are for Howie's eyes only (``rows.FOR_HOWIE``).

Which correctness the rows hold (``fulldata.check``, plan §3): correctness is reported on full MIMIC-IV. A folder
that ``fullscore apply`` wrote holds it, and its results carry no stamp. Any other folder holds correctness on the
demo data and the hidden patients: a held-out one is refused (exit 3, and the message names the commands that score
it on the full data) unless ``--demo-preview`` is given, and for any such folder ``confirm.json`` gets ``"preview"``
as its first key, ``confirm.md`` and stdout start with ``fulldata.PREVIEW_STAMP``. The ``--s1`` and ``--s3`` batches
are checked the same way: one preview among them makes the whole analysis a preview. In a folder scored on the full
data the S2 flags of ``coverage.jsonl`` are used only when the coverage was computed on that folder (``s2a_data``
"full" or "full_s1", ``eval/coverage.py``): records computed on another folder (``fullscore apply`` no longer copies
the source's, an older one did) have S2a and S2b that rest on demo-based statuses. S2a and S2b are then not run, and
the reason names the command that computes them (``s2_not_from_these_rows``).
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

from clinforma.eval import analysis as an
from clinforma.eval import failures, fulldata
from clinforma.eval import lock as data_lock
from clinforma.eval.rows import Cell, cell, for_howie, for_howie_json, is_heldout, load_rows, stamped, stamped_json
from clinforma.eval.stats import quantile

SYSTEMS = ("single", "fixed", "adaptive")
EXIT_REFUSED = 3                    # refused before anything was scored or written (no full-data scores, or no lock)
SYSTEM_FAILURE_CLASSES = ("system_error", "crash_system")
CORRECT, RBW, FAILED = "correct", "runs_but_wrong", "failed"
STATUSES = (CORRECT, RBW, FAILED)
MAX_RUNS = 3
SCORE_UNSCORED = "python experiments/evaluate.py --score-unscored {folder}"    # scores the saved state; no run
INTERIM = "interim, run 1 of 3"
COVERAGE, ATTEMPTS = "coverage.jsonl", "attempts.jsonl"
MEMBERS = ("P", "H1", "H2", "H3")
SENSITIVITY = ("S1", "S2a", "S2b", "S2a+S2b", "S3", "S4")
CLAIMS = {
    "P": "adaptive correct more often than single",
    "H1": "the auditor lowers the runs-but-wrong rate",
    "H2": "fixed and adaptive receive more must-ask answers (key-matched) than single",
    "H3": "adaptive uses fewer tokens than fixed and is not worse in correctness by 20 points or more",
}
S2B_SENTENCE = "more often correct with this simulated user; not shown when answers that were not asked for are discounted"


# ---------------------------------------------------------------------------
# Runs
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Run:
    """One kept cell, as the analysis reads it."""

    label: str
    task_id: str
    run_index: int
    correct: bool
    status: str                     # final status; a system failure is failed
    before: str | None              # status before the audit; None when the row does not record it
    recall: Fraction | None         # key-matched recall, exact
    tokens: float | None            # tokens_spent; None when the run has no token value
    usd: float | None               # list price: usd_list_spent, else (a row scored before it existed) usd_list
    system_failure: bool = False
    at_cap: bool = False            # stopped at the token cap
    unmatched: int | None = None    # questions under an unmatched key
    origin: str = "row"             # row | crash (a system crash without a row) | unresolved (put back by S4)
    recall_one_key: Fraction | None = None      # key-matched recall under the must-ask key alone, exact

    @property
    def cell(self) -> Cell:
        return (self.label, self.task_id, self.run_index)


def exact(x: float | int | Fraction | None) -> Fraction | None:
    """A share stored as a float, back as the exact fraction it was computed from (denominators up to 1000)."""
    if x is None:
        return None
    return Fraction(x).limit_denominator(1000)


def _positive(x) -> float | None:
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and x > 0 else None


SPENT = {"usd_list": "usd_list_spent", "calls": "calls_spent", "llm_seconds": "llm_seconds_spent"}


def spent(row: Mapping, field: str):
    """A cost field of a row without the replays within the run (``scorer._cache_fields``: ``usd_list_spent``,
    ``calls_spent``, ``llm_seconds_spent``), as ``tokens_spent`` leaves them out of the tokens; a row scored before
    that field existed, or whose trace could not be read, gives the metered field."""
    value = row.get(SPENT[field])
    return row.get(field) if value is None else value


def run_from_row(row: Mapping, failure_classes: Sequence[str] = SYSTEM_FAILURE_CLASSES) -> Run:
    """The analysis's view of a score row (plan §3, §9)."""
    label, task, ri = cell(row)
    status = row.get("status")
    if status not in STATUSES:
        status = CORRECT if row.get("correct") else (RBW if row.get("runs") else FAILED)
    correct = bool(row.get("correct"))
    failure = row.get("failure_class") in failure_classes
    if failure:
        correct, status = False, FAILED
    audited = row.get("audited")
    if audited is None:
        before = None
    elif not audited:
        before = status                                      # never audited: the same status before and after
    else:
        pre = row.get("pre_audit_status")
        before = pre if pre in STATUSES else FAILED          # first audited config not saved: failed before
    unmatched = row.get("n_unmatched")
    return Run(label, task, ri, correct, status, before, exact(row.get("recall")), _positive(row.get("tokens_spent")),
               _positive(spent(row, "usd_list")), failure,
               row.get("stopped") == "budget" or row.get("failure_class") == "budget",
               unmatched if isinstance(unmatched, int) else None, recall_one_key=exact(row.get("recall_one_key")))


def _missing_run(c: Cell, origin: str) -> Run:
    """A cell without a row: a system crash (incorrect, failed before and after) or an unresolved cell (S4)."""
    return Run(c[0], c[1], c[2], False, FAILED, FAILED if origin == "crash" else None, None, None, None,
               system_failure=origin == "crash", origin=origin)


def read_jsonl(path: Path) -> list[dict] | None:
    """The objects of a JSON-lines file; None when it does not exist. A line that is not JSON raises."""
    if not path.is_file():
        return None
    out = []
    for i, line in enumerate(path.read_text().splitlines(), 1):
        if line.strip():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError as e:
                raise ValueError(f"{path.name}: line {i} is not JSON ({e.msg})") from e
    return out


def attempt_cells(attempts: Iterable[Mapping], rows: Iterable[Mapping]) -> tuple[set[Cell], set[Cell], set[Cell]]:
    """(crashed, unresolved, unscored): the attempted cells that have no score row, by their last attempt's class.

    ``crash_system`` is a system failure: an incorrect run. Any other last class leaves the cell unresolved at the
    lock (an infrastructure failure, or a rerun not made). ``unscored`` cells are unresolved too, and are also
    returned apart: their saved state should be scored before the analysis. A note in the log (a record with
    ``kind``, such as the lock's) is no attempt of any cell and is skipped (``failures.is_attempt``).
    """
    scored = {cell(r) for r in rows}
    last: dict[Cell, str | None] = {}
    for a in failures.attempt_records(attempts):
        last[(a.get("label") or a.get("system"), a.get("task_id"), a.get("run_index", 0))] = a.get("class")
    open_ = {c: k for c, k in last.items() if c not in scored}
    crashed = {c for c, k in open_.items() if k == "crash_system"}
    return crashed, set(open_) - crashed, {c for c, k in open_.items() if k == "unscored"}


def attempt_sessions(attempts: Iterable[Mapping]) -> list[dict]:
    """The batch's invocations from its attempt log, in order: when each started and ended, and how many attempts
    of each class it made (plan §2: when R is below 3 the report gives the stops and their classes). Counts only; a
    note in the log is no attempt (``failures.is_attempt``)."""
    out: dict[str, dict] = {}
    for a in failures.attempt_records(attempts):
        key = str(a.get("session") or "unknown")
        s = out.setdefault(key, {"session": key, "first": None, "last": None, "attempts": 0, "classes": {}})
        started = a.get("started")
        if isinstance(started, str):
            s["first"] = min(s["first"] or started, started)
            s["last"] = max(s["last"] or started, started)
        s["attempts"] += 1
        cls = str(a.get("class"))
        s["classes"][cls] = s["classes"].get(cls, 0) + 1
    return sorted(out.values(), key=lambda s: s["first"] or "")


def choose_runs(rows: Iterable[Mapping], labels: Sequence[str] = SYSTEMS, settled: Iterable[Cell] = (),
                max_runs: int = MAX_RUNS) -> int:
    """R: the largest of 3, 2, 1 such that every cell with a lower run index is settled (plan §2).

    A cell is settled when it has a row or is named in ``settled`` (crashed and unresolved cells). The tasks are
    those with any settled cell. If run 0 itself is not settled everywhere, R is 1 and its open cells are dropped.
    """
    have = {cell(r) for r in rows if cell(r)[0] in labels} | {c for c in settled if c[0] in labels}
    tasks = {c[1] for c in have}
    for r in range(max_runs, 1, -1):
        if tasks and all((lab, t, i) in have for lab in labels for t in tasks for i in range(r)):
            return r
    return 1


@dataclass
class Selection:
    """The kept cells: every kept task has the same run indices for all three systems."""

    labels: tuple[str, str, str]
    runs: int
    tasks: list[str]                                     # tasks that keep at least one run index, sorted
    underspecified: list[str]                            # kept tasks with must-ask decisions
    cells: dict[tuple[str, str], list[Run]]              # (task, label) -> kept runs, by run index
    dropped: list[tuple[str, int, tuple[str, ...]]]      # (task, run index, labels without a usable cell)
    left_out: list[str]                                  # tasks that keep no run index
    put_back: list[tuple[str, int]]                      # S4: pairs kept with unresolved cells counted incorrect

    def of(self, label: str) -> list[Run]:
        return [r for t in self.tasks for r in self.cells[(t, label)]]


def select(rows: Iterable[Mapping], labels: Sequence[str] = SYSTEMS, runs: int = 1, crashed: Iterable[Cell] = (),
           unresolved: Iterable[Cell] = (), put_back: bool = False,
           failure_classes: Sequence[str] = SYSTEM_FAILURE_CLASSES) -> Selection:
    """The cells of run indices 0..runs-1 that the analysis uses (plan §9).

    ``crashed`` cells without a row are kept as incorrect system failures. A task and run index for which a
    system has no cell is dropped for all three, unless ``put_back`` is set and every missing cell is in
    ``unresolved`` (S4): those cells are then kept as incorrect runs.
    """
    labels = tuple(labels)
    if len(labels) != 3 or len(set(labels)) != 3:
        raise ValueError("three distinct labels: single, fixed, adaptive")
    found: dict[Cell, Run] = {}
    under: set[str] = set()
    for r in rows:
        c = cell(r)
        if c[0] not in labels or not 0 <= c[2] < runs:
            continue
        found[c] = run_from_row(r, failure_classes)
        if r.get("must_ask") or r.get("recall") is not None:
            under.add(c[1])
    for c in crashed:
        if c[0] in labels and 0 <= c[2] < runs and c not in found:
            found[c] = _missing_run(c, "crash")
    open_ = {c for c in unresolved if c[0] in labels and 0 <= c[2] < runs and c not in found}
    every = sorted({c[1] for c in found} | {c[1] for c in open_})
    cells: dict[tuple[str, str], list[Run]] = defaultdict(list)
    dropped, back = [], []
    for t in every:
        for i in range(runs):
            missing = tuple(lab for lab in labels if (lab, t, i) not in found)
            if missing and not (put_back and all((lab, t, i) in open_ for lab in missing)):
                dropped.append((t, i, missing))
                continue
            if missing:
                back.append((t, i))
            for lab in labels:
                cells[(t, lab)].append(found.get((lab, t, i)) or _missing_run((lab, t, i), "unresolved"))
    kept = [t for t in every if (t, labels[0]) in cells]
    return Selection(labels, runs, kept, [t for t in kept if t in under], dict(cells), dropped,
                     [t for t in every if t not in kept], back)


def shares(sel: Selection, label: str, correct: Mapping[Cell, bool] | None = None) -> list[Fraction]:
    """Per kept task, the exact share of the label's runs that are correct (``correct`` overrides cells)."""
    correct = correct or {}
    out = []
    for t in sel.tasks:
        rs = sel.cells[(t, label)]
        out.append(Fraction(sum(1 for r in rs if correct.get(r.cell, r.correct)), len(rs)))
    return out


def _mean(xs: Sequence) -> Fraction | float | None:
    if not xs:
        return None
    if all(isinstance(x, (Fraction, int)) for x in xs):
        return sum(xs, Fraction(0)) / len(xs)
    return sum(float(x) for x in xs) / len(xs)


def _split(values: Sequence) -> tuple[int, int]:
    """The tasks above zero, then below: the claimed way first for a member claimed above zero (plan §14)."""
    return sum(1 for v in values if v > 0), sum(1 for v in values if v < 0)


def _split_fewer(values: Sequence) -> tuple[int, int]:
    """H3's split, the claimed way first (plan §14): the tasks on which the adaptive graph used fewer tokens than the
    fixed workflow (log ratio below zero), then more; confirm.md labels it (fewer-more)."""
    more, fewer = _split(values)
    return fewer, more


# ---------------------------------------------------------------------------
# The four members
# ---------------------------------------------------------------------------

def _p(sel: Selection) -> dict:
    s, _, a = sel.labels
    x, y = shares(sel, a), shares(sel, s)
    values = [p - q for p, q in zip(x, y)]
    p, k = an.sign_flip_p(values)
    d = an.difference(x, y)
    return {"computed": True, "n_tasks": len(values), "per_task": dict(zip(sel.tasks, values)), "p": p, "k": k,
            "estimate": d.mean_difference, "majority_difference": d.majority_difference, "low": d.low,
            "high": d.high, "split": d.split, "table": d.table}


def _h1(sel: Selection) -> dict:
    _, f, a = sel.labels
    runs = sel.of(f) + sel.of(a)
    unknown = sum(1 for r in runs if r.before is None)
    if unknown:
        return {"computed": False, "reason": f"{unknown} fixed or adaptive runs do not record whether they were "
                                             "audited (rescore the batch)"}
    values = []
    for t in sel.tasks:
        rs = sel.cells[(t, f)] + sel.cells[(t, a)]
        values.append(Fraction(sum(r.before == RBW for r in rs) - sum(r.status == RBW for r in rs), len(rs)))
    p, k = an.sign_flip_p(values)
    _, low, high = an.t_interval(values)
    before = {s: sum(1 for r in runs if r.before == s) for s in STATUSES}
    after = {s: sum(1 for r in runs if r.status == s) for s in STATUSES}
    return {"computed": True, "n_tasks": len(values), "n_runs": len(runs), "per_task": dict(zip(sel.tasks, values)),
            "p": p, "k": k, "estimate": _mean(values), "low": low, "high": high, "split": _split(values),
            "before": before, "after": after, "condition": after[FAILED] <= before[FAILED]}


def _recall_means(sel: Selection, field: str = "recall", coverage: Mapping[Cell, Mapping] | None = None):
    """Per underspecified task, each label's mean recall over the runs that have one; tasks where a label has
    none are left out. ``field`` "recall_one_key" reads the recall under the must-ask key alone from the row, and
    any other ``field`` is read from ``coverage``, for the runs that have a key-matched recall (the same tasks and
    runs)."""
    means: dict[str, dict[str, Fraction]] = {}
    left, missing = [], 0
    for t in sel.underspecified:
        m = {}
        for lab in sel.labels:
            vals = []
            for r in sel.cells[(t, lab)]:
                if r.recall is None:
                    continue
                if field == "recall":
                    vals.append(r.recall)
                    continue
                v = r.recall_one_key if field == "recall_one_key" else exact((coverage.get(r.cell) or {}).get(field))
                if v is None:
                    missing += 1
                else:
                    vals.append(v)
            m[lab] = _mean(vals)
        if any(v is None for v in m.values()):
            left.append(t)
        else:
            means[t] = m
    return means, left, missing


def _comparison(means: Mapping[str, Mapping[str, Fraction]], x: str, y: str) -> dict:
    values = [m[x] - m[y] for m in means.values()]
    p, k = an.sign_flip_p(values)
    _, low, high = an.t_interval(values)
    return {"p": p, "k": k, "estimate": _mean(values) if values else None, "low": low, "high": high,
            "split": _split(values), "n_tasks": len(values), "per_task": dict(zip(means, values))}


def _h2(sel: Selection, coverage: Mapping[Cell, Mapping] | None) -> dict:
    s, f, a = sel.labels
    means, left, _ = _recall_means(sel)
    comps = {lab: _comparison(means, lab, s) for lab in (f, a)}
    estimates = [comps[lab]["estimate"] for lab in (f, a)]
    out = {"computed": True, "n_tasks": len(means), "left_out": left, "comparisons": comps,
           "p": max(comps[f]["p"], comps[a]["p"]), "k": min(comps[f]["k"], comps[a]["k"]),
           "estimate": min(estimates) if means else Fraction(0)}
    if coverage is None:
        out["condition"] = {"computed": False, "reason": f"no {COVERAGE}"}
        return out
    pmeans, _, missing = _recall_means(sel, "patient_recall_h2", coverage)
    pmeans = {t: m for t, m in pmeans.items() if t in means}
    if not pmeans:
        out["condition"] = {"computed": False, "reason": "no run has a patient-grounded recall"}
        return out
    diffs = {lab: _mean([m[lab] - m[s] for m in pmeans.values()]) for lab in (f, a)}
    out["condition"] = {"computed": True, "holds": diffs[f] > 0 and diffs[a] > 0, f: diffs[f], a: diffs[a],
                        "n_tasks": len(pmeans), "runs_without_value": missing}
    return out


def _tokens(sel: Selection, label: str, task: str, attr: str = "tokens") -> list[float]:
    return [math.log(getattr(r, attr)) for r in sel.cells[(task, label)]
            if not r.system_failure and getattr(r, attr) is not None]


def _log_ratio(sel: Selection, attr: str) -> dict:
    _, f, a = sel.labels
    log_a, log_f, used, left = [], [], [], []
    for t in sel.tasks:
        la, lf = _tokens(sel, a, t, attr), _tokens(sel, f, t, attr)
        if not la or not lf:
            left.append(t)
            continue
        log_a.append(sum(la) / len(la))
        log_f.append(sum(lf) / len(lf))
        used.append(t)
    values = [x - y for x, y in zip(log_a, log_f)]
    ratio, low, high = an.ratio_interval(log_a, log_f) if values else (None, None, None)
    return {"values": values, "used": used, "left_out": left, "ratio": ratio, "low": low, "high": high}


def _h3(sel: Selection, interim: bool) -> dict:
    s, f, a = sel.labels
    xa, xf = shares(sel, a), shares(sel, f)
    d = an.difference(xa, xf)
    correctness = {"estimate": d.mean_difference, "majority_difference": d.majority_difference, "low": d.low,
                   "high": d.high, "split": d.split, "table": d.table}
    usable = [r for rs in sel.cells.values() for r in rs if not r.system_failure and r.tokens is not None]
    counts = {"system_failures": {lab: sum(1 for r in sel.of(lab) if r.system_failure) for lab in sel.labels},
              "at_cap": {lab: sum(1 for r in sel.of(lab) if r.at_cap) for lab in sel.labels}}
    if not usable:
        return {"computed": False, "reason": "no kept run records tokens_spent (rescore the batch)",
                "difference": correctness, "non_inferior": None if interim else an.non_inferior(xa, xf), **counts}
    tok, usd = _log_ratio(sel, "tokens"), _log_ratio(sel, "usd")
    p, k = an.sign_flip_p(tok["values"])
    return {"computed": True, "n_tasks": len(tok["values"]), "left_out": tok["left_out"],
            "per_task": dict(zip(tok["used"], tok["values"])), "p": p, "k": k,
            "estimate": _mean(tok["values"]) if tok["values"] else 0.0, "split": _split_fewer(tok["values"]),
            "ratio": tok["ratio"], "low": tok["low"], "high": tok["high"],
            "list_price": {"ratio": usd["ratio"], "low": usd["low"], "high": usd["high"], "n_tasks": len(usd["values"])},
            "difference": correctness, "non_inferior": None if interim else an.non_inferior(xa, xf), **counts}


# ---------------------------------------------------------------------------
# Verdicts and sentences (plan §5, §14)
# ---------------------------------------------------------------------------

def _decide(h: dict[str, dict], interim: bool) -> None:
    """Build the members, call ``analysis.decide`` and write verdict, rejected and level into each member."""
    members = []
    for name, claimed in (("P", "above"), ("H1", "above"), ("H2", "above"), ("H3", "below")):
        m = h[name]
        if not m["computed"]:
            m.update(verdict="not computed", rejected=False, level=None)
            continue
        if name == "H1":
            condition = m["condition"]
        elif name == "H2":
            condition = m["condition"].get("holds") if m["condition"]["computed"] else None
        elif name == "H3":
            condition = m["non_inferior"]                    # None in an interim: no verdict on it
        else:
            condition = None
        members.append(an.Member(name, m["p"], m["k"], m["estimate"], claimed, condition))
    for name, dec in an.decide(members).items():
        m = h[name]
        verdict = dec.verdict
        if name == "H2" and verdict == "supported" and not m["condition"]["computed"]:
            verdict = "rejected, condition not computed"
        if interim and verdict == "supported":
            verdict = "rejected in the claimed direction"
        m.update(verdict=verdict, rejected=dec.rejected, level=dec.level)


def _tasks(n: int) -> str:
    return f"{n} task" if n == 1 else f"{n} tasks"


def _pts(x) -> str:
    return "n/a" if x is None else f"{100 * float(x):+.1f}"


def _interval(low, high, unit: str = " points") -> str:
    if low is None or high is None:
        return "no interval (all per-task values equal)" if unit == " points" else "no interval"
    if unit == " points":
        return f"95% interval {_pts(low)} to {_pts(high)} points"
    return f"95% interval {low:.2f} to {high:.2f}"


def _p_text(p) -> str:
    p = Fraction(p)
    return f"p = {float(p):.4f} ({p})" if p.denominator > 1 else f"p = {p}"


def _diff_text(d: Mapping) -> str:
    """Difference (a) with its interval and (b) beside it; says so when (a) and (b) differ in sign."""
    text = (f"difference {_pts(d['estimate'])} points ({_interval(d['low'], d['high'])}; "
            f"tasks solved in most runs {_pts(d['majority_difference'])} points)")
    if d["estimate"] * d["majority_difference"] < 0:
        text += ("; the difference in mean correctness and the difference in tasks solved in most runs have "
                 "opposite signs")
    return text


def _comp_text(c: Mapping) -> str:
    if c["estimate"] is None:
        return "no task"
    interval = (_interval(c["low"], c["high"]) if c["low"] is not None
                else "no interval: every task has this difference")
    return f"{_pts(c['estimate'])} points ({interval}, {_p_text(c['p'])}, split {c['split'][0]}-{c['split'][1]})"


def _ratio_text(m: Mapping) -> str:
    if m.get("ratio") is None:
        return "no ratio (no task with token values for both systems)"
    interval = f"{_interval(m['low'], m['high'], '')}" if m.get("low") is not None else "no interval"
    return f"{m['ratio']:.2f} of the fixed workflow's tokens ({interval})"


def _sentence_p(m: Mapping) -> str:
    d, split = _diff_text(m), f"split {m['split'][0]}-{m['split'][1]}"
    v = m["verdict"]
    if v == "not testable":
        return f"the two systems differed on {_tasks(m['k'])}; fewer than 6 cannot be tested ({d}, {split})"
    if v == "contradicted":
        return f"the data contradict the claim: the single agent was correct more often ({d}, {split})"
    if v == "not rejected":
        return f"we could not distinguish them: {d}, {split}, {_p_text(m['p'])}"
    return f"the adaptive graph was correct more often than the single agent: {d}, {split}, {_p_text(m['p'])}"


def _sentence_h1(m: Mapping) -> str:
    if not m["computed"]:
        return f"not computed: {m['reason']}"
    b, a = m["before"], m["after"]
    counts = (f"runs but wrong {b[RBW]} before the audit and {a[RBW]} after, failed {b[FAILED]} before and "
              f"{a[FAILED]} after, of {m['n_runs']} fixed and adaptive runs")
    est = f"{_pts(m['estimate'])} points ({_interval(m['low'], m['high'])}, split {m['split'][0]}-{m['split'][1]})"
    v = m["verdict"]
    if v == "not testable":
        return (f"not testable with this design: {_tasks(m['k'])} with a non-zero value; fewer than 6 cannot be "
                f"tested; {counts}")
    if v == "contradicted":
        return f"the data contradict the claim: more configs that run but are wrong after the audit; {est}; {counts}"
    if v == "not rejected":
        return f"we could not distinguish them: difference {est}, {_p_text(m['p'])}; {counts}"
    if v == "rejected, condition not met":
        return (f"fewer configs that run but are wrong after the audit, because configs stopped running, not "
                f"because they were repaired: {est}; {counts}")
    return f"the auditor lowered the runs-but-wrong rate by {est}, {_p_text(m['p'])}; {counts}"


def _sentence_h2(m: Mapping, labels: Sequence[str], interim: bool) -> str:
    s, f, a = labels
    c = m["comparisons"]
    both = f"fixed vs single {_comp_text(c[f])}; adaptive vs single {_comp_text(c[a])}"
    v = m["verdict"]
    if v == "not testable":
        return (f"not testable with this design: {c[f]['k']} and {_tasks(c[a]['k'])} with a non-zero difference; "
                f"fewer than 6 cannot be tested; {both}")
    if v == "contradicted":
        return f"the data contradict the claim: {both}"
    if v == "not rejected":
        level = m["level"]
        one = level is not None and sum(1 for lab in (f, a) if float(c[lab]["p"]) <= level) == 1
        if one:
            return (f"only one comparison was rejected: {both}" if interim else f"H2 is not supported: {both}")
        return f"we could not distinguish them: {both}"
    if v == "rejected, condition not met":
        return (f"more must-ask answers received (key-matched); not confirmed when questions are matched by "
                f"their example patient: {both}")
    if v == "rejected, condition not computed":
        return (f"more must-ask answers received (key-matched); the check by example patient was not computed "
                f"({m['condition']['reason']}): {both}")
    return f"both multi-agent systems received more must-ask answers (key-matched) than the single agent: {both}"


def _sentence_h3(m: Mapping, interim: bool) -> str:
    d = m["difference"]
    corr = f"correctness difference {_pts(d['estimate'])} points ({_interval(d['low'], d['high'])})"
    if interim:
        ratio = (f"{m['ratio']:.2f} of the tokens ({_interval(m['low'], m['high'], '')})"
                 if m.get("ratio") is not None else "token ratio not computed")
        return f"{ratio}; {corr}; the non-inferiority check is made on the confirmatory data"
    ni = (f"non-inferiority in correctness {'shown' if m['non_inferior'] else 'not shown'} "
          f"(difference {_pts(d['estimate'])} points, {_interval(d['low'], d['high'])})")
    if not m["computed"]:
        return f"not computed: {m['reason']}; {ni}"
    v = m["verdict"]
    if v == "not testable":
        return (f"token use not testable with this design: {_tasks(m['k'])} with a non-zero difference; fewer "
                f"than 6 cannot be tested ({_ratio_text(m)}); {ni}")
    if v == "not rejected":
        return f"token use could not be distinguished ({_ratio_text(m)}, {_p_text(m['p'])}); {ni}"
    if v == "contradicted":
        return f"the data contradict the claim: the adaptive graph used {_ratio_text(m)}, {_p_text(m['p'])}; {ni}"
    if v == "rejected, condition not met":
        lp = m["list_price"]
        price = (f"list price {lp['ratio']:.2f} of the fixed workflow's ({_interval(lp['low'], lp['high'], '')})"
                 if lp["ratio"] is not None else "list price not recorded")
        return (f"fewer tokens; its correctness relative to the fixed workflow is not established: "
                f"{_ratio_text(m)}, {_p_text(m['p'])}; {price}; {corr}")
    return (f"the adaptive graph used {_ratio_text(m)} and was not worse by 20 points or more in correctness "
            f"(difference {_pts(d['estimate'])} points, {_interval(d['low'], d['high'])})")


def _robust_sentence(name: str, m: Mapping) -> str:
    if m.get("robust") is None:
        return " Robustness not assessed: no sensitivity analysis was run." if m.get("robust_over") == [] else ""
    over = ", ".join(m["robust_over"])
    if m["robust"]:
        return f" Robust: it holds under every sensitivity analysis that was run ({over})."
    what = "difference (a) is not above zero" if name == "P" else "non-inferiority check fails"
    text = f" Not robust: the {what} under {', '.join(m['changed_by'])}."
    if name == "P" and "S2b" in m["changed_by"]:
        text += f" Under S2b: {S2B_SENTENCE}."
    return text


def _robust_status(m: Mapping) -> str:
    if m.get("robust") is None:
        return "; robust: not assessed" if m.get("robust_over") == [] else ""
    return f"; robust: {'yes' if m['robust'] else 'no'}"


def _sentences(h: dict[str, dict], labels: Sequence[str], interim: bool) -> None:
    for name in MEMBERS:
        m = h[name]
        if name == "P":
            text = _sentence_p(m)
        elif name == "H1":
            text = _sentence_h1(m)
        elif name == "H2":
            text = _sentence_h2(m, labels, interim)
        else:
            text = _sentence_h3(m, interim)
        robust = _robust_sentence(name, m)
        if robust:
            text = f"{text}.{robust}"
        m["sentence"] = f"{INTERIM}: {text}" if interim else text


# ---------------------------------------------------------------------------
# Secondary comparisons (plan §6)
# ---------------------------------------------------------------------------

CLARIFICATION_RULE = ("the mean over underspecified tasks of the per-task mean (plan §6), over the runs that have "
                      "a key-matched recall, on the tasks where every system has one: the tasks and runs of H2 "
                      "(§4, §5)")


def clarification(sel: Selection, coverage: Mapping[Cell, Mapping] | None) -> dict:
    """The clarification measures, defined once for ``confirm`` and ``describe`` (plan §3, §4, §5, §6, §11).

    Per system: must-ask answers received (key-matched) under any carrying key and under the must-ask key alone,
    and decisions asked about (patient-grounded recall, from ``coverage``), each the mean over underspecified tasks
    of the per-task mean (§6), over the runs of H2 (``CLARIFICATION_RULE``); and the unscorable questions of those
    same runs (§5: H2's condition is computed on the same tasks and runs, with unscorable questions counted against
    the claim, and their number is reported per system). The questions under unmatched keys, which stand beside the
    key-matched recall (§14), are counted in the same runs, with the runs whose row does not count them. Each measure
    gives its number of tasks: a task where one system lacks the value is left out of that measure. Without
    ``coverage`` the patient-grounded recall and the unscorable questions are None.
    """
    means = _recall_means(sel)[0]
    one = _recall_means(sel, "recall_one_key")[0]
    patient = _recall_means(sel, "patient_recall", coverage)[0] if coverage is not None else None
    out = {"rule": CLARIFICATION_RULE, "n_tasks": len(means), "systems": {}}
    for lab in sel.labels:
        runs = [r for t in means for r in sel.cells[(t, lab)] if r.recall is not None]
        unscorable = ([(coverage.get(r.cell) or {}).get("n_unscorable") for r in runs]
                      if coverage is not None else [])
        out["systems"][lab] = {
            "runs": len(runs),
            "recall_any_key": {"mean": _mean([m[lab] for m in means.values()]), "n_tasks": len(means)},
            "recall_must_ask_key": {"mean": _mean([m[lab] for m in one.values()]), "n_tasks": len(one)},
            "patient_recall": (None if patient is None else
                               {"mean": _mean([m[lab] for m in patient.values()]), "n_tasks": len(patient)}),
            "unscorable_questions": (sum(u for u in unscorable if isinstance(u, int))
                                     if any(isinstance(u, int) for u in unscorable) else None),
            "unmatched_questions": sum(r.unmatched or 0 for r in runs),
            "runs_without_unmatched_count": sum(1 for r in runs if r.unmatched is None),
        }
    return out


def _secondary(sel: Selection, h3: dict, coverage: Mapping[Cell, Mapping] | None) -> dict:
    s, f, a = sel.labels
    acc = {}
    for lab in sel.labels:
        sh = shares(sel, lab)
        low, high = an.accuracy_interval(sh)
        runs = sel.of(lab)
        acc[lab] = {"mean": _mean(sh), "low": low, "high": high, "n_tasks": len(sh),
                    "solved": sum(1 for v in sh if v > Fraction(1, 2)), "runs": len(runs),
                    **{st: sum(1 for r in runs if r.status == st) for st in STATUSES},
                    "system_failures": sum(1 for r in runs if r.system_failure)}
    diffs = {}
    for x, y in ((a, s), (f, s), (a, f)):
        d = an.difference(shares(sel, x), shares(sel, y))
        diffs[f"{x} vs {y}"] = {"estimate": d.mean_difference, "majority_difference": d.majority_difference,
                                "low": d.low, "high": d.high, "split": d.split, "table": d.table,
                                "opposite_signs": d.mean_difference * d.majority_difference < 0}
    means, _, _ = _recall_means(sel)
    clar = clarification(sel, coverage)
    recall = {"n_tasks": len(means), "rule": clar["rule"], "systems": {}, "differences": {}}
    pmeans = _recall_means(sel, "patient_recall", coverage)[0] if coverage is not None else None
    for lab in sel.labels:
        vals = [m[lab] for m in means.values()]
        low, high = an.accuracy_interval(vals)
        c = clar["systems"][lab]
        sys_ = {"mean": _mean(vals), "low": low, "high": high,
                "unmatched_questions": c["unmatched_questions"],                 # in the runs of H2 (§14)
                "runs_without_unmatched_count": c["runs_without_unmatched_count"],
                "runs": c["runs"], "must_ask_key": c["recall_must_ask_key"]}
        if pmeans is not None:
            pv = [m[lab] for m in pmeans.values()]
            pl, ph = an.accuracy_interval(pv)
            sys_["patient_grounded"] = {"mean": _mean(pv), "low": pl, "high": ph, "n_tasks": len(pv)}
            if c["unscorable_questions"] is not None:       # in the runs of H2 (plan §5), as describe counts them
                sys_["unscorable_questions"] = c["unscorable_questions"]
        recall["systems"][lab] = sys_
    for x, y in ((f, s), (a, s), (a, f)):
        c = _comparison(means, x, y)
        recall["differences"][f"{x} vs {y}"] = {k: c[k] for k in ("estimate", "low", "high", "split", "n_tasks")}
    left = h3.get("left_out", [])
    tokens = {"ratio": h3.get("ratio"), "low": h3.get("low"), "high": h3.get("high"),
              "n_tasks": h3.get("n_tasks", 0), "left_out": left, "n_left_out": len(left),
              "list_price": h3.get("list_price"), "systems": {}}
    for lab in sel.labels:
        vals = [r.tokens for r in sel.of(lab) if not r.system_failure and r.tokens is not None]
        tokens["systems"][lab] = {
            "runs": len(vals), "median": quantile(vals, .5) if vals else None,
            "q1": quantile(vals, .25) if vals else None, "q3": quantile(vals, .75) if vals else None,
            "system_failures": h3["system_failures"][lab], "at_cap": h3["at_cap"][lab]}
    return {"accuracy": acc, "differences": diffs, "recall": recall, "tokens": tokens}


# ---------------------------------------------------------------------------
# Sensitivity analyses (plan §8)
# ---------------------------------------------------------------------------

def _view(sel: Selection, override: Mapping[Cell, bool] | None = None) -> dict:
    """What a sensitivity analysis changes: accuracy per system, P's difference and H3's non-inferiority check."""
    if not sel.tasks:
        return {"run": True, "n_tasks": 0, "accuracy": {}, "P": None, "H3_non_inferior": None}
    s, f, a = sel.labels
    sh = {lab: shares(sel, lab, override) for lab in sel.labels}
    d = an.difference(sh[a], sh[s])
    return {"run": True, "n_tasks": len(sel.tasks), "accuracy": {lab: _mean(v) for lab, v in sh.items()},
            "P": {"estimate": d.mean_difference, "low": d.low, "high": d.high, "split": d.split},
            "H3_non_inferior": an.non_inferior(sh[a], sh[f])}


def _changed(sel: Selection, other: Selection) -> list[Cell]:
    mine = {r.cell: r.correct for rs in sel.cells.values() for r in rs}
    theirs = {r.cell: r.correct for rs in other.cells.values() for r in rs}
    return sorted(c for c in mine if c in theirs and mine[c] != theirs[c])


def _with_changes(view: dict, cells: Iterable[Cell], labels: Sequence[str]) -> dict:
    cells = sorted(cells)
    view["changed"] = {lab: sum(1 for c in cells if c[0] == lab) for lab in labels}
    view["changed_runs"] = [list(c) for c in cells]
    return view


def _s2_override(sel: Selection, coverage: Mapping[Cell, Mapping], which: str) -> dict[Cell, bool]:
    """S2a counts possibly lost wrong runs as correct; S2b possibly won correct runs as incorrect. A system
    failure stays incorrect."""
    out = {}
    for rs in sel.cells.values():
        for r in rs:
            c = coverage.get(r.cell)
            if c is None or r.system_failure or r.origin != "row":
                continue
            if which in ("S2a", "S2a+S2b") and c.get("s2a") and not r.correct:
                out[r.cell] = True
            if which in ("S2b", "S2a+S2b") and c.get("s2b") and r.correct:
                out[r.cell] = False
    return out


@dataclass
class Inputs:
    """What one batch folder gives the analysis."""

    rows: list[dict]
    crashed: set[Cell]
    unresolved: set[Cell]
    unscored: set[Cell]
    sessions: list[dict] | None = None              # attempt_sessions of the attempt log; None without one
    coverage: list[dict] | None = None              # the objects of coverage.jsonl; None without one
    attempt_lines_skipped: int = 0                  # lines of the attempt log that are no JSON object (lock.read_log)
    not_scored: set[Cell] = field(default_factory=set)  # crashed cells whose saved state could not be scored
    runs: int | None = None                         # R of the read: crashed cells of a run index of R or more unscored

    @property
    def crash_not_scored(self) -> int:
        """The number of crashed cells whose saved state could not be scored (``crash_rows``)."""
        return len(self.not_scored)

    @property
    def score_rows(self) -> list[dict]:
        """The rows of scores.jsonl, without those scored here from a crashed cell's saved state (``crash_rows``)."""
        return score_rows(self.rows)


def _sensitivity(sel: Selection, inputs: Inputs, coverage: Mapping[Cell, Mapping] | None,
                 s1: Inputs | None, s3: Inputs | None, interim: bool = False, s2_reason: str | None = None) -> dict:
    out: dict[str, dict] = {"frozen": _view(sel)}
    labels, runs = sel.labels, sel.runs
    for name, other, flag in (("S1", s1, "--s1"), ("S3", s3, "--s3")):
        if other is None:
            out[name] = {"run": False, "reason": f"not run (no {flag} batch)"}
            continue
        osel = select(other.rows, labels, runs, other.crashed, other.unresolved)
        out[name] = _with_changes(_view(osel), _changed(sel, osel), labels)
        out[name]["n_dropped"] = len(osel.dropped)
        if name == "S3" and osel.tasks:          # plan §8: every table on the corrected references, beside these
            # The recall measures and the S2 flags are the frozen batch's (plan §8, S3): the corrected copy keeps the
            # frozen alternatives/, so coverage computed against the corrected reference.yaml would not be the
            # comparison the plan defines. A coverage.jsonl of the S3 batch is therefore not used.
            frozen = list(coverage.values()) if coverage is not None else None
            full = analyse(other.rows, labels=labels, runs=runs, crashed=other.crashed, unresolved=other.unresolved,
                           coverage=frozen, interim=interim, run0_beside=False)
            out[name]["tables"] = {"hypotheses": full["hypotheses"], "secondary": full["secondary"]}
            out[name]["coverage"] = ("the frozen batch's" if frozen is not None else f"none (no {COVERAGE})") + (
                f"; the S3 batch's own {COVERAGE} is not used" if other.coverage is not None else "")
    for name in ("S2a", "S2b", "S2a+S2b"):
        if coverage is None or s2_reason is not None:
            out[name] = {"run": False, "reason": s2_reason or f"not computed (no {COVERAGE})"}
            continue
        override = _s2_override(sel, coverage, name)
        out[name] = _with_changes(_view(sel, override), override, labels)
    with_row = {cell(r) for r in inputs.rows}
    if not any(c[0] in labels and c[2] < runs and c not in with_row for c in inputs.unresolved):
        out["S4"] = {"run": False, "reason": "not run (no unresolved cell)"}
    else:
        s4 = select(inputs.rows, labels, runs, inputs.crashed, inputs.unresolved, put_back=True)
        cells = [r.cell for rs in s4.cells.values() for r in rs if r.origin == "unresolved"]
        out["S4"] = _with_changes(_view(s4), cells, labels)
        out["S4"]["put_back"] = len(s4.put_back)
    return out


def _robust(h: dict[str, dict], sens: dict, interim: bool) -> None:
    """The word robust (plan §8): for a supported P, (a) stays above zero in every analysis that was run; for a
    supported H3, the non-inferiority check passes in each. Not given for anything else, nor in an interim. When
    no sensitivity analysis was run, ``robust`` is None and ``robust_over`` is empty: robustness was not assessed."""
    tests = {"P": lambda v: v["P"] is not None and v["P"]["estimate"] > 0,
             "H3": lambda v: v["H3_non_inferior"] is True}
    for name in MEMBERS:
        m = h[name]
        m["robust"] = m["robust_over"] = m["changed_by"] = None
        if name in tests and not interim and m["verdict"] == "supported":
            ran = [s for s in SENSITIVITY if sens[s]["run"]]
            m["robust_over"] = ran
            m["changed_by"] = [s for s in ran if not tests[name](sens[s])]
            m["robust"] = not m["changed_by"] if ran else None        # no analysis was run: not assessed


# ---------------------------------------------------------------------------
# The whole analysis
# ---------------------------------------------------------------------------

def analyse(rows: Sequence[Mapping], *, labels: Sequence[str] = SYSTEMS, runs: int | None = None,
            crashed: Iterable[Cell] = (), unresolved: Iterable[Cell] = (), unscored: Iterable[Cell] = (),
            coverage: Sequence[Mapping] | None = None, interim: bool = False,
            s1_rows: Sequence[Mapping] | Inputs | None = None, s3_rows: Sequence[Mapping] | Inputs | None = None,
            run0_beside: bool = True, s2_reason: str | None = None, not_scored: Iterable[Cell] = ()) -> dict:
    """Everything of plan §4-§8 for one set of score rows. Values that are shares stay exact fractions.

    ``crashed`` and ``unresolved`` name cells without a row (``attempt_cells``); ``coverage`` holds the objects
    of ``coverage.jsonl``; ``s1_rows`` and ``s3_rows`` the rows of the S1 and S3 batches. With ``interim`` only
    run 0 is used and no non-inferiority verdict, no "supported" and no "robust" are given. ``s2_reason``, when
    given, says why S2a and S2b are not run although ``coverage`` exists (``s2_not_from_these_rows``).
    ``not_scored`` names the crashed cells whose saved state could not be scored (``Inputs.not_scored``).

    The crashed cells are counted as the analysis counts them (plan §9): ``crashed_from_state``,
    ``crashed_without_row`` and ``crashed_before_unknown`` count those it keeps, and ``crashed_dropped`` those
    below R in a dropped task and run index pair (every pair of a task left out is one), which no table counts.
    """
    labels = tuple(labels)
    if interim:
        if runs not in (None, 1):
            raise ValueError("--interim uses run 0 only (R = 1)")
        runs = 1
    crashed, unresolved, unscored = set(crashed), set(unresolved), set(unscored)
    rows = [r for r in rows if cell(r)[0] in labels]
    rule = "given"
    if runs is None:
        runs, rule = choose_runs(rows, labels, crashed | unresolved), "largest R whose cells are all settled"
    if runs < 1:
        raise ValueError("R must be at least 1")
    if interim:
        rule = "interim: run 0 only"
    inputs = Inputs(list(rows), crashed, unresolved, unscored)
    sel = select(rows, labels, runs, crashed, unresolved)
    if not sel.tasks:
        raise ValueError("no task keeps a run index for all three systems")
    cov = {cell(c): c for c in coverage} if coverage is not None else None
    h = {"P": _p(sel), "H1": _h1(sel), "H2": _h2(sel, cov), "H3": _h3(sel, interim)}
    for name in MEMBERS:
        h[name]["claim"] = CLAIMS[name]
    _decide(h, interim)

    def as_inputs(x):
        if x is None or isinstance(x, Inputs):
            return x
        return Inputs([r for r in x if cell(r)[0] in labels], set(), set(), set())

    sens = _sensitivity(sel, inputs, cov, as_inputs(s1_rows), as_inputs(s3_rows), interim, s2_reason)
    _robust(h, sens, interim)
    _sentences(h, labels, interim)
    kept = sum(len(v) for v in sel.cells.values())
    kept_cells = {r.cell for rs in sel.cells.values() for r in rs}
    by_cell = {cell(r): r for r in rows}
    from_state = {c for c, r in by_cell.items() if r.get(CRASH_FROM_STATE) and 0 <= c[2] < runs}
    without = {c for c in crashed if c[0] in labels and 0 <= c[2] < runs and c not in by_cell}

    def per_label(cells: Iterable[Cell]) -> dict[str, int]:
        cells = list(cells)
        return {lab: sum(1 for c in cells if c[0] == lab) for lab in labels}

    out = {
        "interim": interim, "labels": dict(zip(SYSTEMS, labels)), "runs": runs, "runs_rule": rule,
        "n_tasks": len(sel.tasks), "n_underspecified": len(sel.underspecified), "n_cells": kept,
        "tasks": sel.tasks, "dropped": [[t, i, list(m)] for t, i, m in sel.dropped], "n_dropped": len(sel.dropped),
        "left_out": sel.left_out, "n_left_out": len(sel.left_out),
        "system_failures": {lab: sum(1 for r in sel.of(lab) if r.system_failure) for lab in labels},
        "crashed_without_row": per_label(without & kept_cells),
        "crashed_from_state": per_label(from_state & kept_cells),
        "crashed_before_unknown": per_label(c for c in from_state & kept_cells if by_cell[c].get("audited")
                                            and by_cell[c].get("pre_audit_status") is None),
        "crashed_dropped": per_label((from_state | without) - kept_cells),
        "crash_states_not_scored": sum(1 for c in set(not_scored) if c in without & kept_cells),
        "unresolved": {lab: sum(1 for c in unresolved if c[0] == lab and c[2] < runs) for lab in labels},
        "unscored": sum(1 for c in unscored if c[2] < runs),
        "dropped_cells": _dropped_cells(sel, rows),
        "hypotheses": h,
        "secondary": _secondary(sel, h["H3"], cov),
        "sensitivity": sens,
    }
    if run0_beside and not interim and 1 < runs < MAX_RUNS:
        # run 0 alone is not the confirmatory data (plan §14): interim words, no non-inferiority verdict
        out["run0"] = analyse(rows, labels=labels, runs=1, crashed=crashed, unresolved=unresolved, coverage=coverage,
                              interim=True, run0_beside=False)["hypotheses"]
    return out


def _dropped_cells(sel: Selection, rows: Sequence[Mapping]) -> dict:
    """Per system, the cells of the dropped pairs, and the tokens of those that have a row (plan §8, S4)."""
    by_cell = {cell(r): r for r in rows}
    out = {}
    for lab in sel.labels:
        cs = [(lab, t, i) for t, i, _ in sel.dropped]
        with_row = [by_cell[c] for c in cs if c in by_cell]
        out[lab] = {"cells": len(cs), "with_row": len(with_row),
                    "tokens_of_rows": sum(r.get("tokens_spent") or 0 for r in with_row)}
    return out


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------

_TASK_KEYS = ("tasks", "dropped", "left_out", "per_task", "changed_runs")


def redact(obj):
    """The result without anything that names a task: lists become absent (their counts stay), per-task values go."""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k in _TASK_KEYS:
                continue
            out[k] = redact(v)
        if "left_out" in obj and isinstance(obj["left_out"], list) and "n_left_out" not in obj:
            out["n_left_out"] = len(obj["left_out"])
        return out
    if isinstance(obj, list):
        return [redact(v) for v in obj]
    return obj


def jsonable(obj):
    """Fractions as floats with an exact string beside them (``<key>_exact``); tuples as lists; nan as null."""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            out[str(k)] = jsonable(v)
            if isinstance(v, Fraction):
                out[f"{k}_exact"] = str(v)
        return out
    if isinstance(obj, (list, tuple)):
        return [jsonable(v) for v in obj]
    if isinstance(obj, Fraction):
        return float(obj)
    if isinstance(obj, float) and math.isnan(obj):
        return None
    return obj


def _pct(x) -> str:
    return "n/a" if x is None else f"{100 * float(x):.1f}%"


def _level(x) -> str:
    return "-" if x is None else f"{x:.4f}"


def _table_row(name: str, m: Mapping, labels: Sequence[str]) -> list[str]:
    if not m["computed"]:
        return [f"| {name} | {m['claim']} | - | - | - | - | - | - | not computed |"]
    if name == "P":
        tasks = f"{m['n_tasks']}; split {m['split'][0]}-{m['split'][1]}"
        est, iv = f"{_pts(m['estimate'])} pts (b: {_pts(m['majority_difference'])})", _interval(m["low"], m["high"])
    elif name == "H1":
        tasks = f"{m['n_tasks']}; split {m['split'][0]}-{m['split'][1]}"
        est, iv = f"{_pts(m['estimate'])} pts", _interval(m["low"], m["high"])
    elif name == "H2":
        tasks = f"{m['n_tasks']} underspecified"
        est, iv = f"min {_pts(m['estimate'])} pts", "see the two comparisons"
    else:
        tasks = f"{m['n_tasks']}; split {m['split'][0]}-{m['split'][1]} (fewer-more)"
        est = f"ratio {m['ratio']:.2f}" if m.get("ratio") is not None else "n/a"
        iv = _interval(m["low"], m["high"], "") if m.get("low") is not None else "no interval"
    lines = [f"| {name} | {m['claim']} | {tasks} | {m['k']} | {est} | {iv} | {_p_text(m['p'])} | "
             f"{_level(m['level'])} | {m['verdict']} |"]
    if name == "H2":
        s, f, a = labels
        for lab in (f, a):
            c = m["comparisons"][lab]
            iv = _interval(c["low"], c["high"]) if c["low"] is not None else "no interval (equal values)"
            lines.append(f"| H2 {lab} vs {s} | | {c['n_tasks']}; split {c['split'][0]}-{c['split'][1]} | {c['k']} | "
                         f"{_pts(c['estimate'])} pts | {iv} | {_p_text(c['p'])} | | |")
    return lines


def _hypothesis_table(h: Mapping, labels: Sequence[str], interim: bool) -> list[str]:
    head = "Verdict (interim, run 1 of 3)" if interim else "Verdict"
    lines = ["| Member | Claim | Tasks | Non-zero (k) | Estimate | Interval | p | Holm level | " + head + " |",
             "|---|---|---|---|---|---|---|---|---|"]
    for name in MEMBERS:
        lines += _table_row(name, h[name], labels)
    return lines


def _accuracy_table(sec: Mapping, labels: Sequence[str]) -> list[str]:
    lines = ["| System | Tasks | Mean share correct | 95% interval (Wilson, n = tasks) | Solved (most runs) | Runs | "
             "Correct / runs but wrong / failed | System failures |", "|---|---|---|---|---|---|---|---|"]
    for lab in labels:
        x = sec["accuracy"][lab]
        lines.append(f"| {lab} | {x['n_tasks']} | {_pct(x['mean'])} | {_pct(x['low'])} to {_pct(x['high'])} | "
                     f"{x['solved']} of {x['n_tasks']} | {x['runs']} | {x[CORRECT]} / {x[RBW]} / {x[FAILED]} | "
                     f"{x['system_failures']} |")
    return lines


def _crash_text(res: Mapping) -> str:
    """The crashed cells (system failures without a score row, plan §9) that the analysis counts: those scored from
    their saved state and those without one; then those it does not count, in dropped task and run index pairs.
    Empty when there is none."""
    def n_cells(n: int) -> str:
        return f"{n} crashed cell{'' if n == 1 else 's'}"

    scored = sum((res.get("crashed_from_state") or {}).values())
    without = sum((res.get("crashed_without_row") or {}).values())
    unknown = sum((res.get("crashed_before_unknown") or {}).values())
    dropped = sum((res.get("crashed_dropped") or {}).values())
    parts = []
    if scored:
        parts.append(f"{n_cells(scored)} {'was' if scored == 1 else 'were'} scored from "
                     f"{'its' if scored == 1 else 'their'} saved state: the recall and the status before the audit "
                     "come from it, and the run counts as failed and incorrect"
                     + (f" ({unknown} of them audited, whose status before the audit is not evaluated in a folder "
                        "scored on the full data and counts as failed)" if unknown else ""))
    if without:
        not_scored = res.get("crash_states_not_scored") or 0
        parts.append(f"{n_cells(without)} {'has' if without == 1 else 'have'} no saved state"
                     + (f" or one that could not be scored ({not_scored})" if not_scored else "")
                     + ": failed before and after the audit, without a recall")
    if dropped:
        parts.append(f"{n_cells(dropped)} "
                     + ("falls in a dropped task and run index pair and is" if dropped == 1 else
                        "fall in dropped task and run index pairs and are") + " not counted")
    return ("; ".join(parts) + " (analysis plan §3, §9).") if parts else ""


def markdown(res: Mapping, title: str = "") -> str:
    """confirm.md: the hypothesis table and sentences, the secondary comparisons, the sensitivity table."""
    labels = tuple(res["labels"][k] for k in SYSTEMS)
    s, f, a = labels
    interim = res["interim"]
    h, sec, sens = res["hypotheses"], res["secondary"], res["sensitivity"]
    show = "tasks" in res
    L = [f"# {'Interim analysis (run 1 of 3)' if interim else 'Confirmatory analysis'}{': ' + title if title else ''}",
         "",
         f"Run indices 0 to {res['runs'] - 1} (R = {res['runs']}; {res['runs_rule']}). Tasks: {res['n_tasks']} "
         f"({res['n_underspecified']} underspecified), {res['n_cells']} cells. Dropped task and run index pairs: "
         f"{res['n_dropped']}; tasks left out: {res['n_left_out']}. System failures (incorrect, no tokens): "
         + ", ".join(f"{lab} {res['system_failures'][lab]}" for lab in labels)
         + ". Unresolved cells: " + ", ".join(f"{lab} {res['unresolved'][lab]}" for lab in labels) + "."]
    crash = _crash_text(res)
    if crash:
        L.append("\n" + crash)
    if res["unscored"]:
        if res.get("lock"):         # nothing is scored after the lock (plan §2): they stay unresolved (§9)
            text = "the confirmatory data were locked before they were scored, so they count as unresolved"
        else:
            text = "score them from their saved state: " + res.get("score_unscored", SCORE_UNSCORED.format(folder="<folder>"))
        L.append(f"\n{res['unscored']} cells ended unscored and have no row: {text}.")
    skipped = res.get("attempt_log_lines_skipped")
    if skipped:
        L.append(f"\n{skipped} line{'' if skipped == 1 else 's'} of {ATTEMPTS} "
                 + ("is not a JSON object" if skipped == 1 else "are not JSON objects")
                 + " (a runner killed while writing) and passed over, as the batch runner passes "
                 + ("it" if skipped == 1 else "them") + " over.")
    if show and res["dropped"]:
        L.append("\nDropped: " + "; ".join(f"{t} run {i} (no cell for {', '.join(m)})" for t, i, m in res["dropped"]))
    if show and res["left_out"]:
        L.append("\nLeft out: " + ", ".join(res["left_out"]))
    if not interim and res["runs"] < MAX_RUNS:
        log = res.get("attempt_log")
        L.append(f"\nR is below {MAX_RUNS}: the report gives the dates and classes of the stops from the attempt log, "
                 "and the run-0 results beside these." + ("" if log else " This batch has no attempt log."))
        if log:
            L += ["", "| Invocation | First attempt started | Last attempt started | Attempts | Classes |",
                  "|---|---|---|---|---|"]
            L += [f"| {i} | {x['first']} | {x['last']} | {x['attempts']} | "
                  + ", ".join(f"{k} {n}" for k, n in sorted(x["classes"].items())) + " |" for i, x in enumerate(log, 1)]
    L += ["", "## Hypotheses", ""] + _hypothesis_table(h, labels, interim) + [""]
    for name in MEMBERS:
        L.append(f"- **{name}**: {h[name]['sentence']}")
    h2_left = h["H2"].get("left_out")
    if show and h2_left:
        L.append(f"\nH2 leaves out (a system has no recall on them): {', '.join(h2_left)}")
    if "run0" in res:
        L += ["", f"### Run 0 alone ({INTERIM}: not confirmatory)", "",
              "Run 0 alone is not the confirmatory data (analysis plan §14): its verdicts are worded as the interim "
              "analysis words them, and its non-inferiority check is not made.", ""]
        L += _hypothesis_table(res["run0"], labels, True)
    if show:
        L += ["", "### Per-task values", "",
              f"| Task | P | H1 | H2 {f} vs {s} | H2 {a} vs {s} | H3 log ratio |", "|---|---|---|---|---|---|"]
        for t in res["tasks"]:
            def v(m, key=None):
                d = (m.get("per_task") if key is None else m["comparisons"][key].get("per_task")) or {}
                return "-" if t not in d else (str(d[t]) if isinstance(d[t], Fraction) else f"{d[t]:+.3f}")
            h2 = h["H2"] if h["H2"]["computed"] else None
            L.append(f"| {t} | {v(h['P'])} | {v(h['H1']) if h['H1']['computed'] else '-'} | "
                     f"{v(h2, f) if h2 else '-'} | {v(h2, a) if h2 else '-'} | "
                     f"{v(h['H3']) if h['H3']['computed'] else '-'} |")

    L += ["", "## Secondary comparisons", "", "Estimates and intervals only; no claim rests on these.", ""]
    L += _accuracy_table(sec, labels)
    L += ["", "| Difference in correctness | (a) mean | (b) solved | 95% interval | Split (higher-lower) | "
              "Majority table (both, first only, second only, neither) |", "|---|---|---|---|---|---|"]
    for name, d in sec["differences"].items():
        note = "; (a) and (b) have opposite signs" if d["opposite_signs"] else ""
        L.append(f"| {name} | {_pts(d['estimate'])} | {_pts(d['majority_difference'])} | "
                 f"{_pts(d['low'])} to {_pts(d['high'])}{note} | {d['split'][0]}-{d['split'][1]} | "
                 f"{', '.join(map(str, d['table']))} |")
    rec = sec["recall"]
    L += ["", f"Must-ask answers received (key-matched), over {rec['n_tasks']} underspecified tasks: "
              f"{rec.get('rule', CLARIFICATION_RULE)}. Unscorable questions and questions under unmatched keys are "
              "counted in the same runs.", "",
          "| System | Mean | 95% interval (Wilson, n = tasks) | Under the must-ask key alone | "
          "Questions under unmatched keys | Decisions asked about (by example patient) | Unscorable questions |",
          "|---|---|---|---|---|---|---|"]
    for lab in labels:
        x = rec["systems"][lab]
        pg = x.get("patient_grounded")
        pg_text = f"{_pct(pg['mean'])} ({_pct(pg['low'])} to {_pct(pg['high'])})" if pg else f"not computed (no {COVERAGE})"
        one = x.get("must_ask_key") or {}
        one_text = f"{_pct(one['mean'])} ({one['n_tasks']} tasks)" if one.get("mean") is not None else "not recorded"
        L.append(f"| {lab} | {_pct(x['mean'])} | {_pct(x['low'])} to {_pct(x['high'])} | {one_text} | "
                 f"{x['unmatched_questions']} | {pg_text} | {x.get('unscorable_questions', 'n/a')} |")
    L += ["", "| Difference in recall | Mean | 95% interval (t, over tasks) | Split |", "|---|---|---|---|"]
    for name, d in rec["differences"].items():
        iv = (f"{_pts(d['low'])} to {_pts(d['high'])}" if d["low"] is not None
              else "no interval: every task has this difference")
        L.append(f"| {name} | {_pts(d['estimate'])} | {iv} | {d['split'][0]}-{d['split'][1]} |")
    tok = sec["tokens"]
    ratio = (f"{tok['ratio']:.2f} ({_interval(tok['low'], tok['high'], '')})" if tok["ratio"] is not None
             else "not computed")
    lp = tok.get("list_price") or {}
    lp_text = f"{lp['ratio']:.2f} ({_interval(lp.get('low'), lp.get('high'), '')})" if lp.get("ratio") else "n/a"
    L += ["", f"Tokens (tokens_spent), geometric-mean ratio {a} to {f}: {ratio}, over {tok['n_tasks']} tasks "
              f"({tok['n_left_out']} left out"
              + (f": {', '.join(tok['left_out'])}" if show and tok.get("left_out") else "")
              + f"). List-price ratio: {lp_text}.", "",
          "| System | Runs with a token value | Median per run | Quartiles | System failures left out | "
          "Runs stopped at the cap |", "|---|---|---|---|---|---|"]
    for lab in labels:
        x = tok["systems"][lab]
        med = "n/a" if x["median"] is None else f"{x['median']:,.0f}"
        qs = "n/a" if x["q1"] is None else f"{x['q1']:,.0f} to {x['q3']:,.0f}"
        L.append(f"| {lab} | {x['runs']} | {med} | {qs} | {x['system_failures']} | {x['at_cap']} |")
    dc = res["dropped_cells"]
    if res["n_dropped"]:
        L += ["", "Dropped cells per system (left out of recall and tokens): " + "; ".join(
            f"{lab} {dc[lab]['cells']} ({dc[lab]['with_row']} with a row, {dc[lab]['tokens_of_rows']:,} tokens; "
            "the tokens of attempts without a row are not recorded)" for lab in labels)]

    L += ["", "## Sensitivity analyses", "",
          f"| Analysis | Status | Runs changed ({', '.join(labels)}) | Accuracy ({', '.join(labels)}) | "
          f"P: (a) {a} - {s} | H3 non-inferiority |", "|---|---|---|---|---|---|"]
    for name in ("frozen",) + SENSITIVITY:
        v = sens[name]
        if not v["run"]:
            L.append(f"| {name} | {v['reason']} | | | | |")
            continue
        changed = " / ".join(str(v["changed"][lab]) for lab in labels) if "changed" in v else "-"
        acc = " / ".join(_pct(v["accuracy"].get(lab)) for lab in labels)
        pv = v["P"]
        p_text = "n/a" if pv is None else f"{_pts(pv['estimate'])} ({_pts(pv['low'])} to {_pts(pv['high'])})"
        ni = "not given (interim)" if interim else ("shown" if v["H3_non_inferior"] else "not shown")
        L.append(f"| {name} | run | {changed} | {acc} | {p_text} | {ni} |")
    if show:
        for name in SENSITIVITY:
            v = sens[name]
            if v["run"] and v.get("changed_runs"):
                L.append(f"\n{name} changed: " + "; ".join(f"{lab} {t} run {i}" for lab, t, i in v["changed_runs"]))
    s3 = sens["S3"].get("tables")
    if s3:
        L += ["", "### S3: the tables on the corrected references", "",
              "A sensitivity analysis: the verdicts above, on the frozen references, stand.", ""]
        L += _hypothesis_table(s3["hypotheses"], labels, interim) + [""]
        L += [f"- **{name}**: {s3['hypotheses'][name]['sentence']}" for name in MEMBERS] + [""]
        L += _accuracy_table(s3["secondary"], labels)
    if not interim:
        for name in ("P", "H3"):
            m = h[name]
            if m["robust"] is None and m.get("robust_over") != []:
                L.append(f"\n{name}: the word robust does not apply (verdict: {m['verdict']}).")
            else:
                L.append(f"\n{name}:{_robust_sentence(name, m)}")
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

def s2_not_from_these_rows(batch: Path, coverage: Sequence[Mapping] | None, full_data: bool) -> str | None:
    """Why the S2 flags of ``coverage.jsonl`` may not be used for this folder's rows, or None when they may.

    ``s2a`` and ``s2b`` read the status of the run's row (``eval/coverage.py``), and in a folder scored on the full
    data S2a also needs the full data's condition (plan §8). Records computed on the folder that ``fullscore apply``
    read, whose statuses are the demo data's, say ``s2a_data`` "demo" (or nothing, from before the field); an older
    apply copied them into its folder, and apply now leaves them behind. They are not used here: S2a and S2b are then
    not run, and the reason names the command that computes the records on this folder. The recall measures and H2's
    condition do not read the status, so they are used either way.
    """
    if not full_data or coverage is None:
        return None
    if all(str(c.get("s2a_data") or "").startswith("full") for c in coverage if not c.get("state_missing")):
        return None
    return (f"not run ({COVERAGE} was computed on demo-based statuses, not on this folder's full-data rows: "
            f"python -m clinforma.eval.coverage {data_lock.show(batch)})")


CRASH_FROM_STATE = "scored_from_crash"
"""The key of a row that ``read_batch`` scored from the saved state of a crashed cell (``crash_rows``). No
scores.jsonl holds such a row: the batch runner writes none for a run that crashed (failure class crash_system)."""


def score_rows(rows: Iterable[Mapping]) -> list[dict]:
    """``rows`` without those scored from a crashed cell's saved state: the rows that scores.jsonl holds, which the
    checks of the folder itself read (``fulldata.check``, ``is_heldout``)."""
    return [r for r in rows if not r.get(CRASH_FROM_STATE)]


def score_crashed(run_dir: Path, task_dir: Path, spans, before_audit: bool) -> dict:
    """The score row of one crashed run's saved state (``scorer.score_run`` with ``crashed``): failed and not correct,
    with its questions, its cost and, unless ``before_audit`` is False, its status before the audit."""
    from clinforma.eval.check_task import load_task
    from clinforma.eval.scorer import score_run
    from clinforma.state import RunState

    score = score_run(load_task(task_dir), RunState.load(run_dir), spans, crashed=True, before_audit=before_audit)
    return score.model_dump(mode="json", exclude={"details"})


CRASH_SCORES = "crash_scores.jsonl"
"""The rows scored from crashed cells' saved states (``crash_rows``), in the batch folder, one JSON object a line:
the state's ``run_id``, ``scored_at``, what scored it (``scorer``: the commit of the code and the es-aces version),
on what (``data``: the sha256 of the run folder and of the task folder, the task folder, the demo data when the
status before the audit was evaluated on it, the demo spans left out), ``before_audit``, and the ``row``. A state is
scored once: every later read of the folder takes its stored row, as every other row is fixed in scores.jsonl, so
the analysis does not change with the scorer, the demo data or the saved states of the environment that reads the
folder. In a held-out batch the file names held-out tasks: its first line is ``{"for_howies_eyes": FOR_HOWIE}``
(``rows.FOR_HOWIE``), and git ignores the file in every batch folder (CLAUDE.md hard rule 2)."""

_CRASH_WARNED: set[tuple[str, str]] = set()
"""(batch folder, message) pairs that this process has already printed on stderr (``_warn_crash``)."""


def _warn_crash(batch: Path, text: str) -> None:
    """One line on stderr about the crashed cells of a batch, once a process: counts only (CLAUDE.md hard rule 2)."""
    key = (str(Path(batch).resolve()), text)
    if key in _CRASH_WARNED:
        return
    _CRASH_WARNED.add(key)
    print(f"warning: {data_lock.show(batch)}: {text}", file=sys.stderr)


def _sha256(path: Path) -> str | None:
    """The sha256 of a file; of a folder, that of its files' ``shasum -a 256`` lines (without ``.DS_Store``); None
    when there is neither."""
    import hashlib

    if path.is_file():
        h = hashlib.sha256()
        with path.open("rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                h.update(block)
        return h.hexdigest()
    if path.is_dir():
        lines = "".join(f"{_sha256(p)}  {p.relative_to(path).as_posix()}\n" for p in sorted(path.rglob("*"))
                        if p.is_file() and p.name != ".DS_Store")
        return hashlib.sha256(lines.encode()).hexdigest()
    return None


_IDENTITY: dict = {}
"""What this process scores with, computed once: the code's commit, the es-aces version, the demo data's sha256."""


def _scorer_identity() -> dict:
    if "scorer" not in _IDENTITY:
        from importlib.metadata import PackageNotFoundError, version

        from clinforma.eval.fullscore import code_commit
        try:
            aces = version("es-aces")
        except PackageNotFoundError:
            aces = None
        _IDENTITY["scorer"] = {"code": code_commit(), "es_aces": aces}
    return _IDENTITY["scorer"]


def _demo_identity() -> dict:
    from clinforma.paths import demo_data_path

    path = demo_data_path()
    try:
        st = path.stat()
        key = (str(path.resolve()), st.st_size, st.st_mtime_ns)
    except OSError:
        return {"path": data_lock.show(path), "sha256": None}
    if _IDENTITY.get("demo", (None,))[0] != key:
        _IDENTITY["demo"] = (key, _sha256(path))
    return {"path": data_lock.show(path), "bytes": key[1], "sha256": _IDENTITY["demo"][1]}


def _crash_record(run_id: str, row: dict, run_dir: Path, task_dir: Path, spans, before_audit: bool) -> dict:
    """The line of ``CRASH_SCORES`` for one row scored from a crashed cell's saved state."""
    from datetime import datetime

    data = {"state": _sha256(run_dir), "task_folder": data_lock.show(task_dir), "task": _sha256(task_dir),
            "demo_data": _demo_identity() if before_audit else None,
            "excluded_demo_spans": [sp.to_json() for sp in spans]}
    return {"run_id": run_id, "scored_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "scorer": _scorer_identity(), "data": data, "before_audit": before_audit, "row": row}


def stored_crash_rows(batch: str | Path) -> dict[tuple[str, Cell, bool], dict]:
    """The rows of the batch's ``CRASH_SCORES`` by (run id, cell, ``before_audit``): the first record of each. A
    line that is not a JSON object with a row (one a killed writer left half written, the ``FOR_HOWIE`` line) is
    passed over."""
    path = Path(batch) / CRASH_SCORES
    try:
        text = path.read_text() if path.is_file() else ""
    except OSError:
        return {}
    out: dict[tuple[str, Cell, bool], dict] = {}
    for line in text.splitlines():
        try:
            rec = json.loads(line)
            key = (str(rec["run_id"]), cell(rec["row"]), bool(rec["before_audit"]))
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
        if isinstance(rec["row"], dict):
            out.setdefault(key, {**rec["row"], CRASH_FROM_STATE: True})
    return out


def _store_crash_rows(batch: Path, records: list[dict], heldout: bool) -> None:
    """Append ``records`` to the batch's ``CRASH_SCORES``; a new file of a held-out batch starts with the
    ``FOR_HOWIE`` line. A folder that cannot be written keeps nothing, and stderr says so."""
    from clinforma.eval.rows import FOR_HOWIE, FOR_HOWIE_KEY

    path = batch / CRASH_SCORES
    try:
        head = b""
        if path.is_file() and path.stat().st_size:
            with path.open("rb") as f:
                f.seek(-1, 2)
                head = b"" if f.read(1) == b"\n" else b"\n"          # after a line a killed writer left half written
        elif heldout:
            head = (json.dumps({FOR_HOWIE_KEY: FOR_HOWIE}) + "\n").encode()
        with path.open("ab") as f:
            f.write(head + "".join(json.dumps(r) + "\n" for r in records).encode())
    except OSError as e:
        n = len(records)
        _warn_crash(batch, f"{CRASH_SCORES} could not be written ({e.strerror or type(e).__name__}): "
                           f"{_count(n, 'row')} scored from crashed cells' saved states {'is' if n == 1 else 'are'} "
                           "not stored, and the next read scores them again")


def _config_task_set(batch: str | Path) -> str | None:
    path = Path(batch) / "config.resolved.yaml"
    if not path.is_file():
        return None
    import yaml

    try:
        config = yaml.safe_load(path.read_text())
    except yaml.YAMLError:
        return None
    value = config.get("task_set") if isinstance(config, dict) else None
    return value if isinstance(value, str) else None


def crash_rows(batch: str | Path, attempts: Iterable[Mapping], crashed: Iterable[Cell], rows: Sequence[Mapping],
               runs: int) -> tuple[list[dict], set[Cell]]:
    """Rows for the crashed cells below R (``runs``) whose saved state was scored (plan §3, §9), and the crashed cells
    whose saved state could not be scored.

    A run that crashed in system code has no score row, but the orchestrator saved its state before the exception
    went up. Its row is scored from that state (``score_crashed``), as ``--score-unscored`` scores an unscored cell,
    and keeps the failure class crash_system, so that the analysis still counts it as a failed, incorrect run (a
    system failure); its recall and its status before the audit come from the state. The state is that of the
    cell's last attempt (its ``run_id`` under ``paths.runs_dir()``); the task folder is the one the batch's rows were
    scored against (``errors.scored_against``, else the task set of the batch's rows or of its
    ``config.resolved.yaml``). In a folder scored on the full data the status before the audit is not evaluated,
    because the demo data must not give it there: an audited crashed run then counts as failed before the audit.

    A state is scored once: its row goes into the batch's ``CRASH_SCORES``, and a later read takes the stored row
    (``stored_crash_rows``) of a folder scored as it was (``before_audit``) instead of scoring the state again. A
    crashed cell at a run index of R or more is not used, and is neither scored nor stored. A cell without a run id
    has no state; one whose state is not here, or cannot be scored, stays a crashed cell without a row
    (``_missing_run``), and stderr says how many (``_warn_crash``, counts only). The warning comes as the folder is
    read, before any selection, so it says what such a cell counts as only where an analysis keeps it: one in a
    dropped task and run index pair is not counted (``analyse``: ``crashed_dropped``) unless S4 puts its pair back.
    The scoring's library messages are silenced, as for a held-out batch."""
    crashed = sorted((c for c in set(crashed) if 0 <= c[2] < runs), key=lambda c: (str(c[0]), str(c[1]), c[2]))
    if not crashed:
        return [], set()
    from clinforma.eval.errors import scored_against, task_folder
    from clinforma.eval.rows import library_messages_silenced
    from clinforma.paths import runs_dir

    batch = Path(batch)
    last: dict[Cell, Mapping] = {}
    for a in failures.attempt_records(attempts):
        last[(a.get("label") or a.get("system"), a.get("task_id"), a.get("run_index", 0))] = a
    root, spans = scored_against(batch)
    before_audit = not fulldata.scored_on_full_data(batch, rows)
    sets = {r.get("task_id"): r.get("task_set") for r in rows if r.get("task_set")}
    stored = stored_crash_rows(batch)
    out, not_scored, new, missing = [], set(), [], 0
    for c in crashed:
        rec = last.get(c) or {}
        if not rec.get("run_id"):
            continue                    # no state was saved: a crashed cell without a row
        run_id = str(rec["run_id"])
        if (run_id, c, before_audit) in stored:
            out.append(stored[(run_id, c, before_audit)])
            continue
        run_dir = runs_dir() / run_id
        if not (run_dir / "state.json").is_file():
            missing += 1
            continue
        task_set = sets.get(c[1]) or _config_task_set(batch)
        if root is None and task_set is None:
            not_scored.add(c)
            continue
        task_dir = root / c[1] if root is not None else task_folder(task_set, c[1])
        try:
            with library_messages_silenced():
                row = score_crashed(run_dir, task_dir, spans, before_audit)
        except Exception:               # a state that cannot be scored stays a crashed cell without a row
            not_scored.add(c)
            continue
        row.update(label=c[0], task_id=c[1], run_index=c[2], task_set=task_set, failure_class="crash_system",
                   attempt=rec.get("attempt"), returncode=rec.get("returncode"), **{CRASH_FROM_STATE: True})
        out.append(row)
        new.append(_crash_record(run_id, row, run_dir, task_dir, spans, before_audit))
    if new:
        _store_crash_rows(batch, new, is_heldout([*rows, *out], batch))
    if missing or not_scored:
        n = missing + len(not_scored)
        _warn_crash(batch, f"{_count(n, 'crashed cell')} {'has' if n == 1 else 'have'} no stored row in "
                           f"{CRASH_SCORES}, and {'its saved state' if n == 1 else 'their saved states'} cannot be "
                           f"scored here ({missing} not found under {data_lock.show(runs_dir())}, {len(not_scored)} "
                           "that could not be scored). Where the analysis keeps such a cell, it counts as failed "
                           "before and after the audit, without a recall. A read of the folder where the saved "
                           "states are scores and stores them.")
    return out, not_scored


def _kept(interim: bool) -> Callable[[tuple], bool]:
    """The cells a read keeps: run index 0 alone with ``interim``, else every one."""
    return (lambda c: c[2] < 1) if interim else (lambda c: True)


def _rows_and_attempts(batch: str | Path, labels: Sequence[str],
                       keep: Callable[[tuple], bool]) -> tuple[list[dict], list[dict], int]:
    """(the labels' score rows, the attempt records, the lines of the attempt log passed over) of the cells that
    ``keep`` keeps (``_kept``), as ``read_batch`` reads them; nothing is scored. Once the folder is locked, what is
    outside its confirmatory data is not read (``lock.without_after_lock``): the attempts that ended after the time
    of the lock or were made after it, with their rows, and the rows scored after it (stamped ``after_lock``)."""
    records, skipped = data_lock.read_log(batch)
    rows = [r for r in data_lock.without_after_lock(batch, load_rows(batch), records)
            if cell(r)[0] in labels and keep(cell(r))]
    attempts = [a for a in data_lock.without_after_lock(batch, failures.attempt_records(records), records)
                if keep((None, None, a.get("run_index", 0)))]
    return rows, attempts, skipped


def read_score_rows(batch: str | Path, labels: Sequence[str] = SYSTEMS, interim: bool = False) -> list[dict]:
    """The rows of the batch's scores.jsonl that ``read_batch`` reads (its ``Inputs.score_rows``), read without
    scoring a crashed cell's saved state: ``confirm`` decides its refusals on them, before anything is scored or
    written."""
    return _rows_and_attempts(batch, labels, _kept(interim))[0]


def read_batch(batch: str | Path, labels: Sequence[str] = SYSTEMS, interim: bool = False,
               unresolved: Iterable[Cell] = (), runs: int | None = None) -> Inputs:
    """Rows, crashed, unresolved and unscored cells of a batch folder. ``interim`` drops run indices above 0 as
    they are read. A crashed cell below R whose saved state was scored gets that row (``crash_rows``), among ``rows``
    (``Inputs.score_rows`` leaves them out); ``crashed`` holds the crashed cells without one. R is ``runs``, the R of
    the analysis that reads the batch (1 with ``interim``; when None, the R of ``lock.json``, else the largest R
    whose cells are all settled, ``choose_runs``), and ``Inputs.runs`` gives it. The attempt log is read as the
    batch runner reads it (``lock.read_log``): a line that is not a JSON object, such as the last line of a runner
    that was killed while writing it, is passed over and counted.
    Once the folder is locked, what is outside its confirmatory data is not read (``lock.without_after_lock``): the
    attempts that ended after the time of the lock or were made after it, with their rows, and the rows scored after
    it (stamped ``after_lock``). A cell whose rerun ended later had it outstanding at the lock, and is unresolved; a
    cell whose row was scored after the lock is unscored, as it was at the lock."""
    keep = _kept(interim)
    rows, attempts, skipped = _rows_and_attempts(batch, labels, keep)
    crashed, open_, unscored = attempt_cells(attempts, rows)
    scored = {cell(r) for r in rows}
    named = {c for c in unresolved if c not in scored and keep(c)}
    if interim:
        runs = 1
    elif runs is None:
        runs = data_lock.lock_r(batch) or choose_runs(rows, labels, crashed | open_ | named)
    crash, not_scored = crash_rows(batch, attempts, crashed - named, rows, runs)
    sessions = attempt_sessions(attempts) if (Path(batch) / ATTEMPTS).is_file() else None
    cov = read_jsonl(Path(batch) / COVERAGE)
    if cov is not None:
        cov = [c for c in cov if keep(cell(c))]
    return Inputs(rows + crash, crashed - named - {cell(r) for r in crash}, (open_ | named), unscored, sessions, cov,
                  skipped, not_scored, runs)


NOT_ONE_LABEL = "the batch does not have one label per system single, fixed and adaptive"


def batch_labels(rows: Iterable[Mapping]) -> tuple[str, str, str] | None:
    """The label of each system single, fixed and adaptive among the rows, in that order; None unless the rows hold
    those three systems with exactly one label each (an ablation batch has more: ``NOT_ONE_LABEL``)."""
    by_system: dict = defaultdict(set)
    for r in rows:
        by_system[r.get("system")].add(cell(r)[0])
    if set(by_system) != set(SYSTEMS) or any(len(by_system[s]) != 1 for s in SYSTEMS):
        return None
    labels = tuple(next(iter(by_system[s])) for s in SYSTEMS)
    return labels if len(set(labels)) == len(SYSTEMS) else None


def crash_placeholder(c: Cell, system: str | None, task_set: str | None) -> dict:
    """A crashed cell whose saved state is gone, as a row (plan §9): failed and not correct, and failed before and
    after the audit, as confirm counts it (``_missing_run``); nothing else of the run is known. ``no_row`` marks
    it, as it marks the records of ``report.crashed_runs``. ``task_set`` is that of the task's score rows, else
    that of the batch's config; None when neither gives one (``describe.task_folders`` then finds no folder in a
    batch that is not held-out)."""
    return {"label": c[0], "system": system or c[0], "task_id": c[1], "run_index": c[2], "task_set": task_set,
            "run_id": None, "status": FAILED, "correct": False, "runs": False, "failure_class": "crash_system",
            "no_row": True, "audited": True, "pre_audit_status": FAILED}


@dataclass
class Counted:
    """The runs that every analysis of a batch counts: the cells the confirmatory analysis keeps, as rows
    (``counted_rows``). ``describe`` and ``errors`` read them, so that their tables count the runs confirm counts."""

    rows: list[dict]                 # the kept rows, those scored from crashed cells' states, crash placeholders
    computed: bool = True            # False: NOT_ONE_LABEL, and ``rows`` are the batch's rows as read
    reason: str | None = None
    runs: int | None = None          # R
    runs_rule: str | None = None
    rows_read: int = 0               # rows of scores.jsonl read
    rows_beyond_r: int = 0           # ... with a run index of R or more
    rows_dropped: int = 0            # ... of a dropped task and run index pair or of a task left out
    dropped: list = field(default_factory=list)          # (task, run index, labels without a cell)
    left_out: list = field(default_factory=list)         # tasks that keep no run index
    crash_from_state: int = 0        # crashed cells counted by the row scored from their saved state
    crash_without_state: int = 0     # crashed cells counted by a placeholder (``crash_placeholder``)
    crash_dropped: int = 0           # crashed cells below R in a dropped task and run index pair: not counted

    def record(self, heldout: bool) -> dict:
        """What describe.json and error_counts.json say of the runs they count; counts only for a held-out batch."""
        out = {"computed": self.computed, "reason": self.reason, "runs": self.runs, "runs_rule": self.runs_rule,
               "runs_counted": len(self.rows), "rows_read": self.rows_read, "rows_beyond_r": self.rows_beyond_r,
               "rows_dropped": self.rows_dropped, "dropped_pairs": len(self.dropped),
               "left_out_tasks": len(self.left_out), "crash_from_state": self.crash_from_state,
               "crash_without_state": self.crash_without_state, "crash_dropped": self.crash_dropped}
        if not heldout:
            out["dropped"] = [[t, i, list(m)] for t, i, m in self.dropped]
            out["left_out"] = list(self.left_out)
        return out


def given_runs(runs: int | None, lock_r: int | None) -> tuple[int | None, str | None]:
    """R and its rule when R is given or locked (plan §2): ``runs`` as given, but at most the lock's R, since cells
    with a run index of the lock's R or more are not used; else the lock's R; else (None, None), and R is chosen
    from the cells (``choose_runs``)."""
    if runs is not None:
        if lock_r is not None and runs > lock_r:
            return lock_r, f"given {runs}, at most the R of the lock"
        return runs, "given"
    if lock_r is not None:
        return lock_r, "R of the lock"
    return None, None


SETTLED_RULE = "largest R whose cells are all settled"


def counted_rows(batch: str | Path, *, runs: int | None = None) -> Counted:
    """The runs that every analysis of the batch counts, selected as ``confirm`` selects its cells (plan §2, §9): run
    indices below R (``runs``, at most the R of ``lock.json`` once the batch is locked: ``given_runs``; else the
    lock's R; else the largest R whose cells are all settled, ``choose_runs``); only the task and run index pairs
    that every system has (a dropped pair, and a task that keeps no run index, are out); and a crashed cell as a
    failed, incorrect run: the row scored from its saved state (``crash_rows``), else a placeholder that is failed
    before and after the audit (``crash_placeholder``). With ``runs`` 1 run index 0 alone is read. A batch without one
    label per system (an ablation) gives its rows below R as they are, with ``computed`` False."""
    batch = Path(batch)
    below, lock_r = data_lock.confirmatory_rows(batch, load_rows(batch))
    r_, rule = given_runs(runs, lock_r)
    labels = batch_labels(below)
    if labels is None:
        rows = [r for r in below if r_ is None or cell(r)[2] < r_]
        return Counted(rows, computed=False, reason=NOT_ONE_LABEL, runs=r_, runs_rule=rule, rows_read=len(below),
                       rows_beyond_r=len(below) - len(rows))
    inputs = read_batch(batch, labels, interim=runs == 1, runs=r_)
    if r_ is None:
        r_, rule = inputs.runs, SETTLED_RULE                # choose_runs, as read_batch chose it
    sel = select(inputs.rows, labels, r_, inputs.crashed, inputs.unresolved)
    kept = {r.cell for rs in sel.cells.values() for r in rs}
    crashed = {cell(r) for r in inputs.rows if r.get(CRASH_FROM_STATE)} | set(inputs.crashed)
    crash_dropped = sum(1 for c in crashed if c[0] in labels and 0 <= c[2] < r_ and c not in kept)
    rows = [r for r in inputs.rows if cell(r) in kept]
    open_ = kept - {cell(r) for r in rows}                  # kept without a row: crashed cells without a state
    system = dict(zip(labels, SYSTEMS))
    sets = {r.get("task_id"): r.get("task_set") for r in below if r.get("task_set")}
    config_set = _config_task_set(batch)                    # a task without any score row: the batch's task set
    rows += [crash_placeholder(c, system.get(c[0]), sets.get(c[1]) or config_set)
             for c in sorted(open_, key=lambda c: (str(c[0]), str(c[1]), c[2]))]
    read = inputs.score_rows
    beyond = sum(1 for r in read if cell(r)[2] >= r_)
    counted = sum(1 for r in rows if not r.get(CRASH_FROM_STATE) and not r.get("no_row"))
    return Counted(rows, runs=r_, runs_rule=rule, rows_read=len(read), rows_beyond_r=beyond,
                   rows_dropped=len(read) - beyond - counted, dropped=list(sel.dropped), left_out=list(sel.left_out),
                   crash_from_state=sum(1 for r in rows if r.get(CRASH_FROM_STATE)), crash_without_state=len(open_),
                   crash_dropped=crash_dropped)


def _count(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


def selection_note(sel: dict | None) -> str | None:
    """How the runs were chosen, from ``Counted.record``, for describe.md and error_analysis.md; None without a
    record (a file made before the selection existed). Task ids appear only where the record lists them."""
    if not sel:
        return None
    if not sel["computed"]:
        return (f"Every row is counted, not the cells confirm keeps: {sel['reason']} (an ablation batch), so no "
                "task and run index pair is dropped.")
    parts = [f"The runs that confirm counts (analysis plan §2, §9): R = {sel['runs']} ({sel['runs_rule']})"]
    if sel["rows_beyond_r"]:
        parts.append(f"{_count(sel['rows_beyond_r'], 'row')} of run index {sel['runs']} or more left out")
    if sel["dropped_pairs"]:
        listed = ": " + "; ".join(f"{t} run {i} (no cell for {', '.join(m)})" for t, i, m in sel["dropped"]) \
            if sel.get("dropped") else ""
        crashes = sel.get("crash_dropped") or 0          # absent from a record made before it was counted
        parts.append(f"{_count(sel['dropped_pairs'], 'task and run index pair')} without a cell of every system "
                     f"dropped ({_count(sel['rows_dropped'], 'row')}"
                     + (f", {_count(crashes, 'crashed cell')}" if crashes else "") + f"){listed}")
    if sel["left_out_tasks"]:
        listed = ": " + ", ".join(sel["left_out"]) if sel.get("left_out") else ""
        parts.append(f"{_count(sel['left_out_tasks'], 'task')} left out{listed}")
    crashed = sel["crash_from_state"] + sel["crash_without_state"]
    if crashed:
        parts.append(f"{_count(crashed, 'crashed cell')} counted as "
                     f"{'a failed run' if crashed == 1 else 'failed runs'} ({sel['crash_from_state']} scored from "
                     f"{'its' if crashed == 1 else 'their'} saved state, {sel['crash_without_state']} without one, "
                     "failed before and after the audit)")
    return "; ".join(parts) + "."


def _parse_cell(text: str) -> Cell:
    parts = text.rsplit(":", 1)
    head = parts[0].split(":", 1) if len(parts) == 2 else []
    if len(head) != 2:
        raise argparse.ArgumentTypeError(f"{text!r}: write LABEL:TASK:RUN")
    try:
        return (head[0], head[1], int(parts[1]))
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r}: RUN must be a whole number") from None


def confirm(batch: str | Path, *, runs: int | None = None, interim: bool = False, out: str | Path | None = None,
            s1: str | Path | None = None, s3: str | Path | None = None, labels: Sequence[str] = SYSTEMS,
            unresolved: Iterable[Cell] = (), list_tasks: bool = False,
            demo_preview: bool = False) -> tuple[dict, bool, Path]:
    """Read the batch, run the analysis and write confirm(.json, .md). Returns (result, held-out, folder).

    Raises ``fulldata.DemoPreviewRefused`` when the batch, or the ``s1`` or ``s3`` batch, is a held-out folder without
    full-data scores and ``demo_preview`` is not set (plan §3). Raises ``lock.LockRefused`` when a held-out batch has
    no ``lock.json`` and the analysis is not ``interim``, when the lock gives no R, or when ``runs`` is not the lock's
    R (plan §2: the confirmatory data are those locked). Both are decided on the folders' score rows and ``lock.json``
    (``read_score_rows``) before anything is scored or written: a refused analysis scores no crashed cell's saved
    state (``crash_rows``, of any run index) and writes nothing into any folder, ``CRASH_SCORES`` included.
    """
    batch = Path(batch)
    rows = read_score_rows(batch, labels, interim)      # the refusals first: nothing is scored or written before them
    if not rows:
        raise ValueError(f"no score rows for {', '.join(labels)}")
    heldout = is_heldout(rows, batch)
    locked = None if interim else data_lock.read_lock(batch)
    if heldout and not interim and locked is None:
        raise data_lock.LockRefused(data_lock.lock_first(batch) + " Before the lock, --interim analyses run 0.")
    lock_r = data_lock.lock_r(batch) if locked is not None else None
    if locked is not None and lock_r is None:
        raise data_lock.LockRefused(f"{batch.name}/{data_lock.LOCK} gives no R: lock the batch again from its "
                                    "attempt log, or repair the file")
    if lock_r is not None and runs is not None and runs > lock_r:
        raise data_lock.LockRefused(f"--runs {runs} goes beyond R = {lock_r} of the lock ({data_lock.LOCK}): cells "
                                    "with a run index of R or more are not used (analysis plan §2)")
    if lock_r is not None and runs is not None and runs < lock_r:
        raise data_lock.LockRefused(f"--runs {runs} is not R = {lock_r} of the lock ({data_lock.LOCK}): the "
                                    f"confirmatory analysis uses run indices 0 to {lock_r - 1} (analysis plan §2). "
                                    "--interim analyses run 0 alone")
    if lock_r is not None:
        runs = None                     # R itself, given or not: the lock's
    folders = {name: folder for name, folder in (("s1", s1), ("s3", s3)) if folder is not None}
    other_rows = {name: read_score_rows(folder, labels, interim) for name, folder in folders.items()}
    heldout = heldout or any(is_heldout(other_rows[name], folder) for name, folder in folders.items())
    stamp = fulldata.check(batch, rows, heldout=heldout, demo_preview=demo_preview)
    for name, folder in folders.items():
        stamp = fulldata.check(folder, other_rows[name], heldout=heldout, demo_preview=demo_preview) or stamp
    # nothing is refused: the crashed cells' saved states below R are scored now, or their stored rows taken
    inputs = read_batch(batch, labels, interim, unresolved, runs=given_runs(runs, lock_r)[0])
    others = {name: read_batch(folder, labels, interim, runs=inputs.runs)     # their cells: with the R of this batch
              for name, folder in folders.items()}
    cov = inputs.coverage
    res = analyse(inputs.rows, labels=labels, runs=runs if runs is not None else lock_r, crashed=inputs.crashed,
                  unresolved=inputs.unresolved, unscored=inputs.unscored, coverage=cov, interim=interim,
                  s1_rows=others.get("s1"), s3_rows=others.get("s3"), not_scored=inputs.not_scored,
                  s2_reason=s2_not_from_these_rows(batch, cov, fulldata.scored_on_full_data(batch, inputs.score_rows)))
    if lock_r is not None and runs is None:
        res["runs_rule"] = f"R of the lock of the confirmatory data, {locked.get('locked_at')} ({locked.get('condition')})"
    res = {"batch": batch.name, "heldout": heldout, "coverage": cov is not None,
           "s1": None if s1 is None else Path(s1).name, "s3": None if s3 is None else Path(s3).name, **res,
           "attempt_log": inputs.sessions,
           "attempt_log_lines_skipped": inputs.attempt_lines_skipped,
           "lock": None if locked is None else {k: locked.get(k) for k in ("locked_at", "condition", "R")}}
    if res["unscored"] and locked is None:      # scored in the runner's folder; a copy is then made again from it
        res["score_unscored"] = SCORE_UNSCORED.format(
            folder=data_lock.show(batch) if data_lock.runner_batch(batch) else "results/eval/<the batch the runner wrote>")
    if heldout and not list_tasks:
        res = redact(res)
    res = stamped_json(res, stamp)
    folder = Path(out) if out else batch
    folder.mkdir(parents=True, exist_ok=True)
    stem = "confirm_interim" if interim else "confirm"
    md = stamped(markdown(res, batch.name), stamp)
    if heldout and list_tasks:          # names held-out tasks: the files say whose eyes they are for (rows.FOR_HOWIE)
        res, md = for_howie_json(res), for_howie(md)
    (folder / f"{stem}.json").write_text(json.dumps(jsonable(res), indent=1) + "\n")
    (folder / f"{stem}.md").write_text(md)
    return res, heldout, folder


def summary_lines(res: Mapping) -> list[str]:
    """Counts and aggregate results only: what stdout shows, for any batch."""
    lines = [f"R = {res['runs']} ({res['runs_rule']}); {res['n_tasks']} tasks ({res['n_underspecified']} "
             f"underspecified); {res['n_dropped']} task and run index pairs dropped; {res['n_left_out']} tasks left out"]
    for name in MEMBERS:
        m = res["hypotheses"][name]
        if not m["computed"]:
            lines.append(f"{name}: not computed")
            continue
        est = (f"ratio {m['ratio']:.2f}" if name == "H3" and m.get("ratio") is not None
               else f"{_pts(m['estimate'])} points")
        lines.append(f"{name}: {m['verdict']}; k = {m['k']}; estimate {est}; {_p_text(m['p'])}; "
                     f"level {_level(m['level'])}" + _robust_status(m))
    return lines


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m clinforma.eval.confirm", description=__doc__.split("\n\n")[0])
    ap.add_argument("batch", help="a batch folder, e.g. results/eval/heldout")
    ap.add_argument("--runs", type=int, metavar="R", help="use run indices 0..R-1 (default: plan §2)")
    ap.add_argument("--interim", action="store_true", help="run 0 only, labelled interim (plan §14, the talk)")
    ap.add_argument("--out", metavar="DIR", help="write the files here instead of into the batch folder")
    ap.add_argument("--s1", metavar="DIR", help="the batch rescored without the same-minute artefact (S1)")
    ap.add_argument("--s3", metavar="DIR", help="the batch rescored against corrected references (S3)")
    ap.add_argument("--unresolved", nargs="+", type=_parse_cell, default=[], metavar="LABEL:TASK:RUN",
                    help="cells that stayed unresolved, besides those the attempt log shows")
    ap.add_argument("--labels", nargs=3, default=list(SYSTEMS), metavar=("SINGLE", "FIXED", "ADAPTIVE"),
                    help="the labels of the three systems in the batch")
    ap.add_argument("--list", action="store_true", dest="list_tasks",
                    help="held-out batch: write the task lists into the files (never to stdout)")
    ap.add_argument(fulldata.PREVIEW_OPTION, action="store_true", dest="demo_preview",
                    help="analyse a held-out folder that is not scored on the full data, as a preview: everything "
                         "written and printed then starts with the preview stamp (analysis plan §3)")
    args = ap.parse_args(argv)
    if args.interim and args.runs not in (None, 1):
        ap.error("--interim uses run 0 only")
    batch = Path(args.batch)
    try:
        res, heldout, folder = confirm(batch, runs=args.runs, interim=args.interim, out=args.out, s1=args.s1,
                                       s3=args.s3, labels=args.labels, unresolved=args.unresolved,
                                       list_tasks=args.list_tasks, demo_preview=args.demo_preview)
    except (fulldata.DemoPreviewRefused, data_lock.LockRefused) as e:   # folders and commands only: any batch
        print(f"refused: {e}", file=sys.stderr)
        return EXIT_REFUSED
    except Exception as e:
        rows = load_rows(batch) if batch.is_dir() else []
        if is_heldout(rows, batch):
            print(f"error: the analysis failed ({type(e).__name__}); the details are not shown for a held-out "
                  "batch", file=sys.stderr)
            return 1
        raise
    lines = summary_lines(res)
    if res.get("preview"):
        print(res["preview"] + "\n")
    print("\n".join(f"{INTERIM}: {line}" for line in lines) if args.interim else "\n".join(lines))
    stem = "confirm_interim" if args.interim else "confirm"
    print(f"wrote {stem}.json and {stem}.md to {folder}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
