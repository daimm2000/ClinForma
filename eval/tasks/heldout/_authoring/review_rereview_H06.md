# Re-review of H06 (requests/decisions lens and hidden-patients/checks lens)

Scope: H06 only. Only problems are listed below.

Checks I ran:
- `check_task H06`: PASS; 83 demo rows, 25 positive, 24 patients; 14 mutants, 0 surviving, 1 waived; no warnings.
- `check_after.txt`: H06 PASS, and `check_task tasks.yaml` PASS.
- `compare_refs.txt`: only 9106006 differs, and notes.md settles it correctly. The patient is admitted exactly 6570 days after birth, and the request says "18 or older", so the stay is included.
- `must_ask.yaml` is `[]` (fully specified). There are no must-ask decisions, so no alternative needs a patient.

Boundary patients worked out by hand from hidden_spec.yaml:
- 9106001: discharged 2170-03-01 00:00, died 2170-03-31 00:00 (exactly +30 d, window end inclusive). Expected true; the timeline says true.
- 9106002: died at +31 d. Expected false; the timeline says false.
- 9106012: death at the discharge minute (window start inclusive). Expected true; the timeline says true.
- 9106006 and 9106011: 2150-01-01 + 6570 d = 2167-12-28 00:00. 9106006 is included at exactly 6570 days (rows true and false). For 9106011, the first stay is one minute short and is dropped; the second stay is included and labelled false. All of these match the timeline.
- The other patients (9106003, 9106004, 9106005, 9106007, 9106008, 9106009) also match.

The waiver (`flip_inclusive:windows.adult.end_inclusive`) is sound. Only a birth at the admission minute is affected, MIMIC-IV has no minors, and check_task finds identical demo rows.

Blockers: 0. Minor: 4.

---

## M1. Whether observation stays count as readmissions is open in the request, and it moves 7 of 25 demo positives

- File: `H06/request.md` (also the `outcome.event` note in `H06/hidden_spec.yaml`)
- What is wrong: the request says "readmitted to the hospital for any reason". "For any reason" settles the cause of the readmission, not the kind of admission. About a third of the demo's hospital admissions are observation or same-day types: EU OBSERVATION, OBSERVATION ADMIT, DIRECT OBSERVATION, AMBULATORY OBSERVATION, and SURGICAL SAME DAY ADMISSION. Readmission measures such as the CMS one exclude observation stays. hidden_spec.yaml counts any `HOSPITAL_ADMISSION//` type. I ran a copy of the reference in which only `EW EMER.`, `URGENT`, `ELECTIVE`, `DIRECT EMER.` and `SURGICAL SAME DAY` admissions count as readmissions. It gives 18 positives instead of 25 on the demo data: 7 rows across 4 patients flip, among them 10014354 (4 rows), 10015931, 10039708 and 10040025.
- Why it matters: the task is marked fully specified, yet one reading of its own wording changes 28% of the demo positives. If a system asks, the `outcome.event` note ("a readmission for any reason or death") does not answer the question either. This is not a blocker: the hidden answer (any admission) is the usual MEDS/MIMIC reading, and the index stays ("every hospital stay") are read the same way.
- Fix: in request.md, write "readmitted to the hospital (any admission, including observation stays) for any reason". Add the same words to the `outcome.event` note.
- Severity: Minor. It changes no label of the reference, but it is the most consequential wording gap in H06.

## M2. A new admission at the discharge minute yields a duplicate row and loses the second stay; the request explicitly raises this case

- Files: `H06/reference.yaml` (window `index_stay`), `H06/hidden_spec.yaml` (`cohort.trigger`), `H06/timelines.yaml`
- What is wrong: the request says "an admission ... recorded at the discharge time itself counts", but no hidden patient has an admission at the discharge minute. 9106012 tests only a death there. When stay B is admitted at the same minute that stay A is discharged, `index_stay` (`start -> discharge`) for stay B resolves to stay A's discharge (§4, trap 2). I confirmed this on a scratch copy of H06 with one extra patient: A discharged 2170-03-05 14:00, B admitted at 14:00 and discharged on 03-10. The hidden_spec rows are A at 03-05 14:00 true and B at 03-10 14:00 false. The reference instead gives two rows at 03-05 14:00 and no row for B at 03-10 (check_task: "missing row ... duplicate rows"). This pattern is realistic: demo patient 10002930 has a discharge and an admission at 2197-04-08 19:37. That patient has no asthma or COPD code and is outside the cohort, so no demo row changes today.
- Why it matters: neither the hidden set nor the demo cohort currently has this pattern, so no label is wrong. The reference is wrong, though, for a case the request itself raises. The `index_stay` window has no `has` constraint on `discharge`, so the mutation check cannot find the problem either.
- Fix: decide in hidden_spec.yaml (`cohort.trigger`) what a stay that starts at the minute of the previous discharge is. Either it is a continuation and not an index sample, implemented with a window `[trigger, trigger + 1m)` that has `discharge: (None, 0)`; or ACES cannot express the case and notes.md records it as a known limitation. If you choose the first option, add a hidden patient like the one above. At minimum, record the limitation in notes.md.
- Severity: Minor (no current hidden or demo row changes).

## M3. A death on the day of a non-midnight discharge is not counted, and the outcome.window note suggests otherwise

- Files: `H06/hidden_spec.yaml` (`outcome.window` value and note), `H06/request.md`
- What is wrong: out-of-hospital deaths are dated only, at 00:00. A patient discharged at 14:00 who dies the same evening therefore has a death record that precedes the discharge, falls outside `[discharge, discharge + 30 d]`, and is labelled "no event". The note says "deaths after discharge are recorded with a date only, so a death on the day of discharge can carry the discharge time". That is true only for discharges at 00:00, and a reader can take it to mean that same-day deaths count.
- Why it matters: clinically, such a patient is a 30-day post-discharge death. It changes no label today, because demo out-of-hospital deaths fall 2-353 days after the last discharge and no hidden patient has this pattern. A system that compares at day resolution would still differ from the reference on real data.
- Fix: in the `outcome.window` value, state that a death dated on the discharge day after a discharge later than 00:00 is not counted, because its record precedes the discharge. Reword the note to cover only the midnight case. Alternatively, define the window at day resolution for deaths and add a patient.
- Severity: Minor.

## M4. The code set mixes versions: ICD-9 chronic bronchitis and emphysema are in, ICD-10 J41, J42 and J43 are out

- Files: `H06/request.md`, `H06/hidden_spec.yaml` (`codes.asthma_or_copd`), `H06/notes.md`
- What is wrong: ICD-9 491 (chronic bronchitis) and 492 (emphysema) are included, but their ICD-10 counterparts J41, J42 (chronic bronchitis) and J43 (emphysema) are not, so the cohort means different things before and after the ICD-10 switch. notes.md records J43 (independent review, minor m5) but not J41 or J42.
- Why it matters: it changes no label, because the demo has only J449, J441 and J45909 among J4x codes, and the request lists the codes explicitly. A careful analyst would still notice the asymmetry.
- Fix: add J41 and J42 to the existing note about J43 in notes.md, or add J41-J43 to the request and the regex.
- Severity: Minor.

---

Unrelated note (not a finding): notes.md, round 2, step 5 reads "no must-ask decisions; needed another key." The sentence fragment is unclear, but it does not affect any check.
