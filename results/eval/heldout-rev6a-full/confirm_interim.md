# Interim analysis (run 1 of 3): heldout-rev6a-full

Run indices 0 to 0 (R = 1; interim: run 0 only). Tasks: 15 (10 underspecified), 45 cells. Dropped task and run index pairs: 0; tasks left out: 0. System failures (incorrect, no tokens): single 0, fixed 0, adaptive 0. Unresolved cells: single 0, fixed 0, adaptive 0.

## Hypotheses

| Member | Claim | Tasks | Non-zero (k) | Estimate | Interval | p | Holm level | Verdict (interim, run 1 of 3) |
|---|---|---|---|---|---|---|---|---|
| P | adaptive correct more often than single | 15; split 2-0 | 2 | +13.3 pts (b: +13.3) | 95% interval -7.4 to +32.1 points | p = 0.5000 (1/2) | - | not testable |
| H1 | the auditor lowers the runs-but-wrong rate | 15; split 0-0 | 0 | +0.0 pts | no interval (all per-task values equal) | p = 1 | - | not testable |
| H2 | fixed and adaptive receive more must-ask answers (key-matched) than single | 10 underspecified | 6 | min +28.3 pts | see the two comparisons | p = 0.0938 (3/32) | 0.0250 | not rejected |
| H2 fixed vs single | | 10; split 6-0 | 6 | +28.3 pts | 95% interval +9.7 to +47.0 points | p = 0.0312 (1/32) | | |
| H2 adaptive vs single | | 10; split 6-1 | 7 | +30.0 pts | 95% interval -0.7 to +60.7 points | p = 0.0938 (3/32) | | |
| H3 | adaptive uses fewer tokens than fixed and is not worse in correctness by 20 points or more | 15; split 11-4 (fewer-more) | 15 | ratio 0.87 | 95% interval 0.72 to 1.04 | p = 0.1079 (221/2048) | - | not rejected |

- **P**: interim, run 1 of 3: the two systems differed on 2 tasks; fewer than 6 cannot be tested (difference +13.3 points (95% interval -7.4 to +32.1 points; tasks solved in most runs +13.3 points), split 2-0)
- **H1**: interim, run 1 of 3: not testable with this design: 0 tasks with a non-zero value; fewer than 6 cannot be tested; runs but wrong 10 before the audit and 10 after, failed 0 before and 0 after, of 30 fixed and adaptive runs
- **H2**: interim, run 1 of 3: we could not distinguish them: fixed vs single +28.3 points (95% interval +9.7 to +47.0 points, p = 0.0312 (1/32), split 6-0); adaptive vs single +30.0 points (95% interval -0.7 to +60.7 points, p = 0.0938 (3/32), split 6-1)
- **H3**: interim, run 1 of 3: 0.87 of the tokens (95% interval 0.72 to 1.04); correctness difference +0.0 points (95% interval -21.3 to +21.3 points); the non-inferiority check is made on the confirmatory data

## Secondary comparisons

Estimates and intervals only; no claim rests on these.

| System | Tasks | Mean share correct | 95% interval (Wilson, n = tasks) | Solved (most runs) | Runs | Correct / runs but wrong / failed | System failures |
|---|---|---|---|---|---|---|---|
| single | 15 | 53.3% | 30.1% to 75.2% | 8 of 15 | 15 | 8 / 7 / 0 | 0 |
| fixed | 15 | 66.7% | 41.7% to 84.8% | 10 of 15 | 15 | 10 / 5 / 0 | 0 |
| adaptive | 15 | 66.7% | 41.7% to 84.8% | 10 of 15 | 15 | 10 / 5 / 0 | 0 |

| Difference in correctness | (a) mean | (b) solved | 95% interval | Split (higher-lower) | Majority table (both, first only, second only, neither) |
|---|---|---|---|---|---|
| adaptive vs single | +13.3 | +13.3 | -7.4 to +32.1 | 2-0 | 8, 2, 0, 5 |
| fixed vs single | +13.3 | +13.3 | -7.4 to +32.1 | 2-0 | 8, 2, 0, 5 |
| adaptive vs fixed | +0.0 | +0.0 | -21.3 to +21.3 | 1-1 | 9, 1, 1, 4 |

Must-ask answers received (key-matched), over 10 underspecified tasks: the mean over underspecified tasks of the per-task mean (plan §6), over the runs that have a key-matched recall, on the tasks where every system has one: the tasks and runs of H2 (§4, §5). Unscorable questions and questions under unmatched keys are counted in the same runs.

| System | Mean | 95% interval (Wilson, n = tasks) | Under the must-ask key alone | Questions under unmatched keys | Decisions asked about (by example patient) | Unscorable questions |
|---|---|---|---|---|---|---|
| single | 61.7% | 32.6% to 84.2% | 61.7% (10 tasks) | 1 | 50.0% (23.7% to 76.3%) | 3 |
| fixed | 90.0% | 59.6% to 98.2% | 81.7% (10 tasks) | 6 | 55.0% (27.4% to 79.9%) | 10 |
| adaptive | 91.7% | 61.5% to 98.7% | 91.7% (10 tasks) | 7 | 48.3% (22.5% to 75.1%) | 15 |

| Difference in recall | Mean | 95% interval (t, over tasks) | Split |
|---|---|---|---|
| fixed vs single | +28.3 | +9.7 to +47.0 | 6-0 |
| adaptive vs single | +30.0 | -0.7 to +60.7 | 6-1 |
| adaptive vs fixed | +1.7 | -26.1 to +29.5 | 1-2 |

Tokens (tokens_spent), geometric-mean ratio adaptive to fixed: 0.87 (95% interval 0.72 to 1.04), over 15 tasks (0 left out). List-price ratio: 0.96 (95% interval 0.79 to 1.17).

| System | Runs with a token value | Median per run | Quartiles | System failures left out | Runs stopped at the cap |
|---|---|---|---|---|---|
| single | 15 | 212,223 | 135,432 to 249,644 | 0 | 0 |
| fixed | 15 | 170,638 | 155,700 to 219,455 | 0 | 0 |
| adaptive | 15 | 156,432 | 125,614 to 174,893 | 0 | 0 |

## Sensitivity analyses

| Analysis | Status | Runs changed (single, fixed, adaptive) | Accuracy (single, fixed, adaptive) | P: (a) adaptive - single | H3 non-inferiority |
|---|---|---|---|---|---|
| frozen | run | - | 53.3% / 66.7% / 66.7% | +13.3 (-7.4 to +32.1) | not given (interim) |
| S1 | not run (no --s1 batch) | | | | |
| S2a | run | 0 / 0 / 0 | 53.3% / 66.7% / 66.7% | +13.3 (-7.4 to +32.1) | not given (interim) |
| S2b | run | 1 / 4 / 4 | 46.7% / 40.0% / 40.0% | -6.7 (-29.3 to +17.3) | not given (interim) |
| S2a+S2b | run | 1 / 4 / 4 | 46.7% / 40.0% / 40.0% | -6.7 (-29.3 to +17.3) | not given (interim) |
| S3 | not run (no --s3 batch) | | | | |
| S4 | not run (no unresolved cell) | | | | |
