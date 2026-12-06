# Optimizing the adaptive system: diagnosis and recommendation (Dec 6, 2026)

Status: reviewed on Dec 6 with two more held-out checks (§3.6, §3.7). Decision in §2: one change to the adaptive
graph (§6), implemented on Dec 6 on branch `adaptive-rev4`; result in §8. Main, the demo and the slides stay
unchanged until after the talk.

## 1. The question

Can the adaptive graph (the third system) be improved further, with changes that are task-agnostic? The
constraints:
- **Task-agnostic:** each rule can be stated without naming a task, a clinical concept or a reference author's
  choice. It follows from the data format, the query language, the structure of EHR data or the question
  protocol.
- **Adaptive only.** Rule 4 is kept: the same model, tools, token cap and question cap for every system.
- **Development set first:** develop and check on the 15 dev tasks, then run the held-out set once, labelled
  post hoc.
- **Nothing before the talk:** nothing touches main, the demo or the slides before the Dec 7 talk.
- **Budget and time:** quota is short, and no fresh tasks will be written.

## 2. Decision (review of Dec 6)

**Make one change to the adaptive graph, after the talk: after the audit, the spec changes only on a user's answer
(§6). Build nothing else.** Nothing changes before the Dec 7 talk: main, the demo and the slides stay as they are,
and today's quota is kept for the live demo.

Why:
- **The ceiling is 10 of 15, and it is the fixed workflow's set.** Every task that any system gets right on full
  MIMIC-IV, fixed gets right (§3.6). Five tasks are wrong for every system. With the knowledge the systems share,
  no change to adaptive can gain more than 2 tasks.
- **One of those 2 is lost by adaptive's own repair loop.** Before the audit adaptive is right on 9 tasks, after it
  on 8 (§3.7). In that run the review called one failing patient a spec ambiguity. The field's owner changed the
  spec without asking the user, although the run had used none of its 4 questions, and the config was written
  again. Single and fixed are right on that task.
- **That route has never helped.** In all 174 saved adaptive runs it fired 3 times. It never asked the user, never
  turned a wrong run right, and twice turned a fully correct config wrong (§3.7).
- **The fix is general and nearly free.** It names no task or concept: it removes a path where an LLM changes the
  spec with no new information. Every other call replays from the cache, and the config it keeps in the affected
  run is already scored: right on the full data. Expected result: adaptive 9 of 15 (single 8, fixed 10), no
  regressed run.
- **Everything else stays rejected** (§5). No other candidate has evidence on either task set. With 15 tasks and
  one run, a gain of 1 or 2 tasks cannot be shown statistically: a 2-0 sign test gives p = 0.5.

What this is not: evidence that the change generalizes. It was found from held-out aggregates and recovers a known
run, so its number is a revision made after seeing held-out results and is labelled so (§6, "Records").

The first version of this section (Dec 6, before the review) recommended building nothing. Its diagnosis stands
(§3.1 to §3.5, §4): the full-data gap is mostly conventions that no system can know. The review added the two
checks that found the one exception.

## 3. Evidence

### 3.1 Held-out set (aggregates only, `heldout-rev3-full`, run 0)

| | single | fixed | adaptive |
|---|---|---|---|
| Right on demo + hidden patients | 8 | 12 | 13 |
| Right on full MIMIC-IV | 8 | 10 | 8 |
| Right on full data under S1 (same-minute artefact removed) | 8 | 10 | 9 |
| Wrong only on the full data (`errors`: full_data_only) | 0 | 2 | 5 |

Among adaptive's 5 full-data-only runs, 3 used all 4 questions, 1 used 3 and 1 used none.

### 3.2 Dev diagnosis (`dev-r3c`, the final code, scored on full MIMIC-IV)

`dev-r3c` was scored on full MIMIC-IV with C2B2 jobs 1980300 and 1980301. The aggregate folders are
`results/eval/dev-r3c-r` and `-full`.

**Method.** For every run that is right on demo + hidden but wrong on the full data, the run's final config was
compared with the task's reference.
- For each difference, a copy of the reference was made with only that difference put in (jobs 1980320 and
  1980321).
- A copy with all of the run's differences was also made (jobs 1980337 and 1980338).
- Every all-differences copy reproduces the run's full-data rows exactly, so the listed causes fully explain each
  run.
- Only aggregate full-data counts were read.

**Results** (of 15):

