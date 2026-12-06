DEMO PREVIEW, not a result: correctness here is on the 100 demo patients and the hidden patients, not on full MIMIC-IV (analysis plan §3).

## dev-r5b-r

| System | Runs | Correct (95% CI) | Runs but wrong | Failed | Must-ask answers received (key-matched) | Questions under an unmatched key | Clar. precision | Questions | Audit agree | Repaired | Regressed | Tokens median [IQR] | Calls | Time p50 / p90 (s), first attempts | $ list / run |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| single | 15 | 6/15 = 40% (20%–64%) | 60% | 0% | 64% | 0 of 38 | 49% | 2.5 | 92% | 2/11 | 0/4 | 234k [219k–286k] | 8 | – / – | 0.39 |
| fixed | 15 | 9/15 = 60% (36%–80%) | 40% | 0% | 88% | 4 of 53 | 43% | 3.5 | 99% | 0/6 | 0/9 | 146k [136k–158k] | 12 | – / – | 0.29 |
| adaptive | 15 | 9/15 = 60% (36%–80%) | 40% | 0% | 90% | 4 of 54 | 45% | 3.6 | 97% | 0/6 | 0/9 | 151k [108k–170k] | 11 | – / – | 0.34 |

Paired by task (exact sign test on tasks where exactly one system is correct):

- single vs fixed: 15 tasks, only single correct 1, only fixed correct 4, p = 0.375
- single vs adaptive: 15 tasks, only single correct 1, only adaptive correct 4, p = 0.375
- fixed vs adaptive: 15 tasks, only fixed correct 1, only adaptive correct 1, p = 1.000

This table is the operational view of the batch, with a Wilson interval over runs. The reported numbers come from python -m clinforma.eval.confirm (the hypotheses, and accuracy with its interval over tasks) and python -m clinforma.eval.describe (the outcome, gate, clarification and cost tables).

Failed follows analysis plan §9: a row whose failure_class is system_error is failed and not correct, and a cell that attempts.jsonl shows as crash_system and that has no row is one failed run in its system's denominator (it adds nothing to the other columns). In this table: 0 such rows, 0 such cells.

Time p50 / p90 use first-attempt rows only (no row comes from a rerun; 45 rows that replay other runs' calls left out): a rerun replays from the response cache the calls that its earlier attempt got, so its seconds leave those calls out, and so do those of a run that replays calls another run made (a revision replayed from its source batch, say).

Must-ask answers received (key-matched) = per run on an underspecified task, the share of must-ask decisions whose sentence a logged answer contains (plan §3); the questions under an unmatched key were answered "No preference" and are counted beside it.

Repaired = wrong before the audit and right after (out of runs wrong before the audit); regressed = right before and wrong after (out of runs right before). Audit agree = share of the auditor's expected rows that the reference config reproduces on the auditor's own patients.

### Per task

| Task | single | fixed | adaptive |
|---|---|---|---|
| hf_readmission_30d | correct (q 2, rec 67%, 294k) | correct (q 4, rec 100%, 147k) | correct (q 4, rec 100%, 154k) |
| md_icu_transfer_24h | correct (q 4, rec 100%, 253k) | correct (q 4, rec 100%, 161k) | correct (q 4, rec 100%, 149k) |
| md_lab_acidosis | wrong (q 4, rec 100%, 316k) | wrong (q 4, rec 100%, 171k) | wrong (q 4, rec 100%, 185k) |
| md_lab_acidosis_full | wrong (q 3, rec –, 375k) | wrong (q 4, rec –, 202k) | wrong (q 4, rec –, 251k) |
| md_lab_thrombocytopenia | wrong (q 3, rec 50%, 214k) | wrong (q 4, rec 50%, 134k) | wrong (q 4, rec 50%, 174k) |
| md_mort_hosp_48h | wrong (q 2, rec 50%, 231k) | correct (q 2, rec 100%, 95k) | correct (q 2, rec 100%, 75k) |
| md_pdmort_32d | wrong (q 4, rec 67%, 222k) | wrong (q 4, rec 33%, 136k) | wrong (q 4, rec 67%, 109k) |
| md_pdmort_32d_full | correct (q 0, rec –, 108k) | wrong (q 2, rec –, 134k) | wrong (q 3, rec –, 86k) |
| md_readm_cad_30d | correct (q 2, rec 50%, 254k) | correct (q 4, rec 100%, 145k) | correct (q 4, rec 100%, 155k) |
| md_readm_ckd_30d | wrong (q 2, rec 0%, 277k) | correct (q 4, rec 100%, 152k) | correct (q 4, rec 100%, 104k) |
| md_readm_icu_same_stay | wrong (q 2, rec 33%, 192k) | correct (q 4, rec 67%, 142k) | wrong (q 4, rec 67%, 165k) |
| md_readm_icu_same_stay_full | wrong (q 0, rec –, 120k) | wrong (q 1, rec –, 143k) | correct (q 1, rec –, 150k) |
| meds_dev_hyponatremia | correct (q 4, rec 100%, 368k) | correct (q 4, rec 100%, 236k) | correct (q 4, rec 100%, 204k) |
| meds_dev_mortality_in_icu | correct (q 2, rec 100%, 233k) | correct (q 4, rec 100%, 154k) | correct (q 4, rec 100%, 148k) |
| readmission_30d_plain | wrong (q 4, rec 50%, 223k) | correct (q 4, rec 100%, 118k) | correct (q 4, rec 100%, 106k) |
