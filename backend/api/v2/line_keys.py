"""Installation-owned credentials for the single-photo endpoint."""
from collections import OrderedDict
from contextlib import ExitStack, closing, contextmanager
from contextvars import ContextVar
import functools
import hashlib
import re
import json
import secrets
import sqlite3
import threading
import time
import unicodedata
import uuid
from datetime import datetime, timezone
from pathlib import Path

from backend import release_gate
from backend.team_upgrade_precheck import readable_review
from . import read_form
from .errors import ApiV2Error

KEY_REVISION = "X-Modu-Line-Key-Revision"

# Every address of the line, whatever the project is called and whatever follows. A new one belongs under ``line-``:
# it is closed with the others then (docs/rebuild/design-release-locks-2026-12-23.md, 1.1).
_ADDRESSES = re.compile(r"/api/v2/projects/[^/]+/(?:line-.*|(?:field/line-photos|models/[^/]+/infer|inference-keys)(?:/.*)?)", re.DOTALL)
# The keys of an earlier version can be listed and revoked.
_KEPT = {"GET": re.compile(r"/api/v2/projects/[^/]+/inference-keys"),
         "DELETE": re.compile(r"/api/v2/projects/[^/]+/inference-keys/[^/]+")}


def refused(method, path):
    """Does this release refuse the address? The team server asks before it looks at a sign-in, a key or a body, so the
    answer tells nobody whether a key, a project or a record exists."""
    if release_gate.line() or not _ADDRESSES.fullmatch(path):
        return False
    return not (method in _KEPT and _KEPT[method].fullmatch(path))


def require_line():
    """The first act of whatever serves the line, for a call that did not come through the team server's door."""
    if not release_gate.line():
        raise ApiV2Error(403, release_gate.LINE_CODE, release_gate.LINE_MESSAGE)


def for_the_line(handler):
    """``require_line`` ahead of a handler that another decorator wraps."""
    @functools.wraps(handler)
    def call(*args, **kwargs):
        require_line()
        return handler(*args, **kwargs)
    return call


# Avoid a checkpoint on each close while keeping each transaction durable.
_kept = OrderedDict()
_kept_guard = threading.Lock()
_KEPT_STORES = 4


def _keep(path):
    """Switch the store to the write-ahead log once and keep a connection that has the log open. A store that cannot
    be switched now (another connection holds it) works as before and is tried again by the next connection."""
    key = str(path)
    with _kept_guard:
        if key in _kept:
            _kept.move_to_end(key)
            return
    from backend.engine.sqlite_wal import use_wal
    keeper = None
    try:
        # The caller's change is already committed. A kept connection only saves time: not getting one never takes
        # that answer away, whichever step fails.
        keeper = sqlite3.connect(path, timeout=10, check_same_thread=False)
        keeper.execute("pragma synchronous=extra")
        use_wal(keeper, timeout=1)
        # A connection opens the log and its index at its first read; a store just created has nothing to read yet,
        # which is why this runs after the first connection has written the tables.
        keeper.execute("select count(*) from sqlite_master").fetchone()
    except (sqlite3.Error, OSError):
        if keeper is not None:
            keeper.close()
        return
    with _kept_guard:
        if key in _kept:
            keeper.close()
            return
        _kept[key] = keeper
        while len(_kept) > _KEPT_STORES:
            _kept.popitem(last=False)[1].close()


ERROR_COLUMNS = dict(found="real", number="integer not null default 0", first_number="integer")


def _columns(db, table):
    return {column[1] for column in db.execute(f"pragma table_info({table})")}


def _arranged(db):
    """Nothing is missing from the current shape: the table made last is there, and the columns that were added later."""
    return (db.execute("select 1 from sqlite_master where name='key_model_switches'").fetchone()
            and ERROR_COLUMNS.keys() <= _columns(db, "key_errors"))


