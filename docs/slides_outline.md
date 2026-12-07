# Slides outline: ClinForma (Dec 7)

The deck is in `docs/slides/project/`: `deck.json`, `deck.css` and one HTML file per slide in `slides/`, with the
speaker notes in each slide's `<aside>`. It is published as a private claude.ai Slides artifact that Howie
presents from, and it exports to PPTX or PDF; the link is in `docs/PROGRESS.md`. This file is the plan: what the
deck shows, the order and timing, and where each value comes from. The wording lives in the slide files.

## What the deck is

Nine light slides on the final systems (single agent, fixed workflow, adaptive graph) on the 15 evaluation
tasks, one run per system and task, every run scored on full MIMIC-IV 3.1 and on the hidden boundary patients.
Every number on the slides is marked `data-fill="KEY"` and written by the fill tool from one folder,
`results/eval/heldout-rev4-full`, as aggregates over the 15 tasks; nothing names a task. The deck shows no other
folder and nothing about earlier versions of the systems (Howie's decision, Dec 5): no first run, no revisions,
no trend, no backup slides. The closing slide's limits line keeps the clause "the tasks also guided our final
fixes, so fresh tasks are needed to confirm these results"; nothing else on the slides is about process.

On the folder, after `fullscore apply` (which also writes `summary.json`):

```
python -m clinforma.eval.confirm results/eval/heldout-rev4-full --interim   # confirm_interim.json: the four claims
python -m clinforma.eval.describe results/eval/heldout-rev4-full            # describe.json: gate, questions, cost
python -m clinforma.eval.errors results/eval/heldout-rev4-full              # error_counts.json: the categories
python -m clinforma.eval.slides results/eval/heldout-rev4-full --seconds-from results/eval/heldout-rev3-full
python -m clinforma.eval.slides results/eval/heldout-rev4-full --seconds-from results/eval/heldout-rev3-full --into docs/slides/project/slides
```

The runs of `heldout-rev4-full` replay from the response cache the model calls that the runs of
`heldout-rev3-full` made (the final adaptive graph differs only in a step after the audit, Dec 6), so their own
wall times are not measurements. `--seconds-from` gives each replayed adaptive run the measured time of the same
task's run there; the one run that makes a call fewer takes at most that long. The fill sheet's note says so.

The fill sheet prints every value with its source. `--into` writes every value, table and chart into the
slides, so a re-run replaces them and changes nothing else; nothing is filled by hand. Then publish the changed
files. `slides` refuses inputs made from other rows than the folder's, a held-out folder not scored on the full
data, and, for `--into`, a folder that is not held-out; it warns, and still writes, when `describe.json` or
`error_counts.json` disagree with `confirm_interim.json`, and when `error_counts.json` is missing (the error
table then stays a marked placeholder). Every warning is on stderr and in the fill sheet. `--demo-preview` and
`--allow-dev` put a red line at the top of every slide they write: never present a slide with that line.
(`--version` and the trend keys stay in the tool, tested, and unused by this deck.)

## Order and timing (Mon Dec 7, 3:00–3:15 pm, Chen Wang's session)

15 minutes for talk and demo together: 8:30 of talk on 9 slides, a 4-minute demo block after slide 4 (3:30 live
plus switching), 2 minutes of questions, 0:30 spare.

| Clock | Slide or segment | Time |
|---|---|---|
| 3:00:00 | 1 `cover` | 0:15 |
| 3:00:15 | 2 `patients`, Motivating Example: the request, the open decisions, patients A and B, the four terms | 1:10 |
| 3:01:25 | 3 `question`, Research Question and Hypotheses: related work, the question, P and H1–H3, users and scope | 1:05 |
| 3:02:30 | 4 `architecture`, System Overview: the diagram; hand-off to the demo | 1:15 |
| 3:03:45 | switch to the app, press **Run** | 0:15 |
| 3:04:00 | live demo, heart-failure 30-day readmission, adaptive (`docs/demo_runbook.md`) | 3:30 |
| 3:07:30 | back to the slides, by **3:07:45** at the latest | 0:15 |
| 3:07:45 | 5 `evaluation`, Evaluation Setup: the three systems, the shared budget, the tasks, the primary metric | 1:00 |
| 3:08:45 | 6 `correctness`, Task Correctness: chart and table, P, fixed against single | 0:55 |
| 3:09:40 | 7 `questions-cost`, Clarifying Questions and Cost: chart and table, H2, H3, time and dollars per run | 0:55 |
| 3:10:35 | 8 `auditor`, Auditor and Error Analysis: before and after the audit, H1, why the wrong runs are wrong | 0:55 |
| 3:11:30 | 9 `takeaways`, Conclusions: the four rows, limits, next steps, AI use, thanks | 1:00 |
| 3:12:30 | questions, with slide 9 on screen | 2:00 |
| 3:14:30 | spare | 0:30 |

## Cut rules

- Overruns come out of the questions, never out of the demo.
- If slide 5 starts after 3:08:30, read only the claim lines of slides 5–8 and keep slide 9 whole.

## Where each value comes from

Every key is filled from `results/eval/heldout-rev4-full` (the time of a run from the runs it replays, above). "Slides" lists where a key is shown; "(fill sheet
only)" marks a key no slide shows, kept in the fill sheet for the report. `python -m clinforma.eval.slides`
defines this table (`KEYS`, `TREND_KEYS`), and a test checks that this file gives every row.

