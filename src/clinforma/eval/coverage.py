"""Patient-grounded recall, and the key-matching sensitivity analysis S2 (analysis plan §3, §5 H2, §8 S2).

    python -m clinforma.eval.coverage results/eval/<name> [--task-root DIR] [--allow-missing] [--demo-preview]

writes ``coverage.jsonl`` into the batch folder: one JSON object per scored run (``eval/rows.py``: the last attempt
of each cell), read from the run's saved state (``results/runs/<run_id>/state.json``). No model is called.

**Covers.** Every question a system asks carries one synthetic example patient (``ask_user``). The patient is built
(``tools.timelines.build_timeline``) and the task's ``reference.yaml`` and every ``alternatives/<key>.yaml`` are run
on it. The question *covers* must-ask decision K when the patient's rows from the reference and from
``alternatives/K.yaml`` differ (as multisets of patient, prediction time and label). The key the question was filed
under plays no part. A patient that cannot be built (a code outside the demo vocabulary, no event), or on which the
reference does not run, covers nothing; a patient on which only ``alternatives/K.yaml`` fails does not cover K.

**Unscorable.** A question is unscorable when its patient gets no row from the reference and from every alternative
in the analysis. A patient that cannot be built or run gets no row from any config, so it is unscorable too.

**Per run.**
- ``covered``: the must-ask decisions covered by at least one question; ``patient_recall`` = their share of the
  must-ask decisions (None on a fully specified task).
- ``patient_recall_h2``: the same with unscorable questions counted against H2 (plan §5): for the single-agent
  systems (``single`` and its ablation ``single-aligned``) an unscorable question covers the must-ask decisions that
  its key carries (the hidden-spec key it matched, and ``decisions.carriers``); for the other systems it covers
  nothing. The rule follows the run's system, not its label, so an ablation of a system gets that system's rule.
- ``received``: the must-ask decisions whose sentence the run received: some logged answer contains the decision's
  note sentence (``decisions.carries``; case, spacing and the final full stop are ignored). The answers decide, not
  the keys, so the no-answers ablation receives nothing.
- ``n_filed_not_covering``: the questions filed under a key that carries a must-ask decision whose patient has a
  row and does not cover that decision.
- S2 (plan §8). A patient *shows* decision K when the reference and ``alternatives/K.yaml`` give it different rows:
  the hidden patients of ``timelines.yaml`` and the demo patients. ``lost`` = covered and not received. ``s2a`` is
  true for a run whose final config runs but is wrong (its score row's status is ``runs_but_wrong``) that has a lost
  decision, when every hidden patient whose rows differ from the expected rows and every demo patient whose rows
  differ from the reference's shows a lost decision. In a folder scored on the full data (``fullscore apply``) the
  run must also pass the full data's condition, where only whole row sets can be compared: its rows there equal the
  reference's (``full_equal``; the run is then wrong on the hidden patients, which must differ), or those of
  ``alternatives/<K>.yaml`` for a lost decision K (``full_equal_alternatives``, the decisions whose alternative
  gives the run's rows on the full data). A run that lost two decisions at once therefore is not counted, and a run
  that is wrong on the full data alone needs no differing demo or hidden patient. When ``full_equal_alternatives``
  was not computed (missing or null) and the rows are not the reference's, ``s2a`` is false and the summary counts
  the run. When ``fullscore.json`` says the S1 variant, the ``_s1`` fields decide. ``s2a_data`` says which
  condition applied (``demo``; ``full`` or ``full_s1``) and ``s2a_full`` how the run's full-data rows stood
  (``equal``, ``alternative``, ``differs``, ``not_computed``; null when S2a did not ask). In any other folder (a
  preview) the full data's condition is skipped and the output is stamped.
  ``received_uncovered`` = the must-ask decisions whose sentence the run received only through questions that do
  not cover them (plan §11, any answer); ``won`` = those with a non-default answer (``tasks.yaml`` next to the task
  folders, ``defaults``); ``s2b`` is true for a correct run with a won decision. A decision that ``tasks.yaml``
  does not list counts as non-default, and the summary says how many there are.

**Decisions left out.** A must-ask decision whose ``alternatives/<key>.yaml`` is missing, or does not run on the demo
data or on the hidden patients, is left out of ``covered``, of both recalls and of S2 for every system, and the
summary counts it. ``received`` keeps it: it is read from the answers alone.

A rescored batch is read the way it was scored (``errors.scored_against``: its task folders, and the S1 spans whose
demo rows the demo comparison left out, plan §8). Those rows are left out of every demo comparison here too: of the
patients that show a decision and of the patients a final config gets wrong. ``--task-root DIR`` takes every task
folder from ``DIR/<task_id>`` instead.

The ACES runs are cached in the process: per task, the reference's and the alternatives' rows on the demo data and
the hidden patients; per task and example patient, the rows of every config; per task and final config, the patients
it gets wrong.

For a held-out batch the file is the same, and the terminal shows counts per system only (CLAUDE.md hard rule 2).
When a run's saved state is missing the command stops and writes nothing; ``--allow-missing`` writes a record for it
whose values are all None (``state_missing``) and counts it.

S2a and S2b read the status of the run's score row, so the records are only as final as the folder's correctness
(``fulldata.check``, plan §3). In a folder that ``fullscore apply`` wrote it is the full data's. Any other folder holds
the demo data's: a held-out one is refused (exit 3; the message names the commands that score it on the full data)
unless ``--demo-preview`` is given, and for any such folder every record gets ``"preview"`` as its first key and the
terminal output starts with ``fulldata.PREVIEW_STAMP``. A held-out folder that holds run index 1 or 2 is analysed only
once the confirmatory data are locked, with ``lock.json`` in it that gives R (exit 3 before; ``lock.needs_lock``, plan
§2: until the lock their score rows are not read). Once ``lock.json`` gives R, cells with a run index of R or more are
not used (§2): they get no record (``lock.confirmatory_rows``), and the terminal says R and how many rows it left out.
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import sys
import tempfile
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from clinforma.eval import fulldata
from clinforma.eval import lock as data_lock
from clinforma.eval.check_task import TaskFolder, load_task
from clinforma.eval.compare import row_counter
from clinforma.eval.decisions import carriers, carries
from clinforma.eval.errors import scored_against, task_folder
from clinforma.eval.rows import is_heldout, library_messages_silenced, load_rows, rescore_info, stamped, stamped_json
from clinforma.eval.scorer import Span, TaskEval, prepare, without_spans
from clinforma.paths import demo_data_path, runs_dir
from clinforma.spec import match_key
from clinforma.state import is_single_agent
from clinforma.tools.aces_runner import run_aces_df
from clinforma.tools.timelines import build_timeline

OUTPUT = "coverage.jsonl"
QUESTION_SUBJECT = 9_600_001
"""The subject id an example patient is built under (each patient gets its own file)."""
SYSTEMS = ("single", "fixed", "adaptive")
NON_DEFAULT = "non-default"
EXIT_REFUSED = 3                    # refused before anything was analysed or written


class CoverageError(Exception):
    """The analysis cannot start. The message gives counts and folders only, so it is shown for any batch."""


# ------------------------------------------------------------------------------------------------ one task


@dataclass(frozen=True)
class PatientCoverage:
    """What the configs of one task do with one example patient."""

    built: bool                 # the events make a MEDS file whose codes are all in the demo vocabulary
    ran: bool                   # the reference ran on it
    has_row: bool               # it gets a row from the reference or from an alternative in the analysis
    covers: frozenset[str]      # the must-ask decisions whose alternative gives it other rows than the reference

    @property
    def unscorable(self) -> bool:
        return not self.has_row


NOT_BUILT = PatientCoverage(False, False, False, frozenset())
NOT_RUN = PatientCoverage(True, False, False, frozenset())


@dataclass
class TaskCoverage:
    """A task as the coverage analysis needs it, with the rows that do not depend on any run."""

    task: TaskFolder
    te: TaskEval                                   # the scorer's: reference demo rows, hidden patients, expected rows
    must_all: list[str]                            # every must-ask key, in must_ask.yaml order
    must: list[str]                                # those whose alternatives file runs: the decisions analysed
    left_out: dict[str, str]                       # must-ask key -> why it is not analysed
    alternatives: dict[str, str]                   # must-ask key -> alternatives/<key>.yaml, for the keys in ``must``
    defaults: dict[str, str]                       # must-ask key -> "default" or "non-default", from tasks.yaml
    shows: dict[int, frozenset[str]]               # subject (hidden or demo) -> the analysed decisions it shows
    _patients: dict[str, PatientCoverage] = field(default_factory=dict, repr=False)
    _configs: dict[str, set[int] | None] = field(default_factory=dict, repr=False)

    @property
    def defaults_missing(self) -> list[str]:
        """The analysed decisions that tasks.yaml does not mark default or non-default (counted as non-default)."""
        return [k for k in self.must if k not in self.defaults]

    def non_default(self, key: str) -> bool:
        return self.defaults.get(key, NON_DEFAULT) != "default"


_TASKS: dict[tuple, TaskCoverage] = {}
_TMP: list[Path] = []
_FILE_NUMBER = itertools.count()


def clear_cache() -> None:
    """Forget every task and patient evaluated so far in this process."""
    _TASKS.clear()


def _tmp_dir() -> Path:
    if not _TMP:
        _TMP.append(Path(tempfile.mkdtemp(prefix="clinforma_coverage_")))
    return _TMP[0]


def _fingerprint(folder: Path) -> str:
    """The contents of the files the analysis reads from a task folder, and of the task set's tasks.yaml."""
    h = hashlib.sha256()
    files = sorted(p for p in folder.rglob("*") if p.is_file()) + [folder.parent / "tasks.yaml"]
    for p in files:
        if p.is_file():
            h.update(str(p.relative_to(folder.parent)).encode() + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()


def by_subject(rows: Counter) -> dict[int, Counter]:
    """A multiset of (subject, prediction time, label) rows split by subject."""
    out: dict[int, Counter] = defaultdict(Counter)
    for k, n in rows.items():
        out[k[0]][k] += n
    return dict(out)


def subjects_differing(a: Counter, b: Counter) -> set[int]:
    """The subjects whose rows differ between two row multisets (a subject with rows on one side only included)."""
    ga, gb = by_subject(a), by_subject(b)
    return {s for s in ga.keys() | gb.keys() if ga.get(s, Counter()) != gb.get(s, Counter())}


def read_defaults(folder: Path) -> dict[str, str]:
    """``defaults`` of the task in the task set's ``tasks.yaml`` (next to the task folders); {} when there is none."""
    path = folder.parent / "tasks.yaml"
    if not path.is_file():
        return {}
    data = yaml.safe_load(path.read_text()) or {}
    entry = data.get(folder.name) if isinstance(data, dict) else None
    defaults = entry.get("defaults") if isinstance(entry, dict) else None
    return {str(k): str(v) for k, v in defaults.items()} if isinstance(defaults, dict) else {}


def task_coverage(folder: str | Path, exclude_demo_spans: Iterable[Span] | None = None) -> TaskCoverage:
    """Load a task and run its reference and alternatives on the demo data and the hidden patients (cached).

    ``exclude_demo_spans`` leaves the demo rows in those spans (S1, plan §8) out of every demo comparison, as the
    scorer's variant does.
    """
    folder = Path(folder)
    excluded = frozenset(exclude_demo_spans or ())
    key = (str(folder.resolve()), excluded, _fingerprint(folder))
    if key in _TASKS:
        return _TASKS[key]
    task = load_task(folder)
    te = prepare(task, sorted(excluded) or None)
    ref_hidden = row_counter(run_aces_df(task.reference_yaml, te.hidden_path))
    must_all = list(dict.fromkeys(m.key for m in task.must_ask))
    left_out: dict[str, str] = {}
    alternatives: dict[str, str] = {}
    shows: dict[int, set[str]] = defaultdict(set)
    for k in must_all:
        f = folder / "alternatives" / f"{k}.yaml"
        if not f.is_file():
            left_out[k] = "no alternatives file"
            continue
        config = f.read_text()
        try:
            demo = without_spans(row_counter(run_aces_df(config, demo_data_path())), excluded)
        except Exception:
            left_out[k] = "the alternatives file does not run on the demo data"
            continue
        try:
            hidden = row_counter(run_aces_df(config, te.hidden_path))
        except Exception:
            left_out[k] = "the alternatives file does not run on the hidden patients"
            continue
        alternatives[k] = config
        for sid in subjects_differing(demo, te.ref_demo) | subjects_differing(hidden, ref_hidden):
            shows[sid].add(k)
    tc = TaskCoverage(task=task, te=te, must_all=must_all, must=[k for k in must_all if k in alternatives],
                      left_out=left_out, alternatives=alternatives, defaults=read_defaults(folder),
                      shows={s: frozenset(ks) for s, ks in shows.items()})
    _TASKS[key] = tc
    return tc


def patient_coverage(tc: TaskCoverage, events: list[dict]) -> PatientCoverage:
    """Build one example patient and run the task's reference and alternatives on it (cached per task and events)."""
    key = json.dumps(events, sort_keys=True, default=str)
    if key in tc._patients:
        return tc._patients[key]
    tc._patients[key] = out = _patient_coverage(tc, events)
    return out


def _patient_coverage(tc: TaskCoverage, events: list[dict]) -> PatientCoverage:
    if not isinstance(events, list) or not events or not all(isinstance(e, dict) for e in events):
        return NOT_BUILT
    path = _tmp_dir() / f"patient_{next(_FILE_NUMBER)}.parquet"
    try:
        res = build_timeline([{"subject_id": QUESTION_SUBJECT, "events": events}], str(path))
    except Exception:
        return NOT_BUILT
    if not res.get("ok") or not res.get("path"):
        return NOT_BUILT
    try:
        ref = row_counter(run_aces_df(tc.task.reference_yaml, res["path"]))
    except Exception:
        return NOT_RUN
    has_row, covers = bool(ref), set()
    for k, config in tc.alternatives.items():
        try:
            alt = row_counter(run_aces_df(config, res["path"]))
        except Exception:
            continue                       # it cannot show this decision; the others are still compared
        has_row = has_row or bool(alt)
        if alt != ref:
            covers.add(k)
    return PatientCoverage(True, True, has_row, frozenset(covers))


def differing_patients(tc: TaskCoverage, config: str | None) -> set[int] | None:
    """The hidden patients whose rows from ``config`` differ from the expected rows, and the demo patients whose
    rows differ from the reference's (cached per task and config). None when the config is missing or does not run."""
    if not config or not config.strip():
        return None
    ck = hashlib.sha256(config.encode()).hexdigest()
    if ck not in tc._configs:
        try:
            demo = without_spans(row_counter(run_aces_df(config, demo_data_path())), tc.te.excluded)
            hidden = row_counter(run_aces_df(config, tc.te.hidden_path))
        except Exception:
            tc._configs[ck] = None
        else:
            tc._configs[ck] = subjects_differing(demo, tc.te.ref_demo) | subjects_differing(hidden, tc.te.expected)
    return tc._configs[ck]


# ------------------------------------------------------------------------------------------------- one run


def _question(tc: TaskCoverage, q: dict) -> dict:
    """One logged question: the key it was filed under and what its key, its answer and its patient give."""
    hidden = tc.task.hidden_spec
    draft = q.get("draft") or {}
    key = draft.get("key")
    matched = match_key(key, hidden.aliases()) if isinstance(key, str) else None
    answer = q.get("answer") or ""
    pc = patient_coverage(tc, (draft.get("patient") or {}).get("events") or [])
    return {
        "key": key,
        "matched": matched,
        "carries": [k for k in tc.must_all if matched and matched in carriers(hidden, k)],
        "delivered": [k for k in tc.must_all if k in hidden.fields and carries(answer, hidden.fields[k].note)],
        "covers": [k for k in tc.must if k in pc.covers],
        "built": pc.built,
        "ran": pc.ran,
        "has_row": pc.has_row,
    }


def _share(part: list, whole: list) -> float | None:
    return len(part) / len(whole) if whole else None


S2A_FULL = ("equal", "alternative", "differs", "not_computed")


def full_data_condition(row: dict, lost: Iterable[str], suffix: str = "") -> str:
    """How the run's rows on the full data stand for S2a (plan §8): ``equal`` (the reference's rows, ``full_equal``),
    ``alternative`` (the rows of ``alternatives/<K>.yaml`` for a lost decision K, ``full_equal_alternatives``),
    ``differs`` (neither), or ``not_computed`` (``full_equal_alternatives`` is missing or null). ``suffix`` is "_s1"
    for the S1 variant, whose fields decide then."""
    if row.get(f"full_equal{suffix}") is True:
        return "equal"
    alternatives = row.get(f"full_equal_alternatives{suffix}")
    if not isinstance(alternatives, list):
        return "not_computed"
    return "alternative" if set(alternatives) & set(lost) else "differs"


def run_coverage(row: dict, tc: TaskCoverage, state: dict, full: str | None = None) -> dict:
    """The coverage record of one scored run, from its score row and its saved state (as JSON).

    ``full`` is None for a folder that is not scored on the full data (S2a then rests on the demo and hidden
    patients alone), and the suffix of the variant's full-data fields for one that is ("" strict, "_s1" for S1):
    S2a then also needs the full data's condition (``full_data_condition``, plan §8).
    """
    system = row.get("system") or state.get("system")
    qs = [_question(tc, q) for q in state.get("questions") or [] if isinstance(q, dict)]
    covered = [k for k in tc.must if any(k in q["covers"] for q in qs)]
    extra = {k for q in qs if not q["has_row"] for k in q["carries"]} if is_single_agent(system) else set()
    covered_h2 = [k for k in tc.must if k in covered or k in extra]
    received = [k for k in tc.must_all if any(k in q["delivered"] for q in qs)]
    lost = [k for k in covered if k not in received]
    received_uncovered = [k for k in tc.must if k in received
                          and not any(k in q["covers"] for q in qs if k in q["delivered"])]
    won = [k for k in received_uncovered if tc.non_default(k)]
    status = row.get("status")
    differing = explained = full_state = None
    if status == "runs_but_wrong" and lost:
        diff = differing_patients(tc, state.get("final_config"))
        if diff is not None:
            differing = len(diff)
            explained = sum(1 for s in diff if tc.shows.get(s, frozenset()) & set(lost))
        if full is not None:
            full_state = full_data_condition(row, lost, full)
    if full is None:
        s2a = bool(differing) and differing == explained
    else:       # wrong on the full data alone: no differing patient needed; equal there: the hidden patients differ
        s2a = (differing is not None and differing == explained
               and (full_state == "alternative" or (full_state == "equal" and bool(differing))))
    return {
        **_identity(row),
        "state_missing": False,
        "n_questions": len(qs),
        "n_unscorable": sum(1 for q in qs if not q["has_row"]),
        "n_unbuilt": sum(1 for q in qs if not q["ran"]),
        "n_filed_not_covering": sum(1 for q in qs if q["has_row"]
                                    and any(k in tc.must and k not in q["covers"] for k in q["carries"])),
        "must_ask": list(tc.must),
        "left_out": [k for k in tc.must_all if k in tc.left_out],
        "covered": covered,
        "covered_h2": covered_h2,
        "patient_recall": _share(covered, tc.must),
        "patient_recall_h2": _share(covered_h2, tc.must),
        "received": received,
        "lost": lost,
        "received_uncovered": received_uncovered,
        "won": won,
        "s2a": s2a,
        "s2b": status == "correct" and bool(won),
        "n_patients_differing": differing,
        "n_patients_explained": explained,
        "s2a_data": "demo" if full is None else "full" + full,
        "s2a_full": full_state,
        "questions": qs,
    }


def _identity(row: dict) -> dict:
    return {"label": row.get("label") or row.get("system"), "system": row.get("system"), "task_id": row.get("task_id"),
            "run_index": row.get("run_index", 0), "run_id": row.get("run_id"), "status": row.get("status")}


RECORD_FIELDS = ("n_questions", "n_unscorable", "n_unbuilt", "n_filed_not_covering", "must_ask", "left_out", "covered",
                 "covered_h2", "patient_recall", "patient_recall_h2", "received", "lost", "received_uncovered", "won",
                 "s2a", "s2b",
                 "n_patients_differing", "n_patients_explained", "s2a_data", "s2a_full", "questions")


def unanalysed(row: dict) -> dict:
    """The record of a run whose saved state is missing (``--allow-missing``): it is counted and claims nothing."""
    return {**_identity(row), "state_missing": True, **dict.fromkeys(RECORD_FIELDS)}


# ------------------------------------------------------------------------------------------------ a batch


def _state_file(row: dict) -> Path | None:
    run_id = row.get("run_id")
    path = runs_dir() / str(run_id) / "state.json" if run_id else None
    return path if path is not None and path.is_file() else None


def folder_of(row: dict, task_root: Path | None) -> Path:
    """The task folder of a row: ``task_root/<task_id>`` when a root is given, else the folder its task set names."""
    return task_root / row["task_id"] if task_root is not None else task_folder(row.get("task_set"), row["task_id"])


def full_suffix(batch: str | Path) -> str:
    """The suffix of the full-data fields that decide S2a in a folder scored on the full data: "_s1" when its
    ``fullscore.json`` says the S1 variant (``fullscore apply --s1``), else "" (plan §8)."""
    try:
        info = json.loads((Path(batch) / fulldata.PROVENANCE).read_text())
    except (OSError, ValueError):
        info = None
    return "_s1" if isinstance(info, dict) and info.get("variant") == "s1" else ""


def coverage_rows(rows: list[dict], task_root: str | Path | None = None,
                  exclude_demo_spans: Iterable[Span] | None = None, allow_missing: bool = False,
                  full: str | None = None) -> list[dict]:
    """One record per row, in order. Raises CoverageError when a run's saved state is missing, unless
    ``allow_missing``: such a run then gets the record of ``unanalysed``. ``full``: as in ``run_coverage``."""
    root = Path(task_root) if task_root is not None else None
    missing = sum(_state_file(r) is None for r in rows)
    if missing and not allow_missing:
        raise CoverageError(f"{missing} of the {len(rows)} runs have no saved state under {runs_dir()}; the analysis "
                            "reads the questions of every run (--allow-missing analyses the others and counts these)")
    out = []
    for r in rows:
        sf = _state_file(r)
        if sf is None:
            out.append(unanalysed(r))
            continue
        tc = task_coverage(folder_of(r, root), exclude_demo_spans)
        out.append(run_coverage(r, tc, json.loads(sf.read_text()), full))
    return out


def left_out_decisions(records: list[dict]) -> dict[str, list[str]]:
    """Task id -> the must-ask decisions left out of the analysis (tasks that leave none out are not listed)."""
    out: dict[str, list[str]] = {}
    for r in records:
        if r.get("left_out"):
            out[r["task_id"]] = r["left_out"]
    return out


def _mean(values: list) -> str:
    vals = [v for v in values if v is not None]
    return f"{sum(vals) / len(vals):.2f}" if vals else "-"


def _labels(records: list[dict]) -> list[str]:
    """The labels of the records: the three systems in their usual order, then any other label (an ablation)."""
    return sorted({r["label"] for r in records}, key=lambda s: (SYSTEMS.index(s) if s in SYSTEMS else len(SYSTEMS), s))


def _stale(r: dict) -> bool:
    """True for a runs_but_wrong record with a lost decision whose status no longer fits its final config, so that the
    batch should be rescored: the config does not run on the demo data and the hidden patients, or it gives every
    patient there the expected rows while (in a folder scored on the full data) its rows on the full data are the
    reference's too. In a folder scored on the full data a run may be wrong on the full data alone."""
    if not str(r.get("s2a_data") or "").startswith("full"):
        return not r["n_patients_differing"]
    return r["n_patients_differing"] is None or (r["n_patients_differing"] == 0 and r.get("s2a_full") == "equal")


def summary(records: list[dict], counts_only: bool) -> str:
    """What the terminal shows: counts per system (and, for a batch that is not held-out, means and names)."""
    cols = ["runs", "questions", "unscorable", "not built or run", "filed, not covering", "s2a", "s2b"]
    if not counts_only:
        cols += ["patient recall", "H2 variant"]
    lines = ["| system | " + " | ".join(cols) + " |", "|---|" + "---|" * len(cols)]
    for label in _labels(records):
        rs = [r for r in records if r["label"] == label]
        ok = [r for r in rs if not r["state_missing"]]
        vals = [len(rs), sum(r["n_questions"] for r in ok), sum(r["n_unscorable"] for r in ok),
                sum(r["n_unbuilt"] for r in ok), sum(r["n_filed_not_covering"] for r in ok),
                sum(bool(r["s2a"]) for r in ok), sum(bool(r["s2b"]) for r in ok)]
        if not counts_only:
            vals += [_mean([r["patient_recall"] for r in ok]), _mean([r["patient_recall_h2"] for r in ok])]
        lines.append(f"| {label} | " + " | ".join(str(v) for v in vals) + " |")
    left = left_out_decisions(records)
    n_left = sum(len(v) for v in left.values())
    lines += ["", f"Decisions left out (no alternatives file that runs): {n_left} must-ask decision(s) of "
                  f"{len(left)} task(s), for every system."]
    if not counts_only:
        lines += [f"- {t}: {', '.join(ks)}" for t, ks in sorted(left.items())]
    n_missing = sum(r["state_missing"] for r in records)
    if n_missing:
        lines.append(f"{n_missing} run{'' if n_missing == 1 else 's'} without a saved state: counted, not analysed.")
    n_stale = sum(1 for r in records if r["status"] == "runs_but_wrong" and r.get("lost") and _stale(r))
    if n_stale:
        lines.append(f"{n_stale} run(s) scored runs_but_wrong with a lost decision whose final config now gives the "
                     "reference's rows or does not run: S2a is false for them; rescore the batch first "
                     "(`python -m clinforma.eval.rescore`).")
    full = sorted({r["s2a_data"] for r in records if str(r.get("s2a_data") or "").startswith("full")})
    if full:
        lines.append(f"S2a on the full data ({', '.join(full)}): the run's rows there equal the reference's or those "
                     "of the alternative of one lost decision (analysis plan §8).")
    n_open = sum(1 for r in records if r.get("s2a_full") == "not_computed")
    if n_open:
        lines.append(f"{n_open} run(s) scored runs_but_wrong with a lost decision whose rows on the full data were not "
                     "compared with the alternatives' (full_equal_alternatives is missing): S2a is false for them.")
    if not counts_only:
        for flag, what in (("s2a", "lost"), ("s2b", "won")):
            for r in records:
                if r.get(flag):
                    lines.append(f"{flag}: {r['label']} {r['task_id']} run {r['run_index']} ({what}: "
                                 f"{', '.join(r[what])})")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m clinforma.eval.coverage", description=__doc__.split("\n\n")[0])
    ap.add_argument("batch", help="a batch folder, e.g. results/eval/heldout")
    ap.add_argument("--task-root", help="take every task folder from DIR/<task_id> (default: as the batch was scored)")
    ap.add_argument("--allow-missing", action="store_true",
                    help="write a record that claims nothing for a run without a saved state (default: stop)")
    ap.add_argument(fulldata.PREVIEW_OPTION, action="store_true", dest="demo_preview",
                    help="analyse a held-out folder that is not scored on the full data, as a preview: every record "
                         "and the terminal output then start with the preview stamp (analysis plan §3)")
    args = ap.parse_args(argv)
    batch = Path(args.batch)
    if not (batch / "scores.jsonl").is_file():
        ap.error(f"no scores.jsonl in {batch}")
    rows = load_rows(batch)
    root, spans = scored_against(batch)
    if args.task_root:
        root = Path(args.task_root)
    counts_only = (is_heldout(rows, batch) or bool((rescore_info(batch) or {}).get("heldout"))
                   or any("heldout" in folder_of(r, root).resolve().parts for r in rows))
    try:
        stamp = fulldata.check(batch, rows, heldout=counts_only, demo_preview=args.demo_preview)
    except fulldata.DemoPreviewRefused as e:          # names folders and commands only
        print(f"refused: {e}", file=sys.stderr)
        return EXIT_REFUSED
    if data_lock.needs_lock(batch, counts_only, rows):     # the later run indices stay unseen until the lock (§2)
        print(f"refused: {data_lock.lock_first(batch)}", file=sys.stderr)
        return EXIT_REFUSED
    every = len(rows)
    rows, lock_r = data_lock.confirmatory_rows(batch, rows)   # §2: cells at run index R or more are not used
    full = None if stamp else full_suffix(batch)      # scored on the full data: its S2a condition applies
    try:
        with library_messages_silenced(True):        # ACES warnings quote configs; failures still raise
            records = coverage_rows(rows, root, spans, allow_missing=args.allow_missing, full=full)
    except CoverageError as e:
        ap.error(str(e))
    except Exception as e:
        if not counts_only:
            raise
        print(f"error: the analysis failed ({type(e).__name__}); the details are not shown for a held-out batch",
              file=sys.stderr)                    # the message could quote a held-out task
        return 1
    (batch / OUTPUT).write_text("".join(json.dumps(stamped_json(r, stamp)) + "\n" for r in records))
    print(stamped(summary(records, counts_only), stamp), end="")
    left = every - len(rows)
    if lock_r is not None and (lock_r < data_lock.MAX_RUNS or left):
        print(f"R = {lock_r} (lock.json): run indices {lock_r} and above are not used (analysis plan §2); {left} score "
              f"row{'' if left == 1 else 's'} left out.")
    folders = {folder_of(r, root) for r, rec in zip(rows, records) if not rec["state_missing"]}
    n = sum(len(task_coverage(f, spans).defaults_missing) for f in folders)     # cached: no ACES run
    if n:
        print(f"note: {n} analysed must-ask decision(s) are not marked default or non-default in tasks.yaml; "
              "S2b counts them as non-default")
    print(f"wrote {batch / OUTPUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
