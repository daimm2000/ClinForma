"""The single-agent baseline (brief §4.4): one agent with all tools and the same spec schema.

It writes its own test patients and repairs its own config, under the same caps as the other systems:
the shared question cap, the token cap, and 1 + max_repair_rounds calls of ``test_config``.
"""

from __future__ import annotations

import time

from clinforma import prompts
from clinforma.agents import codesets
from clinforma.agents.questions import coverage_problems, user_source_problems
from clinforma.agents.schemas import SingleAgentFinal
from clinforma.agents.toolkit import Context, ask_tool, lookup_tool, run_config_tool, run_on_demo, test_config_tool
from clinforma.spec import FieldSource, FieldStatus

ROLE = "single"
PROMPTS = ["single_agent", "data_guide", "aces_guide"]


def task_prompt(request: str) -> str:
    return f"# Request\n{request.strip()}"


def apply_spec(ctx: Context, final: SingleAgentFinal, decided_by: str) -> None:
    for fv in final.spec:
        ctx.state.spec.set(fv.key, fv.value, status=FieldStatus.CONFIRMED, source=FieldSource(fv.source),
                           decided_by="user" if fv.source == "user" else decided_by,
                           rationale=fv.rationale, evidence=fv.evidence)


def final_coverage(ctx: Context, final: SingleAgentFinal) -> list[str]:
    """The planner's and specialists' rule, for the single agent: every key settled with a usual definition was
    asked about or has a not_asked reason; 'question budget' holds only once the shared cap is used up."""
    asked = ctx.desk.asked_keys()
    must = [fv.key for fv in final.spec if fv.source == "default" and fv.key not in asked]
    return user_source_problems(final.spec, set(asked)) + coverage_problems(
        asked, final.not_asked, must, ctx.caps.max_questions,
        ask_hint=f"ask the user with ask_user ({ctx.desk.remaining} questions left)")


def run_single(ctx: Context) -> None:
    t0 = time.perf_counter()
    tools = [
        lookup_tool(ctx),
        run_config_tool(ctx, ROLE),
        test_config_tool(ctx, ROLE, max_calls=1 + ctx.caps.max_repair_rounds),
        ask_tool(ctx, ROLE),
    ]

    linted: set[str] = set()

    def accept(final: SingleAgentFinal) -> str | None:
        if not ctx.state.audit_reports:
            return ("run test_config on your test patients at least once before you finish (step 5); "
                    "the config was not recorded")
        errs = final_coverage(ctx, final)
        if errs:
            return "; ".join(errs)
        demo = run_on_demo(ctx, final.config_yaml, ROLE, "finish")
        ctx.sync()
        if not demo.get("ok"):
            return f"the config does not run on the demo data: {demo.get('error')}"
        new = [p for p in codesets.vacuous_bound_problems(final.config_yaml) if p not in linted]
        if new:  # the shared lint (r2), shown once: finishing again keeps the config
            linted.update(new)
            ctx.trace.event("lint", by="code", problems=new)
            return "Code checked your config: " + "; ".join(new) + " (finish again to keep it as it is)"
        return None

    extra = prompts.specialist_notes() if ctx.state.meta.get("notes") == "specialist" else ""
    res = ctx.llm.tool_loop(ROLE, prompts.system_prompt("single_agent", extra=extra), task_prompt(ctx.state.request),
                            tools, SingleAgentFinal, max_steps=ctx.caps.max_tool_steps, accept=accept)
    final = res.final
    if final.not_asked:
        ctx.trace.event("not_asked", by=ROLE, items=[n.model_dump() for n in final.not_asked])
    apply_spec(ctx, final, ROLE)
    ctx.state.final_config = final.config_yaml
    ctx.state.stopped = res.stopped
    ctx.state.meta["summary"] = final.summary
    ctx.node(ROLE, f"{len(res.steps)} steps, stopped by {res.stopped}", seconds=time.perf_counter() - t0)
