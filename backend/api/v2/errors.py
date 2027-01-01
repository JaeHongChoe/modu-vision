"""Error shape of /api/v2: every failure is ``{"code": str, "message": str}`` with a meaningful HTTP status."""
from __future__ import annotations

from backend.contracts.josa import josa

import logging
from typing import Any, Optional

from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

PREFIX = "/api/v2/"

# Default code for a status when the old engine raised an HTTPException without a code of its own.
_STATUS_CODES = {400: "invalid_request", 401: "unauthorized", 403: "forbidden", 404: "not_found",
                 409: "conflict", 413: "too_large", 422: "invalid_data", 423: "project_locked",
                 501: "not_available", 502: "engine_error", 503: "unavailable"}


class ApiV2Error(Exception):
    def __init__(self, status: int, code: str, message: str, *, details=None):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message
        self.details = details


class NotKnownYet(ApiV2Error):
    """A page asked for an evaluation that a job is making (``evaluation_jobs.evaluated``). ``work``: that job, or None
    for a reader that shows a state only. No reader may take it for an answer about the model.

    ``failed``: for a reader that shows a state only, the error of the last job when that one failed. The passes of the
    model are held then, also while the next job runs."""

    def __init__(self, work, failed=None):
        from .shared_cards import not_kept

        super().__init__(202, "results_pending", "결과를 확인하고 있습니다.")
        self.work, self.failed = work, failed
        not_kept()   # a job ends without a file that the first page could look at


def record_in_use():
    return ApiV2Error(503, "record_file_in_use",
                      "다른 프로그램이 이 프로젝트의 기록 파일을 사용하고 있어 지금 읽거나 저장할 수 없습니다. "
                      "잠시 후 다시 시도하십시오. 계속되면 관리자가 서버에서 이 파일을 사용하는 프로그램을 확인하십시오.")


def page_not_in_time():
    """No page of all projects came of this request: no place was free for it, or what it rests on changed again and again. That
    says nothing of the records of any project."""
    return ApiV2Error(503, "page_not_in_time",
                      "서버가 제한된 시간 안에 이 화면의 내용을 읽지 못했습니다. 잠시 뒤 다시 시도하십시오.")


def not_found(what: str = "요청한 항목") -> ApiV2Error:
    return ApiV2Error(404, "not_found", f"{josa(what, '을/를')} 이 프로젝트에서 찾을 수 없습니다.")


def not_available(task: str) -> ApiV2Error:
    return ApiV2Error(501, "not_available", f"{task} 프로젝트의 이 기능은 아직 제공되지 않습니다. 지금은 분류 프로젝트만 사진·학습·결과를 지원합니다.")


def _message(detail: Any) -> str:
    if isinstance(detail, str):
        return detail
    if isinstance(detail, dict):
        for key in ("message", "detail", "details", "message_en"):
            if isinstance(detail.get(key), str):
                return detail[key]
    return "요청을 처리하지 못했습니다."


def from_http(exc: HTTPException, code: Optional[str] = None) -> ApiV2Error:
    """Translate an HTTPException raised by an old route/engine function into the v2 shape (status kept)."""
    status = exc.status_code if exc.status_code >= 400 else 500
    return ApiV2Error(status, code or _STATUS_CODES.get(status, "error"), _message(exc.detail))


def _is_v2(request: Request) -> bool:
    return request.url.path.startswith(PREFIX) or request.url.path == PREFIX.rstrip("/")


def storage_full(exc: Exception, project_dir=None) -> bool:
    """An I/O error alone does not prove the data volume is full. Check the free-space reserve too."""
    import errno
    import sqlite3

    if isinstance(exc, OSError):
        return exc.errno in (errno.ENOSPC, getattr(errno, "EDQUOT", errno.ENOSPC))
    code = getattr(exc, "sqlite_errorcode", None)
    if code == sqlite3.SQLITE_FULL:
        return True
    if code is None or code & 0xFF != sqlite3.SQLITE_IOERR:
        return False
    from backend.engine.job_store import user_data_root
    from .lifecycle import capacity

    for path in (project_dir, user_data_root()):
        try:
            _, free, minimum = capacity(path) if path else (0, 1 << 62, 0)
        except OSError:
            continue
        if free < max(minimum, 1 << 20):
            return True
    return False


