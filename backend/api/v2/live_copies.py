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

INTO THE PASS FOLDER a file goes only while nobody can change the answer: the verdict is read and the file renamed in
one step under the project lock and the write locks of the inspection and the ledger (rule C5), for at most
``LOCKED_SECONDS``. Everything else, a file that leaves the pass folder above all, is moved by the mover's thread
without any lock: an output folder that stops answering (a network drive) delays only its own copies, which stay on
record as waiting, are shown in the operation status and are tried again.

NO FILE OF A PERSON IS TOUCHED (``_move``, ``_Copy``). Every file is proven by itself at the moment it is moved: a name says
nothing, and the proof of one file says nothing about another one or about the folder. The proof is the record of the copy
(``copy_records``): the numbers of its output folder and of the file, its size and SHA-256.

- OUT OF THE PASS FOLDER goes the copy by its numbers, also when somebody wrote into it. Where the numbers cannot say it
  (another folder has the path now, a network drive was connected again, the file was put back from a copy) the same
  bytes do: they are the same photo, a move deletes nothing, and a defect must not be missed. For a copy without a record
  (an earlier version made it) the photo that its inspection keeps is what the bytes are compared with. A file with other
  bytes stays, and the status names it.
- BETWEEN THE OTHER TWO, and for every deletion: the numbers and the bytes, never in another folder.
- INTO THE PASS FOLDER: the same, and the time of the file. The bytes are compared after the file has left its public name
  (``_Copy.hold``), where nobody can save it any more by that name. A program that still writes into the open file is not
  noticed. Any other file waits, with the reason: a pass that is missing from the pass folder is tolerable.
- No file is replaced (``_rename``). One that has to leave the pass folder gets a free name when its own is taken, and the
  status names both until somebody has looked at them (``NOTED``).
- THE DUTY to take a copy out of the pass folder ends when the copy is found by proof at its new place, or is not in the
  pass folder of the folder it was put in, which the numbers have to say. While another folder has its path, or none, it
  waits (``OTHER_FOLDER``), is shown, and is tried again; when the first folder is connected again the file is moved. Its
  line can be taken off the list with a note once no such file is in the pass folder that is connected now.

A pass that is taken back while its file is no longer in the pass folder was taken by something downstream: the part
may have moved on, so that is recorded, shown in the operation status and sent as a notification. It stays shown until
the project's manager or an administrator acknowledges it with a note: the part itself has to be found, and that is a
person's finding. A file gone from another folder is recorded and nothing more; it is not made again.

AN OLDER LEDGER THAT IS PUT BACK can say of a file that it is in the pass folder although it lies in another one: a
decision that was lost with the newer ledger may have taken it out. It does not go back by itself (``PUT_BACK``) and is
shown (``ELSEWHERE``) until a person judges the photo again. What the server took out itself while the ledger could not be
read is no such file: its receipt says so (``BY_RECEIPT``).

A copy of an earlier version has no row in the list. It is not looked for at an upgrade; when the verdict of its photo
changes it is found by its receipt in the inspection and follows from then on. An upgrade step that returns stored
passes to review takes their copies out of the pass folder in the step that holds them, and counts them separately for
the operation status.
"""
from __future__ import annotations

import ctypes
import errno
import json
import logging
import os
import re
import sqlite3
import stat
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, TimeoutError as NotYet
from contextlib import closing, contextmanager, nullcontext
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from . import copy_records, decision_records, record_recovery, store
from .errors import ApiV2Error

ALERT = "pass_copy_missing"
PUT_BACK = 2                    # in ``copy_files.earlier``
BY_RECEIPT = "outByReceipt"     # in a receipt: since when the file is out because the ledger could not be read
SECOND_CHECK_PENDING = "second_check_pending"
# In ``live_copy_returns.reason``: a person judged the photo as a pass again, and its file is only looked at. Before that it
# had no row in the queue, or one that had ended.
ASKED, ASKED_AGAIN = "asked", "asked_again"
UPGRADE_INPUT, UPGRADE_MODEL = "upgrade_input_unusable", "upgrade_model_inputs"
# ``MISSING``: taken from the pass folder, somebody has to look. ``GONE``: not found in another folder, or taken as a
# pass while it was one.
PENDING, MOVED, MISSING, FAILED, GONE = "pending", "moved", "missing", "failed", "gone"
# It left the pass folder under another name because its own was taken, or a stop left a hidden folder with a file nobody
# planned: shown until somebody who may acknowledge a missing copy has looked at it.
NOTED = "noted"
FOUND = "found"
# Why a file waits, in ``live_copy_returns.detail`` and in the operation status (with the codes of ``ApiV2Error``).
NO_PROOF, TAKEN, OTHER_FOLDER, STAGE = "copy_not_on_record", "copy_name_taken", "folder_changed", "stage_left"
# The photo is a pass, and its file lies in another folder than an older ledger says that was put back.
ELSEWHERE = "elsewhere"
# As ``OTHER_FOLDER``, and in the pass folder that is connected now lies another file with the name of the copy.
NAMESAKE = "folder_changed_name_taken"
# While the copy was moved somebody saved another file under its name: that file was left alone, or it was moved instead.
REPLACED, ANOTHER = "copy_replaced", "copy_replaced_moved"
PASS, REJECT, REVIEW = FOLDERS = ("합격", "불합격", "재검")
SHOWN = 20
RETRY_SECONDS = 60
REQUEST_SECONDS = .75  # how long a request waits for its copy to leave the pass folder before answering
START_SECONDS = 5      # the same when a project is first used after a start
MOVE_SECONDS = 20      # a folder that takes longer than this is not answering; the move is tried again later
LOCKED_SECONDS = 3     # the same for the one rename into the pass folder, which holds the locks
LEFT_SECONDS = 120     # a publication that is open for longer was left by a stop and could not be compared since
# In ``live_copy_returns.upgrade``: the first start found the file by its receipt. If it was taken long ago the status
# says so once with all the others; nobody gets a message for every such file.
LISTED = 2
LISTED_AT_ONCE = 500   # how many files are put into the list in one step, which holds the locks
ROUNDS = 5             # how often a file is moved on at once when its verdict changes while it is moved
_retry_at = {}
_compare_at = {}  # project store -> when its conditional passes are compared again
_starting = set()  # project stores whose whole list is compared once, after a start
_guard = threading.Lock()
_waiting = set()
_withheld = set()  # project stores with a file that goes into the pass folder when their start is made (``begun``)
_mover = ThreadPoolExecutor(max_workers=4, thread_name_prefix="pass-copy")
# The record of the copy's new place is for its removal much later. Neither the decision nor its move waits for it.
_recorder = ThreadPoolExecutor(max_workers=1, thread_name_prefix="copy-record")
_passes = {}  # project store -> the pass over its queue that is running, and whether to go round again
_left = {}    # project store -> the files ``out_by_receipts`` could not take out of the pass folder
_late = []    # the threads of renames into a pass folder that outlasted ``LOCKED_SECONDS``
_stuck = {}   # output folder -> the thread still inside a move that did not come back in time


def plain(name):
    """A copy's name is one file name inside the verdict folder, never a path."""
    return bool(isinstance(name, str) and name and name not in (".", "..") and "\0" not in name
                and "/" not in name and "\\" not in name and Path(name).name == name)


_QUEUE = """create table if not exists mes.live_copy_returns(
    run text not null, pid integer not null, publication text not null default '', name text not null, photo text,
    folder text not null, state text not null, reason text, actor text, at text not null, settledAt text, detail text,
    upgrade integer not null default 0, ackBy text, ackAt text, ackNote text, snapshot text,
    target text, recheck integer not null default 0, primary key(run, pid, publication))"""


def schema(db):
    """``live_copy_returns``: the files that have to be compared with their record, and what became of each. The row of a
    watch's copy names no ``publication``; that of a per-verdict copy the folder named with its time (also ``snapshot``).
    ``target``: the folder a file that could not be moved belongs in, for the person who reads the status. ``recheck`` 1: a
    file reported as gone is looked for once more; 2: a waiting one whose folder is away was reported (``_record``)."""
    db.execute(_QUEUE)
    if "publication" not in _columns(db, "live_copy_returns") or _columns(db, "export_copy_returns"):
        _one_queue(db)
    db.execute("create index if not exists mes.live_copy_state on live_copy_returns(state, at)")
    export_schema(db)


def _columns(db, table):
    return [column[1] for column in db.execute(f"pragma mes.table_info({table})")]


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
            db.execute(f"insert into mes.live_copy_returns({','.join(kept)}) select {','.join(kept)} from mes.live_copy_returns_by_photo")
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


def export_schema(db):
    db.execute("""create table if not exists mes.copy_files(
        run text not null, pid integer not null, snapshot text not null, folder text not null, name text not null,
        exact integer not null default 1, photo text, label text, pixels text, published integer not null,
        depends integer not null default 0, stage text, at text not null, earlier integer not null default 0,
        primary key(run, pid, snapshot))""")
    if "earlier" not in _columns(db, "copy_files"):
        # 1: an earlier version left the file outside the pass folder (or nobody knows where), and nobody has judged its
        # photo in this version. Whatever changes around it, it goes out of a pass folder only, never into one.
        # 2 (``PUT_BACK``): the same for a file that an older ledger has in the pass folder, and that lies elsewhere.
        db.execute("alter table mes.copy_files add column earlier integer not null default 0")
    db.execute("create index if not exists mes.copy_files_pixels on copy_files(pixels) where pixels is not null")
    db.execute("create index if not exists mes.copy_files_depends on copy_files(run, pid) where depends=1")
    db.execute("create index if not exists mes.copy_files_open on copy_files(run, pid) where published=0")
    db.execute("""create view if not exists mes.export_copy_started as select run, snapshot, folder, min(at) as at
                  from copy_files where published=0 and snapshot!='' group by run, snapshot, folder""")


