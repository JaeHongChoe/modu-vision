#!/usr/bin/env bash
# Trial instrument: service, stop, scheduled backup and restore inside WSL2, after the browser journey.
set -uo pipefail
cd ~/modu-vision
export XDG_RUNTIME_DIR=/run/user/$(id -u) PATH="$HOME/.local/bin:$PATH" MV_DATA=$HOME/.local/share/modu-team
echo "== teamctl"
deploy/teamctl is-active; deploy/teamctl check-boot; echo "check-boot exit $?"
systemctl --user list-timers --no-pager | head -3
echo "== scheduled backup (stops the service, writes, starts it again)"
systemctl --user start modu-team-backup.service; echo "exit $?"
ls -s ~/.local/share/modu-team/backups/scheduled 2>/dev/null
deploy/teamctl is-active
echo "== restore of that backup into a new folder"
archive=$(ls ~/.local/share/modu-team/backups/scheduled/*.tar.gz | tail -1)
cp "$archive" ~/copy.tar.gz
MV_DATA=$HOME/restored deploy/restore ~/copy.tar.gz 2>&1 | tail -8
echo "== where the data folder must not be: the Windows disk"
mkdir -p /mnt/c/modu-trial 2>/dev/null && touch /mnt/c/modu-trial/a && ln /mnt/c/modu-trial/a /mnt/c/modu-trial/b && echo "hard link works"
chmod 600 /mnt/c/modu-trial/a 2>/dev/null; stat -c '%a %n' /mnt/c/modu-trial/a 2>/dev/null
echo "== the same photo-sized writes on both disks"
for place in ~/w /mnt/c/modu-trial/w; do
  mkdir -p "$place"; begin=$(date +%s%N)
  for n in $(seq 400); do head -c 200000 /dev/zero > "$place/$n"; done; sync
  echo "400 files of 200 kB in $place: $((($(date +%s%N) - begin) / 1000000)) ms"
done
rm -rf /mnt/c/modu-trial
journalctl --user -u modu-team --no-pager 2>/dev/null | grep -cE 'Traceback' | sed 's/^/tracebacks in the service log: /'
