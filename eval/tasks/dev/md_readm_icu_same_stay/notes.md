# md_readm_icu_same_stay (dev task 06)

- **Split:** dev (development only). Group `readmission`, task 06; hidden patients 9206001-9206020. Its fully
  specified twin is `md_readm_icu_same_stay_full`.
- **Source:** MEDS-DEV `src/MEDS_DEV/tasks/readmission/icu/same_hospital_stay.yaml` (branch origin/main, commit
  7ea9503, 2026-12-04), with the MIMIC-IV predicates (`datasets/MIMIC-IV/predicates.yaml`: `icu_admission`,
  `hospital_discharge`) inlined in `reference.yaml` (first two comment lines). The inlined config gives exactly the
  rows of MEDS-DEV's own loader on the demo (checked when it was inlined). Nothing it computes was changed.
- **MEDS-DEV description:** "Another ICU admission later in the same hospital stay, predicted 12 hours after ICU
  admission, with a 12 hour gap. The target window runs from hour 24 of the ICU stay to the hospital discharge or
  death. Patients who leave hospital, die, or are readmitted to the ICU in the first 24 hours are excluded. Source
  literature: Hur et al. (2024). GenHPF: General Healthcare Predictive Framework for Multi-Task Multi-Source Learning."
- **What the task is used for:** GenHPF (Hur et al., 2024) predicts ICU outcomes from the first 12 hours of an ICU
  stay across datasets; ICU readmission within the same hospital stay (a "bounce-back") flags patients at risk of
  deteriorating after they leave the ICU, to inform ICU discharge and step-down decisions.
- **Who wrote what:** written by development-session subagents from the MEDS-DEV definition, on 2026-12-05.
  `reference.yaml` is MEDS-DEV's config, copied unchanged. A first subagent wrote `request.md`, `hidden_spec.yaml`,
  `must_ask.yaml`, `alternatives/`, `timelines.yaml` (patients 9206001-9206017, written from `hidden_spec.yaml`,
  without running the reference) and `mutation_waivers.yaml`. It ran out of quota before writing this file, so the
  task failed `check_task` only for the missing `notes.md`. A second subagent continued: it checked every file
  against the brief, re-derived the expected rows of every patient from `hidden_spec.yaml`, added patients
  9206018-9206020, removed two waivers, added aliases, and wrote this file, the twin and the tasks entry. Two
  later review passes changed `hidden_spec.yaml` only (see the two Review sections).

## Request and must-ask decisions

The request states the prediction time (12 hours after the ICU admission), the outcome (another ICU admission later
in the same hospital stay) and the sampling (every ICU admission, returns to the ICU included). It leaves out three
label-changing decisions (`must_ask.yaml`); one hidden answer differs from the common default.

| key | hidden answer | default? | the other answer (`alternatives/`) | changes |
|---|---|---|---|---|
| `timing.gap` | a 12-hour gap: a hospital discharge, a death or another ICU admission in (+12 h, +24 h] leaves the stay out (with the rule below, no discharge or death in the first 24 h); only an ICU admission after +24 h counts; an ICU return at or before +12 h neither leaves the stay out nor counts | non-default | no gap: the outcome window starts at the prediction time | 5 hidden (9206003, 9206004, 9206005, 9206007, 9206019), 3 demo patients |
| `outcome.censoring` | a patient who dies more than 24 h after the ICU admission, in the ICU or later in the hospital, without an earlier return to the ICU is labelled negative, not left out | default | leave out ICU stays in which the patient dies before leaving that ICU | 2 hidden (9206009, 9206011), 10 demo patients |
| `cohort.inclusion.minimum_icu_stay` | no minimum ICU stay: leaving the ICU early does not by itself leave the stay out | default | the ICU stay must last 24 hours (no ICU discharge in the first 24 h), as in GenHPF | 5 hidden (9206006, 9206008, 9206012, 9206016, 9206017), 16 demo patients |

