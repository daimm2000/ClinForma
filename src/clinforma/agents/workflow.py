"""ClinForma's multi-agent systems (brief §4.4): the fixed workflow and the adaptive graph.

Both use the same node functions; only the routing differs (LLMs propose, code decides):

- adaptive: triage picks specialists -> planner + selected specialists propose (in parallel) -> questions
  (shared cap) -> implementer and auditor in parallel -> audit -> the auditor classifies each failure and code
  routes it: config_bug -> implementer, spec_ambiguity -> field owner (may ask the user),
  expectation_error -> the auditor's corrected rows (once per patient) -> rerun all audit patients. After an
  audit the spec changes only on a user's answer (r4): when the owners' consultation brings none, code puts the
  spec back, and the ambiguous patients take the config's rows as their expected rows.
- fixed: triage -> planner and all specialists in a fixed order -> questions -> implementer and auditor ->
  audit -> on failure the implementer revises and every specialist reviews the config -> rerun all patients.

Both stop when all audit patients pass, after ``max_repair_rounds`` rounds, or at the token cap.
"""

from __future__ import annotations

import copy
import re
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from clinforma import prompts
from clinforma.agents.profiles import Profile, load_profiles, roster_text
from clinforma.agents.questions import NO_PREFERENCE, coverage_problems, question_problems, user_source_problems
from clinforma.agents.schemas import (
    AuditorOut,
    AuditorOutR5,
    AuditPatient,
    AuditReviewOut,
    Concept,
    ConfigIssue,
    ConfigReviewOut,
    ConfigRevisionOut,
    CriteriaOut,
    CriterionWords,
    CritiqueFinding,
    CritiqueOut,
    ExpectedLabel,
    ImplementerOut,
    ProposalOut,
    QuestionDraft,
    ResolveOut,
    ReviewOut,
    RevisionOut,
    TeamQuestionDraft,
    TriageOut,
)
from clinforma.agents import catalogue, codesets, config_review, critique, grounding, team_checks
from clinforma.agents.toolkit import Context, lookup_tool, run_on_demo
from clinforma.audit import AuditReport, PatientResult, run_audit
from clinforma.llm import BudgetExceeded, LLMValidationError
from clinforma.spec import FIXED_KEYS, FieldSource, FieldStatus, TaskSpec, match_key
from clinforma.tools.lookup_codes import known_codes

PLANNER = "planner"
MAX_PROPOSER_QUESTIONS = 3  # per proposer (planner or specialist); code asks round-robin up to the shared cap
MAX_EXTRA_ASKED = 2         # r3: extra drafts (beyond a proposer's first 3, catalogue.py) asked per run, at most
SPECIALIST_STEPS = 6
IMPLEMENT_ATTEMPTS = 3
RESOLVE_STEPS = 6
PROMPTS = ["team", "triage", "planner", "specialist", "resolve", "implementer", "implementer_fix", "auditor",
           "auditor_review", "reviewer", "data_guide", "aces_guide", "criteria", "critique", "revise", "config_review",
           "implementer_review"]
PLANNER_DOMAIN = "the cohort structure and timing, and the criteria that are not tied to a clinical concept"


def all_prompt_names() -> list[str]:
    return PROMPTS + [f"profiles/{n}" for n in load_profiles()]


# ---------------------------------------------------------------------------
# Prompt helpers
# ---------------------------------------------------------------------------

def sys_prompt(role_file: str, *, guides: tuple[str, ...] = prompts.FULL_GUIDE, repl: dict[str, str] | None = None) -> str:
    role = prompts.load(role_file)
    for k, v in (repl or {}).items():
        role = role.replace(k, v)
    return "\n\n".join([prompts.load("team"), role] + [prompts.load(g) for g in guides]
                       + [prompts.load("team_conventions"), prompts.keys_text()])


def _key_order(key: str) -> tuple:
    return (0, FIXED_KEYS.index(key), "") if key in FIXED_KEYS else (1, 0, key)


def render_spec(ctx: Context) -> str:
    spec = ctx.state.spec
    lines = []
    for k in sorted(spec.fields, key=_key_order):
        f = spec.fields[k]
        src = f.source.value if f.source else "-"
        lines.append(f"- {k} [{f.status.value}; source: {src}; owner: {f.owner}]: {f.value or '(open)'}")
        codes = resolved_codes(ctx).get(k)
        if codes:
            lines.append(f"    codes that implement the user's answer (use exactly these for this field): "
                         f"{', '.join(codes)}")
        elif f.evidence:
            lines.append(f"    evidence: {', '.join(f.evidence[:15])}")
    out = "\n".join(lines) if lines else "(empty)"
    if ctx.desk.asked:
        qa = [f"- [{q.draft.key}] {q.draft.question}\n  user: {q.answer}" for q in ctx.desk.asked]
        out += "\n\nQuestions asked so far and the user's answers:\n" + "\n".join(qa)
    return out


def base_prompt(ctx: Context, spec_title: str = "Spec so far") -> str:
    return f"# Request\n{ctx.state.request.strip()}\n\n# {spec_title}\n{render_spec(ctx)}"


def events_text(events: list) -> str:
    return "\n".join(f"    {e.time or '(static)':16} {e.code}" + (f" = {e.value}" if e.value is not None else "")
                     for e in events)


def answered_examples_text(ctx: Context) -> str:
    """The example patient of every question the user answered (an answer other than 'no preference'), for the
    auditor, who turns each into a test patient with the rows the answer implies."""
    parts = []
    for i, q in enumerate(ctx.desk.asked, 1):
        d = q.draft
        answer = q.answer
        if answer.strip() == NO_PREFERENCE:
            kept = ctx.state.meta.get("no_preference_kept", {}).get(d.key)
            if kept is None:
                continue
            answer = f"no preference, so the usual default holds and the patient stays in: {kept}"
        parts.append(f"## Question {i} [{d.key}]: {d.question}\n"
                     f"  alternative 1: {d.alternatives[0]} (the patient: {d.outcomes[0]})\n"
                     f"  alternative 2: {d.alternatives[1]} (the patient: {d.outcomes[1]})\n"
                     f"  example patient: {d.patient.note}\n  events:\n{events_text(d.patient.events)}\n"
                     f"  the user's answer: {answer}")
    return "\n\n".join(parts)


def patient_text(i: int, p: AuditPatient, produced: list | None = None) -> str:
    ev = events_text(p.events)
    exp = ", ".join(f"{e.prediction_time} {'positive' if e.label else 'negative'}" for e in p.expected) or "excluded (no rows)"
    s = f"## Patient #{i} (tests: {', '.join(p.probes) or '-'}): {p.note}\n  events:\n{ev}\n  expected: {exp}"
    if produced is not None:
        got = ", ".join(f"{t} {'positive' if lab else 'negative'}" for t, lab in produced) or "no rows (excluded)"
        s += f"\n  the config produced: {got}"
    return s


# ---------------------------------------------------------------------------
# Spec writes (code decides who may write what)
# ---------------------------------------------------------------------------

def may_write(ctx: Context, key: str, by: str) -> bool:
    """Fixed keys belong to the planner. A parametric key belongs to whoever owns it (the specialist triage
    assigned it to, or the first proposer); a field with no owner yet can be written by anyone."""
    if key in FIXED_KEYS:
        return by == PLANNER
    f = ctx.state.spec.get(key)
    if f is None or not _owned(f.owner):
        return True
    return f.owner == by


def _owned(owner: str | None) -> bool:
    return owner == PLANNER or owner in load_profiles()


def apply_proposal(ctx: Context, prop: ProposalOut, by: str) -> list[str]:
    """Write the proposer's fields into the spec; returns keys it may not write (ignored)."""
    ignored = []
    with ctx.lock:
        spec = ctx.state.spec
        for fv in prop.fields:
            if not may_write(ctx, fv.key, by):
                ignored.append(fv.key)
                continue
            f = spec.get(fv.key)
            if f is not None and (f.source == FieldSource.USER or f.decided_by == "code"):
                continue  # never overwrite the user's answer, nor code's keep decision on "no preference" (r3)
            source = FieldSource(fv.source)
            if source == FieldSource.USER:  # only answers carry the user's authority (see user_source_problems)
                source = FieldSource.DEFAULT
            spec.set(fv.key, fv.value, status=FieldStatus.PROPOSED, source=source, decided_by=by,
                     rationale=fv.rationale, evidence=fv.evidence,
                     owner=by if f is None or not _owned(f.owner) else None)
    if ignored:
        ctx.trace.event("ignored_fields", by=by, keys=ignored)
    return ignored


# r3: a "No preference" answer to one of these restrictions takes the guide's or the team's usual default, under
# which the question's example patient stays in: a sample without a measurement stays in (team conventions), and
# hospice, transfer and against-advice discharges stay in (aces_guide section 5). A whitelist, not a reading of the
# key's or question's words: every other key keeps r2's rule (the proposer's value stands).
def keep_rule_applies(key: str) -> bool:
    family, _, name = key.rpartition(".")
    if family == "cohort.inclusion":
        return any("measur" in w for w in name.split("_"))
    if family == "cohort.exclusion":
        return small_discharge_group(name)
    return False


def small_discharge_group(name: str) -> bool:
    """A cohort exclusion's name about hospice, transfer or against-advice discharges, matched on stems
    (``transfers``, ``transferred``, ``against_medical_advice``, ``ama``, ``self_discharge``)."""
    words = name.split("_")
    return (any(w.startswith(("hospice", "transfer")) for w in words) or "ama" in words
            or ("against" in words and any(w.startswith("advi") for w in words)) or "self_discharg" in name)


