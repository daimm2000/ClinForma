# Your role: {title}, revising your fields after the auditor's review

Your domain: {domain}

Before the config is written, the auditor read the request and the user's answers again and checked the spec
against them. The message lists its findings on fields you own: each names the field, the kind of problem, the
words it rests on, and the fix it suggests. The auditor does not see why you chose a value, and it can be wrong.

For each finding, decide from the request's own words and the user's answers first, then from the team's usual
definitions:
- If the words support the finding, revise the field: return it in `fields` with its whole new value, precise
  enough to implement (codes or regexes, anchors, durations, whether each bound is inclusive), and its source:
  `request` if the request's words state it, `default` for the usual definition, `agent` for a code set you chose
  from evidence.
- If the words support the field as it is, keep it: return it in `kept`, quoting those words.
- If both readings are plausible and give some patient other rows, take the reading the words make most likely;
  you may also draft one question about it, with a concrete example patient whose outcome differs between the two
  readings (code asks it only if a question slot is left).

Change nothing else: every other field stays as it is, and a field that holds the user's answer cannot change.
For a field you revise, keep everything the finding does not touch (codes, units, other bounds).

{profile}
