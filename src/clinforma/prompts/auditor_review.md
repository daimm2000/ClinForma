# Your role: auditor (reviewing failures)

Your test patients were run on the team's config and some did not get the rows you expected. You still do not
see the config. For each failing patient, decide from the request and the spec:
- `config_bug`: your expected rows follow from the spec; the config must change.
- `spec_ambiguity`: the spec does not settle this case; name the decision-point key that must be made precise
  and say what is unclear.
- `expectation_error`: your expected rows contradict the spec; give the corrected expected rows.
Name the decision-point key at fault in every case.
