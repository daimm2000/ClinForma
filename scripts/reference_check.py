"""The reference check of the analysis plan (§13, "Corrections of the tasks"): items for a blind judge, then the
corrected copy of the task set that his answers call for (S3, §8).

    python scripts/reference_check.py results/eval/<batch>-full [--out DIR] [--runs 0] [--seed N] [--task-root DIR]
        [--scores FILE] [--demo-preview]
    python scripts/reference_check.py --apply DIR/answers.json --copy-to NEW_DIR

**Which tasks are looked at.** A task is looked at when the final configs of at least two systems on run index
``--runs`` (default 0) give the same rows on the full data and on the hidden patients, and those rows differ from the
reference's (plan §13). The batch folder is the one ``python -m clinforma.eval.fullscore apply`` wrote: the scores
file that its ``fullscore.json`` names (``--scores FILE`` when the file has moved; it must have the SHA-256 that
``fullscore.json`` records) gives a keyed digest of every config's rows on the full data, equal for equal rows. Two
configs give the same rows there when their digests are equal (``digest``, or ``digest_s1`` in a folder that apply
wrote with ``--s1``), and the reference's are its own digest there and the expected rows of ``timelines.yaml`` on the
hidden patients: the rows a run is scored against. Every run of that index must be the run the scores were computed
from (its run and the sha of its final config are the export's), every final config must have a score, and every
reference must be the one scored (``--task-root`` may not swap it); otherwise nothing is written. A config that is
missing, or does not run on the full data or the hidden patients, has no rows and agrees with nothing. The batch is
read one row per run (``eval/rows.py``) and the way it was scored (``rescore.json``: its task folders, and the S1
spans whose demo rows were left out, which are then left out of the demo rows of the reference and of every config
here too); ``--task-root DIR`` takes the task folders from ``DIR/<task_id>``.

A folder that holds no full-data scores (a development batch scored on the demo data only) falls back to the rows on
the demo data and the hidden patients, which can miss a task whose configs differ only on the full data and can group
configs that differ there; the terminal output, ``items.md``, ``key.json`` and the corrections of ``--apply`` then
start with the preview stamp of ``eval/fulldata.py`` and a line that says so. A held-out folder without full-data
scores is refused, as by every tool that reads a batch (``fulldata.check``), unless ``--demo-preview`` is given. A
folder that apply wrote from scores of another build is checked on its digests and stamped with the build.
``key.json`` records the trigger (``full_data`` or ``demo``) and the scores file (its path, SHA-256 and variant).
Plan §13 looks at run 0. A check of another run index is made, with a warning, and is exploratory: the terminal
output, ``items.md``, ``key.json`` and the corrections of ``--apply`` then carry the line "exploratory: plan §13 uses
run 0; these items come from run index N" as the last line of their stamp (as the stamp, when there is no other), and
``corrections.json`` records the run index.

**Which patients are shown.** Every hidden patient on which the two labellings differ, and one demo patient for each
kind of difference. The kinds, in this order: ``reference_only`` (a row only the reference has), ``systems_only`` (a
row only the systems' config has), ``reference_1_systems_0`` (the same row, patient and prediction time, with label
1 in the reference and 0 in the systems' config) and ``reference_0_systems_1`` (the reverse). A patient's kind is the
first that applies to it. Rows are multisets, so they are compared per prediction time as multisets of labels: rows
equal on both sides cancel; the rows left on the two sides at one prediction time are paired one to one, and each
pair is a label change (its two rows then have opposite labels); a row left without a partner is a row only its side
has. So a reference with two rows at a time where the systems have one equal row has a ``reference_only`` row there.
The demo patient shown for a kind is the one with the fewest events shown in its item, the lowest subject id on a
tie. A task therefore gives its differing hidden patients, at most four demo patients and, last, one config item.

**Patient items.** A patient's item shows the task, the patient's events and the patient's two labellings, the
reference's and the systems', as A and B. It names no system, shows no score and no kind, and leaves out a hidden
patient's note and probed decision points, because they say which labelling the author meant. It shows no value of
``hidden_spec.yaml``: the judge opens it himself, as ``specs/<task_id>.yaml``, a copy in ``--out``. No item names the
task folder, whose ``reference.yaml`` and ``timelines.yaml`` say which labelling is the reference's. A hidden
patient's events are shown in full. A demo patient has thousands, so its item shows the static events and those whose
code a predicate of the reference or of the agreeing configs tests, and ``events/<item>.csv`` holds every event.

**The config item.** A difference may show on the full data only (plan §13), so the items of each task end with one
that shows its two configs side by side as A and B: the reference and the config a correction takes. Both are written
the same way (``canonical_config``): read as ACES reads them, without comments, ``metadata``, ``description`` and the
keys that ACES reads the same as their absence (``value_min: null``, ``static: false``, ``has: {}``, ``label: null``,
...), the keys in one order, every value in one spelling, a value bound as a float with its ``*_inclusive`` written
out as true or false, and a string that YAML 1.2 would read as another type (a number, say) quoted. A row whose two
sides differ is marked ``*``. Above them stand the rows only A gives, the rows only B gives and the label changes
between A and B: on the full data as the scores file writes them (a count from 1 to 9 as "1-9", one the file
withholds as "withheld"), or, in the demo fallback, exact counts on the demo data, which are public. These three
counts read the same whichever side is the reference's. The sizes of the two configs are not shown, because the
scores file withholds a system config's sizes and never the reference's.

**Blinding.** Nothing in an item may tell which letter is the reference's. ``random.Random(seed)`` draws the order of
each task's patients, so that it follows neither their kinds (whose order is public) nor their source, and then, item
by item, the letter of the reference's side, the config item's included. Each item's letter is drawn on its own. That
stops a mechanical carry-over of one item's letter to the next, not inference: judging a patient means working out
which labelling each config gives, so a judge who recognises the reference in the config item can map the letters of
every patient item of that task. The seed is ``--seed``, or by default a fresh one (``secrets.randbits(64)``): a seed
written in the script would let anyone draw the letters again. Only ``key.json`` records it; the terminal and
``items.md`` never show it. What stays: one demo patient is shown per kind, and a patient's kind is the first that
applies (plan §13). A judge who reasons from these public rules can sometimes infer a letter: a demo patient on whom
each side has a row the other lacks is of the first kind, so another demo patient of the task on whom only one side
has such a row is of the second, and the same holds for the two label-change kinds. And ``timelines.yaml`` holds one
row per hidden patient and prediction time, so a labelling with two rows at one prediction time of a hidden patient
is the systems'. Last, the config item's counts can rule a letter out: a row only the reference gives, and the
reference's row of each label change, are rows of the reference, so when "rows only X gives" plus the label changes
exceeds the reference's number of rows on the full data, X is not the reference. Howie receives that number for every
held-out reference before run 0 (ROADMAP W5). Each of these needs deliberate reasoning about the rules or the
numbers, and closing any of them would hide what plan §13 shows (closing the last would drop the per-letter counts it
asks for): they are limits of the blinding, for the report's limitations. The config item also shows each config as
its author wrote it, up to what ``canonical_config`` evens out: the names of its predicates and windows, and how it
writes a code, an expression or a constraint. A judge who knows an author's habits may recognise them; renaming them
would hide what the item is for.

It writes into ``--out`` (a new or empty folder, which a development batch must give): ``items.md`` for the judge;
``specs/`` with the copies of the specs; ``answers.json``, one entry per item, null until the judge writes "A", "B"
or "unsure"; and ``key.json``, which the judge does not open. ``key.json`` holds the seed; per item, which letter is
the reference's and what each letter shows (a patient's two labellings, or the two configs as shown and the counts);
per task, the agreeing systems, the config a correction takes, its comparison with the reference on the full data as
the scores file writes it (``full``), how many patients differed per source and kind and which were shown, and
whether the agreeing configs give different rows on the demo data (``demo_rows_differ``: they then agree on the full
data only, and the items show the demo rows of the config a correction takes); and where the task set lives. When the
agreeing systems' configs are different texts with the same rows, the correction takes the first in the order single,
fixed, adaptive (then any other label), and ``config_texts_differ`` records it. The terminal shows counts only (tasks
looked at, items written), whatever the batch.

**Held-out batches.** A batch is held-out when its rows say so (``rows.is_heldout``: their task set, or the folder's
name), when one of its task folders lies under a ``heldout`` folder, or when the ``rescore.json`` or the
``fullscore.json`` in its folder records ``heldout`` (``fullscore`` reads ``rescore.json``'s the same way);
``key.json`` records the answer. The files of a held-out check name its tasks, so ``--out`` must lie inside
``results/eval/heldout-refs/``, which git ignores and the deny rules of ``.claude/settings.json`` keep every session
out of (``HELDOUT_OUT``; by default ``--out`` is ``results/eval/heldout-refs/refcheck``), and any other place is
refused before anything is written, as ``--apply`` refuses a held-out check that lies elsewhere. ``items.md`` and
each spec copy (as a YAML comment) start with the line ``rows.FOR_HOWIE``, and ``key.json`` and ``corrections.json``
(both copies) with its key (``rows.for_howie_json``); ``answers.json`` holds item ids only. The terminal shows counts
only, and the errors of a held-out check name no task.

**--apply.** Reads the answers and the ``key.json`` next to them. A task with patient items is corrected only when
the judge picked the systems' side on every one of them (plan §13: "on every patient shown for it"); "unsure", the
reference's letter or no answer on any of them leaves the whole task as it is, and the answer on its config item does
not count. A task without a patient item, whose configs differ on the full data only, is decided by its config item:
it is corrected only when the judge picked the systems' config there. ``corrections.json`` says which items decided
each task (``decided_by``: "patient items" or "config item"). The script copies the whole task set the items were
built from (every task folder and its ``tasks.yaml``) into ``--copy-to NEW_DIR``, which must be new or empty and may
not lie inside ``eval/tasks/heldout``, ``eval/tasks/dev`` or the task set itself. In a corrected task it changes two
files only: ``reference.yaml`` becomes the agreeing config, and in ``timelines.yaml`` the expected rows of the hidden
patients on which the labellings differed become that config's rows (when none differed, the file stays as it was
written). It checks in code, before anything is written, that the config gives every other hidden patient its
expected rows, so those rows stay as they were. A task whose config gives a hidden patient two rows at one prediction
time cannot be corrected, since ``timelines.yaml`` holds one row per patient and prediction time: it is left as it
is, with a warning (for a held-out batch a count, no task named), ``corrections.json`` lists it under ``skipped``,
and the other corrections are made. ``alternatives/`` and every other file are copied unchanged, so the recall
measures and S2 stay those of the frozen references (§8, S3). Every check runs before the copy is written.
``corrections.json`` next to the answers lists the tasks corrected and the tasks left, with the answers per item, and
the trigger of the check; after a stamped check (on the demo data, or on scores of another build) it starts with the
same stamp, and so does the terminal output. A ``key.json`` that records no trigger was written before this script
could read the full data, so its check picked the tasks on the demo data, and its corrections get the stamp of such a
check. The same ``corrections.json`` is written into the copy, where ``rescore --task-root NEW_DIR`` and S3 find it.
The copy is then used through ``python -m clinforma.eval.rescore BATCH --out NEW --task-root NEW_DIR``. For a
held-out batch the terminal shows counts only.
"""

