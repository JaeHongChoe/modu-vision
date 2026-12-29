"""Which scheduled backups stay: the newest successes by the order in which they succeeded, not by their names.

A name carries the clock of its day. After the clock was corrected, an older backup can have the later name. The order
is the one the backups themselves recorded (backups/history.json), kept on in backups/scheduled/order.json because the
history holds only the last 50 attempts. An archive without a record counts as older than every recorded one.

Only a backup that is on record as a success, has the recorded size and opens counts among those that are kept
(``beyond``). One that was damaged later neither pushes out an older backup that can still be read, nor is it deleted
before enough good ones are newer than it. A file without a record of a success is never deleted here: the storage page
names it, and a person removes it.

Before anything is deleted, one of the archives that stay is read to its end (``proven``). One that turns out damaged, and
every recorded one that does not open or has another size, is put on record in backups/scheduled/damaged.json, no longer
counts, and the storage page names it. When none that stays is whole, nothing is deleted.

backend/backup_schedule.py calls it after a backup succeeded, and before one that would not fit otherwise. The last
success is never deleted.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import gzip
import hashlib
import json
import re
import tarfile
import zlib

from backend.team_restore import BACKUP_STATUS, backup_history, read_backup_metadata, write_json

NAME = re.compile(r"\d{8}T\d{15}Z\.tar\.gz")
ORDER = "order.json"
SUCCESSES = "successes.json"
DAMAGED = "damaged.json"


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
    for row in _records(root):
        known[row["archive"]] = row.get("sizeBytes")
    return {name: size if type(size) is int else None for name, size in known.items()}


def _records(root):
    """What the backups themselves wrote about their successes, the oldest first."""
    try:
        last = read_backup_metadata(root, BACKUP_STATUS)
    except (OSError, ValueError, RecursionError):
        last = None
    rows = [row for row in reversed(backup_history(root)) if row.get("result") == "succeeded"]
    return [row for row in (*rows, last) if isinstance(row, dict) and isinstance(row.get("archive"), str)]


def _stamp(path):
    info = path.stat()
    return [info.st_size, info.st_mtime_ns]


def _damaged(root):
    try:
        value = json.loads((Path(root) / "backups" / "scheduled" / DAMAGED).read_bytes())
    except (OSError, ValueError, RecursionError):
        return {}
    return value if isinstance(value, dict) else {}


def damaged(root, folder):
    """The names in ``folder`` that could not be read to their end. A file that was exchanged since is not among them."""
    found = set()
    for name, stamp in _damaged(root).items():
        try:
            if Path(name).name == name and _stamp(folder / name) == stamp:
                found.add(name)
        except OSError:
            pass  # a person removed it
    return found


def opens(path, size):
    """Can a restore begin with this file? ``whole`` reads all of it."""
    try:
        if size is not None and path.stat().st_size != size:
            return False
        with tarfile.open(path, "r|*") as archive:
            return archive.next() is not None
    except (OSError, EOFError, zlib.error, tarfile.TarError):
        return False


def whole(path, sha256):
    """Read to its end: is it the archive whose value is on record, or, without one, do its own checksums hold?"""
    try:
        if sha256:
            with path.open("rb") as stream:
                return hashlib.file_digest(stream, "sha256").hexdigest() == sha256
        with gzip.open(path) as stream:
            while stream.read(1024 * 1024):
                pass
        return True
    except (OSError, EOFError, zlib.error):
        return False


def beyond(paths, keep, known, bad=()):
    """``paths``, the newest first: the recorded successes that come after ``keep`` good backups."""
    good, expired = 0, []
    for path in paths:
        if path.name not in known:
            continue
        if good >= keep:
            expired.append(path)
        elif path.name not in bad and opens(path, known[path.name]):
            good += 1
    return expired


def proven(root, folder, names, keep, known, held):
    """The names of ``names``, the newest first, that may go now: at least one that stays has just been read to its end
    and is whole."""
    paths = [folder / name for name in names]
    _name_damaged(root, folder, names, [path for path in paths if path.name in known and not opens(path, known[path.name])])
    values = {row["archive"]: row.get("archiveSha256") for row in _records(root)}
    while True:
        bad = damaged(root, folder)
        expired = [path.name for path in beyond(paths, keep, known, bad) if path.name not in held]
        if not expired:
            return []
        stays = next((path for path in paths if path.name in known and path.name not in expired and path.name not in bad
                      and opens(path, known[path.name])), None)
        if stays is None:
            return []
        if whole(stays, values.get(stays.name)):
            return expired
        _name_damaged(root, folder, names, [stays])


def _name_damaged(root, folder, names, paths):
    """On record: these files of ``folder`` (``names``) are damaged as they are now."""
    before, found = damaged(root, folder), {}
    for path in paths:
        try:
            found[path.name] = _stamp(path)
        except OSError:
            pass   # a person removed it
    if set(found) - before:
        write_json(Path(root) / "backups" / "scheduled" / DAMAGED,
                   {**{name: stamp for name, stamp in _damaged(root).items() if name in before or name not in names}, **found},
                   durable=True)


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
    expired = proven(root, folder, order, keep, known, held)
    if order or (folder / ORDER).exists():
        write_json(folder / ORDER, [name for name in order if name not in expired], durable=True)
        there = {name: size for name, size in known.items() if name in order or (root / "backups" / name).is_file()}
        write_json(folder / SUCCESSES, there, durable=True)
    for name in expired:
        (folder / name).unlink(missing_ok=True)
    return expired
