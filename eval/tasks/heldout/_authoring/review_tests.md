# Review of the hidden patients and checks (H01-H15)

Lens: hidden patients, expected labels, `check_task` results, warnings and mutation waivers. Only problems
are listed. The appendix records what was checked and found in order.

Re-run on 2026-12-04: `check_task H*/ --tasks tasks.yaml` gives output identical to `check_after.txt`
(PASS for all 15 tasks and for `tasks.yaml`, 0 surviving mutants). The only check warning left (H08,
single label value on the demo data) is explained in `H08/notes.md`. The three `compare_refs` differences
(H04 9104010, H06 9106006, H13 three demo patients and 9113010) are settled in the notes, and I agree with
how they were settled.

Result: **1 blocker (present in 4 tasks), 7 minor.**

---

## Blocker

### B1. A death on the day of a live discharge is labelled "no death" (H06, H10, H11, H12)

- **Files:** `H06/timelines.yaml` (9106012), `H10/timelines.yaml` (9110011), `H11/timelines.yaml`
  (9111010), `H12/timelines.yaml` (9112011); the `outcome.window` value in each `hidden_spec.yaml`;
  `windows.target.start_inclusive: False` in each `reference.yaml`.
- **What is wrong:** each patient is discharged **home** (alive) at 00:00, and `MEDS_DEATH` has the same
  minute. The expected label is `false`, tagged `[convention]` ("a death stamped at the discharge minute is
  not after discharge", AUTHORING_LOG). But out-of-hospital deaths in this data are date-only at 00:00
  (task_authoring.md §4, trap 5). The record therefore says the patient died on the day of discharge,
  after leaving the hospital alive. That is a death within 30 days (H06, H11) or 365 days (H10, H12) of
  discharge, so the correct label is `true`. Both request.md ("dies within 365 days of the discharge time",
  H12) and the hidden notes describe a death after discharge, and this patient's death is after discharge.
  The exclusive start was meant to keep in-hospital deaths out, but `died_in_hospital` already excludes
  those stays.
- **Why it matters:** these are the only hidden patients that kill `flip_inclusive:windows.target.start_inclusive`
  in these four tasks. A system that writes the clinically correct inclusive start fails a hidden row on
  each of the four tasks. A system that copies the arbitrary exclusive start is rewarded. Three of the four
  tasks are must-ask post-discharge mortality tasks, and this patient sits on their main outcome boundary.
- **Fix:** in each of the four tasks:
  1. Make the window start inclusive for a death record: change the `outcome.window` value to "From the
     index discharge (inclusive: a death record stamped at the discharge minute of a live discharge counts,
     since out-of-hospital deaths are date-only) to discharge + N days".
  2. Set `windows.target.start_inclusive: True` in `reference.yaml`.
  3. Set the patient's expected label to `true`, and keep `[convention]` if you wish.
  4. Rewrite the files in `alternatives/` from the new reference, re-run `second_reference --force` and
     `compare_refs`, and set `changed_after_first_pass: definition` for H06, H10, H11 and H12 in
     `tasks.yaml`.

  I tried steps 2 and 3 on scratch copies. All four tasks PASS, the demo rows are unchanged
  (H06 83/25, H10 3/2, H11 12/1, H12 14/3), and 0 mutants survive. In H06, an inclusive start also counts
  an admission stamped at the discharge minute as a readmission. That is acceptable, and that case is
  already muddied by ACES trap 2.
- **Severity:** Blocker. The expected label is wrong.

---

## Minor

### M1. The waiver for `drop_has ... hospital_discharge` is unsound in H02 and H09, and its reason is wrong in H01

- **Files:** `H02/mutation_waivers.yaml`, `H09/mutation_waivers.yaml`, `H01/mutation_waivers.yaml`
  (`drop_has:windows.first_24h.has.hospital_discharge` / `...early_exit.has.hospital_discharge` /
  `...first_24h.has.hosp_discharge`).
- **What is wrong:** the reason says that a hospital discharge in the first 24 h always comes with an ICU
  discharge or a death at or before it. That is false for an in-ICU death whose `HOSPITAL_DISCHARGE//DIED`
  falls before the ICU discharge and whose `MEDS_DEATH` is stamped 21-23 h later. Both patterns are in the
  data (trap 5), and the authors' own patients 9102001 and 9102007 already have DIED before
  ICU_DISCHARGE. I tested a patient on scratch copies: DIED at ICU+23 h 50, ICU discharge at +24 h 15,
  MEDS_DEATH 22 h after DIED, expected `[]`.
  - H02 and H09: the reference gives `[]`, and the mutant keeps the stay with label false. The mutant is
    killed, so it does change a label on realistic data.
  - H01: the mutant still survives, but only because the outcome window needs a later hospital discharge
    that never comes. The waiver's conclusion holds there, but its stated reason is wrong.
- **Why it matters:** a system that leaves out the hospital-discharge exit (and relies on the ICU
  discharge and the death record) is not caught in H02 or H09. The reference itself is right.
- **Fix:** in H02 and H09, add that patient (expected `[]`, probes `cohort.exclusion.early_exit`) and
  delete the waiver. In H01, rewrite the reason: "after a DIED discharge the outcome window (to the next
  hospital discharge) never closes, so the sample is dropped either way".
