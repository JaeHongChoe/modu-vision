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

A copy in a pass folder says pass as well. So every copy of such a record goes where a re-check goes, by the same question
(``holds_copy``), but for the files that lay in a pass folder when the backup was made and have not left it since
(``follow_copies``). The pages go on showing the verdict.

Beside the marks stands the lowest revision that a new notice gets (``floor``): the clock of this server can be behind the
one the original server numbered its last notices with."""
from __future__ import annotations

from contextlib import closing
import json
import os
import sqlite3
from typing import Literal

from pydantic import BaseModel

from backend.restore_notices import count_on as count_on, follow_copies as follow_copies, mark as mark, schema as schema
from . import history_entries, record_recovery, verdicts

HELD = "restored_pass_held"   # in the delivery record, and the reason in the overview
MESSAGE = ("복원 전의 사진이나 복원 뒤 첫 검사 때 입력 폴더에 있던 사진 {:,}건이 합격이나 분류 결과로 읽히지만 통보를 보류했습니다. "
           "백업 뒤에 원래 서버가 이 부품을 불합격이나 다른 종류로 통보했을 수 있습니다. 사진을 사람이 다시 판정하면 그 판정을 통보합니다.")
# The same in a project without an address: nothing is told there, and the copies are what is held.
WITHOUT_ADDRESS = (
    "복원 전의 사진이나 복원 뒤 첫 검사 때 입력 폴더에 있던 사진 {:,}건이 합격이나 분류 결과로 읽히지만 확인을 기다립니다. "
    "이 프로젝트에는 통보 주소가 없어 판정을 통보하지 않으며, 이 사진을 판정별로 복사하면 재검 폴더에 넣습니다. "
    "백업 뒤에 원래 서버에서 이 부품을 불합격이나 다른 종류로 판정했을 수 있습니다. 사진을 사람이 다시 판정하면 합격의 사본은 그 판정을 따릅니다. 분류 결과는 판정한 뒤 다시 복사하십시오.")
SHOWN = 20


class RestoredPass(BaseModel):
    decisionId: str
    name: str | None = None
    line: bool = False
    run: str | None = None
    photoId: int | None = None


class RestoredPasses(BaseModel):
    """복원 전의 사진과 복원 뒤 첫 검사 때 입력 폴더에 있던 사진 가운데 합격이나 분류 결과로 읽히지만 통보나 판정별 사본을 보류한 것. 사람이 다시 판정하면 목록에서 빠진다."""
    count: int
    reason: Literal["restored_pass_held"] = "restored_pass_held"
    message: str
    items: list[RestoredPass]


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


def holds_copy(db, identifier, snapshot=None):
    """Does a copy of this record's pass stay out of the folder of that verdict? The rule of the notices (``waits``), for
    every copy that follows a verdict (``copy_verdict``, ``live_copies.verdict_now``): a machine that reads the folder is told
    a pass by the file. ``snapshot``: the file that is there already, as ``mes.copy_files`` names it (None: one that is about
    to be made). One that lay in a pass folder when the backup was made stays: nobody has to judge the passes of years again
    because of a restore. Once it has left that folder on this server it is a copy like any other. No page and no count asks this: the photo keeps the verdict it shows."""
    if not marked(db, identifier) or snapshot is not None and db.execute(
            "select 1 from mes.restored_copies where id=? and snapshot=?", (identifier, snapshot)).fetchone():
        return False
    row = db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()
    return waits(db, identifier, row and row[0])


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


def listed(db, targets=None):
    """Collect candidate targets here. Look into the inspections only after closing the ledger."""
    message = MESSAGE if db.execute("select 1 from mes.hook").fetchone() else WITHOUT_ADDRESS
    count, = db.execute("select count(*) from mes.restored_records where held=1").fetchone()
    if not count:
        return None
    items = []
    for identifier, body in db.execute(
            """select r.id,d.body from mes.restored_records r left join mes.decisions d using(id)
               where r.held=1 order by d.at is null,d.at,r.id limit ?""", (SHOWN,)):
        record = record_recovery.readable(body) or {}
        name, source = record.get("name"), record.get("source")
        item = dict(decisionId=identifier, name=name if isinstance(name, str) else None, line=source == "api")
        items.append(item)
        run, pid = record.get("runId"), record.get("rowId")
        if (targets is not None and source in ("run", "watch") and isinstance(run, str)
                and type(pid) is int and 0 < pid <= 2**53 - 1 and identifier == f"{run}-{pid}"):
            targets.setdefault(run, {})[pid] = item
    return dict(count=count, message=message.format(count), items=items)


def link_photos(project, archives, targets):
    """An absent inspection, receipt or original leaves the held decision visible without a link."""
    from . import inspection, read_form, store
    from .errors import ApiV2Error

    for run, items in targets.items():
        try:
            root = inspection.receipt(project, run, archives=archives, read_only=True)
            if (root / "run.sqlite").is_symlink():
                continue
            inspection.registered_job(project, run)
            with closing(read_form.open_file(root / "run.sqlite", timeout=0).seal()) as db:
                marks = ",".join("?" for _ in items)
                for pid, in db.execute(f"select id from photos where id in ({marks})", tuple(items)):
                    path = root / str(pid)
                    if not path.is_symlink() and store.file_there(path):
                        items[pid].update(run=run, photoId=pid)
        except (ApiV2Error, OSError, sqlite3.Error, ValueError):
            continue