def _request_settles(ctx: Context, key: str, before) -> bool:
    """The field holds the request's words: triage stated it, or code accepted a quote of the request that settles
    the key's checklist item (``state.meta['catalogue_settled']``). A proposer's own ``source: request`` is not
    enough (r3 review: r2's H09 failure was such an unfounded label)."""
    return (before is not None and before.source == FieldSource.REQUEST
            and (before.decided_by == "triage" or key in ctx.state.meta.get("catalogue_settled", {})))


def kept_alternative(draft: QuestionDraft | None) -> int | None:
    """For a whitelisted restriction (``keep_rule_applies``): the alternative (0 or 1) that keeps the question's
    example patient in the cohort; None when the rule does not apply."""
    if draft is None or not keep_rule_applies(draft.key):
        return None
    out = draft.outcomes
    if (out[0] == "excluded") == (out[1] == "excluded"):
        return None
    return 1 if out[0] == "excluded" else 0


def apply_answer(ctx: Context, key: str, question: str, answer: str, by: str,
                 draft: QuestionDraft | None = None) -> None:
    with ctx.lock:
        spec = ctx.state.spec
        before = spec.get(key)
        keep = (kept_alternative(draft) if answer.strip() == NO_PREFERENCE
                and not _request_settles(ctx, key, before) else None)
        if keep is not None:
            spec.set(key, draft.alternatives[keep], status=FieldStatus.CONFIRMED, source=FieldSource.DEFAULT,
                     decided_by="code", rationale="asked; the user has no preference, so the usual default holds: "
                                                  "the example patient stays in the cohort")
            ctx.state.meta.setdefault("no_preference_kept", {})[key] = draft.alternatives[keep]
            ctx.trace.event("no_preference_kept", key=key, value=draft.alternatives[keep])
        elif answer.strip() == NO_PREFERENCE:
            f = spec.ensure(key, owner=by)
            f.status = FieldStatus.CONFIRMED
            f.rationale = (f.rationale + " " if f.rationale else "") + "(asked; the user has no preference)"
        else:
            spec.set(key, answer, status=FieldStatus.CONFIRMED, source=FieldSource.USER, decided_by="user",
                     rationale=f"answer to: {question}")


def confirm_all(ctx: Context) -> None:
    with ctx.lock:
        for f in ctx.state.spec.fields.values():
            if f.status == FieldStatus.PROPOSED:
                f.status = FieldStatus.CONFIRMED


# Tiers of the reference's "Which to ask" (aces_guide section 5), read from a question's key. Code orders the merged
# questions of all proposers by tier, so that one proposer's structural question cannot take the place of another's
# question about the outcome's definition (under the round-robin it did: dev-r1f, meds_dev_hyponatremia, 4 of 4
# multi-agent runs; offline replay of the 24 r1 dev runs, must-ask coverage 54/60 round-robin, 60/60 by tier).
STRUCTURE_KEYS = frozenset({"cohort.trigger", "cohort.sampling", "timing.prediction_time", "timing.input_window",
                            "outcome.boundary", "outcome.censoring"})


def question_tier(key: str) -> int:
    """1: the outcome's definition, code sets, thresholds and criteria (and `timing.gap`); 2: the structure keys
    (every trigger or the first, the window's end, censoring); 3: exclusions of small groups of stays (hospice,
    transfer, against-advice discharges, and from r3 the in-hospital death exclusion) and the age bound, which the
    request's words settle."""
    if key in STRUCTURE_KEYS:
        return 2
    family, _, name = key.rpartition(".")
    words = set(name.split("_"))
    if family == "cohort.exclusion" and (small_discharge_group(name) or name == "in_hospital_death"):
        return 3
    if family == "cohort.inclusion" and words & {"adult", "adults", "age"}:
        return 3
    return 1


# r6 (adaptive graph only): a question about a code set that the team's usual definitions settle ("every ICU care
# unit counts", aces_guide section 5) goes after every other question, so that it is asked only when a slot is left.
# On the held-out set, r4, `codes.icu` was asked in 11 runs and answered "no preference" in 9 of them, and in one run
# it took the slot of a must-ask exclusion. Borrowed from the SQL multi-agent workflow (SQL_multiagent/workflow.py,
# PLAN): a clarification is for a consequential decision that nothing settles, not for one a convention covers.
ASK_SETTLED_LAST = True
SETTLED_BY_USUAL = frozenset({"codes.icu"})


def question_queue(proposals: list[tuple[str, ProposalOut]],
                   last: frozenset[str] = frozenset()) -> list[tuple[str, QuestionDraft, dict | None]]:
    """The proposers' questions in asking order. Each comes as the plain QuestionDraft the user sees, with its mark
    (``item``, ``key``, ``tier``, ``extra``; None for an unmarked draft among a proposer's first drafts).

    Every proposer's first MAX_PROPOSER_QUESTIONS drafts come first, in the r2 order (also when marked): by tier
    (``question_tier``), round-robin by each proposer's ranking within a tier. The extra drafts (r3: beyond a
    proposer's first drafts, only for catalogue items) all come after them, so that no extra draft can displace a
    proposer's first draft, whatever its key's tier: position decides, not key. The extras keep the same order among
    themselves, except that the death record goes ahead of the readmission definition (``catalogue.reserve_rank``).
    r6: the drafts whose key is in ``last`` then go to the end, in the same order among themselves."""
    first, extra = [], []
    depth = max((len(p.questions) for _, p in proposals), default=0)
    for rank in range(depth):
        for by, p in proposals:
            if rank < len(p.questions):
                d = p.questions[rank]
                item = getattr(d, "item", None)
                beyond = rank >= MAX_PROPOSER_QUESTIONS
                plain = d if type(d) is QuestionDraft else QuestionDraft.model_validate(d.model_dump(exclude={"item"}))
                mark = {"item": item, "key": d.key, "tier": question_tier(d.key), "extra": beyond} \
                    if item or beyond else None
                (extra if beyond else first).append((by, plain, mark))
    first.sort(key=lambda r: question_tier(r[1].key))      # stable: the round-robin order within a tier (r2)
    extra.sort(key=lambda r: r[2]["tier"])                 # the same among the extras
    # the reserve items' drafts trade places among themselves only (code files each under outcome.event, tier 1)
    at = [i for i, r in enumerate(extra) if catalogue.reserve_rank(r[2]["item"]) is not None]
    for i, r in zip(at, sorted((extra[i] for i in at), key=lambda r: catalogue.reserve_rank(r[2]["item"]))):
        extra[i] = r
    queue = first + extra
    return [r for r in queue if r[1].key not in last] + [r for r in queue if r[1].key in last]


def _extras_full(ctx: Context, mark: dict | None) -> bool:
    return bool(mark) and mark["extra"] and ctx.state.meta.get("catalogue_extra_asked", 0) >= MAX_EXTRA_ASKED


def _catalogue_asked(ctx: Context, by: str, mark: dict) -> None:
    """Count an extra draft that was asked (``state.meta``, for MAX_EXTRA_ASKED) and trace a catalogue draft that was
    asked (the report counts the answers won through the catalogue)."""
    if mark["extra"]:
        with ctx.lock:
            ctx.state.meta["catalogue_extra_asked"] = ctx.state.meta.get("catalogue_extra_asked", 0) + 1
    if mark["item"]:
        ctx.trace.event("catalogue_asked", by=by, **mark)


def ask_round(ctx: Context, proposals: list[tuple[str, ProposalOut]]) -> int:
    """Ask the proposers' questions in ``question_queue`` order until the shared cap is used up; at most
    MAX_EXTRA_ASKED extra drafts per run, reserve items or not (counted in ``state.meta``)."""
    n = 0
    adaptive = getattr(ctx.state, "system", None) == "adaptive"
    last = SETTLED_BY_USUAL if ASK_SETTLED_LAST and adaptive else frozenset()
    for by, q, mark in question_queue(proposals, last):
        if ctx.desk.remaining <= 0:
            break
        if _extras_full(ctx, mark):
            continue
        f = ctx.state.spec.get(q.key)
        if f is not None and f.source == FieldSource.USER:
            continue
        answer, _err = ctx.desk.ask(q, by)
        if answer is None:
            continue
        apply_answer(ctx, q.key, q.question, answer, by, draft=q)
        n += 1
        if mark:
            _catalogue_asked(ctx, by, mark)
        ctx.sync()  # checkpoint after every answer (the demo UI reads it)
    ctx.sync()
    return n


def proposal_problems(p: ProposalOut, max_questions: int) -> list[str]:
    kc = known_codes()
    errs = [f"questions[{i}] ({q.key}): {prob}" for i, q in enumerate(p.questions) for prob in question_problems(q, kc)]
    if len(p.questions) > max_questions:
        errs.append(f"ask at most {max_questions} questions")
    return errs


def proposal_coverage(ctx: Context, p: ProposalOut, open_keys: list[str], max_questions: int) -> list[str]:
    """Open keys and keys proposed with a usual definition need a question or a not_asked reason; 'question
    budget' holds only once the proposer's questions (at most what the shared cap has left) are used."""
    asked_before = set(ctx.desk.asked_keys())
    must = [k for k in open_keys + [f.key for f in p.fields if f.source == "default"] if k not in asked_before]
    return (user_source_problems(p.fields, asked_before)
            + coverage_problems([q.key for q in p.questions], p.not_asked, must,
                                min(max_questions, ctx.desk.remaining)))


def catalogue_items(ctx: Context, by: str) -> list[catalogue.Item]:
    """The decision catalogue's items (r3) that apply to this task and that ``by`` owns, without those whose key the
    user was already asked about."""
    asked = ctx.desk.asked_keys()
    return [i for i in catalogue.applicable(ctx.state.triage)
            if i.owner == by and not (i.key in asked or match_key(i.key, asked))]


