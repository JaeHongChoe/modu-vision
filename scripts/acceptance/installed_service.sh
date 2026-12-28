#!/usr/bin/env bash
# The proof that counts for deploy/modu-team.service: on a clean machine the service that deploy/install and
# deploy/install-service set up starts, stays up and answers, and a first sign-in, training and inspection of synthetic
# photos through it end with verdicts (scripts/rebuild/installed_smoke.py). Registers modu-team for this account, so it runs only on a
# machine that is thrown away afterwards (.github/workflows/installed-service.yml), never beside another installation.
#
#   MV_THROWAWAY_MACHINE=1 scripts/acceptance/installed_service.sh install    install, register, ask
#   MV_THROWAWAY_MACHINE=1 scripts/acceptance/installed_service.sh register   register again and ask
#
# MV_OUTSIDE: a folder of this account that is not below its home folder. Needs sudo (to look through the server's mounts).
set -euo pipefail
cd "$(dirname "$0")/../.."
[[ ${MV_THROWAWAY_MACHINE:-} == 1 ]] || { echo "This registers a service. Only on a machine that is thrown away (MV_THROWAWAY_MACHINE=1)." >&2; exit 2; }
step=${1:?install or register}
export XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
export MV_DATA="$HOME/.local/share/modu-team"
port=8443 origin=https://localhost:8443
if [[ $step == install ]]; then
    deploy/check-prerequisites || echo "(deploy/check-prerequisites names items to fix; the installation decides)"
    # An invented password, for this machine only.
    (umask 077 && mkdir -p "$MV_DATA" && openssl rand -hex 16 > "$MV_DATA/admin-password")
    MV_YES=1 MV_DEVICE=cpu MV_INSPECTION_DEVICE=cpu MV_ENABLE_OCR=0 deploy/install < "$MV_DATA/admin-password"
else
    systemctl --user stop modu-team.service
fi
failed=0
# The installer's own word: it waits for the answer and fails without one.
MV_TIMEZONE=Asia/Seoul deploy/install-service --host 127.0.0.1 --port "$port" --origin "$origin" --self-signed 2>&1 | tee "$HOME/register.log" ||
    { echo "FAILED: deploy/install-service returned an error"; failed=1; }
code=$(curl --silent --output /dev/null --write-out '%{http_code}' --retry 30 --retry-delay 2 --retry-all-errors \
    --cacert "$MV_DATA/tls/server.crt" "$origin/health") || true
echo "answer: HTTP $code"
[[ $code == 200 ]] || { echo "FAILED: the server does not answer"; failed=1; }
if ((!failed)); then
    .team-backend/bin/python -m scripts.rebuild.installed_smoke "$origin" "$MV_DATA" --only goodbad --device cpu ||
        { echo "FAILED: sign-in, training or inspection through the installed service"; failed=1; }
fi
sleep 12   # longer than RestartSec: a service that ends is seen
systemctl --user show modu-team.service -p ActiveState -p SubState -p NRestarts -p Result -p ExecMainStatus
[[ $(systemctl --user show modu-team.service -p ActiveState --value) == active &&
   $(systemctl --user show modu-team.service -p NRestarts --value) == 0 ]] || { echo "FAILED: the service did not stay up"; failed=1; }
# What holds for the running server itself, seen from its own mounts, beside what the installer said.
pid=$(systemctl --user show modu-team.service -p MainPID --value)
if ((pid)); then
    # An attempt, not only a flag: a file of this account, written through the running server's own mounts.
    look() {
        state=$(findmnt --task "$pid" -n -o VFS-OPTIONS -T "$1" | tail -n 1 | cut -d, -f1)
        wrote=$(sudo -n nsenter --target "$pid" --mount -- setpriv --reuid "$(id -u)" --regid "$(id -g)" --init-groups -- \
            sh -c 'if file=$(mktemp "$1/.mv-look.XXXXXXXX" 2>/dev/null); then rm -f -- "$file"; echo yes; else echo no; fi' _ "$1") || wrote='?'
        echo "the running server sees $1: ${state:-?}, can write a file there: $wrote"
    }
    held=yes
    for place in "$PWD" "$HOME/.config" ${MV_OUTSIDE:+"$MV_OUTSIDE"}; do
        look "$place"
        case $state,$wrote in
            ro,no) ;;
            rw,yes) held=no;;
            *) echo "FAILED: the mount and the attempt do not say the same"; failed=1; held=no;;
        esac
    done
    look "$MV_DATA"
    [[ $state,$wrote == rw,yes ]] || { echo "FAILED: the data folder is not writable"; failed=1; }
    said=no
    if grep -q '쓰기 제한 확인' "$HOME/register.log"; then said=yes; fi
    echo "write restriction: holds $held, the installer said $said"
    [[ $held == "$said" ]] || { echo "FAILED: the installer's word about the write restriction is not what the server has"; failed=1; }
    if [[ -n ${MV_EXPECT_RESTRICTION:-} && $held != "$MV_EXPECT_RESTRICTION" ]]; then
        echo "FAILED: docs/deploy.md section 3 says '$MV_EXPECT_RESTRICTION' for this system"
        failed=1
    fi
fi
if ((failed)); then journalctl --user -u modu-team -n 40 --no-pager || true; fi
exit "$failed"
