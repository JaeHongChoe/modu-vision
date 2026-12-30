"""Commissioning runs of a line PC.

The commissioning tool opens a short window for one run with the line key, renews it while it runs and
closes it at the end. While the window is open, a line request that names the run is answered exactly as
production would answer that photo at that moment, without audit sampling and without the release rule that keeps every
pass from a production line (``line_answers.PASS_RELEASED``): a trial can answer pass. It is recorded here, apart from
production: it never enters the decision history that verdicts derive from, field evidence, the review
queue, statistics, drift or exports. A request that names a run without a live window is answered 재검
(``commissioning_closed``), never pass, so a gateway left in commissioning mode makes every part a recheck.
"""
import json
import re
import time

from pydantic import BaseModel, Field

from . import line_keys, stored_values
from .errors import ApiV2Error

WINDOW_MAX_SECONDS = 300
CLOSED_REASON = "commissioning_closed"
# Newest records kept. The report of a run is a file on the line PC; these rows only let somebody look up an answer.
# Requests outside a window have a bound of their own, so that they never push out the answers of a run.
KEEP_RUNS, KEEP_CLOSED = 10000, 1000
# The first reason, as the index below and the ledgers of earlier versions have it. Only ``record`` writes this table.
_CLOSED = f"(json_extract(body,'$.reasons[0]') is '{CLOSED_REASON}')"
RUN = re.compile(r"[0-9a-f]{16}")


class WindowRequest(BaseModel):
    """Open or renew (``seconds`` > 0) or close (``seconds`` = 0) the window of one run."""
    run: str = Field(pattern=r"^[0-9a-f]{16}$")
    seconds: int = Field(ge=0, le=WINDOW_MAX_SECONDS)


class Window(BaseModel):
    run: str
    open: bool
    expiresAt: float | None = None


class OpenWindow(BaseModel):
    """A commissioning window that is open now, for the operation screen."""
    keyName: str | None = None
    openedAt: float
    expiresAt: float


def schema(db):
    db.execute("""create table if not exists mes.commissioning_window(id integer primary key check (id = 1),
        run text not null, key_id text not null, key_name text, opened_at real not null, expires_at real not null)""")
    db.execute("""create table if not exists mes.commissioning_decisions(id text primary key, at text not null,
        run text not null, body text not null)""")
    db.execute(f"create index if not exists mes.commissioning_kind on commissioning_decisions({_CLOSED})")


def current(db, now=None):
    """The window that is open now, or None."""
    now = time.time() if now is None else now
    row = db.execute("select run,key_id,key_name,opened_at,expires_at from mes.commissioning_window where id=1"
                     ).fetchone()
    if not row or row[4] <= now:
        return None
    return dict(run=row[0], keyId=row[1], keyName=row[2], openedAt=row[3], expiresAt=row[4])


def live(db, run, key_id, now=None):
    window = current(db, now)
    return bool(window and window["run"] == run and window["keyId"] == key_id)


def change(db, key_id, key_name, run, seconds, now=None):
    """Open, renew or close. Another run's live window is never replaced."""
    line_keys.require_line()
    now = time.time() if now is None else now
    db.execute("begin immediate")
    window = current(db, now)
    if window and (window["run"] != run or window["keyId"] != key_id):
        raise ApiV2Error(409, "commissioning_busy", "다른 시운전이 진행 중입니다. 그 시운전이 끝난 뒤 다시 시작하십시오.")
    if seconds == 0:
        db.execute("delete from mes.commissioning_window where id=1 and run=?", (run,))
        return dict(run=run, open=False, expiresAt=None)
    opened = window["openedAt"] if window else now
    db.execute("insert or replace into mes.commissioning_window values(1,?,?,?,?,?)",
               (run, key_id, key_name, opened, now + seconds))
    return dict(run=run, open=True, expiresAt=now + seconds)


def record(db, item, run):
    """Keep the answer of a commissioning request, apart from every production record."""
    item["commissioningRun"] = run
    item.pop("fieldImageAvailable", None)
    db.execute("insert or replace into mes.commissioning_decisions values(?,?,?,?)",
               (item["decisionId"], item["time"], run, json.dumps(item, ensure_ascii=False, default=str)))
    closed = stored_values.reason_codes(item.get("reasons"))[:1] == [CLOSED_REASON]
    db.execute(f"""delete from mes.commissioning_decisions where rowid in (select rowid from mes.commissioning_decisions
                   where {_CLOSED}=? order by rowid desc limit -1 offset ?)""", (closed, KEEP_CLOSED if closed else KEEP_RUNS))
