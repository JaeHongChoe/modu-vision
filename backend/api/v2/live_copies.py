"""The folder of a copied photo is an exit: it follows the current verdict of its record, in both directions.

A watch copies each photo into the folder of its verdict, and a finished inspection is copied into such folders on
request (``inspection.sorted_copy``). Whatever reads the pass folder treats every file there as a pass. So:

- the pass folder contains only files whose record is a pass now (``pass_stops`` is asked, as at every exit),
- a file whose record is a reject is in the reject folder, any other in the review folder,
- every copied photo is in one folder.

THE STORED LIST (``mes.copy_files``) has one row for every file, written BEFORE the file becomes visible
(``plan``): its name, the folder it is put in, and ``published`` once that is known to have happened. A stop in between
leaves a row that a start, or the next change of the photo, compares with what is there (``unfinished``): what is there
is a copy like any other, what is not there was never one. Later the row says in which folder the file lies (``label``).
``mes.export_copy_started``, the per-verdict copies whose publication is not confirmed, is read from it.

THE RECEIPT in the inspection (``main.export_copies`` for a per-verdict copy, ``main.snapshots`` for a watch) says the same
of its own files: where each was put, and where it lies after a move. It is for a ledger that was lost, or an older one
that was put back: a decision on the photo finds the file by its receipt then (``_copies``).

A CHANGE of a verdict queues the files it concerns in the transaction that makes it (``take_back``: a decision, a
region, a returned photo, the same picture rejected elsewhere; the second person's answer and the setting of the second
check through the same call). The queue (``mes.live_copy_returns``) says only that a file
has to be compared with its record: where it belongs is read when it is moved, never stored as an order, so that a
restart, or a further change in between, ends in the right folder. ``compare`` finds by itself what no action announced
(a condition of ``pass_stops`` that began or ended): the whole list at each start, and in the follow-up loop every file
whose record says pass, a person's as well as the model's, because something outside the record can decide about each.

OUT OF THE PASS FOLDER FIRST. When passes end, their files leave the pass folder before anything else is done for them
(``_leave``): all of them, by renames, from a plan that is on the disk once for the whole set. They are compared with their
photos and recorded afterwards, in groups (``_record_left``).

INTO THE PASS FOLDER a file goes only while nobody can change the answer: the verdict is read and the file renamed in
one step under the project lock and the write locks of the inspection and the ledger (rule C5), for at most
``LOCKED_SECONDS``. So it is for the first publication (``StagedCopy.publish``, ``show``) and for a move. Its bytes are
those of the photo that was judged (``_unfit``), and it replaces no file. A withdrawal first tries the rename under the
existing reservation, without opening either database again. After the commit the mover checks the receipts. A folder
that stops answering leaves its own copies on record as waiting until the server can move them.

A MOVE THAT WAITS is carried out only when the file lies where the list says. While the record says pass, a file in another
folder than that (a decision that was lost with a newer store may have put it there) is not moved: it is a finding
(``ELSEWHERE``), the list says from then on where the file lies, and only a person who confirms the photo again brings it back.
What the server itself took out of the pass folder while the ledger could not be read is no such file: its receipt says so
(``BY_RECEIPT``), and the list takes the folder from there.

A pass that is taken back while its file is no longer in the pass folder was taken by something downstream: the part
may have moved on, so that is recorded, shown in the operation status and sent as a notification. It stays shown until
the project's manager or an administrator acknowledges it with a note: the part itself has to be found, and that is a
person's finding. A file gone from another folder is recorded and nothing more; it is not made again. A pass that is gone
while its record is still a pass was taken as it should be, and is no finding.

THE PASS FOLDER IS FOR PEOPLE. A folder can refuse a withdrawal. The decision still stands, a warning accompanies
the answer and the server tries again in the short round until the file is out. A device that takes files by itself has to
ask the server first, and nothing here does that.

WHAT CANNOT BE TOLD is not done, not gone and not nothing to do; it stays on record and a person sees it:

- A file is looked for in the folder it was put in, never in whatever has that folder's name or path now. The list and
  the receipt name the registration, the output folder itself and the verdict folder itself (``identity``). While another
  folder is connected in its place the file waits and nobody can record it as dealt with (``PLACE_CHANGED``); when an
  earlier version recorded too little to ever decide it, a person looks (``PLACE_UNKNOWN``). Into the pass folder a file
  goes only in the folder it was put in. In the pass folder of another folder a file with the bytes of the photo is taken
  out into the folder of its verdict beside it, any other stays (``FOREIGN``); the copy itself stays due.
- Nothing new is put into an output folder that is not the registered one: its mark says so (``inspection_folders.MARK``).
- A file with the name of a copy and OTHER BYTES than the photo that was judged leaves the pass folder with the verdict all the
  same: whoever reads that folder reads names. It gets a name that says where it came from, never goes back by itself and is
  never deleted, a person is told where it lies (``REPLACED``), and the copy counts as not found. Where the bytes of the photo
  are not on record, or the folder may not be the one of the copy, nothing is concluded.
- THE COPY OF ANOTHER RECORD is never taken for this one (``_of_another``). A watch copy has the numbers of its inspection and
  photo in its name. The folder of a per-verdict copy is named with its second only: when somebody takes it away whole, a later
  copy can get the same name in that second. The file there follows its own record, and the copy that was taken away is missing.
- Whatever could not be read, looked into or compared stays due, is asked again in each round, and is shown until it is
  done (``open_questions``).
- The registration of an output folder can be released. The server may not open the folder then: a pass that was taken
  back stays in the pass folder until a person takes the file out (``RELEASED``), and is shown until someone answerable
  for the project records that. Registering the same folder again lets the server take it out itself.
- A PASS IS PUT INTO A PASS FOLDER AT MOST ONCE. A plan with neither its staged file nor its copy may have been carried
  out, and the file taken by the next process: that photo is not copied again (``UNCLEAR``, ``_settle_plan``), because a
  second pass file can release a part that nobody inspected. A copy planned for another folder is made again.
- A move is on record when the drive has it. Only a file system that cannot flush a folder is passed over.
- A start compares what really lies in the folders with the list (``look``): an older list that was put back does not
  know of the moves made after it.

A copy of an earlier version has no row in the list. It is not looked for at an upgrade; when the verdict of its photo
changes it is found by its receipt in the inspection and follows from then on. An upgrade step that returns stored
passes to review takes their copies out of the pass folder in the step that holds them, and counts them separately for
the operation status.
"""
from __future__ import annotations

import ctypes
import errno
import uuid
import json
import logging
import os
import re
import shutil
import sqlite3
import stat
import threading
import time
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import closing, contextmanager, nullcontext
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from functools import partial
from hashlib import file_digest, sha256
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from . import copy_records, decision_reasons, decision_records, record_recovery, store, stored_values
from .errors import ApiV2Error

ALERT = "pass_copy_missing"
SECOND_CHECK_PENDING = "second_check_pending"
UPGRADE_INPUT, UPGRADE_MODEL = "upgrade_input_unusable", "upgrade_model_inputs"
# ``MISSING``: taken from the pass folder, somebody has to look. ``GONE``: not found in another folder, or taken as a
# pass while it was one.
PENDING, MOVED, MISSING, FAILED, GONE = "pending", "moved", "missing", "failed", "gone"
# The photo is a pass. Its copy was about to be published, and neither the staged file nor the copy is there now.
UNCLEAR = "unclear"
FOUND = "found"
STAGED = "staged"   # the staged file is still there: the copy never appeared, and cannot any more (``call_off``)
# ``detail`` of MISSING: the pass folder itself was not there. Perhaps its drive was away and will be back with the file
# still in it. The part is reported at once, and the file is looked for again, also after the acknowledgement.
NO_PASS_FOLDER = "pass_folder_missing"
# ``detail`` of FAILED. Nobody but a person can take the file out of the pass folder.
RELEASED = "folder_released"
# The folder connected now is not the one the file was put in, or cannot be shown to be. It may be in the original still.
PLACE_CHANGED = "output_changed"
# An earlier version recorded too little to say whether this is the folder the file was put in. No later attempt can
# decide it: a person looks into the original folder.
PLACE_UNKNOWN = "output_unconfirmed"
# The file lies in another folder than the pass folder and belongs there now, but whether this is the folder it was put
# in was never recorded: it does not go into the pass folder.
NOT_SHOWN = "output_not_recorded"
# A file with other bytes has the name in the pass folder: a pass does not replace it.
NAME_TAKEN = "name_taken"
# What the file that would go into the pass folder holds is not the photo that was judged, or nothing on record says what
# that photo held. It stays where it is.
OTHER_FILE, NOT_COMPARABLE = "other_file", "not_comparable"
# What the pass rests on changed right before the rename (``may_appear``): its verdict is read again.
PASS_CHANGED = "pass_changed"
# Followed by the folder: the file has left its folder for that one, and the drive has not said yet that it has the move.
NOT_FLUSHED = "not_flushed:"
# No rename into the pass folder was tried: the file is where it was.
_NOT_TRIED = (PLACE_CHANGED, NOT_SHOWN, RELEASED, NAME_TAKEN, OTHER_FILE, NOT_COMPARABLE, PASS_CHANGED)
# ``kind`` of a finding (``mes.copy_findings``): ``FOUND``, or the file of a pass that lies in another folder.
ELSEWHERE = "elsewhere"
# A file with the name of a copy lies in the pass folder of a folder that is not the registered one, and its bytes are not
# those of the photo: it is left there.
FOREIGN = "foreign"
# The file that left the pass folder under the name of a copy does not hold the photo that was judged. It is told where it
# lies; the list does not say that the copy lies there. Also the ``detail`` of that copy's row (``GONE``), whose own file was
# not found.
REPLACED = "replaced"
ANOTHER = "copy_replaced_moved"
NO_PROOF, TAKEN, OTHER_FOLDER, STAGE = "copy_not_on_record", "copy_name_taken", "folder_changed", "stage_left"
NAMESAKE = "folder_changed_name_taken"
NOTED = "noted"  # file operation result, translated to a numbered finding in the ledger

# A per-verdict copy that is on no record of this project has files in its pass folder.
UNLISTED = "unlisted"
_BY_HAND = (RELEASED, PLACE_UNKNOWN)  # FAILED, and off the screen when a person states that the file was taken out
_CANNOT_FLUSH = {errno.EINVAL, errno.ENOTSUP, errno.EOPNOTSUPP, errno.ENOSYS}
_OFF = ".withdrawn"  # added to the name of a staged copy that may not be published any more
PASS, REJECT, REVIEW = FOLDERS = ("합격", "불합격", "재검")
SHOWN = 20
RETRY_SECONDS = 60
WITHDRAW_SECONDS = .25  # shared by the renames in one decision transaction
WITHDRAW_WARNING = ("합격 폴더에서 사본을 옮기지 못했습니다. 합격 폴더에 남은 사본을 출하에 사용하지 마십시오. "
                    "서버가 다시 시도합니다. 운영 현황에서 확인하십시오.")
REMOVE_WARNING = ("이 사진은 합격이 아닙니다. 사본이 합격 폴더에 남아 있을 수 있으나 서버에서 옮길 수 없습니다. "
                  "출하에 사용하지 마십시오. 운영 현황에서 사본을 확인하고 조치 내용을 기록하십시오.")
MISSING_WARNING = ("합격 폴더에 사본이 없었습니다. 부품이 다음 공정으로 넘어갔을 수 있습니다. "
                   "부품을 확인하고 운영 현황에 조치 내용을 기록하십시오.")
REQUEST_SECONDS = .75  # how long a request waits for its copy to leave the pass folder before answering
START_SECONDS = 5      # the same when a project is first used after a start
MOVE_SECONDS = 20      # a folder that takes longer than this is not answering; the move is tried again later
LOCKED_SECONDS = 3     # the same for the one rename into the pass folder, which holds the locks
LEFT_SECONDS = 120     # a publication that is open for longer was left by a stop and could not be compared since
# In ``live_copy_returns.upgrade``: the first start found the file by its receipt, or this release opens no pass of the
# model alone and an earlier one did. If it was taken long ago the status says so once with all the others; nobody gets a
# message for every such file.
LISTED = 2
LISTED_AT_ONCE = 500   # how many files are put into the list in one step, which holds the locks
ROUNDS = 5             # how often a file is moved on at once when its verdict changes while it is moved
_retry_at = {}
STORED_SECONDS = .25   # how long a step of many files holds the ledger, before whoever else writes to it has a turn
OTHERS_SECONDS = .12   # that turn: whoever waits for the ledger asks again after a tenth of a second at the latest (SQLite)
_compare_at = {}  # project store -> when its conditional passes are compared again, and what they rested on the last time
_kinds = {}       # project store -> the last row of the list that was asked, and a pass of each kind that stood (``_ended_together``)
_entered = {}     # project store -> the photos whose file went into the pass folder since then
_evidence = {}    # project store -> what the results and inputs of its models say (``pass_stops.Stops.evidence``)
_beside = set()    # project stores whose passes were compared while the check of photo orientations ran (``_compare_due``)
_starting = set()  # project stores whose whole list is compared once, after a start
_unseen = {}       # project store -> what the look into the folders still has to ask since the start (``look``)
_unnamed = {}      # project store -> the files that a start found where the list says, in a folder that was not recorded (``_name_folders``)
_corrected = set()  # project stores whose list a later look corrected, until the whole list was compared once
_unread_runs = {}  # project store -> the inspections whose receipts could not be read since the start (``list_receipts``)
_open_since = {}   # project store -> since when something of these is open (``open_questions``)
_closed = {}       # project store -> {output folder: why}: a watch puts nothing into it now (``closed``)
_guard = threading.Lock()
_waiting = set()
_urgent = {}  # project store -> project with withdrawals to retry independently of the minute round
_withheld = set()  # project stores with a file that goes into the pass folder when their start is made (``begun``)
_mover = ThreadPoolExecutor(max_workers=4, thread_name_prefix="pass-copy")
_recorder = ThreadPoolExecutor(max_workers=1, thread_name_prefix="offline-copy-record")
_settlement = ThreadPoolExecutor(max_workers=2, thread_name_prefix="pass-copy-record")   # what can wait until every project's files are out
_turns = threading.Condition(_guard)   # said when a project's files are out, and when its turn is over
_leaving = set()   # project stores whose files are leaving the pass folder, or wait for a thread that takes them out
_left_to_do = {}   # project store -> what ``_carry_out`` left: the files that leave by a move of their own, and what is recorded later
_passes = {}  # project store -> the pass over its queue that is running, and whether to go round again
_by_receipts = {}   # project store -> what ``out_by_receipts`` goes on with in the next round of the loop
_left = {}    # project store -> the files ``out_by_receipts`` could not take out of the pass folder
_late = []    # the threads of renames into a pass folder that outlasted ``LOCKED_SECONDS``
_question = threading.local()   # ``last``: what ``_into`` asks right before a rename into the pass folder (``may_appear``)
_asking = threading.local()     # ``store``: the project store whose pass is looking for what is due, in this thread
_stuck = {}   # output folder -> the thread still inside a move that did not come back in time
_withdrawing = {}   # (project, file) -> the same move, still within the drive's deadline


def line_outputs_allowed(*, required=False):
    """The upgrade can roll back the ledger, but cannot roll back the line's folders."""
    allowed = not os.environ.get("MODU_UPGRADE_COMPARISON")
    if required and not allowed:
        raise OSError(errno.EROFS, "line outputs are read-only during comparison")
    return allowed


def plain(name):
    """A copy's name is one file name inside the verdict folder, never a path."""
    return bool(isinstance(name, str) and name and name not in (".", "..") and "\0" not in name
                and "/" not in name and "\\" not in name and Path(name).name == name)


_QUEUE = """create table if not exists mes.live_copy_returns(
    run text not null, pid integer not null, publication text not null default '', name text not null, photo text,
    folder text not null, state text not null, reason text, actor text, at text not null, settledAt text, detail text,
    upgrade integer not null default 0, ackBy text, ackAt text, ackNote text, snapshot text,
    target text, recheck integer not null default 0, place text, leaves text, leftAt text, leftFile text,
    primary key(run, pid, publication))"""


def schema(db):
    """``live_copy_returns``: the files that have to be compared with their record, and what became of each. The row of a
    watch's copy names no ``publication``; that of a per-verdict copy the folder named with its time (also ``snapshot``).
    ``target``: the folder a file that could not be moved belongs in, for the person who reads the status. ``recheck``: a
    file reported as gone is looked for once more. ``place``: where on the server the output folder is that a person has
    to look into. ``leaves``: the server set out to take the file out of the pass folder, to this place (``folder/name``), and
    what became of it is not in the list yet; ``leftAt``: when it was out (``_leave``). ``leftFile`` identifies a file which
    subsequently got a different name before the record was written. Older plans cannot prove that identity."""
    db.execute(_QUEUE)
    if "publication" not in _columns(db, "live_copy_returns") or _columns(db, "export_copy_returns"):
        _one_queue(db)
    present = _columns(db, "live_copy_returns")
    for column in ("place text", "target text", "recheck integer not null default 0", "snapshot text",
                   "leaves text", "leftAt text", "leftFile text"):
        if column.split()[0] not in present:
            _add_column(db, "mes.live_copy_returns", column)
    if db.execute("select 1 from mes.live_copy_returns where publication!='' and snapshot is null limit 1").fetchone():
        _one_file(db)
    db.execute("create index if not exists mes.live_copy_state on live_copy_returns(state, at)")
    export_schema(db)


def _columns(db, table):
    return [column[1] for column in db.execute(f"pragma mes.table_info({table})")]


def _add_column(db, table, column):
    try:
        db.execute(f"alter table {table} add column {column}")
    except sqlite3.OperationalError as exc:
        if "duplicate column" not in str(exc):  # another connection added it first
            raise


def _one_file(db):
    """A store in which every publication of a watch's copy had a row of its own. The photo has one file, which follows
    its verdict: its newest row that is not settled is the row of that file, else its newest. A copy that was reported as
    gone, or may never have been published, keeps its own row, which a person still has to see."""
    own = not db.in_transaction
    if own:
        db.execute("begin immediate")
    try:
        for run, pid in db.execute("""select distinct run,pid from mes.live_copy_returns r where publication!='' and snapshot is null
                                      and not exists(select 1 from mes.live_copy_returns o where o.run=r.run and o.pid=r.pid
                                                     and o.publication='')""").fetchall():
            first, = db.execute(f"""select publication from mes.live_copy_returns where run=? and pid=? and snapshot is null
                                    order by state in ('{MOVED}','{GONE}'), at desc, publication limit 1""", (run, pid)).fetchone()
            db.execute("update mes.live_copy_returns set publication='' where run=? and pid=? and publication=?", (run, pid, first))
        db.execute(f"""delete from mes.live_copy_returns where publication!='' and snapshot is null
                       and state not in ('{MISSING}','{UNCLEAR}')""")
    except BaseException:
        if own:
            db.execute("rollback")
        raise
    if own:
        db.execute("commit")


def _one_queue(db):
    """A store made when a photo had one row, and per-verdict copies a table of their own: the same rows, in one."""
    own = not db.in_transaction
    if own:
        db.execute("begin immediate")
    try:
        kept = _columns(db, "live_copy_returns")
        if "publication" not in kept:   # another connection may have been first
            db.execute("alter table mes.live_copy_returns rename to live_copy_returns_by_photo")
            db.execute("drop index if exists mes.live_copy_state")
            db.execute(_QUEUE)
            known = ",".join(column for column in _columns(db, "live_copy_returns") if column in kept)
            db.execute(f"insert into mes.live_copy_returns({known}) select {known} from mes.live_copy_returns_by_photo")
            db.execute("drop table mes.live_copy_returns_by_photo")
        kept = _columns(db, "export_copy_returns")
        if kept:
            db.execute(f"insert or ignore into mes.live_copy_returns({','.join(kept)},publication) "
                       f"select {','.join(kept)},snapshot from mes.export_copy_returns")
            db.execute("drop table mes.export_copy_returns")
    except BaseException:
        if own:
            db.execute("rollback")
        raise
    if own:
        db.execute("commit")


_IDENTITY = ("registration", "output", "inside")
# In a receipt: since when the file is out of the pass folder because the ledger could not be read (``out_by_receipts``).
BY_RECEIPT = "outByReceipt"


def export_schema(db):
    """``registration``, ``output``, ``inside``: the registered folder the file was put in, the output folder itself and the
    verdict folder itself (``identity``). ``passInside`` keeps the identity of the pass folder after a withdrawal:
    another file can appear there under the old name even while the photo lies in review.
    ``stage``: the staged name while the file is only planned. ``entering``: a rename of the file into the pass folder was
    about to be made, and how it ended is not on record yet.

    ``copy_findings``: what the look into the folders found and a person has to see (``look``), one row for each time, until
    it is acknowledged. ``FOUND``: the file was in the pass folder without a pass on record; ``went`` is the folder it was
    moved to ("": it was gone before that; the pass folder: the file is in no list and could not be moved yet) and
    ``movedAt`` when. ``ELSEWHERE``: the photo is a pass and its file lies in ``went``; ``settledAt`` once it does not any
    more, or a person decided. ``other``: a second file that has the name."""
    db.execute("""create table if not exists mes.copy_files(
        run text not null, pid integer not null, snapshot text not null, folder text not null, name text not null,
        exact integer not null default 1, photo text, label text, pixels text, published integer not null,
        depends integer not null default 0, stage text, at text not null, registration text, output text, inside text,
        entering integer not null default 0, earlier integer not null default 0, passInside text,
        primary key(run, pid, snapshot))""")
    present = _columns(db, "copy_files")
    # ``earlier`` 1: an earlier version left the file outside the pass folder (or nobody knows where), and nobody has judged
    # its photo in this version. Whatever changes around it, it goes out of a pass folder only, never into one.
    for column in ("registration text", "output text", "inside text", "entering integer not null default 0",
                   "earlier integer not null default 0", "passInside text"):
        if column.split()[0] not in present:
            _add_column(db, "mes.copy_files", column)
    db.execute("create index if not exists mes.copy_files_pixels on copy_files(pixels) where pixels is not null")
    db.execute("create index if not exists mes.copy_files_depends on copy_files(run, pid) where depends=1")
    db.execute("create index if not exists mes.copy_files_open on copy_files(run, pid) where published=0")
    db.execute("create index if not exists mes.copy_files_named on copy_files(snapshot, name) where snapshot!=''")
    db.execute("""create table if not exists mes.copy_findings(
        id integer primary key, run text not null, pid integer not null, publication text not null, kind text not null,
        name text not null, photo text, folder text not null, went text, other text, reason text, foundAt text not null,
        movedAt text, settledAt text, ackBy text, ackAt text, ackNote text)""")
    db.execute("create index if not exists mes.copy_findings_open on copy_findings(run, pid) where settledAt is null")
    db.execute("""create view if not exists mes.export_copy_started as select run, snapshot, folder, min(at) as at
                  from copy_files where published=0 and snapshot!='' group by run, snapshot, folder""")


def identity(fd):
    """The folder itself, whatever is mounted at its path later. The inode alone is not enough: the top folders of
    two file systems can have the same one."""
    opened = os.fstat(fd)
    return f"{opened.st_dev}:{opened.st_ino}"


_RECEIPT = ("copiedLabel", "copiedName", "copiedStage", "copiedFolder", "copiedOutput", "copiedInside")


def _receipt_columns(db):
    return {column[1] for column in db.execute("pragma main.table_info(snapshots)")}


def run_columns(db):
    """A watch made before this record keeps its copies; their folder is looked up when it matters."""
    present = _receipt_columns(db)
    for column in (*_RECEIPT, BY_RECEIPT):
        if column not in present:
            _add_column(db, "main.snapshots", f"{column} text")


def copied(db, pid, label, name):
    """``label`` is the folder the copy went to, or "" when the original was gone and nothing was copied."""
    db.execute(f"update main.snapshots set copied=1,copiedLabel=?,copiedName=?,copiedStage=null,{BY_RECEIPT}=null where pid=?",
               (label, name, pid))


def _mark(db, pid, snapshot, at):
    """In the receipt (``BY_RECEIPT``). ``at``: when the server took the file out by it; None: the list knows where it lies."""
    if snapshot:
        db.execute(f"update main.export_copies set {BY_RECEIPT}=? where pid=? and snapshot=?", (at, pid, snapshot))
    else:
        db.execute(f"update main.snapshots set {BY_RECEIPT}=? where pid=?", (at, pid))


# ---------------------------------------------------------------- the stored list

def receipts(db):
    """Of the per-verdict copies. ``label``: the folder the file lies in; null in a row of an earlier version, which kept
    only the files it put into the pass folder, and not that one was moved."""
    db.execute("""create table if not exists main.export_copies(
        snapshot text not null, pid integer not null, folder text not null, name text not null, at text not null,
        label text, registration text, output text, inside text, outByReceipt text, primary key(snapshot, pid))""")
    present = {column[1] for column in db.execute("pragma main.table_info(export_copies)")}
    for column in ("label", *_IDENTITY, BY_RECEIPT):
        if column not in present:
            _add_column(db, "main.export_copies", f"{column} text")


def exported(db, snapshot, folder, files, *, registration=None, output=None, inside=None):
    """In the inspection's own write transaction: where the files (``(photo, name of the copy, verdict folder)``) of a
    per-verdict copy lie. ``inside``: verdict folder -> the folder itself."""
    receipts(db)
    at = datetime.now(timezone.utc).isoformat()
    db.executemany(f"""insert into main.export_copies(snapshot,pid,folder,name,at,label,registration,output,inside)
                      values(?,?,?,?,?,?,?,?,?) on conflict(snapshot,pid) do update set folder=excluded.folder,
                      name=excluded.name,label=excluded.label,registration=coalesce(excluded.registration,registration),
                      output=coalesce(excluded.output,output),inside=excluded.inside,{BY_RECEIPT}=null""",
                   ((snapshot, pid, folder, name, at, label, registration, output, (inside or {}).get(label))
                    for pid, name, label in files))


def _receipt_from_list(project, run, snapshot):
    """The folder became visible and the server stopped before the inspection had its receipt: it is written from the
    plan. (A deleted inspection has none.)"""
    from . import inspection

    root = inspection.home(project) / run
    if not snapshot or root.is_symlink() or not store.run_file(root):
        return
    with inspection.connection(root) as db:
        decision_records.attach(db, store.v2_dir(project))
        db.execute("begin immediate")
        for row in _listed(db, "run=? and snapshot=?", (run, snapshot)):
            exported(db, snapshot, row["folder"], [(row["pid"], row["name"], row["label"])], registration=row["registration"],
                     output=row["output"], inside={row["label"]: row["inside"]})


_FILE = ("run", "pid", "snapshot", "folder", "name", "exact", "photo", "label", "pixels", "published", "depends", "stage",
         *_IDENTITY, "entering", "earlier", "passInside")


def _listed(db, where, values=()):
    return [dict(zip(_FILE, row)) for row in db.execute(
        f"select {','.join(_FILE)} from mes.copy_files where {where}", values)]


def plan(db, run, folder, files, *, snapshot="", stage=None, registration=None, output=None, inside=None):
    """The files about to be put into verdict folders, stored before any of them is visible there. ``files``:
    ``(photo, name of the copy, name of the photo, verdict folder)``. ``snapshot`` is the folder of a per-verdict copy
    ("" for a watch), ``stage`` the hidden folder or file it is renamed from. ``registration``, ``output`` and ``inside``
    (verdict folder -> itself): what identifies the folders. The caller commits this, and then publishes."""
    at = datetime.now(timezone.utc).isoformat()
    body = "case when json_valid(d.body) then d.body end"
    db.executemany(f"""insert or replace into mes.copy_files(run,pid,snapshot,folder,name,photo,label,published,stage,at,
                                                             registration,output,inside,pixels,depends)
                       select ?1,?2,?3,?4,?5,?6,?7,0,?8,?9,?10,?11,?12, json_extract({body},'$.pixels'),
                              coalesce(json_extract({body},'$.verdict')='{PASS}',0)
                       from (select 1) left join mes.decisions d on d.id=?1||'-'||?2""",
                   ((run, pid, snapshot, folder, name, photo, label, stage, at, registration, output, (inside or {}).get(label))
                    for pid, name, photo, label in files))


def published(db, run, snapshot="", pid=None):
    """In the transaction that ends the publication: the planned files are visible."""
    db.execute("update mes.copy_files set published=1,stage=null where run=? and snapshot=? and (? is null or pid=?)",
               (run, snapshot, pid, pid))


class NoAnswer(ApiV2Error):
    """The output folder did not answer in time. What was asked of it may still happen."""

    def __init__(self):
        super().__init__(503, "copy_folder_no_answer", "판정별 복사 폴더가 응답하지 않습니다. 폴더 연결을 확인하십시오. "
                         "서버가 사본을 만들었는지 확인하고 다시 시도합니다.")


def in_time(folder, work, late=None):
    """What ``work`` returns or raises. For a call to the output folder that is made with the project lock held: after
    ``LOCKED_SECONDS`` nobody waits for it any longer (``NoAnswer``), and no decision does. ``work`` opens what it uses by
    itself; ``late`` is called when it ended after all."""
    def answer():
        try:
            return FOUND, work(), None
        except BaseException as exc:
            return FAILED, exc, None

    state, value, _ = _in_time(folder, answer, LOCKED_SECONDS, late=late and (lambda found: late()))
    if state == FOUND:
        return value
    raise value if isinstance(value, BaseException) else NoAnswer()


@contextmanager
def _own(*files):
    """Descriptors of its own for a thread that can outlast its caller."""
    opened = []
    try:
        for file in files:
            opened.append(os.dup(file))
        yield opened
    finally:
        for file in opened:
            os.close(file)


class PassesChanged(ApiV2Error):
    """What was to be copied as a pass is none any more."""

    def __init__(self):
        super().__init__(409, "copy_results_changed",
                         "복사 중 검사 결과가 바뀌어 복사본을 저장하지 않았습니다. 최신 판정을 확인한 뒤 다시 복사하십시오.")


def may_appear(output, opened, rests=None):
    """THE LAST QUESTION before a file becomes visible in an output folder, and the one place that asks it. Whoever makes the
    rename asks it right before that, in the same thread: ``show``, ``StagedCopy._appear`` and, for a move into the pass
    folder, ``_into``. It raises, and nothing becomes visible.

    ``output``: the handle the rename goes through. ``opened``: the registered folder as it was opened: its mark still says
    the same (``inspection_folders.still_marked``). A folder that is not a registered one has none to ask. ``rests``: what
    the passes among the files rest on and no lock keeps as it was (``pass_stops.Stops.rests``; None: no pass is among
    them), asked once for all of them. What is changed by hand between this answer and the rename is not seen; the
    comparison that follows takes the file out again."""
    from . import inspection_folders

    if getattr(opened, "registration", None) is not None:
        inspection_folders.still_marked(opened, output)
    if rests is not None and rests():
        raise PassesChanged()


def show(output_fd, folder, stage, snapshot, late, opened, rests, publication=None):
    """The one rename that makes a per-verdict copy visible, with the project lock held. ``opened``, ``rests``: ``may_appear``;
    whoever has none says so."""
    def work():
        with _own(output_fd) as (output,), publication or nullcontext():
            may_appear(output, opened, rests)
            line_outputs_allowed(required=True)
            os.rename(stage, snapshot, src_dir_fd=output, dst_dir_fd=output)

    in_time(folder, work, late)


def abandon(project, run, snapshot, parent_fd):
    """The publication of a per-verdict copy raised. Its plan goes only when the folder is certainly not there, and is
    confirmed when it is visible all the same. What cannot be told or written now is compared later (``unfinished``)."""
    try:
        try:
            os.stat(snapshot, dir_fd=parent_fd, follow_symlinks=False)
            visible = True
        except FileNotFoundError:
            visible = False
        with decision_records.connection(store.v2_dir(project)) as db:
            if visible:
                published(db, run, snapshot)
                db.commit()
                _receipt_from_list(project, run, snapshot)
            else:
                db.execute("delete from mes.copy_files where run=? and snapshot=? and published=0", (run, snapshot))
    except (OSError, sqlite3.Error):
        logging.getLogger(__name__).exception("An interrupted copy is compared later")


def _project_lock(project):
    return store.project_lock(project) if project is not None else nullcontext()


def _begin(project, db, root):
    if db.in_transaction:
        db.commit()  # the caller's own writes, which every copy commits; what follows is this copy's alone
    if project is None:
        db.execute("begin immediate")
    else:
        decision_records.begin_run_write(db, root)


def call_off(output_fd, stage):
    """Take a staged copy away so that it can never be published. False: there is none, so it was published.

    Publishing is a rename of the same file, so exactly one of the two happens, also across a stop."""
    line_outputs_allowed(required=True)
    if not plain(stage):
        raise OSError(errno.EINVAL, "invalid stage")
    withdrawn = stage + _OFF
    try:
        # Compete with a late publication by one rename, never a copy followed by an unlink.
        if _renameat2 is not None:
            if not _renameat2(int(output_fd), os.fsencode(stage), int(output_fd), os.fsencode(withdrawn), _NOREPLACE):
                return True
            code = ctypes.get_errno()
            if code not in (errno.EINVAL, errno.ENOSYS, errno.ENOTSUP):
                raise OSError(code, os.strerror(code), stage)
        if _entry(output_fd, withdrawn) is not None:
            if _entry(output_fd, stage) is not None:
                raise FileExistsError(withdrawn)
            return True
        os.rename(stage, withdrawn, src_dir_fd=output_fd, dst_dir_fd=output_fd)
        return True
    except FileNotFoundError:
        return _entry(output_fd, withdrawn) is not None


def discard(output_fd, stage, root, pid):
    """A cancelled watch may remove its staged photo only. A different file keeps its name."""
    if not stage or not re.fullmatch(r"\.[0-9a-f]{32}", stage):
        return
    digests = None
    for name in (stage, stage + _OFF):
        try:
            with _held_file(name, output_fd) as file:
                if digests is None:
                    digests = _digests(root, pid)
                if stat.S_ISREG(os.fstat(file).st_mode) and copy_records.digest(file) in digests:
                    take_away(file, name, output_fd)
        except FileNotFoundError:
            pass


def _planned(db, root, pid):
    """The watch's copy of this photo as the list or the inspection's own receipt knows it, or None. ``db`` has the ledger."""
    return next((copy for copy in _copies(db, root, pid) if copy["snapshot"] == ""), None)


def _digests(root, pid):
    """What the inspection says about this photo's bytes. A stored value that is no digest says nothing about them: the photo
    is known by its file then, as where none was recorded."""
    from . import record_wait
    digests = set()
    if root.is_symlink():
        return digests
    original = root / str(pid)
    try:
        if store.run_file(root) and not os.path.islink(root / "run.sqlite"):
            # Only the unlocked comparison in _bounded may wait. Publication and callers
            # holding either file must still fail immediately, without a partial answer.
            wait = max(0, getattr(_asking, "read_until", 0) - time.monotonic())
            with closing(sqlite3.connect((root / "run.sqlite").resolve().as_uri() + "?mode=ro", uri=True, timeout=wait)) as db:
                db.execute("begin")
                if "digest" in {row[1] for row in record_wait.first(db, "pragma table_info(snapshots)")}:
                    digests |= {value for value, in db.execute("select digest from snapshots where pid=?", (pid,)) if stored_values.sha256(value)}
                if not digests and "result" in {row[1] for row in db.execute("pragma table_info(photos)")}:
                    digests |= {value for value, in db.execute(
                        "select json_extract(result,'$.photoDigest') from photos where id=? and json_valid(result)", (pid,)) if stored_values.sha256(value)}
    except (OSError, sqlite3.Error) as exc:
        if record_wait.busy(exc):
            # The caller can hold both stores for publication. A partial set cannot prove a different photo.
            raise
        logging.getLogger(__name__).exception("The bytes of a photo could not be read for a comparison")
    # Only where the inspection recorded no digest is the stored file the photo: another one there now was not judged.
    try:
        if not digests and store.file_there(original) and not os.path.islink(original):
            with original.open("rb") as stream:
                digests.add(file_digest(stream, "sha256").hexdigest())
    except OSError as exc:
        if record_wait.busy(exc):
            raise
        logging.getLogger(__name__).exception("The bytes of a photo could not be read for a comparison")
    return digests


