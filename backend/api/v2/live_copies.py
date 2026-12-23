"""The copies a folder watch sorts by verdict, after a pass is taken back.

A watch copies each photo once, into the folder of its verdict at that moment. Whatever reads the pass
folder treats every file there as a pass. When the pass is later taken back (a person rejects it, the
decision it repeated changes, two people disagree) the copy therefore leaves the pass folder in the same
operation and goes to the review folder, and the project keeps a record of it. A copy that is no longer
in the pass folder was taken by something downstream: the part may already have moved on, so that is
recorded, shown in the operation status and sent as a notification. It stays shown until the project's
manager or an administrator acknowledges it with a note: the part itself has to be found, and that is
a person's finding.

An upgrade step that returns stored passes to review does the same for the copies an earlier version
made, in the step that holds them, and counts them separately for the operation status.

A per-verdict copy of a finished inspection (``inspection.sorted_copy``) is an export of that moment, in a folder
named with its time. Its files in the pass folder are recorded with the copy (``main.export_copies`` in the run),
and they follow their record the same way: when the pass is taken back the file goes from that copy's pass folder
to its review folder, or is reported as gone. Such a removal is one more row of ``mes.live_copy_returns``, whose
publication is the name of that folder (``snapshot``), so everything below holds for it as well.

The decision's transaction only records the intent. The folder itself is touched by a mover thread,
never by the request and never under the project lock, and every move has a time limit: an output folder
that stops answering (a network drive) delays only its own copies, which stay on record as waiting, are
shown in the operation status and are tried again. It cannot hold up a decision or the alert delivery.

The registration of an output folder can be released, before the pass is taken back or after. The server may
not open the folder then, so the copy stays in the pass folder until a person takes it out. The record says so
(``RELEASED``), names the folder and the file, and stays shown until someone answerable for the project records
that the copy was removed. Registering the same folder again lets the server take the copy out itself.

The watch writes down that it is about to publish a pass (``plan``: the copy's name, the registration and the
identities of the output folder and of its pass folder) before the file appears in the pass folder, and the receipt
after it. The verdict is asked in the transaction that writes the plan: a decision is stored before it, and nothing
is published, or after it, and finds the plan. Every publication has an identity of its own (the name it was staged
under), and a removal belongs to one publication: a photo can be published and withdrawn more than once.

What cannot be told is not done, not gone and not nothing to do; it stays on record and a person sees it:

- A copy is looked for in the folder it was put in, never in whatever has that folder's name or path now. While
  another folder is connected in its place the copy waits and nobody can record it as dealt with (``PLACE_CHANGED``).
  When an earlier version recorded too little to ever decide it, a person looks (``PLACE_UNKNOWN``).
- An error of the publishing rename says nothing about the file. The files are compared, and a plan with neither a
  staged file nor a file in the pass folder may have been published and taken by the next process: that photo is
  neither receipted nor copied again (``UNCLEAR``).
- A move is on record when the drive has it. Only a file system that cannot flush a folder is passed over.
"""
from __future__ import annotations

import errno
import json
import logging
import os
import sqlite3
import stat
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, TimeoutError as NotYet
from contextlib import nullcontext
from datetime import datetime, timezone
from hashlib import file_digest, sha256
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from . import decision_records, store
from .errors import ApiV2Error

ALERT = "pass_copy_missing"
SECOND_CHECK_PENDING = "second_check_pending"
UPGRADE_INPUT, UPGRADE_MODEL = "upgrade_input_unusable", "upgrade_model_inputs"
PENDING, MOVED, MISSING, FAILED = "pending", "moved", "missing", "failed"
# The photo is a pass. Its copy was about to be published, and neither the staged file nor the copy is there now.
UNCLEAR = "unclear"
# The pass folder itself was not there: perhaps the share was away and will be back with the copy still in it. The
# part is reported as missing at once, and the copy is looked for again.
NO_PASS_FOLDER = "pass_folder_missing"
# The state is FAILED: the copy is taken to be in the pass folder still. Nobody but a person can take it out.
RELEASED = "folder_released"
# The state is FAILED: the folder connected now is not the one the copy was put in, or cannot be shown to be. The copy
# may be in the original pass folder still.
PLACE_CHANGED = "output_changed"
# The state is FAILED: an earlier version recorded too little to say whether this is the folder the copy was put in. No
# later attempt can decide it: a person looks into the original folder.
PLACE_UNKNOWN = "output_unconfirmed"
_BY_HAND = (RELEASED, PLACE_UNKNOWN)  # FAILED, and off the screen when a person states that the copy was taken out
_CANNOT_FLUSH = {errno.EINVAL, errno.ENOTSUP, errno.EOPNOTSUPP, errno.ENOSYS}
_OFF = ".withdrawn"  # added to the name of a staged copy that may not be published any more
SHOWN = 20
RETRY_SECONDS = 60
REQUEST_SECONDS = .75  # how long a request waits for its copy to leave the pass folder before answering
START_SECONDS = 5      # the same when a project is first used after a start
MOVE_SECONDS = 20      # a folder that takes longer than this is not answering; the move is tried again later
_retry_at = {}
_guard = threading.Lock()
_waiting = set()
_mover = ThreadPoolExecutor(max_workers=4, thread_name_prefix="pass-copy")
_passes = {}  # project store -> the pass over its queue that is running, and whether to go round again
_stuck = {}   # output folder -> the thread still inside a move that did not come back in time


def plain(name):
    """A copy's name is one file name inside the verdict folder, never a path."""
    return bool(isinstance(name, str) and name and name not in (".", "..") and "\0" not in name
                and "/" not in name and "\\" not in name and Path(name).name == name)


def _table(db):
    db.execute("""create table if not exists mes.live_copy_returns(
        run text not null, pid integer not null, publication text not null default '', name text not null, photo text,
        folder text not null, state text not null, reason text, actor text, at text not null, settledAt text,
        detail text, upgrade integer not null default 0, ackBy text, ackAt text, ackNote text, place text,
        registration text, output text, passFolder text, known integer, stage text, snapshot text,
        primary key(run, pid, publication))""")


def _columns(db):
    return [column[1] for column in db.execute("pragma mes.table_info(live_copy_returns)")]


