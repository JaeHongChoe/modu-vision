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

from . import record_recovery, restored_passes
from .errors import ApiV2Error
from .watch_intake import FileChanged, UndecodablePhoto, digest_now, secure, signature, snapshot


log = logging.getLogger(__name__)


class Watch(BaseModel):
    folderMark: str | None = None
    copyToMark: str | None = None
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
    recent = db.execute("select name from watch_skips order by id desc limit 5").fetchall()
    return dict(skipped=_skipped(db), consecutive=length, lastAlertAt=alert, recentNames=[row[0] for row in recent])


def _skipped(db):
    """How many photos of this inspection were skipped, also those that only the project's record knows (``_frame``). The
    numbers jump after a restore, so the count stands beside them; an earlier version kept none, and its numbers have no gap."""
    counted = "total" in {row[1] for row in db.execute("pragma table_info(watch_skips)")}
    last = db.execute(f"select id,{'total' if counted else 'null'} from watch_skips order by id desc limit 1").fetchone()
    return 0 if last is None else last[0] if last[1] is None else last[1]


# The reasons of a published photo whose bytes were gone before it could be read. Both are processing errors, so no path
# can turn such a record into a pass.
REPLACED = "replaced_before_inspection"
REMOVED = "removed_before_inspection"
# The inspection was stopped before it judged a photo it had received: with the copy a person can judge the photo.
STOPPED = "stopped_before_inspection"
STOPPED_WITHOUT_COPY = "stopped_without_copy"
# There is a kept copy, but it gave no photo to inspect: it could not be read for ``COPY_WAIT_SECONDS``, or it was read
# at the stop and the photo could not be written. It stays where it is until the inspection is deleted, and the record
# names it (``keptFile``). The record does not get its picture afterwards.
KEPT_UNUSED = "kept_photo_unused"
COPY_WAIT_SECONDS = 60
WITHOUT_PHOTO = (REPLACED, REMOVED, STOPPED_WITHOUT_COPY, KEPT_UNUSED)
# Where publication is atomic, every publication is secured here when it is first seen (watch_intake.secure) and read
# from here. The folder belongs to one run and is deleted with it.
SPOOL = ".spool"


_COPY = {"driftSeen": "text", "restore_hold": "integer", "seen": "real", "spool": "text", "digest": "text", "linked": "integer", "cause": "text", "unread": "real"}
PUBLICATION_TABLES = {
    "watch_replaced": """create table watch_replaced(pid integer primary key, name text not null, received real,
                         replaced real not null, cause text)""",
    "watch_superseded": """create table watch_superseded(id integer primary key, name text not null, signature text,
                           seen real, spool text, digest text, linked integer, cause text, reason text not null,
                           at real not null, unread real, restore_hold integer, driftSeen text)""",
}
PUBLICATION_COLUMNS = {"arrivals": {**_COPY, "mark": "text", "returned": "integer", "absent": "integer",
                                    "access": "text"},
                       "watch_superseded": _COPY, "watch_replaced": {"cause": "text"}, "watch_skips": {"seen": "real", "total": "integer"}}


