"""The backup schedule that the installer registered with systemd: its state, one extra run, and how many it keeps.

systemd is the only scheduler. Nothing here waits for a time or makes a backup: the server reads the state of the
installed timer and asks the user service manager to start the same unit the timer starts. Starting a unit that is
already running joins that run, and ``deploy/backup`` refuses a second one with its own lock, so two servers, or the
timer and an administrator, cannot make two backups at once.

``deploy/backup-scheduled`` calls the two commands below. They import no part of the server: the first one runs while
the service still does.

    python -m backend.backup_schedule prepare DATA              prints how many backups to keep, or refuses
    python -m backend.backup_schedule rotate DATA KEEP ARCHIVE  deletes the oldest beyond KEEP, never ARCHIVE
                                                                (backend/backup_rotation.py), and the oldest that
                                                                upgrades left, beyond UPGRADE_KEEP
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time

from backend import data_names, disk_space, server_settings, service_environment

KEEP = "backup-keep"
KEEP_ENV = "MV_BACKUP_KEEP"
DEFAULT_KEEP = 7
# Each one is the way back from an upgrade. Nobody goes back three upgrades.
UPGRADE_KEEP = 3
FAILURE = "last-scheduled-failure"
REQUEST = "requested.json"
SCHEDULED_NAME = re.compile(r"(\d{8}T\d{6})\d{9}Z\.tar\.gz")
UPGRADE_NAME = re.compile(r"(\d{8}T\d{6})Z-([0-9a-f]{12})-\w+\.tar\.gz")  # as deploy/upgrade names them
# What the installer writes: once a day plus two hours. Any other value was chosen by a person and stays as written.
INSTALLED_ALERT = 93600
ALERT_MARGIN = 7200
# Without a setting, two missed runs are reported. A schedule that cannot be read counts as one run a day.
MISSED_RUNS = 2
DAY = 86400
# Clocks of two readings may differ by a moment. Anything further ahead was stamped before the clock was set back.
CLOCK_SLACK = 300
STAMP = re.compile(r"[A-Z][a-z]{2} (\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})(?:\.\d+)? UTC")


def team_data(root):
    """Is this the data folder of a team server? Only that one has a schedule."""
    return (root / "accounts" / "accounts.sqlite").is_file()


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
    # When the last run ended in the unit state "failed", whatever it left in the data folder.
    failed_at: datetime | None = None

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
    read = []
    for text in values.get("Environment", ()):
        read += service_environment._shown_assignments(text)
    for text in values.get("EnvironmentFiles", ()):
        if text:
            path, mark, ignored = text.rpartition(" (ignore_errors=")
            required = not (mark and ignored.startswith("yes"))
            read += service_environment._assignments(Path(path if mark else text), required=required) or []
    found = {name: value for name, value in read if name in names}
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
                           "-p", "ActiveState", "-p", "InactiveEnterTimestamp", "-p", "NextElapseUSecRealtime", "-p", "LastTriggerUSec",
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
        failed_at=(_stamp(_first(units[service], "InactiveEnterTimestamp"))
                   if _first(units[service], "ActiveState") == "failed" else None),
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
    """Seconds without a success before the overdue alert, 0 when someone turned it off, None when the setting is not a
    number of seconds: no alert comes then either, but nobody chose that. The installed value follows the installed
    schedule. Without a setting the alert is on, for a team installation: a single-user one has no schedule."""
    text = os.environ.get(service_environment.BACKUP_ALERT, "").strip()
    if not text:
        if not team_data(root):
            return 0
        schedule = recent(root)
        return MISSED_RUNS * (schedule.interval if schedule.ours and schedule.interval else DAY) + ALERT_MARGIN
    if not re.fullmatch(r"[0-9]{1,12}", text):
        return None
    age = int(text)
    if age != INSTALLED_ALERT:
        return age
    schedule = recent(root)
    return schedule.interval + ALERT_MARGIN if schedule.ours and schedule.interval else age


STARTED = "schedule-started"


def begin_count(root):
    """The overdue alert is on without a setting. Where no backup was ever made, it counts from the first start of a
    server that knows it, as install-service has a new installation count from its registration."""
    from backend.team_restore import BACKUP_STATUS, _backup_folder

    if os.environ.get(service_environment.BACKUP_ALERT, "").strip() or not team_data(root):
        return
    folder = _backup_folder(root)
    if not (folder / STARTED).exists() and not (folder / BACKUP_STATUS).exists():
        data_names.write(root, Path(folder.name) / STARTED, b"")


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
                   for row in map(str.split, Path("/proc/locks").read_text(encoding="utf-8").splitlines()))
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


def same_file_system(root):
    """Do the backups lie on the file system of the data? None when it cannot be told."""
    try:
        folder = root / "backups"
        return os.stat(folder if folder.exists() else root).st_dev == os.stat(root).st_dev
    except OSError:
        return None


def data_size(root):
    """The most a first backup can take: photos hardly shrink, everything else does."""
    from backend.team_contents import beside_the_data
    from backend.team_restore import SKIP

    total = 0
    for directory, folders, files in os.walk(root):
        if Path(directory) == root:
            folders[:] = [name for name in folders if name not in SKIP and not beside_the_data(name)]
        for name in files:
            try:
                total += os.lstat(os.path.join(directory, name)).st_size
            except FileNotFoundError:
                pass  # the server still runs
    return total


def room(root, needed):
    """(would a backup of this size leave what the server needs, free bytes, minimum)"""
    folder = root / "backups"
    # Measured where the backups lie, which can be a volume of their own. The server needs nothing free on that one.
    _, free, minimum = disk_space.capacity(folder if folder.exists() else root)
    if same_file_system(root) is False:
        minimum = 0
    return free - needed >= minimum, free, minimum


def prepare(root):
    """Before the service stops: a backup that certainly does not fit must not stop the line for nothing."""
    # The count saved on the screen wins over the environment. One that cannot be read stops the run: guessing
    # would delete backups.
    saved = server_settings.load(root, KEEP)
    keep = saved["value"] if saved else environment_keep(os.environ.get(KEEP_ENV))
    needed = expected_size(root) or data_size(root)
    fits, free, minimum = room(root, needed)
    if not fits and rotate(root, keep, None):
        # A number lowered to make room works now, not after a backup that never fits.
        fits, free, minimum = room(root, needed)
    if not fits:
        from backend.team_restore import human_size

        reserve = f"이며 서버가 {human_size(minimum)}를 항상 남겨 둡니다." if minimum else "입니다."
        raise ValueError(f"디스크 여유 공간이 부족하여 서비스를 멈추지 않고 백업을 취소했습니다. 필요한 공간 약 "
                         f"{human_size(needed)}, 여유 공간 {human_size(free)}{reserve}")
    return keep


def _upgrades(root, now):
    """(the backups made before upgrades, newest first, and the names that stay whatever their age), or None. A name
    stamped later than now dates from before the clock was set back: it counts as oldest, otherwise it would push out
    every backup made since. The last success stays, and the one a return still takes files from (upgrade_return.py);
    when either cannot be read, the answer is None and none is deleted."""
    from backend import upgrade_return
    from backend.team_restore import BACKUP_STATUS, read_backup_metadata

    try:
        held = {Path((record or {}).get("archive") or "").name
                for record in (read_backup_metadata(root, BACKUP_STATUS), upgrade_return.record(root))}
    except (OSError, ValueError, TypeError, AttributeError, RecursionError):
        return None
    limit = ((datetime.now(timezone.utc) if now is None else now) + timedelta(seconds=CLOCK_SLACK)).strftime("%Y%m%dT%H%M%S")
    names = [path.name for path in (root / "backups").iterdir()
             if UPGRADE_NAME.fullmatch(path.name) and not path.is_symlink() and path.is_file()]
    return sorted(names, key=lambda name: (name[:15] <= limit, name), reverse=True), held


def upgrades_to_remove(root, now=None):
    """The backups made before upgrades that the next successful scheduled backup deletes, newest first, when one of
    those that stay is whole. Only a backup that succeeded and opens counts among the ``UPGRADE_KEEP``
    (backup_rotation.beyond)."""
    from backend import backup_rotation

    found = _upgrades(root, now)
    if found is None:
        return []
    folder = root / "backups"
    return [path.name for path in backup_rotation.beyond(
        [folder / name for name in found[0]], UPGRADE_KEEP, backup_rotation.successes(root),
        backup_rotation.damaged(root, folder)) if path.name not in found[1]]


def unread_backups(root):
    """Is the newest backup on record, of the scheduled ones or of those made before upgrades, one that could not be
    read to its end? The rotation found that out (backup_rotation.proven) and deletes nothing it still needs."""
    from backend import backup_rotation

    folder = root / "backups"
    if not (folder / "scheduled" / backup_rotation.DAMAGED).exists():
        return False
    known = backup_rotation.successes(root)
    upgrades = _upgrades(root, None)
    for place, names in ((folder / "scheduled", backup_rotation.success_order(root, None)),
                         (folder, upgrades[0] if upgrades else [])):
        newest = next((name for name in names if name in known), None)
        if newest is not None and newest in backup_rotation.damaged(root, place):
            return True
    return False


def rotate(root, keep, made, now=None):
    """``made``: the backup just finished. None: before one."""
    from backend import backup_rotation

    scheduled = root / "backups" / "scheduled"
    expired = [scheduled / name for name in backup_rotation.rotate(root, keep, made)]
    names, held = _upgrades(root, now) or ([], set())
    for name in backup_rotation.proven(root, root / "backups", names, UPGRADE_KEEP, backup_rotation.successes(root), held):
        data_names.remove(root, Path("backups") / name)
        expired.append(root / "backups" / name)
    return expired


# ---------- what the last run said ----------

def failure(root):
    """(time, reason or None) of the last failed scheduled run. Releases before this one left an empty file."""
    marker = root / "backups" / FAILURE
    try:
        if marker.parent.is_symlink() or marker.is_symlink():
            return None, None
        at = marker.stat().st_mtime
        with data_names.opened(root, Path("backups") / FAILURE) as stream:
            reason = stream.read(2000).decode("utf-8", errors="ignore").strip()
        return at, reason[:500] or None
    except OSError:
        return None, None


def cut_short(root, schedule):
    """The time of a scheduled run that ended without a result, when nothing succeeded after it.

    The record is written before the first file is read, so a power failure leaves its start; a serving server means
    that no backup runs now. A run killed before that record left nothing here, but systemd knows that it failed."""
    from backend.team_restore import backup_history

    history = backup_history(root)
    for row in history:
        if row.get("result") == "succeeded":
            break
        if row.get("result") == "unconfirmed" and row.get("kind") == "scheduled":
            return row.get("startedAt")
    ended = schedule.failed_at if schedule.ours else None
    if ended is None:
        return None
    # A reason is written moments before systemd notes the end. A success counts only when it came after.
    told = [(failure(root)[0] or 0) + 60]
    for row in history:
        try:
            told.append(datetime.fromisoformat(row["finishedAt"]).timestamp() + 60 * (row["result"] == "failed"))
        except (KeyError, TypeError, ValueError):
            pass
    return None if max(told) >= ended.timestamp() else ended.isoformat()


def request(root, by):
    from backend.team_restore import _backup_folder

    data_names.write_json(root, Path(_backup_folder(root).name) / REQUEST,
                          dict(at=datetime.now(timezone.utc).isoformat(), by=by))


def withdraw_request(root):
    try:
        data_names.remove(root, Path("backups") / REQUEST)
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
        root, keep, made = arguments
        rotate(Path(root).resolve(), int(keep), made)
    else:
        raise ValueError(f"알 수 없는 작업: {action}")


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except (ValueError, OSError) as exc:
        print(exc, file=sys.stderr)
        sys.exit(2)
