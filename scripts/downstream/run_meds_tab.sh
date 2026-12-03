#!/usr/bin/env bash
# MEDS-Tab (XGBoost) for every label folder written by `python -m clinforma.downstream labels` (brief §5.7).
#
#   bash scripts/downstream/run_meds_tab.sh <MEDS_ROOT> <WORK> [N_TRIALS]
#
# Runs in the MEDS-Tab venv (`.venv-tab`, see requirements-tab.txt; override with MEDS_TAB_BIN=<dir>).
# Code frequencies are computed once (on the training split); each definition <WORK>/tasks/<name>/ then gets its
# own tabularization in <WORK>/tab_<name>/ (features at its own prediction times; the folder is rebuilt on every
# run) and an Optuna sweep of N_TRIALS XGBoost models (default 10). meds-tab 0.4.3 writes the filtered code
# list to the path it reads by default, so the shared code list is passed as input_code_metadata_fp and
# do_overwrite is never set (it would delete that input first). The best trial by tuning AUC is in <WORK>/tab_<name>/model/<time>/sweep_results_summary.parquet;
# `python -m clinforma.downstream summarize --work <WORK>` reads it.
set -euo pipefail

if [ $# -lt 2 ]; then
  echo "usage: bash scripts/downstream/run_meds_tab.sh <MEDS_ROOT> <WORK> [N_TRIALS]" >&2
  exit 2
fi
MEDS_ROOT=$(cd "$1" && pwd)
WORK=$(cd "$2" && pwd)
N_TRIALS=${3:-10}
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
BIN=${MEDS_TAB_BIN:-$ROOT/.venv-tab/bin}

if [ ! -d "$WORK/tasks" ]; then
  echo "no label folders in $WORK/tasks: run 'python -m clinforma.downstream labels' first" >&2
  exit 1
fi

DESCRIBE="$WORK/describe"
if [ ! -f "$DESCRIBE/metadata/codes.parquet" ]; then
  echo "[describe] code frequencies on the training split"
  "$BIN/meds-tab-describe" input_dir="$MEDS_ROOT/data" output_dir="$DESCRIBE"
fi

for TASK_DIR in "$WORK"/tasks/*/; do
  NAME=$(basename "$TASK_DIR")
  OUT="$WORK/tab_$NAME"
  rm -rf "$OUT"
  mkdir -p "$OUT/metadata"
  echo "[$NAME] tabularize static features"
  "$BIN/meds-tab-tabularize-static" input_dir="$MEDS_ROOT/data" output_dir="$OUT" \
    input_code_metadata_fp="$DESCRIBE/metadata/codes.parquet" input_label_dir="$TASK_DIR"
  echo "[$NAME] tabularize time-series features"
  "$BIN/meds-tab-tabularize-time-series" input_dir="$MEDS_ROOT/data" output_dir="$OUT" \
    input_code_metadata_fp="$DESCRIBE/metadata/codes.parquet" input_label_dir="$TASK_DIR"
  echo "[$NAME] XGBoost sweep, $N_TRIALS trials"
  "$BIN/meds-tab-xgboost" --multirun input_dir="$MEDS_ROOT/data" output_dir="$OUT" \
    input_label_dir="$TASK_DIR" task_name="$NAME" output_model_dir="$OUT/model" \
    hydra.sweeper.n_trials="$N_TRIALS"
done
echo "done: python -m clinforma.downstream summarize --work $WORK --out results/downstream/<task>"
