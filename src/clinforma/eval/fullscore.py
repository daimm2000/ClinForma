"""Full-data scoring: a run is correct when its final config gives the reference's rows on full MIMIC-IV and the
expected rows on every hidden patient (decided Dec 4, 2026: the reported result comes from the full data; the demo
stays a development preview).

    # 1. development Mac, no data: every distinct config of a batch, once, with a manifest
    python -m clinforma.eval.fullscore export results/eval/<batch> --out results/fullscore/<batch> [--runs N]
    #    or, references only (no batch): the references, second references and alternatives of a task root
    python -m clinforma.eval.fullscore export --tasks eval/tasks/<set> --out <folder outside the repository>
    #    (steps 2 and 3 as below; then, on the Mac: python -m clinforma.eval.fullscore refs --scores <FILE> --out <DIR>)
    # 2. cluster: every config on every shard (resumable; one slice of the configs per Slurm array task)
    python -m clinforma.eval.fullscore labels --meds-root <FULL> --export results/fullscore/<batch> --work <WORK>
        [--workers N] [--only SHA ...] [--slice I/N] [--attempt N] [--error-file FILE]
    # 3. cluster: aggregates only (exit code 3: the labels job stopped for some configs; run the repeat it wrote)
    python -m clinforma.eval.fullscore compare --meds-root <FULL> --export results/fullscore/<batch> --work <WORK>
        --out <FILE> [--attempt N] [--name NAME] [--error-file FILE]
    # 4. development Mac: a copy of the batch whose verdicts come from the full data
    python -m clinforma.eval.fullscore apply results/eval/<batch> --scores <FILE> --out results/eval/<batch>-full [--s1]

**export** reads the batch one row per run (``rows.load_rows``) and the task folders the way the batch was scored
(``errors.scored_against``: a rescored batch's ``--task-root``). For every run it takes the final config and the
first audited config (what the scorer scores for ``pre_audit_status``; none for a run that was never audited, whose
pre-audit config is its final one, or whose first audited config was not saved), and for every task its
``reference.yaml`` and ``alternatives/<K>.yaml`` for every must-ask key K of its ``must_ask.yaml`` (a task without the
folder has none). The folder's other files are no alternatives (``check_task`` warns about them and never checks
them): their names are listed per task as ``alternatives_other``, and hidden files are skipped. A task folder whose
``must_ask.yaml`` cannot be read is refused. Each distinct text is written once, as ``configs/<sha256 of the
text>.yaml``; ``manifest.json`` names the batch, the task folders, the code commit, per task the sha of its reference
and of each alternative by key, and per run the sha of each config (null: none). The run indices it takes follow
the lock of the confirmatory data, as ``rescore`` takes them (``export_limit``; plan §2, ROADMAP W9): once the
batch's ``lock.json`` gives R, the run indices below R (``--runs N`` may ask for fewer, not more); before the lock,
a held-out batch that holds run index 1 or 2 gives run index 0 alone (the default, or ``--runs 1``), since none of
its later runs is scored on the full data before the lock, and ``--runs`` of 2 or more is refused with a hint.
``--later-runs`` exports them too (decided Dec 4: a process rule warns and stamps instead of refusing): beyond the
plan, with a warning, and the manifest lists it under ``beyond_plan``, which the scores file copies. The manifest
records the limit and its rule (``run_limit``, ``run_limit_rule``). A run whose attempt ended after the time of the
lock or was made after it, and a row scored after it (stamped ``after_lock``), are left out
(``lock.without_after_lock``). The export of a held-out batch holds the held-out tasks' references and the systems'
final configs: it is never committed and goes to the cluster with rsync (``fulldata.HELDOUT_EXPORT``, which the
export prints; ``scripts/downstream/README.md``), while a development batch's export is committed and travels with
the code.

**export --tasks DIR** (references only; ROADMAP W5, plan §11 "Task checks", plan §13 "Downstream experiment") needs
no batch: every task folder in DIR (one that holds ``request.md``, the batch runner's rule) gives its
``reference.yaml``, its ``reference_g.yaml`` (the second reference) when there is one, and its alternatives. The
manifest has no runs, ``references_only`` true, ``second_reference`` per task (null: none), and ``heldout`` when a
part of DIR's path is named heldout. A held-out root's export holds its configs and names its tasks: it is refused
inside the repository.

**labels** runs every distinct config on every shard of the dataset and keeps the rows of each under
``WORK/labels/<label version>/rows/<sha>/<split>/<shard>.parquet`` (columns ``subject_id``, ``prediction_time``,
``boolean_value``). A shard already written is skipped and a shard is written to a temporary file first, so the step
resumes where it stopped. The label version (``label_store``; review G1, finding 1) is a fingerprint of what labels
the rows: the labelling code (``_rows_job``, ``downstream._run_aces``, ``downstream._as_labels`` and its schema,
``tools/aces_runner.py``), the versions of ACES, of the packages it computes with and of Python, and the dataset build
(``metadata/dataset.json`` and every shard's name and size). A change of any of them names a new folder, in which
every config is labelled again; the rows of older versions (and those of the layout before versions, ``WORK/rows``)
are not read, and the labels step names them in its log. The error marks, ``errors.json`` and the attempts below are
kept per label version too; the salt and the dataset's binding stay at the top of WORK.
``--slice I/N`` takes every N-th config of the sorted shas from the I-th on, and ``--only`` the configs whose sha
starts with the given prefixes: one Slurm array task per slice. A config that fails on a shard records the kinds of
its errors only (the exception's class; never its message, which can quote data values) in
``errors/<sha>.json``: ``error_types`` (every kind), ``n_shards_failed``, ``infrastructure`` (every failed shard
failed for memory, time or the file system: a MemoryError, an OSError or a subclass of either, TimeoutError included,
also inside ACES's error; ``infrastructure_error``) and ``error_type`` (the config's own error when a shard failed with
one, else the first kind), in the folder of the label version, where ``errors.json`` gathers them. A config that
fails is tried again by the next ``labels`` call. ``--attempt N`` (1, or 2 for the repeat below; any other is
refused) is recorded, the highest one, for every config the call labels, in ``attempts/<sha>.json`` there.

**compare** writes the scores file: aggregates only, nothing that identifies a patient. It reads the rows of the
current label version only, and records it (``labels``: the version, and the packages and Python of its
fingerprint; apply copies it into ``fullscore.json``). Per task, for every config of the task (the reference
included): whether it ran on every shard (else the kind of its error); a digest of its rows; whether its rows equal
the reference's (``equal``, from the digests), and under S1 (``equal_s1``: the rows whose prediction time lies in a
same-minute span of their subject, ``scorer.same_minute_spans``, computed per shard, left out of both sides). The
reference gives its rows, subjects and positives, overall and per split (``splits``: train, tuning and held_out, the
split folder of the shard), and whether its rows have one label only (``one_label``: rows, and no positive or no
negative among them). Every other config gives its comparison with the reference: the rows only the reference has,
only the config has, and the label changes between them; the Jaccard index of the two row multisets
(``jaccard_rows``, the scorer's ``jaccard``) and of their unique (subject, prediction time) keys (``jaccard_keys``);
and the share of shared keys with the same label (``label_agreement``, a key positive when any of its rows is). The
task's alternatives are configs of the task like the others. Per task ``alternatives`` gives one entry per key (its
sha; whether it ran, else its error kind; whether its rows equal the reference's, also under S1), and every config
that ran gets ``equal_alternatives`` and ``equal_alternatives_s1``: the sorted keys of the alternatives that ran and
whose rows equal the config's (by digest). S2a reads them on the full data (plan §8).

- Rows are multisets of (subject, prediction time, label). At one (subject, prediction time) equal rows cancel; what
  is left on the two sides is paired one to one, each pair a label change, and a row without a partner is a row
  only its side has (the convention of ``scripts/reference_check.py``).
- The digest is an HMAC-SHA256 of the rows sorted canonically, shard by shard in sorted shard order, keyed with a
  secret salt made once at ``WORK/.salt`` (owner-only) and written nowhere else, and keyed again with the task
  (``task_digest``): a digest shows equality within its task and nothing else.
- Every count from 1 to 9 is written as the string "1-9" (0, and 10 or more, are exact). No subject id and no
  timestamp of the data is written.
- Nothing that would give a count from 1 to 9 back, or narrow it, is written (``withhold``; plan §3; review G1,
  finding 0; the scores file says so under ``withheld``). A config that is not its task's reference (a system's
  config, an alternative, a second reference) writes no size: the reference's rows minus the rows only it has and
  the label changes are the rows both have, and these plus the rows only the config has and the label changes are
  the config's rows. Its comparison is written only when no cell of it (``CELLS``: rows and keys) and none of the
  config's own counts (rows, subjects, positives, negatives, in all and per split) is from 1 to 9, nor those of an
  entry linked to it: the same config in another task, or a config with the same rows in the task
  (``comparison_small``, ``linked_withheld``); else it is null, with ``comparison_withheld`` true. A config whose
  rows equal the reference's writes its comparison (0, 0, 0 and 1.0) whatever its counts. Nothing under S1 is
  counted for any entry (no rows S1 leaves out, no count, no index, no digest: their identities with the strict
  counts gave a count back), only ``equal_s1`` and ``equal_alternatives_s1``; of the spans, their number and kinds
  (``withhold_span_kinds``). A reference's per-split counts follow ``withhold_splits``. What stays open: the
  references' own sizes, which plan §11 reports, and what they tell together (their negatives, rows minus
  subjects, per split); the equal flags and the digests, which tell which entries have the same rows (an entry
  equal to its reference has the reference's sizes); that a comparison is withheld, which says that one of its
  counts, or of a linked entry's, is from 1 to 9; and counts finer than the cells, which no file reports and the
  reference's published sizes bound once a comparison is written (the positives among the rows only the reference
  has, say). tests/eval/test_fullscore_withheld.py checks the rule as an attacker who knows it.

Configs whose labels failed (plan §9, "Scoring on the full data"): a config with an error of its own on any shard
does not run (``error_type``: that kind). A config whose labels stopped for memory, time or the file system only, or
that has a shard with neither rows nor an error mark (its array task was killed for memory or time), is a failure of
the job, not of the config. Until the repeat has labelled it, such a config is pending: compare writes the scores of
every other config in a partial scores file (``partial`` true, ``n_pending``; a pending entry has ``runs`` null,
``pending`` and ``pending_reason``, and is never equal; a task whose reference is pending has ``reference_runs`` null
and ``reference_pending``) and exits with code 3 (decided Dec 4: an order of steps warns and stamps instead of
refusing). It prints the number of such configs and the exact lines of the repeat, and writes them to
``<scores file without .json>.repeat.sh`` (``guard.py`` keeps the job's stdout private): the labels job again for
those configs only (``ONLY`` = their sha prefixes, one array task each, four times the job script's ``--mem`` and
``--time``, ``ATTEMPT=2``), then the compare job with ``--attempt 2`` once that array has ended, finished or not.
Once the repeat has labelled it, such a config that stopped again does not run, with the one error kind
``JobStoppedTwice``, and compare names these configs in its log (sha prefixes); ``--stopped-twice-pending`` leaves
them pending instead (beyond the plan: recorded under ``beyond_plan``). The scores file records ``attempt``. The job
is repeated once whatever is submitted again: once the repeat has started on a config whose labels stopped again,
compare counts it as not running at any ``--attempt``, and labels does not label it again; a labels call of attempt 1
leaves every config the repeat labelled as the repeat left it. Beyond the plan, at an explicit request (decided
Dec 4: a process rule warns and stamps instead of refusing): ``--attempt`` 3 or more (above ``MAX_ATTEMPT``) is a
further try, and ``labels --relabel`` labels again the configs that the rule leaves; each warns, is recorded per
config, and the scores file lists it under ``beyond_plan`` (``attempt_notes``), after the notes of the export. An
``--attempt`` below 1 is refused. compare refuses, at any ``--attempt``, a config that no labels call has started on
(no rows, no error mark, no recorded attempt): the labels job has not run for it, or still runs.

A file at compare's ``--out`` is the last compare's: an older one is moved aside when compare starts
(``<name>.before-<time>.json``), and a repeat file once compare has written scores. ``--error-file FILE`` (labels and
compare) receives the message of a refusal (exit code 2) or of the repeat (exit code 3), which names counts, folders
and config shas only: ``guard.py`` keeps the job's output private.

**apply** writes a new batch folder, as ``eval/rescore.py`` writes one, from the rows below the limit of
``apply_limit`` (the export's limit; R of the lock at most; for a held-out batch that holds run index 1 or 2 and has
no lock, run index 0 alone, whatever the export holds, unless ``--later-runs``, beyond the plan: then the export's
limit, a warning, the step under ``beyond_plan``, and no report, since a held-out folder with run index 1 or 2 gets
no table before the lock, ``report``; ``fullscore.json`` gives the limit and its rule): the rows, the
batch runner's logs, the batch config, ``rescore.json`` (the task folders and the variant the rows were scored with)
and ``lock.json`` (the lock of the confirmatory data, plan §2) when the batch has them, the report, and
``fullscore.json`` (where the scores came from, and per system the demo-based status against the full-data status).
Apply takes scores of any build, so that the jobs can be tested on the demo build; ``scores.full_data`` in
``fullscore.json`` records whether they come from the accepted full build (``fulldata.FULL_BUILD``), and when they do
not, apply says so and the new folder is a preview, not a result (``fulldata.check``).
Nothing computed from the source's demo-based statuses is copied (``NOT_COPIED``, listed in ``fullscore.json`` as
``not_copied``): ``coverage.jsonl``, whose S2 flags read the run's status, is computed on the new folder
afterwards (``python -m clinforma.eval.coverage``). Every row keeps its demo-based values under new
names (``demo_correct``, ``demo_status``, ``demo_runs``, ``demo_jaccard``, ``demo_pre_audit_status``,
``demo_pre_audit_correct``, ``demo_repaired``, ``demo_regressed``; ``demo_equal`` keeps its name) and gets the
full-data comparison (``full_*``). Then ``correct`` is: the config runs on the full data and on the hidden patients,
every hidden patient passes (``hidden_pass``), and ``full_equal`` (``--s1``: ``full_equal_s1``); ``status`` is
correct, runs_but_wrong, or failed (no final config, or one that does not run on the full data or on the hidden
patients); ``runs`` and ``jaccard`` are the full data's; ``pre_audit_status`` and ``pre_audit_correct`` follow the same
rule for the pre-audit config, and ``repaired`` and ``regressed`` follow from them. So ``confirm`` and ``describe``
read full-data correctness from the new folder unchanged. ``full_equal_alternatives`` and
``full_equal_alternatives_s1`` are the final config's ``equal_alternatives``: a list when it ran on the full data,
None when there is none, it did not run, or the scores file has no alternatives for the task (an older export).
``fullscore.json`` gives the number of alternatives that did not run on the full data, per task for a development
batch and in total for a held-out one, and the runs whose status changed (``status_changes``: label, task and run
index; for a held-out batch an empty list, so that the file names no task) and their number
(``status_changes_count``). From a partial scores file, a run whose final or first audited config is pending (or
whose task's reference is) is carried through as pending (``full_pending``, ``full_pre_audit_pending``): failed and
never correct, neither repaired nor regressed; ``fullscore.json`` gives ``partial`` and the pending rows and
alternatives (``pending``; the runs listed for a development batch only), and every tool stamps the folder as
partial, not a result (``fulldata.PARTIAL_STAMP``). The scores file's ``beyond_plan`` is copied into
``fullscore.json``, and every tool stamps the folder with it (``fulldata.check``).

**refs** (development Mac) reads a scores file only and writes ``references.json`` and ``references.md``, whose first
lines say who may read them (a held-out set's per-task values are for Howie): per task the reference's size (rows,
subjects, positives, positives in the train split, share positive from the published counts, one label only);
whether ``reference_g.yaml`` exists, runs and gives the reference's rows, and if not the rows only one side has and
the label changes (where the scores file writes them), and whether it gives them under S1; per alternative whether
it runs and gives the reference's rows. Such an alternative is flagged: its other answer changes no row on the full
data. The terminal shows totals only for a held-out set (references that ran and did not, with no rows, with one
label only; second references that differ; alternatives that do not run or give the reference's rows), and the
tables too for development tasks.

apply refuses rows that do not record the hidden patients' result apart from the demo's (rescore the batch first),
configs, references or alternatives that changed since the export, and a config without a score. A task whose
reference did not run on the full data (plan §13: a defect of the task) no longer stops the batch (decided Dec 4,
review G1): apply leaves that task's runs out of the folder it writes (score rows and runner's records), so that
every analysis leaves the task out, records them (``reference_did_not_run``: the number of tasks and rows, and the
tasks of a development batch), prints the count, and lists the step under ``beyond_plan``; it refuses only when no
task is left.
For a held-out batch only counts are printed.
"""

from __future__ import annotations

import argparse
import builtins
import hashlib
import hmac
import importlib.metadata
import inspect
import json
import os
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import time
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from multiprocessing import get_context
from pathlib import Path

import polars as pl
import yaml
from pydantic import TypeAdapter

from clinforma.downstream import LABEL_SCHEMA, SPLITS, _as_labels, _Inline, _run_aces, data_shards
from clinforma.eval import fulldata
from clinforma.eval.errors import scored_against
from clinforma.eval.report import write_report
from clinforma.eval import lock as data_lock
from clinforma.eval.rescore import (
    RUNNER_LOGS,
    RescoreError,
    _batch_config,
    _discard,
    _first_missing,
    _shown,
    counts_only,
    label_order,
    run_limit as rescore_run_limit,
    runner_records,
    saved_state,
    task_dir,
)
from clinforma.eval.rows import RESCORE_INFO, cell, is_heldout, read_rows, load_rows, rescore_info
from clinforma.eval.scorer import SAME_MINUTE_PAIRS, Span, first_audited_config, same_minute_spans, was_audited
from clinforma.paths import REPO_ROOT, runs_dir
from clinforma.spec import MustAskItem
from clinforma.state import RunState
from clinforma.tools import aces_runner
from clinforma.tools.aces_runner import AcesError

FORMAT = "clinforma-fullscore/1"
SMALL = "1-9"
MANIFEST, CONFIGS = "manifest.json", "configs"
ROWS, ERRORS, ERROR_MARKS, SALT, DATASET = "rows", "errors.json", "errors", ".salt", "dataset.json"
LABELS, VERSION = "labels", "version.json"
"""``WORK/labels/<label version>/``: the rows, error marks and attempts of one label version (``label_store``), and
its fingerprint in ``version.json``. The salt and the dataset's binding stay at the top of WORK."""
LABEL_PACKAGES = ("es-aces", "polars", "pyarrow", "numpy", "meds", "hydra-core", "omegaconf")
"""The distributions whose versions are part of the label version, with es-aces's own requirements
(``label_packages``): ACES and what it computes with."""
PROVENANCE = "fullscore.json"
COVERAGE = "coverage.jsonl"
NOT_COPIED = (COVERAGE,)
"""The files of the source that apply leaves behind: computed from its demo-based statuses. ``coverage.jsonl``'s S2a
and S2b read the status of the run's row (``eval/coverage.py``); coverage runs on the new folder (ROADMAP W7.4)."""
LOCK = "lock.json"
"""The record of the lock of the confirmatory data (analysis plan §2) in a batch folder: apply copies it."""
SECOND_REFERENCE = "reference_g.yaml"
"""A task's second reference, written apart from ``hidden_spec.yaml`` (``eval/second_reference.py``)."""
REFS_FORMAT = "clinforma-fullscore-refs/1"
REFS_JSON, REFS_MD = "references.json", "references.md"
REFS_NOTE_HELDOUT = ("For Howie: held-out per-task values. No model session reads this file before run 0 is scored on "
                     "the full data (ROADMAP W5); the authoring session never does.")
