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

NO FILE OF A PERSON IS OVERWRITTEN, and nothing enters the pass folder without proof (``_move``):

- into the pass folder goes only the file the server wrote: its size, time, file number and SHA-256 are the ones on
  record (``copy_records``). Any other stays where it is and waits, with the reason. A pass that is missing from the
  pass folder is tolerable;
- out of it goes whatever has the name of the copy, also a file somebody changed: a defect must not be missed;
- no rename lands on a name that is taken. A file that has to leave the pass folder gets a free name then, and the status
  names both until somebody has looked at them (``NOTED``);
- nothing is moved in another folder that has the path of the registered one now (another drive): the copy waits.

A pass that is taken back while its file is no longer in the pass folder was taken by something downstream: the part
may have moved on, so that is recorded, shown in the operation status and sent as a notification. It stays shown until
the project's manager or an administrator acknowledges it with a note: the part itself has to be found, and that is a
person's finding. A file gone from another folder is recorded and nothing more; it is not made again.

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
SECOND_CHECK_PENDING = "second_check_pending"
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
    ``target``: the folder a file that could not be moved belongs in, for the person who reads the status. ``recheck``: a
    file reported as gone is looked for once more."""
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
        db.execute("alter table mes.copy_files add column earlier integer not null default 0")
    db.execute("create index if not exists mes.copy_files_pixels on copy_files(pixels) where pixels is not null")
    db.execute("create index if not exists mes.copy_files_depends on copy_files(run, pid) where depends=1")
    db.execute("create index if not exists mes.copy_files_open on copy_files(run, pid) where published=0")
    db.execute("""create view if not exists mes.export_copy_started as select run, snapshot, folder, min(at) as at
                  from copy_files where published=0 and snapshot!='' group by run, snapshot, folder""")


def run_columns(db):
    """A watch made before this record keeps its copies; their folder is looked up when it matters."""
    if "copiedLabel" not in {column[1] for column in db.execute("pragma main.table_info(snapshots)")}:
        db.execute("alter table main.snapshots add column copiedLabel text")
        db.execute("alter table main.snapshots add column copiedName text")


def copied(db, pid, label, name):
    """``label`` is the folder the copy went to, or "" when the original was gone and nothing was copied."""
    db.execute("update main.snapshots set copied=1,copiedLabel=?,copiedName=? where pid=?", (label, name, pid))


# ---------------------------------------------------------------- the stored list

def receipts(db):
    """Of the per-verdict copies. ``label``: the folder the file lies in; null in a row of an earlier version, which kept
    only the files it put into the pass folder, and not that one was moved."""
    db.execute("""create table if not exists main.export_copies(
        snapshot text not null, pid integer not null, folder text not null, name text not null, at text not null,
        label text, primary key(snapshot, pid))""")
    if "label" not in {column[1] for column in db.execute("pragma main.table_info(export_copies)")}:
        db.execute("alter table main.export_copies add column label text")


def exported(db, snapshot, folder, files):
    """In the inspection's own write transaction: where the files (``(photo, name of the copy, verdict folder)``) of a
    per-verdict copy lie."""
    receipts(db)
    at = datetime.now(timezone.utc).isoformat()
    db.executemany("""insert into main.export_copies(snapshot,pid,folder,name,at,label) values(?,?,?,?,?,?)
                      on conflict(snapshot,pid) do update set folder=excluded.folder,name=excluded.name,label=excluded.label""",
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


def left_by_a_stop(db, root, pid, output_fd):
    """Of a photo the watch has not recorded as copied: the ``(folder, name)`` of a copy that is there all the same,
    because the server stopped between the rename and its record. None: there is none."""
    found = _listed(db, "run=? and pid=? and snapshot=''", (root.name, pid))
    if not found or not plain(found[0]["name"]):
        return None
    places = _places(output_fd, found[0]["name"])
    return (places[0], found[0]["name"]) if places else None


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
    """``(photo, publication)`` of the files that the list has in the pass folder and their receipt in another one: the
    ledger is an older copy that was put back, or could not be written when the file was moved (``out_by_receipts``). Where
    such a file lies is looked up."""
    found = []
    for table, column, snapshot in (("snapshots", "copiedLabel", "''"), ("export_copies", "label", "r.snapshot")):
        if column in {row[1] for row in db.execute(f"pragma main.table_info({table})")}:
            found += db.execute(f"""select r.pid,{snapshot} from main.{table} r join mes.copy_files c
                                    on c.run=? and c.pid=r.pid and c.snapshot={snapshot}
                                    where c.label='{PASS}' and c.published=1 and r.{column} in ('{REJECT}','{REVIEW}')""",
                                (run,)).fetchall()
    return found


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
                    db.executemany("update mes.copy_files set label=null where run=? and pid=? and snapshot=?",
                                   ((root.name, *one) for one in apart))
        except Exception:   # one inspection that cannot be read stops no other
            logging.getLogger(__name__).exception("The copied files of an inspection could not be listed")
    return listed


def out_by_receipts(project):
    """In a round of the follow-up loop, for a project whose decision ledger cannot be read (``unstarted.ledger_lost``): the
    list is in that ledger, so its pass files leave the pass folder by what the receipts of its inspections name. The
    receipt says then where the file lies, and the comparison of the next start brings the file and the list together
    (``list_receipts``). What a receipt names and is not found, or cannot be moved now, is shown as lying in the pass folder
    (``left_by_receipts``) and tried again. A copy without a receipt that can be read (its inspection was deleted, or cannot
    be read either) is known to nobody; the message of the project sends a person to the folder.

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
                _, _, place = _sent(project, copy, known, None)
                if place == PASS:
                    _, _, place = _sent(project, copy, known, REVIEW)
                if place in (None, PASS):
                    left.append(dict(copy, at=before.get(_key(copy)) or datetime.now(timezone.utc).isoformat()))
                    continue
                with inspection.connection(root) as db:
                    if copy["snapshot"]:
                        exported(db, copy["snapshot"], copy["folder"], [(copy["pid"], copy["name"], place)])
                    else:
                        run_columns(db)
                        copied(db, copy["pid"], place, copy["name"])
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


