# H13 notes

Type: prolonged ICU stay (3 days or more). Underspecified.

## Source criterion (Chia)

- Corpus: Chia, chia_without_scope.zip (figshare doi 10.6084/m9.figshare.11855817.v2), file `NCT02106624_exc.txt`, line 7
- Id: `NCT02106624_exc:7`
- Text (verbatim; only the trailing carriage return/space removed): "re-admission to ICU and has been enrolled during former admission to ICU"

Used as: each patient enters once, through the first ICU stay in the record; ICU readmissions are not used.

## Decisions left out of request.md (must_ask)

One line per must_ask key: common default -> hidden answer (default / non-default).

- outcome.censoring: common default = keep stays that end in death in the ICU and label them by length -> hidden: stays ending in death in the ICU are excluded (non-default).
- outcome.boundary: common default = a stay of exactly 72 h counts as 3 days -> hidden: same (default).

## Authorship

- request.md, hidden_spec.yaml, must_ask.yaml, notes.md: the held-out authoring session (step 1).
- reference.yaml: a fresh general-purpose subagent (step 2), one per task, given only the task path and the steps; it read only hidden_spec.yaml and the reference documents (task_authoring.md, decision_point_keys.md, demo_vocab.md) and reported DONE. The authoring session did not open reference.yaml or the subagent's transcript before step 4.
- timelines.yaml: the held-out authoring session (step 3), from hidden_spec.yaml alone; event times computed with Python; expected rows assigned from hidden_spec.yaml, without running check_task or aces_runner.

## check_task (step 4)

First run of check_task --no-mutation on 2026-12-03: PASS. The reference reproduced every expected row of the 8 step-3 patients and nothing else, so there were no disagreements to settle. Demo data: 79 rows, 34 positive, 79 patients.

## Mutation check (step 5)

The first mutation run left 6 surviving mutants. Added 1 patients (9113009), each with its expected rows written from hidden_spec.yaml before check_task was run on it:

- 9113009 (outcome.censoring): first ICU stay of 4 days ends with death; death record, died discharge and ICU discharge at the same minute.

The reference reproduced the expected rows of every added patient, so there were no new disagreements.

Waived 5 mutants in mutation_waivers.yaml, each because it cannot change a label in realistic data (the reason is given there); each was applied by hand to a copy of reference.yaml and gave identical demo rows with aces_runner.

Final check_task: PASS; mutants: 16 total, 0 surviving, 5 waived, 0 invalid (config no longer runs).

## Round 2 (2026-12-04)

- Source wording: the Chia criterion above was read from the corpus file in this session (copied verbatim in round 1, re-checked against the file in round 2).
- Step 3: no change needed (no code away from a discharge time, no code used after the prediction time, no zero-length window, predicates already hold beyond the demo).
- Step 4: the first-ICU-stay rule (cohort.sampling) was already stated in request.md ("Use only each patient's first ICU stay; ICU readmissions are not included again"); nothing added.
- Step 5 (one decision, several keys): added key cohort.exclusion.icu_death (same decision as outcome.censoring); added key cohort.inclusion.survived_icu_stay (same decision as outcome.censoring); appended the outcome.boundary sentence to existing key outcome.event. Aliases: every parametric key now has 4-8.
- Step 6 (alternatives/): one file per must-ask key, written from reference.yaml:
  - outcome.censoring: Stays that end with death in the ICU stay in the cohort and are labelled by their length like any other stay. Changes 3 hidden patient(s) (9113003, 9113004, 9113009) and 6 demo patient(s); differs in windows.icu_stay.has.icu_death.
  - outcome.boundary: A prolonged stay means strictly more than 72 hours: a stay of exactly 72 hours (ICU discharge at ICU admission + 72 h) is not prolonged. Changes 1 hidden patient(s) (9113001) and 0 demo patient(s); differs in windows.target.end_inclusive.