def _arrange(db):
    db.execute("""create table if not exists keys(id text primary key, project text, digest text unique,
               revoked integer default 0, window integer default 0, used integer default 0)""")
    db.execute("create table if not exists audit(at real, key_id text, project text, event text, actor text)")
    db.execute("create index if not exists audit_by_project_event on audit(project,event,key_id,at)")
    db.execute("create index if not exists audit_by_time on audit(at)")
    if db.execute("pragma user_version").fetchone()[0] == 0:
        db.execute("begin immediate")
        if db.execute("pragma user_version").fetchone()[0] == 0:
            db.execute("""create table key_stats(id text primary key, creator text, created real,
                       last_used real, total integer not null default 0)""")
            db.execute("""insert into key_stats
                select k.id, max(case when event='created' then actor end),
                       min(case when event='created' then at end),
                       max(case when event='200' then at end),
                       count(case when event='200' then 1 end)
                from keys k left join audit a on a.key_id=k.id group by k.id""")
            db.execute("pragma user_version=1")
        db.commit()
    db.execute("""create table if not exists key_input(
               id text primary key, last_photo real not null, model text not null)""")
    db.execute("""create table if not exists key_settings(
               id text primary key, name text not null, monitor_since real)""")
    # at: when the request arrived that wrote the row last; found: when its error was found; number: how many errors
    # this key has had. A resume clears what its person saw, by the number and not by either time.
    db.execute("""create table if not exists key_errors(id text primary key, at real, message text,
               found real, number integer not null default 0, first_number integer)""")
    if ERROR_COLUMNS.keys() - _columns(db, "key_errors"):
        db.execute("begin immediate")
        present = _columns(db, "key_errors")
        for column, kind in ERROR_COLUMNS.items():  # each by itself: a restored file can have one without the other
            if column not in present:
                db.execute(f"alter table key_errors add column {column} {kind}")
        db.commit()
    db.execute("""create table if not exists key_model_switches(
               id text, at real, previous_model text, model text, primary key(id, at))""")


@contextmanager
def connect(projects_dir):
    path = projects_dir.parent / "line-keys.sqlite"
    if read_form.active():
        with read_form.shaped(path, _arranged, _arrange, timeout=10) as db:
            yield db.seal()
        return
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        # Never inherit a build's NORMAL default, even for usage and refusal records. EXTRA is FULL for the write-ahead
        # log; while the store still uses a rollback journal it also syncs the folder after the journal is removed,
        # without which a power cut can bring the journal back and undo a revocation.
        db.execute("pragma synchronous=extra")
        _arrange(db)
        yield db
    _keep(path)


# Who issued, changed, paused or revoked a key stays on record: only line checks count towards the row cap.
KEY_EVENTS = ("created", "configured", "resumed", "revoked")
AUDIT_ROWS = 100000


