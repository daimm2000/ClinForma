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
$PY -m clinforma.eval.check_task H*/ --tasks tasks.yaml           # ... and the task set's tasks.yaml (§5)
$PY -m clinforma.eval.second_reference H*/                        # a second model writes reference_g.yaml (§5)
$PY -m clinforma.eval.compare_refs H*/ --other reference_g.yaml   # patients whose rows differ between the two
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
  alternatives/<key>.yaml  one per must_ask key: the reference rewritten for the other answer
  reference.yaml           reference ACES config, written from hidden_spec.yaml alone
  timelines.yaml           hidden boundary patients and their expected rows, written from hidden_spec.yaml alone
  notes.md                 source criterion, who wrote what, disagreements and how they were settled
  mutation_waivers.yaml    optional: mutants that cannot change any label, each with a reason
  reference_g.yaml         second reference, written by another model from hidden_spec.yaml alone (§5)
```

A set of tasks also has one file next to the task folders, `tasks.yaml` (§2, "tasks.yaml").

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
  (`hf`, `chf`): synonyms, abbreviations, another word order, the negated wording. Give every parametric
  key four to eight, each specific enough that it cannot match another key of the same task. A question
  reaches a key of its family when its name equals the key's name or an alias, when one of the two
  contains the other (three or more characters), or when at least half of the words in the two names are
  shared. Names for one concept differ mostly in word choice and word order (`prior_dialysis`,
  `dialysis_history`, `on_dialysis`), so also list the concept's core word on its own (`dialysis`), unless
  another key of the task could be meant by it. An alias is the `<name>` part only, never a full key, and
  a question only matches keys of its own family. A family
  is one row of the parametric table in §3 (`cohort.inclusion`, `cohort.exclusion`, `codes.<concept>`,
  `codes.<concept>.threshold`), so `codes.sodium` and `codes.sodium.threshold` each need their own aliases.
  `check_task` rejects an alias that is also the name of another key of its family, and an alias listed
  under two keys of one family, because a question filed under it would get the other key's answer. Fixed
  keys always match exactly, and `check_task` rejects aliases on them.

**One decision, several keys.** The simulated user answers by key, so a question filed under a key that
`hidden_spec.yaml` does not have gets "No preference; use the usual definition", even when it asks about a
decision the task settles. Some decisions can honestly be filed under more than one key:
- leaving out samples whose stay ends, or who die, before the outcome window starts:
  `cohort.exclusion.<name>` or `timing.gap`;
- what happens when the patient dies, leaves, or has no measurement inside the outcome window:
  `outcome.censoring`, or `cohort.exclusion.<name>` / `cohort.inclusion.<name>`;
- a criterion that can be worded as an inclusion or as an exclusion (measured or not measured, adult or
  minor): `cohort.inclusion.<name>` or `cohort.exclusion.<name>`.

For every must-ask decision, list each key under which a careful reader of `decision_point_keys.md` could
file a question about it, and put the decision's note sentence, word for word, into the `note` of each of
those keys. A key that also has a decision of its own gets its own sentence followed by the shared one. Give
an added key the same `value`, starting with "Same decision as <key>:". `must_ask.yaml` still lists the
decision once. The scorer counts a must-ask decision as asked when the system received its sentence under
any key, and `check_task` prints the other keys that carry each must-ask sentence, so check that list.

### must_ask.yaml

```yaml
- key: outcome.boundary
  answer: A readmission exactly 30 days after discharge counts as a readmission.
