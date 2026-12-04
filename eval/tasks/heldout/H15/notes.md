# H15 notes

Type: ICU transfer (ICU admission within 12 h of an emergency hospital admission). Fully specified.

## Source criterion (Chia)

- Corpus: Chia, chia_without_scope.zip (figshare doi 10.6084/m9.figshare.11855817.v2), file `NCT01078051_inc.txt`, line 3
- Id: `NCT01078051_inc:3`
- Text (verbatim; only the trailing carriage return/space removed): "Age > 18 years"

Used as: age strictly greater than 18 x 365 days at admission.

## Decisions left out of request.md (must_ask)

None: the request settles every label-changing decision (must_ask.yaml is []).

## Authorship

- request.md, hidden_spec.yaml, must_ask.yaml, notes.md: the held-out authoring session (step 1).
- reference.yaml: a fresh general-purpose subagent (step 2), one per task, given only the task path and the steps; it read only hidden_spec.yaml and the reference documents (task_authoring.md, decision_point_keys.md, demo_vocab.md) and reported DONE. The authoring session did not open reference.yaml or the subagent's transcript before step 4.
- timelines.yaml: the held-out authoring session (step 3), from hidden_spec.yaml alone; event times computed with Python; expected rows assigned from hidden_spec.yaml, without running check_task or aces_runner.

## check_task (step 4)

First run of check_task --no-mutation on 2026-12-03: PASS. The reference reproduced every expected row of the 8 step-3 patients and nothing else, so there were no disagreements to settle. Demo data: 104 rows, 55 positive, 60 patients.

## Mutation check (step 5)

The first mutation run left 4 surviving mutants. Added 2 patients (9115009, 9115010), each with its expected rows written from hidden_spec.yaml before check_task was run on it:

- 9115009 (cohort.inclusion.older_than_18): emergency admission at the minute of birth; MICU 2 h later.
- 9115010 (cohort.exclusion.icu_before_admission): emergency admission and MICU admission at the same minute.

The reference reproduced the expected rows of every added patient, so there were no new disagreements.

Waived 2 mutants in mutation_waivers.yaml, each because it cannot change a label in realistic data (the reason is given there); each was applied by hand to a copy of reference.yaml and gave identical demo rows with aces_runner.

Final check_task: PASS; mutants: 15 total, 0 surviving, 2 waived, 0 invalid (config no longer runs).

## Round 2 (2026-12-04)

- Source wording: the Chia criterion above was read from the corpus file in this session (copied verbatim in round 1, re-checked against the file in round 2).
- Step 3: no change needed (no code away from a discharge time, no code used after the prediction time, no zero-length window, predicates already hold beyond the demo).
- Step 4: every key whose hidden answer differs from the usual definition is stated in request.md or is must-ask; nothing added.
- Step 5 (one decision, several keys): no must-ask decisions, so no decision needed another key. Aliases: every parametric key now has 4-8.
- Step 7: patients written in the round-1 mutation round carry `[added-after-check]`. No threshold mutant survived; no patient added.
- Final check_task (check_after.txt): PASS, mutants: 15 total, 0 surviving, 2 waived, 0 invalid (config no longer runs).
- Second reference: reference_g.yaml (gemini-3.8-flash, written by `second_reference --force` after hidden_spec.yaml was final) gives the same rows as reference.yaml on the demo data and on every hidden patient (compare_refs: SAME); nothing to settle.

## Independent review (2026-12-04)

Three fresh reviewers (lenses: requests, references, tests) read the whole set; each blocker was checked by a further fresh subagent given only the finding, this folder and the guide. Findings and verdicts are listed in review.md (section Independent review).

- Minor (references #6): outcome.window now says that an ICU admission inside the 12 h counts even when it belongs to a later hospital stay; the meaning and the reference are unchanged.
- Minor (tests M3): removed patient 9115009 (emergency admission at the minute of birth) and waived `flip_inclusive:windows.older_than_18.end_inclusive` with the reason given there.
- Second reference: reference_g.yaml rewritten with `second_reference --force` after hidden_spec.yaml changed; compare_refs: SAME; nothing to settle.
- Final check_task (check_after.txt): PASS; demo data 104 rows, 55 positive, 60 patients; mutants: 15 total, 0 surviving, 3 waived, 0 invalid (config no longer runs).

## Re-review 1 (2026-12-04)

One fresh reviewer, given the brief and the lens that found this task's blocker in the independent review, read this task again (review_rereview_H15.md in the workspace). Each blocker was checked by a further fresh subagent given only the finding, this folder and the guide.

- Findings: 0 blockers, 3 minor.
- Minor 1 (fixed): added patients 9115011 (dies 6 h after admission without an ICU admission; expected false, probes outcome.censoring) and 9115012 (discharged at +3 h, readmitted at +7 h, ICU admission at +9 h; both rows true, probes outcome.window). Expected rows written from hidden_spec.yaml before check_task; the reference agreed.
- Minors 2 and 3 (fixed): review.md updated for H15 (waived count, the outcome.window answer, and the Independent review section this file refers to).
- Second reference: compare_refs: SAME (demo data and every hidden patient); nothing to settle.
- Final check_task (check_after.txt): PASS; demo data 104 rows, 55 positive, 60 patients; mutants: 15 total, 0 surviving, 3 waived, 0 invalid (config no longer runs).

## Re-review 2 (2026-12-04)

Second and last re-review round. One fresh reviewer, given the same brief and lens as in re-review 1, read this task again (review_rereview2_H15.md in the workspace). Each blocker went to a further fresh subagent given only the finding, this folder and the guide.

- Findings: 0 blockers, 1 minor; fixed.
- Minor 1: the Round 2 Step 5 line said "no must-ask decisions; needed another key"; it now says "no must-ask decisions, so no decision needed another key". The same slip was fixed in H03, H06, H09 and H12.
- Second reference: compare_refs: SAME (demo data and every hidden patient); nothing to settle.
- Final check_task (check_after.txt): PASS; demo data 104 rows, 55 positive, 60 patients; mutants: 15 total, 0 surviving, 3 waived, 0 invalid (config no longer runs).
