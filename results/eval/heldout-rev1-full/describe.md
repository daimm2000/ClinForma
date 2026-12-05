# Descriptive tables: heldout-rev1-full

45 runs counted, as confirm counts them, from 45 score rows; systems: single, fixed, adaptive. Counts only; no test is made here (docs/analysis_plan.md §11). Held-out batch: aggregate tables only; no task is named and no value is given per task. The per-task tables (the routing per task of plan §11, and the tasks behind the counts here) are for Howie's eyes only: `--per-task` writes them into describe_tasks.md.

- The runs that confirm counts (analysis plan §2, §9): R = 1 (largest R whose cells are all settled).

## Outcome

| System | Runs | Correct | Runs but wrong | Failed | Stopped | Silent | Untested | No saved state |
|---|---|---|---|---|---|---|---|---|
| single | 15 | 8 | 7 | 0 | finish 15 | 6 | 1 (1 wrong) | 0 |
| fixed | 15 | 6 | 8 | 1 | audit_pass 11, error 1, repair_cap 3 | 7 | n/a | 0 |
| adaptive | 15 | 7 | 8 | 0 | audit_pass 15 | 8 | n/a | 0 |

Silent: the final config runs, is wrong, and its last check passed every audit patient (the auditor's last report; for the single agent the last self-test of its final config). Untested (single agent): the run never tested its final config; such a run is listed here and is never silent. A run that ended in a system failure is failed and not correct here and in every table below, whatever its config earned (analysis plan §9); fixed: 1.


## The auditor as a gate

| System | Check | Checked runs | Before correct → final correct / wrong / failed | Before wrong → final correct / wrong / failed | Before failed → final correct / wrong / failed | Repaired | Regressed | Wrong final configs that passed the check | Correct final configs that ran into the repair cap | Never checked (own row) |
|---|---|---|---|---|---|---|---|---|---|---|
| single | self-test | 15 | 7 / 0 / 0 | 1 / 7 / 0 | 0 / 0 / 0 | 1 | 0 | 6/7 | 0/8 | 0 |
| fixed | audit | 14 | 6 / 0 / 0 | 0 / 8 / 0 | 0 / 0 / 0 | 0 | 0 | 7/8 | 2/6 | 1 |
| adaptive | audit | 15 | 7 / 0 / 0 | 0 / 8 / 0 | 0 / 0 / 0 | 0 | 0 | 8/8 | 0/7 | 0 |

The self-test rows run from the single agent's first self-tested config to its final config. A wrong final config passed the check when its last check passed every audit patient (for the single agent: the last self-test of the final config itself; a final config it never tested did not pass). Runs never audited or self-tested are counted in the last column only.

## Clarification

| System | Runs | Must-ask answers received (key-matched), any carrying key | ... under the must-ask key alone | Decisions asked about (by example patient) | Unscorable questions in these runs |
|---|---|---|---|---|---|
| single | 10 | 61.7% (10 tasks) | 61.7% (10 tasks) | 50.0% (10 tasks) | 3 |
| fixed | 10 | 75.0% (10 tasks) | 66.7% (10 tasks) | 43.3% (10 tasks) | 7 |
| adaptive | 10 | 96.7% (10 tasks) | 91.7% (10 tasks) | 55.0% (10 tasks) | 8 |

As in confirm.md: the mean over underspecified tasks of the per-task mean (plan §6), over the runs that have a key-matched recall, on the tasks where every system has one: the tasks and runs of H2 (§4, §5); run indices 0 to 0 (largest R whose cells are all settled), the task and run index pairs that every system has.

| System | Runs (underspecified) | Questions per run | Runs (fully specified) | Questions per run | Must-ask answers received (key-matched), any carrying key, mean per run | ... under the must-ask key alone, mean per run | Questions under an unmatched key | Must-ask answers received only through a carrying key | Precision (descriptive) | Rejected questions |
|---|---|---|---|---|---|---|---|---|---|---|
| single | 10 | 1.9 (n=10) | 5 | 0.0 (n=5) | 0.62 (n=10) | 0.62 (n=10) | 1 of 19 | 0 | 0.77 (n=10) | 1 |
| fixed | 10 | 3.0 (n=10) | 5 | 0.2 (n=5) | 0.75 (n=10) | 0.67 (n=10) | 7 of 31 | 2 | 0.55 (n=11) | 0 |
| adaptive | 10 | 3.4 (n=10) | 5 | 0.2 (n=5) | 0.97 (n=10) | 0.92 (n=10) | 7 of 35 | 1 | 0.66 (n=11) | 0 |

| System | Decisions asked about (by example patient), mean per run | ... with unscorable questions counted as for H2 (plan §5), mean per run | Unscorable questions, every scored run | Questions under a must-ask key whose patient has a row and does not cover it | Correct runs that received a must-ask answer only through questions that did not cover it | S2a: wrong runs possibly lost | S2b: correct runs possibly won (non-default answer) | Runs not in coverage.jsonl |
|---|---|---|---|---|---|---|---|---|
| single | 0.50 (n=10) | 0.55 (n=10) | 3 | 4 | 2 | 0 | 1 | 0 |
| fixed | 0.43 (n=10) | 0.43 (n=10) | 7 | 6 | 1 | 0 | 1 | 0 |
| adaptive | 0.55 (n=10) | 0.55 (n=10) | 8 | 6 | 2 | 0 | 2 | 0 |

Received is read from the logged answers: the answer contains the decision's sentence (plan §3). The columns marked per run are means over the runs on underspecified tasks, and every scored run is counted in the other columns: descriptive figures beside the measures above, which the analysis uses.

## Cost

| System | Token measure | Tokens per run, median / mean | Specialist calls (mean) | All other calls (mean) | Specialist share | Specialists called per task, mean (min–max) | Model s / wall-clock s (mean) | Calls (mean) | $ list per run / total | Runs at the token cap | Runs without a call |
|---|---|---|---|---|---|---|---|---|---|---|---|
| single | spent | 212k / 209k | 0k | 209k | 0% | 0.0 (0.0–0.0) | 83 / 84 | 7.2 | 0.37 / 5.53 | 0 | 0 |
| fixed | spent | 157k / 161k | 94k | 68k | 58% | 4.7 (0.0–5.0) | 108 / 98 | 12.5 | 0.32 / 4.74 | 0 | 0 |
| adaptive | spent | 117k / 120k | 50k | 70k | 42% | 1.3 (1.0–2.0) | 99 / 66 | 8.3 | 0.26 / 3.83 | 0 | 0 |

Token measure `spent`: the plan's measure (§3), without the replies the run's cache returned for a request the same run had already made; `metered`: every reply as metered (rows scored before the split per role existed). Model seconds, calls and dollars leave out the same replays. Model seconds add up the model calls, which run in parallel in the adaptive graph's proposals and in sequence in the fixed workflow.

## Routing (adaptive runs)

- adaptive: over 15 runs, profile-runs in both sets 15, selected only 5, mapped only 0
- 15 tasks; tasks whose runs disagree: 0; tasks without clinical areas in `tasks.yaml`: 0; areas that map to no profile: 10

The routing per task names held-out tasks: `--per-task` writes it into describe_tasks.md, for Howie's eyes only. An area is lower-cased, underscores and hyphens are read as spaces, and it maps to a profile when it equals one of the profile's terms (plan §11). The table compares two vocabularies; it does not say whether a choice was right.

## Groups

| Grouping | Group | Tasks | single | fixed | adaptive | Differing tasks per pair (first system higher, lower) |
|---|---|---|---|---|---|---|
| specification | fully specified | 5 | 1.00 (5/5 runs; solved 5/5) | 0.80 (4/5 runs; solved 4/5) | 0.80 (4/5 runs; solved 4/5) | single vs fixed: 1 higher, 0 lower; single vs adaptive: 1 higher, 0 lower; fixed vs adaptive: 1 higher, 1 lower |
| specification | underspecified | 10 | 0.30 (3/10 runs; solved 3/10) | 0.20 (2/10 runs; solved 2/10) | 0.30 (3/10 runs; solved 3/10) | single vs fixed: 2 higher, 1 lower; single vs adaptive: 2 higher, 2 lower; fixed vs adaptive: 0 higher, 1 lower |
| task type | abnormal_lab | 3 | 1.00 (3/3 runs; solved 3/3) | 0.33 (1/3 runs; solved 1/3) | 0.00 (0/3 runs; solved 0/3) | single vs fixed: 2 higher, 0 lower; single vs adaptive: 3 higher, 0 lower; fixed vs adaptive: 1 higher, 0 lower |
| task type | icu_stay | 3 | 0.33 (1/3 runs; solved 1/3) | 0.33 (1/3 runs; solved 1/3) | 0.33 (1/3 runs; solved 1/3) | single vs fixed: 0 higher, 0 lower; single vs adaptive: 0 higher, 0 lower; fixed vs adaptive: 0 higher, 0 lower |
| task type | mortality | 3 | 0.33 (1/3 runs; solved 1/3) | 0.33 (1/3 runs; solved 1/3) | 0.33 (1/3 runs; solved 1/3) | single vs fixed: 0 higher, 0 lower; single vs adaptive: 0 higher, 0 lower; fixed vs adaptive: 0 higher, 0 lower |
| task type | post_discharge_mortality | 3 | 0.33 (1/3 runs; solved 1/3) | 0.33 (1/3 runs; solved 1/3) | 0.67 (2/3 runs; solved 2/3) | single vs fixed: 0 higher, 0 lower; single vs adaptive: 0 higher, 1 lower; fixed vs adaptive: 0 higher, 1 lower |
| task type | readmission | 3 | 0.67 (2/3 runs; solved 2/3) | 0.67 (2/3 runs; solved 2/3) | 1.00 (3/3 runs; solved 3/3) | single vs fixed: 1 higher, 1 lower; single vs adaptive: 0 higher, 1 lower; fixed vs adaptive: 0 higher, 1 lower |
| the guide's worked example | does not | 15 | 0.53 (8/15 runs; solved 8/15) | 0.40 (6/15 runs; solved 6/15) | 0.47 (7/15 runs; solved 7/15) | single vs fixed: 3 higher, 1 lower; single vs adaptive: 3 higher, 2 lower; fixed vs adaptive: 1 higher, 2 lower |
| changed after the first pass | definition changed | 6 | 0.33 (2/6 runs; solved 2/6) | 0.33 (2/6 runs; solved 2/6) | 0.67 (4/6 runs; solved 4/6) | single vs fixed: 1 higher, 1 lower; single vs adaptive: 0 higher, 2 lower; fixed vs adaptive: 0 higher, 2 lower |
| changed after the first pass | definition not changed | 9 | 0.67 (6/9 runs; solved 6/9) | 0.44 (4/9 runs; solved 4/9) | 0.33 (3/9 runs; solved 3/9) | single vs fixed: 2 higher, 0 lower; single vs adaptive: 3 higher, 0 lower; fixed vs adaptive: 1 higher, 0 lower |
| reference on the demo data | at least 20 rows, at least 3 of each label | 9 | 0.44 (4/9 runs; solved 4/9) | 0.44 (4/9 runs; solved 4/9) | 0.56 (5/9 runs; solved 5/9) | single vs fixed: 1 higher, 1 lower; single vs adaptive: 0 higher, 1 lower; fixed vs adaptive: 0 higher, 1 lower |
| reference on the demo data | smaller | 6 | 0.67 (4/6 runs; solved 4/6) | 0.33 (2/6 runs; solved 2/6) | 0.33 (2/6 runs; solved 2/6) | single vs fixed: 2 higher, 0 lower; single vs adaptive: 3 higher, 1 lower; fixed vs adaptive: 1 higher, 1 lower |

Per system: the mean over tasks of the share of correct runs, the correct runs, and the tasks solved (right in most runs).

### Per must-ask decision

| Answer | System | Run × decision | Received (any carrying key) | Correct on the hidden patients that show it | Received & correct / received & wrong / not received & correct / not received & wrong |
|---|---|---|---|---|---|
| default | single | 11 | 9/11 | 11/11 | 9 / 0 / 2 / 0 |
| default | fixed | 11 | 9/11 | 11/11 | 9 / 0 / 2 / 0 |
| default | adaptive | 11 | 11/11 | 11/11 | 11 / 0 / 0 / 0 |
| non-default | single | 13 | 6/13 | 5/13 | 5 / 1 / 0 / 7 |
| non-default | fixed | 13 | 9/13 | 7/13 | 7 / 2 / 0 / 4 |
| non-default | adaptive | 13 | 12/13 | 11/13 | 11 / 1 / 0 / 1 |

24 must-ask decisions. A hidden patient shows a decision when `reference.yaml` and `alternatives/<key>.yaml` give it different rows; a decision no hidden patient shows has no correct value.

## Other metrics of the brief

| System | Audit agreement (reference on the auditor's patients) | Repaired / wrong before | Regressed / right before | Row overlap with the reference (Jaccard) | Latency p50 / p90 (s) | $ list per run / total |
|---|---|---|---|---|---|---|
| single | 0.96 (n=15) | 1/8 | 0/7 | 0.95 (n=15) | 82 / 119 | 0.37 / 5.53 |
| fixed | 0.93 (n=14), 1 not recorded | 0/8 | 0/6 | 0.99 (n=12), 2 withheld | 88 / 144 | 0.32 / 4.74 |
| adaptive | 0.99 (n=15) | 0/8 | 0/7 | 0.96 (n=14), 1 withheld | 69 / 85 | 0.26 / 3.83 |

Row overlap: the rows on full MIMIC-IV (the folder is scored on the full data). It is withheld for a run when a count of its comparison with the reference (rows or keys both have, only one has, or with another label) or of its config (rows, subjects, positives, negatives, in all or in a split) is from 1 to 9, or of a comparison linked to it (the same config in another task, or the same rows), and the scores file then gives none of its counts and indices (analysis plan §3); the mean is over the other runs.

## Demo preview against the full data

| System | Status on the demo data | Full data: correct | Full data: runs but wrong | Full data: failed |
|---|---|---|---|---|
| single | correct | 8 | 0 | 0 |
| single | runs_but_wrong | 0 | 7 | 0 |
| single | failed | 0 | 0 | 0 |
| fixed | correct | 6 | 3 | 0 |
| fixed | runs_but_wrong | 0 | 5 | 0 |
| fixed | failed | 0 | 0 | 1 |
| adaptive | correct | 7 | 4 | 0 |
| adaptive | runs_but_wrong | 0 | 4 | 0 |
| adaptive | failed | 0 | 0 | 0 |

Status on the demo data: on the 100 demo patients and the hidden patients; on the full data: on full MIMIC-IV and the hidden patients. This is the only table with a demo-based status (analysis plan §11). Among the runs the demo data call correct, correct on the full data: single 8/8; fixed 6/9; adaptive 7/11.

## Overlap on the full data

| System | Runs but wrong | Jaccard of the rows (median) | Jaccard of the keys (median) | Same label on shared keys (median) | Rows only the reference has: 0 / 10-99 / 100-999 / 1000 or more / withheld | Rows only the config has: 0 / 10-99 / 100-999 / 1000 or more / withheld |
|---|---|---|---|---|---|---|
| single | 7 | 0.969 (0 of 7 at 0.99 or above) | 0.977 (2 of 7 at 0.99 or above) | 0.998 (4 of 7 at 0.99 or above) | 3 / 1 / 0 / 3 / 0 | 2 / 2 / 3 / 0 / 0 |
| fixed | 8 | 0.995 (4 of 6 at 0.99 or above) | 0.995 (4 of 6 at 0.99 or above) | 1.000 (6 of 6 at 0.99 or above) | 5 / 0 / 0 / 1 / 2 | 1 / 1 / 4 / 0 / 2 |
| adaptive | 8 | 0.931 (3 of 7 at 0.99 or above) | 0.999 (4 of 7 at 0.99 or above) | 0.999 (6 of 7 at 0.99 or above) | 2 / 2 / 1 / 2 / 1 | 3 / 2 / 1 / 1 / 1 |

For the runs that run but are wrong on the full data. Keys are patient and prediction time; no count from 1 to 9 leaves the cluster, nor what would narrow it (analysis plan §3).
Withheld: single 0 of 7, fixed 2 of 8, adaptive 1 of 8 runs, because a count of its comparison with the reference (rows or keys both have, only one has, or with another label) or of its config (rows, subjects, positives, negatives, in all or in a split) is from 1 to 9, or of a comparison linked to it (the same config in another task, or the same rows), and the scores file then gives none of its counts and indices (analysis plan §3). The medians and the runs at 0.99 or above are over the other runs.
