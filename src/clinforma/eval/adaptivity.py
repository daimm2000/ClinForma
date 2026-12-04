"""When the adaptive graph helps: a descriptive analysis of one batch (the proposal's research question).

The proposal asks whether selectively involving the relevant specialty agents makes the translation more correct
and more efficient, and names three adaptive aspects: which specialists participate, what information they
exchange, and when audit feedback requires further consultation.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Iterable

import yaml

from clinforma.agents.profiles import load_profiles
from clinforma.eval import describe as ds
from clinforma.eval.check_task import TaskFolder
from clinforma.eval.scorer import SPECIALIST_ROLE, received_in_answers, role_tokens, trace_file
from clinforma.spec import default_owner, is_valid_key, match_key, parse_key
from clinforma.state import RunState

# ---------------------------------------------------------------------------
# Which specialists a task needs (section a)
# ---------------------------------------------------------------------------

FAMILY_MARKS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("critical_care", ("ICU_ADMISSION", "ICU_DISCHARGE", "PROCEDURE//START", "PROCEDURE//END", "INFUSION//")),
    ("lab", ("LAB//", "ICU_CHART//", "Blood Pressure", "Weight (Lbs", "BMI (kg", "Height (Inches")),
    ("pharmacy", ("MEDICATION//",)),
)
"""The code families each profile's notes name (``prompts/profiles/*.md``): a code pattern that contains one of the
marks (after its backslashes are dropped) is of that profile's domain."""

CREATININE = "50912"
"""Serum creatinine, ``LAB//RESULT//50912//mg/dL``: the nephrology profile names it, so a lab code with this item id
is of the nephrology domain too."""

ICD_CODES: dict[tuple[str, str], dict[str, tuple[str, ...]]] = {
    ("DIAGNOSIS", "10CM"): {
        "cardiology": tuple(f"I{n:02d}" for n in range(53)),       # I00-I52: diseases of the heart, hypertension
        "critical_care": ("A40", "A41", "R652"),                    # sepsis, severe sepsis, septic shock
        "nephrology": ("N17", "N18", "N19", "Z992"),                # kidney failure, CKD, dialysis status
    },
    ("DIAGNOSIS", "9CM"): {
        "cardiology": tuple(str(n) for n in range(390, 430)),       # 390-429: the same, ICD-9
        "critical_care": ("038", "99591", "99592", "78552"),
        "nephrology": ("584", "585", "586", "V4511"),
    },
    ("PROCEDURE", "9CM"): {
        "cardiology": ("35", "36", "37"),                           # operations on the heart
        "critical_care": ("967",),                                  # invasive mechanical ventilation
        "nephrology": ("3995", "5498"),                             # hemodialysis, peritoneal dialysis
    },
    ("PROCEDURE", "10PCS"): {
        "cardiology": ("02",),                                      # heart and great vessels
        "critical_care": ("5A19",),                                 # respiratory ventilation
        "nephrology": ("5A1D",),                                    # urinary filtration (dialysis)
    },
}
"""The ICD codes of each profile's domain, by kind and version (MEDS writes them without dots). A code stem of a
pattern belongs to a profile when it and one of these codes start the same way (one is a prefix of the other)."""

STRUCTURAL = ("HOSPITAL_ADMISSION", "HOSPITAL_DISCHARGE", "MEDS_DEATH", "MEDS_BIRTH", "GENDER", "RACE", "INSURANCE",
              "LANGUAGE", "MARITAL_STATUS", "TRANSFER_TO", "ED_REGISTRATION", "ED_OUT")
"""Admission, discharge, death, birth and demographic codes: the planner's (it owns the fixed keys and the
non-clinical criteria), so they make no specialist relevant."""

_ICD_TAG = re.compile(r"(9CM|10CM|10PCS)//")
_NOT_LITERAL = re.compile(r"\[[^\]]*\]|\{[^}]*\}|\\.")       # character classes, repetition counts, escapes
_STEM = re.compile(r"[A-Z0-9]+")


def _icd_profiles(text: str) -> set[str]:
    """The profiles whose ICD codes one of the pattern's code stems starts like (``ICD_CODES``)."""
    kinds = [k for k in ("DIAGNOSIS", "PROCEDURE") if k in text] or ["DIAGNOSIS"]
    clean = _NOT_LITERAL.sub("", text)
    tags = list(_ICD_TAG.finditer(clean))
    out: set[str] = set()
    for i, tag in enumerate(tags):
        segment = clean[tag.end():tags[i + 1].start() if i + 1 < len(tags) else len(clean)]
        for stem in (s for s in _STEM.findall(segment) if len(s) >= 2):
            for kind in kinds:
                for profile, codes in ICD_CODES.get((kind, tag.group(1)), {}).items():
                    if any(stem.startswith(c) or c.startswith(stem) for c in codes):
                        out.add(profile)
    return out


