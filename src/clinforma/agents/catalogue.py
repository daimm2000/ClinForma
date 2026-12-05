"""The decision catalogue (r3, multi-agent systems only): a few label-changing decisions that requests often leave
open, enforced by code. The single agent never sees any of it.

Triage tags the request's shape (``TriageOut.outcome_kind``, ``predicts_at_discharge``, ``lab_value_concepts``);
code decides which items apply (``applicable``), assigns each its decision key and owner, renders a proposer's items
as a checklist in its prompt (``render``) and checks that every item is either drafted as a question or settled by
a quote of the request that names it (``cover``). LLMs only tag the shape and draft the questions.

Drafts: a proposer's first ``MAX_PROPOSER_QUESTIONS`` drafts are as in r2 (their keys and tiers stay the proposer's,
also for a draft marked with an item); up to ``MAX_EXTRA`` more are allowed, only for checklist items. Code files an
extra draft under its item's key (``normalize``). The workflow queues every extra draft after every proposer's first
drafts, so that it takes only a slot they left, and asks at most two per run (``workflow.MAX_EXTRA_ASKED``); among
the extras the death record goes ahead of the readmission definition (``reserve_rank``).

Every row of ``TABLE`` cites its basis outside the held-out set (``Entry.source``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

PLANNER = "planner"
CONCEPT = "concept"             # an item owned by the owner of its concept
MAX_PROPOSER_QUESTIONS = 3      # a proposer's first drafts, as in r2 (workflow.MAX_PROPOSER_QUESTIONS)
MAX_EXTRA = 3                   # extra drafts per proposer beyond them, only for checklist items
OUTCOME_KINDS = ("death", "readmission", "death_or_readmission", "lab", "other")


@dataclass(frozen=True)
class Entry:
    """One row of the catalogue: a family of items."""
    id: str
    key: str                    # the decision key; '{c}' stands for the concept's name
    owner: str                  # PLANNER, or CONCEPT (the concept's owner; the planner if that one is not called)
    applies: str                # 'death', 'readmission', 'discharge' or 'lab' (see ``applicable``)
    keywords: tuple[str, ...]   # a quote settles the item only if it holds one of these (whole words)
    reserve: bool               # an outcome-definition item: its extra drafts are ordered by ``rank``
    source: str                 # the documented basis, outside the held-out set
    text: str                   # what the item decides (checklist line; '{c}' as above)
    hint: str                   # the words that settle it (checklist line)
    number: bool = False        # the quote must also give a number (a cut-off)
    rank: int = 2               # order of the reserve items' extra drafts: the death record, then the readmission one


TABLE: tuple[Entry, ...] = (
    Entry("death_record", "outcome.event", PLANNER, "death",
          ("time of death", "date of death", "death date", "death time", "death record", "death records",
           "recorded death", "death is recorded", "death recorded", "disposition", "discharge location",
           "discharge status", "meds death", "discharge died"),
          True,
          "planner.md checklist ('Death: which records count: HOSPITAL_DISCHARGE//DIED, MEDS_DEATH, or either "
          "[outcome.event]'); prompts.keys_text() ('which records count as a death ... under outcome.event'); dev "
          "task md_mort_hosp_48h (must_ask outcome.event: the death record)",
          "which records count as a death: the discharge disposition (`HOSPITAL_DISCHARGE//DIED`), the recorded "
          "death (`MEDS_DEATH`), or either",
          "words that name the record (time of death, death record, discharge disposition or location)",
          rank=0),
    Entry("readmission_definition", "outcome.event", PLANNER, "readmission",
          ("any type", "any kind", "admission type", "type of admission", "elective", "planned", "unplanned",
           "scheduled", "observation", "any reason", "any cause", "all cause", "emergency", "urgent", "any new",
           "any admission", "any hospital admission", "any readmission"),
          True,
          "planner.md checklist ('Readmission: which admissions count ... [outcome.event]'); prompts.keys_text(); "
          "aces_guide.md section 5 usual default ('a readmission is any new admission'); dev task md_readm_cad_30d "
          "(must_ask outcome.event: which admissions count)",
          "which admissions count as a readmission: any new admission of any type (elective or planned admissions "
          "and observation stays included), or only unplanned ones",
          "words that say which admissions count (of any type, elective, planned, observation, for any reason)",
          rank=1),
    Entry("hospice", "cohort.exclusion.hospice", PLANNER, "discharge", ("hospice",), False,
          "planner.md checklist ([cohort.exclusion.hospice]); aces_guide.md section 5 ('Which to ask': exclusions "
          "of small groups of stays; usual default: hospice, transfer and against-advice discharges stay in); dev "
          "task md_pdmort_32d (must_ask cohort.exclusion.hospice_discharge)",
          "whether stays discharged to hospice (`HOSPITAL_DISCHARGE//HOSPICE`) stay in the cohort",
          "words about hospice"),
    Entry("transfer", "cohort.exclusion.transfer", PLANNER, "discharge",
          ("transfer", "transfers", "transferred", "acute hospital", "another hospital", "other hospital"), False,
          "planner.md checklist ([cohort.exclusion.transfer]); aces_guide.md section 5 ('Which to ask'; usual "
          "default: transfers stay in)",
          "whether stays that end in a transfer to another acute-care hospital (`HOSPITAL_DISCHARGE//ACUTE "
          "HOSPITAL`) stay in the cohort",
          "words about transfers"),
    Entry("against_advice", "cohort.exclusion.against_advice", PLANNER, "discharge",
          ("against advice", "against medical advice", "ama", "self discharge", "left against"), False,
          "planner.md checklist ([cohort.exclusion.against_advice]); aces_guide.md section 5 ('Which to ask'; "
          "usual default: against-advice discharges stay in)",
          "whether stays discharged against medical advice (`HOSPITAL_DISCHARGE//AGAINST ADVICE`) stay in the "
          "cohort",
          "words about discharges against advice"),
    Entry("lab_measured", "cohort.inclusion.{c}_measured", CONCEPT, "lab",
          ("measured", "measurement", "measurements", "measure", "unmeasured", "tested"), False,
          "aces_guide.md section 5 (abnormal-lab outcome: whether a sample needs at least one measurement in the "
          "outcome window [cohort.inclusion.<name>]); profiles/lab.md notes (at least one measurement, also for a "
          "range criterion); prompts.keys_text() (cohort.inclusion.lactate_measured); dev task "
          "meds_dev_hyponatremia (must_ask cohort.inclusion.sodium_measured)",
          "whether a sample needs at least one `{c}` measurement in the period its outcome or criterion looks at "
          "(without one it is left out rather than negative)",
          "words about a measurement (measured, measurement)"),
    Entry("lab_threshold", "codes.{c}.threshold", CONCEPT, "lab",
          ("below", "above", "under", "over", "less than", "more than", "greater than", "lower than",
           "higher than", "at least", "at most", "or more", "or less", "or above", "or below", "or higher",
           "or lower", "or greater", "or fewer", "or smaller", "or larger", "greater or equal", "less or equal",
           "exceeds", "exceeding", "exactly", "inclusive", "exclusive", "<", ">", "<=", ">=", "≤", "≥"),
          False,
          "aces_guide.md section 5 ('whether the cut-off value itself is abnormal [codes.<concept>.threshold]'); "
          "profiles/lab.md notes (thresholds: value, unit, and whether the cut-off itself counts); specialist.md "
          "(propose codes.<concept>.threshold); dev tasks md_lab_acidosis and md_lab_thrombocytopenia (must_ask "
          "codes.<c>.threshold)",
          "the `{c}` cut-off: its value and unit, and whether a value exactly at the cut-off counts (a question "
          "about a range criterion's ends keeps its criterion's key)",
          "the cut-off value with its direction (below 135, at least 2)",
          number=True),
)
ENTRIES = {e.id: e for e in TABLE}


@dataclass(frozen=True)
class Item:
    """An entry applied to this task: its key and owner are code's."""
    id: str                     # the entry's id, plus ':<concept>' for a concept's item
    key: str
    owner: str
    entry: Entry
    concept: str | None = None

    @property
    def reserve(self) -> bool:
        return self.entry.reserve

    def line(self) -> str:
        c = self.concept or ""
        return (f"- `{self.id}` (key `{self.key}`): {self.entry.text.format(c=c)}. The request settles it only with "
                f"{self.entry.hint}.")

    def trace(self) -> dict:
        return {"id": self.id, "key": self.key, "owner": self.owner, "reserve": self.reserve}


