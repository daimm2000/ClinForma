# Re-review 2 of H11: requests and decisions

Scope: H11 only, from the requests lens. Only problems are listed. State checked: `check_after.txt` (PASS;
demo 8 rows, 1 positive, 7 patients; hospice alternative changes 9111011 and 1 demo patient; transfer
alternative changes 9111013 and 0 demo patients) and `compare_refs.txt` (SAME).

What `request.md` alone leaves open, read cold: which codes mean "coded with septic shock"; how "in the ICU
during that stay" is timed; and, only if the request is read narrowly, whether discharges to hospice and
transfers to another acute hospital are kept. The request settles the trigger, sampling, prediction time,
the in-hospital-death exclusion, the window start and end, and censoring.

## Blocker 1: the request's wording settles both must-ask decisions, and for the transfer decision it says the opposite of the hidden answer

- Task / file: H11, `request.md` (with `must_ask.yaml`, `hidden_spec.yaml` `cohort.exclusion.hospice` and
  `cohort.exclusion.acute_hospital_transfer`).
- What is wrong: the request says "Use every such stay, leave out stays that end with death in the hospital".
  "Such stay" means a stay with an ICU admission and a septic shock code. Read plainly, this sentence gives
  the full list of exclusions: every ICU and septic shock stay is used, and only in-hospital deaths are left
  out. That reading settles both must-ask keys:
  - `cohort.exclusion.hospice`: a hospice discharge is "such a stay" and does not end with death in the
    hospital, so the request already says it is kept. That is also the hidden answer, so the request gives
    away the answer the system is supposed to ask for.
  - `cohort.exclusion.acute_hospital_transfer`: a stay that ends with a transfer to another acute hospital is
    also "such a stay" and does not end with death, so the request says it is kept. The hidden answer
    (non-default) leaves it out, which contradicts the request.
  The phrase "Use every such stay" was meant to settle `cohort.sampling` (every stay rather than the first).
  But next to a single named exclusion, a careful analyst reads it as "no other exclusions". Both must-ask
  keys were added after the request was written (hospice in the independent review, transfer in re-review 1),
  and the sentence was not changed when they were added.
- Why it matters: a system that follows the request literally has no reason to ask about either decision.
  It is then counted as not having asked about hospice, even though the request answered it. On the transfer
  decision it is scored wrong (patient 9111013) for doing what the user wrote. In practice the task tests no
  open decision. It fails "the request gives away an answer the system should have to ask for" (hospice) and
  "a must-ask decision is not really open in the request" (transfer).
- Fix (wording only; no label, reference or alternative changes): write the sampling statement so that it does
  not read as a complete cohort definition, and stop listing exclusions. For example: "Predict death within 30
  days after hospital discharge for patients who were in the ICU and coded with septic shock during that
  hospital stay, making the prediction at discharge. A patient can contribute more than one stay. Count the
  30 days from the discharge time (a death recorded at the discharge time itself counts, and so does a death
  exactly 30 days after discharge), and count patients whose records end earlier without a death as
  survivors." Leaving out in-hospital deaths then becomes a usual decision. A careful analyst would not
  predict death after discharge for a stay that ends in death, and `cohort.exclusion.in_hospital_death` already
  holds the answer if asked. If the in-hospital-death clause must stay, make it clearly not the only
  exclusion ("stays that end with death in the hospital are left out, of course"), and drop "every such stay".
  Record the change in `notes.md` and set `changed_after_first_pass` (already `definition`; unchanged).

## Minor 1: the hospice `value` says only in-hospital deaths are excluded, which contradicts the transfer key

- Task / file: H11, `hidden_spec.yaml`, `cohort.exclusion.hospice.value`.
- What is wrong: the value reads "... only stays ending in HOSPITAL_DISCHARGE//DIED are excluded." This was
  written before `cohort.exclusion.acute_hospital_transfer` was added. Stays ending in `ACUTE HOSPITAL` are now
  excluded too.
- Why it matters: `hidden_spec.yaml` is what the references are written from, and it now contradicts itself.
  `reference.yaml` and `reference_g.yaml` both exclude transfers, so no label changes.
- Fix: "Stays that end in HOSPITAL_DISCHARGE//HOSPICE are kept in the cohort like any other live discharge;
  only the exclusions in cohort.exclusion.in_hospital_death and cohort.exclusion.acute_hospital_transfer
  apply."

## Minor 2: the transfer note does not say whether long-term acute care counts as "another acute-care hospital"

- Task / file: H11, `hidden_spec.yaml`, `cohort.exclusion.acute_hospital_transfer` (note and value).
- What is wrong: the note, which the simulated user says word for word, is "Leave out stays that end with a
  transfer to another acute-care hospital." The data also has `HOSPITAL_DISCHARGE//CHRONIC/LONG TERM ACUTE CARE`
  (9 events, 8 patients), a long-term acute-care hospital. The value's own reason, "the patient is still in
  hospital care, so the stay does not count as a discharge", applies to it just as well. The value keeps it,
  but the note does not say so. A system that asks and gets this sentence could reasonably exclude LTACH
  discharges as well.
- Why it matters: no label changes today. I ran the reference with the transfer predicate widened to
  `^HOSPITAL_DISCHARGE//(ACUTE HOSPITAL|CHRONIC/LONG TERM ACUTE CARE)$`, and the demo rows were identical
  (8 rows, 1 positive), and no hidden patient has an LTACH discharge. The sentence is still ambiguous on a code
  that exists in the vocabulary.
- Fix: end the note with "Discharges to long-term acute care are kept." Add the same to the value, or say so in
  `notes.md` if the sentence is meant to stay short.

## Minor 3: a question about the transfer decision filed under `cohort.trigger` gets an answer that implies transfers are kept

- Task / file: H11, `hidden_spec.yaml`, `cohort.trigger.note` (and the guide rule "One decision, several keys").
- What is wrong: whether a transfer to another acute hospital is a real discharge is a question about which
  discharges count, so a careful reader of `decision_point_keys.md` could file it under `cohort.trigger`.
  "Which event starts a sample" is phrased in terms of discharge in this task. Under that key the user replies
  "Each hospital stay is a sample, predicted at its discharge.", which suggests transfers stay in. The scorer
  then counts the decision as not asked. `check_task` reports the transfer sentence under "no other key".
- Why it matters: this affects only whether a system that asks is credited and answered correctly. The
  expected labels do not change.
- Fix: append the transfer sentence to `cohort.trigger.note` ("Each hospital stay is a sample, predicted at
  its discharge. Leave out stays that end with a transfer to another acute-care hospital."), as the guide
  prescribes for a key that has a decision of its own. Or record in `notes.md` why `cohort.trigger` is not a
  plausible key for this question.
