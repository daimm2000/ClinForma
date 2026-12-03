# Task authoring guide

For anyone who writes evaluation tasks for ClinForma: the held-out authoring session in
`../ClinForma-heldout/` (brief §5.8) and the development session when it adds dev tasks. It covers the
setup, the task-folder format, the decision-point keys, ACES, the tools and `check_task`. It says nothing
about the system being evaluated, on purpose.

## 1. Setup

Everything runs in the repo's Python environment. Nothing needs installing, and the commands work from
any directory.

```bash
# from the authoring workspace (/Users/gin/Desktop/COMSE6998/ClinForma-heldout/)
PY=../ClinForma/ClinForma/.venv/bin/python

$PY -m clinforma.tools.lookup_codes "creatinine" --prefix LAB   # search the demo vocabulary
$PY -m clinforma.tools.aces_runner H01/reference.yaml             # run a config on the demo data
$PY -m clinforma.eval.check_task H01                              # validate one task folder
$PY -m clinforma.eval.check_task H*/                              # validate every task folder
```

The data is the public MIMIC-IV demo (100 patients) in MEDS format, built with MIMIC_IV_MEDS 0.5.0.
`demo_vocab.md` lists its codes, their formats, when each kind of event is timestamped, and key counts.
Never use full MIMIC-IV.

## 2. The task folder

```
<task_id>/                 H01 ... H15 for held-out tasks
  request.md               what the user types
  hidden_spec.yaml         the intended answer for every decision point the labels depend on
  must_ask.yaml            the decision points request.md leaves out, with answers ([] if none)
  reference.yaml           reference ACES config, written from hidden_spec.yaml alone
  timelines.yaml           hidden boundary patients and their expected rows, written from hidden_spec.yaml alone
  notes.md                 source criterion, who wrote what, disagreements and how they were settled
  mutation_waivers.yaml    optional: mutants that cannot change any label, each with a reason
```

### request.md

One to four plain sentences, as a clinician or researcher would type them. Do not use decision-point key
names or ACES terms.
- Fully specified task: the request settles every decision that changes a label.
- Underspecified task: the request leaves out 2-3 label-changing decisions, listed in `must_ask.yaml`.

### hidden_spec.yaml

```yaml
task_id: H01
fields:
  outcome.boundary:
    value: inclusive; an admission exactly 30 days after discharge (to the minute) is a readmission
    note: A readmission exactly 30 days after discharge still counts as a readmission.
  codes.heart_failure:
    value: "ICD-9 428.x and ICD-10 I50.x diagnoses only: regex ^DIAGNOSIS//ICD//(9CM//428|10CM//I50)"
    note: Heart failure means ICD-9 428.x or ICD-10 I50.x codes only; hypertensive heart disease codes do not count.
    aliases: [hf, chf, heart_failure_codes]
```

- One field per decision point the labels depend on: every fixed key that applies, plus every parametric
  key the task uses (criteria, code sets, thresholds). See §3.
- `value`: precise enough to write both the config and the expected labels from it alone (codes or regexes,
  units, inclusive or exclusive, what a window is anchored to).
- `note`: one plain-language sentence that settles the decision. **The simulated user replies with exactly
  this sentence** when a system asks about the key, so write it as the user's answer, without ACES terms.
  Questions about keys that are not in `hidden_spec.yaml` get "No preference; use the usual definition."
- `aliases`: only on parametric keys. List other names a system might use for the same concept
  (`hf`, `chf`). Fixed keys always match exactly, and `check_task` rejects aliases on them.

### must_ask.yaml

```yaml
- key: outcome.boundary
  answer: A readmission exactly 30 days after discharge counts as a readmission.
```

- Each key must be in `hidden_spec.yaml`, and at least one hidden patient should probe it.
- `answer` restates the hidden decision for the review table; keep it consistent with the field's `note`.
- Fully specified tasks: `[]`.
- Across the underspecified tasks, about half of the must-ask answers should differ from the common
  default, which is what a careful analyst would assume without asking. Otherwise asking can never pay off.
  Say in `notes.md` which answers differ.

### reference.yaml

An ACES config (es-aces 0.8.2) written from `hidden_spec.yaml` alone. §4 summarises ACES and its traps.

### timelines.yaml

```yaml
patients:
  - subject_id: 9101001
    probes: [outcome.boundary]
    note: readmitted exactly 30 days after the first discharge
    events:
      - {time: "2100-01-01 00:00", code: MEDS_BIRTH}
      - {time: "2170-03-01 08:00", code: "HOSPITAL_ADMISSION//EW EMER.//EMERGENCY ROOM"}
      - {time: "2170-03-04 08:00", code: "HOSPITAL_DISCHARGE//HOME"}
      - {time: "2170-04-03 08:00", code: "HOSPITAL_ADMISSION//EW EMER.//EMERGENCY ROOM"}
      - {time: "2170-04-06 08:00", code: "HOSPITAL_DISCHARGE//HOME"}
      - {time: "2170-06-01 09:00", code: "LAB//RESULT//50912//mg/dL", value: 1.0}   # the record continues
    expected:                        # one row per sample; [] means excluded from the cohort
      - {prediction_time: "2170-03-04 08:00", label: true}
      - {prediction_time: "2170-04-06 08:00", label: false}
```

