"""Look up the owner of an optional request key before repeating a write."""
from contextlib import nullcontext
from hashlib import sha256
import json
from threading import Lock
from weakref import WeakValueDictionary

from pydantic import BaseModel, model_serializer

from backend.contracts.josa import particle

from .errors import ApiV2Error


class Receipt(BaseModel):
    """Wire marker on a replay only. Older clients still receive the original object on first admission."""
    idempotentReplay: bool | None = None

    @model_serializer(mode="wrap")
    def _receipt(self, serialize):
        data = serialize(self)
        if self.idempotentReplay is None:
            data.pop("idempotentReplay", None)
        return data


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
    return digest([kind, (actor.get("id") or actor["username"]) if actor else None, key])


def admission(number):
    # No project lock while waiting for a long upload or inference. Unrelated keys proceed.
    if number is None:
        return nullcontext()
    with _guard:
        return _locks.setdefault(number, Lock())


USED = "usedRequests"   # in the settings of a project: the requests whose object was deleted, with what it was


def deleted(what):
    """A request answers for one press. What it made was deleted since: sent again, by a slow connection or by a browser that
    repeats, it makes nothing. Another press has another number."""
    return ApiV2Error(410, "request_item_deleted", f"이 요청으로 만든 {what}{particle(what, '이/가')} 삭제되어 다시 만들지 않았습니다.")


def use_up(state, number, what):
    """In the commit that deletes what this request made."""
    if number:
        state.setdefault(USED, {})[number] = what


def refuse_used(state, number):
    if number and (what := (state.get(USED) or {}).get(number)):
        raise deleted(what)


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
    row = db.execute(f"""SELECT id,body FROM {table}
                         WHERE CASE WHEN json_valid(CAST(body AS blob))
                                    THEN json_extract(body, '$.requestDigest') END = ?""",
                     (fields["requestDigest"],)).fetchone()
    if row:
        record = json.loads(row[1])
        if record.get("deletedAt"):   # only a model is deleted and keeps its row
            raise deleted("모델")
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
