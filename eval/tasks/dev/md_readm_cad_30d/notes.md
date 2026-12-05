# md_readm_cad_30d (dev task 05)

- **Split:** dev (development only). Group `readmission`, task 05; hidden patients 9205001-9205015.
- **Source:** MEDS-DEV `src/MEDS_DEV/tasks/readmission/hospital/30d_after_coronary_artery_disease_stay.yaml` (branch
  origin/main, commit 7ea9503, 2026-12-04), with the MIMIC-IV predicates (`datasets/MIMIC-IV/predicates.yaml`:
  `coronary_artery_disease`, `hospital_admission`, `hospital_discharge`) inlined in `reference.yaml` (first two
  comment lines). The inlined config gives exactly the rows of MEDS-DEV's own loader on the demo (checked when it was
  inlined). Nothing it computes was changed.
- **MEDS-DEV description:** "All-cause hospital readmission after a hospital stay with a diagnosis of coronary artery
  disease (ICD-10 I25), predicted at discharge. The target window runs from day 1 to day 30 after discharge;
  discharges followed by an admission within the first day are excluded. The source counts only readmissions that
  carry the same diagnosis. A record that ends before the target window is over is labelled negative. Source
  literature: Gupta et al. (2022). An Extensive Data Processing Pipeline for MIMIC-IV."
- **What the task is used for:** Gupta et al. (2022) build disease-specific MIMIC-IV cohorts (heart failure, CKD,
  CAD, COPD) to benchmark models that predict 30-day readmission at discharge, a target for discharge planning and
  follow-up of patients with chronic heart disease.
- **Who wrote what:** written by development-session subagents from the MEDS-DEV definition, on 2026-12-05.
  `reference.yaml` is MEDS-DEV's config, copied unchanged. A first subagent wrote `request.md`, `hidden_spec.yaml`,
  `must_ask.yaml`, `alternatives/`, `timelines.yaml` (patients 9205001-9205014, written from `hidden_spec.yaml`,
  without running the reference) and `mutation_waivers.yaml`, and reached a `check_task` PASS; it ran out of quota
  before writing this file. A second subagent continued: it checked every file against the brief, re-derived the
  expected rows of every patient from `hidden_spec.yaml`, added patient 9205015, replaced one waiver, rewrote the
  other waiver's reason, adjusted aliases, and wrote this file and the tasks entry. `request.md` and `must_ask.yaml`
  are the first subagent's; an independent reviewer later made the `outcome.event` answer name the admission types
  (see Review), and a routing review changed aliases and keys of `hidden_spec.yaml` (see Review: routing of
  question keys).

## Request and must-ask decisions

The request states that coronary artery disease must be coded on the stay itself (not only on an earlier one), that
every such stay is a sample, the 24-hour transfer exclusion and the outcome window (more than 24 hours and at most
30 days after discharge), and the death rule (leave out a stay whose recorded time of death falls during it, at or
before discharge, whatever the discharge location). The stay rule and the transfer exclusion are the CKD task's
must-ask decisions; here they are stated, so this task asks about two other decisions (`must_ask.yaml`). One hidden
answer differs from the common default.

| key | hidden answer | default? | the other answer (`alternatives/`) | changes |
|---|---|---|---|---|
| `codes.coronary_artery_disease` | chronic ischemic heart disease codes only: ICD-10 I25.x, ICD-9 412, 414.x, 429.2; angina and acute coronary syndrome codes (I20-I24, 410, 411, 413) do not count on their own | non-default | the whole ischemic heart disease block: I20-I25 and 410-414 (plus 429.2) | 2 hidden (9205003, 9205004), 4 demo patients (4 more rows) |
| `outcome.event` | any new hospital admission of any type (elective and observation admissions included), for any reason; it need not be for heart disease | default | only a readmission for coronary artery disease: a stay coded with it, discharged (its codes are stamped at discharge) more than 24 hours and at most 30 days after the index discharge | 3 hidden (9205001, 9205005, 9205014), 3 demo patients (3 labels flip) |

- `codes.coronary_artery_disease`: "coronary artery disease" is commonly taken as the ischemic heart disease block
  (ICD-10 I20-I25, ICD-9 410-414). The reference uses the chronic part only: MEDS-DEV's description says ICD-10 I25,
  as does the cited pipeline, and the MIMIC-IV predicate adds the ICD-9 codes that map to I25.
- `outcome.event`: all-cause readmission is the common default. The cited pipeline (Gupta et al., commit 4679a0a)
  counts only readmissions that carry the same diagnosis: it looks for the next admission among the disease's
  admissions, as MEDS-DEV's description notes; MEDS-DEV counts all causes.

## Unstated decisions taken as the common default

- The stay runs from the latest hospital admission at or before the discharge to the discharge.
- The outcome counts admissions of any type (elective and observation admissions included). Since the review, the
  `outcome.event` answer says so; a system that does not ask gets it as the common default.
