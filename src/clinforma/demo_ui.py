"""The look and the live view of the demo (``demo/app.py``).

While the model thinks, the demo shows the team at work: a map of the agents that lights up the one working
now, a feed of what each agent just did, and a card that says what this step is for. The panels of the run
(questions with a patient timeline, the spec, the config, the audit, the result) are drawn here too.

Every function returns an HTML string and imports no Streamlit, so it is testable; the app renders the strings
with ``st.markdown(..., unsafe_allow_html=True)``. HTML is built without newlines or indentation, because
Markdown would read an indented line as code. The look is a clinical
chart: white paper, navy ink, chart-grid panels, Atkinson Hyperlegible (Howie, Dec 7: less "AI" look).
"""

from __future__ import annotations

import html
import os
import re
from datetime import datetime

SPECIALISTS = ("cardiology", "critical_care", "lab", "nephrology", "pharmacy")
SYSTEM_COLOR = {"single": "#257DE0", "fixed": "#F47230", "adaptive": "#00B894"}
SYSTEM_RGB = {"single": "37,125,224", "fixed": "244,114,48", "adaptive": "0,184,148"}
SYSTEM_NAME = {"single": "Single agent", "fixed": "Fixed workflow", "adaptive": "Adaptive graph"}
ROLE_COLOR = {"triage": "#52606D", "specialist": "#0E7C86", "planner": "#2C5282", "implementer": "#334E68",
              "auditor": "#9B2C2C", "you": "#B86E00", "system": "#9FB3C8", "agent": "#0B69A3"}
PROVIDER_NOTE = {"gemini": "Vertex AI", "claude_code": "Claude CLI", "fake": "offline test model"}
STOP_TEXT = {"audit_pass": "every test patient passes", "repair_cap": "stopped at the repair cap",
             "no_audit": "no audit was possible", "budget": "stopped at the token cap", "error": "a model error",
             "spend_cap": "stopped at the spend cap", "crash": "the run crashed"}
SCHEMA_TEXT = {"TriageOut": "read the request and chose the specialists",
               "ProposalOutStep": "is working on its fields", "ProposalOut": "proposed its fields and questions",
               "ResolveOutStep": "is looking up codes", "ResolveOut": "turned your answer into codes",
               "ImplementerOut": "wrote the ACES config", "AuditorOut": "wrote test patients from the spec",
               "AuditReviewOut": "reviewed the failing patients", "ReviewOut": "reviewed the config",
               "SingleOut": "worked on the task"}
PHASES = {
    "idle": ("Ready", "Press Run to start."),
    "triage": ("Reading the request", "Triage lists the open decisions and calls only the specialists they need."),
    "proposals": ("Specialists draft the spec",
                  "Each proposes the fields it owns and the questions only a clinician can answer."),
    "questions": ("Your turn", "The example patient's label depends on your answer."),
    "resolve": ("Codes for your answer", "The specialist looks up the exact codes; code checks each one."),
    "build": ("Building the config", "The implementer writes the ACES config and runs it on the demo data."),
    "test": ("Testing", "The auditor's patients, written without seeing the config, run through it."),
    "repair": ("Repairing", "Each failure goes back to its owner; then every test patient runs again."),
    "done": ("Done", "Every field of the spec shows who decided it."),
    "single": ("One agent does every step", "It drafts, asks, builds and checks on its own."),
}


def demo_provider() -> str:
    """The demo's model provider: ``CLINFORMA_DEMO_PROVIDER``, else Gemini (Google Cloud, not the Claude
    subscription; Howie, Dec 7)."""
    return os.environ.get("CLINFORMA_DEMO_PROVIDER", "gemini")


def esc(x) -> str:
    return html.escape("" if x is None else str(x), quote=True)


def pretty(name: str) -> str:
    """'critical_care' -> 'Critical care'; 'specialist:lab' -> 'Lab'."""
    n = str(name or "").split(":", 1)[-1].replace("_", " ").strip()
    return n[:1].upper() + n[1:]


def model_label(provider: str, model: str) -> str:
    """'claude-sonnet-5-5' -> 'Claude Sonnet 5.5'; 'gemini-3.8-flash' -> 'Gemini 3.8 Flash'."""
    m = re.fullmatch(r"claude-([a-z]+)-(\d+)-(\d+)", model or "")
    if m:
        return f"Claude {m.group(1).title()} {m.group(2)}.{m.group(3)}"
    m = re.fullmatch(r"gemini-([\d.]+)-([a-z-]+)", model or "")
    if m:
        return f"Gemini {m.group(1)} {m.group(2).replace('-', ' ').title()}"
    return model or provider


def clock(seconds: float | None) -> str:
    s = max(0, int(seconds or 0))
    return f"{s // 60}:{s % 60:02d}"


def ktok(tokens: int | float | None) -> str:
    t = float(tokens or 0)
    if not t:
        return "0"
    return f"{t / 1000:.1f}k" if t < 100_000 else f"{t / 1000:.0f}k"


# ---------------------------------------------------------------------------
# Theme
# ---------------------------------------------------------------------------

