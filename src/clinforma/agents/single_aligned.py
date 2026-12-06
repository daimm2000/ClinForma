"""The `single-aligned` ablation arm: the single agent with the general improvements that only the multi-agent
systems (fixed, adaptive) received after r1, adapted to one agent that owns every field.

The plain single agent (single_agent.py) is the proposal's baseline and stays as it is (tests/test_single_unchanged.py).
This arm has its own module, prompt files and schemas, and calls the team's rules (workflow, catalogue, codesets,
team_checks) without changing them, so that the three existing systems replay from the response cache. Same model,
tools, token cap, question cap, test_config cap and tool steps as the single agent; LLMs propose, code decides.

What is ported, and where the agent meets it:

- r2 hand-off: an answer to a `codes.<concept>` question is turned into demo codes with lookup_codes by a resolve
  call of the agent (prompts/resolve.md, ``ResolveOut``; code checks every entry and the same-description twins,
  ``codesets.entry_problems`` and ``twin_problems``); the ask_user result gives them as the codes to use exactly. At
  finish code checks the config against them (``codesets.conformance_problems``, in ``workflow.config_checks``).
- r3 P1, the decision catalogue: one structured call tags the request's shape (``ShapeOut``, triage's shape tags);
  code lists the items that apply (``catalogue.applicable``) and renders them in the task. At finish every item must
  be asked about (under its key, or with ``item`` set), settled by a quote of the request that code finds
  (``settled``, ``catalogue.settles``), or set aside for 'question budget' once the question cap is used up; a reason
  that no label depends on it is refused. The extra-question rule: a checklist question about a small group of stays
  (tier 3: hospice, transfer, against-advice) is an extra draft, queued and asked only at the agent's finish if a
  question slot remains, at most ``workflow.MAX_EXTRA_ASKED`` per run, as the team asks extras after every first
  draft; it covers its item either way.
- r3 P2: the no-preference keep rule (``workflow.apply_answer`` on every answer) and code's removal of a vacuous value
  bound (``workflow.settle_bounds``) on every config the agent tests and on its final config.
- r3 P3: the window checks (``team_checks``: L1 strict, L2 and L3 advice) with the code-set lints, at finish, where
  the team's implementer meets them (``workflow.config_checks``): each shown once, and L1 once more when it is kept
  without words of the request or an answer (``kept``).
- r3 P4: the team conventions (prompts/team_conventions.md) in the agent's system prompt.

Not ported: the specialist profiles and notes (the `single-notes` arm), and what only makes sense with several
agents: the proposal fallback, the question tiers and round-robin across proposers, and a proposer's limit of three
first drafts (this agent asks directly, so its allowance is the shared question cap, and checklist questions count
against it).
"""

from __future__ import annotations

import time

from pydantic import ValidationError

from clinforma import prompts
from clinforma.agents import catalogue, codesets, workflow
from clinforma.agents.questions import NO_PREFERENCE, RejectedQuestion, coverage_problems, user_source_problems
from clinforma.agents.schemas import QuestionDraft, ResolveOut, ShapeOut, SingleAlignedFinal, TeamQuestionDraft
from clinforma.agents.single_agent import task_prompt as plain_task_prompt
from clinforma.agents.toolkit import (
    ASK_DOC,
    Context,
    lookup_tool,
    parse_patients,
    run_config_tool,
    run_on_demo,
    test_config_tool,
)
from clinforma.llm import LLMError, LLMValidationError, Tool, ToolArgError, brief_error
from clinforma.spec import FieldSource, FieldStatus, match_key

ROLE = "single"            # every call is the single agent's own (its budget role, as in the plain arm)
SYSTEM = "single-aligned"
PROMPTS = ["single_agent", "single_aligned", "single_shape", "resolve", "team_conventions", "data_guide", "aces_guide"]