REFS_NOTE_DEV = "Development tasks: per-task values on the full data; no held-out task."
"""The first line of ``references.md`` and ``references.json``: who may read them."""

KEY = ["subject_id", "prediction_time"]
TRIPLE = [*KEY, "boolean_value"]
SPAN_CODES = tuple(code for _, leave, enter in SAME_MINUTE_PAIRS for code in (leave, enter))
STRUCTURAL = frozenset({"n_shards", "attempt"})
"""Whole numbers of the scores file that count no patient and no row: written exactly, whatever their size."""
SIZES = ("n_rows", "n_subjects", "n_positive")
"""A config's size counts, written overall and per split."""
KEPT_SPLIT = "train"
"""The split whose counts stay when ``withhold_splits`` withholds the others: plan §13 picks the downstream task by
its reference's positive labels in the train split."""
SPAN_KINDS = ("n_spans_hospital", "n_spans_icu")
DIFF_COUNTS = ("n_only_reference", "n_only_config", "n_label_differs")
"""The counts of a comparison: the rows only the reference has, only the config has, and the label changes."""
INDICES = ("jaccard_rows", "jaccard_keys", "label_agreement")
"""The overlap indices of a comparison (``floor3``)."""
CELLS = ("common", "only_reference", "only_config", "label_differs", "keys_agree", "keys_disagree",
         "keys_only_reference", "keys_only_config")
"""The cells of a config's comparison with its reference (``comparison_cells``; raw, never written): the rows both
have with the same label, the rows only the reference has, only the config has, and the label changes; the (subject,
prediction time) keys both have with the same label and with another label, and the keys only one side has. Every
count of the comparison is a cell or a sum of cells, and every index a ratio of such sums."""

INFRASTRUCTURE = (MemoryError, OSError)
"""Errors of the scoring job, not of the config (plan §9, "Scoring on the full data"): memory, and the operating and
file system (OSError and its subclasses, TimeoutError among them)."""
_INFRASTRUCTURE_NAMES = frozenset(n for n, c in vars(builtins).items()
                                  if isinstance(c, type) and issubclass(c, INFRASTRUCTURE))
JOB_STOPPED_TWICE = "JobStoppedTwice"
"""The error kind compare writes for a config whose labels job stopped for memory, time or the file system on the
first try and again on the repeat with four times the memory and time (a labels call of attempt 2 had started on it):
the config does not run (plan §9). A reference with this kind leaves its task unscored: apply leaves its runs out."""
ATTEMPTS = "attempts"
"""``WORK/attempts/<sha>.json``: the highest ``--attempt`` of a labels call that labelled the config, and
``relabelled`` once ``labels --relabel`` labelled it again after its repeat."""
MAX_ATTEMPT = 2
"""The labels job is repeated once (plan §9): ``--attempt`` is 1 for the first job and 2 for its repeat. A higher one
is a further try beyond the plan: labels and compare allow it with a warning, and the scores file records it under
``beyond_plan`` (``check_attempt``; decided Dec 4: a process rule warns and stamps instead of refusing)."""
BEYOND_PLAN = "beyond_plan"
"""The key under which the export's manifest, the scores file and ``fullscore.json`` list, one sentence each, what
was done beyond the analysis plan: at a user's explicit request (a further attempt, a relabel, configs that stopped
twice left pending, a later run index before the lock) or by apply (the runs of tasks whose reference did not run,
left out): counts only, never a task. ``fulldata.check`` stamps every output of such a folder with them."""
REPEAT_EXIT = 3
"""The exit code of compare when the labels job stopped for some configs that the repeat has not labelled: the scores
file is partial (they are pending), and the repeat is written next to it."""
PENDING_REPEAT, PENDING_STOPPED_TWICE = "repeat", "stopped_twice"
"""Why a config is pending in a partial scores file (``pending_reason``): its labels job stopped for memory, time or
the file system and the repeat has not labelled it yet; or it stopped twice and compare was asked to leave it pending
instead of counting it as not running (``--stopped-twice-pending``, beyond plan §9)."""
REPEAT_FACTOR = 4
"""The repeat gets four times the labels job's memory and time (plan §9)."""
JOBS = REPO_ROOT / "scripts" / "downstream" / "c2b2" / "jobs"
LABELS_JOB, COMPARE_JOB = JOBS / "fullscore_labels.sbatch", JOBS / "fullscore_compare.sbatch"

REQUIRED = ("audited", "hidden_runs", "hidden_pass", "pre_audit_hidden_runs", "pre_audit_hidden_pass")
"""The row fields apply needs: the hidden patients' result of the final and the pre-audit config apart from the demo's
(Score fields since Dec 4; rescore a batch scored before)."""
DEMO_FIELDS = ("correct", "status", "runs", "jaccard", "pre_audit_status", "pre_audit_correct", "repaired",
               "regressed")
"""The row fields apply gives a full-data value; each keeps its demo-based value as ``demo_<field>``."""
COMPARED = ("equal", "n_only_reference", "n_only_config", "n_label_differs", "jaccard_rows", "jaccard_keys",
            "label_agreement")
STATUSES = ("correct", "runs_but_wrong", "failed")
REFERENCE_FIELDS = ("reference", "runs", *SIZES, "splits", "one_label", "digest", *COMPARED, "equal_s1",
                    "comparison_withheld", "equal_alternatives", "equal_alternatives_s1")
CONFIG_FIELDS = ("reference", "runs", "digest", *COMPARED, "equal_s1", "comparison_withheld", "equal_alternatives",
                 "equal_alternatives_s1")
"""What the scores file writes of an entry that ran (``written_entry``): a task's reference its sizes and its
comparison with itself; any other config no size, and its comparison unless it is withheld. Neither writes a count,
an index or a digest under S1: equal_s1 and equal_alternatives_s1 only."""
NOT_RUN_FIELDS = ("reference", "runs", "error_type")
PENDING_FIELDS = ("reference", "runs", "pending", "pending_reason")
"""What the scores file writes of a pending config (``runs`` null): never equal, never a count."""
ALTERNATIVE_FIELDS = ("sha", "runs", "error_type", "pending", "equal", "equal_s1")
"""What the scores file writes of a task's alternative (``withhold``): no size, as for any config that is not the
task's reference."""
WITHHELD = ("A count from 1 to 9 is written as \"1-9\", and nothing that would give one back or narrow it is written. "
            "A config that is not its task's reference (a system's config, an alternative, a second reference) "
            "writes no size: whether it ran, a digest of its rows keyed with the task, whether its rows equal the "
            "reference's (equal, equal_s1) and the alternatives' (equal_alternatives, equal_alternatives_s1), and its "
            "comparison with the reference (n_only_reference, n_only_config, n_label_differs, jaccard_rows, "
            "jaccard_keys, label_agreement). The comparison is null, with comparison_withheld true, when a cell of it "
            "(the rows both have with the same label, with another label, or only one has; the keys the same way) or "
            "a count of the config (rows, subjects, positives, negatives, in all or in a split) is from 1 to 9, and "
            "then also wherever the same config, or in the same task a config with the same rows, is not the "
            "reference; a config whose rows equal the reference's writes its comparison (0, 0, 0 and 1.0). "
            "References write their sizes: when a per-split count is from 1 to 9, the tuning and held_out counts are "
            "null, and a total whose train count is 10 or more and whose part outside train is from 1 to 9 is the "
            "range of its values (e.g. \"2001-2009\"). Under S1 nothing is counted for any entry: no rows S1 leaves "
            "out, no count, no index; of the spans, their number, with the hospital and ICU kinds null when one has "
            "1 to 9.")
"""What the scores file says, under ``withheld``, about the numbers it withholds (``withhold``)."""


class FullScoreError(Exception):
    """A step cannot run as asked. The message gives counts, folders and config shas only: never a row of data,
    and never a task name, so it can be shown for any batch."""


class RepeatNeeded(FullScoreError):
    """compare found configs whose labels job stopped for memory, time or the file system and that the repeat has
    not labelled: a failure of the job, not of the config (plan §9). They are pending: ``compare`` writes the scores
    of every other config as a partial scores file, and the labels job is repeated once for them with four times the
    memory and time, then compare runs with --attempt 2. ``configs``: their shas, sorted; ``needed``: every config
    the export names; ``raw``: the raw result with them pending (``score_configs``); ``attempt``: compare's;
    ``commands``, ``path`` and ``scores``: the repeat and the partial scores file, once ``compare`` has written
    them."""

    def __init__(self, configs: Iterable[str], needed: Iterable[str], raw: dict | None = None, attempt: int = 1):
        self.configs, self.needed, self.raw, self.attempt = sorted(configs), sorted(needed), raw, attempt
        self.commands: list[str] = []
        self.path: Path | None = None
        self.scores: Path | None = None
        since = "" if attempt == 1 else " and no labels call of --attempt 2 or more has labelled them (the repeat)"
        super().__init__(f"the labels of {len(self.configs)} of the {len(self.needed)} configs stopped for memory, "
                         f"time or the file system{since}: a failure of the job, not of the configs (analysis plan "
                         "§9); they are pending. Repeat the labels job once for them with four times the memory and "
                         "time, then run compare --attempt 2")


# ---------------------------------------------------------------------------
# Pieces
# ---------------------------------------------------------------------------

def config_sha(text: str) -> str:
    """The name of a config: the SHA-256 of its text (UTF-8)."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def small(n: int | None) -> int | str | None:
    """A count as the scores file writes it: from 1 to 9 as the string "1-9", else exactly."""
    if n is None:
        return None
    return SMALL if 1 <= n <= 9 else n


def band(lo: int, hi: int) -> str:
    """A count known only to lie from ``lo`` to ``hi``, as the scores file writes it: "1-9" (SMALL) for a small
    count, "2001-2009" for a total that ``withhold_splits`` writes as a range."""
    return f"{lo}-{hi}"


def _is_small(n) -> bool:
    return isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= 9


def withhold_splits(entry: dict) -> dict:
    """A config entry (exact counts) whose per-split counts cannot give a count from 1 to 9 back by addition
    (plan §3: every count from 1 to 9 leaves the cluster as "1-9"). A copy: the raw entry is not changed.

    The counts of the three splits add up to the total, so one banded cell next to exact ones would be their
    difference, and an exact total next to an exact train count would give the rows of tuning and held_out
    together. When any per-split count of the config (rows, subjects or positives) is from 1 to 9:

    - the tuning and held_out counts of all three sizes are withheld (None), whatever their values, so that a
      withheld cell does not tell whether it was the small one; all three sizes together, because one size bounds
      another split by split (positives and subjects never exceed rows);
    - the train counts stay, banded as usual (plan §13 picks the downstream task by its reference's positives in
      train);
    - a total stays exact, unless its train count is exact and the rest (tuning and held_out) is from 1 to 9: then
      it is written as the range of its values, train + 1 to train + 9 (``band``).

    An exact total minus an exact train count is then 0 or at least 10, and every split pair that sums to it is
    possible, so neither the small cell nor any sum of cells can be told (tests/eval/test_fullscore_withheld.py
    checks every case of up to 45 rows, as an attacker who knows this rule). Inequalities between sizes (positives
    and subjects never exceed rows) can still narrow a band in contrived cases. Only a task's reference writes its
    sizes (``written_entry``)."""
    splits = entry.get("splits")
    if not splits or not any(_is_small(v) for counts in splits.values() for v in counts.values()):
        return entry
    out = {**entry, "splits": {sp: dict(c) if sp == KEPT_SPLIT else {f: None for f in c} for sp, c in splits.items()}}
    for f in SIZES:
        kept = (splits.get(KEPT_SPLIT) or {}).get(f, 0)
        rest = entry[f] - kept
        if not _is_small(kept) and 1 <= rest <= 9 and entry[f] >= 10:
            out[f] = band(kept + 1, kept + 9)
    return out


def withhold_span_kinds(s1: dict) -> dict:
    """The S1 span counts with neither kind written (None) when a kind has 1 to 9 spans: the two kinds add up to the
    number of spans, which stays (plan §3). A copy."""
    if not any(_is_small(s1.get(k)) for k in SPAN_KINDS):
        return s1
    return {**s1, **{k: None for k in SPAN_KINDS}}


def comparison_cells(c) -> dict[str, int]:
    """The cells of a comparison (``CELLS``) from ``row_diff``'s counts. Raw: the scores file never writes them."""
    return {"common": c["common"], "only_reference": c["only_reference"], "only_config": c["only_config"],
            "label_differs": c["label_differs"], "keys_agree": c["keys_agree"],
            "keys_disagree": c["keys_shared"] - c["keys_agree"],
            "keys_only_reference": c["keys_reference"] - c["keys_shared"],
            "keys_only_config": c["keys_config"] - c["keys_shared"]}


def config_counts(entry: dict) -> list[int]:
    """A config's own counts in a raw entry: its rows, subjects, positives and negatives, in all and in each split.
    The scores file writes none of them for a config that is not its task's reference; ``comparison_small`` reads
    them."""
    parts = [entry, *(entry.get("splits") or {}).values()]
    return [n for p in parts for n in (p["n_rows"], p["n_subjects"], p["n_positive"], p["n_rows"] - p["n_positive"])]


def comparison_small(entry: dict) -> bool:
    """Whether the raw entry of a config that is not its task's reference has a count from 1 to 9 that its written
    comparison would give back or narrow (review G1, finding 0): a cell of its comparison with the reference
    (``CELLS``), or one of its own counts (``config_counts``). False for a reference, a config that did not run, and
    one with no comparison (its reference did not run).

    Why each. The reference's rows (written) are the rows both have plus those only the reference has plus the label
    changes, and the config's rows are the rows both have plus those only it has plus the label changes; so with the
    comparison's counts written, the reference's rows give the rows both have and the config's rows exactly, and a
    floor3 index beside them narrows any cell of its ratio, the keys included. Once those are 0 or at least 10, the
    config's rows are known exactly, so its positives would tell its negatives, and the reference's positives minus
    the rows only it has and the label changes are positives the config keeps: its own counts are cells of the rule
    too. With every cell and every such count 0 or at least 10, each sum of them is, and nothing written is from 1
    to 9; when one is from 1 to 9, the comparison is withheld whole, so the only thing written is that one is."""
    if entry.get("reference") or not entry.get("runs") or not entry.get("cells"):
        return False
    return any(_is_small(n) for n in (*(entry["cells"][c] for c in CELLS), *config_counts(entry)))


def _links(task: str, sha: str, entry: dict) -> list[tuple]:
    """What ties the entry of a config that is not its task's reference to others: its text (a config gives the
    same rows in every task) and, within its task, its rows (equal digests; ``equal_alternatives`` says the same)."""
    return [("config", sha), ("rows", task, entry.get("digest"))]


