#!/bin/bash
# Run the whole backend suite in eight parallel shards (CPU only).
# Requires $VISION_AI_PYTHON and $TMPDIR. Root node_modules must exist
# in the checkout (ELECTRON_SKIP_BINARY_DOWNLOAD=1 npm ci) because a few backend tests load TypeScript.
# --shipped-release: every shard runs on the values of backend/release_gate.py as they ship (the fixture opened_release
# opens nothing). Each result file names the values its shard ran on, and the run fails when a shard does not say the
# ones that were asked for. No test is left out of such a run.
set -eu
release="opened by name"; release_option=()
case "${1:-}" in
  "") ;;
  --shipped-release) release=shipped; release_option=(--shipped-release) ;;
  *) echo "usage: $0 [--shipped-release]" >&2; exit 64 ;;
esac
# This is the gate's run, so it never starts with a switch for iteration runs (backend/tests/iteration_switches.py).
# Both ways are: a commit is judged on the pair, the values opened by name and the shipped ones.
for name in MV_TEST_NO_FSYNC MV_TEST_ONE_API_DESCRIPTION; do
  case ${!name:-0} in
    0) ;;
    *) echo "$name is set: this is a qualification run, which runs without the switches for iteration runs; unset it." >&2; exit 64 ;;
  esac
done
export LC_ALL=C.UTF-8 CUDA_VISIBLE_DEVICES="" OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
unset MODU_TEST_DATA_DIR
# The files of the hosted run: also those in folders below, and each of them once.
found=$("$VISION_AI_PYTHON" -c 'from scripts.ci.related_checks import full_pytest_references as files; print(*files(), sep="\n")')
[[ -n $found ]] || { echo "no test file found in backend/tests" >&2; exit 1; }
mapfile -t files <<<"$found"
parts=$(( ${#files[@]} < 8 ? ${#files[@]} : 8 ))   # an empty part would run everything that pytest finds by itself
out=$(mktemp -d "${TMPDIR:?}/full-suite.XXXXXXXX")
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
# Where the environment shuffles the order of tests, each shard's seed is chosen here and printed, so
# that a failure which depends on the order can be run again in that order (MV_TEST_SEED repeats a run).
order=()
seed=
if "$VISION_AI_PYTHON" -c "import pytest_randomly" 2>/dev/null; then seed=${MV_TEST_SEED:-$(( (RANDOM << 15) | RANDOM ))}; fi
for ((n=0; n<parts; n++)); do
  shard=()
  for ((i=n; i<${#files[@]}; i+=8)); do shard+=("${files[i]}"); done
  if [[ -n $seed ]]; then order=("--randomly-seed=$seed"); fi
  setsid "$VISION_AI_PYTHON" -m pytest "${shard[@]}" ${order[@]+"${order[@]}"} ${release_option[@]+"${release_option[@]}"} -q --tb=short --durations=30 \
    --basetemp="$out/pytest-$n" -o cache_dir="$out/cache-$n" \
    --junitxml="$out/r$n.xml" >"$out/r$n.log" 2>&1 &
  pids+=($!)
done
rc=0
for pid in "${pids[@]}"; do wait "$pid" || rc=1; done
for ((n=0; n<parts; n++)); do
  echo "shard $n: $(tail -1 "$out/r$n.log")"
  if ! grep -q "name=\"release_values\" value=\"$release\"" "$out/r$n.xml" 2>/dev/null; then
    echo "shard $n: its result file does not say that it ran on the values asked for ($release)"; rc=1
  fi
done
echo "release values: $release"
if [[ -n $seed ]]; then echo "order: shuffled, seed $seed (every shard); repeat with MV_TEST_SEED=$seed"; fi
awk '/^(FAILED|ERROR) / {print}' "$out"/r*.log | sort | head -60
if [[ -n ${MV_TEST_REPORT_DIR:-} ]]; then
  mkdir -p -- "$MV_TEST_REPORT_DIR"
  report=$(mktemp -d "$MV_TEST_REPORT_DIR/full-suite.XXXXXXXX")
  cp -- "$out"/r*.{log,xml} "$report/"
  echo "logs: $report"
fi
echo "elapsed: $(( $(date +%s) - start ))s  exit: $rc"
exit "$rc"
