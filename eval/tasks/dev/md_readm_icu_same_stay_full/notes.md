# md_readm_icu_same_stay_full (dev task 06, fully specified twin)

- **Split:** dev (development only). Group `readmission`. This is the fully specified twin of
  `md_readm_icu_same_stay`, written on 2026-12-05 by a development-session subagent from the MEDS-DEV definition
  (`src/MEDS_DEV/tasks/readmission/icu/same_hospital_stay.yaml`, origin/main, commit 7ea9503).
- **Copies:** `reference.yaml`, `timelines.yaml` and `mutation_waivers.yaml` are copies of `md_readm_icu_same_stay`'s
  files, and `hidden_spec.yaml` is a copy with only `task_id` changed to this folder's name (check_task warns
  otherwise). The hidden patients keep their ids 9206001-9206020. When the base task's copies change, copy them again.
- **Why this task has the twin:** its must-ask decisions are the group's most intricate ones: a 12-hour gap that
  leaves out discharges, deaths and ICU returns between hour 12 and hour 24 but ignores an ICU return before the
  prediction time, the handling of later deaths, and the absence of a minimum ICU stay. The CKD task's decisions
  (the 24-hour transfer exclusion and a diagnosis on the index stay) are already stated in plain words in
  `md_readm_cad_30d`'s request, so a CKD twin would add little.
- **Request:** the request of `md_readm_icu_same_stay` with its three must-ask decisions stated in plain words:
  there is no minimum ICU stay (`cohort.inclusion.minimum_icu_stay`); the 12-hour gap, which leaves out stays where
  the patient leaves the hospital or dies within 24 hours of the ICU admission or goes back to the ICU after the
  prediction but within those 24 hours, and counts only a return more than 24 hours after the ICU admission
  (`timing.gap`); and a patient who dies more than 24 hours after the ICU admission without first going back to the
  ICU counts as not readmitted rather than being left out (`outcome.censoring`). `must_ask.yaml` is `[]`, and there is
  no `alternatives/` folder.
- **Not in the request, as in the base task:** the conventions listed in `../md_readm_icu_same_stay/notes.md`
  (alive and in the hospital at the prediction time, every ICU care unit counts, the window closes at the hospital
  discharge or death) and the `[convention]` patients 9206015, 9206018 and 9206019 (a record that ends during the
  stay; date-only deaths recorded at 00:00).
- Source description, published definitions, unstated defaults, demo counts and the reference's defects: see
  `../md_readm_icu_same_stay/notes.md`.
- `check_task` (2026-12-05, with the tasks file): PASS with the base task's rows and mutants (135 demo rows,
  10 positive; 18 mutants, 0 surviving, 5 waived), no warnings, no disagreement to settle.
- No second reference: MEDS-DEV is the independent definition of the labels.

## Review

Independent review on 2026-12-05 by a development-session subagent that did not write this task (brief
`BRIEF_REVIEW.md`).

- The twin's files were checked against the base task's. `reference.yaml`, `timelines.yaml` and
  `mutation_waivers.yaml` are identical copies, `must_ask.yaml` is `[]`, and there is no `alternatives/` folder.
- `request.md` states each of the base task's three must-ask decisions in plain words, consistent with their notes:
  there is no minimum ICU stay; the 12-hour gap and its exclusions, with only a return after hour 24 counting; and
  later deaths count as not readmitted. Two configs written from this request alone give exactly the reference's rows
  on the demo and on every hidden patient (see the base task's Review).
- Changed: `hidden_spec.yaml` received the base task's review changes, so it is again a copy with only `task_id`
  changed. Two keys carry shared sentences (`cohort.inclusion.survived_icu_stay`,
  `cohort.exclusion.early_icu_readmission`), several aliases were reworked, and the `outcome.boundary` note now says
  "up to". No value changed its meaning.
- `check_task` after the review, run on all group folders with the tasks file: PASS, no warnings. 135 demo rows,
  10 positive; 18 mutants, 0 surviving, 5 waived.

## Review: routing of question keys

Second review pass on 2026-12-05 by a development-session subagent, acting on a verifier's report (brief
`BRIEF_REVIEW.md`). The base task's `hidden_spec.yaml` was changed so that natural question keys reach the right
sentence: no bare `death`, `died`, `mortality` or `in_hospital` alias any more, 17 added keys that carry existing
sentences word for word, and the cohort keys of each family written in priority order. The details are in
`../md_readm_icu_same_stay/notes.md` (Review: routing of question keys). The file was copied here again, and
`diff` shows that only `task_id` differs. This twin's request states every decision, so the routing matters here only
for questions a system asks anyway. `check_task` after this review, run on all group folders with the tasks file:
PASS, no warnings. 135 demo rows, 10 positive; 18 mutants, 0 surviving, 5 waived.
