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
  ``tokens_replayed_within_run``, ``tokens_spent``, ``calls_spent``, ``usd_list_spent``, ``llm_seconds_spent``):
  a prompt repeated inside a run is answered from the cache and metered again, although nothing was spent on it.

``exclude_demo_spans`` gives a sensitivity variant of the metric (S1, plan §8): the demo rows of a subject whose
prediction time lies in one of the given spans are left out of both the reference's and the config's demo rows
before they are compared (``same_minute_spans`` gives the spans of one known artifact). The subject's other rows
stay. The default leaves no row out; that strict metric is the primary one.

A row also records the hidden patients' result of the final config and of the pre-audit config on its own
(``hidden_runs``, ``hidden_pass``, ``pre_audit_hidden_runs``, ``pre_audit_hidden_pass``), apart from the demo's:
full-data scoring (``eval/fullscore.py``) replaces the demo comparison and keeps the hidden patients.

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
from datetime import datetime, timedelta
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
SAME_MINUTE_PAIRS = (("hospital", "HOSPITAL_DISCHARGE//", "HOSPITAL_ADMISSION//"),
                     ("icu", "ICU_DISCHARGE//", "ICU_ADMISSION//"))


@dataclass(frozen=True, order=True)
class Span:
    """The demo rows of one subject whose prediction time lies from ``start`` to ``end``, both included."""

    subject_id: int
    start: datetime
    end: datetime
    kind: str = "hospital"                   # the kind of the two stays: hospital or icu

    def holds(self, subject_id: int, time: datetime) -> bool:
        return subject_id == self.subject_id and self.start <= time <= self.end

    def to_json(self) -> dict:
        return {"subject_id": self.subject_id, "start": self.start.isoformat(sep=" "),
                "end": self.end.isoformat(sep=" "), "kind": self.kind}

    @classmethod
    def from_json(cls, d: dict) -> "Span":
        return cls(int(d["subject_id"]), datetime.fromisoformat(str(d["start"])),
                   datetime.fromisoformat(str(d["end"])), str(d.get("kind") or "hospital"))


@dataclass
class TaskEval:
    task: TaskFolder
    ref_demo: Counter
    hidden_path: str
    expected: Counter
    excluded: frozenset[Span] = frozenset()  # spans whose rows the reference's and every config's demo rows lose
    ref_rows_excluded: int = 0               # reference demo rows those spans removed
    _cache: dict = field(default_factory=dict)


_PREPARED: dict[str, TaskEval] = {}


def _spans(spans: Iterable[Span] | None) -> frozenset[Span]:
    return frozenset(spans or ())


def without_spans(rows: Counter, spans: Iterable[Span]) -> Counter:
    """``rows`` without the rows whose subject and prediction time lie in one of the spans."""
    spans = tuple(spans)
    if not spans:
        return rows
    return Counter({k: n for k, n in rows.items() if not any(sp.holds(k[0], k[1]) for sp in spans)})