def _ensure_publications(db):
    """``arrivals.done``: 0 waits, 1 is finished, 2 waits for a marker that was taken back. ``seen``: when the
    publication was first noted. ``spool``, ``digest``, ``linked``, ``cause``: its secured
    copy, or why there is none. ``unread``: when reading that copy first failed (``_waited_out``).
    ``driftSeen``: what the drift holds were at the look before the one that found the photo (``scan``).
    ``mark``: the completion mark under which the bytes were last compared (``marked``),
    null while there is none. ``returned``: the photo was admitted before, its mark came back and its bytes could not be
    read then. ``absent``: a complete scan did not find the file any more; it is compared by content when it is there
    again. ``access``: who may read the file (``access_of``), as the bytes were last compared.
    ``watch_superseded``: publications another one replaced, until they are recorded.
    ``watch_skips.seen``: the same first sighting, for a publication that was skipped as a repeat. ``total``: how many were
    skipped with this one (``_skipped``).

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
    if "present_arrivals" not in names:
        missing.append("""create index present_arrivals on arrivals(name)
                          where done=1 and absent is null and signature!=''""")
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


def waiting_counts(db):
    """What ``watch_progress`` tells, from the file of the inspection: {seen, unsecured, unjudged, lost, oldest}."""
    columns = {row[1] for row in db.execute("pragma table_info(arrivals)")}
    spool, seen = ("spool", "seen") if {"spool", "seen"} <= columns else ("null", "null")
    unsecured, secured, oldest = db.execute(
        f"select count(*)-count({spool}),count({spool}),min(coalesce({seen},due)) from arrivals where done=0").fetchone()
    names = {row[0] for row in db.execute("select name from sqlite_master where type='table'")}
    lost = 0
    if "watch_superseded" in names:
        gone, kept, since = db.execute("select count(*)-count(spool),count(spool),min(seen) from watch_superseded").fetchone()
        lost, secured, oldest = lost + gone, secured + kept, min((at for at in (oldest, since) if at is not None), default=None)
    if "watch_replaced" in names:
        lost += db.execute("select count(*) from watch_replaced").fetchone()[0]
    judged, since = db.execute("""select count(*),min(receivedAt) from photos left join snapshots on pid=id
                                  where result is null""").fetchone()
    return dict(seen=None, unsecured=unsecured, unjudged=secured + judged, lost=lost,
                oldest=min((at for at in (oldest, since) if at is not None), default=None))


def _same_photo(a, b):
    """Device, inode, size and modification time. Reading attributes or a hard link moves only the change time."""
    return tuple(a[:4]) == tuple(b[:4])


def access_of(info):
    """Mode and owner. A change of the permissions moves the change time of a file and leaves its bytes alone."""
    return json.dumps([info.st_mode, info.st_uid, info.st_gid])


def _republished(row, sig, publication, begins_with):
    """Is this file another photo than the publication that ``row`` still waits to read? ``begins_with(row)``: do the
    first bytes of the file still have the digest of the copy that was kept?"""
    if publication == "settled" or not row or row["done"] == 1:
        return False
    earlier = json.loads(row["signature"])
    if _same_photo(earlier, sig):
        return False
    # A marker says the photo was complete. Whatever is written after it is another photo. A rename brings another
    # file; the same file that only grew is one a camera still writes under its final name.
    if publication == "marker" or tuple(earlier[:2]) != tuple(sig[:2]) or sig[2] <= earlier[2]:
        return True
    # Our own link holds the file, so its number is still its own. Without a link the number of a deleted file may
    # already belong to the next photo: only the bytes say that this one grew.
    return not row["linked"] and not (row["digest"] and begins_with(row))


def _waiting_since(row, quiet):
    """A row noted by an earlier version has no first sighting: its due time was moved by one quiet time per attempt."""
    return row["seen"] if row["seen"] is not None else row["due"] - quiet * (row["attempts"] + 1)


def _received(row, publication):
    """Does this waiting row stand for a photo? Without a completion method a file may still be written until its quiet
    time is over: it stands for one once a read of it was due, or when it came back unreadable over an admitted
    photo."""
    return publication != "settled" or bool(row["attempts"] or row["returned"])


def unrecorded(db, options):
    """How many received photos are neither recorded nor waiting for their inspection: none when a stop is complete."""
    return superseded(db) + sum(_received(row, options["publication"])
                                for row in db.execute("select * from arrivals where done!=1"))


def _supersede(db, name, row, reason, now, quiet):
    """The photo of ``row`` is no longer in the folder. It keeps its own place in the queue, with or without a copy."""
    db.execute("""insert into watch_superseded(name,signature,seen,spool,digest,linked,cause,reason,at,unread,restore_hold,driftSeen)
                  values(?,?,?,?,?,?,?,?,?,?,?,?)""",
               (name, row["signature"], _waiting_since(row, quiet), row["spool"], row["digest"], row["linked"],
                row["cause"], reason, now, row["unread"], row["restore_hold"], row["driftSeen"]))
    db.execute("update arrivals set done=1,signature='',spool=null,returned=null,unread=null where name=?", (name,))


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


def _says_nothing(exc):
    """Did the read of a kept copy fail without an answer about the copy (no permission, an input or output error, a
    name that cannot be resolved)? Such a copy is not deleted: it is evidence of a part that was received. The answers
    are: it is gone, its bytes are others, it cannot be decoded, or it is too large (``snapshot``: ``ValueError``)."""
    return isinstance(exc, OSError) and not isinstance(exc, (FileNotFoundError, UndecodablePhoto))


def _waited_out(db, table, key, row, now, before_commit):
    """Has the copy of this row been unreadable for ``COPY_WAIT_SECONDS``? The first failed read starts the time. It is
    kept in the row, so that a restart of the service does not start it again."""
    if row["unread"] is None:
        db.execute(f"update {table} set unread=? where {key}=?", (now, row[key]))
        before_commit(db)
        db.commit()
    return now - (now if row["unread"] is None else row["unread"]) >= COPY_WAIT_SECONDS


def _log_kept(root, name, spool, unwritten=None):
    """Name the copy that stays, and why it was not used. ``unwritten``: what kept the photo from being written."""
    cause = "The photo %s could not be written at the stop" if unwritten else (
        f"The kept copy of the photo %s could not be read for {COPY_WAIT_SECONDS} s")
    log.error(cause + ". It is recorded as not inspected, and its copy stays in %s until the inspection is deleted",
              name, root / SPOOL / spool, exc_info=unwritten)


def _leave_copy(root, db, row, now, record_skip, before_commit, unwritten=None):
    """Record a photo of ``watch_superseded`` as not inspected and leave its copy where it is (``KEPT_UNUSED``)."""
    _admit(root, db, row["name"], None, None, KEPT_UNUSED, row["seen"], now, record_skip, row, before_commit, kept=row["spool"])
    db.execute("delete from watch_superseded where id=?", (row["id"],))
    before_commit(db)
    db.commit()
    _log_kept(root, row["name"], row["spool"], unwritten)


def _discard(root, spool):
    if spool:
        (root / SPOOL / spool).unlink(missing_ok=True)


def _unlink(root, spool):
    """Remove our own link and say what the attributes of the photo are afterwards: that moves its change time, and any
    later move of it is somebody else's. None: they cannot be read."""
    try:
        with (root / SPOOL / spool).open("rb") as stream:
            _discard(root, spool)
            return json.dumps(signature(os.fstat(stream.fileno())))  # of this very file, whatever has its name now
    except OSError:
        _discard(root, spool)
        return None


