import asyncio
import hashlib
import hmac
import json
import os
import re
import sqlite3
import time
from typing import Literal
from uuid import uuid4

import httpx
from backend.api.v2 import approval_revision
from backend.member_allowances import charge, local_slot
from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, SecretStr

from backend.api.v2.errors import ApiV2Error

from .catalogue import policy
from .replies import InvalidReply, require_text, stored_event
from . import approval_delivery, intent, responses as output, usage as token_usage
from .local_provider import (MODEL_PATTERN, LocalProvider, LocalProviderError, check_ca, check_url,
                             networks as local_networks, normalize_url)
from .provider import KEY_ENV, MODELS, OpenAIProvider
from .runtime import DEFAULT, DESTINATION_CHANGED, Runtime, reject
from .subscription.connections import Connections


CONNECTION_HEADER = "X-Modu-Assistant-Connection"
SETTINGS_HEADER = "X-Modu-Assistant-Settings-Revision"


class Start(BaseModel):
    expectedConnection: str | None = Field(default=None, pattern="^[0-9a-f]{64}$")
    message: str = Field(min_length=1, max_length=4000)
    project: str | None = Field(default=None, pattern="^[0-9a-f]{8}$")
    handles: list[str] = Field(default_factory=list, max_length=30)


class SubscriptionSetting(BaseModel):
    enabled: bool


class Reply(BaseModel):
    requestId: str
    answer: str = Field(min_length=1, max_length=4000)


class Attach(BaseModel):
    requestId: str
    handles: list[str] = Field(min_length=1, max_length=30)


class Decision(BaseModel):
    requestId: str
    approve: bool = Field(strict=True)
    visibleMs: int | None = Field(default=None, strict=True, ge=0, le=86_400_000)


class Settings(BaseModel):
    key: SecretStr | None = None
    model: Literal["gpt-4.1-mini", "gpt-4.1"] = MODELS[0]
    provider: Literal["openai", "local"] = "openai"
    local_url: str | None = Field(default=None, max_length=300)
    local_model: str | None = Field(default=None, pattern=MODEL_PATTERN)
    local_key: SecretStr | None = Field(default=None, max_length=4096)
    reuse_local_key: bool = Field(default=False, strict=True)
    local_ca: str | None = Field(default=None, max_length=65536)
    allow_filenames: bool = False
    steps: int = Field(default=DEFAULT["steps"], ge=1, le=100)
    tokens: int = Field(default=DEFAULT["tokens"], ge=1, le=500000)
    seconds: int = Field(default=DEFAULT["seconds"], ge=1, le=14400)


def actor(request):
    user = getattr(request.state, "team_actor", None)
    if not user:
        reject(401)
    return user


def session_hash(request):
    return hashlib.sha256(request.state.account_session_token.encode()).hexdigest()


def clean(text, allow_filenames=False):
    try:
        require_text(text)
    except InvalidReply:
        reject(422)
    if re.search(
        r"data:|[A-Za-z0-9+/=]{120,}|(?:^|\s)(?:/|[A-Za-z]:[\\/])|sk-[A-Za-z0-9_-]{12,}",
        text,
        re.I,
    ):
        reject(422)
    if not allow_filenames:
        text = re.sub(
            r"[^\s/\\]+\.(?:jpe?g|png|tiff?|webp|bmp)\b", "[사진]", text, flags=re.I
        )
    return text


def local_failure(exc, status=502):
    from fastapi.responses import JSONResponse

    return JSONResponse({"code": exc.code, "message": exc.message}, status_code=status,
                        headers={"Cache-Control": "no-store"})


def key_status(value) -> output.KeyStatus:
    """Do not replace a working key with a value that cannot be sent in a header."""
    if not value:
        return "missing"
    if not value.isascii() or not value.isprintable() or value != value.strip():
        return "invalid"
    return "present"


def local_ready(cfg):
    if cfg.get("provider") != "local" or not cfg.get("local_model"):
        return False
    try:
        normalize_url(cfg.get("local_url"))
    except LocalProviderError:
        return False
    return True


