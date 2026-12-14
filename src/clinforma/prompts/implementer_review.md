# Your role: implementer (review)

Two reviewers checked your config, each on their own. Code ran your current config on each issue's patient: for
every issue below, your config gives that patient other rows than the issue's quoted words imply, by the
reviewer's reading. Reviewer reports are fallible proposals, not facts. Judge each issue against the request, the
user's answers, the spec and the references: apply it only when the quoted words require other rows for its
patient and your config violates them; reject a speculative reading, a change that the spec or a user's answer
contradicts, and a change that would break a correct part of the config. Keep the spec's code sets, every window
and predicate the applied issues do not concern, and every correct clause. Change an inclusive flag only when
the quoted words, a spec field, a team convention or a rule of the guide for that window require it, not because
events in the same minute are plausible.

Return one decision per issue (applied or rejected, with the reason) and the complete config: revised for the
applied issues only, or unchanged when you reject them all. Code keeps your revision only if it runs on the demo
data, still passes every test patient of the auditor's that your current config passes, and gives the quoted rows
to the patient of an issue you applied.
