"""After a restore the server raises nothing to a pass by itself (ruling of 2026-12-24).

The original server can have told a person's reject after the backup, and nobody can see that here. So every record of the
restored backup is marked (``mark``), and as long as its mark stands a notice that says pass leaves only as the pass that
waited in the backup, under the number and the revision it had (``decision_records._waited_pass``). Every other pass is
held: not sent, given no new revision, and named in the operation overview (``listed``). Only a person who decides the
record on this server takes the mark away (``waits``, ``decided``). No timer, setting or start does, and nothing here
compares times. A record that is no pass any more is told as ever and leaves the list.

Beside the marks stands the lowest revision that a new notice gets (``floor``): the clock of this server can be behind the
one the original server numbered its last notices with."""
from __future__ import annotations

import json
import sqlite3
import time
from contextlib import closing
from typing import Literal

from pydantic import BaseModel

from . import record_recovery, verdicts

PASS = ("합격", "OK")
HELD = "restored_pass_held"   # in the delivery record, and the reason in the overview
MESSAGE = ("복원한 백업에 있던 판정 {:,}건이 지금은 합격으로 읽히지만 합격 통보를 보류했습니다. 백업 뒤에 원래 서버가 이 부품을 불합격으로 "
           "통보했을 수 있습니다. 사진을 사람이 다시 판정하면 그 판정을 통보합니다.")
AHEAD = 48 * 3600 * 1000   # milliseconds between the restore and the revisions of its first notices
SHOWN = 20


class RestoredPass(BaseModel):
    decisionId: str
    name: str | None = None


class RestoredPasses(BaseModel):
    """복원한 백업에 있던 판정 가운데 합격으로 읽히지만 통보를 보류한 것. 사람이 다시 판정하면 목록에서 빠진다."""
    count: int
    reason: Literal["restored_pass_held"] = "restored_pass_held"
    message: str
    items: list[RestoredPass]


def schema(db, place="mes"):
    # ``said``: what people had said of the record in the backup (``_words``). ``held``: a pass of it is held back.
    db.execute(f"""create table if not exists {place}.restored_records(
                   id text primary key, said text not null, held integer not null default 0)""")
    db.execute(f"create table if not exists {place}.restored_revision(id integer primary key check(id=1), floor integer not null)")


# ---------------------------------------------------------------- the restore (``team_restore``)

def mark(db, runs):
    """Mark every record of a restored ledger, which is ``main`` here, and set the lowest revision. ``runs``: the receipts of
    the project's inspections. A photo that was judged there and has no readable record is written again from there."""
    schema(db, "main")
    db.execute("delete from restored_records")
    for identifier, body in db.execute("select id,body from decisions").fetchall():
        _add(db, identifier, _words((record_recovery.readable(body) or {}).get("overrideHistory")))
    for path in runs:
        said = {}
        try:
            with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as run:
                judged = run.execute("select id from photos where result is not null or decision is not null").fetchall()
                if run.execute("select 1 from sqlite_master where type='table' and name='decisions'").fetchone():
                    for pid, actor, at in run.execute("select pid,actor,at from decisions"):
                        said.setdefault(pid, set()).add((actor, at))
        except sqlite3.DatabaseError:
            continue   # nothing is written again from an inspection that cannot be read
        for pid, in judged:
            _add(db, f"{path.parent.name}-{pid}", said.get(pid, set()))
    numbered = db.execute("select 1 from sqlite_master where name='decision_revisions'").fetchone()
    highest = db.execute("select max(revision) from decision_revisions").fetchone()[0] if numbered else None
    before = db.execute("select floor from restored_revision").fetchone()
    lowest = max(int(time.time() * 1000), highest or 0, before[0] if before else 0) + AHEAD
    db.execute("insert or replace into restored_revision values(1,?)", (lowest,))
    return lowest


def _add(db, identifier, said):
    row = db.execute("select said from restored_records where id=?", (identifier,)).fetchone()
    said = said | {tuple(word) for word in json.loads(row[0])} if row else said
    db.execute("insert or replace into restored_records(id,said) values(?,?)", (identifier, json.dumps(sorted(said, key=str))))


def _words(history):
    """Who said something of the record, and when: enough to know an entry of its history again."""
    return {(entry.get("actor"), entry.get("at")) for entry in history if isinstance(entry, dict)
            and all(isinstance(entry.get(key), str) for key in ("actor", "at"))} if isinstance(history, list) else set()


# ---------------------------------------------------------------- the running server

def floor(db):
    row = db.execute("select floor from mes.restored_revision").fetchone()
    return row[0] if row else 0


def marked(db, identifier):
    return db.execute("select 1 from mes.restored_records where id=?", (identifier,)).fetchone() is not None


def waits(db, identifier, body):
    """Does this record wait for a person before a pass of it is told? A decision of a person that the backup did not have
    ends it, in the transaction that stores the decision. An undo, a disagreement, an answer to a region and a decision
    repeated from another record are none: what they leave standing was said before the backup, or not of this record."""
    row = db.execute("select said from mes.restored_records where id=?", (identifier,)).fetchone()
    if row is None:
        return False
    known = {tuple(word) for word in json.loads(row[0])}
    history = (record_recovery.readable(body) or {}).get("overrideHistory")
    new = [entry for entry in history if isinstance(entry, dict) and isinstance(entry.get("act"), dict)
           and entry["act"].get("kind") in (verdicts.DECIDE, verdicts.AGREE, verdicts.SETTLE)
           ] if isinstance(history, list) else []
    if _words(new) - known:
        decided(db, identifier)
        return False
    return True


def decided(db, identifier):
    db.execute("delete from mes.restored_records where id=?", (identifier,))


def hold(db, identifier):
    """Keep a pass of this record back, if it is one of the backup that nobody has decided since. ``notice_follow`` looks at
    the record from now on, so that it is told, and leaves the list, when it is no pass any more."""
    if not db.execute("update mes.restored_records set held=1 where id=?", (identifier,)).rowcount:
        return False
    db.execute("insert or ignore into mes.notice_told(id,verdict,sure) values(?,'재검',0)", (identifier,))
    return True


def held(db, identifier):
    return db.execute("select 1 from mes.restored_records where id=? and held=1", (identifier,)).fetchone() is not None


def no_pass(db, identifier):
    """The record reads no pass any more: it leaves the list, and its mark stays."""
    db.execute("update mes.restored_records set held=0 where id=?", (identifier,))


def listed(db):
    """For the operation overview, or None. Without a receiver there is nothing to hold back."""
    if not db.execute("select 1 from mes.hook").fetchone():
        return None
    count, = db.execute("select count(*) from mes.restored_records where held=1").fetchone()
    return dict(count=count, message=MESSAGE.format(count), items=[
        dict(decisionId=identifier, name=name if isinstance(name, str) else None) for identifier, name in db.execute(
            """select r.id,json_extract(case when json_valid(d.body) then d.body end,'$.name')
               from mes.restored_records r left join mes.decisions d using(id)
               where r.held=1 order by d.at desc,r.id limit ?""", (SHOWN,))]) if count else None