THEME_CSS = """<style>
@import url('https://fonts.googleapis.com/css2?family=Atkinson+Hyperlegible+Next:wght@400;500;600;700;800&display=swap');
@import url('https://fonts.googleapis.com/css2?family=Atkinson+Hyperlegible+Mono:wght@400;500;600&display=swap');
@import url('https://fonts.googleapis.com/css2?family=Atkinson+Hyperlegible:wght@400;700&display=swap');
:root{--cf-paper:#FFFFFF;--cf-panel:#F6F8FA;--cf-line:#D3DCE5;--cf-line2:#E5EBF0;
--cf-ink:#102A43;--cf-text:#334E68;--cf-muted:#627D98;--cf-signal:#0B69A3;--cf-signal-tint:#EAF4FB;
--cf-amber:#B86E00;--cf-amber-tint:#FFF5E3;--cf-ok:#2F7D4F;--cf-ok-tint:#EAF5EE;--cf-bad:#B42318;
--cf-sans:'Atkinson Hyperlegible Next','Atkinson Hyperlegible',system-ui,-apple-system,'Segoe UI',sans-serif;
--cf-mono:'Atkinson Hyperlegible Mono',ui-monospace,'SF Mono',Menlo,monospace;}
.stApp,[data-testid="stAppViewContainer"]{background:var(--cf-paper);}
.stApp{font-family:var(--cf-sans);}
.stApp p,.stApp li,.stApp label,.stApp button,.stApp input,.stApp textarea,.stApp td,.stApp th{font-family:var(--cf-sans)!important;}
.stApp p,.stApp li{color:var(--cf-text);}
[data-testid="stHeader"]{background:transparent;}
[data-testid="stToolbar"],[data-testid="stDecoration"],[data-testid="stAppDeployButton"],.stDeployButton,#MainMenu,footer{display:none!important;}
.block-container{max-width:1380px;padding-top:1.6rem;padding-bottom:5rem;}
[data-stale="true"],.stale-element{opacity:1!important;filter:none!important;transition:none!important;}
.stApp h1{font-family:var(--cf-sans)!important;font-weight:800!important;font-size:42px!important;letter-spacing:-.6px;color:var(--cf-ink)!important;padding:0!important;line-height:1.1!important;}
.stApp h3{font-family:var(--cf-sans)!important;font-weight:700!important;font-size:25px!important;color:var(--cf-ink)!important;border-top:1px solid var(--cf-line);padding-top:20px!important;margin-top:20px!important;letter-spacing:-.2px;}
[data-testid="stSidebar"]{background:var(--cf-panel);border-right:1px solid var(--cf-line);}
[data-testid="stSidebar"] h3{border:none;padding-top:0!important;margin-top:0!important;font-size:20px!important;}
.stTextArea textarea{font-size:18px!important;line-height:1.45!important;background:#fff!important;border-radius:6px!important;color:var(--cf-ink)!important;}
[data-baseweb="select"]>div{border-radius:6px!important;background:#fff!important;}
.stButton button,[data-testid^="stBaseButton"]{border-radius:6px!important;font-weight:700!important;min-height:44px;box-shadow:none!important;}
.stButton button[kind="primary"],[data-testid="stBaseButton-primary"]{background:var(--cf-signal)!important;border:1px solid var(--cf-signal)!important;color:#fff!important;}
.stButton button[kind="primary"]:hover,[data-testid="stBaseButton-primary"]:hover{background:#08537F!important;border-color:#08537F!important;}
.stButton button[kind="primary"] p,[data-testid="stBaseButton-primary"] p{color:#fff!important;}
.stButton button[kind="secondary"],[data-testid="stBaseButton-secondary"]{background:#fff!important;border:1px solid var(--cf-line)!important;color:var(--cf-ink)!important;}
.stButton button:focus-visible{outline:3px solid rgba(11,105,163,.35)!important;outline-offset:2px;}
[data-testid="stExpander"] details{border-radius:6px!important;border:1px solid var(--cf-line)!important;background:#fff!important;}
[data-testid="stExpander"] summary p{font-weight:700;color:var(--cf-ink);font-size:16px;}
[data-testid="stAlert"]{border-radius:6px!important;}
[data-testid="stCode"] pre,.stCode pre{border-radius:6px!important;border:1px solid var(--cf-line)!important;background:var(--cf-panel)!important;font-size:14px!important;}
[data-testid="stCode"] code,.stCode code{font-family:var(--cf-mono)!important;}
@keyframes cf-spin{to{transform:rotate(360deg);}}
@media (prefers-reduced-motion:reduce){.cf-node.active .t:before{animation:none!important;}}
.cf-hero-wrap{margin:4px 0 12px;}
.cf-hero{display:flex;border:1px solid var(--cf-line);border-radius:6px;background:var(--cf-panel);}
.cf-hero>div{flex:0 1 auto;padding:6px 18px 7px;border-left:1px solid var(--cf-line);min-width:0;}
.cf-hero>div:last-child{flex:1 1 auto;}
.cf-hero>div:first-child{border-left:none;}
.cf-hero span{display:block;font-size:12.5px;color:var(--cf-muted);line-height:1.3;}
.cf-hero b{display:block;font-size:15.5px;font-weight:700;color:var(--cf-ink);white-space:nowrap;line-height:1.35;overflow:hidden;text-overflow:ellipsis;}
.cf-hero b small{font-weight:400;color:var(--cf-text);font-size:13.5px;}
.cf-tagline{font-size:19px;color:var(--cf-text);margin:0;line-height:1.4;}
.cf-brand{display:flex;align-items:center;flex-wrap:wrap;gap:8px 14px;margin:6px 0 16px;}
.cf-mark{width:46px;height:46px;flex:0 0 46px;display:block;}
.cf-wordmark{font-family:var(--cf-sans);font-weight:600;font-size:42px;line-height:1;letter-spacing:-.028em;color:var(--cf-ink);}
.cf-brand-rule{width:1px;height:32px;background:var(--cf-line);margin:0 4px;}
.cf-brand .cf-tagline{font-size:18px;}
.cf-key{font-family:var(--cf-mono);font-size:13.5px;background:#EDF2F7;border-radius:3px;padding:1px 7px;color:var(--cf-ink);white-space:nowrap;}
.cf-stats{display:grid;grid-template-columns:repeat(5,1fr);margin:4px 0 10px;border:1px solid var(--cf-line);border-radius:6px;background:#fff;}
.cf-stat{display:flex;flex-direction:column-reverse;justify-content:flex-end;padding:6px 16px 7px;border-left:1px solid var(--cf-line2);min-width:0;}
.cf-stat:first-child{border-left:none;}
.cf-stat b{font-weight:700;font-size:26px;color:var(--cf-ink);line-height:1.15;font-variant-numeric:tabular-nums;}
.cf-stat span{font-size:13px;color:var(--cf-muted);}
.cf-map{position:relative;display:grid;grid-template-columns:1fr 18px 1.7fr 18px 1fr 18px 1.12fr 18px 1fr 18px .85fr;align-items:start;border:1px solid var(--cf-line);border-radius:6px;padding:12px 16px 14px;background-color:#fff;}
.cf-stage{display:flex;flex-direction:column;gap:6px;min-width:0;}
.cf-stage-label{font-size:13.5px;font-weight:700;color:var(--cf-ink);white-space:nowrap;}
.cf-stage-label em{font-style:normal;color:var(--cf-muted);margin-right:6px;}
.cf-link{height:2px;background:var(--cf-line);margin-top:40px;}
.cf-link.done,.cf-link.on{background:var(--cf-signal);}
.cf-node{position:relative;border:1px solid var(--cf-line);border-radius:4px;padding:7px 10px 8px;background:#fff;min-width:0;}
.cf-node .t{font-weight:700;font-size:14.5px;color:var(--cf-ink);display:flex;align-items:center;gap:7px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.cf-node .t:before{content:"";flex:none;box-sizing:border-box;width:12px;height:12px;border-radius:50%;border:1.5px solid #9FB3C8;}
.cf-node .s{font-size:12.5px;color:var(--cf-muted);margin-top:2px;line-height:1.3;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;}
.cf-node .m{font-size:12px;color:var(--cf-muted);margin-top:3px;font-variant-numeric:tabular-nums;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.cf-node.idle .t{color:var(--cf-muted);}
.cf-node.active{border-color:var(--cf-signal);box-shadow:inset 3px 0 0 var(--cf-signal);background:var(--cf-signal-tint);}
.cf-node.active .t:before{border:2px solid rgba(11,105,163,.22);border-top-color:var(--cf-signal);animation:cf-spin .9s linear infinite;}
.cf-node.turn{border-color:var(--cf-amber);box-shadow:inset 3px 0 0 var(--cf-amber);background:var(--cf-amber-tint);}
.cf-node.turn .t:before{border:none;border-radius:2px;background:var(--cf-amber);}
.cf-node.done .t:before{content:"\\2713";border:none;width:14px;height:14px;border-radius:3px;background:var(--cf-ok);color:#fff;font-size:10px;font-weight:800;display:inline-flex;align-items:center;justify-content:center;}
.cf-node.skipped{border-style:dashed;background:transparent;}
.cf-node.skipped .t{color:#9FB3C8;text-decoration:line-through;}
.cf-node.skipped .t:before{border:none;border-radius:0;width:10px;height:2px;background:#BCCCDC;}
.cf-sp{display:grid;grid-template-columns:1fr 1fr;gap:5px;}
.cf-sp .cf-node{padding:5px 8px;}
.cf-sp .cf-node .t{font-size:13.5px;}
.cf-sp .cf-node .s,.cf-sp .cf-node .m{display:none;}
.cf-sp .cf-think{margin-top:1px;font-size:11.5px;}
.cf-sp>.cf-node:last-child{grid-column:1 / -1;}
.cf-think{margin-top:4px;font-size:12.5px;font-weight:700;color:var(--cf-signal);}
.cf-node.turn .cf-think{color:var(--cf-amber);}
.cf-loop{grid-column:7 / 10;margin-top:6px;text-align:center;font-size:13px;font-weight:700;color:var(--cf-bad);border:1px dashed rgba(180,35,24,.5);border-top:none;border-radius:0 0 6px 6px;padding:4px 8px 6px;background:#fff;}
.cf-row2{display:grid;grid-template-columns:1.7fr 1fr;gap:12px;margin-top:10px;}
.cf-feed{background:#fff;border:1px solid var(--cf-line);border-radius:6px;padding:10px 14px;min-height:200px;}
.cf-feed h4,.cf-explain h4{font-family:var(--cf-sans);font-size:15px;font-weight:700;color:var(--cf-muted);margin:0 0 6px;padding:0;}
.cf-item{display:grid;grid-template-columns:44px 116px minmax(0,1fr);gap:8px;align-items:baseline;padding:5px 4px;border-bottom:1px solid var(--cf-line2);font-size:14.5px;}
.cf-item:last-child{border-bottom:none;}
.cf-item.new{background:var(--cf-signal-tint);}
.cf-item .tm{font-variant-numeric:tabular-nums;color:var(--cf-muted);font-size:13.5px;}
.cf-item .who{font-weight:700;color:var(--cf-ink);display:flex;align-items:center;gap:7px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.cf-item .who i{width:9px;height:9px;border-radius:2px;flex:none;}
.cf-item .tx{color:var(--cf-text);line-height:1.4;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.cf-explain{background:#fff;border:1px solid var(--cf-line);border-left:3px solid var(--cf-signal);border-radius:6px;padding:10px 16px 12px;}
.cf-explain .h{font-size:21px;font-weight:700;color:var(--cf-ink);line-height:1.25;margin-bottom:6px;}
.cf-explain p{font-size:15.5px;line-height:1.55;margin:0;}
.cf-banner{display:flex;align-items:baseline;gap:12px;margin-top:12px;padding:11px 16px;border-radius:6px;font-size:17px;color:var(--cf-ink);border:1px solid var(--cf-line);}
.cf-banner.ok{background:var(--cf-ok-tint);border-left:4px solid var(--cf-ok);}
.cf-banner.warn{background:var(--cf-amber-tint);border-left:4px solid var(--cf-amber);}
.cf-banner b{font-weight:800;white-space:nowrap;}
.cf-card{background:#fff;border:1px solid var(--cf-line);border-radius:6px;padding:14px 18px;margin-bottom:14px;}
.cf-q.pending{border-color:var(--cf-amber);border-top:4px solid var(--cf-amber);}
.cf-qhead{display:flex;align-items:center;gap:10px;flex-wrap:wrap;font-size:14px;color:var(--cf-muted);}
.cf-qhead .n{font-weight:800;font-size:15px;color:var(--cf-ink);}
.cf-qhead .wait{font-weight:700;font-size:13px;color:#fff;background:var(--cf-amber);border-radius:3px;padding:2px 8px;}
.cf-qtext{font-size:22px;font-weight:700;line-height:1.3;color:var(--cf-ink);margin:8px 0;max-width:72ch;}
.cf-note{font-size:16px;color:var(--cf-text);margin-bottom:8px;max-width:95ch;line-height:1.5;}
.cf-note b{color:var(--cf-ink);}
.cf-tl{width:100%;height:auto;display:block;margin:6px 0 2px;border:1px solid var(--cf-line2);border-radius:4px;background-color:#fff;}
.cf-static{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-top:6px;}
.cf-opts{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:12px;}
.cf-opt{border:1px solid var(--cf-line);border-radius:6px;padding:10px 14px;background:#fff;margin-bottom:8px;}
.cf-opt .lab{font-size:14px;font-weight:700;color:var(--cf-muted);display:flex;gap:8px;align-items:center;}
.cf-opt .lab .yours{color:#fff;background:var(--cf-signal);border-radius:3px;padding:1px 7px;font-size:12.5px;}
.cf-opt .alt{font-size:16px;color:var(--cf-ink);margin:4px 0 8px;line-height:1.45;}
.cf-opt.chosen{border:2px solid var(--cf-signal);padding:9px 13px;}
.cf-opt.other{opacity:.6;}
.cf-pill{display:inline-flex;align-items:center;border-radius:3px;padding:1px 9px;font-size:14px;font-weight:700;}
.cf-pill.positive{background:var(--cf-bad);color:#fff;}
.cf-pill.negative{background:#E4EBF1;color:var(--cf-ink);}
.cf-pill.excluded{background:transparent;color:var(--cf-muted);border:1px dashed #9FB3C8;}
.cf-answer{margin-top:10px;font-size:16px;color:var(--cf-ink);}
.cf-grid2{display:grid;grid-template-columns:1fr 1fr;gap:14px;}
.cf-sub{font-size:14.5px;font-weight:700;color:var(--cf-ink);margin:4px 0 8px;}
.cf-spc{border:1px solid var(--cf-line);border-left:3px solid var(--c,#0E7C86);border-radius:4px;padding:10px 12px;background:#fff;margin-bottom:8px;}
.cf-spc.skip{border-left-color:#BCCCDC;border-style:dashed;border-left-style:solid;background:transparent;}
.cf-spc .t{font-weight:700;color:var(--cf-ink);font-size:16px;}
.cf-spc .s{font-size:15px;color:var(--cf-text);margin-top:3px;line-height:1.45;}
.cf-table{width:100%;border-collapse:collapse;background:#fff;border:1px solid var(--cf-line);font-size:15px;}
.cf-table th{text-align:left;font-size:14px;font-weight:700;color:var(--cf-text);background:var(--cf-panel);padding:8px 12px;border-bottom:1px solid var(--cf-line);}
.cf-table td{padding:8px 12px;border-bottom:1px solid var(--cf-line2);vertical-align:top;color:var(--cf-text);line-height:1.45;}
.cf-table tr:last-child td{border-bottom:none;}
.cf-who{display:inline-block;border-radius:3px;padding:1px 8px;font-size:13.5px;font-weight:700;color:var(--c,#627D98);background:color-mix(in srgb,var(--c,#627D98) 13%,#fff);white-space:nowrap;}
.cf-tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:8px;margin:6px 0 12px;}
.cf-tile{border:1px solid var(--cf-line);border-left:4px solid var(--c);border-radius:4px;padding:9px 12px;background:#fff;}
.cf-tile .h{display:flex;justify-content:space-between;align-items:center;font-weight:700;color:var(--cf-ink);}
.cf-tile .b{font-size:13.5px;font-weight:700;color:var(--c);}
.cf-tile .s{font-size:13.5px;color:var(--cf-text);margin-top:5px;line-height:1.4;}
.cf-kpis{display:grid;grid-template-columns:repeat(6,1fr);border:1px solid var(--cf-line);border-radius:6px;background:#fff;}
.cf-kpi{display:flex;flex-direction:column-reverse;justify-content:flex-end;padding:10px 18px 12px;border-left:1px solid var(--cf-line2);min-width:0;}
.cf-kpi:first-child{border-left:none;}
.cf-kpi b{font-weight:800;font-size:36px;line-height:1.1;color:var(--cf-ink);font-variant-numeric:tabular-nums;}
.cf-kpi span{font-size:13.5px;color:var(--cf-muted);}
.cf-cfg{display:flex;gap:12px;flex-wrap:wrap;align-items:center;margin-bottom:10px;font-size:15px;}
.cf-chip{display:inline-flex;align-items:center;gap:6px;padding:3px 9px;border-radius:3px;background:var(--cf-panel);border:1px solid var(--cf-line);font-size:14px;color:var(--cf-ink);}
.cf-chip small{color:var(--cf-text);font-size:13.5px;}
.cf-ok{color:var(--cf-ok);font-weight:700;}
.cf-bad{color:var(--cf-bad);font-weight:700;}
</style>"""


