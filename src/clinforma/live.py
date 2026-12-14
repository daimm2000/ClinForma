"""Runs for the demo UI (brief §8): a run in a background thread that pauses at each question until the UI
answers it, saved runs loaded for replay, and the tables the UI shows. No Streamlit here, so it is testable.
"""

from __future__ import annotations

import json
import threading
import traceback
from dataclasses import dataclass, field
from pathlib import Path

from clinforma.agents.schemas import QuestionDraft
from clinforma.llm import LLMConfig
from clinforma.orchestrator import new_run_id, run_system
from clinforma.paths import runs_dir
from clinforma.state import Caps, RunState, is_single_agent
from clinforma.trace import read_trace


class RunCancelled(Exception):
    pass


@dataclass
class PendingQuestion:
    draft: QuestionDraft
    answer: str | None = None
    event: threading.Event = field(default_factory=threading.Event)


class UIUser:
    """The question channel for the demo: ``ask`` blocks the run until ``answer`` is called."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.pending: PendingQuestion | None = None
        self.cancelled = threading.Event()

    def ask(self, q: QuestionDraft) -> str:
        pq = PendingQuestion(q)
        with self._lock:
            self.pending = pq
        while not pq.event.wait(0.2):
            if self.cancelled.is_set():
                raise RunCancelled("the run was stopped from the UI")
        with self._lock:
            self.pending = None
        return pq.answer or ""

    def answer(self, text: str) -> bool:
        with self._lock:
            pq = self.pending
            if pq is None or pq.event.is_set():
                return False
            pq.answer = text
            pq.event.set()
            return True


class LiveRun:
    """One system on one request, in a daemon thread. The UI polls ``events``, ``pending`` and ``snapshot()``."""

    def __init__(self, system: str, request: str, *, llm_cfg: LLMConfig | None = None, caps: Caps | None = None,
                 use_cache: bool = False, tools_backend: str = "mcp", backend=None, run_dir: str | Path | None = None,
                 run_index: int = 0):
        self.system, self.request = system, request
        self.kw = dict(llm_cfg=llm_cfg, caps=caps, use_cache=use_cache, tools_backend=tools_backend, backend=backend,
                       run_index=run_index)
        self.run_dir = Path(run_dir) if run_dir else runs_dir() / new_run_id(system, "demo", run_index)
        self.events: list[dict] = []
        self.user = UIUser()
        self.state: RunState | None = None
        self.error: str | None = None
        self.error_detail: str | None = None
        self.thread = threading.Thread(target=self._run, name=f"clinforma-{system}", daemon=True)

    def start(self) -> "LiveRun":
        self.thread.start()
        return self

    def _run(self) -> None:
        try:
            self.state = run_system(self.system, self.request, user=self.user, run_dir=self.run_dir,
                                    listeners=[self.events.append], **self.kw)
            if self.state.status == "failed":
                self.error = self.state.error or "the run failed"
        except RunCancelled as e:
            self.error = str(e)
        except Exception as e:  # shown in the UI with a retry button
            self.error = f"{type(e).__name__}: {e}"
            self.error_detail = traceback.format_exc()

    @property
    def running(self) -> bool:
        return self.thread.is_alive()

    @property
    def pending(self) -> PendingQuestion | None:
        return self.user.pending

    def answer(self, text: str) -> bool:
        return self.user.answer(text)

    def cancel(self) -> None:
        self.user.cancelled.set()

    def snapshot(self) -> RunState | None:
        """The final state, or the latest checkpoint while the run is going."""
        if self.state is not None:
            return self.state
        p = self.run_dir / "state.json"
        if p.exists():
            try:
                return RunState.load(p)
            except (json.JSONDecodeError, ValueError):
                return None
        return None


# ---------------------------------------------------------------------------
# Replay
# ---------------------------------------------------------------------------

@dataclass
class Replay:
    run_dir: Path
    state: RunState
    events: list[dict]

    @property
    def recorded(self) -> str:
        return str(self.state.meta.get("started") or (self.events[0].get("ts") if self.events else "?"))


def load_replay(path: str | Path) -> Replay:
    """A saved run: a folder with state.json and trace.jsonl (or the path of either file)."""
    p = Path(path)
    d = p if p.is_dir() else p.parent
    return Replay(run_dir=d, state=RunState.load(d / "state.json"), events=read_trace(d / "trace.jsonl"))


def state_at(replay: Replay, n_events: int) -> dict:
    """What the replay has revealed after ``n_events`` trace events: which panels to show."""
    shown = replay.events[:n_events]
    kinds = {e.get("kind") for e in shown}
    nodes = [e.get("node") for e in shown if e.get("kind") == "node"]
    return {
        "triage": "triage" in nodes,
        "questions": sum(e.get("kind") == "answer" for e in shown),
        "spec": "questions" in nodes or "run_end" in kinds or is_single_agent(replay.state.system),
        "configs": sum(e.get("kind") == "config" for e in shown) or (1 if "run_end" in kinds else 0),
        "audits": sum(e.get("kind") == "audit" for e in shown),
        "done": "run_end" in kinds,
    }


def save_replay(run_dir: str | Path, dest: str | Path, max_demo_rows: int = 0) -> Path:
    """Copy a run for replay, dropping demo-data rows (counts stay): only synthetic patients are kept."""
    src, out = Path(run_dir), Path(dest)
    out.mkdir(parents=True, exist_ok=True)
    state = RunState.load(src / "state.json")
    for cv in state.configs:
        if cv.demo:
            cv.demo["first_rows"] = (cv.demo.get("first_rows") or [])[:max_demo_rows]
    state.meta["run_dir"] = str(out)
    state.save(out)
    lines = []
    for rec in read_trace(src / "trace.jsonl"):
        res = rec.get("result")
        if rec.get("kind") == "tool_call" and isinstance(res, dict) and "rows" in res:
            rec["result"] = {**res, "rows": (res.get("rows") or [])[:max_demo_rows]}
        if rec.get("kind") == "config" and isinstance(rec.get("demo"), dict):
            rec["demo"] = {**rec["demo"], "first_rows": (rec["demo"].get("first_rows") or [])[:max_demo_rows]}
        lines.append(json.dumps(rec, default=str))
    (out / "trace.jsonl").write_text("\n".join(lines) + "\n")
    return out


# ---------------------------------------------------------------------------
# Tables for the UI
# ---------------------------------------------------------------------------

def spec_rows(state: RunState) -> list[dict]:
    rows = []
    for k, f in sorted(state.spec.fields.items(), key=lambda kv: _key_order(kv[0])):
        rows.append({"key": k, "value": f.value or "(open)", "source": f.source.value if f.source else "",
                     "decided by": f.decided_by or "", "owner": f.owner, "status": f.status.value})
    return rows


def _key_order(key: str) -> tuple[int, str]:
    from clinforma.spec import FIXED_KEYS

    return (list(FIXED_KEYS).index(key), key) if key in FIXED_KEYS else (len(FIXED_KEYS), key)


def triage_rows(state: RunState) -> tuple[list[dict], list[dict]]:
    t = state.triage or {}
    called = set(t.get("called") or [])
    sel = [{"specialist": s["specialist"], "reason": s["reason"]} for s in t.get("selected", [])]
    sel += [{"specialist": n, "reason": "owns a concept"} for n in called if n not in {s["specialist"] for s in sel}]
    skipped = [{"specialist": s["specialist"], "reason": s["reason"]} for s in t.get("skipped", [])
               if s["specialist"] not in called]
    return sel, skipped


def audit_rows(state: RunState, round_index: int) -> list[dict]:
    rep = state.audit_reports[round_index]
    return [{"#": r.index + 1, "tests": ", ".join(r.probes), "patient": r.note,
             "expected": _rows_text(r.expected), "config produced": _rows_text(r.actual),
             "pass": "PASS" if r.passed else "FAIL"} for r in rep.results]


VERDICT_LABEL = {"config_bug": "config bug", "spec_ambiguity": "spec ambiguity",
                 "expectation_error": "expectation error"}


def review_rows(events: list[dict], round_no: int) -> list[dict]:
    """The failure review of audit round ``round_no``: each verdict and where code sent it (adaptive), or the
    specialists' review issues (fixed). Patients are numbered from 1 on screen, as in the audit tiles (the run
    keeps their 0-based index)."""
    out = []
    for e in events:
        if e.get("kind") != "review" or e.get("round") != round_no:
            continue
        for v in e.get("verdicts") or []:
            p = v.get("patient")
            out.append({"#": p + 1 if isinstance(p, int) else p, "verdict": VERDICT_LABEL.get(v.get("category"), v.get("category")),
                        "key": v.get("key"), "why": v.get("explanation"), "sent to": v.get("sent_to")})
        for i in e.get("issues") or []:
            out.append({"#": None, "verdict": f"review by {i.get('by')}", "key": i.get("key") or "general",
                        "why": i.get("problem"), "sent to": "implementer"})
    return out


def _rows_text(rows: list[tuple[str, bool]]) -> str:
    return "; ".join(f"{t} {'positive' if lab else 'negative'}" for t, lab in rows) or "excluded"


def cohort_summary(state: RunState) -> dict | None:
    """Cohort size and prevalence of the final config on the demo data."""
    for cv in reversed(state.configs):
        if cv.yaml == state.final_config and cv.demo and cv.demo.get("ok"):
            rows, pos = cv.demo.get("rows") or 0, cv.demo.get("positive") or 0
            return {"samples": rows, "positive": pos, "patients": cv.demo.get("patients"),
                    "prevalence": (pos / rows) if rows else None}
    return None


def cost_summary(state: RunState, events: list[dict]) -> dict:
    calls = [e for e in events if e.get("kind") == "llm_call"]
    total = (state.usage or {}).get("total") or {}
    tokens = total.get("tokens") or sum((e.get("usage") or {}).get("tokens", 0) for e in calls)
    return {"tokens": tokens, "llm calls": len(calls), "cached calls": sum(bool(e.get("cached")) for e in calls),
            "seconds": round(state.seconds or (events[-1].get("elapsed_s", 0) if events else 0), 1)}


STEPS = ["triage", "proposals", "questions", "resolve", "implement+audit", "repair", "done"]
OPTIONAL = ("resolve", "repair")  # only when an answer names codes / when the audit fails


def progress(events: list[dict], system: str) -> list[tuple[str, str]]:
    """(step, done|active|todo) for the step tracker."""
    if is_single_agent(system):
        finished = any(e.get("kind") == "run_end" for e in events)
        return [("agent", "done" if finished else "active"), ("done", "done" if finished else "todo")]
    seen = {("repair" if str(e.get("node", "")).startswith("repair") else e.get("node"))
            for e in events if e.get("kind") == "node"}
    if any(e.get("kind") == "run_end" for e in events):
        seen.add("done")
    out, active_set = [], False
    for s in STEPS:
        if s in seen:
            out.append((s, "done"))
        elif not active_set and s not in OPTIONAL:
            out.append((s, "active"))
            active_set = True
        else:
            out.append((s, "todo"))
    return out


def main(argv: list[str] | None = None) -> int:
    """``python -m clinforma.live save <run_dir> <dest>``: save a run for the demo's replay mode."""
    import argparse

    ap = argparse.ArgumentParser(prog="python -m clinforma.live")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("save", help="copy a run folder for replay, without demo-data rows")
    s.add_argument("run_dir")
    s.add_argument("dest")
    a = ap.parse_args(argv)
    out = save_replay(a.run_dir, a.dest)
    rep = load_replay(out)
    print(f"saved {out}: {rep.state.system}, {len(rep.events)} events, stopped {rep.state.stopped}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
