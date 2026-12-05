DEMO PREVIEW, not a result: correctness here is on the 100 demo patients and the hidden patients, not on full MIMIC-IV (analysis plan §3).

## dev-r1f

| System | Runs | Correct (95% CI) | Runs but wrong | Failed | Must-ask answers received (key-matched) | Questions under an unmatched key | Clar. precision | Questions | Audit agree | Repaired | Regressed | Tokens median [IQR] | Calls | Time p50 / p90 (s), first attempts | $ list / run |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| single | 8 | 7/8 = 88% (53%–98%) | 12% | 0% | 90% | 0 of 25 | 78% | 3.1 | 94% | 3/4 | 0/4 | 282k [231k–375k] | 9 | 96 / 120 | 0.47 |
| fixed | 8 | 6/8 = 75% (41%–93%) | 25% | 0% | 92% | 2 of 30 | 60% | 3.8 | 92% | 0/2 | 0/6 | 117k [107k–178k] | 10 | 68 / 132 | 0.39 |
| adaptive | 8 | 6/8 = 75% (41%–93%) | 25% | 0% | 92% | 2 of 30 | 60% | 3.8 | 95% | 0/2 | 0/6 | 99k [74k–114k] | 7 | 58 / 70 | 0.21 |

Paired by task (exact sign test on tasks where exactly one system is correct):

- single vs fixed: 4 tasks, only single correct 1, only fixed correct 1, p = 1.000
- single vs adaptive: 4 tasks, only single correct 1, only adaptive correct 1, p = 1.000
- fixed vs adaptive: 4 tasks, only fixed correct 0, only adaptive correct 0, p = 1.000

This table is the operational view of the batch, with a Wilson interval over runs. The reported numbers come from python -m clinforma.eval.confirm (the hypotheses, and accuracy with its interval over tasks) and python -m clinforma.eval.describe (the outcome, gate, clarification and cost tables).

Failed follows analysis plan §9: a row whose failure_class is system_error is failed and not correct, and a cell that attempts.jsonl shows as crash_system and that has no row is one failed run in its system's denominator (it adds nothing to the other columns). In this table: 0 such rows, 0 such cells.

Time p50 / p90 use first-attempt rows only (no row comes from a rerun): a rerun replays from the response cache the calls that its earlier attempt got, so its seconds leave those calls out.

Must-ask answers received (key-matched) = per run on an underspecified task, the share of must-ask decisions whose sentence a logged answer contains (plan §3); the questions under an unmatched key were answered "No preference" and are counted beside it.

Repaired = wrong before the audit and right after (out of runs wrong before the audit); regressed = right before and wrong after (out of runs right before). Audit agree = share of the auditor's expected rows that the reference config reproduces on the auditor's own patients.

### Per task

| Task | single | fixed | adaptive |
|---|---|---|---|
| hf_readmission_30d | correct (q 2, rec 67%, 294k), correct (q 3, rec 100%, 202k) | correct (q 4, rec 100%, 364k), correct (q 4, rec 100%, 122k) | correct (q 4, rec 100%, 97k), correct (q 4, rec 100%, 124k) |
| meds_dev_hyponatremia | correct (q 4, rec 100%, 368k), correct (q 4, rec 100%, 408k) | wrong (q 4, rec 67%, 277k), wrong (q 4, rec 67%, 145k) | wrong (q 4, rec 67%, 110k), wrong (q 4, rec 67%, 139k) |
| meds_dev_mortality_in_icu | correct (q 2, rec 100%, 233k), correct (q 2, rec 100%, 269k) | correct (q 4, rec 100%, 111k), correct (q 4, rec 100%, 109k) | correct (q 4, rec 100%, 101k), correct (q 4, rec 100%, 77k) |
| readmission_30d_plain | wrong (q 4, rec 50%, 223k), correct (q 4, rec 100%, 394k) | correct (q 3, rec 100%, 101k), correct (q 3, rec 100%, 84k) | correct (q 3, rec 100%, 65k), correct (q 3, rec 100%, 46k) |
