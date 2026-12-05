"""Values, tables and native charts for the Dec 7 slides, from the analysis outputs of a full-data batch folder.

    python -m clinforma.eval.slides results/eval/heldout-full                  # the fill sheet (markdown)
    python -m clinforma.eval.slides results/eval/heldout-full --into docs/slides/project/slides
    python -m clinforma.eval.slides results/eval/<name> --charts <dir>         # chart fragments too

What the talk shows (analysis plan §14). The rules of the report, applied to run 0: one table with the four claims
P, H1, H2 and H3 and what §5 gives each on run 0, whatever it is, and every statement about a claim labelled
"interim, run 1 of 3" (the word "supported" is kept for the confirmatory data). Every accuracy carries its 95%
interval and the number of tasks, and every comparison its split: the tasks that went the claimed way and the
other way. Key-matched recall is called "must-ask answers received (key-matched)", with the questions under an
unmatched key beside it. H3 reads "[ratio] of the tokens; correctness difference X points (interval); the
non-inferiority check is made on the confirmatory data". Nothing this module words says "supported", "matches",
"tie", "same accuracy" or "no difference" (``BANNED``). A text that holds one anyway (a value from an input) is
printed and written as it is, with a warning that names the slide and the word (Howie, Dec 4: a rule of wording
warns instead of refusing).

Where the numbers come from. The folder is one that ``fullscore apply`` wrote (every run scored on full MIMIC-IV
and the hidden patients, plan §3), after ``confirm --interim``, ``describe`` and ``errors`` ran on it:
- ``confirm_interim.json``: the four claims (estimate, interval, split, p or "not testable" with its k, interim
  verdict); accuracy per system (mean over tasks, Wilson interval, number of tasks; correct, runs but wrong,
  failed); must-ask answers received (key-matched) per system with its interval; tokens per run (median and
  quartiles). The analysis code decides every one of these (plan §2); this module only words and draws them.
- ``describe.json``: the auditor as a gate (repaired and regressed runs, wrong final configs that passed the
  audit), the questions under an unmatched key out of all questions, and the list-price dollars per run.
- ``summary.json`` (``report.write_report``) only for what those two do not hold: the median time of a run over
  first attempts (``seconds_p50``; the times in ``describe.json`` include rows from reruns).
- ``error_counts.json`` (``errors``) for the error categories of the wrong runs: counts per run index, system and
  category, which name no task and no run (a held-out folder holds no per-run analysis, CLAUDE.md hard rule 2). When
  it is missing, the error line stays a marked placeholder (``class="ph"`` on the slides), with a warning.

Checks before anything is shown. The folder goes through ``fulldata.check``: a held-out folder that is not scored
on the full data is refused unless ``--demo-preview`` is given, and a preview (that, or a development batch on the
demo data) carries ``fulldata.PREVIEW_STAMP`` at the top of the fill sheet and of every slide ``--into`` writes.
The talk uses run 0 only (plan §2): ``confirm_interim.json`` must be the interim analysis of this folder. A folder
that holds rows of a later run index (held-out or not) is read as run 0 alone, with a note: ``describe.json`` and
``summary.json`` count later rows too, so the slides make those two from the rows of run 0 themselves
(``describe.describe_batch`` with ``runs_below`` 1, ``report.summarize``) and do not read the files. Each input must
have been made from the folder's present rows (``SlidesError`` says which is out of date and the command that
remakes it): these checks keep a number of other rows off the slides. For ``confirm_interim.json`` the slides redo
confirm's interim analysis of those rows and compare what the talk shows of it (``confirm_drift``); the error
counts of run 0 are compared with the runs of run 0 that confirm counts (``confirm.counted_rows``: plan §9 drops a
task whose run 0 lacks a system's cell, and counts a crashed cell as a failed run). The slides warn and are still
made (Howie, Dec 4) when ``describe.json`` was made before describe counted confirm's cells, or from other runs
than the folder now gives (``stale_describe``: describe run again remakes it); when, made from these runs, it
counts a fixed or adaptive run that ended in a system failure by its config's status, not as failed (plan §9), so
that its gate of the auditor disagrees with the H1 counts beside it (``gate_without_plan_9``); and when
``describe.json`` or ``error_counts.json`` counts other runs, failed runs or wrong runs per system than
``confirm_interim.json`` (``disagreements``). Every warning is printed to stderr as ``warning: ...`` and, for the
inputs, given in the fill sheet too.

The fill sheet gives every value with its source (``KEYS``). ``--into`` writes them into the slides of
``docs/slides/project/slides``: every element marked ``data-fill="KEY"`` (a value, a table or a chart), so a
re-run replaces them. The case-study placeholders have no key: plan §13 picks those cases, and they are filled by
hand from ``case_study``. ``--into`` refuses a batch that is not held-out (``heldout_results``: its name, the task
set of every row and ``fullscore.json`` must all say so) unless ``--allow-dev`` is given for a preview copy:
development numbers never go on the slides as the result (plan §15), and such a copy says so at the top of every
slide written.

A held-out folder gives aggregates only (CLAUDE.md hard rule 2): nothing printed or written names a task or gives
a per-task value.
"""

from __future__ import annotations

import argparse
import html
import json
import math
import re
import sys
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from clinforma.eval import confirm as cf
from clinforma.eval.confirm import SYSTEM_FAILURE_CLASSES, analyse, jsonable, read_batch
from clinforma.eval.errors import COUNTS_JSON, FULL_ONLY, NO_STATE, system_failure
from clinforma.eval.fulldata import PREVIEW_OPTION, PROVENANCE, DemoPreviewRefused, check
from clinforma.eval.rows import cell, is_heldout, library_messages_silenced, load_rows

CONFIRM, DESCRIBE, SUMMARY, ERRORS = "confirm_interim.json", "describe.json", "summary.json", COUNTS_JSON
SYSTEMS = ("single", "fixed", "adaptive")
MEMBERS = ("P", "H1", "H2", "H3")
NAMES = {"single": "Single agent", "fixed": "Fixed workflow", "adaptive": "Adaptive graph"}
COLOR = {"single": "#257DE0", "fixed": "#F47230", "adaptive": "#00B894"}  # the figures' fixed slots
OTHER = "#5F6673"
INK, GRID, BASELINE = "#171A21", "#D8D4CA", "#9A958A"
STAMP_INK = "#DC3C3D"  # the preview stamp, as in the figures
AUDITED = ("fixed", "adaptive")  # the systems with the independent auditor
WIDTH = 856  # chart column on the slides: 1664 - 760 (table column) - 48 (gap)
BAR = 24  # bar thickness cap
MINUS = "−"
RECEIVED = "Must-ask answers received (key-matched)"  # plan §14: the name of key-matched recall
RECEIVED_SHORT = "Received (key-matched)"  # the same, where a chart title or a table header has no room
INTERIM = "Interim, run 1 of 3"
DEV_LINE = ("Development batch: the prompts were tuned on these tasks (analysis plan §15). Never on the slides as "
            "the result.")
NOT_TESTABLE = "fewer than 6 cannot be tested"  # plan §5: a member needs k of at least 6
BANNED = re.compile(r"\b(supported|unsupported|matches|tie|ties|tied|same\s+accuracy|no\s+difference)\b", re.I)
"""Words plan §14 keeps off the talk: "supported" belongs to the confirmatory data, the others are never used."""

