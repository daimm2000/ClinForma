# Re-review 2 of H04 (lens: requests and decisions)

Reviewer: fresh subagent, 2026-12-04. Read: task_authoring.md, decision_point_keys.md, H04/request.md (first,
alone), then H04/hidden_spec.yaml, must_ask.yaml, notes.md, reference.yaml, alternatives/, timelines.yaml,
mutation_waivers.yaml, tasks.yaml (H04 entry), check_after.txt and compare_refs.txt (H04 sections), the
previous re-review (review_rereview_H04.md), demo_vocab.md, and the demo diabetes codes via lookup_codes.
Ran check_task H04: PASS, 108 rows, 20 positive, 33 patients, 14 mutants, 0 surviving, 2 waived.

Decisions request.md leaves open, written down before reading the hidden spec:
- what counts as a readmission (any admission, or only unplanned ones);
- the type 2 diabetes code set (usual reading: E11, ICD-9 250.x0/250.x2);
- what happens to stays followed by a death after discharge, which I first read as **probably settled** by
  "Use every hospital stay, leave out stays that end with the patient dying in the hospital" (see Blocker 1).
The request settles trigger, sampling, prediction time, the age rule (18 x 365 days), the diabetes time
range, the 30-day window and its inclusive end, and the in-hospital death exclusion.

Result: 1 blocker, 1 minor.

## Blocker 1: the request settles the post-discharge death decision that must_ask.yaml says is open

- Task: H04
- File: H04/request.md (with must_ask.yaml `outcome.censoring`, tasks.yaml `outcome.censoring: default`)
- What is wrong: the request says "Use every hospital stay, leave out stays that end with the patient dying
  in the hospital". Read as written, this is a complete statement of which stays are used: every stay, minus
  the stays that end in an in-hospital death. A stay whose patient dies at home 10 days after discharge is a
  hospital stay that does not end in an in-hospital death, so the request says to use it, and a used stay
  with no readmission can only be labelled false. That is exactly the hidden answer of `outcome.censoring`
  ("Patients who die after discharge without being readmitted stay in the data and count as not
  readmitted"). The other answer (alternatives/outcome.censoring.yaml: leave out stays followed by a death
  within 30 days) contradicts "use every hospital stay". The round-1 re-review fix sharpened this: the
  explicit "dying **in the hospital**" now contrasts directly with deaths outside it, so a careful analyst
  reads the out-of-hospital case as deliberately not excluded.
- Why it matters: `outcome.censoring` is one of only two must-ask decisions of the task. A system that
  takes the request at its word and does not ask is scored as missing a must-ask decision even though the
  request answered it; a system that asks gains nothing it did not already have. The decision therefore does
  not measure asking. Its hidden answer is also the default, so even the labels give no signal (9104005 and
  the 3 demo patients the alternative changes get the same rows from a literal reading of the request).
- Fix (either):
  - (a) Reword request.md so it states sampling without listing which stays are used, and drop the explicit
    in-hospital death clause (excluding index stays that end in death is the universal practice for
    readmission, so `cohort.exclusion.in_hospital_death` can stay a usual, non-must-ask decision; its note
    already answers it if asked). For example: "Predict 30-day hospital readmission for adult patients (18 or
    older at admission, a year counted as 365 days from the recorded birth date) with type 2 diabetes coded at
    this stay or an earlier one, making the prediction at discharge. A patient can contribute more than one
    stay, and a readmission that happens exactly 30 days after discharge counts." hidden_spec.yaml,
    reference.yaml, timelines.yaml and alternatives/ stay as they are; record the wording change in notes.md.
    If the in-hospital death clause is kept, it should not be phrased in a way that contrasts with deaths
    after discharge.
  - (b) Keep the request and take `outcome.censoring` out of must_ask.yaml (and tasks.yaml `defaults`); the
    task then has one must-ask decision and needs another genuinely open one to meet the 2-3 rule.
- Severity: Blocker (a must-ask decision is not really open in the request; the request gives away its
  answer).

## Minor 1: the censoring note does not cover a record that simply ends, although the value does

- Task: H04
- File: H04/hidden_spec.yaml (`outcome.censoring`, and the same note under
  `cohort.exclusion.death_after_discharge` and `cohort.inclusion.complete_follow_up`); must_ask.yaml answer
- What is wrong: the value says "a record that ends before day 30 without a readmission also gives label
  false", but the note, which is what the simulated user replies, speaks only of patients who die. The key
  `cohort.inclusion.complete_follow_up` has aliases `follow_up`, `minimum_follow_up` and `full_follow_up`, so
  a system that asks "should we require 30 days of follow-up?" receives a sentence about deaths, not about
  records that end. Many expected rows sit on this case: the last stay of 9104001, 9104002, 9104003,
  9104004, 9104007, 9104010 and 9104011 ends the record at discharge and is expected `false`; a follow-up
  requirement would drop those rows (and the last stay of most demo patients).
- Why it matters: in MIMIC data the usual reading (record end = not readmitted, guide §4 trap 3) gives the
  expected rows, so no label is wrong; but the answer to a must-ask key should settle everything its value
  settles.
- Fix: extend the note (in all three keys, word for word) and the must_ask answer, e.g. "Patients who die
  after discharge without being readmitted, and patients with no record after discharge, stay in the data
  and count as not readmitted."
- Severity: Minor (the usual reading gives the expected rows).

## Checked and found sound (no finding)

- `outcome.event` is open in the request; the note fully determines the regex (every admission type except
  ELECTIVE and SURGICAL SAME DAY ADMISSION; emergency, urgent and observation all count); the other answer
  changes 9104001, 9104007 and 1 demo patient. Non-default marking is fair (common default: any admission).
- Type 2 diabetes code set: E11.x and ICD-9 250.x0/250.x2 is the usual reading. In the demo, the excluded
  diabetes codes are E10.10 (type 1), 249.00 and E08.65 (secondary diabetes), each 1 patient, which a careful
  analyst would also leave out. No ICD-9 250.x1/250.x3 codes occur in the demo.
- Age rule, diabetes time range, 30-day window and inclusive boundary are stated in the request and match
  hidden_spec.yaml; boundary dates of 9104003/9104004 (discharge + 30 d = 2170-04-04 14:00) and
  9104010/9104011 (exactly 6570 days and 1 minute short) are correct.
- Every expected row follows from hidden_spec.yaml; the reference reproduces them; the compare_refs
  difference on 9104010 is settled correctly for reference.yaml.
