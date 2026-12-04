# Auditor v2: dev bench summary

Made 2026-12-04T18:15:55. Samples asked: 0, 1, 2; complete: 0, 1, 2; used: 0, 1, 2. Bench: 24 runs, 632368 fresh tokens (list-price equivalent $1.71; usd_billed 0 with the claude_code provider), 692.5 s of runs.

In-sample design checks on development tasks (the rules were chosen from the W3 deviations); never evidence.

## Inclusion rule (I0-I5)

| item | result | numbers |
|---|---|---|
| I0 | main session | the main session's to check: the tag exists before run 0's formal batch starts; the decision and the bench summary are logged before any run-0 output is opened; nothing from audit-v2 is in the run-0 checkout |
| I1 | pass | {"selfcheck_ok": "8/8", "v1_part_ok": "24/24"} |
| I2 | pass | {"runs": 24, "crashed": 0, "outcomes": {"clean": 9, "repaired": 15}, "max_rounds_plus_attempts": 1} |
| I3 | pass | {"right_runs": 9, "accepted_or_changed_on_right_runs": 0, "demo_rows_differ": 0, "hidden_lost": 0, "changed_configs": 15} |
| I4 | pass | 3 of 3 samples (need 2) |
| I5 | pass | {"max_wave": 50427, "mean_wave": 26348.7, "mean_wave_with_calls": 26348.7, "max_run_total": 158339} |

## Flag-off self-check (V1)

| run | fresh calls | final sha | stopped | questions | v1 status | demo= | hidden pass |
|---|---|---|---|---|---|---|---|
| adaptive-hf_readmission_30d-r0-4fcb | 0 | True | True | True | correct | True | True |
| adaptive-hf_readmission_30d-r1-c653 | 0 | True | True | True | correct | True | True |
| adaptive-readmission_30d_plain-r0-9b04 | 0 | True | True | True | correct | True | True |
| adaptive-readmission_30d_plain-r1-6825 | 0 | True | True | True | correct | True | True |
| adaptive-meds_dev_mortality_in_icu-r0-3957 | 0 | True | True | True | correct | True | True |
| adaptive-meds_dev_mortality_in_icu-r1-08f6 | 0 | True | True | True | correct | True | True |
| adaptive-meds_dev_hyponatremia-r0-1aef | 0 | True | True | True | runs_but_wrong | False | False |
| adaptive-meds_dev_hyponatremia-r1-ee32 | 0 | True | True | True | runs_but_wrong | False | False |

## Runs

