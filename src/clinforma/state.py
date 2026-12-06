"""RunState: everything one run of one system produces (brief §4.4, resumable orchestrator).

The orchestrator checkpoints it to ``results/runs/<run_id>/state.json`` after every node.
The scorer, the results table and the demo read it back.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from clinforma.agents.questions import AskedQuestion, RejectedQuestion
from clinforma.agents.schemas import SAVED_STATE, AuditPatient
from clinforma.audit import AuditReport
from clinforma.spec import TaskSpec

SYSTEMS = ("single", "fixed", "adaptive", "single-aligned")
# The single-agent systems: the proposal's baseline and the ablation arm with the multi-agent systems' general
# improvements (agents/single_aligned.py). They test their own config (no auditor) and ask through one tool loop.
SINGLE_AGENT_SYSTEMS = ("single", "single-aligned")


def is_single_agent(system: str | None) -> bool:
    return system in SINGLE_AGENT_SYSTEMS


DEFAULT_TOKEN_CAP = 600_000  # set after M7 (single agent: 94k-134k tokens per dev run); see PROGRESS.md Decisions


class Caps(BaseModel):
    """Shared by all three systems (CLAUDE.md hard rule 4)."""
    token_cap: int | None = DEFAULT_TOKEN_CAP
    max_questions: int = 4
    max_repair_rounds: int = 3
    max_tool_steps: int = 24      # tool-loop steps per agent call (single agent, specialists)


class ConfigVersion(BaseModel):
    version: int
    yaml: str
    by: str
    reason: str = ""
    demo: dict | None = None            # run_aces summary on the demo data
    audit: AuditReport | None = None    # result on the audit / self-test patients


class NodeRecord(BaseModel):
    node: str
    status: str = "done"                # done | failed | skipped
    summary: str = ""
    seconds: float = 0.0


class RunState(BaseModel):
    run_id: str
    system: str
    request: str
    task_id: str | None = None
    run_index: int = 0
    status: Literal["running", "done", "failed"] = "running"
    stopped: str | None = None          # how the run ended: finish, step_cap, audit_pass, repair_cap, budget, error
    error: str | None = None
    spec: TaskSpec
    questions: list[AskedQuestion] = Field(default_factory=list)
    rejected_questions: list[RejectedQuestion] = Field(default_factory=list)
    configs: list[ConfigVersion] = Field(default_factory=list)
    final_config: str | None = None
    pre_audit_config: str | None = None  # the config as it was when it was first audited / self-tested
    audit_patients: list[AuditPatient] = Field(default_factory=list)
    audit_reports: list[AuditReport] = Field(default_factory=list)
    repair_rounds: int = 0
    triage: dict | None = None
    nodes: list[NodeRecord] = Field(default_factory=list)
    usage: dict = Field(default_factory=dict)
    meta: dict = Field(default_factory=dict)
    seconds: float = 0.0

    def add_config(self, yaml_text: str, by: str, reason: str = "", demo: dict | None = None) -> ConfigVersion:
        cv = ConfigVersion(version=len(self.configs) + 1, yaml=yaml_text, by=by, reason=reason, demo=demo)
        self.configs.append(cv)
        return cv

    def save(self, run_dir: str | Path) -> Path:
        p = Path(run_dir) / "state.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(self.model_dump_json(indent=1))
        tmp.replace(p)
        return p

    @classmethod
    def load(cls, path: str | Path) -> "RunState":
        p = Path(path)
        if p.is_dir():
            p = p / "state.json"
        return cls.model_validate(json.loads(p.read_text()), context={SAVED_STATE: True})