def run_columns(db):
    """A watch made before this record keeps its copies; their folder is looked up when it matters."""
    present = {column[1] for column in db.execute("pragma main.table_info(snapshots)")}
    for column in ("copiedLabel", "copiedName", BY_RECEIPT):
        if column not in present:
            db.execute(f"alter table main.snapshots add column {column} text")


def copied(db, pid, label, name):
    """``label`` is the folder the copy went to, or "" when the original was gone and nothing was copied."""
    db.execute(f"update main.snapshots set copied=1,copiedLabel=?,copiedName=?,{BY_RECEIPT}=null where pid=?", (label, name, pid))


def _mark(db, pid, snapshot):
    """In the receipt: ``out_by_receipts`` took this file out of the pass folder, and nothing else did."""
    table, where = ("export_copies", "pid=? and snapshot=?") if snapshot else ("snapshots", "pid=? and ''=?")
    db.execute(f"update main.{table} set {BY_RECEIPT}=? where {where}", (datetime.now(timezone.utc).isoformat(), pid, snapshot))


# ---------------------------------------------------------------- the stored list

def receipts(db):
    """Of the per-verdict copies. ``label``: the folder the file lies in; null in a row of an earlier version, which kept
    only the files it put into the pass folder, and not that one was moved."""
    db.execute("""create table if not exists main.export_copies(
        snapshot text not null, pid integer not null, folder text not null, name text not null, at text not null,
        label text, outByReceipt text, primary key(snapshot, pid))""")
    present = {column[1] for column in db.execute("pragma main.table_info(export_copies)")}
    for column in ("label", BY_RECEIPT):
        if column not in present:
            db.execute(f"alter table main.export_copies add column {column} text")


def exported(db, snapshot, folder, files):
    """In the inspection's own write transaction: where the files (``(photo, name of the copy, verdict folder)``) of a
    per-verdict copy lie."""
    receipts(db)
    at = datetime.now(timezone.utc).isoformat()
    db.executemany(f"""insert into main.export_copies(snapshot,pid,folder,name,at,label) values(?,?,?,?,?,?)
                       on conflict(snapshot,pid) do update set folder=excluded.folder,name=excluded.name,
                       label=excluded.label,{BY_RECEIPT}=null""",
                   ((snapshot, pid, folder, name, at, label) for pid, name, label in files))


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
        rows = _listed(db, "run=? and snapshot=?", (run, snapshot))
        if rows:
            exported(db, snapshot, rows[0]["folder"], [(row["pid"], row["name"], row["label"]) for row in rows])


_FILE = ("run", "pid", "snapshot", "folder", "name", "exact", "photo", "label", "pixels", "published", "depends",
         "earlier")


def _listed(db, where, values=()):
    return [dict(zip(_FILE, row)) for row in db.execute(
        f"select {','.join(_FILE)} from mes.copy_files where {where}", values)]


def plan(db, run, folder, files, *, snapshot="", stage=None):
    """The files about to be put into verdict folders, stored before any of them is visible there. ``files``:
    ``(photo, name of the copy, name of the photo, verdict folder)``. ``snapshot`` is the folder of a per-verdict copy
    ("" for a watch), ``stage`` the hidden folder it is renamed from. The caller commits this, and then publishes."""
    at = datetime.now(timezone.utc).isoformat()
    body = "case when json_valid(d.body) then d.body end"
    db.executemany(f"""insert or replace into mes.copy_files(run,pid,snapshot,folder,name,photo,label,published,stage,at,
                                                             pixels,depends)
                       select ?1,?2,?3,?4,?5,?6,?7,0,?8,?9, json_extract({body},'$.pixels'),
                              coalesce(json_extract({body},'$.verdict')='{PASS}',0)
                       from (select 1) left join mes.decisions d on d.id=?1||'-'||?2""",
                   ((run, pid, snapshot, folder, name, photo, label, stage, at) for pid, name, photo, label in files))


def published(db, run, snapshot="", pid=None):
    """In the transaction that ends the publication: the planned files are visible."""
    db.execute("update mes.copy_files set published=1 where run=? and snapshot=? and (? is null or pid=?)",
               (run, snapshot, pid, pid))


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
                _receipt_from_list(project, run, snapshot)
                published(db, run, snapshot)
            else:
                db.execute("delete from mes.copy_files where run=? and snapshot=? and published=0", (run, snapshot))
    except (OSError, sqlite3.Error):
        logging.getLogger(__name__).exception("An interrupted copy is compared later")


def not_published(project, run, folder, snapshot, stage, parent_fd, prepared, listed=()):
    """A per-verdict copy raised before it was visible: the files the server had prepared go (``_clear_stage``), and a
    folder that holds anything else stays and is shown (``STAGE``). ``listed``: (photo, its name). Raises nothing."""
    try:
        if _clear_stage(parent_fd, stage, prepared, seconds=None):
            return
        logging.getLogger(__name__).warning("A folder of a copy that was not published holds files of somebody: %s/%s", folder, stage)
        if project is not None and listed:
            with decision_records.connection(store.v2_dir(project)) as db:
                _stage_left(db, run, listed[0][0], snapshot, stage, listed[0][1], folder, datetime.now(timezone.utc).isoformat())
    except (OSError, sqlite3.Error):
        logging.getLogger(__name__).exception("The prepared files of a copy that was not published could not be taken away")


def _stage_left(db, run, pid, snapshot, stage, photo, folder, at):
    """One row for the folder, with the first photo of the copy it was made for."""
    db.execute("""insert or replace into mes.live_copy_returns(run,pid,publication,name,photo,folder,state,actor,at,settledAt,
                                                              detail,snapshot) values(?,?,?,?,?,?,?,'server',?,?,?,?)""",
               (run, pid, snapshot, stage, photo, folder, NOTED, at, datetime.now(timezone.utc).isoformat(), STAGE, snapshot))


def left_by_a_stop(db, root, pid, output_fd):
    """Of a photo the watch has not recorded as copied: the ``(folder, name)`` of a copy that is there all the same,
    because the server stopped between the rename and its record. None: there is none."""
    found = _listed(db, "run=? and pid=? and snapshot=''", (root.name, pid))
    if not found or not plain(found[0]["name"]):
        return None
    place = _own_place(root / str(pid), output_fd, found[0]["name"])
    return (place, found[0]["name"]) if place else None


def _own_place(photo, output, name):
    """The verdict folder with the file a watch was publishing under this name when the server stopped, or None. It has no
    record yet: its bytes are those of the stored photo, or it is somebody's."""
    for place in _places(output, name) if plain(name) else ():
        folder = os.open(place, _DIRECTORY, dir_fd=output)
        try:
            with _held_file(name, folder) as file:
                if _photo_bytes(photo, file):
                    return place
        except OSError:
            pass   # it cannot be compared
        finally:
            os.close(folder)
    return None


def found_again(project, db, root, pid, place):
    """The watch's copy that ``left_by_a_stop`` found: it is published, and belongs where its record says now."""
    db.execute("update mes.copy_files set published=1,label=? where run=? and pid=? and snapshot=''", (place, root.name, pid))
    take_back(project, db, root, pid, "decision_changed", "server")


def _copies(db, root, pid):
    """Every copied file of one photo (``_FILE``). A copy that is not in the list (an earlier version made it, or the
    ledger was lost) is known by its receipt in the inspection, which says where it was put (``label`` None: it does
    not). Where the list and the receipt name different folders one of them is an older copy: None, look for the file."""
    found = {row["snapshot"]: row for row in _listed(db, "run=? and pid=?", (root.name, pid))}
    listed, kept = set(found), frozenset(found)
    tables = {row[0] for row in db.execute("select name from main.sqlite_master where type='table'")}
    if not {"snapshots", "export_copies"} & tables:
        return list(found.values())
    spec = json.loads(db.execute("select spec from main.run").fetchone()[0])
    if spec.get("mode") == "sorting":
        return []
    photo = db.execute("select name from main.photos where id=?", (pid,)).fetchone()
    earlier = dict(run=root.name, pid=pid, photo=photo[0] if photo else None, pixels=None, published=1, depends=0, earlier=1)
    folder = (spec.get("watch") or {}).get("copyTo")
    if "snapshots" in tables and folder and photo:
        recorded = "copiedLabel" in {column[1] for column in db.execute("pragma main.table_info(snapshots)")}
        row = db.execute(f"select copied,{'copiedLabel,copiedName' if recorded else 'null,null'} "
                         "from main.snapshots where pid=?", (pid,)).fetchone()
        if "" in found:
            if row and row[0] and row[1] in FOLDERS and row[1] != found[""]["label"]:
                found[""]["label"] = None
        elif row and row[0] and row[1] != "":   # "": the original was gone and nothing was copied
            # The name the watch gave the copy. A stored name that is not a plain file name (a damaged receipt) is not
            # followed: the rule finds the copy.
            exact = bool(row[1] and plain(row[2]))
            found[""] = dict(earlier, snapshot="", folder=folder, label=row[1], exact=exact,
                             name=row[2] if plain(row[2]) else f"{root.name}-{pid}-{Path(photo[0]).name}")
    if "export_copies" in tables:
        recorded = "label" in {column[1] for column in db.execute("pragma main.table_info(export_copies)")}
        for snapshot, folder, name, label in db.execute(
                f"select snapshot,folder,name,{'label' if recorded else 'null'} from main.export_copies where pid=?",
                (pid,)).fetchall():
            label = label if label in FOLDERS else None
            if snapshot in found:
                if label and label != found[snapshot]["label"]:
                    found[snapshot]["label"] = None
            elif plain(snapshot) and plain(name):
                found[snapshot] = dict(earlier, snapshot=snapshot, folder=folder, label=label, name=name, exact=True)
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


