# Interim analysis (run 1 of 3): heldout-rev1-full

Run indices 0 to 0 (R = 1; interim: run 0 only). Tasks: 15 (10 underspecified), 45 cells. Dropped task and run index pairs: 0; tasks left out: 0. System failures (incorrect, no tokens): single 0, fixed 1, adaptive 0. Unresolved cells: single 0, fixed 0, adaptive 0.

## Hypotheses

| Member | Claim | Tasks | Non-zero (k) | Estimate | Interval | p | Holm level | Verdict (interim, run 1 of 3) |
|---|---|---|---|---|---|---|---|---|
| P | adaptive correct more often than single | 15; split 2-3 | 5 | -6.7 pts (b: -6.7) | 95% interval -34.2 to +22.6 points | p = 1 | - | not testable |
| H1 | the auditor lowers the runs-but-wrong rate | 15; split 0-0 | 0 | +0.0 pts | no interval (all per-task values equal) | p = 1 | - | not testable |
| H2 | fixed and adaptive receive more must-ask answers (key-matched) than single | 10 underspecified | 7 | min +13.3 pts | see the two comparisons | p = 0.3594 (23/64) | 0.0500 | not rejected |
| H2 fixed vs single | | 10; split 5-2 | 7 | +13.3 pts | 95% interval -12.3 to +39.0 points | p = 0.3594 (23/64) | | |
| H2 adaptive vs single | | 10; split 7-0 | 7 | +35.0 pts | 95% interval +12.9 to +57.1 points | p = 0.0156 (1/64) | | |
| H3 | adaptive uses fewer tokens than fixed and is not worse in correctness by 20 points or more | 14; split 14-0 (fewer-more) | 14 | ratio 0.74 | 95% interval 0.65 to 0.84 | p = 0.0001 (1/8192) | 0.0250 | rejected in the claimed direction |

- **P**: interim, run 1 of 3: the two systems differed on 5 tasks; fewer than 6 cannot be tested (difference -6.7 points (95% interval -34.2 to +22.6 points; tasks solved in most runs -6.7 points), split 2-3)
- **H1**: interim, run 1 of 3: not testable with this design: 0 tasks with a non-zero value; fewer than 6 cannot be tested; runs but wrong 16 before the audit and 16 after, failed 1 before and 1 after, of 30 fixed and adaptive runs
- **H2**: interim, run 1 of 3: only one comparison was rejected: fixed vs single +13.3 points (95% interval -12.3 to +39.0 points, p = 0.3594 (23/64), split 5-2); adaptive vs single +35.0 points (95% interval +12.9 to +57.1 points, p = 0.0156 (1/64), split 7-0)
- **H3**: interim, run 1 of 3: 0.74 of the tokens (95% interval 0.65 to 0.84); correctness difference +6.7 points (95% interval -17.3 to +29.3 points); the non-inferiority check is made on the confirmatory data

## Secondary comparisons

Estimates and intervals only; no claim rests on these.

| System | Tasks | Mean share correct | 95% interval (Wilson, n = tasks) | Solved (most runs) | Runs | Correct / runs but wrong / failed | System failures |
|---|---|---|---|---|---|---|---|
| single | 15 | 53.3% | 30.1% to 75.2% | 8 of 15 | 15 | 8 / 7 / 0 | 0 |
| fixed | 15 | 40.0% | 19.8% to 64.3% | 6 of 15 | 15 | 6 / 8 / 1 | 1 |
| adaptive | 15 | 46.7% | 24.8% to 69.9% | 7 of 15 | 15 | 7 / 8 / 0 | 0 |

| Difference in correctness | (a) mean | (b) solved | 95% interval | Split (higher-lower) | Majority table (both, first only, second only, neither) |
|---|---|---|---|---|---|
| adaptive vs single | -6.7 | -6.7 | -34.2 to +22.6 | 2-3 | 5, 2, 3, 5 |
| fixed vs single | -13.3 | -13.3 | -37.3 to +13.6 | 1-3 | 5, 1, 3, 6 |
| adaptive vs fixed | +6.7 | +6.7 | -17.3 to +29.3 | 2-1 | 5, 2, 1, 7 |

Must-ask answers received (key-matched), over 10 underspecified tasks: the mean over underspecified tasks of the per-task mean (plan §6), over the runs that have a key-matched recall, on the tasks where every system has one: the tasks and runs of H2 (§4, §5). Unscorable questions and questions under unmatched keys are counted in the same runs.

| System | Mean | 95% interval (Wilson, n = tasks) | Under the must-ask key alone | Questions under unmatched keys | Decisions asked about (by example patient) | Unscorable questions |
|---|---|---|---|---|---|---|
| single | 61.7% | 32.6% to 84.2% | 61.7% (10 tasks) | 1 | 50.0% (23.7% to 76.3%) | 3 |
| fixed | 75.0% | 44.2% to 91.9% | 66.7% (10 tasks) | 6 | 43.3% (19.0% to 71.4%) | 7 |
| adaptive | 96.7% | 67.7% to 99.8% | 91.7% (10 tasks) | 6 | 55.0% (27.4% to 79.9%) | 8 |

| Difference in recall | Mean | 95% interval (t, over tasks) | Split |
|---|---|---|---|
| fixed vs single | +13.3 | -12.3 to +39.0 | 5-2 |
| adaptive vs single | +35.0 | +12.9 to +57.1 | 7-0 |
| adaptive vs fixed | +21.7 | -2.2 to +45.5 | 4-0 |

Tokens (tokens_spent), geometric-mean ratio adaptive to fixed: 0.74 (95% interval 0.65 to 0.84), over 14 tasks (1 left out). List-price ratio: 0.82 (95% interval 0.71 to 0.94).

| System | Runs with a token value | Median per run | Quartiles | System failures left out | Runs stopped at the cap |
|---|---|---|---|---|---|
| single | 15 | 212,223 | 135,432 to 249,644 | 0 | 0 |
| fixed | 14 | 163,651 | 129,443 to 202,098 | 1 | 0 |
| adaptive | 15 | 117,298 | 106,298 to 130,869 | 0 | 0 |

## Sensitivity analyses

| Analysis | Status | Runs changed (single, fixed, adaptive) | Accuracy (single, fixed, adaptive) | P: (a) adaptive - single | H3 non-inferiority |
|---|---|---|---|---|---|
| frozen | run | - | 53.3% / 40.0% / 46.7% | -6.7 (-34.2 to +22.6) | not given (interim) |
| S1 | run | 0 / 0 / 0 | 53.3% / 40.0% / 46.7% | -6.7 (-34.2 to +22.6) | not given (interim) |
| S2a | run | 0 / 0 / 0 | 53.3% / 40.0% / 46.7% | -6.7 (-34.2 to +22.6) | not given (interim) |
| S2b | run | 1 / 1 / 2 | 46.7% / 33.3% / 33.3% | -13.3 (-37.6 to +13.9) | not given (interim) |
| S2a+S2b | run | 1 / 1 / 2 | 46.7% / 33.3% / 33.3% | -13.3 (-37.6 to +13.9) | not given (interim) |
| S3 | not run (no --s3 batch) | | | | |
| S4 | not run (no unresolved cell) | | | | |
