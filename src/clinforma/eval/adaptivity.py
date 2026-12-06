"""When the adaptive graph helps: a descriptive analysis of one batch (the proposal's research question).

    python -m clinforma.eval.adaptivity results/eval/<name> [--runs N] [--demo-preview] [--per-task]

writes ``adaptivity.json``, ``adaptivity.md`` and ``fig_adaptivity.png`` (with a PDF copy) into the batch folder and
prints the Markdown. The proposal asks
whether selectively involving the relevant specialty agents makes the translation more correct and more efficient,
and names three adaptive aspects: which specialists take part, what they exchange, and when audit feedback asks
for further consultation. One table each, then two that set the adaptive graph beside the fixed workflow:

- a, ``selection_table``: for each adaptive run, the specialists it called (``triage.called``) against those the
  task needs, by a fixed rule on the task's own files (``relevance``: the code families of the reference's
  predicates, and its thresholds); per task and in total the relevant ones called and not called, those called
  without need, and the runs that called 0, 1, or 2 or more;
- b, ``exchange_table``: per system and role (triage, planner, each specialist, implementer, auditor, the single
  agent, and the user's answers), the fields of the final spec it set, the questions it asked, how many received a
  must-ask answer (key-matched, as the scorer reads received) or were filed under an unmatched key, and its tokens;
- c, ``audit_table``: audit rounds, failing patients, the auditor's verdicts by class and where the adaptive graph
  sent them, the consultations of field owners and whether they asked the user, the questions of the repair rounds,
  the fixed workflow's review issues, and repaired and regressed runs (as describe's gate table counts them);
- d, ``skip_table``: for each adaptive run and the fixed run of the same task and run index, the fixed run's
  tokens on the specialists the adaptive run skipped, and what it got from them that the adaptive run lacks;
- e, ``paired_table``: the two runs side by side (correct, specialists, questions, must-ask answers, decisions
  asked about, tokens) and the tasks where they differ in correctness or in the decisions asked about, the
  candidates for when the adaptive graph helps.

Descriptive only: counts and no test (analysis plan §11). Everything comes from the score rows, the runs' saved
states and traces (``results/runs/<run_id>``), the task folders, and ``coverage.jsonl`` when the folder has it.
Tokens are on one measure for every system (``token_measure``): spent (plan §3) when every score row of the labels
compared (``measure_labels``: the adaptive labels and the fixed one) holds it, else metered; the tables and the
figure name it, and a run of another label whose row lacks it is left out of the tokens.

Correctness is the one every other table uses (``fulldata.check``, plan §3): in a folder that ``fullscore apply``
wrote, every status is the full data's and nothing is stamped. Any other folder holds correctness on the demo data
and the hidden patients: its outputs start with ``fulldata.PREVIEW_STAMP`` (``"preview"`` is the JSON's first
key), and a held-out one is refused (exit 3; the message names the commands that score it on the full data)
unless ``--demo-preview`` is given.

A held-out batch, scored on the full data or not, gets aggregate outputs only, as describe gives them (CLAUDE.md
hard rule 2): adaptivity.md, adaptivity.json and what is printed hold the totals per system and role and name no
task, key, question or code, nor a value per task (``counts_only``), and the figure is over all tasks; an error
then shows only its type. ``--per-task`` writes the analysis with its per-task tables into ``adaptivity_tasks.md``
(``TASKS_MD``), whose first line says that it is for Howie's eyes only (``rows.FOR_HOWIE``); git ignores it, and
nothing of it is printed. Once ``lock.json`` gives R, run indices R and above are left out
(``lock.confirmatory_rows``); ``--runs N`` leaves out run indices N and above. The lock is a process rule: a
held-out batch with run indices above 0 and no lock is analysed all the same, with a warning on stderr and
``PROCESS_STAMP`` with the reason on its outputs and figure (``process_warnings``; ``--runs 1`` keeps to run 0 and
needs neither). The outputs name the version of this analysis and the commit that produced them (``produced_by``).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import yaml

from clinforma.agents.profiles import load_profiles
from clinforma.eval import describe as ds
from clinforma.eval import fulldata
from clinforma.eval import lock as data_lock
from clinforma.eval.check_task import TaskFolder, load_task
from clinforma.eval.errors import scored_against
from clinforma.eval.provenance import git_state
from clinforma.eval.rows import (FOR_HOWIE, for_howie, is_heldout, library_messages_silenced, load_rows, rescore_info,
                                 stamped, stamped_json)
from clinforma.eval.scorer import SPECIALIST_ROLE, received_in_answers, role_tokens, trace_file
from clinforma.paths import REPO_ROOT
from clinforma.spec import default_owner, is_valid_key, match_key, parse_key
from clinforma.state import RunState, is_single_agent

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
_ICD_KIND = re.compile(r"\(?((?:DIAGNOSIS|PROCEDURE)(?:\|(?:DIAGNOSIS|PROCEDURE))*)\)?//$")
_NOT_LITERAL = re.compile(r"\[[^\]]*\]|\{[^}]*\}|\\.")       # character classes, repetition counts, escapes
_STEM = re.compile(r"[A-Z0-9]+")
ICD_KINDS = ("DIAGNOSIS", "PROCEDURE")


def _icd_kinds(before: str) -> tuple[str, ...]:
    """The kinds a version tag of a pattern is of, from ``before``, the pattern up to the tag: the kind named just
    before the ``ICD//`` that precedes the tag (``DIAGNOSIS//ICD//(9CM//428|10CM//I50)`` gives both tags the
    diagnosis kind), both kinds when that name is itself an alternation (``(DIAGNOSIS|PROCEDURE)//ICD//``), and
    both when no kind is named there (``.*//ICD//``), since the pattern then matches codes of either kind."""
    i = before.rfind("ICD//")
    m = _ICD_KIND.search(before[:i]) if i >= 0 else None
    return tuple(k for k in ICD_KINDS if k in m.group(1).split("|")) if m else ICD_KINDS


def _icd_profiles(text: str) -> set[str]:
    """The profiles whose ICD codes one of the pattern's code stems starts like (``ICD_CODES``), each stem read as a
    code of its version tag (9CM, 10CM, 10PCS) and of the kind that tag is of (``_icd_kinds``): in
    ``^DIAGNOSIS//ICD//9CM//584|^PROCEDURE//ICD//9CM//3995`` the 3995 is the procedure 39.95 (hemodialysis), not a
    diagnosis 399.x."""
    clean = _NOT_LITERAL.sub("", text)
    tags = list(_ICD_TAG.finditer(clean))
    out: set[str] = set()
    for i, tag in enumerate(tags):
        kinds = _icd_kinds(clean[:tag.start()])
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


def final_field_keys(state: RunState | None) -> dict[str, list[str]] | None:
    """Per role: the keys of the final spec whose value it set (``decided_by``; ``user`` for an answer, ``triage``
    for what the request stated). A field that holds no value is left out; None without a state."""
    if state is None:
        return None
    out: dict[str, list[str]] = {}
    for key, f in state.spec.fields.items():
        if f.value is not None:
            out.setdefault(role_of(f.decided_by) or NOT_RECORDED, []).append(key)
    return out


def final_fields(state: RunState | None) -> dict[str, int] | None:
    """Per role: how many fields of the final spec it set (``final_field_keys``); None without a state."""
    keys = final_field_keys(state)
    return None if keys is None else {role: len(v) for role, v in keys.items()}


def called_specialists(state: RunState | None) -> list[str] | None:
    """The specialists the run called, as triage recorded them (``triage["called"]``: for the adaptive graph the
    selected specialists and the owners of the concepts it found, for the fixed workflow every profile); None for
    a run without a saved state or a triage record (the single agent)."""
    if state is None or not state.triage or "called" not in state.triage:
        return None
    return list(state.triage.get("called") or [])


WORKFLOW_ENDS = ("audit_pass", "repair_cap", "no_audit")
"""How the fixed workflow and the adaptive graph end a run themselves (``workflow._finish``). Any other end (the
token cap, the spend cap, a model error, a crash: ``orchestrator``) stops the run wherever it is."""


def stopped_in_repair(state: RunState) -> bool:
    """Whether the run stopped inside the repair round that follows its last audit round: that audit did not pass
    every patient, and the run did not end by its workflow (``WORKFLOW_ENDS``) but stopped wherever it was."""
    reports = state.audit_reports
    return bool(reports) and not reports[-1].all_passed and state.stopped not in WORKFLOW_ENDS


def began_repair(state: RunState) -> bool:
    """Whether the run began a repair round: it finished one (``repair_rounds``), or it stopped inside one
    (``stopped_in_repair``). ``workflow.run_adaptive`` and ``run_fixed`` count a round only at its end: a run
    stopped at the token cap after the auditor's review and the consultation it led to still says
    ``repair_rounds`` 0."""
    return state.repair_rounds > 0 or stopped_in_repair(state)


def _trace_rounds(state: RunState, trace: list[dict] | None) -> list[int] | None:
    """For each question of the state, how many of the auditor's audit records the trace holds before its answer;
    None without a trace, or when the trace's answers are not the state's questions in order."""
    if trace is None:
        return None
    rnd, got = 0, []
    for e in trace:
        if e.get("kind") == "audit" and e.get("by", "auditor") == "auditor":
            rnd += 1
        elif e.get("kind") == "answer":
            got.append((e.get("asked_by"), e.get("key"), rnd))
    if [(b, k) for b, k, _ in got] != [(q.asked_by, q.draft.key) for q in state.questions]:
        return None
    return [r for _, _, r in got]


def _question_rounds(state: RunState, trace: list[dict] | None) -> list[int | None]:
    """For each question of the state: 0 when it was asked before the first audit round, else the repair round that
    followed the audit round before it (audit round r is followed by repair round r: its review, the consultation
    of the owners and their questions). The fixed workflow asks only before the audit. For the adaptive graph the
    rounds come from the trace's audit records, which every trace has, and its answers, which must be the state's
    questions in order (``_trace_rounds``); without such a trace every question is of round 0 when the run began no
    repair round (``began_repair``), and its round is not known (None) when it did. None for the single agent."""
    n = len(state.questions)
    if is_single_agent(state.system):
        return [None] * n
    if state.system == "fixed":
        return [0] * n
    rounds = _trace_rounds(state, trace)
    if rounds is not None:
        return rounds
    return [None] * n if began_repair(state) else [0] * n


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
    holds it per role, else ``metered``. ``adaptivity_batch`` takes it on the rows of the labels compared
    (``measure_labels``) and uses it for every label, so that every table, pair and figure compares the systems on
    the same measure; a run of another label whose row lacks it is left out of the tokens."""
    return ds._token_measure([ds.Run(r) for r in rows])


def measure_labels(labels: list[str], systems: dict[str, str]) -> list[str]:
    """The labels whose rows choose the token measure: those that sections d and e and the figure set side by side,
    every adaptive label and the fixed label they are paired with (the first, as ``skip_table`` and
    ``paired_table`` take it), so that a row of another label (the single agent's) cannot move the comparison off
    the measure that describe and confirm give the two; every label when the batch pairs none."""
    fixed = next((lab for lab in labels if systems.get(lab) == "fixed"), None)
    if fixed is None or not any(systems.get(lab) == "adaptive" for lab in labels):
        return list(labels)
    return [lab for lab in labels if lab == fixed or systems.get(lab) == "adaptive"]


def lacks_spent(row: dict) -> bool:
    """Whether a score row lacks the spent measure (``tokens_spent`` and its split per role): a batch scored before
    the measure existed, or a run whose trace could not be read when it was scored."""
    return row.get("tokens_spent") is None or row.get("tokens_spent_by_role") is None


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
    """The reviews a run made in the repair rounds it finished (``repair_rounds``), which its trace records, as (who
    reviewed, repair round): in the adaptive graph the auditor reviews the failures of each repair round whose audit
    round ran (``workflow.run_adaptive``; a config that failed on the patients goes back to the implementer
    unreviewed); in the fixed workflow the specialists review the config in every repair round
    (``workflow.run_fixed``). Traces written before the reviews were recorded (December 3, before 13:21) have none.
    The review of a round the run stopped inside is ``unfinished_review``."""
    reports = state.audit_reports
    if state.system == "adaptive":
        return {("auditor", r) for r in range(1, state.repair_rounds + 1) if r <= len(reports) and reports[r - 1].ok}
    if state.system == "fixed":
        return {("specialists", r) for r in range(1, state.repair_rounds + 1)}
    return set()


def unfinished_review(state: RunState) -> tuple[str, int] | None:
    """The review of the repair round the run stopped inside (``stopped_in_repair``), as (who reviewed, repair
    round), which the run may or may not have made before it stopped, so that only its trace can say: the
    auditor's when that round's audit ran (the adaptive graph sends a config that failed on the patients back to
    the implementer unreviewed), the specialists' in the fixed workflow (after the implementer, in every round).
    None when the run stopped inside no repair round, or that round has no review."""
    if not stopped_in_repair(state):
        return None
    rnd = state.repair_rounds + 1
    if state.system == "adaptive":
        return ("auditor", rnd) if state.audit_reports[-1].ok else None
    if state.system == "fixed":
        return ("specialists", rnd)
    return None


def audit_facts(state: RunState | None, trace: list[dict] | None, questions: list[dict] | None) -> dict | None:
    """What the audit did in one run (section c).

    ``rounds`` audit reports, ``rounds_not_run`` of them where the config failed on the patients, ``failing``
    patient results over the rounds that ran; ``repair``, whether the run began a repair round (``began_repair``,
    or its trace holds a review or a question of a repair round); from the trace's review records: the auditor's
    ``verdicts`` (round, class, where it was sent: implementer, auditor, planner or specialist, and whether the
    owner it was sent to asked the user in that round), the ``consultations`` (one per owner and round) and the
    specialists' review ``issues`` of the fixed workflow; ``repair_questions``, the questions asked in a repair
    round (``_question_rounds``). A run whose trace lacks a review it should hold (``expected_reviews``: no trace, or
    one written before the reviews were recorded) has the review fields as None (``recorded`` False), and so has a
    run without a trace that stopped inside a repair round whose review it may have made (``unfinished_review``); a
    run without a review needs no trace."""
    if state is None:
        return None
    reports = state.audit_reports
    ran = [r for r in reports if r.ok]
    reviews = [e for e in trace or [] if e.get("kind") == "review"]
    expected = expected_reviews(state)
    recorded = ((not expected and unfinished_review(state) is None)
                or (trace is not None and expected <= {(e.get("by"), e.get("round")) for e in reviews}))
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
    asked_in_repair = rounds_known and any(q["round"] >= 1 for q in questions)
    return {
        "rounds": len(reports), "rounds_not_run": len(reports) - len(ran),
        "failing": sum(r.n_patients - r.n_passed for r in ran),
        "repair": began_repair(state) or bool(reviews) or asked_in_repair, "recorded": recorded,
        "review_rounds": len(reviews) if recorded else None,
        "verdicts": verdicts, "consultations": consultations, "issues": issues,
        "repair_questions": [q for q in questions if q["round"] >= 1] if rounds_known else None,
    }


# ---------------------------------------------------------------------------
# The batch: one record per run, then the tables (sections a to e)
# ---------------------------------------------------------------------------

VERDICT_CLASSES = ("config_bug", "spec_ambiguity", "expectation_error")
ROUTES = ("implementer", "auditor", "planner", "specialist", NOT_RECORDED)
N_CALLED = ("0", "1", "2 or more")


@dataclass
class RunFacts:
    """What the tables read of one run: its score row and saved state (``run``), and what was taken from them."""

    run: ds.Run
    called: list[str] | None                    # called_specialists
    fields: dict[str, list[str]] | None         # final_field_keys
    questions: list[dict] | None                # run_questions
    tokens: int | None                          # run_tokens, under the label's measure
    by_role: dict[str, int] | None
    counted: bool                               # in the token sums (plan §3)
    left_out: str | None                        # why not: system_failure, no_reply or not_recorded
    audit: dict | None                          # audit_facts
    received: list[str] | None                  # must-ask decisions received (key-matched)
    covered: list[str] | None                   # decisions asked about (by example patient), coverage.jsonl

    @property
    def label(self) -> str:
        return self.run.label

    @property
    def system(self) -> str:
        return self.run.system

    @property
    def task_id(self) -> str:
        return self.run.task_id

    @property
    def run_index(self) -> int:
        return self.run.run_index


def run_facts(run: ds.Run, task: TaskFolder | None, trace: list[dict] | None, measure: str,
              coverage: dict | None = None) -> RunFacts:
    """The record of one run. Tokens count unless the run ended in a system failure or got no reply (plan §3: such
    runs are left out of the token means). ``received`` is the row's ``asked_received`` (the scorer's), else the
    decisions the run's answers carry; ``covered`` comes from the batch's ``coverage.jsonl`` when its record is of
    this run (the same ``run_id``)."""
    st = run.state
    questions = run_questions(st, task, trace)
    tokens, by_role = run_tokens(run.row, st, measure)
    left_out = ("system_failure" if run.system_failure else "no_reply" if not run.row.get("calls")
                else "not_recorded" if tokens is None else None)
    received = run.row.get("asked_received")
    if received is None and questions is not None and task is not None:
        got = {k for q in questions for k in q["received"]}
        received = [m.key for m in task.must_ask if m.key in got]
    rec = (coverage or {}).get(run.cell)
    covered = rec.get("covered") if rec is not None and rec.get("run_id") == run.row.get("run_id") else None
    return RunFacts(run, called_specialists(st), final_field_keys(st), questions, tokens, by_role, left_out is None,
                    left_out, audit_facts(st, trace, questions), received, covered)


def _labels_of(facts: list[RunFacts], labels: list[str], system: str) -> list[str]:
    systems = {f.label: f.system for f in facts}
    return [lab for lab in labels if systems.get(lab) == system]


def _of(facts: list[RunFacts], label: str, task_id: str | None = None) -> list[RunFacts]:
    return sorted((f for f in facts if f.label == label and (task_id is None or f.task_id == task_id)),
                  key=lambda f: (f.task_id, f.run_index))


def _bucket(n: int) -> str:
    return N_CALLED[min(n, 2)]


def selection_table(facts: list[RunFacts], labels: list[str], relevance: dict[str, dict]) -> dict:
    """Section a. For each adaptive label and task: the specialists the task needs (``relevance``) against those
    each run called; per task and per label the relevant specialists called, those not called (``missed``), those
    called but not relevant, and how many runs called 0, 1, or 2 or more. A run without a saved state is counted
    apart (``runs_recorded``); a task whose relevant set is unknown gives only the numbers called."""
    entries, totals = [], {}
    for lab in _labels_of(facts, labels, "adaptive"):
        tot: Counter = Counter()
        dist: Counter = Counter()
        tasks = sorted({f.task_id for f in _of(facts, lab)})
        for task_id in tasks:
            rel = relevance.get(task_id) or {"relevant": None, "because": {}, "unmapped": []}
            relevant = rel.get("relevant")
            runs, tdist, tsum = [], Counter(), Counter()
            for f in _of(facts, lab, task_id):
                entry = {"run_index": f.run_index, "called": f.called}
                if f.called is not None:
                    tdist[_bucket(len(f.called))] += 1
                    if relevant is not None:
                        entry.update(relevant_called=sorted(set(f.called) & set(relevant)),
                                     missed=sorted(set(relevant) - set(f.called)),
                                     not_relevant=sorted(set(f.called) - set(relevant)))
                        for k in ("relevant_called", "missed", "not_relevant"):
                            tsum[k] += len(entry[k])
                        tsum["relevant"] += len(relevant)
                        tsum["scored"] += 1
                        tsum["all_relevant"] += not entry["missed"]
                else:
                    tsum["without_state"] += 1
                runs.append(entry)
            entries.append({"label": lab, "task_id": task_id, "relevant": relevant, "because": rel.get("because"),
                            "unmapped": rel.get("unmapped") or [], "error": rel.get("error"), "runs": runs,
                            "relevant_called": tsum["relevant_called"], "missed": tsum["missed"],
                            "not_relevant": tsum["not_relevant"], "n_called": {b: tdist[b] for b in N_CALLED},
                            "runs_without_state": tsum["without_state"]})
            tot.update(tsum)
            dist.update(tdist)
            tot["tasks_without_relevance"] += relevant is None
        rs = _of(facts, lab)
        totals[lab] = {"runs": len(rs), "runs_recorded": sum(f.called is not None for f in rs),
                       "runs_scored": tot["scored"], "tasks": len(tasks),
                       "tasks_without_relevance": tot["tasks_without_relevance"], "relevant": tot["relevant"],
                       "relevant_called": tot["relevant_called"], "missed": tot["missed"],
                       "not_relevant": tot["not_relevant"], "runs_all_relevant_called": tot["all_relevant"],
                       "n_called": {b: dist[b] for b in N_CALLED},
                       "n_unmapped_codes": len({c for e in entries if e["label"] == lab for c in e["unmapped"]})}
    return {"tasks": entries, "totals": totals}


def role_order(roles: Iterable[str]) -> list[str]:
    """Triage, planner, the specialists in profile order, implementer, auditor, single, user; any other after."""
    order = ["triage", PLANNER, *(SPECIALIST_ROLE + p for p in load_profiles()), "implementer", "auditor", "single",
             "user"]
    roles = set(roles)
    return [r for r in order if r in roles] + sorted(roles - set(order))


def exchange_table(facts: list[RunFacts], labels: list[str]) -> dict:
    """Section b. Per label and role: the fields of the final spec it set, the questions it asked, how many of
    those received a must-ask answer (key-matched, as the scorer reads received: the answer carries the decision's
    sentence) and how many were filed under a key that matched no hidden-spec key, and its tokens (sum and mean per
    run over the runs whose tokens count, with the runs left out and why)."""
    out = {}
    for lab in labels:
        rs = _of(facts, lab)
        with_state = [f for f in rs if f.fields is not None]
        token_runs = [f for f in rs if f.counted and f.by_role is not None]
        counted = {id(f) for f in token_runs}
        left = Counter(f.left_out or "not_recorded" for f in rs if id(f) not in counted)
        roles = {r for f in with_state for r in f.fields} | {q["role"] for f in with_state for q in f.questions or []}
        roles |= {r for f in token_runs for r, n in f.by_role.items() if n}
        table = {}
        for role in role_order(roles):
            qs = [q for f in with_state for q in f.questions or [] if q["role"] == role]
            tokens = sum(f.by_role.get(role, 0) for f in token_runs)
            table[role] = {
                "fields": sum(len(f.fields.get(role, [])) for f in with_state),
                "questions": len(qs),
                "received": sum(bool(q["received"]) for q in qs if q["received"] is not None),
                "unmatched": sum(q["matched"] is None for q in qs if q["received"] is not None),
                "unscored": sum(q["received"] is None for q in qs),
                "tokens": tokens,
                "tokens_per_run": tokens / len(token_runs) if token_runs else None,
                "runs_with_calls": sum(f.by_role.get(role, 0) > 0 for f in token_runs),
            }
        out[lab] = {"system": rs[0].system if rs else None, "runs": len(rs), "runs_with_state": len(with_state),
                    "token_runs": len(token_runs),
                    "left_out_of_tokens": {k: left.get(k, 0) for k in ("system_failure", "no_reply", "not_recorded")},
                    "roles": table}
    return out


def repair_change(run: ds.Run) -> str | None:
    """``repaired`` (failed or wrong before the audit, correct after), ``regressed`` (correct before, not after) or
    ``same``, as describe's gate table counts them (``describe.gate_table``: the row's ``pre_audit_status``, None
    counting as failed, against the status every table counts); a run that was never audited is the same before
    and after (plan §3). None when the row and the state do not say."""
    checked = ds.is_checked(run)
    if checked is None:
        return None
    if not checked:
        return "same"
    if "pre_audit_status" not in run.row:
        return None
    before = run.row["pre_audit_status"] or "failed"
    if before != "correct" and run.status == "correct":
        return "repaired"
    if before == "correct" and run.status != "correct":
        return "regressed"
    return "same"


def _audit_counts(rs: list[RunFacts]) -> dict:
    with_audit = [f for f in rs if f.audit is not None]
    rec = [f for f in with_audit if f.audit["recorded"]]
    verdicts = [v for f in rec for v in f.audit["verdicts"]]
    cons = [c for f in rec for c in f.audit["consultations"]]
    known = [f for f in with_audit if f.audit["repair_questions"] is not None]
    rq = [q for f in known for q in f.audit["repair_questions"]]
    issues = [i for f in rec for i in f.audit["issues"]]
    change = Counter(repair_change(f.run) for f in rs)
    return {
        "runs": len(rs), "runs_with_state": len(with_audit), "runs_without_state": len(rs) - len(with_audit),
        "audited": sum(f.audit["rounds"] > 0 for f in with_audit),
        "rounds": sum(f.audit["rounds"] for f in with_audit),
        "rounds_not_run": sum(f.audit["rounds_not_run"] for f in with_audit),
        "failing": sum(f.audit["failing"] for f in with_audit),
        "runs_with_repair": sum(f.audit["repair"] for f in with_audit),
        "reviews_not_recorded": len(with_audit) - len(rec),
        "verdicts": {**{c: sum(v["category"] == c for v in verdicts) for c in VERDICT_CLASSES},
                     "other": sum(v["category"] not in VERDICT_CLASSES for v in verdicts)},
        "routes": {r: sum(v["route"] == r for v in verdicts) for r in ROUTES},
        "consultations": len(cons),
        "consultations_planner": sum(c["owner"] == PLANNER for c in cons),
        "consultations_specialist": sum(c["owner"] != PLANNER for c in cons),
        "consultations_asked": sum(c["asked"] is True for c in cons),
        "consultations_asked_unknown": sum(c["asked"] is None for c in cons),
        "verdicts_led_to_question": sum(v["asked"] is True for v in verdicts),
        "repair_questions": len(rq),
        "repair_received": sum(bool(q["received"]) for q in rq),
        "runs_repair_questions_unknown": len(rs) - len(known),
        "review_issues": len(issues),
        "review_issues_by_role": dict(Counter(i["role"] for i in issues)),
        "repaired": change["repaired"], "regressed": change["regressed"],
        "change_not_recorded": change[None],
    }


def audit_table(facts: list[RunFacts], labels: list[str]) -> dict:
    """Section c. Per label of the fixed workflow and the adaptive graph, and per task: audit rounds, the rounds
    whose config failed on the patients, failing patient results, the auditor's verdicts by class and where they
    were sent, the consultations of field owners (planner or specialist) and how many asked the user, the questions
    of the repair rounds and their must-ask answers, the fixed workflow's review issues, and repaired and regressed
    runs (``repair_change``). Runs whose reviews the trace does not hold are counted (``reviews_not_recorded``) and
    left out of the verdict and consultation counts."""
    labs = [lab for lab in labels if lab in set(_labels_of(facts, labels, "adaptive") + _labels_of(facts, labels,
                                                                                                      "fixed"))]
    tasks = [{"label": lab, "task_id": t, **_audit_counts(_of(facts, lab, t))}
             for lab in labs for t in sorted({f.task_id for f in _of(facts, lab)})]
    return {"tasks": tasks, "totals": {lab: _audit_counts(_of(facts, lab)) for lab in labs}}


def _has(key: str, keys: list[str]) -> bool:
    """Whether ``keys`` hold ``key`` or a key that ``spec.match_key`` matches to it."""
    return key in keys or match_key(key, keys) is not None


def _pairs(facts: list[RunFacts], fixed: str, label: str) -> tuple[list[tuple[RunFacts, RunFacts]], int]:
    """(adaptive, fixed) runs of the same task and run index, in task and run order; and how many runs of the two
    labels have no partner."""
    fx = {(f.task_id, f.run_index): f for f in _of(facts, fixed)}
    ad_ = {(f.task_id, f.run_index): f for f in _of(facts, label)}
    both = sorted(set(fx) & set(ad_))
    return [(ad_[k], fx[k]) for k in both], len(set(fx) ^ set(ad_))


def skipped_pair(a: RunFacts, f: RunFacts) -> dict:
    """One adaptive run against the fixed run of the same task and run index: the specialists it skipped (every
    profile it did not call), the tokens the fixed run spent on them, and what the fixed run got from them that
    the adaptive run lacks: fields of the final spec (no field under a matching key), questions (no question under
    a matching key) and must-ask answers (decisions the adaptive run did not receive)."""
    out = {"task_id": a.task_id, "run_index": a.run_index, "recorded": a.called is not None and f.fields is not None
           and a.fields is not None}
    if not out["recorded"]:
        return out
    skipped = [p for p in load_profiles() if p not in a.called]
    roles = {SPECIALIST_ROLE + p for p in skipped}
    a_keys = [k for keys in a.fields.values() for k in keys]
    a_questions = [q["key"] for q in a.questions or []]
    theirs = [q for q in f.questions or [] if q["role"] in roles]
    decisions = None
    if a.received is not None and all(q["received"] is not None for q in theirs):
        got = {k for q in theirs for k in q["received"]}
        decisions = sorted(got - set(a.received))
    out.update(skipped=skipped,
               fixed_tokens_on_skipped=(sum(f.by_role.get(r, 0) for r in roles)
                                        if f.counted and f.by_role is not None else None),
               fields_lacking=sorted(k for r in roles for k in f.fields.get(r, []) if not _has(k, a_keys)),
               questions_lacking=[q["key"] for q in theirs if not _has(q["key"], a_questions)],
               decisions_lacking=decisions)
    return out


def _skip_counts(pairs: list[dict], unpaired: int) -> dict:
    rec = [p for p in pairs if p["recorded"]]
    tokens = [p["fixed_tokens_on_skipped"] for p in rec if p["fixed_tokens_on_skipped"] is not None]
    return {"pairs": len(pairs), "unpaired": unpaired, "pairs_not_recorded": len(pairs) - len(rec),
            "fixed_tokens_on_skipped": sum(tokens), "token_pairs": len(tokens),
            "fixed_tokens_on_skipped_per_pair": sum(tokens) / len(tokens) if tokens else None,
            "pairs_field_lacking": sum(bool(p["fields_lacking"]) for p in rec),
            "pairs_question_lacking": sum(bool(p["questions_lacking"]) for p in rec),
            "pairs_decision_lacking": sum(bool(p["decisions_lacking"]) for p in rec),
            "pairs_decision_unknown": sum(p["decisions_lacking"] is None for p in rec)}


def skip_table(facts: list[RunFacts], labels: list[str]) -> dict:
    """Section d. For each adaptive label, per task over its pairs with the fixed workflow (``skipped_pair``), and
    in total: the fixed workflow's tokens on the specialists the adaptive graph skipped, and the pairs in which the
    fixed run got a field, a question or a must-ask answer from them that the adaptive run lacks. A task's
    ``decisions_lacking`` is over the pairs whose must-ask answers are known (``pairs_decision_unknown`` are not),
    and None when no pair's are."""
    fixed = next(iter(_labels_of(facts, labels, "fixed")), None)
    entries, totals = [], {}
    for lab in _labels_of(facts, labels, "adaptive") if fixed else []:
        pairs, unpaired = _pairs(facts, fixed, lab)
        rows = [skipped_pair(a, f) for a, f in pairs]
        for task_id in sorted({p["task_id"] for p in rows}):
            mine = [p for p in rows if p["task_id"] == task_id]
            known = [p["decisions_lacking"] for p in mine if p.get("decisions_lacking") is not None]
            entries.append({"label": lab, "task_id": task_id, "pairs": mine, **{
                k: v for k, v in _skip_counts(mine, 0).items() if k not in ("pairs", "unpaired")},
                "n_pairs": len(mine), "skipped": sorted({s for p in mine for s in p.get("skipped") or []}),
                "decisions_lacking": sorted({d for lacking in known for d in lacking}) if known else None})
        totals[lab] = _skip_counts(rows, unpaired)
    return {"fixed_label": fixed, "tasks": entries, "totals": totals}


def _side(f: RunFacts) -> dict:
    return {"status": f.run.status, "correct": f.run.status == "correct", "called": f.called,
            "n_called": len(f.called) if f.called is not None else None,
            "questions": len(f.questions) if f.questions is not None else f.run.row.get("n_questions"),
            "received": f.received, "covered": f.covered, "tokens": f.tokens if f.counted else None}


def pair_summary(pairs: list[dict]) -> dict:
    """Over paired runs (the pairs of ``paired_table``): how many, how many runs of each side are correct, and each
    side's mean tokens per run over the pairs in which both runs have a token value (``token_pairs``; None when no
    pair has). The totals of section e and the figure both take them from here."""
    both = [p for p in pairs if p["adaptive"]["tokens"] is not None and p["fixed"]["tokens"] is not None]
    out = {"pairs": len(pairs)}
    for side in ("adaptive", "fixed"):
        out[f"{side}_correct"] = sum(p[side]["correct"] for p in pairs)
    out["token_pairs"] = len(both)
    for side in ("adaptive", "fixed"):
        out[f"{side}_tokens_per_run"] = sum(p[side]["tokens"] for p in both) / len(both) if both else None
    return out


def paired_table(facts: list[RunFacts], labels: list[str]) -> dict:
    """Section e. Each adaptive run beside the fixed run of the same task and run index: correct on the scoring
    data, specialists called, questions, must-ask answers received (key-matched), decisions asked about (by example
    patient, when ``coverage.jsonl`` holds the run) and tokens; ``differs`` names what differs (correctness,
    received, covered). ``candidates``: the tasks with a pair that differs in correctness or in the decisions asked
    about, the candidates for when the adaptive graph helps (or hurts). The totals hold ``pair_summary``: the
    correct runs of each side and their mean tokens."""
    fixed = next(iter(_labels_of(facts, labels, "fixed")), None)
    pairs_out, candidates, totals = [], [], {}
    for lab in _labels_of(facts, labels, "adaptive") if fixed else []:
        pairs, unpaired = _pairs(facts, fixed, lab)
        mine = []
        for a, f in pairs:
            sa, sf = _side(a), _side(f)
            differs = (["correctness"] if sa["correct"] != sf["correct"] else []) + [
                k for k in ("received", "covered") if sa[k] is not None and sf[k] is not None
                and set(sa[k]) != set(sf[k])]
            mine.append({"label": lab, "task_id": a.task_id, "run_index": a.run_index, "adaptive": sa, "fixed": sf,
                         "differs": differs})
        pairs_out += mine
        for task_id in sorted({p["task_id"] for p in mine}):
            tp = [p for p in mine if p["task_id"] == task_id and p["differs"]]
            if not tp:
                continue

            def only(side: str, other: str, k: str) -> list[str]:
                return sorted({d for p in tp if p[side][k] is not None and p[other][k] is not None
                               for d in set(p[side][k]) - set(p[other][k])})

            candidates.append({"label": lab, "task_id": task_id, "pairs": sum(p["task_id"] == task_id for p in mine),
                               "adaptive_only_correct": sum(p["adaptive"]["correct"] and not p["fixed"]["correct"]
                                                            for p in tp),
                               "fixed_only_correct": sum(p["fixed"]["correct"] and not p["adaptive"]["correct"]
                                                         for p in tp),
                               "received_only_adaptive": only("adaptive", "fixed", "received"),
                               "received_only_fixed": only("fixed", "adaptive", "received"),
                               "covered_only_adaptive": only("adaptive", "fixed", "covered"),
                               "covered_only_fixed": only("fixed", "adaptive", "covered")})
        summary = pair_summary(mine)
        totals[lab] = {"pairs": summary.pop("pairs"), "unpaired": unpaired, **summary,
                       "adaptive_only_correct": sum(p["adaptive"]["correct"] and not p["fixed"]["correct"]
                                                    for p in mine),
                       "fixed_only_correct": sum(p["fixed"]["correct"] and not p["adaptive"]["correct"] for p in mine),
                       "differ_in_received": sum("received" in p["differs"] for p in mine),
                       "differ_in_covered": sum("covered" in p["differs"] for p in mine),
                       "candidate_tasks": sum(c["label"] == lab for c in candidates)}
    return {"fixed_label": fixed, "pairs": pairs_out, "candidates": candidates, "totals": totals}


# ---------------------------------------------------------------------------
# One batch: what the command reads
# ---------------------------------------------------------------------------


FORMAT = "clinforma-adaptivity/1"
"""The version of this analysis that ``adaptivity.json`` and ``adaptivity.md`` are labelled with
(``produced_by``); a change to what a table counts gives it a new number."""
ADAPTIVITY_JSON = "adaptivity.json"
ADAPTIVITY_MD = "adaptivity.md"
TASKS_MD = "adaptivity_tasks.md"
"""Held-out batch, ``--per-task``: the analysis with the per-task tables that adaptivity.md, adaptivity.json and the
figure leave out, for Howie's eyes only: its first line is ``rows.FOR_HOWIE``, git ignores it, and none of it is
printed (as describe's ``describe_tasks.md``)."""
FIGURE = "fig_adaptivity.png"
EXIT_REFUSED = 3                    # refused before anything was read or written (fulldata.check)
PROCESS_STAMP = ("PROCESS WARNING: built although a process rule asks to wait (a process rule warns and stamps its "
                 "output instead of refusing); the lines below say which.")


def produced_by() -> dict:
    """What produced the output: the command, ``FORMAT`` and the repository's commit (``provenance.git_state``)."""
    return {"tool": "python -m clinforma.eval.adaptivity", "format": FORMAT, **git_state(REPO_ROOT)}


def _heldout(batch: Path, rows: list[dict]) -> bool:
    return is_heldout(rows, batch) or bool((rescore_info(batch) or {}).get("heldout"))


def adaptivity_batch(batch: str | Path, runs: int | None = None) -> dict:
    """Every table of one batch, as plain data (the content of ``adaptivity.json`` before a held-out batch's
    ``counts_only``). The rows are the confirmatory ones once ``lock.json`` gives R (``lock.confirmatory_rows``, as
    describe takes them), and with ``runs`` only the run indices below it. Saved states and traces come from
    ``results/runs`` (``describe.load_state``, ``scorer.trace_file``), the task folders from the rows' task set or
    the rescoring's task root (``errors.scored_against``), the decisions asked about from ``coverage.jsonl`` when
    the folder has it."""
    batch = Path(batch)
    rows = load_rows(batch)
    if not rows:
        raise ValueError(f"no rows in {batch / 'scores.jsonl'}")
    every = len(rows)
    rows, lock_r = data_lock.confirmatory_rows(batch, rows)
    beyond_lock = every - len(rows)
    kept = rows if runs is None else [r for r in rows if r.get("run_index", 0) < runs]
    beyond_runs, rows = len(rows) - len(kept), kept
    if not rows:
        raise ValueError(f"no rows left in {batch / 'scores.jsonl'} (lock R = {lock_r}, --runs {runs})")
    labels = ds.label_order(batch, rows)
    runs_ = [ds.Run(r, ds.load_state(r.get("run_id"))) for r in rows]
    systems = {lab: next(r.system for r in runs_ if r.label == lab) for lab in labels}
    root, _ = scored_against(batch)
    folders = ds.task_folders(rows, root)
    loaded = {t: load_task(f) for t, f in folders.items() if f.is_dir()}
    relevance = {t: task_relevance(task) for t, task in sorted(loaded.items())}
    cov = ds.read_coverage(batch / ds.COVERAGE)
    on = measure_labels(labels, systems)
    chosen = [r.row for r in runs_ if r.label in on]
    measure = token_measure(chosen)                   # one for every label: the pairs compare like with like
    traces = [read_trace(r.state) for r in runs_]
    facts = [run_facts(r, loaded.get(r.task_id), t, measure, cov) for r, t in zip(runs_, traces)]
    return {
        "produced_by": produced_by(),
        "batch": batch.name,
        "heldout": _heldout(batch, rows),
        "full_data": fulldata.scored_on_full_data(batch, rows),
        "labels": labels,
        "systems": systems,
        "n_rows": len(rows),
        "lock_r": lock_r,
        "rows_beyond_lock": beyond_lock,
        "runs_limit": runs,
        "rows_beyond_runs": beyond_runs,
        "n_tasks": len(folders),
        "n_without_state": sum(r.state is None for r in runs_),
        "n_without_trace": sum(r.state is not None and t is None and not is_single_agent(r.system)
                               for r, t in zip(runs_, traces)),
        "tasks_not_found": sorted(set(folders) - set(loaded)),
        "coverage": ds.COVERAGE if cov is not None else None,
        "token_measure": measure,
        "token_measure_labels": on,
        "token_measure_rows": len(chosen),
        "rows_without_spent": sum(lacks_spent(r) for r in chosen),
        "other_rows_without_spent": sum(lacks_spent(r.row) for r in runs_ if r.label not in on),
        "relevance": relevance,
        "selection": selection_table(facts, labels, relevance),
        "exchange": exchange_table(facts, labels),
        "audit": audit_table(facts, labels),
        "skipping": skip_table(facts, labels),
        "paired": paired_table(facts, labels),
    }


def counts_only(desc: dict) -> dict:
    """The analysis as a held-out batch shows it, scored on the full data or not (CLAUDE.md hard rule 2, as
    describe's ``_heldout_safe``): the totals per system and per role, and no task, key, question or code, nor a
    value per task. The per-task tables go to ``adaptivity_tasks.md`` (``TASKS_MD``), for Howie's eyes only. A
    copy: ``desc`` is not changed."""
    out = {k: v for k, v in desc.items() if k not in ("relevance", "tasks_not_found")}
    out["counts_only"] = True
    out["n_tasks_not_found"] = len(desc.get("tasks_not_found") or [])
    out["selection"] = {"totals": desc["selection"]["totals"]}
    out["audit"] = {"totals": desc["audit"]["totals"]}
    out["skipping"] = {"fixed_label": desc["skipping"]["fixed_label"], "totals": desc["skipping"]["totals"]}
    out["paired"] = {"fixed_label": desc["paired"]["fixed_label"], "totals": desc["paired"]["totals"]}
    return out


def process_warnings(batch: Path, heldout: bool, rows: list[dict], runs: int | None = None) -> list[str]:
    """The process rules this batch is built against (each warns and stamps the output; none refuses): the lock
    of the confirmatory data (plan §2, ``lock.needs_lock``), unless ``--runs 1`` keeps the output to run 0."""
    out = []
    if data_lock.needs_lock(batch, heldout, rows) and (runs is None or runs > 1):
        out.append("The lock (analysis plan §2): " + data_lock.lock_first(batch) + " Built anyway: this output "
                   "includes the run indices above 0.")
    return out


# ---------------------------------------------------------------------------
# Markdown
# ---------------------------------------------------------------------------

RULE_TEXT = (
    "A task needs a specialist when a code of its reference config's predicates is of the specialist's domain: the "
    "code families its profile names (ICU stays, procedures and infusions: critical care; lab and chart "
    "measurements: lab; medications: pharmacy; creatinine: nephrology too) and the ICD diagnosis and procedure codes "
    "of each domain (heart: cardiology; kidney failure and dialysis: nephrology; sepsis and ventilation: critical "
    "care). A threshold (a value bound in the reference, or a `codes.<concept>.threshold` key in the hidden spec) "
    "needs the lab specialist, its owner in the frozen key list. Admission, discharge, death and demographic codes "
    "are the planner's. *Called*: what triage recorded (`triage.called`: the specialists it selected and the owners "
    "of the concepts it found).")


def _names(items: list[str] | None, none: str = "none") -> str:
    return "not recorded" if items is None else ", ".join(items) or none


def _count(n: int | None) -> str:
    return "not recorded" if n is None else str(n)


def _with_missing(n: int, missing: int) -> str:
    """A count, and how many runs could not be counted because their rows or traces do not say."""
    return f"{n} ({missing} not recorded)" if missing else str(n)


def _runs_cell(t: dict) -> str:
    """Runs, and how many of them have no saved state, so that the counts beside them are over the others."""
    n = t["runs_without_state"]
    return f"{t['runs']} ({n} without a saved state)" if n else str(t["runs"])


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'s' if n != 1 else ''}"


