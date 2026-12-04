"""Lock the confirmatory data of a batch (docs/analysis_plan.md §2, §9).

    python -m clinforma.eval.lock results/eval/<name> [--reference-check DIR] [--now ISO-TIME] [--leave-unscored]

When (plan §2). The confirmatory data are locked at the first moment when (i) every cell with a run index below 3 is
settled and the reference check of §13 is closed, and (ii) once Dec 12, 23:59 (America/New_York) has passed, at the
latest: on Dec 12, 23:59 at the latest. A lock made later is recorded at Dec 12, 23:59 (``LATEST``), and the cells
are taken as they stood then: an attempt that ended after it is outside the confirmatory data, and so is its score
row (``after_lock``). A run that started before it may end after it, and the batch runner still starts attempts of
a held-out batch after it, with a WARNING (Howie, Dec 4: a date warns and stamps instead of refusing): it stamps
them and their rows ``after_cutoff``, and they end after it, so they are outside the confirmatory data as well. A
cell is settled by the batch runner's own rule (``failures.grid_states``, the rule the runner plans by; settled are
``failures.SETTLED_STATES``: scored, a system crash, out of attempts; a cell out of attempts is run once more only
when ``--retry-exhausted`` asks for it, with a WARNING, and that attempt is stamped ``retry_exhausted``). The cells
are the batch's whole grid as its ``config.resolved.yaml`` gives it: every system label, every task folder of its
task set (``task_dirs``, the runner's), and run indices 0, 1 and 2. The reference check is closed when
``DIR/answers.json`` answers every item of ``DIR/key.json`` ("A", "B" or "unsure", read as
``scripts/reference_check.py`` reads them), when ``key.json`` lists no item (no task needed the check), or when Dec
9, 23:59 has passed. DIR is the ``--out`` folder of ``scripts/reference_check.py``, built for this batch: its
``key.json`` must say the same held-out or development status, the same task folder and (when its batch folder is
there to read) the same batch name as this batch's ``config.resolved.yaml``; a check of another batch is refused.
Without ``--reference-check`` the check is closed only by the date.

R (plan §2, §9). R is the largest of 3, 2, 1 such that every cell with a run index below R is settled at the
lock. At the lock a cell whose rerun is still due is unresolved, and an unresolved cell is settled (§9); the
analysis drops its task and run index for all three systems (S4). A cell that was never attempted, or whose run
ended unscored, is not settled. R is 1 at the least: when run 0 itself is not settled everywhere, its open cells are
dropped. When R is below 3 the output says, in counts, which cells of run index R were not settled.

Runs that ended unscored (plan §9: scored from the saved state, never rerun). Their run ended before the lock and
only the scoring is missing, which runs nothing: ``python experiments/evaluate.py --score-unscored <folder>``. So
once Dec 12, 23:59 has passed the lock still waits for that scoring rather than lose the run index; a cell whose
saved state cannot be scored is left with ``--leave-unscored`` (it then counts as not settled, and ``lock.json``
records ``unscored_left``). A cell that ``--score-unscored`` scores after the lock all the same (with a WARNING) gets
a row stamped ``after_lock``, which stays outside the confirmatory data: R and the counts were taken without it.

The time of the lock (§2: the attempt log records it). It is the clock's (``clock``), or ``--now`` for a lock
recorded late, at the first moment when the batch could be locked, and Dec 12, 23:59 at the latest: a later time,
the clock's or a given one, is recorded as Dec 12, 23:59, and ``lock.json`` says ``after_latest``. A given time may
not lie in the future, nor, before Dec 12, 23:59, before the last attempt of the batch ended (``started`` plus
``seconds``) or a row of it was scored later (``scored_later``), nor, for a lock because every cell is settled,
before the reference check closed (the time ``answers.json`` was written when the answers close it, ``key.json``'s
when it lists no item): such a lock would put runs or answers after it. A lock at Dec 12, 23:59 leaves out the
attempts that ended after it instead, and a row scored later of a run that ended before it is kept when it was
scored before the lock was written (the lock waits for that scoring, above; a row scored after it is stamped
``after_lock`` and left out). Times that the runner recorded without a zone are the machine's own.

What it writes, only when the batch may be locked: ``lock.json`` in the batch folder (the time of the lock, the
condition that locked it, R, the reference check, counts of the cells by run index and state as they stood at the
lock, whether the lock was made after Dec 12, 23:59 (``after_latest``), and how many attempts ended after the time
of the lock (``attempts_after_lock``)), and one note at the end of the attempt log, ``{"kind": "lock", ...}``, so
that the attempt log records the time of the lock (§2). A record with ``kind`` is a note and no attempt: every
reader of the log skips it (``failures.is_attempt``: the batch runner, ``confirm``, ``rescore``, and the rules in
``failures``), and ``rescore`` and ``fullscore apply`` copy it with the log. Otherwise nothing is written, the
output says what is missing, and the exit code is 1. The output gives counts only, for any batch: before the lock,
how many cells are settled and which states the open ones are in, as the runner shows a held-out batch; never a
task. A batch that is locked already is left as it is; when its ``lock.json`` cannot be read or gives no R, it is
written again from the lock's note in the attempt log (``rebuilt_from_note``), and refused when there is no note.
The lock is taken while no runner works on the folder (``BatchLock``, the runner's ``.runner.lock``).

After the lock (§2: nothing is run or rerun after it; the tables are built once, after it):
- ``experiments/evaluate.py`` runs, reruns and scores in a folder that holds a ``lock.json``, readable or not
  (``locked``), all the same, with a WARNING (Howie, Dec 4: a process rule warns and stamps instead of refusing):
  the attempts and rows it makes there are stamped ``after_lock``, and so is its session or ``scored_later`` entry.
  After Dec 12, 23:59 an attempt of a held-out batch is stamped ``after_cutoff``, ``lock.json`` or not, while
  ``--score-unscored``, which starts no attempt, scores a run that ended unscored without a stamp until
  ``lock.json`` is written (the lock waits for that scoring);
- a held-out folder that holds run index 1 or 2 (a score row or an attempt) gets a description, its coverage or a
  rescored report only with a ``lock.json`` that gives R (``needs_lock``); without one, ``--table`` builds only an
  exploratory table, stamped "Before the lock: exploratory." and with a WARNING. ``rescore`` copies ``lock.json``
  into the folder it writes;
- the tables use the run indices below R only, and leave out what comes after the lock: the attempts that ended
  after the time of the lock or were made after it (stamped ``after_lock``), with their score rows, and the rows
  scored after it (stamped ``after_lock``: their runs ended before the lock, but R and the counts were taken without
  them) (``after_lock``, ``without_after_lock``, ``confirmatory_rows``, ``beyond_lock``). ``rescore`` and
  ``fullscore`` leave them out of the folders they write, ``confirm`` and ``report`` out of their counts, and
  ``--table`` refuses a folder that holds any of them;
- ``confirm`` of a held-out batch, other than ``--interim``, needs ``lock.json`` and uses its R.

Exit codes: 0 locked (now or before); 1 not yet, nothing written; 2 usage; 3 refused (no batch folder, its grid is
not known, a runner is at work on it, the folder is a copy that ``rescore`` or ``fullscore apply`` wrote, the
reference-check folder is not one or was built for another batch, a time that cannot be the time of the lock, or a
``lock.json`` that cannot be read and has no note to rebuild it from).
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import sys
from collections import Counter
from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from clinforma.eval import failures
from clinforma.eval.rows import RESCORE_INFO, cell, is_heldout, read_rows
from clinforma.paths import REPO_ROOT

LOCK = "lock.json"                  # in a batch folder once its confirmatory data are locked
RUNNER_LOCK = ".runner.lock"        # in a batch folder while a runner, or a run it started, is at work
ATTEMPTS = "attempts.jsonl"
CONFIG = "config.resolved.yaml"
FULLSCORE = "fullscore.json"        # fulldata.PROVENANCE: the file ``fullscore apply`` writes
LOCK_NOTE = "lock"                  # the ``kind`` of the lock's note in the attempt log
ZONE = ZoneInfo("America/New_York")
CHECK_CLOSES = datetime(2026, 12, 9, 23, 59, tzinfo=ZONE)     # the reference check closes by itself after this
LATEST = datetime(2026, 12, 12, 23, 59, tzinfo=ZONE)          # the confirmatory data are locked after this anyway
MAX_RUNS = 3
AT_LOCK_SETTLED = failures.SETTLED_STATES + ("rerun",)        # at the lock a rerun that is due is unresolved (§9)
OPEN_STATES = {"new": "never attempted", "rerun": "rerun due", "unscored": "ended unscored"}
EXIT_LOCKED, EXIT_NOT_YET, EXIT_REFUSED = 0, 1, 3
TASK_SETS = {"dev": REPO_ROOT / "eval" / "tasks" / "dev", "heldout": REPO_ROOT / "eval" / "tasks" / "heldout"}


class LockRefused(Exception):
    """The lock cannot be taken, or a step needs ``lock.json`` that is not there. The message names folders and
    commands only, so it is shown for any batch."""


def clock() -> datetime:
    """The time now, in New York: the time of a lock that is given no time, and the latest time one may be given.
    The tests replace it, so that no test depends on the day it runs."""
    return datetime.now(ZONE)


# ---------------------------------------------------------------------------
# The batch folder (shared with experiments/evaluate.py)
# ---------------------------------------------------------------------------

def show(path: str | Path) -> str:
    """A path for messages and records: relative to the repository when inside it, ``~`` for the home folder,
    so that a tracked file does not carry a user name."""
    for base, prefix in ((REPO_ROOT, ""), (Path.home(), "~/")):
        try:
            return prefix + str(Path(path).relative_to(base))
        except ValueError:
            continue
    return str(path)


def task_base(task_set: str) -> Path:
    """The folder that holds the task folders of ``task_set``: dev, heldout, or a path."""
    base = TASK_SETS.get(task_set, Path(task_set))
    return base if base.is_absolute() else REPO_ROOT / base


def task_dirs(task_set: str) -> list[Path]:
    """The task folders of a task set, as the batch runner plans them: every folder with a ``request.md``."""
    base = task_base(task_set)
    if not base.is_dir():
        raise SystemExit(f"no task folder {base}")
    return sorted(p for p in base.iterdir() if p.is_dir() and (p / "request.md").exists())


def append_line(path: Path, rec: dict) -> None:
    """Append one JSON line. A last line cut short by a killed runner is closed first, so that it cannot
    swallow this record."""
    line = json.dumps(rec) + "\n"
    try:
        with open(path, "rb") as f:
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b"\n":
                line = "\n" + line
    except OSError:                 # no file yet, or an empty one
        pass
    with open(path, "a") as f:
        f.write(line)


class BatchLock:
    """One runner per batch folder: an exclusive ``flock`` on ``<folder>/.runner.lock``.

    Two runners on one folder would plan the same cells, run each of them twice and append two rows for it.
    The runner hands the lock's descriptor to every run it starts (``pass_fds``), so the folder stays locked
    while a run of a runner that was killed is still going. A session that ends removes the file. The lock of
    the confirmatory data takes it too, so that no attempt ends while the batch is being locked.
    """

    def __init__(self, out: str | Path):
        self.path = Path(out) / RUNNER_LOCK
        self.fd: int | None = None

    def acquire(self) -> bool:
        """Take the lock without waiting; False when it is held elsewhere or the folder does not exist."""
        while self.fd is None:
            try:
                fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o644)
            except OSError:
                return False
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                os.close(fd)
                return False
            try:        # the holder before us may have removed the file between our open and our lock
                current = os.stat(self.path).st_ino == os.fstat(fd).st_ino
            except OSError:
                current = False
            if current:
                self.fd = fd
            else:
                os.close(fd)
        return True

    def release(self) -> None:
        """Remove the lock file and let go. Only for a runner whose runs have all ended."""
        if self.fd is not None:
            self.path.unlink(missing_ok=True)       # while the lock is still held: nobody else is using this file
            os.close(self.fd)
            self.fd = None


# ---------------------------------------------------------------------------
# What the lock leaves, and who needs it
# ---------------------------------------------------------------------------

def read_lock(folder: str | Path) -> dict | None:
    """The content of the folder's ``lock.json``; None when the folder has none. A file that cannot be read counts
    as a lock here (``{"unreadable": True}``): what the batch runner runs, reruns or scores in the folder is still
    stamped ``after_lock``, with a WARNING. A step that waits for the lock asks ``lock_r`` instead, which needs a
    readable R."""
    path = Path(folder) / LOCK
    if not path.is_file():
        return None
    try:
        info = json.loads(path.read_text())
    except (OSError, ValueError):
        return {"unreadable": True}
    return info if isinstance(info, dict) else {"unreadable": True}


def locked(folder: str | Path) -> bool:
    """True when the folder holds a ``lock.json``, readable or not. The plan runs, reruns and scores nothing in a
    locked folder; the batch runner does so all the same with a WARNING and stamps it ``after_lock`` (Howie, Dec 4:
    a process rule warns and stamps instead of refusing)."""
    return read_lock(folder) is not None


def _valid_r(r: object) -> int | None:
    return r if isinstance(r, int) and not isinstance(r, bool) and 1 <= r <= MAX_RUNS else None


def lock_r(folder: str | Path) -> int | None:
    """R as the lock fixed it (1, 2 or 3); None without a lock, or with a ``lock.json`` that cannot be read or gives
    no such R. Every step that may only follow the lock asks this, so a broken file opens no gate."""
    return _valid_r((read_lock(folder) or {}).get("R"))


def read_log(folder: str | Path) -> tuple[list[dict], int]:
    """(every JSON object of the folder's attempt log, notes included, in file order; the number of lines passed
    over). A line that is not a JSON object, such as the last line of a runner that was killed while writing it,
    is passed over and counted, as the batch runner passes it over (``load_attempts``)."""
    path = Path(folder) / ATTEMPTS
    if not path.is_file():
        return [], 0
    out, skipped = [], 0
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            skipped += 1
            continue
        if isinstance(rec, dict):
            out.append(rec)
        else:
            skipped += 1
    return out, skipped


def log_records(folder: str | Path) -> list[dict]:
    """Every JSON object of the folder's attempt log, notes included, in file order (``read_log``)."""
    return read_log(folder)[0]


