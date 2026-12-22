"""Which input of a project may pass by itself: written by the drift watch, read by every route that lets a photo pass.

Closed is the default. An input is open only while this store says all of the following, and a store that is absent or
cannot be read says none of it:

- the watch confirmed this input for this model (``confirmed``), and what the confirmation belongs to (the designation,
  the number of holds, the comparison baseline, the start of the window) is still the same;
- the watch finished a look at the project in this run of the service, not longer ago than ``STALL`` seconds, and no
  later look failed (``look``); so a start closes every input until the first look is done;
- that look read the ledger the project has now, and the ledger has not lost records since;
- no look found a change that is not stored as a hold yet (``found``).

It is a file of its own because the watch must be able to write what it found while a line request or an inspection
holds the project and its ledger. Every write is one short transaction. A route that lets a photo pass takes the write
lock for its last check and keeps it until its own commit (``commit``): what the watch finds is stored either before that
check, which then sees it, or after the pass was given.

Looks are numbered when they begin (``number``). A look that finishes after a newer one changes nothing, and no look
takes back what another one found: that ends only when the hold is stored or the model is designated again.
"""
import json
import logging
import sqlite3
import time
import uuid
from contextlib import closing, contextmanager

logger = logging.getLogger(__name__)

FILE = "drift-watch.sqlite"
RUN = uuid.uuid4().hex   # this run of the service: times below are its monotonic clock and mean nothing to another run
STALL = 10.              # seconds after which a look no longer speaks for the photos that arrive now
BUSY = 5.                # a write here takes milliseconds; a store that stays locked for this long does not answer
SCHEMA = """
create table if not exists number(id integer primary key check(id=1), last integer not null);
create table if not exists look(id integer primary key check(id=1), number integer not null, model text, run text not null,
    at real not null, failed integer not null, ledger text, seq integer);
create table if not exists confirmed(model text, input text, basis text not null, at text not null,
    primary key(model,input));
create table if not exists found(model text primary key, number integer not null, basis text not null, body text not null);
create table if not exists lost(id integer primary key check(id=1), cause text not null, at text);
"""


class Shut(Exception):
    """The input closed between the judgement and its commit: judge the photo again."""


@contextmanager
def _write(directory, timeout=BUSY):
    with closing(sqlite3.connect(directory / FILE, timeout=timeout, isolation_level=None)) as db:
        db.execute("begin immediate")
        try:
            for statement in SCHEMA.split(";"):
                db.execute(statement)
            yield db
            db.execute("commit")
        except BaseException:
            if db.in_transaction:
                db.execute("rollback")
            raise


def read(directory, db=None):
    """Everything stored, or None where nothing is. Raises ``sqlite3.Error`` when it cannot be read.
    ``db``: the connection that holds the write lock for a commit."""
    if db is None:
        path = directory / FILE
        if not path.is_file():
            return None
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=BUSY,
                                     isolation_level=None)) as own:
            own.execute("begin")   # one moment for all tables
            return read(directory, own)
    if not db.execute("select 1 from sqlite_master where name='lost'").fetchone():
        return None
    look = db.execute("select number,model,run,at,failed,ledger,seq from look").fetchone()
    lost = db.execute("select cause,at from lost").fetchone()
    return dict(
        look=look and dict(zip(("number", "model", "run", "at", "failed", "ledger", "seq"), look)),
        confirmed={(model, key): (basis, at) for model, key, basis, at in db.execute("select * from confirmed")},
        found={model: dict(json.loads(body), number=number, basis=basis)
               for model, number, basis, body in db.execute("select * from found")},
        lost=lost and dict(cause=lost[0], at=lost[1]))


def number(directory):
    """The number of a look that begins now: higher than that of every look that began before."""
    with _write(directory) as db:
        db.execute("insert into number(id,last) values(1,1) on conflict(id) do update set last=last+1")
        return db.execute("select last from number").fetchone()[0]


def _newest(db, look):
    last = db.execute("select number from look").fetchone()
    return last is None or last[0] <= look