def _pairs_cell(t: dict) -> str:
    """Pairs; how many of them lack a saved state (their counts are not recorded); and how many runs of the two
    labels have no partner of the same task and run index (a crash, an unresolved cell), so are in no pair."""
    notes = ([f"{t['pairs_not_recorded']} not recorded"] if t.get("pairs_not_recorded") else []) + (
        [_plural(t["unpaired"], "run") + " without a partner"] if t.get("unpaired") else [])
    return f"{t['pairs']} ({'; '.join(notes)})" if notes else str(t["pairs"])


def _pair_tokens_cell(t: dict) -> str:
    """Each side's mean tokens per run over the pairs in which both runs have a token value (``pair_summary``), and
    over how many pairs when that is not all of them."""
    n, k = t["pairs"], t["token_pairs"]
    cell = f"{ds._num(t['adaptive_tokens_per_run'], '{:,.0f}')} / {ds._num(t['fixed_tokens_per_run'], '{:,.0f}')}"
    return cell + (f" (over {k} of {n} pairs)" if k != n else "")


def _decisions_cell(e: dict) -> str:
    """The must-ask answers a task's adaptive runs got only through the skipped specialists, over the pairs whose
    answers are known, and how many pairs' answers are not (``skip_table``)."""
    if e["decisions_lacking"] is None:
        return NOT_RECORDED
    k = e["pairs_decision_unknown"]
    return _names(e["decisions_lacking"]) + (f" ({_plural(k, 'pair')} not recorded)" if k else "")