KEYS: dict[str, tuple[tuple[str, ...], str]] = {
    "tasks.total": (("question", "evaluation", "limitations"), f"{CONFIRM}: n_tasks + n_left_out"),
    "tasks.count": (("use",), f"{CONFIRM}: n_tasks"),
    "tasks.counting": (("correctness", "takeaways"), f"{CONFIRM}: n_tasks, n_left_out"),
    "say.P": (("takeaways",), f"{CONFIRM}: hypotheses.P"),
    "say.H1": (("auditor", "takeaways"), f"{CONFIRM}: hypotheses.H1"),
    "say.H2": (("questions-cost", "takeaways"), f"{CONFIRM}: hypotheses.H2, and unmatched_questions per system"),
    "say.H3": (("questions-cost", "takeaways"), f"{CONFIRM}: hypotheses.H3"),
    "h1.runs": (("auditor",), f"{CONFIRM}: hypotheses.H1.n_runs"),
    "h1.before.correct": (("auditor",), f"{CONFIRM}: hypotheses.H1.before"),
    "h1.before.rbw": (("auditor",), f"{CONFIRM}: hypotheses.H1.before"),
    "h1.before.failed": (("auditor",), f"{CONFIRM}: hypotheses.H1.before"),
    "h1.after.correct": (("auditor",), f"{CONFIRM}: hypotheses.H1.after"),
    "h1.after.rbw": (("auditor",), f"{CONFIRM}: hypotheses.H1.after"),
    "h1.after.failed": (("auditor",), f"{CONFIRM}: hypotheses.H1.after"),
    "gate.repaired": (("auditor",), f"{DESCRIBE}: gate of fixed and adaptive, repaired of the runs wrong before"),
    "gate.regressed": (("auditor",), f"{DESCRIBE}: gate of fixed and adaptive, regressed of the runs correct before"),
    "gate.passed": (("auditor",), f"{DESCRIBE}: gate of fixed and adaptive, wrong_final_passed of wrong_final"),
    "errors.line": (("auditor", "cases"), f"{ERRORS}: the wrong runs of run 0 per category, three systems"),
    "ma.runs": (("cases",), f"{CONFIRM}: secondary.accuracy of fixed and adaptive, runs"),
    "ma.correct": (("cases",), f"{CONFIRM}: secondary.accuracy of fixed and adaptive, correct"),
    "ma.wrong": (("cases",), f"{CONFIRM}: secondary.accuracy of fixed and adaptive, runs but wrong and failed"),
    "acc.adaptive": (("use",), f"{CONFIRM}: secondary.accuracy, adaptive mean"),
    "acc.adaptive.interval": (("use",), f"{CONFIRM}: secondary.accuracy, adaptive low and high"),
    "use.tokens": (("use",), f"{CONFIRM}: secondary.tokens, adaptive median"),
    "use.usd": (("questions-cost", "use"), f"{DESCRIBE}: cost, adaptive usd_list mean"),
    "use.seconds": (("questions-cost", "use"), f"{SUMMARY}: adaptive seconds_p50 (first attempts)"),
    "table.claims": (("correctness",), f"{CONFIRM}: hypotheses, and unmatched_questions per system (H2)"),
    "chart.correctness": (("correctness",), f"{CONFIRM}: secondary.accuracy"),
    "table.correctness": (("correctness",), f"{CONFIRM}: secondary.accuracy"),
    "chart.questions-cost": (("questions-cost",), f"{CONFIRM}: secondary.recall and secondary.tokens"),
    "table.questions-cost": (("questions-cost",), f"{CONFIRM}: secondary.recall and secondary.tokens; {DESCRIBE}: "
                                                  "clarification (unmatched, questions) and cost (usd_list)"),
}
"""Every ``data-fill`` key of the deck: the slides that show it and where its value comes from."""

CASE_ORDER = "task id (ascending, as strings), then system (adaptive, fixed), of run 0"
BY_HAND = (
    ("auditor", "the repaired case", f"the first run in the order {CASE_ORDER} whose config ran but was wrong before "
                                     "the audit and is correct after it; if there is none, say so and show the first "
                                     "silent failure. Its base rate is gate.repaired."),
    ("cases", "the success and the failure", f"the first correct and the first wrong run in the order {CASE_ORDER}, "
                                             "each with its base rate (ma.correct, ma.wrong of ma.runs)."),
)
"""The placeholders filled by hand: plan §13 picks the cases (this module has no case picker). Each is rendered with
``python -m clinforma.eval.case_study <run> --batch <this folder>``."""

ERROR_WORDS = {"failed": "run failed", "answer_not_applied": "answer received but not applied",
               "settled_wrong": "settled decision wrong", FULL_ONLY: "wrong only beyond the hidden patients",
               "demo_only": "demo rows only", "other": "other hidden rows differ",
               "answer_withheld": "answer withheld", NO_STATE: "not analysed (no saved state)"}


class SlidesError(Exception):
    """The inputs cannot give the talk's values. The message names the file, counts and the command to run."""


# -- formats -------------------------------------------------------------------------------------------------

def _num(x) -> float | None:
    if x is None:
        return None
    v = float(x)
    return None if math.isnan(v) else v


def pts(x) -> str:
    """A difference of shares in signed points: '+50', '−9', '0'."""
    v = _num(x)
    if v is None:
        return "n/a"
    s = f"{100 * v:+.0f}"
    return "0" if s in ("+0", "-0") else s.replace("-", MINUS)


def pct(x) -> str:
    v = _num(x)
    return "n/a" if v is None else f"{100 * v:.0f}%"


def ktok(x) -> str:
    v = _num(x)
    return "n/a" if v is None else f"{v / 1000:.0f}k"


def ci(lo, hi) -> str:
    """A 95% interval of a share as '22–78%'."""
    a, b = _num(lo), _num(hi)
    return "n/a" if a is None or b is None else f"{100 * a:.0f}–{100 * b:.0f}%"


def p_text(p) -> str:
    v = _num(p)
    if v is None:
        return "p n/a"
    return "p < 0.001" if v < 0.001 else f"p = {v:.2g}"


def _span(lo, hi) -> str:
    """The limits of a difference in points: '+2 to +75'."""
    return f"{pts(lo)} to {pts(hi)}"


def _split(split) -> str:
    a, b = split
    return f"{a}–{b}"


def _tasks(n: int) -> str:
    return f"{n} task" if n == 1 else f"{n} tasks"


def _name(label: str) -> str:
    return NAMES.get(label, label)


def _warn(warnings: list[str], text: str) -> None:
    if text not in warnings:
        warnings.append(text)


def clean(text: str, where: str, warnings: list[str]) -> str:
    """The text as it is. A word plan §14 keeps off the talk adds a warning that names ``where`` (the slide) and the
    word (Howie, Dec 4: a rule of wording warns, and the slides are still written)."""
    words = sorted({m.group(0) for m in BANNED.finditer(text)}, key=str.lower)
    if words:
        _warn(warnings, f"{where}: {', '.join(repr(w) for w in words)} {'is' if len(words) == 1 else 'are'} not used "
                        "for results (analysis plan §14); written as it is")
    return text


# -- inputs --------------------------------------------------------------------------------------------------

@dataclass
class Inputs:
    """The analysis outputs of one folder, checked against its rows."""

    folder: Path
    conf: dict
    desc: dict
    summary: dict
    errors: dict | None              # error_counts.json (errors.counts_record), or None when it is missing
    stamp: str | None = None
    dev: bool = False
    notes: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)   # printed to stderr; those of the inputs in the sheet too

    def label(self, system: str) -> str:
        return self.conf["labels"].get(system, system)

    @property
    def labels(self) -> list[str]:
        return [self.label(s) for s in SYSTEMS]


def _json(folder: Path, name: str, command: str) -> dict:
    path = folder / name
    if not path.is_file():
        raise SlidesError(f"{folder.name} has no {name}: run {command} first")
    return json.loads(path.read_text())


def _wrong(row: dict) -> bool:
    return row["status"] != "correct" or system_failure(row)


DRIFT_COUNTS = ("runs", "correct", "runs_but_wrong", "failed", "system_failures")
DRIFT_CLAIM = ("computed", "k", "split", "estimate")


def confirm_drift(folder: str | Path, conf: dict) -> list[str]:
    """How ``confirm_interim.json`` differs from the interim analysis of the folder's present rows, made by
    confirm's own reading and selection of the cells (``read_batch``, ``analyse``; analysis plan §2 and §9): the
    tasks and cells kept, each system's runs that were correct, ran but were wrong, failed and were system failures,
    and each claim's k, split and estimate. A rescoring that leaves the number of rows and of wrong runs as it was
    still changes one of these. Counts only, so nothing names a task. Empty when the two agree."""
    labels = [(conf.get("labels") or {}).get(s, s) for s in SYSTEMS]
    try:
        now = read_batch(folder, labels, interim=True)
        res = jsonable(analyse(now.rows, labels=labels, runs=1, crashed=now.crashed, unresolved=now.unresolved,
                               unscored=now.unscored, coverage=now.coverage, interim=True))
    except ValueError as e:                     # confirm itself stops here: no file can be from these rows
        return [f"the present rows give no interim analysis ({e})"]
    out = []

    def differ(what: str, was, now_) -> None:
        if was != now_:
            out.append(f"{what} {was} in the file, {now_} now")

    for key in ("n_tasks", "n_cells"):
        differ(key, conf.get(key), res.get(key))
    acc_was = (conf.get("secondary") or {}).get("accuracy") or {}
    acc_now = res["secondary"]["accuracy"]
    for s, lab in zip(SYSTEMS, labels):
        for key in DRIFT_COUNTS:
            differ(f"{s} {key}", (acc_was.get(lab) or {}).get(key), acc_now[lab].get(key))
    for name in MEMBERS:
        was = (conf.get("hypotheses") or {}).get(name) or {}
        for key in DRIFT_CLAIM:
            differ(f"{name} {key}", was.get(key), res["hypotheses"][name].get(key))
    return out


