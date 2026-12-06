"""Aggregate scored runs into the results table (brief §5.4, §5.6; analysis plan §3, §9).

Input: the rows of ``results/eval/<name>/scores.jsonl`` (one scored run each, without per-patient details) and, when
the folder has it, the batch runner's ``attempts.jsonl``.
Output: a summary dict, a Markdown table and, for dev tasks only unless asked, a per-task matrix.

This table is the operational view of a batch: the batch runner, ``rescore`` and ``fullscore apply`` write it into
every folder they make. The reported numbers come from ``python -m clinforma.eval.confirm`` and
``python -m clinforma.eval.describe``. What the table decides, and why:

- Failed runs (plan §9). A row whose ``failure_class`` is ``system_error`` is failed and not correct, whatever its
  last config earned. It is never repaired, and it regressed when it was correct before the audit. A cell without a
  score row is one failed run in its system's denominator when its last attempt in ``attempts.jsonl`` is
  ``crash_system`` (attempts the keyboard ended are left out, as the runner leaves them out:
  ``failures.cell_state``). Such a cell has no row, so it adds nothing to the other columns. A cell whose last
  attempt is an infrastructure failure is not a run yet (it is rerun, or unresolved at the lock), and an
  ``unscored`` cell is scored from its saved state first: neither is counted.
- The lock of the confirmatory data (plan §2, ``eval/lock.py``). A held-out folder that holds run index 1 or 2 gets
  no report until its ``lock.json`` gives R (``lock.LockRefused``, before anything is read or written); after the
  lock the rows and crashed cells of run index R or more are left out, and the table says so.
- Time p50 and p90 use first-attempt rows only. A rerun replays from the response cache the calls that its earlier
  attempt got, so its seconds leave those calls out. A row without ``attempt`` predates the field: a first attempt.
  A first attempt that replays calls another run made (``replays_another_run``: a revision replayed from its source
  batch's cache, say) is left out too, for the same reason: its time is not measured.
- Provenance (plan §3, ``fulldata.check``). A folder that is not scored on the full data is a demo preview: the
  table, the summary and the figures start with ``fulldata.PREVIEW_STAMP``. By default a held-out preview is
  stamped, not refused, because the runner, rescore and apply write this table into every folder they make, before
  its full-data scoring. A caller that reports results passes ``demo_preview=False`` and gets
  ``fulldata.DemoPreviewRefused`` for a held-out folder that is not scored on the full data.
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from collections.abc import Iterable
from itertools import combinations
from pathlib import Path

from clinforma.eval import lock as data_lock
from clinforma.eval.failures import is_attempt, record_cell
from clinforma.eval.fulldata import PREVIEW_STAMP, check
from clinforma.eval.rows import cell, is_heldout, rescore_info
from clinforma.eval.stats import mean, median_iqr, quantile, sign_test, wilson

STATUS_MARK = {"correct": "correct", "runs_but_wrong": "wrong", "failed": "failed"}
SYSTEM_ERROR, CRASH = "system_error", "crash_system"
ATTEMPTS = "attempts.jsonl"


def load_rows(path: str | Path) -> list[dict]:
    """One row per (label or system, task, run index), the last in file order: see ``eval/rows.py``."""
    from clinforma.eval.rows import load_rows as load

    return load(path)


def crashed_runs(eval_dir: str | Path, rows: Iterable[dict]) -> list[dict]:
    """The folder's cells that ended in a system crash and have no score row, each as a failed run (plan §9).

    A cell counts when its last attempt in ``attempts.jsonl`` that the keyboard did not end has the class
    ``crash_system``; the runner never reruns such a cell. A line that a killed runner cut short is skipped, and so
    is a note that is no attempt (``failures.is_attempt``: the lock of the confirmatory data writes one). The
    record carries the cell, ``status`` failed, ``correct`` false and ``no_row`` true; nothing else of the run is
    known. Sorted by label, task and run index. Once the folder is locked, an attempt that ended after the time of
    the lock is no attempt here (``lock.after_lock``: outside the confirmatory data).
    """
    path = Path(eval_dir) / ATTEMPTS
    if not path.is_file():
        return []
    have = {cell(r) for r in rows}
    late = data_lock.after_lock(eval_dir)
    by: dict[tuple, list[dict]] = defaultdict(list)
    for line in path.read_text().splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if is_attempt(rec) and not rec.get("interrupted") and data_lock.attempt_key(rec) not in late:
            by[record_cell(rec)].append(rec)
    out = [{"label": c[0], "system": recs[-1].get("system") or c[0], "task_id": c[1], "run_index": c[2],
            "status": "failed", "correct": False, "failure_class": CRASH, "no_row": True}
           for c, recs in by.items() if c not in have and recs[-1].get("class") == CRASH]
    return sorted(out, key=lambda r: (str(r["label"]), str(r["task_id"]), r["run_index"]))


def _system_error(r: dict) -> bool:
    return r.get("failure_class") == SYSTEM_ERROR


def counted_status(r: dict) -> str:
    """The status the table counts: failed for a run that ended in a system failure (plan §9), else the row's."""
    return "failed" if _system_error(r) else r["status"]


