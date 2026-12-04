"""Score one run against its task folder (brief §5.4).

Whole-task correctness: the final config's rows equal the reference config's rows on the full
demo data AND equal the expected rows on every hidden patient. Plus runs-but-wrong / failed,
clarification recall and precision (keys matched with ``spec.match_key``), audit quality
(a: the reference config on the system's own audit patients; b: repaired; c: regressed),
row-level Jaccard against the reference on the demo data, and cost.

``Score.details`` holds per-patient diffs on the hidden patients. Batch runs on held-out tasks
must print only aggregate numbers (CLAUDE.md hard rule 2).
"""

from __future__ import annotations

import tempfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from clinforma.audit import run_audit
from clinforma.eval.check_task import TaskFolder
from clinforma.eval.compare import compare_rows, jaccard, per_patient_diffs, row_counter
from clinforma.eval.decisions import answers_must_ask, received_must_ask
from clinforma.paths import demo_data_path
from clinforma.spec import match_key
from clinforma.state import RunState
from clinforma.tools.aces_runner import AcesError, run_aces_df
from clinforma.tools.client import ToolClient
from clinforma.tools.timelines import build_timeline


@dataclass
class TaskEval:
    task: TaskFolder
    ref_demo: Counter
    hidden_path: str
    expected: Counter
    _cache: dict = field(default_factory=dict)


_PREPARED: dict[str, TaskEval] = {}


def prepare(task: TaskFolder) -> TaskEval:
    """Reference rows on the demo data and the hidden patients' parquet file (cached per process)."""
    key = f"{task.path.resolve()}::{hash(task.reference_yaml)}"
    if key in _PREPARED:
        return _PREPARED[key]
    ref = row_counter(run_aces_df(task.reference_yaml, demo_data_path()))
    out = str(Path(tempfile.mkdtemp(prefix="clinforma_hidden_")) / "hidden.parquet")
    res = build_timeline([p.as_timeline_input() for p in task.timelines.patients], out)
    if not res["ok"]:
        raise ValueError(f"{task.task_id}: hidden patients do not build: {res['errors'] or res['unknown_codes']}")
    expected = Counter((p.subject_id, e.prediction_time, e.label) for p in task.timelines.patients for e in p.expected)
    te = TaskEval(task, ref, res["path"], expected)
    _PREPARED[key] = te
    return te


class ConfigEval(BaseModel):
    runs: bool
    error: str | None = None
    demo_equal: bool | None = None
    hidden_equal: bool | None = None
    jaccard: float | None = None
    demo_rows: int | None = None
    demo_positive: int | None = None
    hidden_failed: int | None = None
    hidden_diffs: dict[int, str] = Field(default_factory=dict)

    @property
    def correct(self) -> bool:
        return bool(self.runs and self.demo_equal and self.hidden_equal)


def evaluate_config(te: TaskEval, config_yaml: str | None) -> ConfigEval:
    if not config_yaml or not config_yaml.strip():
        return ConfigEval(runs=False, error="no config")
    ck = hash(config_yaml)
    if ck in te._cache:
        return te._cache[ck]
    try:
        demo = run_aces_df(config_yaml, demo_data_path())
        hidden = run_aces_df(config_yaml, te.hidden_path)
    except AcesError as e:
        out = ConfigEval(runs=False, error=str(e)[:500])
    except Exception as e:  # anything else is also a failed config
        out = ConfigEval(runs=False, error=f"{type(e).__name__}: {e}"[:500])
    else:
        dc = row_counter(demo)
        diffs = per_patient_diffs(hidden, te.task.timelines)
        stray = {k: n for k, n in row_counter(hidden).items()
                 if k[0] not in {p.subject_id for p in te.task.timelines.patients}}
        out = ConfigEval(
            runs=True,
            demo_equal=compare_rows(dc, te.ref_demo).equal,
            hidden_equal=not diffs and not stray,
            jaccard=round(jaccard(dc, te.ref_demo), 4),
            demo_rows=sum(dc.values()),
            demo_positive=sum(n for (_, _, lab), n in dc.items() if lab),
            hidden_failed=len(diffs),
            hidden_diffs={sid: d.summary() for sid, d in diffs.items()},
        )
    te._cache[ck] = out
    return out


