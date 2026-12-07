"""Demo smoke test (brief §8): the Streamlit app loads live, and replays a saved run, clearly labelled."""
import os
import time

import pytest
from streamlit.testing.v1 import AppTest

from clinforma.eval.check_task import load_task
from clinforma.eval.mutation import mutants
from clinforma.eval.simulated_user import SimulatedUser
from clinforma.live import save_replay
from clinforma.llm import FakeBackend, LLMConfig
from clinforma.orchestrator import run_system
from clinforma.paths import REPO_ROOT
from clinforma.state import Caps
from tests.test_workflow import HF, Scripted

APP = str(REPO_ROOT / "demo" / "app.py")


@pytest.fixture(scope="module")
def replay_dir(tmp_path_factory):
    task = load_task(HF)
    wrong = next(m for m in mutants(task.reference_yaml)
                 if m.id.startswith("flip_inclusive:windows.target.end_inclusive")).yaml
    tmp = tmp_path_factory.mktemp("demo")
    state = run_system("adaptive", task.request, user=SimulatedUser(task.hidden_spec),
                       llm_cfg=LLMConfig(provider="fake", model="fake"), caps=Caps(), use_cache=False,
                       tools_backend="local", run_dir=tmp / "run",
                       backend=FakeBackend(Scripted(task, wrong, task.reference_yaml)))
    assert state.stopped == "audit_pass"
    return save_replay(tmp / "run", tmp / "replay")


def texts(at):
    return [e.value for e in list(at.subheader) + list(at.warning) + list(at.markdown) + list(at.caption)]


@pytest.mark.demo_data
def test_replay_is_labelled_and_shows_every_panel(replay_dir, monkeypatch):
    monkeypatch.setenv("CLINFORMA_REPLAY", str(replay_dir))
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception, at.exception
    assert "REPLAY" in at.warning[0].value
    assert not any("Audit" in s.value for s in at.subheader)       # nothing revealed yet
    next(b for b in at.button if b.label == "Show all").click().run()
    assert not at.exception, at.exception
    heads = [s.value for s in at.subheader]
    for h in ("1 Triage", "2 Questions for you", "3 Task spec: who decided what", "4 ACES config",
              "5 Audit on synthetic boundary patients", "6 Result"):
        assert h in heads, heads
    assert any("Round 1: " in e.label for e in at.expander) and any("Round 2: " in e.label for e in at.expander)
    next(b for b in at.button if b.label == "Step")  # the step control exists


def test_live_page_loads_without_running(monkeypatch):
    monkeypatch.delenv("CLINFORMA_REPLAY", raising=False)
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception, at.exception
    assert any("cf-wordmark" in m.value and ">ClinForma<" in m.value for m in at.markdown)  # the header
    assert any(b.label == "Run" for b in at.button)
    assert "Predict 30-day readmission among adults with heart failure." in at.text_area[0].value
    assert any("Pick or type a request" in i.value for i in at.info)


@pytest.mark.skipif(os.environ.get("CLINFORMA_LIVE") != "1", reason="live LLM test: set CLINFORMA_LIVE=1")
def test_live_heart_failure_example_end_to_end(monkeypatch):
    """M9 acceptance: the heart-failure example runs end to end through the demo UI with the real model."""
    monkeypatch.delenv("CLINFORMA_REPLAY", raising=False)
    at = AppTest.from_file(APP, default_timeout=120).run()
    next(b for b in at.button if b.label == "Run").click().run()
    deadline, answered = time.time() + 1200, 0
    while time.time() < deadline:
        time.sleep(2)
        at.run()
        assert not at.exception, at.exception
        assert not at.error, [e.value for e in at.error]
        first = [b for b in at.button if b.label.startswith("Option 1")]
        if first:
            first[0].click().run()
            answered += 1
            continue
        if any(s.value == "6 Result" for s in at.subheader):
            break
    heads = [s.value for s in at.subheader]
    assert "6 Result" in heads and "5 Audit on synthetic boundary patients" in heads, heads
    run = at.session_state["run"]
    assert run.state.status == "done" and run.state.final_config and answered == len(run.state.questions)
    print(f"\nlive demo run: {run.run_dir} stopped {run.state.stopped}, {answered} questions, "
          f"{len(run.state.audit_reports)} audit rounds")


def test_the_event_list_names_an_ambiguity_left_open():
    """r4: when the owner's consultation brings no answer, the trace records it; the demo shows it in words."""
    from clinforma.paths import REPO_ROOT

    src = (REPO_ROOT / "demo" / "app.py").read_text()
    start = src.index("def describe(e: dict) -> str:")
    end = src.index("\ndef ", start + 10)
    ns: dict = {}
    exec(src[start:end], ns)
    text = ns["describe"]({"kind": "ambiguity_open", "round": 1, "patients": [0], "asked": 0})
    assert text == "no answer from the user: the spec stays, the config stands (1 test patient(s) left open)"
    assert ns["describe"]({"kind": "something_new"}) == "something_new"