# ---------------------------------------------------------------------------
# Header and live numbers
# ---------------------------------------------------------------------------

def hero_html(provider: str, model: str, effort: str, system: str, caps, tools: str, live: bool = True) -> str:
    """The run's settings as a banner bar, the way an EHR shows a patient's header: a label over each value."""
    cells = [("System", esc(SYSTEM_NAME.get(system, system))),
             ("Model", f'{esc(model_label(provider, model))} <small>{esc(PROVIDER_NOTE.get(provider, provider))}, '
                       f'thinking {esc(effort)}</small>'),
             ("Tools", f"{esc(tools.upper())} server"),
             ("Limits", f"{caps.max_questions} questions, {caps.token_cap // 1000}k tokens, "
                        f"{caps.max_repair_rounds} repair rounds")]
    return ('<div class="cf-hero-wrap"><div class="cf-hero">'
            + "".join(f"<div><span>{k}</span><b>{v}</b></div>" for k, v in cells) + "</div></div>")


# The product mark, also the page icon: a patient timeline with the prediction time (the white dot) and the target
# window, whose end boundary (amber) decides the label, as the day-30 example patients show.
BRAND_MARK = ('<svg class="cf-mark" viewBox="0 0 48 48" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
              '<rect width="48" height="48" rx="11" fill="#102A43"/>'
              '<rect x="23" y="15" width="12" height="18" fill="#FFFFFF" fill-opacity=".16"/>'
              '<line x1="9" y1="24" x2="39" y2="24" stroke="#829AB1" stroke-width="2.4" stroke-linecap="round"/>'
              '<circle cx="14.5" cy="24" r="4.2" fill="#FFFFFF"/>'
              '<line x1="23" y1="15" x2="23" y2="33" stroke="#FFFFFF" stroke-width="2.2" stroke-linecap="round"/>'
              '<line x1="35" y1="12" x2="35" y2="36" stroke="#F5A524" stroke-width="3.2" stroke-linecap="round"/>'
              '</svg>')
