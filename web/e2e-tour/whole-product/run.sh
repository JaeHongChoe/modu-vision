#!/usr/bin/env bash
# 팀 서버 한 대에 여러 날의 실제 자료를 채우고 모든 화면을 찍습니다. web에서 실행합니다.
#   WALK=<빈 폴더> SHOTS=<캡처 폴더> PORT=<빈 포트> VISA=<VisA 폴더> YOLOX=<파일> MSCAN=<파일> bash e2e-tour/whole-product/run.sh [prepare|build|serve|walk|look|all]
#   prepare: 사진과 8일치 자료 · build: 웹 빌드 · serve: 채운 서버를 띄우고 기다림 · walk: 빌드하고 모든 화면을 걸음 · look <이름>: 빌드해 둔 웹으로 그 장면만 다시 찍음 · all(기본): prepare와 walk
set -euo pipefail
umask 077
: "${WALK:?}" "${PORT:?}"
HERE="$PWD/e2e-tour/whole-product"
PY="${MV_E2E_PYTHON:-$VISION_AI_PYTHON}"
export WALK URL="https://localhost:$PORT" PYTHONPATH="$(dirname "$PWD")" PYTHONUNBUFFERED=1
export CUDA_VISIBLE_DEVICES="" MODU_PATCH_ORT_DEVICE=cpu TZ=Asia/Seoul MV_TIMEZONE=Asia/Seoul OMP_NUM_THREADS=4
export PRETRAINED_WEIGHTS_CACHE_DIR="$WALK/weights" MODU_INSPECTION_ROOTS="$WALK/line" MODU_SERVICE_ENV=/dev/null
unset VISION_RESOURCE_LEASE_DB MODU_V2_TRAINING_PROFILE
PID=""
DIST=blank
[ ! -e "$WALK/dist/index.html" ] || DIST=dist
stop() {
  [ -n "$PID" ] || return 0
  kill "$PID" 2>/dev/null || true
  wait "$PID" 2>/dev/null || true
  PID=""
}
trap stop EXIT
start() { # 벽시계를 옮길 날수
  test -z "$(ss -Hltn "sport = :$PORT")"
  MV_TOUR_SHIFT=$(($1 * 86400)) LD_PRELOAD="$WALK/clock.so" "$PY" "$HERE/serve.py" --data "$WALK/team" --dist "$WALK/$DIST" \
    --port "$PORT" --cert "$WALK/cert.pem" --key "$WALK/key.pem" ${ASSISTANT:+--assistant} >>"$WALK/server.log" 2>&1 &
  PID=$!
  for _ in $(seq 1 180); do
    kill -0 "$PID"
    curl -skf "$URL/" >/dev/null && return
    sleep 0.5
  done
  return 1
}
prepare() {
  test ! -e "$WALK/team"
  mkdir -p "$WALK/blank/assets" "$WALK/team/projects" "$WALK/line/in" "$WALK/line/out"
  gcc -shared -fPIC -O2 -o "$WALK/clock.so" "$HERE/clock.c" -ldl
  openssl req -x509 -newkey rsa:2048 -nodes -days 90 -subj /CN=localhost -addext subjectAltName=DNS:localhost \
    -keyout "$WALK/key.pem" -out "$WALK/cert.pem" 2>/dev/null
  # 검출·분할의 운영 모델에는 승인한 사전 학습 파일이 필요하다. 받아 오지 않고 있는 것만 넣는다.
  mkdir -p "$WALK/weights"
  cp "${YOLOX:?}" "$WALK/weights/yolox_tiny_8x8.pth"
  cp "${MSCAN:?}" "$WALK/weights/mscan_t_20230227-119e8c9f.pth"
  # 자료는 화면 없이 채운다. 빌드는 그와 따로 해도 된다.
  echo '<!doctype html><title>tour</title>' >"$WALK/blank/index.html"
  [ -e "$WALK/photos/facts.json" ] || VISA="${VISA:?}" "$PY" "$HERE/photos.py"
  "$PY" -c 'import json,secrets,sys; json.dump({"admin":{"name":"choi.admin","password":secrets.token_urlsafe(18)}},open(sys.argv[1],"w"))' "$WALK/people.json"
  "$PY" -c 'import json,sys; print(json.load(open(sys.argv[1]))["admin"]["password"])' "$WALK/people.json" |
    "$PY" -m backend.team_server init --data "$WALK/team" --admin choi.admin >/dev/null
  days
}
build() { VITE_API=http VITE_TEAM_AUTH=1 npm run build -- --outDir "$WALK/dist" --emptyOutDir --logLevel warn; }
days() {
  for day in $(seq "${FROM:-0}" 7); do
    if [ "$day" = 7 ]; then # 밤사이의 예약 백업 하나
      mkdir -p "$WALK/team/backups/scheduled"
      "$PY" -m backend.team_restore backup "$WALK/team" "$WALK/team/backups/scheduled/$(date -u +%Y%m%dT%H%M%S%NZ).tar.gz" >"$WALK/backup.log" 2>&1
    fi
    start $((day - 7))
    "$PY" "$HERE/seed.py" "$day"
    stop
  done
}
walk() { # 자료를 바꾸는 세 가지 일은 화면을 다 찍은 뒤에 한다
  export ASSISTANT=1
  local failed=0 tour="npx playwright test -c e2e-tour/whole-product/playwright.config.ts"
  build
  DIST=dist
  start 0
  "$PY" "$HERE/seed.py" 8
  $tour pages reading states dialogs || failed=1
  $tour extras || failed=1
  $tour jobs || failed=1
  return $failed
}
look() { # 이름의 정규식
  DIST=dist
  start 0
  npx playwright test -c e2e-tour/whole-product/playwright.config.ts --grep "$1"
}
case "${1:-all}" in
  prepare) prepare ;;
  days) days ;;
  build) build ;;
  serve) DIST=dist; start 0; echo "server $PID"; [ -n "${LIVE:-}" ] && "$PY" "$HERE/seed.py" 8; wait "$PID" ;;
  walk) walk ;;
  look) look "${2:?}" ;;
  all) prepare; walk ;;
esac
