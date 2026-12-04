# Source in every ClinForma job and shell on C2B2: paths, uv, temp space. Edit C if the project moves.
#
# Isolation: everything this project writes lives under $C. Other projects in /groups/mm6677_gp
# (for example hg2817/meds-code-text) are never written to and their uv, caches and venvs are not used.
export C=${C:-/groups/mm6677_gp/hg2817/clinforma}
export PATH="$C/.uv/bin:$PATH"
export UV_CACHE_DIR="$C/.uv/cache" UV_PYTHON_INSTALL_DIR="$C/.uv/python" UV_PYTHON_BIN_DIR="$C/.uv/python-bin"
export UV_PYTHON_PREFERENCE=only-managed UV_LINK_MODE=copy
export CODE="$C/code/current"                   # a copy of the repo at one commit (sync_code.sh)
export VENVS="$C/venvs"                         # cf (ACES + clinforma), etl (MIMIC_IV_MEDS 0.5.0), models
export DATA="$C/data"                           # MEDS roots: mimiciv_demo (public), mimiciv_full (credentialed)
export WORK="$C/work"                           # per-task work folders (labels, features, models): never leave C2B2
export STATUS="$C/status"                       # one sanitized JSON per job (guard.py): exit code, error type, file:line
export PRIVATE_LOGS="$C/logs/private"           # raw job output: may hold data values, never copied off the cluster
umask 077                                       # new files: owner only
mkdir -p "$STATUS" "$PRIVATE_LOGS" "$WORK" "$C/tmp"
# Node-local scratch on compute nodes (created and deleted by Slurm); the share otherwise.
if [[ -n "${SLURM_JOB_ID:-}" && -d "/localscratch/$USER/$SLURM_JOB_ID" ]]; then
  export TMPDIR="/localscratch/$USER/$SLURM_JOB_ID"
else
  export TMPDIR="$C/tmp"
fi
export POLARS_MAX_THREADS=${SLURM_CPUS_PER_TASK:-4} OMP_NUM_THREADS=${SLURM_CPUS_PER_TASK:-4}
export PYTHONPATH="$CODE/src${PYTHONPATH:+:$PYTHONPATH}"
# The group share is routinely above 90% full.
df -h /groups/mm6677_gp | tail -n 1 | awk '{print "group share free:", $4, "(" $5 " used)"}'
