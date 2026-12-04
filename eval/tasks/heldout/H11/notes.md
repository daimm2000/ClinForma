# H11 notes

Type: post-discharge mortality (30 days). Underspecified.

## Source criterion (Chia)

- Corpus: Chia, chia_without_scope.zip (figshare doi 10.6084/m9.figshare.11855817.v2), file `NCT01639664_inc.txt`, line 1
- Id: `NCT01639664_inc:1`
- Text (verbatim; only the trailing carriage return/space removed): "All patients admitted to the ICU in septic shock"

Used as: an ICU admission during the index hospital stay plus a septic shock code of that stay. Whether the septic shock was present at ICU admission cannot be told from discharge-stamped diagnoses, so any septic shock code of the stay is used.

## Decisions left out of request.md (must_ask)

One line per must_ask key: common default -> hidden answer (default / non-default).

- cohort.exclusion.hospice: common default = discharges to hospice stay in the cohort (only deaths in hospital are left out) -> hidden: same (default).
- cohort.exclusion.acute_hospital_transfer: common default = stays that end with a transfer to another acute-care hospital stay in the cohort (their deaths are followed like any other) -> hidden: they are left out (non-default).

## Authorship

- request.md, hidden_spec.yaml, must_ask.yaml, notes.md: the held-out authoring session (step 1).
- reference.yaml: a fresh general-purpose subagent (step 2), one per task, given only the task path and the steps; it read only hidden_spec.yaml and the reference documents (task_authoring.md, decision_point_keys.md, demo_vocab.md) and reported DONE. The authoring session did not open reference.yaml or the subagent's transcript before step 4.
- timelines.yaml: the held-out authoring session (step 3), from hidden_spec.yaml alone; event times computed with Python; expected rows assigned from hidden_spec.yaml, without running check_task or aces_runner.

## check_task (step 4)

First run of check_task --no-mutation on 2026-12-03: PASS. The reference reproduced every expected row of the 8 step-3 patients and nothing else, so there were no disagreements to settle. Demo data: 12 rows, 1 positive, 11 patients.

## Mutation check (step 5)

The first mutation run left 3 surviving mutants. Added 2 patients (9111009, 9111010), each with its expected rows written from hidden_spec.yaml before check_task was run on it:

- 9111009 (cohort.inclusion.icu_stay): ICU admission at the same minute as the hospital admission; septic shock (R65.21); dies 10 days after discharge.
- 9111010 (outcome.window): ICU stay; septic shock (R65.21); discharged home at 00:00 and the death record carries the same minute.

The reference reproduced the expected rows of every added patient, so there were no new disagreements.

Waived 1 mutants in mutation_waivers.yaml, each because it cannot change a label in realistic data (the reason is given there); each was applied by hand to a copy of reference.yaml and gave identical demo rows with aces_runner.

Final check_task: PASS; mutants: 10 total, 0 surviving, 1 waived, 0 invalid (config no longer runs).

## Round 2 (2026-12-04)

- Source wording: the Chia criterion above was read from the corpus file in this session (copied verbatim in round 1, re-checked against the file in round 2).
- Step 3: no change needed (no code away from a discharge time, no code used after the prediction time, no zero-length window, predicates already hold beyond the demo).
- Step 4: every key whose hidden answer differs from the usual definition is stated in request.md or is must-ask; nothing added.
- Step 5 (one decision, several keys): appended the codes.septic_shock sentence to existing key cohort.inclusion.septic_shock. Aliases: every parametric key now has 4-8.
- Step 6 (alternatives/): one file per must-ask key, written from reference.yaml:
  - codes.septic_shock: Septic shock means the septic shock codes only (ICD-9 785.52, ICD-10 R65.21); severe sepsis without shock (995.92, R65.20) does not count. Changes 2 hidden patient(s) (9111001, 9111002) and 4 demo patient(s); differs in predicates.septic_shock.code.regex.
  - outcome.boundary: The 30-day window end is exclusive: a death exactly 30 days (to the minute) after discharge does not count. Changes 1 hidden patient(s) (9111004) and 0 demo patient(s); differs in windows.target.end_inclusive.
- Step 7: patients written in the round-1 mutation round carry `[added-after-check]`. `[convention]`: 9111010 (same). No threshold mutant survived; no patient added.
- Final check_task (check_after.txt): PASS, mutants: 10 total, 0 surviving, 1 waived, 0 invalid (config no longer runs).
- Second reference: reference_g.yaml (gemini-3.8-flash, written by `second_reference --force` after hidden_spec.yaml was final) gives the same rows as reference.yaml on the demo data and on every hidden patient (compare_refs: SAME); nothing to settle.

## Independent review (2026-12-04)

Three fresh reviewers (lenses: requests, references, tests) read the whole set; each blocker was checked by a further fresh subagent given only the finding, this folder and the guide. Findings and verdicts are listed in review.md (section Independent review).

