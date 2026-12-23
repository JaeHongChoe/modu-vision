#!/usr/bin/env bash
# Trial instrument: why the user service does not start inside WSL2, setting by setting, and what makes it start.
set -uo pipefail
export XDG_RUNTIME_DIR=/run/user/$(id -u)
unit=$HOME/.config/systemd/user/modu-team.service
systemctl --version | head -1
echo "user namespaces: $(unshare -Ur true 2>&1 && echo allowed); max $(cat /proc/sys/user/max_user_namespaces)"
try() { systemd-run --user --wait --quiet --collect "$@" /bin/true 2>/dev/null; echo "$?"; }
echo "== each setting of the unit alone, then together with PrivateUsers=yes (0 is a start)"
refused=()
while IFS= read -r setting; do
    alone=$(try -p "$setting"); with=$(try -p "$setting" -p PrivateUsers=yes)
    echo "$setting: alone $alone, with PrivateUsers $with"
    [[ $alone == 0 ]] || refused+=("${setting%%=*}")
done < <(grep -E '^(NoNewPrivileges|ProtectSystem|ReadWritePaths|PrivateTmp|ProtectKernelTunables|ProtectKernelModules|ProtectControlGroups|RestrictSUIDSGID|LockPersonality|RestrictRealtime)=' "$unit")
echo "refused alone: ${refused[*]:-none}"
echo "== the service log as installed"
journalctl --user -u modu-team --no-pager 2>/dev/null | grep -vE 'Stopped|Started|Scheduled' | tail -6 | cut -c1-220
answers() {
    systemctl --user daemon-reload; systemctl --user reset-failed modu-team 2>/dev/null; systemctl --user restart modu-team
    for _ in $(seq 40); do curl -skf https://localhost:8443/ >/dev/null && { echo "$1: server answers"; return 0; }; sleep 1; done
    echo "$1: no answer; $(systemctl --user show modu-team -p Result -p ExecMainStatus | paste -sd' ')"; return 1
}
extra=$HOME/.config/systemd/user/modu-team.service.d
mkdir -p "$extra"
printf '[Service]\nPrivateUsers=yes\n' > "$extra/trial.conf"
answers "every setting kept, PrivateUsers=yes added" && exit 0
{ echo '[Service]'; for name in "${refused[@]}"; do echo "$name=no"; done; } > "$extra/trial.conf"
answers "without: ${refused[*]:-nothing}" && exit 0
rm "$extra/trial.conf"
sed -i -E '/^(ProtectSystem|ReadWritePaths|PrivateTmp|ProtectKernelTunables|ProtectKernelModules|ProtectControlGroups|RestrictSUIDSGID|LockPersonality|RestrictRealtime)=/d' "$unit"
answers "without any of the protection settings"
journalctl --user -u modu-team --no-pager 2>/dev/null | tail -8 | cut -c1-220
