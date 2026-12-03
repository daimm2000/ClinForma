## dev

| System | Runs | Correct (95% CI) | Runs but wrong | Failed | Clar. recall | Clar. precision | Questions | Audit agree | Repaired | Regressed | Tokens median [IQR] | Calls | Time p50 / p90 (s) | $ list / run |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| single | 3 | 1/3 = 33% (6%–79%) | 67% | 0% | 39% | 44% | 2.0 | 92% | 0/2 | 0/1 | 103k [102k–122k] | 6 | 51 / 52 | 0.22 |
| fixed | 3 | 0/3 = 0% (0%–56%) | 100% | 0% | 28% | 75% | 1.0 | 62% | 0/3 | 0/0 | 85k [83k–103k] | 10 | 59 / 72 | 0.22 |
| adaptive | 3 | 1/3 = 33% (6%–79%) | 67% | 0% | 50% | 75% | 1.7 | 86% | 0/2 | 0/1 | 88k [71k–97k] | 9 | 55 / 78 | 0.24 |

Paired by task (exact sign test on tasks where exactly one system is correct):

- single vs fixed: 3 tasks, only single correct 1, only fixed correct 0, p = 1.000
- single vs adaptive: 3 tasks, only single correct 0, only adaptive correct 0, p = 1.000
- fixed vs adaptive: 3 tasks, only fixed correct 0, only adaptive correct 1, p = 1.000

Repaired = wrong before the audit and right after (out of runs wrong before the audit); regressed = right before and wrong after (out of runs right before). Audit agree = share of the auditor's expected rows that the reference config reproduces on the auditor's own patients.

### Per task

| Task | single | fixed | adaptive |
|---|---|---|---|
| hf_readmission_30d | correct (q 2, rec 67%, 103k) | wrong (q 1, rec 33%, 120k) | correct (q 3, rec 100%, 106k) |
| meds_dev_mortality_in_icu | wrong (q 1, rec 0%, 101k) | wrong (q 0, rec 0%, 85k) | wrong (q 0, rec 0%, 87k) |
| readmission_30d_plain | wrong (q 3, rec 50%, 139k) | wrong (q 2, rec 50%, 80k) | wrong (q 2, rec 50%, 54k) |
