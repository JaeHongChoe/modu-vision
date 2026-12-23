#!/usr/bin/env bash
# What does each protection line of deploy/modu-team.service do on this machine? A setting that the service manager of
# an ordinary account accepts is not a setting that protects. Starts one short unit per line, without and with
# PrivateUsers=yes, and looks from the inside. Registers nothing and leaves nothing behind.
#
#   scripts/acceptance/service_settings.sh [UNIT FILE]
#
# Columns: exit status of the start; may the unit write a folder of this account outside its home, the home folder, the
# data folder; does it see the machine's /tmp; are /proc/sys and the control groups read-only; can it set the
# set-user-ID bit; can it change its personality; number of system call filters; NoNewPrivs; own user namespace.
set -euo pipefail
cd "$(dirname "$0")/../.."
unit=${1:-deploy/modu-team.service}
export XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
work=$(mktemp -d "$HOME/.mv-settings.XXXXXXXX")
mark=$(mktemp /tmp/mv-settings.XXXXXXXX)
outside=${MV_OUTSIDE:-}   # a folder of this account that is not below the home folder
trap 'rm -rf -- "$work" "$mark"' EXIT
mkdir "$work/data"
. /etc/os-release
echo "$PRETTY_NAME, $(systemctl --version | head -n 1), kernel $(uname -r), kernel.apparmor_restrict_unprivileged_userns=$(cat /proc/sys/kernel/apparmor_restrict_unprivileged_userns 2>/dev/null || echo none)"
cat > "$work/look" <<'LOOK'
#!/bin/sh
data=$1 outside=$2 mark=$3 home=$4
can() { if "$@" >/dev/null 2>&1; then printf 'yes '; else printf 'no '; fi; }
put() { file=$(mktemp "$1/.mv-look.XXXXXXXX") && rm -f "$file"; }
readonly_at() { findmnt -n -o VFS-OPTIONS -T "$1" | tail -n 1 | grep -q '^ro'; }
setid() { file=$(mktemp "$data/.mv-look.XXXXXXXX") && chmod u+s "$file"; code=$?; rm -f "$file"; return $code; }
[ -n "$outside" ] && can put "$outside" || printf -- '- '
can put "$home"; can put "$data"; can test -e "$mark"; can readonly_at /proc/sys; can readonly_at /sys/fs/cgroup
can setid; can setarch "$(uname -m)" -R true
awk '/^Seccomp_filters/ {f = $2} /^NoNewPrivs/ {n = $2} END {printf "%s %s ", f, n}' /proc/self/status
if grep -q ' 0 *4294967295$' /proc/self/uid_map; then echo no; else echo yes; fi
LOOK
chmod +x "$work/look"
row() {
    local name=$1 answer status=0; shift
    answer=$(timeout 60 systemd-run --user --quiet --wait --collect --pipe "${@/#/--property=}" \
        "$work/look" "$work/data" "$outside" "$mark" "$HOME" 2>/dev/null) || status=$?
    printf '%s|%s|%s\n' "$name" "$status" "$(tr ' ' '|' <<< "${answer:--}")"
}
mapfile -t lines < <(grep -E '^(NoNewPrivileges|UMask|Private[A-Za-z]+|Protect[A-Za-z]+|Restrict[A-Za-z]+|LockPersonality)=' "$unit")
{
    echo "line|status|outside|home|data|/tmp|proc-ro|cgroup-ro|setuid|personality|filters|nnp|userns"
    row "(no line)"
    for line in "${lines[@]}"; do
        row "$line" "$line"
        [[ $line == PrivateUsers=* ]] || row "$line +PrivateUsers" "$line" PrivateUsers=yes
    done
    row "(all lines)" "${lines[@]}" "ReadWritePaths=$work/data"
    for left in "${lines[@]}"; do
        rest=()
        for line in "${lines[@]}"; do [[ $line == "$left" ]] || rest+=("$line"); done
        row "(all but $left)" "${rest[@]}" "ReadWritePaths=$work/data"
    done
} | column -t -s '|'
