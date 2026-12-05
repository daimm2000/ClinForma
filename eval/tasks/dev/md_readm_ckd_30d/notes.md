# md_readm_ckd_30d (dev task 04)

- **Split:** dev (development only). Group `readmission`, task 04; hidden patients 9204001-9204016.
- **Source:** MEDS-DEV `src/MEDS_DEV/tasks/readmission/hospital/30d_after_chronic_kidney_disease_stay.yaml` (branch
  origin/main, commit 7ea9503, 2026-12-04), with the MIMIC-IV predicates (`datasets/MIMIC-IV/predicates.yaml`:
  `chronic_kidney_disease`, `hospital_admission`, `hospital_discharge`) inlined in `reference.yaml` (first two comment
  lines). The inlined config gives exactly the rows of MEDS-DEV's own loader on the demo (checked when it was
  inlined). Nothing it computes was changed.
- **MEDS-DEV description:** "All-cause hospital readmission after a hospital stay with a diagnosis of chronic kidney
  disease (ICD-10 N18), predicted at discharge. The target window runs from day 1 to day 30 after discharge;
  discharges followed by an admission within the first day are excluded. The source counts only readmissions that
  carry the same diagnosis. A record that ends before the target window is over is labelled negative. Source
  literature: Gupta et al. (2022). An Extensive Data Processing Pipeline for MIMIC-IV."
- **What the task is used for:** Gupta et al. (2022) build disease-specific MIMIC-IV cohorts (heart failure, CKD,
  CAD, COPD) to benchmark models that predict 30-day readmission at discharge, a target for discharge planning and
  follow-up of chronically ill patients.
- **Who wrote what:** written by development-session subagents from the MEDS-DEV definition, on 2026-12-05.
  `reference.yaml` is MEDS-DEV's config, copied unchanged. A first subagent wrote `request.md`, `hidden_spec.yaml`,
  `must_ask.yaml`, `alternatives/`, `timelines.yaml` (patients 9204001-9204015, written from `hidden_spec.yaml`,
  without running the reference) and `mutation_waivers.yaml`, and reached a `check_task` PASS; it ran out of quota
  before writing this file. A second subagent continued: it checked every file against the brief, re-derived the
  expected rows of every patient from `hidden_spec.yaml`, added patient 9204016, replaced one waiver, rewrote the
  other waiver's reason, adjusted aliases, and wrote this file and the tasks entry. `request.md` and `must_ask.yaml`
  are the first subagent's; an independent reviewer later reworded one sentence of `request.md` (see Review), and
  a routing review changed aliases and keys of `hidden_spec.yaml` (see Review: routing of question keys).

## Request and must-ask decisions

The request states the code set (ICD-10 N18 or ICD-9 585, any stage, end-stage renal disease included), a
prediction at every qualifying discharge (not only each patient's first), the outcome (a readmission of any type and
for any reason), and the death rule (leave out a stay whose recorded time of death falls during it, at or before
discharge, whatever the discharge location). It leaves out two
label-changing decisions (`must_ask.yaml`); both hidden answers differ from the common default.

| key | hidden answer | default? | the other answer (`alternatives/`) | changes |
|---|---|---|---|---|
| `timing.gap` | a discharge followed by a new hospital admission within 24 hours (24 h included) is a transfer and is left out; a readmission counts from 24 hours to 30 days after discharge | non-default | no gap: any admission after the discharge and within 30 days is a readmission | 2 hidden (9204004, 9204005), 0 demo patients |
| `cohort.inclusion.ckd` | CKD must be coded on the index stay itself; a code only on an earlier stay does not qualify the stay | non-default | a CKD code on the index stay or any earlier stay qualifies it | 2 hidden (9204002, 9204007), 5 demo patients (13 more rows) |

