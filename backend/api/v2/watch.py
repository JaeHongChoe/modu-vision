"""Persistent directory scanner for live inspections on local disks and NAS mounts."""
from fnmatch import fnmatchcase
from datetime import datetime, timezone
import hashlib
import json
import logging
import os
import re
import sqlite3
from pathlib import Path
import stat
import threading
import time
from time import monotonic
import uuid
from contextlib import closing, contextmanager, nullcontext, suppress
from dataclasses import dataclass
from typing import Literal

from PIL import Image
from pydantic import BaseModel, Field

from . import record_recovery, restored_passes, stored_values, watch_journal, watch_progress
from .errors import ApiV2Error
from .watch_intake import FileChanged, Snapshot, UndecodablePhoto, digest_now, grew, open_now, opens, secure, signature, snapshot, whole_digest


log = logging.getLogger(__name__)


class _Clock:
    """The wall clock as one inspection met it since the service began. The wall clock is what the files keep, for the pages
    and for a restart; how much time has passed since the last look at it is asked of the clock that nobody sets. By whatever
    the wall clock is behind that, however little, everything that waits is moved back, so that a wait keeps its length:
    ``owed`` says by how much, for each file that was not moved yet. A clock put forward makes a wait look longer: it is told
    too early. (The other clock stands still while a machine sleeps, so nobody can tell that from a clock put forward.)"""

    PAID = .05   # less than this stays ``owed`` until more comes together: no write for it. Every reader takes it into account.
    SAME = 1e-6   # what the two clocks cannot tell apart: a wall time is stored with less than that

    def __init__(self):
        self.last, self.owed, self.lock = None, dict(intake=0., run=0.), threading.Lock()
        self.at = None   # the other clock right after ``last`` was read: a pause between the two reads makes no debt
        self.moving = dict(intake=0, run=0)   # odd while the times of a file are being moved

    def _expected(self):
        return self.last + monotonic() - self.at

    def now(self):
        with self.lock:
            least = None if self.last is None else self._expected()   # asked before the wall clock, for the same reason
            now = time.time()
            if least is not None and (back := least - now) > self.SAME:
                for part in self.owed:
                    self.owed[part] += back
            self.last, self.at = now, monotonic()
            return now

    def ahead_of(self, now):
        """The time up to which a wait has lasted when the wall clock says ``now``, also while no look came since it was set."""
        with self.lock:
            if self.last is None:
                return now
            return max(now, self._expected())

    @contextmanager
    def paying(self, part):
        with self.lock:
            self.moving[part] += 1
            amount = self.owed[part]
        paid = 0.
        try:
            yield amount
            paid = amount
        finally:
            with self.lock:
                self.owed[part] -= paid
                self.moving[part] += 1

    def debt(self, part):
        """``(state, seconds)``: by how much the times in this file are too late. Of use only when ``state`` is even and the same
        before and after the file was read (``still``)."""
        with self.lock:
            return self.moving[part], self.owed[part]

    def still(self, part, before):
        """The seconds of ``debt``, or 0 when the times were moved meanwhile: the next reading knows."""
        state, seconds = before
        return seconds if state % 2 == 0 and self.debt(part)[0] == state else 0.


_clocks = {}


def clock(root):
    return _clocks.setdefault(str(root), _Clock())


def _move_waits(root, db, part):
    """What waits in this file keeps its age although the clock went back."""
    if clock(root).owed[part] < _Clock.PAID:
        return
    with clock(root).paying(part) as back:
        if part == "intake":
            db.execute("update arrivals set seen=seen-?1,due=due-?1,unread=unread-?1 where done!=1", (back,))
            db.execute("update watch_superseded set seen=seen-?1,at=at-?1,unread=unread-?1", (back,))
        else:
            db.execute("""update snapshots set receivedAt=receivedAt-? where pid in (select id from photos where result is null)""",
                       (back,))
            db.execute("update input_activity set last_photo=last_photo-?1,resumed=resumed-?1", (back,))
        db.commit()


_TIME = "(typeof({0}) in ('real','integer') and {0}>=0 and {0}<253402300800)"   # ``stored_values.moment``
_NO_TIME = f"({{0}} is not null and not {_TIME})"
# Device, inode, size, modification and change time.
_NO_SIGNATURE = """case when signature is null or signature='' then 0 when not json_valid(signature) then 1
    when json_type(signature)!='array' then 1
    else json_array_length(signature)<5 or """ + " or ".join(f"json_type(signature,'$[{n}]')!='integer'" for n in range(5)) + " end"


def _readable(db, part, now):
    """At a start: a value in the rows of this watch that is none of its kind is taken out, so that it ends no look and no
    round. Its photo stays in the count and is asked for again: without its signature a file is compared by its bytes, without
    its first sighting it waits since now, and a copy that no row names any more is kept for a person (``clean_spool``)."""
    for of, statement in (
            ("intake", f"update arrivals set signature='' where {_NO_SIGNATURE}"),
            ("intake", f"update arrivals set due=?1 where due is null or {_NO_TIME.format('due')}"),
            *(("intake", f"update arrivals set {name}=null where {_NO_TIME.format(name)}") for name in ("seen", "unread")),
            ("intake", "update arrivals set attempts=0 where typeof(attempts)!='integer' or attempts<0"),
            ("intake", "update arrivals set done=0 where done is null or done not in (0,1,2)"),
            *(("intake", f"update watch_superseded set {name}=null where {_NO_TIME.format(name)}") for name in ("seen", "unread")),
            ("intake", f"update watch_superseded set at=?1 where at is null or {_NO_TIME.format('at')}"),
            ("run", f"""update snapshots set receivedAt=null where {_NO_TIME.format('receivedAt')}
                      and pid in (select id from photos where result is null)"""),
            *(("run", f"update input_activity set {name}=null where {_NO_TIME.format(name)}") for name in ("last_photo", "resumed"))):
        if of == part:
            db.execute(statement, (now,) if "?1" in statement else ())


def recover(root, run):
    ensure_activity(run)
    _readable(run, "run", clock(root).now())
    run.commit()


def recover_intake(root, journal):
    """Stored by ``watch_journal._agree``: until then nobody reads an intake that was only just made."""
    _readable(journal, "intake", clock(root).now())


def _still_readable(journal, now):
    """The same of the rows that wait, at each look: a value damaged while the watch runs ends no look either (Z78)."""
    wrong = " or ".join((_NO_SIGNATURE, "due is null", *(_NO_TIME.format(name) for name in ("due", "seen", "unread")),
                         "typeof(attempts)!='integer'", "attempts<0"))
    for row in journal.execute(f"select name from arrivals where done!=1 and ({wrong})").fetchall():
        journal.execute(f"""update arrivals set signature=case when {_NO_SIGNATURE} then '' else signature end,
            due=case when {_TIME.format('due')} then due else ?1 end,seen=case when {_TIME.format('seen')} then seen end,
            unread=case when {_TIME.format('unread')} then unread end,
            attempts=case when typeof(attempts)='integer' and attempts>=0 then attempts else 0 end where name=?2""", (now, row[0]))


def no_later_than_now(root, run, journal):
    """At a start: a stored time that lies in the future counts as now (the clock was put back while the service was off).
    ``_scan`` does the same with the end of a quiet time."""
    now = clock(root).now()
    _move_waits(root, journal, "intake")
    _move_waits(root, run, "run")
    for db, statement in (
            (journal, "update arrivals set seen=?1 where done!=1 and seen>?1"),
            (journal, "update arrivals set unread=?1 where done!=1 and unread>?1"),
            (journal, "update watch_superseded set seen=min(seen,?1),unread=min(unread,?1) where seen>?1 or unread>?1"),
            (run, "update snapshots set receivedAt=?1 where receivedAt>?1 and pid in (select id from photos where result is null)"),
            (run, "update input_activity set last_photo=min(last_photo,?1),resumed=min(resumed,?1) where last_photo>?1 or resumed>?1")):
        db.execute(statement, (now,))
        db.commit()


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
    cause: Literal["too_large", "no_space", "read_failed", "rewritten", "changed"] | None = None
    """Why the product had no copy of its own (watch_intake.secure), or ``changed``: the copy was no longer the photo when
    it was to be judged. None: noted by an earlier version."""


