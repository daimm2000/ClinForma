#!/bin/bash
#SBATCH --job-name=cf-fs-compare
#SBATCH --account=mm6677_gp
#SBATCH --partition=cpu
#SBATCH --cpus-per-task=4
#SBATCH --mem=32G
#SBATCH --time=04:00:00
#SBATCH --output=/groups/mm6677_gp/hg2817/clinforma/logs/private/slurm-%x-%j.out
# Full-data scoring step 3 (scripts/downstream/README.md, "Full-data scoring"): every config against its task's
# reference, from the rows of step 2; writes the scores file (aggregates only, small counts as "1-9"). Submit it when
# every array task of step 2 has a status file with "ok": true, or with --dependency=afterok:<array job id>. Raw
# output goes to the private log; guard.py writes the status file.
#   sbatch --export=ALL,NAME=<batch>,EXPORT_DIR=<folder with configs/ and manifest.json>,MEDS_ROOT=<MEDS root> \
#          $C/code/current/scripts/downstream/c2b2/jobs/fullscore_compare.sbatch
# MEDS_ROOT: the same dataset as step 2. The scores file: $C/results/fullscore/<NAME>/full_scores.json (SCORES=...).
set -euo pipefail
source /groups/mm6677_gp/hg2817/clinforma/code/current/scripts/downstream/c2b2/env.sh
: "${NAME:?set NAME}" "${EXPORT_DIR:?set EXPORT_DIR}" "${MEDS_ROOT:?set MEDS_ROOT}"
OUT="$WORK/fullscore-$(basename "$MEDS_ROOT")"
SCORES="${SCORES:-$C/results/fullscore/$NAME/full_scores.json}"
mkdir -p "$(dirname "$SCORES")"
"$VENVS/cf/bin/python" "$CODE/scripts/downstream/c2b2/guard.py" --name "fullscore-compare-$NAME-$SLURM_JOB_ID" \
  --expect "$SCORES" -- \
  "$VENVS/cf/bin/python" -m clinforma.eval.fullscore compare --meds-root "$MEDS_ROOT" --export "$EXPORT_DIR" \
  --work "$OUT" --out "$SCORES"