| Key | Slides | Source |
|---|---|---|
| `tasks.total` | evaluation, takeaways | confirm_interim.json: n_tasks + n_left_out |
| `tasks.count` | (fill sheet only) | confirm_interim.json: n_tasks |
| `tasks.counting` | (fill sheet only) | confirm_interim.json: n_tasks, n_left_out |
| `say.P` | correctness | confirm_interim.json: hypotheses.P |
| `say.H1` | auditor | confirm_interim.json: hypotheses.H1 |
| `say.H2` | questions-cost | confirm_interim.json: hypotheses.H2, and unmatched_questions per system |
| `say.H3` | questions-cost | confirm_interim.json: hypotheses.H3 |
| `counts.correct` | takeaways | confirm_interim.json: secondary.accuracy, correct and n_tasks |
| `cmp.fixed` | correctness | confirm_interim.json: secondary.differences, fixed vs single |
| `p.short` | takeaways | confirm_interim.json: hypotheses.P |
| `h2.short` | takeaways | confirm_interim.json: hypotheses.H2.comparisons |
| `h3.short` | takeaways | confirm_interim.json: hypotheses.H3 |
| `h1.runs` | auditor | confirm_interim.json: hypotheses.H1.n_runs |
| `h1.before.correct` | auditor | confirm_interim.json: hypotheses.H1.before |
| `h1.before.rbw` | auditor | confirm_interim.json: hypotheses.H1.before |
| `h1.before.failed` | auditor | confirm_interim.json: hypotheses.H1.before |
| `h1.after.correct` | auditor | confirm_interim.json: hypotheses.H1.after |
| `h1.after.rbw` | auditor | confirm_interim.json: hypotheses.H1.after |
| `h1.after.failed` | auditor | confirm_interim.json: hypotheses.H1.after |
| `gate.repaired` | auditor, takeaways | describe.json: gate of fixed and adaptive, repaired of the runs wrong before |
| `gate.regressed` | auditor | describe.json: gate of fixed and adaptive, regressed of the runs correct before |
| `gate.passed` | auditor, takeaways | describe.json: gate of fixed and adaptive, wrong_final_passed of wrong_final |
| `errors.line` | (fill sheet only) | error_counts.json: the wrong runs of run 0 per category, three systems |
| `errors.systems` | (fill sheet only) | error_counts.json: the wrong runs of run 0 per system and category |
| `ma.runs` | (fill sheet only) | confirm_interim.json: secondary.accuracy of fixed and adaptive, runs |
| `ma.correct` | (fill sheet only) | confirm_interim.json: secondary.accuracy of fixed and adaptive, correct |
| `ma.wrong` | (fill sheet only) | confirm_interim.json: secondary.accuracy of fixed and adaptive, runs but wrong and failed |
| `acc.adaptive` | (fill sheet only) | confirm_interim.json: secondary.accuracy, adaptive mean |
| `acc.adaptive.interval` | (fill sheet only) | confirm_interim.json: secondary.accuracy, adaptive low and high |
| `use.tokens` | (fill sheet only) | confirm_interim.json: secondary.tokens, adaptive median |
| `use.usd` | questions-cost | describe.json: cost, adaptive usd_list mean |
| `use.seconds` | questions-cost | summary.json: adaptive seconds_p50 (first attempts; a run replayed from the cache takes the time of the run it replays, --seconds-from; one that also made calls of its own, at most that time plus its own) |
| `table.claims` | (fill sheet only) | confirm_interim.json: hypotheses, and unmatched_questions per system (H2) |
| `table.correctness` | correctness | confirm_interim.json: secondary.accuracy |
| `chart.correctness` | correctness | confirm_interim.json: secondary.accuracy, mean, low and high |
| `chart.questions-cost` | questions-cost | confirm_interim.json: secondary.recall and secondary.tokens |
| `table.questions-cost` | questions-cost | confirm_interim.json: secondary.recall and secondary.tokens; describe.json: clarification (unmatched, questions) and cost (usd_list) |
| `table.errors` | auditor | error_counts.json: the wrong runs of run 0 per category and system, with the totals |
| `trend.chart` | (fill sheet only) | confirm_interim.json of the folder and of every --version, in order: secondary.accuracy, correct and n_tasks |
| `trend.questions` | (fill sheet only) | confirm_interim.json of the folder and of the last --version: secondary.recall and secondary.tokens, median |

