"""Persistent directory scanner for live inspections on local disks and NAS mounts."""
from fnmatch import fnmatchcase
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import stat
import time
from typing import Literal

from PIL import Image
from pydantic import BaseModel, Field

from .errors import ApiV2Error
from .watch_intake import FileChanged, UndecodablePhoto, signature, snapshot


class Watch(BaseModel):
    folder: str
    publication: Literal["settled", "rename", "marker"] = "settled"
    quietSeconds: float = Field(default=5, ge=0.1, le=3600)
    maxAttempts: int = Field(default=3, ge=1, le=100)
    temporaryPattern: str = "*.tmp*"
    copyTo: str | None = None
    expectedIntervalSeconds: int | None = Field(default=None, ge=1, le=86400)


class DuplicateFrames(BaseModel):
    skipped: int
    consecutive: int
    lastAlertAt: str | None
    recentNames: list[str]


def _ensure_frames(db):
    """Keep the streak across restarts. Old watches have no recoverable skip history."""
    if db.execute("select 1 from sqlite_master where name='watch_frames'").fetchone():
        return
    db.execute("begin immediate")
    db.execute("""create table if not exists watch_frames(
               id integer primary key check(id=1), digest text, consecutive integer, last_alert text)""")
    db.execute("""create table if not exists watch_skips(
               id integer primary key, name text not null, original_pid integer not null, at text not null)""")
    db.execute("""insert or ignore into watch_frames select 1, digest, digest is not null, null
                  from (select (select digest from snapshots order by pid desc limit 1) as digest)""")
    db.commit()


def duplicate_frames(db):
    if not db.execute("select 1 from sqlite_master where name='watch_frames'").fetchone():
        return None
    length, alert = db.execute("select consecutive, last_alert from watch_frames").fetchone()
    skipped = db.execute("select coalesce(max(id),0) from watch_skips").fetchone()[0]
    recent = db.execute("select name from watch_skips order by id desc limit 5").fetchall()
    return dict(skipped=skipped, consecutive=length, lastAlertAt=alert, recentNames=[row[0] for row in recent])


def _frame(db, name, digest, now, record_skip):
    """Admit unique bytes only. Journal the skip and alert in the same transaction as the receipt."""
    original = digest and db.execute(
        "select pid from snapshots where digest=? order by pid limit 1", (digest,)).fetchone()
    previous, length = db.execute("select digest, consecutive from watch_frames").fetchone()
    length = length + 1 if digest and previous == digest else int(bool(digest))
    at = datetime.fromtimestamp(now, timezone.utc).isoformat()
    db.execute("""update watch_frames set digest=?, consecutive=?, last_alert=coalesce(?, last_alert)""",
               (digest, length, at if length == 3 else None))
    if not original:
        return False
    number = db.execute("insert into watch_skips(name,original_pid,at) values(?,?,?)",
                        (name, original[0], at)).lastrowid
    if record_skip is not None:
        record_skip(number, name, digest, at, length == 3)
    return True


def initialize(db):
    db.executescript("""
        CREATE TABLE watch_state(paused integer not null);
        INSERT INTO watch_state VALUES(0);
        CREATE TABLE arrivals(name text primary key, signature text, due real, attempts integer, done integer, previous_digest text);
        CREATE TABLE snapshots(pid integer primary key, digest text, copied integer default 0, receivedAt real);
        CREATE TABLE input_activity(last_photo real, resumed real);
        INSERT INTO input_activity VALUES(null,null);
        CREATE INDEX by_digest ON snapshots(digest);
    """)


def ensure_activity(db):
    query = "select 1 from sqlite_master where name='input_activity'"
    if db.execute(query).fetchone():
        return
    db.execute("begin immediate")
    if not db.execute(query).fetchone():
        db.execute("create table input_activity(last_photo real, resumed real)")
        db.execute("insert into input_activity values(null,null)")
        db.execute("alter table snapshots add column receivedAt real")
    db.commit()


def ensure_seen(db):
    """What the drift holds were at the last complete look at the folder (``name`` ""), and for every file found and
    not yet taken in, at the look before the one that found it."""
    if "driftSeen" not in {column[1] for column in db.execute("pragma table_info(snapshots)")}:
        db.execute("alter table snapshots add column driftSeen text")
    db.execute("create table if not exists arrival_seen(name text primary key, body text)")
    db.commit()


def _arrival_seen(db, name):
    row = db.execute("select body from arrival_seen where name=?", (name,)).fetchone()
    return json.loads(row[0]) if row else None


def marked(fd, name, info):
    for marker in (name + ".ready", ".batch.ready"):
        try:
            mark = os.stat(marker, dir_fd=fd, follow_symlinks=False)
        except FileNotFoundError:
            continue
        if stat.S_ISREG(mark.st_mode) and mark.st_mtime_ns >= info.st_mtime_ns:
            return True
    return False


def waiting_for_marker(db):
    """A pre-publication count only. An old watch or an incomplete scan has no reliable count."""
    if db.execute("select 1 from sqlite_master where name='watch_marker_count'").fetchone():
        row = db.execute("select waiting from watch_marker_count where id=1").fetchone()
        if row:
            return row[0]
    return None


def _record_waiting(db, count):
    # The worker scans even when idle. Write only when the one aggregate changes.
    if waiting_for_marker(db) == count:
        return
    db.execute("create table if not exists watch_marker_count(id integer primary key, waiting integer)")
    db.execute("insert or replace into watch_marker_count values(1,?)", (count,))
    db.commit()


