#!/bin/bash
# 팀 서버(로그인·CSRF·HTTPS)를 임시 데이터 폴더로 띄우고 e2e-team을 걷는다. 끝나면 서버와 폴더를 정리한다.
#   MV_E2E_PYTHON=<백엔드 파이썬> scripts/team-e2e.sh        (포트: MV_TEAM_PORT, 기본 8471, 과 그 다음 번호)
# 서버는 둘이다: 제품이 나가는 값 그대로인 것과, 이번 버전이 닫아 두는 라인 연동을 연 시험용 서버(e2e-line/serve_opened.py).
set -euo pipefail
WEB="$(cd "$(dirname "$0")/.." && pwd)"
REPO="$(cd "$WEB/.." && pwd)"
PY="${MV_E2E_PYTHON:-${VISION_AI_PYTHON:?MV_E2E_PYTHON 또는 VISION_AI_PYTHON이 필요합니다}}"
PORT="${MV_TEAM_PORT:-8471}"
OPENED_PORT="${MV_TEAM_OPENED_PORT:-$((PORT + 1))}"
TMP="$(mktemp -d "${TMPDIR:-/tmp}/mv-team-e2e-XXXXXX")"
PID=""
OPENED=""
IDP=""
cleanup() {
  if [ -n "$IDP" ]; then kill "$IDP" 2>/dev/null || true; fi
  for one in $PID $OPENED; do kill "$one" 2>/dev/null || true; done
  for one in $PID $OPENED; do
    for _ in $(seq 1 20); do kill -0 "$one" 2>/dev/null || break; sleep 0.5; done
    kill -9 "$one" 2>/dev/null || true
  done
  # 시험용 서버는 제 폴더를 스스로 지운다. 강제로 끝낸 경우에만 남는다.
  opened="$(sed -n 's/^MV_OPENED_DIR=//p' "$TMP/opened.log" 2>/dev/null | head -1)"
  case "$opened" in */mv-opened-*) rm -rf "$opened" ;; esac
  rm -rf "$TMP"
}
trap cleanup EXIT
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=localhost \
  -addext subjectAltName=DNS:localhost -keyout "$TMP/key.pem" -out "$TMP/cert.pem" 2>/dev/null
# 두 팀 서버가 함께 쓰는 이번 시험 인증서의 공개 키만 Chromium에 알린다.
TEAM_SPKI="$(openssl x509 -in "$TMP/cert.pem" -pubkey -noout | openssl pkey -pubin -outform DER |
  openssl dgst -sha256 -binary | openssl base64 -A)"
(cd "$WEB" && VITE_API=http VITE_TEAM_AUTH=1 npx vite build --outDir "$TMP/dist" --emptyOutDir --logLevel warn)
mkdir -p "$TMP/data/projects" "$TMP/data/backups/scheduled"
cd "$REPO"
# 복원 점검(server-care.spec.ts)이 대조할 예약 백업 하나. 서버가 켜진 뒤에는 만들 수 없다.
# 서버 시험 도구가 첫 계정을 직접 만들므로 백업에 쓸 계정은 따로 준비합니다.
"$PY" -c 'from backend.engine.shared_accounts import AccountStore
from pathlib import Path
import secrets, sys
AccountStore(Path(sys.argv[1])).bootstrap("admin", secrets.token_urlsafe(24))' "$TMP/data/accounts/accounts.sqlite"
# No service runs here, so there is no file of its settings to ask which secrets a backup leaves out.
PYTHONPATH="$REPO/backend/tests/steady_disk:$REPO" MODU_SERVICE_ENV=/dev/null "$PY" -m backend.team_restore backup "$TMP/data" \
  "$TMP/data/backups/scheduled/20261221T030000000000000Z.tar.gz" >"$TMP/backup.log" 2>&1 ||
  { cat "$TMP/backup.log"; exit 1; }
mv "$TMP/data/accounts" "$TMP/backup-accounts"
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
# 통보 수신기(e2e-team/notice_receiver.py)가 같은 프로세스에서 함께 뜬다. 받은 통보는 $TMP/notices에 남는다.
mkdir -p "$TMP/notices" "$TMP/notices-opened"
MV_NOTICE_DIR="$TMP/notices" CUDA_VISIBLE_DEVICES="" PYTHONPATH="$REPO" "$PY" -m web.e2e-team.notice_receiver \
  --data "$TMP/data" --dist "$TMP/dist" --port "$PORT" --origin "https://localhost:$PORT" \
  --cert "$TMP/cert.pem" --key "$TMP/key.pem" --no-provider >"$TMP/server.log" 2>&1 &
PID=$!
printf '{"team": {"dist": "%s", "port": %s, "cert": "%s", "key": "%s"}}\n' \
  "$TMP/dist" "$OPENED_PORT" "$TMP/cert.pem" "$TMP/key.pem" >"$TMP/opened.json"
(unset MODU_OIDC_ISSUER MODU_OIDC_CLIENT_ID MODU_OIDC_CLIENT_SECRET_FILE MODU_OIDC_CA_FILE MODU_OIDC_NAME \
  MODU_OIDC_NEW_ACCOUNTS
  MV_NOTICE_DIR="$TMP/notices-opened" CUDA_VISIBLE_DEVICES="" PYTHONPATH="$REPO" PYTHONUNBUFFERED=1 \
    exec "$PY" -m web.e2e-line.serve_opened <"$TMP/opened.json" >"$TMP/opened.log" 2>&1) &
OPENED=$!
for _ in $(seq 1 120); do curl -skf "https://localhost:$PORT/" >/dev/null && break; sleep 0.5; done
curl -skf "https://localhost:$PORT/" >/dev/null || { tail -30 "$TMP/server.log"; exit 1; }
for _ in $(seq 1 120); do curl -skf "https://localhost:$OPENED_PORT/" >/dev/null && break; sleep 0.5; done
curl -skf "https://localhost:$OPENED_PORT/" >/dev/null || { tail -30 "$TMP/opened.log"; exit 1; }
cd "$WEB"
# 이전 버전이 남긴 상태는 경로로 만들 수 없으므로 명세가 임시 데이터 폴더에 직접 쓴다 (e2e-team/*_fixture.py).
MV_TEAM_DATA="$TMP/data" MV_TEAM_PYTHON="$PY" MV_TEAM_NOTICES="$TMP/notices" \
MV_OPENED__MV_TEAM_NOTICES="$TMP/notices-opened" \
MV_TEAM_URL="https://localhost:$PORT" MV_OPENED__MV_TEAM_URL="https://localhost:$OPENED_PORT" \
  MV_TEAM_TEST_SPKI="$TEAM_SPKI" \
  MV_TEAM_TEST_PASSWORD="${MV_E2E_PASSWORD:-fixture-password-123}" \
  npx playwright test -c playwright.team.config.ts "$@"
