"""Reading for the assistant: a card, a tool result and a refused request leave the project as it was.

The product repairs older records where it opens them: tables and indexes of a newer version, the splits of an
import, a run received halfway. While ``approval_revision.previewing`` is set, the same openers hand out a
connection of this module instead. It reads the file as it is. Where the current code needs the repaired shape,
the same repair runs on a private copy that is thrown away with the connection. Repairs that cannot be made on a
copy are left to the product: they run when the server starts, when a project is opened, restored or imported into,
and inside an approved write."""

from collections import OrderedDict
from contextlib import closing, contextmanager
from contextvars import ContextVar
import re
import sqlite3
import threading

from .errors import ApiV2Error

OPEN_FIRST = "이전 버전의 기록을 먼저 정리해야 확인할 수 있는 내용입니다. 화면에서 프로젝트를 다시 연 뒤 요청하십시오."
_CREATE = re.compile(r"\s*create\s+(table|index|unique\s+index)\s+if\s+not\s+exists\s+(?:(\w+)\.)?(\w+)", re.IGNORECASE)
_BEGIN = re.compile(r"\s*begin\s+(immediate|exclusive)\s*$", re.IGNORECASE)


def active():
    from .approval_revision import previewing
    return previewing.get()


def refused():
    return ApiV2Error(409, "project_open_required", OPEN_FIRST)


def require_write():
    """At the entry of a change to stored data that a caller on a read path could reach."""
    if active():
        raise refused()


# What the first reading of a model would have kept with it, by (model, field). The rest of the same reading sees it
# (``as_recorded``), and a designation keeps it inside its own transaction.
_collected = ContextVar("would_be_recorded", default=None)
_computed, _computing = OrderedDict(), threading.Lock()
GONE = object()   # what a reading would have taken out of the record of a model


@contextmanager
def reading():
    from . import approval_revision
    token = approval_revision.previewing.set(True)
    try:
        yield
    finally:
        approval_revision.previewing.reset(token)


@contextmanager
def collecting():
    """Read as a card and hand over what an ordinary first reading would have recorded."""
    kept = {}
    with with_recorded(kept), reading():
        yield kept


@contextmanager
def with_recorded(kept):
    """What the reads inside would have recorded goes to ``kept``, and they already see it."""
    token = _collected.set(kept)
    try:
        yield
    finally:
        _collected.reset(token)


def collects():
    return _collected.get() is not None


def as_recorded(model_id, entry):
    """The stored job record together with what this reading has computed for it."""
    record({model_id: entry}, _collected.get() or {})
    return entry


def record(jobs, kept):
    """What a reading would have kept goes into these job records."""
    for (model, field), value in kept.items():
        if model not in jobs:
            continue
        if value is GONE:
            jobs[model].pop(field, None)
        else:
            jobs[model][field] = value


def would_record(model_id, field, value):
    kept = _collected.get()
    if kept is not None:
        kept[model_id, field] = value
    return value


def once(key, compute):
    """A measurement that a card needs again before and after its approval, without storing it. In memory only."""
    with _computing:
        if key in _computed:
            _computed.move_to_end(key)
            return _computed[key]
    value = compute()
    with _computing:
        _computed[key] = value
        while len(_computed) > 8:
            _computed.popitem(last=False)
    return value


_CHANGES = {getattr(sqlite3, "SQLITE_" + name) for name in (
    "INSERT", "UPDATE", "DELETE", "ALTER_TABLE", "CREATE_INDEX", "CREATE_TABLE", "CREATE_TRIGGER", "CREATE_VIEW",
    "CREATE_VTABLE", "DROP_INDEX", "DROP_TABLE", "DROP_TRIGGER", "DROP_VIEW", "DROP_VTABLE")}


def _only_temporary(action, first, second, database, _trigger):
    # An ALTER names its database first, every other change third.
    where = first if action == sqlite3.SQLITE_ALTER_TABLE else database
    return sqlite3.SQLITE_DENY if action in _CHANGES and where != "temp" else sqlite3.SQLITE_OK


class Reading(sqlite3.Connection):
    """After ``seal`` nothing in an attached file or copy can change through this connection. Its own temporary tables
    can. A change to a copy is refused like one to the file, so no caller takes a lost write for a stored one.

    A module that makes its own table on first use finds an empty one that lives as long as the connection."""

    sealed = False
    # Missing tables of an attached file, made as private ones: how a statement names them, and what it finds instead.
    stand_ins = ()

    def seal(self):
        self.set_authorizer(_only_temporary)
        self.sealed = True
        return self

    @contextmanager
    def unsealed(self):
        """For the tables of a private database only. A stored file is attached read-only and stays so."""
        was, self.sealed = self.sealed, False
        self.set_authorizer(None)
        try:
            yield
        finally:
            if was:
                self.seal()

    def _names(self):
        return {row[0] for schema in [row[1] for row in super(Reading, self).execute("pragma database_list")]
                for row in super(Reading, self).execute(f"select name from {schema}.sqlite_master")}

    def _missing(self, statement):
        """Whether the statement only asks for a table or index that is there, or can be an empty private one."""
        found = _CREATE.match(statement)
        if not found:
            return False
        kind, schema, name = found.groups()
        if kind.lower() == "table" and name not in self._names():
            with self.unsealed():
                super().execute("create temp table if not exists " + name + statement[found.end():])
            if schema:
                self.stand_ins = (*self.stand_ins, (re.compile(rf"\b{schema}\.{name}\b"), "temp." + name))
        return True

    def _run(self, call, sql, *args):
        if not self.sealed:
            return call(sql, *args)
        if self._missing(sql):
            return super().execute("select 1 where 0")
        if _BEGIN.match(sql):
            sql = "begin"
        for named, instead in self.stand_ins:
            sql = named.sub(instead, sql)
        try:
            return call(sql, *args)
        except sqlite3.DatabaseError as exc:
            if "readonly" in str(exc) or "not authorized" in str(exc):
                raise refused() from None
            raise

    def execute(self, sql, *args):
        return self._run(super().execute, sql, *args)

    def executemany(self, sql, *args):
        return self._run(super().executemany, sql, *args)

    def executescript(self, sql):
        if self.sealed:
            for statement in sql.split(";"):
                if statement.strip():
                    self.execute(statement)
            return super().execute("select 1 where 0")
        return super().executescript(sql)


@contextmanager
def unsealed(db):
    if isinstance(db, Reading) and db.sealed:
        with db.unsealed():
            yield
    else:
        yield


def uri(path):
    return path.resolve().as_uri() + "?mode=ro"


def open_file(path, *, timeout=30):
    """The file itself, read-only. The caller seals it once everything it needs is attached."""
    return sqlite3.connect(uri(path), uri=True, timeout=timeout, factory=Reading)


def connect(path, *, timeout=30):
    """For a store that its module creates at first use. While reading, a file that is not there stays so and reads as
    an empty one."""
    if not active():
        return sqlite3.connect(path, timeout=timeout)
    return (open_file(path, timeout=timeout) if path.is_file() else sqlite3.connect("", factory=Reading)).seal()


@contextmanager
def shaped(path, ready, repair, *, timeout=30):
    """The file when ``ready(db)``, else a private copy that ``repair(db)`` has brought to the current shape."""
    with closing(open_file(path, timeout=timeout) if path.is_file() else
                 sqlite3.connect("", factory=Reading)) as db:
        if ready(db):
            yield db
            return
        # An unnamed database lives in SQLite's own temporary space, never in the project's folder.
        with closing(sqlite3.connect("", uri=True, factory=Reading)) as copy:
            db.backup(copy)
            repair(copy)
            copy.commit()
            yield copy
