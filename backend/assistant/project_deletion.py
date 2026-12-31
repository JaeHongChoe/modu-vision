"""Approve the reviewed project only. No private record content goes into an approval."""

from contextlib import contextmanager

from fastapi import HTTPException, Request

from backend.api.v2 import access, project_removal, store
from backend.api.v2.errors import ApiV2Error

EXPIRED = "요청을 시작한 기기의 로그인이 끝나 프로젝트를 삭제하지 않았습니다."
REMOVED = "프로젝트를 삭제했습니다."
LEFTOVER = "프로젝트를 목록에서 제거했지만 서버에 파일이 남았습니다. 설치 관리자에게 남은 파일의 정리를 요청하십시오."
UNKNOWN = "삭제 결과를 확인하지 못했습니다. 다시 요청하기 전에 프로젝트 목록과 서버의 파일을 확인하십시오."


def preview(core, user, target):
    scoped = Request({"type": "http", "app": core, "state": {"team_actor": user}})
    project = core.state.context_registry.local_project(target["project_id"], scoped)
    try:
        with store.project_lock(project):
            access.require_action(access.role(store.metadata(project)[0], user), "manage")
        review = project_removal.preview(project)
        with store.project_lock(project):
            access.require_action(access.role(store.metadata(project)[0], user), "manage")
            return review
    except ApiV2Error as exc:
        raise HTTPException(exc.status, exc.message) from None


@contextmanager
def dispatch(name, run, revision):
    if name != "delete_project":
        yield
        return
    review = run.pop("reviewed_removal", None)
    if not revision or review is None or review.project_id != run["project"]:
        raise HTTPException(412, project_removal.CHANGED)
    token = project_removal.reviewed_removal.set(review)
    try:
        yield
    finally:
        project_removal.reviewed_removal.reset(token)


def receipt(project, response):
    if (not isinstance(response, dict) or response.get("deleted") != project
            or response.get("recoverable") is not False or type(response.get("complete")) is not bool):
        raise HTTPException(422, UNKNOWN)
    removed = response.get("removed") or {}
    return dict(project=project, complete=response["complete"],
                secondChecks=removed.get("secondChecks"), undecided=removed.get("undecided"),
                undeliveredCorrections=removed.get("undeliveredCorrections"),
                **({"unverifiedDecisionIds": removed["unverifiedDecisionIds"]} if removed.get("unverifiedDecisionIds") else {}),
                correctionIds=removed.get("correctionIds", []), correctionMessage=removed.get("correctionMessage", ""))