def _same_file(parent, folder, name, digests):
    """Is there a regular file of this name and content in this folder? No link is followed on the way."""
    try:
        directory = os.open(folder, _DIRECTORY, dir_fd=parent)
    except OSError:
        return False
    try:
        with os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory), "rb") as stream:
            return (stat.S_ISREG(os.fstat(stream.fileno()).st_mode)
                    and file_digest(stream, "sha256").hexdigest() in digests)
    except OSError:
        return False
    finally:
        os.close(directory)


def _outcome(root, copy, output_fd, *, calling_off=True):
    """What became of the planned copy of a watch, from the files alone, as a move is answered: ``(FOUND, None, folder)``,
    ``(STAGED, None, None)`` when it never appeared (its staged file is taken away, so that it never will), or MISSING when
    neither is there. In the pass folder a file with other bytes is not the copy: a stop can leave the name of a file that
    the drive never had. ``calling_off`` False: whoever asks made the staged file, and takes it away afterwards."""
    places = _places(output_fd, copy["name"]) if plain(copy["name"]) else []
    if PASS in places and copy["label"] == PASS and not _same_file(output_fd, PASS, copy["name"], _digests(root, copy["pid"])):
        places.remove(PASS)
    if places:
        return FOUND, None, places[0]
    if copy["stage"] and (call_off(output_fd, copy["stage"]) if calling_off else
                          any(_entry(output_fd, name) for name in (copy["stage"], copy["stage"] + _OFF))):
        return STAGED, None, None
    return MISSING, "not_in_pass_folder", None


def never_published(db, root, pid, stage):
    """In the write transaction of the inspection and the ledger: this plan was not carried out and never will be. The
    photo is sorted (again)."""
    done = db.execute("delete from mes.copy_files where run=? and pid=? and snapshot='' and published=0 and stage is ?",
                      (root.name, pid, stage)).rowcount
    if done:
        db.execute("delete from mes.live_copy_returns where run=? and pid=? and publication=''", (root.name, pid))
    _unplan(db, root, pid, stage)


def _unplan(db, root, pid, stage):
    """The same in the inspection's own receipt (``root`` None: the inspection is deleted)."""
    if (root is not None and db.execute("select 1 from main.sqlite_master where name='snapshots'").fetchone()
            and "copiedStage" in _receipt_columns(db)):
        db.execute(f"update main.snapshots set copied=0,{','.join(f'{column}=null' for column in _RECEIPT)} "
                   "where pid=? and copiedStage=?", (pid, stage))


def _settle_plan(project, db, root, copy, found, *, passed=None):
    """In the write transaction: what became of a publication that is only planned (``found``: as ``_outcome`` answers). The
    one place that decides whether the photo is copied again, for the watch that goes on, for the round that looks at
    interrupted publications and for a move that finds no file. Returns whether the file is there.

    A PASS that is neither staged nor there may have reached the pass folder and been taken from it: it is not copied
    again, and a person is told (``UNCLEAR``). ``passed``: the photo is no pass any more (False); then the caller reports the
    file as gone from the pass folder."""
    state, _, place = found
    run, pid = copy["run"], copy["pid"]
    if state == FOUND:
        db.execute("""update mes.copy_files set published=1,stage=null,inside=case when label is ? then inside end,label=?
                      where run=? and pid=? and snapshot=?""", (place, place, run, pid, copy["snapshot"]))
        db.execute(f"delete from mes.live_copy_returns where {_ROW} and state='{UNCLEAR}'", (run, pid, copy["snapshot"]))
        if (root is not None and not copy["snapshot"]
                and db.execute("select 1 from main.sqlite_master where name='snapshots'").fetchone()):
            run_columns(db)
            copied(db, pid, place, copy["name"])
        return True
    if state == STAGED or copy["label"] != PASS:
        # It never appeared, or it was no pass: a watch copies it (again).
        db.execute("delete from mes.copy_files where run=? and pid=? and snapshot=? and published=0", (run, pid, copy["snapshot"]))
        db.execute(f"delete from mes.live_copy_returns where {_ROW}", (run, pid, copy["snapshot"]))
        _unplan(db, root, pid, copy["stage"])
        return False
    if passed is not False:
        _cannot_tell(project, db, copy)
    if root is not None and not copy["snapshot"]:   # the watch is done with this photo; the staged name beside the mark says that there is no receipt
        run_columns(db)
        db.execute("update main.snapshots set copied=1 where pid=? and copiedStage is ?", (pid, copy["stage"]))
    return False


def _cannot_tell(project, db, copy, place=None):
    """A person is to see that the copy of this pass may or may not have reached the pass folder. What is on record about
    the file already says more, and stays. ``place``: where the output folder is, when the caller knows."""
    try:
        place = place or _whereabouts(project, copy)["output"]
    except (ApiV2Error, OSError, sqlite3.Error):
        place = None
    db.execute(f"""insert into mes.live_copy_returns(run,pid,publication,snapshot,name,photo,folder,state,reason,at,target,place)
                   values(?,?,?,?,?,?,?,'{UNCLEAR}','publication_unclear',?,?,?) on conflict(run,pid,publication) do update set
                   state=excluded.state,reason=excluded.reason,actor=null,at=excluded.at,settledAt=null,detail=null,
                   target=excluded.target,place=excluded.place,ackBy=null,ackAt=null,ackNote=null
                   where state not in ('{UNCLEAR}','{MISSING}')""",
               (copy["run"], copy["pid"], copy["snapshot"], copy["snapshot"] or None, copy["name"], copy["photo"], copy["folder"],
                datetime.now(timezone.utc).isoformat(), PASS, place))


def finish_earlier_attempt(project, db, root, pid, output_fd):
    """An earlier attempt may have stopped between the plan of this photo's copy and its receipt. The files say how far it
    came. True: there is nothing more to do for this photo. False: it is to be sorted (again)."""
    if project is None:
        return False
    decision_records.attach(db, store.v2_dir(project))
    copy = _planned(db, root, pid)
    if copy is None:
        return False
    found = _outcome(root, copy, output_fd)
    if found[0] == FOUND and found[2] == PASS:
        _flush_folder(output_fd, PASS)
    with _project_lock(project):
        _begin(project, db, root)
        now = _planned(db, root, pid)
        if now is None:   # called off meanwhile
            db.commit()
            return False
        if now["published"] and (found[0] == FOUND or now["label"] == PASS):
            # It is on record as published, and the receipt of the inspection was missing. A pass that is not there was taken.
            copied(db, pid, found[2] or now["label"], now["name"])
        else:
            _settle_plan(project, db, root, now, found)
        done = db.execute("select copied from main.snapshots where pid=?", (pid,)).fetchone()[0]
        if found[0] == FOUND:   # it belongs where its record says now
            take_back(project, db, root, pid, "decision_changed", "server", compared=True)
        db.commit()
    if found[0] == STAGED:
        discard(output_fd, copy["stage"], root, pid)
    settle(project, wait=0)
    return bool(done)


def record_copy(project, db, root, pid, label, name, *, compared=False):
    """The file is there and goes on record, in one transaction with a last look at the verdict: the pass may have been
    taken back, or stopped, since. ``label`` "": the original was gone and nothing was copied. ``compared``: the file was put
    into another folder than that of its verdict."""
    if project is None or not label:
        copied(db, pid, label, name)
        db.commit()
        return
    with _project_lock(project):
        _begin(project, db, root)
        now = _planned(db, root, pid)
        if now is not None and now["published"]:   # a decision, or the round of the loop, came first: it says where the file is
            receipt = now["label"] or label, now["name"]
        else:
            receipt = label, name
            published(db, root.name, pid=pid)
            db.execute(f"delete from mes.live_copy_returns where {_ROW} and state='{UNCLEAR}'", (root.name, pid, ""))
        queued = (label == PASS or compared) and take_back(project, db, root, pid, "changed_before_copy", compared=True)
        copied(db, pid, *receipt)
        db.commit()
    if queued:
        settle(project)


class StagedCopy:
    """One copy on its way into a verdict folder, staged outside of all of them under ``stage``.

    Its plan is written down before the file appears in the verdict folder, so a stop anywhere in between leaves no pass
    nobody knows of. A copy that is known not to be published leaves neither a plan nor a staged file behind.

    ``publish`` is called with the project lock held, and waits for the folder no longer than ``LOCKED_SECONDS`` at a time.
    What waits for the drive is done without the lock: ``flush`` before, ``confirm`` after. A drive that takes its time does
    not hold up a decision. ``label`` and ``name``: where the file was put. No other file is replaced: a pass whose name
    another file has in the pass folder is put into the review folder, and waits there as any pass does (``NAME_TAKEN``).

    ``opened``: the registered folder that ``output_fd`` belongs to; whoever has none says so. ``rests``: whoever answers ``verdict`` puts here what the
    answer rests on (``inspection.watch_copy_label``). Both are asked right before the rename (``may_appear``). ``why``: what held
    the pass at the last answer. Where that is the drift watch the photo goes to a person, with its record
    (``pass_recall.send_back``): the file is in the review folder and nothing would bring it back."""

    def __init__(self, project, db, root, pid, output_fd, *, opened, folder=None):
        self.project, self.db, self.root, self.pid, self.output_fd = project, db, root, pid, output_fd
        self.folder = folder if project is not None else None   # None: no list is kept (a copy that only sorts by class)
        self.opened, self.rests, self.why = opened, None, None
        self.publication = self.written = None
        self.stage = "." + uuid4().hex
        self.flushed = self.published = self.late = False
        self.label = self.name = None

    def __enter__(self):
        if self.db.in_transaction:
            self.db.commit()  # the caller's own writes: what is rolled back from here on is this copy's alone
        return self

    def flush(self):
        """A plan must not outlive the staged file it speaks of: the drive has that first."""
        file = os.open(self.stage, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=self.output_fd)
        try:
            _flush(file, self.output_fd)
        finally:
            os.close(file)
        self.flushed = True

    def confirm(self):
        """The drive has the published pass, before there is a receipt of it."""
        _flush_folder(self.output_fd, PASS)

    def publish(self, label, name, photo, registration, verdict):
        """The file appears in the folder of ``label``. ``verdict`` is the whole question of what may be handed out
        now, as the folder's label. It is asked once more inside a reservation of the run and the ledger, and the copy is
        planned in the same transaction. A decision stored before that gives another folder; one stored after it finds
        the plan. ``verdict(gate=)``: the last time, with the store of the drift watch held (``drift_gate.commit``). False: the label has changed; the photo is sorted again next time."""
        from . import drift_gate, field_evidence, pass_recall

        passed = label == PASS
        assert self.flushed or not passed
        key = self.folder or identity(self.output_fd)
        self.label, self.name = label, name
        output, inside, taken = in_time(key, lambda: self._place(label, name, photo))
        if taken and passed:
            self.label = REVIEW
            output, inside, taken = in_time(key, lambda: self._place(REVIEW, name, photo))
        self.name = taken or name
        _begin(self.project, self.db, self.root)
        if verdict() != label:
            self.db.rollback()
            return False
        if self.folder is not None:
            if self.why in field_evidence.DRIFT_REASONS:
                pass_recall.send_back(self.project, self.db, self.root, self.pid, pass_recall.HOLD,
                                      state=store.metadata(self.project)[0])
            plan(self.db, self.root.name, self.folder, [(self.pid, self.name, photo, self.label)], stage=self.stage,
                 registration=registration, output=output, inside={self.label: inside})
            self.db.execute(f"update main.snapshots set {','.join(f'{column}=?' for column in _RECEIPT)} where pid=?",
                            (self.label, self.name, self.stage, registration, output, inside, self.pid))
        self.db.commit()
        with (drift_gate.commit(store.v2_dir(self.project)) if self.project is not None else nullcontext()) as gate:
            if self.label == PASS and self.folder is not None:
                # The plan had to be stored first. Now the question and the rename are one step (rule C5).
                _begin(self.project, self.db, self.root)
                if gate.shut(lambda held: verdict(gate=held) != label):
                    self.db.rollback()
                    return False
            try:
                in_time(key, self._appear, late=self.folder and (lambda: settle(self.project, retry=True, wait=0)))
            except PassesChanged:
                return False
            except FileNotFoundError:
                if self.folder is None:
                    raise
                return False  # the record changed first and the staged copy was called off
            except NoAnswer:
                self.late = True
                raise
            finally:
                self.db.rollback()   # nothing was written since the plan
        self.published = True
        return True

    def _place(self, label, name, photo):
        """``(the output folder itself, the verdict folder itself, a free name when another file has this one)``."""
        from . import inspection

        with _own(self.output_fd) as (output,), inspection.child_directory(output, label) as dest:
            free = None
            for count in range(2, 1000):
                if _entry(dest, free or name) is None:
                    break
                free = inspection.copy_photo_name(dest, f"{self.root.name}-{self.pid}-{count}_", photo)
            return identity(output), identity(dest), free

    def _appear(self):
        from . import inspection

        files = [(f"{self.label}/{self.name}", self.written)]
        record = self.publication and self.publication.rename(files)
        with (_own(self.output_fd) as (output,), inspection.child_directory(output, self.label) as dest,
              record or nullcontext(), _held_file(self.stage, output) as file):
            if self.written is not None and not self.written.looks_like(os.fstat(file)):
                raise Replaced()
            may_appear(output, self.opened, self.rests if self.label == PASS else None)
            number = _rename(self.stage, output, self.name, dest, file)
            if number and self.written is not None:
                self.written = replace(self.written, ino=number)
                files[0] = (files[0][0], self.written)

    def __exit__(self, *_):
        if self.published or self.late:
            return  # also after an error of confirm, or while the rename is late: the plan stays until there is a receipt
        self.db.rollback()
        if self.folder is not None:
            decision_records.attach(self.db, store.v2_dir(self.project))
            copy = _planned(self.db, self.root, self.pid)
            if copy is not None and copy["stage"] == self.stage and not copy["published"]:
                # An error of the rename, or of what followed it, does not say whether the file was published.
                found = _outcome(self.root, copy, self.output_fd, calling_off=False)
                if found[0] == FOUND:
                    return  # the plan stays: a decision finds it, and the receipt follows when the watch goes on
                _begin(self.project, self.db, self.root)
                if found[0] == MISSING and copy["label"] == PASS:
                    _cannot_tell(self.project, self.db, copy)
                    self.db.commit()
                    return
                never_published(self.db, self.root, self.pid, self.stage)
                self.db.commit()
        # Only now: a plan without its staged file means that the copy was published, or that nobody can say.
        discard(self.output_fd, self.stage, self.root, self.pid)


def _copies(db, root, pid):
    """Every copied file of one photo (``_FILE``). A copy that is not in the list (an earlier version made it, or the
    ledger was lost) is known by its receipt in the inspection, which says where it was put (``label`` None: it does
    not). Where the list and the receipt name different folders one of them is an older copy: None, look for the file."""
    found = {row["snapshot"]: row for row in _listed(db, "run=? and pid=?", (root.name, pid))}
    listed, kept = set(found), frozenset(found)
    tables = {row[0] for row in db.execute("select name from main.sqlite_master where type='table'")}
    if not {"snapshots", "export_copies"} & tables:
        return list(found.values())
    spec = stored_values.run_spec(db)
    if spec.get("mode") == "sorting":
        return []
    photo = db.execute("select name from main.photos where id=?", (pid,)).fetchone()
    earlier = dict(run=root.name, pid=pid, photo=photo[0] if photo else None, pixels=None, published=1, depends=0,
                   stage=None, entering=0, earlier=1)
    folder = (spec.get("watch") or {}).get("copyTo")
    if "snapshots" in tables and folder and photo:
        present = _receipt_columns(db)
        row = db.execute(f"select copied,{','.join(name if name in present else 'null' for name in _RECEIPT)} "
                         "from main.snapshots where pid=?", (pid,)).fetchone()
        done, label, name, stage, *place = row or (0, None, None, None, None, None, None)
        if place[1] is None:
            # An earlier version recorded the output folder once for the whole watch, some only by its inode.
            whole, inode = spec.get("watchCopyIdentity"), spec.get("watchCopyInode")
            place[1] = "{}:{}".format(*whole) if whole else f":{inode}" if inode is not None else None
        place = dict(zip(_IDENTITY, place))
        if "" in found:
            _other_place(found[""], label if done and label in FOLDERS else None, place)
        elif done and label != "" or not done and stage and label in FOLDERS:   # "": the original was gone and nothing was copied
            # The name the watch gave the copy. A stored name that is not a plain file name (a damaged receipt) is not
            # followed: the rule finds the copy. A plan without a receipt (the ledger was lost in between) stays a plan.
            exact = bool(label and plain(name))
            found[""] = dict(earlier, snapshot="", folder=folder, label=label, exact=exact, published=int(not stage), stage=stage,
                             name=name if plain(name) else f"{root.name}-{pid}-{Path(photo[0]).name}", **place)
    if "export_copies" in tables:
        present = {column[1] for column in db.execute("pragma main.table_info(export_copies)")}
        for snapshot, folder, name, label, *place in db.execute(
                f"""select snapshot,folder,name,{','.join(name if name in present else 'null' for name in ('label', *_IDENTITY))}
                    from main.export_copies where pid=?""", (pid,)).fetchall():
            label, place = label if label in FOLDERS else None, dict(zip(_IDENTITY, place))
            if snapshot in found:
                _other_place(found[snapshot], label, place)
            elif plain(snapshot) and plain(name):
                found[snapshot] = dict(earlier, snapshot=snapshot, folder=folder, label=label, name=name, exact=True, **place)
                if label:
                    listed.add(snapshot)   # its receipt says where it lies now
    for snapshot, copy in found.items():
        if snapshot not in listed:
            row = db.execute(f"select target from mes.live_copy_returns where {_ROW} and state='{MOVED}'", _key(copy)).fetchone()
            if row:
                copy["label"] = row[0] if row[0] in FOLDERS else REVIEW   # an earlier version moved only there, and noted no target
        if snapshot not in kept:
            copy["earlier"] = int(copy["label"] != PASS)
    return list(found.values())


def _other_place(copy, label, place):
    """A listed file (``copy``) and what the receipt of its inspection says of it. Two different folders: not known. What
    the one does not say about the folders themselves the other may; for a file that may be in the pass folder the one that
    put it there counts. ``apart``: what the list said, or that the receipt says the pass folder."""
    if label and label != copy["label"]:
        copy["apart"] = PASS if label == PASS else copy["label"]
        if copy["label"] != PASS:
            copy["inside"] = place["inside"] if label == PASS else None
        copy["label"] = None
    elif copy["inside"] is None and copy["output"] in (None, place["output"]):
        copy["inside"] = place["inside"]
    for key in ("registration", "output"):
        copy[key] = copy[key] or place[key]


def _unlisted(db, run):
    """The photos of an inspection (``db``: its file, the ledger attached) with a receipt for the pass folder, or for one
    that is not known, and without a row in the list."""
    found = set()
    for table, column, snapshot in (("snapshots", "copiedLabel", "''"), ("export_copies", "label", "r.snapshot")):
        columns = {row[1] for row in db.execute(f"pragma main.table_info({table})")}
        if columns:
            label = f"r.{column}" if column in columns else "null"
            done = "(r.copied=1 or r.copiedStage is not null) and" if "copiedStage" in columns else "r.copied=1 and"
            found |= {row[0] for row in db.execute(f"""
                select r.pid from main.{table} r where {done if table == "snapshots" else ""}
                ({label} is null or {label}='{PASS}') and not exists(
                select 1 from mes.copy_files c where c.run=? and c.pid=r.pid and c.snapshot={snapshot})""", (run,))}
    return found


def _moved_by_receipt(db, run):
    """``(verdict folder, that folder itself, photo, publication, file name)`` of the files that ``out_by_receipts`` took out of the pass
    folder while the ledger could not be read, and that the list still has there. Only of these is it known that the server
    moved them and why. Any other file that the receipt has in another folder than the list may lie there for a decision that
    was lost: where it lies is looked up, and a person says what becomes of it (``look``)."""
    found = []
    for table, label, inside, snapshot in (("snapshots", "copiedLabel", "copiedInside", "''"),
                                           ("export_copies", "label", "inside", "r.snapshot")):
        columns = {row[1] for row in db.execute(f"pragma main.table_info({table})")}
        name = "copiedName" if table == "snapshots" else "name"
        if {BY_RECEIPT, inside} <= columns:
            file = f"r.{name}" if name in columns else "null"
            found += db.execute(f"""select r.{label},r.{inside},r.pid,{snapshot},{file} from main.{table} r join mes.copy_files c
                                    on c.run=? and c.pid=r.pid and c.snapshot={snapshot}
                                    where c.label='{PASS}' and c.published=1 and r.{BY_RECEIPT} is not null
                                    and r.{label} in ('{REJECT}','{REVIEW}')""", (run,)).fetchall()
    return found


def _brought_together(db, run, taken):
    """In the write transaction of the inspection and the ledger: the list says of these files what their receipts say, and
    they follow their records again like every other."""
    for label, inside, pid, snapshot, name in taken:
        name = name if name and plain(name) else None
        changed = db.execute("""update mes.copy_files set label=?,inside=?,entering=0,name=coalesce(?,name),
                                exact=case when ? is null then exact else 1 end
                                where run=? and pid=? and snapshot=? and label=?""",
                             (label, inside, name, name, run, pid, snapshot, PASS)).rowcount
        if changed:
            if name:
                db.execute(f"update mes.live_copy_returns set name=? where {_ROW}", (name, run, pid, snapshot))
            _mark(db, pid, snapshot, None)


def _not_now(project, root, exc=None):
    """Could the file of this inspection only not be read just now (``exc``: what reading it raised; None: it is there and does
    not open)? Then it is asked again in the next round. One that the loop has found unreadable is named there, and the whole
    list is compared when it opens (``unstarted.inspections_again``)."""
    from . import unstarted

    if root.name in unstarted.unreadable_inspections(project):
        return False
    exc = exc or unstarted.does_not_open(root)
    return isinstance(exc, OSError) or unstarted.passing(exc) or unstarted.closed(exc)


def list_receipts(project, state, only=None):
    """At the comparison of a start, once the settings (``state``) were read: a pass file that only the receipt of its
    inspection knows is put into the list, which that comparison and every round after it read. An earlier version kept no
    list, and a ledger that was lost took it along. A file in another folder stays where it is until somebody acts on its
    photo, as an upgrade always left it. The other way round, an inspection without the receipt of a per-verdict copy that is
    on the list gets it. Returns the files that were listed (``_key``). An inspection that cannot be read now is asked again
    in the next round (``_unread_runs``, ``only``)."""
    from . import inspection, unstarted

    unread = set()
    home, deleted, listed = inspection.home(project), inspection.deleted_run_ids(state), set()
    for root in sorted(home.iterdir()) if home.is_dir() and not home.is_symlink() else ():
        if only is not None and root.name not in only or root.name in deleted or root.name.startswith(".") or root.is_symlink():
            continue
        if not store.run_file(root):
            if _not_now(project, root):
                unread.add(root.name)
            continue
        try:
            with _open(project, root.name) as (db, _):
                left, without = sorted(_unlisted(db, root.name)), _without_receipt(db, root.name)
                taken = _moved_by_receipt(db, root.name)
            for snapshot in without:
                _receipt_from_list(project, root.name, snapshot)
            for start in range(0, len(left), LISTED_AT_ONCE):
                with _open(project, root.name, write=True) as (db, _):
                    for pid in left[start:start + LISTED_AT_ONCE]:
                        listed.update(_list(db, root, pid))
            if taken:
                with _open(project, root.name, write=True) as (db, _):
                    _brought_together(db, root.name, taken)
        except Exception as exc:   # one inspection that cannot be read stops no other
            if only is None:
                logging.getLogger(__name__).exception("The copied files of an inspection could not be listed")
            if _not_now(project, root, exc) or store.run_file(root) and not _damaged(project, root):
                unread.add(root.name)   # a damaged one is named where it is started
    with _guard:
        _unread_runs.pop(str(store.v2_dir(project)), None)
        if unread:
            _unread_runs[str(store.v2_dir(project))] = unread
    return listed


def _without_receipt(db, run):
    """The per-verdict copies that were published and whose receipt a stop kept from the inspection."""
    known = ({row[0] for row in db.execute("select distinct snapshot from main.export_copies")}
             if db.execute("select 1 from main.sqlite_master where name='export_copies'").fetchone() else set())
    return {row[0] for row in db.execute(
        "select distinct snapshot from mes.copy_files where run=? and snapshot!='' and published=1", (run,))} - known


def out_by_receipts(project):
    """In a round of the follow-up loop, for a project whose decision ledger cannot be read (``unstarted.ledger_lost``): the
    list is in that ledger, so its pass files leave the pass folder by what the receipts of its inspections name. The
    receipt says then where the file lies and that the server took it out for this (``BY_RECEIPT``), and the comparison of the next
    start brings the file and the list together (``list_receipts``). What a receipt names and is not found, or cannot be moved
    now, is shown as lying in the pass folder (``left_by_receipts``) and tried again. A copy without a receipt that can be read
    (its inspection was deleted, or cannot be read either) is known to nobody; the message of the project sends a person to
    the folder.

    The files of every inspection leave first, by renames. Then each is looked at and its receipt written, for ``TURN_SECONDS`` in
    a round: the other projects of the loop do not wait for it."""
    from . import inspection, unstarted

    if not line_outputs_allowed():
        return
    key, began = str(store.v2_dir(project)), time.monotonic()
    if key not in _by_receipts:
        if began < _retry_at.get(key, 0):
            return
        _retry_at[key] = began + RETRY_SECONDS
        home, waiting, took = inspection.home(project), deque(), set()
        for root in sorted(home.iterdir()) if home.is_dir() and not home.is_symlink() else ():
            if root.name.startswith(".") or root.is_symlink() or not store.run_file(root):
                continue
            with unstarted.logged(key, f"The copied files of inspection {root.name} could not be found"):
                copies = _by_receipt(root)
                took |= _out_together(project, copies)
                waiting.extend((root, copy) for copy in copies)
        _by_receipts[key] = waiting, took, []
    waiting, took, left = _by_receipts[key]
    before = {_key(item): item["at"] for item in _left.get(key, ())}
    while waiting:
        (root, copy), known = waiting.popleft(), False
        with unstarted.logged(key, f"The copied files of inspection {root.name} could not be recorded"):
            known = _took_by_receipt(project, root, copy, _key(copy) in took)
        if not known:
            left.append(dict(copy, detail=copy.get("detail"), at=before.get(_key(copy)) or datetime.now(timezone.utc).isoformat()))
        if time.monotonic() - began > TURN_SECONDS:
            break
    asked = {_key(copy) for _, copy in waiting}
    _left[key] = left + [item for item in _left.get(key, ()) if _key(item) in asked]
    if not waiting:
        del _by_receipts[key]


def _out_together(project, copies):
    """The keys of those that left the pass folder for the review folder by renames, before any of them is looked at
    (``_leave``). Only where the folder is known to be the one they were put in, and the name is free there."""
    groups, out = {}, set()
    for copy in copies:
        if copy["label"] == PASS and copy["published"] and copy["output"] and plain(copy["name"]):
            groups.setdefault((copy["snapshot"], *_folder_of(copy)), []).append(dict(copy, target=REVIEW))
    for rows in groups.values():
        first = rows[0]
        if len(rows) < 2 or _locate(project, first):
            continue
        found = _in_time(first["open"], partial(_ways_out, project, first, rows, False), MOVE_SECONDS)
        ways = [(row, folder, goes) for row, folder, goes in (found[0] == FOUND and found[1] or ()) if goes == row["name"]]
        while ways:
            given_up = threading.Event()
            found = _in_time(first["open"], partial(_renamed_out, project, first, ways[:LEFT_AT_ONCE], given_up), MOVE_SECONDS, given_up)
            if found[0] != FOUND or not found[1][0]:
                break
            out.update(map(_key, found[1][1]))
            ways = ways[found[1][0]:]
    return out


def _took_by_receipt(project, root, copy, took):
    """What became of one file, into its receipt. ``took``: it left with the others. False: it may lie in the pass folder
    still, and ``copy["detail"]`` says why."""
    from . import inspection

    row, known = dict(copy, seen={}, receipt=True), copy["label"] == PASS
    found = _locate(project, row) or _bounded(project, {**row, "target": None}, known)
    if found[0] == FOUND and found[2] == PASS:
        took = True
        found = _bounded(project, {**row, "target": REVIEW}, known)
    state, detail, place = found
    if state == STAGED:
        return True   # it never became visible, and cannot any more: what becomes of its plan is asked with the ledger
    if place in (None, PASS):
        copy["detail"] = detail
        return False
    seen = row["seen"]
    name, inside = seen.get("name") or copy["name"], seen["inside"] if seen.get("place") == place else None
    with inspection.connection(root) as db:
        if copy["snapshot"]:
            exported(db, copy["snapshot"], copy["folder"], [(copy["pid"], name, place)], inside={place: inside})
        else:
            run_columns(db)
            copied(db, copy["pid"], place, name)
            db.execute("update main.snapshots set copiedInside=? where pid=?", (inside, copy["pid"]))
        if took:
            _mark(db, copy["pid"], copy["snapshot"], datetime.now(timezone.utc).isoformat())
    return True


def _by_receipt(root):
    """The files of one inspection that its own receipts have in the pass folder, or in one that they do not name. The
    inspection is read with an empty list beside it."""
    with closing(sqlite3.connect((root / "run.sqlite").resolve().as_uri() + "?mode=ro", uri=True, timeout=30)) as db:
        db.execute("attach database ':memory:' as mes")
        schema(db)
        db.commit()
        return [copy for pid in sorted(_unlisted(db, root.name)) for copy in _copies(db, root, pid)
                if copy["label"] in (None, PASS)]


def left_by_receipts(project, *, offset=0):
    """``issues`` while the ledger cannot be read: the files ``out_by_receipts`` could not take out of the pass folder."""
    left = _left.get(str(store.v2_dir(project)))
    if not left:
        return None
    return dict(missing=0, waiting=len(left), moved=0, acknowledged=0, settingsUnreadSince=None,
                folderChanged=sum(copy["detail"] == PLACE_CHANGED for copy in left),
                inPassFolder=len(left), warnsPhoto=len(left), passFolderMissing=0, items=[
                    dict(run=copy["run"], photoId=copy["pid"], publication=copy["snapshot"], name=copy["photo"], folder=copy["folder"],
                         state="waiting", at=copy["at"], file=_file(copy["name"], copy["snapshot"]), target=REVIEW,
                         place=None if copy["detail"] == PLACE_CHANGED else PASS, folderChanged=copy["detail"] == PLACE_CHANGED,
                         inPassFolder=True, warnsPhoto=True)
                    for copy in left[offset:offset + SHOWN]], next=offset + SHOWN if offset + SHOWN < len(left) else None)


def _list(db, root, pid):
    known = {row[0] for row in db.execute("select snapshot from mes.copy_files where run=? and pid=?", (root.name, pid))}
    copies = [copy for copy in _copies(db, root, pid) if copy["snapshot"] not in known and copy["label"] in (None, PASS)]
    if copies:
        row = db.execute("select body from mes.decisions where id=?", (f"{root.name}-{pid}",)).fetchone()
        record = record_recovery.readable(row[0]) if row else None
        now = Now(PASS, None, depends=not record or record.get("verdict") == PASS, pixels=(record or {}).get("pixels"))
        for copy in copies:
            _put(db, copy, copy["label"], now, published=copy["published"])
    return map(_key, copies)


# ---------------------------------------------------------------- where a file belongs now

@dataclass(frozen=True)
class Now:
    """Where the file of one record belongs."""
    label: str
    why: str | None         # the reason of a record that is no pass now
    depends: bool = False   # the record says pass: something outside it can decide that it is none now
    quiet: bool = False     # it is held by the project, not by anything about the part
    pixels: str | None = None


def verdict_now(project, db, state, run, pid, *, stops=None, body=None, asker=None, snapshot=None):
    """The current verdict of a ledger record, as every list shows it: the stored word, and for a pass the second
    person (``decision_records.pass_held``) and every condition of ``pass_stops``. What cannot be read is no pass.
    The record outlives its inspection, so the copies of a deleted one follow too. ``db`` has the ledger attached.
    ``asker``: gets what a pass rests on, as ``asker.rests`` (``pass_stops.Stops.rests``). ``snapshot``: the file this is
    asked for. After a restore a pass can wait for a person although every list shows it, and then only a file that lay in
    the pass folder before stays there (``restored_passes.holds_copy``)."""
    from . import pass_stops, restored_passes, verdicts

    if body is None:
        row = db.execute("select body from mes.decisions where id=?", (f"{run}-{pid}",)).fetchone()
        body = row[0] if row else None
    try:
        record = stored_values.record(json.loads(body))
        decision_reasons.neutral_record(record)   # everybody may read the lists of the copies (R308)
        said, pixels = record.get("verdict"), record.get("pixels")
    except (TypeError, ValueError, AttributeError):
        return Now(REVIEW, pass_stops.UNREADABLE, depends=True, quiet=True)
    if said != PASS:
        reason = stored_values.UNREADABLE if stored_values.marks(record) else next(reversed(record["reasons"]), None)
        return Now(REJECT if said == REJECT else REVIEW, reason, pixels=pixels)
    if project is None or state is None:
        return Now(REVIEW, pass_stops.UNREADABLE, depends=True, quiet=True, pixels=pixels)
    held = decision_records.pass_held(record, state)
    if held is not None:
        return Now(REVIEW, next(iter(held), SECOND_CHECK_PENDING), depends=True, pixels=pixels)
    stops = stops or pass_stops.Stops(project, state, db)
    why = stops.reason(record)
    if asker is not None:
        asker.rests = stops.rests()
    if why is None and restored_passes.holds_copy(db, f"{run}-{pid}", snapshot):
        why = restored_passes.HELD
    label = pass_stops.current(PASS, why)
    return Now(label, why, depends=True,
               quiet=bool(why) and why not in (verdicts.CONFLICT, verdicts.DELETED_REJECT, pass_stops.NOT_CARRIED), pixels=pixels)


def _rejected_since(body, stops):
    """Of a pass the project holds: did a person reject the same picture elsewhere? The hold is the first reason then,
    and says nothing about the part."""
    try:
        return stops.rejected(json.loads(body))
    except (TypeError, ValueError, AttributeError, KeyError):
        return False


def _only_a_moment(body, why, stops):
    """Nothing ends this pass but that the drift watch, or its inspection, cannot answer for a moment (``pass_stops.Stops.momentary``)."""
    try:
        return stops.momentary(json.loads(body), why)
    except (TypeError, ValueError, AttributeError, KeyError):
        return False


def _standing(project, db, root, state, run, pid, gate=None, *, snapshot, asker=None):
    """The same for one photo, where its inspection is there to be asked as well: a file goes into the pass folder, or
    stays in it, only while the inspection and the ledger both say pass. ``gate``: the open store of the drift watch at the
    last check (``drift_gate.commit``)."""
    from . import inspection, pass_stops

    now = verdict_now(project, db, state, run, pid, asker=asker, snapshot=snapshot,
                      stops=pass_stops.Stops(project, state, db, gate) if gate is not None and state is not None else None)
    if now.label != PASS or root is None:
        return now
    if db.execute("select 1 from main.photos where id=? and result is not null", (pid,)).fetchone():
        spec = stored_values.run_spec(db)
        label = inspection.watch_copy_label(root, db, pid, -1, recipe=inspection.photo_recipe(db, spec, pid), project=project,
                                            asker=asker, gate=gate, snapshot=snapshot)
        if label == PASS:
            return now
        return replace(now, label=label if label in FOLDERS else REVIEW, why=pass_stops.UNREADABLE, depends=True)
    return replace(now, label=REVIEW, why=pass_stops.UNREADABLE, depends=True)


# ---------------------------------------------------------------- the queue

def _undone(body):
    """Is the last word on the photo no judgement of it? An undo says nothing about it: what stood before it stands again. Nor
    does an entry that the one reader (``history_entries``) does not take."""
    from . import history_entries

    record = record_recovery.readable(body) or {}
    history = record.get("overrideHistory")
    if not history:
        return False   # a person answered a region
    if not isinstance(history, list) or not history_entries.accepted(
            history[-1], len(history), photo=record.get("rowId"), graded=history_entries.graded(record)):
        return True
    return history[-1]["event"] == "undo"


