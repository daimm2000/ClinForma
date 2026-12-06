# Optimizing the adaptive system: diagnosis and recommendation (Dec 6, 2026)

Status: a proposal for Howie's review. Nothing is implemented; the code, the demo and the slides are unchanged.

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

## 2. Recommendation

**Do not build a new mechanism now.** Four reasons:
- On the held-out set, adaptive is right on the demo and hidden patients in 13 of 15 tasks but in only 8 on full
  MIMIC-IV.
- The dev diagnosis (§3.2) shows that this kind of gap comes mostly from *conventions on rare record structures*.
  These are choices the reference author made in the hidden spec's `value`; neither the request nor the user's
  answers carry them.
- The question budget is already used up in the runs that fail (§3.4). And no task-agnostic mechanism we
  examined would have turned any of adaptive's four dev failures of this kind right (§5).
- The realistic held-out gain is 0 to +1 task. With one run per task, that cannot be told apart from noise.

This is the outcome that the rules written before the diagnosis prescribe when conventions dominate (Appendix A):
"say so, consider only the question channel, or stop". The question channel is blocked (§3.4).

If you still want one try, Plan B (§6) is the only candidate with a positive expected effect at low cost and low
risk. It makes adaptive follow conventions its own prompts already state. Whatever you decide, the diagnosis
belongs in the report (§7).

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

### 3.5 Fixed against adaptive: noise, not a weakness of adaptive

- Full-data-only failures, fixed against adaptive, reverse between the sets: 7 against 4 on dev, 2 against 5 on
  the held-out set.
- Part of this is random encoding variation. On dev, fixed listed the demo's ICU units in 3 of its 4 ICU code
  sets; adaptive wrote a prefix in 4 of 4, with the same specialist, answer and lookup.
- Adaptive always consults every concept's owner (`workflow.py:954`). A routing floor would add nothing.

## 4. What the evidence says about the cause

The remaining full-data errors are an **information** problem, not a reasoning problem.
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
| Consistency with the system's own conventions (Plan B) | random slips (C1, D) | the conventions are already in our prompts; slips seen on dev | optional |

## 6. Plan B: only if you want one try

**Idea.** Adaptive already documents its conventions; make it follow them every time. The same decision should
always get the same encoding. This has value beyond the benchmark (reproducible configs), and it adds no new
knowledge. Two code-level checks, in an adaptive arm only, run after the implementer and before the audit:

- **B1, a family list becomes its prefix.** A predicate listing at least two exact codes that together are *every*
  demo code under one prefix is rewritten as that prefix's regex.
  - Basis: `data_guide.md` asks for the definition's level, not lists of demo codes.
  - It is equal on the demo by construction, and code checks that the demo rows stay identical.
  - A list that is a strict subset of the family is kept: it was chosen on purpose.
- **B2, death is the death record.** A predicate that uses `HOSPITAL_DISCHARGE//DIED` as death, when neither the
  request nor an answer names the discharge disposition, goes back to the implementer once with the convention
  (`team_conventions.md:8-9`).
  - The existing L3 check stops once `outcome.event` holds an answer; B2 covers every death predicate.
  - The repair is accepted only if every audit patient still passes.

**Arm and cost.** The arm runs under the `adaptive` cache scope with an in-process swap, as audit-v2 did. Runs
where B1 and B2 change nothing replay entirely from the cache. Implementation is about 200 lines plus tests.

**Check.**
1. Dev, run 0: expect no flips for adaptive. Its dev failures each have another cause. Expect fewer differing
   full-data rows where B1 or B2 fire, and no change on demo + hidden.
2. Held-out once: paired against adaptive rev3 (sign test), labelled post hoc. Expected 0 to +1.

**Stop rule.** If dev shows any loss on demo + hidden, no held-out run.

## 7. For the report, whatever you decide

- **The diagnosis as a finding.** On full data, correctness turns on conventions for rare record structures that
  the request and the answers never state. Shown by the single-difference reference copies and by the two
  anchorings failing on each other's references.
- **The error table, read with it.** Single's errors are missed questions, visible on the demo. Adaptive's are
  mostly conventions visible only on the full data.
- **Two dev task-kit gaps** found on the way: X, and the `md_icu_transfer_24h` hidden spec listing the demo's
  units.
- **Optional:** a script you run yourself that prints only the number of held-out full-data-only configs anchored
  on the admission. It would size T on the held-out set without anyone reading a held-out config.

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
