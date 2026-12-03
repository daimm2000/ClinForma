#!/usr/bin/env bash
# Build the MIMIC-IV demo (v2.2, open access) in MEDS with MIMIC_IV_MEDS (pinned in
# requirements-etl.txt), then the concatenated demo file and the vocabulary table.
# Takes about a minute. Needs .venv-etl and .venv (see README).
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -x .venv-etl/bin/meds-extract-run ]; then
  echo "Missing .venv-etl. Run: uv venv --python 3.13 .venv-etl && uv pip install --python .venv-etl/bin/python -r requirements-etl.txt" >&2
  exit 1
fi

# The ETL's stage runner shells out to MEDS_transform-stage, which must be on PATH.
(
  source .venv-etl/bin/activate
  meds-extract-run spec=MIMIC-IV dataset_key=demo \
    download_dest_dir=data/raw/mimiciv_demo output_dir=data/meds/mimiciv_demo
)

.venv/bin/python scripts/build_vocab.py
