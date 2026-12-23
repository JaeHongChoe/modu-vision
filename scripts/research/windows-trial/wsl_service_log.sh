#!/usr/bin/env bash
# Trial instrument: how long the service has been up, its warnings, and the state of the last training.
export XDG_RUNTIME_DIR=/run/user/$(id -u)
echo "up since: $(systemctl --user show modu-team -p ActiveEnterTimestamp --value); distribution up $(uptime -p); restarts $(systemctl --user show modu-team -p NRestarts --value)"
journalctl --user -u modu-team --no-pager 2>/dev/null | grep -vE 'GET |POST |PATCH |PUT ' | tail -8 | cut -c1-220
for log in ~/.local/share/modu-team/projects/*/models/*/local_worker.log; do echo "worker: $(tail -c 700 "$log" | tr '\n' ' ')"; done