def linked_withheld(tasks: dict) -> set[tuple[str, str]]:
    """The (task, sha) of every entry whose comparison the scores file withholds (review G1, finding 0).

    The entries of configs that are not their task's reference are linked when they hold the same config, or the
    same rows in one task (``_links``), and so on. A written comparison gives the config's rows (the reference's rows
    minus those only it has plus those only the config has), and these narrow the counts of every linked entry: in
    another task, the rows only the config has minus those only that reference has are then known. So every entry
    linked to one with a count from 1 to 9 (``comparison_small``) is withheld, unless its rows equal its
    reference's: then its comparison (0, 0, 0 and 1.0) tells nothing that its equal flag does not."""
    parent: dict = {}

    def root(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    entries = {(t, s): e for t, task in tasks.items() for s, e in task["configs"].items()
               if not e.get("reference") and e.get("runs")}
    for (t, s), e in entries.items():
        for link in _links(t, s, e):
            parent[root(("entry", t, s))] = root(link)
    small = {root(("entry", *n)) for n, e in entries.items() if comparison_small(e)}
    return {n for n, e in entries.items() if root(("entry", *n)) in small and e.get("equal") is False}


def written_entry(entry: dict, withheld: bool = False) -> dict:
    """One raw entry as the scores file writes it, before ``publish``. A config that did not run: its error kind. A
    task's reference: its sizes (``withhold_splits``) and its comparison with itself. Any other config: no size, and
    its comparison, null when ``withheld`` (``linked_withheld``). ``comparison_withheld`` says which; it is None
    when there is no comparison (the reference did not run). Under S1, equal_s1 and equal_alternatives_s1 only. A
    copy: the raw entry is not changed."""
    if entry.get("pending"):
        return {f: entry[f] for f in PENDING_FIELDS if f in entry}
    if not entry.get("runs"):
        return {f: entry[f] for f in NOT_RUN_FIELDS if f in entry}
    reference = bool(entry.get("reference"))
    flag = None if entry.get("equal") is None else withheld
    out = {f: flag if f == "comparison_withheld" else entry[f]
           for f in (REFERENCE_FIELDS if reference else CONFIG_FIELDS) if f in entry or f == "comparison_withheld"}
    if withheld:
        out.update({f: None for f in COMPARED if f != "equal"})
    return withhold_splits(out) if reference else out


def withhold(tasks: dict) -> dict:
    """The raw tasks as the scores file writes them, before ``publish``: every entry by ``written_entry``, with the
    comparisons that ``linked_withheld`` names withheld, and each alternative by ``ALTERNATIVE_FIELDS``. A copy: the
    raw result keeps its exact counts."""
    hidden = linked_withheld(tasks)
    out = {}
    for t, task in tasks.items():
        out[t] = {**task, "configs": {s: written_entry(e, (t, s) in hidden) for s, e in task["configs"].items()}}
        if "alternatives" in task:
            out[t]["alternatives"] = {k: {f: a[f] for f in ALTERNATIVE_FIELDS if f in a}
                                      for k, a in task["alternatives"].items()}
    return out


def floor3(num: int, den: int) -> float:
    """``num / den`` rounded down to three decimals, computed in whole numbers so that no float error moves it.

    The overlap indices (``jaccard_rows``, ``jaccard_keys``, ``label_agreement`` and their ``_s1`` forms) leave the
    cluster this way. Why: small counts are banded ("1-9"), and an exact index next to an exact row count would give
    the small count back (with 5,000 rows, 0.9992 says that 4 rows differ). Rounded down, never to nearest, so that
    an index is 1.0 only when the two sets are equal.

    What three decimals do not hide: one step of 0.001 spans about n / 2,000 rows of a union of n rows, so below
    about 20,000 rows the index, with the two exact row counts, narrows a small count and below about 2,000 rows can
    give it exactly; on larger sets a step that ends inside the band still tells on which side the count lies (the
    same holds with one exact count beside the small one, finding A-1). So a comparison with a count from 1 to 9
    writes no index at all (``comparison_small``)."""
    return (num * 1000 // den) / 1000


def error_type(e: BaseException) -> str:
    """The kind of a failure, never its message (a message can quote data values): the exception's class, and for
    ACES's own error (``AcesError`` wraps what ACES raised) the wrapped class too, e.g. ``AcesError(KeyError)``."""
    name = type(e).__name__
    if isinstance(e, AcesError):
        inner = type(e.__cause__).__name__ if e.__cause__ is not None else None
        if inner is None:                     # the runner's own errors start with a type name: "ConfigError: ..."
            m = re.match(r"([A-Za-z_][A-Za-z0-9_]*):", str(e))
            inner = m[1] if m else None
        if inner:
            return f"{name}({inner})"
    return name


def infrastructure_kind(kind: str) -> bool:
    """True when a recorded error kind (``error_type``) names a failure of the job by its name: a built-in
    MemoryError or OSError or one of their built-in subclasses, bare or inside ACES's error (``AcesError(...)``). Used
    for error marks written before the labels step recorded ``infrastructure`` itself, and for the runner's own
    errors, which carry the kind in their message only."""
    m = re.fullmatch(r"([A-Za-z_]\w*)(?:\(([A-Za-z_]\w*)\))?", kind or "")
    return bool(m) and any(n in _INFRASTRUCTURE_NAMES for n in m.groups() if n)


def infrastructure_error(e: BaseException) -> bool:
    """True when a failure on the full data is the job's, not the config's (plan §9, "Scoring on the full data"): the
    exception, or one it was raised from (``raise ... from``: ``AcesError`` wraps what ACES raised), is a MemoryError
    or an OSError, subclasses included (numpy's and pyarrow's memory errors, TimeoutError, a full disk). Such a
    config is labelled again once with four times the memory and time; any other error means the config does not
    run. Decided where the exception is caught, because a subclass is known only from the exception itself."""
    seen, x = set(), e
    while x is not None and id(x) not in seen:
        if isinstance(x, INFRASTRUCTURE):
            return True
        seen.add(id(x))
        x = x.__cause__
    return infrastructure_kind(error_type(e))


def stopped_for_job(mark: dict) -> bool:
    """Whether a config's error mark (``WORK/errors/<sha>.json``) records a failure of the job only: every shard
    that failed failed for memory, time or the file system. An older mark, without ``infrastructure``, is read from
    its kind."""
    if "infrastructure" in mark:
        return bool(mark["infrastructure"])
    return infrastructure_kind(mark.get("error_type", ""))


def labels_stopped(store: str | Path, sha: str, shards: list[tuple[str, str, Path]]) -> bool:
    """Whether a config's labels stopped for the job: a shard has no rows, and the config has no error mark (its
    array task was killed) or one that records a failure of the job only (``stopped_for_job``). ``store``: the
    folder of the label version (``label_store``)."""
    if all(rows_file(Path(store), sha, sp, sh).is_file() for sp, sh, _ in shards):
        return False
    mark = Path(store) / ERROR_MARKS / f"{sha}.json"
    return not mark.is_file() or stopped_for_job(json.loads(mark.read_text()))


def code_commit() -> str:
    """The commit of the code that runs: git's short sha (``-dirty`` with uncommitted changes); on the cluster, where
    ``sync_code.sh`` copies the tree to ``code/<sha>`` without git, the folder's name."""
    try:
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=REPO_ROOT, capture_output=True, text=True,
                             timeout=10)
        if top.returncode == 0 and Path(top.stdout.strip()).resolve() == REPO_ROOT.resolve():
            sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO_ROOT, capture_output=True,
                                 text=True, timeout=10).stdout.strip()
            dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=REPO_ROOT,
                                   capture_output=True, text=True, timeout=10).stdout.strip()
            if sha:
                return sha + ("-dirty" if dirty else "")
    except Exception:
        pass
    name = REPO_ROOT.resolve().name
    return name if re.fullmatch(r"[0-9a-f]{7,40}", name) else "unknown"


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _n(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def _has_config(text: str | None) -> bool:
    return bool(text and text.strip())


def _write_text(path: Path, text: str) -> None:
    """Write a file atomically: a reader sees the old file or the new one, never half of one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


def _write_json(path: Path, obj) -> None:
    """Write JSON atomically (``_write_text``)."""
    _write_text(path, json.dumps(obj, indent=1) + "\n")


def move_aside(path: str | Path) -> Path | None:
    """Rename a file to ``<name>.before-<time><suffix>`` (``-2``, ``-3``, ... when that name is taken), so that a later
    step never finds it where its own output goes and nothing is written over; None when there is no file."""
    path = Path(path)
    if not path.is_file():
        return None
    stem, suffix = (path.name[:-len(path.suffix)], path.suffix) if path.suffix else (path.name, "")
    base = f"{stem}.before-{datetime.now().strftime('%Y%m%dT%H%M%S')}"
    target, n = path.with_name(base + suffix), 1
    while target.exists():
        n += 1
        target = path.with_name(f"{base}-{n}{suffix}")
    os.rename(path, target)
    return target


def _outside_repository(work: str | Path) -> Path:
    """The work folder, which holds patient-level rows: refused inside the repository."""
    work = Path(work).resolve()
    if REPO_ROOT.resolve() in (work, *work.parents):
        raise FullScoreError("the work folder must be outside the repository: its row files are patient-level")
    return work


def sorted_shards(meds_root: str | Path) -> list[tuple[str, str, Path]]:
    """(split, shard, path) of every shard of a MEDS dataset, sorted by split and shard name."""
    return sorted(data_shards(meds_root), key=lambda s: (s[0], s[1]))


def rows_file(store: Path, sha: str, split: str, shard: str) -> Path:
    """Where the labels step keeps a config's rows of one shard, in the folder of the label version (``label_store``)."""
    return Path(store) / ROWS / sha / split / f"{shard}.parquet"


# ---------------------------------------------------------------------------
# Label versions (review G1, finding 1): rows are reused only by the code and the data that labelled them
# ---------------------------------------------------------------------------

def _source(obj) -> str:
    """The source of a function (its module and name when the source cannot be read)."""
    try:
        return inspect.getsource(obj)
    except (OSError, TypeError):
        return f"{getattr(obj, '__module__', '')}.{getattr(obj, '__qualname__', type(obj).__qualname__)}"


def _sha256(data: str | bytes) -> str:
    return hashlib.sha256(data.encode("utf-8") if isinstance(data, str) else data).hexdigest()


def label_packages() -> dict[str, str | None]:
    """The installed version of ACES (es-aces), of each of its requirements (an extra's left out) and of the other
    ``LABEL_PACKAGES``; None for one that is not installed."""
    names = set(LABEL_PACKAGES)
    try:
        for req in importlib.metadata.requires("es-aces") or []:
            spec, _, marker = req.partition(";")
            m = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", spec)
            if m and "extra" not in marker:
                names.add(m[1])
    except importlib.metadata.PackageNotFoundError:
        pass
    out = {}
    for name in sorted(names, key=str.lower):
        try:
            out[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            out[name] = None
    return out


def label_fingerprint(meds_root: str | Path) -> dict:
    """What labels the rows, part by part: the code that turns a config and a shard into rows (``_rows_job``,
    ``_run_aces``, ``_as_labels`` and ``LABEL_SCHEMA``, as sha256 of their source, and all of
    ``tools/aces_runner.py``), the versions of ACES and the packages it computes with (``label_packages``) and of
    Python, and the dataset build (sha256 of ``metadata/dataset.json`` and of every shard's split, name and size).
    The ``run`` that tests give ``make_rows`` in place of ACES is not part of it: the command line always runs
    ``_run_aces``."""
    meds_root = Path(meds_root)
    meta = meds_root / "metadata" / "dataset.json"
    shards = sorted_shards(meds_root)
    return {
        "code": {"fullscore._rows_job": _sha256(_source(_rows_job)),
                 "downstream._run_aces": _sha256(_source(_run_aces)),
                 "downstream._as_labels": _sha256(_source(_as_labels)),
                 "downstream.LABEL_SCHEMA": _sha256(repr(LABEL_SCHEMA)),
                 "tools/aces_runner.py": _sha256(Path(aces_runner.__file__).read_bytes())},
        "packages": label_packages(),
        "python": f"{sys.version_info[0]}.{sys.version_info[1]}",
        "dataset": {"metadata": _sha256(meta.read_bytes()) if meta.is_file() else None, "n_shards": len(shards),
                    "shards": _sha256(json.dumps([[sp, sh, fp.stat().st_size] for sp, sh, fp in shards]))},
    }


def label_version(fingerprint: dict) -> str:
    """The name of a label version: the first 16 hex digits of the sha256 of its fingerprint."""
    return _sha256(json.dumps(fingerprint, sort_keys=True))[:16]


def label_store(work: str | Path, meds_root: str | Path, *, create: bool = False) -> Path:
    """``WORK/labels/<label version>``: the folder of the rows, error marks and attempts that the current labelling
    code, packages and dataset build give (``label_fingerprint``). A change of any of them names another folder, so
    the labels step labels every config again and compare reads none of the older rows (review G1, finding 1).
    ``create`` writes the folder's ``version.json`` (the version, when it was made, and the fingerprint) when it has
    none."""
    fp = label_fingerprint(meds_root)
    store = Path(work) / LABELS / label_version(fp)
    if create and not (store / VERSION).is_file():
        _write_json(store / VERSION, {"version": store.name, "created": _now(), **fp})
    return store


def label_stamp(store: Path) -> dict:
    """What the scores file records about the rows it read: their label version, and the packages and Python of its
    fingerprint."""
    try:
        meta = json.loads((Path(store) / VERSION).read_text())
    except (OSError, ValueError):
        meta = {}
    return {"version": Path(store).name, "packages": meta.get("packages"), "python": meta.get("python"),
            "created": meta.get("created")}


def other_label_folders(work: str | Path, store: Path) -> list[str]:
    """What the labels step does not read in ``work``: the folders of other label versions, and the rows, error
    marks and attempts of the layout from before label versions (``WORK/rows``, ``errors``, ``attempts``)."""
    work = Path(work)
    versions = sorted(p.name for p in (work / LABELS).iterdir() if p.is_dir() and p != store) \
        if (work / LABELS).is_dir() else []
    old = [n for n in (ROWS, ERROR_MARKS, ATTEMPTS, ERRORS) if (work / n).exists()]
    return [f"{LABELS}/{v}" for v in versions] + old


# ---------------------------------------------------------------------------
# Export (development Mac, no data)
# ---------------------------------------------------------------------------

def must_ask_keys(folder: Path) -> list[str] | None:
    """The must-ask keys of a task folder, read from ``must_ask.yaml`` as ``check_task`` reads it; None when the file
    is missing or cannot be read (``check_task`` names the problem)."""
    try:
        text = (Path(folder) / "must_ask.yaml").read_text(encoding="utf-8")
        items = TypeAdapter(list[MustAskItem]).validate_python(yaml.safe_load(text) or [])
    except Exception:
        return None
    return [m.key for m in items]


def alternative_files(folder: Path, keys: Iterable[str]) -> tuple[dict[str, Path], list[str]]:
    """``alternatives/<K>.yaml`` by K for each must-ask key K in ``keys`` that has one, and the names of the folder's
    other entries, sorted. A hidden entry is neither (a dotfile, such as the ``._<K>.yaml`` macOS writes next to a
    file copied to another file system); an entry not named <must-ask key>.yaml is no alternative: ``check_task``
    warns about it and never checks it (docs/task_authoring.md)."""
    alts, keys = Path(folder) / "alternatives", set(keys)
    if not alts.is_dir():
        return {}, []
    taken, other = {}, []
    for p in sorted(alts.iterdir()):
        if p.name.startswith("."):
            continue
        if p.suffix == ".yaml" and p.stem in keys and p.is_file():
            taken[p.stem] = p
        else:
            other.append(p.name)
    return taken, other


def alternative_texts(folder: Path, keys: Iterable[str] | None = None) -> dict[str, str]:
    """A task's alternatives: ``alternatives/<K>.yaml`` by its key K, for each must-ask key K (``keys``, else the
    folder's ``must_ask.yaml``) that has one, sorted; none without the folder. Each is ``reference.yaml`` with one
    must-ask decision answered the other way (docs/task_authoring.md). Other files are no alternatives
    (``alternative_files``)."""
    if keys is None:
        keys = must_ask_keys(folder)
        if keys is None:
            raise FullScoreError("1 task folder whose must_ask.yaml is missing or cannot be read: run python -m "
                                 "clinforma.eval.check_task on it")
    return {k: p.read_text(encoding="utf-8") for k, p in alternative_files(folder, keys)[0].items()}


def _must_ask(folders: Iterable[Path]) -> dict[Path, list[str]]:
    """The must-ask keys of every task folder; FullScoreError (a count, no task named) when one cannot be read."""
    keys = {f: must_ask_keys(f) for f in folders}
    bad = sum(k is None for k in keys.values())
    if bad:
        raise FullScoreError(f"{_n(bad, 'task folder')} whose must_ask.yaml is missing or cannot be read: run "
                             "python -m clinforma.eval.check_task on it, as on every task folder")
    return keys


def _collect(rows: list[dict], root: Path | None) -> tuple[list[dict], dict[str, dict], dict[str, str]]:
    """Per run its configs' shas, per task its reference's and its alternatives', and every text by sha. Raises
    FullScoreError when a run has no saved state or a task folder no reference."""
    lost = sum(saved_state(r.get("run_id")) is None for r in rows)
    if lost:
        raise FullScoreError(f"{_n(lost, 'row')} without a saved run under {runs_dir()}: its configs are unknown")
    folders: dict[str, set[Path]] = {}
    for r in rows:
        folders.setdefault(r["task_id"], set()).add(task_dir(r, root))
    if any(len(f) > 1 for f in folders.values()):
        raise FullScoreError(f"{sum(len(f) > 1 for f in folders.values())} task id(s) name more than one task folder")
    missing = sum(not (next(iter(f)) / "reference.yaml").is_file() for f in folders.values())
    if missing:
        raise FullScoreError(f"{_n(missing, 'task folder')} without a reference.yaml (or not found)")
    keys = _must_ask(next(iter(f)) for f in folders.values())
    texts: dict[str, str] = {}
    tasks: dict[str, dict] = {}
    for task_id in sorted(folders):
        folder = next(iter(folders[task_id]))
        ref = (folder / "reference.yaml").read_text(encoding="utf-8")
        alts = alternative_texts(folder, keys[folder])
        texts.update({config_sha(t): t for t in (ref, *alts.values())})
        tasks[task_id] = {"folder": _shown(folder), "reference": config_sha(ref),
                          "alternatives": {k: config_sha(t) for k, t in alts.items()},
                          "alternatives_other": alternative_files(folder, keys[folder])[1]}
    runs = []
    for r in rows:
        state = RunState.load(saved_state(r["run_id"]))
        final = state.final_config if _has_config(state.final_config) else None
        audited = was_audited(state)
        first = first_audited_config(state) if audited else None
        pre = first if _has_config(first) else None
        for text in (final, pre):
            if text is not None:
                texts[config_sha(text)] = text
        label, task_id, run_index = cell(r)
        runs.append({"label": label, "system": r["system"], "task_id": task_id, "run_index": run_index,
                     "run_id": r["run_id"], "audited": audited, "final": final and config_sha(final),
                     "pre_audit": pre and config_sha(pre)})
    return runs, tasks, texts


def write_export(out: str | Path, manifest: dict, configs: dict[str, str]) -> Path:
    """Write ``configs/<sha>.yaml`` for every text and ``manifest.json``."""
    out = Path(out)
    (out / CONFIGS).mkdir(parents=True, exist_ok=True)
    for sha, text in sorted(configs.items()):
        if config_sha(text) != sha:
            raise FullScoreError(f"config {sha[:12]}: its text does not match its name")
        (out / CONFIGS / f"{sha}.yaml").write_text(text, encoding="utf-8")
    (out / MANIFEST).write_text(json.dumps(manifest, indent=1) + "\n")
    return out


def _batch_heldout(rows: list[dict], batch: Path, out: Path | None = None, root: Path | None = None) -> bool:
    return counts_only(rows, batch, out or batch, root) or bool((rescore_info(batch) or {}).get("heldout"))


LATER_RUNS_OPTION = "--later-runs"
"""The option of export and apply that takes run index 1 and 2 of a held-out batch before the lock: beyond plan §2
(decided Dec 4: a process rule warns and stamps instead of refusing)."""
LATER_RUNS_EXPORT_NOTE = ("the export holds the configs of run index 1 and 2 of a held-out batch before its "
                          "confirmatory data were locked (export --later-runs): analysis plan §2 scores them on the "
                          "full data only after the lock")


def export_limit(batch: Path, rows: list[dict], heldout: bool, runs: int | None,
                 later_runs: bool = False) -> tuple[int | None, str | None]:
    """(the run indices the export keeps: those below the limit, None for all; where the limit comes from), by the
    rule ``rescore`` keeps them by (``rescore.run_limit``; plan §2, ROADMAP W9): once ``lock.json`` gives R, the run
    indices below R (``runs`` may ask for fewer, not more). Before the lock no full-data scoring of run index 1 or 2
    of a held-out batch is made: for such a batch that holds them (a score row or an attempt), run index 0 alone by
    default (``runs`` None or 1; ``LIMIT_BEFORE_LOCK``), and ``runs`` of 2 or more is refused with a hint, unless
    ``later_runs`` (beyond the plan: the run indices below ``runs``, all when None; ``LIMIT_LATER_RUNS``, and the
    export records ``LATER_RUNS_EXPORT_NOTE`` under ``beyond_plan``). Raises FullScoreError."""
    if runs is not None and runs < 1:
        raise FullScoreError(f"--runs {runs}: give 1 or more (the run indices below it are kept)")
    if heldout and data_lock.lock_r(batch) is None and data_lock.later_runs(batch, rows):
        if later_runs:
            return runs, LIMIT_LATER_RUNS
        if runs is None or runs == 1:
            return 1, LIMIT_BEFORE_LOCK
        raise FullScoreError(data_lock.lock_first(batch) + f" Until then an export keeps run index 0 alone (the "
                             f"default, or --runs 1); {LATER_RUNS_OPTION} exports run index 1 and 2 too, beyond "
                             "analysis plan §2: allowed with a warning, and the scores file records it.")
    try:
        limit, rule = rescore_run_limit(batch, rows, heldout, runs, step="an export")
    except RescoreError as e:
        raise FullScoreError(str(e)) from None
    return limit, rule


def export(batch: str | Path, out: str | Path, run_limit: int | None = None, *, later_runs: bool = False) -> dict:
    """Write the configs of a batch's runs (run indices below the limit) and the references of its tasks into the
    new folder ``out``; return the manifest. The limit is ``export_limit``'s: ``run_limit``, checked against the
    lock of the confirmatory data, or R once the batch is locked; before the lock run index 0 alone of a held-out
    batch, unless ``later_runs`` (beyond the plan: the manifest lists it under ``beyond_plan``). A run whose attempt
    ended after the time of the lock or was made after it, and a row scored after it, are left out
    (``lock.without_after_lock``: outside the confirmatory data)."""
    batch, out = Path(batch), Path(out)
    rows = load_rows(batch)
    if not rows:
        raise FullScoreError(f"no score rows in {batch}")
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise FullScoreError(f"--out {out} exists and is not empty; give a new folder")
    root, _ = scored_against(batch)
    heldout = _batch_heldout(rows, batch, out, root)
    run_limit, limit_rule = export_limit(batch, rows, heldout, run_limit, later_runs)
    if run_limit is not None:
        rows = [r for r in rows if r.get("run_index", 0) < run_limit]
    rows = data_lock.without_after_lock(batch, rows)       # from after the lock: not confirmatory data
    runs, tasks, texts = _collect(rows, root)
    manifest = {
        "format": FORMAT,
        "batch": batch.name,
        "batch_path": _shown(batch),
        "git_commit": code_commit(),
        "exported_at": _now(),
        "heldout": heldout,
        "run_limit": run_limit,
        "run_limit_rule": limit_rule,
        BEYOND_PLAN: [LATER_RUNS_EXPORT_NOTE] if limit_rule == LIMIT_LATER_RUNS else [],
        "task_root": _shown(root) if root is not None else None,
        "tasks": tasks,
        "runs": runs,
    }
    write_export(out, manifest, texts)
    return manifest


def task_folders(root: str | Path) -> list[Path]:
    """The task folders of a task root, sorted: every folder in it that holds ``request.md``. This is the rule of the
    batch runner (``experiments/evaluate.py``, ``task_dirs``), so both read the same tasks from one root."""
    root = Path(root)
    if not root.is_dir():
        return []
    return sorted(p for p in root.iterdir() if p.is_dir() and (p / "request.md").exists())


def task_root_heldout(root: str | Path) -> bool:
    """True when a task root holds held-out tasks: a part of its path is named heldout (as ``rows.is_heldout`` reads a
    task set), before or after symlinks are resolved."""
    path = Path(root).absolute()
    return "heldout" in path.parts or is_heldout([{"task_set": str(path)}])


def export_references(task_root: str | Path, out: str | Path) -> dict:
    """References-only mode (ROADMAP W5; plan §11, task checks; plan §13, downstream experiment): every task folder of
    ``task_root`` gives its ``reference.yaml``, its ``reference_g.yaml`` (the second reference, when present) and its
    alternatives; no batch. The manifest has no runs and records whether the root holds held-out tasks. ``labels``
    and ``compare`` work on it as on a batch's export.

    The export of a held-out root holds the held-out configs and names the tasks, so it is refused inside the
    repository: it goes to the cluster and is never committed."""
    root, out = Path(task_root), Path(out)
    folders = task_folders(root)
    if not folders:
        raise FullScoreError(f"no task folder (a folder with request.md) in {root}")
    heldout = task_root_heldout(root)
    if heldout and REPO_ROOT.resolve() in (out.resolve(), *out.resolve().parents):
        raise FullScoreError("the export of a held-out task root holds its configs and names its tasks: give an --out "
                             "outside the repository")
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise FullScoreError(f"--out {out} exists and is not empty; give a new folder")
    missing = sum(not (f / "reference.yaml").is_file() for f in folders)
    if missing:
        raise FullScoreError(f"{_n(missing, 'task folder')} without a reference.yaml")
    keys = _must_ask(folders)
    texts: dict[str, str] = {}
    tasks: dict[str, dict] = {}
    for folder in folders:
        ref = (folder / "reference.yaml").read_text(encoding="utf-8")
        g = folder / SECOND_REFERENCE
        second = g.read_text(encoding="utf-8") if g.is_file() else None
        alts = alternative_texts(folder, keys[folder])
        texts.update({config_sha(t): t for t in (ref, *alts.values(), *([second] if second is not None else []))})
        tasks[folder.name] = {"folder": _shown(folder), "reference": config_sha(ref),
                              "second_reference": config_sha(second) if second is not None else None,
                              "alternatives": {k: config_sha(t) for k, t in alts.items()},
                              "alternatives_other": alternative_files(folder, keys[folder])[1]}
    manifest = {
        "format": FORMAT,
        "batch": None,
        "batch_path": None,
        "references_only": True,
        "git_commit": code_commit(),
        "exported_at": _now(),
        "heldout": heldout,
        "run_limit": None,
        "task_root": _shown(root),
        "tasks": tasks,
        "runs": [],
    }
    write_export(out, manifest, texts)
    return manifest


def task_configs(manifest: dict) -> dict[str, list[str]]:
    """Per task, the shas of its configs: the reference's, the second reference's and the alternatives' (when the
    export took them), and every run's final and pre-audit config."""
    out = {t: {v["reference"], *(v.get("alternatives") or {}).values(),
               *([v["second_reference"]] if v.get("second_reference") else [])}
           for t, v in manifest["tasks"].items()}
    for r in manifest["runs"]:
        out.setdefault(r["task_id"], set()).update(s for s in (r["final"], r["pre_audit"]) if s)
    return {t: sorted(s) for t, s in sorted(out.items())}


def print_export(manifest: dict, out: str | Path) -> None:
    """Counts; for development tasks also one line per task."""
    per_task = task_configs(manifest)
    shas = {s for v in per_task.values() for s in v}
    tasks = manifest["tasks"].values()
    parts = [_n(len(tasks), "reference")]
    if manifest.get("references_only"):
        parts.append(_n(sum(bool(v.get("second_reference")) for v in tasks), "second reference"))
    parts.append(_n(sum(len(v.get("alternatives") or {}) for v in tasks), "alternative"))
    if not manifest.get("references_only"):
        parts.append("the runs' configs")
    print(f"exported {_n(len(manifest['tasks']), 'task')}, {_n(len(manifest['runs']), 'run')} and "
          f"{_n(len(shas), 'distinct config')} to {out} ({', '.join(parts[:-1])} and {parts[-1]})")
    if manifest.get("run_limit_rule") == LIMIT_BEFORE_LOCK:
        print(f"note: run index 0 alone: {LIMIT_BEFORE_LOCK}; {LATER_RUNS_OPTION} exports run index 1 and 2 too, "
              "beyond the plan, with a warning, and the scores file records it")
    for note in manifest.get(BEYOND_PLAN) or []:
        print(f"warning: {note}")
    other = {t: v.get("alternatives_other") or [] for t, v in manifest["tasks"].items()}
    n_other = sum(len(v) for v in other.values())
    if n_other:
        print(f"{n_other} other {'file' if n_other == 1 else 'files'} in alternatives/ left out: not named "
              "<must-ask key>.yaml for a key of the task's must_ask.yaml (check_task warns about them)")
    if manifest["heldout"]:
        print(f"note: {fulldata.HELDOUT_EXPORT} (scripts/downstream/README.md, \"Full-data scoring\")")
        return
    for task_id, names in other.items():
        if names:
            print(f"  {task_id}: {', '.join(names)}")
    if manifest.get("references_only"):
        print("\n| Task | Reference | Second reference | Alternatives |\n|---|---|---|---|")
        for task_id, v in manifest["tasks"].items():
            print(f"| {task_id} | {v['reference'][:12]} | {(v.get('second_reference') or 'none')[:12]} | "
                  f"{', '.join(v.get('alternatives') or {}) or 'none'} |")
        return
    print("\n| Task | Reference | Alternatives | Runs | Distinct configs | Final configs with the reference's text |\n"
          "|---|---|---|---|---|---|")
    for task_id, shas_ in per_task.items():
        ref = manifest["tasks"][task_id]["reference"]
        n_alt = len(manifest["tasks"][task_id].get("alternatives") or {})
        runs = [r for r in manifest["runs"] if r["task_id"] == task_id]
        print(f"| {task_id} | {ref[:12]} | {n_alt} | {len(runs)} | {len(shas_)} | "
              f"{sum(r['final'] == ref for r in runs)} |")


# ---------------------------------------------------------------------------
# Labels (cluster)
# ---------------------------------------------------------------------------

def read_export(export_dir: str | Path) -> tuple[dict, dict[str, str]]:
    """The manifest and every config the manifest names, checked against its file name."""
    export_dir = Path(export_dir)
    try:
        manifest = json.loads((export_dir / MANIFEST).read_text())
    except FileNotFoundError:
        raise FullScoreError(f"no {MANIFEST} in {export_dir}: run the export step first") from None
    if manifest.get("format") != FORMAT:
        raise FullScoreError(f"{export_dir / MANIFEST} is not an export of this tool ({FORMAT})")
    needed = {s for v in task_configs(manifest).values() for s in v}
    configs = {}
    for sha in sorted(needed):
        path = export_dir / CONFIGS / f"{sha}.yaml"
        if not path.is_file():
            raise FullScoreError(f"{path} is missing")
        text = path.read_text(encoding="utf-8")
        if config_sha(text) != sha:
            raise FullScoreError(f"{path.name}: its text does not match its name (the SHA-256 of the text)")
        configs[sha] = text
    return manifest, configs


def parse_slice(text: str) -> tuple[int, int]:
    """``I/N`` -> (I, N), with 0 <= I < N."""
    m = re.fullmatch(r"(\d+)/(\d+)", text.strip())
    if not m or not 0 <= int(m[1]) < int(m[2]):
        raise ValueError(f"{text!r}: write I/N with 0 <= I < N")
    return int(m[1]), int(m[2])


def select_configs(shas: Iterable[str], only: list[str] | None = None,
                   part: tuple[int, int] | None = None) -> list[str]:
    """The configs one labels call takes, sorted: those whose sha starts with one of ``only`` (each prefix must name
    exactly one), and of those every N-th from the I-th on (``part`` = (I, N))."""
    shas = sorted(set(shas))
    if only is not None:
        chosen = set()
        for prefix in only:
            hits = [s for s in shas if s.startswith(prefix)]
            if len(hits) != 1:
                raise FullScoreError(f"--only {prefix!r} names {len(hits)} configs of the export; give a sha or a "
                                     "prefix of exactly one")
            chosen.add(hits[0])
        shas = sorted(chosen)
    if part is not None:
        i, n = part
        shas = shas[i::n]
    return shas


def _rows_job(job: tuple) -> tuple[str, str, str, str | None, bool, float]:
    """Label one shard with one config, written atomically. Returns (sha, split, shard, error type or None, whether
    the error is the job's (``infrastructure_error``), seconds): never data, never an error message."""
    sha, config, shard_path, out, run = job
    t0 = time.perf_counter()
    shard_path, out = Path(shard_path), Path(out)
    tmp = out.with_name(f".{out.name}.{os.getpid()}.tmp")
    err, infra = None, False
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        _as_labels(run(config, shard_path)).write_parquet(tmp)
        os.replace(tmp, out)
    except Exception as e:  # a failure on the full data: its kind only
        err, infra = error_type(e), infrastructure_error(e)
        tmp.unlink(missing_ok=True)
    return sha, shard_path.parent.name, shard_path.stem, err, infra, time.perf_counter() - t0


def check_attempt(attempt: int, step: str) -> str | None:
    """None for an ``--attempt`` of 1 or 2 (``MAX_ATTEMPT``): the labels job is repeated once, with four times the
    memory and time, and a config that stops again does not run (plan §9). A higher attempt is a further try beyond
    the plan: allowed, and the warning returned says so (the scores file records it, ``attempt_notes``). Below 1,
    FullScoreError."""
    which = ("1 for the first labels job and 2 for its repeat" if step == "labels"
             else "1 for the first compare and 2 after the repeat of the labels job")
    if attempt < 1:
        raise FullScoreError(f"--attempt is {which} (or more, for a try beyond analysis plan §9), not {attempt}")
    if attempt > MAX_ATTEMPT:
        return (f"--attempt {attempt} goes beyond analysis plan §9, which repeats the labels job once ({which}): "
                f"allowed, and the scores file records it under {BEYOND_PLAN}")
    return None


def attempt_record(store: str | Path, sha: str) -> dict:
    """What the labels calls recorded of a config in the folder of the label version (``label_store``): the highest
    ``attempt`` that labelled it, and ``relabelled`` once ``labels --relabel`` labelled it again after its repeat;
    {} when none is recorded."""
    path = Path(store) / ATTEMPTS / f"{sha}.json"
    return json.loads(path.read_text()) if path.is_file() else {}


def labelled_attempt(store: str | Path, sha: str) -> int:
    """The highest ``--attempt`` of a labels call that labelled the config in the folder of the label version
    (``label_store``; 0: none recorded)."""
    return int(attempt_record(store, sha).get("attempt", 0))


def _record_attempt(store: Path, sha: str, attempt: int, relabelled: bool = False) -> None:
    """Record, before a labels call labels a config, the call's attempt (the highest one stays), and whether the
    call labels it again after its repeat (``--relabel``; it stays recorded): compare --attempt 2 counts a config that
    stopped again as not running only after a labels call of attempt 2 labelled it."""
    record = {"attempt": max(attempt, labelled_attempt(store, sha))}
    if relabelled or attempt_record(store, sha).get("relabelled"):
        record["relabelled"] = True
    _write_json(Path(store) / ATTEMPTS / f"{sha}.json", record)


def attempt_notes(store: str | Path, shas: Iterable[str], attempt: int) -> list[str]:
    """What the scores file records under ``beyond_plan`` about the labels of ``shas`` and compare's own
    ``attempt``: a compare of an attempt above ``MAX_ATTEMPT``, configs that a labels call of such an attempt
    labelled, and configs that ``labels --relabel`` labelled again after their repeat (counts only)."""
    records = {s: attempt_record(store, s) for s in shas}
    notes = []
    if attempt > MAX_ATTEMPT:
        notes.append(f"compare ran with --attempt {attempt}: analysis plan §9 repeats the labels job once "
                     f"(--attempt {MAX_ATTEMPT})")
    further = [int(r["attempt"]) for r in records.values() if int(r.get("attempt", 0)) > MAX_ATTEMPT]
    if further:
        notes.append(f"the labels of {_n(len(further), 'config')} come from a labels call with --attempt "
                     f"{MAX_ATTEMPT + 1} or more ({max(further)} at most): analysis plan §9 repeats the labels job "
                     "once")
    again = sum(bool(r.get("relabelled")) for r in records.values())
    if again:
        notes.append(f"{_n(again, 'config')} labelled again with labels --relabel after the repeat: analysis plan §9 "
                     "repeats the labels job once")
    return notes


def collect_errors(store: str | Path) -> dict[str, dict]:
    """The error of every config that did not run on every shard, by sha; also written to ``errors.json`` in the
    folder of the label version (``label_store``).

    Each labels call writes or removes the error of the configs it ran in ``errors/<sha>.json`` there, so array
    tasks never write one file at once; this gathers them."""
    marks = Path(store) / ERROR_MARKS
    errors = {p.stem: json.loads(p.read_text()) for p in sorted(marks.glob("*.json"))} if marks.is_dir() else {}
    _write_json(Path(store) / ERRORS, errors)
    return errors


def _dataset_meta(meds_root: str | Path) -> dict:
    """The name and version fields of the dataset's ``metadata/dataset.json`` (no other field)."""
    path = Path(meds_root) / "metadata" / "dataset.json"
    meta = json.loads(path.read_text()) if path.is_file() else {}
    return {k: v for k, v in meta.items() if k.endswith(("_name", "_version")) and isinstance(v, str)}


def _bind_dataset(work: Path, meds_root: str | Path) -> None:
    """Tie a work folder to one dataset: its rows are named by config alone, so another dataset's must not mix in."""
    this = {"meds_root": str(Path(meds_root).resolve()), **_dataset_meta(meds_root)}
    path = work / DATASET
    if path.is_file():
        if json.loads(path.read_text()) != this:
            raise FullScoreError(f"{work} holds the rows of another dataset ({path}); give a work folder per dataset")
        return
    _write_json(path, this)


def make_rows(meds_root: str | Path, export_dir: str | Path, work: str | Path, *, only: list[str] | None = None,
              part: tuple[int, int] | None = None, workers: int = 1, attempt: int = 1, relabel: bool = False,
              run: Callable[[str, Path], pl.DataFrame] = _run_aces, log=print) -> dict:
    """Run the chosen configs of an export on every shard not yet written, ``workers`` jobs at a time. Returns
    counts and seconds per config; the rows stay in ``work``. ``attempt`` (1, or 2 for the repeat that compare
    --attempt 1 asks for; a higher one is a further try beyond plan §9, allowed with a warning, ``check_attempt``) is
    recorded per config that has shards to label (``WORK/attempts/<sha>.json``).

    The job is repeated once (plan §9). Once a labels call of attempt 2 (the repeat) has started on a config whose
    labels are not complete, the config is left as the repeat left it (its error mark stays): a config whose labels
    stopped again is not labelled again (compare counts it as not running), and a call of attempt 1 (the first job's
    command submitted again, or another round that shares the work folder) does not label it at all. Only a call of
    the repeat's own attempt labels again a config whose error is its own (a broken environment mended, say), and a
    call of a higher attempt labels any of them. Configs that no repeat has labelled are tried again whatever their
    error, as before. ``relabel`` labels the configs that this rule would leave anyway, with a warning: each is
    recorded as ``relabelled`` and the scores file says how many (``attempt_notes``; decided Dec 4: a process rule
    warns and stamps instead of refusing).

    The rows, error marks and attempts live in the folder of the label version (``label_store``): a change of the
    labelling code, of ACES or a package it computes with, or of the dataset build starts a new one, in which every
    config is labelled again (review G1, finding 1); the older folders are not read."""
    warning = check_attempt(attempt, "labels")
    work = _outside_repository(work)
    manifest, configs = read_export(export_dir)
    chosen = select_configs(configs, only, part)
    shards = sorted_shards(meds_root)
    work.mkdir(parents=True, exist_ok=True)
    _bind_dataset(work, meds_root)
    store = label_store(work, meds_root, create=True)
    unread = other_label_folders(work, store)
    log(f"label version {store.name} ({store})" + (f"; not read: {', '.join(unread)} (rows of other label versions, "
                                                   "or from before label versions)" if unread else ""))
    if warning:
        log(f"warning: {warning}")
    jobs, done, held, held_stopped, again = [], 0, [], 0, set()
    for sha in chosen:
        recorded = labelled_attempt(store, sha)
        if recorded >= 2 and attempt <= recorded:              # the repeat has labelled it: repeated once (plan §9)
            stopped = labels_stopped(store, sha, shards)
            if stopped or (attempt < recorded and not all(rows_file(store, sha, sp, sh).is_file()
                                                          for sp, sh, _ in shards)):
                if relabel:                                    # asked for: labelled again, and recorded
                    again.add(sha)
                else:
                    held.append(sha)
                    held_stopped += stopped
                    continue
        for split, shard, fp in shards:
            out = rows_file(store, sha, split, shard)
            if out.is_file():
                done += 1
            else:
                jobs.append((sha, configs[sha], str(fp), str(out), run))
    log(f"{_n(len(chosen), 'config')} x {_n(len(shards), 'shard')}: {done} already written, {len(jobs)} to run "
        f"({workers} at a time)")
    if held:
        log(f"not labelled again: {_n(len(held), 'config')} that the repeat labelled, left as it left them "
            f"({held_stopped} stopped again: compare counts them as not running); analysis plan §9: the labels job is "
            "repeated once (--relabel labels them again, beyond the plan, and the scores file records it)")
    if again:
        log(f"warning: labelled again with --relabel: {_n(len(again), 'config')} that the repeat had labelled, beyond "
            f"analysis plan §9, which repeats the labels job once; the scores file records it under {BEYOND_PLAN}")
    for sha in sorted({j[0] for j in jobs}):
        _record_attempt(store, sha, attempt, relabelled=sha in again)
    t0 = time.perf_counter()
    results = []
    pool = (ProcessPoolExecutor(max_workers=workers, mp_context=get_context("spawn"))
            if workers > 1 and len(jobs) > 1 else _Inline())
    with pool as p:
        for res in p.map(_rows_job, jobs):
            results.append(res)
            if len(results) % 50 == 0 or len(results) == len(jobs):
                log(f"ran {len(results)}/{len(jobs)} config-shard pairs")
    wall = time.perf_counter() - t0
    failed: dict[str, list[tuple[str, str, str, bool]]] = defaultdict(list)
    seconds: dict[str, float] = defaultdict(float)
    for sha, split, shard, err, infra, secs in results:
        seconds[sha] += secs
        if err:
            failed[sha].append((split, shard, err, infra))
    for sha in chosen:
        mark = store / ERROR_MARKS / f"{sha}.json"
        if all(rows_file(store, sha, s, n).is_file() for s, n, _ in shards):
            mark.unlink(missing_ok=True)
        elif failed.get(sha):
            # error_type: the config's own error when a shard failed with one (it decides: the config does not run),
            # else the job's; infrastructure: every failed shard failed for memory, time or the file system
            fails = sorted(failed[sha])
            own = [f for f in fails if not f[3]]
            _write_json(mark, {"error_type": (own or fails)[0][2], "n_shards_failed": len(fails),
                               "error_types": sorted({f[2] for f in fails}), "infrastructure": not own})
    errors = collect_errors(store)
    out = {"label_version": store.name, "configs": len(chosen), "shards": len(shards), "already_written": done,
           "written": sum(r[3] is None for r in results), "failed": sum(r[3] is not None for r in results),
           "configs_failed": sum(s in errors for s in chosen),
           "configs_stopped": sum(s in errors and stopped_for_job(errors[s]) for s in chosen),
           "configs_not_labelled_again": len(held), "configs_stopped_twice": held_stopped,
           "configs_relabelled": len(again),
           "wall_seconds": round(wall, 2), "seconds": {s: round(v, 2) for s, v in seconds.items()}}
    log(timing_line(out))
    return out


def timing_line(res: dict) -> str:
    """The labels call in numbers: configs, shards, failures, and seconds per config and per config-shard pair."""
    per_config = sorted(res["seconds"].values())
    ran = res["written"] + res["failed"]
    line = (f"labels: {res['written']} shard files written, {res['failed']} failed, {res['already_written']} already "
            f"there; {res['configs_failed']} of {_n(res['configs'], 'config')} did not run on every shard "
            f"({res.get('configs_stopped', 0)} for memory, time or the file system only); "
            f"wall {res['wall_seconds']:.1f} s")
    if per_config:
        line += (f"; per config {sum(per_config) / len(per_config):.2f} s on average (min {per_config[0]:.2f}, "
                 f"max {per_config[-1]:.2f}), per config-shard pair {sum(per_config) / ran:.2f} s")
    return line


# ---------------------------------------------------------------------------
# The repeat of a labels job that stopped (plan §9, "Scoring on the full data")
# ---------------------------------------------------------------------------

def job_resources(script: str | Path) -> tuple[str, str]:
    """The ``--mem`` and ``--time`` values of a job script's ``#SBATCH`` lines."""
    found = {}
    for line in Path(script).read_text().splitlines():
        m = re.match(r"#SBATCH\s+--(mem|time)=(\S+)", line.strip())
        if m:
            found[m[1]] = m[2]
    missing = [f"--{k}" for k in ("mem", "time") if k not in found]
    if missing:
        raise FullScoreError(f"{script} has no #SBATCH line for {' and '.join(missing)}")
    return found["mem"], found["time"]


def scale_memory(mem: str, factor: int = REPEAT_FACTOR) -> str:
    """A Slurm ``--mem`` value (a whole number with K, M, G or T; megabytes without a unit) times ``factor``."""
    m = re.fullmatch(r"(\d+)([KMGTkmgt]?)", mem.strip())
    if not m:
        raise ValueError(f"{mem!r} is not a Slurm --mem value")
    return f"{int(m[1]) * factor}{m[2]}"


def scale_time(limit: str, factor: int = REPEAT_FACTOR) -> str:
    """A Slurm ``--time`` value (minutes, minutes:seconds, hours:minutes:seconds, days-hours, days-hours:minutes or
    days-hours:minutes:seconds) times ``factor``, written hours:minutes:seconds, with days- from one day on."""
    m = re.fullmatch(r"(?:(\d+)-)?(\d+)(?::(\d+))?(?::(\d+))?", limit.strip())
    if not m:
        raise ValueError(f"{limit!r} is not a Slurm --time value")
    days, a, b, c = m.groups()
    if days is not None:                                      # days-hours[:minutes[:seconds]]
        secs = int(days) * 86400 + int(a) * 3600 + int(b or 0) * 60 + int(c or 0)
    elif c is not None:                                       # hours:minutes:seconds
        secs = int(a) * 3600 + int(b) * 60 + int(c)
    else:                                                     # minutes[:seconds]
        secs = int(a) * 60 + int(b or 0)
    d, rest = divmod(secs * factor, 86400)
    h, rest = divmod(rest, 3600)
    return (f"{d}-" if d else "") + f"{h:02d}:{rest // 60:02d}:{rest % 60:02d}"


def sha_prefixes(shas: Iterable[str], among: Iterable[str], length: int = 12) -> list[str]:
    """For each sha, sorted, its shortest prefix of at least ``length`` characters that names it alone among
    ``among`` (what ``labels --only`` takes)."""
    among = sorted(set(among))
    out = []
    for s in sorted(set(shas)):
        n = length
        while sum(x.startswith(s[:n]) for x in among) > 1:
            n += 1
        out.append(s[:n])
    return out


def repeat_path(scores: str | Path) -> Path:
    """Where compare --attempt 1 writes the repeat: next to the scores file, ``<name>.repeat.sh`` for
    ``<name>.json`` (the compare job script names it the same way)."""
    scores = Path(scores)
    stem = scores.name[:-len(".json")] if scores.name.endswith(".json") else scores.name
    return scores.with_name(f"{stem}.repeat.sh")


def repeat_commands(configs: list[str], needed: Iterable[str], *, meds_root: str | Path, export_dir: str | Path,
                    work: str | Path, scores: str | Path, name: str, labels_job: Path = LABELS_JOB,
                    compare_job: Path = COMPARE_JOB) -> list[str]:
    """The exact lines that repeat the labels job once for ``configs`` (plan §9): one array task per config, with
    four times the ``--mem`` and ``--time`` of the labels job script, ``ONLY`` set to the configs' sha prefixes and
    ``ATTEMPT=2``; then the compare job with ``--attempt 2`` (``ATTEMPT=2``). The compare job waits until every task
    of the array has ended, finished or stopped again (``afterany``): with ``afterok`` a task stopped again would
    leave it waiting for ever, and a config that stops again must be counted as not running."""
    mem, limit = job_resources(labels_job)
    env = (f"ALL,NAME={name},EXPORT_DIR={Path(export_dir).resolve()},MEDS_ROOT={Path(meds_root).resolve()},"
           f"FS_WORK={Path(work).resolve()}")
    only = ":".join(sha_prefixes(configs, needed))
    return [f"JOB=$(sbatch --parsable --mem={scale_memory(mem)} --time={scale_time(limit)} "
            f"--array=0-{len(configs) - 1} {shlex.quote(f'--export={env},ONLY={only},ATTEMPT=2')} "
            f"{shlex.quote(str(labels_job))})",
            f"sbatch --dependency=afterany:${{JOB%%;*}} "
            f"{shlex.quote(f'--export={env},SCORES={Path(scores).resolve()},ATTEMPT=2')} "
            f"{shlex.quote(str(compare_job))}"]


def write_repeat(path: Path, need: RepeatNeeded) -> Path:
    """The repeat as a bash file (``guard.py`` keeps the job's stdout private, so the lines must be readable
    elsewhere): counts, sha prefixes, resources and paths only."""
    lines = ["#!/bin/bash",
             f"# The repeat of the full-data labels job (analysis plan §9, \"Scoring on the full data\"), written by "
             f"compare --attempt {need.attempt} at {_now()}, with partial scores:",
             f"# the labels of {_n(len(need.configs), 'config')} stopped for memory, time or the file system. Run it "
             f"once on C2B2: bash {path}",
             "# It labels them again with four times the memory and time, one array task per config, then runs "
             "compare --attempt 2,",
             "# which counts a config that stops again as not running.",
             "set -euo pipefail",
             *need.commands]
    _write_text(path, "\n".join(lines) + "\n")
    return path


def repeat_message(need: RepeatNeeded) -> str:
    """What compare prints when the labels job stopped for configs that the repeat has not labelled: the partial
    scores file, the number of configs and the repeat's lines."""
    wrote = (f"compare --attempt {need.attempt} wrote partial scores to {need.scores}" if need.scores is not None
             else f"compare --attempt {need.attempt} wrote no scores file")
    return "\n".join([f"{wrote}: {need}.",
                      f"The repeat for these {_n(len(need.configs), 'config')} (also in {need.path}; run it once):",
                      *need.commands])


# ---------------------------------------------------------------------------
# Compare (cluster)
# ---------------------------------------------------------------------------

def as_rows(df: pl.DataFrame) -> pl.DataFrame:
    """ACES's rows (``label``) as the labels step stores them (``boolean_value``)."""
    return _as_labels(df)


def row_diff(ref: pl.DataFrame, cfg: pl.DataFrame) -> dict[str, int]:
    """Raw counts comparing two row multisets (``subject_id``, ``prediction_time``, ``boolean_value``). At each
    (subject, prediction time) equal rows cancel (``common``); the rest is paired one to one as label changes
    (``label_differs``), and an unpaired row is a row only its side has. Keys: unique (subject, prediction time),
    positive when any of their rows is; ``keys_agree`` counts shared keys with the same label. Never written as
    they are: the scores file writes small counts as a range."""
    a = ref.group_by(TRIPLE).agg(pl.len().cast(pl.Int64).alias("a"))
    b = cfg.group_by(TRIPLE).agg(pl.len().cast(pl.Int64).alias("b"))
    j = (a.join(b, on=TRIPLE, how="full", coalesce=True, nulls_equal=True)
         .with_columns(pl.col("a").fill_null(0), pl.col("b").fill_null(0))
         .with_columns(pl.min_horizontal("a", "b").alias("m"))
         .with_columns((pl.col("a") - pl.col("m")).alias("ra"), (pl.col("b") - pl.col("m")).alias("rb")))
    k = (j.group_by(KEY).agg(pl.col("ra").sum().alias("R"), pl.col("rb").sum().alias("C"))
         .with_columns(pl.min_horizontal("R", "C").alias("p")))
    ka = ref.group_by(KEY).agg(pl.col("boolean_value").any())
    kb = cfg.group_by(KEY).agg(pl.col("boolean_value").any())
    shared = ka.join(kb, on=KEY, how="inner", suffix="_c", nulls_equal=True)
    return {
        "n_reference": ref.height, "n_config": cfg.height, "common": int(j["m"].sum() or 0),
        "only_reference": int((k["R"] - k["p"]).sum() or 0), "only_config": int((k["C"] - k["p"]).sum() or 0),
        "label_differs": int(k["p"].sum() or 0),
        "keys_reference": ka.height, "keys_config": kb.height, "keys_shared": shared.height,
        "keys_agree": int((shared["boolean_value"] == shared["boolean_value_c"]).sum() or 0),
    }


def without_spans(rows: pl.DataFrame, spans: Iterable[Span]) -> pl.DataFrame:
    """``rows`` without those whose subject and prediction time lie in one of the spans (both ends included), as
    ``scorer.without_spans`` does for the demo."""
    spans = list(spans)
    if not spans or rows.height == 0:
        return rows
    sp = pl.DataFrame({"subject_id": [s.subject_id for s in spans], "start": [s.start for s in spans],
                       "end": [s.end for s in spans]},
                      schema={"subject_id": pl.Int64, "start": pl.Datetime("us"), "end": pl.Datetime("us")})
    idx = rows.with_row_index("_i")
    hit = (idx.join(sp, on="subject_id", how="inner")
           .filter((pl.col("prediction_time") >= pl.col("start")) & (pl.col("prediction_time") <= pl.col("end")))
           ["_i"].unique())
    return idx.filter(~pl.col("_i").is_in(hit.implode())).drop("_i")


def _canonical(rows: pl.DataFrame) -> bytes:
    """One shard's rows as the digest reads them: sorted, one ``subject,prediction time in microseconds,label``
    line each."""
    if rows.height == 0:
        return b""
    lines = rows.sort(TRIPLE, nulls_last=False).select(pl.concat_str(
        [pl.col("subject_id").cast(pl.Utf8).fill_null(""),
         pl.col("prediction_time").dt.epoch("us").cast(pl.Utf8).fill_null(""),
         pl.col("boolean_value").cast(pl.Int8).cast(pl.Utf8).fill_null("")], separator=",").alias("x"))["x"]
    return ("\n".join(lines.to_list()) + "\n").encode("utf-8")


def salt_key(work: str | Path) -> bytes:
    """The digest key: 32 random bytes made once at ``WORK/.salt`` (owner-only), read from there afterwards."""
    path = Path(work) / SALT
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{SALT}.{os.getpid()}.{secrets.token_hex(4)}.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_hex(32) + "\n")
        try:
            os.link(tmp, path)                  # atomic and exclusive: two jobs starting at once share one salt
        except FileExistsError:
            pass
        except OSError:                         # a file system without hard links
            if not path.exists():
                os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)
    text = path.read_text().strip()
    if not re.fullmatch(r"[0-9a-f]{64}", text):
        raise FullScoreError(f"{path} is not a salt this tool made")
    return bytes.fromhex(text)


