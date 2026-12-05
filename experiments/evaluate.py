"""Batch evaluation: every system x task x run index, then the results table (brief §5.6).

    python experiments/evaluate.py --config experiments/config.yaml
    python experiments/evaluate.py --config experiments/config.yaml --name heldout --task-set heldout
    python experiments/evaluate.py --table results/eval/dev          # rebuild the table only (--demo-preview: below)
    python experiments/evaluate.py --score-unscored results/eval/dev # score the runs that ended unscored

A cell is one (system label, task, run index). Every attempt of a cell is its own process (``python -m
clinforma.run``), so a crash in one run cannot take down the batch. Running the same command again resumes. A
command that names fewer ``runs`` than an earlier session of the batch still plans all of the batch's run indices
(``runs_before``; a note says so), so that no cell of a later run index is left out of the plan or the exit code.

What an attempt was is decided by code from its run folder and its log (``clinforma.eval.failures``):

- complete, budget, system_error: the score row is appended to scores.jsonl and the cell is settled. A system
  error (the model's replies failed validation on every retry, or the same provider error came back at the same
  place while the provider was working) counts as an incorrect run and is never run again.
- infra, infra_missing: the provider or the machine failed. No score row is written. A resume runs the cell
  again with the same run index and the response cache on, so the rerun replays the calls that were answered.
  A cell gets at most three attempts in which the provider answered a model call (``counted`` in the attempt
  record) and at most six attempts in all; an attempt that the keyboard interrupted is not held against it.
  A cell out of attempts (``exhausted``) is run again only when ``--retry-exhausted`` asks for it (Howie, Dec 4:
  a limit on retries warns and stamps): one more attempt per command, with a WARNING, stamped ``retry_exhausted``.
  When the provider's limit message came back as if it were the model's reply, llm.py has cached it; the runner
  renames those entries of the response cache to ``<key>.json.limit-reply``, so that the rerun asks again.
- crash_system: the run died on an error of the system, or the same infrastructure failure without a score row
  (a crash that left its saved state) came back at the same place while the provider was working. No score row
  and no rerun: an incorrect run.
- unscored: the run ended but its process died before the score was written. No rerun: ``--score-unscored
  <folder>`` scores the saved state of each such run (analysis plan §9) and appends the row the run would have
  written, with the attempt's number and return code and with ``scored_later``. It starts no system and no
  attempt; a held-out batch must pass the checks of a session first. It builds no report: its last line says how a
  development batch rebuilds its report (``--table``), for a held-out batch that holds run index 1 or 2 that the
  lock comes next, and in a locked folder that the rows it scored are outside the confirmatory data, with the copy
  without them (``after_scoring``).

Two infrastructure endings in a row (in completion order) stop the batch: no new run starts and the running ones
finish. Before the same command resumes it, ``python scripts/preflight.py`` must get a live reply. An attempt
made while the provider is still down gets no reply, so it does not use up one of its cell's three; it is one of
the six. A run that reaches MAX_USD stops the batch in the same way.

Files in results/eval/<name>/
- scores.jsonl            one row per kept attempt; rows also carry ``attempt`` and ``failure_class``, and a row
                          that ``--score-unscored`` added carries ``scored_later`` (the time). A row carries the
                          stamps of its attempt (``STAMPS``; ``forced``: run again by ``--force``; ``after_cutoff``:
                          a held-out attempt that started after Dec 12, 23:59; ``after_lock``: made in a locked
                          folder; ``retry_exhausted``: a cell that was out of attempts, run again by
                          ``--retry-exhausted`` or ``--force``), also a row that ``--score-unscored`` added, which
                          is stamped ``after_lock`` as well when it was scored in a locked folder. A last line that a
                          stopped runner left unfinished is ignored with a warning (its cell has no row and is run or
                          scored again), and moved to ``scores.jsonl.cut`` before the next row is appended; the
                          session or ``scored_later`` entry records its number (``scores_line_set_aside``)
- attempts.jsonl          one line per attempt: cell, attempt number, class, exit status, seconds, run id, log,
                          start time, how the run ended, how many of its model calls were replayed from the
                          response cache of an earlier process (``calls_cached_cross_run``), how many the
                          provider answered with a model reply (``calls_fresh``), whether the attempt uses up
                          one of the cell's three (``counted``), whether the replies it rejected were limit
                          messages (``limit_replies``) and how many cache entries were then set aside
                          (``cache_entries_set_aside``). The lock of the confirmatory data adds a note,
                          ``{"kind": "lock", ...}``; a record with ``kind`` is no attempt and is skipped
                          (``failures.is_attempt``)
- logs/<label>__<task>__r<i>.a<attempt>.log      what the attempt printed; never overwritten (gitignored);
                          ``.a<attempt>.score.log`` is what a later scoring of its saved state printed
- scores/<label>__<task>__r<i>.a<attempt>.json   the score file the attempt wrote
- config.resolved.yaml    the config of the first session, and ``sessions``: one entry per invocation that ran
                          jobs (model, claude CLI version at start and end, git commit, response cache, and for
                          held-out batches the manifest digest and the freeze checks; ``force``, and
                          ``retry_exhausted``: how many cells out of attempts it ran again). The top-level keys never
                          change: after ``--runs 3`` the top-level ``runs`` still names the first session's.
                          The batch's run indices are the largest ``runs`` of ``sessions`` (``runs_before``),
                          which summary.json repeats as ``cells.runs``. ``scored_later``: one entry per
                          ``--score-unscored`` call that scored a cell or set a cut line aside (time, cells, git
                          commit, held-out checks)
- snapshots/runs<n>/      the report as it stood before ``runs`` was raised above n
- summary.json, table.md, fig_*   the report over all score rows; not rebuilt in a session without a report. The
                          rows hold correctness on the 100 demo patients and the hidden patients, a development
                          preview (analysis plan §3): table.md and the printed table start with
                          ``fulldata.PREVIEW_STAMP`` and summary.json gets ``"preview"`` as its first key.
                          The table follows analysis plan §9 (report.py): a system_error row is failed and not
                          correct, and a crash_system cell without a row is a failed run in its system's
                          denominator. The runner adds what the table leaves out: summary.json
                          gets ``cells`` (the batch's ``runs`` and number of tasks, and per label the planned
                          cells by state, its system_error rows, those of them scored correct, and its rows from
                          reruns), and table.md gets a line when a planned cell has no score row, when a
                          system_error row is scored correct (the table counts it as failed), or when rows come
                          from reruns (their seconds leave out the replayed calls, so the time columns leave them
                          out)
- .runner.lock            only while a runner, or a run it started, is at work on the folder: a second runner is
                          refused, also after the first one was killed and its runs go on (``eval/lock.py``,
                          ``BatchLock``)
- lock.json               written by ``python -m clinforma.eval.lock`` once the confirmatory data are locked
                          (analysis plan §2): after it a run, rerun or scoring in the folder warns, and its
                          attempts and rows are stamped ``after_lock``

Exit codes
- 0  every cell is settled: scored, crash_system, or out of attempts
- 1  not finished: cells are left to run or to re-score, or the batch stopped at MAX_USD or on Ctrl-C
- 2  stopped because the provider looks unavailable; the same command resumes later
- 3  refused before anything ran: a held-out task folder that does not match its
     manifest or whose manifest differs from the batch's first session, a config that differs
     from the batch's first session (held-out), a held-out batch folder with a task set that is not held-out,
     another runner at work on the batch folder, ``--table`` on a held-out folder that is not scored on the full data (without
     ``--demo-preview``), ``--table`` on a locked folder that holds cells at run index R or above or rows and attempts
     from after the lock, ``--table`` while a runner is at work on the folder, a bad config or command line
``--score-unscored`` exits with 0 when no unscored cell is left, 1 when one is, 3 when it was refused.

Held-out batches (task folders under a folder named ``heldout``): before the first job the task folder must
match its MANIFEST.sha256, or the batch is refused (one batch holds one version of the tasks). The systems' code
(``provenance.FROZEN_PATHS``) is compared with git tag ``system-freeze`` and the task-authoring kit with git tag
``heldout-freeze``, and the batch runs all the same whatever they show (Howie, Dec 4): a difference prints a WARNING
that names the files that differ ("differs from the system-freeze tag in: ..."), a tag that is not in the repository
yet is "not found" (nothing is compared with it, which is no failed check), and a tag that git cannot compare with
for another reason prints a WARNING too. The session entry records which files differ (``frozen_paths_changed``,
``kit_paths_changed``), which tags were not found (``tags_not_found``) and the warnings (``provenance_warnings``).
Stdout shows counts and aggregate scores only (CLAUDE.md hard rule 2).

No report (``--no-report``; automatic for every session of a held-out batch): the session builds no summary.json,
table.md or figure and prints no table. A held-out batch shows counts only, never a task: during run 0 its attempts
and cells by class (so that a cell that is run again and again shows), and from the first session that extends it
only how many attempts and cells are settled (analysis plan §2: between the two locks).
Its rows hold correctness on the demo data, and held-out results are reported on full MIMIC-IV (analysis plan §3),
so the session ends with the commands that score the batch on the full data (``fulldata.refusal``: rescore,
``fullscore`` export, labels, compare and apply); the report is built from the folder that ``fullscore apply``
writes (``--table <name>-full``). From the first session that names more ``runs`` than the first session had (for
example ``--runs 3`` after run index 0), the analysis plan (§2) also keeps the later run indices unseen until the
confirmatory data are locked (``python -m clinforma.eval.lock``): their score rows are not read before it, so the
commands the session ends with take run index 0 alone to the full data (``rescore --runs 1``, ``fullscore export
--runs 1``), and no preview on the demo data is offered (``heldout_no_report``).

``--table <folder>`` (``fulldata.check``): a folder that ``fullscore apply`` wrote gets its report as it is. Any
other folder holds demo-based correctness: a held-out one is refused unless ``--demo-preview`` is given, and for
any such folder the report is stamped as above (a held-out preview gets no figure, which cannot carry the stamp).
A held-out folder that holds run index 1 or 2 (a score row or an attempt) and is not locked yet, that is without a
``lock.json`` that gives R (``lock.needs_lock``; a ``lock.json`` that cannot be read or gives no R counts as no
lock, ``lock.lock_r``), gets an exploratory table (``exploratory_report``). Analysis plan §2 builds no table or
figure that includes run index 1 or 2 before the lock; Howie decided on Dec 4 that a process rule warns and stamps
instead of refusing. So the table of all the folder's runs is built all the same: table.md and the printed table
carry ``BEFORE_LOCK`` ("Before the lock: exploratory. ...") in their header, after the preview stamp, summary.json
gets ``"before_lock"`` after ``"preview"``, no figure is drawn (a figure cannot carry the stamp), and a WARNING says
how to lock. ``--after-lock`` is still accepted and changes nothing. Once the lock gives R, cells with a run index
of R or more are not used (§2), nor are the rows and attempts from after the lock (attempts that ended after the
time of the lock or were made after it, rows scored after it); the report counts every row and attempt of the
folder, so ``--table`` refuses a locked folder that holds any of them and names the copy without them (``rescore
--runs R``, ``lock.beyond_lock``), and a table of a folder locked with R below 3 ends with a note that says R.
``--table`` waits for no runner: it is refused while a runner is at work on the folder, whose rows and attempts are
then still changing.

The lock (``python -m clinforma.eval.lock <folder>``, analysis plan §2): once ``lock.json`` is in a batch folder,
the plan runs, reruns and scores nothing in it any more. A command that does so all the same (a run, a ``--dry-run``,
``--score-unscored``) prints a WARNING and goes on (Howie, Dec 4: a process rule warns and stamps): its attempts and
rows are stamped ``after_lock``, and so is its session or ``scored_later`` entry. An attempt made after the lock ends
after its time, so the lock leaves it out of the confirmatory data with its row (``lock.after_lock``). A row that
``--score-unscored`` adds after the lock is of a run that ended before it, but the lock's R and counts were taken
without it: its stamp leaves it out of the confirmatory data as well (``lock.without_after_lock``), so every table
and analysis agrees with the lock, and the command's last line names the copy without it.
The confirmatory data are locked on Dec 12, 23:59 (New York, ``lock.LATEST``) at the latest, whether ``lock.json``
is written by then or not. After it a held-out batch still runs, with a WARNING (Howie, Dec 4: a date warns and
stamps instead of refusing): an attempt that starts after it is stamped ``after_cutoff``, and so is its row, and the
session records how many there were (``attempts_after_cutoff``). Such an attempt ends after the lock, so the lock
leaves it out of the confirmatory data with its row (``lock.after_lock``). ``--score-unscored`` scores a run that
ended unscored before it: it runs nothing, and the lock waits for it. The time is the lock's clock (``lock.clock``).
A development batch has no such date.
"""

