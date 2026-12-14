"""The slide values (eval/slides.py): from the analysis outputs of a full-data folder, worded by analysis plan §14.

The fixture is a held-out folder scored on the full data, on which ``confirm --interim``, ``describe``, the report
and ``errors`` ran as they do after ``fullscore apply``; the tests read only keys those tools write today.
"""
import itertools
import json
import re
import shutil
from collections import Counter
from html import escape
from pathlib import Path

import pytest

from clinforma.eval import confirm, describe, errors, fulldata
from clinforma.eval.report import write_report
from clinforma.eval.rows import load_rows
from clinforma.eval.slides import (COUNT_W, BANNED, BAR, BY_HAND, CELL_PAD, CHARTS, ERRORS_HEAD, FULL, GRID_GROUPS, KEYS,
                                   MAX_PINNED, SHEET_ONLY, SYSTEMS, TREND_KEYS, WORD_JOINER, Inputs, SlidesError,
                                   Version, _asked_per_task, _bar, _fewer_tokens, _trend_counts, _whole, _wrong,
                                   chart_correctness, chart_errors, chart_questions_cost, chart_trend, charts, ci,
                                   claim_row, claim_rows, clean, correctness_row, counts_right, error_causes,
                                   errors_line, errors_rows, fill_html, fill_sheet, find_adaptive, find_answer,
                                   find_asked, find_asking, find_auditor, find_confirmed, find_correct, find_errors, find_left,
                                   find_fullonly, find_gap, find_questions, main, must_ask_line, ni_shown, p_short,
                                   parse_version, patterns_line, placeholders, price_line, questions_cost_rows,
                                   read_inputs, say_h1, say_h2, say_p, series, split_key, system_failures_line,
                                   table_claims, table_errors, task_patterns, trend_questions, unmatched_counts,
                                   values, version_label, write_into)
from clinforma.paths import REPO_ROOT

DECK = REPO_ROOT / "docs" / "slides" / "project"
FILLED = ("evaluation", "correctness", "questions-cost", "auditor", "takeaways")
ORDER = ("cover", "patients", "question", "f01cdc5b", "49059c5a", "7471a5e6", "be184f37", "c514aa1b", "architecture",
         "evaluation", "correctness", "questions-cost", "auditor", "takeaways")
# the deck of Dec 5 (the final systems, no backup slide) with the teammate's five SQL-study slides after the question,
# written in the slide editor (Dec 6) and taken into the repo as the live deck holds them
LIMITS = "the tasks guided our final fixes"
RIGHT = f' style="padding:{CELL_PAD}; text-align:right"'   # a count of the errors table
PAD = f' style="padding:{CELL_PAD}"'            # every table cell sets its padding (Slides' default is another)

PATTERN = {"h01": (0, 1, 1), "h02": (0, 1, 1), "h03": (1, 1, 1), "h04": (0, 0, 1), "h05": (0, 1, 0),
           "h06": (1, 1, 1), "h07": (0, 0, 0), "h08": (0, 1, 1)}          # task: correct for single, fixed, adaptive
UNDER = {"h01", "h02", "h04", "h05", "h07"}                                 # underspecified tasks


def heldout_set(base) -> str:
    """A held-out task set for the rows: a scratch folder with a ``heldout`` part (``rows.is_heldout``). Never the
    name "heldout", which the tools would look up under eval/tasks/heldout/ (CLAUDE.md hard rule 2)."""
    return str(base / "heldout")


