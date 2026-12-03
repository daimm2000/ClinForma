## Errors: dev-ablation

One category per wrong run, from the decision points its failing hidden patients probe (`python -m clinforma.eval.errors`).

| System | Wrong runs | failed | answer_withheld |
|---|---|---|---|
| adaptive-no-answers | 1 | 0 | 1 |
| adaptive-no-questions | 1 | 1 | 0 |

- `failed`: no config, or a config that does not run
- `answer_withheld`: the system asked, but the simulated user gave no answer (no-answers ablation)

Failing decision points (runs in which a hidden patient probing the key fails):

| Decision point | Cause | Runs |
|---|---|---|
| `outcome.censoring` | answer_withheld | 1 |

| System | Task | Run | Category | Failing decision points |
|---|---|---|---|---|
| adaptive-no-answers | hf_readmission_30d | 0 | answer_withheld | `outcome.censoring` (answer_withheld) |
| adaptive-no-questions | readmission_30d_plain | 0 | failed | - |
