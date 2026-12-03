"""TaskSpec v1 and the decision-point keys (brief §4.1).

The same keys are used by the agents (spec fields, ``ask_user``), by the evaluation
(``must_ask.yaml``, the simulated user) and by task authors (``hidden_spec.yaml``).
The key list is frozen once the dev tasks pass ``check_task`` (see docs/PROGRESS.md).

Key grammar
-----------
Fixed keys::

    cohort.trigger  cohort.sampling
    timing.prediction_time  timing.input_window  timing.gap
    outcome.event  outcome.window  outcome.boundary  outcome.censoring

Parametric keys (``<name>`` is lower_snake_case)::

    cohort.inclusion.<name>      e.g. cohort.inclusion.heart_failure, cohort.inclusion.adult
    cohort.exclusion.<name>      e.g. cohort.exclusion.in_hospital_death
    codes.<concept>              e.g. codes.heart_failure
    codes.<concept>.threshold    e.g. codes.creatinine.threshold
"""

from __future__ import annotations

import re
from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SPEC_VERSION = "1.0"

FIXED_KEYS: tuple[str, ...] = (
    "cohort.trigger",
    "cohort.sampling",
    "timing.prediction_time",
    "timing.input_window",
    "timing.gap",
    "outcome.event",
    "outcome.window",
    "outcome.boundary",
    "outcome.censoring",
)

# family -> (pattern, question it answers, default owner)
PARAM_FAMILIES: dict[str, tuple[str, str, str]] = {
    "cohort.inclusion": (r"^cohort\.inclusion\.([a-z][a-z0-9_]*)$",
                         "An inclusion criterion (age, prior diagnosis, lab, medication) and its time range relative to the trigger",
                         "specialist"),
    "cohort.exclusion": (r"^cohort\.exclusion\.([a-z][a-z0-9_]*)$",
                         "An exclusion criterion, e.g. died or left within the first 24 h",
                         "planner"),
    "codes.threshold": (r"^codes\.([a-z][a-z0-9_]*)\.threshold$",
                        "A lab threshold: value, unit, and whether the cut-off is inclusive",
                        "lab"),
    "codes": (r"^codes\.([a-z][a-z0-9_]*)$",
              "Which codes define a concept (evidence: code descriptions and demo counts)",
              "specialist"),
}

KEY_DESCRIPTIONS: dict[str, str] = {
    "cohort.trigger": "Which event starts a sample: hospital admission, ICU admission, discharge, ...",
    "cohort.sampling": "Every qualifying event, or only the first per patient",
    "timing.prediction_time": "When the prediction is made, relative to the trigger",
    "timing.input_window": "Which data the model may use (start and end of the input window)",
    "timing.gap": "Gap between input and target, and who is excluded during it",
    "outcome.event": "Which event counts as positive",
    "outcome.window": "What the outcome window is anchored to, and its length",
    "outcome.boundary": "Whether the outcome window's end counts (is an event on exactly day 30 positive?)",
    "outcome.censoring": "What to do when the record ends (or the patient dies) before the outcome window closes",
}

FIXED_OWNERS: dict[str, str] = {k: "planner" for k in FIXED_KEYS}
FIXED_OWNERS["outcome.event"] = "specialist"

_COMPILED = {fam: re.compile(pat) for fam, (pat, _, _) in PARAM_FAMILIES.items()}


def parse_key(key: str) -> tuple[str, str | None]:
    """Return (family, name). Fixed keys have name None. Raises ValueError for invalid keys."""
    if not isinstance(key, str):
        raise ValueError(f"decision-point key must be a string, got {key!r}")
    if key in FIXED_KEYS:
        return key, None
    for fam in ("cohort.inclusion", "cohort.exclusion", "codes.threshold", "codes"):
        m = _COMPILED[fam].match(key)
        if m:
            return fam, m.group(1)
    raise ValueError(
        f"invalid decision-point key {key!r}; use one of {', '.join(FIXED_KEYS)} or "
        "cohort.inclusion.<name>, cohort.exclusion.<name>, codes.<concept>, codes.<concept>.threshold "
        "(names are lower_snake_case)"
    )


def is_valid_key(key: str) -> bool:
    try:
        parse_key(key)
    except ValueError:
        return False
    return True


def default_owner(key: str) -> str:
    fam, _ = parse_key(key)
    if fam in FIXED_OWNERS:
        return FIXED_OWNERS[fam]
    return PARAM_FAMILIES[fam][2]


def describe_key(key: str) -> str:
    fam, _ = parse_key(key)
    return KEY_DESCRIPTIONS.get(fam) or PARAM_FAMILIES[fam][1]


def _norm_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def _tokens(name: str) -> set[str]:
    return {t for t in _norm_name(name).split("_") if t}


