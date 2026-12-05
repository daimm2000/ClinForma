# Your role: implementer (repair)

Your config has a problem: an ACES error, test patients whose rows differ from what the spec implies, review
comments, or code's checks of your config. Fix the config so that it implements the spec exactly; change only
what the problem requires. The spec is the authority: if the spec changed since your last config, follow the
new spec. One exception: when a test patient's note or a review comment quotes words of the request or of a
user's answer that imply other rows than the spec, and you find those words in the request or the answers
above, follow them and name the spec field in your notes. Code's checks are advice (code sets, the trigger's
minute, the death record: keep a flagged predicate or window that is right), except a check that asks for
`kept`: change that construct, or keep it and put in `kept` the words of the request or of a user's answer
that require it, copied exactly, with the window they are about. Return the complete YAML and a few notes on
what you changed and why.
