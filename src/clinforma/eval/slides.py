"""Values, tables and native charts for the Dec 7 slides, from the analysis outputs of a full-data batch folder.

    python -m clinforma.eval.slides results/eval/heldout-rev6a-full --seconds-from results/eval/heldout-rev3-full
    python -m clinforma.eval.slides results/eval/heldout-rev6a-full --seconds-from results/eval/heldout-rev3-full \
        --into docs/slides/project/slides
    python -m clinforma.eval.slides results/eval/<name> --charts <dir>         # chart fragments too

What the talk shows (Howie, Dec 6: the result slides say less, so that the main line is clear; analysis plan §16).
Each result slide holds one sentence at 38 px, one chart across the slide with its values written at the marks, and
one line under it. The sentences are the ``find.*`` keys: each is worded from the numbers, says more than a count
("every task", "more", "fewer", "none") only when the counts say so, and gives the plain counts otherwise. The
charts are the task grid (which systems got each task right, as counts of patterns), the must-ask answers received
beside the median tokens with the list price under them, and the wrong runs by cause. The closing slide answers the
research question in one sentence, with what the questions bought, what the adaptive graph's routing did and what
the auditor did, and its limits line says how many of the four claims the tests bear out.

What stays in the fill sheet (for the report and for questions): the table of the four claims P, H1, H2 and H3
with what plan §5 gives each on run 0, the 95% intervals, the splits, the p-values, the questions under an
unmatched key, and the tables per system. There the rules of plan §14 hold as before: every accuracy carries its
interval and the number of tasks, every comparison its split, key-matched recall is called "must-ask answers
received (key-matched)", and H3 reads "[ratio] of the tokens; correctness difference X points (interval), split;
non-inferiority (20 points) shown" or "not shown" (``ni_shown``, as ``analysis.non_inferior`` makes it; confirm's
own verdict when it gives one). Nothing this module words says "supported", "matches", "tie", "same accuracy" or
"no difference" (``BANNED``). A text that holds one anyway (a value from an input) is printed and written as it
is, with a warning that names the slide and the word (Howie, Dec 4: a rule of wording warns instead of refusing).

Where the numbers come from. The folder is one that ``fullscore apply`` wrote (every run scored on full MIMIC-IV
and the hidden patients, plan §3), after ``confirm --interim``, ``describe`` and ``errors`` ran on it:
- ``confirm_interim.json``: the four claims (estimate, interval, split, p or "not testable" with its k, interim
  verdict); accuracy per system (mean over tasks, Wilson interval, number of tasks; correct, runs but wrong,
  failed); must-ask answers received (key-matched) per system with its interval; tokens per run (median and
  quartiles). The analysis code decides every one of these (plan §2); this module only words and draws them.
- ``describe.json``: the auditor as a gate (repaired and regressed runs, wrong final configs that passed the
  audit), the questions under an unmatched key out of all questions, and the list-price dollars per run.
- ``summary.json`` (``report.write_report``) only for what those two do not hold: the median time of a run over
  first attempts (``seconds_p50``; the times in ``describe.json`` include rows from reruns). A run that replays model
  calls another batch's run made (a revision replayed from the response cache) did not measure their time:
  ``--seconds-from`` names that batch, and each such run takes the measured time of the same task's run there
  (``run_seconds``); without it the slides are refused.
- ``error_counts.json`` (``errors``) for the error categories of the wrong runs (``table.errors``, and the lines
  ``errors.line`` and ``errors.systems`` of the fill sheet): counts per run index, system and category, which name no
  task and no run (a held-out folder holds no per-run analysis, CLAUDE.md hard rule 2). When it is missing, they stay
  marked placeholders (``class="ph"`` on a value, ``class="cell-ph"`` on the table's one cell), with a warning.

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

The fill sheet gives every value with its source (``KEYS``); a key that no slide shows is kept there for the
report ("fill sheet only"). ``--into`` writes them into the slides of
``docs/slides/project/slides``: every element marked ``data-fill="KEY"`` (a value, a table or a chart), so a
re-run replaces them. The case-study placeholders have no key: plan §13 picks those cases, and they are filled by
hand from ``case_study``. ``--into`` refuses a batch that is not held-out (``heldout_results``: its name, the task
set of every row and ``fullscore.json`` must all say so) unless ``--allow-dev`` is given for a preview copy:
development numbers never go on the slides as the result (plan §15), and such a copy says so at the top of every
slide written.

Versions (Dec 5). The systems were revised after run 0 (post-hoc: a system revised on held-out results has no
held-out result of its own, so every slide that shows a revision says so). ``--version KEY=FOLDER`` (repeatable, in
order) reads another full-data folder of the same tasks, checked as the main one is; an element marked
``data-fill="KEY:<key>"`` is filled from that folder, one without a prefix from the main folder (run 0 of the
frozen systems). ``TREND_KEYS`` span the main folder and every version in order: the tasks correct per system and
version (``trend.chart``), and the must-ask answers received and the median tokens from the main folder to the
last version (``trend.questions``). Since the redesign of Dec 5 the deck shows the final systems alone, from one
folder (``results/eval/heldout-rev6a-full`` since Dec 6, the final systems; its adaptive runs replay the model calls
of ``heldout-rev3-full``, whose measured times ``--seconds-from`` gives): it holds no prefixed key and no trend key,
so ``--version`` and ``TREND_KEYS`` (kept, and tested) fill nothing on it.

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
from clinforma.eval.report import replays_another_run
from clinforma.eval.rows import cell, is_heldout, library_messages_silenced, load_rows
from clinforma.eval.stats import quantile

CONFIRM, DESCRIBE, SUMMARY, ERRORS = "confirm_interim.json", "describe.json", "summary.json", COUNTS_JSON
SYSTEMS = ("single", "fixed", "adaptive")
MEMBERS = ("P", "H1", "H2", "H3")
NAMES = {"single": "Single agent", "fixed": "Fixed workflow", "adaptive": "Adaptive graph"}
COLOR = {"single": "#257DE0", "fixed": "#F47230", "adaptive": "#00B894"}  # the figures' fixed slots
OTHER = "#5F6673"
INK, GRID, BASELINE = "#1C1D21", "#E4E1D9", "#9C978C"
STAMP_INK = "#DC3C3D"  # the preview stamp, as in the figures
AUDITED = ("fixed", "adaptive")  # the systems with the independent auditor
WIDTH = 856  # the trend chart's column: 1664 - 760 (table column) - 48 (gap)
FULL = 1664  # a chart across the slide's content width (the three charts of the talk)
PLOT_X = 325.0  # where the marks of a full-width chart start; the system names stand left of it
NAME_W = 290  # the width of the system names' column
RING = "#9C978C"  # an empty mark (a task a system did not get right, a cause with no wrong run): the deck's
# baseline grey, which still shows on a projector
TRACK = "#F1EEE7"  # the full length of a share's bar (the deck's tint)
MAX_PINNED = 24  # Slides holds a slide read-only past 24 positioned children in one <div>
BAR = 24  # bar thickness cap
MINUS = "−"
RECEIVED = "Must-ask answers received (key-matched)"  # plan §14: the name of key-matched recall
RECEIVED_SHORT = "Received (key-matched)"  # the same, where a chart title or a table header has no room
ONE_RUN = "One run per task"  # plan §14 as amended on Dec 5: runs 1 and 2 were dropped, run 0 is the only run
MAIN_LABEL = "Run 0"  # the main folder's name on the trend chart: the frozen systems' run
NI_MARGIN = -0.20  # plan §4 and §5: H3's non-inferiority margin, 20 points (analysis.MARGIN)
DEV_LINE = ("Development batch: the prompts were tuned on these tasks (analysis plan §15). Never on the slides as "
            "the result.")
NOT_TESTABLE = "fewer than 6 cannot be tested"  # plan §5: a member needs k of at least 6
BANNED = re.compile(r"\b(supported|unsupported|matches|tie|ties|tied|same\s+accuracy|no\s+difference)\b", re.I)
"""Words plan §14 keeps off the talk: "supported" belongs to the confirmatory data, the others are never used."""

KEYS: dict[str, tuple[tuple[str, ...], str]] = {
    "tasks.total": (("evaluation", "takeaways"), f"{CONFIRM}: n_tasks + n_left_out"),
    "tasks.count": ((), f"{CONFIRM}: n_tasks"),
    "tasks.counting": ((), f"{CONFIRM}: n_tasks, n_left_out"),
    "find.correct": (("correctness",), f"{CONFIRM}: secondary.differences, the splits of fixed and of adaptive "
                                       "against single; secondary.accuracy, correct"),
    "find.gap": ((), f"{CONFIRM}: n_tasks; secondary.accuracy, correct of adaptive and single; "
                                   "hypotheses.P.k (fewer than 6 tasks differ: no test, plan §5)"),
    "find.questions": (("questions-cost",), f"{CONFIRM}: secondary, the must-ask answers received (key-matched), "
                                            f"mean, and the tokens, median, per system; {DESCRIBE}: cost, tokens "
                                            "mean (\"fewer tokens\" is said plainly when median and mean agree)"),
    "find.asked": (("questions-cost",), f"{DESCRIBE}: clarification, questions per system, over the tasks of "
                                        f"{CONFIRM} (n_tasks)"),
    "find.errors": (("auditor",), f"{ERRORS}: the wrong runs of run 0 per system, and those without a must-ask "
                                  "answer (with those that asked under an unmatched key)"),
    "find.fullonly": (("auditor",), f"{ERRORS}: the wrong runs of fixed and adaptive, and those that differ only "
                                    f"on the full data; {DESCRIBE}: gate, wrong_final (the runs that find.auditor, "
                                    "the sentence before it, names)"),
    "find.auditor": (("auditor",), f"{DESCRIBE}: gate of fixed and adaptive: repaired of the runs wrong before, "
                                   "regressed of right_before, wrong_final_passed of wrong_final"),
    "find.left": ((), f"{DESCRIBE}: gate of fixed and adaptive, as find.auditor; {ERRORS}: the wrong runs "
                                  "of fixed and adaptive, and those that differ only on the full data (\"most\" when "
                                  "more than half)"),
    "find.answer": (("takeaways",), f"{CONFIRM}: n_tasks; secondary.accuracy, correct; secondary.tokens, median; "
                                    f"{DESCRIBE}: cost, tokens mean"),
    "find.asking": (("takeaways",), f"{CONFIRM}: secondary, the must-ask answers received (key-matched), mean per "
                                    "system, in tenths"),
    "find.adaptive": (("takeaways",), f"{DESCRIBE}: cost, specialists_per_task of adaptive (min, max) and of fixed, "
                                      f"and tokens mean; {CONFIRM}: secondary.tokens, median"),
    "find.confirmed": (("takeaways",), f"{CONFIRM}: hypotheses, the verdict of P, H1, H2 and H3"),
    "patterns.line": ((), f"{CONFIRM}: the runs of run 0 it counts (scores.jsonl), per task which systems are "
                          "correct; counts of tasks only"),
    "say.P": ((), f"{CONFIRM}: hypotheses.P"),
    "say.H1": ((), f"{CONFIRM}: hypotheses.H1"),
    "say.H2": ((), f"{CONFIRM}: hypotheses.H2, and unmatched_questions per system"),
    "say.H3": ((), f"{CONFIRM}: hypotheses.H3"),
    "counts.correct": ((), f"{CONFIRM}: secondary.accuracy, correct and n_tasks"),
    "cmp.fixed": ((), f"{CONFIRM}: secondary.differences, fixed vs single"),
    "p.short": ((), f"{CONFIRM}: hypotheses.P"),
    "h2.short": ((), f"{CONFIRM}: hypotheses.H2.comparisons"),
    "h3.short": ((), f"{CONFIRM}: hypotheses.H3"),
    "h1.runs": ((), f"{CONFIRM}: hypotheses.H1.n_runs"),
    "h1.before.correct": ((), f"{CONFIRM}: hypotheses.H1.before"),
    "h1.before.rbw": ((), f"{CONFIRM}: hypotheses.H1.before"),
    "h1.before.failed": ((), f"{CONFIRM}: hypotheses.H1.before"),
    "h1.after.correct": ((), f"{CONFIRM}: hypotheses.H1.after"),
    "h1.after.rbw": ((), f"{CONFIRM}: hypotheses.H1.after"),
    "h1.after.failed": ((), f"{CONFIRM}: hypotheses.H1.after"),
    "gate.repaired": ((), f"{DESCRIBE}: gate of fixed and adaptive, repaired of the runs wrong before"),
    "gate.regressed": ((), f"{DESCRIBE}: gate of fixed and adaptive, regressed of the runs correct before"),
    "gate.passed": ((), f"{DESCRIBE}: gate of fixed and adaptive, wrong_final_passed of wrong_final"),
    "errors.line": ((), f"{ERRORS}: the wrong runs of run 0 per category, three systems"),
    "errors.systems": ((), f"{ERRORS}: the wrong runs of run 0 per system and category"),
    "ma.runs": ((), f"{CONFIRM}: secondary.accuracy of fixed and adaptive, runs"),
    "ma.correct": ((), f"{CONFIRM}: secondary.accuracy of fixed and adaptive, correct"),
    "ma.wrong": ((), f"{CONFIRM}: secondary.accuracy of fixed and adaptive, runs but wrong and failed"),
    "acc.adaptive": ((), f"{CONFIRM}: secondary.accuracy, adaptive mean"),
    "acc.adaptive.interval": ((), f"{CONFIRM}: secondary.accuracy, adaptive low and high"),
    "use.tokens": ((), f"{CONFIRM}: secondary.tokens, adaptive median"),
    "use.usd": ((), f"{DESCRIBE}: cost, adaptive usd_list mean"),
    "use.seconds": ((), f"{SUMMARY}: adaptive seconds_p50 (first attempts; a run replayed from the cache takes the "
                        "time of the run it replays, --seconds-from; one that also made calls of its own, at most "
                        "that time plus its own)"),
    "table.claims": ((), f"{CONFIRM}: hypotheses, and unmatched_questions per system (H2)"),
    "table.correctness": ((), f"{CONFIRM}: secondary.accuracy"),
    "table.questions-cost": ((), f"{CONFIRM}: secondary.recall and secondary.tokens; {DESCRIBE}: clarification "
                                 "(unmatched, questions) and cost (usd_list)"),
    "table.errors": ((), f"{ERRORS}: the wrong runs of run 0 per category and system, with the totals"),
    "chart.correctness": (("correctness",), f"{CONFIRM}: secondary.accuracy, correct, drawn task by task from the "
                                            "runs of run 0 it counts (scores.jsonl): which systems are correct on "
                                            "each task, in the order of the patterns, never of the tasks"),
    "chart.questions-cost": (("questions-cost",), f"{CONFIRM}: secondary.recall, mean and n_tasks (with n_tasks "
                                                  "of the batch, the line under the answers), and "
                                                  f"secondary.tokens, median; {DESCRIBE}: cost, usd_list mean (the "
                                                  "line under the tokens)"),
    "chart.errors": (("auditor",), f"{ERRORS}: the wrong runs of run 0 per system: without a must-ask answer, "
                                   "differing only on the full data, any other category"),
}
"""Every ``data-fill`` key: the slides that show it, with or without a version's prefix, and where its value comes
from (in the main folder, or in the version's folder for ``KEY:<key>``). A key with no slide (an empty tuple) is in
the fill sheet only, for the report and for questions. Since the lean deck of Dec 6 the slides show the ``find.*``
sentences and the three charts; the claims with their intervals, splits and tests are sheet-only."""

TREND_KEYS: dict[str, tuple[tuple[str, ...], str]] = {
    "trend.chart": ((), f"{CONFIRM} of the folder and of every --version, in order: secondary.accuracy, correct "
                        "and n_tasks"),
    "trend.questions": ((), f"{CONFIRM} of the folder and of the last --version: secondary.recall and "
                            "secondary.tokens, median"),
}
"""The keys that span the main folder and the versions (``--version``); they take no prefix. No slide of the deck
of Dec 5 shows them."""

CASE_ORDER = "task id (ascending, as strings), then system (adaptive, fixed), of run 0"
BY_HAND: tuple[tuple[str, str, str], ...] = ()
"""The placeholders filled by hand. Since Dec 5 the talk shows no held-out case (the live demo is its case, and the
held-out cases of plan §13, picked in the order ``CASE_ORDER`` gives, go to the report), so there are none; an entry
is (slide, placeholder, rule), and the outline must give each."""

ERROR_WORDS = {"failed": "run failed", "answer_not_applied": "answer received but not applied",
               "settled_wrong": "settled decision wrong", FULL_ONLY: "rows differ only on full MIMIC-IV",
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
    seconds_p50: float | None = None    # the adaptive graph's median time, when its runs are timed by another batch
    seconds_from: str | None = None     # that batch (``run_seconds``)
    seconds_bounded: int = 0            # runs that also made calls of their own: the median is an upper bound
    patterns: Counter = field(default_factory=Counter)   # (single, fixed, adaptive) right or not → tasks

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


def _first_runs(rows: list[dict], label: str) -> dict[str, dict]:
    """The first attempts of run 0 of one label, by task (the rows behind the time of a run)."""
    return {str(r.get("task_id")): r for r in rows
            if not r.get("no_row") and (r.get("label") or r.get("system")) == label
            and (r.get("run_index") or 0) == 0 and (r.get("attempt") or 1) == 1}


def run_seconds(rows: list[dict], label: str, source: list[dict],
                source_name: str) -> tuple[float, int, int, int]:
    """The median time of ``label``'s first attempts of run 0, when some of them replay calls another run made.

    A run measured its own time when it replayed nothing that another run's calls got (``replays_another_run``).
    A run that did, and took every reply from the cache, takes the time of the same task's run in ``source``, the
    batch whose calls it replays: that run made every call itself and at least as many as the replay (a replay makes
    the same calls or skips some, so it takes at most that long). A run that replayed some of those calls and made
    the others itself (a revision that leaves the replayed path part of the way, Dec 6) takes at most the source
    run's time plus its own: its replayed calls are some of the source run's, and its own seconds timed the rest; the
    median is then an upper bound. Returns the median, the number of runs timed by ``source``, how many of those
    make fewer calls than their source run, and how many take the bound. SlidesError, by counts only (nothing names
    a task), for a run whose task has no such run in ``source``, or that replays more calls than that run made."""
    src = _first_runs(source, label)
    times, borrowed, fewer, bounded, unfit = [], 0, 0, 0, 0
    for task, r in _first_runs(rows, label).items():
        if not replays_another_run(r):
            times.append(r.get("seconds"))
            continue
        s = src.get(task)
        n = r.get("calls")
        cached = r.get("calls_cached") or 0
        if (s is None or replays_another_run(s) or s.get("seconds") is None
                or not isinstance(n, int) or not isinstance(s.get("calls"), int) or min(cached, n) > s["calls"]
                or (cached < n and r.get("seconds") is None)):
            unfit += 1
            continue
        if cached < n:                           # calls of its own as well: at most the source's time plus its own
            times.append(s["seconds"] + r["seconds"])
            bounded += 1
        else:
            times.append(s["seconds"])
            fewer += n < s["calls"]
        borrowed += 1
    if unfit:
        raise SlidesError(f"--seconds-from {source_name}: {unfit} of the {label} runs that replay calls another run "
                          f"made cannot take a time from it: {source_name} must hold a first attempt of run 0 of the "
                          "same task that made every call itself, with a time and at least as many calls as the run "
                          "replays, and a run that also made calls of its own must have its own time")
    p50 = _num(quantile(times, 0.5))
    if p50 is None:
        raise SlidesError(f"no {label} run of run 0 has a time")
    return p50, borrowed, fewer, bounded


def _wrong(row: dict) -> bool:
    return row["status"] != "correct" or system_failure(row)


def task_patterns(rows: list[dict], labels: list[str]) -> Counter:
    """How many tasks each combination of right and wrong holds: (single, fixed, adaptive) → tasks, over the runs of
    run 0 that confirm counts (``confirm.counted_rows``), one run per system and task. Counts only: the result names
    no task, and the chart made from it orders its columns by pattern."""
    by_task: dict[str, dict[str, bool]] = {}
    for r in rows:
        lab = r.get("label") or r.get("system")
        if lab in labels:
            by_task.setdefault(str(r.get("task_id")), {})[lab] = not _wrong(r)
    return Counter(tuple(t.get(lab, False) for lab in labels) for t in by_task.values())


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


def read_inputs(folder: str | Path, rows: list[dict], stamp: str | None, *, heldout: bool, dev: bool = False,
                seconds_from: tuple[str, list[dict]] | None = None) -> Inputs:
    """The four inputs, each checked against the folder's present rows (``confirm_drift`` for the interim
    analysis); SlidesError when one is missing, other than the error counts, or made from something else. A folder
    with rows of a later run index is read as run 0 alone, with a note (plan §2: the talk uses run 0 only):
    ``describe.json`` and ``summary.json`` are then made from run 0 here (``run_zero_tables``), not read. A missing
    ``error_counts.json``, a ``describe.json`` made before describe counted confirm's cells (``stale_describe``), a
    gate that counts a system failure by its config (``gate_without_plan_9``) and a disagreement with confirm's
    counts (``disagreements``) are warnings. ``seconds_from`` (a batch's name and rows) times the adaptive runs
    that replay calls another run made (``run_seconds``); when some do and it is not given, SlidesError."""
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
        _warn(warnings, f"{folder.name} has no {ERRORS}: the error categories stay marked placeholders; run python "
                        f"-m clinforma.eval.errors {folder}")
    for text in disagreements(conf, desc, errors):
        _warn(warnings, text)
    ad = (conf.get("labels") or {}).get("adaptive", "adaptive")
    replayed = sum(replays_another_run(r) for r in _first_runs(rows, ad).values())
    seconds = source = None
    if replayed:
        if seconds_from is None:
            raise SlidesError(f"{replayed} of the {ad} runs of run 0 in {folder.name} replay model calls that another "
                              "run made, so their time is not measured: give --seconds-from with the batch whose "
                              "calls they replay")
        source = seconds_from[0]
        seconds, borrowed, fewer, bounded = run_seconds(rows, ad, seconds_from[1], source)
        few = ("none makes fewer calls than the run it replays" if fewer == 0 else
               "1 makes fewer calls than the run it replays and takes at most that long" if fewer == 1 else
               f"{fewer} make fewer calls than the runs they replay and take at most that long")
        own = ("" if bounded == 0 else
               f" {bounded} of them also made calls of their own: each takes at most the time of the run it replays "
               "plus its own, so the median is an upper bound.")
        notes.append(f"use.seconds: {borrowed} of the {ad} runs replay model calls that the runs of {source} made, "
                     f"so each takes the measured time of the same task's run there; {few}.{own}")
    else:
        bounded = 0
    patterns = task_patterns(counted.rows, labels)
    acc = (conf.get("secondary") or {}).get("accuracy") or {}
    for i, lab in enumerate(labels):        # one run per task, so the tasks a system has right are its correct runs
        right, said = sum(n for pat, n in patterns.items() if pat[i]), (acc.get(lab) or {}).get("correct")
        if said is not None and right != said:
            raise SlidesError(f"{CONFIRM} counts {said} correct runs of {lab} and the rows of run 0 give {right} "
                              f"tasks: run python -m clinforma.eval.confirm {folder} --interim")
    return Inputs(folder, conf, desc, summary, errors, stamp, dev, notes, warnings, seconds, source, bounded, patterns)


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
    """Plan §14, the talk: "[ratio] of the tokens; correctness difference X points (interval)", with the split of the
    correctness comparison and the non-inferiority check of plan §5 (``ni_text``; run 0 is the only run, Dec 5)."""
    d = h["difference"]
    corr = (f"correctness difference {pts(d['estimate'])} points (95% interval {_span(d['low'], d['high'])}), "
            f"split {_split(d['split'])}")
    return f"{_ratio(h)}; {corr}; {ni_text(h)}"


def say(name: str, h: dict, labels: dict, unmatched: str | None = None) -> str:
    """The talk's sentence on one claim, without its label (the slide puts "one run per task" before it);
    ``unmatched`` goes with H2 only."""
    if name == "H2":
        return say_h2(h, labels, unmatched)
    return {"P": say_p, "H1": say_h1, "H3": say_h3}[name](h)


# -- short forms (the takeaways) and the secondary comparison of fixed with single ----------------------------

def counts_correct(conf: dict) -> str:
    """"single 5, fixed 3, adaptive 2 of 15 tasks correct": run 0 has one run per task, so correct runs are tasks."""
    acc, labels = conf["secondary"]["accuracy"], conf["labels"]
    labs = [labels.get(s, s) for s in SYSTEMS]
    n = max((acc[lab]["n_tasks"] for lab in labs if lab in acc), default=0)
    return ", ".join(f"{s} {acc[lab]['correct'] if lab in acc else 'n/a'}" for s, lab in zip(SYSTEMS, labs)) + \
        f" of {_tasks(n)} correct"


def cmp_fixed(conf: dict) -> str:
    """Fixed minus single in correctness (a secondary comparison, plan §14: "fixed versus single as a secondary
    comparison" of the research question's first half), with its interval and split."""
    labels = conf["labels"]
    c = (conf["secondary"].get("differences") or {}).get(f"{labels['fixed']} vs {labels['single']}")
    if not c or _num(c.get("estimate")) is None:
        return "fixed minus single: not computed"
    if _num(c.get("low")) is None or _num(c.get("high")) is None:
        return f"fixed minus single {pts(c['estimate'])} points on every task, split {_split(c['split'])}"
    return _est(c, "fixed minus single ")


def _short_test(c: dict) -> str:
    k = c.get("k")
    if isinstance(k, int) and k < 6:
        return f"{_tasks(k)} {'differs' if k == 1 else 'differ'}, not testable"
    return p_text(c.get("p"))


def p_short(h: dict) -> str:
    """P in one line: "adaptive minus single −20 points (3 tasks differ, not testable, split 0–3)"."""
    if not h.get("computed"):
        return f"not computed: {h.get('reason')}"
    return f"adaptive minus single {pts(h['estimate'])} points ({_short_test(h)}, split {_split(h['split'])})"


def h2_short(h: dict, labels: dict) -> str:
    """H2 in one line: "fixed +28 points (p = 0.031, split 6–0), adaptive +25 points (p = 0.11, split 6–1)"."""
    if not h.get("computed"):
        return f"not computed: {h.get('reason')}"
    c = h["comparisons"]
    return ", ".join(f"{s} {pts(c[labels[s]]['estimate'])} points ({_short_test(c[labels[s]])}, split "
                     f"{_split(c[labels[s]]['split'])})" for s in AUDITED)


def h3_short(h: dict) -> str:
    """H3 in one line: "0.66 of the tokens (p < 0.001); correctness −7 points (−28 to +14), non-inferiority (20
    points) not shown"."""
    if not h.get("computed") or _num(h.get("ratio")) is None:
        return f"token ratio not computed; {ni_text(h)}"
    d = h["difference"]
    corr = (f"correctness {pts(d['estimate'])} points" + (f" ({_span(d['low'], d['high'])})"
                                                          if _num(d.get("low")) is not None else " on every task"))
    return f"{h['ratio']:.2f} of the tokens ({_short_test(h)}); {corr}, {ni_text(h)}"


# -- the claims table ------------------------------------------------------------------------------------------

# Column widths in percent of the 1664-px table, measured in Chrome at 24-px Inter with the cell padding CELL_PAD (a
# browser adds the padding to the widths and scales the columns back to the table): every cell fits one line except
# H2's (two lines), with 18 px or more to spare.
CLAIMS_HEAD = (("Claim", 31), ("Estimate (95% interval)", 25), ("Split", 7.5), ("Test", 12.5), ("Verdict", 24))
CLAIM_LABELS = {"P": f"P (primary) · correct: adaptive {MINUS} single",
                "H1": f"H1 · runs but wrong: before {MINUS} after audit",
                "H2": f"H2 · must-ask answers received (key-matched): fixed, adaptive {MINUS} single",
                "H2 unmatched": f"H2 · {UNMATCHED}",
                "H3": "H3 · tokens: adaptive / fixed",
                "H3 correctness": f"H3 · correctness: adaptive {MINUS} fixed"}
"""The rows of the claims table: what each estimate measures and its sign. The question slide states the claims in
full (plan §4); the fill sheet gives them as ``confirm`` words them. H3 takes two rows: the token test, which §5
gives on run 0, and the correctness difference with its non-inferiority check (``ni_shown``). Under
H2 a row of two cells gives the questions under an unmatched key per system (plan §14: beside the must-ask answers
received); its second cell spans the other columns. In the H2 cells it would take two more lines, and the slide has
room for one."""


def ni_shown(h3: dict) -> bool | None:
    """H3's non-inferiority check (plan §5): ``confirm``'s verdict when it gives one; otherwise read off its interval
    for adaptive minus fixed as ``analysis.non_inferior`` makes it: shown when the lower limit, unrounded, is above -20
    points, or when the two systems have the same share of correct runs on every task (then confirm gives a zero
    difference and no limits). None when the difference was not computed. Run 0 is the frozen systems' only run
    (Dec 5), so the check is made on it; with one run it is the exact rule of plan §5."""
    if h3.get("non_inferior") is not None:
        return bool(h3["non_inferior"])
    d = h3.get("difference") or {}
    low, est = _num(d.get("low")), _num(d.get("estimate"))
    if low is None:
        return None if est is None else est == 0
    return low > NI_MARGIN


def ni_text(h3: dict) -> str:
    ni = ni_shown(h3)
    return "non-inferiority (20 points) not computed" if ni is None else \
        f"non-inferiority (20 points) {'shown' if ni else 'not shown'}"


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
    """H3's second row: adaptive minus fixed in correctness, adaptive higher first, with the non-inferiority check of
    plan §5 (``ni_shown``)."""
    d = h3["difference"]
    ni = ni_shown(h3)
    verdict = "not computed" if ni is None else "shown" if ni else "not shown"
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
    head = [("System", 27.5), (f"Correct, {_tasks(n)}", 25.9), ("95% interval", 16.6), ("Runs but wrong", 17.4),
            ("Failed", 12.6)]     # in a 760-px column, each cell on one line and a header on two at most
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
    head = [("System", 26.5), (f"{RECEIVED_SHORT}, {_tasks(rec['n_tasks'])}", 28), ("Questions, unmatched key", 20.3),
            ("Median tokens", 14.4), ("$ / run", 10.8)]     # in a 760-px column, each body cell on one line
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


CELL_PAD = "8px"
"""Every table cell's padding, set on the cell: Slides pads a cell 0.35em 0.6em unless the cell sets its own, and
the column widths are measured with this one."""


def _html_table(key: str, head, rows, mark: bool = False) -> str:
    """The table with its column widths fixed (``table-layout:fixed``), as measured for one line per cell with the
    padding ``CELL_PAD``; a column with a third item, as ("Single", 16, "right"), is aligned so. A row with fewer
    cells than the head has its last cell span the columns left; a row of one cell spans them all. ``mark`` makes
    the first cell of each row a marked placeholder (``class="cell-ph"`` with the key: ``placeholders``)."""
    def style(j: int) -> str:
        return f"padding:{CELL_PAD}" + (f"; text-align:{head[j][2]}" if len(head[j]) > 2 else "")

    th = "".join(f'<th style="width:{col[1]}%; {style(j)}">{html.escape(col[0])}</th>' for j, col in enumerate(head))

    def tds(r: list[str]) -> str:
        cells = [f'<td style="{style(j)}">{_cell(c)}</td>' for j, c in enumerate(r[1:], 1)]
        if 1 < len(r) < len(head):
            cells[-1] = f'<td colspan="{len(head) - len(r) + 1}" style="{style(len(r) - 1)}">{_cell(r[-1])}</td>'
        return "".join(cells)

    first = f'class="cell-ph" data-fill="{key}"' if mark else 'class="rowh"'

    def lead(r: list[str]) -> str:
        span = f' colspan="{len(head)}"' if len(r) == 1 < len(head) else ""
        return f'<td {first}{span} style="{style(0)}">{_cell(r[0])}</td>'

    trs = "".join(f"\n<tr>{lead(r)}{tds(r)}</tr>" for r in rows)
    return (f'<table class="tbl" data-fill="{key}" style="table-layout:fixed">\n<tr class="tbl-hd">{th}</tr>{trs}'
            '\n</table>')


def _md_table(head, rows) -> list[str]:
    return (["| " + " | ".join(col[0] for col in head) + " |",
             "|" + "".join("---:|" if col[2:] == ("right",) else "---|" for col in head)]
            + ["| " + " | ".join(c.replace("|", "\\|") for c in [*r, *[""] * (len(head) - len(r))]) + " |"
               for r in rows])


def table_claims(conf: dict) -> str:
    return _html_table("table.claims", CLAIMS_HEAD, claim_rows(conf))


def table_correctness(conf: dict) -> str:
    return _html_table("table.correctness", *correctness_rows(conf))


def table_questions_cost(conf: dict, desc: dict) -> str:
    return _html_table("table.questions-cost", *questions_cost_rows(conf, desc))


# Column widths in percent of the 760-px column, measured at 24-px Inter (PIL, the static fonts, which run wider than
# the web font) with the cell padding CELL_PAD, scaled back to the table as a browser does: the first column has
# 363 px for its text, so every row word fits one line with 23 px or more to spare ("Answer received but not
# applied", 367 px, takes two), and each count column 111 px, 6 px more than "Adaptive" in bold.
ERRORS_HEAD = (("Why the run is wrong", 52), ("Single", 16, "right"), ("Fixed", 16, "right"),
               ("Adaptive", 16, "right"))
ERROR_ROWS = {"failed": "Run failed", "missed_question": "No must-ask answer received",
              "answer_not_applied": "Answer received but not applied", "answer_withheld": "Answer withheld",
              "settled_wrong": "Settled decision wrong", FULL_ONLY: "Differs only on full MIMIC-IV",
              "demo_only": "Differs only on the demo rows", "other": "Other hidden rows differ",
              NO_STATE: "Not analysed"}
"""The rows of ``table.errors``, in the order that breaks a tie of their totals (``errors.CATEGORIES``; the runs that
asked under an unmatched key are counted under missed_question)."""
ERRORS_TOTAL = "All wrong runs"


def _no_counts(folder: Path) -> str:
    return f"n/a (run python -m clinforma.eval.errors {folder})"


def _merged(by_category: dict | None) -> Counter:
    """A system's wrong runs per category, with those that asked under an unmatched key under missed_question."""
    cats = Counter(by_category or {})
    cats["missed_question"] += cats.pop("asked_unmatched", 0)
    return cats


def errors_rows(counted: dict | None, folder: Path) -> tuple[tuple, list[list[str]]]:
    """``table.errors``: the wrong runs of run 0 per category and system (``error_counts.json``), a row per category
    with a run in some system, the largest three-system total first (a tie in the order of ``ERROR_ROWS``; a category
    it does not know last, by its name), then the totals. Counts only: nothing names a task. Without the file, one
    cell that says how to make it (a marked placeholder on the slides)."""
    if counted is None:
        return ERRORS_HEAD, [[_no_counts(folder)]]
    by_system = (counted.get("counts") or {}).get("0", {})
    per = {s: _merged(by_system.get(s)) for s in SYSTEMS}
    order = list(ERROR_ROWS)
    cats = {c for s in SYSTEMS for c, n in per[s].items() if n}
    ranked = sorted(cats, key=lambda c: (-sum(per[s][c] for s in SYSTEMS),
                                         order.index(c) if c in order else len(order), c))
    rows = [[ERROR_ROWS.get(c, c), *(str(per[s][c]) for s in SYSTEMS)] for c in ranked]
    return ERRORS_HEAD, rows + [[ERRORS_TOTAL, *(str(sum(per[s].values())) for s in SYSTEMS)]]


def table_errors(counted: dict | None, folder: Path) -> str:
    return _html_table("table.errors", *errors_rows(counted, folder), mark=counted is None)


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
        return _no_counts(folder)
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


def errors_by_system(counted: dict | None, folder: Path) -> str:
    """The wrong runs of run 0 per system, each with its categories that are not zero, largest first:
    "single 7: no must-ask answer received 6, other hidden rows differ 1 · fixed 5: ..." (``error_counts.json``)."""
    if counted is None:
        return _no_counts(folder)
    by_system = (counted.get("counts") or {}).get("0", {})
    out = []
    for s in SYSTEMS:
        cats = _merged(by_system.get(s))
        words = {**ERROR_WORDS, "missed_question": "no must-ask answer received"}
        items = sorted(((n, c) for c, n in cats.items() if n), key=lambda x: (-x[0], x[1]))
        total = sum(n for n, _ in items)
        out.append(f"{s} {total}" + (": " + ", ".join(f"{words.get(c, c)} {n}" for n, c in items) if items else ""))
    return " · ".join(out)


# -- the sentences of the talk (Dec 6) --------------------------------------------------------------------------
# The deck of Dec 6 says each result once, in plain words, over one chart; the intervals, splits and tests stay in
# the fill sheet, for the report and for questions (Howie, Dec 6; analysis plan §16). Each sentence is worded from
# the numbers. One that says more than a count ("every task", "more", "fewer", "none") is written only when the
# counts say so, and gives the plain counts otherwise. Counts follow the usual rule of running text: one to nine in
# words, 10 and more in digits.

SMALL = ("none", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")
MULTI = "multi-agent"  # the fixed workflow and the adaptive graph together, as the talk names them


def _word(n: int) -> str:
    """A count as running text writes it: "none", "one" to "nine", then digits."""
    return SMALL[n] if 0 <= n < len(SMALL) else str(n)


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _right(conf: dict) -> dict[str, int]:
    """Tasks right per system: one run per task, so its correct runs (``secondary.accuracy``)."""
    acc, labels = conf["secondary"]["accuracy"], conf["labels"]
    return {s: int((acc.get(labels.get(s, s)) or {}).get("correct") or 0) for s in SYSTEMS}


def _medians(conf: dict) -> dict[str, float | None]:
    tok, labels = conf["secondary"]["tokens"]["systems"], conf["labels"]
    return {s: _num((tok.get(labels.get(s, s)) or {}).get("median")) for s in SYSTEMS}


def _received(conf: dict) -> dict[str, float | None]:
    rec, labels = conf["secondary"]["recall"]["systems"], conf["labels"]
    return {s: _num((rec.get(labels.get(s, s)) or {}).get("mean")) for s in SYSTEMS}


def _both(values: dict, better: Callable[[float, float], bool]) -> bool:
    """Both multi-agent systems against the single agent, on values that are all there."""
    base = values["single"]
    return base is not None and all(values[s] is not None and better(values[s], base) for s in AUDITED)


def counts_right(conf: dict) -> str:
    """The plain counts, where a sentence cannot say more: "Tasks right, of 15: single agent 8, fixed workflow 10,
    adaptive graph 10."."""
    right = _right(conf)
    return (f"Tasks right, of {conf['n_tasks']}: " + ", ".join(f"{_name(s).lower()} {right[s]}" for s in SYSTEMS)
            + ".")


def find_correct(conf: dict) -> str:
    """Correctness in one sentence. When every task the single agent got right is one that both multi-agent systems
    got right too (each one's paired split against it is k–0, ``secondary.differences``), it says so, with the tasks
    each added; otherwise the three counts."""
    labels, d = conf["labels"], conf["secondary"].get("differences") or {}
    splits = [tuple((d.get(f"{labels[s]} vs {labels['single']}") or {}).get("split") or ()) for s in AUDITED]
    if all(len(sp) == 2 and sp[0] > 0 and sp[1] == 0 for sp in splits):
        (a, _), (b, _) = splits
        more = f"{_word(a)} more each" if a == b else f"{_word(a)} and {_word(b)} more"
        return f"Both {MULTI} systems got every task the single agent got right, and {more}."
    return counts_right(conf)


def find_gap(conf: dict) -> str:
    """The tasks, one run each, and, where the adaptive graph is ahead of the single agent on fewer tasks than a test
    needs (P's k below 6, plan §5), that the gap is too small for one. Fill sheet only since Dec 7 (Howie: the limits
    are said once, on the closing slide); it was the line under the correctness chart."""
    right, p = _right(conf), conf["hypotheses"]["P"]
    gap, k = right["adaptive"] - right["single"], p.get("k")
    base = f"{_tasks(conf['n_tasks'])}, one run each"
    if p.get("computed") and isinstance(k, int) and k < 6 and gap > 0:
        return f"{base}: a {_word(gap)}-task gap is too small for a significance test."
    return base + "."


def _token_means(conf: dict, desc: dict) -> dict[str, float | None]:
    """Mean tokens per run and system (``describe.json``). With one run per task, the order of the means is the order
    of the totals over the tasks."""
    labels = conf["labels"]
    return {s: _num((((desc.get("cost") or {}).get(labels[s]) or {}).get("tokens") or {}).get("mean"))
            for s in SYSTEMS}


def _fewer_tokens(conf: dict, desc: dict) -> str:
    """How a sentence may say that both multi-agent systems used fewer tokens than the single agent: plainly when
    their median and their mean per run are both lower (the total over the tasks is then lower too), "in a typical
    run" when only the median is, and not at all ("") otherwise."""
    if not _both(_medians(conf), lambda a, b: a < b):
        return ""
    plain = _both(_token_means(conf, desc), lambda a, b: a < b)
    return "used fewer tokens" if plain else "used fewer tokens in a typical run"


def find_questions(conf: dict, desc: dict) -> str:
    """Questions and tokens in one sentence: what both multi-agent systems have against the single agent, in must-ask
    answers received (the mean over the underspecified tasks) and in tokens per run (``_fewer_tokens``)."""
    more = _both(_received(conf), lambda a, b: a > b)
    fewer = _fewer_tokens(conf, desc)
    if more and fewer:
        return f"The {MULTI} systems received more of the must-ask answers, and {fewer}."
    if more:
        return f"The {MULTI} systems received more of the must-ask answers."
    return "Must-ask answers received and tokens per run, by system."


def _per_task(k: int) -> str:
    return "less than one question" if k == 0 else f"about {_word(k)} question{'' if k == 1 else 's'}"


def _about(k: int) -> str:
    """The count alone, after a count that said "questions": "about one", "less than one"."""
    return _per_task(k).rsplit(" question", 1)[0]


def _asked_per_task(conf: dict, desc: dict) -> dict[str, int] | None:
    """Questions per task and system: every question over every task, to the nearest whole question. None when a
    count is missing."""
    n, labels = conf["n_tasks"], conf["labels"]
    q = {s: (desc.get("clarification", {}).get(labels[s]) or {}).get("questions") for s in SYSTEMS}
    if not n or any(not isinstance(v, int) for v in q.values()):
        return None
    return {s: int(q[s] / n + 0.5) for s in SYSTEMS}


def find_asked(conf: dict, desc: dict) -> str:
    """What the answers cost the user: the questions each system asked per task (``_asked_per_task``)."""
    per = _asked_per_task(conf, desc)
    if per is None:
        return "n/a"
    if per["single"] == per["fixed"] == per["adaptive"]:
        return f"Each system asked {_per_task(per['single'])} per task."
    single = _about(per["single"])
    if per["fixed"] == per["adaptive"]:
        return f"The {MULTI} systems asked {_per_task(per['fixed'])} per task, the single agent {single}."
    return (f"The fixed workflow asked {_per_task(per['fixed'])} per task and the adaptive graph "
            f"{_about(per['adaptive'])}, the single agent {single}.")


def _wrong_by_cause(counted: dict) -> dict[str, Counter]:
    """Per system, the wrong runs of run 0 by category, with those that asked under an unmatched key under
    missed_question (``_merged``)."""
    by_system = (counted.get("counts") or {}).get("0", {})
    return {s: _merged(by_system.get(s)) for s in SYSTEMS}


def _beyond(inp: Inputs) -> str:
    """The category of a run that passes every hidden patient and still differs: on the full data, or, for a demo
    preview, on the demo rows."""
    return FULL_ONLY if inp.stamp is None else "demo_only"


def find_errors(counted: dict | None, folder: Path) -> str:
    """The wrong runs without a must-ask answer: the single agent's beside the multi-agent systems', as counts of
    their wrong runs, in digits. The plain counts when a side has no wrong run, or when a wrong run was not analysed
    (no saved state): the sentence then says how many, and claims nothing about them."""
    if counted is None:
        return _no_counts(folder)
    per = _wrong_by_cause(counted)
    ws, ms = sum(per["single"].values()), per["single"]["missed_question"]
    wm = sum(sum(per[s].values()) for s in AUDITED)
    mm = sum(per[s]["missed_question"] for s in AUDITED)
    na = sum(per[s][NO_STATE] for s in SYSTEMS)
    if not ws or not wm or na:
        return (f"Wrong runs missing a must-ask answer: single agent {ms} of {ws}, {MULTI} systems {mm} of {wm}"
                + (f"; {na} not analysed" if na else "") + ".")
    def k(n: int) -> str:                      # two counts side by side: digits, as "10 against 8" has them
        return str(n) if n else "none"

    return (f"{_cap(k(ms))} of the single agent’s {ws} wrong run{'' if ws == 1 else 's'} lacked a must-ask answer; "
            f"{k(mm)} of the {MULTI} systems’ {wm} did.")


def find_fullonly(inp: Inputs) -> str:
    """Of the wrong multi-agent runs, those that pass every hidden patient and differ from the reference only on the
    full data, which no agent sees (for a demo preview: only on the demo rows). On the slide it follows
    ``find.auditor``, so it says "of them" when that sentence names the wrong runs it counts (``_audit_changed_nothing``
    and the same number of runs), and names them itself otherwise. Wrong runs that were not analysed are said."""
    if inp.errors is None:
        return _no_counts(inp.folder)
    per, beyond = _wrong_by_cause(inp.errors), _beyond(inp)
    wm, f = sum(sum(per[s].values()) for s in AUDITED), sum(per[s][beyond] for s in AUDITED)
    if not wm:
        return f"No {MULTI} run was wrong."
    g = _pooled_gate(inp)
    whom = ("them" if _audit_changed_nothing(g) and wm == g["wrong_final"] else
            f"the {_word(wm)} wrong {MULTI} runs")
    where = "on full MIMIC-IV, which no agent sees" if beyond == FULL_ONLY else "on the demo rows"
    na = sum(per[s][NO_STATE] for s in AUDITED)
    rest = f"; {_word(na)} {'was' if na == 1 else 'were'} not analysed" if na else ""
    return f"{_cap(_word(f))} of {whom} differ{'s' if f == 1 else ''} from the reference only {where}{rest}."


def _audit_changed_nothing(g: dict) -> bool:
    """The audit repaired and broke nothing, and the audit of every wrong final run is known: the runs wrong before
    it are the wrong runs after it, so one sentence can name them once."""
    known = g["wrong_final"] - g["wrong_final_unknown"]
    return (not g["repaired"] and not g["regressed"] and g["wrong_before"] > 0
            and g["wrong_before"] == g["wrong_final"] == known)


def find_auditor(inp: Inputs) -> str:
    """The auditor in one sentence, from its gate over the fixed and adaptive runs (``describe.json``). When it
    repaired and broke nothing, so that the runs wrong before it are the wrong runs after it: none repaired, and how
    many of them passed every patient it wrote ("test patient", the System Overview slide's name for an audit
    patient; "hidden boundary patients" are the evaluation's own). Otherwise the counts of each, in digits, with the
    wrong final configs that passed where their audits are known."""
    g = _pooled_gate(inp)
    wb, known = g["wrong_before"], g["wrong_final"] - g["wrong_final_unknown"]
    if not wb and not g["wrong_final"]:
        return f"No {MULTI} run was wrong before the audit or after it."
    if _audit_changed_nothing(g):
        caught = wb - g["wrong_final_passed"]          # wrong runs whose final config failed a test patient
        what = (f"caught none of the {_word(wb)} wrong {{}}" if not caught else
                f"caught {_word(caught)} of the {_word(wb)} wrong {{}}, but it repaired none of them")
        if not g["right_before"]:
            return "The auditor’s test patients " + what.format(f"{MULTI} runs") + "."
        return (f"The auditor broke none of the {_word(g['right_before'])} correct {MULTI} runs, and its test "
                "patients " + what.format("ones") + ".")
    passed = (f"; {g['wrong_final_passed']} of the {known} wrong final configs passed every test patient it wrote"
              if known else "")
    return (f"The auditor repaired {g['repaired']} of the {wb} {MULTI} runs that were wrong before it and broke "
            f"{g['regressed']} of the {g['right_before']} correct ones{passed}.")


def find_left(inp: Inputs) -> str:
    """The closing slide's line on the auditor (hypothesis H1): its test patients caught none of the errors left, and
    most or all of those show only on the full data, which no agent sees (for a demo preview: only on the demo rows).
    Said so only when the audit changed nothing, every wrong final config passed every test patient, and every wrong
    run was analysed; otherwise the auditor's own sentence (``find_auditor``)."""
    g = _pooled_gate(inp)
    if inp.errors is None or not _audit_changed_nothing(g) or g["wrong_final_passed"] != g["wrong_before"]:
        return find_auditor(inp)
    per, beyond = _wrong_by_cause(inp.errors), _beyond(inp)
    wm, f = sum(sum(per[s].values()) for s in AUDITED), sum(per[s][beyond] for s in AUDITED)
    if wm != g["wrong_final"] or sum(per[s][NO_STATE] for s in AUDITED):
        return find_auditor(inp)
    head = "The auditor’s test patients caught none of the errors left"
    if 2 * f <= wm:
        return head + "."
    where = "on full MIMIC-IV, which no agent sees" if beyond == FULL_ONLY else "on the demo rows"
    return f"{head}: {'all' if f == wm else 'most'} show only {where}."


def find_answer(conf: dict, desc: dict) -> str:
    """The answer to the research question in one sentence: more tasks exactly right (both multi-agent systems
    against the single agent, as counts) and, where they hold, fewer tokens (``_fewer_tokens``). Otherwise the
    counts."""
    right = _right(conf)
    if not all(right[s] > right["single"] for s in AUDITED):
        return counts_right(conf)
    ours = str(right["fixed"]) if right["fixed"] == right["adaptive"] else f"{right['fixed']} and {right['adaptive']}"
    fewer = _fewer_tokens(conf, desc)
    return (f"The systems with specialty agents got {ours} tasks exactly right against {right['single']}"
            f"{', and ' + fewer if fewer else ''}.")


def find_asking(conf: dict, desc: dict) -> str:
    """What the questions bought, for the closing slide (hypothesis H2): the must-ask answers each side received, as a
    speaker says a share, in tenths ("about nine in ten"; percentages where a share rounds to none or to all of them).
    The questions asked per task are on the questions slide (``find_asked``)."""
    rec = _received(conf)
    if any(v is None for v in rec.values()):
        return "n/a"
    ten = {s: int(10 * rec[s] + 0.5) for s in SYSTEMS}
    if any(t in (0, 10) for t in ten.values()):
        ours = (pct(rec["fixed"]) if pct(rec["fixed"]) == pct(rec["adaptive"]) else
                f"{pct(rec['fixed'])} and {pct(rec['adaptive'])}")
        single = pct(rec["single"])
    else:
        ours = "about " + (_word(ten["fixed"]) if ten["fixed"] == ten["adaptive"]
                           else f"{_word(ten['fixed'])} and {_word(ten['adaptive'])}") + " in ten"
        single = f"about {_word(ten['single'])} in ten"
    return f"They received {ours} of the must-ask answers, the single agent {single}."


def find_adaptive(conf: dict, desc: dict) -> str:
    """What the adaptive graph's routing did: the specialists it called per task (the fewest and the most over the
    tasks) against the fixed workflow's, which calls the same number every time, and its tokens against the other
    two systems' (the median, said plainly when the mean agrees)."""
    labels, tok = conf["labels"], _medians(conf)

    def per(s_: str, what: str) -> int | None:
        v = _num((((desc.get("cost") or {}).get(labels[s_]) or {}).get("specialists_per_task") or {}).get(what))
        return None if v is None else int(v + 0.5)

    lo, hi, all_ = per("adaptive", "min"), per("adaptive", "max"), per("fixed", "max")
    if None in (lo, hi, all_) or per("fixed", "min") != all_ or any(t is None for t in tok.values()):
        return "n/a"
    called = (f"{_word(lo)} to {_word(hi)} specialists" if lo != hi else
              f"{_word(lo)} specialist{'' if lo == 1 else 's'}")
    not_all = f", not all {_word(all_)}" if hi < all_ else ""
    mean = _token_means(conf, desc)

    def below(v: dict, *others: str) -> bool:
        return v["adaptive"] is not None and all(v[o] is not None and v["adaptive"] < v[o] for o in others)

    typical = "" if below(mean, "fixed", "single") else " in a typical run"   # the median alone (``_fewer_tokens``)
    tokens = (f", and used the fewest tokens{typical}" if below(tok, "fixed", "single") else
              ", and used fewer tokens than the fixed workflow" + ("" if below(mean, "fixed") else " in a typical run")
              if below(tok, "fixed") else "")
    return f"The adaptive graph called {called} per task{not_all}{tokens}."


CONFIRMED = "rejected in the claimed direction"  # confirm's verdict for a claim the data bear out


SHORT_OF = ("not testable", "not rejected")  # verdicts of a test that only fell short: too few tasks differ, or p too high


def find_confirmed(conf: dict) -> str:
    """How many of the four claims the tests bear out, for the closing slide's limits line after "15 tasks, one run
    each:". When none is and every test only fell short (``SHORT_OF``), "too few for statistical confirmation";
    otherwise the count ("none of our four hypotheses statistically confirmed" when one was contradicted or missed
    its condition)."""
    verdicts = [conf["hypotheses"][name].get("verdict") for name in MEMBERS]
    k, n = sum(1 for v in verdicts if v == CONFIRMED), _word(len(MEMBERS))
    if k == 0 and all(v in SHORT_OF for v in verdicts):
        return "too few for statistical confirmation"
    if k == len(MEMBERS):
        return f"all {n} of our hypotheses statistically confirmed"
    return f"{_word(k)} of our {n} hypotheses statistically confirmed"


PATTERN_WORDS = {(True, True, True): "all three", (False, True, True): "fixed and adaptive only",
                 (False, True, False): "fixed only", (False, False, True): "adaptive only",
                 (True, False, False): "single only", (True, True, False): "single and fixed only",
                 (True, False, True): "single and adaptive only", (False, False, False): "none"}
"""The eight combinations of the three systems being right on a task, in the order the chart draws them."""


def patterns_line(patterns: Counter) -> str:
    """The tasks by which systems got them right, as counts: "all three 8 · fixed and adaptive only 1 · ..."."""
    if not patterns:
        return "n/a"
    return " · ".join(f"{words} {patterns[pat]}" for pat, words in PATTERN_WORDS.items() if patterns[pat])


def placeholders(inp: Inputs) -> set[str]:
    """The keys left as marked placeholders on the slides (``class="ph"``, or ``class="cell-ph"`` in a table): the
    error categories without ``error_counts.json`` (Howie, Dec 4: written, marked and warned of, instead of
    refused)."""
    return ({"errors.line", "errors.systems", "table.errors", "find.errors", "find.fullonly"}
            if inp.errors is None else set())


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
    v["find.correct"], v["find.gap"] = find_correct(conf), find_gap(conf)
    v["find.questions"], v["find.asked"] = find_questions(conf, desc), find_asked(conf, desc)
    v["find.errors"], v["find.fullonly"] = find_errors(inp.errors, inp.folder), find_fullonly(inp)
    v["find.auditor"], v["find.answer"] = find_auditor(inp), find_answer(conf, desc)
    v["find.asking"], v["find.confirmed"] = find_asking(conf, desc), find_confirmed(conf)
    v["find.adaptive"], v["find.left"] = find_adaptive(conf, desc), find_left(inp)
    v["patterns.line"] = patterns_line(inp.patterns)
    v["counts.correct"] = counts_correct(conf)
    v["cmp.fixed"] = cmp_fixed(conf)
    v["p.short"] = p_short(h["P"])
    v["h2.short"] = h2_short(h["H2"], labels)
    v["h3.short"] = h3_short(h["H3"])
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
    v["errors.systems"] = errors_by_system(inp.errors, inp.folder)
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
    sec_p50 = (inp.seconds_p50 if inp.seconds_from else
               _num((inp.summary.get("systems", {}).get(ad) or {}).get("seconds_p50")))
    at_most = "at most " if inp.seconds_from and inp.seconds_bounded else ""   # the bound of ``run_seconds``
    v["use.seconds"] = "n/a" if sec_p50 is None else f"{at_most}{sec_p50:.0f} s"
    return v


# -- charts ----------------------------------------------------------------------------------------------------

def _bar(x0: float, xe: float, yc: float, color: str, thick: float = BAR, r: float = 4.0) -> str:
    """A bar from the baseline x0 to xe: ``thick`` px thick, rounded at the data end, square at the baseline."""
    w = xe - x0
    if w <= 0.5:
        return ""
    r = min(r, w)
    y0, y1 = yc - thick / 2, yc + thick / 2
    return (f'<path d="M{x0:.1f},{y0:.1f} H{xe - r:.1f} Q{xe:.1f},{y0:.1f} {xe:.1f},{y0 + r:.1f} V{y1 - r:.1f} '
            f'Q{xe:.1f},{y1:.1f} {xe - r:.1f},{y1:.1f} H{x0:.1f} Z" fill="{color}"/>')


def _whole(text: str) -> str:
    """Text for a slide, escaped, with no line break inside a hyphenated word: a sentence at 38 px must not end a
    line on "must-" (a word joiner after the hyphen, as ``_cell`` puts one after an en dash)."""
    return re.sub(r"(?<=[A-Za-z])-(?=[A-Za-z])", "-" + WORD_JOINER, html.escape(text, quote=False))


def _pin(cls: str, text: str, left: float, top: float, width: float, raw: bool = False) -> str:
    """A label pinned over a chart's drawing. ``raw`` text is HTML this module wrote (a count with its "of n")."""
    return (f'<p class="{cls}" style="position:absolute; left:{left:.0f}px; top:{top:.0f}px; '
            f'width:{width:.0f}px">{text if raw else _whole(text)}</p>')


def _host(height: int, label: str, marks: list[str], pins: list[str], width: int = WIDTH) -> str:
    """One chart: an svg with the marks and the labels pinned over it, in one ``div`` (a host must not hold another
    ``div``: ``_COLUMN`` ends a chart at its first closing tag)."""
    svg = (f'<svg aria-label="{html.escape(label)}" style="position:absolute; left:0; top:0" width="{width}" '
           f'height="{height}" viewBox="0 0 {width} {height}">\n' + "\n".join(m for m in marks if m) + "\n</svg>")
    return f'<div class="chart" style="width:{width}px; height:{height}px">\n{svg}\n' + "\n".join(pins) + "\n</div>"


def _names(ys: list[float]) -> list[str]:
    """The system names left of a full-width chart, one per row."""
    return [_pin("grid-sys", NAMES[s], 0, y - 21, NAME_W) for s, y in zip(SYSTEMS, ys)]


COUNT_W = 200  # the column of counts at the end of the task grid's rows: "10 of 15" at 40 px is 165 px wide
GRID_GROUPS = (("All three systems", ((True, True, True),)),
               ("Multi-agent only", ((False, True, True), (False, True, False), (False, False, True))),
               ("Single agent, not both others", ((True, True, False), (True, False, True), (True, False, False))),
               ("No system", ((False, False, False),)))
"""The columns of the task grid: under each caption the tasks of its patterns (single, fixed, adaptive), in this
order. Every pattern is in one group."""


def chart_correctness(inp: Inputs) -> str:
    """The tasks as a grid: a row per system and a column per task, a filled circle where the system got the task
    right and a ring where it did not, with the system's count at the end of its row. The columns stand in the order
    of ``GRID_GROUPS``, never of the tasks, with a bracket under each group that says who got its tasks right: the
    drawing shows the counts of ``Inputs.patterns`` and names no task. It replaces the bars with their intervals:
    the grid shows that the single agent's tasks lie inside both other rows, and how few the tasks are."""
    pats = inp.patterns
    n = sum(pats.values())
    r, gap, ys = 25.0, 40.0, [86.0, 190.0, 294.0]
    groups = sum(1 for _, group in GRID_GROUPS if any(pats[pat] for pat in group))
    room = FULL - COUNT_W - 24 - (PLOT_X + 2 * r) - gap * (groups - 1)     # the circles end 24 px before the counts
    pitch = min(72.0, room / max(n - 1, 1))
    x = PLOT_X + r
    marks, pins, right = [], [], Counter()
    yb = ys[-1] + r + 26
    for caption, group in GRID_GROUPS:
        cols = [pat for pat in group for _ in range(pats[pat])]
        if not cols:
            continue
        x0 = x
        for pat in cols:
            for s_, y, ok in zip(SYSTEMS, ys, pat):
                right[s_] += ok
                marks.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{r:.0f}" fill="{COLOR[s_]}"/>' if ok else
                             f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{r - 1.5:.1f}" fill="none" stroke="{RING}" '
                             'stroke-width="3"/>')
            x += pitch
        x1 = x - pitch
        marks.append(f'<path d="M{x0 - r:.0f},{yb - 8:.0f} V{yb:.0f} H{x1 + r:.0f} V{yb - 8:.0f}" fill="none" '
                     f'stroke="{BASELINE}" stroke-width="2"/>')
        pins.append(_pin("grid-cap", caption, (x0 + x1) / 2 - 160, yb + 12, 320))
        x += gap
    pins.append(_pin("grid-lab", "One column per task", PLOT_X, 0, 700))     # how many: at the end of each row
    pins.append(_pin("grid-lab", "Right for", 0, yb + 12, NAME_W))
    pins += _names(ys)
    pins += [_pin("grid-n", f'{right[s_]} <span class="grid-of">of {n}</span>', FULL - COUNT_W, y - 24, COUNT_W,
                  raw=True) for s_, y in zip(SYSTEMS, ys)]
    label = "Tasks right per system: " + "; ".join(f"{NAMES[s_]} {right[s_]} of {n}" for s_ in SYSTEMS) + "."
    return _host(int(yb + 46), label, marks, pins, FULL)


def price_line(desc: dict, labels: dict) -> str | None:
    """The list price of a run in words: "About 35 cents a run for each system, at list price." when the three
    means are within 2.5 cents of one multiple of 5; else the three means. None when a mean is missing."""
    usd = [_num((((desc.get("cost") or {}).get(labels[s_]) or {}).get("usd_list") or {}).get("mean"))
           for s_ in SYSTEMS]
    if any(u is None for u in usd):
        return None
    near = 5 * int(100 * sum(usd) / len(usd) / 5 + 0.5)
    if near and all(abs(100 * u - near) <= 2.5 for u in usd):
        return f"About {near} cents a run for each system, at list price."
    return "A run costs " + ", ".join(f"${u:.2f}" for u in usd[:-1]) + f" and ${usd[-1]:.2f}, at list price."


ANSWERS_TITLE, TOKENS_TITLE = "Must-ask answers received", "Tokens per run (median)"


def must_ask_line(conf: dict) -> str:
    """Under the answers panel: what a must-ask answer is, and on how many of the tasks the share is taken (the
    underspecified ones, ``secondary.recall.n_tasks``)."""
    n, u = conf["n_tasks"], conf["secondary"]["recall"]["n_tasks"]
    return ("A must-ask answer settles a label-changing choice the request leaves open. "
            f"Of the {_tasks(n)}, {u} have such a choice.")


def chart_questions_cost(inp: Inputs) -> str:
    """Two panels over the same three rows, each value written at its bar and no axis. Left: must-ask answers
    received (the mean over the underspecified tasks) as a bar on a track that stands for all of them, with the tasks
    it counts under it. Right: median tokens per run as bars from a common zero, with the list price of a run under
    them (``price_line``): fewer tokens are not fewer dollars, and the chart says so itself."""
    conf = inp.conf
    rec, tok = _received(conf), _medians(conf)
    a0, aw, b0, bw = PLOT_X, 520.0, 1085.0, 430.0     # 100% is 520 px; the largest median is 430 px
    ys, th = [96.0, 184.0, 272.0], 44.0
    tmax = max((t for t in tok.values() if t), default=0.0)
    marks = [f'<line x1="{b0:.0f}" y1="{ys[0] - 40:.0f}" x2="{b0:.0f}" y2="{ys[-1] + 40:.0f}" stroke="{BASELINE}" '
             'stroke-width="2"/>']
    pins = [_pin("chart-title", ANSWERS_TITLE, a0, 0, aw + 120), _pin("chart-title", TOKENS_TITLE, b0, 0, FULL - b0)]
    for s_, yc in zip(SYSTEMS, ys):
        marks.append(f'<rect x="{a0:.0f}" y="{yc - th / 2:.0f}" width="{aw:.0f}" height="{th:.0f}" rx="6" '
                     f'fill="{TRACK}"/>')
        if rec[s_] is not None:
            marks.append(_bar(a0, a0 + aw * rec[s_], yc, COLOR[s_], th, 6.0))
        pins.append(_pin("bar-n", pct(rec[s_]), a0 + aw + 16, yc - 23, 120))
        xb = b0 + bw * tok[s_] / tmax if tok[s_] and tmax else b0
        marks.append(_bar(b0, xb, yc, COLOR[s_], th, 6.0))
        pins.append(_pin("bar-n", ktok(tok[s_]), xb + 16, yc - 23, 120))
    pins += _names(ys)
    under = ys[-1] + 56
    pins.append(_pin("grid-lab", must_ask_line(conf), a0, under, b0 - a0 - 60))
    price = price_line(inp.desc, conf["labels"])
    if price:
        pins.append(_pin("grid-lab", price, b0, under, FULL - b0))
    label = "; ".join(f"{NAMES[s_]}: {pct(rec[s_])} of the must-ask answers received, median {ktok(tok[s_])} "
                      "tokens per run" for s_ in SYSTEMS) + "."
    return _host(int(under + 66), label, marks, pins, FULL)        # the caption on the left takes two lines


CAUSE_MISSING, CAUSE_OTHER = "Missing a must-ask answer", "Other"


def error_causes(inp: Inputs) -> list[tuple[str, dict[str, int]]] | None:
    """The three columns of the errors chart: per system, the wrong runs of run 0 without a must-ask answer, those
    that differ only on the full data (for a demo preview: only on the demo rows), and every other category
    together. None without ``error_counts.json``."""
    if inp.errors is None:
        return None
    per, beyond = _wrong_by_cause(inp.errors), _beyond(inp)
    return [(CAUSE_MISSING, {s_: per[s_]["missed_question"] for s_ in SYSTEMS}),
            (ERROR_ROWS[beyond], {s_: per[s_][beyond] for s_ in SYSTEMS}),
            (CAUSE_OTHER, {s_: sum(k for c, k in per[s_].items() if c not in ("missed_question", beyond))
                           for s_ in SYSTEMS})]


def chart_errors(inp: Inputs) -> str:
    """Why the wrong runs are wrong: a row per system and a column per cause (``error_causes``), one ring per wrong
    run in the system's colour, a short dash where a system has none. A ring is a run that is not right, as in the
    task grid, so the rings of a row are that row's rings there, sorted by cause. Counts only: nothing names a task
    or a run. Without ``error_counts.json`` the chart is one line that says how to make it."""
    causes = error_causes(inp)
    if causes is None:
        return _host(60, "Wrong runs by cause: not counted.", [], [_pin("chart-title", _no_counts(inp.folder), 0, 0,
                                                                     FULL)], FULL)
    ys, r, step = [86.0, 174.0, 262.0], 20.0, 56.0
    x0s = [PLOT_X, 825.0, 1245.0]
    marks, pins = [], []
    for (title, by), x0, x1 in zip(causes, x0s, x0s[1:] + [float(FULL)]):
        pins.append(_pin("chart-title", title, x0, 0, x1 - x0 - 20))
        for s_, y in zip(SYSTEMS, ys):
            k = by[s_]
            if not k:
                marks.append(f'<line x1="{x0:.0f}" y1="{y:.0f}" x2="{x0 + 28:.0f}" y2="{y:.0f}" stroke="{RING}" '
                             'stroke-width="3" stroke-linecap="round"/>')
                continue
            room = x1 - x0 - 40 - 2 * r                       # the rings close up where a column holds many
            dx = min(step, room / (k - 1)) if k > 1 else step
            marks += [f'<circle cx="{x0 + r + dx * i:.1f}" cy="{y:.0f}" r="{r - 2.5:.1f}" fill="none" '
                      f'stroke="{COLOR[s_]}" stroke-width="5"/>' for i in range(k)]
    pins += _names(ys)
    pins.append(_pin("grid-lab", "One ring per wrong run", 0, 0, NAME_W))
    label = "Wrong runs by cause. " + " ".join(
        f"{title}: " + ", ".join(f"{NAMES[s_].lower()} {by[s_]}" for s_ in SYSTEMS) + "." for title, by in causes)
    return _host(int(ys[-1] + r + 10), label, marks, pins, FULL)


CHARTS: dict[str, Callable[[Inputs], str]] = {"chart.correctness": chart_correctness,
                                              "chart.questions-cost": chart_questions_cost,
                                              "chart.errors": chart_errors}
"""The charts of the talk, each across the slide's width (``FULL``), by ``data-fill`` key."""


def charts(inp: Inputs) -> dict[str, str]:
    return {key: draw(inp) for key, draw in CHARTS.items()}


def _col(x0: float, x1: float, ybase: float, ytop: float, color: str) -> str:
    """A column from the baseline ybase up to ytop: 4-px rounded data end at the top, square at the baseline."""
    h = ybase - ytop
    if h <= 0.5:
        return ""
    r = min(4.0, h, (x1 - x0) / 2)
    return (f'<path d="M{x0:.1f},{ybase:.1f} V{ytop + r:.1f} Q{x0:.1f},{ytop:.1f} {x0 + r:.1f},{ytop:.1f} '
            f'H{x1 - r:.1f} Q{x1:.1f},{ytop:.1f} {x1:.1f},{ytop + r:.1f} V{ybase:.1f} Z" fill="{color}"/>')


def _hline(x0: float, x1: float, y: float, color: str = GRID) -> str:
    return f'<line x1="{x0:.1f}" y1="{y:.1f}" x2="{x1:.1f}" y2="{y:.1f}" stroke="{color}" stroke-width="1"/>'


def _bracket(x0: float, x1: float, y: float) -> str:
    """A thin bracket under a run of groups: a line with its ends turned up."""
    return (f'<path d="M{x0:.1f},{y - 10:.1f} V{y:.1f} H{x1:.1f} V{y - 10:.1f}" stroke="{BASELINE}" stroke-width="2" '
            'fill="none" stroke-linecap="round"/>')


TREND_MAIN, TREND_REST = "frozen systems", "revised after run 0 (post-hoc)"


def _trend_counts(series: list[tuple[str, dict]]) -> tuple[int, list[tuple[str, list[int]]]]:
    """(tasks, [(version, [correct per system])]); every version has one run per task (``read_inputs``), so correct
    runs are tasks; SlidesError when the versions count different numbers of tasks."""
    out, ns = [], set()
    for label, conf in series:
        acc, labels = conf["secondary"]["accuracy"], conf["labels"]
        ks = []
        for s_ in SYSTEMS:
            a = acc.get(labels.get(s_, s_)) or {}
            ks.append(int(a.get("correct") or 0))
            ns.add(a.get("n_tasks"))
        out.append((label, ks))
    if len(ns) != 1 or None in ns:
        raise SlidesError(f"the versions count different numbers of tasks ({', '.join(sorted(map(str, ns)))}): the "
                          "trend needs the same tasks in every version")
    return int(ns.pop()), out


def chart_trend(series: list[tuple[str, dict]]) -> str:
    """Tasks correct per system for each version in order, the main folder first: grouped columns from zero on one
    axis from 0 to the number of tasks, each column labelled with its count, a legend under the title, and under the
    versions' names a bracket that marks the main folder "frozen systems" and the others "revised after run 0
    (post-hoc)". The table beside it gives the intervals. The title and the legend are flow boxes above the chart, so
    that the chart keeps at most 24 pinned children (Slides' limit: ``MAX_PINNED``) up to four versions."""
    n, data = _trend_counts(series)
    x0, x1, top, base = 56.0, 846.0, 40.0, 316.0       # plot area; the count over a full column needs the top 40 px
    pitch = (x1 - x0) / len(data)
    bw, gap = 44.0, 8.0

    def sy(k: float) -> float:
        return base - (base - top) * k / n if n else base

    step = 5 if n > 10 else 2 if n > 4 else 1
    ticks = list(range(0, n + 1, step)) + ([n] if n % step else [])
    marks = [_hline(x0, x1, sy(t), BASELINE if t == 0 else GRID) for t in ticks]
    pins = [_pin("chart-tick", str(t), 0, sy(t) - 15, 44) for t in ticks]
    for i, (label, ks) in enumerate(data):
        cx = x0 + pitch * (i + 0.5)
        left = cx - (3 * bw + 2 * gap) / 2
        for j, (s_, k) in enumerate(zip(SYSTEMS, ks)):
            b0 = left + j * (bw + gap)
            marks.append(_col(b0, b0 + bw, base, sy(k), COLOR[s_]))
            pins.append(_pin("chart-tick", str(k), b0 + bw / 2 - 30, sy(k) - 34, 60))
        pins.append(_pin("chart-x", label, cx - pitch / 2, base + 14, pitch))
    gl = x0 + pitch * 0.5 - (3 * bw + 2 * gap) / 2
    marks.append(_bracket(gl, gl + 3 * bw + 2 * gap, base + 70))
    pins.append(_pin("chart-tick", TREND_MAIN, x0 - 10, base + 78, pitch + 20))
    if len(data) > 1:
        r0 = x0 + pitch * 1.5 - (3 * bw + 2 * gap) / 2
        r1 = x0 + pitch * (len(data) - 0.5) + (3 * bw + 2 * gap) / 2
        marks.append(_bracket(r0, r1, base + 70))
        pins.append(_pin("chart-tick", TREND_REST, r0, base + 78, r1 - r0))
    desc = "; ".join(f"{label}: " + ", ".join(f"{s_} {k}" for s_, k in zip(SYSTEMS, ks)) for label, ks in data)
    legend = "".join(f'<div class="legend-item"><div class="sw fill-{s_}"></div><p class="legend-text">{NAMES[s_]}</p>'
                     "</div>" for s_ in SYSTEMS)
    return (f'<p class="chart-title">Tasks correct of {n}, by version</p>\n<div class="legend">{legend}</div>\n'
            + _host(int(base + 120), f"Tasks correct of {n} per system and version: {desc}.", marks, pins))


def trend_questions(series: list[tuple[str, dict]]) -> str:
    """From the main folder to the last version: the must-ask answers received (key-matched) and the median tokens
    per system, "from run 0 to rev 3, ...: single 67% → 62%, ...; median tokens: single 119k → 212k, ..."."""
    (l0, c0), (l1, c1) = series[0], series[-1]

    def rec(c: dict, s_: str) -> str:
        return pct((c["secondary"]["recall"]["systems"].get(c["labels"].get(s_, s_)) or {}).get("mean"))

    def tok(c: dict, s_: str) -> str:
        return ktok((c["secondary"]["tokens"]["systems"].get(c["labels"].get(s_, s_)) or {}).get("median"))

    r = ", ".join(f"{s_} {rec(c0, s_)} → {rec(c1, s_)}" for s_ in SYSTEMS)
    t = ", ".join(f"{s_} {tok(c0, s_)} → {tok(c1, s_)}" for s_ in SYSTEMS)
    return f"From {l0.lower()} to {l1.lower()}, {RECEIVED.lower()}: {r}; median tokens: {t}"


# -- versions (Dec 5) ------------------------------------------------------------------------------------------

@dataclass
class Version:
    """Another full-data folder of the same tasks: a revision of the systems after run 0 (post-hoc)."""

    key: str       # the prefix of its data-fill keys, as in "rev3:say.P"
    label: str     # its name on the trend chart, as in "Rev 3"
    inp: Inputs


VERSION_KEY = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")


def version_label(key: str) -> str:
    """The name a version's key gives on the slides: "rev3" → "Rev 3"; any other key as it is."""
    m = re.fullmatch(r"([A-Za-z]+)(\d+)", key)
    return f"{m.group(1).capitalize()} {m.group(2)}" if m else key


def parse_version(text: str) -> tuple[str, Path]:
    key, sep, folder = text.partition("=")
    if not sep or not folder or not VERSION_KEY.fullmatch(key):
        raise SlidesError(f"--version takes KEY=FOLDER, with a key of letters, digits, - and _ that starts with a "
                          f"letter: {text!r}")
    return key, Path(folder)


def split_key(key: str) -> tuple[str | None, str]:
    """A data-fill key's version and base key: "rev3:say.P" → ("rev3", "say.P"); "say.P" → (None, "say.P")."""
    pre, sep, base = key.partition(":")
    return (pre, base) if sep else (None, key)


def same_tasks(main_folder: Path, main_rows: list[dict], folder: Path, rows: list[dict]) -> None:
    """A version must hold the main folder's tasks; the message gives counts only (nothing names a task)."""
    a, b = {str(r.get("task_id")) for r in main_rows}, {str(r.get("task_id")) for r in rows}
    if a != b:
        raise SlidesError(f"{folder.name} is not over the tasks of {main_folder.name}: {len(b)} and {len(a)} tasks, "
                          f"{len(a ^ b)} not in both")


def series(inp: Inputs, versions: list[Version]) -> list[tuple[str, dict]]:
    return [(MAIN_LABEL, inp.conf)] + [(x.label, x.inp.conf) for x in versions]


def trend_values(inp: Inputs, versions: list[Version]) -> dict[str, str]:
    """The values of ``TREND_KEYS``; none without a version."""
    if not versions:
        return {}
    ser = series(inp, versions)
    return {"trend.chart": chart_trend(ser), "trend.questions": trend_questions(ser)}


TABLE_PARTS: dict[str, Callable[[Inputs], tuple]] = {
    "table.claims": lambda i: (CLAIMS_HEAD, claim_rows(i.conf)),
    "table.correctness": lambda i: correctness_rows(i.conf),
    "table.questions-cost": lambda i: questions_cost_rows(i.conf, i.desc),
    "table.errors": lambda i: errors_rows(i.errors, i.folder),
}


@dataclass
class Fill:
    """What the slides are filled from: the main folder (keys without a prefix), the versions (``KEY:`` keys) and
    the trend over all of them."""

    srcs: dict[str | None, Inputs]
    vals: dict[str | None, dict[str, str]]
    trend: dict[str, str]
    open_: set[str]

    @classmethod
    def of(cls, inp: Inputs, v: dict[str, str] | None = None, versions: list[Version] | None = None) -> "Fill":
        versions = versions or []
        srcs: dict[str | None, Inputs] = {None: inp, **{x.key: x.inp for x in versions}}
        vals = {None: values(inp) if v is None else v, **{x.key: values(x.inp) for x in versions}}
        open_ = {(f"{p}:{k}" if p else k) for p, i in srcs.items() for k in placeholders(i)}
        return cls(srcs, vals, trend_values(inp, versions), open_)

    def known(self, key: str) -> bool:
        if key in TREND_KEYS:
            return key in self.trend
        pre, base = split_key(key)
        return pre in self.srcs and base in KEYS

    def value(self, key: str) -> str:
        if key in TREND_KEYS:
            return self.trend[key]
        pre, base = split_key(key)
        return self.vals[pre][base]

    def banner(self) -> str | None:
        return " ".join(dict.fromkeys(b for b in (banner(i) for i in self.srcs.values()) if b)) or None


# -- the fill sheet --------------------------------------------------------------------------------------------

def banner(inp: Inputs) -> str | None:
    """What a preview or a development copy says at its top; None for held-out results on the full data."""
    parts = [p for p in (inp.stamp, DEV_LINE if inp.dev else None) if p]
    return " ".join(parts) or None


SHEET_ONLY = "(fill sheet only)"


def _on(key: str) -> str:
    """The slides that show a key, with or without a version's prefix (``KEYS``), or ``SHEET_ONLY``."""
    return ", ".join({**KEYS, **TREND_KEYS}[key][0]) or SHEET_ONLY


def _section(title: str, key: str) -> str:
    return f"## {title} ({_on(key).strip('()')})"


def fill_sheet(inp: Inputs, versions: list[Version] | None = None) -> str:
    """Every value the slides show, with its source, as markdown; aggregates only."""
    versions = versions or []
    v, conf = values(inp), inp.conf
    out = []
    if banner(inp):
        out += [banner(inp), ""]
    out += [f"# Slide values: {inp.folder.name}", "",
            f"{ONE_RUN}: run 0 of every system and task (analysis plan §2, §14; runs 1 and 2 dropped on Dec 5); "
            f"{v['tasks.counting']}.",
            f"From {CONFIRM}, {DESCRIBE}, {SUMMARY} (the time of first attempts) and {ERRORS} (the error categories) "
            f"in {inp.folder}. `--into` writes every value below into the slides.", ""]
    out += [f"note: {n}" for n in inp.notes] + ([""] if inp.notes else [])
    out += [f"warning: {w}" for w in inp.warnings] + ([""] if inp.warnings else [])
    out += [_section("The four claims", "table.claims"), "", *_md_table(CLAIMS_HEAD, claim_rows(conf)), "",
            "Split: tasks the claimed way–the other way (H3 tokens: fewer–more; H3 correctness: adaptive higher–fixed "
            "higher). H3's non-inferiority check: plan §5, read off the interval (ni_shown).", "",
            f"The claims as {CONFIRM} states them:"]
    out += [f"- {name}: {conf['hypotheses'][name].get('claim', 'n/a')}" for name in MEMBERS] + [""]
    out += [f"Sentences from {CONFIRM}, as confirm words them (its \"interim, run 1 of 3\" predates the Dec 5 "
            f"amendment of plan §14; the slides say: {ONE_RUN.lower()}):"]
    out += [f"- {name}: {conf['hypotheses'][name].get('sentence', 'n/a')}" for name in MEMBERS] + [""]
    out += [_section("Accuracy per system", "table.correctness"), "", *_md_table(*correctness_rows(conf)), "",
            system_failures_line(conf), ""]
    out += [_section("Questions and cost", "table.questions-cost"), "",
            *_md_table(*questions_cost_rows(conf, inp.desc)), ""]
    out += [_section("Why the wrong runs are wrong", "table.errors"), "",
            *_md_table(*errors_rows(inp.errors, inp.folder)), ""]
    out += ["## Values by key", "", "| Key | Value | Slides | Source |", "|---|---|---|---|"]
    src = dict((k, s) for k, (_, s) in KEYS.items())
    if inp.seconds_from:                # the runs were replayed: their time is that of the runs they replay (note)
        src["use.seconds"] = f"scores.jsonl of {inp.seconds_from}: adaptive seconds of the runs replayed (note above)"
    out += [f"| {k} | {v[k]} | {_on(k)} | {src[k]} |" for k in KEYS if k in v]
    if BY_HAND:
        out += ["", "## By hand (analysis plan §13)", ""] + [f"- {sid}, {what}: {rule}" for sid, what, rule in BY_HAND]
        out += ["", f"Render each case with python -m clinforma.eval.case_study <run> --batch {inp.folder}."]
    if versions:
        out += ["", "## Versions (revised after run 0: post-hoc)", "",
                f"{MAIN_LABEL} is {inp.folder.name}; " + "; ".join(f"{x.label} (`{x.key}:`) is {x.inp.folder.name}"
                                                                  for x in versions) + ".", ""]
        n, data = _trend_counts(series(inp, versions))
        out += [f"| Version | {' | '.join(SYSTEMS)} |", "|---|" + "---|" * len(SYSTEMS)]
        out += [f"| {label} | " + " | ".join(f"{k} of {n}" for k in ks) + " |" for label, ks in data]
        out += ["", f"trend.questions: {trend_questions(series(inp, versions))}", ""]
        for x in versions:
            xv = values(x.inp)
            out += [f"### {x.label} (`{x.key}:`, {x.inp.folder.name})", ""]
            out += [f"note: {t}" for t in x.inp.notes] + [f"warning: {t}" for t in x.inp.warnings]
            out += [*_md_table(CLAIMS_HEAD, claim_rows(x.inp.conf)), "", *_md_table(*correctness_rows(x.inp.conf)), "",
                    *_md_table(*questions_cost_rows(x.inp.conf, x.inp.desc)), "",
                    "| Key | Value |", "|---|---|"]
            out += [f"| {x.key}:{k} | {xv[k]} |" for k in KEYS if k in xv] + [""]
    return clean("\n".join(out) + "\n", "the fill sheet", inp.warnings)


# -- writing into the slides -----------------------------------------------------------------------------------

_SPAN = re.compile(r'<span(?: class="(ph|ph-dark)")? data-fill="([^"]+)">.*?</span>', re.S)
_MARKED = re.compile(r'class="(?:ph|ph-dark|cell-ph)" data-fill="([^"]+)"')
_TABLE = re.compile(r'<table class="tbl" data-fill="([^"]+)"[^>]*>.*?</table>', re.S)
_FRAME = re.compile(r'<div class="frame res-chart" data-fill="([^"]+)">.*?</div>\n', re.S)
HALF_SLOT, WIDE_SLOT = "res-chart chart-col", "chart-col chart-wide"   # a chart beside a table; one across the slide
_COLUMN = re.compile(rf'<div class="(?:{HALF_SLOT}|{WIDE_SLOT})" data-fill="([^"]+)">\n'
                     r'(?:<p class="chart-title">[^\n]*\n<div class="legend">[^\n]*\n)?'   # the trend's flow boxes
                     r'<div class="chart".*?</div>\n(?:<p class="chart-note">.*?</p>\n)?</div>\n', re.S)
_SLOT = re.compile(rf'<div class="(?:{HALF_SLOT}|{WIDE_SLOT}|frame res-chart)" data-fill="([^"]+)">')
_BANNER = re.compile(r'<p class="small" data-fill="preview"[^>]*>.*?</p>\n', re.S)
_OPEN = re.compile(r"<section[^>]*>\n")
_KEY = re.compile(r'data-fill="([^"]+)"')


def fill_html(text: str, inp: Inputs, v: dict[str, str] | None = None, versions: list[Version] | None = None,
              fill: Fill | None = None) -> str:
    """The slide with every ``data-fill`` element filled, and the banner at its top for a preview. A key without a
    prefix comes from the main folder, ``KEY:<key>`` from the version ``KEY`` (``--version``), and ``TREND_KEYS``
    from all of them. A key of ``placeholders`` keeps its placeholder class, so the value shows as one."""
    f = fill or Fill.of(inp, v, versions)
    unknown = sorted({k for k in _KEY.findall(text) if k != "preview" and not f.known(k)})
    if unknown:
        raise ValueError(f"unknown data-fill keys: {', '.join(unknown)}")
    found = [m.group(1) for r in (_FRAME, _COLUMN) for m in r.finditer(text)]
    stale = sorted(set(_SLOT.findall(text)) - set(found))
    if stale:      # a chart slot the patterns do not take would keep its old chart, so it is refused
        raise ValueError(f"chart slots not in a form the fill knows: {', '.join(stale)}")

    def table(m: re.Match) -> str:
        key = m.group(1)
        pre, base = split_key(key)
        return _html_table(key, *TABLE_PARTS[base](f.srcs[pre]), mark=key in f.open_)

    def column(m: re.Match) -> str:
        key = m.group(1)
        if key in TREND_KEYS:           # beside its table, with its title and legend above the drawing
            return f'<div class="{HALF_SLOT}" data-fill="{key}">\n{f.trend[key]}\n</div>\n'
        pre, base = split_key(key)
        return f'<div class="{WIDE_SLOT}" data-fill="{key}">\n{CHARTS[base](f.srcs[pre])}\n</div>\n'

    def span(m: re.Match) -> str:
        cls, key = m.group(1), m.group(2)
        mark = f' class="{cls or "ph"}"' if key in f.open_ else ""       # a placeholder still shows as one
        return f'<span{mark} data-fill="{key}">{_whole(f.value(key))}</span>'

    text = _TABLE.sub(table, text)
    text = _FRAME.sub(column, text)
    text = _COLUMN.sub(column, text)
    text = _SPAN.sub(span, text)
    text = _BANNER.sub("", text)
    top = f.banner()
    if top:
        stamp = (f'<p class="small" data-fill="preview" style="position:absolute; left:128px; top:24px; width:1664px; '
                 f'color:{STAMP_INK}; font-weight:600">{html.escape(top, quote=False)}</p>\n')
        text = _OPEN.sub(lambda m: m.group(0) + stamp, text, count=1)
    return text


def write_into(slides_dir: str | Path, inp: Inputs, versions: list[Version] | None = None) -> list[Path]:
    """Fill every slide in ``slides_dir`` that has a ``data-fill`` element (idempotent). Nothing is written when a
    slide holds a key this module does not know (a prefix with no ``--version`` among them), or an element that was
    not filled (other than ``placeholders``). A word plan §14 keeps off the talk is written with a warning that names
    the slide (``clean``, into ``inp.warnings``)."""
    f = Fill.of(inp, None, versions)
    new = {}
    for path in sorted(Path(slides_dir).glob("*.html")):
        text = path.read_text()
        if 'data-fill="' not in text:
            continue
        filled = fill_html(text, inp, fill=f)
        left = [k for k in _KEY.findall(filled) if k != "preview" and not f.known(k)]
        if left or any(k not in f.open_ for k in _MARKED.findall(filled)):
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


def _load(d: Path, ap: argparse.ArgumentParser, args, what: str,
          seconds_from: tuple[str, list[dict]] | None = None) -> tuple[list[dict], Inputs]:
    """A folder's rows and checked inputs, as for the main folder: ``--into`` takes held-out results only, unless
    ``--allow-dev``; ``fulldata.check`` refuses a held-out folder not scored on the full data, unless
    ``--demo-preview``."""
    if not (d / "scores.jsonl").is_file():
        ap.error(f"no scores.jsonl in {d}{what}")
    rows = load_rows(d)
    heldout, results = is_heldout(rows, d), heldout_results(rows, d)
    if args.into and not results and not args.allow_dev:
        ap.error(f"{d.name} is not a held-out batch (its name, the task set of every row and fullscore.json must say "
                 "so); development numbers never go on the slides (--allow-dev for a preview copy)")
    try:
        stamp = check(d, rows, heldout=heldout, demo_preview=args.demo_preview)
        return rows, read_inputs(d, rows, stamp, heldout=heldout, dev=not results, seconds_from=seconds_from)
    except (DemoPreviewRefused, SlidesError) as e:
        ap.error(str(e))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m clinforma.eval.slides", description=__doc__.splitlines()[0])
    ap.add_argument("eval_dir", help="the full-data batch folder, e.g. results/eval/heldout-rev6a-full")
    ap.add_argument("--version", action="append", default=[], metavar="KEY=FOLDER",
                    help="a revision's full-data folder of the same tasks, in order (repeatable): it fills the "
                         "elements marked data-fill=\"KEY:<key>\" and the trend over the versions")
    ap.add_argument("--charts", metavar="DIR", help="also write the chart fragments to DIR")
    ap.add_argument("--into", metavar="SLIDES_DIR", help="write every value, table and chart into the slides there")
    ap.add_argument("--allow-dev", action="store_true", help="allow --into from a batch that is not held-out (a "
                                                             "preview copy, marked at the top of every slide)")
    ap.add_argument(PREVIEW_OPTION, action="store_true",
                    help="let a held-out folder that is not scored on the full data through, as a demo preview: "
                         "everything printed and written then says so (analysis plan §3)")
    ap.add_argument("--seconds-from", metavar="FOLDER",
                    help="the batch whose model calls the adaptive runs replay from the response cache: each such run "
                         "takes the measured time of the same task's run there")
    args = ap.parse_args(argv)
    d = Path(args.eval_dir)
    timing = None
    if args.seconds_from:
        sd = Path(args.seconds_from)
        if not (sd / "scores.jsonl").is_file():
            ap.error(f"no scores.jsonl in {sd} (--seconds-from)")
        timing = (sd.name, load_rows(sd))
    rows, inp = _load(d, ap, args, "", seconds_from=timing)
    versions: list[Version] = []
    for text in args.version:
        try:
            key, vd = parse_version(text)
            if key in {x.key for x in versions}:
                raise SlidesError(f"--version {key} is given twice")
            vrows, vinp = _load(vd, ap, args, f" (--version {key})")
            same_tasks(d, rows, vd, vrows)
        except SlidesError as e:
            ap.error(str(e))
        versions.append(Version(key, version_label(key), vinp))
    try:
        sheet = fill_sheet(inp, versions)
    except SlidesError as e:
        ap.error(str(e))
    print(sheet, end="")
    f = Fill.of(inp, None, versions)
    if args.charts:
        out = Path(args.charts)
        out.mkdir(parents=True, exist_ok=True)
        top = (f'<p class="small" style="color:{STAMP_INK}; font-weight:600">{html.escape(f.banner(), quote=False)}'
               '</p>\n' if f.banner() else "")
        written = []
        for key, svg in charts(inp).items():
            (out / f"{key.replace('.', '_').replace('-', '_')}.html").write_text(top + svg + "\n")
            written.append(f"{out}/{key.replace('.', '_').replace('-', '_')}.html")
        if "trend.chart" in f.trend:
            (out / "trend_chart.html").write_text(top + f.trend["trend.chart"] + "\n")
            written.append(f"{out}/trend_chart.html")
        print(f"charts: {', '.join(written)}")
    if args.into:
        try:
            for path in write_into(args.into, inp, versions):
                print(f"wrote {path}")
        except (ValueError, SlidesError) as e:
            ap.error(str(e))
    for w in inp.warnings + [f"{x.key}: {t}" for x in versions for t in x.inp.warnings]:
        print(f"warning: {w}", file=sys.stderr)               # counts and slide names only: nothing names a task
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