# resolve.md is written for a specialist; this arm's agent owns every code set and writes the config itself
RESOLVE_ROLE = {
    "{title}": "the single agent (you own every field)",
    "{domain}": "every decision of the task; here, the code sets the user answered",
    "{profile}": "",
    "The implementer writes the config from your codes": "You write the config from these codes later",
}
ADVICE_NOTE = ("Code checked your config against the codes that implement the user's answers (given with each "
               "answer), against the demo data and at the trigger's minute. These checks are advice: a predicate that "
               "serves another field, such as a broader outcome or a stay end, may match other codes. If your config "
               "is right, finish again with it unchanged.")
QUEUED_NOTE = ("Code asked your queued checklist questions, now that your other questions are done. The answers "
               "decide these fields: change your spec and config where they need it (test again if the config "
               "changes), and finish again.")
ASK_ITEM_DOC = ('\nargs may also carry "item": the id of the checklist item the question answers (a question under an '
                "item's key answers it too). A checklist question about hospice, transfer or against-advice discharges "
                "is queued: code asks it when you finish, if a question slot remains. An answer about a code set "
                "(`codes.<concept>`) comes back with the codes that implement it.")


# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------

def system_prompt() -> str:
    """The plain single agent's prompt with this arm's rules after its role and the team conventions after the
    guides, where the team's roles have them (workflow.sys_prompt)."""
    return "\n\n".join([prompts.load("single_agent"), prompts.load("single_aligned"),
                        *(prompts.load(g) for g in prompts.FULL_GUIDE), prompts.load("team_conventions"),
                        prompts.keys_text()])


def shape_system_prompt() -> str:
    return "\n\n".join([prompts.load("single_shape"), prompts.load("data_guide"), prompts.keys_text()])


def resolve_system_prompt() -> str:
    role = prompts.load("resolve")
    for old, new in RESOLVE_ROLE.items():
        role = role.replace(old, new)
    return "\n\n".join([role.strip(), prompts.load("data_guide"), prompts.load("team_conventions"),
                        prompts.keys_text()])


def render(items: list[catalogue.Item], cap: int) -> str:
    """The agent's checklist (catalogue.render, for one agent that asks directly within the shared cap)."""
    return "\n".join(
        ["# Your checklist (decisions that requests of this kind often leave open; code checks each)"]
        + [i.line() for i in items]
        + ["For each item, either ask the user about it with ask_user, under the key shown and with `item` set to "
           "the item's id, or, if the request's own words settle it, add {\"item\": the id, \"quote\": those words, "
           "copied exactly} to `settled` when you finish. A reason that no label depends on it is not accepted for "
           f"these items; 'question budget' holds only once all {cap} questions are used."])


def task_prompt(request: str, items: list[catalogue.Item], cap: int) -> str:
    s = plain_task_prompt(request)
    return s + "\n\n" + render(items, cap) if items else s


# ---------------------------------------------------------------------------
# The request's shape and the checklist (r3 P1)
# ---------------------------------------------------------------------------

def shape_record(out: ShapeOut) -> dict:
    """The tags as ``catalogue.applicable`` reads a triage record: every concept is the agent's own."""
    return {"concepts": [{**c.model_dump(), "owner": ROLE} for c in out.concepts], "called": [ROLE],
            "outcome_kind": out.outcome_kind, "predicts_at_discharge": out.predicts_at_discharge,
            "lab_value_concepts": list(out.lab_value_concepts)}