- `timing.gap`: the common default for "30-day readmission" counts every new admission after the discharge. The
  cited pipeline (Gupta et al., `day_intervals_cohort_v2.py` at commit 4679a0a) does exactly that (a next admission
  strictly after the discharge and at most the window later), with no transfer exclusion; MEDS-DEV adds the 24-hour
  exclusion. No CKD discharge in the demo is followed by an admission within 24 hours, so the decision shows only on
  the hidden patients. Also answered under `cohort.exclusion.early_readmission`, `cohort.exclusion.transfer`,
  `cohort.inclusion.no_transfer` and `outcome.window`.
- `cohort.inclusion.ckd` (also answered under `cohort.exclusion.ckd_not_on_index_stay`): for "patients with
  chronic kidney disease", a chronic condition, the common default counts a diagnosis on the index stay or on any
  earlier stay (as the heart-failure dev task does). The pipeline of Gupta et al. and MEDS-DEV select a stay by its
  own diagnoses.

## Unstated decisions taken as the common default

- The stay runs from the latest hospital admission at or before the discharge to the discharge.
- The outcome is any new hospital admission, of any type (elective and observation admissions included); since the
  review the request says so ("readmissions of any type and for any reason count").
- Day 30 counts: the window ends 720 hours after the discharge, end included (`outcome.boundary` note; patient
  9204002).
- No censoring: a patient who dies after the discharge, or whose record ends, within 30 days without a new admission
  is labelled negative, a death in the first 24 hours included (patients 9204012, 9204013, 9204015).
- No age criterion (MIMIC-IV has adults only; every hidden patient is an adult). The input window carries no
  constraint.
- `[convention]` patient 9204016: a date-only death, which MIMIC_IV_MEDS records at 00:00 of its date, falls on the
  admission minute of a stay that starts at 00:00; it counts as within the stay, so the stay is left out.

## Demo data and check_task

- Demo (2026-12-05): 67 rows, 11 positive, 24 patients. 72 discharges have an N18/585 code on their stay; 5 are left
  out because a death is recorded during the stay. 4 `HOSPITAL_DISCHARGE//DIED` discharges stay in, labelled
  negative, because their death is recorded 20.8-23.1 hours after the discharge time; leaving out DIED discharges
  instead would drop them (4 patients).
- `check_task` (2026-12-05, with the tasks file): PASS, no warnings; 13 mutants, 0 surviving, 2 waived
  (`mutation_waivers.yaml`).
- Disagreements between the reference and the expected rows: none recorded by the first author. The second author
  re-derived the rows of patients 9204001-9204015 from `hidden_spec.yaml` and all agree with the reference; patient
  9204016 was written from `hidden_spec.yaml` and reproduced on its first run.
- Waivers changed: `flip_inclusive:windows.stay.start_inclusive` was waived because "no record puts a death at the
  admission minute". A date-only death can sit there when a stay starts at 00:00 (5 demo admissions do), so the
  waiver was removed and patient 9204016 catches the mutant. The reason of the `gap.start_inclusive` waiver said "a
  same-minute transfer, none in the demo"; the demo has one (outside this cohort), so the reason was rewritten
  (defect 1 below).
