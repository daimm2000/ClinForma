DEMO PREVIEW, not a result: correctness here is on the 100 demo patients and the hidden patients, not on full MIMIC-IV (analysis plan §3).

## dev-r1t

| System | Runs | Correct (95% CI) | Runs but wrong | Failed | Must-ask answers received (key-matched) | Questions under an unmatched key | Clar. precision | Questions | Audit agree | Repaired | Regressed | Tokens median [IQR] | Calls | Time p50 / p90 (s), first attempts | $ list / run |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| fixed | 2 | 2/2 = 100% (34%–100%) | 0% | 0% | 100% | 0 of 8 | 75% | 4.0 | 100% | 1/1 | 0/1 | 213k [179k–246k] | 16 | 56 / 78 | 0.43 |
| adaptive | 2 | 1/2 = 50% (9%–91%) | 50% | 0% | 100% | 0 of 8 | 75% | 4.0 | 100% | 0/1 | 0/1 | 119k [114k–123k] | 8 | 26 / 26 | 0.24 |

Paired by task (exact sign test on tasks where exactly one system is correct):

- fixed vs adaptive: 1 tasks, only fixed correct 1, only adaptive correct 0, p = 1.000

This table is the operational view of the batch, with a Wilson interval over runs. The reported numbers come from python -m clinforma.eval.confirm (the hypotheses, and accuracy with its interval over tasks) and python -m clinforma.eval.describe (the outcome, gate, clarification and cost tables).

Failed follows analysis plan §9: a row whose failure_class is system_error is failed and not correct, and a cell that attempts.jsonl shows as crash_system and that has no row is one failed run in its system's denominator (it adds nothing to the other columns). In this table: 0 such rows, 0 such cells.

Time p50 / p90 use first-attempt rows only (no row comes from a rerun): a rerun replays from the response cache the calls that its earlier attempt got, so its seconds leave those calls out.

Must-ask answers received (key-matched) = per run on an underspecified task, the share of must-ask decisions whose sentence a logged answer contains (plan §3); the questions under an unmatched key were answered "No preference" and are counted beside it.

Repaired = wrong before the audit and right after (out of runs wrong before the audit); regressed = right before and wrong after (out of runs right before). Audit agree = share of the auditor's expected rows that the reference config reproduces on the auditor's own patients.

### Per task

| Task | fixed | adaptive |
|---|---|---|
| meds_dev_hyponatremia | correct (q 4, rec 100%, 279k), correct (q 4, rec 100%, 145k) | correct (q 4, rec 100%, 110k), wrong (q 4, rec 100%, 127k) |

WARNING: cells without a score row: 20 of 24 planned (single: new 8; fixed: new 6; adaptive: new 6). The table counts a crash_system cell as a failed run, as analysis plan §9 does; an exhausted cell is unresolved (§9) and the others are still to be run or scored, and the table counts neither.
