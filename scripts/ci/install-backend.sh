#!/usr/bin/env bash
set -euo pipefail
# Follow the team server installation. Exclude both desktop-only packages.
awk '/^[^[:space:]#]/ {omit = ($0 ~ /^(ultralytics|ultralytics-thop)==/)} !omit' \
    build/ci/requirements-ubuntu-py313-cpu.lock > "$RUNNER_TEMP/team-cpu.lock"
python -m pip install --require-hashes --only-binary=:all: -r "$RUNNER_TEMP/team-cpu.lock"
