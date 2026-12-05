## heldout-full-s1

| System | Runs | Correct (95% CI) | Runs but wrong | Failed | Must-ask answers received (key-matched) | Questions under an unmatched key | Clar. precision | Questions | Audit agree | Repaired | Regressed | Tokens median [IQR] | Calls | Time p50 / p90 (s), first attempts | $ list / run |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| single | 15 | 6/15 = 40% (20%–64%) | 60% | 0% | 67% | 0 of 15 | 90% | 1.0 | 94% | 1/10 | 0/5 | 119k [103k–184k] | 6 | 68 / 94 | 0.31 |
| fixed | 15 | 3/15 = 20% (7%–45%) | 80% | 0% | 73% | 5 of 26 | 76% | 1.7 | 95% | 0/12 | 0/3 | 129k [101k–243k] | 11 | 83 / 204 | 0.42 |
| adaptive | 15 | 2/15 = 13% (4%–38%) | 87% | 0% | 68% | 3 of 27 | 72% | 1.8 | 98% | 0/13 | 0/2 | 96k [73k–114k] | 8 | 62 / 79 | 0.23 |

Paired by task (exact sign test on tasks where exactly one system is correct):

- single vs fixed: 15 tasks, only single correct 3, only fixed correct 0, p = 0.250
- single vs adaptive: 15 tasks, only single correct 4, only adaptive correct 0, p = 0.125
- fixed vs adaptive: 15 tasks, only fixed correct 1, only adaptive correct 0, p = 1.000

This table is the operational view of the batch, with a Wilson interval over runs. The reported numbers come from python -m clinforma.eval.confirm (the hypotheses, and accuracy with its interval over tasks) and python -m clinforma.eval.describe (the outcome, gate, clarification and cost tables).

Failed follows analysis plan §9: a row whose failure_class is system_error is failed and not correct, and a cell that attempts.jsonl shows as crash_system and that has no row is one failed run in its system's denominator (it adds nothing to the other columns). In this table: 0 such rows, 0 such cells.

Time p50 / p90 use first-attempt rows only (no row comes from a rerun): a rerun replays from the response cache the calls that its earlier attempt got, so its seconds leave those calls out.

Must-ask answers received (key-matched) = per run on an underspecified task, the share of must-ask decisions whose sentence a logged answer contains (plan §3); the questions under an unmatched key were answered "No preference" and are counted beside it.

Repaired = wrong before the audit and right after (out of runs wrong before the audit); regressed = right before and wrong after (out of runs right before). Audit agree = share of the auditor's expected rows that the reference config reproduces on the auditor's own patients.
