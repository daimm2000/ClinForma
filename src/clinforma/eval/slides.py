"""Values, tables and native charts for the Dec 7 slides, from the analysis outputs of a full-data batch folder.

    python -m clinforma.eval.slides results/eval/heldout-rev4-full --seconds-from results/eval/heldout-rev3-full
    python -m clinforma.eval.slides results/eval/heldout-rev4-full --seconds-from results/eval/heldout-rev3-full \
        --into docs/slides/project/slides
    python -m clinforma.eval.slides results/eval/<name> --charts <dir>         # chart fragments too

What the talk shows (analysis plan §14, amended on Dec 5 when runs 1 and 2 were dropped: run 0 is the frozen
systems' only run). The rules of the report, applied to run 0: one table with the four claims P, H1, H2 and H3 and
what §5 gives each on run 0, whatever it is, labelled "one run per task" (the word "supported" is kept for the
confirmatory data). Every accuracy carries its 95% interval and the number of tasks, and every comparison its
split: the tasks that went the claimed way and the other way. Key-matched recall is called "must-ask answers
received (key-matched)", with the questions under an unmatched key beside it. H3 reads "[ratio] of the tokens;
correctness difference X points (interval), split; non-inferiority (20 points) shown" or "not shown": plan §5's
check read off confirm's interval for adaptive minus fixed (``ni_shown``, as ``analysis.non_inferior`` makes it;
confirm's own verdict when it gives one). Nothing this module words says "supported", "matches",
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
folder (``results/eval/heldout-rev4-full`` since Dec 6, the final adaptive graph; its runs replay the model calls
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
WIDTH = 856  # chart column on the slides: 1664 - 760 (table column) - 48 (gap)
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
    "say.P": (("correctness",), f"{CONFIRM}: hypotheses.P"),
    "say.H1": (("auditor",), f"{CONFIRM}: hypotheses.H1"),
    "say.H2": (("questions-cost",), f"{CONFIRM}: hypotheses.H2, and unmatched_questions per system"),
    "say.H3": (("questions-cost",), f"{CONFIRM}: hypotheses.H3"),
    "counts.correct": (("takeaways",), f"{CONFIRM}: secondary.accuracy, correct and n_tasks"),
    "cmp.fixed": (("correctness",), f"{CONFIRM}: secondary.differences, fixed vs single"),
    "p.short": (("takeaways",), f"{CONFIRM}: hypotheses.P"),
    "h2.short": (("takeaways",), f"{CONFIRM}: hypotheses.H2.comparisons"),
    "h3.short": (("takeaways",), f"{CONFIRM}: hypotheses.H3"),
    "h1.runs": (("auditor",), f"{CONFIRM}: hypotheses.H1.n_runs"),
    "h1.before.correct": (("auditor",), f"{CONFIRM}: hypotheses.H1.before"),
    "h1.before.rbw": (("auditor",), f"{CONFIRM}: hypotheses.H1.before"),
    "h1.before.failed": (("auditor",), f"{CONFIRM}: hypotheses.H1.before"),
    "h1.after.correct": (("auditor",), f"{CONFIRM}: hypotheses.H1.after"),
    "h1.after.rbw": (("auditor",), f"{CONFIRM}: hypotheses.H1.after"),
    "h1.after.failed": (("auditor",), f"{CONFIRM}: hypotheses.H1.after"),
    "gate.repaired": (("auditor", "takeaways"), f"{DESCRIBE}: gate of fixed and adaptive, repaired of the runs wrong "
                                                "before"),
    "gate.regressed": (("auditor",), f"{DESCRIBE}: gate of fixed and adaptive, regressed of the runs correct before"),
    "gate.passed": (("auditor", "takeaways"), f"{DESCRIBE}: gate of fixed and adaptive, wrong_final_passed of "
                                              "wrong_final"),
    "errors.line": ((), f"{ERRORS}: the wrong runs of run 0 per category, three systems"),
    "errors.systems": ((), f"{ERRORS}: the wrong runs of run 0 per system and category"),
    "ma.runs": ((), f"{CONFIRM}: secondary.accuracy of fixed and adaptive, runs"),
    "ma.correct": ((), f"{CONFIRM}: secondary.accuracy of fixed and adaptive, correct"),
    "ma.wrong": ((), f"{CONFIRM}: secondary.accuracy of fixed and adaptive, runs but wrong and failed"),
    "acc.adaptive": ((), f"{CONFIRM}: secondary.accuracy, adaptive mean"),
    "acc.adaptive.interval": ((), f"{CONFIRM}: secondary.accuracy, adaptive low and high"),
    "use.tokens": ((), f"{CONFIRM}: secondary.tokens, adaptive median"),
    "use.usd": (("questions-cost",), f"{DESCRIBE}: cost, adaptive usd_list mean"),
    "use.seconds": (("questions-cost",), f"{SUMMARY}: adaptive seconds_p50 (first attempts; a run replayed from "
                                         "the cache takes the time of the run it replays, --seconds-from; one "
                                         "that also made calls of its own, at most that time plus its own)"),
    "table.claims": ((), f"{CONFIRM}: hypotheses, and unmatched_questions per system (H2)"),
    "table.correctness": (("correctness",), f"{CONFIRM}: secondary.accuracy"),
    "chart.correctness": (("correctness",), f"{CONFIRM}: secondary.accuracy, mean, low and high"),
    "chart.questions-cost": (("questions-cost",), f"{CONFIRM}: secondary.recall and secondary.tokens"),
    "table.questions-cost": (("questions-cost",), f"{CONFIRM}: secondary.recall and secondary.tokens; {DESCRIBE}: "
                                                  "clarification (unmatched, questions) and cost (usd_list)"),
    "table.errors": (("auditor",), f"{ERRORS}: the wrong runs of run 0 per category and system, with the totals"),
}
"""Every ``data-fill`` key: the slides that show it, with or without a version's prefix, and where its value comes
from (in the main folder, or in the version's folder for ``KEY:<key>``). A key with no slide (an empty tuple) is in
the fill sheet only, for the report; the deck of Dec 5 shows every other key without a prefix."""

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
    return Inputs(folder, conf, desc, summary, errors, stamp, dev, notes, warnings, seconds, source, bounded)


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


def placeholders(inp: Inputs) -> set[str]:
    """The keys left as marked placeholders on the slides (``class="ph"``, or ``class="cell-ph"`` in a table): the
    error categories without ``error_counts.json`` (Howie, Dec 4: written, marked and warned of, instead of
    refused)."""
    return {"errors.line", "errors.systems", "table.errors"} if inp.errors is None else set()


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


def chart_notes(conf: dict) -> dict[str, str]:
    """The line under a chart, where its title has no room for what it shows (none under the correctness chart)."""
    u = conf["secondary"]["recall"]["n_tasks"]
    return {"chart.questions-cost": f"{RECEIVED}, over the {_tasks(u)} that leave decisions open. Lines: Wilson 95% "
                                    "intervals; for tokens, the IQR."}


def charts(conf: dict) -> dict[str, str]:
    return {"chart.correctness": chart_correctness(conf), "chart.questions-cost": chart_questions_cost(conf)}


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
_COLUMN = re.compile(r'<div class="res-chart chart-col" data-fill="([^"]+)">\n'
                     r'(?:<p class="chart-title">[^\n]*\n<div class="legend">[^\n]*\n)?'   # the trend's flow boxes
                     r'<div class="chart".*?</div>\n(?:<p class="chart-note">.*?</p>\n)?</div>\n', re.S)
_SLOT = re.compile(r'<div class="(?:res-chart chart-col|frame res-chart)" data-fill="([^"]+)">')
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
        if key in TREND_KEYS:
            fig, note = f.trend[key], ""
        else:
            pre, base = split_key(key)
            conf = f.srcs[pre].conf
            fig, note = charts(conf)[base], chart_notes(conf).get(base, "")
        note = f'<p class="chart-note">{html.escape(note)}</p>\n' if note else ""
        return f'<div class="res-chart chart-col" data-fill="{key}">\n{fig}\n{note}</div>\n'

    def span(m: re.Match) -> str:
        cls, key = m.group(1), m.group(2)
        mark = f' class="{cls or "ph"}"' if key in f.open_ else ""       # a placeholder still shows as one
        return f'<span{mark} data-fill="{key}">{html.escape(f.value(key), quote=False)}</span>'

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
    ap.add_argument("eval_dir", help="the full-data batch folder, e.g. results/eval/heldout-rev4-full")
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
        for key, svg in charts(inp.conf).items():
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
