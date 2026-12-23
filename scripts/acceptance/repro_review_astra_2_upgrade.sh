#!/usr/bin/env bash
# REPRODUCTION harness from the independent review of the polish branch (2026-12-17).
# Install OLD, seed data with OLD code, start it, upgrade to NEW with NEW's deploy/upgrade, then compare.
# No systemd unit is registered: a small controller starts deploy/run in its own process group.
# Usage (development server, private TMPDIR):  repro_review_astra_2_upgrade.sh OLD_COMMIT NEW_COMMIT
# The service is always stopped. The private test folder remains available for log inspection.
set -euo pipefail
umask 077
old=${1:?old commit}
new=${2:?new commit}
checkout=$(git rev-parse --show-toplevel)
here="$checkout/scripts/acceptance"
root=$(mktemp -d "${TMPDIR:?Set TMPDIR to a private scratch directory.}/upgrade.XXXXXXXX")
echo "root: $root"

stop_disposable_service() {
    if [[ -x "$root/controller" && -f "$root/service.pid" ]]; then
        "$root/controller" stop
    fi
}
trap stop_disposable_service EXIT

git clone --quiet --shared --no-checkout "$checkout" "$root/install"
cd "$root/install"
git checkout --quiet --detach "$old"
export MV_DATA="$root/data" MV_DEVICE=cpu CUDA_VISIBLE_DEVICES=""
export OPENBLAS_NUM_THREADS=2 OMP_NUM_THREADS=2
export MV_TIMEZONE=UTC  # the time heading of the new CSV; the old release cannot tell its zone
unset VISION_AI_PYTHON
for flag in ANOMALY OCR OCR_SERVER OCR_TRAIN RFDETR_OBB ENHANCEMENT; do
    export "MV_ENABLE_$flag=0"
done
# Only feed the disposable initial credential to the installer.
admin_password=$(openssl rand -hex 20)Aa1!
printf "%s\n" "$admin_password" | deploy/install > "$root/install-old.log" 2>&1
unset admin_password
echo "installed $(git rev-parse --short HEAD)"

export PYTHONPATH="$PWD" MODU_GETITUNE_PYTHON="$PWD/.team-engine/bin/python"
.team-backend/bin/python "$here/repro_review_astra_2_upgrade.py" seed "$MV_DATA" "$root/snapshot.json" > "$root/seed.json"
.team-backend/bin/python "$here/upgrade_fixture.py" seed "$MV_DATA" "$root/fixture.json" --expanded-trial-csv > "$root/fixture-seed.log" 2>&1
echo "seeded"

port=$(.team-backend/bin/python -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')
echo "$port" > "$root/port"
mkdir -p "$MV_DATA/tls"
openssl req -x509 -newkey rsa:2048 -nodes -days 3 -subj /CN=localhost -addext subjectAltName=DNS:localhost \
    -keyout "$MV_DATA/tls/server.key" -out "$MV_DATA/tls/server.crt" 2>/dev/null
cat > "$root/controller" <<EOF
#!/usr/bin/env bash
set -euo pipefail
case "\${1:-}" in
start)
    cd "$root/install"
    MV_DATA="$MV_DATA" MV_DEVICE=cpu CUDA_VISIBLE_DEVICES= PRETRAINED_WEIGHTS_CACHE_DIR="$MV_DATA/state/getitune-weights" \
        setsid nohup deploy/run --host 127.0.0.1 --port $port --origin https://localhost:$port \
        --cert "$MV_DATA/tls/server.crt" --key "$MV_DATA/tls/server.key" >> "$root/service.log" 2>&1 < /dev/null &
    echo \$! > "$root/service.pid" ;;
stop)
    if [[ -f "$root/service.pid" ]]; then
        pid=\$(cat "$root/service.pid")
        kill -TERM -- -\$pid 2>/dev/null || true
        for _ in \$(seq 90); do kill -0 \$pid 2>/dev/null || break; sleep 1; done
        kill -KILL -- -\$pid 2>/dev/null || true
        rm -f "$root/service.pid"
    fi ;;
*) exit 2 ;;
esac
EOF
chmod 700 "$root/controller"

health() {
    for ((attempt=0; attempt<120; attempt++)); do
        if curl --silent --fail --cacert "$MV_DATA/tls/server.crt" "https://localhost:$port/health" > "$root/health.json"; then
            .team-backend/bin/python -c 'import json,sys; r=json.load(open(sys.argv[1]))["revision"]; print("health", r[:12]); assert r == sys.argv[2], r' \
                "$root/health.json" "$(git rev-parse "$1")"
            return
        fi
        sleep 1
    done
    echo "Service did not become ready." >&2
    return 1
}

"$root/controller" start
health "$old"
# This installation has no service environment file; a backup refuses unless that is said.
export MODU_SERVICE_ENV=/dev/null
git show "$new:deploy/upgrade" > "$root/upgrade"
chmod 700 "$root/upgrade"
set +e
"$root/upgrade" "$PWD" "$root/controller" "$new" > "$root/upgrade.log" 2>&1
rc=$?
set -e
echo "upgrade exit $rc"
if [[ $rc -eq 3 ]]; then
    "$root/upgrade" --ack-pretrained-removal "$PWD" "$root/controller" "$new" >> "$root/upgrade.log" 2>&1
    echo "upgrade with acknowledgement exit 0"
elif [[ $rc -eq 4 ]]; then
    # The new release refuses the model that was trained on 16-bit photos, so its photos have no answer to compare. The
    # switch is blocked and returned until an administrator accepts exactly that; here the script does, without a terminal.
    health "$old"
    mkdir "$root/tools"
    git show "$new:backend/upgrade_comparison.py" > "$root/tools/upgrade_comparison.py"
    .team-backend/bin/python - "$root/tools" "$MV_DATA" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import upgrade_comparison as comparison
data = Path(sys.argv[2])
report = comparison.recent(data)[0]
assert {(item["kind"], item["projectName"]) for item in report["blocks"]} == {
    ("not_compared", "갱신 16비트"), ("too_few", "갱신 16비트")}, report["blocks"]
comparison.approve(data, report["id"], "admin", "16비트 사진으로 학습한 모델은 새 버전에서 쓰지 않습니다.")
PY
    "$root/upgrade" "$PWD" "$root/controller" "$new" >> "$root/upgrade.log" 2>&1
    echo "blocked for the 16-bit model only, returned, accepted; upgrade exit 0"
elif [[ $rc -ne 0 ]]; then
    exit "$rc"
fi
grep -q '양품 이름표 확인 예정' "$root/upgrade.log"
health "$new"
"$root/controller" stop
.team-backend/bin/python "$here/repro_review_astra_2_upgrade.py" compare "$MV_DATA" "$root/snapshot.json" > "$root/compare.json" 2> "$root/compare.err"
echo "upgrade compatibility checks passed"
.team-backend/bin/python "$here/upgrade_fixture.py" compare "$MV_DATA" "$root/fixture.json" --expect-undesignated > "$root/fixture-compare.log" 2>&1
echo "fixture compare exit 0"
"$root/controller" start
health "$new"
"$root/controller" stop
echo "verified restart and stopped the disposable service"
