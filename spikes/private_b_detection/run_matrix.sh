#!/usr/bin/env bash
# Run sequentially on the single GPU selected by the operator.
set -euo pipefail
data="$1"
output="$2"
[[ "${CUDA_VISIBLE_DEVICES:-}" =~ ^[0-9]+$ ]]
umask 077
mkdir -p "$output"
export PRETRAINED_WEIGHTS_CACHE_DIR="${PRETRAINED_WEIGHTS_CACHE_DIR:-$output/weights}"

fit() {
    local domain="$1" model="$2" classes="$3" size="$4" epochs="$5" batch="$6"
    local name="${domain}-${model#yolox_}${classes}-${size}"
    "$VISION_AI_PYTHON" -u -m spikes.private_b_detection.run "$data" "$output/$name" "$domain" \
        --model "$model" --classes "$classes" --size "$size" --epochs "$epochs" --batch "$batch" \
        >"$output/$name.log" 2>&1
    "$VISION_AI_PYTHON" -m spikes.private_b_detection.metrics "$domain" "$output/$name" \
        >"$output/$name.summary.json"
}

case "${3:-primary}" in
    primary)
        fit aps yolox_s 11 416 3 8
        fit robot yolox_tiny 1 640 5 4
        fit aps yolox_tiny 1 640 3 8
        fit robot yolox_s 1 640 5 4
        ;;
    secondary)
        fit robot yolox_tiny 11 640 5 4
        fit aps yolox_tiny 11 640 3 8
        fit robot yolox_s 11 640 5 4
        fit aps yolox_s 1 640 3 8
        fit aps yolox_s 11 640 3 8
        ;;
    resolution)
        fit robot yolox_tiny 1 416 5 4
        fit robot yolox_tiny 1 320 5 4
        fit aps yolox_s 11 320 3 8
        ;;
    *) exit 2 ;;
esac
