# Re-review 2 of H09: hidden patients and checks

Scope: H09 only. Lens: hidden patients, check results, warnings and waivers. Only problems are listed below. The checks that found nothing are summarised first.

Checks that found nothing:
- `must_ask.yaml` is `[]` (fully specified). No must-ask decision needs a patient whose label changes, and `alternatives/` is correctly absent.
- Hand-computed from `hidden_spec.yaml` (ICU admission 2170-03-01 10:00, prediction time 2170-03-02 10:00, outcome window (pt, pt + 24 h]). The three patients nearest a window boundary match `timelines.yaml`:
  - 9109004: 6.5 exactly at + 48 h. The window end is inclusive, so expected true. Matches.
  - 9109006: ICU discharge exactly at + 24 h. The exit window is inclusive, so expected []. Matches.
  - 9109008: 5.0 exactly at the prediction time. It falls in the inclusive baseline window and is below 9, so expected []. Matches.
  - Also matching: 9109011 (the only baseline value is at the ICU admission minute; true), 9109016 (zero-length ICU stay; []) and 9109015 (DIED discharge at 23 h 50 min; []). All other patients match too.
- `check_after.txt`: `check_task H09: PASS` with no warning, and `check_task tasks.yaml: PASS`. A fresh run of `check_task H09` today gives PASS: 80 demo rows, 1 positive, 24 mutants, 0 surviving, 2 waived. `compare_refs.txt`: SAME.
- Both waivers are sound:
  - `windows.input.end_inclusive`: the window has no constraint and no label, and the flag does not move its end.
  - `windows.target.start_inclusive`: a hemoglobin at exactly the prediction time also lies in the inclusive baseline window, so a value below 7 already fails the >= 9 floor.

Blockers: none.

## Minor findings

### M1. No hidden patient shows that blood-gas hemoglobin (50811) counts toward the outcome
- Task / file: H09, `timelines.yaml`.
- What is wrong: `codes.hemoglobin` says that items 51222 and 50811 are "both used for the inclusion and for the outcome". The inclusion use is tested: 9109003 and 9109014 have only a 50811 value at baseline. The outcome use is not:
  - every positive hidden patient (9109001, 9109004, 9109011) reaches its label through 51222;
  - the only 50811 value in an outcome window is 9109014's 7.0, which is false under either code set.
  
  I ran the reference with its label restricted to `hgb_51222_below_7` (piped to `aces_runner`; no file written). The demo rows did not change (80 rows, 1 positive). The hidden patients' rows cannot change either. A system that counts only 51222 for the outcome therefore matches every hidden and demo row.
- Why it matters: the outcome part of the code-set decision is not tested at all. No current label is wrong.
- Fix: add a patient (`[added-after-check]`, probes `[codes.hemoglobin]`) with 51222 = 10.0 at + 2 h and 50811 = 6.8 at + 30 h, still in the ICU. From `hidden_spec.yaml` the expected row is (2170-03-02 10:00, true).
- Severity: Minor.

### M2. The "keep and label from what was recorded" censoring rule is tested only on patients with no result after they leave, and no patient dies in the outcome window
- Task / file: H09, `timelines.yaml`.
- What is wrong: `outcome.censoring` keeps stays where the patient leaves the ICU or hospital, or dies, during the outcome window. It labels them from every hemoglobin recorded in the full 24 h. Only 9109007 and 9109009 leave during the window, and neither has a hemoglobin after leaving. Two other readings therefore give the expected rows on every hidden patient:
  - (a) Stop the outcome window at ICU discharge, so only ICU results count. Both patients have no further results, so both stay false. The single demo positive (10018328) has no ICU discharge in its window, so the demo rows are also identical.
  - (b) Exclude stays where the patient dies during the outcome window. No hidden patient dies between + 24 h and + 48 h. Run with `MEDS_DEATH` as the label, the reference gives 0 positives on the demo, so no demo stay has such a death either.
- Why it matters: both readings contradict `hidden_spec.yaml` and the request ("patients who leave or die during the following 24 hours stay in and are labelled from the results recorded"), yet both would match every hidden and demo row. No current label is wrong.
- Fix: add two patients (`[added-after-check]`, probes `[outcome.censoring]`), with expected rows written from `hidden_spec.yaml`:
  - (a) Hemoglobin 10.0 at + 2 h. ICU discharge at + 26 h. 51222 = 6.5 on the ward at + 34 h. Hospital discharge HOME days later. Expected (2170-03-02 10:00, true).
  - (b) Hemoglobin 10.0 at + 2 h. 51222 = 7.5 at + 28 h. Then all at + 36 h: `HOSPITAL_DISCHARGE//DIED`, `ICU_DISCHARGE` and `MEDS_DEATH`. Expected (2170-03-02 10:00, false). A variant with 6.5 at + 28 h would give true, which also tells "keep" apart from "exclude".
- Severity: Minor.

## Count

Blockers: 0. Minor: 2.
