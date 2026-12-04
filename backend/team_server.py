"""Single-team HTTPS application. Only v2 is forwarded to the project backend."""
import argparse
import asyncio
import time
import getpass
import os
import secrets
import re
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import MutableHeaders
from starlette.staticfiles import StaticFiles

from backend.credential_admission import FailureWindow
from backend.engine.shared_accounts import AccountError, AccountStore

COOKIE = '__Host-mv-session'
CSRF = '__Host-mv-csrf'


class Password(BaseModel):
    password: str = Field(min_length=12, max_length=1024)


class UserPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    disabled: bool | None = None
    display_name: str | None = None


def account_error(status, code, message, **details):
    return JSONResponse(dict(code=code, message=message, details=details), status)


class TeamAccess:
    def __init__(self, app, core, accounts, origin):
        self.app, self.core, self.accounts, self.origin = app, core, accounts, origin
        self.logins = FailureWindow(per_peer=30, total=240)
        self.line_checks = FailureWindow(per_peer=120, total=960)

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        request = Request(scope)
        path = scope['path']
        v2 = path == '/api/v2' or path.startswith('/api/v2/')
        private = path.startswith('/api/')
        target = self.app
        peer = request.client.host if request.client else ""
        login_ticket = None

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
            await send(message)

        async def reject(status):
            if path.startswith("/api/session/"):
                code = {401: "unauthorized", 403: "forbidden", 411: "length_required",
                        413: "too_large", 429: "rate_limited"}[status]
                response = account_error(status, code, "계정 요청을 처리하지 못했습니다.")
            else:
                response = JSONResponse({"detail": "Request refused"}, status)
            await response(scope, receive, headers)

        if private and not (path == '/api/session/login' and request.method == 'POST'):
            assistant = path.startswith('/api/v2/assistant/')
            script = v2 and not assistant and secrets.compare_digest(request.headers.get('x-vision-token', '').encode(),
                                                    self.core.state.api_token.encode())
            line = re.fullmatch(r"/api/v2/projects/([0-9a-f]{8})/models/[^/]+/infer", path)
            if line and request.method == "POST":
                from backend.api.v2.line_keys import authorize
                auth = request.headers.get("authorization", "")
                if not auth.startswith("Bearer "):
                    return await reject(401)
                ticket = self.line_checks.reserve(peer, time.monotonic())
                if ticket is None:
                    return await reject(429)
                status, kid = await run_in_threadpool(authorize, self.core.state.project_dir,
                                                      line.group(1), auth[7:])
                if status != 401:
                    self.line_checks.success(peer, ticket)
                if status != 200:
                    return await reject(status)
                request.state.line_key_id = kid
            elif not script:
                token = request.cookies.get(COOKIE, '')
                try:
                    actor = await run_in_threadpool(self.accounts.cookie_session, token)
                except ValueError:
                    return await reject(401)
                if request.method not in {'GET', 'HEAD'}:
                    if request.headers.get('origin') != self.origin or scope['scheme'] != 'https':
                        return await reject(403)
                    try:
                        await run_in_threadpool(self.accounts.cookie_session, token, request.headers.get('x-csrf-token', ''))
                    except ValueError:
                        return await reject(403)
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
            if int(length) > limit:
                return await reject(413)
        if path == "/api/session/login" and request.method == "POST":
            login_ticket = self.logins.reserve(peer, time.monotonic())
            if login_ticket is None:
                return await reject(429)
        from backend.member_allowances import member_context
        with member_context(getattr(request.state, "team_actor", None), self.accounts):
            await target(scope, receive, headers)


