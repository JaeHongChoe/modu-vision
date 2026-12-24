"""After a restore the server raises nothing to a pass by itself (ruling of 2026-12-24).

A result of a sorting inspection counts as a pass here (``releases``): the server does not know which class lets a part go
on at a site.

The original server can have told a person's reject after the backup, and nobody can see that here. So every record of the
restored backup is marked (``mark``), and as long as its mark stands a notice that says pass leaves only as the pass that
waited in the backup, under the number and the revision it had (``decision_records._waited_pass``). Every other pass is
held: not sent, given no new revision, and named in the operation overview (``listed``). Only what a person decides or
agrees to on this server ends that, for as long as they stand by it (``waits``). The mark itself is never removed, and no
timer, setting or start ends it. A record that is no pass any more is told as ever and leaves the list.

A live inspection of the backup that a person starts again goes on under its number, and the original server can have given
its next photo numbers to other parts. So photos that arrive get numbers far above those of the backup (``first_photo``).

A file that the original server judged after the backup can still lie in the input folder, or be copied there, and arrives
here as a new photo. So whatever lies in a folder when this server first looks into it for an inspection of the project waits
for a person (``lying``, ``wait_for_a_person``), once for each folder. The first look keeps the latest change time
(``st_ctime``) it finds there. A later one, or another inspection of the same folder, knows by it what lay there. Both times
are set by the machine that holds the folder, so no clock is compared with another. A file that was copied, renamed or changed
there later counts as new, and a photo that is uploaded or sent by the line lies in no folder.

Beside the marks stands the lowest revision that a new notice gets (``floor``): the clock of this server can be behind the
one the original server numbered its last notices with."""
from __future__ import annotations

import json
import logging
import os
import sqlite3
import time
from contextlib import closing
from typing import Literal

from pydantic import BaseModel

from . import history_entries, record_recovery, verdicts

HELD = "restored_pass_held"   # in the delivery record, and the reason in the overview
MESSAGE = ("복원 전의 사진이나 복원 뒤 첫 검사 때 입력 폴더에 있던 사진 {:,}건이 합격이나 분류 결과로 읽히지만 통보를 보류했습니다. "
           "백업 뒤에 원래 서버가 이 부품을 불합격이나 다른 종류로 통보했을 수 있습니다. 사진을 사람이 다시 판정하면 그 판정을 통보합니다.")
AHEAD = 48 * 3600 * 1000   # milliseconds between the restore and the revisions of its first notices
PHOTOS_AHEAD = 10_000_000   # photo numbers between the last one of an inspection in the backup and its first one after the restore
SHOWN = 20


class RestoredPass(BaseModel):
    decisionId: str
    name: str | None = None


class RestoredPasses(BaseModel):
    """복원 전의 사진과 복원 뒤 첫 검사 때 입력 폴더에 있던 사진 가운데 합격이나 분류 결과로 읽히지만 통보를 보류한 것. 사람이 다시 판정하면 목록에서 빠진다."""
    count: int
    reason: Literal["restored_pass_held"] = "restored_pass_held"
    message: str
    items: list[RestoredPass]


def schema(db, place="mes"):
    # ``said``: what people had said of the record in the backup (``_words``). ``held``: a pass of it is held back.
    # ``agreed``: a second person agreed to it since the restore, which the record itself does not say (``agreement``).
    db.execute(f"""create table if not exists {place}.restored_records(id text primary key, said text not null,
                   held integer not null default 0, agreed integer not null default 0)""")
    db.execute(f"create table if not exists {place}.restored_revision(id integer primary key check(id=1), floor integer not null)")
    db.execute(f"create table if not exists {place}.restored_runs(id text primary key, first integer not null)")
    # ``inode``: the file number of the folder and the number of its file system (``lying``).
    db.execute(f"""create table if not exists {place}.restored_folders(
        folder text not null, inode text not null, latest integer not null, primary key(folder, inode))""")


# ---------------------------------------------------------------- the restore (``team_restore``)

