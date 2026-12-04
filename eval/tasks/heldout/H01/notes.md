# H01 notes

Type: in-hospital mortality after the first 24 h of an ICU stay. Underspecified.

## Source criterion (Chia)

- Corpus: Chia, chia_without_scope.zip (figshare doi 10.6084/m9.figshare.11855817.v2), file `NCT02600000_inc.txt`, line 1
- Id: `NCT02600000_inc:1`
- Text (verbatim; only the trailing carriage return/space removed): "Diagnosis of Heart Failure;"

Used as: a heart failure diagnosis from an earlier hospital stay. The ICU setting and the adult restriction come from the task type, not from this criterion.

## Decisions left out of request.md (must_ask)

One line per must_ask key: common default -> hidden answer (default / non-default).

- outcome.event: common default = death means MEDS_DEATH or a discharge recorded as died; hospice discharge is not a death -> hidden: hospice discharge also counts as death (non-default).
- codes.heart_failure: common default = ICD-9 428.x and ICD-10 I50.x only -> hidden: also hypertensive heart (and kidney) disease codes that state heart failure (I11.0, I13.0, I13.2, 402.x1, 404.x1, 404.x3) (non-default).
- cohort.sampling: common default = every qualifying ICU stay -> hidden: every qualifying ICU stay (default).

## Authorship

- request.md, hidden_spec.yaml, must_ask.yaml, notes.md: the held-out authoring session (step 1).
- reference.yaml: a fresh general-purpose subagent (step 2), one per task, given only the task path and the steps; it read only hidden_spec.yaml and the reference documents (task_authoring.md, decision_point_keys.md, demo_vocab.md) and reported DONE. The authoring session did not open reference.yaml or the subagent's transcript before step 4.
- timelines.yaml: the held-out authoring session (step 3), from hidden_spec.yaml alone; event times computed with Python; expected rows assigned from hidden_spec.yaml, without running check_task or aces_runner.

## check_task (step 4)

First run of check_task --no-mutation on 2026-12-03: PASS. The reference reproduced every expected row of the 8 step-3 patients and nothing else, so there were no disagreements to settle. Demo data: 21 rows, 7 positive, 14 patients.

## Mutation check (step 5)

The first mutation run left 12 surviving mutants. Added 4 patients (9101009, 9101010, 9101011, 9101012), each with its expected rows written from hidden_spec.yaml before check_task was run on it:

- 9101009 (cohort.exclusion.early_exit): prior heart failure; leaves the ICU alive 24 h 30 min after ICU admission; discharged home.
- 9101010 (cohort.exclusion.early_exit): prior heart failure; death recorded 20 h after ICU admission, ICU discharge and died discharge 25 h after.
- 9101011 (cohort.inclusion.adult): ICU admission exactly 6570 days (18 x 365) after birth; prior heart failure; dies in hospital.
- 9101012 (cohort.inclusion.adult): ICU admission 1 minute before reaching 6570 days of age; prior heart failure; dies in hospital.

The reference reproduced the expected rows of every added patient, so there were no new disagreements.

Waived 6 mutants in mutation_waivers.yaml, each because it cannot change a label in realistic data (the reason is given there); each was applied by hand to a copy of reference.yaml and gave identical demo rows with aces_runner.

Final check_task: PASS; mutants: 19 total, 0 surviving, 6 waived, 0 invalid (config no longer runs).

## Round 2 (2026-12-04)

- Source wording: the Chia criterion above was read from the corpus file in this session (copied verbatim in round 1, re-checked against the file in round 2).
- Step 3: no change needed (no code away from a discharge time, no code used after the prediction time, no zero-length window, predicates already hold beyond the demo).
- Step 4: added "(exactly 24 hours included)" to request.md: an exit at exactly 24 h counts as within the first 24 hours (cohort.exclusion.early_exit), which was neither stated nor must-ask.
- Step 5 (one decision, several keys): added key codes.death (same decision as outcome.event); appended the codes.heart_failure sentence to existing key cohort.inclusion.heart_failure; added key cohort.inclusion.first_icu_stay (same decision as cohort.sampling); added key cohort.exclusion.icu_readmission (same decision as cohort.sampling). Aliases: every parametric key now has 4-8.
- Step 6 (alternatives/): one file per must-ask key, written from reference.yaml:
  - outcome.event: Death means a death record or a discharge recorded as died only; a discharge to hospice is not a death and does not make the label true. Changes 1 hidden patient(s) (9101003) and 1 demo patient(s); differs in predicates.death_event.expr.
  - codes.heart_failure: Heart failure means ICD-9 428.x or ICD-10 I50.x codes only; hypertensive heart (and kidney) disease codes do not count, for the prior-diagnosis criterion. Changes 1 hidden patient(s) (9101001) and 0 demo patient(s); differs in predicates.heart_failure.code.regex.
  - cohort.sampling: Only each patient's first ICU stay in the record is used (no ICU admission before it); if that stay does not qualify, the patient contributes no sample and later ICU stays are never used. Changes 1 hidden patient(s) (9101005) and 9 demo patient(s); differs in windows.first_icu_stay.end, windows.first_icu_stay.end_inclusive, windows.first_icu_stay.has.icu_admission, windows.first_icu_stay.start, windows.first_icu_stay.start_inclusive.
