# H10 notes

Type: post-discharge mortality (1 year). Underspecified.

## Source criterion (Chia)

- Corpus: Chia, chia_without_scope.zip (figshare doi 10.6084/m9.figshare.11855817.v2), file `NCT00965900_inc.txt`, line 1
- Id: `NCT00965900_inc:1`
- Text (verbatim; only the trailing carriage return/space removed): "Liver cirrhosis"

Used as: a cirrhosis code by the end of the index stay; under cohort.sampling the index stay is each patient's first stay with a cirrhosis code.

## Decisions left out of request.md (must_ask)

One line per must_ask key: common default -> hidden answer (default / non-default).

- cohort.sampling: common default = every qualifying discharge -> hidden: only each patient's first hospital stay with a cirrhosis code; if it ends in death or hospice the patient is left out (non-default).
- cohort.exclusion.hospice: common default = discharges to hospice stay in the cohort -> hidden: discharges to hospice are excluded (non-default).
- codes.cirrhosis: common default = cirrhosis codes 571.2/571.5/571.6 and K70.3/K74.3-K74.6 -> hidden: same (default).

## Authorship

- request.md, hidden_spec.yaml, must_ask.yaml, notes.md: the held-out authoring session (step 1).
- reference.yaml: a fresh general-purpose subagent (step 2), one per task, given only the task path and the steps; it read only hidden_spec.yaml and the reference documents (task_authoring.md, decision_point_keys.md, demo_vocab.md) and reported DONE. The authoring session did not open reference.yaml or the subagent's transcript before step 4.
- timelines.yaml: the held-out authoring session (step 3), from hidden_spec.yaml alone; event times computed with Python; expected rows assigned from hidden_spec.yaml, without running check_task or aces_runner.

## check_task (step 4)

First run of check_task --no-mutation on 2026-12-03: PASS. The reference reproduced every expected row of the 8 step-3 patients and nothing else, so there were no disagreements to settle. Demo data: 3 rows, 2 positive, 3 patients.

## Mutation check (step 5)

The first mutation run left 3 surviving mutants. Added 3 patients (9110009, 9110010, 9110011), each with its expected rows written from hidden_spec.yaml before check_task was run on it:

- 9110009 (cohort.exclusion.hospice, cohort.sampling): first stay: admission, discharge to hospice and cirrhosis code all at the same minute; dies 20 days later.
- 9110010 (cohort.exclusion.in_hospital_death): first stay with alcoholic cirrhosis (K70.31) ends with death in hospital.
- 9110011 (outcome.window): cirrhosis (571.5); discharged home at 00:00 and the death record carries the same minute.

The reference reproduced the expected rows of every added patient, so there were no new disagreements.

Final check_task: PASS; mutants: 12 total, 0 surviving, 0 waived, 0 invalid (config no longer runs).

## Round 2 (2026-12-04)

- Source wording: the Chia criterion above was read from the corpus file in this session (copied verbatim in round 1, re-checked against the file in round 2).
- Step 3: no change needed (no code away from a discharge time, no code used after the prediction time, no zero-length window, predicates already hold beyond the demo).
- Step 4: every key whose hidden answer differs from the usual definition is stated in request.md or is must-ask; nothing added.
- Step 5 (one decision, several keys): added key cohort.inclusion.first_admission (same decision as cohort.sampling); added key cohort.exclusion.readmission (same decision as cohort.sampling); appended the codes.cirrhosis sentence to existing key cohort.inclusion.cirrhosis. Aliases: every parametric key now has 4-8.
- Step 6 (alternatives/): one file per must-ask key, written from reference.yaml:
  - cohort.sampling: Every qualifying hospital stay is used, so one patient can contribute several samples; not only the first stay in the record. Changes 2 hidden patient(s) (9110001, 9110002) and 3 demo patient(s); differs in windows.first_admission.end, windows.first_admission.end_inclusive, windows.first_admission.has.admission, windows.first_admission.start, windows.first_admission.start_inclusive.
  - cohort.exclusion.hospice: Discharges to hospice stay in the cohort (only stays that end with death in the hospital are left out). Changes 2 hidden patient(s) (9110003, 9110009) and 0 demo patient(s); differs in windows.index_stay.has.hospice_discharge.
  - codes.cirrhosis: Cirrhosis is read broadly as chronic and alcoholic liver disease: every ICD-9 571.x code and every ICD-10 K70.x and K74.x code. Changes 1 hidden patient(s) (9110006) and 2 demo patient(s); differs in predicates.cirrhosis.code.regex.
- Step 7: patients written in the round-1 mutation round carry `[added-after-check]`. `[convention]`: 9110011 (a death stamped at the discharge minute is not after discharge). No threshold mutant survived; no patient added.
- Final check_task (check_after.txt): PASS, mutants: 12 total, 0 surviving, 0 waived, 0 invalid (config no longer runs).
- Second reference: reference_g.yaml (gemini-3.8-flash, written by `second_reference --force` after hidden_spec.yaml was final) gives the same rows as reference.yaml on the demo data and on every hidden patient (compare_refs: SAME); nothing to settle.

## Independent review (2026-12-04)

Three fresh reviewers (lenses: requests, references, tests) read the whole set; each blocker was checked by a further fresh subagent given only the finding, this folder and the guide. Findings and verdicts are listed in review.md (section Independent review).