from __future__ import annotations

import argparse
import difflib
import functools
import hashlib
import io
import json
import random
import secrets
import shutil
import sys
import tempfile
from collections import Counter
from collections.abc import Hashable, Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import polars as pl
import ruamel.yaml
import yaml
from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.nodes import ScalarNode
from ruamel.yaml.resolver import VersionedResolver
from ruamel.yaml.scalarstring import DoubleQuotedScalarString
from ruamel.yaml.util import load_yaml_guess_indent

from clinforma.eval import fulldata
from clinforma.eval import fullscore as fs
from clinforma.eval.check_task import TaskFolder, load_task
from clinforma.eval.compare import row_counter
from clinforma.eval.coverage import by_subject, subjects_differing
from clinforma.eval.errors import scored_against, task_folder
from clinforma.eval.rows import (FOR_HOWIE, PREVIEW_KEY, RESCORE_INFO, cell, for_howie, for_howie_json, is_heldout,
                                 library_messages_silenced, load_rows, stamped, stamped_json)
from clinforma.eval.scorer import Span, TaskEval, prepare, without_spans
from clinforma.paths import REPO_ROOT, demo_data_path, runs_dir
from clinforma.spec import Timelines
from clinforma.tools.aces_runner import run_aces_df
from clinforma.tools.timelines import build_timeline

SOURCES = ("hidden", "demo")
CONFIG = "config"
"""The source of the item that shows a task's two configs side by side (the other items show a patient)."""
SYSTEMS = ("single", "fixed", "adaptive")
KINDS = ("reference_only", "systems_only", "reference_1_systems_0", "reference_0_systems_1")
FROZEN = (REPO_ROOT / "eval" / "tasks" / "heldout", REPO_ROOT / "eval" / "tasks" / "dev")
HELDOUT_OUT = REPO_ROOT / "results" / "eval" / "heldout-refs"
"""The folder a held-out check must write into (``--out``): git ignores it (.gitignore) and the deny rules of
.claude/settings.json keep every session out of it, as for the per-task table of ``fullscore refs``."""
HELDOUT_DEFAULT = "refcheck"
"""The ``--out`` of a held-out check that gives none: ``HELDOUT_OUT/refcheck``."""
Rows = tuple[Counter, Counter]
"""A config's rows: on the demo data (without the subjects the batch leaves out), and on the hidden patients."""
FULL_DATA, DEMO = "full_data", "demo"
"""How the tasks were picked (``trigger`` in key.json): by the rows on the full data, or on the demo data."""
COUNTS = ("only_reference", "only_config", "label_differs")
"""The counts of a config's comparison with its reference in the scores file (``n_<count>``, with ``_s1`` under S1)."""
DEMO_TRIGGER = ("The tasks were picked by their rows on the demo data and the hidden patients, not by their rows on "
                "full MIMIC-IV as analysis plan §13 picks them: {why}.")
"""The line after the preview stamp of a check that picked its tasks on the demo data, with ``why`` filled in."""
NO_FULL_SCORES = ("this folder holds no full-data scores (python -m clinforma.eval.fullscore apply writes a folder "
                  "that holds them)")
"""Why a check picks its tasks on the demo data: the batch folder holds no full-data scores."""
NO_TRIGGER = "key.json records no trigger, so the check was made before this script could read the full data"
"""Why the check of a ``key.json`` that records no trigger picked its tasks on the demo data (``--apply``)."""
EXPLORATORY = "exploratory: plan §13 uses run 0; these items come from run index {n}"
"""The last line of the stamp of a check of another run index than 0 (``--runs``), and of its corrections."""


def exploratory(run_index: int) -> str:
    return EXPLORATORY.format(n=run_index)


def with_line(stamp: str | None, line: str) -> str:
    """``stamp`` with ``line`` as its last line, once; ``line`` alone when there is no stamp."""
    if stamp is None:
        return line
    return stamp if line in stamp.splitlines() else f"{stamp}\n{line}"


class CheckError(Exception):
    """The check cannot go on. The message names no task or patient, so it is shown for any batch."""


class TwoRowsAtOneTime(CheckError):
    """The config of a task to correct gives a hidden patient two rows at one prediction time, which
    ``timelines.yaml`` cannot hold: ``--apply`` leaves that task as it is, with a warning, and makes the others."""

    WHY = "its config gives a hidden patient two rows at one prediction time, which timelines.yaml cannot hold"


# ------------------------------------------------------------------------------------------------ rows


_PREPARED: dict[tuple, TaskEval] = {}
_ROWS: dict[tuple, Counter | None] = {}


@functools.lru_cache(maxsize=None)
def _load(folder: str) -> TaskFolder:
    return load_task(folder)


def prepared(folder: str | Path, exclude_demo_spans: Iterable[Span] | None = None) -> TaskEval:
    """The scorer's view of a task: the reference's demo rows (without the rows in ``exclude_demo_spans``, S1), the
    hidden patients' file and their expected rows."""
    key = (str(Path(folder).resolve()), tuple(sorted(set(exclude_demo_spans or ()))))
    if key not in _PREPARED:
        _PREPARED[key] = prepare(_load(key[0]), list(key[1]) or None)
    return _PREPARED[key]


def reference_rows(te: TaskEval) -> Rows:
    return te.ref_demo, te.expected


def has_config(config: str | None) -> bool:
    """Whether a run has a final config (``fullscore`` exports none for an empty one)."""
    return bool(config and config.strip())


def _rows_on(te: TaskEval, config: str | None, source: str) -> Counter | None:
    if not has_config(config):
        return None
    key = (id(te), hashlib.sha256(config.encode()).hexdigest(), source)
    if key not in _ROWS:
        try:
            if source == "demo":
                _ROWS[key] = without_spans(row_counter(run_aces_df(config, demo_data_path())), te.excluded)
            else:
                _ROWS[key] = row_counter(run_aces_df(config, te.hidden_path))
        except Exception:
            _ROWS[key] = None
    return _ROWS[key]


def demo_rows(te: TaskEval, config: str | None) -> Counter | None:
    """A config's rows on the demo data (without the rows of the batch's S1 spans); None when there is no config or
    it does not run there."""
    return _rows_on(te, config, "demo")


def hidden_rows(te: TaskEval, config: str | None) -> Counter | None:
    """A config's rows on the hidden patients; None when there is no config or it does not run on them."""
    return _rows_on(te, config, "hidden")


def config_rows(te: TaskEval, config: str | None) -> Rows | None:
    """A config's rows on the demo data and the hidden patients; None when there is no config or it does not run."""
    demo, hidden = demo_rows(te, config), hidden_rows(te, config)
    return None if demo is None or hidden is None else (demo, hidden)


