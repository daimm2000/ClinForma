"""The record-rule audit wave (variant audit_v2): one guarded extra audit after the unchanged v1 adaptive loop.

``run_adaptive_v2`` runs v1's ``run_adaptive`` first, unchanged. If v1 ends with ``audit_pass``, one extra auditor
call follows. It never sees the config, and it writes at most 8 irregular-record patients under three general
record rules (``prompts/rules.md``). Code then checks each patient's structure and the coverage, runs the patients
on v1's config and checks only whether samples exist at the times each patient states. Failures go to one review
(config_bug or drop; a statement is never rewritten), and config bugs go to the unchanged implementer. A repair is
accepted only if every first-wave patient still passes (g1), the demo rows are identical (g2) and every active
record patient now passes (g3); otherwise v1's config stands.

The wave asks no question, writes nothing to the spec and leaves v1's bookkeeping (status, stopped, repair rounds,
audit reports and patients, pre-audit config, spec, questions, triage, nodes) as it was. It emits no 'audit' or
'review' event and calls no ``ctx.node``. Its own record is in ``meta['auditor']['wave']`` and ``audit_v2.json``.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import traceback
from collections import Counter
from functools import lru_cache
from pathlib import Path

from clinforma import prompts
from clinforma.agents import workflow
from clinforma.agents.schemas import AuditPatient
from clinforma.agents.toolkit import Context
from clinforma.audit import AuditReport, run_audit
from clinforma.llm import BudgetExceeded, LLMError, LLMValidationError, SpendCapReached
from clinforma.spec import parse_dt
from clinforma.tools.lookup_codes import known_codes
from clinforma.trace import json_default
from clinforma.variants import audit_v2 as pkg
from clinforma.variants.audit_v2 import rules as R
from clinforma.variants.audit_v2.schemas import RecordAuditOut, RecordPatient, WaveReviewOut

WAVE_MIN_HEADROOM = 150_000     # tokens the run must have left under its cap before the wave starts
WAVE_TOKEN_CAP = 150_000        # tokens the wave may use in all
IMPLEMENT_RESERVE = 50_000      # tokens a repair attempt may need; an attempt starts only if it fits under the cap
RECORD_ID_BASE = 9_900_001      # subject ids of record patients (first-wave patients: 9,800,001+)
MAX_RECORD_PATIENTS = 8
DETAIL_FILE = "audit_v2.json"
PROMPT_DIR = Path(__file__).resolve().parent / "prompts"

PROBLEM_HEAD = ("The auditor ran test patients with irregular stay records on your config. For each patient below, "
                "the spec read with the record rules decides whether a sample exists at the stated times, so the "
                "config must change. Only the stated times are checked; labels and other rows are not.")
PROBLEM_TAIL = ("These patients have irregular records; change only how the config handles them: its rows on ordinary "
                "patients and on the demo data must stay the same.")
PARTIAL_NOTE = ("Your previous repair kept the team's other test patients and the demo rows; the patients above still "
                "fail. Continue from it.")


# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------

@lru_cache(maxsize=None)
def load(name: str) -> str:
    """Text of the variant's ``prompts/<name>.md`` (stripped, as prompts.load does). Loaded by path, never through
    clinforma.prompts, so the run's meta['prompts'] stays v1's."""
    return (PROMPT_DIR / f"{name}.md").read_text(encoding="utf-8").strip()


def writer_system() -> str:
    return "\n\n".join([prompts.load("team"), load("writer"), load("rules"), prompts.load("data_guide"),
                        prompts.keys_text()])


def review_system() -> str:
    return "\n\n".join([prompts.load("team"), load("review"), load("rules"), prompts.load("data_guide"),
                        prompts.keys_text()])


# ---------------------------------------------------------------------------
# Pieces
# ---------------------------------------------------------------------------

def config_sha(text: str | None) -> str | None:
    """sha256 of a config's text (the same name as fullscore.config_sha)."""
    return None if text is None else hashlib.sha256(text.encode("utf-8")).hexdigest()


def spec_text(ctx: Context) -> str:
    return "\n".join(f.value for f in ctx.state.spec.fields.values() if f.value)