def catalogue_allowance(ctx: Context, items: list[catalogue.Item]) -> int:
    """Drafts after which 'question budget' covers a checklist item: the proposer's whole allowance (its first
    questions and one extra per item, at most catalogue.MAX_EXTRA); none once the shared cap is used up."""
    if ctx.desk.remaining <= 0:
        return 0
    return MAX_PROPOSER_QUESTIONS + min(catalogue.MAX_EXTRA, len(items))


def _max_drafts(items: list[catalogue.Item]) -> int:
    return MAX_PROPOSER_QUESTIONS + (catalogue.MAX_EXTRA if items else 0)


def catalogue_coverage(ctx: Context, p: ProposalOut, items: list[catalogue.Item]) -> list[str]:
    """(r3, next to ``proposal_coverage``) each checklist item of the proposer needs a draft marked with it, a quote of
    the request that settles it, or 'question budget' once the whole allowance is drafted; a reason that no label
    depends on it is never accepted. ``p`` is normalized (catalogue.normalize)."""
    return catalogue.cover(items, p, ctx.state.request, catalogue_allowance(ctx, items))[0]


def _trace_not_asked(ctx: Context, by: str, p: ProposalOut) -> None:
    if p.not_asked:
        ctx.trace.event("not_asked", by=by, items=[n.model_dump() for n in p.not_asked])


def _trace_catalogue(ctx: Context, by: str, p: ProposalOut, items: list[catalogue.Item]) -> None:
    """The proposal's catalogue drafts, the items the request settles, and the items a final kept after the retries
    leaves uncovered (accepted rather than retried again)."""
    if not items:
        return
    drafts = [{"item": q.item, "key": q.key, "extra": n >= MAX_PROPOSER_QUESTIONS}
              for n, q in enumerate(p.questions) if q.item]
    _, uncovered, settled = catalogue.cover(items, p, ctx.state.request, catalogue_allowance(ctx, items))
    if drafts:
        ctx.trace.event("catalogue_drafts", by=by, drafts=drafts)
    if settled:
        keys = {i.id: i.key for i in items}
        with ctx.lock:
            rec = ctx.state.meta.setdefault("catalogue_settled", {})
            for k, v in settled.items():
                rec[keys[k]] = v
        ctx.trace.event("catalogue_settled", by=by, items=[{"item": k, "quote": v} for k, v in settled.items()])
    if uncovered:
        ctx.trace.event("catalogue_uncovered", by=by, items=[i.id for i in uncovered])


def _raise(errs: list[str]) -> None:
    if errs:
        raise ValueError("; ".join(errs))


def _proposal_fallback(ctx: Context, by: str, max_questions: int, items: list[catalogue.Item] = ()):
    """After the retries, a proposal that only the checks reject is kept rather than failing the run: code drops
    the questions that are invalid in themselves and keeps the fields and not_asked as written. A key the proposer
    neither asked about nor explained keeps its proposed value (a 'user' source it was not given is written as a
    default by apply_proposal). With a checklist (r3), code also keeps at most catalogue.MAX_EXTRA extra drafts of
    checklist items after the first ``max_questions``; an item still uncovered is traced (``_trace_catalogue``)."""
    def fallback(p: ProposalOut, error: str) -> ProposalOut:
        kc = known_codes()
        valid = p.model_copy(update={"questions": [q for q in p.questions if not question_problems(q, kc)]})
        keep = catalogue.allowed(catalogue.normalize(valid, items, max_questions).questions, max_questions)
        if len(keep) < len(p.questions):
            ctx.trace.event("questions_dropped", by=by, n=len(p.questions) - len(keep))
        return p.model_copy(update={"questions": keep})
    return fallback


# ---------------------------------------------------------------------------
# Nodes
# ---------------------------------------------------------------------------

def node_triage(ctx: Context, profiles: dict[str, Profile]) -> TriageOut:
    system = sys_prompt("triage", guides=("data_guide",)) + "\n\n# Specialists\n" + roster_text(profiles)

    def shape_problems(o: TriageOut) -> list[str]:  # r3: the catalogue's lab items are per concept
        names = {c.name for c in o.concepts}
        bad = [n for n in o.lab_value_concepts if n not in names]
        return [f"lab_value_concepts must name concepts listed in concepts, not {', '.join(bad)}"] if bad else []

    def fallback(o: TriageOut, error: str) -> TriageOut:
        """After the retries, only a lab_value_concepts entry that is not a concept is repaired by code (dropped);
        any other problem fails the run as before."""
        try:
            check(o, shape=False)
        except ValueError:
            raise LLMValidationError(f"triage: no valid reply after the retries: {error}") from None
        names = {c.name for c in o.concepts}
        ctx.trace.event("triage_shape_repaired", dropped=[n for n in o.lab_value_concepts if n not in names])
        return o.model_copy(update={"lab_value_concepts": [n for n in o.lab_value_concepts if n in names]})

    def check(o: TriageOut, shape: bool = True) -> None:
        errs = []
        keys = [k.key for k in o.keys]
        missing = [k for k in FIXED_KEYS if k not in keys]
        extra = [k for k in keys if k not in FIXED_KEYS]
        if missing:
            errs.append(f"keys is missing {', '.join(missing)}")
        if extra:
            errs.append(f"keys must hold only the nine fixed keys, not {', '.join(extra)}")
        if len(keys) != len(set(keys)):
            errs.append("each fixed key once")
        for c in o.concepts:
            if c.owner not in profiles:
                errs.append(f"concept {c.name}: owner must be one of {', '.join(profiles)}")
        listed = [s.specialist for s in o.selected + o.skipped]
        unknown = [s for s in listed if s not in profiles]
        if unknown:
            errs.append(f"unknown specialists {unknown}; use {', '.join(profiles)}")
        absent = [n for n in profiles if n not in listed]
        if absent:
            errs.append(f"list every specialist in selected or skipped; missing {', '.join(absent)}")
        if len(listed) != len(set(listed)):
            errs.append("each specialist once, in selected or skipped")
        if shape:
            errs += shape_problems(o)
        _raise(errs)

    out = ctx.llm.structured("triage", system, f"# Request\n{ctx.state.request.strip()}", TriageOut, check=check,
                             fallback=fallback)
    with ctx.lock:
        spec = ctx.state.spec
        for ks in out.keys:
            if ks.settled and ks.stated.strip():
                spec.set(ks.key, ks.stated.strip(), status=FieldStatus.PROPOSED, source=FieldSource.REQUEST,
                         decided_by="triage", owner=PLANNER)
            else:
                spec.ensure(ks.key, owner=PLANNER)
        for c in out.concepts:
            spec.ensure(f"codes.{c.name}", owner=c.owner)
    return out


def _proposal_prompt(ctx: Context, concepts: list[Concept] | None, feedback: str) -> str:
    s = base_prompt(ctx)
    if concepts is not None:
        s += "\n\n# Your concepts\n" + ("\n".join(f"- {c.name} ({c.role}): {c.description}" for c in concepts)
                                        or "(none assigned)")
    if feedback:
        s += f"\n\n# Audit finding for your fields\n{feedback}"
    return s


def open_planner_keys(ctx: Context) -> list[str]:
    """Fixed keys that triage found open and that the user has not answered yet."""
    keys = [k["key"] for k in (ctx.state.triage or {}).get("keys", []) if not k.get("settled")]
    out = []
    for k in keys:
        f = ctx.state.spec.get(k)
        if f is None or f.source != FieldSource.USER:
            out.append(k)
    return out


def _team_problems(ctx: Context, p: ProposalOut, open_keys: list[str], items: list[catalogue.Item]) -> list[str]:
    """r2's checks of a proposal, and from r3 the checklist's draft allowance, coverage and draft order (``p``
    normalized)."""
    return (proposal_problems(p, _max_drafts(items)) + catalogue.draft_problems(p, items)
            + proposal_coverage(ctx, p, open_keys, MAX_PROPOSER_QUESTIONS) + catalogue_coverage(ctx, p, items)
            + first_draft_problems(p, items))


def first_draft_problems(p: ProposalOut, items: list[catalogue.Item],
                         first: int = MAX_PROPOSER_QUESTIONS) -> list[str]:
    """r3: the tiers hold when a proposer drafts, not only when code queues the drafts. A checklist item of tier 3
    (hospice, transfer, against-advice) may take one of the proposer's first drafts only if no open decision of a
    higher tier is set aside for 'question budget'; otherwise it goes among the extra drafts, which code asks after
    every proposer's first drafts. (dev-r3b, readmission_30d_plain: the planner drafted the transfer item first and
    set aside the window's end, a must-ask decision, for the budget.)"""
    if not items:
        return []
    item_keys = {i.key for i in items}
    higher = [n.key for n in p.not_asked if "budget" in n.reason.lower()
              and n.key not in item_keys and question_tier(n.key) < 3]
    low = [q.key for q in p.questions[:first] if q.item and question_tier(q.key) == 3]
    if not (higher and low):
        return []
    return [f"your first {first} questions are for the open decisions that change the most labels, but checklist "
            f"item {', '.join(low)} (an exclusion of a small group of stays) is among them while "
            f"{', '.join(higher)} is set aside for the question budget: ask the open key among your first {first} "
            f"questions and draft the checklist item after them, as an extra question"]


def _checklist_text(ctx: Context, items: list[catalogue.Item]) -> str:
    return "\n\n" + catalogue.render(items, catalogue_allowance(ctx, items)) if items else ""


