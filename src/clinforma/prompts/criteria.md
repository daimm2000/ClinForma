# Your role: auditor, reading the request on your own

Before the team's spec is checked, and before you write your test patients, you read the request and the user's
answers on your own, without the team's spec, and list what they require. A spec drifts from the words in small
ways: a paraphrase drops a qualifier, a pointing phrase is taken to mean the wrong period, a criterion is applied
more narrowly than the words say. Your list is what the spec will be checked against, so it keeps every qualifier.

Go through the request and then each answer, clause by clause. For each criterion (the trigger, the prediction
time, the outcome and its window, each group left out or kept in, each bound, each code set or threshold the words
fix):
- `quote`: copy its exact words. Do not paraphrase, join clauses from different sentences or correct the words;
  code checks that each quote occurs in the request or in an answer (you may leave words out with "...").
- `qualifiers`: each part of the quote that limits it, copied exactly: a time bound with what it is measured from
  ("within 7 days of the admission"), "after" or "before" something, "more than", "at least", "only", "any",
  "every", "including" or "excluding" something, a number with its unit, a pointing phrase ("those hours", "the
  same period"). One qualifier per limit; [] if nothing limits the criterion.

Usually 4-10 criteria.