def _per_publication(db):
    """A store made when a photo had one removal: the same rows, in a table whose key names the publication as well.
    An earlier version named none (the empty text), and a plan it left is the publication itself."""
    own = not db.in_transaction
    if own:
        db.execute("begin immediate")
    try:
        names = _columns(db)
        if "publication" not in names:  # another connection may have been first
            kept = ",".join(names)
            db.execute("alter table mes.live_copy_returns rename to live_copy_returns_by_photo")
            db.execute("drop index if exists mes.live_copy_state")
            _table(db)
            db.execute(f"insert into mes.live_copy_returns({kept},publication) "
                       f"select {kept},coalesce(stage,'') from mes.live_copy_returns_by_photo")
            db.execute("drop table mes.live_copy_returns_by_photo")
    except BaseException:
        if own:
            db.execute("rollback")
        raise
    if own:
        db.execute("commit")


def _add_column(db, table, column):
    try:
        db.execute(f"alter table {table} add column {column}")
    except sqlite3.OperationalError as exc:
        if "duplicate column" not in str(exc):  # another connection added it first
            raise


def schema(db):
    _table(db)
    # A store made before the upgrade count, the acknowledgement, the released folder's path and the copy's own
    # place (registration, output and pass folder, recorded as a pass, staged name while not known to be published,
    # folder of a per-verdict copy).
    present = _columns(db)
    for column in ("upgrade integer not null default 0", "ackBy text", "ackAt text", "ackNote text", "place text",
                   "registration text", "output text", "known integer", "stage text", "passFolder text",
                   "snapshot text"):
        if column.split()[0] not in present:
            _add_column(db, "mes.live_copy_returns", column)
    if "publication" not in present:
        _per_publication(db)
    db.execute("create index if not exists mes.live_copy_state on live_copy_returns(state, at)")


_RECEIPT = ("copiedLabel", "copiedName", "copiedStage", "copiedFolder", "copiedOutput", "copiedPassFolder",
            "copiedPublication")


def _receipt_columns(db):
    return {column[1] for column in db.execute("pragma main.table_info(snapshots)")}


EXPORTS = """create table if not exists main.export_copies(
    snapshot text not null, pid integer not null, folder text not null, name text not null, at text not null,
    registration text, output text, passFolder text, primary key(snapshot, pid))"""


def _export_columns(db):
    return {column[1] for column in db.execute("pragma main.table_info(export_copies)")}


def exported(db, snapshot, folder, files, *, registration=None, output=None, pass_folder=None):
    """About to publish a per-verdict copy: the files it puts in the pass folder, committed before they appear, and
    what identifies that folder (as in ``plan``)."""
    db.execute(EXPORTS)
    present = _export_columns(db)
    for column in ("registration", "output", "passFolder"):
        if column not in present:
            db.execute(f"alter table main.export_copies add column {column} text")
    at = datetime.now(timezone.utc).isoformat()
    db.executemany("insert or replace into main.export_copies(snapshot,pid,folder,name,at,registration,output,passFolder) "
                   "values(?,?,?,?,?,?,?,?)",
                   ((snapshot, pid, folder, name, at, registration, output, pass_folder) for pid, name in files))


def never_exported(db, output_fd, snapshot):
    """After an error of the publication: its record goes when the folder is certainly not there. What cannot be told
    stays on record, and a removal looks for the files."""
    if not _export_columns(db):
        return
    try:
        there = _entry(output_fd, snapshot) is not None
    except OSError:
        there = True
    if not there:
        db.execute("delete from main.export_copies where snapshot=?", (snapshot,))


def exports_in_pass_folder(project, db, run):
    """Photo -> how many files of per-verdict copies may be in the pass folder of their copy now (see
    ``in_pass_folder``). ``db``: the run's open database."""
    if not db.execute("select 1 from main.sqlite_master where name='export_copies'").fetchone():
        return {}
    there = {(pid, snapshot) for pid, snapshot in db.execute("select pid,snapshot from main.export_copies")}
    return dict(Counter(pid for pid, _ in there - _left(project, run))) if there else {}


def run_columns(db):
    """A watch made before this record keeps its copies; their folder is looked up when it matters."""
    present = _receipt_columns(db)
    for column in _RECEIPT:
        if column not in present:
            _add_column(db, "main.snapshots", f"{column} text")


def identity(fd):
    """The folder itself, whatever is mounted at its path later. The inode alone is not enough: the top folders of
    two file systems can have the same one."""
    opened = os.fstat(fd)
    return f"{opened.st_dev}:{opened.st_ino}"


def plan(db, pid, name, stage, registration, output, pass_folder):
    """About to publish ``stage`` as ``name`` in the pass folder. To be committed before the file appears there."""
    from . import inspection

    db.execute("""update main.snapshots set copiedLabel=?,copiedName=?,copiedStage=?,copiedFolder=?,copiedOutput=?,
                  copiedPassFolder=?,copiedPublication=? where pid=?""",
               (inspection.LABEL["OK"], name, stage, registration, output, pass_folder, stage, pid))


def planned(db, pid):
    """The staged name of a copy that was about to be published and has no receipt."""
    row = db.execute("select copiedStage from main.snapshots where pid=? and copied=0", (pid,)).fetchone()
    return row and row[0]


def unplan(db, pid, stage):
    """The copy under this plan is dealt with, or never reached the pass folder and never will: the photo is sorted
    (again)."""
    db.execute("""update main.snapshots set copied=0,copiedLabel=null,copiedName=null,copiedStage=null,copiedFolder=null,
                  copiedOutput=null,copiedPassFolder=null,copiedPublication=null where pid=? and copiedStage=?""",
               (pid, stage))


def never_published(db, root, pid, stage):
    """``unplan`` for the watch, with the ledger attached, for a staged file that is still there: what is on record
    about that publication has no object."""
    unplan(db, pid, stage)
    db.execute("delete from mes.live_copy_returns where run=? and pid=? and publication=?", (root.name, pid, stage))


def was_published(db, root, pid, stage):
    """The plan was carried out, or may have been, and the photo is no pass any more: that copy's removal is on record
    by itself now, and the photo is sorted again."""
    db.execute("update mes.live_copy_returns set stage=null where run=? and pid=? and publication=?",
               (root.name, pid, stage))
    unplan(db, pid, stage)


def call_off(output_fd, stage):
    """Take a staged copy away so that it can never be published. False: there is none, so it was published.

    Publishing is a rename of the same file, so exactly one of the two happens, also across a stop."""
    for name in (stage, stage + _OFF):
        try:
            os.rename(name, stage + _OFF, src_dir_fd=output_fd, dst_dir_fd=output_fd)
            return True
        except FileNotFoundError:
            continue
    return False


def discard(output_fd, stage):
    """After the plan was taken back: the staged copy is of no more use."""
    for name in (stage, stage + _OFF):
        try:
            os.unlink(name, dir_fd=output_fd)
        except FileNotFoundError:
            pass