def _unlisted(db, run):
    """The photos of an inspection (``db``: its file, the ledger attached) with a receipt for the pass folder, or for one
    that is not known, and without a row in the list."""
    found = set()
    for table, column, snapshot in (("snapshots", "copiedLabel", "''"), ("export_copies", "label", "r.snapshot")):
        columns = {row[1] for row in db.execute(f"pragma main.table_info({table})")}
        if columns:
            label = f"r.{column}" if column in columns else "null"
            found |= {row[0] for row in db.execute(f"""
                select r.pid from main.{table} r where {"r.copied=1 and" if table == "snapshots" else ""}
                ({label} is null or {label}='{PASS}') and not exists(
                select 1 from mes.copy_files c where c.run=? and c.pid=r.pid and c.snapshot={snapshot})""", (run,))}
    return found


def _apart(db, run):
    """``(photo, publication, its folder and name by the receipt, was it out_by_receipts)`` of the files that the list has in
    the pass folder and their receipt in another one: the ledger could not be read when the file was moved
    (``out_by_receipts``), or it is an older copy that was put back."""
    found = []
    for table, label, name, snapshot in (("snapshots", "copiedLabel", "copiedName", "''"),
                                         ("export_copies", "label", "name", "r.snapshot")):
        columns = {row[1] for row in db.execute(f"pragma main.table_info({table})")}
        if label in columns:
            found += db.execute(f"""select r.pid,{snapshot},r.{label},r.{name},
                                           {f"r.{BY_RECEIPT} is not null" if BY_RECEIPT in columns else 0}
                                    from main.{table} r join mes.copy_files c
                                    on c.run=? and c.pid=r.pid and c.snapshot={snapshot}
                                    where c.label='{PASS}' and c.published=1 and r.{label} in ('{REJECT}','{REVIEW}')""",
                                (run,)).fetchall()
    return found


def _brought_together(db, run, apart):
    """In the write transaction of the inspection and the ledger. What the server took out itself while the ledger could not
    be read lies where the receipt says and follows its record like any other file. Any other one is looked for: a decision
    that the older ledger does not know may have put it there, so it does not go back by itself (``PUT_BACK``). Only a
    person who judges the photo again brings it into the pass folder."""
    for pid, snapshot, label, name, by_receipt in apart:
        if by_receipt and plain(name):
            db.execute("update mes.copy_files set label=?,name=?,exact=1 where run=? and pid=? and snapshot=?",
                       (label, name, run, pid, snapshot))
            table = "export_copies" if snapshot else "snapshots"
            db.execute(f"update main.{table} set {BY_RECEIPT}=null where pid=?", (pid,))
        else:
            db.execute(f"""update mes.copy_files set label=null, earlier=case when exists(
                               select 1 from mes.decisions where id=?||'-'||? and json_valid(body)
                               and json_extract(body,'$.verdict')='{PASS}') then {PUT_BACK} else earlier end
                           where run=? and pid=? and snapshot=?""", (run, pid, run, pid, snapshot))


def list_receipts(project, state):
    """At the comparison of a start, once the settings (``state``) were read: a pass file that only the receipt of its
    inspection knows is put into the list, which that comparison and every round after it read. An earlier version kept no
    list, and a ledger that was lost took it along. A file in another folder stays where it is until somebody acts on its
    photo, as an upgrade always left it. Returns the files that were listed (``_key``)."""
    from . import inspection

    home, deleted, listed = inspection.home(project), inspection.deleted_run_ids(state), set()
    for root in sorted(home.iterdir()) if home.is_dir() and not home.is_symlink() else ():
        if root.name in deleted or root.name.startswith(".") or root.is_symlink() or not store.run_file(root):
            continue
        try:
            with _open(project, root.name) as (db, _):
                left, apart = sorted(_unlisted(db, root.name)), _apart(db, root.name)
            for start in range(0, len(left), LISTED_AT_ONCE):
                with _open(project, root.name, write=True) as (db, _):
                    for pid in left[start:start + LISTED_AT_ONCE]:
                        listed.update(_list(db, root, pid))
            if apart:
                with _open(project, root.name, write=True) as (db, _):
                    _brought_together(db, root.name, apart)
        except Exception:   # one inspection that cannot be read stops no other
            logging.getLogger(__name__).exception("The copied files of an inspection could not be listed")
    return listed


def out_by_receipts(project):
    """In a round of the follow-up loop, for a project whose decision ledger cannot be read (``unstarted.ledger_lost``): the
    list is in that ledger, so its pass files leave the pass folder by what the receipts of its inspections name. The
    receipt says then where the file lies and that the server took it out for this (``BY_RECEIPT``), and the comparison of
    the next start brings the file and the list together (``list_receipts``). What a receipt names and is not found, or
    cannot be moved now, is shown as lying in the pass folder (``left_by_receipts``) and tried again. A copy without a
    receipt that can be read (its inspection was deleted, or cannot be read either) is known to nobody; the message of the
    project sends a person to the folder.

    The comparison of an upgrade moves nothing (``settle``)."""
    if os.environ.get("MODU_UPGRADE_COMPARISON"):
        return
    from . import inspection, unstarted

    key = str(store.v2_dir(project))
    if time.monotonic() < _retry_at.get(key, 0):
        return
    _retry_at[key] = time.monotonic() + RETRY_SECONDS
    home, left, before = inspection.home(project), [], {_key(item): item["at"] for item in _left.get(key, ())}
    for root in sorted(home.iterdir()) if home.is_dir() and not home.is_symlink() else ():
        if root.name.startswith(".") or root.is_symlink() or not store.run_file(root):
            continue
        with unstarted.logged(key, f"The copied files of inspection {root.name} could not be found"):
            for copy in _by_receipt(root):
                known = copy["label"] == PASS
                state, _, place = _sent(project, copy, known, None)
                took = place == PASS
                if took:
                    state, _, place = _sent(project, copy, known, REVIEW)
                if state not in (FOUND, MOVED, NOTED) or place in (None, PASS):   # only the copy itself ends this
                    left.append(dict(copy, at=before.get(_key(copy)) or datetime.now(timezone.utc).isoformat()))
                    continue
                with inspection.connection(root) as db:
                    if copy["snapshot"]:
                        exported(db, copy["snapshot"], copy["folder"], [(copy["pid"], copy["name"], place)])
                    else:
                        run_columns(db)
                        copied(db, copy["pid"], place, copy["name"])
                    if took:
                        _mark(db, copy["pid"], copy["snapshot"])
    _left[key] = left


def _by_receipt(root):
    """The files of one inspection that its own receipts have in the pass folder, or in one that they do not name. The
    inspection is read with an empty list beside it."""
    with closing(sqlite3.connect((root / "run.sqlite").resolve().as_uri() + "?mode=ro", uri=True, timeout=30)) as db:
        db.execute("attach database ':memory:' as mes")
        schema(db)
        db.commit()
        return [copy for pid in sorted(_unlisted(db, root.name)) for copy in _copies(db, root, pid)
                if copy["label"] in (None, PASS)]


def left_by_receipts(project):
    """``issues`` while the ledger cannot be read: the files ``out_by_receipts`` could not take out of the pass folder."""
    left = _left.get(str(store.v2_dir(project)))
    return dict(missing=0, waiting=len(left), moved=0, acknowledged=0, settingsUnreadSince=None, items=[
        dict(run=copy["run"], photoId=copy["pid"], name=copy["photo"], folder=copy["folder"], state="waiting", at=copy["at"],
             place=PASS, target=REVIEW) for copy in left[:SHOWN]]) if left else None


def _list(db, root, pid):
    known = {row[0] for row in db.execute("select snapshot from mes.copy_files where run=? and pid=?", (root.name, pid))}
    copies = [copy for copy in _copies(db, root, pid) if copy["snapshot"] not in known and copy["label"] in (None, PASS)]
    if copies:
        row = db.execute("select body from mes.decisions where id=?", (f"{root.name}-{pid}",)).fetchone()
        record = record_recovery.readable(row[0]) if row else None
        now = Now(PASS, None, depends=not record or record.get("verdict") == PASS, pixels=(record or {}).get("pixels"))
        for copy in copies:
            _put(db, copy, copy["label"], now)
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


def verdict_now(project, db, state, run, pid, *, stops=None, body=None):
    """The current verdict of a ledger record, as every list shows it: the stored word, and for a pass the second
    person (``decision_records.pass_held``) and every condition of ``pass_stops``. What cannot be read is no pass.
    The record outlives its inspection, so the copies of a deleted one follow too. ``db`` has the ledger attached."""
    from . import pass_stops, verdicts

    if body is None:
        row = db.execute("select body from mes.decisions where id=?", (f"{run}-{pid}",)).fetchone()
        body = row[0] if row else None
    try:
        record = json.loads(body)
        said, pixels = record.get("verdict"), record.get("pixels")
    except (TypeError, ValueError, AttributeError):
        return Now(REVIEW, pass_stops.UNREADABLE, depends=True, quiet=True)
    if said != PASS:
        return Now(REJECT if said == REJECT else REVIEW, next(reversed(record.get("reasons") or ()), None), pixels=pixels)
    if project is None or state is None:
        return Now(REVIEW, pass_stops.UNREADABLE, depends=True, quiet=True, pixels=pixels)
    held = decision_records.pass_held(record, state)
    if held is not None:
        return Now(REVIEW, next(iter(held), SECOND_CHECK_PENDING), depends=True, pixels=pixels)
    why = (stops or pass_stops.Stops(project, state, db)).reason(record)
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


