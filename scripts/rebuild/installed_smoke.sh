#!/usr/bin/env bash
# Installed-product smoke test (merge condition, see docs/rebuild/test-baseline.md).
#
#   scripts/rebuild/installed_smoke.sh --pretrained DIR [--work DIR] [--device cpu|cuda] [--gpu N]
#                                      [--only goodbad,kinds,detection,segmentation,anomaly] [--keep]
#                                      [--measure-folder PHOTOS]
#
# Copies the working tree's tracked files (HEAD plus uncommitted changes) into a fresh folder, installs them with
# the documented command (deploy/install, administrator password on standard input), starts the server with
# deploy/run on a free loopback port with its own data folder and a throwaway certificate, and runs
# scripts/rebuild/installed_smoke.py: per inspection method import -> short training -> evaluation ->
# designation -> inspection -> field report, with the detection and segmentation pretrained files registered
# through the administrator route. Then it stops the server and deletes the folder (unless --keep).
#
# --pretrained DIR holds yolox_tiny_8x8.pth and mscan_t_20230227-119e8c9f.pth, fetched by the tester from the
# publishers named in docs/deploy.md (the product never downloads them). --device defaults to cuda when
# nvidia-smi answers; anomaly needs cuda and is skipped on cpu. --gpu picks the physical GPU (default: the one
# with the least memory in use). --measure-folder copies the photos under PHOTOS into a server folder registered
# through the administrator route and times one folder inspection with the good/defect model (MEASURE line with
# device and load). Exit status 0 only when every method passed.
set -euo pipefail
repo=$(git -C "$(dirname "$0")/../.." rev-parse --show-toplevel)
work= pretrained= device= gpu= only=goodbad,kinds,detection,segmentation,anomaly keep=0 measure=
while (($#)); do
    case "$1" in
        --work) work=$2; shift;;
        --pretrained) pretrained=$(realpath -e "$2"); shift;;
        --device) device=$2; shift;;
        --gpu) gpu=$2; shift;;
        --only) only=$2; shift;;
        --keep) keep=1;;
        --measure-folder) measure=$(realpath -e "$2"); shift;;
        *) sed -n '2,22p' "$0" >&2; exit 2;;
    esac
    shift
done
if [[ -z $pretrained && ,$only, =~ ,(detection|segmentation), ]]; then
    echo "--pretrained DIR is required for detection and segmentation" >&2
    exit 2
fi
if [[ -n $measure && ,$only, != *,goodbad,* ]]; then
    echo "--measure-folder uses the good/defect model: keep goodbad in --only" >&2
    exit 2
fi
if [[ -z $device ]]; then
    if nvidia-smi -L 2>/dev/null | grep -q '^GPU '; then device=cuda; else device=cpu; fi
fi
if [[ $device == cpu ]]; then
    only=$(tr , '\n' <<<"$only" | grep -vx anomaly | paste -sd, -)
    echo "CPU install: anomaly detection needs the CUDA install and is skipped." >&2
fi
if [[ -z $work ]]; then
    work=$(mktemp -d "${TMPDIR:-/tmp}/mv-installed-smoke.XXXXXXXX")
else
    [[ ! -e $work ]] || { echo "--work must not exist yet: $work" >&2; exit 2; }
    mkdir -p -- "$work"