def same_minute_spans(data_path: str | Path | pl.DataFrame | None = None) -> list[Span]:
    """The spans of S1 (plan §8): for every subject with a hospital discharge and a hospital admission at the same
    minute, or an ICU discharge and an ICU admission at the same minute, the time from the admission of the stay
    that ends at that minute to the discharge of the stay that starts at it (default: the demo data, where public
    subject 10002930 has one such minute, 2197-04-08 19:37, between two hospital stays).

    ``data_path`` is a MEDS parquet file, or the events of one (a frame with ``subject_id``, ``time`` and
    ``code``), such as one shard of a sharded dataset: a subject's events all lie in one shard, so the spans of a
    dataset are those of its shards together.

    ACES merges events that share a timestamp. For such a transfer an admission-triggered config and a
    discharge-triggered config of the same task then emit different rows for the two stays, so a correct run can
    be scored wrong only because its structure differs from the reference's (finding CV1). The sensitivity
    variant leaves the rows whose prediction time lies in a span out of both row sets (``exclude_demo_spans``).

    Times are compared after truncation to the minute, which is the pre-registered wording. The stay that ends at
    the minute began at the subject's last admission of that kind before the minute, and the stay that starts at
    it ends at the first discharge of that kind after the minute; without one, the span stops at the minute
    itself. Spans come sorted by subject and time.
    """
    if isinstance(data_path, pl.DataFrame):
        events = data_path.select("subject_id", "time", "code")
    else:
        events = pl.read_parquet(Path(data_path) if data_path else demo_data_path(), columns=["subject_id", "time", "code"])
    events = events.filter(pl.col("time").is_not_null()).with_columns(pl.col("time").dt.truncate("1m").alias("minute"))
    out: set[Span] = set()
    for kind, leave, enter in SAME_MINUTE_PAIRS:
        ends = events.filter(pl.col("code").str.starts_with(leave)).select("subject_id", "time", "minute")
        starts = events.filter(pl.col("code").str.starts_with(enter)).select("subject_id", "time", "minute")
        shared = ends.select("subject_id", "minute").unique().join(
            starts.select("subject_id", "minute").unique(), on=["subject_id", "minute"])
        for sid, minute in shared.iter_rows():
            before = starts.filter((pl.col("subject_id") == sid) & (pl.col("minute") < minute))["time"]
            after = ends.filter((pl.col("subject_id") == sid) & (pl.col("minute") > minute))["time"]
            start = before.max() if len(before) else minute
            end = after.min() if len(after) else minute + timedelta(minutes=1) - timedelta(microseconds=1)
            out.add(Span(int(sid), start, end, kind))
    return sorted(out)


def same_minute_subjects(data_path: str | Path | None = None) -> set[int]:
    """The subjects that have a span of ``same_minute_spans``."""
    return {sp.subject_id for sp in same_minute_spans(data_path)}


def prepare(task: TaskFolder, exclude_demo_spans: Iterable[Span] | None = None) -> TaskEval:
    """Reference rows on the demo data and the hidden patients' parquet file (cached per process).

    ``exclude_demo_spans`` prepares a sensitivity variant: the reference's demo rows lose the rows in those spans,
    and ``evaluate_config`` removes them from every config's demo rows too. Each set of spans is cached apart, so
    the strict metric and a variant can be scored in one process.
    """
    excluded = _spans(exclude_demo_spans)
    key = f"{task.path.resolve()}::{hash(task.reference_yaml)}"
    if excluded:
        key += "::without " + ";".join(json.dumps(sp.to_json(), sort_keys=True) for sp in sorted(excluded))
    if key in _PREPARED:
        return _PREPARED[key]
    if excluded:  # the strict entry already holds the reference's rows and the hidden patients' file
        strict = prepare(task)
        ref = without_spans(strict.ref_demo, excluded)
        te = TaskEval(task, ref, strict.hidden_path, strict.expected, excluded,
                      sum(strict.ref_demo.values()) - sum(ref.values()))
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
    demo_rows_excluded: int | None = None   # the config's demo rows that the excluded spans removed
    hidden_runs: bool | None = None         # it ran on the hidden patients, whatever it did on the demo (None: no config)
    hidden_pass: bool | None = None         # ... and gave every hidden patient its expected rows (None: it did not run)
    hidden_diffs: dict[int, str] = Field(default_factory=dict)

    @property
    def correct(self) -> bool:
        return bool(self.runs and self.demo_equal and self.hidden_equal)

    @property
    def status(self) -> Status:
        return "correct" if self.correct else ("runs_but_wrong" if self.runs else "failed")


def _run(config_yaml: str, data_path: str | Path) -> tuple[pl.DataFrame | None, str | None]:
    """A config's rows on one dataset, or None and the error (ACES's message; any other failure prefixed by its
    type)."""
    try:
        return run_aces_df(config_yaml, data_path), None
    except AcesError as e:
        return None, str(e)[:500]
    except Exception as e:  # anything else is also a failed config
        return None, f"{type(e).__name__}: {e}"[:500]