def node_shape(ctx: Context) -> list[catalogue.Item]:
    """Tag the request's shape (one structured call); code picks the checklist's items. A lab_value_concepts name
    that is not a concept is dropped by code after the retries (as triage's); a reply that never validates leaves
    the run without a checklist (traced) rather than failing it."""
    def problems(o: ShapeOut) -> list[str]:
        names = {c.name for c in o.concepts}
        bad = [n for n in o.lab_value_concepts if n not in names]
        return [f"lab_value_concepts must name concepts listed in concepts, not {', '.join(bad)}"] if bad else []

    def check(o: ShapeOut) -> None:
        errs = problems(o)
        if errs:
            raise ValueError("; ".join(errs))

    def fallback(o: ShapeOut, error: str) -> ShapeOut:
        names = {c.name for c in o.concepts}
        ctx.trace.event("shape_repaired", dropped=[n for n in o.lab_value_concepts if n not in names])
        return o.model_copy(update={"lab_value_concepts": [n for n in o.lab_value_concepts if n in names]})

    try:
        out = ctx.llm.structured(ROLE, shape_system_prompt(), plain_task_prompt(ctx.state.request), ShapeOut,
                                 check=check, fallback=fallback)
    except LLMValidationError as e:
        ctx.trace.event("shape_failed", error=str(e)[:500])
        return []
    record = shape_record(out)
    with ctx.lock:
        ctx.state.meta["shape"] = record
    items = catalogue.applicable(record)
    if items:
        ctx.trace.event("catalogue_items", items=[i.trace() for i in items])
    return items


def asked_items(ctx: Context) -> dict[str, str]:
    """Checklist items asked about: item id -> the key of the question the user answered."""
    return ctx.state.meta.get("catalogue_asked_items", {})


def checklist_cover(ctx: Context, final: SingleAlignedFinal,
                    items: list[catalogue.Item]) -> tuple[list[str], list[catalogue.Item], dict[str, str]]:
    """``catalogue.cover`` for one agent that asks directly. An item is covered by a question the user was asked
    with its mark or under its key (or a key that ``match_key`` maps to it, as ``workflow.catalogue_items`` reads the
    asked keys), by a queued extra draft (``queue_extra``), by a ``settled`` quote of the request that settles it, or
    by 'question budget' in ``not_asked`` once the question cap is used up. Returns the errors, the uncovered items and the settling quote of each settled item."""
    asked = ctx.desk.asked_keys()
    marked = set(asked_items(ctx)) | {e["item"] for e in queued(ctx)}      # a queued extra draft covers its item
    quotes: dict[str, list[str]] = {}
    for s in final.settled:
        quotes.setdefault(s.item, []).append(s.quote)
    budget = [n.key for n in final.not_asked if "budget" in n.reason.lower()]
    budget_ok = ctx.desk.remaining <= 0
    uncovered: list[catalogue.Item] = []
    notes: list[str] = []
    settled: dict[str, str] = {}
    for it in items:
        if it.id in marked or it.key in asked or match_key(it.key, asked):
            continue
        why = [(qt, catalogue.settles(it, qt, ctx.state.request)) for qt in quotes.get(it.id, [])]
        ok = [qt for qt, w in why if w is None]
        if ok:
            settled[it.id] = ok[0]
            continue
        in_budget = it.key in budget or match_key(it.key, budget) is not None
        if in_budget and budget_ok:
            continue
        uncovered.append(it)
        note = f"{it.id} ({it.key})"
        if why:
            note += f" [your quote {why[-1][0]!r}: {why[-1][1]}]"
        elif in_budget:
            note += f" ['question budget' holds only once all {ctx.desk.cap} questions are used]"
        notes.append(note)
    if not uncovered:
        return [], [], settled
    return ([f"checklist items not covered: {'; '.join(notes)}. For each, ask the user with ask_user (under the key "
             "shown, with `item` set to its id), or quote in `settled` the request's words that settle it; a reason "
             "that no label depends on it is not accepted for a checklist item"], uncovered, settled)


def coverage(ctx: Context, final: SingleAlignedFinal) -> list[str]:
    """``single_agent.final_coverage``: every key settled with a usual definition was asked about or has a not_asked
    reason, and 'question budget' holds only once the shared cap is used up. A key whose question is queued
    (``queue_extra``) is covered by it, as a drafted question covers its key in the team; it does not count as a
    question used."""
    asked = ctx.desk.asked_keys()
    waiting = {e["key"] for e in queued(ctx)}
    must = [fv.key for fv in final.spec if fv.source == "default" and fv.key not in asked and fv.key not in waiting]
    return user_source_problems(final.spec, set(asked)) + coverage_problems(
        asked, final.not_asked, must, ctx.caps.max_questions,
        ask_hint=f"ask the user with ask_user ({ctx.desk.remaining} questions left)")


