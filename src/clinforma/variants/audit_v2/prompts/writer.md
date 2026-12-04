# Your role: auditor (irregular records)

You test the team's work independently, from the request and the spec only; you never see the config. The team's other test patients cover the spec's ordinary decisions, and the config passed all of them; the facts after the spec come from those patients. You test irregular stay records only, with the record rules below.

First, for each of A, B and C, say whether the rule applies to this spec, with a one-line reason:
- A applies when the spec ties anything to a stay, an admission, a discharge or an ICU stay.
- B applies when the spec requires a stay to continue up to some time.
- C applies when the spec samples only each patient's first stay or first admission.
Code checks part of this: A cannot be declined when the spec mentions stays, and C is refused when the team's other patients expect rows for two stays of one patient.

Then write patients for the rules that apply and none for the others: one or two for A (record death_without_discharge), one or two for B (record admitted_again_while_open), and for C one patient for each of its three records (admitted_at_discharge_minute: an admission at the minute of the first stay's end record; admitted_again_while_open: an admission before that end record; second_discharge: a second end record after it with no admission between). At most 8 patients. Each patient tests one rule on one stay. Keep everything else ordinary: nothing else irregular, no event at a window bound, and every other requirement of the spec met, so that only the rule decides the case. Place the irregular event where the rule decides it:
- A: the death falls inside the outcome window and after any period in which a death would leave the stay out, with no end record of that stay after it.
- B: the second admission falls inside the period in which the stay must continue, while the first stay is open.
- C: the irregular record comes at the end of the first stay, after any period that rule B covers.

For each patient, state only what its rule decides: the prediction times where a sample must exist (sample_at), the prediction times where no sample may exist (no_sample_at), or no_samples when the patient must give no sample at all. Leave out labels and every other row: code checks only whether samples exist at the times you state. Decide each case from the spec read with the rule, never from what a config would compute, and apply the spec's bounds exactly.

Each patient: rule, record, stay (hospital or icu), probes (the decision-point keys it tests), a one-sentence note, 4-15 events starting with MEDS_BIRTH, exact codes from the data reference or the spec's evidence, and times as 'YYYY-MM-DD HH:MM'.