def _standing(project, db, root, state, run, pid):
    """The same for one photo, where its inspection is there to be asked as well: a file goes into the pass folder, or
    stays in it, only while the inspection and the ledger both say pass."""
    from . import inspection, pass_stops

    now = verdict_now(project, db, state, run, pid)
    if now.label != PASS or root is None:
        return now
    if db.execute("select 1 from main.photos where id=? and result is not null", (pid,)).fetchone():
        spec = json.loads(db.execute("select spec from main.run").fetchone()[0])
        label = inspection.watch_copy_label(root, db, pid, -1, recipe=inspection.photo_recipe(db, spec, pid), project=project)
        if label == PASS:
            return now
        return replace(now, label=label if label in FOLDERS else REVIEW, why=pass_stops.UNREADABLE, depends=True)
    return replace(now, label=REVIEW, why=pass_stops.UNREADABLE, depends=True)


# ---------------------------------------------------------------- the queue

def take_back(project, db, root, pid, reason, actor=None, *, upgrade=False, state=None, leaving=False, judged=False):
    """Inside the run's write transaction, with the ledger attached and the photo's record saved.

    Queue every copied file of this photo that is not in the folder of its current verdict, and every file of the same
    picture in another inspection whose verdict changed with it. The move itself happens in ``settle`` right after the
    commit, so a stop in between leaves it on record. ``project`` also names the store whose queue is waiting; an
    upgrade step that has no project at hand passes None and settles through ``after_upgrade``. ``state``: the
    project's, when the caller already holds it (with a change that is about to be saved, or for many photos).
    ``leaving``: nobody decided anything (an upgrade, a comparison of stored records): only a file that has to leave
    the pass folder is moved; the other copies of earlier versions stay where they are. ``judged``: a person judged this
    photo now. Only that lets a copy that an earlier version left outside the pass folder go into it.
    """
    copies = _copies(db, root, pid)
    row = db.execute("select body from mes.decisions where id=?", (f"{root.name}-{pid}",)).fetchone()
    same = [] if leaving or project is None or row is None else _same_picture(db, row[0], root.name, pid)
    if not copies and not same:
        return False
    given = state is not None
    if project is not None and not given:
        state = _settings(project)
    queued = False
    if copies:
        # The inspection is asked with the saved settings, which do not have the caller's change yet. Both are asked
        # again when the file is moved.
        now = (verdict_now(project, db, state, root.name, pid) if given
               else _standing(project, db, root, state, root.name, pid))
        for copy in copies:
            queued = _queue(db, copy, now, reason, actor, upgrade=upgrade, leaving=leaving, judged=judged) or queued
    for copy in same:
        now = verdict_now(project, db, state, copy["run"], copy["pid"])
        queued = _queue(db, copy, now, now.why or reason, actor) or queued
    if queued:
        _wait_for(project)
    return queued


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
        found += sum((place != PASS) if into_pass_folder else (place == PASS) for place in places)
    return found


def _all_there(project, folder, copies):
    """The verdict folder each of these files of one output folder lies in, without those that are not there. The folders
    are listed one after the other, and the mover can rename a file into one that was listed already: a file that is in
    none is looked for once more before it counts as taken."""
    places, kept, again = [], {}, set()

    def lies(snapshot, name):
        return [place for place, names in kept[snapshot].items() if name in names][:1]

    try:
        with _output(project, folder) as (_, output):
            for copy in copies:
                snapshot, name = copy["snapshot"], copy["name"]
                if not plain(name) or snapshot and not plain(snapshot):
                    continue
                if snapshot not in kept:
                    kept[snapshot] = _names(output, snapshot)
                name = _name_there(output, copy, copy["exact"])
                if not lies(snapshot, name) and snapshot not in again:
                    again.add(snapshot)
                    kept[snapshot] = _names(output, snapshot)
                places += lies(snapshot, name)
        return FOUND, places, None
    except ApiV2Error as exc:
        return FAILED, exc.code, None
    except OSError as exc:
        return FAILED, type(exc).__name__, None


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


def _stays(copy, now):
    """Does this file go out of a pass folder only (``earlier``), and is there none it has to leave? Where one lies that an
    older ledger has in the pass folder is looked up first."""
    return bool(copy["earlier"]) and (now.label == PASS or copy["label"] not in (None, PASS)) and not (
        copy["earlier"] == PUT_BACK and copy["label"] is None)


def _lies_elsewhere(db, copy, place):
    """The photo is a pass and its file lies in ``place``, and does not go back by itself: a person is told (``NOTED``)."""
    at = datetime.now(timezone.utc).isoformat()
    db.execute("""insert or replace into mes.live_copy_returns(run,pid,publication,name,photo,folder,state,actor,at,settledAt,
                                                              detail,snapshot,target) values(?,?,?,?,?,?,?,'server',?,?,?,?,?)""",
               (*_key(copy), copy["name"], copy["photo"], copy["folder"], NOTED, at, at, ELSEWHERE, copy["snapshot"] or None, place))


def _queue(db, copy, now, reason, actor, *, upgrade=False, leaving=False, again=True, compared=False, listed=False,
           judged=False):
    """Queue one file unless it lies where its record belongs. ``again``: look once more for a file that was reported
    as gone (a folder that was empty because its drive was not there). ``compared``: the comparison of the list asks,
    and nobody decided anything: a move that waits already keeps who asked for it, why and when. ``listed``: the start
    has only just found the file by its receipt (``LISTED``)."""
    row = db.execute(f"select state,detail from mes.live_copy_returns where {_ROW}", _key(copy)).fetchone() or (None, None)
    state = row[0]
    if copy["earlier"] and judged and state != MISSING:
        copy["earlier"] = 0
        _put(db, copy, copy["label"], now, published=copy["published"])
    # What an earlier version left outside the pass folder stays in its folder until somebody judges its photo, whatever
    # the settings make of its record meanwhile: only the pass folder has to be left.
    if _stays(copy, now) and state not in (PENDING, FAILED):
        db.execute("update mes.copy_files set depends=? where run=? and pid=? and snapshot=?", (int(now.depends), *_key(copy)))
        if copy["earlier"] == PUT_BACK and now.label == PASS and state != MISSING and row[1:] != (ELSEWHERE,):
            _lies_elsewhere(db, copy, copy["label"])
        return False   # an earlier version left it where it is; where its receipt does not say, it is looked for when the pass ends
    if leaving and (state not in (None, MOVED, NOTED) or copy["label"] not in (None, PASS) or now.label == PASS):
        return False
    # (A person who judges a photo as a pass again asks for its copy too: is the file in the pass folder still the copy?)
    asked = judged and now.label == PASS and state in (None, MOVED)
    if state not in (PENDING, FAILED) and copy["label"] == now.label and copy["published"] and not asked:
        db.execute("update mes.copy_files set depends=? where run=? and pid=? and snapshot=? and depends!=?",
                   (int(now.depends), copy["run"], copy["pid"], copy["snapshot"], int(now.depends)))
        return False
    if compared and state in (PENDING, FAILED):
        db.execute(f"update mes.live_copy_returns set target=? where {_ROW} and target is not ?", (now.label, *_key(copy), now.label))
        db.execute("update mes.copy_files set depends=? where run=? and pid=? and snapshot=?", (int(now.depends), *_key(copy)))
        return False
    if state == MISSING:
        return bool(again and db.execute(
            f"update mes.live_copy_returns set recheck=1 where {_ROW} and ackAt is null", _key(copy)).rowcount)
    _put(db, copy, copy["label"], now, published=copy["published"])
    at = datetime.now(timezone.utc).isoformat()
    facts = dict(run=copy["run"], pid=copy["pid"], publication=copy["snapshot"], snapshot=copy["snapshot"] or None, name=copy["name"], photo=copy["photo"], folder=copy["folder"],
                 state=PENDING, actor=actor, reason=SECOND_CHECK_PENDING if now.why == SECOND_CHECK_PENDING else
                 reason if not asked or copy["label"] != PASS else ASKED if state is None else ASKED_AGAIN,
                 at=at, target=now.label, upgrade=LISTED if listed else int(upgrade and not copy["snapshot"]))
    changed = ",".join(f"{column}=excluded.{column}" for column in
                       ("name", "photo", "folder", "state", "reason", "actor", "at", "target"))
    db.execute(f"""insert into mes.live_copy_returns({','.join(facts)}) values({','.join('?' * len(facts))})
                   on conflict(run,pid,publication) do update set {changed}, settledAt=null, detail=null,
                   ackBy=null, ackAt=null, ackNote=null, recheck=0,
                   upgrade=case when upgrade={LISTED} then excluded.upgrade else max(upgrade,excluded.upgrade) end""",
               tuple(facts.values()))
    return True


def _put(db, copy, label, now, *, published=1):
    """Write where the file lies into the list."""
    db.execute("""insert into mes.copy_files(run,pid,snapshot,folder,name,exact,photo,label,pixels,published,depends,at,earlier)
                  values(?,?,?,?,?,?,?,?,?,?,?,?,?) on conflict(run,pid,snapshot) do update set label=excluded.label, name=excluded.name,
                  exact=excluded.exact, pixels=coalesce(excluded.pixels,pixels), published=excluded.published,
                  depends=excluded.depends, earlier=excluded.earlier""",
               (copy["run"], copy["pid"], copy["snapshot"], copy["folder"], copy["name"], int(copy["exact"]),
                copy["photo"], label, now.pixels, int(published), int(now.depends), datetime.now(timezone.utc).isoformat(),
                (copy["earlier"] or 0) if label != PASS else 0))


def _settings(project):
    """The settings of the project, or None while they cannot be read: no file belongs in the pass folder then. Reading
    them where they are lost would leave empty ones behind."""
    from . import pass_stops

    return store.metadata(project)[0] if pass_stops.settings_read(project) else None


