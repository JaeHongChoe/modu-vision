#!/usr/bin/env bash
# What the administrator of the Linux server prepares once (docs/deploy.md section 1): tools, a service account, linger.
# Runs as root inside the Ubuntu 22.04 of .github/workflows/windows-client.yml. $1: the name the PCs use.
set -euo pipefail
name=$1
printf '[boot]\nsystemd=true\n[user]\ndefault=inspector\n[interop]\nappendWindowsPath=false\n[network]\ngenerateHosts=false\n' > /etc/wsl.conf
grep -q " $name\$" /etc/hosts || echo "127.0.0.1 $name" >> /etc/hosts
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq >/dev/null
apt-get install -y -qq git openssl curl tar gawk util-linux ca-certificates xz-utils dbus-user-session libgl1 \
    libglib2.0-0 ufw fonts-noto-cjk >/dev/null
id inspector >/dev/null 2>&1 || useradd -m -s /bin/bash inspector
mkdir -p /var/lib/systemd/linger && touch /var/lib/systemd/linger/inspector
archive=$(curl -fsSL https://nodejs.org/dist/latest-v24.x/SHASUMS256.txt | awk '/linux-x64.tar.xz$/ {print $2}')
curl -fsSL "https://nodejs.org/dist/latest-v24.x/$archive" | tar -xJ -C /usr/local --strip-components=1
echo "$(. /etc/os-release; echo "$PRETTY_NAME"), node $(node --version)"