def differing_subjects(te: TaskEval, rows: Rows) -> dict[str, list[int]]:
    """The patients whose rows differ from the reference's: {"hidden": [...], "demo": [...]}."""
    ref_demo, expected = reference_rows(te)
    return {"hidden": sorted(subjects_differing(rows[1], expected)), "demo": sorted(subjects_differing(rows[0], ref_demo))}


def _frozen(rows: Rows) -> tuple[frozenset, frozenset]:
    return frozenset(rows[0].items()), frozenset(rows[1].items())


def label_order(labels: list[str]) -> list[str]:
    """single, fixed, adaptive first, in that order; any other label after them, in the order given."""
    return sorted(labels, key=lambda x: (SYSTEMS.index(x) if x in SYSTEMS else len(SYSTEMS), labels.index(x)))


def agreeing_groups(rows_by_label: dict[str, Hashable | None], reference: Hashable) -> list[list[str]]:
    """The groups of at least two labels whose configs give the same rows, rows that differ from the reference's
    (labels in ``label_order``; configs without rows are in no group). Rows are given as a key that is equal for
    equal rows: ``_frozen`` rows on the demo data and the hidden patients, or (full-data digest, hidden rows)."""
    groups: dict[Hashable, list[str]] = {}
    for label, rows in rows_by_label.items():
        if rows is not None:
            groups.setdefault(rows, []).append(label)
    return [label_order(labels) for k, labels in groups.items() if len(labels) >= 2 and k != reference]


# ------------------------------------------------------------------------------------------------ kinds


def patient_kind(reference: Counter, systems: Counter) -> str | None:
    """The kind of difference between one patient's rows (``KINDS``, the first that applies); None when equal.

    Per prediction time the labels are compared as multisets: equal rows cancel, the rows left on the two sides are
    paired one to one as label changes, and a row left without a partner is a row only its side has.
    """
    def labels(rows: Counter) -> dict:
        out: dict = {}
        for (_, t, lab), n in rows.items():
            out.setdefault(t, Counter())[bool(lab)] += n
        return out

    ref, sys_ = labels(reference), labels(systems)
    found = set()
    for t in ref.keys() | sys_.keys():
        r, s = ref.get(t, Counter()), sys_.get(t, Counter())
        only_r, only_s = r - s, s - r
        n_r, n_s = sum(only_r.values()), sum(only_s.values())
        pairs = min(n_r, n_s)
        if pairs:          # only_r then holds one label, only_s the other
            found.add("reference_1_systems_0" if only_r[True] else "reference_0_systems_1")
        if n_r > pairs:
            found.add("reference_only")
        if n_s > pairs:
            found.add("systems_only")
    return next((k for k in KINDS if k in found), None)


def kinds_of(te: TaskEval, rows: tuple[Counter | None, Counter]) -> dict[str, dict[int, str]]:
    """The kind of every differing patient: {"hidden": {subject: kind}, "demo": {subject: kind}} (no demo patient
    when the config does not run on the demo data)."""
    ref = reference_rows(te)
    out = {}
    for i, source in ((1, "hidden"), (0, "demo")):
        if rows[i] is None:
            out[source] = {}
            continue
        r, s = by_subject(ref[i]), by_subject(rows[i])
        out[source] = {sid: patient_kind(r.get(sid, Counter()), s.get(sid, Counter()))
                       for sid in sorted(subjects_differing(rows[i], ref[i]))}
    return out


def pick_demo(kinds: dict[int, str | None], shown: dict[int, int]) -> dict[str, int]:
    """For each kind present, in ``KINDS`` order, the patient with the fewest events shown (lowest id on a tie)."""
    out = {}
    for kind in KINDS:
        of_kind = [sid for sid, k in kinds.items() if k == kind]
        if of_kind:
            out[kind] = min(of_kind, key=lambda sid: (shown.get(sid, 0), sid))
    return out


# ------------------------------------------------------------------------------------------------ events


@functools.lru_cache(maxsize=1)
def _demo_frame(path: str) -> pl.DataFrame:
    return pl.read_parquet(path)


def code_exprs(config: str) -> list[pl.Expr]:
    """How the predicates of a config match the ``code`` column, as ACES matches it (a value, a regex or a list)."""
    try:
        cfg = yaml.safe_load(config)
    except yaml.YAMLError:
        return []
    out = []
    for section in ("predicates", "patient_demographics"):
        preds = cfg.get(section) if isinstance(cfg, dict) else None
        for p in preds.values() if isinstance(preds, dict) else []:
            spec = p.get("code") if isinstance(p, dict) else None
            if isinstance(spec, str):
                out.append(pl.col("code") == spec)
            elif isinstance(spec, dict) and isinstance(spec.get("regex"), str) and spec["regex"]:
                out.append(pl.col("code").str.contains(spec["regex"]))
            elif isinstance(spec, dict) and isinstance(spec.get("any"), list) and spec["any"]:
                out.append(pl.col("code").is_in([str(c) for c in spec["any"]]))
    return out


def tested_events(events: pl.DataFrame, configs: list[str]) -> pl.DataFrame:
    """The static events and those whose code a predicate of one of the configs tests (all events when the configs
    give no code to match)."""
    exprs = [e for c in configs for e in code_exprs(c)]
    if not exprs:
        return events
    return events.filter(pl.col("time").is_null() | functools.reduce(lambda a, b: a | b, exprs))


def demo_events(subject_id: int) -> pl.DataFrame:
    return _demo_frame(str(demo_data_path())).filter(pl.col("subject_id") == subject_id).sort("time", nulls_last=False)


def shown_event_counts(subjects: list[int], configs: list[str]) -> dict[int, int]:
    """How many events the item of each demo patient would show."""
    frame = _demo_frame(str(demo_data_path())).filter(pl.col("subject_id").is_in(list(subjects)))
    counts = tested_events(frame, configs).group_by("subject_id").len()
    got = dict(zip(counts["subject_id"].to_list(), counts["len"].to_list()))
    return {sid: int(got.get(sid, 0)) for sid in subjects}


# ------------------------------------------------------------------------------------------------ full data


@dataclass
class FullScores:
    """The full-data scores of a folder that ``fullscore apply`` wrote, as the trigger reads them (plan §13: the
    scoring job gives a keyed digest of every config's rows)."""

    file: Path
    sha256: str
    variant: str                          # "strict", or "s1" for a folder written by ``fullscore apply --s1``
    tasks: dict                           # the scores file's ``tasks``: per task its reference and its configs
    runs: dict                            # the export's runs by cell (label, task id, run index)

    @property
    def suffix(self) -> str:
        return "_s1" if self.variant == "s1" else ""

    def entry(self, task_id: str, sha: str | None) -> dict | None:
        """The scores entry of a config of a task (by its sha); None for no config, or one the file does not hold."""
        return None if sha is None else ((self.tasks.get(task_id) or {}).get("configs") or {}).get(sha)

    def digest(self, entry: dict | None) -> str | None:
        """The keyed digest of a config's rows on the full data (under S1 in an S1 folder); None when there is no
        config or it did not run there."""
        return entry.get("digest" + self.suffix) if entry and entry.get("runs") else None

    def counts(self, entry: dict) -> dict:
        """Whether a config's rows equal the reference's, and its counts (``COUNTS``) as the scores file writes them:
        from 1 to 9 as "1-9", None where the file withholds one."""
        return {"equal": entry.get("equal" + self.suffix), **{c: entry.get(f"n_{c}{self.suffix}") for c in COUNTS}}


def recorded_heldout(batch: Path) -> bool:
    """Whether a record in the batch folder calls the batch held-out: ``rescore.json`` (``rescore``) or
    ``fullscore.json`` (``fullscore apply``), each of which records ``heldout``."""
    for name in (RESCORE_INFO, fulldata.PROVENANCE):
        try:
            info = json.loads((batch / name).read_text())
        except (OSError, ValueError):
            continue
        if isinstance(info, dict) and info.get("heldout") is True:
            return True
    return False


def applied(batch: Path, rows: list[dict]) -> bool:
    """Whether ``fullscore apply`` wrote the folder, from scores of the accepted full build or of another build
    (``fulldata``; the stamp of ``fulldata.check`` says which)."""
    return fulldata.scored_on_full_data(batch, rows) or fulldata.other_build(batch, rows) is not None