def _intro(desc: dict) -> list[str]:
    labels = desc["labels"]
    data = ("Correct means correct on full MIMIC-IV and the hidden patients: the folder's full-data verdicts, as in "
            "every other table." if desc["full_data"] else
            "Correct means correct on the 100 demo patients and the hidden patients: a development preview, not a "
            "result (analysis plan §3).")
    out = [f"{desc['n_rows']} scored runs; systems: {', '.join(labels)}. The proposal's question is whether "
           "involving only the relevant specialty agents makes the translation more correct and cheaper; its three "
           "adaptive parts are which specialists take part (a), what they exchange (b) and when the audit asks for "
           "more consultation (c). Then what skipping cost (d), and the adaptive and fixed runs side by side (e). "
           "Descriptive only: counts, no test (analysis plan §11). " + data]
    if desc.get("counts_only"):
        out[0] += (" Held-out batch: aggregate tables only, as describe gives them (CLAUDE.md hard rule 2): no task, "
                   "key, question or code is named, no value is given per task, and the figure is over all tasks. "
                   f"The per-task tables are for Howie's eyes only: `--per-task` writes them into {TASKS_MD}.")
    notes = []
    r, beyond = desc.get("lock_r"), desc.get("rows_beyond_lock") or 0
    if r is not None:
        notes.append(f"R = {r} (lock.json): run indices {r} and above are not used (analysis plan §2); {beyond} "
                     "score rows left out.")
    if desc.get("runs_limit") is not None:
        notes.append(f"--runs {desc['runs_limit']}: run indices {desc['runs_limit']} and above left out "
                     f"({desc['rows_beyond_runs']} score rows).")
    if desc["n_without_state"]:
        notes.append(f"{desc['n_without_state']} runs have no saved state (results/runs): what they called, "
                     "exchanged and reviewed is not recorded.")
    if desc["n_without_trace"]:
        notes.append(f"{desc['n_without_trace']} fixed or adaptive runs have no trace: for those with a repair "
                     "round, the round of each question and the reviews are not recorded.")
    n_missing = desc.get("n_tasks_not_found", len(desc.get("tasks_not_found") or []))
    if n_missing:
        notes.append(f"{n_missing} task folders were not found: their runs have no relevant specialists, matched "
                     "keys or must-ask answers here.")
    if desc.get("coverage") is None:
        notes.append(f"No {ds.COVERAGE} in the folder: decisions asked about (by example patient) are not given "
                     "(python -m clinforma.eval.coverage writes it).")
    on = desc["token_measure_labels"]
    whose = "" if on == labels else f" of the labels compared ({', '.join(on)})"
    if desc["token_measure"] == "spent":
        other = desc["other_rows_without_spent"]
        notes.append(f"Tokens: spent for every system (analysis plan §3: without the replays within a run): every "
                     f"score row{whose} holds it." + (
                         f" {_plural(other, 'score row')} of the other labels {'lacks' if other == 1 else 'lack'} it "
                         f"and {'is' if other == 1 else 'are'} left out of the tokens (section b: not recorded)."
                         if other else ""))
    else:
        notes.append(f"Tokens: metered for every system, with the replays within a run: {desc['rows_without_spent']} "
                     f"of {desc['token_measure_rows']} score rows{whose} lack the spent measure of analysis plan §3 "
                     "(a batch scored before the measure existed gets it by a rescore). One measure serves every "
                     "system, so that the pairs compare like with like.")
    return out + [""] + [f"- {n}" for n in notes] + [""]