def copied(db, pid, label, name):
    """``label`` is the folder the copy went to, or "" when the original was gone and nothing was copied."""
    db.execute("update main.snapshots set copied=1,copiedLabel=?,copiedName=?,copiedStage=null where pid=?", (label, name, pid))


def _project_lock(project):
    return store.project_lock(project) if project is not None else nullcontext()


def record_copy(project, db, root, pid, label, name, verdict):
    """The copy is on record, or its removal is, in one transaction with a last look at the verdict: the pass may
    have been taken back, or stopped, since. ``verdict``: as in ``StagedCopy.publish``."""
    from . import inspection

    if project is None or label != inspection.LABEL["OK"]:
        copied(db, pid, label, name)
        db.commit()
        return
    with _project_lock(project):
        _begin(project, db, root)
        copied(db, pid, label, name)
        queued = take_back(project, db, root, pid, "changed_before_copy", stopped=verdict() != label)
        db.commit()
    if queued:
        settle(project)


def _begin(project, db, root):
    if db.in_transaction:
        db.commit()  # the caller's own writes, which every copy commits; what follows is this copy's alone
    if project is None:
        db.execute("begin immediate")
    else:
        decision_records.begin_run_write(db, root)


def _drop_plan(project, db, root, pid, stage):
    _begin(project, db, root)
    if project is None:
        unplan(db, pid, stage)
    else:
        never_published(db, root, pid, stage)
    db.commit()


STAGED, PUBLISHED = "staged", "published"


def _outcome(root, pid, output_fd, stage, name):
    """What became of a publication, from the files alone. None: neither can be said."""
    from . import inspection

    if _same_file(output_fd, inspection.LABEL["OK"], name, _digests(root, pid)):
        return PUBLISHED
    try:
        if _entry(output_fd, stage) or _entry(output_fd, stage + _OFF):
            return STAGED
    except OSError:
        pass
    return None


