## Errors: dev-m8f

One category per wrong run, from the decision points its failing hidden patients probe (`python -m clinforma.eval.errors`).

| System | Wrong runs | missed_question |
|---|---|---|
| adaptive | 2 | 2 |
| fixed | 2 | 2 |
| single | 4 | 4 |

- `missed_question`: a decision the request left open was not asked about

Failing decision points (runs in which a hidden patient probing the key fails):

| Decision point | Cause | Runs |
|---|---|---|
| `cohort.exclusion.prior_hyponatremia` | missed_question | 6 |
| `cohort.inclusion.sodium_measured` | missed_question | 2 |
| `timing.gap` | missed_question | 2 |

| System | Task | Run | Category | Failing decision points |
|---|---|---|---|---|
| adaptive | meds_dev_hyponatremia | 0 | missed_question | `cohort.exclusion.prior_hyponatremia` (missed_question) |
| adaptive | meds_dev_hyponatremia | 1 | missed_question | `cohort.exclusion.prior_hyponatremia` (missed_question) |
| fixed | meds_dev_hyponatremia | 0 | missed_question | `cohort.exclusion.prior_hyponatremia` (missed_question) |
| fixed | meds_dev_hyponatremia | 1 | missed_question | `cohort.exclusion.prior_hyponatremia` (missed_question) |
| single | meds_dev_hyponatremia | 0 | missed_question | `cohort.exclusion.prior_hyponatremia` (missed_question), `cohort.inclusion.sodium_measured` (missed_question) |
| single | meds_dev_hyponatremia | 1 | missed_question | `cohort.exclusion.prior_hyponatremia` (missed_question), `cohort.inclusion.sodium_measured` (missed_question) |
| single | meds_dev_mortality_in_icu | 0 | missed_question | `timing.gap` (missed_question) |
| single | meds_dev_mortality_in_icu | 1 | missed_question | `timing.gap` (missed_question) |
