# md_lab_acidosis (dev task 07)

- Split: dev (development only). Written on 2026-12-05 by a development-session subagent from the MEDS-DEV
  definition (group abnormal_lab, task 07). Fully specified twin: `md_lab_acidosis_full`.
- Source: MEDS-DEV `src/MEDS_DEV/tasks/abnormal_lab/blood_chemistry/metabolic_acidosis/first_24h.yaml`
  (origin/main, commit 7ea9503, 2026-12-04), with the MIMIC-IV predicates (`datasets/MIMIC-IV/predicates.yaml`)
  inlined. `reference.yaml` is that inlined config, unchanged; it gives the same rows as MEDS-DEV's own loader on the
  demo (checked by the development session).
- MEDS-DEV description: "This task predicts whether the patient will have low bicarbonate values (metabolic
  acidosis) within the next 24 hours, given the first 24 hours of their admission to the hospital. To be included,
  1) patients must have at least one measurement for bicarbonate within the next 24 hours after their admission to
  the hospital, 2) patients must not have shown low bicarbonate values previously, and 3) their length of stay in
  the hospital must be at least 48 hours."
- Use: early warning, on day 2 of a hospital stay, of new metabolic acidosis from the first day's data (a MEDS-DEV
  benchmark task). The definition cites no literature (`links: []`).

## Decisions

- `request.md` states the prediction time (24 h after admission, all earlier data), the outcome window (the
  following 24 h), the age limit (older than 18, counting a year as 365 days), the outcome as a low serum bicarbonate, the exclusion of any
  earlier low bicarbonate including earlier admissions, and the exclusion of stays without a bicarbonate in the
  outcome window.
- It leaves out two label-changing decisions (`must_ask.yaml`):
  - `codes.bicarbonate.threshold`: below 22 mEq/L, and 22 itself is normal. **Common default** (22 mEq/L is the
    usual lower reference limit, and the usual "below 22" definition of acidosis by bicarbonate). The other answer
    counts 22 itself as low; bicarbonate is reported in whole numbers, so this changes 17 demo patients. Also
    answered under `outcome.event`.
  - `cohort.inclusion.minimum_stay`: leave out the stay if, within 48 h of admission (48 h included), the patient
    leaves the hospital, leaves the ICU, or dies. **Differs from the common default**: leaving the ICU is this
    reference's own distinctive exclusion. The other answer keeps every stay in which the patient is still in the
    hospital and alive at the prediction time, with ICU moves ignored (18 demo patients change). Also answered under
    `timing.gap`, `outcome.censoring` and `cohort.exclusion.early_discharge`.
- Unstated decisions taken as the common default:
  - every hospital admission of any type is a sample (also observation and same-day surgery admissions), and every
    admission of a patient counts, not only the first;
  - the input window is the whole record up to and including the prediction time, so a value exactly at the
    prediction time is input (it can exclude the patient) and not outcome;
  - the outcome window includes its end, 48 h after admission;
  - "serum bicarbonate" covers the lab's serum bicarbonate (`LAB//RESULT//50882//mEq/L`) and the ICU chart's
    "HCO3 (serum)" (`ICU_CHART//227443//mEq/L`, a charted copy of the same test), and not blood-gas values
    (50803, 50804) or urine (51076). Chart values without a unit (`ICU_CHART//227443//UNK`, one demo event) do
    not count; counting them changes no demo row;
  - the same codes and cut-off define the earlier low values that exclude a patient, and the same codes satisfy the
    measurement requirement (a blood-gas value alone in the outcome window leaves the stay out, patient 9207025);
  - a new hospital admission within 48 h implies a discharge, so it needs no statement of its own.
- Age. The window excludes a birth in [admission - 6570 days, admission], both ends included (18 x 365 days). The
  request says "older than 18 (counting a year as 365 days)" (the year length was added in review; see Review).
  Patient 9207021 (born exactly 6570 days before admission) is excluded under every reading of "older than 18".
  Patient 9207022 (6570 days and 8 hours, five days before the 18th calendar birthday) is included only when a year
  counts as 365 days, which the request now states, so its note no longer starts with `[convention]`. MEDS-DEV's own
  comment on the window ("do not allow to include children (age <= 18)") matches this reading.

## Defects in the reference (kept as instructed, reported)

