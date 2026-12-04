# Re-review 2: H01 (requests and decisions lens)

Reviewer: fresh subagent. Read: task_authoring.md, H01/request.md first (alone), then hidden_spec.yaml, must_ask.yaml, notes.md, reference.yaml, alternatives/, timelines.yaml, mutation_waivers.yaml, tasks.yaml (H01 entry), check_after.txt and compare_refs.txt (H01 lines). Ran check_task H01: PASS, 21 demo rows (7 positive), 19 mutants, 0 surviving, 6 waived. Looked up the hospital-discharge and heart-failure codes with lookup_codes.

## Request read alone

Decisions request.md leaves open:
- which codes count as heart failure (428/I50 only, or wider);
- whether a discharge to hospice counts as in-hospital death;
- every ICU stay, or only the first per patient.

Settled by the request: ICU-admission trigger, adult age (365-day years, inclusive), HF from an earlier stay, prediction at +24 h, input up to then, early-exit exclusion (death, ICU discharge or hospital discharge, with exactly 24 h counted as within), outcome window to the end of the hospital stay.

These match must_ask.yaml (outcome.event, codes.heart_failure, cohort.sampling). The hidden answers do what the request says on every point it settles. The code set (I11.0, I13.0, I13.2, 402.x1, 404.x1, 404.x3 plus 428/I50) is clinically correct, and the regex matches exactly those codes. Each alternative changes at least one hidden patient that probes its key. I found no blockers.

## Findings

### m1 (Minor): the request says "in-hospital death", but the hidden answer counts hospice, and notes.md does not say why that decision is still open
- File: H01/notes.md (and request.md wording)
- Problem: The request asks for "in-hospital death". The hidden answer counts a discharge to hospice as death. Patient 9101003 is discharged alive to hospice and dies at home 20 days later, and is labelled true. Read literally, "in-hospital death" leaves hospice out, so someone could argue that the request settles this decision rather than leaving it open.
- Why it matters: The decision is defensible as must-ask, because "in-hospital death or discharge to hospice" is a common composite in ICU mortality work and a careful analyst would ask about it. But notes.md only lists the default and the hidden answer. It gives no reason why the request's wording leaves the point open. A later reviewer could reopen it as a "not really open" blocker. No label changes.
- Fix: Add one sentence to notes.md under "Decisions left out of request.md". Say that hospice discharge is a known analyst choice for in-hospital mortality, often counted as a death-equivalent, so the request's "in-hospital death" does not settle it. Keep the request as it is.

### m2 (Minor): "leave out patients" when the exclusion applies per ICU stay
- File: H01/request.md
- Problem: The request says "leave out patients who die or leave the ICU or the hospital within those first 24 hours". Under the hidden spec (cohort.exclusion.early_exit, together with cohort.sampling = every stay), the exclusion applies to each ICU stay. A patient whose first ICU stay ends early still contributes later stays that qualify. "Leave out patients" can be read as dropping the patient altogether, which runs into the must-ask sampling decision.
- Why it matters: This is wording only. No hidden patient has an early-exit stay followed by a stay that qualifies, so no label is affected. The usual reading is per stay.
- Fix: Change it to "leave out ICU stays in which the patient dies or leaves the ICU or the hospital within those first 24 hours (exactly 24 hours included)". This does not change the request's meaning or any must-ask decision.

### m3 (Minor): the codes.heart_failure probe relies on a coding omission, and notes.md does not say so
- File: H01/notes.md (patient 9101001 in timelines.yaml)
- Problem: ICD-10-CM I11.0/I13.0/I13.2 and ICD-9 402.x1/404.x1/404.x3 carry a "use additional code" instruction for the type of heart failure (I50.x / 428.x). A correctly coded record therefore almost always contains a 428/I50 code as well. Patient 9101001 has I11.0 alone, and on the demo data the alternative changes 0 patients: all 4 demo I110 patients and the 4 I130 patients are caught by 428/I50 or fall outside the cohort anyway.
- Why it matters: The decision does change a label (9101001), and incompletely coded stays do occur in real data, so this is not a blocker. A reader may still ask whether the patient is realistic. No label changes.
- Fix: Add one line to notes.md. Say that 9101001 represents a stay coded with the hypertensive combination code but without the additional I50 code, which happens in practice, and that this is the only situation in which the codes.heart_failure decision changes a label.

### m4 (Minor): date-only death records on the discharge day are not covered
- File: H01/hidden_spec.yaml (outcome.censoring / outcome.boundary values)
- Problem: Out-of-hospital deaths are date-only (00:00). Suppose a patient is discharged alive (home, SNF) and dies later the same calendar day. Their MEDS_DEATH would be stamped 00:00 of the discharge day. That is before the discharge time and inside the outcome window, so the reference would count it as an in-hospital death. This contradicts the clinical meaning and the note "anything after the discharge time does not [count]".
- Why it matters: According to the guide (trap 5), demo out-of-hospital deaths fall 2-353 days after the last discharge, so no demo or hidden label changes. The definition is only imprecise for other data.
- Fix: Record the edge case in notes.md as outside the demo. Optionally add to the outcome.censoring value: "a date-only MEDS_DEATH (00:00) on the day of an alive discharge is an out-of-hospital death". Do not change the reference unless the demo ever contains such a case.

## Counts

Blockers: 0. Minor: 4.