def _trace_checklist(ctx: Context, final: SingleAlignedFinal, items: list[catalogue.Item]) -> None:
    """The items the request settles (kept for the keep rule, as the team's) and those a final kept after the step
    cap leaves uncovered."""
    if not items:
        return
    _, uncovered, settled = checklist_cover(ctx, final, items)
    if settled:
        keys = {i.id: i.key for i in items}
        with ctx.lock:
            rec = ctx.state.meta.setdefault("catalogue_settled", {})
            for k, v in settled.items():
                rec[keys[k]] = v
        ctx.trace.event("catalogue_settled", by=ROLE, items=[{"item": k, "quote": v} for k, v in settled.items()])
    if uncovered:
        ctx.trace.event("catalogue_uncovered", by=ROLE, items=[i.id for i in uncovered])
    if queued(ctx):
        ctx.trace.event("catalogue_queued_unasked", by=ROLE, items=[e["item"] for e in queued(ctx)])


# ---------------------------------------------------------------------------
# Answers: the keep rule (r3 P2) and code sets turned into codes (r2)
# ---------------------------------------------------------------------------

def resolve(ctx: Context, keys: list[str]) -> int:
    """``workflow._resolve`` for the agent that owns every code set: it turns the user's answers into demo codes
    with lookup_codes; code checks every entry and the same-description twins, and keeps a set only if every entry
    checks. Returns how many code sets were resolved."""
    asked = {q.draft.key: q for q in ctx.desk.asked}
    parts = [f"## {k}\nQuestion: {asked[k].draft.question}\nAlternatives offered: {asked[k].draft.alternatives[0]} / "
             f"{asked[k].draft.alternatives[1]}\nThe user's answer: {asked[k].answer}" for k in keys]
    qa = "\n".join(f"- [{q.draft.key}] {q.draft.question}\n  user: {q.answer}" for q in ctx.desk.asked)
    task = (f"# Request\n{ctx.state.request.strip()}\n\n# Questions asked so far and the user's answers\n{qa}"
            "\n\n# Answered code sets to resolve\n" + "\n\n".join(parts))

    def problems(o: ResolveOut) -> list[str]:
        got = [c.key for c in o.code_sets]
        errs = [] if sorted(got) == sorted(keys) else [f"give exactly one code set for each of: {', '.join(keys)}"]
        for c in o.code_sets:
            errs += [f"{c.key}: {e}" for e in codesets.entry_problems(c.codes)] if c.codes else [f"{c.key}: no codes"]
            errs += [f"{c.key}: {e}" for e in codesets.twin_problems(c.codes, c.left_out)]
        return errs

    res = ctx.llm.tool_loop(ROLE, resolve_system_prompt(), task, [lookup_tool(ctx)], ResolveOut,
                            max_steps=workflow.RESOLVE_STEPS, accept=lambda o: "; ".join(problems(o)) or None)
    n = 0
    with ctx.lock:
        store = ctx.state.meta.setdefault("resolved_codes", {})
        dropped = ctx.state.meta.setdefault("resolved_left_out", {})
        tried = ctx.state.meta.setdefault("resolve_tried", {})
        for k in keys:
            tried[k] = asked[k].answer
        for c in res.final.code_sets:
            # a forced final after the step cap is kept only if every entry checks (workflow._resolve)
            if c.key in keys and c.key not in store and c.codes and not codesets.entry_problems(c.codes):
                store[c.key] = [e.strip() for e in c.codes]
                dropped[c.key] = codesets.left_out_codes(c.left_out)
                n += 1
    ctx.trace.event("resolve", by=ROLE, code_sets=[c.model_dump() for c in res.final.code_sets], stopped=res.stopped)
    ctx.sync()
    return n


