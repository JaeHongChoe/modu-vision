#!/usr/bin/env bash
# The GPU set of the release gate: what the product does on a real NVIDIA GPU, in one go.
# Recipe and times: docs/rebuild/gpu-lane-2026-12-29.md. Starts and collects only; it changes no product file.
#
#   scripts/rebuild/gpu_set.sh [STEP...]     default: see the loop below
#
#   GPU_SET_ROOT      a folder for this check only: installation, data, photos (about 16 GB)   [required]
#   GPU_LANE_OUT      a folder for the evidence of every run                                   [required]
#   GPU_SET_PRETRAINED  pre-trained files the operator obtained as docs/deploy.md says         [required]
#   GPU_SET_FAMILIES  families for the step "train" (default: all)
#   GPU_SET_INSTALL   an installation to use instead of $GPU_SET_ROOT/release (the step "install" makes that one)
#
# One GPU job at a time: every step that uses a GPU goes through gpu_lane.sh, which waits for a free GPU.
# Exit status 0 only when every step passed; a line PASS or FAIL is printed per run.
set -uo pipefail
cd "$(dirname "$0")/../.."
: "${GPU_SET_ROOT:?}" "${GPU_LANE_OUT:?}" "${GPU_SET_PRETRAINED:?}"
export GPU_LANE_OUT GPU_SET_PRETRAINED
umask 077
export OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4
export VISION_AI_STUDIO_USER_DATA_DIR=$GPU_SET_ROOT/user MODU_FLOW_TEMPLATE_DIR=$GPU_SET_ROOT/templates
export MODU_SPLIT_MANIFEST_DIR=$GPU_SET_ROOT/splits MODU_THUMBNAIL_CACHE_DIR=$GPU_SET_ROOT/thumbs
unset VISION_RESOURCE_LEASE_DB
export UV_OFFLINE=1 npm_config_offline=true HF_HUB_OFFLINE=1
taskset -pc "${NUMERIC_CORES:-4-7}" "$BASHPID" >/dev/null || exit 1
export GPU_SET_INSTALL=${GPU_SET_INSTALL:-$GPU_SET_ROOT/release} GPU_SET_DATA=${GPU_SET_DATA:-$GPU_SET_ROOT/data}
export GPU_SET_PHOTOS=${GPU_SET_PHOTOS:-$GPU_SET_ROOT/photos} GPU_SET_RESULTS=${GPU_SET_RESULTS:-$GPU_LANE_OUT/results}
families=${GPU_SET_FAMILIES:-quick classifier patch detection segmentation oriented rfdetr anomaly}
python=$GPU_SET_INSTALL/.team-backend/bin/python
mkdir -p "$GPU_SET_ROOT" "$GPU_LANE_OUT" "$GPU_SET_RESULTS"
bad=0

run() {  # NAME COMMAND...   on the GPU, with evidence
    local name=$1 status=0 begin=$SECONDS
    shift
    bash scripts/rebuild/gpu_lane.sh "$name" "$@" > "$GPU_LANE_OUT/$name.console" 2>&1 || status=$?
    grep -E "^(COMPARED|QUALITY|TRAINED|JUDGED|TIMING|LEASE|CANCELLED|ENDED|AFTER)|passed|failed" "$GPU_LANE_OUT/$name.console" | cut -c1-400
    ((status == 0)) && echo "PASS $name $((SECONDS - begin)) s" || { echo "FAIL $name (exit $status) $((SECONDS - begin)) s"; bad=1; }
}

plain() {  # NAME COMMAND...   without a GPU
    local name=$1 status=0 begin=$SECONDS
    shift
    "$@" > "$GPU_LANE_OUT/$name.console" 2>&1 || status=$?
    grep -E "^(COMPARED|NOGPU|NOT THE SAME|GPU AND CPU)|ABOVE| (defect|good) contrast" "$GPU_LANE_OUT/$name.console" | cut -c1-400
    ((status == 0)) && echo "PASS $name $((SECONDS - begin)) s" || { echo "FAIL $name (exit $status) $((SECONDS - begin)) s"; bad=1; }
}

install() {  # the installer as docs/deploy.md describes it for a GPU server, in a clean environment
    local name clean=(env -i)
    [[ -e $GPU_SET_INSTALL/.git ]] || git clone -q --shared --no-checkout . "$GPU_SET_INSTALL" || return
    git -C "$GPU_SET_INSTALL" checkout -q --detach "$(git rev-parse "${GPU_SET_REVISION:-HEAD}")" || return
    mkdir -p -m 700 -- "$GPU_SET_DATA" "$GPU_SET_DATA/weights" || return
    [[ ! -d $GPU_SET_PRETRAINED/weights ]] || cp -rn "$GPU_SET_PRETRAINED/weights/." "$GPU_SET_DATA/weights/"
    MV_DATA="$GPU_SET_DATA" MV_ENABLE_ANOMALY=1 MV_ENABLE_RFDETR_OBB=1 deploy/install-optional verify-selected || return
    for name in UV_OFFLINE npm_config_offline OMP_NUM_THREADS MKL_NUM_THREADS OPENBLAS_NUM_THREADS VISION_AI_STUDIO_USER_DATA_DIR MODU_FLOW_TEMPLATE_DIR MODU_SPLIT_MANIFEST_DIR MODU_THUMBNAIL_CACHE_DIR HOME USER LOGNAME PATH TMPDIR LD_LIBRARY_PATH UV_CACHE_DIR UV_PYTHON_INSTALL_DIR UV_TOOL_DIR \
            PIP_CACHE_DIR npm_config_cache; do
        [[ -z ${!name:-} ]] || clean+=("$name=${!name}")
    done
    (cd "$GPU_SET_INSTALL" && printf '%s\n' "${GPU_SET_SECRET:?}" | "${clean[@]}" LANG=C.UTF-8 MV_DATA="$GPU_SET_DATA" MV_DEVICE=cuda MV_ENABLE_ANOMALY=1 \
        MV_ENABLE_RFDETR_OBB=1 MV_TLS=self-signed MV_TLS_NAME=localhost MV_ADMIN=admin \
        MV_ENABLE_OCR_TRAIN=1 deploy/install)
}

