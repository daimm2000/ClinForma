# H09 notes

Type: abnormal lab (severe anemia, hemoglobin < 7 g/dL) in the next 24 h. Fully specified.

## Source criterion (Chia)

- Corpus: Chia, chia_without_scope.zip (figshare doi 10.6084/m9.figshare.11855817.v2), file `NCT02366819_inc.txt`, line 7
- Id: `NCT02366819_inc:7`
- Text (verbatim; only the trailing carriage return/space removed): "Hemoglobin >= 9 g/dL"

Used as: at least one hemoglobin in the first 24 h of the ICU stay and all of them at least 9 g/dL.

## Decisions left out of request.md (must_ask)

None: the request settles every label-changing decision (must_ask.yaml is []).

## Authorship

- request.md, hidden_spec.yaml, must_ask.yaml, notes.md: the held-out authoring session (step 1).
- reference.yaml: a fresh general-purpose subagent (step 2), one per task, given only the task path and the steps; it read only hidden_spec.yaml and the reference documents (task_authoring.md, decision_point_keys.md, demo_vocab.md) and reported DONE. The authoring session did not open reference.yaml or the subagent's transcript before step 4.
- timelines.yaml: the held-out authoring session (step 3), from hidden_spec.yaml alone; event times computed with Python; expected rows assigned from hidden_spec.yaml, without running check_task or aces_runner.

## check_task (step 4)

First run of check_task --no-mutation on 2026-12-03: PASS. The reference reproduced every expected row of the 8 step-3 patients and nothing else, so there were no disagreements to settle. Demo data: 80 rows, 1 positive, 65 patients.

## Mutation check (step 5)

The first mutation run left 11 surviving mutants. Added 6 patients (9109009, 9109010, 9109011, 9109012, 9109013, 9109014), each with its expected rows written from hidden_spec.yaml before check_task was run on it:

- 9109009 (cohort.exclusion.early_exit): hemoglobin 10 at 2 h; leaves the ICU 24 h 30 min after ICU admission.
- 9109010 (cohort.exclusion.early_exit): hemoglobin 10 at 2 h; death recorded 20 h after ICU admission; ICU discharge and died discharge at 25 h.
- 9109011 (cohort.inclusion.baseline_hemoglobin): only hemoglobin in the first ICU day is 10 at the ICU admission minute; 6.5 at 30 h.
- 9109012 (cohort.inclusion.baseline_hemoglobin): hemoglobin 10 at 2 h and 8.0 at 24 h 30 min.
- 9109013 (outcome.window): hemoglobin 10 at 2 h; 6.0 at 48 h 30 min.
- 9109014 (codes.hemoglobin.threshold, codes.hemoglobin): blood-gas hemoglobin exactly 9.0 at 2 h; blood-gas hemoglobin exactly 7.0 at 30 h.

The reference reproduced the expected rows of every added patient, so there were no new disagreements.

Waived 4 mutants in mutation_waivers.yaml, each because it cannot change a label in realistic data (the reason is given there); each was applied by hand to a copy of reference.yaml and gave identical demo rows with aces_runner.

Final check_task: PASS; mutants: 24 total, 0 surviving, 4 waived, 0 invalid (config no longer runs).

## Round 2 (2026-12-04)

- Source wording: the Chia criterion above was read from the corpus file in this session (copied verbatim in round 1, re-checked against the file in round 2).
- Step 3e: the note and value of `codes.hemoglobin` now say that results recorded without a unit do not count. The reference already used exactly the unit codes; no config or row changed; not redone.
- Step 4: every key whose hidden answer differs from the usual definition is stated in request.md or is must-ask; nothing added.
- Step 5 (one decision, several keys): no must-ask decisions, so no decision needed another key. Aliases: every parametric key now has 4-8.
- Step 7: patients written in the round-1 mutation round carry `[added-after-check]`. No threshold mutant survived; no patient added.
- Final check_task (check_after.txt): PASS, mutants: 24 total, 0 surviving, 4 waived, 0 invalid (config no longer runs).
- Second reference: reference_g.yaml (gemini-3.8-flash, written by `second_reference --force` after hidden_spec.yaml was final) gives the same rows as reference.yaml on the demo data and on every hidden patient (compare_refs: SAME); nothing to settle.

## Independent review (2026-12-04)

Three fresh reviewers (lenses: requests, references, tests) read the whole set; each blocker was checked by a further fresh subagent given only the finding, this folder and the guide. Findings and verdicts are listed in review.md (section Independent review).

- Minor (tests M1): the waiver `drop_has:windows.early_exit.has.hospital_discharge` was unsound (an in-ICU death recorded as DIED 23 h 50 min after ICU admission, before the ICU discharge, with MEDS_DEATH 22 h later). Removed the waiver and added patient 9109015 (expected [] written from hidden_spec.yaml before check_task); the reference agreed and the mutant is now killed.
- Final check_task (check_after.txt): PASS; demo data 80 rows, 1 positive, 65 patients; mutants: 24 total, 0 surviving, 3 waived, 0 invalid (config no longer runs).

## Re-review 1 (2026-12-04)

One fresh reviewer, given the brief and the lens that found this task's blocker in the independent review, read this task again (review_rereview_H09.md in the workspace). Each blocker was checked by a further fresh subagent given only the finding, this folder and the guide.

- Findings: 0 blockers, 3 minor; all fixed.
- Minor M1: request.md and the baseline note now say "from the ICU admission time up to and including 24 hours after it" (tasks.yaml: changed_after_first_pass `request`).
- Minor M2: patient 9109008 now probes only cohort.inclusion.baseline_hemoglobin.
- Minor M3: the waiver `flip_inclusive:windows.early_exit.start_inclusive` did not cover a zero-length ICU stay. Removed it and added patient 9109016 (ICU admission and discharge at the same minute; expected [] written from hidden_spec.yaml before check_task); the reference agreed.
- Second reference: compare_refs: SAME (demo data and every hidden patient); nothing to settle.
- Final check_task (check_after.txt): PASS; demo data 80 rows, 1 positive, 65 patients; mutants: 24 total, 0 surviving, 2 waived, 0 invalid (config no longer runs).

## Re-review 2 (2026-12-04)

Second and last re-review round. One fresh reviewer, given the same brief and lens as in re-review 1, read this task again (review_rereview2_H09.md in the workspace). Each blocker went to a further fresh subagent given only the finding, this folder and the guide.

- Findings: 0 blockers, 2 minor; both fixed by added patients (expected rows written from hidden_spec.yaml before check_task; the reference agreed):
- 9109017: blood-gas hemoglobin (item 50811) 6.8 at 30 h after a 51222 value of 10 at 2 h; expected true (codes.hemoglobin uses both items for the outcome).
- 9109018: leaves the ICU at 26 h, ward hemoglobin 6.5 at 34 h; expected true (outcome.censoring: leaving does not end the window).
- 9109019: hemoglobin 7.5 at 30 h, dies in the ICU at 36 h; expected false (stays in, labelled from the results recorded).
- Also: the Round 2 Step 5 line reworded ("no must-ask decisions, so no decision needed another key").
- Second reference: compare_refs: SAME (demo data and every hidden patient); nothing to settle.
- Final check_task (check_after.txt): PASS; demo data 80 rows, 1 positive, 65 patients; mutants: 24 total, 0 surviving, 2 waived, 0 invalid (config no longer runs).
