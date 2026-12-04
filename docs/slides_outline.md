# Slides outline: ClinForma (Dec 7)

The deck is in `docs/slides/project/`: one HTML file per slide, with the speaker notes in each slide's
`<aside>`. It is published as a private claude.ai Slides artifact that Howie presents from, and it exports
to PPTX or PDF; the link is in `docs/PROGRESS.md`. This file is the plan: the order, the timing, what each
slide must show, and where each value comes from. The wording lives in the slide files.

Placeholders are in square brackets, such as `[N]`. On the slides they are plum; they also appear in the
speaker notes. Every placeholder that holds a number is marked `data-fill="KEY"`, and its value comes from
the held-out batch scored on full MIMIC-IV, after `fullscore apply` wrote it (run 0 only: export with
`--runs 1`). On that folder:

```
python -m clinforma.eval.confirm results/eval/heldout-full --interim    # confirm_interim.json: the four claims
python -m clinforma.eval.describe results/eval/heldout-full             # describe.json: gate, questions, cost
python -m clinforma.eval.errors results/eval/heldout-full               # error_counts.json: the categories
python -m clinforma.eval.slides results/eval/heldout-full               # the fill sheet
python -m clinforma.eval.slides results/eval/heldout-full --into docs/slides/project/slides
```

`apply` also writes `summary.json`; if it is older than the rows, `python experiments/evaluate.py --table
results/eval/heldout-full` writes it again. The fill sheet gives every value with its source. `--into` writes
every value, both tables and both native charts into the slides, so a re-run replaces them. Only the case
placeholders are filled by hand (the last table below). Then publish the changed files.

`slides` refuses a folder whose inputs were made from other rows (it redoes confirm's interim analysis of the
present rows and compares the counts, splits and estimates it shows), and a held-out folder not scored on the full
data. A folder with rows of a later run index is read as run 0 alone, with a note: the slides make the tables of
`describe.json` and `summary.json` from run 0 themselves. They warn, and are still made (Howie, Dec 4), when
`error_counts.json` is missing, when `describe.json` was made before describe counted confirm's cells (rerun
`python -m clinforma.eval.describe` on the folder), when its gate counts a fixed or adaptive run that ended in a
system failure by its config rather than as failed (analysis plan §9), and when `describe.json` or
`error_counts.json` counts other runs, failed runs or wrong runs than `confirm_interim.json`. Every warning is on
stderr and in the fill sheet. `--demo-preview` lets a folder not scored on the full data through as a
preview, and `--allow-dev` writes a development batch into a copy of the deck (a batch is held-out only when its
folder name, the task set of every row and `fullscore.json` all say so); both put a red line at the top of every
slide they write. Never present a slide with that line. Development numbers never go on the slides,
because the prompts were tuned on the development tasks (analysis plan §15).

## Timing (Mon Dec 7, 3:00–3:15 pm, Chen Wang's session)

15 minutes for talk and demo together: about 8:30 of talk on 9 slides, a 4-minute demo block after slide 4
(3:30 live plus switching), 2 minutes of questions, 0:30 spare.

| Clock | Slide or segment | Time |
|---|---|---|
| 3:00:00 | 1 `cover` | 0:15 |
| 3:00:15 | 2 `patients`: the request, the open decisions, patients A and B, the four terms | 1:10 |
| 3:01:25 | 3 `question`: what current tools leave out, the research question, the four claims, users and scope | 1:10 |
| 3:02:35 | 4 `architecture`: the diagram, the three design reasons, the hand-off to the demo | 1:15 |
| 3:03:50 | switch to the app window, check the sidebar, press **Run** | 0:15 |
| 3:04:05 | live demo, heart-failure 30-day readmission, adaptive (`docs/demo_runbook.md`) | 3:30 |
| 3:07:35 | switch back to the slides; be back on them by **3:07:50** whatever state the run is in | 0:15 |
| 3:07:50 | 5 `evaluation`: the three systems and the shared budget, tasks, scoring on full MIMIC-IV, tests | 1:00 |
| 3:08:50 | 6 `correctness`: the four claims on run 0, accuracy per system | 0:55 |
| 3:09:45 | 7 `questions-cost`: must-ask answers received, tokens, H2 and H3, cost and use | 0:55 |
| 3:10:40 | 8 `auditor`: before and after the audit, the repaired case, H1, why the wrong runs are wrong | 0:55 |
| 3:11:35 | 9 `takeaways`: P and H1–H3, limits, next steps | 0:55 |
| 3:12:30 | questions, with slide 9 on screen (backup slides one keypress after it) | 2:00 |
| 3:14:30 | spare | 0:30 |

