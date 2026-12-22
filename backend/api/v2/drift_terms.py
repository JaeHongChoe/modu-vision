"""The drift watch computed where a pass is stored, instead of by a loop beside it.

NOT CONNECTED YET (step 1 of docs/rebuild/design-drift-smallest-2026-12-22.md): nothing in the product calls this
module, and the watch in ``drift_watch`` still decides alone.

Three tables in the decision ledger, only ever added to:

- ``watch_term``: a term is the time during which one operating model, with one basis (designation, model file, region,
  policy, limits) and one reference, may pass photos by itself. The last row is the only one in force. A term ends once,
  by the photo that found a change or by the row that follows it, and never opens again. A term that must not lift a
  hold begins ended and hands the hold on.
- ``watch_intake``: one row per photo the server took in that could pass by itself, written at the receipt. It ties the
  photo to the term it was received under, and an input to the one source it has. How it ended (judged, or settled as
  saying nothing) is added to it once. A row that never ended is a lost photo.
- ``watch_photo``: one row per judged photo, with what was measured on it and whether it was allowed to pass.

Every write that adds something has a number (``step``), and every row it adds carries a running digest: of the digest
before it and of what is stored now. A receipt carries two, of the receipt and of its end; the second covers the photo's
row and the end of the term when the photo closed it. So the last digest names everything stored up to it.

Everything that writes, and everything that hands a pass out, happens inside ``writing``: it takes the project's lock and
the ledger's write lock itself, takes one verdict or one new term, looks at the rows again, tells the settings where the
ledger is about to be, and commits.

- ``receive``: a photo came in.
- ``gate``: may this photo pass by itself? Adds its row, and ends the term when the input has changed severely.
- ``leave``: may these stored passes be handed out now?
- ``begin``: starts a term.
- ``migrate``: the only function that creates or repairs the tables.

``gate`` and ``leave`` look at an input through one function (``_look``): its last 200 judged photos, by themselves and
with the newest one, two, ... of the photos that were lost in between, up to all of them. The strictest of these counts.
So a loss, and one more loss, can only add re-checks; what lowers a caution is new judged photos, or a new term.

The project's settings, a different file, hold the ``anchor``: the number and the digest of the last write. They are
written first and the ledger commits second, so the ledger can never hold a write the settings do not name. Only a ledger
that ends with exactly that write lets anything pass: not one after a stop between the two, not an earlier copy, not a
later one beside older settings. Where a difference is seen, the settings take a mark that stays, whatever file comes
next, until a new term takes the hold over, and only a person ends that. The settings also hold how many receipts the
ledger should have, so that the release can name how many photos may be missing.
Whatever is missing, unknown, damaged or cannot be computed means no pass.
The tables are protected against the product's own statements, not against a person who has the file.
"""
import hashlib
import json
import logging
import re
import sqlite3
import time
import uuid
from bisect import bisect_left, bisect_right
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache, wraps
from itertools import accumulate
from math import isfinite, isqrt
from pathlib import Path

from . import drift_measures as dm, store
from .drift_reference import FEATURES, SAMPLE, VERSION as REFERENCE_VERSION
from .drift_watch import (GAP_SHARE, IDLE_DAYS, MIN_REFERENCE, MIN_WINDOW, PSI_CAUTION, PSI_SEVERE, SHARE_CAUTION,
                          SHARE_SEVERE, WINDOW, _level, _summary)

logger = logging.getLogger(__name__)
VERSION = 1
IDLE = IDLE_DAYS * 86400   # an input that paused for longer is looked at afresh
CLOCK_SLACK = 300          # a clock set back by more than this: the photos before it say nothing about now
LINE_ANSWERED = 60         # a line request is answered within 30 seconds or never (timeoutSeconds of the line API)

# Why a term began.
DESIGNATED, RELEASED, REFERENCED, UPDATED, RESTORED, UNDESIGNATED, MIGRATED, REPAIRED = (
    "designated", "released", "referenced", "updated", "restored", "undesignated", "migrated", "repaired")
# Why it ended: a change was found, another term followed, or it began ended.
DRIFT, REPLACED, HELD = "drift", "replaced", "held"
# What a hold waits for. A drift hold also ends when a person designates another model; a restore hold never does.
BY_DRIFT, BY_RESTORE = "drift", "restore"
# Where a photo came from. No other source ever earns an automatic pass: an upload, a folder inspected once, a line
# request without a key, a commissioning request.
LIVE, LINE = "live", "line"
# Why a photo may not pass or leave.
NO_TERM, UNSOUND, SEPARATED, OTHER_BASIS = "no_term", "ledger_unsound", "separated", "other_basis"
SOURCE, ADMISSION, REPEATED, OTHER_PHOTO, CLOSED = "source", "admission", "repeated", "other_photo", "closed"
CHANGED, NO_REFERENCE, FAILED, COLLECTING = "changed", "no_reference", "calculation_failed", "collecting"
CAUTION, GAPS, OVERTAKEN, UNMEASURED = "caution", "gaps", "overtaken", "unmeasured"
OUTSIDE, NO_CANDIDATE, NOT_ALLOWED = "outside", "no_candidate", "not_allowed"
SOURCE_MISMATCH = "source_mismatch"
INCOMPLETE, UNNOTED = "incomplete", "settings_unwritable"

# On trunk this is ``opinions.NOBODY`` (fx-verdictout-1); use that one from step 2 on.
NOBODY = ("process-token", "server")

# What a measure can be at all. Brightness and contrast are the mean and the standard deviation of 8-bit grey values,
# sharpness the variance of 8-bit edge values, pixels the size of a picture with at least 3 on each side (a smaller one
# is not measured).
POSSIBLE = dict(score=(0, 1), brightness=(0, 255), contrast=(0, 127.5), sharpness=(0, 127.5 ** 2), pixels=(9, 2 ** 40))
_VALUES = ("score", *FEATURES)
_LOST = (None,) * len(_VALUES)


class Stale(Exception):
    """The term, or the settings, are not the ones the request was made for."""


class Refused(Stale):
    """The request can never start a term as it is."""


class Unnoted(RuntimeError):
    """The settings could not be told, so nothing of the block is stored: there is no receipt, no verdict, no pass."""
    reason = UNNOTED


@dataclass(frozen=True)
class Term:
    id: int
    uid: str
    version: int
    before: str | None      # the term that was the last one until this one
    model: str | None
    basis: str | None
    reference: str | None
    hold: str | None        # the term that started the hold nobody has released yet; its own uid when it did
    holdKind: str | None
    olderHold: int | None   # the number of a hold of the watch before this one
    cause: str
    actor: str | None
    note: str | None
    request: str
    missing: int            # receipts the settings knew of and the ledger lacked when this term began; a release names them
    at: float
    step: int               # the number of the write that began it, and the digest of everything up to it
    chain: str
    ended: float | None
    endedCause: str | None
    photo: str | None       # what ended it by a change: the photo, its input and the receipts of the window it closed
    input: str | None
    first: int | None
    last: int | None
    allowed: int | None     # how many photos of that window had been allowed to pass


_TERM = tuple(Term.__dataclass_fields__)
_ENDING = ("ended", "endedCause", "photo", "input", "first", "last", "allowed")
_BEGINNING = tuple(c for c in _TERM if c not in _ENDING)


