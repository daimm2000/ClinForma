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

Never show dev numbers as the result, because the dev tasks were used to tune the system. The two dev
case studies on slides 14 and 15 are labelled as dev examples.

## Timing

The plan is about 10 minutes of slides plus a 5-minute demo. The talk length and slot are not
confirmed yet (brief §12, item 2). For a shorter slot, skip the slides marked *(optional)* and say their
one line on the slide before.

| Part | Slides | Time |
|---|---|---|
| 1 · Problem | 1–5 | about 2.5 min |
| 2 · Contributions | 6–9 | about 2.5 min, plus the 5-minute demo after slide 8 |
| 3 · Evaluation | 10–17 | about 5 min |

## Slides

### Part 1 · Problem

1. `cover`: **ClinForma**: turning a clinical request into a checked EHR prediction task. A one-line
   summary of the method, the team line from the proposal, and the date.
2. `decisions`: **One request, many open decisions.** The heart-failure readmission request and the five
   decisions it leaves open. The claim: each answer changes some patient's label, or who is in the
   cohort. Four terms are defined once: MEDS, ACES, cohort and prediction time.
3. `patients`: **Two patients, two reasonable answers.** A native timeline diagram: patient A is
   readmitted on exactly day 30 and patient B dies at home on day 10, each shown with the label under
   both definitions. `docs/figures/day30_patients.png` has the same content for the report.
4. `gap`: **A config can run without errors and still encode the wrong task.** What current tools leave
   out (ACES, ClinQueryAgent, SCARE), and why generative AI fits despite its risk of guessing silently.
   This slide is required: brief §3 grades the limits of current methods.
5. `question`: **Research question and hypotheses.** The research question; H1–H3; users, scope and the
   fair comparison. Placeholder: `[N]`.

### Part 2 · Contributions

6. `architecture`: **ClinForma at a glance.** A native diagram: LLM agents are dark, code is grey, and
   the three repair routes chosen by code are plum. The principle: "LLM agents propose. Code decides
   routing, budgets, pass/fail and retries." `docs/figures/architecture.png` has the same content for
   the report.
7. `design`: **Three design choices.** A shared task spec with an owner for every field; questions that
   carry a patient; an independent auditor. Each comes with its reason.
8. `demo`: **Live demo.** The six things to watch (brief §8) and the REPLAY fallback
   (`streamlit run demo/app.py -- --replay demo/replays/hf_adaptive`). See `docs/demo_runbook.md`.
9. `use`: **Use, scale and cost.** The gain over the baseline, the cost and the time; scale, extension
   and user experience. This slide is required: brief §3 grades real-world use, scalability, cost, user
   experience and the gain over the baseline. Placeholders: `[k/N]` for adaptive and for single;
   adaptive median tokens, `$` per task and median seconds.

### Part 3 · Evaluation

10. `evaluation`: **How we evaluate.** The tasks, what each task contains, the simulated user, the
    primary metric (whole-task correctness), the secondary metrics and the uncertainty measures.
    Placeholder: `[N]`.
11. `systems` *(optional)*: **Three systems, one budget.** Four rows compare the systems: who proposes,
    who asks the questions, how the config is tested, and what happens after a failed audit. Below them
    is the shared budget; the colour key matches the charts. If you skip this slide, say the budget
    sentence on slide 10.
12. `correctness`: **Correctness on held-out tasks.** A chart, a table (correct, 95% CI, runs but wrong,
    failed), the sign tests and the verdict on H1.
13. `questions-cost`: **Questions asked and tokens spent.** A chart; recall, precision, median tokens and
    `$` per task; the H2 line.
14. `auditor`: **The auditor at work.** A dev case from a development version (plain 30-day readmission,
    adaptive): 275 rows → 7/8 → 4/8 → 8/8 → accepted, identical to the reference. Below it, the held-out
    numbers: repaired, regressed, and correct before and after the audit, with the fixed and adaptive runs
    together (both use the independent auditor). If a held-out run shows the same path, use it as the case
    instead.
15. `cases` *(optional)*: **A success and a failure.** One held-out success and one held-out failure; the
    dev examples (heart-failure readmission; hyponatremia); held-out failures by category.
16. `limitations`: **Limitations.** Few tasks; a simulated user; one model; unequal prompt effort; one
    reviewer; small demo data. Placeholder: `[N]`.
17. `takeaways`: **Takeaways and next steps.** One sentence per hypothesis, each with its number; the
    next steps for the report; thanks.

## Where each number comes from

Every number comes from `results/eval/heldout/` (`table.md` and the figures next to it). N is the number
of held-out tasks; each task gets one run per system.

| Placeholder | Slides | Source in `table.md` |
|---|---|---|
| `[N]` | question, evaluation, use, correctness, limitations | "Runs" (one run per task) |
| correct `[k/N]`, 95% CI `[lo–hi]` | use, correctness, questions-cost (H2), takeaways | "Correct (95% CI)" |
| runs but wrong, failed `[n]` | correctness | "Runs but wrong", "Failed" (given as shares; show counts) |
| sign test `[p]` | correctness | "Paired by task", below the table |
| recall, precision `[%]` | questions-cost | "Clar. recall", "Clar. precision" |
| median tokens `[tokens]`, `[k]` | use (adaptive), questions-cost | "Tokens median [IQR]" |
| `[$]` | use (adaptive), questions-cost | "$ list / run" |
| `[s]` | use (adaptive) | "Time p50" |
| repaired, regressed `[x/y]` | auditor, takeaways | "Repaired", "Regressed": add the fixed and adaptive rows |
| correct before / after the audit `[k/2N]` | auditor | before: the denominator of "Regressed"; after: the "Correct" count; add fixed and adaptive |
| charts and both tables | correctness, questions-cost | written by `python -m clinforma.eval.slides … --into` (native SVG; the PNG figures are for the report) |
| held-out case studies | auditor, cases | `python -m clinforma.eval.case_study <run_dir>` on the held-out runs |
| failures by category `[n]` | cases | `python -m clinforma.eval.errors results/eval/heldout` (counts per system and category in `errors.md`) |

## Before the slot

- Make a backup recording of the demo, labelled as a recording.
- Rehearse twice, including the switch to the replay.
- Run `python scripts/preflight.py` 30 minutes before the slot.
- Check the architecture slide once in the real viewer. The local preview does not draw the connector
  arrows.

## Editing the deck

Edit the files in `docs/slides/project/`, then publish them to the artifact with the claude-artifacts
`publish_files` tool: set `as` to the same path under `project/` and use mode `patch`. If anyone edited the
deck in the browser, read those files back first so their edits are kept.
