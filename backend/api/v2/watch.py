"""Persistent directory scanner for live inspections on local disks and NAS mounts."""
from fnmatch import fnmatchcase
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import stat
import time
from typing import Literal

from PIL import Image
from pydantic import BaseModel, Field

from .errors import ApiV2Error
from .watch_intake import FileChanged, UndecodablePhoto, digest_now, secure, signature, snapshot


log = logging.getLogger(__name__)


class Watch(BaseModel):
    folder: str
    publication: Literal["settled", "rename", "marker"] = "settled"
    quietSeconds: float = Field(default=5, ge=0.1, le=3600)
    maxAttempts: int = Field(default=3, ge=1, le=100)
    temporaryPattern: str = "*.tmp*"
    copyTo: str | None = None
    expectedIntervalSeconds: int | None = Field(default=None, ge=1, le=86400)


class ReplacedPhoto(BaseModel):
    name: str
    receivedAt: str | None
    """When a scan first saw the photo."""
    replacedAt: str
    removed: bool = False
    """The file left the folder. Otherwise another photo took its name."""
    cause: Literal["too_large", "no_space", "read_failed", "rewritten"] | None = None
    """Why the product had no copy of its own (watch_intake.secure). None: noted by an earlier version."""


class ReplacedPhotos(BaseModel):
    """Published photos whose bytes were gone before they could be inspected. Each is also counted as a re-check in the
    totals. A photo replaced between two folder scans is not seen, so this is a lower bound."""
    count: int
    recent: list[ReplacedPhoto]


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


# The reasons of a published photo whose bytes were gone before it could be read. Both are processing errors, so no path
# can turn such a record into a pass.
REPLACED = "replaced_before_inspection"
REMOVED = "removed_before_inspection"
# The inspection was stopped before it judged a photo it had received: with the copy a person can judge the photo.
STOPPED = "stopped_before_inspection"
STOPPED_WITHOUT_COPY = "stopped_without_copy"
WITHOUT_PHOTO = (REPLACED, REMOVED, STOPPED_WITHOUT_COPY)
# Where publication is atomic, every publication is secured here when it is first seen (watch_intake.secure) and read
# from here. The folder belongs to one run and is deleted with it.
SPOOL = ".spool"


_COPY = {"seen": "real", "spool": "text", "digest": "text", "linked": "integer", "cause": "text"}
PUBLICATION_TABLES = {
    "watch_replaced": """create table watch_replaced(pid integer primary key, name text not null, received real,
                         replaced real not null, cause text)""",
    "watch_superseded": """create table watch_superseded(id integer primary key, name text not null, signature text,
                           seen real, spool text, digest text, linked integer, cause text, reason text not null,
                           at real not null)""",
}
PUBLICATION_COLUMNS = {"arrivals": {**_COPY, "mark": "text", "returned": "integer"},
                       "watch_superseded": _COPY, "watch_replaced": {"cause": "text"}, "watch_skips": {"seen": "real"}}


def _ensure_publications(db):
    """``arrivals.done``: 0 waits, 1 is finished, 2 waits for a marker that was taken back. ``seen``: when the
    publication was first noted. ``spool``, ``digest``, ``linked``, ``cause``: its secured
    copy, or why there is none. ``mark``: the completion mark under which the bytes were last compared (``marked``),
    null while there is none. ``returned``: the photo was admitted before, its mark came back and its bytes could not be
    read then. ``watch_superseded``: publications another one replaced, until they are recorded.
    ``watch_skips.seen``: the same first sighting, for a publication that was skipped as a repeat.

    Each table, column and index is looked at by itself: another change may have added some of them already."""
    if not _missing_publications(db):
        return
    db.execute("begin immediate")
    for statement in _missing_publications(db):  # looked at again: another connection may have been first
        db.execute(statement)
    db.commit()


def _missing_publications(db):
    names = {row[0] for row in db.execute("select name from sqlite_master")}
    missing = [statement for name, statement in PUBLICATION_TABLES.items() if name not in names]
    for table, wanted in PUBLICATION_COLUMNS.items():
        present = {row[1] for row in db.execute(f"pragma table_info({table})")}
        if present:
            missing += [f"alter table {table} add column {name} {kind}" for name, kind in wanted.items()
                        if name not in present]
    if "withdrawn_arrivals" not in names:
        missing.append("create index withdrawn_arrivals on arrivals(name) where done=2")
    return missing