from __future__ import annotations

import argparse
import fcntl  # noqa: F401  (BatchLock lives in eval/lock.py; the tests patch fcntl.flock through this name)
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import ExitStack
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from clinforma import paths  # noqa: E402
from clinforma.eval import failures, fulldata, provenance  # noqa: E402
from clinforma.eval import lock as data_lock  # noqa: E402  (its clock, which the tests replace, and LATEST)
from clinforma.eval.lock import (  # noqa: E402
    MAX_RUNS,
    RUNNER_LOCK,
    TASK_SETS,  # noqa: F401  (the task sets by name; tests and older notes read them here)
    BatchLock,
    beyond_lock,
    later_runs,
    lock_first,
    needs_lock,
    read_lock,
    task_base,
    task_dirs,
)
from clinforma.eval.lock import append_line as _append  # noqa: E402
from clinforma.eval.report import (  # noqa: E402
    crashed_runs,
    load_rows,
    markdown,
    per_task_markdown,
    summarize,
    write_report,
)
from clinforma.eval.rows import CUT_SUFFIX, set_aside_cut_line, stamp_report, stamped  # noqa: E402
from clinforma.eval.simulated_user import USER_MODES  # noqa: E402
from clinforma.prompts import NOTES_MODES  # noqa: E402
from clinforma.llm import LLMConfig, SpendCapReached  # noqa: E402
from clinforma.state import SYSTEMS, RunState  # noqa: E402

RESULTS = ROOT / "results" / "eval"
ENV_FILE = ROOT / ".env"
SYSTEM_TAG, HELDOUT_TAG = "system-freeze", "heldout-freeze"
BREAKER = 2                 # this many infrastructure endings in a row stop the batch
EXIT_OK, EXIT_INCOMPLETE, EXIT_UNAVAILABLE, EXIT_REFUSED = 0, 1, 2, 3
# What defines a batch. A later session may change runs and workers, nothing else.
BATCH_KEYS = ("task_set", "llm", "caps", "tools", "systems", "after")
SNAPSHOT_FILES = ("summary.json", "table.md", "scores.jsonl", "attempts.jsonl", "config.resolved.yaml")
CELL_STATES = ("scored", "rerun", "new", "waiting", "crash_system", "exhausted", "unscored")
SETTLED_STATES = failures.SETTLED_STATES                   # cells that no command will run or score again
# Per label in summary.json's ``cells``: the planned cells by state, and what the table does not show of the rows.
CELL_KEYS = ("planned", "scored", "system_error", "system_error_correct", "rows_from_reruns",
             "crash_system", "exhausted", "unscored", "rerun", "new", "waiting")
NOT_SCORED = ("crash_system", "exhausted", "unscored", "rerun", "new", "waiting")
SETTLED_CLASSES = failures.KEPT + ("crash_system",)         # attempts that settle their cell
# What an attempt record and its score row may be stamped with (Howie, Dec 4: a process rule warns and stamps).
STAMPS = ("forced", "after_cutoff", "after_lock", "retry_exhausted")
LIMIT_REPLY_SUFFIX = ".limit-reply"     # a response-cache entry renamed to <key>.json.limit-reply is never replayed
LOCK_FILE = RUNNER_LOCK                 # in the batch folder while a runner, or a run it started, is at work
_CACHE_KEY = re.compile(r"^[0-9a-f]{8,64}$")


@dataclass
class SystemEntry:
    label: str
    system: str
    llm: dict = field(default_factory=dict)
    caps: dict = field(default_factory=dict)
    user: str | None = None          # None: the run's default (hidden-spec); "no-answers" for the ablation
    notes: str | None = None         # None; "specialist": the single agent also gets every specialist note (ablation)


@dataclass
class Job:
    entry: SystemEntry
    task_dir: Path
    task_id: str
    run_index: int
    attempt: int = 1                 # 1 for a cell's first attempt; counts every attempt record of the cell
    retry_exhausted: bool = False    # the cell was out of attempts (exhausted) when it was queued


def parse_systems(items: list) -> list[SystemEntry]:
    out = []
    for it in items:
        e = SystemEntry(label=it, system=it) if isinstance(it, str) else SystemEntry(
            label=it.get("label") or it["system"], system=it["system"], llm=it.get("llm") or {}, caps=it.get("caps") or {},
            user=it.get("user"), notes=it.get("notes"))
        if e.system not in SYSTEMS:
            raise SystemExit(f"unknown system {e.system!r}; use one of {SYSTEMS}")
        if e.user is not None and e.user not in USER_MODES:
            raise SystemExit(f"unknown user mode {e.user!r}; use one of {USER_MODES}")
        if e.notes is not None and (e.notes not in NOTES_MODES or e.system != "single"):
            raise SystemExit(f"notes {e.notes!r}: only the single agent takes notes, one of {NOTES_MODES}")
        out.append(e)
    labels = [e.label for e in out]
    if len(labels) != len(set(labels)):
        raise SystemExit(f"system labels must be unique: {labels}")
    return out


def split_after(jobs: list[Job], paired_rows: list[dict]) -> tuple[list[Job], list[Job]]:
    """Jobs whose paired run (same system, task and run index) is already scored, and the rest.

    An ablation entry runs the same system as a formal batch, so its response-cache keys match that batch's
    until the first difference. Running it only after the paired run makes it replay the formal run, never
    the other way round (config key ``after``). An attempt that ended on an infrastructure failure has no
    score row, so the ablation also waits until the formal cell's reruns are over.
    """
    scored = {(r["system"], r["task_id"], r.get("run_index", 0)) for r in paired_rows}
    ready = [j for j in jobs if (j.entry.system, j.task_id, j.run_index) in scored]
    return ready, [j for j in jobs if j not in ready]


def is_heldout(path: Path) -> bool:
    return "heldout" in path.resolve().parts


def heldout_task_set(task_set: object) -> bool:
    """True when a config's or a score row's ``task_set`` names held-out tasks: the word, or a path through a
    folder named heldout."""
    return isinstance(task_set, str) and bool(task_set) and (task_set == "heldout" or is_heldout(task_base(task_set)))


def batch_is_heldout(resolved: Mapping, rows: Iterable[Mapping]) -> bool:
    """True when a batch folder already holds a held-out batch: its resolved ``task_set`` names held-out tasks,
    one of its sessions ran as held-out, or a score row carries a held-out ``task_set``.

    Three records, because each can be missing: a folder from before sessions, a task folder reached through a
    link that is gone, a config.resolved.yaml that was removed.
    """
    return (heldout_task_set(resolved.get("task_set"))
            or any(s.get("heldout") for s in resolved.get("sessions") or [] if isinstance(s, Mapping))
            or any(heldout_task_set(r.get("task_set")) for r in rows))


def command(job: Job, cfg: dict, score_out: Path) -> list[str]:
    llm = {**(cfg.get("llm") or {}), **job.entry.llm}
    caps = {**(cfg.get("caps") or {}), **job.entry.caps}
    cmd = [sys.executable, "-m", "clinforma.run", "--system", job.entry.system, "--task", str(job.task_dir),
           "--run-index", str(job.run_index), "--quiet", "--score-out", str(score_out),
           "--tools", cfg.get("tools") or "mcp"]
    for k in ("provider", "model", "effort"):
        if llm.get(k):
            cmd += [f"--{k}", str(llm[k])]
    if caps.get("token_cap"):
        cmd += ["--token-cap", str(caps["token_cap"])]
    if caps.get("max_questions") is not None:
        cmd += ["--max-questions", str(caps["max_questions"])]
    if caps.get("max_repair_rounds") is not None:
        cmd += ["--max-repair-rounds", str(caps["max_repair_rounds"])]
    if job.entry.user:
        cmd += ["--user", job.entry.user]
    if job.entry.notes:
        cmd += ["--notes", job.entry.notes]
    return cmd


# ---------------------------------------------------------------------------
# Records on disk
# ---------------------------------------------------------------------------

def show(path: str | Path) -> str:
    """A path for messages and records: relative to the repository when inside it, ``~`` for the home folder,
    so that a tracked file does not carry a user name."""
    for base, prefix in ((ROOT, ""), (Path.home(), "~/")):
        try:
            return prefix + str(Path(path).relative_to(base))
        except ValueError:
            continue
    return str(path)


def cell_of(rec: Mapping) -> tuple:
    """The cell of a score row or an attempt record. Rows from before labels existed fall back to the system."""
    return (rec.get("label") or rec.get("system"), rec.get("task_id"), rec.get("run_index", 0))


def load_attempts(out: str | Path) -> list[dict]:
    """The attempt records of a batch folder in file order; a line that a killed runner cut short is skipped, and so
    is a note that is no attempt (``failures.is_attempt``: the lock of the confirmatory data writes one)."""
    path = Path(out) / "attempts.jsonl"
    if not path.exists():
        return []
    recs = []
    for line in path.read_text().splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if failures.is_attempt(rec):
            recs.append(rec)
    return recs


def _read_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _keep_aside(path: Path) -> None:
    """Rename a file that is in the way to ``<name>.orphan<k><suffix>``. A log that already carries the name of
    the attempt about to start was left by a runner that died before it recorded that attempt."""
    if path.exists():
        k = 1
        while (aside := path.with_name(f"{path.stem}.orphan{k}{path.suffix}")).exists():
            k += 1
        path.rename(aside)


def read_resolved(out: str | Path) -> dict:
    """``config.resolved.yaml`` of a batch folder; {} when there is none. A file that cannot be read stops the
    command, because writing a new one would lose the batch's sessions."""
    path = Path(out) / "config.resolved.yaml"
    if not path.exists():
        return {}
    try:
        data = yaml.safe_load(path.read_text())
    except (OSError, yaml.YAMLError) as e:
        raise SystemExit(f"{show(path)} cannot be read ({type(e).__name__}); repair or move it first")
    return data if isinstance(data, dict) else {}


def write_resolved(out: Path, resolved: dict) -> None:
    """Replace config.resolved.yaml in one step, so that a killed runner leaves the old file or the new one."""
    tmp = out / "config.resolved.yaml.tmp"
    tmp.write_text(yaml.safe_dump(resolved, sort_keys=False))
    os.replace(tmp, out / "config.resolved.yaml")


def set_aside_cut_row(out: Path) -> int | None:
    """Before a row is appended to a batch's scores.jsonl: move a last line that a stopped runner left unfinished to
    ``scores.jsonl.cut`` (``rows.set_aside_cut_line``) and say so; returns its line number, None when there was none.

    Such a row was being written when its runner stopped, before the attempt's record: its cell is not settled, and
    it is run or scored again. Left in place, the line would end up in the middle of the file once the next row is
    appended, where every reader stops on it. The line names a task, so only its number is printed.
    """
    line = set_aside_cut_line(out / "scores.jsonl")
    if line is not None:
        print(f"WARNING: line {line} of {show(out)}/scores.jsonl was cut short (a runner was stopped while it wrote it): "
              f"it is moved to scores.jsonl{CUT_SUFFIX}, and its cell has no score row", flush=True)
    return line