def code_profiles(pattern: str) -> set[str] | None:
    """The specialists whose domain a predicate's code (an exact code or an ACES regex) is of: the code families of
    ``FAMILY_MARKS``, creatinine, and the ICD codes of ``ICD_CODES``. An empty set for the planner's codes
    (``STRUCTURAL``); None for a code that no rule covers (unmapped)."""
    text = str(pattern).replace("\\", "") if "\\" in str(pattern) else str(pattern)
    found = {profile for profile, marks in FAMILY_MARKS if any(m in text for m in marks)}
    if "LAB//" in text and CREATININE in text:
        found.add("nephrology")
    if _ICD_TAG.search(str(pattern)):
        found |= _icd_profiles(str(pattern))
    if found:
        return found
    return set() if any(s in text for s in STRUCTURAL) else None


def predicate_codes(config: dict) -> tuple[list[tuple[str, str]], list[str]]:
    """((predicate, code pattern) for every code of the config's predicates and patient demographics, the predicates
    with a value bound). A code is a string, ``{regex: ...}`` or ``{any: [...]}`` (ACES); derived predicates have
    none."""
    codes, bounded = [], []
    for section in ("predicates", "patient_demographics"):
        for name, pred in (config.get(section) or {}).items() if isinstance(config.get(section), dict) else ():
            if not isinstance(pred, dict):
                continue
            code = pred.get("code")
            if isinstance(code, str):
                codes.append((str(name), code))
            elif isinstance(code, dict) and isinstance(code.get("regex"), str):
                codes.append((str(name), code["regex"]))
            elif isinstance(code, dict) and isinstance(code.get("any"), list):
                codes += [(str(name), str(c)) for c in code["any"]]
            if pred.get("value_min") is not None or pred.get("value_max") is not None:
                bounded.append(str(name))
    return codes, bounded


def _threshold_owner() -> str:
    """Who the frozen key list gives a threshold to (``codes.<concept>.threshold``): the lab specialist."""
    return default_owner("codes.x.threshold")


def relevance(reference_yaml: str, hidden_keys: Iterable[str]) -> dict:
    """The specialists a task needs, by a fixed rule on the task's own files (section a):

    - every code of ``reference.yaml``'s predicates (and patient demographics) names the specialists of its domain
      (``code_profiles``): the codes are what a correct config has to get right, so the specialist whose profile
      covers them is the one whose knowledge the task needs;
    - a predicate with a value bound, and a ``codes.<concept>.threshold`` key of ``hidden_spec.yaml``, are
      thresholds, which the frozen key list gives to the lab specialist (``spec.default_owner``);
    - admission, discharge, death, birth and demographic codes are the planner's and make no specialist relevant;
      a code that no rule covers is listed in ``unmapped`` and makes none relevant either.

    Returns ``{"relevant": sorted profiles, "because": {profile: sorted reasons}, "unmapped": sorted codes}``, or
    ``{"relevant": None, "error": ...}`` when the reference cannot be read."""
    try:
        config = yaml.safe_load(reference_yaml)
    except yaml.YAMLError as e:
        return {"relevant": None, "because": {}, "unmapped": [], "error": f"reference.yaml: {type(e).__name__}"}
    if not isinstance(config, dict):
        return {"relevant": None, "because": {}, "unmapped": [], "error": "reference.yaml: not a mapping"}
    because: dict[str, set[str]] = {}
    unmapped: set[str] = set()
    codes, bounded = predicate_codes(config)
    for _, code in codes:
        profiles = code_profiles(code)
        if profiles is None:
            unmapped.add(code)
        for p in profiles or ():
            because.setdefault(p, set()).add(code)
    lab = _threshold_owner()
    for name in bounded:
        because.setdefault(lab, set()).add(f"a value bound (predicate {name})")
    for key in hidden_keys:
        if is_valid_key(key) and parse_key(key)[0] == "codes.threshold":
            because.setdefault(lab, set()).add(key)
    return {"relevant": sorted(because), "because": {p: sorted(v) for p, v in sorted(because.items())},
            "unmapped": sorted(unmapped)}