- Published definitions differ on all three. GenHPF's code (commit 07c2068, `ehrs/ehr.py`, defaults in `main.py`)
  keeps ICU stays that last at least obs + gap = 12 + 12 = 24 hours, keeps every ICU stay of a hospital stay
  (`--first_icu` off), labels each retained ICU stay 1 unless it is the last one of its hospital admission, and does
  not exclude deaths. MEDS-DEV replaces the length-of-stay filter with the 12-hour gap and its exclusions. The
  MIMIC-IV pipeline of Gupta et al. (2022) measures ICU readmission from the ICU discharge and drops patients who
  died during the ICU stay.
- Why `outcome.censoring` is marked default: the prediction is made 12 hours after the ICU admission, before any of
  these deaths, and a careful analyst who is not told otherwise keeps a sample whose patient dies after the
  prediction time and labels it negative (the same convention as the other dev tasks: `hf_readmission_30d` marks
  leaving out deaths after the prediction as non-default). Leaving out in-ICU deaths is the most plausible other
  reading, from ICU-readmission studies that predict at ICU discharge.
- Why `cohort.inclusion.minimum_icu_stay` is marked default: nothing in the request asks for a minimum ICU stay;
  GenHPF's 24-hour minimum is the most plausible other reading.
- Keys carrying the same sentence (guide §2, One decision, several keys):
  - `timing.gap` also under `outcome.window`, `cohort.exclusion.early_discharge_or_death`,
    `cohort.exclusion.early_icu_readmission`, `cohort.exclusion.icu_return_within_24h`,
    `cohort.exclusion.died_or_left_within_24h`, `cohort.exclusion.events_in_gap`,
    `cohort.exclusion.short_hospital_stay`, `cohort.inclusion.alive_in_hospital`, `cohort.inclusion.alive_at_24h`
    and `cohort.inclusion.minimum_hospital_stay`;
  - `outcome.censoring` also under `cohort.exclusion.death_after_24h`, `cohort.exclusion.death_before_readmission`,
    `cohort.exclusion.in_hospital_death`, `cohort.exclusion.icu_death`, `cohort.exclusion.late_death`,
    `cohort.exclusion.death_in_outcome_window`, `cohort.inclusion.survived_icu_stay` and
    `cohort.inclusion.survived_to_discharge`;
  - `cohort.inclusion.minimum_icu_stay` also under `cohort.exclusion.early_icu_discharge`,
    `cohort.exclusion.transfer_out_of_icu`, `cohort.exclusion.short_icu_stay` and
    `cohort.inclusion.icu_stay_at_least_24h`;
  - `cohort.sampling` (stated in the request, not must-ask) also under `cohort.exclusion.repeat_icu_stay` and
    `cohort.inclusion.first_icu_stay`.

  `cohort.exclusion.early_icu_readmission` and `cohort.inclusion.survived_icu_stay` were added in the first review,
  the other added keys in the routing review. In `hidden_spec.yaml` the keys of each family are written in priority
  order, because a tie between two keys goes to the one written first (see Review: routing of question keys).

## Unstated decisions taken as the common default

- The patient must be alive and in the hospital at the prediction time: no hospital discharge and no death in
  (ICU admission, +12 h], the 12th hour included (patient 9206013 goes home at exactly +12 h). The `timing.gap`
  answer repeats it.
- Every `ICU_ADMISSION//` code is an ICU, the Neuro Stepdown and Neuro Intermediate units included, for the trigger
  and for the outcome (`codes.icu_stay` note; patient 9206014). Leaving the two units out would drop 1 demo row (no
  demo patient returns into one of them).
- "Later in the same hospital stay": the outcome window closes at the first hospital discharge or death after +24 h,
  so an ICU admission in a later hospital stay never counts (patient 9206020).
- The input window is the whole record up to +12 h; it carries no constraint.
- Two `[convention]` cases, stated in the hidden-spec values but in no note: a stay whose record ends after +24 h
  without a hospital discharge or death is left out, because the outcome window never closes (patient 9206015;
  MIMIC-IV records always have a discharge); and a date-only death, which MIMIC_IV_MEDS records at 00:00 of its date,
  counts at that time, so a patient discharged to hospice more than 24 hours after the ICU admission who dies that
  day is left out when 00:00 falls in the first 24 hours (patients 9206018, 9206019).

