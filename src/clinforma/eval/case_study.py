"""Render one run as a Markdown case study (brief §7 M10, M11; analysis plan §3, §13).

    python -m clinforma.eval.case_study results/runs/<run_id> [--batch FOLDER] [--demo-preview]
        [--out docs/case_studies/<name>.md] [--details]

It shows what the request left open, what was asked and answered, who decided each spec field, each audit round
with the failure review and where code routed each failure, and the score. The hidden patients' diffs are shown
only with ``--details`` (dev tasks, or held-out tasks after the system freeze).

Which status it shows (plan §3). With ``--batch FOLDER`` the run's status is that of its score row in the folder
(``rows.load_rows``: the last row of its cell); a row that ended in a system failure is failed (plan §9). The
folder goes through ``fulldata.check``: on a folder scored on the full data the status is the full data's, and the
case study says so and gives the counts of the config's rows on the full data ("withheld" where the scores file
withholds them). Otherwise, and when no batch is given (the status is then the run's own ``score.json``), it is a
demo preview: it starts with ``fulldata.PREVIEW_STAMP`` and its status line says "demo preview". A folder that
``fullscore apply`` wrote from partial scores of the full build holds the full data's statuses (a pending run is
pending) and starts with ``fulldata.PARTIAL_STAMP``; whatever else ``fulldata.check`` stamps (steps beyond the plan)
comes first too. A held-out folder that is not scored on the full data is refused unless ``--demo-preview`` is
given.

The audit line follows the status. With a row it gives the row's status before and after the audit, with the data
it was found on (``fullscore apply`` puts the full data's there and keeps the demo's as ``demo_pre_audit_status``
and ``demo_status``, which the line adds): plan §13 picks the repaired case by the full-data fields. Without a row it
comes from ``score.json`` and says that it is the demo data's. The line on the config's rows always comes from
``score.json`` and begins "Demo data".

With ``--batch``, the lock of the confirmatory data comes first (plan §2, ``eval/lock.py``): a held-out folder that
holds run index 1 or 2 is refused until it has a ``lock.json`` that gives R (``lock.needs_lock``), and once it has
one, a run whose row has a run index of R or more is not used and is refused (``lock.confirmatory_rows``).

A case study shows one run in full, its task included. For a held-out batch its first line says that it is for
Howie's eyes (CLAUDE.md hard rule 2); the cases shown in the talk and the report are chosen by the rule of plan §13.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from clinforma.eval import lock as data_lock
from clinforma.eval.fulldata import (FULL_FIELD, PREVIEW_OPTION, PREVIEW_STAMP, DemoPreviewRefused, check,
                                     full_build_rows)
from clinforma.eval.rows import is_heldout, load_rows, rescore_info
from clinforma.live import VERDICT_LABEL, _rows_text
from clinforma.state import RunState
from clinforma.trace import read_trace

HELDOUT_LINE = ("For Howie's eyes: one held-out run in full, with its task and its own values (CLAUDE.md hard rule "
                "2). The cases shown in the talk and the report are chosen by the rule of analysis plan §13.")
FULL_COUNTS = ("full_n_only_reference", "full_n_only_config", "full_n_label_differs")


def load_run(run_dir: str | Path) -> tuple[RunState, list[dict], dict | None]:
    d = Path(run_dir)
    score = json.loads((d / "score.json").read_text()) if (d / "score.json").exists() else None
    return RunState.load(d), read_trace(d), score


def batch_row(batch: str | Path, run_id: str) -> dict | None:
    """The score row of ``run_id`` in a batch folder (the last row of its cell); None when it has none."""
    return next((r for r in load_rows(batch) if r.get("run_id") == run_id), None)


def _band(n):
    """A count of rows on the full data as the scores give it: from 1 to 9 as "1-9" (an older scores file); not
    written (None) where the scores file withholds it, and under S1."""
    if n is None:
        return "not written"
    return "1-9" if isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= 9 else n


def _full_line(row: dict) -> str:
    """The config's rows on the full data, as the row gives them under its variant (strict, or s1); "withheld" where
    the scores file withholds the comparison (a count of it from 1 to 9, ``full_comparison_withheld``)."""
    sfx = "_s1" if row.get("full_variant") == "s1" else ""
    if not sfx and row.get("full_comparison_withheld"):
        only_ref = only_cfg = other = "withheld"
    else:
        only_ref, only_cfg, other = (_band(row.get(k + sfx)) for k in FULL_COUNTS)
    return (f"- Full MIMIC-IV ({row.get('full_variant')}): the final config runs: {row.get('full_runs')}; rows equal "
            f"to the reference's: {row.get(FULL_FIELD + sfx)}; rows only the reference has: {only_ref}, only the "
            f"config: {only_cfg}, same key with another label: {other}.")


STATUS_WORDS = {"correct": "correct", "runs_but_wrong": "runs but wrong", "failed": "failed"}


def _row_status(row: dict) -> str | None:
    """The run's status as its row gives it: a run that ended in a system failure is failed (plan §9); a run whose
    final config is pending in partial full-data scores is pending (``fullscore apply``)."""
    if row.get("full_pending"):
        return "pending on the full data (its labels job waits for the repeat; counted as failed)"
    return "failed (system failure)" if row.get("failure_class") == "system_error" else row.get("status")


def _audit_line(row: dict, full: bool) -> str:
    """The run's status before and after the audit, from its row, on the data the row was scored on (module
    docstring). A run that was never audited returns the config it had (the scorer's rule)."""
    if row.get("audited") is False:
        return "- Not audited: the final config is the config it had before any audit."
    where = "on full MIMIC-IV and the hidden patients" if full else "on the demo data and the hidden patients"
    pre = row.get("pre_audit_status")
    if pre is None and row.get("pre_audit_correct") is not None:
        pre = "correct" if row["pre_audit_correct"] else "wrong"
    after = _row_status(row)
    flag = " (repaired)" if row.get("repaired") else " (regressed)" if row.get("regressed") else ""
    line = (f"- The audit, {where}: before it the config was {STATUS_WORDS.get(pre, pre or 'not recorded')}, after it "
            f"{STATUS_WORDS.get(after, after)}{flag}; repair rounds: {row.get('repair_rounds')}.")
    if full and "demo_pre_audit_status" in row:
        line += (f" On the demo data: {STATUS_WORDS.get(row['demo_pre_audit_status'], row['demo_pre_audit_status'])} "
                 f"before it, {STATUS_WORDS.get(row.get('demo_status'), row.get('demo_status'))} after it.")
    return line


def _status_line(state: RunState, score: dict | None, row: dict | None, preview: bool) -> str:
    """Whose status the case study shows, and on which data (module docstring)."""
    if row is not None:
        status = _row_status(row)
    else:
        status = (score or {}).get("status") or state.status
    full = row is not None and FULL_FIELD in row and not preview
    if full:
        where, extra = "on full MIMIC-IV and the hidden patients", f"; on the demo data: {row.get('demo_status')}"
    elif row is not None or (score or {}).get("status"):
        where, extra = "on the demo data and the hidden patients", ""
    else:
        where, extra = ", not scored", ""
    note = "demo preview; " if preview else ""
    return f"Run `{state.run_id}`: **{status}**{'' if where.startswith(',') else ' '}{where} ({note}stopped: " \
           f"{state.stopped}{extra})."


def _cell(x) -> str:
    return str(x if x is not None else "").replace("|", "\\|").replace("\n", " ").strip()


def _table(header: list[str], rows: list[list]) -> list[str]:
    if not rows:
        return []
    return (["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
            + ["| " + " | ".join(_cell(c) for c in r) + " |" for r in rows] + [""])


def case_study_md(state: RunState, events: list[dict], score: dict | None = None, title: str = "",
                  details: bool = False, row: dict | None = None, preview: bool = True,
                  heldout: bool = False, stamp: str | None = None) -> str:
    """The case study. ``row``: the run's score row in a batch, whose status it shows; ``preview``: the status is
    not the full data's (no batch, or a folder not scored on the full build), so the text starts with
    ``PREVIEW_STAMP``; ``stamp``: what ``fulldata.check`` returned for the batch, shown first instead (a partial
    folder's, or the steps beyond the plan of a full-data one); ``heldout``: the first line says the text is for
    Howie's eyes (module docstring)."""
    head = stamp if stamp is not None else (PREVIEW_STAMP if preview else None)
    out = ([HELDOUT_LINE, ""] if heldout else []) + ([head, ""] if head else [])
    out += [f"## {title or f'{state.task_id or (row or {}).get('task_id') or state.run_id} / {state.system}'}", "",
            _status_line(state, score, row, preview), ""]
    if row is not None and FULL_FIELD in row and not preview:
        out += [_full_line(row), ""]
    out += ["**Request.** " + " ".join(state.request.split()), ""]

    tri = state.triage or {}
    if tri:
        open_keys = [k["key"] for k in tri.get("keys", []) if not k.get("settled")]
        called = [f"{s['specialist']} ({s.get('reason', '')})" for s in tri.get("selected", [])]
        out += ["**Triage.** Open decisions: " + (", ".join(f"`{k}`" for k in open_keys) or "none") + ". "
                "Specialists called: " + ("; ".join(called) or ", ".join(tri.get("called", [])) or "none") + ".", ""]

    if state.questions:
        out += ["**Questions asked.**", ""]
        out += _table(["#", "asked by", "key", "question", "answer"],
                      [[i + 1, q.asked_by, f"`{q.draft.key}`", q.draft.question, q.answer]
                       for i, q in enumerate(state.questions)])
    na = [(e.get("by"), n) for e in events if e.get("kind") == "not_asked" for n in e.get("items", [])]
    if na:
        out += ["**Left unasked, with the stated reason.**", ""]
        out += _table(["by", "key", "reason"], [[by, f"`{n.get('key')}`", n.get("reason")] for by, n in na])

    if state.spec.fields:
        out += ["**Spec: who decided what.**", ""]
        out += _table(["key", "value", "source", "decided by"],
                      [[f"`{k}`", f.value, f.source.value, f.decided_by] for k, f in state.spec.fields.items()])

    reviews = {e.get("round"): e for e in events if e.get("kind") == "review"}
    if state.audit_reports:
        out += ["**Audit.**", ""]
        for i, rep in enumerate(state.audit_reports, start=1):
            if not rep.ok:
                out += [f"- Round {i}: the config did not run on the audit patients ({rep.error})."]
                continue
            out += [f"- Round {i}: {rep.n_passed}/{rep.n_patients} patients pass."]
            for r in rep.failures():
                out += [f"  - Patient #{r.index} ({', '.join(r.probes)}): {r.note} Expected "
                        f"{_rows_text(r.expected)}; the config produced {_rows_text(r.actual)}."]
            rv = reviews.get(i)
            for v in (rv or {}).get("verdicts", []):
                out += [f"  - Review of #{v.get('patient')}: {VERDICT_LABEL.get(v.get('category'), v.get('category'))}"
                        f" on `{v.get('key')}`, sent to {v.get('sent_to')}: {v.get('explanation')}"]
            for iss in (rv or {}).get("issues", []):
                out += [f"  - Review by {iss.get('by')} on `{iss.get('key') or 'general'}`: {iss.get('problem')}"]
        out += [""]

    if score or row is not None:
        out += ["**Score.**", ""]
    if row is not None:                   # the row's audit line, on the data the row was scored on
        out += [_audit_line(row, FULL_FIELD in row and not preview)]
    if score:
        out += [f"- Demo data: {score.get('demo_rows')} rows, {score.get('demo_positive')} positive "
                f"(reference {score.get('ref_rows')}, {score.get('ref_positive')}); rows equal: "
                f"{score.get('demo_equal')}. Hidden patients failed: {score.get('hidden_failed')}.",
                f"- Should ask: {', '.join(f'`{k}`' for k in score.get('must_ask') or []) or 'none'}; asked: "
                f"{', '.join(f'`{k}`' for k in score.get('asked') or []) or 'none'} (must-ask answers received "
                f"(key-matched): {score.get('recall')}; precision: {score.get('precision')})."]
        if row is None:
            out += [f"- On the demo data and the hidden patients, before the audit the config was "
                    f"{'right' if score.get('pre_audit_correct') else 'wrong'}; repair rounds: "
                    f"{score.get('repair_rounds')}."]
        out += [f"- Cost: {score.get('tokens')} tokens, {score.get('calls')} LLM calls, {score.get('seconds')} s."]
    if score or row is not None:
        out += [""]
    if score:
        if details and score.get("details"):
            out += ["Hidden-patient differences:", "", "```json",
                    json.dumps(score["details"], indent=1, default=str)[:4000], "```", ""]
    return "\n".join(out).rstrip() + "\n"


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("run_dir")
    ap.add_argument("--title", default="")
    ap.add_argument("--out")
    ap.add_argument("--details", action="store_true", help="include hidden-patient diffs (dev or after the freeze)")
    ap.add_argument("--batch", help="a batch folder: the run's status comes from its score row there")
    ap.add_argument(PREVIEW_OPTION, action="store_true",
                    help="let a held-out batch that is not scored on the full data through, as a demo preview")
    a = ap.parse_args(argv)
    state, events, score = load_run(a.run_dir)
    row, preview, heldout, stamp = None, True, False, None
    if a.batch:
        rows = load_rows(a.batch)
        heldout = is_heldout(rows, a.batch) or bool((rescore_info(a.batch) or {}).get("heldout"))
        if data_lock.needs_lock(a.batch, heldout, rows):      # plan §2: first, before the run's row is looked up
            ap.error(data_lock.lock_first(a.batch))
        used, r = data_lock.confirmatory_rows(a.batch, rows)
        try:
            stamp = check(a.batch, used, heldout=heldout, demo_preview=a.demo_preview)
        except DemoPreviewRefused as e:
            ap.error(str(e))
        preview = not full_build_rows(a.batch, used)             # a partial folder's statuses are the full data's
        row = next((x for x in used if x.get("run_id") == state.run_id), None)
        if row is None and any(x.get("run_id") == state.run_id for x in rows):
            ap.error(f"the score row of run {state.run_id} in {a.batch} has a run index of {r} or more: lock.json "
                     f"gives R = {r}, and run indices of {r} or more are not used (analysis plan §2)")
        if row is None:
            ap.error(f"{a.batch} has no score row of run {state.run_id}")
    md = case_study_md(state, events, score, a.title, a.details, row=row, preview=preview, heldout=heldout,
                       stamp=stamp)
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(md)
    print(md)


if __name__ == "__main__":
    main()