def take_back(project, db, root, pid, reason, actor=None, *, upgrade=False, state=None, leaving=False, compared=False,
              judged=False):
    """Inside the run's write transaction, with the ledger attached and the photo's record saved.

    Queue every copied file of this photo that is not in the folder of its current verdict, and every file of the same
    picture in another inspection whose verdict changed with it. An ended pass leaves first. ``settle`` checks the result
    after the commit. A stop can leave a pass outside the pass folder. ``project`` also names the store whose queue is waiting; an
    upgrade step that has no project at hand passes None and settles through ``after_upgrade``. ``state``: the
    project's, when the caller already holds it (with a change that is about to be saved, or for many photos).
    ``leaving``: nobody decided anything (an upgrade, a comparison of stored records): only a file that has to leave
    the pass folder is moved; the other copies of earlier versions stay where they are. ``compared``: the same, but the
    file may go anywhere (``_queue``). ``judged``: a person judged this photo now. Only that, and no undo, lets a copy that
    an earlier version left outside the pass folder go into it, or one that was found elsewhere (``ELSEWHERE``).
    """
    copies = _copies(db, root, pid)
    row = db.execute("select body from mes.decisions where id=?", (f"{root.name}-{pid}",)).fetchone()
    same = [] if leaving or project is None or row is None else _same_picture(db, row[0], root.name, pid)
    if not copies and not same:
        return False
    given = state is not None
    if project is not None and not given:
        state = _settings(project)
    judged = judged and row is not None and not _undone(row[0])
    withdrawals = []
    if copies:
        # The inspection is asked with the saved settings, which do not have the caller's change yet. Both are asked
        # again when the file is moved.
        for copy in copies:
            now = (verdict_now(project, db, state, root.name, pid, snapshot=copy["snapshot"]) if given
                   else _standing(project, db, root, state, root.name, pid, snapshot=copy["snapshot"]))
            if copy.get("apart") and now.depends and not judged:
                copy["label"] = copy["apart"]   # nobody judged the photo: no reason to follow the file wherever it is
            if _queue(db, copy, now, reason, actor, upgrade=upgrade, leaving=leaving, compared=compared, judged=judged):
                withdrawals.append((copy, now.label))
    for copy in same:
        now = verdict_now(project, db, state, copy["run"], copy["pid"], snapshot=copy["snapshot"])
        if _queue(db, copy, now, now.why or reason, actor):
            withdrawals.append((copy, now.label))
    if withdrawals:
        if project is not None and not compared and not leaving:
            _before_commit(project, db, withdrawals)
        _wait_for(project)
    return bool(withdrawals)


def copied_photos(db, run):
    """The photos of an inspection that have a copy anywhere. ``db``: the inspection, with the ledger attached."""
    found = {row[0] for row in db.execute("select pid from mes.copy_files where run=?", (run,))}
    for table, where in (("snapshots", " where copied=1"), ("export_copies", "")):
        if db.execute("select 1 from main.sqlite_master where name=?", (table,)).fetchone():
            found |= {row[0] for row in db.execute(f"select pid from main.{table}{where}")}
    return found


def to_move(project, identifiers, *, into_pass_folder):
    """How many files of these records lie in a pass folder now, or with ``into_pass_folder`` in another verdict folder: the
    folders themselves are asked, and a file that was taken is in none. None: a folder does not answer. The files of a
    deleted inspection are in the list (``mes.copy_files``)."""
    from . import inspection, unstarted

    photos = {}
    for run, _, pid in (identifier.rpartition("-") for identifier in identifiers):
        if pid.isdecimal():
            photos.setdefault(run, set()).add(int(pid))
    files, directory = {}, store.v2_dir(project)
    if not photos:
        return 0
    with decision_records.connection(directory) as ledger:
        listed = [copy for copy in _listed(ledger, "1") if copy["pid"] in photos.get(copy["run"], ())]
    for copy in listed:
        files[_key(copy)] = copy
    for run, pids in photos.items():
        root = inspection.home(project) / run
        if root.is_symlink() or os.path.islink(root / "run.sqlite") or not store.run_file(root):
            continue
        if unstarted.does_not_open(root):
            return None   # neither does an inspection that names files of its own
        with closing(sqlite3.connect((root / "run.sqlite").resolve().as_uri() + "?mode=ro", uri=True, timeout=30)) as db:
            record_recovery.as_text(db, directory)
            db.execute("attach database ? as mes", ((directory / decision_records.FILE).resolve().as_uri() + "?mode=ro",))
            for pid in pids & copied_photos(db, run):
                files.update((_key(copy), copy) for copy in _copies(db, root, pid))
    found, folders = 0, {}
    for copy in files.values():
        if not (into_pass_folder and copy["earlier"]):
            folders.setdefault(copy["folder"], []).append(copy)
    for folder, copies in folders.items():
        state, places, _ = _in_time(folder, lambda: _all_there(project, folder, copies), MOVE_SECONDS)
        if state != FOUND:
            return None
        found += sum((place != PASS) if into_pass_folder else (place == PASS) for _, place in places if place)
    return found


def _all_there(project, folder, copies):
    """``(file, the verdict folder it lies in)`` of these files of one output folder, None for one that is not there. It
    fails when another folder is connected in the place of the one a file was put in, or its pass folder is away: then
    where that file is cannot be told. The folders are listed one after the other, and the mover can rename a file into one
    that was listed already: a file that is in none is looked for once more before it counts as taken."""
    places, kept, by, again = [], {}, {}, set()

    def lies(snapshot, name):
        return next((place for place, names in kept[snapshot].items() if name in names), None)

    try:
        for copy in copies:
            by.setdefault(copy["registration"], []).append(dict(copy))
        for mine in by.values():
            if blocked := _locate(project, mine[0]):
                return FAILED, blocked[1], None
            with _output(project, mine[0]["open"] or folder) as opened:
                output = opened[1]
                for copy in mine:
                    snapshot = copy["snapshot"]
                    if not plain(copy["name"]) or snapshot and not plain(snapshot):
                        continue
                    if snapshot not in kept:
                        kept[snapshot] = _names(output, snapshot)
                    name = _name_there(output, copy, copy["exact"])
                    if lies(snapshot, name) is None and snapshot not in again:
                        again.add(snapshot)
                        kept[snapshot] = _names(output, snapshot)
                    place = lies(snapshot, name)
                    copy["owner"] = mine[0]["owner"]
                    if _original(copy, opened, output, _inside(output, copy)) is False or (
                            place is None and copy["label"] in (None, PASS) and copy["inside"]
                            and _names_whole(output, snapshot) and PASS not in kept[snapshot]):
                        return FAILED, PLACE_CHANGED, None
                    places.append((copy, place))
        return FOUND, places, None
    except ApiV2Error as exc:
        return FAILED, exc.code, None
    except (OSError, sqlite3.Error) as exc:
        return FAILED, type(exc).__name__, None


def _names_whole(output, snapshot):
    """Is the folder there that holds the verdict folders? (The folder of a per-verdict copy can be taken as a whole.)"""
    return not snapshot or _entry(output, snapshot) is not None


def _names(output, snapshot):
    """What each verdict folder holds, the pass folder first."""
    found, opened = {}, []
    try:
        if snapshot:
            opened.append(os.open(snapshot, _DIRECTORY, dir_fd=output))
        for folder in FOLDERS:
            try:
                opened.append(os.open(folder, _DIRECTORY, dir_fd=opened[0] if snapshot else output))
            except FileNotFoundError:
                continue
            except NotADirectoryError:
                if stat.S_ISLNK(os.stat(folder, dir_fd=opened[0] if snapshot else output, follow_symlinks=False).st_mode):
                    raise   # it leads somewhere else: what lies there is not known
                continue   # a file in the place of the folder: no copy lies in it
            found[folder] = set(os.listdir(opened[-1]))
    except FileNotFoundError:
        pass   # the whole folder of that copy was taken
    finally:
        for directory in opened:
            os.close(directory)
    return found


def line_word_changed(project, db, pixels):
    """A line decision is durable with the withdrawal of every affected pass copy on this picture.

    An inspection calls take_back with its own run and photo. The line has no inspection to call it for.
    Only the indexed picture is read here. Its copies leave before commit, just as for an inspection.
    """
    copies = _listed(db, "pixels=? and (label=? or entering=1 or label is null)", (pixels, PASS))
    if not copies:
        return
    state, answers = _settings(project), {}
    for copy in copies:
        key = _key(copy)
        if key not in answers:
            answers[key] = verdict_now(project, db, state, *key[:2], snapshot=key[2])
        now = answers[key]
        if now.label != PASS and _queue(db, copy, now, now.why or "decision_changed", "server", compared=True):
            _before_commit(project, db, [(copy, now.label)])
            _wait_for(project)


def _same_picture(db, body, run, pid):
    try:
        pixels = json.loads(body).get("pixels")
    except (ValueError, AttributeError):
        return []
    return _listed(db, "pixels=? and not (run=? and pid=?)", (pixels, run, pid)) if pixels else []


def _wait_for(project):
    if project is not None:
        with _guard:
            _waiting.add(str(store.v2_dir(project)))


_ROW = "run=? and pid=? and publication=?"


def _key(copy):
    """Of one file in the queue (``_ROW``)."""
    return copy["run"], copy["pid"], copy["snapshot"]


def _queue(db, copy, now, reason, actor, *, upgrade=False, leaving=False, again=True, compared=False, listed=False, judged=False):
    """Queue one file unless it lies where its record belongs. ``again``: look once more for a file that was reported
    as gone (a folder that was empty because its drive was not there). ``compared``: the comparison of the list asks,
    and nobody decided anything: a move that waits already keeps who asked for it, why and when. ``listed``: the start
    has only just found the file by its receipt (``LISTED``). ``judged``: a person has just said what this photo is. The file
    of a pass that was found in another folder (``ELSEWHERE``) goes into the pass folder only then, also when the finding
    was acknowledged: a decision that was lost may have put it there."""
    row = db.execute(f"select state,detail,ackAt from mes.live_copy_returns where {_ROW}", _key(copy)).fetchone()
    state, detail, dealt_with = row or (None, None, None)
    if state == FAILED and detail in _BY_HAND and dealt_with:
        return False   # a person took the file out and recorded it: the server has nothing to move
    if state == UNCLEAR and (now.label == PASS or now.quiet):
        return False   # the photo was a pass and nothing was said about the part: what a person was told stands
    away = db.execute(f"select 1 from mes.copy_findings where {_ROW} and kind='{ELSEWHERE}' and settledAt is null",
                      _key(copy)).fetchone() is not None
    if away and not judged and (now.label == PASS or now.quiet):
        return False
    if away and (judged or not now.depends):
        _settled(db, copy, ELSEWHERE)
    if copy["earlier"] and judged and state != MISSING:
        copy["earlier"] = 0
        _put(db, copy, copy["label"], now, published=copy["published"], entering=copy["entering"])
    # What an earlier version left outside the pass folder stays in its folder until somebody judges its photo, whatever
    # the settings make of its record meanwhile: only the pass folder has to be left.
    if copy["earlier"] and (now.label == PASS or copy["label"] not in (None, PASS)) and state not in (PENDING, FAILED):
        db.execute("update mes.copy_files set depends=? where run=? and pid=? and snapshot=?", (int(now.depends), *_key(copy)))
        return False   # an earlier version left it where it is; where its receipt does not say, it is looked for when the pass ends
    if leaving and (state not in (None, MOVED) or copy["label"] not in (None, PASS) or now.label == PASS):
        return False
    if (state not in (PENDING, FAILED) and copy["label"] == now.label and copy["published"] and not copy["entering"]
            and not (judged and (away or now.label == PASS))):
        db.execute("update mes.copy_files set depends=? where run=? and pid=? and snapshot=? and depends!=?",
                   (int(now.depends), copy["run"], copy["pid"], copy["snapshot"], int(now.depends)))
        return False
    if compared and state in (PENDING, FAILED):
        db.execute("update mes.copy_files set depends=? where run=? and pid=? and snapshot=?", (int(now.depends), *_key(copy)))
        db.execute(f"update mes.live_copy_returns set target=? where {_ROW} and target is not ?", (now.label, *_key(copy), now.label))
        return False
    if state == MISSING or (state, detail) == (GONE, REPLACED):
        # Keep the observation and its acknowledgement, but only a current withdrawal warns.
        db.execute(f"update mes.live_copy_returns set target=?,recheck=max(recheck,?) where {_ROW}",
                   (now.label, int(again), *_key(copy)))
        return again
    _put(db, copy, copy["label"], now, published=copy["published"], entering=copy["entering"])
    at = datetime.now(timezone.utc).isoformat()
    facts = dict(run=copy["run"], pid=copy["pid"], publication=copy["snapshot"], snapshot=copy["snapshot"] or None, name=copy["name"], photo=copy["photo"], folder=copy["folder"],
                 state=PENDING, reason=SECOND_CHECK_PENDING if now.why == SECOND_CHECK_PENDING else reason, actor=actor,
                 at=at, target=now.label, upgrade=LISTED if listed else int(upgrade and not copy["snapshot"]))
    changed = ",".join(f"{column}=excluded.{column}" for column in
                       ("name", "photo", "folder", "state", "reason", "actor", "at", "target"))
    db.execute(f"""insert into mes.live_copy_returns({','.join(facts)}) values({','.join('?' * len(facts))})
                   on conflict(run,pid,publication) do update set {changed}, settledAt=null, place=null,
                   detail=case when detail like '{NOT_FLUSHED}%' then detail end,
                   ackBy=null, ackAt=null, ackNote=null,
                   upgrade=case when upgrade={LISTED} then excluded.upgrade else max(upgrade,excluded.upgrade) end""",
               tuple(facts.values()))
    return True


def _settled(db, copy, *kinds):
    """The open findings of these kinds about a file are over: it lies where its record says, or a person decided."""
    db.execute(f"update mes.copy_findings set settledAt=? where {_ROW} and settledAt is null and kind in ({','.join('?' * len(kinds))})"
               f" and (kind!='{FOUND}' or movedAt is null and went is null)", (datetime.now(timezone.utc).isoformat(), *_key(copy), *kinds))


def _put(db, copy, label, now, *, published=1, entering=0):
    """Write where the file lies into the list, and what identifies its folders. ``published`` 0: it is still a plan."""
    row = dict(run=copy["run"], pid=copy["pid"], snapshot=copy["snapshot"], folder=copy["folder"], name=copy["name"],
               exact=int(copy["exact"]), photo=copy["photo"], label=label, pixels=now.pixels, published=int(published),
               depends=int(now.depends), stage=None if published else copy["stage"], entering=int(entering),
               earlier=int(bool(copy["earlier"]) and label != PASS),
               at=datetime.now(timezone.utc).isoformat(), **{key: copy[key] for key in _IDENTITY})
    changed = ",".join(f"{column}=excluded.{column}" for column in
                       ("label", "name", "exact", "published", "depends", "stage", "entering", "earlier", "inside"))
    db.execute(f"""insert into mes.copy_files({','.join(row)}) values({','.join('?' * len(row))})
                   on conflict(run,pid,snapshot) do update set {changed}, pixels=coalesce(excluded.pixels,pixels),
                   passInside=case when excluded.label='{PASS}' then excluded.inside
                                   when label='{PASS}' then inside else passInside end,
                   registration=coalesce(excluded.registration,registration), output=coalesce(excluded.output,output)""",
               tuple(row.values()))


def _settings(project):
    """The settings of the project, or None while they cannot be read: no file belongs in the pass folder then. Reading
    them where they are lost would leave empty ones behind."""
    from . import pass_stops

    return store.metadata(project)[0] if pass_stops.settings_read(project) else None


def _in_parts(directory, work, each):
    """Store many files in parts: ``each(ledger, one of work)`` until ``STORED_SECONDS`` are over, then somebody else can store a
    decision or accept a photo, and so on. NO OTHER WRITER WAITS FOR THE WHOLE. A stop between two parts leaves the rest out, so
    this is only for what is found again without it. Returns the sum of what ``each`` said."""
    work, stored = deque(work), 0
    while work:
        with decision_records.connection(directory) as db:
            db.execute("begin immediate")
            until = time.monotonic() + STORED_SECONDS
            while work:
                stored += each(db, work.popleft()) or 0
                if time.monotonic() >= until:
                    break
        if work:
            _others_write()
    return stored


def _others_write():
    time.sleep(OTHERS_SECONDS)


def compare(project, where="1", values=(), *, again=False, actor="server"):
    """Compare the listed files (``where``, of ``mes.copy_files`` as ``c``) with their records and queue what lies in
    another folder. Reads the ledger only; the inspection is asked when the file is moved. Where the settings of the
    project are lost (``pass_stops.settings_lost``) no pass can be confirmed, and its file goes to the review folder;
    while they only cannot be read for a moment nothing is moved. ``actor``: who changed what the passes rest on."""
    return _compare(project, _settings(project), where, values, again=again, actor=actor) or 0


def _now(project, db, state, run, pid, stops, body, but=None, *, snapshot):
    """``verdict_now`` for a file that lies somewhere already. ``but``: the questions of the same moment without the check of
    photo orientations that runs (``evaluation_orientation.but_for_the_check``). None: that check is the only open question of
    the pass. Its file stays where it is, in the pass folder or outside of it, until the check has answered."""
    from . import evaluation_orientation

    if but is None:
        return verdict_now(project, db, state, run, pid, stops=stops, body=body, snapshot=snapshot)
    with evaluation_orientation.but_for_the_check():
        now = verdict_now(project, db, state, run, pid, stops=but, body=body, snapshot=snapshot)
    if now.label != PASS or verdict_now(project, db, state, run, pid, stops=stops, body=body,
                                        snapshot=snapshot).label == PASS:
        return now
    return None


_PASSES = "c.depends=1"   # the files whose record says pass
_NO_KINDS = 0, {}, ()     # of ``_kinds``: nothing was compared yet


def _compare(project, state, where, values=(), *, again=False, listed=(), actor="server"):
    """``compare`` with the settings that were read. None: it is to be made again, because they cannot be read now, or
    because a record raised (what could be compared is queued then).
    ``listed``: the files this start has just put into the list."""
    from backend import release_gate
    from . import evaluation_orientation, pass_stops, unstarted

    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return 0
    if state is None and pass_stops.unread_since(project) is None:
        return None
    found, passes, failure, checking = [], [], None, evaluation_orientation.checking(project)
    with decision_records.connection(directory) as db:
        if whole := where in ("1", _PASSES):
            _kinds.pop(str(directory), None)
            _entered.pop(str(directory), None)
        if not db.execute(f"select 1 from mes.copy_files c where {where} limit 1", values).fetchone():
            return 0
        newest = db.execute("select max(rowid) from mes.copy_files").fetchone()[0]
        stops = pass_stops.Stops(project, state or {}, db)
        if state is not None and stops.unread:
            return None
        but = pass_stops.Stops(project, state or {}, db) if checking else None
        # All rows first: while they are read no decision can be stored, and each verdict is a question of its own.
        rows = db.execute(f"""select {','.join('c.' + column for column in _FILE)}, q.detail, q.target, coalesce(d.body,'')
                              from mes.copy_files c left join mes.decisions d on d.id=c.run||'-'||c.pid
                              left join mes.live_copy_returns q
                                on q.run=c.run and q.pid=c.pid and q.publication=c.snapshot and q.state='{GONE}'
                              where {where}""", values).fetchall()
        open_findings = set() if state is None else set(
            db.execute(f"select run,pid,publication from mes.copy_findings where {_NOT_MOVED}"))
        for row in rows:
            copy = dict(zip(_FILE, row))
            try:
                now = _now(project, db, state, copy["run"], copy["pid"], stops, row[-1], but, snapshot=copy["snapshot"])
            except Exception as exc:   # the others are compared all the same
                failure = exc
                if copy["label"] not in (None, PASS):
                    continue
                now = Now(REVIEW, pass_stops.UNREADABLE, depends=True, quiet=True)   # what cannot be asked is no pass
            if now is None:
                continue   # asked again when the check of the photo orientations has ended
            # Like the receiver, give an inspection that is temporarily closed one
            # round. An independent rejection of the same photo still takes effect.
            if (now.why == record_recovery.UNAVAILABLE and unstarted.waited_for(project, copy["run"])
                    and not _rejected_since(row[-1], stops)):
                continue
            if copy["label"] == now.label == PASS and _key(copy) in open_findings:
                passes.append(copy)   # found while the settings could not be read: it was a pass all along
            if state is not None and _key(copy) not in listed and _only_a_moment(row[-1], now.why, but or stops):
                # The drift watch says nothing for a moment, or somebody writes the inspection just now: what lies in the
                # pass folder stays until they can be asked.
                continue
            if now.quiet and row[-2] == now.label and not again and not _rejected_since(row[-1], stops):
                continue   # taken from the pass folder, and looked for since the project holds it
            if row[-3] == RELEASED and row[-2] == now.label and not again:
                continue   # it lies outside the pass folder of a folder that is not registered any more
            if (copy["earlier"] and (now.label == PASS or copy["label"] not in (None, PASS))
                    and int(now.depends) == copy["depends"]):
                continue
            if now.label != copy["label"] or int(now.depends) != copy["depends"]:
                found.append((copy, now))
        if whole:
            asked = but or stops
            with evaluation_orientation.but_for_the_check() if but else nullcontext():
                _kinds[str(directory)] = newest, asked.standing, pass_stops.ended_together(asked, asked.standing)
    if failure is not None:
        logging.getLogger(__name__).error("A record of the project %s could not be compared with its copies", project["id"],
                                          exc_info=failure)
    if not found and not passes:
        return None if failure is not None else 0

    def store_one(db, one):
        copy, now = one
        current = _listed(db, "run=? and pid=? and snapshot=?", _key(copy))
        if current != [copy]:   # somebody judged the photo or moved the file since it was read
            if now is None or not current:
                return 0
            copy, now = current[0], _asked_again(project, db, current[0], checking)
            if now is None:
                return 0   # only the check of the photo orientations is open, or the inspection is being written
        if now is None:
            return _settled(db, copy, FOUND)
        # Only an earlier version put the file of such a pass into the pass folder. The receiver has the number of these
        # passes (``notice_follow.CHANGES``), and a file that was taken since is no message of its own.
        by_release = now.why == release_gate.AUTOMATIC_PASS_CODE
        return _queue(db, copy, now, now.why or "decision_changed", actor, again=again, compared=True,
                      listed=by_release or _key(copy) in listed)

    # A stop between two parts leaves a shorter queue; nothing was moved for it, and the next start compares everything.
    queued = _in_parts(directory, [*((copy, None) for copy in passes), *found], store_one)
    if queued:
        _wait_for(project)
    return queued if failure is None else None


def _asked_again(project, db, copy, checking):
    from . import pass_stops

    try:
        state = _settings(project)
        stops, but = (pass_stops.Stops(project, state, db) if state is not None else None for _ in range(2))
        row = db.execute("select body from mes.decisions where id=?", (f"{copy['run']}-{copy['pid']}",)).fetchone()
        now = _now(project, db, state, copy["run"], copy["pid"], stops, None, but if checking else None,
                   snapshot=copy["snapshot"])
        if now is not None and now.why == record_recovery.UNAVAILABLE and row and _only_a_moment(
                row[0], now.why, but if checking and but else stops):
            return None   # somebody writes the inspection just now: the next comparison asks it
        return now
    except Exception:   # what cannot be asked is no pass
        return Now(REVIEW, pass_stops.UNREADABLE, depends=True, quiet=True)


def held_by_upgrade(db, root):
    """Inside the upgrade step's transaction, with the ledger attached. Returns how many copies it queued.

    The step holds stored predictions that can no longer be relied on (an unusable original, a model whose
    inputs are blocked) without a person. A watch of the earlier version may have copied such a photo as a
    pass, and that version moved nothing. Only a photo that would still be a pass without the hold is
    queued: any other photo was copied elsewhere, and a copy that is simply gone from another folder is
    not a pass that went on.
    """
    from . import inspection, inspection_evidence
    from .inspection_counts import INVALIDATED

    if not (db.execute("select 1 from main.sqlite_master where name='snapshots'").fetchone()
            and db.execute("select 1 from main.sqlite_master where name='run'").fetchone()):
        return 0
    spec = stored_values.run_spec(db)
    if not (spec.get("watch") or {}).get("copyTo"):
        return 0
    queued = 0
    factory, db.row_factory = db.row_factory, sqlite3.Row  # the helpers below read columns by name
    try:
        planned = " or copiedStage is not null" if "copiedStage" in _receipt_columns(db) else ""
        rows = db.execute(f"""select p.*, e.details as heldDetails from main.photos p
                              join main.evidence e on e.pid=p.id
                              where p.result is not null and p.id in ({INVALIDATED})
                              and p.id in (select pid from main.snapshots where copied=1{planned})""").fetchall()
        for row in rows:
            facts, _ = inspection_evidence.interpreted(row["heldDetails"])
            before = {key: value for key, value in facts.items()
                      if key not in ("inputIssue", "modelInputIssue", "needsReview")}
            item = inspection.values({key: row[key] for key in row.keys() if key != "heldDetails"})
            recipe = inspection.photo_recipe(db, spec, row["id"])
            if inspection.live_copy_label(item, before, recipe, -1) != inspection.LABEL["OK"]:
                continue
            queued += take_back(None, db, root, row["id"],
                                UPGRADE_INPUT if facts.get("inputIssue") else UPGRADE_MODEL, upgrade=True, leaving=True)
    finally:
        db.row_factory = factory
    return queued


def after_upgrade(root):
    """Right after an upgrade step committed: carry out the moves it queued for this inspection's project."""
    folder = root.parent.parent
    try:
        manifest = json.loads((folder.parent / "project.json").read_text(encoding="utf-8"))
        project = dict(id=manifest["id"], task=manifest["task"], project_dir=str(folder.parent))
    except (OSError, ValueError, KeyError):
        return 0  # the queue is on record: the delivery loop and the next start carry it out
    with _guard:
        _waiting.add(str(store.v2_dir(project)))
    return settle(project)


def _owner(project):
    # The registry of server folders belongs to the installation, next to the projects.
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        project_dir=str(Path(project["project_dir"]).parent))))


def _output(project, folder):
    from . import inspection_folders

    if "outputs" in project:   # a return to the previous release (return_copies), outside the server and its settings
        path = project["outputs"].get(folder)
        if path is None:
            raise ApiV2Error(422, "folder_missing", "서버에 해당 폴더가 없습니다.")
        return inspection_folders.open_directory(path, "output", allowed=[Path(path)], own=inspection_folders.own_folders(_owner(project)))
    return inspection_folders.registered(_owner(project), "output", folder, use=dict(
        project=project["project_dir"], watch=False, copying=True, limit=MOVE_SECONDS), former=True)


def _started(root, snapshot=None):
    """When the watch started, or a per-verdict copy was made: the registration that had its folder's name at that
    moment received the copies. None when the inspection cannot say it."""
    if root.is_symlink() or not store.run_file(root):
        return None
    try:
        with closing(sqlite3.connect((root / "run.sqlite").resolve().as_uri() + "?mode=ro", uri=True, timeout=0)) as db:
            spec = stored_values.run_spec(db)
            made = (db.execute("select at from export_copies where snapshot=? limit 1", (snapshot,)).fetchone()
                    if snapshot and db.execute("select 1 from sqlite_master where name='export_copies'").fetchone() else None)
        return datetime.fromisoformat(made[0] if made else spec["createdAt"]).timestamp()
    except (sqlite3.Error, KeyError, TypeError, ValueError):
        return None


def _whereabouts(project, row):
    from . import inspection, inspection_folders

    started = None if row.get("registration") else _started(inspection.home(project) / row["run"], row.get("snapshot"))
    with inspection_folders.registry(_owner(project)) as db:
        return inspection_folders.whereabouts(db, row["folder"], started, row.get("registration"))


def _locate(project, row):
    """The registration of the folder this file was put in, into ``row``: the name it has now (``open``), its id
    (``owner``) and where it is on the server (``path``). None, or why the folder may not be opened, as a move is answered."""
    try:
        where = _whereabouts(project, row)
    except (ApiV2Error, OSError, sqlite3.Error) as exc:
        return FAILED, getattr(exc, "code", type(exc).__name__), None
    row.update(open=where["name"], owner=where["id"], path=where["output"])
    # Nothing says that a folder of an unknown name was released: it stays waiting.
    return (FAILED, RELEASED, None) if where["id"] is not None and where["name"] is None else None


def _same_folder(recorded, fd):
    """The folder on record and the open one: "same", "other", "inode" (only the device number differs: a network
    share gets a new one with every connection), or None when nothing was recorded or nothing is there to compare."""
    if not recorded or fd is None:
        return None
    now = identity(fd) if isinstance(fd, int) else fd
    if recorded == now:
        return "same"
    return "inode" if recorded.split(":")[1] == now.split(":")[1] else "other"


def _original(row, opened, fd, inside=None):
    """Is this the folder the file was put in? True, False, or None when what is on record does not decide it. A folder
    that is not the registered one (``inspection_folders.MARK``) is not.

    ``inside``: the verdict folder below it that the file was put in, when it is there (``_inside``). The inode number of the
    output alone is not enough (the top folders of two file systems can have the same one): the other has to agree as well."""
    output, folder = _same_folder(row.get("output"), fd), _same_folder(row.get("inside"), inside)
    registration = getattr(opened, "registration", None)
    expected = {row.get("registration"), row.get("owner")} - {None}
    if output != "same" and registration is not None and expected and registration not in expected:
        return False  # another registration that has the name now
    if "other" in (output, folder) or getattr(opened, "mark", None) in _NOT_OURS:
        return False
    return True if output == "same" or output == "inode" and folder in ("same", "inode") else None


_NOT_OURS = ("missing", "other")   # ``OpenedFolder.mark``


def _inside(output, row, name=None):
    """The identity of the verdict folder a file was put in (``name``: of another one), or None when it is not there."""
    opened = []
    try:
        if row.get("snapshot"):
            opened.append(os.open(row["snapshot"], _DIRECTORY, dir_fd=output))
        opened.append(os.open(name or row.get("label") or PASS, _DIRECTORY, dir_fd=opened[-1] if opened else output))
        return identity(opened[-1])
    except OSError:
        return None
    finally:
        for directory in opened:
            os.close(directory)


_DIRECTORY = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)


def _places(parent, name, target=None, *, folders=FOLDERS):
    """The verdict folders the file lies in, the pass folder first. A folder that cannot be read is an error, never
    "not there"; only a file that has to leave the pass folder leaves it whatever the other folders are like."""
    found = []
    for folder in folders:
        try:
            directory = os.open(folder, _DIRECTORY, dir_fd=parent)
        except FileNotFoundError:
            continue
        except OSError:
            if PASS in found and target in (REVIEW, REJECT):
                continue
            raise
        try:
            os.stat(name, dir_fd=directory, follow_symlinks=False)
            found.append(folder)
        except FileNotFoundError:
            pass
        finally:
            os.close(directory)
    return found


def _flush(*files):
    """The drive has what was written, or this raises. Some network shares cannot flush a folder: they say so."""
    for file in files:
        if file is None:
            continue
        try:
            os.fsync(file)
        except OSError as exc:
            if exc.errno not in _CANNOT_FLUSH:
                raise


def _flush_folder(parent, *names):
    """The same for verdict folders by their name; one that is not there holds nothing."""
    opened = []
    try:
        for name in names:
            try:
                opened.append(os.open(name, _DIRECTORY, dir_fd=parent))
            except FileNotFoundError:
                continue
        _flush(*opened)
    finally:
        for directory in opened:
            os.close(directory)


def _entry(folder, name):
    try:
        return os.stat(name, dir_fd=folder, follow_symlinks=False)
    except FileNotFoundError:
        return None


class _NotFlushed(OSError):
    """The file has left its folder for ``folder``, and the drive has not said that it has the move."""

    def __init__(self, exc, folder):
        super().__init__(exc.errno, exc.strerror)
        self.folder = folder


def _other_name(directory, name, place, *, there=False):
    """A free name for a file from the folder ``place`` whose own name another file has. The number of its inspection
    and photo stays in front. ``there``: the last such name that a file has already, or None."""
    from . import inspection

    last = None
    number = re.match(r"(?:[0-9a-f]{32}-)?[1-9][0-9]*-", name)
    prefix = number[0] if number else ""
    for count in range(1, 1000):
        free = inspection.copy_photo_name(directory, f"{prefix}{place}에서_옮김{count if count > 1 else ''}-", name[len(prefix):])
        if _entry(directory, free) is None:
            return last if there else free
        last = free
    raise OSError(errno.EEXIST, "no free name")


def _sync_copy(directory):
    """The rename survives a power cut. A file system that cannot do this for a folder is left as it is."""
    try:
        os.fsync(directory)
    except OSError:
        pass


try:
    _renameat2 = ctypes.CDLL(None, use_errno=True).renameat2
except (AttributeError, OSError, TypeError):   # not Linux
    _renameat2 = None
_NOREPLACE = 1


# What a volume answers that has no hard links, and a kernel or a volume that knows no refusal of a taken name.
_NOT_THERE = (errno.EINVAL, errno.ENOSYS, errno.ENOTSUP, errno.EOPNOTSUPP, errno.EPERM, errno.EMLINK, errno.EXDEV)


class Replaced(OSError):
    """Another file has the name of the one that was compared. Nothing was moved then, or: ``new``: the compared file has
    this name in the other folder now (``number``: its file number there, if it had to be copied), and only the name it
    had belongs to another file. ``other``: the file that was moved to ``new`` is not the compared one."""

    def __init__(self, new=None, number=None, other=False):
        super().__init__(errno.EBUSY, "another file has the name of the one that was compared")
        self.new, self.number, self.other = new, number, other


_FILE_ONLY = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)


def _open_file(name, folder):
    """The file is held from here on: nobody else can get its number. One that may not be read is held as an entry
    (``O_PATH``), and nothing in it can be compared."""
    try:
        return os.open(name, _FILE_ONLY, dir_fd=folder)
    except PermissionError:
        if not hasattr(os, "O_PATH"):
            raise
        return os.open(name, os.O_PATH | os.O_NOFOLLOW, dir_fd=folder)


@contextmanager
def _held_file(name, folder):
    fd = _open_file(name, folder)
    try:
        yield fd
    finally:
        os.close(fd)


def is_file(file, name, folder):
    """Is ``name`` the name of this open file at this moment? Asked directly before a name is moved or taken away."""
    return os.path.samestat(os.fstat(file), os.stat(name, dir_fd=folder, follow_symlinks=False))


def take_away(file, name, folder):
    """Take the name away if it is that of this open file (R118). False: it is another file's, and stays."""
    line_outputs_allowed(required=True)
    try:
        if not is_file(file, name, folder):
            return False
    except FileNotFoundError:
        return True
    os.unlink(name, dir_fd=folder)
    return True


def _is_another(file, name, folder):
    """After a move: a file that somebody has taken from its new place already is no other file."""
    try:
        return not is_file(file, name, folder)
    except FileNotFoundError:
        return False


def _rename(name, source, new, dest, file=None):
    """``name`` of the folder ``source`` becomes ``new`` in ``dest``. ``FileExistsError`` when that name is taken: never
    over another file, also not over one that appears at this moment. Every file that gets a public name gets it here: the
    kernel refuses a taken name, or a second name (a hard link) does, or the file is copied to a name that is made only
    where there is none, compared, and only then taken away. Where a volume can do none of them the error is raised, and
    the act waits. Returns the file number of what was copied, else None.

    ``file``: the open file that was compared. The name is asked once more whether it is that of this file, as the last
    thing before the move, and the new name directly after it (``Replaced``). No system call moves an open file: a file
    that somebody saves between that question and the move is moved, and the second question tells of it."""
    line_outputs_allowed(required=True)
    if file is None:
        with _held_file(name, source) as file:
            return _rename(name, source, new, dest, file)
    if not is_file(file, name, source):
        raise Replaced()
    if _renameat2 is not None:
        if not _renameat2(int(source), os.fsencode(name), int(dest), os.fsencode(new), _NOREPLACE):
            if _is_another(file, new, dest):
                raise Replaced(new, other=True)
            return None
        code = ctypes.get_errno()
        if code not in (errno.EINVAL, errno.ENOSYS, errno.ENOTSUP):
            raise OSError(code, os.strerror(code), name)
    try:
        os.link(name, new, src_dir_fd=source, dst_dir_fd=dest, follow_symlinks=False)
    except OSError as exc:
        if exc.errno not in _NOT_THERE:
            raise
        return _copied_over(name, source, new, dest, file)
    if _is_another(file, new, dest):
        if _same_inode(name, source, dest, new):   # the second name of a file that keeps its own
            os.unlink(new, dir_fd=dest)
        raise Replaced()
    if not take_away(file, name, source):
        raise Replaced(new)
    return None