def compare(project, where="1", values=(), *, again=False):
    """Compare the listed files (``where``, of ``mes.copy_files`` as ``c``) with their records and queue what lies in
    another folder. Reads the ledger only; the inspection is asked when the file is moved. Where the settings of the
    project are lost (``pass_stops.settings_lost``) no pass can be confirmed, and its file goes to the review folder;
    while they only cannot be read for a moment nothing is moved."""
    return _compare(project, _settings(project), where, values, again=again) or 0


def _compare(project, state, where, values=(), *, again=False, listed=()):
    """``compare`` with the settings that were read. None: nothing was compared, because they cannot be read now.
    ``listed``: the files this start has just put into the list."""
    from . import pass_stops

    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return 0
    if state is None and pass_stops.unread_since(project) is None:
        return None
    found = []
    with decision_records.connection(directory) as db:
        if not db.execute(f"select 1 from mes.copy_files c where {where} limit 1", values).fetchone():
            return 0
        stops = pass_stops.Stops(project, state or {}, db)
        if state is not None and stops.unread:
            return None
        # All rows first: while they are read no decision can be stored, and each verdict is a question of its own.
        rows = db.execute(f"""select {','.join('c.' + column for column in _FILE)}, q.target, coalesce(d.body,'')
                              from mes.copy_files c left join mes.decisions d on d.id=c.run||'-'||c.pid
                              left join mes.live_copy_returns q
                                on q.run=c.run and q.pid=c.pid and q.publication=c.snapshot and q.state='{GONE}'
                              where {where}""", values).fetchall()
        for row in rows:
            copy = dict(zip(_FILE, row))
            now = verdict_now(project, db, state, copy["run"], copy["pid"], stops=stops, body=row[-1])
            if now.quiet and row[-2] == now.label and not again and not _rejected_since(row[-1], stops):
                continue   # taken from the pass folder, and looked for since the project holds it
            if (_stays(copy, now) and int(now.depends) == copy["depends"]
                    and not (copy["earlier"] == PUT_BACK and now.label == PASS)):
                continue
            if now.label != copy["label"] or int(now.depends) != copy["depends"]:
                found.append((copy, now))
    if not found:
        return 0
    with decision_records.connection(directory) as db:
        db.execute("begin immediate")
        queued = sum(_queue(db, copy, now, now.why or "decision_changed", "server", again=again, compared=True,
                            listed=_key(copy) in listed)
                     for copy, now in found)
    if queued:
        _wait_for(project)
    return queued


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
    spec = json.loads(db.execute("select spec from main.run").fetchone()[0])
    if not (spec.get("watch") or {}).get("copyTo"):
        return 0
    queued = 0
    factory, db.row_factory = db.row_factory, sqlite3.Row  # the helpers below read columns by name
    try:
        rows = db.execute(f"""select p.*, e.details as heldDetails from main.photos p
                              join main.evidence e on e.pid=p.id
                              where p.result is not null and p.id in ({INVALIDATED})
                              and p.id in (select pid from main.snapshots where copied=1)""").fetchall()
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


def _output(project, folder):
    from . import inspection_folders

    if "outputs" in project:   # a return to the previous release (return_copies), outside the server and its settings
        path = project["outputs"].get(folder)
        if path is None:
            raise ApiV2Error(422, "folder_missing", "서버에 해당 폴더가 없습니다.")
        return inspection_folders.open_directory(path, "output", allowed=[Path(path)])
    # The registry of server folders belongs to the installation, next to the projects.
    owner = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        project_dir=str(Path(project["project_dir"]).parent))))
    return inspection_folders.registered(owner, "output", folder)


_DIRECTORY = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)


def _places(parent, name, target=None):
    """The verdict folders the file lies in, the pass folder first. A folder that cannot be read is an error, never
    "not there"; only a file that has to leave the pass folder leaves it whatever the other folders are like."""
    found = []
    for folder in FOLDERS:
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


def _settled(directory):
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
        if _same_file(name, source, dest, new):   # the second name of a file that keeps its own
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


def _same_file(name, source, dest, new=None):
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
        if _same_file(name, source, dest):
            new = name
        elif place.copy.proven(place) and _same_bytes(file, name, dest) and _unchanged(before, os.fstat(file), read=True):
            new = ""
        if new is not None:
            if not take_away(file, name, source):
                raise Replaced(new)
            return new, None
    for _ in range(5) if place == PASS else ():
        try:
            return (free := _free_name(name, dest)), _rename(name, source, free, dest, file)
        except FileExistsError:
            continue
    return None, None


def _into(parent, name, places, target):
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
                                _settled(source)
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
                    _settled(dest)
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

    def __init__(self, project, row, registered, output, parent, within, name):
        from . import inspection

        self.data, self.registered, self.output, self.parent = _data(project), registered, output, parent
        self.within, self.name, self.given_up, self.files = within, name, row.get("given_up"), {}
        self._read_records()
        self.photo = None
        if row.get("run") and row.get("pid") is not None and plain(str(row["run"])):
            self.photo = inspection.home(project) / row["run"] / str(row["pid"])

    def _read_records(self):
        self.records = copy_records.written_to(self.data, self.registered, [self.path(folder) for folder in FOLDERS])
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
        held.done = copy_records.moving(self.registered, {held.path, record.path})
        try:
            if not copy_records.set_aside(self.data, str(self.registered), record, held.path, held.aside):
                held.done()
                return None   # its record was dropped meanwhile, or the check of the folder has it
            if not is_file(self.file(place), f"{place}/{self.name}", self.parent):
                raise Replaced()
            # (A name nobody can guess: nothing is replaced.)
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
                number = _rename(held.aside, self.output, self.name, dest, file)
        except FileExistsError:
            self.back(held)
            return None, TAKEN
        except BaseException:
            self.back(held)
            raise
        held.over = True
        _settled(self.output)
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
                copy_records.moved(self.data, str(self.registered), [], numbers=[(held.path, number)])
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
        copy_records.moved(*told)
    finally:
        done()


def _data(project):
    return Path(project["project_dir"]).resolve().parent.parent


def _tell_record(project, output, within, name, renamed=(), found=None, made=None, done=None, numbers=()):
    """The record of the copy (``copy_records``) follows the file, or its period would never remove it. ``renamed``: (path
    before, path now) of what was moved, below ``within``. ``found``: the folder the file belongs in and lies in already,
    where an attempt that was cut short may have put it without saying so. ``made``: (path, file number) of the folder
    the move made inside a per-verdict copy; it is the server's own and goes with its last file. ``done``: what
    ``copy_records.moving`` returned before the rename. ``numbers``: (path now, file number) of what was copied. Not waited
    for, and never an error of the move."""
    paths = [(within + before, within + now) for before, now in renamed]
    lies = [(f"{within}{other}/{name}", f"{within}{found}/{name}") for other in FOLDERS if other != found] if found else []
    done = done or copy_records.moving(output, [before for before, _ in lies])
    more = [[(within + path, number) for path, number in numbers]] if numbers else []
    try:
        _recorder.submit(_record_move, done, _data(project), str(output), paths, lies, [made] if made else [], *more)
    except RuntimeError:   # the server is going down
        logging.getLogger(__name__).warning("The record of a moved copy was not written; it is not removed by its period")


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
                    return _leave(project, row, copy, places)
                if target is None:
                    return _look(project, row, copy, places)
                return (_go_in if target == PASS else _go_out)(project, row, copy, places, known_pass)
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


def _leave(project, row, copy, places):
    """For ``return_copies``: only out of the pass folder. With ``row["look"]`` it says what would happen."""
    if PASS not in places:
        found = next(filter(copy.arrived, places), None)
        return (MOVED, "already_there", str(found)) if found else _nowhere(copy)
    if not row["look"]:
        return _go_out(project, row, copy, [place for place in places if place in (PASS, row["target"])], True)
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


def _go_out(project, row, copy, places, known_pass):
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
    told = copy_records.moving(copy.registered, [copy.path(place) for place in places])
    try:
        state, detail, folder, done = _into(copy.parent, name, places, target)
        if done["other"]:
            row["other"] = done["other"]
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
            with _output(project, row["folder"]) as (registered, output):
                within = row["snapshot"] + "/" if row.get("snapshot") else ""
                _Copy(project, row, registered, output, None, within, row["name"]).back(held)
        except (ApiV2Error, OSError):
            held.done()   # the check of the folder gives it back
        return MOVED, None, None

    _in_time(row["folder"], back, MOVE_SECONDS)


def _in_time(folder, work, seconds, given_up=None, late=None):
    """What ``work`` answers about an output folder, with a time limit. ``(PENDING, None, None)``: it broke off, and
    the record keeps saying what is still to be done. ``given_up`` is set when the limit is over; ``late`` then gets the
    answer after all, in the thread that waited for the folder."""
    with _guard:
        earlier = _stuck.get(folder)
        if earlier is not None and earlier.is_alive():
            return FAILED, "timeout", None  # the folder has still not answered an earlier move
        _stuck.pop(folder, None)
    answer, given_up = [], given_up or threading.Event()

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
        if late is not None:
            _late[:] = [one for one in _late if one.is_alive()] + [thread]
    return FAILED, "timeout", None


def _bounded(project, row, known_pass, seconds=None, late=None):
    return _in_time(row["folder"], lambda: _move(project, row, known_pass), MOVE_SECONDS if seconds is None else seconds,
                    late=late)