def clean_spool(root, db=None):
    """Remove what neither a waiting publication nor a record names. At the end of a run nothing waits, so only the
    copies that gave no photo stay (``KEPT_UNUSED``). Without ``db`` everything goes.

    A folder that cannot be tidied now says nothing about the inspection: it is left as it is."""
    kept = set()
    if db is not None and db.execute("select 1 from sqlite_master where name='watch_superseded'").fetchone():
        kept = {row[0] for row in db.execute("""select spool from arrivals where done!=1 and spool is not null
                                               union all select spool from watch_superseded where spool is not null""")}
    if db is not None:
        kept |= {row[0] for row in db.execute("""select json_extract(result,'$.keptFile') from snapshots
                                                 join photos on photos.id=pid where digest is null
                                                 and json_extract(result,'$.keptFile') is not null""")}
    folder = root / SPOOL
    try:
        if folder.is_symlink() or not folder.is_dir():
            return
        for path in folder.iterdir():
            if path.name not in kept:
                path.unlink(missing_ok=True)
        if not kept:
            folder.rmdir()
    except OSError as exc:
        log.warning("The kept copies of the inspection %s could not be tidied: %s", root.name, type(exc).__name__)


def _admit_superseded(root, db, now, byte_limit, may_admit, record_skip, before_commit, *, without_copy=False, taken_in_hold=None):
    """Inspect every secured publication that another one replaced, oldest first; record the others as not inspected.
    One whose copy cannot be read at the moment waits for the next round and holds up none behind it (``_waited_out``).

    ``without_copy``: record a photo also when it cannot be written, instead of raising. Its kept copy stays."""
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
                before_commit(db)
                db.commit()
                _discard(root, row["spool"])
                continue  # a derived file is never an inspection input
            except FileChanged:
                cause = "rewritten"
            except (OSError, ValueError) as exc:
                cause = "read_failed"
                if _says_nothing(exc):
                    if _waited_out(db, "watch_superseded", "id", row, now, before_commit):
                        _leave_copy(root, db, row, now, record_skip, before_commit)
                    continue
        if photo is not None:
            try:
                _admit(root, db, row["name"], photo.data, photo.digest, failure, row["seen"], now, record_skip, row, before_commit,
                       taken_in_hold=taken_in_hold)
            except OSError as exc:
                db.rollback()
                if not without_copy:
                    raise
                _leave_copy(root, db, row, now, record_skip, before_commit, exc)
                continue
        if photo is None:
            result = dict(verdict="REVIEW", processingError=reason, reason=reason, receivedAt=row["seen"])
            if reason != STOPPED_WITHOUT_COPY:
                result["replacedAt"] = row["at"]
            pid = _new_photo(root, db, row["name"], json.dumps(result))
            db.execute("insert into snapshots(pid,digest,receivedAt,driftSeen) values(?,null,?,?)",
                       (pid, row["seen"], _came(row, taken_in_hold)))
            _register_hold(root, db, row, pid)
            if reason != STOPPED_WITHOUT_COPY:
                db.execute("insert into watch_replaced(pid,name,received,replaced,cause) values(?,?,?,?,?)",
                           (pid, row["name"], row["seen"], row["at"], cause))
        db.execute("delete from watch_superseded where id=?", (row["id"],))
        before_commit(db)
        db.commit()
        _discard(root, row["spool"])