def entry_of(item_id: str | None) -> Entry | None:
    return ENTRIES.get((item_id or "").split(":", 1)[0])


def reserve_rank(item_id: str | None) -> int | None:
    """The item's place among the reserve items' extra drafts (lower first), or None if it is not a reserve item."""
    e = entry_of(item_id)
    return e.rank if e is not None and e.reserve else None


def _record(triage: Any) -> dict:
    if triage is None:
        return {}
    if hasattr(triage, "model_dump"):
        return triage.model_dump()
    return dict(triage)


def applicable(triage: Any) -> list[Item]:
    """The items that apply, from triage's tags: ``triage`` is a TriageOut or the run state's triage record (whose
    ``called`` lists the specialists the run calls; without it, those triage selected and the concepts' owners).

    - the death record: death alone is the outcome (a composite outcome gets only the readmission definition, since
      both would be filed under `outcome.event`; exits and exclusion windows get none);
    - the readmission definition: a readmission, alone or with death, is the outcome;
    - hospice, transfer and against-advice discharges: the prediction is at a stay's discharge (transfers first,
      hospice first when the outcome is a death, against-advice last: the planner checklist's order);
    - the cut-off, for each concept triage tagged as carrying a lab-value cut-off, and a measurement requirement when
      that concept is the outcome; the concept's owner owns them (the planner if that specialist is not called).
    """
    t = _record(triage)
    kind = t.get("outcome_kind") or "other"
    concepts = {c["name"]: c for c in t.get("concepts") or []}
    if t.get("called") is not None:
        called = set(t["called"])
    else:
        called = {s["specialist"] for s in t.get("selected") or []} | {c["owner"] for c in concepts.values()}
    labs = [n for n in dict.fromkeys(t.get("lab_value_concepts") or []) if n in concepts]
    out: list[Item] = []
    for e in TABLE:
        if (e.applies == "death" and kind == "death"
                or e.applies == "readmission" and kind in ("readmission", "death_or_readmission")
                or e.applies == "discharge" and t.get("predicts_at_discharge")):
            out.append(Item(e.id, e.key, e.owner, e))
        elif e.applies == "lab":
            for c in labs:
                # a measurement requirement is a question only about an outcome: for a trigger or a criterion such
                # as "a lactate above 2", a patient with no measurement is out under both alternatives (r3 review)
                if e.id == "lab_measured" and concepts[c].get("role") != "outcome":
                    continue
                owner = concepts[c]["owner"] if concepts[c]["owner"] in called else PLANNER
                out.append(Item(f"{e.id}:{c}", e.key.format(c=c), owner, e, c))
    if kind != "death":
        ids = [i.id for i in out]
        if "hospice" in ids and "transfer" in ids:
            h, tr = ids.index("hospice"), ids.index("transfer")
            out[h], out[tr] = out[tr], out[h]
    return out


