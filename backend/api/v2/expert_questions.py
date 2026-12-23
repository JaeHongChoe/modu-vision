"""Questions about a photo to the person in charge, and the way the answer comes back to the person who asked.

``review_queue.flag_expert`` stores a question and ``review_queue.action`` (``resolve``) its answer, as a review result of
the kind ``expert``. This module only reads the two together and remembers which answers the asker has read.
"""
import json
import sqlite3
from typing import Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from backend.assistant.catalogue import policy
from backend.assistant.route_policy import EXCLUSIONS
from . import access, photo_pages, review_claims, routes, store
from .errors import ApiV2Error

router = APIRouter(prefix="/review/questions")
access.ROUTES.update({"expert_questions": "label", "expert_answers": "read", "expert_answer_read": "label"})
EXCLUSIONS["expert_answer_read"] = "받은 답을 읽었다는 표시는 물은 사람이 화면에서 직접 남깁니다."


class ExpertQuestion(BaseModel):
    item: str
    photoId: str
    photoName: str | None = None
    reason: str
    askedBy: str
    askedAt: str
    state: Literal["open", "answered"]
    answer: str = ""
    answeredBy: str | None = None
    answeredAt: str | None = None
    mine: bool = False    # the person who reads this asked it
    read: bool = False    # the asker has marked the answer as read


class ExpertQuestions(BaseModel):
    items: list[ExpertQuestion]
    # Asked for one photo only: its size and whether it holds defect marks, so that a page can show it large enough.
    width: int | None = None
    height: int | None = None
    marked: bool = False


class ExpertAnswer(ExpertQuestion):
    projectId: str
    projectName: str
    photoAvailable: bool


class ExpertAnswers(BaseModel):
    items: list[ExpertAnswer]


class AnswerRead(BaseModel):
    item: str = Field(min_length=1, max_length=256)


def asker(request):
    return getattr(request.state, "team_actor", {}).get("username", "process-token")


def waiting(state, photo_id, name=None):
    return [dict(item=item, photoId=photo_id, photoName=name, reason=question["reason"], askedBy=question["flaggedBy"],
                 askedAt=question["at"], state="open")
            for item, question in review_claims.expert_requests(state, photo_id).items()]


def answers(state):
    """Every answer, oldest first. ``requestedAt`` is the time of the question; ``at`` that of the answer."""
    for item, result in state.get("reviewResults", {}).items():
        if isinstance(result, dict) and result.get("kind") == "expert" and result.get("flaggedBy"):
            yield dict(item=item, photoId=result["photoId"], photoName=result.get("photoName"),
                       reason=result.get("reason", ""), askedBy=result["flaggedBy"],
                       askedAt=result.get("requestedAt") or result["at"], state="answered",
                       answer=(result.get("note") or "").strip(), answeredBy=result.get("who"),
                       answeredAt=result["at"], read=bool(result.get("readAt")))


@router.get("", summary="사진에 관해 담당자에게 물은 내용과 답", openapi_extra=policy("read"))
def expert_questions(project_id: str, request: Request, photoId: str | None = Query(None, max_length=256)) -> ExpertQuestions:
    """For one photo its questions and their answers, newest first. Without a photo every question still open."""
    user = asker(request)
    with photo_pages.connection(routes._project(request)) as db:
        state, _ = photo_pages.metadata(db)
        if photoId is None:
            items = [q for pid in state.get("expertFlags", {}) for q in waiting(state, pid)]
            return ExpertQuestions(items=[dict(q, mine=q["askedBy"] == user)
                                          for q in sorted(items, key=lambda q: q["askedAt"])])
        row = db.execute("select body from photos where id=?", (photoId,)).fetchone()
    if row is None:
        raise ApiV2Error(404, "not_found", "사진을 찾을 수 없습니다.")
    photo = json.loads(row[0])
    items = waiting(state, photoId, photo.get("file")) + [q for q in answers(state) if q["photoId"] == photoId]
    items.sort(key=lambda q: (q["state"] == "open", q["answeredAt"] if q["state"] == "answered" else q["askedAt"]),
               reverse=True)
    return ExpertQuestions(items=[dict(q, mine=q["askedBy"] == user) for q in items], width=photo.get("width"), height=photo.get("height"),
                           marked=bool(photo.get("boxes") or any((photo.get("defectPixels") or {}).values())))


@router.get("/answers", summary="내가 물은 내용에 온 답", openapi_extra=policy("read"))
def expert_answers(project_id: str, request: Request) -> ExpertAnswers:
    """The answers this person has not read yet, of every project they can see (Today asks once, not per project)."""
    from .paging import visible_projects
    user, items = asker(request), []
    for project in visible_projects(request):
        try:
            with photo_pages.connection(project) as db:
                state, _ = photo_pages.metadata(db)
                for question in answers(state):
                    if question["read"] or question["askedBy"] != user:
                        continue
                    there = db.execute("select 1 from photos where id=?", (question["photoId"],)).fetchone()
                    items.append(dict(question, mine=True, projectId=project["id"], projectName=project["name"],
                                      photoAvailable=there is not None))
        except (ApiV2Error, OSError, sqlite3.Error, ValueError, KeyError, TypeError):
            continue   # one project that cannot be read hides no answer of another; its own page says what is wrong
    return ExpertAnswers(items=sorted(items, key=lambda q: q["answeredAt"], reverse=True))


@router.post("/read", summary="받은 답을 읽음으로 표시", openapi_extra=policy("write", AnswerRead))
def expert_answer_read(project_id: str, request: Request, body: AnswerRead) -> dict:
    """The answer leaves the asker's Today. It stays with the photo."""
    from .review_queue import now
    with store.transaction(routes._project(request)) as state:
        result = state.get("reviewResults", {}).get(body.item)
        if not isinstance(result, dict) or result.get("kind") != "expert" or result.get("flaggedBy") != asker(request):
            raise ApiV2Error(404, "not_found", "내가 물은 내용의 답을 찾을 수 없습니다.")
        result.setdefault("readAt", now())
    return {"item": body.item}
