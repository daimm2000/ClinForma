# Authoring log (held-out tasks H01-H15)

Times are UTC from the session transcript (local time is UTC-5; the first round ran on the evening of 2026-12-03 local time). The authoring session and every subagent ran on claude-opus-5-5.

## Part A: history up to the first review (written in round 2, step 1c, from the session transcript)

### Files of the repo (../ClinForma/ClinForma/) opened other than by running the kit commands

- Authoring session, round 1: none. Every command that named the repo was a kit command (`clinforma.tools.lookup_codes`, `clinforma.tools.aces_runner`, `clinforma.eval.check_task`), an attempt to run a kit module that does not exist (`clinforma.tools.build_timeline`, `clinforma.eval.build_timeline`, `clinforma.build_timeline`, `clinforma.tools.timeline`, `clinforma.eval.timelines`, each with `--help`), or the repo's `.venv/bin/python` used as the interpreter for my own scripts (they import only `yaml`, `json`, `re`, `datetime` and run the kit modules as subprocesses; they read workspace files only). No file under `src/`, `docs/` or elsewhere in the repo was opened, listed or grepped.
- The workspace copies of task_authoring.md, decision_point_keys.md and demo_vocab.md that round 1 used were already in the workspace (dated 2026-12-03 12:00) before the session started; the session did not copy them.
- Step-2 subagents (15): none. From their transcripts (read only now, in round 2): each read its own `H??/hidden_spec.yaml` and the three workspace documents (by Read, `cat`, `sed`, `grep`), ran `ls` in the workspace root, ran `aces_runner` and `lookup_codes`, and wrote only its `reference.yaml`. The H13 subagent also read a persisted tool-output file of its own `cat` command. None opened anything under `../ClinForma/`.
- Round 2, step 1a: `cp ../ClinForma/ClinForma/docs/task_authoring.md` and `cp ../ClinForma/ClinForma/docs/demo_vocab.md` into the workspace, as instructed (hashes in Part B).

### Step 2: the subagents that wrote reference.yaml

- One subagent per task, H01-H15, launched 01:52:18-01:53:24 on 2026-12-04, after every task's hidden_spec.yaml was written (last write 01:51:40). Type: general-purpose (built in), run in the background. Model: claude-opus-5-5 (the default; no model named in the call).
- Exact prompt, identical for every task except the task id (shown as HXX):

```
You are the step-2 subagent for held-out task HXX in the workspace /Users/gin/Desktop/COMSE6998/ClinForma-heldout (its CLAUDE.md describes the whole authoring process; you only do step 2 for this one task, not the authoring session's work).

Steps:
1. Read /Users/gin/Desktop/COMSE6998/ClinForma-heldout/HXX/hidden_spec.yaml. Read the reference documents in the workspace: task_authoring.md (especially §4 on ACES), decision_point_keys.md and demo_vocab.md.
2. Write /Users/gin/Desktop/COMSE6998/ClinForma-heldout/HXX/reference.yaml: an ACES config (es-aces 0.8.2) that implements every field of hidden_spec.yaml exactly, from hidden_spec.yaml alone.
3. From the workspace, run `../ClinForma/ClinForma/.venv/bin/python -m clinforma.tools.aces_runner HXX/reference.yaml` and fix reference.yaml until it loads and runs. You may also use `../ClinForma/ClinForma/.venv/bin/python -m clinforma.tools.lookup_codes` to check codes.

Rules:
- Read only HXX/hidden_spec.yaml and the three reference documents. Do not open any other file in HXX (request.md, must_ask.yaml, notes.md, anything else) or in other task folders, and nothing under ../ClinForma/ (only run the two commands above). Do not run check_task.
- Write and change only HXX/reference.yaml; create no other files.
- If a kit command itself fails (not your config), do not patch it; report the error.
- Your final reply is exactly "DONE", or "FAILED: " followed by the error. Do not describe, summarise or quote the configuration you wrote.
```

- Final message of each of the 15: exactly `DONE` (a confirmation only; no config text).
- Note on the reading restriction: the subagents read the workspace's CLAUDE.md implicitly (it is loaded into every session in the workspace), as the prompt's first sentence assumes.

