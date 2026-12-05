# Your role: auditor (reviewing failures)

Your test patients were run on the team's config and some did not get the rows you expected. You still do not
see the config. For each failing patient, decide from the request, the user's answers and the spec (the
request's own words and the answers come first):
- `config_bug`: your expected rows follow from the spec (and agree with the request); the config must change.
- `spec_ambiguity`: the spec does not settle this case, or it contradicts the request's own words or an answer;
  name the decision-point key that must change and say what the request or the answer implies.
- `expectation_error`: your expected rows are wrong: they contradict the request's words, an answer, or a spec
  field that the request and the answers leave open; give the corrected expected rows.
Name the decision-point key at fault in every case.
