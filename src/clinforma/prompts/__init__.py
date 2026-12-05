"""Versioned prompt files (brief §4.6). Every run records the hash of each prompt it used."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from clinforma.spec import FIXED_KEYS, KEY_DESCRIPTIONS, PARAM_FAMILIES
from clinforma.trace import sha

PROMPT_DIR = Path(__file__).resolve().parent

_FAMILY_SYNTAX = {
    "cohort.inclusion": "cohort.inclusion.<name>",
    "cohort.exclusion": "cohort.exclusion.<name>",
    "codes": "codes.<concept>",
    "codes.threshold": "codes.<concept>.threshold",
}


@lru_cache(maxsize=None)
def load(name: str) -> str:
    """Text of ``prompts/<name>.md`` (name may include a subfolder, e.g. ``profiles/cardiology``)."""
    return (PROMPT_DIR / f"{name}.md").read_text(encoding="utf-8").strip()


def keys_text() -> str:
    lines = ["# Decision-point keys", "", "Use exactly these keys (<name> and <concept> are lower_snake_case):"]
    for k in FIXED_KEYS:
        lines.append(f"- `{k}`: {KEY_DESCRIPTIONS[k]}")
    for fam in ("cohort.inclusion", "cohort.exclusion", "codes", "codes.threshold"):
        lines.append(f"- `{_FAMILY_SYNTAX[fam]}`: {PARAM_FAMILIES[fam][1]}")
    lines += [
        "",
        "Where exclusions go: a death, discharge or other event between the prediction time and the outcome window",
        "is a `timing.gap` decision; a criterion the request states for the time up to the prediction time is",
        "`cohort.exclusion.<name>` (died during the index stay: `cohort.exclusion.in_hospital_death`), but a question",
        "about stays that end early (died or left within the first 24 h) goes under `timing.gap`, whose answer also",
        "settles any gap after them; a death or record end inside the outcome window",
        "is `outcome.censoring`. A criterion usually needs two or three keys: the criterion itself",
        "(`cohort.inclusion.ckd`), its code set (`codes.ckd`) and, for labs, its threshold (`codes.creatinine.threshold`).",
        "",
        "Naming: give a parametric key the fewest plain-English words that name its concept, without code numbers,",
        "stages, time words or negations (`codes.heart_failure`, `codes.icu`;",
        "`cohort.exclusion.dialysis`, not `cohort.exclusion.prior_dialysis` or `cohort.inclusion.no_dialysis`); a group",
        "the request names keeps its words (`cohort.exclusion.major_comorbidity`). Two keys of one family about one",
        "concept each get a word that tells them apart (`cohort.inclusion.lactate_range` and",
        "`cohort.inclusion.lactate_measured`). File a question under the key of the decision it settles: which records",
        "count as a death or a readmission under `outcome.event`; whether a death after the ICU or hospital stay ends",
        "counts under `outcome.window`; the codes of any other outcome or criterion under `codes.<concept>`, a lab",
        "cut-off under `codes.<concept>.threshold` (an entry range on the same lab under its criterion); whether a",
        "group of stays is left out under `cohort.exclusion.<name>`.",
    ]
    return "\n".join(lines)


FULL_GUIDE = ("data_guide", "aces_guide")

# The knowledge-matched ablation of the single agent ("single agent + every specialist note"): the notes that the
# multi-agent systems' planner and specialists carry and the single agent's own prompt lacks.
NOTES_MODES = ("specialist",)
NOTES_SOURCES = ("planner", "specialist", "profiles/cardiology", "profiles/critical_care", "profiles/lab",
                 "profiles/nephrology", "profiles/pharmacy")
_CHECKLIST_START = "Decisions you own that requests often leave open"
_CHECKLIST_END = "Then list your questions for the user"
_CODE_SET_NOTE = (
    "Code sets and criteria (the specialists' template): for each clinical concept, search by words and by code\n"
    "prefix, cover ICD-9 and ICD-10 for diagnoses and check units for labs. A concept's code set is open in its\n"
    "subtypes, combination codes, related conditions that are not the concept itself, and which stays' diagnoses\n"
    "count (this stay, earlier stays only, or a look-back such as 365 days); ask whether borderline codes count when\n"
    "they change labels. When the request names a group of conditions as one criterion, use one key named with the\n"
    "request's words for the group.")


def specialist_notes() -> str:
    """Every note the planner and the specialists carry that the single agent's prompt lacks: the planner's checklist
    of decisions requests often leave open, the specialist template's code-set decisions, and the notes of the five
    specialist profiles, each under its title and domain."""
    from clinforma.agents.profiles import load_profiles

    planner = load("planner")
    start, end = planner.index(_CHECKLIST_START), planner.index(_CHECKLIST_END)
    checklist = planner[start:end].strip().replace("Decisions you own that requests", "Decisions that requests", 1)
    parts = ["# Specialist notes",
             "The planner and the clinical specialists of the multi-agent systems carry these notes; you carry them "
             "too.",
             checklist, _CODE_SET_NOTE]
    for p in load_profiles().values():
        parts.append(f"## Notes of the {p.title} ({p.domain})\n{p.notes}")
    return "\n\n".join(parts)


def system_prompt(role: str, *, guides: tuple[str, ...] = FULL_GUIDE, extra: str = "") -> str:
    """Role prompt (+ extra text) + the shared reference files + the decision-point keys."""
    parts = [load(role)]
    if extra:
        parts.append(extra.strip())
    parts += [load(g) for g in guides]
    parts.append(keys_text())
    return "\n\n".join(parts)


def hashes(names: list[str]) -> dict[str, str]:
    return {n: sha(load(n)) for n in names}
