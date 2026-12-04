"""Which correctness a batch folder holds: the full data's, or the demo preview's.

Decided Dec 4, 2026 (docs/PROGRESS.md, Decisions; docs/analysis_plan.md §3): results are reported on full MIMIC-IV.
The score rows a batch runner writes hold correctness on the 100 demo patients and the hidden patients. A copy whose
verdicts come from the full data is written by ``python -m clinforma.eval.fullscore apply``; it carries
``fullscore.json`` and every row has ``full_equal``. Such a copy is scored on the full data only when its scores
come from the accepted full build: ``fullscore.json``'s ``scores.dataset`` matches ``FULL_BUILD`` in all four fields.
Apply also takes scores of another build (the jobs are tested on the demo build), and its copy is then a preview.
Every tool that turns score rows into a table, a figure or a number calls ``check`` first:

- a folder scored on the full data: no stamp (``check`` returns None);
- a held-out folder that is not: refused with ``DemoPreviewRefused``, whose message names the commands that score
  it, unless the caller passes ``demo_preview=True`` (the tool's ``--demo-preview`` option);
- any other folder that is not (a development batch, or a held-out one with ``--demo-preview``): allowed, and
  ``check`` returns ``PREVIEW_STAMP``, which the tool puts at the top of everything it writes or prints.

For a copy that apply wrote from scores of another build, or of a build that ``fullscore.json`` does not record, the
refusal says which, and so does a line next to the stamp (``other_build``): ``check`` then returns ``PREVIEW_STAMP``,
a line break and that line.

A copy that apply wrote from partial scores (``fullscore.json``: ``partial``; some configs' labels wait for the repeat
of the labels job, analysis plan §9) is not scored on the full data either: its pending runs count as failed and
never as correct. ``check`` returns ``PARTIAL_STAMP`` and a line with the pending counts (``pending_note``), and
refuses a held-out one without ``demo_preview`` as above. Steps taken beyond the analysis plan (``fullscore.json``:
``beyond_plan``; at an explicit request a further attempt of the labels job, a relabel, a later run index before the
lock; by apply the runs of a task whose reference did not run, left out) stamp every output too: a folder scored on the full data then gets ``BEYOND_PLAN_STAMP`` and one line
per step, and any other folder gets those lines after its stamp (decided Dec 4: a process rule warns and stamps
instead of refusing; results are labelled by what produced them).

So a demo-based status cannot reach a results table by accident (docs/ROADMAP.md, W2c.1). The one table that sets the
demo-based status beside the full-data one reads it from the ``demo_*`` fields of a full-data folder.
"""

from __future__ import annotations

import json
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

PARTIAL_STAMP = ("PARTIAL, not a result: the full-data scores of some runs are pending, because their configs' labels "
                 "wait for the repeat of the labels job (analysis plan §9); a pending run counts as failed here and "
                 "never as correct.")
"""The line every output of a folder that ``fullscore apply`` wrote from partial scores starts with."""

BEYOND_PLAN_STAMP = ("BEYOND THE ANALYSIS PLAN: these results come from steps beyond the analysis plan "
                     "(fullscore.json, beyond_plan):")
"""The line every output of a folder scored on the full data starts with when ``fullscore.json`` lists steps beyond
the plan; one line per step follows it."""

FULL_BUILD = {"dataset_name": "MIMIC-IV", "dataset_version": "3.1:0.5.0", "n_shards": 366, "n_subjects": 364627}
"""The accepted full build (docs/ROADMAP.md §2 and W1: MIMIC-IV 3.1 with ETL 0.5.0, ``$C/data/mimiciv_full``), as the
scores file of ``fullscore compare`` records it under ``dataset`` and ``fullscore apply`` copies it into
``fullscore.json`` (``scores.dataset``). Only scores of this build make a folder a result; the other fields of
``dataset`` do not count. The demo build records ``dataset_version`` "2.2:0.5.0"."""


HELDOUT_EXPORT = ("the export of a held-out batch holds the held-out tasks' references and the systems' final "
                  "configs: never commit it; it stays out of git, under results/fullscore/heldout*/, and goes to the "
                  "cluster with rsync")
"""What every message that names the export of a held-out batch says about it (``fullscore export``)."""


class DemoPreviewRefused(RuntimeError):
    """A held-out batch folder without full-data scores was given to a tool without ``--demo-preview``."""


def _provenance(folder: Path) -> dict | None:
    """The folder's ``fullscore.json``; None when it is missing or cannot be read as a JSON object."""
    try:
        info = json.loads((folder / PROVENANCE).read_text())
    except (OSError, ValueError):
        return None
    return info if isinstance(info, dict) else None


