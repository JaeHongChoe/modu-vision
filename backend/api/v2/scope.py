"""How an /api/v2 path names its project, for the existing ProjectContextMiddleware in backend/main.py.

For /api/v2/projects/{id}/... ProjectContextMiddleware takes the project from the path instead of the
X-Vision-Project / X-Vision-Context headers (a client-sent header is ignored, never trusted), resolves it through the
context registry exactly like an explicit project header, and binds it to this request only (request.state and the
storage contextvars of ProjectStorageScopeMiddleware). A v2 request never falls back to, or changes, the
process-global current project. It also leaves out the X-Vision-Context response header on v2 responses, so the
client keeps no context state, and answers an unknown id in the v2 error shape.

"""
from __future__ import annotations

import re
from typing import Optional

COLLECTION = "/api/v2/projects"
_PROJECT_PATH = re.compile(r"^/api/v2/projects/([^/]+)(?:/.*)?$")
_PROJECT_ID = re.compile(r"^[0-9a-f]{8}$")


def is_collection_path(path: str) -> bool:
    """The project list and every other v2 path that names no project (home, server, capabilities). They must skip
    project resolution: opening or creating a current project for them would be a change made by a read."""
    return path in (COLLECTION, COLLECTION + "/") or (
        path.startswith("/api/v2/") and not path.startswith(COLLECTION + "/"))


def path_project_id(path: str) -> Optional[str]:
    """The project id an /api/v2 project path names ('' for a malformed id), or None for any other path."""
    if is_collection_path(path):
        return None
    match = _PROJECT_PATH.match(path)
    if not match:
        return None
    return match.group(1) if _PROJECT_ID.match(match.group(1)) else ""


PROJECT_FILE = "project_file_unavailable"
FILE_MESSAGE = ("지금은 프로젝트 파일을 읽을 수 없습니다. 삭제된 내용은 없습니다. "
                "잠시 후 다시 시도하십시오. 계속되면 서버 관리자에게 파일과 서버 로그 확인을 요청하십시오.")


def refused_project(registry, identifier, actor, exc):
    """An absent folder (also after deletion) or a reader without access gets the usual identical 404."""
    from . import access, unstarted
    from .errors import ApiV2Error

    if exc.status_code not in (409, 422, 423):
        return 404, not_found_body()
    folders = registry.registered_folders(identifier)
    if not folders:
        return 404, not_found_body()
    # A conflicting registration must not reveal a second workspace to a member of just one.
    if actor:
        try:
            if not all(access.visible(dict(id=identifier, project_dir=str(folder)), actor) for folder in folders):
                return 404, not_found_body()
        except ApiV2Error:
            return 404, not_found_body()
    unstarted.say(folders[0] / "v2", PROJECT_FILE, exc)
    return 503, {"code": PROJECT_FILE, "message": FILE_MESSAGE}


def not_found_body() -> dict:
    return {"code": "not_found", "message": "프로젝트를 찾을 수 없습니다."}