def stale_describe(folder: Path, desc: dict, counted: cf.Counted) -> str | None:
    """Why a ``describe.json`` read from a folder without later rows does not count the runs of run 0 that confirm
    counts (``counted``, plan §9): made before describe counted confirm's cells (no ``selection``, and every row
    counted), or from other runs than the folder now gives (``n_counted``). None when it counts them. Either way the
    file is out of date, not describe's counting, and running describe again remakes it."""
    again = f"rerun python -m clinforma.eval.describe {folder}"
    if not desc.get("selection") or "n_counted" not in desc:
        return f"{DESCRIBE} was made before describe counted confirm's cells: {again}"
    if desc["n_counted"] != len(counted.rows):
        return (f"{DESCRIBE} counts {desc['n_counted']} runs, and confirm counts {len(counted.rows)} runs of run 0 in "
                f"{folder.name} as it is now (analysis plan §9): {again}")
    return None


def gate_without_plan_9(rows: list[dict], desc: dict, labels: dict) -> int:
    """The runs of the fixed workflow and the adaptive graph that ended in a system failure and that
    ``describe.json`` counts by their config's status rather than as failed. Plan §9 counts them as failed, and so
    does confirm's H1, whose before and after counts stand beside the gate on the auditor slide. Whether describe
    follows §9 shows in its outcome table, which counts ``rows`` (the runs of run 0 that confirm counts,
    ``confirm.counted_rows``): a system's failed runs are its rows whose status is failed, plus, under §9, its other
    system failures. 0 when it follows §9 or there is no such run. Only meaningful for a ``describe.json`` that counts
    those runs: one made before counts other runs (``stale_describe``), and its failed runs differ for that reason."""
    n = 0
    for s in AUDITED:
        lab = labels.get(s, s)
        mine = [r for r in rows if cell(r)[0] == lab]
        extra = sum(1 for r in mine if r.get("failure_class") in SYSTEM_FAILURE_CLASSES and r.get("status") != "failed")
        failed = sum(1 for r in mine if r.get("status") == "failed")
        if extra and ((desc.get("outcome") or {}).get(lab) or {}).get("failed") != failed + extra:
            n += extra
    return n


def _sum(counts: dict, *keys: str):
    """The sum of the counts under ``keys``; None when one is missing."""
    vals = [counts.get(k) for k in keys]
    return None if any(not isinstance(v, int) for v in vals) else sum(vals)


def disagreements(conf: dict, desc: dict, errors: dict | None) -> list[str]:
    """Where ``describe`` and the error counts count the runs of run 0 otherwise than ``confirm_interim.json``: per
    system, the runs, the failed runs and the wrong runs (runs but wrong, and failed) of describe's outcome table, and
    the wrong runs of run 0 in ``error_counts.json``, against confirm's accuracy. Plan §9: every table counts the
    cells confirm keeps, or the deck contradicts itself. Counts only, so nothing names a task; empty when they
    agree. Howie, Dec 4: a disagreement warns, and the slides are still made."""
    labels = [(conf.get("labels") or {}).get(s, s) for s in SYSTEMS]
    acc = (conf.get("secondary") or {}).get("accuracy") or {}
    out, diffs = [], []
    for s, lab in zip(SYSTEMS, labels):
        c, d = acc.get(lab) or {}, (desc.get("outcome") or {}).get(lab) or {}
        for what, mine, theirs in (("runs", d.get("runs"), c.get("runs")), ("failed", d.get("failed"), c.get("failed")),
                                   ("wrong", _sum(d, "runs_but_wrong", "failed"), _sum(c, "runs_but_wrong", "failed"))):
            if mine != theirs:
                diffs.append(f"{s} {what} {mine} in {DESCRIBE}, {theirs} in {CONFIRM}")
    if diffs:
        out.append(f"{DESCRIBE} and {CONFIRM} count other runs of run 0: " + "; ".join(diffs))
    if errors is not None:
        run0 = (errors.get("counts") or {}).get("0") or {}
        diffs = []
        for s, lab in zip(SYSTEMS, labels):
            mine, theirs = sum((run0.get(lab) or {}).values()), _sum(acc.get(lab) or {}, "runs_but_wrong", "failed")
            if mine != theirs:
                diffs.append(f"{s} {mine} in {ERRORS}, {theirs} in {CONFIRM}")
        if diffs:
            out.append(f"{ERRORS} and {CONFIRM} count other wrong runs of run 0: " + "; ".join(diffs))
    return out


def _hidden(heldout: bool, what: Callable):
    """``what()``, for the inputs; for a held-out folder a failure says its type only (its message could quote a
    task, CLAUDE.md hard rule 2), as ``SlidesError``."""
    try:
        with library_messages_silenced(heldout):
            return what()
    except SlidesError:
        raise
    except Exception as e:
        if not heldout:
            raise
        raise SlidesError(f"reading run 0 failed ({type(e).__name__}); the details are not shown for a held-out "
                          "folder") from None


def run_zero_tables(folder: Path, rows: list[dict], stamp: str | None, labels: list[str]) -> tuple[dict, dict]:
    """``describe.json`` and ``summary.json`` as they would be for the rows of run 0 alone: the description of the
    runs of run 0 that confirm counts (``describe.describe_batch`` with ``runs_below`` 1, without what runs ACES), and
    the summary of the rows of run 0 and the crashed cells of run 0 (``report.summarize``, as ``write_report``
    makes it). For a folder that holds rows of a later run index (plan §2: the talk uses run 0 only)."""
    from clinforma.eval import describe, report

    desc = describe.describe_batch(folder, aces=False, runs_below=1)
    first = [r for r in rows if (r.get("run_index") or 0) == 0]
    crashed = [c for c in report.crashed_runs(folder, rows) if c["run_index"] == 0]
    return desc, {"preview": stamp, **report.summarize(first, labels, crashed)}


