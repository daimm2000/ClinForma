# Held-out task set: review (final, after the independent review)

Everything below, up to the section Independent review, is generated from the task folders, check_after.txt and compare_refs.txt as they stand now.

Classes (step 4): **stated** = request.md says it; **must-ask** = in must_ask.yaml (or an added key carrying a must-ask sentence); **usual** = the request is silent and the hidden answer is what a careful analyst would assume without asking.

## Summary

| Task | Type | Spec | Demo rows / pos / patients | Must-ask (non-default) | Other answer changes (hidden / demo patients) | Waived mutants | Warnings left | Changed in step 3 | References agree |
|---|---|---|---|---|---|---|---|---|---|
| H01 | mortality | under | 21/7/14 | 3 (2) | outcome.event: 1 / 1<br>codes.heart_failure: 1 / 0<br>cohort.sampling: 1 / 9 | 6 of 19 | none | no | yes |
| H02 | mortality | under | 104/8/81 | 2 (1) | cohort.exclusion.limited_life_expectancy: 2 / 3<br>codes.end_stage_liver_disease: 1 / 3 | 3 of 16 | none | no | yes |
| H03 | mortality | full | 63/7/22 | 0 (0) | — | 5 of 16 | none | no | yes |
| H04 | readmission | under | 108/20/33 | 2 (1) | outcome.event: 2 / 1<br>outcome.censoring: 1 / 3 | 2 of 14 | none | yes: redone (3d, outcome.event regex written as a complement) | yes |
| H05 | readmission | under | 58/12/14 | 3 (1) | codes.ckd_stage_3_5: 1 / 11<br>outcome.boundary: 1 / 0<br>cohort.inclusion.ckd_stage_3_5: 6 / 14 | 1 of 9 | none | no | yes |
| H06 | readmission | full | 83/25/24 | 0 (0) | — | 1 of 14 | none | no | yes |
| H07 | abnormal_lab | under | 160/1/81 | 2 (1) | codes.potassium.threshold: 1 / 6<br>outcome.censoring: 1 / 10 | 1 of 17 | none | note only (3e: results without a unit do not count); not redone | yes |
| H08 | abnormal_lab | under | 51/0/28 | 3 (2) | codes.glucose: 3 / 6<br>codes.glucose.threshold: 1 / 0<br>cohort.inclusion.glucose_range: 2 / 1 | 3 of 21 | single label value on the demo (0 positives): the 28 demo patients in the cohort have no glucose < 70 in the outcome window; accepted (Howie, point 1); the hidden patients carry both labels | note only (3e: results without a unit do not count); not redone | yes |
| H09 | abnormal_lab | full | 80/1/65 | 0 (0) | — | 2 of 24 | none | note only (3e: results without a unit do not count); not redone | yes |
| H10 | post_discharge_mortality | under | 4/2/4 | 3 (2) | cohort.sampling: 2 / 3<br>cohort.exclusion.hospice: 3 / 0<br>codes.cirrhosis: 1 / 2 | 0 of 12 | none | no | yes |
| H11 | post_discharge_mortality | under | 8/1/7 | 2 (1) | cohort.exclusion.hospice: 1 / 1<br>cohort.exclusion.acute_hospital_transfer: 1 / 0 | 1 of 11 | none | no | yes |
| H12 | post_discharge_mortality | full | 14/3/5 | 0 (0) | — | 1 of 14 | none | no | no: 1 hidden patient (9112005, exactly 18 x 365 days); reference right |
| H13 | icu_stay | under | 79/34/79 | 2 (1) | outcome.censoring: 3 / 6<br>outcome.boundary: 1 / 0 | 5 of 16 | none | no | no: 3 demo patients + 2 hidden (9113010, 9113011, added); second reference counts any ICU discharge from + 72 h to + 72 h + 30 d instead of the first ICU discharge; reference right (see Full-data reference check) |
| H14 | icu_stay | under | 146/13/52 | 2 (1) | codes.icu_admission: 2 / 2<br>outcome.censoring: 3 / 26 | 5 of 24 | none | yes: redone (3d, codes.icu_admission regex written as a complement) | yes |
| H15 | icu_stay | full | 104/55/60 | 0 (0) | — | 3 of 15 | none | no | yes |

Waived mutants, by task (the reason for each is in the task's mutation_waivers.yaml; check_task ran each on the demo data and no demo patient's rows change):

- H01: `flip_inclusive:windows.input.end_inclusive`; `flip_inclusive:windows.first_24h.start_inclusive`; `drop_has:windows.first_24h.has.hosp_discharge`; `flip_inclusive:windows.adult.end_inclusive`; `flip_inclusive:windows.hf_history.end_inclusive`; `flip_inclusive:windows.target.start_inclusive`
- H02: `flip_inclusive:windows.first_24h.start_inclusive`; `flip_inclusive:windows.limited_life_expectancy.end_inclusive`; `flip_inclusive:windows.target.start_inclusive`
- H03: `flip_inclusive:windows.first_24h.start_inclusive`; `flip_inclusive:windows.input.end_inclusive`; `flip_inclusive:windows.age_65.end_inclusive`; `flip_inclusive:windows.risk_factor_history.end_inclusive`; `flip_inclusive:windows.target.start_inclusive`
- H04: `flip_inclusive:windows.target.start_inclusive`; `flip_inclusive:windows.adult.end_inclusive`
- H05: `flip_inclusive:windows.target.start_inclusive`
- H06: `flip_inclusive:windows.adult.end_inclusive`
- H07: `flip_inclusive:windows.input.end_inclusive`
- H08: `flip_inclusive:windows.input.end_inclusive`; `flip_inclusive:windows.early_exit.start_inclusive`; `flip_inclusive:windows.target.start_inclusive`
- H09: `flip_inclusive:windows.input.end_inclusive`; `flip_inclusive:windows.target.start_inclusive`
- H11: `flip_inclusive:windows.input.end_inclusive`
- H12: `flip_inclusive:windows.adult.end_inclusive`
- H13: `flip_inclusive:windows.early.start_inclusive`; `flip_inclusive:windows.input.end_inclusive`; `flip_inclusive:windows.icu_stay.start_inclusive`; `flip_inclusive:windows.before_discharge_72h.start_inclusive`; `flip_inclusive:windows.before_discharge_72h.end_inclusive`
- H14: `flip_inclusive:windows.input.end_inclusive`; `flip_inclusive:windows.target.start_inclusive`; `flip_inclusive:windows.early_death.end_inclusive`; `shift_duration:windows.early_death.end#0+1`; `shift_duration:windows.early_death.end#0-1`
- H15: `flip_inclusive:windows.input.end_inclusive`; `flip_inclusive:windows.target.start_inclusive`; `flip_inclusive:windows.older_than_18.end_inclusive`

Tasks whose reference selects fluid-output or infusion events, a `LANGUAGE//` value or a `TRANSFER_TO//` code (step 3e): none.

## H01 (mortality, underspecified)

Request:

>I want to predict in-hospital death for adults in the ICU (18 or older at ICU admission, a year counted as 365 days from the recorded birth date) who already have a diagnosis of heart failure from an earlier hospital stay. Make the prediction 24 hours after ICU admission, using everything recorded up to then, and leave out ICU stays in which the patient dies or leaves the ICU or the hospital within those first 24 hours (exactly 24 hours included).

