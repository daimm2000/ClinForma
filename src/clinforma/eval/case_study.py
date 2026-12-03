"""Render one run as a Markdown case study (brief §7 M10, M11).

    python -m clinforma.eval.case_study results/runs/<run_id> [--out docs/case_studies/<name>.md] [--details]

It shows what the request left open, what was asked and answered, who decided each spec field, each audit round
with the failure review and where code routed each failure, and the score. The hidden patients' diffs are shown
only with ``--details`` (dev tasks, or held-out tasks after the system freeze).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from clinforma.live import VERDICT_LABEL, _rows_text
from clinforma.state import RunState
from clinforma.trace import read_trace


def load_run(run_dir: str | Path) -> tuple[RunState, list[dict], dict | None]:
    d = Path(run_dir)
    score = json.loads((d / "score.json").read_text()) if (d / "score.json").exists() else None
    return RunState.load(d), read_trace(d), score


def _cell(x) -> str:
    return str(x if x is not None else "").replace("|", "\\|").replace("\n", " ").strip()


def _table(header: list[str], rows: list[list]) -> list[str]:
    if not rows:
        return []
    return (["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
            + ["| " + " | ".join(_cell(c) for c in r) + " |" for r in rows] + [""])


def case_study_md(state: RunState, events: list[dict], score: dict | None = None, title: str = "",
                  details: bool = False) -> str:
    status = (score or {}).get("status") or state.status
    out = [f"## {title or f'{state.task_id or state.run_id} / {state.system}'}", "",
           f"Run `{state.run_id}`: **{status}** (stopped: {state.stopped}).", "",
           "**Request.** " + " ".join(state.request.split()), ""]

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

    if score:
        out += ["**Score.**", ""]
        out += [f"- Demo data: {score.get('demo_rows')} rows, {score.get('demo_positive')} positive "
                f"(reference {score.get('ref_rows')}, {score.get('ref_positive')}); rows equal: "
                f"{score.get('demo_equal')}. Hidden patients failed: {score.get('hidden_failed')}.",
                f"- Should ask: {', '.join(f'`{k}`' for k in score.get('must_ask') or []) or 'none'}; asked: "
                f"{', '.join(f'`{k}`' for k in score.get('asked') or []) or 'none'} (recall {score.get('recall')}, "
                f"precision {score.get('precision')}).",
                f"- Before the audit the config was {'right' if score.get('pre_audit_correct') else 'wrong'}; "
                f"repair rounds: {score.get('repair_rounds')}.",
                f"- Cost: {score.get('tokens')} tokens, {score.get('calls')} LLM calls, {score.get('seconds')} s.", ""]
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
    a = ap.parse_args(argv)
    state, events, score = load_run(a.run_dir)
    md = case_study_md(state, events, score, a.title, a.details)
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(md)
    print(md)


if __name__ == "__main__":
    main()