def evaluate_config(te: TaskEval, config_yaml: str | None,
                    exclude_demo_spans: Iterable[Span] | None = None) -> ConfigEval:
    """Run a config on the demo data and on the hidden patients; compare its rows with the reference's and the
    expected ones.

    The demo comparison leaves out the rows in the spans ``te`` was prepared without. Passing
    ``exclude_demo_spans`` scores under that set instead, whatever ``te`` was prepared with (an empty set is the
    strict metric): the reference rows then come from ``prepare`` with the same set, so both row sets always lose
    the rows in the same spans.
    """
    if exclude_demo_spans is not None and _spans(exclude_demo_spans) != te.excluded:
        te = prepare(te.task, exclude_demo_spans)
    if not config_yaml or not config_yaml.strip():
        return ConfigEval(runs=False, error="no config")
    ck = hash(config_yaml)  # one TaskEval holds one set of excluded spans, so its cache is that variant's alone
    if ck in te._cache:
        return te._cache[ck]
    demo, demo_error = _run(config_yaml, demo_data_path())
    # The hidden patients run even when the demo fails, so that their result stands on its own (``hidden_runs``,
    # ``hidden_pass``); every other field keeps its meaning: the config runs only when both ran, and the error
    # kept is the demo's, else the hidden patients'.
    hidden, hidden_error = _run(config_yaml, te.hidden_path)
    hidden_pass = diffs = None
    if hidden is not None:
        diffs = per_patient_diffs(hidden, te.task.timelines)
        stray = {k: n for k, n in row_counter(hidden).items()
                 if k[0] not in {p.subject_id for p in te.task.timelines.patients}}
        hidden_pass = not diffs and not stray
    if demo is None or hidden is None:
        out = ConfigEval(runs=False, error=demo_error or hidden_error, hidden_runs=hidden is not None,
                         hidden_pass=hidden_pass)
    else:
        all_demo = row_counter(demo)
        dc = without_spans(all_demo, te.excluded)
        out = ConfigEval(
            runs=True,
            demo_equal=compare_rows(dc, te.ref_demo).equal,
            hidden_equal=hidden_pass,
            hidden_runs=True,
            hidden_pass=hidden_pass,
            jaccard=round(jaccard(dc, te.ref_demo), 4),
            demo_rows=sum(dc.values()),
            demo_positive=sum(n for (_, _, lab), n in dc.items() if lab),
            hidden_failed=len(diffs),
            demo_rows_excluded=sum(all_demo.values()) - sum(dc.values()),
            hidden_diffs={sid: d.summary() for sid, d in diffs.items()},
        )
    te._cache[ck] = out
    return out


_SHOWING: dict[str, dict[str, frozenset[int] | None]] = {}


def showing_patients(task: TaskFolder) -> dict[str, frozenset[int] | None]:
    """Per must-ask key: the hidden patients that *show* the decision, those to which ``reference.yaml`` and
    ``alternatives/<key>.yaml`` give different rows (plan §8); None when the alternative is missing or does not run.
    Cached per process."""
    key = f"{task.path.resolve()}::{hash(task.reference_yaml)}"
    if key in _SHOWING:
        return _SHOWING[key]
    te = prepare(task)
    subjects = [p.subject_id for p in task.timelines.patients]

    def by_subject(rows: Counter) -> dict[int, Counter]:
        out: dict[int, Counter] = {s: Counter() for s in subjects}
        for (sid, t, lab), n in rows.items():
            out.setdefault(sid, Counter())[(t, lab)] += n
        return out

    ref = by_subject(row_counter(run_aces_df(task.reference_yaml, te.hidden_path)))
    out: dict[str, frozenset[int] | None] = {}
    for m in task.must_ask:
        try:
            alt_yaml = (task.path / "alternatives" / f"{m.key}.yaml").read_text()
            alt = by_subject(row_counter(run_aces_df(alt_yaml, te.hidden_path)))
        except Exception:                                   # missing, or does not run: the decision has no patients
            out[m.key] = None
            continue
        out[m.key] = frozenset(s for s in subjects if ref.get(s) != alt.get(s))
    _SHOWING[key] = out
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
    hidden_runs: bool | None = None         # the final config ran on the hidden patients, whatever the demo did
    hidden_pass: bool | None = None         # ... and gave every one its expected rows (None: it did not run there)
    error: str | None = None                # why the final config failed, else why the run stopped
    run_error: str | None = None            # why the run itself stopped (the state's error), whatever the config did
    demo_spans_excluded: int = 0            # S1 spans whose demo rows both row sets lost (0: the strict metric)
    ref_rows_excluded: int = 0              # ... the reference's demo rows they removed (``ref_rows`` is after it)
    demo_rows_excluded: int | None = None   # ... the final config's demo rows they removed (None: it did not run)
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
    pre_audit_hidden_runs: bool | None = None   # the pre-audit config's ``hidden_runs`` (None also: it was not saved)
    pre_audit_hidden_pass: bool | None = None   # the pre-audit config's ``hidden_pass``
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
    tokens_spent: int | None = None                 # ``tokens`` without them (the token measure of plan §3)
    tokens_spent_by_role: dict[str, int] | None = None   # ``tokens_by_role`` without each role's replays
    calls_spent: int | None = None                  # ``calls`` without the within-run replays
    usd_list_spent: float | None = None             # ``usd_list`` without them (the list price H3 reads)
    llm_seconds_spent: float | None = None          # ``llm_seconds`` without them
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