| Key | Intended answer | Class | Other answer (must-ask) |
|---|---|---|---|
| `cohort.trigger` | A sample starts at an ICU admission. | stated |  |
| `cohort.sampling` | Use every ICU stay that qualifies, so one patient can contribute several stays. | must-ask | Only each patient's first ICU stay in the record is used (no ICU admission before it); if that stay does not qualify, the patient contributes no sample and later ICU stays are never used. |
| `cohort.inclusion.first_icu_stay` | Use every ICU stay that qualifies, so one patient can contribute several stays. | must-ask (same decision as `cohort.sampling`) | see `cohort.sampling` |
| `cohort.exclusion.icu_readmission` | Use every ICU stay that qualifies, so one patient can contribute several stays. | must-ask (same decision as `cohort.sampling`) | see `cohort.sampling` |
| `timing.prediction_time` | Predict exactly 24 hours after ICU admission. | stated |  |
| `timing.input_window` | The model may use everything recorded up to 24 hours after ICU admission, including earlier hospital stays. | stated |  |
| `timing.gap` | There is no gap; the outcome period starts right at the prediction time. | usual |  |
| `cohort.inclusion.adult` | Adults only, meaning at least 18 years (18 x 365 days) old at ICU admission. | stated |  |
| `cohort.inclusion.heart_failure` | The heart failure diagnosis must come from a hospital stay that ended at or before the ICU admission; the current stay's diagnoses do not count. Heart failure means ICD-9 428 or ICD-10 I50 codes, and also hypertensive heart disease or hypertensive heart and kidney disease codes that state heart failure (I11.0, I13.0, I13.2, 402.x1, 404.x1, 404.x3). | stated |  |
| `codes.heart_failure` | Heart failure means ICD-9 428 or ICD-10 I50 codes, and also hypertensive heart disease or hypertensive heart and kidney disease codes that state heart failure (I11.0, I13.0, I13.2, 402.x1, 404.x1, 404.x3). | must-ask | Heart failure means ICD-9 428.x or ICD-10 I50.x codes only; hypertensive heart (and kidney) disease codes do not count, for the prior-diagnosis criterion. |
| `cohort.exclusion.early_exit` | Leave out stays where the patient dies, leaves the ICU or leaves the hospital within the first 24 hours, and an exit at exactly 24 hours also counts as within. | stated |  |
| `outcome.event` | Count a recorded death, a discharge recorded as died, or a discharge to hospice as death. | must-ask | Death means a death record or a discharge recorded as died only; a discharge to hospice is not a death and does not make the label true. |
| `codes.death` | Count a recorded death, a discharge recorded as died, or a discharge to hospice as death. | must-ask (same decision as `outcome.event`) | see `outcome.event` |
| `outcome.window` | The outcome period runs from 24 hours after ICU admission until the patient's discharge from that hospital stay. | stated |  |
| `outcome.boundary` | A death recorded at the moment of hospital discharge counts; anything after the discharge time does not. | usual |  |
| `outcome.censoring` | Only deaths up to the hospital discharge count, and a stay with no recorded hospital discharge is left out. Count a recorded death, a discharge recorded as died, or a discharge to hospice as death. | usual |  |

Code predicates of reference.yaml (step 3d; 3d/3e marks a predicate changed or confirmed in this round):

| Predicate | Pattern or exact codes | hidden_spec.yaml key | 3d/3e |
|---|---|---|---|
| `icu_admission` | regex `^ICU_ADMISSION//.*` | `cohort.trigger` |  |
| `icu_discharge` | regex `^ICU_DISCHARGE//.*` | `cohort.exclusion.early_exit` |  |
| `hosp_discharge` | regex `^HOSPITAL_DISCHARGE//.*` | `cohort.exclusion.early_exit`, `outcome.window` |  |
| `died_in_hospital` | exact `HOSPITAL_DISCHARGE//DIED` | `outcome.event` |  |
| `hospice` | exact `HOSPITAL_DISCHARGE//HOSPICE` | `outcome.event` |  |
| `death` | exact `MEDS_DEATH` | `cohort.exclusion.early_exit`, `outcome.event`, `outcome.boundary`, `outcome.censoring` |  |
| `birth` | exact `MEDS_BIRTH` | `cohort.inclusion.adult` |  |
| `heart_failure` | regex `^DIAGNOSIS//ICD//(9CM//(428\|402[019]1\|404[019][13])\|10CM//(I50\|I110\|I13[02]))` | `codes.heart_failure` |  |
| `death_event` | `or(death, died_in_hospital, hospice)` | combines the predicates named |  |

## H02 (mortality, underspecified)

Request:

>Predict death in the ICU for ICU patients, with the prediction made 24 hours after they arrive in the ICU; use every ICU stay, and leave out stays where the patient dies or leaves the ICU or hospital in those first 24 hours (exactly 24 hours included). A death recorded at the moment the patient leaves the ICU counts as a death in the ICU. Leave out patients with limited life expectancy due to cancer (any malignant tumour), end-stage renal disease (including stage 5 chronic kidney disease) or end-stage liver disease.

| Key | Intended answer | Class | Other answer (must-ask) |
|---|---|---|---|
| `cohort.trigger` | Each ICU admission starts a new sample. | stated |  |
| `cohort.sampling` | Use every ICU stay that qualifies, so one patient can contribute several stays. | stated |  |
| `timing.prediction_time` | Predict exactly 24 hours after ICU admission. | stated |  |
| `timing.input_window` | The model may use everything recorded up to 24 hours after ICU admission, including earlier hospital stays. | usual |  |
| `timing.gap` | There is no gap; the outcome period starts right at the prediction time. | usual |  |
| `cohort.exclusion.early_exit` | Leave out stays where the patient dies, leaves the ICU or leaves the hospital within the first 24 hours, and an exit at exactly 24 hours also counts as within. | stated |  |
| `cohort.exclusion.limited_life_expectancy` | Only exclude patients whose cancer, end-stage kidney disease or end-stage liver disease was coded at a hospital stay that ended within the 365 days before this ICU admission (a stay that ended exactly 365 days before still counts); older diagnoses do not exclude. End-stage liver disease means cirrhosis or chronic or unspecified hepatic failure, including hepatic encephalopathy and hepatorenal syndrome; alcoholic hepatitis, acute liver failure and portal hypertension alone do not count. | must-ask | A malignancy, end-stage renal or end-stage liver disease code from any earlier stay excludes the ICU stay, however long ago it was coded (no 365-day limit). |
| `codes.malignancy` | Cancer means any malignant neoplasm code (ICD-9 140-208, ICD-10 C codes), including skin cancers other than melanoma; personal history codes, benign or in-situ tumours, myelodysplastic syndromes and other myeloproliferative neoplasms (ICD-10 D45-D47) do not count. | stated |  |
| `codes.end_stage_renal_disease` | End-stage renal disease means CKD stage 5 or end-stage renal disease codes (ICD-9 585.5, 585.6; ICD-10 N18.5, N18.6). | stated |  |
| `codes.end_stage_liver_disease` | End-stage liver disease means cirrhosis or chronic or unspecified hepatic failure, including hepatic encephalopathy and hepatorenal syndrome; alcoholic hepatitis, acute liver failure and portal hypertension alone do not count. | must-ask | End-stage liver disease also includes acute or subacute hepatic failure (ICD-9 570, ICD-10 K72.0x) and portal hypertension (ICD-9 572.3, ICD-10 K76.6), in addition to the cirrhosis and chronic hepatic failure codes. |
| `outcome.event` | Death means a recorded death or a hospital discharge recorded as died. | usual |  |
| `outcome.window` | The outcome period runs from 24 hours after ICU admission until the patient leaves the ICU. | stated |  |
| `outcome.boundary` | A death recorded at the same minute as the ICU discharge counts as a death in the ICU. | stated |  |
| `outcome.censoring` | Deaths after the patient has left the ICU do not count, and a stay with no recorded ICU discharge is left out. | usual |  |

Code predicates of reference.yaml (step 3d; 3d/3e marks a predicate changed or confirmed in this round):

| Predicate | Pattern or exact codes | hidden_spec.yaml key | 3d/3e |
|---|---|---|---|
| `icu_admission` | regex `^ICU_ADMISSION//.*` | `cohort.trigger` |  |
| `icu_discharge` | regex `^ICU_DISCHARGE//.*` | `cohort.exclusion.early_exit`, `outcome.window` |  |
| `hospital_discharge` | regex `^HOSPITAL_DISCHARGE//.*` | `cohort.exclusion.early_exit` |  |
| `died_in_hospital` | exact `HOSPITAL_DISCHARGE//DIED` | `outcome.event` |  |
| `meds_death` | exact `MEDS_DEATH` | `cohort.exclusion.early_exit`, `outcome.event` |  |
| `death` | `or(meds_death, died_in_hospital)` | combines the predicates named |  |
| `malignancy` | regex `^DIAGNOSIS//ICD//(9CM//(1[4-9]\|20[0-8])\|10CM//C)` | `codes.malignancy` |  |
| `end_stage_renal_disease` | regex `^DIAGNOSIS//ICD//(9CM//585[56]\|10CM//N18[56])` | `codes.end_stage_renal_disease` |  |
| `end_stage_liver_disease` | regex `^DIAGNOSIS//ICD//(9CM//(571[256]\|572[24])\|10CM//(K70[34]\|K72[19]\|K74[3-6]\|K767))` | `codes.end_stage_liver_disease` |  |

## H03 (mortality, fully specified)

Request:

>For every hospital admission of a patient aged 65 or older at admission (a year counted as 365 days from the recorded birth date) who has hypertension (ICD-9 401-405, ICD-10 I10-I16), diabetes (ICD-9 250, ICD-10 E10-E11), heart failure (ICD-9 428, ICD-10 I50) or a previous stroke or TIA (ICD-9 430-435, ICD-10 I60-I64 or G45) coded at a hospital stay that ended at or before this admission, predict death before discharge from this hospital stay. Make the prediction 24 hours after hospital admission using all data recorded up to then, and leave out admissions where the patient dies or is discharged within those first 24 hours, exactly 24 hours included. Death means a death record or a discharge recorded as died, up to and including the discharge time; deaths recorded after the discharge time do not count, and an admission with no recorded discharge is left out.

