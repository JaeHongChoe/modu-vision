#!/usr/bin/env bash
# Trial instrument: the product's own steps (docs/deploy.md sections 1 to 3) inside WSL2, CPU engine.
set -uo pipefail
source=$1
cd ~
export XDG_RUNTIME_DIR=/run/user/$(id -u)
echo "process 1: $(ps -p 1 -o comm=); systemd: $(systemctl is-system-running 2>&1); user manager: $(systemctl --user is-system-running 2>&1)"
curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null 2>&1
export PATH="$HOME/.local/bin:$PATH"
git config --global --add safe.directory '*'
git -c advice.detachedHead=false clone -q "file://$source" modu-vision 2>&1 | tail -2
cd modu-vision
echo "== deploy/check-prerequisites"
deploy/check-prerequisites; echo "exit $?"
echo "harbour-lantern-$(openssl rand -hex 6)" > ~/trial-word; chmod 600 ~/trial-word
echo "== deploy/install"
started=$SECONDS
MV_YES=1 MV_DEVICE=cpu MV_TLS=self-signed MV_TLS_NAME=localhost deploy/install < ~/trial-word > ~/install.log 2>&1
code=$?
tail -12 ~/install.log | cut -c1-200
echo "deploy/install: exit $code after $((SECONDS - started)) s"
[[ $code == 0 ]] || exit 0
echo "== deploy/install-service"
MV_TIMEZONE=Asia/Seoul deploy/install-service --host 0.0.0.0 --port 8443 --origin https://localhost:8443 2>&1 | tail -14
for _ in $(seq 60); do curl -skf https://localhost:8443/ >/dev/null && break; sleep 1; done
curl -sk -o /dev/null -w 'inside WSL: %{http_code}\n' https://localhost:8443/
du -sh .team-backend .team-engine 2>/dev/null
