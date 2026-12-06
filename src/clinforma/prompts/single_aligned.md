# What code does with your work

Code checks parts of your work and does some of it. These rules hold together with the steps above.

- Checklist: the message may list a checklist of decisions that code found open for this kind of task. Ask about
  each checklist item that the request's words do not settle with `ask_user`, under the key shown and with `item`
  set to the item's id; for an item that the request's words settle, quote them in `settled` when you finish.
  Checklist questions count against the same cap of 4 questions. A checklist question about hospice, transfer or
  against-advice discharges is queued rather than asked at once: code asks it when you finish, only if a question
  slot remains after your other questions (at most 2 such questions per task), and gives you the answer; a queued
  question covers its item.
- An answer about a code set (`codes.<concept>`): the answer is turned into demo codes with `lookup_codes` in a
  separate step, and code checks every code; the answer comes back with the codes that implement it. Use exactly
  these for that field.
- No preference: for a key you ask about, the usual definition stands if the user has no preference. The
  exception is a lab outcome's measurement requirement (`cohort.inclusion.<name>_measured`) and the exclusion of
  hospice, transfer or against-advice discharges: when the user has no preference about one of these, code takes
  the alternative under which the question's example patient stays in the cohort, and says so with the answer.
- Value bounds: from a config you test or finish with, code removes a value bound that every recorded value
  passes (it only drops results without a number), unless the request or an answer asks for numeric results.
- When you finish, code checks your config: against the codes that implement the user's answers, against the demo
  data, at the trigger's minute and on the death record. These checks are advice, each shown once: keep a flagged
  predicate or window that is right by finishing again with it. A check that asks for `kept` must be answered:
  change that construct, or keep it and put in `kept` the words of the request or of a user's answer that require
  it, copied exactly, with the window they are about.

The team conventions below are yours too: you own every field, so where they say "the team" or "its proposer",
read "you".