## Demo data and check_task

- Demo (2026-12-05): 135 rows, 10 positive, 98 patients, from 140 ICU admissions (5 left out by the first 24 hours).
- `check_task` (2026-12-05, with the tasks file): PASS, no warnings; 18 mutants, 0 surviving, 5 waived
  (`mutation_waivers.yaml`).
- Disagreements between the reference and the expected rows: none. The first author's rows (9206001-9206017) were
  re-derived from `hidden_spec.yaml` by the second author and all agree with the reference; patients 9206018-9206020
  were written from `hidden_spec.yaml` and reproduced on their first run.
- Waivers changed: `drop_has:windows.in_stay.has.death` and `drop_has:windows.gap.has.death` were waived because "a
  death in the first hours always has a hospital discharge in the same window". That does not hold for a date-only
  death recorded at 00:00 of a hospice-discharge day, so the waivers were removed and patients 9206018 and 9206019
  (realistic hospice discharges 25-26 hours after the ICU admission) now catch both mutants. The reasons of the
  remaining waivers were rewritten to cover date-only deaths.
- Aliases added after the first check (no change of meaning): `icu_readmission_within_24h` and
  `icu_return_within_24h` (questions filed under them reached `cohort.exclusion.short_icu_stay` and would have got the
  minimum-ICU-stay answer), `icu_mortality`, `step_down`, `stepdown`. The review moved the ICU-return aliases to
  the new key `cohort.exclusion.early_icu_readmission` and reworked several others (see Review); the routing
  review replaced every alias list of the cohort keys (see Review: routing of question keys).
- No second reference: MEDS-DEV is the independent definition of the labels.

## Defects and quirks of the reference (kept as written)

1. The description says patients "readmitted to the ICU in the first 24 hours are excluded", but the config leaves
   out only an ICU admission in (+12 h, +24 h], the gap. An ICU return at or before the prediction time neither
   leaves the stay out nor counts as the outcome (patients 9206016, 9206017). One demo patient returns to the ICU
   0.7 hours after an ICU admission; the description's wording would drop that row. The hidden spec follows the
   config.
2. The death constraints of `in_stay` and the gap only matter for date-only deaths: an in-hospital death has its
   `HOSPITAL_DISCHARGE//DIED` at the same minute or before the death record, which the hospital-discharge
   constraints already catch.
3. The target window ends inclusively at the first hospital discharge or death, so an ICU admission at that very
   minute would count, even one of the next hospital stay after a same-minute transfer. No demo ICU admission shares
   its minute with a hospital admission or discharge (direct ICU admissions come seconds to minutes after the
   hospital admission); the mutant is waived.

## Review

Independent review on 2026-12-05 by a development-session subagent that did not write this task (brief
`BRIEF_REVIEW.md`).

What was checked:
- Every line of `reference.yaml` (still identical to the inlined MEDS-DEV config) against the request, the three
  must-ask notes and the defaults listed above. Every label-changing behaviour is stated, must-ask, or a common
  default. Hidden-spec values match what the reference computes. The rows of all 20 patients follow from
  `hidden_spec.yaml`.
- The reference on the demo (`aces_runner`): 135 rows, 10 positive, 98 patients, as stated. Two demo claims were
  confirmed by running variants. Leaving out the Neuro Stepdown and Neuro Intermediate units changes 1 demo row and
  patient 9206014. Leaving out ICU returns in the first 12 hours, as MEDS-DEV's description words it, changes 1 demo
  row (a return 0.65 h after an ICU admission) and patients 9206016 and 9206017. The `timing.gap` sentence settles
  the second of these.
- The independent check: two configs written from the request and the three must-ask notes alone give exactly the
  reference's rows on the demo and on every hidden patient. One ends the window at the next hospital discharge, end
  excluded. The other ends it at the next discharge or death, with the first-24-hour rules in one window.
