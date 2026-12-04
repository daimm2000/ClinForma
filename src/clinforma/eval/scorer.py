"""Score one run against its task folder (brief §5.4).

Whole-task correctness: the final config's rows equal the reference config's rows on the full
demo data AND equal the expected rows on every hidden patient. Plus runs-but-wrong / failed,
clarification recall and precision (keys matched with ``spec.match_key``), audit quality
(a: the reference config on the system's own audit patients; b: repaired; c: regressed),
row-level Jaccard against the reference on the demo data, and cost.

A score row also records what is needed to check the claims made about a batch from its rows alone:

- why the run itself stopped (``run_error``), apart from why its config failed (``error``);
- whether the run was audited at all, and how its config stood before the audit (``audited``,
  ``pre_audit_status``): a run that was never audited returns its pre-audit config, so it is neither
  repaired nor regressed; an audited run whose first audited config was not saved counts as failed before the
  audit (plan §3);
- how its questions were credited (``asked_received``, ``recall_one_key``, ``n_carrier_credits``,
  ``n_unmatched``). A must-ask decision counts as received when an answer the run logged contains the decision's
  sentence (plan §3), so a run whose user withheld every answer has recall 0;
- the tokens per role, and what the run's trace says about the response cache (``calls_cached*``,
  ``tokens_replayed_within_run``, ``tokens_spent``): a prompt repeated inside a run is answered from the cache
  and metered again, although nothing was spent on it.

``exclude_demo_subjects`` gives a sensitivity variant of the metric: the named demo subjects are left out of
both the reference's and the config's demo rows before they are compared (``same_minute_subjects`` names the
subjects of one known artifact). The default leaves nobody out; that strict metric is the primary one.

``Score.details`` holds per-patient diffs on the hidden patients. Batch runs on held-out tasks
must print only aggregate numbers (CLAUDE.md hard rule 2).
"""

from __future__ import annotations

import hashlib
import json
import tempfile
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import polars as pl
from pydantic import BaseModel, Field

from clinforma.agents.questions import NO_PREFERENCE
from clinforma.audit import run_audit
from clinforma.eval.check_task import TaskFolder
from clinforma.eval.compare import compare_rows, jaccard, per_patient_diffs, row_counter
from clinforma.eval.decisions import answers_must_ask, carries
from clinforma.paths import demo_data_path, runs_dir
from clinforma.spec import match_key
from clinforma.state import RunState
from clinforma.tools.aces_runner import AcesError, run_aces_df
from clinforma.tools.client import ToolClient
from clinforma.tools.timelines import build_timeline

Status = Literal["correct", "runs_but_wrong", "failed"]

# The systems meter a specialist's model calls under this prefix plus its profile name (agents/profiles.py).
SPECIALIST_ROLE = "specialist:"

# The end of a stay and the start of a stay of the same kind: the event pairs of finding CV1.
SAME_MINUTE_PAIRS = (("HOSPITAL_DISCHARGE//", "HOSPITAL_ADMISSION//"), ("ICU_DISCHARGE//", "ICU_ADMISSION//"))


@dataclass
class TaskEval:
    task: TaskFolder
    ref_demo: Counter
    hidden_path: str
    expected: Counter
    excluded: frozenset[int] = frozenset()   # demo subjects left out of the reference's and of every config's demo rows
    _cache: dict = field(default_factory=dict)


_PREPARED: dict[str, TaskEval] = {}


def _subjects(ids: Iterable[int] | None) -> frozenset[int]:
    return frozenset(int(i) for i in ids or ())


def without_subjects(rows: Counter, excluded: frozenset[int]) -> Counter:
    """``rows`` without the rows of the given subjects."""
    if not excluded:
        return rows
    return Counter({k: n for k, n in rows.items() if k[0] not in excluded})


