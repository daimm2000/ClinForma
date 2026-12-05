DEMO PREVIEW, not a result: correctness here is on the 100 demo patients and the hidden patients, not on full MIMIC-IV (analysis plan §3).

## dev-r3

| System | Runs | Correct (95% CI) | Runs but wrong | Failed | Must-ask answers received (key-matched) | Questions under an unmatched key | Clar. precision | Questions | Audit agree | Repaired | Regressed | Tokens median [IQR] | Calls | Time p50 / p90 (s), first attempts | $ list / run |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| single | 15 | 6/15 = 40% (20%–64%) | 60% | 0% | 64% | 0 of 38 | 49% | 2.5 | 92% | 2/11 | 0/4 | 234k [219k–286k] | 8 | 65 / 111 | 0.39 |
| fixed | 15 | 8/15 = 53% (30%–75%) | 47% | 0% | 85% | 5 of 52 | 43% | 3.5 | 93% | 0/7 | 0/8 | 153k [139k–195k] | 12 | 96 / 120 | 0.38 |
| adaptive | 15 | 8/15 = 53% (30%–75%) | 47% | 0% | 82% | 5 of 52 | 42% | 3.5 | 96% | 0/7 | 0/8 | 109k [102k–151k] | 8 | 62 / 88 | 0.27 |

Paired by task (exact sign test on tasks where exactly one system is correct):

- single vs fixed: 15 tasks, only single correct 2, only fixed correct 4, p = 0.688
- single vs adaptive: 15 tasks, only single correct 2, only adaptive correct 4, p = 0.688
- fixed vs adaptive: 15 tasks, only fixed correct 0, only adaptive correct 0, p = 1.000

This table is the operational view of the batch, with a Wilson interval over runs. The reported numbers come from python -m clinforma.eval.confirm (the hypotheses, and accuracy with its interval over tasks) and python -m clinforma.eval.describe (the outcome, gate, clarification and cost tables).

Failed follows analysis plan §9: a row whose failure_class is system_error is failed and not correct, and a cell that attempts.jsonl shows as crash_system and that has no row is one failed run in its system's denominator (it adds nothing to the other columns). In this table: 0 such rows, 0 such cells.

Time p50 / p90 use first-attempt rows only (no row comes from a rerun): a rerun replays from the response cache the calls that its earlier attempt got, so its seconds leave those calls out.

Must-ask answers received (key-matched) = per run on an underspecified task, the share of must-ask decisions whose sentence a logged answer contains (plan §3); the questions under an unmatched key were answered "No preference" and are counted beside it.

Repaired = wrong before the audit and right after (out of runs wrong before the audit); regressed = right before and wrong after (out of runs right before). Audit agree = share of the auditor's expected rows that the reference config reproduces on the auditor's own patients.

### Per task

| Task | single | fixed | adaptive |
|---|---|---|---|
| hf_readmission_30d | correct (q 2, rec 67%, 294k) | correct (q 4, rec 100%, 173k) | correct (q 4, rec 100%, 158k) |
| md_icu_transfer_24h | correct (q 4, rec 100%, 253k) | correct (q 4, rec 100%, 143k) | correct (q 4, rec 100%, 132k) |
| md_lab_acidosis | wrong (q 4, rec 100%, 316k) | wrong (q 4, rec 100%, 153k) | wrong (q 4, rec 100%, 234k) |
| md_lab_acidosis_full | wrong (q 3, rec –, 375k) | wrong (q 3, rec –, 453k) | wrong (q 3, rec –, 131k) |
| md_lab_thrombocytopenia | wrong (q 3, rec 50%, 214k) | wrong (q 4, rec 50%, 197k) | wrong (q 4, rec 50%, 175k) |
| md_mort_hosp_48h | wrong (q 2, rec 50%, 231k) | correct (q 2, rec 100%, 93k) | correct (q 2, rec 100%, 68k) |
| md_pdmort_32d | wrong (q 4, rec 67%, 222k) | wrong (q 4, rec 33%, 213k) | wrong (q 4, rec 33%, 103k) |
| md_pdmort_32d_full | correct (q 0, rec –, 108k) | wrong (q 3, rec –, 132k) | wrong (q 4, rec –, 79k) |
| md_readm_cad_30d | correct (q 2, rec 50%, 254k) | correct (q 4, rec 100%, 192k) | correct (q 4, rec 100%, 143k) |
| md_readm_ckd_30d | wrong (q 2, rec 0%, 277k) | correct (q 4, rec 100%, 172k) | correct (q 4, rec 100%, 105k) |
| md_readm_icu_same_stay | wrong (q 2, rec 33%, 192k) | correct (q 3, rec 67%, 145k) | correct (q 2, rec 33%, 101k) |
| md_readm_icu_same_stay_full | wrong (q 0, rec –, 120k) | wrong (q 1, rec –, 134k) | wrong (q 1, rec –, 107k) |
| meds_dev_hyponatremia | correct (q 4, rec 100%, 368k) | wrong (q 4, rec 67%, 254k) | wrong (q 4, rec 67%, 177k) |
| meds_dev_mortality_in_icu | correct (q 2, rec 100%, 233k) | correct (q 4, rec 100%, 153k) | correct (q 4, rec 100%, 109k) |
| readmission_30d_plain | wrong (q 4, rec 50%, 223k) | correct (q 4, rec 100%, 115k) | correct (q 4, rec 100%, 72k) |