- **Severity:** Minor. No label changes.

### M2. The waivers for a start-of-window flag concede a realistic case (H01, H02, H03, H08, H09, H13; H04, H05)

- **Files:** the `flip_inclusive:windows.first_24h|early_exit|early.start_inclusive` waivers in H01, H02,
  H03, H08, H09 and H13; the `flip_inclusive:windows.target.start_inclusive` waivers in H04 and H05.
- **What is wrong:** the guide allows a waiver only when the mutant "cannot change any label in realistic
  data". These reasons say instead that the case is a back-to-back transfer (an earlier stay's discharge, or
  a readmission, at the same minute) and that "the hidden spec's intent does not depend on that case".
  Such transfers do occur in MIMIC.
  - In H03 and H08 (hospital-admission trigger), the reference and the literal `cohort.exclusion.early_exit`
    value exclude an admission whose *previous* stay was discharged at the same minute. The request means
    something else ("admissions where the patient dies or is discharged within the first 24 hours").
- **Why it matters:** no hidden or demo patient is affected today. The waivers hide a gap between the
  literal value and the intent.
- **Fix:** state the case in `hidden_spec.yaml` ("a discharge of an earlier stay stamped at the trigger
  minute does not count") and either add one patient or keep the waiver with an honest reason. At minimum,
  reword the reasons so they do not claim the case is unrealistic.
- **Severity:** Minor.

### M3. Patients that could not occur: admitted at the minute of birth with an adult chronic disease

- **Files:** `H04/timelines.yaml` 9104012 (type 2 diabetes), `H06/timelines.yaml` 9106010 (COPD),
  `H12/timelines.yaml` 9112010 (ESRD), `H15/timelines.yaml` 9115009.
- **What is wrong:** the guide says "Do not add a patient that could not occur". MIMIC-IV has no minors,
  and a newborn coded with T2D, COPD or ESRD is not clinically possible. These patients only kill the
  age window's `end_inclusive` mutant. H01 and H03 waive the same mutant instead, with a sound reason (a
  birth at the trigger minute cannot co-exist with the criterion).
- **Why it matters:** the set is inconsistent, and it contains hidden rows that rest on impossible records.
  The labels are right.
- **Fix:** remove the four patients and waive `flip_inclusive:windows.adult.end_inclusive` (H15:
  `windows.older_than_18.end_inclusive`) with the H01 reason.
- **Severity:** Minor.

### M4. H02 `codes.end_stage_liver_disease`: no patient for the narrower reading

- **Files:** `H02/timelines.yaml`, `H02/alternatives/codes.end_stage_liver_disease.yaml`.
- **What is wrong:** the alternative tests only the broader reading (adding acute hepatic failure and
  portal hypertension; 9102004). For "end-stage liver disease" as a reason for limited life expectancy,
  an equally plausible reading is the narrower one: decompensated cirrhosis only, not compensated
  cirrhosis. The hidden answer counts all cirrhosis codes. The only cirrhosis patient, 9102005, has K70.31
  (with ascites, so decompensated), which is excluded under both readings.
- **Why it matters:** a system that uses the narrower definition without asking is not caught on any
  hidden patient.
- **Fix:** add a patient with only compensated cirrhosis (K74.60 or 571.5) coded within 365 days, who dies
  in the ICU. Expected `[]`; probes `codes.end_stage_liver_disease`.
- **Severity:** Minor.

### M5. H14 `cohort.exclusion.icu_in_first_24h` rests on one exact-minute patient, and the request settles it by analogy

- **Files:** `H14/must_ask.yaml`, `H14/timelines.yaml` 9114005, `H14/notes.md`.
- **What is wrong:** the other answer changes only 9114005 (ICU admission at exactly +24 h) and 0 demo
  patients. The same request already says, for the same first 24 hours, "(exactly 24 hours included)".
  A careful analyst would carry that over without asking.
- **Why it matters:** the decision is open only in a hair-splitting sense, so it adds a must-ask decision
  that asking almost never pays off on.
- **Fix:** say in `notes.md` why it counts as open, or take it out of `must_ask.yaml` and `tasks.yaml`
  (a `definition` change).
- **Severity:** Minor.

### M6. H11 `outcome.boundary` changes a label only for a discharge at exactly midnight

