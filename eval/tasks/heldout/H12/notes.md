# H12 notes

Type: post-discharge mortality (1 year). Fully specified.

## Source criterion (Chia)

- Corpus: Chia, chia_without_scope.zip (figshare doi 10.6084/m9.figshare.11855817.v2), file `NCT01228279_inc.txt`, line 1
- Id: `NCT01228279_inc:1`
- Text (verbatim; only the trailing carriage return/space removed): "Adult (age 18 years and older)"

- Corpus: Chia, chia_without_scope.zip (figshare doi 10.6084/m9.figshare.11855817.v2), file `NCT01228279_inc.txt`, line 2
- Id: `NCT01228279_inc:2`
- Text (verbatim; only the trailing carriage return/space removed): "Patients with end-stage renal disease(ESRD)/chronic kidney disease(CKD)stage 5"

Used as: age 18 or older, and an ESRD or CKD stage 5 code from the index stay or an earlier stay.

## Decisions left out of request.md (must_ask)

None: the request settles every label-changing decision (must_ask.yaml is []).

## Authorship

- request.md, hidden_spec.yaml, must_ask.yaml, notes.md: the held-out authoring session (step 1).
- reference.yaml: a fresh general-purpose subagent (step 2), one per task, given only the task path and the steps; it read only hidden_spec.yaml and the reference documents (task_authoring.md, decision_point_keys.md, demo_vocab.md) and reported DONE. The authoring session did not open reference.yaml or the subagent's transcript before step 4.
- timelines.yaml: the held-out authoring session (step 3), from hidden_spec.yaml alone; event times computed with Python; expected rows assigned from hidden_spec.yaml, without running check_task or aces_runner.

## check_task (step 4)

First run of check_task --no-mutation on 2026-12-03: PASS. The reference reproduced every expected row of the 8 step-3 patients and nothing else, so there were no disagreements to settle. Demo data: 14 rows, 3 positive, 5 patients.

## Mutation check (step 5)

The first mutation run left 3 surviving mutants. Added 3 patients (9112009, 9112010, 9112011), each with its expected rows written from hidden_spec.yaml before check_task was run on it:

- 9112009 (cohort.exclusion.in_hospital_death): ESRD stay discharged home; 400 days later an admission and a died discharge at the same minute.
- 9112010 (cohort.inclusion.adult): admitted at the minute of birth; ESRD (N18.6) coded; dies 20 days after discharge.
- 9112011 (outcome.window): ESRD (N18.6); discharged home at 00:00 and the death record carries the same minute.

The reference reproduced the expected rows of every added patient, so there were no new disagreements.

Final check_task: PASS; mutants: 14 total, 0 surviving, 0 waived, 0 invalid (config no longer runs).

## Round 2 (2026-12-04)

- Source wording: the Chia criterion above was read from the corpus file in this session (copied verbatim in round 1, re-checked against the file in round 2).
- Step 3: no change needed (no code away from a discharge time, no code used after the prediction time, no zero-length window, predicates already hold beyond the demo).
- Step 4: every key whose hidden answer differs from the usual definition is stated in request.md or is must-ask; nothing added.
- Step 5 (one decision, several keys): no must-ask decisions, so no decision needed another key. Aliases: every parametric key now has 4-8.
- Step 7: patients written in the round-1 mutation round carry `[added-after-check]`. `[convention]`: 9112011 (same). No threshold mutant survived; no patient added.
- Final check_task (check_after.txt): PASS, mutants: 14 total, 0 surviving, 0 waived, 0 invalid (config no longer runs).
- Second reference: reference_g.yaml (gemini-3.8-flash, written by `second_reference --force` after hidden_spec.yaml was final) gives the same rows as reference.yaml on the demo data and on every hidden patient (compare_refs: SAME); nothing to settle.

## Independent review (2026-12-04)

Three fresh reviewers (lenses: requests, references, tests) read the whole set; each blocker was checked by a further fresh subagent given only the finding, this folder and the guide. Findings and verdicts are listed in review.md (section Independent review).

- Blocker (requests B3 and tests B1, both confirmed): patient 9112011 (death record at the 00:00 live-discharge minute) was labelled false by an unstated convention. Fix (definition change): outcome.window and timing.gap start inclusive; the note says so and request.md adds "(a death recorded at the discharge time itself counts)". 9112011 is now expected true and no longer carries `[convention]`.
- A fresh subagent rewrote reference.yaml from the new hidden_spec.yaml (old reference moved out first). It reproduced every expected row on its first check_task run; no disagreement.
- Minor (tests M3): removed patient 9112010 (admitted at the minute of birth with ESRD) and waived `flip_inclusive:windows.adult.end_inclusive` with the reason given there.
- Second reference: reference_g.yaml rewritten with `second_reference --force`; compare_refs: SAME; nothing to settle.
- Final check_task (check_after.txt): PASS; demo data 14 rows, 3 positive, 5 patients; mutants: 14 total, 0 surviving, 1 waived, 0 invalid (config no longer runs).

## Re-review 1 (2026-12-04)

One fresh reviewer, given the brief and the lens that found this task's blocker in the independent review, read this task again (review_rereview_H12.md in the workspace). Each blocker was checked by a further fresh subagent given only the finding, this folder and the guide.

- Findings: 0 blockers, 3 minor; all fixed.
- Minor M1: added patient 9112012 (record ends before 365 days without a death; expected false) to probe outcome.censoring.
- Minor M2: added patient 9112013 (ESRD first coded at the second stay; expected only the second stay, true) to probe that a later code does not qualify an earlier stay.
- Minor M3: the outcome.window note reworded as in H06, H10, H11.
- Expected rows of both patients written from hidden_spec.yaml before check_task; the reference agreed.
- Second reference: compare_refs: SAME (demo data and every hidden patient); nothing to settle.
- Final check_task (check_after.txt): PASS; demo data 14 rows, 3 positive, 5 patients; mutants: 14 total, 0 surviving, 1 waived, 0 invalid (config no longer runs).

## Re-review 2 (2026-12-04)

Second and last re-review round. One fresh reviewer, given the same brief and lens as in re-review 1, read this task again (review_rereview2_H12.md in the workspace). Each blocker went to a further fresh subagent given only the finding, this folder and the guide.

- Findings: 0 blockers, 2 minor.
- Minor M2 (fixed): the alias `age` of cohort.inclusion.adult was contained in the ESRD aliases (end_stage_renal_disease, ckd_stage_5) of the same family, so a question about one reached the other. Removed; 5 aliases remain.
- Minor M1 (recorded): a same-day death after a daytime discharge is dated 00:00 and does not count; the outcome.window note states this. No demo or hidden patient is affected.
- Also: the Round 2 Step 5 line reworded ("no must-ask decisions, so no decision needed another key").
- Second reference: reference_g.yaml rewritten with `second_reference --force` after hidden_spec.yaml changed; compare_refs: DIFFERENT on hidden patient(s) 9112005. reference_g.yaml starts its age window at admission - 6570 d inclusive and so drops a patient admitted exactly 6570 days after birth, whom hidden_spec.yaml counts as adult (18 x 365 days, inclusive). Settled for reference.yaml.
- Final check_task (check_after.txt): PASS; demo data 14 rows, 3 positive, 5 patients; mutants: 14 total, 0 surviving, 1 waived, 0 invalid (config no longer runs).
