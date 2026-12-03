# hf_readmission_30d (dev task)

- Split: dev (development only). Also the demo scenario ("Predict 30-day readmission among adults with heart failure.").
- Source: hand-made (brief §5.2); eligibility wording modelled on common heart-failure readmission cohorts.
- Underspecified: `request.md` leaves out three label-changing decisions (`must_ask.yaml`): the heart-failure code set,
  the day-30 boundary, and what happens when the patient dies within 30 days.
- Authors: hidden spec, reference and timelines written by the development session (Claude Code) on 2026-12-03 and
  reconciled with `check_task`. Dev tasks do not need the held-out independence procedure.
- Hidden answers that differ from a common default: the code set excludes hypertensive heart disease codes
  (I11.0, I13.x); deaths within 30 days are excluded rather than labelled negative.
- A same-minute transfer patient (admission at the minute of the previous discharge) was dropped on 2026-12-03:
  ACES pairs both admissions with the same discharge and emits two rows at that minute, so the expected rows
  cannot be written down. Patient 9000114 (born at the admission minute) pins the inclusive end of the age window.
- Equivalent mutants are waived in `mutation_waivers.yaml` with reasons.
