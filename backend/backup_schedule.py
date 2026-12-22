"""The backup schedule that the installer registered with systemd: its state, one extra run, and how many it keeps.

systemd is the only scheduler. Nothing here waits for a time or makes a backup: the server reads the state of the
installed timer and asks the user service manager to start the same unit the timer starts. Starting a unit that is
already running joins that run, and ``deploy/backup`` refuses a second one with its own lock, so two servers, or the
timer and an administrator, cannot make two backups at once.

``deploy/backup-scheduled`` calls the two commands below. They need nothing but the standard library and the last
success record.

    python -m backend.backup_schedule prepare DATA                  prints how many backups to keep, or refuses
    python -m backend.backup_schedule rotate FOLDER KEEP ARCHIVE    deletes the oldest beyond KEEP, never ARCHIVE
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time

from backend import server_settings, service_environment

KEEP = "backup-keep"
KEEP_ENV = "MV_BACKUP_KEEP"
DEFAULT_KEEP = 7
FAILURE = "last-scheduled-failure"
REQUEST = "requested.json"
SCHEDULED_NAME = re.compile(r"(\d{8}T\d{6})\d{9}Z\.tar\.gz")
# What the installer writes: once a day plus two hours. Any other value was chosen by a person and stays as written.
INSTALLED_ALERT = 93600
ALERT_MARGIN = 7200
# Clocks of two readings may differ by a moment. Anything further ahead was stamped before the clock was set back.
CLOCK_SLACK = 300
STAMP = re.compile(r"[A-Z][a-z]{2} (\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})(?:\.\d+)? UTC")


def unit_name():
    return os.environ.get("MV_BACKUP_UNIT", "").strip() or "modu-team-backup"


def team_unit():
    return os.environ.get("MV_TEAM_UNIT", "").strip() or "modu-team.service"


@dataclass(frozen=True)
class Schedule:
    """``other``: a timer is installed, but it backs up another data folder. ``unknown``: systemd did not answer."""
    state: str
    next_run: datetime | None = None
    last_trigger: datetime | None = None
    running: bool = False
    calendar: tuple = ()
    interval: int | None = None
    keep: str | None = None
    server_pid: int | None = None

    @property
    def ours(self):
        return self.state in ("active", "inactive")


def _systemctl(*arguments, timeout=2):
    return subprocess.run(["systemctl", "--user", *arguments], capture_output=True, encoding="utf-8",
                          errors="replace", timeout=timeout, env={**os.environ, "LC_ALL": "C"})


def _blocks(text):
    """``systemctl show`` of several units: one block each. A repeated property keeps every value."""
    units = {}
    for block in text.split("\n\n"):
        values = {}
        for line in block.splitlines():
            name, _, value = line.partition("=")
            values.setdefault(name, []).append(value)
        if values.get("Id"):
            units[values["Id"][0]] = values
    return units


def _first(values, name):
    return (values.get(name) or [""])[0]


def _stamp(text):
    found = STAMP.fullmatch(text.strip())
    if not found:
        return None
    return datetime.strptime(found[1], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)


def unit_settings(values, names):
    """The unit's own settings. systemd applies EnvironmentFile after Environment, and a later file wins."""
    lines = []
    for text in values.get("Environment", ()):
        try:
            lines += shlex.split(text)
        except ValueError:
            lines += text.split()
    for text in values.get("EnvironmentFiles", ()):
        if text:
            lines += [f"{name}={value}" for name, value in
                      service_environment._assignments(Path(text.rpartition(" (ignore_errors=")[0] or text))]
    found = {}
    for line in lines:
        name, _, value = line.partition("=")
        value = value.strip()
        if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if name.strip() in names:
            found[name.strip()] = value
    return found


@lru_cache(maxsize=16)
def longest_gap(calendars):
    """The longest time between two runs of these calendar expressions, in seconds. None when it is not known."""
    runs, horizon = set(), None
    for expression in calendars:
        try:
            shown = subprocess.run(["systemd-analyze", "calendar", "--iterations=16", expression], capture_output=True,
                                   encoding="utf-8", errors="replace", timeout=2,
                                   env={**os.environ, "LC_ALL": "C", "TZ": "UTC"})
        except (OSError, subprocess.TimeoutExpired):
            return None
        found = [_stamp(text) for text in re.findall(r"(?:Next elapse|Iter\. #\d+|Iteration #\d+): (.+)", shown.stdout)]
        found = [at for at in found if at is not None]
        if shown.returncode or len(found) < 2:
            return None
        runs.update(found)
        horizon = min(horizon, found[-1]) if horizon else found[-1]
    ordered = sorted(at for at in runs if at <= horizon) if horizon else []
    return max((int((b - a).total_seconds()) for a, b in zip(ordered, ordered[1:])), default=None)