def _selection_md(desc: dict, counts: bool) -> list[str]:
    sel = desc["selection"]
    out = ["## a. Which specialists took part (adaptive graph)", "", RULE_TEXT, ""]
    if not sel["totals"]:
        return out + ["No adaptive runs.", ""]
    rows = [[lab, f"{t['runs_recorded']} of {t['runs']}", t["relevant"], t["relevant_called"], t["missed"],
             t["not_relevant"], f"{t['runs_all_relevant_called']} of {t['runs_scored']}",
             " / ".join(str(t["n_called"][b]) for b in N_CALLED)] for lab, t in sel["totals"].items()]
    out += ds._table(["System", "Runs with a triage record", "Relevant specialists (summed over runs)",
                      "Relevant, called", "Relevant, not called", "Called, not relevant",
                      "Runs that called every relevant one", "Runs calling 0 / 1 / 2 or more"], rows)
    no_rel = sum(t["tasks_without_relevance"] for t in sel["totals"].values())
    if no_rel:
        out += [f"{no_rel} tasks have no relevant set (no task folder, or a reference that cannot be read): their "
                "runs give only the number called.", ""]
    if counts:
        n = max((t["n_unmapped_codes"] for t in sel["totals"].values()), default=0)
        return out + [f"Codes no rule covers: {n}.", ""]
    rows = []
    for e in sel["tasks"]:
        called = "; ".join(f"r{r['run_index']}: {_names(r['called'])}" for r in e["runs"])
        rows.append([e["label"], e["task_id"], _names(e["relevant"]) if e["relevant"] is not None else "unknown",
                     called, e["relevant_called"], e["missed"], e["not_relevant"],
                     " / ".join(str(e["n_called"][b]) for b in N_CALLED)])
    out += ds._table(["System", "Task", "Relevant (the rule)", "Called, per run", "Relevant, called",
                      "Relevant, not called", "Called, not relevant", "Runs calling 0 / 1 / 2 or more"], rows)
    why = {}
    for t, rel in (desc.get("relevance") or {}).items():
        parts = [f"{p} ({', '.join(c if c.startswith('a value bound') else f'`{c}`' for c in reasons)})"
                 for p, reasons in (rel.get("because") or {}).items()]
        if rel.get("unmapped"):
            parts.append("no rule for " + ", ".join(f"`{c}`" for c in rel["unmapped"]))
        if rel.get("error"):
            parts.append(rel["error"])
        why[t] = "; ".join(parts) or "no specialist (planner's codes only)"
    if why:
        out += ["Why each task needs them:", ""] + [f"- {t}: {w}" for t, w in why.items()] + [""]
    return out


