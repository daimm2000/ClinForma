"""Read the scored runs of a batch: ``results/eval/<name>/scores.jsonl``, one JSON object per line.

The batch runner appends a row each time a run is scored. Redoing runs that are already scored (``--force``)
therefore leaves two rows for the same system, task and run index, and a reader that counted both would double
that run in every total and narrow every interval. So every reader takes its rows from ``load_rows``, which keeps
one row per cell: the last one in the file, that is, the latest attempt.

Rows are plain dicts. A row written before a Score field existed simply lacks that key; nothing here needs any
key beyond ``task_id`` and ``system``.

The tools that read a batch also share the rule for what they may show of it: ``is_heldout`` says when only
aggregate numbers may be printed, and ``library_messages_silenced`` keeps library log messages off the console
while held-out configs are evaluated. ``rescore_info`` tells how the rows of a rescored batch were scored.
"""

from __future__ import annotations

import json
import logging
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from clinforma.paths import REPO_ROOT

Cell = tuple[str, str, int]
"""(label or system, task id, run index): one planned run of a batch."""

RESCORE_INFO = "rescore.json"
"""The file ``eval/rescore.py`` leaves in a batch folder it wrote."""

_WARNED: set[tuple[Path, int]] = set()
"""(scores file, duplicate rows dropped) pairs that this process has already reported on stderr."""


def scores_path(path: str | Path) -> Path:
    """The scores file of a batch folder (a path to the file itself is returned as it is)."""
    p = Path(path)
    return p / "scores.jsonl" if p.is_dir() else p


def cell(row: dict) -> Cell:
    """The cell a row belongs to. An ablation entry runs a system under its own label, so the label comes first."""
    return (row.get("label") or row["system"], row["task_id"], row.get("run_index", 0))


def read_rows(path: str | Path) -> list[dict]:
    """Every row in file order, duplicates included; an empty list when there is no scores file.

    A line that is not JSON raises ValueError: dropping it silently would shrink a system's denominator.
    """
    p = scores_path(path)
    if not p.exists():
        return []
    out = []
    for i, line in enumerate(p.read_text().splitlines(), 1):
        if not line.strip():
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError as e:
            raise ValueError(f"{p}: line {i} is not JSON ({e.msg})") from e
    return out


def duplicates(path: str | Path) -> list[Cell]:
    """The cells that have more than one row, in the order they first appear in the file."""
    seen: dict[Cell, int] = {}
    for r in read_rows(path):
        seen[cell(r)] = seen.get(cell(r), 0) + 1
    return [c for c, n in seen.items() if n > 1]


def _warn_dropped(scores: Path, dropped: int) -> None:
    """Say on stderr how many duplicate rows of a scores file were dropped: once per file and count in a process.

    One command often loads a batch several times (the rows, then the report built from them), and the same
    line each time reads like several problems. A load that drops another number of rows is reported again.
    """
    key = (scores.resolve(), dropped)
    if key in _WARNED:
        return
    _WARNED.add(key)
    print(f"warning: {scores}: {dropped} duplicate row(s) dropped (same system, task and run index); "
          "the last row of each is kept", file=sys.stderr)


def load_rows(path: str | Path) -> list[dict]:
    """One row per (label or system, task, run index): the last one in file order.

    When earlier rows of a cell were dropped, one line on stderr says how many (once, however often the same
    file is loaded in a process). It gives the count only, because the cells name tasks and a held-out batch may
    show aggregate numbers only (``duplicates`` lists the cells).
    """
    rows = read_rows(path)
    last: dict[Cell, dict] = {}
    for r in rows:
        last.pop(cell(r), None)          # re-insert, so the kept row stays where the latest attempt is in the file
        last[cell(r)] = r
    dropped = len(rows) - len(last)
    if dropped:
        _warn_dropped(scores_path(path), dropped)
    return list(last.values())


def rescore_info(batch: str | Path) -> dict | None:
    """What a rescoring recorded about the batch folder it wrote: where the task folders came from
    (``task_root``), which demo rows the demo comparison left out (``variant``: S1's spans), and the counts.

    None for a batch whose rows were scored by its own runs. A tool that evaluates configs again has to score a
    rescored batch the way its rows were scored, or it would describe another evaluation than the rows do.
    """
    p = Path(batch) / RESCORE_INFO
    if not p.is_file():
        return None
    info = json.loads(p.read_text())
    return info if isinstance(info, dict) else None


def is_heldout(rows: list[dict], batch: str | Path | None = None) -> bool:
    """True when the rows come from held-out tasks, so only aggregate numbers may be printed (CLAUDE.md hard rule 2).

    A row is held-out when its ``task_set`` is "heldout", is missing (the task folder then defaults to
    ``eval/tasks/heldout``) or names a folder with a ``heldout`` part (relative folders are taken from the
    repository root, as the batch runner does). A batch folder whose name contains "heldout" counts as held-out
    whatever its rows say.
    """
    if batch is not None and "heldout" in Path(batch).name:
        return True
    return any(_heldout_task_set(r.get("task_set")) for r in rows)


def _heldout_task_set(task_set: str | None) -> bool:
    if task_set is None or task_set == "heldout":
        return True
    if task_set == "dev":
        return False
    folder = Path(task_set)
    return "heldout" in (folder if folder.is_absolute() else REPO_ROOT / folder).resolve().parts


@contextmanager
def library_messages_silenced(on: bool = True) -> Iterator[None]:
    """Keep every library log message off the console inside the block (nothing changes when ``on`` is False).

    ACES logs warnings that quote the config it runs (a predicate name, the one label every row got), and Python
    prints the warnings of a logger that has no handler to stderr. While the configs of a held-out batch are
    evaluated that would show more than aggregate numbers. A failure is not silenced: it is still raised.
    """
    before = logging.root.manager.disable
    if on:
        logging.disable(logging.CRITICAL)
    try:
        yield
    finally:
        logging.disable(before)
