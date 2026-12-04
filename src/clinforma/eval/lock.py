"""Lock the confirmatory data of a batch (docs/analysis_plan.md §2, §9).

    python -m clinforma.eval.lock results/eval/<name> [--reference-check DIR] [--now ISO-TIME]

When (plan §2). The confirmatory data are locked at the first moment when (i) every cell with a run index below 3
is settled and the reference check of §13 is closed, and (ii) once Dec 12, 23:59 (America/New_York) has passed,
at the latest. A cell is settled by the batch runner's own rule (``failures.grid_states``, the rule the runner
plans by; settled are ``failures.SETTLED_STATES``: scored, a system crash, out of attempts). The cells are the
batch's whole grid as its ``config.resolved.yaml`` gives it: every system label, every task folder of its task set
(``task_dirs``, the runner's), and run indices 0, 1 and 2. The reference check is closed when ``DIR/answers.json``
answers every item of ``DIR/key.json`` ("A", "B" or "unsure", read as ``scripts/reference_check.py`` reads them),
when ``key.json`` lists no item (no task needed the check), or when Dec 9, 23:59 has passed. DIR is the ``--out``
folder of ``scripts/reference_check.py``. Without ``--reference-check`` the check is closed only by the date.

R (plan §2, §9). R is the largest of 3, 2, 1 such that every cell with a run index below R is settled at the
lock. At the lock a cell whose rerun is still due is unresolved, and an unresolved cell is settled (§9); the
analysis drops its task and run index for all three systems (S4). A cell that was never attempted, or whose run
ended unscored (its saved state is scored with ``python experiments/evaluate.py --score-unscored <folder>``), is
not settled. R is 1 at the least: when run 0 itself is not settled everywhere, its open cells are dropped.

What it writes, only when the batch may be locked: ``lock.json`` in the batch folder (the time of the lock, the
condition that locked it, R, the reference check, and counts of the cells by run index and state), and one note
at the end of the attempt log, ``{"kind": "lock", ...}``, so that the attempt log records the time of the lock
(§2). A record with ``kind`` is a note and no attempt: every reader of the log skips it (``failures.is_attempt``:
the batch runner, ``confirm``, ``rescore``, and the rules in ``failures``), and ``rescore`` and ``fullscore apply``
copy it with the log. Otherwise nothing is written, the output says what is missing, and the exit code is 1. The
output gives counts only, for any batch: before the lock, how many cells are settled and which states the open
ones are in, as the runner shows a held-out batch; never a task. A batch that is locked already is left as it is.
The lock is taken while no runner works on the folder (``BatchLock``, the runner's ``.runner.lock``). ``--now``
sets the time of the lock, for tests and for a lock recorded late; ``lock.json`` also records the clock's time.

After the lock (§2: nothing is run or rerun after it; the tables are built once, after it):
- ``experiments/evaluate.py`` runs, reruns and scores nothing more in the folder (``read_lock``);
- a held-out folder that holds run index 1 or 2 (a score row or an attempt) gets a table, a description, its
  coverage or a rescored report only with ``lock.json`` in it (``needs_lock``). ``rescore`` copies ``lock.json``
  into the folder it writes;
- ``confirm`` of a held-out batch, other than ``--interim``, needs ``lock.json`` and uses its R.

Exit codes: 0 locked (now or before); 1 not yet, nothing written; 2 usage; 3 refused (no batch folder, its grid is
not known, a runner is at work on it, the folder is a copy that ``rescore`` or ``fullscore apply`` wrote, or the
reference-check folder is not one).
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import sys
from collections import Counter
from collections.abc import Iterable, Mapping
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from clinforma.eval import failures
from clinforma.eval.rows import RESCORE_INFO, cell, read_rows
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
    """The content of the folder's ``lock.json``; None when the folder is not locked. A file that cannot be read
    counts as a lock: a step that the lock forbids stays forbidden."""
    path = Path(folder) / LOCK
    if not path.is_file():
        return None
    try:
        info = json.loads(path.read_text())
    except (OSError, ValueError):
        return {"unreadable": True}
    return info if isinstance(info, dict) else {"unreadable": True}


def locked(folder: str | Path) -> bool:
    return read_lock(folder) is not None


def lock_r(folder: str | Path) -> int | None:
    """R as the lock fixed it; None without a lock or without a readable R."""
    info = read_lock(folder) or {}
    r = info.get("R")
    return r if isinstance(r, int) and 1 <= r <= MAX_RUNS else None


def log_records(folder: str | Path) -> list[dict]:
    """Every JSON object of the folder's attempt log, notes included, in file order; a line that a killed runner
    cut short is passed over."""
    path = Path(folder) / ATTEMPTS
    if not path.is_file():
        return []
    out = []
    for line in path.read_text().splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict):
            out.append(rec)
    return out


def _run_index(rec: Mapping) -> int:
    value = rec.get("run_index", 0)
    return value if isinstance(value, int) else 0


def later_runs(folder: str | Path, rows: Iterable[Mapping] | None = None) -> bool:
    """True when the folder holds a run index above 0: a score row (``rows``, or the folder's) or an attempt."""
    rows = read_rows(folder) if rows is None else rows
    return (any(_run_index(r) > 0 for r in rows)
            or any(_run_index(r) > 0 for r in failures.attempt_records(log_records(folder))))


def needs_lock(folder: str | Path, heldout: bool, rows: Iterable[Mapping] | None = None) -> bool:
    """True when a table, a description, coverage or a report of this folder must wait for the lock: a held-out
    folder that holds run index 1 or 2 and has no ``lock.json``. Until the lock no table or figure that includes
    run index 1 or 2 is built, and their score rows are not read (plan §2). A held-out folder of run 0 alone, and
    a development folder, need no lock."""
    return bool(heldout) and not locked(folder) and later_runs(folder, rows)


def runner_batch(folder: str | Path) -> bool:
    """True for a batch folder that the batch runner wrote, as opposed to a copy that ``rescore`` or ``fullscore
    apply`` wrote (``rescore.json``, ``fullscore.json``): only the runner's own folder is locked."""
    return not ((Path(folder) / RESCORE_INFO).is_file() or (Path(folder) / FULLSCORE).is_file())


def lock_first(folder: str | Path) -> str:
    """Why a step waits for the lock, and how to lock: folders and commands only, so it is shown for any batch."""
    batch = show(folder) if runner_batch(folder) else "results/eval/<the batch the runner wrote>"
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


def reference_check(folder: str | Path | None, now: datetime) -> dict:
    """Whether the reference check of §13 is closed at ``now``, and how. Raises LockRefused when ``folder`` is not
    the ``--out`` folder of ``scripts/reference_check.py``. Counts only: no item, no task, no answer."""
    out: dict = {"folder": None, "items": None, "answered": None, "not_an_answer": None}
    if folder is not None:
        folder = Path(folder)
        out["folder"] = show(folder)
        try:
            items = [i["id"] for i in json.loads((folder / "key.json").read_text())["items"]]
        except (OSError, ValueError, KeyError, TypeError):
            raise LockRefused(f"{show(folder)} is not a folder that scripts/reference_check.py wrote: it has no "
                              "readable key.json with its items") from None
        try:
            answers = json.loads((folder / "answers.json").read_text()) if (folder / "answers.json").is_file() else {}
        except (OSError, ValueError):
            raise LockRefused(f"{show(folder / 'answers.json')} is not JSON: repair it first") from None
        if not isinstance(answers, dict):
            raise LockRefused(f"{show(folder / 'answers.json')} must map each item to \"A\", \"B\" or \"unsure\"")
        given = [_answered(answers.get(i)) for i in items]
        out.update(items=len(items), answered=sum(g is True for g in given), not_an_answer=sum(g is None for g in given))
        if not items:
            return {**out, "closed": True, "how": "no task needed it"}
        if out["answered"] == len(items):
            return {**out, "closed": True, "how": "every item is answered"}
    if now > CHECK_CLOSES:
        return {**out, "closed": True, "how": "Dec 9, 23:59 has passed"}
    return {**out, "closed": False, "how": "open"}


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


def assess(batch: str | Path, reference_dir: str | Path | None = None, now: datetime | None = None) -> dict:
    """Where the batch stands at ``now``: the states of its cells (by the runner's rule), the reference check, and
    whether it may be locked and with which R. Writes nothing. Raises LockRefused."""
    batch = Path(batch)
    now = (now or datetime.now(ZONE)).astimezone(ZONE)
    if not batch.is_dir():
        raise LockRefused(f"no batch folder {show(batch)}")
    if not runner_batch(batch):
        raise LockRefused(f"{show(batch)} is a copy that rescore or fullscore apply wrote: lock the batch the runner "
                          f"wrote instead; rescore and fullscore apply copy its {LOCK} into the folders they write")
    labels, tasks = batch_grid(batch)
    cells = [(lab, t, i) for i in range(MAX_RUNS) for t in tasks for lab in labels]
    states = failures.grid_states(cells, {cell(r) for r in read_rows(batch)}, log_records(batch))
    check = reference_check(reference_dir, now)
    every = all(s in failures.SETTLED_STATES for s in states.values())
    condition = "settled" if every and check["closed"] else ("deadline" if now > LATEST else None)
    return {"now": now, "states": states, "reference_check": check, "condition": condition,
            "R": (MAX_RUNS if condition == "settled" else largest_settled_r(states)) if condition else None}


def _open_cells(states: Mapping[tuple, str]) -> str:
    count = Counter(s for s in states.values() if s not in failures.SETTLED_STATES)
    return ", ".join(f"{OPEN_STATES.get(s, s)} {n}" for s, n in sorted(count.items()))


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


def lock_batch(batch: str | Path, reference_dir: str | Path | None = None,
               now: datetime | None = None) -> tuple[int, list[str]]:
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
        return _lock(batch, reference_dir, now)
    finally:
        runner.release()


def _note(info: Mapping) -> dict:
    return {failures.NOTE_KEY: LOCK_NOTE, "at": info["locked_at"], "condition": info["condition"], "R": info["R"],
            "written_at": info["written_at"]}


def _lock(batch: Path, reference_dir: str | Path | None, now: datetime | None) -> tuple[int, list[str]]:
    info = read_lock(batch)
    if info is not None:
        lines = [f"{show(batch)} is already locked ({LOCK}: {info.get('locked_at')}, R = {info.get('R')}); "
                 "nothing is changed"]
        if "locked_at" in info and not any(r.get(failures.NOTE_KEY) == LOCK_NOTE for r in log_records(batch)):
            append_line(batch / ATTEMPTS, _note(info))
            lines.append("the lock's note was missing from the attempt log: added")
        return EXIT_LOCKED, lines
    a = assess(batch, reference_dir, now)
    states, check = a["states"], a["reference_check"]
    cells = _cell_counts(states, at_lock=False)
    head = (f"cells with a run index below {MAX_RUNS}: settled {cells['settled']}, not settled {cells['not_settled']}"
            + (f" ({_open_cells(states)})" if cells["not_settled"] else ""))
    if a["condition"] is None:
        return EXIT_NOT_YET, [f"not locked: the confirmatory data of {show(batch)} cannot be locked yet "
                              "(analysis plan §2); nothing is written", head, _check_line(check),
                              "they are locked once every cell is settled and the reference check is closed, and "
                              "once Dec 12, 23:59 (New York) has passed at the latest"] + _guidance(states, batch)
    written = datetime.now(ZONE)
    info = {"locked_at": a["now"].isoformat(timespec="seconds"), "written_at": written.isoformat(timespec="seconds"),
            "time_given": now is not None, "condition": a["condition"], "R": a["R"], "max_runs": MAX_RUNS,
            "reference_check": check, "cells": _cell_counts(states, at_lock=True),
            "rule": "analysis plan §2, §9; settled by failures.grid_states"}
    tmp = batch / (LOCK + ".tmp")
    tmp.write_text(json.dumps(info, indent=1) + "\n")
    os.replace(tmp, batch / LOCK)
    append_line(batch / ATTEMPTS, _note(info))
    why = ("every cell is settled and the reference check is closed" if a["condition"] == "settled"
           else "Dec 12, 23:59 has passed")
    after = info["cells"]
    lines = [f"locked the confirmatory data of {show(batch)} at {info['locked_at']} ({why}): R = {a['R']}",
             f"cells with a run index below {MAX_RUNS} at the lock: settled {after['settled']} of {after['grid']} "
             f"(unresolved {after['unresolved']}), not settled {after['not_settled']}", _check_line(check),
             f"wrote {show(batch / LOCK)}; the attempt log records the lock"]
    if a["R"] < MAX_RUNS:
        lines.append(f"run indices {a['R']} and above are not used (analysis plan §2): score on the full data with "
                     f"python -m clinforma.eval.fullscore export <rescored folder> --runs {a['R']} ...")
    lines.append("nothing is run or rerun in this folder any more; the tables are built once, now")
    return EXIT_LOCKED, lines


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m clinforma.eval.lock", description=__doc__.split("\n\n")[0],
                                 epilog="Exit codes: 0 locked (now or before); 1 not yet, nothing written; 2 usage; "
                                        "3 refused.")
    ap.add_argument("batch", help="the batch folder the runner wrote, e.g. results/eval/heldout")
    ap.add_argument("--reference-check", metavar="DIR",
                    help="the --out folder of scripts/reference_check.py (answers.json and key.json)")
    ap.add_argument("--now", metavar="ISO-TIME",
                    help="the time of the lock (default: now; without a zone, New York time)")
    args = ap.parse_args(argv)
    try:
        now = parse_time(args.now) if args.now else None
    except ValueError:
        print(f"refused: --now {args.now!r} is not an ISO time such as 2026-12-10T08:00", file=sys.stderr)
        return EXIT_REFUSED
    try:
        code, lines = lock_batch(Path(args.batch), args.reference_check, now)
    except LockRefused as e:
        print(f"refused: {e}", file=sys.stderr)
        return EXIT_REFUSED
    print("\n".join(lines))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