def facts_text(facts: R.Facts) -> str:
    return R.facts_text(facts)


def to_audit_patient(p: RecordPatient) -> AuditPatient:
    note = f"[record rule {p.rule}, {R.KIND_NAME[p.stay]} stay, {p.record}] {p.note}"
    return AuditPatient(probes=p.probes, note=note, events=[e.model_dump() for e in p.events], expected=[])


def states_text(p: RecordPatient) -> str:
    if p.no_samples:
        return "no sample at all"
    parts = []
    if p.sample_at:
        parts.append("a sample at " + ", ".join(R.fmt(parse_dt(t)) for t in p.sample_at))
    if p.no_sample_at:
        parts.append("no sample at " + ", ".join(R.fmt(parse_dt(t)) for t in p.no_sample_at))
    return "; ".join(parts)


def record_text(i: int, p: RecordPatient, actual: list | None, note: str | None = None) -> str:
    ev = "\n".join(f"    {e.time or '(static)':16} {e.code}" + (f" = {e.value}" if e.value is not None else "")
                   for e in p.events)
    s = (f"## Patient #{i} (rule {p.rule}, {R.KIND_NAME[p.stay]} stay, {p.record}; tests: "
         f"{', '.join(p.probes) or '-'}): {p.note}\n  events:\n{ev}\n  states: {states_text(p)}")
    if actual is not None:
        got = ", ".join(f"{t} {'positive' if lab else 'negative'}" for t, lab in actual) or "no rows"
        s += f"\n  the config produced: {got}"
    if note:
        s += f"\n  auditor: {note}"
    return s


def writer_problems(out: RecordAuditOut, facts: R.Facts, stays_match: str | None) -> None:
    msgs = R.writer_messages(out, facts, stays_match, known_codes())
    if msgs:
        raise ValueError("; ".join(msgs))


def problem_text(patients: list[RecordPatient], show: list[int], actual: dict[int, list],
                 notes: dict[int, str], retry_note: str = "") -> str:
    blocks = "\n\n".join(record_text(i, patients[i], actual.get(i), notes.get(i)) for i in show)
    text = f"{PROBLEM_HEAD}\n\n{load('rules')}\n\n{blocks}\n\n{PROBLEM_TAIL}"
    return text + (f"\n\n{retry_note}" if retry_note else "")


def rejected_note(demo_ok: bool, g1: AuditReport, v1_demo: Counter | None, cand_demo: Counter | None) -> str:
    if not demo_ok or cand_demo is None:
        why = "it does not run on the demo data"
    else:
        reasons = []
        if not g1.all_passed:
            failing = [f"#{r.index}" for r in g1.failures()] if g1.ok else []
            reasons.append(f"the team's other test patients {', '.join(failing)} now fail" if failing
                           else "the team's other test patients now fail")
        if v1_demo is None or cand_demo != v1_demo:
            before = sum(v1_demo.values()) if v1_demo is not None else 0
            reasons.append(f"the demo rows changed ({before} before, {sum(cand_demo.values())} after)")
        why = "; ".join(reasons)
    return f"Your previous repair was not used: {why}. Start again from this config."


def demo_rows(ctx: Context, config: str) -> Counter | None:
    """The multiset of (subject_id, prediction_time, label) a config gives on the demo data; None when it fails."""
    res = ctx.tools.call("run_aces", {"config_yaml": config, "dataset": "demo", "max_rows": 100000})
    if not isinstance(res, dict) or not res.get("ok"):
        return None
    return Counter((int(r["subject_id"]), R.fmt(parse_dt(r["prediction_time"])), bool(r["label"]))
                   for r in res["rows"])


def audit_records(ctx: Context, config: str, pats: list[AuditPatient]) -> AuditReport:
    return run_audit(config, pats, ctx.tools, base_id=RECORD_ID_BASE)


# ---------------------------------------------------------------------------
# LLM nodes
# ---------------------------------------------------------------------------

