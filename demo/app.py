"""ClinForma demo (brief §8): one screen, one flow.

    streamlit run demo/app.py                                       # live
    streamlit run demo/app.py -- --replay demo/replays/hf_adaptive_final  # play back a saved run (labelled REPLAY)

Options after ``--``: ``--system {adaptive,fixed,single}``, ``--tools {mcp,local}``,
``--provider {gemini,claude_code}`` (default ``CLINFORMA_DEMO_PROVIDER`` or gemini: the demo then draws on the
Google Cloud project, not on the Claude subscription; the sidebar switches it).

While the model works, the page shows the team at work (``clinforma.demo_ui``): a map of the agents with the one
working now pulsing, a feed of what each agent just did, and a card on what the current step is for.
"""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
import sys
import time
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from clinforma import demo_ui as ui  # noqa: E402
from clinforma.agents.questions import NO_PREFERENCE  # noqa: E402
from clinforma.live import (LiveRun, Replay, audit_rows, cohort_summary, cost_summary, load_replay,  # noqa: E402
                            review_rows, spec_rows, state_at, triage_rows)
from clinforma.llm import LLMConfig  # noqa: E402
from clinforma.state import SYSTEMS, Caps, RunState  # noqa: E402

SAMPLES = json.loads((ROOT / "demo" / "sample_inputs.json").read_text())
PROVIDERS = {"gemini": "Gemini 3.8 Flash (Vertex AI)", "claude_code": "Claude Sonnet 5.5 (Claude CLI)"}


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--replay", default=os.environ.get("CLINFORMA_REPLAY"))
    ap.add_argument("--system", default=os.environ.get("CLINFORMA_DEMO_SYSTEM", "adaptive"), choices=SYSTEMS)
    ap.add_argument("--tools", default=os.environ.get("TOOLS_BACKEND", "mcp"), choices=["mcp", "local"])
    ap.add_argument("--provider", default=ui.demo_provider(), choices=list(PROVIDERS))
    a, _ = ap.parse_known_args(sys.argv[1:])
    return a