Attempts: n:demo_ok,g1,g2,g3 (* accepted). Separators: R0-R4 or M0-M5 against the dev reference (v1's config / the final config when it changed). Reference agreement: record patients whose statements hold under the dev reference.

| s | task | r | outcome | rules | records | failing | verdicts | attempts | final = v1 | demo rows = v1 | demo= | hidden pass | separators v1 / final | ref. agreement | wave tokens | fresh before |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | hf_readmission_30d | 0 | clean | A | A:death_without_discharge:hospital | - | - | - | True | True | True | True | True / - | 1/1 | 9353 | 0 |
| 0 | hf_readmission_30d | 1 | clean | A | A:death_without_discharge:hospital, A:death_without_discharge:hospital | - | - | - | True | True | True | True | True / - | 2/2 | 10052 | 0 |
| 0 | readmission_30d_plain | 0 | clean | AC | A:death_without_discharge:hospital, C:admitted_at_discharge_minute:hospital, C:admitted_again_while_open:hospital, C:second_discharge:hospital | - | - | - | True | True | True | True | True / - | 4/4 | 9754 | 0 |
| 0 | readmission_30d_plain | 1 | repaired | AC | A:death_without_discharge:hospital, C:admitted_at_discharge_minute:hospital, C:admitted_again_while_open:hospital, C:second_discharge:hospital | [1, 2, 3] | 1:config_bug, 2:config_bug, 3:config_bug | 1:1111* | False | True | True | True | False / True | 4/4 | 28264 | 0 |
| 0 | meds_dev_mortality_in_icu | 0 | repaired | AB | A:death_without_discharge:icu, B:admitted_again_while_open:icu | [0, 1] | 0:config_bug, 1:config_bug | 1:1111* | False | True | True | True | False / False | 2/2 | 27021 | 0 |
| 0 | meds_dev_mortality_in_icu | 1 | repaired | AB | A:death_without_discharge:icu, A:death_without_discharge:icu, B:admitted_again_while_open:icu | [0, 1, 2] | 0:config_bug, 1:config_bug, 2:config_bug | 1:1111* | False | True | True | True | False / False | 3/3 | 41012 | 0 |
| 0 | meds_dev_hyponatremia | 0 | repaired | AB | A:death_without_discharge:hospital, B:admitted_again_while_open:hospital | [1] | 1:config_bug | 1:1111* | False | True | False | False | - / - | 2/2 | 39861 | 0 |
| 0 | meds_dev_hyponatremia | 1 | repaired | AB | A:death_without_discharge:hospital, B:admitted_again_while_open:hospital | [1] | 1:config_bug | 1:1111* | False | True | False | False | - / - | 2/2 | 39991 | 0 |
| 1 | hf_readmission_30d | 0 | clean | A | A:death_without_discharge:hospital | - | - | - | True | True | True | True | True / - | 1/1 | 9800 | 0 |
| 1 | hf_readmission_30d | 1 | clean | A | A:death_without_discharge:hospital | - | - | - | True | True | True | True | True / - | 1/1 | 9887 | 0 |
| 1 | readmission_30d_plain | 0 | clean | AC | A:death_without_discharge:hospital, C:admitted_at_discharge_minute:hospital, C:admitted_again_while_open:hospital, C:second_discharge:hospital | - | - | - | True | True | True | True | True / - | 4/4 | 20666 | 0 |
| 1 | readmission_30d_plain | 1 | repaired | AC | A:death_without_discharge:hospital, C:admitted_at_discharge_minute:hospital, C:admitted_again_while_open:hospital, C:second_discharge:hospital | [1, 2, 3] | 1:config_bug, 2:config_bug, 3:config_bug | 1:1111* | False | True | True | True | False / True | 4/4 | 39357 | 0 |
| 1 | meds_dev_mortality_in_icu | 0 | repaired | AB | A:death_without_discharge:icu, B:admitted_again_while_open:icu | [0, 1] | 0:drop, 1:config_bug | 1:1111* | False | True | True | True | False / False | 1/2 | 26617 | 0 |
| 1 | meds_dev_mortality_in_icu | 1 | repaired | AB | A:death_without_discharge:icu, B:admitted_again_while_open:icu | [0, 1] | 0:config_bug, 1:config_bug | 1:1111* | False | True | True | True | False / False | 2/2 | 28435 | 0 |
| 1 | meds_dev_hyponatremia | 0 | repaired | AB | A:death_without_discharge:hospital, B:admitted_again_while_open:hospital | [1] | 1:config_bug | 1:1111* | False | True | False | False | - / - | 2/2 | 39944 | 0 |
| 1 | meds_dev_hyponatremia | 1 | repaired | AB | A:death_without_discharge:hospital, B:admitted_again_while_open:hospital | [1] | 1:config_bug | 1:1111* | False | True | False | False | - / - | 2/2 | 39605 | 0 |
| 2 | hf_readmission_30d | 0 | clean | A | A:death_without_discharge:hospital | - | - | - | True | True | True | True | True / - | 1/1 | 9532 | 0 |
| 2 | hf_readmission_30d | 1 | clean | A | A:death_without_discharge:hospital | - | - | - | True | True | True | True | True / - | 1/1 | 9632 | 0 |
| 2 | readmission_30d_plain | 0 | clean | AC | A:death_without_discharge:hospital, C:admitted_at_discharge_minute:hospital, C:admitted_again_while_open:hospital, C:second_discharge:hospital | - | - | - | True | True | True | True | True / - | 4/4 | 9601 | 0 |
| 2 | readmission_30d_plain | 1 | repaired | AC | A:death_without_discharge:hospital, C:admitted_at_discharge_minute:hospital, C:admitted_again_while_open:hospital, C:second_discharge:hospital | [1, 2, 3] | 1:config_bug, 2:config_bug, 3:config_bug | 1:1111* | False | True | True | True | False / True | 4/4 | 28268 | 0 |
| 2 | meds_dev_mortality_in_icu | 0 | repaired | AB | A:death_without_discharge:icu, B:admitted_again_while_open:icu | [0, 1] | 0:config_bug, 1:config_bug | 1:1111* | False | True | True | True | False / False | 2/2 | 36946 | 0 |
| 2 | meds_dev_mortality_in_icu | 1 | repaired | AB | A:death_without_discharge:icu, B:admitted_again_while_open:icu | [0, 1] | 0:config_bug, 1:config_bug | 1:1111* | False | True | True | True | False / False | 2/2 | 28391 | 0 |
| 2 | meds_dev_hyponatremia | 0 | repaired | AB | A:death_without_discharge:hospital, B:admitted_again_while_open:hospital | [1] | 1:config_bug | 1:1111* | False | True | False | False | - / - | 2/2 | 50427 | 0 |
| 2 | meds_dev_hyponatremia | 1 | repaired | AB | A:death_without_discharge:hospital, B:admitted_again_while_open:hospital | [1] | 1:config_bug | 1:1111* | False | True | False | False | - / - | 2/2 | 39952 | 0 |