def _run_index(rec: Mapping) -> int:
    value = rec.get("run_index", 0)
    return value if isinstance(value, int) else 0


def attempt_end(rec: Mapping) -> datetime | None:
    """When an attempt ended, in New York: its ``started`` (the machine's clock, ``_local``) plus its ``seconds``;
    None when it records no start."""
    start, secs = _local(rec.get("started")), rec.get("seconds")
    if start is None:
        return None
    ok = isinstance(secs, (int, float)) and not isinstance(secs, bool) and secs >= 0
    return start + timedelta(seconds=secs if ok else 0)


def attempt_key(rec: Mapping) -> tuple:
    """(label, task, run index, attempt) of an attempt record, or of the score row it wrote: the runner gives a row
    the number of the attempt that wrote it (``--score-unscored`` too)."""
    return (*failures.record_cell(rec), rec.get("attempt"))


def ended_after(records: Iterable[object], moment: datetime) -> set[tuple]:
    """``attempt_key`` of every attempt among ``records`` that ended after ``moment`` (a note is no attempt)."""
    return {attempt_key(a) for a in failures.attempt_records(records)
            if (end := attempt_end(a)) is not None and end > moment}


def after_lock(folder: str | Path, records: Iterable[object] | None = None) -> set[tuple]:
    """The attempts of the folder (``records``, or its attempt log) made after its lock, as ``attempt_key``: they are
    outside the confirmatory data, and so are their score rows. These are the attempts that ended after the time of
    the lock (``locked_at``) and those that the batch runner stamped ``after_lock`` (made in the locked folder, which
    the runner does with a WARNING: Howie, Dec 4, a process rule warns and stamps), whatever the machine's clock said.
    A lock made after Dec 12, 23:59 is recorded at that moment, so a run that started before it may have ended after
    it; an attempt that starts after Dec 12, 23:59 (stamped ``after_cutoff``) or in the locked folder ends after it.
    Empty without a ``lock.json``; without a time that can be read, the stamped attempts only."""
    info = read_lock(folder)
    if info is None:
        return set()
    records = log_records(folder) if records is None else list(records)
    at = _local(info.get("locked_at"))
    stamped = {attempt_key(a) for a in failures.attempt_records(records) if a.get("after_lock")}
    return stamped | (ended_after(records, at) if at is not None else set())


