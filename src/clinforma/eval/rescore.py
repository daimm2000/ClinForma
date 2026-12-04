"""Rescore a batch from its saved runs, with the scoring code and the task folders as they are now.

    python -m clinforma.eval.rescore results/eval/<name> --out results/eval/<name>-<tag>
        [--task-root DIR] [--same-minute-free] [--only-labels LABEL ...] [--runs N] [--demo-preview]

A batch's ``scores.jsonl`` is written while its runs happen, by the scorer and the task folders of that day. When a
reference config, a hidden patient or the scorer is corrected afterwards, the runs themselves stay valid (a system
never sees a task's hidden files), but their scores are stale. This tool scores every run again from its saved
``results/runs/<run_id>/state.json``. It calls no model and starts no run.

It never writes into the batch it reads. ``--out`` must be a new or empty folder, and receives:

- ``scores.jsonl``: one row per source row, in the same order. A rescored row holds every current Score field,
  plus the keys the batch runner added (``label``, ``task_set``, ``returncode``, ``user``, and any other key that
  is not a Score field). A row whose run folder is gone cannot be rescored and is copied as it was;
- ``config.resolved.yaml``: a copy of the batch's (with ``--only-labels``, its ``systems`` list keeps only those
  labels, and with a run limit its ``runs`` and every session's are at most the limit, so the runs the new batch
  plans are the runs it holds);
- ``rescore.json``: where the rows came from, how they were scored (the task root and the variant, with the
  spans it left out), how many were rescored or copied, for every Score field the source rows already had, in
  how many rows its value changed, the rows whose status changed (``verdict_changes``: label, task, run index,
  old and new status; for a held-out batch only their number, ``verdict_changes_count``, since the rows name
  held-out tasks: the list goes to ``logs/verdict_changes.json``, which git ignores (``results/eval/*/logs/``) and
  whose first key says it is for Howie's eyes, ``rows.for_howie_json``), and how many runs the batch runner
  attempted that have no score row (``runs_without_row``). With a run limit: ``runs`` (the limit), ``runs_from``
  (``--runs`` or ``lock.json``), and ``left_out_runs``, how many rows of the kept labels it left out (None for a
  held-out batch, whose later rows are not counted); ``source_rows`` then counts the rows below the limit. Once the
  batch is locked, the rows from after the lock are left out too (``lock.without_after_lock``: outside the
  confirmatory data): those of the attempts that ended after the time of the lock or were made after it, with the
  runner's records of those attempts, and those scored after it (stamped ``after_lock``); ``left_out_after_lock``
  counts them. The error analysis reads it to analyse the new batch the way it was scored;
- ``attempts.jsonl``, the batch runner's line per attempt, and ``errors.jsonl``, the crash log of batches run before
  attempts.jsonl existed (a line per crashed run), when the batch has them (with ``--only-labels``, the lines of
  those labels, and every note such as the lock's). A run that crashed has no score row, so without them the new
  folder could not tell that the run was ever tried;
- ``lock.json``: a copy of the batch's, once its confirmatory data are locked (``eval/lock.py``), so that the
  steps after the lock find it in the new folder;
- ``summary.json``, ``table.md`` and the figures: the usual report (``eval/report.py``) of the new rows. The new
  rows hold correctness on the demo data and the hidden patients, which is a development preview (plan §3;
  ``fulldata.check``): ``table.md`` and stdout start with ``fulldata.PREVIEW_STAMP`` and ``summary.json`` gets
  ``"preview"`` first. For a held-out batch no report is written unless ``--demo-preview`` is given (then without
  figures, which cannot carry the stamp); stdout names the commands that score the new folder on the full data
  (``eval/fullscore.py``). ``rescore.json`` records whether a report was written (``report``) and whether it waits
  for the lock (``report_waits_for_lock``; with the run limit below no rescoring that the lock would hold back is
  made, so this is False).

Options:

- ``--task-root DIR`` takes every task folder from ``DIR/<task_id>``, instead of the folder each row's ``task_set``
  names (the rule of ``eval/errors.py``). Use it to score against a corrected copy of the tasks.
- ``--same-minute-free`` is S1 (plan §8): for every demo subject with a discharge and an admission of the same
  kind in the same minute, the rows whose prediction time lies from the admission of the stay that ends at that
  minute to the discharge of the stay that starts at it are left out of the reference's and the config's demo rows
  (``scorer.same_minute_spans``); the subject's other rows stay. On such stays two faithful configs for one task
  give different rows only because they are built differently, so this variant shows how many verdicts rest on
  that. Each rescored row records how many reference and config rows were left out (``ref_rows_excluded``,
  ``demo_rows_excluded``).
- ``--only-labels`` keeps and rescores the rows of these system labels only. The other rows are left out of the
  new batch, so every row in it is scored by the same code against the same task folders.
- ``--runs N`` keeps the rows, and the runner's records, of run indices below N (``run_limit``; plan §2). Once the
  batch is locked, cells with a run index of R or more are not used: the limit is R of ``lock.json`` by default,
  and more than R is refused. Before the lock the score rows of run index 1 and 2 of a held-out batch are not
  read, so a held-out batch that holds them is rescored only with ``--runs 1`` (run index 0, the talk data); a
  ``lock.json`` that gives no R counts as no lock.

For a held-out batch only counts are printed: no task, no row, no library warning and no error message
(CLAUDE.md hard rule 2).
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import yaml

from clinforma.eval import failures, fulldata
from clinforma.eval import lock as data_lock
from clinforma.eval.check_task import TaskFolder, load_task
from clinforma.eval.errors import LOGS, task_folder
from clinforma.eval.report import write_report
from clinforma.eval.rows import (RESCORE_INFO, Cell, cell, for_howie_json, is_heldout, library_messages_silenced,
                                 read_rows, stamp_report)
from clinforma.eval.scorer import Score, Span, same_minute_spans, score_run
from clinforma.orchestrator import git_commit
from clinforma.paths import REPO_ROOT, runs_dir
from clinforma.state import RunState

SCORE_FIELDS = tuple(f for f in Score.model_fields if f != "details")
"""What a score row holds of a Score: every field but the per-patient details, which stay in the run folder."""


RETIRED_FIELDS = ("demo_subjects_excluded",)
"""Score fields that no longer exist: a source row that has one does not carry it into the rescored row, where it
would describe a metric the row was not scored with (S1 left out whole subjects before it left out spans)."""


VERDICT_CHANGES = Path(LOGS) / "verdict_changes.json"
"""Where a held-out rescoring lists the rows whose status changed (label, task, run index, old and new status): in
the new folder's ``logs/``, which git ignores, behind ``rows.FOR_HOWIE``, since the rows name held-out tasks.
``rescore.json`` gives their number only (``verdict_changes_count``)."""


RUNNER_LOGS = ("attempts.jsonl", "errors.jsonl")
"""Where the batch runner records its runs besides the score rows: ``attempts.jsonl``, one line per attempt, and
``errors.jsonl``, the crash log of batches run before attempts.jsonl existed (one line per crashed run). They are the
only trace of a run that left no score row."""


class RescoreError(Exception):
    """The rescoring cannot start as asked. The message never names a held-out task, so it is always shown."""


class Withheld(Exception):
    """A failure while rescoring a held-out batch. It carries the kind of error only, never its message."""


@dataclass(frozen=True)
class Change:
    """One Score field of one row whose value is no longer what the source row says."""

    cell: Cell
    field: str
    old: object
    new: object


@dataclass
class Rescored:
    """The rows of the new batch, in source order, and what the rescoring did to them."""

    rows: list[dict] = field(default_factory=list)
    rescored: int = 0
    missing_run: int = 0
    changes: list[Change] = field(default_factory=list)

    def changed(self) -> dict[str, int]:
        """Per field, the number of rows whose value changed (fields in Score order; unchanged fields left out)."""
        return _by_field(self.changes)

    def verdict_changes(self) -> list[dict]:
        """The rows whose status changed, in source order: label, task, run index, old and new status."""
        return [{"label": c.cell[0], "task_id": c.cell[1], "run_index": c.cell[2], "old": c.old, "new": c.new}
                for c in self.changes if c.field == "status"]

    def changed_by_label(self) -> dict[str, dict[str, int]]:
        """The same counts for each system label that has a changed row."""
        labels = sorted({c.cell[0] for c in self.changes})
        return {lab: _by_field([c for c in self.changes if c.cell[0] == lab]) for lab in labels}


def _by_field(changes: list[Change]) -> dict[str, int]:
    seen = [c.field for c in changes]
    return {f: seen.count(f) for f in SCORE_FIELDS if f in seen}


def task_dir(row: dict, task_root: str | Path | None = None) -> Path:
    """The task folder a row is scored against: ``task_root/<task_id>`` when a root is given, else the folder its
    ``task_set`` names."""
    if task_root is not None:
        return Path(task_root) / row["task_id"]
    return task_folder(row.get("task_set"), row["task_id"])


def saved_state(run_id: str | None) -> Path | None:
    """The saved state of a run, or None when the row names no run or its run folder holds no state."""
    if not run_id:
        return None
    path = runs_dir() / run_id / "state.json"
    return path if path.is_file() else None


def changed_fields(old: dict, new: dict) -> list[str]:
    """The Score fields the old row already had whose value differs in the new row, in Score order.

    A field the old row lacks was added to Score after the row was written: its value is new, not changed. Keys
    that are not Score fields belong to the batch runner and are carried over, so they cannot change.
    """
    return [f for f in SCORE_FIELDS if f in old and old[f] != new.get(f)]


def rescore_row(row: dict, task: TaskFolder, state: RunState,
                exclude_demo_spans: Iterable[Span] | None = None) -> dict:
    """A row scored again from the run's saved state; what the batch runner added to the old row is kept."""
    score = score_run(task, state, exclude_demo_spans=exclude_demo_spans)
    new = json.loads(score.model_dump_json(exclude={"details"}))
    new.update((k, v) for k, v in row.items() if k not in Score.model_fields and k not in RETIRED_FIELDS)
    return new


