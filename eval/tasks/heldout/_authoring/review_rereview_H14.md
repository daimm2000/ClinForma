# Re-review of H14 (lens: requests and decisions)

Scope: H14 only. Read first: `request.md` alone, then `hidden_spec.yaml`, `must_ask.yaml`, `notes.md`,
`tasks.yaml` (H14 entry), `reference.yaml`, `alternatives/`, `timelines.yaml`, `mutation_waivers.yaml`,
`check_after.txt`, `compare_refs.txt`. Probe configs (scratchpad only, no task file changed) were run on
the demo data with `aces_runner`.

Decisions `request.md` leaves open, read before the spec: which care units count as an ICU (for the
exclusion and the outcome); what happens to patients discharged or dying in the 48 h without an ICU
admission; whether an ICU admission in a later stay counts as a "transfer"; how "ICU treatment during the
first 24 hours" is operationalised in the data. Settled by the request: trigger, every admission, prediction
at admission + 24 h, input window, early-exit exclusion and its inclusive 24 h boundary, 48 h window and its
inclusive end.

Result: 1 blocker, 3 minor.

## Blocker

### B1. `cohort.exclusion.icu_in_first_24h` is not really open in the request, and its "common default" is a misreading of it

- Task / files: H14; `must_ask.yaml`, `notes.md` (must_ask section), `tasks.yaml` (`defaults`),
  `alternatives/cohort.exclusion.icu_in_first_24h.yaml`.
- What is wrong: the request restricts the cohort to patients "who do not require intensive care unit
  treatment during their first 24 hours". A patient who is in the ICU when the hospital admission is
  recorded is receiving ICU treatment during the first 24 hours, so the request itself excludes them. The
  notes call the opposite reading (only ICU admissions from the hospital admission on exclude) the common
  default, tag the hidden answer non-default, and use that reading as the alternative. The decision changes
  labels only for such patients. On the demo data the alternative changes exactly two admissions
  (10004457 2141-12-18, 10013049 2114-06-21). A probe config (the alternative plus a window requiring that
  the next ICU event after the hospital admission is an ICU discharge) shows that both patients are in the
  ICU at the hospital admission time and stay there into the first 24 h. The alternative keeps them with
  label false, as "not transferred to the ICU". The hidden patients that the alternative changes
  (9114011, 9114013) are also in the ICU at admission. The round-1 review flagged this situation as a
  blocker (B7) because the kept rows contradicted the request. That confirms a careful analyst would not
  keep these patients, so the "default" is not a default. A literal overlap reading ("no ICU stay overlapping
  the first 24 h") gives the hidden rows on every hidden patient and every demo patient. A system that never
  asks therefore loses nothing.
- Why it matters: asking about this decision can never pay off. The must-ask count is inflated, and the
  non-default tally in `tasks.yaml` (13 of 25) counts one decision that is not really non-default.
- Fix (either):
  1. Remove the key from `must_ask.yaml` and from `defaults` in `tasks.yaml`, delete
     `alternatives/cohort.exclusion.icu_in_first_24h.yaml`, and keep the hidden answer. H14 keeps two
     must-ask decisions (codes.icu_admission non-default, outcome.censoring default), which is still within
     2-3. Update the notes (the request settles it) and set the non-default count to 12/24.
  2. Or reword the request so the pre-admission question is genuinely open without contradicting the hidden
     answer. "Patients not admitted to the ICU in their first 24 hours" would not work, because the hidden
     answer would then contradict the request. Unless such wording is found, use option 1.

## Minor

### M1. The `outcome.window` hidden answer is not the usual reading of "transferred to the ICU", but it is neither stated nor must-ask (no label changes)

- Task / files: H14; `hidden_spec.yaml` (`outcome.window`), `notes.md` (round 2, step 4).
- What is wrong: the hidden answer says the 48 h window is not cut at the index discharge, so an ICU
  admission in a later hospital stay counts. A "transfer to the ICU" is ordinarily an in-stay event. A
  careful analyst would restrict the outcome to the index stay without asking. `notes.md` claims that every
  key whose hidden answer differs from the usual definition is stated or must-ask; this one is neither.
- Why it changes no label: no hidden patient is discharged and readmitted to an ICU within the window. On
  the demo data, a probe config whose outcome window ends at the index discharge gives the same 13 positives
  as the reference.
- Fix: make the hidden answer the in-stay reading (it gives the same rows), or keep it and correct the
  notes' step-4 claim. Do not add a patient that would make it label-changing unless the key is also made
  must-ask.

### M2. The pre-admission rule is a fixed 24 h look-back on ICU admission events, not "in ICU during the first 24 h" (no label changes)

- Task / files: H14; `hidden_spec.yaml` (`cohort.exclusion.icu_in_first_24h`, `cohort.inclusion.no_icu_first_24h`).
- What is wrong: the rule excludes an admission when an ICU admission event falls in
  [admission - 24 h, admission + 24 h]. That differs from the clinical intent in both directions:
  - An ICU stay that began more than 24 h before the recorded admission and is still running is kept, with
    label false.
  - An ICU admission less than 24 h before the new admission, but belonging to an earlier stay that ended
    (ICU discharge and hospital discharge before the new admission), excludes the new admission. Yet that
    patient is not in intensive care during the new admission's first 24 h.
- Why it changes no label: neither case occurs in the demo. A probe of the reference plus "in ICU at
  admission" gives 0 rows. The alternative changes only the two ongoing-stay patients, both inside 24 h.
  No hidden patient sits in either case either; 9114014 is at 24 h 30 min with the ICU stay ended, and is
  kept under both readings.
- Fix: state the value as "no ICU stay overlapping [admission, admission + 24 h]", or say in `notes.md` that
  the 24 h look-back is a proxy chosen because ACES cannot express overlap directly, and that the two cases
  above are knowingly mis-handled.

### M3. Outdated "Used as" line in notes.md

- Task / file: H14; `notes.md`, Source criterion section.
- What is wrong: it says only ICU admissions "between hospital admission and the prediction time (24 h)"
  exclude. Since the independent-review fix, the window starts 24 h before the hospital admission.
- Fix: update the line to match `hidden_spec.yaml`.
