# H02 notes

Type: ICU mortality after the first 24 h of an ICU stay. Underspecified.

## Source criterion (Chia)

- Corpus: Chia, chia_without_scope.zip (figshare doi 10.6084/m9.figshare.11855817.v2), file `NCT01680081_exc.txt`, line 4
- Id: `NCT01680081_exc:4`
- Text (verbatim; only the trailing carriage return/space removed): "Limited life expectancy due to cancer or end-stage renal or liver disease"

Used as: an exclusion of patients with recent malignancy, end-stage renal disease or end-stage liver disease codes. "Limited life expectancy" is not itself recorded, so it is expressed through these three diagnosis groups.

## Decisions left out of request.md (must_ask)

One line per must_ask key: common default -> hidden answer (default / non-default).

- cohort.exclusion.limited_life_expectancy: common default = any qualifying code from any earlier stay, however old -> hidden: only codes within the 365 days before the ICU admission (non-default).
- codes.end_stage_liver_disease: common default = cirrhosis and chronic hepatic failure codes, not alcoholic hepatitis, acute liver failure or portal hypertension alone -> hidden: same (default).

## Authorship

- request.md, hidden_spec.yaml, must_ask.yaml, notes.md: the held-out authoring session (step 1).
- reference.yaml: a fresh general-purpose subagent (step 2), one per task, given only the task path and the steps; it read only hidden_spec.yaml and the reference documents (task_authoring.md, decision_point_keys.md, demo_vocab.md) and reported DONE. The authoring session did not open reference.yaml or the subagent's transcript before step 4.
- timelines.yaml: the held-out authoring session (step 3), from hidden_spec.yaml alone; event times computed with Python; expected rows assigned from hidden_spec.yaml, without running check_task or aces_runner.

## check_task (step 4)

First run of check_task --no-mutation on 2026-12-03: PASS. The reference reproduced every expected row of the 8 step-3 patients and nothing else, so there were no disagreements to settle. Demo data: 104 rows, 8 positive, 81 patients.

## Mutation check (step 5)

The first mutation run left 8 surviving mutants. Added 3 patients (9102009, 9102010, 9102011), each with its expected rows written from hidden_spec.yaml before check_task was run on it:

- 9102009 (cohort.exclusion.early_exit): death recorded exactly 24 h after ICU admission; ICU discharge and died discharge 30 min later.
- 9102010 (cohort.exclusion.early_exit, cohort.sampling): first ICU stay ends alive after 20 h; second ICU stay in the same hospital stay from day 3 to day 5; discharged home.
- 9102011 (cohort.exclusion.limited_life_expectancy): lung cancer coded at a stay discharged 365 days and 1 minute before ICU admission; dies in the ICU.

The reference reproduced the expected rows of every added patient, so there were no new disagreements.

Waived 4 mutants in mutation_waivers.yaml, each because it cannot change a label in realistic data (the reason is given there); each was applied by hand to a copy of reference.yaml and gave identical demo rows with aces_runner.

Final check_task: PASS; mutants: 16 total, 0 surviving, 4 waived, 0 invalid (config no longer runs).

## Round 2 (2026-12-04)

- Source wording: the Chia criterion above was read from the corpus file in this session (copied verbatim in round 1, re-checked against the file in round 2).
- Step 3: no change needed (no code away from a discharge time, no code used after the prediction time, no zero-length window, predicates already hold beyond the demo).
- Step 4: added "(exactly 24 hours included)" (cohort.exclusion.early_exit) and "end-stage renal disease (including stage 5 chronic kidney disease)" (codes.end_stage_renal_disease) to request.md; both answers were neither stated nor must-ask.
- Step 5 (one decision, several keys): appended the codes.end_stage_liver_disease sentence to existing key cohort.exclusion.limited_life_expectancy. Aliases: every parametric key now has 4-8.
- Step 6 (alternatives/): one file per must-ask key, written from reference.yaml:
  - cohort.exclusion.limited_life_expectancy: A malignancy, end-stage renal or end-stage liver disease code from any earlier stay excludes the ICU stay, however long ago it was coded (no 365-day limit). Changes 2 hidden patient(s) (9102001, 9102011) and 3 demo patient(s); differs in windows.limited_life_expectancy.start.
  - codes.end_stage_liver_disease: End-stage liver disease also includes acute or subacute hepatic failure (ICD-9 570, ICD-10 K72.0x) and portal hypertension (ICD-9 572.3, ICD-10 K76.6), in addition to the cirrhosis and chronic hepatic failure codes. Changes 1 hidden patient(s) (9102004) and 3 demo patient(s); differs in predicates.end_stage_liver_disease.code.regex.