class Score(BaseModel):
    task_id: str
    system: str
    run_id: str
    run_index: int = 0
    status: Literal["correct", "runs_but_wrong", "failed"]
    correct: bool
    runs: bool
    demo_equal: bool | None = None
    hidden_equal: bool | None = None
    jaccard: float | None = None
    demo_rows: int | None = None
    demo_positive: int | None = None
    ref_rows: int = 0
    ref_positive: int = 0
    hidden_failed: int | None = None
    error: str | None = None
    # clarification
    must_ask: list[str] = Field(default_factory=list)
    asked: list[str] = Field(default_factory=list)
    asked_matched: dict[str, str | None] = Field(default_factory=dict)
    n_questions: int = 0
    n_rejected: int = 0
    recall: float | None = None
    precision: float | None = None
    # audit quality
    audit_n: int | None = None
    audit_agree: float | None = None
    pre_audit_correct: bool | None = None
    repaired: bool | None = None
    regressed: bool | None = None
    repair_rounds: int = 0
    # cost
    tokens_in: int = 0
    tokens_out: int = 0
    tokens: int = 0
    calls: int = 0
    usd_list: float = 0.0
    usd_billed: float = 0.0
    seconds: float = 0.0
    llm_seconds: float = 0.0
    stopped: str | None = None
    # per-patient diffs on hidden patients: never print these for held-out tasks
    details: dict = Field(default_factory=dict)


def clarification(task: TaskFolder, asked: list[str]) -> tuple[dict[str, str | None], float | None, float | None]:
    """Matched hidden key per asked key, recall and precision.

    A must-ask decision counts as asked when a question matched a hidden-spec key whose note carries that
    decision's note sentence: the key itself, or another key under which the author filed the same sentence
    (``eval/decisions.py``). A question counts as needed when the answer it received carries a must-ask
    decision. With one key per decision this is the brief's definition (§5.4).
    """
    hidden = task.hidden_spec
    matched = {k: match_key(k, hidden.aliases()) for k in asked}
    must = [m.key for m in task.must_ask]
    recall = (len(received_must_ask(hidden, must, list(matched.values()))) / len(must)) if must else None
    precision = (sum(1 for k in asked if answers_must_ask(hidden, must, matched[k])) / len(asked)) if asked else None
    return matched, recall, precision


def score_run(task: TaskFolder, state: RunState) -> Score:
    te = prepare(task)
    fin = evaluate_config(te, state.final_config)
    status = "correct" if fin.correct else ("runs_but_wrong" if fin.runs else "failed")
    asked = [q.draft.key for q in state.questions]
    matched, recall, precision = clarification(task, asked)

    audit_n = audit_agree = pre_ok = repaired = regressed = None
    if state.audit_patients:
        with ToolClient("local") as tc:
            rep = run_audit(task.reference_yaml, state.audit_patients, tc)
        audit_n = rep.n_patients
        audit_agree = round(rep.n_passed / rep.n_patients, 4) if rep.ok and rep.n_patients else (0.0 if audit_n else None)
    if state.pre_audit_config is not None:
        pre_ok = evaluate_config(te, state.pre_audit_config).correct
        repaired = (not pre_ok) and fin.correct
        regressed = pre_ok and not fin.correct

    tot = (state.usage or {}).get("total", {})
    return Score(
        task_id=task.task_id, system=state.system, run_id=state.run_id, run_index=state.run_index,
        status=status, correct=fin.correct, runs=fin.runs, demo_equal=fin.demo_equal, hidden_equal=fin.hidden_equal,
        jaccard=fin.jaccard, demo_rows=fin.demo_rows, demo_positive=fin.demo_positive,
        ref_rows=sum(te.ref_demo.values()), ref_positive=sum(n for (_, _, lab), n in te.ref_demo.items() if lab),
        hidden_failed=fin.hidden_failed, error=fin.error or state.error,
        must_ask=[m.key for m in task.must_ask], asked=asked, asked_matched=matched,
        n_questions=len(asked), n_rejected=len(state.rejected_questions), recall=recall, precision=precision,
        audit_n=audit_n, audit_agree=audit_agree, pre_audit_correct=pre_ok, repaired=repaired, regressed=regressed,
        repair_rounds=state.repair_rounds,
        tokens_in=tot.get("input_tokens", 0), tokens_out=tot.get("output_tokens", 0), tokens=tot.get("tokens", 0),
        calls=tot.get("calls", 0), usd_list=tot.get("usd_list", 0.0), usd_billed=tot.get("usd_billed", 0.0),
        seconds=round(state.seconds, 2), llm_seconds=round(tot.get("seconds", 0.0), 2), stopped=state.stopped,
        details={"hidden_diffs": {str(k): v for k, v in fin.hidden_diffs.items()}},
    )