@dataclass(frozen=True)
class Photo:
    """One judged operating photo. ``intake``: the number ``receive`` gave it. ``model`` and ``basis``: what the
    verdict was made with. ``values``: the defect score and the four image measures; what could not be measured is absent
    or None. ``candidate``: whether the model itself would pass it."""
    id: str
    model: str
    basis: str
    input: str
    source: str
    request: str
    part: str | None
    intake: str | None
    digest: str | None
    values: dict | None
    candidate: bool


@dataclass(frozen=True)
class Answer:
    allowed: bool
    reason: str | None = None
    level: int | None = None
    seq: int | None = None
    ended: str | None = None    # the term this photo ended


@dataclass(frozen=True)
class Receipt:
    """What ``receive`` answers: the number of the receipt, or why there is none. Without one the photo gets no pass."""
    intake: str | None
    reason: str | None = None

    def __bool__(self):
        return self.intake is not None


@dataclass(frozen=True)
class Begun:
    term: Term
    settings: dict              # what the settings hold now


# ---------------------------------------------------------------- tables

TABLES = ("watch_term", "watch_intake", "watch_photo")


def _create(db):
    db.execute("""create table mes.watch_term(
        id integer primary key autoincrement check(id>0), uid text not null unique, version integer not null, before text,
        model text, basis text, reference text, hold text, holdKind text check(holdKind in ('drift','restore')),
        olderHold integer, cause text not null, actor text, note text, request text not null unique check(trim(request)<>''),
        missing integer not null check(missing>=0), at real not null, step integer not null unique check(step>0),
        chain text not null, ended real, endedCause text, photo text, input text, first integer, last integer, allowed integer,
        check((ended is null)=(endedCause is null)), check((hold is null)=(holdKind is null)),
        check(hold is null or ended is not null), check((model is null)=(basis is null)))""")
    # ``endStep`` and ``endChain``: the write that judged the photo or settled the receipt.
    db.execute("""create table mes.watch_intake(
        id integer primary key autoincrement check(id>0), uid text not null unique, term integer not null,
        input text not null, source text not null check(source in ('live','line')),
        request text not null unique check(trim(request)<>''), part text, at real not null, settled text,
        step integer not null check(step>0), chain text not null, endStep integer unique check(endStep>0), endChain text,
        unique(input,id), unique(step,id), check((endStep is null)=(endChain is null)),
        check(settled is null or endStep is not null))""")
    db.execute("""create table mes.watch_photo(
        seq integer primary key autoincrement check(seq>0), id text not null unique, term integer not null,
        input text not null, intake integer not null unique, digest text, at real not null,
        allowed integer not null check(allowed in (0,1)),
        score real, brightness real, contrast real, sharpness real, pixels real,
        check(allowed=0 or digest is not null and trim(digest)<>'' and score is not null))""")
    # Only the receipts that ended: the newest of them is found without reading those that wait behind it.
    db.execute("create index mes.watch_intake_input on watch_intake(term,input,id) where endStep is not null")
    db.execute("create index mes.watch_photo_input on watch_photo(term,input,intake)")
    db.execute("create index mes.watch_photo_digest on watch_photo(term,digest)")


def _protect(db):
    """A row with a key that exists is refused before it is written: REPLACE would otherwise remove the first one
    without asking the delete triggers (``recursive_triggers`` is off, and is the whole connection's setting)."""
    db.execute("""create trigger mes.watch_term_added before insert on watch_term
        when exists(select 1 from watch_term where ended is null or uid=new.uid or request=new.request or step=new.step
                    or new.id<>-1 and id>=new.id)
          or new.before is not (select uid from watch_term order by id desc limit 1)
        begin select raise(abort,'a term follows the ended last one'); end""")
    same = " and ".join(f"new.{c} is old.{c}" for c in _BEGINNING)
    db.execute(f"""create trigger mes.watch_term_once before update on watch_term
        when old.ended is not null or new.ended is null or not ({same})
        begin select raise(abort,'a term ends once and is never changed'); end""")
    db.execute("""create trigger mes.watch_intake_added before insert on watch_intake
        when new.term is not (select max(id) from watch_term) or new.settled is not null or new.endStep is not null
          or exists(select 1 from watch_intake where uid=new.uid or request=new.request or new.id<>-1 and id>=new.id)
          or new.source is not coalesce((select source from watch_intake where input=new.input order by id limit 1),
                                        new.source)
        begin select raise(abort,'a photo is received once, under the last term and the one source of its input'); end""")
    db.execute("""create trigger mes.watch_intake_once before update on watch_intake
        when old.endStep is not null or new.endStep is null or new.id is not old.id or new.uid is not old.uid
          or new.term is not old.term or new.input is not old.input or new.source is not old.source
          or new.request is not old.request or new.part is not old.part or new.at is not old.at
          or new.step is not old.step or new.chain is not old.chain
          or exists(select 1 from watch_intake where endStep=new.endStep)
          or (new.settled is null)<>exists(select 1 from watch_photo where intake=old.id)
        begin select raise(abort,'a receipt ends once and is never changed'); end""")
    db.execute("""create trigger mes.watch_photo_added before insert on watch_photo
        when new.term is not (select max(id) from watch_term)
          or new.allowed=1 and (select ended from watch_term where id=new.term) is not null
          or not exists(select 1 from watch_intake where id=new.intake and term=new.term and input=new.input
                        and endStep is null)
          or exists(select 1 from watch_photo where id=new.id or intake=new.intake or new.seq<>-1 and seq>=new.seq
                    or term=new.term and digest=new.digest)
        begin select raise(abort,'a photo is judged once, and only the open last term takes a pass'); end""")
    db.execute("""create trigger mes.watch_photo_once before update on watch_photo
        begin select raise(abort,'a watched photo is never changed'); end""")
    for table in TABLES:
        db.execute(f"""create trigger mes.{table}_kept before delete on {table}
            begin select raise(abort,'the drift watch removes nothing'); end""")


def _stored(db):
    """Everything the ledger has on the three tables, as SQLite keeps it."""
    return frozenset(db.execute("select type,name,tbl_name,sql from mes.sqlite_master where tbl_name in (?,?,?)", TABLES))


@lru_cache(maxsize=1)
def _expected():
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("attach ':memory:' as mes")
        _create(db)
        _protect(db)
        return _stored(db)


def migrate(db, *, now=None, known=None, note=None):
    """Give the ledger the tables of this version. Called where a project is opened, updated or restored; nothing else
    creates or changes them. Returns whether it repaired something.

    Tables that are not exactly these (a trigger, an index or a column differs) cannot have protected their rows: the rows
    that still fit are taken over and a restore hold follows. The old table goes only when every column and every row of
    it is in the new one; otherwise it stays beside it. ``known``, ``note``: the settings, as for ``writing``; a repair
    marks them, so that the hold does not depend on the file that was repaired."""
    if db.in_transaction:
        raise RuntimeError("the migration takes the transaction itself")
    with _project(db):
        db.execute("begin immediate")
        try:
            found = _stored(db)
            damaged = bool(found) and found != _expected()
            if damaged:
                _repair(db, found, time.time() if now is None else now)
                if note is not None:
                    note(_mark(db, known))
            elif not found:
                _create(db)
                _protect(db)
            db.execute("commit")
        except BaseException:
            if db.in_transaction:
                db.execute("rollback")
            raise
    return damaged


