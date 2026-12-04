# Re-review of H15 (references and tests)

Scope: H15 only. Lens 1 is the references, lens 2 is the hidden patients and the checks. Only problems are listed.

Result: 0 blockers, 3 minor findings.

What was verified and found correct (so it is not repeated below):
- reference.yaml matches every key of hidden_spec.yaml. Trigger `^HOSPITAL_ADMISSION//EW EMER\.//`. Input window from null to the trigger, both ends inclusive, prediction time = admission. `older_than_18` is [adm - 6570d, adm], both ends inclusive, with no birth allowed, so a birth exactly 6570 days before the admission is excluded (strict "older than"). `icu_before_admission` is [adm - 24h, adm], both ends inclusive, with no ICU admission allowed. The target is (adm, adm + 12h], start exclusive and end inclusive, labelled by `^ICU_ADMISSION//` (all nine MIMIC-IV care units, the same spellings in the full data). The target has no `has` constraint, so discharge or death within 12 h stays in with label false, and the window is not cut at discharge.
- compare_refs: SAME on the demo data and on the hidden patients. notes.md records this.
- Hand-checked expected labels against hidden_spec.yaml:
  - 9115001 (ICU at +12h00): true;
  - 9115002 (ICU at +12h01): false;
  - 9115005 (ICU exactly 24 h before): excluded;
  - 9115006 (ICU 24 h 1 min before): included, false;
  - 9115007 (born 2150-01-01, admitted 2167-12-28 00:00, exactly 6570 d): excluded;
  - 9115008 (6570 d + 1 min): included, true;
  - 9115010 (ICU at the admission minute): excluded.

  All agree with timelines.yaml.
- The patients kill every non-waived mutant: start/end flags, ±1 shifts of 6570d, 24h and 12h, and both drop_has mutants. All three waivers are sound:
  - input.end_inclusive moves no prediction time;
  - an ICU admission at the admission minute is excluded by the inclusive end of icu_before_admission;
  - a birth at the admission minute cannot occur in MIMIC-IV.
- `check_task H15` was re-run today: PASS. Demo data 104 rows, 55 positive, 60 patients. Mutants: 15 total, 0 surviving, 3 waived. check_after.txt shows PASS for H15 and for tasks.yaml, with no warnings. must_ask.yaml is `[]`, so there are no alternatives and no must-ask probe requirements.

## Minor 1: the censoring clause and the "not cut at discharge" clause are tested by no patient, hidden or demo

- **Task / file:** H15, timelines.yaml.
- **What is wrong:** no hidden patient is discharged or dies within the 12 h without an ICU admission (`outcome.censoring`). No hidden patient is discharged and readmitted within the 12 h with an ICU admission in the later stay (the clause added to `outcome.window` in the last round). The demo data does not cover censoring either. I added `has: {HOSPITAL_DISCHARGE//*: (None,0), MEDS_DEATH: (None,0)}` to the target of a scratch copy of reference.yaml. aces_runner then gives 104 rows and 55 positive on the demo, the same as the reference.
- **Why it matters:** a system that drops samples which end or die inside the 12 h scores perfectly on H15 even though the request states the opposite. So does a system that bounds the outcome window by the index stay's discharge. Two stated decisions are therefore not evaluated. No expected label is wrong.
- **Proposed fix:** add two patients and mark each `[added-after-check]`, with expected rows written from hidden_spec.yaml:
  - (a) Probes `outcome.censoring`. EW EMER. admission at 08:00, `HOSPITAL_DISCHARGE//DIED` and `MEDS_DEATH` at 14:00, no ICU admission. Expected: one row at 08:00, label false.
  - (b) Probes `outcome.window` and `cohort.sampling`. EW EMER. admission at 08:00, `HOSPITAL_DISCHARGE//HOME` at 11:00, second EW EMER. admission at 15:00, ICU admission at 17:00. Expected: two rows, 08:00 true (ICU at +9 h) and 15:00 true. This patient also gives `cohort.sampling` its first hidden probe, which no current patient has. The demo already catches a first-admission-only system: a first-only variant gives 60 rows instead of 104.
- **Severity:** Minor.

## Minor 2: review.md is stale for H15

- **Task / file:** H15, review.md.
- **What is wrong:**
  - Summary row (line 25): the waived count is "2 of 15", but mutation_waivers.yaml and check_after.txt have 3.
  - Waiver list (line 40): `flip_inclusive:windows.older_than_18.end_inclusive` is missing.
  - H15 table: the `outcome.window` intended answer is still the old sentence. It lacks "an ICU admission in that period counts even if the patient was discharged and readmitted in between", which is now the note the simulated user gives.
- **Why it matters:** review.md is the document Howie approves. The waiver he would approve is not listed, and the intended answer shown differs from the hidden_spec.yaml note.
- **Proposed fix:** set the count to "3 of 15", add the third waiver to the H15 line, and copy the current `outcome.window` note into the H15 table.
- **Severity:** Minor.

## Minor 3: notes.md points to a review.md section that does not exist

- **Task / file:** H15, notes.md, section "Independent review (2026-12-04)".
- **What is wrong:** it says the findings and verdicts "are listed in review.md (section Independent review)". review.md has no such section. Its headings are Summary, H01-H15 and Points for Howie.
- **Why it matters:** the record of how the earlier review findings (references #6, tests M3) were settled cannot be followed from the note.
- **Proposed fix:** add the "Independent review" section to review.md, or point the note at the file that holds those findings.
- **Severity:** Minor.
