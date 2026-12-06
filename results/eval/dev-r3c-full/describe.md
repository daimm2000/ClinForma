# Descriptive tables: dev-r3c-full

45 runs counted, as confirm counts them, from 45 score rows; systems: single, fixed, adaptive. Counts only; no test is made here (docs/analysis_plan.md §11).

- The runs that confirm counts (analysis plan §2, §9): R = 1 (largest R whose cells are all settled).

## Outcome

| System | Runs | Correct | Runs but wrong | Failed | Stopped | Silent | Untested | No saved state |
|---|---|---|---|---|---|---|---|---|
| single | 15 | 3 | 12 | 0 | finish 15 | 10 | 1 (1 wrong) | 0 |
| fixed | 15 | 2 | 13 | 0 | audit_pass 15 | 13 | n/a | 0 |
| adaptive | 15 | 3 | 12 | 0 | audit_pass 15 | 12 | n/a | 0 |

Silent: the final config runs, is wrong, and its last check passed every audit patient (the auditor's last report; for the single agent the last self-test of its final config). Untested (single agent): the run never tested its final config; such a run is listed here and is never silent. A run that ended in a system failure is failed and not correct here and in every table below, whatever its config earned (analysis plan §9).

- single, silent: md_lab_acidosis r0; md_lab_acidosis_full r0; md_mort_hosp_48h r0; md_pdmort_32d r0; md_readm_cad_30d r0; md_readm_ckd_30d r0; md_readm_icu_same_stay r0; md_readm_icu_same_stay_full r0; meds_dev_mortality_in_icu r0; readmission_30d_plain r0
- single, untested: meds_dev_hyponatremia r0 (runs_but_wrong)
- fixed, silent: md_icu_transfer_24h r0; md_lab_acidosis r0; md_lab_acidosis_full r0; md_lab_thrombocytopenia r0; md_mort_hosp_48h r0; md_pdmort_32d r0; md_pdmort_32d_full r0; md_readm_cad_30d r0; md_readm_icu_same_stay r0; md_readm_icu_same_stay_full r0; meds_dev_hyponatremia r0; meds_dev_mortality_in_icu r0; md_readm_ckd_30d r0
- adaptive, silent: md_lab_acidosis r0; md_lab_acidosis_full r0; md_lab_thrombocytopenia r0; md_mort_hosp_48h r0; md_pdmort_32d r0; md_pdmort_32d_full r0; md_readm_cad_30d r0; md_readm_ckd_30d r0; md_readm_icu_same_stay r0; md_readm_icu_same_stay_full r0; meds_dev_hyponatremia r0; meds_dev_mortality_in_icu r0

## The auditor as a gate

| System | Check | Checked runs | Before correct → final correct / wrong / failed | Before wrong → final correct / wrong / failed | Before failed → final correct / wrong / failed | Repaired | Regressed | Wrong final configs that passed the check | Correct final configs that ran into the repair cap | Never checked (own row) |
|---|---|---|---|---|---|---|---|---|---|---|
| single | self-test | 15 | 2 / 0 / 0 | 1 / 12 / 0 | 0 / 0 / 0 | 1 | 0 | 10/12 | 0/3 | 0 |
| fixed | audit | 15 | 2 / 0 / 0 | 0 / 13 / 0 | 0 / 0 / 0 | 0 | 0 | 13/13 | 0/2 | 0 |
| adaptive | audit | 15 | 3 / 0 / 0 | 0 / 12 / 0 | 0 / 0 / 0 | 0 | 0 | 12/12 | 0/3 | 0 |

The self-test rows run from the single agent's first self-tested config to its final config. A wrong final config passed the check when its last check passed every audit patient (for the single agent: the last self-test of the final config itself; a final config it never tested did not pass). Runs never audited or self-tested are counted in the last column only.

## Clarification

| System | Runs | Must-ask answers received (key-matched), any carrying key | ... under the must-ask key alone | Decisions asked about (by example patient) | Unscorable questions in these runs |
|---|---|---|---|---|---|
| single | 12 | 63.9% (12 tasks) | 56.9% (12 tasks) | 52.8% (12 tasks) | 6 |
| fixed | 12 | 87.5% (12 tasks) | 80.6% (12 tasks) | 61.1% (12 tasks) | 9 |
| adaptive | 12 | 90.3% (12 tasks) | 83.3% (12 tasks) | 70.8% (12 tasks) | 4 |

As in confirm.md: the mean over underspecified tasks of the per-task mean (plan §6), over the runs that have a key-matched recall, on the tasks where every system has one: the tasks and runs of H2 (§4, §5); run indices 0 to 0 (largest R whose cells are all settled), the task and run index pairs that every system has.

| System | Runs (underspecified) | Questions per run | Runs (fully specified) | Questions per run | Must-ask answers received (key-matched), any carrying key, mean per run | ... under the must-ask key alone, mean per run | Questions under an unmatched key | Must-ask answers received only through a carrying key | Precision (descriptive) | Rejected questions |
|---|---|---|---|---|---|---|---|---|---|---|
| single | 12 | 2.9 (n=12) | 3 | 1.0 (n=3) | 0.64 (n=12) | 0.57 (n=12) | 0 of 38 | 2 | 0.49 (n=13) | 0 |
| fixed | 12 | 3.8 (n=12) | 3 | 2.3 (n=3) | 0.88 (n=12) | 0.81 (n=12) | 4 of 53 | 2 | 0.43 (n=15) | 0 |
| adaptive | 12 | 3.8 (n=12) | 3 | 2.7 (n=3) | 0.90 (n=12) | 0.83 (n=12) | 4 of 54 | 2 | 0.45 (n=15) | 0 |

| System | Decisions asked about (by example patient), mean per run | ... with unscorable questions counted as for H2 (plan §5), mean per run | Unscorable questions, every scored run | Questions under a must-ask key whose patient has a row and does not cover it | Correct runs that received a must-ask answer only through questions that did not cover it | S2a: wrong runs possibly lost | S2b: correct runs possibly won (non-default answer) | Runs not in coverage.jsonl |
|---|---|---|---|---|---|---|---|---|
| single | 0.53 (n=12) | 0.68 (n=12) | 8 | 1 | 0 | 0 | 0 | 0 |
| fixed | 0.61 (n=12) | 0.61 (n=12) | 10 | 4 | 0 | 0 | 0 | 0 |
| adaptive | 0.71 (n=12) | 0.71 (n=12) | 6 | 4 | 0 | 0 | 0 | 0 |

Received is read from the logged answers: the answer contains the decision's sentence (plan §3). The columns marked per run are means over the runs on underspecified tasks, and every scored run is counted in the other columns: descriptive figures beside the measures above, which the analysis uses.

## Cost

| System | Token measure | Tokens per run, median / mean | Specialist calls (mean) | All other calls (mean) | Specialist share | Specialists called per task, mean (min–max) | Model s / wall-clock s (mean) | Calls (mean) | $ list per run / total | Runs at the token cap | Runs without a call |
|---|---|---|---|---|---|---|---|---|---|---|---|
| single | spent | 234k / 246k | 0k | 246k | 0% | 0.0 (0.0–0.0) | 81 / 1 | 8.2 | 0.39 / 5.79 | 0 | 0 |
| fixed | spent | 146k / 152k | 83k | 69k | 54% | 5.0 (5.0–5.0) | 92 / 5 | 11.9 | 0.29 / 4.32 | 0 | 0 |
| adaptive | spent | 107k / 115k | 46k | 70k | 40% | 0.8 (0.0–2.0) | 84 / 9 | 7.7 | 0.24 / 3.64 | 0 | 0 |

Token measure `spent`: the plan's measure (§3), without the replies the run's cache returned for a request the same run had already made; `metered`: every reply as metered (rows scored before the split per role existed). Model seconds, calls and dollars leave out the same replays. Model seconds add up the model calls, which run in parallel in the adaptive graph's proposals and in sequence in the fixed workflow.

## Routing (adaptive runs)

| System | Task | Runs | Mapped from clinical_areas | Selected by triage | Both | Selected only | Mapped only |
|---|---|---|---|---|---|---|---|
| adaptive | hf_readmission_30d | all | cardiology | cardiology | cardiology | – | – |
| adaptive | md_icu_transfer_24h | all | critical_care | critical_care | critical_care | – | – |
| adaptive | md_lab_acidosis | all | critical_care, lab, nephrology | lab | lab | – | critical_care, nephrology |
| adaptive | md_lab_acidosis_full | all | critical_care, lab, nephrology | critical_care, lab | critical_care, lab | – | nephrology |
| adaptive | md_lab_thrombocytopenia | all | critical_care, lab | lab | lab | – | critical_care |
| adaptive | md_mort_hosp_48h | all | – | – | – | – | – |
| adaptive | md_pdmort_32d | all | – | – | – | – | – |
| adaptive | md_pdmort_32d_full | all | – | – | – | – | – |
| adaptive | md_readm_cad_30d | all | cardiology | cardiology | cardiology | – | – |
| adaptive | md_readm_ckd_30d | all | nephrology | nephrology | nephrology | – | – |
| adaptive | md_readm_icu_same_stay | all | critical_care | critical_care | critical_care | – | – |
| adaptive | md_readm_icu_same_stay_full | all | critical_care | critical_care | critical_care | – | – |
| adaptive | meds_dev_hyponatremia | all | lab, nephrology | lab | lab | – | nephrology |
| adaptive | meds_dev_mortality_in_icu | all | critical_care | critical_care | critical_care | – | – |
| adaptive | readmission_30d_plain | all | – | – | – | – | – |

- adaptive: over 15 runs, profile-runs in both sets 12, selected only 0, mapped only 5
- Areas that map to no profile: general medicine, hematology, palliative care

An area is lower-cased, underscores and hyphens are read as spaces, and it maps to a profile when it equals one of the profile's terms (plan §11). The table compares two vocabularies; it does not say whether a choice was right.

## Groups

| Grouping | Group | Tasks | single | fixed | adaptive | Differing tasks per pair (first system higher, lower) |
|---|---|---|---|---|---|---|
| specification | fully specified | 3 | 0.33 (1/3 runs; solved 1/3) | 0.00 (0/3 runs; solved 0/3) | 0.00 (0/3 runs; solved 0/3) | single vs fixed: 1 higher, 0 lower; single vs adaptive: 1 higher, 0 lower; fixed vs adaptive: 0 higher, 0 lower |
| specification | underspecified | 12 | 0.17 (2/12 runs; solved 2/12) | 0.17 (2/12 runs; solved 2/12) | 0.25 (3/12 runs; solved 3/12) | single vs fixed: 1 higher, 1 lower; single vs adaptive: 0 higher, 1 lower; fixed vs adaptive: 0 higher, 1 lower |
| task type | abnormal_lab | 4 | 0.00 (0/4 runs; solved 0/4) | 0.00 (0/4 runs; solved 0/4) | 0.00 (0/4 runs; solved 0/4) | single vs fixed: 0 higher, 0 lower; single vs adaptive: 0 higher, 0 lower; fixed vs adaptive: 0 higher, 0 lower |
| task type | icu_stay | 1 | 1.00 (1/1 runs; solved 1/1) | 0.00 (0/1 runs; solved 0/1) | 1.00 (1/1 runs; solved 1/1) | single vs fixed: 1 higher, 0 lower; single vs adaptive: 0 higher, 0 lower; fixed vs adaptive: 0 higher, 1 lower |
| task type | mortality | 2 | 0.00 (0/2 runs; solved 0/2) | 0.00 (0/2 runs; solved 0/2) | 0.00 (0/2 runs; solved 0/2) | single vs fixed: 0 higher, 0 lower; single vs adaptive: 0 higher, 0 lower; fixed vs adaptive: 0 higher, 0 lower |
| task type | post_discharge_mortality | 2 | 0.50 (1/2 runs; solved 1/2) | 0.00 (0/2 runs; solved 0/2) | 0.00 (0/2 runs; solved 0/2) | single vs fixed: 1 higher, 0 lower; single vs adaptive: 1 higher, 0 lower; fixed vs adaptive: 0 higher, 0 lower |
| task type | readmission | 6 | 0.17 (1/6 runs; solved 1/6) | 0.33 (2/6 runs; solved 2/6) | 0.33 (2/6 runs; solved 2/6) | single vs fixed: 0 higher, 1 lower; single vs adaptive: 0 higher, 1 lower; fixed vs adaptive: 0 higher, 0 lower |
| the guide's worked example | does not | 14 | 0.14 (2/14 runs; solved 2/14) | 0.07 (1/14 runs; solved 1/14) | 0.14 (2/14 runs; solved 2/14) | single vs fixed: 2 higher, 1 lower; single vs adaptive: 1 higher, 1 lower; fixed vs adaptive: 0 higher, 1 lower |
| the guide's worked example | resembles it | 1 | 1.00 (1/1 runs; solved 1/1) | 1.00 (1/1 runs; solved 1/1) | 1.00 (1/1 runs; solved 1/1) | single vs fixed: 0 higher, 0 lower; single vs adaptive: 0 higher, 0 lower; fixed vs adaptive: 0 higher, 0 lower |
| changed after the first pass | definition not changed | 15 | 0.20 (3/15 runs; solved 3/15) | 0.13 (2/15 runs; solved 2/15) | 0.20 (3/15 runs; solved 3/15) | single vs fixed: 2 higher, 1 lower; single vs adaptive: 1 higher, 1 lower; fixed vs adaptive: 0 higher, 1 lower |
| reference on the demo data | at least 20 rows, at least 3 of each label | 15 | 0.20 (3/15 runs; solved 3/15) | 0.13 (2/15 runs; solved 2/15) | 0.20 (3/15 runs; solved 3/15) | single vs fixed: 2 higher, 1 lower; single vs adaptive: 1 higher, 1 lower; fixed vs adaptive: 0 higher, 1 lower |

Per system: the mean over tasks of the share of correct runs, the correct runs, and the tasks solved (right in most runs).

### Per must-ask decision

| Answer | System | Run × decision | Received (any carrying key) | Correct on the hidden patients that show it | Received & correct / received & wrong / not received & correct / not received & wrong |
|---|---|---|---|---|---|
| default | single | 11 | 7/11 | 7/11 | 4 / 3 / 3 / 1 |
| default | fixed | 11 | 9/11 | 9/11 | 7 / 2 / 2 / 0 |
| default | adaptive | 11 | 10/11 | 7/11 | 7 / 3 / 0 / 1 |
| non-default | single | 17 | 11/17 | 12/17 | 10 / 1 / 2 / 4 |
| non-default | fixed | 17 | 15/17 | 15/17 | 15 / 0 / 0 / 2 |
| non-default | adaptive | 17 | 15/17 | 15/17 | 15 / 0 / 0 / 2 |

28 must-ask decisions. A hidden patient shows a decision when `reference.yaml` and `alternatives/<key>.yaml` give it different rows; a decision no hidden patient shows has no correct value.

| Task | Decision | Answer | Hidden patients that show it | single | fixed | adaptive |
|---|---|---|---|---|---|---|
| hf_readmission_30d | `codes.heart_failure` | non-default | 1 | 0/1 received, 1/1 correct | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct |
| hf_readmission_30d | `outcome.boundary` | default | 2 | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct |
| hf_readmission_30d | `outcome.censoring` | non-default | 3 | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct |
| md_icu_transfer_24h | `outcome.censoring` | default | 2 | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct |
| md_icu_transfer_24h | `codes.icu` | default | 2 | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct |
| md_lab_acidosis | `codes.bicarbonate.threshold` | default | 3 | 1/1 received, 0/1 correct | 1/1 received, 0/1 correct | 1/1 received, 0/1 correct |
| md_lab_acidosis | `cohort.inclusion.minimum_stay` | non-default | 5 | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct |
| md_lab_thrombocytopenia | `codes.platelets.threshold` | default | 9 | 1/1 received, 0/1 correct | 1/1 received, 0/1 correct | 1/1 received, 0/1 correct |
| md_lab_thrombocytopenia | `cohort.exclusion.prior_thrombocytopenia` | non-default | 2 | 0/1 received, 1/1 correct | 0/1 received, 0/1 correct | 0/1 received, 0/1 correct |
| md_mort_hosp_48h | `outcome.event` | non-default | 1 | 0/1 received, 0/1 correct | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct |
| md_mort_hosp_48h | `cohort.sampling` | default | 2 | 1/1 received, 0/1 correct | 1/1 received, 1/1 correct | 1/1 received, 0/1 correct |
| md_pdmort_32d | `outcome.window` | non-default | 3 | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct |
| md_pdmort_32d | `cohort.exclusion.dead_at_discharge` | non-default | 1 | 1/1 received, 1/1 correct | 0/1 received, 0/1 correct | 0/1 received, 0/1 correct |
| md_pdmort_32d | `cohort.exclusion.hospice_discharge` | default | 1 | 0/1 received, 1/1 correct | 0/1 received, 1/1 correct | 1/1 received, 1/1 correct |
| md_readm_cad_30d | `codes.coronary_artery_disease` | non-default | 2 | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct |
| md_readm_cad_30d | `outcome.event` | default | 3 | 0/1 received, 1/1 correct | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct |
| md_readm_ckd_30d | `timing.gap` | non-default | 2 | 0/1 received, 0/1 correct | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct |
| md_readm_ckd_30d | `cohort.inclusion.ckd` | non-default | 2 | 0/1 received, 0/1 correct | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct |
| md_readm_icu_same_stay | `timing.gap` | non-default | 5 | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct |
| md_readm_icu_same_stay | `outcome.censoring` | default | 2 | 0/1 received, 1/1 correct | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct |
| md_readm_icu_same_stay | `cohort.inclusion.minimum_icu_stay` | default | 5 | 0/1 received, 0/1 correct | 0/1 received, 1/1 correct | 0/1 received, 0/1 correct |
| meds_dev_hyponatremia | `cohort.exclusion.prior_hyponatremia` | non-default | 3 | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct |
| meds_dev_hyponatremia | `cohort.inclusion.sodium_measured` | non-default | 2 | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct |
| meds_dev_hyponatremia | `codes.sodium` | non-default | 1 | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct |
| meds_dev_mortality_in_icu | `timing.gap` | non-default | 3 | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct |
| meds_dev_mortality_in_icu | `cohort.sampling` | default | 1 | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct |
| readmission_30d_plain | `cohort.sampling` | non-default | 6 | 0/1 received, 0/1 correct | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct |
| readmission_30d_plain | `outcome.boundary` | non-default | 1 | 1/1 received, 0/1 correct | 1/1 received, 1/1 correct | 1/1 received, 1/1 correct |

## Other metrics of the brief

| System | Audit agreement (reference on the auditor's patients) | Repaired / wrong before | Regressed / right before | Row overlap with the reference (Jaccard) | Latency p50 / p90 (s) | $ list per run / total |
|---|---|---|---|---|---|---|
| single | 0.92 (n=15) | 1/13 | 0/2 | 0.86 (n=13), 2 withheld | 1 / 1 | 0.39 / 5.79 |
| fixed | 0.99 (n=15) | 0/13 | 0/2 | 0.95 (n=11), 4 withheld | 1 / 1 | 0.29 / 4.32 |
| adaptive | 0.97 (n=15) | 0/12 | 0/3 | 0.92 (n=12), 3 withheld | 1 / 34 | 0.24 / 3.64 |

Row overlap: the rows on full MIMIC-IV (the folder is scored on the full data). It is withheld for a run when a count of its comparison with the reference (rows or keys both have, only one has, or with another label) or of its config (rows, subjects, positives, negatives, in all or in a split) is from 1 to 9, or of a comparison linked to it (the same config in another task, or the same rows), and the scores file then gives none of its counts and indices (analysis plan §3); the mean is over the other runs.

## Demo preview against the full data

| System | Status on the demo data | Full data: correct | Full data: runs but wrong | Full data: failed |
|---|---|---|---|---|
| single | correct | 3 | 3 | 0 |
| single | runs_but_wrong | 0 | 9 | 0 |
| single | failed | 0 | 0 | 0 |
| fixed | correct | 2 | 7 | 0 |
| fixed | runs_but_wrong | 0 | 6 | 0 |
| fixed | failed | 0 | 0 | 0 |
| adaptive | correct | 3 | 4 | 0 |
| adaptive | runs_but_wrong | 0 | 8 | 0 |
| adaptive | failed | 0 | 0 | 0 |

Status on the demo data: on the 100 demo patients and the hidden patients; on the full data: on full MIMIC-IV and the hidden patients. This is the only table with a demo-based status (analysis plan §11). Among the runs the demo data call correct, correct on the full data: single 3/6; fixed 2/9; adaptive 3/7.

## Overlap on the full data

| System | Runs but wrong | Jaccard of the rows (median) | Jaccard of the keys (median) | Same label on shared keys (median) | Rows only the reference has: 0 / 10-99 / 100-999 / 1000 or more / withheld | Rows only the config has: 0 / 10-99 / 100-999 / 1000 or more / withheld |
|---|---|---|---|---|---|---|
| single | 12 | 0.889 (4 of 10 at 0.99 or above) | 0.892 (5 of 10 at 0.99 or above) | 1.000 (10 of 10 at 0.99 or above) | 1 / 2 / 2 / 5 / 2 | 2 / 1 / 1 / 6 / 2 |
| fixed | 13 | 0.995 (6 of 9 at 0.99 or above) | 0.996 (7 of 9 at 0.99 or above) | 1.000 (9 of 9 at 0.99 or above) | 1 / 2 / 3 / 3 / 4 | 1 / 2 / 2 / 4 / 4 |
| adaptive | 12 | 0.994 (6 of 9 at 0.99 or above) | 0.995 (6 of 9 at 0.99 or above) | 1.000 (9 of 9 at 0.99 or above) | 0 / 2 / 3 / 4 / 3 | 3 / 2 / 0 / 4 / 3 |

For the runs that run but are wrong on the full data. Keys are patient and prediction time; no count from 1 to 9 leaves the cluster, nor what would narrow it (analysis plan §3).
Withheld: single 2 of 12, fixed 4 of 13, adaptive 3 of 12 runs, because a count of its comparison with the reference (rows or keys both have, only one has, or with another label) or of its config (rows, subjects, positives, negatives, in all or in a split) is from 1 to 9, or of a comparison linked to it (the same config in another task, or the same rows), and the scores file then gives none of its counts and indices (analysis plan §3). The medians and the runs at 0.99 or above are over the other runs.