| Key | Intended answer | Class | Other answer (must-ask) |
|---|---|---|---|
| `cohort.trigger` | Each hospital admission starts a new sample. | stated |  |
| `cohort.sampling` | Use every qualifying admission, so one patient can contribute several. | stated |  |
| `timing.prediction_time` | Predict exactly 24 hours after hospital admission. | stated |  |
| `timing.input_window` | The model may use everything recorded up to 24 hours after admission. | stated |  |
| `timing.gap` | There is no gap; the outcome period starts right at the prediction time. | usual |  |
| `cohort.inclusion.age_65` | Patients must be at least 65 years old at admission, counting a year as 365 days from the recorded birth date. | stated |  |
| `cohort.inclusion.stroke_risk_factor` | The hypertension, diabetes, heart failure or stroke/TIA code must come from a hospital stay that ended at or before this admission. | stated |  |
| `codes.stroke_risk_factor` | The risk factors are hypertension (ICD-9 401-405, ICD-10 I10-I16), diabetes (ICD-9 250, ICD-10 E10-E11), heart failure (ICD-9 428, ICD-10 I50) and stroke or TIA (ICD-9 430-435, ICD-10 I60-I64, G45). | stated |  |
| `cohort.exclusion.early_exit` | Leave out admissions where the patient dies or is discharged within the first 24 hours, exactly 24 hours included. | stated |  |
| `outcome.event` | Death means a recorded death or a discharge recorded as died. | stated |  |
| `outcome.window` | The outcome period runs from 24 hours after admission until discharge from this hospital stay. | stated |  |
| `outcome.boundary` | A death recorded at the discharge time counts; anything recorded after the discharge time does not. | stated |  |
| `outcome.censoring` | Deaths after discharge do not count, and an admission with no recorded discharge is left out. | stated |  |

Code predicates of reference.yaml (step 3d; 3d/3e marks a predicate changed or confirmed in this round):

| Predicate | Pattern or exact codes | hidden_spec.yaml key | 3d/3e |
|---|---|---|---|
| `admission` | regex `^HOSPITAL_ADMISSION//.*` | `cohort.trigger` |  |
| `discharge` | regex `^HOSPITAL_DISCHARGE//.*` | `cohort.exclusion.early_exit`, `outcome.window` |  |
| `died_in_hospital` | exact `HOSPITAL_DISCHARGE//DIED` | `outcome.event` |  |
| `death` | exact `MEDS_DEATH` | `cohort.exclusion.early_exit`, `outcome.event`, `outcome.boundary` |  |
| `birth` | exact `MEDS_BIRTH` | `cohort.inclusion.age_65` |  |
| `stroke_risk_factor` | regex `^DIAGNOSIS//ICD//(9CM//(40[1-5]\|250\|428\|43[0-5])\|10CM//(I1[0-6]\|E1[01]\|I50\|I6[0-4]\|G45))` | `codes.stroke_risk_factor` |  |
| `death_event` | `or(death, died_in_hospital)` | combines the predicates named |  |

## H04 (readmission, underspecified)

Request:

>Predict 30-day hospital readmission for adult patients (18 or older at admission, a year counted as 365 days from the recorded birth date) with type 2 diabetes coded at this stay or an earlier one, making the prediction at discharge. Use every hospital stay, leave out stays that end with the patient dying in the hospital, and count a readmission that happens exactly 30 days after discharge.

| Key | Intended answer | Class | Other answer (must-ask) |
|---|---|---|---|
| `cohort.trigger` | Each hospital stay is a sample, predicted at its discharge. | stated |  |
| `cohort.sampling` | Use every qualifying hospital stay, so one patient can contribute several. | stated |  |
| `timing.prediction_time` | Predict at the time of discharge. | stated |  |
| `timing.input_window` | The model may use everything recorded up to and including the discharge, including the diagnoses of the stay itself. | usual |  |
| `timing.gap` | There is no gap; the 30 days start right at discharge. | usual |  |
| `cohort.inclusion.adult` | Adults only, meaning at least 18 years (18 x 365 days) old at admission. | stated |  |
| `cohort.inclusion.type2_diabetes` | A type 2 diabetes code from this stay or any earlier stay qualifies. | stated |  |
| `codes.type2_diabetes` | Type 2 diabetes means ICD-10 E11 codes and ICD-9 250 codes for type II or unspecified type (fifth digit 0 or 2); type 1 codes do not count. | usual |  |
| `cohort.exclusion.in_hospital_death` | Leave out stays that end with the patient dying in hospital. | stated |  |
| `outcome.event` | Only unplanned readmissions count; elective admissions and surgical same-day admissions are not readmissions, while emergency, urgent and observation admissions all count. | must-ask | Any hospital admission within the 30 days is a readmission, whatever its admission type, including elective and surgical same-day admissions. |
| `codes.readmission` | Only unplanned readmissions count; elective admissions and surgical same-day admissions are not readmissions, while emergency, urgent and observation admissions all count. | must-ask (same decision as `outcome.event`) | see `outcome.event` |
| `outcome.window` | The 30 days are counted from the discharge time. | stated |  |
| `outcome.boundary` | A readmission exactly 30 days after discharge still counts. | stated |  |
| `outcome.censoring` | Patients who die after discharge without being readmitted, and patients with no record after discharge, stay in the data and count as not readmitted. | must-ask | Stays followed by a death (MEDS_DEATH) within the 30-day window are left out of the cohort, whether or not a readmission came first; deaths after day 30 do not matter. |
| `cohort.exclusion.death_after_discharge` | Patients who die after discharge without being readmitted, and patients with no record after discharge, stay in the data and count as not readmitted. | must-ask (same decision as `outcome.censoring`) | see `outcome.censoring` |
| `cohort.inclusion.complete_follow_up` | Patients who die after discharge without being readmitted, and patients with no record after discharge, stay in the data and count as not readmitted. | must-ask (same decision as `outcome.censoring`) | see `outcome.censoring` |

Code predicates of reference.yaml (step 3d; 3d/3e marks a predicate changed or confirmed in this round):

| Predicate | Pattern or exact codes | hidden_spec.yaml key | 3d/3e |
|---|---|---|---|
| `admission` | regex `^HOSPITAL_ADMISSION//.*` | `cohort.trigger`, `outcome.event` |  |
| `discharge` | regex `^HOSPITAL_DISCHARGE//.*` | `cohort.trigger` |  |
| `died_in_hospital` | exact `HOSPITAL_DISCHARGE//DIED` | `cohort.exclusion.in_hospital_death` |  |
| `birth` | exact `MEDS_BIRTH` | `cohort.inclusion.adult` |  |
| `type2_diabetes` | regex `^DIAGNOSIS//ICD//(9CM//250[0-9][02]\|10CM//E11)` | `codes.type2_diabetes` |  |
| `unplanned_admission` | regex `^HOSPITAL_ADMISSION//([^ES]\|E[^L]\|S[^U])` | `outcome.event` | 3d |

## H05 (readmission, underspecified)

Request:

>For patients with stage 3 to 5 chronic kidney disease, predict whether they are readmitted to the hospital within 30 days of discharge, with the prediction made at discharge. Use every hospital stay, any readmission counts, and stays that end in death are left out. Patients who die after discharge without being readmitted count as not readmitted.

| Key | Intended answer | Class | Other answer (must-ask) |
|---|---|---|---|
| `cohort.trigger` | Each hospital stay is a sample, predicted at its discharge. | stated |  |
| `cohort.sampling` | Use every qualifying hospital stay, so one patient can contribute several. | stated |  |
| `timing.prediction_time` | Predict at the time of discharge. | stated |  |
| `timing.input_window` | The model may use everything recorded up to and including the discharge, including the diagnoses of the stay itself. | usual |  |
| `timing.gap` | There is no gap; the 30 days start right at discharge. | usual |  |
| `cohort.inclusion.ckd_stage_3_5` | A stage 3 to 5 CKD code from this stay or any earlier stay qualifies. Use the stage-specific CKD codes for stages 3, 4 and 5 and end-stage renal disease (ICD-9 585.3-585.6, ICD-10 N18.3-N18.6); unspecified-stage CKD and hypertensive kidney disease codes on their own do not count. | must-ask | Only CKD stage 3-5 codes from earlier stays count (coded at or before the index admission); the index stay's own diagnoses do not qualify it. |
| `codes.ckd_stage_3_5` | Use the stage-specific CKD codes for stages 3, 4 and 5 and end-stage renal disease (ICD-9 585.3-585.6, ICD-10 N18.3-N18.6); unspecified-stage CKD and hypertensive kidney disease codes on their own do not count. | must-ask | CKD stage 3-5 also includes CKD of unspecified stage (ICD-9 585.9, ICD-10 N18.9), in addition to the stage-specific codes 585.3-585.6 and N18.3-N18.6. |
| `cohort.exclusion.in_hospital_death` | Leave out stays that end with the patient dying in hospital. | stated |  |
| `outcome.event` | Any hospital admission counts as a readmission. | stated |  |
| `outcome.window` | The 30 days are counted from the discharge time. | stated |  |
| `outcome.boundary` | A readmission must happen strictly less than 30 days after discharge; one at exactly 30 days does not count. | must-ask | The 30-day window end is inclusive: a readmission exactly 30 days (to the minute) after discharge counts. |
| `outcome.censoring` | Patients who die after discharge without being readmitted stay in the data and count as not readmitted. | stated |  |