def render(items: list[Item], allowance: int) -> str:
    """The proposer's checklist (its prompt), outside the checklist markers of planner.md."""
    budget = (f"'question budget' holds only once you have drafted {allowance} questions" if allowance
              else "'question budget' holds now, since the question cap is used up")
    return "\n".join(
        ["# Your checklist (decisions that requests of this kind often leave open; code checks each)"]
        + [i.line() for i in items]
        + ["For each item, either draft a question under the key shown, with `item` set to the item's id, or, if "
           "the request's own words settle it, add {\"item\": the id, \"quote\": those words, copied exactly} to "
           f"`settled`. A reason that no label depends on it is not accepted for these items; {budget}. Beyond "
           f"your first {MAX_PROPOSER_QUESTIONS} questions you may draft up to {MAX_EXTRA} more, only for these items; "
           "code asks one of these only if a question slot remains."])


# ---------------------------------------------------------------------------
# Quotes
# ---------------------------------------------------------------------------

_WORD = re.compile(r"[a-z0-9]+(?:\.[0-9]+)*|[<>≤≥]=?")


def words(text: str) -> list[str]:
    """Lower-case words and numbers (and comparison signs); punctuation and spacing are ignored."""
    return _WORD.findall(text.lower())


def _contains(seq: list[str], sub: list[str]) -> bool:
    n = len(sub)
    return n > 0 and any(seq[i:i + n] == sub for i in range(len(seq) - n + 1))


def quote_found(quote: str, text: str) -> bool:
    """The quote's words appear in the text, in order and adjacent (case, punctuation and spacing ignored)."""
    return _contains(words(text), words(quote))


def settles(item: Item, quote: str, request: str) -> str | None:
    """None if the quote settles the item: it is the request's words and names the decision (a keyword, and for a
    cut-off a number); otherwise what is wrong with it."""
    if not quote_found(quote, request):
        return "the quote is not in the request (copy the request's words exactly)"
    w = words(quote)
    if not any(_contains(w, words(k)) for k in item.entry.keywords):
        return f"the quote does not settle it: it needs {item.entry.hint}"
    if item.entry.number and not any(t[0].isdigit() for t in w):
        return "the quote gives no cut-off value"
    return None


# ---------------------------------------------------------------------------
# Drafts and coverage (on a proposal: fields, questions with ``item``, settled, not_asked)
# ---------------------------------------------------------------------------

