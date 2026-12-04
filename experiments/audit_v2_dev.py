"""Auditor v2 dev validation (plan §9): end-to-end replays of the 8 dev-m8f adaptive runs, flag off and with the wave.

Validation only; nothing under src/ imports this file. Every step needs CLINFORMA_CACHE_DIR (a copy of the main
cache, never the main cache or run 0's) and CLINFORMA_RUNS_DIR set.

    python experiments/audit_v2_dev.py run-one --run <id> --auditor v1|v2 --sample S
    python experiments/audit_v2_dev.py selfcheck                    # V1: flag off, 0 fresh calls, as in dev-m8f
    python experiments/audit_v2_dev.py bench --samples 0,1,2        # V3: sample-major, fresh-token cap per bench
    python experiments/audit_v2_dev.py summarize --samples 0,1,2    # V4, V6: summary.json and summary.md (I0-I5)
    python experiments/audit_v2_dev.py changed --out DIR            # V5: a batch of the bench rows whose config changed

Legacy-key replay. dev-m8f ran before the cache key had a ``scope`` (87719ee), so in this process the key drops
``scope``: a request whose scope-free key is in the cache replays it; any other request gets a key salted with the
sample (``audit_v2_dev_sample``), so each sample of the wave is a fresh draw that a rerun of the same sample replays.
These are in-sample design checks on development tasks, never evidence.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from clinforma.paths import REPO_ROOT, cache_dir, runs_dir

RUNS = [
    "20261203-132128-adaptive-hf_readmission_30d-r0-4fcb",
    "20261203-132523-adaptive-hf_readmission_30d-r1-c653",
    "20261203-132428-adaptive-readmission_30d_plain-r0-9b04",
    "20261203-132746-adaptive-readmission_30d_plain-r1-6825",
    "20261203-132409-adaptive-meds_dev_mortality_in_icu-r0-3957",
    "20261203-132712-adaptive-meds_dev_mortality_in_icu-r1-08f6",
    "20261203-132221-adaptive-meds_dev_hyponatremia-r0-1aef",
    "20261203-132615-adaptive-meds_dev_hyponatremia-r1-ee32",
]
LABEL_V1 = "adaptive-v1-replay"
OUT = REPO_ROOT / "results" / "eval" / "dev-audit-v2"
FIXTURES = REPO_ROOT / "tests" / "fixtures" / "audit_v2"
RIGHT_ON_FULL = {("hf_readmission_30d", 0), ("hf_readmission_30d", 1), ("readmission_30d_plain", 0)}
MECHANISM = ("readmission_30d_plain", 1)
SEPARATORS = {"hf_readmission_30d": "R", "readmission_30d_plain": "R", "meds_dev_mortality_in_icu": "M"}
QUESTION_KINDS = ("question", "answer", "question_rejected", "not_asked")
BAD_OUTCOMES = {"budget", "llm_error", "error", "aces_error", "wave_token_cap", "spend_cap"}
BENCH_CAP = 600_000
WAVE_CAP = 150_000
MEAN_WAVE_CAP = 50_000
RUN_CAP = 600_000
SOURCE_RUNS = Path(os.environ.get("AUDIT_V2_SOURCE_RUNS", REPO_ROOT / "results" / "runs"))
STOP_FILE = Path(os.environ.get("AUDIT_V2_STOP_FILE", OUT / "STOP"))


def label_v2(sample) -> str:
    return f"adaptive-audit-v2-s{sample}"


# ---------------------------------------------------------------------------------------------- environment

def check_env() -> None:
    cache, runs = os.environ.get("CLINFORMA_CACHE_DIR"), os.environ.get("CLINFORMA_RUNS_DIR")
    if not cache or not runs:
        sys.exit("set CLINFORMA_CACHE_DIR (a copy of the main cache) and CLINFORMA_RUNS_DIR (plan §9 V0)")
    c = Path(cache).resolve()
    if c.name == "llm" and c.parent.name == ".cache" and (c.parent.parent / "src" / "clinforma").is_dir():
        sys.exit(f"CLINFORMA_CACHE_DIR={cache} is a checkout's own cache; use the copy (plan §9 V0)")


def patch_cache_key(sample: str) -> None:
    """The scope-free (legacy) key when the cache holds it; otherwise a key salted with the sample."""
    from clinforma.llm import ResponseCache

    original = ResponseCache.key
    root = cache_dir()

    def key(**parts):
        parts.pop("scope", None)
        legacy = original(**parts)
        if (root / legacy[:2] / f"{legacy}.json").exists():
            return legacy
        return original(**parts, audit_v2_dev_sample=sample)

    ResponseCache.key = staticmethod(key)


def source_state(run_id: str):
    from clinforma.state import RunState

    return RunState.load(SOURCE_RUNS / run_id / "state.json")


def read_rows(path: Path = OUT / "scores.jsonl") -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def fresh(run_dir: Path) -> tuple[int, int]:
    """(fresh llm calls, their tokens) of a run's trace."""
    from clinforma.trace import read_trace

    n = tok = 0
    for r in read_trace(run_dir):
        if r["kind"] == "llm_call" and r.get("cached") is False:
            n += 1
            tok += int((r.get("usage") or {}).get("tokens", 0))
    return n, tok