- Aliases changed (no change of meaning): `codes.chronic_kidney_disease` gained `esrd`, `end_stage_renal_disease`
  and `dialysis` and lost `ckd_codes`, `ckd_dx` and `chronic_kidney_disease_codes` (still reached through `ckd` and
  the key's own name); `cohort.exclusion.in_hospital_death` gained `dead_at_discharge`. The routing review later
  replaced the aliases of the must-ask keys (see Review: routing of question keys).
- No second reference: MEDS-DEV is the independent definition of the labels.

## Defects and quirks of the reference (kept as written)

1. Same-minute transfers (a discharge and a new admission at the same minute; the demo has one, an internal transfer
   to psychiatry, outside this cohort). The gap starts strictly after the discharge, so such an admission neither
   leaves the discharge out as a transfer nor counts as a readmission, although MEDS-DEV's description ("discharges
   followed by an admission within the first day are excluded") and this task's rule would leave the discharge out.
   The stay window also starts inclusively at the admission, so after such a transfer the previous stay's diagnoses
   (stamped at its discharge, the new stay's admission minute) count for the new stay, against "coded on the index
   stay itself". No hidden patient tests either case, because it would test the defect and not the rule a user
   states; the `gap.start_inclusive` mutant is waived for this reason.
2. Deaths during the stay are found by the recorded time of death, not by the discharge location: DIED discharges
   whose death is recorded later stay in, and a live discharge with a date-only death recorded at 00:00 of the
   discharge day is left out (patient 9204014). Gupta et al.'s pipeline uses the discharge's in-hospital death flag.
   The request states the rule.
3. The description names only ICD-10 N18; the MIMIC-IV predicate adds ICD-9 585. It also notes that the source counts
   only readmissions with the same diagnosis; MEDS-DEV, and this task, count all causes.

## Review

Independent review on 2026-12-05 by a development-session subagent that did not write this task (brief
`BRIEF_REVIEW.md`).

What was checked:
- Every line of `reference.yaml` (still identical to the inlined MEDS-DEV config) against the request, the two
  must-ask notes and the defaults listed above. Every label-changing behaviour is stated, must-ask, or a common
  default. Hidden-spec values match what the reference computes. The rows of all 16 patients follow from
  `hidden_spec.yaml`.
- The reference on the demo (`aces_runner`): 67 rows, 11 positive, 24 patients, as stated. The demo counts in this
  file were recomputed: 72 CKD discharges, 5 with a death during the stay, and 4 DIED discharges kept.
- The independent check: a config written from the request and the two must-ask notes alone, triggered on the
  admission with the stay running to the next discharge, gives exactly the reference's rows on the demo and on every
  hidden patient.
- The alternatives. `timing.gap` changes 9204004 and 9204005, `cohort.inclusion.ckd` changes 9204007 (and
  9204002), and each of these patients probes its decision.
- The literature claim, in Gupta et al.'s `day_intervals_cohort_v2.py` at commit 4679a0a. The next admission must be
  strictly after the discharge and at most the window later, with no minimum gap. In-hospital deaths are dropped by
  `hospital_expire_flag`.

What was changed:
1. `request.md`, one sentence. "Make a prediction at every hospital discharge", together with "for patients with
   chronic kidney disease", says every discharge of a patient who has CKD. That is the other answer of the must-ask
   decision `cohort.inclusion.ckd` (a code on any earlier stay qualifies) and contradicts its hidden answer, so the
   decision was not left open. The sentence now reads "Make a prediction at every qualifying discharge, not only at
   each patient's first". It states the sampling and leaves open which stays qualify. It also says readmissions
   "of any type" count: 4 of the 11 demo positives come only from observation readmissions, and "for any reason" did
   not settle whether an observation stay is a readmission. The tasks file now has
   `changed_after_first_pass: request`; the definition did not change.
2. `hidden_spec.yaml`, the `outcome.event` note. It now names the admission types ("of any type (elective and
   observation admissions included)"), as its value already did.

What was checked and kept:
- The `gap.start_inclusive` waiver (same-minute transfer). The reference was run on a scratch patient whose discharge
  and next admission share a minute. It keeps the discharge, counting the same-minute admission neither as a
  transfer nor as a readmission, and the first stay's CKD code qualifies the second stay. A config triggered on the
  admission gives two duplicate rows there instead. No expected row for such a patient follows from the request or
  the notes, so the waiver's reason is true. None of the 72 CKD discharges in the demo has an admission at its
  minute, so the task is fair on the demo.
- Both must-ask answers are non-default. The request words the cohort as "patients with chronic kidney disease", and
  the common reading of that counts a CKD diagnosis on the index stay or any earlier one (`hf_readmission_30d` does
  the same). The common 30-day readmission definition has no 24-hour transfer exclusion. Both decisions really
  differ between MEDS-DEV and its cited source, and the request does not hint at either answer.
- `check_task` after the review, run on all group folders with the tasks file: PASS, no warnings. 13 mutants,
  0 surviving, 2 waived.

## Review: routing of question keys

Second review pass on 2026-12-05 by a development-session subagent, acting on a verifier's report (brief
`BRIEF_REVIEW.md`), with the method of `md_readm_icu_same_stay` (see its section of the same name). Only
`hidden_spec.yaml` changed: aliases, three added keys and one reworded note. No value changed, and the request,
`must_ask.yaml`, `reference.yaml`, the patients and the alternatives are unchanged; the tasks file keeps
`changed_after_first_pass: request` from the first review.

What was wrong:
1. Transfer-gap questions reached no key. `cohort.exclusion.early_readmission` listed whole names
   (`readmission_within_24h`, `readmitted_within_24h`, `readmission_within_1_day`). A whole name matches only names
   that contain it or share half its words, so spelled-out or reworded names such as `readmission_within_24_hours`,
   `readmission_in_first_24h`, `new_admission_within_24h` or `readmission_during_gap` reached no key: about 10 of
   the verifier's 33 names. No key took an inclusion wording such as `cohort.inclusion.no_readmission_within_24h`.
2. The `cohort.trigger` note said "Every hospital stay is a sample". Only stays with a CKD code are samples, and the
   sentence leaned towards the other answer of the must-ask decision `cohort.inclusion.ckd`.
3. Found while testing: the bare alias `kidney` of `cohort.inclusion.ckd` sent `cohort.inclusion.acute_kidney_injury`
   to the CKD sentence.

What was changed in `hidden_spec.yaml`:
1. The `cohort.trigger` note now reads "Every qualifying hospital stay is a sample, and the prediction is made when the
   patient is discharged."
2. The aliases of `cohort.exclusion.early_readmission` are now short time phrases (`within_24`, `first_24`,
   `before_24`, `less_than_24`, `under_24`, `within_1_day`, `within_one_day`, `first_day`).
3. Two keys carry the gap sentence ("Same decision as timing.gap"): `cohort.exclusion.transfer` (its name catches
   `transfers` and `transfer_readmission`; aliases such as `gap`, `same_day_readmission`, `within_a_day`) and
   `cohort.inclusion.no_transfer` (`not_transferred`, `no_readmission_within`, `not_readmitted`, `within_24`, ...).
4. `cohort.exclusion.ckd_not_on_index_stay` carries the CKD sentence ("Same decision as cohort.inclusion.ckd") for
   questions worded as an exclusion (`ckd_only_on_prior_stay`, `no_ckd_on_index_stay`).
5. `cohort.inclusion.ckd` replaces `kidney` with `chronic_kidney` and `chronic_renal`, and drops
   `chronic_kidney_disease`, which `chronic_kidney` still catches.
6. The keys of each family are written in priority order, with a comment in the file. `cohort.exclusion.in_hospital_death`
   keeps its place and its 9 aliases. Its decision is stated in the request, and a bare death question reaches it.

How it was tested (ok / another decision / no key; controls are names about stated decisions, such as the death
rule, dialysis or the code set, which must not reach a must-ask sentence):

| names | before | after |
|---|---|---|
| gap, 67 | 40 / 0 / 27 | 67 / 0 / 0 |
| CKD on the index stay, 44 | 38 / 0 / 6 | 44 / 0 / 0 |
| controls, 30: reach a must-ask sentence | 1 | 0 |
| generated gap, exclusion wording, 180 | 85 / 0 / 95 | 177 / 0 / 3 |
| generated gap, inclusion wording, 90 | 0 / 0 / 90 | 76 / 0 / 14 |
| generated CKD on the stay, 83 | 45 / 0 / 38 | 82 / 0 / 1 |

Still reaching no key: `early_admission`, `immediate_admission` and `quick_admission` (no readmission or 24-hour
word), `cohort.exclusion.ckd_only_in_history`, and inclusion names such as `no_admission_before_24h`. `check_task`
after this review, run on all group folders with the tasks file: PASS, no warnings. It lists the added keys under
their must-ask decisions. 13 mutants, 0 surviving, 2 waived. The ACES log lines "Window offset for start + 0d is
zero" and "No valid rows found" come from the mutant that shortens the 1-day gap to 0 days.