def _repair(db, found, now):
    for kind, name, _, sql in found:
        if sql and kind in ("trigger", "index"):
            db.execute(f'drop {kind} mes."{name}"')
    aside = {}
    for table in TABLES:
        if any(kind == "table" and name == table for kind, name, *_ in found):
            aside[table] = f"aside_{table}_{uuid.uuid4().hex[:8]}"
            db.execute(f"alter table mes.{table} rename to {aside[table]}")
    _create(db)
    for table, old in aside.items():
        had = [row[1] for row in db.execute(f"pragma mes.table_xinfo({old})")]
        new = [row[1] for row in db.execute(f"pragma mes.table_info({table})")]
        both = [name for name in new if name in had]
        whole = set(had) <= set(new)
        if both:
            columns = ",".join(both)
            db.execute(f"insert or ignore into mes.{table}({columns}) select {columns} from mes.{old} order by 1")
            count = [db.execute(f"select count(*) from mes.{name}").fetchone() for name in (table, old)]
            whole = whole and count[0] == count[1] and not db.execute(
                f"select 1 from (select {columns} from mes.{old} except select {columns} from mes.{table}) limit 1").fetchone()
        if whole:
            db.execute(f"drop table mes.{old}")
    last = current(db)
    if last:
        db.execute("update mes.watch_term set ended=?,endedCause=? where ended is null and id<?", (now, REPLACED, last.id))
    _protect(db)
    whole = last is not None and last.model is not None
    step, chain = _head(db)
    _append(db, last, now, lambda *stored: (step + 1, _digest(chain, *stored)), model=last.model if whole else None,
            basis=last.basis if whole else None, reference=last.reference if whole else None, cause=REPAIRED,
            request=f"repair-{uuid.uuid4().hex}", hold=None, kind=BY_RESTORE, missing=last.missing if last and last.hold else 0)


def _read(db, sql, values=()):
    """None when the ledger has no such table or column: then there is no term."""
    try:
        return db.execute(sql, values).fetchone()
    except sqlite3.OperationalError as exc:
        if "no such" in str(exc):
            return None
        raise


def current(db, *, where="", values=()):
    row = _read(db, f"select {','.join(_TERM)} from mes.watch_term {where} order by id desc limit 1", values)
    return Term(*row) if row else None


def _one(cursor):
    """A write that did not happen is an error that takes the transaction with it."""
    if cursor.rowcount != 1:
        raise RuntimeError("the ledger did not take the row")
    return cursor


# ---------------------------------------------------------------- the transaction

def _project(db):
    """The lock of the project whose ledger is attached here (the same one ``store.project_lock`` gives everyone)."""
    path = next((row[2] for row in db.execute("pragma database_list") if row[1] == "mes"), None)
    if not path:
        raise RuntimeError("no ledger file is attached")
    return store.project_lock(dict(project_dir=Path(path).parent.parent))


_OPEN = {}      # id(connection): the one write that goes on there


# What a caller may not send: the block begins and ends the transaction. SQLite skips blanks and comments before a word.
_CONTROL = re.compile(r"(?:[\s;\ufeff]|--[^\n]*(?:\n|$)|/\*.*?(?:\*/|$))*(?:begin|commit|end|rollback|savepoint|release)\b",
                      re.IGNORECASE | re.DOTALL)


class Rows:
    """The cursor of a statement of the block. A statement can fail at any row it is asked for, so it is watched until
    the block ends; then it is closed."""

    def __init__(self, write, cursor):
        self._write, self._cursor = write, cursor

    rowcount = property(lambda self: self._cursor.rowcount)
    lastrowid = property(lambda self: self._cursor.lastrowid)
    description = property(lambda self: self._cursor.description)

    def fetchone(self):
        with self._write._whole():
            return self._cursor.fetchone()

    def fetchmany(self, *size):
        with self._write._whole():
            return self._cursor.fetchmany(*size)

    def fetchall(self):
        with self._write._whole():
            return self._cursor.fetchall()

    def __iter__(self):
        while (row := self.fetchone()) is not None:
            yield row

    def close(self):
        self._cursor.close()


class Write:
    """One transaction, handed out by ``writing`` and by nothing else: an object made in another way writes nothing.
    ``execute`` is the connection's, for the caller's own rows; it takes no statement that begins or ends a transaction,
    and nothing once the block or its transaction is over. Whatever fails in here, also while rows are read, takes all of
    it along, also when the caller goes on after the error."""

    def __init__(self, db):
        self.db, self.kind = db, None
        self.settings = None                # what the settings are told before the commit
        self._photo = self._term = None     # what must still be so at the end: (photo, allowed), (term, open)
        self._last = self._before = None    # (number, digest) of the last thing written, and of the write before this one
        self._own = self._failed = False    # this write has its number; something went wrong
        self._apart, self._marked = None, False     # the mark, when the ledger is not the settings'; whether they have it
        self._came = 0                      # receipts added
        self._cursors = []

    @property
    def in_transaction(self):
        return self.db.in_transaction

    @contextmanager
    def _whole(self):
        try:
            yield
        except BaseException:
            self._failed = True
            raise

    def execute(self, sql, *args):
        with self._whole():
            if _OPEN.get(id(self.db)) is not self or not self.db.in_transaction:
                raise RuntimeError("the transaction is over")
            if _CONTROL.match(sql):
                raise RuntimeError("the block begins and ends its transaction itself")
            rows = Rows(self, self.db.execute(sql, *args))
        self._cursors.append(rows)
        return rows

    def _take(self, kind):
        """One verdict or one new term, never both: a term must not end after a pass was allowed in it, nor begin
        before. Receipts, and passes that are asked for together, may be several."""
        if self.kind is not None and (self.kind != kind or kind in ("gate", "begin")):
            raise RuntimeError(f"{kind} does not belong in a transaction that did {self.kind}")
        if not self.db.in_transaction:
            raise RuntimeError("the transaction is over")
        self.kind = kind

    def _link(self, *stored, after=0):
        """(number, digest) for what is stored now. All of one write has one number, and it is the next one, also after
        a ledger that lost some (``after``: what the settings know)."""
        step, chain = self._last or _head(self)
        if not self._own:
            self._before = step, chain
            step, self._own = max(step, after) + 1, True
        self._last = step, _digest(chain, *stored)
        return self._last

    def _finish(self):
        if self.db.in_transaction:
            if self._photo and _read(self, "select id,allowed from mes.watch_photo where id=?", self._photo[:1]) != self._photo:
                raise RuntimeError("the ledger does not hold the photo as it was answered")
            if self._term:
                last = current(self)
                if last is None or (last.uid, last.ended is None) != self._term:
                    raise RuntimeError("the term changed after it was looked at")
            if self._own and _head(self) != self._last:
                raise RuntimeError("the ledger does not end with what was written")
            if self._apart:
                if self._own or not self._marked:
                    self.settings = dict(self._apart, receipts=self._apart["receipts"] + self._came)
            elif self._own and self.settings is None:
                self.settings = anchor(self)
        if not self.db.in_transaction:
            raise RuntimeError("the transaction ended inside its block")

    def _close(self):
        """Nothing of an open cursor can fail after the commit, nor keep the file locked after a rollback."""
        for rows in self._cursors:
            rows.close()