def same_minute_subjects(data_path: str | Path | None = None) -> set[int]:
    """Subjects with a hospital discharge and a hospital admission at the same minute, or an ICU discharge and an
    ICU admission at the same minute (default: the demo data, where public subject 10002930 is the only one).

    ACES merges events that share a timestamp. For such a transfer an admission-triggered config and a
    discharge-triggered config of the same task then emit different rows, so a correct run can be scored wrong
    only because its structure differs from the reference's (finding CV1). The artifact tests no decision point,
    so the sensitivity variant leaves these subjects out of both row sets (``exclude_demo_subjects``).

    Times are compared after truncation to the minute, which is the pre-registered wording. ACES itself merges
    only identical timestamps; on the demo data both readings give the same subject.
    """
    events = pl.read_parquet(Path(data_path) if data_path else demo_data_path(), columns=["subject_id", "time", "code"])
    events = events.filter(pl.col("time").is_not_null()).with_columns(pl.col("time").dt.truncate("1m"))

    def minutes(prefix: str) -> pl.DataFrame:
        return events.filter(pl.col("code").str.starts_with(prefix)).select("subject_id", "time").unique()

    out: set[int] = set()
    for leave, enter in SAME_MINUTE_PAIRS:
        out |= set(minutes(leave).join(minutes(enter), on=["subject_id", "time"])["subject_id"].to_list())
    return out


def prepare(task: TaskFolder, exclude_demo_subjects: Iterable[int] | None = None) -> TaskEval:
    """Reference rows on the demo data and the hidden patients' parquet file (cached per process).

    ``exclude_demo_subjects`` prepares a sensitivity variant: those subjects' rows are left out of the
    reference's demo rows, and ``evaluate_config`` leaves them out of every config's demo rows too. Each set of
    subjects is cached apart, so the strict metric and a variant can be scored in one process.
    """
    excluded = _subjects(exclude_demo_subjects)
    key = f"{task.path.resolve()}::{hash(task.reference_yaml)}"
    if excluded:
        key += "::without " + ",".join(str(s) for s in sorted(excluded))
    if key in _PREPARED:
        return _PREPARED[key]
    if excluded:  # the strict entry already holds the reference's rows and the hidden patients' file
        strict = prepare(task)
        te = TaskEval(task, without_subjects(strict.ref_demo, excluded), strict.hidden_path, strict.expected, excluded)
    else:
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

    @property
    def status(self) -> Status:
        return "correct" if self.correct else ("runs_but_wrong" if self.runs else "failed")


def evaluate_config(te: TaskEval, config_yaml: str | None,
                    exclude_demo_subjects: Iterable[int] | None = None) -> ConfigEval:
    """Run a config on the demo data and on the hidden patients; compare its rows with the reference's and the
    expected ones.

    The demo comparison leaves out the subjects ``te`` was prepared without. Passing ``exclude_demo_subjects``
    scores under that set instead, whatever ``te`` was prepared with (an empty set is the strict metric): the
    reference rows then come from ``prepare`` with the same set, so both row sets always lose the same subjects.
    """
    if exclude_demo_subjects is not None and _subjects(exclude_demo_subjects) != te.excluded:
        te = prepare(te.task, exclude_demo_subjects)
    if not config_yaml or not config_yaml.strip():
        return ConfigEval(runs=False, error="no config")
    ck = hash(config_yaml)  # one TaskEval holds one set of excluded subjects, so its cache is that variant's alone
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
        dc = without_subjects(row_counter(demo), te.excluded)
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
    """One scored run. Every field added after the first batches has a default, so rows written before it
    existed still validate; ``None`` then means "not recorded", never zero."""

    task_id: str
    system: str
    run_id: str
    run_index: int = 0
    status: Status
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
    error: str | None = None                # why the final config failed, else why the run stopped
    run_error: str | None = None            # why the run itself stopped (the state's error), whatever the config did
    demo_subjects_excluded: int = 0         # demo subjects left out of both row sets (0: the strict metric)
    # clarification
    must_ask: list[str] = Field(default_factory=list)
    asked: list[str] = Field(default_factory=list)
    asked_matched: dict[str, str | None] = Field(default_factory=dict)
    n_questions: int = 0
    n_rejected: int = 0
    recall: float | None = None
    precision: float | None = None
    n_unmatched: int | None = None          # questions whose key matched no hidden-spec key ("No preference")
    asked_received: list[str] | None = None  # the must-ask keys whose sentence an answer contained (``recall``)
    recall_one_key: float | None = None     # share of must-ask keys received through a question under the key itself
    n_carrier_credits: int | None = None    # must-ask keys received only through another key with the same sentence
    # audit quality
    audit_n: int | None = None
    audit_agree: float | None = None        # None when the reference could not run on the audit patients
    pre_audit_correct: bool | None = None
    repaired: bool | None = None
    regressed: bool | None = None
    repair_rounds: int = 0
    audited: bool | None = None             # False: no audit or self-test ran, so the final config is the pre-audit one
    pre_audit_status: Status | None = None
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
    tokens_by_role: dict[str, int] | None = None
    n_specialists: int | None = None        # specialist profiles that made at least one model call
    # the response cache, from the run's trace (all None when the trace is missing)
    calls_cached: int | None = None                 # calls answered from the cache
    calls_cached_within_run: int | None = None      # ... with a reply this same run had already received
    calls_cached_cross_run: int | None = None       # ... with a reply written by an earlier process
    tokens_replayed_within_run: int | None = None   # tokens the within-run replays added to ``tokens``
    tokens_spent: int | None = None                 # ``tokens`` without them
    llm_retries: int | None = None                  # transient backend failures the client waited out and retried
    # per-patient diffs on hidden patients: never print these for held-out tasks
    details: dict = Field(default_factory=dict)