def _after_answer(ctx: Context, q: QuestionDraft, answer: str, item: str | None, extra: bool) -> dict:
    """What code does with an answer, as the team's question round does: it writes the answer into the spec
    (``workflow.apply_answer``, with the no-preference keep rule), marks a checklist item asked, and has an answered
    code set turned into codes. Returns what the agent is told."""
    workflow.apply_answer(ctx, q.key, q.question, answer, ROLE, draft=q)
    out: dict = {"answer": answer}
    kept = ctx.state.meta.get("no_preference_kept", {}).get(q.key)
    if answer.strip() == NO_PREFERENCE and kept is not None:
        out["code decided"] = ("the user has no preference, so the usual default holds and the example patient "
                               f"stays in the cohort: {kept}")
    if item is not None:
        with ctx.lock:
            ctx.state.meta.setdefault("catalogue_asked_items", {})[item] = q.key
        ctx.trace.event("catalogue_asked", by=ROLE, item=item, key=q.key, tier=workflow.question_tier(q.key),
                        extra=extra)
    if q.key in workflow.answered_code_keys(ctx):
        try:
            resolve(ctx, [q.key])
        except LLMError as e:       # the answer still reaches the agent (the team's resolve has no answer to lose)
            ctx.trace.event("resolve_failed", by=ROLE, key=q.key, error=str(e)[:500])
        codes = workflow.resolved_codes(ctx).get(q.key)
        if codes:
            out["codes that implement the user's answer (use exactly these for this field)"] = codes
    return out


def is_extra(q: QuestionDraft, it: catalogue.Item | None) -> bool:
    """A checklist question about a small group of stays (tier 3: hospice, transfer, against-advice discharges) is
    an extra draft: the team asks such drafts only after every proposer's first drafts (``workflow.question_queue``,
    ``first_draft_problems``), so this agent's are queued until it finishes."""
    return it is not None and workflow.question_tier(q.key) == 3


def queued(ctx: Context) -> list[dict]:
    """Extra drafts not asked yet, in order: ``{"item", "key", "draft"}``."""
    return ctx.state.meta.setdefault("catalogue_queued", [])


def queue_extra(ctx: Context, q: QuestionDraft, it: catalogue.Item) -> str:
    """Queue an extra draft (it covers its checklist item, as a drafted extra does in the team); a question the desk
    would reject now is rejected the same way."""
    errs = ctx.desk.problems(q)
    if any(e["item"] == it.id for e in queued(ctx)):
        errs.append(f"a question for checklist item {it.id} is already queued")
    if errs:
        reason = "; ".join(errs)
        ctx.desk.rejected.append(RejectedQuestion(draft=q.model_dump(), asked_by=ROLE, reason=reason))
        ctx.trace.event("question_rejected", asked_by=ROLE, key=q.key, question=q.question, reason=reason)
        ctx.sync()
        return f"REJECTED (not shown to the user, not counted): {reason}"
    with ctx.lock:
        queued(ctx).append({"item": it.id, "key": q.key, "draft": q.model_dump()})
    ctx.trace.event("catalogue_queued", by=ROLE, item=it.id, key=q.key)
    ctx.sync()
    return (f"QUEUED (not asked yet, not counted): checklist item {it.id} is about a small group of stays. Code asks "
            "it when you finish, only if a question slot remains after your other questions (at most "
            f"{workflow.MAX_EXTRA_ASKED} such questions per task), and then gives you the answer. The queued question "
            "covers its checklist item. Ask your other open decisions first.")