def node_planner(ctx: Context, feedback: str = "") -> ProposalOut:
    open_keys = open_planner_keys(ctx)
    items = catalogue_items(ctx, PLANNER)

    def check(p: ProposalOut) -> None:
        _raise(_team_problems(ctx, catalogue.normalize(p, items), open_keys, items))

    prompt = _proposal_prompt(ctx, None, feedback)
    if open_keys:
        prompt += "\n\n# Open keys you own (the request does not settle them)\n" + "\n".join(f"- {k}" for k in open_keys)
    prompt += _checklist_text(ctx, items)
    out = ctx.llm.structured(PLANNER, sys_prompt("planner"), prompt, ProposalOut, check=check,
                             fallback=_proposal_fallback(ctx, PLANNER, MAX_PROPOSER_QUESTIONS, items))
    out = catalogue.normalize(out, items)
    _trace_not_asked(ctx, PLANNER, out)
    _trace_catalogue(ctx, PLANNER, out, items)
    return out


def node_specialist(ctx: Context, prof: Profile, concepts: list[Concept], feedback: str = "") -> ProposalOut:
    system = sys_prompt("specialist", guides=("data_guide",),
                        repl={"{title}": prof.title, "{domain}": prof.domain, "{profile}": prof.notes})
    items = catalogue_items(ctx, prof.name)
    task = _proposal_prompt(ctx, concepts, feedback) + _checklist_text(ctx, items)
    fallback = _proposal_fallback(ctx, prof.role, MAX_PROPOSER_QUESTIONS, items)

    def problems(p: ProposalOut) -> list[str]:
        return _team_problems(ctx, catalogue.normalize(p, items), [], items)

    if not concepts and not feedback:
        out = ctx.llm.structured(prof.role, system, task, ProposalOut, check=lambda p: _raise(problems(p)),
                                 fallback=fallback)
        out = catalogue.normalize(out, items)
        _trace_not_asked(ctx, prof.role, out)
        _trace_catalogue(ctx, prof.role, out, items)
        return out

    def accept(p: ProposalOut) -> str | None:
        errs = problems(p)
        return "; ".join(errs) if errs else None

    res = ctx.llm.tool_loop(prof.role, system, task, [lookup_tool(ctx)], ProposalOut, max_steps=SPECIALIST_STEPS,
                            accept=accept)
    final = catalogue.normalize(res.final, items)
    # a forced final after the step cap may carry a bad question, or extra drafts the checklist does not allow:
    if proposal_problems(final, _max_drafts(items)) or catalogue.draft_problems(final, items):
        final = fallback(res.final, "")  # drop the invalid ones
        if proposal_problems(final, _max_drafts(items)):
            final = final.model_copy(update={"questions": []})
    _trace_not_asked(ctx, prof.role, final)
    _trace_catalogue(ctx, prof.role, final, items)
    return final


# ---------------------------------------------------------------------------
# Answers about code sets, turned into codes by the owner (r2)
# ---------------------------------------------------------------------------

def resolved_codes(ctx: Context) -> dict[str, list[str]]:
    """Codes that implement the user's answer, per answered `codes.<concept>` key (``node_resolve``)."""
    return ctx.state.meta.get("resolved_codes", {})


def resolved_left_out(ctx: Context) -> dict[str, list[str]]:
    """Demo codes the owner left out because of the user's answer, per resolved key (for the lint)."""
    return ctx.state.meta.get("resolved_left_out", {})


def answered_code_keys(ctx: Context) -> list[str]:
    """`codes.<concept>` keys (not thresholds) that hold a user's answer and have no resolved codes yet. A key whose
    resolve failed is not tried again for the same answer."""
    done = resolved_codes(ctx)
    tried = ctx.state.meta.get("resolve_tried", {})
    keys: list[str] = []
    for q in ctx.desk.asked:
        k = q.draft.key
        if (q.answer.strip() == NO_PREFERENCE or not k.startswith("codes.") or k.endswith(".threshold")
                or k in done or k in keys or tried.get(k) == q.answer):
            continue
        f = ctx.state.spec.get(k)
        if f is not None and f.source == FieldSource.USER:
            keys.append(k)
    return keys


def node_resolve(ctx: Context, profiles: dict[str, Profile]) -> int:
    """The specialist who owns an answered code set turns the answer into codes with lookup_codes (an answer is
    plain language, and the implementer has no lookup); code validates the codes and keeps them for the
    implementer, the auditor and the conformance lint. Returns how many code sets were resolved."""
    by_owner: dict[str, list[str]] = defaultdict(list)
    for k in answered_code_keys(ctx):
        owner = _owner(ctx, k)
        if owner in profiles:
            by_owner[owner].append(k)
        else:
            ctx.trace.event("resolve_skipped", key=k, reason="no specialist owns it")
    return sum(_resolve(ctx, profiles[owner], keys) for owner, keys in by_owner.items())


def _resolve(ctx: Context, prof: Profile, keys: list[str]) -> int:
    system = sys_prompt("resolve", guides=("data_guide",),
                        repl={"{title}": prof.title, "{domain}": prof.domain, "{profile}": prof.notes})
    asked = {q.draft.key: q for q in ctx.desk.asked}
    items = [f"## {k}\nQuestion: {asked[k].draft.question}\nAlternatives offered: {asked[k].draft.alternatives[0]} / "
             f"{asked[k].draft.alternatives[1]}\nThe user's answer: {asked[k].answer}" for k in keys]
    task = base_prompt(ctx, "Spec") + "\n\n# Answered code sets to resolve\n" + "\n\n".join(items)

    def problems(o: ResolveOut) -> list[str]:
        got = [c.key for c in o.code_sets]
        errs = [] if sorted(got) == sorted(keys) else [f"give exactly one code set for each of: {', '.join(keys)}"]
        for c in o.code_sets:
            errs += [f"{c.key}: {e}" for e in codesets.entry_problems(c.codes)] if c.codes else [f"{c.key}: no codes"]
            errs += [f"{c.key}: {e}" for e in codesets.twin_problems(c.codes, c.left_out)]
        return errs

    res = ctx.llm.tool_loop(prof.role, system, task, [lookup_tool(ctx)], ResolveOut, max_steps=RESOLVE_STEPS,
                            accept=lambda o: "; ".join(problems(o)) or None)
    n = 0
    with ctx.lock:
        store = ctx.state.meta.setdefault("resolved_codes", {})
        dropped = ctx.state.meta.setdefault("resolved_left_out", {})
        tried = ctx.state.meta.setdefault("resolve_tried", {})
        for k in keys:
            tried[k] = asked[k].answer
        for c in res.final.code_sets:
            # a forced final after the step cap is kept only if every entry checks: a trimmed set would be
            # applied as the whole answer
            if c.key in keys and c.key not in store and c.codes and not codesets.entry_problems(c.codes):
                store[c.key] = [e.strip() for e in c.codes]
                dropped[c.key] = codesets.left_out_codes(c.left_out)
                n += 1
    ctx.trace.event("resolve", by=prof.role, code_sets=[c.model_dump() for c in res.final.code_sets],
                    stopped=res.stopped)
    ctx.sync()
    return n


ADVICE_NOTE = ("Code checked your config against the codes that implement the user's answers (listed in the spec "
               "under their keys), against the demo data and at the trigger's minute. These checks are advice: a "
               "predicate that serves another field, such as a broader outcome or a stay end, may match other codes. "
               "If your config is right, return it unchanged.")
STRICT_NOTE = ("Code checked the windows of your config. Change a flagged construct, or keep it only if the request or "
               "a user's answer requires it: then put those words in `kept`, copied exactly, with the window they "
               "are about (code finds the words).")
RESHOW_NOTE = ("You kept these without words of the request or of a user's answer that code found there. Change the "
               "config, or put those words in `kept`:")
# r3: words that ask for numeric results, which justify a value bound that every recorded value passes: "numeric",
# or a result that has (or lacks) a value, not "a value below 135" (a cut-off)
NUMERIC_WORDS = re.compile(
    r"\b(numeric|numerical|non-?numeric|quantitative)\b"
    r"|\b(has|have|having|with|without|lacks?|lacking|no|missing)\s+(a\s+|any\s+)?(recorded\s+)?values?\b"
    r"(?!\s*(of|below|above|under|over|less|greater|more|lower|higher|between|at|exactly|<|>|=|≤|≥|\d))")


def _answers(ctx: Context) -> list[str]:
    return [q.answer for q in ctx.desk.asked if q.answer.strip() != NO_PREFERENCE]


def _numeric(words: list[str]) -> bool:
    return any(NUMERIC_WORDS.search((w or "").lower()) for w in words)


def _justified(problem: str, kept: list, words: list[str]) -> bool:
    """A check kept with words that code finds in the request or an answer, about a window the check names (the
    names of L1's window list, not other quoted words of the message such as `kept`)."""
    names = re.findall(r"`([^`]+)` \(start_inclusive", problem) or re.findall(r"window `([^`]+)`", problem)
    for k in kept:
        if not grounding.quote_found(k.quote, words):
            continue
        if not names or any(n in k.check for n in names):
            return True
    return False


def config_checks(ctx: Context, config: str, kept: list) -> tuple[list[str], list[str]]:
    """(advice, strict) for a config that runs. Advice: the code-set lints and team_checks' advice. Strict:
    team_checks' strict checks that ``kept`` does not justify with words of the request or an answer."""
    words = [ctx.state.request] + _answers(ctx)
    removed = set() if _numeric(words) else set(codesets.strippable_bounds(config))   # settle_bounds removes these
    vacuous = [] if _numeric(words) else [p for p in codesets.vacuous_bound_problems(config, aces_flag_default=True)
                                          if re.match(r"predicate `([^`]+)`", p).group(1) not in removed]
    event = ctx.state.spec.get("outcome.event")
    answered = event is not None and event.source == FieldSource.USER   # L3 is off once the user said which records
    advice = (codesets.conformance_problems(config, resolved_codes(ctx), resolved_left_out(ctx)) + vacuous
              + codesets.never_matches_problems(config)
              + team_checks.advice_problems(config, words, outcome_answered=answered))
    strict = team_checks.strict_problems(config)
    return advice, [p for p in strict if not _justified(p, kept, words)]


