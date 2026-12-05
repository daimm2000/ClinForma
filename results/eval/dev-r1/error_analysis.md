DEMO PREVIEW, not a result: correctness here is on the 100 demo patients and the hidden patients, not on full MIMIC-IV (analysis plan §3).

## Errors: dev-r1

One category per wrong run, from the decision points its failing hidden patients stand for: the must-ask decisions they show, and their tags for the other decisions (`python -m clinforma.eval.errors`).

| System | Wrong runs | missed_question | asked_unmatched | answer_not_applied | settled_wrong |
|---|---|---|---|---|---|
| adaptive | 2 | 1 | 0 | 0 | 1 |
| fixed | 1 | 1 | 0 | 0 | 0 |
| single | 4 | 1 | 2 | 1 | 0 |

- `missed_question`: a decision the request left open got no answer, and every question the run asked was matched to another decision (or it asked none)
- `asked_unmatched`: a decision the request left open got no answer, and the run asked at least one question that matched no decision of the hidden spec (what that question was about is not judged)
- `answer_not_applied`: the run got the decision's answer, but the config does not follow it
- `settled_wrong`: a decision the request settled (or the usual one) is wrong in the config

Failing decision points (runs in which a hidden patient that stands for the key fails):

| Decision point | Cause | Runs |
|---|---|---|
| `cohort.exclusion.prior_hyponatremia` | missed_question | 3 |
| `cohort.inclusion.adult` | answer_not_applied | 1 |
| `cohort.inclusion.adult` | settled_wrong | 1 |
| `cohort.inclusion.sodium_measured` | missed_question | 1 |
| `cohort.sampling` | asked_unmatched | 1 |
| `timing.gap` | asked_unmatched | 1 |

| System | Task | Run | Category | Failing decision points |
|---|---|---|---|---|
| adaptive | hf_readmission_30d | 0 | settled_wrong | `cohort.inclusion.adult` (settled_wrong) |
| adaptive | meds_dev_hyponatremia | 0 | missed_question | `cohort.exclusion.prior_hyponatremia` (missed_question) |
| fixed | meds_dev_hyponatremia | 0 | missed_question | `cohort.exclusion.prior_hyponatremia` (missed_question) |
| single | hf_readmission_30d | 0 | answer_not_applied | `cohort.inclusion.adult` (answer_not_applied) |
| single | meds_dev_hyponatremia | 0 | missed_question | `cohort.exclusion.prior_hyponatremia` (missed_question), `cohort.inclusion.sodium_measured` (missed_question) |
| single | meds_dev_mortality_in_icu | 0 | asked_unmatched | `timing.gap` (asked_unmatched) |
| single | readmission_30d_plain | 0 | asked_unmatched | `cohort.sampling` (asked_unmatched) |

Runs: The runs that confirm counts (analysis plan §2, §9): R = 1 (largest R whose cells are all settled).