`confirm_interim.json` decides every estimate, interval, split, test and verdict (analysis plan §2); `slides`
only words and draws them. `describe.json` gives the auditor as a gate, the questions and the dollars.
`summary.json` is read only for the time of first attempts (the times in `describe.json` include reruns).
`error_counts.json` gives the error categories as counts per system and category, naming no task and no run (a
held-out folder holds no per-run analysis). `table.errors` counts a run that asked under an unmatched key under
"No must-ask answer received", orders the categories by their three-system total (a tie in a fixed order) and
ends with "All wrong runs". Nothing is filled by hand: the talk shows no case from the evaluation tasks (the live
demo is its case).

## Before the slot

- Dec 6: export the final deck to PDF and keep it on the laptop (the deck is online; the replay runs offline).
- Done Dec 5: a fresh run of the final code, saved as `demo/replays/hf_adaptive_final` (correct, 4 questions, the
  audit passed in round 1; its answers are the development task's, not the live script's), and preflight 9/9 on
  it. Dec 6: record the labelled video of one live run in the app, answering by the script.
- Two timed rehearsals: 8:30 of talk, 3:30 live.
- No batch runs on Dec 7 before 3:15 pm (they share the Claude subscription with the live demo).
- 2:30 pm: `python scripts/preflight.py`; 2:35 pm: one fresh check run of the heart-failure request with
  "Reuse cached LLM replies" unticked, then reload the tab.
- Slides in Present mode in one window; the live app (port 8501) and the replay (8502) in another.
- Check the architecture slide once in the real viewer. The local preview does not draw the connector arrows.

## Editing the deck

Edit the files in `docs/slides/project/`, then publish them to the artifact with the claude-artifacts
`publish_files` tool: set `as` to the same path under `project/` and use mode `patch`. If anyone edited the deck
in the browser, read those files back first so their edits are kept.

The fill tool rewrites only the marked slots: a value `<span data-fill="KEY">placeholder</span>`, a table
`<table class="tbl" data-fill="KEY" style="table-layout:fixed"></table>`, and a chart
`<div class="res-chart chart-col" data-fill="KEY">`, `<div class="chart"></div>` and `</div>` on three lines.
The charts are drawn for the 856-px chart column of a `.res` row and the tables' widths are set for its 760-px
side column, at 24 px; keep those widths. After moving or adding a slot, run the `--into` command again.