Cut rules: overruns come out of the questions, never out of the demo. If **Run** is pressed after 3:04:30,
skip the walkthrough after the run. If slide 5 starts after 3:08:30, read only the claim lines of slides 5–8
(about 35 s each) and keep slide 9 whole.

## The four claims

The deck uses the four claims of the analysis plan (§4), fixed before any held-out run. P, the primary claim:
the adaptive graph is correct more often than the single agent. H1: the independent auditor lowers the
runs-but-wrong rate. H2: both multi-agent systems receive more must-ask answers (key-matched) than the single
agent. H3: the adaptive graph uses fewer tokens than the fixed workflow and is not worse in correctness by 20
points or more. `question` states them. `correctness` shows one table with what plan §5 gives each on run 0,
whatever it is. The sentences are on `questions-cost` (H2, H3), `auditor` (H1) and `takeaways` (all four).

The rules of plan §14, which `slides` applies:
- The talk shows run 0, one run per system and task, so every statement about a claim is labelled "interim,
  run 1 of 3". The confirmatory analysis of three runs is in the report, and only it gives final verdicts.
- "Supported" is kept for the confirmatory data. "Matches", "tie", "same accuracy" and "no difference" are
  never used. Nothing `slides` words holds one of them; a value from an input that holds one is written as it is,
  with a warning that names the slide and the word (Howie, Dec 4). Reword it by hand before the talk.
- Every accuracy carries its 95% interval and the number of tasks. Every comparison carries its split: the
  tasks that went the claimed way and the other way.
- H3 reads "[ratio] of the tokens; correctness difference X points (interval); the non-inferiority check is
  made on the confirmatory data". In the table H3 takes two rows: the token test, and the correctness
  difference.
- Key-matched recall is called "must-ask answers received (key-matched)". The questions under an unmatched
  key are given beside it.

## Slides

### Part 1 · Problem

1. `cover`: **ClinForma**: turning a clinical request into a checked EHR prediction task. The team line
   matches the report's authors (Dai, Li, Gong).
2. `patients`: **One request, many open decisions.** The heart-failure readmission request; the five
   decisions it leaves open in one line; the native timeline of patient A (readmitted on exactly day 30)
   and patient B (dies at home on day 10), each with the label under both definitions; the four terms
   (MEDS, ACES, cohort, prediction time) defined at first use. `docs/figures/day30_patients.png` has the
   same content for the report.
3. `question`: **The gap, our question and hypotheses.** Left: "A config can run without errors and still
   encode the wrong task", then ACES, ClinQueryAgent, SCARE and why language models fit but guess silently.
   Right: the research question and the four claims as plan §4 states them. Bottom line: users, scope (the
   systems see the 100-patient demo; runs are scored on full MIMIC-IV 3.1), the fair comparison. Value:
   `tasks.total`.

### Part 2 · Contributions

4. `architecture`: **ClinForma at a glance.** The native diagram (agents dark, code grey, the three repair
   routes plum) and the principle "LLM agents propose. Code decides routing, budgets, pass/fail and
   retries." The speaker notes add the three design reasons (one owner per field; a question carries a
   patient; the auditor never sees the config) and the hand-off line. The live demo follows this slide.

### Part 3 · Evaluation

5. `evaluation`: **How we evaluate.** The three systems as a strip in the chart colours, the shared budget,
   the tasks, what each task contains (with the simulated user), and the primary metric: the systems see
   only the 100 public demo patients, and a run is correct when its config gives the reference's rows on
   full MIMIC-IV 3.1, strictly equal, and the expected rows on every hidden patient. Then the tests: exact
   sign-flip tests over tasks, Holm over the four claims, Wilson 95% intervals over tasks. Value:
   `tasks.total`.
