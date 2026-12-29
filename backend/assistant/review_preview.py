"""The card of a step in the review queue: which photo in which list, who holds it now, and the question that is settled.

A row is read by the rules of the person's own list (``review_queue``), so the card tells them nothing that the list does not.
A photo that waits for its second person is a re-check like any other for whoever is not told so (``blind_role``). Of a second
check the card names the list and the photo, and never the first person, their decision or its time.
"""

import json
from contextlib import closing

from fastapi import HTTPException, Request
from pydantic import ValidationError

UNLISTED = "이 항목은 지금 확인할 일 목록에 없습니다. 이미 처리되었을 수 있습니다. 목록을 다시 확인하십시오."
UNREAD = "검토 항목의 내용을 확인할 수 없어 처리하지 않았습니다. ‘오늘’에서 항목을 확인하십시오."
HELD = "다른 사람이 맡은 항목입니다. 담당자나 관리자는 넘겨받을 수 있습니다."
FREE = "이 항목을 맡은 사람이 없습니다. 맡기 상태를 바꾸지 않았습니다."
OWN = "이미 직접 맡은 항목입니다. 넘겨받지 않고 확인을 이어서 하십시오."
MANAGERS = "다른 사람이 맡은 항목은 프로젝트 담당자나 관리자만 넘겨받거나 해제할 수 있습니다."
TAKE_FIRST = "맡은 질문만 확인 완료로 끝낼 수 있습니다. 먼저 이 질문을 맡으십시오."
NO_QUESTION = "이 항목은 전문가에게 물은 질문이 아니므로 확인 완료로 끝낼 수 없습니다. 확인할 일 목록에서 항목을 확인하십시오."
ANSWERED = "질문에 이미 답이 있어 처리하지 않았습니다. 사진에서 질문과 답을 확인하십시오."
WITHDRAWN = "질문이 취소되었거나 사진이 목록에서 빠져 처리하지 않았습니다. 사진을 다시 확인하십시오."
QUESTION_CHANGED = "승인을 기다리는 동안 질문이 바뀌어 처리하지 않았습니다. 새 질문을 읽은 뒤 다시 요청하십시오."
HOLDER_CHANGED = "승인을 기다리는 동안 맡은 사람이 바뀌어 처리하지 않았습니다. 누가 맡았는지 확인한 뒤 다시 요청하십시오."
CHANGED = "승인을 기다리는 동안 검토 항목이 바뀌어 처리하지 않았습니다. 확인할 일 목록을 다시 확인하십시오."
REASONS = frozenset({UNLISTED, UNREAD, HELD, FREE, OWN, MANAGERS, TAKE_FIRST, NO_QUESTION, ANSWERED, WITHDRAWN,
                     QUESTION_CHANGED, HOLDER_CHANGED, CHANGED})


def _refuse(status, reason):
    raise HTTPException(status, reason)


def _row(project, state, request, db, item, role):
    """The item as the person's own list shows it, or None."""
    from backend.api.v2 import line_inference, review_queue

    def photos():
        with closing(db.execute("select id,body from photos order by rowid")) as cursor:
            for pid, body in cursor:
                yield pid, json.loads(body)

    line, unseen = item.startswith("line/"), review_queue.blind_role(state, role)
    with line_inference.without_photos(), closing(photos()) as rows, closing(review_queue.entries(
            project, state, request, photos=rows, catalog=db, only_line=line,
            lines=review_queue.one_line(item) if line else None,
            held=item if item.startswith("inspection/") else None)) as queue:
        for row in queue:
            if unseen and review_queue.waits_unseen(row):
                row = review_queue.as_recheck(row)
            if row["id"] == item:
                return row
    return None


def review_item(core, user, project_id, body):
    """What the card says about this step, or the reason why there is none. Nothing is written."""
    from backend.api.v2 import access, photo_pages, read_form, review_claims, review_queue, store
    from backend.api.v2.errors import ApiV2Error

    try:
        asked = review_queue.Action.model_validate(body)
    except ValidationError:
        _refuse(422, UNREAD)
    request = Request({"type": "http", "app": core, "state": {"team_actor": user}})
    project = core.state.context_registry.local_project(project_id, request)
    item, action, me = asked.item, asked.action, review_queue.identity(request)
    try:
        with read_form.collecting(), store.project_lock(project), photo_pages.preview_connection(project) as db:
            state, _ = photo_pages.metadata(db)
            role = access.role(state, user)
            row = _row(project, state, request, db, item, role)
            if row is None:
                if action == "resolve" and item.startswith("expert/"):
                    _refuse(409, ANSWERED if item in state.get("reviewResults", {}) else WITHDRAWN)
                # A claim can outlast its item. It may still be given back, as the route allows, but never a second check
                # that this person's list does not name.
                if action != "release" or item.startswith("second/"):
                    _refuse(404, UNLISTED)
            claim = review_claims.active_claim(state, item)
            holder, since = ((row["claimedBy"], row["claimedAt"]) if row else (claim.get("owner"), claim.get("at")))
            manages = role in ("admin", "manager")
            if action == "claim" and holder not in (None, me):
                _refuse(409, HELD)
            if action in ("release", "takeover"):
                if holder is None:
                    _refuse(409, FREE)
                if action == "takeover" and holder == me:
                    _refuse(409, OWN)
                if holder != me and not manages:
                    _refuse(403, MANAGERS)
            if action == "resolve":
                if row["kind"] != "expert":
                    _refuse(409, NO_QUESTION)
                if holder != me:
                    _refuse(409, TAKE_FIRST)
            try:
                review_claims.require_expected(dict(owner=holder, at=since) if holder else {}, me, asked.expectedClaim)
            except ApiV2Error:
                _refuse(409, HOLDER_CHANGED)
    except ApiV2Error as exc:
        raise HTTPException(exc.status, exc.message) from None
    except (KeyError, TypeError, ValueError):
        _refuse(422, UNREAD)
    view = dict(kind=row["kind"] if row else item.partition("/")[0], listed=row is not None,
                holder=dict(who=holder, at=since, mine=holder == me) if holder else None)
    if row:
        view["photoName"] = row.get("photoName")
        if row.get("run"):
            # The photo of another inspection can have the same name.
            view["inspection"] = row.get("runDisplayName")
        if row.get("partId"):
            view["partId"] = row["partId"]
    if action == "resolve":
        view["photoId"] = row["photoId"]
        view["question"] = dict(text=row["reason"], askedBy=row["flaggedBy"], askedAt=row["at"])
    return {"reviewItem": view}


def late(reason):
    """The words for a refusal that comes after the card was shown: what was refused is that the item moved on."""
    return HOLDER_CHANGED if reason in (HELD, FREE, OWN, TAKE_FIRST) else CHANGED if reason == UNLISTED else reason


def why(before, after):
    """The reason for an approval that is no longer about what its card said. None: the item itself is as it was."""
    before, after = before["reviewItem"], after["reviewItem"]
    if before == after:
        return None
    if before.get("question") != after.get("question"):
        return QUESTION_CHANGED
    return HOLDER_CHANGED if before["holder"] != after["holder"] else CHANGED