TAGLINE = "Turns a clinician's request into a tested ACES task config."


def brand_html() -> str:
    """The page header on one line: the mark, the name and what the tool does."""
    return (f'<div class="cf-brand">{BRAND_MARK}<div class="cf-wordmark" role="heading" aria-level="1">ClinForma</div>'
            f'<span class="cf-brand-rule"></span><div class="cf-tagline">{esc(TAGLINE)}</div></div>')


def run_numbers(events: list[dict]) -> dict:
    calls = [e for e in events if e.get("kind") == "llm_call"]
    audits = [e for e in events if e.get("kind") == "audit"]
    return {"calls": len(calls), "tokens": sum((e.get("usage") or {}).get("tokens", 0) for e in calls),
            "asked": sum(e.get("kind") == "question" for e in events),
            "answered": sum(e.get("kind") == "answer" for e in events),
            "audit": (audits[-1].get("passed"), audits[-1].get("total")) if audits else None,
            "rounds": len(audits)}


def answer_wait(events: list[dict]) -> float:
    """Seconds the run spent waiting for the user's answers (each question until its answer)."""
    total, asked_at = 0.0, None
    for e in events:
        if e.get("kind") == "question":
            asked_at = float(e.get("elapsed_s") or 0)
        elif e.get("kind") == "answer" and asked_at is not None:
            total += max(0.0, float(e.get("elapsed_s") or 0) - asked_at)
            asked_at = None
    return total


def agent_clock(events: list[dict]) -> list[dict]:
    """Copies of the events on the agents' clock: elapsed_s without the time spent waiting for answers.

    A replay shows agent time, so its activity feed must use the same clock as its stats."""
    out, waited, asked_at = [], 0.0, None
    for e in events:
        t = float(e.get("elapsed_s") or 0)
        if e.get("kind") == "question":
            asked_at = t
        elif e.get("kind") == "answer" and asked_at is not None:
            waited += max(0.0, t - asked_at)
            asked_at = None
        out.append({**e, "elapsed_s": max(0.0, t - waited)})
    return out


def stats_html(events: list[dict], elapsed: float, max_questions: int, clock_label: str = "Elapsed") -> str:
    n = run_numbers(events)
    audit = f'{n["audit"][0]}/{n["audit"][1]}' if n["audit"] else "–"
    cells = [(clock(elapsed), clock_label), (str(n["calls"]), "Model calls"), (ktok(n["tokens"]), "Tokens"),
             (f'{n["answered"]}/{max_questions}', "Answered"),
             (audit, "Tests pass" if n["rounds"] <= 1 else f'Pass, round {n["rounds"]}')]
    return '<div class="cf-stats">' + "".join(f'<div class="cf-stat"><b>{esc(v)}</b><span>{esc(k)}</span></div>'
                                             for v, k in cells) + "</div>"


# ---------------------------------------------------------------------------
# The agent map
# ---------------------------------------------------------------------------

def node_of(role: str | None) -> str:
    r = str(role or "")
    if r.startswith("specialist:"):
        return "sp:" + r.split(":", 1)[1]
    return r if r in ("triage", "planner", "implementer", "auditor") else "agent"


