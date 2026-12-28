"""What an administrator has to know before an upgrade, and the exact commands for the work that stays in the shell.

Everything here only reads. The pre-upgrade check is the one of the installed release, run the way ``deploy/upgrade``
runs it; ``deploy/upgrade`` itself runs the check of the new release before it stops anything, so the screen must not
call this one final. The server never fetches or runs another release.
"""
from datetime import datetime, timezone
import os
from pathlib import Path
import shlex
import subprocess
import sys
import threading
import time

from backend import backup_schedule, team_restore
from backend.engine.process_isolation import session_isolation

REPOSITORY = Path(__file__).resolve().parent.parent
RECORD = "last-upgrade-check.json"
OPTIONS = ("MV_ENABLE_ANOMALY", "MV_ENABLE_RFDETR_OBB", "MV_ENABLE_OCR_TRAIN", "MV_ENABLE_ENHANCEMENT",
           "MV_ENABLE_OCR", "MV_ENABLE_OCR_SERVER")
MAX_LINES = 500
# What stays out of a backup is asked before anything moves: afterwards the settings name files that are not there.
RESTORE = """\
  set -eo pipefail
%s  left_out=$(.team-backend/bin/python backend/service_environment.py left-out "$MV_DATA")
  deploy/teamctl stop
  saved="${MV_DATA}.before-restore-$(date -u +%%Y%%m%%dT%%H%%M%%SZ)"
  test ! -e "$saved"
  test -s "$MV_DATA/backups/$MV_BACKUP_NAME"
  mv -- "$MV_DATA" "$saved"
  deploy/restore "$saved/backups/$MV_BACKUP_NAME"
  # 백업에 없는 TLS 개인 키와 비밀 파일을 보존한 폴더에서 가져옵니다.
  printf '%%s\\n' tls/server.key "$left_out" |
    while IFS= read -r name; do
      if [ -e "$saved/$name" ] && [ ! -e "$MV_DATA/$name" ]; then
        mkdir -p -- "$(dirname -- "$MV_DATA/$name")"
        cp -a -- "$saved/$name" "$MV_DATA/$name"
      fi
    done
"""
# docs/deploy.md has the same block; backend/tests/test_server_care_2026_12_22.py compares them.
ROLLBACK = """\
git show "${MV_RELEASE}:deploy/rollback" > "$HOME/modu-rollback" &&
  bash "$HOME/modu-rollback" "$MV_RELEASE" "$MV_PREVIOUS" "$MV_BACKUP_NAME"
"""
UPGRADE = """\
(
  upgrade_tool=$(mktemp) || exit
  trap 'rm -f -- "$upgrade_tool"' EXIT
  git show "${MV_RELEASE}:deploy/upgrade" > "$upgrade_tool" &&
    bash "$upgrade_tool" %s"$PWD" "$PWD/deploy/teamctl" "$MV_RELEASE"
)
"""
CHECK = """\
  printf '%s  %s\\n' "$MV_BACKUP_SHA256" "$MV_DATA/backups/$MV_BACKUP_NAME" | sha256sum --check
"""


def restore_block(checked):
    """Compare the archive before anything stops, when its backup recorded a checksum."""
    return "(\n" + RESTORE % (CHECK if checked else "") + "  deploy/teamctl start\n)\n"


