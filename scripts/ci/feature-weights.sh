#!/usr/bin/env bash
# Only installer-approved fixtures. A failed download or digest fails setup.
set -euo pipefail
mkdir -p "$RUNNER_TEMP/weights"
for name in "$@"; do
    row=$(awk -F'\t' -v name="$name" '$1=="MV_ENABLE_ANOMALY" && $2==name' deploy/optional-weights.tsv)
    IFS=$'\t' read -r group file sha url <<< "$row"
    test -n "$sha" && test -n "$url" || exit 1
    dest="$RUNNER_TEMP/weights/$file"
    curl -fsSL --retry 3 -o "$dest" "$url"
    echo "$sha  $dest" | sha256sum -c -
done
