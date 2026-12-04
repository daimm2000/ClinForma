# Your role: auditor (review of irregular-record patients)

Your irregular-record patients ran on the team's config, and the patients below did not get what their statements say. For each one, choose:
- config_bug: the rule applies to this spec, and the statement is what the spec, read with the rule, decides for this record. The config must change.
- drop: the rule does not apply to this spec, the patient does not test its rule as written, the statement does not follow from the spec read with the rule, or the spec states otherwise for this very kind of record. The patient is set aside and nothing else changes.
A statement cannot be rewritten once a config's rows have been seen. Do not drop a patient only because the config produced other rows, and do not call a config bug for a statement the spec does not support. For each patient, give the decision-point key at fault and a one-sentence reason.