def _sent(project, row, known_pass, target, *, prove=False, move=_bounded):
    """``_move`` of the file of ``row`` to ``target``. It works on a copy of the row, which a folder that answers late can
    still write to, and what counts later is kept: a new name, and the file that ``prove`` took (``_release``)."""
    asked = {**row, "target": target, "prove": prove, "held": None}

    def late(found):
        """The folder answered after all: only here is a free name known, and the file that was taken goes back."""
        if asked.get("renamed"):
            _landed_late(project, {**row, "name": asked["renamed"], "exact": True}, found, known_pass, renamed=True)
        else:
            _release(project, asked)

    moved = move(project, asked, known_pass, **({"late": late} if move is _bounded else {}))
    if asked.get("renamed"):
        row.update(name=asked["renamed"], exact=True)
    row.update(held=asked.pop("held", None), out=asked.get("out"))
    return moved


def _into_pass_folder(project, row, known_pass):
    """The one rename that is made with the locks held, and for no longer than ``LOCKED_SECONDS``. One that lands after
    that asks for the verdict again by itself (JR12): a person may have rejected the part meanwhile, and could not move
    the file while the folder did not answer."""
    given_up = threading.Event()
    target = {**row, "target": PASS, "given_up": given_up, "held": row.pop("held", None)}
    moved = _in_time(row["folder"], lambda: _move(project, target, known_pass), LOCKED_SECONDS, given_up,
                     lambda moved: _landed_late(project, dict(row), moved, known_pass))
    row["held"] = target.pop("held", None)   # the folder still does not answer an earlier move: nothing was tried
    return moved


def _landed_late(project, row, moved, known_pass, *, renamed=False):
    """In the thread of that rename, or of one that left the pass folder under a free name (``renamed``). The file leaves
    the pass folder at once when its record is no pass; what else could not be moved while the folder did not answer is
    tried again now."""
    try:
        for _ in range(ROUNDS if renamed or moved[2] == PASS else 0):
            with _open(project, row["run"], write=True) as (db, root):
                if not _record(project, db, root, row, moved, known_pass):
                    break
                now = _standing(project, db, root, _settings(project), row["run"], row["pid"])
            _release(project, row)
            moved = _sent(project, row, known_pass, None if now.label == PASS else now.label, prove=now.label == PASS,
                          move=_move)
    except Exception:
        logging.getLogger(__name__).exception("A copied file was left in its queue")
    finally:
        _release(project, row)
    settle(project, retry=True, wait=0)


def _damaged(project, root):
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
        with closing(sqlite3.connect((root / "run.sqlite").resolve().as_uri() + "?mode=ro", uri=True, timeout=30)) as db:
            db.execute("select 1 from run limit 1").fetchone()
            db.execute("select 1 from photos limit 1").fetchone()
        return False
    except sqlite3.Error as exc:
        return not (unstarted.passing(exc) or unstarted.closed(exc))


@contextmanager
def _open(project, run, *, write=False, listed=False):
    """``(connection with the ledger attached, the inspection's folder or None when it is deleted)``. ``write``: nobody
    can change a verdict until this ends (rule C5): the project lock, and the write locks of both stores. ``listed``: the
    list of the ledger says where the file lies. Then an inspection whose file is damaged is asked as little as a deleted
    one: none of its passes stands (``carried.follows``), and its files leave the pass folder."""
    from . import inspection

    directory, root = store.v2_dir(project), inspection.home(project) / run
    with store.project_lock(project) if write else nullcontext():
        if root.is_symlink() or (listed or not store.run_file(root)) and _damaged(project, root):
            with decision_records.connection(directory) as db:
                if write:
                    db.execute("begin immediate")
                yield db, None
            return
        with inspection.connection(root) as db:
            if write:
                decision_records.begin_run_write(db, root)
            else:
                decision_records.attach(db, directory)
            yield db, root


def _settle_file(project, row):
    """Move one queued file to where its record belongs. True: the verdict changed meanwhile, go on."""
    from . import carried, pass_stops

    listed = bool(row["published"])
    with _open(project, row["run"], listed=listed) as (db, root):
        now = _standing(project, db, root, _settings(project), row["run"], row["pid"])
        place_unknown = row["label"] is None and (row["earlier"] or row["actor"] in (None, "server")) and _no_place(db, root, row)
    known_pass = row["label"] == PASS
    if row["label"] is None and row["earlier"]:
        lies = _bounded(project, {**row, "target": None}, known_pass)
        if lies[0] == FOUND and lies[2] == PASS:
            row["earlier"] = 0   # it was a pass there as well, and may go back
    if place_unknown:
        # An earlier version did not note where it put the file, and nobody decided anything: it only leaves the pass
        # folder. In another folder it stays until somebody acts on its photo, and the receipt names the folder now.
        found = _bounded(project, {**row, "target": None}, known_pass)
        if found[0] == FOUND and found[2] != PASS:
            with _open(project, row["run"], write=True) as (db, root):
                _lies(db, root, row, found[2], now)
                for table, column in (("copy_files", "snapshot"), ("live_copy_returns", "publication")):
                    db.execute(f"delete from mes.{table} where run=? and pid=? and {column}=?", _key(row))
            return False
    # Out of the pass folder, or between the other two: without any lock. Into the pass folder: only look, here.
    # A pass that cannot go in yet keeps its public name (``_record`` has the same conditions).
    prove = (now.label == PASS and not row["earlier"] and carried.ready(project) and not pass_stops.starting(project))
    try:
        moved = _sent(project, row, known_pass, None if now.label == PASS else now.label, prove=prove)
        if moved[0] == PENDING:
            return False
        with _open(project, row["run"], write=True, listed=listed) as (db, root):
            return _record(project, db, root, row, moved, known_pass)
    finally:
        _release(project, row)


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
    from . import carried, pass_stops

    queued = db.execute(f"select state from mes.live_copy_returns where {_ROW}", _key(row)).fetchone()
    if queued is None:
        return False
    settings = _settings(project)
    now = _standing(project, db, root, settings, row["run"], row["pid"])
    state, detail, place = moved
    if detail == OTHER_FOLDER:
        place = None   # what lies in another folder under the name says nothing of where the copy lies
    if row["earlier"] and now.label == PASS and place not in (None, PASS):
        # It passes again before the file was moved: an earlier version left it there, and nobody judged its photo since.
        _lies(db, root, row, place, now)
        if row["earlier"] == PUT_BACK:
            _lies_elsewhere(db, row, place)
            return False
        db.execute(f"update mes.live_copy_returns set state=?,settledAt=?,detail=null,target=?,recheck=0 where {_ROW}",
                   (MOVED, datetime.now(timezone.utc).isoformat(), place, *_key(row)))
        return False
    if now.label == PASS and place != PASS:
        if pass_stops.starting(project):
            with _guard:
                _withheld.add(str(store.v2_dir(project)))   # ``begun`` carries the move out
            return False
        if not carried.ready(project):
            return False   # not compared with its inspections yet: the comparison carries the move out when it is made
    if state in (FOUND, MOVED, NOTED) and place != now.label:
        if now.label != PASS:
            _lies(db, root, row, place, now)
            row["label"] = place
            return True
        state, detail, place = _into_pass_folder(project, row, known_pass)
        if state == PENDING:
            return False
    if row["reason"] in (ASKED, ASKED_AGAIN) and now.label == PASS and place in (None, PASS) and state != MISSING and detail != NAMESAKE:
        # Nothing was to be moved. The file is the copy, or its folder does not answer: then nothing is said of it.
        db.execute(f"delete from mes.live_copy_returns where {_ROW}" if row["reason"] == ASKED else
                   f"update mes.live_copy_returns set state='{MOVED}',settledAt=at,detail=null,recheck=0 where {_ROW}", _key(row))
        return False
    at, reported = datetime.now(timezone.utc).isoformat(), queued[0] == MISSING
    if state == MISSING and not row["published"]:
        # Stopped before the file was put there: a watch copies it now, a per-verdict copy never became visible.
        db.execute(f"delete from mes.live_copy_returns where {_ROW}", _key(row))
        db.execute("delete from mes.copy_files where run=? and pid=? and snapshot=? and published=0",
                   (row["run"], row["pid"], row["snapshot"]))
        return False
    if state == MISSING and now.quiet:
        body = db.execute("select body from mes.decisions where id=?", (f"{row['run']}-{row['pid']}",)).fetchone()
        now = replace(now, quiet=not (body and _rejected_since(body[0], pass_stops.Stops(project, settings or {}, db))))
    if state == MISSING and not reported and (now.label == PASS or now.quiet or row["label"] not in (None, PASS)):
        state = GONE
        # The list keeps a file that was taken as the pass it was, also while the project holds that pass: when a person
        # rejects the part later, or its picture elsewhere, the file is reported.
        if row["label"] != PASS and (now.label == PASS or row["label"] is not None):
            db.execute("delete from mes.copy_files where run=? and pid=? and snapshot=?",
                       (row["run"], row["pid"], row["snapshot"]))
    elif place is not None:
        _lies(db, root, row, place, now)
    if state == FOUND:
        state = MOVED
    if reported and state in (MISSING, FAILED):
        # Reported before: the report, its acknowledgement and its time stay as they are.
        db.execute(f"update mes.live_copy_returns set recheck=? where {_ROW}", (int(state == FAILED), *_key(row)))
        return False
    known = db.execute(f"select detail,recheck from mes.live_copy_returns where {_ROW}", _key(row)).fetchone() or (None, 0)
    # In a folder that is not the one the copy was put in nobody can say that it was taken. The part may have moved on all
    # the same, so whoever gets the notice of a missing copy gets it, once (``recheck`` 2).
    away = (state == FAILED and detail == OTHER_FOLDER and row["label"] == PASS != now.label and not row.get("out")
            and known[1] != 2)
    # What was acknowledged (``acknowledge``) is this state for this reason; a folder that says nothing now changes neither.
    unsaid = state == FAILED and place is None
    db.execute(f"""update mes.live_copy_returns set {",".join(
        f"{column}=case when state=?1 and (detail is ?3 or ?8) then {column} end" for column in ("ackBy", "ackAt", "ackNote"))},
        state=?1,settledAt=?2,detail=?3,target=?4,recheck=?9 where run=?5 and pid=?6 and publication=?7""",
               (state, at, detail, now.label, *_key(row), unsaid, 2 if state == FAILED and (away or known[1] == 2) else 0))
    if (state == MISSING or away) and row["upgrade"] != LISTED:
        _notify(db, project, row, at)
    if state == FAILED and known[0] != detail:   # once, not in every round
        logging.getLogger(__name__).warning("A copied file could not be moved to the folder of its verdict (%s)", detail)
    return False


