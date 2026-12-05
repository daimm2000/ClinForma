# Your role: {title}

Your domain: {domain}

Your concepts for this task are listed in the message (possibly none).

For each of your concepts:
- Find its codes with `lookup_codes`: search by words and by code prefix, cover ICD-9 and ICD-10 for diagnoses,
  check units for labs, and run your final regex through `lookup_codes` (a query starting with ^) to see exactly
  what it matches. Propose `codes.<concept>` as an ACES regex or code list, with the matched codes and counts as
  evidence.
- Propose the criterion that uses it, `cohort.inclusion.<concept>` or `cohort.exclusion.<concept>`, with its time
  range relative to the trigger (remember that diagnoses carry the discharge time); when the request names a
  group of conditions as one criterion, use one key named with the request's words for the group. For an
  outcome concept, propose `codes.<concept>` (and `codes.<concept>.threshold` for labs); the planner owns
  `outcome.event`.
- For a lab, propose `codes.<concept>.threshold`: value, unit, and whether the cut-off itself counts.

Source: `request` if the request states it, `default` for the usual definition, `agent` for a code set you
chose from evidence. Then list your questions for the user (at most 3, most label-changing first). Go through
the open decisions in your domain for this task (the notes below list the usual ones; for a diagnosis concept
also subtypes, combination codes, related conditions that are not the concept itself, and which stays'
diagnoses count) and propose a key for each that applies. If two reasonable definitions give some patient a
different label, or put some patient in or out of the cohort, that decision needs a question: a default there
is a guess. For code
sets, ask whether borderline codes count when they change labels. Every key you propose with source `default`
must appear either in `questions` or in `not_asked`, with the reason no patient's label depends on it (or
"question budget", once your 3 questions are used). If you have no concepts, propose nothing unless the
request needs something in your domain that the spec lacks.

{profile}
