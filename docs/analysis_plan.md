# Analysis plan for the held-out evaluation

This plan fixes what the held-out evaluation tests, how it tests it, and how the results are worded. It was
written on Dec 3-4, 2026, before any system ran on a held-out task. It was committed on the branch
`analysis-plan` before the tag `heldout-freeze`, and its sha256 was recorded in `docs/PROGRESS.md` on the
main branch at the same time. The text is merged into the main branch only once the task-authoring
workspace can no longer read it. Later changes are listed in §16 with their date and reason.

**What the author of this plan had seen.**
- *The systems.* The three systems were frozen (tag `system-freeze`, Dec 3) before the held-out tasks were
  written.
- *The development results.* They were known. On the last development batch (dev-m8f) the single agent,
  the fixed workflow and the adaptive graph were correct on 4, 6 and 6 of 8 runs, with key-matched recall
  .56, .92 and .92. The primary claim P (§4) is therefore a contrast that the development runs favour, and
  H2 is expected to hold.
- *The held-out set.* On Dec 3 Howie pasted the authoring session's status summary into the development
  session, which wrote this plan. It showed the number of tasks (15) and their ids, which five are fully
  specified, the number of must-ask decisions (25, of which 12 have a non-default answer), the demo row and
  positive counts of five tasks, what the mutation waivers are about, and that one task samples only the
  first ICU stay. It showed no request text, no `hidden_spec.yaml`, no list of must-ask keys, no reference
  config and no hidden patient. The thresholds of the small-reference group in §11 were chosen after seeing
  those five counts.

The plan is therefore written before any held-out run, but not blind to the development results or to the
size and shape of the task set.

## 1. What is estimated

**Unit.** The task. A system's value on a task is the mean of an outcome over that task's runs. Runs of one
system on one task are repeats, not independent observations: on the development tasks two such runs agreed
on correctness 43 times in 45.

**Estimand.** For each system: the expected share of correct runs on a task, averaged over the tasks that
this authoring procedure produces (five task types, three variants each, written against the public
MIMIC-IV demo vocabulary by one authoring model that follows `docs/task_authoring.md`, reviewed before the
freeze by three independent reviewer agents of that model in fresh contexts and by hand; §16, Dec 7). The held-out tasks are treated as a sample of such tasks.

**Scope.** Every result is conditional on one model (`claude-sonnet-5-5`, effort low), one rule-based
simulated user, the shared caps (600,000 tokens, 4 questions, 3 repair rounds) and this data. Nothing is
claimed about other models, real users or other task types.

**What the tests assume.** Each test in §5 is exact under the null hypothesis that the two compared
systems have the same outcome distribution on every task of the set. For H1 the null hypothesis is that on
every task a fixed or adaptive run is as likely to leave the runs-but-wrong status during the audit as to
enter it. The tests condition on the task set, so they need no assumption about how the tasks were
sampled. The intervals in §6 are about the average over tasks and do treat the tasks as a sample; tasks of
one type share a template, so those intervals are approximate (§6).

## 2. Design

- **Systems.** Single agent with self-repair, fixed workflow, adaptive graph, as tagged `system-freeze`.
  The batch refuses to start if any system file differs from that tag.
- **Tasks.** The folders under `eval/tasks/heldout/` at the tag `heldout-freeze`, verified against
  `MANIFEST.sha256` before every batch. A task is *underspecified* when its `must_ask.yaml` is not empty
  and *fully specified* otherwise. The frozen folders are never edited after the batch has started, and no
  task is ever removed from an analysis (§13).
- **Runs.** Three run indices (0, 1, 2) for every system and task. A *cell* is one system, task and run
  index. Run 0 is made on Dec 5 or Dec 6, after the tag `eval-freeze`. Runs 1 and 2 are made by resuming
  the same batch with
  `python experiments/evaluate.py --config experiments/config.yaml --name heldout --task-set heldout --runs 3`,
  started no later than Dec 8, 12:00, whatever run 0 showed.
- **Order.** Jobs go run index by run index and task by task, with the three systems interleaved, so that
  drift in the model service or the CLI affects the systems alike.
- **Simulated user.** Deterministic. It answers a question with the note of the hidden-spec key that the
  question's key matches, and "No preference; use the usual definition." when no key matches. The task
  author writes a must-ask decision's sentence under every key the question could be filed under
  (`docs/task_authoring.md` §2), so a question under any of these keys receives it.
- **Evaluation code.** Tagged `eval-freeze` before the batch. The tag records the code that scores the
  batch first; it is not a lock (§16, Dec 4). A later change is recorded in §16 with its date, its reason
  and the results that had been seen. Scores then change by rescoring saved runs with
  `python -m clinforma.eval.rescore`, without rerunning a system, and the report gives the numbers before
  and after any change that moves a reported result.
- **Analysis code.** The tests, intervals, Holm step, sensitivity analyses and group tables of §5 to §11
  are code in `src/clinforma/eval/`, committed with unit tests before `eval-freeze`; a later change follows the
  rule above. The numbers in the talk and in the report come from this code only. Each per-task value is held as
  an exact fraction. The unit tests include the vectors of §5 and §6.

**Two data locks.**
- *Talk data*: run 0 as settled (§9) at Dec 7, 09:00. A task counts when all three of its run-0 cells are
  settled. If fewer than 15 tasks count, the talk gives the number and the reason.
- *Confirmatory data*: locked at the first moment when every cell with a run index below 3 is settled and
  the reference check of §13 is closed (Howie's answers are recorded, or no task needs the check, or Dec 9,
  23:59 has passed), and on Dec 12, 23:59 at the latest. The attempt log records the time of the lock.
  The extension is resumed with the same command after every
  stop until every cell is settled. Its start and every stop and resume are in the batch's attempt log
  with the time and the failure class, and the log is committed. Between the two locks the batch prints
  only how many cells are settled; no table or figure that includes run index 1 or 2 is built, and their
  score rows are not read. The work on run 0 that §13 schedules for Dec 7-9 reads run 0 only. The tables
  are built once, after the lock.
- *R.* The confirmatory data hold run indices 0 to R-1, where R is the largest of 3, 2, 1 such that every
  cell with a run index below R is settled at the lock. Cells with a run index of R or more are not used,
  and nothing is run or rerun after the lock. If R is below 3, the report gives the dates and the classes
  of the stops from the attempt log, and shows the run-0 results beside the confirmatory ones.

## 3. Outcomes

All are computed by the evaluation code as of `eval-freeze`, against the frozen task folders.

**The data a run is scored on.** The systems work on the public MIMIC-IV demo (100 patients); credentialed
data never reaches a model. A run is scored on full MIMIC-IV 3.1 in MEDS, built with the ETL version of the
demo (`MIMIC_IV_MEDS` 0.5.0). A script on the cluster runs the reference and the run's config on every
shard and writes aggregates only (`eval/fullscore.py`): per config whether its rows equal the reference's,
the numbers of rows, of rows only one side has and of rows whose label differs, and two overlap indices.
Every count from 1 to 9 leaves the cluster as "1-9". Equality is decided on the whole data set. The result
on the demo data is a development preview. It is never reported as a result; one table sets it beside the
full-data result (§11). If the full-data scoring of run 0 is not finished at the first lock (§2), the talk
reports no correctness result.

| Outcome | Definition |
|---|---|
| Correct | The final config gives the reference's rows on the full data and the expected rows on every hidden patient (rows are compared as multisets of patient, prediction time and label). |
| Failed | The run has no final config, its final config does not run on the full data or on the hidden patients, or it ended in a system failure (§9). A failed run is not correct. |
| Runs but wrong | The final config runs and is not correct. |
| Must-ask answers received (key-matched recall) | Per run on an underspecified task: the share of must-ask decisions whose sentence the run received, under any key that carries the sentence. Received is read from the logged answers: the answer text contains the decision's sentence. |
| Decisions asked about (patient-grounded recall) | Per run on an underspecified task: the share of must-ask decisions *covered* by a question. A question covers a decision when the question's own example patient gets different rows from `reference.yaml` and from that decision's `alternatives/<key>.yaml`. It ignores the key the question was filed under. A question whose example patient cannot be built or run covers nothing. |
| Tokens | Per run: the main model's input tokens (new, cache-write and cache-read) plus output tokens, summed over the run's calls. A reply that the run's response cache returns for a request the same run had already made is not counted. Replies that a rerun takes from an earlier attempt of the same cell are counted at their recorded usage. Analysed on the log scale. |
| Before and after the audit | For a fixed or adaptive run: the status (correct, runs but wrong, failed) of the first config that was submitted to the audit, and of the final config. A run that was never audited has the same status before and after. An audited run whose first audited config was not saved counts as failed before the audit. |