def fresh_usd(run_dir: Path) -> float:
    """List-price USD of a run's fresh llm calls (the claude_code provider bills 0; this is the API equivalent)."""
    from clinforma.trace import read_trace

    return round(sum(float((r.get("usage") or {}).get("usd_list") or 0) for r in read_trace(run_dir)
                     if r["kind"] == "llm_call" and r.get("cached") is False), 6)


def sha(text: str | None) -> str | None:
    import hashlib

    return None if text is None else hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------------------------- run-one

def run_one(run_id: str, auditor: str, sample: str, out: Path = OUT) -> dict:
    check_env()
    src = source_state(run_id)
    task_id, ri = src.task_id, src.run_index
    label = LABEL_V1 if auditor == "v1" else label_v2(sample)
    score_out = out / "scores" / f"{label}--{task_id}--r{ri}.json"
    argv = ["--system", "adaptive", "--task", str(REPO_ROOT / "eval" / "tasks" / "dev" / task_id),
            "--run-index", str(ri), "--provider", "claude_code", "--model", "claude-sonnet-5-5", "--effort", "low",
            "--token-cap", "600000", "--max-questions", "4", "--max-repair-rounds", "3",
            "--tools", src.meta.get("tools_backend") or "mcp", "--user", "hidden-spec", "--quiet", "--json",
            "--score-out", str(score_out)]
    patch_cache_key(f"{sample}")
    t0 = time.time()
    if auditor == "v1":
        from clinforma import run

        rc = run.main(argv)
    else:
        from clinforma.variants.audit_v2.__main__ import main

        rc = main(argv)
    score = json.loads(score_out.read_text())
    n, tok = fresh(runs_dir() / score["run_id"])
    row = {**score, "label": label, "task_set": "dev", "returncode": rc, "auditor": auditor, "sample": sample,
           "source_run": run_id, "fresh_calls": n, "fresh_tokens": tok, "wall_seconds": round(time.time() - t0, 1)}
    out.mkdir(parents=True, exist_ok=True)
    with (out / "scores.jsonl").open("a") as f:
        f.write(json.dumps(row) + "\n")
    return row


def _subprocess_run_one(run_id: str, auditor: str, sample: str, env: dict) -> dict | None:
    cmd = [sys.executable, str(Path(__file__).resolve()), "run-one", "--run", run_id, "--auditor", auditor,
           "--sample", str(sample)]
    proc = subprocess.run(cmd, cwd=REPO_ROOT, env=env, capture_output=True, text=True, timeout=7200)
    label = LABEL_V1 if auditor == "v1" else label_v2(sample)
    rows = [r for r in read_rows() if r["label"] == label and r["source_run"] == run_id]
    if not rows:
        sys.stderr.write(f"{run_id} {auditor} s{sample}: no row (exit {proc.returncode})\n{proc.stderr[-3000:]}\n")
        return None
    return rows[-1]


# ---------------------------------------------------------------------------------------------- V1 selfcheck

def same_questions(a, b) -> bool:
    return [q.model_dump(mode="json") for q in a] == [q.model_dump(mode="json") for q in b]


