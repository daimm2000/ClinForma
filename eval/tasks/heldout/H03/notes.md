# H03 notes

Type: in-hospital mortality after the first 24 h of a hospital admission. Fully specified.

## Source criterion (Chia)

- Corpus: Chia, chia_without_scope.zip (figshare doi 10.6084/m9.figshare.11855817.v2), file `NCT03126214_inc.txt`, line 1
- Id: `NCT03126214_inc:1`
- Text (verbatim; only the trailing carriage return/space removed): "Age = 65 years with one additional stroke risk factor (hypertension, diabetes, heart failure history of or left ventricular ejection fraction <0.40), previous stroke or transient ischemic attack)."

Used as: age 65 or older plus at least one of hypertension, diabetes, heart failure history, or previous stroke or TIA, all from earlier hospital stays. The "=" in the corpus text stands for "≥" (lost in the corpus encoding). The left ventricular ejection fraction part cannot be expressed in the demo data and is dropped.

## Decisions left out of request.md (must_ask)

None: the request settles every label-changing decision (must_ask.yaml is []).

## Authorship

- request.md, hidden_spec.yaml, must_ask.yaml, notes.md: the held-out authoring session (step 1).
- reference.yaml: a fresh general-purpose subagent (step 2), one per task, given only the task path and the steps; it read only hidden_spec.yaml and the reference documents (task_authoring.md, decision_point_keys.md, demo_vocab.md) and reported DONE. The authoring session did not open reference.yaml or the subagent's transcript before step 4.
- timelines.yaml: the held-out authoring session (step 3), from hidden_spec.yaml alone; event times computed with Python; expected rows assigned from hidden_spec.yaml, without running check_task or aces_runner.

## check_task (step 4)

First run of check_task --no-mutation on 2026-12-03: PASS. The reference reproduced every expected row of the 8 step-3 patients and nothing else, so there were no disagreements to settle. Demo data: 63 rows, 7 positive, 22 patients.

## Mutation check (step 5)

The first mutation run left 6 surviving mutants. Added 1 patients (9103009), each with its expected rows written from hidden_spec.yaml before check_task was run on it:

- 9103009 (cohort.exclusion.early_exit): prior hypertension; death recorded 20 h after admission, died discharge 25 h after admission.

The reference reproduced the expected rows of every added patient, so there were no new disagreements.

Waived 5 mutants in mutation_waivers.yaml, each because it cannot change a label in realistic data (the reason is given there); each was applied by hand to a copy of reference.yaml and gave identical demo rows with aces_runner.

Final check_task: PASS; mutants: 16 total, 0 surviving, 5 waived, 0 invalid (config no longer runs).

## Round 2 (2026-12-04)

- Source wording: the Chia criterion above was read from the corpus file in this session (copied verbatim in round 1, re-checked against the file in round 2).
- Step 3: no change needed (no code away from a discharge time, no code used after the prediction time, no zero-length window, predicates already hold beyond the demo).
- Step 4: every key whose hidden answer differs from the usual definition is stated in request.md or is must-ask; nothing added.
- Step 5 (one decision, several keys): no must-ask decisions, so no decision needed another key. Aliases: every parametric key now has 4-8.
- Step 7: patients written in the round-1 mutation round carry `[added-after-check]`. No threshold mutant survived; no patient added.
- Final check_task (check_after.txt): PASS, mutants: 16 total, 0 surviving, 5 waived, 0 invalid (config no longer runs).
- Second reference: reference_g.yaml (gemini-3.8-flash, written by `second_reference --force` after hidden_spec.yaml was final) gives the same rows as reference.yaml on the demo data and on every hidden patient (compare_refs: SAME); nothing to settle.

## Re-review 2 (2026-12-04)

- No re-review (the task was not changed in re-review 1). Only the Round 2 Step 5 line above was reworded (the same slip that the H15 reviewer found): "no must-ask decisions, so no decision needed another key".
- Second reference: compare_refs: SAME (demo data and every hidden patient); nothing to settle.
- Final check_task (check_after.txt): PASS; demo data 63 rows, 7 positive, 22 patients; mutants: 16 total, 0 surviving, 5 waived, 0 invalid (config no longer runs).
