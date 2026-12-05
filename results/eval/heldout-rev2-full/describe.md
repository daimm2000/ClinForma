# Descriptive tables: heldout-rev2-full

60 scored runs, every row counted; systems: single, single-notes, fixed, adaptive. Counts only; no test is made here (docs/analysis_plan.md §11). Held-out batch: aggregate tables only; no task is named and no value is given per task. The per-task tables (the routing per task of plan §11, and the tasks behind the counts here) are for Howie's eyes only: `--per-task` writes them into describe_tasks.md.

- Every row is counted, not the cells confirm keeps: the batch does not have one label per system single, fixed and adaptive (an ablation batch), so no task and run index pair is dropped.

## Outcome

| System | Runs | Correct | Runs but wrong | Failed | Stopped | Silent | Untested | No saved state |
|---|---|---|---|---|---|---|---|---|
| single | 15 | 8 | 7 | 0 | finish 15 | 6 | 1 (1 wrong) | 0 |
| single-notes | 15 | 11 | 4 | 0 | budget 1, finish 14 | 3 | 3 (1 wrong) | 0 |
| fixed | 15 | 7 | 8 | 0 | audit_pass 11, repair_cap 4 | 7 | n/a | 0 |
| adaptive | 15 | 7 | 8 | 0 | audit_pass 15 | 8 | n/a | 0 |