def set_aside_limit_replies(cache: str | Path, keys: Iterable[str]) -> int:
    """Take a provider's limit messages out of the response cache; returns how many entries were renamed.

    llm.py caches every reply, also a limit message that the provider sent as if it were the model's reply. A
    rerun would replay it and fail in the same way without ever asking the provider. ``keys`` are the cache-key
    prefixes that the run's trace gives for those replies (``failures.RunEnd.limit_reply_keys``). An entry is
    renamed from ``<key>.json`` to ``<key>.json.limit-reply``, which the cache does not read. Nothing is deleted.
    """
    cache, moved = Path(cache), 0
    for key in keys:
        if not (isinstance(key, str) and _CACHE_KEY.match(key)):
            continue
        for entry in (cache / key[:2]).glob(f"{key}*.json"):
            try:
                entry.rename(entry.with_name(entry.name + LIMIT_REPLY_SUFFIX))
            except OSError:
                continue
            moved += 1
    return moved


def _counts(counts: Mapping, order: Iterable[str] | None = None) -> str:
    items = [(k, counts[k]) for k in (order or counts) if counts.get(k)]
    return ", ".join(f"{k} {v}" for k, v in items) or "none"


def settled_counts(counts: Mapping, settled: Iterable[str]) -> str:
    """Cell states or attempt classes as two numbers, for a session that must not show more: how many are
    settled and how many are not (cells that wait for another batch are named apart)."""
    done = sum(counts.get(k) or 0 for k in settled)
    waiting = counts.get("waiting") or 0
    return f"settled {done}, not settled {sum(counts.values()) - done - waiting}" + (f", waiting {waiting}" if waiting else "")


# ---------------------------------------------------------------------------
# Which attempts to start
# ---------------------------------------------------------------------------

def attempts_by_cell(attempts: Iterable[dict]) -> dict[tuple, list[dict]]:
    by_cell: dict[tuple, list[dict]] = defaultdict(list)
    for rec in attempts:
        by_cell[cell_of(rec)].append(rec)
    return by_cell


def uninterrupted(attempts: Iterable[dict]) -> list[dict]:
    """The attempts the keyboard did not end; only these are held against a cell."""
    return [r for r in attempts if not r.get("interrupted")]


def plan_jobs(entries: list[SystemEntry], tasks: list[Path], runs: int, rows: list[dict], attempts: list[dict],
              force: bool = False, retry_exhausted: bool = False) -> tuple[list[Job], dict[tuple, str]]:
    """The attempts to start now, and where every cell of the grid stands.

    The grid goes run index, then task, then system, so the systems stay interleaved and drift over a batch
    reaches all of them alike. A cell is queued when it was never attempted (``new``) or when its last attempt
    may be run again (``rerun``); the other states are those of ``failures.cell_state``. An attempt that the
    keyboard interrupted is not held against the cell, and one in which the provider answered no model call
    does not use up one of its three (``failures.counted``). ``force`` queues every cell. ``retry_exhausted``
    (``--retry-exhausted``) also queues every cell that is out of attempts (``exhausted``), for one more attempt:
    the limit on retries is a process rule, lifted only when asked for (Howie, Dec 4). Such a job, also one that
    ``force`` queued, has ``retry_exhausted`` set, and its attempt and row are stamped so. Where a cell stands is
    ``failures.grid_states``, the rule that the lock of the confirmatory data reads as well (``eval/lock.py``).
    """
    grid = [(e, t, i) for i in range(runs) for t in tasks for e in entries]
    states = failures.grid_states([(e.label, t.name, i) for e, t, i in grid], {cell_of(r) for r in rows}, attempts)
    by_cell = attempts_by_cell(failures.attempt_records(attempts))
    queued = ("new", "rerun") + (("exhausted",) if retry_exhausted else ())
    jobs = [Job(e, t, t.name, i, attempt=len(by_cell.get((e.label, t.name, i), [])) + 1,
                retry_exhausted=states[(e.label, t.name, i)] == "exhausted")
            for e, t, i in grid if force or states[(e.label, t.name, i)] in queued]
    return jobs, states


def exit_code(stop: str | None, states: Mapping[tuple, str], waiting: Iterable[tuple] = ()) -> int:
    """0 when nothing is left for this command to do, 2 when the provider looks unavailable, else 1.

    Cells that wait for their paired run (config key ``after``) are another batch's business and do not count.
    """
    if stop == "provider_unavailable":
        return EXIT_UNAVAILABLE
    waiting = set(waiting)
    left = [c for c, s in states.items() if s in ("new", "rerun", "unscored") and c not in waiting]
    return EXIT_INCOMPLETE if stop or left else EXIT_OK


# ---------------------------------------------------------------------------
# What the table does not count
# ---------------------------------------------------------------------------

def cell_counts(states: Mapping[tuple, str], rows: Iterable[Mapping], waiting: Iterable[tuple] = ()) -> dict[str, dict]:
    """Per label, where its planned cells stand (``CELL_KEYS``).

    ``planned`` and ``scored`` are cells; the other states are those of ``plan_jobs``, with ``waiting`` for a new
    cell whose paired run is not scored yet. Three numbers describe the score rows (the last row of each cell):
    ``system_error`` rows, how many of them are scored correct, and rows written by a rerun (attempt > 1).
    """
    waiting, last = set(waiting), {cell_of(r): r for r in rows}
    out: dict[str, Counter] = {}
    for cell, state in states.items():
        count = out.setdefault(cell[0], Counter())
        count["planned"] += 1
        count["waiting" if state == "new" and cell in waiting else state] += 1
        row = last.get(cell) if state == "scored" else None
        if row is not None:
            failed = row.get("failure_class") == "system_error"
            count["system_error"] += failed
            count["system_error_correct"] += failed and bool(row.get("correct"))
            count["rows_from_reruns"] += (row.get("attempt") or 1) > 1
    return {label: {k: int(count[k]) for k in CELL_KEYS} for label, count in out.items()}


def _per_label(cells: Mapping, keys: Iterable[str]) -> str:
    """``label: key n, key n; label: ...`` for the labels that have any of ``keys``; one key: ``label n, label n``."""
    keys = tuple(keys)
    if len(keys) == 1:
        return ", ".join(f"{label} {c[keys[0]]}" for label, c in cells["labels"].items() if c.get(keys[0]))
    return "; ".join(f"{label}: {_counts(c, keys)}" for label, c in cells["labels"].items() if any(c.get(k) for k in keys))


def cells_notes(cells: Mapping) -> list[str]:
    """The lines that go under the table: what its numbers leave out. Counts per label only, never a task.

    The table follows analysis plan §9 (``report.summarize``): a ``system_error`` row is failed and not correct,
    and a ``crash_system`` cell without a row is a failed run in its system's denominator. A planned cell that is
    still to be run or scored, or that is unresolved, is in no denominator, and the time columns leave out the rows
    from reruns. The lines give how many of each there are; none of them changes a number of the table.
    """
    total: Counter = Counter()
    for counts in cells["labels"].values():
        total.update(counts)
    lines = []
    missing = total["planned"] - total["scored"]
    if missing:
        lines.append(f"WARNING: cells without a score row: {missing} of {total['planned']} planned "
                     f"({_per_label(cells, NOT_SCORED)}). The table counts a crash_system cell as a failed run, as "
                     "analysis plan §9 does; an exhausted cell is unresolved (§9) and the others are still to be run "
                     "or scored, and the table counts neither.")
    if total["system_error_correct"]:
        lines.append(f"WARNING: system_error rows that are scored correct: {total['system_error_correct']} "
                     f"({_per_label(cells, ('system_error_correct',))}). A run that ended in a system failure counts as "
                     "failed (analysis plan §3 and §9), and the table counts these rows as failed.")
    if total["rows_from_reruns"]:
        lines.append(f"Note: score rows from a rerun (attempt > 1): {total['rows_from_reruns']} "
                     f"({_per_label(cells, ('rows_from_reruns',))}). Their seconds leave out the model calls that the rerun "
                     "replayed from the response cache, so Time p50 / p90 leave these rows out; tokens are not affected.")
    return lines


def resolved_grid(resolved: Mapping) -> tuple[list[SystemEntry], list[Path], int] | None:
    """The whole grid of a batch as its config.resolved.yaml gives it: system entries, task folders, and the
    largest ``runs`` of its sessions. None when the file is missing or its systems or task folder cannot be read."""
    try:
        entries, tasks = parse_systems(resolved["systems"]), task_dirs(resolved["task_set"])
    except (KeyError, TypeError, SystemExit):
        return None
    runs = runs_before(resolved)
    return (entries, tasks, runs) if entries and tasks and runs else None


NO_GRID = ("Note: the planned grid of this folder is not known (no config.resolved.yaml, or its systems or task folder "
           "cannot be read), so cells without a score row are not counted here.")


def write_cells(out: Path, grid: tuple[list[SystemEntry], list[Path], int] | None, after: str | None = None) -> list[str]:
    """Add the ``cells`` block to summary.json and the lines of ``cells_notes`` to table.md; returns the lines.

    ``grid`` is the batch's whole grid (no ``--only-systems`` or ``--only-tasks``): entries, task folders, runs.
    Without one, nothing can be counted: summary.json stays as the report wrote it and one line says so.
    """
    if grid is None:
        notes = [NO_GRID]
    else:
        entries, tasks, runs = grid
        rows = load_rows(out)
        jobs, states = plan_jobs(entries, tasks, runs, rows, load_attempts(out))
        waiting = {(j.entry.label, j.task_id, j.run_index)
                   for j in (split_after(jobs, load_rows(RESULTS / after))[1] if after else [])}
        cells = {"runs": runs, "tasks": len(tasks), "rows_not_planned": len({cell_of(r) for r in rows} - set(states)),
                 "labels": cell_counts(states, rows, waiting)}
        summary = json.loads((out / "summary.json").read_text())
        summary["cells"] = cells
        (out / "summary.json").write_text(json.dumps(summary, indent=1, default=str))
        notes = cells_notes(cells)
    if notes:
        with open(out / "table.md", "a") as f:
            f.write("\n" + "\n\n".join(notes) + "\n")
    return notes


# ---------------------------------------------------------------------------
# Running attempts
# ---------------------------------------------------------------------------

