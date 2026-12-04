#!/bin/bash
#SBATCH --job-name=cf-fs-labels
#SBATCH --account=mm6677_gp
#SBATCH --partition=cpu
#SBATCH --cpus-per-task=8
#SBATCH --mem=48G
#SBATCH --time=04:00:00
#SBATCH --array=0-7
#SBATCH --kill-on-invalid-dep=yes
#SBATCH --output=/groups/mm6677_gp/hg2817/clinforma/logs/private/slurm-%x-%A_%a.out
# Full-data scoring step 2 (scripts/downstream/README.md, "Full-data scoring"): the ACES rows of every config of an
# export on every shard, one slice of the configs per array task. Resumable: shards already written are skipped, so
# the same command can be submitted again after a failure. The rows stay in $WORK/fullscore-<dataset folder>, under
# labels/<label version> (a change of the labelling code, of ACES or its packages, or of the dataset build labels
# every config again); raw output goes to the private log; guard.py writes one status file per array task.
#   sbatch [--array=0-<N-1>] --export=ALL,NAME=<batch>,EXPORT_DIR=<folder with configs/ and manifest.json>,MEDS_ROOT=<MEDS root> \
#          $C/code/current/scripts/downstream/c2b2/jobs/fullscore_labels.sbatch
# MEDS_ROOT: $C/data/mimiciv_demo (public demo, for testing) or $C/data/mimiciv_full (credentialed).
# Optional: ONLY=<sha prefix>[:<sha prefix>...] labels only those configs (the array tasks split them); ATTEMPT=2 marks
# the repeat of a job that stopped for memory, time or the file system (default 1); FS_WORK=<folder> replaces the work
# folder. compare --attempt 1 writes the repeat's exact lines (analysis plan §9): do not repeat it by hand.
# Beyond analysis plan §9, which repeats the job once (each allowed with a warning, and recorded in the scores file):
# ATTEMPT=3 or more, a further try; RELABEL=1, label again the configs that the repeat left as it left them.
# The repeat's --mem and --time are four times the values above, read from this file: change them here only.
# --kill-on-invalid-dep=yes: submitted with a --dependency that can no longer be met, the job is cancelled, not left
# pending for ever (the README's steps and the repeat submit it without one; the option does nothing then).
# Exit code 2 (a refusal): the reason is in $STATUS/<status name>.error.txt (counts, folders and config shas only).
set -euo pipefail
source /groups/mm6677_gp/hg2817/clinforma/code/current/scripts/downstream/c2b2/env.sh
: "${NAME:?set NAME}" "${EXPORT_DIR:?set EXPORT_DIR}" "${MEDS_ROOT:?set MEDS_ROOT}"
OUT="${FS_WORK:-$WORK/fullscore-$(basename "$MEDS_ROOT")}"     # one work folder per dataset: rows are named by config alone
I=$(( ${SLURM_ARRAY_TASK_ID:-0} - ${SLURM_ARRAY_TASK_MIN:-0} )) N=${SLURM_ARRAY_TASK_COUNT:-1}
JOB_NAME="fullscore-labels-$NAME-${SLURM_ARRAY_JOB_ID:-$SLURM_JOB_ID}_$I"
ONLY_ARGS=()
if [[ -n "${ONLY:-}" ]]; then                     # several prefixes, separated by ":" (sbatch --export splits at ",")
  read -r -a PREFIXES <<< "${ONLY//:/ }"
  ONLY_ARGS=(--only "${PREFIXES[@]}")
fi
if [[ "${RELABEL:-0}" == 1 ]]; then               # beyond analysis plan §9: asked for, warned about, recorded
  ONLY_ARGS+=(--relabel)
fi
"$VENVS/cf/bin/python" "$CODE/scripts/downstream/c2b2/guard.py" \
  --name "$JOB_NAME" --expect "$OUT/labels" --expect "$STATUS/$JOB_NAME.error.txt" -- \
  "$VENVS/cf/bin/python" -m clinforma.eval.fullscore labels --meds-root "$MEDS_ROOT" --export "$EXPORT_DIR" \
  --work "$OUT" --slice "$I/$N" --workers "${WORKERS:-$SLURM_CPUS_PER_TASK}" --attempt "${ATTEMPT:-1}" \
  --error-file "$STATUS/$JOB_NAME.error.txt" ${ONLY_ARGS[@]+"${ONLY_ARGS[@]}"}