def _cannot_tell(project, db, root, pid, stage):
    """In the run's write transaction: a person is to see that this photo's copy may or may not have been published.
    What is on record about the publication already says more, and stays."""
    if project is None:
        return  # no ledger to say it in; the plan stays
    row = db.execute("select p.name,s.copiedName,s.copiedFolder,s.copiedOutput,s.copiedPassFolder from main.photos p "
                     "join main.snapshots s on s.pid=p.id where p.id=? and s.copiedStage=?", (pid, stage)).fetchone()
    folder = (json.loads(db.execute("select spec from main.run").fetchone()[0]).get("watch") or {}).get("copyTo")
    if row is None or not folder:
        return
    photo, name, registration, output, pass_folder = row
    try:
        place = _whereabouts(project, dict(run=root.name, folder=folder, registration=registration))["output"]
    except (ApiV2Error, OSError, sqlite3.Error):
        place = None
    db.execute("""insert or ignore into mes.live_copy_returns(run,pid,publication,name,photo,folder,state,reason,actor,at,
                  registration,output,passFolder,known,stage,place) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
               (root.name, pid, stage, name, photo, folder, UNCLEAR, "publication_unclear", None,
                datetime.now(timezone.utc).isoformat(), registration, output, pass_folder, 1, stage, place))


def finish_earlier_attempt(project, db, root, pid, name, output_fd, verdict):
    """An earlier attempt may have stopped between the plan and the receipt. The files say how far it came.
    True: there is nothing more to do for this photo. False: it is to be sorted (again). ``verdict``: as in
    ``StagedCopy.publish``; a pass that may not be handed out now does not stay in the pass folder."""
    from . import inspection

    stage = planned(db, pid)
    if not stage:
        return False
    if call_off(output_fd, stage):
        _drop_plan(project, db, root, pid, stage)
        discard(output_fd, stage)
        return False
    published = _outcome(root, pid, output_fd, stage, name) == PUBLISHED
    if published:
        with inspection.child_directory(output_fd, inspection.LABEL["OK"]) as folder:
            _flush(folder)
    with _project_lock(project):
        _begin(project, db, root)
        withdrawn = verdict() != inspection.LABEL["OK"]
        if withdrawn:
            if project is not None:
                take_back(project, db, root, pid, "changed_before_copy", stopped=True)
                was_published(db, root, pid, stage)
            else:
                unplan(db, pid, stage)
        else:
            _settle_plan(project, db, root, pid, stage, name, published)
        db.commit()
    if withdrawn and project is not None:
        settle(project)
    return not withdrawn


def _settle_plan(project, db, root, pid, stage, name, published):
    """In the run's write transaction: the photo is a pass, and its staged copy is gone."""
    from . import inspection

    if project is not None:
        known = db.execute("select state from mes.live_copy_returns where run=? and pid=? and publication=?",
                           (root.name, pid, stage)).fetchone()
        published = published or bool(known and known[0] in (MOVED, MISSING))  # and its removal dealt with
    if published:
        copied(db, pid, inspection.LABEL["OK"], name)
        if project is not None:
            db.execute("delete from mes.live_copy_returns where run=? and pid=? and publication=? and state=? "
                       "and ackAt is null", (root.name, pid, stage, UNCLEAR))
    else:
        # Copied again it could reach the next process twice, and receipted it would be a copy nobody saw. The plan
        # stays beside the mark that the watch is done with this photo.
        db.execute("update main.snapshots set copied=1 where pid=? and copiedStage=?", (pid, stage))
        _cannot_tell(project, db, root, pid, stage)


class StagedCopy:
    """One copy on its way into a verdict folder, staged outside of all of them under ``stage``.

    A pass is written down (``plan``) before its file appears in the pass folder, so a stop anywhere in between leaves
    no pass nobody knows of. A copy that is known not to be published leaves neither a plan nor a staged file behind.

    ``publish`` is called with the project lock held. What waits for the drive is done without it: ``flush`` before,
    ``confirm`` after. A drive that takes its time does not hold up a decision."""

    def __init__(self, project, db, root, pid, output_fd):
        self.project, self.db, self.root, self.pid, self.output_fd = project, db, root, pid, output_fd
        self.stage, self.name = "." + uuid4().hex, None
        self.flushed = self.published = False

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
        from . import inspection

        with inspection.child_directory(self.output_fd, inspection.LABEL["OK"]) as folder:
            _flush(folder)

    def publish(self, label, name, registration, verdict):
        """The file appears in the folder of ``label``. ``verdict`` is the whole question of what may be handed out
        now, as the folder's label. It is asked once more inside a reservation of the run and the ledger, and a pass is
        planned in the same transaction. A decision stored before that gives another folder; one stored after it finds
        the plan. False: the label has changed; the photo is sorted again next time."""
        from . import inspection

        passed = label == inspection.LABEL["OK"]
        assert self.flushed or not passed
        self.name = name
        with inspection.child_directory(self.output_fd, label) as dest:
            _begin(self.project, self.db, self.root)
            if verdict() != label:
                self.db.rollback()
                return False
            if passed:
                plan(self.db, self.pid, name, self.stage, registration, identity(self.output_fd), identity(dest))
            self.db.commit()
            try:
                os.replace(self.stage, name, src_dir_fd=self.output_fd, dst_dir_fd=dest)
            except FileNotFoundError:
                if not passed:
                    raise
                return False  # the pass was taken back first and its staged copy called off
        self.published = True
        return True

    def __exit__(self, *_):
        if self.published:
            return  # also after an error of confirm: the plan of a pass stays until there is a receipt
        self.db.rollback()
        if planned(self.db, self.pid) == self.stage:
            # An error of the rename, or of what followed it, does not say whether the file was published.
            outcome = _outcome(self.root, self.pid, self.output_fd, self.stage, self.name)
            if outcome == PUBLISHED:
                return  # the plan stays: a removal finds it, and the receipt follows when the watch goes on
            if outcome is None:
                _begin(self.project, self.db, self.root)
                _cannot_tell(self.project, self.db, self.root, self.pid, self.stage)
                self.db.commit()
                return
            _drop_plan(self.project, self.db, self.root, self.pid, self.stage)
        # Only now: a plan without its staged file means that the copy was published, or that nobody can say.
        discard(self.output_fd, self.stage)


def in_pass_folder(project, db, run, pids):
    """Of these photos of ``run`` (its open database ``db``), the ones with a copy that may be in the pass folder now.

    The receipt says where a copy was put and stays as it is; ``live_copy_returns`` says whether it has left. A count
    from the receipt alone goes on counting a pass that was taken back. What is not known counts as there: a copy of
    an earlier version without a label, one planned and not receipted, one
    whose removal is still waiting, and one whose whole pass folder was away when it was looked for."""
    from . import inspection

    pids = set(pids)
    if not pids or not db.execute("select 1 from main.sqlite_master where name='snapshots'").fetchone():
        return set()
    present = _receipt_columns(db)
    label, stage, publication = (column if column in present else "null"
                                 for column in ("copiedLabel", "copiedStage", "copiedPublication"))
    there = {(pid, publication or waiting or "") for pid, done, put, waiting, publication in db.execute(
                 f"select pid,copied,{label},{stage},{publication} from main.snapshots")
             if pid in pids and (done or waiting) and put in (None, inspection.LABEL["OK"])}
    return {pid for pid, _ in there - _left(project, run)} if there else set()


def _left(project, run):
    """(photo, publication) of the copies of ``run`` that are known to have left their pass folder."""
    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return set()
    with decision_records.connection(directory) as ledger:
        return set(ledger.execute(
            """select pid,publication from mes.live_copy_returns where run=? and (state=? or
               (state=? and detail is not ?) or (state=? and detail in (?,?) and ackAt is not null))""",
            (run, MOVED, MISSING, NO_PASS_FOLDER, FAILED, *_BY_HAND)).fetchall())


def _named(publication):
    return isinstance(publication, str) and publication != ""


def _name_publication(db, root, pid, stage):
    """The receipt of an earlier version does not say which publication it is of. It gets a name now, so that a removal
    can be told from an earlier one of the same photo. A removal without a name that is still open is taken to be
    this copy's and gets the name: None. One that is settled may have been another copy's, so this one is looked for."""
    run_columns(db)
    name = stage or "." + uuid4().hex
    db.execute("update main.snapshots set copiedPublication=? where pid=?", (name, pid))
    adopted = db.execute("update mes.live_copy_returns set publication=? where run=? and pid=? and publication='' "
                         "and state<>? and not (state=? and detail is not ?)",
                         (name, root.name, pid, MOVED, MISSING, NO_PASS_FOLDER)).rowcount
    return None if adopted else name


def not_withdrawn(db, run):
    """The photos of ``run`` (the main database, with the ledger attached) with a copy, or a plan of one, whose removal
    is not on record: the check at a start asks ``take_back`` about each. A removal counts only for the publication it
    names. Where the receipt or the removal names none, the photo is asked about; once that has a result, the receipt
    has a name and the removal under it is found by the next start."""
    present = _receipt_columns(db)
    publication, stage = (column if column in present else "null" for column in ("copiedPublication", "copiedStage"))
    return [pid for pid, in db.execute(
        f"""select s.pid from (select pid,copied,{publication} publication,{stage} stage from main.snapshots) s
            where (s.copied=1 or s.stage is not null) and not exists(select 1 from mes.live_copy_returns r
            where r.run=? and r.pid=s.pid and r.publication=s.publication and s.publication<>'')""", (run,)).fetchall()]


def take_back(project, db, root, pid, reason, actor=None, *, upgrade=False, state=None, stopped=False):
    """Inside the run's write transaction, with the ledger attached.

    Queue the removal from the pass folder of every copy of this photo that was put there (or is about to be) as a
    pass, the watch's and those of per-verdict copies, when the photo is not a pass any more. A person's pass that
    waits for its second person is none (``waiting``). The move itself happens in ``settle`` right after the commit,
    so a stop in between leaves the intent on record. ``project`` only names the store whose queue is waiting; an
    upgrade step that has no project at hand passes None and settles through ``after_upgrade``. ``state``: the
    project's, when the caller already holds it (a pass over many photos reads it once). ``stopped``: the caller has
    asked the whole question of what may be handed out now (``inspection.watch_copy_label``), and this pass may not.
    """
    from . import inspection

    watched, copies = _watched(db, pid), _exports(db, pid)
    if not watched and not copies:
        return False
    spec = json.loads(db.execute("select spec from main.run").fetchone()[0])
    recipe = inspection.photo_recipe(db, spec, pid)
    if recipe.get("mode") == "sorting":
        return False
    photo = db.execute("select * from main.photos where id=? and result is not null", (pid,)).fetchone()
    item = {}
    if photo:
        facts = inspection.carry.read(db, pid) or {}
        item = inspection.checked_result(inspection.values(photo), facts)
        if inspection.live_copy_label(item, facts, recipe, -1) == inspection.LABEL["OK"]:
            if waiting(project, db, root, pid, state):
                reason = SECOND_CHECK_PENDING
            elif not stopped:
                return False
    folder = (spec.get("watch") or {}).get("copyTo")
    queued = bool(photo and watched and folder) and _queue_watched(
        db, root, pid, watched, spec, folder, item["name"], reason, actor, upgrade)
    for snapshot, target, name, registration, output, pass_folder in copies:
        queued = _queue(db, root, pid, snapshot, name=name, photo=item.get("name"), folder=target, reason=reason,
                        actor=actor, upgrade=upgrade, registration=registration, output=output, passFolder=pass_folder,
                        known=1, snapshot=snapshot) or queued
    if queued and project is not None:
        with _guard:
            _waiting.add(str(store.v2_dir(project)))
    return queued


def _watched(db, pid):
    """The receipt, or the plan, of the watch's copy of this photo in the pass folder."""
    from . import inspection

    if not db.execute("select 1 from main.sqlite_master where name='snapshots'").fetchone():
        return None
    present = _receipt_columns(db)
    row = db.execute(f"select copied,{','.join(name if name in present else 'null' for name in _RECEIPT)} "
                     "from main.snapshots where pid=?", (pid,)).fetchone()
    if not row or row[1] not in (None, inspection.LABEL["OK"]) or not (row[0] or row[3]):
        return None
    return tuple(row)[1:]


def _exports(db, pid):
    present = _export_columns(db)
    if not present:
        return []
    place = ",".join(name if name in present else "null" for name in ("registration", "output", "passFolder"))
    return [tuple(row) for row in db.execute(
        f"select snapshot,folder,name,{place} from main.export_copies where pid=?", (pid,))]


def _queue(db, root, pid, publication, **facts):
    """One removal on record. False: that copy's removal is settled already."""
    known = db.execute("select state from mes.live_copy_returns where run=? and pid=? and publication=?",
                       (root.name, pid, publication)).fetchone()
    if known and known[0] in (MOVED, MISSING):
        return False
    row = dict(facts, run=root.name, pid=pid, publication=publication, state=PENDING, upgrade=int(facts["upgrade"]),
               at=datetime.now(timezone.utc).isoformat())
    db.execute(f"insert or replace into mes.live_copy_returns({','.join(row)}) values({','.join('?' * len(row))})",
               tuple(row.values()))
    return True


def _queue_watched(db, root, pid, receipt, spec, folder, photo, reason, actor, upgrade):
    label, recorded, stage, registration, output, pass_folder, publication = receipt
    if not _named(publication):
        publication = _name_publication(db, root, pid, stage)
        if publication is None:
            return False  # its removal is on record and still open
    if output is None:
        # An earlier version recorded the output folder once for the whole watch, some only by its inode.
        whole, inode = spec.get("watchCopyIdentity"), spec.get("watchCopyInode")
        output = "{}:{}".format(*whole) if whole else f":{inode}" if inode is not None else None
    # What the receipt says goes with the removal: the photo can be sorted again, and the run can be deleted.
    # The name is the one the watch gave the copy. An earlier version did not store it: it is the same rule. A stored
    # name that is not a plain file name (a damaged receipt) is not followed; the rule finds the copy.
    return _queue(db, root, pid, publication, name=recorded if plain(recorded) else f"{root.name}-{pid}-{Path(photo).name}",
                  photo=photo, folder=folder, reason=reason, actor=actor, upgrade=upgrade, registration=registration,
                  output=output, passFolder=pass_folder,
                  known=int(label is not None and plain(recorded)) or None, stage=stage)


def waiting(project, db, root, pid, state=None):
    """Is this photo's pass a person's pass that waits for its second person (``review_claims.unconfirmed_passes``)?
    Then it is no pass yet, and its copy does not stay in the pass folder. An upgrade step without a project at
    hand reads none (its own holds name what it queues)."""
    from . import review_claims

    if project is None:
        return False
    state = store.metadata(project)[0] if state is None else state
    return bool(review_claims.checking(state) and review_claims.unconfirmed_passes(db, state, root.name, [pid]))


def held_by_upgrade(db, root):
    """Inside the upgrade step's transaction, with the ledger attached. Returns how many copies it queued.

    The step holds stored predictions that can no longer be relied on (an unusable original, a model whose
    inputs are blocked) without a person. A watch of the earlier version may have copied such a photo as a
    pass, and that version moved nothing. Only a photo that would still be a pass without the hold is
    queued: any other photo was copied elsewhere, and a copy that is simply gone from another folder is
    not a pass that went on.
    """
    from . import inspection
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
        about = " or copiedStage is not null" if "copiedStage" in _receipt_columns(db) else ""
        rows = db.execute(f"""select p.*, e.details as heldDetails from main.photos p
                              join main.evidence e on e.pid=p.id
                              where p.result is not null and p.id in ({INVALIDATED})
                              and p.id in (select pid from main.snapshots where copied=1{about})""").fetchall()
        for row in rows:
            facts = json.loads(row["heldDetails"])
            before = {key: value for key, value in facts.items()
                      if key not in ("inputIssue", "modelInputIssue", "needsReview")}
            item = inspection.values({key: row[key] for key in row.keys() if key != "heldDetails"})
            recipe = inspection.photo_recipe(db, spec, row["id"])
            if inspection.live_copy_label(item, before, recipe, -1) != inspection.LABEL["OK"]:
                continue
            queued += take_back(None, db, root, row["id"],
                                UPGRADE_INPUT if facts.get("inputIssue") else UPGRADE_MODEL, upgrade=True)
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

    return inspection_folders.registered(_owner(project), "output", folder, use=dict(
        project=project["project_dir"], watch=False, copying=True, limit=MOVE_SECONDS), former=True)


def _started(root, snapshot=None):
    """When the watch started, or a per-verdict copy was made: the registration that had its folder's name at that
    moment received the copies."""
    if root.is_symlink() or not (root / "run.sqlite").is_file():
        return None
    from . import inspection

    with inspection.connection(root) as db:
        spec = json.loads(db.execute("select spec from run").fetchone()[0])
        made = (db.execute("select at from export_copies where snapshot=? limit 1", (snapshot,)).fetchone()
                if snapshot is not None and db.execute("select 1 from sqlite_master where name='export_copies'").fetchone()
                else None)
    try:
        return datetime.fromisoformat(made[0] if made else spec["createdAt"]).timestamp()
    except (KeyError, TypeError, ValueError):
        return None


def _whereabouts(project, row):
    from . import inspection, inspection_folders

    started = _started(inspection.home(project) / row["run"], row.get("snapshot"))
    with inspection_folders.registry(_owner(project)) as db:
        return inspection_folders.whereabouts(db, row["folder"], started, row.get("registration"))


def _digests(root, pid):
    """What the run says about this photo's bytes."""
    from . import inspection

    digests = set()
    if root.is_symlink() or not (root / "run.sqlite").is_file():
        return digests
    original = root / str(pid)
    if original.is_file() and not original.is_symlink():
        with original.open("rb") as stream:
            digests.add(file_digest(stream, "sha256").hexdigest())
    with inspection.connection(root) as db:
        if "digest" in _receipt_columns(db):
            digests |= {value for value, in db.execute("select digest from snapshots where pid=?", (pid,)) if value}
    return digests


def _same_file(parent, folder, name, digests):
    """Is there a regular file of this name and content in this folder? No link is followed on the way."""
    try:
        directory = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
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


def _compare(recorded, fd):
    """The folder on record and the open one: "same", "other", "inode" (only the device number differs: a network
    share gets a new one with every connection), or None when nothing was recorded."""
    if not recorded:
        return None
    now = identity(fd)
    if recorded == now:
        return "same"
    return "inode" if recorded.split(":")[1] == now.split(":")[1] else "other"


def _original(row, opened, fd, source=None):
    """Is this the folder the copy was put in? True, False, or None when what is on record does not decide it.

    ``source``: the pass folder below it, when it can be opened. The inode number of the output alone is not enough
    (the top folders of two file systems can have the same one): the pass folder's has to agree as well."""
    output, folder = _compare(row.get("output"), fd), source is not None and _compare(row.get("passFolder"), source)
    registration = getattr(opened, "registration", None)
    expected = {row.get("registration"), row.get("owner")} - {None}
    if output != "same" and registration is not None and expected and registration not in expected:
        return False  # another registration that has the name now
    if "other" in (output, folder):
        return False
    return True if output == "same" or output == "inode" and folder in ("same", "inode") else None


def _forget_plan(project, row):
    from . import inspection

    root = inspection.home(project) / row["run"]
    if not root.is_symlink() and (root / "run.sqlite").is_file():
        with inspection.connection(root) as db:
            unplan(db, row["pid"], row["stage"])


def _move(project, row, known_pass):
    """Returns (state, detail). Never raises: the decision that caused this is already durable.

    ``row["exact"]`` False: the name is not the one the watch stored (an earlier version, or a stored name
    that could not be used), so the folder's own shortening of a long name is worked out again."""
    from . import inspection

    ok, review = inspection.LABEL["OK"], inspection.LABEL["REVIEW"]
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    name = row["name"]
    if not plain(name):
        return FAILED, "invalid_name"
    began = time.monotonic()
    try:
        with _output(project, row.get("open") or row["folder"]) as opened:
            fd = output = opened[1]
            if _original(row, opened, output) is False and getattr(opened, "registration", None) not in (
                    None, row.get("registration"), row.get("owner")):
                return FAILED, PLACE_CHANGED  # not this copy's folder: nothing in it is touched
            if row.get("stage") and call_off(fd, row["stage"]):
                # The watch was about to publish it. Now it cannot: the copy was never in the pass folder.
                _forget_plan(project, row)
                discard(fd, row["stage"])
                return None, None
            if row.get("snapshot") is not None:
                # A per-verdict copy: its own pass and review folders inside the folder named with its time.
                if not plain(row["snapshot"]):
                    return FAILED, "invalid_name"
                try:
                    fd = os.open(row["snapshot"], flags, dir_fd=output)
                except FileNotFoundError:
                    if _original(row, opened, output):
                        return MISSING, "copy_folder_gone"
                    return FAILED, PLACE_CHANGED if row.get("passFolder") else PLACE_UNKNOWN
            source = None
            try:
                try:
                    source = os.open(ok, flags, dir_fd=fd)
                except FileNotFoundError:
                    pass
                original = _original(row, opened, output, source)
                # What a later attempt can decide waits for it. What was never recorded nobody but a person can say.
                unsure = PLACE_CHANGED if original is False or row.get("passFolder") else PLACE_UNKNOWN
                if source is not None:
                    limit = os.fpathconf(source, "PC_NAME_MAX")
                    if not row.get("exact", known_pass) and 0 <= limit < len(os.fsencode(name)):
                        # An earlier version did not record the name it shortened for this folder.
                        prefix = f"{row['run']}-{row['pid']}-"
                        name = inspection.copy_photo_name(source, prefix, name[len(prefix):])
                if source is None or not _entry(source, name):
                    digests = _digests(inspection.home(project) / row["run"], row["pid"])
                    if not known_pass and any(_same_file(fd, other, name, digests) for other in os.listdir(fd) if other != ok):
                        # The earlier version copied it under another verdict: it was never in the pass folder.
                        return None, None
                    if not original:
                        return FAILED, unsure
                    if known_pass and _same_file(fd, review, name, digests):
                        # An earlier attempt moved it and stopped, ran out of time or got a write error before saying
                        # so, perhaps also before the drive had it.
                        with inspection.child_directory(fd, review) as dest:
                            _flush(dest, source)
                        return MOVED, "already_in_review_folder"
                    if source is None:
                        return MISSING, NO_PASS_FOLDER
                    # Gone only from the pass folder it was put in, not from one that was connected in its place.
                    return (MISSING, "not_in_pass_folder") if row.get("passFolder") else (FAILED, unsure)
                if time.monotonic() - began > MOVE_SECONDS and _whereabouts(project, row)["name"] is None:
                    return FAILED, RELEASED  # the registration was released while the folder did not answer
                with inspection.child_directory(fd, review) as dest:
                    os.replace(name, name, src_dir_fd=source, dst_dir_fd=dest)
                    if (left := _entry(source, name)) and (kept := _entry(dest, name)) and os.path.samestat(left, kept):
                        os.unlink(name, dir_fd=source)  # two names of one file: the rename leaves both
                    _flush(dest, source)  # before it is on record as moved
                if _entry(source, name):
                    return FAILED, "still_in_pass_folder"
                # Taken out of a folder that is not known to be the original: that one may hold the copy as well.
                return (MOVED, None) if original else (FAILED, unsure)
            finally:
                if source is not None:
                    os.close(source)
                if fd != output:
                    os.close(fd)
    except ApiV2Error as exc:
        return FAILED, exc.code
    except (OSError, sqlite3.Error) as exc:
        return FAILED, type(exc).__name__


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


def _entry(folder, name):
    try:
        return os.stat(name, dir_fd=folder, follow_symlinks=False)
    except FileNotFoundError:
        return None


def _bounded(project, row, known_pass):
    """One move with a time limit. Returns its (state, detail), or (PENDING, None) to leave the row as it is."""
    folder = row.get("open") or row["folder"]
    with _guard:
        earlier = _stuck.get(folder)
        if earlier is not None and earlier.is_alive():
            return FAILED, "timeout"  # the folder has still not answered an earlier move
        _stuck.pop(folder, None)
    answer = []

    def work():
        try:
            answer.append(_move(project, row, known_pass))
        except BaseException:
            # A stop in the middle: the record keeps saying what is still to be done.
            logging.getLogger(__name__).exception("A withdrawn pass was left in its queue")
            answer.append((PENDING, None))

    thread = threading.Thread(target=work, name="PassCopyMove", daemon=True)
    thread.start()
    thread.join(MOVE_SECONDS)
    if thread.is_alive():
        with _guard:
            _stuck[folder] = thread
        return FAILED, "timeout"
    return answer[0]


def _carry_out(project, retry):
    """One pass over the project's queue, in the mover's thread and with no lock held during a move."""
    directory = store.v2_dir(project)
    states = (PENDING, FAILED) if retry else (PENDING,)
    with decision_records.connection(directory) as db:
        marks = ",".join("?" * len(states))
        rows = [dict(zip(("run", "pid", "name", "photo", "folder", "state", "reason", "detail", "place", "ackAt",
                          "registration", "output", "known", "stage", "publication", "passFolder", "snapshot"), row))
                for row in db.execute(
            f"""select run,pid,name,photo,folder,state,reason,detail,place,ackAt,registration,output,known,stage,
                publication,passFolder,snapshot from mes.live_copy_returns
                where (state in ({marks}) and not (detail is ? and ackAt is not null))
                or (? and state=? and detail=?) order by at""",
            (*states, PLACE_UNKNOWN, retry, MISSING, NO_PASS_FOLDER))]
    for row in rows:
        known_pass, row["exact"] = (True, True) if row["known"] else _known_pass(project, row)
        place = None
        try:
            where = _whereabouts(project, row)
        except (ApiV2Error, sqlite3.Error) as exc:
            state, detail = FAILED, getattr(exc, "code", type(exc).__name__)
        else:
            row["open"], row["owner"] = where["name"], where["id"]
            if where["id"] is None and row["detail"] == RELEASED:
                continue  # what is on record says more than a registry without its history
            if where["id"] is not None and where["name"] is None:
                state, detail, place = FAILED, RELEASED, where["output"]
            else:  # nothing says that a folder of an unknown name was released: it stays waiting
                state, detail = _bounded(project, row, known_pass)
                if (state, detail) == (FAILED, PLACE_UNKNOWN):
                    place = where["output"]  # for the person who has to look
        released = state == FAILED and detail == RELEASED
        changed = state == FAILED and detail in (PLACE_CHANGED, PLACE_UNKNOWN)
        if state == PENDING:
            continue
        if row["state"] == MISSING and state == FAILED and (row["ackAt"] or not released):
            continue  # a part already reported as missing stays reported while its folder cannot be read
        if released and row["state"] == FAILED and (row["detail"], row["place"]) == (RELEASED, place):
            continue  # on record already
        if state == FAILED and not released and row["detail"] in (PLACE_CHANGED, PLACE_UNKNOWN):
            continue  # reported already: a folder that also stops answering is still not known to be the original
        at = datetime.now(timezone.utc).isoformat()
        with decision_records.connection(directory) as db:
            db.execute("begin immediate")
            if state is None:
                db.execute("delete from mes.live_copy_returns where run=? and pid=? and publication=? and stage is ?",
                           (row["run"], row["pid"], row["publication"], row["stage"]))
                continue
            # The watch settles its own plan as well: what it found then is newer than what was read above.
            written = db.execute("update mes.live_copy_returns set state=?,settledAt=?,detail=?,place=? "
                                 "where run=? and pid=? and publication=? and stage is ?",
                                 (state, at, detail, place, row["run"], row["pid"], row["publication"],
                                  row["stage"])).rowcount
            if written and not row["ackAt"] and (state == MISSING and row["state"] != MISSING
                                                 or released and row["detail"] != RELEASED or changed):
                _notify(db, project, row, at, detail)
        if state == FAILED:
            logging.getLogger(__name__).warning("A withdrawn pass could not be taken out of its folder (%s)", detail)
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


def settle(project, *, retry=False, wait=REQUEST_SECONDS):
    """Have the queued moves carried out and wait a moment for them. ``retry`` also tries again what
    could not be reached before; ``wait`` None waits for the whole pass (every move in it is bounded).

    Returns how many copies the pass looked at, or 0 when it is still going on. The caller's thread never
    touches the folder, so a folder that does not answer costs a request at most ``wait``."""
    key = str(store.v2_dir(project))
    if retry:
        from . import second_check_raise
        second_check_raise.resume(project)   # queues what turning the check on could not reach before
    with _guard:
        waiting = key in _waiting
        _waiting.discard(key)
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
    except Exception:
        # The queue is on record. The follow-up loop and the next start carry it out.
        logging.getLogger(__name__).exception("Withdrawn passes are left in their queue for the retry")
        return 0


def _known_pass(project, row):
    """Did the watch record that this copy went to the pass folder, and is the name the one it recorded?"""
    from . import inspection

    root = inspection.home(project) / row["run"]
    if root.is_symlink() or not (root / "run.sqlite").is_file():
        return False, False
    with inspection.connection(root) as db:
        if "copiedLabel" not in {column[1] for column in db.execute("pragma table_info(snapshots)")}:
            return False, False
        found = db.execute("select copiedLabel,copiedName from snapshots where pid=?", (row["pid"],)).fetchone()
    known = bool(found and found[0] == inspection.LABEL["OK"])
    return known, bool(known and found[1] == row["name"])


def _file(name, snapshot):
    """The copy as a person has to look for it: its name in the pass folder, or its place below the output folder when
    a per-verdict copy has a pass folder of its own."""
    from . import inspection

    return name if snapshot is None else f"{snapshot}/{inspection.LABEL['OK']}/{name}"


def _notify(db, project, row, at, detail=None):
    file = _file(row["name"], row["snapshot"])
    inside = "그 폴더의 합격 폴더에서" if row["snapshot"] is None else "그 폴더에서"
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
            f"{'합격 폴더에 ' if row['snapshot'] is None else ''}{file} 파일이 있으면 직접 꺼내고 해당 부품을 확인하십시오."))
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