def _outside(rec: Mapping, late: set[tuple]) -> bool:
    """True for a score row or an attempt record of a locked folder that is outside its confirmatory data: of an
    attempt of ``late`` (``after_lock``), or stamped ``after_lock`` itself. A row that ``--score-unscored`` adds in the
    locked folder is stamped so: its run ended before the lock, but the lock's R and counts were taken without it. A
    note of the log is no attempt and never outside."""
    return failures.is_attempt(rec) and (bool(rec.get("after_lock")) or attempt_key(rec) in late)


def without_after_lock(folder: str | Path, items: Iterable[Mapping], records: Iterable[object] | None = None) -> list:
    """``items`` (score rows or records of the attempt log) without those outside the confirmatory data of the
    folder's lock (``_outside``): the attempts that ended after the time of the lock or were made after it
    (``after_lock``, from ``records`` or the attempt log) with their rows, and the rows and records stamped
    ``after_lock`` (a row scored after the lock). A note of the log stays. Without a ``lock.json``, every item."""
    items = list(items)
    if read_lock(folder) is None:
        return items
    late = after_lock(folder, records)
    return [x for x in items if not _outside(x, late)]


def later_runs(folder: str | Path, rows: Iterable[Mapping] | None = None) -> bool:
    """True when the folder holds a run index above 0: a score row (``rows``, or the folder's) or an attempt."""
    rows = read_rows(folder) if rows is None else rows
    return (any(_run_index(r) > 0 for r in rows)
            or any(_run_index(r) > 0 for r in failures.attempt_records(log_records(folder))))