def read(root):
    """The installed schedule as systemd reports it now."""
    timer, service, server = f"{unit_name()}.timer", f"{unit_name()}.service", team_unit()
    try:
        shown = _systemctl("show", "--timestamp=us+utc", timer, service, server, "-p", "Id", "-p", "LoadState",
                           "-p", "ActiveState", "-p", "NextElapseUSecRealtime", "-p", "LastTriggerUSec",
                           "-p", "TimersCalendar", "-p", "MainPID", "-p", "Environment", "-p", "EnvironmentFiles")
    except (OSError, subprocess.TimeoutExpired):
        return Schedule("unknown")
    units = _blocks(shown.stdout) if shown.returncode == 0 else {}
    if timer not in units or service not in units:
        return Schedule("unknown")
    pid = _first(units.get(server, {}), "MainPID")
    server_pid = int(pid) if pid.isdigit() and int(pid) else None
    if _first(units[timer], "LoadState") != "loaded" or _first(units[service], "LoadState") != "loaded":
        return Schedule("missing", server_pid=server_pid)
    try:
        settings = unit_settings(units[service], {"MV_DATA", KEEP_ENV})
    except ValueError:
        return Schedule("unknown", server_pid=server_pid)
    data = settings.get("MV_DATA", "")
    if not data or Path(data).resolve() != Path(root).resolve():
        return Schedule("other", server_pid=server_pid)
    calendar = tuple(found[1] for text in units[timer].get("TimersCalendar", ())
                     for found in re.finditer(r"OnCalendar=(.+?) ;", text))
    active = _first(units[timer], "ActiveState") == "active"
    return Schedule(
        "active" if active else "inactive",
        next_run=_stamp(_first(units[timer], "NextElapseUSecRealtime")) if active else None,
        last_trigger=_stamp(_first(units[timer], "LastTriggerUSec")),
        running=_first(units[service], "ActiveState") in ("activating", "active", "deactivating", "reloading"),
        calendar=calendar, interval=longest_gap(calendar) if calendar else None,
        keep=settings.get(KEEP_ENV), server_pid=server_pid,
    )


_recent = {}
_recent_lock = threading.Lock()


def recent(root, seconds=60):
    """``read`` for places that ask on every status poll."""
    key = (str(root), unit_name())
    with _recent_lock:
        at, found = _recent.get(key, (None, None))
        if at is None or time.monotonic() - at > seconds:
            found = read(root)
            _recent.clear()
            _recent[key] = time.monotonic(), found
        return found


def alert_age(root):
    """Seconds without a success before the overdue alert, 0 when it is off, None when the setting is not a number of
    seconds: no alert comes then either, but nobody chose that. The installed value follows the installed schedule."""
    text = os.environ.get(service_environment.BACKUP_ALERT, "").strip() or "0"
    if not re.fullmatch(r"[0-9]{1,12}", text):
        return None
    age = int(text)
    if age != INSTALLED_ALERT:
        return age
    schedule = recent(root)
    return schedule.interval + ALERT_MARGIN if schedule.ours and schedule.interval else age


def start(unit=None):
    """Ask systemd for the run the timer would start. Returns its message when it refuses."""
    try:
        done = _systemctl("start", "--no-block", "--", unit or f"{unit_name()}.service", timeout=10)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return str(exc) or type(exc).__name__
    return "" if done.returncode == 0 else (done.stderr.strip() or f"systemctl {done.returncode}")[:500]


def lock_held(path):
    """Does another process hold this lock file? Read from the kernel's list: taking the lock to find out could make
    an upgrade that starts at the same moment fail. When it cannot be told, the answer is yes."""
    try:
        info = os.stat(path)
    except FileNotFoundError:
        return False
    except OSError:
        return True
    try:
        wanted = f"{os.major(info.st_dev):02x}:{os.minor(info.st_dev):02x}:{info.st_ino}"
        return any(len(row) > 5 and row[1] == "FLOCK" and row[5] == wanted
                   for row in map(str.split, Path("/proc/locks").read_text().splitlines()))
    except OSError:
        return True


