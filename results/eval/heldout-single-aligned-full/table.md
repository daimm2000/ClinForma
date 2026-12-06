## heldout-single-aligned-full

| System | Runs | Correct (95% CI) | Runs but wrong | Failed | Must-ask answers received (key-matched) | Questions under an unmatched key | Clar. precision | Questions | Audit agree | Repaired | Regressed | Tokens median [IQR] | Calls | Time p50 / p90 (s), first attempts | $ list / run |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| single | 15 | 8/15 = 53% (30%–75%) | 47% | 0% | 62% | 1 of 19 | 77% | 1.3 | 96% | 1/8 | 0/7 | 212k [135k–250k] | 7 | 1 / 1 | 0.37 |
| single-aligned | 15 | 9/15 = 60% (36%–80%) | 40% | 0% | 78% | 8 of 32 | 58% | 2.1 | 97% | 1/7 | 0/8 | 307k [229k–369k] | 10 | 101 / 149 | 0.53 |
| fixed | 15 | 10/15 = 67% (42%–85%) | 33% | 0% | 90% | 12 of 43 | 49% | 2.9 | 99% | 0/5 | 0/10 | 171k [156k–219k] | 12 | 1 / 2 | 0.42 |
| adaptive | 15 | 8/15 = 53% (30%–75%) | 47% | 0% | 87% | 14 of 45 | 45% | 3.0 | 99% | 0/6 | 1/9 | 156k [125k–172k] | 10 | 1 / 1 | 0.32 |

Paired by task (exact sign test on tasks where exactly one system is correct):

- single vs single-aligned: 15 tasks, only single correct 1, only single-aligned correct 2, p = 1.000
- single vs fixed: 15 tasks, only single correct 0, only fixed correct 2, p = 0.500
- single vs adaptive: 15 tasks, only single correct 1, only adaptive correct 1, p = 1.000
- single-aligned vs fixed: 15 tasks, only single-aligned correct 0, only fixed correct 1, p = 1.000
- single-aligned vs adaptive: 15 tasks, only single-aligned correct 2, only adaptive correct 1, p = 1.000
- fixed vs adaptive: 15 tasks, only fixed correct 2, only adaptive correct 0, p = 0.500

This table is the operational view of the batch, with a Wilson interval over runs. The reported numbers come from python -m clinforma.eval.confirm (the hypotheses, and accuracy with its interval over tasks) and python -m clinforma.eval.describe (the outcome, gate, clarification and cost tables).

Failed follows analysis plan §9: a row whose failure_class is system_error is failed and not correct, and a cell that attempts.jsonl shows as crash_system and that has no row is one failed run in its system's denominator (it adds nothing to the other columns). In this table: 0 such rows, 0 such cells.

Time p50 / p90 use first-attempt rows only (no row comes from a rerun): a rerun replays from the response cache the calls that its earlier attempt got, so its seconds leave those calls out.

Must-ask answers received (key-matched) = per run on an underspecified task, the share of must-ask decisions whose sentence a logged answer contains (plan §3); the questions under an unmatched key were answered "No preference" and are counted beside it.

Repaired = wrong before the audit and right after (out of runs wrong before the audit); regressed = right before and wrong after (out of runs right before). Audit agree = share of the auditor's expected rows that the reference config reproduces on the auditor's own patients.