def needs_lock(folder: str | Path, heldout: bool, rows: Iterable[Mapping] | None = None) -> bool:
    """True when a table, a description, coverage or a report of this folder must wait for the lock: a held-out
    folder that holds run index 1 or 2 and has no ``lock.json`` that gives R (``lock_r``). Until the lock no table
    or figure that includes run index 1 or 2 is built, and their score rows are not read (plan §2). A held-out
    folder of run 0 alone, and a development folder, need no lock."""
    return bool(heldout) and lock_r(folder) is None and later_runs(folder, rows)


def confirmatory_rows(folder: str | Path, rows: Iterable[Mapping]) -> tuple[list, int | None]:
    """(the rows a table of the folder uses, R of the lock or None). Once ``lock.json`` gives R, the confirmatory
    data hold run indices 0 to R-1 and cells with a run index of R or more are not used (plan §2): their rows are
    left out, and so are the rows of attempts that ended after the time of the lock or were made after it, and the
    rows scored after it (``without_after_lock``: stamped ``after_lock``). Without such a lock every row is used."""
    rows, r = list(rows), lock_r(folder)
    return (rows, None) if r is None else ([x for x in without_after_lock(folder, rows) if _run_index(x) < r], r)


def beyond_lock(folder: str | Path, rows: Iterable[Mapping] | None = None) -> tuple[int | None, int]:
    """(R of the lock or None, how many score rows and attempt records of the folder are not confirmatory data: at a
    run index of R or more, or outside the lock's data as ``without_after_lock`` leaves them out: of an attempt that
    ended after the time of the lock or was made after it, or a row scored after it). ``rows`` defaults to the
    folder's rows; the attempt log's notes are no attempts."""
    r = lock_r(folder)
    if r is None:
        return None, 0
    rows = read_rows(folder) if rows is None else rows
    records = log_records(folder)
    late = after_lock(folder, records)
    return r, sum(_run_index(x) >= r or _outside(x, late) for x in [*rows, *failures.attempt_records(records)])


def runner_batch(folder: str | Path) -> bool:
    """True for a batch folder that the batch runner wrote, as opposed to a copy that ``rescore`` or ``fullscore
    apply`` wrote (``rescore.json``, ``fullscore.json``): only the runner's own folder is locked."""
    return not ((Path(folder) / RESCORE_INFO).is_file() or (Path(folder) / FULLSCORE).is_file())


def lock_first(folder: str | Path) -> str:
    """Why a step waits for the lock, and how to lock: folders and commands only, so it is shown for any batch."""
    batch = show(folder) if runner_batch(folder) else "results/eval/<the batch the runner wrote>"
    if locked(folder) and lock_r(folder) is None:          # there, but unreadable or without R
        return (f"{show(folder)}/{LOCK} cannot be read or gives no R, so the confirmatory data count as not locked "
                "(analysis plan §2): no table or figure that includes run index 1 or 2 is built, and their score rows "
                f"are not read. python -m clinforma.eval.lock {batch} writes it again from the lock's note in the "
                f"attempt log; rescore and fullscore apply copy {LOCK} into the folders they write.")
    return (f"{show(folder)} has no {LOCK}, and the confirmatory data are not locked yet (analysis plan §2): until "
            "then no table or figure that includes run index 1 or 2 is built, and their score rows are not read. "
            f"Lock the batch: python -m clinforma.eval.lock {batch} --reference-check <folder of "
            f"scripts/reference_check.py>. rescore and fullscore apply copy {LOCK} into the folders they write.")


# ---------------------------------------------------------------------------
# Whether the batch may be locked
# ---------------------------------------------------------------------------

def parse_time(text: str) -> datetime:
    """An ISO time; one without a zone is New York's (the plan's dates are). Raises ValueError."""
    t = datetime.fromisoformat(text)
    return t.replace(tzinfo=ZONE) if t.tzinfo is None else t


def _answered(value: object) -> bool | None:
    """True for an answer ("A", "B" or "unsure", as ``scripts/reference_check.py`` reads them), False for no answer
    yet (null or empty), None for anything else."""
    v = value.strip().lower() if isinstance(value, str) else value
    if v in (None, ""):
        return False
    return True if v in ("a", "b", "unsure") else None


def _mtime(path: Path) -> datetime:
    return datetime.fromtimestamp(path.stat().st_mtime, ZONE)


