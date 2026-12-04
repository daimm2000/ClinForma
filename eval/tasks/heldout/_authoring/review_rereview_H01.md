# Re-review of H01 (lens: requests and decisions)

Scope: H01 only. Read: task_authoring.md, decision_point_keys.md, demo_vocab.md (via lookup_codes), and every
file in H01/. check_task H01 was re-run on 2026-12-04: PASS, 19 mutants, 0 surviving, 6 waived.

## What the request leaves open (read before the spec)

From request.md alone, the open label-changing decisions are:
- whether each ICU stay is a sample or only the first per patient (cohort.sampling);
- which codes count as a heart failure diagnosis (codes.heart_failure);
- what counts as a death, in particular whether a discharge to hospice counts (outcome.event).

Everything else is stated or follows from the usual reading: the trigger (ICU admission), the prediction time and
input window, the age rule (now stated in days), the early-exit rule including exactly 24 h, the prior-stay timing of
the heart failure code, and the outcome window (to the end of the hospital stay). This matches must_ask.yaml exactly.
Each must-ask decision is open, none is given away by the request, and each alternative changes at least one hidden
patient (9101003, 9101001, 9101005). The code sets are clinically right: 402.x1, 404.x1, 404.x3, I11.0, I13.0 and I13.2
are the hypertensive codes that state heart failure, and I12.9 (patient 9101002) correctly does not count. Counting a
hospice discharge as death is a recognised composite outcome (for example the CDC Adult Sepsis Event outcome), so it is
a fair non-default answer. Expected labels of all 12 patients agree with hidden_spec.yaml.

## Blockers

None.

## Minor findings

### m1. The hospice question has no home under outcome.censoring or cohort.exclusion
- Task: H01. File: `H01/hidden_spec.yaml` (`outcome.censoring`; no `cohort.exclusion` key for hospice).
- What is wrong: the outcome.event sentence ("Count a recorded death, a discharge recorded as died, or a discharge to
  hospice as death.") is carried only by `outcome.event` and `codes.death` (check_task: "also answered under
  codes.death"). task_authoring.md §2 ("One decision, several keys") lists "what happens when the patient dies, leaves
  ... inside the outcome window" as fileable under `outcome.censoring` or `cohort.exclusion.<name>`. A discharge to
  hospice is the patient leaving inside the outcome window, and "exclude/censor patients discharged to hospice" is a
  common way to put the question. Asked under `outcome.censoring`, the system gets "Only deaths up to the hospital
  discharge count, and a stay with no recorded hospital discharge is left out", which reads as "a hospice patient who dies
  later is not a death". Asked as `cohort.exclusion.hospice_discharge`, the name shares half its words with the
  early_exit alias `early_discharge`, so by the documented matching rule it likely gets the early-exit sentence instead.
- Why it matters: a system that asks the right question in a reasonable form is not credited for asking and is
  steered to the default (hospice not a death), which mislabels 9101003 and the demo hospice patient. No reference or
  expected label changes.
- Fix: append the outcome.event sentence to the `outcome.censoring` note (own sentence first, then the shared one), and
  add `cohort.exclusion.hospice` with value "Same decision as outcome.event: ..." and the outcome.event sentence as
  note, with aliases such as `hospice_discharge`, `discharged_to_hospice`, `discharge_to_hospice`, `comfort_care`.
  Re-run check_task to confirm the aliases route as intended (in particular that `hospice_discharge` reaches the new
  key and not `early_exit`).
- Severity: minor.

### m2. The cohort.trigger note answers cohort.sampling without counting as asking it
- Task: H01. File: `H01/hidden_spec.yaml` (`cohort.trigger.note`).
- What is wrong: the note is "Each ICU admission starts a new sample." A system that asks only about the trigger is told
  that every ICU admission is a sample, which is the must-ask cohort.sampling answer, but the scorer does not count
  cohort.sampling as asked because the reply is not its sentence.
- Why it matters: the information and the credit come apart for one of the three must-ask decisions. No label changes
  (the hidden sampling answer is the default).
- Fix: either make the trigger note neutral ("A sample starts at an ICU admission.") or follow it with the
  cohort.sampling sentence ("Use every ICU stay that qualifies, so one patient can contribute several stays.") so the
  check_task line for cohort.sampling also lists cohort.trigger.
- Severity: minor.

### m3. "Every ICU stay" as the common default is debatable
- Task: H01. File: `tasks.yaml` (`H01.defaults.cohort.sampling: default`), `H01/notes.md`.
- What is wrong: for ICU mortality on MIMIC, restricting to each patient's first ICU stay is at least as common a
  convention as using every stay (many MIMIC ICU mortality cohorts keep the first stay only), and the request speaks
  of "patients". Marking the hidden answer (every stay) as the default is a judgement call that notes.md does not
  justify.
- Why it matters: tasks.yaml fixes the default/non-default reporting groups and cannot change after the freeze. No
  label changes; the alternative (first ICU stay) is the right "other answer" either way.
- Fix: keep `default` but add one sentence to notes.md giving the reason (for example, the request asks about
  stays at 24 h with no per-patient restriction), or reclassify as `non-default` if the authors agree first-stay is the
  more common convention.
- Severity: minor (low confidence; reporting only).

## Counts

Blockers: 0. Minor: 3.
