# md_pdmort_32d (dev task)

- Split: dev (development only). Written by a development-session subagent from the MEDS-DEV definition on
  2026-12-05; nothing in it was taken from the systems under test. Its fully specified twin is `md_pdmort_32d_full`.
- Source: MEDS-DEV `src/MEDS_DEV/tasks/mortality/post_discharge/32d.yaml` (repo `third_party/MEDS-DEV`, branch
  `origin/main`, commit `7ea9503`, 2026-12-04). `reference.yaml` is that config with the MIMIC-IV predicate
  `hospital_discharge` (`datasets/MIMIC-IV/predicates.yaml`) inlined, copied unchanged; on the demo it gives MEDS-DEV's
  own rows (264 rows, 13 positive, 97 patients).
- MEDS-DEV description: "Death within 32 days of a hospital discharge, predicted at discharge. Discharges at which the
  patient is already dead are excluded. A record that ends before the 32 days are over is labelled negative. Source
  literature: Fallahpour et al. (2025). EHRMamba: Towards Generalizable and Scalable Foundation Models for Electronic
  Health Records."
- What the task is for: EHRMamba evaluates foundation models on predicting whether a patient will "pass away within one
  month after hospital discharge"; its appendix and the linked Odyssey code (`label_mortality_1month`,
  `death_after_end <= 32`) make one month 32 days. Post-discharge mortality is used to flag patients who need closer
  follow-up or end-of-life planning at discharge. (EHRMamba labels one visit per patient; MEDS-DEV, and this task,
  predict at every discharge, which the request states.)
- Realism: the task is the published MEDS-DEV task unchanged, and the request is how a researcher would ask for it
  ("one month", as in the source paper). The three must-ask decisions are the ones the source and common practice
  actually differ on.

## Decisions

- The request states the prediction time (each discharge), every discharge as a sample, and the input. It leaves out
  three label-changing decisions:
  - `outcome.window`, how long "one month" is. Hidden answer: 32 days (end inclusive). **Differs from the common
    default** (30 days). Also answered under `outcome.boundary`, since a question about whether the last day counts
    settles it. The other answer (30 days) changes 3 hidden patients and 0 demo patients: no demo death falls on days
    31-32 after a discharge (33 days would add 1 positive).
  - `cohort.exclusion.dead_at_discharge`, how "already dead at discharge" is decided. Hidden answer: by the recorded
    time of death only, not by the discharge disposition. **Differs from the common default**, which leaves out every
    discharge recorded as 'died' (in-hospital deaths). Also answered under `cohort.trigger`,
    `cohort.inclusion.alive_at_discharge` and `codes.death`. The other answer changes 1 hidden patient (9202007) and 4
    demo patients (264 -> 260 rows, 13 -> 9 positives).
  - `cohort.exclusion.hospice_discharge`, whether discharges to hospice stay in. Hidden answer: they stay in (the common
    default when nothing is said; many clinical post-discharge mortality cohorts leave them out because the death is
    expected). Also answered under `cohort.trigger` and `cohort.inclusion.hospice_discharge`. The other answer changes
    1 hidden patient and 5 demo patients (3 of them positive).
- Unstated decisions taken as the common default: every other discharge location stays in (against advice, care
  facilities, transfer to another hospital, unknown); any recorded death counts, also an in-hospital death on a
  readmission (9202005); a death exactly 32 days after the discharge, to the minute, counts (`outcome.boundary`);
  no death record means alive, even when the record ends earlier (`outcome.censoring`; MIMIC-IV's death records cover
  deaths up to one year after the last discharge, from state records).
- Deaths outside the hospital are date-only (00:00 of the date of death, from `patients.dod`), so for a discharge after
  00:00 the 32-day window counts deaths dated up to 32 days after the discharge date (9202002 positive, 9202003
  negative). The hidden-spec value says so; the user's sentence ("up to 32 days after the discharge") gives the same
  rows.

## Reference defects (kept as written, reported)

- In-hospital deaths whose death record comes after the discharge are kept and labelled positive, as if they were
  deaths after discharge. In 4 of the 15 demo in-hospital deaths the 'died' discharge is at 00:00 (00:01 once) and the
  death record 21-23 h later, so the input window holds no death and the discharge is kept; its own death record then
  falls in the 32-day window. These are 4 of the 13 demo positives (31%). The hidden spec states the rule and patient
  9202007 tests it.
- A death recorded date-only on the day of a live discharge (00:00, before the discharge time) leaves the discharge out
  as "already dead" (patient 9202008). No demo patient has one (the earliest out-of-hospital death is 2.1 days after a
  discharge), but same-day deaths after a hospice discharge occur in the full data.

## check_task