6. `correctness`: **Held-out results: the four claims.** The eyebrow says "interim, run 1 of 3". The claims
   table (`table.claims`): per claim the estimate with its 95% interval, the split, the test (p, or "k = …;
   6 needed" when fewer than 6 tasks differ) and the interim verdict; H3 in two rows; right under H2, a row
   with the questions under an unmatched key per system (plan §14: beside the must-ask answers received; in
   the H2 cells they would take two more lines than the slide has). A caption with `tasks.counting` and the
   split. Below it, accuracy per system: the chart and the table (`chart.correctness`,
   `table.correctness`), each accuracy with its interval and the number of tasks.
7. `questions-cost`: **Questions, cost and use.** The chart and the table (`chart.questions-cost`,
   `table.questions-cost`): must-ask answers received (key-matched) with Wilson intervals over the tasks
   that leave decisions open, the questions under an unmatched key, median tokens with their IQR, and
   dollars per run at list price. The H2 and H3 sentences (`say.H2`, `say.H3`; `say.H2` ends with the
   questions under an unmatched key per system, here and on `takeaways`). In use: the adaptive
   graph's median time over first attempts and its dollars per run (`use.seconds`, `use.usd`).
8. `auditor`: **The auditor at work.** The fixed and adaptive runs of run 0 together: runs but wrong,
   correct and failed before and after the audit (`h1.*`), the runs repaired and regressed
   (`gate.repaired`, `gate.regressed`). The config before the audit is what the run would have returned
   without an auditor, so this is the no-auditor ablation. The repaired case, by plan §13 (by hand). The H1
   sentence (`say.H1`), the wrong final configs that passed the audit (`gate.passed`), and why the wrong
   runs of all three systems are wrong (`errors.line`).
9. `takeaways`: **Takeaways, limits and next steps.** One sentence per claim in the order P, H1, H2, H3,
   each labelled "interim, run 1 of 3" (`say.*`), a limits line (`tasks.counting`), the next steps for the
   report (three runs per task and the confirmatory analysis, the no-answers ablation, XGBoost and RETAIN on
   full MIMIC-IV), thanks. Stays on screen during questions.

### Backup (after the closing slide, not presented; eyebrows start with "BACKUP")

- `systems`: the four-row comparison of the three systems (now a strip on `evaluation`).
- `design`: the three design choices (now spoken on `architecture` and shown in the demo).
- `limitations`: the full limitations (a line on `takeaways`): few tasks (`tasks.total`); one model and a
  simulated user; unequal prompt effort; one reviewer; strict equality, where one differing row makes a run
  wrong and the report's overlap table shows how far the wrong runs are; the demo is MIMIC-IV 2.2 and the
  full data 3.1 with one ETL version, 96 of the demo's codes are spelled differently in the full data (ml vs
  mL for fluid output and infusion amounts), and the systems saw only the demo's codes.
- `cases`: a held-out success and failure picked by plan §13 (by hand, below), each with its base rate
  (`ma.*`), and the error categories (`errors.line`).
- `use`: the adaptive graph's accuracy with its interval (`acc.*`, `tasks.count`; its comparison with the
  single agent is P, with its split, on `correctness`), its tokens, dollars and time (`use.*`); scale,
  extension, user experience.
