"""Installation-owned credentials for the single-photo endpoint."""
from contextlib import closing, contextmanager
import hashlib
import secrets
import sqlite3
import time
import uuid
from datetime import datetime, timezone


@contextmanager
def connect(projects_dir):
    with closing(sqlite3.connect(projects_dir.parent / "line-keys.sqlite", timeout=10)) as db, db:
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
        yield db


def audit(db, kid, project, event, actor):
    now = time.time()
    if event in ("401", "429") and db.execute(
        "select 1 from audit where project=? and event=? and key_id is ? and at>=? limit 1",
        (project, event, kid, int(now // 60) * 60),
    ).fetchone():
        return
    row = db.execute("insert into audit values(?,?,?,?,?)", (now, kid, project, event, actor))
    db.execute("delete from audit where at < ?", (now - 90 * 86400,))
    db.execute("delete from audit where rowid <= ?", (row.lastrowid - 100000,))
    if event == "created":
        db.execute("insert into key_stats(id,creator,created) values(?,?,?)", (kid, actor, now))
    elif event == "200":
        db.execute("update key_stats set last_used=?,total=total+1 where id=?", (now, kid))


def issue(folder, project, actor):
    secret = secrets.token_urlsafe(32)
    kid = uuid.uuid4().hex
    with connect(folder) as db:
        db.execute("insert into keys(id, project, digest) values(?,?,?)",
                   (kid, project, hashlib.sha256(secret.encode()).hexdigest()))
        audit(db, kid, project, "created", actor)
    return dict(id=kid, key=secret)


def revoke(folder, project, kid, actor):
    with connect(folder) as db:
        count = db.execute("update keys set revoked=1 where id=? and project=?", (kid, project)).rowcount
        if count:
            audit(db, kid, project, "revoked", actor)
        return bool(count)


def list_keys(folder, project, limit=100, offset=0):
    def timestamp(value):
        return datetime.fromtimestamp(value, timezone.utc).isoformat() if value is not None else None

    with connect(folder) as db:
        rows = db.execute("""
            select k.id,k.revoked,s.creator,s.created,s.last_used,s.total
            from keys k join key_stats s on k.id=s.id
            where k.project=? order by s.created desc,k.id limit ? offset ?
        """, (project,limit,offset))
        return [
            dict(id=kid, createdBy=actor, createdAt=timestamp(created), scope="line_inference",
                 lastUsedAt=timestamp(last_used), useCount=count, revoked=bool(revoked))
            for kid, revoked, actor, created, last_used, count in rows
        ]


def authorize(folder, project, token):
    with connect(folder) as db:
        db.execute("begin immediate")
        row = db.execute("select id,revoked,window,used from keys where project=? and digest=?",
                         (project, hashlib.sha256(token.encode()).hexdigest())).fetchone()
        minute = int(time.time()) // 60
        if not row or row[1]:
            status = 401
        elif row[2] == minute and row[3] >= 120:
            status = 429
        else:
            db.execute("update keys set window=?,used=? where id=?",
                       (minute, row[3]+1 if row[2] == minute else 1, row[0]))
            status = 200
        audit(db, row[0] if row else None, project, str(status), "line")
        return status, row[0] if row else None