def map_progress(events: list[dict], system: str, called: list[str] | None = None, pending: bool = False) -> dict:
    """Who works now and who is done, read from the trace events (a small state machine).

    The model calls of a step come one after another: the specialists that triage called, in its order, then
    the planner; the implementer, then the auditor. An agent's tool loop ends with a ``finish`` step."""
    order = [f"sp:{c}" for c in (called or [])] + ["planner"]
    cur = ("agent" if system == "single" else "triage") if events else None
    done: set[str] = set()
    used: dict[str, list[int]] = {}
    phase, repair, ended, stopped, question_open, audit = "triage", 0, False, None, False, None
    code_askers: list[str] = []  # who asked each code-set question: that specialist turns the answer into codes
    for e in events:
        k = e.get("kind")
        if k == "node":
            n = str(e.get("node") or "")
            if n == "triage":
                done.add("triage")
                phase, cur = "proposals", order[0]
            elif n == "proposals":
                done.update(a for a in order if a in used)
                phase, cur = "questions", "you"
            elif n == "questions":
                owner = next((f"sp:{a}" for a in code_askers if f"sp:{a}" in order), None)
                if system != "single" and code_askers:
                    phase, cur = "resolve", owner or (order[0] if len(order) > 1 else "planner")
                else:
                    phase, cur = "build", "implementer"
            elif n == "resolve":
                phase, cur = "build", "implementer"
            elif n == "implement+audit":
                phase = "test"
            elif n.startswith("repair"):
                phase = "repair"
                tail = n.split()[-1]
                repair = int(tail) if tail.isdigit() else repair + 1
        elif k == "llm_call":
            node = node_of(e.get("role"))
            if system == "single":
                node = "agent"
            u = used.setdefault(node, [0, 0])
            u[0] += 1
            u[1] += (e.get("usage") or {}).get("tokens", 0)
            cur = node
            if phase in ("questions", "build") and node.startswith("sp:"):
                phase = "resolve"
        elif k == "tool_step" and e.get("action") == "finish" and phase == "proposals":
            node = node_of(e.get("role"))
            if node in order:
                done.add(node)
                i = order.index(node)
                cur = order[i + 1] if i + 1 < len(order) else node
        elif k == "question":
            cur, question_open = "you", True
            if str(e.get("key") or "").startswith("codes."):
                code_askers.append(str(e.get("asked_by") or ""))
        elif k == "answer":
            question_open = False
            done.add("you")
        elif k == "config":
            done.add("implementer")
            cur = "auditor" if system != "single" else cur
        elif k == "audit":
            audit = (e.get("passed"), e.get("total"))
            done.add("auditor")
            passed = audit[0] is not None and audit[0] == audit[1]
            cur = "result" if passed else "auditor"
            phase = "test" if phase not in ("repair",) else phase
        elif k == "review":
            cur = "implementer"
        elif k == "run_end":
            ended, stopped, cur = True, e.get("stopped"), None
    if not ended and phase in ("questions",) and not (pending or question_open):
        cur = "you"
    return {"current": cur, "done": done, "used": used, "phase": "done" if ended else phase, "repair": repair,
            "ended": ended, "stopped": stopped, "turn": bool(pending or question_open), "audit": audit}


def _node(title: str, sub: str, status: str, rgb: str, meta: str = "", think: str = "") -> str:
    th = f'<div class="cf-think">{esc(think)}</div>' if think and status in ("active", "turn") else ""
    mt = f'<div class="m">{esc(meta)}</div>' if meta else ""
    return (f'<div class="cf-node {status}" style="--rgb:{rgb}"><div class="t">{esc(title)}</div>'
            f'<div class="s">{esc(sub)}</div>{mt}{th}</div>')


def _meta(used: dict, node: str) -> str:
    c = used.get(node)
    return f"{c[0]} call{'s' if c[0] != 1 else ''}, {ktok(c[1])} tokens" if c else ""


def agent_map_html(events: list[dict], system: str, state=None, pending: bool = False,
                   model: str = "the model") -> str:
    """The team as a map: one column per step, the working agent pulsing, done agents ticked."""
    rgb = SYSTEM_RGB.get(system, "0,184,148")
    tri = (getattr(state, "triage", None) or {}) if state is not None else {}
    called = list(tri.get("called") or [])
    if system == "fixed" and not called and any(e.get("kind") == "node" and e.get("node") == "triage" for e in events):
        called = list(SPECIALISTS)
    p = map_progress(events, system, called, pending)
    cur, done, used, ended = p["current"], p["done"], p["used"], p["ended"]
    thinking = "working"

    def status(node: str) -> str:
        if node == cur and not ended:
            return "turn" if node == "you" and p["turn"] else "active"
        if node in done or (node in used and node != cur) or (ended and node in used):
            return "done"
        return "idle"

    if system == "single":
        cols = [("You", [_node("You", "answers the agent's questions", status("you"), rgb, think="your turn")]),
                ("One agent", [_node("Single agent", "does every step",
                                     status("agent"), rgb, _meta(used, "agent"), thinking)]),
                ("Result", [_node("Result", STOP_TEXT.get(p["stopped"], "waiting") if ended else "waiting",
                                  "done" if ended else "idle", rgb)])]
        return _map_grid(cols, p, rgb, single=True)

    triage_known = "triage" in done
    sp_nodes = []
    for name in SPECIALISTS:
        node = f"sp:{name}"
        if triage_known and name not in called:
            sp_nodes.append(_node(pretty(name), "skipped", "skipped", rgb))
        else:
            sub = "called" if triage_known else ""
            sp_nodes.append(_node(pretty(name), sub, status(node), rgb, _meta(used, node), thinking))
    planner = _node("Planner", "", status("planner"), rgb, _meta(used, "planner"), thinking)
    asked, answered = (sum(e.get("kind") == k for e in events) for k in ("question", "answer"))
    you_sub = ("answer below" if p["turn"] else f"{answered} answered" if answered
               else "label decisions")
    n_cfg = sum(e.get("kind") == "config" for e in events)
    impl_sub = "writes the config"
    impl_meta = _meta(used, "implementer") + (f", {n_cfg} versions" if n_cfg > 1 else "")  # a repair shows here
    audit = p["audit"]
    aud_sub = (f"round {sum(e.get('kind') == 'audit' for e in events)}: {audit[0]}/{audit[1]} pass" if audit
               else "tests it blind")
    res_sub = STOP_TEXT.get(p["stopped"], str(p["stopped"])) if ended else "waiting"
    cols = [
        ("1 Read", [_node("Triage", "picks the specialists", status("triage"), rgb,
                            _meta(used, "triage"), thinking)]),
        ("2 Propose", [f'<div class="cf-sp">{"".join(sp_nodes)}{planner}</div>']),
        ("3 Ask you", [_node("You", you_sub, status("you"), "183,121,31", f"{asked} asked" if asked else "",
                           "your turn" if p["turn"] else "choosing a question")]),
        ("4 Build", [_node("Implementer", impl_sub, status("implementer"), rgb, impl_meta.strip(" ,"), thinking)]),
        ("5 Test", [_node("Auditor", aud_sub, status("auditor"), rgb, _meta(used, "auditor"), thinking)]),
        ("6 Result", [_node("Result", res_sub, "done" if ended else ("active" if cur == "result" else "idle"),
                              rgb)]),
    ]
    return _map_grid(cols, p, rgb)


STAGE_OF = {"triage": 0, "planner": 1, "you": 2, "implementer": 3, "auditor": 4, "result": 5, "agent": 1}


