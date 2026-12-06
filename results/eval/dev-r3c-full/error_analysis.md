## Errors: dev-r3c-full

One category per wrong run, from the decision points its failing hidden patients stand for: the must-ask decisions they show, and their tags for the other decisions (`python -m clinforma.eval.errors`).

The rows hold correctness on full MIMIC-IV and the hidden patients (`fullscore apply`): a run that runs, passes every hidden patient and is wrong is `full_data_only`.

| System | Wrong runs | missed_question | answer_not_applied | settled_wrong | full_data_only |
|---|---|---|---|---|---|
| adaptive | 12 | 3 | 3 | 1 | 5 |
| fixed | 13 | 2 | 1 | 2 | 8 |
| single | 12 | 4 | 2 | 2 | 4 |

- `missed_question`: a decision the request left open got no answer, and every question the run asked was matched to another decision (or it asked none)
- `answer_not_applied`: the run got the decision's answer, but the config does not follow it
- `settled_wrong`: a decision the request settled (or the usual one) is wrong in the config
- `full_data_only`: wrong only beyond the hidden patients: every hidden patient passes, but the rows on the full data differ from the reference's

Failing decision points (runs in which a hidden patient that stands for the key fails):

| Decision point | Cause | Runs |
|---|---|---|
| `cohort.inclusion.bicarbonate_measured` | settled_wrong | 5 |
| `codes.bicarbonate` | settled_wrong | 3 |
| `codes.bicarbonate.threshold` | answer_not_applied | 3 |
| `codes.platelets` | settled_wrong | 3 |
| `codes.platelets.threshold` | answer_not_applied | 3 |
| `cohort.sampling` | answer_not_applied | 3 |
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
| `outcome.event` | missed_question | 1 |
| `timing.gap` | missed_question | 1 |

