"""Error analysis: one category for every wrong run, from the hidden patients its final config fails.

A failing hidden patient points at decision points (plan §11). A must-ask decision is implicated when the run's
rows differ from the expected rows on a hidden patient that *shows* it: one to which ``reference.yaml`` and
``alternatives/<key>.yaml`` give different rows (``scorer.showing_patients``). The tags of the patients
(``probes`` in ``timelines.yaml``) are used for the other decisions only (and for a must-ask decision whose
alternative does not run). Each failing key gets one cause:

- ``missed_question``: the request leaves the decision open (``must_ask``) and the run got no answer for it, while
  every question the run asked was matched to some other decision (or it asked none);
- ``asked_unmatched``: the request leaves the decision open and the run got no answer for it, but the run asked at
  least one question whose key matched nothing in the hidden spec. The simulated user answers such a question
  with "No preference", whatever it is about, so the run may have asked about this decision under a key that
  could not be matched. Whether it did is not judged here: that takes reading the question;
- ``answer_not_applied``: the run got the decision's answer and the config still gets it wrong. A must-ask
  decision counts as answered when a question matched its key or another key whose note carries the same
  sentence (``eval/decisions.py``); any other decision when a question matched its key;
- ``answer_withheld``: the run asked in that sense, but its simulated user withheld every answer (the no-answers
  ablation, ``user: no-answers`` in the score row), so the config could only use the usual definition;
- ``settled_wrong``: the system did not ask, and the request settled the decision or the usual definition was
  intended, yet the config gets it wrong.

A patient that stands for several decision points (it shows several, or it is tagged with several) implicates all
of them only if none of them is already implicated by a failing patient that stands for it alone; otherwise that
key explains the patient. Keys implicated only through such shared patients are listed as ``shared``.

A wrong run's category is the first that applies: ``failed`` (no config, one that does not run, or a run that ended
in a system failure, which plan §9 counts as incorrect whatever its last config earned), ``missed_question``,
``asked_unmatched``, ``answer_not_applied``, ``answer_withheld``, ``settled_wrong``, ``full_data_only`` (wrong only
beyond the hidden patients: every hidden patient passes and the rows on the full data differ from the reference's),
``demo_only`` (every hidden patient passes but the demo rows differ from the reference's: a code set or criterion
the hidden patients do not probe), ``other``.

Which correctness a row holds (plan §3). A row of a folder that ``fullscore apply`` wrote carries ``full_equal``: its
status is the full data's, and so is its "runs" (a config that runs on the demo and not on the full data failed).
On such a row a run that runs and passes every hidden patient is wrong only on the full data: ``full_data_only``;
``demo_only`` is for folders scored on the demo data. The record of a full-data row also carries ``full_variant``
and the counts of its rows on the full data under that variant (``full_n_only_reference``, ``full_n_only_config``,
``full_n_label_differs``; null where the scores file withholds them, which ``full_comparison_withheld`` says, and
under S1; "1-9" from an older scores file), and ``demo_status``, the status the demo data gave: the status this
analysis finds again is the demo's, so the stale-row check compares it with that one.

    python -m clinforma.eval.errors results/eval/<name> [--per-run] [--allow-missing] [--demo-preview]

writes ``error_analysis.md`` and ``error_counts.json`` next to the batch's ``scores.jsonl``, and for a development
batch also ``error_analysis.jsonl`` (one line per wrong run). ``error_counts.json`` is the aggregate: the wrong runs
per run index, system and category, the failing decision points with their causes, and the notes; it names no task
and no run, and it is what the slides read (``eval/slides.py``). It never writes ``errors.jsonl`` or ``errors.md``:
``errors.jsonl`` is the batch runner's crash log. (Batches analysed before these outputs were renamed still hold an
older copy of this analysis under the old names.) The batch is read one row per run, the last attempt of each
(``eval/rows.py``), and the runs analysed are those that confirm counts (``confirm.counted_rows``, plan §2 and §9):
run indices below R (the lock's, else the largest R whose cells are all settled), only the task and run index pairs
that every system has, and each crashed cell (``crash_system``, without a score row) as a run of the category
``failed``, whatever its config, without its saved state being read. ``error_counts.json`` (``selection``) and
``error_analysis.md`` say how many runs were left out; a batch without one label per system (an ablation) is
analysed row by row, as before. Each final config is
evaluated against the task folder as it is now; when that gives a run another status than its score row holds, a
note says how many such rows there are, and the batch should be rescored first (``eval/rescore.py``). A rescored
batch is analysed the way it was scored: with the task folders and the demo spans its ``rescore.json`` names.

The analysis needs the saved state of every wrong run (``results/runs/<run_id>/state.json``). When one is missing
it stops and writes nothing. ``--allow-missing`` goes on instead: the wrong runs that have a state are analysed,
and each of the others is counted under a category of its own, ``no_saved_state``, with a note that says how many
there are. A system's wrong runs then still add up, and no run is given a cause that was not looked at.

A held-out batch (and a batch that was rescored as one) gives counts only (CLAUDE.md hard rule 2): it prints the
counts per category, and what it writes into the batch folder, which may be committed, names no task and no run
(``error_analysis.md`` without the per-run table, and ``error_counts.json``). Every wrong run with its task, and
for a full-data row its banded counts, is written only with ``--per-run``, which also prints it, and only into the
batch folder's ``logs/`` (``error_analysis.jsonl`` and ``error_analysis.md`` there), which git ignores
(``results/eval/*/logs/``); what it prints and that ``.md`` start with ``HELDOUT_LINE``: they are for Howie's
eyes.

The lock of the confirmatory data comes first (plan §2, ``eval/lock.py``), before anything is analysed: a held-out
folder that holds run index 1 or 2 is refused until it has a ``lock.json`` that gives R (``lock.needs_lock``; the
message says how to lock), and once it has one, the rows of run index R or more are left out
(``lock.confirmatory_rows``). Then the folder goes through ``fulldata.check``. A held-out folder that is not scored
on the full data is refused (the message names the commands that score it), unless ``--demo-preview`` is given. A
preview (that, or a
development batch on the demo data) starts what it prints and ``error_analysis.md`` with ``fulldata.PREVIEW_STAMP``
(after ``HELDOUT_LINE`` where there is one), and ``error_counts.json`` and every record in
``error_analysis.jsonl`` start with ``preview``: the stamp, or None on the full data.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

from clinforma.eval import confirm as cf
from clinforma.eval import lock as data_lock
from clinforma.eval.check_task import TaskFolder, load_task
from clinforma.eval.fulldata import FULL_FIELD, PREVIEW_OPTION, DemoPreviewRefused, check
from clinforma.eval.rows import is_heldout, library_messages_silenced, load_rows, rescore_info
from clinforma.eval.scorer import (
    Span,
    evaluate_config,
    prepare,
    question_credit,
    same_minute_spans,
    showing_patients,
)
from clinforma.paths import REPO_ROOT, runs_dir

NO_STATE = "no_saved_state"
"""The category of a wrong run that could not be analysed (``--allow-missing``): it says nothing about the config."""
FULL_ONLY = "full_data_only"
"""The category of a run on the full data that runs, passes every hidden patient and is wrong (plan §3, §11)."""
CATEGORIES = ("failed", "missed_question", "asked_unmatched", "answer_not_applied", "answer_withheld", "settled_wrong",
              FULL_ONLY, "demo_only", "other", NO_STATE)
CAUSES = ("missed_question", "asked_unmatched", "answer_not_applied", "answer_withheld", "settled_wrong")

DESCRIPTIONS = {
    "failed": "no config, a config that does not run, or a run that ended in a system failure (plan §9)",
    "missed_question": "a decision the request left open got no answer, and every question the run asked was "
                       "matched to another decision (or it asked none)",
    "asked_unmatched": "a decision the request left open got no answer, and the run asked at least one question "
                       "that matched no decision of the hidden spec (what that question was about is not judged)",
    "answer_not_applied": "the run got the decision's answer, but the config does not follow it",
    "answer_withheld": "the system asked, but the simulated user gave no answer (no-answers ablation)",
    "settled_wrong": "a decision the request settled (or the usual one) is wrong in the config",
    FULL_ONLY: "wrong only beyond the hidden patients: every hidden patient passes, but the rows on the full data "
               "differ from the reference's",
    "demo_only": "every hidden patient passes, but the demo rows differ (code sets or criteria)",
    "other": "hidden rows differ outside the tagged patients",
    NO_STATE: "the run has no saved state, so its final config was not analysed (--allow-missing)",
}

ANALYSIS_JSONL = "error_analysis.jsonl"
ANALYSIS_MD = "error_analysis.md"
COUNTS_JSON = "error_counts.json"
"""The aggregate of the analysis (``counts_record``); every batch gets it, and the slides read it."""
LOGS = "logs"
"""The batch folder's ``logs/``, which git ignores (``results/eval/*/logs/``): the only place where the per-run
analysis of a held-out batch is written (``--per-run``)."""
HELDOUT_LINE = ("For Howie's eyes: every wrong run of a held-out batch, with its task (CLAUDE.md hard rule 2). It is "
                "written only into the batch folder's logs/, which git ignores; error_counts.json and error_analysis.md "
                "in the batch folder give the counts.")
FULL_COUNTS = ("full_n_only_reference", "full_n_only_config", "full_n_label_differs")
"""The counts of a full-data row that its record carries: rows only the reference has, rows only the config has,
and shared keys with another label (``fullscore`` compare; withheld when one of the comparison's counts is from 1 to
9, ``full_comparison_withheld``)."""
SMALL = "1-9"
SYSTEM_ERROR = "system_error"
CRASH_SYSTEM = "crash_system"
"""The class of a crashed cell: the run stopped without a score row. ``confirm`` scores it from its saved state,
else counts a placeholder (``confirm.crash_placeholder``); either is a failed, incorrect run (plan §9)."""


class AnalysisError(Exception):
    """The analysis cannot be made. The message gives counts and folders only, so it is shown for any batch."""


def key_causes(failing_keys: set[str], must_ask: set[str], asked: set[str], answered: bool = True,
               unmatched: bool = False) -> dict[str, str]:
    """The cause of each failing key.

    ``asked`` holds the hidden-spec keys whose answer the run received: the scorer's matches, and the must-ask
    keys credited through a key that carries their sentence. ``answered`` is False for a run whose simulated user
    withheld every answer (the no-answers ablation). ``unmatched`` is True when the run asked at least one
    question that matched no hidden-spec key: an open decision that got no answer is then ``asked_unmatched``,
    because that question may have been about it.
    """
    out = {}
    for k in sorted(failing_keys):
        if k in asked:
            out[k] = "answer_not_applied" if answered else "answer_withheld"
        elif k in must_ask:
            out[k] = "asked_unmatched" if unmatched else "missed_question"
        else:
            out[k] = "settled_wrong"
    return out


def implicated_keys(failing: list[int], probes: dict[int, set[str]]) -> tuple[set[str], set[str]]:
    """Decision points behind the failing patients, and those implicated only through multi-key patients."""
    alone = {k for sid in failing if len(probes.get(sid, ())) == 1 for k in probes[sid]}
    keys, shared = set(alone), set()
    for sid in failing:
        ks = probes.get(sid, set())
        if len(ks) > 1 and not ks & alone:
            keys |= ks
            shared |= ks - alone
    return keys, shared


def patient_keys(task: TaskFolder, showing: dict[str, frozenset[int] | None]) -> dict[int, set[str]]:
    """Per hidden patient, the decision points it stands for: the must-ask decisions it shows, and its tags for
    every other decision (and for a must-ask decision whose alternative did not run, None in ``showing``)."""
    by_patients = {k: v for k in (m.key for m in task.must_ask) if (v := showing.get(k)) is not None}
    return {p.subject_id: (set(p.probes) - set(by_patients)) | {k for k, v in by_patients.items() if p.subject_id in v}
            for p in task.timelines.patients}


def failing_keys(task: TaskFolder, failing: list[int],
                 showing: dict[str, frozenset[int] | None] | None = None) -> tuple[set[str], set[str]]:
    """The decision points behind the failing hidden patients (``patient_keys``, read by ``implicated_keys``), and
    those implicated only through patients that stand for several. ``showing`` defaults to
    ``scorer.showing_patients``."""
    if not failing:
        return set(), set()
    if showing is None:
        showing = showing_patients(task) if task.must_ask else {}
    return implicated_keys(failing, patient_keys(task, showing))


def band(n: int | str | None) -> int | str | None:
    """A count as the full-data scores give it: from 1 to 9 as the string "1-9", else as it is."""
    return SMALL if isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= 9 else n


def run_category(runs: bool, causes: dict[str, str], hidden_equal: bool | None, demo_equal: bool | None,
                 full_equal: bool | None = None) -> str:
    """The first category that applies (module docstring). ``full_equal`` is the full-data verdict of a row that
    ``fullscore apply`` wrote (None on a folder scored on the demo data): then the demo rows decide nothing."""
    if not runs:
        return "failed"
    for c in CAUSES:
        if c in causes.values():
            return c
    if hidden_equal and full_equal is False:
        return FULL_ONLY
    if hidden_equal and demo_equal is False and full_equal is None:
        return "demo_only"
    return "other"


def full_fields(row: dict) -> dict:
    """What the record of a full-data row carries from it (module docstring); {} for a row scored on the demo data.
    The counts are those of the variant the row was scored under (``full_variant``: strict, or s1)."""
    if FULL_FIELD not in row:
        return {}
    sfx = "_s1" if row.get("full_variant") == "s1" else ""
    return {"full_variant": row.get("full_variant"), "demo_status": row.get("demo_status"),
            "full_comparison_withheld": None if sfx else row.get("full_comparison_withheld"),
            **{k: band(row.get(k + sfx)) for k in FULL_COUNTS}}


def _full_equal(row: dict) -> bool | None:
    """The row's full-data verdict under its variant; None for a row scored on the demo data."""
    if FULL_FIELD not in row:
        return None
    return row.get("full_equal_s1") if row.get("full_variant") == "s1" else row.get(FULL_FIELD)