def _inside(do):
    """For the functions that write or hand out: only in a transaction of ``writing``, by the object it handed out."""
    @wraps(do)
    def call(write, *args, **facts):
        if not isinstance(write, Write) or _OPEN.get(id(write.db)) is not write:
            raise RuntimeError(f"{do.__name__} belongs in a transaction of writing()")
        with write._whole():
            write._take(do.__name__)
            return do(write, *args, **facts)
    return call


_UNMARKED = "The settings did not take the mark of a ledger that is not theirs"


@contextmanager
def writing(db, *, note):
    """The only way to write here or to hand a pass out: the project's lock, then the ledger's write lock, one verdict
    or one new term with the caller's own rows, a last look at them, the settings, the commit. One at a time on a
    connection.

    ``note`` stores what the settings must hold from now on (through ``advance``), under the project's lock and before the
    ledger commits. When it raises, nothing of the block is stored and the caller gets ``Unnoted``. A stop, or a failing
    commit, after it leaves the settings ahead of the ledger: nothing passes until a person releases. Where the block only
    saw a difference and stored nothing of this module, a mark that cannot be kept is logged: its answer is no pass anyway.
    A block that fails after it saw a difference leaves the mark all the same.

    What the caller passes on as ``known`` is read from the settings inside the block. A value read before the lock may be
    an older one: that is a difference like any other, with the mark and the release that follow.

    An error inside takes back all of it at the end, whoever caught it. When there was an answer in it, a verdict or a
    term or a receipt, the block says so with a ``RuntimeError``: that answer is not stored and must not be given."""
    if not callable(note):
        raise TypeError("a write that the settings are not told of cannot be told from another ledger")
    if db.in_transaction or id(db) in _OPEN:
        raise RuntimeError("the drift watch takes the transaction itself, one at a time")
    with _project(db):
        db.execute("begin immediate")
        write, told = Write(db), False
        _OPEN[id(db)] = write
        try:
            yield write
            if not write._failed:
                write._finish()
            if write._failed:
                if write.kind is not None:
                    raise RuntimeError("something failed in this transaction, so none of it is stored")
                logger.warning("A statement failed inside a ledger transaction; all of it was taken back")
                write._close()
                if db.in_transaction:
                    db.execute("rollback")
                return
            if write.settings is not None:
                told = True
                try:
                    note(write.settings)
                except Exception as exc:
                    if write._own:
                        raise Unnoted("the settings could not be told, so none of it is stored") from exc
                    logger.warning(_UNMARKED, exc_info=True)
            write._close()
            db.execute("commit")
        except BaseException:
            write._close()
            if db.in_transaction:
                db.execute("rollback")
            if write._apart and not write._marked and not told:
                try:                        # what was seen stays seen, whatever became of the block
                    note(write._apart)
                except Exception:
                    logger.warning(_UNMARKED, exc_info=True)
            raise
        finally:
            del _OPEN[id(db)]


# ---------------------------------------------------------------- the ledger and the settings

def _digest(before, *stored):
    """The running digest: of the one before and of the fields stored now, in one fixed form."""
    return hashlib.sha256(json.dumps([before, *stored], ensure_ascii=False, separators=(",", ":"), allow_nan=False)
                          .encode()).hexdigest()


def _head(db):
    """(number, digest) of the last write."""
    step = db.execute("""select max(step) from (select max(step) step from mes.watch_term
        union all select max(step) from mes.watch_intake union all select max(endStep) from mes.watch_intake)""").fetchone()[0]
    return (0, "") if step is None else (step, _link_at(db, step))


def _link_at(db, step):
    """The digest after the write of that number; None when the ledger has no such write."""
    row = db.execute("""select chain from mes.watch_term where step=:n
        union all select endChain from mes.watch_intake where endStep=:n
        union all select chain from (select chain from mes.watch_intake where step=:n order by id desc limit 1)""",
                     dict(n=step)).fetchone()
    return row and row[0]


_ANCHOR = {"term", "number", "ended", "seq", "digest", "receipts"}
_MARK = {"apart", "number", "seq", "receipts"}


def _receipts(db):
    """How many photos the ledger received. Receipts are numbered from 1 without a gap and never removed."""
    return db.execute("select coalesce(max(id),0) from mes.watch_intake").fetchone()[0]


def anchor(db):
    """What the settings keep of the ledger: the last term, its place in the order of terms, whether it has ended, the
    number and the running digest of the last write, and the number of receipts."""
    term = current(db)
    if term is None:
        return None
    step, chain = _head(db)
    return dict(term=term.uid, number=term.id, ended=term.ended is not None, seq=step, digest=chain, receipts=_receipts(db))


def _mark(db, known):
    """What the settings keep once the ledger was seen not to be theirs: no ledger matches it. It keeps how far either of
    the two was, for the numbers of the next term and for what may be missing."""
    here = dict(number=0, seq=0, receipts=0)
    try:
        term = current(db)
        here = dict(number=term.id if term else 0, seq=_head(db)[0], receipts=_receipts(db))
    except sqlite3.OperationalError as exc:
        if "no such" not in str(exc):
            raise
    known = known if _wellformed(known) else here
    return dict(apart=True, **{key: max(here[key], known[key]) for key in here})


def missing(db, known):
    """How many photos may have been received without a row in this ledger, as far as the settings know: what a person has
    to be told, and to name, before a release. It may be too high, for a ledger exchanged twice, and says nothing about a
    ledger that never belonged to these settings."""
    return _missing(db, current(db), known)


def _missing(db, last, known):
    held = last.missing if last and last.hold else 0
    if _matches(db, last, known) or not _wellformed(known):
        return held
    return held + max(0, known["receipts"] - _receipts(db))


def _count(value):
    return type(value) is int and 0 <= value < 2 ** 62


def _name(value):
    return isinstance(value, str) and bool(value.strip())


def _wellformed(known):
    if not isinstance(known, dict) or not all(_count(known.get(key)) for key in ("number", "seq", "receipts")):
        return False
    return known.keys() == _MARK and known["apart"] is True or known.keys() == _ANCHOR and (
        _name(known["term"]) and _name(known["digest"]) and type(known["ended"]) is bool)


def advance(kept, new):
    """What the settings hold after ``new``, which came from this module. The only way to change them: a step back (an
    earlier term, an ended term open again, an earlier write, a mark taken off without a new term) raises ``Stale`` and
    leaves them as they are."""
    if not _wellformed(new):
        raise Stale("not a position of the ledger")
    if not _wellformed(kept) or new == kept:
        return new
    if "apart" in new:
        back = any(new[key] < kept[key] for key in ("number", "seq", "receipts"))
    elif "apart" in kept:
        back = new["seq"] <= kept["seq"] or new["number"] <= kept["number"]
    else:
        back = new["seq"] <= kept["seq"] or new["number"] < kept["number"] or new["number"] == kept["number"] and (
            new["term"] != kept["term"] or kept["ended"] and not new["ended"])
    if back:
        raise Stale("the settings never go back")
    return new


def _matches(db, term, known):
    """Whether the ledger is the one the settings know: it ends with the write they name, with everything stored up to
    it. In a block, before what the block itself has written. A project without either has a ledger to begin with."""
    if term is None or known is None:
        return term is None and known is None
    return (_wellformed(known) and "apart" not in known
            and (known["term"], known["number"], known["ended"]) == (term.uid, term.id, term.ended is not None)
            and (known["seq"], known["digest"]) == (getattr(db, "_before", None) or _head(db)))