def replaced_photos(db):
    if not db.execute("select 1 from sqlite_master where name='watch_replaced'").fetchone():
        return None
    def at(value):
        return None if value is None else datetime.fromtimestamp(value, timezone.utc).isoformat()
    recent = db.execute("""select r.name, received, replaced, cause, json_extract(result,'$.reason') from watch_replaced r
                           join photos on photos.id=pid order by pid desc limit 5""").fetchall()
    return dict(count=db.execute("select count(*) from watch_replaced").fetchone()[0],
                recent=[dict(name=row[0], receivedAt=at(row[1]), replacedAt=at(row[2]), cause=row[3],
                             removed=row[4] == REMOVED) for row in recent])


def superseded(db):
    """Secured publications whose name another photo has taken and that still wait to be admitted."""
    if not db.execute("select 1 from sqlite_master where name='watch_superseded'").fetchone():
        return 0
    return db.execute("select count(*) from watch_superseded").fetchone()[0]


def _same_photo(a, b):
    """Device, inode, size and modification time. Reading attributes or a hard link moves only the change time."""
    return tuple(a[:4]) == tuple(b[:4])


def _republished(row, sig, publication):
    """Is this file another photo than the publication that ``row`` still waits to read?"""
    if publication == "settled" or not row or row["done"] == 1:
        return False
    earlier = json.loads(row["signature"])
    if _same_photo(earlier, sig):
        return False
    # A marker says the photo was complete. Whatever is written after it is another photo. A rename brings another
    # file; the same file that only grew is one a camera still writes under its final name.
    return publication == "marker" or tuple(earlier[:2]) != tuple(sig[:2]) or sig[2] <= earlier[2]


def _waiting_since(row, quiet):
    """A row noted by an earlier version has no first sighting: its due time was moved by one quiet time per attempt."""
    return row["seen"] if row["seen"] is not None else row["due"] - quiet * (row["attempts"] + 1)


def _supersede(db, name, row, reason, now, quiet):
    """The photo of ``row`` is no longer in the folder. It keeps its own place in the queue, with or without a copy."""
    db.execute("""insert into watch_superseded(name,signature,seen,spool,digest,linked,cause,reason,at)
                  values(?,?,?,?,?,?,?,?,?)""", (name, row["signature"], _waiting_since(row, quiet), row["spool"],
                                                 row["digest"], row["linked"], row["cause"], reason, now))
    db.execute("update arrivals set done=1,signature='',spool=null where name=?", (name,))


def _read_secured(root, row, byte_limit):
    """The secured photo. Raises FileChanged when these are not the bytes that were published."""
    fd = os.open(root / SPOOL, os.O_RDONLY | os.O_DIRECTORY)
    try:
        info = os.stat(row["spool"], dir_fd=fd, follow_symlinks=False)
        if row["linked"] and not _same_photo(signature(info), json.loads(row["signature"])):
            raise FileChanged  # a link shares its bytes with the folder, and they were written again
        try:
            photo = snapshot(fd, row["spool"], signature(info), byte_limit)
        except UndecodablePhoto as exc:
            if row["digest"] and exc.photo.digest != row["digest"]:
                raise FileChanged from exc
            raise
        if row["digest"] and photo.digest != row["digest"]:
            raise FileChanged
        return photo
    finally:
        os.close(fd)


def _discard(root, spool):
    if spool:
        (root / SPOOL / spool).unlink(missing_ok=True)


def clean_spool(root, db=None):
    """Remove what no waiting publication names: all of it at the end of a run."""
    kept = set()
    if db is not None and db.execute("select 1 from sqlite_master where name='watch_superseded'").fetchone():
        kept = {row[0] for row in db.execute("""select spool from arrivals where done!=1 and spool is not null
                                               union all select spool from watch_superseded where spool is not null""")}
    folder = root / SPOOL
    if folder.is_symlink() or not folder.is_dir():
        return
    for path in folder.iterdir():
        if path.name not in kept:
            path.unlink(missing_ok=True)
    if db is None:
        folder.rmdir()


