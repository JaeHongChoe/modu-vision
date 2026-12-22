"""Which photo the server sent to which account, and since when.

A pass that says a person saw the photo rests on this record and on nothing the client sends: the photo was served
to that account and at least ``MIN_SHOWN`` seconds went by before the pass (``require``). ``visibleMs`` is
information for the review pace and never decides.

What the rule does not do: whoever holds the account can fetch the photo with a script, wait and pass it. It stops a
pass on something that was never sent to the account, not a determined account holder. A photo the review screen loads
ahead of time counts from the moment it was sent.

The first time of each photo and account is kept in the project's own small store. It is not a decision and never
stands for one: losing it only means that the photo has to be opened again before a pass.
"""
from __future__ import annotations

from contextlib import closing
import logging
import sqlite3
import time

from . import store
from .errors import ApiV2Error

FILE = "shown.sqlite"
MIN_SHOWN = 0.4
# A display copy with a long side below this is a list thumbnail: nobody judges a part on it.
MIN_SIDE = 1024
NOT_SHOWN = ("이 계정으로 사진을 연 기록이 없거나 연 지 0.4초가 지나지 않아 합격을 기록하지 않았습니다. 사진을 열어 확인한 뒤 "
             "다시 확정하십시오. 두 번째 확인에서는 사진이 없는 기록을 합격으로 확정할 수 없습니다.")
PART_OFF = "이 프로젝트는 사진을 보지 않고 부품을 직접 확인한 합격을 받지 않습니다. 사진을 열어 확인하거나 불합격으로 판정하십시오."
# The scope key of a request the assistant makes in this process. Its photos go to the model, not to a person.
# An HTTP client cannot set a scope key.
ASSISTANT = "modu.assistant"

log = logging.getLogger(__name__)


def inspected(jid, pid):
    return f"inspection/{jid}/{pid}"


def line(decision_id):
    return f"line/{decision_id}"


def assistant_app(app):
    """The application as the assistant calls it."""
    async def call(scope, receive, send):
        await app({**scope, ASSISTANT: True}, receive, send)
    return call


def _open(path, mode):
    db = sqlite3.connect(path.as_uri() + "?mode=" + mode, uri=True, timeout=5)
    # A power cut may lose the latest rows. Showing a photo must not wait for the disk.
    db.execute("pragma synchronous=off")
    return db


def record(request, project, item):
    """Called by a photo route once its answer is ready. A failure never withholds the photo: the pass is refused."""
    if request.scope.get(ASSISTANT):
        return
    from .inspection import actor

    path, account = store.v2_dir(project) / FILE, actor(request)
    for attempt in range(2):
        now = time.time()
        try:
            with closing(_open(path, "rwc")) as db, db:
                db.execute("create table if not exists shown(item text not null, account text not null, "
                           "at real not null, primary key(item, account)) without rowid")
                row = db.execute("select at from shown where item=? and account=?", (item, account)).fetchone()
                if row is None or row[0] > now:  # a time ahead of the clock would never come due
                    db.execute("insert or replace into shown values(?,?,?)", (item, account, now))
            return
        except sqlite3.DatabaseError as error:
            log.warning("The time a photo was shown could not be recorded: %s", error)
            if isinstance(error, sqlite3.OperationalError) or attempt:
                return
            path.unlink(missing_ok=True)  # damaged: start again, the photos are opened again


def seen(project, account, item):
    """Whether the photo was sent to this account long enough ago."""
    path = store.v2_dir(project) / FILE
    if not path.is_file():
        return False
    try:
        with closing(_open(path, "ro")) as db:
            row = db.execute("select at from shown where item=? and account=?", (item, account)).fetchone()
    except sqlite3.DatabaseError as error:
        log.warning("The time a photo was shown could not be read: %s", error)
        return False
    return row is not None and time.time() - row[0] >= MIN_SHOWN


def part_check_allowed(state):
    return state.get("partCheckAllowed", True) is not False


def require(project, state, account, item, *, stated=False):
    """The basis of a person's pass: ``part`` when the request states that the part itself was checked (first
    decisions only; ``stated`` is never set for a second one), else ``photo`` by the server's own record."""
    if stated and part_check_allowed(state):
        return "part"
    if seen(project, account, item):
        return "photo"
    if stated:
        raise ApiV2Error(422, "part_check_off", PART_OFF)
    raise ApiV2Error(422, "photo_not_shown", NOT_SHOWN)


def photo_response(request, project, item, data, *, counts=True):
    """A display copy of an inspected photo. The browser asks again every time, so a photo another account opened
    on the same computer is not shown from its cache without this server knowing."""
    import hashlib
    from fastapi.responses import Response

    etag = f'"{hashlib.sha256(data).hexdigest()}"'
    headers = {"ETag": etag, "Cache-Control": "private, no-cache" if counts else "private, max-age=3600"}
    if counts:
        record(request, project, item)
    if counts and request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(data, media_type="image/jpeg", headers=headers)
