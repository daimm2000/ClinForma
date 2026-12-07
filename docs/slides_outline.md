# Slides outline: ClinForma (Dec 7)

The deck is in `docs/slides/project/`: `deck.json`, `deck.css` and one HTML file per slide in `slides/`, with the
speaker notes in each slide's `<aside>`. It is published as a claude.ai Slides artifact that Howie presents from and
a teammate co-edits, and it exports to PPTX or PDF; the link is in `docs/PROGRESS.md`. This file is the plan: what
the deck shows, the order and timing, and where each value comes from. The wording lives in the slide files.

## What the deck is

Fourteen light slides: nine of ours on the final systems (single agent, fixed workflow, adaptive graph) and, after
the research question, the teammate's five on a small SQL study, written in the slide editor and kept here as the
live deck holds them. Ours report the 15 evaluation tasks, one run per system and task, every run scored on full
MIMIC-IV 3.1 and on the hidden boundary patients. Every number on them is marked `data-fill="KEY"` and written by
the fill tool from one folder, `results/eval/heldout-rev6a-full`, as aggregates over the 15 tasks; nothing names a task. The deck shows no
other folder and nothing about earlier versions of the systems (Howie's decision, Dec 5): no first run, no
revisions, no trend, no backup slides. The closing slide's limits line keeps the clause "the tasks also guided our
final fixes, so fresh tasks are needed to confirm these results"; nothing else on the slides is about process.

**The result slides say less (Howie, Dec 6).** Each of the three result slides holds one sentence at 38 px, one
chart across the slide with its values written at the marks, and one line under it:

| Slide | Sentence | Chart | Line under it |
|---|---|---|---|
| `correctness` | `find.correct` | the task grid: a column per task, a row per system, a filled circle where the system got the task right, the columns grouped by who got them right | `find.gap` |
| `questions-cost` | `find.questions` | must-ask answers received beside median tokens per run, with what a must-ask answer is and the list price under them | `find.asked`, and the cap |
| `auditor` | `find.errors` | the wrong runs by cause, one ring per wrong run | `find.auditor`, `find.fullonly` |

The closing slide answers the research question in one sentence (`find.answer`), then three rows: what the
questions bought (`find.asking`) and what the adaptive graph's routing did (`find.adaptive`); the auditor's result
is slide 13's (Howie, Dec 6: not on the closing slide); then the limits and the next step. Each sentence is worded by the tool from the numbers: it says
"every task", "more", "fewer" or "none" only when the counts say so, and gives the plain counts otherwise.

What left the slides and where it is now:

| Left the slides | Where it is |
|---|---|
| The accuracy table with its 95% intervals; P and fixed against single with interval and split | fill sheet (`table.correctness`, `say.P`, `cmp.fixed`); closing notes, "Significant?" and "Intervals?" |
| The questions-and-cost table; H2 and H3 with intervals, splits and p-values; the questions under an unmatched key | fill sheet (`table.questions-cost`, `say.H2`, `say.H3`); closing notes, "Do they just ask more?" and "The 20-point margin of H3?" |
| Time and dollars of one adaptive run | the price of a run is under the tokens panel; the time is in the fill sheet (`use.seconds`) and the closing notes, "Time?" |
| Runs before and after the audit; H1; the table of error categories | fill sheet (`h1.*`, `gate.*`, `say.H1`, `table.errors`); closing notes, "Why did the auditor repair nothing?" |
| The closing slide's four claim rows with their tests | the limits line ("none of our four hypotheses is statistically confirmed", `find.confirmed`); fill sheet (`table.claims`) |
| The view without the three tasks no run ever got right | closing notes, "The four tasks nobody got?"; `unsolved.md` in the folder |

The report takes the full statistics from the fill sheet; the talk does not show them (analysis plan §16, Dec 6).

On the folder, after `fullscore apply` (which also writes `summary.json`):

```
python -m clinforma.eval.confirm results/eval/heldout-rev6a-full --interim   # confirm_interim.json: the four claims
python -m clinforma.eval.describe results/eval/heldout-rev6a-full            # describe.json: gate, questions, cost
python -m clinforma.eval.errors results/eval/heldout-rev6a-full              # error_counts.json: the categories
python -m clinforma.eval.slides results/eval/heldout-rev6a-full --seconds-from results/eval/heldout-rev3-full
python -m clinforma.eval.slides results/eval/heldout-rev6a-full --seconds-from results/eval/heldout-rev3-full --into docs/slides/project/slides
```

The adaptive runs of `heldout-rev6a-full` replay from the response cache the model calls that the runs of
`heldout-rev3-full` made, and the runs that the last change touched also made calls of their own, so their own wall
times are not measurements. `--seconds-from` gives each replayed adaptive run the measured time of the same task's
run there, plus its own where it made calls of its own, and the fill sheet then gives the median as an upper bound
("at most"). The fill sheet's note says so.

The fill sheet prints every value with its source. `--into` writes every sentence and chart into the slides, so a
re-run replaces them and changes nothing else; nothing is filled by hand. Then publish the changed files (see
"Editing the deck"). `slides` refuses inputs made from other rows than the folder's, a held-out folder not scored on
the full data, and, for `--into`, a folder that is not held-out; it warns, and still writes, when `describe.json` or
`error_counts.json` disagree with `confirm_interim.json`, and when `error_counts.json` is missing (the auditor
slide's first sentence, its chart and `find.fullonly` then stay marked placeholders). Every warning is on stderr and
in the fill sheet. `--demo-preview` and `--allow-dev` put a red line at the top of every slide they write: never
present a slide with that line. (`--version`, the trend keys and the tables stay in the tool, tested, and unused by
this deck.)

## Order and timing (Mon Dec 7, 3:00–3:15 pm, Chen Wang's session)

15 minutes for talk and demo together. Our nine slides are 721 spoken words, about 5:30 at 130 words a minute; the
table gives them 6:05 with pauses. That leaves 3:00 for the SQL study, 4:00 for the demo block (3:30 live plus
switching) and 1:55 for questions.

| Clock | Slide or segment | Time |
|---|---|---|
| 3:00:00 | 1 `cover` | 0:15 |
| 3:00:15 | 2 `patients`, Motivating Example: one request, patients A and B, a guess still runs | 0:40 |
| 3:00:55 | 3 `question`, Research Question and Hypotheses; hand-off to the SQL study | 0:40 |
| 3:01:35 | 4–8 the SQL study (`f01cdc5b` Build Intuition, `49059c5a` Model Settings, `7471a5e6` How the Agents Collaborate, `be184f37` Evidence-Grounded Review and Revision, `c514aa1b` Evaluation on 40 SCARE Tasks) | 3:00 |
| 3:04:35 | 9 `architecture`, System Overview: the diagram; hand-off to the demo | 0:50 |
| 3:05:25 | switch to the app, press **Run** | 0:15 |
| 3:05:40 | live demo, heart-failure 30-day readmission, adaptive (`docs/demo_runbook.md`) | 3:30 |
| 3:09:10 | back to the slides, by **3:09:25** at the latest | 0:15 |
| 3:09:25 | 10 `evaluation`, Evaluation Setup: the three systems, the shared caps, what a run is scored on | 0:40 |
| 3:10:05 | 11 `correctness`, Task Correctness: the task grid | 0:45 |
| 3:10:50 | 12 `questions-cost`, Clarifying Questions and Cost: answers received, tokens, price | 0:45 |
| 3:11:35 | 13 `auditor`, Error Analysis and the Auditor: the wrong runs by cause, what the auditor did | 0:40 |
| 3:12:15 | 14 `takeaways`, Conclusions: the answer, three rows, limits, next | 0:50 |
| 3:13:05 | questions, with slide 14 on screen (its notes hold the prepared answers) | 1:55 |

## Cut rules

- Overruns come out of the questions, never out of the demo.
- If the SQL study ends after 3:04:45, skip the third and fourth sentences of slide 9's notes (the checklist and
  the rule for a question): the demo shows both.
- If slide 10 starts after 3:10:00, on slides 11–13 read the sentence at the top and one line on the chart, and
  keep slide 14 whole.

## Where each value comes from

Every key is filled from `results/eval/heldout-rev6a-full` (the time of a run from the runs it replays, above). "Slides" lists where a key is
shown; "(fill sheet only)" marks a key no slide shows, kept in the fill sheet for the report and for questions.
`python -m clinforma.eval.slides` defines this table (`KEYS`, `TREND_KEYS`), and a test checks that this file gives
every row.

| Key | Slides | Source |
|---|---|---|
| `tasks.total` | evaluation, takeaways | confirm_interim.json: n_tasks + n_left_out |
| `tasks.count` | (fill sheet only) | confirm_interim.json: n_tasks |
| `tasks.counting` | (fill sheet only) | confirm_interim.json: n_tasks, n_left_out |
| `find.correct` | correctness | confirm_interim.json: secondary.differences, the splits of fixed and of adaptive against single; secondary.accuracy, correct |
| `find.gap` | correctness | confirm_interim.json: n_tasks; secondary.accuracy, correct of adaptive and single; hypotheses.P.k (fewer than 6 tasks differ: no test, plan §5) |
| `find.questions` | questions-cost | confirm_interim.json: secondary, the must-ask answers received (key-matched), mean, and the tokens, median, per system; describe.json: cost, tokens mean ("fewer tokens" is said plainly when median and mean agree) |
| `find.asked` | questions-cost | describe.json: clarification, questions per system, over the tasks of confirm_interim.json (n_tasks) |
| `find.errors` | auditor | error_counts.json: the wrong runs of run 0 per system, and those without a must-ask answer (with those that asked under an unmatched key) |
| `find.fullonly` | auditor | error_counts.json: the wrong runs of fixed and adaptive, and those that differ only on the full data; describe.json: gate, wrong_final (the runs that find.auditor, the sentence before it, names) |
| `find.auditor` | auditor | describe.json: gate of fixed and adaptive: repaired of the runs wrong before, regressed of right_before, wrong_final_passed of wrong_final |
| `find.left` | (fill sheet only) | describe.json: gate of fixed and adaptive, as find.auditor; error_counts.json: the wrong runs of fixed and adaptive, and those that differ only on the full data ("most" when more than half) |
| `find.answer` | takeaways | confirm_interim.json: n_tasks; secondary.accuracy, correct; secondary.tokens, median; describe.json: cost, tokens mean |
| `find.asking` | takeaways | confirm_interim.json: secondary, the must-ask answers received (key-matched), mean per system, in tenths |
| `find.adaptive` | takeaways | describe.json: cost, specialists_per_task of adaptive (min, max) and of fixed, and tokens mean; confirm_interim.json: secondary.tokens, median |
| `find.confirmed` | takeaways | confirm_interim.json: hypotheses, the verdict of P, H1, H2 and H3 |
| `patterns.line` | (fill sheet only) | confirm_interim.json: the runs of run 0 it counts (scores.jsonl), per task which systems are correct; counts of tasks only |
| `say.P` | (fill sheet only) | confirm_interim.json: hypotheses.P |
| `say.H1` | (fill sheet only) | confirm_interim.json: hypotheses.H1 |
| `say.H2` | (fill sheet only) | confirm_interim.json: hypotheses.H2, and unmatched_questions per system |
| `say.H3` | (fill sheet only) | confirm_interim.json: hypotheses.H3 |
| `counts.correct` | (fill sheet only) | confirm_interim.json: secondary.accuracy, correct and n_tasks |
| `cmp.fixed` | (fill sheet only) | confirm_interim.json: secondary.differences, fixed vs single |
| `p.short` | (fill sheet only) | confirm_interim.json: hypotheses.P |
| `h2.short` | (fill sheet only) | confirm_interim.json: hypotheses.H2.comparisons |
| `h3.short` | (fill sheet only) | confirm_interim.json: hypotheses.H3 |
| `h1.runs` | (fill sheet only) | confirm_interim.json: hypotheses.H1.n_runs |
| `h1.before.correct` | (fill sheet only) | confirm_interim.json: hypotheses.H1.before |
| `h1.before.rbw` | (fill sheet only) | confirm_interim.json: hypotheses.H1.before |
| `h1.before.failed` | (fill sheet only) | confirm_interim.json: hypotheses.H1.before |
| `h1.after.correct` | (fill sheet only) | confirm_interim.json: hypotheses.H1.after |
| `h1.after.rbw` | (fill sheet only) | confirm_interim.json: hypotheses.H1.after |
| `h1.after.failed` | (fill sheet only) | confirm_interim.json: hypotheses.H1.after |
| `gate.repaired` | (fill sheet only) | describe.json: gate of fixed and adaptive, repaired of the runs wrong before |
| `gate.regressed` | (fill sheet only) | describe.json: gate of fixed and adaptive, regressed of the runs correct before |
| `gate.passed` | (fill sheet only) | describe.json: gate of fixed and adaptive, wrong_final_passed of wrong_final |
| `errors.line` | (fill sheet only) | error_counts.json: the wrong runs of run 0 per category, three systems |
| `errors.systems` | (fill sheet only) | error_counts.json: the wrong runs of run 0 per system and category |
| `ma.runs` | (fill sheet only) | confirm_interim.json: secondary.accuracy of fixed and adaptive, runs |
| `ma.correct` | (fill sheet only) | confirm_interim.json: secondary.accuracy of fixed and adaptive, correct |
| `ma.wrong` | (fill sheet only) | confirm_interim.json: secondary.accuracy of fixed and adaptive, runs but wrong and failed |
| `acc.adaptive` | (fill sheet only) | confirm_interim.json: secondary.accuracy, adaptive mean |
| `acc.adaptive.interval` | (fill sheet only) | confirm_interim.json: secondary.accuracy, adaptive low and high |
| `use.tokens` | (fill sheet only) | confirm_interim.json: secondary.tokens, adaptive median |
| `use.usd` | (fill sheet only) | describe.json: cost, adaptive usd_list mean |
| `use.seconds` | (fill sheet only) | summary.json: adaptive seconds_p50 (first attempts; a run replayed from the cache takes the time of the run it replays, --seconds-from; one that also made calls of its own, at most that time plus its own) |
| `table.claims` | (fill sheet only) | confirm_interim.json: hypotheses, and unmatched_questions per system (H2) |
| `table.correctness` | (fill sheet only) | confirm_interim.json: secondary.accuracy |
| `table.questions-cost` | (fill sheet only) | confirm_interim.json: secondary.recall and secondary.tokens; describe.json: clarification (unmatched, questions) and cost (usd_list) |
| `table.errors` | (fill sheet only) | error_counts.json: the wrong runs of run 0 per category and system, with the totals |
| `chart.correctness` | correctness | confirm_interim.json: secondary.accuracy, correct, drawn task by task from the runs of run 0 it counts (scores.jsonl): which systems are correct on each task, in the order of the patterns, never of the tasks |
| `chart.questions-cost` | questions-cost | confirm_interim.json: secondary.recall, mean and n_tasks (with n_tasks of the batch, the line under the answers), and secondary.tokens, median; describe.json: cost, usd_list mean (the line under the tokens) |
| `chart.errors` | auditor | error_counts.json: the wrong runs of run 0 per system: without a must-ask answer, differing only on the full data, any other category |
| `trend.chart` | (fill sheet only) | confirm_interim.json of the folder and of every --version, in order: secondary.accuracy, correct and n_tasks |
| `trend.questions` | (fill sheet only) | confirm_interim.json of the folder and of the last --version: secondary.recall and secondary.tokens, median |

`confirm_interim.json` decides every estimate, interval, split, test and verdict (analysis plan §2); `slides`
only words and draws them. `describe.json` gives the auditor as a gate, the questions, the specialists called, the
mean tokens and the dollars. `summary.json` is read only for the time of first attempts (the times in
`describe.json` include reruns). `error_counts.json` gives the error categories as counts per system and category,
naming no task and no run (a held-out folder holds no per-run analysis). The errors chart and `find.errors` count a
run that asked under an unmatched key as missing a must-ask answer, as `table.errors` does. The task grid orders its
columns by which systems got a task right, never by task. Nothing is filled by hand: the talk shows no case from the
evaluation tasks (the live demo is its case).

## Before the slot

- After the teammate's last edit: export the deck to PDF and keep it on the laptop (the deck is online; the replay
  runs offline).