- The alternatives, which each change patients that probe their decision: 9206003/04/05/07/19 for `timing.gap`,
  9206009/11 for `outcome.censoring`, and 9206006/12 for `cohort.inclusion.minimum_icu_stay`.
- The literature claims. GenHPF's `ehrs/ehr.py` at 07c2068 keeps ICU stays with `LOS >= (obs_size + gap_size) / 24`,
  has no death filter, and labels every ICU stay of a hospital admission except the last. Gupta et al.'s ICU
  readmission is measured from the ICU `outtime` and drops stays whose `dod` is before it. The three decisions really
  differ between MEDS-DEV and these sources, the request does not hint at any of the three answers, and the
  default/non-default marks are right.

What was changed (in `hidden_spec.yaml`, copied to the twin; no value changed its meaning, and the must-ask list and
the request are unchanged, so `changed_after_first_pass` stays `unchanged`):
1. The censoring decision now has an inclusion key. Guide §2 lists `cohort.inclusion.<name>` for what happens when
   the patient dies, and ICU-readmission studies word it as an inclusion ("discharged alive from the ICU"). Such
   questions used to reach the wrong decision:
   - `cohort.inclusion.alive_at_icu_discharge` and `discharged_alive` got the gap sentence, through the bare alias
     `alive`;
   - `survived_icu_stay` got the minimum-ICU-stay sentence;
   - `survived_icu` and `icu_survival` reached no key.

   The fix adds `cohort.inclusion.survived_icu_stay` ("Same decision as outcome.censoring") with the censoring
   sentence, and replaces `alive` under `cohort.inclusion.alive_in_hospital` by `alive_at_prediction`.
2. The gap decision now catches questions phrased by the prediction time, the first 24 hours or the gap. Before:
   - deaths phrased this way (`died_before_prediction`, `death_within_first_24h`, `death_in_gap`) reached the
     censoring sentence, through the alias `death` of `cohort.exclusion.in_hospital_death`;
   - ICU returns phrased this way (`icu_readmission_before_prediction`, `readmission_within_12h`,
     `icu_readmission_in_gap`) reached no key, although an ICU return before the prediction time is a
     label-changing part of this decision (1 demo row).

   The fix adds `cohort.exclusion.early_icu_readmission` ("Same decision as timing.gap") with the gap sentence and
   the ICU-return aliases, moved from `cohort.exclusion.early_discharge_or_death`. That key gains `first_24h` and
   `before_prediction`.
3. Other alias changes:
   - `cohort.exclusion.in_hospital_death` gains `mortality` and `after_24h`. It drops `hospital_death`,
     `died_in_hospital` and `death_before_readmission`, which still reach it through the key's own name or `death`.
   - `cohort.exclusion.short_icu_stay` gains four names phrased by 12 h, 24 h or the prediction time. It drops
     `brief_icu_stay` and `short_icu`, which still reach it through the key's name or shared words.
   - `cohort.inclusion.minimum_icu_stay` replaces `icu_stay_length` with `icu_stay_at_least`.

   Every changed key has 8 aliases. The effect was measured on a list of 122 plausible question keys for the three
   must-ask decisions. Before the review, 13 reached another decision's sentence and 19 reached no key; after it,
   none of those 122 reached another decision and 1 reached no key
   (`cohort.exclusion.hospital_discharge_before_24h`). [Corrected by the routing review: that held only for those
   122 names. The bare aliases `death`, `died` and `mortality` kept under `cohort.exclusion.in_hospital_death` still
   sent many natural gap questions, such as `cohort.exclusion.death_within_24_hours` or
   `cohort.exclusion.died_during_gap`, to the censoring sentence; see Review: routing of question keys.]
4. The `outcome.boundary` note said "any time before the hospital discharge or death". It now says "at any time up to
   the hospital discharge or death", matching the inclusive end in its value.