def selfcheck() -> int:
    from clinforma.state import RunState

    check_env()
    env = {**os.environ, "CLAUDE_CLI": "/nonexistent/claude"}
    done = {r["source_run"] for r in read_rows() if r["label"] == LABEL_V1}
    bad = 0
    for run_id in RUNS:
        row = next((r for r in read_rows() if r["label"] == LABEL_V1 and r["source_run"] == run_id), None)
        if run_id not in done:
            row = _subprocess_run_one(run_id, "v1", "v1", env)
        if row is None:
            bad += 1
            continue
        src, st = source_state(run_id), RunState.load(runs_dir() / row["run_id"])
        checks = {"fresh_calls": row["fresh_calls"] == 0, "final_sha": sha(st.final_config) == sha(src.final_config),
                  "stopped": st.stopped == src.stopped, "questions": same_questions(st.questions, src.questions)}
        bad += not all(checks.values())
        info = {"spec_equal": st.spec.model_dump(mode="json") == src.spec.model_dump(mode="json"),
                "audit_patients_equal": [p.model_dump(mode="json") for p in st.audit_patients]
                == [p.model_dump(mode="json") for p in src.audit_patients],
                "tokens": [row["tokens"], (src.usage.get("total") or {}).get("tokens")]}
        print(f"{run_id}: {'ok' if all(checks.values()) else 'MISS'} {checks} {info} calls={row['calls']} "
              f"status={st.status} stopped={st.stopped}")
    print(f"selfcheck: {len(RUNS) - bad}/{len(RUNS)} runs replay dev-m8f exactly")
    return 1 if bad else 0


# ---------------------------------------------------------------------------------------------- V3 bench

def bench(samples: list[str], cap: int) -> int:
    check_env()
    env = dict(os.environ)
    if env.get("CLAUDE_CLI", "").startswith("/nonexistent"):
        sys.exit("the bench needs the real claude CLI (unset CLAUDE_CLI or set it to claude)")
    log = OUT / "bench.jsonl"
    OUT.mkdir(parents=True, exist_ok=True)
    total = sum(r["fresh_tokens"] for r in read_rows() if r["label"].startswith("adaptive-audit-v2-s")
                and r["sample"] in samples)
    for s in samples:
        for run_id in RUNS:
            if any(r["label"] == label_v2(s) and r["source_run"] == run_id for r in read_rows()):
                continue
            if STOP_FILE.exists():
                print(f"stop file {STOP_FILE} found: stopping before sample {s} {run_id}")
                return 3
            if total >= cap:
                print(f"bench cap {cap} reached ({total} fresh tokens): stopping before sample {s} {run_id}")
                return 2
            t0 = time.time()
            row = _subprocess_run_one(run_id, "v2", s, env)
            secs = round(time.time() - t0, 1)
            tok = row["fresh_tokens"] if row else 0
            total += tok
            rec = {"at": datetime.now().isoformat(timespec="seconds"), "sample": s, "source_run": run_id,
                   "run_id": row and row["run_id"], "returncode": row and row["returncode"], "seconds": secs,
                   "fresh_calls": row and row["fresh_calls"], "fresh_tokens": tok, "bench_fresh_tokens": total}
            with log.open("a") as f:
                f.write(json.dumps(rec) + "\n")
            print(json.dumps(rec), flush=True)
    return 0


# ---------------------------------------------------------------------------------------------- V4, V6 summary

def _demo(tools, config: str | None) -> Counter | None:
    if not config:
        return None
    res = tools.call("run_aces", {"config_yaml": config, "dataset": "demo", "max_rows": 100000})
    if not isinstance(res, dict) or not res.get("ok"):
        return None
    from clinforma.spec import parse_dt

    return Counter((int(r["subject_id"]), parse_dt(r["prediction_time"]).strftime("%Y-%m-%d %H:%M"),
                    bool(r["label"])) for r in res["rows"])


def _rows(tools, config: str, pats) -> list | None:
    from clinforma.audit import run_audit

    rep = run_audit(config, pats, tools)
    return [r.actual for r in rep.results] if rep.ok else None


def _wave_events_after_marker(trace: list[dict]) -> dict:
    i = next((k for k, r in enumerate(trace) if r["kind"] == "audit_wave"), None)
    if i is None:
        return {"marker": False}
    before = [r for r in trace[:i] if r["kind"] == "llm_call"]
    after = trace[i:]
    return {"marker": True, "fresh_before": sum(r.get("cached") is False for r in before),
            "questions_after": sum(r["kind"] in QUESTION_KINDS for r in after)}


