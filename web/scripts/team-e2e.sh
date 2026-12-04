#!/bin/bash
# 팀 서버(로그인·CSRF·HTTPS)를 임시 데이터 폴더로 띄우고 e2e-team을 걷는다. 끝나면 서버와 폴더를 정리한다.
#   MV_E2E_PYTHON=<백엔드 파이썬> scripts/team-e2e.sh        (포트: MV_TEAM_PORT, 기본 8471)
set -euo pipefail
WEB="$(cd "$(dirname "$0")/.." && pwd)"
REPO="$(cd "$WEB/.." && pwd)"
PY="${MV_E2E_PYTHON:-${VISION_AI_PYTHON:?MV_E2E_PYTHON 또는 VISION_AI_PYTHON이 필요합니다}}"
PORT="${MV_TEAM_PORT:-8471}"
TMP="$(mktemp -d "${TMPDIR:-/tmp}/mv-team-e2e-XXXXXX")"
PID=""
cleanup() {
  if [ -n "$PID" ]; then
    kill "$PID" 2>/dev/null || true
    for _ in $(seq 1 20); do kill -0 "$PID" 2>/dev/null || break; sleep 0.5; done
    kill -9 "$PID" 2>/dev/null || true
  fi
  rm -rf "$TMP"
}
trap cleanup EXIT
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=localhost \
  -addext subjectAltName=DNS:localhost -keyout "$TMP/key.pem" -out "$TMP/cert.pem" 2>/dev/null
(cd "$WEB" && VITE_API=http VITE_TEAM_AUTH=1 npx vite build --outDir "$TMP/dist" --emptyOutDir --logLevel warn)
mkdir -p "$TMP/data"
cd "$REPO"
# 서버 프로세스 자체의 번호를 잡는다 (하위 셸이 아니라). 끝날 때 이 프로세스만 정리한다.
CUDA_VISIBLE_DEVICES="" PYTHONPATH="$REPO" "$PY" "$WEB/e2e-assistant/serve.py" \
  --data "$TMP/data" --dist "$TMP/dist" --port "$PORT" --origin "https://localhost:$PORT" \
  --cert "$TMP/cert.pem" --key "$TMP/key.pem" --no-provider >"$TMP/server.log" 2>&1 &
PID=$!
for _ in $(seq 1 120); do curl -skf "https://localhost:$PORT/" >/dev/null && break; sleep 0.5; done
curl -skf "https://localhost:$PORT/" >/dev/null || { tail -30 "$TMP/server.log"; exit 1; }
cd "$WEB"
MV_TEAM_URL="https://localhost:$PORT" MV_TEAM_TEST_PASSWORD="${MV_E2E_PASSWORD:-fixture-password-123}" \
  npx playwright test -c playwright.team.config.ts "$@"