def mark(db, runs):
    """Mark every record of a restored ledger, which is ``main`` here, and set the lowest revision. ``runs``: the receipts of
    the project's inspections. Every photo of them is marked: one that has no readable record is written again from there, and
    one that waited for the model can have been judged by the original server since, and rejected by a person. Of an
    inspection whose file raises an error halfway, what was read before it is marked."""
    schema(db, "main")
    db.execute("delete from restored_records")
    db.execute("delete from restored_folders")
    for identifier, body in db.execute("select id,body from decisions").fetchall():
        _add(db, identifier, _words((record_recovery.readable(body) or {}).get("overrideHistory")))
    for path in runs:
        photos, said = [], {}
        try:
            with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as run:
                for row in run.execute("select id from photos order by id"):
                    photos.append(row)
                # A decision of an earlier version has no row of its own. It gets one, with this person and time, with the
                # next act on the photo (``photo_history.carried_row``).
                for pid, actor, at in run.execute("select id,reviewer,reviewedAt from photos where decision is not null"):
                    said.setdefault(pid, set()).add((actor, at))
                if run.execute("select 1 from sqlite_master where type='table' and name='decisions'").fetchone():
                    for pid, actor, at in run.execute("select pid,actor,at from decisions"):
                        said.setdefault(pid, set()).add((actor, at))
        except sqlite3.DatabaseError as exc:
            logging.getLogger(__name__).warning("The inspection %s was read up to photo %s only (%s)", path.parent.name,
                                                photos[-1][0] if photos else 0, type(exc).__name__)
        for pid, in photos:
            _add(db, f"{path.parent.name}-{pid}", said.get(pid, set()))
        # (A backup of a restored server on which no photo arrived yet: this one goes on above the numbers of that one.)
        earlier = db.execute("select first from restored_runs where id=?", (path.parent.name,)).fetchone()
        db.execute("insert or replace into restored_runs values(?,?)", (path.parent.name, PHOTOS_AHEAD + max(
            [1, *(pid + 1 for pid, in photos), *(earlier or ())])))
    numbered = db.execute("select 1 from sqlite_master where name='decision_revisions'").fetchone()
    highest = db.execute("select max(revision) from decision_revisions").fetchone()[0] if numbered else None
    before = db.execute("select floor from restored_revision").fetchone()
    lowest = max(int(time.time() * 1000), highest or 0, before[0] if before else 0) + AHEAD
    db.execute("insert or replace into restored_revision values(1,?)", (lowest,))
    return lowest


def _add(db, identifier, said):
    row = db.execute("select said from restored_records where id=?", (identifier,)).fetchone()
    said = said | {tuple(word) for word in json.loads(row[0])} if row else said
    db.execute("insert or replace into restored_records(id,said) values(?,?)", (identifier, json.dumps(sorted(said, key=str))))


def _words(history):
    """Who said something of the record, and when: enough to know an entry of its history again. (Nobody asks here whether the
    entry counts: whatever stood in the backup is no word of this server.)"""
    return {(entry["actor"], entry["at"]) for entry in history if isinstance(entry, dict) and isinstance(entry.get("actor"), str)
            and isinstance(entry.get("at"), str)} if isinstance(history, list) else set()


def _decided(record):
    """Who decided, agreed or settled on this record, and when, as far as nobody took it back. Which entries count says the
    one reader (``history_entries``). What a start writes for a reject nobody can place names nobody, and is no decision."""
    history = record.get("overrideHistory")
    if record.get("source") == "api":
        def taken(entry, place):
            return history_entries.of_line(entry, place)
    else:
        def taken(entry, place):
            return history_entries.accepted(entry, place, photo=record.get("rowId"), graded=history_entries.graded(record))
    acts = [(entry, entry["act"]) for place, entry in enumerate(history if isinstance(history, list) else [], 1)
            if taken(entry, place) and "act" in entry]
    undone = [act.get("target") for _, act in acts if act["kind"] == verdicts.UNDO]
    return {(entry["actor"], entry["at"]) for entry, act in acts if entry["revision"] not in undone
            and act["kind"] in (verdicts.DECIDE, verdicts.AGREE, verdicts.SETTLE)
            and history_entries.says(entry["actor"]) and history_entries.timed(entry["at"])}


# ---------------------------------------------------------------- the running server

def releases(verdict):
    """Can this verdict let the part go on: a pass, or the class of a sorting inspection (``sorting_result``)?"""
    return verdict in ("합격", "OK") or isinstance(verdict, str) and verdict.startswith("분류 · ")


def floor(db):
    row = db.execute("select floor from mes.restored_revision").fetchone()
    return row[0] if row else 0


def first_photo(db, run):
    """The lowest number for a photo that arrives in this inspection now."""
    row = db.execute("select first from mes.restored_runs where id=?", (run,)).fetchone()
    return row[0] if row else 1


def folder_key(fd):
    """What tells this input folder from another one under the same name (``lying``)."""
    return f"{os.fstat(fd).st_ino}-{os.fstatvfs(fd).f_fsid}"


