# md_lab_thrombocytopenia (dev task 09)

- Split: dev (development only). Written on 2026-12-05 by a development-session subagent from the MEDS-DEV
  definition (group abnormal_lab, task 09).
- Source: MEDS-DEV `src/MEDS_DEV/tasks/abnormal_lab/cbc/thrombocytopenia/first_24h.yaml` (origin/main, commit
  7ea9503, 2026-12-04), with the MIMIC-IV predicates (`datasets/MIMIC-IV/predicates.yaml`) inlined.
  `reference.yaml` is that inlined config, unchanged; it gives the same rows as MEDS-DEV's own loader on the demo
  (checked by the development session).
- MEDS-DEV description: "This task predicts whether the patient will have low platelets values (thrombocytopenia)
  within the next 24 hours, given the first 24 hours of their admission to the hospital. To be included, 1) patients
  must have at least one measurement for platelets within the next 24 hours after their admission to the hospital,
  2) patients must not have shown low platelets values previously, and 3) their length of stay in the hospital must
  be at least 48 hours."
- Use: early warning, on day 2 of a hospital stay, of new thrombocytopenia (relevant to bleeding risk, heparin and
  procedures) from the first day's data (a MEDS-DEV benchmark task). The definition cites no literature
  (`links: []`).

## Decisions

- `request.md` states the prediction time, the outcome window (the following 24 h), the age limit (older than 18,
  counting a year as 365 days),
  the outcome as a low platelet count, that patients who already had a low count are left out (without saying how
  far back), the exclusion of stays without a platelet count in the outcome window, and the exclusion of stays in
  which the patient leaves the hospital or dies within 48 h of admission (48 h included).
- It leaves out two label-changing decisions (`must_ask.yaml`):
  - `codes.platelets.threshold`: below 150 K/uL, and 150 itself is normal. **Common default** (150 is the usual
    lower reference limit and the standard definition). The other answer is below 100, a cut-off many ICU studies
    use (35 demo patients change). Also answered under `outcome.event`.
  - `cohort.exclusion.prior_thrombocytopenia`: a low count at any time up to the prediction time excludes the
    patient, including on earlier admissions, even years before. **Differs from the common default**, which looks
    only at the current admission up to the prediction time (17 demo patients change). Chronic thrombocytopenia
    (for example in liver disease) makes this a real choice. Also answered under
    `cohort.inclusion.no_prior_thrombocytopenia`.
- Unstated decisions taken as the common default:
  - every hospital admission of any type is a sample, and every admission of a patient counts;
  - the input window is the whole record up to and including the prediction time, so a value exactly at the
    prediction time is input and not outcome; the outcome window includes its end (48 h);
  - a platelet count is the lab count (`LAB//RESULT//51265//K/uL`) or the count charted in the ICU
    (`ICU_CHART//227457//K/uL`); the demo has no other platelet-count code. Chart values without a unit
    (`ICU_CHART//227457//UNK`, one demo event) do not count; counting them changes no demo row;
  - "already had a low platelet count" means a measured count (not a diagnosis code), with the same codes and
    cut-off as the outcome;
  - ICU admissions and discharges do not matter; a new hospital admission within 48 h implies a discharge.
- Age: as in `md_lab_acidosis`. 9209017 (exactly 6570 days) is excluded under every reading of "older than 18";
  9209018 (6570 days and 8 hours) is included only when a year counts as 365 days, which the request states since
  the review, so it no longer carries `[convention]`.

## Defects in the reference

- None beyond the two description/config mismatches shared with the other tasks of this template: the description
  asks for a measurement "within the next 24 hours after their admission" while the config requires it in hours
  24-48, and "length of stay at least 48 hours" while a discharge at exactly 48 h also excludes the stay. The request
  and the hidden spec follow the config.

## Demo data (aggregate only)

- Reference: 95 rows, 7 positive, 66 patients. Lab platelet count 51265: 2827 events in 100 patients; ICU chart
  platelet count 227457: 852 events in 95.

## check_task

- First run (2026-12-05): PASS. The reference reproduced every expected row of the 20 hidden patients, so there was
  no disagreement to settle. 22 mutants, 0 surviving, 1 waived (`mutation_waivers.yaml`).
- `codes.platelets.threshold`: the other answer changes 9 hidden patients (9209001, 9209004, 9209005, 9209006,
  9209007, 9209009, 9209011, 9209015, 9209020) and 35 demo patients (only the two `value_max` values differ).
- `cohort.exclusion.prior_thrombocytopenia`: the other answer changes hidden patients 9209006 and 9209007 and 17
  demo patients. It drops the `has` constraint of `input` and adds a window `current_stay_baseline` (admission to
  admission + 24 h, both ends included) that carries it, so the input window and the prediction time stay as they
  are.
- No warnings. ACES prints "No valid rows found." for the mutant that drops every row; that is not a check_task
  warning.

## Authors