def _lies(db, root, row, place, now):
    """The list and the receipt of the inspection say where the file lies."""
    _put(db, row, place, now)
    if root is not None and row["snapshot"]:
        exported(db, row["snapshot"], row["folder"], [(row["pid"], row["name"], place)])
    elif root is not None and db.execute("select 1 from main.sqlite_master where name='snapshots'").fetchone():
        run_columns(db)
        copied(db, row["pid"], place, row["name"])


def _there(project, folder, snapshot, stage, name, planned=(), photo=None):
    """Is what was planned in its folder? Asked in a thread of its own with a time limit, like a move. ``FOUND`` (for a
    watch's file with the verdict folder it lies in), ``MISSING``, or anything else: it cannot be told now. Of a
    per-verdict copy that never became visible the hidden folder ``stage`` goes with the files of the plan
    (``_clear_stage``); the detail ``STAGE``: something else lies in it, and it stays. ``photo``: the stored one of a watch's
    file."""
    def look():
        try:
            with _output(project, folder) as (_, output):
                if not snapshot:
                    place = _own_place(photo, output, name)
                    return (FOUND, None, place) if place else (MISSING, None, None)
                try:
                    os.stat(snapshot, dir_fd=output, follow_symlinks=False)
                    return FOUND, None, None
                except FileNotFoundError:
                    ours = stage and re.fullmatch(r"\.[0-9a-f]{32}", stage)
                    return MISSING, None if not ours or _clear_stage(output, stage, planned) else STAGE, None
        except ApiV2Error as exc:
            return FAILED, exc.code, None
        except OSError as exc:
            return FAILED, type(exc).__name__, None

    return _in_time(folder, look, MOVE_SECONDS)


def _clear_stage(output, stage, planned, seconds=MOVE_SECONDS / 2):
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


def _no_receipt(project, run, snapshot):
    """The per-verdict copy never became visible: the inspection keeps no receipt of it either (an earlier version
    wrote one there, and ``_copies`` would follow it)."""
    from . import inspection

    root = inspection.home(project) / run
    if root.is_symlink() or not store.run_file(root):
        return
    with inspection.connection(root) as db:
        receipts(db)
        db.execute("delete from main.export_copies where snapshot=?", (snapshot,))


def unfinished(project):
    """Publications that a stop left between their plan and their end: compare the plan with what is there. What is
    there is a copy like any other and goes to the folder of its record, what is not there was never one. A folder that
    cannot be reached is asked again. Returns how many are settled now."""
    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return 0
    with decision_records.connection(directory) as db:
        if not db.execute("select 1 from mes.copy_files where published=0 limit 1").fetchone():
            return 0
    # Whoever publishes holds the project lock from the plan to the end, so what is open now was left by a stop.
    with store.project_lock(project), decision_records.connection(directory) as db:
        rows = db.execute("""select run,snapshot,folder,stage,at,case when snapshot='' then pid end,min(name)
                             from mes.copy_files where published=0 group by 1,2,3,4,5,6""").fetchall()
    settled = 0
    for row in rows:
        try:
            settled += _unfinished(project, directory, *row)
        except Exception:
            # One inspection that cannot be read leaves its own copy open (``issues``) and stops no other.
            logging.getLogger(__name__).exception("An interrupted copy is compared later")
    return settled


def _unfinished(project, directory, run, snapshot, folder, stage, at, pid, name):
    """One such publication. False: its folder does not answer, and the retry asks again."""
    from . import inspection

    planned, root = [], inspection.home(project) / run
    if snapshot:
        with decision_records.connection(directory) as db:
            planned = [(label, one, root / str(photo)) for label, one, photo in db.execute(
                """select label,name,pid from mes.copy_files where run=? and snapshot=? and at=? and published=0
                   order by pid""", (run, snapshot, at)) if label in FOLDERS and plain(one)]
    state, detail, place = _there(project, folder, snapshot, stage, name, planned, root / str(pid))
    if state not in (FOUND, MISSING):
        return False
    mine = "run=? and snapshot=? and at=? and published=0 and (? is null or pid=?)"
    values = (run, snapshot, at, pid, pid)
    if state == MISSING and snapshot:
        _no_receipt(project, run, snapshot)
    if state == FOUND:
        try:
            _receipt_from_list(project, run, snapshot)
        except sqlite3.Error:   # the file follows its record all the same
            logging.getLogger(__name__).exception("The inspection could not be told where its copy was put")
    with store.project_lock(project), decision_records.connection(directory) as db:
        db.execute("begin immediate")
        if state == MISSING:
            if detail == STAGE:
                first = db.execute(f"select pid,photo from mes.copy_files where {mine} order by pid limit 1", values).fetchone()
                if first:
                    _stage_left(db, run, first[0], snapshot, stage, first[1], folder, at)
            db.execute(f"delete from mes.copy_files where {mine}", values)
            return True
        db.execute(f"update mes.copy_files set published=1, label=coalesce(?,label) where {mine}", (place, *values))
    compare(project, "c.run=? and c.snapshot=? and (? is null or c.pid=?)", (run, snapshot, pid, pid))
    return True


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
    cannot read them takes every pass out of the pass folder first."""
    from . import pass_stops, unstarted

    key, state = str(store.v2_dir(project)), _settings(project)
    with _guard:
        starting = key in _starting
        _starting.discard(key)
    if starting:
        done, listed = None, ()
        try:
            if state is None:
                pass_stops.settings_round(project, start=True)
                if unstarted.unlisted(project):
                    listed = list_receipts(project, {})
            else:   # not before: while a first start converts the settings they cannot be read, and no file may move for that
                listed = list_receipts(project, state)
            done = _compare(project, state, "1", again=state is not None, listed=listed)
        finally:
            if done is None or state is None:
                with _guard:
                    _starting.add(key)
        return done or 0
    began = time.monotonic()
    if began < _compare_at.get(key, 0):
        return 0
    queued = _compare(project, state, "c.depends=1")
    _compare_at[key] = time.monotonic() + 20 * (time.monotonic() - began)
    return queued or 0


def _carry_out(project, retry):
    """One pass over the project's queue, in the mover's thread and with no lock held during a move, but for the one
    rename into the pass folder."""
    from . import unstarted

    directory = store.v2_dir(project)
    if retry:
        for step in (unfinished, _compare_due):
            # (The moves that wait are tried again all the same.)
            with unstarted.logged(directory, f"The copied files could not be compared with their records ({step.__name__})"):
                step(project)
    states = (PENDING, FAILED) if retry else (PENDING,)
    marks = ",".join("?" * len(states))
    names = ("run", "pid", "name", "photo", "folder", "state", "reason", "snapshot", "label", "exact", "published", "actor",
             "upgrade", "earlier")
    with decision_records.connection(directory) as db:
        rows = [dict(zip(names, row)) for row in db.execute(f"""
                    select q.run,q.pid,q.name,q.photo,q.folder,q.state,q.reason,q.publication,c.label,c.exact,c.published,
                           q.actor,q.upgrade,c.earlier
                    from mes.live_copy_returns q left join mes.copy_files c
                      on c.run=q.run and c.pid=q.pid and c.snapshot=q.publication
                    where q.state in ({marks}) or q.state='{MISSING}' and q.recheck=1 order by q.at""", states)]
    for row in rows:
        # One inspection that cannot be read keeps its file on record and stops no other.
        with unstarted.logged(directory, f"A copied file was left in its queue ({row['run']}-{row['pid']})"):
            if row["published"] is None:   # queued by an earlier version, which kept no list
                known, exact = (True, True) if row["snapshot"] else _known_pass(project, row)
                row.update(label=PASS if known else None, exact=exact, published=1, earlier=int(not known))
            for _ in range(ROUNDS):
                if not _settle_file(project, row):
                    break
    return len(rows)


def _passes_of(project, retry, mine):
    """One project's queue at a time: a second pass over the same row would find the file already moved."""
    count = 0
    while True:
        try:
            count += _carry_out(project, retry)
        except BaseException:
            with _guard:
                if _passes.get(str(store.v2_dir(project))) is mine:
                    mine.update(running=None, again=False, retry=False)
            raise
        with _guard:
            if not mine["again"]:
                mine["running"] = None  # decided under the guard: a later caller starts a pass of its own
                return count
            retry, mine["again"], mine["retry"] = retry or mine["retry"], False, False