def _exchange_md(desc: dict) -> list[str]:
    out = ["## b. What was exchanged", "",
           "Per role: the fields of the final spec whose value it set (`decided_by`; *user*: set by an answer, "
           "*triage*: stated in the request), the questions it asked, how many of them received a must-ask answer "
           "(key-matched: the answer carries the decision's sentence, as the scorer reads received) and how many "
           "were filed under a key that matched no hidden-spec key, and its tokens per run (over the runs whose "
           "tokens count: not those that ended in a system failure or got no reply, analysis plan §3).", ""]
    measure = desc["token_measure"]
    for lab, e in desc["exchange"].items():
        left = ", ".join(f"{k.replace('_', ' ')} {n}" for k, n in e["left_out_of_tokens"].items() if n)
        out += [f"**{lab}**: {e['runs']} runs, {e['runs_with_state']} with a saved state; tokens ({measure}) over "
                f"{e['token_runs']} runs" + (f"; left out of the tokens: {left}" if left else "") + ".", ""]
        rows = []
        for role, r in e["roles"].items():
            model = role != "user"
            rows.append([role, r["fields"], r["questions"], r["received"], r["unmatched"],
                         ds._num(r["tokens_per_run"], "{:,.0f}") if model else "–",
                         f"{r['runs_with_calls']} of {e['token_runs']}" if model else "–"])
        out += ds._table(["Role", "Fields in the final spec", "Questions asked",
                          "With a must-ask answer (key-matched)", "Under an unmatched key",
                          f"Tokens per run (mean, {measure})", "Runs with calls"], rows)
        unscored = sum(r["unscored"] for r in e["roles"].values())
        if unscored:
            out += [f"{unscored} questions of runs whose task folder was not found are not matched or scored.", ""]
    return out


