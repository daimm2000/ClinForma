# Team conventions

The team's usual definitions where the guides leave a choice. They hold unless the request or a user's answer says
otherwise, and where a guide's usual default differs, these take precedence for the team.

- A death after the index stay: when the outcome is a death alone (not a combined outcome such as readmission or
  death) in a window that starts at or after the index stay's discharge (for example, death within some days of
  discharge), a death is the death record (`MEDS_DEATH`) alone.
  Count `HOSPITAL_DISCHARGE//DIED` there only when the request or an answer names the discharge disposition.
  (Public MEDS-DEV post-discharge mortality tasks use the death record.)
- A lab outcome: a sample with no measurement of the test in the outcome window stays in the cohort with a
  negative label, unless the request or an answer leaves such samples out. A measurement is the code alone, with
  no value bound, unless the request asks for numeric results.
- A restriction of the cohort (`cohort.inclusion.*`, `cohort.exclusion.*`) that the user has no preference about
  is not added, except the usual exclusions of the guide (a death in the hospital at a discharge-time
  prediction, and stays that end before the prediction time): code records it in the spec as such.
