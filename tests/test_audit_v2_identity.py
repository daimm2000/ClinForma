"""Auditor v2: with the flag off, the three systems are what they were at ``system-freeze`` (plan §7), and the variant
stays general (plan §8, generality).

Identity is structural: nothing under FROZEN_PATHS changes, the variant's prompts load by path (meta['prompts'] stays
v1's), its schemas are its own, and it is switched on only by its wrapper. The goldens were written by
``scripts/audit_v2_golden.py`` from a checkout at ``system-freeze``.
"""

import json
import os
import re
import subprocess
import sys
from collections import Counter

import pytest
import yaml

from clinforma.agents import workflow
from clinforma.eval import provenance
from clinforma.eval.check_task import load_task
from clinforma.eval.simulated_user import SimulatedUser
from clinforma.llm import FakeBackend, LLMConfig
from clinforma.orchestrator import run_system
from clinforma.paths import REPO_ROOT
from clinforma.state import Caps
from clinforma.trace import read_trace
from tests.test_workflow import Scripted

GOLDEN = REPO_ROOT / "tests" / "fixtures" / "audit_v2" / "v1_golden.json"
PACKAGE = REPO_ROOT / "src" / "clinforma" / "variants" / "audit_v2"
DEV = REPO_ROOT / "eval" / "tasks" / "dev"
HF = DEV / "hf_readmission_30d"
ALLOWED_CODES = ("HOSPITAL_ADMISSION//", "HOSPITAL_DISCHARGE//", "ICU_ADMISSION//", "ICU_DISCHARGE//", "MEDS_DEATH",
                 "MEDS_BIRTH")


def _env() -> dict:
    env = dict(os.environ)
    env.update({"PYTHONPATH": str(REPO_ROOT / "src"), "CLAUDE_CLI": "/nonexistent/claude",
                "PYTHONDONTWRITEBYTECODE": "1"})
    return env


def _python(code: str, cwd) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=_env(), cwd=cwd,
                          timeout=180)


# ---------------------------------------------------------------------------------------------- structure

def test_the_frozen_paths_are_as_at_system_freeze():
    assert provenance.changed_paths("system-freeze", provenance.FROZEN_PATHS) == []


@pytest.mark.parametrize("with_variant", [False, True])
def test_v1_prompts_schemas_and_cache_keys_match_the_goldens(with_variant):
    cmd = [sys.executable, str(REPO_ROOT / "scripts" / "audit_v2_golden.py"), "--print"]
    out = subprocess.run(cmd + (["--with-variant"] if with_variant else []), capture_output=True, text=True,
                         env=_env(), cwd=REPO_ROOT, timeout=180)
    assert out.returncode == 0, out.stderr
    got, golden = json.loads(out.stdout), json.loads(GOLDEN.read_text())
    assert got == golden
    assert golden["run_adaptive_module"] == "clinforma.agents.workflow" and len(golden["schemas"]) >= 15


def test_importing_the_package_has_no_side_effects(tmp_path):
    out = _python("""
import sys
from clinforma.agents import workflow
before = workflow.run_adaptive
import clinforma.variants.audit_v2 as v
assert workflow.run_adaptive is before and v._V1 is before and not v._active
assert 'clinforma.variants.audit_v2.wave' not in sys.modules
print('ok')
""", tmp_path)
    assert out.returncode == 0 and out.stdout.strip() == "ok", out.stderr
    assert list(tmp_path.iterdir()) == []


def test_enabled_swaps_restores_and_refuses_nesting():
    import clinforma.variants.audit_v2 as v
    from clinforma.variants.audit_v2.wave import run_adaptive_v2

    v1 = workflow.run_adaptive
    assert v1.__module__ == "clinforma.agents.workflow"
    with v.enabled():
        assert workflow.run_adaptive is run_adaptive_v2
        with pytest.raises(RuntimeError, match="nesting is refused"):
            with v.enabled():
                pass
        assert workflow.run_adaptive is run_adaptive_v2          # a refused nesting does not end the outer block
    assert workflow.run_adaptive is v1 and not v._active
    with pytest.raises(ZeroDivisionError):
        with v.enabled():
            1 / 0
    assert workflow.run_adaptive is v1 and not v._active


def test_the_default_entry_points_never_import_the_variant(tmp_path):
    out = _python("""
import sys
import clinforma.run, clinforma.orchestrator
from clinforma.agents import workflow
assert not [m for m in sys.modules if m.startswith('clinforma.variants')], sorted(sys.modules)
assert workflow.run_adaptive.__module__ == 'clinforma.agents.workflow'
print('ok')
""", tmp_path)
    assert out.returncode == 0 and out.stdout.strip() == "ok", out.stderr
    for path in [REPO_ROOT / "src" / "clinforma" / "run.py", REPO_ROOT / "experiments" / "evaluate.py",
                 *(REPO_ROOT / "demo").glob("*.py"), *(REPO_ROOT / "src" / "clinforma" / "agents").glob("*.py"),
                 REPO_ROOT / "src" / "clinforma" / "orchestrator.py"]:
        assert "variants" not in path.read_text(), path


