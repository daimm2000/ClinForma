# md_mort_hosp_48h (dev task)

- Split: dev (development only). Written by a development-session subagent from the MEDS-DEV definition on
  2026-12-05; nothing in it was taken from the systems under test.
- Source: MEDS-DEV `src/MEDS_DEV/tasks/mortality/in_hospital/first_48h.yaml` (repo `third_party/MEDS-DEV`, branch
  `origin/main`, commit `7ea9503`, 2026-12-04). `reference.yaml` is that config with the MIMIC-IV predicates
  `hospital_admission` and `hospital_discharge` (`datasets/MIMIC-IV/predicates.yaml`) inlined, copied unchanged; on the
  demo it gives MEDS-DEV's own rows (220 rows, 9 positive, 99 patients).
- MEDS-DEV description: "In-hospital mortality, predicted 48 hours after hospital admission from all data up to then.
  The label is death before the hospital discharge that ends this admission. Admissions that end, by discharge or
  death, within the first 48 hours are excluded. Source literature: Jeanselme et al. (2025). FoMoH: A clinically
  meaningful foundation model evaluation for structured electronic health records."
- What the task is for: FoMoH uses it as one of its clinically meaningful evaluation tasks for EHR foundation models,
  an estimate of the risk of dying in hospital made after the first two days of a stay. The labeler MEDS-DEV links
  (femr `generate_labels.py`) predicts at admission + 48 h, skips visits that end or patients who die by then, and
  takes death from the MEDS death code only.
- Realism: the task is the published MEDS-DEV task unchanged; the request is what a researcher would type to get it.
  Both must-ask decisions are ones on which published in-hospital mortality definitions differ (below).

## Decisions

- The request states the prediction time (48 h after admission), the input (everything up to then) and the exclusion of
  admissions that end, by discharge or death, within the first 48 hours. It leaves out two label-changing decisions:
  - `outcome.event`, which records count as an in-hospital death. Hidden answer: only the death record, and only when it
    is timed no later than the discharge that ends the stay; the discharge disposition is not used. **Differs from the
    common default**, which also counts a discharge recorded as 'died' (Lee et al. 2026, the source of the ICU task in
    this group, defines hospital mortality as "A MEDS_DEATH event or discharge disposition indicating death"; FoMoH's
    labeler uses the death code only). Also answered under `codes.death`. The other answer changes 1 hidden patient
    (9201003) and 4 demo patients (9 -> 13 positives).
  - `cohort.sampling`, every admission or only the first. Hidden answer: every admission (the common default for this
    benchmark task; many clinical cohorts keep only the first admission). The other answer changes 2 hidden patients
    and 46 demo patients (220 -> 87 rows).
- Unstated decisions taken as the common default: every admission type is an admission (observation and same-day
  surgical admissions included); the input includes earlier stays; no gap; a death recorded at the same minute as the
  discharge counts (`outcome.boundary`; 11 of the 15 demo in-hospital deaths are recorded that way); a discharge exactly
  at 48 h counts as ending within the first 48 hours; the discharge of a previous stay at the admission's own minute
  (a same-minute transfer, one demo patient) does not end the new admission (patient 9201009); a stay with no discharge
  or death after 48 h would be left out (`outcome.censoring`; it cannot occur in MIMIC-IV, so no patient tests it).

## Reference defects (kept as written, reported)

- In-hospital deaths whose death record comes after the discharge are labelled negative. In 4 of the 15 demo
  in-hospital deaths the 'died' discharge is at 00:00 (00:01 once) and the death record (admissions.deathtime) 21-23 h
  later; all 4 are in this cohort, so 4 of the 13 in-hospital deaths among the 220 demo samples are labelled negative.
  The hidden spec states this rule and patient 9201003 tests it.
- A death recorded date-only (00:00, from `patients.dod`) on the day of a later live discharge counts as an
  in-hospital death, because it is timed before the discharge. No demo patient has one (the earliest out-of-hospital
  death in the demo is 2.1 days after discharge), but it can happen with same-day deaths after a hospice discharge in
  the full data; patient 9201010 shows it.
- Not a defect, a difference from the linked code: femr labels `death_time < admission_end` (strict); MEDS-DEV's
  target window is end-inclusive, which is what MIMIC-IV needs, since most in-hospital deaths are recorded at the
  discharge minute.

## check_task

- First run (2026-12-05): PASS with no warning; the reference reproduced every expected row, so there were no
  disagreements to settle. The expected rows were written from `hidden_spec.yaml` and the definition before the
  reference was run on the hidden patients.