def _git(*arguments):
    try:
        done = subprocess.run(["git", "--no-optional-locks", "-C", str(REPOSITORY), *arguments], capture_output=True,
                              encoding="utf-8", errors="replace", timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


def source():
    """(is it a git checkout, revision, number of local changes). An offline bundle carries no git folder."""
    if not (REPOSITORY / ".git").exists():
        return False, None, None
    revision, changes = _git("rev-parse", "HEAD"), _git("status", "--porcelain")
    return True, revision and revision.strip(), None if changes is None else len(changes.splitlines())


def upgrade_backups(root):
    """Backups made by deploy/upgrade, newest first, with the start of the commit each one belongs to."""
    folder, found = root / "backups", []
    if folder.is_symlink() or not folder.is_dir():
        return found
    for path in folder.iterdir():
        name = backup_schedule.UPGRADE_NAME.fullmatch(path.name)
        if name and path.is_file() and not path.is_symlink():
            found.append(dict(archive=path.name, previous=name[2], bytes=path.stat().st_size))
    return sorted(found, key=lambda row: row["archive"], reverse=True)


def installed_options():
    """The choices of the installation, as deploy/install recorded them. An upgrade has to repeat them."""
    try:
        device, *flags = (REPOSITORY / ".team-backend" / ".installed-options").read_text(encoding="utf-8").strip().split(":")
    except (OSError, ValueError):
        return [f"MV_DEVICE={shlex.quote(os.environ.get('MV_DEVICE') or 'cpu')}"], False
    return ([f"MV_DEVICE={shlex.quote(device)}"]
            + [f"{name}=1" for name, flag in zip(OPTIONS, flags) if flag == "1"]), True


def serve_arguments():
    """Address and certificate this server was started with, for the command that registers its service."""
    given, found = sys.argv[1:], []
    for name in ("--port", "--host", "--origin", "--cert", "--key"):
        for index, word in enumerate(given):
            value = word.partition("=")[2] if word.startswith(name + "=") else (
                given[index + 1] if word == name and index + 1 < len(given) else None)
            if value:
                found += [name, value]
                break
    return found


def schedule_commands(root, state):
    """How to get the installer's backup timer running, by what is wrong with it."""
    timer, folder = f"{backup_schedule.unit_name()}.timer", shlex.quote(str(REPOSITORY))
    if state == "inactive":
        return [f"systemctl --user enable --now {timer}"]
    if state == "missing":
        return [f"cd {folder}", f"systemctl --user stop {shlex.quote(backup_schedule.team_unit())}",
                shlex.join(["env", f"MV_DATA={root}", "deploy/install-service", *serve_arguments()]),
                f"systemctl --user list-timers {timer}"]
    if state == "other":
        return [f"systemctl --user cat {backup_schedule.unit_name()}.service"]
    if state == "unknown":
        return [f"systemctl --user status {timer}"]
    return []


def commands(root, checkout, backups, latest, needs_acknowledgement, sha256=None):
    timer = f"{backup_schedule.unit_name()}.timer"
    options, _ = installed_options()
    enter = "\n".join([f"cd {shlex.quote(str(REPOSITORY))}", f"export MV_DATA={shlex.quote(str(root))}",
                       "export " + " ".join(options), f"export MV_TEAM_UNIT={shlex.quote(backup_schedule.team_unit())}"])
    named = shlex.quote(latest) if latest else "백업_파일_이름"
    checksum = f"# 다른 백업을 쓰면 SHA-256도 그 백업의 값으로 바꾸십시오.\nexport MV_BACKUP_SHA256={sha256}\n" if sha256 else ""
    found = dict(
        pauseSchedule=f"systemctl --user stop {timer}",
        resumeSchedule=f"systemctl --user start {timer}\nsystemctl --user list-timers {timer}",
        restore=f"{enter}\nexport MV_BACKUP_NAME={named}\n{checksum}{restore_block(sha256)}",
    )
    if checkout:
        acknowledge = "--ack-pretrained-removal " if needs_acknowledgement else ""
        previous = backups[0] if backups else None
        found.update(
            upgrade=f"{enter}\nexport MV_RELEASE=새_커밋_SHA\ngit fetch origin\n{UPGRADE % acknowledge}",
            rollback=(f"{enter}\nexport MV_RELEASE=$(git rev-parse HEAD)\nexport MV_PREVIOUS={previous['previous']}\n"
                      f"export MV_BACKUP_NAME={shlex.quote(previous['archive'])}\n{ROLLBACK}") if previous else None,
        )
    found["bundleCheck"] = ("sha256sum modu-vision-*.tar.gz\n"
                            "tar --same-permissions -xzf modu-vision-COMMIT-SELECTION.tar.gz\n"
                            "python3 ./modu-vision/inventory.py ./modu-vision")
    return found


def _write_record(root, row):
    team_restore.write_json(team_restore._backup_folder(root) / RECORD, row, durable=True)


class Check:
    """The installed release's pre-upgrade check, one at a time, away from the request."""

    def __init__(self, root, stop=None):
        self.root, self.stop = Path(root), stop or threading.Event()
        self.lock, self.thread, self.current = threading.Lock(), None, None

    def running(self):
        return self.thread is not None and self.thread.is_alive()

    def record(self):
        if self.running() or self.current and self.current["state"] != "running":
            return dict(self.current)
        try:
            row = team_restore.read_backup_metadata(self.root, RECORD)
        except (OSError, ValueError, RecursionError):
            return None
        # Still "running" in the file: that server stopped in the middle.
        return row if isinstance(row, dict) and row.get("state") != "running" else None

    def start(self, by, revision):
        with self.lock:
            if self.running():
                return None
            self.current = dict(state="running", startedAt=datetime.now(timezone.utc).isoformat(), by=by,
                                revision=revision)
            _write_record(self.root, self.current)
            self.thread = threading.Thread(target=self._run, name="UpgradeCheck", daemon=True)
            self.thread.start()
            return self.thread

    def _run(self):
        try:
            result = run_check(self.root, self.stop)
        except OSError as exc:
            result = dict(state="failed", error=str(exc)[:500], lines=[])
        if result is None:
            return
        done = dict(self.current, **result, finishedAt=datetime.now(timezone.utc).isoformat())
        try:
            _write_record(self.root, done)
        except OSError:
            pass  # this server still tells the result
        self.current = done  # only now: a result is told once its record stands


def run_check(root, stop, timeout=1800):
    script = REPOSITORY / "backend" / "team_upgrade_precheck.py"
    environment = {name: os.environ[name] for name in ("PATH", "HOME", "PRETRAINED_WEIGHTS_CACHE_DIR") if name in os.environ}
    child = subprocess.Popen([sys.executable, str(script), str(root)], stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
                             env={**environment, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}, **session_isolation())
    lines, reader = [], None

    def read():
        for line in child.stdout:
            lines.append(line.strip()[:1000])

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    until = time.monotonic() + timeout
    while child.poll() is None:
        if stop.wait(0.1) or time.monotonic() > until:
            child.kill()
            child.wait()
            return None if stop.is_set() else dict(state="failed", error="사전 점검이 제한 시간 안에 끝나지 않았습니다.", lines=[])
    reader.join(5)
    child.stdout.close()
    found = [line for line in lines if line]
    if child.returncode not in (0, 3):
        return dict(state="failed", error=(found[-1] if found else f"종료 코드 {child.returncode}")[:500], lines=[])
    # The last line of exit code 3 tells a shell user to add the option. The command on the screen already has it.
    findings = [line for line in found if " | " in line]
    return dict(state="succeeded", needsAcknowledgement=child.returncode == 3, lines=findings[:MAX_LINES],
                omitted=max(0, len(findings) - MAX_LINES))