def _in_force(write, basis, known):
    """(the last term, why nothing can be said under it). A ledger that is not the one the settings know leaves its mark
    with them, whichever reason is given."""
    found = _stored(write)
    whole = found == _expected()
    term = current(write) if whole else None
    apart = not _matches(write, term, known) if whole else bool(found) or known is not None
    if apart and not write._apart:
        write._apart = _mark(write.db, known)     # not through the write: a missing table is no failure of it
        write._marked = write._apart == known
    if not found:
        return None, NO_TERM
    if not whole:
        return None, UNSOUND
    if term is None or term.version != VERSION:
        return term, NO_TERM
    if apart:
        return term, SEPARATED
    if term.model is None or basis != term.basis:
        return term, OTHER_BASIS
    return term, None


# ---------------------------------------------------------------- the reference and the measures

def _number(value, low, high):
    """Not a number that is no number, nor an endless one: neither lies between two limits."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and low <= value <= high


SIDE = 128      # brightness, contrast and sharpness are taken from the picture reduced to this (``drift.image_stats``)


@lru_cache(maxsize=4096)
def _inner(pixels):
    """The most points sharpness can have been measured on (all but the border) in a picture of this many pixels; 0 when
    no picture of that size, both sides at least 3 also after it was reduced, is measured at all."""
    most = 0
    for short in range(3, isqrt(pixels) + 1):
        long, rest = divmod(pixels, short)
        if not rest:
            a, b = (short, long) if long <= SIDE else (-(-short * SIDE // long), SIDE)
            most = max(most, (a - 2) * (b - 2))         # not above 0 where the shorter side is below 3
    return most


def _possible(key, value, exact=True):
    """``exact`` False: a value between two measured ones."""
    return _number(value, *POSSIBLE[key]) and (
        key != "pixels" or not exact or value == int(value) and _inner(int(value)) > 0)


def _ranks(m, q):
    """The two order statistics (from 0) a quantile of ``m`` values lies between."""
    low = int((m - 1) * q)
    return low, min(low + ((m - 1) * q > low), m - 1)


def _between(part, value, low, high):
    """Whether ``value`` can lie between the ``low``-th and the ``high``-th smallest of what these bins hold."""
    ends = list(accumulate(part["counts"]))
    return bisect_right(ends, low) <= bisect_left(part["edges"], value) <= bisect_right(ends, high)


def _counted(part, key):
    """Whether the bins of one measure are whole: rising cuts, a count for each bin, all photos in them, and the median
    and every cut where the bins themselves put them (the cuts are the deciles, equal ones once)."""
    m, edges, counts = part["m"], part["edges"], part["counts"]
    if not (type(m) is int and m >= MIN_REFERENCE and len(edges) > 0 and len(counts) == len(edges) + 1
            and all(_possible(key, v, exact=False) for v in (*edges, part["median"]))
            and all(a < b for a, b in zip(edges, edges[1:])) and all(_count(c) for c in counts) and sum(counts) == m):
        return False
    ends = list(accumulate(counts))
    cuts = {-1}         # which cut a decile can be: the one of the decile before it or the next
    for i in range(1, 10):
        low, high = (bisect_right(ends, rank) for rank in _ranks(m, i / 10))
        cuts = {cut for last in cuts for cut in (last, last + 1) if low <= cut <= high}
    return _between(part, part["median"], *_ranks(m, .5)) and len(edges) - 1 in cuts


def _whole(reference, model):
    """Whether every measure can be compared with this reference: what ``drift_reference.summary`` makes and nothing
    else, with no part that contradicts another."""
    try:
        score, inputs, version = reference["score"], reference["inputs"], reference["version"]
        m, sample = score["m"], score["sample"]
        if (reference["modelId"] != model or type(version) is not int or version != REFERENCE_VERSION
                or not _counted(score, "score") or len(sample) != min(m, SAMPLE)
                or not all(_possible("score", v) for v in sample) or any(a > b for a, b in zip(sample, sample[1:]))):
            return False
        if m == len(sample) and (score["edges"], score["counts"], score["median"]) != (
                dm.edges(sample), dm.counts(sample, score["edges"]), dm.quantile(sample, .5)):
            return False            # every score is there: it is counted again
        if not all(_between(score, v, *_ranks(m, i / (len(sample) - 1))) for i, v in enumerate(sample)):
            return False            # a shortened sample: evenly spaced quantiles of what the bins hold
        for key in FEATURES:
            part, central = inputs[key], inputs[key]["range"]
            m = part["m"]
            if (not _counted(part, key) or type(central["m"]) is not int or central["m"] != m
                    or type(central["k"]) is not int or central["k"] != dm.range_reference(range(m))["k"]
                    or not all(_possible(key, central[end]) for end in ("lo", "hi"))
                    or not _between(part, central["lo"], central["k"] - 1, central["k"] - 1)
                    or not _between(part, central["hi"], m - central["k"], m - central["k"])
                    or not central["lo"] <= part["median"] <= central["hi"]):
                return False
        return True
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


@lru_cache(maxsize=16)
def _parsed(text, model):
    try:
        found = json.loads(text)
    except (TypeError, ValueError):
        return None
    return found if _whole(found, model) else None


def _reference(term):
    """The term's reference when every measure can be compared, else None. The text is read every time; the same text
    has the same answer."""
    return _parsed(term.reference, term.model)


def _checked(found):
    """The five numbers as they are stored, or ``_LOST`` for the photo as a whole when one is missing or cannot be, by
    itself or beside the others. Whole grey values from 0 to 255 with this mean spread at least and at most so far; a
    picture of one grey has no edges; edge values on this few points vary at most so far."""
    if not all(_possible(key, v) for key, v in zip(_VALUES, found, strict=True)):
        return _LOST
    _, mean, spread, sharpness, pixels = found
    inner, part = _inner(int(pixels)), mean % 1
    if (not part * (1 - part) - 1e-6 <= spread ** 2 <= mean * (255 - mean) + 1e-6 or sharpness > 0 and spread == 0
            or sharpness > 255 ** 2 * (inner ** 2 - inner % 2) / (4 * inner ** 2) + 1e-6):
        return _LOST
    return tuple(map(float, found))


def _measured(values):
    values = values if isinstance(values, dict) else {}
    return _checked([values.get(key) for key in _VALUES])


def _outside(ref, values):
    return any(not ref["inputs"][key]["range"]["lo"] <= value <= ref["inputs"][key]["range"]["hi"]
               for key, value in zip(FEATURES, values[1:], strict=True))


def _finite(*numbers):
    if not all(isfinite(n) for n in numbers):
        raise ValueError("not a finite number")


def _assess(ref, window):
    """(level, the strongest measure) of a window of (score, four measures): None below ``MIN_WINDOW`` places.

    The rules and limits are those of ``drift_watch``. A photo that was not measured or never came back takes its place
    and counts as outside every range. The p-value is worked out only where the size of the change could matter, which
    gives the same level."""
    n = len(window)
    if n < MIN_WINDOW:
        return None, None
    whole = [p for p in window if None not in p]
    found = []
    for index, key in enumerate(FEATURES, 1):
        part = ref["inputs"][key]["range"]
        below = sum(p[index] < part["lo"] for p in whole)
        above = sum(p[index] > part["hi"] for p in whole)
        outside = below + above + n - len(whole)
        if outside / n >= SHARE_CAUTION:
            p = dm.betabinom_sf(outside, n, 2 * part["k"], part["m"] - 2 * part["k"] + 1)
            _finite(p)
            found.append((_level(p, outside / n, SHARE_CAUTION, SHARE_SEVERE, key), dict(
                key=key, n=n, value=outside / n, outside=outside, p=p, direction="up" if above > below else "down")))
    if len(whole) >= MIN_WINDOW:
        score, values = ref["score"], [p[0] for p in whole]
        psi = dm.psi(score["counts"], dm.counts(values, score["edges"]))
        _finite(psi)
        if psi >= PSI_CAUTION:
            d, p = dm.ks_2samp(score["sample"], values, score["m"])
            _finite(d, p)
            found.append((_level(p, psi, PSI_CAUTION, PSI_SEVERE, "score"), dict(
                key="score", n=len(whole), value=psi, statistic=d, p=p,
                direction="up" if dm.quantile(sorted(values), .5) > score["median"] else "down")))
    return max(found, key=lambda f: f[0], default=(0, None))


# ---------------------------------------------------------------- the window

@dataclass(frozen=True)
class Place:
    """One place of an input. ``allowed``: the photo of this place had been allowed to pass."""
    intake: int
    judged: bool
    allowed: bool
    values: tuple


@dataclass(frozen=True)
class Look:
    level: int | None
    top: dict | None
    reason: str | None      # why nothing of this input may pass now
    size: int = 0           # how many places the level is of
    places: tuple = ()      # what was looked at


def _reached(db, term, name, now):
    """The newest receipt of an input that nothing waits before: each one up to it has ended or is lost.

    One rule says when a receipt without a verdict is lost: a later receipt of the same input has ended, by a verdict or
    as one that says nothing, or it is a line request, or one before such a request, older than any is answered. The same
    rows give the same answer after a restart. Until then the newest photos only wait for their turn."""
    ended = db.execute("select max(id) from mes.watch_intake where term=? and input=? and endStep is not null",
                       (term.id, name)).fetchone()[0] or 0
    source = db.execute("select source from mes.watch_intake where input=? limit 1", (name,)).fetchone()
    if source != (LINE,):
        return ended            # what waits is not read: a folder may hand over thousands at once
    return db.execute("select max(id) from mes.watch_intake where term=? and input=? and id>? and at<?",
                      (term.id, name, ended, now - LINE_ANSWERED)).fetchone()[0] or ended


def _places(db, term, name, now, own, stored):
    """(judged photos of an input, lost ones), newest first in the order they were received, as far back as a decision
    needs; a lost one comes with the number of judged photos after it.

    It ends where the input starts again: at a pause longer than ``IDLE`` between judged photos, or at a clock that went
    back, so that a photo was received after the one that followed it or judged later than now."""
    judged, lost, later, need = [], [], now, WINDOW
    for intake, of, at, settled, ended, allowed, digest, judged_at, *values in db.execute(
            f"""select i.id,i.term,i.at,i.settled,i.endStep,p.allowed,p.digest,p.at,{','.join('p.' + c for c in _VALUES)}
            from mes.watch_intake i left join mes.watch_photo p on p.intake=i.id
            where i.input=? and i.id<=? order by i.id desc""", (name, max(_reached(db, term, name, now), own or 0))):
        if of != term.id:
            break
        if settled is not None:
            continue
        mine = intake == own
        seen = mine or ended is not None and judged_at is not None
        if not -CLOCK_SLACK <= later - at <= IDLE or seen and not mine and now - judged_at < -CLOCK_SLACK:
            break
        if seen:
            later = at
            need += len(judged) if mine else 0
            judged.append(Place(intake, True, bool(allowed), stored if mine else
                                _checked(values) if _name(digest) else _LOST))
        else:
            lost.append((len(judged), Place(intake, False, False, _LOST)))
        if len(judged) >= need or len(lost) >= WINDOW:
            break
    return judged, lost


def _look(db, term, ref, name, now, own=None, stored=None):
    """What an input looks like now; ``own`` is the receipt of a photo that is being judged, ``stored`` its measures.
    The one computation behind storing a pass and handing one out.

    The last 200 places are worked out with none, one, ... and all of the lost photos that reach into them, the newest
    first, and the strictest answer stands. One more loss adds an answer to these and takes none away."""
    photos, gone = _places(db, term, name, now, own, stored)
    judged = photos[:WINDOW]
    lost = [place for n, (after, place) in enumerate(gone, 1) if after <= WINDOW - n]
    seen = (*judged, *lost)
    if ref is None:
        return Look(None, None, NO_REFERENCE, places=seen)
    level = top = None
    size = 0
    try:
        for n in range(len(lost), -1, -1):
            part = [p.values for p in (*judged[:WINDOW - n], *lost[:n])]
            found, what = _assess(ref, part)
            if found is not None and (level is None or found > level):
                level, top, size = found, what, len(part)
            if level == 2:
                break
    except (ArithmeticError, LookupError, TypeError, ValueError):
        return Look(None, None, FAILED, places=seen)
    mine = 0 if own is None else next((i for i, p in enumerate(photos) if p.intake == own), WINDOW)
    if level:
        reason = CAUTION
    elif len(judged) < WINDOW:
        reason = COLLECTING     # also when the input began again after this photo came in
    elif mine >= WINDOW:
        reason = OVERTAKEN
    elif len(photos) - mine < WINDOW:
        reason = COLLECTING     # not 200 judged photos up to this one; lost ones do not stand in for them
    elif len(lost) + sum(None in p.values for p in judged) >= GAP_SHARE * WINDOW and not any(
            p.allowed and None not in p.values for p in judged):
        reason = GAPS           # the first pass of an input needs a window that was measured
    else:
        reason = None
    return Look(level, top, reason, size, seen)


# ---------------------------------------------------------------- receiving, judging, handing out

@_inside
def receive(write, *, source, input, request, part=None, basis, known, now=None):
    """A photo came in: a ``Receipt`` with the number that ties it to the term of this moment, or with the reason why it
    can never pass by itself. The caller gives no pass for a photo without a number.

    ``request`` is what tells this photo from every other: the request key of a line, the run and photo of a live folder.
    The same one again gives the first receipt, also from an earlier term. The caller stores the number with the photo;
    a file that was there before the folder was first looked through in full, or whose arrival is not known for certain,
    is not received. A ledger that is not the one the settings know still takes the receipt, so that nothing is lost, but
    nothing passes there. An input has the source of its first receipt for good (``SOURCE_MISMATCH``), whatever it is
    called."""
    if source not in (LIVE, LINE) or not _name(input) or not _name(request):
        return Receipt(None, SOURCE)
    term, problem = _in_force(write, basis, known)
    if problem == SEPARATED:
        problem = OTHER_BASIS if term.model is None or basis != term.basis else None
    if problem:
        return Receipt(None, problem)
    first = write.execute("select source from mes.watch_intake where input=? order by id limit 1", (input,)).fetchone()
    if first and first[0] != source:
        return Receipt(None, SOURCE_MISMATCH)
    was = write.execute("select uid,input,source,part from mes.watch_intake where request=?", (request,)).fetchone()
    if was:
        return Receipt(was[0]) if was[1:] == (input, source, part) else Receipt(None, OTHER_PHOTO)
    row = (uuid.uuid4().hex, term.id, input, source, request, part, float(time.time() if now is None else now))
    _one(write.execute("insert into mes.watch_intake(uid,term,input,source,request,part,at,step,chain) "
                       "values(?,?,?,?,?,?,?,?,?)", (*row, *write._link("receipt", *row))))
    write._came += 1
    return Receipt(row[0])


def _end(write, intake, settled, *stored):
    """The receipt has ended: judged, with everything stored about it, or settled."""
    _one(write.execute("update mes.watch_intake set settled=?,endStep=?,endChain=? where id=?",
                       (settled, *write._link("end", intake, settled, *stored), intake)))


@_inside
def gate(write, photo, *, basis, known, own_range=True, notice=None, now=None):
    """Whether this photo may pass by itself, called for every judged operating photo (also one that is no pass
    candidate: the window must show the input as it is). It never turns a model's reject into anything else.

    ``basis``, ``known``: read from the settings under the project's lock. ``own_range`` False: a manager switched the
    check of the single photo off. ``notice``: project and input name for the alert.

    Nothing is written for a photo that says nothing about this term. An error of the database is raised: the
    transaction, and the pass with it, is gone."""
    now = float(time.time() if now is None else now)
    term, problem = _in_force(write, basis, known)
    if problem is None and (photo.source not in (LIVE, LINE) or not _name(photo.input) or not _name(photo.request)):
        problem = SOURCE
    if problem:
        return Answer(False, problem)
    receipt = write.execute("select id,term,input,source,request,part,endStep from mes.watch_intake where uid=?",
                            (photo.intake,)).fetchone()
    if receipt is None or receipt[1] != term.id:
        return Answer(False, ADMISSION)
    if receipt[2:6] != (photo.input, photo.source, photo.request, photo.part):
        return Answer(False, OTHER_PHOTO)
    intake = receipt[0]
    if receipt[6] is not None:
        return Answer(False, REPEATED)
    digest = photo.digest if _name(photo.digest) else None
    if photo.model != term.model or photo.basis != term.basis:
        problem = OTHER_BASIS
    elif write.execute("select 1 from mes.watch_photo where id=? or term=? and digest=?",
                       (photo.id, term.id, digest)).fetchone():
        problem = REPEATED     # the same photo again is no further evidence, on this input or another
    if problem:
        # It has its verdict, and that says nothing about the input: not a lost photo. One that was counted as lost
        # already stays so: such an answer must not take a loss back.
        if intake > _reached(write, term, photo.input, now):
            _end(write, intake, problem)
        return Answer(False, problem)

    # Without its hash a photo cannot be told from one already counted: it takes a place like one not measured.
    values = _measured(photo.values) if digest else _LOST
    measured = None not in values
    ref = _reference(term)
    look = _look(write, term, ref, photo.input, now, intake, values)
    reason = look.reason or (UNMEASURED if not measured else OUTSIDE if own_range is not False and _outside(ref, values)
                             else None if photo.candidate is True else NO_CANDIDATE)
    if term.ended is not None:
        reason = CLOSED        # counted within the closed term only, so that a manager sees the input as it is now
    closes = term.ended is None and look.level == 2
    if closes:
        reason = CHANGED
    row = (photo.id, term.id, photo.input, intake, digest, now, int(reason is None), *values)
    seq = _one(write.execute(f"insert into mes.watch_photo(id,term,input,intake,digest,at,allowed,{','.join(_VALUES)}) "
                             "values(?,?,?,?,?,?,?,?,?,?,?,?)", row)).lastrowid
    ending = ()
    if closes:
        receipts = [place.intake for place in look.places]
        ending = (now, DRIFT, photo.id, photo.input, min(receipts), max(receipts), sum(p.allowed for p in look.places))
        _one(write.execute(f"update mes.watch_term set {','.join(c + '=?' for c in _ENDING)} where id=?",
                           (*ending, term.id)))
        _announce(write, term, photo, look, ref, now, notice or {})
    _end(write, intake, None, seq, *row, *ending)
    write._photo = photo.id, int(reason is None)
    write._term = (term.uid, term.ended is None and not closes)
    return Answer(reason is None, reason, look.level, seq, term.uid if closes else None)


_CLAIM = ("input", "source", "request", "part", "intake", "digest")


@_inside
def leave(write, claims, *, basis, known, now=None):
    """Why which of these stored passes may not be handed out now: ``{decision: reason}``, empty when all may.

    Asked at the moment of handing out, in the same lock: the answer of a resend, the last look before a copy gets
    its final name. Each claim says what is about to leave (``id`` and all of ``_CLAIM``) and must be the photo that was
    allowed, as it was received. The input must still be in order now, by the rules and the clock a new photo would meet.
    Whether the verdict itself still stands is the caller's question, and so is a pass a person gave this very photo."""
    now = time.time() if now is None else now
    term, problem = _in_force(write, basis, known)
    if problem is None and term.ended is not None:
        problem = CLOSED
    if problem:
        return {claim["id"]: problem for claim in claims}
    ref, refused, inputs = _reference(term), {}, {}
    for claim in claims:
        row = write.execute(f"""select i.input,i.source,i.request,i.part,i.uid,p.digest,
            i.id,i.settled,i.endStep,i.endChain,p.seq,
            p.id,p.term,p.input,p.intake,p.digest,p.at,p.allowed,{','.join('p.' + c for c in _VALUES)}
            from mes.watch_photo p join mes.watch_intake i on i.id=p.intake where p.id=?""", (claim["id"],)).fetchone()
        if row is None:
            refused[claim["id"]] = NOT_ALLOWED
            continue
        received, (intake, settled, step, chain, seq), photo = row[:6], row[6:11], row[11:]
        if not photo[6]:
            problem = NOT_ALLOWED
        elif photo[1] != term.id:
            problem = CLOSED
        elif (any(key not in claim for key in _CLAIM) or received != tuple(claim[key] for key in _CLAIM)
              or not all(_name(claim[key]) for key in ("input", "request", "intake"))):
            problem = OTHER_PHOTO
        elif not _name(claim["digest"]) or None in _checked(photo[7:]):
            problem = UNMEASURED        # what is stored is no hash, or cannot have been measured
        elif settled is not None or step is None or chain != _digest(
                _link_at(write, step - 1), "end", intake, None, seq, *photo):
            problem = INCOMPLETE        # only ``gate`` writes both rows, and the end says what the photo's row holds
        else:
            if photo[2] not in inputs:
                inputs[photo[2]] = _look(write, term, ref, photo[2], now).reason
            problem = inputs[photo[2]]
        if problem:
            refused[claim["id"]] = problem
    write._term = (term.uid, True)
    return refused


