## dev-m8b

| System | Runs | Correct (95% CI) | Runs but wrong | Failed | Clar. recall | Clar. precision | Questions | Audit agree | Repaired | Regressed | Tokens median [IQR] | Calls | Time p50 / p90 (s) | $ list / run |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| adaptive | 3 | 2/3 = 67% (21%–94%) | 33% | 0% | 78% | 89% | 2.0 | 90% | 0/1 | 0/2 | 86k [80k–102k] | 8 | 76 / 77 | 0.29 |
| fixed | 3 | 3/3 = 100% (44%–100%) | 0% | 0% | 100% | 81% | 3.0 | 92% | 0/0 | 0/3 | 109k [106k–117k] | 11 | 86 / 87 | 0.29 |
| single | 3 | 1/3 = 33% (6%–79%) | 67% | 0% | 39% | 44% | 2.0 | 92% | 0/2 | 0/1 | 103k [102k–122k] | 6 | 0 / 1 | 0.22 |

Paired by task (exact sign test on tasks where exactly one system is correct):

- adaptive vs fixed: 3 tasks, only adaptive correct 0, only fixed correct 1, p = 1.000
- adaptive vs single: 3 tasks, only adaptive correct 2, only single correct 1, p = 1.000
- fixed vs single: 3 tasks, only fixed correct 2, only single correct 0, p = 0.500

Repaired = wrong before the audit and right after (out of runs wrong before the audit); regressed = right before and wrong after (out of runs right before). Audit agree = share of the auditor's expected rows that the reference config reproduces on the auditor's own patients.

### Per task

| Task | adaptive | fixed | single |
|---|---|---|---|
| hf_readmission_30d | wrong (q 1, rec 33%, 118k) | correct (q 4, rec 100%, 124k) | correct (q 2, rec 67%, 103k) |
| meds_dev_mortality_in_icu | correct (q 2, rec 100%, 85k) | correct (q 2, rec 100%, 103k) | wrong (q 1, rec 0%, 101k) |
| readmission_30d_plain | correct (q 3, rec 100%, 73k) | correct (q 3, rec 100%, 109k) | wrong (q 3, rec 50%, 139k) |