### Was any reference.yaml opened before step 4?

No. The first `check_task --no-mutation` run on all tasks was at 02:00:56; the first command that printed a reference.yaml was at 02:02:14 (settling step 4 and preparing step 5). Before that the session only ran `ls H*/reference.yaml | wc -l` (01:56:12) to see that all 15 files existed.

### Edits to a hidden_spec.yaml after that task's reference.yaml existed

None. Every hidden_spec.yaml was written between 01:46:26 and 01:51:40 and not changed afterwards in round 1 (the only later commands that touch hidden_spec.yaml read it).

### Kit failures so far

- `clinforma.tools.build_timeline` (and `clinforma.eval.build_timeline`, `clinforma.build_timeline`, `clinforma.tools.timeline`, `clinforma.eval.timelines`): "No module named ..." on `--help`. Reported to Howie; his answer (round 2): build_timeline is a function that check_task calls, nothing to do.
- No other kit command failed. (One YAML parse error in round 1 came from my own timelines.yaml, an unquoted colon in a note, not from the kit.)

## Part B: round 2 (Howie's message of 2026-12-04)

### Step 1

- a. Copied docs/task_authoring.md and docs/demo_vocab.md. Hashes, all as expected:
  - task_authoring.md 0b98c21bdc19723a9a588cd68bc940888d085e05a1219bf9cfcb1d3e2da9e641
  - decision_point_keys.md 65249ebf4c23d0790feba3a7bebda2e5a76e15999bf3b02da5a8032e123eea70
  - demo_vocab.md b259a8b5e9b65d3354e97c45caec51371dadaa4b4edf32d589da5a9140b2ede2
- b. Read the whole new task_authoring.md, decision_point_keys.md and demo_vocab.md §2.
- c. This file.
- d. Created .claude/settings.local.json in the workspace (there was none) with the 25 deny rules. Checks: the Read tool now refuses `../ClinForma/ClinForma/README.md` ("File is in a directory that is denied by your permission settings"); `$PY -m clinforma.eval.check_task H01` still runs (it prints FAIL because `alternatives/` does not exist yet, as expected; no permission error). The `src/**` rule stays.

### Step 2: new checks before any change

`check_task H*/ > check_before.txt`, kept in the workspace. Result: every underspecified task FAIL only because `alternatives/` was missing; H03, H06, H09, H12, H15 PASS. No check-2 error (no diagnosis/procedure/DRG/HCPCS event away from a discharge time), no check-3 error (no zero-length window with `has`), no check-8 warning (no codes recorded at discharge used after the prediction time), no surviving threshold mutant, no alias error, no invalid waiver file, no waived mutant that changes demo rows. One warning: H08 gives a single label value on the demo data (0 positives). No check crashed.

### Step 3: tasks that had to change

- 3a (check 2): nothing to do; no hidden patient had such a code away from a discharge time.
- 3b (check 8): nothing to do; no warning.
- 3c (check 3): nothing to do; no zero-length window with `has` in any reference.
- 3d: every predicate in every reference checked against hidden_spec.yaml (table per task in review.md). Diagnosis families are anchored prefix patterns; exact lab codes are exact. Two hidden_spec values listed the demo's values where they meant a complement:
  - H04 `outcome.event`: old regex `^HOSPITAL_ADMISSION//(EW EMER\.|URGENT|DIRECT EMER\.|OBSERVATION ADMIT|EU OBSERVATION|DIRECT OBSERVATION|AMBULATORY OBSERVATION)//` (the seven non-elective admission types in the demo); new: every admission type except ELECTIVE and SURGICAL SAME DAY ADMISSION, including types not in the demo, regex `^HOSPITAL_ADMISSION//([^ES]|E[^L]|S[^U])` (ACES regexes have no look-ahead).
  - H14 `codes.icu_admission`: old regex `^ICU_ADMISSION//(Medical|Surgical|Cardiac|Coronary|Trauma|Neuro Surgical)` (the seven demo units other than Neuro Stepdown / Neuro Intermediate); new: every care unit except Neuro Stepdown and Neuro Intermediate, including units not in the demo, regex `^ICU_ADMISSION//([^N]|N[^e]|Ne[^u]|Neu[^r]|Neur[^o]|Neuro[^ ]|Neuro [^IS]|Neuro S[^t]|Neuro I[^n])`.
  - Reason: 3d (a family written as the demo's list). The demo has all nine MIMIC-IV admission types and all nine care units, so on the demo (and on full data with the same values) the rows do not change; the new patterns also hold if the full data have further values.
  - Both tasks were redone as CLAUDE.md orders, treated as a definition change (the stronger reading): old reference.yaml moved out of the folder unread (scratchpad/old_ref/); a fresh general-purpose subagent (claude-opus-5-5, same prompt as round 1 with the task id; final message exactly "DONE", no config text) wrote each new reference.yaml from the new hidden_spec.yaml; I re-derived every patient's expected rows from the new hidden_spec.yaml without opening the new reference (no patient's events or rows changed: every patient uses an admission type / care unit whose status is the same under both regexes); then check_task with the mutation check. Both PASS on the first run: no disagreement, 0 surviving mutants, the existing waivers still apply.
  - Demo counts before -> after: H04 108 rows, 20 positive, 33 patients -> 108, 20, 33; H14 147 rows, 13 positive, 53 patients -> 147, 13, 53.
