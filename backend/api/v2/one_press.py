"""Look up the owner of an optional request key before repeating a write."""
from contextlib import nullcontext
from hashlib import sha256
import json
from threading import Lock
from weakref import WeakValueDictionary

from .errors import ApiV2Error

_locks = WeakValueDictionary()
_guard = Lock()


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def number(request, kind, key=None):
    from .routes import IDEMPOTENCY_KEY
    if key is None:
        key = getattr(request, "headers", {}).get("idempotency-key")
    if key is None:
        return None
    if not IDEMPOTENCY_KEY.fullmatch(key):
        raise ApiV2Error(422, "invalid_request", "Idempotency-Key는 영문자, 숫자, . _ : - 로 1~128자여야 합니다.")
    actor = getattr(request.state, "team_actor", None)
    return digest([kind, actor.get("id", actor["username"]) if actor else None, key])


def admission(number):
    # No project lock while waiting for a long upload or inference. Unrelated keys proceed.
    if number is None:
        return nullcontext()
    with _guard:
        return _locks.setdefault(number, Lock())


def check(saved, sent):
    if saved != sent:
        raise ApiV2Error(409, "idempotency_conflict", "같은 요청 번호로 다른 내용이 이미 접수되었습니다.")


def stamp(request, kind, inputs):
    key = number(request, kind)
    return dict(requestDigest=key, inputDigest=digest(inputs)) if key else {}


def existing(db, table, fields):
    """Find a receipt in its owner's existing JSON rows. Table names are internal constants."""
    if not fields:
        return None
    row = db.execute(f"SELECT id,body FROM {table} WHERE json_extract(body,'$.requestDigest')=?",
                     (fields["requestDigest"],)).fetchone()
    if row:
        record = json.loads(row[1])
        check(record["inputDigest"], fields["inputDigest"])
        return row[0], record


def project_job(request, project, kind, inputs, begin, replay):
    from . import photo_pages
    fields = stamp(request, kind, inputs)
    with admission(fields.get("requestDigest")):
        if fields:
            with photo_pages.connection(project) as db:
                previous = existing(db, "jobs", fields)
            if previous:
                return dict(replay(*previous), idempotentReplay=True)
        return begin(fields)