**Key-matched recall.** No development hidden spec carries a decision's sentence under a second key, so the
any-key rule is first used on the held-out tasks. Its value depends on the keys and aliases that the task
author wrote; recall under the must-ask key alone is reported beside it (§11). A run that received no
must-ask answer has recall 0, whether or not it asked a question.

**Patient-grounded recall** was checked on the development runs before this plan was committed. All 316
logged questions could be executed. Of the 219 questions whose key matched a must-ask decision, the example
patient covered that decision in 192. It covered none of the 18 questions that were filed under the ICU gap
decision but asked only about stays ending before the prediction time, which is the intended behaviour: the
decision is about the 24 hours after it. None of the 12 questions under an unmatched key covered a must-ask
decision. The measure errs in both directions.
- *Credits it should not give.* Of its 213 credits, 17 went to a decision that the question's key does not
  name (for example a question about repeated admissions whose example patient also lacks a sodium
  measurement). These changed the recall of 6 of 90 scored development runs (single 2, fixed 3,
  adaptive 1).
- *Credits it misses* (counted during the review of this plan). Of 206 questions that by their text are
  about a must-ask decision, 10 were not credited with it (single 5 of 54, fixed 3 of 70, adaptive 2 of
  82): five had an example patient outside the cohort for an unrelated reason, all from the single agent,
  and five had a patient whose decisive row another hidden answer removes.
- *Unscorable questions.* A question is unscorable when its example patient gets no row from
  `reference.yaml` and from every file in `alternatives/` (single 25 of 92, fixed 9 of 104, adaptive 12 of
  120 development questions).
- *One other answer.* Coverage is relative to the one other answer that the task author wrote for each
  decision. A question about another variant of the same decision (another code, threshold or gap length)
  is not covered. The development alternatives were written after the development questions, so the
  figures above do not show how often this happens on held-out tasks.

It is therefore used as a check on the direction of H2 (§5) and in the sensitivity analyses (§8), and not
as the tested measure. `check_task` requires a running `alternatives/<key>.yaml` for every must-ask key, so
every decision has one at the freeze. Should a file not run in the evaluation, its decision is left out of
patient-grounded recall and of S2 for every system, and is listed.

**Tokens.** On the development runs the replies that are not counted are the repeated specialist and
implementer calls of the fixed workflow's later repair rounds. The 600,000-token cap counts every reply,
so a run can stop at the cap below 600,000 on this measure. A run with no reply has no token value and is
left out of its task's mean. Runs that ended in a system failure are left out of the token means. The
numbers of such runs and of runs stopped at the cap are given per system beside the token ratio. A task on
which one of the two systems has no token value is left out of the token comparison and is listed.

**Analysis sets.** All tasks for P, H1 and H3; the underspecified tasks for H2.

## 4. Hypotheses

The talk and the report use the same four claims.

