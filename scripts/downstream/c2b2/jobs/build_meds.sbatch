#!/bin/bash
#SBATCH --job-name=cf-build-meds
#SBATCH --account=mm6677_gp
#SBATCH --partition=cpu
#SBATCH --cpus-per-task=48
#SBATCH --mem=256G
#SBATCH --time=12:00:00
#SBATCH --output=/groups/mm6677_gp/hg2817/clinforma/logs/private/slurm-%x-%j.out
# Build a MEDS dataset from raw MIMIC-IV files that are already on the cluster, with the ETL pinned in
# requirements-etl.txt (MIMIC_IV_MEDS 0.5.0, the version of the demo). Nothing is downloaded.
#   sbatch --export=ALL,NAME=mimiciv_full,RAW=$C/raw/mimiciv_3.1,KEY=dataset \
#          $C/code/current/scripts/downstream/c2b2/jobs/build_meds.sbatch
# NAME: the dataset folder under $C/data. RAW: holds hosp/, icu/ and the ten mapping files of the ETL's spec.
# KEY: dataset (full MIMIC-IV 3.1, credentialed) or demo (the public demo; use it to test this script).
# The pipeline's intermediate files go to the node's local disk when there is one, so the group share only
# receives the finished dataset. Raw output goes to the private log; guard.py writes the status files.
set -euo pipefail
mkdir -p "/localscratch/$USER/$SLURM_JOB_ID" 2>/dev/null || true
source /groups/mm6677_gp/hg2817/clinforma/code/current/scripts/downstream/c2b2/env.sh
: "${NAME:?set NAME}" "${RAW:?set RAW}" "${KEY:?set KEY}"
WORKERS=${WORKERS:-8}
export POLARS_MAX_THREADS=$(( SLURM_CPUS_PER_TASK / WORKERS > 1 ? SLURM_CPUS_PER_TASK / WORKERS : 1 ))
OUT="$DATA/$NAME"
BUILD="$TMPDIR/build-$NAME"
RUNNER="$TMPDIR/stage_runner.yaml"
printf 'parallelize:\n  n_workers: %s\n  launcher: joblib\n' "$WORKERS" > "$RUNNER"
df -h "$TMPDIR" | tail -n 1 | awk '{print "build disk free:", $4}'
if [[ -e "$OUT/metadata/dataset.json" ]]; then echo "refusing: $OUT already holds a dataset" >&2; exit 2; fi
source "$VENVS/etl/bin/activate"      # the stage runner shells out to MEDS_transform-stage, which must be on PATH
GUARD=("$VENVS/cf/bin/python" "$CODE/scripts/downstream/c2b2/guard.py")
"${GUARD[@]}" --name "build-$NAME-$SLURM_JOB_ID" --expect "$BUILD/data" --expect "$BUILD/metadata/dataset.json" \
  --expect "$BUILD/metadata/codes.parquet" -- \
  meds-extract-run spec=MIMIC-IV dataset_key="$KEY" do_download=false input_dir="$RAW" output_dir="$BUILD" \
  stage_runner_fp="$RUNNER"
mkdir -p "$OUT"
"${GUARD[@]}" --name "copy-$NAME-$SLURM_JOB_ID" --expect "$OUT/data" --expect "$OUT/metadata/dataset.json" -- \
  rsync -a "$BUILD/data" "$BUILD/metadata" "$OUT/"
"${GUARD[@]}" --name "summary-$NAME-$SLURM_JOB_ID" --expect "$STATUS/summary-$NAME.json" -- \
  "$VENVS/cf/bin/python" "$CODE/scripts/downstream/c2b2/meds_summary.py" "$OUT" \
  --compare "$DATA/mimiciv_demo" --out "$STATUS/summary-$NAME.json"
