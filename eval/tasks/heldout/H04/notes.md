# H04 notes

Type: 30-day readmission. Underspecified.

## Source criterion (Chia)

- Corpus: Chia, chia_without_scope.zip (figshare doi 10.6084/m9.figshare.11855817.v2), file `NCT00198913_inc.txt`, line 1
- Id: `NCT00198913_inc:1`
- Text (verbatim; only the trailing carriage return/space removed): "type 2 diabetic, age 18 and over, informed consent,"

Used as: type 2 diabetes (codes from the index stay or earlier) and age 18 or older. "Informed consent" has no counterpart in the data and is dropped.

## Decisions left out of request.md (must_ask)

One line per must_ask key: common default -> hidden answer (default / non-default).

- outcome.event: common default = any hospital admission is a readmission -> hidden: only unplanned admissions (not ELECTIVE, not SURGICAL SAME DAY ADMISSION) (non-default).
- outcome.censoring: common default = patients who die within 30 days without a readmission stay in with label false -> hidden: same (default).

## Authorship

- request.md, hidden_spec.yaml, must_ask.yaml, notes.md: the held-out authoring session (step 1).
- reference.yaml: a fresh general-purpose subagent (step 2), one per task, given only the task path and the steps; it read only hidden_spec.yaml and the reference documents (task_authoring.md, decision_point_keys.md, demo_vocab.md) and reported DONE. The authoring session did not open reference.yaml or the subagent's transcript before step 4.
- timelines.yaml: the held-out authoring session (step 3), from hidden_spec.yaml alone; event times computed with Python; expected rows assigned from hidden_spec.yaml, without running check_task or aces_runner.

## check_task (step 4)

First run of check_task --no-mutation on 2026-12-03: PASS. The reference reproduced every expected row of the 8 step-3 patients and nothing else, so there were no disagreements to settle. Demo data: 108 rows, 20 positive, 33 patients.

## Mutation check (step 5)

The first mutation run left 7 surviving mutants. Added 4 patients (9104009, 9104010, 9104011, 9104012), each with its expected rows written from hidden_spec.yaml before check_task was run on it:

- 9104009 (cohort.exclusion.in_hospital_death): type 2 diabetes stay discharged home; 60 days later an admission and a died discharge at the same minute.
- 9104010 (cohort.inclusion.adult): admitted exactly 6570 days (18 x 365) after birth; type 2 diabetes; urgent readmission 10 days after discharge.
- 9104011 (cohort.inclusion.adult): admitted 1 minute before reaching 6570 days of age; type 2 diabetes; urgent readmission 10 days after discharge.
- 9104012 (cohort.inclusion.adult): admitted at the minute of birth; type 2 diabetes coded; urgent readmission 10 days after discharge.

The reference reproduced the expected rows of every added patient, so there were no new disagreements.

Waived 1 mutants in mutation_waivers.yaml, each because it cannot change a label in realistic data (the reason is given there); each was applied by hand to a copy of reference.yaml and gave identical demo rows with aces_runner.

Final check_task: PASS; mutants: 14 total, 0 surviving, 1 waived, 0 invalid (config no longer runs).

## Round 2 (2026-12-04)

- Source wording: the Chia criterion above was read from the corpus file in this session (copied verbatim in round 1, re-checked against the file in round 2).
- Step 3d: `outcome.event` was written as a list of the seven non-elective admission types seen in the demo. Old value: "An unplanned hospital admission: any hospital admission whose admission type is not ELECTIVE and not SURGICAL SAME DAY ADMISSION. Regex ^HOSPITAL_ADMISSION//(EW EMER\.|URGENT|DIRECT EMER\.|OBSERVATION ADMIT|EU OBSERVATION|DIRECT OBSERVATION|AMBULATORY OBSERVATION)//". New value: every admission type except ELECTIVE and SURGICAL SAME DAY ADMISSION, including types not in the demo, regex `^HOSPITAL_ADMISSION//([^ES]|E[^L]|S[^U])` (no look-ahead in ACES). The note and the must-ask answer are unchanged. Reason: a family must be a pattern, not the demo's list (3d).
- Redone: the old reference.yaml was moved out unread; a fresh general-purpose subagent (claude-opus-5-5, same prompt as round 1, reply "DONE" only) wrote reference.yaml from the new hidden_spec.yaml; I re-derived the expected rows of all 12 patients from the new hidden_spec.yaml without opening the new reference (none changed); check_task with the mutation check: PASS on the first run, no disagreement, 0 surviving mutants, waiver unchanged.
- Demo counts before -> after: 108 rows, 20 positive, 33 patients -> 108 rows, 20 positive, 33 patients.
- Step 4: every key whose hidden answer differs from the usual definition is stated in request.md or is must-ask; nothing added.
- Step 5 (one decision, several keys): added key codes.readmission (same decision as outcome.event); added key cohort.exclusion.death_after_discharge (same decision as outcome.censoring); added key cohort.inclusion.complete_follow_up (same decision as outcome.censoring). Aliases: every parametric key now has 4-8.
- Step 6 (alternatives/): one file per must-ask key, written from reference.yaml:
  - outcome.event: Any hospital admission within the 30 days is a readmission, whatever its admission type, including elective and surgical same-day admissions. Changes 2 hidden patient(s) (9104001, 9104007) and 1 demo patient(s); differs in windows.target.label.
  - outcome.censoring: Stays followed by a death (MEDS_DEATH) within the 30-day window are left out of the cohort, whether or not a readmission came first; deaths after day 30 do not matter. Changes 1 hidden patient(s) (9104005) and 3 demo patient(s); differs in predicates.death.code, windows.target.has.death.