def read_inputs(folder: str | Path, rows: list[dict], stamp: str | None, *, heldout: bool, dev: bool = False) -> Inputs:
    """The four inputs, each checked against the folder's present rows (``confirm_drift`` for the interim
    analysis); SlidesError when one is missing, other than the error counts, or made from something else. A folder
    with rows of a later run index is read as run 0 alone, with a note (plan §2: the talk uses run 0 only):
    ``describe.json`` and ``summary.json`` are then made from run 0 here (``run_zero_tables``), not read. A missing
    ``error_counts.json``, a ``describe.json`` made before describe counted confirm's cells (``stale_describe``), a
    gate that counts a system failure by its config (``gate_without_plan_9``) and a disagreement with confirm's
    counts (``disagreements``) are warnings."""
    folder = Path(folder)
    notes: list[str] = []
    warnings: list[str] = []
    later = sum(1 for r in rows if (r.get("run_index") or 0) > 0)
    conf = _json(folder, CONFIRM, f"python -m clinforma.eval.confirm {folder} --interim")
    if conf.get("interim") is not True or conf.get("runs") != 1:
        raise SlidesError(f"{CONFIRM} is not the interim analysis of run 0 (the talk uses run 0 only, analysis plan "
                          f"§2 and §14): run python -m clinforma.eval.confirm {folder} --interim")
    if conf.get("batch") != folder.name:
        raise SlidesError(f"{CONFIRM} was made for {conf.get('batch')}, not for {folder.name}: run python -m "
                          f"clinforma.eval.confirm {folder} --interim")
    drift = confirm_drift(folder, conf)
    if drift:
        more = f"; {len(drift) - 3} more" if len(drift) > 3 else ""
        raise SlidesError(f"{CONFIRM} is out of date: it was not made from {folder.name}'s present rows "
                          f"({'; '.join(drift[:3])}{more}): run python -m clinforma.eval.confirm {folder} --interim")
    labels = [(conf.get("labels") or {}).get(s, s) for s in SYSTEMS]
    counted = _hidden(heldout, lambda: cf.counted_rows(folder, runs=1))    # plan §9: the runs of run 0 confirm counts
    stale = None
    if later:
        notes.append(f"{folder.name} holds {later} rows of a run index above 0; the talk uses run 0 only (analysis "
                     f"plan §2): the slides read run 0 alone, and make the tables of {DESCRIBE} and {SUMMARY}, which "
                     "count later rows too, from run 0 themselves.")
        desc, summary = _hidden(heldout, lambda: run_zero_tables(folder, rows, stamp, labels))
    else:
        desc = _json(folder, DESCRIBE, f"python -m clinforma.eval.describe {folder}")
        if desc.get("batch") != folder.name or desc.get("n_rows") != len(rows):
            raise SlidesError(f"{DESCRIBE} is out of date: it counts {desc.get('n_rows')} rows of "
                              f"{desc.get('batch')}, and {folder.name} holds {len(rows)}: run python -m "
                              f"clinforma.eval.describe {folder}")
        summary = None
        stale = stale_describe(folder, desc, counted)
        if stale:                       # Howie, Dec 4: a warning; disagreements() below gives the counts that differ
            _warn(warnings, stale)
    off = 0 if stale else gate_without_plan_9(counted.rows, desc, conf.get("labels") or {})
    if off:                             # Howie, Dec 4: a warning, and the slides are still made
        runs = "run that ended in a system failure by its config's status" if off == 1 else \
            "runs that ended in a system failure by their config's status"
        _warn(warnings, f"{DESCRIBE} counts {off} fixed or adaptive {runs}, not as failed as analysis plan §9 and "
                        f"{CONFIRM} do, so its gate of the auditor disagrees with the H1 counts beside it on the "
                        f"auditor slide: rerun python -m clinforma.eval.describe {folder}, which counts them as failed")
    if summary is None:
        summary = _json(folder, SUMMARY, f"python experiments/evaluate.py --table {folder}")
        if "preview" not in summary or summary["preview"] != stamp:
            raise SlidesError(f"{SUMMARY} was not written for {folder.name} as it is now scored: run python "
                              f"experiments/evaluate.py --table {folder}")
    errors = None
    path = folder / ERRORS
    if path.is_file():
        errors = json.loads(path.read_text())
        wrong = sum(_wrong(r) for r in counted.rows)              # the wrong runs of run 0 that confirm counts
        has = sum(sum(c.values()) for c in ((errors.get("counts") or {}).get("0") or {}).values())
        # without a later run index, every wrong run the file counts is one of run 0
        if (errors.get("batch") != folder.name or has != wrong or (not later and errors.get("n_wrong") != wrong)
                or "preview" not in errors or errors["preview"] != stamp):
            raise SlidesError(f"{ERRORS} is out of date: it counts {has} wrong runs of run 0 ({errors.get('n_wrong')} "
                              f"in all) of {errors.get('batch')}, and {folder.name} has {wrong} as it is now scored "
                              f"and counted (analysis plan §9): run python -m clinforma.eval.errors {folder}")
    else:
        _warn(warnings, f"{folder.name} has no {ERRORS}: the error line stays a marked placeholder; run python -m "
                        f"clinforma.eval.errors {folder}")
    for text in disagreements(conf, desc, errors):
        _warn(warnings, text)
    return Inputs(folder, conf, desc, summary, errors, stamp, dev, notes, warnings)


# -- what the talk says about each claim ----------------------------------------------------------------------

def _est(h: dict, what: str = "") -> str:
    """A claim's estimate with its 95% interval; plan §6: when every task has the same difference, that value and no
    interval (``confirm`` then gives no limits)."""
    if _num(h.get("low")) is None or _num(h.get("high")) is None:
        return f"{what}{pts(h['estimate'])} points on every task, split {_split(h['split'])}"
    return f"{what}{pts(h['estimate'])} points (95% interval {_span(h['low'], h['high'])}), split {_split(h['split'])}"


def _comp(name: str, c: dict) -> str:
    """One comparison of H2 against the single agent; plan §6: when every task has the same difference, that value
    and no interval."""
    if c.get("estimate") is None:
        return f"{name} minus single: no task"
    if c.get("low") is None or c.get("high") is None:
        return f"{name} minus single {pts(c['estimate'])} points on every task, split {_split(c['split'])}"
    return _est(c, f"{name} minus single ")


def say_p(h: dict) -> str:
    """P, worded by plan §14 for each verdict ``confirm`` can give it."""
    if not h.get("computed"):
        return f"not computed: {h.get('reason')}"
    est = _est(h, "adaptive minus single ")
    if h.get("majority_difference") is not None and pts(h["majority_difference"]) != pts(h["estimate"]):
        est += f"; tasks solved in most runs {pts(h['majority_difference'])} points"
    v = h["verdict"]
    if v == "not testable":
        return f"{est}; the two systems differed on {_tasks(h['k'])}; {NOT_TESTABLE}"
    if v == "not rejected":
        return f"we could not distinguish them: {est}, {p_text(h['p'])}"
    if v == "contradicted":
        return f"the data contradict the claim: the single agent was correct more often; {est}, {p_text(h['p'])}"
    if v == "rejected in the claimed direction":
        return f"the adaptive graph was correct more often than the single agent: {est}, {p_text(h['p'])}"
    return f"{v}: {est}, {p_text(h['p'])}"


def say_h1(h: dict) -> str:
    if not h.get("computed"):
        return f"not computed: {h.get('reason')}"
    b, a = h["before"], h["after"]
    counts = (f"runs but wrong {b['runs_but_wrong']} before the audit and {a['runs_but_wrong']} after it, of "
              f"{h['n_runs']} fixed and adaptive runs")
    est, v = _est(h), h["verdict"]
    if v == "not testable":
        return f"{counts}; {est}; {_tasks(h['k'])} with a difference, {NOT_TESTABLE}"
    if v == "not rejected":
        return f"we could not distinguish them: {counts}; {est}, {p_text(h['p'])}"
    if v == "contradicted":
        return (f"the data contradict the claim: more configs that run but are wrong after the audit; {counts}; {est}, "
                f"{p_text(h['p'])}")
    if v == "rejected, condition not met":
        return (f"fewer configs that run but are wrong after the audit, because configs stopped running, not because "
                f"they were repaired: {counts}; {est}, {p_text(h['p'])}")
    if v == "rejected in the claimed direction":
        return f"the auditor lowered the runs-but-wrong rate: {counts}; {est}, {p_text(h['p'])}"
    return f"{v}: {counts}; {est}, {p_text(h['p'])}"


UNMATCHED = "questions under an unmatched key"
H2_RUNS = "in the runs H2 compares"
"""The scope of the counts beside H2: the questions-cost table counts every question of every scored run
(``describe``), and these count the runs whose key-matched recall H2 compares (``confirm.clarification``)."""


def unmatched_by_system(conf: dict) -> str:
    """The questions under an unmatched key per system, over the runs H2 compares (``confirm``'s
    ``secondary.recall``, counted by ``confirm.clarification``): "single 5, fixed 0, adaptive 0". Plan §14 puts them
    beside the must-ask answers received (key-matched): in the claims table in a row of their own under H2, and at
    the end of the H2 sentence, each saying whose runs they count (``H2_RUNS``)."""
    systems = (((conf.get("secondary") or {}).get("recall") or {}).get("systems")) or {}
    parts = []
    for s in SYSTEMS:
        x = systems.get(conf["labels"].get(s, s)) or {}
        n, missing = x.get("unmatched_questions"), x.get("runs_without_unmatched_count") or 0
        parts.append(f"{s} {n if isinstance(n, int) and not isinstance(n, bool) else 'n/a'}"
                     + (f" ({missing} runs not recorded)" if missing else ""))
    return ", ".join(parts)


def unmatched_counts(conf: dict) -> str:
    """The same, named: "questions under an unmatched key in the runs H2 compares: single 5, fixed 0, adaptive 0"."""
    return f"{UNMATCHED} {H2_RUNS}: {unmatched_by_system(conf)}"


def say_h2(h: dict, labels: dict, unmatched: str | None = None) -> str:
    """H2, worded by plan §14 for each verdict, with ``unmatched`` (``unmatched_counts``) at the end."""
    if not h.get("computed"):
        return f"not computed: {h.get('reason')}"
    text = _say_h2(h, labels)
    return f"{text}; {unmatched}" if unmatched else text


def _say_h2(h: dict, labels: dict) -> str:
    c = h["comparisons"]
    f, a = c[labels["fixed"]], c[labels["adaptive"]]
    both = f"{_comp('fixed', f)}; {_comp('adaptive', a)}"
    v = h["verdict"]
    if v == "not testable":
        return f"{both}; {f['k']} and {_tasks(a['k'])} with a difference, {NOT_TESTABLE}"
    ps = f"{p_text(f['p'])} (fixed) and {p_text(a['p'])} (adaptive)"
    if v == "not rejected":
        level = h.get("level")
        one = level is not None and sum(1 for x in (f, a) if float(x["p"]) <= level) == 1
        head = "only one comparison was rejected" if one else "we could not distinguish them"
        return f"{head}: {both}, {ps}"
    if v == "contradicted":
        return f"the data contradict the claim: {both}, {ps}"
    if v == "rejected, condition not met":
        return (f"more must-ask answers received (key-matched); not confirmed when questions are matched by their "
                f"example patient: {both}, {ps}")
    if v == "rejected, condition not computed":
        return (f"more must-ask answers received (key-matched); the check by example patient was not computed: "
                f"{both}, {ps}")
    if v == "rejected in the claimed direction":
        return (f"both multi-agent systems received more must-ask answers (key-matched) than the single agent: {both}, "
                f"{ps}")
    return f"{v}: {both}, {ps}"