def system_failure(row: dict) -> bool:
    """The run ended in a system failure: incorrect, whatever its last config earned (plan §9). A crashed cell
    (``CRASH_SYSTEM``) is one too, as confirm counts them (``confirm.SYSTEM_FAILURE_CLASSES``)."""
    return row.get("failure_class") in cf.SYSTEM_FAILURE_CLASSES


def crashed(row: dict) -> dict:
    """The record of a crashed cell (``CRASH_SYSTEM``, plan §9): ``failed``, whatever its config, as confirm counts
    it. Its config is not evaluated again, since the scorer judged none (``status_now`` None), and it needs no saved
    state: a placeholder has none."""
    return {**unanalysed(row), "category": "failed"}


def analyse_run(row: dict, task: TaskFolder, final_config: str | None,
                exclude_demo_spans: Iterable[Span] | None = None) -> dict:
    """One wrong run: its category, and the cause of each decision point its failing patients probe.

    ``exclude_demo_spans`` evaluates the config under that variant of the metric (``scorer.prepare``); the
    default is the strict metric.
    """
    ev = evaluate_config(prepare(task, exclude_demo_spans), final_config)
    # on a full-data row a config that runs on the demo but not on the full data failed (module docstring)
    runs = ev.runs and not (FULL_FIELD in row and row.get("runs") is False) and not system_failure(row)
    failing, shared = failing_keys(task, [int(sid) for sid in ev.hidden_diffs]) if runs else (set(), set())
    matched = row.get("asked_matched") or {}
    # Asked "in that sense" follows the keys, not the answers: without the logged answers ``question_credit``
    # credits what the simulated user with the hidden spec would have said, and ``answered`` then tells a
    # withheld answer apart (the recall in the score row reads the logged answers instead).
    credit = question_credit(task, row.get("asked") or list(matched), matched)
    asked = {v for v in matched.values() if v} | set(credit["asked_received"])
    answered = row.get("user", "hidden-spec") == "hidden-spec"
    causes = key_causes(failing, {m.key for m in task.must_ask}, asked, answered,
                        unmatched=credit["n_unmatched"] > 0) if runs else {}
    return {
        "run_id": row["run_id"], "system": row.get("label") or row["system"], "task_id": row["task_id"],
        "task_set": row.get("task_set"), "run_index": row.get("run_index", 0), "status": row["status"],
        "category": run_category(runs, causes, ev.hidden_equal, ev.demo_equal, _full_equal(row)),
        "causes": causes, "shared": sorted(shared), "hidden_failed": ev.hidden_failed, "demo_equal": ev.demo_equal,
        "unmatched_questions": credit["n_unmatched"], "status_now": ev.status, **full_fields(row),
    }


