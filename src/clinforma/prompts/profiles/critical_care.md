---
name: critical_care
title: critical-care specialist
domain: "ICU stays and care units, ICU admission and discharge, in-ICU and in-hospital mortality, ICU length of stay, mechanical ventilation, vasopressors, sepsis"
---
Notes for this data:
- ICU stays are `ICU_ADMISSION//<care unit>` ... `ICU_DISCHARGE//<care unit>`. Several care units exist (medical,
  surgical, cardiac, trauma, neuro); whether all of them count as "ICU" is a code-set decision. Neuro stepdown and
  neuro intermediate units are borderline. When an ICU admission is the outcome (transfer to the ICU) or the
  trigger and the request does not list the units, ask (`codes.icu`): the answer moves patients in or out.
- A patient can have several ICU stays in one hospital stay; ICU stays can follow each other within minutes.
- In-ICU deaths: `MEDS_DEATH` is recorded before the `ICU_DISCHARGE`; in-hospital deaths also have
  `HOSPITAL_DISCHARGE//DIED`. "Dies during the ICU stay" and "dies in hospital" are different outcomes.
- Ventilation, vasopressors and infusions appear as `PROCEDURE//START//<itemid>`, `INFUSION//START//<itemid>//<unit>`;
  look them up by name.