| | single | fixed | adaptive |
|---|---|---|---|
| Right on demo + hidden | 6 | 9 | 7 |
| Right on full data | 3 | 2 | 3 |
| Right on demo + hidden, wrong on full data | 3 | 7 | 4 |

The causes of the 14 runs in the last row (a run can have several):

| Cause | single | fixed | adaptive |
|---|---|---|---|
| T: the stay is anchored on its admission (ours) or on its discharge (MEDS-DEV) | 1 | 2 | 2 |
| E: death does not end the outcome window | 1 | 2 | 1 |
| M: a window from the admission includes the admission minute | 0 | 1 | 1 |
| D: death is the DIED discharge, not the death record | 0 | 1 | 1 |
| C1: lists the ICU units seen in the demo where the reference uses a prefix | 0 | 3 | 0 |
| C2: a code absent from the demo | 1 | 1 | 1 |
| C3: adds a no-unit code | 0 | 0 | 1 |
| X: a criterion the simulated user's answer never states (a task-kit gap) | 1 | 1 | 1 |

Adaptive's four runs are:
- `md_readm_cad_30d`: T.
- `md_readm_ckd_30d`: T.
- `meds_dev_hyponatremia`: C2, C3, M and D.
- `meds_dev_mortality_in_icu`: E and X.

With perfect code sets, none of the four would be right. With the reference author's conventions known, three
would.

### 3.3 Conventions are a property of the reference author, not right or wrong

Two dev references written with our convention (`hf_readmission_30d` and `readmission_30d_plain`: the stay is
anchored on its admission) were rewritten in the MEDS-DEV style (jobs 1980342 and 1980343).
- Both rewrites still equal their references on the demo.
- Neither equals its reference on the full data: 63 and 1,078 rows differ.
- So neither anchoring is "the right one". They disagree only on rare structures, such as overlapping or nested
  stays, which the 100 demo patients lack.
- Switching every system to the discharge anchoring would turn 6 dev runs right and 5 wrong. For adaptive the net
  change is 0.

The held-out authors followed `docs/task_authoring.md`, whose worked example anchors on the admission (lines
284-318) as our `aces_guide.md:67` does. So the anchoring conflict seen on dev is probably not a held-out cause,
and switching would more likely hurt there.

### 3.4 The question channel cannot carry these conventions

- **No free slot.** Adaptive used all 4 questions in each of its 4 dev full-data-only runs, and in 3 of its 5
  held-out ones. A mechanism that asks only with spare slots would rarely fire. One that takes slots from current
  questions would put must-ask recall (87%) at risk.
- **Plain-language answers.** The simulated user replies with the hidden spec's `note`, one plain sentence without
  ACES terms (`task_authoring.md`, "hidden_spec.yaml"). The encoding details (units, what a window is anchored
  to, which death record counts) are in `value`, which the user never says. So even an asked question usually
  cannot recover the convention.

### 3.5 Fixed against adaptive: mostly noise

- Full-data-only failures, fixed against adaptive, reverse between the sets: 7 against 4 on dev, 2 against 5 on
  the held-out set.
- Part of this is random encoding variation. On dev, fixed listed the demo's ICU units in 3 of its 4 ICU code
  sets; adaptive wrote a prefix in 4 of 4, with the same specialist, answer and lookup.
- Adaptive always consults every concept's owner (`workflow.py:954`). A routing floor would add nothing.
- One difference is not noise: the spec-ambiguity route of adaptive's repair loop (§3.7).

### 3.6 Held-out reachability: what any system reaches

Aggregates only, from `heldout-single-aligned-full`, run 0: the three systems' rev3 rows, replayed exactly, plus
single-aligned.

- Adaptive is wrong on 7 tasks: 5 only on the full data, 2 already on the demo or hidden patients.
- Of the 5, fixed is right on 2. On the other 3 no system is right on the full data, though at least one is right
  on demo + hidden.
- Of the 2, no system is right.
- Fixed is right on every task adaptive is right on, and on 2 more. Single's 8 are also inside fixed's 10.
  Single-aligned adds no task.
- Fixed's 2 full-data-only failures are both among adaptive's 5.
- Routing is not the cause (`results/eval/heldout-rev3-full/adaptivity.md`). Adaptive called every relevant
  specialist in 15 of 15 runs. From the specialists it skipped, fixed got a spec field in 0 of 15 pairs, a question
  in 1 and a must-ask answer in 1.

### 3.7 The audit loop: where adaptive loses a correct run

Aggregates and process records only: verdict class, route, and whether the user was asked. No task, key or patient
is named.

