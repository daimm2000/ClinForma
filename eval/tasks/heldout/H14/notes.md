# H14 notes

Type: ICU transfer. Underspecified.

## Source criterion (Chia)

- Corpus: Chia, chia_without_scope.zip (figshare doi 10.6084/m9.figshare.11855817.v2), file `NCT01743755_exc.txt`, line 7
- Id: `NCT01743755_exc:7`
- Text (verbatim; only the trailing carriage return/space removed): "Patients who require intensive care unit treatment."

Used as: admissions with an ICU admission from 24 h before the hospital admission up to the prediction time (admission + 24 h) are excluded.

## Decisions left out of request.md (must_ask)

One line per must_ask key: common default -> hidden answer (default / non-default).

- codes.icu_admission: common default = every ICU_ADMISSION code -> hidden: all except Neuro Stepdown and Neuro Intermediate (non-default).
- outcome.censoring: common default = patients discharged or dying in the outcome window without ICU admission stay in with label false -> hidden: same (default).

## Authorship

- request.md, hidden_spec.yaml, must_ask.yaml, notes.md: the held-out authoring session (step 1).
- reference.yaml: a fresh general-purpose subagent (step 2), one per task, given only the task path and the steps; it read only hidden_spec.yaml and the reference documents (task_authoring.md, decision_point_keys.md, demo_vocab.md) and reported DONE. The authoring session did not open reference.yaml or the subagent's transcript before step 4.
- timelines.yaml: the held-out authoring session (step 3), from hidden_spec.yaml alone; event times computed with Python; expected rows assigned from hidden_spec.yaml, without running check_task or aces_runner.

## check_task (step 4)

First run of check_task --no-mutation on 2026-12-03: PASS. The reference reproduced every expected row of the 8 step-3 patients and nothing else, so there were no disagreements to settle. Demo data: 147 rows, 13 positive, 53 patients.

## Mutation check (step 5)

The first mutation run left 4 surviving mutants. Added 2 patients (9114009, 9114010), each with its expected rows written from hidden_spec.yaml before check_task was run on it:

- 9114009 (cohort.exclusion.icu_in_first_24h): MICU admission at the same minute as the hospital admission (ICU discharge at 20 h).
- 9114010 (cohort.exclusion.early_exit): discharged home 20 h after admission.

The reference reproduced the expected rows of every added patient, so there were no new disagreements.

Waived 2 mutants in mutation_waivers.yaml, each because it cannot change a label in realistic data (the reason is given there); each was applied by hand to a copy of reference.yaml and gave identical demo rows with aces_runner.

Final check_task: PASS; mutants: 11 total, 0 surviving, 2 waived, 0 invalid (config no longer runs).

## Round 2 (2026-12-04)