def install_error_handlers(app) -> None:
    """ApiV2Error anywhere, plus request validation and HTTPException on /api/v2 paths only; other paths keep
    FastAPI's default bodies, so the old routes answer exactly as before."""
    from fastapi.concurrency import run_in_threadpool
    from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler

    def removed(request):
        # Only a project that existed when this request was scoped can
        # disappear during a lock wait. Denied access is not deletion.
        from pathlib import Path
        project = getattr(request.state, "scoped_project", None)
        if project and project.get("project_dir"):
            try:
                Path(project["project_dir"]).stat()
            except FileNotFoundError:
                return True
            except OSError:
                pass
        return False

    @app.exception_handler(ApiV2Error)
    async def _v2_error(request: Request, exc: ApiV2Error):
        if isinstance(exc, NotKnownYet) and exc.work:
            return await run_in_threadpool(exc.work.receipt)
        if exc.code == "record_file_unreadable" and removed(request):
            exc = ApiV2Error(404, "not_found", "프로젝트를 찾을 수 없습니다.")
        body = {"code": exc.code, "message": exc.message}
        if exc.details is not None:
            body["details"] = exc.details
        headers = {"Retry-After": "5"} if exc.code == "record_file_in_use" else None
        return JSONResponse(body, status_code=exc.status, headers=headers)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        if not _is_v2(request):
            return await request_validation_exception_handler(request, exc)
        first = (exc.errors() or [{}])[0]
        where = ".".join(str(part) for part in first.get("loc", ()) if part != "body")
        return JSONResponse({"code": "invalid_request", "message": f"{where}: {first.get('msg', '잘못된 요청')}"},
                            status_code=422)

    import sqlite3

    async def _disk_full(request: Request, exc: Exception):
        """A write that ran out of space part-way answers like the free-space check (507), not as a server fault;
        the catalogue transaction was rolled back, so nothing changed. Every other error is raised on as before.
        SQLite reports a page that found no room as SQLITE_FULL, but a write-ahead log or shared-memory file that
        could not grow as an I/O error: that one counts as the same shortage only while the volume is out of room.
        A file that is damaged or does not open is answered with who has to do what (503)."""
        if _is_v2(request) and removed(request):
            return await _v2_error(request, ApiV2Error(404, "not_found", "프로젝트를 찾을 수 없습니다."))
        if not _is_v2(request) or not storage_full(exc, getattr(request.app.state, "project_dir", None)):
            from . import record_wait
            from .unstarted import damage, file_error
            if _is_v2(request) and record_wait.busy(exc):
                return await _v2_error(request, record_in_use())
            if _is_v2(request) and isinstance(exc, sqlite3.Error) and damage(exc):
                logging.getLogger(__name__).error("A stored file cannot be read (%s)", request.url.path, exc_info=exc)
                return await _v2_error(request, file_error(exc))
            raise exc
        from .lifecycle import DISK_MESSAGE
        return JSONResponse({"code": "disk_nearly_full", "message": DISK_MESSAGE}, status_code=507)

    app.add_exception_handler(OSError, _disk_full)
    for error in (sqlite3.OperationalError, sqlite3.DatabaseError):   # the assistant asks for the first by its name
        app.add_exception_handler(error, _disk_full)

    from starlette.exceptions import HTTPException as StarletteHTTPException

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException):
        if not _is_v2(request):
            return await http_exception_handler(request, exc)
        error = from_http(exc) if isinstance(exc, HTTPException) else ApiV2Error(
            exc.status_code, _STATUS_CODES.get(exc.status_code, "error"), _message(exc.detail))
        return JSONResponse({"code": error.code, "message": error.message}, status_code=error.status)