- First run (2026-12-05): PASS with no warning; the reference reproduced every expected row, so there were no
  disagreements to settle. The expected rows were written from `hidden_spec.yaml` and the definition before the
  reference was run on the hidden patients.
- Mutants: 6, none surviving; one equivalent mutant is waived in `mutation_waivers.yaml` (no demo row changes).
  Patient 9202005 (a readmission death exactly 32 days after the first discharge, to the minute) catches the flip of
  the target's end; a live discharge at 00:00 would be the other way, but the demo has none.
- No second reference: the MEDS-DEV definition is the independent definition the hidden spec and the patients were
  checked against.

## Review

Independent review by a development-session subagent on 2026-12-05 (`BRIEF_REVIEW.md`). `reference.yaml`,
`request.md`, `must_ask.yaml`, `alternatives/`, `timelines.yaml` and `mutation_waivers.yaml` are unchanged; only
`hidden_spec.yaml` (also copied to the twin) and this section changed.

- Reference and demo: `reference.yaml` computes exactly the inlined MEDS-DEV config; re-run on the demo it gives
  264 rows, 13 positive, 97 patients. The demo facts in the notes check out: 4 of the 15 'died' discharges are at
  00:00 (00:01 once), with the death record 20.8 to 23.1 hours later. No demo death falls on days 31-32 after a
  discharge. One hospice discharge is followed by a death 32.26 days later, which a 33-day window would count.
- Faithfulness: every label-changing behaviour is stated in the request (every discharge, prediction at discharge,
  the input), given by a must-ask note (32 days, dead at discharge by recorded death time, hospice kept), or the
  common default. The common defaults are: end-inclusive, which `outcome.boundary` states too; any recorded death
  counts; and no censoring, since MIMIC-IV death records cover a year after the last discharge. Date-only deaths
  need no mark: "up to 32 days after the discharge" gives the same rows whether it is counted by date or by time.
- Sources: Odyssey, which MEDS-DEV links for EHRMamba, labels `death_after_start >= 0 & death_after_end <= 32`.
  So "one month" is 32 days there, and the label formula itself does not set deaths during the stay apart. MEDS-DEV
  excludes discharges at which a death is already recorded. Clinical post-discharge cohorts usually exclude
  in-hospital deaths by discharge status, often exclude hospice discharges, and use 30 days. All three must-ask
  decisions are contested in published definitions, and the marks (non-default, non-default, default) are right.
- Routing (finding, fixed). I tested natural question keys against `spec.match_key` as the simulated user does: 57
  names for the dead-at-discharge decision, 30 for hospice, and for the horizon its two fixed keys plus 24 names
  misfiled under parametric keys.
  - Before the fix, 13 dead-at-discharge names reached none, for example `cohort.exclusion.discharge_died`,
    `died_discharge`, `expired`, `deceased`, `hospital_mortality`, `death_during_admission`, and
    `cohort.inclusion.survivors`, `survived_hospitalization`. Five hospice names reached none: `comfort_measures_only`,
    `cmo`, `terminal_care`, `expected_death`, `palliative_discharge`.
  - I rewrote the aliases around core words. The exclusion key got died, dead, deceased, expire, mortality,
    death_during, at_discharge and before_discharge. The inclusion key got alive, survived, survivor and living.
    `codes.death` got deceased and expire. Both hospice keys got hospice, comfort, palliative, end_of_life,
    terminal, cmo and expected_death.
  - Censoring is not must-ask, but 15 natural inclusion- or exclusion-worded censoring names got "No preference",
    for example `lost_to_follow_up`, `complete_follow_up`, `censored` and `incomplete_follow_up`. That answer could
    lead a careful system to drop discharges whose record ends early, and most demo records end at the last
    discharge. One name, `cohort.inclusion.alive_at_32d`, reached the alive-at-discharge key. I added
    `cohort.exclusion.lost_to_follow_up` and `cohort.inclusion.complete_follow_up`, which carry
    `outcome.censoring`'s sentence (guide §2 lists censoring among the decisions filed under these families).
  - After the fix, no name reaches a wrong decision. The dead-at-discharge decision gets 56 of 57 names right
    (none: `cohort.exclusion.death_prior_to_discharge`), hospice 28 of 30 (none: `codes.hospice`,
    `codes.hospice_discharge`), and censoring 23 of 23. The horizon is asked under `outcome.window` or
    `outcome.boundary`, which match exactly. Its parametric misfilings reach none, except codes-family names about
    mortality (`codes.thirty_day_mortality`), which reach `codes.death`, the right key for a code question.
    `cohort.exclusion.dead_at_discharge` carries 10 aliases, above the guide's four to eight, because the test
    needed them.
- check_task (all four group folders with `tasks_deaths_and_icu.yaml`): PASS, no warning. The tasks file is
  unchanged; added keys and aliases do not count as a change.