def _ratio(h: dict) -> str:
    if _num(h.get("ratio")) is None:
        return "token ratio not computed"
    lo, hi = _num(h.get("low")), _num(h.get("high"))
    interval = f" (95% interval {lo:.2f} to {hi:.2f})" if lo is not None and hi is not None else " (no interval)"
    return f"{h['ratio']:.2f} of the tokens{interval}"


def say_h3(h: dict) -> str:
    """Plan §14, the talk: "[ratio] of the tokens; correctness difference X points (interval); the non-inferiority
    check is made on the confirmatory data", with the split of the correctness comparison."""
    d = h["difference"]
    corr = (f"correctness difference {pts(d['estimate'])} points (95% interval {_span(d['low'], d['high'])}), "
            f"split {_split(d['split'])}")
    return f"{_ratio(h)}; {corr}; the non-inferiority check is made on the confirmatory data"


def say(name: str, h: dict, labels: dict, unmatched: str | None = None) -> str:
    """The talk's sentence on one claim, without its label "interim, run 1 of 3" (the slide puts it before);
    ``unmatched`` goes with H2 only."""
    if name == "H2":
        return say_h2(h, labels, unmatched)
    return {"P": say_p, "H1": say_h1, "H3": say_h3}[name](h)


# -- the claims table ------------------------------------------------------------------------------------------

# Column widths in percent, measured in Chrome at 24-px Inter: every cell fits one line except H2's (two lines).
CLAIMS_HEAD = (("Claim", 29), ("Estimate (95% interval)", 25), ("Split", 9), ("Test", 13), ("Interim verdict", 24))
CLAIM_LABELS = {"P": f"P (primary) · correct: adaptive {MINUS} single",
                "H1": f"H1 · runs but wrong: before {MINUS} after audit",
                "H2": f"H2 · must-ask answers received (key-matched): fixed, adaptive {MINUS} single",
                "H2 unmatched": f"H2 · {UNMATCHED}",
                "H3": "H3 · tokens: adaptive / fixed",
                "H3 correctness": f"H3 · correctness: adaptive {MINUS} fixed"}
"""The rows of the claims table: what each estimate measures and its sign. The question slide states the claims in
full (plan §4); the fill sheet gives them as ``confirm`` words them. H3 takes two rows: the token test, which §5
gives on run 0, and the correctness difference, whose non-inferiority check is made on the confirmatory data. Under
H2 a row of two cells gives the questions under an unmatched key per system (plan §14: beside the must-ask answers
received); its second cell spans the other columns. In the H2 cells it would take two more lines, and the slide has
room for one."""
NI_LATER = "made on the confirmatory data"


def _test(name: str, h: dict, labels: dict) -> str:
    if name == "H2":
        c = h["comparisons"]
        f, a = c[labels["fixed"]], c[labels["adaptive"]]
        if h["verdict"] == "not testable":
            return f"k = {f['k']} and {a['k']}; 6 needed"
        return f"{p_text(h['p'])}, the larger"
    if h["verdict"] == "not testable":
        return f"k = {h['k']}; 6 needed"
    return p_text(h["p"])


def _points(c: dict) -> str:
    """A difference in points with its 95% interval; plan §6: when every task has the same difference, that value
    and no interval."""
    if _num(c.get("estimate")) is None:
        return "no task"
    if _num(c.get("low")) is None or _num(c.get("high")) is None:
        return f"{pts(c['estimate'])} points on every task"
    return f"{pts(c['estimate'])} points ({_span(c['low'], c['high'])})"


def claim_row(name: str, h: dict, labels: dict) -> list[str]:
    """Claim, estimate (95% interval), split (the claimed way first), test, interim verdict."""
    claim = CLAIM_LABELS[name]
    if not h.get("computed"):
        return [claim, f"not computed: {h.get('reason')}", "", "", h.get("verdict", "not computed")]
    if name in ("P", "H1"):
        est, split = _points(h), _split(h["split"])
    elif name == "H2":
        cs = [h["comparisons"][labels[s]] for s in AUDITED]
        est = "; ".join(f"{s} {_points(c)}" for s, c in zip(AUDITED, cs))
        split = " and ".join(_split(c["split"]) for c in cs)
    else:
        est = (f"{h['ratio']:.2f} of the tokens ({h['low']:.2f} to {h['high']:.2f})"
               if _num(h.get("ratio")) is not None and _num(h.get("low")) is not None else _ratio(h))
        split = _split(h["split"])                # confirm counts (fewer tokens, more tokens): the claimed way first
    return [claim, est, split, _test(name, h, labels), h["verdict"]]


def correctness_row(h3: dict) -> list[str]:
    """H3's second row: adaptive minus fixed in correctness, adaptive higher first. Run 0 gives no verdict on it
    (plan §14: "the non-inferiority check is made on the confirmatory data")."""
    d = h3["difference"]
    verdict = NI_LATER if h3.get("non_inferior") is None else "shown" if h3["non_inferior"] else "not shown"
    return [CLAIM_LABELS["H3 correctness"], _points(d), _split(d["split"]), "non-inferiority", verdict]


def claim_rows(conf: dict) -> list[list[str]]:
    h = conf["hypotheses"]
    rows = [claim_row(name, h[name], conf["labels"]) for name in MEMBERS]
    rows.insert(MEMBERS.index("H2") + 1, [CLAIM_LABELS["H2 unmatched"], f"{unmatched_by_system(conf)} ({H2_RUNS})"])
    return rows + [correctness_row(h["H3"])]


# -- per-system tables -----------------------------------------------------------------------------------------

def correctness_rows(conf: dict) -> tuple[list[tuple[str, int]], list[list[str]]]:
    acc = conf["secondary"]["accuracy"]
    labels = [conf["labels"][s] for s in SYSTEMS]
    n = max((acc[lab]["n_tasks"] for lab in labels if lab in acc), default=0)
    head = [("System", 26), (f"Correct, {_tasks(n)}", 26), ("95% interval", 17), ("Runs but wrong", 18), ("Failed", 13)]
    rows = [[_name(lab), f"{pct(acc[lab]['mean'])} ({acc[lab]['correct']} of {acc[lab]['runs']})",
             ci(acc[lab]["low"], acc[lab]["high"]), str(acc[lab]["runs_but_wrong"]), str(acc[lab]["failed"])]
            for lab in labels if lab in acc]
    return head, rows


def system_failures_line(conf: dict) -> str:
    """Plan §9: a system failure is a failed run that is never rerun; the slide counts it under failed."""
    acc = conf["secondary"]["accuracy"]
    return ("System failures, counted under failed (analysis plan §9): "
            + ", ".join(f"{_name(lab)} {acc[lab].get('system_failures') or 0}"
                        for lab in (conf["labels"][s] for s in SYSTEMS) if lab in acc) + ".")


def _unmatched(c: dict | None) -> str:
    """Questions under an unmatched key, of all questions (plan §14: beside the answers received)."""
    if not c or not isinstance(c.get("unmatched"), dict) or c["unmatched"].get("sum") is None:
        return "n/a"
    u = c["unmatched"]
    text = f"{u['sum']} of {c.get('questions', 'n/a')}"
    return text + (f" ({u['missing']} runs not recorded)" if u.get("missing") else "")


def _usd(cost: dict | None) -> str:
    v = _num(((cost or {}).get("usd_list") or {}).get("mean"))
    return "n/a" if v is None else f"${v:.2f}"


def questions_cost_rows(conf: dict, desc: dict) -> tuple[list[tuple[str, int]], list[list[str]]]:
    rec, tok = conf["secondary"]["recall"], conf["secondary"]["tokens"]
    labels = [conf["labels"][s] for s in SYSTEMS]
    head = [("System", 26), (f"{RECEIVED_SHORT}, {_tasks(rec['n_tasks'])}", 29), ("Questions, unmatched key", 20),
            ("Median tokens", 13), ("$ / run", 12)]
    rows = []
    for lab in labels:
        r, t = rec["systems"].get(lab, {}), tok["systems"].get(lab, {})
        rows.append([_name(lab), f"{pct(r.get('mean'))} ({ci(r.get('low'), r.get('high'))})",
                     _unmatched(desc.get("clarification", {}).get(lab)), ktok(t.get("median")),
                     _usd(desc.get("cost", {}).get(lab))])
    return head, rows