# ---------------------------------------------------------------- terms

def person(actor):
    """A signed-in person: not blank, and not one of the names a process acts under."""
    return _name(actor) and actor.strip() not in NOBODY


@_inside
def begin(write, *, cause, model, basis, reference, request, expected, known, actor=None, note=None, older_hold=None,
          missing=None, now=None):
    """Start a term and end the one before, in a transaction of its own. Returns the last term and what the settings
    hold now.

    ``request`` names the event. The same request with the same content gives the stored term again, as long as that is
    the last one and the settings are exactly at the ledger. It never finishes anything: after a stop, or with other
    settings than the ledger's, a person releases with a request of its own. ``expected`` is the term the caller looked at
    (None: there was none). Anything else raises ``Stale``.

    ``missing``: how many photos may be missing from the ledger, as the person who releases was told (``missing()``). A
    release that does not name that number is refused; every hold keeps it until then.

    A hold that began with a change is lifted by ``RELEASED`` (a person, a note, the same model) or by a person who
    designates another model and says why. A restore, and a ledger that does not match the settings, start a hold only
    ``RELEASED`` lifts: what happened after the backup is not in it. Anything else that comes while a hold stands begins
    ended and hands the hold on. ``MIGRATED`` moves a hold of the watch before this one, with its number."""
    now = float(time.time() if now is None else now)
    if not _name(request):
        raise Refused("a term needs the name of its event")
    if cause not in (DESIGNATED, RELEASED, REFERENCED, UPDATED, RESTORED, UNDESIGNATED, MIGRATED):
        raise Refused(f"no such cause: {cause}")
    if (model is None) != (cause == UNDESIGNATED) or model is None and (basis, reference) != (None, None):
        raise Refused("only taking the model off leaves no model")
    if model is not None and not (_name(model) and _name(basis)):
        raise Refused("a term needs its model and its basis")
    if reference is not None and not _whole(reference, model):
        raise Refused("the reference cannot be compared with")
    if _count(older_hold) != (cause == MIGRATED):
        raise Refused("the number of the older hold belongs to its migration")
    if _stored(write) != _expected():
        raise Refused("the ledger does not have the tables of this version")
    reference = None if reference is None else json.dumps(reference, ensure_ascii=False, sort_keys=True, allow_nan=False)

    last = current(write)
    matches = _matches(write, last, known)
    done = current(write, where="where request=?", values=(request,))
    if done:
        same = (cause, model, basis, reference, actor, note, older_hold, expected) == (
            done.cause, done.model, done.basis, done.reference, done.actor, done.note, done.olderHold, done.before)
        if not same or done.uid != last.uid or not matches:
            raise Stale("this request was answered before, and something has changed since")
        return Begun(done, known)
    if (last.uid if last else None) != expected:
        raise Stale("another term has begun")

    hold, kind = None, None
    if last and last.hold:
        hold, kind = last.hold, last.holdKind
    elif last and last.endedCause == DRIFT:
        hold, kind = last.uid, BY_DRIFT
    by_person, gone = person(actor) and _name(note), _missing(write, last, known)
    if cause == RELEASED:
        if missing != gone and (gone or missing is not None):
            raise Refused(f"the release has to say that {gone} photos may be missing from the ledger")
        if not (last and by_person and last.model == model and (hold or not matches)):
            raise Refused("nothing to release for this model, or no person or note")
        hold = kind = None
    elif cause == RESTORED or not matches:
        hold, kind = None, BY_RESTORE            # it names the term that starts now
    elif cause == MIGRATED and not hold:
        kind = BY_DRIFT
    elif cause == DESIGNATED and kind == BY_DRIFT and by_person:
        started = current(write, where="where uid=?", values=(hold,))
        if started and started.model != model:
            hold = kind = None
    position = known if _wellformed(known) else dict(number=0, seq=0, receipts=0)
    term = _append(write, last, now, lambda *stored: write._link(*stored, after=position["seq"]), model=model,
                   basis=basis, reference=reference, hold=hold, kind=kind, cause=cause, actor=actor, note=note,
                   request=request, older_hold=older_hold, missing=gone if kind or cause == RELEASED else 0,
                   after=position["number"])
    write._term = term.uid, term.ended is None
    write.settings = anchor(write)
    if not matches:         # should the ledger not get this term, the settings still know what it lacks
        write.settings["receipts"] = max(write.settings["receipts"], position["receipts"])
    return Begun(term, write.settings)