def rescore_rows(rows: list[dict], *, task_root: str | Path | None = None,
                 exclude_demo_spans: Iterable[Span] | None = None) -> Rescored:
    """Score every row again, in order. A row without a saved run is copied as it is and counted."""
    tasks: dict[Path, TaskFolder] = {}
    out = Rescored()
    for row in rows:
        state_file = saved_state(row.get("run_id"))
        if state_file is None:
            out.rows.append(row)
            out.missing_run += 1
            continue
        folder = task_dir(row, task_root)
        if folder not in tasks:
            tasks[folder] = load_task(folder)
        new = rescore_row(row, tasks[folder], RunState.load(state_file), exclude_demo_spans)
        out.changes += [Change(cell(row), f, row[f], new.get(f)) for f in changed_fields(row, new)]
        out.rows.append(new)
        out.rescored += 1
    return out


def missing_task_folders(rows: list[dict], task_root: str | Path | None = None) -> list[Path]:
    """The task folders that the rows to rescore need and that do not exist (rows without a saved run need none)."""
    folders = {task_dir(r, task_root) for r in rows if saved_state(r.get("run_id")) is not None}
    return sorted(f for f in folders if not f.is_dir())


def runner_records(source: Path, name: str, only_labels: list[str] | None = None) -> list[dict]:
    """The records of one of the batch runner's logs (``RUNNER_LOGS``) in a batch folder, in file order.

    Left out: a line that is not a JSON object (a killed runner can cut its last line short); a record of the
    error analysis, which once wrote under the name of the crash log of batches run before attempts.jsonl existed
    (``errors.jsonl``) and gives every record a ``category``; and, with ``only_labels``, the records of other
    labels. A note in the attempt log (a record with ``kind``, such as the lock's) is about the whole batch and is
    kept whatever ``only_labels`` says; it is no attempt, and every reader of the log skips it
    (``failures.is_attempt``).
    """
    path = source / name
    if not path.is_file():
        return []
    out = []
    for line in path.read_text().splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if not isinstance(rec, dict) or "category" in rec:
            continue
        if (only_labels is not None and failures.is_attempt(rec)
                and (rec.get("label") or rec.get("system")) not in only_labels):
            continue
        out.append(rec)
    return out


