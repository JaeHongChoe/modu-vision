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
IDP=""
cleanup() {
  if [ -n "$IDP" ]; then kill "$IDP" 2>/dev/null || true; fi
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
mkdir -p "$TMP/data/projects" "$TMP/data/backups/scheduled"
cd "$REPO"
# 복원 점검(server-care.spec.ts)이 대조할 예약 백업 하나. 서버가 켜진 뒤에는 만들 수 없다.
# No service runs here, so there is no file of its settings to ask which secrets a backup leaves out.
MODU_SERVICE_ENV=/dev/null "$PY" -m backend.team_restore backup "$TMP/data" \
  "$TMP/data/backups/scheduled/20261221T030000000000000Z.tar.gz" >"$TMP/backup.log" 2>&1 ||
  { cat "$TMP/backup.log"; exit 1; }
# 사내 계정 로그인: 이 서버의 127.0.0.1에서만 받는 시험용 OIDC 공급자. 팀 서버(localhost)와 다른 사이트다.
# 클라이언트 암호는 실행할 때마다 새로 만들어 임시 폴더에만 둔다.
mkdir -p "$TMP/idp"
"$PY" -c 'import secrets; print(secrets.token_urlsafe(24))' >"$TMP/idp/client-secret"
PYTHONPATH="$REPO" "$PY" -m backend.tests.oidc_provider --out "$TMP/idp" --host 127.0.0.1 \
  --client-id modu-team-e2e --client-secret="$(cat "$TMP/idp/client-secret")" \
  --redirect-uri "https://localhost:$PORT/api/session/sso/callback" >"$TMP/idp.log" 2>&1 &
IDP=$!
for _ in $(seq 1 40); do [ -s "$TMP/idp/port" ] && break; sleep 0.25; done
[ -s "$TMP/idp/port" ] || { cat "$TMP/idp.log"; exit 1; }
export MODU_OIDC_ISSUER="https://127.0.0.1:$(cat "$TMP/idp/port")" MODU_OIDC_CLIENT_ID=modu-team-e2e \
  MODU_OIDC_CLIENT_SECRET_FILE="$TMP/idp/client-secret" MODU_OIDC_CA_FILE="$TMP/idp/cert.pem" \
  MODU_OIDC_NAME="사내 계정" MODU_OIDC_NEW_ACCOUNTS=approve
# 서버 프로세스 자체의 번호를 잡는다 (하위 셸이 아니라). 끝날 때 이 프로세스만 정리한다.
CUDA_VISIBLE_DEVICES="" PYTHONPATH="$REPO" "$PY" "$WEB/e2e-assistant/serve.py" \
  --data "$TMP/data" --dist "$TMP/dist" --port "$PORT" --origin "https://localhost:$PORT" \
  --cert "$TMP/cert.pem" --key "$TMP/key.pem" --no-provider >"$TMP/server.log" 2>&1 &
PID=$!
for _ in $(seq 1 120); do curl -skf "https://localhost:$PORT/" >/dev/null && break; sleep 0.5; done
curl -skf "https://localhost:$PORT/" >/dev/null || { tail -30 "$TMP/server.log"; exit 1; }
cd "$WEB"
# 이전 버전이 남긴 상태는 경로로 만들 수 없으므로 명세가 임시 데이터 폴더에 직접 쓴다 (e2e-team/*_fixture.py).
MV_TEAM_DATA="$TMP/data" MV_TEAM_PYTHON="$PY" \
MV_TEAM_URL="https://localhost:$PORT" MV_TEAM_TEST_PASSWORD="${MV_E2E_PASSWORD:-fixture-password-123}" \
  npx playwright test -c playwright.team.config.ts "$@"
