"""Run one system on one task (or on a request typed by a person).

    python -m clinforma.run --system single --task eval/tasks/dev/hf_readmission_30d
    python -m clinforma.run --system adaptive --request "Predict 30-day readmission ..."   # you answer questions
    python -m clinforma.run --system single-aligned --task eval/tasks/dev/hf_readmission_30d   # the ablation arm

With ``--task``, questions go to the simulated user and the run is scored. Traces and the final state
are written to ``results/runs/<run_id>/``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from clinforma.agents.questions import NO_PREFERENCE
from clinforma.agents.schemas import QuestionDraft
from clinforma.llm import LLMConfig
from clinforma.eval.simulated_user import USER_MODES
from clinforma.state import SYSTEMS, Caps


class ConsoleUser:
    """Asks a person at the terminal."""

    def ask(self, q: QuestionDraft) -> str:
        print(f"\n[question about {q.key}] {q.question}")
        print(f"  example patient: {q.patient.note}")
        for ev in q.patient.events:
            print(f"    {ev.time or '(static)':16}  {ev.code}" + (f" = {ev.value}" if ev.value is not None else ""))
        for i, (alt, out) in enumerate(zip(q.alternatives, q.outcomes), 1):
            print(f"  {i}. {alt}  -> this patient is {out}")
        ans = input("your answer (Enter = no preference): ").strip()
        return ans or NO_PREFERENCE


def progress_printer(rec: dict) -> None:
    k = rec.get("kind")
    t = f"[{rec.get('elapsed_s', 0):7.1f}s]"
    if k == "llm_call":
        u = rec.get("usage", {})
        print(f"{t} llm {rec.get('role')}: {rec.get('schema')} ({u.get('tokens')} tok{', cached' if rec.get('cached') else ''})")
    elif k == "tool_step":
        print(f"{t}   step {rec.get('step')}: {rec.get('action')} - {str(rec.get('thought'))[:100]}")
    elif k in ("question", "answer", "question_rejected"):
        what = rec.get("answer") or rec.get("reason") or (rec.get("question") or {}).get("question")
        print(f"{t} {k} [{rec.get('key')}]: {str(what)[:160]}")
    elif k == "node":
        print(f"{t} node {rec.get('node')}: {rec.get('summary')}")
    elif k == "audit":
        print(f"{t} audit round {rec.get('round')}: {rec.get('passed')}/{rec.get('total')} pass")
    elif k == "run_end":
        print(f"{t} run end: {rec.get('status')} ({rec.get('stopped')}) {rec.get('error') or ''}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m clinforma.run", description=__doc__.splitlines()[0])
    ap.add_argument("--system", choices=SYSTEMS, required=True,
                    help="single, fixed or adaptive (the compared systems), or single-aligned (an ablation: the "
                         "single agent with the multi-agent systems' general improvements)")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--task", help="task folder (eval/tasks/dev/<id>)")
    src.add_argument("--request", help="a request typed by a person (questions are asked at the terminal)")
    ap.add_argument("--provider", choices=["claude_code", "gemini"])
    ap.add_argument("--model")
    ap.add_argument("--effort")
    ap.add_argument("--run-index", type=int, default=0)
    ap.add_argument("--token-cap", type=int, default=None)
    ap.add_argument("--max-questions", type=int, default=4)
    ap.add_argument("--max-repair-rounds", type=int, default=None)
    ap.add_argument("--tools", choices=["mcp", "local"], default=None, help="tool transport (default: TOOLS_BACKEND or mcp)")
    ap.add_argument("--user", choices=USER_MODES, default="hidden-spec",
                    help="with --task: the simulated user answers from the hidden spec (default), or answers every "
                         "question with 'no preference' (the no-answers ablation)")
    ap.add_argument("--notes", choices=["specialist"], default=None,
                    help="single agent only: also give it every note of the planner and the specialists (the "
                         "knowledge-matched ablation)")
    ap.add_argument("--no-cache", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--json", action="store_true", help="print the score as JSON")
    ap.add_argument("--score-out", help="also write the score (without per-patient details) to this JSON file")
    a = ap.parse_args(argv)
    if a.notes and a.system != "single":
        ap.error("--notes: only the single agent takes notes")

    import os

    from clinforma.orchestrator import run_system

    cfg = LLMConfig.from_env(provider=a.provider, model=a.model, effort=a.effort)
    caps = Caps(max_questions=a.max_questions, **({"token_cap": a.token_cap} if a.token_cap else {}),
                **({"max_repair_rounds": a.max_repair_rounds} if a.max_repair_rounds is not None else {}))
    tools_backend = a.tools or os.environ.get("TOOLS_BACKEND", "mcp")
    listeners = [] if a.quiet else [progress_printer]
    if a.task:
        from clinforma.eval.check_task import load_task
        from clinforma.eval.scorer import score_run
        from clinforma.eval.simulated_user import SimulatedUser

        task = load_task(a.task)
        heldout = "heldout" in Path(a.task).resolve().parts
        user = SimulatedUser(task.hidden_spec, informative=a.user == "hidden-spec")
        state = run_system(a.system, task.request, user=user, llm_cfg=cfg, caps=caps, task_id=task.task_id,
                           run_index=a.run_index, use_cache=not a.no_cache, tools_backend=tools_backend,
                           listeners=listeners, **({"notes": a.notes} if a.notes else {}))
        score = score_run(task, state)
        out_dir = Path(state.meta["run_dir"])
        (out_dir / "score.json").write_text(score.model_dump_json(indent=1))
        if a.score_out:
            Path(a.score_out).parent.mkdir(parents=True, exist_ok=True)
            Path(a.score_out).write_text(score.model_dump_json(indent=1, exclude={"details"}))
        if a.json:
            d = score.model_dump()
            if heldout:
                d.pop("details", None)
            print(json.dumps(d, indent=1, default=str))
        else:
            print(f"\n{task.task_id} / {a.system}: {score.status.upper()}  "
                  f"(demo equal: {score.demo_equal}, hidden equal: {score.hidden_equal}, jaccard: {score.jaccard})")
            print(f"questions: {score.asked} -> recall {score.recall}, precision {score.precision}")
            print(f"audit: n={score.audit_n}, agree={score.audit_agree}, repaired={score.repaired}, regressed={score.regressed}")
            print(f"cost: {score.tokens} tokens ({score.tokens_in} in / {score.tokens_out} out), {score.calls} calls, "
                  f"${score.usd_list:.3f} list (${score.usd_billed:.3f} billed), {score.seconds:.0f}s")
            if not heldout and score.details.get("hidden_diffs"):
                for sid, d in score.details["hidden_diffs"].items():
                    print(f"  hidden {sid}: {d}")
            print(f"run folder: {out_dir}")
        return 0 if state.status == "done" else 1
    state = run_system(a.system, a.request, user=ConsoleUser(), llm_cfg=cfg, caps=caps, run_index=a.run_index,
                       use_cache=not a.no_cache, tools_backend=tools_backend, listeners=listeners,
                       **({"notes": a.notes} if a.notes else {}))
    print("\nFinal config:\n" + (state.final_config or "(none)"))
    return 0 if state.status == "done" else 1


if __name__ == "__main__":
    sys.exit(main())