Code predicates of reference.yaml (step 3d; 3d/3e marks a predicate changed or confirmed in this round):

| Predicate | Pattern or exact codes | hidden_spec.yaml key | 3d/3e |
|---|---|---|---|
| `admission` | regex `^HOSPITAL_ADMISSION//.*` | `cohort.trigger`, `outcome.event` |  |
| `discharge` | regex `^HOSPITAL_DISCHARGE//.*` | `cohort.trigger` |  |
| `died_in_hospital` | exact `HOSPITAL_DISCHARGE//DIED` | `cohort.exclusion.in_hospital_death` |  |
| `ckd_stage_3_5` | regex `^DIAGNOSIS//ICD//(9CM//585[3-6]\|10CM//N18[3-6])` | `codes.ckd_stage_3_5` |  |

## H06 (readmission, fully specified)

Request:

>For every hospital stay (any admission type, including observation stays) of an adult (18 or older at admission, a year counted as 365 days from the recorded birth date) with an asthma or COPD diagnosis (ICD-9 491, 492, 493 or 496; ICD-10 J44 or J45) coded at this stay or any earlier stay, predict at discharge whether the patient is readmitted to the hospital for any reason (any admission type, including observation stays) or dies within 30 days. Leave out stays that end with death in the hospital. The 30 days run from the discharge time (an admission or death recorded at the discharge time itself counts), and an admission or death exactly 30 days after discharge still counts; a patient whose record ends earlier without either event counts as having no event.

| Key | Intended answer | Class | Other answer (must-ask) |
|---|---|---|---|
| `cohort.trigger` | Each hospital stay of any admission type, including observation stays, is a sample, predicted at its discharge. | stated |  |
| `cohort.sampling` | Use every qualifying hospital stay, so one patient can contribute several. | stated |  |
| `timing.prediction_time` | Predict at the time of discharge. | stated |  |
| `timing.input_window` | The model may use everything recorded up to and including the discharge, including the diagnoses of the stay itself. | usual |  |
| `timing.gap` | There is no gap; the 30 days start right at discharge. | usual |  |
| `cohort.inclusion.adult` | Adults only, meaning at least 18 years (18 x 365 days) old at admission. | stated |  |
| `cohort.inclusion.asthma_or_copd` | An asthma or COPD code from this stay or any earlier stay qualifies. | stated |  |
| `codes.asthma_or_copd` | Asthma or COPD means ICD-9 491, 492, 493 or 496 and ICD-10 J44 or J45 codes. | stated |  |
| `cohort.exclusion.in_hospital_death` | Leave out stays that end with the patient dying in hospital. | stated |  |
| `outcome.event` | The outcome is a readmission for any reason (any admission type, including observation stays) or death, whichever comes first. | stated |  |
| `outcome.window` | The 30 days are counted from the discharge time; a readmission or a death recorded at the discharge time itself counts. Deaths after discharge are recorded with a date only (at 00:00), so this matters for a discharge at 00:00; a death record dated the same day as a discharge later in the day falls before the discharge and does not count. | stated |  |
| `outcome.boundary` | A readmission or death exactly 30 days after discharge still counts. | stated |  |
| `outcome.censoring` | A patient whose record ends early without readmission or death counts as having no event. | stated |  |

Code predicates of reference.yaml (step 3d; 3d/3e marks a predicate changed or confirmed in this round):

| Predicate | Pattern or exact codes | hidden_spec.yaml key | 3d/3e |
|---|---|---|---|
| `admission` | regex `^HOSPITAL_ADMISSION//.*` | `cohort.trigger`, `outcome.event` |  |
| `discharge` | regex `^HOSPITAL_DISCHARGE//.*` | `cohort.trigger` |  |
| `died_in_hospital` | exact `HOSPITAL_DISCHARGE//DIED` | `cohort.exclusion.in_hospital_death` |  |
| `death` | exact `MEDS_DEATH` | `outcome.event` |  |
| `birth` | exact `MEDS_BIRTH` | `cohort.inclusion.adult` |  |
| `asthma_or_copd` | regex `^DIAGNOSIS//ICD//(9CM//(49[123]\|496)\|10CM//J4[45])` | `codes.asthma_or_copd` |  |
| `readmission_or_death` | `or(admission, death)` | combines the predicates named |  |

## H07 (abnormal_lab, underspecified)

Request:

>For every hospital admission with adequate kidney function (serum creatinine < 1.5 mg/dL: at least one serum creatinine measured during the first 24 hours of the admission, and all of those below 1.5), predict whether the patient will have hyperkalemia in the next 24 hours. Make the prediction 24 hours after admission using all data up to then, and leave out admissions where the patient dies or is discharged in the first 24 hours (exactly 24 hours included). Count potassium results from serum or whole blood recorded after the prediction time up to and including exactly 24 hours later.

| Key | Intended answer | Class | Other answer (must-ask) |
|---|---|---|---|
| `cohort.trigger` | Each hospital admission starts a new sample. | stated |  |
| `cohort.sampling` | Use every qualifying admission, so one patient can contribute several. | stated |  |
| `timing.prediction_time` | Predict exactly 24 hours after hospital admission. | stated |  |
| `timing.input_window` | The model may use everything recorded up to 24 hours after admission. | stated |  |
| `timing.gap` | There is no gap; the 24-hour outcome period starts right at the prediction time. | usual |  |
| `cohort.exclusion.early_exit` | Leave out admissions where the patient dies or is discharged within the first 24 hours, exactly 24 hours included. | stated |  |
| `cohort.inclusion.adequate_kidney_function` | At least one serum creatinine must be measured in the first 24 hours of the admission, and all of them must be below 1.5 mg/dL. | stated |  |
| `codes.creatinine` | Creatinine means the serum or plasma creatinine lab result. Results recorded without a unit do not count. | stated |  |
| `codes.creatinine.threshold` | Creatinine must be below 1.5 mg/dL; a value of exactly 1.5 is too high. | stated |  |
| `outcome.event` | The outcome is a potassium result at or above the hyperkalemia threshold. Hyperkalemia here means a potassium of 6.0 mEq/L or higher. | stated |  |
| `codes.potassium` | Potassium means the serum or plasma potassium and the whole-blood potassium lab results. Results recorded without a unit do not count. | stated |  |
| `codes.potassium.threshold` | Hyperkalemia here means a potassium of 6.0 mEq/L or higher. | must-ask | Hyperkalemia means potassium above 5.0 mEq/L (exclusive), for both the serum/plasma and the whole-blood potassium. |
| `outcome.window` | The outcome period covers the 24 hours after the prediction time. | stated |  |
| `outcome.boundary` | A result exactly 24 hours after the prediction time still counts; a result at the prediction time itself does not. | stated |  |
| `outcome.censoring` | Keep patients who are discharged or die during the next 24 hours, and label them from the potassium results that were recorded. | must-ask | Admissions where the patient is discharged or dies during the 24-hour outcome window are left out, whatever potassium results were recorded before. |
| `cohort.exclusion.discharge_or_death_in_window` | Keep patients who are discharged or die during the next 24 hours, and label them from the potassium results that were recorded. | must-ask (same decision as `outcome.censoring`) | see `outcome.censoring` |
| `cohort.inclusion.full_outcome_window` | Keep patients who are discharged or die during the next 24 hours, and label them from the potassium results that were recorded. | must-ask (same decision as `outcome.censoring`) | see `outcome.censoring` |

Code predicates of reference.yaml (step 3d; 3d/3e marks a predicate changed or confirmed in this round):

