"""Aggregate scored runs into the results table (brief §5.4, §5.6).

Input: the rows of ``results/eval/<name>/scores.jsonl`` (one scored run each, without per-patient details).
Output: a summary dict, a Markdown table and, for dev tasks only unless asked, a per-task matrix.
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from itertools import combinations
from pathlib import Path

from clinforma.eval.stats import mean, median_iqr, quantile, sign_test, wilson

STATUS_MARK = {"correct": "correct", "runs_but_wrong": "wrong", "failed": "failed"}


def load_rows(path: str | Path) -> list[dict]:
    """One row per (label or system, task, run index), the last in file order: see ``eval/rows.py``."""
    from clinforma.eval.rows import load_rows as load

    return load(path)


def _rate(rows: list[dict], status: str) -> float:
    return sum(r["status"] == status for r in rows) / len(rows) if rows else math.nan


def summarize_label(rows: list[dict]) -> dict:
    n = len(rows)
    k = sum(bool(r["correct"]) for r in rows)
    lo, hi = wilson(k, n)
    tok_med, tok_q1, tok_q3 = median_iqr([r["tokens"] for r in rows])
    pre = [r for r in rows if r.get("pre_audit_correct") is not None]
    return {
        "n_runs": n,
        "n_tasks": len({r["task_id"] for r in rows}),
        "correct": k,
        "accuracy": k / n if n else math.nan,
        "ci_low": lo,
        "ci_high": hi,
        "runs_but_wrong": _rate(rows, "runs_but_wrong"),
        "failed": _rate(rows, "failed"),
        "recall": mean([r["recall"] for r in rows if r.get("must_ask")]),
        "precision": mean([r["precision"] for r in rows if r.get("n_questions")]),
        "questions": mean([r.get("n_questions", 0) for r in rows]),
        "questions_total": sum(r.get("n_questions", 0) for r in rows),
        # questions whose key matched no hidden-spec key (plan §14 reports them beside key-matched recall);
        # None when no row carries the field (rows scored before it existed)
        "unmatched": (sum(r["n_unmatched"] for r in rows if r.get("n_unmatched") is not None)
                      if any(r.get("n_unmatched") is not None for r in rows) else None),
        "rejected": sum(r.get("n_rejected", 0) for r in rows),
        "audit_agree": mean([r.get("audit_agree") for r in rows]),
        "pre_audit_wrong": sum(not r["pre_audit_correct"] for r in pre),
        "repaired": sum(bool(r.get("repaired")) for r in pre),
        "pre_audit_right": sum(bool(r["pre_audit_correct"]) for r in pre),
        "regressed": sum(bool(r.get("regressed")) for r in pre),
        "repair_rounds": mean([r.get("repair_rounds", 0) for r in rows]),
        "tokens_median": tok_med,
        "tokens_q1": tok_q1,
        "tokens_q3": tok_q3,
        "calls_median": quantile([r["calls"] for r in rows], 0.5),
        "seconds_p50": quantile([r["seconds"] for r in rows], 0.5),
        "seconds_p90": quantile([r["seconds"] for r in rows], 0.9),
        "usd_list_mean": mean([r.get("usd_list", 0.0) for r in rows]),
        "usd_list_total": sum(r.get("usd_list", 0.0) for r in rows),
        "usd_billed_total": sum(r.get("usd_billed", 0.0) for r in rows),
        "stopped": dict(sorted(_count(r.get("stopped") or "?" for r in rows).items())),
    }


def _count(xs) -> dict:
    d: dict = defaultdict(int)
    for x in xs:
        d[x] += 1
    return dict(d)


def task_correct(rows: list[dict]) -> dict[str, bool]:
    """Per task: correct in the majority of its runs (ties count as not correct)."""
    by: dict[str, list[bool]] = defaultdict(list)
    for r in rows:
        by[r["task_id"]].append(bool(r["correct"]))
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


def summarize(rows: list[dict], order: list[str] | None = None) -> dict:
    by: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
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


def markdown(summary: dict, title: str = "") -> str:
    lines = [f"## {title}" if title else "", ""] if title else []
    lines += [
        "| System | Runs | Correct (95% CI) | Runs but wrong | Failed | Must-ask answers received (key-matched) "
        "| Questions under an unmatched key | Clar. precision | Questions "
        "| Audit agree | Repaired | Regressed | Tokens median [IQR] | Calls | Time p50 / p90 (s) | $ list / run |",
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
    lines += ["", "Must-ask answers received (key-matched) = per run on an underspecified task, the share of "
              "must-ask decisions whose sentence a logged answer contains (plan §3); the questions under an unmatched "
              "key were answered \"No preference\" and are counted beside it.",
              "", "Repaired = wrong before the audit and right after (out of runs wrong before the audit); "
              "regressed = right before and wrong after (out of runs right before). Audit agree = share of the "
              "auditor's expected rows that the reference config reproduces on the auditor's own patients."]
    return "\n".join(lines).strip() + "\n"


def per_task_markdown(rows: list[dict], labels: list[str]) -> str:
    """Task x system matrix. Only for dev tasks, or held-out tasks after the system freeze."""
    by: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in rows:
        by[(r["task_id"], r.get("label") or r["system"])].append(r)
    tasks = sorted({r["task_id"] for r in rows})
    lines = ["| Task | " + " | ".join(labels) + " |", "|---|" + "---|" * len(labels)]
    for t in tasks:
        cells = []
        for lab in labels:
            rs = sorted(by.get((t, lab), []), key=lambda r: r.get("run_index", 0))
            cells.append(", ".join(
                f"{STATUS_MARK[r['status']]} (q {r.get('n_questions', 0)}, rec {_pct(r.get('recall'))}, "
                f"{r['tokens'] // 1000}k)" for r in rs) or "–")
        lines.append(f"| {t} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def write_report(eval_dir: str | Path, order: list[str] | None = None, per_task: bool = False,
                 title: str = "", figures: bool = True) -> dict:
    """Write summary.json, table.md and the figures next to scores.jsonl; returns the summary."""
    d = Path(eval_dir)
    rows = load_rows(d)
    summary = summarize(rows, order)
    (d / "summary.json").write_text(json.dumps(summary, indent=1, default=str))
    md = markdown(summary, title or d.name)
    if per_task and rows:
        md += "\n### Per task\n\n" + per_task_markdown(rows, summary["labels"])
    (d / "table.md").write_text(md)
    if figures and rows:
        from clinforma.eval.figures import write_figures

        write_figures(d, summary)
    return summary
