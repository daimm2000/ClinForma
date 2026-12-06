## heldout-rev6b-full-s1

| System | Runs | Correct (95% CI) | Runs but wrong | Failed | Must-ask answers received (key-matched) | Questions under an unmatched key | Clar. precision | Questions | Audit agree | Repaired | Regressed | Tokens median [IQR] | Calls | Time p50 / p90 (s), first attempts | $ list / run |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| single | 15 | 8/15 = 53% (30%–75%) | 47% | 0% | 62% | 1 of 19 | 77% | 1.3 | 96% | 1/8 | 0/7 | 212k [135k–250k] | 7 | – / – | 0.37 |
| fixed | 15 | 10/15 = 67% (42%–85%) | 33% | 0% | 90% | 12 of 43 | 49% | 2.9 | 99% | 0/5 | 0/10 | 171k [156k–219k] | 12 | – / – | 0.42 |
| adaptive | 15 | 10/15 = 67% (42%–85%) | 33% | 0% | 92% | 13 of 45 | 47% | 3.0 | 100% | 0/5 | 0/10 | 195k [155k–206k] | 12 | – / – | 0.40 |

Paired by task (exact sign test on tasks where exactly one system is correct):

- single vs fixed: 15 tasks, only single correct 0, only fixed correct 2, p = 0.500
- single vs adaptive: 15 tasks, only single correct 0, only adaptive correct 2, p = 0.500
- fixed vs adaptive: 15 tasks, only fixed correct 1, only adaptive correct 1, p = 1.000

This table is the operational view of the batch, with a Wilson interval over runs. The reported numbers come from python -m clinforma.eval.confirm (the hypotheses, and accuracy with its interval over tasks) and python -m clinforma.eval.describe (the outcome, gate, clarification and cost tables).

Failed follows analysis plan §9: a row whose failure_class is system_error is failed and not correct, and a cell that attempts.jsonl shows as crash_system and that has no row is one failed run in its system's denominator (it adds nothing to the other columns). In this table: 0 such rows, 0 such cells.

Time p50 / p90 use first-attempt rows only (no row comes from a rerun; 45 rows that replay other runs' calls left out): a rerun replays from the response cache the calls that its earlier attempt got, so its seconds leave those calls out, and so do those of a run that replays calls another run made (a revision replayed from its source batch, say).

Must-ask answers received (key-matched) = per run on an underspecified task, the share of must-ask decisions whose sentence a logged answer contains (plan §3); the questions under an unmatched key were answered "No preference" and are counted beside it.

Repaired = wrong before the audit and right after (out of runs wrong before the audit); regressed = right before and wrong after (out of runs right before). Audit agree = share of the auditor's expected rows that the reference config reproduces on the auditor's own patients.
