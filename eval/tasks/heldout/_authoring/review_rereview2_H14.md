# Re-review 2 of H14 (lens: requests and decisions)

Scope: H14 only. I read `request.md` alone first, then `hidden_spec.yaml`, `must_ask.yaml`, `notes.md`,
`tasks.yaml` (H14 entry), `reference.yaml`, `alternatives/`, `timelines.yaml`, `mutation_waivers.yaml`,
`check_after.txt`, `compare_refs.txt` and the earlier `review_rereview_H14.md`. I ran probe configs on the
demo data with `aces_runner`. They are in the scratchpad, and I changed no task file.

Decisions `request.md` leaves open, as I read it before the spec:
- which care units count as an ICU, for the exclusion and for the outcome;
- what happens to patients who are discharged or die in the 48 h without an ICU admission;
- whether an ICU admission in a later stay inside the 48 h counts as a "transfer".

The request settles the trigger, every admission, prediction at admission + 24 h, the input window, the
early-exit exclusion with its inclusive 24 h, the ICU-in-first-24-h exclusion, the 48 h window and its
inclusive end. The must-ask list (`codes.icu_admission` non-default, `outcome.censoring` default) matches
this reading. Earlier findings M1 and M2 (later-stay ICU admissions; the 24 h look-back used as a proxy)
are already recorded in `notes.md`, so I do not repeat them.

Result: 1 blocker, 2 minor.

## Blocker

### B1. A discharge that ends a back-to-back earlier stay excludes the next admission as an "early exit" (one demo row wrong)

- Task / files: H14; `hidden_spec.yaml` (`cohort.exclusion.early_exit` value), `reference.yaml`
  (`windows.first_24h.has.discharge`, start inclusive at the trigger).
- What is wrong: the value excludes an admission when *any* hospital discharge falls in
  [admission, admission + 24 h]. ACES merges events at the same minute, so a discharge of the *previous*
  stay at the same minute as the new admission also excludes it. The demo data has one such case. Patient
  10002930 is discharged from the stay admitted 2197-04-07 06:56 at 2197-04-08 19:37. At that same minute
  the patient is admitted again (`HOSPITAL_ADMISSION//URGENT//INTERNAL TRANSFER TO OR FROM PSYCH`). The new
  stay has no discharge, death or ICU admission in (19:37, +24 h], and it has a later discharge. The probe
  configs `p1`/`p4`/`p5`/`p8` confirm each of these facts, and `p8` confirms that this is the only demo
  admission that follows a still-open earlier stay or starts as one ends. The reference leaves this
  admission out. Under the request ("leave out admissions where the patient dies or is discharged within
  the first 24 hours"), and under the hidden note itself, the patient was not discharged from this
  admission in its first 24 h. It should be in the cohort with label false.
- Why it matters: on the demo data the reference's rows are the answer, and one of them is wrong (the
  reference gives 145 rows; the corrected config below gives 146 rows, 13 positive, 52 patients). A system
  that handles back-to-back stays correctly is marked wrong on this row. No hidden patient probes the case.
- Fix (definition change):
  1. `hidden_spec.yaml`, `cohort.exclusion.early_exit` value: "Exclude the admission if a
     `HOSPITAL_DISCHARGE//DIED` or `MEDS_DEATH` occurs from the admission up to and including
     admission + 24 h, or any hospital discharge occurs after the admission minute up to and including
     admission + 24 h. A non-death discharge at the admission's own minute ends a back-to-back earlier
     stay and does not exclude." The note can stay as it is.
  2. Rewrite `reference.yaml` from it. For example, in `first_24h` replace `discharge` with
     `died: {code: HOSPITAL_DISCHARGE//DIED}` (None, 0), and add a window `[trigger, trigger + 24h]` with
     `start_inclusive: False` and `discharge: (None, 0)`. I checked this config by hand: 146 rows,
     13 positive, 52 patients. 9114012 (dies on arrival) stays excluded.
  3. Add a hidden patient with stay A (admission 2170-02-25 08:00, discharge HOME 2170-03-01 08:00) and
     stay B (`HOSPITAL_ADMISSION//URGENT//INTERNAL TRANSFER TO OR FROM PSYCH` at 2170-03-01 08:00,
     discharge 2170-03-05 08:00), no ICU. Expected rows: 2170-02-26 08:00 false and 2170-03-02 08:00
     false. Then redo `alternatives/`, `reference_g.yaml` / compare_refs and the mutation check.
  - Cheaper option, which makes this minor: keep the definition, but state in the value and in
    `notes.md` that a discharge at the admission minute excludes even when it ends an earlier stay (an
    ACES same-minute artifact), and name demo patient 10002930. Choose this only if Howie accepts a
    reference that knowingly departs from the request on that row.

## Minor

### M1. The contested part of `outcome.censoring` (death in the 48 h without an ICU admission) is not probed, and another key's note gives the answer away without credit

- Task / files: H14; `timelines.yaml`, `hidden_spec.yaml` (`outcome.window` note,
  `cohort.exclusion.early_exit` aliases), `alternatives/outcome.censoring.yaml`.
- What is wrong:
  - The only patient that probes this decision, 9114008, is discharged home at 40 h. That patient is
    "not transferred" on any reading. The case a careful analyst would actually ask about is a death on
    the ward within the 48 h without an ICU admission (a competing risk, often comfort care), and no
    patient has it.
  - The alternative leaves out every discharge or death in the window, positives included. That is a
    weaker "most plausible other reading" than leaving out only deaths, or only exits without a prior ICU
    admission.
  - The `outcome.window` note ("...counts even if the patient was discharged and readmitted in between")
    implies that discharged patients stay in the cohort. A system that asks only about the window
    therefore learns the censoring answer, but is not credited with asking it.
  - The early-exit alias `short_stay` is just as natural a name for "stays too short to observe the 48 h".
    A question under it gets the early-exit sentence, not the censoring one.
- Why it changes no label: the hidden answer is the default, and the current rows are correct.
- Fix:
  - Add a patient who dies (`HOSPITAL_DISCHARGE//DIED` and `MEDS_DEATH` at 40 h) without an ICU
    admission. Expected: one row, false. Probes: `outcome.censoring`.
  - Append the censoring sentence to the `outcome.window` note, or drop the "discharged and readmitted"
    clause from it.
  - Remove `short_stay` from the early-exit aliases, or append the censoring sentence to that key's note.

### M2. `notes.md` round-2 step-4 claim is still unqualified

- Task / file: H14; `notes.md` (Round 2, Step 4).
- What is wrong: the step still says that every key whose hidden answer differs from the usual definition
  is stated in `request.md` or is must-ask. Re-review 1 recorded that `outcome.window` (later-stay ICU
  admissions count) is neither, but the claim itself was left as it was.
- Why it changes no label: no demo or hidden patient has an ICU admission in a later stay inside the 48 h.
- Fix: add "except `outcome.window` (see Re-review 1, M1)" to that line.
