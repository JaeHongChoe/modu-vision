#!/usr/bin/env bash
# Run one cell at a time. Supply the backend and candidate Python executables.
set -eu
if [ "$#" -ne 5 ]; then
    echo 'Usage: run_labelled_matrix.sh STORE RESULTS NANO_WEIGHTS BACKEND_PYTHON CANDIDATE_PYTHON' >&2
    exit 2
fi
store=$1
runs=$2
weights=$3
backend=$4
candidate=$5
: "${MODU_GETITUNE_PYTHON:?Set the CUDA training interpreter}"
: "${PRETRAINED_WEIGHTS_CACHE_DIR:?Set the approved detector weight directory}"

free_card() {
    local inventory
    inventory=$(nvidia-smi --query-gpu=index,memory.used,utilization.gpu --format=csv,noheader,nounits) || return 1
    printf '%s\n' "$inventory" | awk -F, '
        NF != 3 || $1 !~ /^[0-9]+$/ || $2 !~ /^ *[0-9]+$/ || $3 !~ /^ *[0-9]+$/ { invalid=1; next }
        $2+0 < 64 && $3+0 == 0 && free == "" { free=$1 " " }
        END { if (NR==0 || invalid) exit 1; sub(/ $/, "", free); print free }'
}

mkdir -p "$runs"
for seed in 41 42 43; do
    for budget in 50 100 300 1000 all; do
        for model in product nano tiled; do
            dest="$runs/$model-$seed-$budget"
            if [ -s "$dest/scores.json" ]; then continue; fi
            if [ -e "$dest" ]; then
                echo "Inspect the unfinished cell before resuming: $model $seed $budget" >&2
                exit 1
            fi
            while true; do
                gpu=$(free_card) || { echo 'GPU inventory unavailable' >&2; exit 1; }
                if [ -n "$gpu" ] && awk '$1 <= 40 {ok=1} END{exit !ok}' /proc/loadavg; then break; fi
                sleep 45
            done
            export CUDA_VISIBLE_DEVICES="$gpu"
            if [ "$model" = product ]; then
                "$backend" -m scripts.research.fit_labelled_detection "$store" "$dest" --seed "$seed" --budget "$budget"
                "$backend" -m scripts.research.score_labelled_detection "$store" "$dest"
            else
                tile=()
                if [ "$model" = tiled ]; then tile=(--tile); fi
                "$candidate" -m scripts.research.fit_labelled_candidate "$store" "$dest" "$weights" \
                    --seed "$seed" --budget "$budget" --epochs 10 "${tile[@]}"
            fi
        done
    done
done