def _append(db, last, now, link, *, model, basis, reference, hold, kind, cause, request, actor=None, note=None,
            older_hold=None, missing=0, after=0):
    """``link`` gives the number and the digest of this write; ``after`` is the number of the last term the settings
    know. The next one is higher, also in a ledger that lost some, so that the settings only ever move forward."""
    if last and last.ended is None:
        _one(db.execute("update mes.watch_term set ended=?,endedCause=? where id=?", (now, REPLACED, last.id)))
    uid = uuid.uuid4().hex
    ended = UNDESIGNATED if model is None else HELD if kind else None
    row = dict(id=max(last.id if last else 0, after) + 1, uid=uid, version=VERSION, before=last.uid if last else None,
               model=model, basis=basis, reference=reference, hold=(hold or uid) if kind else None, holdKind=kind,
               olderHold=older_hold, cause=cause, actor=actor, note=note, request=request, missing=missing,
               at=now, ended=now if ended else None, endedCause=ended)
    row["step"], row["chain"] = link("term", *row.values())
    _one(db.execute(f"insert into mes.watch_term({','.join(row)}) values({','.join('?' * len(row))})", tuple(row.values())))
    return current(db)


# ---------------------------------------------------------------- what a person looks at

def holds(db):
    """The terms that began a hold nobody has released, newest first. The rows stay, so a restore or another change on
    top of a hold hides nothing of it."""
    found, term = [], current(db)
    while term is not None:
        if term.endedCause == DRIFT or term.hold == term.uid:
            found.append(term)
        term = current(db, where="where uid=?", values=(term.before,)) if term.hold else None
    return found