```

- Each key must be in `hidden_spec.yaml` and is listed once. At least one hidden patient should probe it,
  or probe another key that carries its sentence. The file `alternatives/<key>.yaml` shows that the patient
  does (next section).
- `answer` restates the hidden decision for the review table; keep it consistent with the field's `note`.
- Fully specified tasks: `[]`.
- Across the underspecified tasks, about half of the must-ask answers should differ from the common
  default, which is what a careful analyst would assume without asking. Otherwise asking can never pay off.
  Say in `notes.md` which answers differ.

### alternatives/

A must-ask decision is one whose answer changes some patient's label. The `probes` tags only claim this;
the files in `alternatives/` show it by running. Write one file per `must_ask` key, named after the key
(`alternatives/outcome.boundary.yaml`): a copy of `reference.yaml` in which only that decision is changed,
to the answer an analyst would most plausibly use without asking.
- When the hidden answer differs from the common default, the other answer is the common default.
- When the hidden answer is the common default, the other answer is the most plausible other reading of
  the request.

Start the file with a comment line that states the other answer in one sentence, and change nothing else
in the config. The sentence covers everything the change does to the rows: a flag that two rules share
changes both. `check_task` runs each file (§5, check 7):
- the file must exist, and its rows must differ from the reference's rows for at least one hidden patient.
  That patient should list the key under `probes`;
- `check_task` prints the hidden patients whose rows change and the config paths in which the file differs
  from `reference.yaml`. Read both lists: the paths are the ones this decision needs and no others, and no
  two files may be the same config. Write every file from `reference.yaml`, never from another alternative:
  `check_task` warns when one file contains every change of another, and when a file gives no rows at all;
- `check_task` prints how many demo patients get different rows. Zero is allowed: the decision then shows
  only on the hidden patients (for example a boundary that no demo patient sits on).

Write these files once `reference.yaml` reproduces the expected rows, and rewrite them whenever
`reference.yaml` changes. If an alternative changes no hidden patient, the task has no patient at that
decision's boundary: add one, with expected rows written from `hidden_spec.yaml` as always. If no patient's
rows can depend on the decision (for example an input window that carries no criterion), it is not a
must-ask decision: take the key out of `must_ask.yaml`.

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
      - {time: "2170-03-04 08:00", code: "DIAGNOSIS//ICD//10CM//I5023"}     # at its stay's discharge time
      - {time: "2170-04-03 08:00", code: "HOSPITAL_ADMISSION//EW EMER.//EMERGENCY ROOM"}
      - {time: "2170-04-06 08:00", code: "HOSPITAL_DISCHARGE//HOME"}
      - {time: "2170-04-06 08:00", code: "DIAGNOSIS//ICD//10CM//I5023"}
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
- Give every diagnosis, ICD-procedure, DRG and HCPCS event (`DIAGNOSIS//`, `PROCEDURE//ICD//`, `DRG//`,
  `HCPCS//`) the exact time of its stay's `HOSPITAL_DISCHARGE` event, as in the data (`demo_vocab.md` §2;
  §4, trap 1). `check_task` fails otherwise. A code of the current stay is therefore never in the record
  before that stay's discharge, and no patient may show one earlier: a patient that needs the code before a
  prediction time carries it on an earlier admission, and a stay with no discharge in the record has none.
- Avoid other events at the same minute unless the decision is about them (§4, trap 2).
- Start a patient's `note` with `[convention]` when its expected rows depend on a convention that neither
  `request.md` nor any hidden-spec note states (for example counting 18 years as 6570 days), and with
  `[added-after-check]` when the patient was written, or its events or expected rows were changed, after
  the first `check_task` run on the task.

### notes.md

- The Chia source criterion (id and text) behind the eligibility wording.
- Which decisions the request leaves out, and which hidden answers differ from the common default.
- Who wrote each file (the authoring session; the subagent that wrote `reference.yaml`).
- Every `check_task` disagreement between the reference and the expected rows, and how it was settled
  against `hidden_spec.yaml`.
- Waived mutants, if any, are explained in `mutation_waivers.yaml`.

### tasks.yaml (one per task set, next to the task folders)

```yaml
H01:
  type: readmission                 # mortality | readmission | abnormal_lab | post_discharge_mortality | icu_stay
  clinical_areas: [cardiology, nephrology]   # areas the eligibility criteria and the outcome draw on
  resembles_guide_example: false    # same trigger, outcome and cohort concept as this guide's worked example
  changed_after_first_pass: unchanged   # unchanged | request | definition
  defaults:                         # every must_ask key: is the hidden answer the common default?
    outcome.boundary: non-default
    cohort.sampling: default
```

The common default is what a careful analyst would assume without asking. A fully specified task has no
`defaults`.

`changed_after_first_pass` says what changed after the task first passed `check_task`:
- `definition`: the cohort, the outcome, the prediction time or the list of must-ask decisions changed (a
  `value` in `hidden_spec.yaml` changed its meaning, or `must_ask.yaml` gained or lost a decision);
- `request`: nothing of that kind changed, but the wording of `request.md` did;
- `unchanged`: neither.

Keys added for a decision that already existed (One decision, several keys), aliases, patients, notes and
corrections of `reference.yaml` do not count as a change.

This file fixes, before any system runs, the groups the results are reported by, and it cannot change
after the tasks are frozen, so check it with `check_task ... --tasks tasks.yaml` (§5). The worked examples
in this guide (the heart-failure readmission values, patient 9101001, the config in §4) come from a
development task: do not reuse them as a task.

### mutation_waivers.yaml