def _map_grid(cols: list[tuple[str, list[str]]], p: dict, rgb: str, single: bool = False) -> str:
    cur = p["current"]
    active = (len(cols) if p["ended"] else
              (STAGE_OF.get(cur, 1) if not str(cur).startswith("sp:") else 1) if cur is not None else 0)
    if single:
        active = len(cols) if p["ended"] else (0 if p["turn"] else 1)
    parts = []
    for i, (label, nodes) in enumerate(cols):
        if i:
            cls = "on" if i == active else ("done" if i < active else "")
            parts.append(f'<div class="cf-link {cls}" style="--rgb:{rgb}"></div>')
        num, _, name = label.partition(" ")
        head = f"<em>{esc(num)}</em>{esc(name)}" if num.isdigit() else esc(label)
        parts.append(f'<div class="cf-stage"><div class="cf-stage-label">{head}</div>{"".join(nodes)}</div>')
    loop = ""
    if not single and (p["repair"] or (p["audit"] and p["audit"][0] != p["audit"][1])):
        rounds = p["repair"]
        loop = (f'<div class="cf-loop">&#8634; Repair loop{f", round {rounds}" if rounds else ""}: failure review, '
                f'fix, every test patient runs again</div>')
    style = "" if not single else ' style="grid-template-columns:1fr 34px 1.4fr 34px 1fr"'
    return f'<div class="cf-map"{style}>{"".join(parts)}{loop}</div>'


# ---------------------------------------------------------------------------
# The activity feed and the step card
# ---------------------------------------------------------------------------

def _role_key(role: str | None) -> str:
    r = str(role or "")
    return "specialist" if r.startswith("specialist:") else (r if r in ROLE_COLOR else "agent")


def _schema_name(e: dict) -> str:
    s = e.get("schema")
    return s if isinstance(s, str) else (s or {}).get("title", "") if isinstance(s, dict) else ""


def _short(text, n: int) -> str:
    t = " ".join(str(text or "").split())
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


def feed_items(events: list[dict], limit: int = 6) -> list[tuple[float, str, str, str]]:
    """(elapsed seconds, colour key, who, what) for the latest events worth showing, newest first."""
    out = []
    for e in events:
        k, t = e.get("kind"), float(e.get("elapsed_s") or 0)
        if k == "llm_call":
            what = SCHEMA_TEXT.get(_schema_name(e), "replied")
            tok = (e.get("usage") or {}).get("tokens", 0)
            out.append((t, _role_key(e.get("role")), pretty(e.get("role")),
                        f"{what}, {ktok(tok)} tokens" + (", from the cache" if e.get("cached") else "")))
        elif k == "tool_step":
            act = e.get("action") or "step"
            verb = "finished" if act == "finish" else f"calls {act}"
            out.append((t, _role_key(e.get("role")), pretty(e.get("role")), f"{verb}: {_short(e.get('thought'), 150)}"))
        elif k == "node":
            out.append((t, "system", "Code", f"{pretty(e.get('node'))} done. {_short(e.get('summary'), 150)}"))
        elif k == "question":
            q = e.get("question")
            text = q.get("question") if isinstance(q, dict) else q
            who = pretty(e.get("asked_by")) if e.get("asked_by") else "The team"
            out.append((t, "you", "Question", f"{who} asks you: {_short(text, 140)}"))
        elif k == "answer":
            out.append((t, "you", "You", _short(e.get("answer"), 160)))
        elif k == "config":
            d = e.get("demo") or {}
            res = (f"runs on the demo data: {d.get('rows')} samples, {d.get('positive')} positive" if d.get("ok")
                   else f"ACES error: {_short(d.get('error'), 110)}")
            out.append((t, "implementer", pretty(e.get("by") or "implementer"), f"config version {e.get('version')} {res}"))
        elif k == "audit":
            out.append((t, "auditor", "Audit", f"round {e.get('round')}: {e.get('passed')}/{e.get('total')} test "
                                                f"patients get the expected rows"))
        elif k == "review":
            cats = [str(v.get("category", "")).replace("_", " ") for v in e.get("verdicts") or []]
            txt = (f"{len(e.get('issues') or [])} issue(s) in the specialists' review" if e.get("issues") is not None
                   else "failure review: " + (", ".join(f"{cats.count(c)} {c}" for c in dict.fromkeys(cats))
                                              or "nothing to route"))
            out.append((t, "auditor", "Review", txt))
        elif k == "run_end":
            out.append((t, "system", "Run", "finished: " + STOP_TEXT.get(e.get("stopped"), str(e.get("stopped")))))
    return list(reversed(out))[:limit]


def feed_html(events: list[dict], limit: int = 6) -> str:
    items = feed_items(events, limit)
    rows = []
    for i, (t, key, who, what) in enumerate(items):
        rows.append(f'<div class="cf-item{" new" if i == 0 else ""}"><span class="tm">{clock(t)}</span>'
                    f'<span class="who"><i style="background:{ROLE_COLOR.get(key, "#9FB3C8")}"></i>{esc(who)}</span>'
                    f'<span class="tx">{esc(what)}</span></div>')
    body = "".join(rows) or '<div class="cf-item"><span class="tm">0:00</span><span class="who">Run</span>' \
                            '<span class="tx">Nothing yet: press Run.</span></div>'
    return f'<div class="cf-feed"><h4>Activity</h4>{body}</div>'


def explain_html(phase: str, system: str) -> str:
    key = "single" if system == "single" and phase not in ("idle", "done", "questions") else phase
    title, text = PHASES.get(key, PHASES["idle"])
    return f'<div class="cf-explain"><h4>Now</h4><div class="h">{esc(title)}</div><p>{esc(text)}</p></div>'


def done_banner_html(state, events: list[dict], cohort: dict | None, seconds: float, agent_only: bool = False) -> str:
    """The finished run in one line. ``agent_only`` (a replay): the time is agent time, without the wait for
    the answers."""
    rounds = len(state.audit_reports) if state is not None else 0
    rep = state.audit_reports[-1] if rounds else None
    ok = state is not None and state.stopped == "audit_pass"
    audit = (f"all {rep.n_patients} test patients pass" + (" in round 1" if rounds == 1 else f" after {rounds - 1} "
             f"repair round{'s' if rounds > 2 else ''}") if ok and rep is not None
             else f"{rep.n_passed}/{rep.n_patients} test patients pass after {rounds - 1} repair rounds" if rep
             else STOP_TEXT.get(getattr(state, "stopped", None), "finished"))
    wait = answer_wait(events)
    split = f" Agent time {clock(max(0.0, seconds - wait))}." if wait >= 1 and not agent_only else ""
    coh = f" {cohort['samples']:,} samples, {cohort['positive']:,} positive." if cohort else ""
    text = f"{audit[:1].upper()}{audit[1:]}.{split}{coh}"
    took = (f"Done in {clock(max(0.0, seconds - wait))} of agent time." if agent_only
            else f"Done in {clock(seconds)}.")
    return (f'<div class="cf-banner {"ok" if ok else "warn"}"><b>{took}</b>'
            f'<span>{esc(text)}</span></div>')


# ---------------------------------------------------------------------------
# Questions: the patient on a timeline, the two options
# ---------------------------------------------------------------------------

def _dt(s: str) -> datetime | None:
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(s), fmt)
        except ValueError:
            continue
    return None