def _admit_superseded(root, db, now, byte_limit, may_admit, record_skip, *, without_copy=False):
    """Inspect every secured publication that another one replaced, oldest first; record the others as not inspected.

    ``without_copy``: record a photo also when its copy cannot be written, instead of raising."""
    for row in db.execute("select * from watch_superseded order by id").fetchall():
        if may_admit is not None and not may_admit():
            return
        photo = failure = None
        cause, reason = row["cause"], row["reason"]
        if row["spool"]:
            try:
                photo = _read_secured(root, row, byte_limit)
            except UndecodablePhoto as exc:
                photo, failure = exc.photo, exc.reason
            except ApiV2Error:
                db.execute("delete from watch_superseded where id=?", (row["id"],))
                db.commit()
                _discard(root, row["spool"])
                continue  # a derived file is never an inspection input
            except FileChanged:
                cause = "rewritten"
            except (OSError, ValueError):
                cause = "read_failed"
        if photo is not None:
            try:
                _admit(root, db, row["name"], photo.data, photo.digest, failure, row["seen"], now, record_skip)
            except OSError:
                db.rollback()
                if not without_copy:
                    raise
                log.exception("The copy of a photo that was waiting at the stop could not be written")
                photo, reason = None, STOPPED_WITHOUT_COPY
        if photo is None:
            result = dict(verdict="REVIEW", processingError=reason, reason=reason, receivedAt=row["seen"])
            if reason != STOPPED_WITHOUT_COPY:
                result["replacedAt"] = row["at"]
            pid = db.execute("insert into photos(name,result) values(?,?)", (row["name"], json.dumps(result))).lastrowid
            db.execute("insert into snapshots(pid,digest,receivedAt) values(?,null,?)", (pid, row["seen"]))
            if reason != STOPPED_WITHOUT_COPY:
                db.execute("insert into watch_replaced(pid,name,received,replaced,cause) values(?,?,?,?,?)",
                           (pid, row["name"], row["seen"], row["at"], cause))
        db.execute("delete from watch_superseded where id=?", (row["id"],))
        db.commit()
        _discard(root, row["spool"])


def admit_stopped(root, db, options, byte_limit, record_skip, *, without_copy=False):
    """The inspection ends here: every publication that still waits becomes a photo of it, with its copy or without.
    ``without_copy``: a photo whose copy cannot be written is recorded without one, so that no count misses it.

    A folder without a completion method ("settled") has no publication before its quiet time is over. Such a file stays
    in the folder and belongs to no inspection yet."""
    ensure_activity(db)
    _ensure_frames(db)
    _ensure_publications(db)
    now = time.time()
    if options["publication"] != "settled":
        for row in db.execute("select * from arrivals where done!=1 order by coalesce(seen,due),name").fetchall():
            _supersede(db, row["name"], row, STOPPED_WITHOUT_COPY, now, options["quietSeconds"])
        db.commit()
    _admit_superseded(root, db, now, byte_limit, None, record_skip, without_copy=without_copy)


def _admit(root, db, name, data, digest, failure, seen, now, record_skip):
    """One received photo, waiting for its inspection. The caller commits it together with its arrival."""
    if not _frame(db, name, digest, seen, now, record_skip):
        result = failure and json.dumps(dict(verdict="REVIEW", processingError=failure, reason=failure))
        pid = db.execute("insert into photos(name,result) values(?,?)", (name, result)).lastrowid
        if data is not None:
            try:
                (root / str(pid)).write_bytes(data)
            except OSError:
                (root / str(pid)).unlink(missing_ok=True)  # not a part of it: another photo may get this number
                raise
        db.execute("insert into snapshots(pid,digest,receivedAt) values(?,?,?)", (pid, digest, seen))
    if data is not None:
        db.execute("update input_activity set last_photo=?", (now,))


def _frame(db, name, digest, seen, now, record_skip):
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
    number = db.execute("insert into watch_skips(name,original_pid,at,seen) values(?,?,?,?)",
                        (name, original[0], at, seen)).lastrowid
    if record_skip is not None:
        record_skip(number, name, digest, at, length == 3, seen)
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


BATCH_MARK = ".batch.ready"