- Step 7: patients written in the round-1 mutation round carry `[added-after-check]`. `[convention]`: 9102003 (code exactly 365 days before the ICU admission counts as within the 365 days). No threshold mutant survived; no patient added.
- Final check_task (check_after.txt): PASS, mutants: 16 total, 0 surviving, 4 waived, 0 invalid (config no longer runs).
- Second reference: reference_g.yaml (gemini-3.8-flash, written by `second_reference --force` after hidden_spec.yaml was final) gives the same rows as reference.yaml on the demo data and on every hidden patient (compare_refs: SAME); nothing to settle.

## Independent review (2026-12-04)

Three fresh reviewers (lenses: requests, references, tests) read the whole set; each blocker was checked by a further fresh subagent given only the finding, this folder and the guide. Findings and verdicts are listed in review.md (section Independent review).

- Blocker (references #2, confirmed): "cancer" was classed usual, but any malignancy vs metastatic-only changes labels (metastatic-only gives 112/9/85 on the demo against 104/8/81). Fix: request.md now says "cancer (any malignant tumour)"; the codes.malignancy note now says skin cancers other than melanoma are included (requests m3). The value and the reference are unchanged.
- Minor (requests m1): the limited_life_expectancy note (the must-ask sentence) and the must_ask answer now say that a stay that ended exactly 365 days before still counts; patient 9102003 therefore no longer carries `[convention]`.
- Minor (requests m2): the 365-day look-back also applies to ESRD and end-stage liver disease on purpose: the user wants recently active disease only (the decision is must-ask). No change.
- Minor (tests M1): the waiver `drop_has:windows.first_24h.has.hospital_discharge` was unsound (an in-ICU death recorded as DIED before the ICU discharge and with MEDS_DEATH 22 h later). Removed the waiver and added patient 9102013 (expected [] written from hidden_spec.yaml before check_task; the reference agreed).
- Minor (tests M4): added patient 9102012, unspecified (compensated) cirrhosis K74.60 coded 100 days before, dies in the ICU; expected [] (end-stage liver disease includes all cirrhosis codes); the reference agreed.
- Second reference: reference_g.yaml rewritten with `second_reference --force` after hidden_spec.yaml changed; compare_refs: SAME (demo and every hidden patient); nothing to settle.
- Final check_task (check_after.txt): PASS; demo data 104 rows, 8 positive, 81 patients; mutants: 16 total, 0 surviving, 3 waived, 0 invalid (config no longer runs).

## Re-review 1 (2026-12-04)

One fresh reviewer, given the brief and the lens that found this task's blocker in the independent review, read this task again (review_rereview_H02.md in the workspace). Each blocker was checked by a further fresh subagent given only the finding, this folder and the guide.

- Findings: 0 blockers, 4 minor.
- Minor m2 (fixed): the codes.malignancy note now says that myelodysplastic syndromes and other myeloproliferative neoplasms (ICD-10 D45-D47) do not count. The value and the reference are unchanged.
- Minor m1 (recorded): the ICD-9 range stops at 208, so malignant neuroendocrine tumours (209.x) are left out while ICD-10 C7A/C7B are in; no demo or hidden row changes.
- Minor m3 (recorded): the end-stage liver disease code set leaves out some codes its note could cover; no demo or hidden row changes.
- Minor m4 (recorded): the other answer used for codes.end_stage_liver_disease may not be the most plausible alternative reading; it changes the intended patient.
- Second reference: compare_refs: SAME (demo data and every hidden patient); nothing to settle.
- Final check_task (check_after.txt): PASS; demo data 104 rows, 8 positive, 81 patients; mutants: 16 total, 0 surviving, 3 waived, 0 invalid (config no longer runs).

## Re-review 2 (2026-12-04)

Second and last re-review round. One fresh reviewer, given the same brief and lens as in re-review 1, read this task again (review_rereview2_H02.md in the workspace). Each blocker went to a further fresh subagent given only the finding, this folder and the guide.

- Findings: 0 blockers, 1 minor.
- Minor m1 (recorded): the end-stage liver disease codes leave out ICD-9 572.8 (other sequelae of chronic liver disease / hepatic failure) and ICD-10 K71.7 (toxic liver disease with fibrosis and cirrhosis). They are left out as they stand in the value; neither occurs in the demo and no hidden label changes.
- Second reference: compare_refs: SAME (demo data and every hidden patient); nothing to settle.
- Final check_task (check_after.txt): PASS; demo data 104 rows, 8 positive, 81 patients; mutants: 16 total, 0 surviving, 3 waived, 0 invalid (config no longer runs).