def short_code(code: str, value=None) -> str:
    """A MEDS code in a few words: 'HOSPITAL_ADMISSION//EW EMER.//ER' -> 'Admission'."""
    c = str(code or "")
    parts = [p for p in c.split("//") if p]
    head = parts[0].upper() if parts else ""
    if head == "MEDS_BIRTH":
        out = "Birth"
    elif head == "MEDS_DEATH":
        out = "Death"
    elif head == "GENDER":
        out = {"F": "Female", "M": "Male"}.get(parts[-1].upper(), f"Gender {parts[-1]}") if len(parts) > 1 else "Gender"
    elif head == "HOSPITAL_ADMISSION":
        out = "Admission"
    elif head == "HOSPITAL_DISCHARGE":
        out = "Discharge" + (f" ({parts[1].title()})" if len(parts) > 1 else "")
    elif head in ("ICU_ADMISSION", "ICU_DISCHARGE"):
        out = "ICU in" if head == "ICU_ADMISSION" else "ICU out"
    elif head == "DIAGNOSIS" and len(parts) >= 4:
        dx = parts[3]
        dx = dx[:3] + "." + dx[3:] if len(dx) > 3 and parts[2] in ("9", "10") else dx
        out = f"Dx {dx} (ICD-{parts[2]})"
    elif head == "PROCEDURE" and len(parts) >= 4:
        out = f"Proc {parts[3]}"
    elif head == "LAB" and len(parts) > 1:
        out = "Lab " + parts[1]
    elif head == "TRANSFER_TO" and len(parts) > 1:
        out = f"Transfer ({parts[1].title()})"
    else:
        out = " ".join(parts[:2]) if parts else c
    if value is not None:
        try:
            out += f" = {float(value):g}"
        except (TypeError, ValueError):
            pass
    return out


def _kind_color(codes: list[str]) -> str:
    up = " ".join(codes).upper()
    for key, col in (("MEDS_DEATH", "#102A43"), ("HOSPITAL_ADMISSION", "#0B69A3"), ("ICU_ADMISSION", "#0B69A3"),
                     ("HOSPITAL_DISCHARGE", "#627D98"), ("DIAGNOSIS", "#0E7C86"), ("MEDS_BIRTH", "#9FB3C8")):
        if key in up:
            return col
    return "#9FB3C8"


def gap_text(minutes: int) -> str:
    d, rem = divmod(int(minutes), 1440)
    if d >= 365:  # birth to the first stay: years are enough
        return f"+{round(d / 365.25)} y"
    h, m = divmod(rem, 60)
    parts = [f"{d} d" if d else "", f"{h} h" if h else "", f"{m} min" if m else ""]
    return "+" + " ".join(p for p in parts if p) if minutes > 0 else "same time"


TL_FONT = "Atkinson Hyperlegible Next,Atkinson Hyperlegible,system-ui,sans-serif"