def marked(fd, name, info):
    """Which mark says that this photo is complete, or None. A mark that was made again is another one."""
    for marker in (name + ".ready", BATCH_MARK):
        try:
            mark = os.stat(marker, dir_fd=fd, follow_symlinks=False)
        except FileNotFoundError:
            continue
        if stat.S_ISREG(mark.st_mode) and mark.st_mtime_ns >= info.st_mtime_ns:
            return json.dumps([marker, *signature(mark)])
    return None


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


def scan(root, db, folder, options, suffixes, byte_limit, *, dir_fd=None, may_admit=None, record_skip=None):
    ensure_activity(db)
    _ensure_frames(db)
    _ensure_publications(db)
    now = time.time()
    quiet = options["quietSeconds"]
    missing = {r["name"] for r in db.execute("""select name from arrivals where done=0
                                                union all select name from arrivals where done=2""")}
    publication = options["publication"]
    uses_markers = publication == "marker"
    atomic = publication != "settled"
    waiting = 0
    inspected = []  # (signature, mark) of photos inspected before, written together: one mark may cover thousands
    incomplete = held = False

    def scan_error(_):
        nonlocal incomplete
        incomplete = True

    def receive(relative, row, read):
        """Read a photo that is due and admit it. A failed read is tried again after another quiet time."""
        nonlocal held
        if held:
            return

        def unchanged(photo):
            """The mark came back over the photo that was admitted before: it is no other one."""
            if not row["returned"] or photo.digest != row["previous_digest"]:
                return False
            db.execute("update arrivals set done=1,returned=null,spool=null where name=?", (relative,))
            db.commit()
            _discard(root, row["spool"])
            return True

        failure = data = digest = None
        try:
            arrived = read()
            if unchanged(arrived):
                return
            data, digest = arrived.data, arrived.digest
        except ApiV2Error:
            # A derived file stays in the source folder and never becomes an inspection snapshot.
            db.execute("update arrivals set done=1,spool=null where name=?", (relative,))
            db.commit()
            _discard(root, row["spool"])
            return
        except (FileNotFoundError, FileChanged):
            if row["spool"]:
                # The secured copy itself is gone or was written again through its link.
                db.execute("update arrivals set spool=null,digest=null,linked=null,cause='rewritten' where name=?", (relative,))
                db.commit()
                _discard(root, row["spool"])
            return
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
            if isinstance(exc, UndecodablePhoto) and unchanged(exc.photo):
                return
            if row["attempts"] + 1 < options["maxAttempts"]:
                db.execute("update arrivals set attempts=attempts+1,due=?,seen=? where name=?",
                           (now + quiet, _waiting_since(row, quiet), relative))
                db.commit()
                return
            if isinstance(exc, UndecodablePhoto):
                data, digest = exc.photo.data, exc.photo.digest
                failure = exc.reason
            else:
                failure = "too_large" if str(exc) == "too_large" else "unreadable"
        if may_admit is not None and not may_admit():
            held = True
            return
        _admit(root, db, relative, data, digest, failure, _waiting_since(row, quiet), now, record_skip)
        db.execute("update arrivals set done=1,previous_digest=?,spool=null,returned=null where name=?",
                   (digest, relative))
        db.commit()
        _discard(root, row["spool"])

    _admit_superseded(root, db, now, byte_limit, may_admit, record_skip)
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
            mark = marked(fd, name, info) if uses_markers else None
            published = not uses_markers or mark is not None
            if _republished(row, sig, publication):
                _supersede(db, relative, row, REPLACED, now, quiet)
                db.commit()
                row = db.execute("select * from arrivals where name=?", (relative,)).fetchone()
            if not published:
                # Removing a marker after intake does not make the original a new file.
                # Never snapshot, start a quiet timer or refresh input activity here.
                if not (row and row["signature"] and _same_photo(json.loads(row["signature"]), sig)):
                    waiting += 1
                elif row["done"] != 1:
                    # The marker was taken back before the inspection: the photo waits for one again. Its copy is kept,
                    # because taking the marker away is also how a camera begins to write the next photo of this name.
                    waiting += 1
                    missing.discard(relative)
                    if not row["done"]:
                        db.execute("update arrivals set done=2,mark=null where name=?", (relative,))
                        db.commit()
                elif row["mark"] is not None:
                    inspected.append((row["signature"], None, relative))
                continue
            missing.discard(relative)
            away = bool(row) and row["done"] == 2
            if away:
                db.execute("update arrivals set done=0,due=? where name=?", (now + quiet, relative))
                db.commit()
                row = db.execute("select * from arrivals where name=?", (relative,)).fetchone()
            # A completion mark that was away, or was made again. A photo that an earlier version left waiting has none.
            back = bool(row) and row["mark"] != mark and bool(row["done"] or away or row["mark"])
            changed = not row or row["signature"] != encoded or back
            returned = None
            if changed and row and row["signature"] and _same_photo(json.loads(row["signature"]), sig):
                # Either a mark is back: it says that the photo is complete, not that it is the same one, and no size
                # or time says it either. Or only the change time moved: making or removing our own link does that, and
                # so does a change of the permissions. The bytes say whether this is another photo.
                known = row["previous_digest"] if row["done"] else row["digest"]
                if row["linked"] or row["returned"] and not back:
                    same = True  # our own link, or a photo that is read and compared when it is due
                elif known is None:
                    same = False
                else:
                    now_there = digest_now(fd, name, sig, byte_limit)
                    if now_there is None and back:
                        # Nobody can say whether this is the photo that was admitted. It waits as one of its own.
                        same, returned = False, known
                    elif now_there is None and row["done"]:
                        continue  # cannot be read at the moment: compared as soon as it can
                    else:
                        same = now_there in (None, known)
                        if now_there is None:
                            encoded = row["signature"]  # its copy is inspected, and the file is compared again later
                if same:
                    changed = False
                    if row["done"]:
                        inspected.append((encoded, mark, relative))
                    elif encoded != row["signature"] or back:
                        db.execute("update arrivals set signature=?,mark=? where name=?", (encoded, mark, relative))
                        db.commit()
                elif uses_markers and not row["done"]:
                    _supersede(db, relative, row, REPLACED, now, quiet)
                    db.commit()
                    row = db.execute("select * from arrivals where name=?", (relative,)).fetchone()
            if changed:
                # The same file that grew (rename) is still the photo that was seen first.
                growing = atomic and row and not row["done"]
                seen = _waiting_since(row, quiet) if growing else now
                kept = secure(root / SPOOL, fd, name, sig, byte_limit, link=not uses_markers) if atomic else None
                spool, digest, linked, cause = kept or (None, None, None, None)
                db.execute("""insert or replace into
                              arrivals(name,signature,due,attempts,done,previous_digest,seen,spool,digest,linked,cause,
                              mark,returned) values(?,?,?,0,0,?,?,?,?,?,?,?,?)""",
                           (relative, encoded, now + quiet, returned or (row["previous_digest"] if row else None), seen,
                            spool, digest, linked, cause, mark, returned and 1))
                db.commit()
                if growing:
                    _discard(root, row["spool"])
                continue
            if row["done"] or now < row["due"]:
                continue
            if row["spool"]:
                receive(relative, row, lambda row=row: _read_secured(root, row, byte_limit))
            else:
                receive(relative, row, lambda: snapshot(fd, name, sig, byte_limit))
    if not incomplete:
        for name in sorted(missing):
            row = db.execute("select * from arrivals where name=?", (name,)).fetchone()
            if row["done"] == 1:
                continue
            if row["spool"]:
                # Published and secured, then taken out of the folder: it is inspected all the same.
                if now >= row["due"]:
                    receive(name, row, lambda row=row: _read_secured(root, row, byte_limit))
            elif atomic:
                _supersede(db, name, row, REMOVED, now, quiet)
                db.commit()
            else:
                db.execute("update arrivals set done=1,signature='' where name=?", (name,))
                db.commit()
    _admit_superseded(root, db, now, byte_limit, may_admit, record_skip)
    if inspected:
        db.executemany("update arrivals set signature=?,mark=? where name=? and signature!=''", inspected)
        db.commit()
    if uses_markers:
        _record_waiting(db, None if incomplete or held else waiting)
    if incomplete:
        # A skipped subtree is an input outage even when new files at the root keep arriving.
        # Keep the outstanding arrivals and snapshots. Resume the same watch after repair.
        raise ApiV2Error(409, "watch_incomplete",
                         "하위 폴더까지 모두 읽지 못했습니다. 폴더의 읽기 권한과 연결 상태를 확인하십시오.")