def summarize(samples: list[str], min_samples: int = 2, include_incomplete: bool = False) -> int:
    """V4 and V6 on the given bench samples (the complete ones, unless ``include_incomplete``: a debugging aid)."""
    from clinforma.agents import workflow
    from clinforma.agents.schemas import AuditPatient
    from clinforma.state import RunState
    from clinforma.tools.client import ToolClient
    from clinforma.tools.lookup_codes import known_codes
    from clinforma.trace import read_trace
    from clinforma.variants.audit_v2 import rules as R
    from clinforma.variants.audit_v2.schemas import RecordPatient
    from clinforma.variants.audit_v2.wave import audit_records, to_audit_patient

    check_env()
    rows = read_rows()
    v1_rows = {r["source_run"]: r for r in rows if r["label"] == LABEL_V1}
    v2_rows = [r for r in rows if r["label"] in {label_v2(s) for s in samples}]
    complete, crashed = complete_samples(samples, v2_rows, _bench_log())
    used = samples if include_incomplete else complete
    crashed = [b for b in crashed if b["sample"] in used]
    sep = json.loads((FIXTURES / "separators.json").read_text())
    sep = {k: [AuditPatient.model_validate(p) for p in v] for k, v in sep.items()}
    per: list[dict] = []
    demo_cache: dict[str, Counter | None] = {}

    with ToolClient("local") as tools:
        ctx = type("RecordCtx", (), {"tools": tools})()

        def demo(cfg):
            k = sha(cfg)
            if k not in demo_cache:
                demo_cache[k] = _demo(tools, cfg)
            return demo_cache[k]

        def ref_of(task_id):
            return (REPO_ROOT / "eval" / "tasks" / "dev" / task_id / "reference.yaml").read_text()

        def separators(task_id, cfg):
            kind = SEPARATORS.get(task_id)
            if kind is None or cfg is None:
                return None
            ref, got = _rows(tools, ref_of(task_id), sep[kind]), _rows(tools, cfg, sep[kind])
            if ref is None or got is None:
                return {"kind": kind, "equal": None}
            return {"kind": kind, "equal": got == ref,
                    "differs": [f"{kind}{i}" for i, (a, b) in enumerate(zip(got, ref)) if a != b]}

        for r in sorted(v2_rows, key=lambda r: (samples.index(r["sample"]), RUNS.index(r["source_run"]))):
            if r["sample"] not in used:
                continue
            src = source_state(r["source_run"])
            run_dir = runs_dir() / r["run_id"]
            st = RunState.load(run_dir)
            detail = json.loads((run_dir / "audit_v2.json").read_text()) if (run_dir / "audit_v2.json").exists() else {}
            wave = (st.meta.get("auditor") or {}).get("wave") or {}
            v1r = v1_rows.get(r["source_run"], {})
            ev = _wave_events_after_marker(read_trace(run_dir))
            v1_cfg = src.final_config
            changed = sha(st.final_config) != sha(v1_cfg)
            attempts = wave.get("attempts") or []
            cands = detail.get("candidates") or {}
            pats = [RecordPatient.model_validate(p) for p in (detail.get("writer") or {}).get("patients", [])]
            agree = None
            if pats:  # the patients as the wave ran them (unknown static codes dropped)
                run_pats, _ = workflow.drop_unknown_static([to_audit_patient(p) for p in pats], known_codes())
                rep = audit_records(ctx, ref_of(src.task_id), run_pats)
                if rep.ok:
                    actual = {x.index: x.actual for x in rep.results}
                    agree = [R.holds(actual[i], p) for i, p in enumerate(pats)]
            failing, verdicts = wave.get("failing") or [], wave.get("verdicts") or {}
            c_failing = [i for i in failing if pats[i].rule == "C"]
            c_bug = [i for i in c_failing if verdicts.get(str(i)) == "config_bug"]
            per.append({
                "sample": r["sample"], "task_id": src.task_id, "run_index": src.run_index, "run_id": r["run_id"],
                "source_run": r["source_run"], "returncode": r.get("returncode"), "status": st.status,
                "stopped": st.stopped, "outcome": wave.get("outcome"), "reason": wave.get("reason"),
                "rules": wave.get("rules"), "n_patients": wave.get("n_patients"),
                "records": [f"{p.rule}:{p.record}:{p.stay}" for p in pats], "failing": failing, "verdicts": verdicts,
                "attempts": attempts, "accepted": wave.get("outcome") == "repaired",
                "final_equals_v1": not changed, "final_sha": (sha(st.final_config) or "")[:12],
                "v1_sha": (sha(v1_cfg) or "")[:12],
                "v1_part": {"fresh_calls_before_wave": wave.get("fresh_calls_before_wave"),
                            "trace_fresh_before_marker": ev.get("fresh_before"), "marker": ev["marker"],
                            "v1_final_sha_equal": wave.get("v1_final_sha") == sha(src.final_config),
                            "v1_stopped": wave.get("v1_stopped"), "stopped_equal": wave.get("v1_stopped") == src.stopped,
                            "questions_equal": same_questions(st.questions, src.questions)},
                "questions_after_marker": ev.get("questions_after"),
                "spec_equal": st.spec.model_dump(mode="json") == src.spec.model_dump(mode="json"),
                "repair_rounds": st.repair_rounds, "rounds_plus_attempts": st.repair_rounds + len(attempts),
                "max_repair_rounds": (st.meta.get("caps") or {}).get("max_repair_rounds"),
                "demo_equal": r.get("demo_equal"), "hidden_pass": _hidden(r),
                "v1_demo_equal": v1r.get("demo_equal"), "v1_hidden_pass": _hidden(v1r),
                "demo_rows_equal_v1": (demo(st.final_config) == demo(v1_cfg)) if changed else True,
                "separators_v1": separators(src.task_id, v1_cfg),
                "separators_candidates": {a["candidate_sha"][:12]: separators(src.task_id, cands.get(a["candidate_sha"]))
                                          for a in attempts},
                "separators_final": separators(src.task_id, st.final_config) if changed else None,
                "reference_agreement": agree,
                "wave_tokens": wave.get("tokens"), "run_tokens": r.get("tokens"),
                "fresh_calls": r.get("fresh_calls"), "fresh_tokens": r.get("fresh_tokens"),
                "fresh_usd_list": fresh_usd(run_dir), "seconds": r.get("wall_seconds"),
                "mechanism": {"c_declared": bool((wave.get("rules") or {}).get("C")), "c_failing": c_failing,
                              "c_config_bug": c_bug, "accepted": wave.get("outcome") == "repaired"},
            })

    v1_check = []
    for run_id in RUNS:
        v = v1_rows.get(run_id)
        if v is None:
            v1_check.append({"source_run": run_id, "ok": False, "why": "no v1 replay row"})
            continue
        src, st = source_state(run_id), RunState.load(runs_dir() / v["run_id"])
        c = {"source_run": run_id, "fresh_calls": v["fresh_calls"],
             "final_sha_equal": sha(st.final_config) == sha(src.final_config), "stopped_equal": st.stopped == src.stopped,
             "questions_equal": same_questions(st.questions, src.questions),
             "status": v.get("status"), "demo_equal": v.get("demo_equal"), "hidden_pass": _hidden(v)}
        c["ok"] = c["fresh_calls"] == 0 and c["final_sha_equal"] and c["stopped_equal"] and c["questions_equal"]
        v1_check.append(c)

    bench_tokens = sum(r["fresh_tokens"] for r in v2_rows)
    items = inclusion(per, v1_check, used, crashed, min_samples)
    out = {"made": datetime.now().isoformat(timespec="seconds"), "samples": samples, "complete_samples": complete,
           "samples_used": used, "bench_fresh_tokens": bench_tokens, "bench_runs": len(v2_rows),
           "bench_seconds": round(sum(r.get("wall_seconds") or 0 for r in v2_rows), 1),
           "bench_fresh_usd_list": round(sum(fresh_usd(runs_dir() / r["run_id"]) for r in v2_rows), 4),
           "crashed": crashed, "v1_selfcheck": v1_check, "inclusion": items, "runs": per,
           "note": "In-sample design checks on development tasks (the rules were chosen from the W3 deviations); "
                   "never evidence."}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "summary.json").write_text(json.dumps(out, indent=1, default=str) + "\n")
    (OUT / "summary.md").write_text(markdown(out))
    print(markdown(out))
    return 0


