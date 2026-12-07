# heldout-rev6a-full: the tasks that no arm got right, kept and left out

Post hoc (Howie, Dec 6), chosen after the results had been seen. The primary results keep every task (analysis plan §13: once the batch has started no task is removed); this is a second view beside them.

Tasks: 15. No row of the 10 folders read got right: 3 (every label counts; versions: heldout-rev6a-full, heldout-full, heldout-rev1-full, heldout-rev2-full, heldout-rev3-full, heldout-rev4-full, heldout-rev5-full, heldout-rev6b-full; also: heldout-rev1-notes-full, heldout-single-aligned-full). Run 0 of heldout-rev6a-full is analysed as `confirm --interim` analyses it, with every task and without those 3. No task is named here.

## Correct runs (run 0; 95% interval)

| | single | fixed | adaptive |
|---|---|---|---|
| all 15 tasks | 8/15 = 53% (30%-75%) | 10/15 = 67% (42%-85%) | 10/15 = 67% (42%-85%) |
| without the 3 | 8/12 = 67% (39%-86%) | 10/12 = 83% (55%-95%) | 10/12 = 83% (55%-95%) |

A task that every system got wrong drops out of every paired comparison of correctness (plan §5), so the splits below cannot move; only the shares above grow.

## Paired comparisons of correctness (tasks where only the first is right - only the second)

| | all 15 tasks | without the 3 |
|---|---|---|
| adaptive vs single | 2-0 | 2-0 |
| fixed vs single | 2-0 | 2-0 |
| adaptive vs fixed | 1-1 | 1-1 |

## The confirmatory family (confirm --interim)

Recall (H2) and tokens (H3) are not correctness: the tasks every system got wrong still count there.

| | all 15 tasks | without the 3 |
|---|---|---|
| P | not testable; k = 2; +13.3 points; split 2-0; p = 0.5000 | not testable; k = 2; +16.7 points; split 2-0; p = 0.5000 |
| H1 | not testable; k = 0; +0.0 points; split 0-0; p = 1.0000 | not testable; k = 0; +0.0 points; split 0-0; p = 1.0000 |
| H2 | not rejected; k = 6; +28.3 points; split fixed 6-0, adaptive 6-1; p = 0.0938 | not testable; k = 4; +26.2 points; split fixed 4-0, adaptive 4-1; p = 0.2500 |
| H3 | not rejected; k = 15; ratio 0.87; split 11-4; p = 0.1079 | not rejected; k = 12; ratio 0.86; split 9-3; p = 0.1582 |

Underspecified tasks (H2): 10 of 15, and 7 of 12 without the 3.

## The runs on the 3 tasks, beside the wrong runs on the other tasks

Every version: the single, fixed and adaptive runs of the version folders. Wrong on the full data only: demo rows equal and every hidden patient passed. Must-ask alternative: the run's rows equal those of `alternatives/<K>.yaml` for a must-ask decision K, that decision taken the other way.

| | runs | ran, wrong | failed | demo rows equal | every hidden patient passed | wrong on the full data only | wrong: rows of one must-ask alternative | wrong: right under S1 | median row Jaccard | median label agreement |
|---|---|---|---|---|---|---|---|---|---|---|
| heldout-rev6a-full, the 3 tasks | 9 | 9 | 0 | 4 | 3 | 3 | 0 | 0 | 0.994 | 0.9990 |
| every version, the 3 tasks, single | 24 | 24 | 0 | 2 | 2 | 2 | 0 | 0 | 0.956 | 0.9980 |
| every version, the 3 tasks, fixed | 24 | 24 | 0 | 9 | 9 | 9 | 0 | 0 | 0.995 | 1.0000 |
| every version, the 3 tasks, adaptive | 24 | 24 | 0 | 17 | 14 | 14 | 0 | 0 | 0.996 | 0.9995 |
| every version, the 3 tasks | 72 | 72 | 0 | 28 | 25 | 25 | 0 | 0 | 0.992 | 0.9990 |
| every version, the wrong runs on the other 12 tasks | 100 | 99 | 1 | 62 | 27 | 27 | 36 | 10 | 0.978 | 1.0000 |

## Tokens of a run in heldout-rev6a-full (median, tokens_spent, without system failures)

| | single | fixed | adaptive |
|---|---|---|---|
| the 3 tasks | 257k | 159k | 146k |
| the other 12 | 193k | 176k | 157k |
