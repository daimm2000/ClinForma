## dev-m8d

| System | Runs | Correct (95% CI) | Runs but wrong | Failed | Clar. recall | Clar. precision | Questions | Audit agree | Repaired | Regressed | Tokens median [IQR] | Calls | Time p50 / p90 (s) | $ list / run |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| adaptive | 8 | 6/8 = 75% (41%–93%) | 25% | 0% | 88% | 75% | 3.0 | 95% | 1/3 | 0/5 | 73k [51k–79k] | 7 | 36 / 50 | 0.18 |
| fixed | 8 | 5/8 = 62% (31%–86%) | 38% | 0% | 71% | 65% | 2.5 | 89% | 0/3 | 0/5 | 117k [100k–123k] | 11 | 69 / 127 | 0.27 |
| single | 8 | 2/8 = 25% (7%–59%) | 75% | 0% | 38% | 62% | 1.5 | 75% | 0/6 | 0/2 | 127k [122k–135k] | 6 | 54 / 73 | 0.23 |

Paired by task (exact sign test on tasks where exactly one system is correct):

- adaptive vs fixed: 4 tasks, only adaptive correct 1, only fixed correct 0, p = 1.000
- adaptive vs single: 4 tasks, only adaptive correct 2, only single correct 0, p = 0.500
- fixed vs single: 4 tasks, only fixed correct 1, only single correct 0, p = 1.000

Repaired = wrong before the audit and right after (out of runs wrong before the audit); regressed = right before and wrong after (out of runs right before). Audit agree = share of the auditor's expected rows that the reference config reproduces on the auditor's own patients.

### Per task

| Task | adaptive | fixed | single |
|---|---|---|---|
| hf_readmission_30d | correct (q 3, rec 100%, 73k), correct (q 3, rec 100%, 73k) | correct (q 3, rec 100%, 117k), correct (q 3, rec 100%, 120k) | correct (q 2, rec 67%, 117k), correct (q 2, rec 67%, 157k) |
| meds_dev_hyponatremia | wrong (q 3, rec 33%, 110k), wrong (q 4, rec 67%, 91k) | wrong (q 2, rec 0%, 107k), wrong (q 4, rec 67%, 131k) | wrong (q 1, rec 33%, 108k), wrong (q 1, rec 33%, 147k) |
| meds_dev_mortality_in_icu | correct (q 2, rec 100%, 50k), correct (q 2, rec 100%, 51k) | correct (q 2, rec 100%, 76k), correct (q 2, rec 100%, 276k) | wrong (q 1, rec 0%, 131k), wrong (q 1, rec 0%, 125k) |
| readmission_30d_plain | correct (q 3, rec 100%, 36k), correct (q 4, rec 100%, 74k) | correct (q 3, rec 100%, 70k), wrong (q 1, rec 0%, 115k) | wrong (q 2, rec 50%, 128k), wrong (q 2, rec 50%, 123k) |
