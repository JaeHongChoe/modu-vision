#!/usr/bin/env bash
# Run on the disposable Ubuntu development checkout.
set -eu
umask 077
: "${TMPDIR:?development TMPDIR required}"
: "${MV_DEV:?development tools required}"
export HOME="$TMPDIR/probe-home" CODEX_HOME="$TMPDIR/probe-home/codex"
export npm_config_cache="$TMPDIR/npm" PATH="$MV_DEV/tools/node/bin:$PATH"
mkdir -p "$CODEX_HOME"
install="${MV_CODEX_PROBE_INSTALL:-$TMPDIR/compare}"
npm install --prefix "$install" --save-exact --no-audit --no-fund @openai/codex@0.172.0
curl --fail --silent --show-error --location \
  https://raw.githubusercontent.com/openai/codex/rust-v0.172.0/codex-rs/models-manager/models.json \
  -o "$install/models-stock.json"
(cd "$install" && echo 'd50b6749506d97e5f334dbabcb666eb1689f423cf3e88cfabdcf3c536b873068  models-stock.json' | sha256sum -c -)
"$VISION_AI_PYTHON" -c '
import json, sys
from pathlib import Path
root = Path(sys.argv[1])
models = json.loads((root / "models-stock.json").read_text(encoding="utf-8"))
entry = next(model for model in models["models"] if model["slug"] == "gpt-5.5")
entry.update(apply_patch_tool_type=None, supports_search_tool=False)
(root / "models.json").write_text(json.dumps({"models": [entry]}), encoding="utf-8")
' "$install"