def unanalysed(row: dict) -> dict:
    """The record of a wrong run whose saved state is missing: the run is counted, under ``no_saved_state``, and
    nothing is claimed about its config (every field the analysis would have filled in is None or empty)."""
    return {
        "run_id": row.get("run_id"), "system": row.get("label") or row["system"], "task_id": row["task_id"],
        "task_set": row.get("task_set"), "run_index": row.get("run_index", 0), "status": row["status"],
        "category": NO_STATE, "causes": {}, "shared": [], "hidden_failed": None, "demo_equal": None,
        "unmatched_questions": None, "status_now": None, **full_fields(row),
    }


def task_folder(task_set: str | None, task_id: str) -> Path:
    """The folder of a row's task: ``eval/tasks/dev`` or ``eval/tasks/heldout`` for the two named sets (a row
    without a task set counts as held-out), else the folder the task set names. As in the batch runner, a relative
    folder starts at the repository root."""
    if task_set in (None, "dev", "heldout"):
        return REPO_ROOT / "eval" / "tasks" / (task_set or "heldout") / task_id
    folder = Path(task_set)
    return (folder if folder.is_absolute() else REPO_ROOT / folder) / task_id


def _state_file(row: dict) -> Path:
    return runs_dir() / str(row.get("run_id")) / "state.json"