- `demo`: what to watch during the demo (the app's numbered sections do this now).
- `decisions`: the five open decisions with the four terms (condensed onto `patients`).
- `gap`: the statement slide on what current tools leave out (now the left half of `question`).

## Where each value comes from

All from `results/eval/heldout-full`, the held-out batch scored on full MIMIC-IV and the hidden patients. N is
the number of held-out tasks; each task has one run per system today. The fill sheet prints this table with
the values; `python -m clinforma.eval.slides` defines it (`KEYS`), and a test checks that this file names every
key.

| Key | Slides | Source |
|---|---|---|
| `tasks.total` | question, evaluation, limitations | confirm_interim.json: n_tasks + n_left_out |
| `tasks.count` | use | confirm_interim.json: n_tasks |
| `tasks.counting` | correctness, takeaways | confirm_interim.json: n_tasks, n_left_out |
| `say.P` | takeaways | confirm_interim.json: hypotheses.P |
| `say.H1` | auditor, takeaways | confirm_interim.json: hypotheses.H1 |
| `say.H2` | questions-cost, takeaways | confirm_interim.json: hypotheses.H2, and unmatched_questions per system |
| `say.H3` | questions-cost, takeaways | confirm_interim.json: hypotheses.H3 |
| `h1.runs` | auditor | confirm_interim.json: hypotheses.H1.n_runs |
| `h1.before.correct` | auditor | confirm_interim.json: hypotheses.H1.before |
| `h1.before.rbw` | auditor | confirm_interim.json: hypotheses.H1.before |
| `h1.before.failed` | auditor | confirm_interim.json: hypotheses.H1.before |
| `h1.after.correct` | auditor | confirm_interim.json: hypotheses.H1.after |
| `h1.after.rbw` | auditor | confirm_interim.json: hypotheses.H1.after |
| `h1.after.failed` | auditor | confirm_interim.json: hypotheses.H1.after |
| `gate.repaired` | auditor | describe.json: gate of fixed and adaptive, repaired of the runs wrong before |
| `gate.regressed` | auditor | describe.json: gate of fixed and adaptive, regressed of the runs correct before |
| `gate.passed` | auditor | describe.json: gate of fixed and adaptive, wrong_final_passed of wrong_final |
| `errors.line` | auditor, cases | error_counts.json: the wrong runs of run 0 per category, three systems |
| `ma.runs` | cases | confirm_interim.json: secondary.accuracy of fixed and adaptive, runs |
| `ma.correct` | cases | confirm_interim.json: secondary.accuracy of fixed and adaptive, correct |
| `ma.wrong` | cases | confirm_interim.json: secondary.accuracy of fixed and adaptive, runs but wrong and failed |
| `acc.adaptive` | use | confirm_interim.json: secondary.accuracy, adaptive mean |
| `acc.adaptive.interval` | use | confirm_interim.json: secondary.accuracy, adaptive low and high |
| `use.tokens` | use | confirm_interim.json: secondary.tokens, adaptive median |
| `use.usd` | questions-cost, use | describe.json: cost, adaptive usd_list mean |
| `use.seconds` | questions-cost, use | summary.json: adaptive seconds_p50 (first attempts) |
| `table.claims` | correctness | confirm_interim.json: hypotheses, and unmatched_questions per system (H2) |
| `chart.correctness` | correctness | confirm_interim.json: secondary.accuracy |
| `table.correctness` | correctness | confirm_interim.json: secondary.accuracy |
| `chart.questions-cost` | questions-cost | confirm_interim.json: secondary.recall and secondary.tokens |
| `table.questions-cost` | questions-cost | confirm_interim.json: secondary.recall and secondary.tokens; describe.json: clarification (unmatched, questions) and cost (usd_list) |

`confirm_interim.json` decides every estimate, interval, split, test and verdict (plan §2); `slides` only words
and draws them. `describe.json` gives the auditor as a gate, the questions and the dollars. `summary.json` is
read only for the time of first attempts (the times in `describe.json` include reruns). `error_counts.json`
gives the error categories, as counts per system and category that name no task and no run (a held-out folder
holds no per-run analysis; `errors --per-run` writes that only into the folder's `logs/`, which git ignores).

By hand, from `python -m clinforma.eval.case_study results/runs/<run_id> --batch results/eval/heldout-full`:

| Placeholder | Slide | Rule (analysis plan §13) |
|---|---|---|
| the repaired case | auditor | the first run in the order task id (ascending, as strings), then system (adaptive, fixed), of run 0 whose config ran but was wrong before the audit and is correct after it; if there is none, say so and show the first silent failure. Its base rate is gate.repaired. |
| the success and the failure | cases | the first correct and the first wrong run in the order task id (ascending, as strings), then system (adaptive, fixed), of run 0, each with its base rate (ma.correct, ma.wrong of ma.runs). |

## Before the slot

- Dec 6: export the final deck to PDF and keep it on the laptop (the deck is online; the replay runs
  offline).
- Dec 6: save a fresh live UI run with a failed audit round over `demo/replays/hf_adaptive` (the saved
  replay predates the failure-review table), and record the labelled backup video from that run.
- Two timed rehearsals: 8:30 of talk, 3:30 live.
- No batch runs on Dec 7 before 3:15 pm (they share the Claude subscription with the live demo).
- 2:30 pm: `python scripts/preflight.py`; 2:35 pm: one fresh check run of the heart-failure request with
  "Reuse cached LLM replies" unticked, then reload the tab.
- Slides in Present mode in one window; the live app (port 8501) and the replay (8502) in another.
- Check the architecture slide once in the real viewer. The local preview does not draw the connector
  arrows.

## Editing the deck

Edit the files in `docs/slides/project/`, then publish them to the artifact with the claude-artifacts
`publish_files` tool: set `as` to the same path under `project/` and use mode `patch`. If anyone edited the
deck in the browser, read those files back first so their edits are kept.
