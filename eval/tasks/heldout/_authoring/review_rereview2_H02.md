# Re-review 2 of H02, lens: the references

Scope: H02 only. I checked every key of `hidden_spec.yaml` against `reference.yaml`: the trigger, each window's bounds and inclusivity, the predicates and their codes, and the label. I also checked the 13 hidden patients' expected rows against `hidden_spec.yaml`, `compare_refs.txt` (SAME; recorded in notes.md, and reference_g.yaml was regenerated after the last hidden_spec.yaml change), both files in `alternatives/`, and the three waivers.

I re-ran `check_task H02`: PASS, demo 104 rows / 8 positive / 81 patients, 16 mutants, 0 surviving, 3 waived. Each alternative differs from `reference.yaml` only in its own decision (`windows.limited_life_expectancy.start`; `predicates.end_stage_liver_disease.code.regex`). Each one changes the intended hidden patients (9102001 and 9102011; 9102004).

Extra checks on the demo with aces_runner, using scratch copies of the reference:
- I widened ESRD to I12.0, 403.x1/x2/x3, 404.x2/x3, Z99.2 and V45.1x. Rows were identical (104/8/81).
- I added ICD-9 572.8 and K71.7 to end-stage liver disease. Rows were identical (104/8/81). Neither code is in the demo.
- The demo has no C44, 173.x or 209.x codes, so the "includes non-melanoma skin cancer" clause and the 209.x gap change no demo row.

Result: **0 blockers, 1 minor finding.** The reference implements every hidden-spec key as written:
- early exit: [ICU admission, +24 h], both ends included; any ICU discharge, any hospital discharge (DIED included) or MEDS_DEATH;
- look-back: [ICU admission − 365 d, ICU admission], both ends included;
- outcome: (prediction time, first ICU discharge], end included; the label is MEDS_DEATH or HOSPITAL_DISCHARGE//DIED; a stay with no ICU discharge is dropped by the `->` window;
- code sets: they match the values exactly.

Every expected row follows from `hidden_spec.yaml`, including the 365-day boundary pair: 9102003 is excluded at exactly 365 d, and 9102011 is included at 365 d + 1 min. The three waivers are sound. A diagnosis exactly at the ICU admission minute, or an exit exactly at the trigger minute or at the 24 h mark, always also puts a hospital or ICU exit event inside `first_24h`, and `first_24h` already removes the sample.

## Minor

### m1. Recorded gap in the end-stage liver disease code set is still unspecific in notes.md (carried over from re-review 1, m3)
- File: `H02/notes.md` (section "Re-review 1"), `H02/hidden_spec.yaml` (`codes.end_stage_liver_disease`), and `H02/reference.yaml` (`predicates.end_stage_liver_disease`), which copies the value.
- What is wrong: the note is the sentence the simulated user gives. It says end-stage liver disease includes "chronic or unspecified hepatic failure, including hepatic encephalopathy". The value and the reference regex include ICD-10 K72.1x/K72.9x but not ICD-9 572.8, which is ICD-9's code for hepatic failure NOS and chronic hepatic failure. They also leave out K71.7, toxic liver disease with cirrhosis, which the note's "cirrhosis" covers. notes.md records this only as "leaves out some codes its note could cover". It does not name the codes or say whether leaving them out is deliberate. These are the full-data codes that the reference handles differently from the note.
- Why it matters: no label changes. Neither code is in the demo (I checked: adding them gives identical demo rows) or in any hidden patient. On full MIMIC-IV, a system that follows the note literally would exclude ICD-9 572.8 stays that the reference keeps, and the record gives a later reader no way to tell whether that difference is intended.
- Fix: either add `572.8` and `K71.7` to the value and the regex (`9CM//(571[256]|572[248])`, `10CM//(K70[34]|K717|K72[19]|K74[3-6]|K767)`), then re-run check_task, second_reference --force and compare_refs. Or name the two codes in notes.md as left out on purpose, with the reason.
- Severity: minor.
