# When the adaptive graph helps: heldout-rev1-full

45 scored runs; systems: single, fixed, adaptive. The proposal's question is whether involving only the relevant specialty agents makes the translation more correct and cheaper; its three adaptive parts are which specialists take part (a), what they exchange (b) and when the audit asks for more consultation (c). Then what skipping cost (d), and the adaptive and fixed runs side by side (e). Descriptive only: counts, no test (analysis plan §11). Correct means correct on full MIMIC-IV and the hidden patients: the folder's full-data verdicts, as in every other table. Held-out batch: aggregate tables only, as describe gives them (CLAUDE.md hard rule 2): no task, key, question or code is named, no value is given per task, and the figure is over all tasks. The per-task tables are for Howie's eyes only: `--per-task` writes them into adaptivity_tasks.md.

- Tokens: spent for every system (analysis plan §3: without the replays within a run): every score row of the labels compared (fixed, adaptive) holds it.

## a. Which specialists took part (adaptive graph)

A task needs a specialist when a code of its reference config's predicates is of the specialist's domain: the code families its profile names (ICU stays, procedures and infusions: critical care; lab and chart measurements: lab; medications: pharmacy; creatinine: nephrology too) and the ICD diagnosis and procedure codes of each domain (heart: cardiology; kidney failure and dialysis: nephrology; sepsis and ventilation: critical care). A threshold (a value bound in the reference, or a `codes.<concept>.threshold` key in the hidden spec) needs the lab specialist, its owner in the frozen key list. Admission, discharge, death and demographic codes are the planner's. *Called*: what triage recorded (`triage.called`: the specialists it selected and the owners of the concepts it found).

| System | Runs with a triage record | Relevant specialists (summed over runs) | Relevant, called | Relevant, not called | Called, not relevant | Runs that called every relevant one | Runs calling 0 / 1 / 2 or more |
|---|---|---|---|---|---|---|---|
| adaptive | 15 of 15 | 16 | 16 | 0 | 4 | 15 of 15 | 0 / 10 / 5 |

Codes no rule covers: 5.

## b. What was exchanged