- Blocker (references #1 and requests B4, both confirmed): the request's "cirrhosis coded at that stay or an earlier one" could never apply under the old hidden sampling (each patient's first hospital admission in the record), and that sampling dropped every patient whose cirrhosis was first coded at a later stay. Fix (definition change): cohort.sampling and its two added keys now use each patient's first hospital stay with a cirrhosis code (no cirrhosis code strictly before its admission time); if that stay ended in death or hospice, the patient contributes no sample. The decision stays must-ask and non-default (common default: every qualifying stay). Patient 9110002 is now expected to give one row (its second stay, label true); a zero-length stay patient 9110012 was added for the strict "before admission" boundary (requests m8 is resolved by this fix).
- Blocker (requests B3 and tests B1, both confirmed): patient 9110011 (death record at the 00:00 live-discharge minute) is now expected true; outcome.window and timing.gap start inclusive, the note says so, and request.md adds "a death recorded at the discharge time itself ... still counts".
- A fresh subagent rewrote reference.yaml from the new hidden_spec.yaml (old reference moved out first). It reproduced every expected row on its first check_task run; no disagreement. alternatives/ rewritten from the new reference. Demo: 3 rows, 2 positive, 3 patients -> 4 rows, 2 positive, 4 patients.
- Second reference: reference_g.yaml rewritten with `second_reference --force`; compare_refs: SAME; nothing to settle.
- Final check_task (check_after.txt): PASS; demo data 4 rows, 2 positive, 4 patients; mutants: 12 total, 0 surviving, 0 waived, 0 invalid (config no longer runs).

## Re-review 1 (2026-12-04)

One fresh reviewer, given the brief and the lens that found this task's blocker in the independent review, read this task again (review_rereview_H10.md in the workspace). Each blocker was checked by a further fresh subagent given only the finding, this folder and the guide.

- Findings: 0 blockers, 5 minor.
- Minor m1 (fixed here): the Round 2 lines on cohort.sampling (step 6) and on 9110011 as `[convention]` (step 7) are superseded by the Independent review section: sampling now uses the first stay with a cirrhosis code, and 9110011 is expected true without `[convention]`.
- Minor m2 (fixed): the outcome.window note now states that a same-day death after a non-midnight discharge falls before the discharge and does not count (same wording as H06, H11, H12).
- Minor m3 (fixed): the cohort.exclusion.hospice note and must_ask answer now say "Leave out stays that end with discharge to hospice".
- Minor m4 (fixed): added patient 9110013 (first cirrhosis stay ends in hospice, a later cirrhosis stay follows; expected [] written from hidden_spec.yaml before check_task); the reference agreed.
- Minor m5 (recorded): for back-to-back stays at the same minute the two phrasings of cohort.sampling could disagree; no demo or hidden patient has such a pair.
- Second reference: compare_refs: SAME (demo data and every hidden patient); nothing to settle.
- Final check_task (check_after.txt): PASS; demo data 4 rows, 2 positive, 4 patients; mutants: 12 total, 0 surviving, 0 waived, 0 invalid (config no longer runs).

## Re-review 2 (2026-12-04)

Second and last re-review round. One fresh reviewer, given the same brief and lens as in re-review 1, read this task again (review_rereview2_H10.md in the workspace). Each blocker went to a further fresh subagent given only the finding, this folder and the guide.

- Findings: 1 blocker, 3 minor.
- Blocker (confirmed): the request's "liver cirrhosis coded at that stay or an earlier one" could never apply under the hidden sampling (the first stay with a cirrhosis code), and the cohort.inclusion.cirrhosis note repeated it, pointing a system that asks about the time range towards every stay. Fix (wording only): request.md now says "for patients with liver cirrhosis"; the cohort.inclusion.cirrhosis note now reads "Cirrhosis must be coded by the end of the stay; the stay's own diagnoses count." followed by the cohort.sampling sentence and the codes.cirrhosis sentence, word for word. The value, the reference, the alternatives and every expected row are unchanged; check_task now lists cohort.inclusion.cirrhosis among the keys that carry the sampling sentence. The "Used as" line above was updated.
- Minor m1 (fixed): added key cohort.exclusion.prior_cirrhosis (Same decision as cohort.sampling, with its sentence; aliases previous_cirrhosis, known_cirrhosis, earlier_cirrhosis, cirrhosis_before_admission, prevalent_cirrhosis), so a question about excluding patients with earlier cirrhosis also counts as asking the sampling decision.
- Minor m2 (recorded): codes.cirrhosis leaves out ICD-10 K71.7 (toxic liver disease with fibrosis and cirrhosis); not in the demo, no label changes.
- Minor m3 (recorded): a death on the same day as a daytime discharge is dated 00:00 and so falls before the discharge and does not count; the outcome.window note says so. No demo or hidden patient is affected.
- Second reference: reference_g.yaml rewritten with `second_reference --force` after hidden_spec.yaml changed; compare_refs: SAME (demo data and every hidden patient); nothing to settle.
- Final check_task (check_after.txt): PASS; demo data 4 rows, 2 positive, 4 patients; mutants: 12 total, 0 surviving, 0 waived, 0 invalid (config no longer runs).
