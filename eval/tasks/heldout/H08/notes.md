# H08 notes

Type: abnormal lab (hypoglycemia) in the next 24 h. Underspecified.

## Source criterion (Chia)

- Corpus: Chia, chia_without_scope.zip (figshare doi 10.6084/m9.figshare.11855817.v2), file `NCT02408120_inc.txt`, line 4
- Id: `NCT02408120_inc:4`
- Text (verbatim; only the trailing carriage return/space removed): "Blood glucose levels between >140 mg and <400 mg/dL without laboratory evidence of diabetic ketoacidosis"

Used as: every glucose in the first 24 h of the admission above 140 and below 400 mg/dL, with at least one measured. The "without laboratory evidence of diabetic ketoacidosis" part needs several labs combined at the same time and is dropped.

## Decisions left out of request.md (must_ask)

One line per must_ask key: common default -> hidden answer (default / non-default).

- codes.glucose: common default = laboratory glucose only (LAB 50931 serum/plasma and 50809 whole blood) -> hidden: also the ICU finger-stick glucose ICU_CHART//225664//UNK (non-default).
- codes.glucose.threshold: common default = hypoglycemia is glucose < 70 mg/dL -> hidden: same (default).
- cohort.inclusion.glucose_range: common default = at least one glucose in the first 24 h and every one between 140 and 400 mg/dL with both bounds included (the usual reading of "between") -> hidden: both bounds excluded, strictly between 140 and 400 mg/dL (non-default). Changed from "default" in the independent review (2026-12-04); the hidden answer itself did not change.

## Authorship

- request.md, hidden_spec.yaml, must_ask.yaml, notes.md: the held-out authoring session (step 1).
- reference.yaml: a fresh general-purpose subagent (step 2), one per task, given only the task path and the steps; it read only hidden_spec.yaml and the reference documents (task_authoring.md, decision_point_keys.md, demo_vocab.md) and reported DONE. The authoring session did not open reference.yaml or the subagent's transcript before step 4.
- timelines.yaml: the held-out authoring session (step 3), from hidden_spec.yaml alone; event times computed with Python; expected rows assigned from hidden_spec.yaml, without running check_task or aces_runner.

## check_task (step 4)

First run of check_task --no-mutation on 2026-12-03: PASS. The reference reproduced every expected row of the 8 step-3 patients and nothing else, so there were no disagreements to settle. Demo data: 51 rows, 0 positive, 28 patients.

## Mutation check (step 5)

The first mutation run left 12 surviving mutants. Added 7 patients (9108009, 9108010, 9108011, 9108012, 9108013, 9108014, 9108015), each with its expected rows written from hidden_spec.yaml before check_task was run on it:

- 9108009 (cohort.exclusion.early_exit): lab glucose 200 at 4 h; discharged home exactly 24 h after admission.
- 9108010 (cohort.exclusion.early_exit): lab glucose 200 at 4 h; lab glucose 60 at 24 h 15 min; discharged home at 24 h 30 min.
- 9108011 (cohort.exclusion.early_exit): lab glucose 200 at 4 h; discharged home 23 h 30 min after admission.
- 9108012 (cohort.inclusion.glucose_range): only glucose in the first day is 200 at the admission minute; lab glucose 60 at 30 h.
- 9108013 (cohort.inclusion.glucose_range): only glucose in the first day is 200 exactly 24 h after admission; lab glucose 60 at 30 h.
- 9108014 (cohort.inclusion.glucose_range): lab glucose 200 at 4 h; lab glucose 100 at 24 h 30 min.
- 9108015 (outcome.window): lab glucose 200 at 4 h; lab glucose 60 at 48 h 30 min.

The reference reproduced the expected rows of every added patient, so there were no new disagreements.

Waived 3 mutants in mutation_waivers.yaml, each because it cannot change a label in realistic data (the reason is given there); each was applied by hand to a copy of reference.yaml and gave identical demo rows with aces_runner.

Final check_task: PASS; mutants: 21 total, 0 surviving, 3 waived, 0 invalid (config no longer runs).

## Round 2 (2026-12-04)