def task_relevance(task: TaskFolder) -> dict:
    """``relevance`` of a task folder: its ``reference.yaml`` and the keys of its ``hidden_spec.yaml``."""
    return relevance(task.reference_yaml, task.hidden_spec.fields)


# ---------------------------------------------------------------------------
# What one run did (sections b and c): from its score row, saved state and trace
# ---------------------------------------------------------------------------

PLANNER = "planner"
NOT_RECORDED = "not recorded"


def role_of(name: str | None) -> str | None:
    """The role an agent's name is metered under: a specialist profile becomes ``specialist:<name>``
    (``scorer.SPECIALIST_ROLE``); planner, triage, user, single, implementer and auditor stay as they are."""
    if name is None:
        return None
    return SPECIALIST_ROLE + name if name in load_profiles() else name


def read_trace(state: RunState | None) -> list[dict] | None:
    """The run's trace records in order (``scorer.trace_file``); None without a saved state or a trace. A line that
    is not JSON is skipped."""
    path = trace_file(state) if state is not None else None
    if path is None:
        return None
    out = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(rec, dict):
            out.append(rec)
    return out


def final_fields(state: RunState | None) -> dict[str, int] | None:
    """Per role: the fields of the final spec whose value it set (``decided_by``; ``user`` for an answer,
    ``triage`` for what the request stated). A field that holds no value is not counted; None without a state."""
    if state is None:
        return None
    out: Counter = Counter()
    for f in state.spec.fields.values():
        if f.value is not None:
            out[role_of(f.decided_by) or NOT_RECORDED] += 1
    return dict(out)


def called_specialists(state: RunState | None) -> list[str] | None:
    """The specialists the run called, as triage recorded them (``triage["called"]``: for the adaptive graph the
    selected specialists and the owners of the concepts it found, for the fixed workflow every profile); None for
    a run without a saved state or a triage record (the single agent)."""
    if state is None or not state.triage or "called" not in state.triage:
        return None
    return list(state.triage.get("called") or [])


def _question_rounds(state: RunState, trace: list[dict] | None) -> list[int | None]:
    """For each question of the state: 0 when it was asked before the first audit round, else the repair round that
    followed the audit round before it (audit round r is followed by repair round r: its review, the consultation
    of the owners and their questions). The fixed workflow asks only before the audit, and so does an adaptive run
    without a repair round; otherwise the rounds come from the trace's audit records, which every trace has, and
    its answers, which must be the state's questions in order (None for every question when they are not, or
    without a trace). None for the single agent."""
    n = len(state.questions)
    if state.system == "single":
        return [None] * n
    if state.system == "fixed" or state.repair_rounds == 0:
        return [0] * n
    if trace is None:
        return [None] * n
    rnd, got = 0, []
    for e in trace:
        if e.get("kind") == "audit" and e.get("by", "auditor") == "auditor":
            rnd += 1
        elif e.get("kind") == "answer":
            got.append((e.get("asked_by"), e.get("key"), rnd))
    if [(b, k) for b, k, _ in got] != [(q.asked_by, q.draft.key) for q in state.questions]:
        return [None] * n
    return [r for _, _, r in got]


def run_questions(state: RunState | None, task: TaskFolder | None, trace: list[dict] | None) -> list[dict] | None:
    """One record per question the user answered: who asked it (``by``, and ``role`` as metered), its key, the
    hidden-spec key it matched (``spec.match_key`` with the hidden spec's aliases), the must-ask decisions its
    answer carries (``scorer.received_in_answers``: received, key-matched, as the scorer counts them) and its round
    (``_question_rounds``). Without the task folder ``matched`` and ``received`` are None; None without a state."""
    if state is None:
        return None
    aliases = task.hidden_spec.aliases() if task is not None else None
    out = []
    for q, rnd in zip(state.questions, _question_rounds(state, trace)):
        key = q.draft.key
        out.append({"by": q.asked_by, "role": role_of(q.asked_by), "key": key,
                    "matched": match_key(key, aliases) if aliases is not None else None,
                    "received": received_in_answers(task, [q.answer]) if task is not None else None,
                    "round": rnd})
    return out


def token_measure(rows: list[dict]) -> str:
    """The token measure of a set of rows, as describe's cost table takes it: ``spent`` (plan §3) when every row
    holds it per role, else ``metered``."""
    return ds._token_measure([ds.Run(r) for r in rows])


