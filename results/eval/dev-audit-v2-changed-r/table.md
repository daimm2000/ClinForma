DEMO PREVIEW, not a result: correctness here is on the 100 demo patients and the hidden patients, not on full MIMIC-IV (analysis plan §3).

## dev-audit-v2-changed-r

| System | Runs | Correct (95% CI) | Runs but wrong | Failed | Must-ask answers received (key-matched) | Questions under an unmatched key | Clar. precision | Questions | Audit agree | Repaired | Regressed | Tokens median [IQR] | Calls | Time p50 / p90 (s), first attempts | $ list / run |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| adaptive-audit-v2-s0 | 5 | 3/5 = 60% (23%–88%) | 40% | 0% | 87% | 0 of 16 | 67% | 3.2 | 92% | 0/2 | 0/3 | 105k [101k–139k] | 9 | 36 / 43 | 0.30 |
| adaptive-audit-v2-s1 | 5 | 3/5 = 60% (23%–88%) | 40% | 0% | 87% | 0 of 16 | 67% | 3.2 | 92% | 0/2 | 0/3 | 116k [88k–139k] | 9 | 35 / 37 | 0.29 |
| adaptive-audit-v2-s2 | 5 | 3/5 = 60% (23%–88%) | 40% | 0% | 87% | 0 of 16 | 67% | 3.2 | 92% | 0/2 | 0/3 | 105k [97k–139k] | 10 | 37 / 42 | 0.30 |

Paired by task (exact sign test on tasks where exactly one system is correct):

- adaptive-audit-v2-s0 vs adaptive-audit-v2-s1: 3 tasks, only adaptive-audit-v2-s0 correct 0, only adaptive-audit-v2-s1 correct 0, p = 1.000
- adaptive-audit-v2-s0 vs adaptive-audit-v2-s2: 3 tasks, only adaptive-audit-v2-s0 correct 0, only adaptive-audit-v2-s2 correct 0, p = 1.000
- adaptive-audit-v2-s1 vs adaptive-audit-v2-s2: 3 tasks, only adaptive-audit-v2-s1 correct 0, only adaptive-audit-v2-s2 correct 0, p = 1.000

This table is the operational view of the batch, with a Wilson interval over runs. The reported numbers come from python -m clinforma.eval.confirm (the hypotheses, and accuracy with its interval over tasks) and python -m clinforma.eval.describe (the outcome, gate, clarification and cost tables).

Failed follows analysis plan §9: a row whose failure_class is system_error is failed and not correct, and a cell that attempts.jsonl shows as crash_system and that has no row is one failed run in its system's denominator (it adds nothing to the other columns). In this table: 0 such rows, 0 such cells.

Time p50 / p90 use first-attempt rows only (no row comes from a rerun): a rerun replays from the response cache the calls that its earlier attempt got, so its seconds leave those calls out.

Must-ask answers received (key-matched) = per run on an underspecified task, the share of must-ask decisions whose sentence a logged answer contains (plan §3); the questions under an unmatched key were answered "No preference" and are counted beside it.

Repaired = wrong before the audit and right after (out of runs wrong before the audit); regressed = right before and wrong after (out of runs right before). Audit agree = share of the auditor's expected rows that the reference config reproduces on the auditor's own patients.

### Per task

| Task | adaptive-audit-v2-s0 | adaptive-audit-v2-s1 | adaptive-audit-v2-s2 |
|---|---|---|---|
| meds_dev_hyponatremia | wrong (q 4, rec 67%, 147k), wrong (q 4, rec 67%, 139k) | wrong (q 4, rec 67%, 147k), wrong (q 4, rec 67%, 138k) | wrong (q 4, rec 67%, 158k), wrong (q 4, rec 67%, 139k) |
| meds_dev_mortality_in_icu | correct (q 2, rec 100%, 87k), correct (q 3, rec 100%, 100k) | correct (q 2, rec 100%, 86k), correct (q 3, rec 100%, 88k) | correct (q 2, rec 100%, 97k), correct (q 3, rec 100%, 88k) |
| readmission_30d_plain | correct (q 3, rec 100%, 104k) | correct (q 3, rec 100%, 116k) | correct (q 3, rec 100%, 104k) |