def admit_stopped(root, db, options, byte_limit, record_skip, *, without_copy=False):
    """The inspection ends here: every publication that still waits becomes a photo of it, with its copy or without.
    ``without_copy``: a photo that cannot be written is recorded without its picture, so that no count misses it. Its
    kept copy stays (``KEPT_UNUSED``).

    A folder without a completion method ("settled") has no publication before its quiet time is over. Such a file stays
    in the folder, belongs to no inspection yet and keeps its waiting row. One that was quiet and could not be read was
    received."""
    ensure_activity(db)
    ensure_seen(db)
    _ensure_frames(db)
    _ensure_publications(db)
    now = time.time()
    for row in db.execute("select * from arrivals where done!=1 order by coalesce(seen,due),name").fetchall():
        if _received(row, options["publication"]):
            _supersede(db, row["name"], row, STOPPED_WITHOUT_COPY, now, options["quietSeconds"])
    db.commit()
    _admit_superseded(root, db, now, byte_limit, None, record_skip, lambda db: None, without_copy=without_copy)


def _came(row, taken_in_hold):
    """What the drift holds were when the photo of this waiting row came, as ``snapshots`` keeps it. ``null``: not known, or
    the photo was taken in a hold and delivered after it."""
    if taken_in_hold is not None and row["signature"] and taken_in_hold(json.loads(row["signature"])[3] / 1e9):
        return "null"
    return row["driftSeen"] or "null"


def _new_photo(root, db, name, result):
    """The next number of the inspection. In a file that came back older that can be one of a photo it does not know, which
    keeps its record, its picture and its number (R277). The project's record knows such a photo once it was judged; one
    that still waited has nothing but its picture in the folder, so a number whose picture lies there is taken too (R319).
    A picture that no row names, because the service stopped between the two, costs its number and stays: nobody can tell
    it from the picture of a photo that waits."""
    number, = db.execute("select coalesce(max(id),0)+1 from photos").fetchone()
    ledger = _with_ledger(db)
    if ledger:
        number = max(number, restored_passes.first_photo(db, root.name))
    while True:
        if ledger:
            number = record_recovery.free_number(db, root.name, number)
        if not os.path.lexists(root / str(number)):
            break
        number += 1
    return db.execute("insert into photos(id,name,result) values(?,?,?)", (number, name, result)).lastrowid


def _waiting_before_restore(row, floor):
    # 1 is held. A release belongs only to the restore in which the file arrived (-floor, or 0 before
    # the first restore). A spool copy that survived another restore may be all that remains of the photo.
    return row["restore_hold"] == 1 or bool(floor and row["restore_hold"] != -floor)


def _register_hold(root, db, row, pid):
    if _with_ledger(db) and _waiting_before_restore(row, restored_passes.floor(db)):
        restored_passes.wait_for_a_person(db, root.name, [pid])


def _with_ledger(db):
    return any(row[1] == "mes" for row in db.execute("pragma database_list"))


def _admit(root, db, name, data, digest, failure, seen, now, record_skip, row, before_commit, *, kept=None, taken_in_hold=None):
    """One received photo, waiting for its inspection. The caller commits it together with its arrival. ``kept``: the
    copy that gave no photo, by its name in the folder of the copies (``KEPT_UNUSED``)."""
    if not _frame(root, db, name, digest, seen, now, record_skip):
        before_commit(db)  # _frame holds the write lock, and no photo file has been written yet
        result = failure and json.dumps(dict(verdict="REVIEW", processingError=failure, reason=failure,
                                             **(dict(receivedAt=seen, keptFile=kept) if kept else {})))
        pid = _new_photo(root, db, name, result)
        if data is not None:
            try:
                (root / str(pid)).write_bytes(data)
            except OSError:
                (root / str(pid)).unlink(missing_ok=True)  # not a part of it: the number is free again
                raise
        db.execute("insert into snapshots(pid,digest,receivedAt,driftSeen) values(?,?,?,?)",
                   (pid, digest, seen, _came(row, taken_in_hold)))
        _register_hold(root, db, row, pid)
    if data is not None:
        db.execute("update input_activity set last_photo=?", (now,))


