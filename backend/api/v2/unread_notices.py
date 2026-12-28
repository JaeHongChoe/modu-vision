"""A queued notice or mail whose text cannot be read (a damaged page of the ledger file).

It says nothing to its receiver, and as the first of its queue it would keep every later one waiting, a reject too. So it
is taken out: its bytes are kept here under its delivery number, the delivery record says so, and the queue goes on in
the same round. What it was about is not lost. The numbers around it say which decision it was (``_about``): when that can
be read in the ledger, its verdict of now is queued again. Else, and for an alert, the operation overview names the notice
until a manager has seen it (``listed``)."""
from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Literal

from pydantic import BaseModel, Field

from . import record_recovery
from .alert_retries import ALERT_KINDS, AlertKind

QUEUES = dict(webhook="outbox", mail="mail_outbox")
# What else is kept under the number of an entry.
BESIDE = dict(webhook=("alert_first_failure", "alert_round_start", "manual_alert_round"),
              mail=("mail_first_failure", "mail_round_start", "mail_manual_round"))
UNREADABLE = "notice_unreadable"   # in the delivery record: taken out, and named in the overview
REWRITTEN = "notice_rewritten"     # taken out, and the verdict of now is queued in its place
SHOWN = 20


class UnreadNotice(BaseModel):
    deliveryId: int
    channel: Literal["webhook", "mail"]
    type: AlertKind | None = None
    decisionId: str | None = None
    foundAt: str


class UnreadNotices(BaseModel):
    """저장된 내용을 읽을 수 없어 보내지 못한 통보와 메일."""
    count: int
    items: list[UnreadNotice]


def schema(db):
    # ``owed``: nothing was queued in its place. ``seen``: when a manager confirmed that they read it.
    db.execute("""create table if not exists mes.unread_notices(channel text, id integer, body, at text not null,
                  decision text, type text, owed integer not null, seen text, primary key(channel,id))""")


def read(body):
    """The notice that a queue entry holds, or None: one that names neither its kind nor a decision is none."""
    item = record_recovery.readable(body)
    if item is None:
        return None
    named = item.get("type") if item.get("type") is not None else item.get("decisionId")
    return item if isinstance(named, str) and named else None


def _about(db, oid, body):
    """``(the decisions this entry can be about, is a newer notice of its decision queued or sent)``. The text says it
    when that part of it is whole. Else the revision it was numbered with, which records of one moment can share."""
    from . import decision_records

    revision, = db.execute("select revision from mes.outbox where id=?", (oid,)).fetchone()
    name = re.search(r'"decisionId": ?"([^"\\]+)"', body if isinstance(body, str) else "")
    if name and db.execute("select 1 from mes.decisions where id=?", (name[1],)).fetchone():
        current = decision_records._notice_revision(db, name[1])
        if revision is None or current is not None:
            return {name[1]}, revision is not None and current > revision
    return {identifier for identifier, in db.execute(
        "select id from mes.notice_told where queued=? union select id from mes.decision_revisions where revision=?",
        (oid, revision))}, False


def set_aside(db, channel, oid, *, again=True):
    """Take this entry out of its queue, inside the transaction that looks for the next one. ``again``: queue what it was
    about anew (not when the queue itself is being cleared). Returns the code for the delivery record and the kind of
    notice, as far as anybody can tell."""
    from . import decision_records

    table = QUEUES[channel]
    body, raw = db.execute(f"select body,{record_recovery.AS_FOUND} from mes.{table} where id=?", (oid,)).fetchone()
    kind = re.search(r'"type": ?"([a-z_]+)"', body if isinstance(body, str) else "")
    kind = kind[1] if kind and (kind[1] in ALERT_KINDS or kind[1] == "test") else None
    decisions, superseded = _about(db, oid, body) if channel == "webhook" and kind is None else (set(), False)
    lost = set()
    if again and not superseded:
        follow, sent = db.execute("select follow,sent from mes.outbox where id=?", (oid,)).fetchone() if decisions else (0, None)
        for identifier in sorted(decisions):
            row = db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()
            record = (read(row[0]) if row else None) or {}
            # A pass that waited in a restored backup is not told under a new revision: a reject can have been told since.
            late = sent == decision_records.RESTORED and record.get("verdict") in ("합격", "OK")
            if record.get("decisionId") == identifier and not late:
                decision_records.queue_notice(db, identifier, row[0], follow=bool(follow))
            else:
                lost.add(identifier)
                if late:   # ... and ``notice_follow`` does not tell it again either: the overview names it
                    db.execute("update mes.notice_told set sure=1 where id=? and verdict in ('합격','OK')", (identifier,))
    owed = bool(lost) or not decisions and kind != "test"
    db.execute("insert or replace into mes.unread_notices values(?,?,?,?,?,?,?,null)", (
        channel, oid, raw, datetime.now(timezone.utc).isoformat(), min(lost or decisions, default=None), kind, int(owed)))
    db.execute(f"delete from mes.{table} where id=?", (oid,))
    for name in BESIDE[channel]:
        db.execute(f"delete from mes.{name} where id=?", (oid,))
    return (UNREADABLE if owed or not again or not decisions else "superseded" if superseded else REWRITTEN,
            "decision" if decisions else kind)


def sweep(db, channel, *, again=False):
    """Every entry of the queue that cannot be read, before a statement asks all of them what they are. ``again``: the
    queue is kept (``set_aside``)."""
    for oid, body, valid in db.execute(f"select id,body,json_valid(body) from mes.{QUEUES[channel]}").fetchall():
        if not valid or read(body) is None:
            set_aside(db, channel, oid, again=again)


def listed(db):
    """For the operation overview: what nobody was told of and nobody has confirmed yet, or None."""
    rows = db.execute("""select id,channel,type,decision,at from mes.unread_notices where owed=1 and seen is null
                         order by at desc,id desc""").fetchall()
    return dict(count=len(rows), items=[
        dict(deliveryId=oid, channel=channel, type=kind if kind in ALERT_KINDS else None, decisionId=decision, foundAt=at)
        for oid, channel, kind, decision, at in rows[:SHOWN]]) if rows else None


class ShownNotice(BaseModel):
    deliveryId: int = Field(strict=True, ge=0, le=2**63 - 1)
    channel: Literal["webhook", "mail"]
    foundAt: str


class ShownNotices(BaseModel):
    items: list[ShownNotice] = Field(max_length=SHOWN)


def confirm(db, page):
    """Only this page. A delivery number may have been used again since the manager saw it."""
    now = datetime.now(timezone.utc).isoformat()
    return db.executemany("""update mes.unread_notices set seen=? where owed=1 and seen is null
                             and channel=? and id=? and at=?""",
                          [(now, n.channel, n.deliveryId, n.foundAt) for n in page.items]).rowcount