class Runner:
    """Runs the queued attempts, records each one, and decides when the batch must stop."""

    def __init__(self, cfg: dict, out: Path, heldout: bool, attempts: list[dict], session: int, total: int,
                 forced: bool = False, lock_fd: int | None = None, blind: bool = False, cutoff_warned: bool = False,
                 after_lock: bool = False):
        self.cfg, self.out, self.heldout, self.session, self.total, self.forced = cfg, out, heldout, session, total, forced
        self.after_lock = after_lock                # the folder is locked: every attempt and row is stamped after_lock
        self.blind = blind                          # show how many attempts settled their cell, and nothing else
        # Dec 12, 23:59 (plan §2): an attempt of a held-out batch that starts after it is stamped after_cutoff
        self.cutoff_warned = cutoff_warned          # the warning about it has been printed
        self.inherit = () if lock_fd is None else (lock_fd,)    # every run holds the batch folder's lock (BatchLock)
        self.attempts = list(attempts)              # every attempt record of the batch, in file order
        self.runs = paths.runs_dir()
        self.lock = threading.Lock()
        self.done = 0
        self.tally: Counter = Counter()             # classes of this session's attempts
        self.streak = 0                             # infrastructure endings in a row, in completion order
        self.stop: str | None = None                # provider_unavailable | max_usd | interrupted
        self.running: dict[int, subprocess.Popen] = {}
        self.killed: set[int] = set()

    def run(self, job: Job) -> None:
        with self.lock:
            if self.stop:
                return
            late = self.heldout and past_deadline()
            if late and not self.cutoff_warned:
                self.cutoff_warned = True
                print(CUTOFF_WARNING, flush=True)
        name = f"{job.entry.label}__{job.task_id}__r{job.run_index}.a{job.attempt}"
        score_out, log = self.out / "scores" / f"{name}.json", self.out / "logs" / f"{name}.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        _keep_aside(log)
        score_out.unlink(missing_ok=True)
        known = failures.run_folders(self.runs, job.entry.system, job.task_id, job.run_index)
        env = {**os.environ, "PYTHONPATH": str(ROOT / "src") + os.pathsep + os.environ.get("PYTHONPATH", "")}
        started, t0, pid, rc = datetime.now(), time.monotonic(), None, None
        with open(log, "x") as lf:
            try:
                proc = subprocess.Popen(command(job, self.cfg, score_out), cwd=ROOT, env=env, stdout=lf,
                                        stderr=subprocess.STDOUT, pass_fds=self.inherit)
            except OSError as e:
                lf.write(f"the run could not be started: {type(e).__name__}: {e}\n")
            else:
                pid = proc.pid
                with self.lock:
                    self.running[pid] = proc
                rc = proc.wait()
        self._record(job, rc, pid, started, time.monotonic() - t0, score_out, log, known, late)

    def _record(self, job: Job, rc: int | None, pid: int | None, started: datetime, seconds: float,
                score_out: Path, log: Path, known: set[str], late: bool = False) -> None:
        text = log.read_text(errors="replace")
        row = _read_json(score_out)
        if row and row.get("run_id"):
            run_dir = self.runs / str(row["run_id"])
        else:           # a run that was not scored does not report its run id
            run_dir = failures.find_run_dir(self.runs, job.entry.system, job.task_id, job.run_index, started,
                                            datetime.now(), known)
        end = failures.read_run_end(run_dir)
        cls = failures.classify(row, end, text)
        rec = {"label": job.entry.label, "system": job.entry.system, "task_id": job.task_id,
               "run_index": job.run_index, "attempt": job.attempt, "class": cls, "scored": row is not None,
               "returncode": rc, "seconds": round(seconds, 3), "run_id": run_dir.name if run_dir else None,
               "log": show(log), "started": started.isoformat(), "session": self.session,
               **failures.attempt_facts(end)}
        if row and rec["stopped"] is None:
            rec["stopped"] = row.get("stopped")
        spend_cap = SpendCapReached.__name__ in text or rec["stopped"] == "spend_cap"
        with self.lock:
            self.running.pop(pid, None)
            if cls in failures.RERUN and (rc == -signal.SIGINT or pid in self.killed):
                rec["interrupted"] = True           # ended by the keyboard, not by the provider or the system
            stamps = {k: True for k, on in zip(STAMPS, (self.forced, late, self.after_lock, job.retry_exhausted)) if on}
            rec.update(stamps)                      # the stamps go on the attempt record and on its row
            rec["counted"] = failures.counted(rec)  # False: this attempt does not use up one of the cell's three
            if cls in failures.RERUN and end is not None and end.limit_reply_keys:
                rec["cache_entries_set_aside"] = set_aside_limit_replies(paths.cache_dir(), end.limit_reply_keys)
            if cls in failures.RERUN and failures.repeated_system_failure(self.attempts, rec):
                rec["repeat_of"] = [a for a in self.attempts if cell_of(a) == cell_of(rec)][-1].get("attempt")
                rec["class"] = cls = "system_error" if row is not None else "crash_system"
            if cls in failures.KEPT:                # the row first: a row without a record is still a settled cell
                row.update(label=job.entry.label, task_set=self.cfg["task_set"], returncode=rc,
                           attempt=job.attempt, failure_class=cls, **stamps)
                if job.entry.user:
                    row["user"] = job.entry.user
                if job.entry.notes:
                    row["notes"] = job.entry.notes
                _append(self.out / "scores.jsonl", row)
            _append(self.out / "attempts.jsonl", rec)
            self.attempts.append(rec)
            self.done += 1
            self.tally[cls] += 1
            self._report(job, rec, row)
            self._breaker(rec, spend_cap)

    def _report(self, job: Job, rec: dict, row: dict | None) -> None:
        head, cls = f"[{self.done}/{self.total}]", rec["class"]
        if self.blind:
            print(f"{head} {settled_counts(self.tally, SETTLED_CLASSES)}", flush=True)
        elif self.heldout:                          # counts only: no task, no outcome
            print(f"{head} {_counts(self.tally, failures.CLASSES)}", flush=True)
        elif cls in failures.KEPT:
            extra = "" if (cls, job.attempt) == ("complete", 1) else f" [{cls}, attempt {job.attempt}]"
            print(f"{head} {job.entry.label} {job.task_id} r{job.run_index}: {row.get('status')} "
                  f"(q {row.get('n_questions')}, {(row.get('tokens') or 0) // 1000}k tok, {row.get('calls')} calls, "
                  f"{row.get('seconds') or 0:.0f}s, stopped {row.get('stopped')}){extra}", flush=True)
        else:
            print(f"{head} {job.entry.label} {job.task_id} r{job.run_index}: {cls}, attempt {job.attempt}, "
                  f"no score row (log {rec['log']})", flush=True)

    def _breaker(self, rec: dict, spend_cap: bool) -> None:
        if spend_cap:
            self._stop("max_usd", "MAX_USD reached: no new runs start.")
        elif rec.get("interrupted"):
            pass                                    # says nothing about the provider
        elif rec["class"] in failures.RERUN:
            self.streak += 1
            if self.streak >= BREAKER:
                self._stop("provider_unavailable", f"The provider looks unavailable: {BREAKER} attempts in a row "
                           "ended on an infrastructure failure. No new runs start; the running ones finish.")
        else:
            self.streak = 0

    def _stop(self, reason: str, message: str) -> None:
        if not self.stop:
            self.stop = reason
            print(message, flush=True)

    def interrupt(self, times: int) -> None:
        """Ctrl-C. Once: start no new runs. Twice: also end the runs that are still going. More: kill them."""
        with self.lock:
            first, self.stop = self.stop is None, self.stop or "interrupted"
            procs = list(self.running.items()) if times > 1 else []
            self.killed.update(pid for pid, _ in procs)
        if first:
            print("Interrupted: no new runs start; waiting for the running ones to end (Ctrl-C again ends them).",
                  flush=True)
        for _, proc in procs:
            proc.kill() if times > 2 else proc.terminate()


def run_all(runner: Runner, jobs: list[Job], workers: int) -> list[BaseException]:
    """Run the jobs on ``workers`` threads; returns the errors of the runner itself (none is expected).

    Ctrl-C does not end the runner at once. It stops new runs and waits for the running ones, which a terminal's
    Ctrl-C reaches too, so that every attempt that was started gets its record.
    """
    pool = ThreadPoolExecutor(max_workers=max(1, workers))
    futures = [pool.submit(runner.run, job) for job in jobs]
    interrupts = 0
    while True:
        try:
            if interrupts:
                runner.interrupt(interrupts)
            wait(futures)
            break
        except KeyboardInterrupt:
            interrupts += 1
    pool.shutdown()
    return [e for e in (f.exception() for f in futures) if e is not None]


# ---------------------------------------------------------------------------
# Provenance of a session
# ---------------------------------------------------------------------------

def resolved_llm(entries: list[SystemEntry], cfg: dict) -> dict[str, dict]:
    """Provider, model and effort each system label runs with: the config, then ``.env`` and the environment,
    resolved exactly as ``clinforma.run`` does. Nothing secret is part of the result."""
    out = {}
    for e in entries:
        llm = {**(cfg.get("llm") or {}), **e.llm}
        c = LLMConfig.from_env(**{k: llm.get(k) or None for k in ("provider", "model", "effort")})
        out[e.label] = {"provider": c.provider, "model": c.model, "effort": c.effort}
    return out


def heldout_checks(base: Path) -> tuple[dict, list[str], list[str]]:
    """What a held-out batch shows before it runs: the facts for the session record, the reasons to refuse, and the
    warnings.

    The task folder must match its MANIFEST.sha256, or the batch is refused: one batch holds one version of the
    tasks. The systems' code and the task-authoring kit are compared with their git tags (``system-freeze``,
    ``heldout-freeze``), and the batch runs all the same whatever the comparison finds (Howie, Dec 4: a process rule
    warns and stamps instead of refusing). A difference is a warning that names the files that differ ("differs from
    the system-freeze tag in: ..."). A tag that is not in the repository (not created yet, or not fetched) is "not
    found": nothing is compared with it, which is no failed check (``tags_not_found``), and a warning says so. A tag
    that git cannot compare with for another reason is a warning as well. The facts record which files differ
    (``frozen_paths_changed``, ``kit_paths_changed``: [] when none, None when not known) and which tags were not found.
    The texts carry counts, tag names and repository files, never a task's name."""
    facts: dict = {"manifest_sha256": None, "frozen_paths_unchanged": None, "kit_unchanged_since_heldout_freeze": None,
                   "frozen_paths_changed": None, "kit_paths_changed": None, "tags_not_found": []}
    problems, warnings = [], []
    try:
        facts["manifest_sha256"] = provenance.verify_manifest(base)
    except ValueError as e:
        problems.append(f"task set: {e}")
    except OSError as e:
        problems.append(f"task set: the task folder could not be read ({type(e).__name__})")
    for key, names_key, check, tag, what, where in (
            ("frozen_paths_unchanged", "frozen_paths_changed", provenance.frozen_paths_unchanged, SYSTEM_TAG,
             "the systems' code", provenance.FROZEN_PATHS),
            ("kit_unchanged_since_heldout_freeze", "kit_paths_changed", provenance.kit_unchanged_since, HELDOUT_TAG,
             "the task-authoring kit", provenance.KIT_PATHS)):
        try:
            facts[key] = bool(check(tag))
        except provenance.TagNotFound:
            facts["tags_not_found"].append(tag)
            warnings.append(f"git tag {tag} not found (not created yet, or not fetched): {what} is not compared with it")
            continue
        except ValueError as e:
            warnings.append(f"git tag {tag}: {e}")
            continue
        facts[names_key] = [] if facts[key] else _changed_names(tag, where)
        if not facts[key]:
            names = facts[names_key]
            warnings.append(f"{what} differs from the {tag} tag" + (f" in: {_listed(names)}" if names else ""))
    return facts, problems, warnings


def verified(checks: Mapping) -> str:
    """The line that says what the checks of a held-out batch found: never "unchanged" for what differs or for
    what git could not compare, and "not found" for a tag that is not in the repository."""
    def state(ok: bool | None, what: str, tag: str) -> str:
        if ok is None and tag in (checks.get("tags_not_found") or ()):
            return f"{what} not compared: tag {tag} not found"
        return {True: f"{what} unchanged since {tag}", False: f"{what} DIFFERS from {tag}"}.get(
            ok, f"{what} not compared with {tag}")
    return (f"held-out batch: task manifest verified (sha256 {checks['manifest_sha256'][:12]}), "
            f"{state(checks['frozen_paths_unchanged'], 'system code', SYSTEM_TAG)}, "
            f"{state(checks['kit_unchanged_since_heldout_freeze'], 'authoring kit', HELDOUT_TAG)}")


def warn_provenance(warnings: Iterable[str], goes_on: str, record: str | None) -> None:
    """Print the warnings of ``heldout_checks`` loudly, before anything runs or is scored. ``goes_on`` says what the
    command does all the same ("The batch runs"); ``record`` says which entry of config.resolved.yaml keeps the
    warnings and the facts, None when the command writes none (a dry run, or nothing to run or score)."""
    warnings = list(warnings)
    for w in warnings:
        print(f"WARNING: held-out batch: {w}", flush=True)
    if warnings:
        kept = (f": {record} (frozen_paths_changed, kit_paths_changed, tags_not_found, provenance_warnings)" if record
                else "; nothing is recorded")
        print(f"{goes_on} all the same{kept}.", flush=True)