def match_key(asked: str, candidates: dict[str, list[str]] | list[str]) -> str | None:
    """Map a key asked by a system to a key in a hidden spec.

    ``candidates`` maps hidden keys to their aliases (alternative names for the
    ``<name>`` part). Fixed keys must match exactly. Parametric keys must share the
    family; the names then match if equal, if one is an alias of the other, if one
    contains the other (names of 3+ characters), or if their word sets overlap by at
    least half. The best-scoring candidate wins; None if nothing in the family matches.
    """
    if isinstance(candidates, list):
        candidates = {k: [] for k in candidates}
    if asked in candidates:
        return asked
    try:
        fam, name = parse_key(asked)
    except ValueError:
        return None
    if name is None:
        return None
    asked_n = _norm_name(name)
    best, best_score = None, 0.0
    for cand, aliases in candidates.items():
        try:
            cfam, cname = parse_key(cand)
        except ValueError:
            continue
        if cfam != fam or cname is None:
            continue
        names = [_norm_name(cname)] + [_norm_name(a) for a in (aliases or [])]
        score = 0.0
        for n in names:
            if not n:
                continue
            if n == asked_n:
                score = max(score, 1.0)
            elif len(n) >= 3 and len(asked_n) >= 3 and (n in asked_n or asked_n in n):
                score = max(score, 0.8)
            else:
                a, b = _tokens(n), _tokens(asked_n)
                if a and b:
                    j = len(a & b) / len(a | b)
                    if j >= 0.5:
                        score = max(score, 0.5 + 0.2 * j)
        if score > best_score:
            best, best_score = cand, score
    return best


# ---------------------------------------------------------------------------
# Task-folder file models (eval/tasks/<split>/<task_id>/)
# ---------------------------------------------------------------------------

def _check_key(key: str) -> str:
    parse_key(key)
    return key