class ReplacedPhotos(BaseModel):
    """Published photos whose bytes were gone before the server had a copy of its own. Each is also counted as a re-check in
    the totals. A photo replaced between two folder scans is not seen, so this is a lower bound."""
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
# The file that the product secured has other bytes than it had then, or is gone. What lies there now is not the photo.
CHANGED = "secured_copy_changed"
WITHOUT_PHOTO = (REPLACED, REMOVED, STOPPED_WITHOUT_COPY, KEPT_UNUSED, CHANGED)
# Nobody said that the file was complete when it was read: a file that rested for its quiet time can be one whose sender paused.
# The model's word on it alone is no pass (``inspection.hold_pass``, ``pass_stops``).
NO_SIGNAL = "no_completion_signal"


def without_signal(recipe):
    """Did this inspection take its photos in by the way without a completion method (``settled``)? A way that cannot be read,
    or that this version does not know, says of no file that it was complete."""
    options = recipe.get("watch")
    if options is None and "watch" not in recipe:   # only a watch writes the name
        return False
    return not (isinstance(options, dict) and options.get("publication") in ("rename", "marker"))


# Where publication is atomic, every publication is secured here when it is first seen (watch_intake.secure) and read
# from here. The folder belongs to one run and is deleted with it.
SPOOL = ".spool"


_COPY = {"driftSeen": "text", "restore_hold": "integer", "seen": "real", "spool": "text", "digest": "text", "linked": "integer", "cause": "text", "unread": "real"}
PUBLICATION_TABLES = {
    "watch_replaced": """create table watch_replaced(pid integer primary key, name text not null, received real,
                         replaced real not null, cause text)""",
    "watch_superseded": """create table watch_superseded(id integer primary key, name text not null, signature text,
                           seen real, spool text, digest text, linked integer, cause text, reason text not null,
                           at real not null, unread real, restore_hold integer, driftSeen text, key text,
                           modified integer, checked integer, failure text)""",
    "watch_kept": "create table watch_kept(name text primary key, at real)",
}
# A row of the queue whose content nobody has any more.
LOST = f"spool is null and reason in ('{REPLACED}','{REMOVED}')"
ELSEWHERE = 2   # of ``arrivals.absent``: this intake never saw the file, the inspection says that it was handed over
COUNTED_UNKNOWN, SEEN_TWICE = 1, 2   # the bits of ``arrivals.unknown``
PUBLICATION_COLUMNS = {"arrivals": {**_COPY, "mark": "text", "returned": "integer", "absent": "integer",
                                    "access": "text", "key": "text", "keeping": "text", "ticket": "text", "whole": "text",
                                    "ends": "text", "unknown": "integer"},
                       "watch_superseded": {**_COPY, "key": "text", "modified": "integer", "checked": "integer", "failure": "text"}, "watch_replaced": {"cause": "text"}, "watch_skips": {"seen": "real", "total": "integer", "arrival": "text"},
                       # of the file of the intake alone (``watch_journal``)
                       "intake": {"given": "integer not null default 0", "unknown": "integer not null default 0"}}


def _ensure_publications(db):
    """``arrivals.done``: 0 waits, 1 is finished, 2 waits for a marker that was taken back. ``seen``: when the
    publication was first noted. ``spool``, ``digest``, ``linked``, ``cause``: its secured
    copy, or why there is none. ``unread``: when reading that copy first failed (``_waited_out``).
    ``driftSeen``: what the drift holds were at the look before the one that found the photo (``scan``).
    ``mark``: the completion mark under which the bytes were last compared (``marked``),
    null while there is none. ``returned``: the photo was admitted before, its mark came back and its bytes could not be
    read then; of a finished row: its file differs and was not compared yet (``_scan``). ``absent``: a complete scan did not find the file any more; it is compared by content when it is there
    again. ``ELSEWHERE``: so is one that only the inspection knows (``watch_journal._known_elsewhere``). ``keeping``: [name, digest, linked] of the copy that is being made. The row says so before there is a copy, so a
    service that ends in between finds it again (``_take_up``). ``access``: who may read the file (``access_of``), as the bytes were last compared. ``key``: the one its photo had
    in the queue of the intake. ``ticket``: the key that the waiting photo has from its first sight on (``_ticket``).
    ``whole``: without a completion method, the digest of the file at the last look if it was a whole photo then
    (``whole_digest``). ``ends``: what its first and last bytes were then (``grew``). ``unknown``: ``COUNTED_UNKNOWN``, it changed once in
    a way that can also be another photo and is counted in ``intake.unknown``; ``SEEN_TWICE``, it was whole at the last look, its
    file differs, and the look that found this has not compared the two yet.
    ``watch_superseded``: publications another one replaced, until they are recorded; in the file of the intake
    (``watch_journal``) every secured photo that waits to be judged. ``key`` names it there and in ``snapshots.arrival``
    or ``watch_skips.arrival`` once it was taken. ``checked``: its copy was read and decoded when it was secured.
    ``failure``: why it is no picture to judge.
    A finished row of ``arrivals`` whose name has a NUL and a ticket behind it stands for a photo that was handed over to the
    inspection and whose name another photo has by now (``handed_over``).
    ``watch_kept``: copies that no row names and that were not removed, because nothing proves that they are not needed
    (``_let_go``).
    ``watch_skips.seen``: the same first sighting, for a publication that was skipped as a repeat. ``total``: how many were
    skipped with this one (``_skipped``).

    Each table, column and index is looked at by itself: another change may have added some of them already. The photos that
    an earlier version left waiting in the intake get their tickets in the same transaction: nobody reads the new columns
    without them."""
    if not _missing_publications(db) and not _without_ticket(db):
        return
    own = not db.in_transaction
    if own:
        db.execute("begin immediate")
    for statement in _missing_publications(db):  # looked at again: another connection may have been first
        db.execute(statement)
    for name in _without_ticket(db):
        db.execute("update arrivals set ticket=? where name=?", (_ticket(db), name))
    if own:
        db.commit()


def _without_ticket(db):
    """The waiting photos of the intake that have no ticket yet. None in any other file."""
    if not db.execute("select 1 from sqlite_master where name='intake'").fetchone():
        return []
    if "ticket" not in {row[1] for row in db.execute("pragma table_info(arrivals)")}:
        return []
    return [row[0] for row in db.execute(
        "select name from arrivals where done!=1 and ticket is null order by coalesce(seen,due),name").fetchall()]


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
    if "kept_arrivals" not in names:
        missing.append("create index kept_arrivals on arrivals(name) where keeping is not null")
    return missing


def replaced_photos(db):
    if not db.execute("select 1 from sqlite_master where name='watch_replaced'").fetchone():
        return None
    def at(value):
        value = stored_values.moment(value)
        return None if value is None else datetime.fromtimestamp(value, timezone.utc).isoformat()
    recent = db.execute("""select r.name, received, replaced, cause, case when json_valid(result) then json_extract(result,'$.reason') end from watch_replaced r
                           join photos on photos.id=pid order by pid desc limit 5""").fetchall()
    return dict(count=db.execute("select count(*) from watch_replaced").fetchone()[0],
                recent=[dict(name=row[0], receivedAt=at(row[1]), replacedAt=at(row[2]), cause=row[3],
                             removed=row[4] == REMOVED) for row in recent])


def superseded(db):
    """Secured publications whose name another photo has taken and that still wait to be admitted."""
    if not db.execute("select 1 from sqlite_master where name='watch_superseded'").fetchone():
        return 0
    return db.execute("select count(*) from watch_superseded").fetchone()[0]


def waiting_counts(db, intake=None, *, late=0.):
    """What ``watch_progress`` tells: {seen, unsecured, unjudged, lost, lostUnknown, keptCopies, oldest}. ``intake``: ``watch_journal.snapshot``, read
    before ``db``. Without it (an inspection of an earlier version) everything stands in the file of the inspection. ``late``: by
    how much the times in ``db`` are too late since the clock went back (``_Clock``); ``intake`` says it for its own."""
    names = {row[0] for row in db.execute("select name from sqlite_master where type='table'")}
    if intake is None:
        columns = {row[1] for row in db.execute("pragma table_info(arrivals)")}
        spool, seen = ("spool", "seen") if {"spool", "seen"} <= columns else ("null", "null")
        unsecured, secured, oldest = db.execute(f"""select count(*)-count({spool}),count({spool}),
            min(case when done=0 and {_TIME.format(f"coalesce({seen},due)")} then coalesce({seen},due) end) from arrivals where done!=1""").fetchone()
        waiting, later = [], 0
        intake = dict(seen=None, unknown=None, kept=None, queue=[
            (None, lost, at) for lost, at in db.execute(f"select {LOST},seen from watch_superseded")]
            if "watch_superseded" in names else [])
    else:
        waiting = _not_taken(db, intake["waiting"])
        later = _later(db, intake["given"])
        secured = sum(bool(row[1]) for row in waiting)
        unsecured, oldest = len(waiting) - secured, min(filter(None, (stored_values.moment(row[2]) for row in waiting)), default=None)
    queue = _not_taken(db, intake["queue"])
    lost = sum(bool(gone) for _, gone, _ in queue)
    if "watch_replaced" in names:
        recorded, = db.execute("select count(*) from watch_replaced").fetchone()
    else:
        recorded = 0
    judged, since = db.execute(f"""select count(*),min(case when {_TIME.format('receivedAt')} then receivedAt end) from photos left join snapshots on pid=id
                                  where result is null""").fetchone()
    own, times = intake.get("late", 0.), (oldest, *(at for _, gone, at in queue if not gone))
    # A photo whose time cannot be read is counted, and says nothing about how long the oldest one waits.
    ages = [*(at - own for at in map(stored_values.moment, times) if at is not None),
            *([] if stored_values.moment(since) is None else [since - late])]
    return dict(seen=None if intake["seen"] is None else intake["seen"] + later, unsecured=unsecured, lost=lost + recorded,
                lostUnknown=intake["unknown"], keptCopies=intake["kept"],
                unjudged=secured + len(queue) - lost + judged,
                oldest=min(ages, default=None))