def node_record_write(ctx: Context, facts: R.Facts, stays_match: str | None) -> RecordAuditOut:
    prompt = workflow.base_prompt(ctx, "Spec") + "\n\n" + facts_text(facts)
    return ctx.llm.structured("auditor", writer_system(), prompt, RecordAuditOut,
                              check=lambda o: writer_problems(o, facts, stays_match))


def node_record_review(ctx: Context, patients: list[RecordPatient], failing: dict[int, list]) -> WaveReviewOut:
    blocks = "\n\n".join(record_text(i, patients[i], failing[i]) for i in sorted(failing))

    def check(o: WaveReviewOut) -> None:
        seen = [v.patient for v in o.verdicts]
        if sorted(seen) != sorted(failing):
            raise ValueError(f"give exactly one verdict for each failing patient: {sorted(failing)}")

    prompt = workflow.base_prompt(ctx, "Spec") + "\n\n# Failing irregular-record patients\n" + blocks
    return ctx.llm.structured("auditor", review_system(), prompt, WaveReviewOut, check=check)


# ---------------------------------------------------------------------------
# The wave
# ---------------------------------------------------------------------------

def _skip(rec: dict, reason: str, why: str) -> None:
    rec["outcome"], rec["reason"] = f"skipped:{reason}", why
    return None