- `discharge_or_death` is `or(icu_discharge, death, hospital_discharge)` in this task only (the leukocytosis,
  thrombocytopenia and hyponatremia tasks use `or(death, hospital_discharge)`), while the window's own comment says
  "do not allow hospital discharge to happen within the input + target window" and the description says "length of
  stay in the hospital must be at least 48 hours". A patient moved from the ICU to a ward within 48 h of admission
  is therefore excluded although the hospital stay goes on. It looks copied from an ICU-based task. On the demo it
  removes 15 rows (83 without the clause, 68 with it; 5 positives either way). Kept, made a must-ask decision, and
  probed by 9207018 (ICU discharge at 30 h), 9207019 (exactly 48 h) and 9207020 (ICU admission at 30 h, kept).
- The description asks for a measurement "within the next 24 hours after their admission"; the config requires it
  in hours 24-48 (the outcome window). The hidden spec and the request follow the config.
- "Length of stay at least 48 hours": the config also excludes a discharge at exactly 48 h (window end included),
  so the stay must last more than 48 h. The must-ask answer says "48 hours included".
- `icu_admission` is defined but unused.

## Demo data (aggregate only)

- Reference: 68 rows, 5 positive, 44 patients.
- Codes: serum bicarbonate 50882, 2863 events in 100 patients; ICU chart HCO3 (serum) 227443, 942 events in 98;
  blood-gas calculated total CO2 50804, 889 events in 77; blood-gas bicarbonate 50803, 13 events in 10.

## check_task

- First run (2026-12-05): PASS. The reference reproduced every expected row of the 24 hidden patients, so there was
  no disagreement to settle. 22 mutants, 0 surviving, 1 waived (`mutation_waivers.yaml`).
- `codes.bicarbonate.threshold`: the other answer changes hidden patients 9207002, 9207003, 9207005 and 17 demo
  patients; it differs from the reference only in the two `value_max_inclusive` flags.
- `cohort.inclusion.minimum_stay`: the other answer changes hidden patients 9207014, 9207015, 9207017, 9207018,
  9207019 and 18 demo patients; it differs only in `predicates.discharge_or_death.expr` and
  `windows.no_discharge.end`.
- After the first run, patient 9207025 was added (`[added-after-check]`): the only bicarbonate in its outcome window
  is a blood-gas value, so the stay has no serum bicarbonate measured and is left out. Its expected rows were written
  from `hidden_spec.yaml`; the second run reproduced them (PASS, same mutant and alternative results). Nothing else
  changed.
- No warnings. ACES prints "No valid rows found." for the mutant that drops every row; that is not a check_task
  warning.

## Authors

- Written by a development-session subagent from the MEDS-DEV definition: `request.md`, `hidden_spec.yaml`,
  `must_ask.yaml`, `alternatives/`, `timelines.yaml` (expected rows written from `hidden_spec.yaml` before the
  reference was run on them), `mutation_waivers.yaml` and these notes. `reference.yaml` is MEDS-DEV's config with
  the predicates inlined by the development session.
- No second reference: MEDS-DEV is the independent definition of the labels.
- Must-ask choices in this group, chosen for realism first and for variety against `meds_dev_hyponatremia`: this
  task uses the cut-off's inclusivity and the stay rule, neither of which the hyponatremia task asks about.

## Review

Independent review (2026-12-05) by a development-session reviewer subagent that did not write the task. No change
touches what `reference.yaml` computes, the must-ask list, the alternatives, or any patient's events and expected rows.

Verified by running:
- The reference on the demo: 68 rows, 5 positive, 44 patients, the same as the inlined MEDS-DEV config.
- Every hidden patient's expected rows re-derived by hand from `hidden_spec.yaml` (all 25 agree); check_task PASS
  (22 mutants, 0 surviving, 1 waived); both alternatives change hidden patients that probe their decision.