def _audit_md(desc: dict, counts: bool) -> list[str]:
    au = desc["audit"]
    out = ["## c. Audit-driven consultation", "",
           "The auditor writes its patients from the spec and runs the config on them. In the adaptive graph it "
           "then classifies each failing patient: a config bug goes back to the implementer, an expectation error is "
           "corrected by the auditor (once per patient), and a spec ambiguity goes to the owner of the field (the "
           "planner or a specialist), who is consulted again and may ask the user. The fixed workflow sends every "
           "failure to the implementer and has every specialist review the config. *Runs with a repair round*: the "
           "runs that began one, including a run stopped inside it (at the token cap or on an error); a question "
           "belongs to the repair round its trace puts it in. *Repaired*: not correct before the audit, correct "
           "after; *regressed*: the reverse (as the auditor-as-a-gate table counts them). Traces written before "
           "Dec 3, 13:21 hold no review record: those runs' verdicts are not recorded.", ""]
    if not au["totals"]:
        return out + ["No fixed or adaptive runs.", ""]
    rows = [[lab, _runs_cell(t), t["audited"], t["rounds"], t["rounds_not_run"], t["failing"], t["runs_with_repair"],
             _with_missing(t["repaired"], t["change_not_recorded"]),
             _with_missing(t["regressed"], t["change_not_recorded"])] for lab, t in au["totals"].items()]
    out += ds._table(["System", "Runs", "Audited", "Audit rounds", "Rounds whose config failed on the patients",
                      "Failing patient results", "Runs with a repair round", "Repaired", "Regressed"], rows)
    systems = desc["systems"]
    rows = []
    for lab, t in au["totals"].items():
        if systems.get(lab) != "adaptive":
            continue
        asked = str(t["consultations_asked"]) + (f" ({t['consultations_asked_unknown']} not known)"
                                                 if t["consultations_asked_unknown"] else "")
        rows.append([lab, t["reviews_not_recorded"], " / ".join(str(t["verdicts"][c]) for c in (*VERDICT_CLASSES,
                                                                                               "other")),
                     " / ".join(str(t["routes"][r]) for r in ROUTES[:4]),
                     f"{t['consultations_planner']} / {t['consultations_specialist']}", asked,
                     t["verdicts_led_to_question"],
                     _with_missing(t["repair_questions"], t["runs_repair_questions_unknown"])
                     + f", {t['repair_received']} with a must-ask answer"])
    if rows:
        out += ds._table(["System", "Runs whose reviews are not recorded",
                          "Verdicts: config bug / spec ambiguity / expectation error / other",
                          "Sent to: implementer / auditor / planner / specialist",
                          "Consultations: planner / specialist", "Consultations that asked the user",
                          "Verdicts whose owner then asked", "Repair-round questions"], rows)
    rows = [[lab, t["reviews_not_recorded"], t["review_issues"],
             ", ".join(f"{r} {n}" for r, n in sorted(t["review_issues_by_role"].items())) or "none"]
            for lab, t in au["totals"].items() if systems.get(lab) == "fixed"]
    if rows:
        out += ds._table(["System", "Runs whose reviews are not recorded", "Review issues of the specialists",
                          "By specialist"], rows)
    if counts:
        return out
    rows = [[e["label"], e["task_id"], _runs_cell(e), e["rounds"], e["failing"], e["reviews_not_recorded"],
             " / ".join(str(e["verdicts"][c]) for c in VERDICT_CLASSES), e["routes"]["specialist"],
             e["consultations_asked"], _with_missing(e["repair_questions"], e["runs_repair_questions_unknown"]),
             e["review_issues"], _with_missing(e["repaired"], e["change_not_recorded"]),
             _with_missing(e["regressed"], e["change_not_recorded"])] for e in au["tasks"]]
    out += ds._table(["System", "Task", "Runs", "Audit rounds", "Failing patient results", "Reviews not recorded",
                      "Verdicts: config bug / spec ambiguity / expectation error", "Sent to a specialist",
                      "Consultations that asked", "Repair-round questions", "Review issues", "Repaired",
                      "Regressed"], rows)
    return out


