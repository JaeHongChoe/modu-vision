"""The intake of one folder watch in a file of its own: what was found, what was secured and what waits to be judged.

``run.sqlite`` is written together with the decision ledger of the project, so whoever writes a verdict can hold it while
waiting for the ledger. The looks into the folder must not wait for that: they write here alone. The worker takes a
secured photo from here into ``run.sqlite`` and deletes its row afterwards; ``key`` stands in both, so a service that
ends between the two makes no second record of the photo (``watch._already_taken``)."""
from contextlib import closing
import re
import sqlite3
import uuid

from backend.engine.sqlite_wal import use_wal
from . import read_form, record_wait, stored_values

FILE = "intake.sqlite"
MOVED = ("arrivals", "watch_superseded", "arrival_seen", "watch_marker_count")


# A number that ``watch._ticket`` can have given: its name has room for twelve digits.
GIVEN = "(typeof(given)='integer' and given between 0 and 999999999998)"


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
    watch.recover(root, run)
    db = connect(root, ended)
    try:
        use_wal(db)   # while thousands of photos are secured one by one, the pages still read how far behind the watch is
        if not _ready(db):
            _create(db, run, watch)
        watch._ensure_publications(db)
        watch.recover_intake(root, db)   # first: what is counted below is what waits after it (Z74)
        _agree(root, db, run, watch)
        watch.no_later_than_now(root, run, db)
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
    db.execute("""create table intake(id integer primary key check(id=1), seen integer not null, given integer not null,
                  unknown integer not null)""")
    db.execute("insert into intake values(1,0,0,0)")   # counted and stored in ``_agree``: nobody reads it before


def _agree(root, db, run, watch):
    """One of the two files can come back older than the other: from a backup of a running service, which copies the intake
    first, or by hand. The tickets say what each of them knows, and every photo is counted once:

    - The inspection does not know a photo that was handed over to it. Its row waits again: the file is judged when it is still
      in the folder, and is told as lost with its name and time when it is not (``_scan``). A photo whose name another one has
      by now is told as lost at once.
    - The intake still waits with a photo that the inspection has: that one is finished here.
    - The inspection has a photo whose ticket this intake never gave: it came and was handed over after the intake was copied.
      It gets its finished row here (``_known_elsewhere``), so that its file, when it is still in the folder, is no new photo."""
    queue = db.execute("select key from watch_superseded").fetchall()
    columns = {table: {row[1] for row in run.execute(f"pragma table_info({table})")} for table in ("snapshots", "watch_skips")}
    known = {row[0] for table, there in columns.items() if "arrival" in there
             for row in run.execute(f"select arrival from {table} where arrival is not null")}
    waiting = {row[0] for row in queue}
    gone = [row for row in db.execute("select * from arrivals where done=1 and key is not null")
            if row["key"] not in known and row["key"] not in waiting]
    for row in gone:
        name, seen = watch.handed_over(row["name"]), row["due"] if row["seen"] is None else row["seen"]
        if row["signature"] and name == row["name"]:
            # The number of a ticket says what an earlier reading knew. One of an earlier version has none.
            key = row["key"] if _numbered(row["key"]) else watch._ticket(db)
            db.execute("""update arrivals set done=0,ticket=?,key=null,seen=?,due=?,attempts=0,previous_digest=null,spool=null,
                          digest=null,linked=null,cause=null,returned=null,unread=null,absent=null,keeping=null,whole=null,
                          ends=null,unknown=null where name=?""", (key, seen, seen, name))
            continue
        db.execute("""insert into watch_superseded(name,signature,seen,reason,at,key,restore_hold,driftSeen)
                      values(?,?,?,?,?,?,?,?)""", (name, None, seen, watch.REPLACED, watch.clock(root).now(), row["key"],
                                                   row["restore_hold"], row["driftSeen"]))
        waiting.add(row["key"])
        if name != row["name"]:
            db.execute("delete from arrivals where name=?", (row["name"],))
        else:
            db.execute("update arrivals set key=null where name=?", (name,))
    _known_elsewhere(root, db, run, watch, columns)
    if gone:
        db.execute("delete from arrival_seen where name=''")   # they came at some moment since the start of the watch
    for name, ticket in db.execute("select name,ticket from arrivals where done!=1 and ticket is not null").fetchall():
        if ticket in known:   # a copy it still names is tidied with the others (``clean_spool``)
            digest = run.execute("""select digest from snapshots where arrival=?1 or pid=
                                    (select original_pid from watch_skips where arrival=?1)""", (ticket,)).fetchone()
            db.execute("""update arrivals set done=1,key=ticket,previous_digest=?,spool=null,digest=null,linked=null,returned=null,
                          unread=null,keeping=null where name=?""", (digest and digest[0], name))
    seen = (run.execute("select count(*) from photos").fetchone()[0] + len(waiting - known)
            + (watch._skipped(run) if columns["watch_skips"] else 0)
            + db.execute("select count(*) from arrivals where done!=1").fetchone()[0])
    db.execute("update intake set seen=? where seen!=?", (seen, seen))
    own = {row[0] for row in db.execute("select ticket from arrivals where ticket is not null")}
    given = max((int(key[1:13]) for key in known | waiting | own if _numbered(key)), default=0)
    db.execute(f"update intake set given=? where given<? or not {GIVEN}", (given, given))   # a photo of the inspection keeps its number
    db.commit()


