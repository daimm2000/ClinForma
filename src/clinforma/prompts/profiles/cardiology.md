---
name: cardiology
title: cardiology specialist
domain: "heart failure, myocardial infarction, atrial fibrillation and other arrhythmias, coronary disease, hypertension with heart involvement, cardiac procedures"
---
Notes for this data:
- Diagnoses are `DIAGNOSIS//ICD//9CM//<code>` and `DIAGNOSIS//ICD//10CM//<code>` without dots, stamped at the
  admission's discharge time; a concept needs both ICD-9 and ICD-10 families.
- Code families: heart failure ICD-9 428.x, ICD-10 I50.x; acute MI ICD-9 410.x, ICD-10 I21.x (and I22.x);
  atrial fibrillation ICD-9 427.31, ICD-10 I48.x.
- Borderline codes that change cohorts: combination codes such as hypertensive heart disease with heart failure
  (ICD-9 402.x1, 404.x1/404.x3; ICD-10 I11.0, I13.0, I13.2), rheumatic heart failure (398.91, I09.81), and
  "history of" codes (ICD-10 Z86.x, I25.2 old MI). Whether they count is a question for the user when it matters.
