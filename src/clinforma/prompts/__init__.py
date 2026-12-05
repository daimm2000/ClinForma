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
        "is a `timing.gap` decision; one up to the prediction time (for example died or left within the first 24 h,",
        "or died during the index stay) is `cohort.exclusion.<name>`; a death or record end inside the outcome window",
        "is `outcome.censoring`. A criterion usually needs two or three keys: the criterion itself",
        "(`cohort.inclusion.ckd`), its code set (`codes.ckd`) and, for labs, its threshold (`codes.creatinine.threshold`).",
        "",
        "Naming: give a parametric key the concept's short core word or words, in plain English",
        "(`cohort.exclusion.hospice`, `cohort.exclusion.transfer`, `codes.heart_failure`, `codes.glucose`, `codes.icu`),",
        "and when the request names a criterion, its own words (`cohort.exclusion.limited_life_expectancy`). File a",
        "question under the key of the decision it settles: which events count as the outcome under `outcome.event`",
        "(even when the answer is a code set), a criterion's code set under `codes.<concept>`, whether a group of",
        "stays is left out under `cohort.exclusion.<name>`.",
    ]
    return "\n".join(lines)


FULL_GUIDE = ("data_guide", "aces_guide")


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