Per role: the fields of the final spec whose value it set (`decided_by`; *user*: set by an answer, *triage*: stated in the request), the questions it asked, how many of them received a must-ask answer (key-matched: the answer carries the decision's sentence, as the scorer reads received) and how many were filed under a key that matched no hidden-spec key, and its tokens per run (over the runs whose tokens count: not those that ended in a system failure or got no reply, analysis plan §3).

**single**: 15 runs, 15 with a saved state; tokens (spent) over 15 runs.

| Role | Fields in the final spec | Questions asked | With a must-ask answer (key-matched) | Under an unmatched key | Tokens per run (mean, spent) | Runs with calls |
|---|---|---|---|---|---|---|
| single | 165 | 19 | 15 | 1 | 208,613 | 15 of 15 |
| user | 19 | 0 | 0 | 0 | – | – |

**fixed**: 15 runs, 15 with a saved state; tokens (spent) over 14 runs; left out of the tokens: system failure 1.

| Role | Fields in the final spec | Questions asked | With a must-ask answer (key-matched) | Under an unmatched key | Tokens per run (mean, spent) | Runs with calls |
|---|---|---|---|---|---|---|
| triage | 79 | 0 | 0 | 0 | 12,626 | 14 of 14 |
| planner | 65 | 10 | 8 | 1 | 17,603 | 14 of 14 |
| specialist:cardiology | 4 | 3 | 2 | 0 | 16,390 | 14 of 14 |
| specialist:critical_care | 12 | 7 | 2 | 5 | 28,803 | 14 of 14 |
| specialist:lab | 7 | 5 | 4 | 1 | 21,849 | 14 of 14 |
| specialist:nephrology | 5 | 6 | 2 | 0 | 22,262 | 14 of 14 |
| specialist:pharmacy | 0 | 0 | 0 | 0 | 10,947 | 14 of 14 |
| implementer | 0 | 0 | 0 | 0 | 17,324 | 14 of 14 |
| auditor | 0 | 0 | 0 | 0 | 20,546 | 14 of 14 |
| user | 24 | 0 | 0 | 0 | – | – |

**adaptive**: 15 runs, 15 with a saved state; tokens (spent) over 15 runs.

| Role | Fields in the final spec | Questions asked | With a must-ask answer (key-matched) | Under an unmatched key | Tokens per run (mean, spent) | Runs with calls |
|---|---|---|---|---|---|---|
| triage | 64 | 0 | 0 | 0 | 12,806 | 15 of 15 |
| planner | 79 | 16 | 14 | 1 | 17,597 | 15 of 15 |
| specialist:cardiology | 5 | 1 | 1 | 0 | 3,190 | 2 of 15 |
| specialist:critical_care | 14 | 8 | 3 | 5 | 24,240 | 9 of 15 |
| specialist:lab | 7 | 4 | 3 | 1 | 8,101 | 3 of 15 |
| specialist:nephrology | 5 | 6 | 3 | 0 | 14,444 | 6 of 15 |
| implementer | 0 | 0 | 0 | 0 | 17,761 | 15 of 15 |
| auditor | 0 | 0 | 0 | 0 | 21,378 | 15 of 15 |
| user | 28 | 0 | 0 | 0 | – | – |

## c. Audit-driven consultation

The auditor writes its patients from the spec and runs the config on them. In the adaptive graph it then classifies each failing patient: a config bug goes back to the implementer, an expectation error is corrected by the auditor (once per patient), and a spec ambiguity goes to the owner of the field (the planner or a specialist), who is consulted again and may ask the user. The fixed workflow sends every failure to the implementer and has every specialist review the config. *Runs with a repair round*: the runs that began one, including a run stopped inside it (at the token cap or on an error); a question belongs to the repair round its trace puts it in. *Repaired*: not correct before the audit, correct after; *regressed*: the reverse (as the auditor-as-a-gate table counts them). Traces written before Dec 3, 13:21 hold no review record: those runs' verdicts are not recorded.

| System | Runs | Audited | Audit rounds | Rounds whose config failed on the patients | Failing patient results | Runs with a repair round | Repaired | Regressed |
|---|---|---|---|---|---|---|---|---|
| fixed | 15 | 14 | 23 | 0 | 28 | 3 | 0 | 0 |
| adaptive | 15 | 15 | 16 | 0 | 1 | 1 | 0 | 0 |

| System | Runs whose reviews are not recorded | Verdicts: config bug / spec ambiguity / expectation error / other | Sent to: implementer / auditor / planner / specialist | Consultations: planner / specialist | Consultations that asked the user | Verdicts whose owner then asked | Repair-round questions |
|---|---|---|---|---|---|---|---|
| adaptive | 0 | 0 / 0 / 1 / 0 | 0 / 1 / 0 / 0 | 0 / 0 | 0 | 0 | 0, 0 with a must-ask answer |

| System | Runs whose reviews are not recorded | Review issues of the specialists | By specialist |
|---|---|---|---|
| fixed | 0 | 18 | specialist:cardiology 6, specialist:lab 6, specialist:nephrology 3, specialist:pharmacy 3 |

## d. The cost of skipping

Each adaptive run beside the fixed run of the same task and run index; a run without such a partner (a crash, an unresolved cell) is in no pair, and the totals say how many. *Skipped*: the specialists the adaptive run did not call (the fixed workflow calls every one). The tokens the fixed run spent on them, and whether it got from them something the adaptive run lacks: a field of the final spec (no field under a matching key), a question (no question under a matching key), or a must-ask answer (a decision the adaptive run did not receive; not recorded for a pair whose answers cannot be scored, such as one whose task folder was not found).

| Adaptive label | Pairs | Fixed tokens on the skipped specialists (spent) | Pairs: a field from them the adaptive run lacks | ... a question | ... a must-ask answer |
|---|---|---|---|---|---|
| adaptive | 15 | 605,231 (43,231 per pair) | 0 | 1 | 0 |

## e. Adaptive and fixed side by side

Per task and run index: correct, the specialists called, the questions, the must-ask answers received (key-matched) and, with coverage.jsonl, the decisions asked about (by example patient), and tokens. *Differs*: what differs between the two runs. A run without a partner of the same task and run index is in no pair; the totals say how many.

| Adaptive label | Pairs | Correct: adaptive / fixed | Only the adaptive run correct | Only the fixed run correct | Differ in must-ask answers received | Differ in decisions asked about (by example patient) | Candidate tasks | Tokens per run: adaptive / fixed (spent; mean over the pairs with both) |
|---|---|---|---|---|---|---|---|---|
| adaptive | 15 | 7 / 6 | 2 | 1 | 4 | 4 | 7 | 121,030 / 168,350 (over 14 of 15 pairs) |

Figure: `fig_adaptivity.png` (and a PDF copy): over all tasks, the share of paired runs correct and the tokens per run, the fixed workflow (circle) beside the adaptive graph (diamond); the totals above are its table view.

Produced by `python -m clinforma.eval.adaptivity` (clinforma-adaptivity/1) at commit 3556accf57ae.