Held-out, rev3, run 0:

| | fixed | adaptive |
|---|---|---|
| Correct before the audit | 10 | 9 |
| Correct after | 10 | 8 |
| Runs with a repair round | 2 (3 rounds each, to the cap) | 4 (1 round each) |
| Of those, right before and wrong after on the full data | 0 | 1 |
| Of those, wrong before and right after on demo + hidden | 0 | 1 |

Adaptive's four runs, by where the review sent the failing patients:
- **Auditor (expectation corrected), 2 runs.** The config is not touched. No change.
- **Implementer (config bug), 1 run, 3 patients.** Wrong before and right after on demo + hidden; still wrong on
  the full data.
- **Planner (spec ambiguity), 1 run, 1 patient.** The planner did not ask, although the run had used 0 of its 4
  questions. The spec changed and the config was written again. The config still passes demo + hidden and is now
  wrong on the full data. This is the regressed run. Single and fixed are right on its task.

Fixed's two runs kept a correct config through three rounds each. Its specialists' reviews raised 3 issues in all.

All saved adaptive runs (174 distinct runs: 99 dev and 75 held-out, every version of the system):
- An owner was consulted after the audit in 3 runs. It asked the user in none of them.
- Held-out, 2 runs, both with free question slots: right before and after on demo + hidden; right before and wrong
  after on the full data.
- Dev, 1 run, no free slot: wrong before and after.
- For comparison, in the 75 full-scored held-out runs the config-bug route ran in 3 runs (2 turned right on demo +
  hidden, none was harmed) and the auditor-only route in 10 (no change).
- `dev-r3c` has no repair round in fixed or adaptive, so the dev set cannot test this route.

Why the route harms (`agents/workflow.py:1024-1052`):
- After a spec-ambiguity verdict the owner proposes again, and its proposal is applied with or without a question.
- The implementer is then always called, with "the spec was revised after the audit".
- The failing patient keeps the auditor's expected rows. So the loop can end with a pass only when the config moves
  to the auditor's reading. A verdict that says "the spec does not decide" is settled in the auditor's favour, with
  no new information.

## 4. What the evidence says about the cause

The remaining full-data errors are an **information** problem, not a reasoning problem, with one exception: the
run that adaptive's repair loop turned wrong (§3.7).
- The reference encodes choices about rare structures: nested stays, deaths without a discharge, same-minute
  events, units.
- The system can learn those choices only from the request and the plain answers, which do not carry them.
- Every rule that picks one convention is a bet on the reference author's style.
- The dev references (MEDS-DEV) and the held-out references (our kit) are written in different styles, so dev
  cannot validate such a bet for the held-out set.

## 5. Options considered

| Option | Addresses | Evidence | Verdict |
|---|---|---|---|
| Code sets beyond the demo (intensional sets; audit patients with unit or sibling-code variants) | C1-C3 | fixes 0 of adaptive's 4 dev failures; ICD families already forced by the r2 lint | reject |
| Routing floor (always call the code-set owner) | owner skipped | owners are always called | reject |
| Structural audit wave with questions (my first proposal) | T, E, M, D | no free slot in 4 of 4 dev and 3 of 5 held-out failing runs; answers rarely carry structure; if the auditor decided from its own reading, it would push conventions both ways | reject as primary |
| Switch a convention (discharge anchoring; audit-v2 rules A-C) | T, E | not agnostic; dev net 0 for adaptive; the held-out guide uses the current convention | reject |
| Self-consistency (sample k configs, vote) | random variation | plausible, but about +30-50% tokens and a small effect | not under this quota |
| Consistency with the system's own conventions (the earlier Plan B) | random slips (C1, D) | no flip expected on dev; each rule picks an encoding, a bet on the reference author's style | reject |
| After the audit, the spec changes only on a user's answer (§6) | the repair loop's silent spec change | fired 3 times in 174 runs, never asked, never helped, twice broke a correct config (§3.7) | **accept** |

## 6. The change: after the audit, the spec changes only on a user's answer

**Rule.** A failing audit patient that the review classifies as a spec ambiguity changes the spec, and so the
config, only when the user answers a question about it in that round. Otherwise the config stands, the spec is put
back as it was before the consultation, and that patient no longer counts against the config.

The rule is task-agnostic: it names no task, concept, code or convention. It follows from two design rules. The
user decides what the spec leaves open. Code, not an LLM, decides whether the config changes.