TASKS_CHANGED = "the task set changed since the first session of this batch (another MANIFEST.sha256)"


def manifest_changed(sessions: Iterable[Mapping], checks: Mapping) -> bool:
    """True when the task folder's manifest is not the one that the batch's first held-out session recorded.
    A manifest that could not be read is not a change: ``heldout_checks`` gives that its own reason."""
    digests = [s["manifest_sha256"] for s in sessions if s.get("manifest_sha256")]
    return bool(digests and checks.get("manifest_sha256") and digests[0] != checks["manifest_sha256"])


def _changed_names(tag: str, where: tuple[str, ...]) -> list[str] | None:
    """The files of the system or of the kit that differ from ``tag``; None when git cannot tell. These are
    repository files, never task files."""
    try:
        return provenance.changed_paths(tag, where)
    except ValueError:
        return None


def _listed(names: list[str], limit: int = 5) -> str:
    """``"a, b, c, d, e and 2 more"`` for a warning: the first ``limit`` names, and how many more the record holds."""
    more = f" and {len(names) - limit} more" if len(names) > limit else ""
    return f"{', '.join(names[:limit])}{more}"


def batch_conflicts(resolved: dict, cfg: dict, llm: dict[str, dict]) -> list[str]:
    """What this invocation would change in a batch that has already run: config keys, or a label's model."""
    if not resolved:
        return []
    changed = [k for k in BATCH_KEYS if resolved.get(k) != cfg.get(k)]
    sessions = resolved.get("sessions") or []
    first = (sessions[0].get("llm") or {}) if sessions else {}
    return changed + [f"the provider, model or effort of {label}" for label, now in llm.items()
                      if label in first and first[label] != now]


def runs_before(resolved: dict) -> int:
    """The largest ``runs`` an earlier session of the batch used; 0 when there was none."""
    seen = [resolved.get("runs")] + [s.get("runs") for s in resolved.get("sessions") or []]
    return max([int(r) for r in seen if isinstance(r, int)], default=0)


def first_runs(resolved: Mapping) -> int | None:
    """``runs`` of the batch's first session; None for a batch that has not run yet."""
    sessions = resolved.get("sessions") or []
    for value in (resolved.get("runs"), sessions[0].get("runs") if sessions else None):
        if isinstance(value, int):
            return value
    return None


def extended(resolved: Mapping, runs: int) -> bool:
    """True when the batch has, or with this command gets, more run indices than its first session had.

    The analysis plan (§2) extends the formal batch from run index 0 to three runs and keeps the extension
    unseen until the confirmatory data are locked: from the first extending session on, a held-out batch builds
    and prints no report, whatever ``runs`` a later command names.
    """
    first = first_runs(resolved)
    return first is not None and max(runs, runs_before(resolved)) > first


def snapshot(out: str | Path, runs: int) -> Path | None:
    """Copy the report as it stands to ``snapshots/runs<runs>/`` unless that folder exists; returns the folder
    when it was made.

    A resume with more runs rewrites summary.json, table.md and the figures from all rows. The snapshot keeps
    the numbers that were shown for the first ``runs`` runs, with the rows and the config that rebuild them
    (``--table <snapshot folder>``).
    """
    out = Path(out)
    dest = out / "snapshots" / f"runs{runs}"
    if dest.exists() or not (out / "summary.json").is_file():
        return None
    dest.mkdir(parents=True)
    for f in [out / n for n in SNAPSHOT_FILES if (out / n).is_file()] + sorted(out.glob("fig_*")):
        shutil.copy2(f, dest / f.name)
    return dest


def new_session(cfg: dict, llm: dict[str, dict], jobs: list[Job], heldout: bool, checks: dict,
                a: argparse.Namespace) -> dict:
    """The session entry of config.resolved.yaml as it stands before the first job."""
    cache, git = paths.cache_dir(), provenance.git_state()
    first = sum(j.attempt == 1 for j in jobs)
    session = {"started": datetime.now().isoformat(), "ended": None, "runs": int(cfg.get("runs", 1)),
               "workers": int(cfg.get("workers", 1)), "queued_first": first, "queued_reruns": len(jobs) - first,
               "llm": llm,
               "cli_version_start": provenance.cli_version() if _uses_cli(llm) else None, "cli_version_end": None,
               "git_commit": git["commit"], "git_dirty": git["dirty"], "cache_dir": show(cache),
               "cache_dir_from_env": "CLINFORMA_CACHE_DIR" in os.environ,
               "cache_entries_start": sum(1 for _ in cache.glob("*/*.json")) if cache.is_dir() else 0,
               "heldout": heldout, **checks}
    for key, value in (("only_systems", a.only_systems), ("only_tasks", a.only_tasks), ("force", a.force),
                       ("retry_exhausted", sum(j.retry_exhausted for j in jobs))):
        if value:
            session[key] = value
    return session


def _uses_cli(llm: dict[str, dict]) -> bool:
    return any(v["provider"] == "claude_code" for v in llm.values())


def session_notes(session: dict, earlier: list[dict], after: str | None = None) -> list[str]:
    """What the operator should know before the first job: the cache in use, the CLI, and settings that do not
    do what they seem to. ``after`` names the batch whose runs this one replays (config key ``after``)."""
    notes = [f"response cache: {session['cache_dir']}, {session['cache_entries_start']} entries at the start"]
    paired = {s.get("cache_dir") for s in read_resolved(RESULTS / after).get("sessions") or []} if after else set()
    if paired - {None} and session["cache_dir"] not in paired:
        notes.append(f"note: the response cache differs from the one batch {after} used ({', '.join(sorted(paired - {None}))}): "
                     "its runs cannot be replayed from here, so the runs of this batch will not be paired with them")
    if ENV_FILE.exists():
        from dotenv import dotenv_values

        in_file = dotenv_values(ENV_FILE)           # only the names are looked at
        for key in ("CLINFORMA_CACHE_DIR", "CLINFORMA_RUNS_DIR"):
            if key in in_file and key not in os.environ:
                notes.append(f"note: .env sets {key}, which has no effect: only the process environment is read "
                             "for it (clinforma.paths)")
    if _uses_cli(session["llm"]):
        now = session["cli_version_start"]
        notes.append(f"claude CLI: {now or 'not found'}")
        before = next((s.get("cli_version_end") or s.get("cli_version_start") for s in reversed(earlier)
                       if s.get("cli_version_start")), None)
        if before and before != now:
            notes.append(f"note: the claude CLI differs from the previous session: {before} -> {now}")
        if session["heldout"] and not os.environ.get("DISABLE_AUTOUPDATER"):
            notes.append("note: DISABLE_AUTOUPDATER is not set: the claude CLI may update itself during the batch")
    if session["heldout"] and session["git_dirty"]:
        notes.append("note: tracked files are modified: the commit alone does not identify this code")
    if session["heldout"] and not earlier and session["cache_entries_start"]:
        notes.append("note: the response cache is not empty: replies cached by earlier processes can be replayed "
                     "(attempts.jsonl counts them per attempt)")
    return notes


def guidance(count: Mapping[str, int], stop: str | None, where: str, blind: bool = False,
             heldout: bool = False) -> list[str]:
    """The closing lines: what the cells without a score mean, and what to do next. ``where`` is the batch folder.
    ``blind`` leaves out the lines that say how runs ended. For a ``heldout`` batch the attempt log, which names its
    tasks, is pointed out as a file for Howie's eyes only."""
    lines = []
    if count.get("crash_system") and not blind:
        lines.append("crash_system: the run died on an error of the system; it has no score row and counts as an "
                     "incorrect run.")
    if count.get("exhausted") and not blind:
        lines.append(f"exhausted: every attempt ended on an infrastructure failure ({failures.MAX_ATTEMPTS} in which the "
                     f"provider answered, or {failures.MAX_TOTAL_ATTEMPTS} in all); the cell has no score row and is not "
                     "run again by itself: the same command with --retry-exhausted runs it once more, and its attempt "
                     "and row are stamped retry_exhausted.")
    if count.get("unscored"):
        lines.append("unscored: the run ended but was not scored, and it is never run again. Score its saved state: "
                     f"python experiments/evaluate.py --score-unscored {where}")
    if stop == "provider_unavailable":
        log = f"{where}/attempts.jsonl" + (", which names held-out tasks: for Howie's eyes only" if heldout else "")
        lines.append(f"Stopped early; the error of each attempt is in {log}. Before the same command "
                     "resumes the batch, `python scripts/preflight.py` must get a live reply. An attempt in which "
                     f"the provider answers no model call does not use up one of a cell's {failures.MAX_ATTEMPTS}, but a "
                     f"cell gets no more than {failures.MAX_TOTAL_ATTEMPTS} attempts in all.")
    elif stop == "max_usd":
        lines.append("Stopped at MAX_USD. Raise it in .env, then run the same command again.")
    elif stop == "interrupted":
        lines.append("Stopped: interrupted from the keyboard. Run the same command again to resume.")
    elif count.get("rerun") or count.get("new"):
        lines.append("Run the same command again for the cells that are left.")
    return lines


# ---------------------------------------------------------------------------
# The command line
# ---------------------------------------------------------------------------

class _Parser(argparse.ArgumentParser):
    def error(self, message: str):      # argparse would exit with 2, which here means "provider unavailable"
        self.print_usage(sys.stderr)
        self.exit(EXIT_REFUSED, f"{self.prog}: error: {message}\n")


def refuse(title: str, reasons: Iterable[str] = ()) -> int:
    reasons = list(reasons)
    print(title + (":" if reasons else ""), flush=True)
    for reason in reasons:
        print(f"  - {reason}", flush=True)
    return EXIT_REFUSED


def rebuild_table(d: Path, per_task: bool, after_lock: bool = False, demo_preview: bool = False) -> int:
    """``--table``: write summary.json, table.md and the figures of a results folder again, and run nothing.

    The system order and the heading (the batch's name, which for a snapshot is not the folder's) come from the
    folder's config.resolved.yaml. For a held-out batch (``batch_is_heldout``) the per-task matrix is left out.
    Which correctness the folder holds decides the rest (``fulldata.check``, analysis plan §3): a folder that
    ``fullscore apply`` wrote gets its report unstamped; a held-out folder that is not scored on the full data is
    refused unless ``demo_preview``; any other report is stamped as a preview, and a held-out preview gets no
    figure (a figure cannot carry the stamp). A held-out folder that holds run index 1 or 2 and whose confirmatory
    data are not locked yet, without a ``lock.json`` that gives R (``lock.needs_lock``), gets the exploratory report
    of ``exploratory_report``, stamped ``BEFORE_LOCK`` and with a WARNING: analysis plan §2 builds no table that
    includes those run indices before the lock, and a process rule warns and stamps instead of refusing (Howie,
    Dec 4). ``after_lock`` (the option ``--after-lock``) is still accepted and changes nothing: the lock is what
    ``lock.json`` records. Once it gives R, a folder that holds cells at run index R or above is refused
    (``beyond_r``: they are not used, and the report would count them). While a runner is at work on the folder its
    rows and attempts are still changing, so the table waits (refused).
    """
    if not d.is_dir():
        return refuse(f"no results folder {show(d)}")
    with ExitStack() as cleanup:        # the folder's runner lock, held while the table is built
        busy = BatchLock(d)
        if not busy.acquire():
            return refuse(BUSY.format(out=show(d)))
        cleanup.callback(busy.release)
        return _rebuild_table(d, per_task, demo_preview)