def counted_correct(r: dict) -> bool:
    """Correct as the table counts it: a run that ended in a system failure is not correct (plan §9)."""
    return bool(r.get("correct")) and not _system_error(r)


def _repaired(r: dict) -> bool:
    return bool(r.get("repaired")) and not _system_error(r)


def _regressed(r: dict) -> bool:
    """Right before the audit and not right after; a system failure is not right after (plan §9)."""
    return bool(r.get("regressed")) or (_system_error(r) and bool(r.get("pre_audit_correct")))


def replays_another_run(r: dict) -> bool:
    """The run took from the response cache replies that another run's calls got (``calls_cached_cross_run``), so
    its seconds leave out the time of those calls. A row without the field predates it: measured."""
    n = r.get("calls_cached_cross_run")
    return isinstance(n, int) and not isinstance(n, bool) and n > 0


def _rate(rows: list[dict], status: str) -> float:
    return sum(counted_status(r) == status for r in rows) / len(rows) if rows else math.nan


def summarize_label(rows: list[dict]) -> dict:
    """The table's numbers for one label. ``rows`` may hold crashed cells (``crashed_runs``): they count in the
    outcome columns (runs, tasks, correct, runs but wrong, failed) and in nothing else."""
    real = [r for r in rows if not r.get("no_row")]
    first = [r for r in real if (r.get("attempt") or 1) == 1]
    timed = [r for r in first if not replays_another_run(r)]           # the time columns (module docstring)
    n = len(rows)
    k = sum(counted_correct(r) for r in rows)
    lo, hi = wilson(k, n)
    tok_med, tok_q1, tok_q3 = median_iqr([r["tokens"] for r in real])
    pre = [r for r in real if r.get("pre_audit_correct") is not None]
    return {
        "n_runs": n,
        "n_tasks": len({r["task_id"] for r in rows}),
        "correct": k,
        "accuracy": k / n if n else math.nan,
        "ci_low": lo,
        "ci_high": hi,
        "runs_but_wrong": _rate(rows, "runs_but_wrong"),
        "failed": _rate(rows, "failed"),
        "recall": mean([r["recall"] for r in real if r.get("must_ask")]),
        "precision": mean([r["precision"] for r in real if r.get("n_questions")]),
        "questions": mean([r.get("n_questions", 0) for r in real]),
        "questions_total": sum(r.get("n_questions", 0) for r in real),
        # questions whose key matched no hidden-spec key (plan §14 reports them beside key-matched recall);
        # None when no row carries the field (rows scored before it existed)
        "unmatched": (sum(r["n_unmatched"] for r in real if r.get("n_unmatched") is not None)
                      if any(r.get("n_unmatched") is not None for r in real) else None),
        "rejected": sum(r.get("n_rejected", 0) for r in real),
        "audit_agree": mean([r.get("audit_agree") for r in real]),
        "pre_audit_wrong": sum(not r["pre_audit_correct"] for r in pre),
        "repaired": sum(_repaired(r) for r in pre),
        "pre_audit_right": sum(bool(r["pre_audit_correct"]) for r in pre),
        "regressed": sum(_regressed(r) for r in pre),
        "repair_rounds": mean([r.get("repair_rounds", 0) for r in real]),
        "tokens_median": tok_med,
        "tokens_q1": tok_q1,
        "tokens_q3": tok_q3,
        "calls_median": quantile([r["calls"] for r in real], 0.5),
        "seconds_p50": quantile([r.get("seconds") for r in timed], 0.5),
        "seconds_p90": quantile([r.get("seconds") for r in timed], 0.9),
        "usd_list_mean": mean([r.get("usd_list", 0.0) for r in real]),
        "usd_list_total": sum(r.get("usd_list", 0.0) for r in real),
        "usd_billed_total": sum(r.get("usd_billed", 0.0) for r in real),
        "stopped": dict(sorted(_count(r.get("stopped") or "?" for r in real).items())),
        "system_error_rows": sum(_system_error(r) for r in real),     # counted failed and not correct (plan §9)
        "crash_system_cells": n - len(real),                            # cells without a row, counted failed
        "time_rows": sum(r.get("seconds") is not None for r in timed),  # the rows behind seconds_p50 and p90
        "rows_from_reruns": len(real) - len(first),                     # left out of the time columns
        "rows_replayed": len(first) - len(timed),                       # left out too: another run's calls
    }


