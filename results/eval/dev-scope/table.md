## dev-scope

| System | Runs | Correct (95% CI) | Runs but wrong | Failed | Clar. recall | Clar. precision | Questions | Audit agree | Repaired | Regressed | Tokens median [IQR] | Calls | Time p50 / p90 (s) | $ list / run |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| single | 1 | 1/1 = 100% (21%–100%) | 0% | 0% | 100% | 100% | 3.0 | 100% | 0/0 | 0/1 | 154k [154k–154k] | 8 | 75 / 75 | 0.31 |
| fixed | 1 | 1/1 = 100% (21%–100%) | 0% | 0% | 100% | 100% | 3.0 | 100% | 0/0 | 0/1 | 104k [104k–104k] | 10 | 79 / 79 | 0.22 |
| adaptive | 1 | 1/1 = 100% (21%–100%) | 0% | 0% | 100% | 75% | 4.0 | 100% | 0/0 | 0/1 | 86k [86k–86k] | 7 | 61 / 61 | 0.21 |

Paired by task (exact sign test on tasks where exactly one system is correct):

- single vs fixed: 1 tasks, only single correct 0, only fixed correct 0, p = 1.000
- single vs adaptive: 1 tasks, only single correct 0, only adaptive correct 0, p = 1.000
- fixed vs adaptive: 1 tasks, only fixed correct 0, only adaptive correct 0, p = 1.000

Repaired = wrong before the audit and right after (out of runs wrong before the audit); regressed = right before and wrong after (out of runs right before). Audit agree = share of the auditor's expected rows that the reference config reproduces on the auditor's own patients.

### Per task

| Task | single | fixed | adaptive |
|---|---|---|---|
| hf_readmission_30d | correct (q 3, rec 100%, 154k) | correct (q 3, rec 100%, 103k) | correct (q 4, rec 100%, 86k) |