def load_full_scores(batch: Path, scores: Path | None = None) -> FullScores:
    """The full-data scores of a folder that ``fullscore apply`` wrote: the scores file that its ``fullscore.json``
    names, or ``scores``, which must be the file the folder was scored with (the SHA-256 that ``fullscore.json``
    records). Raises CheckError (no task named)."""
    try:
        info = json.loads((batch / fulldata.PROVENANCE).read_text())
    except (OSError, ValueError):
        info = None
    recorded = info.get("scores") if isinstance(info, dict) else None
    if not isinstance(recorded, dict):
        raise CheckError(f"{batch / fulldata.PROVENANCE} cannot be read, or records no scores file")
    if scores is None:
        named = recorded.get("file")
        if not isinstance(named, str) or not named:
            raise CheckError(f"{fulldata.PROVENANCE} names no scores file: give the file that fullscore apply read "
                             "with --scores FILE")
        scores = Path(named) if Path(named).is_absolute() else REPO_ROOT / named
    if not scores.is_file():
        raise CheckError(f"the full-data scores file is not at {scores}: give the file that fullscore apply read with "
                         "--scores FILE")
    data = scores.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    if sha != recorded.get("sha256"):
        raise CheckError(f"{scores} is not the scores file that {batch} was scored with: its SHA-256 is not the one "
                         f"{fulldata.PROVENANCE} records")
    try:
        doc = json.loads(data)
        tasks, runs = doc["tasks"], doc["manifest"]["runs"]
    except (ValueError, KeyError, TypeError):
        raise CheckError(f"{scores} is not a scores file of python -m clinforma.eval.fullscore") from None
    if doc.get("format") != fs.FORMAT:
        raise CheckError(f"{scores} is not a scores file of python -m clinforma.eval.fullscore ({fs.FORMAT})")
    return FullScores(scores, sha, "s1" if info.get("variant") == "s1" else "strict", tasks,
                      {(r["label"], r["task_id"], r.get("run_index", 0)): r for r in runs})


# ------------------------------------------------------------------------------------------------ configs side by side


LEFT_OUT = ("metadata", "description")
"""Top-level keys of a config that ACES reads for nothing (``TaskExtractorConfig.load`` drops them): the reference's
``metadata`` describes it in words and would tell it apart."""
ACES_DEFAULTS = {
    "predicate": {"static": (False,), "other_cols": ({},)},
    "window": {"has": ({},), "label": (None,), "index_timestamp": (None,)},
    "trigger": {"every": (None,), "until": (None,)},
}
"""Keys that ACES reads the same as their absence when they have these values (es-aces 0.8.2, ``aces/config.py``:
the defaults of ``PlainPredicateConfig``, ``DerivedPredicateConfig``, ``WindowConfig`` and ``EventConfig``). A
window's ``start``, ``end``, ``start_inclusive`` and ``end_inclusive`` have no default and stay. The value bounds
follow ``BOUNDS``. Two of these keys ``TaskExtractorConfig.load`` refuses written out, because it passes them
itself: ``other_cols`` in a predicate it parses (one the trigger or a window uses, directly or through a derived
predicate), and ``static`` in ``patient_demographics``. A config that writes them there does not run, so it gives no
rows and is never shown; anywhere else, leaving them out changes nothing ACES reads."""
BOUNDS = ("value_min", "value_max")
"""A predicate's value bounds (default: none). A bound that is set is written as a float (ACES compares it with a
float column, so 135 and 135.0 are one bound) with its ``*_inclusive`` as true or false: ACES reads that as a truth
value, so no value means false, the bound left out of the range, and the item says so, since whether the bound
itself counts is part of what the judge checks. A bound that is not set is left out with its ``*_inclusive``, which
ACES then does not read."""
KEY_ORDER = ("predicates", "patient_demographics", "trigger", "windows",
             "code", "value_min", "value_min_inclusive", "value_max", "value_max_inclusive", "other_cols", "expr",
             "static", "start", "end", "start_inclusive", "end_inclusive", "has", "label", "index_timestamp",
             "predicate", "every", "until")
"""The order of ACES's own keys when a config is written out; every other key (a predicate's or a window's name)
follows them in alphabetical order."""
_STR = "tag:yaml.org,2002:str"
_YAML_1_2 = VersionedResolver(version=(1, 2))


class _Plain(yaml.SafeDumper):
    def ignore_aliases(self, data) -> bool:          # write a repeated value out, never as an anchor and an alias
        return True


def _string(dumper: yaml.SafeDumper, value: str) -> yaml.ScalarNode:
    """A string, quoted when YAML 1.2 (as ACES reads a config) would read it plain as another type: PyYAML writes
    YAML 1.1, in which "1e3" and "0o17" are strings and so are written plain, and YAML 1.2 reads them as numbers."""
    plain = _YAML_1_2.resolve(ScalarNode, value, (True, False))
    return dumper.represent_scalar(_STR, value, style=None if plain == _STR else "'")


_Plain.add_representer(str, _string)


def _is_default(value, defaults: tuple) -> bool:
    return any(value is d if d is None or isinstance(d, bool) else value == d for d in defaults)


def _trimmed(entry, kind: str):
    """A predicate, a window or the trigger without its keys at ACES's defaults (``ACES_DEFAULTS``); a predicate's
    value bounds as ``BOUNDS`` writes them."""
    if not isinstance(entry, dict):
        return entry
    out = {k: v for k, v in entry.items() if not (k in ACES_DEFAULTS[kind] and _is_default(v, ACES_DEFAULTS[kind][k]))}
    for bound in BOUNDS if kind == "predicate" else ():
        flag = f"{bound}_inclusive"
        if out.get(bound) is None:
            out.pop(bound, None)
            out.pop(flag, None)
            continue
        if isinstance(out[bound], int) and not isinstance(out[bound], bool):
            out[bound] = float(out[bound])
        out[flag] = bool(out.get(flag))
    return out


def aces_form(data):
    """A config, as read, without what ACES reads for nothing: ``LEFT_OUT``, and the keys at ACES's defaults
    (``ACES_DEFAULTS``); with value bounds as ``BOUNDS`` writes them, and a trigger that names its predicate only as
    that name."""
    if not isinstance(data, dict):
        return data
    out = {k: v for k, v in data.items() if k not in LEFT_OUT}
    for section in ("predicates", "patient_demographics"):
        if isinstance(out.get(section), dict):
            out[section] = {name: _trimmed(p, "predicate") for name, p in out[section].items()}
    if isinstance(out.get("windows"), dict):
        out["windows"] = {name: _trimmed(w, "window") for name, w in out["windows"].items()}
    if isinstance(out.get("trigger"), dict):
        trigger = _trimmed(out["trigger"], "trigger")
        out["trigger"] = trigger["predicate"] if set(trigger) == {"predicate"} else trigger
    return out


def _ordered(x):
    if isinstance(x, dict):
        return {k: _ordered(x[k]) for k in sorted(x, key=lambda k: (0, KEY_ORDER.index(k), "") if k in KEY_ORDER
                                                  else (1, 0, str(k)))}
    return [_ordered(v) for v in x] if isinstance(x, list) else x


def canonical_config(text: str) -> str:
    """A config written the way the item shows it: read as ACES reads it (YAML 1.2, ``ruamel.yaml`` safe), in
    ``aces_form`` (without comments, ``LEFT_OUT`` and the keys at ACES's defaults, value bounds as floats), with the
    keys in one fixed order (``KEY_ORDER``), one spelling of every value, and a string that YAML 1.2 would read as
    another type quoted. Two configs that differ only in these ways are the same text. Other ways of writing that
    ACES reads the same stay apart (``or(a,b)`` and ``or(a, b)``, ``(None,0)`` and ``(None, 0)``), and so do the
    names of predicates and windows (the module docstring, Blinding). A text that does not read as YAML stays as it
    is."""
    try:
        data = ruamel.yaml.YAML(typ="safe", pure=True).load(text)
    except Exception:
        return text
    return yaml.dump(_ordered(aces_form(data)), Dumper=_Plain, sort_keys=False, default_flow_style=False,
                     allow_unicode=True, width=4096)


def side_by_side(a: str, b: str) -> list[str]:
    """Two texts in two columns, A on the left and B on the right, their equal lines on one row (``difflib``, A
    against B); a row whose lines differ, or that one side lacks, starts with ``*``. The first row names the
    columns. Every line of A is in the left column, in order, and every line of B in the right one."""
    left, right = a.splitlines(), b.splitlines()
    width = max([len(x) for x in left] + [1])
    out = [f"  {'A'.ljust(width)} | B"]
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, left, right, autojunk=False).get_opcodes():
        for k in range(max(i2 - i1, j2 - j1)):
            x = left[i1 + k] if i1 + k < i2 else ""
            y = right[j1 + k] if j1 + k < j2 else ""
            out.append(f"{' ' if op == 'equal' else '*'} {x.ljust(width)} | {y}".rstrip())
    return out


def row_differences(reference: Counter, systems: Counter) -> dict[str, int]:
    """The rows only the reference has, only the systems' config has, and the label changes between them, counted as
    the scores file counts them (``fullscore.row_diff``): at one patient and prediction time equal rows cancel, the
    rows left on the two sides are paired one to one, each pair a label change, and a row left without a partner is
    a row only its side has."""
    left: dict[str, Counter] = {"r": Counter(), "s": Counter()}
    for side, rows in (("r", reference - systems), ("s", systems - reference)):
        for (sid, t, _), n in rows.items():
            left[side][(sid, t)] += n
    pairs = sum(min(left["r"][k], left["s"][k]) for k in left["r"].keys() & left["s"].keys())
    return {"only_reference": sum(left["r"].values()) - pairs, "only_config": sum(left["s"].values()) - pairs,
            "label_differs": pairs}


def banded(count) -> int | str | None:
    """A full-data count as an item may show it: from 1 to 9 as "1-9" (the scores file writes them so; an exact one
    is banded here too), None (withheld) as None, any other as it is."""
    return fs.small(count) if isinstance(count, int) and not isinstance(count, bool) else count