def _count(xs) -> dict:
    d: dict = defaultdict(int)
    for x in xs:
        d[x] += 1
    return dict(d)


def task_correct(rows: list[dict]) -> dict[str, bool]:
    """Per task: correct in the majority of its runs (ties count as not correct); a system failure is not correct."""
    by: dict[str, list[bool]] = defaultdict(list)
    for r in rows:
        by[r["task_id"]].append(counted_correct(r))
    return {t: sum(v) * 2 > len(v) for t, v in by.items()}


def paired(rows_by_label: dict[str, list[dict]]) -> list[dict]:
    """Exact sign test on tasks where two systems disagree (tasks both systems ran)."""
    out = []
    for a, b in combinations(rows_by_label, 2):
        ca, cb = task_correct(rows_by_label[a]), task_correct(rows_by_label[b])
        common = sorted(set(ca) & set(cb))
        only_a = sum(ca[t] and not cb[t] for t in common)
        only_b = sum(cb[t] and not ca[t] for t in common)
        out.append({"a": a, "b": b, "tasks": len(common), "only_a": only_a, "only_b": only_b,
                    "p": sign_test(only_a, only_b)})
    return out


def summarize(rows: list[dict], order: list[str] | None = None, crashed: Iterable[dict] = ()) -> dict:
    """Labels in ``order`` first, then the others sorted; per label ``summarize_label``; the paired tests.
    ``crashed``: the folder's crashed cells without a row (``crashed_runs``), counted as failed runs (plan §9)."""
    by: dict[str, list[dict]] = defaultdict(list)
    for r in [*rows, *crashed]:
        by[r.get("label") or r["system"]].append(r)
    labels = [x for x in (order or []) if x in by] + sorted(x for x in by if x not in (order or []))
    by = {x: by[x] for x in labels}
    return {"labels": labels, "systems": {x: summarize_label(v) for x, v in by.items()}, "paired": paired(by)}


def _pct(x: float) -> str:
    return "–" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{100 * x:.0f}%"


def _num(x: float, fmt: str = "{:.0f}") -> str:
    return "–" if x is None or (isinstance(x, float) and math.isnan(x)) else fmt.format(x)


def _unmatched(s: dict) -> str:
    """Questions under an unmatched key, out of all questions; "–" for rows scored before the field existed."""
    return "–" if s.get("unmatched") is None else f"{s['unmatched']} of {s['questions_total']}"


def _rows_phrase(n: int, what: str) -> str:
    """``1 such row``, ``2 such rows``."""
    return f"{n} {what}{'' if n == 1 else 's'}"


def _replay_phrase(n: int) -> str:
    return ("" if n == 0 else "; 1 row that replays another run's calls left out" if n == 1 else
            f"; {n} rows that replay other runs' calls left out")


def _rerun_phrase(n: int) -> str:
    return ("no row comes from a rerun" if n == 0 else
            "1 row from a rerun left out" if n == 1 else f"{n} rows from reruns left out")


