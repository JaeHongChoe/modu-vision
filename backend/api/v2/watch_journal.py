"""The intake of one folder watch in a file of its own: what was found, what was secured and what waits to be judged.

``run.sqlite`` is written together with the decision ledger of the project, so whoever writes a verdict can hold it while
waiting for the ledger. The looks into the folder must not wait for that: they write here alone. The worker takes a
secured photo from here into ``run.sqlite`` and deletes its row afterwards; ``key`` stands in both, so a service that
ends between the two makes no second record of the photo (``watch._already_taken``)."""
from contextlib import closing
import sqlite3
import uuid

from . import read_form, record_wait

FILE = "intake.sqlite"
MOVED = ("arrivals", "watch_superseded", "arrival_seen", "watch_marker_count")


class Journal(sqlite3.Connection):
    ended = None   # the event of the worker whose look this is: afterwards the look stores nothing (watch._unless_paused)


def connect(root, ended=None):
    db = sqlite3.connect(root / FILE, timeout=30, factory=Journal)
    db.row_factory, db.ended = sqlite3.Row, ended
    return db


def _ready(db):
    return db.execute("select 1 from sqlite_master where name='intake'").fetchone() is not None


def open_for(root, run, ended=None):
    """The intake of this inspection. One that an earlier version began gets what stands in ``run.sqlite`` so far."""
    from . import watch
    db = connect(root, ended)
    try:
        if not _ready(db):
            _create(db, run, watch)
        watch._ensure_publications(db)
        return db
    except BaseException:
        db.close()
        raise


def _create(db, run, watch):
    db.execute("begin immediate")
    if _ready(db):
        db.rollback()
        return
    db.execute("""create table arrivals(name text primary key, signature text, due real, attempts integer, done integer,
                  previous_digest text)""")
    db.execute("create table arrival_seen(name text primary key, body text)")
    db.execute("create table watch_marker_count(id integer primary key, waiting integer)")
    db.execute("create table watch_state(paused integer not null)")
    db.execute("insert into watch_state values(?)", (run.execute("select paused from watch_state").fetchone()[0],))
    for statement in watch._missing_publications(db):
        db.execute(statement)
    db.execute("create index open_arrivals on arrivals(name) where done!=1")
    there = {row[0] for row in run.execute("select name from sqlite_master where type='table'")}
    for table in MOVED:
        if table not in there:
            continue
        own = {row[1] for row in db.execute(f"pragma table_info({table})")}
        names = [row[1] for row in run.execute(f"pragma table_info({table})") if row[1] in own]
        db.executemany(f"insert into {table}({','.join(names)}) values({','.join('?' * len(names))})",
                       (tuple(row) for row in run.execute(f"select {','.join(names)} from {table}").fetchall()))
    for number, in db.execute("select id from watch_superseded where key is null").fetchall():
        db.execute("update watch_superseded set key=? where id=?", (uuid.uuid4().hex, number))
    seen = (run.execute("select count(*) from photos").fetchone()[0]
            + (watch._skipped(run) if "watch_skips" in there else 0)
            + db.execute("select count(*) from arrivals where done!=1").fetchone()[0]
            + db.execute("select count(*) from watch_superseded").fetchone()[0])
    db.execute("create table intake(id integer primary key check(id=1), seen integer not null)")
    db.execute("insert into intake values(1,?)", (seen,))
    db.commit()


def set_paused(root, paused):
    """The looks obey the flag here. Before the first look of the worker there is no file, and it copies the flag."""
    if (root / FILE).is_file():
        with closing(connect(root)) as db, db:
            if _ready(db):
                db.execute("update watch_state set paused=?", (int(bool(paused)),))


def snapshot(root):
    """What the pages are told, read in one moment and before ``run.sqlite``: a photo that is taken over meanwhile is found
    there by its key (``watch.waiting_counts``). None: the inspection has no file of this kind (yet)."""
    from . import watch
    path = root / FILE
    if not path.is_file():
        return None
    limit = record_wait.seconds(root.parent.parent, 30)
    with closing(read_form.open_file(path, timeout=limit) if read_form.active() else
                 sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=limit)) as db:
        db.execute("begin")
        if not _ready(db):
            return None
        found, kept, oldest = db.execute("""select count(*)-count(spool),count(spool),min(case when done=0 then coalesce(seen,due) end)
                                            from arrivals where done!=1""").fetchone()
        return dict(seen=db.execute("select seen from intake").fetchone()[0], unsecured=found, secured=kept, oldest=oldest,
                    open=db.execute("select count(*) from arrivals where done=0").fetchone()[0],
                    marker=watch.waiting_for_marker(db),
                    queue=[(key, bool(lost), since) for key, lost, since in db.execute(
                        f"select key,{watch.LOST},seen from watch_superseded")])