- `subject_id`: 9,000,001-9,999,999 (MIMIC-IV ids start at 10,000,000). For task HNN use 9,1NN,001 onwards
  (H07: 9107001, 9107002, ...). Ids must be unique within a file.
- `time`: `"YYYY-MM-DD HH:MM"`. Use `time: null` for static codes such as `GENDER//F`.
- Start every patient with `MEDS_BIRTH`. MIMIC-IV puts it at Jan 1 00:00 of the birth year.
- Every `code` must exist in the demo vocabulary (`demo_vocab.md`, `lookup_codes`). Give labs a numeric
  `value` in the code's unit.
- `probes`: the decision-point keys the patient tests (each must be in `hidden_spec.yaml`).
- `expected`: one row per sample. `prediction_time` is the config's index timestamp (for example the
  discharge time, or ICU admission + 24 h); `label` is true or false. `[]` means the patient produces no
  sample at all. The expected rows come from `hidden_spec.yaml`, never from running the reference.
- Put each patient right at a boundary: on it and one unit past it (day 30 and day 31), a code just inside
  and just outside the code set, a lab value exactly at the threshold, a death inside the gap, a record that
  ends early. Start with 4-8 patients per task and add more until no mutant survives (§5).
- Avoid events at the same minute unless the decision is about them (§4, trap 2).

### notes.md

- The Chia source criterion (id and text) behind the eligibility wording.
- Which decisions the request leaves out, and which hidden answers differ from the common default.
- Who wrote each file (the authoring session; the subagent that wrote `reference.yaml`).
- Every `check_task` disagreement between the reference and the expected rows, and how it was settled
  against `hidden_spec.yaml`.
- Waived mutants, if any, are explained in `mutation_waivers.yaml`.

### mutation_waivers.yaml

```yaml
- mutant: flip_inclusive:windows.input.end_inclusive
  reason: The input window has no constraints and its end is the prediction time under both settings.
```

Waive a mutant only when it cannot change any label in realistic data. To support the reason, copy
`reference.yaml`, apply the mutant by hand, and check with `aces_runner` that the demo rows and positives are
unchanged.

## 3. Decision-point keys

The frozen list is in `decision_point_keys.md`; in short:

| Key | Question it answers |
|---|---|
| `cohort.trigger` | Which event starts a sample (hospital admission, ICU admission, discharge, ...) |
| `cohort.sampling` | Every qualifying event, or only the first per patient |
| `timing.prediction_time` | When the prediction is made |
| `timing.input_window` | Which data the model may use |
| `timing.gap` | Gap between input and outcome window, and who is excluded during it |
| `outcome.event` | Which event counts as positive |
| `outcome.window` | What the outcome window is anchored to, and its length |
| `outcome.boundary` | Whether the window end counts (is day 30 positive?) |
| `outcome.censoring` | What happens when the record ends, or the patient dies, before the window closes |
| `cohort.inclusion.<name>` | An inclusion criterion (age, prior diagnosis, lab, medication) and its time range |
| `cohort.exclusion.<name>` | An exclusion criterion, e.g. died or left within the first 24 h |
| `codes.<concept>` | Which codes define a concept |
| `codes.<concept>.threshold` | A lab threshold: value, unit, and whether the cut-off is inclusive |

`<name>` and `<concept>` are lower_snake_case. A criterion usually needs two or three keys: the criterion
itself (`cohort.inclusion.ckd`), its code set (`codes.ckd`) and, for labs, its threshold
(`codes.creatinine.threshold`).

## 4. ACES in brief (es-aces 0.8.2)

A complete example (30-day readmission after discharge, adults with prior heart failure):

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
  index_stay:                      # from the admission to the next discharge
    start: trigger
    end: start -> discharge
    start_inclusive: True
    end_inclusive: True
    index_timestamp: end           # predict at discharge
    has:
      died_in_hospital: (None, 0)
  adult:                           # no birth in the 18 years (6570 days) before admission
    start: end - 6570d
    end: trigger
    start_inclusive: True
    end_inclusive: True
    has:
      birth: (None, 0)
  hf_history:
    start: null                    # start of the record
    end: index_stay.end
    start_inclusive: True
    end_inclusive: True
    has:
      heart_failure: (1, None)
  target:
    start: index_stay.end
    end: start + 30d
    start_inclusive: False
    end_inclusive: True            # day 30 counts
    label: admission
    has:
      death: (None, 0)             # leave out discharges followed by death within 30 days