def _later(db, given):
    """How many photos stand in the inspection that the intake had not seen yet when it was read."""
    return sum(db.execute(f"select count(*) from {table} where arrival>? and arrival<'u'", (f"t{given:012d}~",)).fetchone()[0]
               for table in ("snapshots", "watch_skips")
               if "arrival" in {column[1] for column in db.execute(f"pragma table_info({table})")})


def _not_taken(db, queue):
    """The rows of ``watch_journal.snapshot`` that were not in the inspection yet when ``db`` was read."""
    keys = json.dumps([row[0] for row in queue if row[0]])
    taken = {row[0] for table in ("snapshots", "watch_skips")
             if "arrival" in {column[1] for column in db.execute(f"pragma table_info({table})")}
             for row in db.execute(f"select arrival from {table} where arrival in (select value from json_each(?))", (keys,))}
    return [row for row in queue if row[0] is None or row[0] not in taken]


def queue_length(db, intake):
    return sum(not withdrawn for *_, withdrawn in _not_taken(db, intake["waiting"])) + len(_not_taken(db, intake["queue"]))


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
    if not row["signature"]:   # it could not be read (``_readable``): the copy it has is a photo of its own
        return bool(row["spool"])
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


def _ticket(db):
    """The name of one photo from the first look to its record. The number in it says which photos an earlier reading of the
    intake did not know (``waiting_counts``)."""
    if db.execute(f"update intake set given=given+1 where {watch_journal.GIVEN}").rowcount == 0:
        # The number cannot be read or has no successor (Z71): on from the highest one that a row still names.
        there = db.execute("""select max(number) from (select cast(substr(ticket,2,12) as integer) number from arrivals
            where ticket glob ?1 union all select cast(substr(key,2,12) as integer) from arrivals where key glob ?1
            union all select cast(substr(key,2,12) as integer) from watch_superseded where key glob ?1)""",
                           ("t" + "[0-9]" * 12 + "-*",)).fetchone()[0]
        db.execute("update intake set given=?", ((there or 0) + 1,))
    return f"t{db.execute('select given from intake').fetchone()[0]:012d}-{uuid.uuid4().hex}"