- 3e: no reference selects fluid-output, infusion, `LANGUAGE//` or `TRANSFER_TO//` codes. Tasks that use lab or chart items (H07, H08, H09): the note (and value) of the key that defines the measurement now says that results without a unit do not count (`codes.creatinine`, `codes.potassium`, `codes.glucose`, `codes.hemoglobin`). H08's finger-stick item is itself recorded without a unit (ICU_CHART//225664//UNK, a code that also occurs in the full data per Howie's comparison); its note says it counts in that spelling. The configs already used exactly these codes, so this added precision and changed no config; I did not treat it as a definition change and did not redo these tasks (see step 7 for tasks.yaml).
- Drug predicates: none in any task.

### Step 4: classes

Every key of every task classed as stated / must-ask / usual (review.md). Keys whose hidden answer differs from the usual definition and that were neither stated nor must-ask:
- H01 and H02 `cohort.exclusion.early_exit`: an exit at exactly 24 h counts as within the first 24 h. Added "(exactly 24 hours included)" to both requests.
- H02 `codes.end_stage_renal_disease`: stage 5 CKD (585.5, N18.5) counts as end-stage renal disease. Request now says "end-stage renal disease (including stage 5 chronic kidney disease)".
- H13 `cohort.sampling` (first ICU stay only): already stated in H13's request ("Use only each patient's first ICU stay; ICU readmissions are not included again"), so nothing to add.
No decision changed; nothing redone.

### Step 5: one decision, several keys; aliases

- Every parametric key now has 4-8 aliases (with the core word where no other key of the task could be meant).
- Added keys (value "Same decision as <key>: ..."; note = the must-ask key's note word for word): H01 codes.death, cohort.inclusion.first_icu_stay, cohort.exclusion.icu_readmission; H04 codes.readmission, cohort.exclusion.death_after_discharge, cohort.inclusion.complete_follow_up; H07 cohort.exclusion.discharge_or_death_in_window, cohort.inclusion.full_outcome_window; H08 cohort.exclusion.glucose_out_of_range; H10 cohort.inclusion.first_admission, cohort.exclusion.readmission; H13 cohort.exclusion.icu_death, cohort.inclusion.survived_icu_stay; H14 cohort.exclusion.discharge_or_death_in_window, cohort.inclusion.full_outcome_window, cohort.inclusion.no_icu_first_24h.
- Existing keys that got a must-ask sentence after their own: H01 cohort.inclusion.heart_failure (codes.heart_failure); H02 cohort.exclusion.limited_life_expectancy (codes.end_stage_liver_disease); H05 cohort.inclusion.ckd_stage_3_5 (codes.ckd_stage_3_5); H07 outcome.event (codes.potassium.threshold); H08 outcome.event (codes.glucose, codes.glucose.threshold); H10 cohort.inclusion.cirrhosis (codes.cirrhosis); H11 cohort.inclusion.septic_shock (codes.septic_shock); H13 outcome.event (outcome.boundary); H14 outcome.event (codes.icu_admission).
- A first attempt also appended sentences into three keys that are themselves must-ask (H08 glucose_range, H08 codes.glucose.threshold, H14 icu_in_first_24h); check_task then no longer found those keys' own sentences elsewhere (it matches a must-ask key's whole note). I reverted to the saved hidden_spec files and reran without those three appends.
- The "also answered under" lines (check_after.txt) were read and are the intended ones. request.md, must-ask answers, references and expected rows unchanged; nothing redone.

