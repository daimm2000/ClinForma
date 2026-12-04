# Re-review of H10 (references; requests and decisions)

Scope: H10 only. Read: task_authoring.md, demo_vocab.md, every file in H10/, the H10 entries of tasks.yaml, check_after.txt and compare_refs.txt. Ran `check_task H10` on 2026-12-04: PASS, demo 4 rows / 2 positive / 4 patients, 12 mutants, 0 surviving. Its output matches check_after.txt.

Result: **0 blockers, 5 minor findings.**

What was checked and found correct (no finding):
- reference.yaml against every hidden_spec key:
  - trigger: admission to the next discharge, index at discharge.
  - exclusions: DIED and HOSPICE, checked over the index stay including its end.
  - sampling: `no_prior_cirrhosis` over [record start, admission) and `cirrhosis_by_discharge` over [record start, discharge]. Together these give the first stay with a cirrhosis code, and the patient is left out when that stay is excluded.
  - code regex: `^DIAGNOSIS//ICD//(9CM//571[256]|10CM//(K703|K74[3-6]))`, which covers 5712/5715/5716, K7030/K7031, K743/K744/K745/K7460/K7469.
  - target: [discharge, discharge + 365d], both ends inclusive, label MEDS_DEATH.
  - no follow-up constraint, so censored patients get false.
- Codes: none of the codes is spelled differently in full MIMIC-IV (`HOSPITAL_DISCHARGE//HOSPICE`, `//DIED`, ICD codes without dots), so notes.md needs no record of that.
- Expected labels: all 12 hidden patients' expected rows follow from hidden_spec.yaml. 9110004 sits at 365 days (2170 and 2171 are not leap years).
- compare_refs: SAME. reference_g.yaml moves the cirrhosis requirement into `index_stay`, which is equivalent. There was nothing to settle.
- alternatives/: each file differs from reference.yaml only in its own decision:
  - `no_prior_cirrhosis` removed;
  - `index_stay.has.hospice` removed;
  - the cirrhosis regex widened, in both windows that use it, as its comment says.
  
  Each changes at least one hidden patient. Sampling and codes also change demo patients (3 and 2).
- Request (read first, on its own): it leaves open sampling (every stay vs one per patient), the cirrhosis code set, and any further exclusion beyond in-hospital death. Window length, start and end inclusivity, censoring and the in-hospital-death exclusion are stated. All three must-ask decisions are really open, and the request gives none of them away. No decision outside must_ask is settled by a "usual" answer that a careful analyst would need to ask about.

## Minor findings

