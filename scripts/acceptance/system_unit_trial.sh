#!/usr/bin/env bash
# A trial, on a machine that is thrown away: the restriction lines of deploy/modu-team.service in a unit of the system's
# own service manager with User=. Run after scripts/acceptance/installed_service.sh install, by an account with sudo.
set -uo pipefail
cd "$(dirname "$0")/../.."
[[ ${MV_THROWAWAY_MACHINE:-} == 1 ]] || { echo "Only on a machine that is thrown away." >&2; exit 2; }
me=$(id -un) uid=$(id -u) gid=$(id -g) data="$HOME/.local/share/modu-team" origin=https://localhost:8443
. /etc/os-release
echo "TRIAL condition: $PRETTY_NAME | $(systemctl --version | head -n 1) | kernel $(uname -r) | kernel.apparmor_restrict_unprivileged_userns=$(cat /proc/sys/kernel/apparmor_restrict_unprivileged_userns 2>/dev/null || echo none)"
sudo useradd --create-home mvother 2>/dev/null; sudo chmod 755 /home/mvother
sudo sh -c 'echo seen > /home/mvother/letter; chmod 644 /home/mvother/letter; install -d -m 777 /home/mvother/open'
sudo install -d -o "$me" /srv/mv-outside
mark=$(mktemp /tmp/mv-trial.XXXXXXXX); chmod 644 "$mark"
work=$(mktemp -d "$HOME/.mv-trial.XXXXXXXX"); mkdir "$work/data"
cat > "$work/look" <<'LOOK'
#!/bin/sh
data=$1 mark=$2 home=$3
can() { if "$@" >/dev/null 2>&1; then printf 'yes '; else printf 'no '; fi; }
put() { file=$(mktemp "$1/.mv-look.XXXXXXXX") && rm -f "$file"; }
readonly_at() { findmnt -n -o VFS-OPTIONS -T "$1" | tail -n 1 | grep -q '^ro'; }
setid() { file=$(mktemp "$data/.mv-look.XXXXXXXX") && chmod u+s "$file"; code=$?; rm -f "$file"; return $code; }
can put /srv/mv-outside; can put "$home"; can put "$home/modu-look"; can put "$data"
can cat /home/mvother/letter; can put /home/mvother/open; can test -e "$mark"
can readonly_at /proc/sys; can readonly_at /sys/fs/cgroup; can setid; can setarch "$(uname -m)" -R true; can chrt -f 1 true
can unshare --user true; can sudo -n true
umask | tr '\n' ' '
awk '/^NoNewPrivs/ {print $2}' /proc/self/status
LOOK
chmod 755 "$work/look"; mkdir -p "$HOME/modu-look"
head="line|start|write /srv|write home|write checkout-like folder|write data|read other home|write other home|see /tmp of the machine|/proc/sys read-only|cgroups read-only|set-user-ID|personality|real time|own user namespace|sudo|umask|no-new-privs"
row() {
    local name=$1 answer status=0; shift
    answer=$(sudo timeout 60 systemd-run --quiet --wait --collect --pipe --property=User="$me" --property=LimitRTPRIO=10 "${@/#/--property=}" \
        "$work/look" "$work/data" "$mark" "$HOME" 2>/dev/null) || status=$?
    printf 'TRIAL line: %s|%s|%s\n' "$name" "$status" "$(tr ' ' '|' <<< "${answer:--}")"
}
mapfile -t lines < <(grep -E '^(NoNewPrivileges|UMask|Private[A-Za-z]+|Protect[A-Za-z]+|Restrict[A-Za-z]+|LockPersonality)=' deploy/modu-team.service)
echo "TRIAL line: $head"
row "(no line)"
for line in "${lines[@]}"; do row "$line" "$line"; done
row "(all lines)" "${lines[@]}" "ReadWritePaths=$work/data"
rest=(); for line in "${lines[@]}"; do [[ $line == PrivateUsers=* ]] || rest+=("$line"); done
row "(all but PrivateUsers)" "${rest[@]}" "ReadWritePaths=$work/data"
for line in ProtectKernelModules=yes ProtectKernelLogs=yes ProtectClock=yes PrivateDevices=yes CapabilityBoundingSet= ProtectHostname=yes ProtectHome=tmpfs; do
    row "(all lines) + $line" "${lines[@]}" "ReadWritePaths=$work/data" "$line"
