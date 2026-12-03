# meds_dev_hyponatremia (dev task)

- Split: dev (development only). Added on 2026-12-03 (M8) so that development covers an abnormal-lab task
  (lab codes, thresholds, measurement requirements), one of the proposed held-out task types (brief §5.3).
- Source: MEDS-DEV `tasks/abnormal_lab/blood_chemistry/hyponatremia/first_24h.yaml` (commit dbc7365), with the
  MIMIC-IV predicates from `datasets/MIMIC-IV/predicates.yaml` inlined in `reference.yaml`. `hidden_spec.yaml`
  restates that config in decision-point form.
- Underspecified: `request.md` states the threshold (below 135 mEq/L), the windows, adults and the 48-hour stay,
  and leaves out three label-changing decisions (`must_ask.yaml`): exclusion of patients with an earlier low
  sodium, the requirement of a sodium measurement in the outcome window, and which sodium codes count.
- Hidden answers that differ from a common default: all three (a common default keeps patients with an earlier
  low sodium, counts a stay without a measurement as negative, and may include blood-gas sodium).
- Demo data facts used (aggregate only): serum sodium `LAB//RESULT//50983//mEq/L` in 100 patients, ICU chart sodium
  `ICU_CHART//220645//mEq/L` in 99, blood-gas sodium `LAB//RESULT//50824//mEq/L` in 57; `LAB//RESULT//52623//mEq/L`
  does not occur in the demo.
- Authors: written by the development session (Claude Code) and reconciled with `check_task`. Dev tasks do not
  need the held-out independence procedure.