# ------------------------------------------------------------------------------------------------ which tasks


@dataclass
class Case:
    """A task that is looked at: the systems that agree, their rows and their configs."""

    task_id: str
    folder: Path
    te: TaskEval
    labels: list[str]                     # the agreeing labels, in ``label_order``
    rows: tuple[Counter | None, Counter]  # the rows of the config a correction takes: demo (None: it does not run
                                          # there), hidden patients
    configs: dict[str, str]               # label -> final config, for the agreeing labels
    full: dict | None = None              # its comparison with the reference on the full data (``FullScores.counts``)
    demo_rows_differ: bool = False        # the agreeing configs agree on the full data, not on the demo data

    @property
    def config_label(self) -> str:
        return self.labels[0]


def _final_config(row: dict) -> str | None:
    path = runs_dir() / str(row.get("run_id")) / "state.json"
    return json.loads(path.read_text()).get("final_config") if row.get("run_id") and path.is_file() else None


def folders_of(rows: list[dict], run_index: int, task_root: Path | None) -> dict[str, Path]:
    """Task id -> task folder, for the rows of one run index."""
    out = {}
    for r in rows:
        if r.get("run_index", 0) == run_index and r["task_id"] not in out:
            out[r["task_id"]] = (task_root / r["task_id"] if task_root is not None
                                 else task_folder(r.get("task_set"), r["task_id"]))
    return out


def _on_full_data(task_id: str, te: TaskEval, by_label: dict[str, dict], configs: dict[str, str | None],
                  full: FullScores, problems: Counter) -> tuple[dict[str, Hashable | None], Hashable, dict]:
    """The keys the full-data trigger groups configs by, (full-data digest, rows on the hidden patients), per label,
    the reference's key and the scores entries per label. A run that changed since the export, a config without a
    score and a reference other than the one scored are counted in ``problems``."""
    ref_sha = fs.config_sha(te.task.reference_yaml)
    if (full.tasks.get(task_id) or {}).get("reference") != ref_sha:
        problems["reference"] += 1
        return {}, None, {}
    ref_digest = full.digest(full.entry(task_id, ref_sha))
    if ref_digest is None:
        problems["reference_not_run"] += 1
        return {}, None, {}
    keys, entries = {}, {}
    for label, config in configs.items():
        r = by_label[label]
        if config is None and not (runs_dir() / str(r.get("run_id")) / "state.json").is_file():
            keys[label] = None                 # no saved state: no config, as on the demo
            continue
        sha = fs.config_sha(config) if has_config(config) else None
        exported = full.runs.get(cell(r))
        if exported is None or exported.get("run_id") != r.get("run_id") or exported.get("final") != sha:
            problems["run"] += 1
            continue
        entry = full.entry(task_id, sha)
        if sha is not None and entry is None:
            problems["unscored"] += 1
            continue
        digest = full.digest(entry)
        hidden = hidden_rows(te, config) if digest is not None else None
        keys[label] = None if hidden is None else (digest, frozenset(hidden.items()))
        entries[label] = entry
    return keys, (ref_digest, frozenset(te.expected.items())), entries


PROBLEMS = {
    "run": "{n} run(s) of the batch are not the runs the full-data scores were computed from (the run, or the sha of "
           "its final config, is not the export's)",
    "unscored": "{n} final config(s) of the batch have no full-data score",
    "reference": "the reference of {n} task(s) is not the one the full-data scores were computed from",
    "reference_not_run": "the reference of {n} task(s) did not run on the full data",
}
"""What ``_on_full_data`` counts when the full-data scores do not belong to the batch: counts only, no task named."""


def _problems(problems: Counter) -> str:
    return ("; ".join(text.format(n=problems[k]) for k, text in PROBLEMS.items() if problems[k])
            + ": give the task folders the batch was scored with, or export, label, compare and apply again; nothing "
              "was written")


def select(rows: list[dict], run_index: int = 0, task_root: Path | None = None,
           exclude_demo_spans: Iterable[Span] | None = None,
           full: FullScores | None = None) -> tuple[list[Case], dict]:
    """The tasks looked at among the rows of one run index, and counts: tasks with rows of that run index, and
    runs without a saved state (their configs count as missing).

    With ``full`` (a folder scored on the full data) configs are grouped by their rows on the full data (the keyed
    digest of the scores file) and on the hidden patients, against the reference's digest and the expected rows;
    without it (no full-data scores) by their rows on the demo data and the hidden patients. Raises CheckError when
    the full-data scores do not belong to the batch's runs or task folders."""
    by_task: dict[str, dict[str, dict]] = {}
    for r in rows:
        if r.get("run_index", 0) == run_index:
            by_task.setdefault(r["task_id"], {})[r.get("label") or r["system"]] = r
    folders = folders_of(rows, run_index, task_root)
    cases, no_state, problems = [], 0, Counter()
    for task_id in sorted(by_task):
        te = prepared(folders[task_id], exclude_demo_spans)
        configs = {}
        for label, r in by_task[task_id].items():
            if not (runs_dir() / str(r.get("run_id")) / "state.json").is_file():
                no_state += 1
            configs[label] = _final_config(r)
        if full is None:
            keys = {label: None if (rs := config_rows(te, c)) is None else _frozen(rs) for label, c in configs.items()}
            reference, entries = _frozen(reference_rows(te)), {}
        else:
            keys, reference, entries = _on_full_data(task_id, te, by_task[task_id], configs, full, problems)
        for labels in agreeing_groups(keys, reference):
            config = configs[labels[0]]
            demo = demo_rows(te, config)
            cases.append(Case(task_id, folders[task_id], te, labels, (demo, hidden_rows(te, config)),
                              {x: configs[x] for x in labels},
                              full=full.counts(entries[labels[0]]) if full is not None else None,
                              demo_rows_differ=any(demo_rows(te, configs[x]) != demo for x in labels)))
    if problems:
        raise CheckError(_problems(problems))
    return cases, {"tasks": len(by_task), "no_state": no_state}


# ------------------------------------------------------------------------------------------------ items


def _time(t: datetime) -> str:
    return t.strftime("%Y-%m-%d %H:%M:%S" if t.second else "%Y-%m-%d %H:%M")


def labelling(rows: Counter) -> list[list]:
    """A patient's rows as [prediction time, label] pairs, in time order (a row produced twice is listed twice)."""
    return [[_time(t), bool(lab)] for (_, t, lab), n in sorted(rows.items(), key=lambda kv: (kv[0][1], kv[0][2]))
            for _ in range(n)]


def config_counts(case: Case, letter: str) -> dict | None:
    """The counts the config item shows, under the letters (``letter`` is the reference's): on the full data from
    the scores file, banded and withheld as there; without full-data scores on the demo data, exactly (public
    data). None when neither is known."""
    other = _other(letter)
    if case.full is not None:
        return {"on": FULL_DATA, "only": {letter: banded(case.full["only_reference"]),
                                          other: banded(case.full["only_config"])},
                "label_differs": banded(case.full["label_differs"])}
    if case.rows[0] is None:
        return None
    d = row_differences(reference_rows(case.te)[0], case.rows[0])
    return {"on": DEMO, "only": {letter: d["only_reference"], other: d["only_config"]},
            "label_differs": d["label_differs"]}


def fresh_seed() -> int:
    """A seed for the A/B letters and the order of the items that nobody can know before key.json holds it."""
    return secrets.randbits(64)