WORD_JOINER = "\u2060"


def _cell(text: str) -> str:
    """A table cell's text; no line break after an en dash, so a split or an interval ('5–0', '7–59%') stays whole."""
    return html.escape(text).replace("–", "–" + WORD_JOINER)


def _html_table(key: str, head, rows) -> str:
    """The table with its column widths fixed (``table-layout:fixed``), as measured for one line per cell. A row
    with fewer cells than the head has its last cell span the columns left."""
    th = "".join(f'<th style="width:{w}%">{html.escape(h)}</th>' for h, w in head)

    def tds(r: list[str]) -> str:
        cells = [f"<td>{_cell(c)}</td>" for c in r[1:]]
        if 1 < len(r) < len(head):
            cells[-1] = f'<td colspan="{len(head) - len(r) + 1}">{_cell(r[-1])}</td>'
        return "".join(cells)

    trs = "".join(f'\n<tr><td class="rowh">{_cell(r[0])}</td>{tds(r)}</tr>' for r in rows)
    return (f'<table class="tbl" data-fill="{key}" style="table-layout:fixed">\n<tr class="tbl-hd">{th}</tr>{trs}'
            '\n</table>')


def _md_table(head, rows) -> list[str]:
    return (["| " + " | ".join(h for h, _ in head) + " |", "|" + "---|" * len(head)]
            + ["| " + " | ".join(c.replace("|", "\\|") for c in [*r, *[""] * (len(head) - len(r))]) + " |"
               for r in rows])


def table_claims(conf: dict) -> str:
    return _html_table("table.claims", CLAIMS_HEAD, claim_rows(conf))


def table_correctness(conf: dict) -> str:
    return _html_table("table.correctness", *correctness_rows(conf))


def table_questions_cost(conf: dict, desc: dict) -> str:
    return _html_table("table.questions-cost", *questions_cost_rows(conf, desc))


# -- values ----------------------------------------------------------------------------------------------------

def _pooled_gate(inp: Inputs) -> dict:
    out = Counter()
    for s in AUDITED:
        g = inp.desc.get("gate", {}).get(inp.label(s))
        if not g:
            continue
        ba = g.get("before_after") or {}
        out["wrong_before"] += sum((ba.get("runs_but_wrong") or {}).values()) + sum((ba.get("failed") or {}).values())
        out["right_before"] += sum((ba.get("correct") or {}).values())
        for k in ("repaired", "regressed", "wrong_final", "wrong_final_passed", "wrong_final_unknown"):
            out[k] += g.get(k) or 0
    return out


def errors_line(counted: dict | None, folder: Path, full: bool) -> str:
    """The error categories of the wrong runs of run 0, all three systems, from ``error_counts.json``
    (``errors.counts_record``; plan §11: a run without a must-ask answer is counted with the number of those that
    asked a question under an unmatched key)."""
    if counted is None:
        return f"n/a (run python -m clinforma.eval.errors {folder})"
    cats = Counter()
    for by_category in (counted.get("counts") or {}).get("0", {}).values():
        cats.update(by_category)
    total = sum(cats.values())
    beyond = FULL_ONLY if full else "demo_only"     # rows differ only beyond the hidden patients
    parts = [f"{ERROR_WORDS['failed']} {cats['failed']}",
             f"no must-ask answer received (key-matched) {cats['missed_question'] + cats['asked_unmatched']}, "
             f"{cats['asked_unmatched']} of them after a question under an unmatched key",
             f"{ERROR_WORDS['answer_not_applied']} {cats['answer_not_applied']}",
             f"{ERROR_WORDS['settled_wrong']} {cats['settled_wrong']}",
             f"{ERROR_WORDS[beyond]} {cats[beyond]}",
             f"{ERROR_WORDS['other']} {cats['other']}"]
    parts += [f"{ERROR_WORDS[c]} {cats[c]}" for c in ("answer_withheld", FULL_ONLY, "demo_only", NO_STATE)
              if cats[c] and c != beyond]
    return f"{total} wrong run{'' if total == 1 else 's'}: " + " · ".join(parts)


def placeholders(inp: Inputs) -> set[str]:
    """The value keys left as marked placeholders on the slides (``class="ph"``): the error line without
    ``error_counts.json`` (Howie, Dec 4: written, marked and warned of, instead of refused)."""
    return {"errors.line"} if inp.errors is None else set()


def values(inp: Inputs) -> dict[str, str]:
    """The text of every ``data-fill`` value key (``KEYS``; the tables and charts are built apart)."""
    conf, desc, labels = inp.conf, inp.desc, inp.conf["labels"]
    h, sec = conf["hypotheses"], conf["secondary"]
    acc = sec["accuracy"]
    n, left = conf["n_tasks"], conf.get("n_left_out") or 0
    v = {"tasks.total": str(n + left), "tasks.count": str(n),
         "tasks.counting": f"{_tasks(n)} count" + (f"; {left} left out, where a system's run 0 is unresolved or "
                                                     "unscored (analysis plan §9)" if left else "")}
    for name in MEMBERS:
        v[f"say.{name}"] = say(name, h[name], labels, unmatched_counts(conf))
    h1 = h["H1"]
    v["h1.runs"] = str(h1["n_runs"]) if h1.get("computed") else "n/a"
    for when in ("before", "after"):
        for status, short in (("correct", "correct"), ("runs_but_wrong", "rbw"), ("failed", "failed")):
            v[f"h1.{when}.{short}"] = str(h1[when][status]) if h1.get("computed") else "n/a"
    g = _pooled_gate(inp)
    v["gate.repaired"] = f"{g['repaired']} of {g['wrong_before']}"
    v["gate.regressed"] = f"{g['regressed']} of {g['right_before']}"
    known = g["wrong_final"] - g["wrong_final_unknown"]
    v["gate.passed"] = (f"{g['wrong_final_passed']} of {known}"
                        + (f" ({g['wrong_final_unknown']} not known)" if g["wrong_final_unknown"] else ""))
    v["errors.line"] = errors_line(inp.errors, inp.folder, inp.stamp is None)
    ma = [acc[labels[s]] for s in AUDITED if labels[s] in acc]
    v["ma.runs"] = str(sum(a["runs"] for a in ma))
    v["ma.correct"] = str(sum(a["correct"] for a in ma))
    v["ma.wrong"] = str(sum(a["runs_but_wrong"] + a["failed"] for a in ma))
    a = acc.get(labels["adaptive"], {})          # the adaptive graph alone: its comparison is P, with its split
    v["acc.adaptive"] = pct(a.get("mean"))
    v["acc.adaptive.interval"] = ci(a.get("low"), a.get("high"))
    ad = labels["adaptive"]
    v["use.tokens"] = ktok(sec["tokens"]["systems"].get(ad, {}).get("median"))
    v["use.usd"] = _usd(desc.get("cost", {}).get(ad))
    sec_p50 = _num((inp.summary.get("systems", {}).get(ad) or {}).get("seconds_p50"))
    v["use.seconds"] = "n/a" if sec_p50 is None else f"{sec_p50:.0f} s"
    return v


# -- charts ----------------------------------------------------------------------------------------------------

def _bar(x0: float, xe: float, yc: float, color: str) -> str:
    """A bar from the baseline x0 to xe: BAR px thick, 4-px rounded data end, square at the baseline."""
    w = xe - x0
    if w <= 0.5:
        return ""
    r = min(4.0, w)
    y0, y1 = yc - BAR / 2, yc + BAR / 2
    return (f'<path d="M{x0:.1f},{y0:.1f} H{xe - r:.1f} Q{xe:.1f},{y0:.1f} {xe:.1f},{y0 + r:.1f} V{y1 - r:.1f} '
            f'Q{xe:.1f},{y1:.1f} {xe - r:.1f},{y1:.1f} H{x0:.1f} Z" fill="{color}"/>')


def _whisker(xa: float | None, xb: float | None, yc: float) -> str:
    if xa is None or xb is None or any(math.isnan(v) for v in (xa, xb)):
        return ""
    return (f'<path d="M{xa:.1f},{yc - 10:.1f} V{yc + 10:.1f} M{xa:.1f},{yc:.1f} H{xb:.1f} M{xb:.1f},{yc - 10:.1f} '
            f'V{yc + 10:.1f}" stroke="{INK}" stroke-width="2" fill="none" stroke-linecap="round"/>')