def timeline_svg(events) -> str:
    """The patient's events on one axis: one marker per timestamp, the exact gap between markers on the axis
    (an exact number of days in the accent colour: the boundary cases), static codes as chips below."""
    timed, static = {}, []
    for ev in events or []:
        get = ev.get if isinstance(ev, dict) else (lambda k, _e=ev: getattr(_e, k, None))
        t, code, value = get("time"), get("code"), get("value")
        dt = _dt(t) if t else None
        if dt is None:
            static.append(short_code(code, value))
        else:
            timed.setdefault(dt, []).append((code, value))
    groups = sorted(timed.items())
    n = len(groups)
    if not n:
        return '<div class="cf-static">' + "".join(f'<span class="cf-key">{esc(s)}</span>' for s in static) + "</div>"
    W, L, R, Y = 1000, 80, 80, 58
    xs = [W / 2] if n == 1 else [L + i * (W - L - R) / (n - 1) for i in range(n)]
    step = (W - L - R) / max(1, n - 1)
    max_chars = max(12, int((step if n > 1 else 400) / 7.6))
    lines_per = 3
    H = Y + 22 + 18 * lines_per + 4
    svg = [f'<svg class="cf-tl" viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" role="img">',
           f'<line x1="{xs[0] - 40 if n > 1 else L}" y1="{Y}" x2="{xs[-1] + 40 if n > 1 else W - R}" y2="{Y}" '
           f'stroke="#9FB3C8" stroke-width="2"/>']
    for i in range(n - 1):
        mins = int((groups[i + 1][0] - groups[i][0]).total_seconds() // 60)
        exact = 0 < mins < 365 * 1440 and mins % 1440 == 0
        mid, label = (xs[i] + xs[i + 1]) / 2, gap_text(mins)
        w = 11 + 7.4 * len(label)
        fill, color = ("#B86E00", "#fff") if exact else ("#fff", "#334E68")
        svg.append(f'<rect x="{mid - w / 2:.1f}" y="{Y - 13}" width="{w:.1f}" height="26" rx="4" fill="{fill}" '
                   f'stroke="{"#B86E00" if exact else "#BCCCDC"}" stroke-width="1.2"/>')
        svg.append(f'<text x="{mid:.1f}" y="{Y + 5}" text-anchor="middle" font-size="13.5" font-weight="600" '
                   f'fill="{color}" font-family="{TL_FONT}">{esc(label)}</text>')
    for x, (dt, items) in zip(xs, groups):
        col = _kind_color([c for c, _ in items])
        svg.append(f'<circle cx="{x:.1f}" cy="{Y}" r="9" fill="{col}" stroke="#fff" stroke-width="3"/>')
        svg.append(f'<text x="{x:.1f}" y="{Y - 36}" text-anchor="middle" font-size="13" fill="#627D98" '
                   f'font-family="{TL_FONT}">{esc(f"{dt:%b} {dt.day}, {dt.year}")}</text>')
        svg.append(f'<text x="{x:.1f}" y="{Y - 19}" text-anchor="middle" font-size="13" font-weight="600" '
                   f'fill="#102A43" font-family="{TL_FONT}">{dt:%H:%M}</text>')
        labels = [_short(short_code(c, v), max_chars) for c, v in items]
        if len(labels) > lines_per:
            labels = labels[: lines_per - 1] + [f"+{len(labels) - lines_per + 1} more"]
        for j, lab in enumerate(labels):
            svg.append(f'<text x="{x:.1f}" y="{Y + 32 + 18 * j}" text-anchor="middle" font-size="14" '
                       f'fill="#334E68" font-family="{TL_FONT}">{esc(lab)}</text>')
    svg.append("</svg>")
    chips = ("".join(f'<span class="cf-key">{esc(s)}</span>' for s in static))
    return "".join(svg) + (f'<div class="cf-static"><span class="cf-sub" style="margin:0">Static</span>{chips}</div>'
                           if static else "")


def pill(outcome: str) -> str:
    o = str(outcome or "")
    return f'<span class="cf-pill {esc(o)}">{esc(o)}</span>'


def question_html(draft, asked_by: str, number: int, answer: str | None = None, pending: bool = False) -> str:
    """A question card: who asks and why, the example patient on a timeline, and (once answered) the options
    with the chosen one marked. A pending card leaves the options to the app, which puts a button under each."""
    head = (f'<div class="cf-qhead"><span class="n">Question {number}</span>'
            f'{"<span class=wait>Waiting for your answer</span>" if pending else ""}'
            f'<span class="cf-key">{esc(draft.key)}</span><span>asked by {esc(pretty(asked_by))}</span></div>')
    body = (f'<div class="cf-qtext">{esc(draft.question)}</div>'
            f'<div class="cf-note"><b>Example patient.</b> {esc(draft.patient.note)}</div>'
            f'{timeline_svg(draft.patient.events)}')
    opts = ""
    if answer is not None:
        cards = []
        for i, (alt, out) in enumerate(zip(draft.alternatives, draft.outcomes)):
            cls = "chosen" if answer == alt else ("other" if answer in draft.alternatives else "")
            cards.append(option_html(i, alt, out, cls))
        opts = f'<div class="cf-opts">{"".join(cards)}</div>'
        if answer and answer not in draft.alternatives:
            opts += f'<div class="cf-answer"><b>Answer:</b> {esc(answer)}</div>'
    return f'<div class="cf-card cf-q{" pending" if pending else ""}">{head}{body}{opts}</div>'


def option_html(i: int, alternative: str, outcome: str, cls: str = "") -> str:
    mark = '<span class="yours">Your answer</span>' if cls == "chosen" else ""
    return (f'<div class="cf-opt {cls}"><div class="lab">Option {i + 1}{mark}</div><div class="alt">'
            f'{esc(alternative)}</div>This patient is {pill(outcome)}</div>')


# ---------------------------------------------------------------------------
# Triage, spec, config, audit, result
# ---------------------------------------------------------------------------

def triage_html(called: list[dict], skipped: list[dict], open_keys: list[str]) -> str:
    left = "".join(f'<div class="cf-spc"><div class="t">{esc(pretty(r["specialist"]))}</div>'
                   f'<div class="s">{esc(r["reason"])}</div></div>' for r in called) or \
        '<div class="cf-spc"><div class="s">(none)</div></div>'
    right = "".join(f'<div class="cf-spc skip"><div class="t">{esc(pretty(r["specialist"]))}</div>'
                    f'<div class="s">{esc(r["reason"])}</div></div>' for r in skipped) or \
        '<div class="cf-spc skip"><div class="s">The fixed workflow calls every specialist.</div></div>'
    keys = " ".join(f'<span class="cf-key">{esc(k)}</span>' for k in open_keys) or "none"
    return (f'<div class="cf-note" style="margin-bottom:12px"><b>Open decisions after reading the request:</b> {keys}</div>'
            f'<div class="cf-grid2"><div><div class="cf-sub">Specialists called</div>{left}</div>'
            f'<div><div class="cf-sub">Specialists skipped</div>{right}</div></div>')


def _who_color(who: str) -> str:
    w = str(who or "").lower()
    if w in ("user", "you"):
        return ROLE_COLOR["you"]
    if w.startswith("specialist") or w in SPECIALISTS:
        return ROLE_COLOR["specialist"]
    return {"planner": ROLE_COLOR["planner"], "triage": ROLE_COLOR["triage"], "auditor": ROLE_COLOR["auditor"],
            "implementer": ROLE_COLOR["implementer"]}.get(w, "#829AB1")


def spec_html(rows: list[dict]) -> str:
    body = []
    for r in rows:
        who = r.get("decided by") or r.get("owner") or ""
        label = "You" if str(who).lower() == "user" else pretty(who)
        body.append(f'<tr><td><span class="cf-key">{esc(r["key"])}</span></td><td>{esc(r["value"])}</td>'
                    f'<td><span class="cf-who" style="--c:{_who_color(who)}">{esc(label or "–")}</span></td>'
                    f'<td>{esc(r.get("status"))}</td></tr>')
    return ('<table class="cf-table"><thead><tr><th style="width:24%">Decision point</th><th>Value</th>'
            '<th style="width:12%">Decided by</th><th style="width:10%">Status</th></tr></thead><tbody>'
            + "".join(body) + "</tbody></table>")


def config_html(version, by: str, reason: str, demo: dict, n_versions: int) -> str:
    res = (f'<span class="cf-ok">&#10003; runs on the demo data: {demo.get("rows")} samples, '
           f'{demo.get("positive")} positive</span>' if demo.get("ok")
           else f'<span class="cf-bad">ACES error: {esc(_short(demo.get("error"), 160))}</span>')
    return (f'<div class="cf-cfg"><span class="cf-chip">Version {esc(version)}, by {esc(pretty(by))}</span>{res}'
            f'<span class="cf-chip"><small>{esc(_short(reason, 90))}; {n_versions} version'
            f'{"s" if n_versions != 1 else ""} so far</small></span></div>')


def rows_text(rows) -> str:
    return "; ".join(f"{t} {'positive' if lab else 'negative'}" for t, lab in rows or []) or "excluded"


def audit_tiles_html(report) -> str:
    tiles = []
    for r in report.results:
        col = "#2F7D4F" if r.passed else "#B42318"
        probes = " ".join(f'<span class="cf-key">{esc(p)}</span>' for p in r.probes[:2])
        detail = ("" if r.passed else
                  f'<div class="s"><b>expected</b> {esc(rows_text(r.expected))}<br><b>produced</b> '
                  f'{esc(rows_text(r.actual))}</div>')
        tiles.append(f'<div class="cf-tile" style="--c:{col}"><div class="h"><span>Patient {esc(r.index + 1)}</span>'
                     f'<span class="b">{"Pass" if r.passed else "Fail"}</span></div><div class="s">{probes}</div>'
                     f'<div class="s">{esc(_short(r.note, 120))}</div>{detail}</div>')
    return f'<div class="cf-tiles">{"".join(tiles)}</div>'


def table_html(rows: list[dict], widths: dict | None = None) -> str:
    if not rows:
        return ""
    cols = list(rows[0].keys())
    head = "".join(f'<th style="width:{(widths or {}).get(c, "auto")}">{esc(c)}</th>' for c in cols)
    body = "".join("<tr>" + "".join(f"<td>{esc(r.get(c))}</td>" for c in cols) + "</tr>" for r in rows)
    return f'<table class="cf-table"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'


def result_html(cohort: dict | None, cost: dict, wait: float = 0.0) -> str:
    """The result tiles; the time tile is agent time (the run's time minus the wait for the user's answers)."""
    prev = (f"{100 * cohort['prevalence']:.1f}%" if cohort and cohort.get("prevalence") is not None else "–")
    cells = [(f"{cohort['samples']:,}" if cohort else "–", "Samples (demo data)"),
             (f"{cohort['positive']:,}" if cohort else "–", "Positive"), (prev, "Prevalence"),
             (str(cost["llm calls"]), "Model calls"), (ktok(cost["tokens"]), "Tokens"),
             (clock(max(0.0, cost["seconds"] - wait)), "Agent time")]
    return '<div class="cf-kpis">' + "".join(f'<div class="cf-kpi"><b>{esc(v)}</b><span>{esc(k)}</span></div>'
                                            for v, k in cells) + "</div>"
