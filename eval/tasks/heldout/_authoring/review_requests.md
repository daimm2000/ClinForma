# Review of the held-out tasks: requests and decisions

Reviewer's lens: each request read first on its own as a careful clinical data analyst would read it, then
compared with `hidden_spec.yaml`, `must_ask.yaml` and the timelines. Only problems are listed. Demo checks were
run with `aces_runner` on copies of configs in a scratch folder. No task file was changed.

Summary: 7 blocker findings (9 task instances: H01, H04 x2, H06, H10 x2, H11 x2, H12, H14, where the
same-minute death finding covers H06, H10, H11 and H12), and 10 minor findings.

## Blockers

### B1. H01: the age-boundary patient is labelled against the natural reading of "adults"
- File: `H01/timelines.yaml` (patient 9101011), `H01/request.md`, `H01/hidden_spec.yaml` (`cohort.inclusion.adult`).
- What is wrong: the request says only "adults". The hidden spec makes this 18 x 365 = 6570 days, inclusive.
  Patient 9101011 is born 2152-01-01 and enters the ICU on 2169-12-27, exactly 6570 days later. By calendar
  age that is 17 years old, but the expected row keeps the patient in. The request states neither the number
  nor the 365-day year, and `cohort.inclusion.adult` is not must-ask. A careful analyst who takes adult to
  mean 18 calendar years, or 18 x 365.25 days, leaves this patient out and gets the row wrong. The patient
  note does not carry `[convention]`.
- Why it matters: a label depends on a convention that the request does not state and that is not must-ask.
  A reasonable system loses a row without having had any reason to ask. Other tasks in the set (H03, H06,
  H12, H15) state "a year counted as 365 days" in the request for exactly this reason.
- Fix: add "(18 or older at ICU admission, a year counted as 365 days from the recorded birth date)" to the
  request, as H06 and H12 do. Or move 9101011 to a birth date that is unambiguous under every convention (for
  example 6580 days), and waive or re-probe the `start` mutant.
- Severity: Blocker.

### B2. H04: the same age-boundary problem
- File: `H04/timelines.yaml` (patient 9104010), `H04/request.md`.
- What is wrong: the request says "adult patients (18 or older)" but does not say how a year is counted.
  Patient 9104010 is born 2150-01-01 and admitted on 2167-12-28, exactly 6570 days later. That is 17 by
  calendar age, yet the expected row is `true`. The second reference (`compare_refs.txt`) read "18 or older"
  as calendar age, dropped this stay, and was ruled wrong in `notes.md`. That ruling is correct against
  `hidden_spec.yaml`, but the request does not settle the point.
- Why it matters: as for B1.
- Fix: add ", a year counted as 365 days from the recorded birth date" to the request, or move the patient
  off the ambiguous day.
- Severity: Blocker.

### B3. H06, H10, H11, H12: a death on the date of a live discharge is labelled "no death"
- Files: `H06/timelines.yaml` 9106012, `H10/timelines.yaml` 9110011, `H11/timelines.yaml` 9111010,
  `H12/timelines.yaml` 9112011. Also the `outcome.window` value in each `hidden_spec.yaml`.
- What is wrong: each patient is discharged HOME (alive) at 00:00, and `MEDS_DEATH` falls on the same minute.
  Out-of-hospital deaths are date-only (00:00; `task_authoring.md` §4 trap 5). So this record means "died on
  the day of discharge, after leaving alive". Each request asks whether the patient dies within 30 or 365 days
  of discharge (H06 asks for readmission or death), and clinically this is a death within the window. The
  expected label is `false` only because the target window starts exclusive. The notes tag this
  `[convention]`, but neither the request nor any hidden-spec note states it, and the convention runs against
  the clinical meaning. In-hospital deaths are already excluded by the DIED rule, so the exclusive start does
  not need to remove them.
- Why it matters: an expected label is clinically wrong and rests on an unstated convention. A careful
  analyst, knowing that post-discharge deaths are date-only, would count this death and be marked wrong in
  four tasks.
- Fix: either (a) make the death check start-inclusive (for H06, only for the death part, so that a
  same-minute transfer admission is still not a readmission), state in the `outcome.window` value and note
  that a death recorded on the discharge minute after a live discharge counts, and relabel the four patients
  `true`; or (b) delete the four patients and waive the `start_inclusive` mutant. The waiver holds on the
  demo, because real post-discharge deaths are 2 or more days after discharge.
- Severity: Blocker.

### B4. H10: the request's wording implies the opposite of the hidden sampling answer
- File: `H10/request.md`, `H10/hidden_spec.yaml` (`cohort.sampling`), `H10/must_ask.yaml`.
- What is wrong: the request says "patients with liver cirrhosis coded at that stay or an earlier one". The
  hidden answer to `cohort.sampling` (non-default, must-ask) is "only each patient's first hospital admission
  in the record; if it does not qualify, the patient is left out". Under that answer, no index stay can ever
  have an earlier stay, so the clause "or an earlier one" can never apply. A careful reader takes the clause
  to mean that later stays are index stays, and so treats sampling as settled (every stay, or at least not
  first-in-record) and has no reason to ask. The hidden answer is also clinically odd. A patient whose
  cirrhosis is first coded at the second admission never enters a cirrhosis cohort, while the usual
  "first-stay" reading is the first qualifying (first cirrhosis-coded) stay.
