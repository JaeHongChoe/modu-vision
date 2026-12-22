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
to its review folder (``mes.export_copy_returns``), or is reported as gone.

What goes into a pass folder is recorded BEFORE it becomes visible there (``publishing``, ``planned``), so that a stop
between the two leaves no file that nobody knows of. A copy whose publication was never confirmed is compared with
what is in its folder at the next start and by the follow-up loop (``unfinished``): what is there is a copy like any
other, what is not there was never one.

The decision's transaction only records the intent. The folder itself is touched by a mover thread,
never by the request and never under the project lock, and every move has a time limit: an output folder
that stops answering (a network drive) delays only its own copies, which stay on record as waiting, are
shown in the operation status and are tried again. It cannot hold up a decision or the alert delivery.
"""
from __future__ import annotations

import json
import logging
import os
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as NotYet
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from . import decision_records, store
from .errors import ApiV2Error

ALERT = "pass_copy_missing"
SECOND_CHECK_PENDING = "second_check_pending"
UPGRADE_INPUT, UPGRADE_MODEL = "upgrade_input_unusable", "upgrade_model_inputs"
PENDING, MOVED, MISSING, FAILED = "pending", "moved", "missing", "failed"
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


def schema(db):
    db.execute("""create table if not exists mes.live_copy_returns(
        run text not null, pid integer not null, name text not null, photo text, folder text not null,
        state text not null, reason text, actor text, at text not null, settledAt text, detail text,
        upgrade integer not null default 0, ackBy text, ackAt text, ackNote text,
        primary key(run, pid))""")
    db.execute("create index if not exists mes.live_copy_state on live_copy_returns(state, at)")
    export_schema(db)
    # A store made before the upgrade count and the acknowledgement existed.
    columns = {column[1] for column in db.execute("pragma mes.table_info(live_copy_returns)")}
    for column in ("upgrade integer not null default 0", "ackBy text", "ackAt text", "ackNote text"):
        if column.split()[0] not in columns:
            try:
                db.execute(f"alter table mes.live_copy_returns add column {column}")
            except sqlite3.OperationalError as exc:
                if "duplicate column" not in str(exc):  # another connection added it first
                    raise


EXPORTS = """create table if not exists main.export_copies(
    snapshot text not null, pid integer not null, folder text not null, name text not null, at text not null,
    primary key(snapshot, pid))"""


def export_schema(db):
    db.execute("""create table if not exists mes.export_copy_returns(
        run text not null, pid integer not null, snapshot text not null, name text not null, photo text,
        folder text not null, state text not null, reason text, actor text, at text not null, settledAt text,
        detail text, ackBy text, ackAt text, ackNote text, primary key(run, pid, snapshot))""")
    db.execute("create index if not exists mes.export_copy_state on export_copy_returns(state, at)")
    db.execute("""create table if not exists mes.export_copy_started(
        run text not null, snapshot text not null, folder text not null, at text not null,
        primary key(run, snapshot))""")


def publishing(ledger, db, root, snapshot, folder, files):
    """Before a per-verdict copy gets its name: record the files it puts in the pass folder, and that the publication is
    not confirmed yet, each committed. Under the project's lock, which the caller keeps until ``published`` or
    ``unpublished``: nothing compares the copy in between (``unfinished``). ``ledger``: the caller's own connection, which
    does not take these notes for a change of somebody else."""
    ledger.execute("begin immediate")
    export_schema(ledger)
    ledger.execute("insert or replace into mes.export_copy_started values(?,?,?,?)",
                   (root.name, snapshot, folder, datetime.now(timezone.utc).isoformat()))
    ledger.commit()
    db.execute("begin immediate")
    exported(db, snapshot, folder, files)
    db.commit()


def exported(db, snapshot, folder, files):
    """In a write transaction of the run: the files a per-verdict copy puts in the pass folder."""
    db.execute(EXPORTS)
    at = datetime.now(timezone.utc).isoformat()
    db.executemany("insert or replace into main.export_copies values(?,?,?,?,?)",
                   ((snapshot, pid, folder, name, at) for pid, name in files))


def published(project, root, snapshot):
    """The copy is visible under its name and its files are on record. A confirmation that cannot be written now is no
    failure of the copy: it is compared once more (``unfinished``)."""
    try:
        with decision_records.connection(store.v2_dir(project)) as ledger:
            ledger.execute("begin immediate")
            ledger.execute("delete from mes.export_copy_started where run=? and snapshot=?", (root.name, snapshot))
    except sqlite3.Error:
        logging.getLogger(__name__).exception("A finished copy is compared once more later")


def unpublished(project, db, root, snapshot):
    """The copy never got its name: nothing of it is in a pass folder."""
    db.execute("begin immediate")
    db.execute(EXPORTS)
    db.execute("delete from main.export_copies where snapshot=?", (snapshot,))
    db.commit()
    with decision_records.connection(store.v2_dir(project)) as ledger:
        ledger.execute("begin immediate")
        for table in ("export_copy_started", "export_copy_returns"):
            ledger.execute(f"delete from mes.{table} where run=? and snapshot=?", (root.name, snapshot))


def unfinished(project):
    """The per-verdict copies whose publication was not confirmed (the server stopped, or the folder failed, at that
    moment): is the copy there under its name? Then its files are compared with their records like those of any other
    copy, and what is no pass is queued to leave the pass folder. If it is not there, nothing was published. A folder
    that cannot be reached is asked again. Returns how many copies are settled now."""
    from . import inspection

    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return 0
    with decision_records.connection(directory) as db:
        export_schema(db)
        rows = db.execute("select run,snapshot,folder from mes.export_copy_started order by at").fetchall()
    done = 0
    for run, snapshot, folder in rows:
        root = inspection.home(project) / run
        found = _there(project, folder, snapshot)
        if found is None:
            continue
        try:
            with store.project_lock(project):
                with decision_records.connection(directory) as db:
                    if not db.execute("select 1 from mes.export_copy_started where run=? and snapshot=?",
                                      (run, snapshot)).fetchone():
                        continue   # the copy was being made just now, and its own thread has confirmed it
                if root.is_symlink() or not (root / "run.sqlite").is_file():
                    published(project, root, snapshot)   # the inspection is gone with its records
                    continue
                with inspection.connection(root) as db:
                    if not found:
                        unpublished(project, db, root, snapshot)
                    else:
                        decision_records.begin_run_write(db, root)
                        for (pid,) in db.execute("select pid from main.export_copies where snapshot=?", (snapshot,)).fetchall():
                            take_back(project, db, root, pid, "decision_changed", "server")
                        db.commit()
                        published(project, root, snapshot)
            done += 1
        except (ApiV2Error, sqlite3.Error, OSError, ValueError):
            logging.getLogger(__name__).exception("A copy that was interrupted could not be compared yet")
    return done


def _there(project, folder, snapshot):
    """Is the copy in its folder? None: it cannot be told now. Asked in a thread of its own with a time limit, like a
    move: a folder that does not answer keeps nobody waiting."""
    answer = []

    def look():
        try:
            with _output(project, folder) as (_, output):
                try:
                    os.stat(snapshot, dir_fd=output, follow_symlinks=False)
                    answer.append(True)
                except FileNotFoundError:
                    answer.append(False)
        except (ApiV2Error, OSError, ValueError):
            pass

    thread = threading.Thread(target=look, name="PassCopyLook", daemon=True)
    thread.start()
    thread.join(MOVE_SECONDS)
    return answer[0] if answer else None


def run_columns(db):
    """A watch made before this record keeps its copies; their folder is looked up when it matters."""
    if "copiedLabel" not in {column[1] for column in db.execute("pragma main.table_info(snapshots)")}:
        db.execute("alter table main.snapshots add column copiedLabel text")
        db.execute("alter table main.snapshots add column copiedName text")


def copied(db, pid, label, name):
    """``label`` is the folder the copy went to, or "" when the original was gone and nothing was copied."""
    db.execute("update main.snapshots set copied=1,copiedLabel=?,copiedName=? where pid=?", (label, name, pid))


def planned(db, pid, label, name):
    """Before a watch's copy becomes visible in the pass folder: its name there, committed by the caller. ``copied``
    confirms it. If the server stops in between, a reject of the photo still finds the file."""
    db.execute("update main.snapshots set copiedLabel=?,copiedName=? where pid=? and copied=0", (label, name, pid))


def take_back(project, db, root, pid, reason, actor=None, *, upgrade=False, state=None):
    """Inside the run's write transaction, with the ledger attached.

    Queue the copy's removal from the pass folder when this photo was copied as a pass and is not a pass
    any more. The move itself happens in ``settle`` right after the commit, so a stop in between leaves
    the intent on record. ``project`` only names the store whose queue is waiting; an upgrade step that
    has no project at hand passes None and settles through ``after_upgrade``. ``state``: the project's, when the
    caller already holds it (a pass over many photos reads it once).
    """
    live = _take_back_live(project, db, root, pid, reason, actor, upgrade=upgrade, state=state)
    return _take_back_exports(project, db, root, pid, reason, actor, state=state) or live


def _standing(project, db, root, pid, spec, state):
    """What the photo's record is now: "pass", "waiting" (a person's pass that waits for its second person) or
    "no" (no pass, or no result), and the photo as read."""
    from . import inspection

    photo = db.execute("select * from main.photos where id=? and result is not null", (pid,)).fetchone()
    if not photo:
        return "no", {}
    facts = inspection.carry.read(db, pid) or {}
    item = inspection.checked_result(inspection.values(photo), facts)
    if inspection.live_copy_label(item, facts, inspection.photo_recipe(db, spec, pid), -1) != inspection.LABEL["OK"]:
        return "no", item
    return ("waiting" if waiting(project, db, root, pid, state) else "pass"), item


def _take_back_exports(project, db, root, pid, reason, actor, *, state=None):
    """The files of per-verdict copies that put this photo in their pass folder, when it is no pass now."""
    if not db.execute("select 1 from main.sqlite_master where name='export_copies'").fetchone():
        return False
    rows = db.execute("select snapshot,folder,name from main.export_copies where pid=?", (pid,)).fetchall()
    if not rows:
        return False
    spec = json.loads(db.execute("select spec from main.run").fetchone()[0])
    if spec.get("mode") == "sorting":
        return False
    standing, item = _standing(project, db, root, pid, spec, state)
    if standing == "pass":
        return False
    if standing == "waiting":
        reason = SECOND_CHECK_PENDING
    export_schema(db)
    queued = False
    at = datetime.now(timezone.utc).isoformat()
    for snapshot, folder, name in rows:
        known = db.execute("select state from mes.export_copy_returns where run=? and pid=? and snapshot=?",
                           (root.name, pid, snapshot)).fetchone()
        if known and known[0] in (MOVED, MISSING) or not plain(name) or not plain(snapshot):
            continue
        db.execute("insert or replace into mes.export_copy_returns(run,pid,snapshot,name,photo,folder,state,reason,"
                   "actor,at) values(?,?,?,?,?,?,?,?,?,?)",
                   (root.name, pid, snapshot, name, item.get("name"), folder, PENDING, reason, actor, at))
        queued = True
    if queued and project is not None:
        with _guard:
            _waiting.add(str(store.v2_dir(project)))
    return queued


def _take_back_live(project, db, root, pid, reason, actor=None, *, upgrade=False, state=None):
    from . import inspection

    if not db.execute("select 1 from main.sqlite_master where name='snapshots'").fetchone():
        return False
    recorded = "copiedLabel" in {column[1] for column in db.execute("pragma main.table_info(snapshots)")}
    row = db.execute(f"select copied,{'copiedLabel,copiedName' if recorded else 'null,null'} from main.snapshots where pid=?",
                     (pid,)).fetchone()
    ok = inspection.LABEL["OK"]
    # ``copied`` 0 with a folder: the copy was about to appear there when the server stopped (``planned``).
    if not row or not (row[1] in (None, ok) if row[0] else row[1] == ok):
        return False
    spec = json.loads(db.execute("select spec from main.run").fetchone()[0])
    folder = (spec.get("watch") or {}).get("copyTo")
    recipe = inspection.photo_recipe(db, spec, pid)
    if not folder or recipe.get("mode") == "sorting":
        return False
    photo = db.execute("select * from main.photos where id=? and result is not null", (pid,)).fetchone()
    if not photo:
        return False
    facts = inspection.carry.read(db, pid) or {}
    item = inspection.checked_result(inspection.values(photo), facts)
    if inspection.live_copy_label(item, facts, recipe, -1) == inspection.LABEL["OK"]:
        if not waiting(project, db, root, pid, state):
            return False
        reason = SECOND_CHECK_PENDING   # a person's pass that waits for its second person is no pass yet
    known = db.execute("select state from mes.live_copy_returns where run=? and pid=?", (root.name, pid)).fetchone()
    if known and known[0] in (MOVED, MISSING):
        return False
    # The name the watch gave the copy. An earlier version did not store it: it is the same rule. A stored
    # name that is not a plain file name (a damaged receipt) is not followed; the rule finds the copy.
    name = row[2] if plain(row[2]) else f"{root.name}-{pid}-{Path(item['name']).name}"
    db.execute("insert or replace into mes.live_copy_returns(run,pid,name,photo,folder,state,reason,actor,at,upgrade) "
               "values(?,?,?,?,?,?,?,?,?,?)",
               (root.name, pid, name, item["name"], folder, PENDING, reason, actor,
                datetime.now(timezone.utc).isoformat(), int(upgrade)))
    if project is not None:
        with _guard:
            _waiting.add(str(store.v2_dir(project)))
    return True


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
        rows = db.execute(f"""select p.*, e.details as heldDetails from main.photos p
                              join main.evidence e on e.pid=p.id
                              where p.result is not null and p.id in ({INVALIDATED})
                              and p.id in (select pid from main.snapshots where copied=1)""").fetchall()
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


def _output(project, folder):
    from . import inspection_folders

    # The registry of server folders belongs to the installation, next to the projects.
    owner = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        project_dir=str(Path(project["project_dir"]).parent))))
    return inspection_folders.registered(owner, "output", folder)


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
    try:
        with _output(project, row["folder"]) as (_, output):
            fd = output
            if row.get("snapshot") is not None:
                # A per-verdict copy: its own pass and review folders inside the folder named with its time.
                if not plain(row["snapshot"]):
                    return FAILED, "invalid_name"
                try:
                    fd = os.open(row["snapshot"], flags, dir_fd=output)
                except FileNotFoundError:
                    return MISSING, "copy_folder_gone"
            try:
                source = os.open(ok, flags, dir_fd=fd)
            except FileNotFoundError:
                source = None
            try:
                found = False
                if source is not None:
                    limit = os.fpathconf(source, "PC_NAME_MAX")
                    if not row.get("exact", known_pass) and 0 <= limit < len(os.fsencode(name)):
                        # An earlier version did not record the name it shortened for this folder.
                        prefix = f"{row['run']}-{row['pid']}-"
                        name = inspection.copy_photo_name(source, prefix, name[len(prefix):])
                    try:
                        os.stat(name, dir_fd=source, follow_symlinks=False)
                        found = True
                    except FileNotFoundError:
                        pass
                if not found:
                    if not known_pass and any(_present(fd, other, name) for other in os.listdir(fd) if other != ok):
                        # The earlier version copied it under another verdict: it was never in the pass folder.
                        return None, None
                    if known_pass and _present(fd, review, name):
                        # An earlier attempt moved it and stopped (or ran out of time) before saying so.
                        return MOVED, "already_in_review_folder"
                    return MISSING, "not_in_pass_folder"
                with inspection.child_directory(fd, review) as dest:
                    os.replace(name, name, src_dir_fd=source, dst_dir_fd=dest)
                return MOVED, None
            finally:
                if source is not None:
                    os.close(source)
                if fd != output:
                    os.close(fd)
    except ApiV2Error as exc:
        return FAILED, exc.code
    except OSError as exc:
        return FAILED, type(exc).__name__


def _present(parent, folder, name):
    try:
        os.stat(os.path.join(folder, name), dir_fd=parent, follow_symlinks=False)
        return True
    except OSError:
        return False


def _bounded(project, row, known_pass):
    """One move with a time limit. Returns its (state, detail), or (PENDING, None) to leave the row as it is."""
    with _guard:
        earlier = _stuck.get(row["folder"])
        if earlier is not None and earlier.is_alive():
            return FAILED, "timeout"  # the folder has still not answered an earlier move
        _stuck.pop(row["folder"], None)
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
            _stuck[row["folder"]] = thread
        return FAILED, "timeout"
    return answer[0]


def _carry_out(project, retry):
    """One pass over the project's queue, in the mover's thread and with no lock held during a move."""
    directory = store.v2_dir(project)
    states = (PENDING, FAILED) if retry else (PENDING,)
    with decision_records.connection(directory) as db:
        marks = ",".join("?" * len(states))
        rows = [dict(zip(("run", "pid", "name", "photo", "folder", "state", "reason"), row)) for row in db.execute(
            f"select run,pid,name,photo,folder,state,reason from mes.live_copy_returns where state in ({marks}) order by at",
            states)]
        rows += [dict(zip(("run", "pid", "name", "photo", "folder", "state", "reason", "snapshot"), row))
                 for row in db.execute(f"""select run,pid,name,photo,folder,state,reason,snapshot
                                          from mes.export_copy_returns where state in ({marks}) order by at""", states)]
    for row in rows:
        exported_copy = row.get("snapshot") is not None
        # A per-verdict copy recorded the name it gave the file in its pass folder.
        known_pass, row["exact"] = (True, True) if exported_copy else _known_pass(project, row)
        state, detail = _bounded(project, row, known_pass)
        if state == PENDING:
            continue
        at = datetime.now(timezone.utc).isoformat()
        table, key, values = (("export_copy_returns", "run=? and pid=? and snapshot=?",
                               (row["run"], row["pid"], row["snapshot"])) if exported_copy
                              else ("live_copy_returns", "run=? and pid=?", (row["run"], row["pid"])))
        with decision_records.connection(directory) as db:
            db.execute("begin immediate")
            if state is None:
                db.execute(f"delete from mes.{table} where {key}", values)
                continue
            db.execute(f"update mes.{table} set state=?,settledAt=?,detail=? where {key}", (state, at, detail, *values))
            if state == MISSING:
                _notify(db, project, row, at)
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
    """Copies that are not confirmed out of the pass folder, for the operation status.

    A copy that was gone stays here until someone answerable for the project acknowledges it."""
    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return None
    with decision_records.connection(directory) as db:
        # A per-verdict copy's file is shown with the watch copies: it is a pass file that left or has to leave.
        both = """select run,pid,photo,folder,state,at,ackAt from mes.live_copy_returns
                  union all select run,pid,photo,folder,state,at,ackAt from mes.export_copy_returns"""
        counts = dict(db.execute(f"""select case when state=? and ackAt is not null then 'acknowledged' else state end,
                                     count(*) from ({both}) group by 1""", (MISSING,)))
        waiting = counts.get(FAILED, 0) + counts.get(PENDING, 0)
        if not counts.get(MISSING) and not waiting:
            return None
        rows = db.execute(f"""select run,pid,photo,folder,state,at from ({both})
                              where (state=? and ackAt is null) or state in (?,?) order by at desc, run, pid limit ?""",
                          (MISSING, FAILED, PENDING, SHOWN)).fetchall()
    return dict(missing=counts.get(MISSING, 0), waiting=waiting, moved=counts.get(MOVED, 0),
                acknowledged=counts.get("acknowledged", 0),
                items=[dict(run=run, photoId=pid, name=photo, folder=folder,
                            state=MISSING if state == MISSING else "waiting", at=at)
                       for run, pid, photo, folder, state, at in rows])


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

    Only a copy recorded as gone can be acknowledged. One that still waits to be moved is in the pass
    folder, and no note makes that safe."""
    at = datetime.now(timezone.utc).isoformat()
    for run, pid in items:
        # The finding is about the part: it covers the watch copy and every per-verdict copy of the photo.
        changed = sum(db.execute(f"""update mes.{table} set ackBy=?,ackAt=?,ackNote=?
                                     where run=? and pid=? and state=? and ackAt is null""",
                                 (actor, at, note, run, pid, MISSING)).rowcount
                      for table in ("live_copy_returns", "export_copy_returns"))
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
    from . import second_check_raise

    second_check_raise.resume(project)   # settle below does it too; this one runs when the queue is empty
    unfinished(project)
    with decision_records.connection(directory) as db:
        if not any(db.execute(f"select 1 from mes.{table} where state in (?,?) limit 1", (PENDING, FAILED)).fetchone()
                   for table in ("live_copy_returns", "export_copy_returns")):
            return 0
    return settle(project, retry=True, wait=None)