def without_row(records: Iterable[dict], rows: list[dict]) -> int:
    """How many runs the batch runner's records name that have no score row among ``rows``: runs that crashed or
    ended without a score and were not redone since. A record that names no run is passed over."""
    named = {(r.get("label") or r.get("system"), r.get("task_id"), r.get("run_index", 0))
             for r in records if failures.is_attempt(r)}
    return len({c for c in named if c[0] is not None and c[1] is not None} - {cell(r) for r in rows})


def _label(entry: str | dict) -> str:
    """The label of one ``systems`` entry of a batch config: a bare system name, or a mapping with its own label."""
    return entry if isinstance(entry, str) else entry.get("label") or entry["system"]


def label_order(config: dict | None) -> list[str] | None:
    """The system labels in the order of the batch config, so the new table lists the systems as the old one does."""
    return [_label(it) for it in (config or {}).get("systems") or []] or None


def config_for(config: dict, only_labels: list[str] | None) -> dict:
    """The batch config of the new batch: the source's, with only the kept labels in ``systems``.

    A reader that compares the rows with the runs the config plans (labels x tasks x run indices) would otherwise
    count every left-out label as missing runs.
    """
    if only_labels is None:
        return config
    return {**config, "systems": [it for it in config.get("systems") or [] if _label(it) in only_labels]}


