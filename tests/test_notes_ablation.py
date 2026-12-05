"""The knowledge-matched ablation of the single agent: "single agent + every specialist note"."""

import importlib.util
import sys
from pathlib import Path

import pytest

from clinforma import prompts
from clinforma.agents.profiles import load_profiles
from clinforma.eval.check_task import load_task
from clinforma.eval.simulated_user import SimulatedUser
from clinforma.llm import FakeBackend, LLMConfig
from clinforma.orchestrator import run_system
from clinforma.paths import REPO_ROOT
from clinforma.state import Caps
from tests.test_orchestrator import HF, single_script


def test_the_notes_carry_the_planner_checklist_the_code_set_note_and_every_profile():
    notes = prompts.specialist_notes()
    assert notes.startswith("# Specialist notes")
    assert "Decisions that requests often leave open" in notes and "Decisions you own" not in notes
    assert "`cohort.exclusion.hospice`" in notes and "`cohort.exclusion.transfer`" in notes
    assert "Then list your questions" not in notes          # the planner's own question rules stay the planner's
    assert "combination codes" in notes and "request's words for the group" in notes
    profiles = load_profiles()
    assert len(profiles) == 5
    for p in profiles.values():
        assert f"## Notes of the {p.title}" in notes and p.notes in notes


def test_the_notes_are_built_from_the_prompt_files_whose_hashes_the_run_records():
    assert set(prompts.NOTES_SOURCES) == {"planner", "specialist", *(f"profiles/{n}" for n in load_profiles())}
    assert set(prompts.hashes(list(prompts.NOTES_SOURCES))) == set(prompts.NOTES_SOURCES)


def _run(tmp_path, **kw):
    task = load_task(HF)
    backend = FakeBackend(single_script(task, task.reference_yaml))
    state = run_system("single", task.request, user=SimulatedUser(task.hidden_spec),
                       llm_cfg=LLMConfig(provider="fake", model="fake"), caps=Caps(), task_id=task.task_id,
                       use_cache=False, tools_backend="local", run_dir=tmp_path / "run", backend=backend, **kw)
    return state, backend


@pytest.mark.demo_data
def test_only_the_ablation_gives_the_single_agent_the_notes(tmp_path):
    state, backend = _run(tmp_path / "a", notes="specialist")
    assert state.status == "done" and state.meta["notes"] == "specialist"
    assert prompts.specialist_notes() in backend.calls[0]["system"]
    assert {"planner", "profiles/lab"} <= set(state.meta["prompts"])
    state, backend = _run(tmp_path / "b")
    assert "notes" not in state.meta and "# Specialist notes" not in backend.calls[0]["system"]
    assert "planner" not in state.meta["prompts"]


@pytest.mark.parametrize("system, notes", [("fixed", "specialist"), ("adaptive", "specialist"), ("single", "all")])
def test_notes_are_refused_for_other_systems_and_other_modes(system, notes):
    with pytest.raises(ValueError, match="only the single agent takes notes"):
        run_system(system, "Predict something.", user=None, notes=notes)


def test_the_run_command_refuses_notes_for_a_multi_agent_system():
    from clinforma import run
    with pytest.raises(SystemExit):
        run.main(["--system", "fixed", "--task", str(HF), "--notes", "specialist"])


def _evaluate_module():
    """A fresh copy of the batch runner whose command builder is the real one; this test only builds the list."""
    spec = importlib.util.spec_from_file_location("evaluate_notes", REPO_ROOT / "experiments" / "evaluate.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["evaluate_notes"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_the_batch_runner_passes_the_notes_to_the_run_and_refuses_them_elsewhere():
    ev = _evaluate_module()
    entry = ev.parse_systems([{"label": "single-notes", "system": "single", "notes": "specialist"}])[0]
    assert (entry.system, entry.notes) == ("single", "specialist")
    cmd = ev.command(ev.Job(entry, Path("t1"), "t1", 0), {}, Path("s.json"))
    assert cmd[cmd.index("--notes") + 1] == "specialist"
    plain = ev.command(ev.Job(ev.parse_systems(["single"])[0], Path("t1"), "t1", 0), {}, Path("s.json"))
    assert "--notes" not in plain
    for bad in ({"label": "x", "system": "fixed", "notes": "specialist"},
                {"label": "y", "system": "single", "notes": "everything"}):
        with pytest.raises(SystemExit, match="only the single agent takes notes"):
            ev.parse_systems([bad])