def _wave(ctx: Context, rec: dict, detail: dict):
    """Steps 4-9. Returns (candidate, its demo summary, its g1 report) when a repair is accepted, else None; the
    outcome is in ``rec``."""
    st = ctx.state
    v1 = st.final_config
    rounds_left = ctx.caps.max_repair_rounds - st.repair_rounds
    rec["rounds_left"] = rounds_left
    cap, used = ctx.llm.budget.token_cap, ctx.llm.budget.total.tokens
    stays = R.mentions_stays(spec_text(ctx))
    if st.stopped != "audit_pass":
        return _skip(rec, "not_audit_pass", f"v1 stopped with {st.stopped}")
    if rounds_left <= 0:
        return _skip(rec, "no_rounds", f"{st.repair_rounds} repair rounds used of {ctx.caps.max_repair_rounds}")
    if cap is not None and cap - used < WAVE_MIN_HEADROOM:
        return _skip(rec, "headroom", f"{cap - used} tokens left under the cap, fewer than {WAVE_MIN_HEADROOM}")
    if not stays:
        return _skip(rec, "no_stays", "the spec does not mention stays")
    if not st.audit_patients:
        return _skip(rec, "no_first_wave", "no first-wave patients")

    facts = R.compute_facts(st.audit_patients)
    detail["facts"] = facts.to_dict()
    detail["stays_match"] = stays
    try:
        out = node_record_write(ctx, facts, stays)
    except LLMValidationError as e:
        rec["outcome"], rec["reason"] = "writer_invalid", str(e)[:2000]
        ctx.trace.event("audit_wave_write", ok=False, error=str(e)[:2000])
        return None
    detail["writer"] = out.model_dump(mode="json")
    rec["rules"] = {r.rule: r.applies for r in out.rules}
    rec["n_patients"] = len(out.patients)
    patients = list(out.patients)
    pats, dropped = workflow.drop_unknown_static([to_audit_patient(p) for p in patients], known_codes())
    ctx.trace.event("audit_wave_write", ok=True, rules=rec["rules"], n_patients=len(patients),
                    records=[{"rule": p.rule, "record": p.record, "stay": p.stay} for p in patients],
                    static_codes_dropped=dropped)
    if not patients:
        rec["outcome"], rec["reason"] = "clean", "no record patients"
        return None

    rep = audit_records(ctx, v1, pats)
    if not rep.ok:
        rec["outcome"], rec["reason"] = "aces_error", str(rep.error)[:2000]
        ctx.trace.event("audit_wave_check", ok=False, error=rep.error)
        return None
    actual = {r.index: r.actual for r in rep.results}
    detail["rows"] = {"v1": actual}
    held = [R.holds(actual[i], p) for i, p in enumerate(patients)]
    failing = [i for i, h in enumerate(held) if not h]
    rec["failing"] = failing
    ctx.trace.event("audit_wave_check", ok=True, config_sha=config_sha(v1), holds=held, failing=failing)
    if not failing:
        rec["outcome"], rec["reason"] = "clean", "every statement holds on v1's config"
        return None

    try:
        review = node_record_review(ctx, patients, {i: actual[i] for i in failing})
    except LLMValidationError as e:
        rec["outcome"], rec["reason"] = "review_invalid", str(e)[:2000]
        ctx.trace.event("audit_wave_review", ok=False, error=str(e)[:2000])
        return None
    verdicts = {v.patient: v for v in review.verdicts}
    rec["verdicts"] = {str(i): verdicts[i].verdict for i in failing}
    detail["verdict_reasons"] = {str(i): {"verdict": verdicts[i].verdict, "key": verdicts[i].key,
                                          "reason": verdicts[i].reason} for i in failing}
    ctx.trace.event("audit_wave_review", ok=True, verdicts=[v.model_dump() for v in review.verdicts])
    active = [i for i in range(len(patients)) if not (i in verdicts and verdicts[i].verdict == "drop")]
    bugs = [i for i in failing if verdicts[i].verdict == "config_bug"]
    if not bugs:
        rec["outcome"], rec["reason"] = "all_dropped", "every failing patient was dropped"
        return None

    notes = {i: f"{verdicts[i].key}: {verdicts[i].reason}" for i in bugs}
    base, show, base_actual, retry = v1, bugs, actual, ""
    v1_demo: Counter | None = None
    detail.setdefault("problems", [])
    detail.setdefault("candidates", {})
    detail.setdefault("guards", [])
    for n in range(1, rounds_left + 1):
        wave_tokens = ctx.llm.budget.total.tokens - rec["tokens_before"]
        if wave_tokens + IMPLEMENT_RESERVE > WAVE_TOKEN_CAP:
            rec["outcome"], rec["reason"] = "wave_token_cap", (f"{wave_tokens} wave tokens; an attempt needs "
                                                               f"{IMPLEMENT_RESERVE} under {WAVE_TOKEN_CAP}")
            return None
        problem = problem_text(patients, show, base_actual, notes, retry)
        detail["problems"].append(problem)
        shadow = dataclasses.replace(ctx, state=st.model_copy(deep=True), run_dir=None)
        cand = workflow.node_implement(shadow, problem, base)
        cv = next((c for c in reversed(shadow.state.configs) if c.yaml == cand), None)
        demo_ok = bool(cv is not None and cv.demo and cv.demo.get("ok"))
        g1_rep = run_audit(cand, st.audit_patients, ctx.tools)
        if v1_demo is None:
            v1_demo = demo_rows(ctx, v1)
        cand_demo = demo_rows(ctx, cand)
        g1 = g1_rep.all_passed
        g2 = v1_demo is not None and cand_demo is not None and cand_demo == v1_demo
        g3_rep = audit_records(ctx, cand, pats)
        cand_actual = {r.index: r.actual for r in g3_rep.results} if g3_rep.ok else {}
        g3_failing = [i for i in active if not (g3_rep.ok and R.holds(cand_actual[i], patients[i]))]
        g3 = g3_rep.ok and not g3_failing
        accepted = demo_ok and g1 and g2 and g3
        sha = config_sha(cand)
        attempt = {"n": n, "base_sha": config_sha(base), "candidate_sha": sha, "demo_ok": demo_ok, "g1": g1,
                   "g2": g2, "g3": g3, "accepted": accepted}
        rec["attempts"].append(attempt)
        detail["candidates"][sha] = cand
        detail["rows"][sha] = cand_actual if g3_rep.ok else {"error": g3_rep.error}
        detail["guards"].append({
            "n": n, "g1_failing": [r.index for r in g1_rep.failures()] if g1_rep.ok else None,
            "g1_error": None if g1_rep.ok else g1_rep.error,
            "demo_rows_v1": None if v1_demo is None else sum(v1_demo.values()),
            "demo_rows_candidate": None if cand_demo is None else sum(cand_demo.values()),
            "g3_failing": g3_failing, "g3_error": None if g3_rep.ok else g3_rep.error})
        ctx.trace.event("audit_wave_attempt", **attempt)
        if accepted:
            rec["outcome"], rec["reason"], rec["accepted_sha"] = "repaired", f"attempt {n} accepted", sha
            return cand, (cv.demo if cv is not None else None), g1_rep
        if demo_ok and g1 and g2:
            base, show, base_actual, retry = cand, g3_failing, cand_actual, PARTIAL_NOTE
        else:
            retry = rejected_note(demo_ok, g1_rep, v1_demo, cand_demo)
    rec["outcome"], rec["reason"] = "not_repaired", f"{len(rec['attempts'])} attempts, none accepted"
    return None


