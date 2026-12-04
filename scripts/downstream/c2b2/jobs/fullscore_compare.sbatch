#!/bin/bash
#SBATCH --job-name=cf-fs-compare
#SBATCH --account=mm6677_gp
#SBATCH --partition=cpu
#SBATCH --cpus-per-task=4
#SBATCH --mem=32G
#SBATCH --time=04:00:00
#SBATCH --kill-on-invalid-dep=yes
#SBATCH --output=/groups/mm6677_gp/hg2817/clinforma/logs/private/slurm-%x-%j.out
# Full-data scoring step 3 (scripts/downstream/README.md, "Full-data scoring"): every config against its task's
# reference, from the rows of step 2; writes the scores file (aggregates only, small counts as "1-9"). Submit it when
# every array task of step 2 has a status file with "ok": true, or with --dependency=afterok:<array job id>; else
# first wait until `squeue -j <array job id>` lists no task of the array. Under afterok, an array task that fails
# (OUT_OF_MEMORY or TIMEOUT, say) makes Slurm cancel this job (--kill-on-invalid-dep=yes) instead of leaving it
# pending for ever; then wait the same way and submit it without --dependency. Raw output goes to the private log;
# guard.py writes the status file. An older scores file is moved aside (full_scores.before-<time>.json) when compare
# starts, so a file at SCORES is always the last compare's.
#   sbatch --export=ALL,NAME=<batch>,EXPORT_DIR=<folder with configs/ and manifest.json>,MEDS_ROOT=<MEDS root> \
#          $C/code/current/scripts/downstream/c2b2/jobs/fullscore_compare.sbatch
# MEDS_ROOT: the same dataset as step 2. The scores file: $C/results/fullscore/<NAME>/full_scores.json (SCORES=...).
# Exit code 3: the labels job stopped for memory, time or the file system for some configs that the repeat has not
# labelled (analysis plan §9); the scores file is partial (they are pending, never equal: not a result), and the
# repeat's exact lines are in <scores file without .json>.repeat.sh: run that file once (bash). It submits step 2
# again for those configs and then this job with ATTEMPT=2 (compare --attempt 2).
# Exit code 2 (a refusal) or 3: the reason is in $STATUS/<status name>.error.txt (counts, folders and config shas only).
# FS_WORK=<folder> replaces the work folder, as in step 2. Beyond analysis plan §9 (with a warning, and recorded in
# the scores file): ATTEMPT=3 or more after a further try; STOPPED_TWICE_PENDING=1 leaves the configs that stopped
# twice pending (a partial scores file) instead of counting them as not running.
set -euo pipefail
source /groups/mm6677_gp/hg2817/clinforma/code/current/scripts/downstream/c2b2/env.sh
: "${NAME:?set NAME}" "${EXPORT_DIR:?set EXPORT_DIR}" "${MEDS_ROOT:?set MEDS_ROOT}"
OUT="${FS_WORK:-$WORK/fullscore-$(basename "$MEDS_ROOT")}"
SCORES="${SCORES:-$C/results/fullscore/$NAME/full_scores.json}"
REPEAT="${SCORES%.json}.repeat.sh"                 # fullscore.repeat_path: written with partial scores (exit code 3)
JOB_NAME="fullscore-compare-$NAME-$SLURM_JOB_ID"
EXTRA_ARGS=()
if [[ "${STOPPED_TWICE_PENDING:-0}" == 1 ]]; then  # beyond analysis plan §9: asked for, warned about, recorded
  EXTRA_ARGS=(--stopped-twice-pending)
fi
mkdir -p "$(dirname "$SCORES")"
"$VENVS/cf/bin/python" "$CODE/scripts/downstream/c2b2/guard.py" --name "$JOB_NAME" \
  --expect "$SCORES" --expect "$REPEAT" --expect "$STATUS/$JOB_NAME.error.txt" -- \
  "$VENVS/cf/bin/python" -m clinforma.eval.fullscore compare --meds-root "$MEDS_ROOT" --export "$EXPORT_DIR" \
  --work "$OUT" --out "$SCORES" --attempt "${ATTEMPT:-1}" --name "$NAME" --error-file "$STATUS/$JOB_NAME.error.txt" \
  ${EXTRA_ARGS[@]+"${EXTRA_ARGS[@]}"}