def was_audited(state: RunState) -> bool:
    """Whether an audit or a self-test ran on the run's config: without one, the final config is also the
    pre-audit config."""
    return bool(state.audit_reports) or state.pre_audit_config is not None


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
    replayed_by_role: dict = field(default_factory=dict)   # role -> the replayed tokens of its calls
    usd_replayed_within_run: float = 0.0       # the list price those replays added a second time
    seconds_replayed_within_run: float = 0.0   # the model seconds those replays added a second time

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
    usd = seconds = 0.0
    by_role: dict[str, int] = {}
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
                    usage = rec.get("usage") if isinstance(rec.get("usage"), dict) else {}
                    tokens = usage.get("tokens")
                    tokens = tokens if isinstance(tokens, int) and not isinstance(tokens, bool) else 0
                    replayed += tokens
                    usd += _amount(usage.get("usd_list"))
                    seconds += _amount(usage.get("seconds"))
                    role = str(rec.get("role") or "?")
                    by_role[role] = by_role.get(role, 0) + tokens
            seen.add(request)
    return CacheUse(cached, within, replayed, retries, by_role, usd, seconds)


def _amount(value) -> float:
    """A price or a duration from a trace record; 0 for anything that is not a number."""
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0


def _cache_fields(cache: CacheUse | None, total: dict, by_role: dict[str, int] | None = None) -> dict:
    """The Score fields about the response cache: all None when the run's trace could not be read.

    ``total`` is the meter's total (``state.usage["total"]``). The ``*_spent`` fields are its tokens, calls, list
    price and model seconds without the replays within the run, which the meter counts a second time: every replay is
    one metered call. ``tokens_spent_by_role`` is the meter's tokens per role (``by_role``) without each role's
    replays; their sum is ``tokens_spent`` when the meter and the trace agree."""
    if cache is None:
        return dict.fromkeys(("calls_cached", "calls_cached_within_run", "calls_cached_cross_run",
                              "tokens_replayed_within_run", "tokens_spent", "llm_retries", "tokens_spent_by_role",
                              "calls_spent", "usd_list_spent", "llm_seconds_spent"))
    by_role = by_role or {}
    return {
        "tokens_spent_by_role": {role: n - cache.replayed_by_role.get(role, 0) for role, n in by_role.items()},
        "calls_cached": cache.calls_cached,
        "calls_cached_within_run": cache.calls_cached_within_run,
        "calls_cached_cross_run": cache.calls_cached_cross_run,
        "tokens_replayed_within_run": cache.tokens_replayed_within_run,
        "tokens_spent": total.get("tokens", 0) - cache.tokens_replayed_within_run,
        "calls_spent": total.get("calls", 0) - cache.calls_cached_within_run,
        "usd_list_spent": round(total.get("usd_list", 0.0) - cache.usd_replayed_within_run, 6),
        "llm_seconds_spent": round(total.get("seconds", 0.0) - cache.seconds_replayed_within_run, 2),
        "llm_retries": cache.llm_retries,
    }