def _frame(root, db, name, digest, seen, now, record_skip):
    """Admit unique bytes only. Journal the skip and alert in the same transaction as the receipt. Its number is the next
    one that the project's record does not know either (``_new_photo``)."""
    original = digest and db.execute(
        "select pid from snapshots where digest=? order by pid limit 1", (digest,)).fetchone()
    previous, length = db.execute("select digest, consecutive from watch_frames").fetchone()
    length = length + 1 if digest and previous == digest else int(bool(digest))
    at = datetime.fromtimestamp(now, timezone.utc).isoformat()
    db.execute("""update watch_frames set digest=?, consecutive=?, last_alert=coalesce(?, last_alert)""",
               (digest, length, at if length == 3 else None))
    if not original:
        return False
    number, = db.execute("select coalesce(max(id),0)+1 from watch_skips").fetchone()
    total = _skipped(db) + 1
    if _with_ledger(db):
        # The original server can have given the next numbers of this inspection to other files since the backup.
        next_one = max(number, restored_passes.first_photo(db, root.name))
        number = record_recovery.free_skip(db, root.name, next_one)
        if number != next_one:   # this file came back older than the record, which knows the photos skipped since
            total = 1 + db.execute("select count(*) from mes.decisions where id>=? and id<?",
                                   (f"{root.name}-skip-", f"{root.name}-skip-:")).fetchone()[0]
    db.execute("insert into watch_skips(id,name,original_pid,at,seen,total) values(?,?,?,?,?,?)",
               (number, name, original[0], at, seen, total))
    if record_skip is not None:
        record_skip(number, name, digest, at, length == 3, seen)
    return True


def initialize(db):
    db.executescript("""
        CREATE TABLE watch_stop(number integer not null);
        INSERT INTO watch_stop VALUES(0);
        CREATE TABLE watch_state(paused integer not null);
        INSERT INTO watch_state VALUES(0);
        CREATE TABLE arrivals(name text primary key, signature text, due real, attempts integer, done integer, previous_digest text);
        CREATE TABLE snapshots(pid integer primary key, digest text, copied integer default 0, receivedAt real);
        CREATE TABLE input_activity(last_photo real, resumed real);
        INSERT INTO input_activity VALUES(null,null);
        CREATE INDEX by_digest ON snapshots(digest);
    """)


def stop_number(db):
    if not db.execute("select 1 from sqlite_master where name='watch_stop'").fetchone():
        return 0
    return db.execute("select number from watch_stop").fetchone()[0]


def record_stop(db):
    # An older inspection starts at zero. Create the counter in the pause/error transaction.
    db.execute("create table if not exists watch_stop(number integer not null)")
    if not db.execute("update watch_stop set number=number+1").rowcount:
        db.execute("insert into watch_stop values(1)")


def ensure_activity(db):
    query = "select 1 from sqlite_master where name='input_activity'"
    if db.execute(query).fetchone():
        return
    own = not db.in_transaction
    if own:
        db.execute("begin immediate")
    if not db.execute(query).fetchone():
        db.execute("create table input_activity(last_photo real, resumed real)")
        db.execute("insert into input_activity values(null,null)")
        db.execute("alter table snapshots add column receivedAt real")
        # The earliest receipts knew neither activity nor pausing. Never overwrite a recorded pause.
        if not db.execute("select 1 from sqlite_master where name='watch_state'").fetchone():
            db.execute("create table watch_state(paused integer not null)")
            db.execute("insert into watch_state values(0)")
    if own:
        db.commit()


BATCH_MARK = ".batch.ready"

class Paused(Exception):
    """The watch was paused while the folder was listed: what that listing found since is neither stored nor counted."""


def _unless_paused(db):
    """Asked of every step of a listing before its commit, after the step wrote something. The step holds the write lock of
    this inspection then, so a pause is either seen here or was pressed after the step was stored."""
    if db.execute("select paused from watch_state").fetchone()[0]:
        db.rollback()
        raise Paused


def ensure_seen(db):
    """What the drift holds were at the last complete look at the folder (``name`` ""). For a file that is
    found and not yet taken in it stands in its waiting row (``_ensure_publications``)."""
    if "driftSeen" not in {column[1] for column in db.execute("pragma table_info(snapshots)")}:
        db.execute("alter table snapshots add column driftSeen text")
    db.execute("create table if not exists arrival_seen(name text primary key, body text)")
    db.commit()