def _config(batch: str | Path) -> dict:
    """A batch folder's ``config.resolved.yaml``; {} when it is not there or cannot be read."""
    try:
        resolved = yaml.safe_load((Path(batch) / CONFIG).read_text())
    except (OSError, yaml.YAMLError):
        return {}
    return resolved if isinstance(resolved, dict) else {}


def batch_identity(batch: str | Path) -> dict:
    """What the ``key.json`` of a reference check built for this batch says about it (``scripts/reference_check.py``):
    the batch's name (its config's), the folder of its tasks (resolved), and whether it is held-out (its rows by
    ``rows.is_heldout``, or a task folder with a ``heldout`` part, as the script decides)."""
    resolved = _config(batch)
    task_set = resolved.get("task_set")
    folder = task_base(task_set).resolve() if isinstance(task_set, str) and task_set else None
    try:
        rows = read_rows(batch)
    except ValueError:
        rows = []
    heldout = is_heldout(rows, batch) or (folder is not None and "heldout" in folder.parts)
    return {"name": resolved.get("name"), "task_folder": folder, "heldout": heldout}


def _key_batch(value: object) -> tuple[str, Path] | None:
    """(name, folder) of the batch folder that ``key.json`` names, when that folder is there with a readable config
    (a relative folder is taken from the working folder, then from the repository root); None otherwise."""
    if not isinstance(value, str) or not value:
        return None
    path = Path(value).expanduser()
    for folder in ([path] if path.is_absolute() else [Path.cwd() / path, REPO_ROOT / path]):
        name = _config(folder).get("name")
        if name:
            return str(name), folder
    return None


def _same_batch(folder: Path, key: Mapping, batch: Path) -> None:
    """Raise LockRefused unless ``key.json`` was built for this batch: the same held-out or development status, the
    same task folder, and, when the batch folder it names is there to read, the same batch name. ``rescore`` and
    ``fullscore apply`` keep the batch's config in the copies they write, so a check built from such a copy passes."""
    me, where, here = batch_identity(batch), show(folder / "key.json"), show(batch)
    if not isinstance(key.get("heldout"), bool):
        raise LockRefused(f"{where} does not say whether its batch is held-out: build the reference check of this "
                          "batch again with scripts/reference_check.py")
    if key["heldout"] != me["heldout"]:
        kinds = ("a held-out batch", "a development batch")
        raise LockRefused(f"{where} was built from {kinds[not key['heldout']]}, and {here} is "
                          f"{kinds[not me['heldout']]}: give the reference check of this batch")
    named = key.get("task_set")
    theirs = Path(named).expanduser().resolve() if isinstance(named, str) and named else None
    if theirs is None or theirs != me["task_folder"]:
        mine = show(me["task_folder"]) if me["task_folder"] is not None else "a folder that is not known"
        raise LockRefused(f"{where} names " + (f"the task folder {show(theirs)}" if theirs else "no single task folder")
                          + f", and {here} ran the tasks of the task folder {mine}: give the reference check of this "
                          "batch")
    other = _key_batch(key.get("batch"))
    if other is not None and me["name"] is not None and other[0] != str(me["name"]):
        raise LockRefused(f"{where} was built from the batch {other[0]} ({show(other[1])}), not from {me['name']}: "
                          "give the reference check of this batch")


def reference_check(folder: str | Path | None, now: datetime, batch: str | Path | None = None) -> dict:
    """Whether the reference check of §13 is closed at ``now``, how, and since when (``closed_at``: the time
    ``answers.json`` was written when every item is answered, ``key.json``'s when it lists no item, Dec 9, 23:59
    when that has passed; the earliest that applies). Raises LockRefused when ``folder`` is not the ``--out`` folder
    of ``scripts/reference_check.py``, or, with ``batch``, was built for another batch (``_same_batch``). Counts
    only: no item, no task, no answer."""
    out: dict = {"folder": None, "items": None, "answered": None, "not_an_answer": None}
    closings: list[tuple[datetime, str]] = []
    if folder is not None:
        folder = Path(folder)
        out["folder"] = show(folder)
        try:
            key = json.loads((folder / "key.json").read_text())
            items = [i["id"] for i in key["items"]]
        except (OSError, ValueError, KeyError, TypeError):
            raise LockRefused(f"{show(folder)} is not a folder that scripts/reference_check.py wrote: it has no "
                              "readable key.json with its items") from None
        if batch is not None:
            _same_batch(folder, key, Path(batch))
        try:
            answers = json.loads((folder / "answers.json").read_text()) if (folder / "answers.json").is_file() else {}
        except (OSError, ValueError):
            raise LockRefused(f"{show(folder / 'answers.json')} is not JSON: repair it first") from None
        if not isinstance(answers, dict):
            raise LockRefused(f"{show(folder / 'answers.json')} must map each item to \"A\", \"B\" or \"unsure\"")
        given = [_answered(answers.get(i)) for i in items]
        out.update(items=len(items), answered=sum(g is True for g in given), not_an_answer=sum(g is None for g in given))
        if not items:
            closings.append((_mtime(folder / "key.json"), "no task needed it"))
        elif out["answered"] == len(items):
            closings.append((_mtime(folder / "answers.json"), "every item is answered"))
    if now > CHECK_CLOSES:
        closings.append((CHECK_CLOSES, "Dec 9, 23:59 has passed"))
    if not closings:
        return {**out, "closed": False, "how": "open", "closed_at": None}
    at, how = min(closings, key=lambda c: c[0])
    return {**out, "closed": True, "how": how, "closed_at": at.isoformat(timespec="seconds")}