CRASHED = ("the run crashed in system code before its process wrote a score: failed, whatever its last config "
           "earned (analysis plan §9)")


def score_run(task: TaskFolder, state: RunState, exclude_demo_spans: Iterable[Span] | None = None, *,
              crashed: bool = False, before_audit: bool = True) -> Score:
    """Score one finished run against its task folder.

    ``exclude_demo_spans`` scores the sensitivity variant of ``prepare``; the default is the strict metric.

    ``crashed`` scores the saved state of a run that crashed in system code before its process wrote a score
    (failure class ``crash_system``, which ``confirm.read_batch`` scores this way). Such a run is failed and not
    correct whatever its last config earned (plan §9), so its final config is not evaluated; its questions, its cost
    and its status before the audit are scored as for any run. With ``before_audit`` False that status is not
    evaluated either, and nothing is evaluated on the demo data: for a folder scored on the full data, whose statuses
    the demo data must never give. An audited crashed run then has no ``pre_audit_status`` (None), which the analysis
    counts as failed before the audit; one never audited is failed before and after.
    """
    te = prepare(task, exclude_demo_spans) if not crashed or before_audit else None
    fin = ConfigEval(runs=False, error=CRASHED) if crashed else evaluate_config(te, state.final_config)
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
    audited = was_audited(state)
    first = first_audited_config(state)
    if not audited:
        pre = fin
    elif te is None:
        pre = None                                  # a crashed run in a folder scored on the full data: unknown
    elif first is not None:
        pre = evaluate_config(te, first)
    else:
        pre = ConfigEval(runs=False, error="the first audited config was not saved")
    pre_ok = None if pre is None else pre.correct

    tot = (state.usage or {}).get("total", {})
    ref = te.ref_demo if te is not None else Counter()
    return Score(
        task_id=task.task_id, system=state.system, run_id=state.run_id, run_index=state.run_index,
        status=fin.status, correct=fin.correct, runs=fin.runs, demo_equal=fin.demo_equal, hidden_equal=fin.hidden_equal,
        jaccard=fin.jaccard, demo_rows=fin.demo_rows, demo_positive=fin.demo_positive,
        hidden_runs=fin.hidden_runs, hidden_pass=fin.hidden_pass,
        ref_rows=sum(ref.values()), ref_positive=sum(n for (_, _, lab), n in ref.items() if lab),
        hidden_failed=fin.hidden_failed, error=(state.error or fin.error) if crashed else (fin.error or state.error),
        run_error=state.error,
        demo_spans_excluded=len(te.excluded) if te is not None else 0,
        ref_rows_excluded=te.ref_rows_excluded if te is not None else 0,
        demo_rows_excluded=fin.demo_rows_excluded,
        must_ask=[m.key for m in task.must_ask], asked=asked, asked_matched=matched,
        n_questions=len(asked), n_rejected=len(state.rejected_questions), recall=recall, precision=precision,
        **question_credit(task, asked, matched, answers),
        audit_n=audit_n, audit_agree=audit_agree, pre_audit_correct=pre_ok,
        repaired=(not pre_ok) and fin.correct, regressed=pre_ok and not fin.correct,
        repair_rounds=state.repair_rounds, audited=audited, pre_audit_status=None if pre is None else pre.status,
        pre_audit_hidden_runs=None if pre is None else pre.hidden_runs,
        pre_audit_hidden_pass=None if pre is None else pre.hidden_pass,
        tokens_in=tot.get("input_tokens", 0), tokens_out=tot.get("output_tokens", 0), tokens=tot.get("tokens", 0),
        calls=tot.get("calls", 0), usd_list=tot.get("usd_list", 0.0), usd_billed=tot.get("usd_billed", 0.0),
        seconds=round(state.seconds, 2), llm_seconds=round(tot.get("seconds", 0.0), 2), stopped=state.stopped,
        tokens_by_role=role_tokens(state.usage), n_specialists=n_specialists(state.usage),
        **_cache_fields(cache_use(trace_file(state)), tot, role_tokens(state.usage)),
        details={"hidden_diffs": {str(k): v for k, v in fin.hidden_diffs.items()}},
    )