| | Claim | Tasks | Value per task |
|---|---|---|---|
| P (primary) | The adaptive graph is correct more often than the single agent. This is the comparison with the baseline on the primary metric. It does not isolate selection. Adaptive versus fixed (H3) compares the whole adaptive design (triage's selection, first proposals in parallel, audit failures routed by cause) with consulting every specialist. | all | share of correct runs, adaptive minus single |
| H1 | The independent auditor lowers the runs-but-wrong rate. | all | over the task's fixed and adaptive runs: share that run but are wrong before the audit minus the share after it |
| H2 | Both multi-agent systems have higher key-matched recall than the single agent. | underspecified | mean recall, fixed minus single; and adaptive minus single |
| H3 | The adaptive graph uses fewer tokens than the fixed workflow and is not worse in correctness by 20 points or more. | all | mean log tokens, adaptive minus fixed |

P, H1, H2 and H3 form one confirmatory family. Fixed versus single on correctness, and every other
comparison, is secondary: it is reported with its estimate and interval, and no claim rests on its p-value.

Three points are stated here because the development runs suggest them, and they do not depend on the
held-out results.
- **P is unlikely to be decided.** With 15 tasks only very large gaps can be shown (§7).
- **H3's token saving is expected by design.** The adaptive graph called 0 or 1 specialists per development
  task and the fixed workflow all 5; on the measure of §3, 96-100% of the development token gap is those
  calls. The test is still run, and the report splits tokens into specialist calls and the rest (§11).
- **H1 is probably not testable.** The development runs show one repair in about 74 multi-agent runs. The
  rule in §5 then reports H1 descriptively.

## 5. Tests and decisions

**Test.** For every member: an exact two-sided sign-flip permutation test over tasks on the per-task
values of §4, at alpha = .05. Tasks whose value is zero drop out. The statistic is the sum of the k
non-zero values, and the p-value is the share of the 2^k sign patterns whose absolute sum is at least the
observed one, compared exactly (for log tokens with a tolerance of 1e-9). With one run and a yes/no outcome
this is the exact sign test (the exact McNemar test). For H2 the p-value is the larger of the two
comparisons' p-values (an intersection-union test). Unit-test vectors: the values (1, 1, 1, 1, 1, 1, -1/3)
give p = 4/128; seven values of 1/3 and two of -1 give p = 1; an 8-1 split with one run gives p = 20/512.

**Testable members.** A member whose smallest attainable p-value is above .05 cannot be rejected and is
removed from the family before any p-value is read. With k non-zero values the smallest attainable p-value
is 2/2^k, so a member needs k of at least 6 (for H2: in both comparisons). A removed member is reported as
"not testable with this design", with its counts. The rule uses only how many values are non-zero, not
their signs, and each test is exact given its own number. This alone does not prove that the family-wise
error rate is kept, because one member's number can be related to another member's signs (for example when
wrong runs cost more tokens). In a simulation of the whole procedure (54 settings with 1 and 3 runs,
100,000 repeats each) the family-wise error rate was at most 4.5%.

**Multiplicity.** Holm's step-down procedure over the testable members, family-wise error rate .05. A test
rejected in the unclaimed direction counts as a rejection in the Holm order. Unit-test vector: three
testable members with p = .0001, .03 and .04 reject only the first.

**Direction and extra conditions.** A member is *supported* when its test is rejected after Holm, its
estimate has the claimed direction, and:
- **H1**: the number of failed final configs is not higher than the number of failed configs before the
  audit. The net fall in runs-but-wrong is then matched by a rise in correct configs. If the test is
  rejected and this condition fails, the report says: "fewer configs that run but are wrong after the
  audit, because configs stopped running, not because they were repaired".
- **H2**: both differences are also above zero on patient-grounded recall, on the same tasks and runs,
  when unscorable questions are counted against the claim: for the single agent an unscorable question
  covers the must-ask decisions that its key carries; for the fixed workflow and the adaptive graph it
  covers nothing. The number of unscorable questions is reported per system. If the test is rejected and
  this condition fails, the report says: "more must-ask answers received (key-matched); not confirmed when
  questions are matched by their example patient".
- **H3**: non-inferiority in correctness is shown (below). If only the token test is rejected, the report
  says: "fewer tokens; its correctness relative to the fixed workflow is not established", with the
  list-price ratio beside the token ratio.

**The non-inferiority check of H3.** It is shown when the lower limit of the 95% interval for adaptive
minus fixed (§6), unrounded, is above -20 points, or when the two systems have the same share of correct
runs on every task. If tasks are dropped (§9) the code computes the interval for the tasks that remain.
- With 15 tasks and one run, call b the tasks that only the adaptive graph gets right and c those that
  only the fixed workflow does. The check is passed exactly when no task differs, or when b is at least 2c
  (and at least 1), except for b = 2 and c = 1 when the number of tasks that both get right is 1 or 11. A
  split of 1-1 fails.
- The check is a further condition on H3, outside the Holm family. Its nominal level is one-sided 2.5%.
  Its exact worst-case level with one run is 3.5% with 15 tasks and 4.4% with 14: the chance that it is
  passed when the adaptive graph is truly 20 points worse. With two or three runs it was passed at a true
  20-point deficit in at most 3.6% of repeats in every simulated setting; over 1,000 random task
  populations the largest value was 3.4% with three runs and 5.3% with two.
- The family-wise error rate of .05 covers the four tests. For the four claims as worded, the chance of at
  least one false supported claim is at most 5% plus the level of this check, about 8.5%.

**What one run can show.** The split of the tasks on which two systems differ that is needed for a
two-sided p at or below the level. The table is for yes/no values with one run (P and the other
correctness comparisons); it does not apply to H1, H2 or H3.

| Tasks that differ | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 | 15 |
|---|---|---|---|---|---|---|---|---|---|---|
| Split needed at .05 | 6-0 | 7-0 | 8-0 | 8-1 | 9-1 | 10-1 | 10-2 | 11-2 | 12-2 | 12-3 |
| Split needed at .025 | none | 7-0 | 8-0 | 9-0 | 9-1 | 10-1 | 11-1 | 11-2 | 12-2 | 13-2 |

Under Holm a member is read at .05 only when every other testable member has been rejected. While one
other testable member is not rejected the level is .025.

## 6. Estimates and intervals

Significance comes only from the tests in §5. Intervals describe precision.

- **Accuracy of one system.** The mean over tasks of the share of correct runs, with a Wilson 95% interval
  whose n is the number of tasks. It needs no estimate of how strongly runs of a task agree. When they
  always agree it is the Wilson interval for 15 yes/no tasks, whose exact coverage is 91-97% for accuracies
  of 30-95%; it is wider than needed when they do not. So it covers about as well as that interval, not 95%
  or better. In simulation (15 tasks, 3 runs, 20,000 repeats per setting) it covered the true value in
  91-99% of repeats; an interval on an effective number of runs covered it in 90-97%, a Wilson interval
  over the 45 runs in 70-94%, and a t interval over tasks in 54-97%. If tasks of one type share their
  outcome, its coverage falls to 75-92%.
- **Difference between two systems in correctness.** Two numbers are given. (a) The difference in mean
  correctness. This is the estimate: the test of §5, the direction in §5, the sign in §8 and the sentences
  of §14 use (a). (b) The difference in the share of tasks that a system gets right in most of its runs
  (more than half; with two kept runs, both). The 95% interval is centred on (a): it runs from (a) - w_lo
  to (a) + w_hi, where w_lo and w_hi are the distances from (b) to the lower and the upper limit of
  Newcombe's interval for paired proportions (method 10) on the table of majority outcomes. With one run
  this is Newcombe's interval. When (a) and (b) differ in sign the report says so in the same sentence.
  Unit-test vectors for method 10 with 15 tasks, as (both right, only the first, only the second, both
  wrong): (11, 0, 0, 4) gives -15.05 to +15.05 points, (6, 1, 1, 7) gives -20.24 to +20.24, and
  (8, 2, 1, 4) gives -17.70 to +29.83.
- **Recall.** The mean over underspecified tasks of the per-task mean. For each system: a Wilson 95%
  interval whose n is the number of underspecified tasks, as for accuracy (a t interval is too narrow near
  100%, where the development recall of the multi-agent systems lies). For each difference: a t interval
  on the per-task differences. When all per-task differences are equal, the report gives the common value
  and no interval.
- **Tokens.** The geometric-mean ratio adaptive to fixed, with a t interval on the per-task differences of
  mean log tokens. Medians and quartiles per system are also given.
- **Not used:** Wilson intervals or McNemar tests over runs, a bootstrap over tasks (it covered 53-95% on
  the same settings), mixed models.

## 7. What this design can detect

From simulation with 15 tasks. The ranges are over how strongly the task determines the outcome and over
whether the two systems fail on the same tasks.

| True accuracies (adaptive vs single) | Primary test rejects at .05, 1 run | 3 runs | At .025, 1 run | 3 runs |
|---|---|---|---|---|
| 75% vs 50% | 15-17% | 23-70% | 6-9% | 15-55% |
| 90% vs 40% | 71-85% | 81-100% | 58-69% | 70-100% |
| equal (rejects in either direction) | at most 2% | at most 4% | at most 1% | at most 2% |

| True accuracies (adaptive vs fixed) | Non-inferiority shown, 1 run | 3 runs |
|---|---|---|
| equal at 75% | 26-68% | 24-75% |
| equal at 90% | 66% | 55% |
| equal at 95% | 88% | 80% |
| the same result on every task | always | always |
| adaptive 20 points lower | at most 3.6% | at most 3.6% |

So a gap of 25 points in correctness will usually not be shown, and "not shown" must not be read as "equal".
A margin of 20 points is wide; it is the margin that gives this design a realistic chance of passing when
the two systems are in fact equal. Apart from the case in which no task differs, non-inferiority can be
shown only when the adaptive graph is ahead on at least twice as many differing tasks as the fixed
workflow.

## 8. Sensitivity analyses

Fixed now. They do not change whether a claim is supported.

- **S1. Without the same-minute artefact.** ACES merges events that share a timestamp. Two faithful
  configs that are built differently can then give different rows for a patient who has a hospital
  discharge and a hospital admission, or an ICU discharge and an ICU admission, at the same minute (the
  demo data have one such patient). S1 rescores every run on the full data with such a patient's rows
  whose prediction time lies between the admission of the stay that ends at that minute and the discharge
  of the stay that starts at it, removed from both the reference's rows and the config's rows. The
  patient's other rows stay. The scoring job finds the spans shard by shard and gives their number. Runs
  whose verdict changes are counted.
- **S2. Key matching, in both directions.** The simulated user answers by key. A question filed under a
  key the task author did not foresee gets "No preference" (an answer lost). A question filed under a
  must-ask key gets that key's whole sentence, also when the question did not test the decision (an answer
  won). A patient *shows* a must-ask decision K when `reference.yaml` and `alternatives/<K>.yaml` give it
  different rows.
  - *S2a* counts as correct every run that runs but is wrong and is possibly lost (a failed run has no
    rows to explain). The run has at least one lost
    decision: a must-ask decision that one of its questions covered (§3) and whose sentence it did not
    receive. And every hidden patient on which its rows differ from the expected rows, and every demo
    patient on which they differ from the reference's rows, shows a lost decision. On the full data only
    whole row sets can be compared, so there the run's rows must equal the reference's or those of
    `alternatives/<K>.yaml` for one lost decision K (the scoring job also runs every alternative). A run
    that lost two decisions at once is therefore not counted.
  - *S2b* counts as incorrect every correct run that possibly won. The run received the sentence of a
    must-ask decision with a non-default answer (`tasks.yaml`) only through questions that do not cover
    that decision.
  - S2a, S2b and both together are reported for every system, with the runs listed. None of them is a
    bound, because coverage is itself measured with error (§3).
- **S3. Corrected references.** Only if a reference is corrected after the freeze (§13): every table
  that depends on correctness, computed with the corrected references, beside the tables on the frozen
  ones. The recall measures and the S2 flags are taken over from the frozen references, because the
  corrected copy keeps the frozen `alternatives/` files.
- **S4. Unresolved cells.** Only if a cell stays unresolved after its reruns (§9): that task and run index
  are put back for all three systems, with the unresolved cell counted as incorrect and the other cells as
  scored. It covers correctness only. For recall and tokens the report gives the number of dropped cells
  per system and the tokens their last attempts had used.