def informative_answers(task: TaskFolder, asked: list[str]) -> list[str]:
    """The answers the simulated user with the task's hidden spec gives to questions under these keys
    (``eval/simulated_user.py``): the note of the matched hidden-spec key, else "No preference"."""
    hidden = task.hidden_spec
    out = []
    for k in asked:
        m = match_key(k, hidden.aliases())
        out.append(hidden.fields[m].note if m else NO_PREFERENCE)
    return out


def received_in_answers(task: TaskFolder, answers: list[str]) -> list[str]:
    """The must-ask keys whose sentence (the key's note in the hidden spec) one of the answers contains, in
    ``must_ask`` order (plan §3: received is read from the logged answers)."""
    hidden = task.hidden_spec
    return [m.key for m in task.must_ask
            if m.key in hidden.fields and any(carries(a, hidden.fields[m.key].note) for a in answers)]


def _answers(task: TaskFolder, asked: list[str], answers: list[str] | None) -> list[str]:
    if answers is None:
        return informative_answers(task, asked)
    if len(answers) != len(asked):
        raise ValueError(f"{len(asked)} questions but {len(answers)} answers")
    return list(answers)


def clarification(task: TaskFolder, asked: list[str], answers: list[str] | None = None
                  ) -> tuple[dict[str, str | None], float | None, float | None]:
    """Matched hidden key per asked key, recall and precision.

    ``answers`` are the answers the run received, one per question in ``asked`` (``AskedQuestion.answer``).
    A must-ask decision counts as received when one of them contains the decision's sentence (its note in the
    hidden spec), whichever key the question was filed under (plan §3). A run whose user withheld the answers
    therefore has recall 0. Without ``answers`` the questions are taken as answered by the simulated user with
    the task's hidden spec, which gives the key-based rule: a question under a key that carries the sentence
    (``eval/decisions.py``) receives it.

    Precision stays a property of the questions (brief §5.4): a question counts as needed when its key matched
    a hidden-spec key whose note carries a must-ask decision, whatever answer it got.
    """
    hidden = task.hidden_spec
    matched = {k: match_key(k, hidden.aliases()) for k in asked}
    must = [m.key for m in task.must_ask]
    received = received_in_answers(task, _answers(task, asked, answers))
    recall = len(received) / len(must) if must else None
    precision = (sum(1 for k in asked if answers_must_ask(hidden, must, matched[k])) / len(asked)) if asked else None
    return matched, recall, precision


def question_credit(task: TaskFolder, asked: list[str], matched: dict[str, str | None],
                    answers: list[str] | None = None) -> dict:
    """How the questions were credited, as Score fields.

    ``asked_received`` lists the must-ask keys behind ``recall``: those whose sentence an answer contains.
    ``recall_one_key`` counts a must-ask key only when a question whose key matched that key itself received
    its sentence; ``n_carrier_credits`` counts the keys received only through another key that carries the
    sentence. ``n_unmatched`` counts the questions whose key matched nothing in the hidden spec: the simulated
    user answered those with "No preference", whatever they were about. ``answers`` as in ``clarification``.
    """
    must = [m.key for m in task.must_ask]
    answers = _answers(task, asked, answers)
    received = received_in_answers(task, answers)
    hidden = task.hidden_spec
    exact = [k for k in must if k in hidden.fields and any(
        matched.get(q) == k and carries(a, hidden.fields[k].note) for q, a in zip(asked, answers))]
    return {
        "n_unmatched": sum(1 for k in asked if matched.get(k) is None),
        "asked_received": received,
        "recall_one_key": len(exact) / len(must) if must else None,
        "n_carrier_credits": len(set(received) - set(exact)),
    }


