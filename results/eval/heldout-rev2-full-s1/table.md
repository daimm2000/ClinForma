## heldout-rev2-full-s1

| System | Runs | Correct (95% CI) | Runs but wrong | Failed | Must-ask answers received (key-matched) | Questions under an unmatched key | Clar. precision | Questions | Audit agree | Repaired | Regressed | Tokens median [IQR] | Calls | Time p50 / p90 (s), first attempts | $ list / run |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| single | 15 | 8/15 = 53% (30%–75%) | 47% | 0% | 62% | 1 of 19 | 77% | 1.3 | 96% | 1/8 | 0/7 | 212k [135k–250k] | 7 | 1 / 1 | 0.36 |
| single-notes | 15 | 11/15 = 73% (48%–89%) | 27% | 0% | 92% | 6 of 30 | 78% | 2.0 | 91% | 3/7 | 0/8 | 311k [192k–358k] | 9 | 1 / 1 | 0.45 |
| fixed | 15 | 7/15 = 47% (25%–70%) | 53% | 0% | 75% | 9 of 33 | 51% | 2.2 | 93% | 0/8 | 0/7 | 206k [146k–306k] | 16 | 30 / 61 | 0.49 |
| adaptive | 15 | 7/15 = 47% (25%–70%) | 53% | 0% | 97% | 7 of 35 | 66% | 2.3 | 99% | 0/8 | 0/7 | 137k [120k–156k] | 10 | 27 / 53 | 0.30 |

Paired by task (exact sign test on tasks where exactly one system is correct):

- single vs single-notes: 15 tasks, only single correct 0, only single-notes correct 3, p = 0.250
- single vs fixed: 15 tasks, only single correct 2, only fixed correct 1, p = 1.000
- single vs adaptive: 15 tasks, only single correct 2, only adaptive correct 1, p = 1.000
- single-notes vs fixed: 15 tasks, only single-notes correct 4, only fixed correct 0, p = 0.125
- single-notes vs adaptive: 15 tasks, only single-notes correct 4, only adaptive correct 0, p = 0.125
- fixed vs adaptive: 15 tasks, only fixed correct 1, only adaptive correct 1, p = 1.000

This table is the operational view of the batch, with a Wilson interval over runs. The reported numbers come from python -m clinforma.eval.confirm (the hypotheses, and accuracy with its interval over tasks) and python -m clinforma.eval.describe (the outcome, gate, clarification and cost tables).

Failed follows analysis plan §9: a row whose failure_class is system_error is failed and not correct, and a cell that attempts.jsonl shows as crash_system and that has no row is one failed run in its system's denominator (it adds nothing to the other columns). In this table: 0 such rows, 0 such cells.

Time p50 / p90 use first-attempt rows only (no row comes from a rerun): a rerun replays from the response cache the calls that its earlier attempt got, so its seconds leave those calls out.

Must-ask answers received (key-matched) = per run on an underspecified task, the share of must-ask decisions whose sentence a logged answer contains (plan §3); the questions under an unmatched key were answered "No preference" and are counted beside it.

Repaired = wrong before the audit and right after (out of runs wrong before the audit); regressed = right before and wrong after (out of runs right before). Audit agree = share of the auditor's expected rows that the reference config reproduces on the auditor's own patients.
