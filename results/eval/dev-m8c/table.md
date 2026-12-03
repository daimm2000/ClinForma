## dev-m8c

| System | Runs | Correct (95% CI) | Runs but wrong | Failed | Clar. recall | Clar. precision | Questions | Audit agree | Repaired | Regressed | Tokens median [IQR] | Calls | Time p50 / p90 (s) | $ list / run |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| single | 6 | 2/6 = 33% (10%–70%) | 67% | 0% | 39% | 44% | 2.0 | 92% | 0/4 | 0/2 | 114k [103k–136k] | 6 | 25 / 55 | 0.22 |
| fixed | 6 | 6/6 = 100% (61%–100%) | 0% | 0% | 100% | 79% | 3.0 | 98% | 0/0 | 0/6 | 77k [72k–97k] | 9 | 55 / 69 | 0.18 |
| adaptive | 6 | 5/6 = 83% (44%–97%) | 17% | 0% | 100% | 75% | 3.2 | 96% | 0/1 | 0/5 | 50k [40k–67k] | 5 | 35 / 42 | 0.14 |

Paired by task (exact sign test on tasks where exactly one system is correct):

- single vs fixed: 3 tasks, only single correct 0, only fixed correct 2, p = 0.500
- single vs adaptive: 3 tasks, only single correct 0, only adaptive correct 1, p = 1.000
- fixed vs adaptive: 3 tasks, only fixed correct 1, only adaptive correct 0, p = 1.000

Repaired = wrong before the audit and right after (out of runs wrong before the audit); regressed = right before and wrong after (out of runs right before). Audit agree = share of the auditor's expected rows that the reference config reproduces on the auditor's own patients.

### Per task

| Task | single | fixed | adaptive |
|---|---|---|---|
| hf_readmission_30d | correct (q 2, rec 67%, 103k), correct (q 2, rec 67%, 104k) | correct (q 4, rec 100%, 106k), correct (q 3, rec 100%, 103k) | correct (q 4, rec 100%, 72k), correct (q 4, rec 100%, 72k) |
| meds_dev_mortality_in_icu | wrong (q 1, rec 0%, 101k), wrong (q 1, rec 0%, 124k) | correct (q 2, rec 100%, 76k), correct (q 3, rec 100%, 77k) | correct (q 2, rec 100%, 49k), correct (q 3, rec 100%, 49k) |
| readmission_30d_plain | wrong (q 3, rec 50%, 139k), wrong (q 3, rec 50%, 140k) | correct (q 3, rec 100%, 67k), correct (q 3, rec 100%, 70k) | wrong (q 3, rec 100%, 34k), correct (q 3, rec 100%, 36k) |
