"""Rolling upload totals shared by all team projects on this installation."""
from contextlib import contextmanager
from dataclasses import dataclass
from contextvars import ContextVar
from datetime import datetime, timezone
import os
import uuid
from time import time as clock
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from backend.engine.job_store import JobStore


staged_replay = ContextVar("staged_replay", default=False)


def upload_limits():
    return (
        int(os.environ.get("MODU_MEMBER_UPLOAD_BYTES", 32 * 1024**3)),
        int(os.environ.get("MODU_MEMBER_UPLOAD_FILES", 50000)),
        int(os.environ.get("MODU_MEMBER_WINDOW_SECONDS", 86400)),
    )


def job_limit():
    return int(os.environ.get("MODU_MEMBER_ACTIVE_JOBS", 6))


def upload_usage(db, uid, cutoff):
    return db.execute(
        "select coalesce(sum(bytes),0),coalesce(sum(files),0) from member_uploads where actor=? and at>?",
        (uid, cutoff),
    ).fetchone()


def upload_view(limits, usage):
    byte_limit, file_limit, window = limits
    size, count = usage
    return dict(windowSeconds=window, bytes=dict(limit=byte_limit, used=size),
                files=dict(limit=file_limit, used=count))


def charge(request, files, *, payload_bytes=None):
    actor = getattr(request.state, "team_actor", None)
    if not actor or actor["administrator"] or staged_replay.get():
        return
    sizes = [f.size for f in files if hasattr(f, "filename")]
    if not sizes:
        return
    limits = upload_limits()
    byte_limit, file_limit, window = limits
    now = int(clock())
    size = sum(sizes) if payload_bytes is None else payload_bytes
    count = len(sizes)
    uid = actor["id"]
    store = request.state.team_accounts
    with store._db() as db:
        db.execute("""create table if not exists member_uploads(
            actor text, at integer, bytes integer, files integer, primary key(actor,at))""")
        db.execute("create index if not exists upload_expiry on member_uploads(at)")
        db.execute("delete from member_uploads where at<=?", (now-window,))
        usage = upload_usage(db, uid, now-window)
        total, number = usage
        if size + total <= byte_limit and count + number <= file_limit:
            db.execute("""insert into member_uploads values(?,?,?,?) on conflict(actor,at)
                       do update set bytes=bytes+excluded.bytes,files=files+excluded.files""", (uid, now, size, count))
            return
        retry = None
        for at, used, items in db.execute("select at,bytes,files from member_uploads where actor=? order by at", (uid,)):
            total -= used
            number -= items
            if size + total <= byte_limit and count + number <= file_limit:
                retry = at + window
                break
        audit_refusal(db, store, uid, "upload", now, window)
    if retry is None:
        message = "한 번에 보낼 수 있는 파일 수 또는 용량을 넘었습니다. 묶음을 줄이십시오."
    else:
        when = datetime.fromtimestamp(retry, timezone.utc).isoformat()
        message = f"계정 업로드 한도에 도달했습니다. {when} 이후 다시 시도하십시오."
    from backend.api.v2.errors import ApiV2Error
    raise ApiV2Error(429, "upload_quota", message, details={**upload_view(limits, usage), "retryAfterSeconds": retry-now if retry else None})


def audit_refusal(db, store, uid, kind, now, window):
    db.execute("create table if not exists quota_refusals(actor text,kind text,at integer,primary key(actor,kind))")
    db.execute("delete from quota_refusals where at<=?", (now-window,))
    if db.execute("insert or ignore into quota_refusals values(?,?,?)", (uid, kind, now)).rowcount:
        store._audit(db, uid, "quota." + kind, None, "denied")


_principal = ContextVar("job_quota_principal", default=None)


@contextmanager
def member_context(actor, accounts):
    principal = (actor["id"], accounts) if actor and not actor["administrator"] else None
    token = _principal.set(principal)
    try:
        yield
    finally:
        _principal.reset(token)


