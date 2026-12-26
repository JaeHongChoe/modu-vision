#!/usr/bin/env bash
# The product's own steps (docs/deploy.md sections 1 to 3) as the service account, CPU engine, self-signed certificate.
# $1: folder of the checkout as Linux sees it, $2: the name the PCs use, $3: port. The PCs may also type the IP address
# of this machine: both are the addresses given at the installation.
set -uo pipefail
source=$1 name=$2 port=$3
guest=$(hostname -I | awk '{print $1}')
origins=(--origin "https://$name:$port" --origin "https://$guest:$port")
cd ~
export XDG_RUNTIME_DIR=/run/user/$(id -u)
curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null 2>&1
export PATH="$HOME/.local/bin:$PATH"
git config --global --add safe.directory '*'
git -c advice.detachedHead=false clone -q "file://$source" modu-vision || exit 1
cd modu-vision
deploy/check-prerequisites || { echo "check-prerequisites failed"; exit 1; }
umask 077
echo "harbour-lantern-$(openssl rand -hex 6)" > ~/first-word
started=$SECONDS
MV_DEVICE=cpu MV_TLS=self-signed MV_ADDRESSES="$name $guest" deploy/install < ~/first-word > ~/install.log 2>&1
code=$?
# The address of the machine is no secret and changes with every run; the log does without it all the same.
quiet() { sed "s/${guest//./\\.}/<address>/g" | cut -c1-200; }
tail -24 ~/install.log | quiet
echo "deploy/install: exit $code after $((SECONDS - started)) s"
[[ $code == 0 ]] || exit 1
MV_TIMEZONE=Asia/Seoul deploy/install-service --host 0.0.0.0 --port "$port" "${origins[@]}" 2>&1 | tail -8 | quiet
openssl x509 -in ~/.local/share/modu-team/tls/server.crt -noout -ext basicConstraints,keyUsage,extendedKeyUsage,subjectAltName | quiet
answers() { curl -sf --cacert ~/.local/share/modu-team/tls/server.crt "https://$name:$port/health" >/dev/null; }
for _ in $(seq 45); do answers && break; sleep 1; done
if answers; then
    echo "STARTED BY: the installed service (deploy/install-service)"
    exit 0
fi
# The registered unit cannot start where the user's service manager refuses one of its settings. deploy/run is the
# manual's other way to start the same server (section 2); the check goes on with it and says so.
systemctl --user show modu-team -p ActiveState -p Result -p ExecMainStatus
systemctl --user disable --now modu-team >/dev/null 2>&1
data=$HOME/.local/share/modu-team
systemd-run --user --quiet --unit=modu-by-hand --working-directory="$PWD" \
    -p EnvironmentFile="$HOME/.config/modu-team/env" -E PATH="$PATH" \
    deploy/run --host 0.0.0.0 --port "$port" "${origins[@]}" \
    --cert "$data/tls/server.crt" --key "$data/tls/server.key"
for _ in $(seq 90); do answers && break; sleep 1; done
answers || { journalctl --user -u modu-by-hand --no-pager | tail -20 | quiet; exit 1; }
echo "STARTED BY: deploy/run (the installed service did not start, see its status above)"