What was checked and kept:
- The five waivers. Each reason is true, and the waived mutants leave the demo rows unchanged.
- The `[convention]` patients. 9206015 is a record that ends during the stay. MIMIC-IV records always close the stay,
  but this is the "record that ends early" boundary the guide lists, and both natural configs above leave it out, as
  expected. 9206018 and 9206019 are date-only deaths at 00:00 of a hospice-discharge day.
- The probe on an ICU return exactly at the prediction time (9206017). The gap sentence settles it ("after the
  prediction time").
- `check_task` after the review, run on all group folders with the tasks file: PASS, no warnings. 18 mutants,
  0 surviving, 5 waived.

## Review: routing of question keys

Second review pass on 2026-12-05 by a development-session subagent, acting on a verifier's report (brief
`BRIEF_REVIEW.md`). Only `hidden_spec.yaml` changed (copied to the twin). No value or note of an existing key
changed, and the request, `must_ask.yaml`, `reference.yaml`, the patients and the alternatives are unchanged, so
`changed_after_first_pass` stays `unchanged`.

How a question finds its answer: the simulated user files a question under the hidden key that `spec.match_key`
picks. Within a family, a name matches a key when it equals the key's name or an alias, when one contains the other,
or when they share at least half their words. The best score wins, and a tie goes to the key written first. So a
short alias catches every longer name that contains it, a long alias catches every short name inside it, and the
order of the keys decides between two keys that both contain a phrase.