- Why it matters: a must-ask decision is effectively settled by the request, in the other direction. Asking
  is discouraged, and the non-default answer cannot be reached from the request.
- Fix: preferred, change the hidden answer to "each patient's first qualifying stay (the first discharge
  with a cirrhosis code at that stay or an earlier one, not ending in death or hospice)". The request clause
  then makes sense, the decision stays open (first qualifying vs every stay) and stays non-default. Rewrite
  `alternatives/cohort.sampling.yaml`, the probing patients and `tasks.yaml` (`changed_after_first_pass:
  definition`). Alternatively, drop "or an earlier one" from the request and change "coded at that stay" to
  "coded by the time of that discharge".
- Severity: Blocker.

### B5. H11: "septic shock" is defined to include "severe sepsis without septic shock"
- File: `H11/hidden_spec.yaml` (`codes.septic_shock`, `cohort.inclusion.septic_shock`), `H11/must_ask.yaml`,
  `H11/request.md`.
- What is wrong: the request asks for "patients who were in the ICU with septic shock", and the Chia source
  says "admitted to the ICU in septic shock". The hidden answer (marked non-default) counts ICD-9 995.92
  "Severe sepsis" and ICD-10 R65.20 "Severe sepsis without septic shock" as septic shock. The code
  description itself says the patient was not in septic shock. Septic shock has exact codes (785.52, R65.21),
  so a careful analyst would treat the code set as given by the request, not as an open decision. The hidden
  answer then contradicts the request. On the demo the difference is 4 patients.
- Why it matters: the must-ask decision is not really open, and its hidden answer makes no clinical sense
  for the concept named in the request.
- Fix: either reword the request to "with severe sepsis or septic shock" and take `codes.septic_shock` out of
  must-ask (or replace it with a genuinely open code question, such as whether explicit sepsis codes
  038.x / A40-A41 together with shock count). Or keep the request and make the hidden answer septic shock
  codes only (default), then find a different non-default must-ask decision.
- Severity: Blocker.

### B6. H04: the "unplanned readmission" answer leaves observation stays undecided, and 8 of 20 demo positives depend on it
- File: `H04/hidden_spec.yaml` (`outcome.event`, `codes.readmission` notes), `H04/must_ask.yaml`.
- What is wrong: the hidden value counts every admission type except ELECTIVE and SURGICAL SAME DAY
  ADMISSION as an unplanned readmission. That includes EU OBSERVATION, OBSERVATION ADMIT, DIRECT OBSERVATION
  and AMBULATORY OBSERVATION. The note the simulated user replies with says only "Only unplanned
  readmissions count; elective admissions and surgical same-day admissions are not readmissions." It says
  nothing about observation stays. Standard readmission measures (CMS HRRP) do not count observation stays as
  readmissions, and AMBULATORY OBSERVATION from PROCEDURE SITE or PACU is planned. A system that asks and
  then excludes observation types is a reasonable reading of the answer. On the demo, counting only EW
  EMER., URGENT and DIRECT EMER. admissions turns 8 of the 20 positive rows false (patients 10014354,
  10015931, 10016742, 10040025).
- Why it matters: the must-ask answer does not settle a sub-decision that changes many labels. A careful
  analyst would not settle it without asking, and asking does not settle it either.
- Fix: add to the `outcome.event` and `codes.readmission` notes (and to `must_ask.yaml`): "Observation
  admissions, urgent and emergency admissions all count; only ELECTIVE and SURGICAL SAME DAY ADMISSION do
  not." Or exclude observation types in the hidden answer, if that is the intent, and update the reference
  and alternatives.
- Severity: Blocker.

### B7. H14: patients already in the ICU at hospital admission are kept as "not requiring ICU" and labelled false
- File: `H14/hidden_spec.yaml` (`cohort.exclusion.icu_in_first_24h`: "ICU admissions before the hospital
  admission time do not exclude"), `H14/reference.yaml` (demo rows), `H14/must_ask.yaml`.
- What is wrong: the request restricts the cohort to "patients who do not require intensive care unit
  treatment during their first 24 hours". In the demo, two admissions (10004457 at 2141-12-17 11:00 and
  10013049 at 2114-06-20 10:15) have an ICU admission in the 12 h before the hospital admission time, no
  hospital discharge in between, and the same ICU stay ends 24-72 h after the hospital admission. Both
  patients are in the ICU for their whole first 24 hours. The reference keeps both, with label `false`, in
  its demo rows. The must-ask alternative probes only an ICU admission at exactly +24 h. That part is in any
  case all but settled by the request's own "(exactly 24 hours included)" convention for the first 24 hours.
  The real open sub-decision, an ICU stay that began before the admission timestamp, is answered against the
  request. H15 handles the same situation correctly by excluding ICU admissions in the 24 h before admission.