- Source wording: the Chia criterion above was read from the corpus file in this session (copied verbatim in round 1, re-checked against the file in round 2).
- Step 3e: the note and value of `codes.glucose` now say that lab results recorded without a unit do not count, and that the finger-stick item, which is charted without a unit, counts in exactly the spelling ICU_CHART//225664//UNK. The reference already used exactly these codes; no config or row changed; not redone.
- Step 4: every key whose hidden answer differs from the usual definition is stated in request.md or is must-ask; nothing added.
- Step 5 (one decision, several keys): appended the codes.glucose sentence to existing key outcome.event; appended the codes.glucose.threshold sentence to existing key outcome.event; added key cohort.exclusion.glucose_out_of_range (same decision as cohort.inclusion.glucose_range). Aliases: every parametric key now has 4-8.
- Step 6 (alternatives/): one file per must-ask key, written from reference.yaml:
  - codes.glucose: Glucose means the laboratory glucose results only (50931 serum/plasma and 50809 whole blood); the ICU finger-stick glucose is not used, neither for the first-24-hour range nor for the outcome. Changes 3 hidden patient(s) (9108001, 9108004, 9108008) and 6 demo patient(s); differs in predicates.glucose.code.regex, predicates.glucose_high_or_equal_400.code.regex, predicates.glucose_low_or_equal_140.code.regex, predicates.hypoglycemia.code.regex.
  - codes.glucose.threshold: Hypoglycemia means glucose at or below 70 mg/dL (inclusive); a value of exactly 70 counts. Changes 1 hidden patient(s) (9108002) and 0 demo patient(s); differs in predicates.hypoglycemia.value_max_inclusive.
  - cohort.inclusion.glucose_range: The first-24-hour range is inclusive: every glucose result must be between 140 and 400 mg/dL with both 140 and 400 themselves allowed. Changes 2 hidden patient(s) (9108005, 9108006) and 1 demo patient(s); differs in predicates.glucose_high_or_equal_400.value_min_inclusive, predicates.glucose_low_or_equal_140.value_max_inclusive.
- Step 7: patients written in the round-1 mutation round carry `[added-after-check]`. `[convention]`: 9108013 (a glucose exactly at 24 h counts as in the first 24 hours). No threshold mutant survived; no patient added.
- Warning left: reference.yaml gives a single label value on the demo data (0 positives among 51 demo rows). Reason: no demo patient in the cohort has a glucose below 70 mg/dL in the outcome window; Howie accepted the low demo positives (round 2, point 1); the hidden patients carry both labels and every must-ask decision changes at least one of them.
- Final check_task (check_after.txt): PASS, mutants: 21 total, 0 surviving, 3 waived, 0 invalid (config no longer runs).
- Second reference: reference_g.yaml (gemini-3.8-flash, written by `second_reference --force` after hidden_spec.yaml was final) gives the same rows as reference.yaml on the demo data and on every hidden patient (compare_refs: SAME); nothing to settle.

## Independent review (2026-12-04)

Three fresh reviewers (lenses: requests, references, tests) read the whole set; each blocker was checked by a further fresh subagent given only the finding, this folder and the guide. Findings and verdicts are listed in review.md (section Independent review).

- Minor (references #3): cohort.inclusion.glucose_range is now marked non-default in tasks.yaml and above ("between 140 and 400" is usually read with the bounds included; the hidden answer excludes them). No file of the task's definition changed.
- Minors recorded, not changed: a glucose at exactly 24 h counts as within the first 24 hours only by the `[convention]` of patient 9108013 (requests m6); the note does not say that the ICU-charted serum and whole-blood glucose (ICU_CHART 220621, 226537) are not used (requests m7; adding them leaves the demo rows unchanged); the early_exit start-of-window waiver concerns a back-to-back transfer (tests M2).
- Final check_task (check_after.txt): PASS; demo data 51 rows, 0 positive, 28 patients; mutants: 21 total, 0 surviving, 3 waived, 0 invalid (config no longer runs).

## Re-review 1 (2026-12-04)

One fresh reviewer, given the brief and the lens that found this task's blocker in the independent review, read this task again (review_rereview_H08.md in the workspace). Each blocker was checked by a further fresh subagent given only the finding, this folder and the guide.

- Findings: 0 blockers, 2 minor.
- Minor 2 (fixed): alias `hypoglycemia` added to codes.glucose (8 aliases).
- Minor 1 (recorded): a question about the 140/400 cut-offs filed under codes.glucose.threshold gets only the hypoglycemia threshold; the cut-offs are under cohort.inclusion.glucose_range and its aliases.
- Second reference: compare_refs: SAME (demo data and every hidden patient); nothing to settle.
- Final check_task (check_after.txt): PASS; demo data 51 rows, 0 positive, 28 patients; mutants: 21 total, 0 surviving, 3 waived, 0 invalid (config no longer runs).

## Re-review 2 (2026-12-04)

Second and last re-review round. One fresh reviewer, given the same brief and lens as in re-review 1, read this task again (review_rereview2_H08.md in the workspace). Each blocker went to a further fresh subagent given only the finding, this folder and the guide.

- Findings: 0 blockers, 1 minor; fixed.
- Minor: added patient 9108016 (lab glucose 450 two hours before the admission, which is ignored; 200 at 4 h; 60 at 30 h; expected true, written from hidden_spec.yaml before check_task); the reference agreed and the mutation check is unchanged.
- Second reference: compare_refs: SAME (demo data and every hidden patient); nothing to settle.
- Final check_task (check_after.txt): PASS; demo data 51 rows, 0 positive, 28 patients; mutants: 21 total, 0 surviving, 3 waived, 0 invalid (config no longer runs).