- **Files:** `H11/notes.md`, `H11/timelines.yaml` 9111004.
- **What is wrong:** deaths are date-only (00:00). For any discharge that is not at 00:00, "exactly 30
  days to the minute" never coincides with a death record. The other answer therefore changes only
  9111004, discharged at 00:00, and 0 demo patients. The question an analyst actually faces, whether a
  death dated on calendar day 30 counts, gives the same label under both answers.
- **Why it matters:** the decision is close to immaterial on real data. The hidden patient that carries
  it is legitimate but rare.
- **Fix:** add a note to `H11/notes.md`. Optionally reword the hidden note so it speaks of calendar day 30.
- **Severity:** Minor.

### M7. H10: the request presupposes earlier stays, but the hidden sampling uses only the first stay

- **Files:** `H10/request.md` ("cirrhosis coded at that stay or an earlier one"), `H10/hidden_spec.yaml`
  `cohort.sampling`.
- **What is wrong:** under the hidden answer (first hospital stay in the record only), "an earlier one"
  can never exist. The request and the simulated user's answer are therefore mildly inconsistent.
- **Why it matters:** no label changes. A system may find the user self-contradictory.
- **Fix:** drop "or an earlier one", or reword it as "coded at that stay".
- **Severity:** Minor.

---

## Appendix: checked and found in order

**Must-ask decisions and the hidden patients whose rows change under the other answer** (worked out by
hand, and matching `check_after.txt`):

| Task | Must-ask key | Hidden patients that change |
|---|---|---|
| H01 | outcome.event | 9101003 |
| H01 | codes.heart_failure | 9101001 |
| H01 | cohort.sampling | 9101005 |
| H02 | cohort.exclusion.limited_life_expectancy | 9102001, 9102011 |
| H02 | codes.end_stage_liver_disease | 9102004 (see M4) |
| H04 | outcome.event | 9104001, 9104007 |
| H04 | outcome.censoring | 9104005 |
| H05 | codes.ckd_stage_3_5 | 9105003 |
| H05 | outcome.boundary | 9105001 |
| H05 | cohort.inclusion.ckd_stage_3_5 | 9105001, 9105002, 9105005, 9105006, 9105007, 9105009 |
| H07 | codes.potassium.threshold | 9107002 |
| H07 | outcome.censoring | 9107006 |
| H08 | codes.glucose | 9108001, 9108004, 9108008 |
| H08 | codes.glucose.threshold | 9108002 |
| H08 | cohort.inclusion.glucose_range | 9108005, 9108006 |
| H10 | cohort.sampling | 9110001, 9110002 |
| H10 | cohort.exclusion.hospice | 9110003, 9110009 |
| H10 | codes.cirrhosis | 9110006 |
| H11 | codes.septic_shock | 9111001, 9111002 |
| H11 | outcome.boundary | 9111004 (see M6) |
| H13 | outcome.censoring | 9113003, 9113004, 9113009 |
| H13 | outcome.boundary | 9113001 |
| H14 | codes.icu_admission | 9114002, 9114003 |
| H14 | outcome.censoring | 9114008 |
| H14 | cohort.exclusion.icu_in_first_24h | 9114005 (see M5) |

**Three patients nearest a window boundary per task.** For each one I computed the expected rows from
`hidden_spec.yaml` and compared them with `timelines.yaml`. Day counts include leap years (2152, 2156,
2160, 2164 and 2168 are leap years; 2100, 2169, 2170 and 2171 are not).

| Task | Patients | Result |
|---|---|---|
| H01 | 9101006, 9101009, 9101011 | agree |
| H02 | 9102003, 9102011, 9102009 | agree |
| H03 | 9103001, 9103002, 9103006 | agree |
| H04 | 9104003, 9104004, 9104010 | agree |
| H05 | 9105001, 9105002, 9105005 | agree |
| H06 | 9106001, 9106002, 9106012 | 9106012 is wrong (B1) |
| H07 | 9107007, 9107013, 9107008 | agree |
| H08 | 9108008, 9108015, 9108009 | agree |
| H09 | 9109004, 9109013, 9109006 | agree |
| H10 | 9110004, 9110005, 9110011 | 9110011 is wrong (B1) |
| H11 | 9111004, 9111005, 9111010 | 9111010 is wrong (B1) |
| H12 | 9112003, 9112004, 9112011 | 9112011 is wrong (B1) |
| H13 | 9113001, 9113002, 9113008 | agree |
| H14 | 9114006, 9114007, 9114005 | agree |
| H15 | 9115001, 9115002, 9115005 | agree |

The waivers not named in M1-M3 are sound: an `input.end_inclusive` flag that moves no row; an
outcome-start flag whose event is already excluded by an inclusive inclusion or exclusion window (H08,
H09, H14, H15, and H01-H03 via early exit); a diagnosis at the trigger minute that implies an excluding
discharge; a birth at the trigger minute; and the H13 `before_discharge_72h` flags.