def _shard_events(fp: Path) -> pl.DataFrame:
    """The stay events of one shard: all that ``same_minute_spans`` reads."""
    return (pl.scan_parquet(fp).select("subject_id", "time", "code")
            .filter(pl.any_horizontal(*(pl.col("code").str.starts_with(c) for c in SPAN_CODES))).collect())


def _comparison(c: Counter | None, digest: str, ref_digest: str | None, suffix: str = "") -> dict:
    """The comparison fields of one config against its task's reference (None when the reference did not run)."""
    if c is None or ref_digest is None:
        return {k + suffix: None for k in COMPARED}
    equal = hmac.compare_digest(digest, ref_digest)
    if equal != (c["only_reference"] == c["only_config"] == c["label_differs"] == 0):
        raise FullScoreError("internal: a digest and the row counts disagree; report this, nothing was written")
    union_rows = c["n_reference"] + c["n_config"] - c["common"]
    union_keys = c["keys_reference"] + c["keys_config"] - c["keys_shared"]
    out = {
        "equal": equal,
        "n_only_reference": c["only_reference"], "n_only_config": c["only_config"],
        "n_label_differs": c["label_differs"],
        "jaccard_rows": floor3(c["common"], union_rows) if union_rows else 1.0,
        "jaccard_keys": floor3(c["keys_shared"], union_keys) if union_keys else 1.0,
        "label_agreement": floor3(c["keys_agree"], c["keys_shared"]) if c["keys_shared"] else None,
    }
    return {k + suffix: v for k, v in out.items()}


