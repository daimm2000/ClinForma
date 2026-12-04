# Re-review of H02, lens: the references

Scope: H02 only. Checked every key of `hidden_spec.yaml` against `reference.yaml` (trigger, each window's
bounds and inclusivity, predicates and codes, label), the 13 hidden patients' expected rows against
`hidden_spec.yaml`, `compare_refs.txt` (SAME, recorded in notes.md), and both files in `alternatives/`
(each differs from `reference.yaml` only in its own decision: `windows.limited_life_expectancy.start`
and `predicates.end_stage_liver_disease.code.regex`). `check_task H02` re-run: PASS, 0 surviving mutants.

Result: **0 blockers, 4 minor findings.** The reference implements every hidden-spec key as written, and
every expected row follows from `hidden_spec.yaml`. The findings below are all about the hidden-spec
code sets, which the reference copies faithfully. None changes a hidden-patient label.

## Minor

### m1. Malignancy code set: the ICD-9 range leaves out malignant neuroendocrine tumours, but the ICD-10 range includes them
- File: `H02/hidden_spec.yaml` (`codes.malignancy` value and note), and `reference.yaml` (`predicates.malignancy`), which copies it.
- What is wrong: the value includes ICD-10 C7A/C7B (malignant and secondary neuroendocrine tumours), but the ICD-9 range stops at 208. It therefore leaves out their ICD-9 counterparts: 209.0x-209.3x (malignant carcinoid/neuroendocrine) and 209.7x (secondary neuroendocrine). The request says "any malignant tumour".
- Why it matters: the same cancer excludes a stay when it is coded in ICD-10 but not when it is coded in ICD-9. The demo has no 209.x codes, so no demo or hidden row changes. The full data has them.
- Fix: in the value, the note and the reference regex, use ICD-9 140-208 plus 209.0-209.3 and 209.7: `^DIAGNOSIS//ICD//(9CM//(1[4-9]|20[0-8]|209[0-37])|10CM//C)`. Then re-run check_task, regenerate reference_g.yaml and run compare_refs again. Alternatively, keep the code set and record the choice in notes.md.
- Severity: minor.

### m2. Malignancy note does not say that MDS and myeloproliferative neoplasms are left out, and this choice changes demo rows
- File: `H02/hidden_spec.yaml` (`codes.malignancy` note); `H02/notes.md`.
- What is wrong: the request now says "cancer (any malignant tumour)". WHO counts myelodysplastic syndromes and myeloproliferative neoplasms as malignant myeloid neoplasms, but ICD-10-CM codes them as D45-D47. The value (C codes only) leaves them out implicitly, and the note does not mention them. On the demo, adding D46.9 (MDS, unspecified) or D47.1 (chronic myeloproliferative disease) to the malignancy predicate removes 2 rows of patient 10019003 (2153-04-14 19:45 and 2155-07-11 17:48, both label false): 104 rows become 102.
- Why it matters: a system that reads "any malignant tumour" broadly gets different demo rows. Only a question filed under `codes.malignancy` would show it that these codes are out. No hidden-patient label changes. Counting the ICD chapter of malignant neoplasms is the usual choice, so I do not rate this a blocker.
- Fix: in the `codes.malignancy` value and note, add: "Myelodysplastic syndromes and myeloproliferative neoplasms coded outside the malignant range (ICD-10 D45-D47, ICD-9 238.x) do not count." In notes.md, record that this boundary moves 2 demo rows.
- Severity: minor.

### m3. End-stage liver disease code set leaves out some codes that its own note covers
- File: `H02/hidden_spec.yaml` (`codes.end_stage_liver_disease` value), and `reference.yaml` (`predicates.end_stage_liver_disease`), which copies it.
- What is wrong: the note says end-stage liver disease includes "chronic or unspecified hepatic failure, including hepatic encephalopathy". The ICD-10 side has K72.1x and K72.9x, but the ICD-9 side leaves out 572.8. That is where ICD-9 indexes hepatic failure NOS and chronic hepatic failure, and the GEMs map K72.10 and K72.90 back to it. Also left out: K76.82 (hepatic encephalopathy, a separate ICD-10-CM code from October 2022) and K71.7 (toxic liver disease with fibrosis and cirrhosis). None of these codes is in the demo, so no demo or hidden row changes. notes.md does not mention these full-data codes.
- Why it matters: in the full data, a patient coded with ICD-9 hepatic failure NOS would stay in the cohort, although the note says they should be excluded. ICD-9 and ICD-10 coding are also handled asymmetrically.
- Fix: add 572.8 to the value and the regex (`9CM//(571[256]|572[248])`). Either add K76.82 and K71.7 as well, or say in notes.md that they are left out on purpose and why. Then re-run check_task, reference_g and compare_refs. If the authoring rule on codes outside the demo vocabulary forbids naming them, record the gap in notes.md instead.
- Severity: minor.

### m4. The end-stage liver disease alternative may not be the most plausible other reading
- File: `H02/alternatives/codes.end_stage_liver_disease.yaml`.
- What is wrong: the hidden answer is the default (all cirrhosis plus chronic/unspecified failure), so by the guide (§2, alternatives) the other answer should be the most plausible other reading of "end-stage liver disease". The file broadens the set instead, adding acute hepatic failure (570, K72.0x) and portal hypertension (572.3, K76.6). Clinically, the commoner other reading is narrower: decompensated cirrhosis only, which leaves out compensated cirrhosis such as K74.60 and K70.30. Patient 9102012 was added to probe exactly this boundary. Acute liver failure is not end-stage liver disease.
- Why it matters: it changes no label and does not affect scoring. The file still shows that the decision is open, since it changes 9102004 and 3 demo patients. But the authoring rule asks for the most plausible other answer.
- Fix: replace the file with a decompensated-only code set. Drop the codes for compensated cirrhosis (`K7030`, `K746`) and keep the failure, encephalopathy and hepatorenal codes plus `K7031`. Write the file from reference.yaml and check that it changes 9102012, which already lists this key under probes. Alternatively, keep the file and add one line to notes.md on why broadening was chosen.
- Severity: minor.