### Step 6: alternatives

25 files written, each from its task's reference.yaml (comments removed), one decision changed, first line `# Other answer: ...`. Every file changes at least one hidden patient that probes its key, differs from reference.yaml only in the paths its decision needs, and no warning was printed (no subset files, no empty files). No must-ask key was removed; no patient had to be added.

### Step 7: tags, threshold patients, tasks.yaml

- No surviving threshold mutant, so no threshold patient added.
- `[added-after-check]` on the 49 patients written in round 1's mutation round (after each task's first check_task run). No other patient was written or changed after its task's first run: the round-1 transcript shows only appended patients after 02:00:55 UTC, and in round 2 no events or expected rows changed (H04/H14 patients re-derived unchanged).
- `[convention]` on 7 patients whose rows rest on a boundary that neither request.md nor any note states: 9102003 (code exactly 365 days before), 9107010 and 9108013 (lab exactly at 24 h counts as "in the first 24 hours"), 9106012, 9110011, 9111010, 9112011 (a death stamped at the discharge minute is not "after discharge").
- tasks.yaml written. changed_after_first_pass: H04, H14 `definition` (redone under 3d; the meaning on the data did not change, but hidden_spec values changed, so the stronger value); H01, H02 `request` (step 4); all others `unchanged`. H07, H08, H09 got the 3e unit sentence in a hidden_spec value; I judged it not a change of meaning (the values already named the exact unit codes) and kept `unchanged`; if Howie reads it as a meaning change, these three become `definition`. No must-ask list changed in any task; no hidden answer changed meaning in round 1 after the first pass.

### Step 8a

`check_task H*/ --tasks tasks.yaml > check_after.txt`: all 15 tasks and tasks.yaml PASS; 0 surviving mutants; one warning left (H08 single label value on the demo; reason in H08/notes.md).

### Step 8b: second reference

- `second_reference H*/ --force` (run after every hidden_spec.yaml was final): wrote reference_g.yaml for all 15 tasks (gemini-3.8-flash; 17 calls, 458,333 tokens, $3.154 billed). No failure, so no fallback reference_b.yaml was needed.
- `compare_refs H*/ --other reference_g.yaml > compare_refs.txt`: SAME for 12 tasks. Differences, each settled against hidden_spec.yaml and recorded in the task's notes.md:
  - H04 9104010 and H06 9106006 (admitted exactly 6570 days after birth): hidden_spec says inclusive, so the reference is right; reference_g.yaml is wrong.
  - H13, 3 demo patients (10001217, 10021938, 10031757): reference_g.yaml counts an ICU discharge of a later ICU stay within 30 days; hidden_spec.yaml measures the first ICU discharge. Two probe configs (scratchpad, run with aces_runner) showed that these patients' first ICU stays end before 72 h, so the reference is right. Added hidden patient 9113010 ([added-after-check]; expected rows from hidden_spec.yaml before check_task was run on it); the reference reproduces it and reference_g.yaml does not.
- No hidden_spec.yaml and no reference.yaml changed while settling, so no alternatives file was rewritten and no second reference was regenerated. check_after.txt and compare_refs.txt were regenerated after adding 9113010 and are from the final state (all PASS; tasks.yaml PASS; one warning, H08, reason in notes.md).

### Step 8c: kit version (right after the last check_task pass)

- `git -C ../ClinForma/ClinForma rev-parse --short HEAD`: 6cb8601
- last commit that changed the kit: d546941 (as required)
- `shasum -a 256 task_authoring.md`: 0b98c21bdc19723a9a588cd68bc940888d085e05a1219bf9cfcb1d3e2da9e641

