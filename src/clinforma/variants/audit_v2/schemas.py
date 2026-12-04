"""What the irregular-record wave's auditor returns (variant-local; agents/schemas.py is not touched).

Times use the same check as ExpectedLabel ('YYYY-MM-DD HH:MM'). A patient states only whether samples exist at
given prediction times; labels are not stated.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from clinforma.agents.schemas import TimelineEvent, _check_time
from clinforma.spec import parse_dt, parse_key

Rule = Literal["A", "B", "C"]
Record = Literal["death_without_discharge", "admitted_again_while_open", "admitted_at_discharge_minute",
                 "second_discharge"]
StayKind = Literal["hospital", "icu"]


class RuleUse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rule: Rule
    applies: bool = Field(description="Whether the rule applies to this spec")
    reason: str = Field(description="One line: why")


class RecordPatient(BaseModel):
    """A synthetic patient with one irregular stay record, and what its rule decides."""
    model_config = ConfigDict(extra="forbid")
    rule: Rule = Field(description="The record rule this patient tests")
    record: Record = Field(description="The irregular record")
    stay: StayKind = Field(description="The kind of stay the record is on")
    probes: list[str] = Field(description="Decision-point keys this patient tests")
    note: str = Field(description="One sentence: the situation")
    events: list[TimelineEvent] = Field(min_length=1)
    sample_at: list[str] = Field(default_factory=list,
                                 description="Prediction times ('YYYY-MM-DD HH:MM') where a sample must exist")
    no_sample_at: list[str] = Field(default_factory=list,
                                    description="Prediction times ('YYYY-MM-DD HH:MM') where no sample may exist")
    no_samples: bool = Field(default=False, description="True when the patient must give no sample at all")

    @field_validator("probes")
    @classmethod
    def _probes(cls, v: list[str]) -> list[str]:
        for k in v:
            parse_key(k)
        return v

    @field_validator("sample_at", "no_sample_at", mode="before")
    @classmethod
    def _times(cls, v):
        if not isinstance(v, list):
            return v
        out = [_check_time(t, allow_null=False) for t in v]
        parsed = [parse_dt(t) for t in out]
        if len(parsed) != len(set(parsed)):
            raise ValueError("times must be distinct")
        return out

    @model_validator(mode="after")
    def _statements(self) -> "RecordPatient":
        if {parse_dt(t) for t in self.sample_at} & {parse_dt(t) for t in self.no_sample_at}:
            raise ValueError("sample_at and no_sample_at must not share a time")
        if self.no_samples and (self.sample_at or self.no_sample_at):
            raise ValueError("no_samples needs sample_at and no_sample_at to be empty")
        if not (self.no_samples or self.sample_at or self.no_sample_at):
            raise ValueError("state sample_at, no_sample_at or no_samples")
        return self


class RecordAuditOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rules: list[RuleUse] = Field(description="One entry for each of A, B and C")
    patients: list[RecordPatient] = Field(max_length=8, description="Patients for the rules that apply")


class WaveVerdict(BaseModel):
    model_config = ConfigDict(extra="forbid")
    patient: int = Field(description="Index (#) of the failing patient")
    verdict: Literal["config_bug", "drop"]
    key: str = Field(description="The decision-point key at fault")
    reason: str = Field(description="One sentence")

    @field_validator("key")
    @classmethod
    def _key(cls, v: str) -> str:
        parse_key(v)
        return v


class WaveReviewOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    verdicts: list[WaveVerdict] = Field(description="One verdict per failing patient")
