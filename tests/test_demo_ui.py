"""Unit tests for the demo's HTML builders (src/clinforma/demo_ui.py): labels, the patient timeline,
the agent-map state machine, the activity feed and the time split."""
import re

from clinforma import demo_ui as ui


def test_labels():
    assert ui.model_label("gemini", "gemini-3.8-flash") == "Gemini 3.8 Flash"
    assert ui.model_label("claude_code", "claude-sonnet-5-5") == "Claude Sonnet 5.5"
    assert ui.pretty("critical_care") == "Critical care"
    assert ui.pretty("specialist:lab") == "Lab"
    assert ui.ktok(0) == "0" and ui.ktok(None) == "0"
    assert ui.clock(75) == "1:15"


def test_short_code():
    assert ui.short_code("HOSPITAL_ADMISSION//EW EMER.//EMERGENCY ROOM", None) == "Admission"
    assert ui.short_code("HOSPITAL_DISCHARGE//HOME", None) == "Discharge (Home)"
    assert ui.short_code("DIAGNOSIS//ICD//10CM//I5023", None) == "Dx I5023 (ICD-10CM)"
    assert ui.short_code("MEDS_DEATH", None) == "Death"
    assert ui.short_code("GENDER//F", None) == "Female"
    assert ui.short_code("LAB//50912//mg/dL", 1.7) == "Lab 50912 = 1.7"


def test_gap_text():
    assert ui.gap_text(30 * 1440) == "+30 d"
    assert ui.gap_text(30 * 1440 - 1) == "+29 d 23 h 59 min"
    assert ui.gap_text(4 * 1440 + 120) == "+4 d 2 h"
    assert ui.gap_text(18262 * 1440 + 600) == "+50 y"  # birth to the first stay
    assert ui.gap_text(0) == "same time"


def _chip_fill(svg: str, label: str) -> str:
    """The fill of the gap chip drawn just before ``label``."""
    head = svg[:svg.index(f">{label}<")]
    return re.findall(r'<rect [^>]*fill="(#[0-9A-Fa-f]+)"', head)[-1]


def test_timeline_marks_exact_day_gaps():
    ev = [{"time": "2020-01-01T10:00:00", "code": "HOSPITAL_ADMISSION//X"},
          {"time": "2020-01-05T12:00:00", "code": "HOSPITAL_DISCHARGE//HOME"},
          {"time": "2020-02-04T12:00:00", "code": "HOSPITAL_ADMISSION//X"},
          {"time": None, "code": "GENDER//F"}]
    svg = ui.timeline_svg(ev)
    assert svg.count("<circle") == 3  # one marker per timestamp; the static code is a chip
    assert "Female" in svg
    assert _chip_fill(svg, "+30 d") == "#B86E00"  # an exact number of days: the boundary case, accented
    assert _chip_fill(svg, "+4 d 2 h") == "#fff"
    long = ui.timeline_svg([{"time": "1970-01-01T00:00:00", "code": "MEDS_BIRTH"},
                            {"time": "2020-01-01T00:00:00", "code": "HOSPITAL_ADMISSION//X"}])
    assert _chip_fill(long, "+50 y") == "#fff"  # a long gap is never accented


def _events():
    """A short adaptive run: triage, one specialist, the planner, a code-set question, resolve, build, audit."""
    return [
        {"kind": "run_start", "elapsed_s": 0.5},
        {"kind": "llm_call", "role": "triage", "elapsed_s": 5, "usage": {"tokens": 4000}},
        {"kind": "node", "node": "triage", "elapsed_s": 5, "summary": "open: outcome.boundary"},
        {"kind": "llm_call", "role": "specialist:cardiology", "elapsed_s": 10, "usage": {"tokens": 6000}},
        {"kind": "tool_step", "role": "specialist:cardiology", "action": "finish", "elapsed_s": 10},
        {"kind": "llm_call", "role": "planner", "elapsed_s": 20, "usage": {"tokens": 9000}},
        {"kind": "node", "node": "proposals", "elapsed_s": 20},
        {"kind": "question", "key": "codes.heart_failure", "asked_by": "cardiology", "elapsed_s": 20,
         "question": {"key": "codes.heart_failure", "question": "Count I11.0 <b>as</b> heart failure?"}},
        {"kind": "answer", "key": "codes.heart_failure", "answer": "Yes", "elapsed_s": 50},
        {"kind": "node", "node": "questions", "elapsed_s": 50},
        {"kind": "llm_call", "role": "specialist:cardiology", "elapsed_s": 55, "usage": {"tokens": 3000}},
        {"kind": "node", "node": "resolve", "elapsed_s": 55},
        {"kind": "llm_call", "role": "implementer", "elapsed_s": 62, "usage": {"tokens": 8000}},
        {"kind": "config", "version": 1, "by": "implementer", "elapsed_s": 62,
         "demo": {"ok": True, "rows": 55, "positive": 16}},
        {"kind": "llm_call", "role": "auditor", "elapsed_s": 70, "usage": {"tokens": 12000}},
        {"kind": "node", "node": "implement+audit", "elapsed_s": 70},
        {"kind": "audit", "round": 1, "passed": 9, "total": 9, "elapsed_s": 70},
        {"kind": "run_end", "stopped": "audit_pass", "elapsed_s": 70},
    ]