**Robust.** A supported P is called *robust* when its difference (a) stays above zero under S1, S2a, S2b,
S2a with S2b, S3 and S4, as far as they were run. A difference of exactly zero is not robust. Otherwise the
report names the analysis that changes it; under S2b the sentence is: "more often correct with this
simulated user; not shown when answers that were not asked for are discounted". For H3 the word requires
the non-inferiority check to pass in each of these analyses. The word is not used for H1, H2 or the token
ratio, which these analyses do not change.

## 9. Runs that fail

Code classifies every attempt of a cell from the run's saved state, trace and log, never from its score.

| Class | What happened | Treatment |
|---|---|---|
| complete | the run ended normally | scored as it is |
| budget | the run stopped at the token cap | scored as it is |
| system failure | the model's replies failed validation on every retry (unless the rejected replies were the provider's limit messages); the process died on an exception that is not a provider, OS, connection or memory error; or a repeated failure (below) | incorrect; never rerun |
| infrastructure failure | the provider or the machine failed: retries exhausted, a usage or rate limit, the CLI missing or failing, a timeout, the network, the spend cap, an OS or memory error, a killed process, or no usable run folder | rerun |
| unscored | the run itself ended and the process died while scoring | scored from its saved state; never rerun |

**Reruns.** Only the class decides. A rerun uses the same run index with the response cache on, so it
continues the same sample. A cell gets at most two reruns; an attempt in which no model call returned a
reply does not count towards the two (a reply is one the provider sent during that attempt: a reply the
response cache replays, or a usage-limit message, is not one), and this holds for the first attempt too.
A cell that has had six attempts in all, counted or not, gets no further attempt and is unresolved: this
ends a loop in which one cell keeps failing without a reply while other cells get replies. A rerun is a *repeated failure* only if all of these hold: it and
the attempt before it are infrastructure failures that left a saved state; the last model call that
returned had the same role in both; the two error messages are equal once request ids and times are
removed; the message does not say that the provider was unavailable (limit, timeout, network, login,
billing, CLI); and another cell got a fresh model reply between the two attempts. The batch stops when two
attempts that end one after the other are both infrastructure failures. Before the same command resumes
it, `python scripts/preflight.py` must get a live reply. Nobody stops a single run by hand. `--force` is
refused on a held-out batch. No run is repeated because of its outcome.

**Scoring on the full data.** The scoring job records only the type of an error. A config that runs on
the demo data and stops on the full data with a memory, time-limit or file-system error is a failure of
the job, not of the run: the job is repeated once with four times the memory and time, and the run's
outcome is what the finished job gives. A config that stops again is counted as not running. Any other
error means that the config does not run, and the run is failed. If a reference does not run on the full
data the batch is not scored: this is a defect of the task (§13).

**Settled and unresolved cells.** A cell is *settled* when it has a scored attempt, when it ended in a
system failure, or when it is unresolved. A cell is *unresolved* when it is still an infrastructure
failure after two counted reruns, or when its rerun is outstanding at a lock. The task and run index of an
unresolved cell are dropped for all three systems, and S4 (§8) is reported. A task that keeps no run index
leaves every analysis, and the report gives the number of tasks left. Reruns and drops are reported per
system and class.

## 10. Provenance and cache

For every batch session, `config.resolved.yaml` records the commit and whether tracked files were modified,
the resolved model and effort, `claude --version` at the start and at the end, the cache directory, and the
digest of the task manifest. Automatic CLI updates are off from the start of run 0 to the lock of the confirmatory data. The formal batch, its
extension to three runs and the ablation share one new cache directory. The first attempt of every cell of
the formal batch and of its extension must show no reply cached by an earlier process; any that does is
reported. (The ablation's runs replay adaptive run 0 by design.) The report states whether the CLI version
was the same for all run indices. Run folders and the cache are archived with checksums after each batch.

## 11. Descriptive analyses

Reported whatever they show, with counts and no tests.

- **Outcome table.** Per system: correct, runs but wrong, failed; and how each run stopped. A run is
  *silent* when its final config runs but is wrong and its last check passed every audit patient. The last
  check is the auditor's last report for the fixed workflow and the adaptive graph, and the last self-test
  for the single agent. A single-agent run that never tested its final config is listed as untested, not
  as silent.
- **The auditor as a gate.** The table of status before the audit against final status, for the fixed
  workflow and the adaptive graph; repaired and regressed runs; the share of wrong final configs that
  passed the audit; the share of correct final configs that ran into the repair cap. For the single agent
  the same table is built from its first self-tested config and its final config and is labelled
  "self-test". Runs that were never audited or self-tested have their own row and are not in the
  denominator of "passed the audit".
- **Clarification.** Per system: questions per run, on underspecified and on fully specified tasks;
  key-matched recall under the must-ask key alone and under any carrying key; patient-grounded recall;
  questions under an unmatched key; unscorable questions; questions filed under a must-ask key whose
  example patient has a row and does not cover that decision; must-ask answers received only through a
  carrying key; correct runs that received a must-ask answer through a question that did not cover the
  decision. Precision is reported as descriptive only.
- **Cost.** Tokens per run split into specialist calls and all other calls; specialists called per task;
  model seconds next to wall-clock seconds (proposals run in parallel in the adaptive graph and in sequence
  in the fixed workflow); calls and list-price cost.
- **Routing.** For each adaptive run, the specialists that triage selected against the profiles that the
  task's `clinical_areas` (`tasks.yaml`) map to. An area is lower-cased and its underscores and hyphens are
  read as spaces; it maps to a profile when it equals one of that profile's terms: cardiology (cardiology,
  cardiac, cardiovascular, heart), critical_care (critical care, intensive care, icu), lab (lab,
  laboratory, laboratory medicine, clinical chemistry), nephrology (nephrology, renal, kidney), pharmacy
  (pharmacy, pharmacology, medication, medications). An area that equals no term maps to no profile and is
  listed. Per task the report gives the profiles in both sets, selected only, and mapped only; runs of a
  task that disagree are shown separately. The table compares two vocabularies and does not say whether a
  choice was right.
- **Error categories.** One category per wrong run (`python -m clinforma.eval.errors`). A must-ask
  decision is implicated when the run's rows differ from the expected rows on a hidden patient that shows
  it (§8); the `probes` tags are used for the other decisions only. "No answer received (key-matched)" is
  reported with the number of those runs that asked a question under an unmatched key.
