"""Orchestrator (brief §4.4): one RunState, three routing policies over the same node functions.

A run goes until it finishes; questions block on the user channel (the simulated user in
evaluation, the demo UI otherwise). The state is checkpointed after every node, and the LLM
cache makes re-running an interrupted run cheap: it replays from the cache up to where it stopped.
"""

from __future__ import annotations

import secrets
import subprocess
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from clinforma import prompts
from clinforma.agents.questions import QuestionDesk, UserChannel
from clinforma.agents.toolkit import Context, best_config
from clinforma.llm import Budget, BudgetExceeded, LLMClient, LLMConfig, LLMError, SpendCapReached
from clinforma.paths import REPO_ROOT, runs_dir
from clinforma.spec import TaskSpec
from clinforma.state import SYSTEMS, Caps, RunState
from clinforma.tools.client import ToolClient
from clinforma.tools.lookup_codes import known_codes
from clinforma.trace import Trace


def _policies() -> dict[str, tuple[Callable[[Context], None], list[str]]]:
    from clinforma.agents import single_agent

    pol = {"single": (single_agent.run_single, single_agent.PROMPTS)}
    try:
        from clinforma.agents import workflow
    except ImportError:  # M8
        return pol
    from clinforma.agents import single_aligned

    pol["fixed"] = (workflow.run_fixed, workflow.all_prompt_names())
    pol["adaptive"] = (workflow.run_adaptive, workflow.all_prompt_names())
    # the ablation arm: the single agent with the multi-agent systems' general improvements (its own cache scope)
    pol["single-aligned"] = (single_aligned.run_single_aligned, single_aligned.PROMPTS)
    return pol


def git_commit() -> str:
    try:
        sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True,
                             timeout=10).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=REPO_ROOT,
                               capture_output=True, text=True, timeout=10).stdout.strip()
        return sha + ("-dirty" if dirty else "")
    except Exception:
        return "unknown"


def new_run_id(system: str, task_id: str | None, run_index: int = 0) -> str:
    return f"{datetime.now():%Y%m%d-%H%M%S}-{system}-{task_id or 'adhoc'}-r{run_index}-{secrets.token_hex(2)}"


def _tool_record(rec: dict) -> dict:
    """Keep tool-call trace records small: the demo rows are summarised elsewhere."""
    out = dict(rec)
    res = out.get("result")
    if isinstance(res, dict) and "matches" in res:
        out["result"] = {**res, "matches": res["matches"][:40]}
    return out


def run_system(system: str, request: str, *, user: UserChannel, llm_cfg: LLMConfig | None = None,
               caps: Caps | None = None, task_id: str | None = None, run_index: int = 0, use_cache: bool = True,
               tools_backend: str = "mcp", run_dir: str | Path | None = None, backend=None,
               listeners: list[Callable[[dict], None]] | None = None, notes: str | None = None) -> RunState:
    """Run one system on one request and return the final state (also saved in ``run_dir``).

    ``notes="specialist"`` (single agent only) is the knowledge-matched ablation: the single agent's prompt also
    carries every note of the planner and the specialists (``prompts.specialist_notes``)."""
    policies = _policies()
    if system not in policies:
        raise ValueError(f"unknown or unavailable system {system!r}; choose from {sorted(policies)} (all: {SYSTEMS})")
    if notes is not None and (notes not in prompts.NOTES_MODES or system != "single"):
        raise ValueError(f"notes={notes!r}: only the single agent takes notes, one of {prompts.NOTES_MODES}")
    policy, prompt_names = policies[system]
    if notes:
        prompt_names = [*prompt_names, *(n for n in prompts.NOTES_SOURCES if n not in prompt_names)]
    caps = caps or Caps()
    llm_cfg = llm_cfg or LLMConfig.from_env()
    run_id = new_run_id(system, task_id, run_index)
    run_dir = Path(run_dir) if run_dir else runs_dir() / run_id
    trace = Trace(run_dir)
    for listener in listeners or []:
        trace.listeners.append(listener)
    budget = Budget(caps.token_cap)
    llm = LLMClient(llm_cfg, budget=budget, trace=trace, use_cache=use_cache, run_index=run_index,
                    cache_scope=system, backend=backend)
    meta = {"llm": llm.describe(), "caps": caps.model_dump(), "tools_backend": tools_backend,
            "prompts": prompts.hashes(prompt_names), "git_commit": git_commit(),
            "started": datetime.now().isoformat(timespec="seconds"), "run_dir": str(run_dir)}
    if notes:
        meta["notes"] = notes
    state = RunState(run_id=run_id, system=system, request=request, task_id=task_id, run_index=run_index,
                     spec=TaskSpec(request=request), meta=meta)
    tools = ToolClient(tools_backend, on_call=lambda rec: trace.event("tool_call", **_tool_record(rec)))
    desk = QuestionDesk(user, caps.max_questions, known_codes=known_codes(), trace=trace)
    ctx = Context(llm=llm, tools=tools, desk=desk, trace=trace, caps=caps, state=state, run_dir=run_dir)
    trace.event("run_start", run_id=run_id, system=system, task_id=task_id, request=request, meta=meta)
    t0 = time.perf_counter()
    spend_error = None
    try:
        policy(ctx)
        state.status = "done"
    except BudgetExceeded as e:
        state.status, state.stopped, state.error = "done", "budget", str(e)
    except SpendCapReached as e:
        state.status, state.stopped, state.error = "failed", "spend_cap", str(e)
        spend_error = e
    except LLMError as e:
        state.status, state.stopped, state.error = "failed", "error", f"{type(e).__name__}: {e}"[:2000]
    except Exception as e:  # keep the trace and state for debugging, then re-raise programming errors
        state.status, state.stopped, state.error = "failed", "crash", f"{type(e).__name__}: {e}"[:2000]
        ctx.sync()
        trace.event("run_end", status=state.status, stopped=state.stopped, error=state.error)
        tools.close()
        raise
    finally:
        if state.final_config is None:
            state.final_config = best_config(state)
        state.seconds = time.perf_counter() - t0
    ctx.sync()
    trace.event("run_end", status=state.status, stopped=state.stopped, error=state.error,
                usage=budget.to_dict(), seconds=round(state.seconds, 2))
    tools.close()
    if spend_error is not None:
        raise spend_error
    return state