- No censoring: a patient who dies after the discharge, or whose record ends, within 30 days without a new admission
  is labelled negative (patient 9205013).
- No age criterion (MIMIC-IV has adults only; every hidden patient is an adult). The input window carries no
  constraint.
- `[convention]` patient 9205015: a date-only death, which MIMIC_IV_MEDS records at 00:00 of its date, falls on the
  admission minute of a stay that starts at 00:00; it counts as within the stay, so the stay is left out.

## Demo data and check_task

- Demo (2026-12-05): 70 rows, 15 positive, 33 patients. 73 discharges have a coronary artery disease code on their
  stay; 3 are left out because a death is recorded during the stay. 2 `HOSPITAL_DISCHARGE//DIED` discharges stay in,
  labelled negative, because their death is recorded 20.8 and 23.1 hours after the discharge time; leaving out DIED
  discharges instead would drop them (2 patients). No such discharge is followed by an admission within 24 hours.
- `check_task` (2026-12-05, with the tasks file): PASS, no warnings; 13 mutants, 0 surviving, 2 waived
  (`mutation_waivers.yaml`).
- Disagreements between the reference and the expected rows: none recorded by the first author. The second author
  re-derived the rows of patients 9205001-9205014 from `hidden_spec.yaml` and all agree with the reference; patient
  9205015 was written from `hidden_spec.yaml` and reproduced on its first run.
- Waivers changed: `flip_inclusive:windows.stay.start_inclusive` was waived because "no record puts a death at the
  admission minute". A date-only death can sit there when a stay starts at 00:00 (5 demo admissions do), so the
  waiver was removed and patient 9205015 catches the mutant. The reason of the `gap.start_inclusive` waiver said "a
  same-minute transfer, none in the demo"; the demo has one (outside this cohort), so the reason was rewritten
  (defect 1 below).
- Aliases changed (no change of meaning): `codes.coronary_artery_disease` gained `myocardial_infarction`, `mi`,
  `acs`, `acute_coronary_syndrome` and `angina` (questions about those codes reached no key) and lost `cad_codes`,
  `cad_dx` and `coronary_disease` (still reached through `cad` and shared words); `cohort.exclusion.in_hospital_death`
  gained `dead_at_discharge`. The routing review later moved the acute-code names to their own key (see Review:
  routing of question keys).
- No second reference: MEDS-DEV is the independent definition of the labels.

## Defects and quirks of the reference (kept as written)

1. Same-minute transfers (a discharge and a new admission at the same minute; the demo has one, an internal transfer
   to psychiatry, outside this cohort). The gap starts strictly after the discharge, so such an admission neither
   leaves the discharge out as a transfer nor counts as a readmission, although MEDS-DEV's description and the
   request ("a discharge followed by a new hospital admission within 24 hours is a transfer and is left out") would
   leave the discharge out. The stay window also starts inclusively at the admission, so after such a transfer the
   previous stay's diagnoses (stamped at its discharge, the new stay's admission minute) count for the new stay,
   against "coded on that stay itself". No hidden patient tests either case, because it would test the defect and
   not the stated rule; the `gap.start_inclusive` mutant is waived for this reason.
2. Deaths during the stay are found by the recorded time of death, not by the discharge location (the request
   states it). The cited pipeline uses the discharge's in-hospital death flag.
3. ICD-9 429.2 ("cardiovascular disease, unspecified") is in the code set because it maps to I25 in the ICD-9 to
   ICD-10 mapping, although it does not name coronary disease; it does not occur in the demo.

## Review

Independent review on 2026-12-05 by a development-session subagent that did not write this task (brief
`BRIEF_REVIEW.md`).

What was checked:
- Every line of `reference.yaml` (still identical to the inlined MEDS-DEV config) against the request, the two
  must-ask notes and the defaults listed above. Every label-changing behaviour is stated, must-ask, or a common
  default. Hidden-spec values match what the reference computes. The rows of all 15 patients follow from
  `hidden_spec.yaml`.
- The reference on the demo (`aces_runner`): 70 rows, 15 positive, 33 patients, as stated. The demo counts in this
  file were recomputed: 73 CAD discharges, 3 with a death during the stay, and 2 DIED discharges kept.
- The independent check: a config written from the request and the two must-ask notes alone, triggered on the
  admission with the stay running to the next discharge, gives exactly the reference's rows on the demo and on every
  hidden patient.
- The alternatives. The code set changes 9205003 and 9205004, and the outcome changes 9205001, 9205005 and 9205014.
  Each of these patients probes its decision.
- The request leaves both decisions open. It names neither a code range nor the cause or type of the readmission.
  Both decisions really differ in published definitions. "Coronary artery disease" is commonly coded as the whole
  I20-I25 / 410-414 block. The cited pipeline (Gupta et al., commit 4679a0a) labels a readmission only among the
  disease's own admissions (its disease filter runs before the readmission label), while MEDS-DEV counts all causes.
  So the non-default and default marks are right.