def _copied_over(name, source, new, dest, old):
    """The last way of ``_rename``. The new name can be seen before the file is whole: a volume that has neither of the
    other two ways offers nothing that would give a finished file its name without replacing one. The server calls the
    file arrived only when its bytes were compared."""
    os.lseek(old, 0, os.SEEK_SET)   # (one that cannot be read ends here)
    before = os.fstat(old)
    if not stat.S_ISREG(before.st_mode):
        raise OSError(errno.EINVAL, "not a file", name)
    made = os.open(new, os.O_RDWR | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
                   stat.S_IMODE(before.st_mode) & 0o777, dir_fd=dest)
    try:
        try:
            while chunk := os.read(old, 1 << 20):
                while chunk:
                    chunk = chunk[os.write(made, chunk):]
            os.utime(made, ns=(before.st_atime_ns, before.st_mtime_ns))
            os.fsync(made)
            if copy_records.digest(made) != copy_records.digest(old) or not _unchanged(before, os.fstat(old), read=True):
                raise OSError(errno.EBUSY, "the file changed while it was copied", name)
            if not is_file(old, name, source):
                raise Replaced()
        except BaseException as exc:
            if not take_away(made, new, dest) and isinstance(exc, OSError):   # the file of somebody who has the name now
                raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), new) from exc
            raise
        if _is_another(made, new, dest):
            raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), new)
        number = os.fstat(made).st_ino
        if not take_away(old, name, source):
            raise Replaced(new, number)
        return number
    finally:
        os.close(made)


def _same_bytes(file, name, folder):
    """Does this file of the folder hold the same bytes as the open one? Whatever cannot be read is another file."""
    try:
        with _held_file(name, folder) as other:
            one, two = os.fstat(file), os.fstat(other)
            return (stat.S_ISREG(one.st_mode) and stat.S_ISREG(two.st_mode) and one.st_size == two.st_size
                    and copy_records.digest(file) == copy_records.digest(other))
    except OSError:
        return False


def _free_name(name, dest):
    path, limit = Path(name), os.fpathconf(dest, "PC_NAME_MAX")
    stem, end = path.stem, f" (보존 {uuid.uuid4().hex[:8]}){path.suffix}"
    while 0 <= limit < len(os.fsencode(stem + end)) and stem:
        stem = stem[:-1]
    return stem + end


def _same_inode(name, source, dest, new=None):
    """Do both names belong to one file? A move by a second name was cut short (``_rename``)."""
    try:
        return os.path.samestat(os.stat(name, dir_fd=source, follow_symlinks=False),
                                os.stat(new or name, dir_fd=dest, follow_symlinks=False))
    except OSError:
        return False


def _give(place, name, source, dest):
    """Put the file of ``place`` (``Here``) into ``dest``. Returns ``(name, file number)``: the name it has there, or ""
    where the same bytes have its name already (one of the two is enough, and the one that lay there stays; only the
    copy on record is taken away for that), and the number of a file that had to be copied. Taken by any other file: None
    and nothing is moved, or out of the pass folder a free name. What is moved or taken away is the file that was compared
    (``_Copy.file``), or nothing (``Replaced``)."""
    file = place.copy.file(place)
    try:
        return name, _rename(name, source, name, dest, file)
    except FileExistsError:
        before, new = os.fstat(file), None
        if _same_inode(name, source, dest):
            new = name
        elif place.copy.proven(place) and _same_bytes(file, name, dest) and _unchanged(before, os.fstat(file), read=True):
            new = ""
        if new is not None:
            if not take_away(file, name, source):
                raise Replaced(new)
            return new, None
    # A live withdrawal can have two files to preserve: a namesake in pass and the
    # proven original in review. Neither may replace the one already at the destination.
    beside = getattr(_question, "beside", False) and getattr(_question, "copy", None) is place.copy
    for _ in range(5) if place == PASS or beside else ():
        try:
            free = _other_name(dest, name, place) if getattr(_question, "copy", None) is place.copy else _free_name(name, dest)
            return free, _rename(name, source, free, dest, file)
        except FileExistsError:
            continue
    return None, None


def _deliver(parent, name, places, target):
    """Move the file into its folder. ``places``: the ``Here`` it may be moved from. A reject whose folder cannot be
    written leaves the pass folder all the same, for the review folder, and stays on record as not moved yet. No file is
    replaced (``_give``): one that stays is ``TAKEN`` with the folder it lies in, one that left the pass folder under a
    free name is ``NOTED``.

    The fourth value says what was done: ``renamed`` [(path before, path now)], ``free`` the new name or None, ``made``
    the file number of the folder when this call made it, ``numbers`` [(path now, file number)] of copied files, ``other``
    where the file of somebody else went (``ANOTHER``).

    Another file got the name of the compared one meanwhile (``Replaced``): it is left alone and named (``REPLACED``). One
    that was moved in the last moment all the same is named too (``ANOTHER``), and counts as nothing: the copy has not
    left."""
    from . import inspection

    failure, done = None, dict(renamed=[], free=None, made=None, numbers=[], other=None)

    def arrived(place, folder, new, number):
        if new:
            done["renamed"].append((f"{place}/{name}", f"{folder}/{new}"))
            done["free"] = new if new != name else done["free"]
        if number:
            done["numbers"].append((f"{folder}/{new}", number))

    for folder in ((target, REVIEW) if target == REJECT and PASS in places else (target,)):
        try:
            stays = None
            with inspection.child_directory(parent, folder) as dest:
                for place in places:
                    if place == folder:
                        continue
                    try:
                        if target == PASS:
                            entered, why = place.copy.enter(place, dest)
                            if why:
                                return FAILED, why, None if why == "timeout" else str(place), done
                            new, number = name, entered
                        else:
                            source = os.open(place, _DIRECTORY, dir_fd=parent)
                            try:
                                new, number = _give(place, name, source, dest)
                                _sync_copy(source)
                            finally:
                                os.close(source)
                    except Replaced as exc:
                        if exc.other:
                            logging.getLogger(__name__).warning(
                                "Another file was saved under the name of a copy while it was moved, and was moved instead: "
                                "%s/%s is now %s/%s", place, name, folder, exc.new)
                            done["other"] = f"{folder}/{exc.new}"
                            return FAILED, ANOTHER, None, done
                        arrived(place, folder, exc.new, exc.number)
                        return FAILED, REPLACED, str(place), done
                    if new is None:
                        stays = str(place)
                        continue
                    arrived(place, folder, new, number)
                    _sync_copy(dest)
                done["made"] = os.fstat(dest).st_ino if dest.made else None
            if folder != target:
                return FAILED, getattr(failure, "code", None) or type(failure).__name__, folder, done
            if done["free"]:
                return NOTED, TAKEN, folder, done
            return (FAILED, TAKEN, stays, done) if stays else (MOVED, None, folder, done)
        except (OSError, ApiV2Error) as exc:
            failure = failure or exc
    raise failure


def _unchanged(before, now, *, read=False):
    """``read``: a second name or the reading itself may have changed the time of the entry."""
    return before is not None and all(getattr(before, key) == getattr(now, key) for key in
                                      ("st_dev", "st_ino", "st_size", "st_mtime_ns", *(() if read else ("st_ctime_ns",))))


# ---------------------------------------------------------------- is this file the copy?

class Here(str):
    """A verdict folder in which a file has the name of the copy. ``copy``: whose file it may be (``_Copy``). ``held``: that
    file, which has a private name already."""
    copy = held = None

    @classmethod
    def of(cls, place, copy, held=None):
        here = cls(place)
        here.copy, here.held = copy, held
        return here


@dataclass
class _Held:
    """A copy without a public name: it is under ``aside`` at the top of the output folder, and compared with its record.
    ``path``: where it lay, below the output folder; ``info``: the file that was compared; ``number``: that of the record;
    ``done``: what ``copy_records.moving`` returned; ``over``: it has a public name again."""
    aside: str
    place: str
    path: str
    info: object
    done: object
    number: int | None = None
    over: bool = False


class _Copy:
    """What proves that a file is the copy of this row: its records, and for a copy without any the photo that its
    inspection keeps. Every answer about a folder is about one file, which is held open from the first question to the end
    of the move (``file``, ``close``)."""

    def __init__(self, project, row, registered, output, parent, within, name, *, previous=None):
        from . import inspection

        self.data, self.registered, self.output, self.parent = _data(project), registered, output, parent
        self.within, self.name, self.given_up, self.files = within, name, row.get("given_up"), {}
        self._read_records(previous)
        self.photo = None
        if row.get("run") and row.get("pid") is not None and plain(str(row["run"])):
            self.photo = inspection.home(project) / row["run"] / str(row["pid"])

    def _read_records(self, previous=None):
        paths = [self.path(folder) for folder in FOLDERS]
        if previous:
            paths.append(previous)
        self.publishing = copy_records.publishing()
        self.records = copy_records.written_to(self.data, self.registered, paths)
        root = os.fstat(self.output)
        # Of the folder with the same number, and of those the ones on the same device. A network drive can get a new
        # device each time it is connected, and the top of every drive has the same number: there the file itself has to
        # be the recorded one in everything, and it speaks for no other file.
        self.near = [record for record in self.records if record.root_ino == root.st_ino]
        self.sure = [record for record in self.near if record.root_dev in (None, root.st_dev)]

    def path(self, folder):
        return f"{self.within}{folder}/{self.name}"

    @property
    def elsewhere(self):
        """Another folder has the path of the one the copy was put in, or it cannot be told."""
        return bool(self.records) and not self.sure

    def file(self, place):
        """The open file that has the name of the copy in this folder. None: it cannot be opened."""
        place = str(place)
        if place not in self.files:
            self.files[place] = None
            try:
                folder = os.open(place, _DIRECTORY, dir_fd=self.parent)
                try:
                    self.files[place] = _open_file(self.name, folder)
                finally:
                    os.close(folder)
            except OSError:
                pass
        return self.files[place]

    def close(self):
        for fd in self.files.values():
            if fd is not None:
                os.close(fd)
        self.files = {}

    def _stat(self, place):
        fd = self.file(place)
        info = None if fd is None else os.fstat(fd)
        return info if info is not None and stat.S_ISREG(info.st_mode) else None

    def numbered(self, place):
        """By the numbers of the folder and of the file. Somebody may have written into it."""
        info = self._stat(place)
        return info is not None and any(record.item.ino == info.st_ino for record in self.sure)

    def looks(self, place):
        """The record whose file this is by everything but its bytes."""
        info = self._stat(place)
        return next((record for record in self.near if info is not None and record.item.looks_like(info)), None)

    def proven(self, place):
        """By the numbers and the bytes. On a device with another number its time has to be the recorded one too."""
        fd, info = self.file(place), self._stat(place)
        found = [record for record in self.near if info is not None
                 and (record.item.ino, record.item.size) == (info.st_ino, info.st_size)
                 and (record in self.sure or record.item.looks_like(info))]
        try:
            return bool(found) and copy_records.digest(fd) in {record.item.sha256 for record in found} and _unchanged(
                info, os.fstat(fd))
        except OSError:
            return False

    def same_photo(self, place):
        """The bytes that were copied, whoever put them there: those on record, or for a copy without a record those of the
        stored photo."""
        fd, info = self.file(place), self._stat(place)
        if info is None:
            return False
        if self.records:
            known = {record.item.sha256 for record in self.records if record.item.size == info.st_size}
            try:
                return bool(known) and copy_records.digest(fd) in known
            except OSError:
                return False
        return self.photo is not None and _photo_bytes(self.photo, fd)

    def leaves(self, place):
        """May this file be taken out of the pass folder as the copy?"""
        return self.numbered(place) or self.same_photo(place)

    def arrived(self, place):
        """Is the copy found here, where it belongs, so that nothing is left to do?"""
        if self.elsewhere:
            return self.proven(place)
        return self.numbered(place) or self.same_photo(place)

    def itself(self, place):
        """Is this the copy, and not only a file with its bytes?"""
        return self.numbered(place) or self.proven(place)

    def intact(self, place):
        """Does this file still hold the bytes that were copied? One that may not be read is asked by its size and time."""
        return self.same_photo(place) or bool(self.looks(place)) and not self._readable(place)

    def _readable(self, place):
        try:
            os.read(self.file(place), 0)
            return True
        except OSError:
            return False

    # ---- into the pass folder

    def hold(self, place):
        """Give the copy a private name and compare it then: nobody can save it by its public name any more. None, and the
        file has its own name again: it is not the copy as it was written. The private name is on record before it is
        given, so the next check of the folder ends what a stop leaves (``inspection_retention.sweep``)."""
        from .inspection_retention import ASIDE

        record = self.looks(place)
        if record is None:
            return None
        held = _Held(ASIDE + uuid.uuid4().hex, str(place), self.path(place), None, None, number=record.item.ino)
        held.done = copy_records.claiming(self.registered, {held.path, record.path})
        try:
            if not copy_records.set_aside(self.data, str(self.registered), record, held.path, held.aside):
                held.done()
                return None   # its record was dropped meanwhile, or the check of the folder has it
            if not is_file(self.file(place), f"{place}/{self.name}", self.parent):
                raise Replaced()
            # (A name nobody can guess: nothing is replaced.)
            line_outputs_allowed(required=True)
            os.rename(f"{place}/{self.name}", held.aside, src_dir_fd=self.parent, dst_dir_fd=self.output)
        except BaseException:
            self._unset(held)
            raise
        try:
            fd = os.open(held.aside, _FILE_ONLY, dir_fd=self.output)
            try:
                held.info = os.fstat(fd)
                if (record.item.looks_like(held.info) and copy_records.digest(fd) == record.item.sha256
                        and _unchanged(held.info, os.fstat(fd))):
                    return held
            finally:
                os.close(fd)
        except OSError:
            pass
        self.back(held)
        return None

    def enter(self, place, dest):
        """Put the copy into the pass folder, which is open as ``dest``. Returns ``(file number or None, why not)``."""
        held = place.held or self.hold(place)
        if held is None:
            return None, NO_PROOF
        try:
            if self.given_up is not None and self.given_up.is_set():
                self.back(held)
                return None, "timeout"   # the locks this needs are not held any more
            with _held_file(held.aside, self.output) as file:
                if not _unchanged(held.info, os.fstat(file)):
                    self.back(held)
                    return None, NO_PROOF
                if last := getattr(_question, "last", None):
                    last()
                number = _rename(held.aside, self.output, self.name, dest, file)
        except FileExistsError:
            self.back(held)
            return None, TAKEN
        except BaseException:
            self.back(held)
            raise
        held.over = True
        self.published_aside = held.aside
        _sync_copy(self.output)
        held.done()
        return number, None

    def back(self, held):
        """Its own name, or beside a file that has it by now. What cannot be given back stays on record for the check. Only
        the file that was given the private name: the one that was looked at then, or after a stop, before anything is
        compared, the one with the number on record. Any other file keeps the name it has, and the check of the folder
        compares it (``inspection_retention.sweep``)."""
        if held.over:
            return
        held.over = True
        try:
            folder = os.open(held.path.rpartition("/")[0], _DIRECTORY, dir_fd=self.output)
            try:
                with _held_file(held.aside, self.output) as file:
                    info = os.fstat(file)
                    if not (os.path.samestat(held.info, info) if held.info else info.st_ino == held.number):
                        return
                    for name in (self.name, _free_name(self.name, folder)):
                        try:
                            number = _rename(held.aside, self.output, name, folder, file)
                            break
                        except FileExistsError:
                            continue
                    else:
                        return
            finally:
                os.close(folder)
            if name != self.name:
                logging.getLogger(__name__).warning(
                    "A copied file has another name, because somebody saved a file under its own: %s/%s", self.registered,
                    held.path.rpartition("/")[0] + "/" + name)
            if number:
                copy_records.moved_files(self.data, str(self.registered), [], numbers=[(held.path, number)])
            self._unset(held)
        except (OSError, sqlite3.Error):
            logging.getLogger(__name__).exception("A copied file gets its own name back at the next check of its folder")
        finally:
            held.done()

    def interrupted(self):
        """A stop, or a folder that did not answer, left the copy under its private name: it gets its own back. True while
        another thread still has it."""
        for record in self.near:
            if record.aside is None:
                continue
            try:
                os.stat(record.aside, dir_fd=self.output, follow_symlinks=False)
            except FileNotFoundError:
                continue
            if copy_records.is_moving(self.registered, record.path):
                return True
            self.back(_Held(record.aside, "", record.path, None, lambda: None, number=record.item.ino))
            self._read_records()
        return False

    def _unset(self, held):
        try:
            copy_records.back(self.data, str(self.registered), held.aside)
        except (OSError, sqlite3.Error):
            logging.getLogger(__name__).exception("The private name of a copied file is still on record")
        finally:
            held.done()


def _record_move(done, *told):
    try:
        copy_records.moved_files(*told)
    finally:
        done()


def _data(project):
    return Path(project["project_dir"]).resolve().parent.parent


def _tell_record(project, output, within, name, renamed=(), found=None, made=None, done=None, numbers=()):
    """The record of the copy (``copy_records``) follows the file, or its period would never remove it. ``renamed``: (path
    before, path now) of what was moved, below ``within``. ``found``: the folder the file belongs in and lies in already,
    where an attempt that was cut short may have put it without saying so. ``made``: (path, file number) of the folder
    the move made inside a per-verdict copy; it is the server's own and goes with its last file. ``done``: what
    ``copy_records.claiming`` returned before the rename. ``numbers``: (path now, file number) of what was copied. Not waited
    for, and never an error of the move."""
    paths = [(within + before, within + now) for before, now in renamed]
    lies = [(f"{within}{other}/{name}", f"{within}{found}/{name}") for other in FOLDERS if other != found] if found else []
    done = done or copy_records.claiming(output, [before for before, _ in lies])
    more = [[(within + path, number) for path, number in numbers]] if numbers else []
    try:
        _recorder.submit(_record_move, done, _data(project), str(output), paths, lies, [made] if made else [], *more)
    except RuntimeError:   # the server is going down
        logging.getLogger(__name__).warning("The record of a moved copy was not written; it is not removed by its period")


def _move_copy(project, row, known_pass):
    """Returns (state, detail, folder it lies in now or None). Never raises: the decision that caused this is already
    durable. ``row["target"]`` None: only look where the file is (``FOUND``).

    Every rename of a copy is made here, in whatever thread and however late it lands, so its record is told here too,
    and the rules at the top of this file are kept here (``_Copy``). ``known_pass``: the list has the copy in the pass
    folder. ``row["renamed"]``: the free name the file got (``_sent`` keeps it). ``row["held"]``: with ``row["prove"]`` a
    look also takes a copy that is to go into the pass folder from its public name and compares it, before the locks are
    taken; the move under them puts it in place, and whoever does not get so far gives it back (``_release``).
    ``row["out"]``: a file left the pass folder although the duty stays.

    ``row["exact"]`` False: the name is not the one the watch stored (an earlier version, or a stored name
    that could not be used), so the folder's own shortening of a long name is worked out again."""
    target, held, copy = row.get("target"), row.pop("held", None), None
    if not plain(row["name"]) or row.get("snapshot") and not plain(row["snapshot"]):
        return FAILED, "invalid_name", None
    try:
        with _output(project, row["folder"]) as (registered, output):
            fd, within = output, ""
            if row.get("snapshot"):
                # A per-verdict copy: its own verdict folders inside the folder named with its time.
                within = row["snapshot"] + "/"
                try:
                    fd = os.open(row["snapshot"], _DIRECTORY, dir_fd=output)
                except FileNotFoundError:
                    copy = _Copy(project, row, registered, output, None, within, row["name"])
                    return (FAILED, OTHER_FOLDER, None) if copy.elsewhere else (MISSING, "copy_folder_gone", None)
            try:
                name = row["name"] = _name_there(fd, row, row.get("exact", known_pass))
                copy = _Copy(project, row, registered, output, fd, within, name)
                if held is not None:
                    try:
                        return _moved(project, row, copy, [Here.of(held.place, copy, held)], PASS)
                    finally:
                        copy.back(held)   # nothing when it went in
                if not row.get("look") and copy.interrupted():
                    return FAILED, "timeout", None
                places = [Here.of(place, copy) for place in _places(fd, name, target)]
                if "look" in row:
                    return _return_copy(project, row, copy, places)
                if target is None:
                    return _look(project, row, copy, places)
                return (_go_in if target == PASS else _withdraw)(project, row, copy, places, known_pass)
            finally:
                if copy is not None:
                    copy.close()
                if fd != output:
                    os.close(fd)
    except ApiV2Error as exc:
        return FAILED, exc.code, None
    except Replaced:
        return FAILED, REPLACED, None
    except (OSError, sqlite3.Error) as exc:
        return FAILED, type(exc).__name__, None


def _nowhere(copy):
    """No file of this copy is in a verdict folder. That it was taken can be said only of the folder it was put in."""
    return (FAILED, OTHER_FOLDER, None) if copy.elsewhere else (MISSING, "not_in_any_folder", None)


def _look(project, row, copy, places):
    """Where the copy lies. A file of its name alone is no answer: what lies in another folder than the pass folder is the
    copy, or it says nothing (R134)."""
    if not places:
        return _nowhere(copy)
    place = next(filter(copy.itself, places), None) or (
        places[0] if PASS in places else next(filter(copy.arrived, places), None))
    if place == PASS:   # asked for a record that passes, or for a file whose folder nobody knows
        return _in_place(project, copy, FOUND, None)
    if place is None:
        return FAILED, OTHER_FOLDER if copy.elsewhere else NO_PROOF, str(places[0])
    if row.get("prove"):
        row["held"] = copy.hold(place)
    return FOUND, None, str(place)


def _in_place(project, copy, state, detail):
    """A file with the name of the copy lies in the pass folder, and that is where the copy belongs: ``(state, detail)``. One
    with other bytes is not touched, and named."""
    if not copy.intact(PASS):
        return FAILED, NAMESAKE, PASS
    if copy.numbered(PASS) or copy.looks(PASS):
        _tell_record(project, copy.registered, copy.within, copy.name, found=PASS)
    return state, detail, PASS


def _return_copy(project, row, copy, places):
    """For ``return_copies``: only out of the pass folder. With ``row["look"]`` it says what would happen."""
    if PASS not in places:
        found = next(filter(copy.arrived, places), None)
        if found and not row["look"] and copy.proven(found):
            # The previous attempt may have stopped after the rename, before writing either record.
            _tell_record(project, copy.registered, copy.within, copy.name, found=found)
        return (MOVED, "already_there", str(found)) if found else _nowhere(copy)
    if not row["look"]:
        return _withdraw(project, row, copy, [place for place in places if place in (PASS, row["target"])], True)
    if not copy.leaves(PASS):
        return FAILED, NAMESAKE if copy.elsewhere else NO_PROOF, PASS
    return (FAILED, OTHER_FOLDER, None) if copy.elsewhere and not copy.proven(PASS) else (FOUND, None, PASS)


def _go_in(project, row, copy, places, known_pass):
    """Into the pass folder: the copy as it was written, in the folder it was written to."""
    if not places:
        return _nowhere(copy)
    source = next((place for place in places if place != PASS and copy.looks(place)), None)
    if PASS in places:
        return (_in_place(project, copy, MOVED, "already_there") if source is None or copy.numbered(PASS)
                else (FAILED, TAKEN, str(source)))
    if source is None:
        return FAILED, OTHER_FOLDER if copy.elsewhere else NO_PROOF, str(places[0])
    if copy.given_up is not None and copy.given_up.is_set():
        return FAILED, "timeout", None
    return _moved(project, row, copy, [source], PASS)


def _withdraw(project, row, copy, places, known_pass):
    """To the reject or the review folder."""
    target, others = row["target"], [place for place in places if place != row["target"]]
    # On a drive that was connected again only the recorded file itself ends the duty; read before it is moved.
    proven = [place for place in others if (copy.elsewhere or place != PASS) and copy.proven(place)]
    going = [place for place in others if place in proven or place == PASS and copy.leaves(place)]
    if going:
        moved = _moved(project, row, copy, going, target, stays=copy.elsewhere and not proven)
        if not copy.elsewhere or proven or moved[1] in (REPLACED, ANOTHER):
            return moved
        row["out"] = True
        return FAILED, OTHER_FOLDER, None
    if target in places and (copy.itself if PASS in others else copy.arrived)(target):
        # It never left, or an earlier attempt moved it and stopped before saying so. While another file lies in the pass
        # folder under its name, a file that only has its bytes proves nothing.
        _tell_record(project, copy.registered, copy.within, copy.name, found=target)
        return MOVED, "already_there", target
    if PASS in others:
        return FAILED, NAMESAKE if copy.elsewhere else NO_PROOF, PASS
    if copy.elsewhere:
        return FAILED, OTHER_FOLDER, str(others[0]) if others else None
    if others and (copy.numbered(others[0]) or not known_pass):
        return FAILED, NO_PROOF, str(others[0])
    return _nowhere(copy)


def _moved(project, row, copy, places, target, *, stays=False):
    """The rename of ``_move``, and what the record of the copy is told of it. ``stays``: this file only has the bytes of
    the copy, which lies in another folder: its record and its name stay."""
    within, name = copy.within, copy.name
    told = copy_records.claiming(copy.registered, [copy.path(place) for place in places])
    try:
        state, detail, folder, done = _deliver(copy.parent, name, places, target)
        if done["other"]:
            row["other"] = done["other"]
        elif "look" in row and done["renamed"] and PASS in places:
            # A return also checks the bytes after withdrawal, even if the inspection is gone.
            digests = _digests(copy.photo.parent, row["pid"]) if copy.photo and isinstance(row["pid"], int) else set()
            if not digests:
                digests = {record.item.sha256 for record in copy.records if record.path == copy.path(PASS)}
            names = {PASS: done["free"] or name}
            if _replaced(project, row, copy.parent, folder, name, names, digests=digests):
                _, went, _ = row["seen"]["replaced"]
                row["other"] = f"{folder}/{went}"
                told()
                return FAILED, ANOTHER, None
    except BaseException:
        told()
        raise
    if stays:
        told()
    else:
        _tell_record(project, copy.registered, within, name, done["renamed"], done=told, numbers=done["numbers"],
                     made=(within + folder, done["made"]) if within and done["made"] and done["renamed"] else None)
    if done["free"]:
        if not stays:
            row["renamed"] = done["free"]
        logging.getLogger(__name__).warning(
            "A copied file left the pass folder under another name, because its own was taken: %s/%s%s/%s is now %s%s/%s",
            copy.registered, within, PASS, name, within, folder, done["free"])
    return state, detail, folder


def _release(project, row):
    """A copy that was taken from its public name and does not go into the pass folder now gets the name back."""
    held = row.pop("held", None)
    if held is None:
        return

    def back():
        try:
            with _output(project, row.get("open") or row["folder"]) as (registered, output):
                within = row["snapshot"] + "/" if row.get("snapshot") else ""
                _Copy(project, row, registered, output, None, within, row["name"]).back(held)
        except (ApiV2Error, OSError):
            held.done()   # the check of the folder gives it back
        return MOVED, None, None

    _in_time(row.get("open") or row["folder"], back, MOVE_SECONDS)


def _clear_stage(output, stage, planned, seconds=MOVE_SECONDS / 2, *, keep_root=False):
    """Take away what the server had prepared: the ``planned`` files ``(verdict folder, name, stored photo)`` whose bytes
    are those of their photo, and the folders that are empty then. Is the whole folder gone? A file in this folder with the
    name and the bytes of the plan is the server's, whoever wrote it last; anything else is somebody's.
    What takes longer than ``seconds`` (half the time of a move) goes on in the next round."""
    end = time.monotonic() + seconds if seconds is not None else float("inf")
    try:
        folder = os.open(stage, _DIRECTORY, dir_fd=output)
    except FileNotFoundError:
        return True
    try:
        for label in {label for label, _, _ in planned}:
            try:
                source = os.open(label, _DIRECTORY, dir_fd=folder)
            except FileNotFoundError:
                continue
            try:
                for _, name, photo in (one for one in planned if one[0] == label):
                    if time.monotonic() > end:
                        raise TimeoutError("the prepared files are taken away in the next round")
                    try:
                        file = _open_file(name, source)
                    except OSError:
                        continue
                    try:
                        if _photo_bytes(photo, file):
                            take_away(file, name, source)
                    finally:
                        os.close(file)
            finally:
                os.close(source)
            _remove_empty(label, folder)
        if keep_root:
            # The empty folder proves cancellation even when the inspection cannot record it yet.
            return not os.listdir(folder)
    finally:
        os.close(folder)
    return _remove_empty(stage, output)


def _photo_bytes(photo, file):
    """Does this open file hold the bytes of the stored photo?"""
    try:
        parent = os.open(photo.parent, _DIRECTORY)
    except OSError:
        return False
    try:
        return _same_bytes(file, photo.name, parent)
    finally:
        os.close(parent)


def _remove_empty(name, parent):
    try:
        os.rmdir(name, dir_fd=parent)
        return True
    except FileNotFoundError:
        return True
    except OSError as exc:
        if exc.errno in (errno.ENOTEMPTY, errno.EEXIST):
            return False
        raise


def _named_pass(row, name, inside):
    """The recorded name in the original pass folder may be withdrawn, never deleted or published on name alone.
    The caller checks the registered output, excludes other inspections' copies and asks for the writing record.
    A watch file found by the inspection number at startup is reported separately (see _taken_out).
    """
    recorded = row.get("inside") if row.get("label") == PASS else row.get("passInside")
    if not row.get("published") or _same_folder(recorded, inside) not in ("same", "inode"):
        return False
    return name.startswith(f"{row['pid']}-" if row.get("snapshot") else f"{row['run']}-{row['pid']}-")


def _into(parent, name, places, target):
    """Move the open files that were compared. A collision is reported through the existing findings."""
    copy = _question.copy
    held = getattr(_question, "held", None)
    sources = ([Here.of(held.place, copy, held)] if held else
               [Here.of(place, copy) for place in places if place != target and
                ((getattr(_question, "named", False) and copy._stat(place) is not None or copy.leaves(place))
                 if place == PASS else copy.proven(place))])
    if not sources or (target != PASS and PASS in places and PASS not in sources):
        # Somebody else's file says nothing about a move and must not change the list or the receipt.
        return FAILED, NO_PROOF, None, {}
    _question.beside = PASS in sources and len(sources) > 1
    state, detail, folder, done = _deliver(parent, name, sources, target)
    names = {}
    for before, after in done["renamed"]:
        place, goes = before.partition("/")[0], after.partition("/")[2]
        names[place] = goes
        if not copy.elsewhere:
            # The copy may have been put back by hand. Follow its own number from the
            # last recorded place. Never give its proof to a namesake leaving pass.
            aside = getattr(copy, "published_aside", None)
            record = None if aside else copy.looks(place)
            if record:
                place = record.path.split("/")[-2]
            if aside or record or copy.numbered(place):
                copy_records.renamed(place, name, folder, goes, dict(done["numbers"]).get(after), done["made"], aside)
            elif copy.publishing and (info := copy._stat(place)) is not None:
                # The publication writer has not recorded the file yet. Queue behind it with the original identity.
                copy_records.renamed(place, name, folder, goes, dict(done["numbers"]).get(after), done["made"], expected=info)
    if state == NOTED:
        state, detail = MOVED, None
    if folder and names:
        try:
            _flush_folder(parent, folder, *names)
        except OSError as exc:
            raise _NotFlushed(exc, folder) from exc
    return state, NAME_TAKEN if detail == TAKEN else detail, folder, names



def _name_there(directory, row, exact):
    """The name of the file in this folder: an earlier version did not record the name it shortened for it."""
    from . import inspection

    limit = os.fpathconf(directory, "PC_NAME_MAX")
    if exact or not 0 <= limit < len(os.fsencode(row["name"])):
        return row["name"]
    prefix = f"{row['run']}-{row['pid']}-"
    return inspection.copy_photo_name(directory, prefix, row["name"][len(prefix):])