done

echo "TRIAL step: the service itself"
systemctl --user disable --now modu-team.service modu-team-backup.timer 2>&1 | tail -n 2
unit=/etc/systemd/system/modu-team.service
sed -e "s|^\[Service\]|[Service]\nUser=$me\nGroup=$(id -gn)|" -e 's|^WantedBy=.*|WantedBy=multi-user.target|' \
    "$HOME/.config/systemd/user/modu-team.service" | grep -v '^#' | sudo tee "$unit" > /dev/null
sed 's/^/TRIAL unit: /' "$unit"
sudo systemctl daemon-reload
sudo systemd-analyze verify "$unit" 2>&1 | sed 's/^/TRIAL verify: /'
sudo systemctl enable modu-team.service
health() { curl --silent --output /dev/null --write-out '%{http_code}' --retry 30 --retry-delay 2 --retry-all-errors --cacert "$data/tls/server.crt" "$origin/health" || true; }
state() { systemctl show modu-team.service -p ActiveState -p SubState -p NRestarts -p Result -p ExecMainStatus -p User | tr '\n' ' '; }

echo "TRIAL step: nobody is signed in, and the target of a boot asks for what it wants"
sudo loginctl disable-linger "$me"
sudo systemctl stop "user@$uid.service"
echo "TRIAL boot: user manager $(systemctl is-active "user@$uid.service"), linger $(loginctl show-user "$me" -p Linger --value 2>/dev/null || echo none), sessions: $(loginctl list-sessions --no-legend | wc -l)"
echo "TRIAL boot: before $(systemctl is-active modu-team.service)"
sudo systemctl start multi-user.target
echo "TRIAL boot: answer HTTP $(health) | $(state)"
.team-backend/bin/python -m scripts.rebuild.installed_smoke "$origin" "$data" --only goodbad --device cpu 2>&1 | sed 's/^/TRIAL journey: /'
sleep 12
echo "TRIAL service: $(state)"

pid=$(systemctl show modu-team.service -p MainPID --value)
echo "TRIAL inside: ${head#line|start|}"
echo "TRIAL inside: $(sudo nsenter -t "$pid" -m -- setpriv --reuid="$uid" --regid="$gid" --init-groups "$work/look" "$data" "$mark" "$HOME" | tr ' ' '|')"
for place in "$PWD" "$HOME/.config" "$data" /srv/mv-outside /home/mvother /tmp /proc/sys /sys/fs/cgroup; do
    echo "TRIAL mount: $place $(sudo findmnt --task "$pid" -n -o TARGET,VFS-OPTIONS -T "$place" | tail -n 1)"
done
sudo grep -E '^(Cap(Eff|Bnd)|NoNewPrivs|Seccomp_filters):' "/proc/$pid/status" | sed 's/^/TRIAL process: /'
echo "TRIAL process: uid_map $(sudo tr -s ' ' < "/proc/$pid/uid_map" | tr '\n' ';')"
echo "TRIAL process: environment names: $(sudo tr '\0' '\n' < "/proc/$pid/environ" | cut -d= -f1 | grep -E '^(HOME|USER|XDG_|DBUS_|MV_DATA)' | sort | tr '\n' ' ')"
echo "TRIAL devices: $(ls /dev/nvidia* /dev/dri 2>&1 | tr '\n' ' ')"

echo "TRIAL step: a stop by the service manager, and a crash"
sudo kill -KILL "$pid"; sleep 8
echo "TRIAL crash: answer HTTP $(health) | $(state)"
sudo systemctl stop modu-team.service; echo "TRIAL stop: $(state)"
sudo journalctl -u modu-team.service --no-pager -n 25 | cut -c1-220 | sed 's/^/TRIAL journal: /'