def _open(directory, names):
    """One project's copies sorted into a folder of these names that may still be in its pass folder."""
    with decision_records.connection(directory) as db:
        marks = ",".join("?" * len(names))
        rows = [dict(zip(("run", "photoId", "file", "name", "folder", "at", "registration", "snapshot"), row))
                for row in db.execute(
            f"""select run,pid,name,photo,folder,at,registration,snapshot from mes.live_copy_returns where folder in ({marks})
                and (state=? or (state=? and (detail is null or detail not in (?,?) or ackAt is null))
                     or (state=? and detail=? and ackAt is null)) order by at, run, pid, publication""",
            (*names, PENDING, FAILED, *_BY_HAND, MISSING, NO_PASS_FOLDER))]
    return [dict(row, file=_file(row["file"], row["snapshot"])) for row in rows]


def left_in(projects, names):
    """Withdrawn passes of every project whose copy may still be in the pass folder of a folder with these names,
    with what identifies that folder (``whereabouts``: the name, the time the watch started, the registration) and
    the project. A project whose record cannot be read counts as a refusal, not as empty."""
    found, started = [], {}
    for directory in sorted(Path(projects).glob("*/v2")):
        home = directory.parent
        if directory.is_symlink() or home.is_symlink() or not (directory / decision_records.FILE).is_file():
            continue
        try:
            manifest = json.loads((home / "project.json").read_text(encoding="utf-8"))
            owner = dict(id=manifest["id"], task=manifest["task"], project_dir=str(home))
            for row in _open(directory, names):
                snapshot = row.pop("snapshot")
                key = home, row["run"], snapshot
                if key not in started:
                    from . import inspection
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