def _move(project, row, known_pass):
    """Returns (state, detail, folder it lies in now or None). Never raises: the decision that caused this is already
    durable. ``row["target"]`` None: only look where the file is (``FOUND``). ``row["seen"]`` gets the identities of the
    folders it lies in then.

    ``row["exact"]`` False: the name is not the one the watch stored (an earlier version, or a stored name
    that could not be used), so the folder's own shortening of a long name is worked out again.

    ``row["passes"]``: the record says pass. A file in another folder than the list says is not moved then (``ELSEWHERE``),
    unless it leaves the pass folder, is where it was to go, or lies where an earlier move put it that the drive has not
    confirmed (``NOT_FLUSHED``). That is an answer only in the output folder the file was put in. In one that is not that, or
    cannot be shown to be, the move stays due.

    ``row["rests"]``: for a move into the pass folder, what the pass rests on (``may_appear``). ``row["tells"]``: whoever asked
    records what is found, so that a file with other bytes than the photo is told (``_replaced``)."""
    from . import inspection_folders

    # A return runs offline, without a live registration or ledger transaction.
    if "outputs" in project or not any(key in row for key in ("seen", "registration", "open", "label", "entering", "rests")):
        return _move_copy(project, row, known_pass)
    name, target = row["name"], row.get("target")
    if not plain(name) or row.get("snapshot") and not plain(row["snapshot"]):
        return FAILED, "invalid_name", None
    # The file may be in a pass folder: that of the original, whatever is connected here.
    risky = row.get("label") in (None, PASS) or bool(row.get("entering"))
    began = time.monotonic()
    try:
        with (_output(project, row.get("open") or row["folder"]) as opened,
              copy_records.moving(project, opened, row.get("snapshot"))):
            fd = output = opened[1]
            if _original(row, opened, output) is False and getattr(opened, "registration", None) not in (
                    None, row.get("registration"), row.get("owner")):
                return FAILED, PLACE_CHANGED, None   # not this copy's folder: nothing in it is touched
            if (row.get("stage") and not row.get("published", 1) and not row.get("snapshot")
                    and _original(row, opened, output) is not False):
                found = _outcome(_root(project, row), row, output)
                if found[0] == STAGED:
                    return found   # the watch was about to publish it. Now it cannot: the copy was never visible
            if row.get("snapshot"):
                # A per-verdict copy: its own verdict folders inside the folder named with its time.
                try:
                    fd = os.open(row["snapshot"], _DIRECTORY, dir_fd=output)
                except FileNotFoundError:
                    if _original(row, opened, output) or not risky:
                        return MISSING, "copy_folder_gone", None
                    return FAILED, PLACE_CHANGED if row.get("inside") else PLACE_UNKNOWN, None
            try:
                name = row["name"] = _name_there(fd, row, row.get("exact", known_pass))
                proof = _Copy(project, row, opened[0], output, fd, row["snapshot"] + "/" if row.get("snapshot") else "", name)
                _question.copy = proof
                if target == PASS and (held := row.get("held")) is not None:
                    # The comparison was done outside the project lock. Check the original output, its registration
                    # and the photo's verdict again, even though the file has no public name at this point.
                    try:
                        if not _original(row, opened, output, _inside(output, row)):
                            return FAILED, PLACE_CHANGED, None
                        _question.held = held
                        _question.last = partial(may_appear, output, opened, row["rests"])
                        state, detail, place, _ = _into(fd, name, [held.place], PASS)
                        if state == MOVED:
                            _seen(row, output, PASS)
                        return state, detail, place
                    finally:
                        proof.back(held)
                if proof.interrupted():
                    return FAILED, "timeout", None
                original = _original(row, opened, output, _inside(output, row))
                # A known exit names both ends. An unrelated folder that cannot be opened
                # must not prevent us from verifying that move and completing its receipt.
                if original and row.get("leaves") and not _places(fd, name, folders=(PASS,)):
                    if moved := _went_out(project, row, output, fd, name):
                        return moved
                places = _places(fd, name, target)
                if original and PASS in places and row.get("seen") is not None:
                    row["seen"]["in_pass"] = True
                if original is False and PASS not in places and row.get("seen") is not None:
                    row["seen"]["absent"] = True
                # What a later attempt can decide waits for it. What was never recorded nobody but a person can say.
                unsure = PLACE_CHANGED if original is False or row.get("inside") else PLACE_UNKNOWN
                if row.get("snapshot") and row.get("tells") and places and _same_folder(row.get("output"), output) != "other" and (
                        getattr(opened, "mark", None) not in _NOT_OURS):
                    places = [place for place in places if not _of_another(project, row, output, fd, place, name, original)]
                    if not places:   # two folders of one name: this copy's was taken away whole before the other was made
                        return MISSING, "copy_folder_gone", None
                if places == [target] and row.get("label") != target and _strange(project, row, fd, target, name):
                    # An earlier attempt moved it out of the pass folder and stopped before saying so, or before the drive had it.
                    if original and (row.get("label") == PASS or row.get("entering")) and _replaced(
                            project, row, fd, target, name, {PASS: name}):
                        return MISSING, REPLACED, None
                    places = []   # a file with other bytes is no proof of a move
                if not places:
                    if original is False or not original and risky:
                        return FAILED, unsure, None
                    if risky and _entry(fd, PASS) is None:
                        return MISSING, NO_PASS_FOLDER, None
                    if risky and not row.get("inside"):
                        return FAILED, unsure, None   # its pass folder can be a drive of its own
                    return MISSING, "not_in_pass_folder" if risky else "not_in_any_folder", None
                if row.get("passes") and row.get("label") and not {PASS, target, row["label"]}.intersection(places):
                    if original and row.get("detail") != NOT_FLUSHED + places[0]:
                        _seen(row, output, places[0])
                        return ELSEWHERE, None, places[0]
                    # Only in the folder it was put in does that say anything about this file. Else the move stays due.
                    if not original and target in (None, PASS):
                        return FAILED, PLACE_CHANGED if original is False else NOT_SHOWN, None
                    if original is None:
                        return FAILED, unsure, None
                if target in (None, PASS) and places[0] == PASS and (len(places) > 1 or row.get("label") in (REVIEW, REJECT)):
                    # The list has the copy elsewhere. A file of its name in the pass folder is it only with its bytes.
                    if why := _unfit(project, row, fd, PASS, name):
                        places = places[1:]
                        if not places:
                            return FAILED, why if why == NOT_COMPARABLE else NAME_TAKEN, None
                if target is None and (row.get("receipt") or row.get("label") is None):
                    # The inspection alone knows this copy. A file of its name neither closes a withdrawal
                    # nor supplies a missing folder on a receipt. An edited copy still has to leave PASS.
                    if original is False:
                        return FAILED, PLACE_CHANGED, None
                    mine = next((place for place in places if
                                 (proof.leaves(place) if place == PASS else proof.arrived(place))), None)
                    if mine is None:
                        if PASS in places or not original:
                            return FAILED, NO_PROOF if original else unsure, None
                        return MISSING, "not_in_any_folder", None
                    _seen(row, output, mine)
                    return FOUND, None, mine
                if target in (None, PASS) and places[0] == PASS and not proof.intact(PASS):
                    return FAILED, NAMESAKE, PASS
                if target is None:
                    if original:
                        _seen(row, output, places[0])
                        if places[0] != PASS:
                            why = _unfit(project, row, fd, places[0], name)
                            if row.get("prove"):
                                if why:
                                    return FAILED, why, places[0]
                                row["held"] = proof.hold(places[0])
                                if row["held"] is None:
                                    return FAILED, NO_PROOF, places[0]
                    return FOUND, None, places[0]
                if original is False:
                    _apart(project, row, fd, name, places, target)
                    return FAILED, PLACE_CHANGED, None
                if places == [target]:
                    if not proof.arrived(target):
                        return FAILED, NO_PROOF, target
                    # It never left, or an earlier attempt moved it and stopped before saying so, perhaps also before the
                    # drive had it.
                    if row.get("label") != target:
                        try:
                            _flush_folder(fd, target, *(place for place in FOLDERS if place != target))
                        except OSError as exc:
                            raise _NotFlushed(exc, target) from exc
                    moved = MOVED, "already_there", target
                else:
                    if target == PASS and not original:
                        return FAILED, PLACE_CHANGED if original is False else NOT_SHOWN, None
                    if target == PASS and (why := _unfit(project, row, fd, places[0], name)):
                        return FAILED, why, places[0]
                    if row.get("given_up") is not None and row["given_up"].is_set():
                        return FAILED, "timeout", None   # the locks this rename needs are not held any more
                    if time.monotonic() - began > MOVE_SECONDS and _locate(project, dict(row)):
                        return FAILED, RELEASED, None  # released while the folder did not answer
                    if target == PASS:
                        _question.last = partial(may_appear, output, opened, row["rests"])
                    elif original and PASS in places:
                        _question.named = (bool(proof.near) and getattr(opened, "mark", None) == "confirmed"
                                           and _named_pass(row, name, _inside(output, row, PASS)))
                    try:
                        *moved, names = _into(fd, name, places, target)
                    finally:
                        vars(_question).clear()   # it was the question of this one move
                    moved = tuple(moved)
                    if original and moved[2] not in (None, PASS) and _replaced(project, row, fd, moved[2], name, names):
                        if not row["seen"].get("name"):
                            return MISSING, REPLACED, None
                    elif moved[2] not in (None, PASS) and set(names.values()) - {name}:
                        _two_files(project, row, fd, moved[2], name, names)
                if risky and not original:
                    # Taken out of a folder that is not known to be the original: that one may hold the file as well.
                    return FAILED, unsure, None
                if original and moved[2]:
                    _seen(row, output, moved[2])
                return moved
            finally:
                if "proof" in locals():
                    proof.close()
                vars(_question).clear()
                if fd != output:
                    os.close(fd)
    except Replaced:
        return FAILED, REPLACED, None
    except PassesChanged:
        return FAILED, PASS_CHANGED, None
    except inspection_folders.FolderNotConfirmed:
        return FAILED, PLACE_CHANGED, None
    except ApiV2Error as exc:
        return FAILED, exc.code, None
    except _NotFlushed as exc:
        return FAILED, NOT_FLUSHED + exc.folder, None   # the list keeps the folder it left: that is the careful side
    except (OSError, sqlite3.Error) as exc:
        return FAILED, type(exc).__name__, None


def _unfit(project, row, fd, folder, name):
    """Why this file may not go into the pass folder, or None: its bytes are those of the photo that was judged. The answer
    is kept with what identifies the file, so that the rename, which holds the locks, does not read it again."""
    directory = os.open(folder, _DIRECTORY, dir_fd=fd)
    try:
        now = os.stat(name, dir_fd=directory, follow_symlinks=False)
    finally:
        os.close(directory)
    file, kept = (now.st_dev, now.st_ino, now.st_size, now.st_mtime_ns, now.st_ctime_ns), row.get("seen")
    if kept is not None and kept.get("read", (None,))[0] == file:
        return kept["read"][1]
    digests = _digests(_root(project, row), row["pid"])
    if digests:
        why = None if _same_file(fd, folder, name, digests) else OTHER_FILE
    else:
        why = _other_picture(project, row, fd, folder, name)
    if kept is not None:
        kept["read"] = file, why
    return why


def _other_picture(project, row, fd, folder, name):
    """The same for a photo whose inspection is deleted: the record keeps what the picture looked like."""
    from .inspection_evidence import pixel_identity

    with decision_records.connection(store.v2_dir(project)) as db:
        found = db.execute("select body from mes.decisions where id=?", (f"{row['run']}-{row['pid']}",)).fetchone()
    pixels = (record_recovery.readable(found[0]) or {}).get("pixels") if found else None
    if not pixels:
        return NOT_COMPARABLE
    directory = os.open(folder, _DIRECTORY, dir_fd=fd)
    try:
        with os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory), "rb") as stream:
            return None if pixel_identity(stream.read()) == pixels else OTHER_FILE
    except (OSError, ValueError, SyntaxError):
        return OTHER_FILE
    finally:
        os.close(directory)


def _apart(project, row, fd, name, places, target):
    """This is not the folder the copy was put in. A file in its pass folder leaves that when it is the photo: then it is a
    copy of the copy, wherever the folder came from. Any other is left where it is. Both are told (``_record``), and the
    copy itself stays due in its own folder."""
    if PASS not in places or target == PASS or row.get("seen") is None:
        return
    if _unfit(project, row, fd, PASS, name):
        row["seen"]["apart"] = FOREIGN, PASS, name, None
    else:
        _, _, folder, names = _into(fd, name, [PASS], target)
        if PASS in names:
            row["seen"]["apart"] = FOUND, folder, names[PASS], name if names[PASS] != name else None


def _two_files(project, row, fd, folder, name, names):
    """Two different files had the name of one copy, and both are kept in ``folder``. The list goes on with the one that has
    the bytes of the photo; when nothing says which that is, with the one that was moved."""
    digests = _digests(_root(project, row), row["pid"])
    both = list(dict.fromkeys([*names.values(), name]))
    mine = next((one for one in both if _same_file(fd, folder, one, digests)), both[0])
    other = ", ".join(one for one in both if one != mine)
    if row.get("seen") is not None:
        row["seen"].update(name=mine, other=other)
    logging.getLogger(__name__).warning(
        "Project %s, inspection %s: two different files were called %s, both are kept in %s: %s is followed, %s is not",
        project["id"], row["run"], name, folder, mine, other)


def _replaced(project, row, fd, folder, name, names, *, digests=None):
    """Does the file that has just left the pass folder for ``folder`` hold something else than the photo that was judged? Then
    it gets a name that says where it came from (the name of the copy is not left on it, where it would be taken for the copy
    later), and ``row["seen"]["replaced"]`` says what a person is to be told: the folder, the name there, the name before.
    ``row["seen"]["name"]``: the copy itself was in another folder and lies beside it now. ``names``: as ``_into`` answers.

    It is compared after the move, not before: a file whose photo is no pass leaves the pass folder first."""
    came = next((place for place in names if place == PASS or row.get("detail") == NOT_FLUSHED + place), None)
    if digests is None and came and row.get("tells"):
        digests = _digests(_root(project, row), row["pid"])
    if not digests or _holds(fd, folder, names[came], digests) is not False:
        return False
    beside = [other for place, other in names.items() if place != came] + [name] * (names[came] != name)
    mine = next((other for other in beside if _same_file(fd, folder, other, digests)), None)
    went = names[came]
    if went == name:
        directory = os.open(folder, _DIRECTORY, dir_fd=fd)
        try:
            free = _other_name(directory, name, PASS)
            _rename(name, directory, free, directory)
            copy_records.renamed(folder, name, folder, free)
            went = free
            _flush(directory)
        except (OSError, ApiV2Error):   # it is out of the pass folder all the same, and is told under the name it has
            logging.getLogger(__name__).exception("A file that is not the copied photo kept the name of the copy")
        finally:
            os.close(directory)
    row["seen"]["replaced"] = folder, went, name
    if mine:
        row["seen"]["name"] = mine
    return True


def _of_another(project, row, output, fd, place, name, original):
    """Is the file of a per-verdict copy that lies in ``place`` the copy of another record, by its name and its bytes? Two
    records of the same picture have the same bytes: then it is this one's in the folder this one was put in, and the other's
    in a folder that only the other was put in."""
    from . import inspection

    with decision_records.connection(store.v2_dir(project)) as db:
        others = db.execute("""select run,pid,inside from mes.copy_files where snapshot=? and name=? and snapshot!='' and published=1
                               and run!=? and (registration=? or folder=?)""",
                            (row["snapshot"], name, row["run"], row.get("registration"), row["folder"])).fetchall()
    if not others:
        return False
    mine = _holds(fd, place, name, _digests(_root(project, row), row["pid"]))
    if mine and original is not False:
        return False
    here = _inside(output, row, place)
    for run, pid, inside in others:
        digests = _digests(inspection.home(project) / run, pid)
        if digests and _holds(fd, place, name, digests) and (not mine or _same_folder(inside, here) in ("same", "inode")):
            return True
    return False


def _holds(parent, folder, name, digests):
    """``_same_file``, where None says that the file could not be read: what cannot be told is not another file."""
    try:
        directory = os.open(folder, _DIRECTORY, dir_fd=parent)
    except OSError:
        return None
    try:
        info = os.stat(name, dir_fd=directory, follow_symlinks=False)
        if not stat.S_ISREG(info.st_mode):
            return False
        with os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory), "rb") as stream:
            return file_digest(stream, "sha256").hexdigest() in digests
    except OSError:
        return None
    finally:
        os.close(directory)


def _root(project, row):
    from . import inspection

    return inspection.home(project) / row["run"]


def _seen(row, output, place):
    if row.get("seen") is not None:
        row["seen"].update(place=place, output=identity(output), inside=_inside(output, row, place))


def _withdrawn_file(info):
    """The same file after a rename, including an edited picture for which there is no writing record."""
    return f"{info.st_dev}:{info.st_ino}:{info.st_size}:{info.st_mtime_ns}"


def _went_out(project, row, output, fd, name, *, flushed=False):
    """Of a file that the server set out to take out of the pass folder (``leaves``), and that is not there any more: what
    ``_move`` answers when it has just moved it. Its bytes are compared here, after it left. None: it is not where it was to
    go either, and whoever asks goes on looking. ``flushed``: the drive has the moves."""
    folder, _, goes = (row.get("leaves") or "").partition("/")
    if not goes or not row.get("tells"):
        return None
    try:
        directory = os.open(folder, _DIRECTORY, dir_fd=fd)
    except FileNotFoundError:
        return None
    try:
        if _entry(directory, goes) is None:
            # Before a stop it was compared, and got the name of a file that is not the photo (``_replaced``).
            goes = _other_name(directory, name, PASS, there=True)
            candidate = _entry(directory, goes) if goes else None
            if not candidate or row.get("leftFile") != _withdrawn_file(candidate):
                return None   # a similar name cannot identify the file that left
        if goes != name:
            # The recorder can still know the copy under its old name. A stop after withdrawal
            # is no permission to remove a namesake. Keep the file that was already at the destination.
            within = row["snapshot"] + "/" if row["snapshot"] else ""
            registered, _ = copy_records.current_output()
            with closing(_Copy(project, row, registered, output, fd, within, goes, previous=f"{within}{PASS}/{name}")) as proof:
                before = proof._stat(folder)
                if before and proof.proven(folder):
                    file = proof.file(folder)
                    if _entry(directory, name) is None:
                        _rename(goes, directory, name, directory, file)
                        copy_records.renamed(folder, goes, folder, name)
                        goes, flushed = name, False
                    elif _same_bytes(file, name, directory) and _unchanged(before, os.fstat(file), read=True):
                        if not take_away(file, goes, directory):
                            raise Replaced(goes)
                        goes, flushed = name, False
        if not flushed:
            try:
                _flush(directory)
                _flush_folder(fd, PASS)
            except OSError as exc:
                raise _NotFlushed(exc, folder) from exc
    finally:
        os.close(directory)
    names = {PASS: goes}
    if _replaced(project, row, fd, folder, name, names):
        if not row["seen"].get("name"):
            return MISSING, REPLACED, None
    elif goes != name:
        _two_files(project, row, fd, folder, name, names)
    _seen(row, output, folder)
    return MOVED, None, folder


def _strange(project, row, fd, folder, name):
    """Does the file there have other bytes than the photo? Not when nothing says what bytes the photo had."""
    digests = _digests(_root(project, row), row["pid"])
    return bool(digests) and not _same_file(fd, folder, name, digests)


def _in_time(folder, work, seconds, given_up=None, late=None, *, withdrawal=None):
    """What ``work`` answers about an output folder, with a time limit. ``(PENDING, None, None)``: it broke off, and
    the record keeps saying what is still to be done. ``given_up`` is set when the limit is over; ``late`` then gets the
    answer after all, in the thread that waited for the folder."""
    with _guard:
        earlier = _stuck.get(folder)
        if earlier is not None and earlier.is_alive():
            return FAILED, "timeout", None  # the folder has still not answered an earlier move
        _stuck.pop(folder, None)
    answer, given_up = [], given_up or threading.Event()
    until = time.monotonic() + MOVE_SECONDS if withdrawal else None

    def run():
        try:
            found = work()
        except BaseException:
            logging.getLogger(__name__).exception("A copied file was left in its queue")
            found = PENDING, None, None
        with _guard:
            if not given_up.is_set():
                answer.append(found)
                return
            if withdrawal:
                _withdrawing.pop(withdrawal, None)
                answer.append(found)
            if _stuck.get(folder) is thread:
                del _stuck[folder]   # the folder answers again
        if late is not None:
            late(found)

    thread = threading.Thread(target=run, name="PassCopyMove", daemon=True)
    thread.start()
    thread.join(seconds)
    with _guard:
        if answer:
            return answer[0]
        given_up.set()
        _stuck[folder] = thread
        if withdrawal:
            _withdrawing[withdrawal] = thread, until, answer
        if late is not None:
            _late[:] = [one for one in _late if one.is_alive()] + [thread]
    return FAILED, "timeout", None


def _bounded(project, row, known_pass, seconds=None):
    def late(moved):
        # A second try can find a file under its recorded name, but only this attempt knows the free name.
        if row.get("tells") and (row.get("seen") or {}).get("name") and moved[2] in (REVIEW, REJECT):
            _landed_late(project, row, moved, known_pass, renamed=True)
        elif row.get("prove"):
            _release(project, row)

    limit = MOVE_SECONDS if seconds is None else seconds
    until = time.monotonic() + min(limit, 5)

    def compare():
        # _question is cleared as soon as the rename ends. The digest check in
        # _replaced still belongs to this unlocked move and needs the same deadline.
        _asking.read_until = until
        try:
            return _move(project, row, known_pass)
        finally:
            del _asking.read_until

    return _in_time(row.get("open") or row["folder"], compare, limit, late=late)


def _into_pass_folder(project, row, known_pass, rests):
    """The one rename that is made with the locks held, and for no longer than ``LOCKED_SECONDS``. ``rests``: ``may_appear``. One that lands after
    that asks for the verdict again by itself (JR12): a person may have rejected the part meanwhile, and could not move
    the file while the folder did not answer."""
    given_up = threading.Event()
    target = {**row, "target": PASS, "given_up": given_up, "rests": rests}

    def publish():
        target["held"] = held = row.pop("held", None)
        try:
            return _move(project, target, known_pass)
        finally:
            if held is not None and not held.over:
                held.done()  # its folder could not be opened; the private name stays on record for recovery

    return _in_time(row.get("open") or row["folder"], publish, LOCKED_SECONDS, given_up,
                    lambda moved: _landed_late(project, dict(row), moved, known_pass))


def _landed_late(project, row, moved, known_pass, *, renamed=False):
    """In the thread of that rename. The file leaves the pass folder at once when its record is no pass; what else could
    not be moved while the folder did not answer is tried again now."""
    try:
        for _ in range(ROUNDS if renamed or moved[2] == PASS else 0):
            with _open(project, row["run"], write=True) as (db, root):
                if not _record(project, db, root, row, moved, known_pass):
                    break
                now = _standing(project, db, root, _settings(project), row["run"], row["pid"], snapshot=row["snapshot"])
            moved = _move(project, {**row, "target": None if now.label == PASS else now.label, "passes": now.depends},
                          known_pass)
    except Exception:
        logging.getLogger(__name__).exception("A copied file was left in its queue")
    settle(project, retry=True, wait=0)


def _damaged(project, root, timeout=30):
    """Can the file of this inspection not be read (``unstarted``)? One that is there and does not open counts as
    such when the follow-up loop has waited for it; until then nothing is concluded, and what asks for it waits as well."""
    from . import unstarted

    if root.name in unstarted.unreadable_inspections(project):
        return True
    if not store.run_file(root):
        if unstarted.waited_for(project, root.name) or unstarted.does_not_open(root):
            raise sqlite3.OperationalError("unable to open database file")
        return True   # it is lost
    try:
        with closing(sqlite3.connect((root / "run.sqlite").resolve().as_uri() + "?mode=ro", uri=True, timeout=timeout)) as db:
            db.execute("select 1 from run limit 1").fetchone()
            db.execute("select 1 from photos limit 1").fetchone()
        return False
    except sqlite3.Error as exc:
        return not (unstarted.passing(exc) or unstarted.closed(exc))


@contextmanager
def _open(project, run, *, write=False, listed=False, receipt=False):
    """``(connection with the ledger attached, the inspection's folder or None when it is deleted)``. ``write``: nobody
    can change a verdict until this ends (rule C5): the project lock, and the write locks of both stores. ``listed``: the
    list of the ledger says where the file lies. Then an inspection whose file is damaged is asked as little as a deleted
    one: none of its passes stands (``carried.follows``), and its files leave the pass folder."""
    from . import inspection

    directory, root = store.v2_dir(project), inspection.home(project) / run
    # Once the file is out the receipt can wait for the short round. A reader must not hold the
    # project and ledger for a full inspection timeout at every attempt to commit that receipt.
    timeout = WITHDRAW_SECONDS if receipt else 30
    with store.project_lock(project) if write else nullcontext():
        if root.is_symlink() or (listed or not store.run_file(root)) and _damaged(project, root, timeout):
            with decision_records.connection(directory) as db:
                if write:
                    db.execute("begin immediate")
                yield db, None
            return
        with inspection.connection(root, timeout=timeout) as db:
            if write:
                decision_records.begin_run_write(db, root)
            else:
                decision_records.attach(db, directory)
            yield db, root


# ---------------------------------------------------------------- the files of ended passes leave first

LEFT_AT_ONCE = 1000       # how many files leave between two questions what their records say now
TURN_SECONDS = 5          # how long one project goes on with what can wait, before another has its turn
ROUND_SECONDS = 10        # how long the follow-up loop waits for one project
RECORDED_AT_ONCE = 200    # how many of these are recorded in one step, which holds the locks


def _folder_of(row):
    """What identifies the folder that a listed file was put in."""
    return row["folder"], row["registration"], row["output"], row["inside"]


# A rename survives a rollback of the verdict. The mover checks only those
# receipts and uses the same folder comparison as a restart if one is missing.
_early_moves = {}


def _check_early_moves(project, directory):
    key = str(directory)
    with _guard:
        moved = _early_moves.pop(key, None)
    if not moved:
        return
    try:
        with decision_records.connection(directory) as db:
            missing = any(db.execute(f"""select 1 from mes.copy_files
                where run=? and pid=? and snapshot=? and label=? and not exists (
                    select 1 from mes.live_copy_returns where {_ROW} and state in (?,?))""",
                (*file, PASS, *file, PENDING, FAILED)).fetchone() for file in moved)
        if missing:
            # Recheck the actual location. A newer decision can have moved it again.
            look(project, _settings(project), unlisted=False)
    except Exception:
        with _guard:
            _early_moves.setdefault(key, set()).update(moved)
        _urgent_for(project)
        raise


def _urgent_for(project):
    with _guard:
        _urgent[str(store.v2_dir(project))] = dict(project)


def _before_commit(project, db, withdrawals):
    """The writer already has the verdict and the list. Never ask _open, _standing or the ledger again
    from the rename thread. Only a recorded, unambiguous copy may use the fast path. A drive that fails
    or does not answer cannot prevent the withdrawal itself from being recorded.
    """
    from . import pass_releases
    from .approval_revision import previewing

    if not line_outputs_allowed() or pass_releases.simulating.get() or pass_releases.only_asked() or previewing.get():
        return
    for row, target in withdrawals:
        if target not in (REVIEW, REJECT) or row["label"] not in (None, PASS) and not row["entering"]:
            continue
        key = _key(row)
        if db.execute(f"select 1 from mes.live_copy_returns where {_ROW} and leftAt is not null", key).fetchone():
            continue
        # One clock even for many copies and many photos in the same transaction.
        if getattr(db, "withdraw_begin", None) is not db.began or not hasattr(db, "withdraw_until"):
            db.withdraw_begin = db.began
            db.withdraw_until = time.monotonic() + WITHDRAW_SECONDS
        left = None
        if (row["published"] and row["output"] and plain(row["name"]) and
                (not row["snapshot"] or plain(row["snapshot"]) and not db.execute(
                    """select 1 from mes.copy_files where snapshot=? and name=? and run!=? and published=1 limit 1""",
                    (row["snapshot"], row["name"], row["run"])).fetchone())):
            limit = db.withdraw_until - time.monotonic()
            if limit > 0:
                stop = threading.Event()
                work = partial(_withdraw_first, project, dict(row, target=target), stop)
                state, place, withdrawn = _in_time(row["folder"], work, limit, stop,
                                           withdrawal=(str(store.v2_dir(project)), key))
                if state == MOVED:
                    left = place
                elif place == REPLACED:
                    # Do not start a second move of the namesake in this same
                    # attempt. The ordinary recorder tells the person what changed.
                    db.execute(f"update mes.live_copy_returns set detail=? where {_ROW}", (REPLACED, *key))
        if left:
            db.execute(f"update mes.live_copy_returns set leaves=?,leftAt=?,leftFile=? where {_ROW}",
                       (left, datetime.now(timezone.utc).isoformat(), withdrawn, *key))
        else:
            db.withdraw_warning = copy_warning(db, row["run"], row["pid"], also=getattr(db, "withdraw_warning", None))
        # Even after a rename, the receipt may have to wait for an inspection writer.
        _urgent_for(project)


def _withdraw_first(project, row, stop):
    """Use the same proof and no-replace rename as a batch. No verdict, inspection or digest lookup."""
    if blocked := _locate(project, row):
        return blocked
    for review in (False, True):
        if stop.is_set():
            break
        state, ways, _ = _ways_out(project, row, [row], review)
        if state != FOUND or not ways:
            break
        state, result, _ = _renamed_out(project, row, ways, stop)
        if state != FOUND:
            return state, result, None
        _, gone, refused = result
        if gone:
            _, folder, name = ways[0]
            # Also runs when the folder answers after the writer's deadline.
            with _guard:
                _early_moves.setdefault(str(store.v2_dir(project)), set()).add(_key(row))
            _urgent_for(project)
            return MOVED, f"{folder}/{name}", row.get("leftFile")
        if not refused:
            break
    return FAILED, None, None


def _reappeared(db, row):
    """An acknowledgement of an absence does not cover a file found in the original pass folder."""
    db.execute(f"""update mes.live_copy_returns set state=?,detail=null,recheck=0,settledAt=null,
                   ackAt=null,ackBy=null,ackNote=null,leftAt=null,leaves=null,leftFile=null
                   where {_ROW} and state=? and target is not ?""", (PENDING, *_key(row), MISSING, PASS))


def _plan_exit(db, way):
    row, folder, goes = way
    if row["state"] == MISSING:
        _reappeared(db, row)
    db.execute(f"update mes.live_copy_returns set leaves=?,leftAt=null,leftFile=null where {_ROW}",
               (f"{folder}/{goes}", *_key(row)))


def _leave(project, retry):
    """THE FILES OF ENDED PASSES LEAVE THE PASS FOLDER FIRST: all that wait, by renames, before any of them is read, compared or
    recorded. Whoever takes files from that folder in the meantime takes them as passes.

    What is known before the first rename is on the disk for the whole set: where each file goes (``leaves``). After a stop
    a file is in the pass folder, and leaves again, or where that says, and is recorded from there (``_went_out``). That a group
    is out is one more step for the group (``leftAt``). The bytes are compared when a file is recorded: one that is not the photo
    leaves all the same. No file is replaced: where another has the name, the file gets one that says where it came from.

    The names come from the records. Left to a move of its own (``_settle_file``) is a file whose name alone does not say that it is
    the copy: in a folder that is not known to be the one it was put in, of an earlier version that did not record it, and one
    that shares its name with the copy of another record. Even one file leaves before its inspection is opened."""
    directory = store.v2_dir(project)
    with decision_records.connection(directory) as db:
        rows = [row for row in _due(db, retry) if row["published"] and (row["label"] == PASS or row["entering"])
                and row["target"] in (REVIEW, REJECT) and not row["leftAt"] and row["output"]
                and not (row["state"] == PENDING and row["detail"] == REPLACED)
                and plain(row["name"]) and (not row["snapshot"] or plain(row["snapshot"]))]
        shared = set(db.execute("""select snapshot,name from mes.copy_files where snapshot!='' and published=1
                                   group by 1,2 having count(distinct run)>1""")) if any(row["snapshot"] for row in rows) else ()
    rows = [row for row in rows if (row["snapshot"], row["name"]) not in shared]
    if not rows:
        return 0
    groups = {}
    for row in rows:
        # An earlier version did not record the registration: then the time of its inspection says which it was.
        groups.setdefault((row["snapshot"], row["label"], *_folder_of(row), None if row["registration"] else row["run"]), []).append(row)
    closed, out = set(), 0
    while groups:
        plans = {}
        for group, waiting in groups.items():
            first = waiting[0]
            if not _locate(project, first):
                found = _in_time(first["open"], partial(_ways_out, project, first, waiting, group in closed), MOVE_SECONDS)
                if found[0] == FOUND and found[1]:
                    plans[group] = found[1]
        if not plans:
            break
        # No file is moved before all parts are stored: a stop between two of them leaves every file in the pass folder.
        _in_parts(directory, (way for ways in plans.values() for way in ways), _plan_exit)
        again = {}
        for group, ways in plans.items():
            done, refused = _go_out(project, groups[group][0], ways)
            out += done
            if refused and group not in closed:
                closed.add(group)   # its reject folder cannot be written: the rest leaves for the review folder
                again[group] = [row for row, _, _ in refused]
        groups = again
    return out


@contextmanager
def _put_in(project, first):
    """The folder that holds the verdict folders these files were put in, or None when it is not known to be that one."""
    with _output(project, first["open"]) as opened, copy_records.moving(project, opened, first["snapshot"]):
        fd = output = opened[1]
        if first["snapshot"]:
            try:
                fd = os.open(first["snapshot"], _DIRECTORY, dir_fd=output)
            except FileNotFoundError:
                yield None   # it was taken as a whole
                return
        try:
            yield fd if opened.mark == "confirmed" and _original(first, opened, output, _inside(output, first)) else None
        finally:
            if fd != output:
                os.close(fd)


def _ways_out(project, first, rows, reject_closed):
    """``(file, folder, its name there)`` of those that lie in the pass folder. Only names are read."""
    from . import inspection

    ways, taken, opened = [], {}, {}
    try:
        with _put_in(project, first) as fd:
            if fd is None:
                return FOUND, ways, None
            try:
                opened[PASS] = os.open(PASS, _DIRECTORY, dir_fd=fd)
            except FileNotFoundError:
                return FOUND, ways, None
            # A single withdrawal needs two name lookups, regardless of the size of either folder.
            single = len(rows) == 1
            there = None if single else set(os.listdir(opened[PASS]))
            for row in rows:
                name, folder = _name_there(fd, row, row["exact"]), REVIEW if reject_closed else row["target"]
                if single:
                    row["source"] = _entry(opened[PASS], name)
                if (row["source"] is None if single else name not in there):
                    continue   # what became of it is said when it is recorded
                if folder not in opened:
                    try:
                        with inspection.child_directory(fd, folder) as directory:
                            opened[folder], taken[folder] = os.dup(directory), set() if single else set(os.listdir(directory))
                    except OSError:
                        if folder != REJECT:
                            raise
                        with inspection.child_directory(fd, REVIEW) as directory:   # as ``_into``
                            opened[folder], taken[folder] = os.dup(directory), set() if single else set(os.listdir(directory))
                        reject_closed = True
                occupied = _entry(opened[folder], name) is not None if single else name in taken[folder]
                goes = _other_name(opened[folder], name, PASS) if occupied else name
                taken[folder].add(goes)
                row["name"] = name
                ways.append((row, REVIEW if reject_closed else folder, goes))
            return FOUND, ways, None
    except (ApiV2Error, OSError, sqlite3.Error) as exc:
        return FAILED, type(exc).__name__, None
    finally:
        for directory in opened.values():
            os.close(directory)


def _go_out(project, first, ways):
    """The renames of one folder. Before each group of them its records are asked again: a pass that stands again stays.
    Returns how many files are out, and those that the reject folder did not take."""
    directory, out = store.v2_dir(project), 0
    while ways:
        now, ways = ways[:LEFT_AT_ONCE], ways[LEFT_AT_ONCE:]
        with decision_records.connection(directory) as db:
            now = _still_ended(project, db, now)
        while now:
            given_up = threading.Event()
            found = _in_time(first["open"], partial(_renamed_out, project, first, now, given_up), MOVE_SECONDS, given_up)
            if found[0] != FOUND:
                return out, []   # it does not answer: they wait, and are looked for where the plan says
            tried, gone, refused = found[1]
            if gone:
                at = datetime.now(timezone.utc).isoformat()
                with decision_records.connection(directory) as db:
                    db.execute("begin immediate")
                    db.executemany(f"update mes.live_copy_returns set leftAt=?,leftFile=? where {_ROW} and leaves is not null",
                                   ((at, row.get("leftFile"), *_key(row)) for row in gone))
            out += len(gone)
            if refused:
                return out, now[tried:] + ways
            if not tried:
                return out, []
            now = now[tried:]
    return out, []


def _still_ended(project, db, ways):
    from . import pass_stops

    state = _settings(project)
    stops = pass_stops.Stops(project, state, db) if state is not None else None
    kept = []
    for way in ways:
        row = way[0]
        try:
            passes = verdict_now(project, db, state, row["run"], row["pid"], stops=stops, snapshot=row["snapshot"]).label == PASS
        except Exception:   # what cannot be asked is no pass
            passes = False
        if not passes:
            kept.append(way)
    return kept


def _renamed_out(project, first, ways, given_up):
    """``(how many were tried, the files that are out, whether the reject folder refused the next one)``."""
    from . import inspection

    began, tried, gone, opened = time.monotonic(), 0, [], {}
    try:
        with _put_in(project, first) as fd:
            if fd is None:
                return FAILED, PLACE_CHANGED, None
            opened[PASS] = os.open(PASS, _DIRECTORY, dir_fd=fd)
            output, top = copy_records.current_output()
            within = first["snapshot"] + "/" if first["snapshot"] else ""
            paths = [f"{within}{PASS}/{row['name']}" for row, _, _ in ways]
            root = os.fstat(top).st_ino
            recorded = {entry.path: entry.item.ino for entry in copy_records.written_to(_data(project), output, paths)
                        if entry.root_ino == root}
            refused = False
            for row, folder, goes in ways:
                if given_up.is_set() or time.monotonic() - began > MOVE_SECONDS / 4:
                    break
                try:
                    if folder not in opened:
                        with inspection.child_directory(fd, folder) as directory:
                            opened[folder] = os.dup(directory)
                    if _entry(opened[folder], goes) is None:   # else somebody has just put a file there: its own move sees to it
                        # Entries with shared names are never in this batch. For the original pass folder
                        # the recorded name is enough to withdraw first and compare later (R204).
                        number = recorded.get(f"{within}{PASS}/{row['name']}")
                        previous = PASS
                        if number is not None and _named_pass(row, row["name"], opened[PASS]):
                            with _held_file(row["name"], opened[PASS]) as file:
                                info = os.fstat(file)
                                if row.get("source") and not os.path.samestat(row["source"], info):
                                    return FAILED, REPLACED, PASS
                                follows = info.st_ino == number
                                if not stat.S_ISREG(info.st_mode):
                                    tried += 1
                                    continue
                                inode = _rename(row["name"], opened[PASS], goes, opened[folder], file)
                        else:
                            with closing(_Copy(project, row, output, top, fd, within, row["name"])) as proof:
                                if row.get("source") and (info := proof._stat(PASS)) and not os.path.samestat(row["source"], info):
                                    return FAILED, REPLACED, PASS
                                if not proof.leaves(PASS):
                                    tried += 1
                                    continue
                                # A look can find a copy put back by hand. Its writing
                                # record still names its previous folder, just as in _into.
                                record = proof.looks(PASS)
                                follows = record is not None or proof.numbered(PASS)
                                if record:
                                    previous = record.path.split("/")[-2]
                                info = os.fstat(proof.file(PASS))
                                inode = _rename(row["name"], opened[PASS], goes, opened[folder], proof.file(PASS))
                        # A copy across volumes does not retain the identity of the source.
                        row["leftFile"] = _withdrawn_file(info) if inode is None else None
                        if follows:
                            copy_records.renamed(previous, row["name"], folder, goes, inode)
                        gone.append(row)
                except FileNotFoundError:
                    pass   # it was taken since
                except OSError:
                    if folder != REJECT:
                        raise
                    refused = True
                    break
                tried += 1
            _flush(*opened.values())
            return FOUND, (tried, gone, refused), None
    except (ApiV2Error, OSError, sqlite3.Error) as exc:
        return FAILED, type(exc).__name__, None
    finally:
        for directory in opened.values():
            os.close(directory)


