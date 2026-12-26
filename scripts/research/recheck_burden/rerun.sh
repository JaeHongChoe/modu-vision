#!/bin/bash
# Look-alike check, features, per-photo scores and recount, one piece after another at the lowest priority with at most
# four threads and four processes. A piece starts only while 25 GB of memory are free. A finished piece is skipped, so the script can be started again after an interruption.
#   rerun.sh STUDY OUT       STUDY: plans, walks and prototype.json of the first run    OUT: everything written here
set -uo pipefail
STUDY="$1" OUT="$2" HERE=scripts/research/recheck_burden POOLED=visa-pooled,dagm-pooled,pcb-ind
export OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 PYTHONUNBUFFERED=1
mkdir -p "$OUT/features" "$OUT/scores" "$OUT/logs"
exec 9> "$OUT/rerun.lock"; flock -n 9 || { echo "already running"; exit 1; }
piece() {   # piece NAME RESULT-FILE COMMAND...
  local name="$1" result="$2" begun; shift 2
  [ -e "$result" ] && { echo "have $name"; return; }
  while [ "$(awk '/MemAvailable/ {print int($2 / 1048576)}' /proc/meminfo)" -lt 25 ]; do sleep 30; done
  begun=$SECONDS
  if nice -n 19 "$@" > "$OUT/logs/$name.log" 2>&1; then echo "ok $name $((SECONDS - begun))s"; else echo "FAILED $name $((SECONDS - begun))s"; fi
}
scores() {  # scores PIECE rescore.py options
  local name="$1"; shift
  OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 piece "scores-$name" "$OUT/scores/photos-$name.csv.gz" \
    "$MODU_ANOMALY_PYTHON" $HERE/rescore.py --plans "$STUDY/plans" --features "$OUT/features" --out "$OUT/scores" --piece "$name" --lanes 4 "$@"
}
features() { piece "features-$1" "$OUT/features/features-$1of13.npz" "$MODU_ANOMALY_PYTHON" $HERE/features.py --plans "$STUDY/plans" --out "$OUT/features" --first $POOLED --shard "$1/13"; }
recount() { nice -n 19 "$VISION_AI_PYTHON" $HERE/recount.py --files "$OUT/scores" --first-run "$STUDY/prototype.json" > "$OUT/recount.txt" 2>&1; head -1 "$OUT/recount.txt"; }
echo "head $(git rev-parse HEAD) $(date -u +%FT%TZ)"
piece lookalikes "$OUT/lookalikes.done" bash -c '"$VISION_AI_PYTHON" '$HERE'/lookalikes.py --plans "$0/plans" --walks "$0/walks" --out "$1/lookalikes.json" && touch "$1/lookalikes.done"' "$STUDY" "$OUT"
for k in 0 1 2 3 4 5; do features $k; done
scores pooled --units $POOLED
recount
for k in 6 7 8 9 10 11 12; do features $k; done
for s in 0 1 2 3 4; do scores "others-$s" --but $POOLED --seeds $s; done
recount
for s in 0 1 2; do scores "curves-$s" --curves --seeds $s; done
recount
echo "finished $(date -u +%FT%TZ)"