def finish(directory, look, model, begun, *, ledger, basis, confirmed, at):
    """The look ``look``, which began at ``begun`` (monotonic), found nothing to hold; what it wrote elsewhere is
    committed. ``confirmed``: the inputs it saw a full window in range on. ``ledger``: ``(id, last record)`` it read."""
    with _write(directory) as db:
        if not _newest(db, look):
            return
        db.execute("insert or replace into look(id,number,model,run,at,failed,ledger,seq) values(1,?,?,?,?,0,?,?)",
                   (look, model, RUN, begun, *(ledger or (None, 0))))
        db.execute("delete from confirmed where model is not ? or basis<>?", (model, basis))
        db.executemany("insert or ignore into confirmed(model,input,basis,at) values(?,?,?,?)",
                       ((model, key, basis, at) for key in confirmed))


def refresh(directory, begun):
    """Nothing was recorded since the last look, which stands: it speaks for this moment too. Written only every few
    seconds, so an idle project costs next to nothing."""
    with _write(directory) as db:
        db.execute("update look set at=? where failed=0 and run=? and at<?", (begun, RUN, begun))


def fail(directory, look, model):
    """The look ``look`` could not be computed. Every input stays closed until a later one can."""
    with _write(directory) as db:
        if _newest(db, look):
            old = db.execute("select ledger,seq from look").fetchone() or (None, 0)
            db.execute("insert or replace into look(id,number,model,run,at,failed,ledger,seq) values(1,?,?,?,?,1,?,?)",
                       (look, model, RUN, time.monotonic(), *old))


def find(directory, look, model, basis, body):
    """The look ``look`` found a change that calls for a hold. Stored before anything else is tried; what an earlier look
    found on the same basis stays as it is."""
    with _write(directory) as db:
        db.execute("insert into found(model,number,basis,body) values(?,?,?,?) "
                   "on conflict(model) do update set number=excluded.number, basis=excluded.basis, body=excluded.body where basis<>excluded.basis",
                   (model, look, basis, json.dumps(body)))


def settle(directory, model, basis):
    """What was found on ``basis`` is stored as a hold, or its designation has ended."""
    with _write(directory) as db:
        db.execute("delete from found where model=? and basis=?", (model, basis))


def lose(directory, cause, at=None):
    """Nothing confirmed so far stands any more, because of ``cause`` (``restored``: from the backup of ``at``)."""
    try:
        with _write(directory) as db:
            _forget(db, cause, at)
    except sqlite3.DatabaseError as exc:
        if isinstance(exc, sqlite3.OperationalError):
            raise
        logger.warning("Drift watch store unreadable, started again: %s", exc)
        for suffix in ("", "-journal", "-wal", "-shm"):
            (directory / (FILE + suffix)).unlink(missing_ok=True)
        with _write(directory) as db:
            _forget(db, cause, at)


def _forget(db, cause, at):
    db.execute("delete from look")
    db.execute("delete from confirmed")
    db.execute("insert or replace into lost(id,cause,at) values(1,?,?)", (cause, at))


def recovered(directory):
    """The window that follows a loss has begun (``drift_watch._begin``)."""
    with _write(directory) as db:
        db.execute("delete from lost")


def restored(projects, at):
    """After a restore every input of every project counts as not confirmed. ``at``: the time of the backup."""
    for folder in sorted(projects.glob("*/v2")):
        if not folder.is_symlink() and not folder.parent.is_symlink() and (folder / "catalog.sqlite").is_file():
            lose(folder, "restored", at)


def looking(facts):
    """Whether somebody watches this project now: the last look succeeded, in this run and a moment ago."""
    look = (facts or {}).get("look")
    return bool(look and not look["failed"] and look["run"] == RUN and time.monotonic() - look["at"] <= STALL)


class Commit:
    """The last check of a route before it commits. Holds the store from the check on, until the commit is done."""

    def __init__(self, directory):
        self.directory, self.db = directory, None

    def shut(self, closed):
        """``closed(gate)``: the route's own question, asked again while nothing can be written here."""
        if self.db is None:
            try:
                self.db = sqlite3.connect(self.directory / FILE, timeout=BUSY, isolation_level=None)
                self.db.execute("begin immediate")
            except sqlite3.Error:
                logger.warning("Drift watch store does not answer; the photo is not passed", exc_info=True)
                return True
        return bool(closed(self.db))

    def close(self):
        if self.db is not None:
            self.db.close()   # the lock wrote nothing
            self.db = None


@contextmanager
def commit(directory):
    """Around the transaction of a pass. Enter it before that transaction, so that it ends after its commit."""
    held = Commit(directory)
    try:
        yield held
    finally:
        held.close()