def _vline(x: float, y0: float, y1: float, color: str = GRID) -> str:
    return f'<line x1="{x:.1f}" y1="{y0:.1f}" x2="{x:.1f}" y2="{y1:.1f}" stroke="{color}" stroke-width="1"/>'


def _pin(cls: str, text: str, left: float, top: float, width: float) -> str:
    return (f'<p class="{cls}" style="position:absolute; left:{left:.0f}px; top:{top:.0f}px; '
            f'width:{width:.0f}px">{html.escape(text)}</p>')


def _ticks(values: list[float], fmt, scale, top: float) -> list[str]:
    return [_pin("chart-tick", fmt(v), scale(v) - 50, top, 100) for v in values]


def _host(height: int, label: str, marks: list[str], pins: list[str]) -> str:
    svg = (f'<svg aria-label="{html.escape(label)}" style="position:absolute; left:0; top:0" width="{WIDTH}" '
           f'height="{height}" viewBox="0 0 {WIDTH} {height}">\n' + "\n".join(m for m in marks if m) + "\n</svg>")
    return f'<div class="chart" style="width:{WIDTH}px; height:{height}px">\n{svg}\n' + "\n".join(pins) + "\n</div>"


def _scaled(scale, v) -> float | None:
    v = _num(v)
    return None if v is None else scale(v)


CORRECT_TITLE = "Share of tasks correct (95% interval)"


def chart_correctness(conf: dict) -> str:
    """Share of tasks correct per system (mean over tasks), as bars from zero, with Wilson 95% intervals; the title
    at the top says so, and the table beside it gives the numbers."""
    acc = conf["secondary"]["accuracy"]
    labs = [lab for lab in (conf["labels"][s] for s in SYSTEMS) if lab in acc]
    x0, x1, label_w, pitch, top = 246.0, 826.0, 226, 44, 56     # the title's 32-px line, then the first row

    def sx(v: float) -> float:
        return x0 + (x1 - x0) * v

    rows_end = top + pitch * (len(labs) - 1) + 26
    marks = [_vline(sx(v), 42, rows_end, BASELINE if v == 0 else GRID) for v in (0, 0.25, 0.5, 0.75, 1)]
    pins = [_pin("chart-title", CORRECT_TITLE, x0, 0, x1 - x0 + 20)]
    for i, lab in enumerate(labs):
        a, yc = acc[lab], top + pitch * i
        mean = _num(a["mean"])
        if mean is not None:
            marks.append(_bar(x0, sx(mean), yc, COLOR.get(lab, OTHER)))
        marks.append(_whisker(_scaled(sx, a["low"]), _scaled(sx, a["high"]), yc))
        pins.append(_pin("chart-cat", _name(lab), 0, yc - 15, label_w))
    pins += _ticks([0, 0.25, 0.5, 0.75, 1], lambda v: f"{100 * v:.0f}%", sx, rows_end + 8)
    desc = "; ".join(f"{_name(lab)} {pct(acc[lab]['mean'])} (95% interval {ci(acc[lab]['low'], acc[lab]['high'])})"
                     for lab in labs)
    return _host(int(rows_end + 44), f"Share of tasks correct per system: {desc}.", marks, pins)


def _nice(vmax: float, most: int = 4) -> tuple[float, float]:
    """(step, axis max) giving at most ``most`` intervals that cover vmax."""
    if not vmax or math.isnan(vmax):
        return 100_000.0, 300_000.0
    for step in (10_000, 25_000, 50_000, 100_000, 200_000, 250_000, 500_000, 1_000_000):
        if vmax / step <= most:
            return float(step), float(step * max(1, math.ceil(vmax / step)))
    step = 10 ** math.ceil(math.log10(vmax / most))
    return float(step), float(step * math.ceil(vmax / step))


def chart_questions_cost(conf: dict) -> str:
    """Two small multiples sharing the rows: must-ask answers received, key-matched, with Wilson 95% intervals over the
    underspecified tasks (titled with the short name, which the note spells out); median tokens with the IQR."""
    rec, tok = conf["secondary"]["recall"]["systems"], conf["secondary"]["tokens"]["systems"]
    labs = [conf["labels"][s] for s in SYSTEMS]
    label_w, pitch, top = 196, 64, 70
    a0, a1 = 216.0, 486.0  # received panel
    b0, b1 = 576.0, 836.0  # tokens panel
    q3s = [v for lab in labs if (v := _num(tok.get(lab, {}).get("q3"))) is not None]
    step, tmax = _nice(max(q3s, default=math.nan), most=2)     # a 260-px panel: three tick labels at most

    def ra(v: float) -> float:
        return a0 + (a1 - a0) * v

    def rb(v: float) -> float:
        return b0 + (b1 - b0) * v / tmax

    rows_end = top + pitch * (len(labs) - 1) + 30
    ticks_b = [step * i for i in range(int(round(tmax / step)) + 1)]
    marks = [_vline(ra(v), 46, rows_end, BASELINE if v == 0 else GRID) for v in (0, 0.5, 1)]
    marks += [_vline(rb(v), 46, rows_end, BASELINE if v == 0 else GRID) for v in ticks_b]
    pins = [_pin("chart-title", RECEIVED_SHORT, a0, 0, a1 - a0 + 20),
            _pin("chart-title", "Median tokens (IQR)", b0, 0, b1 - b0 + 20)]
    for i, lab in enumerate(labs):
        r, t, yc, col = rec.get(lab, {}), tok.get(lab, {}), top + pitch * i, COLOR.get(lab, OTHER)
        if _num(r.get("mean")) is not None:
            marks += [_bar(a0, ra(_num(r["mean"])), yc, col), _whisker(_scaled(ra, r.get("low")),
                                                                        _scaled(ra, r.get("high")), yc)]
        if _num(t.get("median")) is not None:
            marks += [_bar(b0, rb(_num(t["median"])), yc, col),
                      _whisker(_scaled(rb, t.get("q1")), _scaled(rb, t.get("q3")), yc)]
        pins.append(_pin("chart-cat", _name(lab), 0, yc - 15, label_w))
    pins += _ticks([0, 0.5, 1], lambda v: f"{100 * v:.0f}%", ra, rows_end + 8)
    pins += _ticks(ticks_b, lambda v: "0" if v == 0 else ktok(v), rb, rows_end + 8)
    desc = "; ".join(f"{_name(lab)}: received {pct(rec.get(lab, {}).get('mean'))}, median tokens "
                     f"{ktok(tok.get(lab, {}).get('median'))} (IQR {ktok(tok.get(lab, {}).get('q1'))} to "
                     f"{ktok(tok.get(lab, {}).get('q3'))})" for lab in labs)
    return _host(int(rows_end + 44), f"{RECEIVED} and median tokens per system: {desc}.", marks, pins)


def chart_notes(conf: dict) -> dict[str, str]:
    """The line under a chart, where its title has no room for what it shows (none under the correctness chart)."""
    u = conf["secondary"]["recall"]["n_tasks"]
    return {"chart.questions-cost": f"{RECEIVED}, over the {_tasks(u)} that leave decisions open. Lines: Wilson 95% "
                                    "intervals; for tokens, the IQR."}


def charts(conf: dict) -> dict[str, str]:
    return {"chart.correctness": chart_correctness(conf), "chart.questions-cost": chart_questions_cost(conf)}


# -- the fill sheet --------------------------------------------------------------------------------------------

def banner(inp: Inputs) -> str | None:
    """What a preview or a development copy says at its top; None for held-out results on the full data."""
    parts = [p for p in (inp.stamp, DEV_LINE if inp.dev else None) if p]
    return " ".join(parts) or None