**Behaviour** (`run_adaptive`, the `ambiguous` branch):
1. As now: the owner is consulted with the auditor's explanation and may ask the user; `ask_round`, `confirm_all`
   and `node_resolve` run. The prompts are unchanged, so these calls replay from the cache.
2. New, in code: was a spec field set from a user's answer (`FieldSource.USER`) in this round? A "no preference"
   reply does not count.
   - Yes: as now. The spec keeps the change, and the implementer writes the config for the current spec.
   - No: restore the spec (its fields and `state.meta`) from a snapshot taken before the consultation; do not call
     the implementer for these patients; replace each such patient's expected rows with the config's rows, once per
     patient; add a trace event `ambiguity_open` (round, owner, patient index). The existing `review` trace record
     stays as it is, so the analysis tools read old and new traces alike.
3. Config bugs in the same round still go to the implementer, with the config-bug text only.
4. Fixed and single are untouched.

**Tests** (`tests/test_workflow.py`, beside `test_adaptive_sends_a_spec_ambiguity_back_to_the_owner`):
- The owner does not ask: the final config is the first config, the spec is unchanged, the implementer is not
  called again, the audit passes, and the trace holds `ambiguity_open`.
- The owner asks and the user answers: today's behaviour.
- The owner asks and the user has no preference: as "does not ask".
- No question slot is left: as "does not ask".
- An ambiguity and a config bug in one round: the implementer gets the config bug only.

**Check** (no new LLM spend expected beyond a few calls):
1. `pytest -q`.
2. Dev replay (the `dev-r3c` config under a new name): every row equals `dev-r3c`, which has no repair round.
3. Held-out replay (`rev3.yaml` under the name `heldout-rev4`): single and fixed rows equal rev3; adaptive equals
   rev3 in 14 of 15 runs; the other run ends with its first config.
4. Full-data scoring of `heldout-rev4` on C2B2, then `confirm --interim`, `describe`, `errors` and `adaptivity`.
5. Expected: adaptive 9 of 15 on the full data and 13 on demo + hidden; no regressed run; questions and must-ask
   answers unchanged; slightly fewer tokens in the one run.

**Stop rule.** If any dev row changes, or any held-out row other than that one run's, stop and find the reason
before scoring.

**Records.** PROGRESS Decisions and analysis plan §16: the date, the reason, and what had been seen (held-out
aggregates and process records: verdicts before and after the audit, verdict class, route, asked or not). The
result is labelled as a revision made after seeing held-out results. It recovers a known run and does not show
that the rule generalizes.

**When and cost.** Moved forward to Dec 6 at Howie's request, on a branch: main, the demo
and the slides stay unchanged until after the talk. The replays made no new model call. One C2B2 scoring
round.

**Implementation (Dec 6, branch `adaptive-rev4`, commit `792ea1d`).** `run_adaptive` and four helpers in
`agents/workflow.py`: `spec_snapshot`, `restore_spec`, `answered_since`, `rows_as_expected`. Calls made while
implementing it:
- Code decides right after the question round, before `confirm_all` and `node_resolve`. Without an answer their
  work would be put back anyway, so the two are skipped.
- Restored with the spec: the `state.meta` keys that follow from it (`resolved_codes`, `resolved_left_out`,
  `resolve_tried`, `no_preference_kept`). Question counters and records of what was asked stay: a question asked
  in the round still counts against the cap.
- A patient left open is dropped from that round's config bugs: the spec does not decide it.
- No once-per-patient limit. A patient left open whose rows later change, because the config changed for other
  patients, can be left open again with the new rows. The repair cap bounds the loop.
- A patient whose produced rows repeat a prediction time is not left open, because expected rows may not repeat
  one. It is recorded as `not_opened`.
- When an answer arrives in the round, the owners' other changes in that round stand too, as before r4. This was
  never observed.
- Trace: a new event `ambiguity_open` (round, owners, questions asked, patients, keys, `not_opened`). The `review`
  record is unchanged, so the analysis tools read old and new traces alike.
- Tests in `tests/test_workflow.py`. The earlier spec-ambiguity test now expects r4's behaviour: audit pass in round
  1 instead of the repair cap. Added: an answer revises the spec and the config; a no-preference reply, and no
  question left, each leave the ambiguity open; a config bug beside an open ambiguity reaches the implementer
  alone; and a unit test of the helpers.

**Left for the report's future work.** Code could ask the user itself when a slot is free. The failing patient
already is what `ask_user` needs: a concrete patient whose label differs between the two readings.

