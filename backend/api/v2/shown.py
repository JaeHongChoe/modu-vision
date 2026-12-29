"""Which photo the server sent to which account, and since when; and what a person's pass may rest on.

A pass by a person has one of two bases (``require``, ``require_part``), and which one counts depends on what is judged:

``photo``  The whole photo was sent to that account by this server start and at least ``MIN_SHOWN`` seconds went by
           before the pass. This record is the server's own; nothing the client sends stands for it. It is the only basis for an
           inspected photo (first decision, second one and settlement) and for the second decision on a line record.
           It counts for the first decision on a line record and for its settlement too.
``part``   The person states that the part itself was checked and writes down what was checked. It counts for the
           first decision on a line record without a photo that can be shown, and for a manager's settlement of one, while
           the project takes it (``partCheckAllowed``, ``require_part``), and nowhere else. On a line record with its photo the statement is
           refused (``line_inference.confirm_line``, ``part_check_not_available``). A
           request that carries the statement for an inspected photo is refused whatever that setting says
           (``refuse_part``): the review page of inspected photos has no field for it. So nobody can pass an
           inspected photo that can no longer be shown.

A reject needs neither: it lets no defect out.

A pass is asked for a second thing besides its basis: when the request says how long the photo (or the form of a record
without one) was on screen, ``visibleMs``, and that is under 0.4 s, it is refused (``inspection.refuse_hasty_pass``, 422
``pass_too_fast``). The two prove different things. The record above proves that the photo reached the account; a photo that
was fetched ahead satisfies it without having been drawn. The reported time is the only thing that says how long it was
drawn. So the page's word can make a pass harder and never easier: a long time stands for no missing photo, and a request
without the value is unmeasured and refused for nothing.

What counts as sent (``Sent``): the server handed the last byte of a full answer to the connection and the connection
was still open then. A 304, a thumbnail, a tile or a transfer that ended early never counts. What the server cannot
know: that the last bytes arrived. The end of a photo (what the operating system and the web server still hold, up to
some hundred kilobytes) may be lost afterwards, and a reverse proxy in front takes the photo in place of the browser.

What the rule does not do: whoever holds the account can fetch the photo with a script, wait and pass it. It stops a
pass on something that was never sent to the account, not a determined account holder. A photo the review screen loads
ahead of time counts from the moment it was sent.

The time is read from a clock nobody can set (``time.monotonic``). It means something only within one server start,
so a record of an earlier start is no record. The first time of each photo and account is kept in the project's own
small store. It is not a decision and never stands for one: losing it only means that the photo has to be opened
again before a pass.
"""
from __future__ import annotations

from contextlib import closing
import logging
import sqlite3
import time
from uuid import uuid4

import anyio
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool

from . import store
from .errors import ApiV2Error

FILE = "shown.sqlite"
MIN_SHOWN = 0.4
# This server start. The clock of another one says nothing here.
START = uuid4().hex
# A display copy with a long side below this is a list thumbnail: nobody judges a part on it.
MIN_SIDE = 1024
NOT_SHOWN = ("이 계정으로 사진을 연 기록이 없거나 연 지 0.4초가 지나지 않아 합격을 기록하지 않았습니다. 사진을 열어 확인한 뒤 "
             "다시 확정하십시오.")
# The second person on a record without a photo. The page says the same above the form, to everybody.
NO_SECOND = "사진이 없는 기록은 두 번째 확인에서 합격으로 확정할 수 없습니다. 불합격으로 확정하거나 재검으로 두십시오."
NO_PART = ("검사 사진의 판정에는 부품을 직접 확인했다는 표시나 내용을 함께 보낼 수 없어 기록하지 않았습니다. 사진을 열어 확인한 뒤 "
           "표시와 내용 없이 다시 확정하십시오.")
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


def by_assistant(request):
    """What a history entry says of a decision that a person gave on a card of the assistant. Without it an entry says
    nothing of the way: those of earlier versions have none."""
    return {"viaAssistant": True} if getattr(request, "scope", {}).get(ASSISTANT) else {}


def _open(path, mode):
    db = sqlite3.connect(path.as_uri() + "?mode=" + mode, uri=True, timeout=5)
    # A power cut may lose the latest rows. Showing a photo must not wait for the disk.
    db.execute("pragma synchronous=off")
    return db


