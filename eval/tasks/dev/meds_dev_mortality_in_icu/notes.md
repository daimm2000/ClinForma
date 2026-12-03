# meds_dev_mortality_in_icu (dev task)

- Split: dev (development only).
- Source: MEDS-DEV `tasks/mortality/in_icu/first_24h.yaml` (commit dbc7365), with the MIMIC-IV predicates from
  `datasets/MIMIC-IV/predicates.yaml` inlined in `reference.yaml`. `hidden_spec.yaml` restates that config in
  decision-point form; the MEDS-DEV task description settles the outcome window (in-ICU, not in-hospital).
- Underspecified: `request.md` leaves out two label-changing decisions (`must_ask.yaml`): the 24-hour gap with its
  exclusions, and whether every ICU stay or only the first one per patient is a sample.
- Hidden answers that differ from a common default: the 24-hour gap (a common default predicts from 24 h with no
  gap, so a death at 30 h would be positive rather than excluded).
- Authors: written by the development session (Claude Code) on 2026-12-03 and reconciled with `check_task`.
  Dev tasks do not need the held-out independence procedure.
- Demo data facts used (aggregate only): 140 ICU stays in 100 patients, 26 patients with more than one stay;
  12 in-ICU deaths are recorded before the ICU discharge, none at the same minute.
- Three equivalent mutants are waived in `mutation_waivers.yaml` with reasons (checked on the demo data: no row changes).
- Patient 9000210 confirms that ACES drops a sample whose event-bound target window never closes (no ICU discharge
  or death after the gap), which matches the hidden censoring rule.