def scores_dataset(batch: str | Path) -> dict | None:
    """The dataset that the scores ``fullscore apply`` used came from, as ``fullscore.json`` records it
    (``scores.dataset``); None when the file is missing or cannot be read, or records none."""
    scores = (_provenance(Path(batch)) or {}).get("scores")
    dataset = scores.get("dataset") if isinstance(scores, dict) else None
    return dataset if isinstance(dataset, dict) else None


def is_full_build(dataset: Mapping | None) -> bool:
    """True when ``dataset`` matches ``FULL_BUILD`` in all four fields."""
    return isinstance(dataset, Mapping) and all(dataset.get(k) == v for k, v in FULL_BUILD.items())


def described(dataset: Mapping) -> str:
    """A dataset as the scores file records it: name and version, then shards and subjects."""
    name = " ".join(str(dataset[k]) for k in ("dataset_name", "dataset_version") if dataset.get(k) is not None)
    sizes = [f"{dataset[k]} {word}" for k, word in (("n_shards", "shards"), ("n_subjects", "subjects"))
             if dataset.get(k) is not None]
    return (name or "a dataset without a name") + (f" ({', '.join(sizes)})" if sizes else "")


def _applied(folder: Path, rows: list[Mapping] | None) -> bool:
    """``fullscore apply`` wrote the folder: it holds ``fullscore.json`` and every row has ``full_equal`` (a folder
    without rows counts on the file alone). ``rows`` defaults to the folder's rows."""
    if not (folder / PROVENANCE).is_file():
        return False
    rows = list(load_rows(folder)) if rows is None and (folder / "scores.jsonl").is_file() else list(rows or [])
    return all(FULL_FIELD in r for r in rows)


def partial(batch: str | Path) -> bool:
    """True when ``fullscore apply`` wrote ``batch`` from partial scores (``fullscore.json``: ``partial``)."""
    return bool((_provenance(Path(batch)) or {}).get("partial"))


def pending_note(batch: str | Path) -> str | None:
    """For a folder that apply wrote from partial scores: the line that gives the pending counts and what makes it a
    result; None for any other folder."""
    info = _provenance(Path(batch)) or {}
    if not info.get("partial"):
        return None
    p = info.get("pending") if isinstance(info.get("pending"), dict) else {}
    return (f"Pending rows: {p.get('rows', 0)}; pending alternatives: {p.get('alternatives', 0)}. Run the repeat of "
            "the labels job (full_scores.repeat.sh), then compare --attempt 2 and apply again.")


def beyond_plan(batch: str | Path) -> list[str]:
    """The steps beyond the analysis plan that ``fullscore.json`` lists (``beyond_plan``), one sentence each; [] for
    none, or a folder that apply did not write."""
    notes = (_provenance(Path(batch)) or {}).get("beyond_plan")
    return [str(n) for n in notes] if isinstance(notes, list) else []


def full_build_rows(batch: str | Path, rows: Iterable[Mapping] | None = None) -> bool:
    """True when ``fullscore apply`` wrote ``batch`` from scores of the accepted full build, complete or partial: its
    rows' statuses are the full data's (a pending run's is failed). ``rows`` defaults to the folder's rows."""
    folder = Path(batch)
    return _applied(folder, None if rows is None else list(rows)) and is_full_build(scores_dataset(folder))


def scored_on_full_data(batch: str | Path, rows: Iterable[Mapping] | None = None) -> bool:
    """True when ``batch`` was written by ``fullscore apply`` from complete scores of the accepted full build: it
    holds ``fullscore.json``, whose ``scores.dataset`` matches ``FULL_BUILD`` in all four fields and which is not
    ``partial``, and every row has ``full_equal`` (a folder without rows counts on the file alone). ``rows`` defaults
    to the folder's rows."""
    return full_build_rows(batch, rows) and not partial(batch)


def other_build(batch: str | Path, rows: Iterable[Mapping] | None = None) -> str | None:
    """For a folder that ``fullscore apply`` wrote from scores that are not of the accepted full build: the line that
    says which build they came from (next to the stamp, and in the refusal); None for any other folder."""
    folder = Path(batch)
    if not _applied(folder, None if rows is None else list(rows)):
        return None
    dataset = scores_dataset(folder)
    if is_full_build(dataset):
        return None
    accepted = described(FULL_BUILD)
    if dataset is None:
        return (f"The scores that fullscore apply used here record no dataset in {PROVENANCE}, so they are not taken "
                f"for the accepted full build, {accepted}.")
    return (f"The scores that fullscore apply used here come from {described(dataset)}, not from the accepted full "
            f"build, {accepted}.")