| System | Task | Run | Category | Failing decision points | Rows on the full data: only the reference / only the config / another label |
|---|---|---|---|---|---|
| adaptive | md_lab_acidosis | 0 | answer_not_applied | `codes.bicarbonate` (settled_wrong), `codes.bicarbonate.threshold` (answer_not_applied), `cohort.inclusion.bicarbonate_measured` (settled_wrong) | 20067 / 20505 / 69 |
| adaptive | md_lab_acidosis_full | 0 | answer_not_applied | `codes.bicarbonate` (answer_not_applied), `codes.bicarbonate.threshold` (settled_wrong), `cohort.inclusion.bicarbonate_measured` (settled_wrong) | 20097 / 20169 / 0 |
| adaptive | md_lab_thrombocytopenia | 0 | missed_question | `codes.platelets` (settled_wrong, shared), `codes.platelets.threshold` (answer_not_applied, shared), `cohort.exclusion.prior_thrombocytopenia` (missed_question, shared), `cohort.sampling` (answer_not_applied, shared) | 215 / 51434 / 29 |
| adaptive | md_mort_hosp_48h | 0 | answer_not_applied | `cohort.exclusion.ended_within_48h` (settled_wrong, shared), `cohort.sampling` (answer_not_applied, shared) | 1929 / 0 / 0 |
| adaptive | md_pdmort_32d | 0 | missed_question | `cohort.exclusion.dead_at_discharge` (missed_question, shared), `outcome.event` (answer_not_applied, shared) | withheld |
| adaptive | md_pdmort_32d_full | 0 | full_data_only | - | 2244 / 2183 / 0 |
| adaptive | md_readm_cad_30d | 0 | full_data_only | - | 80 / 67 / 0 |
| adaptive | md_readm_ckd_30d | 0 | full_data_only | - | 68 / 58 / 0 |
| adaptive | md_readm_icu_same_stay | 0 | missed_question | `cohort.inclusion.minimum_icu_stay` (missed_question) | 317 / 0 / 0 |
| adaptive | md_readm_icu_same_stay_full | 0 | settled_wrong | `timing.gap` (settled_wrong) | 317 / 0 / 0 |
| adaptive | meds_dev_hyponatremia | 0 | full_data_only | - | withheld |
| adaptive | meds_dev_mortality_in_icu | 0 | full_data_only | - | withheld |
| fixed | md_icu_transfer_24h | 0 | full_data_only | - | 0 / 202 / 13 |
| fixed | md_lab_acidosis | 0 | answer_not_applied | `codes.bicarbonate` (settled_wrong), `codes.bicarbonate.threshold` (answer_not_applied) | 194 / 167 / 52 |
| fixed | md_lab_acidosis_full | 0 | settled_wrong | `cohort.inclusion.bicarbonate_measured` (settled_wrong) | 19935 / 20170 / 0 |
| fixed | md_lab_thrombocytopenia | 0 | missed_question | `codes.platelets` (settled_wrong, shared), `codes.platelets.threshold` (answer_not_applied, shared), `cohort.exclusion.prior_thrombocytopenia` (missed_question, shared), `cohort.sampling` (answer_not_applied, shared) | 281 / 51411 / 29 |
| fixed | md_mort_hosp_48h | 0 | full_data_only | - | withheld |
| fixed | md_pdmort_32d | 0 | missed_question | `cohort.exclusion.dead_at_discharge` (missed_question, shared), `outcome.event` (answer_not_applied, shared) | 2933 / 2557 / 0 |
| fixed | md_pdmort_32d_full | 0 | full_data_only | - | 2244 / 2137 / 0 |
| fixed | md_readm_cad_30d | 0 | full_data_only | - | 80 / 67 / 0 |
| fixed | md_readm_ckd_30d | 0 | full_data_only | - | 68 / 58 / 0 |
| fixed | md_readm_icu_same_stay | 0 | full_data_only | - | withheld |
| fixed | md_readm_icu_same_stay_full | 0 | settled_wrong | `timing.gap` (settled_wrong) | 317 / 0 / 0 |
| fixed | meds_dev_hyponatremia | 0 | full_data_only | - | withheld |
| fixed | meds_dev_mortality_in_icu | 0 | full_data_only | - | withheld |
| single | md_lab_acidosis | 0 | answer_not_applied | `codes.bicarbonate` (settled_wrong), `codes.bicarbonate.threshold` (answer_not_applied), `cohort.inclusion.bicarbonate_measured` (settled_wrong) | 20067 / 20505 / 69 |
| single | md_lab_acidosis_full | 0 | settled_wrong | `cohort.inclusion.bicarbonate_measured` (settled_wrong) | 19905 / 20368 / 0 |
| single | md_lab_thrombocytopenia | 0 | answer_not_applied | `codes.platelets` (settled_wrong, shared), `codes.platelets.threshold` (answer_not_applied, shared), `cohort.inclusion.platelets_measured` (settled_wrong) | 24245 / 37501 / 37 |
| single | md_mort_hosp_48h | 0 | missed_question | `codes.death` (settled_wrong, shared), `cohort.exclusion.ended_within_48h` (settled_wrong), `outcome.event` (missed_question, shared) | 1929 / 116 / 733 |
| single | md_pdmort_32d | 0 | full_data_only | - | 2244 / 2137 / 0 |
| single | md_readm_cad_30d | 0 | full_data_only | - | 80 / 67 / 0 |
| single | md_readm_ckd_30d | 0 | missed_question | `cohort.exclusion.early_readmission` (settled_wrong, shared), `cohort.inclusion.ckd` (missed_question), `timing.gap` (missed_question, shared) | 68 / 20791 / 0 |
| single | md_readm_icu_same_stay | 0 | missed_question | `cohort.inclusion.minimum_icu_stay` (missed_question) | 317 / 0 / 0 |
| single | md_readm_icu_same_stay_full | 0 | settled_wrong | `timing.gap` (settled_wrong) | 317 / 0 / 0 |
| single | meds_dev_hyponatremia | 0 | full_data_only | - | withheld |
| single | meds_dev_mortality_in_icu | 0 | full_data_only | - | withheld |
| single | readmission_30d_plain | 0 | missed_question | `cohort.sampling` (missed_question) | 0 / 316078 / 0 |

Runs: The runs that confirm counts (analysis plan §2, §9): R = 1 (largest R whose cells are all settled).