def make_items(cases: list[Case], seed: int) -> tuple[list[dict], dict[str, dict]]:
    """The items of every case, with what key.json records per task: its patients, then the item with its two
    configs side by side. ``random.Random(seed)`` draws the order of a task's patients (so that it follows neither
    their kinds nor their source) and then, item by item, the letter of the reference's side."""
    rng = random.Random(seed)
    items: list[dict] = []
    tasks: dict[str, dict] = {}
    for case in cases:
        if case.task_id in tasks:          # only possible with four or more labels in the batch
            raise CheckError("two groups of systems agree on different rows for one task; a correction needs one")
        ref = reference_rows(case.te)
        kinds = kinds_of(case.te, case.rows)
        filter_configs = [case.te.task.reference_yaml, *case.configs.values()]
        demo_pick = pick_demo(kinds["demo"], shown_event_counts(sorted(kinds["demo"]), filter_configs))
        chosen = [("hidden", sid, kinds["hidden"][sid]) for sid in sorted(kinds["hidden"])]
        chosen += [("demo", sid, kind) for kind, sid in demo_pick.items()]
        rng.shuffle(chosen)                # the kinds' order is public (plan §13): an item's place must not tell it
        ids = []
        for source, sid, kind in chosen:
            i = 0 if source == "demo" else 1
            letter = "A" if rng.random() < 0.5 else "B"
            other = "B" if letter == "A" else "A"
            item = {"id": f"item-{len(items) + 1:03d}", "task_id": case.task_id, "folder": str(case.folder),
                    "subject_id": sid, "source": source, "kind": kind, "reference": letter,
                    "rows": {letter: labelling(by_subject(ref[i]).get(sid, Counter())),
                             other: labelling(by_subject(case.rows[i]).get(sid, Counter()))}}
            items.append(item)
            ids.append(item["id"])
        config = case.configs[case.config_label]
        letter = "A" if rng.random() < 0.5 else "B"      # plan §13: the two configs side by side, as A and B
        item = {"id": f"item-{len(items) + 1:03d}", "task_id": case.task_id, "folder": str(case.folder),
                "subject_id": None, "source": CONFIG, "kind": None, "reference": letter,
                "configs": {letter: canonical_config(case.te.task.reference_yaml),
                            _other(letter): canonical_config(config)},
                "counts": config_counts(case, letter)}
        items.append(item)
        ids.append(item["id"])
        tasks[case.task_id] = {
            "folder": str(case.folder), "labels": case.labels, "config_label": case.config_label, "config": config,
            "config_texts_differ": len(set(case.configs.values())) > 1,
            "filter_configs": filter_configs,
            "differing": {source: {"total": len(kinds[source]),
                                   **{k: sum(1 for v in kinds[source].values() if v == k) for k in KINDS}}
                          for source in SOURCES},
            "shown": {"hidden": sorted(kinds["hidden"]), "demo": {k: demo_pick.get(k) for k in KINDS}},
            "full": case.full,
            "demo_runs": case.rows[0] is not None,
            "demo_rows_differ": case.demo_rows_differ,
            "items": ids,
        }
    return items, tasks


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return _time(value)
    if isinstance(value, float):
        return f"{value:g}"
    return str(value).replace("|", "\\|")


def _table(events: list[tuple]) -> list[str]:
    lines = ["| time | code | value | text |", "|---|---|---|---|"]
    return lines + ["| " + " | ".join(_cell(v) for v in ev) + " |" for ev in events]


def _shown_labelling(rows: list[list]) -> list[str]:
    if not rows:
        return ["- no row: the patient is not in the cohort"]
    return [f"- prediction time {t}: label {'true' if lab else 'false'}" for t, lab in rows]


def spec_copy(task_id: str) -> str:
    """Where the judge finds a task's ``hidden_spec.yaml``: a copy in the ``--out`` folder. The task folder also holds
    ``reference.yaml`` and ``timelines.yaml``, which tell the reference's labelling, so no item names it."""
    return f"specs/{task_id}.yaml"


def _count(value) -> str:
    return "withheld" if value is None else str(value)


def config_markdown(item: dict) -> list[str]:
    """The item with a task's two configs side by side, and the counts of rows that only one of them gives."""
    lines = ["Two configs of the task, A and B, both written the same way here: comments, `metadata`, "
             "`description` and keys that ACES reads the same as their absence (such as `value_min: null` or "
             "`static: false`) left out, keys always in the same order, a value bound written as a decimal number "
             "with its `*_inclusive` as true or false (false: the bound itself is outside the range). Rows marked "
             "`*` differ between them. Which config follows the definition?", ""]
    counts = item["counts"]
    if counts is None:
        lines += ["The rows they give are not known.", ""]
    else:
        lines += ["On full MIMIC-IV (\"1-9\": a count from 1 to 9; \"withheld\": a count that is not given out):"
                  if counts["on"] == FULL_DATA else "On the 100 demo patients (this folder holds no full-data counts):",
                  *(f"- rows only {x} gives: {_count(counts['only'][x])}" for x in ("A", "B")),
                  f"- label changes (a row of A and a row of B at one patient and prediction time, with different "
                  f"labels): {_count(counts['label_differs'])}", ""]
    return lines + ["```text", *side_by_side(item["configs"]["A"], item["configs"]["B"]), "```", ""]


def item_markdown(item: dict, out: Path, filter_configs: list[str]) -> list[str]:
    """One item for the judge; a demo patient's every event goes to ``out/events/<id>.csv``."""
    lines = [f"## {item['id']}", "", f"Task `{item['task_id']}`; its definition: `{spec_copy(item['task_id'])}`.", ""]
    if item["source"] == CONFIG:
        return lines + config_markdown(item)
    task = _load(str(Path(item["folder"]).resolve()))
    if item["source"] == "hidden":
        p = next(p for p in task.timelines.patients if p.subject_id == item["subject_id"])
        events = [(e.time, e.code, e.value, e.text) for e in p.events]
        lines += [f"Patient {item['subject_id']}: a synthetic patient of the task, all {len(events)} events.", ""]
    else:
        every = demo_events(item["subject_id"])
        (out / "events").mkdir(exist_ok=True)
        every.write_csv(out / "events" / f"{item['id']}.csv")
        shown = tested_events(every, filter_configs)
        cols = [c if c in shown.columns else None for c in ("time", "code", "numeric_value", "text_value")]
        events = [tuple(r.get(c) if c else None for c in cols) for r in shown.iter_rows(named=True)]
        lines += [f"Patient {item['subject_id']}: a MIMIC-IV demo patient. Shown: {len(events)} of its "
                  f"{every.height} events, the static ones and those whose code a predicate of either labelling's "
                  f"configs tests. Every event: `events/{item['id']}.csv`.", ""]
    lines += _table(events)
    for letter in ("A", "B"):
        lines += ["", f"Labelling {letter}:", *_shown_labelling(item["rows"][letter])]
    return lines + [""]


def _shown(path: Path) -> str:
    """A path as a message gives it: from the repository root when it lies inside the repository."""
    try:
        return str(path.resolve().relative_to(REPO_ROOT.resolve()))
    except ValueError:
        return str(path)


def out_folder(out: str | None, heldout: bool) -> Path:
    """The ``--out`` folder of a check. A held-out check names held-out tasks in its files, so it writes inside
    ``HELDOUT_OUT`` (by default ``HELDOUT_OUT/refcheck``), which git ignores and the deny rules keep every session
    out of; any other place is refused (a data-security guard). Raises CheckError (no task named)."""
    if not heldout:
        if not out:
            raise CheckError("give --out DIR: a new or empty folder for items.md, answers.json and key.json")
        return Path(out)
    folder = Path(out) if out else HELDOUT_OUT / HELDOUT_DEFAULT
    if not _inside(folder.resolve(), HELDOUT_OUT.resolve()):
        raise CheckError(f"for a held-out batch --out must lie inside {_shown(HELDOUT_OUT)}/ (default: "
                         f"{_shown(HELDOUT_OUT / HELDOUT_DEFAULT)}): its files name held-out tasks, and git ignores "
                         "that folder and the deny rules keep sessions out of it; nothing was written")
    return folder


def write_items(out: Path, items: list[dict], tasks: dict[str, dict], meta: dict, stamp: str | None = None,
                heldout: bool = False) -> None:
    """Write ``items.md``, ``specs/``, ``events/``, ``answers.json`` and ``key.json``; ``items.md`` and ``key.json``
    start with ``stamp`` (``fulldata.check``'s preview stamp) when there is one. For a held-out batch the files that
    name its tasks say first that they are for Howie's eyes: ``items.md`` and each spec copy (as a YAML comment) start
    with ``rows.FOR_HOWIE``, ``key.json`` with ``rows.FOR_HOWIE_KEY``. ``answers.json`` holds item ids only, which
    ``--apply`` and the lock read as they are."""
    out.mkdir(parents=True, exist_ok=True)
    if tasks:
        (out / "specs").mkdir(exist_ok=True)
    for task_id, entry in tasks.items():
        spec = (Path(entry["folder"]) / "hidden_spec.yaml").read_bytes()
        (out / spec_copy(task_id)).write_bytes(f"# {FOR_HOWIE}\n".encode() + spec if heldout else spec)
    md = ["# Which labelling follows the task's definition?", "",
          f"{len(items)} item(s) from {len(tasks)} task(s). For each item, open the task's definition, "
          "`specs/<task>.yaml` next to this file (a copy of its `hidden_spec.yaml`), and decide which of the two "
          "labellings of the patient, or which of the two configs, follows it. Write \"A\", \"B\" or \"unsure\" for "
          "the item in `answers.json`, next to this file. Do not open `key.json`, nor the task folders: they would "
          "tell which is which.", ""]
    for item in items:
        md += item_markdown(item, out, tasks[item["task_id"]]["filter_configs"])
    text = stamped("\n".join(md), stamp)
    (out / "items.md").write_text(for_howie(text) if heldout else text)
    (out / "answers.json").write_text(json.dumps({i["id"]: None for i in items}, indent=1) + "\n")
    key = stamped_json({**meta, "tasks": tasks, "items": items}, stamp)
    (out / "key.json").write_text(json.dumps(for_howie_json(key) if heldout else key, indent=1) + "\n")


# ------------------------------------------------------------------------------------------------ --apply


def _other(letter: str) -> str:
    return "B" if letter == "A" else "A"