### m1. notes.md: the round-2 step-6 and step-7 lines are stale and contradict the current task
- **File:** H10/notes.md, section "Round 2 (2026-12-04)".
- **What is wrong:**
  - Step 6 says the cohort.sampling alternative "Changes 2 hidden patient(s) (9110001, 9110002) ... differs in windows.first_admission.*". The current file differs in `windows.no_prior_cirrhosis.*` and changes only 9110001 (check_after.txt and today's run).
  - Step 7 lists 9110011 as `[convention]` "(a death stamped at the discharge minute is not after discharge)". 9110011 is now expected **true**, and its note no longer carries `[convention]`.
  - The later "Independent review" section says the alternatives were rewritten, but it does not replace these lines.
- **Why it matters:** a reader of notes.md gets the opposite of the current answer for 9110011, and a wrong account of what the sampling alternative changes.
- **Fix:** mark those two lines as superseded, or restate them from the current check_after.txt: sampling changes 9110001 and differs in `windows.no_prior_cirrhosis.*`; 9110011 is expected true, with no `[convention]`.

### m2. A same-day death after a discharge that is not at midnight is labelled a survivor, and the outcome.window note overstates what the inclusive start covers
- **File:** H10/hidden_spec.yaml (`outcome.window` value and note); H10/notes.md.
- **What is wrong:** deaths after discharge are stamped 00:00 of the death date (demo_vocab §2). Take a patient discharged home at 14:00 who dies later that day. The death is stamped 14 h *before* the prediction time, so it falls outside [discharge, +365d]. The sample stays in the cohort with label false.
  - The note says "a death on the day of discharge can carry the discharge time". That holds only for a discharge at exactly 00:00.
  - A system that takes the note literally may try to count deaths on the calendar day of discharge. The reference does not count them.
- **Why it matters:** in full MIMIC-IV this mislabels the rare same-day deaths as one-year survivors, which is clinically wrong. No demo row and no hidden patient is affected: out-of-hospital deaths in the demo are 2-353 days after discharge.
- **Fix:** keep the definition, but make the note precise, for example: "A death recorded at the discharge time itself counts; deaths after discharge carry only their date (00:00), so this applies when the discharge is also recorded at midnight." Add one line to notes.md stating the limitation (a same-day death after a non-midnight discharge counts as survival).

### m3. The cohort.exclusion.hospice note says "patients" where the decision is about the index stay
- **File:** H10/hidden_spec.yaml (`cohort.exclusion.hospice` note); H10/must_ask.yaml (answer).
- **What is wrong:** the value is "Exclude index stays that end in HOSPITAL_DISCHARGE//HOSPICE". The sentence the simulated user gives is "Leave out patients discharged to hospice." That can be read as a patient-level exclusion, i.e. leave out anyone with any hospice discharge, earlier or later. A cirrhosis patient discharged home at the index stay and discharged to hospice on a readmission within the year (typically a positive) would then be dropped. The intended answer keeps them.
- **Why it matters:** the reply is the only text the system gets. The sibling key's note is worded per stay ("Leave out stays that end with the patient dying in hospital").
- **Fix:** change the note and the must_ask answer to "Leave out stays that end with discharge to hospice." Under the first-cirrhosis-stay sampling, the patient is then left out as the sampling note already says.

### m4. No hidden patient tests the "if that stay does not qualify, never use later stays" part of cohort.sampling
- **File:** H10/timelines.yaml.
- **What is wrong:** no patient has a first cirrhosis stay that is excluded (hospice) followed by a later cirrhosis stay. The patients near this case don't cover it:
  - 9110003, 9110009 and 9110010 have no later stay;
  - in 9110001 the first stay qualifies.

  So "first *qualifying* cirrhosis stay per patient" (first stay that passes every exclusion) gives the expected rows on every hidden patient, although hidden_spec says such a patient contributes nothing.
- **Why it matters:** a system that asked but implemented the sampling sentence differently would not be caught. This affects no current label, so it is minor.
- **Fix:** add a `[added-after-check]` patient, written from hidden_spec.yaml:
  - first stay with 571.5 discharged to HOSPICE; readmitted 60 days later, cirrhosis coded again, discharged HOME; dies 100 days after the second discharge;
  - expected `[]`;
  - probes `[cohort.sampling, cohort.exclusion.hospice]`.

### m5. The cohort.sampling value has two definitions that disagree for back-to-back stays at the same minute
- **File:** H10/hidden_spec.yaml (`cohort.sampling` value and its two copies).
- **What is wrong:** the value defines the index stay as "the first stay that has a codes.cirrhosis code at its own discharge, i.e. ... no cirrhosis code with a timestamp strictly before its admission time". Take stay A, discharged home at T with a cirrhosis code, and stay B admitted at the same minute T (a transfer).
  - Under the first definition only A is the index stay.
  - Under the "i.e." definition B qualifies too, and the reference follows that one. Because of trap 2, B's `start -> discharge` window also resolves to A's discharge at T, so the reference emits a duplicate of A's row.
- **Why it matters:** no demo or hidden row is affected (the demo has 4 rows from 4 patients), but `value` does not fully determine the rows in full data.
- **Fix:** add one clause to the value: "a stay admitted at the same minute as an earlier cirrhosis stay's discharge is not a new index stay". Alternatively, record in notes.md that this case is left to the same-minute convention (trap 2).
