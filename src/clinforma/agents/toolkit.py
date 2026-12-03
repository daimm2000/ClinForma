"""Shared run context and the tools agents can call (lookup, run on demo, test on patients, ask_user).

All three systems use these same tool functions, so they get the same tools (CLAUDE.md rule 4).
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from clinforma.agents.questions import QuestionDesk
from clinforma.agents.schemas import AuditPatient, QuestionDraft
from clinforma.audit import AuditReport, run_audit
from clinforma.llm import LLMClient, Tool, ToolArgError, brief_error
from clinforma.state import Caps, RunState
from clinforma.tools.client import ToolClient
from clinforma.trace import Trace

PATIENTS = TypeAdapter(list[AuditPatient])


@dataclass
class Context:
    llm: LLMClient
    tools: ToolClient
    desk: QuestionDesk
    trace: Trace
    caps: Caps
    state: RunState
    run_dir: Path | None = None
    lock: threading.RLock = field(default_factory=threading.RLock)

    def sync(self) -> None:
        """Copy live counters into the state and checkpoint it."""
        with self.lock:
            self.state.questions = list(self.desk.asked)
            self.state.rejected_questions = list(self.desk.rejected)
            self.state.usage = self.llm.budget.to_dict()
            if self.run_dir is not None:
                self.state.save(self.run_dir)

    def node(self, name: str, summary: str = "", status: str = "done", seconds: float = 0.0) -> None:
        from clinforma.state import NodeRecord

        self.state.nodes.append(NodeRecord(node=name, status=status, summary=summary, seconds=round(seconds, 2)))
        self.trace.event("node", node=name, status=status, summary=summary)
        self.sync()


# ---------------------------------------------------------------------------
# Tool results
# ---------------------------------------------------------------------------

def lookup_text(res: dict) -> str:
    if not isinstance(res, dict):
        return str(res)
    if res.get("error"):
        return f"ERROR: {res['error']}"
    lines = [f"{res.get('total_matches', 0)} matches for {res.get('query')!r} (most frequent first):",
             "code | description | events | patients | unit | min / median / max"]
    for m in res.get("matches", []):
        rng = ""
        if m.get("value_p50") is not None:
            rng = f"{m.get('value_min')} / {m.get('value_p50')} / {m.get('value_max')}"
        lines.append(f"{m['code']} | {m.get('description') or ''} | {m.get('count')} | {m.get('n_subjects')} | "
                     f"{m.get('unit') or ''} | {rng}")
    return "\n".join(lines)


def demo_summary(res: dict, n_rows: int = 5) -> dict:
    if not isinstance(res, dict):
        return {"ok": False, "error": str(res)}
    if not res.get("ok"):
        return {"ok": False, "error": res.get("error")}
    return {"ok": True, "rows": res.get("n_rows"), "positive": res.get("n_positive"),
            "patients": res.get("n_subjects"), "first_rows": (res.get("rows") or [])[:n_rows]}


def run_on_demo(ctx: Context, config_yaml: str, by: str, reason: str) -> dict:
    res = ctx.tools.call("run_aces", {"config_yaml": config_yaml, "dataset": "demo", "max_rows": 5})
    summary = demo_summary(res)
    with ctx.lock:
        ctx.state.add_config(config_yaml, by, reason, demo=summary)
    return summary


def audit_text(rep: AuditReport) -> str:
    if not rep.ok:
        return f"NOT RUN: {rep.error}"
    lines = [f"{rep.n_passed}/{rep.n_patients} patients pass"]
    for r in rep.results:
        mark = "PASS" if r.passed else "FAIL"
        lines.append(f"- #{r.index} {mark} ({', '.join(r.probes) or '-'}): {r.note}"
                     + ("" if r.passed else f"\n    {r.diff}"))
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------

LOOKUP_DOC = """Search the demo vocabulary (codes and aggregate counts only).
args: {"query": words that must all appear in the code or description, e.g. "creatinine", or a regex over codes
starting with ^, e.g. "^DIAGNOSIS//ICD//(9CM//428|10CM//I50)", to see exactly which codes a predicate matches;
"prefix": optional code prefix filter such as LAB, DIAGNOSIS, MEDICATION, ICU_CHART, HOSPITAL_ADMISSION;
"limit": optional, default 15}"""

RUN_DOC = """Run an ACES config on the demo data (100 patients).
args: {"config_yaml": the complete config}. Returns ok or the ACES error, the number of rows, positives and
patients, and the first rows."""

TEST_DOC = """Run an ACES config on your synthetic test patients and compare with the rows you expect.
args: {"config_yaml": the complete config, "patients": [{"probes": [decision-point keys], "note": one sentence,
"events": [{"time": "YYYY-MM-DD HH:MM", "code": exact code, "value": number or null}],
"expected": [{"prediction_time": "YYYY-MM-DD HH:MM", "label": true|false}] ([] = excluded)}]}.
Returns pass/fail per patient with the rows produced. At most {n} calls."""

ASK_DOC = """Ask the user one question about a decision the request leaves open.
args: {"key": decision-point key, "question": plain language, "alternatives": [alternative 1, alternative 2],
"patient": {"note": one sentence, "events": [{"time": "YYYY-MM-DD HH:MM", "code": exact code, "value": null}]},
"outcomes": [outcome under alternative 1, outcome under alternative 2], each positive|negative|excluded}.
The two outcomes must differ. Returns the user's answer, or why the question was rejected (a rejected question
is not shown to the user and does not count). At most {n} questions per task."""


def lookup_tool(ctx: Context) -> Tool:
    def run(args: dict) -> str:
        q = args.get("query")
        if not q or not isinstance(q, str):
            raise ToolArgError('lookup_codes needs "query" (a string)')
        try:
            limit = max(1, min(int(args.get("limit") or 15), 40))
        except (TypeError, ValueError):
            raise ToolArgError('"limit" must be an integer') from None
        res = ctx.tools.call("lookup_codes", {"query": q, "limit": limit, "prefix": args.get("prefix") or None})
        return lookup_text(res)
    return Tool("lookup_codes", LOOKUP_DOC, run)


def run_config_tool(ctx: Context, by: str) -> Tool:
    def run(args: dict) -> dict:
        y = args.get("config_yaml")
        if not y or not isinstance(y, str):
            raise ToolArgError('run_config needs "config_yaml" (the complete YAML as a string)')
        out = run_on_demo(ctx, y, by, "run_config")
        ctx.sync()
        return out
    return Tool("run_config", RUN_DOC, run)


def parse_patients(raw) -> list[AuditPatient]:
    try:
        return PATIENTS.validate_python(raw)
    except ValidationError as e:
        raise ToolArgError("invalid patients:\n" + brief_error(e)) from None


def test_config_tool(ctx: Context, by: str, max_calls: int) -> Tool:
    used = {"n": 0}

    def run(args: dict) -> str:
        y = args.get("config_yaml")
        if not y or not isinstance(y, str):
            raise ToolArgError('test_config needs "config_yaml"')
        patients = parse_patients(args.get("patients"))
        if not patients:
            raise ToolArgError('test_config needs at least one patient in "patients"')
        if used["n"] >= max_calls:
            return f"LIMIT: test_config was already called {max_calls} times; finish with your best config."
        rep = run_audit(y, patients, ctx.tools)
        if rep.ok:  # calls with invalid patients or a broken config do not count
            used["n"] += 1
            st = ctx.state
            if st.pre_audit_config is None:
                st.pre_audit_config = y
            else:
                st.repair_rounds += 1
            st.audit_patients = patients
            st.audit_reports.append(rep)
            cv = st.add_config(y, by, "test_config")
            cv.audit = rep
            ctx.trace.event("audit", by=by, round=len(st.audit_reports), passed=rep.n_passed, total=rep.n_patients,
                            report=rep)
            ctx.sync()
        return audit_text(rep) + (f"\n({max_calls - used['n']} test_config calls left)" if rep.ok else "")
    return Tool("test_config", TEST_DOC.replace("{n}", str(max_calls)), run)


def ask_tool(ctx: Context, asked_by: str) -> Tool:
    def run(args: dict):
        try:
            q = QuestionDraft.model_validate(args)
        except ValidationError as e:
            raise ToolArgError("invalid question:\n" + brief_error(e)) from None
        answer, err = ctx.desk.ask(q, asked_by)
        ctx.sync()
        if err:
            return f"REJECTED (not shown to the user, not counted): {err}"
        return {"answer": answer, "questions_left": ctx.desk.remaining}

    doc = ASK_DOC.replace("{n}", str(ctx.desk.cap))
    return Tool("ask_user", doc, run)


def best_config(state: RunState) -> str | None:
    """The best config so far: among configs that ran on the demo data, the one that passed the most
    audit patients (latest wins ties); otherwise the latest config that ran."""
    ran = [c for c in state.configs if c.demo and c.demo.get("ok")]
    audited = [c for c in state.configs if c.audit is not None and c.audit.ok]
    if audited:
        best = max(audited, key=lambda c: (c.audit.n_passed, c.version))
        return best.yaml
    if ran:
        return ran[-1].yaml
    return state.configs[-1].yaml if state.configs else None