# ---------- how many backups stay ----------

def environment_keep(text):
    text = text or str(DEFAULT_KEEP)
    if not re.fullmatch(r"[1-9][0-9]{0,3}", text):
        raise ValueError("MV_BACKUP_KEEP에 1부터 9999까지의 보관 개수를 지정하십시오.")
    return int(text)


def expected_size(root):
    from backend.team_restore import BACKUP_STATUS, read_backup_metadata

    try:
        size = (read_backup_metadata(root, BACKUP_STATUS) or {}).get("sizeBytes")
    except (OSError, ValueError, AttributeError, RecursionError):
        return 0
    return size if type(size) is int and size > 0 else 0


def prepare(root):
    """Before the service stops: a backup that certainly does not fit must not stop the line for nothing."""
    # The count saved on the screen wins over the environment. One that cannot be read stops the run: guessing
    # would delete backups.
    saved = server_settings.load(root, KEEP)
    keep = saved["value"] if saved else environment_keep(os.environ.get(KEEP_ENV))
    needed, free = expected_size(root), shutil.disk_usage(root / "backups").free
    if free < needed:
        from backend.team_restore import human_size

        raise ValueError(f"디스크 여유 공간이 부족하여 서비스를 멈추지 않고 백업을 취소했습니다. 필요한 공간 약 "
                         f"{human_size(needed)}, 여유 공간 {human_size(free)}입니다.")
    return keep


def rotation_order(names, now=None):
    """Newest first. A name stamped later than now dates from before the clock was set back: it counts as oldest,
    otherwise it would push out every backup made since."""
    limit = ((datetime.now(timezone.utc) if now is None else now) + timedelta(seconds=CLOCK_SLACK)).strftime("%Y%m%dT%H%M%S")
    return sorted((name for name in names if SCHEDULED_NAME.fullmatch(name)),
                  key=lambda name: (name[:15] <= limit, name), reverse=True)


def rotate(folder, keep, made, now=None):
    names = [path.name for path in folder.iterdir() if not path.is_symlink() and path.is_file()]
    others = [name for name in rotation_order(names, now) if name != made]
    expired = others[max(0, keep - 1):]
    for name in expired:
        (folder / name).unlink(missing_ok=True)
    return expired


# ---------- what the last run said ----------

def failure(root):
    """(time, reason or None) of the last failed scheduled run. Releases before this one left an empty file."""
    marker = root / "backups" / FAILURE
    try:
        if marker.parent.is_symlink() or marker.is_symlink():
            return None, None
        at = marker.stat().st_mtime
        with marker.open("rb") as stream:
            reason = stream.read(2000).decode("utf-8", errors="ignore").strip()
        return at, reason[:500] or None
    except OSError:
        return None, None


def cut_short(root):
    """The start time of a scheduled run that never ended, when nothing succeeded after it. The record is written
    before the first file is read, so a power failure leaves it; a serving server means that no backup runs now."""
    from backend.team_restore import backup_history

    for row in backup_history(root):
        if row.get("result") == "succeeded":
            return None
        if row.get("result") == "unconfirmed" and row.get("kind") == "scheduled":
            return row.get("startedAt")
    return None


def request(root, by):
    from backend.team_restore import _backup_folder, write_json

    write_json(_backup_folder(root) / REQUEST, dict(at=datetime.now(timezone.utc).isoformat(), by=by), durable=True)


def withdraw_request(root):
    try:
        (root / "backups" / REQUEST).unlink(missing_ok=True)
    except OSError:
        pass


def take_request(root, started):
    """Who asked for this run on the screen, for its record. A request that never reached a backup is dropped."""
    from backend.team_restore import read_backup_metadata

    try:
        row = read_backup_metadata(root, REQUEST)
        withdraw_request(root)
        if row and abs((started - datetime.fromisoformat(row["at"])).total_seconds()) <= 600:
            return str(row["by"])[:200]
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        pass
    return None


def main(action, *arguments):
    if action == "prepare":
        print(prepare(Path(arguments[0]).resolve()))
    elif action == "rotate":
        folder, keep, made = arguments
        rotate(Path(folder), int(keep), made)
    else:
        raise ValueError(f"알 수 없는 작업: {action}")


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except (ValueError, OSError) as exc:
        print(exc, file=sys.stderr)
        sys.exit(2)
