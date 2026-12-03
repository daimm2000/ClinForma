## dev-m8f

| System | Runs | Correct (95% CI) | Runs but wrong | Failed | Clar. recall | Clar. precision | Questions | Audit agree | Repaired | Regressed | Tokens median [IQR] | Calls | Time p50 / p90 (s) | $ list / run |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| single | 8 | 4/8 = 50% (22%–78%) | 50% | 0% | 56% | 50% | 2.9 | 78% | 1/5 | 0/3 | 173k [139k–213k] | 9 | 66 / 108 | 0.37 |
| fixed | 8 | 6/8 = 75% (41%–93%) | 25% | 0% | 92% | 79% | 3.0 | 98% | 0/2 | 0/6 | 112k [85k–132k] | 10 | 32 / 80 | 0.32 |
| adaptive | 8 | 6/8 = 75% (41%–93%) | 25% | 0% | 92% | 75% | 3.1 | 95% | 0/2 | 0/6 | 80k [60k–101k] | 6 | 37 / 52 | 0.20 |

Paired by task (exact sign test on tasks where exactly one system is correct):

- single vs fixed: 4 tasks, only single correct 0, only fixed correct 1, p = 1.000
- single vs adaptive: 4 tasks, only single correct 0, only adaptive correct 1, p = 1.000
- fixed vs adaptive: 4 tasks, only fixed correct 0, only adaptive correct 0, p = 1.000

Repaired = wrong before the audit and right after (out of runs wrong before the audit); regressed = right before and wrong after (out of runs right before). Audit agree = share of the auditor's expected rows that the reference config reproduces on the auditor's own patients.

### Per task

| Task | single | fixed | adaptive |
|---|---|---|---|
| hf_readmission_30d | correct (q 2, rec 67%, 141k), correct (q 2, rec 67%, 133k) | correct (q 3, rec 100%, 139k), correct (q 3, rec 100%, 113k) | correct (q 3, rec 100%, 107k), correct (q 3, rec 100%, 84k) |
| meds_dev_hyponatremia | wrong (q 4, rec 33%, 252k), wrong (q 4, rec 33%, 264k) | wrong (q 4, rec 67%, 331k), wrong (q 4, rec 67%, 130k) | wrong (q 4, rec 67%, 107k), wrong (q 4, rec 67%, 99k) |
| meds_dev_mortality_in_icu | wrong (q 2, rec 50%, 155k), wrong (q 1, rec 0%, 119k) | correct (q 2, rec 100%, 87k), correct (q 2, rec 100%, 78k) | correct (q 2, rec 100%, 60k), correct (q 3, rec 100%, 59k) |
| readmission_30d_plain | correct (q 4, rec 100%, 190k), correct (q 4, rec 100%, 199k) | correct (q 3, rec 100%, 69k), correct (q 3, rec 100%, 111k) | correct (q 3, rec 100%, 36k), correct (q 3, rec 100%, 76k) |
