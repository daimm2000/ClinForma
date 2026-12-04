# H06 notes

Type: 30-day readmission (here as a composite of readmission or death). Fully specified.

## Source criterion (Chia)

- Corpus: Chia, chia_without_scope.zip (figshare doi 10.6084/m9.figshare.11855817.v2), file `NCT00440245_inc.txt`, line 1
- Id: `NCT00440245_inc:1`
- Text (verbatim; only the trailing carriage return/space removed): "asthma or COPD"

Used as: an asthma or COPD code from the index stay or an earlier stay. The adult restriction is added by the task.

## Decisions left out of request.md (must_ask)

None: the request settles every label-changing decision (must_ask.yaml is []).

## Authorship

- request.md, hidden_spec.yaml, must_ask.yaml, notes.md: the held-out authoring session (step 1).
- reference.yaml: a fresh general-purpose subagent (step 2), one per task, given only the task path and the steps; it read only hidden_spec.yaml and the reference documents (task_authoring.md, decision_point_keys.md, demo_vocab.md) and reported DONE. The authoring session did not open reference.yaml or the subagent's transcript before step 4.
- timelines.yaml: the held-out authoring session (step 3), from hidden_spec.yaml alone; event times computed with Python; expected rows assigned from hidden_spec.yaml, without running check_task or aces_runner.

## check_task (step 4)

First run of check_task --no-mutation on 2026-12-03: PASS. The reference reproduced every expected row of the 8 step-3 patients and nothing else, so there were no disagreements to settle. Demo data: 83 rows, 25 positive, 24 patients.

## Mutation check (step 5)

The first mutation run left 5 surviving mutants. Added 4 patients (9106009, 9106010, 9106011, 9106012), each with its expected rows written from hidden_spec.yaml before check_task was run on it:

- 9106009 (cohort.exclusion.in_hospital_death): COPD stay discharged home; 60 days later an admission and a died discharge at the same minute.
- 9106010 (cohort.inclusion.adult): admitted at the minute of birth; COPD coded; readmitted 5 days after discharge.
- 9106011 (cohort.inclusion.adult): admitted 1 minute before reaching 6570 days of age; COPD; readmitted 10 days after discharge.
- 9106012 (outcome.window): COPD; discharged home at 00:00 and the death record carries the same minute.

The reference reproduced the expected rows of every added patient, so there were no new disagreements.

Final check_task: PASS; mutants: 14 total, 0 surviving, 0 waived, 0 invalid (config no longer runs).

## Round 2 (2026-12-04)

- Source wording: the Chia criterion above was read from the corpus file in this session (copied verbatim in round 1, re-checked against the file in round 2).
- Step 3: no change needed (no code away from a discharge time, no code used after the prediction time, no zero-length window, predicates already hold beyond the demo).
- Step 4: every key whose hidden answer differs from the usual definition is stated in request.md or is must-ask; nothing added.
- Step 5 (one decision, several keys): no must-ask decisions, so no decision needed another key. Aliases: every parametric key now has 4-8.
- Step 7: patients written in the round-1 mutation round carry `[added-after-check]`. `[convention]`: 9106012 (a death stamped at the discharge minute is not after discharge). No threshold mutant survived; no patient added.
- Final check_task (check_after.txt): PASS, mutants: 14 total, 0 surviving, 0 waived, 0 invalid (config no longer runs).
- Second reference: reference_g.yaml (gemini-3.8-flash) differs on one hidden patient, 9106006 (admitted exactly 6570 days after birth): reference_g drops the first stay. Settled against hidden_spec.yaml (`cohort.inclusion.adult`, inclusive at exactly 6570 days): the reference is right; reference.yaml unchanged. Demo rows identical.

## Independent review (2026-12-04)

Three fresh reviewers (lenses: requests, references, tests) read the whole set; each blocker was checked by a further fresh subagent given only the finding, this folder and the guide. Findings and verdicts are listed in review.md (section Independent review).

