# H07 notes

Type: abnormal lab (hyperkalemia) in the next 24 h. Underspecified.

## Source criterion (Chia)

- Corpus: Chia, chia_without_scope.zip (figshare doi 10.6084/m9.figshare.11855817.v2), file `NCT00343668_inc.txt`, line 7
- Id: `NCT00343668_inc:7`
- Text (verbatim; only the trailing carriage return/space removed): "Adequate kidney function (serum creatinine < 1.5 mg/dL)"

Used as: at least one serum creatinine in the first 24 h of the admission, all below 1.5 mg/dL. The request spells out how the criterion is applied; the threshold value comes from the criterion.

## Decisions left out of request.md (must_ask)

One line per must_ask key: common default -> hidden answer (default / non-default).

- codes.potassium.threshold: common default = hyperkalemia above the upper reference limit, potassium > 5.0 mEq/L (or >= 5.5) -> hidden: >= 6.0 mEq/L (non-default).
- outcome.censoring: common default = keep patients discharged or dying during the outcome window and label from recorded results -> hidden: same (default).

## Authorship

- request.md, hidden_spec.yaml, must_ask.yaml, notes.md: the held-out authoring session (step 1).
- reference.yaml: a fresh general-purpose subagent (step 2), one per task, given only the task path and the steps; it read only hidden_spec.yaml and the reference documents (task_authoring.md, decision_point_keys.md, demo_vocab.md) and reported DONE. The authoring session did not open reference.yaml or the subagent's transcript before step 4.
- timelines.yaml: the held-out authoring session (step 3), from hidden_spec.yaml alone; event times computed with Python; expected rows assigned from hidden_spec.yaml, without running check_task or aces_runner.

## check_task (step 4)

First run of check_task --no-mutation on 2026-12-03: PASS. The reference reproduced every expected row of the 8 step-3 patients and nothing else, so there were no disagreements to settle. Demo data: 160 rows, 1 positive, 81 patients.

## Mutation check (step 5)

The first mutation run left 8 surviving mutants. Added 6 patients (9107009, 9107010, 9107011, 9107012, 9107013, 9107014), each with its expected rows written from hidden_spec.yaml before check_task was run on it:

- 9107009 (cohort.inclusion.adequate_kidney_function): only creatinine 1.0 at the admission minute in the first day; potassium 6.5 at 30 h.
- 9107010 (cohort.inclusion.adequate_kidney_function): only creatinine 1.0 exactly 24 h after admission in the first day; potassium 6.5 at 30 h.
- 9107011 (cohort.inclusion.adequate_kidney_function): creatinine 1.0 at 3 h and 1.6 at 24 h 30 min; potassium 4.0 at 30 h.
- 9107012 (cohort.exclusion.early_exit): creatinine 1.0 at 3 h; discharged home 20 h after admission.
- 9107013 (outcome.window): creatinine 1.0 at 3 h; potassium 6.5 at 48 h 30 min.
- 9107014 (codes.potassium.threshold, codes.potassium): creatinine 1.0 at 3 h; whole-blood potassium exactly 6.0 at 30 h.

The reference reproduced the expected rows of every added patient, so there were no new disagreements.

Waived 1 mutants in mutation_waivers.yaml, each because it cannot change a label in realistic data (the reason is given there); each was applied by hand to a copy of reference.yaml and gave identical demo rows with aces_runner.

Final check_task: PASS; mutants: 17 total, 0 surviving, 1 waived, 0 invalid (config no longer runs).

## Round 2 (2026-12-04)

- Source wording: the Chia criterion above was read from the corpus file in this session (copied verbatim in round 1, re-checked against the file in round 2).
- Step 3e: the notes and values of `codes.creatinine` and `codes.potassium` now say that results recorded without a unit (//UNK, //N/A) do not count. The reference already used exactly the unit codes, so no config or row changed; not redone.
- Step 4: every key whose hidden answer differs from the usual definition is stated in request.md or is must-ask; nothing added.
- Step 5 (one decision, several keys): appended the codes.potassium.threshold sentence to existing key outcome.event; added key cohort.exclusion.discharge_or_death_in_window (same decision as outcome.censoring); added key cohort.inclusion.full_outcome_window (same decision as outcome.censoring). Aliases: every parametric key now has 4-8.
- Step 6 (alternatives/): one file per must-ask key, written from reference.yaml:
  - codes.potassium.threshold: Hyperkalemia means potassium above 5.0 mEq/L (exclusive), for both the serum/plasma and the whole-blood potassium. Changes 1 hidden patient(s) (9107002) and 6 demo patient(s); differs in predicates.potassium_blood_high.value_min, predicates.potassium_blood_high.value_min_inclusive, predicates.potassium_serum_high.value_min, predicates.potassium_serum_high.value_min_inclusive.
  - outcome.censoring: Admissions where the patient is discharged or dies during the 24-hour outcome window are left out, whatever potassium results were recorded before. Changes 1 hidden patient(s) (9107006) and 10 demo patient(s); differs in windows.target.has.discharge_or_death.
- Step 7: patients written in the round-1 mutation round carry `[added-after-check]`. `[convention]`: 9107010 (a creatinine exactly at 24 h counts as in the first 24 hours). No threshold mutant survived; no patient added.
- Final check_task (check_after.txt): PASS, mutants: 17 total, 0 surviving, 1 waived, 0 invalid (config no longer runs).
- Second reference: reference_g.yaml (gemini-3.8-flash, written by `second_reference --force` after hidden_spec.yaml was final) gives the same rows as reference.yaml on the demo data and on every hidden patient (compare_refs: SAME); nothing to settle.