def normalize(p, items: list[Item], first: int = MAX_PROPOSER_QUESTIONS):
    """Code marks and files the proposer's drafts. A draft whose key is an item's key is marked with that item; a
    mark that is not on the proposer's checklist is cleared. An extra draft (beyond the first ``first``) marked with
    an item goes under the item's key, except that a criterion question (`cohort.*`) is never moved out of the
    criteria (to a code-set, cut-off or outcome key: r3 review, an exclusion's answer would be lost); the proposer's
    field and not_asked entry under the draft's old key move with it (a field already under the item's key wins). A
    draft among the first keeps the proposer's key (r2)."""
    by_id = {i.id: i for i in items}
    by_key = {i.key: i for i in items}
    out = []
    moved: dict[str, str] = {}
    for n, q in enumerate(p.questions):
        it = by_id.get(q.item) if q.item else None
        it = it or by_key.get(q.key)
        upd: dict[str, Any] = {}
        if it is None:
            if q.item is not None:
                upd["item"] = None
        else:
            if q.item != it.id:
                upd["item"] = it.id
            if (n >= first and q.key != it.key
                    and not (q.key.startswith("cohort.") and not it.key.startswith("cohort."))):
                upd["key"] = it.key
                moved[q.key] = it.key
        out.append(q.model_copy(update=upd) if upd else q)
    update: dict[str, Any] = {"questions": out}
    if moved:
        update["fields"] = _rekeyed(p.fields, moved)
        update["not_asked"] = _rekeyed(p.not_asked, moved)
    return p.model_copy(update=update)


def _rekeyed(entries: list, moved: dict[str, str]) -> list:
    """``entries`` (fields or not_asked) with each key in ``moved`` renamed; an entry whose new key is already taken
    is dropped."""
    taken = {e.key for e in entries}
    out = []
    for e in entries:
        if e.key in moved:
            new = moved[e.key]
            if new in taken:
                continue
            taken.add(new)
            e = e.model_copy(update={"key": new})
        out.append(e)
    return out


def draft_problems(p, items: list[Item], first: int = MAX_PROPOSER_QUESTIONS) -> list[str]:
    """The 3 + 3 rule on a normalized proposal: beyond the first drafts only drafts of checklist items, at most
    ``MAX_EXTRA`` of them, and one draft per item. Nothing to check without a checklist (r2 limits apply)."""
    if not items:
        return []
    errs = []
    extra = p.questions[first:]
    bad = [f"questions[{first + n}] ({q.key})" for n, q in enumerate(extra) if q.item is None]
    if bad:
        errs.append(f"beyond your first {first} questions, only questions for a checklist item are allowed (set "
                    f"`item` to its id): {', '.join(bad)}")
    if len(extra) > MAX_EXTRA:
        errs.append(f"ask at most {first + MAX_EXTRA} questions: your first {first} and at most {MAX_EXTRA} more "
                    "for checklist items")
    seen: dict[str, int] = {}
    for n, q in enumerate(p.questions):
        if q.item is None:
            continue
        if q.item in seen:
            errs.append(f"questions[{seen[q.item]}] and questions[{n}] both answer checklist item {q.item}: keep one")
        else:
            seen[q.item] = n
    return errs


def allowed(questions: list, first: int = MAX_PROPOSER_QUESTIONS) -> list:
    """The drafts a normalized proposal keeps when code repairs it: the first ``first`` as they are, then at most
    ``MAX_EXTRA`` extra drafts of checklist items not drafted before (with no checklist: the first ``first``)."""
    out = list(questions[:first])
    seen = {q.item for q in out if q.item}
    for q in questions[first:]:
        if q.item and q.item not in seen and len(out) < first + MAX_EXTRA:
            out.append(q)
            seen.add(q.item)
    return out


def cover(items: list[Item], p, request: str, allowance: int) -> tuple[list[str], list[Item], dict[str, str]]:
    """Coverage of the checklist by a normalized proposal: an item is covered by a draft marked with it, by a
    ``settled`` quote that settles it, or by 'question budget' in ``not_asked`` once ``allowance`` questions are
    drafted. Returns the errors, the uncovered items and the settling quote of each settled item."""
    drafted = {q.item for q in p.questions if q.item}
    quotes: dict[str, list[str]] = {}
    for s in p.settled:
        quotes.setdefault(s.item, []).append(s.quote)
    budget = {n.key for n in p.not_asked if "budget" in n.reason.lower()}
    budget_ok = len(p.questions) >= allowance
    uncovered: list[Item] = []
    notes: list[str] = []
    settled: dict[str, str] = {}
    for it in items:
        if it.id in drafted:
            continue
        why = [(qt, settles(it, qt, request)) for qt in quotes.get(it.id, [])]
        ok = [qt for qt, w in why if w is None]
        if ok:
            settled[it.id] = ok[0]
            continue
        if it.key in budget and budget_ok:
            continue
        uncovered.append(it)
        note = f"{it.id} ({it.key})"
        if why:
            note += f" [your quote {why[-1][0]!r}: {why[-1][1]}]"
        elif it.key in budget:
            note += f" ['question budget' holds only once you have drafted {allowance} questions]"
        notes.append(note)
    if not uncovered:
        return [], [], settled
    return ([f"checklist items not covered: {'; '.join(notes)}. For each, draft a question with `item` set to its "
             "id, or quote in `settled` the request's words that settle it; a reason that no label depends on it is "
             "not accepted for a checklist item"], uncovered, settled)