fi
work=$(realpath -e "$work")
checkout=$work/checkout data=$work/data
server=
cleanup() {
    if [[ -n $server ]] && kill -0 "$server" 2>/dev/null; then
        kill -TERM "$server" 2>/dev/null || true
        wait "$server" 2>/dev/null || true
    fi
    if ((keep)); then
        echo "Kept $work (service.log, install.log, data)."
    else
        rm -rf -- "$work"
    fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# 1. The tree a customer receives: HEAD plus uncommitted and new (not ignored) files, as one commit.
#    A throwaway index keeps the developer's own index untouched.
index=$work/smoke-index
GIT_INDEX_FILE=$index git -C "$repo" read-tree HEAD
GIT_INDEX_FILE=$index git -C "$repo" add -A
revision=$(GIT_INDEX_FILE=$index git -C "$repo" write-tree)
rm -f -- "$index"
mkdir -p -- "$checkout"
git -C "$repo" archive "$revision" | tar -x -C "$checkout"
git -C "$checkout" init -q
git -C "$checkout" add -A
git -C "$checkout" -c user.name=smoke -c user.email=smoke@localhost commit -qm "installed smoke $revision"

# 2. The documented install command, with the administrator password on standard input (mode 600 file).
#    Install and service see only what a customer's shell or service unit would: no development environment
#    paths (VISION_AI_PYTHON, MODU_*), no thread limits. Tool and cache locations are kept.
clean=(env -i HOME="$HOME" USER="${USER:-$(id -un)}" LOGNAME="${LOGNAME:-$(id -un)}" PATH="$PATH" LANG=C.UTF-8
       TMPDIR="${TMPDIR:-/tmp}")
for name in LD_LIBRARY_PATH UV_CACHE_DIR UV_PYTHON_INSTALL_DIR UV_TOOL_DIR PIP_CACHE_DIR npm_config_cache \
            XDG_CACHE_HOME PLAYWRIGHT_BROWSERS_PATH; do
    [[ -z ${!name:-} ]] || clean+=("$name=${!name}")
done
mkdir -p -m 700 -- "$data"
install -m 600 /dev/null "$data/admin-password"
python3 -c 'import secrets; print("Smoke-" + secrets.token_urlsafe(18))' > "$data/admin-password"
flags=(MV_DATA="$data" MV_DEVICE="$device" MV_ADMIN=admin)
[[ $device == cuda && ,$only, == *,anomaly,* ]] && flags+=(MV_ENABLE_ANOMALY=1)
echo "Installing into $checkout (device $device) ..."
started=$(date +%s)
if ! (cd "$checkout" && "${clean[@]}" "${flags[@]}" deploy/install < "$data/admin-password") > "$work/install.log" 2>&1; then
    tail -40 "$work/install.log" >&2
    echo "FAIL install (log kept: $work/install.log)" >&2
    keep=1
    exit 1
fi
echo "INSTALL $(($(date +%s) - started)) s"
grep -E '검사 판정|GPU|CPU' "$work/install.log" | tail -3 || true

# 3. Server on a free loopback port with a throwaway certificate, one GPU.
port=$(python3 -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')
mkdir -p -m 700 -- "$data/tls"
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=localhost -addext subjectAltName=DNS:localhost \
    -keyout "$data/tls/server.key" -out "$data/tls/server.crt" >/dev/null 2>&1
if [[ $device == cuda ]]; then
    if [[ -z $gpu ]]; then
        gpu=$(nvidia-smi --query-gpu=index,memory.used --format=csv,noheader,nounits | sort -t, -k2 -n | head -1 | cut -d, -f1)
    fi
    export CUDA_VISIBLE_DEVICES=$(nvidia-smi --query-gpu=uuid --format=csv,noheader -i "$gpu")
else
    export CUDA_VISIBLE_DEVICES=
fi
folders=()
if [[ -n $measure ]]; then
    mkdir -p -- "$work/folders/in"
    cp -r -- "$measure"/. "$work/folders/in/"
    folders=(MODU_INSPECTION_ROOTS="$work/folders")
fi
(cd "$checkout" && exec "${clean[@]}" MV_DATA="$data" MV_DEVICE="$device" CUDA_VISIBLE_DEVICES="$CUDA_VISIBLE_DEVICES" \
    "${folders[@]}" deploy/run --host 127.0.0.1 --port "$port" \
    --origin "https://localhost:$port" --cert "$data/tls/server.crt" --key "$data/tls/server.key") \
    > "$work/service.log" 2>&1 &
server=$!
for ((i = 0; i < 120; i++)); do
    curl --noproxy '*' --cacert "$data/tls/server.crt" -fsS -o /dev/null "https://localhost:$port/health" 2>/dev/null && break
    kill -0 "$server" 2>/dev/null || { tail -40 "$work/service.log" >&2; echo "FAIL service start" >&2; keep=1; exit 1; }
    sleep 1
done
grep -E '검사 판정' "$work/service.log" | tail -1 || true

# 4. The customer journey.
status=0
(cd "$checkout" && .team-backend/bin/python -m scripts.rebuild.installed_smoke "https://localhost:$port" "$data" \
    ${pretrained:+--pretrained "$pretrained"} --only "$only" --device "$device" \
    ${measure:+--measure-folder "$work/folders/in"}) || status=$?
if ((status)); then
    keep=1
    echo "Last service log lines:" >&2
    tail -30 "$work/service.log" >&2
fi
kill -TERM "$server" 2>/dev/null || true
wait "$server" 2>/dev/null || true
server=
if pgrep -f -- "$checkout/.team-" >/dev/null; then
    echo "FAIL worker processes outlived the server: $(pgrep -f -- "$checkout/.team-" | paste -sd' ')" >&2
    status=1
fi
exit "$status"
