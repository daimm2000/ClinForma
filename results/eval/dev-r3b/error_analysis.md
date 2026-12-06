DEMO PREVIEW, not a result: correctness here is on the 100 demo patients and the hidden patients, not on full MIMIC-IV (analysis plan §3).

## Errors: dev-r3b

One category per wrong run, from the decision points its failing hidden patients stand for: the must-ask decisions they show, and their tags for the other decisions (`python -m clinforma.eval.errors`).

| System | Wrong runs | missed_question | asked_unmatched | answer_not_applied | settled_wrong | demo_only |
|---|---|---|---|---|---|---|
| adaptive | 9 | 3 | 1 | 3 | 1 | 1 |
| fixed | 6 | 2 | 0 | 1 | 2 | 1 |
| single | 9 | 4 | 0 | 2 | 2 | 1 |

- `missed_question`: a decision the request left open got no answer, and every question the run asked was matched to another decision (or it asked none)
- `asked_unmatched`: a decision the request left open got no answer, and the run asked at least one question that matched no decision of the hidden spec (what that question was about is not judged)
- `answer_not_applied`: the run got the decision's answer, but the config does not follow it
- `settled_wrong`: a decision the request settled (or the usual one) is wrong in the config
- `demo_only`: every hidden patient passes, but the demo rows differ (code sets or criteria)

Failing decision points (runs in which a hidden patient that stands for the key fails):

| Decision point | Cause | Runs |
|---|---|---|
| `cohort.inclusion.bicarbonate_measured` | settled_wrong | 5 |
| `cohort.sampling` | answer_not_applied | 4 |
| `codes.bicarbonate` | settled_wrong | 3 |
| `codes.bicarbonate.threshold` | answer_not_applied | 3 |
| `codes.platelets` | settled_wrong | 3 |
| `codes.platelets.threshold` | answer_not_applied | 3 |
| `timing.gap` | settled_wrong | 3 |
| `cohort.exclusion.dead_at_discharge` | missed_question | 2 |
| `cohort.exclusion.ended_within_48h` | settled_wrong | 2 |
| `cohort.exclusion.prior_thrombocytopenia` | missed_question | 2 |
| `cohort.inclusion.minimum_icu_stay` | missed_question | 2 |
| `outcome.event` | answer_not_applied | 2 |
| `codes.bicarbonate` | answer_not_applied | 1 |
| `codes.bicarbonate.threshold` | settled_wrong | 1 |
| `codes.death` | settled_wrong | 1 |
| `cohort.exclusion.early_readmission` | settled_wrong | 1 |
| `cohort.inclusion.ckd` | missed_question | 1 |
| `cohort.inclusion.platelets_measured` | settled_wrong | 1 |
| `cohort.sampling` | missed_question | 1 |
| `outcome.boundary` | asked_unmatched | 1 |
| `outcome.event` | missed_question | 1 |
| `timing.gap` | missed_question | 1 |

| System | Task | Run | Category | Failing decision points |
|---|---|---|---|---|
| adaptive | md_lab_acidosis | 0 | answer_not_applied | `codes.bicarbonate` (settled_wrong), `codes.bicarbonate.threshold` (answer_not_applied), `cohort.inclusion.bicarbonate_measured` (settled_wrong) |
| adaptive | md_lab_acidosis_full | 0 | answer_not_applied | `codes.bicarbonate` (answer_not_applied), `codes.bicarbonate.threshold` (settled_wrong), `cohort.inclusion.bicarbonate_measured` (settled_wrong) |
| adaptive | md_lab_thrombocytopenia | 0 | missed_question | `codes.platelets` (settled_wrong, shared), `codes.platelets.threshold` (answer_not_applied, shared), `cohort.exclusion.prior_thrombocytopenia` (missed_question, shared), `cohort.sampling` (answer_not_applied, shared) |
| adaptive | md_mort_hosp_48h | 0 | answer_not_applied | `cohort.exclusion.ended_within_48h` (settled_wrong, shared), `cohort.sampling` (answer_not_applied, shared) |
| adaptive | md_pdmort_32d | 0 | missed_question | `cohort.exclusion.dead_at_discharge` (missed_question, shared), `outcome.event` (answer_not_applied, shared) |
| adaptive | md_pdmort_32d_full | 0 | demo_only | - |
| adaptive | md_readm_icu_same_stay | 0 | missed_question | `cohort.inclusion.minimum_icu_stay` (missed_question) |
| adaptive | md_readm_icu_same_stay_full | 0 | settled_wrong | `timing.gap` (settled_wrong) |
| adaptive | readmission_30d_plain | 0 | asked_unmatched | `cohort.sampling` (answer_not_applied, shared), `outcome.boundary` (asked_unmatched, shared) |
| fixed | md_lab_acidosis | 0 | answer_not_applied | `codes.bicarbonate` (settled_wrong), `codes.bicarbonate.threshold` (answer_not_applied) |
| fixed | md_lab_acidosis_full | 0 | settled_wrong | `cohort.inclusion.bicarbonate_measured` (settled_wrong) |
| fixed | md_lab_thrombocytopenia | 0 | missed_question | `codes.platelets` (settled_wrong, shared), `codes.platelets.threshold` (answer_not_applied, shared), `cohort.exclusion.prior_thrombocytopenia` (missed_question, shared), `cohort.sampling` (answer_not_applied, shared) |
| fixed | md_pdmort_32d | 0 | missed_question | `cohort.exclusion.dead_at_discharge` (missed_question, shared), `outcome.event` (answer_not_applied, shared) |
| fixed | md_pdmort_32d_full | 0 | demo_only | - |
| fixed | md_readm_icu_same_stay_full | 0 | settled_wrong | `timing.gap` (settled_wrong) |
| single | md_lab_acidosis | 0 | answer_not_applied | `codes.bicarbonate` (settled_wrong), `codes.bicarbonate.threshold` (answer_not_applied), `cohort.inclusion.bicarbonate_measured` (settled_wrong) |
| single | md_lab_acidosis_full | 0 | settled_wrong | `cohort.inclusion.bicarbonate_measured` (settled_wrong) |
| single | md_lab_thrombocytopenia | 0 | answer_not_applied | `codes.platelets` (settled_wrong, shared), `codes.platelets.threshold` (answer_not_applied, shared), `cohort.inclusion.platelets_measured` (settled_wrong) |
| single | md_mort_hosp_48h | 0 | missed_question | `codes.death` (settled_wrong, shared), `cohort.exclusion.ended_within_48h` (settled_wrong), `outcome.event` (missed_question, shared) |
| single | md_pdmort_32d | 0 | demo_only | - |
| single | md_readm_ckd_30d | 0 | missed_question | `cohort.exclusion.early_readmission` (settled_wrong, shared), `cohort.inclusion.ckd` (missed_question), `timing.gap` (missed_question, shared) |
| single | md_readm_icu_same_stay | 0 | missed_question | `cohort.inclusion.minimum_icu_stay` (missed_question) |
| single | md_readm_icu_same_stay_full | 0 | settled_wrong | `timing.gap` (settled_wrong) |
| single | readmission_30d_plain | 0 | missed_question | `cohort.sampling` (missed_question) |

Runs: The runs that confirm counts (analysis plan §2, §9): R = 1 (largest R whose cells are all settled).