def _known_elsewhere(root, db, run, watch, columns):
    given = db.execute(f"select case when {GIVEN} then given end from intake").fetchone()[0]
    own = {key for row in db.execute("select key,ticket from arrivals") for key in row if key} | {
        key for key, in db.execute("select key from watch_superseded")}
    later = []
    if "arrival" in columns["snapshots"]:
        later += run.execute("""select arrival,name,digest,receivedAt from snapshots join photos on photos.id=pid
                                where arrival>=? and arrival<'u'""", (f"t{(given or 0) + 1:012d}-",)).fetchall()
    if "arrival" in columns["watch_skips"]:
        later += run.execute("""select k.arrival,k.name,s.digest,k.seen from watch_skips k left join snapshots s on s.pid=k.original_pid
                                where k.arrival>=? and k.arrival<'u'""", (f"t{(given or 0) + 1:012d}-",)).fetchall()
    # In the order in which they were seen: the last one under a name is the one whose file can still be there.
    for ticket, name, digest, seen in sorted(map(tuple, later), key=lambda row: row[0]):
        if ticket in own or not _numbered(ticket) or not isinstance(name, str):
            continue
        row = db.execute("select * from arrivals where name=?", (name,)).fetchone()
        now = watch.clock(root).now()
        if row is not None and row["done"] != 1:   # another photo waited under this name: that one was replaced
            watch._supersede(db, name, row, watch.REPLACED, now, 0)
            row = db.execute("select * from arrivals where name=?", (name,)).fetchone()
        watch._name_taken(db, name, row)
        seen = stored_values.moment(seen)
        db.execute("""insert or replace into arrivals(name,signature,due,attempts,done,previous_digest,seen,key,absent)
                      values(?,'',?,0,1,?,?,?,?)""", (name, seen or now, digest, seen, ticket, watch.ELSEWHERE))


def _numbered(key):
    """Is this a ticket of ``watch._ticket``? An earlier version gave its photos other keys."""
    return isinstance(key, str) and re.match("t[0-9]{12}-", key) is not None


def set_paused(root, paused):
    """The looks obey the flag here. Before the first look of the worker there is no file, and it copies the flag."""
    if (root / FILE).is_file():
        with closing(connect(root)) as db, db:
            if _ready(db):
                db.execute("update watch_state set paused=?", (int(bool(paused)),))
                db.execute(f"pragma user_version={turn(db) + 1}")


def turn(db):
    """Counts the pauses and resumes of this watch: what a look met belongs to the one in which it began."""
    return db.execute("pragma user_version").fetchone()[0]


def snapshot(root):
    """What the pages are told, read in one moment and before ``run.sqlite``: a photo that is taken over meanwhile is found
    there by its key (``watch.waiting_counts``). None: the inspection has no file of this kind (yet)."""
    from . import watch
    path = root / FILE
    if not path.is_file():
        return None
    limit, clock = record_wait.seconds(root.parent.parent, 30), watch.clock(root)
    before = clock.debt("intake")
    with closing(read_form.open_file(path, timeout=limit) if read_form.active() else
                 sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=limit)) as db:
        db.execute("begin")
        if not _ready(db):
            return None
        named = "ticket" in {row[1] for row in db.execute("pragma table_info(arrivals)")}   # else of an earlier version
        asks = "unknown" in {row[1] for row in db.execute("pragma table_info(intake)")}
        seen, given, unknown = db.execute(
            f"select seen,{f'case when {GIVEN} then given end' if named else 0},{'unknown' if asks else 'null'} from intake").fetchone()
        noted = db.execute("select 1 from sqlite_master where name='watch_kept'").fetchone()
        # What came after a number that nobody can read is not known either
        found = dict(seen=None if given is None else stored_values.count(seen), given=given or 0, unknown=stored_values.count(unknown),
                    kept=db.execute("select count(*) from watch_kept").fetchone()[0] if noted else None, marker=watch.waiting_for_marker(db),
                    # (ticket, has it a copy, first seen, was its marker taken back)
                    waiting=[tuple(row) for row in db.execute(
                        f"select {'ticket' if named else 'null'},spool is not null,coalesce(seen,due),done=2 from arrivals where done!=1")],
                    queue=[(key, bool(lost), since) for key, lost, since in db.execute(
                        f"select key,{watch.LOST},seen from watch_superseded")])
        return dict(found, late=clock.still("intake", before))   # how much too late these times are (``watch._Clock``)
