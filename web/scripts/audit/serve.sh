#!/bin/bash
# 실제 데이터로 화면을 점검할 때 쓰는 백엔드와 웹(운영 빌드)을 띄우고 끈다. 개발 서버 전용.
#   scripts/audit/serve.sh start   # 백엔드 :${AUDIT_BACKEND_PORT:-18765}, 웹 :${AUDIT_WEB_PORT:-15174}
#   scripts/audit/serve.sh stop
# 데이터는 $AUDIT_DIR(기본 $TMPDIR/audit) 아래에만 쓴다. 학습은 CPU, 사전학습 가중치를 쓴다.
set -euo pipefail
WEB="$(cd "$(dirname "$0")/../.." && pwd)"
REPO="$(cd "$WEB/.." && pwd)"
# AUDIT_WEB_SRC: 다른 판의 web/ 원본으로 빌드한다 (예: 고치기 전 커밋을 git archive로 푼 폴더). 백엔드는 이 저장소의 것.
BUILD_SRC="${AUDIT_WEB_SRC:-$WEB}"
DIR="${AUDIT_DIR:-${TMPDIR:-/tmp}/audit}"
BP="${AUDIT_BACKEND_PORT:-18765}"
WP="${AUDIT_WEB_PORT:-15174}"
mkdir -p "$DIR"

stop() {
  for f in "$DIR"/web.pid "$DIR"/backend.pid; do
    [ -f "$f" ] || continue
    pid=$(cat "$f")
    kill -TERM -- "-$pid" 2>/dev/null || kill -TERM "$pid" 2>/dev/null || true
    for _ in $(seq 1 30); do kill -0 "$pid" 2>/dev/null || break; sleep 0.5; done
    kill -KILL -- "-$pid" 2>/dev/null || true
    rm -f "$f"
  done
}

case "${1:-}" in
  stop) stop ;;
  start)
    stop
    [ -f "$DIR/token" ] || head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n' >"$DIR/token"
    TOKEN=$(cat "$DIR/token")
    mkdir -p "$DIR/projects"
    (
      cd "$REPO"
      export VISION_AI_STUDIO_USER_DATA_DIR="$DIR/data" MODU_FLOW_TEMPLATE_DIR="$DIR/flow" \
        MODU_SPLIT_MANIFEST_DIR="$DIR/splits" MODU_THUMBNAIL_CACHE_DIR="$DIR/thumb" \
        VISION_AI_STUDIO_API_TOKEN="$TOKEN" CUDA_VISIBLE_DEVICES="" MODU_GETITUNE_PRETRAINED=1 \
        PYTHONUNBUFFERED=1
      unset VISION_RESOURCE_LEASE_DB MODU_V2_TRAINING_PROFILE
      setsid nohup "$VISION_AI_PYTHON" -m backend.main --project-dir "$DIR/projects" --device cpu \
        --port "$BP" >"$DIR/backend.log" 2>&1 </dev/null &
      echo $! >"$DIR/backend.pid"
    )
    for _ in $(seq 1 240); do curl -sf "http://127.0.0.1:$BP/health" >/dev/null && break; sleep 0.5; done
    curl -sf "http://127.0.0.1:$BP/health" >/dev/null || { tail -30 "$DIR/backend.log"; exit 1; }
    (
      cd "$BUILD_SRC"
      [ -e node_modules ] || ln -s "$WEB/node_modules" node_modules
      export VITE_API=http MV_BACKEND_URL="http://127.0.0.1:$BP" MV_BACKEND_TOKEN="$TOKEN"
      npx vite build --outDir "$DIR/dist" --emptyOutDir --logLevel warn
      setsid nohup npx vite preview --outDir "$DIR/dist" --host 127.0.0.1 --port "$WP" --strictPort \
        >"$DIR/web.log" 2>&1 </dev/null &
      echo $! >"$DIR/web.pid"
    )
    for _ in $(seq 1 60); do curl -sf "http://127.0.0.1:$WP/" >/dev/null && break; sleep 0.5; done
    echo "backend http://127.0.0.1:$BP  web http://127.0.0.1:$WP  data $DIR"
    ;;
  *) echo "usage: $0 start|stop" >&2; exit 2 ;;
esac