def audit(db, kid, project, event, actor):
    now = time.time()
    if event in ("401", "429") and db.execute(
        "select 1 from audit where project=? and event=? and key_id is ? and at>=? limit 1",
        (project, event, kid, int(now // 60) * 60),
    ).fetchone():
        return
    row = db.execute("insert into audit values(?,?,?,?,?)", (now, kid, project, event, actor))
    db.execute("delete from audit where at < ?", (now - 90 * 86400,))
    db.execute(f"delete from audit where rowid <= ? and event not in ({','.join('?' * len(KEY_EVENTS))})",
               (row.lastrowid - AUDIT_ROWS, *KEY_EVENTS))
    if event == "created":
        db.execute("insert into key_stats(id,creator,created) values(?,?,?)", (kid, actor, now))
    elif event == "200":
        db.execute("update key_stats set last_used=?,total=total+1 where id=?", (now, kid))


def _text(raw, errors="surrogateescape"):
    """A text of this store, read as bytes (``cast(… as blob)``): SQLite's own error for one that is not UTF-8 would end
    the reading of every other key. A damaged byte stays as a character that no name can have (``readable_name``)."""
    return None if raw is None else raw.decode(errors=errors)


def readable_name(name):
    # A paste must not merge equipment names or change the apparent order of the adjacent key number.
    return readable_review(name) and not any(
        unicodedata.category(ch) in {"Cc", "Cs", "Zl", "Zp"}
        or ch in "\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069" for ch in name
    )


def _check_name(name):
    if not readable_name(name):
        raise ApiV2Error(422, "invalid_request", "라인 키 이름을 읽을 수 있는 문자로 한 줄에 입력하십시오.")


def issue(folder, project, actor, name, monitor=False):
    require_line()
    _check_name(name)
    secret = secrets.token_urlsafe(32)
    kid = uuid.uuid4().hex
    with connect(folder) as db:
        db.execute("insert into keys(id, project, digest) values(?,?,?)",
                   (kid, project, hashlib.sha256(secret.encode()).hexdigest()))
        db.execute("insert into key_settings values(?,?,?)", (kid, name, time.time() if monitor else None))
        audit(db, kid, project, "created", actor)
    return dict(id=kid, key=secret)


def _settings(project, kid, revoked, name, monitor_since):
    # The credential and normal equipment traffic never enter this version.
    name = _text(name)
    data = json.dumps([project, kid, bool(revoked), name, monitor_since], separators=(",", ":"))
    # Keep the original name in the revision even when a legacy key must be identified by number.
    return dict(name=name if readable_name(name) else None, monitor=monitor_since is not None, revoked=bool(revoked),
                revision=hashlib.sha256(data.encode()).hexdigest())


def _review(db, project, kid):
    row = db.execute("""
        select k.revoked,cast(c.name as blob),c.monitor_since from keys k
        left join key_settings c on k.id=c.id where k.project=? and k.id=?
    """, (project, kid)).fetchone()
    return _settings(project, kid, *row) if row else None


def review(folder, project, kid):
    from .approval_revision import previewing
    if previewing.get():
        path = folder.parent / "line-keys.sqlite"
        if not path.exists():
            return None
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=10)) as db:
            if not db.execute("select 1 from sqlite_master where name='key_settings'").fetchone():
                db.execute("create temp table key_settings(id text primary key, name text, monitor_since real)")
            return _review(db, project, kid)
    with connect(folder) as db:
        return _review(db, project, kid)


def _check(db, project, kid, expected):
    if expected is None:  # Legacy callers may omit the precondition.
        return
    current = _review(db, project, kid)
    if not current or current["revoked"] or current["revision"] != expected:
        raise ApiV2Error(412, "line_key_changed", "라인 키의 설정이나 회수 상태가 바뀌었습니다. 발급한 키를 다시 확인하십시오.")


def configure(folder, project, kid, actor, name, monitor, *, expected=None):
    require_line()
    with connect(folder) as db:
        db.execute("begin immediate")
        _check(db, project, kid, expected)
        if not db.execute("select 1 from keys where id=? and project=? and revoked=0", (kid, project)).fetchone():
            return False
        _check_name(name)
        db.execute("""insert into key_settings values(?,?,?) on conflict(id) do update set
                      name=excluded.name, monitor_since=case when excluded.monitor_since is null then null
                      else coalesce(key_settings.monitor_since, excluded.monitor_since) end""",
                   (kid, name, time.time() if monitor else None))
        audit(db, kid, project, "configured", actor)
        return True


def error_number(folder, kid):
    """The number of this key's last error (0 for none): what a person who resumes the line now can have seen."""
    require_line()
    with connect(folder) as db:
        row = db.execute("select number from key_errors where id=?", (kid,)).fetchone()
    return row[0] if row else 0


