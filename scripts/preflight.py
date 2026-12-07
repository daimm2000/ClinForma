"""Pre-demo checks (brief §8): run 30 minutes before the slot.

    python scripts/preflight.py              # everything, including one tiny live LLM call
    python scripts/preflight.py --no-llm     # offline checks only
    python scripts/preflight.py --provider claude_code   # the live call on Claude instead of the demo's Gemini

Checks Python and the pinned packages, the demo data and vocabulary, ACES on the heart-failure reference
config, the MCP server and its three tools, the demo's LLM provider and model (one tiny structured call; the
demo runs on Gemini unless CLINFORMA_DEMO_PROVIDER says otherwise), the
Streamlit app and the saved replay. Prints one line per check; exits 1 if any check fails.
"""

from __future__ import annotations

import argparse
import importlib.metadata as md
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

PINS = {"es-aces": "0.8.2", "mcp": "2.3.0", "streamlit": "1.68.0"}
HF_TASK = ROOT / "eval" / "tasks" / "dev" / "hf_readmission_30d"
REPLAY = ROOT / "demo" / "replays" / "hf_adaptive_gemini"  # the fallback for the talk (a Gemini run through the demo page, Dec 7)

results: list[tuple[str, bool, str]] = []
PROVIDER = "gemini"  # the live call's provider; main() sets it to the demo's


def check(name: str):
    def deco(fn):
        def run(*a, **kw):
            t0 = time.time()
            try:
                ok, msg = fn(*a, **kw)
            except Exception as e:  # a failed check must not stop the others
                ok, msg = False, f"{type(e).__name__}: {e}"
            results.append((name, ok, f"{msg} ({time.time() - t0:.1f}s)"))
            print(f"[{'PASS' if ok else 'FAIL'}] {name}: {msg}", flush=True)
        return run
    return deco


@check("python")
def c_python():
    v = sys.version_info
    return (v < (3, 14), f"{v.major}.{v.minor}.{v.micro} (must be below 3.14)")


@check("packages")
def c_packages():
    bad = []
    for pkg, want in PINS.items():
        try:
            have = md.version(pkg)
        except md.PackageNotFoundError:
            have = "missing"
        if have != want:
            bad.append(f"{pkg} {have} (want {want})")
    return (not bad, "; ".join(bad) or ", ".join(f"{k} {v}" for k, v in PINS.items()))


@check("demo data")
def c_data():
    from clinforma.paths import demo_data_path, vocab_path

    missing = [str(p.relative_to(ROOT)) for p in (demo_data_path(), vocab_path()) if not p.exists()]
    if missing:
        return False, f"missing {', '.join(missing)}: run bash scripts/build_demo_data.sh"
    return True, f"{demo_data_path().relative_to(ROOT)} and {vocab_path().relative_to(ROOT)}"


@check("ACES on the demo data")
def c_aces():
    from clinforma.eval.check_task import load_task
    from clinforma.tools.aces_runner import run_aces

    task = load_task(HF_TASK)
    res = run_aces(task.reference_yaml, "demo")
    if not res.get("ok"):
        return False, str(res.get("error"))[:300]
    return (res["n_rows"] == 81 and res["n_positive"] == 21,
            f"heart-failure reference: {res['n_rows']} samples, {res['n_positive']} positive (expected 81, 21)")


@check("MCP server")
def c_mcp():
    from clinforma.tools.client import ToolClient

    with ToolClient("mcp", timeout_s=60) as tc:
        tools = sorted(tc.list_tools())
        res = tc.call("lookup_codes", {"query": "creatinine", "limit": 3})
    want = ["build_timeline", "lookup_codes", "run_aces"]
    ok = tools == want and res.get("total_matches", 0) > 0
    return ok, f"tools {tools}; lookup 'creatinine': {res.get('total_matches')} matches"


@check("LLM")
def c_llm():
    from pydantic import BaseModel

    from clinforma.llm import Budget, LLMClient, LLMConfig
    from clinforma.trace import Trace

    cfg = LLMConfig.from_env(provider=PROVIDER)
    if cfg.provider == "claude_code" and not shutil.which(cfg.claude_cli or "claude"):
        return False, f"claude CLI not found ({cfg.claude_cli})"

    class Ping(BaseModel):
        word: str

    client = LLMClient(cfg, budget=Budget(None), trace=Trace(None), use_cache=False)
    out = client.structured("preflight", "Reply with the word asked for.", "Return word = 'ready'.", Ping)
    return out.word.strip().lower() == "ready", f"{cfg.provider} / {cfg.model} (effort {cfg.effort}) replied {out.word!r}"


@check("demo app")
def c_app():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(ROOT / "demo" / "app.py"), default_timeout=60).run()
    if at.exception:
        return False, str(at.exception)[:300]
    return True, "the live page loads"


@check("replay")
def c_replay():
    from clinforma.live import load_replay

    if not (REPLAY / "state.json").exists():
        return False, f"no saved replay at {REPLAY.relative_to(ROOT)} (save one with python -m clinforma.live save)"
    rep = load_replay(REPLAY)
    return (rep.state.final_config is not None and len(rep.events) > 0,
            f"{REPLAY.relative_to(ROOT)}: {rep.state.system}, {len(rep.events)} events, recorded {rep.recorded}")


@check("git")
def c_git():
    out = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT, capture_output=True,
                         text=True).stdout.strip()
    head = subprocess.run(["git", "log", "-1", "--format=%h %s"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    return True, f"HEAD {head}" + (" (uncommitted changes)" if out else "")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--no-llm", action="store_true", help="skip the live LLM call")
    ap.add_argument("--provider", choices=["gemini", "claude_code"], default=None,
                    help="the provider of the live call (default: the demo's, CLINFORMA_DEMO_PROVIDER or gemini)")
    a = ap.parse_args()
    global PROVIDER
    from clinforma.demo_ui import demo_provider

    PROVIDER = a.provider or demo_provider()
    c_python()
    c_packages()
    c_data()
    c_aces()
    c_mcp()
    if not a.no_llm:
        c_llm()
    c_app()
    c_replay()
    c_git()
    failed = [n for n, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed" + (f"; FAILED: {', '.join(failed)}" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
