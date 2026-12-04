# Re-review 2 of H08: the references

Scope: H08 only, through the references. I checked `H08/reference.yaml` against every key of `H08/hidden_spec.yaml`,
then checked `compare_refs.txt`, `H08/reference_g.yaml`, the three `H08/alternatives/` files and `H08/notes.md`. I reran
`check_task H08` (PASS; demo 51 rows, 0 positive, 28 patients; 21 mutants, 0 surviving, 3 waived) and
`compare_refs H08/ --other reference_g.yaml` (SAME on the demo data and on every hidden patient).

The reference implements every key as written:
- trigger: `^HOSPITAL_ADMISSION//.*`, one sample per admission.
- input window: from the start of the record to trigger + 24 h, end included. Its end is the prediction time.
- `early_exit`: [trigger, trigger + 24 h], both ends included, with no `^HOSPITAL_DISCHARGE//.*` (DIED included) and
  no `MEDS_DEATH`.
- `glucose_first_24h`: [trigger, trigger + 24 h], both ends included, with at least one glucose and none at or below
  140 or at or above 400. So both bounds are excluded, and results from before the admission are ignored.
- glucose codes: the three spellings, anchored with `$`, so lab results without a unit are left out as `notes.md`
  says. The same codes are used for the range and for the outcome.
- target: (prediction time, prediction time + 24 h], start excluded and end included, with no censoring constraint.
  The label is glucose below 70, 70 excluded.

I worked out every expected row in `timelines.yaml` (15 patients) by hand from `hidden_spec.yaml`. All of them are
right. `reference_g.yaml` folds `early_exit` and the glucose range into one window, which is equivalent. compare_refs
reports SAME, `notes.md` records it, and there is nothing to settle. Each alternative changes only its own decision,
and its first-line comment describes all of that change:
- `codes.glucose`: the four glucose regexes drop `ICU_CHART//225664//UNK`, for the range and for the outcome, as the
  decision covers both.
- `codes.glucose.threshold`: `hypoglycemia.value_max_inclusive` only.
- `cohort.inclusion.glucose_range`: the two bound flags only.

The three mutation waivers hold: the hypoglycemia predicate uses the same codes as the range window, so a glucose
below 70 at the prediction time already excludes the sample. Earlier minors (alias coverage of the 140/400 cut-offs,
the `[convention]` for a glucose at exactly 24 h, ICU-charted serum/whole-blood glucose not used, the back-to-back
transfer behind the `early_exit` start waiver) are already recorded in `notes.md`. I do not repeat them.

Blockers: 0. Minor: 1.

## Minor findings

### 1. H08: no hidden patient tests that glucose results from before the admission are ignored (Minor)

- File: `H08/timelines.yaml` (and `H08/notes.md`).
- What is wrong: `cohort.inclusion.glucose_range` (must-ask) says "Results from before the admission are ignored". The
  reference implements this by starting `glucose_first_24h` at the trigger. No hidden patient has a glucose before
  its admission: every one has a single admission and no ED or earlier results. Suppose a config checks the range over
  a window that starts earlier: from ED registration, from the start of the record (the `input` window), or from an
  earlier stay. It would reproduce every expected row. In MIMIC this is a realistic way to go wrong: ED labs are
  usually stamped before the `HOSPITAL_ADMISSION` time (181 ED registrations in the demo), and many patients have
  several admissions. The mutation check cannot find the gap, because it only flips flags and shifts durations; it
  never moves a window's anchor.
- Why it matters: the hidden patients cannot tell the intended window start from a wrong one. Only the demo rows
  might, and I did not measure whether they do, because the brief allows me to write no file other than this one. No
  reference row and no expected label is wrong.
- Fix: add one patient, written from `hidden_spec.yaml` as usual and tagged
  `[added-after-check]`, probing `cohort.inclusion.glucose_range`: `HOSPITAL_ADMISSION//EW EMER.//EMERGENCY ROOM` at
  08:00, lab glucose 450 at 06:00 the same day (in the ED, before admission), lab glucose 200 at 12:00, lab glucose 60
  at 30 h, discharged home on day 5. Expected: one row at admission + 24 h, label true. Rerun `check_task H08` and add
  one line to `notes.md`.