def heldout_batch(batch: str | Path, rows: Iterable[Mapping] | None = None) -> bool:
    """True when the folder's rows or its name say held-out (``rows.is_heldout``). ``rows`` defaults to the
    folder's rows."""
    folder = Path(batch)
    if rows is None:
        rows = list(load_rows(folder)) if (folder / "scores.jsonl").is_file() else []
    return is_heldout(list(rows), folder)


def refusal(batch: str | Path, rows: Iterable[Mapping] | None = None) -> str:
    """The message of ``DemoPreviewRefused`` for ``batch``: what to run to score it on the full data. For a copy that
    ``fullscore apply`` wrote from scores of another build (``other_build``): which build, and how to score it on the
    accepted one."""
    b = Path(batch)
    note = other_build(b, rows)
    if note is None and partial(b) and _applied(b, None if rows is None else list(rows)):
        source = (_provenance(b) or {}).get("source") or "<the batch it was applied to>"
        return (f"{b} was written by fullscore apply from partial scores, so it is not a result. {pending_note(b)} "
                f"Held-out results are reported on full MIMIC-IV (analysis plan §3): python -m "
                f"clinforma.eval.fullscore apply {source} --scores <the complete scores file> --out <a new folder>, "
                f"and give this command that folder. For a preview on these scores add {PREVIEW_OPTION}: everything "
                "written then says so.")
    if note is not None:
        source = (_provenance(b) or {}).get("source") or "<the batch it was applied to>"
        return (f"{b} was written by fullscore apply, but it is not a result. {note} Held-out results are reported "
                f"on full MIMIC-IV (analysis plan §3): run labels and compare on the accepted full build "
                f"(MEDS_ROOT=$C/data/mimiciv_full; scripts/downstream/README.md, \"Full-data scoring\"), then "
                f"python -m clinforma.eval.fullscore apply {source} --scores <scores file> --out <a new folder>, and "
                f"give this command that folder. For a preview on these scores add {PREVIEW_OPTION}: everything "
                "written then says so.")
    return (f"{b} holds correctness on the demo data only, and held-out results are reported on full MIMIC-IV "
            f"(analysis plan §3). Score it on the full data first: python -m clinforma.eval.rescore {b} --out "
            f"{b}-r; python -m clinforma.eval.fullscore export {b}-r --out results/fullscore/{b.name}-r "
            f"({HELDOUT_EXPORT}); labels and compare on the cluster (scripts/downstream/README.md, \"Full-data "
            f"scoring\"); then python -m clinforma.eval.fullscore apply {b}-r --scores <scores file> --out {b}-full, "
            f"and give this command {b}-full. For a preview on the demo data add {PREVIEW_OPTION}: everything "
            "written then says so.")


def check(batch: str | Path, rows: Iterable[Mapping] | None = None, *, heldout: bool | None = None,
          demo_preview: bool = False) -> str | None:
    """None when ``batch`` is scored on the full data and lists no step beyond the plan (``beyond_plan``; then
    ``BEYOND_PLAN_STAMP`` and a line per step); otherwise ``PREVIEW_STAMP`` (for a copy that apply wrote from another
    build, with the line of ``other_build`` after a line break), ``PARTIAL_STAMP`` with the pending counts for a copy
    of the full build that apply wrote from partial scores (each followed by the steps beyond the plan), or
    ``DemoPreviewRefused`` for a held-out folder without ``demo_preview``. ``heldout`` overrides the folder's own
    answer (``heldout_batch``) when the caller knows better; a held-out answer from either side counts."""
    rows = None if rows is None else list(rows)
    steps = [f"- {n}" for n in beyond_plan(batch)]
    if scored_on_full_data(batch, rows):
        return "\n".join([BEYOND_PLAN_STAMP, *steps]) if steps else None
    if (bool(heldout) or heldout_batch(batch, rows)) and not demo_preview:
        raise DemoPreviewRefused(refusal(batch, rows))
    note = other_build(batch, rows)
    waiting = pending_note(batch) if _applied(Path(batch), rows) else None
    if note is None and waiting is not None:
        return "\n".join([PARTIAL_STAMP, waiting, *steps])
    return "\n".join([PREVIEW_STAMP, *([note] if note else []), *([waiting] if waiting else []), *steps])
