# Review of the references (H01-H15)

Lens: for every key of `hidden_spec.yaml`, does `reference.yaml` implement the intended answer exactly: trigger,
window bounds and their inclusivity, predicates and codes (including the unit spellings and regex complements that
`notes.md` records for the full data), and the label? Also: were the `compare_refs.txt` differences settled correctly
and recorded, and does each file in `alternatives/` change only its own decision?

## What I checked and found correct

- Every reference was read against every hidden_spec key. In all 15 tasks the trigger, the prediction time, each window's
  start, end and inclusivity, the `has` constraints and the label match the hidden values. The age windows (`end - 6570d` /
  `end - 23725d`) have the right start inclusivity: inclusive age at 6570 d in H01, H04, H06 and H12, strictly older in H15.
- The code families match the hidden regexes exactly: HF incl. 402.x1/404.x1/404.x3/I11.0/I13.0/I13.2 (H01), malignancy/ESRD/ESLD
  (H02), risk factors (H03), T2D fifth digit 0/2 (H04), CKD 3-5 (H05), asthma/COPD (H06), cirrhosis (H10), septic shock +
  severe sepsis (H11), ESRD (H12). The unit spellings follow notes.md: exact `//mg/dL`, `//mEq/L` and `//g/dL` lab codes, so `//UNK`
  and `//N/A` results do not count. H08's finger-stick is anchored as `ICU_CHART//225664//UNK$`. The complement regexes in
  H04 (`^HOSPITAL_ADMISSION//([^ES]|E[^L]|S[^U])`) and H14 (all care units except Neuro Stepdown / Neuro Intermediate) select exactly
  the intended values among the nine admission types and nine care units.
- H13's construction (label `icu_admission` in `[record start, first ICU discharge - 72 h]`, with `first_only` guaranteeing that the
  only ICU admission there is the trigger) correctly gives "stay >= 72 h".
- compare_refs: H04 9104010 and H06 9106006 (admitted exactly 6570 d after birth; the hidden spec says inclusive) and the three H13 demo
  patients and 9113010 (the reference measures the first ICU discharge, as the hidden spec does) were all settled in favour of
  the reference. That is correct, and each settlement is recorded in its notes.md. The other 12 tasks are SAME and say so.
- alternatives/: all 25 files differ from their reference only in the paths that their decision needs. Shared predicates
  (H08 glucose, H14 ICU admission, H07 both potassium items) are changed together, and the first-line comment says so. None
  was written from another alternative.
- A fresh `check_task H*/ --tasks tasks.yaml` gives the same result as check_after.txt: all PASS, 0 surviving mutants, and the
  single H08 warning.

## Findings

### 1. H10: the request's own wording contradicts the hidden answer of the must-ask `cohort.sampling` (Blocker)

- Files: `H10/request.md`, `H10/hidden_spec.yaml` (`cohort.sampling`, `cohort.inclusion.first_admission`,
  `cohort.exclusion.readmission`), `H10/reference.yaml` (`windows.first_admission`).
- What is wrong: the request says "patients with liver cirrhosis coded at that stay or an earlier one". The hidden
  answer uses only each patient's first hospital admission in the record, and drops the patient if that stay has no
  cirrhosis code. Under that answer the index stay never has an earlier stay, so "or an earlier one" can never apply,
  and the request's wording presupposes later stays as index stays. Clinically, the hidden answer drops every patient
  whose cirrhosis is first coded at a later admission (hidden patient 9110002). That is not how a cirrhosis cohort
  is normally drawn: one would take the first stay at which cirrhosis is known.
- Why it matters: the request points a careful reader towards "later stays can be index stays", so the must-ask
  decision does not look open. The scored answer then rests on a reading that the request argues against and that makes
  poor clinical sense.
- Fix: either (a) change the hidden answer to "each patient's first stay with a cirrhosis code by its discharge; if
  that stay ended in death or hospice, the patient contributes no sample". In ACES this is `windows.first_admission.has:
  cirrhosis: (None, 0)` instead of `admission: (None, 0)` (demo 3 -> 4 rows, 2 positive). It stays non-default against
  "every stay" and makes the request's clause meaningful. Re-derive the expected rows of 9110001/9110002, rewrite
  `alternatives/cohort.sampling.yaml`, and mark `changed_after_first_pass: definition`. Or (b), the minimal fix: drop
  "or an earlier one" from request.md (and from notes.md "Used as"), and accept the clinical oddity.

### 2. H02: "cancer" is treated as usual but is a label-changing question a careful analyst would ask (Blocker)

- Files: `H02/hidden_spec.yaml` (`codes.malignancy`), review.md class "usual", `H02/must_ask.yaml`.
- What is wrong: the request (and the Chia criterion) excludes "limited life expectancy due to cancer". The hidden
  answer counts any malignant neoplasm code (ICD-9 140-208, all ICD-10 C codes, including non-melanoma skin cancer C44)
  coded within 365 days. Whether "limited life expectancy due to cancer" means any cancer, or only metastatic or
  active cancer, is a real clinical choice. It is not stated and it is not must-ask. It changes labels: a metastatic-only
  variant of the reference (`9CM//19[6-9]|10CM//C7[7-9]`, run with aces_runner) gives 112 rows / 9 positive / 85 patients
  on the demo, against 104 / 8 / 81.
