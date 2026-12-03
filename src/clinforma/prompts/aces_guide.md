# Reference: the data and ACES task configs

## 1. The data (MIMIC-IV demo in MEDS format)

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
| Lab result | `LAB//RESULT//<itemid>//<unit>` with a numeric value | result time |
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
- Example event times in test patients must use real codes from the vocabulary (`lookup_codes`).

## 2. ACES task configs (es-aces 0.8.2)

```yaml
predicates:
  admission: {code: {regex: "^HOSPITAL_ADMISSION//.*"}}
  discharge: {code: {regex: "^HOSPITAL_DISCHARGE//.*"}}
  died_in_hospital: {code: HOSPITAL_DISCHARGE//DIED}
  death: {code: MEDS_DEATH}
  birth: {code: MEDS_BIRTH}
  heart_failure: {code: {regex: "^DIAGNOSIS//ICD//(9CM//428|10CM//I50)"}}
trigger: admission
windows:
  index_stay:                  # from the admission to its discharge; predict at discharge
    start: trigger
    end: start -> discharge
    start_inclusive: True
    end_inclusive: True
    index_timestamp: end
    has:
      died_in_hospital: (None, 0)
  adult:                       # no birth in the 18 years (6570 days) before admission
    start: end - 6570d
    end: trigger
    start_inclusive: True
    end_inclusive: True
    has:
      birth: (None, 0)
  hf_history:                  # a heart-failure diagnosis on this stay or before
    start: null
    end: index_stay.end
    start_inclusive: True
    end_inclusive: True
    has:
      heart_failure: (1, None)
  target:                      # any admission after discharge, within 30 days
    start: index_stay.end
    end: start + 30d
    start_inclusive: False
    end_inclusive: True        # an admission exactly at day 30 counts
    label: admission
```

**Predicates.** `code: EXACT_CODE` or `code: {regex: "^PREFIX//.*"}`. Numeric: add `value_min` / `value_max`
and `value_min_inclusive` / `value_max_inclusive` (e.g. creatinine above 1.3:
`{code: LAB//RESULT//50912//mg/dL, value_min: 1.3, value_min_inclusive: False}`). Derived:
`expr: or(a, b)` or `expr: and(a, b)`, one level only; for `or(a, and(b, c))` define `b_and_c` first.
`_ANY_EVENT` is built in (any event).

**Trigger.** One predicate. Every event of it starts a candidate sample (one row per trigger event).

**Windows.** Bounds are `trigger`, `<window>.start` / `<window>.end`, the window's other bound plus or minus a
duration (`start + 30d`, `end - 6570d`, `trigger + 24h`), `start -> <predicate>` (up to the next event of the
predicate), or `null` (start or end of the record). `start_inclusive` / `end_inclusive` decide whether events
exactly at a bound count. `has:` maps predicates to `(min, max)` counts: `(None, 0)` = none, `(1, None)` = at
least one. Exactly one window has `label: <predicate>` (true when at least one event of it falls in that
window) and exactly one has `index_timestamp: start` or `end` (the prediction time). A sample is dropped when
any `has` constraint fails or a `->` bound never finds its event. Write `has` in block style, one predicate per
line, exactly as above (flow style such as `has: {death: (None, 0)}` breaks).

## 3. Common decisions and how to write them

| Decision | ACES pattern |
|---|---|
| Predict at discharge of each stay | `index_stay` window `start: trigger`, `end: start -> discharge`, `index_timestamp: end` |
| Predict N hours after the trigger | `input` window `start: null`, `end: trigger + 24h`, `index_timestamp: end` |
| Only the first trigger per patient | window `start: null`, `end: trigger`, `start_inclusive: True`, `end_inclusive: False`, `has: <trigger predicate>: (None, 0)` |
| Age >= 18 at the trigger | window `start: end - 6570d`, `end: trigger`, both inclusive, `has: birth: (None, 0)` |
| Prior / current diagnosis | window ending at the trigger (earlier stays only) or at `index_stay.end` (includes this stay), `has: dx: (1, None)` |
| Exclusion during the stay or a gap | `has: <predicate>: (None, 0)` on the window that covers that period |
| Gap after the prediction time | window `start: trigger` (or `input.end`), `end: start + 48h`, with the exclusions as `has` |
| Outcome within N days | `target` window `start: <prediction window>.end`, `end: start + Nd`, `start_inclusive: False`, `label: <event>` |
| Day-N boundary | `end_inclusive: True` (an event exactly at day N counts) or `False` (it does not) |
| Outcome until a stay ends | `end: start -> <discharge predicate>`; for "until ICU discharge or death" define `or(icu_discharge, death)` |
| Death during the outcome window: exclude | `has: death: (None, 0)` on the target window |
| Record ends before the window closes | default: label false. To exclude such samples add `followup`: `start: target.end`, `end: null`, `start_inclusive: False`, `end_inclusive: True`, `has: _ANY_EVENT: (1, None)` (this also drops positives whose record ends before day N) |
| Lab above / below a threshold | predicate with `value_min` / `value_max`; the inclusive flags decide whether the cut-off itself counts |

## 4. Traps (verified on this data)

1. Diagnoses, ICD procedures and DRGs carry the discharge time (section 1).
2. Events at the same minute are merged. `start -> discharge` can pick up a discharge at the trigger's own minute.
3. A record that ends before the outcome window closes gives label false unless a window requires later events.
4. A `->` bound that never finds its event drops the sample.
5. In-hospital `MEDS_DEATH` is at the same minute as `HOSPITAL_DISCHARGE//DIED` or up to a day later; in-ICU
   deaths are recorded before the ICU discharge; deaths after discharge are at 00:00 of the date.
6. `MEDS_BIRTH` is Jan 1 00:00 of the birth year.
7. Durations: `30d`, `24h`, `6570d`. `30d` is exactly 720 hours after the start, to the minute.

## 5. Test patients

A test patient is a short synthetic timeline (8-15 events) built to sit on one decision boundary, for example a
readmission exactly 30 days after discharge, a death 1 minute inside the gap, or a patient who turns 18 in the
admission year. Include `MEDS_BIRTH` (time `YYYY-01-01 00:00`) so age criteria can be checked, use exact codes,
and keep patients independent. The expected rows are one `(prediction_time, label)` pair per sample the config
must produce for that patient, or `[]` if the patient must be excluded. Prediction times must be exact to the
minute (for example the discharge time, or ICU admission + 24 h).