for step in "${@:-install photos train clean torch-patch failed-device ocr judge lease compare nogpu train-cpu same-verdicts retry 8 12 during unseen smart trt quality hold}"; do
    for one in $step; do
        case $one in
            install) run "${INSTALL_LABEL:-install}" bash "$0" setup; ((bad == 0)) || exit 1;;
            setup) install || exit 1;;
            upgrade-before|upgrade-after)
                action=capture
                [[ $one == upgrade-before ]] || action=compare
                CUDA_VISIBLE_DEVICES=0 run "$one" "$python" scripts/rebuild/gpu_install_check.py "$action";;
            clean|updated|path-control|torch-patch|failed-device)
                CUDA_VISIBLE_DEVICES=0 run "$one" "$python" scripts/rebuild/gpu_install_check.py "$one";;
            hold) run hold "$python" scripts/rebuild/gpu_hold.py;;
            quality-wide)
                file=wide_resnet50_2.racm_in1k.safetensors
                source=${GPU_WIDE_WEIGHTS:?path of the offline Wide-ResNet-50-2 file}
                expected=$("$python" -c 'from backend.engine.dense_backbones import WIDE_RESNET; print(WIDE_RESNET[2])') || exit 1
                [[ $(sha256sum "$source" | cut -d" " -f1) == "$expected" ]] || exit 1
                dest="$GPU_SET_DATA/weights/$file"
                [[ -e $dest ]] || command install -m 600 "$source" "$dest" || exit 1
                [[ $(sha256sum "$dest" | cut -d" " -f1) == "$expected" ]] || exit 1
                GPU_METHODS=reference GPU_SEEDS=41 GPU_REQUIRE_WIDE=1 GPU_LANE_OUT="$GPU_LANE_OUT/wide" \
                    GPU_CATEGORIES="macaroni2 capsules pcb1 macaroni1 pcb2 cashew pcb3 candle chewinggum fryum pcb4 pipe_fryum" \
                    bash "$0" quality || bad=1;;
            quality)
                export MODU_ANOMALY_PYTHON=$GPU_SET_INSTALL/.team-anomaly/bin/python
                export MODU_ANOMALY_WEIGHTS=$GPU_SET_DATA/weights/resnet18.a1.safetensors
                export CUDA_VISIBLE_DEVICES=0 MODU_PATCH_ORT_DEVICE=cuda:0
                for method in ${GPU_METHODS:-classification reference}; do
                    seeds="472 473 474"
                    [[ $method == reference ]] && seeds="41 42 43"
                    for category in ${GPU_CATEGORIES:-candle capsules cashew chewinggum fryum macaroni1 macaroni2 pcb1 pcb2 pcb3 pcb4 pipe_fryum}; do
                        for seed in ${GPU_SEEDS:-$seeds}; do
                            if [[ ${GPU_REQUIRE_WIDE:-} == 1 && $SECONDS -ge 3250 ]]; then
                                echo "GPU time limit approaching, remaining categories not measured"
                                exit 1
                            fi
                            run "quality-$method-$category-$seed" "$python" -m scripts.rebuild.gpu_quality "$method" "$category" "$seed"
                        done
                    done
                done;;
            retry|8|12|during|unseen|smart|trt) run "$one" "$python" scripts/rebuild/gpu_exercises.py "$one";;
            ocr) run ocr "$python" scripts/rebuild/gpu_set.py ocr;;
            train-cpu) for family in $families; do run "train-$family-cpu" "$python" scripts/rebuild/gpu_set.py train --family "$family" --device cpu; done;;
            photos) [[ -f $GPU_SET_PHOTOS/truth.json ]] || plain photos "$python" scripts/rebuild/gpu_set.py photos;;
            train) for family in $families; do run "train-$family" "$python" scripts/rebuild/gpu_set.py train --family "$family"; done;;
            judge) for place in ${GPU_PLACES:-gpu cpu}; do run "judge-$place" "$python" scripts/rebuild/gpu_set.py judge --as $place; done;;
            compare|nogpu) run "$one" "$python" scripts/rebuild/gpu_set.py "$one";;
            trt-verdicts)
                libs=$(compgen -G "$GPU_SET_INSTALL/.team-backend/lib/python3*/site-packages/tensorrt_libs") || exit 1
                CUDA_VISIBLE_DEVICES=0 LD_LIBRARY_PATH="$libs${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" \
                    bash scripts/rebuild/numeric_path.sh accelerated 2>&1 | tee "$GPU_LANE_OUT/trt-verdicts.console" || bad=1;;
            same-verdicts) bash scripts/rebuild/numeric_path.sh 2>&1 | tee "$GPU_LANE_OUT/same-verdicts.console" || bad=1;;
            lease) run lease "$python" scripts/rebuild/gpu_set.py lease;;
            *) echo "unknown step: $one" >&2; exit 2;;
        esac
    done
done
exit "$bad"