def scored_against(batch_dir: str | Path) -> tuple[Path | None, list[Span]]:
    """How the rows of a batch were scored, from the ``rescore.json`` of a rescored batch: the folder that held
    the task folders (None: the folder each row's task set names) and the spans whose demo rows the demo
    comparison left out (none: the strict metric). A batch that was not rescored gives ``(None, [])``.

    A batch rescored before S1 left out spans recorded whole subjects (``excluded_demo_subjects``); it is analysed
    with the spans of those subjects, and its rows then disagree with the analysis (``stale_note``) until it is
    rescored again."""
    info = rescore_info(batch_dir) or {}
    root = Path(info["task_root"]) if info.get("task_root") else None
    if root is not None and not root.is_absolute():
        root = REPO_ROOT / root
    variant = info.get("variant") or {}
    spans = [Span.from_json(d) for d in variant.get("excluded_demo_spans") or []]
    subjects = {int(s) for s in variant.get("excluded_demo_subjects") or []}
    if subjects and not spans:
        spans = [sp for sp in same_minute_spans() if sp.subject_id in subjects]
    return root, spans


def analyse_rows(rows: list[dict], task_root: Path | None = None,
                 exclude_demo_spans: Iterable[Span] | None = None, allow_missing: bool = False) -> list[dict]:
    """One record per wrong run among the rows, in their order.

    ``task_root`` and ``exclude_demo_spans`` say how the rows were scored when that differs from the default
    (see ``scored_against``): task folders taken from ``task_root/<task_id>``, and a variant of the metric.

    Raises AnalysisError when the saved state of a wrong run is gone: its final config is what gets analysed, and
    an analysis that left such runs out would understate a system's wrong runs. With ``allow_missing`` such a run
    gets the record of ``unanalysed`` instead, so it is still counted.

    A wrong run is one whose status is not correct, or one that ended in a system failure (plan §9). A crashed cell
    is ``failed`` without its state being read (``crashed``).
    """
    wrong = [r for r in rows if r["status"] != "correct" or system_failure(r)]
    lost = sum(not _state_file(r).is_file() for r in wrong if r.get("failure_class") != CRASH_SYSTEM)
    if lost and not allow_missing:
        raise AnalysisError(f"{lost} of the {len(wrong)} wrong runs have no saved state under {runs_dir()}; "
                            "the analysis needs the final config of each (--allow-missing analyses the others "
                            "and counts these as not analysed)")
    tasks: dict[Path, TaskFolder] = {}
    out = []
    for r in wrong:
        if r.get("failure_class") == CRASH_SYSTEM:
            out.append(crashed(r))
            continue
        if not _state_file(r).is_file():
            out.append(unanalysed(r))
            continue
        folder = task_root / r["task_id"] if task_root is not None else task_folder(r.get("task_set"), r["task_id"])
        if folder not in tasks:
            tasks[folder] = load_task(folder)
        state = json.loads(_state_file(r).read_text())
        out.append(analyse_run(r, tasks[folder], state.get("final_config"), exclude_demo_spans or None))
    return out


