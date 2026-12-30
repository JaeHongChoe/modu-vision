#!/usr/bin/env bash
# web에서 실행합니다. WALK와 SHOTS는 비어 있는 저장소 밖 절대 경로입니다.
set -euo pipefail
umask 077
: "${WALK:?}" "${SHOTS:?}" "${PORT:?}"
test ! -e "$WALK/team"
[[ $PORT =~ ^[0-9]+$ ]]
command -v ss >/dev/null
test -z "$(ss -Hltn "sport = :$PORT")"
mkdir -p "$WALK" "$SHOTS"
export PYTHONPATH="$(dirname "$PWD")" CUDA_VISIBLE_DEVICES="" MODU_PATCH_ORT_DEVICE=cpu TZ=Asia/Seoul
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 PRETRAINED_WEIGHTS_CACHE_DIR="$WALK/weights"
export VISION_AI_STUDIO_USER_DATA_DIR="$WALK/team" MODU_FLOW_TEMPLATE_DIR="$WALK/flow" MODU_SPLIT_MANIFEST_DIR="$WALK/split" MODU_THUMBNAIL_CACHE_DIR="$WALK/thumb"
unset VISION_RESOURCE_LEASE_DB MODU_V2_TRAINING_PROFILE
WEB="$PWD"
py="${MV_E2E_PYTHON:-$VISION_AI_PYTHON}"
export ENGINEER="q$(openssl rand -hex 4)" OWNER="a$(openssl rand -hex 4)"
export TEMPORARY="$(openssl rand -base64 28)" INITIAL="$(openssl rand -base64 28)"
export MODU_INSPECTION_FOLDERS="$WALK/folders.json" MODU_INSPECTION_ROOTS="$WALK/inputs"
mkdir -p "$WALK/team/projects" "$WALK/team/backups/scheduled"
MODU_SERVICE_ENV=/dev/null "$py" -m backend.team_restore backup "$WALK/team" \
  "$WALK/team/backups/scheduled/$(date -u +%Y%m%dT%H%M%S%NZ).tar.gz" >"$WALK/backup.log" 2>&1
printf '%s\n' "$INITIAL" | "$py" -m backend.team_server init --data "$WALK/team" --admin "$OWNER" >/dev/null
"$py" e2e-tour/parts.py
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=localhost -addext subjectAltName=DNS:localhost -keyout "$WALK/key.pem" -out "$WALK/cert.pem" 2>/dev/null
export URL="https://localhost:$PORT"
"$py" -m backend.team_server serve --data "$WALK/team" --port "$PORT" --origin "$URL" --cert "$WALK/cert.pem" --key "$WALK/key.pem" >"$WALK/server.log" 2>&1 &
pid=$!
trap 'kill "$pid" 2>/dev/null || true; wait "$pid" || true; ss -Hltn "sport = :$PORT"' EXIT
for i in {1..120}; do
  kill -0 "$pid"
  if curl -skf "$URL/" >/dev/null; then break; fi
  sleep 0.5
done
kill -0 "$pid"
curl -skf "$URL/" >/dev/null
echo "team $pid"
node e2e-tour/first-two-days.mjs
(cd "$WALK" && "$py" "$WEB/e2e-tour/check-results.py")