def _record_left(project, rows):
    """Files of one inspection that left one pass folder together (``_leave``): each is compared with its photo, without any
    lock, and then the list, the receipt and the queue say of all of them where they lie, in one step. Returns the keys of
    those that need a look of their own: not found where they were to go, or their verdict changed since."""
    from . import unstarted

    if len(rows) == 1:
        # The final group also comes here. For a lone receipt the single-file
        # comparison checks just the two folders named in the plan, honours the
        # digest deadline and does not fall back to a second try on a busy file.
        row, = rows
        with unstarted.logged(store.v2_dir(project), f"A copied file was left in its queue ({row['run']}-{row['pid']})"):
            if _settle_file(project, row):
                return [_key(row)]
        return []

    keys, first = [_key(row) for row in rows], dict(rows[0])
    if _locate(project, first):
        return keys

    def look():
        try:
            with _put_in(project, first) as fd, _output(project, first["open"]) as opened:
                if fd is None:
                    return FOUND, [], None
                _flush_folder(fd, *FOLDERS)
                began, found = time.monotonic(), []
                directory = os.open(PASS, _DIRECTORY, dir_fd=fd)
                try:
                    there = set(os.listdir(directory))
                finally:
                    os.close(directory)
                for row in rows:
                    if time.monotonic() - began > MOVE_SECONDS / 4:
                        break
                    row = dict(row, open=first["open"], owner=first["owner"], path=first["path"], seen={}, tells=True)
                    row["name"] = _name_there(fd, row, row["exact"])
                    found.append((row, None if row["name"] in there else _went_out(project, row, opened[1], fd, row["name"], flushed=True)))
                return FOUND, found, None
        except (ApiV2Error, OSError, sqlite3.Error) as exc:
            return FAILED, type(exc).__name__, None

    state, found, _ = _in_time(first["open"], look, MOVE_SECONDS)
    if state != FOUND:
        return keys
    alone = keys[len(found):] + [_key(row) for row, moved in found if moved is None]
    found = [one for one in found if one[1] is not None]
    if found:
        try:
            with _open(project, first["run"], write=True, listed=True, receipt=True) as (db, root):
                changed = [_key(row) for row, moved in found if _record(project, db, root, row, moved, row["label"] == PASS)]
        except Exception as exc:   # none of them is recorded: each is asked by itself
            unstarted.say(store.v2_dir(project), "Files that left the pass folder together are recorded one by one", exc)
            return keys
        alone += changed
    return alone


def _settle_file(project, row):
    """Move one queued file to where its record belongs. True: the verdict changed meanwhile, go on."""
    # The short deadline releases the decision writer, not the drive. Join only the
    # matching rename, without the ledger, inspection or project lock. If the drive
    # times out, the ordinary failure and retry path still applies.
    with _guard:
        moving = _withdrawing.get((str(store.v2_dir(project)), _key(row)))
    if moving:
        thread, until, answer = moving
        thread.join(max(0, until - time.monotonic()))
        if answer and answer[0][0] == MOVED:
            row["leaves"], row["leftFile"] = answer[0][1:]
    listed = bool(row["published"])
    with _open(project, row["run"], listed=listed, receipt=bool(row["leftAt"])) as (db, root):
        now = _standing(project, db, root, _settings(project), row["run"], row["pid"], snapshot=row["snapshot"])
        place_unknown = row["label"] is None and (row["earlier"] or row["actor"] in (None, "server")) and _no_place(db, root, row)
    known_pass, row["seen"], row["passes"], row["tells"] = row["label"] == PASS, {}, now.depends, True
    blocked = _locate(project, row)
    if row["label"] is None and row["earlier"] and not blocked:
        lies = _bounded(project, {**row, "target": None}, known_pass)
        if lies[0] == FOUND and lies[2] == PASS:
            row["earlier"] = 0   # it was a pass there as well, and may go back
    if place_unknown and not blocked:
        # An earlier version did not note where it put the file, and nobody decided anything: it only leaves the pass
        # folder. In another folder it stays until somebody acts on its photo, and the receipt names the folder now.
        found = _bounded(project, {**row, "target": None}, known_pass)
        if found[0] == FOUND and found[2] != PASS:
            with _open(project, row["run"], write=True) as (db, root):
                _lies(project, db, row, found[2], now)
                for table, column in (("copy_files", "snapshot"), ("live_copy_returns", "publication")):
                    db.execute(f"delete from mes.{table} where run=? and pid=? and {column}=?", _key(row))
                _move_receipt(db, root, row)
            return False
    # Out of the pass folder, or between the other two: without any lock. Into the pass folder: only look, here.
    prove = now.label == PASS and not row["earlier"] and _enters(project)
    attempt = dict(row, target=None if now.label == PASS else now.label, prove=prove)
    if row["state"] == PENDING and row["detail"] == REPLACED and now.label != PASS:
        moved = FAILED, REPLACED, PASS
    else:
        moved = blocked or _bounded(project, attempt, known_pass)
    if moved[0] == PENDING:
        return False
    if moved[0] == FOUND:
        row["held"] = attempt.pop("held", None)
    try:
        stage = row["stage"]
        with _open(project, row["run"], write=True, listed=listed, receipt=bool(row["leftAt"])) as (db, root):
            again = _record(project, db, root, row, moved, known_pass)
        if moved[0] == STAGED:
            _discard(project, row, stage)
        return again
    finally:
        _release(project, row)


def _discard(project, row, stage):
    """The staged file of a plan that was taken back. One that stays is of no use to anybody, and in no verdict folder."""
    def work():
        try:
            with _output(project, row.get("open") or row["folder"]) as opened:
                discard(opened[1], stage, _root(project, row), row["pid"])
        except (ApiV2Error, OSError):
            logging.getLogger(__name__).warning("A staged copy that is not needed any more could not be deleted")
        return FOUND, None, None

    _in_time(row.get("open") or row["folder"], work, MOVE_SECONDS)


def _no_place(db, root, row):
    """Did an earlier version make this copy, which kept no folder in its receipt?"""
    if root is None or not db.execute("select 1 from main.sqlite_master where name=?",
                                      ("export_copies" if row["snapshot"] else "snapshots",)).fetchone():
        return False
    if row["snapshot"]:
        if "label" not in {column[1] for column in db.execute("pragma main.table_info(export_copies)")}:
            return True
        return db.execute("select 1 from main.export_copies where snapshot=? and pid=? and label is null",
                          (row["snapshot"], row["pid"])).fetchone() is not None
    if "copiedLabel" not in {column[1] for column in db.execute("pragma main.table_info(snapshots)")}:
        return True
    return db.execute("select 1 from main.snapshots where pid=? and copied=1 and copiedLabel is null", (row["pid"],)).fetchone() is not None


def _record(project, db, root, row, moved, known_pass):
    """Under the locks: compare once more, publish into the pass folder, and say what became of the file."""
    from . import pass_stops

    if replaced := (row.get("seen") or {}).pop("replaced", None):
        _tell_replaced(project, db, row, *replaced)
    if row.get("state") == MISSING and (row.get("seen") or {}).get("in_pass"):
        _reappeared(db, row)  # the individual move can also be the first to see it
    queued = db.execute(f"select state,detail,place,ackAt from mes.live_copy_returns where {_ROW}", _key(row)).fetchone()
    if queued is None:
        return False
    if (row.get("seen") or {}).pop("absent", False):
        # An acknowledgement is for the observed file only. If it disappears, a new file under its name
        # requires a new finding. Keep an unanswered finding visible until a person has seen it.
        db.execute(f"""update mes.copy_findings set settledAt=? where {_ROW} and kind=? and name=?
                       and ackAt is not null and settledAt is null""",
                   (datetime.now(timezone.utc).isoformat(), *_key(row), FOREIGN, row["name"]))
    if apart := (row.get("seen") or {}).pop("apart", None):
        _tell_apart(project, db, row, *apart)
    current = db.execute("select published,stage,label,entering,earlier from mes.copy_files where run=? and pid=? and snapshot=?",
                         _key(row)).fetchone()
    if current and not current[4]:
        row["earlier"] = 0   # a person judged the photo since the queue was read
    if current and tuple(current[:2]) != (row["published"], row["stage"]):
        # The watch settled its own plan, or made a new one: that is newer than what was read before the move.
        row.update(zip(("published", "stage", "label", "entering"), current))
        return True
    settings = _settings(project)
    now = _standing(project, db, root, settings, row["run"], row["pid"], snapshot=row["snapshot"])
    state, detail, place = moved
    if state == ELSEWHERE:
        return not now.depends or _stays_elsewhere(project, db, root, row, place, now)
    risky = row["label"] in (None, PASS) or bool(row["entering"])   # the file may be, or have been, in the pass folder
    if row["earlier"] and now.label == PASS and place not in (None, PASS):
        # It passes again before the file was moved: an earlier version left it there, and nobody judged its photo since.
        _lies(project, db, row, place, now)
        db.execute(f"update mes.live_copy_returns set state=?,settledAt=?,detail=null,target=?,place=null,recheck=0 where {_ROW}",
                   (MOVED, datetime.now(timezone.utc).isoformat(), place, *_key(row)))
        _move_receipt(db, root, row)
        return False
    if now.label == PASS and place != PASS and not _enters(project):
        return False
    if state in (FOUND, MOVED) and place != now.label:
        _lies(project, db, row, place, now)
        _move_receipt(db, root, row)  # _enter commits this observation before trying to publish
        if now.label != PASS:
            return True
        entered = _enter(project, db, root, row, known_pass, now)
        if isinstance(entered, bool):
            return entered
        state, detail, place = entered
    at, reported = datetime.now(timezone.utc).isoformat(), queued[0] == MISSING or queued[:2] == (GONE, REPLACED)
    if state == MISSING and now.quiet:
        body = db.execute("select body from mes.decisions where id=?", (f"{row['run']}-{row['pid']}",)).fetchone()
        now = replace(now, quiet=not (body and _rejected_since(body[0], pass_stops.Stops(project, settings or {}, db))))
    held = now.label == PASS or now.quiet   # nobody said anything against the part
    if not row["published"] and state in (STAGED, MISSING):
        if row["snapshot"]:
            return False   # what became of the whole copy is asked first (``unfinished``)
        _settle_plan(project, db, root, row, moved, passed=held)
        if state == STAGED or row["label"] != PASS or held:
            return False
    receipt = False
    if state == MISSING and row["entering"]:
        # A stop came during a rename into the pass folder: it may have got there and been taken as the pass it was.
        _lies(project, db, row, PASS, now)
        receipt = True
    if state == MISSING and detail == NO_PASS_FOLDER and now.quiet and not reported:
        state = FAILED   # the drive may come back with the file: it waits, and then leaves the pass folder
    told = detail == REPLACED and bool(row["published"])   # a person sees where the file went that had its name: that is one line
    if state == MISSING and not reported and (held or row["label"] not in (None, PASS) or told):
        state = GONE
        # The list keeps a file that was taken as the pass it was, also while the project holds that pass: when a person
        # rejects the part later, or its picture elsewhere, the file is reported.
        if row["label"] != PASS and (now.label == PASS or row["label"] is not None):
            db.execute("delete from mes.copy_files where run=? and pid=? and snapshot=?",
                       (row["run"], row["pid"], row["snapshot"]))
    elif place is not None and not (state == FAILED and detail in (NO_PROOF, NAMESAKE, REPLACED, ANOTHER)):
        _lies(project, db, row, place, now)
        receipt = True
    _finish_move_queue(project, db, row, queued, now, at, state, detail, reported, risky)
    if receipt:
        _move_receipt(db, root, row)
    return False


def _finish_move_queue(project, db, row, queued, now, at, state, detail, reported, risky):
    if state in (MISSING, GONE):   # what the look found was gone before it could be moved. A new report says it by itself.
        db.execute(f"update mes.copy_findings set went='',movedAt=?,settledAt=? where {_ROW} and {_NOT_MOVED}",
                   (at, at if state == MISSING and not queued[3] else None, *_key(row)))
    if state == FOUND:
        state = MOVED
    placed = state == FAILED and detail in (RELEASED, PLACE_CHANGED, PLACE_UNKNOWN)
    if not reported and (placed or state == FAILED and detail in ("folder_unavailable", "folder_missing")):
        if now.label == PASS and row["label"] == PASS and row["published"] and not row.get("leaves") and not row["entering"]:
            db.execute(f"delete from mes.live_copy_returns where {_ROW}", _key(row))
            return   # a person affirmed the existing pass and there is no outstanding move
        if detail == RELEASED and not risky:
            state = GONE   # not in a pass folder, and nothing the server could do about it
    path = row.get("path") if state == FAILED and detail in _BY_HAND else None
    if reported and state in (MISSING, FAILED) and not (placed and detail == RELEASED and not queued[3]):
        # Reported before: the report, its acknowledgement and its time stay as they are.
        db.execute(f"update mes.live_copy_returns set recheck=?,detail=? where {_ROW}",
                   (int(state == FAILED), detail if state == MISSING and REPLACED not in (detail, queued[1]) else queued[1],
                    *_key(row)))
        return
    if state == queued[0] == FAILED and (
            tuple(queued[1:3]) == (detail, path) and placed
            or detail != RELEASED and queued[1] in (PLACE_CHANGED, PLACE_UNKNOWN)   # it does not answer now, and is still not known
            or queued[1] == RELEASED and row.get("owner") is None):   # a registry without its history says less
        db.execute(f"update mes.live_copy_returns set target=? where {_ROW}", (now.label, *_key(row)))
        return
    db.execute(f"update mes.live_copy_returns set state=?,settledAt=?,detail=?,target=?,place=?,recheck=0 where {_ROW}",
               (state, at, detail, now.label, path, *_key(row)))
    if state != FAILED:   # a file that is only not found now may be where it was to go when the folder answers
        db.execute(f"update mes.live_copy_returns set leaves=null,leftAt=null,leftFile=null where {_ROW} and leaves is not null", _key(row))
    if (risky and now.label != PASS and not queued[3] and row["upgrade"] != LISTED
            and (state == MISSING or placed and state == FAILED)):
        _notify(db, project, row, at, detail)
    if state == FAILED:
        logging.getLogger(__name__).warning("A copied file could not be moved to the folder of its verdict (%s)", detail)


def _stays_elsewhere(project, db, root, row, place, now):
    """A move that waited found the file of a pass in another folder than the list says: it is not carried out."""
    told = _lies_elsewhere(db, row, row["label"], place, now)
    _lies(project, db, row, place, now)
    db.execute(f"update mes.live_copy_returns set state=?,settledAt=?,detail=null,target=?,place=null,recheck=0 where {_ROW}",
               (MOVED, datetime.now(timezone.utc).isoformat(), place, *_key(row)))
    _move_receipt(db, root, row)
    _say_where(project, told)
    return False


def _enters(project):
    """May the file of a pass go into the pass folder now? Not before its record was compared with its inspection: that
    comparison carries the move out when it is made. Nor before the last step of a start: ``begun`` carries it out then."""
    from . import carried, pass_stops

    if pass_stops.starting(project):
        with _guard:
            _withheld.add(str(store.v2_dir(project)))
        return False
    return carried.ready(project)


def _enter(project, db, root, row, known_pass, now):
    """The rename into the pass folder, like a first publication: that it is about to be made is on record before it, and
    the verdict is asked once more in the reservation that holds until it is done. Returns what the move answers, or what
    ``_record`` returns."""
    from . import drift_gate

    _put(db, row, row["label"], now, entering=1)
    # The old unconfirmed destination was needed to find the source. Once the new
    # rename starts, it can no longer say where the file is, even after a stop.
    db.execute(f"update mes.live_copy_returns set detail=null where {_ROW} and detail like '{NOT_FLUSHED}%'", _key(row))
    if root is None:
        db.commit()
        db.execute("begin immediate")
    else:
        _begin(project, db, root)
    given, asked = SimpleNamespace(rests=None), []
    # What the drift watch says is asked while nothing can be written there, until the file is renamed.
    with drift_gate.commit(store.v2_dir(project)) as gate:
        gate.shut(lambda held: asked.append(_standing(
            project, db, root, _settings(project), row["run"], row["pid"], held, snapshot=row["snapshot"], asker=given)))
        if not asked:
            _put(db, row, row["label"], now)
            return False   # its store does not answer: the file waits for a later round
        now, enters = asked[0], _enters(project)
        if now.label != PASS or not enters:
            _put(db, row, row["label"], now)
            return enters
        moved = _into_pass_folder(project, row, known_pass, given.rests)
    if moved[0] == ELSEWHERE:   # somebody moved it since the look
        return _stays_elsewhere(project, db, root, row, moved[2], now)
    if moved[0] == PENDING or moved[0] == FAILED and moved[1] not in (*_NOT_TRIED, NO_PROOF, NAMESAKE):
        row["entering"] = 1   # nobody can say now whether the file got there
        return False if moved[0] == PENDING else moved
    if moved[2] is None:
        _put(db, row, row["label"], now)
    return moved[1] == PASS_CHANGED or moved   # True: the file is where it was, and its verdict is read again


def _tell_apart(project, db, row, kind, went, name, other):
    """A person is to see once what lay in the pass folder of a folder that is not the registered one."""
    copy = dict(row, name=name)
    if db.execute(f"select 1 from mes.copy_findings where {_ROW} and kind=? and name=? and went is ? and settledAt is null",
                  (*_key(copy), kind, name, went)).fetchone():
        return
    number = _finding(db, kind, copy, went=went, reason="other_folder")
    db.execute("update mes.copy_findings set other=?,movedAt=? where id=?",
               (other, datetime.now(timezone.utc).isoformat() if kind == FOUND else None, number))
    logging.getLogger(__name__).warning(
        "Project %s, inspection %s: another folder is connected in the place of the output folder %s; the file %s in its %s %s",
        project["id"], row["run"], row["folder"], row["name"], PASS,
        f"is the photo and was moved to {_file(name, row['snapshot'], went)}" if kind == FOUND else "is not the photo and was left there")


def _tell_replaced(project, db, row, folder, went, name):
    """A person is to see once that the file taken out of the pass folder under this name is not the photo that was judged."""
    # A look may have found the same file there (``FOUND``): this says more about it.
    db.execute(f"update mes.copy_findings set settledAt=? where {_ROW} and {_NOT_MOVED}",
               (datetime.now(timezone.utc).isoformat(), *_key(row)))
    number = _finding(db, REPLACED, dict(row, name=went), went=folder, reason=row.get("reason"))
    db.execute("update mes.copy_findings set other=?,movedAt=? where id=?",
               (name, datetime.now(timezone.utc).isoformat(), number))
    logging.getLogger(__name__).warning(
        "Project %s, inspection %s: the file %s was moved from %s to %s: it does not hold the photo that was judged",
        project["id"], row["run"], _file(name, row["snapshot"], PASS), PASS, _file(went, row["snapshot"], folder))


def _lies(project, db, row, place, now):
    """Record the file on the list, then in its queue. Write the receipt after the queue has its final state."""
    seen = row.get("seen") or {}
    if name := seen.pop("name", None):   # another file has the name (``_two_files``)
        row.update(name=name, exact=1)
    if seen.get("place") == place:
        output, inside = seen["output"], seen["inside"]
    else:
        output, inside = row["output"], row["inside"] if place == row["label"] else None
    row.update(label=place, published=1, stage=None, entering=0, output=output, inside=inside, leaves=None, leftAt=None)
    if place == PASS and project is not None:
        with _guard:
            _entered.setdefault(str(store.v2_dir(project)), set()).add((row["run"], row["pid"]))
    _put(db, row, place, now)
    if name:
        db.execute(f"update mes.live_copy_returns set name=? where {_ROW}", (name, *_key(row)))
    db.execute(f"update mes.live_copy_returns set leaves=null,leftAt=null,leftFile=null where {_ROW} and leaves is not null", _key(row))
    other = seen.pop("other", None)
    if other and not db.execute(f"select 1 from mes.copy_findings where {_ROW} and {_NOT_MOVED}", _key(row)).fetchone():
        number = _finding(db, NOTED, row, went=place, reason=TAKEN)
        db.execute("update mes.copy_findings set other=? where id=?", (other, number))
    _found_goes(project, db, row, place, now, other)


def _move_receipt(db, root, row):
    place, output, inside = row["label"], row["output"], row["inside"]
    if root is not None and row["snapshot"]:
        exported(db, row["snapshot"], row["folder"], [(row["pid"], row["name"], place)], registration=row["registration"],
                 output=output, inside={place: inside})
    elif root is not None and db.execute("select 1 from main.sqlite_master where name='snapshots'").fetchone():
        run_columns(db)
        copied(db, row["pid"], place, row["name"])
        db.execute("update main.snapshots set copiedOutput=coalesce(?,copiedOutput),copiedInside=? where pid=?",
                   (output, inside, row["pid"]))


def _found_goes(project, db, row, place, now, other=None):
    """What the look found is told to the end: where the file went and when, or that it lies where its record says."""
    if place == PASS:
        _settled(db, row, ELSEWHERE, *((FOUND,) if now.label == PASS else ()))
        return
    if db.execute(f"""update mes.copy_findings set went=?,movedAt=?,name=?,other=coalesce(?,other),reason=?
                      where {_ROW} and {_NOT_MOVED}""",
                  (place, datetime.now(timezone.utc).isoformat(), row["name"], other, now.why, *_key(row))).rowcount:
        logging.getLogger(__name__).warning(
            "Project %s, inspection %s: the file %s was moved from %s to %s: its photo is no pass (%s)",
            project["id"], row["run"], _file(row["name"], row["snapshot"], place), PASS, place, now.why or "as recorded")
    db.execute(f"""update mes.copy_findings set went=?,name=?,other=coalesce(?,other)
                   where {_ROW} and kind='{ELSEWHERE}' and settledAt is null""",
               (place, row["name"], other, *_key(row)))


def _there(project, copy):
    """What became of a planned publication (``copy``: one file of it)? Asked in a thread of its own with a time limit, like
    a move. ``FOUND`` (for a watch's file with the verdict folder it lies in), ``STAGED``, ``MISSING``, or anything else: it
    cannot be told now."""
    snapshot, stage = copy["snapshot"], copy["stage"]
    if blocked := _locate(project, copy):
        return blocked

    def look():
        try:
            with _output(project, copy["open"] or copy["folder"]) as opened:
                output = opened[1]
                if _original(copy, opened, output, _inside(output, copy)) is False:
                    return FAILED, PLACE_CHANGED, None
                if not snapshot:
                    found = _outcome(_root(project, copy), copy, output)
                    if found[0] == FOUND:
                        _flush_folder(output, found[2])
                    return found
                if _entry(output, snapshot):
                    return FOUND, None, None
                if stage and re.fullmatch(r"\.[0-9a-f]{32}", stage) and call_off(output, stage):
                    return STAGED, None, None   # it stays until that is on record (``_unstage``): a later look finds it again
                return MISSING, None, None
        except ApiV2Error as exc:
            return FAILED, exc.code, None
        except (OSError, sqlite3.Error) as exc:
            return FAILED, type(exc).__name__, None

    return _in_time(copy["open"] or copy["folder"], look, MOVE_SECONDS)


def not_published(project, run, folder, snapshot, stage, parent_fd, prepared, listed=()):
    """A per-verdict copy raised before it was visible: the files the server had prepared go (``_clear_stage``), and a
    folder that holds anything else stays and is shown (``STAGE``). ``listed``: (photo, its name). Raises nothing."""
    try:
        if _clear_stage(parent_fd, stage, prepared, seconds=None):
            return
        logging.getLogger(__name__).warning("A folder of a copy that was not published holds files of somebody: %s/%s", folder, stage)
        if project is not None and listed:
            with decision_records.connection(store.v2_dir(project)) as db:
                _stage_left(db, run, listed[0][0], snapshot, stage, listed[0][1], folder)
    except (OSError, sqlite3.Error):
        logging.getLogger(__name__).exception("The prepared files of a copy could not be taken away")


def _stage_left(db, run, pid, snapshot, stage, photo, folder):
    _finding(db, NOTED, dict(run=run, pid=pid, snapshot=snapshot, name=stage, photo=photo, folder=folder),
             went="", reason=STAGE)


def _unstage(project, copy, planned):
    """After publication was cancelled, remove only files of the plan. A timeout keeps the plan for another try."""
    stage = copy["stage"] + _OFF

    def remove():
        with _output(project, copy["open"] or copy["folder"]) as opened:
            output = opened[1]
            if _original(copy, opened, output, _inside(output, copy)) is False:
                return FAILED, PLACE_CHANGED, None
            return STAGED, None if _clear_stage(output, stage, planned, keep_root=True) else STAGE, None

    return _in_time(copy["open"] or copy["folder"], remove, MOVE_SECONDS)


def unfinished(project):
    """Publications that a stop left between their plan and their end: compare the plan with what is there. What is
    there is a copy like any other and goes to the folder of its record, what is not there was never one. A folder that
    cannot be reached is asked again. Returns how many are settled now."""
    if not line_outputs_allowed():
        return 0
    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return 0
    with decision_records.connection(directory) as db:
        if not db.execute("select 1 from mes.copy_files where published=0 limit 1").fetchone():
            return 0
    # Whoever publishes holds the project lock from the plan until the files are visible, so what is open now was left by a
    # stop, or is a pass of a watch that is visible and gets its receipt: ``_there`` has the drive write it first as well.
    with store.project_lock(project), decision_records.connection(directory) as db:
        rows = db.execute("""select run,snapshot,folder,stage,at,case when snapshot='' then pid end,min(name)
                             from mes.copy_files where published=0 group by 1,2,3,4,5,6""").fetchall()
    settled = 0
    for row in rows:
        try:
            settled += _unfinished(project, directory, *row)
        except Exception:
            # One inspection that cannot be read leaves its own copy open (``issues``) and stops no other.
            logging.getLogger(__name__).exception("An interrupted copy of the inspection %s (project %s) is compared later",
                                                  row[0], project["id"])
    return settled


def _unfinished(project, directory, run, snapshot, folder, stage, at, pid, name):
    """One such publication. False: its folder does not answer, and the retry asks again."""
    mine = "run=? and snapshot=? and at=? and published=0 and (? is null or pid=?)"
    values = (run, snapshot, at, pid, pid)
    with decision_records.connection(directory) as db:
        copy = next(iter(_listed(db, mine, values)), None)
    if copy is None:
        return False
    found = _there(project, copy)
    state = found[0]
    if state not in (FOUND, MISSING, STAGED):
        return False
    if not snapshot:
        return _unfinished_file(project, copy, found)
    if state == STAGED:
        with decision_records.connection(directory) as db:
            plan = _listed(db, mine, values)
        root = _root(project, copy)
        found = _unstage(project, copy, [(row["label"], row["name"], root / str(row["pid"])) for row in plan])
        if found[0] != STAGED:
            return False
        # A cancelled publication must not be rediscovered from an earlier release's receipt.
        # Its list, queue and receipt change together, in that order, in one write transaction.
        with _open(project, run, write=True) as (db, inspection):
            if not db.execute(f"delete from mes.copy_files where {mine}", values).rowcount:
                return False
            if found[1] == STAGE:
                _stage_left(db, run, copy["pid"], snapshot, stage + _OFF, copy["photo"], folder)
            db.execute("delete from mes.live_copy_returns where run=? and publication=?", (run, snapshot))
            if inspection is not None:
                receipts(db)
                db.execute("delete from main.export_copies where snapshot=?", (snapshot,))
        if found[1] is None:
            def tidy():
                with _output(project, copy["open"] or copy["folder"]) as opened:
                    if _original(copy, opened, opened[1], _inside(opened[1], copy)) is not False:
                        _remove_empty(stage + _OFF, opened[1])
                return STAGED, None, None

            _in_time(copy["open"] or copy["folder"], tidy, MOVE_SECONDS)
        return True
    with store.project_lock(project), decision_records.connection(directory) as db:
        db.execute("begin immediate")
        if state == MISSING:
            # Neither staged nor there: it may have been published and taken as a whole. Its passes stay on record, and a
            # person is told, as for the copy of a watch (``_settle_plan``). One that waits to be withdrawn is reported by that.
            for row in _listed(db, f"{mine} and label='{PASS}'", values):
                if not db.execute(f"select 1 from mes.live_copy_returns where {_ROW} and state in ('{PENDING}','{FAILED}')",
                                  _key(row)).fetchone():
                    _cannot_tell(project, db, row, copy.get("path"))
            db.execute(f"delete from mes.copy_files where {mine} and label is not '{PASS}'", values)
        db.execute(f"update mes.copy_files set published=1,stage=null where {mine}", values)
    try:
        _receipt_from_list(project, run, snapshot)
    except sqlite3.Error:   # the files follow their records all the same, and the next start writes it (``list_receipts``)
        logging.getLogger(__name__).exception("The inspection could not be told where its copy was put")
    compare(project, "c.run=? and c.snapshot=?", (run, snapshot))
    return True


def _unfinished_file(project, copy, found):
    """The same for the one file of a watch."""
    run, pid = copy["run"], copy["pid"]
    with _open(project, run, write=True, listed=True) as (db, root):
        if not _listed(db, "run=? and pid=? and snapshot='' and published=0 and stage is ?", (run, pid, copy["stage"])):
            return False   # the watch settled it, or made a new plan
        row = db.execute(f"select state from mes.live_copy_returns where {_ROW}", _key(copy)).fetchone()
        reported = bool(row) and row[0] in (MISSING, UNCLEAR)
        if found[0] == MISSING and copy["label"] == PASS:
            now = _standing(project, db, root, _settings(project), run, pid, snapshot="")
            if now.label != PASS and not now.quiet:
                # Whoever rejected the part has to be told that a file may be on its way: the queue reports it.
                if not reported and _queue(db, copy, now, now.why or "decision_changed", "server", compared=True):
                    _wait_for(project)
                return not reported
        _settle_plan(project, db, root, copy, found)
    if found[0] == STAGED:
        _discard(project, copy, copy["stage"])
    if found[0] == FOUND:
        compare(project, "c.run=? and c.snapshot='' and c.pid=?", (run, pid), again=True)
    return not (found[0] == MISSING and reported)


# ---------------------------------------------------------------- what really lies in the folders

NOT_LOOKED_INTO = "The copies in a folder of the project %s could not be compared with their list"
_COPY_NAME = re.compile(r"([0-9a-f]{32})-([1-9][0-9]*)-(.+)", re.DOTALL)


def look(project, state, *, unlisted, again=False):
    """At a start: the folders themselves are asked where the copied files lie. A store that was restored from a backup is
    older than its folders: a file can lie in the pass folder while the list says 재검, or be in no list at all. The list
    is corrected, and the comparison that follows moves what does not belong there. The file of a pass that lies in another
    folder than the list says does not go back by itself: a decision that was lost may have put it there (``ELSEWHERE``).
    Whatever is corrected or moved is in the log, and what a person has to know is a finding.

    ``state``: the settings, or None. ``unlisted``: also the files that are in no list. Not while the settings cannot be
    read yet: then nothing comes on the list (``list_receipts``), because everything on it would leave the pass folder.
    A file that lies in the pass folder as the list says, in an output folder that was never recorded, is kept for
    ``_name_folders``.
    ``again``: only what could not be asked before. What was not looked into as a whole stays in ``_unseen`` and is asked in
    each round: a folder that does not answer or is released, another folder in its place, a pass folder that is not there,
    files in no list while the settings could not be read, an inspection that was busy, a folder that nobody confirmed yet
    (``inspection_folders.MARK``; one that holds a copy on record is confirmed here). As long as a folder is found as it was
    the last time, that costs one look at the folder itself. ``why``: what the status says about it (``open_questions``). A
    start also looks for per-verdict copies that are on no record (``_unlisted_copies``), in every registered output folder.
    Returns whether the list was corrected."""
    if not line_outputs_allowed():
        return False
    directory, key = store.v2_dir(project), str(store.v2_dir(project))
    if not (directory / decision_records.FILE).is_file():
        return False
    before = _unseen.get(key) if again else None
    groups = {group: dict(kept, runs=dict(kept["runs"])) for group, kept in before["groups"].items()} if before else {}
    watches, busy = _watches(project, before["busy"] if before else None)
    for folder, registration, run, recorded in watches:
        groups.setdefault((folder, registration), dict(runs={}, first=None, last=None))["runs"][run] = recorded
    if not again:
        with decision_records.connection(directory) as db:
            for group in [*db.execute("select distinct folder,registration from mes.copy_files").fetchall(), *_outputs(project)]:
                groups.setdefault(tuple(group), dict(runs={}, first=None, last=None))
    left, corrected, unnamed = {}, False, []
    for group, kept in groups.items():
        left[group] = dict(kept, last=None, why=NO_ANSWER)   # until it was looked into as a whole
        try:
            if kept["first"] and (_locate(project, dict(kept["first"])) or (None, None))[1] == RELEASED:
                left[group] = dict(kept, why=None)   # the server may not look into it
                continue
            if kept["first"] and kept["last"] and _as_before(project, kept["first"], kept["last"]):
                left[group] = kept
                continue
            with decision_records.connection(directory) as db:
                rows = _listed(db, "folder=?", group[:1])
                # What a file in the pass folder says otherwise: that it lies elsewhere, or that a person took it out.
                away = set(db.execute(f"""select run,pid,publication from mes.copy_findings where kind='{ELSEWHERE}' and settledAt is null
                                          union select run,pid,publication from mes.live_copy_returns where {_TAKEN_OUT}"""))
            copies = [copy for copy in rows if copy["registration"] == group[1]]
            # A watch without a receipt is asked for under no registration: its files are listed all the same.
            known = {(copy["run"], copy["pid"]): copy for copy in rows if not copy["snapshot"]}
            runs = kept["runs"] if unlisted else {}
            left[group]["used"] = bool(copies or kept["runs"])
            first = dict(copies[0] if copies else dict(run=next(iter(kept["runs"]), ""), snapshot="", folder=group[0], registration=group[1]))
            left[group]["first"] = dict(first)
            blocked = _locate(project, first)
            found = blocked or _in_time(first["open"] or group[0],
                                        partial(_lying_or_named, project, first, copies, runs, away, known), MOVE_SECONDS)
            if found[0] != FOUND:
                left[group]["why"] = None if found[1] == RELEASED else "other" if found[1] == PLACE_CHANGED else NO_ANSWER
                continue
            changes, last = found[1]
            unnamed += first.pop("unnamed", ())
            changes, whole = _strangers(project, directory, first, known, runs if last is None else (), changes)
            corrected = bool(changes) and _correct(project, directory, state, changes) or corrected
            if first["mark"] not in _NOT_OURS:
                _unlisted_copies(project, directory, first)
            left[group]["why"] = first["mark"] if first["mark"] in ("unconfirmed", *_NOT_OURS) else None
            if whole and (unlisted or not kept["runs"]):
                if last is None:
                    del left[group]
                else:
                    left[group]["last"] = last
        except Exception:   # one folder that raises leaves the others to be looked into
            logging.getLogger(__name__).exception(NOT_LOOKED_INTO, project["id"])
    with _guard:
        _unseen.pop(key, None)
        if left or busy:
            _unseen[key] = dict(groups=left, busy=busy)
        waiting = _unnamed.pop(key, []) if again else []
        if waiting or unnamed:
            _unnamed[key] = list({_key(copy): copy for copy in waiting + unnamed}.values())
    return corrected