def html(s: str) -> None:
    st.markdown(s, unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Panels (shared by live and replay)
# ---------------------------------------------------------------------------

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


def show_live(state: RunState | None, events: list[dict], system: str, run: LiveRun | None, elapsed: float,
              model: str, replay_question: tuple | None = None, replay: bool = False) -> None:
    """The live view: numbers, the agent map, the question waiting for you, the feed and the step card."""
    pending = run is not None and run.pending is not None and not run.pending.event.is_set()
    html(ui.stats_html(events, elapsed, Caps().max_questions, "Agent time" if replay else "Elapsed"))
    html(ui.agent_map_html(events, system, state, pending=pending, model=model))
    if pending:
        asker = next((e.get("asked_by") for e in reversed(events) if e.get("kind") == "question"), None)
        show_pending(run, len(state.questions) if state is not None else 0, asker)
    elif replay_question is not None:
        show_replay_question(*replay_question)
    p = ui.map_progress(events, system, list(((state.triage or {}).get("called") or []) if state else []), pending)
    phase = "idle" if not events else ("questions" if p["turn"] else p["phase"])
    feed = ui.agent_clock(events) if replay else events  # a replay's clock is agent time
    html(f'<div class="cf-row2">{ui.feed_html(feed)}{ui.explain_html(phase, system)}</div>')
    if p["ended"] and state is not None:
        cost = cost_summary(state, events)
        html(ui.done_banner_html(state, events, cohort_summary(state), cost["seconds"], agent_only=replay))


def show_pending(run: LiveRun, n_asked: int, asked_by: str | None = None) -> None:
    draft, idx = run.pending.draft, n_asked
    html(ui.question_html(draft, ui.pretty(asked_by) if asked_by else "the team", idx + 1, pending=True))
    cols = st.columns(2, gap="medium")
    for i, (alt, out) in enumerate(zip(draft.alternatives, draft.outcomes)):
        with cols[i]:
            html(ui.option_html(i, alt, out))
            if st.button(f"Option {i + 1}: {alt[:60]}", key=f"a{i + 1}-{idx}", type="primary", width="stretch"):
                run.answer(alt)
                st.rerun(scope="fragment")
    if st.button("No preference", key=f"np-{idx}"):
        run.answer(NO_PREFERENCE)
        st.rerun(scope="fragment")


def show_replay_question(draft, asked_by: str | None, number: int, answer_at: int) -> None:
    """A replay waits at each question as the live run did: the card, the options, and a button that shows
    the answer recorded in the run."""
    html(ui.question_html(draft, ui.pretty(asked_by) if asked_by else "the team", number, pending=True))
    cols = st.columns(2, gap="medium")
    for i, (alt, out) in enumerate(zip(draft.alternatives, draft.outcomes)):
        with cols[i]:
            html(ui.option_html(i, alt, out))
    if st.button("Show the recorded answer", key=f"rq-{number}", type="primary"):
        st.session_state["pos"], st.session_state["playing"] = answer_at + 1, True
        st.rerun(scope="fragment")


def show_triage(state: RunState) -> None:
    if not state.triage:
        return
    st.subheader("1 Triage")
    called, skipped = triage_rows(state)
    open_keys = [k["key"] for k in state.triage.get("keys", []) if not k.get("settled")]
    html(ui.triage_html(called, skipped, open_keys))


def show_questions(state: RunState, n_answered: int | None = None, run: LiveRun | None = None) -> None:
    asked = state.questions if n_answered is None else state.questions[:n_answered]
    if not asked:
        return
    st.subheader("2 Questions for you")
    st.caption("Only decisions that change a patient's label are asked.")
    for i, q in enumerate(asked):
        html(ui.question_html(q.draft, q.asked_by, i + 1, answer=q.answer or ""))


def show_spec(state: RunState) -> None:
    rows = spec_rows(state)
    if not rows:
        return
    st.subheader("3 Task spec: who decided what")
    html(ui.spec_html(rows))


def show_config(state: RunState, n_configs: int | None = None) -> None:
    configs = state.configs if n_configs is None else state.configs[:n_configs]
    if not configs:
        return
    st.subheader("4 ACES config")
    cv = configs[-1]
    html(ui.config_html(cv.version, cv.by, cv.reason, cv.demo or {}, len(configs)))
    st.code(cv.yaml, language="yaml", height=420)


def show_audit(state: RunState, n_rounds: int | None = None, events: list[dict] | None = None) -> None:
    n = len(state.audit_reports) if n_rounds is None else min(n_rounds, len(state.audit_reports))
    if n == 0:
        return
    st.subheader("5 Audit on synthetic boundary patients")
    st.caption("Written from the spec, without seeing the config.")
    for i in range(n):
        rep = state.audit_reports[i]
        title = (f"Round {i + 1}: {rep.n_passed}/{rep.n_patients} pass" if rep.ok
                 else f"Round {i + 1}: not run ({rep.error})")
        with st.expander(title, expanded=(i == n - 1)):
            if rep.ok:
                html(ui.audit_tiles_html(rep))
            routed = review_rows(events or [], i + 1)
            if routed:
                html('<div class="cf-sub">Failure review: what went wrong, and where code sent it</div>')
                html(ui.table_html(routed, {"#": "5%", "verdict": "14%", "key": "18%", "sent to": "14%"}))
            if rep.ok:
                html('<details><summary class="cf-sub" style="cursor:pointer">Every patient: expected and produced '
                     'rows</summary>' + ui.table_html(audit_rows(state, i), {"#": "4%", "pass": "6%"}) + "</details>")


def show_result(state: RunState, events: list[dict]) -> None:
    st.subheader("6 Result")
    cost = cost_summary(state, events)
    html(ui.result_html(cohort_summary(state), cost, ui.answer_wait(events)))
    if state.stopped:
        st.caption(f"Stopped: {state.stopped} ({ui.STOP_TEXT.get(state.stopped, state.stopped)})"
                   + (f", cached LLM replies: {cost['cached calls']}" if cost["cached calls"] else ""))


def show_all(state: RunState | None, events: list[dict], system: str, run: LiveRun | None = None,
             reveal: dict | None = None, elapsed: float = 0.0, model: str = "the model",
             replay_question: tuple | None = None, replay: bool = False) -> None:
    show_live(state, events, system, run, elapsed, model, replay_question, replay)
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
    with st.sidebar:
        st.markdown("### Settings")
        system = st.selectbox("System", SYSTEMS, index=SYSTEMS.index(args.system),
                              format_func=lambda s: ui.SYSTEM_NAME.get(s, s))
        provider = st.selectbox("Model", list(PROVIDERS), index=list(PROVIDERS).index(args.provider),
                                format_func=PROVIDERS.get,
                                help="Gemini runs on the Google Cloud project; Claude uses the Claude subscription.")
        reuse = st.checkbox("Reuse cached LLM replies (rehearsal)", value=False,
                            help="Off: every call goes to the model. On: identical calls replay from the cache.")
    cfg = LLMConfig.from_env(provider=provider)
    with st.sidebar:
        st.caption(f"Model: {cfg.provider} / {cfg.model} (effort {cfg.effort}), tools over {args.tools.upper()}")
        st.caption(f"Caps: {Caps().max_questions} questions, {Caps().token_cap:,} tokens, "
                   f"{Caps().max_repair_rounds} repair rounds")

    html(ui.THEME_CSS)
    top = st.columns([1, 2.7], vertical_alignment="center")
    with top[0]:
        st.title("ClinForma")
    with top[1]:
        html(ui.TAGLINE)
    html(ui.hero_html(cfg.provider, cfg.model, cfg.effort, system, Caps(), args.tools, live=True))
    row = st.columns([2.3, 4.6, 1, 1], vertical_alignment="bottom")
    pick = row[0].selectbox("Example request", [s["label"] for s in SAMPLES])
    sample = next(s for s in SAMPLES if s["label"] == pick)
    request = row[1].text_area("Request", value=sample["request"], height=68)
    if row[2].button("Run", type="primary", disabled=_running(), width="stretch"):
        start_run(system, request, args.tools, reuse, cfg)
    if row[3].button("Stop", disabled=not _running(), width="stretch"):
        st.session_state["run"].cancel()
    st.session_state["system_idle"] = system
    run_panel()


def _running() -> bool:
    run = st.session_state.get("run")
    return bool(run and run.running)


def start_run(system: str, request: str, tools: str, reuse: bool, cfg: LLMConfig,
              run_index: int | None = None) -> None:
    idx = 0 if reuse else (run_index if run_index is not None else int(time.time()) % 1_000_000)
    run = LiveRun(system, request, llm_cfg=cfg, caps=Caps(), use_cache=True, tools_backend=tools, run_index=idx)
    st.session_state["run"] = run
    st.session_state["run_args"] = (system, request, tools, reuse, cfg, idx)
    st.session_state["t0"] = time.time()
    run.start()


@st.fragment(run_every=1.0)
def run_panel() -> None:
    run: LiveRun | None = st.session_state.get("run")
    if run is None:
        st.info("Pick or type a request and press Run.")
        show_live(None, [], st.session_state.get("system_idle", "adaptive"), None, 0.0, "the model")
        return
    if run.error:
        st.error(f"The run stopped: {run.error}")
        if st.button("Retry", type="primary"):
            system, request, tools, reuse, cfg, idx = st.session_state["run_args"]
            start_run(system, request, tools, reuse, cfg, run_index=idx)  # completed calls replay from the cache
            st.rerun()
        if run.error_detail:
            with st.expander("Details"):
                st.code(run.error_detail)
    events = list(run.events)
    state = run.snapshot()
    ended = [e for e in events if e.get("kind") == "run_end"]
    elapsed = (ended[-1].get("elapsed_s") or 0) if ended else time.time() - st.session_state.get("t0", time.time())
    cfg = st.session_state["run_args"][4]
    show_all(state, events, run.system, run=run, elapsed=elapsed, model=ui.model_label(cfg.provider, cfg.model))


# ---------------------------------------------------------------------------
# Replay
# ---------------------------------------------------------------------------

def replay_page(rep: Replay) -> None:
    st.set_page_config(page_title="ClinForma (replay)", layout="wide")
    html(ui.THEME_CSS)
    llm = rep.state.meta.get("llm", {})
    top = st.columns([1, 2.7], vertical_alignment="center")
    with top[0]:
        st.title("ClinForma")
    with top[1]:
        html(ui.TAGLINE)
    try:
        rec = datetime.fromisoformat(str(rep.recorded))
        when = f"{rec:%b} {rec.day}, {rec:%Y} at {rec:%H:%M}"
    except ValueError:
        when = str(rep.recorded)
    st.warning(f"**REPLAY.** A run recorded on {when}; nothing here is computed live. Playback stops at each "
               "question.", icon="⏯️")
    html(ui.hero_html(llm.get("provider", "?"), llm.get("model", "?"), llm.get("effort", "?"),
                      rep.state.system, Caps(), rep.state.meta.get("tools_backend", "mcp"), live=False))
    st.text_area("Request", value=rep.state.request, height=68, disabled=True)
    ss = st.session_state
    ss.setdefault("pos", 0)
    ss.setdefault("playing", False)
    c = st.columns([1, 1, 1, 1, 3])
    if c[0].button("▶ Play", type="primary", width="stretch"):
        ss["playing"] = True
    if c[1].button("⏸ Pause", width="stretch"):
        ss["playing"] = False
    if c[2].button("Step", width="stretch"):
        ss["pos"] = _next_stop(rep, ss["pos"])
    if c[3].button("Show all", width="stretch"):
        ss["pos"], ss["playing"] = len(rep.events), False
    ss["speed"] = c[4].select_slider("Speed", options=[1, 2, 4, 8], value=ss.get("speed", 1),
                                     format_func=lambda x: f"{x}x")
    replay_panel(rep)


STOPS = {"node", "question", "answer", "audit", "config", "run_end"}


def _next_stop(rep: Replay, pos: int) -> int:
    for i in range(pos, len(rep.events)):
        if rep.events[i].get("kind") in STOPS:
            return i + 1
    return len(rep.events)


@st.fragment(run_every=0.7)
def replay_panel(rep: Replay) -> None:
    ss = st.session_state
    if ss.get("playing") and ss["pos"] < len(rep.events):
        new = min(len(rep.events), ss["pos"] + ss.get("speed", 1))
        ask = next((i for i in range(ss["pos"], new) if rep.events[i].get("kind") == "question"), None)
        if ask is not None:  # wait at the question, as the live run did
            new, ss["playing"] = ask + 1, False
        ss["pos"] = new
    elif ss["pos"] >= len(rep.events):
        ss["playing"] = False
    pos = ss["pos"]
    st.progress(pos / max(1, len(rep.events)), text=f"replay: event {pos} of {len(rep.events)}")
    shown = rep.events[:pos]
    elapsed = max(0.0, ((shown[-1].get("elapsed_s") or 0) if shown else 0.0) - ui.answer_wait(shown))  # agent time
    llm = rep.state.meta.get("llm", {})
    waiting = None
    if shown and shown[-1].get("kind") == "question":
        n = sum(e.get("kind") == "answer" for e in shown)
        answer_at = next((i for i in range(pos, len(rep.events)) if rep.events[i].get("kind") == "answer"), pos - 1)
        if n < len(rep.state.questions):
            q = rep.state.questions[n]
            waiting = (q.draft, shown[-1].get("asked_by") or q.asked_by, n + 1, answer_at)
    show_all(rep.state, shown, rep.state.system, reveal=state_at(rep, pos), elapsed=elapsed,
             model=ui.model_label(llm.get("provider", ""), llm.get("model", "")), replay_question=waiting, replay=True)


def main() -> None:
    args = parse_args()
    if args.replay:
        replay_page(load_replay(args.replay if Path(args.replay).is_absolute() else ROOT / args.replay))
    else:
        st.set_page_config(page_title="ClinForma", layout="wide", initial_sidebar_state="collapsed")
        live_page(args)


main()
