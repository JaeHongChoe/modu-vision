"""Single-team HTTPS application. Only v2 is forwarded to the project backend."""
import argparse
import asyncio
import time
import getpass
import ipaddress
import logging
import os
import secrets
import sqlite3
import re
import sys
import threading
import warnings
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import MutableHeaders
from starlette.staticfiles import StaticFiles

from backend import credential_admission, line_timing, release_gate
from backend.credential_admission import FailureWindow
from backend.engine.shared_accounts import (DEVICE_COOKIE_SECONDS, AccountError, AccountStore, SessionUnavailable,
                                            device_cookie)
from backend.password_policy import require_strong

COOKIE = '__Host-mv-session'
CSRF = '__Host-mv-csrf'
# Reachable while a temporary password is still in place: the person can only replace it or leave.
TEMPORARY_PASSWORD_PATHS = {'/api/session/me', '/api/session/password', '/api/session/logout'}
# Every request that makes the server check a password draws on the per-minute admission window.
PASSWORD_PATHS = {'/api/session/login', '/api/session/renew', '/api/session/password', '/api/session/sso/link'}


class SessionPolicy:
    """Sessions extend with activity by the idle limit, never past the absolute limit from login."""

    def __init__(self, idle_hours=8.0, absolute_hours=12.0):
        if not (0.25 <= idle_hours <= absolute_hours <= 168):
            raise ValueError('Session limits need 0.25 <= idle hours <= absolute hours <= 168')
        self.idle_seconds = idle_hours * 3600
        self.absolute_seconds = absolute_hours * 3600

    @classmethod
    def from_environment(cls, environ=os.environ):
        try:
            return cls(float(environ.get('MODU_SESSION_IDLE_HOURS', 8)),
                       float(environ.get('MODU_SESSION_MAX_HOURS', 12)))
        except ValueError as error:
            raise SystemExit('MODU_SESSION_IDLE_HOURS / MODU_SESSION_MAX_HOURS: ' + str(error)) from error