def _name_folders(project):
    """After the look of a start: an earlier version recorded that a file went into the pass folder, but not which output folder
    that was. Its name alone proves nothing there: a file with other bytes waits in place for a person
    (``PLACE_UNKNOWN``). Where the file still has the bytes of its photo the folder is the one, and is recorded now, for this
    file only. The files of ended passes come first, all of them, because they leave right after it; those of standing passes take
    a turn in each round. One with other bytes, or in a folder that says it is another one, records nothing."""
    directory, key = store.v2_dir(project), str(store.v2_dir(project))
    if not _unnamed.get(key):
        return 0
    with decision_records.connection(directory) as db:
        ended = {_key(row) for row in _due(db, True) if row["target"] in (REVIEW, REJECT)}
        shared = set(db.execute("""select snapshot,name from mes.copy_files where snapshot!='' and published=1
                                   group by 1,2 having count(distinct run)>1"""))
    first, later = [], []
    for copy in _unnamed[key]:
        if (copy["snapshot"], copy["name"]) not in shared:   # (it can be the copy of another record)
            (first if _key(copy) in ended else later).append(copy)
    began, groups, left, named = time.monotonic(), {}, later if first else [], 0
    for copy in first or later:
        groups.setdefault((copy["snapshot"], *_folder_of(copy), None if copy["registration"] else copy["run"]), []).append(copy)
    for waiting in groups.values():
        if _locate(project, one := dict(waiting[0])):
            left += waiting
            continue
        while waiting and (first or time.monotonic() - began < TURN_SECONDS):
            found = _in_time(one["open"], partial(_with_its_bytes, project, one, waiting), MOVE_SECONDS)
            tried, shown = found[1] if found[0] == FOUND else (0, ())
            if not tried:
                break   # it does not answer: asked again in the next round
            named += _in_parts(directory, shown, lambda db, place: db.execute(
                f"""update mes.copy_files set output=?,inside=? where run=? and pid=? and snapshot=? and label='{PASS}'
                    and output is ?""", place).rowcount)
            waiting = waiting[tried:]
        left += waiting
    with _guard:
        _unnamed.pop(key, None)
        if left:
            _unnamed[key] = left
    return named


def _folder_unsaid(copy, opened, output, inside):
    """Is the output folder one that this file may have been put in, while its record does not say which one that was? (A version
    of one day recorded the number of the folder and not that of its drive.) ``inside``: its pass folder.

    A LIMIT: when a whole output folder was copied to another place and the copy is registered under the name, the files of the
    copy hold the photos and are taken for the ones that were put in. The files in the old folder are followed no longer: they
    stay in its pass folder and nobody is told. The manual says that the old folder is to be removed or put away."""
    return not (copy["output"] or "").partition(":")[0] and _original(copy, opened, output, inside) is None


def _with_its_bytes(project, first, copies):
    """``(how many were asked, [(the output folder, the pass folder, *key, the output on record)])`` of those whose file holds the
    photo that was judged."""
    began, shown, tried = time.monotonic(), [], 0
    try:
        with _output(project, first["open"]) as opened:
            output = opened[1]
            if opened.mark in _NOT_OURS or opened.registration not in (None, first["registration"], first["owner"]):
                return FOUND, (len(copies), []), None
            try:
                fd = os.open(first["snapshot"], _DIRECTORY, dir_fd=output) if first["snapshot"] else output
            except FileNotFoundError:
                return FOUND, (len(copies), []), None
            try:
                inside = _inside(output, first, PASS)
                for copy in copies:
                    if time.monotonic() - began > MOVE_SECONDS / 4:
                        break
                    tried += 1
                    try:
                        if (_folder_unsaid(copy, opened, output, inside)
                                and _unfit(project, copy, fd, PASS, _name_there(fd, copy, copy["exact"])) is None):
                            shown.append((identity(output), inside, *_key(copy), copy["output"]))
                    except FileNotFoundError:
                        pass   # it was taken since
            finally:
                if fd != output:
                    os.close(fd)
            return FOUND, (tried, shown), None
    except (ApiV2Error, OSError, sqlite3.Error) as exc:
        return FAILED, type(exc).__name__, None


NO_ANSWER = "no_answer"   # ``why`` of a folder; else what ``OpenedFolder.mark`` says


def _outputs(project):
    """``(name, registration)`` of every registered output folder."""
    from . import inspection_folders

    try:
        with inspection_folders.registry(_owner(project)) as db:
            return [tuple(row) for row in db.execute("select name,id from folders where output is not null order by name")]
    except (ApiV2Error, OSError, sqlite3.Error):
        logging.getLogger(__name__).exception("The registered folders could not be read")
        return []


def closed(project, folder, why):
    """A watch says of its output folder whether its copies can be put there (``why`` None), or why they stay due."""
    key = str(store.v2_dir(project))
    with _guard:
        mine = _closed.setdefault(key, {})
        new = why is not None and mine.get(folder) != why
        mine.pop(folder, None)
        if why is not None:
            mine[folder] = why
        elif not mine:
            del _closed[key]
    if new:
        logging.getLogger(__name__).warning("Project %s: no copy is put into the folder %s now (%s)", project["id"], folder, why)


def confirmed(folders):
    """An administrator has confirmed these output folders. A watch that was stopped before does not say it any more."""
    with _guard:
        for key, mine in list(_closed.items()):
            for folder in folders:
                mine.pop(folder, None)
            if not mine:
                del _closed[key]


def open_questions(project):
    """What could not be read, looked into or compared yet, and is asked again in every round: ``dict(since=, folders=
    [dict(folder=, reason=)], inspections=)``, or None."""
    key = str(store.v2_dir(project))
    with _guard:
        folders = {group[0]: kept["why"] for group, kept in (_unseen.get(key) or {"groups": {}})["groups"].items()
                   if kept.get("why") and kept.get("used")}
        folders.update(_closed.get(key, {}))
        runs = len({*_unread_runs.get(key, ()), *(_unseen.get(key) or {"busy": ()})["busy"]})
        if not folders and not runs:
            _open_since.pop(key, None)
            return None
        since = _open_since.setdefault(key, datetime.now(timezone.utc).isoformat())
    return dict(since=since, folders=[dict(folder=folder, reason=why) for folder, why in sorted(folders.items())], inspections=runs)


_EXPORT = re.compile(r"_복사 \d{4}-\d\d-\d\d_\d{6}(?:-\d+)?$")


def _unlisted_copies(project, directory, first):
    """Pass files of copies that are on no record, as those made after the backup that was restored: which photo they
    belong to, and what became of it, the server cannot say, so it moves none. A person is told of each per-verdict copy
    of this project (its name has that of the project) with a file in its pass folder, and of each inspection that no project
    here knows and that has files in the pass folder of the watches, until these are gone or a person dealt with them."""
    from .display_names import file_part

    name = project.get("name") or json.loads((Path(project["project_dir"]) / "project.json").read_text(encoding="utf-8")).get("name")
    part = file_part(name or "")[:20]
    with decision_records.connection(directory) as db:
        known = {row[0] for row in db.execute("select distinct snapshot from mes.copy_files where snapshot!=''")}

    def look():
        found = []
        try:
            with _output(project, first["open"] or first["folder"]) as opened:
                runs = {match[1] for match in map(_COPY_NAME.fullmatch, _names(opened[1], "").get(PASS, ())) if match}
                found += [f"{PASS}/{run}-…" for run in _unknown_runs(project, runs)]
                for folder in os.listdir(opened[1]):
                    if _EXPORT.search(folder) and part in folder and folder not in known:
                        try:
                            if _names(opened[1], folder).get(PASS):
                                found.append(f"{folder}/{PASS}")
                        except NotADirectoryError:
                            continue   # a file, or a link that leads somewhere else
            return FOUND, found, None
        except (ApiV2Error, OSError, sqlite3.Error) as exc:
            return FAILED, type(exc).__name__, None

    state, found, _ = _in_time(first["open"] or first["folder"], look, MOVE_SECONDS)
    if state != FOUND:
        raise OSError("The copies in an output folder could not be read")
    with decision_records.connection(directory) as db:
        db.execute("begin immediate")
        told = {row[0]: row[1] for row in db.execute(
            f"select name,id from mes.copy_findings where kind='{UNLISTED}' and folder=? and settledAt is null", (first["folder"],))}
        for name in set(told) - set(found):
            db.execute("update mes.copy_findings set settledAt=? where id=?", (datetime.now(timezone.utc).isoformat(), told[name]))
        for name in sorted(set(found) - set(told)):
            _finding(db, UNLISTED, dict(run="", pid=0, snapshot="", name=name, photo=None, folder=first["folder"]), went=PASS, reason="no_record")
            logging.getLogger(__name__).warning("Project %s: the pass files %s in the folder %s are on no record", project["id"], name,
                                                first["folder"])


def _unknown_runs(project, runs):
    """Those of the inspections that no project of this installation has, nor has a file of on its list."""
    for home in sorted(Path(project["project_dir"]).parent.glob("*/v2")) if runs else ():
        runs = {run for run in runs if not (home / "inspections" / run).is_dir()}
        if runs and (home / decision_records.FILE).is_file():
            with closing(sqlite3.connect((home / decision_records.FILE).resolve().as_uri() + "?mode=ro", uri=True, timeout=30)) as db:
                if db.execute("select 1 from sqlite_master where name='copy_files'").fetchone():
                    runs -= {row[0] for row in db.execute("select distinct run from copy_files")}
    return sorted(runs)


def _watches(project, only=None):
    """``[(output folder, its registration, inspection, the output folder itself as it was recorded)]`` of the inspections of
    this project that copy their photos by verdict, and the inspections that could not be asked just now. ``only``: of these."""
    from . import inspection, unstarted

    home, found, busy = inspection.home(project), [], set()
    if only is not None and not only:
        return found, busy
    for root in sorted(home.iterdir()) if home.is_dir() and not home.is_symlink() else ():
        if only is not None and root.name not in only or root.name.startswith(".") or root.is_symlink():
            continue
        if not store.run_file(root):
            if _not_now(project, root):
                busy.add(root.name)
            continue
        try:
            with closing(sqlite3.connect((root / "run.sqlite").resolve().as_uri() + "?mode=ro", uri=True, timeout=30)) as db:
                spec = stored_values.run_spec(db)
                folder = (spec.get("watch") or {}).get("copyTo")
                if not folder or spec.get("mode") == "sorting":
                    continue
                registrations = ({row[0] for row in db.execute("select distinct copiedFolder from snapshots where copiedFolder is not null")}
                                 if "copiedFolder" in _receipt_columns(db) else set())
                recorded = _recorded_output(spec)
        except Exception as exc:   # an inspection that is damaged is named where it is started
            if _not_now(project, root, exc):
                busy.add(root.name)
            continue
        found += [(folder, registration, root.name, recorded) for registration in registrations or {None}]
    return found, busy


def _recorded_output(spec):
    """The output folder itself (``identity``) that a watch recorded for all its copies, some only by its inode, or None."""
    whole, inode = spec.get("watchCopyIdentity"), spec.get("watchCopyInode")
    return "{}:{}".format(*whole) if whole else f":{inode}" if inode is not None else None


def _as_before(project, first, last):
    """Is the output folder of ``first`` still as the last look found it (``_doubts``)? Then there is nothing new in it to
    ask for. A folder that does not answer now is not."""
    row = dict(first)
    if _locate(project, row):
        return False

    def look():
        try:
            with _output(project, row["open"] or row["folder"]) as opened:
                return FOUND, _doubts(opened, (snapshot for snapshot, _ in last[1])), None
        except (ApiV2Error, OSError, sqlite3.Error) as exc:
            return FAILED, type(exc).__name__, None

    return _in_time(row["open"] or row["folder"], look, MOVE_SECONDS)[:2] == (FOUND, last)


def _doubts(opened, snapshots):
    """What a look that could not tell everything has to compare the next time: the output folder itself, the pass
    folder (None: not there) of the copies it could not tell about, and whether the output folder is the registered one."""
    return (identity(opened[1]), tuple((snapshot, _inside(opened[1], dict(snapshot=snapshot), PASS)) for snapshot in sorted(snapshots)),
            opened.mark)


def _lying_or_named(project, *folder):
    """``_lying`` in the thread that waits for the folder: what it raises is told with the name of the project."""
    try:
        return _lying(project, *folder)
    except Exception as exc:
        logging.getLogger(__name__).exception(NOT_LOOKED_INTO, project["id"])
        return FAILED, type(exc).__name__, None


def _lying(project, first, copies, runs, away, known):
    """``(FOUND, (changes, doubts), None)`` for the files of one output folder. ``changes``: ``(row of the list or None, the
    row as it should be, the folder the file lies in)`` where the two differ, or where the file is in the pass folder and in
    no list. ``doubts`` None: every folder was there, and whatever is not found is not there. Else what has to change
    before a further look can tell more (``_doubts``). ``runs``: inspection -> the output folder it recorded. ``away``: the
    files a finding says lie in another folder than the pass folder; they are told also when the list is right. ``known``: as for ``_strangers``."""
    try:
        with _output(project, first["open"] or first["folder"]) as opened:
            output, kept, inside, changes, doubtful = opened[1], {}, {}, [], set()
            own = {None, first["registration"], first["owner"]}
            first["mark"] = opened.mark
            if first["registration"] and opened.registration not in own:
                return FAILED, PLACE_CHANGED, None
            if opened.mark in _NOT_OURS:   # what lies in it says nothing; it is asked again as soon as it is another one
                return FOUND, ([], _doubts(opened, ())), None
            for snapshot in {copy["snapshot"] for copy in copies} | {""}:
                if not snapshot or plain(snapshot):
                    kept[snapshot] = _names(output, snapshot)
                    inside[snapshot] = {place: _inside(output, dict(snapshot=snapshot), place) for place in kept[snapshot]}
            for copy in copies:
                names = kept.get(copy["snapshot"])
                if names is None or not plain(copy["name"]):
                    continue
                if _same_folder(copy["output"], output) == "other":
                    doubtful.add("")   # another drive is there now: what lies in it says nothing about this file
                    continue
                name = _name_there(output, copy, copy["exact"])
                lies = [place for place, held in names.items() if name in held]
                here = lies[0] if lies else None   # the pass folder comes first
                if here is None:
                    # The pass folder can be a drive of its own that is away: not there, or an empty folder in its place.
                    if (_names_whole(output, copy["snapshot"]) if PASS not in names else copy["label"] == PASS
                            and _same_folder(copy["inside"], inside[copy["snapshot"]][PASS]) == "other"):
                        doubtful.add(copy["snapshot"])
                    continue
                if here == copy["label"] and _key(copy) not in away or copy["label"] is None and here != PASS:
                    if here == PASS and copy["published"] and _folder_unsaid(copy, opened, output, inside[copy["snapshot"]][PASS]):
                        first.setdefault("unnamed", []).append(copy)
                    continue
                changes.append((copy, dict(copy, name=name, label=here, output=identity(output),
                                           inside=inside[copy["snapshot"]][here],
                                           ours=_original(copy, opened, output, _inside(output, copy))), here))
            if runs:
                if PASS not in kept[""] or any(_same_folder(recorded, output) == "other" for recorded in runs.values()):
                    doubtful.add("")
                for name in kept[""].get(PASS, ()):
                    match = _COPY_NAME.fullmatch(name)
                    mine = match and known.get((match[1], int(match[2])))
                    if match and match[1] in runs and not (mine and _name_there(output, mine, mine["exact"]) == name):
                        changes.append((None, dict(
                            run=match[1], pid=int(match[2]), snapshot="", folder=first["folder"], name=name, exact=1, photo=match[3],
                            label=PASS, pixels=None, published=1, depends=0, stage=None, entering=0, earlier=0,
                            registration=first["registration"] or first["owner"], output=identity(output), inside=inside[""][PASS]), PASS))
            if opened.mark == "unconfirmed" and _proves(project, opened, copies, kept):
                first["mark"] = opened.mark = "confirmed"
            return FOUND, (changes, _doubts(opened, doubtful) if doubtful or opened.mark == "unconfirmed" else None), None
    except ApiV2Error as exc:
        return FAILED, exc.code, None
    except (OSError, sqlite3.Error) as exc:
        return FAILED, type(exc).__name__, None


def _proves(project, opened, copies, kept):
    """An output folder of an earlier version has no mark. It is the registered one when it holds a copy that is on record,
    with the bytes of its photo: then it gets the mark. An empty folder can be the place of a share that is not mounted."""
    from . import inspection_folders

    for copy in copies:
        name = _name_there(opened[1], copy, copy["exact"]) if plain(copy["name"]) else None
        place = next((place for place, held in kept.get(copy["snapshot"], {}).items() if name in held), None)
        if place is None:
            continue
        fd = os.open(copy["snapshot"], _DIRECTORY, dir_fd=opened[1]) if copy["snapshot"] else opened[1]
        try:
            if _unfit(project, copy, fd, place, name) is None:
                inspection_folders.keep_mark(_owner(project), opened.registration, inspection_folders.write_mark(opened[1]))
                return True
        except (OSError, ApiV2Error):   # it cannot be read or written: a person confirms it
            logging.getLogger(__name__).exception("An output folder of the project %s could not be confirmed", project["id"])
            return False
        finally:
            if copy["snapshot"]:
                os.close(fd)
    return False


def _strangers(project, directory, first, known, runs, changes):
    """The files that lie in the pass folder and are not the copy of the photo whose number they carry: the inspection has
    no such photo, the photo has another copy, or the bytes are not those of the photo. The photos taken after a backup are
    lost with a restore, and their numbers are given again. Such a file never comes on the list, where it would follow a
    photo that is not its own: it leaves the pass folder at once, under a name that says so, and is a finding.

    ``known``: photo -> its copy in the list. ``runs``: the inspections whose files were all seen. Returns the other changes, and whether no such file is left."""
    left, whole, photos = [], True, {}
    for before, copy, here in changes:
        if here != PASS or copy["snapshot"] or before and before["label"] == PASS:
            left.append((before, copy, here))
            continue
        run, pid = copy["run"], copy["pid"]
        if run not in photos:
            try:
                photos[run] = _photos(project, run)
            except sqlite3.Error:
                photos[run] = _CLOSED
        if photos[run] is _CLOSED:
            whole = False   # its inspection does not open: nothing is concluded until the loop has waited for it
            continue
        strange = photos[run] is not None and pid not in photos[run] or before is None and (run, pid) in known
        if not strange:
            strange = _in_time(first["open"] or first["folder"], partial(_foreign, project, first, copy),
                               MOVE_SECONDS)[:2] == (FOUND, True)
        if strange:
            whole = _taken_out(project, directory, first, copy) and whole
        else:
            left.append((before, dict(copy, photo=(photos[run] or {}).get(pid, copy["photo"])), here))
    if runs:
        there = {(copy["run"], copy["name"]) for _, copy, here in changes if here == PASS}
        with decision_records.connection(directory) as db:
            for number, run, name in db.execute(f"""select id,run,name from mes.copy_findings where kind='{FOUND}' and went='{PASS}'
                                                    and settledAt is null and folder=?""", (first["folder"],)).fetchall():
                if run in runs and (run, name) not in there:   # somebody took it out
                    _went(db, number, "", name)
    return left, whole


_CLOSED = object()


def _photos(project, run):
    """Photo -> its name, of an inspection that is there to be asked, else None. It raises while the file does not open."""
    from . import inspection

    root = inspection.home(project) / run
    if root.is_symlink() or _damaged(project, root):
        return None
    with closing(sqlite3.connect((root / "run.sqlite").resolve().as_uri() + "?mode=ro", uri=True, timeout=30)) as db:
        return dict(db.execute("select id,name from photos"))


def _foreign(project, first, copy):
    try:
        with _output(project, first["open"] or first["folder"]) as opened:
            return FOUND, _strange(project, copy, opened[1], PASS, copy["name"]), None
    except (ApiV2Error, OSError, sqlite3.Error) as exc:
        return FAILED, type(exc).__name__, None


def _went(db, number, folder, name):
    db.execute("update mes.copy_findings set went=?,name=?,movedAt=? where id=? and movedAt is null",
               (folder, name, datetime.now(timezone.utc).isoformat(), number))


def _taken_out(project, directory, first, copy):
    """Move one such file into the review folder. The finding is on record first and says that the file is still in the pass
    folder until it is not: a folder that cannot be written leaves it there, and the next look tries again."""
    from . import inspection

    with store.project_lock(project), decision_records.connection(directory) as db:
        db.execute("begin immediate")
        known = db.execute(f"""select id from mes.copy_findings where {_ROW} and kind='{FOUND}' and went='{PASS}' and name=?
                               and settledAt is null and ackAt is null""", (*_key(copy), copy["name"])).fetchone()
        number = known[0] if known else _finding(db, FOUND, copy, went=PASS, reason="other_photo")

    def move():
        try:
            with (_output(project, first["open"] or first["folder"]) as opened,
                  copy_records.moving(project, opened), inspection.child_directory(opened[1], REVIEW) as dest):
                source = os.open(PASS, _DIRECTORY, dir_fd=opened[1])
                try:
                    name = _other_name(dest, copy["name"], PASS)
                    with closing(_Copy(project, copy, opened[0], opened[1], opened[1], "", copy["name"])) as proof:
                        # A name of this watch inside the same marked pass folder is itself a pass signal.
                        # Never transfer this exception to a replacement folder or a per-verdict export.
                        named = (opened.mark == "confirmed" and _original(copy, opened, opened[1], source)
                                 and _named_pass(copy, copy["name"], source))
                        if not (named and proof._stat(PASS) is not None or proof.leaves(PASS)):
                            return FAILED, NO_PROOF, None
                        inode = _rename(copy["name"], source, name, dest, proof.file(PASS))
                    copy_records.renamed(PASS, copy["name"], REVIEW, name, inode)
                    _flush(dest, source)
                    return MOVED, name, REVIEW
                except FileNotFoundError:
                    return MOVED, copy["name"], ""
                finally:
                    os.close(source)
        except (ApiV2Error, OSError, sqlite3.Error) as exc:
            return FAILED, type(exc).__name__, None

    def told(moved):
        state, name, folder = moved
        words = project["id"], copy["run"], copy["name"], PASS
        if state != MOVED:
            logging.getLogger(__name__).warning("Project %s, inspection %s: the file %s in %s is the copy of no photo on "
                                                "record and could not be moved out (%s)", *words, name)
            return False
        with decision_records.connection(directory) as db:
            _went(db, number, folder, name)
        logging.getLogger(__name__).warning("Project %s, inspection %s: the file %s was moved from %s to %s: it is the copy "
                                            "of no photo on record", *words, _file(name, "", folder) if folder else "nowhere, it was gone")
        return True

    return told(_in_time(first["open"] or first["folder"], move, MOVE_SECONDS, late=told))


# A finding about a file that is on the list now and still in the pass folder: its move completes the finding.
# A row of the queue about a file that a person took out of the pass folder, as recorded.
_TAKEN_OUT = f"state='{FAILED}' and detail in ({','.join(repr(detail) for detail in _BY_HAND)}) and ackAt is not null"
_NOT_MOVED = f"kind='{FOUND}' and went is null and movedAt is null and settledAt is null"


def _finding(db, kind, copy, *, went=None, reason=None):
    return db.execute("""insert into mes.copy_findings(run,pid,publication,kind,name,photo,folder,went,reason,foundAt)
                         values(?,?,?,?,?,?,?,?,?,?)""",
                      (*_key(copy), kind, copy["name"], copy["photo"], copy["folder"], went, reason,
                       datetime.now(timezone.utc).isoformat())).lastrowid


def _correct(project, directory, state, changes):
    """Unless the file was moved, planned or listed since the list was read. Returns whether the list was changed."""
    from . import pass_stops

    done, told = 0, []
    with store.project_lock(project), decision_records.connection(directory) as db:
        db.execute("begin immediate")
        stops = pass_stops.Stops(project, state, db) if state is not None else None
        for before, copy, here in changes:
            current = _listed(db, "run=? and pid=? and snapshot=?", _key(copy))
            if current != ([before] if before else []):
                continue
            row = db.execute("select body from mes.decisions where id=?", (f"{copy['run']}-{copy['pid']}",)).fetchone()
            record = record_recovery.readable(row[0]) if row else None
            now = verdict_now(project, db, state, copy["run"], copy["pid"], stops=stops, body=row[0] if row else None,
                              snapshot=copy["snapshot"])
            was = before["label"] if before else None
            # A person said that it was taken out, or not there, and it is there: that row says nothing any more.
            again = here == PASS and db.execute(f"delete from mes.live_copy_returns where {_ROW} and {_TAKEN_OUT}", _key(copy)).rowcount
            # The list knew nothing of a file in the pass folder, nor of a rename into it that a stop cut off.
            if ((again or here == PASS != was) and now.label != PASS and (again or not before or was and not before["entering"])
                    and not db.execute(f"select 1 from mes.copy_findings where {_ROW} and {_NOT_MOVED}", _key(copy)).fetchone()):
                _finding(db, FOUND, copy, reason=now.why)
            if db.execute(f"select 1 from mes.live_copy_returns where {_ROW} and state in ('{PENDING}','{FAILED}')", _key(copy)).fetchone():
                continue   # the move that waits asks by itself where the file lies
            passes = bool(record) and record.get("verdict") == PASS
            if here == PASS:
                _settled(db, copy, ELSEWHERE)
            if was == here or was == PASS and not passes:
                done += bool(again)
                continue   # nothing to correct, or no pass any more: the comparison has it moved
            elsewhere = passes and was is not None and here != PASS
            if elsewhere:
                told += _lies_elsewhere(db, copy, was, here, now)
                if not copy["ours"]:
                    continue   # a person sees it; the list goes on saying where the file is due
            _put(db, copy, here, Now(REVIEW, None, depends=not record or record.get("verdict") == PASS,
                                     pixels=(record or {}).get("pixels")))
            # A row that says that the file was taken, or moved, is not true any more; a report that a person has to see stays.
            db.execute(f"delete from mes.live_copy_returns where {_ROW} and state in ('{MOVED}','{GONE}')", _key(copy))
            if not elsewhere:
                told.append((copy, was or ("the list, without a folder" if before else "no list"), here,
                             now.why or f"its record says {now.label}"))
            done += 1
    _say_where(project, told)
    return bool(done)


def _say_where(project, told):
    for copy, was, here, why in told:
        logging.getLogger(__name__).warning("Project %s, inspection %s: the file %s was on record in %s and lies in %s (%s)",
                                            project["id"], copy["run"], _file(copy["name"], copy["snapshot"], here), was, here, why)


def _lies_elsewhere(db, copy, was, here, now):
    """A pass whose file lies in the folder ``here``: shown until it is acknowledged, or the file is where it belongs."""
    db.execute(f"delete from mes.live_copy_returns where {_ROW} and state in ('{MOVED}','{GONE}')", _key(copy))
    known = db.execute(f"select id,went from mes.copy_findings where {_ROW} and kind='{ELSEWHERE}' and settledAt is null",
                       _key(copy)).fetchone()
    if known and known[1] == here:
        return []
    if known:   # it was moved again: that is new to whoever acknowledged the finding
        db.execute("update mes.copy_findings set went=?,name=?,foundAt=?,ackBy=null,ackAt=null,ackNote=null where id=?",
                   (here, copy["name"], datetime.now(timezone.utc).isoformat(), known[0]))
    else:
        _finding(db, ELSEWHERE, copy, went=here, reason=now.why)
    return [(copy, was, here, "the photo is a pass; the file is not moved back by itself")]


def starting(project):
    """The whole list is still to be compared, as after a start: in the next round of the follow-up loop."""
    with _guard:
        _starting.add(str(store.v2_dir(project)))
        _retry_at.pop(str(store.v2_dir(project)), None)


def begun(project, *, again=False):
    """The last step of a start is made: what had to wait for it goes into the pass folder now. ``again``: the start had
    raised before, and every file was taken out of it; the whole list is compared."""
    key = str(store.v2_dir(project))
    with _guard:
        waited = key in _withheld
        _withheld.discard(key)
    if again or waited:
        settle(project, retry=True, wait=START_SECONDS, start=again)


def _compare_due(project):
    """The whole list once after a start; otherwise the files whose record says pass, whoever gave it, and never for more
    than a twentieth of the time. The comparison of the start also gives the files of an earlier version, which left out
    a person's pass, their ``depends``; it is still to be made until it ran once with the settings read. A start that
    cannot read them takes every pass out of the pass folder first.

    A list that a later look corrected (``look``) is compared as a whole as well, and is due until that was answered: its
    rows say that their record is no pass, and nothing else would come back to them.

    When something that many passes rest on together is not what it was at the last comparison (``_rests_on``), the files of
    the passes are compared at once, whatever that costs: a pass that ended stays readable in the pass folder until then."""
    from . import pass_stops, unstarted

    from . import evaluation_orientation
    key, state = str(store.v2_dir(project)), _settings(project)
    if evaluation_orientation.checking(project):
        # Nothing of what a start leaves to be done is done now: that stays due until the check has ended. The files of the
        # passes are compared all the same, but for those of which the check is the only open question (``_now``).
        with _guard:
            first = key not in _beside
            _beside.add(key)
        if first:
            _compare_at.pop(key, None)
        return _compare_passes(project, key, state, checking=True)
    with _guard:
        if key in _beside:   # what waited for the check is asked now
            _beside.discard(key)
            _compare_at.pop(key, None)
    with _guard:
        starting = key in _starting
        _starting.discard(key)
    if starting:
        done, listed, all_files = None, (), state is not None
        try:
            if state is None:
                pass_stops.settings_round(project, start=True)
                if all_files := unstarted.unlisted(project):
                    listed = list_receipts(project, {})
            else:   # not before: while a first start converts the settings they cannot be read, and no file may move for that
                listed = list_receipts(project, state)
            look(project, state, unlisted=all_files)
            done = _compare(project, state, "1", again=state is not None, listed=listed)
        finally:
            if done is None or state is None:
                with _guard:
                    _starting.add(key)
        return done or 0
    due = key in _corrected
    if key in _unread_runs and state is not None and list_receipts(project, state, only=_unread_runs[key]):
        with _guard:
            _corrected.add(key)
        due = True
    if key in _unseen:
        with _guard:
            _corrected.add(key)   # also when the look raises: what it corrected until then is still to be compared
        due = look(project, state, unlisted=state is not None, again=True) or due
    if due:
        done = _compare(project, state, "1", again=state is not None)
        if done is not None:
            with _guard:
                _corrected.discard(key)
        return done or 0
    with _guard:
        _corrected.discard(key)
    return _compare_passes(project, key, state)


def _compare_passes(project, key, state, *, checking=False):
    """The files whose record says pass, when it is their turn or something that they rest on together changed."""
    from . import evaluation_orientation, pass_stops

    began = time.monotonic()
    with evaluation_orientation.but_for_the_check() if checking else nullcontext():
        rested = _rests_on(project, state)
    again, last = _compare_at.get(key, (0, None))
    if began < again and rested in (None, last):
        return 0
    queued = _compare(project, state, _PASSES)
    if queued is None and not pass_stops.settings_read(project):
        rested = None   # nothing was compared with it
    # The passes that ended together are no passes now, and what ended them is asked of those that stand.
    rested = rested and (*rested[:-1], _kinds.get(key, _NO_KINDS)[2])
    _compare_at[key] = time.monotonic() + 20 * (time.monotonic() - began), rested
    return queued or 0


def _rests_on(project, state):
    """What the passes of the project rest on together, as one value to compare with an earlier one: its settings, the files of
    the operating model as they are now, and what the exits answer at this moment for every pass of a model or of the project
    (``_ended_together``; nothing, while they stand). None: it cannot be said, and the passes are compared in their turn.

    A pass that ends leaves with the round that sees it. One that stands again (a sample was completed, a miss corrected) comes
    back with the next comparison, which may wait for its turn."""
    from . import model_binding, notice_follow, pass_stops

    if state is None:
        return None
    directory, active = store.v2_dir(project), state.get("activeModelId")
    try:
        with decision_records.connection(directory) as db:
            return (notice_follow.settings_mark(directory, db),
                    active and model_binding.fingerprint(pass_stops.with_models(project), active), _ended_together(project, state, db))
    except (OSError, ValueError, TypeError, sqlite3.Error, ApiV2Error):
        return None


def _ended_together(project, state, db):
    """Why the passes of a kind that stood are none now (``pass_stops.ended_together``). The kinds are those of the last
    comparison and of what came on the list since: only these rows are read. What such a new pass says is an answer too, unless
    its file lies in another folder than the pass folder: while a hold lasts every new photo is one, and none has to leave.
    The photos that entered the pass folder are asked for again until they are known to stand: also after a question, or the
    comparison that follows it, that raised."""
    from . import evaluation_orientation, pass_stops

    key = str(store.v2_dir(project))
    after, standing, left = _kinds.get(key, _NO_KINDS)
    with _guard:
        entered = again = _entered.pop(key, set())
    try:
        stops, ended = pass_stops.Stops(project, state, db, kept=_evidence.setdefault((key, evaluation_orientation.supposing()), {})), set()
        listed = f"""select c.rowid,c.run,c.pid,coalesce(d.body,''),c.label is null or c.label='{PASS}' or c.entering
                    from mes.copy_files c
                    left join mes.decisions d on d.id=c.run||'-'||c.pid where c.depends=1 and """
        rows = db.execute(listed + "c.rowid>? order by c.rowid", (after,)).fetchall()
        new = rows[-1][0] if rows else after
        for photo in entered:
            rows += db.execute(listed + "c.run=? and c.pid=?", photo).fetchall()
        for _, run, pid, body, inside in rows:
            now = verdict_now(project, db, state, run, pid, stops=stops, body=body)
            if inside and now.label != PASS and pass_stops.REASONS.get(now.why, pass_stops.EVERY) == pass_stops.EVERY:
                ended.add(("new", now.why))
        ended.update(pass_stops.ended_together(stops, standing))
        if not ended:
            _kinds[key], again = (new, {**stops.standing, **standing}, left), ()
        return tuple(sorted(ended))
    finally:
        if again:
            with _guard:   # beside those that entered meanwhile
                _entered.setdefault(key, set()).update(again)


def _carry_out(project, retry):
    """One pass over the project's queue, in the mover's thread and with no lock held during a move, but for the one
    rename into the pass folder. The files that have to leave the pass folder leave it first (``_leave``), all of them.
    What is left (``_left_to_do``) is carried out in turns: the files that leave by a move of their own, and then what became of
    each that is out, with every other move (``_passes_of``, ``_record_on``)."""
    from . import second_check_raise, unstarted

    directory = store.v2_dir(project)
    key = str(directory)
    with _guard:
        previous = _urgent.get(key)

    def leave():
        with unstarted.logged(directory, "The files of ended passes could not leave the pass folder first"):
            _leave(project, retry)   # what waits already, before anything is compared

    leave()
    with unstarted.logged(directory, "A withdrawal still needs its receipt checked"):
        _check_early_moves(project, directory)
    if retry:
        _asking.store = str(directory)
        try:
            # A stored change of the second check that could not reach every inspection is the last: it asks each by itself.
            for step in (unfinished, _compare_due, _name_folders, second_check_raise.resume):
                # (The moves that wait are tried again all the same.)
                with unstarted.logged(directory, f"The copied files could not be compared with their records ({step.__name__})"):
                    step(project)
                leave()
            open_questions(project)   # since when
        finally:
            _asking.store = None
    with decision_records.connection(directory) as db:
        rows = _due(db, retry)
    if any(row["target"] in (REVIEW, REJECT) and (row["label"] in (None, PASS) or row["entering"]) for row in rows):
        _urgent_for(project)
    elif previous is not None:
        with _guard:
            if _urgent.get(key) is previous:
                del _urgent[key]
    out, alone, together = deque(), deque(), {}
    for row in rows:
        if row["leaves"]:
            together.setdefault((row["run"], row["snapshot"], *_folder_of(row)), []).append(_key(row))
        else:
            risky = row["label"] in (None, PASS) or row["entering"]
            (out if risky and row["target"] != PASS else alone).append([_key(row)])
    alone.extend(keys[first:first + RECORDED_AT_ONCE] for keys in together.values() for first in range(0, len(keys), RECORDED_AT_ONCE))
    _left_to_do[str(directory)] = out, alone
    return len(rows)


def _turn(project, retry, work, over=lambda: False):
    """Carry out what is next in ``work``, for one turn: until ``TURN_SECONDS`` are over, or ``over`` says that others go first.
    What waits for its turn can have changed, so each is read again."""
    directory, began = store.v2_dir(project), time.monotonic()
    while work:
        with decision_records.connection(directory) as db:
            rows = [row for key in work.popleft() for row in _due(db, retry, key)]
        together = [row for row in rows if row["leaves"]]
        for row in rows:
            if not row["leaves"]:
                _settle_alone(project, row)
        for key in _record_left(project, together) if together else ():
            with decision_records.connection(directory) as db:
                row = next(iter(_due(db, retry, key)), None)
            if row:
                _settle_alone(project, row)
        if time.monotonic() - began > TURN_SECONDS or over():
            break


_MAY_HAVE_PASSED = f"(c.label is null or c.label='{PASS}' or c.entering=1)"