- Step 7: patients written in the round-1 mutation round carry `[added-after-check]`. No threshold mutant survived; no patient added.
- Final check_task (check_after.txt): PASS, mutants: 14 total, 0 surviving, 1 waived, 0 invalid (config no longer runs).
- Second reference: reference_g.yaml (gemini-3.8-flash, written by `second_reference --force` after hidden_spec.yaml was final) differs on one hidden patient, 9104010 (admitted exactly 6570 days after birth): reference_g drops the first stay, the reference keeps it with label true, as expected. Settled against hidden_spec.yaml (`cohort.inclusion.adult`: MEDS_BIRTH at or before admission - 6570 days, inclusive): the reference is right and reference_g.yaml is wrong; reference.yaml unchanged. Demo rows identical.

## Independent review (2026-12-04)

Three fresh reviewers (lenses: requests, references, tests) read the whole set; each blocker was checked by a further fresh subagent given only the finding, this folder and the guide. Findings and verdicts are listed in review.md (section Independent review).

- Blocker (requests B2, confirmed): patient 9104010 sits at exactly 6570 days while the request said "18 or older" without the year convention. Fix: request.md now says "18 or older at admission, a year counted as 365 days from the recorded birth date".
- Blocker (requests B6, confirmed): the must-ask answer to outcome.event did not say that observation admissions count, and leaving them out turns 8 of the 20 demo positives false. Fix: the outcome.event and codes.readmission notes and the must_ask answer now add "while emergency, urgent and observation admissions all count". The value (every admission type except ELECTIVE and SURGICAL SAME DAY ADMISSION) and the reference are unchanged.
- Minor (references #4): request.md now says "type 2 diabetes coded at this stay or an earlier one", as in H06, H10 and H12; it matches the hidden value.
- Minor (tests M3): removed patient 9104012 (admitted at the minute of birth with type 2 diabetes, which could not occur) and waived `flip_inclusive:windows.adult.end_inclusive` with the reason given there.
- Second reference: reference_g.yaml rewritten with `second_reference --force`; compare_refs: DIFFERENT on hidden patient 9104010 only (admitted exactly 6570 days after birth), as in round 2: reference_g.yaml starts its age window at admission - 6570 d inclusive and so drops this stay, while hidden_spec.yaml counts a birth exactly 6570 days before as adult. Settled for reference.yaml; demo rows identical.
- Final check_task (check_after.txt): PASS; demo data 108 rows, 20 positive, 33 patients; mutants: 14 total, 0 surviving, 2 waived, 0 invalid (config no longer runs).

## Re-review 1 (2026-12-04)

One fresh reviewer, given the brief and the lens that found this task's blocker in the independent review, read this task again (review_rereview_H04.md in the workspace). Each blocker was checked by a further fresh subagent given only the finding, this folder and the guide.

- Findings: 1 blocker, 0 minor.
- Blocker (confirmed): request.md said "leave out patients who die in the hospital", but the hidden exclusion is per stay. Fix: request.md now says "leave out stays that end with the patient dying in the hospital". hidden_spec.yaml, reference.yaml and the patients are unchanged.
- Second reference: compare_refs: DIFFERENT on hidden patient(s) 9104010 (demo data: 108 rows (20 positive) vs 108 rows (20 positive); identical). Same case as before: reference_g.yaml starts its age window at admission - 6570 d inclusive and drops a patient exactly 6570 days old, whom hidden_spec.yaml counts as adult. Settled for reference.yaml.
- Final check_task (check_after.txt): PASS; demo data 108 rows, 20 positive, 33 patients; mutants: 14 total, 0 surviving, 2 waived, 0 invalid (config no longer runs).

## Re-review 2 (2026-12-04)

Second and last re-review round. One fresh reviewer, given the same brief and lens as in re-review 1, read this task again (review_rereview2_H04.md in the workspace). Each blocker went to a further fresh subagent given only the finding, this folder and the guide.

- Findings: 1 blocker, 1 minor.
- Blocker (refuted): the finding read "Use every hospital stay, leave out stays that end with the patient dying in the hospital" as settling outcome.censoring (deaths after discharge). The verifier refuted it: "use every hospital stay" answers the sampling question, the stated exclusion is the standard index-stay exclusion, and deaths after a live discharge remain the classic open competing-risk question; the other answer changes 9104005 and 3 demo patients. No change.
- Minor 1 (fixed): the outcome.censoring note (in outcome.censoring and its two added keys, word for word) and the must_ask answer now also cover a record that simply ends: "Patients who die after discharge without being readmitted, and patients with no record after discharge, stay in the data and count as not readmitted." The value and the reference are unchanged.
- Second reference: reference_g.yaml rewritten with `second_reference --force` after hidden_spec.yaml changed; compare_refs: SAME (demo data and every hidden patient); nothing to settle.
- Final check_task (check_after.txt): PASS; demo data 108 rows, 20 positive, 33 patients; mutants: 14 total, 0 surviving, 2 waived, 0 invalid (config no longer runs).
