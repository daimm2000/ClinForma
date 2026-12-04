# Re-review of H09: hidden patients and checks

Scope: H09 only. Lens: hidden patients, check results, warnings and waivers.

What was checked and found in order (no finding):
- `must_ask.yaml` is `[]` (fully specified), so no must-ask decision needs a probing patient and `alternatives/` is correctly absent.
- Expected rows recomputed by hand from `hidden_spec.yaml` for all 15 patients. The patients nearest a window boundary all match `timelines.yaml`. They are 9109004 (6.5 exactly at ICU admission + 48 h, expected true), 9109006 (ICU discharge exactly at + 24 h, expected []), 9109008 (5.0 exactly at the prediction time, expected []) and 9109011 (hemoglobin at the ICU admission minute, expected true). The other 11 also match.
- `check_after.txt`: `check_task H09: PASS` (80 demo rows, 1 positive; 24 mutants, 0 surviving, 3 waived) and `check_task tasks.yaml: PASS`. No warning is printed for H09. A fresh run of `check_task H09` today gives the same result. `compare_refs.txt`: SAME on the demo data and on the hidden patients.
- Waivers 1 (`windows.input.end_inclusive`) and 3 (`windows.target.start_inclusive`) are sound. In waiver 3, a value at the prediction time lies in the inclusive baseline window, so a value below 7 already fails the >= 9 floor.

Blockers: none.

## Minor findings

### M1. The baseline window's ends are not stated in the request or in the note, and two expected rows depend on them
- Task / file: H09, `request.md` and `hidden_spec.yaml` (`cohort.inclusion.baseline_hemoglobin.note`).
- What is wrong: the request says "measured from ICU admission to 24 hours after it", and the key's note says "in the first 24 hours of the ICU stay". Neither says whether a result exactly at ICU admission + 24 h (the prediction time) or exactly at the ICU admission minute counts. The `value` says both ends are inclusive. Labels depend on this:
  - 9109008 (5.0 exactly at + 24 h) gives [] with an inclusive end and a false row with an exclusive end.
  - 9109011 (only baseline value at the admission minute) gives true with an inclusive start and [] with an exclusive start.
  The same request spells out every other boundary ("exactly 24 hours included", "up to and including exactly 24 hours later", "9.0 itself is fine"). A reader could take the missing qualifier here to mean the baseline end is exclusive.
- Why it matters: in a fully specified task, the request must settle every decision that changes a label. Today the intended reading is only the most natural one: "from ... to ..." includes both ends, and the input is "all data up to then". A system that asks gets a note that does not settle it either. No expected row is wrong, so this is minor, but it is the one label-relevant gap in an otherwise explicit request.
- Fix:
  - In `request.md`, change the phrase to "measured from ICU admission up to and including 24 hours after it".
  - In the note, add "a result at the moment of ICU admission or exactly 24 hours after it counts".
  - No row or config changes. Record the `request` change in `tasks.yaml` (`changed_after_first_pass: request`) and in `notes.md`.
- Severity: Minor.

### M2. 9109008 lists a key its label does not depend on
- Task / file: H09, `timelines.yaml`, patient 9109008.
- What is wrong: it probes `[cohort.inclusion.baseline_hemoglobin, outcome.window]`. Its row is the same under either outcome-window setting: the 5.0 at the prediction time removes the stay through the baseline floor, which is why `flip_inclusive:windows.target.start_inclusive` is waived. Only the baseline key decides its row.
- Why it matters: the probe tags are meant to show which patient tests which decision. This tag claims coverage of `outcome.window` that the patient does not provide. 9109013 and 9109004 do cover it. No label changes.
- Fix: set `probes: [cohort.inclusion.baseline_hemoglobin]`.
- Severity: Minor.

### M3. Waiver 2 does not show that the mutant cannot change a label, and misses one case
- Task / file: H09, `mutation_waivers.yaml`, `flip_inclusive:windows.early_exit.start_inclusive`.
- What is wrong: the guide allows a waiver only when the mutant "cannot change any label in realistic data". The reason lists cases where the mutant would change a row (another stay's discharge at the trigger minute, a death at the trigger minute) and dismisses them as outside "the hidden spec's intent". It also leaves out the most direct case: this stay's own ICU discharge stamped at its ICU admission minute, a zero-length ICU stay.
  - The request ("leaves the ICU ... within the first 24 hours") excludes such a stay, and so does the reference.
  - The mutant keeps the stay whenever a hemoglobin of 9 or more is recorded in the following 24 h and the patient stays in hospital.
  - The death case is harmless: an in-hospital death also brings a `HOSPITAL_DISCHARGE//DIED` within 24 h, which excludes the stay anyway.
- Why it matters: the waiver passes on the demo only because the demo has no such stay. The reason does not establish that one cannot occur. No current label is wrong.
- Fix, either of:
  - (a) Add a hidden patient whose ICU discharge has the same timestamp as its ICU admission, with a hemoglobin of 10 at 2 h, still in hospital, and 6.5 at 30 h. Expected `[]` from `hidden_spec.yaml` (the exit is "from the ICU admission ... inclusive"), tagged `[added-after-check]`. This kills the mutant, so drop the waiver.
  - (b) Reword the reason to show why a zero-length or back-to-back ICU stay cannot occur in MIMIC-IV, for example because contiguous ICU transfers are merged into one stay. This is acceptable only if that can be confirmed.
- Severity: Minor.

## Count

Blockers: 0. Minor: 3.