def first_audited_config(state: RunState) -> str | None:
    """The config as it stood when it was first audited or self-tested; None when the state names none.

    The systems record it (``pre_audit_config``) at the first audit round that could run. When every round
    failed to run it stays unset; the config first handed to the audit is then the first entry of ``configs``
    that carries an audit report (finding M3).
    """
    if state.pre_audit_config is not None:
        return state.pre_audit_config
    return next((c.yaml for c in state.configs if c.audit is not None), None)


def role_tokens(usage: dict) -> dict[str, int]:
    """Tokens per role from the run's meter (``state.usage["by_role"]``), which counts the main model only."""
    by_role = (usage or {}).get("by_role") or {}
    return {role: int(u.get("tokens") or 0) for role, u in by_role.items() if isinstance(u, dict)}


def n_specialists(usage: dict) -> int:
    """How many specialist profiles made at least one model call in the run."""
    by_role = (usage or {}).get("by_role") or {}
    return sum(1 for role, u in by_role.items()
               if role.startswith(SPECIALIST_ROLE) and isinstance(u, dict) and (u.get("calls") or 0) > 0)


def trace_file(state: RunState) -> Path | None:
    """The run's ``trace.jsonl``: in the folder the run wrote to (``meta["run_dir"]``), else in
    ``runs_dir()/<run_id>``, which covers a results folder that was moved after the run. None when neither has one."""
    folders = [Path(d) for d in [state.meta.get("run_dir")] if d and isinstance(d, str)] + [runs_dir() / state.run_id]
    return next((f / "trace.jsonl" for f in folders if (f / "trace.jsonl").is_file()), None)


@dataclass(frozen=True)
class CacheUse:
    """What a run's trace says about the response cache (finding M8)."""

    calls_cached: int = 0                # llm_call records answered from the cache
    calls_cached_within_run: int = 0     # ... whose request an earlier llm_call of the same trace had already made
    tokens_replayed_within_run: int = 0  # tokens those replays added to the run's totals a second time
    llm_retries: int = 0                 # llm_retry records: transient failures the client waited out

    @property
    def calls_cached_cross_run(self) -> int:
        """Cached calls whose reply an earlier process wrote: another run, or an earlier attempt of this one."""
        return self.calls_cached - self.calls_cached_within_run


def _request_id(rec: dict) -> str:
    """What makes two llm_call records the same request: the cache key the client logs with every call.

    A record without one gets an identity from the fields that vary inside a run (the system prompt's hash,
    the schema name and the prompt); the rest of the cache key (provider, model, effort, run index, system) is
    the same for every call of a run.
    """
    if rec.get("cache_key"):
        return str(rec["cache_key"])
    parts = json.dumps([rec.get("system_sha"), rec.get("schema"), rec.get("prompt")], default=str)
    return "derived:" + hashlib.sha256(parts.encode("utf-8")).hexdigest()[:16]


def cache_use(trace: str | Path | None) -> CacheUse | None:
    """Count the cached calls of one run from its trace; None when there is no trace to read.

    A cached reply keeps its original usage and is metered like a live call, so the run's token total cannot
    show it. A cached call is a replay within the run when an earlier llm_call of the same trace made the same
    request: the reply was bought once and counted twice (the fixed workflow's later repair rounds, the
    auditor's fallback). Any other cached call was answered with a reply an earlier process wrote.

    The run is scored inside its own process, so nothing here may raise: a line that is not JSON (a write cut
    off by a crash) or a record of an unexpected shape is skipped.
    """
    if trace is None:
        return None
    try:
        lines = Path(trace).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    seen: set[str] = set()
    cached = within = replayed = retries = 0
    for line in lines:
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        kind = rec.get("kind") if isinstance(rec, dict) else None
        if kind == "llm_retry":
            retries += 1
        elif kind == "llm_call":
            request = _request_id(rec)
            if rec.get("cached"):
                cached += 1
                if request in seen:
                    within += 1
                    usage = rec.get("usage")
                    tokens = usage.get("tokens") if isinstance(usage, dict) else None
                    replayed += tokens if isinstance(tokens, int) else 0
            seen.add(request)
    return CacheUse(cached, within, replayed, retries)