def _commit(ctx: Context, rec: dict, detail: dict, accepted) -> None:
    """Write the wave's record, and v1's config replaced by the accepted repair (only when one was accepted)."""
    st = ctx.state
    rec["tokens"] = ctx.llm.budget.total.tokens - rec["tokens_before"]
    with ctx.lock:
        st.meta.setdefault("auditor", {"variant": pkg.VARIANT})["wave"] = rec
        if rec.get("outcome") == "repaired" and accepted is not None:
            cand, demo, g1_rep = accepted
            st.add_config(cand, "implementer", "repair", demo=demo)
            st.configs[-1].audit = g1_rep
            st.final_config = cand
    if ctx.run_dir is not None:
        try:
            path = Path(ctx.run_dir) / DETAIL_FILE
            path.write_text(json.dumps({"wave": rec, **detail}, indent=1, default=json_default) + "\n")
        except OSError as e:  # the record in meta and the trace still say what happened
            rec.setdefault("errors", []).append(f"{DETAIL_FILE} not written: {e}")
    ctx.trace.event("audit_wave_end", outcome=rec.get("outcome"), reason=rec.get("reason"), tokens=rec["tokens"],
                    accepted_sha=rec.get("accepted_sha"))
    ctx.sync()


def run_wave(ctx: Context) -> None:
    """Steps 3-11: the marker, the wave and its commit. v1 has already run on ``ctx``."""
    st = ctx.state
    fresh = sum(1 for r in ctx.trace.records if r.get("kind") == "llm_call" and r.get("cached") is False)
    rec = {"outcome": None, "reason": "", "v1_stopped": st.stopped, "v1_final_sha": config_sha(st.final_config),
           "fresh_calls_before_wave": fresh, "tokens_before": ctx.llm.budget.total.tokens, "tokens": 0,
           "rounds_left": None, "rules": {}, "n_patients": 0, "failing": [], "verdicts": {}, "attempts": [],
           "accepted_sha": None}
    detail: dict = {"errors": []}
    ctx.trace.event("audit_wave", v1_stopped=st.stopped, v1_final_sha=rec["v1_final_sha"],
                    fresh_calls_before_wave=fresh, tokens_before=rec["tokens_before"])
    accepted = None
    try:
        accepted = _wave(ctx, rec, detail)
    except SpendCapReached as e:
        rec["outcome"], rec["reason"] = "spend_cap", str(e)[:2000]
        raise
    except BudgetExceeded as e:
        rec["outcome"], rec["reason"] = "budget", str(e)[:2000]
    except LLMError as e:
        rec["outcome"], rec["reason"] = "llm_error", f"{type(e).__name__}: {e}"[:2000]
    except Exception as e:  # the wave must never take v1's result away
        rec["outcome"], rec["reason"] = "error", f"{type(e).__name__}: {e}"[:2000]
        detail["errors"].append(traceback.format_exc())
    finally:
        _commit(ctx, rec, detail, accepted)


def run_adaptive_v2(ctx: Context) -> None:
    """v1's adaptive loop, unchanged, then the record-rule wave."""
    ctx.state.meta["auditor"] = {"variant": pkg.VARIANT, "stamp": pkg.stamp()}
    ctx.trace.event("auditor_variant", variant=pkg.VARIANT, stamp=ctx.state.meta["auditor"]["stamp"])
    pkg._V1(ctx)
    run_wave(ctx)
