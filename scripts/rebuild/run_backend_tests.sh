#!/bin/bash
# Run the whole backend suite in eight parallel shards (CPU only).
# Requires $VISION_AI_PYTHON and $TMPDIR. Root node_modules must exist
# in the checkout (ELECTRON_SKIP_BINARY_DOWNLOAD=1 npm ci) because a few backend tests load TypeScript.
set -eu
export LC_ALL=C.UTF-8 CUDA_VISIBLE_DEVICES="" OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
unset MODU_TEST_DATA_DIR
out=$(mktemp -d "${TMPDIR:?}/full-suite.XXXXXXXX")
files=(backend/tests/test_*.py)
pids=()
cleanup() {
  local rc=$? pid
  trap - EXIT
  for pid in $(jobs -pr); do kill -KILL -- "-$pid" 2>/dev/null || true; done
  for pid in "${pids[@]}"; do wait "$pid" 2>/dev/null || true; done
  find -P "$out" -type d -exec chmod u+rwx {} \;
  rm -rf -- "$out"
  exit "$rc"
}
trap cleanup EXIT
trap "exit 130" INT
trap "exit 143" TERM
start=$(date +%s)
for n in {0..7}; do
  shard=()
  for ((i=n; i<${#files[@]}; i+=8)); do shard+=("${files[i]}"); done
  setsid "$VISION_AI_PYTHON" -m pytest "${shard[@]}" -q --tb=short --durations=30 \
    --basetemp="$out/pytest-$n" -o cache_dir="$out/cache-$n" \
    --junitxml="$out/r$n.xml" >"$out/r$n.log" 2>&1 &
  pids+=($!)
done
rc=0
for pid in "${pids[@]}"; do wait "$pid" || rc=1; done
for n in {0..7}; do echo "shard $n: $(tail -1 "$out/r$n.log")"; done
awk '/^(FAILED|ERROR) / {print}' "$out"/r*.log | sort | head -60
if [[ -n ${MV_TEST_REPORT_DIR:-} ]]; then
  mkdir -p -- "$MV_TEST_REPORT_DIR"
  report=$(mktemp -d "$MV_TEST_REPORT_DIR/full-suite.XXXXXXXX")
  cp -- "$out"/r*.{log,xml} "$report/"
  echo "logs: $report"
fi
echo "elapsed: $(( $(date +%s) - start ))s  exit: $rc"
exit "$rc"
