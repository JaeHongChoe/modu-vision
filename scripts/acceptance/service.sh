#!/usr/bin/env bash
set -euo pipefail
umask 077
root="${MV_ACCEPTANCE_ROOT:?Set MV_ACCEPTANCE_ROOT}"
checkout=$(git rev-parse --show-toplevel)
cd "$checkout"
export MV_DATA="${MV_DATA:-$root}"
case "$MV_DATA" in "$root"|"$root/restore/acceptance"|"$root/repro") ;; *) exit 2;; esac
export MODU_INSPECTION_ROOTS="$MV_DATA/incoming:$MV_DATA/sorted"
unset VISION_RESOURCE_LEASE_DB
export MV_DEVICE="${MV_DEVICE:-cpu}"
if [[ $MV_DEVICE == cpu ]]; then
    export CUDA_VISIBLE_DEVICES=""
else
    : "${CUDA_VISIBLE_DEVICES:?Select one approved GPU UUID}"
fi
port=28443
case "$MV_DATA" in
    "$root/restore/acceptance") port=28444;;
    "$root/repro") port=28446;;
esac
stop() {
    if [[ ! -f "$MV_DATA/server.pid" ]]; then return; fi
    read -r pid < "$MV_DATA/server.pid"
    if [[ -r /proc/$pid/cmdline ]] && tr '\0' ' ' < "/proc/$pid/cmdline" |
        grep -Fq -- "backend.team_server serve --data $MV_DATA --device"; then
        kill -TERM "$pid"
        for _ in {1..85}; do
            if [[ ! -r /proc/$pid/cmdline ]] ||
                ! tr '\0' ' ' < "/proc/$pid/cmdline" | grep -Fq -- "backend.team_server serve --data $MV_DATA --device"; then
                break
            fi
            sleep 1
        done
        if [[ -r /proc/$pid/cmdline ]] && tr '\0' ' ' < "/proc/$pid/cmdline" |
            grep -Fq -- "backend.team_server serve --data $MV_DATA --device"; then
            return 1
        fi
    fi
    rm -f "$MV_DATA/server.pid"
}
start() {
    if [[ -e "$MV_DATA/server.pid" ]]; then exit 2; fi
    nohup deploy/run --host 127.0.0.1 --port "$port" --origin "https://localhost:$port" \
        --cert "$MV_DATA/tls/server.crt" --key "$MV_DATA/tls/server.key" \
        </dev/null >>"$MV_DATA/server.log" 2>&1 &
    local pid=$!
    echo "$pid" > "$MV_DATA/server.pid"
    for _ in {1..35}; do
        if ! kill -0 "$pid" 2>/dev/null; then break; fi
        if curl -fsS --cacert "$MV_DATA/tls/server.crt" "https://localhost:$port/" >/dev/null 2>&1; then
            return
        fi
        sleep 1
    done
    tail -20 "$MV_DATA/server.log" >&2
    return 1
}
case "${1:-}" in start) start;; stop) stop;; restart) stop; start;; *) exit 2;; esac