- Mutants: 11, none surviving; two equivalent mutants are waived in `mutation_waivers.yaml` (no demo row changes).
  Patient 9201007 (death recorded at 47 h, 'died' discharge 90 minutes later) is the one that catches dropping the
  `death` constraint of `in_stay`; death and discharge times can differ in MIMIC-IV, and in the demo they differ by
  hours in 4 of 15 cases.
- No second reference: the MEDS-DEV definition is the independent definition the hidden spec and the patients were
  checked against.

## Review

Independent review by a development-session subagent on 2026-12-05 (`BRIEF_REVIEW.md`). `reference.yaml`,
`request.md`, `must_ask.yaml`, `alternatives/`, `timelines.yaml` and `mutation_waivers.yaml` are unchanged; only
`hidden_spec.yaml` and this section changed.

- Reference and demo: `reference.yaml` computes exactly the inlined MEDS-DEV config; re-run on the demo it gives
  220 rows, 9 positive, 99 patients.
- Faithfulness: every label-changing behaviour is stated in the request (prediction at admission + 48 h, the input,
  leaving out stays that end by discharge or death within 48 h, which includes exactly 48 h), given by a must-ask
  note (death by recorded death time, every admission), or the common default (end-inclusive window, so a death at
  the discharge minute counts; every admission type; no gap; the `->` window, which cannot leave a MIMIC-IV stay
  open). Patient 9201009 needs no `[convention]` mark: the earlier stay's discharge at the admission minute does not
  "end" this admission, so the request's own words keep it. Flipping `in_stay.start_inclusive` changes that one demo
  row (220 -> 219 rows); `md_icu_transfer_24h` drops the same demo admission, see its notes.
- Sources: the femr labeler that MEDS-DEV links takes death from the MEDS death code only, labels every admission,
  and skips stays that end, or patients who die, by admission + 48 h. Lee et al. (2026), the source of this group's
  ICU task, define hospital mortality as "a MEDS_DEATH event or discharge disposition indicating death". So published
  definitions differ on `outcome.event`, and its non-default mark is right. On `cohort.sampling`, femr and MEDS-DEV
  use every admission, and many clinical cohorts keep only each patient's first one. Its default mark is right.
- Routing (finding, fixed). I tested natural question keys against `spec.match_key` with the hidden spec's aliases,
  as the simulated user does: 46 names for `outcome.event`, 34 for `cohort.sampling`, 50 for the stated 48-hour
  exclusion, and 35 unrelated names that must reach none.
  - `cohort.sampling` was reachable only under its fixed key: 31 of 32 inclusion- or exclusion-worded names got
    "No preference", for example `cohort.inclusion.first_admission(_only)`, `cohort.inclusion.one_per_patient`,
    `cohort.exclusion.readmission(s)` and `cohort.exclusion.repeat_admissions`. I added
    `cohort.inclusion.first_admission` and `cohort.exclusion.readmission`, which carry its sentence (guide §2, One
    decision, several keys).
  - `codes.death`: `codes.deceased`, `codes.expired`, `codes.hospital_expire_flag` and `codes.outcome` reached
    none. I replaced the aliases that the key name already covers (every name that contains "death" matches it)
    with deceased, expire, outcome and target.
  - The stated 48-hour exclusion: inclusion-worded names (`minimum_stay`, `alive_at_48h`, `in_hospital_at_48h`)
    and "48_hours" or "hour_48" spellings reached none. I added `cohort.inclusion.in_hospital_at_48h` with the
    exclusion's sentence, and the aliases 48h, 48_hour, hour_48 and 2_day.
  - After the fix, no name reaches a wrong decision. `outcome.event` gets 44 of 46 names right (none:
    `codes.fatality`, `codes.label`), and `cohort.sampling` gets 32 of 34 (none: `cohort.inclusion.unique_patients`,
    `cohort.exclusion.duplicate_patients`). The two sampling keys carry 10 aliases each, above the guide's four to
    eight, because the test needed them.
- check_task (all four group folders with `tasks_deaths_and_icu.yaml`): PASS, no warning. Its output contains one
  line, "All labels in the extracted cohort are the same: '0'". It is ACES's own log line, not a check_task warning,
  and it comes from the killed mutant `flip_inclusive:windows.target.end_inclusive` on the demo. The target window
  ends at the first discharge or death, so with an exclusive end no death can fall inside it, and that mutant
  labels all 220 rows false.
- The tasks file is unchanged: `outcome.event` non-default, `cohort.sampling` default. Added keys and aliases do
  not count as a change.