def task_digest(salt: bytes, task: str, digest: str) -> str:
    """A config's digest as the entries of one task write it: the digest of its rows keyed with the task too, so
    that equal rows give equal digests within a task only. Across tasks an equal digest would tie an entry to
    another task's, whose written counts narrow its own (review G1, finding 0); the same config in two tasks is
    tied by its sha, which the manifest names (``linked_withheld``)."""
    return hmac.new(salt, f"{task}\n{digest}".encode("utf-8"), hashlib.sha256).hexdigest()


def _alternatives(alts: dict[str, str], entries: dict[str, dict], digests: dict[str, tuple[str, str]]) -> dict:
    """A task's alternatives as the scores file gives them (plan §8, S2a on the full data), one entry per key K: its
    sha; whether it ran (else its error kind); whether its rows equal the reference's, also under S1. No size: an
    alternative is a config that is not the task's reference (``written_entry``). Every config of the task that ran
    gets ``equal_alternatives`` (and ``equal_alternatives_s1``): the sorted keys of the alternatives that ran and
    whose rows equal the config's rows, by the task's digests (``digests``: sha -> its strict and its S1 digest). A
    config whose text is an alternative's gives that alternative's rows, so it lists its own key."""
    ran = {k: s for k, s in alts.items() if entries[s]["runs"]}
    for s, e in entries.items():
        if e["runs"]:
            e["equal_alternatives"] = sorted(k for k, a in ran.items()
                                             if hmac.compare_digest(digests[s][0], digests[a][0]))
            e["equal_alternatives_s1"] = sorted(k for k, a in ran.items()
                                                if hmac.compare_digest(digests[s][1], digests[a][1]))
    return {k: ({"sha": s, "runs": True, "equal": entries[s]["equal"], "equal_s1": entries[s]["equal_s1"]}
                if entries[s]["runs"] else {"sha": s, "runs": None, "pending": True} if entries[s].get("pending")
                else {"sha": s, "runs": False, "error_type": entries[s]["error_type"]})
            for k, s in sorted(alts.items())}


