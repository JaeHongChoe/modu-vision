#!/bin/sh
set -eu
site=$("$TMPDIR/line-env/bin/python" -c 'import sysconfig; print(sysconfig.get_path("purelib"))')
export PYTHONPATH="integrations/python:integrations/gateway:$site"
export CUDA_VISIBLE_DEVICES=""
exec "$VISION_AI_PYTHON" -m pytest "$@"
