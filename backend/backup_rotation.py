"""Which scheduled backups stay: the newest successes by the order in which they succeeded, not by their names.

A name carries the clock of its day. After the clock was corrected, an older backup can have the later name. The order
is the one the backups themselves recorded (backups/history.json), kept on in backups/scheduled/order.json because the
history holds only the last 50 attempts. An archive without a record counts as older than every recorded one.

    python -m backend.backup_rotation DATA KEEP ARCHIVE    after ARCHIVE succeeded; it is never deleted
"""
from pathlib import Path
import json
import re
import sys

from backend.team_restore import BACKUP_STATUS, backup_history, read_backup_metadata, write_json

NAME = re.compile(r"\d{8}T\d{15}Z\.tar\.gz")
ORDER = "order.json"


def _recorded(folder):
    try:
        value = json.loads((folder / ORDER).read_bytes())
    except (OSError, ValueError, RecursionError):
        return []
    return [name for name in value if isinstance(name, str)] if isinstance(value, list) else []


def success_order(root, made):
    """The scheduled archives present in the folder, the last success first."""
    folder = Path(root) / "backups" / "scheduled"
    present = {path.name for path in folder.iterdir()
               if NAME.fullmatch(path.name) and not path.is_symlink() and path.is_file()}
    before = _recorded(folder)
    since = [row.get("archive") for row in backup_history(Path(root))
             if row.get("result") == "succeeded" and row.get("kind") == "scheduled"]
    # Of the unrecorded ones, a name later than the backup just made dates from before the clock was corrected.
    unknown = sorted(present, key=lambda name: (name <= made, name), reverse=True)
    order = [made, *(name for name in since if name not in before), *before, *unknown]
    return [name for name in dict.fromkeys(order) if name in present]


def rotate(root, keep, made):
    """Delete the scheduled archives beyond ``keep``. Returns the deleted names."""
    root = Path(root)
    folder = root / "backups" / "scheduled"
    if keep < 1 or not NAME.fullmatch(made) or not (folder / made).is_file():
        raise ValueError("방금 만든 예약 백업을 확인할 수 없어 이전 백업을 지우지 않았습니다.")
    order = success_order(root, made)
    last = read_backup_metadata(root, BACKUP_STATUS)
    held = {made, last.get("archive") if isinstance(last, dict) else None}
    expired = [name for name in order[keep:] if name not in held]
    write_json(folder / ORDER, [name for name in order if name not in expired], durable=True)
    for name in expired:
        (folder / name).unlink()
    return expired


if __name__ == "__main__":
    try:
        rotate(sys.argv[1], int(sys.argv[2]), sys.argv[3])
    except (OSError, ValueError) as exc:
        print(exc, file=sys.stderr)
        sys.exit(1)
