#!/usr/bin/env bash
# Trial instrument: what the administrator prepares once inside the distribution.
set -euo pipefail
printf '[boot]\nsystemd=true\n[user]\ndefault=inspector\n[interop]\nappendWindowsPath=false\n' > /etc/wsl.conf
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq >/dev/null
apt-get install -y -qq git openssl curl tar gawk util-linux ca-certificates xz-utils dbus-user-session libgl1 libglib2.0-0 >/dev/null
id inspector >/dev/null 2>&1 || useradd -m -s /bin/bash inspector
mkdir -p /var/lib/systemd/linger && touch /var/lib/systemd/linger/inspector
name=$(curl -fsSL https://nodejs.org/dist/latest-v24.x/SHASUMS256.txt | awk '/linux-x64.tar.xz$/ {print $2}')
curl -fsSL "https://nodejs.org/dist/latest-v24.x/$name" | tar -xJ -C /usr/local --strip-components=1
echo "$(. /etc/os-release; echo "$PRETTY_NAME"), node $(node --version), $(ldd --version | head -1)"
