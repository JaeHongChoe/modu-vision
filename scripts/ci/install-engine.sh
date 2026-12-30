#!/usr/bin/env bash
# The engine always gets a separate interpreter. The anomaly lock uses
# the same torch versions as training, but its original wheels require CUDA.
set -euo pipefail
case "$1" in
  training) lock=deploy/engine-cpu.txt; root=.team-engine ;;
  anomaly) lock=backend/engine/anomalib-linux-cu130.lock; root=.team-anomaly ;;
  *) exit 2 ;;
esac
python -m venv "$root"
py="$root/bin/python"
"$py" -m pip install --no-deps --require-hashes --index-url https://download.pytorch.org/whl/cpu \
    -r <(grep -E '^(torch|torchvision)==' deploy/engine-cpu.txt)
"$py" -m pip install --no-deps --require-hashes \
    -r <(grep -Ev '^(cuda-|nvidia-|triton==|torch==|torchvision==)' "$lock")
"$py" -m pip check