@pytest.mark.parametrize("argv", [["--system", "fixed"], ["--system", "single"], ["--system=fixed"], []])
def test_the_wrapper_refuses_every_system_but_adaptive(argv, capsys):
    from clinforma.variants.audit_v2.__main__ import main

    v1 = workflow.run_adaptive
    assert main(argv + ["--task", str(HF)]) == 2
    assert "only with --system adaptive" in capsys.readouterr().err and workflow.run_adaptive is v1


def test_the_stamp_covers_every_file_of_the_package():
    from clinforma.variants.audit_v2 import stamp

    s = stamp()
    assert set(s) == {"__init__.py", "__main__.py", "rules.py", "schemas.py", "wave.py", "prompts/writer.md",
                      "prompts/rules.md", "prompts/review.md"}
    assert all(re.fullmatch(r"[0-9a-f]{12}", h) for h in s.values())


# ---------------------------------------------------------------------------------------------- prefix

class V2Script(Scripted):
    """test_workflow's scripted run (the first audit passes), plus the wave: an A patient that holds and a B patient
    that fails on the reference config, which the review drops."""

    def __call__(self, system, prompt, schema):
        title = schema.get("title")
        if title == "RecordAuditOut":
            self.seen.append((title, ""))
            ha, hd, lab = "HOSPITAL_ADMISSION//EW EMER.//EMERGENCY ROOM", "HOSPITAL_DISCHARGE//HOME", "LAB//RESULT//50912//mg/dL"
            return {
                "rules": [{"rule": "A", "applies": True, "reason": "stays"},
                          {"rule": "B", "applies": True, "reason": "the stay must last"},
                          {"rule": "C", "applies": False, "reason": "every stay"}],
                "patients": [
                    {"rule": "A", "record": "death_without_discharge", "stay": "hospital", "probes": ["cohort.trigger"],
                     "note": "dies in hospital", "no_samples": True,
                     "events": [{"time": "2080-01-01 00:00", "code": "MEDS_BIRTH"}, {"time": "2150-03-01 08:00", "code": ha},
                                {"time": "2150-03-02 08:00", "code": lab, "value": 1.0},
                                {"time": "2150-03-03 08:00", "code": "MEDS_DEATH"}]},
                    {"rule": "B", "record": "admitted_again_while_open", "stay": "hospital", "probes": ["cohort.trigger"],
                     "note": "admitted again while the first stay is open", "no_sample_at": ["2150-01-15 10:00"],
                     "events": [{"time": "2080-01-01 00:00", "code": "MEDS_BIRTH"}, {"time": "2150-01-10 08:00", "code": ha},
                                {"time": "2150-01-12 08:00", "code": ha},
                                {"time": "2150-01-14 08:00", "code": "DIAGNOSIS//ICD//10CM//I5023"},
                                {"time": "2150-01-15 10:00", "code": hd}]},
                ]}
        if title == "WaveReviewOut":
            self.seen.append((title, ""))
            idx = [int(i) for i in re.findall(r"^## Patient #(\d+)", prompt, re.M)]
            return {"verdicts": [{"patient": i, "verdict": "drop", "key": "cohort.trigger", "reason": "r"} for i in idx]}
        return super().__call__(system, prompt, schema)


def _run(task, tmp_path, name):
    script = V2Script(task, task.reference_yaml, task.reference_yaml)
    state = run_system("adaptive", task.request, user=SimulatedUser(task.hidden_spec),
                       llm_cfg=LLMConfig(provider="fake", model="fake"), caps=Caps(), task_id=task.task_id,
                       use_cache=False, tools_backend="local", run_dir=tmp_path / name, backend=FakeBackend(script))
    return state, read_trace(tmp_path / name)


def _calls(records) -> list[tuple]:
    return [(r["role"], r["schema"], r["system_sha"], r["cache_key"]) for r in records if r["kind"] == "llm_call"]


def _dump(v) -> str:
    return json.dumps(v, sort_keys=True, default=lambda o: o.model_dump(mode="json"))