- Blocker (requests B3 and tests B1, both confirmed): patient 9106012, discharged home at 00:00 with a date-only death record at the same minute, was labelled "no event" by an unstated convention (exclusive window start). Fix (definition change): outcome.window and timing.gap now start inclusive; a death record or an admission stamped at the discharge minute counts; the outcome.window note says so, and request.md adds "(an admission or death recorded at the discharge time itself counts)". 9106012 is now expected true (written from hidden_spec.yaml before check_task) and no longer carries `[convention]`.
- A fresh subagent rewrote reference.yaml from the new hidden_spec.yaml (same step-2 prompt as before; the old reference was moved out of the folder first). It reproduced every expected row on its first check_task run; no disagreement.
- Minor (requests m5): ICD-10 J43 (emphysema) is not in the request's code list although ICD-9 492 is; recorded, not changed (the request states the codes, J43 is not in the demo, no label changes).
- Minor (tests M3): removed patient 9106010 (admitted at the minute of birth with COPD) and waived `flip_inclusive:windows.adult.end_inclusive` with the reason given there.
- Second reference: reference_g.yaml rewritten with `second_reference --force`; compare_refs: DIFFERENT on hidden patient 9106006 only (exactly 6570 days old), as in round 2 and for the same reason as H04 (inclusive start of the age window in reference_g.yaml). Settled for reference.yaml; demo rows identical.
- Final check_task (check_after.txt): PASS; demo data 83 rows, 25 positive, 24 patients; mutants: 14 total, 0 surviving, 1 waived, 0 invalid (config no longer runs).

## Re-review 1 (2026-12-04)

One fresh reviewer, given the brief and the lens that found this task's blocker in the independent review, read this task again (review_rereview_H06.md in the workspace). Each blocker was checked by a further fresh subagent given only the finding, this folder and the guide.

- Findings: 0 blockers, 4 minor.
- Minor M1 (fixed): request.md now says "(any admission type, including observation stays)"; the hidden value already counted them.
- Minor M3 (fixed): the outcome.window note now reads: "The 30 days are counted from the discharge time; a readmission or a death recorded at the discharge time itself counts. Deaths after discharge are recorded with a date only (at 00:00), so this matters for a discharge at 00:00; a death record dated the same day as a discharge later in the day falls before the discharge and does not count."
- Minor M2 (recorded): a new admission at the exact discharge minute gives a duplicate row in ACES (a known limitation); no demo or hidden patient has one.
- Minor M4 (recorded): ICD-9 491/492 are in the code set but ICD-10 J41, J42 and J43 are not; the request states the codes and none of them is in the demo.
- Second reference: compare_refs: DIFFERENT on hidden patient(s) 9106006 (demo data: 83 rows (25 positive) vs 83 rows (25 positive); identical). Same case as before (exactly 6570 days old, inclusive start of the age window in reference_g.yaml). Settled for reference.yaml.
- Final check_task (check_after.txt): PASS; demo data 83 rows, 25 positive, 24 patients; mutants: 14 total, 0 surviving, 1 waived, 0 invalid (config no longer runs).

## Re-review 2 (2026-12-04)

Second and last re-review round. One fresh reviewer, given the same brief and lens as in re-review 1, read this task again (review_rereview2_H06.md in the workspace). Each blocker went to a further fresh subagent given only the finding, this folder and the guide.

- Findings: 0 blockers, 2 minor; both fixed.
- Minor M1: request.md now puts "(any admission type, including observation stays)" on the index stays as well ("For every hospital stay (any admission type, including observation stays) of an adult ..."), and the cohort.trigger note says the same. The value and the reference already used every admission type.
- Minor M2: the Re-review 1 line on the outcome.window note now quotes the note as it is.
- Also: the Round 2 Step 5 line reworded ("no must-ask decisions, so no decision needed another key").
- Second reference: reference_g.yaml rewritten with `second_reference --force` after hidden_spec.yaml changed; compare_refs: SAME (demo data and every hidden patient); nothing to settle.
- Final check_task (check_after.txt): PASS; demo data 83 rows, 25 positive, 24 patients; mutants: 14 total, 0 surviving, 1 waived, 0 invalid (config no longer runs).
