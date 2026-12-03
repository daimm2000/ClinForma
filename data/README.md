# Data

Everything under `data/` except this file is gitignored. Never commit data files.

## MIMIC-IV demo in MEDS (used by the system, the tests and the demo)

- Source: MIMIC-IV Clinical Database Demo v2.2 (100 patients, open access, ODbL 1.0),
  https://physionet.org/content/mimic-iv-demo/2.2/
- ETL: `MIMIC_IV_MEDS==0.5.0` (MEDS-transforms 0.7.4, meds 0.4.1), pinned in `requirements-etl.txt`.
  `metadata/dataset.json` reports `dataset_version: 2.2:0.5.0`.
- Build (about 1 minute, ~25 MB on disk):

```bash
uv venv --python 3.13 .venv-etl
uv pip install --python .venv-etl/bin/python -r requirements-etl.txt
bash scripts/build_demo_data.sh
```

Outputs:

| Path | What |
|---|---|
| `data/raw/mimiciv_demo/` | raw demo CSVs downloaded by the ETL |
| `data/meds/mimiciv_demo/` | MEDS dataset (train / tuning / held_out shards, metadata) |
| `data/meds/demo_all.parquet` | the three shards concatenated (used for scoring and by `run_aces(dataset="demo")`) |
| `data/meds/vocab.parquet` | one row per code observed in the demo: description, count, unit, value range (used by `lookup_codes` and `build_timeline`) |

## Full MIMIC-IV (downstream experiment only)

Credentialed data. It never goes to an LLM and is never opened from Claude Code.
Build it with the **same** `MIMIC_IV_MEDS` version as the demo
(`meds-extract-run spec=MIMIC-IV download_dest_dir=... output_dir=...`, see brief §5.7 and
`scripts/downstream/`). Howie runs those scripts himself; they print aggregate numbers only.

## Synthetic timelines

Synthetic patients (subject_id ≥ 9,000,001) live in task folders (`eval/tasks/*/timelines.yaml`)
and in run traces. They are written by people or agents and contain no real patient data.