What was changed:
- `hidden_spec.yaml`, the `outcome.event` note, and the `must_ask.yaml` answer. Both now say "of any type (elective
  and observation admissions included)". 7 of the 15 demo positives come only from observation readmissions and
  1 only from an elective one. The earlier sentence ("any new hospital admission ..., whatever the reason") answered
  the cause, but not whether an observation stay counts. The value, the alternative and the must-ask list are
  unchanged, so `changed_after_first_pass` stays `unchanged`.

What was checked and kept:
- The `gap.start_inclusive` waiver (same-minute transfer). The reason is true, as in `md_readm_ckd_30d`: a scratch
  same-minute transfer keeps the discharge under the reference, against the request's transfer rule. None of the
  73 CAD discharges in the demo has an admission at its minute.
- [Replaced by the routing review, which moved the acute-code names to `codes.acute_coronary_syndrome`.]
  `codes.coronary_artery_disease` keeps its 10 aliases, more than the guide's four to eight. Each leads to its own
  key, and the MI, ACS and angina names send questions about those codes to the decision that settles them.
- `check_task` after the review, run on all group folders with the tasks file: PASS, no warnings. 13 mutants,
  0 surviving, 2 waived.

## Review: routing of question keys

Second review pass on 2026-12-05 by a development-session subagent, acting on a verifier's report (brief
`BRIEF_REVIEW.md`), with the method of `md_readm_icu_same_stay` (see its section of the same name). Only
`hidden_spec.yaml` changed: aliases, three added keys, the order of the keys and one reworded note. No value changed,
and the request, `must_ask.yaml`, `reference.yaml`, the patients and the alternatives are unchanged, so
`changed_after_first_pass` stays `unchanged`.

What was wrong:
1. Code-set questions reached no key: `codes.coronary_atherosclerosis`, `codes.atherosclerosis`, `codes.ami`,
   `codes.stemi` and `codes.nstemi`.
2. Outcome questions filed under a code set or an exclusion (`codes.readmission`, `codes.readmission_diagnosis`,
   `cohort.exclusion.planned_readmission`, `cohort.exclusion.non_cardiac_readmission`) reached no key, and
   `codes.cad_readmission` got the code-set sentence.
3. The `cohort.trigger` note said "Every hospital stay is a sample", although only stays coded with coronary artery
   disease are samples.

What was changed in `hidden_spec.yaml`:
1. The `cohort.trigger` note now reads "Every qualifying hospital stay is a sample, and the prediction is made when the
   patient is discharged."
2. `codes.coronary_artery_disease` has 8 word-stem aliases (`cad`, `chd`, `ihd`, `ashd`, `coronary`, `ischem`,
   `ischaem`, `atherosclero`). The names of the acute codes moved to the added key `codes.acute_coronary_syndrome`
   (`acs`, `infarction`, `mi`, `ami`, `stemi`, `angina`, `heart_attack`), which carries the code-set sentence
   ("Same decision as codes.coronary_artery_disease"). This replaces the first review's choice of 10 aliases on one
   key; the guide asks for four to eight.
3. Two added keys carry the outcome sentence ("Same decision as outcome.event"): `codes.readmission` (`readmit`,
   `rehospitalization`, `outcome`, `hospital_admission`, `admission_type`, `new_admission`) and
   `cohort.exclusion.planned_readmission` (`elective_readmission`, `observation_readmission`, `non_cardiac`,
   `unrelated`, `readmission_for`, ...).
4. The keys of each family are written in priority order, with a comment in the file. `codes.readmission` comes before
   the coronary code keys, so `codes.cad_readmission` and `codes.coronary_readmission` reach the outcome sentence.

How it was tested (ok / another decision / no key; controls are names about stated decisions, such as the transfer
exclusion, the death rule or the index stay, which must not reach a must-ask sentence):

| names | before | after |
|---|---|---|
| code set, 49 | 37 / 0 / 12 | 47 / 0 / 2 |
| outcome event, 26 | 1 / 1 / 24 | 26 / 0 / 0 |
| controls, 27: reach a must-ask sentence | 0 | 0 |
| generated code set, 192 | 112 / 0 / 80 | 189 / 0 / 3 |
| generated outcome event, 40 | 0 / 3 / 37 | 40 / 0 / 0 |

Still reaching no key: `codes.i25` and `codes.icd10_i25` (a bare ICD code), and `codes.mi_icd_codes`,
`codes.mi_diagnosis_codes` and `codes.mi_code_set` (`mi` is too short to match inside a longer name). `check_task`
after this review, run on all group folders with the tasks file: PASS, no warnings. It lists the added keys under
their must-ask decisions. 13 mutants, 0 surviving, 2 waived. The ACES log lines "Window offset for start + 0d is
zero" and "No valid rows found" come from the mutant that shortens the 1-day gap to 0 days.