class HiddenField(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: Any
    note: str = Field(min_length=3, description="One plain-language sentence; the simulated user replies with it.")
    aliases: list[str] = Field(default_factory=list)


class HiddenSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: str
    fields: dict[str, HiddenField]

    @field_validator("fields")
    @classmethod
    def _keys_valid(cls, v: dict[str, HiddenField]) -> dict[str, HiddenField]:
        for k, f in v.items():
            _check_key(k)
            if k in FIXED_KEYS and f.aliases:
                raise ValueError(f"{k}: aliases are only used for parametric keys "
                                 "(cohort.inclusion.<name>, cohort.exclusion.<name>, codes.<concept>[.threshold]); "
                                 "fixed keys always match exactly")
        return v

    def aliases(self) -> dict[str, list[str]]:
        return {k: f.aliases for k, f in self.fields.items()}


class MustAskItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str
    answer: str

    @field_validator("key")
    @classmethod
    def _key_valid(cls, v: str) -> str:
        return _check_key(v)


TIME_FORMATS = ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d")


def parse_dt(value: str | datetime) -> datetime:
    if isinstance(value, datetime):
        return value
    for fmt in TIME_FORMATS:
        try:
            return datetime.strptime(str(value).strip(), fmt)
        except ValueError:
            continue
    raise ValueError(f"unparseable time {value!r} (use 'YYYY-MM-DD HH:MM')")


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid")
    time: str | None
    code: str
    value: float | None = None
    text: str | None = None

    @field_validator("time", mode="before")
    @classmethod
    def _time_ok(cls, v):
        if v is None or v == "":
            return None
        if isinstance(v, datetime):
            return v.strftime("%Y-%m-%d %H:%M:%S")
        parse_dt(v)
        return str(v)


class ExpectedRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prediction_time: datetime
    label: bool

    @field_validator("prediction_time", mode="before")
    @classmethod
    def _parse(cls, v):
        return parse_dt(v)


class Patient(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subject_id: int = Field(ge=9_000_001, le=9_999_999)
    probes: list[str] = Field(default_factory=list)
    note: str = ""
    events: list[Event] = Field(min_length=1)
    expected: list[ExpectedRow] = Field(default_factory=list, description="[] means excluded from the cohort")

    @field_validator("probes")
    @classmethod
    def _probes_valid(cls, v: list[str]) -> list[str]:
        for k in v:
            _check_key(k)
        return v

    @field_validator("expected")
    @classmethod
    def _unique_prediction_times(cls, v: list[ExpectedRow]) -> list[ExpectedRow]:
        times = [r.prediction_time for r in v]
        dup = sorted({t for t in times if times.count(t) > 1})
        if dup:
            raise ValueError(f"duplicate expected prediction_time(s): {[str(t) for t in dup]}")
        return v

    def as_timeline_input(self) -> dict:
        return {"subject_id": self.subject_id, "events": [e.model_dump() for e in self.events]}


class Timelines(BaseModel):
    model_config = ConfigDict(extra="forbid")
    patients: list[Patient] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_ids(self) -> "Timelines":
        ids = [p.subject_id for p in self.patients]
        dup = {i for i in ids if ids.count(i) > 1}
        if dup:
            raise ValueError(f"duplicate subject_id(s): {sorted(dup)}")
        return self


# ---------------------------------------------------------------------------
# Runtime TaskSpec (shared by all agents)
# ---------------------------------------------------------------------------

class FieldStatus(str, Enum):
    UNRESOLVED = "unresolved"
    PROPOSED = "proposed"
    CONFIRMED = "confirmed"


class FieldSource(str, Enum):
    REQUEST = "request"
    USER = "user"
    DEFAULT = "default"
    AGENT = "agent"


class SpecField(BaseModel):
    key: str
    value: str | None = None
    status: FieldStatus = FieldStatus.UNRESOLVED
    source: FieldSource | None = None
    owner: str = "planner"
    decided_by: str | None = None
    rationale: str = ""
    evidence: list[str] = Field(default_factory=list)

    @field_validator("key")
    @classmethod
    def _key_valid(cls, v: str) -> str:
        return _check_key(v)


class TaskSpec(BaseModel):
    """The shared, typed spec all agents write into. One field per decision point."""

    version: str = SPEC_VERSION
    request: str
    fields: dict[str, SpecField] = Field(default_factory=dict)

    def get(self, key: str) -> SpecField | None:
        return self.fields.get(key)

    def ensure(self, key: str, owner: str | None = None) -> SpecField:
        if key not in self.fields:
            self.fields[key] = SpecField(key=key, owner=owner or default_owner(key))
        return self.fields[key]

    def set(self, key: str, value: str, *, status: FieldStatus, source: FieldSource, decided_by: str,
            rationale: str = "", evidence: list[str] | None = None, owner: str | None = None) -> SpecField:
        f = self.ensure(key, owner)
        if owner:
            f.owner = owner
        f.value, f.status, f.source, f.decided_by = value, status, source, decided_by
        f.rationale = rationale or f.rationale
        if evidence is not None:
            f.evidence = list(evidence)
        return f

    def open_keys(self) -> list[str]:
        return [k for k, f in self.fields.items() if f.status == FieldStatus.UNRESOLVED]

    def decision_log(self) -> list[dict]:
        return [
            {"key": k, "value": f.value, "status": f.status.value, "source": f.source.value if f.source else None,
             "decided_by": f.decided_by, "owner": f.owner, "why": f.rationale}
            for k, f in sorted(self.fields.items())
        ]

    def render(self) -> str:
        """Compact text form for prompts."""
        lines = [f"Request: {self.request}"]
        for k, f in sorted(self.fields.items()):
            src = f.source.value if f.source else "-"
            lines.append(f"- {k} [{f.status.value}, {src}, owner={f.owner}]: {f.value or '(open)'}")
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Key list document (docs/decision_point_keys.md is generated from this)
# ---------------------------------------------------------------------------

_FAMILY_EXAMPLES = {
    "cohort.inclusion": "cohort.inclusion.adult, cohort.inclusion.heart_failure",
    "cohort.exclusion": "cohort.exclusion.in_hospital_death, cohort.exclusion.early_icu_discharge",
    "codes": "codes.heart_failure, codes.icu_stay",
    "codes.threshold": "codes.creatinine.threshold",
}
_FAMILY_SYNTAX = {
    "cohort.inclusion": "cohort.inclusion.<name>",
    "cohort.exclusion": "cohort.exclusion.<name>",
    "codes": "codes.<concept>",
    "codes.threshold": "codes.<concept>.threshold",
}


def keys_markdown() -> str:
    """The frozen decision-point key list as Markdown."""
    lines = [
        f"# Decision-point keys (TaskSpec v{SPEC_VERSION}, frozen 2026-12-03)",
        "",
        "Generated by `python -m clinforma.spec --markdown`; do not edit by hand.",
        "The same keys are used by the agents, by `must_ask.yaml`, by `hidden_spec.yaml` and by the simulated user.",
        "",
        "## Fixed keys",
        "",
        "| Key | Question it answers | Owner |",
        "|---|---|---|",
    ]
    for k in FIXED_KEYS:
        lines.append(f"| `{k}` | {KEY_DESCRIPTIONS[k]} | {FIXED_OWNERS[k]} |")
    lines += [
        "",
        "## Parametric keys",
        "",
        "`<name>` and `<concept>` are lower_snake_case (`[a-z][a-z0-9_]*`).",
        "",
        "| Key | Question it answers | Owner | Examples |",
        "|---|---|---|---|",
    ]
    for fam in ("cohort.inclusion", "cohort.exclusion", "codes", "codes.threshold"):
        _, desc, owner = PARAM_FAMILIES[fam]
        lines.append(f"| `{_FAMILY_SYNTAX[fam]}` | {desc} | {owner} | {_FAMILY_EXAMPLES[fam]} |")
    lines += [
        "",
        "## Matching rules (used when scoring questions)",
        "",
        "- A fixed key matches only itself.",
        "- A parametric key matches a hidden-spec key of the same family when the names are equal, when one is an",
        "  alias of the other (`aliases:` in `hidden_spec.yaml`), when one name contains the other (3+ characters),",
        "  or when their word sets overlap by at least half. Aliases are allowed only on parametric keys.",
        "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":  # pragma: no cover
    import sys

    if "--markdown" in sys.argv:
        print(keys_markdown(), end="")
    else:
        print("usage: python -m clinforma.spec --markdown")
