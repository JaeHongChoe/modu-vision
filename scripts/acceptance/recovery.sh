#!/usr/bin/env bash
set -euo pipefail
umask 077
root="${MV_ACCEPTANCE_ROOT:?Set MV_ACCEPTANCE_ROOT}"
export MV_DATA="$root"
commit=fbdafc54d1ab89d47d0202edac04b13d7d866d08
source_tree=$(git rev-parse --show-toplevel)
archive="$source_tree/.team-backend/acceptance-backup.tar.gz"
controller="$root/tmp/acceptance-teamctl"
release="$root/tmp/same-commit"
restore="$root/restore/acceptance"
install -m 700 scripts/acceptance/service.sh "$controller"

if [[ ${1:-} == same-path ]]; then
    "$controller" stop
    previous="$source_tree/.team-backend/pre-restore-data"
    test ! -e "$previous"
    mv "$root" "$previous"
    if ! tar -C "$(dirname "$root")" -xzf "$archive"; then
        if [[ ! -e "$root" ]]; then mv "$previous" "$root"; fi
        exit 1
    fi
    bash scripts/acceptance/service.sh start
    node scripts/acceptance/browser.mts same-path
    exit
fi

if [[ ${1:-} != upgrade-only ]]; then
    test ! -e "$restore"
    time "$controller" stop
    time tar -C "$(dirname "$root")" -czf "$archive" "$(basename "$root")"
    time tar -C "$(dirname "$root")" -dzf "$archive"
    ls -lh "$archive"
    mkdir "$root/restore"
    time tar -C "$root/restore" -xzf "$archive"
    mv "$root/projects" "$root/projects.original"
    restore_original() {
        MV_DATA="$restore" "$controller" stop
        mv "$root/projects.original" "$root/projects"
    }
    trap restore_original EXIT
    MV_DATA="$restore" "$controller" start
    MV_DATA="$restore" MV_TEAM_URL=https://localhost:28444 node scripts/acceptance/browser.mts restored
    restore_original
    trap - EXIT
    "$controller" start
fi

git worktree add --detach "$release" "$commit"
retire_worktree() {
    (cd "$release" && "$controller" stop)
    git -C "$release" worktree remove --force "$release" 2>/dev/null ||
        git -C "$source_tree" worktree remove --force "$release"
}
trap 'cd "$source_tree"; retire_worktree' EXIT
cd "$release"
export MV_DEVICE=cuda MV_ENABLE_ANOMALY=1 MV_ENABLE_OCR=1 MV_ENABLE_OCR_SERVER=1
export MV_ENABLE_OCR_TRAIN=1 MV_ENABLE_RFDETR_OBB=1 MV_ENABLE_ENHANCEMENT=1
# Install all engine environments. Keep service training on CPU on the shared host.
export CUDA_VISIBLE_DEVICES=-1
time deploy/upgrade "$release" "$controller" "$commit"
curl --cacert "$root/tls/server.crt" -fsS -o /dev/null -w 'upgraded HTTPS %{http_code}\n' https://localhost:28443/
cd "$source_tree"
node scripts/acceptance/browser.mts upgraded