def _rebuild_table(d: Path, per_task: bool, demo_preview: bool) -> int:
    rows, resolved = load_rows(d), read_resolved(d)
    order = [it if isinstance(it, str) else it.get("label") or it.get("system") for it in resolved.get("systems") or []]
    heldout = batch_is_heldout(resolved, rows)
    try:
        stamp = fulldata.check(d, rows, heldout=heldout, demo_preview=demo_preview)
    except fulldata.DemoPreviewRefused as e:
        return refuse(f"refused: {e}")
    title = str(resolved.get("name") or d.name)
    if needs_lock(d, heldout, rows):    # before the lock: built all the same, and stamped exploratory
        summary = exploratory_report(d, rows, order or None, per_task or not heldout, title, stamp)
        print(before_lock_stamped(markdown(summary, title), stamp))
        for note in write_cells(d, resolved_grid(resolved), resolved.get("after")):
            print(note, flush=True)
        print(BEFORE_LOCK_WARNING.format(why=lock_first(d)), flush=True)
        return EXIT_OK
    r, beyond = beyond_lock(d, rows)
    if beyond:                          # the report counts every row and attempt of the folder
        return refuse(beyond_r(d, r, beyond))
    summary = write_report(d, order=order or None, per_task=per_task or not heldout, title=title,
                           figures=not (heldout and stamp))
    stamp_report(d, stamp)
    print(stamped(markdown(summary, title), stamp))
    for note in write_cells(d, resolved_grid(resolved), resolved.get("after")):
        print(note, flush=True)
    if r is not None and r < MAX_RUNS:
        print(f"Note: R = {r} (lock.json): run indices {r} and above are not used (analysis plan §2).", flush=True)
    return EXIT_OK


BEFORE_LOCK = ("Before the lock: exploratory. The confirmatory data of this held-out batch are not locked (no lock.json "
               "that gives R), and this table includes run index 1 or 2, whose score rows analysis plan §2 reads only "
               "after the lock. It is no result of the batch: the tables are built once, after the lock.")
"""The stamp in the header of the table that ``--table`` builds before the lock (``exploratory_report``)."""

BEFORE_LOCK_WARNING = ("WARNING: {why} The table is built all the same (Howie, Dec 4: a process rule warns and stamps "
                       "instead of refusing), as an exploratory one: table.md, summary.json (\"before_lock\") and the "
                       "table above carry the stamp \"Before the lock: exploratory.\", and no figure is drawn.")


def before_lock_stamped(text: str, stamp: str | None) -> str:
    """``text``, a table that starts with ``stamp`` when that is not None (``report.markdown``), with ``BEFORE_LOCK``
    in its header: after the preview stamp, which stays the first line, and before the rest."""
    if stamp is not None and text.startswith(stamp):
        rest = text[len(stamp):].lstrip("\n")
        return f"{stamp}\n\n{BEFORE_LOCK}\n\n{rest}"
    return f"{BEFORE_LOCK}\n\n{text}"


def exploratory_report(d: Path, rows: list[dict], order: list[str] | None, per_task: bool, title: str,
                       stamp: str | None) -> dict:
    """The report of a held-out folder that holds run index 1 or 2 before its lock (``lock.needs_lock``), which
    ``--table`` builds all the same (Howie, Dec 4: a process rule warns and stamps instead of refusing); returns
    the summary.

    It is what ``report.write_report`` writes for a folder without a lock (every row of the folder and its crashed
    cells: ``lock.confirmatory_rows`` keeps them all before the lock), with two differences. ``BEFORE_LOCK`` is in
    the header of table.md (``before_lock_stamped``) and is summary.json's ``before_lock``, after ``preview``
    (``stamp``: ``fulldata.check``'s answer, already checked by the caller). And no figure is drawn, since a figure
    cannot carry the stamp. ``write_report`` itself still refuses the folder (``lock.LockRefused``) for its other
    callers: the batch runner, ``rescore`` and ``fullscore apply``.
    """
    crashed = crashed_runs(d, rows)
    summary = {"preview": stamp, "before_lock": BEFORE_LOCK, **summarize(rows, order, crashed)}
    (d / "summary.json").write_text(json.dumps(summary, indent=1, default=str))
    md = markdown(summary, title)
    if per_task and (rows or crashed):
        md += "\n### Per task\n\n" + per_task_markdown(rows + crashed, summary["labels"])
    (d / "table.md").write_text(before_lock_stamped(md, stamp))
    return summary


def beyond_r(d: Path, r: int, n: int) -> str:
    """The refusal of ``--table`` on a locked folder that holds cells at run index R or above, or rows and attempts
    from after the lock (``lock.beyond_lock``: attempts that ended after the time of the lock or were made after it,
    and rows scored after it, stamped ``after_lock``): none is used (analysis plan §2), and the report would count
    them. ``rescore --runs R`` writes the copy without them. Counts and folders only, so it is shown for any batch."""
    b = show(d)
    return (f"refused: {b}/lock.json gives R = {r}: cells with a run index of {r} or more are not used (analysis plan "
            "§2), nor are attempts that ended after the time of the lock or were made after it, nor rows scored "
            f"after it (stamped after_lock), and this folder holds {n} score row(s) or attempt(s) of those, which its "
            f"table would count. A copy without them: python -m clinforma.eval.rescore {b} --out {b}-r --runs {r}; "
            "the full-data scoring and --table start from that folder.")


BUSY = ("another runner is working on {out}, or a run that it started is still going: wait until it has ended, "
        "then run the same command again")


def heldout_no_report(out: Path, resolved: Mapping, beyond: bool) -> str:
    """Why a session of a held-out batch builds and prints no report, and what turns its rows into one: the rows hold
    correctness on the demo data, and held-out results are reported on full MIMIC-IV (analysis plan §3). Beyond the
    runs of its first session the later run indices also stay unseen until the confirmatory data are locked (§2):
    their score rows are not read before it, so until then the commands score run index 0 alone (``--runs 1``),
    and no preview on the demo data is offered."""
    b = show(out)
    if not beyond:
        return "No report is built or printed for a held-out batch. " + fulldata.refusal(b)
    return ("No report is built or printed for a held-out batch. "
            f"{b} holds correctness on the demo data only, and held-out results are reported on full MIMIC-IV "
            f"(analysis plan §3). This batch also goes beyond the {first_runs(resolved)} run(s) of its first session: "
            "the later runs stay unseen until the confirmatory data are locked (analysis plan §2), and their score "
            "rows are not read before it. Until the lock, take run index 0 alone to the full data: python -m "
            f"clinforma.eval.rescore {b} --out {b}-r0 --runs 1; python -m clinforma.eval.fullscore export {b}-r0 "
            f"--runs 1 --out results/fullscore/{out.name}-r0 ({fulldata.HELDOUT_EXPORT}); labels and compare on the "
            "cluster (scripts/downstream/README.md, \"Full-data scoring\"); then python -m clinforma.eval.fullscore "
            "apply "
            f"{b}-r0 --scores <scores file> --out {b}-r0-full. The tables over the later runs are built once, after "
            f"the lock: python -m clinforma.eval.lock {b} --reference-check <folder of scripts/reference_check.py> "
            "writes lock.json once every cell is settled and the check is closed (on Dec 12, 23:59 at the latest).")


LOCKED_WARNING = ("WARNING: {out} is locked ({lock}, {at}): the confirmatory data are fixed, and the analysis plan (§2) "
                  "runs, reruns and scores nothing after the lock. This command goes on all the same (Howie, Dec 4): "
                  "{what}")
RUN_AFTER_LOCK = ("the attempts it starts, and their rows, are stamped after_lock; they end after the time of the lock, "
                  "so the lock leaves them out of the confirmatory data.")
SCORE_AFTER_LOCK = ("the rows it scores are stamped after_lock and stay outside the confirmatory data: their runs "
                    "ended before the lock, but its R and counts were taken without these rows, so the tables and "
                    "analyses of the locked batch leave them out.")


CUTOFF_WARNING = ("WARNING: Dec 12, 23:59 (New York) has passed: the confirmatory data are locked by then at the latest "
                  "(analysis plan §2). The batch runs all the same: the attempts that start now, and their rows, are "
                  "stamped after_cutoff, and an attempt that ends after the time of the lock is outside the "
                  "confirmatory data (the lock leaves it out with its row).")


RETRY_EXHAUSTED_WARNING = (f"WARNING: {{flags}}: {{n}}cells that are out of attempts ({failures.MAX_ATTEMPTS} in which "
                           f"the provider answered, or {failures.MAX_TOTAL_ATTEMPTS} in all) are run once more (Howie, "
                           "Dec 4: a limit on retries warns and stamps). Their attempts and rows are stamped "
                           "retry_exhausted.")
"""The warning of a command that runs cells out of attempts again; ``flags``: the options that do it (``--force``,
``--retry-exhausted``, or both), ``n``: how many, with a space, or "" between the two locks of a held-out batch."""


def past_deadline() -> bool:
    """True once Dec 12, 23:59 (New York, ``lock.LATEST``) has passed by the clock of the lock (``lock.clock``): an
    attempt of a held-out batch that starts after it is stamped ``after_cutoff``."""
    return data_lock.clock() > data_lock.LATEST


def locked_warning(out: Path, what: str) -> bool:
    """Print the warning of a command that runs, reruns or scores in a locked batch folder (``what``: how its output
    is stamped); True when the folder is locked (``lock.read_lock``), False when it is not and nothing is printed."""
    info = read_lock(out)
    if info is None:
        return False
    print(LOCKED_WARNING.format(out=show(out), lock="lock.json", at=info.get("locked_at", "time unknown"), what=what),
          flush=True)
    return True


def run_batch(a: argparse.Namespace) -> int:
    with ExitStack() as cleanup:        # releases the batch folder's lock however the command ends
        return _run_batch(a, cleanup)


