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
from dataclasses import dataclass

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
        "runs": len(rs), "runs_with_state": len(with_audit),
        "audited": sum(f.audit["rounds"] > 0 for f in with_audit),
        "rounds": sum(f.audit["rounds"] for f in with_audit),
        "rounds_not_run": sum(f.audit["rounds_not_run"] for f in with_audit),
        "failing": sum(f.audit["failing"] for f in with_audit),
        "runs_with_repair": sum(f.run.state.repair_rounds > 0 for f in with_audit),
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
        "runs_repair_questions_unknown": len(with_audit) - len(known),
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
    fixed run got a field, a question or a must-ask answer from them that the adaptive run lacks."""
    fixed = next(iter(_labels_of(facts, labels, "fixed")), None)
    entries, totals = [], {}
    for lab in _labels_of(facts, labels, "adaptive") if fixed else []:
        pairs, unpaired = _pairs(facts, fixed, lab)
        rows = [skipped_pair(a, f) for a, f in pairs]
        for task_id in sorted({p["task_id"] for p in rows}):
            mine = [p for p in rows if p["task_id"] == task_id]
            entries.append({"label": lab, "task_id": task_id, "pairs": mine, **{
                k: v for k, v in _skip_counts(mine, 0).items() if k not in ("pairs", "unpaired")},
                "n_pairs": len(mine), "skipped": sorted({s for p in mine for s in p.get("skipped") or []}),
                "decisions_lacking": sorted({d for p in mine for d in p.get("decisions_lacking") or []})})
        totals[lab] = _skip_counts(rows, unpaired)
    return {"fixed_label": fixed, "tasks": entries, "totals": totals}


def _side(f: RunFacts) -> dict:
    return {"status": f.run.status, "correct": f.run.status == "correct", "called": f.called,
            "n_called": len(f.called) if f.called is not None else None,
            "questions": len(f.questions) if f.questions is not None else f.run.row.get("n_questions"),
            "received": f.received, "covered": f.covered, "tokens": f.tokens if f.counted else None}


def paired_table(facts: list[RunFacts], labels: list[str]) -> dict:
    """Section e. Each adaptive run beside the fixed run of the same task and run index: correct on the scoring
    data, specialists called, questions, must-ask answers received (key-matched), decisions asked about (by example
    patient, when ``coverage.jsonl`` holds the run) and tokens; ``differs`` names what differs (correctness,
    received, covered). ``candidates``: the tasks with a pair that differs in correctness or in the decisions asked
    about, the candidates for when the adaptive graph helps (or hurts)."""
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
        totals[lab] = {"pairs": len(mine), "unpaired": unpaired,
                       "adaptive_only_correct": sum(p["adaptive"]["correct"] and not p["fixed"]["correct"]
                                                    for p in mine),
                       "fixed_only_correct": sum(p["fixed"]["correct"] and not p["adaptive"]["correct"] for p in mine),
                       "differ_in_received": sum("received" in p["differs"] for p in mine),
                       "differ_in_covered": sum("covered" in p["differs"] for p in mine),
                       "candidate_tasks": sum(c["label"] == lab for c in candidates)}
    return {"fixed_label": fixed, "pairs": pairs_out, "candidates": candidates, "totals": totals}