def _skipping_md(desc: dict, counts: bool) -> list[str]:
    sk = desc["skipping"]
    out = ["## d. The cost of skipping", "",
           "Each adaptive run beside the fixed run of the same task and run index; a run without such a partner (a "
           "crash, an unresolved cell) is in no pair, and the totals say how many. *Skipped*: the specialists the "
           "adaptive run did not call (the fixed workflow calls every one). The tokens the fixed run spent on them, "
           "and whether it got from them something the adaptive run lacks: a field of the final spec (no field under "
           "a matching key), a question (no question under a matching key), or a must-ask answer (a decision the "
           "adaptive run did not receive; not recorded for a pair whose answers cannot be scored, such as one whose "
           "task folder was not found).", ""]
    if not sk["totals"]:
        return out + ["No fixed and adaptive runs to pair.", ""]
    measure = desc["token_measure"]
    rows = [[lab, _pairs_cell(t), f"{t['fixed_tokens_on_skipped']:,} "
             f"({ds._num(t['fixed_tokens_on_skipped_per_pair'], '{:,.0f}')} per pair)", t["pairs_field_lacking"],
             t["pairs_question_lacking"], _with_missing(t["pairs_decision_lacking"], t["pairs_decision_unknown"])]
            for lab, t in sk["totals"].items()]
    out += ds._table(["Adaptive label", "Pairs", f"Fixed tokens on the skipped specialists ({measure})",
                      "Pairs: a field from them the adaptive run lacks", "... a question", "... a must-ask answer"],
                     rows)
    if counts:
        return out
    rows = []
    for e in sk["tasks"]:
        fields = sorted({k for p in e["pairs"] for k in p.get("fields_lacking") or []})
        questions = sorted({k for p in e["pairs"] for k in p.get("questions_lacking") or []})
        rows.append([e["label"], e["task_id"], _with_missing(e["n_pairs"], e["pairs_not_recorded"]),
                     _names(e["skipped"]),
                     ds._num(e["fixed_tokens_on_skipped_per_pair"], "{:,.0f}"),
                     f"{e['pairs_field_lacking']}" + (f" ({', '.join(f'`{k}`' for k in fields)})" if fields else ""),
                     f"{e['pairs_question_lacking']}" + (f" ({', '.join(f'`{k}`' for k in questions)})"
                                                         if questions else ""),
                     _decisions_cell(e)])
    out += ds._table(["Adaptive label", "Task", "Pairs", "Skipped (in any pair)",
                      f"Fixed tokens on them per pair ({measure})", "Pairs: a field the adaptive run lacks",
                      "Pairs: a question", "Must-ask answers only through them"], rows)
    return out


def _paired_md(desc: dict, counts: bool) -> list[str]:
    pt = desc["paired"]
    out = ["## e. Adaptive and fixed side by side", "",
           "Per task and run index: correct, the specialists called, the questions, the must-ask answers received "
           "(key-matched) and, with coverage.jsonl, the decisions asked about (by example patient), and tokens. "
           "*Differs*: what differs between the two runs. A run without a partner of the same task and run index is "
           "in no pair; the totals say how many.", ""]
    if not pt["totals"]:
        return out + ["No fixed and adaptive runs to pair.", ""]
    measure = desc["token_measure"]
    rows = [[lab, _pairs_cell(t), f"{t['adaptive_correct']} / {t['fixed_correct']}", t["adaptive_only_correct"],
             t["fixed_only_correct"], t["differ_in_received"], t["differ_in_covered"], t["candidate_tasks"],
             _pair_tokens_cell(t)] for lab, t in pt["totals"].items()]
    out += ds._table(["Adaptive label", "Pairs", "Correct: adaptive / fixed", "Only the adaptive run correct",
                      "Only the fixed run correct", "Differ in must-ask answers received",
                      "Differ in decisions asked about (by example patient)", "Candidate tasks",
                      f"Tokens per run: adaptive / fixed ({measure}; mean over the pairs with both)"], rows)
    if desc.get("figure") and not desc.get("figure_per_task", True):
        out += [f"Figure: `{desc['figure']}` (and a PDF copy): over all tasks, the share of paired runs correct and "
                "the tokens per run, the fixed workflow (circle) beside the adaptive graph (diamond); the totals above "
                "are its table view.", ""]
    if counts:
        return out
    rows = []
    for p in pt["pairs"]:
        a, f = p["adaptive"], p["fixed"]
        rows.append([p["task_id"], f"r{p['run_index']}", a["status"], _names(a["called"]), _count(a["questions"]),
                     _names(a["received"]), ds._num(a["tokens"], "{:,}"), f["status"], _count(f["questions"]),
                     _names(f["received"]), ds._num(f["tokens"], "{:,}"), ", ".join(p["differs"]) or "–"])
    tokens = f"Tokens ({measure})"
    out += ds._table(["Task", "Run", "Adaptive", "Specialists called", "Questions", "Must-ask answers received",
                      tokens, "Fixed", "Questions", "Must-ask answers received", tokens, "Differs"], rows)
    if desc.get("figure") and desc.get("figure_per_task", True):
        out += [f"Figure: `{desc['figure']}` (and a PDF copy): per task, the share of paired runs correct and the "
                "tokens per run, the fixed workflow (circle) beside the adaptive graph (diamond); the table above is "
                "its table view.", ""]
    out += ["### Candidates for when the adaptive graph helps", "",
            "Tasks with a pair that differs in correctness or in the decisions asked about: where to look, not a "
            "finding.", ""]
    if not pt["candidates"]:
        return out + ["None: every pair agrees.", ""]
    for c in pt["candidates"]:
        parts = [f"only the adaptive run correct in {c['adaptive_only_correct']}, only the fixed run in "
                 f"{c['fixed_only_correct']} of {c['pairs']} pairs"]
        for key, words in (("received_only_adaptive", "must-ask answers only the adaptive run received"),
                           ("received_only_fixed", "only the fixed run received"),
                           ("covered_only_adaptive", "decisions only the adaptive run asked about (by example patient)"),
                           ("covered_only_fixed", "only the fixed run asked about")):
            if c[key]:
                parts.append(f"{words}: {', '.join(f'`{k}`' for k in c[key])}")
        out.append(f"- {c['task_id']} ({c['label']}): " + "; ".join(parts) + ".")
    return out + [""]