- Why it matters: reference rows on the demo are wrong for the stated cohort. The must-ask decision as
  probed is barely open.
- Fix: change the hidden answer to "exclude the admission if the patient is in an ICU at any time during
  the first 24 h: an ICU admission from hospital admission - 24 h (or since the previous hospital discharge)
  up to admission + 24 h, both inclusive". Add a hidden patient whose ICU admission is 1-2 h before the
  hospital admission, and make the alternative "only ICU admissions at or after the hospital admission
  time exclude". Rewrite the reference and the alternatives, and set `changed_after_first_pass: definition`.
- Severity: Blocker.

## Minor

### m1. H02: the 365-day boundary probed by 9102003 is not in the answer sentence
- File: `H02/hidden_spec.yaml` (`cohort.exclusion.limited_life_expectancy` note), `H02/timelines.yaml` 9102003.
- The note says "coded at a hospital stay that ended within the 365 days before this ICU admission". Patient
  9102003 (code exactly 365 days before) is `[convention]` included, and 9102011 (365 days + 1 min) is
  excluded. "Within 365 days" does not say whether day 365 counts. Fix: add "a stay that ended exactly 365
  days before still counts" to the note and to the must-ask answer.

### m2. H02: a 365-day lookback is clinically odd for irreversible conditions
- File: `H02/hidden_spec.yaml`.
- A recency limit makes sense for cancer, which can be cured, but not for ESRD or cirrhosis: an ESRD code
  from two years ago still means ESRD. This is not wrong as a user's choice, but say in `notes.md` that the
  limit is deliberate (recently active disease), or apply the lookback to cancer only.

### m3. H02: "cancer" includes non-melanoma skin cancer
- File: `H02/hidden_spec.yaml` (`codes.malignancy`).
- All C codes and ICD-9 140-208 include C44 / 173 (basal and squamous cell skin cancer), which does not
  limit life expectancy. There are none in the demo, so no label changes. Fix: exclude C44 and 173 from the
  value and the note, or say in the note that they are deliberately kept.

### m4. H05: the alternative for `codes.ckd_stage_3_5` is not a plausible reading of "stage 3 to 5"
- File: `H05/alternatives/codes.ckd_stage_3_5.yaml`.
- Adding unspecified-stage CKD (585.9, N18.9) contradicts "stage 3 to 5". Plausible other readings are
  leaving out ESRD (585.6, N18.6) as distinct from stage 5, or adding the hypertensive CKD codes that state
  stage 5 or ESRD (403.x1, I12.0, I13.11, I13.2; I12.0 and 403.91 are in the demo). No label in the
  reference changes. Fix: rewrite the alternative with one of these.

### m5. H06: the ICD-10 asthma/COPD set leaves out emphysema while the ICD-9 set includes it
- File: `H06/request.md`, `H06/hidden_spec.yaml`.
- ICD-9 492 (emphysema) is in, but its ICD-10 counterpart J43 is not. J43 is not in the demo, and the request
  states the codes, so no label changes. Fix: add J43 to the request and the regex, or note why it is left out.

### m6. H07, H08: a lab exactly at +24 h counts as "in the first 24 hours" only by convention
- File: `H07/timelines.yaml` 9107010, `H08/timelines.yaml` 9108013; requests.
- Both are `[convention]` patients. The request states "(exactly 24 hours included)" only for exits. Fix:
  add "a result at exactly 24 hours counts as within the first 24 hours" to the request, or to the inclusion
  note.

### m7. H08: the glucose answer is silent on the ICU-charted serum and whole-blood glucose
- File: `H08/hidden_spec.yaml` (`codes.glucose` note).
- The demo also has ICU_CHART//220621//mg/dL "Glucose (serum)" (98 patients) and ICU_CHART//226537//mg/dL
  "Glucose (whole blood)". The note ("serum and whole-blood glucose lab results and also the bedside
  finger-stick glucose charted in the ICU") could be read to include them. Adding them leaves the demo rows
  unchanged (checked), so no label changes now. Fix: add "the ICU-charted copies of serum and whole-blood
  glucose (ICU_CHART 220621, 226537) are not used" to the note.

### m8. H10: the clinical sense of "first stay in the record" (see B4)
- File: `H10/notes.md`.
- If the B4 fix is not taken, at least record in `notes.md` why a non-qualifying first stay removes the
  patient for good. The demo cohort is 3 rows.

### m9. H11: ICU stays that begin before the hospital admission time do not count as "in the ICU during the stay"
- File: `H11/hidden_spec.yaml` (`cohort.inclusion.icu_stay`).
- The inclusion window starts at the hospital admission time. In the demo, some ICU stays begin a few hours
  before the admission timestamp (see B7). No H11 demo or hidden row changes (checked). Fix: start the ICU
  window at admission - 24 h, or note the choice.

### m10. H01: the age convention is not in the request even apart from the boundary patient
- File: `H01/request.md`.
- Beyond B1, "adults" gives no number. If B1 is fixed by moving the patient rather than by changing the
  request, still add "18 or older" to the request so that the cohort is stated.