Silent: the final config runs, is wrong, and its last check passed every audit patient (the auditor's last report; for the single agent the last self-test of its final config). Untested (single agent): the run never tested its final config; such a run is listed here and is never silent. A run that ended in a system failure is failed and not correct here and in every table below, whatever its config earned (analysis plan §9).


## The auditor as a gate

| System | Check | Checked runs | Before correct → final correct / wrong / failed | Before wrong → final correct / wrong / failed | Before failed → final correct / wrong / failed | Repaired | Regressed | Wrong final configs that passed the check | Correct final configs that ran into the repair cap | Never checked (own row) |
|---|---|---|---|---|---|---|---|---|---|---|
| single | self-test | 15 | 7 / 0 / 0 | 1 / 7 / 0 | 0 / 0 / 0 | 1 | 0 | 6/7 | 0/8 | 0 |
| single-notes | self-test | 15 | 8 / 0 / 0 | 3 / 4 / 0 | 0 / 0 / 0 | 3 | 0 | 3/4 | 0/11 | 0 |
| fixed | audit | 15 | 7 / 0 / 0 | 0 / 8 / 0 | 0 / 0 / 0 | 0 | 0 | 7/8 | 3/7 | 0 |
| adaptive | audit | 15 | 7 / 0 / 0 | 0 / 8 / 0 | 0 / 0 / 0 | 0 | 0 | 8/8 | 0/7 | 0 |

The self-test rows run from the single agent's first self-tested config to its final config. A wrong final config passed the check when its last check passed every audit patient (for the single agent: the last self-test of the final config itself; a final config it never tested did not pass). Runs never audited or self-tested are counted in the last column only.

## Clarification

The clarification measures of the analysis are not computed: the batch does not have one label per system single, fixed and adaptive.

| System | Runs (underspecified) | Questions per run | Runs (fully specified) | Questions per run | Must-ask answers received (key-matched), any carrying key, mean per run | ... under the must-ask key alone, mean per run | Questions under an unmatched key | Must-ask answers received only through a carrying key | Precision (descriptive) | Rejected questions |
|---|---|---|---|---|---|---|---|---|---|---|
| single | 10 | 1.9 (n=10) | 5 | 0.0 (n=5) | 0.62 (n=10) | 0.62 (n=10) | 1 of 19 | 0 | 0.77 (n=10) | 1 |
| single-notes | 10 | 3.0 (n=10) | 5 | 0.0 (n=5) | 0.92 (n=10) | 0.88 (n=10) | 6 of 30 | 1 | 0.78 (n=10) | 0 |
| fixed | 10 | 3.0 (n=10) | 5 | 0.6 (n=5) | 0.75 (n=10) | 0.67 (n=10) | 9 of 33 | 2 | 0.51 (n=12) | 0 |
| adaptive | 10 | 3.4 (n=10) | 5 | 0.2 (n=5) | 0.97 (n=10) | 0.92 (n=10) | 7 of 35 | 1 | 0.66 (n=11) | 0 |

| System | Decisions asked about (by example patient), mean per run | ... with unscorable questions counted as for H2 (plan §5), mean per run | Unscorable questions, every scored run | Questions under a must-ask key whose patient has a row and does not cover it | Correct runs that received a must-ask answer only through questions that did not cover it | S2a: wrong runs possibly lost | S2b: correct runs possibly won (non-default answer) | Runs not in coverage.jsonl |
|---|---|---|---|---|---|---|---|---|
| single | 0.50 (n=10) | 0.55 (n=10) | 3 | 4 | 2 | 0 | 1 | 0 |
| single-notes | 0.65 (n=10) | 0.82 (n=10) | 5 | 4 | 2 | 0 | 2 | 0 |
| fixed | 0.43 (n=10) | 0.43 (n=10) | 7 | 6 | 1 | 0 | 1 | 0 |
| adaptive | 0.55 (n=10) | 0.55 (n=10) | 8 | 6 | 3 | 0 | 3 | 0 |

Received is read from the logged answers: the answer contains the decision's sentence (plan §3). The columns marked per run are means over the runs on underspecified tasks, and every scored run is counted in the other columns: descriptive figures beside the measures above, which the analysis uses.

## Cost

| System | Token measure | Tokens per run, median / mean | Specialist calls (mean) | All other calls (mean) | Specialist share | Specialists called per task, mean (min–max) | Model s / wall-clock s (mean) | Calls (mean) | $ list per run / total | Runs at the token cap | Runs without a call |
|---|---|---|---|---|---|---|---|---|---|---|---|
| single | spent | 212k / 204k | 0k | 204k | 0% | 0.0 (0.0–0.0) | 80 / 6 | 7.3 | 0.36 / 5.45 | 0 | 0 |
| single-notes | spent | 311k / 300k | 0k | 300k | 0% | 0.0 (0.0–0.0) | 94 / 1 | 8.4 | 0.45 / 6.81 | 1 | 0 |
| fixed | spent | 174k / 188k | 116k | 72k | 62% | 5.0 (5.0–5.0) | 117 / 28 | 14.7 | 0.39 / 5.86 | 0 | 0 |
| adaptive | spent | 137k / 137k | 64k | 73k | 47% | 1.3 (1.0–2.0) | 106 / 25 | 9.7 | 0.30 / 4.51 | 0 | 0 |

Token measure `spent`: the plan's measure (§3), without the replies the run's cache returned for a request the same run had already made; `metered`: every reply as metered (rows scored before the split per role existed). Model seconds, calls and dollars leave out the same replays. Model seconds add up the model calls, which run in parallel in the adaptive graph's proposals and in sequence in the fixed workflow.

## Routing (adaptive runs)

- adaptive: over 15 runs, profile-runs in both sets 15, selected only 5, mapped only 0
- 15 tasks; tasks whose runs disagree: 0; tasks without clinical areas in `tasks.yaml`: 0; areas that map to no profile: 10

The routing per task names held-out tasks: `--per-task` writes it into describe_tasks.md, for Howie's eyes only. An area is lower-cased, underscores and hyphens are read as spaces, and it maps to a profile when it equals one of the profile's terms (plan §11). The table compares two vocabularies; it does not say whether a choice was right.

## Groups

| Grouping | Group | Tasks | single | single-notes | fixed | adaptive | Differing tasks per pair (first system higher, lower) |
|---|---|---|---|---|---|---|---|
| specification | fully specified | 5 | 1.00 (5/5 runs; solved 5/5) | 1.00 (5/5 runs; solved 5/5) | 1.00 (5/5 runs; solved 5/5) | 0.80 (4/5 runs; solved 4/5) | single vs single-notes: 0 higher, 0 lower; single vs fixed: 0 higher, 0 lower; single vs adaptive: 1 higher, 0 lower; single-notes vs fixed: 0 higher, 0 lower; single-notes vs adaptive: 1 higher, 0 lower; fixed vs adaptive: 1 higher, 0 lower |
| specification | underspecified | 10 | 0.30 (3/10 runs; solved 3/10) | 0.60 (6/10 runs; solved 6/10) | 0.20 (2/10 runs; solved 2/10) | 0.30 (3/10 runs; solved 3/10) | single vs single-notes: 0 higher, 3 lower; single vs fixed: 2 higher, 1 lower; single vs adaptive: 1 higher, 1 lower; single-notes vs fixed: 4 higher, 0 lower; single-notes vs adaptive: 3 higher, 0 lower; fixed vs adaptive: 0 higher, 1 lower |
| task type | abnormal_lab | 3 | 1.00 (3/3 runs; solved 3/3) | 1.00 (3/3 runs; solved 3/3) | 0.33 (1/3 runs; solved 1/3) | 0.33 (1/3 runs; solved 1/3) | single vs single-notes: 0 higher, 0 lower; single vs fixed: 2 higher, 0 lower; single vs adaptive: 2 higher, 0 lower; single-notes vs fixed: 2 higher, 0 lower; single-notes vs adaptive: 2 higher, 0 lower; fixed vs adaptive: 1 higher, 1 lower |
| task type | icu_stay | 3 | 0.33 (1/3 runs; solved 1/3) | 0.33 (1/3 runs; solved 1/3) | 0.33 (1/3 runs; solved 1/3) | 0.33 (1/3 runs; solved 1/3) | single vs single-notes: 0 higher, 0 lower; single vs fixed: 0 higher, 0 lower; single vs adaptive: 0 higher, 0 lower; single-notes vs fixed: 0 higher, 0 lower; single-notes vs adaptive: 0 higher, 0 lower; fixed vs adaptive: 0 higher, 0 lower |
| task type | mortality | 3 | 0.33 (1/3 runs; solved 1/3) | 0.33 (1/3 runs; solved 1/3) | 0.33 (1/3 runs; solved 1/3) | 0.33 (1/3 runs; solved 1/3) | single vs single-notes: 0 higher, 0 lower; single vs fixed: 0 higher, 0 lower; single vs adaptive: 0 higher, 0 lower; single-notes vs fixed: 0 higher, 0 lower; single-notes vs adaptive: 0 higher, 0 lower; fixed vs adaptive: 0 higher, 0 lower |
| task type | post_discharge_mortality | 3 | 0.33 (1/3 runs; solved 1/3) | 1.00 (3/3 runs; solved 3/3) | 0.33 (1/3 runs; solved 1/3) | 0.33 (1/3 runs; solved 1/3) | single vs single-notes: 0 higher, 2 lower; single vs fixed: 0 higher, 0 lower; single vs adaptive: 0 higher, 0 lower; single-notes vs fixed: 2 higher, 0 lower; single-notes vs adaptive: 2 higher, 0 lower; fixed vs adaptive: 0 higher, 0 lower |
| task type | readmission | 3 | 0.67 (2/3 runs; solved 2/3) | 1.00 (3/3 runs; solved 3/3) | 1.00 (3/3 runs; solved 3/3) | 1.00 (3/3 runs; solved 3/3) | single vs single-notes: 0 higher, 1 lower; single vs fixed: 0 higher, 1 lower; single vs adaptive: 0 higher, 1 lower; single-notes vs fixed: 0 higher, 0 lower; single-notes vs adaptive: 0 higher, 0 lower; fixed vs adaptive: 0 higher, 0 lower |
| the guide's worked example | does not | 15 | 0.53 (8/15 runs; solved 8/15) | 0.73 (11/15 runs; solved 11/15) | 0.47 (7/15 runs; solved 7/15) | 0.47 (7/15 runs; solved 7/15) | single vs single-notes: 0 higher, 3 lower; single vs fixed: 2 higher, 1 lower; single vs adaptive: 2 higher, 1 lower; single-notes vs fixed: 4 higher, 0 lower; single-notes vs adaptive: 4 higher, 0 lower; fixed vs adaptive: 1 higher, 1 lower |
| changed after the first pass | definition changed | 6 | 0.33 (2/6 runs; solved 2/6) | 0.83 (5/6 runs; solved 5/6) | 0.50 (3/6 runs; solved 3/6) | 0.50 (3/6 runs; solved 3/6) | single vs single-notes: 0 higher, 3 lower; single vs fixed: 0 higher, 1 lower; single vs adaptive: 0 higher, 1 lower; single-notes vs fixed: 2 higher, 0 lower; single-notes vs adaptive: 2 higher, 0 lower; fixed vs adaptive: 0 higher, 0 lower |
| changed after the first pass | definition not changed | 9 | 0.67 (6/9 runs; solved 6/9) | 0.67 (6/9 runs; solved 6/9) | 0.44 (4/9 runs; solved 4/9) | 0.44 (4/9 runs; solved 4/9) | single vs single-notes: 0 higher, 0 lower; single vs fixed: 2 higher, 0 lower; single vs adaptive: 2 higher, 0 lower; single-notes vs fixed: 2 higher, 0 lower; single-notes vs adaptive: 2 higher, 0 lower; fixed vs adaptive: 1 higher, 1 lower |
| reference on the demo data | at least 20 rows, at least 3 of each label | 9 | 0.44 (4/9 runs; solved 4/9) | 0.56 (5/9 runs; solved 5/9) | 0.56 (5/9 runs; solved 5/9) | 0.56 (5/9 runs; solved 5/9) | single vs single-notes: 0 higher, 1 lower; single vs fixed: 0 higher, 1 lower; single vs adaptive: 0 higher, 1 lower; single-notes vs fixed: 0 higher, 0 lower; single-notes vs adaptive: 0 higher, 0 lower; fixed vs adaptive: 0 higher, 0 lower |
| reference on the demo data | smaller | 6 | 0.67 (4/6 runs; solved 4/6) | 1.00 (6/6 runs; solved 6/6) | 0.33 (2/6 runs; solved 2/6) | 0.33 (2/6 runs; solved 2/6) | single vs single-notes: 0 higher, 2 lower; single vs fixed: 2 higher, 0 lower; single vs adaptive: 2 higher, 0 lower; single-notes vs fixed: 4 higher, 0 lower; single-notes vs adaptive: 4 higher, 0 lower; fixed vs adaptive: 1 higher, 1 lower |

Per system: the mean over tasks of the share of correct runs, the correct runs, and the tasks solved (right in most runs).

### Per must-ask decision

| Answer | System | Run × decision | Received (any carrying key) | Correct on the hidden patients that show it | Received & correct / received & wrong / not received & correct / not received & wrong |
|---|---|---|---|---|---|
| default | single | 11 | 9/11 | 11/11 | 9 / 0 / 2 / 0 |
| default | single-notes | 11 | 10/11 | 11/11 | 10 / 0 / 1 / 0 |
| default | fixed | 11 | 9/11 | 10/11 | 8 / 1 / 2 / 0 |
| default | adaptive | 11 | 11/11 | 11/11 | 11 / 0 / 0 / 0 |
| non-default | single | 13 | 6/13 | 5/13 | 5 / 1 / 0 / 7 |
| non-default | single-notes | 13 | 12/13 | 12/13 | 12 / 0 / 0 / 1 |
| non-default | fixed | 13 | 9/13 | 7/13 | 7 / 2 / 0 / 4 |
| non-default | adaptive | 13 | 12/13 | 12/13 | 12 / 0 / 0 / 1 |

24 must-ask decisions. A hidden patient shows a decision when `reference.yaml` and `alternatives/<key>.yaml` give it different rows; a decision no hidden patient shows has no correct value.

## Other metrics of the brief

| System | Audit agreement (reference on the auditor's patients) | Repaired / wrong before | Regressed / right before | Row overlap with the reference (Jaccard) | Latency p50 / p90 (s) | $ list per run / total |
|---|---|---|---|---|---|---|
| single | 0.96 (n=15) | 1/8 | 0/7 | 0.95 (n=15) | 1 / 1 | 0.36 / 5.45 |
| single-notes | 0.91 (n=15) | 3/7 | 0/8 | 0.99 (n=15) | 1 / 1 | 0.45 / 6.81 |
| fixed | 0.93 (n=15) | 0/8 | 0/7 | 0.99 (n=14), 1 withheld | 30 / 61 | 0.39 / 5.86 |
| adaptive | 0.99 (n=15) | 0/8 | 0/7 | 0.98 (n=14), 1 withheld | 27 / 53 | 0.30 / 4.51 |

Row overlap: the rows on full MIMIC-IV (the folder is scored on the full data). It is withheld for a run when a count of its comparison with the reference (rows or keys both have, only one has, or with another label) or of its config (rows, subjects, positives, negatives, in all or in a split) is from 1 to 9, or of a comparison linked to it (the same config in another task, or the same rows), and the scores file then gives none of its counts and indices (analysis plan §3); the mean is over the other runs.

## Demo preview against the full data

| System | Status on the demo data | Full data: correct | Full data: runs but wrong | Full data: failed |
|---|---|---|---|---|
| single | correct | 8 | 0 | 0 |
| single | runs_but_wrong | 0 | 7 | 0 |
| single | failed | 0 | 0 | 0 |
| single-notes | correct | 11 | 1 | 0 |
| single-notes | runs_but_wrong | 0 | 3 | 0 |
| single-notes | failed | 0 | 0 | 0 |
| fixed | correct | 7 | 2 | 0 |
| fixed | runs_but_wrong | 0 | 6 | 0 |
| fixed | failed | 0 | 0 | 0 |
| adaptive | correct | 7 | 4 | 0 |
| adaptive | runs_but_wrong | 0 | 4 | 0 |
| adaptive | failed | 0 | 0 | 0 |

Status on the demo data: on the 100 demo patients and the hidden patients; on the full data: on full MIMIC-IV and the hidden patients. This is the only table with a demo-based status (analysis plan §11). Among the runs the demo data call correct, correct on the full data: single 8/8; single-notes 11/12; fixed 7/9; adaptive 7/11.

## Overlap on the full data

| System | Runs but wrong | Jaccard of the rows (median) | Jaccard of the keys (median) | Same label on shared keys (median) | Rows only the reference has: 0 / 10-99 / 100-999 / 1000 or more / withheld | Rows only the config has: 0 / 10-99 / 100-999 / 1000 or more / withheld |
|---|---|---|---|---|---|---|
| single | 7 | 0.969 (0 of 7 at 0.99 or above) | 0.977 (2 of 7 at 0.99 or above) | 0.998 (4 of 7 at 0.99 or above) | 3 / 1 / 0 / 3 / 0 | 2 / 2 / 3 / 0 / 0 |
| single-notes | 4 | 0.954 (2 of 4 at 0.99 or above) | 0.998 (4 of 4 at 0.99 or above) | 0.977 (2 of 4 at 0.99 or above) | 3 / 0 / 0 / 1 / 0 | 1 / 2 / 1 / 0 / 0 |
| fixed | 8 | 0.992 (4 of 7 at 0.99 or above) | 0.996 (5 of 7 at 0.99 or above) | 1.000 (6 of 7 at 0.99 or above) | 5 / 0 / 1 / 1 / 1 | 2 / 1 / 4 / 0 / 1 |
| adaptive | 8 | 0.998 (5 of 7 at 0.99 or above) | 0.999 (6 of 7 at 0.99 or above) | 1.000 (6 of 7 at 0.99 or above) | 2 / 3 / 0 / 2 / 1 | 4 / 2 / 1 / 0 / 1 |

For the runs that run but are wrong on the full data. Keys are patient and prediction time; no count from 1 to 9 leaves the cluster, nor what would narrow it (analysis plan §3).
Withheld: single 0 of 7, single-notes 0 of 4, fixed 1 of 8, adaptive 1 of 8 runs, because a count of its comparison with the reference (rows or keys both have, only one has, or with another label) or of its config (rows, subjects, positives, negatives, in all or in a split) is from 1 to 9, or of a comparison linked to it (the same config in another task, or the same rows), and the scores file then gives none of its counts and indices (analysis plan §3). The medians and the runs at 0.99 or above are over the other runs.