- Written by a development-session subagent from the MEDS-DEV definition: `request.md`, `hidden_spec.yaml`,
  `must_ask.yaml`, `alternatives/`, `timelines.yaml` (expected rows written from `hidden_spec.yaml` before the
  reference was run on them), `mutation_waivers.yaml` and these notes. `reference.yaml` is MEDS-DEV's config with
  the predicates inlined by the development session.
- No second reference: MEDS-DEV is the independent definition of the labels.
- Must-ask choices: the cut-off value and how far back an earlier low count reaches. The second overlaps with
  `meds_dev_hyponatremia`; it is kept because it is the decision this task really turns on.

## Review

Independent review (2026-12-05) by a development-session reviewer subagent that did not write the task. No change
touches what `reference.yaml` computes, the must-ask list, the alternatives, or any patient's events and expected rows.

Verified by running:
- The reference on the demo: 95 rows, 7 positive, 66 patients, the same as the inlined MEDS-DEV config.
- Every hidden patient's expected rows re-derived by hand from `hidden_spec.yaml` (all 20 agree); check_task PASS
  (22 mutants, 0 surviving, 1 waived); both alternatives change hidden patients that probe their decision.
- Code choices, as demo rows that differ from the reference: counting the unit-less chart value
  `ICU_CHART//227457//UNK` changes none (the author's claim holds); lab 51265 alone, without the ICU chart's platelet
  count, adds 2 rows and changes hidden patients 9209003 and 9209004. "A low platelet count" covers both codes, and a
  code search for "platelet" lists both, so this stays a common default.

Judgements:
1. Must-ask choices. The cut-off is genuinely contested (150 is the reference limit and the usual definition; 100
   is the common ICU cut-off, and SOFA's coagulation bands sit at 150, 100, 50 and 20); "default" is right. How far
   back an earlier low count reaches is genuinely contested (this definition looks at the whole record; definitions
   of new-onset or hospital-acquired thrombocytopenia usually look at the current admission's baseline), and the
   request leaves it open. "Non-default" is kept, as in `meds_dev_hyponatremia`, although the request's "everything
   recorded" makes the whole-record reading more likely than it would otherwise be; this label is the most
   arguable one in the group.
2. Description and config mismatches (hours 24-48; a discharge at exactly 48 h excludes): the request follows the
   config ("measured in those 24 hours", "48 hours included"). Correct as written.
3. The age convention: as in `md_lab_acidosis` (ACES has no year unit, so 6570 days against a leap-year-aware 6574-6575
   days decides 9209018). Fixed by stating "counting a year as 365 days" in the request; the `[convention]` tag on
   9209018 was removed (events and expected row unchanged).

Changes:
- `request.md`: "older than 18" became "older than 18, counting a year as 365 days".
- `hidden_spec.yaml`:
  - aliases rewritten after the routing test below: `cohort.exclusion.prior_thrombocytopenia` and
    `cohort.inclusion.no_prior_thrombocytopenia` (core words such as `low_platelet`, `normal_platelet`, `incident`),
    `codes.platelets.threshold` (`thrombocyte`, `thrombopenia`), and `cohort.inclusion.minimum_stay`, whose
    word-overlap alias `in_hospital_48h` sent the measurement question `cohort.inclusion.platelets_in_48h` to the stay
    rule;
  - `cohort.exclusion.prior_thrombocytopenia` value: also names ED and outpatient results outside any admission,
    which "at any time from the start of the record" already includes;
  - `outcome.censoring` note: "(48 hours included)" added, as in the request and `cohort.inclusion.minimum_stay`.
- `timelines.yaml`: 9209018's note (tag removed).
- `mutation_waivers.yaml`: the reason's claim that stays do not overlap was checked on the demo (none of the 275
  admissions starts before the previous stay's discharge) and the reason now says so.
- Tasks file: `changed_after_first_pass: request` (only the request wording changed).

Routing test (the simulated user's `spec.match_key`), with natural question keys written for each must-ask decision
and 44 neighbour keys for the other decisions (measurement, stay, age, sampling, other exclusions):
- `codes.platelets.threshold`: 30 of 31 names reach a key that carries its sentence (before: 26; `thrombocytes`,
  `thrombocyte_count` and `thrombopenia` reached nothing). Still unmatched: the British spelling
  `codes.thrombocytopaenia.threshold`;
- `cohort.exclusion.prior_thrombocytopenia`: 47 of 47 (before: 35; for example `cohort.exclusion.prior_low_platelet_count`,
  `cohort.exclusion.low_platelets_first_24h` and `cohort.inclusion.incident_thrombocytopenia` reached nothing);
- no name reaches another decision, and no neighbour name reaches either must-ask decision. A bare
  `thrombocytopenia` alias on the inclusion key was rejected because `cohort.inclusion.thrombocytopenia_outcome`
  would reach it.
- Script: `/private/tmp/claude-501/s/524972695661/scratchpad/devtasks/work/abnormal_lab_review/routing.py`.
