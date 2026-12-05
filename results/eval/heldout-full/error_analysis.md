## Errors: heldout-full

One category per wrong run, from the decision points its failing hidden patients stand for: the must-ask decisions they show, and their tags for the other decisions (`python -m clinforma.eval.errors`).

The rows hold correctness on full MIMIC-IV and the hidden patients (`fullscore apply`): a run that runs, passes every hidden patient and is wrong is `full_data_only`.

| System | Wrong runs | missed_question | asked_unmatched | answer_not_applied | settled_wrong | full_data_only |
|---|---|---|---|---|---|---|
| adaptive | 13 | 4 | 2 | 1 | 4 | 2 |
| fixed | 12 | 3 | 2 | 0 | 4 | 3 |
| single | 10 | 6 | 0 | 0 | 1 | 3 |

- `missed_question`: a decision the request left open got no answer, and every question the run asked was matched to another decision (or it asked none)
- `asked_unmatched`: a decision the request left open got no answer, and the run asked at least one question that matched no decision of the hidden spec (what that question was about is not judged)
- `answer_not_applied`: the run got the decision's answer, but the config does not follow it
- `settled_wrong`: a decision the request settled (or the usual one) is wrong in the config
- `full_data_only`: wrong only beyond the hidden patients: every hidden patient passes, but the rows on the full data differ from the reference's

Failing decision points (runs in which a hidden patient that stands for the key fails):

| Decision point | Cause | Runs |
|---|---|---|
| `cohort.inclusion.adult` | settled_wrong | 11 |
| `outcome.event` | missed_question | 4 |
| `codes.icu_admission` | missed_question | 3 |
| `cohort.exclusion.early_exit` | settled_wrong | 3 |
| `cohort.exclusion.hospice` | missed_question | 3 |
| `cohort.exclusion.icu_in_first_24h` | settled_wrong | 3 |
| `outcome.window` | settled_wrong | 3 |
| `codes.glucose` | answer_not_applied | 2 |
| `cohort.exclusion.acute_hospital_transfer` | missed_question | 2 |
| `outcome.event` | asked_unmatched | 2 |
| `outcome.event` | settled_wrong | 2 |
| `codes.heart_failure` | missed_question | 1 |
| `cohort.exclusion.acute_hospital_transfer` | asked_unmatched | 1 |
| `cohort.exclusion.limited_life_expectancy` | asked_unmatched | 1 |
| `cohort.inclusion.age_65` | settled_wrong | 1 |
| `cohort.inclusion.glucose_range` | missed_question | 1 |

Runs: The runs that confirm counts (analysis plan §2, §9): R = 1 (largest R whose cells are all settled).
