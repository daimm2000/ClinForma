# Descriptive tables: heldout-rev1-notes-full

15 scored runs, every row counted; systems: single-notes. Counts only; no test is made here (docs/analysis_plan.md §11). Held-out batch: aggregate tables only; no task is named and no value is given per task. The per-task tables (the routing per task of plan §11, and the tasks behind the counts here) are for Howie's eyes only: `--per-task` writes them into describe_tasks.md.

- Every row is counted, not the cells confirm keeps: the batch does not have one label per system single, fixed and adaptive (an ablation batch), so no task and run index pair is dropped.

## Outcome

| System | Runs | Correct | Runs but wrong | Failed | Stopped | Silent | Untested | No saved state |
|---|---|---|---|---|---|---|---|---|
| single-notes | 15 | 11 | 4 | 0 | budget 1, finish 14 | 3 | 3 (1 wrong) | 0 |

Silent: the final config runs, is wrong, and its last check passed every audit patient (the auditor's last report; for the single agent the last self-test of its final config). Untested (single agent): the run never tested its final config; such a run is listed here and is never silent. A run that ended in a system failure is failed and not correct here and in every table below, whatever its config earned (analysis plan §9).


## The auditor as a gate

| System | Check | Checked runs | Before correct → final correct / wrong / failed | Before wrong → final correct / wrong / failed | Before failed → final correct / wrong / failed | Repaired | Regressed | Wrong final configs that passed the check | Correct final configs that ran into the repair cap | Never checked (own row) |
|---|---|---|---|---|---|---|---|---|---|---|
| single-notes | self-test | 15 | 8 / 0 / 0 | 3 / 4 / 0 | 0 / 0 / 0 | 3 | 0 | 3/4 | 0/11 | 0 |

The self-test rows run from the single agent's first self-tested config to its final config. A wrong final config passed the check when its last check passed every audit patient (for the single agent: the last self-test of the final config itself; a final config it never tested did not pass). Runs never audited or self-tested are counted in the last column only.

## Clarification

The clarification measures of the analysis are not computed: the batch does not have one label per system single, fixed and adaptive.

| System | Runs (underspecified) | Questions per run | Runs (fully specified) | Questions per run | Must-ask answers received (key-matched), any carrying key, mean per run | ... under the must-ask key alone, mean per run | Questions under an unmatched key | Must-ask answers received only through a carrying key | Precision (descriptive) | Rejected questions |
|---|---|---|---|---|---|---|---|---|---|---|
| single-notes | 10 | 3.0 (n=10) | 5 | 0.0 (n=5) | 0.92 (n=10) | 0.88 (n=10) | 6 of 30 | 1 | 0.78 (n=10) | 0 |

| System | Decisions asked about (by example patient), mean per run | ... with unscorable questions counted as for H2 (plan §5), mean per run | Unscorable questions, every scored run | Questions under a must-ask key whose patient has a row and does not cover it | Correct runs that received a must-ask answer only through questions that did not cover it | S2a: wrong runs possibly lost | S2b: correct runs possibly won (non-default answer) | Runs not in coverage.jsonl |
|---|---|---|---|---|---|---|---|---|
| single-notes | 0.65 (n=10) | 0.82 (n=10) | 5 | 4 | 2 | 0 | 2 | 0 |

Received is read from the logged answers: the answer contains the decision's sentence (plan §3). The columns marked per run are means over the runs on underspecified tasks, and every scored run is counted in the other columns: descriptive figures beside the measures above, which the analysis uses.

## Cost

| System | Token measure | Tokens per run, median / mean | Specialist calls (mean) | All other calls (mean) | Specialist share | Specialists called per task, mean (min–max) | Model s / wall-clock s (mean) | Calls (mean) | $ list per run / total | Runs at the token cap | Runs without a call |
|---|---|---|---|---|---|---|---|---|---|---|---|
| single-notes | spent | 311k / 300k | 0k | 300k | 0% | 0.0 (0.0–0.0) | 94 / 95 | 8.4 | 0.45 / 6.81 | 1 | 0 |

Token measure `spent`: the plan's measure (§3), without the replies the run's cache returned for a request the same run had already made; `metered`: every reply as metered (rows scored before the split per role existed). Model seconds, calls and dollars leave out the same replays. Model seconds add up the model calls, which run in parallel in the adaptive graph's proposals and in sequence in the fixed workflow.

## Routing (adaptive runs)

No adaptive run in this batch.

## Groups

| Grouping | Group | Tasks | single-notes | Differing tasks per pair (first system higher, lower) |
|---|---|---|---|---|
| specification | fully specified | 5 | 1.00 (5/5 runs; solved 5/5) |  |
| specification | underspecified | 10 | 0.60 (6/10 runs; solved 6/10) |  |
| task type | abnormal_lab | 3 | 1.00 (3/3 runs; solved 3/3) |  |
| task type | icu_stay | 3 | 0.33 (1/3 runs; solved 1/3) |  |
| task type | mortality | 3 | 0.33 (1/3 runs; solved 1/3) |  |
| task type | post_discharge_mortality | 3 | 1.00 (3/3 runs; solved 3/3) |  |
| task type | readmission | 3 | 1.00 (3/3 runs; solved 3/3) |  |
| the guide's worked example | does not | 15 | 0.73 (11/15 runs; solved 11/15) |  |
| changed after the first pass | definition changed | 6 | 0.83 (5/6 runs; solved 5/6) |  |
| changed after the first pass | definition not changed | 9 | 0.67 (6/9 runs; solved 6/9) |  |
| reference on the demo data | at least 20 rows, at least 3 of each label | 9 | 0.56 (5/9 runs; solved 5/9) |  |
| reference on the demo data | smaller | 6 | 1.00 (6/6 runs; solved 6/6) |  |

Per system: the mean over tasks of the share of correct runs, the correct runs, and the tasks solved (right in most runs).

### Per must-ask decision

| Answer | System | Run × decision | Received (any carrying key) | Correct on the hidden patients that show it | Received & correct / received & wrong / not received & correct / not received & wrong |
|---|---|---|---|---|---|
| default | single-notes | 11 | 10/11 | 11/11 | 10 / 0 / 1 / 0 |
| non-default | single-notes | 13 | 12/13 | 12/13 | 12 / 0 / 0 / 1 |

24 must-ask decisions. A hidden patient shows a decision when `reference.yaml` and `alternatives/<key>.yaml` give it different rows; a decision no hidden patient shows has no correct value.

## Other metrics of the brief

| System | Audit agreement (reference on the auditor's patients) | Repaired / wrong before | Regressed / right before | Row overlap with the reference (Jaccard) | Latency p50 / p90 (s) | $ list per run / total |
|---|---|---|---|---|---|---|
| single-notes | 0.91 (n=15) | 3/7 | 0/8 | 0.99 (n=15) | 97 / 118 | 0.45 / 6.81 |

Row overlap: the rows on full MIMIC-IV (the folder is scored on the full data). It is withheld for a run when a count of its comparison with the reference (rows or keys both have, only one has, or with another label) or of its config (rows, subjects, positives, negatives, in all or in a split) is from 1 to 9, or of a comparison linked to it (the same config in another task, or the same rows), and the scores file then gives none of its counts and indices (analysis plan §3); the mean is over the other runs.

## Demo preview against the full data

| System | Status on the demo data | Full data: correct | Full data: runs but wrong | Full data: failed |
|---|---|---|---|---|
| single-notes | correct | 11 | 1 | 0 |
| single-notes | runs_but_wrong | 0 | 3 | 0 |
| single-notes | failed | 0 | 0 | 0 |

Status on the demo data: on the 100 demo patients and the hidden patients; on the full data: on full MIMIC-IV and the hidden patients. This is the only table with a demo-based status (analysis plan §11). Among the runs the demo data call correct, correct on the full data: single-notes 11/12.

## Overlap on the full data

| System | Runs but wrong | Jaccard of the rows (median) | Jaccard of the keys (median) | Same label on shared keys (median) | Rows only the reference has: 0 / 10-99 / 100-999 / 1000 or more / withheld | Rows only the config has: 0 / 10-99 / 100-999 / 1000 or more / withheld |
|---|---|---|---|---|---|---|
| single-notes | 4 | 0.954 (2 of 4 at 0.99 or above) | 0.998 (4 of 4 at 0.99 or above) | 0.977 (2 of 4 at 0.99 or above) | 3 / 0 / 0 / 1 / 0 | 1 / 2 / 1 / 0 / 0 |

For the runs that run but are wrong on the full data. Keys are patient and prediction time; no count from 1 to 9 leaves the cluster, nor what would narrow it (analysis plan §3).
Withheld: single-notes 0 of 4 runs, because a count of its comparison with the reference (rows or keys both have, only one has, or with another label) or of its config (rows, subjects, positives, negatives, in all or in a split) is from 1 to 9, or of a comparison linked to it (the same config in another task, or the same rows), and the scores file then gives none of its counts and indices (analysis plan §3). The medians and the runs at 0.99 or above are over the other runs.