### Step 9: records

- notes.md of every task: a "Round 2" section (source wording, each step's changes, the other answer of each must-ask decision with the patients it changes, tags, the warning left, the second-reference comparison). The Chia citations stay: each criterion was read from its corpus file in this session (copied verbatim by script in round 1; all 16 citations re-checked against the files in round 2 and identical).
- review.md rewritten (summary table; per task the request, the key table with classes and other answers, the predicate table; points for Howie).
- No kit failure in round 2. The kit was not patched. Nothing under ../ClinForma/ was opened other than by running kit commands and the two `cp` commands of step 1a and the three `git` commands of step 8c.

## Part C: independent review (Howie's message of 2026-12-04)

Done on 2026-12-04, before the freeze. Fresh subagents, each with no context from the authoring, read the set through one lens. Every blocker went to a further fresh subagent given only the finding as written, the task folder's path and the guide's path; it returned confirmed or refuted with the reason (a refuted blocker is not a finding). Confirmed blockers were fixed as the guide says; a minor finding was fixed when the fix was quick, otherwise recorded in the task's notes.md. The reviews are kept in the workspace as review_*.md.

### Round 1: three reviewers on the whole set

| Reviewer (lens) | File | Blockers | Minor findings |
|---|---|---|---|
| References: does reference.yaml implement every hidden_spec.yaml key; compare_refs settlements; alternatives | review_references.md | 2 | 5 |
| Requests and decisions, read as a careful clinical data analyst | review_requests.md | 7 | 10 |
| Tests: hidden patients, expected labels, mutation waivers | review_tests.md | 1 | 7 |

| Blocker | Task | Verdict | What changed |
|---|---|---|---|
| references #1: the request's "coded at that stay or an earlier one" contradicts the hidden first-stay-in-record sampling | H10 | confirmed | Definition: cohort.sampling (and its two added keys) is now each patient's first stay with a cirrhosis code; if it ends in death or hospice, no sample. New reference by a fresh subagent; alternatives rewritten; 9110002 relabelled; added 9110012, 9110013. |
| requests B4 (same issue as references #1) | H10 | confirmed | Same fix. |
| references #2: "cancer" classed usual, but any malignancy vs metastatic-only changes labels | H02 | confirmed | Request: "cancer (any malignant tumour)"; codes.malignancy note covers non-melanoma skin cancer. Value and reference unchanged. |
| requests B1: patient 9101011 at exactly 18 x 365 days, the request said only "adults" | H01 | confirmed | Request: "18 or older at ICU admission, a year counted as 365 days from the recorded birth date". |
| requests B2: the same age boundary | H04 | confirmed | Same wording added to the request. |
| requests B3 and tests B1: a date-only death record at a 00:00 live discharge was labelled "no death" | H06, H10, H11, H12 | confirmed (both) | Definition: outcome.window and timing.gap start inclusive; the note and the request say a death recorded at the discharge time itself counts; 9106012, 9110011, 9111010, 9112011 relabelled true. New references for H06, H10, H11, H12. |
| requests B5: "septic shock" included severe sepsis without shock (995.92, R65.20) | H11 | confirmed | Definition: codes.septic_shock is 785.52 / R65.21 only and no longer must-ask; new must-ask cohort.exclusion.hospice; 9111001, 9111002 relabelled []; added 9111011, 9111012. |
| requests B6: the outcome.event answer left observation admissions undecided (8 of 20 demo positives depend on it) | H04 | confirmed | The outcome.event and codes.readmission notes and the must-ask answer add "while emergency, urgent and observation admissions all count". Value and reference unchanged. |
| requests B7: patients already in the ICU at hospital admission were kept as "not requiring ICU" | H14 | confirmed | Definition: the exclusion also covers an ICU admission in the 24 h before hospital admission; new reference; added 9114011-9114014; two waivers. |

Minor findings of round 1: fixed where quick (H01 waiver reason, H02 waiver removed and patients 9102012/9102013 added, H04/H06/H12/H15 impossible newborn patients removed and the age-window flag waived, H08 glucose_range marked non-default, H09 waiver removed and 9109015 added, H14/H15 outcome.window sentence on a later stay); the rest recorded in each task's notes.md (section Independent review).

### Re-review 1: one fresh reviewer per changed task

Each task changed in round 1 went to one fresh reviewer, with the round-1 brief and the lens that found its blocker (files review_rereview_HNN.md).

| Task | Blockers | Minor findings |
|---|---|---|
| H01 | 0 | 3 |
| H02 | 0 | 4 |
| H04 | 1 | 0 |
| H06 | 0 | 4 |
| H08 | 0 | 2 |
| H09 | 0 | 3 |
| H10 | 0 | 5 |
| H11 | 1 | 3 |
| H12 | 0 | 3 |
| H14 | 1 | 3 |
| H15 | 0 | 3 |

| Blocker | Task | Verdict | What changed |
|---|---|---|---|
| "leave out patients who die in the hospital" contradicts the stay-level exclusion | H04 | confirmed | Request: "leave out stays that end with the patient dying in the hospital". |
| cohort.exclusion.icu_in_first_24h is settled by the request, so asking cannot pay off | H14 | confirmed | No longer must-ask (must_ask.yaml, tasks.yaml defaults, alternative removed); values, reference and patients unchanged. |
| outcome.boundary changes a label only for a 00:00 discharge, so it is not a realistic decision | H11 | confirmed | Definition: the request states the boundary; new must-ask cohort.exclusion.acute_hospital_transfer (non-default); new reference by a fresh subagent; alternatives rewritten; added 9111013; one waiver. |

Minor findings of re-review 1 and what was done with each are in the "Re-review 1" section of each task's notes.md.

### Re-review 2 (the last round): one fresh reviewer per task changed in re-review 1

Same brief and lens per task as in re-review 1 (files review_rereview2_HNN.md). This was the second and last re-review round allowed; no further reviewer was run after its fixes.

| Task | Blockers | Minor findings |
|---|---|---|
| H01 | 0 | 4 |
| H02 | 0 | 1 |
| H04 | 1 | 1 |
| H06 | 0 | 2 |
| H08 | 0 | 1 |
| H09 | 0 | 2 |
| H10 | 1 | 3 |
| H11 | 1 | 3 |
| H12 | 0 | 2 |
| H14 | 1 | 2 |
| H15 | 0 | 1 |

| Blocker | Task | Verdict | What changed |
|---|---|---|---|
| "Use every hospital stay, leave out stays that end with the patient dying in the hospital" settles the must-ask outcome.censoring | H04 | refuted ("use every hospital stay" answers sampling; deaths after a live discharge remain the open competing-risk question; the other answer changes 9104005 and 3 demo patients) | Nothing. |
| "coded at that stay or an earlier one" can never apply under the first-cirrhosis-stay sampling, and the cohort.inclusion.cirrhosis note repeated it | H10 | confirmed | Wording only: request says "patients with liver cirrhosis"; the cohort.inclusion.cirrhosis note now carries the sampling and code sentences; new key cohort.exclusion.prior_cirrhosis (minor m1). Reference, alternatives and rows unchanged. |
| "Use every such stay, leave out stays that end with death in the hospital" reads as the full list of exclusions: gives away hospice and contradicts the hidden transfer answer | H11 | confirmed | Wording only: the clause is replaced by "A patient can contribute more than one stay."; in-hospital death becomes usual. Reference, alternatives and rows unchanged. |
| The early-exit rule counted a discharge at the admission minute (the end of a back-to-back earlier stay); one demo row wrongly dropped (10002930) | H14 | confirmed | Definition: a live discharge counts only after the admission minute, a death from the admission minute on; new reference by a fresh subagent; alternatives rewritten; added 9114015-9114018; three waivers on the end of early_death replace two stale ones; demo 145 -> 146 rows. |

Minor findings of re-review 2 were fixed where quick (H01 request wording, H04 censoring note, H06 index-stay wording, H08 and H09 added patients, H10 prior_cirrhosis key, H11 hospice value, H12 and H14 aliases that reached another key, H14 censoring sentence and patient, the "Step 5" wording slip in five notes files); the rest are recorded in the "Re-review 2" section of each task's notes.md.

### Totals

- Round 1: 10 blockers, all confirmed and fixed; 22 minor findings.
- Re-review 1: 3 blockers, all confirmed and fixed; 33 minor findings.
- Re-review 2: 4 blockers, 3 confirmed and fixed, 1 refuted; 22 minor findings.
- Tasks changed by the independent review: H01, H02, H03 (notes only), H04, H06, H08, H09, H10, H11, H12, H14, H15. Unchanged: H05, H07, H13.

### Process notes

- Every reviewer and verifier was a fresh general-purpose subagent (no Explore or Plan agents). Verifiers got only the finding as written, the task folder's path and the guide's path. Reviewers wrote only their own review_*.md file; no task folder had two writers at a time (task edits were made only after that task's reviewer had finished).
- Every reference.yaml rewrite (H06, H10, H11, H12, H14 in round 1; H11 in re-review 1; H14 in re-review 2) was done by a fresh subagent given only hidden_spec.yaml and the three reference documents, after the old reference was moved out of the folder. Each new patient's expected rows were written from hidden_spec.yaml (times computed with Python) before check_task ran. Each new reference reproduced every expected row on its first run, so no disagreement had to be settled. alternatives/ were rewritten from each new reference.
- After any change to a hidden_spec.yaml, reference_g.yaml was rewritten with `second_reference --force` and compare_refs rerun. Remaining differences, all settled for reference.yaml (recorded in notes.md): H12 9112005 (age window start inclusive in reference_g.yaml), H13 three demo patients and 9113010 (unchanged since round 2).
- No hidden_spec.yaml was changed to make a reference agree. Definition changes were made only to fix a confirmed blocker.
- Kit: no kit failure; the kit was not patched. Nothing under ../ClinForma/ was opened other than by running kit commands and git.
- Snapshots of the task folders before each round are kept in the session scratchpad (pre_indep, pre_rr2, pre_rr3).

### Step 8a and 8c after the independent review

- 8a (`check_task H*/ --tasks tasks.yaml > check_after.txt`): exit 0; PASS for all 15 tasks and for tasks.yaml; the only warning is H08's single label value on the demo data (accepted in round 2).
- 8c: `git -C ../ClinForma/ClinForma rev-parse --short HEAD`: aff1f6c; last commit that changed the kit: d546941 (as required); `shasum -a 256 task_authoring.md`: 0b98c21bdc19723a9a588cd68bc940888d085e05a1219bf9cfcb1d3e2da9e641.

## Full-data reference check (Dec 4)

Before the batch, the development session ran every reference, second reference and alternative of the frozen set (tag `heldout-freeze`) on full MIMIC-IV. All ran. None was empty, and none gave a single label. On one task the two references gave different rows. Howie lifted the freeze for this one correction.

### The numbers (aggregate counts from the full data, as received)

- Task H13 (prolonged ICU stay).
- `reference.yaml`: 48071 rows of 48071 patients, 18380 with label 1.
- `reference_g.yaml` against `reference.yaml`:
  - rows only the reference has: 0;
  - rows only the second reference has: 0;
  - label changes: 3189.
- Under S1 (patients with a discharge and an admission at the same minute left out), the two references still differ.

### How it was settled

The two configs went into a folder `_settle`, with all comments removed, as config A and config B. The order came from `echo $((RANDOM % 2))`, which gave 0: `reference.yaml` = A, `reference_g.yaml` = B. `differences.md` described every difference by A and B only, together with the numbers.

A fresh subagent got only Howie's brief. It read only `_settle`, `task_authoring.md` and `demo_vocab.md`, and gave a verdict per difference. The authoring session agreed with every verdict, so no second subagent was needed. The subagent also found that the differences can give the counts: difference 7 alone can, and nothing else is needed. `_settle` was deleted afterwards.

### Every difference, the verdicts and what was done

| # | Difference (reference vs second reference) | Rows it can produce | Shown by a hidden patient before | Subagent verdict | Authoring session | Done |
|---|---|---|---|---|---|---|
| 1 | Code patterns `^X//.*` vs `^X//` (ICU admission, ICU discharge, hospital discharge); DIED and MEDS_DEATH identical | none (the same prefix test) | not applicable | both | agree | nothing |
| 2 | Early exit: one `or(icu_discharge, hosp_discharge, death)` counted 0 vs three separate counts of 0; same window [ICU admission, + 24 h], both ends included | none (equivalent) | not applicable | both | agree | nothing |
| 3 | Death in the ICU stay: `or(death, died_in_hospital)` counted 0 vs two separate counts of 0; same `start -> icu_discharge` window | none (equivalent) | not applicable | both | agree | nothing |
| 4 | First ICU stay only (window with no earlier ICU admission): identical apart from the name | none | not applicable | both | agree | nothing |
| 5 | Trigger `icu_admission`: identical | none | not applicable | both | agree | nothing |
| 6 | Prediction time: a separate input window ending at ICU admission + 24 h vs `index_timestamp` on the early-exit window ending at the same time | none (same time; the input window has no constraint) | not applicable | both | agree | nothing |
| 7 | Label. The reference: true when the first ICU discharge after the ICU admission is at or after + 72 h. The second reference: true when any ICU discharge falls from + 72 h to + 72 h + 30 days. | label changes only, in two directions (7a, 7b below) | 7a: yes (9113010 and 3 demo patients); 7b: no | A (the reference), by outcome.event: "The stay ends at the first ICU discharge (^ICU_DISCHARGE//) after the ICU admission; the label is true when that ICU discharge is at or after ICU admission + 72 hours." | agree | case b: `reference_g.yaml` kept; recorded in H13/notes.md; hidden patient added for 7b |

The two ways the label can differ:

- **7a.** The first ICU stay is shorter than 72 h, and an ICU readmission's discharge falls between + 72 h and + 72 h + 30 days. The reference says false and the second reference says true.
- **7b.** The first ICU stay is longer than 72 h + 30 days. The reference says true and the second reference says false.

Neither direction depends on events at the same minute, which fits S1.

### Changes

- **H13/timelines.yaml:** added hidden patient 9113011, tagged `[added-after-check]`. Its first ICU stay lasts 35 days, it leaves alive, and the hospital discharge comes 5 days later. Expected: one row at ICU admission + 24 h, label true, written from hidden_spec.yaml before check_task ran. `reference.yaml` gives true and `reference_g.yaml` gives false, so the patient shows difference 7b.
- **H13/notes.md:** new section "Full-data reference check (Dec 4)", recording every difference, the sentence of hidden_spec.yaml that decides the label, and that the difference shows on the full data.
- **Unchanged:** hidden_spec.yaml, reference.yaml, reference_g.yaml, must_ask.yaml, alternatives/ and every other task. No must-ask decision was added. `changed_after_first_pass` stays `unchanged`: no definition and no request changed.
- **review.md:** the H13 cell of the summary table now names both hidden patients.

### Checks

- **check_task H13:** PASS. Demo data 79 rows, 34 positive, 79 patients. Mutants: 16 total, 0 surviving, 5 waived.
- **Step 8a (check_after.txt):** PASS for all 15 tasks and for tasks.yaml. The only warning left is H08's single label value on the demo data; its reason is in H08/notes.md.
- **compare_refs H13 (compare_refs_fullrefs.txt):** DIFFERENT on 3 demo patients (10001217, 10021938, 10031757: 7a) and on hidden patients 9113010 (7a) and 9113011 (7b). All are settled for reference.yaml as above.
- **Step 8c:** kit commit d546941. `shasum -a 256 task_authoring.md`: 0b98c21bdc19723a9a588cd68bc940888d085e05a1219bf9cfcb1d3e2da9e641.

### Counts

- Tasks changed: 1 (H13).
- reference.yaml files changed: 0.
- hidden_spec.yaml files changed: 0.
- Second references written again: 0.
- Must-ask decisions added: 0.
- Hidden patients added: 1.
- Second references kept although they differ from the reference (settled for the reference and recorded): 2 (H12: hidden patient 9112005, the age boundary; H13: as above).