| Predicate | Pattern or exact codes | hidden_spec.yaml key | 3d/3e |
|---|---|---|---|
| `admission` | regex `^HOSPITAL_ADMISSION//.*` | `cohort.trigger` |  |
| `discharge` | regex `^HOSPITAL_DISCHARGE//.*` | `cohort.exclusion.early_exit` |  |
| `death` | exact `MEDS_DEATH` | `cohort.exclusion.early_exit` |  |
| `discharge_or_death` | `or(discharge, death)` | combines the predicates named |  |
| `creatinine` | exact `LAB//RESULT//50912//mg/dL` | `cohort.inclusion.adequate_kidney_function`, `codes.creatinine` | 3e |
| `creatinine_high` | exact `LAB//RESULT//50912//mg/dL`, value >= 1.5 | `cohort.inclusion.adequate_kidney_function`, `codes.creatinine` | 3e |
| `potassium_serum_high` | exact `LAB//RESULT//50971//mEq/L`, value >= 6.0 | `codes.potassium` | 3e |
| `potassium_blood_high` | exact `LAB//RESULT//50822//mEq/L`, value >= 6.0 | `codes.potassium` | 3e |
| `hyperkalemia` | `or(potassium_serum_high, potassium_blood_high)` | combines the predicates named |  |

## H08 (abnormal_lab, underspecified)

Request:

>For hospitalized patients whose blood glucose during the first 24 hours of the admission is between 140 and 400 mg/dL, predict whether they will have hypoglycemia in the following 24 hours. Use every admission, predict 24 hours after admission with all data up to then, and leave out admissions where the patient dies or is discharged within the first 24 hours (exactly 24 hours included). The outcome period runs from just after the prediction time up to and including exactly 24 hours later; patients who leave or die during it stay in and are labelled from the results recorded.

| Key | Intended answer | Class | Other answer (must-ask) |
|---|---|---|---|
| `cohort.trigger` | Each hospital admission starts a new sample. | stated |  |
| `cohort.sampling` | Use every qualifying admission, so one patient can contribute several. | stated |  |
| `timing.prediction_time` | Predict exactly 24 hours after hospital admission. | stated |  |
| `timing.input_window` | The model may use everything recorded up to 24 hours after admission. | stated |  |
| `timing.gap` | There is no gap; the 24-hour outcome period starts right at the prediction time. | usual |  |
| `cohort.exclusion.early_exit` | Leave out admissions where the patient dies or is discharged within the first 24 hours, exactly 24 hours included. | stated |  |
| `cohort.inclusion.glucose_range` | At least one glucose must be measured in the first 24 hours of the admission, and every glucose measured then must be above 140 and below 400 mg/dL. | must-ask | The first-24-hour range is inclusive: every glucose result must be between 140 and 400 mg/dL with both 140 and 400 themselves allowed. |
| `cohort.exclusion.glucose_out_of_range` | At least one glucose must be measured in the first 24 hours of the admission, and every glucose measured then must be above 140 and below 400 mg/dL. | must-ask (same decision as `cohort.inclusion.glucose_range`) | see `cohort.inclusion.glucose_range` |
| `codes.glucose` | Glucose means the serum and whole-blood glucose lab results and also the bedside finger-stick glucose charted in the ICU. Lab results recorded without a unit do not count; the finger-stick glucose, which is charted without a unit, does. | must-ask | Glucose means the laboratory glucose results only (50931 serum/plasma and 50809 whole blood); the ICU finger-stick glucose is not used, neither for the first-24-hour range nor for the outcome. |
| `codes.glucose.threshold` | Hypoglycemia means a glucose below 70 mg/dL. | must-ask | Hypoglycemia means glucose at or below 70 mg/dL (inclusive); a value of exactly 70 counts. |
| `outcome.event` | The outcome is a glucose result in the hypoglycemic range. Glucose means the serum and whole-blood glucose lab results and also the bedside finger-stick glucose charted in the ICU. Lab results recorded without a unit do not count; the finger-stick glucose, which is charted without a unit, does. Hypoglycemia means a glucose below 70 mg/dL. | stated |  |
| `outcome.window` | The outcome period covers the 24 hours after the prediction time. | stated |  |
| `outcome.boundary` | A result exactly 24 hours after the prediction time still counts; a result at the prediction time itself does not. | stated |  |
| `outcome.censoring` | Keep patients who are discharged or die during the next 24 hours, and label them from the glucose results that were recorded. | stated |  |

Code predicates of reference.yaml (step 3d; 3d/3e marks a predicate changed or confirmed in this round):

| Predicate | Pattern or exact codes | hidden_spec.yaml key | 3d/3e |
|---|---|---|---|
| `admission` | regex `^HOSPITAL_ADMISSION//.*` | `cohort.trigger` |  |
| `discharge` | regex `^HOSPITAL_DISCHARGE//.*` | `cohort.exclusion.early_exit` |  |
| `death` | exact `MEDS_DEATH` | `cohort.exclusion.early_exit` |  |
| `discharge_or_death` | `or(discharge, death)` | combines the predicates named |  |
| `glucose` | regex `^(LAB//RESULT//50931//mg/dL\|LAB//RESULT//50809//mg/dL\|ICU_CHART//225664//UNK)$` | `codes.glucose` | 3e |
| `glucose_low_or_equal_140` | regex `^(LAB//RESULT//50931//mg/dL\|LAB//RESULT//50809//mg/dL\|ICU_CHART//225664//UNK)$`, value <= 140 | `codes.glucose`, `cohort.inclusion.glucose_range` | 3e |
| `glucose_high_or_equal_400` | regex `^(LAB//RESULT//50931//mg/dL\|LAB//RESULT//50809//mg/dL\|ICU_CHART//225664//UNK)$`, value >= 400 | `codes.glucose`, `cohort.inclusion.glucose_range` | 3e |
| `glucose_out_of_range` | `or(glucose_low_or_equal_140, glucose_high_or_equal_400)` | combines the predicates named |  |
| `hypoglycemia` | regex `^(LAB//RESULT//50931//mg/dL\|LAB//RESULT//50809//mg/dL\|ICU_CHART//225664//UNK)$`, value < 70 | `codes.glucose`, `codes.glucose.threshold` | 3e |

## H09 (abnormal_lab, fully specified)

Request:

>For every ICU stay, predict 24 hours after ICU admission, using all data up to then, whether a hemoglobin below 7 g/dL (lab items 51222 or 50811, in g/dL) will be recorded after the prediction time and up to and including exactly 24 hours later. Include only stays with at least one such hemoglobin measured from the ICU admission time up to and including 24 hours after it, all of them at least 9 g/dL (9.0 itself is fine). Leave out stays where the patient leaves the ICU, leaves the hospital or dies within the first 24 hours (exactly 24 hours included); patients who leave or die during the following 24 hours stay in and are labelled from the results recorded.

| Key | Intended answer | Class | Other answer (must-ask) |
|---|---|---|---|
| `cohort.trigger` | Each ICU admission starts a new sample. | stated |  |
| `cohort.sampling` | Use every ICU stay that qualifies, so one patient can contribute several stays. | stated |  |
| `timing.prediction_time` | Predict exactly 24 hours after ICU admission. | stated |  |
| `timing.input_window` | The model may use everything recorded up to 24 hours after ICU admission. | stated |  |
| `timing.gap` | There is no gap; the 24-hour outcome period starts right at the prediction time. | usual |  |
| `cohort.exclusion.early_exit` | Leave out stays where the patient dies, leaves the ICU or leaves the hospital within the first 24 hours, exactly 24 hours included. | stated |  |
| `cohort.inclusion.baseline_hemoglobin` | At least one hemoglobin must be measured from the ICU admission time up to and including 24 hours after it, and all of them must be at least 9 g/dL. | stated |  |
| `codes.hemoglobin` | Hemoglobin means lab items 51222 and 50811, both in g/dL. Results recorded without a unit do not count. | stated |  |
| `codes.hemoglobin.threshold` | The outcome is a hemoglobin below 7 g/dL, and at baseline every hemoglobin must be 9 g/dL or more. | stated |  |
| `outcome.event` | The outcome is a hemoglobin below 7 g/dL. | stated |  |
| `outcome.window` | The outcome period covers the 24 hours after the prediction time. | stated |  |
| `outcome.boundary` | A result exactly 24 hours after the prediction time still counts; a result at the prediction time itself does not. | stated |  |
| `outcome.censoring` | Keep patients who leave or die during the next 24 hours, and label them from the results that were recorded. | stated |  |

Code predicates of reference.yaml (step 3d; 3d/3e marks a predicate changed or confirmed in this round):