def _run_batch(a: argparse.Namespace, cleanup: ExitStack) -> int:
    cfg = yaml.safe_load(Path(a.config).read_text())
    for k, v in (("name", a.name), ("task_set", a.task_set), ("runs", a.runs), ("workers", a.workers)):
        if v is not None:
            cfg[k] = v
    all_entries = parse_systems(cfg["systems"])
    entries = [e for e in all_entries if not a.only_systems or e.label in a.only_systems]
    base, all_tasks = task_base(cfg["task_set"]), task_dirs(cfg["task_set"])
    heldout = is_heldout(base) or any(is_heldout(t) for t in all_tasks)
    tasks = [t for t in all_tasks if not a.only_tasks or t.name in a.only_tasks]
    out, runs = RESULTS / cfg["name"], int(cfg.get("runs", 1))
    lock, existed = BatchLock(out), out.is_dir()
    if existed and not a.dry_run:       # before the folder's records are read: the plan must rest on settled records
        if not lock.acquire():
            return refuse(BUSY.format(out=show(out)))
        cleanup.callback(lock.release)
    after_lock = locked_warning(out, RUN_AFTER_LOCK)    # the lock warns and stamps (Howie, Dec 4)
    late = heldout and past_deadline()  # the lock is on Dec 12, 23:59 at the latest, written or not (plan §2)
    if late:                            # a date warns and stamps (Howie, Dec 4)
        print(CUTOFF_WARNING, flush=True)
    resolved, rows = read_resolved(out), load_rows(out)
    if batch_is_heldout(resolved, rows) and not heldout:
        # without this, development rows would be appended to the held-out scores and the per-task matrix,
        # with the held-out task names, would be written into table.md
        return refuse(f"{show(out)} holds a held-out batch, but the task set of this command is not held-out: "
                      "add --task-set heldout, or use another --name")
    if heldout and a.force:             # a process rule: it warns and stamps (Howie, Dec 4)
        print("WARNING: --force on a held-out batch: every cell is run again, the scored ones too, and a cell's latest "
              "row replaces its earlier one in every table. The attempts and rows of this session are stamped "
              "forced. Cells that ended on an infrastructure failure are run again by the same command without "
              "--force.", flush=True)
    begun = runs_before(resolved)
    if begun > runs:        # the batch's run indices: a command that names fewer leaves none of them out
        print(f"note: this batch has run indices 0 to {begun - 1} (runs {begun} in an earlier session), and all of "
              f"them are planned, not only the {runs} that this command names", flush=True)
        runs = cfg["runs"] = begun

    attempts = load_attempts(out)
    jobs, states = plan_jobs(entries, tasks, runs, rows, attempts, force=a.force, retry_exhausted=a.retry_exhausted)
    waiting: set[tuple] = set()
    if cfg.get("after"):
        jobs, held_back = split_after(jobs, load_rows(RESULTS / cfg["after"]))
        waiting = {(j.entry.label, j.task_id, j.run_index) for j in held_back}
        if held_back:
            print(f"{len(held_back)} runs wait: their paired run is not yet scored in {show(RESULTS / cfg['after'])} "
                  "(config key 'after'); run that batch first", flush=True)
    # No report: asked for, or a held-out batch, whose rows hold demo-based correctness (analysis plan §3) and,
    # beyond the runs of its first session, run indices that stay unseen until the lock (analysis plan §2).
    beyond = heldout and extended(resolved, runs)
    no_report = a.no_report or heldout
    # Counts only for a held-out batch, never a task. During run 0 they are by class, so that a cell that is run again
    # and again shows; once the batch holds run index 1 or 2 (the extension between the two locks, or a first session
    # that already names more runs) only how many cells are settled (analysis plan §2). ``runs`` is at least every run
    # index the batch has begun (``runs_before``, above).
    blind = heldout and (beyond or runs > 1)
    first, count = sum(j.attempt == 1 for j in jobs), Counter(states.values())
    done = (f"{sum(count[s] for s in SETTLED_STATES)} cells already settled" if blind     # scored or crashed: one number
            else f"{count['scored']} cells already scored")
    print(f"{len(jobs)} runs to do: {first} first attempts, {len(jobs) - first} reruns ({done}) -> {show(out)}",
          flush=True)
    queued = {(j.entry.label, j.task_id, j.run_index) for j in jobs}
    alone = Counter(s for c, s in states.items() if s in failures.NEVER_RERUN + ("exhausted",) and c not in queued)
    if alone and not blind:             # what --force or --retry-exhausted runs again is not among them
        print(f"cells without a score that are not run again: {_counts(alone, ('crash_system', 'exhausted', 'unscored'))}",
              flush=True)
    retried = sum(j.retry_exhausted for j in jobs)
    if retried:             # a limit on retries warns and stamps (Howie, Dec 4); between the locks: no count
        flags = " and ".join(flag for flag, on in (("--force", a.force), ("--retry-exhausted", a.retry_exhausted)) if on)
        print(RETRY_EXHAUSTED_WARNING.format(flags=flags, n="" if blind else f"{retried} "), flush=True)
    elif a.retry_exhausted and not blind:
        print("note: --retry-exhausted: no cell is out of attempts", flush=True)
    by_cell = attempts_by_cell(attempts)
    last = sum(failures.attempts_left(uninterrupted(by_cell.get((j.entry.label, j.task_id, j.run_index), []))) == 1
               for j in jobs)
    if last and not a.force:
        print(f"{last} queued cells are on their last attempt (a cell gets {failures.MAX_ATTEMPTS} in which the provider "
              f"answers, and {failures.MAX_TOTAL_ATTEMPTS} in all)", flush=True)

    earlier = resolved.get("sessions") or []
    try:
        llm = resolved_llm(entries, cfg)
    except ValueError as e:
        return refuse(str(e))
    conflicts = batch_conflicts(resolved, cfg, llm)
    checks: dict = {}
    warned: list[str] = []
    if heldout:
        checks, problems, warned = heldout_checks(base)
        if manifest_changed(earlier, checks):
            problems.append(f"{TASKS_CHANGED}; one batch must not mix task versions: use a new --name")
        problems += [f"{c} differs from the first session of this batch" for c in conflicts]
        if problems:
            return refuse("held-out batch refused", problems)
        print(verified(checks), flush=True)
        recorded = bool(jobs) and not a.dry_run         # a session entry is written before the first job
        warn_provenance(warned, "The batch would run" if a.dry_run else "The batch runs" if jobs else "This command goes on",
                        "the session entry of config.resolved.yaml records it" if recorded else None)
    elif conflicts:
        print(f"note: the config differs from the first session of this batch: {', '.join(conflicts)}", flush=True)
    if a.dry_run:
        if not heldout:
            for j in jobs:
                print(f"  {j.entry.label} {j.task_id} r{j.run_index}" + (f" (attempt {j.attempt})" if j.attempt > 1 else "")
                      + (" retry_exhausted" if j.retry_exhausted else ""))
        return EXIT_OK

    stop, session = None, None
    if jobs:
        out.mkdir(parents=True, exist_ok=True)
        if not existed:                 # a new batch: nobody else may have started it since the plan was made
            if not lock.acquire():
                return refuse(BUSY.format(out=show(out)))
            cleanup.callback(lock.release)
            if load_attempts(out) or load_rows(out):
                return refuse(BUSY.format(out=show(out)))
        cut = set_aside_cut_row(out)
        before = runs_before(resolved)
        kept = snapshot(out, before) if 0 < before < runs else None
        if kept:
            print(f"runs raised from {before} to {runs}: the report so far is kept in {show(kept)}", flush=True)
        session = new_session(cfg, llm, jobs, heldout, checks, a)
        if warned:
            session["provenance_warnings"] = warned
        if after_lock:
            session["after_lock"] = True
        if cut is not None:
            session["scores_line_set_aside"] = cut
        resolved = resolved or {**cfg, "started": session["started"]}
        resolved["sessions"] = earlier + [session]
        write_resolved(out, resolved)
        for note in session_notes(session, earlier, cfg.get("after")):
            print(note, flush=True)

        runner = Runner(cfg, out, heldout, attempts, session=len(earlier) + 1, total=len(jobs), forced=a.force,
                        lock_fd=lock.fd, blind=blind, cutoff_warned=late, after_lock=after_lock)
        errors = run_all(runner, jobs, int(cfg.get("workers", 1)))
        stop = runner.stop
        if errors:      # a bug or a full disk in the runner itself; the names stay out of a held-out batch's output
            print(f"{len(errors)} attempts could not be recorded: " + ", ".join(sorted(
                {type(e).__name__ if heldout else repr(e) for e in errors})), flush=True)
            stop = stop or "runner_error"
        _, states = plan_jobs(entries, tasks, runs, load_rows(out), load_attempts(out))
        mine = [r for r in load_attempts(out) if r.get("session") == len(earlier) + 1]
        session.update(ended=datetime.now().isoformat(), stop=stop, exit_code=exit_code(stop, states, waiting),
                       attempts={c: runner.tally[c] for c in failures.CLASSES if runner.tally[c]},
                       first_attempts=sum(r.get("attempt") == 1 for r in mine),
                       first_attempts_replaying_cache=sum(
                           r.get("attempt") == 1 and (r.get("calls_cached_cross_run") or 0) > 0 for r in mine))
        if any(r.get("after_cutoff") for r in mine):
            session["attempts_after_cutoff"] = sum(bool(r.get("after_cutoff")) for r in mine)
        if _uses_cli(llm):
            session["cli_version_end"] = provenance.cli_version()
        if heldout:
            facts, problems, warned_end = heldout_checks(base)
            session["checks_at_end"] = ("same" if facts == checks and not problems
                                        else {**facts, "problems": problems + warned_end})
        write_resolved(out, resolved)

    if no_report and not heldout:
        print(f"\nNo report is built or printed (--no-report). To build it: "
              f"python experiments/evaluate.py --table {show(out)}", flush=True)
    elif no_report:
        print("\n" + heldout_no_report(out, resolved, beyond), flush=True)
    elif out.is_dir():
        summary = write_report(out, order=[e.label for e in all_entries], per_task=a.per_task or not heldout)
        stamp = fulldata.check(out, load_rows(out), demo_preview=True)     # a session's rows are demo-based
        stamp_report(out, stamp)
        print("\n" + stamped(markdown(summary, cfg["name"]), stamp))
        grid = (all_entries, all_tasks, max(runs, runs_before(resolved)))
        for note in write_cells(out, grid, cfg.get("after")):
            print(note, flush=True)
    if session:
        print("attempts this session: " + (settled_counts(session["attempts"], SETTLED_CLASSES) if blind
                                           else _counts(session["attempts"])), flush=True)
        if session["cli_version_end"] != session["cli_version_start"]:
            print(f"note: the claude CLI changed during this session: {session['cli_version_start']} -> "
                  f"{session['cli_version_end']}", flush=True)
        if cfg.get("after"):                # here a replay is the design: it is what pairs the two batches
            print(f"paired with {cfg['after']}: {session['first_attempts_replaying_cache']} of {session['first_attempts']} "
                  "first attempts replayed replies from the response cache", flush=True)
        elif session["first_attempts_replaying_cache"]:
            print(f"note: {session['first_attempts_replaying_cache']} first attempts replayed model replies that an "
                  "earlier process had cached (attempts.jsonl: calls_cached_cross_run)", flush=True)
        set_aside = sum(r.get("cache_entries_set_aside") or 0 for r in mine)
        if set_aside:
            print(f"note: {set_aside} response-cache entries that held a provider limit message were set aside "
                  f"(renamed to *.json{LIMIT_REPLY_SUFFIX}), so that the reruns ask the provider again", flush=True)
        if session.get("checks_at_end", "same") != "same":
            print("WARNING: the provenance checks of this held-out batch give another answer at the end of the session: "
                  + "; ".join(session["checks_at_end"]["problems"] or ["the task manifest changed"]), flush=True)
    count = Counter("waiting" if c in waiting else s for c, s in states.items())
    print("cells: " + (settled_counts(count, SETTLED_STATES) if blind else _counts(count, CELL_STATES)), flush=True)
    for line in guidance(count, stop, show(out), blind, heldout):
        print(line, flush=True)
    return exit_code(stop, states, waiting)


# ---------------------------------------------------------------------------
# Runs that ended but were not scored
# ---------------------------------------------------------------------------

def score_saved(run_dir: Path, task_dir: Path, score_out: Path) -> None:
    """Score one saved run the way ``clinforma.run`` does when a run ends: from ``<run_dir>/state.json`` and the
    task folder. Writes ``<run_dir>/score.json`` (with the per-patient details) and ``score_out`` (without)."""
    from clinforma.eval.check_task import load_task
    from clinforma.eval.scorer import score_run

    score = score_run(load_task(task_dir), RunState.load(run_dir))
    (Path(run_dir) / "score.json").write_text(score.model_dump_json(indent=1))
    Path(score_out).parent.mkdir(parents=True, exist_ok=True)
    Path(score_out).write_text(score.model_dump_json(indent=1, exclude={"details"}))


def score_command(run_dir: Path, task_dir: Path, score_out: Path) -> list[str]:
    """The process that scores one saved state (``score_saved``). A process of its own, so that everything the
    scorer prints goes to a log (for a held-out task it must not reach the terminal) and an error in it ends
    that one scoring only."""
    return [sys.executable, str(ROOT / "experiments" / "evaluate.py"), "--score-saved", str(run_dir), str(task_dir),
            str(score_out)]


def unscored_attempts(states: Mapping[tuple, str], attempts: Iterable[dict]) -> list[dict]:
    """The attempt record that left each unscored cell without a score, in the order of ``states``."""
    by_cell = attempts_by_cell(attempts)
    return [uninterrupted(by_cell[cell])[-1] for cell, state in states.items() if state == "unscored"]


NO_SAVED_STATE = "no saved state (its run folder is gone)"


