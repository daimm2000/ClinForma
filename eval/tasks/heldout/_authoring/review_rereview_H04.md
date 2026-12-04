# Re-review of H04 (lens: requests and decisions)

Reviewer: fresh subagent, 2026-12-04. Read: task_authoring.md, H04/request.md (first, alone), then
H04/hidden_spec.yaml, must_ask.yaml, notes.md, timelines.yaml, reference.yaml, alternatives/,
mutation_waivers.yaml, tasks.yaml (H04 entry), check_after.txt and compare_refs.txt (H04 sections), demo_vocab.md.

Decisions request.md leaves open, read before the hidden spec: what counts as a readmission (any admission
or only unplanned ones), and what happens to stays followed by a death after discharge without a readmission.
These match must_ask.yaml (outcome.event, outcome.censoring). The request settles trigger, sampling (every
stay), prediction time (discharge), the age rule (18 x 365 days), type 2 diabetes from this stay or an earlier
one, the 30-day window and its inclusive end. The type 2 diabetes code set (E11, ICD-9 250.x0/250.x2) is the
usual reading, and the demo has no other type 2 code family.

Result: 1 blocker, 0 minor.

## Blocker 1: the request's "leave out patients who die in the hospital" contradicts the hidden stay-level exclusion

- Task: H04
- File: H04/request.md (with hidden_spec.yaml `cohort.exclusion.in_hospital_death` and timelines.yaml patient 9104009)
- What is wrong: request.md says "Use every hospital stay, leave out **patients** who die in the hospital".
  Read as written, this removes every stay of a patient who dies in hospital at any stay. hidden_spec.yaml
  removes only the **stays** that end in `HOSPITAL_DISCHARGE//DIED` ("Leave out stays that end with the
  patient dying in hospital"), and the decision is not in must_ask.yaml, so the system is expected to take it
  from the request.
- Why it matters: the two readings give different labels.
  - Hidden patient 9104009 (type 2 diabetes stay discharged home, then a stay 60 days later that ends in
    death): expected one row (2170-03-05 14:00, false); under the patient-level reading the expected rows
    are `[]`.
  - Demo data: I ran the reference with a patient-level exclusion added (no `HOSPITAL_DISCHARGE//DIED`
    anywhere in the record, before or after the index stay; config in the scratchpad, not kept in the task
    folder). It gives 104 rows, 19 positive, 30 patients instead of 108 rows, 20 positive, 33 patients:
    4 rows of 3 patients (10005817, 10015931 incl. one positive, 10037861) disappear.
  A system that follows the request literally is therefore scored wrong on a decision the request was
  meant to settle; the expected label of 9104009 is wrong under the request's own wording. The sibling
  readmission task H05 already uses the stay-level wording ("stays that end in death are left out").
- Fix: in request.md replace "leave out patients who die in the hospital" with "leave out stays that end
  with the patient dying in the hospital" (or "stays that end in death", as in H05). No change to
  hidden_spec.yaml, reference.yaml, timelines.yaml or alternatives/; record the wording change in notes.md
  (tasks.yaml already has `changed_after_first_pass: definition`, which stays).
- Severity: Blocker (an expected label and the demo rows depend on a reading the request's wording does
  not support, for a decision that is not must-ask).

## Checked and found sound (no finding)

- outcome.event is open in the request, the hidden answer (every admission type except ELECTIVE and
  SURGICAL SAME DAY ADMISSION) is fully determined by the note, and its other answer changes 9104001,
  9104007 and 1 demo patient. Counting AMBULATORY OBSERVATION as unplanned is debatable clinically, but the
  note says observation admissions count and leaving AMBULATORY OBSERVATION out changes no demo row
  (checked: 108 rows, 20 positive either way).
- outcome.censoring is open, marked default (keep with label false), and its other answer changes 9104005 and
  3 demo patients; the note and the must-ask answer agree.
- Age rule: the request now states 18 x 365 days, so 9104010/9104011 are determined by the request.
- Type 2 diabetes codes: E11.x and ICD-9 250.x0/250.x2 ("type II or unspecified type") is the standard
  reading; insulin-use codes (Z79.4, V58.67) are rightly not included; the only type 1 code in the demo is E10.10.
