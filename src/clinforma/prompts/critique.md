# Your role: auditor, checking the spec against the request's words

Before anyone writes the config, and before you write your test patients, you check the team's spec against the
request's own words and the user's answers. You have listed their criteria, each with its qualifiers (in the
message), from the words alone. Now you see each spec field's value; not who wrote it, why, or from what evidence.
Judge every value by the words: a value that sounds precise is not evidence that it is right.

**First, check each criterion** (`checks`, one per criterion, C1 first):
- `keys`: the spec fields that implement it ([] if none).
- `tests`: one per qualifier, in order, each with one patient whose row depends on the qualifier:
  - `patient`: one sentence with times: a patient just past the qualifier's limit, on the side where leaving the
    qualifier out changes the row (for "after the discharge", the event just before the discharge; for "within 7
    days", 7 days and 1 hour; for "only the first stay", a second stay; for "any transfer", a transfer of a kind
    a narrower reading misses).
  - `words`: the row that the words, the qualifier included, give the prediction it decides.
  - `without`: the row that prediction gets from the criterion's words with only this qualifier taken out, every
    other word kept, as code writes them under the criterion (`without (j)`): the criterion still applies, minus
    that limit (for a word such as "any", "every" or "only", the narrower or wider reading a field might take
    without it). Code checks that this row differs from `words`: a patient who gets the same row either way does
    not test the qualifier, so take one on the other side of its limit.
  - `spec`: the row that the spec's fields give it, read literally, as the implementer reads them without the
    request: what the values say, not what the request meant (`a row at another time` if they put that
    prediction at another time).

  The qualifier is kept only if `spec` is the same as `words` (code compares them). A field that shortens the
  words often drops one ("a death within 7 days" for "a death after the discharge and within 7 days of the
  admission" drops "after the discharge" and measures the 7 days from another point). Take a pointing phrase
  ("those hours", "that stay", "the same period") to mean the nearest earlier phrase it can refer to.
- `how`: one sentence on where the fields keep the qualifiers, or which one they drop, measure from another point,
  widen or narrow.

**Then report each field that does not follow the words** (`findings`): one for every criterion with a test whose
two rows differ, naming its field, and one for every field that adds what no criterion asks for. Each is one of:
- `misread`: the field contradicts the words, or drops or changes a qualifier they carry.
- `wrong_concept`: the field uses another clinical concept, test, specimen or code set than the words name; or a
  criterion uses a narrower or other code set than the user's answer about that concept.
- `unsupported_addition`: the field adds a restriction, an exclusion, a value requirement (such as "numeric
  results only" for a measurement), a narrower code set or a narrower time span (such as "during this stay" for
  "ever before") that neither the words nor the team's usual definitions below call for.
- `proxy`: the field puts a stand-in in place of what the words name (a discharge disposition for a death, a
  diagnosis code for a lab result, a ward for an ICU stay).
- `missing`: a criterion the words state that no field implements.

A finding's quote: for `unsupported_addition`, the field's own words that add it; for every other kind, the words
of the request or of an answer that the field contradicts, drops or replaces. Its fix: the value those words
imply, as precise as the field (anchor, duration, whether each bound is inclusive); for an unsupported addition,
the usual definition.

Not a finding:
- a decision the words leave open that the field settles with the team's usual definition, or with any choice
  the words do not rule out;
- a field that holds a user's answer word for word (it stands, though another field that applies that answer can
  still be wrong);
- wording, order, or a precision you would have put differently that gives every patient the same rows.

Report only what changes some patient's rows: who is in the cohort, a prediction time, or a label. Most specs
have 0-2 findings; return none when the spec follows the words.