- Done Dec 5: a fresh run of the final code, saved as `demo/replays/hf_adaptive_final` (correct, 4 questions, the
  audit passed in round 1; its answers are the development task's, not the live script's), and preflight 9/9 on
  it. Dec 6: record the labelled video of one live run in the app, answering by the script.
- Two timed rehearsals: about 6:00 for our nine slides, 3:00 for the SQL study, 3:30 live.
- In the demo, never say that a passed audit means the config is right: on the evaluation tasks every wrong
  multi-agent config passed every test patient (slide 13).
- No batch runs on Dec 7 before 3:15 pm (they share the Claude subscription with the live demo).
- 2:30 pm: `python scripts/preflight.py`; 2:35 pm: one fresh check run of the heart-failure request with
  "Reuse cached LLM replies" unticked, then reload the tab.
- Slides in Present mode in one window; the live app (port 8501) and the replay (8502) in another.
- Check the architecture slide once in the real viewer. The local preview does not draw the connector arrows.

## Editing the deck

The live deck is co-edited, and a save in the slide editor makes a new live version at once. Before any publish,
list the live files, read back each one whose sha256 differs from the repo's, and take those edits into the repo.
Then publish only the files you changed with the claude-artifacts `publish_files` tool: `as` is the same path under
`project/`, the mode is `patch`, and `base_version` is the live version just read. A refused publish (the deck
changed meanwhile) publishes nothing: read again and resend. Ask the editor to reload the page after a save.

The fill tool rewrites only the marked slots: a value `<span data-fill="KEY">placeholder</span>` and a chart
`<div class="chart-col chart-wide" data-fill="KEY">`, `<div class="chart"></div>` and `</div>` on three lines (a
table `<table class="tbl" data-fill="KEY" style="table-layout:fixed"></table>` is still filled where a slide holds
one). The three charts are drawn across the slide's content width, 1664 px, with their labels at 24 px or more;
`deck.css` styles the classes they pin. After moving or adding a slot, run the `--into` command again.