- Code choices, as demo rows that differ from the reference: counting the unit-less chart value
  `ICU_CHART//227443//UNK` changes none (the author's claim holds); lab 50882 alone, without the ICU chart's "HCO3
  (serum)", changes 1 (a positive); also counting blood-gas values (50803, 50804, chart TCO2 225698 and 223679)
  changes 5; dropping the ICU-discharge clause adds 15.

Judgements on what the author reported:
1. ICU discharge in the stay rule. MEDS-DEV's history confirms the author's suspicion: the task was ICU-triggered
   ("do not allow icu discharge to happen within the input + target window") until commit c99c94a (2024-10-30) made
   it a hospital-admission task; the thrombocytopenia file converted in the same commit got
   `or(death, hospital_discharge)`, this one kept `icu_discharge`, and only the comment was changed to "hospital
   discharge". Kept anyway as the non-default must-ask answer, because (a) the rule the user states, "leave out the
   stay if, within 48 hours of admission, the patient leaves the hospital, leaves the ICU, or dies", is one plain
   sentence a requester can hold for a coherent reason (observation must not step down during the 48 hours: entering
   the ICU is fine, leaving it or the hospital is not); (b) the decision it answers, what happens to a stay that ends
   or steps down before the outcome window closes, is one on which published definitions differ (this definition
   counts the ICU discharge, its sibling thrombocytopenia and hyponatremia definitions do not, and the common
   default only needs the patient in hospital at the prediction time); (c) a system that asks gets an exact,
   implementable answer, and the request neither states nor hints at it. This is a judgement call: if the dev set
   should only hold rules a typical requester gives, the fallback is to state the rule in the request, as the twin
   does, and ask about another decision, rather than drop the task.
2. Description and config mismatches (the measurement must fall in hours 24-48; a discharge at exactly 48 h also
   excludes): the request ("no bicarbonate measured in those 24 hours", the following 24 hours) and the must-ask
   answer ("48 hours included") follow the config. Correct as written.
3. The age convention. ACES has no year unit (`18y` does not parse), so a careful system has to choose 6570 days
   (365-day years) or a leap-year-aware 6574-6575 days, and 9207022's row depends on that choice, which the request
   did not state, no must-ask decision covered, and is not a clear common default. Fixed by stating it in the
   request, in the wording the authoring brief suggests; the `[convention]` tag on 9207022 was removed because the
   convention is now stated (its events and expected row are unchanged).
4. 9207025 (`[added-after-check]`): its expected row (excluded) follows from `codes.bicarbonate` and
   `cohort.inclusion.bicarbonate_measured`; the tag is right.

Changes:
- `request.md`: "older than 18" became "older than 18 (counting a year as 365 days)"; same in the twin.
- `hidden_spec.yaml` (copied to the twin):
  - two keys added for the stay decision, carrying its sentence word for word (guide §2, "One decision, several
    keys"): `cohort.exclusion.early_icu_discharge` (the key table's own example name, for the ICU part) and
    `cohort.exclusion.early_death` (for the death part; its aliases also catch `in_hospital_death`). check_task now
    lists five other keys that carry the sentence;
  - aliases rewritten after the routing test below: `cohort.inclusion.minimum_stay` and
    `cohort.exclusion.early_discharge` use core words (`discharge`, `los`, `censor`, `in_hospital`, ...) instead of
    long phrases, and `codes.bicarbonate.threshold` and `codes.bicarbonate` add `co2` and `carbon_dioxide` (chemistry
    panels often report bicarbonate as total CO2);
  - `codes.bicarbonate` value: the ICU chart's calculated TCO2 (225698 arterial, 223679 venous) added to the
    blood-gas codes that do not count, so the value names every bicarbonate-like code of the demo.
- `timelines.yaml`: 9207022's note (tag removed, see 3); copied to the twin.
- `mutation_waivers.yaml`: the reason's claim that stays do not overlap was checked on the demo (none of the 275
  admissions starts before the previous stay's discharge) and the reason now says so; copied to the twin.
- Tasks file: `changed_after_first_pass: request` (only the request wording changed); `md_lab_leukocytosis` removed
  (dropped by the orchestrator).

Routing test (the simulated user's `spec.match_key`), with natural question keys written for each must-ask decision
(spelled-out and abbreviated forms, `48h` and `48_hours`, the key table's examples) and 48 neighbour keys for the
other decisions (age, measurement, earlier low values, ICU admission, sampling, other exclusions):
- `codes.bicarbonate.threshold`: 35 of 35 names reach a key that carries its sentence (before: 29; the CO2 names
  reached nothing);
- the stay decision: 59 of 63 (before: 34; 29 reached nothing, among them `cohort.exclusion.discharge_or_death`,
  `cohort.exclusion.left_icu` and `cohort.exclusion.death_within_48_hours`). Still unmatched, so answered "No
  preference": `cohort.inclusion.complete_follow_up`, `cohort.inclusion.full_outcome_window`,
  `cohort.inclusion.observed_48h`, `cohort.exclusion.new_admission_within_48h`;
- no name reaches another decision, and no neighbour name reaches either must-ask decision. A bare `icu` alias was
  rejected because it sent `cohort.exclusion.icu_admission` to the stay rule.
- Script: `/private/tmp/claude-501/s/524972695661/scratchpad/devtasks/work/abnormal_lab_review/routing.py`.

Residual risk (no change): "serum bicarbonate" covers the ICU chart's "HCO3 (serum)" (`ICU_CHART//227443//mEq/L`),
but a code search for "bicarbonate" does not list it (its description says HCO3). A system that uses lab 50882 alone
misses 1 demo row and patients 9207004, 9207005 and 9207020. The request's wording settles it, and
`codes.bicarbonate` answers it when asked.
