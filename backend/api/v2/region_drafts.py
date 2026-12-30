"""Private, revisioned working copies of the reading-region editor.

Each person keeps one draft per project (reference photo, regions, rules, transcriptions) so a reload or another
device shows the same work. On a team server the draft belongs to the signed-in account; a single-user server has
one person, who keeps it under a fixed identity. Process-token callers on a team server have no draft.
"""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import sqlite3
from time import time as _now
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Request, Response
from pydantic import Field

from backend.assistant.catalogue import policy
from . import routes, store
from .errors import ApiV2Error, not_found
from .ocr_family import ReadingRegion, Strict

router = APIRouter(prefix="/projects/{project_id}/ocr/region-draft")
TTL = 30 * 24 * 60 * 60
# The one person of a single-user server (no accounts).
SINGLE_USER = {"id": "single-user"}


class DraftRegion(ReadingRegion):
    id: str = Field(min_length=1, max_length=128)


class DraftCalibration(Strict):
    photoId: str = Field(min_length=1, max_length=128)
    texts: list[Annotated[str, Field(max_length=256)]] = Field(max_length=64)


class ReadingRegionDraft(Strict):
    referencePhotoId: str | None = Field(default=None, max_length=128)
    regions: list[DraftRegion] = Field(default_factory=list, max_length=64)
    answerRegionIds: list[Annotated[str, Field(min_length=1, max_length=128)]] | None = Field(default=None, max_length=64)
    checkAnswers: bool = False
    calibration: list[DraftCalibration] = Field(default_factory=list, max_length=256)
    detector: Literal["mobile", "server"] = "mobile"
    recognizer: Literal["mobile", "server"] = "mobile"
    enhanced: bool = True
    automatic: bool = False


class RegionDraftUpdate(Strict):
    revision: str | None = Field(max_length=32)
    draft: ReadingRegionDraft


class RegionDraftResponse(Strict):
    revision: str | None
    draft: ReadingRegionDraft | None
    expiresAt: str | None


@contextmanager
def draft_store(request):
    actor = getattr(request.state, "team_actor", None)
    project = routes._project(request)
    if not actor and getattr(request.app.state, "team_accounts", None) is None:
        actor = SINGLE_USER
    if not actor:
        raise ApiV2Error(403, "session_required", "초안을 사용하려면 사용자 계정으로 로그인하십시오.")
    if project["task"] != "text_reading":
        raise not_found("문자 읽기 프로젝트")
    from .approval_revision import previewing
    path = store.v2_dir(project) / "reading-drafts.sqlite"
    if previewing.get():
        now = _now()
        if not path.exists():
            yield None, actor["id"], now, None
            return
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=30)) as db:
            row = db.execute("select revision,expires,body from drafts where user_id=? and expires>?",
                             (actor["id"], now)).fetchone()
            yield db, actor["id"], now, row
        return
    with closing(sqlite3.connect(path, timeout=30)) as db, db:
        db.execute("begin immediate")
        db.execute("""create table if not exists drafts(
                   user_id text primary key, revision text not null, expires real not null, body text not null)""")
        now = _now()
        db.execute("delete from drafts where expires<=?", (now,))
        row = db.execute("select revision,expires,body from drafts where user_id=?", (actor["id"],)).fetchone()
        yield db, actor["id"], now, row


def view(row):
    if row is None:
        return {"draft": None, "revision": None, "expiresAt": None}
    revision, expires, body = row
    return dict(draft=ReadingRegionDraft.model_validate_json(body), revision=revision,
                expiresAt=datetime.fromtimestamp(expires, timezone.utc).isoformat())


@router.get("", openapi_extra=policy("read"))
def get_region_draft(project_id: str, request: Request) -> RegionDraftResponse:
    with draft_store(request) as (_, _, _, row):
        return view(row)


@router.put("", openapi_extra=policy("write", RegionDraftUpdate))
def put_region_draft(project_id: str, request: Request, body: RegionDraftUpdate) -> RegionDraftResponse:
    with draft_store(request) as (db, identity, now, row):
        if body.revision != (row[0] if row else None):
            raise ApiV2Error(409, "revision_conflict", "초안이 변경되었거나 만료되었습니다. 다시 불러오십시오.")
        payload = body.draft.model_dump_json()
        if len(payload.encode("utf-8")) > 512 * 1024:
            raise ApiV2Error(422, "draft_too_large", "초안이 너무 큽니다.")
        saved = uuid4().hex, now + TTL, payload
        db.execute("insert or replace into drafts values(?,?,?,?)", (identity, *saved))
        return view(saved)


@router.delete("", status_code=204, openapi_extra=policy("write"))
def delete_region_draft(project_id: str, request: Request, revision: str):
    with draft_store(request) as (db, identity, _, row):
        if row is None or revision != row[0]:
            raise ApiV2Error(409, "revision_conflict", "초안이 변경되었거나 만료되었습니다. 다시 불러오십시오.")
        db.execute("delete from drafts where user_id=?", (identity,))
    return Response(status_code=204)