def make_app(data, dist, origin, device='cpu'):
    # Importing backend.api initializes the training and thumbnail stores.
    # The CLI must configure the team's data paths before loading those routers.
    from backend.api.routes_accounts import (
        Credentials, NewUser, cookie_response,
    )
    from backend.main import create_app
    core = create_app(str(data / 'projects'))
    core.state.device_preference = device
    accounts = AccountStore(data / 'accounts' / 'accounts.sqlite')

    core.state.team_accounts = accounts

    @asynccontextmanager
    async def lifespan(app):
        async with core.router.lifespan_context(core):
            try:
                yield
            finally:
                await app.state.assistant.close()
                from backend.api.routes_training import training_job_manager
                training_job_manager.abort_all()
                deadline = time.monotonic() + 60
                while training_job_manager.get_active_job() and time.monotonic() < deadline:
                    await asyncio.sleep(0.25)

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.core = core
    app.state.accounts = accounts
    app.state.context_registry = core.state.context_registry
    app.state.browser_origins = {origin}
    app.add_middleware(TeamAccess, core=core, accounts=accounts, origin=origin)

    from backend.api.v2.errors import ApiV2Error
    app.add_exception_handler(ApiV2Error, core.exception_handlers[ApiV2Error])
    from backend.assistant.api import install as install_assistant
    install_assistant(app, core, data, origin)

    @app.exception_handler(RequestValidationError)
    async def invalid(request, error):
        first = error.errors()[0]
        field = ".".join(str(part) for part in first["loc"][1:])
        return account_error(422, "invalid_account", "계정 입력을 확인하십시오.", field=field,
                             reason=first["type"])

    @app.exception_handler(AccountError)
    async def refused_account(request, error):
        status = {"unknown_user": 404, "last_administrator": 409, "last_project_owner": 409,
                  "forbidden": 403, "unauthorized": 401}.get(error.code, 422)
        return account_error(status, error.code, str(error), **error.details)

    def require_admin(request):
        actor = request.state.account_user
        if not actor["administrator"]:
            raise AccountError("forbidden", "서버 관리자 권한이 필요합니다.", requiredRole="administrator")
        return actor

    @app.post('/api/session/login')
    def login(body: Credentials, request: Request):
        if request.headers.get('origin') != origin or request.url.scheme != 'https':
            return account_error(403, 'forbidden', '허용된 HTTPS 출처에서 로그인하십시오.')
        try:
            session = accounts.login(body.username, body.password, transport='cookie')
        except ValueError:
            return account_error(401, 'invalid_credentials', '로그인 정보를 확인하십시오.')
        response = cookie_response(session, COOKIE)
        response.set_cookie(CSRF, session['csrf_token'], secure=True, samesite='strict', path='/')
        return response

    @app.get('/api/session/me')
    def me(request: Request):
        return request.state.account_user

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
        return {"users": accounts.users(limit=limit, offset=offset)}

    @app.get("/api/session/people")
    def people(request: Request):
        return {"people": accounts.display_names()}

    @app.post("/api/session/users")
    def create_user(body: NewUser, request: Request):
        actor = require_admin(request)
        return accounts.create_user(body.username, body.password, body.administrator,
                                    actor=actor["id"], display_name=body.display_name,
                                    session_token=request.state.account_session_token)

    @app.patch("/api/session/users/{identifier}")
    def update_user(identifier: str, body: UserPatch, request: Request):
        actor = require_admin(request)
        if body.display_name is None and body.disabled is None:
            return account_error(422, "invalid_account", "변경할 항목을 입력하십시오.")
        return accounts.update_user(identifier, actor["id"], disabled=body.disabled,
                                    display_name=body.display_name,
                                    session_token=request.state.account_session_token)

    @app.put("/api/session/users/{identifier}/password")
    def password(identifier: str, body: Password, request: Request):
        actor = require_admin(request)
        accounts.reset_password(identifier, body.password, actor["id"], request.state.account_session_token)
        return {"updated": True}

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
    import uvicorn
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=['init', 'serve'])
    parser.add_argument('--data', type=Path, required=True)
    parser.add_argument('--admin', default='admin')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8443)
    parser.add_argument('--origin', default='https://localhost:8443')
    parser.add_argument('--cert')
    parser.add_argument('--key')
    parser.add_argument('--behind-proxy', action='store_true')
    parser.add_argument('--device', choices=['cpu', 'cuda'], default='cpu')
    args = parser.parse_args()
    os.umask(0o077)
    data = args.data.resolve()
    for name, folder in [('VISION_AI_STUDIO_USER_DATA_DIR', 'state'), ('MODU_FLOW_TEMPLATE_DIR', 'flows'),
                         ('MODU_SPLIT_MANIFEST_DIR', 'splits'), ('MODU_THUMBNAIL_CACHE_DIR', 'thumbs')]:
        os.environ[name] = str(data / folder)
    if args.command == "serve":
        from backend.team_restore import BINDING, migrate, old_root
        if (data / BINDING).is_file() and (previous := old_root(data)) != str(data):
            migrate(data, previous, restore=True)
    if args.command == 'init':
        if not (data / 'projects').exists():
            from backend.team_restore import BINDING, write_json
            data.mkdir(parents=True, exist_ok=True)
            write_json(data / BINDING, {"root": str(data)})
        account = AccountStore(data / 'accounts' / 'accounts.sqlite')
        if not account.users():
            account.bootstrap(args.admin, getpass.getpass('Administrator password: '))
        return
    origin = urlsplit(args.origin)
    if origin.scheme != 'https' or not origin.hostname or origin.geturl() != 'https://' + origin.netloc or origin.username:
        parser.error('Specify the exact public HTTPS origin')
    if args.behind_proxy:
        if args.host != '127.0.0.1':
            parser.error('Proxy mode requires a loopback listener')
    elif not (args.cert and args.key):
        parser.error('Supply --cert and --key or --behind-proxy')
    app = make_app(data, Path(__file__).resolve().parents[1] / 'web/dist', args.origin, args.device)
    # Bound HTTP draining so the lifespan can cancel training before the service stop deadline.
    uvicorn.run(app, host=args.host, port=args.port, ssl_certfile=args.cert, ssl_keyfile=args.key,
                proxy_headers=args.behind_proxy, forwarded_allow_ips='127.0.0.1', access_log=False,
                timeout_graceful_shutdown=5)


if __name__ == '__main__':
    main()