def complete_samples(samples: list[str], rows: list[dict], log: list[dict]) -> tuple[list[str], list[dict]]:
    """The samples whose 8 runs were all attempted (a score row or a bench record: the cap or the stop file cut the
    others), and the attempts that left no score row (crashes)."""
    scored = {(r["sample"], r["source_run"]) for r in rows}
    tried = scored | {(b["sample"], b["source_run"]) for b in log}
    complete = [s for s in samples if all((s, run) in tried for run in RUNS)]
    crashed = [b for b in log if b["sample"] in samples and (b["sample"], b["source_run"]) not in scored]
    return complete, crashed


def _hidden(row: dict) -> bool | None:
    """Whether the config gave every hidden patient its expected rows (rows from before ``hidden_pass``: equal)."""
    return row.get("hidden_pass") if row.get("hidden_pass") is not None else row.get("hidden_equal")


def _bench_log() -> list[dict]:
    p = OUT / "bench.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.exists() else []


def _cell(p: dict) -> str:
    return f"s{p['sample']} {p['task_id']} r{p['run_index']}"


def inclusion(per: list[dict], v1_check: list[dict], used: list[str], crashed: list[dict], min_samples: int) -> dict:
    """I1-I5 on the samples used (I0 is the main session's to check)."""
    enough = len(used) >= min_samples
    i1_fail = [f"self-check {c['source_run']}" for c in v1_check if not c["ok"]] + [
        _cell(p) for p in per
        if not (p["v1_part"]["fresh_calls_before_wave"] == 0 and p["v1_part"]["trace_fresh_before_marker"] == 0
                and p["v1_part"]["v1_final_sha_equal"] and p["v1_part"]["stopped_equal"]
                and p["v1_part"]["questions_equal"])]
    i2_fail = [f"crashed (no score row): s{b['sample']} {b['source_run']}" for b in crashed]
    for p in per:
        why = []
        if (p["status"], p["stopped"], p["returncode"]) != ("done", "audit_pass", 0):
            why.append(f"status {p['status']}/{p['stopped']}, exit {p['returncode']}")
        if p["outcome"] is None or p["outcome"] in BAD_OUTCOMES:
            why.append(f"wave outcome {p['outcome']}")
        if not (p["v1_part"]["questions_equal"] and p["spec_equal"] and p["questions_after_marker"] == 0):
            why.append("a question or a spec field after the marker")
        if p["rounds_plus_attempts"] > (p["max_repair_rounds"] or 3):
            why.append(f"repair rounds plus attempts {p['rounds_plus_attempts']}")
        if p["outcome"] != "repaired" and not p["final_equals_v1"]:
            why.append(f"outcome {p['outcome']} but the config changed")
        i2_fail += [f"{_cell(p)}: {w}" for w in why]
    right = [p for p in per if (p["task_id"], p["run_index"]) in RIGHT_ON_FULL]
    harm = [p for p in right if p["accepted"] or not p["final_equals_v1"]]
    demo_changed = [p for p in per if not p["demo_rows_equal_v1"]]
    hidden_lost = [p for p in per if p["v1_hidden_pass"] and not p["hidden_pass"]]
    i3_fail = ([f"repair accepted on a run v1 got right: {_cell(p)}" for p in harm]
               + [f"demo rows differ from v1's: {_cell(p)}" for p in demo_changed]
               + [f"hidden patients lost: {_cell(p)}" for p in hidden_lost])
    mech = [p for p in per if (p["task_id"], p["run_index"]) == MECHANISM]
    mech_ok = [p for p in mech if p["mechanism"]["c_declared"] and p["mechanism"]["c_config_bug"]
               and any(a["accepted"] and a["g1"] and a["g2"] and a["g3"] for a in p["attempts"])
               and p["accepted"] and (p["separators_final"] or {}).get("equal") is True
               and p["demo_equal"] is True and p["hidden_pass"] is True]
    need = 2 if len(used) >= 3 else len(used)
    waves = [p["wave_tokens"] or 0 for p in per]
    mean_wave = statistics.mean(waves) if waves else 0
    i5_fail = ([f"wave tokens {p['wave_tokens']} > {WAVE_CAP}: {_cell(p)}" for p in per
                if (p["wave_tokens"] or 0) > WAVE_CAP]
               + ([f"mean wave tokens {mean_wave:.0f} > {MEAN_WAVE_CAP}"] if mean_wave > MEAN_WAVE_CAP else [])
               + [f"run tokens {p['run_tokens']} >= {RUN_CAP}: {_cell(p)}" for p in per
                  if (p["run_tokens"] or 0) >= RUN_CAP])
    ok = enough
    return {
        "samples_used": used, "enough_samples": enough, "min_samples": min_samples,
        "I0": {"pass": None, "note": "the main session's to check: the tag exists before run 0's formal batch starts; "
                                     "the decision and the bench summary are logged before any run-0 output is "
                                     "opened; nothing from audit-v2 is in the run-0 checkout"},
        "I1": {"pass": ok and not i1_fail, "failures": i1_fail,
               "numbers": {"selfcheck_ok": f"{sum(c['ok'] for c in v1_check)}/{len(v1_check)}",
                           "v1_part_ok": f"{len(per) - sum(1 for f in i1_fail if not f.startswith('self-check'))}"
                                         f"/{len(per)}"}},
        "I2": {"pass": ok and not i2_fail, "failures": i2_fail,
               "numbers": {"runs": len(per), "crashed": len(crashed),
                           "outcomes": dict(Counter(str(p["outcome"]) for p in per)),
                           "max_rounds_plus_attempts": max((p["rounds_plus_attempts"] for p in per), default=0)}},
        "I3": {"pass": ok and not i3_fail, "failures": i3_fail,
               "numbers": {"right_runs": len(right), "accepted_or_changed_on_right_runs": len(harm),
                           "demo_rows_differ": len(demo_changed), "hidden_lost": len(hidden_lost),
                           "changed_configs": sum(not p["final_equals_v1"] for p in per)}},
        "I4": {"pass": ok and need > 0 and len(mech_ok) >= need, "need": need,
               "numbers": {"samples": len(mech), "intended_path_and_reference_rows": len(mech_ok),
                           "per_sample": [{"sample": p["sample"], **p["mechanism"], "outcome": p["outcome"],
                                           "attempts": p["attempts"], "demo_equal": p["demo_equal"],
                                           "hidden_pass": p["hidden_pass"], "separators_final": p["separators_final"]}
                                          for p in mech]}},
        "I5": {"pass": ok and not i5_fail, "failures": i5_fail,
               "numbers": {"max_wave": max(waves, default=0), "mean_wave": round(mean_wave, 1),
                           "mean_wave_with_calls": round(statistics.mean([w for w in waves if w] or [0]), 1),
                           "max_run_total": max((p["run_tokens"] or 0 for p in per), default=0)}},
    }