def lying(db, folder, fd):
    """The latest change time (nanoseconds) among what lay in this input folder when the project first looked into it after its
    restore: a file up to it lay there. 0: the project was never restored. None: a part of the folder cannot be read, so nobody
    knows, and the next look is the first one.

    Another folder under the same name is a new one, and so is another volume mounted at the same place: the key is the file
    number and the number of the file system (``f_fsid``, 0 where it gives none), because the top folder of every volume has
    the same file number. Two things the key cannot see. Some file systems take their number from the device: another volume
    under a device number that was used before gets the answer of the first. Some shares get another number at every mount:
    a restored project then holds what lies in the folder at the first look after each mount.

    A running watch asks in every round. The folder is walked only when its key is new, or when the last walk failed."""
    if not floor(db):
        return 0
    key = folder, folder_key(fd)
    row = db.execute("select latest from mes.restored_folders where folder=? and inode=?", key).fetchone()
    if row:
        return row[0]
    latest = 0

    def unreadable(error):
        raise error

    try:
        for _, _, names, inner in os.fwalk(".", dir_fd=fd, follow_symlinks=False, onerror=unreadable):
            latest = max(latest, os.fstat(inner).st_ctime_ns)
            for name in names:
                try:
                    latest = max(latest, os.stat(name, dir_fd=inner, follow_symlinks=False).st_ctime_ns)
                except FileNotFoundError:
                    continue
    except OSError:
        return None
    db.execute("insert or ignore into mes.restored_folders values(?,?,?)", (*key, latest))
    db.commit()
    return latest


def wait_for_a_person(db, run, numbers):
    """These photos come from files that lay in the folder at the first look: a person decides before a pass is told."""
    db.executemany("insert or ignore into mes.restored_records(id,said) values(?,'[]')", ((f"{run}-{pid}",) for pid in numbers))


def waits(db, identifier, body):
    """Does this record wait for a person before a pass of it is told? Not while a decision, an agreement or a settlement
    stands that the backup did not have. Asked each time and never stored, because its author can take it back. An undo, a
    disagreement, an answer to a region and a decision repeated from another record are none: what they leave standing was
    said before the backup, or not of this record."""
    row = db.execute("select said,agreed from mes.restored_records where id=?", (identifier,)).fetchone()
    if row is None or row[1]:
        return False
    return not _decided(record_recovery.readable(body) or {}) - {tuple(word) for word in json.loads(row[0])}


def marked(db, identifier):
    return db.execute("select 1 from mes.restored_records where id=?", (identifier,)).fetchone() is not None


def agreement(db, identifier, agreed):
    """A second person's agreement to the decision of an inspected photo is stored (``agreed``), or none stands. It is kept
    with the project's settings, so the record does not say it (``decision_records.agreement_stored``, ``announce``)."""
    db.execute("update mes.restored_records set agreed=? where id=?", (int(agreed), identifier))


def hold(db, identifier):
    """Keep a pass of this record back, if it waits for a person (``waits``). ``notice_follow`` looks at the record from now
    on, so that it is told, and leaves the list, when it is no pass any more."""
    row = db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()
    if not waits(db, identifier, row and row[0]):
        return False
    db.execute("update mes.restored_records set held=1 where id=?", (identifier,))
    db.execute("insert or ignore into mes.notice_told(id,verdict,sure) values(?,'재검',0)", (identifier,))
    return True


def held(db, identifier):
    return db.execute("select 1 from mes.restored_records where id=? and held=1", (identifier,)).fetchone() is not None


def let_go(db, identifier):
    """The record reads no pass any more, or a person decided it: it leaves the list, and its mark stays."""
    db.execute("update mes.restored_records set held=0 where id=?", (identifier,))


def listed(db):
    """For the operation overview, or None. Without a receiver there is nothing to hold back."""
    if not db.execute("select 1 from mes.hook").fetchone():
        return None
    count, = db.execute("select count(*) from mes.restored_records where held=1").fetchone()
    return dict(count=count, message=MESSAGE.format(count), items=[
        dict(decisionId=identifier, name=name if isinstance(name, str) else None) for identifier, name in db.execute(
            """select r.id,json_extract(case when json_valid(d.body) then d.body end,'$.name')
               from mes.restored_records r left join mes.decisions d using(id)
               where r.held=1 order by d.at desc,r.id limit ?""", (SHOWN,))]) if count else None