def batch_grid(batch: Path) -> tuple[list[str], list[str]]:
    """(system labels, task names) of the batch's whole grid, from its ``config.resolved.yaml`` as the runner reads
    it (a system entry's label, else its system; the task folders of its task set). Raises LockRefused."""
    path = batch / CONFIG
    try:
        resolved = yaml.safe_load(path.read_text())
        labels = [it if isinstance(it, str) else it.get("label") or it["system"] for it in resolved["systems"]]
        tasks = [p.name for p in task_dirs(resolved["task_set"])]
    except (OSError, yaml.YAMLError, KeyError, TypeError, AttributeError, SystemExit):
        labels, tasks = [], []
    if not labels or not tasks:
        raise LockRefused(f"{show(path)} does not give the batch's systems and task folder, so its cells are not known")
    return labels, tasks


def largest_settled_r(states: Mapping[tuple, str]) -> int:
    """R: the largest of 3, 2, 1 such that every cell with a run index below R is settled at the lock, a rerun that
    is still due counting as unresolved, which is settled (plan §2, §9). 1 at the least."""
    for r in range(MAX_RUNS, 1, -1):
        if all(s in AT_LOCK_SETTLED for c, s in states.items() if c[2] < r):
            return r
    return 1


def _cell_counts(states: Mapping[tuple, str], at_lock: bool) -> dict:
    settled = AT_LOCK_SETTLED if at_lock else failures.SETTLED_STATES
    done = sum(s in settled for s in states.values())
    unresolved = sum(s == "exhausted" or (at_lock and s == "rerun") for s in states.values())
    by_run: dict[str, Counter] = {}
    for c, s in sorted(states.items(), key=lambda kv: kv[0][2]):
        by_run.setdefault(str(c[2]), Counter())[s] += 1
    return {"grid": len(states), "settled": done, "not_settled": len(states) - done, "unresolved": unresolved,
            "by_run_index": {k: dict(v) for k, v in by_run.items()}}


def assess(batch: str | Path, reference_dir: str | Path | None = None, now: datetime | None = None,
           leave_unscored: bool = False) -> dict:
    """Where the batch stands at ``now`` (default: the clock): the states of its cells (by the runner's rule), the
    reference check of this batch, and whether it may be locked and with which R. After Dec 12, 23:59 a cell that
    ended unscored keeps the batch open until it is scored (``waits_for_scoring``), unless ``leave_unscored``.
    ``at`` is the time of the lock: ``now``, and Dec 12, 23:59 at the latest; once that has passed the cells are taken
    as they stood then, without the attempts that ended after it and their rows (``late``: how many attempts).
    Writes nothing. Raises LockRefused."""
    batch = Path(batch)
    now = (now or clock()).astimezone(ZONE)
    at = min(now, LATEST)
    if not batch.is_dir():
        raise LockRefused(f"no batch folder {show(batch)}")
    if not runner_batch(batch):
        raise LockRefused(f"{show(batch)} is a copy that rescore or fullscore apply wrote: lock the batch the runner "
                          f"wrote instead; rescore and fullscore apply copy its {LOCK} into the folders they write")
    labels, tasks = batch_grid(batch)
    cells = [(lab, t, i) for i in range(MAX_RUNS) for t in tasks for lab in labels]
    records = log_records(batch)
    late = ended_after(records, LATEST) if now > LATEST else set()
    records = [x for x in records if not (failures.is_attempt(x) and attempt_key(x) in late)]
    rows = [x for x in read_rows(batch) if attempt_key(x) not in late]
    states = failures.grid_states(cells, {cell(r) for r in rows}, records)
    check = reference_check(reference_dir, at, batch)
    every = all(s in failures.SETTLED_STATES for s in states.values())
    unscored = sum(s == "unscored" for s in states.values())
    if every and check["closed"]:
        condition = "settled"
    elif now > LATEST and (not unscored or leave_unscored):
        condition = "deadline"
    else:
        condition = None
    return {"now": now, "at": at, "late": len(late), "states": states, "reference_check": check,
            "condition": condition,
            "R": (MAX_RUNS if condition == "settled" else largest_settled_r(states)) if condition else None,
            "unscored": unscored, "waits_for_scoring": condition is None and now > LATEST}


def _local(text: object) -> datetime | None:
    """A time that the batch runner recorded (``started``, ``scored_later``), in New York. The runner records the
    machine's clock without a zone, so such a time is the machine's own. None when it is not a time."""
    if not isinstance(text, str):
        return None
    try:
        return datetime.fromisoformat(text).astimezone(ZONE)
    except (ValueError, OverflowError, OSError):
        return None


def last_recorded(batch: str | Path) -> tuple[datetime, str] | None:
    """(the latest time the batch records, what happened then): the end of its last attempt (``started`` plus
    ``seconds``) or the scoring of a run that ended unscored (a row's ``scored_later``). None when it records none."""
    found: list[tuple[datetime, str]] = []
    for a in failures.attempt_records(log_records(batch)):
        end = attempt_end(a)
        if end is not None:
            found.append((end, "the last attempt of the batch ended"))
    for r in read_rows(batch):
        at = _local(r.get("scored_later"))
        if at is not None:
            found.append((at, "a run that ended unscored was scored from its saved state"))
    return max(found, key=lambda f: f[0]) if found else None


def _open_cells(states: Mapping[tuple, str]) -> str:
    count = Counter(s for s in states.values() if s not in failures.SETTLED_STATES)
    return ", ".join(f"{OPEN_STATES.get(s, s)} {n}" for s, n in sorted(count.items()))


def _cells(n: int) -> str:
    return f"{n} cell" + ("" if n == 1 else "s")


