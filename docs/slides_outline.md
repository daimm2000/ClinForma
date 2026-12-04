# Slides outline: ClinForma (Dec 7)

The deck is in `docs/slides/project/`: one HTML file per slide, with the speaker notes in each slide's
`<aside>`. It is published as a private claude.ai Slides artifact that Howie presents from, and it exports
to PPTX or PDF; the link is in `docs/PROGRESS.md`. This file is the plan: the order, the timing, what each
slide must show, and where each placeholder's number comes from. The wording lives in the slide files.

Placeholders are in square brackets, such as `[k/N]`. On the slides they are plum; they also appear in the
speaker notes. Fill them from `results/eval/heldout/` after the formal run:

```
python experiments/evaluate.py --config experiments/config.yaml --name heldout --task-set heldout
python experiments/evaluate.py --table results/eval/heldout     # rebuilds table.md and the figures
python -m clinforma.eval.slides results/eval/heldout --into docs/slides/project/slides
```

The last command prints the fill sheet (the value of every placeholder) and writes the native charts and the
filled tables into the `correctness` and `questions-cost` slides. Fill the other placeholders by hand from the
sheet, then publish the changed files.

Never show dev numbers as the result, because the dev tasks were used to tune the system. The dev case on the
`auditor` slide and the dev examples on the backup `cases` slide are labelled as dev examples.

## Timing (Mon Dec 7, 3:00–3:15 pm, Chen Wang's session)

15 minutes for talk and demo together: about 8:30 of talk on 9 slides, a 4-minute demo block after slide 4
(3:30 live plus switching), 2 minutes of questions, 0:30 spare.

| Clock | Slide or segment | Time |
|---|---|---|
| 3:00:00 | 1 `cover` | 0:15 |
| 3:00:15 | 2 `patients`: the request, the open decisions, patients A and B, the four terms | 1:10 |
| 3:01:25 | 3 `question`: what current tools leave out, the research question, H1–H3, users and scope | 1:10 |
| 3:02:35 | 4 `architecture`: the diagram, the three design reasons, the hand-off to the demo | 1:15 |
| 3:03:50 | switch to the app window, check the sidebar, press **Run** | 0:15 |
| 3:04:05 | live demo, heart-failure 30-day readmission, adaptive (`docs/demo_runbook.md`) | 3:30 |
| 3:07:35 | switch back to the slides; be back on them by **3:07:50** whatever state the run is in | 0:15 |
| 3:07:50 | 5 `evaluation`: the three systems and the shared budget, tasks, metric, uncertainty | 1:00 |
| 3:08:50 | 6 `correctness` | 0:55 |
| 3:09:45 | 7 `questions-cost`: H2, H3 tokens, cost and use | 0:55 |
| 3:10:40 | 8 `auditor`: H1, the dev case, why the wrong runs are wrong | 0:55 |
| 3:11:35 | 9 `takeaways`: H1–H3, limits, next steps | 0:55 |
| 3:12:30 | questions, with slide 9 on screen (backup slides one keypress after it) | 2:00 |
| 3:14:30 | spare | 0:30 |

Cut rules: overruns come out of the questions, never out of the demo. If **Run** is pressed after 3:04:30,
skip the walkthrough after the run. If slide 5 starts after 3:08:30, read only the claim lines of slides 5–8
(about 35 s each) and keep slide 9 whole.

## Hypotheses

The deck uses the hypotheses written before any held-out run (brief §1; report, Introduction): H1, an
independent auditor lowers the rate of configs that run but are wrong; H2, both multi-agent systems have
higher clarification recall than the single agent; H3, the adaptive graph is about as correct as the fixed
workflow and uses fewer tokens. H1 is on `auditor` (correct before and after the audit, repaired, regressed),
H2 on `questions-cost`, H3 on `correctness` (correctness) and `questions-cost` (tokens). The gain over the
single-agent baseline is the first claim line on `correctness`. The Dec 3 draft had a different H1–H3; it
was aligned on Dec 3, before any held-out run.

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
   Right: the research question and H1–H3. Bottom line: users, scope, the fair comparison. Placeholder:
   `[N]`.

### Part 2 · Contributions

4. `architecture`: **ClinForma at a glance.** The native diagram (agents dark, code grey, the three repair
   routes plum) and the principle "LLM agents propose. Code decides routing, budgets, pass/fail and
   retries." The speaker notes add the three design reasons (one owner per field; a question carries a
   patient; the auditor never sees the config) and the hand-off line. The live demo follows this slide.