def read_answers(answers_path: Path, key: dict) -> dict[str, str | None]:
    """The judge's answers by item: "A", "B", "unsure" or None. Raises CheckError on an unknown item or answer."""
    answers = json.loads(answers_path.read_text())
    if not isinstance(answers, dict):
        raise CheckError(f"{answers_path} must map each item id to \"A\", \"B\" or \"unsure\"")
    ids = {i["id"] for i in key["items"]}
    unknown = [a for a in answers if a not in ids]
    if unknown:
        raise CheckError(f"{len(unknown)} answer(s) name no item of key.json")
    out = {}
    for item_id, a in answers.items():
        value = a.strip().lower() if isinstance(a, str) else a
        if value in (None, ""):
            out[item_id] = None
        elif value in ("a", "b", "unsure"):
            out[item_id] = value.upper() if value in ("a", "b") else "unsure"
        else:
            raise CheckError(f"{item_id}: the answer must be \"A\", \"B\" or \"unsure\"")
    return out


def deciding_items(entry: dict, items: dict[str, dict]) -> tuple[list[str], str]:
    """The items whose answers decide a task, and which they are (plan §13): its patient items, or its config item
    when it has no patient item (its configs differ on the full data only)."""
    patients = [i for i in entry["items"] if items[i].get("source") != CONFIG]
    if patients:
        return patients, "patient items"
    config = [i for i in entry["items"] if items[i].get("source") == CONFIG]
    return config, "config item" if config else "no item"


def decide(key: dict, answers: dict[str, str | None]) -> tuple[list[str], list[str]]:
    """The tasks to correct and the tasks left. A task is corrected only when the systems' side is picked on every
    item that decides it (``deciding_items``): on every patient item, whatever its config item says, or on its
    config item when it has no patient item (plan §13)."""
    items = {i["id"]: i for i in key["items"]}
    corrected, left = [], []
    for task_id, entry in key["tasks"].items():
        deciding, _ = deciding_items(entry, items)
        ok = bool(deciding) and all(answers.get(i) == _other(items[i]["reference"]) for i in deciding)
        (corrected if ok else left).append(task_id)
    return corrected, left


def _yaml_rt(text: str) -> YAML:
    """A round-trip YAML that writes ``text`` back as it was (indentation guessed from it)."""
    _, ind, bsi = load_yaml_guess_indent(text)
    ind, bsi = ind or 2, bsi or 0
    y = YAML()
    y.preserve_quotes = True
    y.width = 4096
    y.indent(mapping=max(ind - bsi, 2), sequence=max(ind, 2), offset=bsi)
    return y


def _expected_seq(rows: list[tuple[datetime, bool]]) -> CommentedSeq:
    seq = CommentedSeq()
    for t, lab in rows:
        m = CommentedMap()
        m["prediction_time"] = DoubleQuotedScalarString(_time(t))
        m["label"] = bool(lab)
        m.fa.set_flow_style()
        seq.append(m)
    if not rows:
        seq.fa.set_flow_style()
    return seq


def rewrite_expected(text: str, new: dict[int, list[tuple[datetime, bool]]]) -> str:
    """``timelines.yaml`` with the expected rows of the patients in ``new`` replaced, the rest kept as written."""
    y = _yaml_rt(text)
    data = y.load(text)
    for p in data["patients"]:
        if p["subject_id"] in new:
            p["expected"] = _expected_seq(new[p["subject_id"]])
    buf = io.StringIO()
    y.dump(data, buf)
    return buf.getvalue()


def _without_expected(data: dict, subjects: set[int]) -> dict:
    return {**data, "patients": [{k: v for k, v in p.items() if not (k == "expected" and p["subject_id"] in subjects)}
                                 for p in data["patients"]]}


def corrected_timelines(folder: Path, entry: dict) -> tuple[str, list[int]]:
    """The corrected ``timelines.yaml`` of a task and the hidden patients whose expected rows it changes.

    The agreeing config is run on the task's hidden patients. It must change exactly the hidden patients that
    differed at the check: every other hidden patient keeps its expected rows. Raises CheckError otherwise, and
    TwoRowsAtOneTime when a changed patient would get two rows at one prediction time (``timelines.yaml`` cannot
    hold that).
    """
    task = load_task(folder)
    with tempfile.TemporaryDirectory(prefix="clinforma_refcheck_") as tmp:
        res = build_timeline([p.as_timeline_input() for p in task.timelines.patients], str(Path(tmp) / "hidden.parquet"))
        if not res["ok"]:
            raise CheckError("the hidden patients of a task to correct do not build")
        try:
            rows = row_counter(run_aces_df(entry["config"], res["path"]))
        except Exception:
            raise CheckError("the config of a task to correct does not run on its hidden patients") from None
    new = by_subject(rows)
    old = {p.subject_id: Counter((p.subject_id, e.prediction_time, e.label) for e in p.expected)
           for p in task.timelines.patients}
    if set(new) - set(old):
        raise CheckError("the config of a task to correct gives rows to a subject that is not a hidden patient")
    changed = {sid for sid in old if new.get(sid, Counter()) != old[sid]}
    recorded = set(entry["shown"]["hidden"])
    if changed - recorded:
        raise CheckError(f"the config of a task to correct would change {len(changed - recorded)} hidden patient(s) "
                         "that did not differ at the check: the task set has changed since; nothing was written")
    if recorded - changed:
        raise CheckError(f"{len(recorded - changed)} hidden patient(s) of a task to correct that differed at the check "
                         "no longer differ: the task set has changed since; nothing was written")
    target = {sid: [(t, lab) for (_, t, lab), n in sorted(new.get(sid, Counter()).items(),
                                                          key=lambda kv: (kv[0][1], kv[0][2])) for _ in range(n)]
              for sid in changed}
    for sid, rs in target.items():
        if len({t for t, _ in rs}) < len(rs):
            raise TwoRowsAtOneTime(f"a task to correct is left as it is: {TwoRowsAtOneTime.WHY}")
    text = (folder / "timelines.yaml").read_text()
    out = rewrite_expected(text, target) if target else text     # no patient changes: the file stays as written
    # nothing but the expected rows of the changed patients may differ, and those must be the config's rows
    before, after = yaml.safe_load(text), yaml.safe_load(out)
    if _without_expected(before, changed) != _without_expected(after, changed):
        raise CheckError("rewriting timelines.yaml would change more than the expected rows; nothing was written")
    rewritten = {p.subject_id: Counter((p.subject_id, e.prediction_time, e.label) for e in p.expected)
                 for p in Timelines.model_validate(after).patients}
    if any(rewritten[sid] != new.get(sid, Counter()) for sid in changed):
        raise CheckError("the rewritten expected rows are not the config's rows; nothing was written")
    return out, sorted(changed)


def _inside(path: Path, folder: Path) -> bool:
    return path == folder or folder in path.parents


def check_stamp(key: dict) -> tuple[str | None, str | None]:
    """The stamp that the corrections of a check carry, and the check's trigger: ``key.json``'s own. A ``key.json``
    that records no trigger was written before this script could read the full data, so its check picked the tasks
    on the demo data: it gets the preview stamp and the line of such a check. A check of another run index than 0
    ends with the exploratory line (``EXPLORATORY``)."""
    stamp, trigger = key.get(PREVIEW_KEY), key.get("trigger")
    if trigger is None:
        trigger = DEMO
        stamp = f"{stamp or fulldata.PREVIEW_STAMP}\n{DEMO_TRIGGER.format(why=NO_TRIGGER)}"
    run_index = key.get("run_index", 0)
    if isinstance(run_index, int) and run_index != 0:
        stamp = with_line(stamp, exploratory(run_index))
    return stamp, trigger


