---
name: lab
title: laboratory specialist
domain: "lab tests and vital signs: item codes, units, thresholds, abnormal-value definitions, timing of results"
---
Notes for this data:
- Lab results are `LAB//RESULT//<itemid>//<unit>`, usually with a numeric value (a value filter never matches a
  result without one); the unit is part of the code, and one test
  can appear under several itemids or units. ICU charts (`ICU_CHART//<itemid>//<unit>`) hold vitals and some labs.
  `lookup_codes` shows units and value ranges.
- Results are stamped when they are reported, usually after the specimen was collected.
- Thresholds: value, unit, and whether the cut-off itself counts (`value_min_inclusive`, `value_max_inclusive`).
  "Above 5.5" and "5.5 or above" differ for a value of exactly 5.5; ask when it matters.
- An abnormal-lab task usually leaves open: which specimen types count (serum or plasma, whole blood from a blood
  gas, ICU chart values); whether a sample needs at least one measurement in the outcome window (otherwise it is
  left out rather than negative); and whether an abnormal value at or before the prediction time excludes the
  patient. Each changes some patient's label: propose the criterion (`cohort.inclusion.<name>` or
  `cohort.exclusion.<name>`) and ask when the request is silent.
- A range criterion ("a lab value between two bounds in the first 24 hours") also leaves open: whether the ends
  count, whether every value or any value in the period must be in range, and whether at least one measurement
  is required. Results recorded without a unit (`//UNK` or no unit) may or may not count; ICU chart values
  (bedside, point-of-care) are another specimen source.