_SHOWN_AS = f"""case when ackAt is not null and (state in ('{MISSING}','{UNCLEAR}')
                              or (state='{FAILED}' and detail in ('{RELEASED}','{PLACE_UNKNOWN}'))) then 'acknowledged'
                    when state='{FAILED}' and detail='{RELEASED}' then 'released'
                    when state='{FAILED}' and detail='{PLACE_UNKNOWN}' then 'unconfirmed'
                    when state in ('{FAILED}','{PENDING}') then 'waiting' else state end"""
_FOR_A_PERSON = (MISSING, "released", "unconfirmed", UNCLEAR)


def issues(project, *, paths=False, offset=0):
    """Copies that are not confirmed out of the pass folder, for the operation status, ``SHOWN`` at a time.

    A copy that was gone, one in a folder whose registration was released, and one nobody but a person can say
    anything about stay here until someone answerable for the project acknowledges them. They come before the ones
    the server tries again by itself, and ``next`` is where the list goes on. ``paths``: also say where the folder a
    person has to look into is on the server."""
    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return None
    with decision_records.connection(directory) as db:
        counts = dict(db.execute(f"select {_SHOWN_AS},count(*) from mes.live_copy_returns group by 1"))
        total = sum(counts.get(state, 0) for state in (*_FOR_A_PERSON, "waiting"))
        if not total:
            return None
        changed = db.execute("select count(*) from mes.live_copy_returns where state=? and detail=?",
                             (FAILED, PLACE_CHANGED)).fetchone()[0]
        marks = ",".join("?" * len(_FOR_A_PERSON))
        rows = db.execute(f"""select run,pid,photo,folder,{_SHOWN_AS} shown,at,name,place,detail,publication,snapshot
                              from mes.live_copy_returns where shown='waiting' or shown in ({marks})
                              order by shown='waiting', at desc, run, pid, publication limit ? offset ?""",
                          (*_FOR_A_PERSON, SHOWN, offset)).fetchall()
    return dict({state: counts.get(state, 0) for state in (*_FOR_A_PERSON, "waiting", "acknowledged")},
                folderChanged=changed, moved=counts.get(MOVED, 0),
                next=offset + len(rows) if rows and offset + len(rows) < total else None,
                items=[dict(run=run, photoId=pid, publication=publication, name=photo, folder=folder, state=state, at=at,
                            file=_file(name, snapshot), path=place if paths else None,
                            folderChanged=state == "waiting" and detail == PLACE_CHANGED)
                       for run, pid, photo, folder, state, at, name, place, detail, publication, snapshot in rows])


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
    """In the ledger's write transaction. ``items``: (run, photo, publication); one finding is about one copy, also when
    the watch and a per-verdict copy put the same photo in a pass folder. The publication None names the photo's only
    open copy. Returns the time recorded with the person's name and note, and the copies among the items that
    the person took out by hand.

    A copy recorded as gone can be acknowledged, and one that may never have been published. One that still waits to be
    moved is in the pass folder, or in the pass folder of a folder that is not connected, and no note makes that safe.
    One in a released folder, or in a folder the server cannot recognise, can only be taken out by a person: it is
    acknowledged when that person says that the copy was removed."""
    at = datetime.now(timezone.utc).isoformat()
    cleared = []
    for run, pid, publication in items:
        rows = db.execute("""select state,detail,name,folder,place,publication,snapshot from mes.live_copy_returns
                             where run=? and pid=? and publication=coalesce(?,publication) and ackAt is null and state<>?""",
                          (run, pid, publication, MOVED)).fetchall()
        row = rows[0] if len(rows) == 1 else None
        by_hand = bool(row) and row[0] == FAILED and row[1] in _BY_HAND
        if not row or not (by_hand or row[0] in (MISSING, UNCLEAR)):
            raise ApiV2Error(409, "pass_copy_changed",
                             "사본의 상태가 달라졌습니다. 화면을 새로 고친 뒤 다시 확인하십시오.")
        if by_hand:
            if not removed:
                raise ApiV2Error(422, "copy_removal_required",
                                 "서버가 옮길 수 없는 사본은 합격 폴더에서 꺼냈는지 확인한 뒤 기록하십시오.")
            cleared.append(dict(run=run, photoId=pid, file=_file(row[2], row[6]), folder=row[3], path=row[4]))
        db.execute("update mes.live_copy_returns set ackBy=?,ackAt=?,ackNote=? where run=? and pid=? and publication=?",
                   (actor, at, note, run, pid, row[5]))
    return at, cleared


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
    from . import second_check_raise

    second_check_raise.resume(project)   # settle below does it too; this one runs when the queue is empty
    with decision_records.connection(directory) as db:
        if not db.execute("""select 1 from mes.live_copy_returns
                             where (state in (?,?) and not (detail is ? and ackAt is not null))
                             or (state=? and detail=?) limit 1""",
                          (PENDING, FAILED, PLACE_UNKNOWN, MISSING, NO_PASS_FOLDER)).fetchone():
            return 0
    return settle(project, retry=True, wait=None)