def _cache_fields(cache: CacheUse | None, tokens: int) -> dict:
    """The Score fields about the response cache: all None when the run's trace could not be read."""
    if cache is None:
        return dict.fromkeys(("calls_cached", "calls_cached_within_run", "calls_cached_cross_run",
                              "tokens_replayed_within_run", "tokens_spent", "llm_retries"))
    return {
        "calls_cached": cache.calls_cached,
        "calls_cached_within_run": cache.calls_cached_within_run,
        "calls_cached_cross_run": cache.calls_cached_cross_run,
        "tokens_replayed_within_run": cache.tokens_replayed_within_run,
        "tokens_spent": tokens - cache.tokens_replayed_within_run,
        "llm_retries": cache.llm_retries,
    }


def score_run(task: TaskFolder, state: RunState, exclude_demo_subjects: Iterable[int] | None = None) -> Score:
    """Score one finished run against its task folder.

    ``exclude_demo_subjects`` scores the sensitivity variant of ``prepare``; the default is the strict metric.
    """
    te = prepare(task, exclude_demo_subjects)
    fin = evaluate_config(te, state.final_config)
    asked = [q.draft.key for q in state.questions]
    answers = [q.answer for q in state.questions]
    matched, recall, precision = clarification(task, asked, answers)

    audit_n = audit_agree = None
    if state.audit_patients:
        with ToolClient("local") as tc:
            rep = run_audit(task.reference_yaml, state.audit_patients, tc)
        audit_n = rep.n_patients
        # When the reference cannot run on the patients nothing was compared: missing, not 0% agreement.
        audit_agree = round(rep.n_passed / rep.n_patients, 4) if rep.ok and rep.n_patients else None

    # Without an audit the system returns the config it had, so that config is also its pre-audit config. An
    # audited run whose first audited config was not saved counts as failed before the audit (plan §3).
    audited = bool(state.audit_reports) or state.pre_audit_config is not None
    first = first_audited_config(state)
    if not audited:
        pre = fin
    elif first is not None:
        pre = evaluate_config(te, first)
    else:
        pre = ConfigEval(runs=False, error="the first audited config was not saved")
    pre_ok = pre.correct

    tot = (state.usage or {}).get("total", {})
    return Score(
        task_id=task.task_id, system=state.system, run_id=state.run_id, run_index=state.run_index,
        status=fin.status, correct=fin.correct, runs=fin.runs, demo_equal=fin.demo_equal, hidden_equal=fin.hidden_equal,
        jaccard=fin.jaccard, demo_rows=fin.demo_rows, demo_positive=fin.demo_positive,
        ref_rows=sum(te.ref_demo.values()), ref_positive=sum(n for (_, _, lab), n in te.ref_demo.items() if lab),
        hidden_failed=fin.hidden_failed, error=fin.error or state.error, run_error=state.error,
        demo_subjects_excluded=len(te.excluded),
        must_ask=[m.key for m in task.must_ask], asked=asked, asked_matched=matched,
        n_questions=len(asked), n_rejected=len(state.rejected_questions), recall=recall, precision=precision,
        **question_credit(task, asked, matched, answers),
        audit_n=audit_n, audit_agree=audit_agree, pre_audit_correct=pre_ok,
        repaired=(not pre_ok) and fin.correct, regressed=pre_ok and not fin.correct,
        repair_rounds=state.repair_rounds, audited=audited, pre_audit_status=pre.status,
        tokens_in=tot.get("input_tokens", 0), tokens_out=tot.get("output_tokens", 0), tokens=tot.get("tokens", 0),
        calls=tot.get("calls", 0), usd_list=tot.get("usd_list", 0.0), usd_billed=tot.get("usd_billed", 0.0),
        seconds=round(state.seconds, 2), llm_seconds=round(tot.get("seconds", 0.0), 2), stopped=state.stopped,
        tokens_by_role=role_tokens(state.usage), n_specialists=n_specialists(state.usage),
        **_cache_fields(cache_use(trace_file(state)), tot.get("tokens", 0)),
        details={"hidden_diffs": {str(k): v for k, v in fin.hidden_diffs.items()}},
    )