def _arrival_seen(db, name):
    row = db.execute("select body from arrival_seen where name=?", (name,)).fetchone()
    return json.loads(row[0]) if row else None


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
    _unless_paused(db)
    db.commit()


def scan(root, db, folder, options, suffixes, byte_limit, *, dir_fd=None, may_admit=None, record_skip=None,
         check=None, lying=0, arrival=None, first=None, taken_in_hold=None):
    """Look through the folder once and note what is there.

    THE RULE. Every photo that a complete scan saw in the folder ends as exactly one of
      1. a judged record: its bytes were admitted once and stand in ``photos``;
      2. a waiting row in ``arrivals`` or ``watch_superseded``, with its own copy or without;
      3. a record "not inspected" that says why: replaced, removed, unreadable, too large or stopped.
    Bytes that were admitted before are that photo again: the same file ends without a word, another file with an entry
    in ``watch_skips``. A stop ends only when no photo is left in 2 and the total equals what was admitted
    (``inspection.record_stopped``).

    What follows from it:
    - A photo is known by its bytes. Name, size, times and the attributes of a mark only save reading them again while
      nothing happened. When a mark was away, when a complete scan missed the file (``absent``), or when its change time
      moved, the bytes are compared.
    - Bytes that cannot be read then are not the ones that were admitted: the file gets a waiting row of its own. Only a
      change of its permissions explains a moved change time without another photo.
    - A scan that could not read a folder has seen nothing there and says nothing about what is missing.

    A photo has been seen when its sender said that it is complete: by a mark, by the rename, or without a completion
    method by the end of its quiet time (``_received``); there a file that changes is one that is still written.
    Outside the rule stay a file that came and went between two scans, one that was written again in place under the
    rename method, and two unreadable files in a row that differ in nothing but their permissions.

    ``check`` refuses an open folder that must not be read, whatever is mounted below the input.

    ``arrival``: what the drift holds are, read before this call (``drift_watch.arrival``). A photo found now can have come at
    any moment since the last complete look, so its own arrival is what that look read (``first``, the start of the watch,
    before any look). It stands in the row of the photo and goes with it (``driftSeen``). ``taken_in_hold(modified)`` marks a
    photo of a hold that was delivered after it."""
    released = []
    try:
        _scan(root, db, folder, options, suffixes, byte_limit, dir_fd, may_admit, record_skip, check, lying, released,
              arrival, first, taken_in_hold)
    except Paused:
        # These photos were committed before the pause. Their links are already gone.
        _released(db, released)
        raise


def _released(db, released):
    if released:
        db.executemany("update arrivals set signature=? where name=? and done=1 and signature!=''", released)
        db.commit()