def settle_bounds(ctx: Context, config: str) -> str:
    """A value bound that every recorded value passes only drops results without a number (aces_guide section 3,
    item 10). Unless the request or an answer asks for numeric results, code removes it (r3: a config edit of its
    own, traced ``bound_removed``), if the config still runs; the audit then runs on the edited config."""
    if _numeric([ctx.state.request] + _answers(ctx)):
        return config
    names = codesets.strippable_bounds(config)
    stripped = codesets.strip_value_min(config, names) if names else config
    if stripped == config:
        return config
    demo = run_on_demo(ctx, stripped, "code", "vacuous value bound removed")
    if not demo.get("ok"):
        return config
    ctx.trace.event("bound_removed", by="code", version=len(ctx.state.configs), predicates=names)
    ctx.sync()
    return stripped


SETTLE_STAY_END = False  # r5 (L5), adaptive graph only; off from r6: on heldout-rev5 it edited 2 configs and turned
# one right run wrong (that task's reference counts the trigger's own minute), and it gained nothing on the full data


def settle_stay_end(ctx: Context, config: str) -> str:
    """L5 (r5, adaptive graph only): a window that runs a fixed time from the trigger and forbids only the end of the
    trigger's own kind of stay leaves the trigger's own minute out, since a discharge in that minute ends the previous
    stay (``team_checks.stay_end_windows``). Code sets that one flag (a config edit of its own, traced
    ``stay_end_settled``) if the config still runs; the audit then runs on the edited config. The single agent and
    the fixed workflow do not get it."""
    if not SETTLE_STAY_END or ctx.state.system != "adaptive":
        return config
    names = team_checks.stay_end_windows(config)
    if not names:
        return config
    edited = team_checks.open_start(config, names)
    demo = run_on_demo(ctx, edited, "code", "the trigger's own minute left out of a stay-end window")
    if not demo.get("ok"):
        return config
    ctx.trace.event("stay_end_settled", by="code", version=len(ctx.state.configs), windows=names)
    ctx.sync()
    return edited


def node_implement(ctx: Context, problem: str | None = None, prev: str | None = None) -> str | None:
    """Write (or repair) the config; retry until it runs on the demo data (at most IMPLEMENT_ATTEMPTS calls).

    A config that runs is checked by code (``config_checks``). Each check is shown once per run (kept in
    ``state.meta``), after the problem being repaired; a strict check kept without words of the request or an answer
    is shown once more. If a rewrite made after a check does not run, the last config that ran is returned (trace
    ``lint_reverted``). The config returned passes through ``settle_bounds`` and, in the adaptive graph,
    ``settle_stay_end``."""
    config, last_ok, linted = prev, None, False
    task = problem
    with ctx.lock:
        shown = ctx.state.meta.setdefault("lint_shown", [])
        reshown = ctx.state.meta.setdefault("lint_reshown", [])
    for attempt in range(IMPLEMENT_ATTEMPTS):
        repairing = prev is not None
        prompt = base_prompt(ctx, "Spec")
        if repairing:
            prompt += f"\n\n# Your current config\n```yaml\n{prev.strip()}\n```\n\n# Problem\n{problem}"
        out = ctx.llm.structured("implementer", sys_prompt("implementer_fix" if repairing else "implementer"),
                                 prompt, ImplementerOut)
        demo = run_on_demo(ctx, out.config_yaml, "implementer", "repair" if repairing else "draft")
        ctx.trace.event("config", by="implementer", version=len(ctx.state.configs), demo=demo, notes=out.notes,
                        kept=[k.model_dump() for k in out.kept])
        ctx.sync()
        config = out.config_yaml
        if demo.get("ok"):
            last_ok = config
            advice, strict = config_checks(ctx, config, out.kept)
            new = [p for p in advice + strict if p not in shown]
            again = [p for p in strict if p in shown and p not in reshown]
            if not (new or again) or attempt == IMPLEMENT_ATTEMPTS - 1:
                return settle_stay_end(ctx, settle_bounds(ctx, config))
            with ctx.lock:
                shown.extend(new)
                reshown.extend(again)
            ctx.trace.event("lint", by="code", version=len(ctx.state.configs), problems=new, again=again)
            linted = True
            new_advice = [p for p in new if p in advice]
            new_strict = [p for p in new if p not in advice]
            parts = []
            if new_advice:
                parts.append(ADVICE_NOTE + "\n" + "\n".join(f"- {p}" for p in new_advice))
            if new_strict:
                parts.append(STRICT_NOTE + "\n" + "\n".join(f"- {p}" for p in new_strict))
            if again:
                parts.append(RESHOW_NOTE + "\n" + "\n".join(f"- {p}" for p in again))
            text = "\n\n".join(parts)
            prev, problem = config, (f"{task}\n\n{text}" if task else text)
            continue
        prev, problem = config, f"ACES error on the demo data:\n{demo.get('error')}"
        if task:
            problem += f"\n\nThe problem this config was meant to fix:\n{task}"
    if linted and last_ok is not None and last_ok != config:
        ctx.trace.event("lint_reverted", by="code", version=len(ctx.state.configs))
        return settle_stay_end(ctx, settle_bounds(ctx, last_ok))
    return config


def drop_unknown_static(patients: list[AuditPatient], kc: frozenset[str]) -> tuple[list[AuditPatient], list[str]]:
    """Static events (time null) with an unknown code, such as a bare GENDER, carry no timing: drop them."""
    out, dropped = [], []
    for p in patients:
        keep = [e for e in p.events if e.time is not None or e.code in kc]
        dropped += [e.code for e in p.events if e.time is None and e.code not in kc]
        out.append(p.model_copy(update={"events": keep}) if len(keep) != len(p.events) and keep else p)
    return out, sorted(set(dropped))


def review_criteria(ctx: Context) -> tuple[list[CriterionWords], dict[int, list[str]]]:
    """The criteria of the auditor's review of the spec (r5, adaptive graph only) and, by number, the fields that
    implement each; ([], {}) when no review ran."""
    rev = ctx.state.meta.get("critique") or {}
    return ([CriterionWords.model_validate(c) for c in rev.get("criteria", [])],
            {c["criterion"]: c["keys"] for c in rev.get("checks", [])})


def node_audit_write(ctx: Context) -> list[AuditPatient]:
    kc = known_codes()
    crit, crit_keys = review_criteria(ctx)  # r5: only the adaptive graph reviews the spec; else nothing changes
    schema = AuditorOutR5 if crit else AuditorOut

    def bad(p: AuditPatient) -> list[str]:
        return sorted({e.code for e in p.events if e.code not in kc and e.time is not None})

    def check(o: AuditorOut) -> None:
        errs = [f"patients[{i}]: codes not in the demo vocabulary: {', '.join(bad(p))}"
                for i, p in enumerate(o.patients) if bad(p)]
        if errs:
            raise ValueError("; ".join(errs) + ". Use exact codes from the spec's evidence or the data reference.")
        if crit:
            _raise(critique.coverage_problems(o.patients, len(crit), crit_keys))

    system, prompt = sys_prompt("auditor"), base_prompt(ctx, "Spec")
    examples = answered_examples_text(ctx)
    if examples:
        prompt += ("\n\n# Answered questions and their example patients (make each a test patient with the rows "
                   "its answer implies)\n" + examples)
    if crit:
        prompt += ("\n\n# The criteria from your review of the spec (the request's and the answers' own words)\n"
                   + critique.criteria_text(crit, crit_keys) + "\n\n" + critique.COVERAGE_NOTE)
    try:
        out = ctx.llm.structured("auditor", system, prompt, schema, check=check)
        patients = out.patients
    except LLMValidationError:
        out = ctx.llm.structured("auditor", system, prompt, schema)
        patients = [p for p in out.patients if not bad(p)]
        ctx.trace.event("audit_patients_dropped", n=len(out.patients) - len(patients))
    if crit:  # back to plain test patients, each note naming the words it tests (for the review of a failure)
        ctx.trace.event("audit_criteria", by="auditor", tested=[p.criteria for p in patients],
                        untested=critique.uncovered(patients, len(crit), crit_keys))
        patients = [AuditPatient.model_validate({**p.model_dump(exclude={"criteria"}),
                                                 "note": critique.tag_note(p.note, p.criteria, crit)})
                    for p in patients]
    patients, dropped = drop_unknown_static(patients, kc)
    if dropped:
        ctx.trace.event("audit_static_codes_dropped", codes=dropped)
    return patients


def audit_round(ctx: Context, config: str, patients: list[AuditPatient]) -> AuditReport:
    rep = run_audit(config, patients, ctx.tools)
    with ctx.lock:
        st = ctx.state
        st.audit_reports.append(rep)
        st.audit_patients = [p.model_copy(deep=True) for p in patients]
        if st.pre_audit_config is None and rep.ok:
            st.pre_audit_config = config
        for cv in reversed(st.configs):
            if cv.yaml == config:
                cv.audit = rep
                break
    ctx.trace.event("audit", by="auditor", round=len(ctx.state.audit_reports), passed=rep.n_passed,
                    total=rep.n_patients, report=rep)
    ctx.sync()
    return rep