- Source wording: the Chia criterion above was read from the corpus file in this session (copied verbatim in round 1, re-checked against the file in round 2).
- Step 3d: `codes.icu_admission` was written as a list of the seven care units seen in the demo other than the two excluded ones. Old value: "ICU admissions to true intensive care units only: every ^ICU_ADMISSION// code except ICU_ADMISSION//Neuro Stepdown and ICU_ADMISSION//Neuro Intermediate. Regex ^ICU_ADMISSION//(Medical|Surgical|Cardiac|Coronary|Trauma|Neuro Surgical). Used for both the exclusion and the outcome." New value: every care unit except Neuro Stepdown and Neuro Intermediate, including units not in the demo, regex `^ICU_ADMISSION//([^N]|N[^e]|Ne[^u]|Neu[^r]|Neur[^o]|Neuro[^ ]|Neuro [^IS]|Neuro S[^t]|Neuro I[^n])` (no look-ahead in ACES). The note and the must-ask answer are unchanged. Reason: 3d.
- Redone as for H04: fresh subagent (claude-opus-5-5, reply "DONE" only) wrote reference.yaml from the new hidden_spec.yaml; the 10 patients' expected rows re-derived from hidden_spec.yaml without opening the new reference (none changed); check_task with the mutation check: PASS on the first run, no disagreement, 0 surviving mutants, waivers unchanged.
- Demo counts before -> after: 147 rows, 13 positive, 53 patients -> 147 rows, 13 positive, 53 patients.
- Step 4: every key whose hidden answer differs from the usual definition is stated in request.md or is must-ask; nothing added. (Later exception, recorded in Re-review 1: outcome.window, whose hidden answer counts an ICU admission of a later stay inside the 48 h, is neither stated nor must-ask; no label is open to dispute.)
- Step 5 (one decision, several keys): appended the codes.icu_admission sentence to existing key outcome.event; added key cohort.exclusion.discharge_or_death_in_window (same decision as outcome.censoring); added key cohort.inclusion.full_outcome_window (same decision as outcome.censoring); added key cohort.inclusion.no_icu_first_24h (same decision as cohort.exclusion.icu_in_first_24h). Aliases: every parametric key now has 4-8.
- Step 6 (alternatives/): one file per must-ask key, written from reference.yaml:
  - codes.icu_admission: Every ICU admission code counts as an ICU admission, including the Neuro Stepdown and Neuro Intermediate units, both for the first-24-hour exclusion and for the outcome. Changes 2 hidden patient(s) (9114002, 9114003) and 2 demo patient(s); differs in predicates.icu_admission.code.regex.
  - outcome.censoring: Admissions where the patient is discharged or dies during the 48-hour outcome window are left out, whether or not an ICU admission came first. Changes 1 hidden patient(s) (9114008) and 26 demo patient(s); differs in windows.target.has.discharge_or_death.
  - cohort.exclusion.icu_in_first_24h: An ICU admission exactly at the prediction time (hospital admission + 24 h) does not exclude the admission; only ICU admissions from the hospital admission up to but not including the prediction time do. Changes 1 hidden patient(s) (9114005) and 0 demo patient(s); differs in windows.first_24h.has.icu_admission, windows.icu_first_24h.end, windows.icu_first_24h.end_inclusive, windows.icu_first_24h.has.icu_admission, windows.icu_first_24h.start, windows.icu_first_24h.start_inclusive.
- Step 7: patients written in the round-1 mutation round carry `[added-after-check]`. No threshold mutant survived; no patient added.
- Final check_task (check_after.txt): PASS, mutants: 11 total, 0 surviving, 2 waived, 0 invalid (config no longer runs).
- Second reference: reference_g.yaml (gemini-3.8-flash, written by `second_reference --force` after hidden_spec.yaml was final) gives the same rows as reference.yaml on the demo data and on every hidden patient (compare_refs: SAME); nothing to settle.

## Independent review (2026-12-04)

Three fresh reviewers (lenses: requests, references, tests) read the whole set; each blocker was checked by a further fresh subagent given only the finding, this folder and the guide. Findings and verdicts are listed in review.md (section Independent review).