def ask_queued(ctx: Context) -> list[str]:
    """At the agent's finish, the queued extra drafts in order while a question slot remains, at most
    ``workflow.MAX_EXTRA_ASKED`` per run (the team's limit, counted in ``state.meta`` as the team counts it).
    Returns what the agent is told of each answer."""
    lines = []
    while (queued(ctx) and ctx.desk.remaining > 0
           and ctx.state.meta.get("catalogue_extra_asked", 0) < workflow.MAX_EXTRA_ASKED):
        with ctx.lock:
            e = queued(ctx).pop(0)
        q = QuestionDraft.model_validate(e["draft"])
        answer, _err = ctx.desk.ask(q, ROLE)
        if answer is None:          # asked meanwhile under its key: the desk traced why
            continue
        with ctx.lock:
            ctx.state.meta["catalogue_extra_asked"] = ctx.state.meta.get("catalogue_extra_asked", 0) + 1
        out = _after_answer(ctx, q, answer, e["item"], extra=True)
        lines.append(f"- [{q.key}] {q.question}\n  " + "\n  ".join(f"{k}: {v}" for k, v in out.items()))
    ctx.sync()
    return lines


def forced_final(ctx: Context) -> bool:
    """True inside the tool loop's last call after the step cap (its reply schema is the final's own, not a step's):
    code then asks no queued question, since the agent could not apply the answer."""
    return any(r.get("kind") == "llm_call" and r.get("schema") == SingleAlignedFinal.__name__
               for r in ctx.trace.records)


def ask_tool(ctx: Context, items: list[catalogue.Item]) -> Tool:
    """ask_user with the team's rules: a checklist question about a small group of stays is queued (``is_extra``);
    any other is asked at once and its answer handled as the team's question round handles it (``_after_answer``)."""
    by_id = {i.id: i for i in items}
    by_key = {i.key: i for i in items}

    def run(args: dict):
        try:
            d = TeamQuestionDraft.model_validate(args)
        except ValidationError as e:
            raise ToolArgError("invalid question:\n" + brief_error(e)) from None
        it = (by_id.get(d.item) if d.item else None) or by_key.get(d.key)
        q = QuestionDraft.model_validate(d.model_dump(exclude={"item"}))
        if is_extra(q, it):
            return queue_extra(ctx, q, it)
        answer, err = ctx.desk.ask(q, ROLE)
        ctx.sync()
        if err:
            return f"REJECTED (not shown to the user, not counted): {err}"
        out = _after_answer(ctx, q, answer, it.id if it is not None else None, extra=False)
        out["questions_left"] = ctx.desk.remaining
        ctx.sync()
        return out

    return Tool("ask_user", ASK_DOC.replace("{n}", str(ctx.desk.cap)) + ASK_ITEM_DOC, run)


# ---------------------------------------------------------------------------
# Configs: the vacuous bound (r3 P2) and code's checks at finish (r2 lints, r3 P3)
# ---------------------------------------------------------------------------

def test_tool(ctx: Context) -> Tool:
    """test_config, on the config code settles first (``workflow.settle_bounds``): the patients run on the config
    without a vacuous value bound, as the team's audit does, and the agent is told."""
    inner = test_config_tool(ctx, ROLE, max_calls=1 + ctx.caps.max_repair_rounds)

    def run(args: dict) -> str:
        y = args.get("config_yaml")
        if not y or not isinstance(y, str):
            return inner.run(args)
        parse_patients(args.get("patients"))        # invalid patients: no edit, the same error as the plain tool
        names = codesets.strippable_bounds(y)
        settled = workflow.settle_bounds(ctx, y)
        if settled == y:
            return inner.run(args)
        return (f"Code removed the value bound of {', '.join(names)}: every recorded value passes it, so it only drops "
                "results without a number, and neither the request nor an answer asks for numeric results. Your "
                "patients ran on the config without it.\n" + inner.run({**args, "config_yaml": settled}))

    return Tool("test_config", inner.description, run)