def resume(folder, project, kid, actor, *, seen, expected=None):
    """Clear the errors up to number ``seen``. An error found since then stays, and the line is not resumed."""
    require_line()
    with connect(folder) as db:
        db.execute("begin immediate")
        if not db.execute("select 1 from keys where id=? and project=? and revoked=0", (kid, project)).fetchone():
            return False
        now = time.time()
        error = db.execute("""select number,cast(message as blob),coalesce(first_number,number)
                              from key_errors where id=?""", (kid,)).fetchone()
        number = error[0] if error else 0
        if expected is None:
            if error and error[1] is not None and number > seen:
                raise ApiV2Error(409, "inference_busy", "재개를 확인하는 동안 새 오류가 발생했습니다. 오류를 확인한 뒤 다시 재개하십시오.")
        elif not ((error[2] if error and error[1] is not None else number) <= expected <= number):
            raise ApiV2Error(409, "line_error_changed", "라인 오류가 바뀌었으므로 중지 사유를 다시 확인하십시오.",
                             details=dict(stopNumber=number, stopReason=_shown(error[1], DAMAGED_ERROR) if error else None))
        db.execute("update key_errors set at=?,message=null,found=null where id=?", (now, kid))
        db.execute("update key_settings set monitor_since=? where id=? and monitor_since is not null", (now, kid))
        audit(db, kid, project, "resumed", actor)
        return True


def revoke(folder, project, kid, actor, *, expected=None):
    with connect(folder) as db:
        db.execute("begin immediate")
        _check(db, project, kid, expected)
        count = db.execute("update keys set revoked=1 where id=? and project=?", (kid, project)).rowcount
        if count:
            audit(db, kid, project, "revoked", actor)
        return bool(count)


def list_keys(folder, project, limit=100, offset=0):
    def timestamp(value):
        return datetime.fromtimestamp(value, timezone.utc).isoformat() if value is not None else None

    with connect(folder) as db:
        rows = db.execute("""
            select k.id,k.revoked,cast(s.creator as blob),s.created,s.last_used,s.total,cast(c.name as blob),c.monitor_since
            from keys k join key_stats s on k.id=s.id
            left join key_settings c on k.id=c.id
            where k.project=? order by s.created desc,k.id limit ? offset ?
        """, (project,limit,offset))
        return [
            dict(id=kid, createdBy=_text(actor, "replace"), createdAt=timestamp(created), scope="line_inference",
                 lastUsedAt=timestamp(last_used), useCount=count,
                 **_settings(project, kid, revoked, name, monitor_since))
            for kid, revoked, actor, created, last_used, count, name, monitor_since in rows
        ]


def _known_project(db, folder, project):
    """A project this installation has: one with a key, or a project folder (named ``<name>-<id>``)."""
    if db.execute("select 1 from keys where project=? limit 1", (project,)).fetchone():
        return True
    return isinstance(project, str) and re.fullmatch(r"[0-9a-f]{8}", project) is not None and any(
        path.is_dir() for path in Path(folder).glob(f"*-{project}"))


PER_MINUTE = 120  # requests one key may send in a clock minute


def authorize(folder, project, token):
    require_line()
    with connect(folder) as db:
        db.execute("begin immediate")
        row = db.execute("select id,revoked,window,used from keys where project=? and digest=?",
                         (project, hashlib.sha256(token.encode()).hexdigest())).fetchone()
        minute = int(time.time()) // 60
        if not row or row[1]:
            status = 401
        elif row[2] == minute and row[3] >= PER_MINUTE:
            status = 429
        else:
            db.execute("update keys set window=?,used=? where id=?",
                       (minute, row[3]+1 if row[2] == minute else 1, row[0]))
            status = 200
        # Failures for project numbers that do not exist are not recorded: anonymous traffic varying the
        # number would otherwise add a row per request.
        if row or _known_project(db, folder, project):
            audit(db, row[0] if row else None, project, str(status), "line")
        return status, row[0] if row else None


def key_name(folder, kid):
    """The equipment name a key has now: None for a key of an earlier version that has none, or one whose
    stored name cannot be shown."""
    with connect(folder) as db:
        row = db.execute("select cast(name as blob) from key_settings where id=?", (kid,)).fetchone()
    name = _text(row[0]) if row else None
    return name if readable_name(name) else None


def only_key(folder, project, kid):
    """No other line key was ever issued for this project; a revoked key counts as one."""
    with connect(folder) as db:
        return not db.execute("select 1 from keys where project=? and id<>? limit 1", (project, kid)).fetchone()


