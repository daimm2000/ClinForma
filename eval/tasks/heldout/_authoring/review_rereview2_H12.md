# Re-review 2: H12 (post-discharge 1-year mortality, ESRD / CKD stage 5; fully specified)

Lenses: (1) the request and its decisions, read as a clinical data analyst; (2) the hidden patients and the checks.

Result: 0 blockers, 2 minor.

## What was checked and found sound (no finding)

- Request read alone: it settles trigger (every hospital stay), sampling (every stay), prediction time (discharge),
  age rule (18 x 365 days from the recorded birth, at admission), the ESRD code set and its time range (this stay or an
  earlier one), the in-hospital-death exclusion with hospice kept, the outcome (death), the window (365 days from the
  discharge time), its start (death at the discharge time counts), its end (day 365 counts) and censoring (survivors).
  Every field of hidden_spec.yaml is stated in request.md; must_ask.yaml is [] as it should be. No decision is open.
- Codes: 585.5 (CKD stage V), 585.6, N18.5, N18.6 (ESRD) are the right codes for the Chia criterion
  `NCT01228279_inc:2`; the regex matches exactly those; three of them occur in the demo (N186, 5856, 5855).
- reference.yaml matches hidden_spec.yaml on every window; reference_g.yaml is equivalent (compare_refs: SAME).
- Boundary patients worked by hand from hidden_spec.yaml, all agree with timelines.yaml:
  - 9112003, second stay: discharged 2170-03-05 00:00; death 2171-03-05 00:00 = exactly 365 days (2171 is not a leap
    year) -> true. First stay: ESRD coded there; death far beyond 365 days -> false.
  - 9112004: discharged 2170-03-05 00:00; death 2171-03-06 00:00 = 366 days -> false.
  - 9112011: live discharge 00:00, death at the same minute -> true (window start inclusive, stated in the request).
  - 9112005 / 9112006: 2150-01-01 + 6570 days = 2167-12-28 00:00 (leap days 2152, 2156, 2160, 2164): admission at that
    minute is adult (row, false); admission one minute earlier is excluded ([]).
- Other patients (9112001 hospice true, 9112002 N18.4 [], 9112007 died in hospital [], 9112008 I12.0 [], 9112009 death
  at 400 days false, 9112012 record ends early false, 9112013 ESRD only from the second stay) also agree.
- check_task H12 rerun now: PASS, no warnings; demo 14 rows, 3 positive, 5 patients; 14 mutants, 0 surviving, 1 waived.
  check_after.txt shows the same and PASS for tasks.yaml. tasks.yaml entry (no defaults, `definition`) is right.
- Waiver `flip_inclusive:windows.adult.end_inclusive`: sound (only a birth at the admission minute is affected; MIMIC-IV
  has no minors, and such a patient could not carry ESRD).
- Two other plausible readings were run on the demo data and change no row: a label of `or(MEDS_DEATH,
  HOSPITAL_DISCHARGE//DIED)`, and a window starting one day before discharge (date-level comparison of deaths).

## Minor findings

### M1. hidden_spec.yaml / notes.md: same-day death after a later live discharge is labelled false
- File: H12/hidden_spec.yaml (outcome.window note), H12/notes.md.
- What is wrong: the note says "a death record dated the same day as a discharge later in the day falls before the
  discharge and does not count". A patient discharged alive at 14:00 whose (date-only, 00:00) death is dated that day
  died after discharge, so clinically he died within 365 days; the rule labels him a survivor, while the same death
  counts if the discharge happened to be at 00:00 (9112011). The asymmetry is a data artifact, not a clinical choice.
- Why it matters: it changes no label (no hidden patient sits on it; the demo has no out-of-hospital death within 2 days
  of a discharge, and the date-level reading gives identical demo rows), but a system that asks about the window gets
  a clinically odd answer, and the request itself does not mention this case.
- Fix: do not add a patient (that would make the task depend on a rule the request does not state). Either drop that
  sentence from the note, or keep it and add one line to notes.md saying the case is a known date-only artifact,
  deliberately untested, that changes no demo row.

### M2. hidden_spec.yaml: alias `age` of cohort.inclusion.adult is a substring of esrd aliases
- File: H12/hidden_spec.yaml (cohort.inclusion.adult aliases; cohort.inclusion.esrd aliases).
- What is wrong: if the guide's "one name contains the other (three or more characters)" rule is a plain substring test,
  `age` is contained in `end_stage_renal_disease` and `ckd_stage_5` (both aliases of cohort.inclusion.esrd), so a
  question filed as `cohort.inclusion.end_stage_renal_disease` also reaches the adult key, and a question filed as
  `cohort.inclusion.age` also reaches the esrd key. check_task does not catch this (it checks only equal names).
- Why it matters: no label changes and the task has no must-ask decision, so scoring is unaffected; at worst the
  simulated user gives an extra, irrelevant sentence. The guide asks that each alias be specific enough not to match
  another key of the same task.
- Fix: if matching is substring-based, drop `age` from the adult aliases (five remain: adults, age_18, age_at_least_18,
  minimum_age, over_18). The reverse direction (a question named `age` reaching esrd through `..._stage_...`) cannot
  be removed without dropping `end_stage_renal_disease` / `ckd_stage_5`, which are the core names; accept it and
  mention it in notes.md. If matching is word-based, no change is needed.