- **Groups.** Correctness per system, and the split of differing tasks per pair, within: underspecified
  and fully specified tasks; task type; tasks that resemble the guide's worked example and the rest; tasks
  whose definition changed after their first pass (`changed_after_first_pass: definition` in `tasks.yaml`)
  and the rest; tasks whose reference gives at least 20 demo rows with at least 3 of each label and the
  rest. Per must-ask decision: default or non-default answer (`tasks.yaml`) against received (§3, any
  carrying key) and against correct on the hidden patients that show it. Group membership is a function of
  the frozen task set (`tasks.yaml`, `must_ask.yaml`, the reference's rows on the demo data), computed by
  the analysis code.
- **Demo preview against the full data.** Per system, the runs by their status on the demo data and
  hidden patients against their status on the full data and hidden patients; and, among the runs that the
  demo data would call correct, the share that are correct on the full data. This is the only place where
  a demo-based status appears.
- **When the adaptive graph helps** (`python -m clinforma.eval.adaptivity`; descriptive, added Dec 4,
  §16). For each adaptive run, the specialists triage called against those relevant to the task by a
  fixed rule from the task's files, and the number called (0, 1, 2 or more). Per agent role and system:
  fields proposed that ended in the final spec, questions asked, those matching a must-ask decision, and
  tokens. Audit-driven consultation: audit rounds, failures by class, those routed to a specialist and
  those that led to a question, repaired and regressed configs. The tokens the fixed workflow spent on
  the specialists the adaptive graph skipped, and whether they gave the fixed run a field or a question
  the adaptive run lacked. A paired table of adaptive and fixed per task and run index, with the tasks
  where the two differ in correctness or in the decisions asked about.
- **Overlap on the full data.** For the runs that run but are wrong: the Jaccard index of the rows and of
  the patient and prediction-time keys, the share of shared keys with the same label, and the banded
  numbers of rows that only one side has. Per system: the median, and the number of runs at 0.99 or above.
- **Task checks.** Before any system output exists: each reference's numbers of rows and of positive rows
  on the full data; for each must-ask decision, how many hidden and demo
  patients its other answer changes; the discharge-time code check on every reference; the keys that carry
  each must-ask sentence; agreement of the two references, on the demo data and on the full data. Two
  references that differ on the full data are a defect of the task (§13, before the batch starts). After
  the batch: the discharge-time code check on every final config. These print counts only.
- **Other metrics of the brief** (audit quality, row overlap, latency at the median and the 90th
  percentile, list-price dollars) are given in one appendix table, whatever they show.

## 12. Ablation

`adaptive-no-answers`: the adaptive graph with a user that answers every question "No preference", one run
per task, paired with adaptive run 0 through the response cache. It starts only after run 0 and its reruns
are finished. Reported: the split of differing tasks with an exact sign test and Newcombe's interval, for
underspecified and for fully specified tasks. Its key-matched recall is 0 by the definition of §3. It is
exploratory. It measures the value of the answers to the questions that were asked; it cannot measure the
value of choosing questions, or anything about the single agent.

`adaptive-audit-v2`: the adaptive graph with a revised auditor that, after an audit that passed, tests the
config once more on irregular stay records under three record rules and accepts a repair only under
code-checked guards. It was designed on the development tasks only and joins only if its inclusion rule,
fixed before any validation result (§16), holds on its development bench. Then it runs one run per task,
paired with adaptive run 0 through the response cache, after the talk and before the lock. A run counts as
paired only if it made no fresh model call before the extra audit and adaptive run 0's final config is the
one it started from; other runs are reported as unpaired. Primary: paired correctness on the full data
against adaptive run 0, by task, with the discordant pairs and an exact two-sided sign test. Secondary,
descriptive: regressions, rules declared, failures, verdicts, accepted and rejected repairs, tokens. Only
configs that changed are scored again on the full data. It is exploratory; the rules were chosen from the
development deviations (PROGRESS, W3), and two of them follow MEDS-DEV conventions that a held-out
reference need not share.

## 13. Rules fixed in advance for choices that could follow the results

- **Case studies.** Cases are taken in the order task id (ascending, as strings), system (adaptive,
  fixed), run index. The repaired case is the first run whose config ran but was wrong before the audit
  and is correct after it. If there is none, the talk says so and shows the first silent failure. The talk
  applies the rule to run 0; the report applies it to the confirmatory data and says so if its case
  differs from the talk's. Any other case shown (a success, a failure) is the first run in the same order
  within its category. Every case is shown with its base rate.
- **Corrections of the tasks.**
  - *Before the batch starts* no system output exists. A defect that the task checks of §11 show is then
    corrected in the task set itself by the authoring session, the set is frozen again under a new tag,
    and §16 records it.
  - *Once the batch has started* the frozen folders are never edited and no task is removed. The verdicts
    of §5 are computed on the frozen references. A correction is made only in a copy of the task set, only
    by the rule below, and is used only through `rescore --task-root` for S3 (§8). A defect in
    `hidden_spec.yaml`, in the request or in a note is reported as a limitation and changes no score.
  - *Which tasks are looked at, by Dec 9.* Each task on which at least two systems' run-0 final configs
    give the same rows on the full data and on the hidden patients (the scoring job gives a keyed digest
    of every config's rows), and those rows differ from the reference's. Howie judges patients of that
    task against `hidden_spec.yaml`: every hidden patient on which the two labellings differ, and one
    demo patient for each kind of difference. The kinds are, in
    this order: a row only the reference has; a row only the systems' config has; the same row with
    label 1 in the reference and 0 in the systems' config; the reverse. A patient's kind is the first
    that applies to it. The demo patient shown for a kind is the one with the fewest events shown, the
    lowest subject id on a tie. A script shows him each patient's events and the two labellings as A and
    B in random order, with no system name and no score. Because a difference may show on the full data
    only, each task also has one item with the two configs side by side as A and B, the parts that differ
    marked, and the banded numbers of rows on the full data that only A, or only B, has.
  - *What is corrected.* A task is corrected only when he picks the systems' labelling on every patient
    shown for it; "unsure" or the reference's labelling on any of them leaves the task as it is. The
    corrected copy takes the agreeing systems' config as `reference.yaml` and that config's rows as the
    expected rows of the hidden patients. This changes the reference on every differing patient of the
    task, also on those he did not see. The script writes the copy; nobody edits it by hand. On the full
    data no new run is needed: under S3 a run is correct on a corrected task when its rows have the
    agreeing config's digest and it gives the corrected expected rows on the hidden patients. No
    correction is proposed in any other way or after Dec 9. If he has not judged by then, S3 is not run
    and the report says so.
  - This trigger does not treat the systems alike: the two multi-agent systems share most of their parts
    and are the pair most likely to agree, and a correction can only add correct runs. This is why the
    corrected tables are a sensitivity analysis and the frozen ones decide. The report gives the number of
    tasks looked at and corrected.
- **Defects in the evaluation code** are fixed when they are found, also after `eval-freeze`. §16 records
  each fix and the results that had been seen; all runs are rescored, and where a reported number moves
  the report gives both.
- **Order of work after run 0.** Failure classes and reruns; S1 rescoring; the reference check above; the
  simulated-user spot-check (20 questions from `scripts/sample_questions.py` with its default seed; a wrong
  answer is reported and changes no score); error categories; cases by the rule above.
- **Downstream experiment.** The label check on full MIMIC-IV covers every distinct run-0 final config of
  every task and system. Models are trained for one task per type: the first task, by id as a string,
  whose reference gives at least 100 positive labels in the `train` split of the full data. Howie applies
  this rule from the label counts of the references alone, before any system's label counts are read. A
  type with no such task gets no model. For that task XGBoost and RETAIN (PROGRESS, Decisions of Dec 3) are
  trained on the reference's labels and on the labels of each system's run-0 final config that differs
  from the reference on the full data: train and tuning labels from the definition under test, held-out
  labels from the reference. Reported: rows, prevalence, label agreement with the reference, and test
  AUROC. If the full-data build is not ready by Dec 11, the experiment is reported as not done.

## 14. Wording

- Never "matches", "tie", "same accuracy" or "no difference". When a test does not reject: "we could not
  distinguish them: difference X points (95% interval a to b)". X is (a) of §6 with its interval; (b) is
  given beside it. "Both solved k of N" is allowed, where "solved" means right in most runs.
- Every accuracy carries its interval and the number of tasks. Every comparison carries the split: the
  number of tasks with a higher and with a lower share of correct runs.
- Key-matched recall is called "must-ask answers received (key-matched)", with the counts of questions
  under unmatched keys beside it. Patient-grounded recall is called "decisions asked about (by example
  patient)".
- A test rejected in the unclaimed direction: "the data contradict the claim", with the estimate, its
  interval and the split.
- P not testable: "the two systems differed on k tasks; fewer than 6 cannot be tested". P rejected the
  other way: "the single agent was correct more often".
- H2 with one comparison rejected: "H2 is not supported: fixed vs single [estimate, interval, p];
  adaptive vs single [estimate, interval, p]".
- H3 supported: "the adaptive graph used [ratio] of the fixed workflow's tokens (interval) and was not
  worse by 20 points or more in correctness (difference, interval)". "About as correct" is not used for
  results. H3 with the token test not rejected: "token use could not be distinguished (ratio, interval)",
  followed by the non-inferiority result.
- The research question. The proposal asks whether selectively involving relevant specialty agents
  improves correctness and efficiency. The report answers it in two halves, in plain words and with
  counts. Involving specialists: is a multi-agent system more often correct than the single agent (P;
  fixed versus single as a secondary comparison)? Selecting them: does the adaptive graph use fewer tokens
  than consulting every specialist without losing correctness (H3)? H3 compares the whole adaptive design,
  not selection alone, and its token half is expected by design (§4). Selection is credited with a gain in
  correctness only if the adaptive graph is also ahead of the fixed workflow; otherwise the report says
  that the comparison with the fixed workflow gives no evidence that selection adds correctness. That
  comparison is the weakest test in the family, and the report says so. Where selection mattered and
  where it did not is shown by the descriptive analysis of when the adaptive graph helps (§11).
- The talk, Dec 7. The same rules are applied to run 0. The talk shows one table with P, H1, H2 and H3 and
  what §5 gives each on run 0, whatever it is, and every statement about a hypothesis is labelled
  "interim, run 1 of 3". The word "supported" is used only for the confirmatory data. For H3 the talk
  says: "interim, run 1 of 3: [ratio] of the tokens; correctness difference X points (interval); the
  non-inferiority check is made on the confirmatory data".
- Two looks. The family-wise error rate of .05 refers to the confirmatory analysis alone; counting a claim
  made at either look it is about 7% in simulation. Where interim and confirmatory results differ, the
  confirmatory ones stand and the report lists the differences.

## 15. Development results

Descriptive only, labelled "prompts were tuned on these tasks", never pooled with held-out results and
never compared with held-out recall, because the development hidden specs and the recall measure changed
during development.

## 16. Amendments

Each change to this plan is added here with its date, its reason, and whether any held-out result had been
seen. Anything decided after seeing results is exploratory.

All of the following are dated Dec 3-4, before any held-out run. They are the points in which this plan
departs from earlier project documents.
- This plan replaces the Dec 3 decision in `docs/PROGRESS.md` on report statistics (a run-level Wilson
  interval next to a bootstrap interval over tasks). Reason: the simulations quoted in §6.
- Adaptive versus single becomes the primary confirmatory claim P. The Dec 3 decision that aligned the
  deck's hypotheses with H1-H3 kept it as a claim line, not a hypothesis, and brief §1 lists H1-H3 only.
  The development results were known when this was decided (header).
- Brief §1's sentence on ties ("A tie on overall correctness is a legitimate result") is replaced by the
  wording rules of §14.
- Clarification recall counts an answer received under any carrying key (brief §5.4: asked about); recall
  under the must-ask key alone is reported beside it.
- Brief §5.6's statistics are replaced by §5 and §6.
- The downstream experiment covers one task per type by rule (brief §5.7: 1-2 tasks), with XGBoost and
  RETAIN in place of the proposal's MEDS-Tab models.
- H2's second condition uses patient-grounded recall, not the blinded question census proposed in the
  method review, because it needs no judgement.
- Dec 4, after the review of this plan (three reviewers; no held-out result existed): the rules for the two
  data locks and R; the failure classes of §9 as the code has them; the non-inferiority interval centred
  on the difference in mean correctness, with its exact level; H1's condition on failed configs; S2 in
  both directions and from the executed `alternatives/` files; S1 by rows instead of by patient;
  corrections of references as a sensitivity analysis instead of the main tables; the wording for every
  result pattern; the analysis code and its test vectors under `eval-freeze`.
- Dec 4, after the reference check and S2 were first run on the development batches (no held-out result
  existed). One development task gave 50 differing patients, 47 of them demo patients with about ten
  thousand events each, which no one can judge by Dec 9. The judge now sees every differing hidden
  patient and one demo patient per kind of difference; a task is corrected as a whole, by a script, to
  the agreeing systems' config; S3 repeats the tables that depend on correctness. S2a is limited to runs
  that run but are wrong. In the coverage measures a question whose patient cannot be built counts as
  unscorable, and a decision that `tasks.yaml` does not list counts as non-default in S2b.
- Dec 4, later the same day, before any held-out run and before the held-out tasks were frozen: **runs are
  scored on full MIMIC-IV instead of the demo data** (§3, "The data a run is scored on"). The proposal and
  the brief defined correctness on the demo data and the hidden patients. Reason: 100 patients cannot
  carry a reported result; a config that agrees with the reference on them can still differ on the data
  it is meant for. With it: S1 moves to the full data; S2a gets its full-data condition; the reference
  check is triggered by agreement on the full data and shows the configs side by side; two descriptive
  tables are added (demo preview against the full data, overlap on the full data); the floor on demo rows
  that had been considered for five held-out tasks is not applied, and the reference's sizes on the full
  data are reported before the batch instead. What had been seen: the development results of the header,
  and how the development runs write code sets (patterns for ICD families, exact codes for laboratory
  items, as the references do). The tooling for S3 on the full data (the trigger from the digests and the
  corrected scoring) is completed after `eval-freeze`; it implements the rule of §13 and changes no other
  result.
- Dec 4, with the amendment above, before any held-out run: **two dates of §2.** Run 0 may be made on
  Dec 5 as well as Dec 6. The confirmatory data are locked as soon as every cell is settled and the
  reference check is closed, and on Dec 12 at the latest (before: on Dec 12). Reason: time to write the
  report. Once every cell is settled no run can be added or repeated, and the reference check is closed
  before any confirmatory table exists, as before; so the time of the lock still cannot follow a result.
- Dec 4, with the two amendments above, before any held-out run: the two references of a task are also
  compared on the full data before the batch (§11, task checks), because they can agree on 100 patients
  and differ beyond them; and a config whose scoring job stops twice for memory or time is counted as not
  running (§9), so that the rule ends.
- Dec 4, before any held-out run, written when the batch runner's review was merged: two sentences of §9
  that the code already followed. What counts as a reply for the rule that an attempt without one does not
  count (a reply the provider sent; not a cached one, not a limit message; the first attempt included); and
  the cap of six attempts in all per cell, after which the cell is unresolved.
- Dec 4, after the full data were built and before any held-out run: the code tables of the demo and of
  the full data were compared (code strings only). §17 states what was found. The message to the
  authoring session for its last round, not yet sent at that time, got these facts, so that no reference
  depends on a spelling that only the demo has.
- Dec 4, before any held-out run and before the held-out tasks were frozen (Howie): **no rigid freeze.**
  The first attempt is rarely the last: the evaluation code, and the systems after run 0, will be revised
  as results come in, and good results and sound conclusions come first. Where this plan says frozen,
  never or only, or sets a deadline, it states the default and what is confirmatory, not a prohibition. A
  departure is allowed; it is recorded here with its date, its reason and the results that had been seen,
  and the report labels the numbers it produces. Anything decided after seeing results is exploratory, as
  above. `eval-freeze` records the code that scores run 0 first (§2, §13). Run 0 stays a clean first look:
  the systems are as tagged `system-freeze`, and the session that develops them sees no held-out task
  before run 0 is scored. A system revised after seeing held-out results is reported as revised: its
  numbers on these tasks are not held-out results, and a held-out claim about it needs tasks it was not
  revised on. Where the code refuses in order to enforce a process rule (the lock, the cutoff), it is
  changed to warn and to stamp its output.
- Dec 4, after a check of the project against the proposal (two independent reviewers; no held-out result
  existed): the research question is answered in two halves (§14); P's row says that adaptive versus
  fixed compares the whole adaptive design, not selection alone (§4); a descriptive analysis of when the
  adaptive graph helps is added (§11); and the scoring of temporal windows through rows only is stated as
  a limit (§17). The proposal's two items "if time permits", an execution-based majority-voting baseline
  and ambiguity detection on SCARE, are not done.
- Dec 4, at the freeze, before any held-out run: Howie did not read the held-out tasks. Three reviewer
  agents in fresh contexts reviewed them inside the authoring session (requests and decisions; references;
  hidden patients and checks), each blocker was checked by another fresh agent, confirmed blockers were
  fixed and the checks run again, then the set was frozen (commit `0b0854a`, tag `heldout-freeze`, 15
  tasks). The estimand (§1) now says so; the development session saw no task.
- Dec 4, before any held-out run and before any validation result of it: an exploratory extra arm
  `adaptive-audit-v2` (§12), designed from the development runs only. It joins only if all of the
  following hold on the bench of the commit tagged `audit-v2-freeze` (the 8 development adaptive runs
  replayed end to end, 3 samples each): I0, the tag exists before run 0's formal batch starts, and the
  decision is logged before any run-0 output is opened; I1, in every sample no fresh call precedes the
  extra audit, and the final config, stop reason and questions before it are those of the replayed
  development run; I2, no crash, cap stop or
  question; I3, no repair accepted on the three runs that were right on the full data, the demo rows of
  every final config unchanged, and every hidden-patient pass kept; I4, on `readmission_30d_plain` r1, in
  at least 2 of 3 samples, the intended path (a failing rule patient, a config-bug verdict, an accepted
  repair) and the reference's rows on its separator patients; I5, at most 150,000 tokens per extra audit
  and 50,000 on average, and every run under 600,000. If any fails, or the tag is late, the arm does not
  join, and the development finding is reported as a limit.
- Dec 4, 18:25, after the development bench of `adaptive-audit-v2` and before any held-out run (no run-0
  output existed): its inclusion rule was evaluated on the bench of the commit tagged `audit-v2-freeze`
  (`e59aa69`, whose source is identical to `2cdfbfa`, the commit the bench ran on). The bench replayed the
  8 development adaptive runs of dev-m8f end to end through the variant, with samples 0, 1 and 2 (24 runs,
  632,368 fresh tokens). I1 holds: the flag-off self-check passed 8 of 8, and in all 24 runs no fresh call
  preceded the extra audit and the final config, stop reason and questions before it are dev-m8f's. I2
  holds: 24 of 24 ended with `audit_pass`, with no crash, cap stop or question, and at most one repair
  attempt. I3 holds: no repair was accepted on the three runs that were right on the full data (9 runs),
  the demo rows of every final config are unchanged (24 of 24), and no hidden-patient pass was lost. I4
  holds in 3 of 3 samples. I5 holds: at most 50,427 tokens per extra audit, 26,349 on average, and every
  run under 160,000. I0: the tag was made at 18:19 and pushed at 18:24, before run 0's formal batch; this
  entry is written before any run-0 output exists; run 0 runs from a checkout without `audit-v2`. The arm
  therefore joins: one run per task, paired with adaptive run 0 through the response cache, after the talk
  and before the lock. What had been seen: the development tasks, the dev-m8f runs and their full-data
  statuses, the public demo and MEDS-DEV's task configs; no held-out task, run or score. Two departures,
  both before the bench: the code's check that a rule-C patient has a second discharge treats an admission
  at the first stay's end minute as the start of a new stay (the design had left that minute out); and the
  bench ran 32,368 tokens past its budget of 600,000, which is checked before each run. The arm is
  exploratory. Its rules were chosen from the development deviations (W3), and rules A and B follow
  MEDS-DEV conventions that a held-out reference need not share: rule A against the authoring guide's
  trap 5, and rule B where a reference has no new-admission clause. Primary: paired full-data correctness
  against adaptive run 0 per (task, run index), with the discordant pairs and an exact two-sided sign test.
  Secondary, descriptive: regressions, rules declared, failures, verdicts, accepted and rejected repairs,
  tokens, and reference agreement on the wave's patients.
- Dec 4, 19:35, before any held-out run: the task checks of §11 on the full data (ROADMAP W5) found one
  task whose two references give different rows, also under S1, a defect of the task (§11). By §13 the
  authoring session corrected the task set from aggregate numbers that Howie relayed (the task, the
  reference's size, the three comparison counts, S1): it settled the difference against `hidden_spec.yaml`
  and added one hidden patient; no reference, `hidden_spec.yaml`, must-ask decision or alternative changed,
  and 2 second references are kept although they differ from their reference (settled for the reference and
  recorded in the task's notes). The set was frozen again: commit `8f19e09`, tag `heldout-freeze-2`
  (`heldout-freeze` stays), `MANIFEST.sha256` sha256 `f2241e5054fb…`, 177 lines, 15 task folders, kit
  `d546941`. The development session saw counts only. W5 again on the refrozen set: the 15 references, 15 second references and 24 alternatives all ran, no reference has no rows or one label only, and only that task's two references still differ (also under S1), as expected: neither reference changed, and the difference is now settled for the reference and recorded. Also known by then:
  2 of the 24 alternatives give the reference's rows on the full data, so their other answer changes rows only
  on hidden patients; this is reported (§11), not corrected.
- Dec 4, 19:45, before any held-out run (Howie): run 0 runs the systems as tagged, and its results are opened
  when it is scored. The `adaptive-audit-v2` arm runs as soon as its held-out runner exists (planned Dec 5,
  before the talk if ready, else after it), not only after the talk; the variant's source stays as tagged
  `audit-v2-freeze`, and the runner (`run.py --auditor v2` and an `evaluate.py` entry, as the arm's design
  says) adds no behaviour to it. A broader revision of the systems, if any, comes after run 0 is scored, is
  developed on the development tasks only, and is reported as revised (above).
- Dec 5, about 01:30, after run 0 was scored (Howie, Dec 5: an effective, workable system matters more to him
  than the clean test itself): the three systems are revised (r1, branch `systems-r1`) from run 0's diagnosis,
  departing from the entry above, which had a broader revision developed on the development tasks only. Seen
  for the diagnosis: run 0's scores and error counts, the per-run error records (category, causes by key,
  counts of rows only in the config or only in the reference) and the 45 held-out run traces (requests, specs,
  questions and answers, final configs); not seen: hidden specs, references and hidden patients (the deny rules
  are unchanged). The fixes are general rules shared by all three systems (bounds read from the request's own
  words, among them the age boundary when a year counts 365 days; the order in which open decisions are asked;
  key naming; the usual defaults), a checklist of decisions an analyst asks about by kind of task, which goes to
  the planner as the specialists' notes went to the specialists, and request-first audit patients for the
  auditor and the single agent's self-test. Because the multi-agent systems carry notes the single agent lacks,
  an ablation "single agent + every specialist note" (a knowledge-matched baseline) runs on the same tasks and is
  reported beside the main comparison. The
  revised systems run on H01-H15 as a separate batch (`heldout-rev1`), scored on the full data as run 0 was.
  Their numbers are exploratory and labelled "revised after run 0" wherever they appear: a system revised on
  held-out results has no held-out result of its own. Run 0 stays the confirmatory first look. Runs 1 and 2 of the
  frozen systems (W9) are dropped (Howie, Dec 5): run 0's interim analysis is the frozen systems' final analysis, reported as
  one run.
- Dec 5, about 21:00, after run 0 and the three revisions (rev1 to rev3) had been scored: the talk's wording of
  §14 follows from dropping runs 1 and 2. Run 0 is the frozen systems' only run, so where §14 has "interim, run 1
  of 3" the talk says "one run per task", and the verdicts are those §5 gives on one run. The non-inferiority
  check of H3, which §14 left to the confirmatory data, is made on run 0 by the rule of §5: shown when the
  unrounded lower limit of the 95% interval for adaptive minus fixed is above -20 points, or when no task
  differs. The revisions appear beside run 0 with the same tables and words, each labelled post-hoc ("revised
  after run 0"); none is called a held-out result. The talk shows no held-out case (the live demo, on a
  development task, is its case); the case rules of §13 apply to the report. Seen before this entry: the
  aggregate outputs of `confirm --interim`, `describe` and `errors` on the four folders.
- Dec 5, about 22:00 (Howie's decision; supersedes the previous entry where they differ): the talk shows the
  final systems (r3) only. Every number on the slides comes from `results/eval/heldout-rev3-full`, one run per
  task, worded as the previous entry says; run 0, the revisions and the trend are not on the slides, and the
  slides call the tasks "evaluation tasks", not held-out. The closing slide's limits keep one clause: the tasks
  also guided the final fixes, so fresh tasks are needed to confirm the results. The report keeps the full
  account (run 0 as the clean first look, every revision labelled post-hoc, and the unequal development effort of
  the single baseline and the multi-agent systems). Seen before this entry: the same aggregate outputs.
- Dec 5, about 23:59, after rev3 was scored (Howie's request): an exploratory ablation, `single-aligned`: the
  single agent with the general improvements that only fixed and adaptive had received in the revisions (answers
  that name codes resolved into codes, the decision checklist and its coverage check, the keep rule and the
  removal of vacuous bounds, the window checks, the team conventions), run once per evaluation task and scored on
  full MIMIC-IV as the three systems are. It is post hoc and exploratory: it is not part of P or H1-H3, and the
  confirmatory analysis is unchanged (single, fixed and adaptive replayed rev3 exactly). Result, run 0 on the
  full data: 9 of 15 correct (single 8, fixed 10, adaptive 8; paired splits 2-1, 0-1 and 2-1, p = 1.0 each);
  median tokens 307k against 212k, 171k and 156k, more than each other system in 12 or 13 of the 15 tasks.
- Dec 6, after rev3's aggregates and the process records of every saved adaptive run had been seen (Howie's
  request for task-agnostic improvements of the adaptive graph): r4, one change to the adaptive graph only. After
  the audit the spec changes only on a user's answer; without one, code puts the spec back and the ambiguous
  patients take the config's rows (`docs/superpowers/specs/2026-12-06-adaptive-optimization.md`). Single and fixed
  are unchanged and replayed rev3 exactly, so P and H1-H3 stay rev3's; r4 has no held-out result of its own, and its
  numbers are post hoc. Result, run 0 on the full data (heldout-rev4-full): adaptive 9 of 15 (rev3: 8), single 8,
  fixed 10; paired splits against single 1-0 and against fixed 0-1; no regressed run (rev3: 1). Under S1 adaptive
  is 9 of 15 in rev3 and r4 alike: the one run r4 changes differed from its reference only in same-minute rows.
- Dec 6, evening (Howie's decision; supersedes the previous entry where they differ): the talk shows the final
  systems with r4, from `results/eval/heldout-rev4-full`, worded as the Dec 5 entries say and with no version
  label; r4 is merged into main before the talk. On the slides P is adaptive minus single +7 points (1 task
  differs, split 1-0, not testable), H1 0 points (no task differs) and H3 0.86 of the tokens with correctness -7
  points (non-inferiority not shown). The closing slide keeps the clause that the tasks also guided the final
  fixes; the report keeps the full account, r4 labelled post hoc like r3. The time of an adaptive run comes from
  rev3's measured runs, whose calls r4's runs replay (`slides --seconds-from`); the batch tables now leave runs
  that replay another run's calls out of their time columns. Seen before this entry: the same aggregate outputs.

- Dec 6, about 19:50, after the eight versions (run 0 to r6b) and the two ablation arms had been scored on the full
  data (Howie's suggestion: delete the tasks that no system has got right, or analyse them apart): no task is removed
  (§13). Beside the tables on every task the report gives a post hoc view without the tasks that no row of those ten
  folders got right (three tasks), and a profile of the runs on them (`python -m clinforma.eval.unsolved`, aggregates
  only). It changes no verdict of §5. Those tasks have the value 0 in every comparison of correctness, so P and the
  paired splits are the same without them; on recall (H2) and tokens (H3), where they still count, the view without them
  is descriptive, and its p-values decide nothing. Seen before this entry: the aggregate outputs of `confirm --interim`
  on the eight folders and the counts of right and wrong runs by task group.

- Dec 6, about 20:45 (Howie's decision; supersedes the Dec 6, evening entry where they differ): the talk shows the
  final systems with r6a (the adaptive graph's step A: a question about a code set that the usual definitions settle
  is asked last; post hoc, with no held-out result of its own), from `results/eval/heldout-rev6a-full`, with no
  version label. On the slides P is adaptive minus single +13 points (2 tasks differ, split 2-0, not testable), H1 0
  points (no task differs), H2 not rejected (fixed p = 0.031, adaptive p = 0.094) and H3 0.87 of the tokens with
  correctness 0 points (non-inferiority not shown). The correctness slide adds the view without the tasks that no run
  got right (the previous entry), and its notes say that it was added after the results. Single and fixed replayed r4,
  and so rev3, from the cache; the time of an adaptive run is at most the time of the run it replays plus its own
  (`slides --seconds-from`). Main keeps r4 until after the talk. Seen before this entry: the same aggregate outputs.

- Dec 6, about 22:15 (Howie's decision: the result slides held more words and numbers than the audience can take
  in, some of them redundant, and the main line and the conclusion were hard to see; for the talk only, this
  supersedes §14's "The talk, Dec 7" and what the Dec 5 and Dec 6 entries put on the slides): the talk summarises,
  and the report keeps the full statistics. Each result slide holds one sentence worded from the counts, one chart
  and one line (`docs/slides_outline.md`): the tasks each system got right, as counts (8, 10 and 10 of 15) and as a
  grid of tasks; the must-ask answers received as shares beside the median tokens per run and the list price of a
  run; the wrong runs by cause, with what the auditor did. The slides give no interval, no split, no p-value and no
  table of the four claims. In their place the correctness slide says "15 tasks, one run each: a two-task gap is too
  small for a significance test", and the closing slide says that none of the four hypotheses is statistically
  confirmed and keeps the clause that the tasks also guided the final fixes. The sentences are descriptive. None says
  "significant", none uses a word §14 bans, and "more" or "fewer" is said of both multi-agent systems against the
  single agent only where the counts say so (for tokens: where the median and the mean per run are both lower); the
  fill tool words them by these rules (`slides.py`, the `find.*` keys) and falls back to the plain counts. The
  estimates, intervals, splits, tests and verdicts that §5 and §6 give on these runs are unchanged: they are in the
  fill sheet, in the closing slide's notes for questions, and in the report, worded by §14. Also off the slides and
  in those places: the questions under an unmatched key that §14 puts beside H2, the runs before and after the
  audit, the time of a run, and the view without the three tasks that no run got right (the Dec 6, 19:50 entry).
  Seen before this entry: the same aggregate outputs.

- Dec 7, about 11:20, a correction of the record (Howie): asked whether he had reviewed the 15 tasks himself before
  the freeze, Howie answered that the tasks had been reviewed by hand. The Dec 4 entry above ("Howie did not read the
  held-out tasks") and §1 ("no person read them") had recorded otherwise; §1 now says "and by hand". No rule,
  analysis or result changes.

## 17. Limits known in advance

- Patient-grounded coverage is relative to one other answer per must-ask decision (§3).
- The simulated user answers by key. The guide's rule of several keys per decision and S2 limit what
  filing a question under an unforeseen key can cost or win; they do not remove it.
- `docs/decision_point_keys.md`, which the task authors read, names the agent that owns each key. It tells
  an author nothing about prompts or behaviour, and it has been in the authoring workspace unchanged since
  before the first task was written.
- The task authors and the evaluated systems are models of one provider. All three systems use the same
  model, so this cannot favour one of them, but it may make the tasks easier or harder for all.
- The systems and the task authors saw only the codes of the 100 demo patients. On the full data a code
  predicate meets codes that do not occur in the demo data. A config that lists codes where the reference
  uses a pattern, or the reverse, then differs from the reference and is counted as wrong, for all three
  systems alike. The authors were told to write code sets as `hidden_spec.yaml` defines them, not as the
  demo data happen to contain them; a reference can still miss codes that only the full data have.
- Equality on the full data is strict: one differing row makes a run wrong. The overlap table (§11) shows
  how far the wrong runs are from the reference.
- The demo data are MIMIC-IV 2.2 and the full data MIMIC-IV 3.1, built with one ETL version. Of the
  demo's 11,292 codes, 96 do not occur in the full data: the unit of fluid-output events and of the
  amounts of infusions is written `ml` in the demo and `mL` in the full data, and two language values and
  one transfer code differ. A config that uses one of these codes as the demo writes it selects nothing
  on the full data. The task authors were told before the freeze; the systems could not know. Results
  recorded without a unit (`UNK`, `N/A`) exist in the full data for about one lab item in nine and are
  rare or absent in the demo.
- Correctness compares rows: patient, prediction time and label. A difference in a window that changes
  no row, such as the window of input data a model may use, is not scored; the proposal's "temporal
  windows" are checked through the prediction times and labels they produce. Must-ask decisions are
  those that change a patient's rows.
- Fifteen tasks: §7 says what can and cannot be shown.