def _why_r(states: Mapping[tuple, str], r: int) -> str:
    """Why R is below 3, in counts: the first run index at which a cell was not settled at the lock."""
    left = {c: s for c, s in states.items() if s not in AT_LOCK_SETTLED}
    k = min(c[2] for c in left)
    count = Counter(s for c, s in left.items() if c[2] == k)
    line = (f"R = {r}: at run index {k} not every cell was settled at the lock ("
            + ", ".join(f"{OPEN_STATES.get(s, s)} {n}" for s, n in sorted(count.items())) + ")")
    return line + ("; R is 1 at the least, so run index 0 is used, and its cells that were not settled have no score"
                   if k == 0 else "")


def _check_line(check: Mapping) -> str:
    if check["closed"]:
        return f"reference check: closed ({check['how']})"
    if check["folder"] is None:
        return ("reference check: open. Give its folder with --reference-check DIR (scripts/reference_check.py "
                "--out); without it the check closes when Dec 9, 23:59 has passed")
    bad = f", {check['not_an_answer']} not \"A\", \"B\" or \"unsure\"" if check["not_an_answer"] else ""
    return (f"reference check: open, {check['answered']} of {check['items']} items answered in "
            f"{check['folder']}/answers.json{bad}; it closes when every item is answered, or when Dec 9, 23:59 has "
            "passed")


def _guidance(states: Mapping[tuple, str], batch: Path) -> list[str]:
    count = Counter(states.values())
    lines = []
    if count["new"] or count["rerun"]:
        lines.append("run the batch's command again to run the open cells (it resumes where it stopped)")
    if count["unscored"]:
        lines.append(f"score the runs that ended unscored: python experiments/evaluate.py --score-unscored {show(batch)}")
    return lines


def lock_batch(batch: str | Path, reference_dir: str | Path | None = None, now: datetime | None = None,
               leave_unscored: bool = False) -> tuple[int, list[str]]:
    """Lock the batch if it may be locked; returns (exit code, the lines to show). Raises LockRefused.

    The runner's lock of the folder is held throughout, so no attempt ends while the cells are read. ``lock.json``
    is written first (whole, or not at all), then the note in the attempt log; a lock whose note did not reach
    the log (the process was killed in between) gets it from the next call.
    """
    batch = Path(batch)
    if not batch.is_dir():
        raise LockRefused(f"no batch folder {show(batch)}")
    runner = BatchLock(batch)
    if not runner.acquire():
        raise LockRefused(f"another runner is working on {show(batch)}, or a run that it started is still going: "
                          "wait until it has ended, then lock")
    try:
        return _lock(batch, reference_dir, now, leave_unscored)
    finally:
        runner.release()


def _note(info: Mapping) -> dict:
    return {failures.NOTE_KEY: LOCK_NOTE, "at": info["locked_at"], "condition": info["condition"], "R": info["R"],
            "written_at": info["written_at"]}


def _write_lock(batch: Path, info: Mapping) -> None:
    tmp = batch / (LOCK + ".tmp")
    tmp.write_text(json.dumps(info, indent=1) + "\n")
    os.replace(tmp, batch / LOCK)


def _rebuild(batch: Path) -> tuple[int, list[str]]:
    """``lock.json`` is there but cannot be read or gives no R: write it again from the lock's note in the attempt
    log (the time of the lock, its condition and R), or refuse when the log holds no such note."""
    notes = [r for r in log_records(batch) if r.get(failures.NOTE_KEY) == LOCK_NOTE and _valid_r(r.get("R"))]
    if not notes:
        raise LockRefused(f"{show(batch / LOCK)} cannot be read or gives no R, and the attempt log has no lock note "
                          f"to write it again from; nothing is changed. Restore {LOCK}, or, if this batch was never "
                          "locked, remove it and lock the batch")
    note = notes[-1]
    info = {"locked_at": note.get("at"), "written_at": note.get("written_at"), "condition": note.get("condition"),
            "R": note["R"], "max_runs": MAX_RUNS, "rebuilt_from_note": clock().isoformat(timespec="seconds"),
            "rule": "analysis plan §2, §9; rebuilt from the lock's note in the attempt log"}
    _write_lock(batch, info)
    return EXIT_LOCKED, [f"{show(batch / LOCK)} could not be read or gave no R: rebuilt from the lock's note in the "
                         f"attempt log (locked at {info['locked_at']}, R = {info['R']})",
                         "nothing is run or rerun in this folder any more"]


