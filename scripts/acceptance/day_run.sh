#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
umask 077
py=${VISION_AI_PYTHON:-$PWD/.team-backend/bin/python}
export VISION_AI_PYTHON="$py" MODU_GETITUNE_PYTHON="${MODU_GETITUNE_PYTHON:-$PWD/.team-engine/bin/python}"
export MODU_ANOMALY_PYTHON="${MODU_ANOMALY_PYTHON:-$PWD/.team-anomaly/bin/python}"
: "${MODU_ANOMALY_WEIGHTS:?설치된 이상 영역용 가중치를 지정하십시오.}"
export CUDA_VISIBLE_DEVICES="" OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unset VISION_RESOURCE_LEASE_DB
cpus=$("$py" -c 'import os; print(",".join(map(str, sorted(os.sched_getaffinity(0))[:3])))')
exec systemd-run --user --scope -p MemoryMax=8G -p MemorySwapMax=0 nice -n 10 taskset -c "$cpus" "$py" -u "scripts/acceptance/${MV_REHEARSAL:-day_run}.py" "$@"
