#!/bin/bash
# Run the study's jobs one after another in at most two lanes: low priority, at most four cores and four threads a lane
# (moved to the least busy cores every few seconds).
#   queue.sh OUT JOBS        one job per line in JOBS (LANES=1 FIRST=1 runs a single lane, on the second set of cores):
#     walk UNIT TASK [walk.py options]      features K/N               prototype LANES
set -uo pipefail
export FIRST="${FIRST:-0}"
export OUT="$1" RECHECK_HEAD="$(git rev-parse --short=9 HEAD)" HERE=scripts/research/recheck_burden
export OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4
mkdir -p "$OUT/logs"
tree() { echo "$1"; for c in $(pgrep -P "$1"); do tree "$c"; done; }
idle() {   # core numbers, least busy first, over one second
  local a b; a=$(grep '^cpu[0-9]' /proc/stat); sleep 1; b=$(grep '^cpu[0-9]' /proc/stat)
  paste -d' ' <(echo "$a") <(echo "$b") | awk '{print ($16+$17)-($5+$6), substr($1,4)}' | sort -rn | awk '{print $2}'
}
roam() {   # keep process $1 and its children on four cores; lanes take different ones
  while kill -0 "$1" 2>/dev/null; do
    local cores; cores=$(idle | sed -n "$(((SLOT + FIRST) % 2 * 4 + 1)),$(((SLOT + FIRST) % 2 * 4 + 4))p" | paste -sd,)
    for q in $(tree "$1"); do taskset -acp "$cores" "$q" > /dev/null 2>&1; done
    sleep 6
  done
}
one() {
  read -ra job <<< "$1"
  local log="$OUT/logs/$(tr ' /' '--' <<< "$1").log" begun
  begun=$SECONDS
  case "${job[0]}" in
    walk) run=("$VISION_AI_PYTHON" $HERE/walk.py --plan "$OUT/plans/${job[1]}.json" --out "$OUT/walks" --task "${job[2]}" "${job[@]:3}");;
    features) run=("$MODU_ANOMALY_PYTHON" $HERE/features.py --plans "$OUT/plans" --out "$OUT/features" --shard "${job[1]}");;
    prototype) run=("$MODU_ANOMALY_PYTHON" $HERE/prototype.py --plans "$OUT/plans" --features "$OUT/features" --out "$OUT/prototype.json" --lanes "${job[1]}");;
  esac
  nice -n 10 taskset -c "$(((SLOT + FIRST) % 2 * 4))-$(((SLOT + FIRST) % 2 * 4 + 3))" "${run[@]}" > "$log" 2>&1 & local pid=$!
  roam "$pid" &
  if wait "$pid"; then echo "ok $1 $((SECONDS - begun))s"; else echo "FAILED $1"; grep -E "Error" "$log" | tail -2; fi
}
export -f one roam idle tree
xargs -P "${LANES:-2}" --process-slot-var=SLOT -d '\n' -n 1 bash -c 'one "$1"' _ < "$2"