### Part 3 · Evaluation

5. `evaluation`: **How we evaluate.** The three systems as a strip in the chart colours, the shared budget,
   the tasks, what each task contains (with the simulated user), the primary metric, the secondary metrics
   and the uncertainty measures. Placeholder: `[N]`.
6. `correctness`: **Correctness on held-out tasks.** The chart and table (written by the tool), the gain
   over the single agent (adaptive vs single, sign test), H3's correctness part (adaptive vs fixed) and
   fixed vs single in small type.
7. `questions-cost`: **Questions, cost and use.** The chart and table (written by the tool), H2 (recall of
   fixed and adaptive vs single), H3's token part, and an IN USE strip: adaptive median seconds and `$`
   per task, the output as a plain ACES config for the same ETL version (a design property; the full-data
   run is for the report), extension and the user's side (at most 4 questions, each with a patient).
8. `auditor`: **The auditor at work.** The dev case (plain 30-day readmission, adaptive, earlier
   development version): 275 rows → 7/8 → 4/8 → 8/8, identical to the reference. H1 on the held-out runs
   with the auditor (fixed and adaptive added together): correct before and after the audit, repaired,
   regressed. The config before the audit is what the same run would have returned without an auditor, so
   this is the no-auditor ablation. The error categories of `clinforma.eval.errors`. If a held-out run
   shows a config the audit caught, use it as the case instead.
9. `takeaways`: **Takeaways, limits and next steps.** One sentence per hypothesis in the order H1–H3, a
   limits line, the next steps for the report (three runs, the no-answers ablation, XGBoost and RETAIN on
   full MIMIC-IV), thanks. Stays on screen during questions.

### Backup (after the closing slide, not presented; eyebrows start with "BACKUP")

- `systems`: the four-row comparison of the three systems (now a strip on `evaluation`).
- `design`: the three design choices (now spoken on `architecture` and shown in the demo).
- `limitations`: the full limitations (now a line on `takeaways`).
- `cases`: a held-out success and failure with the dev examples. Fill its placeholders on Dec 6 from
  `python -m clinforma.eval.case_study`, or delete them.
- `use`: gain, cost and time tiles; scale, extension, user experience (now on `correctness` and
  `questions-cost`). Fill its placeholders too.
- `demo`: what to watch during the demo (the app's numbered sections do this now).
- `decisions`: the five open decisions with the four terms (condensed onto `patients`).
- `gap`: the statement slide on what current tools leave out (now the left half of `question`).

## Where each number comes from

Every number comes from `results/eval/heldout/` (`table.md`, `summary.json` and the figures next to it), and
`python -m clinforma.eval.slides results/eval/heldout` prints them all as a fill sheet. N is the number of
held-out tasks; each task gets one run per system.

| Placeholder | Slides | Source |
|---|---|---|
| `[N]` | question, evaluation, takeaways; backup: limitations, use | fill sheet, first lines |
| correct `[k/N]`, 95% CI `[lo–hi]` | correctness, takeaways; backup: use | fill sheet, "correctness" |
| runs but wrong, failed `[n]` | correctness | written by `--into` |
| sign test `[p]` | correctness | fill sheet, "correctness": adaptive vs single for the gain line, adaptive vs fixed for H3, fixed vs single in small type |
| recall, precision `[%]` | questions-cost (H2) | fill sheet, "questions-cost" |
| median tokens `[k]`, `[$]` | questions-cost (H3 tokens, IN USE); backup: use | fill sheet, "questions-cost" and the adaptive line |
| `[s]` | questions-cost (IN USE); backup: use | fill sheet, adaptive line ("Time p50" in `table.md`) |
| before / after the audit `[k/2N]`, repaired, regressed `[x/y]` | auditor, takeaways | fill sheet, "auditor" (fixed and adaptive together) |
| failure categories `[n]` | auditor; backup: cases | `python -m clinforma.eval.errors results/eval/heldout` (counts only) |
| held-out case studies | auditor (optional), backup: cases | `python -m clinforma.eval.case_study <run_dir>` |
| charts and both tables | correctness, questions-cost | written by `python -m clinforma.eval.slides … --into` (native SVG; the PNG figures are for the report) |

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