- Why it matters: a system that asks is told "No preference; use the usual definition". A system that picks the
  narrower reading is scored wrong on demo rows, with no way to learn the intended answer.
- Fix: state it in the request ("cancer (any malignant tumour)"). Or make `codes.malignancy` must-ask (a third
  decision): add a hidden patient whose only malignancy code within 365 days is a non-metastatic one, and an alternative with
  the metastatic-only regex.

### 3. H08: `cohort.inclusion.glucose_range` is marked default, but its hidden answer is the less common reading (Minor)

- Files: `tasks.yaml` (H08 `defaults`), `H08/notes.md`.
- What is wrong: "between 140 and 400 mg/dL" is usually read as inclusive. The hidden answer (both bounds exclusive) is
  therefore the non-default one, yet tasks.yaml and notes.md call it default. The alternative file (inclusive) is right
  either way.
- Why it matters: the non-default count used to report results goes from 12/25 to 13/25. No label changes.
- Fix: mark it `non-default` in tasks.yaml and in notes.md (only before the freeze).

### 4. H04 vs H05: the same timing decision is "usual" in one task and must-ask in the other (Minor)

- Files: `H04/hidden_spec.yaml` (`cohort.inclusion.type2_diabetes`, class usual in review.md), `H05/must_ask.yaml`
  (`cohort.inclusion.ckd_stage_3_5`).
- What is wrong: both tasks predict at discharge, and both qualify the stay with a diagnosis "from this stay or any
  earlier stay". H05 makes this must-ask (default). The H04 request ("adult patients ... with type 2 diabetes") leaves the
  same question open and calls it usual. The answers agree, so no reference or label is wrong.
- Why it matters: the set treats one decision inconsistently. A system that asks in H04 gets "No preference".
- Fix: state "coded at this stay or an earlier one" in H04's request (as H06, H10 and H12 do), or note in review.md why it is
  usual in H04.

### 5. H03 (also H07, H08, H14): "coded at a stay that ended at or before this admission" cannot hold at "at" (Minor)

- Files: `H03/request.md`, `H03/hidden_spec.yaml` (`cohort.inclusion.stroke_risk_factor`, `cohort.exclusion.early_exit`),
  `H03/reference.yaml` (`windows.first_24h.start_inclusive: True`), `H03/mutation_waivers.yaml`.
- What is wrong: a previous stay discharged at exactly this admission's minute (a back-to-back transfer) is exactly
  the "at" case that the request and the hidden value allow. But its `HOSPITAL_DISCHARGE` lies inside `first_24h` (start
  inclusive), so the reference excludes the admission as an "early exit". The waiver for
  `risk_factor_history.end_inclusive` relies on that. The early_exit value literally says "any hospital discharge", so the
  reference follows the hidden value. The note, however, means this stay's discharge. The same start-inclusive exit
  window appears in H07, H08 and H14 (hospital-admission triggers).
- Why it matters: no demo or hidden patient changes, and the case is rare.
- Fix: none required. Optionally, word the early_exit value as "the discharge that ends this stay", or drop "at or"
  from H03's request.

### 6. H14 and H15: an ICU admission in a new hospital stay inside the outcome window counts (Minor)

- Files: `H14/hidden_spec.yaml` (`outcome.event`, `outcome.window`), `H15/hidden_spec.yaml`, both references (`windows.target`).
- What is wrong: the target window is a fixed 48 h (H14) or 12 h (H15) and is not cut at the index stay's discharge. A
  patient discharged and readmitted directly to an ICU inside the window is labelled "transferred to the ICU". The hidden
  values do not say whether that counts; "transfer" suggests the same stay. The H14 censoring value ("discharged ...
  without an ICU admission ... label false") neither settles it nor rules it out. No patient probes it.
- Why it matters: no current label depends on it, but the hidden spec does not determine those rows.
- Fix: add a sentence to `outcome.window` in both tasks: "an ICU admission belonging to a later hospital stay inside the
  window also counts" (or "does not", and then end the target window at the index discharge).

### 7. Death stamped at the discharge minute: [convention] patients the system cannot ask about (Minor)

- Files: `H06/timelines.yaml` 9106012, `H10/timelines.yaml` 9110011, `H11/timelines.yaml` 9111010, `H12/timelines.yaml` 9112011;
  the `outcome.window` notes of these tasks.
- What is wrong: each expected label (no event) rests on "outcome window starts after the discharge, exclusive". The
  hidden value states this, but no note sentence does, so asking cannot reveal it. Clinically, a date-only death record at
  the same 00:00 as a live discharge means the patient died on the day of discharge, which many analysts would count.
- Why it matters: the labels follow the hidden values and are tagged `[convention]`, as the guide requires. But in H06
  and H12, which are fully specified, a careful system can lose a row without any way to ask.
- Fix: append to each `outcome.window` note "a death recorded at the discharge minute itself is not counted". Or leave
  these patients out of scoring.

## Counts

Blockers: 2. Minor: 5.
