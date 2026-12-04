# Re-review 2 of H15 (references and tests)

Scope: H15 only. Lens 1 is the references, lens 2 is the hidden patients and the checks. Only problems are listed.

Result: 0 blockers, 1 minor finding.

## What was checked and found correct

These items are not repeated as findings.

**reference.yaml against hidden_spec.yaml (every key):**
- Trigger: `^HOSPITAL_ADMISSION//EW EMER\.//`.
- Sampling: every admission. Nothing restricts the trigger.
- Input window: from null to the trigger, end inclusive. The prediction time is the admission time (`index_timestamp: end`).
- Gap: none.
- `older_than_18`: [adm - 6570d, adm], both ends inclusive, with no birth allowed. A birth exactly 6570 days before the admission is excluded and a birth earlier qualifies, as the value says.
- `icu_before_admission`: [adm - 24h, adm], both ends inclusive, with no `^ICU_ADMISSION//` allowed.
- Target: (adm, adm + 12h], start exclusive and end inclusive, labelled by `^ICU_ADMISSION//`. It has no `has` constraint, so a discharge or death inside the 12 h keeps the sample with label false, and the window is not cut at a discharge.
- The admission-type and care-unit spellings are the same in full MIMIC-IV, and the regexes cover all of them. No diagnosis-type codes are used: the `timing` check reports none.

**compare_refs (re-run today):** SAME on the demo data (104 rows, 55 positive) and on every hidden patient. notes.md records this. There are no differences to settle.

**alternatives/:** must_ask.yaml is `[]`, so none are required and none exist.

**Expected labels, worked out by hand from hidden_spec.yaml.** All match timelines.yaml.

| Patient | Situation | Expected |
|---|---|---|
| 9115001 | ICU at +12h00 | true |
| 9115002 | ICU at +12h01 | false |
| 9115005 | ICU exactly 24 h before | excluded |
| 9115006 | ICU 24 h 1 min before | false |
| 9115007 | born 2150-01-01, admitted 2167-12-28 00:00; 6570 d exactly, with 4 leap days to 2168 | excluded |
| 9115008 | admitted at 6570 d + 1 min | true |
| 9115010 | ICU at the admission minute | excluded |
| 9115011 | dies at +6 h with no ICU | false |
| 9115012 | rows at 08:00 and 15:00 | true, true |

**Censoring and discharge patients still bite.** In a scratch copy of the reference, I required no discharge or death in the target window. check_task then fails on 9115011 and 9115012, so these two patients really probe `outcome.censoring` and `outcome.window`. The demo rows do not change.

**check_task and its waivers:**
- `check_task H15` (re-run today): PASS. Demo data 104 rows, 55 positive, 60 patients. Mutants: 15 total, 0 surviving, 3 waived.
- check_after.txt shows PASS for H15 and for tasks.yaml, with no warnings.
- The tasks.yaml entry is consistent: icu_stay, fully specified, no `defaults`.
- All three waivers are sound:
  - `input.end_inclusive`: the window has no constraint and the flag does not move the prediction time.
  - `target.start_inclusive`: an ICU admission at the admission minute is already excluded by the inclusive end of `icu_before_admission`.
  - `older_than_18.end_inclusive`: a birth at the admission minute cannot occur.

**The request:**
- It states every label-changing decision.
- It does not leave `outcome.window`'s "not cut at discharge" open. "Whether the patient is admitted to an ICU ... up to ... 12 hours later" is not limited to the index stay, and the censoring sentence covers discharge without ICU.
- The only key classed "usual", `timing.gap`, is in effect stated ("after the admission time and up to ... 12 hours later").

## Minor 1: garbled sentence in notes.md, Round 2, Step 5

- **Task / file:** H15, notes.md, section "Round 2 (2026-12-04)".
- **What is wrong:** the bullet reads "Step 5: no must-ask decisions; needed another key." As written, it says the opposite of what happened: no key was added, and hidden_spec.yaml has no "Same decision as" key. The other tasks' notes use the form "Step 5 (one decision, several keys): ...".
- **Why it matters:** a reader of the authoring record may look for an added key that does not exist. No label changes.
- **Proposed fix:** "Step 5 (one decision, several keys): no must-ask decisions, so no decision needed another key. Aliases: every parametric key now has 4-8."
- **Severity:** Minor.
