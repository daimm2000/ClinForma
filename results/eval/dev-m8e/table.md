## dev-m8e

| System | Runs | Correct (95% CI) | Runs but wrong | Failed | Clar. recall | Clar. precision | Questions | Audit agree | Repaired | Regressed | Tokens median [IQR] | Calls | Time p50 / p90 (s) | $ list / run |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| single | 8 | 4/8 = 50% (22%–78%) | 50% | 0% | 67% | 59% | 3.0 | 84% | 2/6 | 0/2 | 193k [149k–212k] | 10 | 71 / 104 | 0.37 |
| fixed | 8 | 6/8 = 75% (41%–93%) | 25% | 0% | 88% | 76% | 3.0 | 95% | 0/2 | 0/6 | 108k [85k–117k] | 10 | 63 / 82 | 0.23 |
| adaptive | 8 | 6/8 = 75% (41%–93%) | 25% | 0% | 92% | 81% | 2.9 | 95% | 0/2 | 0/6 | 63k [51k–85k] | 6 | 43 / 55 | 0.17 |

Paired by task (exact sign test on tasks where exactly one system is correct):

- single vs fixed: 4 tasks, only single correct 0, only fixed correct 1, p = 1.000
- single vs adaptive: 4 tasks, only single correct 0, only adaptive correct 1, p = 1.000
- fixed vs adaptive: 4 tasks, only fixed correct 0, only adaptive correct 0, p = 1.000

Repaired = wrong before the audit and right after (out of runs wrong before the audit); regressed = right before and wrong after (out of runs right before). Audit agree = share of the auditor's expected rows that the reference config reproduces on the auditor's own patients.

### Per task

| Task | single | fixed | adaptive |
|---|---|---|---|
| hf_readmission_30d | correct (q 2, rec 67%, 117k), correct (q 2, rec 67%, 133k) | correct (q 3, rec 100%, 113k), correct (q 3, rec 100%, 104k) | correct (q 3, rec 100%, 118k), correct (q 3, rec 100%, 73k) |
| meds_dev_hyponatremia | wrong (q 4, rec 67%, 220k), wrong (q 4, rec 33%, 213k) | wrong (q 4, rec 33%, 126k), wrong (q 4, rec 67%, 133k) | wrong (q 4, rec 67%, 81k), wrong (q 2, rec 67%, 93k) |
| meds_dev_mortality_in_icu | wrong (q 2, rec 50%, 198k), wrong (q 2, rec 50%, 154k) | correct (q 2, rec 100%, 87k), correct (q 2, rec 100%, 79k) | correct (q 3, rec 100%, 51k), correct (q 2, rec 100%, 51k) |
| readmission_30d_plain | correct (q 4, rec 100%, 211k), correct (q 4, rec 100%, 188k) | correct (q 3, rec 100%, 69k), correct (q 3, rec 100%, 111k) | correct (q 3, rec 100%, 36k), correct (q 3, rec 100%, 50k) |