def markdown(s: dict) -> str:
    inc = s["inclusion"]
    lines = ["# Auditor v2: dev bench summary", "",
             f"Made {s['made']}. Samples asked: {', '.join(s['samples']) or 'none'}; complete: "
             f"{', '.join(s['complete_samples']) or 'none'}; used: {', '.join(s['samples_used']) or 'none'}. "
             f"Bench: {s['bench_runs']} runs, {s['bench_fresh_tokens']} fresh tokens (list-price equivalent "
             f"${s['bench_fresh_usd_list']:.2f}; usd_billed 0 with the claude_code provider), {s['bench_seconds']} s of runs.",
             "", s["note"], "", "## Inclusion rule (I0-I5)", "", "| item | result | numbers |", "|---|---|---|"]
    for k in ("I0", "I1", "I2", "I3", "I4", "I5"):
        it = inc[k]
        res = "main session" if it["pass"] is None else ("pass" if it["pass"] else "FAIL")
        if k == "I0":
            nums = it["note"]
        elif k == "I4":
            nums = (f"{it['numbers']['intended_path_and_reference_rows']} of {it['numbers']['samples']} samples "
                    f"(need {it['need']})")
        else:
            nums = json.dumps(it.get("numbers", {}), default=str)
        lines.append(f"| {k} | {res} | {nums} |")
    for k in ("I1", "I2", "I3", "I5"):
        for f in inc[k].get("failures", []):
            lines.append(f"- {k}: {f}")
    lines += ["", "## Flag-off self-check (V1)", "",
              "| run | fresh calls | final sha | stopped | questions | v1 status | demo= | hidden pass |",
              "|---|---|---|---|---|---|---|---|"]
    for c in s["v1_selfcheck"]:
        lines.append(f"| {c['source_run'][16:]} | {c.get('fresh_calls')} | {c.get('final_sha_equal')} | "
                     f"{c.get('stopped_equal')} | {c.get('questions_equal')} | {c.get('status')} | "
                     f"{c.get('demo_equal')} | {c.get('hidden_pass')} |")
    lines += ["", "## Runs", "",
              "Attempts: n:demo_ok,g1,g2,g3 (* accepted). Separators: R0-R4 or M0-M5 against the dev reference "
              "(v1's config / the final config when it changed). Reference agreement: record patients whose "
              "statements hold under the dev reference.", "",
              "| s | task | r | outcome | rules | records | failing | verdicts | attempts | final = v1 | demo rows = v1 "
              "| demo= | hidden pass | separators v1 / final | ref. agreement | wave tokens | fresh before |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for p in s["runs"]:
        rules = "".join(k for k, v in (p["rules"] or {}).items() if v) or "-"
        att = "; ".join(f"{a['n']}:{int(a['demo_ok'])}{int(a['g1'])}{int(a['g2'])}{int(a['g3'])}"
                        + ("*" if a["accepted"] else "") for a in p["attempts"] or []) or "-"
        sv = (p["separators_v1"] or {}).get("equal", "-") if p["separators_v1"] else "-"
        sf = (p["separators_final"] or {}).get("equal") if p["separators_final"] else "-"
        agree = p["reference_agreement"]
        ag = f"{sum(agree)}/{len(agree)}" if agree is not None else "-"
        verdicts = ", ".join(f"{k}:{v}" for k, v in (p["verdicts"] or {}).items()) or "-"
        lines.append(f"| {p['sample']} | {p['task_id']} | {p['run_index']} | {p['outcome']} | {rules} | "
                     f"{', '.join(p['records']) or '-'} | {p['failing'] or '-'} | {verdicts} | {att} | "
                     f"{p['final_equals_v1']} | {p['demo_rows_equal_v1']} | {p['demo_equal']} | {p['hidden_pass']} | "
                     f"{sv} / {sf} | {ag} | {p['wave_tokens']} | {p['v1_part']['fresh_calls_before_wave']} |")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------------------------- V5

def changed(out: Path, samples: list[str]) -> int:
    """A batch folder holding only the bench rows whose final config differs from v1's (for fullscore export)."""
    from clinforma.state import RunState

    check_env()
    rows = [r for r in read_rows() if r["label"] in {label_v2(s) for s in samples}]
    keep = []
    for r in rows:
        st, src = RunState.load(runs_dir() / r["run_id"]), source_state(r["source_run"])
        if sha(st.final_config) != sha(src.final_config):
            keep.append(r)
    if out.exists() and any(out.iterdir()):
        sys.exit(f"{out} exists and is not empty")
    out.mkdir(parents=True, exist_ok=True)
    (out / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in keep))
    for r in keep:  # what `fullscore apply` reads (CLINFORMA_RUNS_DIR=<out>/runs), without the demo rows it holds
        state = json.loads((runs_dir() / r["run_id"] / "state.json").read_text())
        for c in state.get("configs") or []:
            if isinstance(c.get("demo"), dict):
                c["demo"].pop("first_rows", None)
        dest = out / "runs" / r["run_id"] / "state.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(state, indent=1) + "\n")
    print(f"{len(keep)} of {len(rows)} bench rows changed the final config: {out / 'scores.jsonl'} (states: "
          f"{out / 'runs'})")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    one = sub.add_parser("run-one")
    one.add_argument("--run", required=True, choices=RUNS)
    one.add_argument("--auditor", required=True, choices=["v1", "v2"])
    one.add_argument("--sample", required=True)
    sub.add_parser("selfcheck")
    b = sub.add_parser("bench")
    b.add_argument("--samples", default="0,1,2")
    b.add_argument("--cap", type=int, default=BENCH_CAP)
    s = sub.add_parser("summarize")
    s.add_argument("--samples", default="0,1,2")
    s.add_argument("--min-samples", type=int, default=2)
    s.add_argument("--include-incomplete", action="store_true", help="debugging aid: also use incomplete samples")
    c = sub.add_parser("changed")
    c.add_argument("--out", required=True)
    c.add_argument("--samples", default="0,1,2")
    a = ap.parse_args(argv)
    samples = [x.strip() for x in getattr(a, "samples", "").split(",") if x.strip()]
    if a.cmd == "run-one":
        row = run_one(a.run, a.auditor, a.sample)
        print(json.dumps({k: row.get(k) for k in ("run_id", "label", "status", "stopped", "returncode", "fresh_calls",
                                                  "fresh_tokens")}))
        return 0
    if a.cmd == "selfcheck":
        return selfcheck()
    if a.cmd == "bench":
        return bench(samples, a.cap)
    if a.cmd == "summarize":
        return summarize(samples, a.min_samples, a.include_incomplete)
    return changed(Path(a.out), samples)


if __name__ == "__main__":
    sys.exit(main())
