#!/usr/bin/env bash
# Owns the service, network namespace and (in C) loop device of a fresh hosted runner.
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted && ${MV_THROWAWAY_MACHINE:-} == 1 ]] || exit 2
umask 077
cd "$(dirname "$0")/../.."
src=$PWD
export MV_RELEASE MV_DATA="$HOME/.local/share/modu-team" MV_TEAM_UNIT=modu-team.service
XDG_RUNTIME_DIR="/run/user/$(id -u)"
export XDG_RUNTIME_DIR LIFE MV_ADMIN=admin
MV_RELEASE=$(git rev-parse HEAD)
old=$(cat scripts/acceptance/published_version)
LIFE=${LIFE:-$(mktemp -d "$HOME/life.XXXXXXXX")}
export MODU_INSPECTION_ROOTS="$LIFE/line" VISION_AI_STUDIO_USER_DATA_DIR="$LIFE/state"
export MODU_FLOW_TEMPLATE_DIR="$LIFE/flows" MODU_SPLIT_MANIFEST_DIR="$LIFE/splits" MODU_THUMBNAIL_CACHE_DIR="$LIFE/thumbs"
unset VISION_RESOURCE_LEASE_DB
mkdir -p "$LIFE"/{line/in,line/out,tls}
units="$HOME/.config/systemd/user"
config="$HOME/.config/modu-team/env"
origin=https://localhost:8443
step=prepare
result() { echo "RESULT $step: $*"; }
fail() { echo "FAILED $step: $*"; touch "$LIFE/failed"; }
cleanup() {
    local status=$?
    trap - EXIT
    if ((status)); then fail "stopped at line $1 (exit $status)"; fi
    systemctl --user stop modu-team-backup.timer modu-team.service >/dev/null 2>&1 || true
    if [[ -s $LIFE/listener.pid ]]; then
        kill "$(cat "$LIFE/listener.pid")" || true
        sudo ip netns delete receipt
    fi
    if [[ -f $LIFE/volume ]]; then sudo umount "$MV_DATA" || true; fi
    result "cleanup service=$(systemctl --user is-active modu-team.service || true)"
    if [[ ${nested:-} == yes ]]; then return "$status"; fi
    [[ ! -f $LIFE/failed ]]
}
trap 'cleanup $LINENO || exit 1' EXIT
api() {
    if ! cmp -s "$LIFE/tls/server.crt" "$MV_DATA/tls/server.crt"; then
        fail "hand-made TLS certificate changed, installing new trust as in docs/deploy.md section 2"
        cp "$MV_DATA/tls/server.crt" "$LIFE/tls/"
    fi
    PYTHONPATH="$src" .team-backend/bin/python "$src/scripts/acceptance/customer_api.py" "$step" "$@" 2>"$LIFE/api.err" ||
        fail "API driver stopped (line $(grep -oE 'line [0-9]+' "$LIFE/api.err" | tail -1))"
}
serving() {
    # Which server knows the receiver from now on: published, released or nobody. Between start and end it can be either.
    if [[ -f $LIFE/url ]]; then api serving "$1" "$2"; fi
}
health() {
    curl -fs --max-time 2 --cacert "$MV_DATA/tls/server.crt" "$origin/health" | jq -r .revision
}
ready() {
    local revision
    for _ in {1..45}; do
        if revision=$(health); then
            result "running revision=$revision"
            [[ $revision == "$1" ]] || fail "expected $1"
            return 0
        fi
        sleep 1
    done
    fail "no HTTPS answer, status=$(systemctl --user show modu-team -p ExecMainStatus --value)"
    return 1
}
RECOVERY_WAIT=30   # seconds a start may need until it prints the way back. The product promises no time.
recovery() {
    # $1: the moment before the restart, as journalctl reads it. The four seconds are the least time the server is asked
    # whether it answers: a command that is printed early does not shorten that look.
    local since=$1 begun=$SECONDS answered='' found='' revision=''
    while :; do
        if health >/dev/null; then answered=yes; fi
        # Without the machine's name (cat). Read whole into a file: a pipe that ends early would look like a missing line.
        journalctl --user -u modu-team --since "$since" --no-pager -o cat > "$LIFE/journal" || true
        if grep -Fq 'tools/upgrade --return' "$LIFE/journal"; then found=${found:-$((SECONDS-begun))}; fi
        if [[ -n $found ]] && ((SECONDS-begun >= 4)); then break; fi
        if ((SECONDS-begun >= RECOVERY_WAIT)); then break; fi
        sleep 1
    done
    # Asked once more after the last journal was read, and what it says is judged: a server that began to answer meanwhile answered.
    if revision=$(health); then answered=yes; fi
    result "after interruption revision=${revision:-offline}"
    if [[ -n $answered ]]; then fail "answered before recovery"; fi
    if [[ -n $found ]]; then
        result "recovery command in journal after ${found}s"
        return 0
    fi
    result "no recovery command within ${RECOVERY_WAIT}s, $(systemctl --user show modu-team -p ActiveState -p SubState -p ExecMainStatus -p NRestarts | tr '\n' ' ' || true)"
    journalctl --user --since "$since" --no-pager -o cat > "$LIFE/journal.all" || true
    result "the command in lines without the unit's name: $(grep -Fc 'tools/upgrade --return' "$LIFE/journal.all" || true)"
    said < "$LIFE/journal"
    fail "missing recovery command in journal"
}
said() {
    # What the product said, for a public log: customer_run.py's rule for lines, and of a path only its last name.
    local lines shown
    lines=$(cat)
    shown=$(grep -Eiv 'onnxruntime:Default|RuntimeWarning|://|[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+|password|token|secret|key=|^[[:alnum:]_]+=' <<< "$lines" |
        sed -E 's/\b[A-Z][A-Z_0-9]*=[^ ]+/[setting]/g; s#/home/[^/ ]+#[home]#g; s#(\[home\])?/([^/ ]+/)+#[path]/#g') || true
    result "journal since the restart: $(grep -c . <<< "$lines" || true) lines, $(grep -c . <<< "$shown" || true) of them may be shown, the last 40 follow"
    while IFS= read -r line; do
        if [[ -n $line ]]; then result "journal: ${line:0:280}"; fi
    done < <(tail -n 40 <<< "$shown")
}
listener() {
    # A directly connected pair, no route beyond this machine. The product refuses loopback webhooks.
    local host peer
    host=$(printf '%d.%d.%d.%d' 10 221 18 1)
    peer=${host%.*}.2
    sudo ip netns add receipt
    sudo ip link add life0 type veth peer name life1 netns receipt
    sudo ip addr add "$host/30" dev life0
    sudo ip link set life0 up
    sudo ip -n receipt addr add "$peer/30" dev life1
    sudo ip -n receipt link set life1 up
    openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=localhost -addext "subjectAltName=IP:$peer" \
        -keyout "$LIFE/key" -out "$LIFE/ca.crt" 2>/dev/null
    printf 'https://%s:9443' "$peer" > "$LIFE/url"
    # Redirect as the owner of the private folder, before entering the namespace.
    # shellcheck disable=SC2024
    sudo ip netns exec receipt sudo -u "$USER" python3 "$src/scripts/acceptance/customer_api.py" listen "$LIFE" "$peer" \
        >"$LIFE/listener.log" 2>&1 &
    # Every step counts on this receiver, so its silence has to say why before the first notice.
    local code=0
    for _ in {1..20}; do
        code=0
        curl -s -o /dev/null --max-time 2 --cacert "$LIFE/ca.crt" "https://$peer:9443" || code=$?
        ((code)) || break
        sleep 1
    done
    if ((code)); then
        fail "receiver does not answer: curl=$code process=$(cat "$LIFE/listener.pid" 2>/dev/null || echo none) $(grep -oE '^[A-Za-z.]+(Error|Exception)|sudo: [a-z ]+' "$LIFE/listener.log" | tail -1 || true)"
    fi
    printf 'MODU_WEBHOOK_ALLOWLIST=%s\nSSL_CERT_FILE=%s/ca.crt\n' "$peer" "$LIFE" >> "$config"
}
readable() {
    # The machine's own python3 runs the receiver and the recorder of the commands. On Ubuntu 22.04 it is 3.10, older than
    # the product's. A script it cannot read has to stop the journey here, not to look like a silent receiver later.
    local file said
    for file in "$src"/scripts/acceptance/customer_*.py; do
        if ! said=$(python3 -c 'import sys
name = sys.argv[1]
try:
    compile(open(name, encoding="utf-8").read(), name, "exec")
except SyntaxError as error:
    sys.exit("line %s: %s" % (error.lineno, (error.text or "").strip()))' "$file" 2>&1); then
            fail "$(python3 --version) of this machine cannot read ${file##*/} $said"
            exit 1
        fi
    done
}
certificate() {
    mkdir -p "$MV_DATA/tls"
    openssl req -x509 -newkey rsa:3072 -nodes -days 30 -subj /CN=localhost \
        -addext subjectAltName=DNS:localhost,IP:127.0.0.1 \
        -keyout "$MV_DATA/tls/server.key" -out "$MV_DATA/tls/server.crt" 2>/dev/null
    cp "$MV_DATA/tls/server.crt" "$LIFE/tls/"
}
register() {
    MV_TIMEZONE=UTC deploy/install-service --host 127.0.0.1 --port 8443 --origin "$origin" \
        --cert "$MV_DATA/tls/server.crt" --key "$MV_DATA/tls/server.key" >"$LIFE/register" 2>&1 ||
        fail "register exit=$?"
    # The published unit exits with status 218 on stock Ubuntu 24.04 (docs/deploy.md §3). A slow machine says so late:
    # wait for that or for an answer. A server that needs longer than this is waited for by ready.
    for _ in {1..15}; do
        if [[ $(systemctl --user show modu-team -p ExecMainStatus --value) == 218 ]] || health >/dev/null; then break; fi
        sleep 1
    done
    if [[ $(systemctl --user show modu-team -p ExecMainStatus --value) == 218 ]]; then
        [[ $(git rev-parse HEAD 2>/dev/null || true) == "$old" ]] || fail "new unit failed with status 218"
        result "published unit status=218, retry without ProtectKernelModules as in section 3"
        sed -i '/^ProtectKernelModules=yes$/d' "$units/modu-team.service"
        systemctl --user daemon-reload
        systemctl --user restart modu-team
    fi
}
install_code() {
    cp "$LIFE/admin-password" "$LIFE/init"
    local rc=0
    MV_YES=1 MV_DEVICE=cpu MV_INSPECTION_DEVICE=cpu MV_ENABLE_OCR=0 deploy/install <"$LIFE/init" >"$LIFE/install" 2>&1 || rc=$?
    rm "$LIFE/init"
    result "install exit=$rc"
    if ((rc)); then
        result "failed stage $(grep -Eo 'uv|pip|npm|install-runtime|install-optional|init|error|fatal' "$LIFE/install" | tail -5 | paste -sd ' ')"
    fi
    return "$rc"
}
first_day() {
    step=first-day
    git clone -q "$src" "$HOME/modu-vision"
    cd "$HOME/modu-vision"
    git checkout -q --detach "$old"
    deploy/check-prerequisites >"$LIFE/prerequisites" 2>&1 || result "prerequisites exit=$?"
    install_code
    certificate
    register
    ready "$old"
    api login
    systemctl --user is-active --quiet modu-team-backup.timer || fail "timer off"
    result "scheduled backup=$(systemctl --user is-enabled modu-team-backup.timer)"
    # The published daily backup stops the service. Do not let 03:00 interrupt
    # training, or hold the backup lock when this run takes its own backup.
    systemctl --user stop modu-team-backup.timer
    printf 'MODU_INSPECTION_ROOTS=%s\n' "$MODU_INSPECTION_ROOTS" >> "$config"
    if [[ $PART == A ]]; then listener; fi
    systemctl --user restart modu-team
    ready "$old"
}
backup() {
    local rc=0
    deploy/backup --stop-service "$LIFE/$1.tar.gz" >"$LIFE/$1.log" 2>&1 || rc=$?
    result "backup exit=$rc bytes=$(stat -c %s "$LIFE/$1.tar.gz" || echo 0)"
    if ((rc)); then fail "backup failed"; fi
    ready "$(git rev-parse HEAD)"
}
upgrade() {
    local upgrade_tool rc=0
    systemctl --user stop modu-team-backup.timer
    git fetch -q origin
    upgrade_tool=$(mktemp)
    git show "${MV_RELEASE}:deploy/upgrade" > "$upgrade_tool"
    serving released start
    python3 "$src/scripts/acceptance/customer_run.py" "$step" bash "$upgrade_tool" "$PWD" "$PWD/deploy/teamctl" "$MV_RELEASE" || rc=$?
    rm -f "$upgrade_tool"
    if ((rc)); then fail "upgrade exit=$rc"; fi
    ready "$MV_RELEASE"
    serving released end
    systemctl --user start modu-team-backup.timer
    [[ $(git rev-parse HEAD) == "$MV_RELEASE" ]]
}
return_old() {
    local code=0 digest
    step=return-list
    systemctl --user stop modu-team-backup.timer
    python3 "$src/scripts/acceptance/customer_run.py" "$step" deploy/upgrade --return "$PWD" "$PWD/deploy/teamctl" || code=$?
    digest=$(sed -nE 's/.*--accept-loss ([0-9a-f]{16}) .*/\1/p' "$LIFE/$step.log" | tail -1)
    if [[ $code != 3 || -z $digest ]]; then
        fail "expected loss list and exit 3, got $code"
        return 0
    fi
    if [[ -e $LIFE/sheet ]] && ! grep -Fq -f "$LIFE/sheet" "$LIFE/$step.log"; then
        fail "saved evaluation sheet missing from loss list"
    fi
    ready "$MV_RELEASE"
    step="return"
    api serving published start
    python3 "$src/scripts/acceptance/customer_run.py" "$step" deploy/upgrade --return --accept-loss "$digest" "$PWD" "$PWD/deploy/teamctl" ||
        fail "return exit=$?"
    # A command that says nothing is wrong and changes nothing is no return: neither the comparison nor what follows it
    # would say anything about one.
    if [[ $(git rev-parse HEAD) != "$old" ]]; then
        fail "the return left the program at $(git rev-parse HEAD)"
        exit 1
    fi
    ready "$old"
    if [[ $(health) != "$old" ]]; then
        fail "the returned server does not run the published version"
        exit 1
    fi
    api serving published end
    api compare before
    step=update-again
    upgrade
}
restore() {
    local previous=$MV_DATA code=0
    step="restore-$1"
    serving nobody start
    systemctl --user stop modu-team-backup.timer modu-team
    serving nobody end
    # What had arrived when the last server that knows the address was stopped. A restore sends nothing.
    if [[ -f $LIFE/received ]]; then cp "$LIFE/received" "$LIFE/$step.received"; else : > "$LIFE/$step.received"; fi
    MV_DATA="$LIFE/$step-data"
    deploy/restore "$LIFE/published.tar.gz" "$(cut -d' ' -f1 "$LIFE/published.sha")" >"$LIFE/$step.log" 2>&1 || code=$?
    result "restore exit=$code matches=$(grep -c '일치 · 사진' "$LIFE/$step.log" || true)"
    if ((code)); then
        fail "restore rejected"
        MV_DATA=$previous
        return 0
    fi
    sed -i "s|$previous|$MV_DATA|g" "$config"
    # Reuse the separately kept TLS pair. New backups omit the key.
    mkdir -p "$MV_DATA/tls"
    cp "$previous"/tls/server.{crt,key} "$MV_DATA/tls/"
    register
    ready "$MV_RELEASE"
    api compare before
    if [[ $1 == 2 ]]; then api hook; fi
}
remove_install() {
    step=remove
    backup removal
    api notices retained "$LIFE/removal.tar.gz"
    api save retained
    deploy/uninstall >"$LIFE/remove.log" 2>&1 || fail "uninstall exit=$?"
    while read -r line; do result "$line"; done < "$LIFE/remove.log"
    for entry in "$units"/modu-team{.service,-backup.service,-backup.timer} .team-* web/dist web/node_modules; do
        [[ ! -e $entry ]] || fail "left $entry"
    done
    for entry in "$MV_DATA"/{projects,accounts,tls/server.key,backups} "$config" .git; do
        [[ -e $entry ]] || fail "lost $entry"
    done
    if health >/dev/null; then fail "still running"; fi
    step=reinstall
    install_code
    register
    ready "$MV_RELEASE"
    api compare retained
    step=inspect-last
    api last
}
at_the_switch() {
    # Ends the upgrade between its copy and the switch of the code, a window too short to meet by timing. The product knows
    # nothing of this: the hook is a git that stands first on the PATH of this one command. At ``git checkout --detach`` it
    # kills the process group that customer_run.py made for the upgrade, and it hands everything else to the real git.
    mkdir -p "$LIFE/hook"
    cat > "$LIFE/hook/git" <<HOOK
#!/usr/bin/env bash
if [[ "\$1 \$2" == "checkout --detach" ]]; then touch "$LIFE/at-the-switch"; kill -KILL 0; fi
exec $(command -v git) "\$@"
HOOK
    chmod 700 "$LIFE/hook/git"
    PATH="$LIFE/hook:$PATH" "$@"
}
before_switch() {
    # The published version starts without a word about the upgrade and records (R808). Nothing of that may be lost.
    local pid code=0 said="버전을 바꾸기 전에 멈췄으므로 설치된 버전과 데이터는 바뀌지 않았습니다"
    [[ -f $LIFE/at-the-switch && $(git rev-parse HEAD) == "$old" && -f $MV_DATA/.before-upgrade/return.json ]] || fail "not stopped between copy and switch"
    systemctl --user restart modu-team || true
    ready "$old" || return 1
    api meanwhile
    pid=$(systemctl --user show modu-team -p MainPID --value)
    bash "$LIFE/upgrade" "$PWD" "$PWD/deploy/teamctl" "$MV_RELEASE" > "$LIFE/$step.next" 2>&1 || code=$?
    if ((code == 0)) || ! grep -Fq "$said" "$LIFE/$step.next" || ! grep -Fq 'tools/upgrade --return' "$LIFE/$step.next"; then
        fail "the next upgrade does not say what stopped (exit=$code)"
    fi
    result "the next upgrade is refused (exit=$code) and names the command"
    code=0
    "$PWD/.team-previous/tools/upgrade" --return "$PWD" "$PWD/deploy/teamctl" > "$LIFE/$step.recover" 2>&1 || code=$?
    if ((code)) || ! grep -Fq "$said" "$LIFE/$step.recover" || grep -Fq '새 버전' "$LIFE/$step.recover"; then
        fail "the return does not say that nothing was changed (exit=$code)"
    fi
    result "the return says: $(grep -F -e '판정' -e "$said" "$LIFE/$step.recover" | grep -v / | paste -sd ' ' | cut -c1-280 || true)"
    [[ $(systemctl --user show modu-team -p MainPID --value) == "$pid" ]] || fail "the running service was touched"
    if [[ -e $MV_DATA/.before-upgrade || -e .team-previous ]] || compgen -G "$MV_DATA/backups/.after-upgrade-*" >/dev/null; then
        fail "something of the ended upgrade is left"
    fi
}
interruptions() {
    local code digest started since hook unit="$units/modu-team.service"
    systemctl --user stop modu-team-backup.timer
    printf '\n# local service choice\n[Service]\nRestartSec=6\n' >> "$unit"
    printf 'MV_TIMEZONE=UTC\n' >> "$config"
    systemctl --user daemon-reload
    git show "$MV_RELEASE:deploy/upgrade" > "$LIFE/upgrade"
    for step in dirty low-space fill kill-backup before-switch kill-install kill-migrated port; do
        [[ " ${CASES:-dirty low-space fill kill-backup before-switch kill-install kill-migrated port} " == *" $step "* ]] || continue
        started=$(systemctl --user show modu-team -p MainPID --value)
        case $step in
            dirty) printf '\n' >> README.md;;
            low-space) fallocate -l "$(($(df --output=avail -B1 "$MV_DATA" | tail -1) - 100*1024**2))" "$MV_DATA/backups/filler";;
        esac
        code=0
        hook="env"
        if [[ $step == before-switch ]]; then hook=at_the_switch; fi
        MV_UPGRADE_START_WAIT=15 "$hook" python3 "$src/scripts/acceptance/customer_run.py" "$step" bash "$LIFE/upgrade" \
            "$PWD" "$PWD/deploy/teamctl" "$MV_RELEASE" || code=$?
        rm -f "$MV_DATA/backups/filler"
        if [[ $step == dirty ]]; then
            git diff --quiet README.md && fail "lost local change"
            git restore README.md
        fi
        if [[ $step == dirty || $step == low-space ]]; then
            [[ $code != 0 && $(systemctl --user show modu-team -p MainPID --value) == "$started" ]] || fail "expected refusal before stop"
        elif [[ $step == kill-* ]]; then
            [[ $code == 247 ]] || fail "not killed by SIGKILL ($code)"
            since=@$(date +%s.%6N)
            systemctl --user restart modu-team || true
            if [[ $step != kill-backup ]]; then
                recovery "$since"
                systemctl --user stop modu-team
                digest="$PWD/.team-previous/tools/upgrade"
                if [[ -x $digest ]]; then
                    "$digest" --return "$PWD" "$PWD/deploy/teamctl" > "$LIFE/$step.recover" 2>&1 ||
                        fail "journal command exit=$?"
                fi
            fi
        elif [[ $step == before-switch ]]; then
            [[ $code == 247 ]] || fail "not killed by SIGKILL ($code)"
            before_switch
        elif [[ $step == port ]]; then
            [[ $code != 0 ]] || fail "update while port occupied"
            if grep -Fq 'tools/upgrade --return' "$LIFE/port.log"; then
                "$PWD/.team-previous/tools/upgrade" --return "$PWD" "$PWD/deploy/teamctl" > "$LIFE/port.recover" 2>&1 ||
                    fail "printed recovery command exit=$?"
            fi
        else
            [[ $code != 0 ]] || fail "update did not stop"
            if ! health >/dev/null; then
                result "offline after $step, restarting after clearing fault"
                systemctl --user restart modu-team || true
            fi
        fi
        ready "$old" || return 1
        if ! grep -qx 'RestartSec=6' "$unit" || ! grep -qx 'MV_TIMEZONE=UTC' "$config"; then
            fail "site settings changed"
        fi
        api records
    done
}
offline_install() {
    local start=$SECONDS free
    free=$(df --output=avail -B1 "$HOME" | tail -1)
    "$bundle/install" "$LIFE/$step" cpu < "$LIFE/admin-password" > "$LIFE/$step.install" 2>&1 || {
        fail "bundle install exit=$?"
        return 1
    }
    result "installed in $((SECONDS-start))s start_free=$free disk_delta=$((free-$(df --output=avail -B1 "$HOME" | tail -1))) bytes"
    cd "$LIFE/$step"
    register
    ready null
    api login
}
isolated() {
    # Both this shell and the registered units are descendants of user@UID.service.
    local published=$MV_DATA
    step=offline
    cd "$LIFE"
    local bundle=$1
    export MV_TIMEZONE=UTC
    MV_DATA="$LIFE/offline-data"
    certificate
    offline_install
    api small
    deploy/uninstall > "$LIFE/uninstall" 2>&1
    mv "$config" "$LIFE/offline-env"
    step=offline-update
    cp "$LIFE/original-env" "$config"
    MV_DATA=$published
    cp "$MV_DATA/tls/server.crt" "$LIFE/tls/"
    offline_install
    api check-small
    systemctl --user is-active --quiet modu-team-backup.timer
    # Retire the earlier checkout only after checking the new service. Keep it for a return.
    mv "$HOME/modu-vision" "$LIFE/retired"
    ready null
    step=offline-return
    systemctl --user disable --now modu-team-backup.timer modu-team.service
    deploy/backup "$LIFE/offline-new.tar.gz" > "$LIFE/new-backup" 2>&1
    mv "$MV_DATA" "$LIFE/new-data"
    mv "$LIFE/retired" "$HOME/modu-vision"
    cd "$HOME/modu-vision"
    sha256sum -c --status "$LIFE/offline-old.sha"
    deploy/restore "$LIFE/offline-old.tar.gz" > "$LIFE/restore-offline" 2>&1
    mkdir -p "$MV_DATA/tls"
    cp "$LIFE/new-data"/tls/server.{crt,key} "$MV_DATA/tls/"
    cp "$LIFE/original-env" "$config"
    cp "$LIFE"/modu-team* "$units/"
    systemctl --user daemon-reload
    systemctl --user enable --now modu-team.service modu-team-backup.timer
    ready "$old"
    api check-small
    systemctl --user is-active --quiet modu-team-backup.timer
    result "offline return verified"
}
offline() {
    local start archive free rc=0
    first_day
    api small
    systemctl --user disable --now modu-team-backup.timer modu-team > "$LIFE/disable" 2>&1
    deploy/backup "$LIFE/offline-old.tar.gz" > "$LIFE/old-backup" 2>&1
    sha256sum "$LIFE/offline-old.tar.gz" > "$LIFE/offline-old.sha"
    mv "$config" "$LIFE/original-env"
    mv "$units"/modu-team* "$LIFE/"
    systemctl --user daemon-reload
    uv cache clean > "$LIFE/clean" 2>&1
    npm cache clean --force >> "$LIFE/clean" 2>&1
    python3 -m pip cache purge >> "$LIFE/clean" 2>&1
    step=bundle
    cd "$src"
    start=$SECONDS
    free=$(df --output=avail -B1 "$HOME" | tail -1)
    export LIFE_BUILD_START LIFE_BUILD_FREE="$free"
    LIFE_BUILD_START=$(date +%s)
    MV_OFFLINE_REHEARSAL=1 deploy/offline/build "$MV_RELEASE" "$LIFE/delivery" --cpu-only > "$LIFE/build" 2>&1 || rc=$?
    result "build exit=$rc elapsed=$((SECONDS-start))s start_free=$free"
    if ((rc)); then
        if grep -q 'Delivery blocked by licence review' "$LIFE/build"; then
            result "Delivery blocked by licence review. No customer archive was published."
            [[ -z $(find "$LIFE/delivery" -name '*.tar.gz' -print -quit) ]] || fail "unexpected archive"
            grep -q '^RESULT offline-return: offline return verified' "$LIFE/build" || fail "offline rehearsal incomplete"
            result "review count=$(jq '.policy_flags | length' "$LIFE"/delivery/SBOM-*.json)"
            grep -E '^(RESULT|FAILED) ' "$LIFE/build" || fail "no pre-publication checks"
        else
            # No installation data or full build output on the public runner.
            grep -E '^(RESULT|FAILED) ' "$LIFE/build" || true
            result "last build stages $(grep -Eo 'error TS[0-9]+|npm error|ERROR:|uv venv|vite v[0-9]+|Traceback|sha256sum|pip download' "$LIFE/build" | tail -4 | paste -sd ' ' || true)"
            fail "builder stopped before licence review"
        fi
        return 0
    fi
    archive=$(find "$LIFE/delivery" -name '*.tar.gz' -print -quit)
    tail -1 "$LIFE/build" | sha256sum -c --status
    result "archive bytes=$(stat -c %s "$archive")"
    tar --same-permissions -C "$LIFE" -xzf "$archive"
    qualify "$LIFE/modu-vision"
}
qualify() {
    local cgroup tool bundle=$1
    step=qualification
    result "unpacked=$(du -sb "$bundle" | cut -f1) bytes prepared=$(($(date +%s)-LIFE_BUILD_START))s disk_delta=$((LIFE_BUILD_FREE-$(df --output=avail -B1 "$HOME" | tail -1))) bytes"
    cgroup=$(systemctl show "user@$(id -u).service" -p ControlGroup --value)
    [[ $cgroup == */user@*.service ]]
    # Leave the Actions agent outside the test. No outgoing IPv4 or IPv6 except loopback
    # from any command run by this service manager, including the installer and its children.
    for tool in iptables-legacy ip6tables-legacy; do
        sudo "$tool" -I OUTPUT ! -o lo -m cgroup --path "${cgroup#/}" -j REJECT
    done
    result "caches cleared, only loopback allowed for the user service manager"
    systemd-run --user --collect --wait --pipe --working-directory="$src" \
        --setenv=GITHUB_ACTIONS=true --setenv=MV_THROWAWAY_MACHINE=1 --setenv=RUNNER_ENVIRONMENT=github-hosted \
        --setenv="LIFE=$LIFE" --setenv=PART=B "$src/scripts/acceptance/customer_life.sh" isolated "$bundle"
}
if [[ ${1:-} == isolated ]]; then nested=yes; isolated "$2"; exit; fi
if [[ ${1:-} == qualify ]]; then nested=yes; qualify "$2"; exit; fi
readable
openssl rand -hex 24 > "$LIFE/admin-password"
if [[ $PART == B ]]; then offline; exit; fi
if [[ $PART == C ]]; then
    truncate -s 4G "$LIFE/volume"
    mkfs.ext4 -q -m 0 "$LIFE/volume"
    mkdir -p "$MV_DATA"
    sudo mount -o loop "$LIFE/volume" "$MV_DATA"
    sudo chown "$USER" "$MV_DATA"
    sudo rmdir "$MV_DATA/lost+found"
fi
first_day
step=work
api work
if [[ $PART == C ]]; then
    api freeze
    interruptions
    exit
fi
step=snapshot
api save before
step=backup
backup published
sha256sum "$LIFE/published.tar.gz" > "$LIFE/published.sha"
api notices before "$LIFE/published.tar.gz"
step=update
api admin
upgrade
api admin
step=compare
api compare before
if [[ $THROUGH == 6 ]]; then exit; fi
step="continue"
api again
backup continued
return_old
if [[ $THROUGH == 8 ]]; then exit; fi
restore 1
restore 2
remove_install