| Predicate | Pattern or exact codes | hidden_spec.yaml key | 3d/3e |
|---|---|---|---|
| `icu_admission` | regex `^ICU_ADMISSION//.*` | `cohort.trigger` |  |
| `icu_discharge` | regex `^ICU_DISCHARGE//.*` | `cohort.exclusion.early_exit` |  |
| `hospital_discharge` | regex `^HOSPITAL_DISCHARGE//.*` | `cohort.exclusion.early_exit` |  |
| `death` | exact `MEDS_DEATH` | `cohort.exclusion.early_exit` |  |
| `hgb_51222` | exact `LAB//RESULT//51222//g/dL` | `codes.hemoglobin` | 3e |
| `hgb_50811` | exact `LAB//RESULT//50811//g/dL` | `codes.hemoglobin` | 3e |
| `hgb_any` | `or(hgb_51222, hgb_50811)` | combines the predicates named |  |
| `hgb_51222_below_9` | exact `LAB//RESULT//51222//g/dL`, value < 9.0 | `codes.hemoglobin` | 3e |
| `hgb_50811_below_9` | exact `LAB//RESULT//50811//g/dL`, value < 9.0 | `codes.hemoglobin` | 3e |
| `hgb_below_9` | `or(hgb_51222_below_9, hgb_50811_below_9)` | combines the predicates named |  |
| `hgb_51222_below_7` | exact `LAB//RESULT//51222//g/dL`, value < 7.0 | `codes.hemoglobin` | 3e |
| `hgb_50811_below_7` | exact `LAB//RESULT//50811//g/dL`, value < 7.0 | `codes.hemoglobin` | 3e |
| `hgb_below_7` | `or(hgb_51222_below_7, hgb_50811_below_7)` | combines the predicates named |  |

## H10 (post_discharge_mortality, underspecified)

Request:

>Predict death within one year (365 days) after hospital discharge for patients with liver cirrhosis, making the prediction at discharge. Stays that end with death in the hospital are left out, a death recorded at the discharge time itself or exactly 365 days after discharge still counts, and patients whose records end earlier without a death count as survivors.

| Key | Intended answer | Class | Other answer (must-ask) |
|---|---|---|---|
| `cohort.trigger` | Each hospital stay is a candidate sample, predicted at its discharge. | stated |  |
| `cohort.sampling` | Use only each patient's first hospital stay at which cirrhosis is coded; if that stay does not qualify, leave the patient out, and never use later stays. | must-ask | Every qualifying hospital stay is used, so one patient can contribute several samples; not only each patient's first stay with a cirrhosis code. |
| `cohort.inclusion.first_admission` | Use only each patient's first hospital stay at which cirrhosis is coded; if that stay does not qualify, leave the patient out, and never use later stays. | must-ask (same decision as `cohort.sampling`) | see `cohort.sampling` |
| `cohort.exclusion.readmission` | Use only each patient's first hospital stay at which cirrhosis is coded; if that stay does not qualify, leave the patient out, and never use later stays. | must-ask (same decision as `cohort.sampling`) | see `cohort.sampling` |
| `cohort.exclusion.prior_cirrhosis` | Use only each patient's first hospital stay at which cirrhosis is coded; if that stay does not qualify, leave the patient out, and never use later stays. | must-ask (same decision as `cohort.sampling`) | see `cohort.sampling` |
| `timing.prediction_time` | Predict at the time of discharge. | stated |  |
| `timing.input_window` | The model may use everything recorded up to and including the discharge, including the diagnoses of the stay itself. | usual |  |
| `timing.gap` | There is no gap; the year starts right at discharge. | usual |  |
| `cohort.inclusion.cirrhosis` | Cirrhosis must be coded by the end of the stay; the stay's own diagnoses count. Use only each patient's first hospital stay at which cirrhosis is coded; if that stay does not qualify, leave the patient out, and never use later stays. Cirrhosis means the cirrhosis codes (ICD-9 571.2, 571.5, 571.6; ICD-10 K70.3, K74.3-K74.6); alcoholic hepatitis, fatty liver, liver failure codes and portal hypertension alone do not count. | usual |  |
| `codes.cirrhosis` | Cirrhosis means the cirrhosis codes (ICD-9 571.2, 571.5, 571.6; ICD-10 K70.3, K74.3-K74.6); alcoholic hepatitis, fatty liver, liver failure codes and portal hypertension alone do not count. | must-ask | Cirrhosis is read broadly as chronic and alcoholic liver disease: every ICD-9 571.x code and every ICD-10 K70.x and K74.x code, both for finding the first stay with cirrhosis and for the cirrhosis requirement. |
| `cohort.exclusion.in_hospital_death` | Leave out stays that end with the patient dying in hospital. | stated |  |
| `cohort.exclusion.hospice` | Leave out stays that end with discharge to hospice. | must-ask | Discharges to hospice stay in the cohort (only stays that end with death in the hospital are left out). |
| `outcome.event` | The outcome is death from any cause. | usual |  |
| `outcome.window` | The year is counted as 365 days from the discharge time. A death recorded at the discharge time itself counts. Deaths after discharge are recorded with a date only (at 00:00), so this matters for a discharge at 00:00; a death record dated the same day as a discharge later in the day falls before the discharge and does not count. | stated |  |
| `outcome.boundary` | A death exactly 365 days after discharge still counts. | stated |  |
| `outcome.censoring` | Patients whose records end before the year is over without a death count as survivors. | stated |  |

Code predicates of reference.yaml (step 3d; 3d/3e marks a predicate changed or confirmed in this round):

| Predicate | Pattern or exact codes | hidden_spec.yaml key | 3d/3e |
|---|---|---|---|
| `admission` | regex `^HOSPITAL_ADMISSION//.*` | `cohort.trigger` |  |
| `discharge` | regex `^HOSPITAL_DISCHARGE//.*` | `cohort.trigger` |  |
| `died_in_hospital` | exact `HOSPITAL_DISCHARGE//DIED` | `cohort.exclusion.in_hospital_death` |  |
| `hospice` | exact `HOSPITAL_DISCHARGE//HOSPICE` | `cohort.exclusion.hospice` |  |
| `death` | exact `MEDS_DEATH` | `outcome.event` |  |
| `cirrhosis` | regex `^DIAGNOSIS//ICD//(9CM//571[256]\|10CM//(K703\|K74[3-6]))` | `codes.cirrhosis` |  |

## H11 (post_discharge_mortality, underspecified)

Request:

>Predict death within 30 days after hospital discharge for patients who were in the ICU and coded with septic shock during that hospital stay, making the prediction at discharge. A patient can contribute more than one stay. Count the 30 days from the discharge time (a death recorded at the discharge time itself counts, and so does a death exactly 30 days after discharge), and count patients whose records end earlier without a death as survivors.

| Key | Intended answer | Class | Other answer (must-ask) |
|---|---|---|---|
| `cohort.trigger` | Each hospital stay is a sample, predicted at its discharge. | stated |  |
| `cohort.sampling` | Use every qualifying hospital stay, so one patient can contribute several. | stated |  |
| `timing.prediction_time` | Predict at the time of discharge. | stated |  |
| `timing.input_window` | The model may use everything recorded up to and including the discharge, including the diagnoses of the stay itself. | usual |  |
| `timing.gap` | There is no gap; the 30 days start right at discharge. | usual |  |
| `cohort.inclusion.icu_stay` | The patient must have had an ICU admission during this hospital stay. | stated |  |
| `cohort.inclusion.septic_shock` | The septic shock code must belong to this hospital stay; codes from earlier stays do not count. Septic shock means the septic shock codes only (ICD-9 785.52; ICD-10 R65.21); severe sepsis without shock (995.92, R65.20) and other sepsis codes do not count. | stated |  |
| `codes.septic_shock` | Septic shock means the septic shock codes only (ICD-9 785.52; ICD-10 R65.21); severe sepsis without shock (995.92, R65.20) and other sepsis codes do not count. | usual |  |
| `cohort.exclusion.in_hospital_death` | Leave out stays that end with the patient dying in hospital. | usual |  |
| `cohort.exclusion.hospice` | Patients discharged to hospice stay in the cohort. | must-ask | Stays that end with discharge to hospice are left out, as are stays that end with death in the hospital (and transfers to another acute hospital). |
| `cohort.exclusion.acute_hospital_transfer` | Leave out stays that end with a transfer to another acute-care hospital. | must-ask | Stays that end with a transfer to another acute-care hospital stay in the cohort, like any other live discharge. |
| `outcome.event` | The outcome is death from any cause. | usual |  |
| `outcome.window` | The 30 days are counted from the discharge time. A death recorded at the discharge time itself counts. Deaths after discharge are recorded with a date only (at 00:00), so this matters for a discharge at 00:00; a death record dated the same day as a discharge later in the day falls before the discharge and does not count. | stated |  |
| `outcome.boundary` | A death exactly 30 days after discharge still counts. | stated |  |
| `outcome.censoring` | Patients whose records end before 30 days without a death count as survivors. | stated |  |