def counts_only(rows: list[dict], source: Path, out: Path, task_root: Path | None = None) -> bool:
    """True when only aggregate numbers may be shown: held-out rows, a held-out batch name on either side, or a
    task folder under a ``heldout`` folder."""
    if is_heldout(rows, source) or "heldout" in out.name:
        return True
    return any("heldout" in task_dir(r, task_root).resolve().parts for r in rows)


def _shown(path: Path) -> str:
    """A path as it is recorded and printed: from the repository root when it lies inside the repository, else in
    full, so that it means the same from any working directory."""
    try:
        return str(path.resolve().relative_to(REPO_ROOT))
    except ValueError:
        return str(path.resolve())


def _n(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def _check_folders(source: Path, out: Path) -> None:
    """Refuse a source without scores, and an ``--out`` that would overwrite the source or an earlier result."""
    if not (source / "scores.jsonl").is_file():
        raise RescoreError(f"no scores.jsonl in {source}")
    if out.resolve() == source.resolve() or source.resolve() in out.resolve().parents:
        raise RescoreError("--out is the batch being rescored or lies inside it; a rescoring never writes there")
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise RescoreError(f"--out {out} exists and is not empty; give a new folder")


def _rows_to_rescore(source: Path, only_labels: list[str] | None) -> tuple[list[dict], list[dict]]:
    """Every row of the source, and the ones to rescore (all of them, or those of the given labels)."""
    try:
        rows = read_rows(source)
    except ValueError as e:                                   # a line that is not JSON: the message gives its number
        raise RescoreError(str(e)) from None
    if not rows:
        raise RescoreError(f"{source / 'scores.jsonl'} holds no rows")
    if only_labels is None:
        return rows, rows
    labels = sorted({cell(r)[0] for r in rows})
    unknown = [lab for lab in only_labels if lab not in labels]
    if unknown:
        raise RescoreError(f"no row has the label {', '.join(unknown)} (the batch has: {', '.join(labels)})")
    return rows, [r for r in rows if cell(r)[0] in only_labels]


def run_limit(source: Path, rows: list[dict], heldout: bool, runs: int | None, *,
              step: str = "a rescoring") -> tuple[int | None, str | None]:
    """(the run indices the rescoring keeps: those below the limit, None for all; where the limit comes from).

    By the lock of the confirmatory data (plan §2, ``eval/lock.py``). Once ``lock.json`` gives R, cells with a run
    index of R or more are not used: the limit is R, or ``runs`` when it asks for fewer, and more is refused.
    Before the lock the score rows of run index 1 and 2 of a held-out batch are not read, so a held-out source that
    holds them (a score row or an attempt, ``lock.later_runs``) is refused unless ``runs`` is 1. A ``lock.json``
    that cannot be read or gives no R counts as no lock (``lock.lock_r``). ``step`` names the step in the refusal
    (``fullscore export`` keeps the run indices by the same rule). Raises RescoreError."""
    if runs is not None and runs < 1:
        raise RescoreError(f"--runs {runs}: give 1 or more (the run indices below it are kept)")
    r = data_lock.lock_r(source)
    if r is not None:
        if runs is not None and runs > r:
            raise RescoreError(f"--runs {runs} goes beyond R = {r} of the lock ({data_lock.LOCK}): cells with a run "
                               f"index of {r} or more are not used (analysis plan §2)")
        return (r, "lock.json") if runs is None else (runs, "--runs")
    if heldout and runs != 1 and data_lock.later_runs(source, rows):
        raise RescoreError(data_lock.lock_first(source) + f" Until then {step} keeps run index 0 alone: --runs 1.")
    return runs, ("--runs" if runs is not None else None)


def _below(records: list[dict], limit: int | None) -> list[dict]:
    """The rows or runner records with a run index below ``limit`` (all when it is None); a note in the attempt log
    (``failures.is_attempt``) is about the whole batch and is kept."""
    if limit is None:
        return records
    return [r for r in records if not failures.is_attempt(r) or _run_index(r) < limit]


def _run_index(rec: dict) -> int:
    value = rec.get("run_index", 0)
    return value if isinstance(value, int) else 0


def config_capped(config: dict, runs: int) -> dict:
    """The batch config of a copy that keeps the run indices below ``runs``: its ``runs`` and every session's at most
    ``runs``, so that the grid the copy plans (``evaluate.py``, ``resolved_grid``) is the grid it holds."""
    out = dict(config)
    if isinstance(out.get("runs"), int):
        out["runs"] = min(out["runs"], runs)
    if isinstance(out.get("sessions"), list):
        out["sessions"] = [{**x, "runs": min(x["runs"], runs)} if isinstance(x, dict) and isinstance(x.get("runs"), int)
                           else x for x in out["sessions"]]
    return out


def _batch_config(source: Path) -> dict | None:
    path = source / "config.resolved.yaml"
    config = yaml.safe_load(path.read_text()) if path.is_file() else None
    return config if isinstance(config, dict) else None


def _write(source: Path, out: Path, res: Rescored, info: dict, figures: bool,
           logs: dict[str, list[dict]] | None = None, stamp: str | None = None) -> None:
    """The new batch folder: rows, the batch runner's logs, the batch config, what the rescoring did (for a held-out
    batch the rows whose status changed in ``VERDICT_CHANGES``), and the report when ``info["report"]`` says so
    (stamped with ``stamp``)."""
    out.mkdir(parents=True, exist_ok=True)
    (out / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in res.rows))
    for name, records in (logs or {}).items():
        if records:
            (out / name).write_text("".join(json.dumps(r) + "\n" for r in records))
    config = _batch_config(source)
    if config is not None and info["only_labels"] is not None:
        config = config_for(config, info["only_labels"])
    if config is not None and info.get("runs") is not None:
        config = config_capped(config, info["runs"])
    if config is not None and config != _batch_config(source):
        (out / "config.resolved.yaml").write_text(yaml.safe_dump(config, sort_keys=False))
    elif (source / "config.resolved.yaml").is_file():
        shutil.copyfile(source / "config.resolved.yaml", out / "config.resolved.yaml")
    if (source / data_lock.LOCK).is_file():     # the lock of the confirmatory data goes with the data
        shutil.copyfile(source / data_lock.LOCK, out / data_lock.LOCK)
    (out / RESCORE_INFO).write_text(json.dumps(info, indent=1) + "\n")
    if info["heldout"]:                         # the rows name held-out tasks: for Howie's eyes, where git ignores them
        (out / VERDICT_CHANGES).parent.mkdir(exist_ok=True)
        (out / VERDICT_CHANGES).write_text(
            json.dumps(for_howie_json({"verdict_changes": res.verdict_changes()}), indent=1) + "\n")
    if info.get("report", True):
        write_report(out, order=label_order(config), per_task=not info["heldout"], figures=figures)
        stamp_report(out, stamp)


