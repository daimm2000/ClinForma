#!/bin/bash
#SBATCH --job-name=cf-labels
#SBATCH --account=mm6677_gp
#SBATCH --partition=cpu
#SBATCH --cpus-per-task=8
#SBATCH --mem=48G
#SBATCH --time=04:00:00
#SBATCH --output=/groups/mm6677_gp/hg2817/clinforma/logs/private/slurm-%x-%j.out
# Downstream step 2 (scripts/downstream/README.md): ACES labels for every definition of one task, shard by shard,
# then the per-definition label summary. Raw output goes to the private log; guard.py writes the status file.
#   sbatch --export=ALL,NAME=<task id>,TASK_DIR=<folder with configs/ and manifest.json>,MEDS_ROOT=<MEDS root> \
#          $C/code/current/scripts/downstream/c2b2/jobs/labels.sbatch
# MEDS_ROOT: $C/data/mimiciv_demo (public demo, for testing) or $C/data/mimiciv_full (credentialed).
set -euo pipefail
source /groups/mm6677_gp/hg2817/clinforma/code/current/scripts/downstream/c2b2/env.sh
: "${NAME:?set NAME}" "${TASK_DIR:?set TASK_DIR}" "${MEDS_ROOT:?set MEDS_ROOT}"
OUT="$WORK/$NAME"
"$VENVS/cf/bin/python" "$CODE/scripts/downstream/c2b2/guard.py" --name "labels-$NAME-$SLURM_JOB_ID" \
  --expect "$OUT/raw" --expect "$OUT/tasks" --expect "$OUT/labels_summary.csv" -- \
  "$VENVS/cf/bin/python" -m clinforma.downstream labels --meds-root "$MEDS_ROOT" --task-dir "$TASK_DIR" \
  --work "$OUT" --workers "${WORKERS:-$SLURM_CPUS_PER_TASK}"