def node_audit_review(ctx: Context, rep: AuditReport, patients: list[AuditPatient]) -> AuditReviewOut:
    failing = {r.index: r for r in rep.failures()}
    text = "\n\n".join(patient_text(i, patients[i], failing[i].actual) for i in sorted(failing))

    def check(o: AuditReviewOut) -> None:
        errs = []
        seen = [v.patient for v in o.verdicts]
        if sorted(seen) != sorted(failing):
            errs.append(f"give exactly one verdict for each failing patient: {sorted(failing)}")
        for v in o.verdicts:
            if v.category == "expectation_error" and v.corrected_expected is None:
                errs.append(f"patient #{v.patient}: expectation_error needs corrected_expected ([] = excluded)")
        _raise(errs)

    prompt = base_prompt(ctx, "Spec") + f"\n\n# Failing test patients\n{text}"
    return ctx.llm.structured("auditor", sys_prompt("auditor_review"), prompt, AuditReviewOut, check=check)


def node_review(ctx: Context, prof: Profile, config: str) -> ReviewOut:
    system = sys_prompt("reviewer", repl={"{title}": prof.title, "{domain}": prof.domain})
    prompt = base_prompt(ctx, "Spec") + f"\n\n# The team's config\n```yaml\n{config.strip()}\n```"
    return ctx.llm.structured(prof.role, system, prompt, ReviewOut)


# ---------------------------------------------------------------------------
# Routing
# ---------------------------------------------------------------------------

def _owner(ctx: Context, key: str) -> str:
    if key in FIXED_KEYS:
        return PLANNER
    f = ctx.state.spec.get(key)
    return f.owner if f is not None and f.owner in load_profiles() else PLANNER


def _failures_text(rep: AuditReport, patients: list[AuditPatient], only: set[int] | None = None,
                   notes: dict[int, str] | None = None) -> str:
    parts = []
    for r in rep.failures():
        if only is not None and r.index not in only:
            continue
        s = patient_text(r.index, patients[r.index], r.actual)
        if notes and r.index in notes:
            s += f"\n  auditor: {notes[r.index]}"
        parts.append(s)
    return "\n\n".join(parts)


def _propose(ctx: Context, by: str, profiles: dict[str, Profile], concepts: dict[str, list[Concept]],
             feedback: str = "") -> ProposalOut:
    if by == PLANNER:
        return node_planner(ctx, feedback)
    return node_specialist(ctx, profiles[by], concepts.get(by, []), feedback)


def _initial(ctx: Context, adaptive: bool) -> tuple[dict, dict, list[str]]:
    profiles = load_profiles()
    t0 = time.perf_counter()
    tri = node_triage(ctx, profiles)
    concepts: dict[str, list[Concept]] = defaultdict(list)
    for c in tri.concepts:
        concepts[c.owner].append(c)
    if adaptive:
        wanted = {s.specialist for s in tri.selected} | set(concepts)
        chosen = [n for n in profiles if n in wanted]
    else:
        chosen = list(profiles)
    ctx.state.triage = {
        "selected": [s.model_dump() for s in tri.selected], "skipped": [s.model_dump() for s in tri.skipped],
        "concepts": [c.model_dump() for c in tri.concepts], "keys": [k.model_dump() for k in tri.keys],
        "called": chosen, "policy": "adaptive" if adaptive else "fixed",
        "outcome_kind": tri.outcome_kind, "predicts_at_discharge": tri.predicts_at_discharge,
        "lab_value_concepts": list(tri.lab_value_concepts),
    }
    items = catalogue.applicable(ctx.state.triage)
    if items:
        ctx.trace.event("catalogue_items", items=[i.trace() for i in items])
    open_keys = [k.key for k in tri.keys if not k.settled]
    ctx.node("triage", f"open: {', '.join(open_keys) or 'none'}; specialists called: {', '.join(chosen) or 'none'}",
             seconds=time.perf_counter() - t0)

    t0 = time.perf_counter()
    order = [PLANNER] + chosen
    proposals: list[tuple[str, ProposalOut]] = []
    if adaptive:  # independent proposals in parallel; applied in a fixed order
        with ThreadPoolExecutor(max_workers=min(4, len(order))) as ex:
            futs = [(by, ex.submit(_propose, ctx, by, profiles, concepts)) for by in order]
            proposals = [(by, f.result()) for by, f in futs]
        for by, p in proposals:
            apply_proposal(ctx, p, by)
    else:  # fixed order, each sees the spec so far
        for by in order:
            p = _propose(ctx, by, profiles, concepts)
            apply_proposal(ctx, p, by)
            proposals.append((by, p))
    ctx.node("proposals", f"{len(proposals)} proposers, {sum(len(p.fields) for _, p in proposals)} fields, "
             f"{sum(len(p.questions) for _, p in proposals)} candidate questions", seconds=time.perf_counter() - t0)

    t0 = time.perf_counter()
    n = ask_round(ctx, proposals)
    confirm_all(ctx)
    ctx.node("questions", f"{n} asked ({ctx.desk.remaining} left)", seconds=time.perf_counter() - t0)
    if answered_code_keys(ctx):
        t0 = time.perf_counter()
        n = node_resolve(ctx, profiles)
        ctx.node("resolve", f"{n} answered code sets turned into codes", seconds=time.perf_counter() - t0)
    return profiles, concepts, chosen


def _implement_and_audit(ctx: Context) -> tuple[str | None, list[AuditPatient]]:
    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=2) as ex:  # the auditor never sees the config
        f_cfg = ex.submit(node_implement, ctx)
        f_pat = ex.submit(node_audit_write, ctx)
        config, patients = f_cfg.result(), f_pat.result()
    runs = bool(ctx.state.configs and ctx.state.configs[-1].demo and ctx.state.configs[-1].demo.get("ok"))
    ctx.node("implement+audit", f"config {'runs' if runs else 'does not run'} on the demo data; "
             f"{len(patients)} audit patients", seconds=time.perf_counter() - t0)
    return config, patients


def _finish(ctx: Context, config: str | None, stopped: str) -> None:
    ctx.state.final_config = config
    ctx.state.stopped = stopped
    ctx.sync()


# The parts of ``state.meta`` that follow from the spec (code sets resolved from it, no-preference keeps). They are
# put back with the spec (r4); question counters and records of what was asked are not.
SPEC_META_KEYS = ("resolved_codes", "resolved_left_out", "resolve_tried", "no_preference_kept")


def spec_snapshot(ctx: Context) -> tuple[TaskSpec, dict]:
    """The spec and its ``SPEC_META_KEYS``, copied before the owners are consulted after an audit (r4)."""
    with ctx.lock:
        meta = ctx.state.meta
        return ctx.state.spec.model_copy(deep=True), {k: copy.deepcopy(meta[k]) for k in SPEC_META_KEYS if k in meta}


def restore_spec(ctx: Context, snap: tuple[TaskSpec, dict]) -> None:
    """Put back the spec, in place, and its ``SPEC_META_KEYS`` as ``spec_snapshot`` copied them (r4)."""
    spec, meta = snap
    with ctx.lock:
        for name in type(spec).model_fields:
            setattr(ctx.state.spec, name, copy.deepcopy(getattr(spec, name)))
        for k in SPEC_META_KEYS:
            if k in meta:
                ctx.state.meta[k] = copy.deepcopy(meta[k])
            else:
                ctx.state.meta.pop(k, None)


def answered_since(ctx: Context, snap: tuple[TaskSpec, dict]) -> list[str]:
    """The keys a user's answer has set since ``snap`` was taken: the field's source is now the user and was not, or
    its value changed. A "no preference" reply sets none (``apply_answer``)."""
    before = snap[0]
    keys = []
    for k, f in ctx.state.spec.fields.items():
        b = before.get(k)
        if f.source == FieldSource.USER and (b is None or b.source != FieldSource.USER or b.value != f.value):
            keys.append(k)
    return sorted(keys)


def rows_as_expected(actual: list[tuple[str, bool]]) -> list[ExpectedLabel] | None:
    """The rows a config produced for a patient (``PatientResult.actual``) as its expected rows; None when they repeat
    a prediction time, which expected rows may not (``AuditPatient``)."""
    if len({t for t, _ in actual}) != len(actual):
        return None
    return [ExpectedLabel(prediction_time=t, label=lab) for t, lab in actual]


# ---------------------------------------------------------------------------
# r5 (adaptive graph only): the auditor reviews the spec against the request's words before the config and the test
# patients are written (agents/critique.py)
# ---------------------------------------------------------------------------

def node_criteria(ctx: Context) -> CriteriaOut:
    """The reading step: the request and the answers only, no spec. Code keeps the criteria whose quotes it finds and
    the qualifiers that are words of their criterion (``critique.criteria_problems``)."""
    texts = critique.user_texts(ctx.state.request, ctx.desk.asked)
    dropped: list[str] = []

    def fallback(o: CriteriaOut, _error: str) -> CriteriaOut:
        errs, kept = critique.criteria_problems(o, texts)
        dropped.extend(errs)
        return kept

    out = ctx.llm.structured("auditor", critique.reading_system(),
                             critique.reading_prompt(ctx.state.request, ctx.desk.asked), CriteriaOut,
                             check=lambda o: _raise(critique.criteria_problems(o, texts)[0]), fallback=fallback)
    if dropped:
        ctx.trace.event("criteria_dropped", by="code", problems=dropped)
    return out