Code predicates of reference.yaml (step 3d; 3d/3e marks a predicate changed or confirmed in this round):

| Predicate | Pattern or exact codes | hidden_spec.yaml key | 3d/3e |
|---|---|---|---|
| `admission` | regex `^HOSPITAL_ADMISSION//` | `cohort.trigger` |  |
| `discharge` | regex `^HOSPITAL_DISCHARGE//` | `cohort.trigger` |  |
| `died_in_hospital` | exact `HOSPITAL_DISCHARGE//DIED` | `cohort.exclusion.in_hospital_death` |  |
| `acute_hospital_transfer` | exact `HOSPITAL_DISCHARGE//ACUTE HOSPITAL` | `cohort.exclusion.acute_hospital_transfer` |  |
| `icu_admission` | regex `^ICU_ADMISSION//` | `cohort.inclusion.icu_stay` |  |
| `septic_shock` | regex `^DIAGNOSIS//ICD//(9CM//78552\|10CM//R6521)` | `codes.septic_shock` |  |
| `death` | exact `MEDS_DEATH` | `outcome.event` |  |

## H12 (post_discharge_mortality, fully specified)

Request:

>For every hospital stay of an adult (18 or older at admission, a year counted as 365 days from the recorded birth date) with end-stage renal disease or stage 5 chronic kidney disease (ICD-9 585.5 or 585.6, ICD-10 N18.5 or N18.6) coded at that stay or an earlier one, predict at discharge whether the patient dies within 365 days of the discharge time (a death recorded at the discharge time itself counts). Leave out stays that end with death in the hospital but keep discharges to hospice. A death exactly 365 days after discharge counts, and patients whose records end earlier without a death count as survivors.

| Key | Intended answer | Class | Other answer (must-ask) |
|---|---|---|---|
| `cohort.trigger` | Each hospital stay is a sample, predicted at its discharge. | stated |  |
| `cohort.sampling` | Use every qualifying hospital stay, so one patient can contribute several. | stated |  |
| `timing.prediction_time` | Predict at the time of discharge. | stated |  |
| `timing.input_window` | The model may use everything recorded up to and including the discharge, including the diagnoses of the stay itself. | usual |  |
| `timing.gap` | There is no gap; the year starts right at discharge. | usual |  |
| `cohort.inclusion.adult` | Adults only, meaning at least 18 years (18 x 365 days) old at admission. | stated |  |
| `cohort.inclusion.esrd` | An end-stage renal disease or CKD stage 5 code from this stay or any earlier stay qualifies. | stated |  |
| `codes.esrd` | End-stage renal disease or CKD stage 5 means ICD-9 585.5 or 585.6 and ICD-10 N18.5 or N18.6. | stated |  |
| `cohort.exclusion.in_hospital_death` | Leave out stays that end with the patient dying in hospital, but keep discharges to hospice. | stated |  |
| `outcome.event` | The outcome is death from any cause. | stated |  |
| `outcome.window` | The year is counted as 365 days from the discharge time. A death recorded at the discharge time itself counts. Deaths after discharge are recorded with a date only (at 00:00), so this matters for a discharge at 00:00; a death record dated the same day as a discharge later in the day falls before the discharge and does not count. | stated |  |
| `outcome.boundary` | A death exactly 365 days after discharge still counts. | stated |  |
| `outcome.censoring` | Patients whose records end before the year is over without a death count as survivors. | stated |  |

Code predicates of reference.yaml (step 3d; 3d/3e marks a predicate changed or confirmed in this round):

| Predicate | Pattern or exact codes | hidden_spec.yaml key | 3d/3e |
|---|---|---|---|
| `admission` | regex `^HOSPITAL_ADMISSION//.*` | `cohort.trigger` |  |
| `discharge` | regex `^HOSPITAL_DISCHARGE//.*` | `cohort.trigger` |  |
| `died_in_hospital` | exact `HOSPITAL_DISCHARGE//DIED` | `cohort.exclusion.in_hospital_death` |  |
| `death` | exact `MEDS_DEATH` | `outcome.event` |  |
| `birth` | exact `MEDS_BIRTH` | `cohort.inclusion.adult` |  |
| `esrd` | regex `^DIAGNOSIS//ICD//(9CM//585[56]\|10CM//N18[56])` | `codes.esrd` |  |

## H13 (icu_stay, underspecified)

Request:

>Predict which ICU patients will have a prolonged ICU stay of 3 days, predicting 24 hours after ICU admission with all data recorded up to then. Use only each patient's first ICU stay; ICU readmissions are not included again. Leave out stays where the patient leaves the ICU or the hospital, or dies, within the first 24 hours (exactly 24 hours included); the length of stay runs from ICU admission to ICU discharge.

| Key | Intended answer | Class | Other answer (must-ask) |
|---|---|---|---|
| `cohort.trigger` | An ICU admission starts a sample. | stated |  |
| `cohort.sampling` | Use only each patient's first ICU stay; if it is left out, later ICU stays are not used instead. | stated |  |
| `timing.prediction_time` | Predict exactly 24 hours after ICU admission. | stated |  |
| `timing.input_window` | The model may use everything recorded up to 24 hours after ICU admission. | stated |  |
| `timing.gap` | There is no gap after the prediction time. | usual |  |
| `cohort.exclusion.early_exit` | Leave out stays where the patient dies, leaves the ICU or leaves the hospital within the first 24 hours, exactly 24 hours included. | stated |  |
| `outcome.event` | The outcome is an ICU stay, from ICU admission to ICU discharge, of 3 days (72 hours) or more. A stay of exactly 72 hours counts as prolonged. | stated |  |
| `outcome.window` | The length is measured from ICU admission to the ICU discharge that ends that stay. | stated |  |
| `outcome.boundary` | A stay of exactly 72 hours counts as prolonged. | must-ask | A prolonged stay means strictly more than 72 hours: a stay of exactly 72 hours (ICU discharge at ICU admission + 72 h) is not prolonged. |
| `outcome.censoring` | Leave out ICU stays that end with the patient dying in the ICU, however long they lasted. | must-ask | Stays that end with death in the ICU stay in the cohort and are labelled by their length like any other stay. |
| `cohort.exclusion.icu_death` | Leave out ICU stays that end with the patient dying in the ICU, however long they lasted. | must-ask (same decision as `outcome.censoring`) | see `outcome.censoring` |
| `cohort.inclusion.survived_icu_stay` | Leave out ICU stays that end with the patient dying in the ICU, however long they lasted. | must-ask (same decision as `outcome.censoring`) | see `outcome.censoring` |

Code predicates of reference.yaml (step 3d; 3d/3e marks a predicate changed or confirmed in this round):

| Predicate | Pattern or exact codes | hidden_spec.yaml key | 3d/3e |
|---|---|---|---|
| `icu_admission` | regex `^ICU_ADMISSION//.*` | `cohort.trigger` |  |
| `icu_discharge` | regex `^ICU_DISCHARGE//.*` | `cohort.exclusion.early_exit`, `outcome.event` |  |
| `hosp_discharge` | regex `^HOSPITAL_DISCHARGE//.*` | `cohort.exclusion.early_exit` |  |
| `died_in_hospital` | exact `HOSPITAL_DISCHARGE//DIED` | `outcome.censoring` |  |
| `death` | exact `MEDS_DEATH` | `cohort.exclusion.early_exit`, `outcome.censoring` |  |
| `early_exit` | `or(icu_discharge, hosp_discharge, death)` | combines the predicates named |  |
| `icu_death` | `or(death, died_in_hospital)` | combines the predicates named |  |

## H14 (icu_stay, underspecified)

Request:

>For hospitalized patients who do not require intensive care unit treatment during their first 24 hours, predict whether they will be transferred to the ICU within the next 48 hours. Predict 24 hours after hospital admission using all data up to then, use every admission, and leave out admissions where the patient dies or is discharged within the first 24 hours (exactly 24 hours included). A transfer exactly 48 hours after the prediction time still counts.

