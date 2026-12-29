#!/usr/bin/env bash
set -euo pipefail
cd web
case "$GROUP" in
    e2e) command=(npx playwright test) ;;
    e2e-team) command=(bash scripts/team-e2e.sh) ;;
    e2e-http|e2e-assistant) command=(npx playwright test -c "playwright.${GROUP#e2e-}.config.ts") ;;
    *) exit 2 ;;
esac
if [[ "$GROUP" != e2e ]]; then
    MV_E2E_PYTHON=$(python -c 'import sys; print(sys.executable)')
    export MV_E2E_PYTHON MODU_GETITUNE_PRETRAINED=0
    export MODU_GETITUNE_PYTHON="$GITHUB_WORKSPACE/.team-engine/bin/python"
    export MODU_ANOMALY_PYTHON="$MODU_GETITUNE_PYTHON"
    export MODU_ANOMALY_WEIGHTS="$RUNNER_TEMP/weights/resnet18.a1.safetensors"
fi
if [[ -n "$SELECTION" ]]; then
    # Playwright takes regexes. Escape metacharacters and match whole paths.
    python -c 'import re,sys
for path in sys.stdin.read().splitlines():
    print(re.escape("/" + path.removeprefix("web/")) + "$")' < "$SELECTION" > "$RUNNER_TEMP/patterns"
    mapfile -t patterns < "$RUNNER_TEMP/patterns"
    (( ${#patterns[@]} > 0 )) || exit 1
    command+=("${patterns[@]}")
fi
node ../scripts/ci/redact.mjs "${command[@]}" --shard="$SHARD" --reporter=line