def fill_sheet(inp: Inputs) -> str:
    """Every value the slides show, with its source, as markdown; aggregates only."""
    v, conf = values(inp), inp.conf
    out = []
    if banner(inp):
        out += [banner(inp), ""]
    out += [f"# Slide values: {inp.folder.name}", "",
            f"{INTERIM}: run 0, one run per system and task (analysis plan §2, §14); {v['tasks.counting']}.",
            f"From {CONFIRM}, {DESCRIBE}, {SUMMARY} (the time of first attempts) and {ERRORS} (the error categories) "
            f"in {inp.folder}. `--into` writes every value below into the slides.", ""]
    out += [f"note: {n}" for n in inp.notes] + ([""] if inp.notes else [])
    out += [f"warning: {w}" for w in inp.warnings] + ([""] if inp.warnings else [])
    out += ["## The four claims (correctness)", "", *_md_table(CLAIMS_HEAD, claim_rows(conf)), "",
            "Split: tasks the claimed way–the other way (H3 tokens: fewer–more; H3 correctness: adaptive higher–fixed "
            "higher). H3's non-inferiority check is made on the confirmatory data.", "",
            f"The claims as {CONFIRM} states them:"]
    out += [f"- {name}: {conf['hypotheses'][name].get('claim', 'n/a')}" for name in MEMBERS] + [""]
    out += [f"Sentences from {CONFIRM} (the plan's wording):"]
    out += [f"- {name}: {conf['hypotheses'][name].get('sentence', 'n/a')}" for name in MEMBERS] + [""]
    out += ["## Accuracy per system (correctness)", "", *_md_table(*correctness_rows(conf)), "",
            system_failures_line(conf), ""]
    out += ["## Questions and cost (questions-cost)", "", *_md_table(*questions_cost_rows(conf, inp.desc)), ""]
    out += ["## Values by key", "", "| Key | Value | Slides | Source |", "|---|---|---|---|"]
    out += [f"| {k} | {v[k]} | {', '.join(KEYS[k][0])} | {KEYS[k][1]} |" for k in KEYS if k in v]
    out += ["", "## By hand (analysis plan §13)", ""] + [f"- {sid}, {what}: {rule}" for sid, what, rule in BY_HAND]
    out += ["", f"Render each case with python -m clinforma.eval.case_study <run> --batch {inp.folder}."]
    return clean("\n".join(out) + "\n", "the fill sheet", inp.warnings)


# -- writing into the slides -----------------------------------------------------------------------------------

_SPAN = re.compile(r'<span(?: class="(ph|ph-dark)")? data-fill="([^"]+)">.*?</span>', re.S)
_MARKED = re.compile(r'class="(?:ph|ph-dark|cell-ph)" data-fill="([^"]+)"')
_TABLE = re.compile(r'<table class="tbl" data-fill="([^"]+)"[^>]*>.*?</table>', re.S)
_FRAME = re.compile(r'<div class="frame res-chart" data-fill="([^"]+)">.*?</div>\n', re.S)
_COLUMN = re.compile(r'<div class="res-chart chart-col" data-fill="([^"]+)">\n<div class="chart".*?</div>\n'
                     r'(?:<p class="chart-note">.*?</p>\n)?</div>\n', re.S)
_BANNER = re.compile(r'<p class="small" data-fill="preview"[^>]*>.*?</p>\n', re.S)
_OPEN = re.compile(r"<section[^>]*>\n")
_KEY = re.compile(r'data-fill="([^"]+)"')


def fill_html(text: str, inp: Inputs, v: dict[str, str] | None = None) -> str:
    """The slide with every ``data-fill`` element filled, and the banner at its top for a preview. A key of
    ``placeholders`` keeps its placeholder class, so the value shows as one."""
    v = values(inp) if v is None else v
    open_ = placeholders(inp)
    conf = inp.conf
    tables = {"table.claims": lambda: table_claims(conf), "table.correctness": lambda: table_correctness(conf),
              "table.questions-cost": lambda: table_questions_cost(conf, inp.desc)}
    figs, notes = charts(conf), chart_notes(conf)
    unknown = sorted({k for k in _KEY.findall(text)} - set(KEYS) - {"preview"})
    if unknown:
        raise ValueError(f"unknown data-fill keys: {', '.join(unknown)}")

    def column(m: re.Match) -> str:
        key = m.group(1)
        note = f'<p class="chart-note">{html.escape(notes[key])}</p>\n' if notes.get(key) else ""
        return f'<div class="res-chart chart-col" data-fill="{key}">\n{figs[key]}\n{note}</div>\n'

    def span(m: re.Match) -> str:
        cls, key = m.group(1), m.group(2)
        mark = f' class="{cls or "ph"}"' if key in open_ else ""       # a placeholder still shows as one
        return f'<span{mark} data-fill="{key}">{html.escape(v[key], quote=False)}</span>'

    text = _TABLE.sub(lambda m: tables[m.group(1)](), text)
    text = _FRAME.sub(column, text)
    text = _COLUMN.sub(column, text)
    text = _SPAN.sub(span, text)
    text = _BANNER.sub("", text)
    top = banner(inp)
    if top:
        stamp = (f'<p class="small" data-fill="preview" style="position:absolute; left:128px; top:24px; width:1664px; '
                 f'color:{STAMP_INK}; font-weight:600">{html.escape(top, quote=False)}</p>\n')
        text = _OPEN.sub(lambda m: m.group(0) + stamp, text, count=1)
    return text


def write_into(slides_dir: str | Path, inp: Inputs) -> list[Path]:
    """Fill every slide in ``slides_dir`` that has a ``data-fill`` element (idempotent). Nothing is written when a
    slide holds a key this module does not know, or an element that was not filled (other than ``placeholders``). A
    word plan §14 keeps off the talk is written with a warning that names the slide (``clean``, into
    ``inp.warnings``)."""
    v = values(inp)
    open_ = placeholders(inp)
    new = {}
    for path in sorted(Path(slides_dir).glob("*.html")):
        text = path.read_text()
        if 'data-fill="' not in text:
            continue
        filled = fill_html(text, inp, v)
        left = [k for k in _KEY.findall(filled) if k != "preview" and k not in KEYS]
        if left or any(k not in open_ for k in _MARKED.findall(filled)):
            raise ValueError(f"{path.name}: a data-fill element was not filled")
        new[path] = clean(filled, path.name, inp.warnings)
    for path, text in new.items():
        path.write_text(text)
    return list(new)


def heldout_results(rows: list[dict], folder: str | Path) -> bool:
    """The folder holds held-out results, the only ones ``--into`` writes without ``--allow-dev`` (plan §15): its
    name says held-out, every row comes from a held-out task set, and ``fullscore.json``, where it says, agrees.
    ``rows.is_heldout`` answers another question (may anything name a task?) and says yes at any one sign."""
    folder = Path(folder)
    if "heldout" not in folder.resolve().name or not rows or not all(is_heldout([r]) for r in rows):
        return False
    try:
        said = json.loads((folder / PROVENANCE).read_text()).get("heldout") if (folder / PROVENANCE).is_file() else None
    except ValueError:
        return False
    return said is not False


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m clinforma.eval.slides", description=__doc__.splitlines()[0])
    ap.add_argument("eval_dir", help="the full-data batch folder, e.g. results/eval/heldout-full")
    ap.add_argument("--charts", metavar="DIR", help="also write the chart fragments to DIR")
    ap.add_argument("--into", metavar="SLIDES_DIR", help="write every value, table and chart into the slides there")
    ap.add_argument("--allow-dev", action="store_true", help="allow --into from a batch that is not held-out (a "
                                                             "preview copy, marked at the top of every slide)")
    ap.add_argument(PREVIEW_OPTION, action="store_true",
                    help="let a held-out folder that is not scored on the full data through, as a demo preview: "
                         "everything printed and written then says so (analysis plan §3)")
    args = ap.parse_args(argv)
    d = Path(args.eval_dir)
    if not (d / "scores.jsonl").is_file():
        ap.error(f"no scores.jsonl in {d}")
    rows = load_rows(d)
    heldout, results = is_heldout(rows, d), heldout_results(rows, d)
    if args.into and not results and not args.allow_dev:
        ap.error(f"{d.name} is not a held-out batch (its name, the task set of every row and fullscore.json must say "
                 "so); development numbers never go on the slides (--allow-dev for a preview copy)")
    try:
        stamp = check(d, rows, heldout=heldout, demo_preview=args.demo_preview)
        inp = read_inputs(d, rows, stamp, heldout=heldout, dev=not results)
        sheet = fill_sheet(inp)
    except (DemoPreviewRefused, SlidesError) as e:
        ap.error(str(e))
    print(sheet, end="")
    if args.charts:
        out = Path(args.charts)
        out.mkdir(parents=True, exist_ok=True)
        top = (f'<p class="small" style="color:{STAMP_INK}; font-weight:600">{html.escape(banner(inp), quote=False)}'
               '</p>\n' if banner(inp) else "")
        for key, svg in charts(inp.conf).items():
            (out / f"{key.replace('.', '_').replace('-', '_')}.html").write_text(top + svg + "\n")
        print(f"charts: {out}/chart_correctness.html, {out}/chart_questions_cost.html")
    if args.into:
        for path in write_into(args.into, inp):
            print(f"wrote {path}")
    for w in inp.warnings:                     # counts and slide names only: nothing names a task
        print(f"warning: {w}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