def record(project, account, item, at):
    """The whole photo was sent to ``account`` at ``at`` (``time.monotonic``). A failure never withholds the photo:
    the pass is refused."""
    path = store.v2_dir(project) / FILE
    for attempt in range(2):
        try:
            with closing(_open(path, "rwc")) as db, db:
                db.execute("create table if not exists sent(item text not null, account text not null, "
                           "start text not null, at real not null, primary key(item, account)) without rowid")
                row = db.execute("select start, at from sent where item=? and account=?", (item, account)).fetchone()
                if row is None or row[0] != START or row[1] > at:  # the first time in this start stays
                    db.execute("insert or replace into sent values(?,?,?,?)", (item, account, START, at))
            return
        except sqlite3.DatabaseError as error:
            log.warning("The time a photo was sent could not be recorded: %s", error)
            if isinstance(error, sqlite3.OperationalError) or attempt:
                return
            path.unlink(missing_ok=True)  # damaged: start again, the photos are opened again


def seen(project, account, item):
    """Whether this server start sent the whole photo to this account long enough ago."""
    path = store.v2_dir(project) / FILE
    if not path.is_file():
        return False
    try:
        with closing(_open(path, "ro")) as db:
            row = db.execute("select at from sent where item=? and account=? and start=?",
                             (item, account, START)).fetchone()
    except sqlite3.DatabaseError as error:
        log.warning("The time a photo was sent could not be read: %s", error)
        return False
    return row is not None and time.monotonic() - row[0] >= MIN_SHOWN


async def _gone(receive):
    """Whether the other side has closed the connection, without waiting for it."""
    for _ in range(4):  # the request's own (empty) body may still be unread
        message = None
        with anyio.CancelScope() as scope:
            scope.cancel()
            message = await receive()
        if message is None:
            return False
        if message["type"] == "http.disconnect":
            return True
    return False


class Sent(Response):
    """A photo that counts as shown once all of it was sent. ``done(at)`` stores that; it is called at most once and
    not at all when the connection closed before the end."""

    def __init__(self, content, done, **more):
        super().__init__(content, **more)
        self.done = done

    async def __call__(self, scope, receive, send):
        await send({"type": "http.response.start", "status": self.status_code, "headers": self.raw_headers})
        # Returns when the server has taken all of it from us. Only then the end of the answer is announced.
        await send({"type": "http.response.body", "body": self.body, "more_body": True})
        at, whole = time.monotonic(), not await _gone(receive)
        await send({"type": "http.response.body", "body": b"", "more_body": False})
        if whole:
            await run_in_threadpool(self.done, at)


def part_check_allowed(state):
    return state.get("partCheckAllowed", True) is not False


def refuse_part(*said):
    """An inspected photo has one basis, the photo. A request that says that the part itself was checked (``said``: the
    statement and its note) is refused, whatever the project allows for line records and also when the photo was sent:
    it is not read as a pass on the photo. No screen sends this for an inspected photo. Asked before anything of the
    photo is read, so the answer tells nothing about it."""
    if any(said):
        raise ApiV2Error(422, "part_check_not_for_photos", NO_PART)


def require(project, account, item):
    """A person's pass on a photo, inspected or of the line: the server's own record that it was sent to them."""
    if not seen(project, account, item):
        raise ApiV2Error(422, "photo_not_shown", NOT_SHOWN)


def require_part(state, *, second):
    """A person's pass on a line record without a photo, with the statement that the part itself was checked. ``second``: a
    pass of somebody else waits for this one. Two statements about a part nobody can show are no two looks at it."""
    if second:
        raise ApiV2Error(422, "photo_not_shown", NO_SECOND)
    if not part_check_allowed(state):
        raise ApiV2Error(422, "part_check_off", PART_OFF)


def sent_response(request, project, item, data, **more):
    """The photo as an answer that counts for the person asking, unless the assistant asks for the model."""
    from .inspection import actor

    if request.scope.get(ASSISTANT):
        return Response(data, **more)
    account = actor(request)
    return Sent(data, lambda at: record(project, account, item, at), **more)


def photo_response(request, project, item, data, *, counts=True, content=None):
    """A display copy of an inspected photo. The browser asks again every time. A copy it already has is confirmed
    without the photo (304), and that never counts: the review screen asks under an address of its own, so that no
    copy from another account or an earlier start of the server answers."""
    import hashlib

    etag = f'"{hashlib.sha256(data).hexdigest()}"'
    headers = {"ETag": etag, "Cache-Control": "private, no-cache" if counts else "private, max-age=3600"}
    if content:
        headers["X-Photo-Content"] = content
    if not counts:
        return Response(data, media_type="image/jpeg", headers=headers)
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return sent_response(request, project, item, data, media_type="image/jpeg", headers=headers)