def analyse_batch(batch_dir: str | Path, allow_missing: bool = False) -> list[dict]:
    """One record per wrong run of a batch, among the runs that confirm counts (``confirm.counted_rows``, as ``main``
    reads them), analysed the way the batch was scored. ``allow_missing``: see ``analyse_rows``."""
    return analyse_rows(cf.counted_rows(batch_dir).rows, *scored_against(batch_dir), allow_missing=allow_missing)


def counts(records: list[dict]) -> dict[str, Counter]:
    by: dict[str, Counter] = {}
    for rec in records:
        by.setdefault(rec["system"], Counter())[rec["category"]] += 1
    return by


def stale_note(records: list[dict]) -> str | None:
    """A sentence for the runs whose score row no longer agrees with the scorer; None when every row does.

    The analysis takes the wrong runs from the score rows and then evaluates each final config against the task
    folders as they are now. After a task folder or the scorer is corrected the two can disagree, and the counts
    then mix two states of the evaluation until the batch is rescored.
    """
    # None: not evaluated again. A full-data row's status is the full data's; the analysis finds the demo's again.
    n = sum(r.get("status_now") not in (None, r.get("demo_status") or r["status"]) for r in records)
    if not n:
        return None
    return (f"{n} of the {len(records)} wrong runs get a different status from the current scorer and task folders "
            "than their score row holds; rescore the batch first (`python -m clinforma.eval.rescore`).")


