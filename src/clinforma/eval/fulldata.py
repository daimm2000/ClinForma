"""Which correctness a batch folder holds: the full data's, or the demo preview's.

Decided Dec 4, 2026 (docs/PROGRESS.md, Decisions; docs/analysis_plan.md §3): results are reported on full MIMIC-IV.
The score rows a batch runner writes hold correctness on the 100 demo patients and the hidden patients. A copy whose
verdicts come from the full data is written by ``python -m clinforma.eval.fullscore apply``; it carries
``fullscore.json`` and every row has ``full_equal``. Every tool that turns score rows into a table, a figure or a
number calls ``check`` first:

- a folder scored on the full data: no stamp (``check`` returns None);
- a held-out folder that is not: refused with ``DemoPreviewRefused``, whose message names the commands that score
  it, unless the caller passes ``demo_preview=True`` (the tool's ``--demo-preview`` option);
- any other folder that is not (a development batch, or a held-out one with ``--demo-preview``): allowed, and
  ``check`` returns ``PREVIEW_STAMP``, which the tool puts at the top of everything it writes or prints.

So a demo-based status cannot reach a results table by accident (docs/ROADMAP.md, W2c.1). The one table that sets the
demo-based status beside the full-data one reads it from the ``demo_*`` fields of a full-data folder.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path

from clinforma.eval.rows import is_heldout, load_rows

PROVENANCE = "fullscore.json"
"""The file ``fullscore apply`` writes into the batch folder it makes (``eval/fullscore.py``: PROVENANCE)."""

FULL_FIELD = "full_equal"
"""The row field ``fullscore apply`` adds to every row it writes."""

PREVIEW_OPTION = "--demo-preview"
"""The command-line option of every tool that lets a held-out folder without full-data scores through."""

PREVIEW_STAMP = ("DEMO PREVIEW, not a result: correctness here is on the 100 demo patients and the hidden patients, "
                 "not on full MIMIC-IV (analysis plan §3).")
"""The line every output of a preview starts with."""


HELDOUT_EXPORT = ("the export of a held-out batch holds the held-out tasks' references and the systems' final "
                  "configs: never commit it; it stays out of git, under results/fullscore/heldout*/, and goes to the "
                  "cluster with rsync")
"""What every message that names the export of a held-out batch says about it (``fullscore export``)."""


class DemoPreviewRefused(RuntimeError):
    """A held-out batch folder without full-data scores was given to a tool without ``--demo-preview``."""


def scored_on_full_data(batch: str | Path, rows: Iterable[Mapping] | None = None) -> bool:
    """True when ``batch`` was written by ``fullscore apply``: it holds ``fullscore.json`` and every row has
    ``full_equal`` (a folder without rows counts on the file alone). ``rows`` defaults to the folder's rows."""
    folder = Path(batch)
    if not (folder / PROVENANCE).is_file():
        return False
    rows = list(load_rows(folder)) if rows is None and (folder / "scores.jsonl").is_file() else list(rows or [])
    return all(FULL_FIELD in r for r in rows)


def heldout_batch(batch: str | Path, rows: Iterable[Mapping] | None = None) -> bool:
    """True when the folder's rows or its name say held-out (``rows.is_heldout``). ``rows`` defaults to the
    folder's rows."""
    folder = Path(batch)
    if rows is None:
        rows = list(load_rows(folder)) if (folder / "scores.jsonl").is_file() else []
    return is_heldout(list(rows), folder)


def refusal(batch: str | Path) -> str:
    """The message of ``DemoPreviewRefused`` for ``batch``: what to run to score it on the full data."""
    b = Path(batch)
    return (f"{b} holds correctness on the demo data only, and held-out results are reported on full MIMIC-IV "
            f"(analysis plan §3). Score it on the full data first: python -m clinforma.eval.rescore {b} --out "
            f"{b}-r; python -m clinforma.eval.fullscore export {b}-r --out results/fullscore/{b.name}-r "
            f"({HELDOUT_EXPORT}); labels and compare on the cluster (scripts/downstream/README.md, \"Full-data "
            f"scoring\"); then python -m clinforma.eval.fullscore apply {b}-r --scores <scores file> --out {b}-full, "
            f"and give this command {b}-full. For a preview on the demo data add {PREVIEW_OPTION}: everything "
            "written then says so.")


def check(batch: str | Path, rows: Iterable[Mapping] | None = None, *, heldout: bool | None = None,
          demo_preview: bool = False) -> str | None:
    """None when ``batch`` is scored on the full data; otherwise ``PREVIEW_STAMP``, or ``DemoPreviewRefused`` for a
    held-out folder without ``demo_preview``. ``heldout`` overrides the folder's own answer (``heldout_batch``) when
    the caller knows better; a held-out answer from either side counts."""
    rows = None if rows is None else list(rows)
    if scored_on_full_data(batch, rows):
        return None
    if (bool(heldout) or heldout_batch(batch, rows)) and not demo_preview:
        raise DemoPreviewRefused(refusal(batch))
    return PREVIEW_STAMP