def closing_window(db, uid):
    """The photos allowed to pass inside the window that ended this term: those step 4 turns back to re-check."""
    return _allowed(db, uid, "and p.intake between t.first and t.last")


def exposed(db, uid):
    """Every photo of the changed input that was allowed to pass in this term, for the person who has to look for the
    parts. The rows never change, so this is the same list whenever it is asked. Another rule may have kept some of them
    back after the gate: the decision record says which of them did pass, and what was published."""
    return _allowed(db, uid)


def _allowed(db, uid, more=""):
    return [row[0] for row in db.execute(
        f"""select p.id from mes.watch_term t join mes.watch_photo p on p.term=t.id and p.input=t.input {more}
            where t.uid=? and p.allowed=1 order by p.seq""", (uid,))]


def _announce(db, term, photo, look, ref, now, notice):
    """One alert for each configured route, in the transaction that ends the term. The ended term is the event: it is
    there without any route, and a send that fails later changes nothing about it."""
    from . import alert_mail
    body = dict(eventId=term.uid, type="drift_watch", project=notice.get("project"), modelId=term.model, state="held",
                level=2, time=datetime.fromtimestamp(now, timezone.utc).isoformat(), photos=look.size,
                input=photo.input, inputName=notice.get("inputName"))
    body["message"] = (f"{body['inputName']}: " if body["inputName"] else "") + _summary(
        look.top, look.size, ref.get("inputSource"))

    def queued():
        return db.execute("select (select count(*) from mes.outbox),(select count(*) from mes.mail_outbox)").fetchone()

    before = queued()
    db.execute("insert into mes.outbox(body) select ? where exists(select 1 from mes.hook)",
               (json.dumps(body, ensure_ascii=False),))
    alert_mail.enqueue(db, body)
    routes = db.execute("select exists(select 1 from mes.hook),exists(select 1 from mes.mail_route)").fetchone()
    if queued() != (before[0] + routes[0], before[1] + routes[1]):
        raise RuntimeError("the alert was not queued for every route")