def missing_note(records: list[dict]) -> str | None:
    """A sentence for the wrong runs that were counted without being analysed, because their saved state is
    missing (``--allow-missing``); None when every wrong run was analysed. It gives counts only."""
    n = sum(r["category"] == NO_STATE for r in records)
    if not n:
        return None
    return (f"{n} of the {len(records)} wrong runs have no saved state and were not analysed (`{NO_STATE}`); the "
            f"other categories describe the remaining {len(records) - n} only.")


def counts_record(records: list[dict], batch: str, heldout: bool, stamp: str | None,
                  selection: dict | None = None) -> dict:
    """``error_counts.json``: the analysis as counts, which name no task and no run, so a held-out batch may
    commit them (CLAUDE.md hard rule 2). ``preview`` comes first (the stamp, or None on the full data); then the
    batch's name, whether it is held-out, the number of wrong runs, ``counts[run index][system][category]`` (run
    indices as strings, a row without one is run 0; categories in the order of ``CATEGORIES``), the failing
    decision points with their cause and number of runs (most first), the notes (``stale_note``,
    ``missing_note``), and ``selection``: how the runs were chosen (``confirm.Counted.record``, counts only for a
    held-out batch). The slides read it (``eval/slides.py``)."""
    by: dict[int, dict[str, Counter]] = {}
    for rec in records:
        by.setdefault(int(rec.get("run_index") or 0), {}).setdefault(rec["system"], Counter())[rec["category"]] += 1
    keys = Counter((k, cause) for rec in records for k, cause in rec["causes"].items())
    return {
        "preview": stamp, "batch": batch, "heldout": heldout, "n_wrong": len(records),
        "counts": {str(ri): {s: {c: cnt[c] for c in CATEGORIES if cnt[c]} for s, cnt in sorted(by[ri].items())}
                   for ri in sorted(by)},
        "decision_points": [{"key": k, "cause": cause, "runs": n}
                            for (k, cause), n in sorted(keys.items(), key=lambda kv: (-kv[1], kv[0]))],
        "notes": [note for note in (stale_note(records), missing_note(records)) if note],
        "selection": selection,
    }