```

**Predicates.**
- `code: EXACT_CODE` or `code: {regex: "^PREFIX//.*"}`.
- Numeric: `value_min`, `value_max`, `value_min_inclusive`, `value_max_inclusive`, for example
  creatinine above 1.3: `{code: LAB//RESULT//50912//mg/dL, value_min: 1.3, value_min_inclusive: False}`.
- Derived: `expr: or(a, b)` or `expr: and(a, b)`, one level only. `or(a, and(b, c))` fails: define
  `b_and_c` first.

**Trigger.** One predicate name. Every event of that predicate starts a candidate sample. To keep only the
first per patient, add a window that allows no earlier trigger event:

```
  first_only:
    start: null
    end: trigger
    start_inclusive: True
    end_inclusive: False
    has:
      admission: (None, 0)         # the trigger predicate
```

**Windows.**
- `start` and `end` are written as:
  - `trigger`, `<window>.start` or `<window>.end`;
  - this window's other bound, with a time offset: `start + 30d`, `end - 6570d`, `trigger + 24h`;
  - `start -> <predicate>`: up to the next event of that predicate;
  - `null`: the start of the record.
- `start_inclusive` and `end_inclusive` say whether events exactly at the bound count.
- `has:` maps predicates to `(min, max)` event counts in the window. `None` is unbounded: `(None, 0)`
  means none, `(1, None)` means at least one. Write `has` in block style (one predicate per line). In YAML
  flow style, `has: {death: (None, 0)}` is split at the comma and fails to load; quote the tuple
  (`{death: "(None, 0)"}`) if you need one line.
- Exactly one window has `label: <predicate>`. The label is true when at least one event of that predicate
  falls in that window.
- Exactly one window has `index_timestamp: start` or `index_timestamp: end`. That is the prediction time.
- A sample is dropped when any `has` constraint fails, or when a `->` window never finds its event.

**Traps (all verified on es-aces 0.8.2 with this data):**
1. Diagnoses, ICD procedures and DRGs carry their admission's **discharge** time. A diagnosis from the
   current stay is not available before discharge.
2. All events at the same minute are merged into one row. A `start -> discharge` window can pick up a
   discharge at the trigger's own minute, even with `start_inclusive: False`. Two admissions at the same
   minute that resolve to the same discharge produce two identical rows.
3. A patient whose record ends before the outcome window closes gets label false, unless a window
   requires events after the outcome window.
4. A `->` window drops the sample when the event never comes (for example, no ICU discharge or death after
   the gap means the stay is excluded).
5. Death times. In-hospital deaths (15 in the demo): `MEDS_DEATH` is at the same minute as
   `HOSPITAL_DISCHARGE//DIED` in 11 and 21-23 hours after it in 4. In-ICU deaths are recorded before the
   ICU discharge. Out-of-hospital deaths (16) are date-only (00:00), 2-353 days after the last discharge.
6. `MEDS_BIRTH` is Jan 1 00:00 of the birth year, so ages are approximate.

## 5. check_task

`$PY -m clinforma.eval.check_task <folder> [--no-mutation] [--json]` exits with 1 when any check fails.
It takes about a second per task. Its checks, in order:

1. The files exist and parse, the keys are valid, every `must_ask` key is in `hidden_spec.yaml`, and the
   `probes` are hidden-spec keys. It warns when no patient probes a `must_ask` key.
2. Every timeline code is in the demo vocabulary.
3. `reference.yaml` loads in ACES.
4. `reference.yaml` on the hidden patients reproduces every expected row, and nothing else. Duplicate rows
   count as a difference.
5. `reference.yaml` on the demo data: rows, positives and patients. It warns on 0 rows or a single label value.
6. The mutation check. Each mutant makes one change to the reference:
   - `flip_inclusive:windows.<w>.<flag>` or `flip_inclusive:predicates.<p>.<flag>`: flip one `*_inclusive` flag;
   - `shift_duration:windows.<w>.<bound>#<i>+1` or `-1`: shift one duration by one of its own units;
   - `drop_has:windows.<w>.has.<predicate>`: drop one `has` constraint.

   A mutant **survives** when its output on the hidden patients equals the reference's output. Add a
   patient that tells the two apart, or waive the mutant with a reason.

Example output:
```
check_task hf_readmission_30d: PASS
  demo data: 81 rows, 21 positive, 22 patients
  mutants: 15 total, 0 surviving, 2 waived, 0 invalid (config no longer runs)
```

When a patient's rows differ from the expected rows, decide against `hidden_spec.yaml` which side is
wrong, fix that side, and record the disagreement in `notes.md`.

## 6. Tools

- `lookup_codes "<words>" [--prefix LAB|DIAGNOSIS|MEDICATION|...] [--limit N] [--json]`. Words are
  matched, case-insensitively, against the code and its description, and all of them must match. A query
  starting with `^` is a regular expression over the code (`"^DIAGNOSIS//ICD//10CM//I50"`). Each result shows
  the number of events, the number of patients, and the unit and value range for labs.
- `aces_runner <config.yaml> [--data demo|<parquet>] [--rows N]` runs a config and prints rows and
  positives.
- `check_task` builds the hidden patients' MEDS file itself, so you never need to build timelines by hand.