def _at(n_events: int, pending: bool = False) -> dict:
    return ui.map_progress(_events()[:n_events], "adaptive", ["cardiology"], pending=pending)


def test_map_progress_states():
    assert ui.map_progress([], "adaptive", [])["current"] is None  # nobody works before Run
    assert _at(1)["current"] == "triage"
    p = _at(3)
    assert p["current"] == "sp:cardiology" and p["phase"] == "proposals" and "triage" in p["done"]
    assert _at(5)["current"] == "planner"  # the specialist finished: the planner is next
    p = _at(8)
    assert p["current"] == "you" and p["turn"] and p["phase"] == "questions"
    p = _at(10)  # questions done, a code set was answered: its specialist turns it into codes
    assert p["current"] == "sp:cardiology" and p["phase"] == "resolve"
    assert _at(12)["current"] == "implementer"
    assert _at(14)["current"] == "auditor"
    p = _at(17)
    assert p["current"] == "result" and p["audit"] == (9, 9)
    p = _at(18)
    assert p["ended"] and p["phase"] == "done" and p["current"] is None
    assert p["used"]["sp:cardiology"] == [2, 9000]


def test_feed_and_escaping():
    items = ui.feed_items(_events(), limit=20)
    texts = [what for _, _, _, what in items]
    assert items[0][2] == "Run" and "every test patient passes" in texts[0]  # newest first
    q = next(what for _, _, who, what in items if who == "Question")
    assert q == "Cardiology asks you: Count I11.0 <b>as</b> heart failure?"  # the question text, not the dict
    assert any(who == "Code" and what.startswith("Triage done") for _, _, who, what in items)
    html = ui.feed_html(_events(), limit=20)
    assert "<b>as</b>" not in html and "&lt;b&gt;as&lt;/b&gt;" in html


def test_agent_time_split():
    ev = _events()
    assert ui.answer_wait(ev) == 30
    assert "Agent time" in ui.result_html({"samples": 55, "positive": 16, "prevalence": 0.29},
                                          {"llm calls": 6, "tokens": 42000, "seconds": 70}, 30)
    assert ">0:40<" in ui.result_html(None, {"llm calls": 6, "tokens": 42000, "seconds": 70}, 30)
    stats = ui.stats_html(ev, 70, 4)
    assert "1/4" in stats and "9/9" in stats and "42.0k" in stats


def test_agent_clock():
    src = _events()
    ev = ui.agent_clock(src)
    assert [e["elapsed_s"] for e in ev if e["kind"] in ("question", "answer")] == [20, 20]  # the answer arrives at once
    assert ev[-1]["elapsed_s"] == 40  # 70 s recorded, 30 of them waiting for the answer
    assert src[-1]["elapsed_s"] == 70  # the recorded events are not changed
    assert ui.agent_clock([]) == []


def test_brand():
    h = ui.brand_html()
    assert 'role="heading"' in h and ">ClinForma<" in h and "a tested ACES task config" in h
    assert "\n" not in h  # st.markdown renders the HTML only without line breaks
    assert ui.BRAND_MARK.startswith("<svg ") and 'aria-hidden="true"' in ui.BRAND_MARK  # Streamlit takes it as the page icon