def score_configs(meds_root: str | Path, export_dir: str | Path, work: str | Path, log=lambda *_: None, *,
                  attempt: int = 1, stopped_twice_pending: bool = False) -> dict:
    """Every config of every task against the task's reference, shard by shard; the raw result (exact counts).

    Only ``compare`` writes it, with small counts as a range. A config whose labels stopped for memory, time or the
    file system only (its error mark says so, or a shard has neither rows nor an error mark: its array task was
    killed) is a failure of the job, not of the config (plan §9, "Scoring on the full data"). The job is repeated
    once: once a labels call of attempt 2 has labelled such a config, it does not run, with the error kind
    ``JOB_STOPPED_TWICE``, whatever ``attempt`` is (``stopped_twice``: their shas), unless ``stopped_twice_pending``
    (beyond plan §9, at the user's request): then they are pending, and ``beyond_plan`` says so. Before the repeat
    such a config is pending (``pending``: ``PENDING_FIELDS``, never equal) at any ``attempt``: the result holds every
    other config, and RepeatNeeded is raised with it (``raw``) once it is complete, so that compare writes it as a
    partial scores file and the repeat (decided Dec 4: an order of steps warns and stamps instead of refusing). A
    task whose reference is pending has ``reference_runs`` null and ``reference_pending``; its other configs ran
    without a comparison. ``attempt`` is 1 or more (``check_attempt``). A config that no labels call has started on
    (no rows, no error mark, no recorded attempt) raises FullScoreError at any attempt: the labels job has not run for
    it, or still runs, and a repeat would be its first try. A config with an error of its own on any shard does not
    run, with that error's kind."""
    warning = check_attempt(attempt, "compare")
    if warning:
        log(f"warning: {warning}")
    work = _outside_repository(work)
    manifest, _ = read_export(export_dir)
    per_task = task_configs(manifest)
    refs = {t: v["reference"] for t, v in manifest["tasks"].items()}
    needed = sorted({s for v in per_task.values() for s in v})
    shards = sorted_shards(meds_root)
    _bind_dataset(work, meds_root)
    store = label_store(work, meds_root)
    errors = collect_errors(store)
    complete = {s for s in needed if all(rows_file(store, s, sp, sh).is_file() for sp, sh, _ in shards)}
    stopped = {s for s in needed if s not in complete and (s not in errors or stopped_for_job(errors[s]))}
    never = [s for s in stopped if s not in errors and labelled_attempt(store, s) == 0]
    if never:                        # no first try yet: a repeat now would be the config's first try
        raise FullScoreError(f"the labels of {len(never)} of the {len(needed)} configs are not complete and no labels "
                             f"call has started on them under label version {store.name} (a change of the labelling "
                             "code, of ACES or a package it computes with, or of the dataset build starts a new one): "
                             "run the labels step for them (it resumes) before comparing; if the labels job still "
                             "runs, wait until it has ended (squeue lists none of its tasks)")
    twice = {s for s in stopped if labelled_attempt(store, s) >= 2}       # stopped on the repeat too: do not run
    waiting = stopped - twice                                             # the repeat has not labelled them
    pending = {**{s: PENDING_REPEAT for s in waiting},
               **({s: PENDING_STOPPED_TWICE for s in twice} if stopped_twice_pending else {})}
    running = sorted(complete)
    salt = salt_key(work)
    macs = {s: (hmac.new(salt, digestmod=hashlib.sha256), hmac.new(salt, digestmod=hashlib.sha256)) for s in running}
    stats = {s: Counter() for s in running}
    splits = [sp for sp in SPLITS if any(sh[0] == sp for sh in shards)]
    by_split = {s: {sp: Counter() for sp in splits} for s in running}
    pairs = {(t, s): (Counter(), Counter()) for t, shas in per_task.items() if refs[t] in complete
             for s in shas if s in complete}
    n_subjects, spans_all = 0, []
    for i, (split, shard, fp) in enumerate(shards, 1):
        n_subjects += pl.scan_parquet(fp).select(pl.col("subject_id").n_unique()).collect().item()
        spans = same_minute_spans(_shard_events(fp))
        spans_all += spans
        rows = {s: pl.read_parquet(rows_file(store, s, split, shard)) for s in running}
        rows_s1 = {s: without_spans(df, spans) for s, df in rows.items()}
        for s in running:
            df = rows[s]
            counts = {"n_rows": df.height, "n_subjects": df["subject_id"].n_unique(),
                      "n_positive": int(df["boolean_value"].sum() or 0)}
            stats[s].update(counts)                 # a subject's rows all lie in one shard: subjects add up
            by_split[s][split].update(counts)
            macs[s][0].update(_canonical(df))
            macs[s][1].update(_canonical(rows_s1[s]))
        for (t, s), (strict, s1) in pairs.items():
            strict.update(row_diff(rows[refs[t]], rows[s]))
            s1.update(row_diff(rows_s1[refs[t]], rows_s1[s]))
        if i % 25 == 0 or i == len(shards):
            log(f"compared {i}/{len(shards)} shards")
    digest = {s: (m.hexdigest(), m1.hexdigest()) for s, (m, m1) in macs.items()}     # keyed per task below
    tasks = {}
    for t, shas in per_task.items():
        ref, entries = refs[t], {}
        digests = {s: (task_digest(salt, t, digest[s][0]), task_digest(salt, t, digest[s][1]))
                   for s in shas if s in complete}
        ref_digests = digests.get(ref, (None, None))
        for s in shas:
            if s in pending:
                entries[s] = {"reference": s == ref, "runs": None, "pending": True, "pending_reason": pending[s]}
                continue
            entry = {"reference": s == ref, "runs": s in complete}
            if s not in complete:
                entries[s] = {**entry, "error_type": JOB_STOPPED_TWICE if s in stopped else errors[s]["error_type"]}
                continue
            st, (strict, s1) = stats[s], pairs.get((t, s), (None, None))
            entry.update(n_rows=st["n_rows"], n_subjects=st["n_subjects"], n_positive=st["n_positive"],
                         splits={sp: {f: c[f] for f in ("n_rows", "n_subjects", "n_positive")}
                                 for sp, c in by_split[s].items()},
                         one_label=st["n_rows"] > 0 and st["n_positive"] in (0, st["n_rows"]),
                         digest=digests[s][0])
            entry.update(_comparison(strict, digests[s][0], ref_digests[0]))
            entry["cells"] = comparison_cells(strict) if strict is not None else None
            entry.update(_comparison(s1, digests[s][1], ref_digests[1], "_s1"))     # equal_s1 alone is written
            entries[s] = entry
        tasks[t] = {"reference": ref, "reference_runs": ref in complete, "configs": entries}
        if ref in pending:                           # neither ran nor did not run: nothing compared with it yet
            tasks[t].update(reference_runs=None, reference_pending=True)
        task = manifest["tasks"].get(t, {})
        if "second_reference" in task:               # references-only exports: the sha, or None when there is none
            tasks[t]["second_reference"] = task["second_reference"]
        if "alternatives" in task:                   # an export made before alternatives were exported has none
            tasks[t]["alternatives"] = _alternatives(task["alternatives"], entries, digests)
    kinds = Counter(sp.kind for sp in spans_all)
    notes = attempt_notes(store, needed, attempt)
    if stopped_twice_pending and twice:
        notes.append(f"{_n(len(twice), 'config')} whose labels job stopped twice for memory, time or the file system "
                     "left pending instead of not running (compare --stopped-twice-pending): analysis plan §9 counts "
                     "them as not running")
    result = {
        BEYOND_PLAN: notes,
        "pending": {PENDING_REPEAT: sorted(waiting), PENDING_STOPPED_TWICE: sorted(twice) if stopped_twice_pending
                    else []},
        "stopped_twice": sorted(twice),
        "labels": label_stamp(store),
        "dataset": {**_dataset_meta(meds_root), "n_shards": len(shards), "n_subjects": n_subjects},
        "s1": {"n_spans": len(spans_all), "n_spans_hospital": kinds["hospital"], "n_spans_icu": kinds["icu"]},
        "tasks": tasks,
        "manifest": manifest,
    }
    if waiting:
        raise RepeatNeeded(waiting, needed, raw=result, attempt=attempt)
    return result


def publish(x, key: str | None = None):
    """A raw result as the scores file writes it: every whole number that counts rows or patients from 1 to 9 as
    "1-9"."""
    if isinstance(x, dict):
        return {k: publish(v, k) for k, v in x.items()}
    if isinstance(x, list):
        return [publish(v, key) for v in x]
    if isinstance(x, int) and not isinstance(x, bool) and key not in STRUCTURAL:
        return small(x)
    return x


def compare(meds_root: str | Path, export_dir: str | Path, work: str | Path, out: str | Path, log=print, *,
            attempt: int = 1, name: str | None = None, stopped_twice_pending: bool = False) -> dict:
    """Score every config and write the scores file ``out`` (aggregates only, with ``attempt``); return what was
    written. When the labels job stopped for some configs that the repeat has not labelled (``score_configs``), the
    scores file is partial: ``partial`` true, ``n_pending`` configs pending (never equal), the scores of every other
    config; the repeat's lines go to ``repeat_path(out)`` and RepeatNeeded is raised (exit code 3 on the command
    line). ``stopped_twice_pending``: configs that stopped twice are pending too, instead of not running (beyond plan
    §9; recorded under ``beyond_plan``). The configs that stopped twice are named in the log (sha prefixes) with what
    counts them. ``name``: the NAME the jobs were submitted with (default: the folder of ``out``).

    A file at ``out`` is what the last compare to it wrote: an older scores file is moved aside when compare starts
    (``move_aside``), so a compare that writes none leaves none there; and once scores that need no repeat are
    written, a repeat file at ``repeat_path(out)`` is moved aside too. A refusal leaves a repeat file where it is: it
    may be the repeat still to run."""
    out = Path(out)
    moved = move_aside(out)
    if moved is not None:
        log(f"an older scores file moved aside to {moved}")
    need = None
    try:
        raw = score_configs(meds_root, export_dir, work, log=log, attempt=attempt,
                            stopped_twice_pending=stopped_twice_pending)
    except RepeatNeeded as e:
        need, raw = e, e.raw
        need.commands = repeat_commands(need.configs, need.needed, meds_root=meds_root, export_dir=export_dir,
                                        work=work, scores=out, name=name or out.resolve().parent.name)
        need.path = write_repeat(repeat_path(out.resolve()), need)
        need.scores = out
    manifest = raw["manifest"]
    n_pending = sum(map(len, raw["pending"].values()))
    doc = {
        "format": FORMAT,
        "created": _now(),
        "code_commit": code_commit(),
        "attempt": attempt,
        "partial": bool(n_pending),
        "n_pending": n_pending,
        BEYOND_PLAN: [*manifest.get(BEYOND_PLAN, []), *raw[BEYOND_PLAN]],
        "small_counts": f"a count from 1 to 9 is written as \"{SMALL}\"",
        "withheld": WITHHELD,
        "labels": raw["labels"],
        "dataset": publish(raw["dataset"]),
        "export": {"batch": manifest["batch"], "batch_path": manifest.get("batch_path"),
                   "git_commit": manifest["git_commit"], "exported_at": manifest.get("exported_at"),
                   "run_limit": manifest.get("run_limit"), "heldout": manifest.get("heldout"),
                   "task_root": manifest.get("task_root"),
                   "references_only": bool(manifest.get("references_only")),
                   "manifest_sha256": hashlib.sha256((Path(export_dir) / MANIFEST).read_bytes()).hexdigest()},
        "s1": publish(withhold_span_kinds(raw["s1"])),
        "tasks": publish(withhold(raw["tasks"])),
        "manifest": manifest,
    }
    _write_json(Path(out), doc)
    if need is None:
        ran = move_aside(repeat_path(out.resolve()))
        if ran is not None:
            log(f"the repeat file moved aside to {ran}: these scores need no repeat")
    log(compare_line(raw))
    if raw["stopped_twice"]:
        log(stopped_twice_line(raw["stopped_twice"], bool(raw["pending"][PENDING_STOPPED_TWICE]),
                               sorted({s for shas in task_configs(manifest).values() for s in shas})))
    if n_pending:
        log(f"warning: the scores are partial: {_n(n_pending, 'config')} pending, never equal ({out}); apply carries "
            "them as pending and counts none of their runs as correct")
    if need is not None:
        raise need
    return doc


def stopped_twice_line(twice: list[str], pending: bool, among: list[str]) -> str:
    """What compare says of the configs whose labels job stopped twice (review G1: the output names them): their sha
    prefixes, and whether they count as not running (plan §9) or are left pending at the user's request."""
    names = ", ".join(sha_prefixes(twice, among))
    if pending:
        return (f"warning: {_n(len(twice), 'config')} whose labels job stopped twice for memory, time or the file "
                f"system left pending instead of not running (--stopped-twice-pending, beyond analysis plan §9; the "
                f"scores file records it under {BEYOND_PLAN}): {names}")
    return (f"{_n(len(twice), 'config')} whose labels job stopped twice for memory, time or the file system "
            f"count as not running ({JOB_STOPPED_TWICE}; analysis plan §9: the job is repeated once): {names}. Beyond "
            "the plan, at your request and recorded in the scores: compare --stopped-twice-pending leaves them "
            "pending; labels --attempt 3 or --relabel labels them again")


def compare_line(raw: dict) -> str:
    """The comparison in totals (configs counted once per task; the references included)."""
    entries = [e for t in raw["tasks"].values() for e in t["configs"].values()]
    ran = [e for e in entries if e["runs"]]
    return (f"compare: {_n(len(raw['tasks']), 'task')}, {len(entries)} task configs on {raw['dataset']['n_shards']} "
            f"shards: {len(ran)} ran, {sum(bool(e.get('equal')) for e in ran)} equal to their reference "
            f"({sum(bool(e.get('equal_s1')) for e in ran)} under S1); "
            f"{sum(t['reference_runs'] is False for t in raw['tasks'].values())} references did not run; "
            f"{sum(bool(e.get('pending')) for e in entries)} task configs pending; "
            f"{sum(e.get('error_type') == JOB_STOPPED_TWICE for e in entries)} task configs stopped twice for memory, "
            "time or the file system")


# ---------------------------------------------------------------------------
# Apply (development Mac)
# ---------------------------------------------------------------------------

def _verdict(entry: dict | None, hidden_runs: bool | None, hidden_pass: bool | None, s1: bool,
             pending: bool = False) -> dict:
    """One config's full-data verdict from its scores entry (None: there is no config) and its hidden patients'
    result. A pending entry, or any config of a task whose reference is pending (``pending``), is pending: not
    correct, counted as failed (it has not run on the full data yet), with ``pending`` true."""
    if entry is None:
        return {"full_runs": None, "equal": None, "runs": False, "correct": False, "status": "failed",
                "pending": False}
    if pending or entry.get("pending"):
        return {"full_runs": None, "equal": None, "runs": False, "correct": False, "status": "failed",
                "pending": True}
    full_runs = bool(entry.get("runs"))
    equal = entry.get("equal_s1" if s1 else "equal") if full_runs else None
    runs = full_runs and hidden_runs is True
    correct = bool(runs and hidden_pass is True and equal is True)
    return {"full_runs": full_runs, "equal": equal, "runs": runs, "correct": correct,
            "status": "correct" if correct else ("runs_but_wrong" if runs else "failed"), "pending": False}


def full_row(row: dict, run: dict, scores: dict[str, dict], s1: bool = False, *,
             alternatives: bool = False, reference_pending: bool = False) -> dict:
    """A score row with full-data verdicts: ``run`` is the run's manifest entry (its configs' shas), ``scores`` the
    scores entries of its task's configs, ``alternatives`` whether the scores file has its task's alternatives,
    ``reference_pending`` whether its task's reference is pending in a partial scores file. The demo-based values
    stay as ``demo_<field>``.

    A config that is pending in a partial scores file (or every config of a task whose reference is) gives a pending
    verdict (``_verdict``): ``full_pending`` (the final config) or ``full_pre_audit_pending`` is true, the run is not
    correct and counts as failed, and neither ``repaired`` nor ``regressed`` holds while either config is pending.

    ``full_equal_alternatives`` (and ``_s1``): the keys of the alternatives whose rows the final config gives on the
    full data, [] for none, when the final config ran on the full data; None when there is no final config, it did
    not run there, or the scores file has no alternatives for the task (an older export). Coverage reads them for
    the full-data condition of S2a (plan §8).

    The comparison's counts and indices (``jaccard``, from the variant's ``jaccard_rows``; ``full_n_only_*``,
    ``full_n_label_differs``, ``full_jaccard_keys``, ``full_label_agreement``) are null where the scores file
    withholds them, and ``full_comparison_withheld`` says so (``linked_withheld``; None with no comparison, or from a
    scores file older than it). A scores file writes none of them under S1 (their ``_s1`` forms and, with ``s1``,
    ``jaccard`` are null), except an older one."""
    sfx = "_s1" if s1 else ""
    fe = scores[run["final"]] if run["final"] else None
    fin = _verdict(fe, row.get("hidden_runs"), row.get("hidden_pass"), s1, reference_pending)
    if not run["audited"]:
        pre = fin                                      # never audited: the final config is the pre-audit config
    elif run["pre_audit"] is None:
        pre = _verdict(None, None, None, s1)           # the first audited config was not saved: failed before
    else:
        pre = _verdict(scores[run["pre_audit"]], row.get("pre_audit_hidden_runs"), row.get("pre_audit_hidden_pass"),
                       s1, reference_pending)
    new = dict(row)
    new.update({f"demo_{f}": row[f] for f in DEMO_FIELDS if f in row})
    ran = bool(fe and fe.get("runs"))
    new.update({
        "full_variant": "s1" if s1 else "strict",
        "full_runs": fin["full_runs"],
        "full_error_type": fe.get("error_type") if fe and not ran else None,
        "full_equal": fe.get("equal") if ran else None,
        "full_equal_s1": fe.get("equal_s1") if ran else None,
        "full_comparison_withheld": fe.get("comparison_withheld") if ran else None,
        "full_pending": fin["pending"],
        "full_pre_audit_pending": pre["pending"],
    })
    for f in (*DIFF_COUNTS, "jaccard_keys", "label_agreement"):
        for x in ("", "_s1"):
            new[f"full_{f}{x}"] = fe.get(f + x) if ran else None
    for x in ("", "_s1"):
        equal_alts = fe.get("equal_alternatives" + x) if ran and alternatives else None
        new["full_equal_alternatives" + x] = list(equal_alts) if equal_alts is not None else None
    new.update({
        "full_pre_audit_runs": pre["full_runs"],
        "full_pre_audit_equal": pre["equal"],
        "correct": fin["correct"],
        "status": fin["status"],
        "runs": fin["runs"],
        "jaccard": fe.get("jaccard_rows" + sfx) if ran else None,
        "pre_audit_status": pre["status"],
        "pre_audit_correct": pre["correct"],
    })
    known = not (fin["pending"] or pre["pending"])
    if "repaired" in row:
        new["repaired"] = known and (not pre["correct"]) and fin["correct"]
    if "regressed" in row:
        new["regressed"] = known and pre["correct"] and not fin["correct"]
    return new


def _check_out(source: Path, out: Path) -> None:
    if not (source / "scores.jsonl").is_file():
        raise FullScoreError(f"no scores.jsonl in {source}")
    if out.resolve() == source.resolve() or source.resolve() in out.resolve().parents:
        raise FullScoreError("--out is the batch itself or lies inside it; apply never writes there")
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise FullScoreError(f"--out {out} exists and is not empty; give a new folder")


def _crosstab(pairs: Iterable[tuple[str, str, str]]) -> dict[str, dict[str, dict[str, int]]]:
    """label -> demo-based status -> full-data status -> runs."""
    out: dict[str, dict[str, dict[str, int]]] = {}
    for label, old, new in pairs:
        d = out.setdefault(label, {}).setdefault(str(old), {})
        d[new] = d.get(new, 0) + 1
    return out


def alternatives_not_run(scored: dict[str, dict], task_ids: Iterable[str]) -> dict[str, int | None]:
    """Per task, the number of its alternatives that did not run on the full data; None when the scores file has no
    alternatives for the task (an older export). Plan §3: a decision whose alternative does not run is left out of
    patient-grounded recall and of S2 for every system. A pending alternative is not counted here: the folder is
    partial (``pending``)."""
    return {t: sum(a.get("runs") is False for a in scored[t]["alternatives"].values())
            if "alternatives" in scored.get(t, {}) else None for t in sorted(task_ids)}


LIMIT_EXPORT = "the export's limit"
LIMIT_LOCK = "R of the lock (lock.json)"
LIMIT_BEFORE_LOCK = ("before the lock, run index 0 alone: the score rows of run index 1 and 2 of a held-out batch are "
                     "not read until the confirmatory data are locked (analysis plan §2)")
LIMIT_LATER_RUNS = ("before the lock, at an explicit request beyond analysis plan §2 (--later-runs): run index 1 "
                    "and 2 of a held-out batch too")


def later_runs_note(rows: int) -> str:
    """The step ``fullscore.json`` lists under ``beyond_plan`` when apply --later-runs reads the score rows of run
    index 1 and 2 of a held-out batch before the lock (counts only)."""
    return (f"the score rows of run index 1 and 2 of a held-out batch ({_n(rows, 'row')}) were read before its "
            f"confirmatory data were locked (apply {LATER_RUNS_OPTION}): analysis plan §2 reads them only after the "
            "lock")


