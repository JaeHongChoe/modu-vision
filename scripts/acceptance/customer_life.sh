#!/usr/bin/env bash
# Owns the service, network namespace and (in C) loop device of a fresh hosted runner.
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted && ${MV_THROWAWAY_MACHINE:-} == 1 ]] || exit 2
umask 077
cd "$(dirname "$0")/../.."
src=$PWD
export MV_RELEASE MV_DATA="$HOME/.local/share/modu-team" MV_TEAM_UNIT=modu-team.service
export XDG_RUNTIME_DIR="/run/user/$(id -u)" LIFE MV_ADMIN=admin
MV_RELEASE=$(git rev-parse HEAD)
old=$(cat scripts/acceptance/published_version)
LIFE=$(mktemp -d "$HOME/life.XXXXXXXX")
export MODU_INSPECTION_ROOTS="$LIFE/line" VISION_AI_STUDIO_USER_DATA_DIR="$LIFE/state"
export MODU_FLOW_TEMPLATE_DIR="$LIFE/flows" MODU_SPLIT_MANIFEST_DIR="$LIFE/splits" MODU_THUMBNAIL_CACHE_DIR="$LIFE/thumbs"
unset VISION_RESOURCE_LEASE_DB
mkdir -p "$LIFE"/{line/in,line/out,tls}
units="$HOME/.config/systemd/user"
config="$HOME/.config/modu-team/env"
origin=https://localhost:8443
step=prepare
result() { echo "RESULT $step: $*"; }
fail() { echo "FAILED $step: $*"; touch "$LIFE/failed"; }
cleanup() {
    local status=$?
    trap - EXIT
    if ((status)); then fail "stopped at line $1 (exit $status)"; fi
    systemctl --user stop modu-team-backup.timer modu-team.service >/dev/null 2>&1 || true
    if [[ -s $LIFE/listener.pid ]]; then
        kill "$(cat "$LIFE/listener.pid")" || true
        sudo ip netns delete receipt
    fi
    [[ ! -f $LIFE/failed ]]
}
trap 'cleanup $LINENO || exit 1' EXIT
api() {
    PYTHONPATH="$src" .team-backend/bin/python "$src/scripts/acceptance/customer_api.py" "$step" "$@" 2>"$LIFE/api.err" ||
        fail "API driver stopped (line $(grep -oE 'line [0-9]+' "$LIFE/api.err" | tail -1))"
}
health() {
    curl -fs --max-time 2 --cacert "$MV_DATA/tls/server.crt" "$origin/health" | jq -r .revision
}
ready() {
    local revision
    for _ in {1..45}; do
        if revision=$(health); then
            result "running revision=$revision"
            [[ $revision == "$1" ]] || fail "expected $1"
            return 0
        fi
        sleep 1
    done
    fail "no HTTPS answer, status=$(systemctl --user show modu-team -p ExecMainStatus --value)"
    return 1
}
listener() {
    # A directly connected pair, no route beyond this machine. The product refuses loopback webhooks.
    local host peer
    host=$(printf '%d.%d.%d.%d' 10 221 18 1)
    peer=${host%.*}.2
    sudo ip netns add receipt
    sudo ip link add life0 type veth peer name life1 netns receipt
    sudo ip addr add "$host/30" dev life0
    sudo ip link set life0 up
    sudo ip -n receipt addr add "$peer/30" dev life1
    sudo ip -n receipt link set life1 up
    openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=localhost -addext "subjectAltName=IP:$peer" \
        -keyout "$LIFE/key" -out "$LIFE/ca.crt" 2>/dev/null
    printf 'https://%s:9443' "$peer" > "$LIFE/url"
    sudo ip netns exec receipt sudo -u "$USER" python3 "$src/scripts/acceptance/customer_api.py" listen "$LIFE" "$peer" \
        >"$LIFE/listener.log" 2>&1 &
    printf 'MODU_WEBHOOK_ALLOWLIST=%s\nSSL_CERT_FILE=%s/ca.crt\n' "$peer" "$LIFE" >> "$config"
}
certificate() {
    mkdir -p "$MV_DATA/tls"
    openssl req -x509 -newkey rsa:3072 -nodes -days 30 -subj /CN=localhost \
        -addext subjectAltName=DNS:localhost,IP:127.0.0.1 \
        -keyout "$MV_DATA/tls/server.key" -out "$MV_DATA/tls/server.crt" 2>/dev/null
    cp "$MV_DATA/tls/server.crt" "$LIFE/tls/"
}
register() {
    MV_TIMEZONE=UTC deploy/install-service --host 127.0.0.1 --port 8443 --origin "$origin" \
        --cert "$MV_DATA/tls/server.crt" --key "$MV_DATA/tls/server.key" >"$LIFE/register" 2>&1 ||
        fail "register exit=$?"
    # The published unit exits with status 218 on stock Ubuntu 24.04 (docs/deploy.md §3).
    sleep 3
    if [[ $(systemctl --user show modu-team -p ExecMainStatus --value) == 218 ]]; then
        fail "published unit status=218, retry without ProtectKernelModules as in section 3"
        sed -i '/^ProtectKernelModules=yes$/d' "$units/modu-team.service"
        systemctl --user daemon-reload
        systemctl --user restart modu-team
    fi
}
install_code() {
    cp "$LIFE/admin-password" "$LIFE/init"
    local rc=0
    MV_YES=1 MV_DEVICE=cpu MV_INSPECTION_DEVICE=cpu MV_ENABLE_OCR=0 deploy/install <"$LIFE/init" >"$LIFE/install" 2>&1 || rc=$?
    rm "$LIFE/init"
    result "install exit=$rc"
    return "$rc"
}
first_day() {
    step=first-day
    git clone -q "$src" "$HOME/modu-vision"
    cd "$HOME/modu-vision"
    git checkout -q --detach "$old"
    deploy/check-prerequisites >"$LIFE/prerequisites" 2>&1 || result "prerequisites exit=$?"
    install_code
    certificate
    register
    ready "$old"
    api login
    systemctl --user is-active --quiet modu-team-backup.timer || fail "timer off"
    result "scheduled backup=$(systemctl --user is-enabled modu-team-backup.timer)"
    printf 'MODU_INSPECTION_ROOTS=%s\n' "$MODU_INSPECTION_ROOTS" >> "$config"
    listener
    systemctl --user restart modu-team
    ready "$old"
}
backup() {
    local rc=0
    deploy/backup --stop-service "$LIFE/$1.tar.gz" >"$LIFE/$1.log" 2>&1 || rc=$?
    result "backup exit=$rc bytes=$(stat -c %s "$LIFE/$1.tar.gz" || echo 0)"
    if ((rc)); then fail "backup failed"; fi
    ready "$(git rev-parse HEAD)"
}
upgrade() {
    local upgrade_tool rc=0
    systemctl --user stop modu-team-backup.timer
    git fetch -q origin
    upgrade_tool=$(mktemp)
    git show "${MV_RELEASE}:deploy/upgrade" > "$upgrade_tool"
    python3 "$src/scripts/acceptance/customer_run.py" "$step" bash "$upgrade_tool" "$PWD" "$PWD/deploy/teamctl" "$MV_RELEASE" || rc=$?
    rm -f "$upgrade_tool"
    if ((rc)); then fail "upgrade exit=$rc"; fi
    ready "$MV_RELEASE"
    systemctl --user start modu-team-backup.timer
    [[ $(git rev-parse HEAD) == "$MV_RELEASE" ]]
}
openssl rand -hex 24 > "$LIFE/admin-password"
first_day
step=work
api work
step=snapshot
api save before
step=backup
backup published
step=update
api admin
upgrade
api admin
step=compare
api compare before
