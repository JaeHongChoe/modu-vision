#!/usr/bin/env bash
set -uo pipefail
cd "$(dirname "$0")/../.."
: "${GPU_SET_ROOT:?}" "${GPU_LANE_OUT:?}"
export GPU_LANE_OUT NUMERIC_PHOTOS=${NUMERIC_PHOTOS:-$GPU_SET_ROOT/hard} NUMERIC_GPU=${NUMERIC_GPU:-cuda:0}
export GPU_SET_INSTALL=${GPU_SET_INSTALL:-$GPU_SET_ROOT/release} GPU_SET_DATA=${GPU_SET_DATA:-$GPU_SET_ROOT/data}
export GPU_SET_PHOTOS=${GPU_SET_PHOTOS:-$GPU_SET_ROOT/photos} GPU_SET_RESULTS=${GPU_SET_RESULTS:-$GPU_LANE_OUT/results}
python=$GPU_SET_INSTALL/.team-backend/bin/python
cores=${NUMERIC_CORES:-4-7}
n() { nice taskset -c "$cores" "$python" scripts/rebuild/numeric_path.py "$@" 2>&1 | grep --line-buffered -v 'onnxruntime:'; return "${PIPESTATUS[0]}"; }
families=${GPU_SET_FAMILIES:-quick classifier patch detection segmentation oriented rfdetr anomaly}
families=${families//,/ }
if [[ ${1:-} == tensorrt ]]; then
    n score --device tensorrt --families "$family" --out "trt$tag"
    exit $?
fi
if [[ ${1:-} == gpu ]]; then
    n score --families "$family" --out "gpu$tag"
    exit $?
fi
[[ -f $NUMERIC_PHOTOS/truth.json ]] || n photos || exit 1
bad=0
export NUMERIC_CORES=$cores
for training in ${NUMERIC_TRAINING:-gpu cpu}; do
    TRAIN_SUFFIX=""
    [[ $training == cpu ]] && TRAIN_SUFFIX=-cpu
    for family in $families; do
    tag="-$family$TRAIN_SUFFIX"
    export tag family
    export TRAIN_SUFFIX
    if [[ ${1:-} == accelerated ]]; then
        bash scripts/rebuild/gpu_lane.sh "trt$tag" bash "$0" tensorrt &&
            n compare --a "trt$tag" --b "gpu$tag" || bad=1
        continue
    fi
    bash scripts/rebuild/gpu_lane.sh "numeric$tag" bash "$0" gpu || { bad=1; continue; }
    pids=()
    for part in 0 1 2 3; do
        cores=$(("${NUMERIC_CORES%%-*}" + part)) n score --device cpu --families "$family" \
            --part "$part/4" --out "cpu$tag-$part" & pids+=($!)
    done
    failed=0
    for pid in "${pids[@]}"; do wait "$pid" || failed=1; done
    if ((failed)); then bad=1; continue; fi
    n join --out "cpu$tag" --part 4 &&
        n compare --bounds --a "gpu$tag" --b "cpu$tag" || bad=1
    done
done
exit "$bad"