def apply_limit(source: Path, rows: list[dict], heldout: bool, exported: int | None,
                later_runs: bool = False) -> tuple[int | None, str | None]:
    """(the run indices apply keeps: those below the limit, None for all; why). The export's limit (``exported``),
    and the lock of the confirmatory data over it (plan §2, as ``rescore.run_limit``): once ``lock.json`` gives R,
    the run indices below R at most; before the lock, a held-out source that holds run index 1 or 2 (a score row or
    an attempt, ``lock.later_runs``) gives run index 0 alone, whatever the export holds, unless ``later_runs``
    (beyond the plan: the export's limit, ``LIMIT_LATER_RUNS``)."""
    r = data_lock.lock_r(source)
    if r is not None:
        return (exported, LIMIT_EXPORT) if exported is not None and exported <= r else (r, LIMIT_LOCK)
    if heldout and (exported is None or exported > 1) and data_lock.later_runs(source, rows):
        return (exported, LIMIT_LATER_RUNS) if later_runs else (1, LIMIT_BEFORE_LOCK)
    return exported, (LIMIT_EXPORT if exported is not None else None)


def apply_scores(batch: str | Path, scores: str | Path, out: str | Path, *, s1: bool = False,
                 figures: bool = True, later_runs: bool = False) -> tuple[dict, list[dict]]:
    """Write the new batch folder ``out``: the batch's rows (run indices below the limit of ``apply_limit``: the
    export's, R of the lock at most, run index 0 alone for a held-out batch before its lock unless ``later_runs``,
    which is beyond the plan and listed under ``beyond_plan``) with full-data verdicts. Returns the content of
    ``fullscore.json`` and the new rows. Every check runs before anything is written; a folder only partly written
    is taken back."""
    source, out, scores = Path(batch), Path(out), Path(scores)
    _check_out(source, out)
    all_rows = load_rows(source)
    if (source / PROVENANCE).exists() or any("full_equal" in r for r in all_rows):
        raise FullScoreError(f"{source} is already scored on the full data; apply to the batch it came from")
    doc = json.loads(scores.read_text())
    if doc.get("format") != FORMAT:
        raise FullScoreError(f"{scores} is not a scores file of this tool ({FORMAT})")
    manifest = doc["manifest"]
    root, _ = scored_against(source)
    heldout = _batch_heldout(all_rows, source, out, root) or bool(manifest.get("heldout"))
    limit, limit_rule = apply_limit(source, all_rows, heldout, manifest.get("run_limit"), later_runs)
    rows = [r for r in all_rows if limit is None or r.get("run_index", 0) < limit]
    below = len(rows)
    rows = data_lock.without_after_lock(source, rows)      # from after the lock: not confirmatory data
    confirmatory = len(rows)
    if not rows:
        raise FullScoreError(f"no score rows in {source}" + (f" below run index {limit}" if limit is not None else ""))

    lacking = sum(any(f not in r for f in REQUIRED) for r in rows)
    if lacking:
        raise FullScoreError(f"{_n(lacking, 'row')} do not record the hidden patients' result apart from the demo's "
                             f"({', '.join(REQUIRED)}): rescore the batch first (python -m clinforma.eval.rescore "
                             f"{source} --out <new folder>) and apply to the rescored batch")
    runs, tasks, _ = _collect(rows, root)
    exported = {(r["label"], r["task_id"], r["run_index"]): r for r in manifest["runs"]}
    keys = ("run_id", "audited", "final", "pre_audit")
    changed = sum((r["label"], r["task_id"], r["run_index"]) not in exported
                  or any(exported[(r["label"], r["task_id"], r["run_index"])][k] != r[k] for k in keys) for r in runs)
    refs_changed = sum(manifest["tasks"].get(t, {}).get("reference") != v["reference"] for t, v in tasks.items())
    alts_changed = sum("alternatives" in manifest["tasks"].get(t, {})
                       and manifest["tasks"][t]["alternatives"] != v["alternatives"] for t, v in tasks.items())
    if changed or refs_changed or alts_changed:
        raise FullScoreError(f"{_n(changed, 'run')}, {_n(refs_changed, 'reference')} and the alternatives of "
                             f"{_n(alts_changed, 'task')} of the batch do not match the export the scores were "
                             "computed from: export, label and compare again")
    scored = doc["tasks"]
    unscored = sum(s not in scored.get(r["task_id"], {}).get("configs", {})
                   for r in runs for s in (r["final"], r["pre_audit"]) if s)
    unscored += sum(t not in scored for t in tasks)
    if unscored:
        raise FullScoreError(f"{_n(unscored, 'config')} of the batch {'has' if unscored == 1 else 'have'} no score in "
                             f"{scores}")
    no_ref = sorted(t for t in tasks if scored[t].get("reference_runs") is False)
    notes = list(doc.get(BEYOND_PLAN) or [])
    if limit_rule == LIMIT_LATER_RUNS:
        notes.append(later_runs_note(sum(r.get("run_index", 0) > 0 for r in rows)))
    if no_ref:                  # decided Dec 4 (review G1, rule e): the other tasks are applied, these left out
        kept = [(r, run) for r, run in zip(rows, runs) if r["task_id"] not in no_ref]
        if not kept:
            raise FullScoreError(f"the reference of every task of the batch ({_n(len(no_ref), 'task')}) did not run "
                                 "on the full data, so nothing could be compared with it: fix the tasks, then export, "
                                 "label and compare again")
        notes.append(reference_note(len(no_ref), len(rows) - len(kept)))
        rows, runs = [r for r, _ in kept], [run for _, run in kept]
        tasks = {t: v for t, v in tasks.items() if t not in no_ref}
    no_ref_rows = confirmatory - len(rows)

    new_rows = [full_row(r, run, scored[r["task_id"]]["configs"], s1,
                         alternatives="alternatives" in scored[r["task_id"]],
                         reference_pending=bool(scored[r["task_id"]].get("reference_pending")))
                for r, run in zip(rows, runs)]
    pending_runs = [{"label": cell(n)[0], "task_id": n["task_id"], "run_index": cell(n)[2]} for n in new_rows
                    if n["full_pending"] or n["full_pre_audit_pending"]]
    pending_alts = sum(bool(a.get("pending")) for t in tasks for a in scored[t].get("alternatives", {}).values())
    not_run = alternatives_not_run(scored, tasks)
    if heldout:                                  # a total: no task named
        known = [n for n in not_run.values() if n is not None]
        not_run = sum(known) if known else None
    changes = [{"label": cell(o)[0], "task_id": o["task_id"], "run_index": cell(o)[2], "demo": o.get("status"),
                "full": n["status"]} for o, n in zip(rows, new_rows) if o.get("status") != n["status"]]
    source_variant = ((rescore_info(source) or {}).get("variant") or {}).get("same_minute_free")
    meta = {k: doc.get(k) for k in ("format", "created", "code_commit", "attempt", "partial", "n_pending", "labels",
                                    "dataset", "export", "s1")}
    info = {
        "source": _shown(source),
        "applied_at": _now(),
        "git_commit": code_commit(),
        "heldout": heldout,
        "variant": "s1" if s1 else "strict",
        "source_same_minute_free": source_variant,
        "scores": {"file": _shown(scores), "sha256": hashlib.sha256(scores.read_bytes()).hexdigest(), **meta,
                   "full_data": fulldata.is_full_build(meta.get("dataset"))},
        "export_batch": manifest["batch"],
        "run_limit": limit,
        "run_limit_rule": limit_rule,
        "source_rows": len(all_rows),
        "duplicate_rows_dropped": len(read_rows(source)) - len(all_rows),
        "left_out": len(all_rows) - below,
        "left_out_after_lock": below - confirmatory,
        "reference_did_not_run": {"tasks": len(no_ref), "rows": no_ref_rows,
                                  "task_ids": [] if heldout else no_ref},   # held-out: no task named; counted only
        "rows": len(new_rows),
        "crosstab": _crosstab((cell(o)[0], o.get("status"), n["status"]) for o, n in zip(rows, new_rows)),
        "crosstab_pre_audit": _crosstab((cell(o)[0], o.get("pre_audit_status"), n["pre_audit_status"])
                                        for o, n in zip(rows, new_rows)),
        "changed": {f: n for f in DEMO_FIELDS
                    if (n := sum(f in o and o[f] != nw.get(f) for o, nw in zip(rows, new_rows)))},
        "status_changes": [] if heldout else changes,         # held-out: no task named; counted only
        "status_changes_count": len(changes),
        "alternatives_not_run": not_run,
        "not_copied": [name for name in NOT_COPIED if (source / name).is_file()],
        BEYOND_PLAN: notes,
        "partial": bool(pending_runs or pending_alts),
        "pending": {"rows": len(pending_runs), "alternatives": pending_alts,
                    "runs": [] if heldout else pending_runs},           # held-out: no task named; counted only
    }
    created = _first_missing(out)
    try:
        _write_batch(source, out, new_rows, info, limit, heldout, figures, leave_out=frozenset(no_ref))
    except BaseException:                       # an interrupt too: a half-built folder blocks the retry
        _discard(out, created)
        raise
    return info, new_rows


REPORT_WRITTEN = "summary.json and table.md"
REPORT_WAITS = ("waits for the lock: a held-out folder with run index 1 or 2 gets no table before its confirmatory "
                "data are locked (analysis plan §2); apply again once the batch is locked")
"""``fullscore.json``'s ``report``: whether apply wrote the folder's report (``report.write_report``)."""


def reference_note(tasks: int, rows: int) -> str:
    """The step ``fullscore.json`` lists under ``beyond_plan`` when apply leaves out the runs of tasks whose reference
    did not run on the full data (counts only: no task)."""
    one = tasks == 1
    return (f"the runs of {_n(tasks, 'task')} whose reference did not run on the full data ({_n(rows, 'row')}) are "
            f"left out of this folder, and every analysis leaves {'the task' if one else 'these tasks'} out: analysis "
            f"plan §13 counts such a reference as a defect of the task, corrected before the batch")


