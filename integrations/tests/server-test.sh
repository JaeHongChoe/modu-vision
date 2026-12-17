#!/bin/sh
# Run the integration tests on the development server with the gateway test environment.
set -eu
site=$("$TMPDIR/line-env/bin/python" -c 'import sysconfig; print(sysconfig.get_path("purelib"))')
export PYTHONPATH="integrations/python:integrations/gateway:integrations/collector:integrations/tests:$site${MODU_EXTRA_PATH:+:$MODU_EXTRA_PATH}"
export CUDA_VISIBLE_DEVICES=""
exec "$VISION_AI_PYTHON" -m pytest -p no:randomly -p no:cacheprovider "$@"