```yaml
- mutant: flip_inclusive:windows.input.end_inclusive
  reason: The input window has no constraints and its end is the prediction time under both settings.
```

Waive a mutant only when it cannot change any label in realistic data. `check_task` runs every waived
mutant on the demo data and fails when a demo patient's rows change, so a waiver that passes is one that
leaves the demo rows as they are. Put a reason that contains a colon followed by a space in quotes;
without them the file is not valid YAML.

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

`$PY -m clinforma.eval.check_task <folder> [--no-mutation] [--json] [--tasks tasks.yaml]` exits with 1 when
any check fails. It takes about a second per task. Its checks, in order:

1. The files exist and parse, the keys are valid, every `must_ask` key is in `hidden_spec.yaml` and listed
   once, the `probes` are hidden-spec keys, and every alias leads to its own key (§2, `aliases`). It warns
   when no patient probes a `must_ask` key or a key that carries its sentence.
2. Every timeline code is in the demo vocabulary, and every diagnosis, ICD-procedure, DRG and HCPCS event
   is at one of its patient's `HOSPITAL_DISCHARGE` times, because no other record can occur in the data.
3. `reference.yaml` loads in ACES, and no window with `has` constraints has zero length, wherever it
   starts (`end: start + 0h`, `end: start`, `start: end`): ACES ignores the constraints of such a window
   without a message.
4. `reference.yaml` on the hidden patients reproduces every expected row, and nothing else. Duplicate rows
   count as a difference.
5. `reference.yaml` on the demo data: rows, positives and patients. It warns on 0 rows or a single label value.
6. The mutation check. Each mutant makes one change to the reference:
   - `flip_inclusive:windows.<w>.<flag>` or `flip_inclusive:predicates.<p>.<flag>`: flip one `*_inclusive` flag
     (a threshold whose `value_*_inclusive` flag is left out is exclusive in ACES, and its mutant makes it inclusive);
   - `shift_duration:windows.<w>.<bound>#<i>+1` or `-1`: shift one duration by one of its own units;
   - `drop_has:windows.<w>.has.<predicate>`: drop one `has` constraint.

   A mutant **survives** when its output on the hidden patients equals the reference's output. Add a
   patient that tells the two apart, or waive the mutant with a reason. Do not add a patient that could
   not occur. When a window tests diagnosis, ICD-procedure, DRG or HCPCS codes up to a prediction time
   before discharge, a code sits exactly at its end only when a stay is discharged at that very minute:
   use such a patient if the cohort allows one, and otherwise waive the window's `end_inclusive` mutant.
7. The other answer. For each `must_ask` key it runs `alternatives/<key>.yaml` on the hidden patients and on
   the demo data, and prints the hidden patients whose rows change and the config paths in which the file
   differs from `reference.yaml`. The check fails when the file is missing or does not run, when it is
   the same config as `reference.yaml` or gives the reference's rows on every hidden patient, and when two
   files are the same config. It warns when none of the patients whose rows change lists the key, or a key
   that carries its sentence, under `probes`; when a file gives no rows at all on the hidden patients and
   the demo data; when one file contains every change of another, so that it was written from that file
   and not from the reference; and when a file in `alternatives/` is not named `<must_ask key>.yaml`: such
   a file is not checked.
8. Codes recorded at discharge. Diagnosis, ICD-procedure, DRG and HCPCS events carry their admission's
   discharge time (§4, trap 1; `demo_vocab.md` §2). It warns when the reference selects samples by such
   codes after the prediction time, counted over the reference's rows on the demo data and on the hidden
   patients: the criterion then uses codes that are not in the record yet when the prediction is made.
   Three forms are reported: a `has` constraint on such codes in a window that ends after the prediction
   time; a window that runs to an event of such codes (`start -> <predicate>`) that comes after the
   prediction time; and a trigger on such codes that comes after the prediction time. Predict at
   discharge, or test the codes only up to the prediction time. Only codes of stays already discharged by
   then count (for a prediction made during a stay, the codes of earlier admissions), and the codes in
   `timelines.yaml` stay at their discharge times. On the window that carries the `label`, a `has`
   constraint on the label predicate itself is not checked, because an outcome may be defined by later
   codes; a `has` constraint on any other predicate there is, also on one the label is built from. A
   window that only requires the record to continue (§4, trap 3) should use ACES's built-in
   `_ANY_EVENT: (1, None)`, which this check ignores; a pattern over several code families that include
   these codes is reported. If the reference is meant to look past the prediction time, give the reason in
   `notes.md`. To run this check on any config: `$PY -m clinforma.eval.timing <config.yaml>`.