def config_problems(ctx: Context, final: SingleAlignedFinal) -> str | None:
    """``workflow.node_implement``'s checks of a config that runs, at the agent's finish: the advice (code-set lints,
    L2, L3) and L1 unless ``kept`` justifies it with words of the request or an answer. Each is shown once (kept in
    ``state.meta``); a strict check kept without such words once more; then the config is accepted."""
    with ctx.lock:
        shown = ctx.state.meta.setdefault("lint_shown", [])
        reshown = ctx.state.meta.setdefault("lint_reshown", [])
    advice, strict = workflow.config_checks(ctx, final.config_yaml, final.kept)
    new = [p for p in advice + strict if p not in shown]
    again = [p for p in strict if p in shown and p not in reshown]
    if not (new or again):
        return None
    with ctx.lock:
        shown.extend(new)
        reshown.extend(again)
    ctx.trace.event("lint", by="code", version=len(ctx.state.configs), problems=new, again=again)
    new_advice = [p for p in new if p in advice]
    new_strict = [p for p in new if p not in advice]
    parts = []
    if new_advice:
        parts.append(ADVICE_NOTE + "\n" + "\n".join(f"- {p}" for p in new_advice))
    if new_strict:
        parts.append(workflow.STRICT_NOTE + "\n" + "\n".join(f"- {p}" for p in new_strict))
    if again:
        parts.append(workflow.RESHOW_NOTE + "\n" + "\n".join(f"- {p}" for p in again))
    return "\n\n".join(parts)


def apply_spec(ctx: Context, final: SingleAlignedFinal) -> None:
    """The final spec, as the plain single agent writes it, except that code's keep decision on a 'no preference'
    answer stands (as ``workflow.apply_proposal`` leaves it)."""
    for fv in final.spec:
        f = ctx.state.spec.get(fv.key)
        if f is not None and f.decided_by == "code":
            continue
        ctx.state.spec.set(fv.key, fv.value, status=FieldStatus.CONFIRMED, source=FieldSource(fv.source),
                           decided_by="user" if fv.source == "user" else ROLE,
                           rationale=fv.rationale, evidence=fv.evidence)


def run_single_aligned(ctx: Context) -> None:
    t0 = time.perf_counter()
    items = node_shape(ctx)
    ctx.node("shape", f"checklist: {', '.join(i.id for i in items) or 'none'}", seconds=time.perf_counter() - t0)

    t0 = time.perf_counter()
    tools = [lookup_tool(ctx), run_config_tool(ctx, ROLE), test_tool(ctx), ask_tool(ctx, items)]

    def accept(final: SingleAlignedFinal) -> str | None:
        if not ctx.state.audit_reports:
            return ("run test_config on your test patients at least once before you finish (step 5); "
                    "the config was not recorded")
        errs = coverage(ctx, final) + checklist_cover(ctx, final, items)[0]
        if errs:
            return "; ".join(errs)
        answers = [] if forced_final(ctx) else ask_queued(ctx)
        if answers:
            return QUEUED_NOTE + "\n" + "\n".join(answers)
        demo = run_on_demo(ctx, final.config_yaml, ROLE, "finish")
        ctx.sync()
        if not demo.get("ok"):
            return f"the config does not run on the demo data: {demo.get('error')}"
        return config_problems(ctx, final)

    res = ctx.llm.tool_loop(ROLE, system_prompt(), task_prompt(ctx.state.request, items, ctx.desk.cap), tools,
                            SingleAlignedFinal, max_steps=ctx.caps.max_tool_steps, accept=accept)
    final = res.final
    _trace_checklist(ctx, final, items)
    if final.not_asked:
        ctx.trace.event("not_asked", by=ROLE, items=[n.model_dump() for n in final.not_asked])
    apply_spec(ctx, final)
    ctx.state.final_config = workflow.settle_bounds(ctx, final.config_yaml)
    ctx.state.stopped = res.stopped
    ctx.state.meta["summary"] = final.summary
    ctx.node(ROLE, f"{len(res.steps)} steps, stopped by {res.stopped}", seconds=time.perf_counter() - t0)