def apply(answers_path: Path, copy_to: Path) -> int:
    key_path = answers_path.parent / "key.json"
    if not key_path.is_file():
        raise CheckError(f"no key.json next to {answers_path}")
    key = json.loads(key_path.read_text())
    answers = read_answers(answers_path, key)
    heldout = key.get("heldout", True)
    if heldout and not _inside(answers_path.parent.resolve(), HELDOUT_OUT.resolve()):
        raise CheckError(f"the check of a held-out batch must lie inside {_shown(HELDOUT_OUT)}/: corrections.json, "
                         "written next to the answers, names held-out tasks; move the folder there")
    if not key.get("task_set"):
        raise CheckError("key.json names no single task set (its task folders lie in more than one folder)")
    source = Path(key["task_set"])
    target = copy_to.resolve()
    if any(_inside(target, f.resolve()) for f in FROZEN):
        raise CheckError("--copy-to may not lie inside eval/tasks/heldout or eval/tasks/dev")
    if _inside(target, source.resolve()):
        raise CheckError("--copy-to may not lie inside the task set it copies")
    if copy_to.exists() and (not copy_to.is_dir() or any(copy_to.iterdir())):
        raise CheckError(f"--copy-to {copy_to} exists and is not empty; give a new folder")
    if not source.is_dir():
        raise CheckError(f"the task set {source} named in key.json is not there")
    corrected, left = decide(key, answers)
    rewritten, skipped = {}, []
    for t in corrected:                                             # every check first
        try:
            rewritten[t] = corrected_timelines(source / t, key["tasks"][t])
        except TwoRowsAtOneTime:                # this task cannot be corrected; the others can
            skipped.append(t)
    corrected = [t for t in corrected if t not in skipped]
    copy_to.mkdir(parents=True, exist_ok=True)
    for child in sorted(source.iterdir()):
        if child.is_dir():
            shutil.copytree(child, copy_to / child.name)
        elif child.name == "tasks.yaml":
            shutil.copy2(child, copy_to / child.name)
    for t in corrected:
        (copy_to / t / "reference.yaml").write_text(key["tasks"][t]["config"])
        (copy_to / t / "timelines.yaml").write_text(rewritten[t][0])
        load_task(copy_to / t)                                       # the corrected folder still loads
    items = {i["id"]: i for i in key["items"]}

    def answers_of(t: str) -> dict:
        return {i: answers.get(i) for i in key["tasks"][t]["items"]}

    def decided_by(t: str) -> str:
        return deciding_items(key["tasks"][t], items)[1]

    stamp, trigger = check_stamp(key)          # a check on the demo data: its corrections are a preview too
    record = {
        "copy": str(target), "task_set": str(source), "trigger": trigger, "run_index": key.get("run_index"),
        "corrected": [{"task_id": t, "config_label": key["tasks"][t]["config_label"],
                       "hidden_patients_changed": rewritten[t][1], "decided_by": decided_by(t),
                       "answers": answers_of(t)} for t in corrected],
        "left": [{"task_id": t, "decided_by": decided_by(t), "answers": answers_of(t)} for t in left],
        "skipped": [{"task_id": t, "config_label": key["tasks"][t]["config_label"], "why": TwoRowsAtOneTime.WHY,
                     "decided_by": decided_by(t), "answers": answers_of(t)} for t in skipped],
    }
    record = stamped_json(record, stamp)
    corrections = json.dumps(for_howie_json(record) if heldout else record, indent=1) + "\n"
    for folder in (answers_path.parent, copy_to):          # in the copy, rescore --task-root and S3 find it
        (folder / "corrections.json").write_text(corrections)
    if skipped and heldout:                    # a count: no held-out task named
        print(f"warning: {len(skipped)} task(s) that the answers call for are not corrected: for each, "
              f"{TwoRowsAtOneTime.WHY}; corrections.json lists them under \"skipped\"", file=sys.stderr)
    for t in skipped if not heldout else []:
        print(f"warning: {t} is not corrected, although the answers call for it: {TwoRowsAtOneTime.WHY}",
              file=sys.stderr)
    n_sys = sum(1 for i, a in answers.items() if a == _other(items[i]["reference"]))
    n_ref = sum(1 for i, a in answers.items() if a == items[i]["reference"])
    lines = [f"tasks corrected: {len(corrected)} of {len(key['tasks'])} looked at; items: {len(items)} (the systems' "
             f"side picked on {n_sys}, the reference's on {n_ref}, unsure or unanswered {len(items) - n_sys - n_ref})"]
    if skipped:
        lines.append(f"tasks not corrected although the answers call for it: {len(skipped)} (see the warning)")
    if not heldout:
        for t in corrected:
            lines.append(f"- corrected: {t} (reference.yaml from {key['tasks'][t]['config_label']}; hidden patients "
                         f"changed: {', '.join(map(str, rewritten[t][1])) or 'none'})")
        for t in left:
            lines.append(f"- left: {t}")
        for t in skipped:
            lines.append(f"- not corrected: {t} ({TwoRowsAtOneTime.WHY})")
    lines.append(f"wrote the task set to {copy_to} (with corrections.json in it), and "
                 f"{answers_path.parent / 'corrections.json'}")
    print(stamped("\n".join(lines), stamp))
    return 0


# ------------------------------------------------------------------------------------------------ main


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python scripts/reference_check.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("batch", nargs="?", help="a batch folder: the one fullscore apply wrote, e.g. "
                                             "results/eval/heldout-full")
    ap.add_argument("--out", help="a new or empty folder for items.md, answers.json and key.json; for a held-out "
                                  "batch it must lie inside results/eval/heldout-refs/ (default: "
                                  "results/eval/heldout-refs/refcheck)")
    ap.add_argument("--runs", type=int, default=0, help="the run index whose final configs are compared (default 0, "
                                                        "the one plan §13 uses; any other gives an exploratory check, "
                                                        "and everything it writes says so)")
    ap.add_argument("--seed", type=int, help="the seed of the A/B letters and of the order of the items (default: a "
                                             "fresh one; key.json records it, and nothing else shows it)")
    ap.add_argument("--task-root", help="take every task folder from DIR/<task_id> (default: as the batch was scored)")
    ap.add_argument("--scores", metavar="FILE", help="for a folder that fullscore apply wrote: the scores file it read, "
                                                     "when it is no longer where fullscore.json says")
    ap.add_argument(fulldata.PREVIEW_OPTION, action="store_true", dest="demo_preview",
                    help="check a held-out folder that holds no full-data scores on the demo data, as a preview: "
                         "everything written then says so (analysis plan §3)")
    ap.add_argument("--apply", metavar="ANSWERS", help="write the corrected copy of the task set that answers.json "
                                                       "calls for")
    ap.add_argument("--copy-to", metavar="NEW_DIR", help="with --apply: a new or empty folder for the corrected copy")
    args = ap.parse_args(argv)
    if args.apply:
        if not args.copy_to:
            ap.error("--apply needs --copy-to NEW_DIR: a new or empty folder for the corrected copy of the task set")
        try:
            with library_messages_silenced(True):
                return apply(Path(args.apply), Path(args.copy_to))
        except CheckError as e:
            ap.error(str(e))
    if not args.batch:
        ap.error("give a batch folder (or --apply ANSWERS --copy-to NEW_DIR)")
    batch = Path(args.batch)
    if not (batch / "scores.jsonl").is_file():
        ap.error(f"no scores.jsonl in {batch}")
    rows = load_rows(batch)
    root, spans = scored_against(batch)
    if args.task_root:
        root = Path(args.task_root)
    folders = folders_of(rows, args.runs, root)
    heldout = (is_heldout(rows, batch) or any("heldout" in f.resolve().parts for f in folders.values())
               or recorded_heldout(batch))
    try:                                       # a held-out check writes where git and sessions do not look
        out = out_folder(args.out, heldout)
    except CheckError as e:
        ap.error(str(e))
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        ap.error(f"--out {out} exists and is not empty; give a new folder"
                 + (f" inside {_shown(HELDOUT_OUT)}/" if heldout else ""))
    parents = sorted({str(f.resolve().parent) for f in folders.values()})
    try:                                       # plan §3 and §13: the trigger reads the full data
        stamp = fulldata.check(batch, rows, heldout=heldout, demo_preview=args.demo_preview)
    except fulldata.DemoPreviewRefused as e:  # names folders and commands only
        ap.error(str(e))
    full = None
    if applied(batch, rows):
        try:
            full = load_full_scores(batch, Path(args.scores) if args.scores else None)
        except CheckError as e:
            ap.error(str(e))
    elif args.scores:
        ap.error(f"--scores is for a folder that fullscore apply wrote, and {batch} holds no {fulldata.PROVENANCE}")
    else:
        stamp = f"{stamp}\n{DEMO_TRIGGER.format(why=NO_FULL_SCORES)}"
    if args.runs != 0:                         # a process rule: it warns and labels (Dec 4), it does not refuse
        print(f"warning: analysis plan §13 looks at run 0; this check of run index {args.runs} is exploratory, and "
              "everything it writes says so", file=sys.stderr)
        stamp = with_line(stamp, exploratory(args.runs))
    seed = args.seed if args.seed is not None else fresh_seed()
    meta = {"batch": str(batch), "run_index": args.runs, "seed": seed, "trigger": FULL_DATA if full else DEMO,
            "scores": {"file": str(full.file), "sha256": full.sha256, "variant": full.variant} if full else None,
            "excluded_demo_spans": [sp.to_json() for sp in sorted(spans)], "heldout": heldout,
            "task_set": parents[0] if len(parents) == 1 else None, "task_sets": parents}
    try:
        with library_messages_silenced(True):
            cases, counts = select(rows, args.runs, root, spans, full)
            items, tasks = make_items(cases, seed)
            write_items(out, items, tasks, meta, stamp, heldout)
    except CheckError as e:                    # its message names no task or patient
        ap.error(str(e))
    except Exception as e:
        if not heldout:
            raise
        print(f"error: the check failed ({type(e).__name__}); details are not shown for a held-out batch",
              file=sys.stderr)
        return 1
    lines = [f"tasks looked at: {len(tasks)} of {counts['tasks']} with run-{args.runs} rows, picked by their rows on "
             + (f"the full data ({full.variant}) and the hidden patients" if full else
                "the demo data and the hidden patients") + f"; items written: {len(items)}"]
    if counts["no_state"]:
        lines.append(f"runs without a saved state: {counts['no_state']} (no config, so they agree with nothing)")
    lines.append(f"wrote {out / 'items.md'}, {out / 'answers.json'} and {out / 'key.json'}")
    print(stamped("\n".join(lines), stamp))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