def scan(root, db, folder, options, suffixes, byte_limit, *, dir_fd=None, may_admit=None, record_skip=None,
         arrival=None, first=None, taken_in_hold=None):
    """``arrival``: what the drift holds are, read before this call (drift_watch.arrival). A file found now can have
    come at any moment since the last complete look, so its own arrival is what that look read (``first``, the start
    of the watch, before any look). ``taken_in_hold(modified)`` marks a photo of a hold delivered after it."""
    ensure_activity(db)
    ensure_seen(db)
    last = _arrival_seen(db, "")
    before = last or first
    _ensure_frames(db)
    now = time.time()
    missing = {r["name"] for r in db.execute("select name from arrivals where done=0")}
    uses_markers = options["publication"] == "marker"
    waiting = 0
    incomplete = False

    def scan_error(_):
        nonlocal incomplete
        incomplete = True

    for directory, _, names, fd in os.fwalk(folder, follow_symlinks=False, onerror=scan_error, dir_fd=dir_fd):
        for name in sorted(names):
            if Path(name).suffix.lower() not in suffixes or fnmatchcase(name, options["temporaryPattern"]):
                continue
            try:
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            except FileNotFoundError:
                continue
            if not stat.S_ISREG(info.st_mode):
                continue
            relative = str((Path(directory) / name).relative_to(folder))
            sig = signature(info)
            encoded = json.dumps(sig)
            row = db.execute("select * from arrivals where name=?", (relative,)).fetchone()
            if uses_markers and not marked(fd, name, info):
                # Removing a marker after intake does not make the original a new file.
                # Never snapshot, start a quiet timer or refresh input activity here.
                if not (row and row["done"] and row["signature"] == encoded):
                    waiting += 1
                continue
            missing.discard(relative)
            if not row or row["signature"] != encoded:
                db.execute("insert or replace into arrivals(name,signature,due,attempts,done,previous_digest) "
                           "values(?,?,?,0,0,?)",
                           (relative, encoded, now + options["quietSeconds"], row["previous_digest"] if row else None))
                if not row or row["done"]:  # a file still being written came when it was first found
                    db.execute("insert or replace into arrival_seen(name,body) values(?,?)",
                               (relative, json.dumps(before)))
                db.commit()
                continue
            if row["done"] or now < row["due"]:
                continue
            failure = None
            data = None
            digest = None
            try:
                arrived = snapshot(fd, name, sig, byte_limit)
                data, digest = arrived.data, arrived.digest
            except ApiV2Error:
                # A derived file stays in the source folder and never becomes an inspection snapshot.
                db.execute("update arrivals set done=1 where name=?", (relative,))
                db.commit()
                continue
            except (FileNotFoundError, FileChanged):
                continue
            except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
                if row["attempts"] + 1 < options["maxAttempts"]:
                    db.execute("update arrivals set attempts=attempts+1,due=? where name=?",
                               (now + options["quietSeconds"], relative))
                    db.commit()
                    continue
                if isinstance(exc, UndecodablePhoto):
                    data, digest = exc.photo.data, exc.photo.digest
                    reason = exc.reason
                else:
                    reason = "too_large" if str(exc) == "too_large" else "unreadable"
                failure = json.dumps(dict(verdict="REVIEW", processingError=reason, reason=reason))
            if may_admit is not None and not may_admit():
                if uses_markers:
                    _record_waiting(db, None)
                return
            if not _frame(db, relative, digest, now, record_skip):
                pid = db.execute("insert into photos(name,result) values(?,?)",
                                 (relative, failure)).lastrowid
                if data is not None:
                    (root / str(pid)).write_bytes(data)
                # A retry replaces the due time. Unknown arrival falls back to the watch start.
                received_at = row["due"] - options["quietSeconds"] if row["attempts"] == 0 else None
                came = _arrival_seen(db, relative)
                if taken_in_hold is not None and taken_in_hold(info.st_mtime):
                    came = None
                db.execute("insert into snapshots(pid,digest,receivedAt,driftSeen) values(?,?,?,?)",
                           (pid, digest, received_at, json.dumps(came)))
            if data is not None:
                db.execute("update input_activity set last_photo=?", (now,))
            db.execute("update arrivals set done=1,previous_digest=? where name=?", (digest,relative))
            db.execute("delete from arrival_seen where name=?", (relative,))
            db.commit()
    if not incomplete and missing:
        db.executemany("update arrivals set done=1,signature='' where name=? and done=0",
                       ((name,) for name in missing))
        db.executemany("delete from arrival_seen where name=?", ((name,) for name in missing))
        db.commit()
    if not incomplete and arrival and last != arrival:
        db.execute("insert or replace into arrival_seen(name,body) values('',?)", (json.dumps(arrival),))
        db.commit()
    if uses_markers:
        _record_waiting(db, None if incomplete else waiting)
    if incomplete:
        # A skipped subtree is an input outage even when new files at the root keep arriving.
        # Keep the outstanding arrivals and snapshots. Resume the same watch after repair.
        raise ApiV2Error(409, "watch_incomplete",
                         "하위 폴더까지 모두 읽지 못했습니다. 폴더의 읽기 권한과 연결 상태를 확인하십시오.")
