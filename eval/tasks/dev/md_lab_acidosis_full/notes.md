# md_lab_acidosis_full (dev task 07, fully specified twin)

- Split: dev (development only). Written on 2026-12-05 by a development-session subagent from the MEDS-DEV
  definition (group abnormal_lab, task 07).
- This is the fully specified twin of `md_lab_acidosis`. `hidden_spec.yaml` (only `task_id` differs, so that it
  matches the folder name), `reference.yaml`, `timelines.yaml` and `mutation_waivers.yaml` are copies of that task's
  files; the hidden patients keep their ids 9207001-9207025 (9207025 was added to both folders after the first
  check, see `md_lab_acidosis/notes.md`).
- `request.md` is the request of `md_lab_acidosis` with its two must-ask decisions stated in plain words: the
  cut-off (below 22 mEq/L, 22 itself normal) and the stay rule (leave out the stay if, within 48 hours of admission,
  48 hours included, the patient leaves the hospital, leaves the ICU, or dies). `must_ask.yaml` is `[]`, and there is
  no `alternatives/` folder.
- Source, MEDS-DEV description, unstated defaults, the age convention (the request says "older than 18 (counting a
  year as 365 days)" since the review, so patient 9207022 no longer carries `[convention]`), the reference's defects
  (the ICU-discharge clause among them) and the demo counts: see `md_lab_acidosis/notes.md`.
- check_task (2026-12-05): PASS with the same rows and mutants as `md_lab_acidosis` (68 demo rows, 5 positive;
  22 mutants, 0 surviving, 1 waived); no disagreement to settle and no warnings.
- No second reference: MEDS-DEV is the independent definition of the labels.

## Review

Independent review (2026-12-05) by a development-session reviewer subagent that did not write the task; the
judgements and the routing test are in `md_lab_acidosis/notes.md`, "Review".
- Checked that this request states every must-ask decision of `md_lab_acidosis` (the cut-off with 22 itself normal,
  and the stay rule with the ICU discharge and "48 hours included") and everything else the base request states, and
  that `reference.yaml` and `timelines.yaml` are copies of the base task's files.
- `request.md`: "older than 18" became "older than 18 (counting a year as 365 days)", as in the base task, so patient
  9207022's row follows from the request.
- `hidden_spec.yaml`, `timelines.yaml` (9207022's note) and `mutation_waivers.yaml` (reason) copied again from the
  base task after its review changes; only `task_id` differs.
- Tasks file: `changed_after_first_pass: request`.
- check_task after the review: PASS, 68 demo rows, 5 positive; 22 mutants, 0 surviving, 1 waived; no warnings.