def _first_missing(folder: Path) -> Path | None:
    """The topmost folder that does not exist yet on the way to ``folder``, which is what making ``folder`` would
    create; None when ``folder`` exists."""
    missing = None
    for p in (folder, *folder.parents):
        if p.exists():
            break
        missing = p
    return missing


def _discard(out: Path, created: Path | None) -> None:
    """Take back a batch folder that was only partly written, so that the same command can be given again.

    ``created`` is the topmost folder the writing had to make (``_first_missing``, asked before the writing): it
    is removed with everything in it. When ``out`` was already there (and empty, or the rescoring would have been
    refused), it is emptied and kept. A removal that fails is passed over: the failure being reported is the one
    that stopped the writing.
    """
    if created is not None:
        shutil.rmtree(created, ignore_errors=True)
        return
    for p in out.iterdir():
        if p.is_dir() and not p.is_symlink():
            shutil.rmtree(p, ignore_errors=True)
        else:
            p.unlink(missing_ok=True)


def rescore_batch(source: str | Path, out: str | Path, *, task_root: str | Path | None = None,
                  same_minute_free: bool = False, only_labels: list[str] | None = None,
                  figures: bool = True, demo_preview: bool = False, runs: int | None = None) -> tuple[dict, Rescored]:
    """Rescore the batch in ``source`` into the new folder ``out``; returns the content of rescore.json and the
    rescoring itself.

    The new rows hold demo-based correctness, so the report is a preview (``fulldata.check`` on ``out``): stamped,
    and for a held-out batch written only with ``demo_preview`` (and then without figures). ``runs`` keeps the run
    indices below it (``run_limit``, plan §2: R of the lock by default and never more; before the lock 1 for a
    held-out batch that holds later run indices, which is refused otherwise); the rows and runner records above it
    stay behind, so the new folder of a held-out batch holds run index 0 alone or the confirmatory data.

    Everything that can be checked is checked before the first row is scored, and nothing is written until every
    row is scored, so a rescoring that is refused or fails on a row leaves no folder behind. When the writing
    itself fails (the report is built last), what was written is removed again: ``out`` is never left half
    built, and the same command can be given again. Raises RescoreError when it cannot start, and Withheld when a
    held-out batch fails on the way.
    """
    source, out = Path(source), Path(out)
    root = Path(task_root) if task_root is not None else None
    _check_folders(source, out)
    rows, kept = _rows_to_rescore(source, only_labels)
    heldout = counts_only(rows, source, out, root)
    limit, limit_from = run_limit(source, rows, heldout, runs)
    labelled = len(kept)
    rows, kept = _below(rows, limit), _below(kept, limit)
    below = len(kept)
    rows, kept = data_lock.without_after_lock(source, rows), data_lock.without_after_lock(source, kept)
    if not kept:
        raise RescoreError(f"no row to rescore has a run index below {limit}")
    missing = missing_task_folders(kept, root)
    if missing:
        where = "; say where the tasks are with --task-root" if heldout else ": " + ", ".join(map(str, missing))
        raise RescoreError(f"{_n(len(missing), 'task folder')} not found{where}")
    spans = same_minute_spans() if same_minute_free else []
    info = {
        "source": _shown(source),
        "rescored_at": datetime.now().isoformat(timespec="seconds"),
        "git_commit": git_commit(),
        "heldout": heldout,
        "task_root": _shown(root) if root is not None else None,
        "only_labels": list(only_labels) if only_labels is not None else None,
        "variant": {"same_minute_free": same_minute_free, "excluded_demo_spans": [sp.to_json() for sp in spans]},
        "source_rows": len(rows),
        "left_out": len(rows) - len(kept),
        "duplicate_rows": len(kept) - len({cell(r) for r in kept}),
        "runs": limit,
        "runs_from": limit_from,
        "left_out_runs": None if heldout else labelled - below,
        "left_out_after_lock": below - len(kept),
    }
    created = _first_missing(out)
    try:
        with library_messages_silenced(heldout):
            res = rescore_rows(kept, task_root=root, exclude_demo_spans=spans if same_minute_free else None)
            logs = {name: data_lock.without_after_lock(source, _below(runner_records(source, name, only_labels), limit))
                    for name in RUNNER_LOGS}
            verdicts = res.verdict_changes()       # they name held-out tasks: a number here, the list in logs/
            info.update(rows=len(res.rows), rescored=res.rescored, missing_run=res.missing_run,
                        changed=res.changed(), changed_by_label=res.changed_by_label(),
                        **({"verdict_changes_count": len(verdicts)} if heldout else {"verdict_changes": verdicts}),
                        runs_without_row=without_row([r for recs in logs.values() for r in recs], res.rows))
            stamp, report = report_stamp(out, res.rows, heldout, demo_preview)
            waits = heldout and data_lock.lock_r(source) is None and any(
                _run_index(r) > 0 for r in kept + failures.attempt_records([x for v in logs.values() for x in v]))
            info["report"] = report and not waits
            info["report_waits_for_lock"] = waits
            try:
                _write(source, out, res, info, figures and not heldout, logs, stamp)
            except BaseException:                              # an interrupt too: a half-built folder blocks the retry
                _discard(out, created)
                raise
    except Exception as e:
        if not heldout:
            raise
        raise Withheld(type(e).__name__) from None             # the message could quote a held-out task
    return info, res