def score_later(out: Path, rec: Mapping, entry: SystemEntry, task_dir: Path, task_set: str,
                stamps: Mapping | None = None) -> tuple[dict | None, str]:
    """Score the saved state of one unscored attempt and append its row to scores.jsonl.

    Returns the row and its class, or None and the reason when the state could not be scored (``NO_SAVED_STATE``,
    or that the scoring failed, with its log). The row is the one the run's own process would have written: it
    carries that attempt's number, return code and stamps (``STAMPS``: forced, after_cutoff, after_lock,
    retry_exhausted), the class of how the run ended (complete, budget or system_error), and ``scored_later``, the
    time of this scoring. Only the score that this scoring wrote for this run is taken. ``stamps``, those of this
    scoring, go on the row as well (``after_lock`` in a locked folder).
    """
    label, task_id, run_index = cell_of(rec)
    run_dir = paths.runs_dir() / str(rec.get("run_id")) if rec.get("run_id") else None
    if run_dir is None or not (run_dir / "state.json").is_file():
        return None, NO_SAVED_STATE
    name = f"{label}__{task_id}__r{run_index}.a{rec.get('attempt')}"
    score_out, log = out / "scores" / f"{name}.json", out / "logs" / f"{name}.score.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    _keep_aside(log)
    score_out.unlink(missing_ok=True)       # whatever an earlier scoring left there is not this one's result
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src") + os.pathsep + os.environ.get("PYTHONPATH", "")}
    with open(log, "x") as lf:
        try:
            subprocess.run(score_command(run_dir, task_dir, score_out), cwd=ROOT, env=env, stdout=lf,
                           stderr=subprocess.STDOUT)
        except OSError as e:
            lf.write(f"the scoring could not be started: {type(e).__name__}: {e}\n")
    row = _read_json(score_out)
    cls = failures.classify(row, failures.read_run_end(run_dir)) if row and row.get("run_id") == run_dir.name else None
    if cls not in failures.KEPT:
        return None, f"the scoring failed (log {show(log)})"
    marks = {**{k: True for k in STAMPS if rec.get(k)}, **(stamps or {})}      # the attempt's, then this scoring's
    row.update(label=entry.label, task_set=task_set, returncode=rec.get("returncode"), attempt=rec.get("attempt"),
               failure_class=cls, scored_later=datetime.now().isoformat(), **marks)
    if entry.user:
        row["user"] = entry.user
    if entry.notes:
        row["notes"] = entry.notes
    _append(out / "scores.jsonl", row)
    return row, cls


def score_unscored(d: Path) -> int:
    """``--score-unscored``: score the saved state of every unscored cell of a batch folder. No system runs.

    The run of an unscored cell ended, but its process died before the score was written (it was killed, or the
    scoring raised). The analysis plan (§9) scores such a run from its saved state and never runs it again. No
    attempt is made, so attempts.jsonl stays as it is; config.resolved.yaml gets one ``scored_later`` entry per
    call that scored a cell or set a cut last line of scores.jsonl aside (time, git commit, the line's number, and
    for a held-out batch the checks). A held-out batch must pass
    the checks of a session first, and only counts are printed for it. No report is built here; the last line says
    what comes next (``after_scoring``).
    """
    with ExitStack() as cleanup:        # releases the batch folder's lock however the command ends
        return _score_unscored(d, cleanup)


def _score_unscored(d: Path, cleanup: ExitStack) -> int:
    if not d.is_dir():
        return refuse(f"no results folder {show(d)}")
    lock = BatchLock(d)
    if not lock.acquire():
        return refuse(BUSY.format(out=show(d)))
    cleanup.callback(lock.release)
    after_lock = locked_warning(d, SCORE_AFTER_LOCK)      # the lock warns and stamps (Howie, Dec 4)
    stamps = {"after_lock": True} if after_lock else {}
    resolved, rows, attempts = read_resolved(d), load_rows(d), load_attempts(d)
    grid = resolved_grid(resolved)
    if grid is None:
        return refuse(f"{show(d / 'config.resolved.yaml')} does not give the batch's systems, task folder and runs, "
                      "so its unscored cells are not known")
    entries, tasks, runs = grid
    heldout, checks, warned = batch_is_heldout(resolved, rows), {}, []
    if heldout:
        checks, problems, warned = heldout_checks(task_base(resolved["task_set"]))
        if manifest_changed(resolved.get("sessions") or [], checks):
            problems.append(f"{TASKS_CHANGED}; the saved runs must be scored against the tasks they ran on")
        if problems:
            return refuse("held-out batch refused", problems)
    _, states = plan_jobs(entries, tasks, runs, rows, attempts)
    todo, scored, stateless = unscored_attempts(states, attempts), 0, 0
    # the scored_later entry is written when a cell is scored (or a cut line set aside), never with nothing to score
    warn_provenance(warned, "The scoring goes on" if todo else "This command goes on",
                    "if a cell is scored, the scored_later entry of config.resolved.yaml records it" if todo else None)
    cut = set_aside_cut_row(d) if todo else None
    by_label, by_task = {e.label: e for e in entries}, {t.name: t for t in tasks}
    for rec in todo:
        label, task_id, run_index = cell_of(rec)
        row, note = score_later(d, rec, by_label[label], by_task[task_id], resolved["task_set"], stamps)
        scored += row is not None
        stateless += note == NO_SAVED_STATE
        if not heldout:                 # counts only for a held-out batch: no task, no outcome
            print(f"  {label} {task_id} r{run_index} (attempt {rec.get('attempt')}): "
                  + (note if row else f"not scored: {note}"), flush=True)
    if scored or cut is not None:
        git = provenance.git_state()
        entry = {"at": datetime.now().isoformat(), "cells": len(todo), "scored": scored, "git_commit": git["commit"],
                 "git_dirty": git["dirty"], **checks}
        if warned:
            entry["provenance_warnings"] = warned
        entry.update(stamps)
        if cut is not None:
            entry["scores_line_set_aside"] = cut
        resolved.setdefault("scored_later", []).append(entry)
        write_resolved(d, resolved)
    left = len(todo) - scored
    why = (f" ({stateless} without a saved state, {left - stateless} whose scoring failed: see "
           f"{show(d / 'logs')}/*.score.log)") if left else ""
    print(f"unscored cells: {len(todo)}; scored from the saved state: {scored}; left: {left}{why}", flush=True)
    if scored:
        print(after_scoring(d, heldout), flush=True)
    return EXIT_INCOMPLETE if left else EXIT_OK


def after_scoring(d: Path, heldout: bool) -> str:
    """What follows a ``--score-unscored`` that scored a cell. A development batch rebuilds its report with
    ``--table`` (the batch's own command does too). A held-out batch builds no report on the demo data (analysis
    plan §3); one that holds run index 1 or 2 is locked next (§2), and the lock waits for this scoring once Dec 12,
    23:59 has passed. In a locked folder the rows scored are stamped ``after_lock`` and outside the confirmatory
    data: ``--table`` refuses the folder while it holds them (``lock.beyond_lock``), so the line names the copy
    without them (``rescore --runs R``), or how to write the lock again when its ``lock.json`` gives no R (until
    then a table that needs no lock, such as that of a development folder, counts them: ``lock.confirmatory_rows``
    keeps every row)."""
    b = show(d)
    if read_lock(d) is not None:            # scored after the lock: outside the confirmatory data
        text = ("No report is built here: held-out results are reported on full MIMIC-IV (analysis plan §3). "
                if heldout else "")
        r = data_lock.lock_r(d)
        if r is None:
            return (f"{text}The rows scored here are stamped after_lock: the lock leaves them out of the confirmatory "
                    f"data once it gives R. {lock_first(d)}")
        return (f"{text}The rows scored here are stamped after_lock: the lock fixed the confirmatory data without them "
                "(analysis plan §2), and the tables and analyses of the batch leave them out. The copy without them, "
                f"from which the full-data scoring and the report start: python -m clinforma.eval.rescore {b} --out "
                f"{b}-r --runs {r}.")
    if not heldout:
        return (f"The report is not rebuilt here: python experiments/evaluate.py --table {b} rebuilds it, and so does "
                "the batch's own command when it is run again.")
    text = "No report is built here: held-out results are reported on full MIMIC-IV (analysis plan §3)."
    if later_runs(d):
        text += (" The confirmatory data are locked once every cell is settled (analysis plan §2): python -m "
                 f"clinforma.eval.lock {b} --reference-check <folder of scripts/reference_check.py>.")
    return text


def main(argv: list[str] | None = None) -> int:
    ap = _Parser(description=__doc__.splitlines()[0],
                 epilog="Exit codes: 0 every cell is settled; 1 cells are left or the batch stopped at MAX_USD or on "
                        "Ctrl-C (run the same command again); 2 the provider looks unavailable (resume once "
                        "scripts/preflight.py gets a live reply); 3 refused before anything ran.")
    ap.add_argument("--config", default=str(ROOT / "experiments" / "config.yaml"))
    ap.add_argument("--name", help="results/eval/<name> (default: the config's name)")
    ap.add_argument("--task-set", help="dev | heldout | a folder of task folders")
    ap.add_argument("--runs", type=int)
    ap.add_argument("--workers", type=int)
    ap.add_argument("--only-systems", nargs="+", help="run only these system labels")
    ap.add_argument("--only-tasks", nargs="+", help="run only these task ids")
    ap.add_argument("--force", action="store_true",
                    help="run every cell again, also the scored ones; the attempts and rows are stamped forced "
                         "(a held-out batch: with a warning)")
    ap.add_argument("--retry-exhausted", action="store_true",
                    help="also run every cell that is out of attempts (exhausted) once more, with a warning; its "
                         "attempt and row are stamped retry_exhausted")
    ap.add_argument("--dry-run", action="store_true", help="list the jobs (counts only for held-out tasks)")
    ap.add_argument("--per-task", action="store_true",
                    help="add the task x system matrix to table.md (always on for dev tasks)")
    ap.add_argument("--no-report", action="store_true",
                    help="do not build or print summary.json, table.md and the figures after this session "
                         "(automatic for a held-out batch, which shows counts only: by class during run 0, and only "
                         "how many cells are settled once it runs more run indices than in its first session)")
    ap.add_argument("--table", help="rebuild table.md / summary.json for this results folder and exit")
    ap.add_argument("--after-lock", action="store_true",
                    help="with --table: accepted for older notes and changes nothing. Until lock.json is in a held-out "
                         "folder that holds run index 1 or 2 (python -m clinforma.eval.lock), its table is exploratory "
                         "and stamped so")
    ap.add_argument(fulldata.PREVIEW_OPTION, action="store_true", dest="demo_preview",
                    help="with --table: build the report of a held-out folder that is not scored on the full data, "
                         "as a preview (stamped, no figures; analysis plan §3)")
    ap.add_argument("--score-unscored", metavar="FOLDER",
                    help="score the saved state of every unscored cell of this results folder (a run that ended, "
                         "but whose process died before its score was written) and exit; no system runs")
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["--score-saved"]:   # the process that --score-unscored starts for one saved state. It is not an
        if len(argv) != 4:              # option of the parser: whatever goes wrong here, no batch starts in its place
            ap.error("--score-saved takes RUN_DIR TASK_DIR SCORE_OUT and nothing else")
        score_saved(*map(Path, argv[1:]))
        return EXIT_OK
    a = ap.parse_args(argv)
    try:
        if a.score_unscored:
            return score_unscored(Path(a.score_unscored))
        if a.table:
            return rebuild_table(Path(a.table), a.per_task, a.after_lock, a.demo_preview)
        return run_batch(a)
    except SystemExit as e:             # a config that cannot be run (parse_systems, task_dirs, read_resolved)
        if not isinstance(e.code, str):
            raise
        return refuse(e.code)


if __name__ == "__main__":
    sys.exit(main())