def node_critique(ctx: Context, criteria: list[CriterionWords]) -> CritiqueOut:
    """The check, with a filtered context (the request, the answers, the criteria and each field's value); code keeps
    only the findings whose quotes it finds, and asks for a finding wherever a qualifier is not kept
    (``critique.critique_problems``)."""
    spec, texts = ctx.state.spec, critique.user_texts(ctx.state.request, ctx.desk.asked)
    dropped: list[str] = []

    def fallback(o: CritiqueOut, _error: str) -> CritiqueOut:
        errs, kept = critique.critique_problems(o, spec, texts, criteria)
        dropped.extend(errs)
        return kept

    prompt = (critique.reading_prompt(ctx.state.request, ctx.desk.asked)
              + f"\n\n# Your criteria (from the words alone)\n{critique.criteria_list_text(criteria)}"
              + f"\n\n# The spec (each field's value)\n{critique.spec_values_text(spec, resolved_codes(ctx), _key_order)}")
    out = ctx.llm.structured("auditor", critique.critique_system(), prompt, CritiqueOut,
                             check=lambda o: _raise(critique.critique_problems(o, spec, texts, criteria)[0]),
                             fallback=fallback)
    if dropped:
        ctx.trace.event("critique_dropped", by="code", problems=dropped)
    return critique.critique_problems(out, spec, texts, criteria)[1]  # also drops invalid keys from the checks


def node_revise(ctx: Context, by: str, profiles: dict[str, Profile], findings: list[CritiqueFinding]) -> RevisionOut:
    """The owner of the reviewed fields revises each one or keeps it, with the words that support it."""
    keys = {f.key for f in findings}
    if by == PLANNER:
        role, repl = PLANNER, {"{title}": "planner", "{domain}": PLANNER_DOMAIN, "{profile}": ""}
    else:
        prof = profiles[by]
        role, repl = prof.role, {"{title}": prof.title, "{domain}": prof.domain, "{profile}": prof.notes}
    prompt = base_prompt(ctx, "Spec") + "\n\n# The auditor's review of your fields\n" + critique.findings_text(findings)
    return ctx.llm.structured(role, sys_prompt("revise", repl=repl), prompt, RevisionOut,
                              check=lambda r: _raise(critique.revision_problems(r, keys)),
                              fallback=lambda r, _e: critique.revision_fallback(r, keys))


def critique_round(ctx: Context, profiles: dict[str, Profile]) -> None:
    """Review the spec, send each finding to the owner of its field, apply what the owners revise (only the reviewed
    fields), and ask an owner's question if a slot is left. The review's criteria stay in ``state.meta`` for the
    test patients (``node_audit_write``)."""
    t0 = time.perf_counter()
    criteria = node_criteria(ctx).criteria
    rev = node_critique(ctx, criteria)
    with ctx.lock:
        ctx.state.meta["critique"] = {"criteria": [c.model_dump() for c in criteria],
                                      "checks": [c.model_dump() for c in rev.checks],
                                      "findings": [f.model_dump() for f in rev.findings]}
    ctx.trace.event("critique", by="auditor", criteria=[c.model_dump() for c in criteria],
                    checks=[{**c.model_dump(), "follows": critique.follows(c)} for c in rev.checks],
                    findings=[f.model_dump() for f in rev.findings])
    by_owner: dict[str, list[CritiqueFinding]] = defaultdict(list)
    for f in rev.findings:
        by_owner[_owner(ctx, f.key)].append(f)
    props: list[tuple[str, ProposalOut]] = []
    revised: list[str] = []
    kept: list[str] = []
    for by, findings in by_owner.items():
        keys = {f.key for f in findings}
        out = node_revise(ctx, by, profiles, findings)
        p = ProposalOut(fields=[fv for fv in out.fields if fv.key in keys],
                        questions=[TeamQuestionDraft.model_validate(q.model_dump()) for q in out.questions
                                   if q.key in keys])
        before = {k: f.value for k, f in ctx.state.spec.fields.items()}
        apply_proposal(ctx, p, by)
        changed = sorted(k for k in keys if ctx.state.spec.get(k) is not None
                         and ctx.state.spec.get(k).value != before.get(k))
        revised += changed
        kept += sorted(k.key for k in out.kept if k.key in keys)
        props.append((by, p))
        ctx.trace.event("critique_revision", by=by, revised=changed, kept=[k.model_dump() for k in out.kept],
                        questions=[q.key for q in p.questions])
    n_asked = ask_round(ctx, props) if any(p.questions for _, p in props) else 0
    confirm_all(ctx)
    if n_asked and answered_code_keys(ctx):
        node_resolve(ctx, profiles)
    with ctx.lock:
        ctx.state.meta["critique"].update({"revised": revised, "kept": kept, "asked": n_asked})
    ctx.node("critique", f"{len(criteria)} criteria, {len(rev.findings)} findings on the spec; "
             f"{len(revised)} fields revised, {len(kept)} kept, {n_asked} asked", seconds=time.perf_counter() - t0)


# ---------------------------------------------------------------------------
# r6 step B: two independent reviews of the final config, then one revision the implementer judges (adaptive graph
# only; agents/config_review.py, after the teammate's B2 design)
# ---------------------------------------------------------------------------

REVIEW_CONFIG = False  # r6 step B, adaptive graph only; off by default: on heldout-rev6b the reviewers raised 1 issue
# in 30 reviews, the one revision it led to turned a right run wrong on the demo and hidden patients, and the review
# costs a median of 30k tokens a run (PROGRESS, Decisions, "Adaptive r6")


def review_sources(ctx: Context) -> dict[str, list[str]]:
    """The texts a reviewer may quote, by source name (``config_review.SOURCES``)."""
    return {"request": [ctx.state.request], "answer": _answers(ctx), "spec": [render_spec(ctx)],
            "conventions": [prompts.load("team_conventions")],
            "guide": [prompts.load("aces_guide"), prompts.load("data_guide")]}


def _audit_summary(rep: AuditReport, patients: list[AuditPatient]) -> str:
    lines = [f"The config passes {rep.n_passed} of the auditor's {rep.n_patients} test patients:"]
    for r in rep.results:
        lines.append(f"- {'pass' if r.passed else 'FAIL'} ({', '.join(r.probes) or '-'}): {patients[r.index].note}")
    return "\n".join(lines)


def _demo_counts(ctx: Context, config: str) -> str:
    demo = next((cv.demo for cv in reversed(ctx.state.configs) if cv.yaml == config and cv.demo), None) or {}
    if not demo.get("ok"):
        return "(not recorded)"
    return (f"{demo.get('rows')} rows, {demo.get('positive')} positive, {demo.get('patients')} patients "
            "(counts only; no rows are shown)")


def node_config_review(ctx: Context, lens: str, config: str, patients: list[AuditPatient],
                       rep: AuditReport) -> ConfigReviewOut:
    """One reviewer, one lens (``config_review.LENSES``). Code checks each issue's quote against the source it names
    and its patient's codes; after the retries, the issues that pass both are kept (none if the reply never
    parsed)."""
    title, text = config_review.LENSES[lens]
    kc = known_codes()
    srcs = review_sources(ctx)

    def check(o: ConfigReviewOut) -> None:
        _raise(config_review.quote_problems(o.issues, srcs) + config_review.code_problems(o.issues, kc))

    def keep_valid(o: ConfigReviewOut, error: str) -> ConfigReviewOut:
        return ConfigReviewOut(issues=config_review.valid_issues(o.issues, srcs, kc))

    system = sys_prompt("config_review", repl={"{lens_title}": title, "{lens}": text})
    prompt = (base_prompt(ctx, "Spec") + f"\n\n# The team's config\n```yaml\n{config.strip()}\n```"
              + f"\n\n# The config on the demo data\n{_demo_counts(ctx, config)}"
              + f"\n\n# The auditor's test patients\n{_audit_summary(rep, patients)}")
    try:
        return ctx.llm.structured(config_review.ROLE[lens], system, prompt, ConfigReviewOut, check=check,
                                  fallback=keep_valid)
    except LLMValidationError as e:  # a review that never parsed does not erase the config (as in B2)
        ctx.trace.event("config_review_unavailable", lens=lens, error=str(e)[:500])
        return ConfigReviewOut(issues=[])


def _issues_text(shown: list[tuple[str, ConfigIssue, PatientResult]]) -> str:
    parts = []
    for n, (lens, iss, res) in enumerate(shown, 1):
        produced = [tuple(r) for r in res.actual]
        parts.append(f"# Issue {n} (reviewer: {config_review.LENSES[lens][0]})\n{iss.issue}\n"
                     f"  source: {iss.source}; quote: \"{iss.quote}\"\n  proposed action: {iss.proposed_action}\n"
                     + patient_text(n, iss.patient, produced).replace(f"## Patient #{n}", "  patient", 1))
    return "\n\n".join(parts)


def node_config_revise(ctx: Context, config: str, shown: list[tuple[str, ConfigIssue, PatientResult]]
                       ) -> ConfigRevisionOut:
    def check(o: ConfigRevisionOut) -> None:
        got = sorted(d.issue for d in o.decisions)
        if got != list(range(1, len(shown) + 1)):
            _raise([f"give exactly one decision for each issue 1-{len(shown)}"])

    prompt = (base_prompt(ctx, "Spec") + f"\n\n# Your current config\n```yaml\n{config.strip()}\n```\n\n"
              + _issues_text(shown))
    return ctx.llm.structured("implementer", sys_prompt("implementer_review"), prompt, ConfigRevisionOut, check=check)


