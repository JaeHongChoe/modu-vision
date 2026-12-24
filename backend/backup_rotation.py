"""Which scheduled backups stay: the newest successes by the order in which they succeeded, not by their names.

A name carries the clock of its day. After the clock was corrected, an older backup can have the later name. The order
is the one the backups themselves recorded (backups/history.json), kept on in backups/scheduled/order.json because the
history holds only the last 50 attempts. An archive without a record counts as older than every recorded one.

Only a backup that is on record as a success, has the recorded size and opens counts among those that are kept
(``beyond``). A file that a power failure or a full disk left, or that was damaged later, neither pushes out an older
backup that can still be read, nor is it deleted before enough good ones are newer than it.

backend/backup_schedule.py calls it after a backup succeeded, and before one that would not fit otherwise. The last
success is never deleted.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import re
import tarfile
import zlib

from backend.team_restore import BACKUP_STATUS, backup_history, read_backup_metadata, write_json

NAME = re.compile(r"\d{8}T\d{15}Z\.tar\.gz")
ORDER = "order.json"
SUCCESSES = "successes.json"


def _recorded(folder):
    try:
        value = json.loads((folder / ORDER).read_bytes())
    except (OSError, ValueError, RecursionError):
        return []
    return [name for name in value if isinstance(name, str)] if isinstance(value, list) else []


def successes(root):
    """{archive name: its size when it was made, or None} of the backups on record as a success, of every kind. Kept on
    in backups/scheduled/successes.json, because the history holds only the last 50 attempts."""
    root = Path(root)
    try:
        value = json.loads((root / "backups" / "scheduled" / SUCCESSES).read_bytes())
    except (OSError, ValueError, RecursionError):
        value = None
    known = dict(value) if isinstance(value, dict) else {}
    try:
        last = read_backup_metadata(root, BACKUP_STATUS)
    except (OSError, ValueError, RecursionError):
        last = None
    rows = [row for row in reversed(backup_history(root)) if row.get("result") == "succeeded"]
    for row in (*rows, last):
        if isinstance(row, dict) and isinstance(row.get("archive"), str):
            known[row["archive"]] = row.get("sizeBytes")
    return {name: size if type(size) is int else None for name, size in known.items()}


def opens(path, size):
    """Can a restore begin with this file? The whole of it is read by the restore drill, not here."""
    try:
        if size is not None and path.stat().st_size != size:
            return False
        with tarfile.open(path, "r|*") as archive:
            return archive.next() is not None
    except (OSError, EOFError, zlib.error, tarfile.TarError):
        return False


def beyond(paths, keep, known):
    """``paths``, the newest first: those that come after ``keep`` good backups."""
    good, expired = 0, []
    for path in paths:
        if good >= keep:
            expired.append(path)
        elif path.name in known and opens(path, known[path.name]):
            good += 1
    return expired


def success_order(root, made):
    """The scheduled archives present in the folder, the last success first. ``made``: the one just finished, or None."""
    folder = Path(root) / "backups" / "scheduled"
    present = {path.name for path in folder.iterdir()
               if NAME.fullmatch(path.name) and not path.is_symlink() and path.is_file()}
    before = _recorded(folder)
    since = [row.get("archive") for row in backup_history(Path(root))
             if row.get("result") == "succeeded" and row.get("kind") == "scheduled"]
    # Of the unrecorded ones, a name later than the backup just made dates from before the clock was corrected.
    limit = made or (datetime.now(timezone.utc) + timedelta(minutes=5)).strftime("%Y%m%dT%H%M%S")
    unknown = sorted(present, key=lambda name: (name <= limit, name), reverse=True)
    order = [made, *(name for name in since if name not in before), *before, *unknown]
    return [name for name in dict.fromkeys(order) if name in present]


def rotate(root, keep, made):
    """Delete the scheduled archives beyond ``keep``. Returns the deleted names."""
    root = Path(root)
    folder = root / "backups" / "scheduled"
    if keep < 1 or made is not None and not (NAME.fullmatch(made) and (folder / made).is_file()):
        raise ValueError("방금 만든 예약 백업을 확인할 수 없어 이전 백업을 지우지 않았습니다.")
    order = success_order(root, made)
    last = read_backup_metadata(root, BACKUP_STATUS)
    held = {made, last.get("archive") if isinstance(last, dict) else None}
    known = successes(root)
    if made is not None:
        known.setdefault(made, None)
    expired = [path.name for path in beyond([folder / name for name in order], keep, known) if path.name not in held]
    if order or (folder / ORDER).exists():
        write_json(folder / ORDER, [name for name in order if name not in expired], durable=True)
        there = {name: size for name, size in known.items() if name in order or (root / "backups" / name).is_file()}
        write_json(folder / SUCCESSES, there, durable=True)
    for name in expired:
        (folder / name).unlink(missing_ok=True)
    return expired