**Rejected: the earlier Plan B.** It had two checks: rewrite a list of every demo code of a family as the family's
prefix, and send a death predicate built on the DIED discharge back to the implementer once. Each picks an encoding
without evidence from either task set, which is a bet on the reference author's style.

## 7. For the report, whatever you decide

- **The ceiling and the audit loop** (§3.6, §3.7). Fixed's correct set contains the other systems'. On the full
  data the audit loop repaired no run and broke one, through the route §6 closes. The tables for the final folder
  are in `results/eval/heldout-rev3-full/adaptivity.md`.
- **The diagnosis as a finding.** On full data, correctness turns on conventions for rare record structures that
  the request and the answers never state. Shown by the single-difference reference copies and by the two
  anchorings failing on each other's references.
- **The error table, read with it.** Single's errors are missed questions, visible on the demo. Adaptive's are
  mostly conventions visible only on the full data.
- **Two dev task-kit gaps** found on the way: X, and the `md_icu_transfer_24h` hidden spec listing the demo's
  units.
- **Optional:** a script you run yourself that prints only the number of held-out full-data-only configs anchored
  on the admission. It would size T on the held-out set without anyone reading a held-out config.

## 8. Result (Dec 6, post hoc)

Branch `adaptive-rev4`, commit `792ea1d`.

**Replays.** Every call replayed from the response cache; no new model call.
- `dev-r4` equals `dev-r3c` in 45 of 45 cells: status, verdicts, tokens, final and first audited configs, repair
  rounds, and how the run stopped. The dev set has no repair round in fixed or adaptive, so the rule never fires.
- `heldout-rev4` equals `heldout-rev3` in 44 of 45 cells.
- The other cell is the run of §3.7. It keeps its first audited config and still passes demo + hidden. It makes
  13 calls instead of 14 and uses 206,119 tokens instead of 219,809.

**Full MIMIC-IV** (`heldout-rev4-full`; C2B2 jobs 1980354 and 1980355; cluster scoring code `3556accf57`):

| | single | fixed | adaptive rev3 | adaptive r4 |
|---|---|---|---|---|
| Correct of 15 (Wilson 95%) | 8 (30-75%) | 10 (42-85%) | 8 (30-75%) | 9 (36-80%) |
| Right before the audit, wrong after | 0 | 0 | 1 | 0 |
| Wrong only on the full data | 0 | 2 | 5 | 4 |
| Correct under S1 (same-minute rows left out) | 8 | 10 | 9 | 9 |

- Paired with r4: adaptive against single 1-0, adaptive against fixed 0-1. With one run per task neither split is
  significant.
- Must-ask answers received (87%), questions (3.0 a run) and median tokens (156k) are unchanged. So are confirm's
  verdicts: P and H1 not testable, H2 and H3 not rejected.

**Read it with S1.** The run r4 recovers differed from its reference only in same-minute rows, which S1 leaves out:
under S1 adaptive is 9 of 15 in rev3 and r4 alike.
- So the planner's unasked spec change in rev3 broke only same-minute rows.
- On the primary measure, r4 removes the one run the audit loop made wrong. It adds nothing that S1 did not already
  count.

**What it does and does not show.** r4 removes a failure mode: a spec change with no new information. It has fired
3 times in 174 runs. On the held-out set it recovers the one known run and changes nothing else.
- It is a revision made after seeing held-out results, so it has no held-out result of its own.
- Whether it helps on fresh tasks is not shown.
- The ceiling of §3.6 still holds: every task adaptive gets right, fixed gets right too.

## Appendix A: rules fixed before the diagnosis (Dec 6, written before its results arrived)

- If code coverage (H-a) accounts for at least half of the fixed and adaptive full-data-only failures on dev: a
  code-set generalization stage.
- If rare structures (H-b) dominate: structural audit patients, plus questions where the spec does not decide.
- **If conventions the request, spec and hidden patients leave open (H-c) dominate: no audit change can help. Say
  so, consider only the question channel, or stop. "Not worth optimizing" is an acceptable outcome.**
- If triage skipped owners (H-d): a routing floor.
- Dev success criteria for any change: full-data correctness at least +2; no task lost on demo + hidden; median
  tokens at most +30%.

On dev, H-a fixes 0 of adaptive's 4 runs and H-d none. The remaining causes are conventions (T, E, M, D) or kit
gaps (X), and the question channel is blocked (§3.4).
