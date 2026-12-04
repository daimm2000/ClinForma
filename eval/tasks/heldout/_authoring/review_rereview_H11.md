# Re-review of H11: requests and decisions

Scope: H11 only, from the requests lens: what `request.md` leaves open, compared with `hidden_spec.yaml` and
`must_ask.yaml`. Only problems are listed. Current state confirmed with `check_task H11` (PASS; demo 8 rows,
1 positive, 7 patients; hospice alternative changes 9111011 and 1 demo patient; boundary alternative changes
9111004 and 0 demo patients; 9 mutants, 0 surviving).

What the request alone leaves open, read cold: (1) whether "septic shock" means diagnosis codes or a clinical
definition, and which codes; (2) whether ICU and shock must coincide; (3) whether discharges to hospice stay
in; (4) whether day 30 counts; (5) how a death dated the day of discharge is handled. The request settles the
trigger, sampling, prediction time, the in-hospital-death exclusion, the window start and censoring.

Data fact used below, from `aces_runner` on the demo with a discharge-triggered config: there are 275
hospital discharges; the only three at 00:00 are `HOSPITAL_DISCHARGE//DIED` (10007818, 10023117, 10038081).
So 0 of 260 live discharges are at 00:00, while every post-discharge death is date-only at 00:00
(`demo_vocab.md`; guide §4 trap 5).

## Blocker 1: outcome.boundary is not a realistic label-changing decision

- Task / file: H11, `must_ask.yaml` (and `alternatives/outcome.boundary.yaml`, patient 9111004 in
  `timelines.yaml`).
- What is wrong: post-discharge deaths sit at 00:00, so a death can fall exactly on discharge + 30 days (to
  the minute) only when the live discharge is also at 00:00. The demo has no such discharge (0 of 260). The
  only patient whose label the other answer changes is the constructed 00:00 discharge 9111004. For any
  daytime discharge, a death dated the 30th day after discharge (00:00) lies before discharge + 30 d, so it
  counts under both the inclusive and the exclusive end. The answer the user gives ("A death exactly 30 days
  after discharge still counts") is therefore met by both configs on every realistic record. In
  date-resolution data, a careful analyst understands "day 30" as a calendar day, and the minute-level flag
  does not test that question.
- Why it matters: CLAUDE.md requires each underspecified task to leave out 2-3 label-changing decisions. In
  practice H11 has one (hospice). Both must-ask answers are also the common default, so on realistic data
  asking about the boundary can never pay off and not asking can never cost anything. The previous review
  called this minor (tests M6). I raise it to a blocker on new evidence: no live discharge in the demo is at
  00:00, and the user's answer cannot tell the two configs apart in realistic records.
- Fix (preferred, and it also fixes Minor 1): replace the boundary must-ask with the same-day-death decision.
  Remove the parenthetical "(a death recorded at the discharge time itself counts)" from `request.md`. Add the
  must-ask key `outcome.window`, also filed under `timing.gap`, with the hidden answer "A death dated the day
  of discharge counts, even when the death record carries an earlier time than the discharge." This answer is
  non-default, because a window that starts at the discharge minute misses such a death. Intended semantics:
  the outcome window runs from 24 h before the discharge, exclusive, to discharge + 30 d. In-hospital deaths
  are already excluded, so a live discharge can have no death before it except a same-day, date-only one.
  First check with `aces_runner` that es-aces 0.8.2 can express a label window whose start lies before
  `index_stay.end`. The guide lists offsets only on a window's own bound, so this is not certain. Add a
  realistic patient: hospice or home discharge at 14:00 with `MEDS_DEATH` at 00:00 the same day, expected
  true. The alternative is the current reference, which labels that patient false. `outcome.boundary` then
  becomes a "usual" key (inclusive), and 9111004 and 9111005 can stay as non-must-ask probes. If ACES cannot
  express this, choose another realistic must-ask instead, for example whether a discharge by transfer to
  another acute hospital (`HOSPITAL_DISCHARGE//ACUTE HOSPITAL`) is a qualifying discharge, probed by a
  daytime-discharge patient. Last resort: keep the task as it is, state in `notes.md` and `review.md` that
  the boundary decision matters only for a 00:00 live discharge, which the demo never has, and let Howie
  accept a task with one realistic must-ask.

## Minor 1: a death dated the day of a daytime discharge is labelled a survivor, and the note says otherwise

- Task / file: H11, `hidden_spec.yaml` (`outcome.window` note and value; the same idea in `timing.gap`);
  `request.md` parenthetical.
- What is wrong: the note says "deaths after discharge are recorded with a date only, so a death on the day
  of discharge can carry the discharge time". That holds only for a 00:00 discharge. After a discharge at,
  for example, 14:00, a death the same evening is recorded at 00:00 that day, before the discharge. It falls
  outside a window that starts at the discharge, and the patient is labelled a survivor. Hospice discharges
  are kept in this cohort, so same-day deaths are clinically plausible. The note implies they count, but the
  `value` (and the reference) does not count them. The request's parenthetical is worded around the same
  00:00 artifact (patient 9111010).
- Why it matters: no label changes in the current data, because the demo has no same-day post-discharge
  death and no hidden patient has one. But a system that asks about `outcome.window` and follows the note's
  evident intent (count deaths on the discharge date) would build a different config than the value
  describes, and a clinically correct label (died within 30 days) is defined as false.
- Fix: adopt the replacement in Blocker 1 if ACES can express it. Otherwise, make the value explicit ("a death dated the
  discharge day but stamped before a daytime discharge is not counted") and rewrite the note so that it does
  not claim same-day deaths count. Add the 14:00-discharge, same-day-death patient either way.

## Minor 2: "septic shock" by diagnosis codes vs. a clinical definition is settled silently

- Task / file: H11, `request.md`; `hidden_spec.yaml` (`codes.septic_shock`, `cohort.inclusion.septic_shock`).
- What is wrong: the request says "patients who were in the ICU with septic shock" (from the Chia criterion
  "admitted to the ICU in septic shock"). An ICU analyst may well read that as Sepsis-3 septic shock
  (vasopressors plus lactate above 2 mmol/L), which the demo can express with medication and lab codes,
  rather than ICD codes R65.21 or 785.52, which are known to be insensitive. The hidden answer (codes only)
  is the usual choice for a code-based cohort, and a system that asks gets it. Still, the request gives no
  hint that a diagnosis is meant.
- Why it matters: a clinical definition would change many demo rows. No hidden patient separates the two,
  so this is minor as long as codes stay the intended reading.
- Fix: change the wording to "patients who were in the ICU and coded with septic shock during that hospital
  stay" (or "with a septic shock diagnosis"). This does not reveal which codes count, so the code-set question
  stays open. Record the wording change in `notes.md`.

## Minor 3: review.md is stale for H11, and notes.md points to a section that does not exist

- Task / file: `review.md`, H11 section (lines 406-437), summary row (line 21) and waiver list (line 37);
  H11 `notes.md` ("Independent review").
- What is wrong: the H11 table still shows the old request (without the parenthetical), `codes.septic_shock`
  as must-ask with severe sepsis counted, no `cohort.exclusion.hospice` row, the old `septic_shock` regex
  (`78552|99592`, `R652[01]`), and a waiver that `notes.md` says was removed. `notes.md` says the findings
  are listed in "review.md (section Independent review)", but `review.md` has no such section.
- Why it matters: Howie approves `review.md`, and for H11 it describes a task that no longer exists. No label
  changes.
- Fix: regenerate the H11 section, the summary row and the waiver list from the current files, and add the
  Independent review section, or point `notes.md` to the file that holds those findings.
