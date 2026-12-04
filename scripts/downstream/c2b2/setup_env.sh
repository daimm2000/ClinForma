#!/bin/bash
# One-time setup on the C2B2 login node (after sync_code.sh): uv, Python 3.13 and the venvs, all under $C.
#   bash $C/code/current/scripts/downstream/c2b2/setup_env.sh [cf] [etl]     # default: cf
# cf : ACES and clinforma.downstream (labels, summarize): the repo's requirements.txt, same pins as the Mac.
# etl: MIMIC_IV_MEDS 0.5.0 with the pins that built the demo data (requirements-etl.txt).
# Model environments (XGBoost, RETAIN) are set up by their own scripts.
set -euo pipefail
source "$(dirname "$0")/env.sh"
if [[ ! -x "$C/.uv/bin/uv" ]]; then
  mkdir -p "$C/.uv/bin"
  curl -LsSf https://astral.sh/uv/install.sh |
    env UV_INSTALL_DIR="$C/.uv/bin" UV_NO_MODIFY_PATH=1 INSTALLER_NO_MODIFY_PATH=1 sh
fi
uv --version
uv python install 3.13
for ENV in "${@:-cf}"; do
  case "$ENV" in
    cf)  REQ="$CODE/requirements.txt" ;;
    etl) REQ="$CODE/requirements-etl.txt" ;;
    *)   echo "unknown environment $ENV (cf|etl)" >&2; exit 2 ;;
  esac
  [[ -x "$VENVS/$ENV/bin/python" ]] || uv venv --python 3.13 "$VENVS/$ENV"
  uv pip install --python "$VENVS/$ENV/bin/python" -r "$REQ"
  uv pip freeze --python "$VENVS/$ENV/bin/python" > "$VENVS/$ENV.freeze.txt"
  echo "$ENV: $("$VENVS/$ENV/bin/python" --version), $(wc -l < "$VENVS/$ENV.freeze.txt") packages"
done