def settle(project, *, retry=False, wait=REQUEST_SECONDS, start=False, join=False):
    """Have the queued moves carried out and wait a moment for them. ``retry`` also tries again what
    could not be reached before; ``wait`` None waits for the whole pass (every move in it is bounded). ``start``: the
    whole list is compared with its records as well. A caller that holds the project lock does not wait: the mover
    needs it to record a move, and carries it out as soon as the lock is free. ``join``: such a caller, after it
    released the lock, waits for what is under way; without a limit of time also for a rename that is late.

    Returns how many copies the pass looked at, or 0 when it is still going on. The caller's thread never
    touches the folder, so a folder that does not answer costs a request at most ``wait``.

    The comparison of an upgrade (``backend/upgrade_comparison.py``) only queues: it can still end in the previous
    release, and a return does not reach an output folder outside the data. The first start carries the queue out. So does
    a replay on a restored copy (``backend/compare_readings.py``), whose queue is thrown away with the copy."""
    if os.environ.get("MODU_UPGRADE_COMPARISON"):
        return 0
    key = str(store.v2_dir(project))
    if getattr(store.project_lock(project), "_is_owned", bool)():
        wait = 0
    if retry:
        from . import second_check_raise
        second_check_raise.resume(project)   # queues what a change of the second check could not reach before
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
        # Another caller (the loop of a watch, which does not wait) can have taken the queue already: its pass is waited for.
        running = (_passes.get(key) or {}).get("running") if (join or not retry) and not waiting else None
    if running is not None:
        try:
            return running.result(timeout=wait)
        except Exception:
            return 0   # still going on, or left in its queue for the retry
    if not waiting and not retry:
        return 0
    if not (store.v2_dir(project) / decision_records.FILE).is_file():
        return 0
    with _guard:
        mine = _passes.setdefault(key, dict(running=None, again=False, retry=False))
        if mine["running"] is not None:
            # A pass is under way and may already have read the queue: it goes round once more.
            mine["again"], mine["retry"] = True, mine["retry"] or retry
            job = mine["running"]
        else:
            job = mine["running"] = _mover.submit(_passes_of, dict(project), retry, mine)
    try:
        return job.result(timeout=wait)
    except NotYet:
        return 0
    except Exception as exc:
        # The queue is on record. The follow-up loop and the next start carry it out.
        from . import unstarted

        unstarted.say(store.v2_dir(project), "Withdrawn passes are left in their queue for the retry", exc)
        return 0


def _known_pass(project, row):
    """Did the watch record that this copy went to the pass folder, and is the name the one it recorded?"""
    from . import inspection

    root = inspection.home(project) / row["run"]
    if root.is_symlink() or _damaged(project, root):
        return False, False
    with inspection.connection(root) as db:
        if "copiedLabel" not in {column[1] for column in db.execute("pragma table_info(snapshots)")}:
            return False, False
        found = db.execute("select copiedLabel,copiedName from snapshots where pid=?", (row["pid"],)).fetchone()
    known = bool(found and found[0] == inspection.LABEL["OK"])
    return known, bool(known and found[1] == row["name"])


def _notify(db, project, row, at):
    body = dict(type=ALERT, time=at, project=project["id"], runId=row["run"], photoId=row["pid"],
                name=row["photo"], folder=row["folder"], reason=row["reason"],
                message=(f"합격 판정을 거둔 사진 {row['photo']}의 사본이 합격 폴더에 없습니다. "
                         "이미 다음 공정으로 넘어갔을 수 있으니 해당 부품을 확인하십시오."))
    text = json.dumps(body, ensure_ascii=False)
    db.execute("insert into mes.outbox(body) select ? where exists(select 1 from mes.hook)", (text,))
    from . import alert_mail
    alert_mail.schema(db)
    alert_mail.enqueue(db, body)


def issues(project):
    """Copies that are not confirmed in the folder of their verdict, for the operation status.

    A pass that was taken back and whose copy was gone stays here until someone answerable for the project
    acknowledges it. A copy that could not be moved yet says where it lies (``place``, None: not known) and where it
    belongs (``target``), and why it waits (``reason``). So does one whose publication a stop left open and that could not
    be compared since. ``noted``: what a person has to look at in the output folder (``NOTED``), until it is acknowledged
    in the same way; ``path`` and ``taken`` name the files.
    ``settingsUnreadSince``: the files of every pass were moved to the review folder, because the settings are lost."""
    from . import pass_stops

    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return None
    left = (datetime.now(timezone.utc) - timedelta(seconds=LEFT_SECONDS)).isoformat()
    open_since = f"""from mes.copy_files c where c.published=0 and c.at<? and not exists(select 1 from mes.live_copy_returns q
                     where q.run=c.run and q.pid=c.pid and q.publication=c.snapshot and q.state in ('{PENDING}','{FAILED}'))"""
    with decision_records.connection(directory) as db:
        # A per-verdict copy's file is shown with the watch copies: it is a pass file that left or has to leave.
        # A waiting copy whose line was acknowledged (``acknowledge``) is still tried, and is shown again for another reason.
        shown = f"(ackAt is null or state='{FAILED}' and detail is not '{OTHER_FOLDER}')"
        counts = dict(db.execute(f"""select case when {shown} then state when state=? then 'acknowledged' else '' end,
                                     count(*) from mes.live_copy_returns group by 1""", (MISSING,)))
        interrupted = db.execute(f"select count(*) {open_since}", (left,)).fetchone()[0]
        waiting = counts.get(FAILED, 0) + counts.get(PENDING, 0) + interrupted
        unread = (pass_stops.unread_since(project)
                  if db.execute("select 1 from mes.copy_files where depends=1 limit 1").fetchone() else None)
        if not counts.get(MISSING) and not counts.get(NOTED) and not waiting and not unread:
            return None
        rows = db.execute(f"""select q.run,q.pid,q.photo,q.folder,q.state,q.at,q.target,c.label,q.detail,q.publication,
                                     q.name,c.name
                              from mes.live_copy_returns q
                              left join mes.copy_files c on c.run=q.run and c.pid=q.pid and c.snapshot=q.publication
                              where q.state in (?,?,?,?) and {shown}
                              union all select c.run,c.pid,c.photo,c.folder,'{PENDING}',c.at,c.label,null,null,c.snapshot,
                                               c.name,c.name {open_since}
                              order by 6 desc, 1, 2 limit ?""",
                          (MISSING, NOTED, FAILED, PENDING, left, SHOWN)).fetchall()
    return dict(missing=counts.get(MISSING, 0), waiting=waiting, noted=counts.get(NOTED, 0), moved=counts.get(MOVED, 0),
                acknowledged=counts.get("acknowledged", 0), settingsUnreadSince=unread,
                items=[dict(run=run, photoId=pid, name=photo, folder=folder,
                            state=state if state in (MISSING, NOTED) else "waiting", at=at,
                            **(dict(reason=ELSEWHERE, place=label or target, target=PASS) if detail == ELSEWHERE else
                               _noted(detail, snapshot, name, label, now) if state == NOTED else
                               dict(place=label, target=target, reason=detail) if state != MISSING else {}))
                       for run, pid, photo, folder, state, at, target, label, detail, snapshot, name, now in rows])


def _noted(detail, snapshot, name, label, now):
    """``name``: the one that was taken, or the hidden folder; ``now``: the name the file has."""
    if detail == STAGE:
        return dict(reason=STAGE, path=name)
    lies = "/".join(filter(None, (snapshot, label)))
    return dict(reason=detail, path=f"{lies}/{now}" if now else None, taken=f"{lies}/{name}")


def upgraded(project):
    """What an upgrade did with the pass copies an earlier version had made, for the operation status."""
    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return None
    with decision_records.connection(directory) as db:
        counts = dict(db.execute("select state,count(*) from mes.live_copy_returns where upgrade=1 group by state"))
        at = db.execute("select max(at) from mes.live_copy_returns where upgrade=1").fetchone()[0]
    if not counts:
        return None
    return dict(moved=counts.get(MOVED, 0), missing=counts.get(MISSING, 0),
                waiting=counts.get(FAILED, 0) + counts.get(PENDING, 0), at=at)


def acknowledge(db, items, note, actor):
    """In the ledger's write transaction. Returns the time recorded with the person's name and note.

    Only a copy recorded as gone, or one a person was asked to look at (``NOTED``), can be acknowledged. One that still
    waits to be moved can be in the pass folder, and no note makes that safe. One waits for ever, though: a copy that was
    put into another folder than the one connected now (``OTHER_FOLDER``: no file with its name is in the pass folder that is
    connected; one that lies there is ``NAMESAKE``, and has to be looked at first). Its note only takes the line off the
    list. The copy is still tried, and is moved out when its folder is back."""
    at = datetime.now(timezone.utc).isoformat()
    for run, pid in items:
        # The finding is about the part: it covers the watch copy and every per-verdict copy of the photo.
        changed = db.execute("""update mes.live_copy_returns set ackBy=?,ackAt=?,ackNote=?
                                where run=? and pid=? and (state in (?,?) or state=? and detail=?) and ackAt is null""",
                             (actor, at, note, run, pid, MISSING, NOTED, FAILED, OTHER_FOLDER)).rowcount
        if not changed:
            raise ApiV2Error(409, "pass_copy_changed",
                             "사본의 상태가 달라졌습니다. 화면을 새로 고친 뒤 다시 확인하십시오.")
    return at


def retry_waiting(project):
    """From the follow-up loop (carried.follow_up): try again the copies whose output folder could not be reached.

    A withdrawn pass that is still in the pass folder is a pass to whatever reads that folder, so the
    server does not wait for a restart or for the next decision to try again.
    """
    key = str(store.v2_dir(project))
    if time.monotonic() < _retry_at.get(key, 0):
        return 0
    _retry_at[key] = time.monotonic() + RETRY_SECONDS
    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return 0
    from . import pass_stops, second_check_raise

    if pass_stops.settings_round(project):
        _compare_at.pop(key, None)   # every pass file leaves the pass folder in this round, or can return to it
    second_check_raise.resume(project)   # settle below does it too; this one runs when the queue is empty
    with decision_records.connection(directory) as db:
        if not (key in _starting
                or db.execute("select 1 from mes.live_copy_returns where state in (?,?) limit 1", (PENDING, FAILED)).fetchone()
                or db.execute("select 1 from mes.copy_files where published=0 limit 1").fetchone()
                or db.execute("select 1 from mes.copy_files where depends=1 limit 1").fetchone()):
            return 0
    return settle(project, retry=True, wait=None)
