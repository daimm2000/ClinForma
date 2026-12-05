DEMO PREVIEW, not a result: correctness here is on the 100 demo patients and the hidden patients, not on full MIMIC-IV (analysis plan §3).

## dev-r1

| System | Runs | Correct (95% CI) | Runs but wrong | Failed | Must-ask answers received (key-matched) | Questions under an unmatched key | Clar. precision | Questions | Audit agree | Repaired | Regressed | Tokens median [IQR] | Calls | Time p50 / p90 (s), first attempts | $ list / run |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| single | 4 | 0/4 = 0% (0%–49%) | 100% | 0% | 50% | 3 of 13 | 40% | 3.2 | 58% | 0/4 | 0/0 | 231k [214k–255k] | 10 | 86 / 94 | 0.43 |
| fixed | 4 | 3/4 = 75% (30%–95%) | 25% | 0% | 92% | 0 of 13 | 71% | 3.2 | 94% | 1/2 | 0/2 | 187k [133k–264k] | 18 | 106 / 126 | 0.58 |
| adaptive | 4 | 2/4 = 50% (15%–85%) | 50% | 0% | 92% | 0 of 14 | 67% | 3.5 | 95% | 0/2 | 0/2 | 86k [76k–100k] | 6 | 51 / 63 | 0.20 |

Paired by task (exact sign test on tasks where exactly one system is correct):

- single vs fixed: 4 tasks, only single correct 0, only fixed correct 3, p = 0.250
- single vs adaptive: 4 tasks, only single correct 0, only adaptive correct 2, p = 0.500
- fixed vs adaptive: 4 tasks, only fixed correct 1, only adaptive correct 0, p = 1.000

This table is the operational view of the batch, with a Wilson interval over runs. The reported numbers come from python -m clinforma.eval.confirm (the hypotheses, and accuracy with its interval over tasks) and python -m clinforma.eval.describe (the outcome, gate, clarification and cost tables).

Failed follows analysis plan §9: a row whose failure_class is system_error is failed and not correct, and a cell that attempts.jsonl shows as crash_system and that has no row is one failed run in its system's denominator (it adds nothing to the other columns). In this table: 0 such rows, 0 such cells.

Time p50 / p90 use first-attempt rows only (no row comes from a rerun): a rerun replays from the response cache the calls that its earlier attempt got, so its seconds leave those calls out.

Must-ask answers received (key-matched) = per run on an underspecified task, the share of must-ask decisions whose sentence a logged answer contains (plan §3); the questions under an unmatched key were answered "No preference" and are counted beside it.

Repaired = wrong before the audit and right after (out of runs wrong before the audit); regressed = right before and wrong after (out of runs right before). Audit agree = share of the auditor's expected rows that the reference config reproduces on the auditor's own patients.

### Per task

| Task | single | fixed | adaptive |
|---|---|---|---|
| hf_readmission_30d | wrong (q 4, rec 67%, 309k) | correct (q 3, rec 100%, 356k) | wrong (q 3, rec 100%, 81k) |
| meds_dev_hyponatremia | wrong (q 2, rec 33%, 224k) | wrong (q 4, rec 67%, 140k) | wrong (q 4, rec 67%, 129k) |
| meds_dev_mortality_in_icu | wrong (q 3, rec 50%, 237k) | correct (q 3, rec 100%, 111k) | correct (q 4, rec 100%, 90k) |
| readmission_30d_plain | wrong (q 4, rec 50%, 181k) | correct (q 3, rec 100%, 233k) | correct (q 3, rec 100%, 60k) |
