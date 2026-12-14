#!/bin/bash
# Run on the Mac, from anywhere inside the repo: copy the committed tree (HEAD) to C2B2 as
# $C/code/<sha> and point $C/code/current at it. Uncommitted changes are not copied, so every job
# runs code that is in git. Michelle's Naive_benchmarking/ClinSQL_benchmarking/ is left out (not used on the cluster).
#   bash scripts/downstream/c2b2/sync_code.sh            # HOST=c2b2 by default
set -euo pipefail
HOST=${HOST:-c2b2}
C=${C:-/groups/mm6677_gp/hg2817/clinforma}
cd "$(git rev-parse --show-toplevel)"
SHA=$(git rev-parse --short=10 HEAD)
if [[ -n "$(git status --porcelain --untracked-files=no)" ]]; then
  echo "note: uncommitted changes are not copied; the cluster gets HEAD $SHA" >&2
fi
git archive --format=tar HEAD -- . ':(exclude)Naive_benchmarking/ClinSQL_benchmarking' |
  ssh "$HOST" "set -e; umask 077; mkdir -p '$C/code/$SHA' && tar -x -C '$C/code/$SHA' && ln -sfn '$C/code/$SHA' '$C/code/current' && echo 'code/current -> $SHA'"