def _write_batch(source: Path, out: Path, rows: list[dict], info: dict, limit: int | None, heldout: bool,
                 figures: bool, leave_out: frozenset[str] = frozenset()) -> None:
    """The new folder: ``rows``, and of the runner's logs the records below ``limit`` and of no task in ``leave_out``
    (a note of the whole batch, which names no task, stays)."""
    def keep(r: dict) -> bool:
        return (limit is None or r.get("run_index", 0) < limit) and r.get("task_id") not in leave_out
    out.mkdir(parents=True, exist_ok=True)
    (out / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    for name in RUNNER_LOGS:
        records = data_lock.without_after_lock(source, [r for r in runner_records(source, name) if keep(r)])
        if records:
            (out / name).write_text("".join(json.dumps(r) + "\n" for r in records))
    config = _batch_config(source)
    if config is not None and limit is not None:
        config = {**config, "runs": min(int(config.get("runs") or limit), limit)}
        (out / "config.resolved.yaml").write_text(yaml.safe_dump(config, sort_keys=False))
    elif (source / "config.resolved.yaml").is_file():
        shutil.copyfile(source / "config.resolved.yaml", out / "config.resolved.yaml")
    if (source / RESCORE_INFO).is_file():       # how the demo-based and hidden fields were scored (task folders)
        shutil.copyfile(source / RESCORE_INFO, out / RESCORE_INFO)
    if (source / LOCK).is_file():               # the lock of the confirmatory data: the tables after it read it
        shutil.copyfile(source / LOCK, out / LOCK)
    # apply --later-runs before the lock: no table of run index 1 or 2 is built until the lock (report.write_report)
    waits = data_lock.needs_lock(out, heldout or is_heldout(rows, out), rows)
    info["report"] = REPORT_WAITS if waits else REPORT_WRITTEN
    (out / PROVENANCE).write_text(json.dumps(info, indent=1) + "\n")
    if not waits:
        write_report(out, order=label_order(config), per_task=not heldout, figures=figures)


def print_apply(info: dict, rows: list[dict], out: str | Path) -> None:
    """Per system: the full-data and the demo-based outcome, and the cross-table (counts only); for a development
    batch also the runs whose status changed."""
    print(f"applied the full-data scores ({info['variant']}) to {_n(info['rows'], 'row')} of {info['source']} "
          f"into {_shown(Path(out))}")
    ds = info["scores"].get("dataset") or {}
    print(f"full data: {ds.get('dataset_name')} {ds.get('dataset_version')}, {ds.get('n_shards')} shards; scores of "
          f"{info['scores'].get('created')}, code {info['scores'].get('code_commit')}")
    if not info["scores"].get("full_data"):
        print(f"these scores do not come from the accepted full build, {fulldata.described(fulldata.FULL_BUILD)}: "
              f"{_shown(Path(out))} is a preview, not a result")
    if info.get("partial"):
        p = info["pending"]
        print(f"warning: partial scores: {_n(p['rows'], 'row')} and {_n(p['alternatives'], 'alternative')} pending "
              "(their labels job waits for its repeat, analysis plan §9): a pending run counts as failed and never "
              f"as correct, and {_shown(Path(out))} is not a result until the repeat, compare --attempt 2 and apply "
              "again")
    if info["source_same_minute_free"] is not None and bool(info["source_same_minute_free"]) != (info["variant"] == "s1"):
        print(f"note: the demo-based values of the source rows were scored "
              f"{'with' if info['source_same_minute_free'] else 'without'} S1, the full-data ones "
              f"{'with' if info['variant'] == 's1' else 'without'} it")
    if info["left_out"]:
        print(f"{_n(info['left_out'], 'row')} at or above run index {info['run_limit']} left out "
              f"({info.get('run_limit_rule') or LIMIT_EXPORT})")
        if info.get("run_limit_rule") == LIMIT_BEFORE_LOCK:
            print(f"  apply {LATER_RUNS_OPTION} reads them too, beyond analysis plan §2, with a warning, and "
                  "fullscore.json records it")
    if info.get("run_limit_rule") == LIMIT_LATER_RUNS:
        print(f"warning: {next(n for n in info[BEYOND_PLAN] if n.startswith('the score rows of run index 1'))}; "
              "every tool stamps the folder, and its tables still wait for the lock (lock.json)")
    late = info.get("left_out_after_lock")
    if late:
        print(f"{_n(late, 'row')} from after the lock left out (analysis plan §2; lock.json): the rows of attempts "
              "that ended after the time of the lock or were made after it, and the rows scored after it (stamped "
              "after_lock), are outside the confirmatory data")
    no_ref = info.get("reference_did_not_run") or {}
    if no_ref.get("tasks"):
        one = no_ref["tasks"] == 1
        print(f"warning: the reference of {_n(no_ref['tasks'], 'task')} did not run on the full data: "
              f"{'its' if one else 'their'} {_n(no_ref['rows'], 'row')} are left out of {_shown(Path(out))}, and every "
              f"analysis leaves {'the task' if one else 'these tasks'} out (analysis plan §13: a defect of the task; "
              f"correct {'it' if one else 'them'}, then export, label, compare and apply again)"
              + (": " + ", ".join(no_ref["task_ids"]) if no_ref.get("task_ids") and not info["heldout"] else ""))
    by: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by[cell(r)[0]].append(r)
    order = label_order(_batch_config(Path(out))) or []
    for label in sorted(by, key=lambda lab: (order.index(lab) if lab in order else len(order), lab)):
        rs = by[label]
        full = Counter(r["status"] for r in rs)
        demo = Counter(r.get("demo_status") for r in rs)
        print(f"{label}: {_n(len(rs), 'run')}; full data: " + ", ".join(f"{full[s]} {s}" for s in STATUSES)
              + "; demo: " + ", ".join(f"{demo[s]} {s}" for s in STATUSES))
        cross = info["crosstab"].get(label, {})
        moved = [f"{old} -> {new} {n}" for old, d in cross.items() for new, n in d.items() if old != new]
        if moved:
            print(f"  demo -> full: {', '.join(moved)}")
    if not info["heldout"] and info["status_changes"]:
        print("status changed:")
        for c in info["status_changes"]:
            print(f"  {c['label']} {c['task_id']} r{c['run_index']}: {c['demo']} -> {c['full']}")
    not_run = info.get("alternatives_not_run")
    if isinstance(not_run, dict):
        known = {t: n for t, n in not_run.items() if n is not None}
        if known:
            print(f"alternatives that did not run on the full data: {sum(known.values())}"
                  + "".join(f"; {t} {n}" for t, n in known.items() if n))
    elif not_run is not None:
        print(f"alternatives that did not run on the full data: {not_run}")
    if info.get("not_copied"):
        print(f"not copied: {', '.join(info['not_copied'])}, computed from the source's demo-based statuses; compute "
              f"it on this folder: python -m clinforma.eval.coverage {out}")
    if info.get("report") == REPORT_WAITS:
        print(f"wrote scores.jsonl and {PROVENANCE}; the report (summary.json, table.md) {REPORT_WAITS}")
    else:
        print(f"wrote scores.jsonl, {PROVENANCE}, summary.json and table.md")


# ---------------------------------------------------------------------------
# References (development Mac): the task checks of plan §11 from a scores file
# ---------------------------------------------------------------------------

def _int(x) -> int | None:
    """A published count that is exact (an int), else None: "1-9" and None are not."""
    return x if isinstance(x, int) and not isinstance(x, bool) else None


def share_positive(n_positive, n_rows) -> float | None:
    """The share of positive rows from the published counts, to four decimals; None unless both are exact and there
    are rows. Computed on the Mac from what left the cluster, so it shows nothing the counts do not."""
    pos, rows = _int(n_positive), _int(n_rows)
    return round(pos / rows, 4) if pos is not None and rows else None


def _bounds(x) -> tuple[int, int] | None:
    """A published count as (lowest, highest) possible value: an exact count, "1-9", or a range a total is written
    as (``band``); None when it is withheld or missing."""
    if _int(x) is not None:
        return x, x
    m = re.fullmatch(r"(\d+)-(\d+)", x) if isinstance(x, str) else None
    return (int(m[1]), int(m[2])) if m else None


def share_text(n_positive, n_rows) -> str:
    """``share_positive`` as a percentage; with positives banded and rows exact, the bound "<= 9/rows"; with a count
    written as a range (``withhold_splits``), the lowest and the highest share the counts allow."""
    share = share_positive(n_positive, n_rows)
    if share is not None:
        return f"{share:.2%}"
    if n_positive == SMALL and _int(n_rows):
        return f"<= {9 / n_rows:.2%}"
    pos, rows = _bounds(n_positive), _bounds(n_rows)
    if pos is None or rows is None or rows[0] < 10:          # banded rows: no share worth giving
        return "-"
    return f"{pos[0] / rows[1]:.2%} to {min(1.0, pos[1] / rows[0]):.2%}"


def _one_label(e: dict) -> bool | None:
    """Whether a config's rows have one label only; from ``one_label``, or for an older scores file from exact
    counts (None when the banded counts cannot tell)."""
    if "one_label" in e:
        return e["one_label"]
    pos, rows = _int(e.get("n_positive")), _int(e.get("n_rows"))
    if rows == 0:
        return False
    if pos == 0:
        return True
    return pos == rows if pos is not None and rows is not None else None


def _reference_size(sha: str, e: dict) -> dict:
    if e.get("pending"):
        return {"sha": sha, "runs": None, "pending": True}
    if not e.get("runs"):
        return {"sha": sha, "runs": False, "error_type": e.get("error_type")}
    splits = e.get("splits") or {}
    return {"sha": sha, "runs": True, "n_rows": e.get("n_rows"), "n_subjects": e.get("n_subjects"),
            "n_positive": e.get("n_positive"), "n_positive_train": (splits.get("train") or {}).get("n_positive"),
            "share_positive": share_positive(e.get("n_positive"), e.get("n_rows")), "one_label": _one_label(e),
            "no_rows": e.get("n_rows") == 0, "splits": splits}


def _second_reference(mt: dict, configs: dict[str, dict]) -> dict | None:
    """The second reference against the reference; None when the export did not take second references (a batch's).
    Its counts are None where the scores file withholds them (``comparison_withheld``); under S1 only whether it gives
    the reference's rows."""
    if "second_reference" not in mt:
        return None
    sha = mt["second_reference"]
    if not sha:
        return {"exists": False}
    e = configs.get(sha) or {}
    if e.get("pending"):
        return {"exists": True, "sha": sha, "runs": None, "pending": True}
    if not e.get("runs"):
        return {"exists": True, "sha": sha, "runs": False, "error_type": e.get("error_type")}
    return {"exists": True, "sha": sha, "runs": True, "equal": e.get("equal"), "equal_s1": e.get("equal_s1"),
            "comparison_withheld": e.get("comparison_withheld"), "n_only_reference": e.get("n_only_reference"),
            "n_only_second": e.get("n_only_config"), "n_label_differs": e.get("n_label_differs")}


def _alternative_check(a: dict) -> dict:
    """An alternative as refs reports it: whether it runs and gives the reference's rows (no size: the scores file
    writes none for a config that is not the task's reference)."""
    if a.get("pending"):
        return {"sha": a.get("sha"), "runs": None, "pending": True, "changes_no_row": None}
    if not a.get("runs"):
        return {"sha": a.get("sha"), "runs": False, "error_type": a.get("error_type"), "changes_no_row": None}
    return {"sha": a.get("sha"), "runs": True, "equal": a.get("equal"), "equal_s1": a.get("equal_s1"),
            "changes_no_row": a.get("equal")}


def references_report(doc: dict, scores: Path | None = None, out: Path | None = None) -> dict:
    """The task checks of plan §11 from a scores file alone: per task the reference's size on the full data (rows,
    subjects, positives, positives in the train split, share positive, one label only), whether the second reference
    exists, runs and gives the reference's rows (else the rows only one side has and the label changes, where the
    scores file writes them), and per alternative whether it runs and whether it gives the reference's rows. An
    alternative that does is flagged (``changes_no_row``): its other answer changes no row on the full data, so no
    question about it can matter there. ``counts`` holds the totals a held-out set may show."""
    manifest = doc.get("manifest") or {}
    tasks = {}
    for t in sorted(doc["tasks"]):
        st, mt = doc["tasks"][t], manifest.get("tasks", {}).get(t, {})
        configs = st.get("configs") or {}
        tasks[t] = {"folder": mt.get("folder"),
                    "reference": _reference_size(st["reference"], configs.get(st["reference"]) or {}),
                    "second_reference": _second_reference(mt, configs),
                    "alternatives": ({k: _alternative_check(a) for k, a in st["alternatives"].items()}
                                     if "alternatives" in st else None)}
    refs = [v["reference"] for v in tasks.values()]
    seconds = [v["second_reference"] for v in tasks.values() if v["second_reference"] and
               v["second_reference"]["exists"]]
    alts = [a for v in tasks.values() for a in (v["alternatives"] or {}).values()]
    counts = {
        "tasks": len(tasks),
        "references_ran": sum(r["runs"] is True for r in refs),
        "references_not_run": sum(r["runs"] is False for r in refs),
        "references_pending": sum(bool(r.get("pending")) for r in refs),
        "references_no_rows": sum(bool(r.get("no_rows")) for r in refs),
        "references_one_label": sum(r.get("one_label") is True for r in refs),
        "second_references": len(seconds),
        "second_references_not_run": sum(s["runs"] is False for s in seconds),
        "second_references_pending": sum(bool(s.get("pending")) for s in seconds),
        "references_differ": sum(s.get("equal") is False for s in seconds),
        "references_differ_s1": sum(s.get("equal_s1") is False for s in seconds),
        "alternatives": len(alts),
        "alternatives_not_run": sum(a["runs"] is False for a in alts),
        "alternatives_pending": sum(bool(a.get("pending")) for a in alts),
        "alternatives_equal_reference": sum(a["changes_no_row"] is True for a in alts),
    }
    heldout = bool(manifest.get("heldout") or (doc.get("export") or {}).get("heldout")
                   or (out is not None and "heldout" in Path(out).name)
                   or (manifest.get("task_root") and "heldout" in Path(manifest["task_root"]).parts))
    meta = {k: doc.get(k) for k in ("created", "code_commit", "attempt", "partial", "n_pending", BEYOND_PLAN,
                                    "labels", "dataset", "s1", "withheld")}
    return {
        "note": REFS_NOTE_HELDOUT if heldout else REFS_NOTE_DEV,
        "format": REFS_FORMAT,
        "created": _now(),
        "heldout": heldout,
        "scores": {"file": _shown(scores) if scores is not None else None,
                   "sha256": hashlib.sha256(scores.read_bytes()).hexdigest() if scores is not None else None, **meta},
        "export": doc.get("export"),
        "counts": counts,
        "tasks": tasks,
    }


def references_lines(report: dict) -> list[str]:
    """The totals, as the terminal shows them for any task set."""
    c, ds = report["counts"], (report["scores"].get("dataset") or {})
    lines = [f"references on the full data ({ds.get('dataset_name')} {ds.get('dataset_version')}, "
             f"{ds.get('n_shards')} shards; compare attempt {report['scores'].get('attempt') or 1}): "
             f"{_n(c['tasks'], 'task')}",
             f"references: {c['tasks']}; ran: {c['references_ran']}; did not run: {c['references_not_run']}; with no "
             f"rows: {c['references_no_rows']}; with one label only (no positive, or no negative): "
             f"{c['references_one_label']}"]
    head = [f"beyond the analysis plan, as asked for: {note}" for note in report["scores"].get(BEYOND_PLAN) or []]
    if report["scores"].get("partial"):
        head.append(f"PARTIAL: {report['scores'].get('n_pending')} configs of the scores file are pending (their "
                    "labels job waits for the repeat, analysis plan §9): references "
                    f"{c.get('references_pending', 0)}, second references {c.get('second_references_pending', 0)}, "
                    f"alternatives {c.get('alternatives_pending', 0)}")
    lines = head + lines
    if any(v["second_reference"] is not None for v in report["tasks"].values()):
        lines.append(f"second references (reference_g.yaml): {c['second_references']}; ran: "
                     f"{c['second_references'] - c['second_references_not_run']}; did not run: "
                     f"{c['second_references_not_run']}; differ from the reference: {c['references_differ']} (under "
                     f"S1: {c['references_differ_s1']})")
    else:
        lines.append("second references: not exported (export --tasks takes them)")
    lines.append(f"alternatives: {c['alternatives']}; did not run: {c['alternatives_not_run']}; give the reference's "
                 f"rows (their other answer changes no row on the full data): {c['alternatives_equal_reference']}")
    return lines


def _yes(x) -> str:
    return "-" if x is None else ("yes" if x else "no")


def _v(x) -> str:
    return "-" if x is None else str(x)


def references_markdown(report: dict) -> str:
    """``references.md``: its first line says who may read it; then the totals and three tables."""
    s = report["scores"]
    out = [report["note"], "", "# References on the full data", "",
           f"Scores file {s.get('file')} (sha256 {str(s.get('sha256'))[:12]}, made {s.get('created')}, code "
           f"{s.get('code_commit')}). Counts from 1 to 9 are written \"1-9\"; a total whose train count is 10 or "
           "more and whose part outside train is from 1 to 9 is the range of its values (\"2001-2009\"); share "
           "positive comes from the counts. Only the references' sizes are written. A second reference's counts are "
           "withheld when a count of it or of its comparison with the reference is from 1 to 9 (the scores file "
           "says why under withheld); under S1 only whether it gives the reference's rows.",
           "", *[f"- {line}" for line in references_lines(report)], "", *references_tables(report)]
    return "\n".join(out) + "\n"


def references_tables(report: dict) -> list[str]:
    """Per task: the reference's size, the second reference against it, and each alternative."""
    out = ["## References", "",
           "| Task | Runs | Rows | Subjects | Positives | Positives in train | Share positive | One label only |",
           "|---|---|---|---|---|---|---|---|"]
    for t, v in report["tasks"].items():
        r = v["reference"]
        if r.get("pending"):
            out.append(f"| {t} | pending | - | - | - | - | - | - |")
            continue
        if not r["runs"]:
            out.append(f"| {t} | no ({r.get('error_type')}) | - | - | - | - | - | - |")
            continue
        out.append(f"| {t} | yes | {_v(r['n_rows'])} | {_v(r['n_subjects'])} | {_v(r['n_positive'])} | "
                   f"{_v(r['n_positive_train'])} | {share_text(r['n_positive'], r['n_rows'])} | "
                   f"{_yes(r['one_label'])} |")
    out += ["", "## Second references (reference_g.yaml)", "",
            "| Task | Present | Runs | Gives the reference's rows | Rows only the reference has | Rows only the second "
            "has | Label changes | Gives them under S1 (spans left out) |", "|---|---|---|---|---|---|---|---|"]
    for t, v in report["tasks"].items():
        g = v["second_reference"]
        if g is None or not g["exists"]:
            out.append(f"| {t} | {'not exported' if g is None else 'no'} | - | - | - | - | - | - |")
        elif g.get("pending"):
            out.append(f"| {t} | yes | pending | - | - | - | - | - |")
        elif not g["runs"]:
            out.append(f"| {t} | yes | no ({g.get('error_type')}) | - | - | - | - | - |")
        else:
            counts = (g["n_only_reference"], g["n_only_second"], g["n_label_differs"])
            cells = " | ".join("withheld" if g.get("comparison_withheld") else _v(x) for x in counts)
            out.append(f"| {t} | yes | yes | {_yes(g['equal'])} | {cells} | {_yes(g['equal_s1'])} |")
    out += ["", "## Alternatives", "", "| Task | Key | Runs | Gives the reference's rows | Flag |", "|---|---|---|---|---|"]
    for t, v in report["tasks"].items():
        for k, a in (v["alternatives"] or {}).items():
            if a.get("pending"):
                out.append(f"| {t} | {k} | pending | - | its labels job waits for the repeat |")
                continue
            if not a["runs"]:
                out.append(f"| {t} | {k} | no ({a.get('error_type')}) | - | does not run on the full data |")
                continue
            flag = "its other answer changes no row on the full data" if a["changes_no_row"] else ""
            out.append(f"| {t} | {k} | yes | {_yes(a['equal'])} | {flag} |")
    return out


def _json_with_note(obj: dict) -> str:
    """JSON whose first line holds its ``note``, so that the file says on its first line who may read it."""
    body = json.dumps({k: v for k, v in obj.items() if k != "note"}, indent=1)
    return '{"note": ' + json.dumps(obj["note"]) + ",\n" + body[2:] + "\n"


def write_references(scores: str | Path, out: str | Path) -> dict:
    """``refs``: read the scores file only and write ``references.json`` and ``references.md`` into ``out``."""
    scores, out = Path(scores), Path(out)
    doc = json.loads(scores.read_text())
    if doc.get("format") != FORMAT:
        raise FullScoreError(f"{scores} is not a scores file of this tool ({FORMAT})")
    report = references_report(doc, scores, out)
    out.mkdir(parents=True, exist_ok=True)
    (out / REFS_JSON).write_text(_json_with_note(report))
    (out / REFS_MD).write_text(references_markdown(report))
    return report


def print_references(report: dict, out: str | Path) -> None:
    """Totals only for a held-out task set; for development tasks also the tables."""
    for line in references_lines(report):
        print(line)
    if not report["heldout"]:
        print("\n" + "\n".join(references_tables(report)) + "\n")
    print(f"wrote {Path(out) / REFS_JSON} and {REFS_MD}"
          + (" (for Howie: held-out per-task values)" if report["heldout"] else ""))


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

def write_error(path: Path | None, err: FullScoreError) -> None:
    """Write why a labels or compare call refused (or asks for the repeat) to ``path`` (``--error-file``): guard.py
    keeps the job's output private and records no message, so the reason is read here. A FullScoreError's message
    names counts, folders and config shas only, never a row of data; no other error is ever written."""
    if path is None:
        return
    text = f"{type(err).__name__}: {err}\n"
    if isinstance(err, RepeatNeeded) and err.path is not None:
        text += f"The repeat: {err.path}\n"
    _write_text(path, text)


def _is_heldout_batch(path: str | Path) -> bool:
    try:
        return _batch_heldout(load_rows(path), Path(path))
    except Exception:
        return True                                      # when in doubt, show counts only


def _is_heldout_scores(scores: str | Path, out: str | Path) -> bool:
    try:
        return references_report(json.loads(Path(scores).read_text()), out=Path(out))["heldout"]
    except Exception:
        return True                                      # when in doubt, show counts only


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m clinforma.eval.fullscore", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="step", required=True)
    e = sub.add_parser("export", help="the configs of a batch and its tasks' references and alternatives, or (--tasks) "
                                      "the references of a task root; each text once (no data)")
    e.add_argument("batch", nargs="?", help="the batch folder, e.g. results/eval/<name> (it is only read)")
    e.add_argument("--tasks", metavar="DIR", help="references-only mode, instead of a batch: every task folder in DIR "
                                                  "(one with request.md) gives reference.yaml, reference_g.yaml and "
                                                  "its alternatives")
    e.add_argument("--out", required=True, help="a new or empty folder for configs/ and manifest.json")
    e.add_argument("--runs", type=int, metavar="N", help="only run indices below N (a batch only)")
    e.add_argument(LATER_RUNS_OPTION, action="store_true",
                   help="before the lock of a held-out batch, export run index 1 and 2 too (below --runs, if given): "
                        "beyond analysis plan §2, with a warning, and the scores file records it")
    lab = sub.add_parser("labels", help="run every config on every shard; resumable; rows stay in WORK")
    c = sub.add_parser("compare", help="the scores file: every config against its task's reference, aggregates only")
    for p in (lab, c):
        p.add_argument("--meds-root", required=True, help="MEDS dataset root (holds data/<split>/*.parquet)")
        p.add_argument("--export", required=True, help="the export folder (configs/ and manifest.json)")
        p.add_argument("--work", required=True, help="a folder outside the repository for the rows; never copied off")
        p.add_argument("--error-file", metavar="FILE",
                       help="where a refusal (exit code 2) or the repeat (exit code 3) writes its message: counts, "
                            "folders and config shas only, since guard.py keeps the job's output private; removed "
                            "when the call starts, and not written for any other error")
    lab.add_argument("--workers", type=int, default=1, help="config-shard pairs labelled in parallel")
    lab.add_argument("--only", nargs="+", metavar="SHA", help="only the configs whose sha starts with these")
    lab.add_argument("--slice", type=parse_slice, metavar="I/N", help="every N-th config of the sorted shas from the "
                                                                       "I-th on (0 <= I < N): one Slurm array task")
    lab.add_argument("--attempt", type=int, default=1, metavar="N",
                     help="1, or 2 for the repeat that compare asks for (recorded per config); 3 or more is a "
                          "further try beyond analysis plan §9, which repeats the labels job once: allowed with a "
                          "warning, and the scores file records it")
    lab.add_argument("--relabel", action="store_true",
                     help="label again the configs that the repeat has labelled and that analysis plan §9 leaves as "
                          "the repeat left them (a config that stopped twice, say): beyond the plan, with a warning; "
                          "each is recorded and the scores file says how many")
    c.add_argument("--out", required=True, help="the scores file to write (full_scores.json)")
    c.add_argument("--attempt", type=int, default=1, metavar="N",
                   help="1 (default) for the first compare, 2 after the repeat. At any attempt, configs whose labels "
                        "job stopped for memory, time or the file system and that the repeat has not labelled are "
                        "pending in a partial scores file, with exit code 3 and the repeat; once the repeat has "
                        "labelled them, such a config does not run. 3 or more is beyond analysis plan §9: allowed "
                        "with a warning and recorded; below 1 is refused (exit code 2)")
    c.add_argument("--name", help="the NAME the jobs were submitted with, for the repeat (default: the folder of "
                                  "--out)")
    c.add_argument("--stopped-twice-pending", action="store_true",
                   help="leave the configs whose labels job stopped twice pending (a partial scores file) instead of "
                        "counting them as not running: beyond analysis plan §9, with a warning, and recorded under "
                        "beyond_plan")
    r = sub.add_parser("refs", help="the references' sizes, second references and alternatives on the full data, "
                                    "from a scores file alone (plan §11, task checks)")
    r.add_argument("--scores", required=True, help="the scores file compare wrote")
    r.add_argument("--out", required=True, help="the folder for references.json and references.md")
    a = sub.add_parser("apply", help="a copy of the batch whose verdicts come from the full data")
    a.add_argument("batch", help="the batch folder the export was made from (or a rescored copy of it)")
    a.add_argument("--scores", required=True, help="the scores file compare wrote")
    a.add_argument("--out", required=True, help="a new or empty folder for the new batch")
    a.add_argument("--s1", action="store_true", help="compare without the rows of the same-minute spans (S1)")
    a.add_argument(LATER_RUNS_OPTION, action="store_true",
                   help="before the lock of a held-out batch, read the score rows of run index 1 and 2 that the export "
                        "holds too: beyond analysis plan §2, with a warning, and fullscore.json records it")
    args = ap.parse_args(argv)

    error_file = Path(args.error_file) if getattr(args, "error_file", None) else None
    if error_file is not None:
        error_file.unlink(missing_ok=True)
    if args.step in ("labels", "compare"):
        try:
            _outside_repository(args.work)
        except FullScoreError as err:
            write_error(error_file, err)
            ap.error(str(err))
    if args.step == "export" and (args.batch is None) == (args.tasks is None):
        ap.error("export takes a batch folder or --tasks DIR (references only), and not both")
    if args.step == "export" and args.tasks is not None and (args.runs is not None or args.later_runs):
        ap.error("--runs and --later-runs take the runs of a batch; --tasks exports no run")
    if args.step == "export" and args.tasks is not None:
        heldout = task_root_heldout(args.tasks)
    elif args.step == "refs":
        heldout = _is_heldout_scores(args.scores, args.out)
    else:
        heldout = args.step in ("export", "apply") and _is_heldout_batch(args.batch)
    try:
        if args.step == "export":
            manifest = (export_references(args.tasks, args.out) if args.tasks is not None
                        else export(args.batch, args.out, args.runs, later_runs=args.later_runs))
            print_export(manifest, args.out)
        elif args.step == "labels":
            make_rows(args.meds_root, args.export, args.work, only=args.only, part=args.slice, workers=args.workers,
                      attempt=args.attempt, relabel=args.relabel)
        elif args.step == "compare":
            compare(args.meds_root, args.export, args.work, args.out, attempt=args.attempt, name=args.name,
                    stopped_twice_pending=args.stopped_twice_pending)
        elif args.step == "refs":
            print_references(write_references(args.scores, args.out), args.out)
        else:
            info, rows = apply_scores(args.batch, args.scores, args.out, s1=args.s1, later_runs=args.later_runs)
            print_apply(info, rows, args.out)
    except RepeatNeeded as need:
        print(repeat_message(need))
        write_error(error_file, need)
        return REPEAT_EXIT
    except FullScoreError as err:
        print(f"error: {err}", file=sys.stderr)
        write_error(error_file, err)
        return 2
    except Exception as err:
        if not heldout:
            raise
        print(f"error: {type(err).__name__}; the details are not shown for a held-out batch", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