def rows(task_set: str = "dev", full: bool = True) -> list[dict]:
    out = []
    for i, (t, cs) in enumerate(PATTERN.items()):
        for lab, c in zip(("single", "fixed", "adaptive"), cs):
            tok = {"single": 150_000, "fixed": 300_000, "adaptive": 120_000}[lab] + 1000 * i
            status = "correct" if c else ("failed" if (lab, t) == ("single", "h07") else "runs_but_wrong")
            repaired = (lab, t) == ("adaptive", "h04")
            r = {"label": lab, "system": lab, "task_id": t, "task_set": task_set, "run_index": 0,
                 "run_id": f"{lab}-{t}", "status": status, "correct": bool(c), "runs": status != "failed",
                 "must_ask": ["k1", "k2"] if t in UNDER else [],
                 "recall": {"single": 0.5, "fixed": 1.0, "adaptive": 1.0}[lab] if t in UNDER else None,
                 "recall_one_key": 0.5 if t in UNDER else None, "precision": 0.5, "n_questions": 2,
                 "n_unmatched": 1 if lab == "single" else 0, "n_carrier_credits": 0, "n_rejected": 0,
                 "audit_agree": 0.9, "audited": True,
                 "pre_audit_status": "runs_but_wrong" if repaired else status,
                 "pre_audit_correct": bool(c) and not repaired, "repaired": repaired, "regressed": False,
                 "repair_rounds": 1, "tokens": tok, "tokens_spent": tok,
                 "tokens_by_role": {"specialist:lab": tok // 4, "planner": tok - tok // 4},
                 "tokens_spent_by_role": {"specialist:lab": tok // 4, "planner": tok - tok // 4}, "n_specialists": 1,
                 "calls": 10, "seconds": 60.0 + i, "llm_seconds": 50.0, "usd_list": tok / 1e6, "usd_billed": 0.0,
                 "stopped": "audit_pass", "failure_class": "complete", "attempt": 1, "jaccard": 1.0 if c else 0.8,
                 "hidden_runs": True, "hidden_pass": True}
            if full:
                r.update(demo_correct=bool(c), demo_status=status, demo_equal=True, full_equal=bool(c),
                         full_variant="strict", full_runs=status != "failed",
                         full_n_only_reference=0 if c else "1-9", full_n_only_config=0 if c else 12,
                         full_n_label_differs=0)
            out.append(r)
    return out


def _tool(tool_main, args: list[str], preview: list[str]) -> int:
    """Runs an analysis tool; for a preview it passes --demo-preview, which confirm and describe take once they
    have the full-data guard (package B). A tool without the option stops in argparse with 2 and runs without it."""
    if preview:
        try:
            return tool_main(args + preview)
        except SystemExit as e:
            if e.code != 2:
                raise
    return tool_main(args)


def analysed(folder, rs, full=True, demo_preview=False, attempts=()):
    """A batch folder with its analysis outputs, made by the tools themselves (no model call, no run state);
    ``attempts`` gives it the batch runner's attempt log."""
    folder.mkdir(parents=True)
    (folder / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rs))
    if attempts:
        (folder / "attempts.jsonl").write_text("".join(json.dumps(a) + "\n" for a in attempts))
    if full:
        (folder / fulldata.PROVENANCE).write_text(json.dumps({"format": "clinforma-fullscore/1", "heldout": True,
                                                              "scores": {"dataset": fulldata.FULL_BUILD}}))
    preview = [fulldata.PREVIEW_OPTION] if demo_preview else []
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("CLINFORMA_RUNS_DIR", str(folder.parent / "runs"))     # no saved state: nothing real is read
        assert _tool(confirm.main, [str(folder), "--interim"], preview) == 0
        assert _tool(describe.main, [str(folder), "--no-aces"], preview) == 0
        write_report(folder, figures=False)
        assert errors.main([str(folder), "--allow-missing"] + preview) == 0
    return folder


@pytest.fixture(scope="module")
def full(tmp_path_factory):
    base = tmp_path_factory.mktemp("slides")
    return analysed(base / "heldout-full", rows(task_set=heldout_set(base)))


@pytest.fixture
def inp(full):
    from clinforma.eval.rows import load_rows
    return read_inputs(full, load_rows(full), None, heldout=True)


REV3 = {("single", "h03"): False, ("fixed", "h04"): True, ("fixed", "h07"): True}   # a revision: other results


def changed(rs: list[dict], changes: dict) -> list[dict]:
    """The rows with each (system, task) in ``changes`` correct (True) or runs-but-wrong (False), as a revision of the
    systems would leave them; the tasks stay the same."""
    out = []
    for r in rs:
        c = changes.get((r["label"], r["task_id"]))
        if c is not None:
            status = "correct" if c else "runs_but_wrong"
            r = dict(r, status=status, correct=c, runs=True, demo_status=status, demo_correct=c, pre_audit_status=status,
                     pre_audit_correct=c, repaired=False)
            if "full_equal" in r:
                r.update(full_equal=c, full_runs=True, full_n_only_reference=0 if c else "1-9",
                         full_n_only_config=0 if c else 12)
        out.append(r)
    return out


@pytest.fixture(scope="module")
def rev3(full):
    """The folder of a revision after run 0 over the same tasks (``--version rev3=``), analysed by the same tools."""
    return analysed(full.parent / "heldout-rev3-full", changed(rows(task_set=heldout_set(full.parent)), REV3))


@pytest.fixture
def versions(rev3):
    return [Version("rev3", "Rev 3", read_inputs(rev3, load_rows(rev3), None, heldout=True))]


def deck_copy(tmp_path):
    out = tmp_path / "slides"
    shutil.copytree(DECK / "slides", out)
    return out


# ------------------------------------------------------------------------------------------------ the fill sheet

def test_the_fill_sheet_gives_the_values_of_a_full_data_folder(full, capsys):
    assert main([str(full)]) == 0
    md = capsys.readouterr().out
    assert md.startswith("# Slide values: heldout-full\n") and "DEMO PREVIEW" not in md
    assert ("One run per task: run 0 of every system and task (analysis plan §2, §14; runs 1 and 2 dropped on Dec 5); "
            "8 tasks count.") in md
    # the four claims (plan §14: estimate, interval, split, p or "not testable" with its k, the verdict); H3 in two
    # rows: the token test, and the correctness difference with its non-inferiority check, read off the interval
    # since the lean deck of Dec 6 the claims and the tables per system are in the sheet only, for the report
    assert "## The four claims (fill sheet only)" in md and "## Accuracy per system (fill sheet only)" in md
    assert "| Claim | Estimate (95% interval) | Split | Test | Verdict |" in md
    for line in (
            "| P (primary) · correct: adaptive − single | +50 points (+2 to +75) | 4–0 | k = 4; 6 needed "
            "| not testable |",
            "| H1 · runs but wrong: before − after audit | +6 points (−9 to +21) | 1–0 | k = 1; 6 needed "
            "| not testable |",
            "| H2 · must-ask answers received (key-matched): fixed, adaptive − single | fixed +50 points on every "
            "task; adaptive +50 points on every task | 5–0 and 5–0 | k = 5 and 5; 6 needed | not testable |\n"
            "| H2 · questions under an unmatched key | single 5, fixed 0, adaptive 0 (in the runs H2 compares) |  |  "
            "|  |\n| H3 ·",
            "| H3 · tokens: adaptive / fixed | 0.41 of the tokens (0.40 to 0.41) | 8–0 | p = 0.0078 "
            "| rejected in the claimed direction |",
            "| H3 · correctness: adaptive − fixed | 0 points (−38 to +38) | 1–1 | non-inferiority | not shown |"):
        assert line in md, line
    # the claims in full, as confirm states them, for the speaker
    assert "- H3: adaptive uses fewer tokens than fixed and is not worse in correctness by 20 points or more" in md
    # accuracy: every accuracy with its interval and its number of tasks; system failures in a line of their own
    assert "| System | Correct, 8 tasks | 95% interval | Runs but wrong | Failed |" in md
    assert "| Single agent | 25% (2 of 8) | 7–59% | 5 | 1 |" in md
    assert "| Adaptive graph | 75% (6 of 8) | 41–93% | 2 | 0 |" in md
    assert ("System failures, counted under failed (analysis plan §9): Single agent 0, Fixed workflow 0, Adaptive "
            "graph 0.") in md
    # questions and cost: received (key-matched) with the questions under an unmatched key beside it
    assert "| System | Received (key-matched), 5 tasks | Questions, unmatched key | Median tokens | $ / run |" in md
    assert "| Single agent | 50% (17–83%) | 8 of 16 | 154k | $0.15 |" in md
    assert "| Adaptive graph | 100% (57–100%) | 0 of 16 | 124k | $0.12 |" in md
    # values by key, each with its source
    for line in ("| tasks.total | 8 | evaluation, takeaways | confirm_interim.json: n_tasks + n_left_out |",
                 "| h1.before.rbw | 5 | (fill sheet only) |", "| h1.after.rbw | 4 | (fill sheet only) |",
                 "| h1.runs | 16 | (fill sheet only) |", "| gate.repaired | 1 of 5 | (fill sheet only) |",
                 "| gate.regressed | 0 of 11 | (fill sheet only) |",
                 "| ma.runs | 16 | (fill sheet only) |", "| ma.correct | 12 |", "| ma.wrong | 4 |",
                 "| acc.adaptive | 75% |", "| acc.adaptive.interval | 41–93% |",
                 "| use.tokens | 124k | (fill sheet only) |", "| use.usd | $0.12 | (fill sheet only) | describe.json:",
                 "| use.seconds | 64 s | (fill sheet only) | summary.json: adaptive seconds_p50 (first attempts; a "
                 "run replayed from the cache takes the time of the run it replays, --seconds-from; one that also "
                 "made calls of its own, at most that time plus its own) |",
                 "| tasks.counting | 8 tasks count | (fill sheet only) |"):
        assert line in md, line
    # the sentences of the talk (the find.* keys), worded from the same numbers; the fixed workflow used more tokens
    # than the single agent here, so no sentence says "fewer tokens" of both, and no wrong run has a saved state
    for line in ("| find.correct | Both multi-agent systems got every task the single agent got right, and four more "
                 "each. | correctness |",
                 "| find.gap | 8 tasks, one run each: a four-task gap is too small for a significance test. | "
                 "(fill sheet only) |",
                 "| find.questions | The multi-agent systems received more of the must-ask answers. | questions-cost |",
                 "| find.asked | Each system asked about two questions per task. | questions-cost |",
                 "| find.errors | Wrong runs missing a must-ask answer: single agent 0 of 6, multi-agent systems 0 of "
                 "4; 10 not analysed. | auditor |",
                 "| find.fullonly | None of the four wrong multi-agent runs differ from the reference only on full "
                 "MIMIC-IV, which no agent sees; four were not analysed. | auditor |",
                 "| find.auditor | The auditor repaired 1 of the 5 multi-agent runs that were wrong before it and "
                 "broke 0 of the 11 correct ones. | auditor |",
                 "| find.answer | The systems with specialty agents got 6 tasks exactly right against 2. | takeaways |",
                 "| find.asking | They received 100% of the must-ask answers, the single agent 50%. | takeaways |",
                 "| find.adaptive | The adaptive graph called one specialist per task, and used the fewest tokens. | "
                 "takeaways |",
                 "| find.confirmed | one of our four hypotheses statistically confirmed | takeaways |",
                 "| patterns.line | all three 2 · fixed and adaptive only 3 · fixed only 1 · adaptive only 1 · none 1 "
                 "| (fill sheet only) |"):
        assert line in md, line
    # H3 as plan §14 words it for the talk
    assert ("| say.H3 | 0.41 of the tokens (95% interval 0.40 to 0.41); correctness difference 0 points (95% interval "
            "−38 to +38), split 1–1; non-inferiority (20 points) not shown |") in md
    assert ("| say.P | adaptive minus single +50 points (95% interval +2 to +75), split 4–0; the two systems differed "
            "on 4 tasks; fewer than 6 cannot be tested |") in md
    # plan §14: the questions under an unmatched key beside the must-ask answers received, on every slide with H2
    assert ("| say.H2 | fixed minus single +50 points on every task, split 5–0; adaptive minus single +50 points on "
            "every task, split 5–0; 5 and 5 tasks with a difference, fewer than 6 cannot be tested; questions under an "
            "unmatched key in the runs H2 compares: single 5, fixed 0, adaptive 0 | (fill sheet only) | "
            "confirm_interim.json: "
            "hypotheses.H2, and unmatched_questions per system |") in md
    assert "- H3: interim, run 1 of 3: 0.41 of the tokens" in md          # confirm's own sentences, for the speaker
    assert 'as confirm words them (its "interim, run 1 of 3" predates the Dec 5 amendment' in md
    assert "## Versions" not in md                                        # no --version: run 0 alone
    assert "| errors.line | 10 wrong runs: run failed 0 · " in md and "not analysed (no saved state) 10" in md
    # why the wrong runs are wrong (the table): no saved state here, so every wrong run is "not analysed"
    assert ("## Why the wrong runs are wrong (fill sheet only)\n\n| Why the run is wrong | Single | Fixed | Adaptive |\n"
            "|---|---:|---:|---:|\n| Not analysed | 6 | 2 | 2 |\n| All wrong runs | 6 | 2 | 2 |\n") in md
    assert "recall" not in md.lower() and not BANNED.search(md)
    assert not re.search(r"\bh0\d\b", md)                                  # held-out: no task id


def _record(category, system="adaptive", run_index=0):
    return {"run_id": f"{system}-{category}-{run_index}", "system": system, "task_id": "h01", "run_index": run_index,
            "status": "runs_but_wrong", "category": category, "causes": {}, "status_now": None}


def test_the_error_line_names_the_categories_with_the_runs_that_asked_under_an_unmatched_key(tmp_path):
    # from error_counts.json, which names no run and no task (errors.counts_record), summed over the three systems
    recs = [_record(c, s) for c, s in (("failed", "single"), ("missed_question", "single"), ("asked_unmatched", "fixed"),
                                       ("asked_unmatched", "adaptive"), ("full_data_only", "adaptive"),
                                       ("settled_wrong", "fixed"))]
    recs.append(_record("other", run_index=1))                            # not run 0: not in the talk
    assert errors_line(errors.counts_record(recs, "heldout-full", True, None), tmp_path, full=True) == (
        "6 wrong runs: run failed 1 · no must-ask answer received (key-matched) 3, 2 of them after a question under an "
        "unmatched key · answer received but not applied 0 · settled decision wrong 1 · rows differ only on full "
        "MIMIC-IV 1 · other hidden rows differ 0")
    none = errors.counts_record([], "heldout-full", True, fulldata.PREVIEW_STAMP)
    assert errors_line(none, tmp_path, full=False).startswith("0 wrong runs: ") and "demo rows only 0" in errors_line(
        none, tmp_path, full=False)
    assert errors_line(None, tmp_path, full=True).startswith("n/a (run python -m clinforma.eval.errors")


def _errors_counted():
    """Wrong runs per system and category, with ties between totals: missed_question (two of them asked under an
    unmatched key) and full_data_only 3 each, settled_wrong and other 2 each, failed and no_saved_state 1 each; and
    5 runs of run index 1, which the talk does not count."""
    recs = [_record(c, s) for c, s, n in (
        ("asked_unmatched", "single", 2), ("missed_question", "single", 1), ("other", "single", 1),
        ("failed", "single", 1), (errors.FULL_ONLY, "fixed", 2), ("settled_wrong", "fixed", 1), ("other", "fixed", 1),
        (errors.FULL_ONLY, "adaptive", 1), ("settled_wrong", "adaptive", 1), (errors.NO_STATE, "adaptive", 1))
        for _ in range(n)]
    recs += [_record("demo_only", "adaptive", run_index=1) for _ in range(5)]
    return errors.counts_record(recs, "heldout-full", True, None)


def test_the_errors_table_orders_the_categories_by_their_total_and_ends_with_the_totals(tmp_path):
    # BRIEF of Dec 5: a row per category with a wrong run in some system, the largest three-system total first, a tie
    # in the order failed, missed_question, ..., other, not analysed; asked_unmatched counted under missed_question
    head, rows = errors_rows(_errors_counted(), tmp_path)
    assert head == ERRORS_HEAD and [c[0] for c in head] == ["Why the run is wrong", "Single", "Fixed", "Adaptive"]
    assert sum(c[1] for c in head) == 100 and [c[2:] for c in head] == [(), ("right",), ("right",), ("right",)]
    assert rows == [["No must-ask answer received", "3", "0", "0"],         # 3, before full_data_only's 3 (a tie)
                    ["Differs only on full MIMIC-IV", "0", "2", "1"],
                    ["Settled decision wrong", "0", "1", "1"],              # 2, before other's 2 (a tie)
                    ["Other hidden rows differ", "1", "1", "0"],
                    ["Run failed", "1", "0", "0"],                          # 1, before not analysed's 1 (a tie)
                    ["Not analysed", "0", "0", "1"],
                    ["All wrong runs", "5", "4", "3"]]                      # run index 1 is not counted
    html = table_errors(_errors_counted(), tmp_path)
    assert html.startswith('<table class="tbl" data-fill="table.errors" style="table-layout:fixed">\n'
                           '<tr class="tbl-hd"><th style="width:52%; padding:8px">Why the run is wrong</th>'
                           '<th style="width:16%; padding:8px; text-align:right">Single</th>')
    assert ('\n<tr><td class="rowh"' + PAD + '>All wrong runs</td><td' + RIGHT + '>5</td><td' + RIGHT + '>4</td><td'
            + RIGHT + '>3</td></tr>\n</table>') in html                     # counts right-aligned
    cells = re.findall(r"<t[dh](?: [^>]*)?>", html)
    assert len(cells) == 4 * 8 and all(f"padding:{CELL_PAD}" in c for c in cells)
    assert "cell-ph" not in html and not re.search(r"\bh0\d\b", html)      # aggregates only: no task


def test_a_category_with_no_wrong_run_has_no_row_and_one_the_table_does_not_know_comes_last(tmp_path):
    counted = {"counts": {"0": {"fixed": {"settled_wrong": 1, "new_kind": 1, "answer_withheld": 0}}}}
    assert errors_rows(counted, tmp_path)[1] == [["Settled decision wrong", "0", "1", "0"], ["new_kind", "0", "1", "0"],
                                                 ["All wrong runs", "0", "2", "0"]]
    assert errors_rows({"counts": {}}, tmp_path)[1] == [["All wrong runs", "0", "0", "0"]]


def test_a_short_row_spans_the_columns_left_and_a_split_is_not_broken(inp):
    # the claims table (the fill sheet's, and any slide's that holds table.claims): H2's row of two cells
    html = table_claims(inp.conf)
    assert ('<tr><td class="rowh"' + PAD + '>H2 · questions under an unmatched key</td><td colspan="4"' + PAD
            + '>single 5, fixed 0, adaptive 0 (in the runs H2 compares)</td></tr>') in html
    assert "<td" + PAD + ">8–" + WORD_JOINER + "0</td>" in html


def test_without_error_counts_what_the_errors_give_is_a_marked_placeholder_with_a_warning(full, inp, tmp_path, capsys):
    # like the error lines (Howie, Dec 4): written, marked (class="ph" on a sentence, class="cell-ph" on the table's
    # one cell) and warned of. The auditor slide's two sentences from the counts and its chart, and the table of the
    # report, which a slide may still hold
    copy = tmp_path / "heldout-full"
    shutil.copytree(full, copy)
    (copy / errors.COUNTS_JSON).unlink()
    slides = tmp_path / "slides"
    slides.mkdir()
    slot = ('<h3 class="find"><span data-fill="find.errors">n/a</span></h3>\n'
            '<div class="chart-col chart-wide" data-fill="chart.errors">\n<div class="chart"></div>\n</div>\n'
            '<p class="text"><span data-fill="find.auditor">n/a</span> <span data-fill="find.fullonly">n/a</span></p>\n'
            '<table class="tbl" data-fill="table.errors" style="table-layout:fixed"></table>')
    (slides / "auditor.html").write_text(f'<section id="auditor">\n{slot}\n<aside class="notes">n</aside>\n</section>\n')
    assert main([str(copy), "--into", str(slides)]) == 0
    printed = capsys.readouterr()
    assert (f"warning: heldout-full has no {errors.COUNTS_JSON}: the error categories stay marked placeholders; run "
            f"python -m clinforma.eval.errors {copy}") in printed.err
    assert "## Why the wrong runs are wrong (fill sheet only)" in printed.out
    assert "| n/a (run python -m clinforma.eval.errors" in printed.out
    how = f"n/a (run python -m clinforma.eval.errors {copy})"
    text = (slides / "auditor.html").read_text().replace(WORD_JOINER, "")
    assert f'<span class="ph" data-fill="find.errors">{how}</span>' in text
    assert f'<span class="ph" data-fill="find.fullonly">{how}</span>' in text
    assert '<span data-fill="find.auditor">The auditor repaired 1 of the 5' in text      # the gate: describe.json
    assert ('<div class="chart-col chart-wide" data-fill="chart.errors">\n<div class="chart" style="width:1664px; '
            'height:60px">\n<svg aria-label="Wrong runs by cause: not counted."') in text
    assert f'<p class="chart-title" style="position:absolute; left:0px; top:0px; width:1664px">{how}</p>' in text
    assert "<circle" not in text
    assert ('<tr><td class="cell-ph" data-fill="table.errors" colspan="4"' + PAD + f'>{how}</td></tr>\n</table>') in text
    assert text.count("<tr") == 2 and "Why the run is wrong" in text         # the head, then the one marked cell
    assert placeholders(Inputs(inp.folder, inp.conf, inp.desc, inp.summary, None)) == {
        "errors.line", "errors.systems", "table.errors", "find.errors", "find.fullonly"}
    assert placeholders(inp) == set()
    write_into(slides, inp)                                  # with the counts, they replace the placeholders
    text = (slides / "auditor.html").read_text().replace(WORD_JOINER, "")
    assert 'class="ph"' not in text and "cell-ph" not in text
    assert '<span data-fill="find.errors">Wrong runs missing a must-ask answer: single agent 0 of 6' in text
    assert text.count("<circle") == 10 and "One ring per wrong run" in text          # a ring per wrong run
    assert '<td class="rowh"' + PAD + '>All wrong runs</td>' in text
    assert text.count("<table") == 1 and text.count("<svg") == 1 and text.endswith("</aside>\n</section>\n")


def test_the_slides_read_the_error_counts_and_no_per_run_file_of_a_heldout_folder(full):
    # hard rule 2: the held-out folder holds counts only; the slides need nothing else
    assert (full / errors.COUNTS_JSON).is_file() and not (full / errors.ANALYSIS_JSONL).exists()
    assert not (full / errors.LOGS).exists()


# ------------------------------------------------------------------------------------------ the wording, plan §14

def _h(inp, name, **kw):
    return dict(inp.conf["hypotheses"][name], **kw)


def test_a_claim_with_the_same_value_on_every_task_has_no_interval(inp):
    # plan §6: when every task has the same difference, that value and no interval (run 0: H1 was 0 on every task)
    h1 = _h(inp, "H1", verdict="not testable", estimate=0.0, low=None, high=None, split=[0, 0], k=0)
    text = say_h1(h1)
    assert "0 points on every task, split 0–0" in text and "n/a" not in text and "interval" not in text
    p = _h(inp, "P", verdict="not testable", estimate=-0.2, low=None, high=None, split=[0, 3], k=3)
    assert "adaptive minus single −20 points on every task, split 0–3" in say_p(p) and "n/a" not in say_p(p)


def test_each_verdict_is_worded_as_plan_14_says(inp):
    p = _h(inp, "P", verdict="not rejected", p=0.29)
    assert say_p(p).startswith("we could not distinguish them: adaptive minus single +50 points (95% interval +2 to "
                               "+75), split 4–0, p = 0.29")
    assert say_p(_h(inp, "P", verdict="contradicted", p=0.01)).startswith(
        "the data contradict the claim: the single agent was correct more often;")
    assert say_p(_h(inp, "P", verdict="rejected in the claimed direction", p=0.002)).startswith(
        "the adaptive graph was correct more often than the single agent:")
    assert say_h1(_h(inp, "H1", verdict="rejected, condition not met", p=0.01)).startswith(
        "fewer configs that run but are wrong after the audit, because configs stopped running, not because they were "
        "repaired:")
    labels = inp.conf["labels"]
    assert say_h2(_h(inp, "H2", verdict="rejected, condition not met"), labels).startswith(
        "more must-ask answers received (key-matched); not confirmed when questions are matched by their example "
        "patient:")
    one = _h(inp, "H2", verdict="not rejected", level=0.05,
             comparisons={"fixed": dict(inp.conf["hypotheses"]["H2"]["comparisons"]["fixed"], p=0.01),
                          "adaptive": dict(inp.conf["hypotheses"]["H2"]["comparisons"]["adaptive"], p=0.2)})
    assert say_h2(one, labels).startswith("only one comparison was rejected: ")
    # the counts of questions under an unmatched key go beside H2 whatever its verdict, from the same analysis and
    # over the same runs (single asked one on each of the 8 tasks, 5 of them underspecified): at the end of its
    # sentence, and in the claims table in a row of their own right under it, each saying whose runs they count
    unmatched = unmatched_counts(inp.conf)
    assert unmatched == "questions under an unmatched key in the runs H2 compares: single 5, fixed 0, adaptive 0"
    for verdict in ("not testable", "not rejected", "contradicted", "rejected in the claimed direction",
                    "rejected, condition not met", "rejected, condition not computed"):
        h = _h(inp, "H2", verdict=verdict, p=0.04, level=0.05)
        assert say_h2(h, labels, unmatched).endswith("; " + unmatched)
    table = claim_rows(inp.conf)
    assert [r[0] for r in table[2:4]] == ["H2 · must-ask answers received (key-matched): fixed, adaptive − single",
                                          "H2 · questions under an unmatched key"]
    assert table[3] == ["H2 · questions under an unmatched key",
                        "single 5, fixed 0, adaptive 0 (in the runs H2 compares)"]
    lost = json.loads(json.dumps(inp.conf))
    lost["secondary"]["recall"]["systems"]["fixed"]["runs_without_unmatched_count"] = 2
    del lost["secondary"]["recall"]["systems"]["adaptive"]
    assert unmatched_counts(lost) == ("questions under an unmatched key in the runs H2 compares: single 5, fixed 0 "
                                      "(2 runs not recorded), adaptive n/a")
    for name in ("P", "H1", "H2", "H3"):
        for verdict in ("not testable", "not rejected", "contradicted", "rejected in the claimed direction",
                        "rejected, condition not met", "rejected, condition not computed"):
            h = _h(inp, name, verdict=verdict, p=0.04, level=0.05)
            row = claim_row(name, h, labels)
            assert len(row) == 5 and not BANNED.search(" ".join(row))
    assert claim_row("H1", {"computed": False, "reason": "no audit field", "claim": "c", "verdict": "not computed"},
                     labels) == ["H1 · runs but wrong: before − after audit", "not computed: no audit field", "", "",
                                 "not computed"]
    h3 = inp.conf["hypotheses"]["H3"]
    assert correctness_row(h3) == ["H3 · correctness: adaptive − fixed", "0 points (−38 to +38)", "1–1",
                                   "non-inferiority", "not shown"]                 # the lower limit is −38 points
    assert correctness_row(dict(h3, non_inferior=True))[-1] == "shown"          # confirm's verdict, when it gives one


def test_the_short_p_line_agrees_with_the_number_of_tasks_that_differ():
    h = {"computed": True, "estimate": 1 / 15, "k": 1, "split": [1, 0]}
    assert p_short(h) == "adaptive minus single +7 points (1 task differs, not testable, split 1–0)"
    assert "(3 tasks differ, not testable, split 2–1)" in p_short(dict(h, k=3, split=[2, 1]))


def test_non_inferiority_is_read_off_the_interval_when_confirm_gives_no_verdict():
    # plan §5 on one run (Dec 5): shown when the unrounded lower limit of adaptive minus fixed is above −20 points,
    # or when no task differs (confirm gives a zero difference without limits); confirm's own verdict comes first
    def h3(low, est=-0.05, ni=None):
        return {"non_inferior": ni, "difference": {"estimate": est, "low": low, "high": 0.1}}

    assert ni_shown(h3(-0.19)) is True and ni_shown(h3(-0.2)) is False and ni_shown(h3(-0.2001)) is False
    assert ni_shown(h3(-0.38)) is False and ni_shown(h3(-0.38, ni=True)) is True and ni_shown(h3(0.1, ni=False)) is False
    assert ni_shown(h3(None, est=0.0)) is True and ni_shown(h3(None, est=-0.1)) is False
    assert ni_shown({"difference": {}}) is None and ni_shown({}) is None
    row = correctness_row({"difference": {"estimate": 0.0, "low": None, "high": None, "split": [0, 0]}})
    assert row[1:] == ["0 points on every task", "0–0", "non-inferiority", "shown"]


# ------------------------------------------------------------- the sentences of the talk (the find.* keys)

def _talk(inp, right=(8, 10, 10), splits=((2, 0), (2, 0)), received=(0.62, 0.90, 0.92),
          medians=(212_223, 170_638, 156_432), means=(204_058, 184_762, 159_350), questions=(19, 43, 45),
          specialists=((1, 1), (5, 5), (1, 3)), n=15, under=10, k=2):
    """The fixture's analysis with the talk's numbers in the places the sentences read: per system (single, fixed,
    adaptive) the tasks right, the must-ask answers received, the median and mean tokens, the questions and the
    fewest and most specialists per task; the splits of fixed and of adaptive against single; the tasks, the
    underspecified ones, and the tasks on which adaptive and single differ. Aggregates only."""
    conf, desc = json.loads(json.dumps(inp.conf)), json.loads(json.dumps(inp.desc))
    conf["n_tasks"] = n
    conf["hypotheses"]["P"]["k"] = k
    sec = conf["secondary"]
    sec["recall"]["n_tasks"] = under
    for s, split in zip(("fixed", "adaptive"), splits):
        sec["differences"][f"{s} vs single"]["split"] = list(split)
    for i, s in enumerate(SYSTEMS):
        sec["accuracy"][s]["correct"] = right[i]
        sec["recall"]["systems"][s]["mean"] = received[i]
        sec["tokens"]["systems"][s]["median"] = medians[i]
        desc["cost"][s]["tokens"]["mean"] = means[i]
        desc["clarification"][s]["questions"] = questions[i]
        desc["cost"][s]["specialists_per_task"].update(min=specialists[i][0], max=specialists[i][1])
    return conf, desc


def test_the_correctness_sentence_says_every_task_only_when_the_splits_say_so(inp):
    conf, _ = _talk(inp)
    assert find_correct(conf) == ("Both multi-agent systems got every task the single agent got right, and two more "
                                  "each.")
    conf, _ = _talk(inp, right=(8, 11, 10), splits=((3, 0), (2, 0)))
    assert find_correct(conf).endswith("got every task the single agent got right, and three and two more.")
    # a task the single agent got right and the adaptive graph did not: the plain counts
    conf, _ = _talk(inp, right=(8, 10, 9), splits=((2, 0), (2, 1)))
    assert find_correct(conf) == counts_right(conf) == ("Tasks right, of 15: single agent 8, fixed workflow 10, "
                                                        "adaptive graph 9.")
    conf, _ = _talk(inp, right=(8, 8, 8), splits=((0, 0), (0, 0)))         # no task more: the counts
    assert find_correct(conf) == "Tasks right, of 15: single agent 8, fixed workflow 8, adaptive graph 8."
    del conf["secondary"]["differences"]                                  # no splits: the counts
    assert find_correct(conf).startswith("Tasks right, of 15: ")


def test_the_gap_is_called_too_small_only_when_too_few_tasks_differ_for_a_test(inp):
    conf, _ = _talk(inp)
    assert find_gap(conf) == "15 tasks, one run each: a two-task gap is too small for a significance test."
    conf, _ = _talk(inp, right=(8, 10, 9), k=1)
    assert find_gap(conf) == "15 tasks, one run each: a one-task gap is too small for a significance test."
    conf, _ = _talk(inp, right=(8, 10, 14), k=6)                           # six tasks differ: plan §5 tests it
    assert find_gap(conf) == "15 tasks, one run each."
    conf, _ = _talk(inp, right=(8, 10, 8), k=2)                            # no gap to speak of
    assert find_gap(conf) == "15 tasks, one run each."
    conf, _ = _talk(inp, right=(8, 10, 7), k=3)                            # the single agent ahead: no such line
    assert find_gap(conf) == "15 tasks, one run each."


def test_fewer_tokens_is_said_plainly_only_when_median_and_mean_agree(inp):
    conf, desc = _talk(inp)
    assert _fewer_tokens(conf, desc) == "used fewer tokens"
    assert find_questions(conf, desc) == ("The multi-agent systems received more of the must-ask answers, and used "
                                          "fewer tokens.")
    conf, desc = _talk(inp, means=(204_058, 210_000, 159_350))             # the fixed workflow's mean is higher
    assert _fewer_tokens(conf, desc) == "used fewer tokens in a typical run"
    assert find_questions(conf, desc).endswith("must-ask answers, and used fewer tokens in a typical run.")
    del desc["cost"]["fixed"]["tokens"]["mean"]                            # a mean that is missing does not agree
    assert _fewer_tokens(conf, desc) == "used fewer tokens in a typical run"
    conf, desc = _talk(inp, medians=(212_223, 220_000, 156_432))           # one median is higher: nothing on tokens
    assert _fewer_tokens(conf, desc) == ""
    assert find_questions(conf, desc) == "The multi-agent systems received more of the must-ask answers."
    conf, desc = _talk(inp, received=(0.62, 0.62, 0.92))                   # not both received more: what the chart is
    assert find_questions(conf, desc) == "Must-ask answers received and tokens per run, by system."


def test_the_questions_per_task_are_every_question_over_every_task(inp):
    conf, desc = _talk(inp)
    assert _asked_per_task(conf, desc) == {"single": 1, "fixed": 3, "adaptive": 3}      # 19, 43 and 45 over 15 tasks
    assert find_asked(conf, desc) == ("The multi-agent systems asked about three questions per task, the single "
                                      "agent about one.")
    conf, desc = _talk(inp, questions=(19, 30, 45))
    assert find_asked(conf, desc) == ("The fixed workflow asked about two questions per task and the adaptive graph "
                                      "about three, the single agent about one.")
    conf, desc = _talk(inp, questions=(3, 43, 45))
    assert find_asked(conf, desc).endswith("about three questions per task, the single agent less than one.")
    conf, desc = _talk(inp, questions=(15, 15, 15))
    assert find_asked(conf, desc) == "Each system asked about one question per task."
    conf, desc = _talk(inp, questions=(19, None, 45))                      # a count that is missing: no sentence
    assert _asked_per_task(conf, desc) is None and find_asked(conf, desc) == "n/a"
    assert _asked_per_task(dict(conf, n_tasks=0), _talk(inp)[1]) is None


def _counted(**by_system) -> dict:
    """``error_counts.json`` with the wrong runs of run 0 per system and category."""
    return {"counts": {"0": by_system}}


TALK_ERRORS = _counted(single={"missed_question": 5, "asked_unmatched": 1, "other": 1},
                       fixed={errors.FULL_ONLY: 2, "asked_unmatched": 1, "settled_wrong": 1, "other": 1},
                       adaptive={errors.FULL_ONLY: 4, "settled_wrong": 1})


def test_the_errors_sentence_counts_the_wrong_runs_without_a_must_ask_answer(tmp_path):
    assert find_errors(TALK_ERRORS, tmp_path) == ("6 of the single agent’s 7 wrong runs lacked a must-ask answer; 1 "
                                                  "of the multi-agent systems’ 10 did.")
    none = _counted(single={"other": 7}, fixed={"missed_question": 2, "other": 3}, adaptive={"other": 5})
    assert find_errors(none, tmp_path) == ("None of the single agent’s 7 wrong runs lacked a must-ask answer; 2 of the "
                                           "multi-agent systems’ 10 did.")
    one = _counted(single={"missed_question": 1}, fixed={"other": 1}, adaptive={})
    assert find_errors(one, tmp_path) == ("1 of the single agent’s 1 wrong run lacked a must-ask answer; none of the "
                                          "multi-agent systems’ 1 did.")
    # a side with no wrong run, or a wrong run that was not analysed: the plain counts, and nothing claimed of it
    assert find_errors(_counted(fixed={"missed_question": 1, "other": 9}), tmp_path) == (
        "Wrong runs missing a must-ask answer: single agent 0 of 0, multi-agent systems 1 of 10.")
    lost = _counted(single={"missed_question": 2, errors.NO_STATE: 1}, fixed={errors.NO_STATE: 1, "other": 1})
    assert find_errors(lost, tmp_path) == ("Wrong runs missing a must-ask answer: single agent 2 of 3, multi-agent "
                                           "systems 0 of 2; 2 not analysed.")
    assert find_errors(None, tmp_path) == f"n/a (run python -m clinforma.eval.errors {tmp_path})"


def _gate(wrong_before, right_before, repaired=0, regressed=0, passed=0, unknown=0) -> dict:
    """One system's gate of the auditor, as ``describe.json`` gives it."""
    kept = wrong_before - repaired
    return {"before_after": {"correct": {"correct": right_before - regressed, "runs_but_wrong": regressed, "failed": 0},
                             "runs_but_wrong": {"correct": repaired, "runs_but_wrong": kept, "failed": 0},
                             "failed": {"correct": 0, "runs_but_wrong": 0, "failed": 0}},
            "repaired": repaired, "regressed": regressed, "wrong_final": kept + regressed,
            "wrong_final_passed": passed, "wrong_final_unknown": unknown}


def _audited(inp, fixed: dict, adaptive: dict, **kw) -> Inputs:
    return _with(inp, desc=dict(inp.desc, gate={"fixed": fixed, "adaptive": adaptive}), **kw)


def test_the_auditor_sentence_names_the_wrong_runs_once_when_the_audit_changed_nothing(inp):
    talk = _audited(inp, _gate(5, 10, passed=5), _gate(5, 10, passed=5))
    assert find_auditor(talk) == ("The auditor broke none of the 20 correct multi-agent runs, and its test patients "
                                  "caught none of the 10 wrong ones.")
    assert find_auditor(_audited(inp, _gate(5, 10, passed=5), _gate(5, 10, passed=4))) == (
        "The auditor broke none of the 20 correct multi-agent runs, and its test patients caught one of the 10 wrong "
        "ones, but it repaired none of them.")
    assert find_auditor(_audited(inp, _gate(2, 13, passed=2), _gate(1, 14, passed=1))) == (
        "The auditor broke none of the 27 correct multi-agent runs, and its test patients caught none of the three "
        "wrong ones.")
    assert find_auditor(_audited(inp, _gate(5, 0, passed=5), _gate(5, 0, passed=5))) == (   # no correct run to break
        "The auditor’s test patients caught none of the 10 wrong multi-agent runs.")
    assert find_auditor(_audited(inp, _gate(0, 15), _gate(0, 15))) == ("No multi-agent run was wrong before the "
                                                                       "audit or after it.")
    # a repair, a broken run, or a wrong final config whose audit is not known: the counts of each, in digits
    assert find_auditor(_audited(inp, _gate(5, 10, repaired=1, passed=3), _gate(5, 10, regressed=1, passed=5))) == (
        "The auditor repaired 1 of the 10 multi-agent runs that were wrong before it and broke 1 of the 20 correct "
        "ones; 8 of the 10 wrong final configs passed every test patient it wrote.")
    assert find_auditor(_audited(inp, _gate(5, 10, passed=3, unknown=2), _gate(5, 10, passed=5))) == (
        "The auditor repaired 0 of the 10 multi-agent runs that were wrong before it and broke 0 of the 20 correct "
        "ones; 8 of the 8 wrong final configs passed every test patient it wrote.")
    assert find_auditor(inp) == ("The auditor repaired 1 of the 5 multi-agent runs that were wrong before it and "
                                 "broke 0 of the 11 correct ones.")     # the fixture: no audit of a wrong one is known


def test_the_full_data_sentence_says_them_only_after_the_sentence_that_names_the_wrong_runs(inp):
    talk = _audited(inp, _gate(5, 10, passed=5), _gate(5, 10, passed=5), errors=TALK_ERRORS)
    assert find_fullonly(talk) == "Six of them differ from the reference only on full MIMIC-IV, which no agent sees."
    one = _counted(fixed={errors.FULL_ONLY: 1, "other": 4}, adaptive={"other": 5})
    assert find_fullonly(_audited(inp, _gate(5, 10, passed=5), _gate(5, 10, passed=5), errors=one)) == (
        "One of them differs from the reference only on full MIMIC-IV, which no agent sees.")
    # the auditor repaired a run, so its sentence names other runs: this one names its own
    repaired = _audited(inp, _gate(6, 9, repaired=1, passed=5), _gate(5, 10, passed=5), errors=TALK_ERRORS)
    assert find_fullonly(repaired) == ("Six of the 10 wrong multi-agent runs differ from the reference only on full "
                                       "MIMIC-IV, which no agent sees.")
    fewer = _audited(inp, _gate(5, 10, passed=5), _gate(4, 11, passed=4), errors=TALK_ERRORS)   # 9 runs there, 10 here
    assert find_fullonly(fewer).startswith("Six of the 10 wrong multi-agent runs differ ")
    # a demo preview has no full data; a run that was not analysed is said; no wrong run; no counts
    demo = _counted(fixed={"demo_only": 2, errors.FULL_ONLY: 1}, adaptive={"other": 1})
    preview = _audited(inp, _gate(3, 12, passed=3), _gate(1, 14, passed=1), errors=demo, stamp=fulldata.PREVIEW_STAMP)
    assert find_fullonly(preview) == "Two of them differ from the reference only on the demo rows."
    lost = _counted(fixed={errors.FULL_ONLY: 2, errors.NO_STATE: 1}, adaptive={"other": 1})
    assert find_fullonly(_audited(inp, _gate(3, 12, passed=3), _gate(1, 14, passed=1), errors=lost)) == (
        "Two of them differ from the reference only on full MIMIC-IV, which no agent sees; one was not analysed.")
    assert find_fullonly(_with(inp, errors=_counted(single={"other": 3}))) == "No multi-agent run was wrong."
    assert find_fullonly(_with(inp, errors=None)).startswith("n/a (run python -m clinforma.eval.errors")


def test_the_closing_line_on_the_auditor_says_where_the_errors_left_show_only_when_the_counts_hold(inp):
    talk = _audited(inp, _gate(5, 10, passed=5), _gate(5, 10, passed=5), errors=TALK_ERRORS)
    assert find_left(talk) == ("The auditor’s test patients caught none of the errors left: most show only on full "
                               "MIMIC-IV, which no agent sees.")
    every = _counted(single={"other": 2}, fixed={errors.FULL_ONLY: 5}, adaptive={errors.FULL_ONLY: 5})
    assert find_left(_audited(inp, _gate(5, 10, passed=5), _gate(5, 10, passed=5), errors=every)).endswith(
        ": all show only on full MIMIC-IV, which no agent sees.")
    half = _counted(fixed={errors.FULL_ONLY: 5}, adaptive={"other": 5})          # not more than half: no "most"
    assert find_left(_audited(inp, _gate(5, 10, passed=5), _gate(5, 10, passed=5), errors=half)) == (
        "The auditor’s test patients caught none of the errors left.")
    preview = _audited(inp, _gate(5, 10, passed=5), _gate(5, 10, passed=5), stamp="DEMO PREVIEW",
                       errors=_counted(fixed={"demo_only": 5}, adaptive={"demo_only": 4, "other": 1}))
    assert find_left(preview).endswith(": most show only on the demo rows.")
    # a run caught, a repair, a wrong run not analysed, or no error counts: the auditor's own sentence
    caught = _audited(inp, _gate(5, 10, passed=5), _gate(5, 10, passed=4), errors=TALK_ERRORS)
    assert find_left(caught) == find_auditor(caught)
    lost = _counted(fixed={errors.FULL_ONLY: 4, errors.NO_STATE: 1}, adaptive={errors.FULL_ONLY: 5})
    assert find_left(_audited(inp, _gate(5, 10, passed=5), _gate(5, 10, passed=5), errors=lost)) == (
        "The auditor broke none of the 20 correct multi-agent runs, and its test patients caught none of the 10 wrong "
        "ones.")
    assert find_left(_with(talk, errors=None)) == find_auditor(talk)
    assert find_left(inp) == find_auditor(inp)


def test_the_answer_gives_the_counts_and_the_tokens_only_where_they_hold(inp):
    conf, desc = _talk(inp)
    assert find_answer(conf, desc) == ("The systems with specialty agents got 10 tasks exactly right against 8, and "
                                       "used fewer tokens.")
    conf, desc = _talk(inp, right=(8, 11, 10))
    assert find_answer(conf, desc).endswith("got 11 and 10 tasks exactly right against 8, and used fewer tokens.")
    conf, desc = _talk(inp, means=(204_058, 210_000, 159_350))
    assert find_answer(conf, desc).endswith("right against 8, and used fewer tokens in a typical run.")
    conf, desc = _talk(inp, medians=(150_000, 170_638, 156_432))
    assert find_answer(conf, desc).endswith("got 10 tasks exactly right against 8.")
    conf, desc = _talk(inp, right=(8, 10, 8))                              # not both ahead: the counts
    assert find_answer(conf, desc) == "Tasks right, of 15: single agent 8, fixed workflow 10, adaptive graph 8."


def test_what_the_questions_bought_is_said_in_tenths(inp):
    conf, desc = _talk(inp)
    assert find_asking(conf, desc) == ("They received about nine in ten of the must-ask answers, the single agent "
                                       "about six in ten.")
    conf, desc = _talk(inp, received=(0.62, 0.80, 0.92))
    assert "received about eight and nine in ten of the must-ask answers," in find_asking(conf, desc)
    conf, desc = _talk(inp, questions=(19, 30, 45))                        # the questions asked are slide 12's
    assert find_asking(conf, desc) == ("They received about nine in ten of the must-ask answers, the single agent "
                                       "about six in ten.")
    conf, desc = _talk(inp, received=(0.5, 1.0, 0.96))                     # a share that rounds to all: percentages
    assert find_asking(conf, desc) == "They received 100% and 96% of the must-ask answers, the single agent 50%."
    conf, desc = _talk(inp, received=(0.04, 0.9, 0.9))                     # or to none
    assert find_asking(conf, desc).endswith("received 90% of the must-ask answers, the single agent 4%.")
    conf, desc = _talk(inp, received=(0.62, None, 0.92))
    assert find_asking(conf, desc) == "n/a"


def test_the_adaptive_sentence_gives_the_specialists_called_and_the_tokens_only_where_lowest(inp):
    conf, desc = _talk(inp)
    assert find_adaptive(conf, desc) == ("The adaptive graph called one to three specialists per task, not all five, "
                                         "and used the fewest tokens.")
    conf, desc = _talk(inp, means=(150_000, 184_762, 159_350))             # the single agent's mean is lower
    assert find_adaptive(conf, desc).endswith("not all five, and used the fewest tokens in a typical run.")
    conf, desc = _talk(inp, medians=(150_000, 170_638, 156_432), means=(150_000, 184_762, 159_350))
    assert find_adaptive(conf, desc).endswith("not all five, and used fewer tokens than the fixed workflow.")
    conf, desc = _talk(inp, medians=(150_000, 170_638, 156_432), means=(150_000, 150_000, 159_350))
    assert find_adaptive(conf, desc).endswith("and used fewer tokens than the fixed workflow in a typical run.")
    conf, desc = _talk(inp, medians=(212_223, 150_000, 156_432))           # not below the fixed workflow: no clause
    assert find_adaptive(conf, desc) == "The adaptive graph called one to three specialists per task, not all five."
    conf, desc = _talk(inp, specialists=((1, 1), (5, 5), (2, 2)))
    assert find_adaptive(conf, desc).startswith("The adaptive graph called two specialists per task, not all five,")
    conf, desc = _talk(inp, specialists=((1, 1), (5, 5), (1, 5)))          # it called all of them on some task
    assert find_adaptive(conf, desc).startswith("The adaptive graph called one to five specialists per task, and ")
    conf, desc = _talk(inp, specialists=((1, 1), (4, 5), (1, 3)))          # the fixed workflow's count is not fixed
    assert find_adaptive(conf, desc) == "n/a"


def test_the_limits_line_counts_the_claims_the_tests_bear_out(inp):
    def conf(*borne_out):
        return {"hypotheses": {m: {"verdict": "rejected in the claimed direction" if m in borne_out else
                                   "not testable"} for m in ("P", "H1", "H2", "H3")}}

    # Howie, Dec 7: when the tests only fell short, the limits line says so plainly
    assert find_confirmed(conf()) == "too few for statistical confirmation"
    short = conf()
    short["hypotheses"]["H2"]["verdict"] = "not rejected"
    assert find_confirmed(short) == "too few for statistical confirmation"
    for verdict in ("contradicted", "rejected, condition not met", "rejected, condition not computed"):
        against = conf()                      # a test that went against a claim is no shortage of tasks
        against["hypotheses"]["H3"]["verdict"] = verdict
        assert find_confirmed(against) == "none of our four hypotheses statistically confirmed", verdict
    assert find_confirmed(conf("H3")) == "one of our four hypotheses statistically confirmed"
    assert find_confirmed(conf("H2", "H3")) == "two of our four hypotheses statistically confirmed"
    assert find_confirmed(conf("P", "H1", "H2", "H3")) == "all four of our hypotheses statistically confirmed"
    assert find_confirmed(inp.conf) == "one of our four hypotheses statistically confirmed"     # the fixture: H3


def test_the_task_patterns_count_tasks_by_which_systems_are_right():
    labels = ["single", "fixed", "adaptive"]
    pats = task_patterns(rows(), labels)
    assert pats == Counter(tuple(bool(c) for c in cs) for cs in PATTERN.values()) and sum(pats.values()) == 8
    assert patterns_line(pats) == "all three 2 · fixed and adaptive only 3 · fixed only 1 · adaptive only 1 · none 1"
    # plan §9: a run that ended in a system failure is wrong, whatever its config earned; a cell that is not there
    # is not right; a row of another label is not counted
    rs = [dict(r, failure_class="system_error") if (r["label"], r["task_id"]) == ("fixed", "h03") else r
          for r in rows() if (r["label"], r["task_id"]) != ("adaptive", "h06")]
    rs.append(dict(rows()[0], label="single+notes", system="single", correct=True, status="correct"))
    pats = task_patterns(rs, labels)
    assert pats[(True, True, True)] == 0 and pats[(True, False, True)] == 1 and pats[(True, True, False)] == 1
    assert "single and adaptive only 1" in patterns_line(pats) and "single and fixed only 1" in patterns_line(pats)
    assert patterns_line(Counter()) == "n/a"


def test_the_price_line_rounds_to_five_cents_only_when_the_three_means_are_close(inp):
    labels = inp.conf["labels"]

    def desc(*usd):
        return {"cost": {s: {"usd_list": {"mean": u}} for s, u in zip(SYSTEMS, usd)}}

    assert price_line(desc(0.363, 0.356, 0.335), labels) == "About 35 cents a run for each system, at list price."
    assert price_line(desc(0.363, 0.356, 0.31), labels) == "A run costs $0.36, $0.36 and $0.31, at list price."
    assert price_line(desc(0.012, 0.014, 0.011), labels) == "A run costs $0.01, $0.01 and $0.01, at list price."
    assert price_line(desc(0.363, None, 0.335), labels) is None and price_line({}, labels) is None
    conf, _ = _talk(inp)
    assert must_ask_line(conf) == ("A must-ask answer settles a label-changing choice the request leaves open. Of "
                                   "the 15 tasks, 10 have such a choice.")


def test_a_hyphenated_word_is_not_broken_and_text_is_escaped():
    j = WORD_JOINER
    assert _whole("must-ask, label-changing") == f"must-{j}ask, label-{j}changing"
    assert _whole("full MIMIC-IV & <b>") == f"full MIMIC-{j}IV &amp; &lt;b&gt;"
    assert _whole("a - b, 8-0, 30-day, -m") == "a - b, 8-0, 30-day, -m"       # only between two letters
    assert _whole("the single agent’s \"runs\"") == "the single agent’s \"runs\""


def test_the_task_count_gives_the_reason_a_task_is_left_out(inp):
    # plan §9: an unresolved cell is settled, and its task and run index are dropped for all three systems (a cell
    # of a system failure is kept, as an incorrect run)
    conf = json.loads(json.dumps(inp.conf))
    conf.update(n_tasks=7, n_left_out=1)
    v = values(Inputs(inp.folder, conf, inp.desc, inp.summary, inp.errors))
    assert v["tasks.counting"] == ("7 tasks count; 1 left out, where a system's run 0 is unresolved or unscored "
                                   "(analysis plan §9)")


def test_the_values_count_failed_runs_left_out_tasks_and_first_attempt_times(inp):
    # plan §9: a failed run is wrong, and a left-out task is one of the tasks; the time is the median over first
    # attempts (summary.json), and runs without an unmatched count are said
    conf, desc, summary = (json.loads(json.dumps(x)) for x in (inp.conf, inp.desc, inp.summary))
    conf.update(n_tasks=7, n_left_out=1)
    conf["secondary"]["accuracy"]["fixed"].update(runs_but_wrong=1, failed=1, system_failures=1)
    desc["gate"]["adaptive"]["before_after"]["failed"] = {"correct": 1, "runs_but_wrong": 0, "failed": 2}
    desc["gate"]["adaptive"]["repaired"] += 1
    desc["clarification"]["single"]["unmatched"]["missing"] = 2
    summary["systems"]["adaptive"]["seconds_p50"] = 99.0
    v = values(Inputs(inp.folder, conf, desc, summary, inp.errors))
    assert (v["tasks.total"], v["tasks.count"]) == ("8", "7")
    assert v["ma.wrong"] == "4"                  # fixed: 1 ran but was wrong and 1 failed; adaptive: 2 and 0
    assert v["gate.repaired"] == "2 of 8"        # wrong before: 5 ran but were wrong, 3 failed
    assert v["use.seconds"] == "99 s"
    assert "Fixed workflow 1" in system_failures_line(conf) and "Single agent 0" in system_failures_line(conf)
    assert questions_cost_rows(conf, desc)[1][0][2] == "8 of 16 (2 runs not recorded)"


def test_adaptive_runs_that_replay_another_batch_are_timed_by_its_runs(full, tmp_path, capsys):
    # a revision replayed from the response cache did not wait for the model: each adaptive run takes the time of the
    # same task's run in the batch whose calls it replays (one that skips a call takes at most that long)
    replay = []
    for r in rows(task_set=heldout_set(full.parent)):
        if r["label"] == "adaptive":
            n = r["calls"] - (r["task_id"] == "h08")
            r = dict(r, seconds=1.0, calls=n, calls_cached=n, calls_cached_cross_run=n)
        replay.append(r)
    d = analysed(tmp_path / "heldout-rev9-full", replay)
    src = load_rows(full)
    inp = read_inputs(d, load_rows(d), None, heldout=True, seconds_from=(full.name, src))
    assert values(inp)["use.seconds"] == "64 s"           # full's adaptive times, 60 to 67 s: median 63.5
    assert ("use.seconds: 8 of the adaptive runs replay model calls that the runs of heldout-full made, so each takes "
            "the measured time of the same task's run there; 1 makes fewer calls than the run it replays and takes at "
            "most that long.") in inp.notes
    with pytest.raises(SlidesError, match="8 of the adaptive runs of run 0 in heldout-rev9-full replay model calls"):
        read_inputs(d, load_rows(d), None, heldout=True)
    short = [dict(r, calls=1) if (r["label"], r["task_id"]) == ("adaptive", "h01") else r for r in src]
    with pytest.raises(SlidesError, match="1 of the adaptive runs that replay calls another run made cannot take"):
        read_inputs(d, load_rows(d), None, heldout=True, seconds_from=(full.name, short))
    # a run that left the replayed path part of the way (heldout-rev6a, Dec 6): it replayed 9 of the source run's
    # calls and made 3 of its own in 20 s, so it takes at most the source run's time plus its own, 61 + 20 = 81 s
    mixed = [dict(r, calls=12, calls_cached=9, calls_cached_cross_run=9, seconds=20.0)
             if (r["label"], r["task_id"]) == ("adaptive", "h02") else r for r in replay]
    m = analysed(tmp_path / "heldout-rev8-full", mixed)
    inp_m = read_inputs(m, load_rows(m), None, heldout=True, seconds_from=(full.name, src))
    assert values(inp_m)["use.seconds"] == "at most 64 s"     # 60, 62 to 67 and 81 s: median 64.5, an upper bound
    assert inp_m.seconds_bounded == 1 and values(inp)["use.seconds"] == "64 s" and inp.seconds_bounded == 0
    assert ("1 makes fewer calls than the run it replays and takes at most that long. 1 of them also made calls of "
            "their own: each takes at most the time of the run it replays plus its own, so the median is an upper "
            "bound.") in inp_m.notes[-1]
    untimed = [dict(r, seconds=None) if (r["label"], r["task_id"]) == ("adaptive", "h02") else r for r in mixed]
    u = analysed(tmp_path / "heldout-rev7-full", untimed)     # calls of its own and no time of its own: refused
    with pytest.raises(SlidesError, match="1 of the adaptive runs that replay calls another run made cannot take"):
        read_inputs(u, load_rows(u), None, heldout=True, seconds_from=(full.name, src))
    more = [dict(r, calls=10, calls_cached=9) if (r["label"], r["task_id"]) == ("adaptive", "h01") else r
            for r in src]                             # the replayed path made fewer calls than the run replays
    with pytest.raises(SlidesError, match="1 of the adaptive runs that replay calls another run made cannot take"):
        read_inputs(m, load_rows(m), None, heldout=True,
                    seconds_from=(full.name, [dict(r, calls=8) if (r["label"], r["task_id"]) == ("adaptive", "h02")
                                              else r for r in src]))
    assert main([str(d), "--seconds-from", str(full)]) == 0
    printed = capsys.readouterr()
    assert "| use.seconds | 64 s |" in printed.out and "use.seconds: 8 of the adaptive runs" in printed.out
    assert "scores.jsonl of heldout-full: adaptive seconds of the runs replayed (note above) |" in printed.out
    assert not re.search(r"\bh0\d\b", printed.out + printed.err)
    with pytest.raises(SystemExit):
        main([str(d)])
    assert "give --seconds-from" in capsys.readouterr().err


def test_a_deck_filled_again_from_the_full_data_loses_the_preview_line(inp, versions, tmp_path):
    slides = deck_copy(tmp_path)
    write_into(slides, Inputs(inp.folder, inp.conf, inp.desc, inp.summary, inp.errors, fulldata.PREVIEW_STAMP),
               versions)
    assert all('data-fill="preview"' in (slides / f"{sid}.html").read_text() for sid in FILLED)
    write_into(slides, inp, versions)
    for p in slides.glob("*.html"):
        assert 'data-fill="preview"' not in p.read_text() and fulldata.PREVIEW_STAMP not in p.read_text(), p.name


def test_the_guard_warns_of_a_banned_word_and_keeps_the_text():
    # Howie, Dec 4: a rule of wording warns, naming where and the word; the text is kept as it is
    for word in ("supported", "Supported", "unsupported", "matches", "a tie", "ties", "tied", "same accuracy",
                 "no difference", "No  difference"):
        warnings = []
        assert clean(f"the result {word} here", "x.html", warnings) == f"the result {word} here"
        assert len(warnings) == 1 and warnings[0].startswith("x.html: ") and "analysis plan §14" in warnings[0]
        assert repr(BANNED.search(word).group(0)) in warnings[0]
    for word in ("patients", "key-matched", "unmatched key", "matched by their example patient", "entities"):
        warnings = []
        assert clean(word, "x", warnings) == word and warnings == []


# ------------------------------------------------------------------------------------- writing into the slides

def test_every_value_reaches_the_slides_and_a_rerun_changes_nothing(full, inp, tmp_path, capsys):
    # the lean deck of Dec 6: the final systems from one folder, with no --version and no prefixed key; each result
    # slide holds one sentence at 38 px, one chart across the slide and one line under it
    slides = deck_copy(tmp_path)
    args = [str(full), "--into", str(slides)]
    assert main(args) == 0
    out = capsys.readouterr().out
    first = {p.name: p.read_text() for p in slides.glob("*.html")}
    assert {f"{sid}.html" for sid in FILLED} == {line.split("/")[-1] for line in out.splitlines()
                                                 if line.startswith("wrote ")}
    for name, text in first.items():
        assert not re.search(r'class="(?:ph|ph-dark|cell-ph)" data-fill=', text), name
        assert 'data-fill="preview"' not in text and "DEMO PREVIEW" not in text, name
        assert not BANNED.search(text), name
        # our slides end with their speaker notes; a flat slide (data-flat) was written by a person in the slide
        # editor, as the teammate's SQL study was (Dec 6), and keeps what that person gave it
        assert "data-flat" in text or re.search(r"</aside>\s*</section>\s*$", text), name
    v = values(inp)

    def spans(text: str, *keys: str) -> None:
        for key in keys:
            assert f'<span data-fill="{key}">{escape(v[key], quote=False)}</span>' in text, key

    ev, cor, qc, aud, take = (first[f"{sid}.html"].replace(WORD_JOINER, "") for sid in FILLED)
    for sid, text, key, finding in (("correctness", cor, "chart.correctness", "find.correct"),
                                    ("questions-cost", qc, "chart.questions-cost", "find.questions"),
                                    ("auditor", aud, "chart.errors", "find.errors")):
        # one sentence in the slide's heading, one chart across the slide, no table
        assert text.count('<h3 class="find">') == 1 and f'<h3 class="find"><span data-fill="{finding}">' in text, sid
        assert text.count('<div class="chart"') == 1 and text.count("<svg") == 1 and "<table" not in text, sid
        assert f'<div class="chart-col chart-wide" data-fill="{key}">\n<div class="chart" style="width:1664px; ' in text
    # correctness: the sentence, the task grid with each system's count at the end of its row, the line on the gap
    spans(cor, "find.correct")
    assert 'data-fill="find.gap"' not in cor          # Howie, Dec 7: the limits are said once, on the closing slide
    assert ('<span data-fill="find.correct">Both multi-agent systems got every task the single agent got right, and '
            'four more each.</span>') in cor
    assert '>6 <span class="grid-of">of 8</span></p>' in cor and ">One column per task</p>" in cor
    # questions and cost: the sentence, the two panels with their values at the bars, the questions asked per task
    spans(qc, "find.questions", "find.asked")
    assert '<p class="text"><span data-fill="find.asked">Each system asked about two questions per task.</span> The ' \
           'cap is four.</p>' in qc
    assert [x for x in re.findall(r'class="bar-n"[^>]*>([^<]+)<', qc)] == ["50%", "154k", "100%", "304k", "100%", "124k"]
    # the auditor: the wrong runs by cause, then what the auditor did and the runs that differ only on the full data
    spans(aud, "find.errors", "find.auditor", "find.fullonly")
    assert ('<p class="text"><span data-fill="find.auditor">The auditor repaired 1 of the 5 multi-agent runs that were '
            'wrong before it and broke 0 of the 11 correct ones.</span> <span data-fill="find.fullonly">') in aud
    assert ">One ring per wrong run</p>" in aud and aud.count("<circle") == 10
    # the closing slide and the evaluation setup
    spans(take, "find.answer", "find.asking", "find.adaptive", "find.confirmed", "tasks.total")
    assert "find.left" not in take and take.count('class="take-row"') == 2      # the auditor is slide 13's
    assert ('one run each: <span data-fill="find.confirmed">one of our four hypotheses statistically confirmed</span>; '
            + LIMITS + ".</p>") in " ".join(take.split())
    assert "<b>Next:</b>" not in take
    assert ('<span data-fill="tasks.total">8</span> tasks, written by a separate Claude session and reviewed by hand '
            'before any system ran on them; Gemini wrote each reference a second time as a check.') in ev  # Howie, Dec 7
    assert 'and they were reviewed by hand before any system ran on them. Gemini also wrote every reference' in ev
    assert '<span data-fill="tasks.total">8</span> tasks, one run each' in take
    # a hyphenated word is not broken at its hyphen (a sentence at 38 px must not end a line on "must-")
    assert "must-" + WORD_JOINER + "ask answers" in first["questions-cost.html"]
    assert main(args) == 0                                              # a re-run replaces, it does not stack
    assert {p.name: p.read_text() for p in slides.glob("*.html")} == first
    for sid in set(ORDER) - set(FILLED):                                 # slides without values stay as they are
        assert first[f"{sid}.html"] == (DECK / "slides" / f"{sid}.html").read_text(), sid


def test_a_prefixed_key_needs_its_version_and_one_not_given_is_refused(full, rev3, versions, inp, tmp_path, capsys):
    # the deck has no prefixed key since Dec 5, and the --version machinery stays: on a slide that holds one, a key
    # with a prefix is filled from that version's folder, the trend from every folder; without its --version nothing
    # is written, and the error names the key
    slides = tmp_path / "slides"
    slides.mkdir()
    for sid, body in (("a", '<p><span data-fill="say.P">[P]</span></p>'),
                      ("b", '<p><span data-fill="rev3:say.P">[P]</span></p>\n<table class="tbl" data-fill='
                            '"rev3:table.correctness" style="table-layout:fixed"></table>\n<div class="res-chart '
                            'chart-col" data-fill="rev3:chart.questions-cost">\n<div class="chart"></div>\n</div>'),
                      ("c", '<div class="res-chart chart-col" data-fill="trend.chart">\n<div class="chart"></div>\n'
                            '</div>\n<p><span data-fill="trend.questions">[trend]</span></p>')):
        (slides / f"{sid}.html").write_text(f'<section id="{sid}">\n{body}\n<aside class="notes">n</aside>\n'
                                            '</section>\n')
    before = {p.name: p.read_text() for p in slides.glob("*.html")}
    with pytest.raises(SystemExit):
        main([str(full), "--into", str(slides)])
    assert ("unknown data-fill keys: rev3:chart.questions-cost, rev3:say.P, rev3:table.correctness"
            in capsys.readouterr().err)
    assert {p.name: p.read_text() for p in slides.glob("*.html")} == before
    args = [str(full), "--version", f"rev3={rev3}", "--into", str(slides)]
    assert main(args) == 0
    capsys.readouterr()
    filled = {p.name: p.read_text() for p in slides.glob("*.html")}
    assert '<span data-fill="say.P">adaptive minus single +50 points' in filled["a.html"]
    assert '<span data-fill="rev3:say.P">adaptive minus single +62 points' in filled["b.html"]
    assert ('<tr><td class="rowh"' + PAD + '>Fixed workflow</td><td' + PAD + '>100% (8 of 8)</td>'
            in filled["b.html"])                                         # the version's table
    # the version's chart: drawn across the slide, so a slot beside a table becomes one across the slide
    assert ('<div class="chart-col chart-wide" data-fill="rev3:chart.questions-cost">\n<div class="chart" style='
            '"width:1664px; ' in filled["b.html"] and ">Tokens per run (median)</p>" in filled["b.html"])
    assert '<p class="chart-title">Tasks correct of 8, by version</p>' in filled["c.html"]
    assert ('<span data-fill="trend.questions">From run 0 to rev 3, must-ask answers received (key-matched): '
            in filled["c.html"].replace(WORD_JOINER, ""))
    assert main(args) == 0                                              # a re-run replaces, it does not stack
    capsys.readouterr()
    assert {p.name: p.read_text() for p in slides.glob("*.html")} == filled
    with pytest.raises(ValueError, match="unknown data-fill keys: rev9:say.P"):
        fill_html('<section id="a">\n<span data-fill="rev9:say.P">x</span>\n</section>\n', inp, versions=versions)
    with pytest.raises(ValueError, match="unknown data-fill keys: rev3:no.such"):
        fill_html('<section id="a">\n<span data-fill="rev3:no.such">x</span>\n</section>\n', inp, versions=versions)
    for bad in ("rev3", "=x", "3rev=x", "rev 3=x", "rev3="):
        with pytest.raises(SystemExit):
            main([str(full), "--version", bad])
        assert "--version takes KEY=FOLDER" in capsys.readouterr().err, bad
    with pytest.raises(SystemExit):
        main([str(full), "--version", f"rev3={rev3}", "--version", f"rev3={rev3}"])
    assert "--version rev3 is given twice" in capsys.readouterr().err


def test_a_version_over_other_tasks_is_refused_by_counts(full, tmp_path, capsys):
    # a revision must be over the same tasks as run 0: the message gives counts, never a task (hard rule 2)
    fewer = analysed(tmp_path / "heldout-fewer-full", [r for r in rows(task_set=heldout_set(full.parent))
                                                       if r["task_id"] != "h08"])
    capsys.readouterr()
    with pytest.raises(SystemExit):
        main([str(full), "--version", f"rev1={fewer}"])
    err = capsys.readouterr().err
    assert "heldout-fewer-full is not over the tasks of heldout-full: 7 and 8 tasks, 1 not in both" in err
    assert not re.search(r"\bh0\d\b", err)


def test_versions_parse_label_and_split_their_keys():
    assert parse_version("rev3=results/eval/x") == ("rev3", Path("results/eval/x"))
    assert parse_version("a_b-2=f") == ("a_b-2", Path("f"))
    assert version_label("rev3") == "Rev 3" and version_label("rev12") == "Rev 12" and version_label("alt") == "alt"
    assert split_key("rev3:say.P") == ("rev3", "say.P") and split_key("say.P") == (None, "say.P")
    for bad in ("rev3", "=f", "3a=f", "a b=f", "a="):
        with pytest.raises(SlidesError, match="--version takes KEY=FOLDER"):
            parse_version(bad)


def test_the_fill_sheet_lists_every_version_after_run_0_as_post_hoc(full, rev3, capsys):
    assert main([str(full), "--version", f"rev3={rev3}"]) == 0
    md = capsys.readouterr().out
    assert "## Versions (revised after run 0: post-hoc)" in md
    assert "Run 0 is heldout-full; Rev 3 (`rev3:`) is heldout-rev3-full." in md
    assert "| Version | single | fixed | adaptive |" in md
    assert "| Run 0 | 2 of 8 | 6 of 8 | 6 of 8 |\n| Rev 3 | 1 of 8 | 8 of 8 | 6 of 8 |" in md
    assert "trend.questions: From run 0 to rev 3, must-ask answers received (key-matched): single 50% → 50%" in md
    assert "### Rev 3 (`rev3:`, heldout-rev3-full)" in md
    assert "| rev3:say.P | adaptive minus single +62 points (95% interval +14 to +83), split 5–0;" in md
    assert "| rev3:gate.repaired | 1 of 3 |" in md and "| rev3:use.seconds | 64 s |" in md
    assert "| H3 · correctness: adaptive − fixed | −25 points (−59 to +12) | 0–2 | non-inferiority | not shown |" in md
    assert not BANNED.search(md) and not re.search(r"\bh0\d\b", md)


def test_the_trend_chart_draws_every_version_in_order_within_the_pinned_limit(inp, versions, full, rev3, tmp_path,
                                                                              capsys):
    ser = series(inp, versions)
    assert [label for label, _ in ser] == ["Run 0", "Rev 3"]
    assert _trend_counts(ser) == (8, [("Run 0", [2, 6, 6]), ("Rev 3", [1, 8, 6])])
    html = chart_trend(ser)
    # the title and the legend are flow boxes above the chart; the chart is one svg with at most 24 pinned children
    assert html.startswith('<p class="chart-title">Tasks correct of 8, by version</p>\n<div class="legend">')
    assert html.count('<div class="legend-item"><div class="sw fill-') == 3
    host = html[html.index('<div class="chart"'):]
    assert host.count("<svg") == 1 and len(re.findall(r"position:absolute", host)) <= MAX_PINNED
    assert set(re.findall(r'<p class="([^"]+)" style="position:absolute', host)) == {"chart-tick", "chart-x"}
    assert re.findall(r'class="chart-x"[^>]*>([^<]+)<', host) == ["Run 0", "Rev 3"]
    ticks = [x.replace(WORD_JOINER, "") for x in re.findall(r'class="chart-tick"[^>]*>([^<]+)<', host)]
    assert ticks[:5] == ["0", "2", "4", "6", "8"]                           # the axis, 0 to the number of tasks
    assert ticks[5:] == ["2", "6", "6", "1", "8", "6", "frozen systems", "revised after run 0 (post-hoc)"]
    assert 'aria-label="Tasks correct of 8 per system and version: Run 0: single 2, fixed 6, adaptive 6; Rev 3: ' \
           'single 1, fixed 8, adaptive 6."' in host
    # a column per system and version, as tall as its count: 276 px for 8 tasks, from the baseline at 316
    tops = [float(y) for y in re.findall(r'<path d="M[\d.]+,316\.0 V[\d.]+ Q[\d.]+,([\d.]+) ', host)]
    assert tops == [316 - 276 * k / 8 for k in (2, 6, 6, 1, 8, 6)]
    assert [c for c in re.findall(r'fill="(#[0-9A-F]{6})"/>', host)] == ["#257DE0", "#F47230", "#00B894"] * 2
    # the longest set: four versions keep the chart within the limit
    four = chart_trend([("Run 0", inp.conf)] + [(f"Rev {i}", versions[0].inp.conf) for i in (1, 2, 3)])
    assert len(re.findall(r"position:absolute", four[four.index('<div class="chart"'):])) <= MAX_PINNED
    other = json.loads(json.dumps(versions[0].inp.conf))
    for a in other["secondary"]["accuracy"].values():
        a["n_tasks"] = 7
    with pytest.raises(SlidesError, match="the versions count different numbers of tasks"):
        chart_trend([("Run 0", inp.conf), ("Rev 3", other)])
    assert trend_questions(ser) == ("From run 0 to rev 3, must-ask answers received (key-matched): single 50% → 50%, "
                                    "fixed 100% → 100%, adaptive 100% → 100%; median tokens: single 154k → 154k, "
                                    "fixed 304k → 304k, adaptive 124k → 124k")
    assert main([str(full), "--version", f"rev3={rev3}", "--charts", str(tmp_path / "charts")]) == 0
    capsys.readouterr()
    assert (tmp_path / "charts" / "trend_chart.html").read_text().startswith('<p class="chart-title">Tasks correct')


def test_a_value_with_a_banned_word_is_written_with_a_warning_that_names_the_slide(full, rev3, tmp_path, monkeypatch,
                                                                                       capsys):
    slides = deck_copy(tmp_path)
    import clinforma.eval.slides as sl
    monkeypatch.setattr(sl, "find_correct", lambda conf: "the claim is supported")     # the correctness slide's sentence
    assert main([str(full), "--version", f"rev3={rev3}", "--into", str(slides)]) == 0
    printed = capsys.readouterr()
    assert "the claim is supported" in (slides / "correctness.html").read_text()
    assert "warning: correctness.html: 'supported' is not used for results (analysis plan §14)" in printed.err
    assert "warning: the fill sheet: 'supported'" in printed.err
    assert f"wrote {slides / 'correctness.html'}" in printed.out


def test_an_unknown_key_is_refused(inp):
    with pytest.raises(ValueError, match="unknown data-fill keys: x.y"):
        fill_html('<section id="a">\n<span class="ph" data-fill="x.y">[n]</span>\n</section>\n', inp)


def _with(inp, **kw) -> Inputs:
    """The fixture's inputs with some of them replaced (``errors=``, ``patterns=``, ``stamp=``, ``conf=``, ``desc=``)."""
    base = dict(folder=inp.folder, conf=inp.conf, desc=inp.desc, summary=inp.summary, errors=inp.errors,
                stamp=inp.stamp, patterns=inp.patterns)
    return Inputs(**{**base, **kw})


def _plain(html: str) -> str:
    return html.replace(WORD_JOINER, "")


def test_the_three_charts_are_one_svg_across_the_slide_with_few_pinned_labels(inp):
    drawn = charts(inp)
    assert list(drawn) == list(CHARTS) == ["chart.correctness", "chart.questions-cost", "chart.errors"]
    for key, html in drawn.items():
        assert html.startswith(f'<div class="chart" style="width:{FULL}px; height:'), key
        assert html.count("<svg") == 1 and html.count("<div") == 1, key       # a host holds no other div
        pins = re.findall(r'<p class="([^"]+)" style="position:absolute', html)
        assert pins and len(re.findall(r"position:absolute", html)) <= MAX_PINNED, key   # the svg is pinned too
        assert set(pins) <= {"grid-sys", "grid-n", "grid-cap", "grid-lab", "bar-n", "chart-title"}, key
        assert "chart-tick" not in html, key                                 # no axis: each value is at its mark
        for name in ("Single agent", "Fixed workflow", "Adaptive graph"):
            assert f">{name}</p>" in html, key
        assert "recall" not in html.lower() and not BANNED.search(html), key
        assert not re.search(r"\bh0\d\b", html), key                         # counts only: no task


def test_the_task_grid_draws_a_column_per_task_in_the_order_of_the_patterns(inp):
    # 8 tasks: all three right on 2, fixed and adaptive only on 3, fixed only on 1, adaptive only on 1, none on 1
    assert inp.patterns == Counter({(False, True, True): 3, (True, True, True): 2, (False, False, True): 1,
                                    (False, True, False): 1, (False, False, False): 1})
    cor = _plain(chart_correctness(inp))
    circles = re.findall(r'<circle cx="(\d+)" cy="(\d+)" r="[\d.]+" fill="([^"]+)"', cor)
    assert len(circles) == 24                                              # a circle per system and task
    xs = sorted({int(x) for x, _, _ in circles})
    assert xs == [350, 422, 534, 606, 678, 750, 822, 934]                  # 72 px apart, 40 px more between groups
    by_row = {y: [fill for x, yy, fill in sorted(circles, key=lambda c: int(c[0])) if yy == y] for y in ("86", "190", "294")}
    ring = "none"
    assert by_row["86"] == ["#257DE0"] * 2 + [ring] * 6                    # the single agent: the first group only
    assert by_row["190"] == ["#F47230"] * 6 + [ring, ring]                 # fixed: not adaptive-only, not the last
    assert by_row["294"] == ["#00B894"] * 5 + [ring, "#00B894", ring]
    assert cor.count('fill="none" stroke="#9C978C" stroke-width="3"') == 10       # a ring where a system was wrong
    assert re.findall(r'class="grid-cap"[^>]*>([^<]+)<', cor) == ["All three systems", "Multi-agent only", "No system"]
    assert cor.count("<path") == 3                                         # a bracket under each group drawn
    assert re.findall(r'class="grid-n"[^>]*>(\d+) <span class="grid-of">of (\d+)</span>', cor) == [
        ("2", "8"), ("6", "8"), ("6", "8")]
    assert ">One column per task</p>" in cor and ">Right for</p>" in cor
    assert 'aria-label="Tasks right per system: Single agent 2 of 8; Fixed workflow 6 of 8; Adaptive graph 6 of 8."' in cor
    # every combination of right and wrong belongs to one group; a task the single agent alone got right has its own
    assert sorted(pat for _, group in GRID_GROUPS for pat in group) == sorted(itertools.product((False, True), repeat=3))
    alone = _plain(chart_correctness(_with(inp, patterns=Counter({(True, False, False): 1, (True, True, True): 14}))))
    assert re.findall(r'class="grid-cap"[^>]*>([^<]+)<', alone) == ["All three systems",
                                                                    "Single agent, not both others"]
    assert alone.count("<circle") == 45 and alone.count('<span class="grid-of">of 15</span>') == 3
    assert max(int(x) for x in re.findall(r'<circle cx="(\d+)"', alone)) + 25 <= FULL - COUNT_W - 24  # clear of counts


def test_the_answers_and_tokens_chart_writes_each_value_at_its_bar(inp):
    qc = _plain(chart_questions_cost(inp))
    # must-ask answers received 50%, 100%, 100% of a 520-px track from 325; a bar ends 6 px after its corner starts
    assert qc.count('width="520" height="44" rx="6" fill="#F1EEE7"') == 3
    assert qc.count("H579.0 Q585.0") == 1 and qc.count("H839.0 Q845.0") == 2
    # median tokens 153.5k, 303.5k, 123.5k from a common zero at 1085; the largest is 430 px long
    assert qc.count("H1509.0 Q1515.0") == 1 and "H1296.5 Q1302.5" in qc and "H1254.0 Q1260.0" in qc
    assert re.findall(r'class="bar-n"[^>]*>([^<]+)<', qc) == ["50%", "154k", "100%", "304k", "100%", "124k"]
    assert re.findall(r'class="chart-title"[^>]*>([^<]+)<', qc) == ["Must-ask answers received",
                                                                   "Tokens per run (median)"]
    assert (">A must-ask answer settles a label-changing choice the request leaves open. Of the 8 tasks, 5 have such "
            "a choice.</p>") in qc
    assert ">A run costs $0.15, $0.30 and $0.12, at list price.</p>" in qc
    assert ('aria-label="Single agent: 50% of the must-ask answers received, median 154k tokens per run; Fixed '
            'workflow: 100%') in qc
    zero = json.loads(json.dumps(inp.conf))
    zero["secondary"]["recall"]["systems"]["single"].update(mean=0.0)
    none = chart_questions_cost(_with(inp, conf=zero))
    assert none.count('fill="#257DE0"') == 1 and ">0%</p>" in none          # no answers bar: its track and its value


def test_the_errors_chart_draws_a_ring_per_wrong_run_by_cause(inp):
    counted = _errors_counted()
    e = _with(inp, errors=counted)
    assert error_causes(e) == [("Missing a must-ask answer", {"single": 3, "fixed": 0, "adaptive": 0}),
                               ("Differs only on full MIMIC-IV", {"single": 0, "fixed": 2, "adaptive": 1}),
                               ("Other", {"single": 2, "fixed": 2, "adaptive": 2})]   # run index 1 is not counted
    html = _plain(chart_errors(e))
    assert re.findall(r'class="chart-title"[^>]*>([^<]+)<', html) == ["Missing a must-ask answer",
                                                                     "Differs only on full MIMIC-IV", "Other"]
    rings = Counter(re.findall(r'<circle [^>]*stroke="(#[0-9A-F]{6})" stroke-width="5"/>', html))
    assert rings == {"#257DE0": 5, "#F47230": 4, "#00B894": 3}             # a ring per wrong run, in its system's colour
    assert html.count('stroke-linecap="round"') == 3                       # a dash where a system has no such run
    assert ">One ring per wrong run</p>" in html
    assert ('aria-label="Wrong runs by cause. Missing a must-ask answer: single agent 3, fixed workflow 0, adaptive '
            'graph 0. Differs only on full MIMIC-IV: single agent 0, fixed workflow 2, adaptive graph 1. Other: '
            'single agent 2, fixed workflow 2, adaptive graph 2."') in html
    # the rings of a full column close up and stay inside it (the next column starts at 825)
    many = {"counts": {"0": {"single": {"missed_question": 12}}}}
    xs = [float(x) for x in re.findall(r'<circle cx="([\d.]+)"', chart_errors(_with(inp, errors=many)))]
    assert len(xs) == 12 and xs[0] == 345.0 and max(xs) + 20 <= 825 - 20 and xs == sorted(xs)
    # a demo preview has no full data: the runs that pass every hidden patient differ on the demo rows
    demo = {"counts": {"0": {"fixed": {"demo_only": 2, errors.FULL_ONLY: 5}}}}
    preview = _with(inp, errors=demo, stamp=fulldata.PREVIEW_STAMP)
    assert error_causes(preview)[1] == ("Differs only on the demo rows", {"single": 0, "fixed": 2, "adaptive": 0})
    assert error_causes(preview)[2] == ("Other", {"single": 0, "fixed": 5, "adaptive": 0})
    # without error_counts.json: one line that says how to make it
    assert error_causes(_with(inp, errors=None)) is None
    missing = chart_errors(_with(inp, errors=None))
    assert 'height:60px' in missing and "<circle" not in missing and "n/a (run python -m clinforma.eval.errors" in missing


def test_bar_shape_and_interval_format():
    path = _bar(100, 200, 50, "#000000")
    assert path.startswith(f'<path d="M100.0,{50 - BAR / 2:.1f} H196.0 Q200.0') and path.endswith('fill="#000000"/>')
    assert _bar(100, 100, 50, "#000000") == ""
    thick = _bar(0, 100, 50, "#000000", 44, 6.0)                        # the talk's bars: 44 px thick, 6-px corners
    assert thick.startswith('<path d="M0.0,28.0 H94.0 Q100.0,28.0 100.0,34.0 V66.0')
    assert ci(0.2152, 0.7848) == "22–78%" and ci(float("nan"), 0.5) == "n/a" and ci(None, 0.5) == "n/a"


def test_charts_option_writes_the_fragments(full, tmp_path, capsys):
    assert main([str(full), "--charts", str(tmp_path / "charts")]) == 0
    assert (tmp_path / "charts" / "chart_correctness.html").read_text().startswith('<div class="chart"')
    assert (tmp_path / "charts" / "chart_questions_cost.html").exists()
    capsys.readouterr()


# ------------------------------------------------------------------------- the guard: full data, run 0, dev rule

def test_a_heldout_folder_not_scored_on_the_full_data_is_refused_unless_a_preview_is_asked_for(full, tmp_path,
                                                                                                      capsys):
    d = analysed(tmp_path / "heldout-x", rows(task_set=heldout_set(tmp_path), full=False), full=False,
                 demo_preview=True)
    capsys.readouterr()
    with pytest.raises(SystemExit):
        main([str(d)])
    err = capsys.readouterr().err
    assert "fullscore apply" in err and fulldata.PREVIEW_OPTION in err
    assert main([str(d), fulldata.PREVIEW_OPTION]) == 0
    md = capsys.readouterr().out
    assert md.startswith(fulldata.PREVIEW_STAMP + "\n\n# Slide values: heldout-x")
    assert "demo rows only" in md and "rows differ only on full MIMIC-IV" not in md
    v = analysed(tmp_path / "heldout-y", changed(rows(task_set=heldout_set(tmp_path), full=False), REV3), full=False,
                 demo_preview=True)
    capsys.readouterr()
    with pytest.raises(SystemExit):                     # a version passes the same guard as the main folder
        main([str(full), "--version", f"rev3={v}"])
    err = capsys.readouterr().err
    assert "fullscore apply" in err and "heldout-y" in err
    slides = deck_copy(tmp_path)
    assert main([str(d), fulldata.PREVIEW_OPTION, "--version", f"rev3={v}", "--into", str(slides)]) == 0
    capsys.readouterr()
    for sid in FILLED:                                        # a preview copy says so at the top of every slide
        text = (slides / f"{sid}.html").read_text()
        assert re.match(r'<section[^>]*>\n<p class="small" data-fill="preview"[^>]*>DEMO PREVIEW', text), sid


def test_into_refuses_a_dev_batch_unless_allowed_and_marks_the_copy(tmp_path, capsys):
    d = analysed(tmp_path / "dev-x-full", rows())
    slides = deck_copy(tmp_path)
    with pytest.raises(SystemExit):
        main([str(d), "--into", str(slides)])
    assert "development numbers never go on the slides" in capsys.readouterr().err
    v = analysed(tmp_path / "dev-y-full", changed(rows(), REV3))
    capsys.readouterr()
    assert main([str(d), "--into", str(slides), "--allow-dev", "--version", f"rev3={v}"]) == 0
    assert capsys.readouterr().out.startswith("Development batch: the prompts were tuned on these tasks")
    assert "Development batch: the prompts were tuned" in (slides / "correctness.html").read_text()


def test_into_takes_a_folder_for_held_out_only_when_its_rows_and_fullscore_say_so_too(tmp_path, capsys):
    # review C-DEVRULE: a folder whose name says held-out is not enough; every row must come from a held-out task
    # set, and fullscore.json, when it says, must agree
    named = analysed(tmp_path / "heldout-looking-dev-full", rows())              # development rows
    (named / fulldata.PROVENANCE).write_text(json.dumps({"format": "clinforma-fullscore/1", "heldout": False,
                                                         "scores": {"dataset": fulldata.FULL_BUILD}}))
    slides = deck_copy(tmp_path)
    with pytest.raises(SystemExit):
        main([str(named), "--into", str(slides)])
    assert "development numbers never go on the slides" in capsys.readouterr().err
    assert main([str(named), "--into", str(slides), "--allow-dev", "--version", f"rev3={named}"]) == 0
    capsys.readouterr()
    assert "Development batch: the prompts were tuned" in (slides / "correctness.html").read_text()
    said = tmp_path / "said"
    said.mkdir()
    mixed = analysed(said / "heldout-full", rows(task_set=heldout_set(tmp_path)))
    (mixed / fulldata.PROVENANCE).write_text(json.dumps({"format": "clinforma-fullscore/1", "heldout": False,
                                                         "scores": {"dataset": fulldata.FULL_BUILD}}))
    with pytest.raises(SystemExit):
        main([str(mixed), "--into", str(deck_copy(said))])
    assert "development numbers never go on the slides" in capsys.readouterr().err


def test_the_inputs_must_be_the_interim_analysis_of_this_folder_as_it_is_now(full, rev3, tmp_path, capsys):
    d = tmp_path / "heldout-full"
    shutil.copytree(full, d)

    def refused(match):
        with pytest.raises(SystemExit):
            main([str(d)])
        assert match in capsys.readouterr().err

    conf = json.loads((d / "confirm_interim.json").read_text())
    (d / "confirm_interim.json").write_text(json.dumps(dict(conf, batch="heldout-other")))
    refused("was made for heldout-other")
    (d / "confirm_interim.json").write_text(json.dumps(dict(conf, interim=False, runs=3)))
    refused("is not the interim analysis of run 0")
    (d / "confirm_interim.json").unlink()
    refused("has no confirm_interim.json: run python -m clinforma.eval.confirm")
    (d / "confirm_interim.json").write_text(json.dumps(conf))
    desc = json.loads((d / "describe.json").read_text())
    (d / "describe.json").write_text(json.dumps(dict(desc, n_rows=23)))
    refused("describe.json is out of date")
    (d / "describe.json").write_text(json.dumps(desc))
    summary = json.loads((d / "summary.json").read_text())
    (d / "summary.json").write_text(json.dumps(dict(summary, preview=fulldata.PREVIEW_STAMP)))
    refused("summary.json was not written for heldout-full as it is now scored")
    (d / "summary.json").write_text(json.dumps(summary))
    counted = json.loads((d / "error_counts.json").read_text())
    (d / "error_counts.json").write_text(json.dumps(dict(counted, n_wrong=counted["n_wrong"] - 1)))
    refused("error_counts.json is out of date")
    (d / "error_counts.json").write_text(json.dumps(dict(counted, batch="heldout-other")))
    refused("error_counts.json is out of date")
    (d / "error_counts.json").write_text(json.dumps(dict(counted, preview=fulldata.PREVIEW_STAMP)))
    refused("error_counts.json is out of date")
    (d / "error_counts.json").unlink()
    assert main([str(d)]) == 0                                          # the sheet says what is missing
    printed = capsys.readouterr()
    assert "n/a (run python -m clinforma.eval.errors" in printed.out
    assert "warning: heldout-full has no error_counts.json" in printed.err
    assert "warning: heldout-full has no error_counts.json" in printed.out        # in the sheet too
    slides = deck_copy(tmp_path)
    (slides / "zz.html").write_text('<section id="zz">\n<table class="tbl" data-fill="rev3:table.errors" style='
                                    '"table-layout:fixed"></table>\n<aside class="notes">n</aside>\n</section>\n')
    into = ["--version", f"rev3={rev3}", "--into", str(slides)]
    assert main([str(d), *into]) == 0                                   # Howie, Dec 4: written, marked, and warned
    printed = capsys.readouterr()
    assert "warning: heldout-full has no error_counts.json" in printed.err
    auditor = _plain((slides / "auditor.html").read_text())             # still placeholders, filled by a re-run
    for key in ("find.errors", "find.fullonly"):
        assert f'<span class="ph" data-fill="{key}">n/a (run python -m clinforma.eval.errors' in auditor, key
    assert 'aria-label="Wrong runs by cause: not counted."' in auditor and "<circle" not in auditor
    assert '<span data-fill="find.auditor">The auditor repaired 1 of the 5' in auditor   # the gate: describe.json
    version = (slides / "zz.html").read_text()                          # the version has its counts
    assert "cell-ph" not in version and '<td class="rowh"' + PAD + '>All wrong runs</td>' in version
    shutil.copy(full / "error_counts.json", d / "error_counts.json")
    assert main([str(d), *into]) == 0
    assert "warning" not in capsys.readouterr().err
    auditor = (slides / "auditor.html").read_text()
    assert 'class="ph"' not in auditor and auditor.count("<circle") == 10 and "One ring per wrong run" in auditor


def _rescored(folder, changes: dict) -> None:
    """Rewrites scores.jsonl in place: each (system, task) in ``changes`` becomes correct (True) or runs-but-wrong
    (False), as a rescoring would leave it. The row count stays as it was."""
    out = []
    for line in (folder / "scores.jsonl").read_text().splitlines():
        r = json.loads(line)
        c = changes.get((r["label"], r["task_id"]))
        if c is not None:
            status = "correct" if c else "runs_but_wrong"
            r.update(status=status, correct=c, runs=True, demo_status=status, demo_correct=c, full_equal=c,
                     full_runs=True, pre_audit_status=status, pre_audit_correct=c, repaired=False,
                     full_n_only_reference=0 if c else "1-9", full_n_only_config=0 if c else 12)
        out.append(json.dumps(r) + "\n")
    (folder / "scores.jsonl").write_text("".join(out))


@pytest.mark.parametrize("changes", [
    {("single", "h03"): False, ("fixed", "h04"): True},       # each system's count changes; rows and wrong runs not
    {("single", "h03"): False, ("single", "h05"): True},      # every system keeps its counts; P's split changes
])
def test_an_interim_analysis_of_other_rows_is_refused_when_the_counts_of_rows_and_wrong_runs_agree(
        full, tmp_path, capsys, changes):
    d = tmp_path / "heldout-full"
    shutil.copytree(full, d)
    wrong = sum(_wrong(r) for r in load_rows(d))
    _rescored(d, changes)
    assert len(load_rows(d)) == 24 and sum(_wrong(r) for r in load_rows(d)) == wrong
    capsys.readouterr()
    with pytest.raises(SystemExit):
        main([str(d)])
    err = capsys.readouterr().err
    assert "confirm_interim.json is out of date" in err and "python -m clinforma.eval.confirm" in err
    assert not any(t in err for t in PATTERN)                      # counts only: no task of a held-out folder


def test_a_gate_that_counts_a_system_failure_by_its_config_is_warned_of(tmp_path, capsys):
    # plan §9: a run that ended in a system failure is failed, whatever its config earned. confirm's H1 and describe
    # count it so; a describe.json that counts it by its config's status gives the auditor slide a gate that
    # disagrees. Howie, Dec 4: the slides warn and are still made
    rs = rows()
    for r in rs:
        if (r["label"], r["task_id"]) in (("fixed", "h03"), ("fixed", "h04")):    # correct; runs but wrong
            r["failure_class"] = "system_error"
    d = analysed(tmp_path / "heldout-full", rs)
    desc = json.loads((d / "describe.json").read_text())
    fixed = desc["outcome"]["fixed"]
    assert (fixed["correct"], fixed["runs_but_wrong"], fixed["failed"]) == (5, 1, 2)
    assert desc["gate"]["fixed"]["before_after"]["correct"]["failed"] == 1
    assert desc["gate"]["fixed"]["before_after"]["runs_but_wrong"]["failed"] == 1
    assert "whatever its config earned (analysis plan §9); fixed: 2." in (d / "describe.md").read_text()
    capsys.readouterr()
    assert main([str(d)]) == 0                                          # describe follows plan §9
    assert "warning" not in capsys.readouterr().err
    fixed.update(correct=6, runs_but_wrong=2, failed=0)                 # as a describe that counts them by config
    (d / "describe.json").write_text(json.dumps(desc))
    capsys.readouterr()
    assert main([str(d)]) == 0
    printed = capsys.readouterr()
    gate = "warning: describe.json counts 2 fixed or adaptive runs that ended in a system failure by their config's"
    assert gate in printed.err and gate.removeprefix("warning: ") in printed.out           # in the sheet too
    assert "analysis plan §9" in printed.err and f"rerun python -m clinforma.eval.describe {d}" in printed.err
    assert "fixed failed 0 in describe.json, 2 in confirm_interim.json" in printed.err   # disagreements, beside it
    assert not re.search(r"\bh0\d\b", printed.err)


def test_a_describe_json_made_before_describe_counted_confirms_cells_is_warned_of_by_its_cause(tmp_path, capsys,
                                                                                                monkeypatch):
    # a describe.json of the describe that counted every row (no `selection`) beside a system_error row whose
    # status is not failed: its gate disagrees with confirm's H1 because the file is stale, not because describe
    # counts the system failure by its config. The warning names that cause and the command that remakes the file
    # (Howie, Dec 4: the slides are still made)
    rs, attempts = _crash_and_gap(heldout_set(tmp_path))
    for r in rs:
        if (r["label"], r["task_id"]) == ("fixed", "h01"):
            assert r["status"] == "correct"
            r["failure_class"] = "system_error"
    d = analysed(tmp_path / "heldout-full", rs, attempts=attempts)
    with monkeypatch.context() as mp:                       # the describe that counted every row of the folder
        mp.setattr(confirm, "counted_rows", lambda batch, runs=None: confirm.Counted(load_rows(batch), computed=False,
                                                                                     reason="every row"))
        mp.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
        assert describe.main([str(d), "--no-aces"]) == 0
    old = json.loads((d / "describe.json").read_text())
    del old["selection"], old["n_counted"]
    (d / "describe.json").write_text(json.dumps(old))
    capsys.readouterr()
    assert main([str(d)]) == 0
    printed = capsys.readouterr()
    stale = ("warning: describe.json was made before describe counted confirm's cells: rerun python -m "
             f"clinforma.eval.describe {d}")
    assert stale in printed.err and stale.removeprefix("warning: ") in printed.out
    assert "fixed failed 1 in describe.json, 2 in confirm_interim.json" in printed.err
    assert "config's status" not in printed.err                          # not the gate's warning: not its cause
    assert not re.search(r"\bh0\d\b", printed.err)


def test_a_heldout_folder_with_a_later_run_index_gives_run_0_alone_with_a_note(tmp_path, capsys):
    # Howie, Dec 4: the talk uses run 0 only (plan §2), so the slides read run 0 alone, with a note, instead of
    # refusing the folder; describe.json and summary.json, which count later rows too, are not read: the slides
    # make those tables from run 0 themselves
    d = analysed(tmp_path / "heldout-full", rows())
    capsys.readouterr()
    assert main([str(d)]) == 0
    run0 = capsys.readouterr().out
    later = [dict(r, run_index=1, run_id=r["run_id"] + "-1", status="failed", correct=False, runs=False,
                  pre_audit_status="failed", pre_audit_correct=False, repaired=False, seconds=999.0, usd_list=9.0,
                  demo_status="failed", demo_correct=False, full_equal=False, full_runs=False) for r in rows()]
    with (d / "scores.jsonl").open("a") as f:
        f.write("".join(json.dumps(r) + "\n" for r in later))
    for name in ("describe.json", "summary.json"):
        (d / name).write_text(json.dumps({"batch": "something else"}))
    assert main([str(d)]) == 0
    printed = capsys.readouterr()
    note = ("note: heldout-full holds 24 rows of a run index above 0; the talk uses run 0 only (analysis plan §2): "
            "the slides read run 0 alone")
    assert note in printed.out and "warning" not in printed.err
    def body(text):
        return [line for line in text.splitlines() if line and not line.startswith("note: ")]

    assert body(printed.out) == body(run0)
    assert "| use.seconds | 64 s |" in printed.out and "| use.usd | $0.12 |" in printed.out
    assert not re.search(r"\bh0\d\b", printed.out + printed.err)


def _crash_and_gap(task_set: str) -> tuple[list[dict], list[dict]]:
    """The rows without adaptive's run 0 of h03, whose last attempt was an infrastructure failure (the task is left
    out, plan §9), and without fixed's run 0 of h06, which crashed (a failed run; no saved state); their attempts.
    Counted so, 11 runs are wrong; the rows as they are hold 10 wrong runs."""
    rs = [r for r in rows(task_set=task_set) if (r["label"], r["task_id"]) not in (("adaptive", "h03"),
                                                                                   ("fixed", "h06"))]
    attempts = [{"label": "adaptive", "system": "adaptive", "task_id": "h03", "run_index": 0, "attempt": 1,
                 "class": "infra"},
                {"label": "fixed", "system": "fixed", "task_id": "h06", "run_index": 0, "attempt": 1,
                 "class": "crash_system", "run_id": "gone"}]
    return rs, attempts


def test_every_number_of_the_talk_counts_the_runs_confirm_counts(tmp_path, capsys):
    # plan §9 for the whole deck (finding: the deck contradicted itself): a task whose run 0 lacks a cell of a system
    # is out of describe and errors as it is out of confirm, and a crashed cell is a failed run in all three
    rs, attempts = _crash_and_gap(heldout_set(tmp_path))
    d = analysed(tmp_path / "heldout-full", rs, attempts=attempts)
    capsys.readouterr()
    assert main([str(d)]) == 0
    printed = capsys.readouterr()
    warned = [line for line in printed.err.splitlines() if "warning" in line]
    # the one warning: the crashed cell's saved state is not here (a failed run without a recall), by counts only
    assert len(warned) == 1 and "1 crashed cell has no stored row in crash_scores.jsonl" in warned[0]
    assert not re.search(r"\bh0\d\b", printed.err) and "warning" not in printed.out
    inp = read_inputs(d, load_rows(d), None, heldout=True)
    acc = inp.conf["secondary"]["accuracy"]
    assert (inp.conf["n_tasks"], inp.conf["n_left_out"]) == (7, 1)
    for lab in ("single", "fixed", "adaptive"):
        o = inp.desc["outcome"][lab]
        assert (o["runs"], o["failed"], o["runs_but_wrong"]) == (acc[lab]["runs"], acc[lab]["failed"],
                                                                 acc[lab]["runs_but_wrong"]) == (
            7, {"single": 1, "fixed": 1, "adaptive": 0}[lab], {"single": 5, "fixed": 2, "adaptive": 2}[lab])
    assert inp.errors["selection"]["crash_without_state"] == 1 and inp.errors["selection"]["dropped_pairs"] == 1
    assert inp.errors["n_wrong"] == 11 and sum(_wrong(r) for r in load_rows(d)) == 10
    assert values(inp)["errors.line"].startswith("11 wrong runs: run failed 1 · ")   # the crash; 10 not analysed
    assert inp.warnings == []


def test_the_slides_warn_when_describe_or_the_error_counts_count_other_runs_than_confirm(full, tmp_path, capsys):
    # the deck must not contradict itself (plan §9); Howie, Dec 4: a disagreement warns, and the sheet is still made
    d = tmp_path / "heldout-full"
    shutil.copytree(full, d)
    desc = json.loads((d / "describe.json").read_text())
    desc["outcome"]["fixed"].update(runs=desc["outcome"]["fixed"]["runs"] + 1, failed=1)
    (d / "describe.json").write_text(json.dumps(desc))
    counted = json.loads((d / "error_counts.json").read_text())
    run0 = counted["counts"]["0"]
    moved = next(iter(run0["single"]))
    run0["single"][moved] -= 1
    run0["fixed"][moved] = run0["fixed"].get(moved, 0) + 1                # the same total, another system
    (d / "error_counts.json").write_text(json.dumps(counted))
    assert main([str(d)]) == 0
    printed = capsys.readouterr()
    assert ("warning: describe.json and confirm_interim.json count other runs of run 0: fixed runs 9 in describe.json, "
            "8 in confirm_interim.json; fixed failed 1 in describe.json, 0 in confirm_interim.json; fixed wrong 3 in "
            "describe.json, 2 in confirm_interim.json") in printed.err
    assert ("warning: error_counts.json and confirm_interim.json count other wrong runs of run 0: single 5 in "
            "error_counts.json, 6 in confirm_interim.json; fixed 3 in error_counts.json, 2 in "
            "confirm_interim.json") in printed.err
    assert "warning: describe.json and confirm_interim.json count other runs" in printed.out     # in the sheet too
    assert not re.search(r"\bh0\d\b", printed.out + printed.err)


# ------------------------------------------------------------------------------------------------------ the deck

def test_every_data_fill_key_of_the_deck_is_known_and_shown_where_keys_says():
    # the deck of Dec 5 takes one folder: no key with a version's prefix; a key with no slide is in the fill sheet only
    used: dict[str, set[str]] = {}
    for slide in (DECK / "slides").glob("*.html"):
        for key in re.findall(r'data-fill="([^"]+)"', slide.read_text()):
            used.setdefault(key, set()).add(slide.stem)
    assert [k for k in used if split_key(k)[0] is not None] == []
    every = {**KEYS, **TREND_KEYS}
    assert set(used) == {k for k, (slides, _) in every.items() if slides}
    assert {k for k, (slides, _) in every.items() if not slides} >= {"table.claims", "errors.systems", "trend.chart"}
    for key, (slides, source) in every.items():
        assert used.get(key, set()) == set(slides), key                   # () for a key on no slide
        assert source.split(":")[0].split(" ")[0] in ("confirm_interim.json", "describe.json", "summary.json",
                                                      "error_counts.json"), key


def test_the_deck_has_no_banned_word_no_old_name_and_no_development_number():
    for slide in (DECK / "slides").glob("*.html"):
        text = slide.read_text()
        assert not BANNED.search(text), slide.name
        assert "recall" not in text.lower(), slide.name                  # plan §14: must-ask answers received
        assert not re.search(r"\bdev (tasks?|runs?|example)\b", text, re.I), slide.name


def test_the_deck_says_nothing_about_earlier_versions_and_keeps_the_limits_clause():
    # Howie, Dec 5: the final systems only; the closing slide's limits line says the tasks guided the final fixes
    for slide in (DECK / "slides").glob("*.html"):
        if "data-flat" in slide.read_text():          # a person's slide from the editor: the SQL study's own revision
            continue
        words = " ".join(re.sub(r"<[^>]+>", " ", slide.read_text()).split())          # the text, notes included
        assert not re.search(r"\b(post[- ]hoc|revisions?|rev\s?\d*|run 0|versions?|frozen|held-?out)\b", words,
                             re.I), slide.name
    assert LIMITS in " ".join((DECK / "slides" / "takeaways.html").read_text().split())


def test_deck_styles_the_charts_and_keeps_text_at_24px_or_more(inp):
    css = (DECK / "deck.css").read_text()
    for cls in ("chart", "chart-col", "chart-cat", "chart-tick", "chart-title", "chart-note",
                "find", "chart-wide", "grid-sys", "grid-n", "grid-of", "grid-cap", "grid-lab", "bar-n", "rq-line"):
        assert re.search(rf"^\.{cls} \{{", css, re.M), cls
    pinned = {c for html in charts(_with(inp, errors=_errors_counted())).values()
              for c in re.findall(r'<(?:p|span) class="([^"]+)"', html)}
    assert pinned == {"grid-sys", "grid-n", "grid-of", "grid-cap", "grid-lab", "bar-n", "chart-title"}
    for cls in pinned:                                   # a label the tool pins has its style in the deck
        assert re.search(rf"^\.{cls} \{{", css, re.M), cls
    assert not re.search(r"\b(text-wrap|word-break|hyphens|text-overflow)\s*:", css)      # dropped by the viewer
    phrase = {c for html in charts(_with(inp, errors=_errors_counted())).values()
              for c in re.findall(r'<span class="([^"]+)"', html)}
    for slide in (DECK / "slides").glob("*.html"):
        phrase |= set(re.findall(r'<span class="([^"]+)"', slide.read_text())) - {"ph"}
    for cls in phrase:                       # a phrase inside a line: a size, face or padding would be dropped there
        rule = re.search(rf"^\.{cls} \{{([^}}]*)\}}", css, re.M)
        assert rule and not re.search(r"font-size|font-family|padding|background", rule.group(1)), cls
    sizes = [int(x) for x in re.findall(r"font-size: *(\d+)px", css)]
    for slide in (DECK / "slides").glob("*.html"):
        sizes += [int(x) for x in re.findall(r"font-size: *(\d+)px", slide.read_text())]
    assert sizes and min(sizes) >= 24


def test_deck_order_matches_the_slide_files_and_holds_no_backup():
    deck = json.loads((DECK / "deck.json").read_text())
    files = {p.stem for p in (DECK / "slides").glob("*.html")}
    assert tuple(deck["order"]) == ORDER and set(ORDER) == files and deck["cover"] == "cover"
    assert "backup" not in json.dumps(deck.get("sections") or {}).lower()            # no backup section
    for sid in deck["order"]:
        html = (DECK / "slides" / f"{sid}.html").read_text()
        assert html.count("<section") == 1 and f'<section id="{sid}"' in html
        assert "data-flat" in html or re.search(r"</aside>\s*</section>\s*$", html), \
            f"{sid}: speaker notes must be the last child"
        assert not re.search(r"\bbackup\b", html, re.I), sid


def test_each_result_slide_of_the_deck_holds_one_sentence_one_chart_and_one_line():
    # Howie, Dec 6: the result slides say less, so that the main line is clear (analysis plan §16, Dec 6)
    for sid, chart in (("correctness", "chart.correctness"), ("questions-cost", "chart.questions-cost"),
                       ("auditor", "chart.errors")):
        text = (DECK / "slides" / f"{sid}.html").read_text()
        body = text[:text.index("<aside>")]
        assert body.count('<h3 class="find">') == 1 and body.count("<svg") == 1, sid
        assert f'<div class="chart-col chart-wide" data-fill="{chart}">' in body, sid
        lines = 0 if sid == "correctness" else 1       # Howie, Dec 7: no line under the task grid
        assert "<table" not in body and body.count('<p class="text">') == lines, sid
        assert not re.search(r"\d+(?:\.\d+)?–\d+(?:\.\d+)?%|p = 0\.\d|95% interval|split \d", body), sid   # sheet only
    closing = (DECK / "slides" / "takeaways.html").read_text()
    body = " ".join(closing[:closing.index("<aside>")].split())
    assert ('<p class="rq-line">Does involving relevant specialty agents help us answer clinical research questions '
            'more accurately and efficiently?</p>') in body
    assert body.count('<h3 class="find">') == 1 and body.count('<div class="take-row">') == 2   # H2, H3
    # Howie, Dec 7: only what is needed: the answer, two rows and one short limits line, no next step
    assert "<b>Limits:</b>" in body and "; " + LIMITS + ".</p>" in body and "<b>Next:</b>" not in body
    assert body.count('<p class="text">') == 1


def test_the_notes_of_every_slide_fit_the_slides_limit():
    for slide in (DECK / "slides").glob("*.html"):
        for notes in re.findall(r"<aside[^>]*>(.*?)</aside>", slide.read_text(), re.S):
            assert len(notes) <= 4000, slide.name               # Slides keeps at most 4,000 characters of notes


def test_values_cover_every_value_key(inp):
    v = values(inp)
    tables = {k for k in KEYS if k.startswith(("table.", "chart."))}
    assert set(v) == set(KEYS) - tables
    assert all(isinstance(x, str) and x for x in v.values())
    with pytest.raises(SlidesError):
        read_inputs(inp.folder, [], None, heldout=True)                  # describe counts 24 rows, not 0





@pytest.mark.skipif(not (REPO_ROOT / "docs" / "slides_outline.md").exists(),
                    reason="the slide plan is a working file, not part of the repository")
def test_the_outline_gives_every_key_its_slides_and_source_and_the_command():
    outline = (REPO_ROOT / "docs" / "slides_outline.md").read_text()
    for key, (slides, source) in {**KEYS, **TREND_KEYS}.items():
        assert f"| `{key}` | {', '.join(slides) or SHEET_ONLY} | {source} |" in outline, key
    for sid, what, rule in BY_HAND:
        assert f"| {what} | {sid} | {rule} |" in outline, what
    assert ("python -m clinforma.eval.slides results/eval/heldout-rev6a-full --seconds-from "
            "results/eval/heldout-rev3-full --into docs/slides/project/slides") in outline
    assert "heldout-rev4-full" not in outline                              # the folder before the last revision
    for sid in ORDER:                                                      # every slide has its place in the order
        assert f"`{sid}`" in outline, sid
    assert LIMITS in " ".join(outline.split())
    assert "clarification recall" not in outline.lower()