What was wrong (the verifier's report, confirmed by running `match_key`):
1. Major. `cohort.exclusion.in_hospital_death`, which carries the censoring sentence, had the bare aliases `death`,
   `died` and `mortality`. Every exclusion name containing one of them matched that key, so it reached the censoring
   sentence unless a key written earlier matched at least as well. The verifier found 17 natural gap questions
   affected, among them `died_or_left_within_24h`, `death_within_24_hours`, `died_within_first_24_hours`,
   `death_before_24h`, `died_during_gap`, `death_in_observation_window`, `death_before_outcome_window`,
   `early_mortality` and `death_or_discharge_within_24_hours`. The first review's claim ("now none reaches another
   decision") held only on its own list of 122 names.
2. Minor. Other gap questions reached no key (`discharged_within_24_hours`, `left_hospital_within_24h`,
   `readmitted_to_icu_within_24_hours`, `icu_readmission_during_gap`, `gap_events`,
   `cohort.inclusion.alive_at_24_hours`, `cohort.inclusion.still_hospitalized`), and so did censoring questions
   (`cohort.inclusion.survived_to_discharge`, `cohort.inclusion.survived_hospitalization`,
   `cohort.exclusion.non_survivors`, `cohort.exclusion.deceased`). `cohort.exclusion.short_hospital_stay` (a gap
   question) and `cohort.inclusion.first_icu_stay` (a sampling question) got the minimum-ICU-stay sentence, and the
   bare alias `in_hospital` of `cohort.inclusion.alive_in_hospital` sent `cohort.inclusion.survived_in_hospital` (a
   censoring question) to the gap sentence.

What was changed in `hidden_spec.yaml`:
1. No bare death or place word is an alias any more (`death`, `died`, `mortality`, `in_hospital`). Aliases are short
   word runs that name one decision: `within_24`, `first_24`, `before_24`, `gap`, `observation`,
   `before_prediction` (gap); `death_after`, `died_after`, `before_readmission`, `before_icu_return`, `survivor`,
   `outcome_window` (censoring); `icu_discharge`, `left_icu`, `from_icu`, `icu_los`, `time_in_icu` (minimum ICU
   stay). Every cohort key has 4 to 8 aliases; `codes.icu_stay` keeps its 9.
2. 17 keys were added, each with its decision's note word for word and a value that starts "Same decision as":
   - gap: `cohort.exclusion.icu_return_within_24h`, `cohort.exclusion.died_or_left_within_24h`,
     `cohort.exclusion.events_in_gap`, `cohort.exclusion.short_hospital_stay`, `cohort.inclusion.alive_at_24h`,
     `cohort.inclusion.minimum_hospital_stay`;
   - censoring: `cohort.exclusion.death_after_24h`, `cohort.exclusion.death_before_readmission`,
     `cohort.exclusion.icu_death`, `cohort.exclusion.late_death`, `cohort.exclusion.death_in_outcome_window`,
     `cohort.inclusion.survived_to_discharge`;
   - minimum ICU stay: `cohort.exclusion.early_icu_discharge`, `cohort.exclusion.transfer_out_of_icu`,
     `cohort.inclusion.icu_stay_at_least_24h`;
   - sampling, which the request states: `cohort.exclusion.repeat_icu_stay` and `cohort.inclusion.first_icu_stay`,
     so that a sampling question gets the sampling sentence rather than another decision's.
3. The cohort keys of each family are written in priority order, with a comment in the file. In
   `cohort.exclusion`: deaths after hour 24 or before a return to the ICU (narrow phrases), then leaving the ICU
   early, then the first 24 hours and the gap, then the broad death and survival words, then sampling. In
   `cohort.inclusion`: minimum ICU stay, gap, censoring, sampling. This is what sends `death_within_24h` to the gap,
   `death_after_icu_discharge` and `died_without_returning_to_icu` to censoring, and `icu_discharge_within_24h` to
   the minimum ICU stay. Moving a key changes routing, so a new key should be checked the same way.

How it was tested: lists of natural question keys for each must-ask decision were written for this review. They
cover exclusion and inclusion wordings, spelled-out and abbreviated forms (`24h`, `24_hours`, `24hrs`, `first_day`,
`los`, `length_of_stay`), the examples of `decision_point_keys.md` and the names the verifier reported. They were
written after reading the decisions, not from the alias lists. Ambiguous names (a bare `death`, or a length of stay that does not say which stay) only
had to reach one of their decisions or none, and control names about stated decisions (age, ICU codes, sampling)
must not reach a must-ask sentence. To limit tuning to these lists, a held-back list was written after the design
had settled, and a generated list crosses subjects with time qualifiers. Results (ok / another decision / no key):

| names | before | after |
|---|---|---|
| gap, 141 | 64 / 40 / 37 | 141 / 0 / 0 |
| censoring, 100 | 79 / 3 / 18 | 98 / 0 / 2 |
| minimum ICU stay, 75 | 55 / 3 / 17 | 74 / 0 / 1 |
| controls, 28: reach a must-ask sentence | 3 | 0 |
| held back, 48 | 27 / 8 / 13 | 47 / 0 / 1 |
| generated, 950 | 403 / 149 / 398 | 911 / 2 / 37 |
| the verifier's 31 examples | 0 right | 31 right |

- The 2 "another decision" names in the generated list are generator artefacts: `cohort.inclusion.alive_in_hospital`
  is the gap key's own name, and `cohort.inclusion.alive_icu_stay` reaches the minimum ICU stay.
- Still reaching no key: `cohort.exclusion.died_later_in_stay`, `cohort.inclusion.left_icu_alive`,
  `cohort.exclusion.icu_stay_below_24h`, and a length of stay that does not say ICU or hospital (`min_los`,
  `los_under_24h`), which could mean either decision.
- A bare `cohort.exclusion.death`, `died` or `mortality` could mean the gap (deaths in the first 24 hours) or
  censoring (later deaths); it reaches the censoring sentence.
- Known residue: a sampling question worded with `icu_readmission` (`cohort.exclusion.icu_readmission_stays`) reaches
  the gap sentence through the alias `icu_readmission`. The request states the sampling, so such a question is
  unlikely; the bare `cohort.exclusion.icu_readmissions` and `readmission` reach the sampling sentence.
- `check_task` after this review, run on all group folders with the tasks file: PASS, no warnings. It lists the
  added keys under their must-ask decisions. 18 mutants, 0 surviving, 5 waived. The two ACES log lines printed
  during the group run ("Window offset for start + 0d is zero", "No valid rows found") come from the CKD and CAD
  mutant that shortens their 1-day gap to 0 days, not from this task.