def _scan(root, db, folder, options, suffixes, byte_limit, dir_fd, may_admit, record_skip, check, lying, released,
          arrival, first, taken_in_hold):
    ensure_activity(db)
    ensure_seen(db)
    last = _arrival_seen(db, "")
    before = last or first   # a file found now came at some moment since that look
    _ensure_frames(db)
    _ensure_publications(db)
    now = time.time()
    quiet = options["quietSeconds"]
    floor = None  # no query for a listing without a new arrival
    missing = {r["name"] for r in db.execute("""select name from arrivals where done=0
                                                union all select name from arrivals where done=2""")}
    present = {r["name"] for r in db.execute("""select name from arrivals
                                                where done=1 and absent is null and signature!=''""")}
    publication = options["publication"]
    uses_markers = publication == "marker"
    atomic = publication != "settled"
    waiting = 0
    inspected = []  # what photos inspected before look like now, written together: one mark may cover thousands
    incomplete = held = False

    def scan_error(_):
        nonlocal incomplete
        incomplete = True

    def receive(relative, row, read):
        """Read a photo that is due and admit it. A failed read is tried again after another quiet time."""
        nonlocal held
        if held:
            return

        def discard():
            if row["spool"] and row["linked"]:
                if attributes := _unlink(root, row["spool"]):
                    released.append((attributes, relative))
            else:
                _discard(root, row["spool"])

        def unchanged(photo):
            """The mark came back over the photo that was admitted before: it is no other one."""
            if not row["returned"] or photo.digest != row["previous_digest"]:
                return False
            db.execute("update arrivals set done=1,returned=null,spool=null where name=?", (relative,))
            _unless_paused(db)
            db.commit()
            discard()
            return True

        failure = data = digest = kept = None
        try:
            arrived = read()
            if unchanged(arrived):
                return
            data, digest = arrived.data, arrived.digest
        except ApiV2Error:
            # A derived file stays in the source folder and never becomes an inspection snapshot.
            db.execute("update arrivals set done=1,spool=null,returned=null where name=?", (relative,))
            _unless_paused(db)
            db.commit()
            discard()
            return
        except (FileNotFoundError, FileChanged):
            if row["spool"]:
                # The secured copy itself is gone or was written again through its link.
                db.execute("update arrivals set spool=null,digest=null,linked=null,cause='rewritten' where name=?", (relative,))
                _unless_paused(db)
                db.commit()
                _discard(root, row["spool"])
            return
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
            if isinstance(exc, UndecodablePhoto) and unchanged(exc.photo):
                return
            if row["spool"] and _says_nothing(exc):
                if row["unread"] is None:  # the wait for the copy is one failed read, however often it is tried
                    db.execute("update arrivals set attempts=attempts+1,seen=? where name=?",
                               (_waiting_since(row, quiet), relative))
                if not _waited_out(db, "arrivals", "name", row, now, _unless_paused):
                    return
                failure, kept = KEPT_UNUSED, row["spool"]
            elif row["attempts"] + 1 < options["maxAttempts"]:
                db.execute("update arrivals set attempts=attempts+1,due=?,seen=? where name=?",
                           (now + quiet, _waiting_since(row, quiet), relative))
                _unless_paused(db)
                db.commit()
                return
            elif isinstance(exc, UndecodablePhoto):
                data, digest = exc.photo.data, exc.photo.digest
                failure = exc.reason
            else:
                failure = "too_large" if str(exc) == "too_large" else "unreadable"
        if may_admit is not None and not may_admit():
            held = True
            return
        _admit(root, db, relative, data, digest, failure, _waiting_since(row, quiet), now, record_skip, row, _unless_paused, kept=kept,
               taken_in_hold=taken_in_hold)
        db.execute("update arrivals set done=1,previous_digest=?,spool=null,returned=null,unread=null where name=?",
                   (digest, relative))
        _unless_paused(db)
        db.commit()
        if kept:
            _log_kept(root, relative, kept)
        else:
            discard()

    _admit_superseded(root, db, now, byte_limit, may_admit, record_skip, _unless_paused, taken_in_hold=taken_in_hold)
    for directory, _, names, fd in os.fwalk(folder, follow_symlinks=False, onerror=scan_error, dir_fd=dir_fd):
        if check is not None:
            check(fd)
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
            present.discard(relative)
            sig = signature(info)
            encoded, access = json.dumps(sig), access_of(info)
            row = db.execute("select * from arrivals where name=?", (relative,)).fetchone()
            mark = marked(fd, name, info) if uses_markers else None
            published = not uses_markers or mark is not None
            if _republished(row, sig, publication,
                            lambda row: digest_now(fd, name, sig, byte_limit, first=json.loads(row["signature"])[2])
                            == row["digest"]):
                _supersede(db, relative, row, REPLACED, now, quiet)
                _unless_paused(db)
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
                        _unless_paused(db)
                        db.commit()
                elif row["mark"] is not None:
                    inspected.append((row["signature"], None, row["access"], row["absent"], relative))
                continue
            missing.discard(relative)
            away = bool(row) and row["done"] == 2
            if away:
                db.execute("update arrivals set done=0,due=? where name=?", (now + quiet, relative))
                _unless_paused(db)
                db.commit()
                row = db.execute("select * from arrivals where name=?", (relative,)).fetchone()
            # A completion mark that was away, or was made again (a photo that an earlier version left waiting has
            # none), or a file that was away itself: with its folder it may bring its old mark back.
            back = bool(row) and (bool(row["absent"])
                                  or row["mark"] != mark and bool(row["done"] or away or row["mark"]))
            changed = not row or row["signature"] != encoded or back
            returned = None
            if changed and row and row["signature"] and _same_photo(json.loads(row["signature"]), sig):
                # Either the photo or its mark is back: that says it is complete, not that it is the same one, and no
                # size or time says it either. Or only the change time moved. The bytes say whether this is another.
                done = row["done"] == 1
                known = row["previous_digest"] if done else row["digest"]
                allowed = not back and row["access"] not in (None, access)  # only its permissions are known to differ
                if row["linked"] and (not done or row["access"] is None and not back):
                    same = True  # our own link holds this file, or held it in an earlier version of the product
                elif known is None:
                    same = not done and atomic and allowed
                else:
                    now_there = digest_now(fd, name, sig, byte_limit)
                    if now_there is not None:
                        same = now_there == known
                    elif not allowed:
                        # Nobody can say whether this is the photo that was admitted. It waits as one of its own.
                        same, returned = False, known
                    elif done:
                        continue  # nobody may read it at the moment: compared as soon as somebody may
                    else:
                        # Its copy is inspected, and the file is compared again later.
                        same, encoded, access = True, row["signature"], row["access"]
                if same:
                    changed = False
                    if done:
                        inspected.append((encoded, mark, access, None, relative))
                    elif encoded != row["signature"] or back:
                        db.execute("update arrivals set signature=?,mark=?,access=?,absent=null where name=?",
                                   (encoded, mark, access, relative))
                        _unless_paused(db)
                        db.commit()
                elif atomic and not done:
                    _supersede(db, relative, row, REPLACED, now, quiet)
                    _unless_paused(db)
                    db.commit()
                    row = db.execute("select * from arrivals where name=?", (relative,)).fetchone()
            if changed:
                # The same file that grew (rename) is still the photo that was seen first.
                growing = atomic and row and not row["done"]
                seen = _waiting_since(row, quiet) if growing else now
                if row and not row["done"] and row["returned"] and not atomic:
                    returned = returned or row["previous_digest"]  # it was received, and is still only one file
                if floor is None:
                    floor = restored_passes.floor(db) if _with_ledger(db) else 0
                # A hard link changes the camera file's ctime. Even the next inspection must see it as old.
                hold = lying is None or info.st_ctime_ns <= lying or bool(growing and _waiting_before_restore(row, floor))
                kept = secure(root / SPOOL, fd, name, sig, byte_limit, link=not uses_markers and not hold) if atomic else None
                spool, digest, linked, cause = kept or (None, None, None, None)
                db.execute("""insert or replace into
                              arrivals(name,signature,due,attempts,done,previous_digest,seen,spool,digest,linked,cause,
                              mark,returned,access,restore_hold,driftSeen) values(?,?,?,0,0,?,?,?,?,?,?,?,?,?,?,?)""",
                           (relative, encoded, now + quiet, returned or (row["previous_digest"] if row else None), seen,
                            spool, digest, linked, cause, mark, returned and 1, access, 1 if hold else -floor,
                            # A file still being written came when it was first found.
                            row["driftSeen"] if row and not row["done"] else json.dumps(before)))
                try:
                    _unless_paused(db)
                except Paused:
                    _discard(root, spool)
                    raise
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
        # Noted before anything else happens to them: whatever comes back under these names is compared by content.
        if gone := sorted(missing | present):
            db.executemany("update arrivals set absent=1,done=case done when 2 then 0 else done end where name=?",
                           [(name,) for name in gone])
            _unless_paused(db)
            db.commit()
        for name in sorted(missing):
            row = db.execute("select * from arrivals where name=?", (name,)).fetchone()
            if row["done"] == 1:
                continue
            if row["spool"]:
                # Published and secured, then taken out of the folder: it is inspected all the same.
                if now >= row["due"]:
                    receive(name, row, lambda row=row: _read_secured(root, row, byte_limit))
            elif _received(row, publication):
                _supersede(db, name, row, REMOVED, now, quiet)
                _unless_paused(db)
                db.commit()
            else:
                db.execute("update arrivals set done=1,signature='' where name=?", (name,))
                _unless_paused(db)
                db.commit()
    _admit_superseded(root, db, now, byte_limit, may_admit, record_skip, _unless_paused, taken_in_hold=taken_in_hold)
    if inspected:
        db.executemany("""update arrivals set signature=?,mark=?,access=?,absent=? where name=? and signature!=''""",
                       inspected)
        _unless_paused(db)
        db.commit()
    if not incomplete and arrival and last != arrival:
        db.execute("insert or replace into arrival_seen(name,body) values('',?)", (json.dumps(arrival),))
        _unless_paused(db)
        db.commit()
    _released(db, released)
    if uses_markers:
        _record_waiting(db, None if incomplete or held else waiting)
    if incomplete:
        _unless_paused(db)
        # A skipped subtree is an input outage even when new files at the root keep arriving.
        # Keep the outstanding arrivals and snapshots. Resume the same watch after repair.
        raise ApiV2Error(409, "watch_incomplete",
                         "하위 폴더까지 모두 읽지 못했습니다. 폴더의 읽기 권한과 연결 상태를 확인하십시오.")