def _lock(batch: Path, reference_dir: str | Path | None, now: datetime | None,
          leave_unscored: bool = False) -> tuple[int, list[str]]:
    if now is not None and now > clock():
        raise LockRefused(f"--now {now.astimezone(ZONE).isoformat(timespec='seconds')} is later than the clock "
                          f"({clock().isoformat(timespec='seconds')}): a lock is recorded at a time that has passed")
    info = read_lock(batch)
    if info is not None:
        if _valid_r(info.get("R")) is None:
            return _rebuild(batch)
        lines = [f"{show(batch)} is already locked ({LOCK}: {info.get('locked_at')}, R = {info.get('R')}); "
                 "nothing is changed"]
        if "locked_at" in info and not any(r.get(failures.NOTE_KEY) == LOCK_NOTE for r in log_records(batch)):
            append_line(batch / ATTEMPTS, _note(info))
            lines.append("the lock's note was missing from the attempt log: added")
        return EXIT_LOCKED, lines
    a = assess(batch, reference_dir, now, leave_unscored)
    states, check = a["states"], a["reference_check"]
    cells = _cell_counts(states, at_lock=False)
    head = (f"cells with a run index below {MAX_RUNS}: settled {cells['settled']}, not settled {cells['not_settled']}"
            + (f" ({_open_cells(states)})" if cells["not_settled"] else ""))
    if a["condition"] is None:
        lines = [f"not locked: the confirmatory data of {show(batch)} cannot be locked yet (analysis plan §2); "
                 "nothing is written", head, _check_line(check)]
        if a["waits_for_scoring"]:
            n = a["unscored"]
            lines += [f"{_cells(n)} ended unscored: Dec 12, 23:59 has passed, but "
                      + ("its run" if n == 1 else "their runs") + " ended before the lock and only the scoring is "
                      "missing, which runs nothing (analysis plan §9)",
                      f"score {'it' if n == 1 else 'them'} first: python experiments/evaluate.py --score-unscored "
                      f"{show(batch)}; then lock again",
                      "a cell whose saved state cannot be scored is left with --leave-unscored: it then counts as not "
                      "settled"]
        else:
            lines += ["they are locked once every cell is settled and the reference check is closed, and once "
                      "Dec 12, 23:59 (New York) has passed at the latest"] + _guidance(states, batch)
        return EXIT_NOT_YET, lines
    at, after_latest = a["at"], a["now"] > LATEST
    last = None if after_latest else last_recorded(batch)       # at Dec 12, 23:59 the later attempts are left out
    if last is not None and at < last[0]:
        raise LockRefused(f"the time of the lock, {at.isoformat(timespec='seconds')}, is before {last[1]} "
                          f"({last[0].isoformat(timespec='seconds')}): a lock comes after every step of the batch")
    if a["condition"] == "settled" and check["closed_at"] and at < datetime.fromisoformat(check["closed_at"]):
        raise LockRefused(f"the time of the lock, {at.isoformat(timespec='seconds')}, is before the reference check "
                          f"closed ({check['closed_at']}): every cell settled and the check closed is the condition")
    info = {"locked_at": at.isoformat(timespec="seconds"), "written_at": clock().isoformat(timespec="seconds"),
            "time_given": now is not None, "condition": a["condition"], "R": a["R"], "max_runs": MAX_RUNS,
            "reference_check": check, "cells": _cell_counts(states, at_lock=True), "unscored_left": a["unscored"],
            "after_latest": after_latest, "attempts_after_lock": a["late"],
            "rule": "analysis plan §2, §9; settled by failures.grid_states; on Dec 12, 23:59 at the latest"}
    _write_lock(batch, info)
    append_line(batch / ATTEMPTS, _note(info))
    why = ("every cell is settled and the reference check is closed" if a["condition"] == "settled"
           else "Dec 12, 23:59 has passed")
    after = info["cells"]
    lines = [f"locked the confirmatory data of {show(batch)} at {info['locked_at']} ({why}): R = {a['R']}",
             f"cells with a run index below {MAX_RUNS} at the lock: settled {after['settled']} of {after['grid']} "
             f"(unresolved {after['unresolved']}), not settled {after['not_settled']}", _check_line(check),
             f"wrote {show(batch / LOCK)}; the attempt log records the lock"]
    if after_latest:
        lines.append(f"the lock was made after Dec 12, 23:59 (New York; {a['now'].isoformat(timespec='seconds')}), so "
                     "its time is Dec 12, 23:59: the confirmatory data are locked then at the latest (analysis plan "
                     "§2)")
    if a["late"]:
        n = a["late"]
        lines.append(f"{n} attempt{'s' if n != 1 else ''} ended after the time of the lock: outside the confirmatory "
                     "data, with their score rows; the tables leave them out, and so do rescore and fullscore in the "
                     "folders they write")
    if a["unscored"]:
        n = a["unscored"]
        lines.append(f"{_cells(n)} that ended unscored " + ("was" if n == 1 else "were") + " left (--leave-unscored): "
                     + ("it is" if n == 1 else "they are") + " not settled")
    if a["R"] < MAX_RUNS:
        lines.append(_why_r(states, a["R"]))
        lines.append(f"run indices {a['R']} and above are not used (analysis plan §2): the tables use run indices "
                     f"below {a['R']}; score on the full data with python -m clinforma.eval.fullscore export "
                     f"<rescored folder> --runs {a['R']} ...")
    lines.append("nothing is run or rerun in this folder any more; the tables are built once, now")
    return EXIT_LOCKED, lines


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m clinforma.eval.lock", description=__doc__.split("\n\n")[0],
                                 epilog="Exit codes: 0 locked (now or before); 1 not yet, nothing written; 2 usage; "
                                        "3 refused.")
    ap.add_argument("batch", help="the batch folder the runner wrote, e.g. results/eval/heldout")
    ap.add_argument("--reference-check", metavar="DIR",
                    help="the --out folder of scripts/reference_check.py built for this batch (answers.json, key.json)")
    ap.add_argument("--now", metavar="ISO-TIME",
                    help="the time of the lock, for a lock recorded late (default: the clock; without a zone, New "
                         "York time); not in the future, and not before the batch's last attempt ended; a time after "
                         "Dec 12, 23:59 is recorded as Dec 12, 23:59 (analysis plan §2: at the latest)")
    ap.add_argument("--leave-unscored", action="store_true",
                    help="after Dec 12, 23:59: lock although cells ended unscored (their saved state cannot be "
                         "scored); they count as not settled")
    args = ap.parse_args(argv)
    try:
        now = parse_time(args.now) if args.now else None
    except ValueError:
        print(f"refused: --now {args.now!r} is not an ISO time such as 2026-12-10T08:00", file=sys.stderr)
        return EXIT_REFUSED
    try:
        code, lines = lock_batch(Path(args.batch), args.reference_check, now, args.leave_unscored)
    except LockRefused as e:
        print(f"refused: {e}", file=sys.stderr)
        return EXIT_REFUSED
    print("\n".join(lines))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