def install(app, core, data, origin):
    # Assistant routes belong to the team app. Use the same v2-only storage exception mapping as the core.
    for error in (OSError, sqlite3.OperationalError, sqlite3.DatabaseError):
        app.add_exception_handler(error, core.exception_handlers[error])
    rt = Runtime(core, data / "assistant")
    router = APIRouter(prefix="/api/v2/assistant")
    app.state.assistant = rt
    rt.connections = Connections(rt)

    def can_read(request, project):
        if not project or actor(request)["administrator"]:
            return True
        from backend.api.v2.access import visible
        try:
            selected = core.state.context_registry.local_project(project, Request({**request.scope, "app": core}))
            with approval_revision.scope("access", {}, preview=True):
                return visible(selected, actor(request))
        except (HTTPException, ApiV2Error):
            return False

    def require_upload_access(request, project, purposes):
        """Use the underlying operation's current action before staging or binding any bytes."""
        from pathlib import Path

        from backend.api.v2 import access, store, unstarted

        user = actor(request)
        scoped = Request({**request.scope, "app": core})
        if project is None:
            with approval_revision.scope("access", {}, preview=True):
                may_create = access.may_create_project(scoped, user)
            if not may_create:
                reject(403, access.CREATE_DENIAL)
            assigned = "admin" if user["administrator"] else "manager"
        else:
            try:
                selected = core.state.context_registry.local_project(project, scoped)
            except HTTPException:
                reject(404)
            if not store.is_v2_project(Path(selected["project_dir"])):
                reject(404)
            with approval_revision.scope("access", {}, preview=True):
                assigned = access.role(unstarted.settings(selected), user)
            if not assigned:
                reject(404)
        actions = access.allowed_actions(assigned)
        for purpose in set(purposes):
            entry = rt.entries.get(purpose)
            if not entry or purpose not in rt.upload_purposes() or entry.get("action") not in actions:
                reject(403, "이 작업에 파일을 첨부할 권한이 없습니다.")

    def install_visibility(db, request):
        from functools import lru_cache
        db.create_function("project_visible", 1, lru_cache(maxsize=256)(lambda pid: can_read(request, pid)))

    @router.get("/subscription", responses={200: {"model": output.SubscriptionStatusResponse}}, openapi_extra=policy("direct"))
    async def subscription_status(request: Request):
        return rt.connections.status(actor(request)["id"])

    @router.post("/subscription/login", responses={200: {"model": output.SubscriptionLoginResponse}}, openapi_extra=policy("direct"))
    async def subscription_login(request: Request):
        from fastapi.responses import JSONResponse

        if rt.config()[0]["provider"] == "local":
            # With an on-premises model, requests must not leave the site through a personal account.
            raise HTTPException(409, "사내 설치 모델을 사용하는 동안에는 개인 구독을 연결할 수 없습니다.")

        return JSONResponse(
            await rt.connections.start(actor(request)["id"]),
            headers={"Cache-Control": "no-store"},
        )

    @router.delete("/subscription", responses={200: {"model": output.SubscriptionDisconnected}}, openapi_extra=policy("direct"))
    async def subscription_disconnect(request: Request):
        await rt.connections.disconnect(actor(request)["id"])
        return {"disconnected": True}

    @router.get("/subscription/admin", responses={200: {"model": output.SubscriptionAdminResponse}}, openapi_extra=policy("direct", role="admin"))
    async def subscription_admin(request: Request, limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)):
        with rt.db() as db:
            users = [
                a
                for (a,) in db.execute(
                    "SELECT actor FROM subscription_accounts ORDER BY actor LIMIT ? OFFSET ?", (limit, offset)
                )
            ]
        return {
            "enabled": rt.connections.enabled(),
            "experimental": True,
            "users": users,
        }

    @router.put("/subscription/admin", responses={200: {"model": output.SubscriptionSettingsResponse}}, openapi_extra=policy("direct", role="admin"))
    async def subscription_configure(body: SubscriptionSetting, request: Request):
        return await rt.connections.configure(body.enabled)

    @router.delete(
        "/subscription/admin/{user_id}", responses={200: {"model": output.SubscriptionDisconnected}}, openapi_extra=policy("direct", role="admin")
    )
    async def subscription_force_disconnect(user_id: str, request: Request):
        await rt.connections.disconnect(user_id)
        return {"disconnected": True}

    # Bind the browser's notice to the selected destination and disclosure policy.
    # Never send the endpoint, key or personal account back in a revision. A restart
    # also invalidates notices left open in browsers before it.
    revision_key = os.urandom(32)

    def destination(actor_id):
        with rt.db() as db:
            cfg, key, local_key = connection_config(db)
        key = key or os.environ.get(KEY_ENV)
        if cfg["provider"] == "local":
            ready = local_ready(cfg) and key_status(local_key) != "invalid"
            status = dict(configured=ready, provider="local" if ready else None,
                          model=cfg["local_model"] if ready else None,
                          toolCalling=cfg["local_tools"] if ready else None)
            binding = [cfg["local_url"], cfg["local_ca"], local_key]
        else:
            account = rt.connections.account(actor_id) if rt.connections.enabled() else None
            provider = "subscription" if account else "openai" if key_status(key) == "present" else None
            status = dict(configured=provider is not None, provider=provider,
                          model=cfg["model"] if provider == "openai" else None)
            binding = account or key
        notice = json.dumps([actor_id, status, cfg["allow_filenames"], binding], sort_keys=True)
        revision = hmac.digest(revision_key, notice.encode(), "sha256").hex()
        return cfg, key, local_key, status, revision

    @router.get("/status", responses={200: {"model": output.AssistantAvailability}}, openapi_extra=policy("direct"))
    async def availability(request: Request, response: Response):
        cfg, _, _, status, revision = destination(actor(request)["id"])
        response.headers[CONNECTION_HEADER] = revision
        response.headers["X-Modu-Assistant-Filenames"] = "allowed" if cfg["allow_filenames"] else "redacted"
        response.headers["Cache-Control"] = "no-store"
        return status

    def connection_config(db):
        # Pair endpoint and credentials from one SQLite snapshot, including while rotating keys.
        row = db.execute(
            "SELECT config,secret,(SELECT secret FROM local_secret WHERE id=1) FROM settings WHERE id=1"
        ).fetchone()
        if row is None:
            return DEFAULT.copy(), None, None
        return dict(DEFAULT, **json.loads(row[0])), row[1], row[2]

    def settings_state(request, db, *, include_sources=False):
        # A settings form can replace both providers, their keys, disclosure and limits.
        # Bind it to that entire snapshot, separately from an individual user's destination.
        cfg, key, local_key = connection_config(db)
        fallback = os.environ.get(KEY_ENV)
        notice = json.dumps(["settings", actor(request)["id"], cfg, key, local_key, fallback], sort_keys=True)
        revision = hmac.digest(revision_key, notice.encode(), "sha256").hex()
        if include_sources:
            # Only the administrator's read response describes these sources. Do not persist them.
            cfg = dict(cfg, stored_key_status=key_status(key), environment_key_status=key_status(fallback),
                       local_key_status=key_status(local_key))
        return cfg, key or fallback, local_key, revision

    def check_settings_revision(request, revision):
        # Existing direct clients may omit the header. Reject empty or duplicate values too.
        expected = request.headers.getlist(SETTINGS_HEADER)
        if expected and expected != [revision]:
            reject(412, "도우미 설정이 바뀌었습니다. 저장된 설정을 다시 읽고 확인하십시오.")

    def settings_receipt(response, revision):
        response.headers[SETTINGS_HEADER] = revision
        response.headers["Cache-Control"] = "no-store"

    @router.post("/settings/test", responses={200: {"model": output.AssistantConnectionTest}, 502: {"model": output.AssistantLocalFailure}}, openapi_extra=policy("direct", role="admin"))
    async def test_connection(request: Request, response: Response):
        with rt.db() as db:
            cfg, key, local_key, revision = settings_state(request, db)
        check_settings_revision(request, revision)
        if key_status(local_key if cfg["provider"] == "local" else key) == "invalid":
            return local_failure(LocalProviderError("assistant_key_format"))
        stale = "연결 시험 중 설정이 바뀌었습니다. 새 설정을 확인한 뒤 다시 시험하십시오."
        if cfg["provider"] == "local":
            if not local_ready(cfg):
                return local_failure(LocalProviderError("assistant_local_url"))
            provider = LocalProvider(cfg["local_url"], cfg["local_model"], local_key, cfg["local_ca"])
            try:
                probe = await provider.probe()
            except LocalProviderError as exc:
                return local_failure(exc)
            with rt.db() as db:
                db.execute("BEGIN IMMEDIATE")
                current, _, _, current_revision = settings_state(request, db)
                if current_revision != revision:
                    reject(409, stale)
                current["local_tools"] = probe["toolCalling"]
                db.execute("UPDATE settings SET config=? WHERE id=1", (json.dumps(current),))
                settings_receipt(response, settings_state(request, db)[-1])
                db.commit()
            return dict(provider="local", model=cfg["local_model"], **probe)
        if not key:
            reject(503)
        try:
            provider = OpenAIProvider(key, cfg["model"])
            answer, usage = await provider.probe()
        except (httpx.HTTPError, KeyError, ValueError, IndexError):
            raise HTTPException(502, "공급자 응답을 확인할 수 없습니다.") from None
        with rt.db() as db:
            if settings_state(request, db)[-1] != revision:
                reject(409, stale)
        settings_receipt(response, revision)
        return dict(provider="openai", model=cfg["model"], answer=answer, tokens=usage)

    @router.get("/usage", responses={200: {"model": output.AssistantUsageResponse}}, openapi_extra=policy("direct"))
    async def usage(request: Request, limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)):
        user = actor(request)
        scope = None if user["administrator"] else user["id"]
        with rt.db() as db:
            install_visibility(db, request)
            return token_usage.page(db, scope, limit, offset)

    @router.get("/settings", responses={200: {"model": output.AssistantSettingsView}}, openapi_extra=policy("direct", role="admin"))
    async def read_settings(request: Request, response: Response):
        with rt.db() as db:
            cfg, key, local_key, revision = settings_state(request, db, include_sources=True)
        settings_receipt(response, revision)
        try:
            nets = [str(net) for net in local_networks()]
        except LocalProviderError:
            nets = []
        if cfg["provider"] == "local":
            configured = local_ready(cfg) and cfg["local_key_status"] != "invalid"
        else:
            configured = key_status(key) == "present"
        return dict(cfg, configured=configured, models=MODELS, local_key_set=bool(local_key),
                    local_networks=nets)

    @router.put("/settings", responses={200: {"model": output.AssistantSettingsResponse}, 422: {"model": output.AssistantLocalFailure}}, openapi_extra=policy("direct", role="admin"))
    async def settings(body: Settings, request: Request, response: Response):
        cfg = body.model_dump(exclude={"key", "local_key", "reuse_local_key"})
        inactive_error = None
        try:
            if cfg["local_url"] is not None:
                if cfg["provider"] == "local":
                    cfg["local_url"] = await check_url(cfg["local_url"])
                else:
                    try:
                        cfg["local_url"] = normalize_url(cfg["local_url"])
                    except LocalProviderError as exc:
                        inactive_error = exc
            cfg["local_ca"] = check_ca(cfg["local_ca"] or None)
        except LocalProviderError as exc:
            return local_failure(exc, 422)
        if cfg["local_ca"] and (cfg["local_url"] or "").startswith("http://"):
            return local_failure(LocalProviderError("assistant_local_url"), 422)
        if cfg["provider"] == "local" and not (cfg["local_url"] and cfg["local_model"]):
            return local_failure(LocalProviderError("assistant_local_url"), 422)
        local_key = body.local_key.get_secret_value() if body.local_key is not None else None
        company_key = body.key.get_secret_value() if body.key is not None else None
        if "invalid" in (key_status(company_key), key_status(local_key)):
            return local_failure(LocalProviderError("assistant_key_format"), 422)
        with rt.db() as db:
            db.execute("BEGIN IMMEDIATE")
            previous, _, stored_local_key, revision = settings_state(request, db)
            check_settings_revision(request, revision)
            # Allow switching away from a legacy invalid address only if it is
            # unchanged, inactive and no new key is being stored for it.
            if inactive_error and (local_key or cfg["local_url"] != previous.get("local_url")):
                return local_failure(inactive_error, 422)
            # Consent applies to this save only, including when the local provider is inactive.
            moved = cfg["local_url"] and cfg["local_url"] != previous.get("local_url")
            if moved and stored_local_key and not local_key:
                if not body.reuse_local_key or request.headers.get(SETTINGS_HEADER) != revision:
                    return local_failure(LocalProviderError("assistant_local_key_confirm"), 422)
            same = all(cfg[k] == previous.get(k) for k in ("local_url", "local_model", "local_ca"))
            cfg["local_tools"] = previous.get("local_tools") if same and not local_key else None
            db.execute(
                "INSERT INTO settings VALUES(1,?,?) ON CONFLICT(id) DO UPDATE SET config=excluded.config, secret=COALESCE(excluded.secret,settings.secret)",
                (json.dumps(cfg), company_key or None),
            )
            if local_key:
                db.execute("INSERT OR REPLACE INTO local_secret VALUES(1,?)", (local_key,))
            settings_receipt(response, settings_state(request, db)[-1])
            db.commit()
        return cfg

    @router.delete("/settings/key", responses={200: {"model": output.AssistantConfigured}}, openapi_extra=policy("direct", role="admin"))
    async def delete_settings_key(request: Request, response: Response, provider: Literal["openai", "local"] = "openai"):
        with rt.db() as db:
            db.execute("BEGIN IMMEDIATE")
            check_settings_revision(request, settings_state(request, db)[-1])
            if provider == "local":
                db.execute("DELETE FROM local_secret")
                db.execute("UPDATE settings SET config=json_set(config,'$.local_tools',NULL) WHERE id=1")
            else:
                db.execute("UPDATE settings SET secret=NULL WHERE id=1")
            cfg, key, _, revision = settings_state(request, db)
            settings_receipt(response, revision)
            db.commit()
        return {"configured": local_ready(cfg) if provider == "local" else key_status(key) == "present"}

    @router.post("/uploads", responses={200: {"model": output.AssistantUpload}}, openapi_extra=policy("direct"))
    async def upload(
        request: Request,
        purpose: Literal["import_photos", "predict", "inspect_uploaded", "import_labels", "crop"],
        project: str | None = None,
    ):
        user = actor(request)
        require_upload_access(request, project, [purpose])
        mime = request.headers.get("content-type", "")
        if not mime.startswith("multipart/form-data;") or len(mime) > 300:
            reject(415)
        handle = uuid4().hex
        content = await request.body()
        file_count = None
        if not user["administrator"] or purpose == "inspect_uploaded":
            async with request.form(max_files=5000,max_fields=5010) as form:
                files = [v for _, v in form.multi_items() if hasattr(v, "filename")]
                if not files:
                    reject(422)
                if purpose == "inspect_uploaded":
                    # Count only the file parts the inspection endpoint will actually consume.
                    parts = form.getlist("files")
                    if files != parts:
                        reject(422, "검사할 사진만 다시 선택하십시오.")
                    file_count = len(parts)
                # The assignment may have changed while the browser sent a large multipart body.
                require_upload_access(request, project, [purpose])
                if not user["administrator"]:
                    charge(request, files, payload_bytes=len(content))
        with rt.db() as db:
            db.execute("DELETE FROM uploads WHERE expires<=?", (time.time(),))
            db.execute(
                "INSERT INTO uploads(id,actor,project,purpose,mime,expires,content,session_hash,file_count) VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    handle,
                    user["id"],
                    project,
                    purpose,
                    mime,
                    time.time() + 3600,
                    content,
                    session_hash(request),
                    file_count,
                ),
            )
            db.commit()
        return {"handle": handle}

    @router.post("/runs", status_code=202, responses={202: {"model": output.AssistantRunId}}, openapi_extra=policy("direct"))
    async def start(request: Request, body: Start):
        slot = local_slot()
        try:
            result = await start_run(request, body)
            if slot:
                rt.tasks[result["id"]]["task"].add_done_callback(lambda _: slot.release())
            return result
        except BaseException:
            if slot:
                slot.release()
            raise

    async def start_run(request: Request, body: Start):
        user = actor(request)
        if not can_read(request, body.project):
            reject(404)
        cfg, key, local_key, status, revision = destination(user["id"])
        if body.expectedConnection is not None and body.expectedConnection != revision:
            reject(412, DESTINATION_CHANGED)

        def check_destination():
            if destination(user["id"])[-1] != revision:
                reject(412, DESTINATION_CHANGED)

        if cfg["provider"] == "local":
            # Only the configured on-premises address: no external key, no personal subscription.
            if key_status(local_key) == "invalid":
                raise HTTPException(503, "사내 모델 키를 확인할 수 없습니다. 서버 관리자에게 키 교체를 요청하십시오.")
            if not local_ready(cfg):
                raise HTTPException(503, "도우미가 연결되지 않았습니다. 관리자에게 사내 설치 모델 설정을 요청하십시오.")
            provider = rt.provider or LocalProvider(
                cfg["local_url"], cfg["local_model"], local_key, cfg["local_ca"], cfg["local_tools"])
        else:
            provider = rt.provider or rt.connections.select(user["id"])
            if not rt.provider and bool(provider) != (status["provider"] == "subscription"):
                reject(412, DESTINATION_CHANGED)
        if not provider:
            if key_status(key) != "present":
                raise HTTPException(
                    503,
                    "도우미가 연결되지 않았습니다. 개인 구독을 연결하거나 관리자에게 회사 API 키 설정을 요청하십시오.",
                )
            provider = OpenAIProvider(key, cfg["model"])
        message = clean(body.message, cfg["allow_filenames"])
        rt.recover_endings()
        run_id = uuid4().hex
        handles = {}

        def bind_uploads(db):
            for h in body.handles:
                row = db.execute(
                    "SELECT purpose FROM uploads WHERE id=? AND actor=? AND session_hash=? AND expires>? AND (project IS NULL OR project=?)",
                    (h, user["id"], session_hash(request), time.time(), body.project),
                ).fetchone()
                if not row:
                    reject(404)
                handles[h] = row[0]
            if handles:
                require_upload_access(request, body.project, handles.values())
            # An unscoped upload may travel with a new project only once.
            for h in handles:
                if (
                    db.execute(
                        "UPDATE uploads SET run_id=? WHERE id=? AND run_id IS NULL",
                        (run_id, h),
                    ).rowcount
                    != 1
                ):
                    reject(409)

        token = request.state.account_session_token
        headers = {
            "Cookie": "__Host-mv-session=" + token,
            "Origin": origin,
            "X-CSRF-Token": request.headers["x-csrf-token"],
        }

        def session_alive():
            # Check the executor's login without extending its idle time.
            from backend.engine.shared_accounts import SessionUnavailable

            try:
                return app.state.accounts.cookie_session(token)["id"] == user["id"]
            except SessionUnavailable:
                return False

        def can_create():
            from backend.api.v2.access import may_create_project

            # Keep only the caller identity and project registry for the live role check.
            scoped = Request({"type": "http", "app": core, "state": {"team_actor": user}})
            with approval_revision.scope("access", {}, preview=True):
                return may_create_project(scoped, user)

        def check_operation(name, target):
            from .operation_preview import operation_preview

            return operation_preview(core, user, name, target)

        def check_label_source(project_id, name):
            from .label_preview import check_label_folder

            return check_label_folder(core, user, project_id, name)

        def check_decision(name, target):
            from .decision_preview import decision_preview

            return decision_preview(core, user, name, target)

        def check_review_item(project_id, body):
            from .review_preview import review_item

            return review_item(core, user, project_id, body)

        def card_names(name, args, target):
            from .card_names import PERSON, asked, names

            people = app.state.accounts.users() if any(what == PERSON for what, _ in asked(name, args)) else ()
            return names(core, user, name, args, target, people)

        def check_model(project_id, model_id):
            from backend.api.v2 import model_version

            scoped = Request({"type": "http", "app": core, "state": {"team_actor": user}})
            project = core.state.context_registry.local_project(project_id, scoped)
            if not isinstance(model_id, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", model_id):
                return None  # the tool's own check refuses it
            return model_version.version(project, model_id)

        def check_threshold(project_id, changes, state=None):
            from backend.api.v2 import read_form, routes, store

            scoped = Request({"type": "http", "app": core, "state": {"team_actor": user}})
            project = core.state.context_registry.local_project(project_id, scoped)
            with read_form.collecting():
                return routes.default_review_threshold(project, state or store.read_state(project), changes)

        def check_pass_rule(project_id, changes):
            """A looser rule gets no card: the server refuses it, or the task's result page is where a person sets it. Nor
            does one under which a pass that is held now would be one again, nor a good label that gives the results of a
            model a meaning they do not have now."""
            from . import own_page
            from backend.api.v2 import pass_stops, read_form, routes, store
            from backend.api.v2.errors import ApiV2Error

            scoped = Request({"type": "http", "app": core, "state": {"team_actor": user}})
            project = core.state.context_registry.local_project(project_id, scoped)
            with read_form.collecting():
                state = store.read_state(project)
                now, label = store.normal_label(state), changes.get("normalLabel")
                if label and label != now and (now or state.get("normalLabelRequired") or state.get("activeModelId")
                                               or routes.has_evaluation(state)):
                    raise own_page.normal_label()
                if "reviewThreshold" not in changes:
                    return
                try:
                    routes.check_pass_rule(project, state, changes)
                except ApiV2Error as exc:
                    raise own_page.refused_rule(exc.message) from None
                if routes.loosens_pass_rule(project, state, changes):
                    raise own_page.looser_rule()
                if pass_stops.line_passes_return(project, state, store.copied(state, review_threshold=changes["reviewThreshold"])):
                    raise own_page.returning_passes()

        def changed_settings(project_id, body):
            """The values of a project change that differ from the stored ones, and the stored value where the page shows
            another (``store.miss_rate_target``)."""
            from backend.api.v2 import read_form, routes, store

            scoped = Request({"type": "http", "app": core, "state": {"team_actor": user}})
            project = core.state.context_registry.local_project(project_id, scoped)
            with read_form.collecting():
                state = store.read_state(project)
                stored = state.get("missRateTarget")
                return (routes.changed_settings(project, state, body),
                        {} if stored in (None, store.miss_rate_target(state)) else {"missRateTarget": stored})

        def model_name(project_id, model_id):
            """The model as the page names it, or None: the project has no such model now."""
            from backend.api.v2 import display_names, store

            scoped = Request({"type": "http", "app": core, "state": {"team_actor": user}})
            project = core.state.context_registry.local_project(project_id, scoped)
            state = store.preview_state(project)
            entry = state.get("jobs", {}).get(model_id) if isinstance(model_id, str) else None
            if not entry or entry.get("kind") != "training" or entry.get("deletedAt"):
                return None

            def told(mid):
                job = state["jobs"][mid]
                when = display_names.local_timestamp(job.get("created_at"), seconds=True)
                return f"‘{display_names.model_reference(project, mid, entry=job)}’", when and f"학습 시작 {when}"

            name, when = told(model_id)
            among = display_names.trained_models(state)
            # The number only where neither the name nor the time tells two models apart, as on the card.
            twin = any(told(mid) == (name, when) for mid in among if mid != model_id)
            more = [when, twin and f"모델 번호 {display_names.model_number(model_id, among)}"]
            return name + (f" ({', '.join(filter(None, more))})" if any(more) else "")

        def card_model_lines(project_id, ids):
            from .card_models import lines

            scoped = Request({"type": "http", "app": core, "state": {"team_actor": user}})
            return lines(core.state.context_registry.local_project(project_id, scoped), ids)

        def check_prelabel(project_id, body):
            from backend.api.v2 import prelabel, store

            scoped = Request({"type": "http", "app": core, "state": {"team_actor": user}})
            project = core.state.context_registry.local_project(project_id, scoped)
            if body.get("budget") is None:
                return None
            found = prelabel.target_photos(project, store.preview_state(project), body.get("photoIds"))
            return len(found), prelabel.target_digest(found)

        def check_waiting(project_id, percent=None, state=None):
            from .settings_preview import waiting_checks

            return waiting_checks(core, user, project_id, percent, state)

        def check_rules(name, target):
            from .decision_preview import rules_now

            return rules_now(core, user, name, target)

        def check_deletion(name, target):
            if name == "delete_project":
                from .project_deletion import preview
                return preview(core, user, target)
            from .photo_edits import deletion_preview

            return deletion_preview(core, user, name, target)

        def check_class_change(name, args):
            from .photo_edits import class_change_preview

            return class_change_preview(core, user, name, args)

        def check_hold(name, args, chosen=None):
            from .photo_edits import refuse_end_of_hold

            return refuse_end_of_hold(core, user, name, args, chosen)

        def check_write(name, args, upload=None):
            from .write_preview import preview

            return preview(core, user, name, args, upload)

        run = dict(
            id=run_id,
            check_class_change=check_class_change,
            check_write=check_write,
            check_hold=check_hold,
            destination=revision,
            check_destination=check_destination,
            check_deletion=check_deletion,
            check_decision=check_decision,
            check_review_item=check_review_item,
            card_names=card_names,
            check_rules=check_rules,
            check_threshold=check_threshold,
            check_waiting=check_waiting,
            check_prelabel=check_prelabel,
            check_pass_rule=check_pass_rule,
            changed_settings=changed_settings,
            card_model_lines=card_model_lines,
            model_name=model_name,
            check_model=check_model,
            check_operation=check_operation,
            check_label_source=check_label_source,
            check_creation=can_create,
            session_alive=session_alive,
            session_hash=session_hash(request),
            actor=user["id"],
            admin=user["administrator"],
            provider=provider,
            cfg=cfg,
            handles=handles,
            project=body.project,
            message=message,
            # Decided once from the person's own words, before the provider sees them (XS-4).
            intent=intent.classify(message),
            history=[],
            labels={},
            state="running",
            usage=0,
        )
        rt.event(run, "plan", "요청 내용을 확인하고 실행할 수 있는 작업인지 판단합니다.",
                 before_commit=bind_uploads)
        from backend.api.v2 import shown

        run["client"] = httpx.AsyncClient(
            transport=httpx.ASGITransport(shown.assistant_app(app)), base_url=origin, headers=headers
        )
        rt.tasks[run["id"]] = run
        run["task"] = asyncio.create_task(rt.loop(run))
        return {"id": run["id"]}

    @router.get("/runs", responses={200: {"model": list[output.AssistantRun]}}, openapi_extra=policy("direct"))
    async def past(request: Request, project: str | None = None, limit: int = Query(100, ge=1, le=500),
                   offset: int = Query(0, ge=0), previews: bool = False):
        if not can_read(request, project):
            reject(404)
        rt.recover_endings()
        with rt.db() as db:
            install_visibility(db, request)
            # Keep the existing light response by default. Only the requested page needs
            # previews, and the caller and live project checks apply before pagination.
            rows = db.execute("""
                SELECT id,project,state,
                       CASE WHEN ? THEN substr(message,1,81) END,
                       CASE WHEN ? THEN (SELECT CASE WHEN json_valid(event)
                            THEN json_extract(event,'$.timestamp') END FROM events
                            WHERE run_id=runs.id ORDER BY seq LIMIT 1) END
                  FROM runs
                 WHERE actor=? AND (? IS NULL OR project=?) AND project_visible(project)
                 ORDER BY rowid DESC LIMIT ? OFFSET ?
            """, (previews, previews, actor(request)["id"], project, project, limit, offset)).fetchall()
        names = {None: None}
        results = []
        for rid, pid, state, text, started in rows:
            item = dict(id=rid, project=pid, state=state)
            if previews:
                if pid not in names:
                    try:
                        selected = core.state.context_registry.local_project(pid, Request({**request.scope, "app": core}))
                        names[pid] = selected.get("name")
                    except (HTTPException, OSError, ValueError):
                        # Administrators can retain their own record after deleting a project.
                        names[pid] = None
                item.update(
                    preview=(text[:80] + "…" if len(text) > 80 else text) if text else None,
                    projectName=names[pid],
                    startedAt=started if type(started) in (float, int) and 0 < started < 253402300800 else None,
                )
            results.append(item)
        return results

    @router.get("/runs/{rid}/events", responses={200: {"model": output.AssistantEvents}}, openapi_extra=policy("direct"))
    async def events(request: Request, response: Response, rid: str, after: int = 0):
        rt.recover_endings()
        current = rt.tasks.get(rid)
        if (current and current["state"] == "approval" and current["actor"] == actor(request)["id"]
                and current["session_hash"] != session_hash(request) and not current["session_alive"]()):
            await on_run(request, rid, expire_approval)
        with rt.db() as db:
            row = db.execute(
                "SELECT project,state,message FROM runs WHERE id=? AND actor=?",
                (rid, actor(request)["id"]),
            ).fetchone()
            if not row or not can_read(request, row[0]):
                reject(404)
            rows = db.execute(
                "SELECT seq,event FROM events WHERE run_id=? AND seq>? ORDER BY seq LIMIT 250",
                (rid, max(0, after)),
            ).fetchall()
        events = [stored_event(json.loads(body)) for _, body in rows]
        response.headers["Cache-Control"] = "no-store"
        # Only the page containing this complete, still-open card can count as delivery.
        # Never include file names or transcription text in durable events or provider context.
        private = {}
        run = rt.tasks.get(rid)
        if (row[1] == "approval" and run and run["state"] == "approval"
                and (delivery := run.get("pending_delivery")) and not run["wait"].done()
                and rows and rows[-1][0] == delivery.seq):
            session = session_hash(request)
            if delivery.attachment and session == run["session_hash"]:
                require_upload_access(request, run["project"], [delivery.attachment.tool])
            if preview := delivery.show(run, session, events[-1]):
                private["pendingTranscript" if delivery.transcript else "pendingFiles"] = preview
        for event in events:
            event.update(token_usage.snapshot(event))
        if current := rt.tasks.get(rid, {}).get("destination"):
            response.headers[CONNECTION_HEADER] = current
        return dict(
            project=row[0],
            state=row[1],
            message=row[2],
            events=events,
            **private,
            labelChoices=rt.tasks.get(rid, {}).get("labels", {})
            if row[1] == "question"
            else {},
            cursor=rows[-1][0] if rows else after,
        )

    def active(request, rid):
        user = actor(request)
        r = rt.tasks.get(rid)
        if not r or r["actor"] != user["id"] or not can_read(request, r["project"]):
            reject(404)
        return r

    async def on_run(request, rid, handler, *args):
        """Serialize the pending check, durable event and wake-up on the run's own loop."""
        run = active(request, rid)
        owner = run["task"].get_loop()
        if owner is asyncio.get_running_loop():
            return await handler(run, *args)

        # A second connection can be served on another loop. Neither setting a
        # foreign Future nor waiting directly on its Task is safe across threads.
        async def dispatch():
            if active(request, rid) is not run:
                reject(404)
            return await handler(run, *args)

        if not owner.is_running():
            reject(409)
        return await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(dispatch(), owner))

    def pending(run, kind, identifier):
        if (
            run["state"] != kind
            or run["wait"].done()
            or run["pending_event"]["requestId"] != identifier
        ):
            reject()

    @router.post("/runs/{rid}/files", responses={200: {"model": output.AssistantAccepted}}, openapi_extra=policy("direct"))
    async def attach_files(request: Request, rid: str, body: Attach):
        return await on_run(request, rid, attach, request, body)

    async def attach(run, request, body):
        pending(run, "files", body.requestId)
        if session_hash(request) != run["session_hash"]:
            reject(403)
        run["check_destination"]()
        purpose = run["pending_event"]["purpose"]
        require_upload_access(request, run["project"], [purpose])
        handles = list(dict.fromkeys(body.handles))

        def bind_uploads(db):
            for h in handles:
                if db.execute("""UPDATE uploads SET run_id=? WHERE id=? AND actor=? AND session_hash=?
                              AND purpose=? AND expires>? AND run_id IS NULL AND (project IS NULL OR project=?)""",
                              (run["id"],h,run["actor"],run["session_hash"],purpose,time.time(),run["project"])).rowcount != 1:
                    reject(404)

        message = ("사용자가 사진과 이름표 자료를 첨부했습니다." if purpose == "import_labels"
                   else "사용자가 사진을 첨부했습니다.")
        rt.event(run, "attached", message, count=len(handles), before_commit=bind_uploads)
        run["handles"].update(dict.fromkeys(handles,purpose))
        run["wait"].set_result(handles)
        return {"accepted":True}

    @router.post("/runs/{rid}/answer", responses={200: {"model": output.AssistantAccepted}}, openapi_extra=policy("direct"))
    async def answer(request: Request, rid: str, body: Reply):
        return await on_run(request, rid, record_answer, body)

    async def record_answer(run, body):
        pending(run, "question", body.requestId)
        run["check_destination"]()
        answer = clean(body.answer, run["cfg"]["allow_filenames"])
        rt.event(run, "answer", "사용자가 답변했습니다.", answer=answer)
        # Keep only answers supplied through the user's session. A provider question is never an opt-in.
        run.setdefault("user_answers", []).append(answer)
        run["intent"] = intent.after_answer(run.get("intent"), answer)
        run["wait"].set_result(answer)
        return {"accepted": True}

    @router.post("/runs/{rid}/approval", responses={200: {"model": output.AssistantApproval}}, openapi_extra=policy("direct"))
    async def approve(request: Request, rid: str, body: Decision):
        return await on_run(request, rid, record_decision, body, session_hash(request))

    async def expire_approval(run):
        if run["state"] == "approval" and not run["wait"].done():
            run["wait"].set_exception(HTTPException(401))
            await asyncio.wait({run["task"]})

    async def record_decision(run, body, session):
        pending(run, "approval", body.requestId)
        if not run["session_alive"]():
            await expire_approval(run)
            reject(409)
        event = run["pending_event"]

        def verify(db):
            delivery = run.get("pending_delivery")
            if not delivery:
                reject(409, approval_delivery.NOT_SHOWN)
            delivery.authorize(db, run, session)

        if body.approve:
            run["check_destination"]()
        grant = uuid4().hex if body.approve else None
        # Never wake the executor or issue a grant until this exact decision is durable.
        rt.event(
            run,
            "decision",
            "작업을 승인했습니다." if body.approve else "작업을 거절했습니다.",
            requestId=body.requestId,
            approved=body.approve,
            before_commit=verify if body.approve else None,
        )
        run["grant"] = (grant, event["digest"]) if body.approve else None
        run["approval_visible_ms"] = body.visibleMs
        run["wait"].set_result(grant)
        if grant and event.get("tool") == "delete_project":
            # The approver may immediately lose access to the project and its history.
            # Return only the verified outcome of this grant. A disconnect must not cancel the task.
            await asyncio.wait({run["task"]})
            if receipt := run.get("removal_receipt"):
                return {"accepted": True, "removal": receipt}
        return {"accepted": True}

    @router.post("/runs/{rid}/cancel", responses={200: {"model": output.AssistantAccepted}}, openapi_extra=policy("direct"))
    async def cancel(request: Request, rid: str):
        return await on_run(request, rid, stop)

    async def stop(run):
        run["task"].cancel()
        return {"accepted": True}

    from fastapi import Depends
    from backend.api.v2.access import enforce
    app.include_router(router, dependencies=[Depends(enforce)])