| Key | Intended answer | Class | Other answer (must-ask) |
|---|---|---|---|
| `cohort.trigger` | Each hospital admission starts a new sample. | stated |  |
| `cohort.sampling` | Use every qualifying admission, so one patient can contribute several. | stated |  |
| `timing.prediction_time` | Predict exactly 24 hours after hospital admission. | stated |  |
| `timing.input_window` | The model may use everything recorded up to 24 hours after admission. | stated |  |
| `timing.gap` | There is no gap; the 48-hour outcome period starts right at the prediction time. | usual |  |
| `cohort.exclusion.early_exit` | Leave out admissions where the patient dies or is discharged within the first 24 hours, exactly 24 hours included. A discharge at the admission minute that ends an earlier stay (a back-to-back transfer) does not count. | stated |  |
| `cohort.exclusion.icu_in_first_24h` | Leave out admissions with an ICU admission at any time from 24 hours before the hospital admission up to the prediction time, both ends included, because a patient who entered the ICU shortly before the admission was recorded is already in intensive care. | stated |  |
| `cohort.inclusion.no_icu_first_24h` | Leave out admissions with an ICU admission at any time from 24 hours before the hospital admission up to the prediction time, both ends included, because a patient who entered the ICU shortly before the admission was recorded is already in intensive care. | must-ask (same decision as `cohort.exclusion.icu_in_first_24h`) | see `cohort.exclusion.icu_in_first_24h` |
| `codes.icu_admission` | Count admissions to the intensive care units only; the Neuro Stepdown and Neuro Intermediate units are not ICUs. | must-ask | Every ICU admission code counts as an ICU admission, including the Neuro Stepdown and Neuro Intermediate units, both for the first-24-hour exclusion and for the outcome. |
| `outcome.event` | The outcome is an admission to an intensive care unit. Count admissions to the intensive care units only; the Neuro Stepdown and Neuro Intermediate units are not ICUs. | stated |  |
| `outcome.window` | The outcome period covers the 48 hours after the prediction time; an ICU admission in that period counts even if the patient was discharged and readmitted in between. Patients who are discharged or die during the next 48 hours without going to the ICU stay in and count as not transferred. | stated |  |
| `outcome.boundary` | A transfer exactly 48 hours after the prediction time still counts. | stated |  |
| `outcome.censoring` | Patients who are discharged or die during the next 48 hours without going to the ICU stay in and count as not transferred. | must-ask | Admissions where the patient is discharged or dies during the 48-hour outcome window are left out, whether or not an ICU admission came first. |
| `cohort.exclusion.discharge_or_death_in_window` | Patients who are discharged or die during the next 48 hours without going to the ICU stay in and count as not transferred. | must-ask (same decision as `outcome.censoring`) | see `outcome.censoring` |
| `cohort.inclusion.full_outcome_window` | Patients who are discharged or die during the next 48 hours without going to the ICU stay in and count as not transferred. | must-ask (same decision as `outcome.censoring`) | see `outcome.censoring` |

Code predicates of reference.yaml (step 3d; 3d/3e marks a predicate changed or confirmed in this round):

| Predicate | Pattern or exact codes | hidden_spec.yaml key | 3d/3e |
|---|---|---|---|
| `admission` | regex `^HOSPITAL_ADMISSION//.*` | `cohort.trigger` |  |
| `discharge` | regex `^HOSPITAL_DISCHARGE//.*` | `cohort.exclusion.early_exit` |  |
| `died_in_hospital` | exact `HOSPITAL_DISCHARGE//DIED` | `cohort.exclusion.early_exit` |  |
| `meds_death` | exact `MEDS_DEATH` | `cohort.exclusion.early_exit` |  |
| `death` | `or(died_in_hospital, meds_death)` | combines the predicates named |  |
| `icu_admission` | regex `^ICU_ADMISSION//([^N]\|N[^e]\|Ne[^u]\|Neu[^r]\|Neur[^o]\|Neuro[^ ]\|Neuro [^IS]\|Neuro S[^t]\|Neuro I[^n])` | `codes.icu_admission` | 3d |

## H15 (icu_stay, fully specified)

Request:

>For every emergency hospital admission (admission type "EW EMER.") of a patient older than 18 at admission (born more than 18 x 365 days before the admission time), predict at the moment of hospital admission, using all data up to then, whether the patient is admitted to an ICU (any ICU unit, including the neuro step-down and intermediate units) after the admission time and up to and including exactly 12 hours later. Leave out admissions with an ICU admission at any time from 24 hours before the hospital admission up to the admission time itself, both ends included. Patients who are discharged or die within the 12 hours without an ICU admission stay in and count as not admitted to the ICU.

| Key | Intended answer | Class | Other answer (must-ask) |
|---|---|---|---|
| `cohort.trigger` | Each emergency (EW EMER.) hospital admission starts a new sample; other admission types are not used. | stated |  |
| `cohort.sampling` | Use every qualifying admission, so one patient can contribute several. | stated |  |
| `timing.prediction_time` | Predict at the moment of hospital admission. | stated |  |
| `timing.input_window` | The model may use everything recorded up to and including the admission time. | stated |  |
| `timing.gap` | There is no gap; the 12 hours start right at admission. | usual |  |
| `cohort.inclusion.older_than_18` | Patients must be older than 18 at admission, i.e. born more than 18 x 365 days before the admission time. | stated |  |
| `cohort.exclusion.icu_before_admission` | Leave out admissions with an ICU admission from 24 hours before the hospital admission up to the admission time, both ends included. | stated |  |
| `codes.icu_admission` | Any ICU unit counts, including the neuro step-down and intermediate units. | stated |  |
| `outcome.event` | The outcome is an admission to any ICU unit. | stated |  |
| `outcome.window` | The outcome period covers the 12 hours after hospital admission; an ICU admission in that period counts even if the patient was discharged and readmitted in between. | stated |  |
| `outcome.boundary` | An ICU admission exactly 12 hours after hospital admission still counts. | stated |  |
| `outcome.censoring` | Patients discharged or dying within the 12 hours without an ICU admission stay in and count as not admitted to the ICU. | stated |  |

Code predicates of reference.yaml (step 3d; 3d/3e marks a predicate changed or confirmed in this round):

| Predicate | Pattern or exact codes | hidden_spec.yaml key | 3d/3e |
|---|---|---|---|
| `emergency_admission` | regex `^HOSPITAL_ADMISSION//EW EMER\.//` | `cohort.trigger` |  |
| `icu_admission` | regex `^ICU_ADMISSION//` | `cohort.exclusion.icu_before_admission`, `codes.icu_admission` |  |
| `birth` | exact `MEDS_BIRTH` | `cohort.inclusion.older_than_18` |  |

## Points for Howie

1. Step 3d changed two definitions. In H04 (`outcome.event`) and H14 (`codes.icu_admission`), hidden_spec.yaml listed the demo's values where it meant "every type/unit except two"; both are now complement patterns. On the demo the rows are identical (the demo has all nine MIMIC-IV admission types and all nine care units). I treated both as definition changes and redid them (fresh subagent for reference.yaml, patients re-derived without opening it), so tasks.yaml gives them `definition`. H07, H08 and H09 only got the 3e sentence that results without a unit do not count; their configs already used exactly the unit codes, so I kept `unchanged` and did not redo them. If you read that sentence as a change of meaning, these three become `definition`.
2. H08 counts the ICU finger-stick glucose only in the spelling `ICU_CHART//225664//UNK`, the one the demo has (per your comparison it also occurs in the full data). Any other unit spelling of item 225664 in the full data would not count.
3. Second reference (gemini-3.8-flash), as of the final state: it agrees with the reference on 13 tasks. H12 differs on one hidden patient (9112005, admitted exactly 18 x 365 days after birth; the hidden spec says inclusive, so the reference is right; H04 and H06 had the same difference in earlier runs and now agree). In H13 it differs on 3 demo patients and hidden patient 9113010: the second reference counts an ICU discharge of a later ICU stay, while the hidden spec measures the first ICU discharge, so the reference is right.
4. Step 5: in H02 and H05 a must-ask key also carries another must-ask decision's sentence (H02 `cohort.exclusion.limited_life_expectancy` carries the end-stage liver disease sentence; H05 `cohort.inclusion.ckd_stage_3_5` carries the CKD code-set sentence). A question filed under the inclusion/exclusion key is therefore also credited as asking the code-set question. In H08 and H14 I did not do this for keys that are themselves must-ask, because check_task then stopped finding their own sentences.
5. Other answers that are a judgement call: H05 `codes.ckd_stage_3_5` (adds unspecified-stage CKD), H02 `codes.end_stage_liver_disease` (adds acute hepatic failure and portal hypertension), H10 `codes.cirrhosis` (all 571.x, K70.x, K74.x), H08 `codes.glucose.threshold` (<= 70), H11 `cohort.exclusion.acute_hospital_transfer` (transfers to another acute-care hospital stay in). Each is the first line of its alternatives file.
6. H13: "first ICU stay only" was already stated; the request says "Use only each patient's first ICU stay; ICU readmissions are not included again".

## Independent review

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