def markdown(summary: dict, title: str = "", batch: str | Path | None = None, demo_preview: bool = True) -> str:
    """The table and its notes. A preview starts with ``fulldata.PREVIEW_STAMP``: with ``batch``, as
    ``fulldata.check`` says for that folder (``demo_preview=False`` refuses a held-out folder that is not scored on
    the full data); without it, as the summary's ``preview`` says (``write_report`` sets it), and a summary that
    does not say is taken for a preview."""
    stamp = check(batch, demo_preview=demo_preview) if batch is not None else summary.get("preview", PREVIEW_STAMP)
    lines = [stamp, ""] if stamp else []
    lines += [f"## {title}", ""] if title else []
    lines += [
        "| System | Runs | Correct (95% CI) | Runs but wrong | Failed | Must-ask answers received (key-matched) "
        "| Questions under an unmatched key | Clar. precision | Questions "
        "| Audit agree | Repaired | Regressed | Tokens median [IQR] | Calls | Time p50 / p90 (s), first attempts "
        "| $ list / run |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for lab in summary["labels"]:
        s = summary["systems"][lab]
        lines.append(
            f"| {lab} | {s['n_runs']} | {s['correct']}/{s['n_runs']} = {_pct(s['accuracy'])} "
            f"({_pct(s['ci_low'])}–{_pct(s['ci_high'])}) | {_pct(s['runs_but_wrong'])} | {_pct(s['failed'])} "
            f"| {_pct(s['recall'])} | {_unmatched(s)} | {_pct(s['precision'])} | {_num(s['questions'], '{:.1f}')} "
            f"| {_pct(s['audit_agree'])} | {s['repaired']}/{s['pre_audit_wrong']} | {s['regressed']}/{s['pre_audit_right']} "
            f"| {_num(s['tokens_median'] / 1000, '{:.0f}k')} [{_num(s['tokens_q1'] / 1000, '{:.0f}k')}–"
            f"{_num(s['tokens_q3'] / 1000, '{:.0f}k')}] | {_num(s['calls_median'])} "
            f"| {_num(s['seconds_p50'])} / {_num(s['seconds_p90'])} | {_num(s['usd_list_mean'], '{:.2f}')} |")
    if summary["paired"]:
        lines += ["", "Paired by task (exact sign test on tasks where exactly one system is correct):", ""]
        for p in summary["paired"]:
            lines.append(f"- {p['a']} vs {p['b']}: {p['tasks']} tasks, only {p['a']} correct {p['only_a']}, "
                         f"only {p['b']} correct {p['only_b']}, p = {p['p']:.3f}")
    total = {k: sum(s.get(k) or 0 for s in summary["systems"].values())
             for k in ("system_error_rows", "crash_system_cells", "rows_from_reruns", "rows_replayed")}
    lines += ["", "This table is the operational view of the batch, with a Wilson interval over runs. The reported "
              "numbers come from python -m clinforma.eval.confirm (the hypotheses, and accuracy with its interval over "
              "tasks) and python -m clinforma.eval.describe (the outcome, gate, clarification and cost tables).",
              "", "Failed follows analysis plan §9: a row whose failure_class is system_error is failed and not "
              "correct, and a cell that attempts.jsonl shows as crash_system and that has no row is one failed run in "
              "its system's denominator (it adds nothing to the other columns). In this table: "
              f"{_rows_phrase(total['system_error_rows'], 'such row')}, "
              f"{_rows_phrase(total['crash_system_cells'], 'such cell')}.",
              "", f"Time p50 / p90 use first-attempt rows only ({_rerun_phrase(total['rows_from_reruns'])}"
                  f"{_replay_phrase(total['rows_replayed'])}): a rerun replays from the response cache the calls that "
                  "its earlier attempt got, so its seconds leave those calls out, and so do those of a run that "
                  "replays calls another run made (a revision replayed from its source batch, say)."]
    if summary.get("lock_r") is not None:
        r = summary["lock_r"]
        lines += ["", f"R = {r} (lock.json): run indices {r} and above are not used (analysis plan §2); "
                      f"{_rows_phrase(summary.get('rows_beyond_lock') or 0, 'score row')} at those run indices "
                      "left out."]
    lines += ["", "Must-ask answers received (key-matched) = per run on an underspecified task, the share of "
              "must-ask decisions whose sentence a logged answer contains (plan §3); the questions under an unmatched "
              "key were answered \"No preference\" and are counted beside it.",
              "", "Repaired = wrong before the audit and right after (out of runs wrong before the audit); "
              "regressed = right before and wrong after (out of runs right before). Audit agree = share of the "
              "auditor's expected rows that the reference config reproduces on the auditor's own patients."]
    return "\n".join(lines).strip() + "\n"


def _cell_text(r: dict) -> str:
    """One run in the per-task matrix; a system failure says which (plan §9)."""
    if r.get("no_row"):
        return "failed, crash_system, no row"
    mark = "failed, system_error" if _system_error(r) else STATUS_MARK[r["status"]]
    return f"{mark} (q {r.get('n_questions', 0)}, rec {_pct(r.get('recall'))}, {r['tokens'] // 1000}k)"


def per_task_markdown(rows: list[dict], labels: list[str]) -> str:
    """Task x system matrix. Only for dev tasks, or held-out tasks after the system freeze. ``rows`` may hold
    crashed cells (``crashed_runs``)."""
    by: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in rows:
        by[(r["task_id"], r.get("label") or r["system"])].append(r)
    tasks = sorted({r["task_id"] for r in rows})
    lines = ["| Task | " + " | ".join(labels) + " |", "|---|" + "---|" * len(labels)]
    for t in tasks:
        cells = []
        for lab in labels:
            rs = sorted(by.get((t, lab), []), key=lambda r: r.get("run_index", 0))
            cells.append(", ".join(_cell_text(r) for r in rs) or "–")
        lines.append(f"| {t} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def write_report(eval_dir: str | Path, order: list[str] | None = None, per_task: bool = False,
                 title: str = "", figures: bool = True, demo_preview: bool = True) -> dict:
    """Write summary.json, table.md and the figures next to scores.jsonl; returns the summary.

    The summary's first key, ``preview``, is ``fulldata.PREVIEW_STAMP`` for a folder that is not scored on the full
    data and None for one that is; a preview's table.md and figures start with the stamp. ``demo_preview=False``
    refuses a held-out folder that is not scored on the full data, before anything is written (module docstring).

    The lock of the confirmatory data (plan §2, ``eval/lock.py``), for every caller (the batch runner, ``--table``,
    ``rescore``, ``fullscore apply``): a held-out folder that holds run index 1 or 2 and has no ``lock.json`` that
    gives R is refused with ``lock.LockRefused`` before anything is read or written (``lock.needs_lock``); once the
    lock gives R, the rows and the crashed cells of run index R or more are left out (``lock.confirmatory_rows``),
    and ``lock_r`` and ``rows_beyond_lock`` in the summary say so.
    """
    d = Path(eval_dir)
    rows = load_rows(d)
    heldout = is_heldout(rows, d) or bool((rescore_info(d) or {}).get("heldout"))      # as the rescoring saw it
    if data_lock.needs_lock(d, heldout, rows):
        raise data_lock.LockRefused(data_lock.lock_first(d))
    used, r = data_lock.confirmatory_rows(d, rows)
    stamp = check(d, used, heldout=heldout, demo_preview=demo_preview)
    crashed = [c for c in crashed_runs(d, rows) if r is None or c["run_index"] < r]
    summary = {"preview": stamp, **summarize(used, order, crashed)}
    if r is not None:
        summary.update(lock_r=r, rows_beyond_lock=len(rows) - len(used))
    rows = used
    (d / "summary.json").write_text(json.dumps(summary, indent=1, default=str))
    md = markdown(summary, title or d.name)
    if per_task and (rows or crashed):
        md += "\n### Per task\n\n" + per_task_markdown(rows + crashed, summary["labels"])
    (d / "table.md").write_text(md)
    if figures and (rows or crashed):
        from clinforma.eval.figures import write_figures

        write_figures(d, summary, demo_preview=demo_preview)
    return summary