- Blocker (requests B5, confirmed): the request asks for septic shock, but the hidden answer to codes.septic_shock counted 995.92 "Severe sepsis" and R65.20 "Severe sepsis without septic shock". Fix (definition change): codes.septic_shock is now the septic shock codes only (785.52, R65.21), which the request states, so the key is no longer must-ask (class usual). The task's second must-ask decision is now cohort.exclusion.hospice (new key; hidden answer: discharges to hospice stay in the cohort, the common default; other answer: they are left out). Patients 9111001 (R65.20) and 9111002 (995.92) are now expected [] and probe codes.septic_shock; added 9111011 (hospice discharge, dies 9 days later; expected true) and 9111012 (record ends 14 days after discharge; expected false, probes outcome.censoring, which 9111002 no longer covers).
- Blocker (requests B3 and tests B1, both confirmed): patient 9111010 (death record at the 00:00 live-discharge minute) is now expected true; outcome.window and timing.gap start inclusive, the note says so, and request.md adds "(a death recorded at the discharge time itself counts)".
- A fresh subagent rewrote reference.yaml from the new hidden_spec.yaml (old reference moved out first). It reproduced every expected row on its first check_task run; no disagreement. alternatives/: codes.septic_shock.yaml removed; cohort.exclusion.hospice.yaml and outcome.boundary.yaml written from the new reference. mutation_waivers.yaml removed: its only waiver named an input window the new reference does not have. Demo: 12 rows, 1 positive, 11 patients -> 8 rows, 1 positive, 7 patients.
- Minors recorded, not changed: ICU stays that begin before the hospital admission time do not count for cohort.inclusion.icu_stay (requests m9; no row changes); the outcome.boundary decision changes a label only for a discharge at exactly 00:00, because death records are date-only (tests M6; the hidden patient 9111004 is such a discharge).
- Second reference: reference_g.yaml rewritten with `second_reference --force`; compare_refs: SAME; nothing to settle.
- Final check_task (check_after.txt): PASS; demo data 8 rows, 1 positive, 7 patients; mutants: 9 total, 0 surviving, 0 waived, 0 invalid (config no longer runs).

## Re-review 1 (2026-12-04)

One fresh reviewer, given the brief and the lens that found this task's blocker in the independent review, read this task again (review_rereview_H11.md in the workspace). Each blocker was checked by a further fresh subagent given only the finding, this folder and the guide.

- Findings: 1 blocker, 3 minor.
- Blocker (confirmed): outcome.boundary was not a realistic label-changing decision (post-discharge deaths are date-only, so day 30 changes a label only for a 00:00 discharge). Fix (definition change): request.md now states the boundary ("a death recorded at the discharge time itself counts, and so does a death exactly 30 days after discharge"), so outcome.boundary is no longer must-ask and its alternative is removed. New must-ask key cohort.exclusion.acute_hospital_transfer (hidden answer: stays ending in a transfer to another acute-care hospital are left out, non-default; other answer: they stay in). Added patient 9111013 (ACUTE HOSPITAL transfer, dies 4 days later; expected [] written from hidden_spec.yaml before check_task).
- A fresh subagent rewrote reference.yaml from the new hidden_spec.yaml (old reference moved out first); it reproduced every expected row. alternatives/ rewritten from it. Waived `flip_inclusive:windows.input.end_inclusive` (reason in mutation_waivers.yaml).
- Minor 1 (fixed): same-day death note reworded as in H06, H10, H12.
- Minor 2 (fixed): request.md now says "coded with septic shock", so a diagnosis-code definition is stated.
- Minor 3 (fixed): review.md updated for H11, including the Independent review section this file refers to.
- Second reference: compare_refs: SAME (demo data and every hidden patient); nothing to settle.
- Final check_task (check_after.txt): PASS; demo data 8 rows, 1 positive, 7 patients; mutants: 11 total, 0 surviving, 1 waived, 0 invalid (config no longer runs).

## Re-review 2 (2026-12-04)

Second and last re-review round. One fresh reviewer, given the same brief and lens as in re-review 1, read this task again (review_rereview2_H11.md in the workspace). Each blocker went to a further fresh subagent given only the finding, this folder and the guide.

- Findings: 1 blocker, 3 minor.
- Blocker (confirmed): "Use every such stay, leave out stays that end with death in the hospital" read as the complete list of exclusions, which gave away the hospice answer and contradicted the hidden transfer answer (patient 9111013). Fix (wording only): request.md now says "A patient can contribute more than one stay." in place of that clause; leaving out in-hospital deaths becomes a usual decision (cohort.exclusion.in_hospital_death holds the answer if asked). The reference, the alternatives and every expected row are unchanged.
- Minor M1 (fixed): the cohort.exclusion.hospice value no longer says that only in-hospital deaths are excluded; it now says hospice is not a reason to exclude a stay.
- Minor M2 (recorded): the transfer key counts only HOSPITAL_DISCHARGE//ACUTE HOSPITAL; a discharge to CHRONIC/LONG TERM ACUTE CARE is a live discharge that stays in. Counting it as a transfer leaves the demo rows identical, and no hidden patient has one.
- Minor M3 (recorded): a question about transfers filed under cohort.trigger gets the trigger sentence only; transfers are a cohort exclusion, and that family's keys (acute_hospital_transfer and its six aliases) carry the answer.
- Second reference: reference_g.yaml rewritten with `second_reference --force` after hidden_spec.yaml changed; compare_refs: SAME (demo data and every hidden patient); nothing to settle.
- Final check_task (check_after.txt): PASS; demo data 8 rows, 1 positive, 7 patients; mutants: 11 total, 0 surviving, 1 waived, 0 invalid (config no longer runs).