def run_tokens(row: dict, state: RunState | None, measure: str) -> tuple[int | None, dict[str, int] | None]:
    """(tokens of the run, tokens per role) under the measure. A row without the per-role split takes it from the
    run's meter (``scorer.role_tokens``) when the measure is ``metered`` and the state is saved."""
    if measure == "spent":
        return row.get("tokens_spent"), row.get("tokens_spent_by_role")
    by_role = row.get("tokens_by_role")
    if by_role is None and state is not None and state.usage.get("by_role"):
        by_role = role_tokens(state.usage)
    return row.get("tokens"), by_role


def _route(sent_to: object) -> tuple[str, str | None]:
    """(route, owner) of an auditor verdict from where the adaptive graph sent it (``workflow.run_adaptive``):
    the implementer (a config bug), the auditor (an expectation it corrected), or the owner of the field, the
    planner or a specialist (a spec ambiguity, or an expectation already corrected once)."""
    text = str(sent_to or "")
    if text.startswith("implementer"):
        return "implementer", None
    if text.startswith("auditor"):
        return "auditor", None
    m = re.match(r"(\S+) \(owner of the field\)", text)
    if m:
        owner = m.group(1)
        return ("planner" if owner == PLANNER else "specialist"), owner
    return NOT_RECORDED, None


def expected_reviews(state: RunState) -> set[tuple[str, int]]:
    """The reviews a run's trace records, as (who reviewed, repair round): in the adaptive graph the auditor reviews
    the failures of each repair round whose audit round ran (``workflow.run_adaptive``; a config that failed on the
    patients goes back to the implementer unreviewed); in the fixed workflow the specialists review the config in
    every repair round (``workflow.run_fixed``). Traces written before the reviews were recorded (December 3, before
    13:21) have none."""
    reports = state.audit_reports
    if state.system == "adaptive":
        return {("auditor", r) for r in range(1, state.repair_rounds + 1) if r <= len(reports) and reports[r - 1].ok}
    if state.system == "fixed":
        return {("specialists", r) for r in range(1, state.repair_rounds + 1)}
    return set()


def audit_facts(state: RunState | None, trace: list[dict] | None, questions: list[dict] | None) -> dict | None:
    """What the audit did in one run (section c).

    ``rounds`` audit reports, ``rounds_not_run`` of them where the config failed on the patients, ``failing``
    patient results over the rounds that ran; from the trace's review records: the auditor's ``verdicts`` (round,
    class, where it was sent: implementer, auditor, planner or specialist, and whether the owner it was sent to
    asked the user in that round), the ``consultations`` (one per owner and round) and the specialists' review
    ``issues`` of the fixed workflow; ``repair_questions``, the questions asked in a repair round
    (``_question_rounds``). A run whose trace lacks a review it should hold (``expected_reviews``: no trace, or one
    written before the reviews were recorded) has the review fields as None (``recorded`` False); a run without a
    review needs no trace."""
    if state is None:
        return None
    reports = state.audit_reports
    ran = [r for r in reports if r.ok]
    reviews = [e for e in trace or [] if e.get("kind") == "review"]
    expected = expected_reviews(state)
    recorded = not expected or (trace is not None and expected <= {(e.get("by"), e.get("round")) for e in reviews})
    rounds_known = questions is not None and all(q["round"] is not None for q in questions)

    def asked(rnd: int, owner: str) -> bool | None:
        return any(q["round"] == rnd and q["by"] == owner for q in questions) if rounds_known else None

    verdicts = consultations = issues = None
    if recorded:
        verdicts, consultations, issues = [], [], []
        for e in reviews:
            rnd = e.get("round")
            if e.get("by") == "auditor":
                for v in e.get("verdicts") or []:
                    route, owner = _route(v.get("sent_to"))
                    verdicts.append({"round": rnd, "category": v.get("category"), "key": v.get("key"),
                                     "route": route, "owner": owner,
                                     "asked": asked(rnd, owner) if owner is not None else None})
                    if owner is not None and not any(c["round"] == rnd and c["owner"] == owner for c in consultations):
                        consultations.append({"round": rnd, "owner": owner, "asked": asked(rnd, owner)})
            elif e.get("by") == "specialists":
                issues += [{"round": rnd, "role": role_of(i.get("by")), "key": i.get("key")}
                           for i in e.get("issues") or []]
    return {
        "rounds": len(reports), "rounds_not_run": len(reports) - len(ran),
        "failing": sum(r.n_patients - r.n_passed for r in ran), "recorded": recorded,
        "review_rounds": len(reviews) if recorded else None,
        "verdicts": verdicts, "consultations": consultations, "issues": issues,
        "repair_questions": [q for q in questions if q["round"] >= 1] if rounds_known else None,
    }
