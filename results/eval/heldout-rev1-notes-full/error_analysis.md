## Errors: heldout-rev1-notes-full

One category per wrong run, from the decision points its failing hidden patients stand for: the must-ask decisions they show, and their tags for the other decisions (`python -m clinforma.eval.errors`).

The rows hold correctness on full MIMIC-IV and the hidden patients (`fullscore apply`): a run that runs, passes every hidden patient and is wrong is `full_data_only`.

| System | Wrong runs | asked_unmatched | settled_wrong | full_data_only |
|---|---|---|---|---|
| single-notes | 4 | 1 | 2 | 1 |

- `asked_unmatched`: a decision the request left open got no answer, and the run asked at least one question that matched no decision of the hidden spec (what that question was about is not judged)
- `settled_wrong`: a decision the request settled (or the usual one) is wrong in the config
- `full_data_only`: wrong only beyond the hidden patients: every hidden patient passes, but the rows on the full data differ from the reference's

Failing decision points (runs in which a hidden patient that stands for the key fails):

| Decision point | Cause | Runs |
|---|---|---|
| `cohort.exclusion.early_exit` | settled_wrong | 1 |
| `cohort.exclusion.icu_in_first_24h` | settled_wrong | 1 |
| `outcome.event` | asked_unmatched | 1 |
| `outcome.event` | settled_wrong | 1 |
| `outcome.window` | settled_wrong | 1 |

Runs: Every row is counted, not the cells confirm keeps: the batch does not have one label per system single, fixed and adaptive (an ablation batch), so no task and run index pair is dropped.