def _due(db, retry, key=None):
    """The rows of the queue that a pass carries out, each with what the list says of its file. ``key``: only this one."""
    states = (PENDING, FAILED) if retry else (PENDING,)
    # Failure on a different drive, or a failed entry into PASS, can wait for the full comparison.
    urgent = f"q.state='{FAILED}' and q.target!='{PASS}' and {_MAY_HAVE_PASSED}"
    listed = [column for column in _FILE if column not in ("run", "pid", "snapshot", "folder", "name", "photo")]
    names = ("run", "pid", "name", "photo", "folder", "state", "reason", "snapshot", "actor", "upgrade", "detail", "target",
             "leaves", "leftAt", "leftFile", *listed)
    return [dict(zip(names, row)) for row in db.execute(f"""
                select q.run,q.pid,q.name,q.photo,q.folder,q.state,q.reason,q.publication,q.actor,q.upgrade,q.detail,q.target,
                       q.leaves,q.leftAt,q.leftFile,{','.join('c.' + column for column in listed)}
                from mes.live_copy_returns q left join mes.copy_files c
                  on c.run=q.run and c.pid=q.pid and c.snapshot=q.publication
                where ((q.state in ({','.join('?' * len(states))}) or ({urgent}))
                         and not (q.state='{FAILED}' and q.detail is '{PLACE_UNKNOWN}' and q.ackAt is not null)
                       or q.state='{MISSING}' and (q.recheck=1 or ? and q.detail='{NO_PASS_FOLDER}')
                       or q.state='{GONE}' and q.detail='{REPLACED}' and q.recheck=1)
                      {'and q.run=? and q.pid=? and q.publication=?' if key else ''} order by q.at""",
                (*states, int(retry), *(key or ())))]


def _settle_alone(project, row):
    from . import unstarted

    # One inspection that cannot be read keeps its file on record and stops no other.
    with unstarted.logged(store.v2_dir(project), f"A copied file was left in its queue ({row['run']}-{row['pid']})"):
        if row["published"] is None:   # queued by an earlier version, which kept no list
            row.update(_from_receipt(project, row))
        for _ in range(ROUNDS):
            if not _settle_file(project, row):
                break


def _from_receipt(project, row):
    """What the list would say about this file, from the receipt of its inspection. Without one: it can be anywhere."""
    from . import inspection

    exact = bool(row["snapshot"])
    copy = dict(label=PASS if exact else None, exact=exact, pixels=None, published=1, depends=0, stage=None, entering=0,
                earlier=int(not exact), **dict.fromkeys(_IDENTITY))
    root = inspection.home(project) / row["run"]
    if not root.is_symlink() and not _damaged(project, root):
        with _open(project, row["run"]) as (db, root):
            found = next((one for one in _copies(db, root, row["pid"]) if one["snapshot"] == row["snapshot"]), None)
        if found:
            copy.update((key, found[key]) for key in copy if found["label"] or not exact or key not in ("label", "earlier"))
            if found["name"] != row["name"]:
                copy["exact"] = exact   # the queue says another name than the receipt: the rule finds the file
    return copy


def _nothing_runs():
    return dict(running=None, again=False, retry=False, mode=False, whole=False, held=False, count=0, out=deque(), rest=deque())


def _passes_of(project, retry, mine, first=True):
    """One project's queue at a time: a second pass over the same row would find the file already moved.

    NO PROJECT WAITS FOR ANOTHER. Here its files leave the pass folder. What became of them takes many times as long, and is
    recorded here only when it is little. Else it is ``held`` until the follow-up loop has come round to every other project
    (``retry_waiting``), and goes on in turns in threads of its own (``_record_on``), so that these are free for whatever else
    has to leave. When somebody waits for the whole (``whole``) nothing is held."""
    key = str(store.v2_dir(project))
    try:
        while True:
            if first:
                count = _carry_out(project, retry)
                with _guard:
                    mine["count"] += count
                    mine["mode"], (mine["out"], mine["rest"]) = retry, _left_to_do.pop(key, None) or (deque(), deque())
            _turn(project, retry, mine["out"])
            if mine["out"]:
                _mover.submit(_passes_of, project, retry, mine, False)
                return
            if sum(map(len, mine["rest"])) <= RECORDED_AT_ONCE:
                _turn(project, retry, mine["rest"])
            with _turns:
                _leaving.discard(key)
                _turns.notify_all()
                if mine["again"]:
                    retry, mine["again"], mine["retry"], first = retry or mine["retry"], False, False, True
                    _leaving.add(key)
                    continue
                if mine["rest"] and not mine["whole"]:
                    mine["held"] = True
                    return
            if mine["rest"]:
                _settlement.submit(_record_on, project, retry, mine)
                return
            if _over(key, mine):
                return
            retry, first = mine["mode"], True
    except BaseException as exc:
        _over(key, mine, exc)


def _record_on(project, retry, mine):
    """One turn of what is left, when no other project's files are leaving."""
    key = str(store.v2_dir(project))

    def others_first():
        return mine["again"] or not _leaving <= {key}

    try:
        with _turns:
            _turns.wait_for(lambda: mine["again"] or not others_first(), TURN_SECONDS)
            again = mine["again"]
        if not again:
            _turn(project, retry, mine["rest"], others_first)
        with _guard:
            if again := mine["again"]:
                retry, mine["again"], mine["retry"] = retry or mine["retry"], False, False
                _leaving.add(key)
        if again:
            _mover.submit(_passes_of, project, retry, mine)
        elif mine["rest"]:
            _settlement.submit(_record_on, project, retry, mine)
        elif not _over(key, mine):
            _mover.submit(_passes_of, project, mine["mode"], mine)
    except BaseException as exc:
        _over(key, mine, exc)


def _over(key, mine, exc=None):
    """The whole pass is made, or it broke off. False: somebody queued something since, and it goes round once more. It is
    decided under the guard: a later caller starts a pass of its own."""
    with _turns:
        if exc is None and mine["again"]:
            mine.update(again=False, retry=False, mode=mine["mode"] or mine["retry"])
            _leaving.add(key)
            return False
        job, count = mine["running"], mine["count"]
        mine.update(_nothing_runs())
        _leaving.discard(key)
        if exc is None:
            job.set_result(count)
        else:
            job.set_exception(exc)
        _turns.notify_all()
    return True


def _go_on(project, mine, *, whole=False):
    """What was held goes on. The caller has the guard."""
    mine["whole"] = mine["whole"] or whole
    if mine["held"]:
        mine["held"] = False
        _settlement.submit(_record_on, project, mine["mode"], mine)


def settle(project, *, retry=False, wait=REQUEST_SECONDS, start=False, join=False):
    """Have the queued moves carried out and wait a moment for them. ``retry`` also tries again what
    could not be reached before; ``wait`` None waits for the whole pass (every move in it is bounded). ``start``: the
    whole list is compared with its records as well. A caller that holds the project lock does not wait: the mover
    needs it to record a move, and carries it out as soon as the lock is free. ``join``: such a caller, after it
    released the lock, waits for what is under way; without a limit of time also for a rename that is late.

    Returns how many copies the pass looked at, or 0 when it is still going on. The caller's thread never
    touches the folder, so a folder that does not answer costs a request at most ``wait``, and less when the files are out and
    the rest waits for its turn (``_passes_of``)."""
    if not line_outputs_allowed():
        return 0
    key = str(store.v2_dir(project))
    if getattr(store.project_lock(project), "_is_owned", bool)():
        wait = 0
    ledger = (store.v2_dir(project) / decision_records.FILE).is_file()
    _by_receipts.pop(key, None)   # the ledger is there again: the list says where the files are
    if retry and not ledger:
        from . import second_check_raise
        second_check_raise.resume(project)   # else the pass below does (``_carry_out``)
    if start and (store.v2_dir(project) / decision_records.FILE).is_file():
        # (A ledger made after this start lists nothing yet that could differ from its records.)
        with _guard:
            _starting.add(key)
    if join and wait is None:
        for thread in list(_late):
            thread.join(MOVE_SECONDS)
    with _guard:
        waiting = key in _waiting
        _waiting.discard(key)
        under_way = _passes.get(key) or _nothing_runs()
        running = under_way["running"] if join and not waiting else None
        if running is not None and wait is None:
            _go_on(dict(project), under_way, whole=True)
    if running is not None:
        try:
            return _answer(running, under_way, wait)
        except Exception:
            return 0   # still going on, or left in its queue for the retry
    if not waiting and not retry or getattr(_asking, "store", None) == key:
        return 0   # (what a pass queues while it asks what is due is carried out by it: ``_carry_out``)
    if not (store.v2_dir(project) / decision_records.FILE).is_file():
        return 0
    with _guard:
        mine = _passes.setdefault(key, _nothing_runs())
        if mine["running"] is not None:
            # A pass is under way and may already have read the queue: it goes round once more, and first when it only waits.
            mine["again"], mine["retry"] = True, mine["retry"] or retry
            _go_on(dict(project), mine, whole=wait is None)
            job = mine["running"]
        else:
            job = mine["running"] = Future()
            mine["whole"] = wait is None
            _leaving.add(key)
            _mover.submit(_passes_of, dict(project), retry, mine)
    try:
        return _answer(job, mine, wait)
    except Exception as exc:
        # The queue is on record. The follow-up loop and the next start carry it out.
        from . import unstarted

        unstarted.say(store.v2_dir(project), "Withdrawn passes are left in their queue for the retry", exc)
        return 0


def _answer(job, mine, wait):
    """What the pass says when it is over; 0 when it goes on after ``wait``, or waits for the turn of the others."""
    if wait is not None:
        with _turns:
            _turns.wait_for(lambda: job.done() or mine["running"] is job and mine["held"], wait)
        if not job.done():
            return 0
    return job.result()


def _file(name, snapshot, folder=None):
    """The copy as a person has to look for it: its name in the pass folder, or its place below the output folder when
    a per-verdict copy has a pass folder of its own. ``folder``: its place in this verdict folder, for both."""
    return f"{snapshot}/{folder or PASS}/{name}" if snapshot else f"{folder}/{name}" if folder else name


def _notify(db, project, row, at, detail=None):
    file = _file(row["name"], row["snapshot"])
    inside = "그 폴더에서" if row["snapshot"] else "그 폴더의 합격 폴더에서"
    body = dict(type=ALERT, time=at, project=project["id"], runId=row["run"], photoId=row["pid"],
                name=row["photo"], folder=row["folder"], reason=row["reason"],
                message=(f"합격 판정을 거둔 사진 {row['photo']}의 사본이 합격 폴더에 없습니다. "
                         "이미 다음 공정으로 넘어갔을 수 있으니 해당 부품을 확인하십시오."))
    if detail == PLACE_CHANGED:
        body.update(folderChanged=True, file=file, message=(
            f"합격 판정을 거둔 사진 {row['photo']}의 사본을 확인하지 못했습니다. 판정별 복사 폴더 '{row['folder']}'에 "
            "사본을 넣었던 폴더가 아닌 폴더가 연결되어 있습니다. 원래 폴더를 다시 연결하고 해당 부품을 찾아 확인하십시오. "
            "사본이 원래 합격 폴더에 남아 있거나 이미 다음 공정으로 넘어갔을 수 있습니다."))
    if detail == PLACE_UNKNOWN:
        body.update(folderChanged=True, folderUnconfirmed=True, file=file, message=(
            f"합격 판정을 거둔 사진 {row['photo']}의 사본을 확인하지 못했습니다. 이전 버전의 기록만으로는 판정별 복사 폴더 "
            f"'{row['folder']}'에 연결된 폴더가 사본을 넣었던 폴더인지 알 수 없습니다. 원래 폴더의 "
            f"{'' if row['snapshot'] else '합격 폴더에 '}{file} 파일이 있으면 직접 꺼내고 해당 부품을 확인하십시오."))
    if detail == RELEASED:
        # The same alert, for a copy that only a person can take out. The server path is not sent outside.
        body.update(folderReleased=True, file=file, message=(
            f"합격 판정을 거둔 사진 {row['photo']}의 사본을 서버가 옮길 수 없습니다. 판정별 복사 폴더 '{row['folder']}'의 "
            f"등록이 해제되었습니다. {inside} {file} 파일을 직접 꺼내고 해당 부품을 확인하십시오."))
    text = json.dumps(body, ensure_ascii=False)
    db.execute("insert into mes.outbox(body) select ? where exists(select 1 from mes.hook)", (text,))
    from . import alert_mail
    alert_mail.schema(db)
    alert_mail.enqueue(db, body)


def _left_open(directory, names):
    """One project's copies sorted into a folder of these names that may still be in its pass folder and must leave it."""
    with decision_records.connection(directory) as db:
        marks = ",".join("?" * len(names))
        rows = [dict(zip(("run", "photoId", "file", "name", "folder", "at", "snapshot", "registration"), row))
                for row in db.execute(
            f"""select q.run,q.pid,q.name,q.photo,q.folder,q.at,q.publication,c.registration from mes.live_copy_returns q
                left join mes.copy_files c on c.run=q.run and c.pid=q.pid and c.snapshot=q.publication
                where q.folder in ({marks}) and {_MAY_HAVE_PASSED}
                and (q.state=? or (q.state=? and (q.detail is null or q.detail not in (?,?) or q.ackAt is null))
                     or (q.state=? and q.detail=? and q.ackAt is null)) order by q.at, q.run, q.pid, q.publication""",
            (*names, PENDING, FAILED, *_BY_HAND, MISSING, NO_PASS_FOLDER))]
    return [dict(row, file=_file(row["file"], row["snapshot"])) for row in rows]


def left_in(projects, names):
    """Withdrawn passes of every project whose copy may still be in the pass folder of a folder with these names,
    with what identifies that folder (``whereabouts``: the name, the time the watch started, the registration) and
    the project. A project whose record cannot be read counts as a refusal, not as empty."""
    from . import inspection

    found, started = [], {}
    for directory in sorted(Path(projects).glob("*/v2")):
        home = directory.parent
        if directory.is_symlink() or home.is_symlink() or not (directory / decision_records.FILE).is_file():
            continue
        try:
            manifest = json.loads((home / "project.json").read_text(encoding="utf-8"))
            owner = dict(id=manifest["id"], task=manifest["task"], project_dir=str(home))
            for row in _left_open(directory, names):
                snapshot = row.pop("snapshot")
                key = home, row["run"], snapshot
                if key not in started:
                    started[key] = _started(inspection.home(owner) / row["run"], snapshot)
                registration = row.pop("registration")
                found.append((dict(project=manifest["name"], projectId=owner["id"], **row),
                              (row["folder"], started[key], registration), owner))
        except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as exc:
            raise ApiV2Error(503, "withdrawn_copies_unreadable",
                             f"합격 폴더에 남은 사본의 기록을 읽지 못해 등록을 해제하지 않았습니다. 프로젝트 폴더: {home.name}. "
                             "저장 공간과 프로젝트 상태를 확인한 뒤 다시 시도하십시오.") from exc
    return found


def listed(rows):
    """Identifies exactly the copies an administrator was shown."""
    return sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()


_SHOWN_AS = f"""case when q.ackAt is not null and (q.state in ('{MISSING}','{UNCLEAR}')
                              or (q.state='{FAILED}' and q.detail in ('{RELEASED}','{PLACE_UNKNOWN}'))) then 'acknowledged'
                    when q.state='{FAILED}' and q.detail='{RELEASED}' then 'released'
                    when q.state='{FAILED}' and q.detail='{PLACE_UNKNOWN}' then 'unconfirmed'
                    when q.state='{PENDING}' and q.leftAt is not null and q.leaves like q.target||'/%' then 'recording'
                    when q.state in ('{FAILED}','{PENDING}') then 'waiting' else q.state end"""
# ('recording': the file is out of the pass folder and where it belongs; what became of it is written down in its turn.)
# A move into PASS can reach the disk before its receipt. Until a confirmed exit,
# entering stays evidence of a possible pass file even when the next try loses the drive.
_STILL_IN_PASS = f"""{_SHOWN_AS}='waiting' and q.target!='{PASS}' and q.leftAt is null
    and (q.detail='{NOT_FLUSHED}{PASS}' or ({_MAY_HAVE_PASSED}
         and (q.detail is null or q.detail not like '{NOT_FLUSHED}%')))"""
_FOR_A_PERSON = (MISSING, "released", "unconfirmed", UNCLEAR, FOUND, ELSEWHERE, FOREIGN, REPLACED, UNLISTED, NOTED)
# The findings of a look that are shown. One whose file is on the list and was not moved yet is shown as what waits.
_OPEN_FINDINGS = "f.settledAt is null and f.ackAt is null and f.went is not null"


# A higher priority takes precedence across publications, photos and pages.
# A replaced file has just one finding. Warn on it only if the original was missing too
# (gone/replaced), not when the original was found beside the replacement.
_WARNINGS = (None, WITHDRAW_WARNING, MISSING_WARNING, REMOVE_WARNING)
_COPY_ROWS = f"""
    select *, case when in_pass_folder then case when shown='waiting' then 1 else 3 end
                   when leftAt is null and shown in ('{MISSING}','{REPLACED}') and target is not '{PASS}' and may_have_passed
                       then case when pass_folder_missing then 3 else 2 end end as warning
    from (
      select *, (shown='{MISSING}' and detail is '{NO_PASS_FOLDER}') as pass_folder_missing,
                (waiting_in_pass or (shown='{FOUND}' and label='{PASS}')
                  or (leftAt is null and target is not '{PASS}' and shown in ('released','unconfirmed'))) as in_pass_folder
      from (
        select q.run,q.pid,q.photo,q.folder,{_SHOWN_AS} shown,q.at,q.name,q.place,q.detail,q.publication,
               q.snapshot,c.label,q.target,null finding,null other,case when q.leftAt is not null then q.leaves end as out,
               {_STILL_IN_PASS} as waiting_in_pass, {_MAY_HAVE_PASSED} as may_have_passed, q.leftAt
        from mes.live_copy_returns q
        left join mes.copy_files c on c.run=q.run and c.pid=q.pid and c.snapshot=q.publication
        union all
        select f.run,f.pid,f.photo,f.folder,f.kind,coalesce(f.movedAt,f.foundAt),f.name,null,f.reason,f.publication,
               f.publication,f.went,case when f.kind='{ELSEWHERE}' then '{PASS}' end,f.id,f.other,null,0,
               case when f.kind='{REPLACED}' then exists(
                   select 1 from mes.live_copy_returns lost
                   where lost.run=f.run and lost.pid=f.pid and lost.publication=f.publication
                     and lost.state='{GONE}' and lost.detail='{REPLACED}' and lost.target is not '{PASS}') end,null
        from mes.copy_findings f where {_OPEN_FINDINGS}
      )
    )"""


def copy_warning(db, run, pid=None, *, also=None):
    """A write may also have withdrawn a copy of the same picture in another inspection."""
    where, values = ("run=?", (run,)) if pid is None else ("run=? and pid=?", (run, pid))
    priority, = db.execute(f"select max(warning) from ({_COPY_ROWS}) where {where}", values).fetchone()
    return _WARNINGS[max(priority or 0, _WARNINGS.index(also))]


def inspection_warnings(project, items):
    """One ledger read for the displayed runs, even those whose stored summary predates a withdrawal."""
    directory = store.v2_dir(project)
    if not items or not (directory / decision_records.FILE).is_file():
        return
    runs = json.dumps([item["id"] for item in items])
    with decision_records.connection(directory) as db:
        priorities = dict(db.execute(f"""select run,max(warning) from ({_COPY_ROWS})
                                         where run in (select value from json_each(?)) group by run""", (runs,)))
    for item in items:
        if priority := priorities.get(item["id"]):
            item["passCopyWarning"] = _WARNINGS[priority]
        else:
            item.pop("passCopyWarning", None)


def withdrawal_warnings(db, run, *, summary=None, items=None):
    """The most urgent open copy warning for the inspection or for each displayed photo."""
    if summary is not None:
        if warning := copy_warning(db, run):
            summary["passCopyWarning"] = warning
        if decision_records.correction_warnings(db, run=run):
            summary["correctionWarning"] = decision_records.CORRECTION_WARNING
    elif items:
        by_id = {item["id"]: item for item in items}
        ids = json.dumps(list(by_id))
        for pid, warning in db.execute(f"""select pid,max(warning) from ({_COPY_ROWS})
                                         where run=? and pid in (select value from json_each(?)) group by pid""", (run, ids)):
            if warning:
                by_id[pid]["passCopyWarning"] = _WARNINGS[warning]
        for pid in decision_records.correction_warnings(db, run=run, photos=by_id):
            by_id[pid]["correctionWarning"] = decision_records.CORRECTION_WARNING


_CAUSES = (NAME_TAKEN, OTHER_FILE, NOT_COMPARABLE)


def _reason(detail):
    """The reason for the operator. Never return an exception name or an arbitrary stored string."""
    if detail in (NO_PROOF, TAKEN, NAMESAKE, OTHER_FOLDER, STAGE, REPLACED, ANOTHER):
        return detail
    return {PLACE_CHANGED: OTHER_FOLDER, OTHER_FILE: NO_PROOF, NOT_COMPARABLE: NO_PROOF, NAME_TAKEN: TAKEN}.get(detail)


def _lies_now(label, detail, left=None, *, counted=False):
    """The folder a person finds the file in (None: not known). ``left``: it left the pass folder for this place with others."""
    if left:
        return left.split("/")[0]
    if detail and detail.startswith(NOT_FLUSHED):
        return detail.removeprefix(NOT_FLUSHED)
    if counted and label != PASS:
        return None  # The last receipt can predate an unconfirmed move into the pass folder.
    return None if detail == PLACE_CHANGED else label or None


def issues(project, *, paths=False, offset=0, summary=None):
    """Copies that are not confirmed in the folder of their verdict, for the operation status, ``SHOWN`` at a time.

    A pass that was taken back and whose copy was gone, one in a folder whose registration was released, one nobody but a
    person can say anything about, and a pass whose copy may never have been published (``UNCLEAR``) stay here until
    someone answerable for the project acknowledges them. Copies that may still be in the pass folder come first,
    then other copies that warn their photo, then the rest. In each group a person’s actions and findings precede
    waiting copies, with copies bound for review or reject before those bound for pass or still without a target.
    ``next`` is where the list goes on.
    The findings of a look into the folders (``mes.copy_findings``) each have a number (``finding``): a file that was in
    the pass folder without a pass on record (``FOUND``; ``place``: where it was moved, the pass folder: not yet, None:
    it was gone), the file of a pass that lies elsewhere, and a file that was taken out of the pass folder under the
    name of a copy and is not its photo (``REPLACED``; ``other``: the name it had there). A copy that waits says
    where it lies (``place``, None: not known) and where it belongs (``target``). So does one whose publication a stop left
    open and that could not be compared since. ``paths``: also say where the folder a person has to look into is on the
    server. ``settingsUnreadSince``: the files of every pass were moved to the review folder, because the settings are lost.
    ``notCompared``: ``open_questions``. ``cause``: why a file that waits may not go into the pass folder. ``inPassFolder``: how
    many files of ended passes may still lie in the pass folder. ``warnsPhoto`` includes missing copies of such passes too."""
    from . import pass_stops

    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return None
    left, not_compared = (datetime.now(timezone.utc) - timedelta(seconds=LEFT_SECONDS)).isoformat(), open_questions(project)
    open_since = f"""from mes.copy_files c where c.published=0 and c.at<? and not exists(
                     select 1 from mes.live_copy_returns q where q.run=c.run and q.pid=c.pid and q.publication=c.snapshot
                     and q.state in ('{PENDING}','{FAILED}','{MISSING}','{UNCLEAR}'))"""
    marks = ",".join("?" * len(_FOR_A_PERSON))

    def read(db):
        # A per-verdict copy's file is shown with the watch copies: it is a pass file that left or has to leave.
        counts = {}
        inside = warned = priority = folders_missing = 0
        for state, count, in_pass, warnings, highest, absent in db.execute(
                f"""select shown,count(*),sum(in_pass_folder),count(warning),max(warning),sum(pass_folder_missing)
                    from ({_COPY_ROWS}) group by shown"""):
            counts[state] = count
            inside += in_pass or 0
            warned += warnings
            folders_missing += absent
            priority = max(priority, highest or 0)
        interrupted = db.execute(f"select count(*) {open_since}", (left,)).fetchone()[0]
        counts["waiting"] = counts.get("waiting", 0) + interrupted
        counts["acknowledged"] = counts.get("acknowledged", 0) + db.execute(
            "select count(*) from mes.copy_findings where ackAt is not null").fetchone()[0]
        total = sum(counts.get(state, 0) for state in (*_FOR_A_PERSON, "waiting"))
        unread = (pass_stops.unread_since(project)
                  if db.execute("select 1 from mes.copy_files where depends=1 limit 1").fetchone() else None)
        if not total and not unread and not not_compared:
            return None, None
        changed = db.execute("select count(*) from mes.live_copy_returns where state=? and detail=?",
                             (FAILED, PLACE_CHANGED)).fetchone()[0]
        rows = db.execute(f"""select * from (
                              select run,pid,photo,folder,shown,at,name,place,detail,publication,snapshot,label,target,
                                     finding,other,out,in_pass_folder,warning,pass_folder_missing from ({_COPY_ROWS})
                              union all select c.run,c.pid,c.photo,c.folder,'waiting',c.at,c.name,null,null,c.snapshot,c.snapshot,
                                               c.label,null,null,null,null,0,null,0 {open_since})
                              where shown='waiting' or shown in ({marks})
                              order by case when in_pass_folder then 0 when warning is not null then 1 else 2 end,
                                       case when shown!='waiting' then 0 when target!='{PASS}' then 1 else 2 end,
                                       at desc, run, pid, publication, finding limit ? offset ?""",
                          (left, *_FOR_A_PERSON, SHOWN, offset)).fetchall()
        return dict({state: counts.get(state, 0) for state in (*_FOR_A_PERSON, "waiting", "acknowledged")},
                    folderChanged=changed, inPassFolder=inside, warnsPhoto=warned, passFolderMissing=folders_missing,
                    moved=counts.get(MOVED, 0),
                    settingsUnreadSince=unread, notCompared=not_compared,
                    next=offset + len(rows) if rows and offset + len(rows) < total else None,
                    items=[dict(run=run, photoId=pid, publication=publication, name=photo, folder=folder, state=state, at=at,
                                file=name if state in (UNLISTED, NOTED) and detail != TAKEN else _file(name, snapshot, label if finding else None),
                                path=path if paths else None, inPassFolder=bool(counted), warnsPhoto=bool(warning),
                                folderChanged=state == "waiting" and detail == PLACE_CHANGED,
                                **(dict(passFolderMissing=bool(absent)) if state == MISSING else {}),
                                **(dict(reason=_reason(detail)) if state in (NOTED, "waiting") else {}),
                                **(dict(cause=detail) if state == "waiting" and detail in _CAUSES else {}),
                                **(dict(place=_lies_now(label, detail, out, counted=counted), target=target)
                                   if state == "waiting" or finding else {}),
                                **(dict(finding=finding, other=other) if finding else {}))
                           for run, pid, photo, folder, state, at, name, path, detail, publication, snapshot, label, target,
                           finding, other, out, counted, warning, absent in rows]), _WARNINGS[priority]

    page, warning = decision_records.consistent_read(directory, read)
    if warning and summary is not None:
        summary["passCopyWarning"] = warning
    return page


def away(project, run, photos):
    """Of these photos of an inspection: the folder in which the file of a pass lies that is not in the pass folder, as long
    as the project's notice names it (``ELSEWHERE``, ``issues``). A look only: a ledger is neither made nor upgraded."""
    directory = store.v2_dir(project)
    if not photos or not (directory / decision_records.FILE).is_file():
        return {}
    with decision_records.preview_connection(directory) as db:
        if not db.execute("select 1 from mes.sqlite_master where name='copy_findings'").fetchone():
            return {}
        return dict(db.execute(f"""select f.pid,f.went from mes.copy_findings f where f.run=? and f.kind='{ELSEWHERE}'
                                   and {_OPEN_FINDINGS} and f.pid in (select value from json_each(?)) order by f.id""",
                               (run, json.dumps(list(photos)))))


def upgraded(project):
    """What an upgrade did with the pass copies an earlier version had made, for the operation status."""
    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return None
    with decision_records.connection(directory) as db:
        # A person recorded that a copy the server cannot judge is out of the pass folder: it is not waiting any more.
        counts = dict(db.execute("""select case when state=? and detail in (?,?) and ackAt is not null then ? else state end,
                                    count(*) from mes.live_copy_returns where upgrade=1 group by 1""",
                                 (FAILED, *_BY_HAND, MISSING)))
        at = db.execute("select max(at) from mes.live_copy_returns where upgrade=1").fetchone()[0]
    if not counts:
        return None
    return dict(moved=counts.get(MOVED, 0), missing=counts.get(MISSING, 0),
                waiting=counts.get(FAILED, 0) + counts.get(PENDING, 0), at=at)


def acknowledge(db, items, note, actor, *, removed=False):
    """In the ledger's write transaction. ``items``: (run, photo, publication) and, for what a look into the folders found,
    the number of the finding (``issues``); one finding is about one copy, also when the watch and a per-verdict copy put the
    same photo in a pass folder. The publication None names the photo's only open copy. Returns the time recorded with the
    person's name and note, and the copies among the items that the person took out by hand.

    A copy recorded as gone can be acknowledged, and one that may never have been published. One that still waits to be
    moved is in the pass folder, or in the pass folder of a folder that is not connected, and no note makes that safe.
    One in a released folder, or in a folder the server cannot recognise, can only be taken out by a person: it is
    acknowledged when that person says that the copy was removed. So is a file that a look
    found in the pass folder and could not move out. An acknowledgement moves nothing: the file of a pass that lies
    elsewhere stays there until a person decides again."""
    at = datetime.now(timezone.utc).isoformat()
    cleared = []
    changed = ApiV2Error(409, "pass_copy_changed", "사본의 상태가 달라졌습니다. 화면을 새로 고친 뒤 다시 확인하십시오.")
    in_place = ApiV2Error(422, "copy_removal_required",
                          "서버가 옮길 수 없는 사본은 합격 폴더에서 꺼냈는지 확인한 뒤 기록하십시오.")
    # A retry must name the whole batch with its original author and note. Never combine
    # already acknowledged items and new ones, even when their notes happen to match.
    previous = set()
    for run, pid, publication, *finding in items:
        if finding and finding[0] is not None:
            row = db.execute("""select f.name,f.folder,f.went,f.publication,f.kind,f.ackAt,f.ackBy,f.ackNote
                                 from mes.copy_findings f where f.id=? and f.run=? and f.pid=?
                                 and f.settledAt is null and f.went is not null""", (finding[0], run, pid)).fetchone()
            if (row is None or publication is not None and publication != (row[3] or "")
                    or row[5] and (row[6] != actor or row[7] != note)):
                raise changed
            previous.add(row[5])
            if row[2] == PASS and row[4] == FOUND:
                if not removed:
                    raise in_place
                cleared.append(dict(run=run, photoId=pid, file=_file(row[0], row[3], PASS), folder=row[1], path=None))
            if not row[5]:
                db.execute("update mes.copy_findings set ackBy=?,ackAt=?,ackNote=? where id=?", (actor, at, note, finding[0]))
            continue
        rows = db.execute("""select state,detail,name,folder,place,publication,snapshot,ackAt,ackBy,ackNote
                             from mes.live_copy_returns where run=? and pid=? and publication=coalesce(?,publication)
                             and state not in (?,?)""", (run, pid, publication, MOVED, GONE)).fetchall()
        candidates = [r for r in rows if not r[7]] or [r for r in rows if r[8] == actor and r[9] == note]
        row = candidates[0] if len(candidates) == 1 else None
        by_hand = bool(row) and row[0] == FAILED and row[1] in _BY_HAND
        if not row or not (by_hand or row[0] in (MISSING, UNCLEAR)):
            raise changed
        if by_hand:
            if not removed:
                raise in_place
            cleared.append(dict(run=run, photoId=pid, file=_file(row[2], row[6]), folder=row[3], path=row[4]))
        previous.add(row[7])
        if not row[7]:
            db.execute("update mes.live_copy_returns set ackBy=?,ackAt=?,ackNote=? where run=? and pid=? and publication=?",
                       (actor, at, note, run, pid, row[5]))
    if len(previous) != 1:
        raise changed
    recorded = previous.pop()
    if recorded:
        count = db.execute("""select (select count(*) from mes.copy_findings where ackAt=?) +
                              (select count(*) from mes.live_copy_returns where ackAt=?)""", (recorded, recorded)).fetchone()[0]
        if count != len(items):
            raise changed
    return recorded or at, cleared


def retry_withdrawals(project):
    if not line_outputs_allowed():
        return 0
    key = str(store.v2_dir(project))
    with _guard:
        if key not in _urgent:
            return 0
        # Only a new withdrawal can overtake an active move. A periodic tick that schedules
        # another pass while a slow receipt is being recorded would keep a join waiting forever.
        if (mine := _passes.get(key)) and mine["running"] is not None:
            _go_on(dict(project), mine)
            return 0
        _waiting.add(key)
    return settle(project, wait=0)


def short_round(app, stop, seconds):
    """A slow comparison of another project cannot delay a failed withdrawal by a minute."""
    parent = Path(app.state.project_dir)

    def loop():
        while not stop.wait(seconds):
            with _guard:
                projects = [p for p in _urgent.values() if Path(p["project_dir"]).parent == parent]
            for project in projects:
                if stop.is_set():
                    return
                try:
                    if decision_records.opening(store.v2_dir(project)):
                        continue   # keep it urgent until its first ledger opening ends
                    retry_withdrawals(project)
                except Exception:
                    logging.getLogger(__name__).exception("A pass copy is still waiting for withdrawal")

    thread = threading.Thread(target=loop, name="PassWithdrawalRetry", daemon=True)
    thread.start()
    decision_records.background(app, thread)


def _met_a_writer(project):
    """The passes that could not be asked because somebody wrote their inspection (``unstarted.busy``) do not wait for the
    turn of all others: how long one stands unconfirmed does not depend on the size of the project."""
    from . import unstarted

    if met := unstarted.busy_photos(project):
        with unstarted.logged(store.v2_dir(project), "The passes whose inspection was being written could not be compared"):
            queued = _compare(project, _settings(project), f"{_PASSES} and c.run||'-'||c.pid in (select value from json_each(?))",
                              (json.dumps(met),))
            unstarted.forget_photos(project)
            return bool(queued)
    else:
        with unstarted.logged(store.v2_dir(project), "The photos whose inspection was being written could not be looked through"):
            unstarted.forget_photos(project)
    return False   # (the round goes on in any case, and the next one looks at them again)


def retry_waiting(project):
    """From the follow-up loop (carried.follow_up): try again the copies whose output folder could not be reached.

    A withdrawn pass that is still in the pass folder is a pass to whatever reads that folder, so the
    server does not wait for a restart or for the next decision to try again.

    The loop goes on to the next project after ``ROUND_SECONDS`` at the latest, whatever is still to be done for this one.
    """
    if not line_outputs_allowed():
        return 0
    key = str(store.v2_dir(project))
    with _guard:
        if (mine := _passes.get(key)) and mine["held"]:
            _go_on(dict(project), mine)   # every other project had its turn since
    if _met_a_writer(project):
        return settle(project, wait=ROUND_SECONDS)
    if time.monotonic() < _retry_at.get(key, 0):
        return retry_withdrawals(project)
    _retry_at[key] = time.monotonic() + RETRY_SECONDS
    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return 0
    from . import drift_watch, pass_stops, second_check_raise

    # Both are counted in every round. When one begins or ends, the files are compared in this round: they leave the pass
    # folder, or can return to it.
    if any([pass_stops.settings_round(project), drift_watch.silence_round(project)]):
        _compare_at.pop(key, None)
    with decision_records.connection(directory) as db:
        if not (key in _starting or key in _unseen or key in _corrected or key in _unread_runs or second_check_raise.waits(project)
                or db.execute("""select 1 from mes.live_copy_returns
                                 where (state in (?,?) and not (detail is ? and ackAt is not null)) or (state=? and detail=?)
                                 limit 1""", (PENDING, FAILED, PLACE_UNKNOWN, MISSING, NO_PASS_FOLDER)).fetchone()
                or db.execute("select 1 from mes.copy_files where published=0 limit 1").fetchone()
                or db.execute("select 1 from mes.copy_files where depends=1 limit 1").fetchone()):
            return 0
    return settle(project, retry=True, wait=ROUND_SECONDS)
