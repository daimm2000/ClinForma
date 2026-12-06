## Errors: heldout-single-aligned-full

One category per wrong run, from the decision points its failing hidden patients stand for: the must-ask decisions they show, and their tags for the other decisions (`python -m clinforma.eval.errors`).

The rows hold correctness on full MIMIC-IV and the hidden patients (`fullscore apply`): a run that runs, passes every hidden patient and is wrong is `full_data_only`.

| System | Wrong runs | missed_question | asked_unmatched | settled_wrong | full_data_only | other |
|---|---|---|---|---|---|---|
| adaptive | 7 | 0 | 1 | 1 | 5 | 0 |
| fixed | 5 | 0 | 1 | 1 | 2 | 1 |
| single | 7 | 6 | 0 | 0 | 0 | 1 |
| single-aligned | 6 | 2 | 1 | 2 | 1 | 0 |

- `missed_question`: a decision the request left open got no answer, and every question the run asked was matched to another decision (or it asked none)
- `asked_unmatched`: a decision the request left open got no answer, and the run asked at least one question that matched no decision of the hidden spec (what that question was about is not judged)
- `settled_wrong`: a decision the request settled (or the usual one) is wrong in the config
- `full_data_only`: wrong only beyond the hidden patients: every hidden patient passes, but the rows on the full data differ from the reference's
- `other`: hidden rows differ outside the tagged patients

Failing decision points (runs in which a hidden patient that stands for the key fails):

| Decision point | Cause | Runs |
|---|---|---|
| `cohort.exclusion.early_exit` | settled_wrong | 4 |
| `cohort.exclusion.icu_in_first_24h` | settled_wrong | 3 |
| `codes.icu_admission` | missed_question | 2 |
| `cohort.exclusion.acute_hospital_transfer` | asked_unmatched | 2 |
| `cohort.exclusion.limited_life_expectancy` | missed_question | 2 |
| `outcome.event` | missed_question | 2 |
| `codes.end_stage_liver_disease` | missed_question | 1 |
| `codes.heart_failure` | missed_question | 1 |
| `cohort.exclusion.acute_hospital_transfer` | missed_question | 1 |
| `cohort.exclusion.hospice` | missed_question | 1 |
| `cohort.exclusion.in_hospital_death` | settled_wrong | 1 |
| `cohort.inclusion.ckd_stage_3_5` | asked_unmatched | 1 |
| `outcome.censoring` | settled_wrong | 1 |
| `outcome.event` | settled_wrong | 1 |
| `outcome.window` | settled_wrong | 1 |

Runs: Every row is counted, not the cells confirm keeps: the batch does not have one label per system single, fixed and adaptive (an ablation batch), so no task and run index pair is dropped.