With `--tasks tasks.yaml`, `check_task` also checks the task set's file against the folders given: every
folder has one entry and every entry a folder, and no entry is listed twice; `type` is one of the five
listed in §2; `clinical_areas` is a list with at least one area; `resembles_guide_example` is true or
false; `changed_after_first_pass` is `unchanged`, `request` or `definition`; and `defaults` lists exactly
the task's `must_ask` keys, each `default` or `non-default`. It prints the number of tasks per type, the number of must-ask decisions with a
non-default answer, and the number of tasks per kind of change:

```
check_task tasks.yaml: PASS
  4 tasks: 1 abnormal_lab, 1 mortality, 2 readmission
  4 underspecified, 0 fully specified; 10 must-ask decisions, 8 with a non-default answer
  changed after the first pass: 4 unchanged
```

A task is finished when `check_task` prints PASS and no warning, or when `notes.md` gives the reason for
each warning that remains. The task set is finished when every task is, and the `--tasks` check passes.

Example output (`--json` prints the same content as one JSON object per folder, and one for `tasks.yaml`):
```
check_task hf_readmission_30d: PASS
  demo data: 81 rows, 21 positive, 22 patients
  must-ask codes.heart_failure: also answered under (no other key); the other answer changes 1 hidden and 0 demo patient(s)
      hidden patients changed: 9000103
      differs from reference.yaml in: predicates.heart_failure.code.regex
  must-ask outcome.boundary: also answered under (no other key); the other answer changes 2 hidden and 0 demo patient(s)
      hidden patients changed: 9000101, 9000112
      differs from reference.yaml in: windows.target.end_inclusive
  must-ask outcome.censoring: also answered under (no other key); the other answer changes 3 hidden and 3 demo patient(s)
      hidden patients changed: 9000107, 9000108, 9000112
      differs from reference.yaml in: windows.target.has.death
  mutants: 15 total, 0 surviving, 2 waived, 0 invalid (config no longer runs)
```

When a patient's rows differ from the expected rows, decide against `hidden_spec.yaml` which side is
wrong, fix that side, and record the disagreement in `notes.md`.

**The second reference.** `check_task` compares the reference with the expected rows on the hidden
patients only; on the demo data the reference's own rows are the answer. To check those too, a model of
another family writes a second config from `hidden_spec.yaml` alone, and the two are compared row by row:

```bash
$PY -m clinforma.eval.second_reference H*/                        # writes H*/reference_g.yaml (1-6 minutes per task)
$PY -m clinforma.eval.compare_refs H*/ --other reference_g.yaml   # exit code 0 same, 1 different, 2 error
```

`compare_refs` lists every demo patient and hidden patient whose rows differ, with the rows of each config
and, for hidden patients, the expected rows. Settle each difference against `hidden_spec.yaml`:
- `reference.yaml` is wrong: fix it and run `check_task` again;
- the second config is wrong: leave `reference.yaml` as it is;
- `hidden_spec.yaml` does not determine the rows: make its `value` precise, and add a hidden patient if a
  label depends on it.

Record every difference and how it was settled in `notes.md`, also when the reference was right, and keep
`reference_g.yaml` in the task folder. When `hidden_spec.yaml` changes afterwards, write the second
reference again (`second_reference <folder> --force`) and compare again. If `second_reference` fails for a task, a fresh subagent that sees
only `hidden_spec.yaml` and §4 writes `reference_b.yaml` instead (`--other reference_b.yaml`).

## 6. Tools

- `lookup_codes "<words>" [--prefix LAB|DIAGNOSIS|MEDICATION|...] [--limit N] [--json]`. Words are
  matched, case-insensitively, against the code and its description, and all of them must match. A query
  starting with `^` is a regular expression over the code (`"^DIAGNOSIS//ICD//10CM//I50"`). Each result shows
  the number of events, the number of patients, and the unit and value range for labs.
- `aces_runner <config.yaml> [--data demo|<parquet>] [--rows N]` runs a config and prints rows and
  positives.
- `timing <config.yaml> [--data demo|<parquet>] [--json]` runs check 8 on any config. It prints every
  trigger, window bound and `has` constraint that uses such codes, with the number of rows in which it
  comes after the prediction time. Exit code 0: none does; 1: at least one does; 2: the check could not be
  made (the config does not run, has no prediction time, or gives no rows on the data).
- `check_task` builds the hidden patients' MEDS file itself, so you never need to build timelines by hand.
