"""Permissions to read server folders, granted on the administrator's screen, belong to one data folder.

The registry file (``inspection-folders.sqlite``) names the folder it belongs to: its path, the folder itself and
the file itself. A restart and an upgrade in place find them unchanged and keep the permissions. In a copy, a
restored backup, a moved folder or a registry brought from elsewhere every permission waits for the
administrator's password again."""

from datetime import datetime, timezone
import json
import os
import struct
import sys
import time
from uuid import uuid4

REGISTRY = "inspection-folders.sqlite"
# What the last check of the permissions found. "unrecorded": a registry of a version that did not name its folder.
RESULTS = ("kept", "moved", "copied", "unrecorded")


def schema(db):
    """The two tables of this file, in the caller's transaction. The registry makes them where it makes all of its
    tables, each time it is opened (``inspection_folders.registry``: a start, a request); an upgrade and a restore
    before they check the permissions (``team_restore.migrate``)."""
    db.execute("create table if not exists data_folder(id integer primary key, place text not null)")
    db.execute("""create table if not exists grants_review(id integer primary key, at text not null, result text not null,
               kept integer not null, waiting integer not null)""")


def _tables(db):
    return {row[0] for row in db.execute("select name from sqlite_schema where type='table'")}


def suspend(db):
    """Every permission waits for the administrator's password. Returns the (id, path) of those that did not yet."""
    if "roots" not in _tables(db):
        return []
    if "pending" not in {row[1] for row in db.execute("pragma table_info(roots)")}:
        db.execute("alter table roots add column pending integer not null default 0")
    granted = [tuple(row) for row in db.execute("select id,path from roots where pending=0")]
    db.execute("update roots set pending=1")
    return granted


def _generation(folder):
    """A folder made after another one was deleted can get its inode number. Linux file systems count the uses."""
    if sys.platform != "linux":
        return None
    import fcntl

    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        return struct.unpack_from("I", fcntl.ioctl(fd, 0x80087601, bytes(8)))[0]  # FS_IOC_GETVERSION
    except OSError:
        return None  # not every file system says
    finally:
        os.close(fd)


def place(data):
    # Not the device number: it can change with a restart. The registry is never opened here: closing it would
    # drop SQLite's own locks on it.
    try:
        registry = os.stat(os.path.join(data, REGISTRY)).st_ino
    except FileNotFoundError:
        registry = None
    return json.dumps([str(data), os.stat(data).st_ino, _generation(data), registry], ensure_ascii=False)


def check(db, data, *, moved=False, always=False):
    """Keep the permissions in the folder they were granted in and suspend them anywhere else, in the caller's
    transaction. ``moved``: the caller knows that the data was restored or has another path. ``always`` records the
    result also when nothing had to be looked at (an upgrade). Returns the recorded result, or None. ``schema`` comes
    first."""
    here = place(data)
    bound = db.execute("select place from data_folder").fetchone()
    result = "moved" if moved else "unrecorded" if bound is None else "kept" if bound[0] == here else "copied"
    if result == "kept" and not always:
        return None
    if result != "kept":
        granted, tables = suspend(db), _tables(db)
        if granted and "audit" in tables:
            for identifier, path in granted:
                db.execute("insert into audit(at,actor,event,folder_id,previous,current) values(?,?,?,?,?,?)",
                           (time.time(), "installation", "suspend_root", identifier, json.dumps(dict(path=path)), "null"))
        if granted and "folder_version" in tables:
            db.execute("update folder_version set revision=? where id=1", (uuid4().hex,))
        db.execute("insert or replace into data_folder(id,place) values(1,?)", (here,))
    if "roots" not in _tables(db):
        return None
    counts = dict(db.execute("select pending<>0,count(*) from roots group by 1"))
    if not counts:
        return None  # nothing was ever granted on the screen
    review = dict(at=datetime.now(timezone.utc).isoformat(), result=result, kept=counts.get(0, 0), waiting=counts.get(1, 0))
    db.execute("insert or replace into grants_review(id,at,result,kept,waiting) values(1,:at,:result,:kept,:waiting)",
               review)
    return review


def last(db):
    if "grants_review" not in _tables(db):
        return None
    row = db.execute("select at,result,kept,waiting from grants_review where id=1").fetchone()
    return row and dict(zip(("at", "result", "kept", "waiting"), row))
