"""ClinForma demo (brief §8): one screen, one flow.

    streamlit run demo/app.py                                       # live
    streamlit run demo/app.py -- --replay demo/replays/hf_adaptive_final  # play back a saved run (labelled REPLAY)

Options after ``--``: ``--system {adaptive,fixed,single}``, ``--tools {mcp,local}``.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from clinforma.agents.questions import NO_PREFERENCE  # noqa: E402
from clinforma.live import (LiveRun, Replay, audit_rows, cohort_summary, cost_summary, load_replay,  # noqa: E402
                            progress, review_rows, spec_rows, state_at, triage_rows)
from clinforma.llm import LLMConfig  # noqa: E402
from clinforma.state import SYSTEMS, Caps, RunState  # noqa: E402

SAMPLES = json.loads((ROOT / "demo" / "sample_inputs.json").read_text())
STEP_LABEL = {"triage": "Triage", "proposals": "Specialists propose", "questions": "Questions",
              "resolve": "Codes for your answers",
              "implement+audit": "Config + audit", "repair": "Repair", "done": "Done", "agent": "Single agent"}
MARK = {"done": "✅", "active": "⏳", "todo": "▫️"}


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--replay", default=os.environ.get("CLINFORMA_REPLAY"))
    ap.add_argument("--system", default=os.environ.get("CLINFORMA_DEMO_SYSTEM", "adaptive"), choices=SYSTEMS)
    ap.add_argument("--tools", default=os.environ.get("TOOLS_BACKEND", "mcp"), choices=["mcp", "local"])
    a, _ = ap.parse_known_args(sys.argv[1:])
    return a


# ---------------------------------------------------------------------------
# Panels (shared by live and replay)
# ---------------------------------------------------------------------------

def show_progress(events: list[dict], system: str) -> None:
    steps = progress(events, system)
    cols = st.columns(len(steps))
    for col, (step, status) in zip(cols, steps):
        col.markdown(f"{MARK[status]} **{STEP_LABEL.get(step, step)}**" if status != "todo"
                     else f"{MARK[status]} {STEP_LABEL.get(step, step)}")
    last = [e for e in events if e.get("kind") in ("llm_call", "tool_step", "node", "audit", "question", "config")]
    if last and not any(e.get("kind") == "run_end" for e in events):
        st.caption("Now: " + describe(last[-1]))


def describe(e: dict) -> str:
    k = e.get("kind")
    if k == "llm_call":
        return f"{e.get('role')} answered ({(e.get('usage') or {}).get('tokens', 0):,} tokens" \
               + (", cached" if e.get("cached") else "") + ")"
    if k == "tool_step":
        return f"{e.get('role', 'agent')} step {e.get('step')}: {e.get('action')}: {str(e.get('thought'))[:120]}"
    if k == "node":
        return f"{e.get('node')}: {e.get('summary')}"
    if k == "audit":
        return f"audit round {e.get('round')}: {e.get('passed')}/{e.get('total')} patients pass"
    if k == "question":
        return f"question about {e.get('key')}"
    if k == "review":
        cats = [v.get("category", "").replace("_", " ") for v in e.get("verdicts") or []]
        if e.get("issues") is not None:
            return f"specialists reviewed the config: {len(e['issues'])} issue(s)"
        return "failure review: " + (", ".join(f"{cats.count(c)} {c}" for c in dict.fromkeys(cats)) or "nothing to route")
    if k == "config":
        demo = e.get("demo") or {}
        return "config written: " + ("runs on the demo data" if demo.get("ok") else f"ACES error: {demo.get('error')}")
    if k == "ambiguity_open":
        n = len(e.get("patients") or [])
        return f"no answer from the user: the spec stays, the config stands ({n} test patient(s) left open)"
    return str(k)


def show_triage(state: RunState) -> None:
    if not state.triage:
        return
    st.subheader("1 · Triage")
    called, skipped = triage_rows(state)
    c1, c2 = st.columns(2)
    c1.markdown("**Specialists called**")
    c1.dataframe(called, hide_index=True, width="stretch")
    c2.markdown("**Specialists skipped**")
    c2.dataframe(skipped or [{"specialist": "(none)", "reason": "the fixed workflow calls every specialist"}],
                 hide_index=True, width="stretch")
    open_keys = [k["key"] for k in state.triage.get("keys", []) if not k.get("settled")]
    st.caption("Open decisions after reading the request: " + (", ".join(open_keys) or "none"))


def show_patient(draft) -> None:
    st.dataframe([{"time": e.time or "(static)", "code": e.code, "value": e.value} for e in draft.patient.events],
                 hide_index=True, width="stretch")


def show_question_card(draft, asked_by: str, answer: str | None = None, run: LiveRun | None = None,
                       idx: int = 0) -> None:
    with st.container(border=True):
        st.markdown(f"**{draft.question}**  \n`{draft.key}` · asked by {asked_by}")
        st.caption(f"Example patient: {draft.patient.note}")
        show_patient(draft)
        cols = st.columns(2)
        for i, (alt, out) in enumerate(zip(draft.alternatives, draft.outcomes)):
            cols[i].markdown(f"**Option {i + 1}:** {alt}  \n→ this patient is **{out}**")
        if answer is not None:
            st.success(f"Answer: {answer}")
        elif run is not None:
            b = st.columns(3)
            if b[0].button(f"Option 1: {draft.alternatives[0][:60]}", key=f"a1-{idx}", type="primary"):
                run.answer(draft.alternatives[0])
                st.rerun(scope="fragment")
            if b[1].button(f"Option 2: {draft.alternatives[1][:60]}", key=f"a2-{idx}", type="primary"):
                run.answer(draft.alternatives[1])
                st.rerun(scope="fragment")
            if b[2].button("No preference", key=f"np-{idx}"):
                run.answer(NO_PREFERENCE)
                st.rerun(scope="fragment")


def show_questions(state: RunState, n_answered: int | None = None, run: LiveRun | None = None) -> None:
    asked = state.questions if n_answered is None else state.questions[:n_answered]
    pending = run.pending if run is not None else None
    if not asked and pending is None:
        return
    st.subheader("2 · Questions for you")
    st.caption("Only decisions that change some patient's label are asked; each comes with a concrete patient.")
    for i, q in enumerate(asked):
        show_question_card(q.draft, q.asked_by, q.answer, idx=i)
    if pending is not None and not pending.event.is_set():
        show_question_card(pending.draft, "the team", None, run=run, idx=len(asked))


def show_spec(state: RunState) -> None:
    rows = spec_rows(state)
    if not rows:
        return
    st.subheader("3 · Task spec: who decided what")
    st.dataframe(rows, hide_index=True, width="stretch",
                 column_config={"value": st.column_config.TextColumn(width="large")})


def show_config(state: RunState, n_configs: int | None = None) -> None:
    configs = state.configs if n_configs is None else state.configs[:n_configs]
    if not configs:
        return
    st.subheader("4 · ACES config")
    cv = configs[-1]
    demo = cv.demo or {}
    status = (f"runs on the demo data: {demo.get('rows')} samples, {demo.get('positive')} positive"
              if demo.get("ok") else f"ACES error: {demo.get('error')}")
    st.caption(f"Version {cv.version} by {cv.by} ({cv.reason}); {status}. {len(configs)} version(s) so far.")
    st.code(cv.yaml, language="yaml")


def show_audit(state: RunState, n_rounds: int | None = None, events: list[dict] | None = None) -> None:
    n = len(state.audit_reports) if n_rounds is None else min(n_rounds, len(state.audit_reports))
    if n == 0:
        return
    st.subheader("5 · Audit on synthetic boundary patients")
    st.caption("The auditor wrote these patients and their expected rows from the spec, without seeing the config. "
               "After every repair, all patients run again.")
    for i in range(n):
        rep = state.audit_reports[i]
        title = (f"Round {i + 1}: {rep.n_passed}/{rep.n_patients} pass" if rep.ok
                 else f"Round {i + 1}: not run ({rep.error})")
        with st.expander(title, expanded=(i == n - 1)):
            if rep.ok:
                st.dataframe(audit_rows(state, i), hide_index=True, width="stretch")
            routed = review_rows(events or [], i + 1)
            if routed:
                st.markdown("**Failure review: what went wrong, and where code sent it**")
                st.dataframe(routed, hide_index=True, width="stretch")


def show_result(state: RunState, events: list[dict]) -> None:
    st.subheader("6 · Result")
    coh = cohort_summary(state)
    cost = cost_summary(state, events)
    c = st.columns(6)
    if coh:
        c[0].metric("Samples (demo data)", f"{coh['samples']:,}")
        c[1].metric("Positive", f"{coh['positive']:,}")
        c[2].metric("Prevalence", f"{100 * coh['prevalence']:.1f}%" if coh["prevalence"] is not None else "–")
    c[3].metric("LLM calls", cost["llm calls"], help=f"{cost['cached calls']} served from the response cache")
    c[4].metric("Tokens", f"{cost['tokens'] / 1000:.0f}k")
    c[5].metric("Time", f"{cost['seconds']:.0f} s")
    if state.stopped:
        st.caption(f"Stopped: {state.stopped}" + (f" · cached LLM replies: {cost['cached calls']}"
                                                   if cost["cached calls"] else ""))


def show_all(state: RunState | None, events: list[dict], system: str, run: LiveRun | None = None,
             reveal: dict | None = None) -> None:
    show_progress(events, system)
    if state is None:
        return
    r = reveal or {}
    if r.get("triage", True):
        show_triage(state)
    show_questions(state, r.get("questions"), run)
    if r.get("spec", True):
        show_spec(state)
    show_config(state, r.get("configs"))
    show_audit(state, r.get("audits"), events)
    if r.get("done", state.status != "running"):
        show_result(state, events)


# ---------------------------------------------------------------------------
# Live
# ---------------------------------------------------------------------------

def live_page(args: argparse.Namespace) -> None:
    cfg = LLMConfig.from_env()
    with st.sidebar:
        st.markdown("### Settings")
        system = st.selectbox("System", SYSTEMS, index=SYSTEMS.index(args.system))
        reuse = st.checkbox("Reuse cached LLM replies (rehearsal)", value=False,
                            help="Off: every call goes to the model. On: identical calls replay from the cache.")
        st.caption(f"Model: {cfg.provider} / {cfg.model} (effort {cfg.effort}) · tools over {args.tools.upper()}")
        st.caption(f"Caps: {Caps().max_questions} questions, {Caps().token_cap:,} tokens, "
                   f"{Caps().max_repair_rounds} repair rounds")

    st.title("ClinForma")
    st.caption("From a clinician's request to a tested ACES task config over MIMIC-IV demo data (MEDS).")
    pick = st.selectbox("Example request", [s["label"] for s in SAMPLES])
    sample = next(s for s in SAMPLES if s["label"] == pick)
    request = st.text_area("Request", value=sample["request"], height=80)
    c1, c2, _ = st.columns([1, 1, 4])
    if c1.button("Run", type="primary", disabled=_running()):
        start_run(system, request, args.tools, reuse)
    if c2.button("Stop", disabled=not _running()):
        st.session_state["run"].cancel()
    run_panel()


def _running() -> bool:
    run = st.session_state.get("run")
    return bool(run and run.running)


def start_run(system: str, request: str, tools: str, reuse: bool, run_index: int | None = None) -> None:
    idx = 0 if reuse else (run_index if run_index is not None else int(time.time()) % 1_000_000)
    run = LiveRun(system, request, caps=Caps(), use_cache=True, tools_backend=tools, run_index=idx)
    st.session_state["run"] = run
    st.session_state["run_args"] = (system, request, tools, reuse, idx)
    run.start()


@st.fragment(run_every=1.0)
def run_panel() -> None:
    run: LiveRun | None = st.session_state.get("run")
    if run is None:
        st.info("Pick or type a request and press Run.")
        return
    if run.error:
        st.error(f"The run stopped: {run.error}")
        if st.button("Retry", type="primary"):
            system, request, tools, reuse, idx = st.session_state["run_args"]
            start_run(system, request, tools, reuse, run_index=idx)  # completed calls replay from the cache
            st.rerun()
        if run.error_detail:
            with st.expander("Details"):
                st.code(run.error_detail)
    show_all(run.snapshot(), list(run.events), run.system, run=run)


# ---------------------------------------------------------------------------
# Replay
# ---------------------------------------------------------------------------

def replay_page(rep: Replay) -> None:
    st.set_page_config(page_title="ClinForma — REPLAY", layout="wide")
    st.title("ClinForma")
    st.warning(f"**REPLAY** — playing back a saved run recorded {rep.recorded} "
               f"({rep.state.system} system, model {rep.state.meta.get('llm', {}).get('model', '?')}). "
               "Nothing on this screen is computed live.", icon="⏯️")
    st.text_area("Request", value=rep.state.request, height=80, disabled=True)
    ss = st.session_state
    ss.setdefault("pos", 0)
    ss.setdefault("playing", False)
    c = st.columns([1, 1, 1, 1, 3])
    if c[0].button("▶ Play", type="primary"):
        ss["playing"] = True
    if c[1].button("⏸ Pause"):
        ss["playing"] = False
    if c[2].button("Step"):
        ss["pos"] = _next_stop(rep, ss["pos"])
    if c[3].button("Show all"):
        ss["pos"], ss["playing"] = len(rep.events), False
    ss["speed"] = c[4].select_slider("Speed", options=[1, 2, 4, 8], value=ss.get("speed", 2),
                                     format_func=lambda x: f"{x}x")
    replay_panel(rep)


STOPS = {"node", "answer", "audit", "config", "run_end"}


def _next_stop(rep: Replay, pos: int) -> int:
    for i in range(pos, len(rep.events)):
        if rep.events[i].get("kind") in STOPS:
            return i + 1
    return len(rep.events)


@st.fragment(run_every=0.7)
def replay_panel(rep: Replay) -> None:
    ss = st.session_state
    if ss.get("playing") and ss["pos"] < len(rep.events):
        ss["pos"] = min(len(rep.events), ss["pos"] + ss.get("speed", 2))
    elif ss["pos"] >= len(rep.events):
        ss["playing"] = False
    pos = ss["pos"]
    st.progress(pos / max(1, len(rep.events)), text=f"replay: event {pos} of {len(rep.events)}")
    show_all(rep.state, rep.events[:pos], rep.state.system, reveal=state_at(rep, pos))


def main() -> None:
    args = parse_args()
    if args.replay:
        replay_page(load_replay(args.replay if Path(args.replay).is_absolute() else ROOT / args.replay))
    else:
        st.set_page_config(page_title="ClinForma", layout="wide")
        live_page(args)


main()
