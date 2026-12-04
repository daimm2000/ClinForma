# H05 notes

Type: 30-day readmission. Underspecified.

## Source criterion (Chia)

- Corpus: Chia, chia_without_scope.zip (figshare doi 10.6084/m9.figshare.11855817.v2), file `NCT02364648_inc.txt`, line 1
- Id: `NCT02364648_inc:1`
- Text (verbatim; only the trailing carriage return/space removed): "Stage 3 - 5 Chronic Kidney Disease"

Used as: a stage 3, 4 or 5 CKD (or end-stage renal disease) code from the index stay or an earlier stay.

## Decisions left out of request.md (must_ask)

One line per must_ask key: common default -> hidden answer (default / non-default).

- codes.ckd_stage_3_5: common default = stage-specific codes 585.3-585.6 and N18.3-N18.6, without unspecified-stage CKD -> hidden: same (default).
- outcome.boundary: common default = inclusive, a readmission at exactly 30 days counts -> hidden: exclusive, strictly less than 30 days (non-default).
- cohort.inclusion.ckd_stage_3_5: common default = when predicting at discharge, the index stay's diagnoses count along with earlier ones -> hidden: same (default).

## Authorship

- request.md, hidden_spec.yaml, must_ask.yaml, notes.md: the held-out authoring session (step 1).
- reference.yaml: a fresh general-purpose subagent (step 2), one per task, given only the task path and the steps; it read only hidden_spec.yaml and the reference documents (task_authoring.md, decision_point_keys.md, demo_vocab.md) and reported DONE. The authoring session did not open reference.yaml or the subagent's transcript before step 4.
- timelines.yaml: the held-out authoring session (step 3), from hidden_spec.yaml alone; event times computed with Python; expected rows assigned from hidden_spec.yaml, without running check_task or aces_runner.

## check_task (step 4)

First run of check_task --no-mutation on 2026-12-03: PASS. The reference reproduced every expected row of the 8 step-3 patients and nothing else, so there were no disagreements to settle. Demo data: 58 rows, 12 positive, 14 patients.

## Mutation check (step 5)

The first mutation run left 2 surviving mutants. Added 1 patients (9105009), each with its expected rows written from hidden_spec.yaml before check_task was run on it:

- 9105009 (cohort.exclusion.in_hospital_death): CKD stage 3 stay discharged home; 60 days later an admission and a died discharge at the same minute.

The reference reproduced the expected rows of every added patient, so there were no new disagreements.

Waived 1 mutants in mutation_waivers.yaml, each because it cannot change a label in realistic data (the reason is given there); each was applied by hand to a copy of reference.yaml and gave identical demo rows with aces_runner.

Final check_task: PASS; mutants: 9 total, 0 surviving, 1 waived, 0 invalid (config no longer runs).

## Round 2 (2026-12-04)

- Source wording: the Chia criterion above was read from the corpus file in this session (copied verbatim in round 1, re-checked against the file in round 2).
- Step 3: no change needed (no code away from a discharge time, no code used after the prediction time, no zero-length window, predicates already hold beyond the demo).
- Step 4: every key whose hidden answer differs from the usual definition is stated in request.md or is must-ask; nothing added.
- Step 5 (one decision, several keys): appended the codes.ckd_stage_3_5 sentence to existing key cohort.inclusion.ckd_stage_3_5. Aliases: every parametric key now has 4-8.
- Step 6 (alternatives/): one file per must-ask key, written from reference.yaml:
  - codes.ckd_stage_3_5: CKD stage 3-5 also includes CKD of unspecified stage (ICD-9 585.9, ICD-10 N18.9), in addition to the stage-specific codes 585.3-585.6 and N18.3-N18.6. Changes 1 hidden patient(s) (9105003) and 11 demo patient(s); differs in predicates.ckd_stage_3_5.code.regex.
  - outcome.boundary: The 30-day window end is inclusive: a readmission exactly 30 days (to the minute) after discharge counts. Changes 1 hidden patient(s) (9105001) and 0 demo patient(s); differs in windows.target.end_inclusive.
  - cohort.inclusion.ckd_stage_3_5: Only CKD stage 3-5 codes from earlier stays count (coded at or before the index admission); the index stay's own diagnoses do not qualify it. Changes 6 hidden patient(s) (9105001, 9105002, 9105005, 9105006, 9105007, 9105009) and 14 demo patient(s); differs in windows.ckd_history.end.
- Step 7: patients written in the round-1 mutation round carry `[added-after-check]`. No threshold mutant survived; no patient added.
- Final check_task (check_after.txt): PASS, mutants: 9 total, 0 surviving, 1 waived, 0 invalid (config no longer runs).
- Second reference: reference_g.yaml (gemini-3.8-flash, written by `second_reference --force` after hidden_spec.yaml was final) gives the same rows as reference.yaml on the demo data and on every hidden patient (compare_refs: SAME); nothing to settle.
