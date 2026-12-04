import asyncio
import hashlib
import json
import os
import re
import time
from typing import Literal
from uuid import uuid4

import httpx
from backend.member_allowances import charge, local_slot
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field, SecretStr

from .catalogue import policy
from . import responses as output
from .provider import KEY_ENV, MODELS, OpenAIProvider
from .runtime import DEFAULT, Runtime, reject
from .subscription.connections import Connections


class Start(BaseModel):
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
    approve: bool


class Settings(BaseModel):
    key: SecretStr | None = None
    model: Literal["gpt-4.1-mini", "gpt-4.1"] = MODELS[0]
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


def install(app, core, data, origin):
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
        except HTTPException:
            return False
        return visible(selected, actor(request))

    def install_visibility(db, request):
        from functools import lru_cache
        db.create_function("project_visible", 1, lru_cache(maxsize=256)(lambda pid: can_read(request, pid)))

    @router.get("/subscription", responses={200: {"model": output.SubscriptionStatusResponse}}, openapi_extra=policy("direct"))
    async def subscription_status(request: Request):
        return rt.connections.status(actor(request)["id"])

    @router.post("/subscription/login", responses={200: {"model": output.SubscriptionLoginResponse}}, openapi_extra=policy("direct"))
    async def subscription_login(request: Request):
        from fastapi.responses import JSONResponse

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

    @router.get("/status", responses={200: {"model": output.AssistantAvailability}}, openapi_extra=policy("direct"))
    async def availability(request: Request):
        user = actor(request)
        cfg, key = rt.config()
        provider = None
        if rt.connections.enabled() and rt.connections.account(user["id"]):
            provider = "subscription"
        elif key or os.environ.get(KEY_ENV):
            provider = "openai"
        return dict(configured=provider is not None, provider=provider,
                    model=cfg["model"] if provider == "openai" else None)

    @router.post("/settings/test", responses={200: {"model": output.AssistantConnectionTest}}, openapi_extra=policy("direct", role="admin"))
    async def test_connection(request: Request):
        cfg, key = rt.config()
        key = key or os.environ.get(KEY_ENV)
        if not key:
            reject(503)
        try:
            provider = OpenAIProvider(key, cfg["model"])
            answer, usage = await provider.probe()
        except (httpx.HTTPError, KeyError, ValueError, IndexError):
            raise HTTPException(502, "공급자 응답을 확인할 수 없습니다.") from None
        return dict(provider="openai", model=cfg["model"], answer=answer, tokens=usage)

    @router.get("/usage", responses={200: {"model": output.AssistantUsageResponse}}, openapi_extra=policy("direct"))
    async def usage(request: Request, limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)):
        user = actor(request)
        scope = None if user["administrator"] else user["id"]
        with rt.db() as db:
            install_visibility(db, request)
            rows = db.execute("""
                WITH totals AS (
                    SELECT r.id,r.actor,r.project,COALESCE(MAX(json_extract(e.event,'$.usage')),0) AS tokens
                    FROM runs r LEFT JOIN events e ON e.run_id=r.id WHERE (? IS NULL OR r.actor=?) GROUP BY r.id)
                SELECT actor,project,count(*),sum(tokens) FROM totals WHERE project_visible(project) GROUP BY actor,project
                ORDER BY actor,project LIMIT ? OFFSET ?
            """,(scope,scope,limit,offset)).fetchall()
        by_user, by_project = {}, {}
        for u,p,n,t in rows:
            for totals,identifier in ((by_user,u),(by_project,p)):
                summary = totals.setdefault(identifier,dict(runs=0,tokens=0))
                summary["runs"] += n
                summary["tokens"] += t
        return dict(items=[dict(user=u,project=p,runs=n,tokens=t) for u,p,n,t in rows],
                    byUser=[dict(user=k,**v) for k,v in by_user.items()],
                    byProject=[dict(project=k,**v) for k,v in by_project.items()])

    @router.get("/settings", responses={200: {"model": output.AssistantSettingsView}}, openapi_extra=policy("direct", role="admin"))
    async def read_settings(request: Request):
        cfg, key = rt.config()
        return dict(cfg, configured=bool(key or os.environ.get(KEY_ENV)), models=MODELS)

    @router.put("/settings", responses={200: {"model": output.AssistantSettingsResponse}}, openapi_extra=policy("direct", role="admin"))
    async def settings(body: Settings, request: Request):
        cfg = body.model_dump(exclude={"key"})
        with rt.db() as db:
            db.execute(
                "INSERT INTO settings VALUES(1,?,?) ON CONFLICT(id) DO UPDATE SET config=excluded.config, secret=COALESCE(excluded.secret,settings.secret)",
                (
                    json.dumps(cfg),
                    body.key.get_secret_value() if body.key is not None else None,
                ),
            )
            db.commit()
        return cfg

    @router.delete("/settings/key", responses={200: {"model": output.AssistantConfigured}}, openapi_extra=policy("direct", role="admin"))
    async def delete_settings_key(request: Request):
        with rt.db() as db:
            db.execute("UPDATE settings SET secret=NULL WHERE id=1")
            db.commit()
        return {"configured": bool(os.environ.get(KEY_ENV))}

    @router.post("/uploads", responses={200: {"model": output.AssistantUpload}}, openapi_extra=policy("direct"))
    async def upload(
        request: Request,
        purpose: Literal["import_photos", "predict", "inspect_uploaded", "import_labels", "crop"],
        project: str | None = None,
    ):
        user = actor(request)
        if not can_read(request, project):
            reject(404)
        mime = request.headers.get("content-type", "")
        if not mime.startswith("multipart/form-data;") or len(mime) > 300:
            reject(415)
        handle = uuid4().hex
        content = await request.body()
        if not user["administrator"]:
            async with request.form(max_files=5000,max_fields=5010) as form:
                files = [v for _, v in form.multi_items() if hasattr(v, "filename")]
                if not files:
                    reject(422)
                charge(request, files, payload_bytes=len(content))
        with rt.db() as db:
            db.execute("DELETE FROM uploads WHERE expires<=?", (time.time(),))
            db.execute(
                "INSERT INTO uploads(id,actor,project,purpose,mime,expires,content,session_hash) VALUES(?,?,?,?,?,?,?,?)",
                (
                    handle,
                    user["id"],
                    project,
                    purpose,
                    mime,
                    time.time() + 3600,
                    content,
                    session_hash(request),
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
        cfg, key = rt.config()
        provider = rt.provider or rt.connections.select(user["id"])
        if not provider:
            if not (key or os.environ.get(KEY_ENV)):
                raise HTTPException(
                    503,
                    "도우미가 연결되지 않았습니다. 개인 구독을 연결하거나 관리자에게 회사 API 키 설정을 요청하십시오.",
                )
            provider = OpenAIProvider(key or os.environ[KEY_ENV], cfg["model"])
        message = clean(body.message, cfg["allow_filenames"])
        with rt.db() as db:
            db.execute("BEGIN IMMEDIATE")
            handles = {}
            for h in body.handles:
                row = db.execute(
                    "SELECT purpose FROM uploads WHERE id=? AND actor=? AND session_hash=? AND expires>? AND (project IS NULL OR project=?)",
                    (h, user["id"], session_hash(request), time.time(), body.project),
                ).fetchone()
                if not row:
                    reject(404)
                handles[h] = row[0]
            # An unscoped upload may travel with a new project only once.
            run_id = uuid4().hex
            for h in handles:
                if (
                    db.execute(
                        "UPDATE uploads SET run_id=? WHERE id=? AND run_id IS NULL",
                        (run_id, h),
                    ).rowcount
                    != 1
                ):
                    reject(409)
            db.commit()
        headers = {
            "Cookie": "__Host-mv-session=" + request.state.account_session_token,
            "Origin": origin,
            "X-CSRF-Token": request.headers["x-csrf-token"],
        }
        client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url=origin, headers=headers
        )
        run = dict(
            id=run_id,
            session_hash=session_hash(request),
            actor=user["id"],
            admin=user["administrator"],
            client=client,
            provider=provider,
            cfg=cfg,
            handles=handles,
            project=body.project,
            message=message,
            history=[],
            labels={},
            state="running",
            usage=0,
        )
        rt.event(run, "plan", "요청을 확인하고 필요한 작업을 순서대로 진행합니다.")
        rt.tasks[run["id"]] = run
        run["task"] = asyncio.create_task(rt.loop(run))
        return {"id": run["id"]}

    @router.get("/runs", responses={200: {"model": list[output.AssistantRun]}}, openapi_extra=policy("direct"))
    async def past(request: Request, project: str | None = None, limit: int = Query(100, ge=1, le=500),
                   offset: int = Query(0, ge=0)):
        if not can_read(request, project):
            reject(404)
        with rt.db() as db:
            install_visibility(db, request)
            rows = db.execute(
                "SELECT id,project,state FROM runs WHERE actor=? AND (? IS NULL OR project=?) AND project_visible(project) ORDER BY rowid DESC LIMIT ? OFFSET ?",
                (actor(request)["id"], project, project, limit, offset),
            ).fetchall()
        return [dict(id=i, project=p, state=s) for i, p, s in rows]

    @router.get("/runs/{rid}/events", responses={200: {"model": output.AssistantEvents}}, openapi_extra=policy("direct"))
    async def events(request: Request, rid: str, after: int = 0):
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
        return dict(
            project=row[0],
            state=row[1],
            message=row[2],
            events=[json.loads(e) for _, e in rows],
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

    def pending(request, rid, kind, identifier):
        run = active(request, rid)
        if (
            run["state"] != kind
            or run["wait"].done()
            or run["pending_event"]["requestId"] != identifier
        ):
            reject()
        return run

    @router.post("/runs/{rid}/files", responses={200: {"model": output.AssistantAccepted}}, openapi_extra=policy("direct"))
    async def attach_files(request: Request, rid: str, body: Attach):
        run = pending(request,rid,"files",body.requestId)
        if session_hash(request) != run["session_hash"]:
            reject(403)
        purpose = run["pending_event"]["purpose"]
        handles = list(dict.fromkeys(body.handles))
        with rt.db() as db:
            db.execute("BEGIN IMMEDIATE")
            for h in handles:
                if db.execute("""UPDATE uploads SET run_id=? WHERE id=? AND actor=? AND session_hash=?
                              AND purpose=? AND expires>? AND run_id IS NULL AND (project IS NULL OR project=?)""",
                              (rid,h,run["actor"],run["session_hash"],purpose,time.time(),run["project"])).rowcount != 1:
                    reject(404)
            db.commit()
        run["handles"].update(dict.fromkeys(handles,purpose))
        run["wait"].set_result(handles)
        rt.event(run,"attached","사용자가 사진을 첨부했습니다.",count=len(handles))
        return {"accepted":True}

    @router.post("/runs/{rid}/answer", responses={200: {"model": output.AssistantAccepted}}, openapi_extra=policy("direct"))
    async def answer(request: Request, rid: str, body: Reply):
        run = pending(request, rid, "question", body.requestId)
        answer = clean(body.answer, run["cfg"]["allow_filenames"])
        run["wait"].set_result(answer)
        rt.event(run, "answer", "사용자가 답변했습니다.", answer=answer)
        return {"accepted": True}

    @router.post("/runs/{rid}/approval", responses={200: {"model": output.AssistantAccepted}}, openapi_extra=policy("direct"))
    async def approve(request: Request, rid: str, body: Decision):
        run = pending(request, rid, "approval", body.requestId)
        event = run["pending_event"]
        grant = uuid4().hex if body.approve else None
        run["grant"] = (grant, event["digest"]) if body.approve else None
        run["wait"].set_result(grant)
        rt.event(
            run,
            "decision",
            "작업을 승인했습니다." if body.approve else "작업을 거절했습니다.",
            requestId=body.requestId,
            approved=body.approve,
        )
        return {"accepted": True}

    @router.post("/runs/{rid}/cancel", responses={200: {"model": output.AssistantAccepted}}, openapi_extra=policy("direct"))
    async def cancel(request: Request, rid: str):
        run = active(request, rid)
        run["task"].cancel()
        return {"accepted": True}

    from fastapi import Depends
    from backend.api.v2.access import enforce
    app.include_router(router, dependencies=[Depends(enforce)])