def markdown(desc: dict, tasks_file: bool = False) -> str:
    """``adaptivity.md``: what is printed, behind the process warnings; ``main`` puts the preview stamp first. With
    ``tasks_file``, ``adaptivity_tasks.md`` of a held-out batch: the same analysis with its per-task tables (``desc``
    before ``counts_only``), for Howie's eyes only (``main`` puts ``rows.FOR_HOWIE`` on its first line)."""
    counts = bool(desc.get("counts_only"))
    if tasks_file:
        out = [f"# When the adaptive graph helps, per task: {desc['batch']}", "",
               f"The per-task tables of a held-out batch, which {ADAPTIVITY_MD}, {ADAPTIVITY_JSON} and the figure "
               "leave out (CLAUDE.md hard rule 2), with the totals they give.", ""] + _intro(desc)
    else:
        out = [f"# When the adaptive graph helps: {desc['batch']}", ""] + _intro(desc)
    out += _selection_md(desc, counts) + _exchange_md(desc) + _audit_md(desc, counts)
    out += _skipping_md(desc, counts) + _paired_md(desc, counts)
    by = desc.get("produced_by") or {}
    commit = by.get("commit")
    out.append(f"Produced by `{by.get('tool')}` ({by.get('format')}) "
               + (f"at commit {commit[:12]}" + (" with uncommitted changes" if by.get("dirty") else "")
                  if commit else "outside a git checkout") + ".")
    text = "\n".join(out).rstrip() + "\n"
    warnings = desc.get("process_warnings") or []
    return "\n".join([PROCESS_STAMP, *(f"- {w}" for w in warnings), "", text]) if warnings else text


# ---------------------------------------------------------------------------
# The figure
# ---------------------------------------------------------------------------

def figure_data(desc: dict, per_task: bool = True) -> list[dict]:
    """Per task, over the pairs of section e (the adaptive label ``adaptive``, else the first one paired): the share
    of the adaptive and of the fixed runs that are correct, and their mean tokens over the pairs where both runs
    have a token value (None when no pair has; ``pair_summary``). The tasks where the adaptive graph does better
    come first: by the difference in the share correct, then by the ratio of the tokens. With ``per_task`` False,
    one row over all the label's pairs (``task_id`` None, ``tasks`` how many): a held-out batch's figure gives no
    value per task, and the totals of section e are its table view."""
    pairs = desc["paired"]["pairs"]
    labels = list(dict.fromkeys(p["label"] for p in pairs))
    if not labels:
        return []
    lab = "adaptive" if "adaptive" in labels else labels[0]
    mine = [p for p in pairs if p["label"] == lab]
    groups = ({t: [p for p in mine if p["task_id"] == t] for t in sorted({p["task_id"] for p in mine})} if per_task
              else {None: mine})
    out = []
    for task_id, tp in groups.items():
        s = pair_summary(tp)
        row = {"label": lab, "task_id": task_id, "tasks": len({p["task_id"] for p in tp}), "pairs": s["pairs"],
               "token_pairs": s["token_pairs"]}
        for side in ("adaptive", "fixed"):
            row[f"{side}_correct"] = s[f"{side}_correct"] / s["pairs"]
            row[f"{side}_tokens"] = s[f"{side}_tokens_per_run"]
        out.append(row)

    def ratio(r: dict) -> float:
        return r["adaptive_tokens"] / r["fixed_tokens"] if r["token_pairs"] and r["fixed_tokens"] else float("inf")

    return sorted(out, key=lambda r: (r["fixed_correct"] - r["adaptive_correct"], ratio(r), r["task_id"] or ""))


def write_figure(desc: dict, path: Path, stamp: str | None, per_task: bool = True) -> Path | None:
    """``fig_adaptivity.png`` (and a PDF copy): per task, the share of paired runs correct and the tokens per run
    (on the batch's one measure, which the panel names), the fixed workflow (circle) beside the adaptive graph
    (diamond), in the colours every result figure gives the two systems (``figures.colors``), with ``stamp`` above
    everything (``figures._stamp``). None when there is no pair. The tables of section e are its table view. With
    ``per_task`` False (a held-out batch), one row over all tasks, which names none (``figure_data``)."""
    rows = figure_data(desc, per_task)
    if not rows:
        return None
    from clinforma.eval import figures as figs

    plt = figs.plt
    fixed, lab = desc["paired"]["fixed_label"], rows[0]["label"]
    col = figs.colors([fixed, lab])
    n = len(rows)
    fig, axes = plt.subplots(1, 2, figsize=(9.6, 0.38 * n + 1.5), sharey=True, layout="constrained")
    off = 0.15
    ys = list(range(n - 1, -1, -1))
    for ax, key, name in ((axes[0], "correct", "Paired runs correct"),
                          (axes[1], "tokens", f"Tokens per run ({desc['token_measure']}; mean over the pairs)")):
        scale = 100 if key == "correct" else 1 / 1000
        for r, y in zip(rows, ys):
            a, f = r[f"adaptive_{key}"], r[f"fixed_{key}"]
            if a is None or f is None:
                ax.annotate("not recorded", (0, y), va="center", fontsize=8, color=figs.INK2)
                continue
            ax.scatter([f * scale], [y + off], s=52, marker="o", color=col[fixed], edgecolor="white", linewidth=2,
                       zorder=3)
            ax.scatter([a * scale], [y - off], s=46, marker="D", color=col[lab], edgecolor="white", linewidth=2,
                       zorder=3)
        if key == "correct":
            ax.set_xlim(-6, 106)
            ax.set_xticks([0, 50, 100], ["0%", "50%", "100%"])
        else:
            ax.set_xlim(left=0)
            ax.margins(x=0.12)
            ax.set_xlabel("thousand tokens")
        ax.set_title(name, loc="left", fontsize=10)
        ax.set_ylim(-0.6, n - 0.4)
        figs._clean(ax)

    def row_label(r: dict) -> str:
        return (r["task_id"] if per_task else f"all {r['tasks']} tasks") + f" (n={r['pairs']})"

    axes[0].set_yticks(ys, [row_label(r) for r in rows])
    handles = [plt.Line2D([], [], linestyle="none", marker=m, markersize=7, markerfacecolor=col[x],
                          markeredgecolor="white", label=figs.pretty(x)) for x, m in ((fixed, "o"), (lab, "D"))]
    fig.legend(handles=handles, loc="outside upper right", ncol=2, frameon=False, fontsize=9)
    fig.suptitle(f"Adaptive graph and fixed workflow {'per task' if per_task else 'over all tasks'} "
                 f"({desc['batch']})", x=0.01, ha="left", fontweight="bold", fontsize=11)
    figs._stamp(fig, stamp)
    figs._save(fig, path)
    plt.close(fig)
    return path


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m clinforma.eval.adaptivity", description=__doc__.split("\n\n")[0])
    ap.add_argument("batch", help="a batch folder, e.g. results/eval/<name>")
    ap.add_argument("--runs", type=int, metavar="N", help="only run indices below N")
    ap.add_argument(fulldata.PREVIEW_OPTION, action="store_true", dest="demo_preview",
                    help="analyse a held-out folder that is not scored on the full data, as a preview: the files and "
                         "the output start with the preview stamp (analysis plan §3)")
    ap.add_argument("--per-task", action="store_true",
                    help=f"held-out batch: also write {TASKS_MD}, the analysis with its per-task tables, for Howie's "
                         "eyes only (gitignored); nothing of it is printed")
    args = ap.parse_args(argv)
    batch = Path(args.batch)
    if not (batch / "scores.jsonl").is_file():
        ap.error(f"no scores.jsonl in {batch}")
    if args.runs is not None and args.runs < 1:
        ap.error("--runs takes a number of 1 or more")
    rows = load_rows(batch)
    heldout = _heldout(batch, rows)
    try:
        stamp = fulldata.check(batch, rows, heldout=heldout, demo_preview=args.demo_preview)
    except fulldata.DemoPreviewRefused as e:          # names folders and commands only
        print(f"refused: {e}", file=sys.stderr)
        return EXIT_REFUSED
    warnings = process_warnings(batch, heldout, rows, args.runs)
    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)
    fig_stamp = "\n".join(x for x in (stamp, PROCESS_STAMP if warnings else None) if x) or None
    try:                                  # a held-out batch: aggregate outputs, and an error shows only its type
        with library_messages_silenced(heldout):
            desc = adaptivity_batch(batch, args.runs)
            figure = write_figure(desc, batch / FIGURE, fig_stamp, per_task=not heldout)
            every = {"process_warnings": warnings, **desc, "figure": figure.name if figure else None,
                     "figure_per_task": not heldout}
            shown = stamped_json(counts_only(every) if heldout else every, stamp)
            md = stamped(markdown(shown), stamp)
            howie = for_howie(stamped(markdown(every, tasks_file=True), stamp)) if heldout and args.per_task else None
    except Exception as e:
        if not heldout:
            raise
        print(f"error: the analysis failed ({type(e).__name__}); the details are not shown for a held-out batch",
              file=sys.stderr)
        return 1
    (batch / ADAPTIVITY_JSON).write_text(json.dumps(shown, indent=1, default=str) + "\n")
    (batch / ADAPTIVITY_MD).write_text(md)
    print(md, end="")
    print(f"wrote {batch / ADAPTIVITY_MD} and {batch / ADAPTIVITY_JSON}" + (f" and {figure}" if figure else ""))
    if howie is not None:               # names held-out tasks, keys and codes: for Howie's eyes only, not printed
        (batch / TASKS_MD).write_text(howie)
        print(f"wrote {batch / TASKS_MD}: the per-task tables, for Howie's eyes only (not printed)")
    elif args.per_task:
        print(f"--per-task: {ADAPTIVITY_MD} of a development batch gives the per-task tables itself")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
