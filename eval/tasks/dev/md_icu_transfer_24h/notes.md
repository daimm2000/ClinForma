# md_icu_transfer_24h (dev task)

- Split: dev (development only). Written by a development-session subagent from the MEDS-DEV definition on
  2026-12-05; nothing in it was taken from the systems under test.
- Source: MEDS-DEV `src/MEDS_DEV/tasks/icu_transfer/next_24h/first_24h.yaml` (repo `third_party/MEDS-DEV`, branch
  `origin/main`, commit `7ea9503`, 2026-12-04). `reference.yaml` is that config with the MIMIC-IV predicates
  `hospital_admission`, `hospital_discharge` and `icu_admission` (`datasets/MIMIC-IV/predicates.yaml`) inlined, copied
  unchanged; on the demo it gives MEDS-DEV's own rows (145 rows, 10 positive, 52 patients).
- MEDS-DEV description: "First ICU admission in hours 24 to 48 of a hospital admission, predicted at hour 24.
  Admissions with an ICU admission in the first 24 hours, and admissions that end in the first 24 hours, are excluded.
  Source literature: Lee et al. (2026). Representation Before Training: A Practical Benchmark for Generative Medical
  Event Model Tokenization."
- What the task is for: Lee et al. probe representations of the first 24 hours of a hospital stay for "a diverse set of
  critical care outcomes" in hours 24-48; this one is escalation to intensive care of a patient who has not needed the
  ICU so far ("The first linked icu/icustays.intime occurs in (24,48]"), the early-warning question of whether a ward
  patient will need the ICU tomorrow.
- Realism: the task is the published MEDS-DEV task unchanged, and the request is how a clinician or researcher would ask
  for it. Both must-ask decisions are real points on which ICU-transfer definitions differ.

## Decisions

