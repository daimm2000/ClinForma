# Interim analysis (run 1 of 3): heldout-full

Run indices 0 to 0 (R = 1; interim: run 0 only). Tasks: 15 (10 underspecified), 45 cells. Dropped task and run index pairs: 0; tasks left out: 0. System failures (incorrect, no tokens): single 0, fixed 0, adaptive 0. Unresolved cells: single 0, fixed 0, adaptive 0.

## Hypotheses

| Member | Claim | Tasks | Non-zero (k) | Estimate | Interval | p | Holm level | Verdict (interim, run 1 of 3) |
|---|---|---|---|---|---|---|---|---|
| P | adaptive correct more often than single | 15; split 0-3 | 3 | -20.0 pts (b: -20.0) | 95% interval -43.4 to +5.0 points | p = 0.2500 (1/4) | - | not testable |
| H1 | the auditor lowers the runs-but-wrong rate | 15; split 0-0 | 0 | +0.0 pts | no interval (all per-task values equal) | p = 1 | - | not testable |
| H2 | fixed and adaptive receive more must-ask answers (key-matched) than single | 10 underspecified | 2 | min +1.7 pts | see the two comparisons | p = 1 | - | not testable |
| H2 fixed vs single | | 10; split 2-0 | 2 | +6.7 pts | 95% interval -3.4 to +16.7 points | p = 0.5000 (1/2) | | |
| H2 adaptive vs single | | 10; split 2-1 | 3 | +1.7 pts | 95% interval -14.7 to +18.0 points | p = 1 | | |
| H3 | adaptive uses fewer tokens than fixed and is not worse in correctness by 20 points or more | 15; split 13-2 (fewer-more) | 15 | ratio 0.66 | 95% interval 0.55 to 0.79 | p = 0.0002 (1/4096) | 0.0500 | rejected in the claimed direction |

- **P**: interim, run 1 of 3: the two systems differed on 3 tasks; fewer than 6 cannot be tested (difference -20.0 points (95% interval -43.4 to +5.0 points; tasks solved in most runs -20.0 points), split 0-3)
- **H1**: interim, run 1 of 3: not testable with this design: 0 tasks with a non-zero value; fewer than 6 cannot be tested; runs but wrong 25 before the audit and 25 after, failed 0 before and 0 after, of 30 fixed and adaptive runs
- **H2**: interim, run 1 of 3: not testable with this design: 2 and 3 tasks with a non-zero difference; fewer than 6 cannot be tested; fixed vs single +6.7 points (95% interval -3.4 to +16.7 points, p = 0.5000 (1/2), split 2-0); adaptive vs single +1.7 points (95% interval -14.7 to +18.0 points, p = 1, split 2-1)
- **H3**: interim, run 1 of 3: 0.66 of the tokens (95% interval 0.55 to 0.79); correctness difference -6.7 points (95% interval -28.2 to +14.0 points); the non-inferiority check is made on the confirmatory data

## Secondary comparisons

Estimates and intervals only; no claim rests on these.

| System | Tasks | Mean share correct | 95% interval (Wilson, n = tasks) | Solved (most runs) | Runs | Correct / runs but wrong / failed | System failures |
|---|---|---|---|---|---|---|---|
| single | 15 | 33.3% | 15.2% to 58.3% | 5 of 15 | 15 | 5 / 10 / 0 | 0 |
| fixed | 15 | 20.0% | 7.0% to 45.2% | 3 of 15 | 15 | 3 / 12 / 0 | 0 |
| adaptive | 15 | 13.3% | 3.7% to 37.9% | 2 of 15 | 15 | 2 / 13 / 0 | 0 |

| Difference in correctness | (a) mean | (b) solved | 95% interval | Split (higher-lower) | Majority table (both, first only, second only, neither) |
|---|---|---|---|---|---|
| adaptive vs single | -20.0 | -20.0 | -43.4 to +5.0 | 0-3 | 2, 0, 3, 10 |
| fixed vs single | -13.3 | -13.3 | -34.5 to +8.6 | 0-2 | 3, 0, 2, 10 |
| adaptive vs fixed | -6.7 | -6.7 | -28.2 to +14.0 | 0-1 | 2, 0, 1, 12 |

Must-ask answers received (key-matched), over 10 underspecified tasks: the mean over underspecified tasks of the per-task mean (plan §6), over the runs that have a key-matched recall, on the tasks where every system has one: the tasks and runs of H2 (§4, §5). Unscorable questions and questions under unmatched keys are counted in the same runs.

| System | Mean | 95% interval (Wilson, n = tasks) | Under the must-ask key alone | Questions under unmatched keys | Decisions asked about (by example patient) | Unscorable questions |
|---|---|---|---|---|---|---|
| single | 66.7% | 36.8% to 87.3% | 58.3% (10 tasks) | 0 | 40.0% (16.8% to 68.7%) | 4 |
| fixed | 73.3% | 42.7% to 91.0% | 73.3% (10 tasks) | 5 | 45.0% (20.1% to 72.6%) | 8 |
| adaptive | 68.3% | 38.2% to 88.3% | 68.3% (10 tasks) | 3 | 38.3% (15.8% to 67.4%) | 9 |

| Difference in recall | Mean | 95% interval (t, over tasks) | Split |
|---|---|---|---|
| fixed vs single | +6.7 | -3.4 to +16.7 | 2-0 |
| adaptive vs single | +1.7 | -14.7 to +18.0 | 2-1 |
| adaptive vs fixed | -5.0 | -16.3 to +6.3 | 0-1 |

Tokens (tokens_spent), geometric-mean ratio adaptive to fixed: 0.66 (95% interval 0.55 to 0.79), over 15 tasks (0 left out). List-price ratio: 0.69 (95% interval 0.55 to 0.86).

| System | Runs with a token value | Median per run | Quartiles | System failures left out | Runs stopped at the cap |
|---|---|---|---|---|---|
| single | 15 | 118,631 | 103,154 to 183,974 | 0 | 0 |
| fixed | 15 | 128,858 | 100,559 to 180,627 | 0 | 0 |
| adaptive | 15 | 95,688 | 73,427 to 114,494 | 0 | 0 |

## Sensitivity analyses

| Analysis | Status | Runs changed (single, fixed, adaptive) | Accuracy (single, fixed, adaptive) | P: (a) adaptive - single | H3 non-inferiority |
|---|---|---|---|---|---|
| frozen | run | - | 33.3% / 20.0% / 13.3% | -20.0 (-43.4 to +5.0) | not given (interim) |
| S1 | run | 1 / 0 / 0 | 40.0% / 20.0% / 13.3% | -26.7 (-50.1 to +0.4) | not given (interim) |
| S2a | run | 0 / 0 / 0 | 33.3% / 20.0% / 13.3% | -20.0 (-43.4 to +5.0) | not given (interim) |
| S2b | run | 0 / 0 / 0 | 33.3% / 20.0% / 13.3% | -20.0 (-43.4 to +5.0) | not given (interim) |
| S2a+S2b | run | 0 / 0 / 0 | 33.3% / 20.0% / 13.3% | -20.0 (-43.4 to +5.0) | not given (interim) |
| S3 | not run (no --s3 batch) | | | | |
| S4 | not run (no unresolved cell) | | | | |