class Password(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str = Field(max_length=1024)


ProjectRole = Literal["manager", "labeller", "inspector", "viewer"]
ProjectPosition = Annotated[int, Field(strict=True, ge=0)]


class TeamNewUser(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=3, max_length=80)
    password: str = Field(max_length=1024)
    administrator: bool = False
    display_name: str | None = None
    # Older clients may omit the preview. The browser binds every project, including implicit roles.
    projectReview: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    # Project id -> role, stored together with the account: every role or no account.
    projectRoles: dict[str, ProjectRole] = Field(default_factory=dict, max_length=500)
    # For requests that would exceed 8 KiB, group zero-based positions in the reviewed list by role.
    projectRoleIndices: dict[ProjectRole, list[ProjectPosition]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def check_positions(self):
        if "projectRoleIndices" not in self.model_fields_set:
            return self
        groups = self.projectRoleIndices.values()
        positions = [i for group in groups for i in group]
        if (not self.projectReview or "projectRoles" in self.model_fields_set or not all(groups)
                or not 1 <= len(positions) <= 500 or len(set(positions)) != len(positions)):
            raise ValueError("프로젝트 목록과 개별 역할을 다시 확인하십시오.")
        return self


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str = Field(max_length=1024)
    new_password: str = Field(max_length=1024)


class Reauthentication(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str = Field(max_length=1024)


class UserPatch(BaseModel):
    expected_display_name: str | None = None
    model_config = ConfigDict(extra="forbid")
    disabled: bool | None = None
    display_name: str | None = None


ACCOUNT_SPACE = "서버 저장 공간이 부족해 계정 요청을 처리하지 못했습니다."


def account_error(status, code, message, **details):
    return JSONResponse(dict(code=code, message=message, details=details), status)


async def beside(step, *args):
    """Run a step of the measuring at the start or the stop of the server. Whatever becomes of it, the server starts
    and serves, and its stop goes on to what follows."""
    try:
        await asyncio.to_thread(step, *args)
    except Exception:
        logging.exception("Line response notes: %s failed", getattr(step, "__name__", "a step"))


LINE_INFER = re.compile(r"/api/v2/projects/([0-9a-f]{8})/models/[^/]+/infer")


def own_address(text):
    """One address the administrator gave, written the way a browser sends it in ``Origin``: https, a name in lower
    case or an IP address, the port unless it is 443, nothing after it. Raises ValueError for anything else."""
    parts = urlsplit(text)
    if parts.scheme != 'https' or not parts.hostname or parts.username is not None or text[8:] != parts.netloc:
        raise ValueError(f'Specify the exact public HTTPS origin: {text}')
    host = parts.hostname
    if ':' in host or re.fullmatch(r'[0-9.]+', host):
        address = ipaddress.ip_address(host)
        host = f'[{address.compressed}]' if address.version == 6 else address.compressed
    elif not re.fullmatch(r'[a-z0-9_-]+(\.[a-z0-9_-]+)*', host):
        raise ValueError(f'Specify the exact public HTTPS origin: {text}')
    return 'https://' + host + ('' if parts.port in (None, 443) else f':{parts.port}')


def link_first(origins, link=None):
    """The addresses, each once, with the one for links in front (``make_app`` puts the first one in every link)."""
    origins = tuple(dict.fromkeys(origins))
    if link and link not in origins:
        raise ValueError('--link-origin must be one of the --origin addresses')
    return tuple(dict.fromkeys((link, *origins))) if link else origins


def address_refusal(request, origins):
    """Why this request does not count as sent by the server's own page, or None.

    ``origins`` are the addresses the administrator gave (``--origin``), compared as whole strings with the
    ``Origin`` header the browser sets. Nothing is taken from the request to widen them. For every address after the
    first the request must also have been sent to that same address (``Host``), so a page at one of the server's
    addresses cannot act on another. The first keeps its rule: a proxy may hide the host from this server.
    """
    origin = request.headers.get('origin')
    if origin not in origins:
        return 'address_not_allowed'
    if request.scope['scheme'] != 'https':
        return 'address_unconfirmed'
    if origin != origins[0] and 'https://' + request.headers.get('host', '').lower() != origin:
        return 'address_unconfirmed'
    return None


def address_answer(code, origins):
    """The certificate already names these addresses to everyone who can reach the port."""
    if code == 'address_not_allowed':
        return account_error(403, code, '이 주소로는 로그인할 수 없습니다. 관리자가 설정한 주소로 접속하십시오: '
                             + ', '.join(origins), addresses=list(origins))
    return account_error(403, code, '서버가 접속 주소를 확인하지 못했습니다. '
                         '서버 관리자에게 HTTPS와 프록시 설정 확인을 요청하십시오.')


class TeamAccess:
    def __init__(self, app, core, accounts, origins, policy):
        self.app, self.core, self.accounts, self.policy = app, core, accounts, policy
        # Direct callers also pass a single origin. Membership must compare whole addresses.
        self.origins = (origins,) if isinstance(origins, str) else tuple(origins)
        # When the listener-wide total is used up, each address still gets its first few attempts in the minute,
        # so a handful of addresses cannot shut everyone else out (a person who knows the password gets in). The
        # reserve has its own ceiling: at most 480 password checks a minute in all (security review RV-2).
        self.logins = FailureWindow(per_peer=30, total=240, reserve=3)
        # Every company sign-in attempt holds a pending row for ten minutes; one address cannot fill the table.
        self.sso_starts = FailureWindow(per_peer=30, total=240, reserve=3)
        self.line_checks = FailureWindow(per_peer=120, total=960, reserve=10)

    async def __call__(self, scope, receive, send):
        line = (scope['type'] == 'http' and scope['method'] == 'POST' and release_gate.line()
                and LINE_INFER.fullmatch(scope['path']))
        try:
            return await self._answer(scope, receive, send)
        finally:
            if line:  # also when the request was broken off: what has no note is marked
                line_timing.ended(scope.get('state') or {}, self.core.state.project_dir, line.group(1))

    async def _answer(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        request = Request(scope)
        path = scope['path']
        v2 = path == '/api/v2' or path.startswith('/api/v2/')
        private = path.startswith('/api/')
        target = self.app
        peer = client_address(request) if path in PASSWORD_PATHS or path == "/api/session/sso/start" else (
            request.client.host if request.client else "")
        login_ticket = None
        spool = None

        async def headers(message):
            if message['type'] == 'http.response.start':
                if login_ticket and message['status'] == 200:
                    self.logins.success(peer, login_ticket)
                h = MutableHeaders(scope=message)
                h['Cache-Control'] = ('public, max-age=31536000, immutable'
                                      if path.startswith('/assets/') and message['status'] == 200 else 'no-store')
                h['X-Content-Type-Options'] = 'nosniff'
                h['Content-Security-Policy'] = (
                    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                    "img-src 'self' data: blob:; form-action 'self'; frame-ancestors 'none'; "
                    "object-src 'none'; base-uri 'self'"
                )
                h['Referrer-Policy'] = 'same-origin'
                if path.startswith('/api/session/'):
                    from backend import site_time
                    h[site_time.HEADER] = site_time.zone_name()
            await send(message)

        # Before a sign-in, a key or a body is looked at, and before anything is counted or timed.
        from backend.api.v2 import line_keys
        if line_keys.refused(request.method, path):
            return await JSONResponse({"code": release_gate.LINE_CODE, "message": release_gate.LINE_MESSAGE,
                                       "detail": release_gate.LINE_MESSAGE}, 403)(scope, receive, headers)

        async def reject(status, ended=None, code=None):
            if path.startswith("/api/v2/server/inspection-folders") and request.method in {"POST", "PATCH", "DELETE"}:
                from backend.api.v2.inspection_folders import refusal
                denied = Request({**scope, "app": self.core})
                denied.state.folder_anonymous = not hasattr(request.state, "folder_actor")
                denied.state.folder_actor = getattr(request.state, "folder_actor", "anonymous")
                await run_in_threadpool(refusal, denied, code or ended or f"http_{status}")
            if ended is not None:
                # The browser tells the person why they were signed out (idle, absolute, ended, missing).
                response = account_error(status, "session_expired", "로그인이 끝났습니다. 다시 로그인하십시오.",
                                         reason=ended)
                response.headers["X-Session-End"] = ended
            elif code in ("address_not_allowed", "address_unconfirmed"):
                response = address_answer(code, self.origins)
            elif code == "password_change_required":
                response = account_error(status, code, "임시 비밀번호를 새 비밀번호로 바꾼 뒤 사용할 수 있습니다.")
            elif path.startswith("/api/session/"):
                code = {400: "incomplete_body", 401: "unauthorized", 403: "forbidden",
                        408: "body_timeout", 411: "length_required",
                        413: "too_large", 429: "rate_limited", 507: "disk_nearly_full"}[status]
                response = account_error(status, code, ACCOUNT_SPACE if status == 507 else "계정 요청을 처리하지 못했습니다.")
            else:
                message = {400: "요청 본문이 선언한 크기와 다릅니다.",
                           401: "라인 키를 확인하십시오.", 403: "이 요청을 보낼 권한이 없습니다.",
                           408: "요청 본문이 시간 안에 도착하지 않았습니다.",
                           411: "요청 크기를 확인할 수 없습니다.", 413: "요청 크기가 한도를 초과했습니다.",
                           429: "요청이 너무 많습니다. 잠시 뒤 다시 시도하십시오.",
                           507: "데이터 디스크의 여유 공간이 부족합니다."}.get(status, "요청이 거부되었습니다.")
                body = {"detail": message, "message": message}
                if status == 507:  # the same answer as the core's free-space check
                    body["code"] = "disk_nearly_full"
                response = JSONResponse(body, status)
            await response(scope, receive, headers)

        async def account_storage_failure(error):
            from backend.api.v2.errors import storage_full
            if not path.startswith("/api/session/") or not storage_full(error, self.accounts.path.parent):
                raise error
            return await reject(507)

        from backend.team_sso import PUBLIC_PATHS as sso_public
        public = (path == '/api/session/login' and request.method == 'POST') or (
            request.method == 'GET' and path in sso_public)
        if private and not public:
            assistant = path.startswith('/api/v2/assistant/')
            script = v2 and not assistant and secrets.compare_digest(request.headers.get('x-vision-token', '').encode(),
                                                    self.core.state.api_token.encode())
            # The line key authorizes only the line request, its commissioning window and the answer that did not arrive.
            line = re.fullmatch(r"/api/v2/projects/([0-9a-f]{8})/(?:models/[^/]+/infer|line-commissioning"
                                r"|line-answers/not-delivered)", path)
            # Devices and scripts need not send Origin. If a browser sends one, a key cannot add an address.
            if (script or line) and request.method not in {'GET', 'HEAD'} and 'origin' in request.headers:
                if wrong := address_refusal(request, self.origins):
                    return await reject(403, code=wrong)
            if line and request.method == "POST":
                request.state.line_received_monotonic = time.monotonic()  # what is left of the part's time counts from here
                request.state.line_received_at = time.time()
                request.state.line_connection = receive  # whether the device is still there when its answer is sent
                if path.endswith("/infer"):
                    try:
                        send = line_timing.observe(request, send, self.core.state.project_dir, line.group(1))
                    except Exception:  # measuring never stands between the line and its answer
                        pass
                from backend.api.v2.line_keys import authorize
                auth = request.headers.get("authorization", "")
                if not auth.startswith("Bearer "):
                    return await reject(401)
                ticket = self.line_checks.reserve(peer, time.monotonic())
                if ticket is None:
                    return await reject(429)
                try:
                    status, kid = await run_in_threadpool(authorize, self.core.state.project_dir,
                                                          line.group(1), auth[7:])
                except sqlite3.OperationalError as exc:
                    # The key store stayed locked past its wait (a burst on a busy server): the key was not checked
                    # and nothing was recorded, so the line system gets the same "try again" as any other refusal.
                    if (getattr(exc, 'sqlite_errorcode', None) or 0) & 0xFF != sqlite3.SQLITE_BUSY:
                        raise
                    self.line_checks.success(peer, ticket)
                    return await reject(429)
                if path.endswith("/infer"):
                    try:
                        line_timing.admit(request, status, kid)
                    except Exception:
                        pass
                if status != 401:
                    self.line_checks.success(peer, ticket)
                if status != 200:
                    return await reject(status)
                request.state.line_key_id = kid
            elif not script:
                token = request.cookies.get(COOKIE, '')
                if not token:
                    if request.method == 'GET' and path == '/api/session/me' and request.query_params.get('optional') == '1':
                        return await JSONResponse(None)(scope, receive, headers)
                    return await reject(401, 'missing')
                try:
                    actor = await run_in_threadpool(self.accounts.cookie_session, token)
                    request.state.folder_actor = actor["username"]
                except (OSError, sqlite3.OperationalError) as error:
                    return await account_storage_failure(error)
                except SessionUnavailable as unavailable:
                    return await reject(401, unavailable.reason)
                except ValueError:
                    return await reject(401, 'ended')
                if request.method not in {'GET', 'HEAD'}:
                    if wrong := address_refusal(request, self.origins):
                        return await reject(403, code=wrong)
                    # Ending this one sign-in needs no token: a person must always be able to leave, and the check
                    # above has shown that the request comes from the server's own page.
                    if path != '/api/session/logout' or scope['query_string']:
                        try:
                            await run_in_threadpool(self.accounts.cookie_session, token,
                                                    request.headers.get('x-csrf-token', ''))
                        except (OSError, sqlite3.OperationalError) as error:
                            return await account_storage_failure(error)
                        except ValueError:
                            # Not a matter of rights: the browser lost the token, or it belongs to another sign-in.
                            return await reject(403, 'missing')
                elif path == '/api/session/me' and request.query_params.get('optional') == '1':
                    # A page that opens without the token could only look. It asks for a sign-in instead.
                    try:
                        await run_in_threadpool(self.accounts.cookie_session, token, request.cookies.get(CSRF, ''))
                    except (OSError, sqlite3.OperationalError) as error:
                        return await account_storage_failure(error)
                    except ValueError:
                        return await JSONResponse(None)(scope, receive, headers)
                if actor.get('password_change_required') and path not in TEMPORARY_PASSWORD_PATHS:
                    return await reject(403, code='password_change_required')
                # Changes count as activity; reads do not, so screens that poll cannot keep an idle session alive.
                if request.method not in {'GET', 'HEAD'} and path != '/api/session/logout':
                    try:
                        await run_in_threadpool(self.accounts.touch, token, self.policy.idle_seconds)
                    except (OSError, sqlite3.OperationalError) as error:
                        return await account_storage_failure(error)
                request.state.account_session_token = token
                if v2:
                    request.state.team_actor = actor
                    request.state.team_accounts = self.accounts
                else:
                    request.state.account_user = actor
            if v2 and not assistant:
                target = self.core
                scope = {**scope, 'headers': [(k, v) for k, v in scope['headers'] if k.lower() != b'x-vision-token']
                         + [(b'x-vision-token', self.core.state.api_token.encode())]}
        if private and request.method in {'POST', 'PUT', 'PATCH'}:
            length = request.headers.get('content-length', '')
            if not length.isascii() or not length.isdecimal() or len(length) > 19:
                return await reject(411)
            limit = 256 * 1024**2 if v2 else 8192

            async def refuse(status, reason):
                # A line request that can be found again leaves a record also when its body is not taken.
                from backend.api.v2 import line_photo
                if not line_photo.leaves_record(request):
                    return await reject(status)
                request.state.line_refused = reason
                await target(*line_photo.without_photo(scope), headers)

            if int(length) > limit:
                return await refuse(413, "too_large")
            # A client that announces more than it sends would otherwise hold a worker until
            # the peer closes. Read the declared body now, with one deadline, and hand the
            # handler the bytes already received. The deadline grows by a second per MiB, so a
            # large import batch still arrives over a slow line, and a body over 1 MiB waits in
            # a temporary file rather than in memory.
            import errno
            import tempfile
            declared = int(length)
            spool = tempfile.SpooledTemporaryFile(max_size=1024**2)
            received = 0
            deadline = time.monotonic() + 30 + declared / 1024**2
            while received < declared:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    spool.close()
                    return await refuse(408, "photo_incomplete")
                try:
                    message = await asyncio.wait_for(receive(), remaining)
                except TimeoutError:
                    spool.close()
                    return await refuse(408, "photo_incomplete")
                if message['type'] == 'http.disconnect':
                    spool.close()
                    return await refuse(400, "photo_incomplete")
                chunk = message.get('body') or b''
                received += len(chunk)
                if received > declared:
                    spool.close()
                    return await reject(413)
                try:
                    spool.write(chunk)
                except OSError as exc:  # the temporary folder ran out of space
                    spool.close()
                    if exc.errno not in (errno.ENOSPC, getattr(errno, 'EDQUOT', errno.ENOSPC)):
                        raise
                    return await reject(507)
                if not message.get('more_body', False):
                    break
            if received != declared:
                spool.close()
                return await refuse(400, "photo_incomplete")
            spool.seek(0)

            async def bounded():
                chunk = spool.read(1024**2) if not spool.closed else b''
                more = bool(chunk) and spool.tell() < declared
                return {'type': 'http.request', 'body': chunk, 'more_body': more}

            receive = bounded
        if path in PASSWORD_PATHS and request.method == "POST":
            login_ticket = self.logins.reserve(peer, time.monotonic())
            if login_ticket is None:
                return await reject(429)
        if path == "/api/session/sso/start" and request.method == "GET":
            if self.sso_starts.reserve(peer, time.monotonic()) is None:
                from backend.team_sso import busy
                return await busy(request.query_params.get("next", "/"))(scope, receive, headers)
        from backend.member_allowances import member_context
        try:
            with member_context(getattr(request.state, "team_actor", None), self.accounts):
                await target(scope, receive, headers)
        finally:
            if spool is not None:
                spool.close()


def client_address(request):
    """The address sign-in attempts are counted against (the forwarded client address with --behind-proxy, IPv6 by
    its /64). Behind a proxy that sends no client address, every request shares one address and a warning is kept."""
    state = request.app.state if "app" in request.scope else None
    return credential_admission.client_address(request, getattr(state, "behind_proxy", False),
                                               getattr(state, "team_data", None))


def device_marker(request, username):
    return request.cookies.get(device_cookie(username))


def set_device_marker(response, accounts, user):
    """The browser that just proved the password keeps a marker for this account (see shared_accounts)."""
    response.set_cookie(device_cookie(user['username']), accounts.issue_device_marker(user['id']), httponly=True,
                        secure=True, samesite='strict', max_age=DEVICE_COOKIE_SECONDS, path='/')
    return response


def set_session_cookies(response, session, policy):
    lifetime = max(0, int(session['absolute_expires_at'] - time.time()))
    # Both cookies live to the absolute limit; the server enforces the shorter idle limit. Without a lifetime of its
    # own the second would end with the browser and leave a sign-in that can read and change nothing.
    response.set_cookie(COOKIE, session['token'], httponly=True, secure=True, samesite='strict',
                        max_age=lifetime, path='/')
    response.set_cookie(CSRF, session['csrf_token'], secure=True, samesite='strict', max_age=lifetime, path='/')
    return response


def session_body(session, policy):
    return {'user': session['user'], 'csrf_token': session['csrf_token'], 'expires_at': session['expires_at'],
            'session': {'now': time.time(), 'expires_at': session['expires_at'],
                        'absolute_expires_at': session['absolute_expires_at'],
                        'idle_seconds': policy.idle_seconds, 'absolute_seconds': policy.absolute_seconds}}


def make_app(data, dist, origin, device='cpu', policy=None, behind_proxy=False):
    from backend.team_restore import INCOMPLETE
    if (Path(data) / INCOMPLETE).exists():
        # A restore was cut before its last check: serving this folder would show part of the data as if whole.
        raise RuntimeError('복원이 끝나지 않은 데이터 폴더입니다. 같은 백업으로 복원을 다시 실행하십시오.')
    # The addresses people open the server at. The first one stands in alert mail and company sign-in.
    origins = (origin,) if isinstance(origin, str) else tuple(origin)
    origin = origins[0]
    # Importing backend.api initializes the training and thumbnail stores.
    # The CLI must configure the team's data paths before loading those routers.
    from backend.api.routes_accounts import Credentials
    from backend.main import VERSION, create_app
    core = create_app(str(data / 'projects'))
    core.state.device_preference = device
    accounts = AccountStore(data / 'accounts' / 'accounts.sqlite')
    policy = policy or SessionPolicy.from_environment()

    core.state.team_accounts = accounts
    core.state.team_access_lock = threading.Lock()
    core.state.public_origin = origin  # links in alert e-mail

    @asynccontextmanager
    async def lifespan(app):
        async with core.router.lifespan_context(core):
            answers_a_line = release_gate.line()
            if answers_a_line:
                await beside(line_timing.start, core.state.project_dir)
            try:
                yield
            finally:
                if answers_a_line:
                    await beside(line_timing.stop, core.state.project_dir)
                await app.state.assistant.close()
                from backend.api.routes_training import training_job_manager
                training_job_manager.abort_all()
                deadline = time.monotonic() + 60
                while training_job_manager.get_active_job() and time.monotonic() < deadline:
                    await asyncio.sleep(0.25)

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.core = core
    app.state.accounts = accounts
    app.state.session_policy = policy
    app.state.context_registry = core.state.context_registry
    app.state.browser_origins = set(origins)
    app.state.behind_proxy = behind_proxy
    app.state.team_data = Path(data)
    core.state.team_behind_proxy = behind_proxy
    app.add_middleware(TeamAccess, core=core, accounts=accounts, origins=origins, policy=policy)
    from backend.api.read_requests import ReadRequestMiddleware
    app.add_middleware(ReadRequestMiddleware)  # the team's own routes and access checks load projects too

    from backend.api.v2.errors import ApiV2Error, storage_full
    app.add_exception_handler(ApiV2Error, core.exception_handlers[ApiV2Error])
    from backend.assistant.api import install as install_assistant
    install_assistant(app, core, data, origin)

    @app.exception_handler(RequestValidationError)
    async def invalid(request, error):
        first = error.errors()[0]
        field = ".".join(str(part) for part in first["loc"][1:])
        return account_error(422, "invalid_account", "계정 입력을 확인하십시오.", field=field,
                             reason=first["type"])

    @app.exception_handler(OSError)
    @app.exception_handler(sqlite3.OperationalError)
    async def account_storage(request, error):
        path = request.url.path
        if not path.startswith("/api/session/"):
            # The assistant uses the core's v2 storage handling on this same application.
            kind = OSError if isinstance(error, OSError) else sqlite3.OperationalError
            return await core.exception_handlers[kind](request, error)
        if not storage_full(error, accounts.path.parent):
            raise error
        if request.method == "GET" and path in {"/api/session/sso/start", "/api/session/sso/callback"}:
            from backend.team_sso import refused
            # A callback that cannot read its pending row has no trusted return path.
            target = request.query_params.get("next", "/") if path.endswith("/start") else "/"
            return refused("disk_nearly_full", target)
        return account_error(507, "disk_nearly_full", ACCOUNT_SPACE)

    @app.exception_handler(AccountError)
    async def refused_account(request, error):
        status = {"display_name_changed": 409, "unknown_user": 404, "last_administrator": 409, "last_project_owner": 409,
                  "forbidden": 403, "unauthorized": 401, "rate_limited": 429}.get(error.code, 422)
        return account_error(status, error.code, str(error), **error.details)

    @app.exception_handler(SessionUnavailable)
    async def session_ended(request, error):
        response = account_error(401, "session_expired", "로그인이 끝났습니다. 다시 로그인하십시오.",
                                 reason=error.reason)
        response.headers["X-Session-End"] = error.reason
        return response

    def require_admin(request):
        actor = request.state.account_user
        if not actor["administrator"]:
            raise AccountError("forbidden", "서버 관리자 권한이 필요합니다.", requiredRole="administrator")
        return actor

    revision = os.getenv("MV_RUNNING_REVISION") or None
    opening_lock = threading.Lock()

    @app.get("/health")
    def health():
        from backend.api.v2 import pass_stops, unstarted

        # Liveness never depends on the result of a project start. Keep names
        # private and never open a ledger (it may still be counting).
        with opening_lock:
            pending = getattr(core.state, "opening_projects", set())
            opened = getattr(core.state, "opened_projects", 0)
            failed = 0
            for directory in pending.copy():
                try:
                    directory.stat()
                except FileNotFoundError:
                    pending.discard(directory)
                    continue
                except OSError:
                    failed += 1
                    continue
                starting = pass_stops.starting(dict(project_dir=str(directory)))
                if unstarted.held(directory):
                    failed += 1
                elif not starting:
                    pending.discard(directory)
                    opened += 1
            core.state.opened_projects = opened
            return dict(status="ok", version=VERSION, revision=revision, projectsTotal=opened + len(pending),
                        projectsOpening=len(pending) - failed, projectsFailed=failed)

    @app.post('/api/session/login')
    def login(body: Credentials, request: Request):
        if wrong := address_refusal(request, origins):
            return address_answer(wrong, origins)
        try:
            session = accounts.login(body.username, body.password, transport='cookie',
                                     ttl_seconds=policy.idle_seconds, absolute_seconds=policy.absolute_seconds,
                                     enforce_password_policy=True, peer=client_address(request),
                                     device=device_marker(request, body.username))
        except sqlite3.OperationalError as exc:
            if getattr(exc, 'sqlite_errorcode', None) != sqlite3.SQLITE_FULL:
                raise
            return account_error(507, 'disk_nearly_full',
                                 '서버 저장 공간이 가득 차 로그인할 수 없습니다. 관리자에게 공간 확보를 요청하십시오.')
        except ValueError:
            return account_error(401, 'invalid_credentials', '로그인 정보를 확인하십시오.')
        return set_device_marker(signed_in_response(session), accounts, session['user'])

    from backend.team_sso import install as install_sso
    sso = install_sso(app, accounts, policy, origins, set_session_cookies)

    def with_sign_in(*people):
        identifiers = [p['id'] for p in people]
        details = {}
        if sso:
            details = sso.details(identifiers)
        elif identifiers:
            # Do not advertise or expose former identities when sign-in is turned off.
            # Administrators still need to know who has no usable password.
            with accounts._db() as db:
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sso_accounts'").fetchone():
                    rows = db.execute("SELECT user_id FROM sso_accounts WHERE password_login=0")
                    details = {uid: {"password_login": False} for (uid,) in rows}
        return [{**p, **details.get(p['id'], {})} for p in people]

    core.state.team_account_sign_in = with_sign_in

    def signed_in_response(session):
        # The first menu render uses this response, before /me is read again.
        body = session_body(session, policy)
        if sso:
            body["user"] = with_sign_in(body["user"])[0]
        return set_session_cookies(JSONResponse(body), session, policy)

    def session_info(request):
        state = accounts.session_state(request.state.account_session_token)
        return {**state, 'now': time.time(), 'idle_seconds': policy.idle_seconds,
                'absolute_seconds': policy.absolute_seconds}

    @app.get('/api/session/me')
    def me(request: Request):
        return {**with_sign_in(request.state.account_user)[0], 'session': session_info(request)}

    @app.post('/api/session/activity')
    def activity(request: Request):
        """The person is using the screen (or chose to stay signed in): extend by the idle limit."""
        accounts.touch(request.state.account_session_token, policy.idle_seconds, min_interval=0)
        return {'session': session_info(request)}

    @app.post('/api/session/renew')
    def renew(body: Reauthentication, request: Request):
        """Re-enter the password near the absolute limit to keep working on the same screen."""
        actor = request.state.account_user
        session = accounts.renew_session(actor['id'], body.password, request.state.account_session_token,
                                         policy.idle_seconds, policy.absolute_seconds, peer=client_address(request),
                                         device=device_marker(request, actor['username']))
        return set_device_marker(signed_in_response(session), accounts, session['user'])

    @app.post('/api/session/password')
    def change_password(body: PasswordChange, request: Request):
        actor = request.state.account_user
        # An account made by company sign-in has a random password nobody knows: say so instead of
        # answering "current password is wrong" to a question the person cannot answer.
        if with_sign_in(actor)[0].get("password_login") is False:
            return account_error(409, 'password_not_set',
                                 '이 계정에는 비밀번호가 없습니다. 비밀번호 로그인이 필요하면 관리자에게 임시 비밀번호를 요청하십시오.')
        require_strong(body.new_password, actor['username'], field='new_password')
        accounts.change_own_password(actor['id'], body.current_password, body.new_password,
                                     request.state.account_session_token, peer=client_address(request),
                                     device=device_marker(request, actor['username']))
        # The new password ends the markers of the old one; this browser has just proved the new one.
        return set_device_marker(JSONResponse({'updated': True, 'user': {**actor, 'password_change_required': False}}),
                                 accounts, actor)

    @app.post('/api/session/logout')
    def end_session(request: Request, everywhere: bool = False):
        if everywhere:
            actor = request.state.account_user['id']
            accounts.revoke_sessions(actor, actor, session_token=request.state.account_session_token)
        else:
            accounts.logout(request.state.account_session_token)
        response = JSONResponse({"logged_out": True})
        response.delete_cookie(COOKIE, secure=True, httponly=True, samesite='strict', path='/')
        response.delete_cookie(CSRF, secure=True, samesite='strict', path='/')
        return response

    @app.get('/api/session/users')
    def users(request: Request, limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)):
        require_admin(request)
        # Only administrators need the registration policy. Connection details stay server-side.
        settings = {"name": sso.config["name"], "newAccounts": sso.config["new_accounts"]} if sso else None
        return {"users": with_sign_in(*accounts.users(limit=limit, offset=offset)), "sso": settings}

    @app.get("/api/session/people")
    def people(request: Request):
        return {"people": accounts.display_names()}

    @app.post("/api/session/users")
    def create_user(body: TeamNewUser, request: Request):
        actor = require_admin(request)
        require_strong(body.password, body.username)
        create = dict(actor=actor["id"], display_name=body.display_name,
                      session_token=request.state.account_session_token)
        from backend.api.v2.access import check_new_user_projects, reserve_roles
        if not body.projectRoles and not body.projectRoleIndices:
            with core.state.team_access_lock:
                check_new_user_projects(core, actor, body.projectReview)
                return accounts.create_user(body.username, body.password, body.administrator, **create)
        # Roles first, under an id reserved for the account; the account last. A refused account takes its
        # roles back, so no account exists with only part of the roles chosen for it.
        accounts.check_new_account(body.username, body.display_name)
        reviewed = check_new_user_projects(core, actor, body.projectReview)
        roles = body.projectRoles
        if body.projectRoleIndices:
            roles = {}
            for role, indices in body.projectRoleIndices.items():
                for i in indices:
                    if not reviewed or i >= len(reviewed) or reviewed[i] in roles:
                        return account_error(422, "invalid_account", "프로젝트 목록과 개별 역할을 다시 확인하십시오.",
                                             field="projectRoleIndices")
                    roles[reviewed[i]] = role
        identifier, release = reserve_roles(core, actor, roles, body.username)
        try:
            with core.state.team_access_lock:
                check_new_user_projects(core, actor, body.projectReview)
                return accounts.create_user(body.username, body.password, body.administrator,
                                            identifier=identifier, **create)
        except BaseException:
            release()
            raise

    @app.patch("/api/session/users/{identifier}")
    def update_user(identifier: str, body: UserPatch, request: Request):
        actor = require_admin(request)
        if body.display_name is None and body.disabled is None:
            return account_error(422, "invalid_account", "변경할 항목을 입력하십시오.")
        updated = accounts.update_user(identifier, actor["id"], disabled=body.disabled,
                                       **body.model_dump(include={"expected_display_name"}, exclude_unset=True),
                                       display_name=body.display_name, approve_sso=sso is not None,
                                       session_token=request.state.account_session_token,
                                       peer=client_address(request))
        # The administrator needs to distinguish a completed approval from local access alone.
        return with_sign_in(updated)[0] if sso and body.disabled is False else updated

    @app.put("/api/session/users/{identifier}/password")
    def password(identifier: str, body: Password, request: Request):
        actor = require_admin(request)
        target = next((user for user in accounts.users() if user["id"] == identifier), None)
        require_strong(body.password, target["username"] if target else None)
        accounts.reset_password(identifier, body.password, actor["id"], request.state.account_session_token,
                                peer=client_address(request))
        return {"updated": True, "user_id": identifier}

    app.mount('/assets', StaticFiles(directory=dist / 'assets'), name='assets')

    @app.get('/favicon.svg')
    def favicon():
        return FileResponse(dist / 'favicon.svg')

    @app.get('/{path:path}')
    def frontend(path: str):
        if path.split('/')[0] in {'api', 'health', 'docs', 'openapi.json'}:
            raise HTTPException(404)
        return FileResponse(dist / 'index.html')

    return app


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=['init', 'serve', 'reset-admin-password'])
    parser.add_argument('--data', type=Path, required=True)
    parser.add_argument('--admin')
    parser.add_argument('--new-installation', action='store_true')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8443)
    parser.add_argument('--origin', action='append',
                        help='an address people open (repeat for each: a name, an IP address)')
    parser.add_argument('--link-origin', help='the one of these addresses that every link outside the browser uses: '
                        'alert mail, company sign-in, the assistant (the first --origin unless given)')
    parser.add_argument('--cert')
    parser.add_argument('--key')
    parser.add_argument('--behind-proxy', action='store_true')
    parser.add_argument('--device', choices=['cpu', 'cuda'], default='cpu')
    args = parser.parse_args()
    if os.environ.pop('MODU_MALLOC_ARENA_DEFAULT', None):
        # deploy/run limits the memory that malloc keeps for each thread, and malloc has read that by now. A process that
        # is started from here ends and gives everything back: it gets the limit only where the customer set one.
        os.environ.pop('MALLOC_ARENA_MAX', None)
    os.umask(0o077)
    data = args.data.resolve()
    for name, folder in [('VISION_AI_STUDIO_USER_DATA_DIR', 'state'), ('MODU_FLOW_TEMPLATE_DIR', 'flows'),
                         ('MODU_SPLIT_MANIFEST_DIR', 'splits'), ('MODU_THUMBNAIL_CACHE_DIR', 'thumbs')]:
        os.environ[name] = str(data / folder)
    from backend import data_names
    from backend.team_restore import BINDING, data_lock, write_json
    from deploy.prepared import DataFolderError, require_prepared

    if args.new_installation and args.command != "init":
        parser.error("--new-installation은 처음 설치할 때만 사용할 수 있습니다.")
    if args.command == "reset-admin-password" and not args.admin:
        parser.error("비밀번호를 재설정할 관리자 로그인 아이디를 --admin으로 지정하십시오.")
    try:
        if args.command == "init":
            data_names.own_store(data, "accounts/accounts.sqlite")
            require_prepared(data, prepare=True, new_installation=args.new_installation)
            data.mkdir(parents=True, exist_ok=True)
        with data_lock(data):
            if args.command == "reset-admin-password":
                data_names.own_store(data, "accounts/accounts.sqlite")
                require_prepared(data)
                if not sys.stdin.isatty():
                    parser.error("관리자 비밀번호는 서버 터미널에서 직접 재설정하십시오.")
                reset_administrator(data, args.admin)
                return
            if args.command == "init":
                data_names.own_store(data, "accounts/accounts.sqlite")
                if not (data / "projects").exists():
                    write_json(data / BINDING, {"root": str(data)})
                store = data / "accounts" / "accounts.sqlite"
                if not store.exists():
                    bootstrap_administrator(store, 'admin' if args.admin is None else args.admin)
                else:
                    print('이미 계정이 있어 첫 관리자를 다시 만들지 않았습니다. 기존 비밀번호를 사용하십시오.')
                require_prepared(data, remember=True, starting=True)
                return
            from backend import line_records
            line_records.refuse(data)
            serve(parser, args, data)
    except DataFolderError as exc:
        parser.exit(getattr(os, "EX_CONFIG", 78), f"{exc}\n")
    except (ValueError, OSError) as exc:
        parser.exit(1, f"{exc}\n")


def _administrator_password(admin, *, recovery=False):
    interactive = sys.stdin.isatty()
    name = '관리자 임시 비밀번호' if recovery else '첫 관리자 비밀번호'
    retry = '재설정 명령을 다시 실행하십시오.' if recovery else '설치를 다시 실행하십시오.'
    if recovery and not interactive:
        raise SystemExit('관리자 비밀번호는 서버 터미널에서 직접 재설정하십시오.')
    for _ in range(3):
        try:
            if interactive:
                with warnings.catch_warnings():
                    warnings.simplefilter('error', getpass.GetPassWarning)
                    password = getpass.getpass(f'{name}를 입력하십시오(12자 이상) > ')
                    require_strong(password, admin)
                    if password != getpass.getpass(f'{name}를 다시 입력하십시오 > '):
                        print('두 비밀번호가 일치하지 않습니다. 처음부터 다시 입력하십시오.', file=sys.stderr)
                        continue
            else:
                # Keep the one-line unattended installer contract. Never fall back to an echoing terminal.
                line = sys.stdin.readline()
                if not line:
                    raise EOFError
                password = line.rstrip('\r\n')
                require_strong(password, admin)
            return password
        except getpass.GetPassWarning:
            raise SystemExit('비밀번호 입력을 숨길 수 없습니다. 터미널을 확인한 뒤 ' + retry) from None
        except EOFError:
            raise SystemExit('관리자 비밀번호를 받지 못했습니다. 입력을 준비한 뒤 ' + retry) from None
        except AccountError as weak:
            print(str(weak), file=sys.stderr)
    raise SystemExit('관리자 비밀번호가 세 번 거절되었습니다. 비밀번호 조건을 확인한 뒤 ' + retry)


def bootstrap_administrator(account, admin):
    password = _administrator_password(admin)
    # A cancelled first password must not leave a store indistinguishable from a damaged installation.
    if isinstance(account, Path):
        AccountStore._check_username(admin)
        account = AccountStore(account)
    account.bootstrap(admin, password)
    print(f'첫 관리자 계정 ‘{admin}’을 만들었습니다.')


def reset_administrator(data, admin):
    """Offline only, under the service's exclusive installation lock. Never grant or enable access."""
    account = AccountStore(data / "accounts" / "accounts.sqlite")
    with account._db() as db:
        target = db.execute("SELECT id FROM users WHERE username=? AND administrator=1 AND disabled=0",
                            (admin,)).fetchone()
        if not target:
            raise ValueError("사용 중인 관리자 계정을 찾을 수 없습니다. 데이터 폴더와 로그인 아이디를 확인하십시오.")
        uid = target["id"]
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sso_accounts'").fetchone():
            if db.execute("SELECT 1 FROM sso_accounts WHERE user_id=? AND password_login=0", (uid,)).fetchone():
                raise ValueError("사내 계정으로만 로그인하는 관리자입니다. 사내 계정 담당자에게 문의하십시오.")
        password = _administrator_password(admin, recovery=True)
        salt = secrets.token_hex(16)
        db.execute("UPDATE users SET salt=?,password_hash=?,must_change_password=1 WHERE id=?",
                   (salt, account._password(password, salt), uid))
        # The new salt invalidates this account's browser markers. Clear both shared and per-browser blocks.
        cleared = account._clear_failures(db, admin)
        db.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
        account._audit(db, 'local-console', 'account.password.local', None, 'allowed',
                       user_id=uid, temporary=True, operator_uid=os.geteuid(),
                       **({'unlocked': cleared, 'username': admin, 'address': 'local'} if cleared else {}))
    account._log_cleared(cleared, admin, 'local-console', 'password-reset')
    print(f'관리자 ‘{admin}’의 임시 비밀번호를 설정하고 기존 세션을 종료했습니다. '
          '서버를 다시 시작하고 로그인한 뒤 비밀번호를 변경하십시오.')


def serve(parser, args, data):
    os.environ["MODU_REQUIRE_DENSE_REGISTRATION"] = "1"
    try:
        origins = link_first(map(own_address, args.origin or ['https://localhost:8443']),
                             args.link_origin and own_address(args.link_origin))
    except ValueError as error:
        parser.error(str(error))
    from backend import data_names
    from backend.team_installation import running_installation
    from backend.team_restore import BINDING, migrate, old_root
    from deploy.prepared import require_prepared

    data_names.own_store(data, "accounts/accounts.sqlite")
    require_prepared(data, remember=True, starting=True)
    if args.behind_proxy:
        if args.host != '127.0.0.1':
            parser.error('Proxy mode requires a loopback listener')
    elif not (args.cert and args.key):
        parser.error('Supply --cert and --key or --behind-proxy')
    if (data / BINDING).is_file() and (previous := old_root(data)) != str(data):
        migrate(data, previous, restore=True)
    with running_installation(data):
        _listen(args, data, origins)


def _listen(args, data, origins):
    import uvicorn

    app = make_app(data, Path(__file__).resolve().parents[1] / 'web/dist', origins, args.device,
                   SessionPolicy.from_environment(), behind_proxy=args.behind_proxy)
    from backend.api.v2 import server_certificate
    server_certificate.serve(None if args.behind_proxy else args.cert)
    # Bound HTTP draining so the lifespan can cancel training before the service stop deadline.
    uvicorn.run(app, host=args.host, port=args.port, ssl_certfile=args.cert, ssl_keyfile=args.key,
                proxy_headers=args.behind_proxy, forwarded_allow_ips='127.0.0.1', access_log=False,
                timeout_graceful_shutdown=5)


if __name__ == '__main__':
    main()