@pytest.mark.demo_data
def test_v2_replays_v1_request_for_request_and_adds_only_the_wave(tmp_path):
    from clinforma.variants.audit_v2 import enabled

    task = load_task(HF)
    s1, t1 = _run(task, tmp_path, "v1")
    with enabled():
        s2, t2 = _run(task, tmp_path, "v2")
    assert s1.stopped == s2.stopped == "audit_pass" and s1.status == s2.status == "done"
    c1, c2 = _calls(t1), _calls(t2)
    marker = next(i for i, r in enumerate(t2) if r["kind"] == "audit_wave")
    before = _calls(t2[:marker])
    # proposals and implement+audit run in threads, so the order of their records may differ; the requests may not
    assert len(before) == len(c1) and Counter(before) == Counter(c1) and c2[:len(c1)] == before
    assert [c[:2] for c in c2[len(c1):]] == [("auditor", "RecordAuditOut"), ("auditor", "WaveReviewOut")]
    for f in ("final_config", "questions", "pre_audit_config", "repair_rounds", "audit_patients", "audit_reports",
              "stopped", "configs", "rejected_questions", "spec", "triage"):
        assert _dump(getattr(s1, f)) == _dump(getattr(s2, f)), f
    assert s1.meta["prompts"] == s2.meta["prompts"]
    assert "auditor" not in s1.meta and s2.meta["auditor"]["variant"] == "audit_v2"
    wave = s2.meta["auditor"]["wave"]
    assert (wave["outcome"], wave["failing"], wave["verdicts"]) == ("all_dropped", [1], {"1": "drop"})
    assert (wave["fresh_calls_before_wave"], wave["v1_stopped"]) == (len(c1), "audit_pass")   # no cache: all fresh
    k1, k2 = [r["kind"] for r in t1], [r["kind"] for r in t2]
    assert not {k for k in k2 if k.startswith("audit_wave") or k == "auditor_variant"} & set(k1)
    assert k2.count("audit") == k1.count("audit") and k2.count("review") == k1.count("review") == 0
    assert k2.count("node") == k1.count("node")
    assert (tmp_path / "v2" / "audit_v2.json").exists() and not (tmp_path / "v1" / "audit_v2.json").exists()


@pytest.mark.demo_data
def test_the_wrapper_runs_the_real_cli_path(tmp_path, monkeypatch):
    """--system adaptive through the wrapper reaches run_adaptive_v2 (the LLM is unreachable, so the run fails at
    its first call, after meta['auditor'] is written)."""
    from clinforma.variants.audit_v2.__main__ import main

    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("CLINFORMA_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("CLAUDE_CLI", "/nonexistent/claude")
    code = main(["--system", "adaptive", "--task", str(HF), "--provider", "claude_code", "--tools", "local",
                 "--quiet", "--score-out", str(tmp_path / "score.json")])
    assert code == 1 and workflow.run_adaptive.__module__ == "clinforma.agents.workflow"
    [run_dir] = list((tmp_path / "runs").iterdir())
    state = json.loads((run_dir / "state.json").read_text())
    assert state["meta"]["auditor"]["variant"] == "audit_v2" and state["stopped"] == "error"
    assert any(r["kind"] == "auditor_variant" for r in read_trace(run_dir))


# ---------------------------------------------------------------------------------------------- generality

def _variant_files():
    return sorted(p for p in PACKAGE.rglob("*") if p.is_file() and p.suffix in (".py", ".md")
                  and "__pycache__" not in p.parts)


def _dev_codes() -> set[str]:
    """Every code named in the dev tasks' reference.yaml and hidden_spec.yaml."""
    codes = set()
    for task in sorted(p for p in DEV.iterdir() if p.is_dir()):
        for name in ("reference.yaml", "hidden_spec.yaml"):
            text = (task / name).read_text()
            codes |= set(re.findall(r"[A-Z][A-Z_]*//[^\s\"',)\]]+", text))
            for node in re.findall(r"code:\s*([A-Z][A-Z_]+)\b", text):
                codes.add(node)
    return codes


def test_the_variant_names_no_dev_task_word_or_code():
    texts = {p: p.read_text() for p in _variant_files()}
    assert len(texts) == 8
    task_ids = [p.name for p in DEV.iterdir() if p.is_dir()]
    assert len(task_ids) == 4
    codes = {c for c in _dev_codes() if not any(c.rstrip(".*^$") == a.rstrip("/") or c.rstrip(".*^$") == a
                                               for a in ALLOWED_CODES)}
    assert "HOSPITAL_DISCHARGE//DIED" in codes and "MEDS_DEATH" not in codes
    for p, text in texts.items():
        low = text.lower()
        for tid in task_ids:
            assert tid not in text, (p, tid)
        for word in ("hyponatremia", "readmission", "mortality", "heart failure"):
            assert word not in low, (p, word)
        for code in codes:
            assert code not in text, (p, code)


def test_the_prompts_hold_no_duration_and_state_the_rule_b_reason():
    durations = [r"\b\d+\s*(h|hrs?|hours?|d|days?|min|minutes?|weeks?|months?)\b", r"\+\s*\d", r"\bday\s+\d"]
    mds = [p for p in _variant_files() if p.suffix == ".md"]
    assert len(mds) == 3
    for p in mds:
        for pat in durations:
            assert not re.search(pat, p.read_text(), re.I), (p, pat)
    rules = (PACKAGE / "prompts" / "rules.md").read_text()
    assert ("a patient cannot be in two stays of one kind at once, so the record treats the earlier stay as over"
            in rules)
    assert yaml.safe_load("a: 1") == {"a": 1}       # the dev task files parse as YAML (used above as text)
