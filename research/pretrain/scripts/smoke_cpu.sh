#!/usr/bin/env bash
# CPU smoke run of the whole pipeline on a few hundred synthetic images (a few minutes).
#   PYTHON=/path/to/python bash scripts/smoke_cpu.sh OUTPUT_DIR
set -euo pipefail
PY="${PYTHON:-python}"
OUT="$(mkdir -p "${1:?usage: smoke_cpu.sh OUTPUT_DIR}" && cd "$1" && pwd)"
cd "$(dirname "$0")/.."
export CUDA_VISIBLE_DEVICES=""
IMAGES="$OUT/images"; M="$IMAGES/manifest.tsv"
step() { echo "== $* ($(date +%T))"; }

step synthetic images
$PY -m pretrain.synth --out "$IMAGES" --count 300 --max-side 900
step pack shards with a 384 px shorter-side cap
$PY -m pretrain.shards pack --manifest "$M" --root "$IMAGES" --out "$OUT/shards" --shard-size 50 --short-side 384 --workers 2
$PY -m pretrain.shards verify "$OUT/shards/index.json"
step loader throughput, loose files and shards
$PY -m pretrain.bench loader --config configs/smoke-cpu.json --manifest "$M" --root "$IMAGES" \
  --shard-index "$OUT/shards/index.json" --workers 0,2 --seconds 5 --batch 8 | tee "$OUT/bench.jsonl"
step train from shards, interrupted after 4 steps and resumed
COMMON=(--config configs/smoke-cpu.json --run-dir "$OUT/run" --root "$IMAGES"
        --set "data.manifest=$M" --set "data.shard_index=$OUT/shards/index.json" --set "train.drift_probe=$M")
$PY -m pretrain.train "${COMMON[@]}" --set train.max_steps=4
$PY -m pretrain.train "${COMMON[@]}"
step probe the adapted and the starting backbone with identical folds
LAST="$(ls -d "$OUT"/run/checkpoints/ckpt-* | tail -1)"
$PY -m pretrain.evaluate probe --baseline "init:$OUT/run" --candidate "ckpt:$LAST" --manifest "$M" --split train \
  --root "$IMAGES" --edge 56 --pooling cls_patch_mean --budgets 5,10 --resamples 2 --cache "$OUT/cache" --out "$OUT/run/eval/probe-smoke.json"
$PY -m pretrain.evaluate decide --probe "$OUT/run/eval/probe-smoke.json" --out "$OUT/run/eval/decision-smoke.json" || true
step export with model card
$PY -m pretrain.export --run "$OUT/run" --out "$OUT/export"
head -20 "$OUT/export/model-card.md"
step done
