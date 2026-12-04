# Re-review of H12 (post-discharge 1-year mortality, ESRD/CKD 5, fully specified)

Lenses: (1) the request and its decisions; (2) hidden patients and checks. Only problems are listed.

Summary: 0 blockers, 3 minor findings.

## What was checked and found sound (no finding)

- request.md, read alone, settles every label-changing decision: trigger and prediction time (each stay,
  at discharge), sampling (every stay), age (18 x 365 days at admission, inclusive), ESRD codes and their
  time range (this stay or earlier), exclusion (in-hospital death; hospice kept), outcome (death), window
  (365 days from discharge, start and end inclusive), censoring (survivors). must_ask.yaml is [], which
  is right; hidden_spec.yaml agrees with the request on every key. No alternatives/ folder is needed.
- Codes: 585.5 (CKD stage V), 585.6 / N18.6 (ESRD), N18.5 (CKD 5) are the right codes; the regex
  `^DIAGNOSIS//ICD//(9CM//585[56]|10CM//N18[56])` matches them and nothing else. Excluding I12.0, I13.2,
  403.91, Z99.2 is stated explicitly by the request's code list.
- Hand-computed boundary patients agree with timelines.yaml:
  - 9112003: second stay discharged 2170-03-05 00:00, death 2171-03-05 00:00 = exactly 365 days (2171 not
    a leap year) -> true; first stay (ESRD at its own discharge) death far outside -> false. Matches.
  - 9112004: discharge 2170-03-05 00:00, death 2171-03-06 00:00 = 366 days -> false. Matches.
  - 9112011: live discharge and death at the same minute, start inclusive -> true. Matches.
  - Also 9112005 (admitted 2167-12-28 00:00 = birth + 6570 days, with 4 leap days -> included, false) and
    9112006 (one minute short -> []). Match.
- reference.yaml matches hidden_spec.yaml; reference_g.yaml is equivalent (compare_refs: SAME).
- check_after.txt: H12 PASS, no warnings, 14 mutants / 0 surviving / 1 waived; tasks.yaml PASS. A fresh
  run of check_task H12 gives the same result.
- The waiver of `flip_inclusive:windows.adult.end_inclusive` is sound: it only matters for a birth at the
  admission minute, which MIMIC-IV (adults only) cannot contain.

## Minor findings

### M1. No hidden patient probes outcome.censoring
- Task / file: H12, timelines.yaml.
- What is wrong: no hidden patient has a record that ends before day 365 without a death (every surviving
  patient's record continues past the year: 9112005 has a lab at day 400, 9112009 a later admission).
  The request settles censoring ("records end earlier without a death count as survivors"), but a system
  that instead drops stays with less than a year of follow-up is told apart only by the demo data
  (e.g. 10015860 2193-11-27 and 10039708 2144-01-21, whose records end within the year).
- Why it matters: the hidden patients do not test one settled, commonly mis-implemented decision; no
  label is wrong.
- Fix: add 9112012, probes [outcome.censoring]: ESRD (N18.6) stay discharged home, last event (a lab) 100
  days after discharge, no death; expected one row, label false.

### M2. No hidden patient tests that a later ESRD code does not qualify an earlier stay
- Task / file: H12, timelines.yaml.
- What is wrong: 9112003 has ESRD on the earlier stay only (the backward side). No patient has ESRD coded
  only at a later stay, so the forward end of cohort.inclusion.esrd ("this stay or an earlier one") is
  tested only by the demo data (a variant that accepts ESRD codes at any time adds 11 demo rows for
  10015860 and 10039708).
- Why it matters: look-ahead on discharge-time codes is the most likely error for this cohort; no label
  is wrong.
- Fix: add 9112013, probes [cohort.inclusion.esrd]: a stay with no renal code discharged home, then a
  second stay with N18.6; expected only the second stay's row.

### M3. The outcome.window note overstates what the inclusive start captures
- Task / file: H12, hidden_spec.yaml (outcome.window note and value), notes.md.
- What is wrong: the note says "deaths after discharge are recorded with a date only, so a death on the
  day of discharge can carry the discharge time". That holds only for a 00:00 discharge. A patient
  discharged alive at, say, 14:00 who dies later that day gets a date-only death at 00:00, before the
  discharge time; the window starts at the discharge, so the stay is labelled false (a survivor), and the
  stay is not excluded because it did not end in DIED. The request's literal wording ("within 365 days of
  the discharge time") gives the same label, and no demo or hidden patient is affected.
- Why it matters: the clinical intent stated in the note (count a death on the day of discharge) and the
  rule as written diverge for this case; a reader of the note could expect a different label.
- Fix: no definition change before the freeze. Add one sentence to outcome.window's value and to
  notes.md: "A date-only death dated the discharge day but stamped before a later discharge time falls
  outside the window and gives label false." Optionally reword the note to "a death recorded at the
  discharge time itself counts".
