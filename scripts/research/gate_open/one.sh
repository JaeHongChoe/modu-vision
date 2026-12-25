#!/bin/bash
# One gate-opening run, detached, with at most four threads. It starts only while no other one runs and 40 GB of memory are free.
#   one.sh NAME PLAN OUT [run.py options]      the exit status is written to OUT/logs/NAME.log
set -uo pipefail
NAME="$1" PLAN="$2" OUT="$3"; shift 3
export OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 PYTHONUNBUFFERED=1 CUDA_VISIBLE_DEVICES=
mkdir -p "$OUT/logs"
exec 9> "$OUT/run.lock"; flock -n 9 || { echo "another gate-opening run is active"; exit 1; }
free() { awk '/MemAvailable/ {print int($2 / 1048576)}' /proc/meminfo; }
while [ "$(free)" -lt 40 ]; do sleep 30; done
echo "start $(date -u +%FT%TZ) head ${RECHECK_HEAD:-unknown} memory available $(free) GB load $(cut -d' ' -f1-3 /proc/loadavg)"
"$VISION_AI_PYTHON" -B scripts/research/gate_open/run.py --plan "$PLAN" --out "$OUT" "$@" 9>&-
echo "exit $? $(date -u +%FT%TZ)"