def _enqueue(db, name, row, reason, now, quiet, **secured):
    """One received photo in the queue. ``secured``: what the reading of its copy found, in place of what ``row`` says."""
    value = dict(spool=row["spool"], digest=row["digest"], linked=row["linked"], cause=row["cause"], checked=None,
                 failure=None) | secured
    signed, key = json.loads(row["signature"]) if row["signature"] else None, row["ticket"] or uuid.uuid4().hex
    db.execute("""insert into watch_superseded(name,signature,seen,spool,digest,linked,cause,reason,at,unread,restore_hold,driftSeen,
                  key,modified,checked,failure) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
               (name, row["signature"], _waiting_since(row, quiet), value["spool"], value["digest"], value["linked"],
                value["cause"], reason, now, row["unread"], row["restore_hold"], row["driftSeen"], key,
                signed and signed[3], value["checked"], value["failure"]))
    return key


def _supersede(db, name, row, reason, now, quiet, **secured):
    """The photo of ``row`` is no longer in the folder. It keeps its own place in the queue, with or without a copy."""
    _enqueue(db, name, row, reason, now, quiet, **secured)
    db.execute("update arrivals set done=1,signature='',spool=null,returned=null,unread=null where name=?", (name,))


def _gone_before_secured(row, sig, quiet):
    """Without a completion method nobody has a copy before the quiet time is over. Is the photo that waited under this name
    gone, or is it still being written? Another file is another photo. So is a change that came after a whole photo had been
    quiet for its whole time. A file that no look found whole stays one waiting photo from its first sight on, however often it
    is written again and however far apart the looks are: its age says when it takes too long. Whether a whole photo is gone,
    its bytes say (``_another_photo``); of any other file nobody can tell (``_cannot_tell``)."""
    earlier = json.loads(row["signature"])
    return tuple(earlier[:2]) != tuple(sig[:2]) or bool(row["whole"]) and sig[3] - earlier[3] >= quiet * 1e9


def _another_photo(row, sig, digest_now):
    """A whole photo stood under this name at the last look, and nobody has a copy of it. Is it gone? It is while its bytes are
    not the first ones of the file any more. ``digest_now(first)``: of so many first bytes. When they cannot be read, a file
    of the same size and time is taken for the same photo, and any other for another one."""
    if not row["whole"]:
        return False
    earlier = json.loads(row["signature"])
    there = digest_now(earlier[2])
    return not _same_photo(earlier, sig) if there is None else there != row["whole"]


def _cannot_tell(row, sig, grew):
    """The file under this name was not known to be whole at the last look and has other bytes now. Is it still being written,
    or did another photo take its place? Only one that grew behind the bytes it had is surely the first.
    ``grew(size, ends)``: did it?"""
    if not row["signature"]:   # what stood here could not be read (``_readable``)
        return True
    earlier = json.loads(row["signature"])
    return not row["whole"] and not _same_photo(earlier, sig) and not grew(earlier[2], row["ends"])


def _keep(root, db, name, data, digest, source, where):
    """The bytes of a secured photo under a name of their own. Its row names the copy first (``_take_up``). After an error the
    copy is removed only when ``source()``, opened again, still begins with its bytes: else it can be the last one, whole or in
    part, and the next look takes it up by its digest or keeps it for a person."""
    kept = uuid.uuid4().hex
    target = root / SPOOL / kept
    db.execute("update arrivals set keeping=? where name=?", (json.dumps([kept, digest, 0]), name))
    _unless_paused(db)
    db.commit()
    try:
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(data)
    except OSError:
        if proof := _proven(root, kept, where, source):
            _let_go(root, db, kept, proof)
        raise
    return kept


def _kept(raw):
    """``arrivals.keeping``: (name of the copy, digest of its bytes or None, is it a link), or None where it names no copy. A copy that is
    named is taken up whatever the last item is: its bytes are compared with the digest all the same (Z72)."""
    try:
        name, digest, linked = json.loads(raw)
    except (ValueError, TypeError):
        return None
    if not isinstance(name, str) or not re.fullmatch("[0-9a-f]{32}", name) or digest is not None and not stored_values.sha256(digest):
        return None
    # A link has no digest yet: its file is known by its signature, so that one is asked when nobody knows whether it is a link.
    return name, digest, linked if type(linked) in (int, bool) and linked in (0, 1) else int(digest is None)


def _take_up(root, db, options, byte_limit, before_commit, count):
    """The copies that were being made when a look or the service ended. One that holds the bytes its row names is the photo,
    whatever became of the file in the folder. Any other is a part of a copy: the folder says what became of the photo."""
    now = time.time()
    for row in db.execute("select * from arrivals where keeping is not null").fetchall():
        if not (kept := _kept(row["keeping"])):   # no copy is named: one that is there is kept for a person (``clean_spool``)
            db.execute("update arrivals set keeping=null where name=?", (row["name"],))
            before_commit(db)
            db.commit()
            continue
        spool, digest, linked = kept
        photo, failure, whole, proof = None, None, True, None
        try:
            photo = _read_secured(root, dict(row, spool=spool, digest=digest, linked=linked), byte_limit)
        except UndecodablePhoto as exc:
            photo, failure = exc.photo, exc.reason
        except (ApiV2Error, FileNotFoundError, FileChanged) as exc:
            whole = False
            if isinstance(exc, ApiV2Error):
                proof = DERIVED
                db.execute("update arrivals set done=1,spool=null,returned=null where name=?", (row["name"],))
                count(-1)
        except (OSError, ValueError):
            pass   # it is there and cannot be read now, or it is too large: whoever reads it next says so
        replaced = spool
        if not whole:
            db.execute("update arrivals set keeping=null where name=?", (row["name"],))
        elif options["publication"] == "settled":
            key = _enqueue(db, row["name"], row, REPLACED, now, options["quietSeconds"], spool=spool, digest=digest, linked=0,
                           checked=int(photo is not None), failure=failure)
            _name_taken(db, row["name"], row)
            db.execute("""update arrivals set done=1,previous_digest=?,key=?,keeping=null,spool=null,returned=null,unread=null
                          where name=?""", (digest, key, row["name"]))
            replaced = None
        else:
            db.execute("update arrivals set spool=?,digest=?,linked=?,keeping=null where name=?",
                       (spool, digest, linked, row["name"]))
            replaced = row["spool"]
            proof = _proven(root, replaced, f"queue:{spool}", lambda: _open_copy(root, spool))
        before_commit(db)
        db.commit()
        _let_go(root, db, replaced, proof)


def _read_secured(root, row, byte_limit):
    """The secured photo. Raises FileChanged when these are not the bytes that were published."""
    fd = os.open(root / SPOOL, os.O_RDONLY | os.O_DIRECTORY)
    try:
        info = os.stat(row["spool"], dir_fd=fd, follow_symlinks=False)
        if row["linked"] and row["signature"] and not _same_photo(signature(info), json.loads(row["signature"])):
            raise FileChanged  # a link shares its bytes with the folder, and they were written again
        if "checked" in row.keys() and row["checked"]:   # its own copy, decoded when it was secured
            with os.fdopen(os.open(row["spool"], os.O_RDONLY | os.O_NOFOLLOW, dir_fd=fd), "rb") as stream:
                data = stream.read()
            if hashlib.sha256(data).hexdigest() != row["digest"]:
                raise FileChanged
            return Snapshot(data, row["digest"])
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


def _leave_copy(root, db, row, now, record_skip, before_commit, close, unwritten=None):
    """Record a photo of ``watch_superseded`` as not inspected and leave its copy where it is (``KEPT_UNUSED``)."""
    _admit(root, db, row["name"], None, None, KEPT_UNUSED, row["seen"], now, record_skip, row, before_commit, kept=row["spool"])
    close()
    _log_kept(root, row["name"], row["spool"], unwritten)


@dataclass(frozen=True)
class Proof:
    """Why a copy may go: the ``digest`` of its bytes as they were read for this, and ``where`` the same bytes were read as well,
    or were judged: ``folder``, ``queue:<name>``, ``photo:<number>``, ``verdict:<number>``. A size, a time or a name in a
    list is none."""
    digest: str
    where: str


# The two copies that go without one.
DERIVED = Proof("", "derived")       # a picture that the product itself derived: it is no input and never becomes one
OTHER_NAME = Proof("", "other name")   # a hard link: the file keeps its other name, and no byte of it goes


def _open_copy(root, spool):
    return os.fdopen(os.open(root / SPOOL / spool, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb")


def _proven(root, spool, where, source):
    """The proof that ``source()``, a file opened now, begins with the bytes that this copy has now, or None. It is the same
    photo then, or the copy is a part of it."""
    if not spool:
        return None
    try:
        with _open_copy(root, spool) as copy:
            digest, size = hashlib.file_digest(copy, "sha256").hexdigest(), copy.tell()
        with source() as other:
            there = other.read(size)
    except OSError:
        return None
    return Proof(digest, where) if len(there) == size and hashlib.sha256(there).hexdigest() == digest else None


def _let_go(root, db, spool, proof=None):
    """The only end of a copy (THE RULE OF REMOVAL). The product wrote it under this name, and it is removed with a ``proof``: its
    bytes stand elsewhere, or a verdict on them is stored. So is a link while the file itself still has its other name. In
    every other case it stays, and the status counts it (``watch_kept``). Of a link that went: what the attributes of the
    photo are afterwards. That moves its change time, and any later move of it is somebody else's."""
    if not spool:
        return None
    if proof is None and _has_other_name(root, spool):
        proof = OTHER_NAME
    path = root / SPOOL / spool
    if proof is None:
        try:
            path.lstat()
        except FileNotFoundError:
            return None
        except OSError:
            pass
        _note_kept(root, db, [spool])
        return None
    try:
        with _open_copy(root, spool) as stream:
            path.unlink(missing_ok=True)
            return json.dumps(signature(os.fstat(stream.fileno())))  # of this very file, whatever has its name now
    except OSError:
        path.unlink(missing_ok=True)
        return None


def _has_other_name(root, spool):
    try:
        return (root / SPOOL / spool).lstat().st_nlink > 1
    except OSError:
        return False


def _held(root, journal, digest):
    """``_stands``, asked by a look: where in the queue does a copy with these bytes wait, or where has the inspection them? "":
    nowhere. A name in the queue says nothing, its copy is read. None: the file of the inspection is being written, and the
    look does not wait for it."""
    for spool, in journal.execute("select spool from watch_superseded where digest=? and spool is not null", (digest,)).fetchall():
        if _digest_of(root / SPOOL / spool) == digest:
            return f"queue:{spool}"
    try:
        with closing(sqlite3.connect((root / "run.sqlite").resolve().as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
            return _stands(root, db, digest)
    except sqlite3.OperationalError:
        return None


def _note_kept(root, db, names):
    db.executemany("insert or ignore into watch_kept(name,at) values(?,?)", [(name, time.time()) for name in names])
    db.commit()
    log.warning("%s copies in %s belong to no photo that could be confirmed. They stay until the inspection is deleted: %s",
                len(names), root / SPOOL, ", ".join(sorted(names)[:20]))


def _stands(root, db, digest):
    """Where the inspection has a good copy of these bytes, or a verdict on them. "": nowhere."""
    for pid, judged in db.execute("""select pid,result is not null from snapshots join photos on photos.id=pid
                                     where digest=?""", (digest,)).fetchall():
        if judged:
            return f"verdict:{pid}"
        if _digest_of(root / str(pid)) == digest:
            return f"photo:{pid}"
    return ""


def _taken(root, db, digest):
    """The proof that a copy with this digest is needless, because the inspection has its bytes (``_stands``)."""
    where = digest and _stands(root, db, digest)
    return Proof(digest, where) if where else None


def _digest_of(path):
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()
    except OSError:
        return None


def clean_spool(root, db, journal=None, *, ended=False):
    """Remove the copies that neither a waiting publication nor a record names, and that are needless: the product wrote them
    (``_let_go``), and the inspection has their bytes or a verdict on them. Any other file stays and is noted (``watch_kept``).
    The folder itself goes only when the inspection has ``ended``: a look may be about to write into it.

    Listed before the rows are read, and the rows are read with their file reserved: a row stands before its copy is made, so
    a copy that a look makes meanwhile is either not in the list or named by a row.

    A folder that cannot be tidied now says nothing about the inspection: it is left as it is."""
    folder, queue = root / SPOOL, db if journal is None else journal
    try:
        try:
            folder.lstat()
            exists = True
        except FileNotFoundError:
            exists = False   # nothing is kept in it any more
            root.lstat()     # and not because the inspection cannot be seen now
        if exists and (folder.is_symlink() or not folder.is_dir()):
            return
        there = {path.name for path in folder.iterdir()} if exists else set()
        kept, noted = set(), set()
        with _reserved(queue):
            tables = {row[0] for row in queue.execute("select name from sqlite_master")}
            if "watch_superseded" in tables:
                kept = {row[0] for row in queue.execute("""select spool from arrivals where done!=1 and spool is not null
                    union all select case when json_valid(keeping) then json_extract(keeping,'$[0]') end from arrivals where keeping is not null
                    union all select spool from watch_superseded where spool is not null""")}
            if "watch_kept" in tables:
                noted = {row[0] for row in queue.execute("select name from watch_kept")}
        # after the queue: a photo is recorded before its row there ends
        kept |= {row[0] for row in db.execute("""select json_extract(result,'$.keptFile') from snapshots
                                                 join photos on photos.id=pid where digest is null and json_valid(result)
                                                 and json_extract(result,'$.keptFile') is not null""")}
        unknown = []
        for name in sorted(there - kept - noted):
            digest = _digest_of(folder / name) if re.fullmatch("[0-9a-f]{32}", name) else None
            if proof := _taken(root, db, digest):
                _let_go(root, queue, name, proof)
            else:
                unknown.append(name)
        if unknown and "watch_kept" in tables:
            _note_kept(root, queue, unknown)
        if gone := noted - there:   # somebody took them away
            queue.executemany("delete from watch_kept where name=?", [(name,) for name in gone])
            queue.commit()
        if ended and exists and not any(folder.iterdir()):
            folder.rmdir()
    except (OSError, sqlite3.OperationalError) as exc:
        log.warning("The kept copies of the inspection %s could not be tidied: %s", root.name, type(exc).__name__)


@contextmanager
def _reserved(db):
    """Nobody else writes into this file meanwhile."""
    if db.in_transaction:
        yield
        return
    db.execute("begin immediate")
    try:
        yield
    finally:
        db.rollback()


class CopyChanged(Exception):
    code, kept = CHANGED, None


class Unconfirmed(Exception):
    """Nothing says which bytes the photo had when it was secured. ``kept``: the name of its file among the kept copies."""
    code = KEPT_UNUSED

    def __init__(self, kept):
        super().__init__(KEPT_UNUSED)
        self.kept = kept


def secured_bytes(root, pid, digest, *, watched=True):
    """The photo ``pid`` of the inspection, which has the digest that was taken when it was secured. Other bytes are put
    aside: no record takes them for the photo. Whether that works changes nothing about the answer.

    ``watched``: a photo of a watch always has its digest. Without it there is nothing to check, and nothing is judged."""
    path = root / str(pid)
    if digest is None and watched:
        raise Unconfirmed(_put_aside(path))
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        if digest is None:
            raise
        raise CopyChanged from None
    if digest is not None and hashlib.sha256(data).hexdigest() != digest:
        aside, number = path.with_name(f"{pid}.changed"), 1
        while os.path.lexists(aside):
            number += 1
            aside = path.with_name(f"{pid}.changed-{number}")
        try:
            os.replace(path, aside)
        except OSError as exc:
            log.error("The file %s has other bytes than the photo that was secured and could not be moved: %s. It is not "
                      "used", path, type(exc).__name__)
        raise CopyChanged
    return data


def _put_aside(path):
    name = uuid.uuid4().hex
    try:
        (path.parent / SPOOL).mkdir(exist_ok=True)
        os.replace(path, path.parent / SPOOL / name)
        return name
    except OSError as exc:
        log.error("The photo %s has no digest to check it by and could not be put aside: %s", path, type(exc).__name__)
        return None


def give_up(db, pid, name, received, now):
    """The secured file of this photo changed: it is counted as lost, and a photo with its bytes is no repeat of it."""
    db.execute("update snapshots set digest=null where pid=?", (pid,))
    db.execute("insert or replace into watch_replaced(pid,name,received,replaced,cause) values(?,?,?,?,'changed')",
               (pid, name, received, now))


def _pending_twin(root, db, digest, now, before_commit):
    """A photo of the inspection with these bytes that has no verdict yet: is its file still good? A bad one is recorded
    as lost here, so that these bytes are its next photo and no repeat."""
    row = db.execute("""select pid,name,receivedAt from snapshots join photos on photos.id=pid
                        where digest=? and result is null""", (digest,)).fetchone()
    if row is None or _digest_of(root / str(row["pid"])) == digest:
        return
    try:
        secured_bytes(root, row["pid"], digest)
    except CopyChanged as exc:
        db.execute("update photos set result=? where id=?", (json.dumps(dict(
            verdict="REVIEW", processingError=exc.code, reason=exc.code, receivedAt=row["receivedAt"])), row["pid"]))
        give_up(db, row["pid"], row["name"], row["receivedAt"], now)
        watch_progress.finished(db, row["receivedAt"], now)   # its wait ends here, and nothing else would tell how long it was
        before_commit(db)
        db.commit()


def _needless_after(root, db, row):
    """The photo of this row was recorded, and the service ended before its copy was let go: ``(may it be asked about, proof)``.
    A copy that the record itself names (``keptFile``) is left alone."""
    found = db.execute("""select digest,case when json_valid(result) then json_extract(result,'$.keptFile') end from snapshots join photos on photos.id=pid
                          where arrival=?""", (row["key"],)).fetchone()
    if found is None:
        found = db.execute("""select digest,null from snapshots where pid=(select original_pid from watch_skips where arrival=?)""",
                           (row["key"],)).fetchone()
    if found and row["spool"] and found[1] == row["spool"]:
        return False, None
    digest = found and found[0]
    return True, _taken(root, db, digest) if digest and row["spool"] and _digest_of(root / SPOOL / row["spool"]) == digest else None


def _already_taken(db, key):
    return db.execute("select 1 from snapshots where arrival=? union all select 1 from watch_skips where arrival=?",
                      (key, key)).fetchone() is not None


def _admit_superseded(root, db, now, byte_limit, may_admit, record_skip, before_commit, *, without_copy=False, taken_in_hold=None,
                      journal=None, portion=None):
    """Inspect every photo of the queue, oldest first; record those without a copy as not inspected.
    One whose copy cannot be read at the moment waits for the next round and holds up none behind it (``_waited_out``).

    ``without_copy``: record a photo also when it cannot be written, instead of raising. Its kept copy stays.
    ``journal``: the queue stands there (``watch_journal``). ``portion``: at most so many now. Returns how many were taken."""
    queue, taken = db if journal is None else journal, 0
    order = "id" if journal is None else "seen,modified,id"
    # More than one portion is looked at, because photos whose copy cannot be read now are passed over.
    for row in queue.execute(f"select * from watch_superseded order by {order} limit ?",
                             (-1 if portion is None else portion + 200,)).fetchall():
        if portion is not None and taken >= portion or may_admit is not None and not may_admit():
            break
        if journal is not None and _already_taken(db, row["key"]):   # the service ended before the row was deleted
            ours, proof = _needless_after(root, db, row)
            _drop(journal, row)
            if ours:
                _let_go(root, journal, row["spool"], proof)
            continue

        def close(row=row):
            """The record of this photo and the end of its wait. In one transaction where they stand in one file."""
            if journal is None:
                _drop(db, row, commit=False)
            else:
                name_it(row["key"])
            if not db.execute("select 1 from photos where result is null and id=(select max(pid) from snapshots) and id>?",
                              (last,)).fetchone():   # nothing judges it: its wait ends here
                watch_progress.finished(db, row["seen"], now)
            before_commit(db)
            db.commit()
            if journal is not None:
                _drop(journal, row)

        def name_it(key):
            if not db.execute("update snapshots set arrival=? where pid=(select max(pid) from snapshots) and pid>?",
                              (key, last)).rowcount:
                db.execute("update watch_skips set arrival=? where id=(select max(id) from watch_skips)", (key,))

        last = db.execute("select coalesce(max(pid),0) from snapshots").fetchone()[0]
        photo, failure = None, row["failure"]
        cause, reason = row["cause"], row["reason"]
        if row["spool"]:
            try:
                photo = _read_secured(root, row, byte_limit)
            except UndecodablePhoto as exc:
                photo, failure = exc.photo, exc.reason
            except ApiV2Error:
                # a derived file is never an inspection input
                if journal is None:
                    _drop(db, row, commit=False)
                    before_commit(db)
                    db.commit()
                else:
                    journal.execute("update intake set seen=seen-1")
                    journal.execute("update arrivals set key=null where key=?", (row["key"],))   # no record will name it
                    _drop(journal, row, recorded=False)
                _let_go(root, queue, row["spool"], DERIVED)
                continue
            except FileChanged:
                cause, failure = "rewritten", None
                if row["checked"]:
                    cause, reason = "changed", CHANGED
            except (OSError, ValueError) as exc:
                cause, failure = "read_failed", None
                if row["checked"] and isinstance(exc, FileNotFoundError):
                    cause, reason = "changed", CHANGED
                if _says_nothing(exc):
                    if _waited_out(queue, "watch_superseded", "id", row, now, before_commit):
                        _leave_copy(root, db, row, now, record_skip, before_commit, close)
                        taken += 1
                    continue
        if photo is not None:
            _pending_twin(root, db, photo.digest, now, before_commit)   # this copy goes only when the first one is good
        if photo is not None or failure:
            try:
                _admit(root, db, row["name"], photo and photo.data, photo and photo.digest, failure, row["seen"], now, record_skip,
                       row, before_commit, taken_in_hold=taken_in_hold)
            except OSError as exc:
                db.rollback()
                if not without_copy:
                    raise
                _leave_copy(root, db, row, now, record_skip, before_commit, close, exc)
                taken += 1
                continue
        else:
            if reason not in (REPLACED, REMOVED, STOPPED_WITHOUT_COPY, CHANGED):
                reason = REPLACED   # it was secured, and its copy has other bytes or none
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
        close()
        _let_go(root, queue, row["spool"], photo and _taken(root, db, photo.digest))
        taken += 1
    return taken


def _drop(queue, row, commit=True, *, recorded=True):
    """``recorded``: the inspection has this photo now. ``commit`` False: the queue stands in the file of the inspection."""
    queue.execute("delete from watch_superseded where id=?", (row["id"],))
    if commit:
        if recorded:
            _hand_over(queue, row["name"], row["key"], row["seen"])
        queue.commit()


def _hand_over(journal, name, key, seen):
    """The intake keeps the name, the time and the ticket of every photo that it handed over, also when another photo has its
    name by now: an inspection that comes back from an older copy does not know it, and it must not disappear
    (``watch_journal._agree``)."""
    own = journal.execute("select key from arrivals where name=?", (name,)).fetchone()
    if key is None or own is not None and own[0] == key:
        return
    journal.execute("""insert or ignore into arrivals(name,signature,due,attempts,done,key,seen) values(?,'',?,0,1,?,?)""",
                    (f"{name}\0{key}", seen, key, seen))


def handed_over(name):
    """The name of the photo that such a row stands for."""
    return name.split("\0", 1)[0]


def _name_taken(journal, name, row):
    """Another photo has the name of the finished ``row`` now."""
    if row is not None and row["key"] and not journal.execute(
            "select 1 from watch_superseded where key=?", (row["key"],)).fetchone():   # else ``_drop`` hands it over
        journal.execute("update arrivals set key=null where name=? and key=?", (name, row["key"]))
        _hand_over(journal, name, row["key"], row["due"] if row["seen"] is None else row["seen"])


def admit_stopped(root, db, options, byte_limit, record_skip, *, without_copy=False, journal=None):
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
    now, queue = clock(root).now(), db if journal is None else journal
    _move_waits(root, db, "run")
    if journal is not None:
        _move_waits(root, journal, "intake")
    _take_up(root, queue, options, byte_limit, lambda db: None,
             lambda number: journal is not None and journal.execute("update intake set seen=seen+?", (number,)))
    _still_readable(queue, now)
    for row in queue.execute("select * from arrivals where done!=1 order by coalesce(seen,due),name").fetchall():
        if _received(row, options["publication"]):
            _supersede(queue, row["name"], row, STOPPED_WITHOUT_COPY, now, options["quietSeconds"])
    queue.commit()
    _admit_superseded(root, db, now, byte_limit, None, record_skip, lambda db: None, without_copy=without_copy, journal=journal)


def _came(row, taken_in_hold):
    """What the drift holds were when the photo of this waiting row came, as ``snapshots`` keeps it. ``null``: not known, or
    the photo was taken in a hold and delivered after it."""
    if taken_in_hold is not None and row["signature"] and taken_in_hold(json.loads(row["signature"])[3] / 1e9):
        return "null"
    return row["driftSeen"] or "null"


def _free_photo(root, db):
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
    return number


def _new_photo(root, db, name, result, number=None):
    return db.execute("insert into photos(id,name,result) values(?,?,?)",
                      (_free_photo(root, db) if number is None else number, name, result)).lastrowid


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
    copy that gave no photo, by its name in the folder of the copies (``KEPT_UNUSED``).

    The file is written before the inspection is reserved for the row, so that nobody waits for a whole photo. Only the
    worker of the inspection gives numbers, so the number stays free meanwhile."""
    number = None
    if data is not None and not db.execute("select 1 from snapshots where digest=?", (digest,)).fetchone():
        number = _free_photo(root, db)
        try:
            (root / str(number)).write_bytes(data)
        except OSError:
            (root / str(number)).unlink(missing_ok=True)  # not a part of it: the number is free again
            raise
    if not _frame(root, db, name, digest, seen, now, record_skip):
        try:
            before_commit(db)  # _frame holds the write lock: a pause is seen here or comes after the photo
        except Paused:
            if number is not None:
                (root / str(number)).unlink(missing_ok=True)
            raise
        result = failure and json.dumps(dict(verdict="REVIEW", processingError=failure, reason=failure,
                                             **(dict(receivedAt=seen, keptFile=kept) if kept else {})))
        pid = _new_photo(root, db, name, result, number)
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
    ended = getattr(db, "ended", None)   # of a look whose worker is gone (``watch_journal.Journal``)
    if ended is not None and ended.is_set() or db.execute("select paused from watch_state").fetchone()[0]:
        db.rollback()
        raise Paused


def ensure_seen(db):
    """What the drift holds were at the last complete look at the folder (``name`` ""). For a file that is
    found and not yet taken in it stands in its waiting row (``_ensure_publications``)."""
    columns = {column[1] for column in db.execute("pragma table_info(snapshots)")}
    for name in ("driftSeen", "arrival"):
        if name in columns:
            continue
        db.execute(f"alter table snapshots add column {name} text")
    db.execute("create index if not exists taken_arrivals on snapshots(arrival) where arrival is not null")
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
            return stored_values.count(row[0])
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
         check=None, lying=0, arrival=None, first=None, taken_in_hold=None, journal=None, admit=True, portion=None,
         looking=nullcontext(), floor=0, came=None):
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
    - That a finished file differs from its row is stored before it is read or compared (``returned`` of a finished row): when
      the service ends there and the file is gone at the next look, a photo was seen and is lost.
    - Bytes that cannot be read then are not the ones that were admitted: the file gets a waiting row of its own. Only a
      change of its permissions explains a moved change time without another photo.
    - A scan that could not read a folder has seen nothing there and says nothing about what is missing.

    A photo has been seen when its sender said that it is complete: by a mark, by the rename, or without a completion
    method by the end of its quiet time (``_received``); there a file that changes is one that is still written.
    There a photo that another file replaced, or that left the folder, before its quiet time was over was seen and is gone:
    3 (``_gone_before_secured``). So was one that a look found whole and the next look found with other bytes
    (``_another_photo``). Of one that no look could find whole nobody can say whether another photo replaced it or it was
    still being written: those are counted by themselves (``_cannot_tell``). A file that got another name is no loss.
    Outside the rule stay a file that came and went between two scans, one that was written again in place under the
    rename method, one that was deleted and made again under the same file number before its copy was made, and two
    unreadable files in a row that differ in nothing but their permissions.

    ``journal``: the file of the intake (``watch_journal``). The look writes there alone and only secures: a photo whose time
    is over goes into the queue with its own copy. ``admit``: afterwards up to ``portion`` photos of the queue are taken
    into the inspection. ``looking``: held during the look and not while photos are taken. ``floor``: ``restored_passes.floor``.
    ``came(n)``: so many photos were seen for the first time. Returns how many photos were taken.

    ``check`` refuses an open folder that must not be read, whatever is mounted below the input.

    ``arrival``: what the drift holds are, read before this call (``drift_watch.arrival``). A photo found now can have come at
    any moment since the last complete look, so its own arrival is what that look read (``first``, the start of the watch,
    before any look). It stands in the row of the photo and goes with it (``driftSeen``). ``taken_in_hold(modified)`` marks a
    photo of a hold that was delivered after it."""
    if journal is not None:
        ended = None
        try:
            with looking:
                scan_folder(root, journal, folder, options, suffixes, byte_limit, dir_fd, check, lying, arrival, first, floor, came)
        except (Paused, ApiV2Error) as exc:
            ended = exc   # what was secured before still gets its record
        taken = 0
        if admit:
            taken = admit_portion(root, db, journal, byte_limit, may_admit, record_skip, portion, taken_in_hold,
                                  in_pause=isinstance(ended, Paused))
        if ended is not None:
            raise ended
        return taken
    released = []
    try:
        _scan(root, db, folder, options, suffixes, byte_limit, dir_fd, may_admit, record_skip, check, lying, released,
              arrival, first, taken_in_hold)
    except Paused:
        # These photos were committed before the pause. Their links are already gone.
        _released(db, released)
        raise


def scan_folder(root, journal, folder, options, suffixes, byte_limit, dir_fd, check, lying, arrival, first, floor, came):
    released = []
    try:
        _scan(root, journal, folder, options, suffixes, byte_limit, dir_fd, None, None, check, lying, released, arrival, first,
              None, floor=floor, came=came or (lambda count: None))
    except Paused:
        if not journal.ended or not journal.ended.is_set():
            _released(journal, released)
        raise


def admit_portion(root, db, journal, byte_limit, may_admit, record_skip, portion, taken_in_hold, *, in_pause=False):
    """Take the oldest photos of the queue into the inspection. ``in_pause``: they were secured before a pause that came
    during the look."""
    ensure_activity(db)
    ensure_seen(db)
    _ensure_frames(db)
    _ensure_publications(db)
    now = clock(root).now()
    _move_waits(root, db, "run")
    return _admit_superseded(root, db, now, byte_limit, may_admit, record_skip,
                             (lambda db: None) if in_pause else _unless_paused, taken_in_hold=taken_in_hold,
                             journal=journal, portion=portion)


def _released(db, released):
    if released:
        db.executemany("update arrivals set signature=? where name=? and done=1 and signature!=''", released)
        db.commit()


def _scan(root, db, folder, options, suffixes, byte_limit, dir_fd, may_admit, record_skip, check, lying, released,
          arrival, first, taken_in_hold, *, floor=None, came=None):
    queued = came is not None   # ``db`` is the file of the intake: nothing is taken into the inspection here
    if not queued:
        ensure_activity(db)
        ensure_seen(db)
        _ensure_frames(db)
        _ensure_publications(db)

    def count(number):
        if queued:
            db.execute("update intake set seen=seen+?", (number,))
            counted.append(number)

    def stored():
        _unless_paused(db)
        db.commit()
        if counted:   # the pace counts photos: one that got another name was counted under both and is taken off once
            came(sum(counted))
            counted.clear()

    counted = []
    now = clock(root).now()
    if queued:
        _move_waits(root, db, "intake")
    _take_up(root, db, options, byte_limit, _unless_paused, count)
    if counted:
        stored()
    last = _arrival_seen(db, "")
    before = last or first   # a file found now came at some moment since that look
    quiet = options["quietSeconds"]
    if db.execute("select 1 from arrivals where done!=1 and due>? limit 1", (now + quiet,)).fetchone():
        db.execute("update arrivals set due=?1 where done!=1 and due>?1", (now + quiet,))
        stored()
    # ``floor`` None: no query for a listing without a new arrival
    missing = {r["name"] for r in db.execute("""select name from arrivals where done=0
                                                union all select name from arrivals where done=2""")}
    finished, comparing = {}, set()
    for r in db.execute("""select name,signature,returned from arrivals
                           where done=1 and absent is null and signature!=''"""):
        finished[r["name"]] = r["signature"]
        if r["returned"]:   # the last look ended before it could say whether this is another photo
            comparing.add(r["name"])
    present, there = set(finished), {}
    _still_readable(db, now)
    publication = options["publication"]
    uses_markers = publication == "marker"
    atomic = publication != "settled"
    waiting = 0
    inspected = []  # what photos inspected before look like now, written together: one mark may cover thousands
    incomplete = held = False

    def scan_error(_):
        nonlocal incomplete
        incomplete = True

    def queue(relative, row, data, digest, failure, kept, source, where):
        """The photo is secured: it waits with a copy of its own for the worker, whatever happens in the folder."""
        own = kept
        if data is not None:
            own = row["spool"] if row["spool"] and not row["linked"] and row["digest"] == digest else _keep(
                root, db, relative, data, digest, source, where)
        reason = REPLACED if own else failure
        key = _enqueue(db, relative, row, reason, now, quiet, spool=own, digest=digest,
                       linked=0 if data is not None else row["linked"],
                       checked=int(data is not None), failure=None if kept else failure)
        _name_taken(db, relative, row)
        db.execute("update arrivals set done=1,previous_digest=?,key=?,keeping=null,spool=null,returned=null,unread=null where name=?",
                   (digest, key, relative))
        _unless_paused(db)   # its row names the copy already: after the pause it is taken up
        db.commit()
        return own

    def receive(relative, row, read, source=None):
        """Read a photo that is due and admit it. A failed read is tried again after another quiet time. ``source``: opens the
        file in the folder that was read. None: the secured copy was."""
        nonlocal held
        if held:
            return

        def discard(proof=None):
            attributes = _let_go(root, db, row["spool"], proof)
            if row["linked"] and attributes:
                released.append((attributes, relative))

        def unchanged(photo):
            """The mark came back over the photo that was admitted before: it is no other one while that one is still there. None:
            nobody can tell now."""
            if not row["returned"] or photo.digest != row["previous_digest"]:
                return False
            if not (there := _held(root, db, photo.digest) if queued else _stands(root, db, photo.digest)):
                return None if there is None else False
            db.execute("update arrivals set done=1,returned=null,spool=null where name=?", (relative,))
            count(-1)
            stored()
            discard(Proof(photo.digest, there))
            return True

        failure = data = digest = kept = None
        try:
            arrived = read()
            if unchanged(arrived) is not False:
                return
            data, digest = arrived.data, arrived.digest
        except ApiV2Error:
            # A derived file stays in the source folder and never becomes an inspection snapshot.
            db.execute("update arrivals set done=1,spool=null,returned=null where name=?", (relative,))
            count(-1)
            stored()
            discard(DERIVED)
            return
        except (FileNotFoundError, FileChanged):
            if row["spool"]:
                # The secured copy itself is gone, was written again through its link, or came back from a backup as another
                # file: nothing says that it is the photo. A link is one more name of the file in the folder.
                db.execute("update arrivals set spool=null,digest=null,linked=null,cause='rewritten' where name=?", (relative,))
                _unless_paused(db)
                db.commit()
                _let_go(root, db, row["spool"])
            return
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
            if isinstance(exc, UndecodablePhoto) and unchanged(exc.photo) is not False:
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
        if queued:
            own = queue(relative, row, data, digest, failure, kept, source or (lambda: _open_copy(root, row["spool"])),
                        "folder" if source else f"queue:{row['spool']}")
            if own != row["spool"]:
                discard(own and _proven(root, row["spool"], f"queue:{own}", lambda: _open_copy(root, own)))
            return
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
            discard(_taken(root, db, digest))

    if not queued:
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
            encoded = json.dumps(sig)
            there[sig[:2]] = relative
            if not uses_markers and finished.get(relative) == encoded:
                continue   # nothing happened to it since it was finished
            access = access_of(info)
            row = db.execute("select * from arrivals where name=?", (relative,)).fetchone()
            mark = marked(fd, name, info) if uses_markers else None
            published = not uses_markers or mark is not None
            if _republished(row, sig, publication,
                            lambda row: digest_now(fd, name, sig, byte_limit, first=json.loads(row["signature"])[2])
                            == row["digest"]):
                _supersede(db, relative, row, REPLACED, now, quiet)
                if not published:   # else its successor is stored with it below
                    _unless_paused(db)
                    db.commit()
                row = db.execute("select * from arrivals where name=?", (relative,)).fetchone()
            if not published:
                # Removing a marker after intake does not make the original a new file.
                # Never snapshot, start a quiet timer or refresh input activity here.
                if not (row and row["signature"] and _same_photo(json.loads(row["signature"]), sig)):
                    waiting += 1
                elif row["done"] != 1 and row["spool"]:
                    # It was published and secured. Taking the marker away, which is also how a camera begins to write the
                    # next photo of this name, changes nothing for this one.
                    missing.discard(relative)
                    if row["done"]:
                        db.execute("update arrivals set done=0 where name=?", (relative,))
                        stored()
                    if now >= row["due"]:
                        receive(relative, row, lambda row=row: _read_secured(root, row, byte_limit))
                elif row["done"] != 1:
                    # Published, but the server has no copy: it waits for a marker again, and its wait goes on.
                    waiting += 1
                    missing.discard(relative)
                    if not row["done"]:
                        db.execute("update arrivals set done=2,mark=null where name=?", (relative,))
                        _unless_paused(db)
                        db.commit()
                elif row["mark"] is not None:
                    inspected.append((row["signature"], None, row["access"], row["absent"], row["returned"], relative))
                continue
            missing.discard(relative)
            if row and row["done"] == 1 and row["absent"] == ELSEWHERE and row["previous_digest"]:
                there_now = digest_now(fd, name, sig, byte_limit)
                if there_now is None and not opens(fd, name):
                    continue   # nobody may read it at the moment: compared as soon as somebody may
                if there_now == row["previous_digest"]:   # the photo that was handed over: seen once, and inspected
                    db.execute("update arrivals set signature=?,mark=?,access=?,absent=null where name=?",
                               (encoded, mark, access, relative))
                    stored()
                    continue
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
                    if done and not row["returned"] and opens(fd, name):
                        # On record before it is compared. ``due``: since when, a finished row has no other use for it.
                        db.execute("update arrivals set returned=1,due=? where name=?", (now, relative))
                        stored()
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
                        inspected.append((encoded, mark, access, None, None, relative))
                    elif encoded != row["signature"] or back:
                        db.execute("update arrivals set signature=?,mark=?,access=?,absent=null where name=?",
                                   (encoded, mark, access, relative))
                        _unless_paused(db)
                        db.commit()
                elif atomic and not done:
                    _supersede(db, relative, row, REPLACED, now, quiet)   # stored with its successor below
                    row = db.execute("select * from arrivals where name=?", (relative,)).fetchone()
            if (changed and not atomic and row and not row["done"] and row["whole"] and not (row["unknown"] or 0) & SEEN_TWICE
                    and not (row["access"] not in (None, access) and _same_photo(json.loads(row["signature"]), sig))):
                # A whole photo stood here, and its file is not the same now. On record before it is compared: when the service
                # ends here and the file is gone at the next look, two were seen and are lost.
                db.execute("update arrivals set unknown=coalesce(unknown,0)|? where name=?", (SEEN_TWICE, relative))
                stored()
                row = db.execute("select * from arrivals where name=?", (relative,)).fetchone()
            read_now = {}   # {so many first bytes: their digest}, so that no look reads a file twice

            def first_bytes(size):
                if (found := digest_now(fd, name, sig, byte_limit, first=size)) is not None:
                    read_now[size] = found
                    return found
                with suppress(OSError):   # it changed after it was listed: the bytes it has now say as well whether the photo is there
                    return digest_now(fd, name, signature(os.stat(name, dir_fd=fd, follow_symlinks=False)), byte_limit, first=size)

            if (changed and not atomic and row and not row["done"] and not row["returned"] and row["signature"]
                    and (_gone_before_secured(row, sig, quiet)
                         or _another_photo(row, sig, first_bytes))):
                _supersede(db, relative, row, REPLACED, now, quiet, cause="rewritten")   # stored with its successor below
                row = db.execute("select * from arrivals where name=?", (relative,)).fetchone()
            if changed:
                # The same file that grew (rename) is still the photo that was seen first.
                growing = atomic and row and not row["done"]
                # The same photo keeps the time it was first seen; ``due`` says when it changed last.
                seen = _waiting_since(row, quiet) if row and not row["done"] else now
                if row and not row["done"] and row["returned"] and not atomic:
                    returned = returned or row["previous_digest"]  # it was received, and is still only one file
                if floor is None:
                    floor = restored_passes.floor(db) if _with_ledger(db) else 0
                # A hard link changes the camera file's ctime. Even the next inspection must see it as old.
                hold = lying is None or info.st_ctime_ns <= lying or bool(growing and _waiting_before_restore(row, floor))
                uncounted = [1] if not row or row["done"] else []
                ticket = [row["ticket"] if row and not row["done"] else None]
                whole = ends = None
                unknown = (row["unknown"] or 0) & COUNTED_UNKNOWN or None if row and not row["done"] else None

                def store(spool=None, digest=None, linked=None, cause=None, keeping=None):
                    if queued and not ticket[0]:
                        ticket[0] = _ticket(db)
                    db.execute("""insert or replace into
                                  arrivals(name,signature,due,attempts,done,previous_digest,seen,spool,digest,linked,cause,
                                  mark,returned,access,restore_hold,driftSeen,key,keeping,ticket,whole,ends,unknown)
                                  values(?,?,?,0,0,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                               (relative, encoded, now + quiet, returned or (row["previous_digest"] if row else None), seen,
                                spool, digest, linked, cause, mark, returned and 1, access, 1 if hold else -floor,
                                # A file still being written came when it was first found.
                                row["driftSeen"] if row and not row["done"] else json.dumps(before),
                                # With ``returned`` it may still be the photo that was handed over.
                                row["key"] if row and returned else None, keeping, ticket[0],
                                whole, ends, unknown))
                    if uncounted:
                        if queued and row and not returned:
                            _name_taken(db, relative, row)
                        count(uncounted.pop())
                    stored()

                if not row or row["done"]:
                    store()   # before anything is read: what leaves the folder from here on was seen
                if atomic:
                    made = []

                    def note(*copy):
                        made.append(copy[0])
                        store(keeping=json.dumps(copy))

                    copied = secure(root / SPOOL, fd, name, sig, byte_limit, link=not uses_markers and not hold, note=note)
                    store(*copied)
                    for other in {*made} - {copied[0]}:
                        _let_go(root, db, other, _proven(root, other, "folder", lambda: open_now(fd, name)))
                    if growing:
                        _let_go(root, db, row["spool"], copied[0] and _proven(
                            root, row["spool"], f"queue:{copied[0]}", lambda: _open_copy(root, copied[0])))
                    continue
                whole, ends = whole_digest(fd, name, sig, byte_limit, read_now.get(sig[2]))
                if queued and row and not row["done"] and not unknown and _cannot_tell(
                        row, sig, lambda size, ends: grew(fd, name, sig, size, ends)):
                    unknown = COUNTED_UNKNOWN
                    db.execute("update intake set unknown=unknown+1")   # stored with the row below
                store()
                continue
            if row["done"] or now < row["due"]:
                continue
            if row["spool"]:
                receive(relative, row, lambda row=row: _read_secured(root, row, byte_limit))
            else:
                receive(relative, row, lambda: snapshot(fd, name, sig, byte_limit), lambda: open_now(fd, name))
    if not incomplete:
        # Noted before anything else happens to them: whatever comes back under these names is compared by content.
        # One that was being compared is noted below with the photo it stands for, or the next look would not know of it.
        if gone := sorted(missing | present - comparing):
            db.executemany("update arrivals set absent=1,done=case done when 2 then 0 else done end where name=?",
                           [(name,) for name in gone])
            _unless_paused(db)
            db.commit()
        for name in sorted(comparing & present):
            row = db.execute("select * from arrivals where name=?", (name,)).fetchone()
            if there.get(tuple(json.loads(row["signature"])[:2]), name) != name:
                db.execute("update arrivals set returned=null,absent=1 where name=?", (name,))   # counted under its other name
            else:
                count(1)
                _supersede(db, name, dict(row, ticket=_ticket(db) if queued else None, seen=row["due"], spool=None, digest=None,
                                          linked=None, unread=None), REMOVED, now, quiet, cause="rewritten")
            stored()
        for name in sorted(missing):
            row = db.execute("select * from arrivals where name=?", (name,)).fetchone()
            if row["done"] == 1:
                continue
            twice = (row["unknown"] or 0) & SEEN_TWICE   # the last look ended while it compared a second photo with this one
            if row["spool"]:
                # Published and secured, then taken out of the folder: it is inspected all the same.
                if now >= row["due"]:
                    receive(name, row, lambda row=row: _read_secured(root, row, byte_limit))
            elif _received(row, publication):
                _supersede(db, name, row, REMOVED, now, quiet)
                _unless_paused(db)
                db.commit()
            elif not twice and row["signature"] and there.get(tuple(json.loads(row["signature"])[:2]), name) != name:
                other = there[tuple(json.loads(row["signature"])[:2])]
                db.execute("update arrivals set seen=?1,driftSeen=?2 where name=?3 and done!=1 and coalesce(seen,due)>?1",
                           (_waiting_since(row, quiet), row["driftSeen"], other))   # it waits since its first name
                db.execute("update arrivals set done=1,signature='' where name=?", (name,))
                count(-1)   # the same file under another name, where it was counted again
                stored()
            else:
                _supersede(db, name, row, REMOVED, now, quiet, cause="rewritten")
                if twice and there.get(tuple(json.loads(row["signature"])[:2]), name) == name:   # else it has a row of its own
                    count(1)
                    _enqueue(db, name, dict(row, ticket=_ticket(db) if queued else None, signature=None, seen=now), REMOVED, now,
                             quiet, cause="rewritten")
                stored()
    if not queued:
        _admit_superseded(root, db, now, byte_limit, may_admit, record_skip, _unless_paused, taken_in_hold=taken_in_hold)
    if inspected:
        db.executemany("""update arrivals set signature=?,mark=?,access=?,absent=?,returned=? where name=? and signature!=''""",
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