def config_review_round(ctx: Context, config: str, patients: list[AuditPatient],
                        rep: AuditReport) -> tuple[str, AuditReport]:
    """r6 step B (adaptive graph only): two reviewers, in parallel and independently, each return at most three
    issues with a quote and a patient; code runs the current config on each patient and keeps the issues it shows
    (``config_review.classify``); the implementer judges them and revises once; code keeps the revision only if
    ``config_review.gate_problems`` finds nothing, and then records its audit. Returns the config and its audit."""
    if not REVIEW_CONFIG or ctx.state.system != "adaptive" or not rep.ok or not patients:
        return config, rep
    t0 = time.perf_counter()
    summary = "no issue shown"
    try:
        with ThreadPoolExecutor(max_workers=len(config_review.LENSES)) as ex:
            futs = {lens: ex.submit(node_config_review, ctx, lens, config, patients, rep)
                    for lens in config_review.LENSES}
            outs = {lens: f.result() for lens, f in futs.items()}
        shown: list[tuple[str, ConfigIssue, PatientResult]] = []
        record = []
        for lens, out in outs.items():
            for iss in out.issues:
                r = run_audit(config, [iss.patient], ctx.tools, base_id=config_review.REVIEW_ID_BASE)
                verdict = config_review.classify(r)
                record.append({"lens": lens, "verdict": verdict, **iss.model_dump(exclude={"patient"}),
                               "error": r.error})
                if verdict == "shown":
                    shown.append((lens, iss, r.results[0]))
        ctx.trace.event("config_review", by="reviewers", issues=record,
                        raised={lens: len(o.issues) for lens, o in outs.items()}, shown=len(shown))
        ctx.sync()
        if not shown:
            summary = f"{len(record)} issues raised, none shown on its patient"
            return config, rep
        rev = node_config_revise(ctx, config, shown)
        applied = [shown[d.issue - 1] for d in rev.decisions if d.decision == "applied"]
        decisions = [d.model_dump() for d in rev.decisions]
        if not applied or rev.config_yaml.strip() == config.strip():
            ctx.trace.event("config_revision", by="implementer", decisions=decisions, kept=False,
                            problems=["no issue applied" if not applied else "the config is unchanged"])
            ctx.sync()
            summary = f"{len(shown)} issues shown, none applied"
            return config, rep
        demo = run_on_demo(ctx, rev.config_yaml, "implementer", "revision after the config review")
        after = fixed = None
        if demo.get("ok"):
            after = run_audit(rev.config_yaml, patients, ctx.tools)
            fixed = run_audit(rev.config_yaml, [iss.patient for _, iss, _ in applied], ctx.tools,
                              base_id=config_review.REVIEW_ID_BASE)
        problems = config_review.gate_problems(rep, after, fixed, bool(demo.get("ok")))
        ctx.trace.event("config_revision", by="implementer", decisions=decisions, kept=not problems,
                        problems=problems, notes=rev.notes, version=len(ctx.state.configs))
        ctx.sync()
        if problems:
            summary = f"{len(shown)} issues shown, {len(applied)} applied; revision refused by code"
            return config, rep
        summary = f"{len(shown)} issues shown, {len(applied)} applied; revision kept"
        return rev.config_yaml, audit_round(ctx, rev.config_yaml, patients)
    except BudgetExceeded as e:  # the token cap: the config as the audit left it stands
        ctx.trace.event("config_review_budget", error=str(e)[:500])
        summary = "stopped at the token cap"
        return config, rep
    finally:
        ctx.node("config review", summary, seconds=time.perf_counter() - t0)


REVIEW_SPEC = False  # r5's review of the spec against the request's words; off from r6: on heldout-rev5 it raised
# findings in 2 of 15 runs, changed no run's status, and raised adaptive's median tokens from 156k to 177k


def run_adaptive(ctx: Context) -> None:
    profiles, concepts, _ = _initial(ctx, adaptive=True)
    if REVIEW_SPEC:
        critique_round(ctx, profiles)  # r5
    config, patients = _implement_and_audit(ctx)
    if not config or not patients:
        return _finish(ctx, config, "no_audit")
    rep = audit_round(ctx, config, patients)
    revised: set[int] = set()
    for rnd in range(1, ctx.caps.max_repair_rounds + 1):
        if rep.all_passed:
            break
        if not rep.ok:  # the config broke on the patients: treat as a config bug
            config = node_implement(ctx, f"The config fails on the test patients: {rep.error}", config)
            ctx.state.repair_rounds = rnd
            rep = audit_round(ctx, config, patients)
            continue
        t0 = time.perf_counter()
        review = node_audit_review(ctx, rep, patients)
        config_bugs: dict[int, str] = {}
        ambiguous: dict[str, list[str]] = defaultdict(list)
        ambiguous_keys: dict[int, str] = {}  # patient -> the key of its first ambiguity verdict
        n_fixed_expect = 0
        routes = []
        for v in review.verdicts:
            if v.category == "expectation_error" and v.patient not in revised:
                patients[v.patient] = patients[v.patient].model_copy(update={"expected": v.corrected_expected})
                revised.add(v.patient)
                n_fixed_expect += 1
                routes.append({**v.model_dump(), "sent_to": "auditor (expectation corrected)"})
            elif v.category in ("spec_ambiguity", "expectation_error"):
                owner = _owner(ctx, v.key)
                ambiguous[owner].append(f"- {v.key} (patient #{v.patient}): {v.explanation}")
                ambiguous_keys.setdefault(v.patient, v.key)
                routes.append({**v.model_dump(), "sent_to": f"{owner} (owner of the field)"})
            else:
                config_bugs[v.patient] = f"{v.key}: {v.explanation}"
                routes.append({**v.model_dump(), "sent_to": "implementer"})
        ctx.trace.event("review", by="auditor", round=rnd, verdicts=routes)
        changed_keys: list[str] = []
        answered: list[str] = []
        opened: list[int] = []
        if ambiguous:
            snap = spec_snapshot(ctx)
            props = []
            for by, items in ambiguous.items():
                before = {k: f.value for k, f in ctx.state.spec.fields.items()}
                p = _propose(ctx, by, profiles, concepts, feedback="\n".join(items))
                apply_proposal(ctx, p, by)
                props.append((by, p))
                changed_keys += [k for k, f in ctx.state.spec.fields.items() if before.get(k) != f.value]
            n_asked = ask_round(ctx, props)
            answered = answered_since(ctx, snap)
            if answered:  # the user answered: the revised spec stands, and the config follows it
                confirm_all(ctx)
                node_resolve(ctx, profiles)
            else:
                # r4: no answer from the user, so no new information. The spec goes back to what it was, and the
                # config stands for these patients: the spec does not decide them, so the rows the config produced
                # become their expected rows and they no longer count against it (nor as config bugs).
                restore_spec(ctx, snap)
                produced = {r.index: r.actual for r in rep.results}
                not_opened = []
                for i in sorted(ambiguous_keys):
                    rows = rows_as_expected(produced[i]) if i in produced and 0 <= i < len(patients) else None
                    if rows is None:
                        not_opened.append(i)
                        continue
                    patients[i] = patients[i].model_copy(update={"expected": rows})
                    config_bugs.pop(i, None)
                    opened.append(i)
                ctx.trace.event("ambiguity_open", by="code", round=rnd, owners=sorted(ambiguous), asked=n_asked,
                                patients=opened, keys=[ambiguous_keys[i] for i in opened], not_opened=not_opened)
                ctx.sync()
        if config_bugs or answered:
            problem = ""
            if config_bugs:
                problem += ("The auditor ran test patients on your config. For these patients the expected rows follow "
                            "from the spec, so the config must change:\n\n"
                            + _failures_text(rep, patients, set(config_bugs), config_bugs))
            if answered:
                problem += ("\n\nThe spec was revised after the audit" + (f" ({', '.join(sorted(set(changed_keys)))})"
                            if changed_keys else "") + "; implement the current spec.")
            config = node_implement(ctx, problem.strip(), config)
        ctx.state.repair_rounds = rnd
        ctx.node(f"repair {rnd}", f"{len(config_bugs)} config bugs, {sum(len(v) for v in ambiguous.values())} spec "
                 f"ambiguities, {n_fixed_expect} expectations corrected"
                 + (f", {len(opened)} patients left open (no answer from the user)" if opened else ""),
                 seconds=time.perf_counter() - t0)
        rep = audit_round(ctx, config, patients)
    config, rep = config_review_round(ctx, config, patients, rep)  # r6 step B
    _finish(ctx, config, "audit_pass" if rep.all_passed else "repair_cap")


def run_fixed(ctx: Context) -> None:
    profiles, _, _ = _initial(ctx, adaptive=False)
    config, patients = _implement_and_audit(ctx)
    if not config or not patients:
        return _finish(ctx, config, "no_audit")
    rep = audit_round(ctx, config, patients)
    for rnd in range(1, ctx.caps.max_repair_rounds + 1):
        if rep.all_passed:
            return _finish(ctx, config, "audit_pass")
        t0 = time.perf_counter()
        if rep.ok:
            problem = ("The auditor ran test patients on your config and these did not get the expected rows:\n\n"
                       + _failures_text(rep, patients))
        else:
            problem = f"The config fails on the test patients: {rep.error}"
        config = node_implement(ctx, problem, config)
        reviews = [(name, node_review(ctx, prof, config)) for name, prof in profiles.items()]
        issues = [f"- {name}: [{i.key or 'general'}] {i.problem}" for name, r in reviews for i in r.issues]
        ctx.trace.event("review", by="specialists", round=rnd,
                        issues=[{"by": name, "key": i.key, "problem": i.problem} for name, r in reviews for i in r.issues])
        if issues:
            config = node_implement(ctx, "Specialists reviewed your config against the spec and found:\n"
                                    + "\n".join(issues), config)
        ctx.state.repair_rounds = rnd
        ctx.node(f"repair {rnd}", f"implementer revised; {len(issues)} review issues", seconds=time.perf_counter() - t0)
        rep = audit_round(ctx, config, patients)
    _finish(ctx, config, "audit_pass" if rep.all_passed else "repair_cap")


__all__ = ["run_adaptive", "run_fixed", "PROMPTS", "all_prompt_names"]
