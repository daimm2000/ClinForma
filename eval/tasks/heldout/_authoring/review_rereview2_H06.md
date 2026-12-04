# Re-review 2 of H06 (requests/decisions lens and hidden-patients/checks lens)

Scope: H06 only (fully specified, `must_ask.yaml` is `[]`). Only problems are listed below.

Checks I ran:
- `check_task H06` (run again today): PASS; 83 demo rows, 25 positive, 24 patients; 14 mutants, 0 surviving, 1 waived; no warnings. `check_after.txt` shows the same, and `check_task tasks.yaml` PASS.
- `compare_refs.txt`: only hidden patient 9106006 differs (exactly 6570 days old). hidden_spec.yaml says inclusive, so reference.yaml is right, and notes.md records this.
- Boundary patients worked out by hand from hidden_spec.yaml, all matching timelines.yaml: 9106001 (death at discharge + 30 d exactly, true), 9106012 (death at the discharge minute, start inclusive, true), 9106006 (admitted at exactly 2150-01-01 + 6570 d = 2167-12-28 00:00, included, rows true/false), 9106011 (one minute short, first stay dropped, second stay false). The other patients (9106002, 003, 004, 005, 007, 008, 009) also match.
- There are no must-ask decisions, so no alternative file is needed.
- Waiver `flip_inclusive:windows.adult.end_inclusive`: the reason is sound. Only a birth at the admission minute is affected, and none can occur in MIMIC-IV.
- Scratch probes on the demo data, run from copies of reference.yaml in the scratchpad:
  - A target window with an exclusive start gives identical rows, so no demo cohort stay has an admission or death at the discharge minute.
  - No demo cohort stay contains a second admission before its discharge.
  - No duplicate rows.
  - Widening the code set to ICD-9 494-495 adds 12 rows from 2 bronchiectasis patients, so the demo data already catches a code set that is too wide.

Blockers: 0. Minor: 2.

---

## M1. Whether observation stays are index stays is settled only by implication, and it moves 39 of 83 demo rows

- File: `H06/request.md` (also the `cohort.trigger` note in `H06/hidden_spec.yaml`)
- What is wrong: after re-review 1 (M1), the request says that a readmission is "any admission type, including observation stays". It does not say this about the index stays, which are only "every hospital stay". The parenthetical is attached to the readmission alone. A careful analyst can therefore read the request in the other direction: observation stays count as readmissions but not as index stays, which matches the CMS COPD measure's inpatient-only index admissions. hidden_spec.yaml (`cohort.trigger`: `^HOSPITAL_ADMISSION//`, any type) includes them. I ran a scratch copy of reference.yaml whose trigger keeps only EW EMER., URGENT, ELECTIVE, DIRECT EMER. and SURGICAL SAME DAY ADMISSION admissions. It gives 44 rows (17 positive, 20 patients) instead of 83 (25 positive, 24 patients). If a system asks, the `cohort.trigger` note ("Each hospital stay is a sample, predicted at its discharge.") does not answer the question either.
- Why it matters: H06 is marked fully specified, so the request must settle every decision that changes a label. The intended reading (every admission row is a hospital stay) is the more natural one, especially since the request calls observation stays admissions to "the hospital". So no label is wrong. Still, the wording asymmetry introduced by the last fix invites the other reading, and that reading changes almost half the rows.
- Fix: in request.md, move the parenthetical so it covers both, for example "For every hospital stay (any admission type, including observation stays) of an adult ...", and keep "for any reason" for the readmission. Alternatively, write "readmitted to the hospital for any reason (any admission type, including observation stays, as for the index stay)". Add the same words to the `cohort.trigger` note: "Each hospital stay of any admission type, including observation stays, is a sample, predicted at its discharge." This is a wording change only: no value, reference or expected row changes, and `changed_after_first_pass` stays `definition`.
- Severity: Minor (no reference row or expected label is wrong). Its demo impact is large, so it is worth fixing before the freeze.

## M2. notes.md misquotes the `outcome.window` note

- File: `H06/notes.md` (section "Re-review 1", the "Minor M3 (fixed)" line)
- What is wrong: notes.md says the `outcome.window` note "now says: 'A death recorded at the discharge time itself counts. Deaths after discharge ...'". The note in hidden_spec.yaml actually begins "The 30 days are counted from the discharge time; a readmission or a death recorded at the discharge time itself counts. Deaths after discharge ...".
- Why it matters: the audit trail quotes a sentence that the simulated user will never send. No label changes.
- Fix: quote the note as it stands in hidden_spec.yaml, or write "the outcome.window note now also says ..." without the quotation marks.
- Severity: Minor.
