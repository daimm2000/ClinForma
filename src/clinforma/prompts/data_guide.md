# Reference: the data (MIMIC-IV demo in MEDS format)

One row per event: `subject_id`, `time`, `code`, `numeric_value`. 100 patients, 275 hospital admissions,
140 ICU stays, 15 in-hospital deaths. Always check codes with `lookup_codes`; never guess a code.

| Event | Code format | Timestamp |
|---|---|---|
| Birth | `MEDS_BIRTH` | Jan 1, 00:00 of the birth year (ages are approximate) |
| Death | `MEDS_DEATH` | in-hospital: at or up to a day after the `HOSPITAL_DISCHARGE//DIED` time; after discharge: 00:00 of the date |
| Sex | `GENDER//F`, `GENDER//M` | static (time null) |
| Hospital admission | `HOSPITAL_ADMISSION//<type>//<location>` | admission time |
| Hospital discharge | `HOSPITAL_DISCHARGE//<location>`; `HOSPITAL_DISCHARGE//DIED` = died in hospital | discharge time |
| ICU stay | `ICU_ADMISSION//<care unit>`, `ICU_DISCHARGE//<care unit>` | ICU in / out time |
| ED visit | `ED_REGISTRATION`, `ED_OUT` | arrival / departure |
| Lab result | `LAB//RESULT//<itemid>//<unit>`, usually with a numeric value (some have none) | result time |
| ICU chart / vitals | `ICU_CHART//<itemid>//<unit>` with a numeric value | chart time |
| Medication order | `MEDICATION//START//<drug>//<NDC>`, `MEDICATION//END//...` | order start / stop |
| Medication given | `MEDICATION//<drug>//Administered//<NDC>` | administration time |
| Diagnosis | `DIAGNOSIS//ICD//9CM//<code>` or `DIAGNOSIS//ICD//10CM//<code>`, no dot (`I5023`, `4280`) | **the admission's discharge time** |
| ICD procedure, DRG | `PROCEDURE//ICD//{9CM,10PCS}//<code>`, `DRG//...` | **the admission's discharge time** |

- Diagnoses carry their admission's discharge time. A diagnosis from the current stay is not known before
  discharge: a criterion checked at admission (or 24 h after) can only see diagnoses of earlier admissions.
  A criterion checked at discharge sees the current stay's diagnoses only if the window includes its end.
- Both ICD-9 and ICD-10 occur; a diagnosis concept normally needs both, e.g. heart failure
  `^DIAGNOSIS//ICD//(9CM//428|10CM//I50)`.
- The configs also run on the full MIMIC-IV, which holds many codes the 100 demo patients never had. Write
  each diagnosis or procedure code set from its clinical definition as ICD prefixes at the level the definition
  names (the category `I50` when every code in it counts, a longer prefix such as `I110` when only that code
  does), not as a list of the codes the demo happens to contain, and check with `lookup_codes` what they match.
  ICD codes have no dots: write `I110`, not `I11.0` (in a regex, `.` matches any one character).
- Test patients and example patients use exact codes from the vocabulary. Common ones: admission
  `HOSPITAL_ADMISSION//EW EMER.//EMERGENCY ROOM` or `HOSPITAL_ADMISSION//ELECTIVE//PHYSICIAN REFERRAL`;
  discharge `HOSPITAL_DISCHARGE//HOME`, `HOSPITAL_DISCHARGE//SKILLED NURSING FACILITY` or
  `HOSPITAL_DISCHARGE//DIED`; ICU `ICU_ADMISSION//Medical Intensive Care Unit (MICU)` and
  `ICU_DISCHARGE//Medical Intensive Care Unit (MICU)`; sex `GENDER//F` or `GENDER//M` (time null); `MEDS_BIRTH`;
  `MEDS_DEATH`. Look up any other code with `lookup_codes` (or take it from the spec's evidence).