- Blocker (requests B7, confirmed): two demo admissions (10004457, 10013049) are in the ICU from shortly before the recorded hospital admission time through the first 24 h, yet were kept with label false, because ICU admissions before the admission time did not exclude. Fix (definition change): cohort.exclusion.icu_in_first_24h (and its added key) now also excludes an ICU admission in the 24 h before the hospital admission time, both ends inclusive, as H15 does. The decision stays must-ask and is now non-default (common default: from the hospital admission on); the alternative is the old answer. This also answers tests M5 (the old other answer changed only an exact-minute patient). Added patients 9114011 (ICU 2 h before admission; expected []), 9114012 (dies on arrival; expected []), 9114013 (ICU exactly 24 h before admission; expected []) and 9114014 (ICU of an earlier stay 24 h 30 min before; expected one row, false), all written from hidden_spec.yaml before check_task.
- Minor (references #6): outcome.window now says that an ICU admission inside the 48 h counts even when it belongs to a later hospital stay (the window is not cut at the discharge); no row changes.
- A fresh subagent rewrote reference.yaml from the new hidden_spec.yaml (old reference moved out first). It reproduced every expected row; no disagreement. alternatives/ rewritten from the new reference. Waived two more mutants (`drop_has:windows.first_24h.has.death`, `flip_inclusive:windows.pre_admission_icu.end_inclusive`) with the reasons given there. Demo: 147 rows, 13 positive, 53 patients -> 145 rows, 13 positive, 52 patients.
- Second reference: reference_g.yaml rewritten with `second_reference --force`; compare_refs: SAME; nothing to settle.
- Final check_task (check_after.txt): PASS; demo data 145 rows, 13 positive, 52 patients; mutants: 17 total, 0 surviving, 4 waived, 0 invalid (config no longer runs).

## Re-review 1 (2026-12-04)

One fresh reviewer, given the brief and the lens that found this task's blocker in the independent review, read this task again (review_rereview_H14.md in the workspace). Each blocker was checked by a further fresh subagent given only the finding, this folder and the guide.

- Findings: 1 blocker, 3 minor.
- Blocker (confirmed): cohort.exclusion.icu_in_first_24h was settled by the request ("who do not require intensive care unit ..."), so asking could not pay off. Fix: it is no longer must-ask (removed from must_ask.yaml and tasks.yaml defaults; its alternative removed). Must-ask is now codes.icu_admission and outcome.censoring. hidden_spec.yaml values, reference.yaml and the patients are unchanged.
- Minor M3 (fixed): the "Used as" line above updated.
- Minor M1 (recorded): counting an ICU admission in a later stay inside the 48 h is stated in the hidden note but not the request; no demo or hidden label is open to dispute.
- Minor M2 (recorded): the pre-admission rule is a fixed 24 h look-back on ICU admission events; no row changes.
- Second reference: compare_refs: SAME (demo data and every hidden patient); nothing to settle.
- Final check_task (check_after.txt): PASS; demo data 145 rows, 13 positive, 52 patients; mutants: 17 total, 0 surviving, 4 waived, 0 invalid (config no longer runs).

## Re-review 2 (2026-12-04)

Second and last re-review round. One fresh reviewer, given the same brief and lens as in re-review 1, read this task again (review_rereview2_H14.md in the workspace). Each blocker went to a further fresh subagent given only the finding, this folder and the guide.

- Findings: 1 blocker, 2 minor.
- Blocker (confirmed): cohort.exclusion.early_exit counted a hospital discharge at the admission minute itself, so a back-to-back transfer (the discharge that ends the earlier stay) excluded the new admission; demo patient 10002930's internal psych transfer admission of 2197-04-08 19:37 was wrongly dropped. Fix (definition change): a death from the admission minute up to admission + 24 h still excludes, but a live discharge counts only after the admission minute; the value says that a stay admitted and discharged alive within the same minute is therefore kept (the data cannot tell it from a transfer), and the note adds "A discharge at the admission minute that ends an earlier stay (a back-to-back transfer) does not count." Added patients 9114015 (back-to-back stays; two rows, false and true), 9114016 (discharged exactly at 24 h; []) and 9114017 (discharged at 24 h 30 min; false), expected rows written from hidden_spec.yaml before check_task. Old reference moved out; a fresh subagent wrote reference.yaml from hidden_spec.yaml alone; alternatives/ rewritten from it.
- The new reference reproduced every expected row on its first check_task run; no disagreement. Demo: 145 rows, 13 positive, 52 patients -> 146 rows, 13 positive, 52 patients (the added row is 10002930, 2197-04-09 19:37, false). Mutation: the waivers for `drop_has:windows.first_24h.has.death` and `flip_inclusive:windows.pre_admission_icu.end_inclusive` named windows the new reference does not have and were removed; three mutants of the end of `early_death` (end_inclusive flip, end +1 h, end -1 h) are waived with the reason given in mutation_waivers.yaml (an in-hospital death after the admission minute always comes with a died discharge that early_discharge already catches).
- Minor M1 (fixed): added patient 9114018 (dies on the ward at 40 h without ICU; expected false); the outcome.window note now carries the outcome.censoring sentence word for word, so its answer no longer leaks without credit; alias `short_stay` removed from early_exit. Alias `first_24h` also removed from early_exit, because it is contained in the key name icu_in_first_24h of the same family.
- Minor M2 (fixed): the Round 2 Step 4 line now notes the outcome.window exception recorded in re-review 1.
- Second reference: reference_g.yaml rewritten with `second_reference --force` after hidden_spec.yaml changed; compare_refs: SAME (demo data and every hidden patient); nothing to settle.
- Final check_task (check_after.txt): PASS; demo data 146 rows, 13 positive, 52 patients; mutants: 24 total, 0 surviving, 5 waived, 0 invalid (config no longer runs).
