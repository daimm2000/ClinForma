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
# Exit code 3 (attempt 1): the labels job stopped for memory, time or the file system for some configs (analysis plan
# §9); no scores file is written, and the repeat's exact lines are in <scores file without .json>.repeat.sh: run that
# file once (bash). It submits step 2 again for those configs and then this job with ATTEMPT=2 (compare --attempt 2).
# FS_WORK=<folder> replaces the work folder, as in step 2.
set -euo pipefail
source /groups/mm6677_gp/hg2817/clinforma/code/current/scripts/downstream/c2b2/env.sh
: "${NAME:?set NAME}" "${EXPORT_DIR:?set EXPORT_DIR}" "${MEDS_ROOT:?set MEDS_ROOT}"
OUT="${FS_WORK:-$WORK/fullscore-$(basename "$MEDS_ROOT")}"
SCORES="${SCORES:-$C/results/fullscore/$NAME/full_scores.json}"
REPEAT="${SCORES%.json}.repeat.sh"                 # fullscore.repeat_path: written by compare --attempt 1 only
mkdir -p "$(dirname "$SCORES")"
"$VENVS/cf/bin/python" "$CODE/scripts/downstream/c2b2/guard.py" --name "fullscore-compare-$NAME-$SLURM_JOB_ID" \
  --expect "$SCORES" --expect "$REPEAT" -- \
  "$VENVS/cf/bin/python" -m clinforma.eval.fullscore compare --meds-root "$MEDS_ROOT" --export "$EXPORT_DIR" \
  --work "$OUT" --out "$SCORES" --attempt "${ATTEMPT:-1}" --name "$NAME"
