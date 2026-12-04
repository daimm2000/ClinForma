"""The auditor v2 dev harness (experiments/audit_v2_dev.py): environment guard, legacy-key replay, the samples the
rule uses, and the inclusion items I1-I5 on made-up run records. No run, no model call."""

from __future__ import annotations

import importlib.util
import sys

import pytest

from clinforma.llm import ResponseCache
from clinforma.paths import REPO_ROOT


@pytest.fixture(scope="module")
def H():
    spec = importlib.util.spec_from_file_location("audit_v2_dev", REPO_ROOT / "experiments" / "audit_v2_dev.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["audit_v2_dev"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_check_env_refuses_a_missing_or_own_cache(H, monkeypatch, tmp_path):
    monkeypatch.delenv("CLINFORMA_CACHE_DIR", raising=False)
    monkeypatch.delenv("CLINFORMA_RUNS_DIR", raising=False)
    with pytest.raises(SystemExit):
        H.check_env()
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("CLINFORMA_CACHE_DIR", str(REPO_ROOT / ".cache" / "llm"))
    with pytest.raises(SystemExit):
        H.check_env()
    monkeypatch.setenv("CLINFORMA_CACHE_DIR", str(tmp_path / "copy"))
    H.check_env()


def test_cache_key_replays_the_legacy_key_else_salts_by_sample(H, monkeypatch, tmp_path):
    original, unpatched = ResponseCache.key, ResponseCache.__dict__["key"]
    monkeypatch.setattr(ResponseCache, "key", unpatched)  # restored after the test
    monkeypatch.setenv("CLINFORMA_CACHE_DIR", str(tmp_path))
    parts = dict(provider="claude_code", model="m", effort="low", system="s", prompt="p", schema={}, run_index=0,
                 scope="adaptive", backend_version=1)
    legacy = original(**{k: v for k, v in parts.items() if k != "scope"})
    (tmp_path / legacy[:2]).mkdir()
    (tmp_path / legacy[:2] / f"{legacy}.json").write_text("{}")
    H.patch_cache_key("7")
    assert ResponseCache.key(**parts) == legacy
    other = {**parts, "prompt": "q"}
    rest = {k: v for k, v in other.items() if k != "scope"}
    salted = ResponseCache.key(**other)
    assert salted == original(**rest, audit_v2_dev_sample="7")
    assert salted not in (original(**other), original(**rest))
    ResponseCache.key = unpatched  # one patch per process, as in run-one
    H.patch_cache_key("8")
    assert ResponseCache.key(**parts) == legacy
    assert ResponseCache.key(**other) == original(**rest, audit_v2_dev_sample="8") != salted


def test_samples_cut_by_the_cap_are_left_out_and_crashes_are_kept(H):
    rows = [{"sample": s, "source_run": run} for s in ("0", "1") for run in H.RUNS]
    rows += [{"sample": "2", "source_run": run} for run in H.RUNS[:5]]
    log = [{"sample": r["sample"], "source_run": r["source_run"], "run_id": "x"} for r in rows]
    complete, crashed = H.complete_samples(["0", "1", "2"], rows, log)
    assert complete == ["0", "1"] and crashed == []
    rows = [r for r in rows if not (r["sample"] == "1" and r["source_run"] == H.RUNS[3])]
    log = [b if not (b["sample"] == "1" and b["source_run"] == H.RUNS[3]) else {**b, "run_id": None} for b in log]
    complete, crashed = H.complete_samples(["0", "1", "2"], rows, log)
    assert complete == ["0", "1"] and [(b["sample"], b["source_run"]) for b in crashed] == [("1", H.RUNS[3])]


def _run(H, sample, run_id, **over):
    task = run_id.split("-adaptive-")[1].rsplit("-r", 1)[0]
    ri = int(run_id.rsplit("-r", 1)[1].split("-")[0])
    mech = (task, ri) == H.MECHANISM
    p = {"sample": sample, "task_id": task, "run_index": ri, "returncode": 0, "status": "done",
         "stopped": "audit_pass", "outcome": "repaired" if mech else "clean", "accepted": mech,
         "final_equals_v1": not mech, "attempts": [{"n": 1, "demo_ok": True, "g1": True, "g2": True, "g3": True,
                                                    "accepted": True}] if mech else [],
         "v1_part": {"fresh_calls_before_wave": 0, "trace_fresh_before_marker": 0, "v1_final_sha_equal": True,
                     "stopped_equal": True, "questions_equal": True},
         "questions_after_marker": 0, "spec_equal": True, "rounds_plus_attempts": 1 if mech else 0,
         "max_repair_rounds": 3, "demo_rows_equal_v1": True, "demo_equal": True, "hidden_pass": True,
         "v1_hidden_pass": True, "separators_final": {"equal": True} if mech else None,
         "wave_tokens": 30_000 if mech else 10_000, "run_tokens": 100_000,
         "mechanism": {"c_declared": mech, "c_failing": [1] if mech else [], "c_config_bug": [1] if mech else [],
                       "accepted": mech}}
    for k, v in over.items():
        p[k] = v
    return p


def _items(H, per, used=("0", "1", "2"), crashed=()):
    v1 = [{"source_run": r, "ok": True} for r in H.RUNS]
    return H.inclusion(per, v1, list(used), list(crashed), 2)


def test_inclusion_passes_on_the_intended_bench(H):
    per = [_run(H, s, r) for s in ("0", "1", "2") for r in H.RUNS]
    items = _items(H, per)
    assert [items[k]["pass"] for k in ("I1", "I2", "I3", "I4", "I5")] == [True] * 5
    assert items["I0"]["pass"] is None
    assert items["I4"]["need"] == 2 and items["I4"]["numbers"]["intended_path_and_reference_rows"] == 3


def _bench(H, samples=("0", "1", "2"), **changes):
    """Made-up records of every run of the samples; ``changes`` maps "<sample>:<run index in RUNS>" to overrides."""
    return [_run(H, s, r, **changes.get(f"{s}:{i}", {})) for s in samples for i, r in enumerate(H.RUNS)]


def test_inclusion_items_fail_for_their_own_reasons(H):
    # RUNS: 0-1 hf r0/r1 and 2 plain r0 (right on the full data), 3 plain r1 (the mechanism), 4-7 the others
    def passes(item, used=("0", "1", "2"), crashed=(), **changes):
        return _items(H, _bench(H, used, **changes), used, crashed)[item]["pass"]

    assert not passes("I3", **{"1:0": dict(accepted=True, final_equals_v1=False, outcome="repaired")})
    assert not passes("I3", **{"0:4": dict(demo_rows_equal_v1=False)})
    assert not passes("I3", **{"2:5": dict(hidden_pass=False)})
    assert passes("I3", **{"2:6": dict(hidden_pass=False, v1_hidden_pass=False)})  # nothing to lose
    no_bug = {"c_declared": True, "c_failing": [1], "c_config_bug": [], "accepted": True}
    assert passes("I4", **{"0:3": dict(separators_final={"equal": False})})  # 2 of 3
    assert not passes("I4", **{"0:3": dict(separators_final={"equal": False}), "1:3": dict(mechanism=no_bug)})
    assert not passes("I4", used=("0", "1"), **{"0:3": dict(demo_equal=False)})  # 1 of 2
    assert passes("I4", used=("0", "1"))
    assert not passes("I5", **{"0:6": dict(wave_tokens=150_001)})
    assert not passes("I5", **{"0:6": dict(run_tokens=600_000)})
    assert not passes("I5", **{f"{s}:{i}": dict(wave_tokens=60_000) for s in "012" for i in range(8)})  # the mean
    assert not passes("I2", **{"0:6": dict(outcome="wave_token_cap")})
    assert not passes("I2", **{"0:6": dict(outcome="not_repaired", final_equals_v1=False)})
    assert passes("I2", **{"0:6": dict(outcome="not_repaired")})
    assert not passes("I2", **{"0:6": dict(questions_after_marker=1)})
    assert not passes("I2", **{"0:6": dict(status="failed", stopped="error", returncode=1)})
    v1_part = {"fresh_calls_before_wave": 2, "trace_fresh_before_marker": 2, "v1_final_sha_equal": True,
               "stopped_equal": True, "questions_equal": True}
    assert not passes("I1", **{"0:1": dict(v1_part=v1_part)})
    crash = [{"sample": "2", "source_run": H.RUNS[7], "run_id": None}]
    assert not passes("I2", crashed=crash) and passes("I1", crashed=crash)
    assert not passes("I1", used=("0",))  # fewer than 2 samples: no item can pass
