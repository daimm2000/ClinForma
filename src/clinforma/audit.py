"""Code side of the audit: run a config on synthetic test patients and compare rows.

Used by the auditor (multi-agent systems), by the single agent's ``test_config`` tool and by
the scorer (audit quality: the reference config on the auditor's own patients). Tools are
reached through a ``ToolClient`` (MCP by default), like every other tool call of the systems.
"""

from __future__ import annotations

import tempfile
from collections import Counter
from pathlib import Path

from pydantic import BaseModel, Field

from clinforma.agents.schemas import AuditPatient
from clinforma.eval.compare import compare_rows
from clinforma.spec import parse_dt
from clinforma.tools.client import ToolClient

AUDIT_ID_BASE = 9_800_001  # audit / self-test patients; task authors use 9,0NN,NNN


class PatientResult(BaseModel):
    index: int
    subject_id: int
    probes: list[str] = Field(default_factory=list)
    note: str = ""
    passed: bool
    expected: list[tuple[str, bool]] = Field(default_factory=list)
    actual: list[tuple[str, bool]] = Field(default_factory=list)
    diff: str = ""


class AuditReport(BaseModel):
    ok: bool                                  # the patients were valid and the config ran on them
    error: str | None = None
    n_patients: int = 0
    n_passed: int = 0
    results: list[PatientResult] = Field(default_factory=list)

    @property
    def all_passed(self) -> bool:
        return self.ok and self.n_patients > 0 and self.n_passed == self.n_patients

    def failures(self) -> list[PatientResult]:
        return [r for r in self.results if not r.passed]

    def summary(self) -> str:
        if not self.ok:
            return f"audit could not run: {self.error}"
        lines = [f"{self.n_passed}/{self.n_patients} patients pass"]
        for r in self.results:
            if not r.passed:
                lines.append(f"- patient #{r.index} ({', '.join(r.probes) or 'no probes'}; {r.note}): {r.diff}")
        return "\n".join(lines)


def _fmt(t) -> str:
    return parse_dt(t).strftime("%Y-%m-%d %H:%M")


def to_timeline_input(patients: list[AuditPatient], base_id: int = AUDIT_ID_BASE) -> list[dict]:
    return [{"subject_id": base_id + i, "events": [e.model_dump() for e in p.events]} for i, p in enumerate(patients)]


def build_patients(patients: list[AuditPatient], tools: ToolClient, base_id: int = AUDIT_ID_BASE) -> tuple[str | None, str | None]:
    """Write the patients to a MEDS parquet file. Returns (path, error)."""
    if not patients:
        return None, "no patients"
    out = str(Path(tempfile.mkdtemp(prefix="clinforma_audit_")) / "patients.parquet")
    res = tools.call("build_timeline", {"patients": to_timeline_input(patients, base_id), "out_path": out})
    if not isinstance(res, dict) or not res.get("ok"):
        problems = []
        if isinstance(res, dict):
            problems += res.get("errors") or []
            if res.get("unknown_codes"):
                problems.append("codes not in the demo vocabulary: " + ", ".join(res["unknown_codes"])
                                + " (use exact codes from lookup_codes)")
            if res.get("error"):
                problems.append(str(res["error"]))
        return None, "; ".join(problems) or f"build_timeline failed: {res}"
    return res["path"], None


def run_audit(config_yaml: str, patients: list[AuditPatient], tools: ToolClient, base_id: int = AUDIT_ID_BASE) -> AuditReport:
    """Run ``config_yaml`` on the patients and compare with each patient's expected rows."""
    path, err = build_patients(patients, tools, base_id)
    if err:
        return AuditReport(ok=False, error=f"test patients are invalid: {err}", n_patients=len(patients))
    res = tools.call("run_aces", {"config_yaml": config_yaml, "dataset": path, "max_rows": 100000})
    if not isinstance(res, dict) or not res.get("ok"):
        msg = res.get("error") if isinstance(res, dict) else str(res)
        return AuditReport(ok=False, error=f"config failed on the test patients: {msg}", n_patients=len(patients))
    actual = Counter((int(r["subject_id"]), parse_dt(r["prediction_time"]), bool(r["label"])) for r in res["rows"])
    results = []
    for i, p in enumerate(patients):
        sid = base_id + i
        exp = Counter((sid, parse_dt(e.prediction_time), e.label) for e in p.expected)
        mine = Counter({k: n for k, n in actual.items() if k[0] == sid})
        d = compare_rows(mine, exp)
        results.append(PatientResult(
            index=i, subject_id=sid, probes=p.probes, note=p.note, passed=d.equal,
            expected=[(_fmt(e.prediction_time), e.label) for e in p.expected],
            actual=sorted((t.strftime("%Y-%m-%d %H:%M"), lab) for (_, t, lab), n in mine.items() for _ in range(n)),
            diff="" if d.equal else _describe(d, mine, exp),
        ))
    return AuditReport(ok=True, n_patients=len(patients), n_passed=sum(r.passed for r in results), results=results)


def _describe(d, mine: Counter, exp: Counter) -> str:
    def rows(c: Counter) -> str:
        if not c:
            return "no rows (excluded)"
        return ", ".join(f"{t:%Y-%m-%d %H:%M}={'positive' if lab else 'negative'}"
                         for (_, t, lab), n in sorted(c.items()) for _ in range(n))
    return f"expected {rows(exp)}; got {rows(mine)}"
