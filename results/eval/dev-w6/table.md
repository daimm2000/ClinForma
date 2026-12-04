DEMO PREVIEW, not a result: correctness here is on the 100 demo patients and the hidden patients, not on full MIMIC-IV (analysis plan §3).

## dev-w6

| System | Runs | Correct (95% CI) | Runs but wrong | Failed | Must-ask answers received (key-matched) | Questions under an unmatched key | Clar. precision | Questions | Audit agree | Repaired | Regressed | Tokens median [IQR] | Calls | Time p50 / p90 (s), first attempts | $ list / run |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| single | 1 | 1/1 = 100% (21%–100%) | 0% | 0% | 67% | 0 of 2 | 100% | 2.0 | 100% | 0/0 | 0/1 | 96k [96k–96k] | 6 | 49 / 49 | 0.23 |
| fixed | 1 | 1/1 = 100% (21%–100%) | 0% | 0% | 100% | 0 of 3 | 100% | 3.0 | 100% | 0/0 | 0/1 | 105k [105k–105k] | 10 | 69 / 69 | 0.33 |
| adaptive | 1 | 1/1 = 100% (21%–100%) | 0% | 0% | 100% | 0 of 3 | 100% | 3.0 | 100% | 0/0 | 0/1 | 102k [102k–102k] | 7 | 56 / 56 | 0.33 |

Paired by task (exact sign test on tasks where exactly one system is correct):

- single vs fixed: 1 tasks, only single correct 0, only fixed correct 0, p = 1.000
- single vs adaptive: 1 tasks, only single correct 0, only adaptive correct 0, p = 1.000
- fixed vs adaptive: 1 tasks, only fixed correct 0, only adaptive correct 0, p = 1.000

This table is the operational view of the batch, with a Wilson interval over runs. The reported numbers come from python -m clinforma.eval.confirm (the hypotheses, and accuracy with its interval over tasks) and python -m clinforma.eval.describe (the outcome, gate, clarification and cost tables).

Failed follows analysis plan §9: a row whose failure_class is system_error is failed and not correct, and a cell that attempts.jsonl shows as crash_system and that has no row is one failed run in its system's denominator (it adds nothing to the other columns). In this table: 0 such rows, 0 such cells.

Time p50 / p90 use first-attempt rows only (no row comes from a rerun): a rerun replays from the response cache the calls that its earlier attempt got, so its seconds leave those calls out.

Must-ask answers received (key-matched) = per run on an underspecified task, the share of must-ask decisions whose sentence a logged answer contains (plan §3); the questions under an unmatched key were answered "No preference" and are counted beside it.

Repaired = wrong before the audit and right after (out of runs wrong before the audit); regressed = right before and wrong after (out of runs right before). Audit agree = share of the auditor's expected rows that the reference config reproduces on the auditor's own patients.

### Per task

| Task | single | fixed | adaptive |
|---|---|---|---|
| hf_readmission_30d | correct (q 2, rec 67%, 96k) | correct (q 3, rec 100%, 105k) | correct (q 3, rec 100%, 102k) |

WARNING: cells without a score row: 9 of 12 planned (single: new 3; fixed: new 3; adaptive: new 3). The table counts a crash_system cell as a failed run, as analysis plan §9 does; an exhausted cell is unresolved (§9) and the others are still to be run or scored, and the table counts neither.