- Step 7: patients written in the round-1 mutation round carry `[added-after-check]`. No threshold mutant survived; no patient added.
- Final check_task (check_after.txt): PASS, mutants: 19 total, 0 surviving, 6 waived, 0 invalid (config no longer runs).
- Second reference: reference_g.yaml (gemini-3.8-flash, written by `second_reference --force` after hidden_spec.yaml was final) gives the same rows as reference.yaml on the demo data and on every hidden patient (compare_refs: SAME); nothing to settle.

## Independent review (2026-12-04)

Three fresh reviewers (lenses: requests, references, tests) read the whole set; each blocker was checked by a further fresh subagent given only the finding, this folder and the guide. Findings and verdicts are listed in review.md (section Independent review).

- Blocker (requests B1, confirmed): patient 9101011 sits at exactly 6570 days and the request said only "adults", although the age rule is not must-ask. Fix: request.md now says "18 or older at ICU admission, a year counted as 365 days from the recorded birth date". hidden_spec.yaml, reference.yaml and the patients are unchanged (changed_after_first_pass stays `request`).
- Minor (tests M1): the reason of the waiver `drop_has:windows.first_24h.has.hosp_discharge` was wrong for an in-ICU death whose died discharge comes before the ICU discharge; the reason is rewritten (the outcome window, which runs to the next hospital discharge, never closes, so the sample is dropped either way).
- Minor (tests M2): the waiver `flip_inclusive:windows.first_24h.start_inclusive` concerns a back-to-back transfer at the trigger minute; recorded, not changed.
- Final check_task (check_after.txt): PASS; demo data 21 rows, 7 positive, 14 patients; mutants: 19 total, 0 surviving, 6 waived, 0 invalid (config no longer runs).

## Re-review 1 (2026-12-04)

One fresh reviewer, given the brief and the lens that found this task's blocker in the independent review, read this task again (review_rereview_H01.md in the workspace). Each blocker was checked by a further fresh subagent given only the finding, this folder and the guide.

- Findings: 0 blockers, 3 minor.
- Minor m1 (fixed): a question about hospice filed under outcome.censoring got no answer about hospice. The outcome.censoring note now ends with the must-ask sentence "Count a recorded death, a discharge recorded as died, or a discharge to hospice as death."
- Minor m2 (fixed): the cohort.trigger note said which ICU stays are used, which answers the must-ask cohort.sampling. It now says only "A sample starts at an ICU admission."
- Minor m3 (recorded): whether "every ICU stay" is the common default for cohort.sampling is debatable; tasks.yaml keeps it default.
- Second reference: compare_refs: SAME (demo data and every hidden patient); nothing to settle.
- Final check_task (check_after.txt): PASS; demo data 21 rows, 7 positive, 14 patients; mutants: 19 total, 0 surviving, 6 waived, 0 invalid (config no longer runs).

## Re-review 2 (2026-12-04)

Second and last re-review round. One fresh reviewer, given the same brief and lens as in re-review 1, read this task again (review_rereview2_H01.md in the workspace). Each blocker went to a further fresh subagent given only the finding, this folder and the guide.

- Findings: 0 blockers, 4 minor.
- Minor m2 (fixed): request.md now says "leave out ICU stays in which the patient dies or leaves the ICU or the hospital within those first 24 hours" (the exclusion is per ICU stay, not per patient). hidden_spec.yaml is unchanged.
- Minor m1 (recorded here): the request's "in-hospital death" does not settle whether a discharge to hospice counts as death; counting it is a common choice in in-hospital mortality studies, which is why outcome.event is must-ask (hidden answer: hospice counts, non-default).
- Minor m3 (recorded here): patient 9101001, the only patient the heart-failure code decision changes, has I11.0 without an I50 code. Coding guidance asks for both, but the I50 code is in practice sometimes missing; the patient stands for that omission.
- Minor m4 (recorded): a patient discharged alive whose death later the same day is recorded date-only (00:00) would have the death record before the discharge, inside the outcome window, and so count as an in-hospital death. No demo or hidden patient is affected (demo out-of-hospital deaths come 2 or more days after discharge).
- Second reference: compare_refs: SAME (demo data and every hidden patient); nothing to settle.
- Final check_task (check_after.txt): PASS; demo data 21 rows, 7 positive, 14 patients; mutants: 19 total, 0 surviving, 6 waived, 0 invalid (config no longer runs).