- Step 7: patients written in the round-1 mutation round carry `[added-after-check]`. No threshold mutant survived; no patient added.
- Final check_task (check_after.txt): PASS, mutants: 16 total, 0 surviving, 5 waived, 0 invalid (config no longer runs).
- Second reference: reference_g.yaml (gemini-3.8-flash) differs on 3 demo patients (10001217, 10021938, 10031757): reference false, reference_g true. reference_g labels a stay true when any ICU discharge falls from ICU admission + 72 h to + 30 days, so a later ICU stay counts. Two probe configs run with aces_runner showed that for all three the first ICU stay ends before 72 h and a later ICU discharge follows within 30 days. hidden_spec.yaml (`outcome.event`, `outcome.window`) measures the first ICU discharge after the ICU admission, so the reference is right and reference_g.yaml is wrong; reference.yaml unchanged. No hidden patient had this shape, so I added 9113010 ([added-after-check]: first ICU stay 48 h, ICU readmission on day 4 lasting 3 days; expected false, written from hidden_spec.yaml before check_task was run on it). The reference reproduces it (check_task PASS, 0 surviving mutants); reference_g gives true.

## Full-data reference check (Dec 4)

The development session ran the frozen references on full MIMIC-IV. reference.yaml: 48071 rows of 48071 patients, 18380 with label 1. reference_g.yaml against it: 0 rows only the reference has, 0 rows only the second reference has, 3189 label changes; the difference remains when patients with a discharge and an admission at the same minute are left out.

Every difference between the two configs (settled by a fresh subagent that saw only the two configs as A and B, hidden_spec.yaml, the guide and demo_vocab.md; the authoring session agreed with every verdict):

- Code patterns `^X//.*` (reference) vs `^X//` (second reference): the same prefix test; both allowed; no row can differ.
- Early exit as one predicate or(icu_discharge, hosp_discharge, death) counted 0 vs three separate counts of 0, same window [ICU admission, + 24 h] with both ends included: equivalent; both allowed.
- Death during the ICU stay as or(death, died_in_hospital) counted 0 vs two separate counts of 0, same `start -> icu_discharge` window: equivalent; both allowed.
- First ICU stay only, and the trigger: identical apart from window names.
- Prediction time: a separate input window ending at ICU admission + 24 h (reference) vs `index_timestamp` on the early-exit window ending at the same time (second reference): the same time; the input window has no constraints; both allowed.
- Label: the reference labels true when the first ICU discharge after the ICU admission is at or after ICU admission + 72 h; the second reference labels true when any ICU discharge falls from ICU admission + 72 h to + 72 h + 30 days. Decided for the reference by outcome.event: "The stay ends at the first ICU discharge (^ICU_DISCHARGE//) after the ICU admission; the label is true when that ICU discharge is at or after ICU admission + 72 hours." This difference produces label changes only, in two ways, and it shows on the full data (it accounts for the 3189 label changes):
  - a first ICU stay shorter than 72 h followed by another ICU discharge (an ICU readmission) from + 72 h to + 72 h + 30 days: reference false, second reference true. Shown by hidden patient 9113010 and 3 demo patients.
  - a first ICU stay longer than 72 h + 30 days: reference true, second reference false. No demo or hidden patient had it; added hidden patient 9113011 (first ICU stay of 35 days; expected true, written from hidden_spec.yaml before check_task). The reference gives true, the second reference false.

Result: reference.yaml implements hidden_spec.yaml; reference_g.yaml is kept as it is and differs from it as recorded here. hidden_spec.yaml, reference.yaml, must_ask.yaml and alternatives/ are unchanged. check_task H13: PASS; demo data 79 rows, 34 positive, 79 patients; mutants: 16 total, 0 surviving, 5 waived. compare_refs (compare_refs_fullrefs.txt in the workspace): DIFFERENT on 3 demo patients and hidden patients 9113010 and 9113011, all settled for reference.yaml as above.
