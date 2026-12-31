#!/usr/bin/env bash
# Run on a disposable Linux development host with a user systemd manager.
set -euo pipefail
umask 077

checkout=$(git rev-parse --show-toplevel)
release=$(git -C "$checkout" rev-parse HEAD)
fixture="$checkout/scripts/acceptance/upgrade_fixture.py"
previous=b39ebfa3
root=$(mktemp -d "${TMPDIR:?Set TMPDIR to a private scratch directory.}/modu-upgrade.XXXXXXXX")
unit="modu-upgrade-${root##*.}.service"
cleanup() {
    if [[ $linked == yes ]]; then
        systemctl --user show "$unit" -p MainPID -p ControlPID -p ActiveState
        systemctl --user stop "$unit" || return
        systemctl --user show "$unit" -p MainPID -p ControlPID -p ActiveState
        systemctl --user disable --runtime "$unit" || return
        systemctl --user daemon-reload || return
    fi
    rm -rf -- "$root"
}
linked=no
trap cleanup EXIT

git clone --quiet --shared --no-checkout "$checkout" "$root/install"
cd "$root/install"
git checkout --quiet --detach "$previous"
export MV_DATA="$root/data" MV_DEVICE=cpu CUDA_VISIBLE_DEVICES=""
export MV_TEAM_UNIT="$unit" UV_CACHE_DIR="$root/uv-cache" npm_config_cache="$root/npm-cache"
export OPENBLAS_NUM_THREADS=2 OMP_NUM_THREADS=2
export MV_TIMEZONE=UTC  # the time heading of the new CSV; the old release cannot tell its zone
unset VISION_AI_PYTHON
for flag in ANOMALY OCR OCR_SERVER OCR_TRAIN RFDETR_OBB ENHANCEMENT; do
    export "MV_ENABLE_$flag=0"
done
admin_password=$(openssl rand -base64 30)
printf "%s\n" "$admin_password" | deploy/install
export PYTHONPATH="$PWD" MODU_GETITUNE_PYTHON="$PWD/.team-engine/bin/python"
.team-backend/bin/python "$fixture" seed "$MV_DATA" "$root/snapshot.json" --expanded-trial-csv

port=$(.team-backend/bin/python -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')
origin="https://localhost:$port"
mkdir -p "$MV_DATA/tls"
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=localhost \
    -addext subjectAltName=DNS:localhost -keyout "$MV_DATA/tls/server.key" \
    -out "$MV_DATA/tls/server.crt" 2>/dev/null
cat > "$root/env" <<EOF
MV_DATA=$MV_DATA
MV_DEVICE=cpu
CUDA_VISIBLE_DEVICES=
PRETRAINED_WEIGHTS_CACHE_DIR=$MV_DATA/state/getitune-weights
EOF
export MODU_SERVICE_ENV="$root/env"  # the backups ask what this service is set to, not the one of this account
sed -e "s|%h/modu-vision|$PWD|g" \
    -e "s|%h/.config/modu-team/env|$root/env|g" \
    -e "s|%h/.local/share/modu-team|$MV_DATA|g" \
    -e "s|8443|$port|g" \
    -e 's|--port|--host 127.0.0.1 --port|' deploy/modu-team.service > "$root/$unit"
systemctl --user link --runtime "$root/$unit"
linked=yes

health() {
    for ((attempt=0; attempt<60; attempt++)); do
        if curl --silent --fail --cacert "$MV_DATA/tls/server.crt" "$origin/health" > "$root/health.json"; then
            .team-backend/bin/python -c \
                'import json, sys; assert json.load(open(sys.argv[1]))["revision"] == sys.argv[2]' \
                "$root/health.json" "$1"
            return
        fi
        sleep 1
    done
    systemctl --user status "$unit" --no-pager
    return 1
}

login() {
    printf "%s\n" "$admin_password" | .team-backend/bin/python -c '
import sys
import httpx

origin, certificate = sys.argv[1:]
with httpx.Client(base_url=origin, verify=certificate, headers={"Origin": origin},
                  trust_env=False) as client:
    client.post("/api/session/login", json={"username": "admin", "password": sys.stdin.readline().strip()}).raise_for_status()
    client.get("/api/session/me").raise_for_status()
' "$origin" "$MV_DATA/tls/server.crt"
}
deploy/teamctl start
health "$(git rev-parse HEAD)"
login
# Run the supplied upgrade helper from outside the installation it replaces.
git show "$release:deploy/upgrade" > "$root/upgrade"
chmod 700 "$root/upgrade"
if "$root/upgrade" "$PWD" "$PWD/deploy/teamctl" "$release"; then
    echo "Expected the upgrade to require acknowledgement for unapproved designated models." >&2
    exit 1
else
    test "$?" -eq 3
fi
health "$(git rev-parse HEAD)"
"$root/upgrade" --ack-pretrained-removal "$PWD" "$PWD/deploy/teamctl" "$release"
health "$release"
login
deploy/teamctl stop
.team-backend/bin/python "$fixture" compare "$MV_DATA" "$root/snapshot.json" --expect-undesignated
# A backup the new release takes after the upgrade holds its new tables; it must restore into an empty
# folder and compare the same way.
deploy/backup "$root/after-upgrade.tar.gz"
MV_DATA="$root/restored-after" deploy/restore "$root/after-upgrade.tar.gz"
.team-backend/bin/python "$fixture" compare "$root/restored-after" "$root/snapshot.json" --expect-undesignated
archives=("$MV_DATA"/backups/*.tar.gz)
test "${#archives[@]}" -eq 1
MV_DATA="$root/restored" deploy/restore "${archives[0]}"
.team-backend/bin/python "$fixture" compare "$root/restored" "$root/snapshot.json"
# Start the service with its environment pointing at the fresh restore.
sed -i "s|$MV_DATA|$root/restored|g" "$root/env"
deploy/teamctl start
health "$release"
login
deploy/teamctl stop
unset admin_password

project_hashes() {
    (cd "$MV_DATA/projects" && find . -type f -print0 | sort -z | xargs -0 -r sha256sum)
}
if [[ -x deploy/compare-readings ]]; then
    project_hashes > "$root/before.sha256"
    read -r project model < <(.team-backend/bin/python -c '
import json, sys
project = json.load(open(sys.argv[1]))["projects"][0]
print(project["base"].split("/")[-1], project["model"].split("/")[-1])
' "$root/snapshot.json")
    deploy/compare-readings "$project" "${archives[0]}" --model "$model" > "$root/comparison.jsonl"
    project_hashes > "$root/after.sha256"
    cmp "$root/before.sha256" "$root/after.sha256"
    .team-backend/bin/python -c '
import json, sys
records = [json.loads(line) for line in open(sys.argv[1])]
last = records[-1]["summary"]
assert last["compared"] == 1 and last["unavailable"] == 0, (
    last, [item.get("unavailable") for item in records[:-1]]
)
print("Read-only replay compared one stored photo.")
' "$root/comparison.jsonl"
fi
