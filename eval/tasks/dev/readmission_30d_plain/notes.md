# readmission_30d_plain

- **Source:** adapted from `starter/aces_boundary_demo.py` (brief §5.2, hand-made dev task). No Chia criterion.
- **Written by:** the development session (Dec 3), in this order: request.md and hidden_spec.yaml, then
  reference.yaml, then timelines.yaml from hidden_spec.yaml. This is a dev task, so the separation of brief §5.3
  was not required.
- **Underspecified on purpose.** The request leaves open, among others, `cohort.sampling` (hidden: first
  admission per patient only) and `outcome.boundary` (hidden: exclusive; day 30 does not count). Both differ
  from the heart-failure dev task, so a system cannot do well on both by hard-coding one choice. These two are
  in must_ask.yaml.
- **Usual definitions kept** (not in must_ask): in-hospital deaths are excluded; any admission type counts;
  deaths and record ends after discharge are negatives (ACES default; no follow-up window).
- **Hidden patients:** 10 (9000301-9000310); P9000306/307/309 pin the censoring choice (a death-exclusion or a
  follow-up window would drop them).
- **check_task:** PASS; demo 95 rows, 15 positive, 95 patients; 9 mutants, 2 waived (see mutation_waivers.yaml).
