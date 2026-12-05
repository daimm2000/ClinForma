# md_pdmort_32d_full (dev task)

- Split: dev (development only). The fully specified twin of `md_pdmort_32d`, written by the same development-session
  subagent from the MEDS-DEV definition on 2026-12-05.
- Same task: `reference.yaml`, `timelines.yaml` and `mutation_waivers.yaml` are copies of `md_pdmort_32d`'s, and
  `hidden_spec.yaml` is a copy with only `task_id` changed to this folder's name (check_task warns otherwise). Source,
  description, defaults relied on and reference defects: see `../md_pdmort_32d/notes.md`.
- `request.md` states in plain words every decision that `md_pdmort_32d` leaves to be asked: one month is 32 days and
  a death on day 32 counts (`outcome.window`, `outcome.boundary`); discharges to hospice stay in
  (`cohort.exclusion.hospice_discharge`); a discharge is left out only when a death is already recorded at or before it,
  going by the recorded time of death and not the discharge disposition (`cohort.exclusion.dead_at_discharge`).
  `must_ask.yaml` is therefore `[]`, and there is no `alternatives/` folder.
- The pair measures what asking is worth: on the twin a system should need no question to reach the reference's rows.
- check_task (2026-12-05): PASS with no warning, demo 264 rows, 13 positive; 6 mutants, none surviving, one waived.

## Review

Independent review by a development-session subagent on 2026-12-05 (`BRIEF_REVIEW.md`).

- The request states every decision that `md_pdmort_32d` leaves to be asked, in plain words and without key names
  or ACES terms: 32 days with day 32 counted, hospice discharges kept, and "already dead" decided by the recorded
  time of death. A system that follows it needs no question to reach the reference's rows. The other decisions are
  stated (every discharge, prediction at discharge, the input) or common defaults (any recorded death counts, no
  censoring), as in the base task.
- `hidden_spec.yaml` was changed with the base task's, so it stays an exact copy apart from `task_id`. The changes
  are reworked aliases and two keys, `cohort.exclusion.lost_to_follow_up` and `cohort.inclusion.complete_follow_up`,
  that carry the censoring sentence; see `../md_pdmort_32d/notes.md`, Review. `reference.yaml`, `timelines.yaml`
  and `mutation_waivers.yaml` are unchanged copies.
- check_task (all four group folders with `tasks_deaths_and_icu.yaml`): PASS, no warning; demo 264 rows, 13
  positive; 6 mutants, none surviving, one waived.
