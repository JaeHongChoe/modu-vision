#!/usr/bin/env bash
# The same pages of the same server measured by a browser on Linux, for the comparison. $1: address, $2: folder for the
# numbers (as Linux sees it), $3: "root" for the packages the browser needs, "measure" for the measurement.
set -euo pipefail
cd /home/inspector/modu-vision/web
if [[ $3 == root ]]; then
    export DEBIAN_FRONTEND=noninteractive
    bash ../scripts/ci/install-browser.sh install-deps chromium >/dev/null 2>&1
    exit 0
fi
bash ../scripts/ci/install-browser.sh install chromium --no-shell 2>&1 | tail -1
MV_TEAM_URL=$1 MV_WINCLIENT_OUT=$2 MV_TEAM_TEST_PASSWORD="$(cat ~/first-word)" \
    npx playwright test -c playwright.windows.config.ts --project='linux-*' --workers=3 --reporter=line
