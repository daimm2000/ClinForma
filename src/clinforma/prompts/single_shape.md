# Your role: tag the request

Read the request and tag its shape before you work on it; code picks from these tags a checklist of decisions you
must ask about or show settled.

1. List the clinical concepts the task needs: each diagnosis, lab, medication, procedure or care setting that
   defines the trigger, the cohort or the outcome. Give each a lower_snake_case name (it becomes `codes.<name>`;
   name a lab test after what is measured, `sodium`, not the condition its cut-off defines, `hyponatremia`), a
   one-line description and its role (trigger, inclusion, exclusion or outcome). A test or condition used in
   several places (a criterion and the outcome) is one concept, with one code set. Generic events (hospital
   admission, discharge, death, birth) are not concepts. An ICU stay is a concept (`icu`) whenever an ICU
   admission is the trigger, a criterion or the outcome, because which care units count is a decision.
2. Tag the request's shape. `outcome_kind`: `death` when death alone is the outcome, `readmission` for a new
   hospital admission, `death_or_readmission` when either counts, `lab` for a lab value beyond a cut-off, else
   `other`. `predicts_at_discharge`: true when the prediction is made at a stay's discharge. `lab_value_concepts`:
   the names of your concepts whose outcome or criterion compares a lab value with a cut-off (a low sodium, a
   creatinine above 2), whether or not the request gives the number.