def _counts_cell(rec: dict) -> str:
    """The counts of a full-data record: only the reference / only the config / another label; "withheld" where
    the scores file withholds them."""
    if rec.get("full_comparison_withheld"):
        return "withheld"
    return " / ".join("–" if rec.get(k) is None else str(rec[k]) for k in FULL_COUNTS)


def markdown(records: list[dict], title: str, per_run: bool, stamp: str | None = None,
             selection: dict | None = None) -> str:
    """The counts per category, the failing decision points and, with ``per_run``, one line per wrong run.
    ``stamp`` (``fulldata.PREVIEW_STAMP`` for a preview) goes first; ``selection`` (``confirm.Counted.record``)
    gives a line on the runs counted."""
    head = [stamp, ""] if stamp else []
    chosen = cf.selection_note(selection)
    tail = ["", "Runs: " + chosen] if chosen else []
    if not records:         # with confirm's selection the batch may still hold wrong runs: those it does not count
        none = ("No wrong run among the runs confirm counts." if selection and selection.get("computed")
                else "No wrong run in this batch.")
        return "\n".join(head + [f"## Errors: {title}", "", none] + tail) + "\n"
    by = counts(records)
    used = [c for c in CATEGORIES if any(c in cnt for cnt in by.values())]
    full = any("full_variant" in r for r in records)
    lines = head + [f"## Errors: {title}", "",
             "One category per wrong run, from the decision points its failing hidden patients stand for: the "
             "must-ask decisions they show, and their tags for the other decisions (`python -m clinforma.eval.errors`).",
             ""]
    if full:
        lines += ["The rows hold correctness on full MIMIC-IV and the hidden patients (`fullscore apply`): a run that "
                  f"runs, passes every hidden patient and is wrong is `{FULL_ONLY}`.", ""]
    lines += [
             "| System | Wrong runs | " + " | ".join(used) + " |",
             "|---|---|" + "---|" * len(used)]
    for system in sorted(by):
        cnt = by[system]
        lines.append(f"| {system} | {sum(cnt.values())} | " + " | ".join(str(cnt.get(c, 0)) for c in used) + " |")
    lines += [""] + [f"- `{c}`: {DESCRIPTIONS[c]}" for c in used]
    keys = Counter((k, cause) for rec in records for k, cause in rec["causes"].items())
    if keys:
        lines += ["", "Failing decision points (runs in which a hidden patient that stands for the key fails):", "",
                  "| Decision point | Cause | Runs |", "|---|---|---|"]
        lines += [f"| `{k}` | {cause} | {n} |" for (k, cause), n in sorted(keys.items(), key=lambda kv: (-kv[1], kv[0]))]
    if per_run:
        extra = (" Rows on the full data: only the reference / only the config / another label |", "---|") if full \
            else ("", "")
        lines += ["", "| System | Task | Run | Category | Failing decision points |" + extra[0],
                  "|---|---|---|---|---|" + extra[1]]
        for rec in sorted(records, key=lambda r: (r["system"], r["task_id"], r["run_index"])):
            ks = ", ".join(f"`{k}` ({c}{', shared' if k in rec.get('shared', ()) else ''})"
                           for k, c in rec["causes"].items()) or "-"
            lines.append(f"| {rec['system']} | {rec['task_id']} | {rec['run_index']} | {rec['category']} | {ks} |"
                         + (f" {_counts_cell(rec)} |" if full else ""))
    lines += [line for note in (stale_note(records), missing_note(records)) if note for line in ("", "Note: " + note)]
    return "\n".join(lines + tail) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m clinforma.eval.errors", description=__doc__.split("\n\n")[0])
    ap.add_argument("batch", help="a batch folder, e.g. results/eval/heldout")
    ap.add_argument("--per-run", action="store_true",
                    help="list every wrong run (default for dev batches; held-out batches give counts only, and with "
                         "this option write the list only into the batch folder's logs/, for Howie's eyes)")
    ap.add_argument("--allow-missing", action="store_true",
                    help="analyse the wrong runs that have a saved state and count the others as no_saved_state "
                         "(default: stop when a wrong run has none)")
    ap.add_argument(PREVIEW_OPTION, action="store_true",
                    help="let a held-out folder that is not scored on the full data through, as a demo preview: "
                         "everything written then says so (analysis plan §3)")
    args = ap.parse_args(argv)
    batch = Path(args.batch)
    if not (batch / "scores.jsonl").is_file():
        ap.error(f"no scores.jsonl in {batch}")
    rows = load_rows(batch)
    heldout = is_heldout(rows, batch) or bool((rescore_info(batch) or {}).get("heldout"))   # as the rescoring saw it
    if data_lock.needs_lock(batch, heldout, rows):           # plan §2: first, before any row is analysed
        ap.error(data_lock.lock_first(batch))
    rows, _ = data_lock.confirmatory_rows(batch, rows)        # once locked: the run indices below R
    try:
        stamp = check(batch, rows, heldout=heldout, demo_preview=args.demo_preview)
    except DemoPreviewRefused as e:
        ap.error(str(e))
    per_run = args.per_run or not heldout
    try:
        with library_messages_silenced(not per_run):
            counted = cf.counted_rows(batch)                  # plan §9: the runs that confirm counts
            records = analyse_rows(counted.rows, *scored_against(batch), allow_missing=args.allow_missing)
    except AnalysisError as e:
        ap.error(str(e))
    except Exception as e:
        if per_run:
            raise
        print(f"error: the analysis failed ({type(e).__name__}); the details are not shown for a held-out batch "
              "(--per-run shows them)", file=sys.stderr)       # the message could quote a held-out task
        return 1
    for note in (stale_note(records), missing_note(records)):
        if note:
            print("warning: " + note, file=sys.stderr)
    per_run_lines = "".join(json.dumps({"preview": stamp, **r}) + "\n" for r in records)
    selection = counted.record(heldout)                          # counts only for a held-out batch
    md = markdown(records, batch.name, not heldout, stamp, selection)   # the batch folder's: per run for dev only
    written = [batch / ANALYSIS_MD, batch / COUNTS_JSON]
    if not heldout:
        (batch / ANALYSIS_JSONL).write_text(per_run_lines)
        written.append(batch / ANALYSIS_JSONL)
    (batch / ANALYSIS_MD).write_text(md)
    (batch / COUNTS_JSON).write_text(json.dumps(counts_record(records, batch.name, heldout, stamp, selection),
                                                indent=1) + "\n")
    if heldout and args.per_run:          # asked for: every wrong run, for Howie's eyes, where git does not look
        shown = f"{HELDOUT_LINE}\n\n" + markdown(records, batch.name, True, stamp, counted.record(False))
        logs = batch / LOGS
        logs.mkdir(exist_ok=True)
        (logs / ANALYSIS_JSONL).write_text(per_run_lines)
        (logs / ANALYSIS_MD).write_text(shown)
        written += [logs / ANALYSIS_MD, logs / ANALYSIS_JSONL]
        print(shown, end="")
    elif not heldout or not records:
        print(md, end="")
    else:
        if stamp:
            print(stamp)
        for system, cnt in sorted(counts(records).items()):
            print(system, {c: cnt[c] for c in CATEGORIES if c in cnt})
        if missing_note(records):
            print(missing_note(records))
    print("wrote " + ", ".join(str(p) for p in written))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
