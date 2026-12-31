#!/usr/bin/env bash
# Run from the package with Playwright installed, including inside WSL.
set -eu
install_browser() {
    timeout --kill-after=10s 10m npx playwright "$@"
}
install_browser "$@" || install_browser "$@"