def job_usage(db, uid, *, prune=False):
    import psutil

    cols = {column[1] for column in db.execute("pragma table_info(member_jobs)")}
    if not cols:
        return 0
    expiry = "expires" if "expires" in cols else "null"
    now = clock()
    active = 0
    for jid, pid, started, expires in db.execute(
            f"select id,pid,started,{expiry} from member_jobs where actor=?", (uid,)):
        live = expires is None or expires > now
        if live and pid is not None:
            try:
                live = psutil.Process(pid).create_time() == started
            except psutil.NoSuchProcess:
                live = False
        if live:
            active += 1
        elif prune:
            db.execute("delete from member_jobs where id=?", (jid,))
    return active


def allowances(request):
    actor = getattr(request.state, "team_actor", None)
    if not actor or actor["administrator"]:
        return dict(uploads=None, jobs=None)

    from backend.engine.job_store import ledger

    limits = upload_limits()
    uid = actor["id"]
    with request.state.team_accounts._db() as db:
        exists = db.execute("select 1 from sqlite_master where name='member_uploads'").fetchone()
        uploads = upload_usage(db, uid, int(clock())-limits[2]) if exists else (0, 0)
    with ledger()._connect() as db:
        db.execute("begin")
        jobs = job_usage(db, uid)
    return dict(uploads=upload_view(limits, uploads), jobs=dict(limit=job_limit(), used=jobs))


def reserve_job(db, jid, *, thread=False, expires=None):
    principal = _principal.get()
    if not principal:
        return
    import psutil
    from backend.api.v2.errors import ApiV2Error

    uid, accounts = principal
    db.execute("""create table if not exists member_jobs(
               id text primary key, actor text, pid integer, started real)""")
    if not any(col[1] == "expires" for col in db.execute("pragma table_info(member_jobs)")):
        db.execute("alter table member_jobs add column expires real")
    db.execute("delete from member_jobs where expires <= ?", (clock(),))
    db.execute("create index if not exists member_job_actor on member_jobs(actor)")
    db.execute("""create trigger if not exists release_member_job after update of state on jobs
        when new.state in ('completed','failed','aborted','interrupted')
        begin delete from member_jobs where id=new.id; end""")
    used = job_usage(db, uid, prune=True)
    limit = job_limit()
    if used >= limit:
        with accounts._db() as audit:
            audit_refusal(audit, accounts, uid, "jobs", int(clock()), upload_limits()[2])
        raise ApiV2Error(429, "job_quota", "계정의 대기·실행 작업 한도에 도달했습니다. 작업이 끝나면 다시 시도하십시오.",
                         details=dict(limit=limit, used=used))
    process = psutil.Process() if thread else None
    db.execute("insert into member_jobs(id,actor,pid,started,expires) values(?,?,?,?,?)",
               (jid, uid, process.pid if process else None, process.create_time() if process else None, expires))


@dataclass
class LocalSlot:
    book: "JobStore"
    jid: str

    def activate(self):
        from backend.api.v2.errors import not_found
        with self.book._tx() as db:
            if not db.execute("update member_jobs set expires=null where id=? and (expires is null or expires>?)",
                              (self.jid, clock())).rowcount:
                raise not_found("가져오기 작업")

    def release(self):
        with self.book._tx() as db:
            db.execute("delete from member_jobs where id=?", (self.jid,))


def local_slot(*, expires=None):
    if not _principal.get():
        return None
    from backend.engine.job_store import ledger
    slot = LocalSlot(ledger(), "local-" + uuid.uuid4().hex)
    with slot.book._tx() as db:
        reserve_job(db, slot.jid, thread=True, expires=expires)
    return slot


@contextmanager
def thread_slot():
    """Hold one slot through startup and transfer it to the worker on success."""
    slot = local_slot()
    if slot is None:
        yield lambda target: target
        return

    def wrap(target):
        def run(*args, **kwargs):
            # Sequential children of one admitted candidate search use its slot.
            with member_context(None, None):
                try:
                    return target(*args, **kwargs)
                finally:
                    slot.release()
        return run

    try:
        yield wrap
    except BaseException:
        slot.release()
        raise