def report_stamp(out: Path, rows: list[dict], heldout: bool, demo_preview: bool) -> tuple[str | None, bool]:
    """(the stamp of the new folder's report, whether a report is written): ``fulldata.check`` on the new folder.
    A rescoring writes no ``fullscore.json``, so its rows are a preview; a held-out one gets no report unless
    ``demo_preview``."""
    try:
        return fulldata.check(out, rows, heldout=heldout, demo_preview=demo_preview), True
    except fulldata.DemoPreviewRefused:
        return fulldata.PREVIEW_STAMP, False


def next_steps(out: Path) -> str:
    """What turns a rescored held-out folder into a result: scoring it on the full data (plan §3)."""
    shown = _shown(out)
    return (f"no report is written: held-out results are reported on full MIMIC-IV, not on the demo data (analysis "
            f"plan §3). Score the new folder on the full data: python -m clinforma.eval.fullscore export {shown} --out "
            f"results/fullscore/{out.name} ({fulldata.HELDOUT_EXPORT}); labels and compare on the cluster "
            f"(scripts/downstream/README.md, \"Full-data scoring\"); then python -m clinforma.eval.fullscore apply "
            f"{shown} --scores <scores file> --out {shown}-full. A preview report on the demo data: python "
            f"experiments/evaluate.py --table {shown} {fulldata.PREVIEW_OPTION}")


