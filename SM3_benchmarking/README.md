# SM3 Text-to-Query: SQL benchmark reproduction

This folder documents a reproducible evaluation of the public [SM3 Text-to-Query](https://github.com/jofulab/SM3-Text-to-Query) benchmark on synthetic Synthea data. The run uses the SQL task, a local PostgreSQL database in Google Colab, the 2,000-question public development split, and the repository's existing GPT-3.5-Turbo-0125 few-shot predictions.

**Scope:** This is a reproduction of the benchmark's evaluation pipeline using previously generated model outputs. It does **not** make new LLM inference calls, test the private test split, or measure ClinForma's ACES/MEDS task-generation system. The percentages below must not be reported as ClinForma accuracy.

## Results

| Prediction source | Correct / 2,000 | Execution accuracy | Predicted queries with execution errors |
| --- | ---: | ---: | ---: |
| GPT-3.5-Turbo-0125, few-shot, no schema | 264 / 2,000 | 13.20% | 204 |
| GPT-3.5-Turbo-0125, few-shot, with schema | 1,252 / 2,000 | 62.60% | 95 |

Providing the schema changed 1,021 questions from incorrect to correct and 33 from correct to incorrect, a net increase of 988 correct answers (49.4 percentage points). A setup sanity check using the reference SQL as the prediction passed on 20/20 questions.

These numbers come from the current repository evaluator, which compares unordered result-row multisets after executing the predicted and reference SQL on the same database. The paper used a different, string-based comparison; these scores should not be presented as an exact reproduction of the paper's published metrics.

## Reproduce in Colab

1. Open [`SM3_Text_to_Query_Benchmark.ipynb`](SM3_Text_to_Query_Benchmark.ipynb) in Google Colab, or use the [working Colab notebook](https://colab.research.google.com/drive/1UnRn1YyDxSDGLxmYQ6XEdcfdeIfgNeti).
2. Connect a fresh Python runtime and run the cells in order. The notebook clones SM3, installs PostgreSQL and Python dependencies, loads the public Synthea data, checks the database setup, and runs the SQL evaluator.
3. Read the final result cells. The notebook writes `/content/SM3_SQL_dev_comparison.csv`, with the question, reference SQL, both predicted SQL strings, correctness flags, and execution errors for each development question. Download this file from Colab's Files panel if a local copy is needed; Colab runtime storage is temporary.

The 200-question smoke test uses the **first 200 rows of `data/train_dev/dev.csv`**. SM3's `sample_dev.csv` is a different sample and should not be used to label that test.

## Inputs and provenance

- Dataset: SM3's public Synthea synthetic patient data, loaded with `src/setup_dbs/postgres/setup-postgres.py`.
- Questions and gold SQL: `data/train_dev/dev.csv` in the SM3 repository.
- Existing predictions: `data/results/sql/EXP1/dev/dev_sql_prompt_0schema_fewshots_gpt-3.5-turbo-0125.csv` and `dev_sql_prompt_schema_fewshots_gpt-3.5-turbo-0125.csv` in the same directory.
- Scorer: `src/evaluation/evaluate.py --language sql` from the SM3 repository.

ClinForma's own evaluation is a separate task: ClinForma produces ACES configurations over MEDS event streams, whereas SM3 asks for SQL queries. A direct ClinForma score on SM3 would require a defined task and output adapter.
