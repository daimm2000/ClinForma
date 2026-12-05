## Full-data reference check (Dec 4)

Before the batch, the development session ran every reference, second reference and alternative of the frozen set (tag `heldout-freeze`) on full MIMIC-IV. All ran. None was empty, and none gave a single label. On one task the two references gave different rows. Howie lifted the freeze for this one correction.

### The numbers (aggregate counts from the full data, as received)

- Task H13 (prolonged ICU stay).
- `reference.yaml`: 48071 rows of 48071 patients, 18380 with label 1.
- `reference_g.yaml` against `reference.yaml`:
  - rows only the reference has: 0;
  - rows only the second reference has: 0;
  - label changes: 3189.
- Under S1 (patients with a discharge and an admission at the same minute left out), the two references still differ.

### How it was settled

The two configs went into a folder `_settle`, with all comments removed, as config A and config B. The order came from `echo $((RANDOM % 2))`, which gave 0: `reference.yaml` = A, `reference_g.yaml` = B. `differences.md` described every difference by A and B only, together with the numbers.

A fresh subagent got only Howie's brief. It read only `_settle`, `task_authoring.md` and `demo_vocab.md`, and gave a verdict per difference. The authoring session agreed with every verdict, so no second subagent was needed. The subagent also found that the differences can give the counts: difference 7 alone can, and nothing else is needed. `_settle` was deleted afterwards.

### Every difference, the verdicts and what was done

| # | Difference (reference vs second reference) | Rows it can produce | Shown by a hidden patient before | Subagent verdict | Authoring session | Done |
|---|---|---|---|---|---|---|
| 1 | Code patterns `^X//.*` vs `^X//` (ICU admission, ICU discharge, hospital discharge); DIED and MEDS_DEATH identical | none (the same prefix test) | not applicable | both | agree | nothing |
| 2 | Early exit: one `or(icu_discharge, hosp_discharge, death)` counted 0 vs three separate counts of 0; same window [ICU admission, + 24 h], both ends included | none (equivalent) | not applicable | both | agree | nothing |
| 3 | Death in the ICU stay: `or(death, died_in_hospital)` counted 0 vs two separate counts of 0; same `start -> icu_discharge` window | none (equivalent) | not applicable | both | agree | nothing |
| 4 | First ICU stay only (window with no earlier ICU admission): identical apart from the name | none | not applicable | both | agree | nothing |
| 5 | Trigger `icu_admission`: identical | none | not applicable | both | agree | nothing |
| 6 | Prediction time: a separate input window ending at ICU admission + 24 h vs `index_timestamp` on the early-exit window ending at the same time | none (same time; the input window has no constraint) | not applicable | both | agree | nothing |
| 7 | Label. The reference: true when the first ICU discharge after the ICU admission is at or after + 72 h. The second reference: true when any ICU discharge falls from + 72 h to + 72 h + 30 days. | label changes only, in two directions (7a, 7b below) | 7a: yes (9113010 and 3 demo patients); 7b: no | A (the reference), by outcome.event: "The stay ends at the first ICU discharge (^ICU_DISCHARGE//) after the ICU admission; the label is true when that ICU discharge is at or after ICU admission + 72 hours." | agree | case b: `reference_g.yaml` kept; recorded in H13/notes.md; hidden patient added for 7b |

The two ways the label can differ:

- **7a.** The first ICU stay is shorter than 72 h, and an ICU readmission's discharge falls between + 72 h and + 72 h + 30 days. The reference says false and the second reference says true.
- **7b.** The first ICU stay is longer than 72 h + 30 days. The reference says true and the second reference says false.

Neither direction depends on events at the same minute, which fits S1.

### Changes

- **H13/timelines.yaml:** added hidden patient 9113011, tagged `[added-after-check]`. Its first ICU stay lasts 35 days, it leaves alive, and the hospital discharge comes 5 days later. Expected: one row at ICU admission + 24 h, label true, written from hidden_spec.yaml before check_task ran. `reference.yaml` gives true and `reference_g.yaml` gives false, so the patient shows difference 7b.
- **H13/notes.md:** new section "Full-data reference check (Dec 4)", recording every difference, the sentence of hidden_spec.yaml that decides the label, and that the difference shows on the full data.
- **Unchanged:** hidden_spec.yaml, reference.yaml, reference_g.yaml, must_ask.yaml, alternatives/ and every other task. No must-ask decision was added. `changed_after_first_pass` stays `unchanged`: no definition and no request changed.
- **review.md:** the H13 cell of the summary table now names both hidden patients.

### Checks

- **check_task H13:** PASS. Demo data 79 rows, 34 positive, 79 patients. Mutants: 16 total, 0 surviving, 5 waived.
- **Step 8a (check_after.txt):** PASS for all 15 tasks and for tasks.yaml. The only warning left is H08's single label value on the demo data; its reason is in H08/notes.md.
- **compare_refs H13 (compare_refs_fullrefs.txt):** DIFFERENT on 3 demo patients (10001217, 10021938, 10031757: 7a) and on hidden patients 9113010 (7a) and 9113011 (7b). All are settled for reference.yaml as above.
- **Step 8c:** kit commit d546941. `shasum -a 256 task_authoring.md`: 0b98c21bdc19723a9a588cd68bc940888d085e05a1219bf9cfcb1d3e2da9e641.

### Counts

- Tasks changed: 1 (H13).
- reference.yaml files changed: 0.
- hidden_spec.yaml files changed: 0.
- Second references written again: 0.
- Must-ask decisions added: 0.
- Hidden patients added: 1.
- Second references kept although they differ from the reference (settled for the reference and recorded): 2 (H12: hidden patient 9112005, the age boundary; H13: as above).
