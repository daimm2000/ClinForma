# Reference: ACES task configs (es-aces 0.8.2)

## 1. Config format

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
  adult:                       # no birth in the 6570 days (18 x 365) up to admission; see "Age at a boundary"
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

**Trigger.** One predicate. Every event of it starts a candidate sample (one row per trigger event; two in the
same minute give one row).

**Windows.** Bounds are `trigger`, `<window>.start` / `<window>.end`, the window's other bound plus or minus a
duration (`start + 30d`, `end - 6570d`, `trigger + 24h`), `start -> <predicate>` (up to the next event of the
predicate), or `null` (start or end of the record). `start_inclusive` / `end_inclusive` decide whether events
exactly at a bound count. `has:` maps predicates to `(min, max)` counts: `(None, 0)` = none, `(1, None)` = at
least one. Exactly one window has `label: <predicate>` (true when at least one event of it falls in that
window) and exactly one has `index_timestamp: start` or `end` (the prediction time). A sample is dropped when
any `has` constraint fails or a `->` bound never finds its event. Write `has` in block style, one predicate per
line, exactly as above (flow style such as `has: {death: (None, 0)}` breaks).

## 2. Common decisions and how to write them

| Decision | ACES pattern |
|---|---|
| Predict at discharge of each stay | trigger on the admission; `index_stay` window `start: trigger`, `end: start -> discharge`, `index_timestamp: end` (a trigger on the discharge itself gives other rows where stays overlap, where a stay starts in the minute the previous one ends, or where a discharge has no admission before it) |
| Predict N hours after the trigger | `input` window `start: null`, `end: trigger + 24h`, `index_timestamp: end`; a `has` on it covers the whole record up to then (for the stay's first 24 hours use a window `start: trigger`) |
| Only the first trigger per patient | window `start: null`, `end: trigger`, `start_inclusive: True`, `end_inclusive: False`, `has: <trigger predicate>: (None, 0)` |
| Age N or older at the trigger | window `start: end - <N x 365>d` (18: `6570d`), `end: trigger`, `end_inclusive: True`, `has: birth: (None, 0)`; `start_inclusive` decides a birth exactly N x 365 days before (see "Age at a boundary" below) |
| Prior / current diagnosis | window `start: null` ending at the trigger (earlier stays only) or at `index_stay.end` with `end_inclusive: True` (includes this stay, whose diagnoses carry its discharge time), `has: dx: (1, None)` |
| Exclusion during the stay or a gap | `has: <predicate>: (None, 0)` on the window that covers that period |
| Gap after the prediction time | window `start: trigger`, `end: start + 48h` (prediction at 24 h plus a 24 h gap), `start_inclusive: False`, with the exclusions as `has`; it also leaves out stays that end before the prediction time (`start: input.end` would not). A window from the trigger with `start_inclusive: True` holds the trigger event itself, so `has: <trigger predicate>: (None, 0)` there drops every sample |
| Outcome within N days | `target` window `start: <prediction window>.end`, `end: start + Nd`, `start_inclusive: False`, `label: <event>` |
| Day-N boundary | `end_inclusive: True` (an event exactly at day N counts) or `False` (it does not) |
| Outcome until a stay ends | `end: start -> <discharge predicate>`, `end_inclusive: True`; for "until ICU discharge or death" define `or(icu_discharge, death)` (with `end_inclusive: False` the death that ends the window does not count) |
| Death during the outcome window: exclude | `has: death: (None, 0)` on the target window |
| Record ends before the window closes | default: label false. To exclude such samples add `followup`: `start: target.end`, `end: null`, `start_inclusive: False`, `end_inclusive: True`, `has: _ANY_EVENT: (1, None)` (this also drops positives whose record ends before day N) |
| Lab above / below a threshold | predicate with `value_min` / `value_max`; the inclusive flags decide whether the cut-off itself counts (an omitted flag means it does not) |

**Age at a boundary.** `MEDS_BIRTH` is Jan 1 00:00 of the birth year, so a patient born exactly N x 365 days
before the trigger sits right on the age-N boundary. Use `start_inclusive: True` (that patient is left out: N x
365 days is a little less than N calendar years), except when the request itself counts a year as 365 days and
says "N or older": that patient is then exactly N and included (`start_inclusive: False`, no birth in
`(trigger - N x 365d, trigger]`). This follows from the request's words (source `request`); it is not a
question for the user. Read the request's own words for every bound before using a pattern from this table.

**Request wording and the inclusive flags.** Each phrase fixes one flag; follow the request's words, not a
pattern's default.
- "within the first 24 hours" of a stay that starts at the trigger: `start: trigger`, `end: start + 24h`,
  `start_inclusive: True` (an event at the trigger's own minute is within the first 24 hours);
  `end_inclusive: True` when "exactly 24 hours" is included.
- "after the prediction time up to and including exactly 24 hours later": `start_inclusive: False`,
  `end_inclusive: True`.
- "from the discharge time (an event recorded at the discharge time itself counts)": the window that starts
  at the discharge has `start_inclusive: True`.
- "exactly 30 days after discharge still counts": `end_inclusive: True`; "within 30 days" alone leaves the
  day-30 bound open (`outcome.boundary`).
- "between A and B": whether A and B themselves are in range is an open decision unless the request settles each
  end ("inclusive"; "at least" and "at most" include the number, "above" and "below" leave it out).

## 3. Traps (verified on this data)

1. Diagnoses, ICD procedures and DRGs carry the discharge time (see the data reference).
2. Events at the same minute are merged. `start -> discharge` can pick up a discharge at the trigger's own minute.
3. A record that ends before the outcome window closes gives label false unless a window requires later events.
4. A `->` bound that never finds its event drops the sample.
5. In-hospital `MEDS_DEATH` is at the same minute as `HOSPITAL_DISCHARGE//DIED` or up to a day later; in-ICU
   deaths are recorded before the ICU discharge; deaths after discharge are at 00:00 of the date.
6. `MEDS_BIRTH` is Jan 1 00:00 of the birth year.
7. Durations: `30d`, `24h`, `6570d`. `30d` is exactly 720 hours after the start, to the minute.
8. `end: null` runs to the end of the record, so the window also sees every later stay. An outcome or a
   criterion about the current stay must end at that stay's end (`start -> discharge`,
   `start -> icu_discharge`) or at a fixed offset; with `end: null`, a later stay's discharge or ICU admission
   would set the label.
9. A `has` constraint the spec does not state (for example "no new admission inside the outcome window")
   silently drops samples on the full data, where such records are common. Add one only when the spec
   asks for it or section 5 gives it as a usual default (a prediction at discharge leaves out stays that end
   in death in the hospital).
10. Some lab results have no numeric value (text such as "NEG", or nothing). A predicate with `value_min` or
   `value_max` never matches them; a predicate on the code alone does. "At least one lactate measured" is the
   code alone, `(1, None)`; "every lactate below 2" is no result at or above 2, `(None, 0)`, not "at least one
   result below 2"; `(None, 0)` also keeps a sample with no result at all, so add the code's `(1, None)` when a
   measurement is required.

## 4. Test patients

A test patient is a short synthetic timeline (4-15 events) built to sit on one decision boundary, for example a
readmission exactly 30 days after discharge, a death 1 minute inside the gap, or a patient who turns 18 in the
admission year. Include `MEDS_BIRTH` (time `YYYY-01-01 00:00`) so age criteria can be checked, use exact codes,
and keep patients independent. The expected rows are one `(prediction_time, label)` pair per sample the config
must produce for that patient, or `[]` if the patient must be excluded; a sample that any criterion or answer
leaves out has no row, whatever its outcome would have been. Prediction times must be exact to the
minute (for example the discharge time, or ICU admission + 24 h). Keep another stay's events off the minute of a
trigger or window bound unless the decision is about them: events of one minute are merged (trap 2).

## 5. Decisions requests usually leave open, and the usual defaults

A request rarely settles these; each changes some patient's label or cohort membership:

- `cohort.sampling`: every trigger, or only the first per patient (a patient with two stays gives two rows or one).
- `timing.gap`: a gap after the prediction time, and whether stays that end (death, discharge) inside it are left out.
- `outcome.boundary`: whether an event exactly at the end of the outcome window counts.
- `outcome.censoring`: a death or record end before the window closes: a negative, or left out.
- For an abnormal-lab outcome: whether a sample needs at least one measurement of the test in the outcome window
  (without one it is left out rather than negative) [`cohort.inclusion.<name>`]; whether an abnormal value at or
  before the prediction time (in this stay or an earlier one) leaves the sample out [`cohort.exclusion.<name>`];
  which specimen types count (serum or plasma, whole blood from a blood gas, ICU chart) [`codes.<concept>`]; and
  whether the cut-off value itself is abnormal [`codes.<concept>.threshold`].
- Each concept's code set: narrow or broad.

Which to ask: a decision changes labels when some plausible patient is labelled or kept differently under its
two readings. Of those the request leaves open, ask first about the outcome's definition and code set, the code
set of the concept that defines the cohort, and criteria that remove many stays (for a lab outcome: an abnormal
value up to the prediction time, no measurement in the outcome window; for a prediction during a stay: stays
that end early, `timing.gap`); then every trigger or only the first, the window's end, and a death or record
end inside the outcome window; then exclusions of small groups of stays and other
borderline codes. While questions remain, a default on any of these is a guess.

Usual defaults when nothing settles a decision: every trigger is a sample; no gap; the outcome window ends
inclusively; a death or record end before the window closes leaves a negative label; a prediction at hospital
discharge leaves out stays that end in death in the hospital (`cohort.exclusion.in_hospital_death`); hospice,
transfer and against-advice discharges stay in; a readmission is any new admission; a death is either record;
every ICU care unit counts; adults only when the request says adults. An answer that does not choose between a
question's two alternatives settles only what it says; the rest takes the usual default.
