"""Read the scored runs of a batch: ``results/eval/<name>/scores.jsonl``, one JSON object per line.

The batch runner appends a row each time a run is scored. Redoing runs that are already scored (``--force``)
therefore leaves two rows for the same system, task and run index, and a reader that counted both would double
that run in every total and narrow every interval. So every reader takes its rows from ``load_rows``, which keeps
one row per cell: the last one in the file, that is, the latest attempt.

Rows are plain dicts. A row written before a Score field existed simply lacks that key; nothing here needs any
key beyond ``task_id`` and ``system``. A line that is not JSON fails loudly, except a last line that a stopped runner
left unfinished: it is ignored with a warning, and the runner moves it to ``scores.jsonl.cut`` before it appends the
next row (``set_aside_cut_line``).

The tools that read a batch also share the rule for what they may show of it: ``is_heldout`` says when only
aggregate numbers may be printed, and ``library_messages_silenced`` keeps library log messages off the console
while held-out configs are evaluated. ``rescore_info`` tells how the rows of a rescored batch were scored.
``stamped``, ``stamped_json`` and ``stamp_report`` put the preview stamp that ``fulldata.check`` returns at the top
of what a tool writes or prints, when the folder does not hold correctness on the full data.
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

    A line that is not JSON raises ValueError: dropping it silently would shrink a system's denominator. The one
    exception is a last line that no newline closes (``cut_last_line``): a runner was stopped while it wrote that
    row, before it wrote the attempt's record, so its cell is not settled and is run (or scored) again. That line is
    ignored, and one line on stderr says so (``_warn_cut``).
    """
    p = scores_path(path)
    if not p.exists():
        return []
    text = p.read_text()
    lines = text.splitlines()
    out = []
    for i, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError as e:
            if i == len(lines) and not text.endswith("\n"):
                _warn_cut(p, i)
                continue
            raise ValueError(f"{p}: line {i} is not JSON ({e.msg})") from e
    return out


CUT_SUFFIX = ".cut"
"""``set_aside_cut_line`` moves a cut last line of ``scores.jsonl`` to ``scores.jsonl.cut``."""

_WARNED_CUT: set[tuple[Path, int]] = set()
"""(scores file, line number) pairs whose cut last line this process has already reported on stderr."""


def _warn_cut(scores: Path, line: int) -> None:
    """Say on stderr, once per file and line in a process, that the last line of a scores file was cut short and is
    ignored. The line number only: the line names a task, and a held-out batch may show aggregate numbers only."""
    key = (scores.resolve(), line)
    if key in _WARNED_CUT:
        return
    _WARNED_CUT.add(key)
    print(f"warning: {scores}: line {line} was cut short (its writer was stopped before the line was complete) and "
          "is ignored: its cell has no score row", file=sys.stderr)


def _cut_tail(data: bytes) -> bytes | None:
    """The last line of a file's content when it was cut short: not closed by a newline, not blank, and not JSON."""
    tail = data.rpartition(b"\n")[2]
    if not tail.strip():
        return None
    try:
        json.loads(tail.decode("utf-8", errors="replace"))
    except ValueError:
        return tail
    return None


def cut_last_line(path: str | Path) -> int | None:
    """The number of the last line of a scores file when that line was cut short (``_cut_tail``); None when it was
    not, or when there is no file."""
    p = scores_path(path)
    data = p.read_bytes() if p.is_file() else b""
    return data.count(b"\n") + 1 if _cut_tail(data) is not None else None


def set_aside_cut_line(path: str | Path) -> int | None:
    """Move a cut last line of a scores file (``cut_last_line``) to ``<file>.cut`` and return its line number; None
    when there is none, and then nothing is written.

    The runner appends a row after closing a cut last line with a newline, which would leave the cut line in the
    middle of the file, where it fails every reader. So the runner calls this before it appends. The line is kept
    (appended to ``<file>.cut``, closed by a newline) before the scores file is cut back to its last full line.
    """
    p = scores_path(path)
    data = p.read_bytes() if p.is_file() else b""
    tail = _cut_tail(data)
    if tail is None:
        return None
    line = data.count(b"\n") + 1
    with open(p.with_name(p.name + CUT_SUFFIX), "ab") as f:
        f.write(tail + b"\n")
    with open(p, "r+b") as f:
        f.truncate(len(data) - len(tail))
    return line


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


PREVIEW_KEY = "preview"
"""The key that a preview's JSON output (and every line of a preview's JSON-lines file) carries first."""


def stamped(text: str, stamp: str | None) -> str:
    """``text`` behind ``stamp`` and an empty line, so that it starts with the stamp; ``text`` as it is when
    ``stamp`` is None.

    ``stamp`` is what ``fulldata.check`` returned: None for a folder scored on the full data, else the preview stamp
    (analysis plan §3: the result on the demo data is a development preview and is never reported as a result).
    """
    return text if stamp is None or text.startswith(stamp) else f"{stamp}\n\n{text}"


def stamped_json(obj: dict, stamp: str | None) -> dict:
    """``obj`` with ``"preview": stamp`` as its first key (an older stamp is replaced); a copy of ``obj`` as it is
    when ``stamp`` is None."""
    if stamp is None:
        return dict(obj)
    return {PREVIEW_KEY: stamp, **{k: v for k, v in obj.items() if k != PREVIEW_KEY}}


FOR_HOWIE = ("FOR HOWIE'S EYES ONLY: held-out task ids and per-task values (CLAUDE.md hard rule 2). Do not commit, "
             "paste or share this file, and give it to no model or agent.")
"""The first line of a file that names held-out tasks or gives per-task values of a held-out batch (``describe
--per-task``, ``confirm --list``). Every other output of a held-out batch is aggregate."""

FOR_HOWIE_KEY = "for_howies_eyes"
"""The first key of such a JSON file, whose value is ``FOR_HOWIE``."""


def for_howie(text: str) -> str:
    """``text`` behind ``FOR_HOWIE`` and an empty line, so that its first line says whose eyes it is for."""
    return f"{FOR_HOWIE}\n\n{text}"


def for_howie_json(obj: dict) -> dict:
    """``obj`` with ``"for_howies_eyes": FOR_HOWIE`` as its first key."""
    return {FOR_HOWIE_KEY: FOR_HOWIE, **{k: v for k, v in obj.items() if k != FOR_HOWIE_KEY}}


def stamp_report(folder: str | Path, stamp: str | None) -> None:
    """Stamp the report that ``report.write_report`` wrote into ``folder``: ``table.md`` starts with the stamp and
    ``summary.json`` gets ``"preview"`` as its first key. Nothing changes when ``stamp`` is None, and a file that is
    not there is not written. A figure holds no line of text; it lies next to the stamped table and summary."""
    if stamp is None:
        return
    d = Path(folder)
    table, summary = d / "table.md", d / "summary.json"
    if table.is_file():
        table.write_text(stamped(table.read_text(), stamp))
    if summary.is_file():
        data = json.loads(summary.read_text())
        if isinstance(data, dict):
            summary.write_text(json.dumps(stamped_json(data, stamp), indent=1, default=str))
