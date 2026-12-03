"""Structured objects that agents return (brief §4.3: agents exchange pydantic objects).

Times are strings 'YYYY-MM-DD HH:MM' in agent output; validators reject anything else, so the
LLM wrapper's validation retry shows the model what to fix.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from clinforma.spec import parse_dt, parse_key

Outcome = Literal["positive", "negative", "excluded"]
Source = Literal["request", "user", "default", "agent"]


def _check_time(v: str | None, allow_null: bool) -> str | None:
    if v is None or v == "":
        if allow_null:
            return None
        raise ValueError("time is required ('YYYY-MM-DD HH:MM')")
    parse_dt(v)
    return str(v).strip()


class TimelineEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    time: str | None = Field(description="'YYYY-MM-DD HH:MM'; null only for static codes such as GENDER//F")
    code: str = Field(description="An exact code from the demo vocabulary (check with lookup_codes)")
    value: float | None = Field(default=None, description="Numeric value for lab results and vitals, else null")

    @field_validator("time", mode="before")
    @classmethod
    def _time(cls, v):
        return _check_time(v, allow_null=True)


class ExamplePatient(BaseModel):
    """A small synthetic timeline used to make a question concrete."""
    model_config = ConfigDict(extra="forbid")
    note: str = Field(description="One sentence describing the situation")
    events: list[TimelineEvent] = Field(min_length=1)


class ExpectedLabel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prediction_time: str = Field(description="'YYYY-MM-DD HH:MM': the prediction time the config should produce")
    label: bool

    @field_validator("prediction_time", mode="before")
    @classmethod
    def _time(cls, v):
        return _check_time(v, allow_null=False)


class AuditPatient(BaseModel):
    """A synthetic test patient with the rows the config must produce for it."""
    model_config = ConfigDict(extra="forbid")
    probes: list[str] = Field(default_factory=list, description="Decision-point keys this patient tests")
    note: str = Field(description="One sentence: the situation, and why the expected rows follow from the spec")
    events: list[TimelineEvent] = Field(min_length=1)
    expected: list[ExpectedLabel] = Field(
        description="One row per prediction time the config must produce for this patient; [] = excluded from the cohort")

    @field_validator("probes")
    @classmethod
    def _probes(cls, v: list[str]) -> list[str]:
        for k in v:
            parse_key(k)
        return v

    @field_validator("expected")
    @classmethod
    def _unique(cls, v: list[ExpectedLabel]) -> list[ExpectedLabel]:
        times = [parse_dt(r.prediction_time) for r in v]
        if len(times) != len(set(times)):
            raise ValueError("expected rows must have distinct prediction times")
        return v


class QuestionDraft(BaseModel):
    """ask_user input (brief §4.3 rule 4). Code rejects it unless the two outcomes differ."""
    model_config = ConfigDict(extra="forbid")
    key: str = Field(description="The decision-point key the question settles")
    question: str = Field(description="The question, in plain language a clinician understands")
    alternatives: list[str] = Field(min_length=2, max_length=2, description="Exactly two alternatives")
    patient: ExamplePatient = Field(description="A concrete synthetic patient whose outcome depends on the answer")
    outcomes: list[Outcome] = Field(min_length=2, max_length=2,
                                    description="The patient's outcome under alternative 1 and under alternative 2 (must differ)")

    @field_validator("key")
    @classmethod
    def _key(cls, v: str) -> str:
        parse_key(v)
        return v


class FieldValue(BaseModel):
    """One decision in the spec."""
    model_config = ConfigDict(extra="forbid")
    key: str = Field(description="Decision-point key")
    value: str = Field(description="The decision in plain language, precise enough to implement: codes or regexes, "
                                   "durations, anchors, and whether each bound is inclusive")
    source: Source = Field(description="request: stated in the request; user: answered by the user; "
                                       "default: the usual definition, chosen without asking; agent: chosen from evidence")
    rationale: str = Field(default="", description="One sentence: why")
    evidence: list[str] = Field(default_factory=list, description="Codes or lookup results that support the value")

    @field_validator("key")
    @classmethod
    def _key(cls, v: str) -> str:
        parse_key(v)
        return v


class SingleAgentFinal(BaseModel):
    """What the single agent returns when it finishes."""
    model_config = ConfigDict(extra="forbid")
    spec: list[FieldValue] = Field(description="One entry per decision point that matters for this task")
    config_yaml: str = Field(description="The final ACES task config (YAML)")
    summary: str = Field(description="Two or three sentences: the cohort, prediction time and label")
