## dev-ablation

| System | Runs | Correct (95% CI) | Runs but wrong | Failed | Clar. recall | Clar. precision | Questions | Audit agree | Repaired | Regressed | Tokens median [IQR] | Calls | Time p50 / p90 (s) | $ list / run |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| adaptive-no-answers | 1 | 0/1 = 0% (0%–79%) | 100% | 0% | 100% | 75% | 4.0 | 89% | 0/1 | 0/0 | 86k [86k–86k] | 7 | 22 / 22 | 0.20 |
| adaptive-no-questions | 1 | 0/1 = 0% (0%–79%) | 0% | 100% | 0% | – | 0.0 | – | 0/0 | 0/0 | 46k [46k–46k] | 4 | 37 / 37 | 0.09 |

Paired by task (exact sign test on tasks where exactly one system is correct):

- adaptive-no-answers vs adaptive-no-questions: 0 tasks, only adaptive-no-answers correct 0, only adaptive-no-questions correct 0, p = 1.000

Repaired = wrong before the audit and right after (out of runs wrong before the audit); regressed = right before and wrong after (out of runs right before). Audit agree = share of the auditor's expected rows that the reference config reproduces on the auditor's own patients.

### Per task

| Task | adaptive-no-answers | adaptive-no-questions |
|---|---|---|
| hf_readmission_30d | wrong (q 4, rec 100%, 85k) | – |
| readmission_30d_plain | – | failed (q 0, rec 0%, 46k) |
