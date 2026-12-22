#!/bin/bash
# 화면 순회: 진짜 팀 서버를 띄우고, 역할마다 계정을 만들어 고객이 보는 화면을 실제 자료로 찍는다.
#   scripts/screen-tour.sh npx playwright test -c playwright.tour.config.ts [부분 이름]
# 자료는 MV_TOUR_DATA에 남아 다음 부분이 이어 쓴다. 처음부터 다시 하려면 MV_TOUR_FRESH=1. 그림은 MV_TOUR_OUT.
# 학습은 CPU에서 한다. 도우미는 시험용 공급자만 쓰며 밖으로 보내는 것은 없다. 자세한 것은 e2e-tour/README.md.
set -euo pipefail
WEB="$(cd "$(dirname "$0")/.." && pwd)"
REPO="$(cd "$WEB/.." && pwd)"
PY="${MV_E2E_PYTHON:-${VISION_AI_PYTHON:?MV_E2E_PYTHON 또는 VISION_AI_PYTHON이 필요합니다}}"
: "${MV_TOUR_DATA:?자료 폴더(MV_TOUR_DATA)를 정하십시오. 이 폴더는 순회가 만들고 지웁니다.}"
: "${MV_TOUR_OUT:?그림 폴더(MV_TOUR_OUT)를 정하십시오.}"
PORT="${MV_TOUR_PORT:-8497}"
umask 077
if [ "${MV_TOUR_FRESH:-0}" = 1 ] && [ -e "$MV_TOUR_DATA/tour-folder" ]; then rm -rf "$MV_TOUR_DATA"; fi
mkdir -p "$MV_TOUR_DATA" "$MV_TOUR_OUT"
touch "$MV_TOUR_DATA/tour-folder"
TOUR="$(realpath "$MV_TOUR_DATA")"
RUN="$TOUR/run"
mkdir -p "$RUN" "$TOUR/share/in" "$TOUR/share/out"
PID=""
stop_server() {
  [ -n "$PID" ] || return 0
  kill "$PID" 2>/dev/null || true
  for _ in $(seq 1 80); do kill -0 "$PID" 2>/dev/null || break; sleep 0.5; done
  kill -9 "$PID" 2>/dev/null || true
  PID=""
}
trap stop_server EXIT
[ -s "$RUN/cert.pem" ] || openssl req -x509 -newkey rsa:2048 -nodes -days 30 -subj /CN=localhost \
  -addext subjectAltName=DNS:localhost -keyout "$RUN/key.pem" -out "$RUN/cert.pem" 2>/dev/null
# 팀 서버는 web/dist를 보여 준다. 같은 커밋으로 만든 것이 있으면 다시 만들지 않는다.
HEAD="$(git -C "$REPO" rev-parse HEAD)"
if [ "$(cat "$WEB/dist/.tour-head" 2>/dev/null)" != "$HEAD" ]; then
  (cd "$WEB" && VITE_API=http VITE_TEAM_AUTH=1 npx vite build --outDir dist --emptyOutDir --logLevel warn)
  echo "$HEAD" >"$WEB/dist/.tour-head"
fi
export PYTHONPATH="$REPO" CUDA_VISIBLE_DEVICES="" MODU_INSPECTION_ROOTS="$TOUR/share" \
  PRETRAINED_WEIGHTS_CACHE_DIR="$RUN/weights" MODU_PATCH_ORT_DEVICE=cpu MV_RUNNING_REVISION="$HEAD"
# 붐비는 서버에서 스레드를 많이 쓰면 학습이 오히려 느려진다.
export OMP_NUM_THREADS="${MV_TOUR_THREADS:-4}" OPENBLAS_NUM_THREADS=1
export TZ="${MV_TOUR_TZ:-Asia/Seoul}"
unset VISION_RESOURCE_LEASE_DB MODU_V2_TRAINING_PROFILE
cd "$REPO"
if [ ! -d "$TOUR/team" ]; then
  # 첫 관리자의 비밀번호는 여기서 새로 만들고 자료 폴더 안에만 둔다.
  "$PY" -c 'import secrets; print("harbour " + secrets.token_hex(12))' >"$RUN/admin-password"
  "$PY" -m backend.team_server init --data "$TOUR/team" --admin admin <"$RUN/admin-password"
fi
# 백업은 서버가 멈춘 동안에만 만든다. 관리 화면의 백업·복원 점검을 실제 파일로 보려고 시작 전에 하나 만든다.
if [ "${MV_TOUR_BACKUP:-0}" = 1 ]; then
  mkdir -p "$TOUR/team/backups/scheduled"
  # 서비스로 설치한 것이 아니므로 서비스 환경 파일은 없다. 이 서버의 다른 설치를 읽지 않게 /dev/null을 준다.
  MODU_SERVICE_ENV=/dev/null MV_BACKUP_KIND=scheduled MV_DATA="$TOUR/team" VISION_AI_PYTHON="$PY" \
    deploy/backup "$TOUR/team/backups/scheduled/$(date -u +%Y%m%dT%H%M%S%NZ).tar.gz"
fi
"$PY" web/e2e-tour/serve.py serve --data "$TOUR/team" --port "$PORT" --origin "https://localhost:$PORT" \
  --cert "$RUN/cert.pem" --key "$RUN/key.pem" >>"$RUN/server.log" 2>&1 &
PID=$!
for _ in $(seq 1 480); do
  curl -skf "https://localhost:$PORT/" >/dev/null && break
  kill -0 "$PID" 2>/dev/null || { tail -30 "$RUN/server.log"; exit 1; }
  sleep 0.5
done
curl -skf "https://localhost:$PORT/" >/dev/null || { tail -30 "$RUN/server.log"; exit 1; }
cd "$WEB"
export MV_TOUR_URL="https://localhost:$PORT" MV_TOUR_DATA="$TOUR" MV_TOUR_OUT MV_E2E_PYTHON="$PY"
"$@"
