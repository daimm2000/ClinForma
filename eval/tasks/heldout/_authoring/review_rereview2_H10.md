# Re-review 2: H10 (references and requests)

Scope: H10 only. Read: task_authoring.md, decision_point_keys.md, demo_vocab.md, every file in H10/, the H10
entries of tasks.yaml, check_after.txt and compare_refs.txt. Ran `check_task H10` (PASS; demo 4 rows, 2
positive, 4 patients; 12 mutants, 0 surviving) and aces_runner on the reference and the sampling alternative.

Checked and found correct (not listed below): every hidden_spec key is implemented exactly by reference.yaml
(trigger, index_stay bounds and has, no_prior_cirrhosis ending strictly before admission, cirrhosis_by_discharge
inclusive of the discharge, target [discharge, discharge + 365d] with both ends inclusive, label MEDS_DEATH,
no censoring constraint); the cirrhosis regex matches the stated ICD-9/ICD-10 codes in the undotted form used in
the data, and HOSPITAL_DISCHARGE//DIED and //HOSPICE are spelled as in the data, so there is no full-data
spelling to record; all 13 expected rows follow from hidden_spec.yaml (I recomputed each, including the
365-day boundary on a non-leap year and the zero-length stay 9110012); compare_refs is SAME and notes.md says so;
each file in alternatives/ differs from reference.yaml only in its own decision (regex only; has.hospice only;
the no_prior_cirrhosis window only), and each comment matches the change.

## Blockers

### B1. The request's "or an earlier one" states the opposite of the hidden sampling answer

- Files: H10/request.md; H10/hidden_spec.yaml (cohort.inclusion.cirrhosis, value and note).
- What is wrong: the request says the cohort is "patients with liver cirrhosis coded at that stay or an
  earlier one", i.e. a discharge qualifies when cirrhosis was coded at an earlier stay. Under the hidden
  cohort.sampling answer, a stay with any cirrhosis code before its admission is never used
  (reference.yaml `no_prior_cirrhosis`). The stays that the clause "or an earlier one" adds are therefore
  exactly the stays that the hidden answer removes, and none of them can ever be a sample. The independent
  review flagged this clause as "could never apply" (notes.md, blocker references #1 / requests B4); the fix
  changed which stay is used, but the clause still can never apply. The cohort.inclusion.cirrhosis note
  repeats it to the system: "A cirrhosis code from this stay or any earlier stay qualifies."
- Why it matters: a careful analyst reads the clause as the user saying that later stays of patients with
  known cirrhosis belong in the cohort, i.e. as an answer to the sampling question, and the request then
  gives away the wrong answer to a must-ask decision. decision_point_keys.md files "an inclusion criterion
  ... and its time range relative to the trigger" under cohort.inclusion.<name>, so a system that asks
  whether cirrhosis must be newly coded at the index stay (cohort.inclusion.cirrhosis, or
  incident_cirrhosis, which matches it by containment) is told "this stay or any earlier stay qualifies",
  builds every stay with cirrhosis by discharge, and gets 9110001 (two rows instead of one) and 9110013 (one
  row instead of []) wrong, with the user's own answer as its justification. The cohort.sampling sentence
  is not under cohort.inclusion.cirrhosis, so that question also does not count as asking it.
- Fix: drop the clause from request.md ("Predict death within one year (365 days) after hospital discharge
  for patients with liver cirrhosis, making the prediction at discharge. ..."; the rest unchanged). Under the
  hidden sampling the cirrhosis look-back changes no label, and its hidden value (any code at or before the
  index discharge) is the usual definition. Rewrite the cohort.inclusion.cirrhosis note so it no longer
  implies later stays qualify, e.g. "Cirrhosis must be coded by the end of the stay; the stay's own
  diagnoses count.", then append the cohort.sampling sentence word for word and the codes.cirrhosis sentence
  (One decision, several keys). Record in notes.md and set changed_after_first_pass accordingly (it is
  already `definition`). Re-run check_task and compare_refs (the reference does not change).
- Severity: Blocker.

## Minor

### m1. No exclusion-family key carries the sampling sentence for a "prior cirrhosis" question

- File: H10/hidden_spec.yaml.
- What is wrong: the hidden sampling is equivalent to "leave out stays of patients whose cirrhosis was
  already coded at an earlier stay". A system may file that as cohort.exclusion.prior_cirrhosis (or
  known_cirrhosis, previous_cirrhosis). No exclusion key or alias matches these names
  (readmission/hospice/in_hospital_death aliases share no word with them), so the question gets "No
  preference; use the usual definition".
- Why it matters: a correctly asked must-ask question is not credited and the system is steered to the
  default; it changes no expected label.
- Fix: add cohort.exclusion.prior_cirrhosis ("Same decision as cohort.sampling: ...", the sampling note word
  for word) with aliases such as known_cirrhosis, previous_cirrhosis, earlier_cirrhosis, cirrhosis_before,
  incident_cirrhosis; check that check_task accepts them.
- Severity: Minor.

### m2. codes.cirrhosis leaves out K71.7 (toxic liver disease with fibrosis and cirrhosis)

- File: H10/hidden_spec.yaml (codes.cirrhosis); H10/notes.md.
- What is wrong: the ICD-10 list (K70.3, K74.3-K74.6) omits K71.7, which ICD-10-CM titles "toxic liver
  disease with fibrosis and cirrhosis of liver" and which common ICD-10 cirrhosis code lists include. The
  note lists what does not count (alcoholic hepatitis, fatty liver, liver failure, portal hypertension) but
  says nothing about K71.7, and the task marks this answer as the common default.
- Why it matters: K717 does not occur in the demo data, so no demo or hidden label changes; on full data
  (DIAGNOSIS//ICD//10CM//K717) a system using a standard list would differ from the reference.
- Fix: add K717 to the regex (`10CM//(K703|K717|K74[3-6])`) and the note, or state in notes.md that K71.7 is
  deliberately left out and absent from the demo.
- Severity: Minor.

### m3. A death on the day of a daytime discharge is labeled a survivor

- File: H10/hidden_spec.yaml (outcome.window note); H10/notes.md.
- What is wrong: post-discharge deaths are date-only (00:00), so a patient discharged at 14:00 who dies later
  the same day has a death record before the discharge and gets label false: a decedent counted as a
  one-year survivor. The note states this, but no request or patient addresses it, and clinically the
  natural reading is that the patient died within the year.
- Why it matters: no demo death falls on its discharge day (trap 5: 2-353 days) and no hidden patient has
  one, so no label changes in this set; it is a set-wide convention (H06, H11, H12) and would mislabel
  real cases on full data.
- Fix: keep it as a set-wide convention, but record in notes.md that it is a known limitation of the
  date-only death times; or compare death and discharge by date (count a same-day death) across the set.
- Severity: Minor.

## Counts

Blockers: 1. Minor: 3.