# Line keys whose latest photo could not be noted, and when it arrived. In memory: the store itself is what failed.
unrecorded: dict[str, float] = {}


def record_photo(folder, kid, model, received_at):
    with connect(folder) as db:
        db.execute("begin immediate")
        db.execute("""insert or ignore into key_model_switches
                      select id,?,model,? from key_input where id=? and model<>? and last_photo<=?""",
                   (received_at, model, kid, model, received_at))
        db.execute("""insert into key_input values(?,?,?) on conflict(id) do update
                      set last_photo=excluded.last_photo,model=excluded.model
                      where excluded.last_photo >= key_input.last_photo""", (kid, received_at, model))


def set_error(folder, kid, at, message):
    """``at``: when the request arrived. An error always stands from the moment it is found, also when its request
    arrived before a resume or before a photo that went well. A photo that went well (``message`` None) clears an
    error only if it arrived after the error was found."""
    with connect(folder) as db:
        if message is None:
            db.execute("""insert into key_errors(id,at) values(?,?) on conflict(id) do update
                          set at=excluded.at,message=null,found=null
                          where excluded.at>=case when key_errors.message is null then key_errors.at
                                                  else coalesce(key_errors.found,key_errors.at) end""", (kid, at))
        else:
            # Parts keep arriving while the line is stopped. Only an uninterrupted run of
            # the same message is one stop, even when the error text recurs after a clear.
            db.execute("""insert into key_errors(id,at,message,found,number,first_number) values(?,?,?,?,1,1)
                          on conflict(id) do update set at=excluded.at,message=excluded.message,found=excluded.found,
                          number=key_errors.number+1, first_number=case when key_errors.message=excluded.message
                          then coalesce(key_errors.first_number,key_errors.number) else key_errors.number+1 end""",
                       (kid, at, message, time.time()))


DAMAGED_ERROR = "저장된 오류 내용을 읽을 수 없습니다."


def _shown(raw, instead):
    """The stored text, or ``instead`` when it is damaged: nothing of a damaged text reaches a screen or a notice."""
    try:
        return _text(raw, "strict")
    except UnicodeDecodeError:
        return instead


_page = ContextVar("line_input_page", default=None)


@contextmanager
def input_page():
    """Home reads many projects of the same installation on one thread. Reuse only the connection.
    Each SELECT still reads committed data at the time of the individual project's check. Never
    share this handle with authorization, writes, another thread or the next request."""
    with ExitStack() as stack:
        token = _page.set((threading.get_ident(), stack, {}))
        try:
            yield
        finally:
            _page.reset(token)


@contextmanager
def _input_reader(folder):
    page = _page.get()
    if page is None or page[0] != threading.get_ident():
        with connect(folder) as db:
            yield db
        return
    _, stack, readers = page
    if folder not in readers:
        readers[folder] = stack.enter_context(connect(folder))
    yield readers[folder]


def input_sources(folder, project):
    """Every line of the project. One whose name or error cannot be read is listed and says so: its alerts, and those of
    the others, leave as before."""
    if not (folder.parent / "line-keys.sqlite").is_file():
        return []
    with _input_reader(folder) as db:
        rows = db.execute("""select k.id,k.revoked,c.monitor_since,i.last_photo,cast(i.model as blob),
                                    cast(c.name as blob),cast(e.message as blob),coalesce(e.number,0)
                             from keys k join key_stats s on k.id=s.id
                             left join key_input i on k.id=i.id
                             left join key_errors e on k.id=e.id
                             left join key_settings c on k.id=c.id
                             where k.project=? order by s.created,k.id""", (project,)).fetchall()
    return [(kid, revoked, armed, last, _text(model, "replace"),
             _shown(name, f"이름을 읽을 수 없는 라인 {kid[:8]}"), _shown(error, DAMAGED_ERROR), number)
            for kid, revoked, armed, last, model, name, error, number in rows]