def _queue(db, copy, now, reason, actor, *, upgrade=False, leaving=False, again=True, compared=False, listed=False,
           judged=False):
    """Queue one file unless it lies where its record belongs. ``again``: look once more for a file that was reported
    as gone (a folder that was empty because its drive was not there). ``compared``: the comparison of the list asks,
    and nobody decided anything: a move that waits already keeps who asked for it, why and when. ``listed``: the start
    has only just found the file by its receipt (``LISTED``)."""
    row = db.execute(f"select state from mes.live_copy_returns where {_ROW}", _key(copy)).fetchone()
    state = row[0] if row else None
    if copy["earlier"] and judged and state != MISSING:
        copy["earlier"] = 0
        _put(db, copy, copy["label"], now, published=copy["published"])
    # What an earlier version left outside the pass folder stays in its folder until somebody judges its photo, whatever
    # the settings make of its record meanwhile: only the pass folder has to be left.
    if copy["earlier"] and (now.label == PASS or copy["label"] not in (None, PASS)) and state not in (PENDING, FAILED):
        db.execute("update mes.copy_files set depends=? where run=? and pid=? and snapshot=?", (int(now.depends), *_key(copy)))
        return False   # an earlier version left it where it is; where its receipt does not say, it is looked for when the pass ends
    if leaving and (state not in (None, MOVED, NOTED) or copy["label"] not in (None, PASS) or now.label == PASS):
        return False
    if state not in (PENDING, FAILED) and copy["label"] == now.label and copy["published"]:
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
                 state=PENDING, reason=SECOND_CHECK_PENDING if now.why == SECOND_CHECK_PENDING else reason, actor=actor,
                 at=at, target=now.label, upgrade=LISTED if listed else int(upgrade and not copy["snapshot"]))
    changed = ",".join(f"{column}=excluded.{column}" for column in
                       ("name", "photo", "folder", "state", "reason", "actor", "at", "target"))
    db.execute(f"""insert into mes.live_copy_returns({','.join(facts)}) values({','.join('?' * len(facts))})
                   on conflict(run,pid,publication) do update set {changed}, settledAt=null, detail=null,
                   ackBy=null, ackAt=null, ackNote=null,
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
                int(bool(copy["earlier"]) and label != PASS)))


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
            if (copy["earlier"] and (now.label == PASS or copy["label"] not in (None, PASS))
                    and int(now.depends) == copy["depends"]):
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


def _rename(name, source, new, dest):
    """``name`` of the folder ``source`` becomes ``new`` in ``dest``. ``FileExistsError`` when that name is taken: never
    over another file, also not over one that appears at this moment. A volume that cannot promise the latter (some
    network drives) is asked just before."""
    if _renameat2 is not None:
        if not _renameat2(int(source), os.fsencode(name), int(dest), os.fsencode(new), _NOREPLACE):
            return
        code = ctypes.get_errno()
        if code not in (errno.EINVAL, errno.ENOSYS, errno.ENOTSUP):
            raise OSError(code, os.strerror(code), name)
    try:
        os.stat(new, dir_fd=dest, follow_symlinks=False)
    except FileNotFoundError:
        os.rename(name, new, src_dir_fd=source, dst_dir_fd=dest)
    else:
        raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), new)


_FILE_ONLY = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)


def _same_bytes(name, source, dest, other=None):
    """Do both folders hold the same bytes under this name (``other``: its name in ``dest``)? Whatever cannot be read is
    another file."""
    opened = []
    try:
        for folder, one in ((source, name), (dest, other or name)):
            opened.append(os.open(one, _FILE_ONLY, dir_fd=folder))
        one, other = (os.fstat(fd) for fd in opened)
        return (stat.S_ISREG(one.st_mode) and stat.S_ISREG(other.st_mode) and one.st_size == other.st_size
                and copy_records.digest(opened[0]) == copy_records.digest(opened[1]))
    except OSError:
        return False
    finally:
        for fd in opened:
            os.close(fd)


def _free_name(name, dest):
    path, limit = Path(name), os.fpathconf(dest, "PC_NAME_MAX")
    stem, end = path.stem, f" (보존 {uuid.uuid4().hex[:8]}){path.suffix}"
    while 0 <= limit < len(os.fsencode(stem + end)) and stem:
        stem = stem[:-1]
    return stem + end


def _give(name, source, dest, leave):
    """Put the file into ``dest``. Returns the name it has there, or "" where the same bytes have its name already: one of
    the two is enough, and the one that lay there stays. Taken by any other file: None and nothing is moved, or with
    ``leave`` (it is in the pass folder and has to go) a free name."""
    try:
        _rename(name, source, name, dest)
        return name
    except FileExistsError:
        if _same_bytes(name, source, dest):
            os.unlink(name, dir_fd=source)
            return ""
    for _ in range(5) if leave else ():
        try:
            _rename(name, source, free := _free_name(name, dest), dest)
            return free
        except FileExistsError:
            continue
    return None


def _into(parent, name, places, target):
    """Rename the file into its folder. A reject whose folder cannot be written leaves the pass folder all the same,
    for the review folder, and stays on record as not moved yet. No file is overwritten (``_give``): one that stays is
    ``TAKEN`` with the folder it lies in, one that left the pass folder under a free name is ``NOTED``.

    The fourth value says what was done: ``renamed`` [(path before, path now)], ``free`` the new name or None, ``made``
    the file number of the folder when this call made it."""
    from . import inspection

    failure, done = None, dict(renamed=[], free=None, made=None)
    for folder in ((target, REVIEW) if target == REJECT and PASS in places else (target,)):
        try:
            stays = None
            with inspection.child_directory(parent, folder) as dest:
                for place in places:
                    if place == folder:
                        continue
                    source = os.open(place, _DIRECTORY, dir_fd=parent)
                    try:
                        new = _give(name, source, dest, place == PASS and target != PASS)
                        if new is None:
                            stays = place
                            continue
                        if new:
                            done["renamed"].append((f"{place}/{name}", f"{folder}/{new}"))
                            done["free"] = new if new != name else done["free"]
                        _settled(dest)
                        _settled(source)
                    finally:
                        os.close(source)
                done["made"] = os.fstat(dest).st_ino if dest.made else None
            if folder != target:
                return FAILED, getattr(failure, "code", None) or type(failure).__name__, folder, done
            if done["free"]:
                return NOTED, TAKEN, folder, done
            return (FAILED, TAKEN, stays, done) if stays else (MOVED, None, folder, done)
        except (OSError, ApiV2Error) as exc:
            failure = failure or exc
    raise failure


def _proof(parent, place, name, written):
    """``os.stat_result`` of this file when it is, byte for byte, one of ``written`` (``copy_records.Written``), compared as
    ``inspection_retention`` compares before it deletes. None: it is not, or that cannot be read."""
    try:
        folder = os.open(place, _DIRECTORY, dir_fd=parent)
        try:
            fd = os.open(name, _FILE_ONLY, dir_fd=folder)
        finally:
            os.close(folder)
        try:
            before = os.fstat(fd)
            for item in written:
                if item.looks_like(before) and copy_records.digest(fd) == item.sha256 and _unchanged(before, os.fstat(fd)):
                    return before
            return None
        finally:
            os.close(fd)
    except OSError:
        return None


def _unchanged(before, now):
    return before is not None and all(getattr(before, key) == getattr(now, key) for key in
                                      ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns"))


def _other_folder(output, records, proved):
    """Is this another folder than the one the copy was written to, with the same path? The file number and the device
    say so. A network drive can get a new device number each time it is connected: there the file itself is the proof
    (``proved``). Nothing is known of a copy without a record."""
    root = os.fstat(output)
    same = [device for _, number, device in records if number == root.st_ino]
    return bool(records) and not (any(device in (None, root.st_dev) for device in same) or same and proved())


def _record_move(done, *told):
    try:
        copy_records.moved(*told)
    finally:
        done()


def _data(project):
    return Path(project["project_dir"]).resolve().parent.parent


def _tell_record(project, output, within, name, renamed=(), found=None, made=None, done=None):
    """The record of the copy (``copy_records``) follows the file, or its period would never remove it. ``renamed``: (path
    before, path now) of what was moved, below ``within``. ``found``: the folder the file belongs in and lies in already,
    where an attempt that was cut short may have put it without saying so. ``made``: (path, file number) of the folder
    the move made inside a per-verdict copy; it is the server's own and goes with its last file. ``done``: what
    ``copy_records.moving`` returned before the rename. Not waited for, and never an error of the move."""
    paths = [(within + before, within + now) for before, now in renamed]
    lies = [(f"{within}{other}/{name}", f"{within}{found}/{name}") for other in FOLDERS if other != found] if found else []
    done = done or copy_records.moving(output, [before for before, _ in lies])
    try:
        _recorder.submit(_record_move, done, _data(project), str(output), paths, lies, [made] if made else [])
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
    and the rules at the top of this file are kept here: proof for the pass folder, no name that is taken, no other
    folder at the same path. ``row["renamed"]``: the free name the file got (``_sent`` keeps it). ``row["proof"]``: with
    ``row["prove"]`` a look also compares the file with its record, before the locks are taken; under them only a file
    that changed since is read again.

    ``row["exact"]`` False: the name is not the one the watch stored (an earlier version, or a stored name
    that could not be used), so the folder's own shortening of a long name is worked out again."""
    from . import inspection

    name, target = row["name"], row.get("target")
    if not plain(name) or row.get("snapshot") and not plain(row["snapshot"]):
        return FAILED, "invalid_name", None
    try:
        with _output(project, row["folder"]) as (registered, output):
            fd, within = output, ""
            if row.get("snapshot"):
                # A per-verdict copy: its own verdict folders inside the folder named with its time.
                try:
                    fd = os.open(row["snapshot"], _DIRECTORY, dir_fd=output)
                except FileNotFoundError:
                    return MISSING, "copy_folder_gone", None
                within = row["snapshot"] + "/"
            try:
                name = row["name"] = _name_there(fd, row, row.get("exact", known_pass))
                places = _places(fd, name, target)
                if not places:
                    return MISSING, "not_in_any_folder", None
                records = copy_records.written_to(_data(project), registered, [f"{within}{one}/{name}" for one in FOLDERS])
                written = [item for item, _, _ in records]

                def proved():
                    return any(_proof(fd, place, name, written) for place in places)

                there = places == [target] or target is None and places[0] == PASS   # None: asked for a record that passes
                if there or target is not None:
                    if _other_folder(output, records, proved):
                        if not there:
                            return FAILED, OTHER_FOLDER, places[0]
                    elif there:
                        _tell_record(project, registered, within, name, found=places[0])
                if target is None:
                    if row.get("prove") and places[0] != PASS:
                        row["proof"] = _proof(fd, places[0], name, written)
                    return FOUND, None, places[0]
                if there:
                    # It never left, or an earlier attempt moved it and stopped before saying so.
                    return MOVED, "already_there", target
                if target == PASS:
                    source = next((place for place in places if place != PASS and (
                        _still(fd, place, name, row.get("proof")) or _proof(fd, place, name, written))), None)
                    if source is None or PASS in places:
                        return ((MOVED, "already_there", PASS) if source is None and PASS in places else
                                (FAILED, NO_PROOF, places[0]) if source is None else (FAILED, TAKEN, source))
                    places = [source]
                if row.get("given_up") is not None and row["given_up"].is_set():
                    return FAILED, "timeout", None   # the locks this rename needs are not held any more
                return _moved(project, row, registered, fd, within, name, places, target)
            finally:
                if fd != output:
                    os.close(fd)
    except ApiV2Error as exc:
        return FAILED, exc.code, None
    except OSError as exc:
        return FAILED, type(exc).__name__, None


def _still(parent, place, name, proof):
    try:
        return proof is not None and _unchanged(proof, os.stat(f"{place}/{name}", dir_fd=parent, follow_symlinks=False))
    except OSError:
        return False


def _moved(project, row, registered, fd, within, name, places, target):
    """The rename of ``_move``, and what the record of the copy is told of it."""
    told = copy_records.moving(registered, [f"{within}{place}/{name}" for place in places])
    try:
        state, detail, folder, done = _into(fd, name, places, target)
    except BaseException:
        told()
        raise
    _tell_record(project, registered, within, name, done["renamed"], done=told,
                 made=(within + folder, done["made"]) if within and done["made"] and done["renamed"] else None)
    if done["free"]:
        row["renamed"] = done["free"]
        logging.getLogger(__name__).warning(
            "A copied file left the pass folder under another name, because its own was taken: %s/%s%s/%s is now %s%s/%s",
            registered, within, PASS, name, within, folder, done["free"])
    return state, detail, folder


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


def _bounded(project, row, known_pass, seconds=None):
    return _in_time(row["folder"], lambda: _move(project, row, known_pass), MOVE_SECONDS if seconds is None else seconds)


def _sent(project, row, known_pass, target, *, prove=False, move=_bounded):
    """``_move`` of the file of ``row`` to ``target``. It works on a copy of the row, which a folder that answers late can
    still write to, and what counts later is kept: a new name and the proof."""
    asked = {**row, "target": target, "prove": prove}
    moved = move(project, asked, known_pass)
    if asked.get("renamed"):
        row.update(name=asked["renamed"], exact=True)
    row["proof"] = asked.get("proof")
    return moved


def _into_pass_folder(project, row, known_pass):
    """The one rename that is made with the locks held, and for no longer than ``LOCKED_SECONDS``. One that lands after
    that asks for the verdict again by itself (JR12): a person may have rejected the part meanwhile, and could not move
    the file while the folder did not answer."""
    given_up = threading.Event()
    target = {**row, "target": PASS, "given_up": given_up}
    return _in_time(row["folder"], lambda: _move(project, target, known_pass), LOCKED_SECONDS, given_up,
                    lambda moved: _landed_late(project, dict(row), moved, known_pass))


def _landed_late(project, row, moved, known_pass):
    """In the thread of that rename. The file leaves the pass folder at once when its record is no pass; what else could
    not be moved while the folder did not answer is tried again now."""
    try:
        for _ in range(ROUNDS if moved[2] == PASS else 0):
            with _open(project, row["run"], write=True) as (db, root):
                if not _record(project, db, root, row, moved, known_pass):
                    break
                now = _standing(project, db, root, _settings(project), row["run"], row["pid"])
            moved = _sent(project, row, known_pass, None if now.label == PASS else now.label, prove=now.label == PASS,
                          move=_move)
    except Exception:
        logging.getLogger(__name__).exception("A copied file was left in its queue")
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
    moved = _sent(project, row, known_pass, None if now.label == PASS else now.label, prove=now.label == PASS)
    if moved[0] == PENDING:
        return False
    with _open(project, row["run"], write=True, listed=listed) as (db, root):
        return _record(project, db, root, row, moved, known_pass)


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
    if row["earlier"] and now.label == PASS and place not in (None, PASS):
        # It passes again before the file was moved: an earlier version left it there, and nobody judged its photo since.
        _lies(db, root, row, place, now)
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
    known = db.execute(f"select detail from mes.live_copy_returns where {_ROW}", _key(row)).fetchone()
    db.execute(f"update mes.live_copy_returns set state=?,settledAt=?,detail=?,target=?,recheck=0 where {_ROW}",
               (state, at, detail, now.label, *_key(row)))
    if state == MISSING and row["upgrade"] != LISTED:
        _notify(db, project, row, at)
    if state == FAILED and known != (detail,):   # once, not in every round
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


def _there(project, folder, snapshot, stage, name, planned=()):
    """Is what was planned in its folder? Asked in a thread of its own with a time limit, like a move. ``FOUND`` (for a
    watch's file with the verdict folder it lies in), ``MISSING``, or anything else: it cannot be told now. Of a
    per-verdict copy that never became visible the hidden folder ``stage`` goes with the files of the plan
    (``_clear_stage``); the detail ``STAGE``: something else lies in it, and it stays."""
    def look():
        try:
            with _output(project, folder) as (_, output):
                if not snapshot:
                    places = _places(output, name) if plain(name) else []
                    return (FOUND, None, places[0]) if places else (MISSING, None, None)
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


def _clear_stage(output, stage, planned):
    """Take away what the server had prepared: the ``planned`` files ``(verdict folder, name, stored photo)`` whose bytes
    are those of their photo, and the folders that are empty then. Is the whole folder gone? Anything else is somebody's.
    What takes longer than half the time of a move goes on in the next round."""
    end = time.monotonic() + MOVE_SECONDS / 2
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
                    if _photo_bytes(photo, name, source):
                        os.unlink(name, dir_fd=source)
            finally:
                os.close(source)
            _remove_empty(label, folder)
    finally:
        os.close(folder)
    return _remove_empty(stage, output)


def _photo_bytes(photo, name, folder):
    """Is this file the copy of the stored photo?"""
    try:
        parent = os.open(photo.parent, _DIRECTORY)
    except OSError:
        return False
    try:
        return _same_bytes(name, folder, parent, photo.name)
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
    state, detail, place = _there(project, folder, snapshot, stage, name, planned)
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
            if detail == STAGE:   # one row for the folder, with the first photo of the copy it was made for
                db.execute(f"""insert or replace into mes.live_copy_returns(run,pid,publication,name,photo,folder,state,
                                                                           actor,at,settledAt,detail,snapshot)
                               select run,pid,snapshot,stage,photo,folder,'{NOTED}','server',at,?,'{STAGE}',snapshot
                               from mes.copy_files where {mine} order by pid limit 1""",
                           (datetime.now(timezone.utc).isoformat(), *values))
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
        running = (_passes.get(key) or {}).get("running") if join and not waiting else None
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
        counts = dict(db.execute("""select case when ackAt is null then state when state=? then 'acknowledged' else '' end,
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
                              where (q.state in (?,?) and q.ackAt is null) or q.state in (?,?)
                              union all select c.run,c.pid,c.photo,c.folder,'{PENDING}',c.at,c.label,null,null,c.snapshot,
                                               c.name,c.name {open_since}
                              order by 6 desc, 1, 2 limit ?""",
                          (MISSING, NOTED, FAILED, PENDING, left, SHOWN)).fetchall()
    return dict(missing=counts.get(MISSING, 0), waiting=waiting, noted=counts.get(NOTED, 0), moved=counts.get(MOVED, 0),
                acknowledged=counts.get("acknowledged", 0), settingsUnreadSince=unread,
                items=[dict(run=run, photoId=pid, name=photo, folder=folder,
                            state=state if state in (MISSING, NOTED) else "waiting", at=at,
                            **(_noted(detail, snapshot, name, label, now) if state == NOTED else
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
    waits to be moved can be in the pass folder, and no note makes that safe."""
    at = datetime.now(timezone.utc).isoformat()
    for run, pid in items:
        # The finding is about the part: it covers the watch copy and every per-verdict copy of the photo.
        changed = db.execute("""update mes.live_copy_returns set ackBy=?,ackAt=?,ackNote=?
                                where run=? and pid=? and state in (?,?) and ackAt is null""",
                             (actor, at, note, run, pid, MISSING, NOTED)).rowcount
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