- The request states the prediction time (24 h after each admission), the input, the outcome window (the following
  24 hours), every admission as a sample, and the exclusion of admissions with an ICU admission, a discharge or a death
  within the first 24 hours. It leaves out two label-changing decisions:
  - `outcome.censoring`, what happens to an admission that ends, by discharge or death, between hour 24 and hour 48
    without an ICU admission. Hidden answer: kept and labelled negative, consistent with Lee et al., who treat an
    absent intervention in the follow-up window as negative and do not leave out admissions that end in hours 24-48.
    This is the common default; the other answer
    (leave such admissions out) changes 2 hidden patients and 15 demo patients (145 -> 123 rows). Also answered under
    `cohort.exclusion.left_before_48h` and `cohort.inclusion.in_hospital_at_48h`.
  - `codes.icu`, which units count as an ICU. Hidden answer: every unit recorded as an ICU stay, the neuro step-down and
    neuro intermediate units included (the common default: MIMIC-IV records them as ICU stays). The other answer
    changes 2 hidden patients and 2 demo patients (the demo's two step-down/intermediate stays both start in the first
    24 hours, so they only move admissions into or out of the cohort). Also answered under `outcome.event`.
  - Neither hidden answer differs from the common default in this task; the group's other tasks carry the non-default
    answers (3 of the group's 7 must-ask decisions).
- Unstated decisions taken as the common default: every admission type is an admission; no gap; an ICU admission at the
  admission minute or exactly at hour 24 counts as within the first 24 hours (excluded), one exactly at hour 48 counts
  as an outcome (`outcome.boundary`); a death recorded within the first 24 hours excludes the admission even when its
  'died' discharge is recorded later (patient 9203011); ICU stays on earlier admissions do not matter; the outcome
  window is a fixed 24 hours, so an ICU admission there counts even on a new hospital admission after a discharge in
  that window (literal reading; rare, no patient tests it).

## Reference defects and conventions (kept as written, reported)

- Admissions whose ICU stay starts before the hospital admission is recorded are kept and labelled negative, although
  the patient is in the ICU at the prediction time: the first-24-hour window starts at the admission time, so the ICU
  admission event, 35-42 minutes earlier, is not in it. Two demo admissions are affected (their ICU stays end at hours
  27.3 and 27.5). Lee et al. use the ICU stays linked to the admission, which would catch them. Patient 9203017 shows
  the reference's behaviour and is marked `[convention]`.
- An admission that starts at the very minute the previous stay is discharged (an internal psychiatric transfer, one
  demo patient) is left out: the first-24-hour window includes the admission minute, so the previous stay's discharge
  counts as a discharge within the first 24 hours. The in-hospital mortality task in this group (`md_mort_hosp_48h`)
  starts its window just after the admission minute and keeps such admissions. Patient 9203018 shows it and is marked
  `[convention]`.

## check_task

- First run (2026-12-05): PASS with no warning; the reference reproduced every expected row, including those of the two
  `[convention]` patients, so there were no disagreements to settle. The expected rows were written from
  `hidden_spec.yaml` and the definition before the reference was run on the hidden patients.
- Mutants: 14, none surviving; two equivalent mutants are waived in `mutation_waivers.yaml` (no demo row changes).
  Demo ICU admission times carry seconds (7 ICU stays start 24-58 s after the hospital admission, none at the same
  second); patient 9203004 has its ICU admission at the admission minute itself, which catches the flip of
  `in_stay.start_inclusive`. On the demo that flip changes one patient: the same-minute transfer that 9203018 mirrors.
- No second reference: the MEDS-DEV definition is the independent definition the hidden spec and the patients were
  checked against.

## Review

Independent review by a development-session subagent on 2026-12-05 (`BRIEF_REVIEW.md`). `reference.yaml`,
`request.md`, `must_ask.yaml`, `alternatives/`, `timelines.yaml` and `mutation_waivers.yaml` are unchanged; only
`hidden_spec.yaml` and this section changed.

- Reference and demo: `reference.yaml` computes exactly the inlined MEDS-DEV config; re-run on the demo it gives
  145 rows, 10 positive, 52 patients. The demo facts in the notes check out. Two ICU stays start 0.59 and 0.70 hours
  before their hospital admission. Seven start 24 to 58 seconds after it. One admission starts at the minute of a
  discharge. The neuro step-down and neuro intermediate stays start at hours 19.8 and 18.3. No demo admission has a
  discharge in hours 24-48 followed by an ICU admission in the same window, so the fixed 24-hour outcome window
  (not cut at discharge) changes no demo row.
- Faithfulness: every label-changing behaviour is either stated in the request, given by a must-ask note, or the
  common default.
  - Stated in the request: prediction at hour 24; the input; leaving out admissions with an ICU admission, a
    discharge or a death in the first 24 hours, both ends included; the outcome window, hours 24-48.
  - Given by a must-ask note: admissions that end in hours 24-48 without ICU are kept and negative; every
    `ICU_ADMISSION` unit counts.
  - Common default: an ICU admission exactly at hour 48 counts; every admission type; no gap.
  - Two `[convention]` patients follow the literal request but not every careful reading. 9203017 (2 demo
    admissions) is an ICU stay that starts before the hospital admission: it is kept, because its ICU admission is
    not "within the first 24 hours". 9203018 (1 demo admission) is a same-minute transfer: it is dropped, because a
    discharge falls in the first 24 hours, both ends included.
  - On 9203018 this task and `md_mort_hosp_48h` disagree, because the two MEDS-DEV configs set `in_stay`'s
    `start_inclusive` differently. Flipping it here changes one demo row (145 -> 146). A system that writes one
    first-24-hour window, which must include the admission minute for 9203004's direct ICU admission, reproduces
    the reference. A system that checks discharges from just after the admission minute, to skip the earlier stay's
    discharge, loses that demo row and 9203018. This cannot be made fairer without changing the reference or
    putting data quirks in the request, so it is left as marked.
- Sources: Lee et al. (2026) define the outcome in their task table as "The first linked icu/icustays.intime occurs
  in (24,48]". Their Appendix A excludes admissions that already met the endpoint in the first 24 hours and treats
  the absence of a qualifying intervention during follow-up as negative; no rule there leaves out admissions that end
  in hours 24-48. Their Appendix D takes admissions of at least 24 hours and keeps all of a patient's admissions in
  one partition. They do not name the units: an ICU stay is a linked icustays record, and in MIMIC-IV those include
  the neuro step-down and neuro intermediate units (both are `ICU_ADMISSION` codes in the demo). Ward-deterioration
  definitions differ on both points: death is often part of a composite outcome rather than a negative, and
  step-down or intermediate care is counted by some definitions and not by others. Both decisions are therefore
  contested, and both default marks are right.
- Routing (finding, fixed). I tested natural question keys against `spec.match_key` as the simulated user does: 64
  names for the censoring decision, 44 for `codes.icu`, 28 for the stated early-ICU exclusion, 45 for the stated
  first-24-hour exclusion, and 18 unrelated names. Each set uses spelled-out and abbreviated forms and the
  24h/24_hours/hour_24 and 48h/48_hours/hour_48 spellings.
  - The censoring decision is must-ask. The bare alias `icu` on `cohort.exclusion.early_icu_admission` sent
    `cohort.exclusion.discharged_before_icu`, `died_before_icu`, `discharge_without_icu` and `death_without_icu`
    there. Those questions got the early-ICU sentence, a wrong answer, and would not have counted as asked.
    `early_discharge_24_48h` reached the first-24-hour exclusion.
  - Stated-exclusion names (`discharged_within_24h`, `died_within_24h`, `death_within_24h`, `discharge_within_24h`,
    `discharged_before_prediction`, `died_before_prediction`) reached the early-ICU key and got its sentence,
    through its aliases `icu_within_24h` and `icu_before_prediction`, alone or in a tie that file order broke.
  - `codes.admission` and `codes.stay` reached `codes.icu` through its aliases `icu_admission` and `icu_stay`.
  - The step-down and intermediate names (`codes.stepdown`, `codes.neuro_stepdown`, `codes.intermediate_care`) and
    `codes.ccu` reached none, although they are the natural way to ask this must-ask question.
  - Fix, aliases: the censoring keys got 48h, 48_hour, hour_48, before_icu, without_icu, ward_death,
    outcome_window, follow_up, competing and censor. The first-24-hour keys got 24h, 24_hour, hour_24, first_day
    and before_prediction. `codes.icu` got stepdown, step_down, intermediate, ccu, unit_type and level_of_care, and
    lost icu_admission, icu_stay, icu_codes, icu_units and icu_unit, which the key name `icu` already covers.
  - Fix, order: the fields were reordered so that the censoring keys come before the early-ICU key, and the
    early-ICU key before the first-24-hour keys. `match_key` gives a tie to the key written first. Keep this order
    when editing.
  - Values and notes are unchanged. After the fix, no name reaches a wrong decision. Censoring gets 60 of 64 names
    right (none: `discharged_after_prediction`, `died_after_prediction`, `discharged_before_outcome`,
    `died_within_2_days`), and `codes.icu` 41 of 44 (none: `codes.hdu`, `codes.imcu`, `codes.escalation`). The
    censoring exclusion key carries 10 aliases, above the guide's four to eight, because the test needed them.
- check_task (all four group folders with `tasks_deaths_and_icu.yaml`): PASS, no warning. The tasks file is
  unchanged (`outcome.censoring` and `codes.icu` both default). With this task the group has 3 non-default must-ask
  answers of 7, a little under half. The reference fixes no other contested choice that a requester could be asked
  about, so I left it.
