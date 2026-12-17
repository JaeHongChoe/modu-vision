#!/usr/bin/env bash
# Arguments point to the development dataset, cache and two Python environments.
set -eu
data=$(realpath "$1")
weights=$(realpath "$2")
engine=$(realpath "$(dirname "$3")")/$(basename "$3")
backend=$(realpath "$(dirname "$4")")/$(basename "$4")
export MODU_GETITUNE_PYTHON="$engine" PRETRAINED_WEIGHTS_CACHE_DIR="$weights"
root=$data/head-fixed
store=$data/store
mkdir -p "$root"
reserve() {
    while true; do
        local card
        card=$(nvidia-smi --query-gpu=index,memory.used,utilization.gpu --format=csv,noheader,nounits | awk -F, '$1==0 && $2+0<64 && $3+0==0 {print $1;exit}')
        if [ -n "$card" ] && awk '$1>40{exit 1}' /proc/loadavg; then
            export CUDA_VISIBLE_DEVICES="$card"
            break
        fi
        sleep 30
    done
}
cell(){
    local arm=$1 n=$2 seed=$3 tiles=$4 dir=$root/$1-$3-$2
    if [ -s "$dir/val.json" ]; then return; fi
    reserve
    if [ "$arm" = P ]; then
        if [ ! -s "$dir/detector.onnx" ]; then
            "$backend" -m scripts.research.fit_labelled_detection "$store" "$dir" --seed "$seed" --budget "$n" --fixed-epochs 10
        fi
        "$backend" -m scripts.research.small_head.product "$store" "$dir"
    else
        local flags=()
        if [ "$tiles" = H2 ]; then flags=(--tiles); fi
        "$engine" -m scripts.research.small_head.run "$store" "$root" "$weights" "$arm" "$n" "$seed" "${flags[@]}"
    fi
}
for arm in H1 H2; do
    for n in 100 300 1000; do cell "$arm" "$n" 41 "$arm"; done
done
view=$("$backend" -m scripts.research.small_head.select "$root" H1 H2)
for arm in H3 H4; do
    for n in 100 300 1000; do cell "$arm" "$n" 41 "$view"; done
done
winner=$("$backend" -m scripts.research.small_head.select "$root" H1 H2 H3 H4)
winner_view=$view
case "$winner" in H1|H2) winner_view=$winner;; esac
for seed in 41 42 43; do
    for n in 100 300 1000; do
        cell "$winner" "$n" "$seed" "$winner_view"
        cell P "$n" "$seed" H1
    done
done
"$backend" -m scripts.research.small_head.product "$store" "$data/small-head-reproduction/product-41-100"