def _counts(changed: dict[str, int]) -> str:
    return ", ".join(f"{f} {n}" for f, n in changed.items())


def _verdict_change_count(info: dict) -> int:
    """The number of rows whose status changed, from ``rescore.json``: ``verdict_changes_count`` of a held-out batch,
    else the length of ``verdict_changes``."""
    return info["verdict_changes_count"] if "verdict_changes_count" in info else len(info["verdict_changes"])


def _print_result(info: dict, res: Rescored, out: Path, source: Path | None = None) -> None:
    """What changed: counts for every batch, and the changed rows themselves for a development batch (for a held-out
    batch, where they are listed). The new rows are demo-based, so the output starts with the preview stamp."""
    print(fulldata.PREVIEW_STAMP + "\n")
    print(f"rescored {info['rescored']} of {_n(info['rows'], 'row')} from {info['source']} into {_shown(out)}")
    if info["left_out"]:
        print(f"{_n(info['left_out'], 'row')} of other labels left out (--only-labels)")
    if info.get("runs") is not None:
        n, how = info["runs"], ("R of the lock" if info.get("runs_from") == "lock.json" else f"--runs {info['runs']}")
        print(f"run indices below {n} only ({how}): " + (f"the rows at run index {n} or above are left out"
                                                        if info.get("left_out_runs") is None else
                                                        f"{_n(info['left_out_runs'], 'row')} at run index {n} or above "
                                                        "left out"))
    late = info.get("left_out_after_lock")
    if late:
        print(f"{_n(late, 'row')} from after the lock left out (analysis plan §2; lock.json): the rows of attempts "
              "that ended after the time of the lock or were made after it, which stay behind with their records in "
              "the attempt log, and the rows scored after it (stamped after_lock) are outside the confirmatory data")
    if info["variant"]["same_minute_free"]:
        spans = info["variant"]["excluded_demo_spans"]
        subjects = len({sp["subject_id"] for sp in spans})
        print(f"same-minute-free: the rows in {_n(len(spans), 'span')} of {_n(subjects, 'demo subject')} left out of "
              f"the demo comparison; {_n(_verdict_change_count(info), 'row')} changed status")
    if info["runs_without_row"]:
        print(f"{_n(info['runs_without_row'], 'run')} that the batch runner attempted left no score row (crashed, or "
              "never scored): not in the rows or the table; the runner's own lines about them are copied")
    if not info["changed"]:
        print("no field of the source rows changed")
    else:
        print(f"fields of the source rows that changed (number of rows): {_counts(info['changed'])}")
        print("by system label:")
        for label, changed in info["changed_by_label"].items():
            print(f"  {label}: {_counts(changed)}")
    if info["heldout"] and _verdict_change_count(info):
        print(f"{_n(_verdict_change_count(info), 'row')} changed status: listed in {_shown(out / VERDICT_CHANGES)}, "
              "for Howie's eyes only (CLAUDE.md hard rule 2; git ignores results/eval/*/logs/)")
    if res.changes and not info["heldout"]:
        by_cell: dict[Cell, list[Change]] = {}
        for c in res.changes:
            by_cell.setdefault(c.cell, []).append(c)
        print("changed rows:")
        for (label, task_id, run_index), changes in by_cell.items():
            print(f"  {label} {task_id} r{run_index}: " + ", ".join(f"{c.field} {c.old} -> {c.new}" for c in changes))
    if not info.get("report", True):
        if info.get("report_waits_for_lock") and source is not None:
            print("\nno report is written before the lock: " + data_lock.lock_first(source))
        print("\n" + next_steps(out))
        print(f"wrote scores.jsonl and rescore.json to {_shown(out)}")
        return
    print("\n" + (out / "table.md").read_text())
    print(f"wrote scores.jsonl, rescore.json, summary.json and table.md to {_shown(out)}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m clinforma.eval.rescore", description=__doc__.split("\n\n")[0])
    ap.add_argument("batch", help="the batch folder to rescore, e.g. results/eval/dev (it is only read)")
    ap.add_argument("--out", required=True, help="a new or empty folder for the rescored batch")
    ap.add_argument("--task-root", metavar="DIR",
                    help="take every task folder from DIR/<task_id> instead of the rows' task set")
    ap.add_argument("--same-minute-free", action="store_true",
                    help="S1: leave the demo rows of the stays that meet at a same-minute discharge and admission "
                         "out of the demo comparison")
    ap.add_argument("--only-labels", nargs="+", metavar="LABEL",
                    help="keep and rescore only the rows of these system labels")
    ap.add_argument("--runs", type=int, metavar="N",
                    help="keep the run indices below N (default: all; R of lock.json once the batch is locked, and no "
                         "more). Before the lock a held-out batch with run index 1 or 2 needs --runs 1 (plan §2)")
    ap.add_argument(fulldata.PREVIEW_OPTION, action="store_true", dest="demo_preview",
                    help="held-out batch: write the report of the new rows as a preview on the demo data (stamped, no "
                         "figures); without it a held-out rescoring writes no report (analysis plan §3)")
    args = ap.parse_args(argv)
    try:
        info, res = rescore_batch(args.batch, args.out, task_root=args.task_root,
                                  same_minute_free=args.same_minute_free, only_labels=args.only_labels,
                                  demo_preview=args.demo_preview, runs=args.runs)
    except RescoreError as e:
        ap.error(str(e))
    except Withheld as e:
        print(f"error: the rescoring failed ({e}); the details are not shown for a held-out batch",
              file=sys.stderr)
        return 1
    if info["missing_run"]:
        print(f"warning: {_n(info['missing_run'], 'row')} without a saved run under {_shown(runs_dir())}: "
              "copied unchanged, not rescored", file=sys.stderr)
    _print_result(info, res, Path(args.out), Path(args.batch))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
