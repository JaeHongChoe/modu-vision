"""Project decision ledger and transactional webhook outbox."""
from contextlib import closing, contextmanager
import csv
from datetime import date, datetime, time as midnight, timezone
import hashlib
import hmac
import io
import json
import logging
import re
from pathlib import Path
import secrets
import sqlite3
import threading
import time
from typing import Literal

from fastapi import APIRouter, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, HttpUrl
from urllib3.exceptions import HTTPError, TimeoutError as TransportTimeout

from backend.assistant.catalogue import policy
from backend import webhook_transport
from . import field_evidence, routes, store
from .errors import ApiV2Error
from .decision_reasons import DecisionReason, reason_details
from .display_names import model_reference

router = APIRouter(prefix="/projects/{project_id}")
FILE = "line-decisions.sqlite"


def attach(db, directory):
    if any(row[1] == "mes" for row in db.execute("pragma database_list")):
        return
    db.execute("attach database ? as mes", (str(directory / FILE),))
    db.execute("create table if not exists mes.decisions(id text primary key, at text, body text)")
    db.execute("create index if not exists mes.decision_time on decisions(at,id)")
    field_evidence.schema(db)
    db.execute("create table if not exists mes.drift_dirty(day text,model text,primary key(day,model))")
    db.execute("create table if not exists mes.drift_sent(day text,model text,metric text,primary key(day,model,metric))")
    db.execute("create table if not exists mes.hook_actor(id integer primary key, actor text)")
    db.execute("create table if not exists mes.hook(id integer primary key, url text, secret text)")
    db.execute("""create table if not exists mes.outbox(id integer primary key autoincrement,
               body text, attempts integer default 0, due real default 0)""")
    db.execute("""create table if not exists mes.delivery_attempts(
               id integer primary key, outbox_id integer, at text, attempt integer,
               http_status integer, error text)""")


@contextmanager
def connection(directory):
    with closing(sqlite3.connect(":memory:", timeout=15)) as db, db:
        attach(db, directory)
        yield db


def save(db, item, *, field_state=None):
    if item.get("modelId"):
        db.execute("insert or ignore into mes.drift_dirty select ?,? where exists(select 1 from mes.hook)",
                   (item["time"][:10],item["modelId"]))
    previous = {}
    if item.get("fieldAssignment"):
        old = db.execute("select body from mes.decisions where id=?", (item["decisionId"],)).fetchone()
        previous = json.loads(old[0]) if old else {}
        for key in ("fieldOpenedAt", "fieldReviewPolicy"):
            if key in previous:
                item[key] = previous[key]
        if field_state is not None:
            item["fieldReviewPolicy"] = field_evidence.current_controls(item["fieldAssignment"]["config"], field_state)
    item["reasonDetails"] = reason_details(item.get("reasons", []))
    body = json.dumps(item, ensure_ascii=False, allow_nan=False)
    db.execute("insert or replace into mes.decisions values(?,?,?)", (item["decisionId"],item["time"],body))
    db.execute("insert into mes.outbox(body) select ? where exists(select 1 from mes.hook)", (body,))
    if item.get("fieldAssignment"):
        field_evidence.refresh(db, item, previous)


def inspection_reason(item, details):
    if details.get("needsReview"):
        return "changed_evidence"
    if item.get("decision") is not None:
        return "operator_decision"
    return item.get("reason") or item.get("processingError")


def begin_run_write(db, root):
    """Reserve both databases before reading either side of a decision update."""
    attach(db, root.parent.parent)
    db.execute("begin immediate")


def run_record(db, root, project_id, spec, pid, data=None, *, field_state=None):
    from . import inspection as runs
    attach(db, root.parent.parent)
    item = runs.photo(db, pid)
    details = runs.carry.read(db, pid) or {}
    decision = item.get("decision") or item.get("verdict")
    reasons = [inspection_reason(item, details) or decision or "no_verdict"]
    if details.get("needsReview"):
        decision = "REVIEW"
    did = f"{root.name}-{pid}"
    old = db.execute("select body from mes.decisions where id=?", (did,)).fetchone()
    previous = json.loads(old[0]) if old else {}
    digest = previous.get("photoHash")
    if data is not None:
        digest = hashlib.sha256(data).hexdigest()
    elif not digest and (root / str(pid)).is_file():
        with (root / str(pid)).open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
    history = []
    if db.execute("select 1 from sqlite_master where name='decisions'").fetchone():
        history = [dict(row) for row in db.execute("select * from main.decisions where pid=? order by revision",(pid,))]
    facts = spec.get("policy") or {}
    options = spec.get("watch")
    from .drift import measurement
    suspicion = runs.defect_score(item, spec)
    save(db, dict(fieldAssignment=item.get("fieldAssignment"), runId=root.name, rowId=pid, defectScore=suspicion, modelVerdict=item.get("verdict"), humanVerdict=item.get("decision"),
                  score=item.get("confidence",item.get("score")), inputStats=measurement(data) if data else previous.get("inputStats"), **{k:item[k] for k in ("alignment","upright") if k in item},decisionId=did,time=previous.get("time") or datetime.now(timezone.utc).isoformat(),
                  project=project_id,source="watch" if options else "run", modelId=spec["modelId"],
                  modelVersion=facts.get("modelCreatedAt"),modelDisplayName=spec.get("modelDisplayName"),policy=facts,policyVersion=runs.carry.digest(facts),
                  photoHash=digest,name=item["name"],verdict=runs.LABEL.get(decision,"재검"),reasons=reasons,
                  regions=item.get("boxes") or item.get("regions") or item.get("candidates") or [],
                  overrideHistory=history, regionDecisions=details.get("regions",[]),
                  decisionSourceRun=details.get("sourceRun"),
                  carriedDecision=dict(sourceRun=details["sourceRun"], decision=item.get("decision"),
                                       reviewer=item.get("reviewer"), reviewedAt=item.get("reviewedAt"))
                  if details.get("sourceRun") and item.get("decision") else None,publication=options["publication"] if options else None,
                  discovery="scan" if options else None), field_state=field_state)


class CarriedDecision(BaseModel):
    """A person's earlier decision repeated on identical evidence; never new field evidence."""
    sourceRun: str
    decision: str
    reviewer: str | None
    reviewedAt: str | None


class DecisionRecord(BaseModel):
    decisionId: str
    fieldAssignment: dict | None = None
    time: str
    project: str
    source: Literal["api", "watch", "run"]
    modelId: str
    modelVersion: str | None
    modelDisplayName: str | None = None
    policy: dict | None
    policyVersion: str | None
    photoHash: str | None
    name: str
    verdict: str
    reasons: list[str]
    reasonDetails: list[DecisionReason] = []
    regions: list[dict]
    overrideHistory: list[dict]
    regionDecisions: list[dict] | None = None
    decisionSourceRun: str | None = None
    carriedDecision: CarriedDecision | None = None
    publication: str | None = None
    discovery: str | None = None
    alignment: dict | None = None
    upright: dict | None = None


class DecisionPage(BaseModel):
    items: list[DecisionRecord]
    nextCursor: str | None


def parse_bound(value):
    if value is None:
        return None
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            return datetime.combine(date.fromisoformat(value), midnight.min, timezone.utc)
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})", value):
            return datetime.fromisoformat(value).astimezone(timezone.utc)
    except (ValueError, OverflowError):
        pass
    raise ApiV2Error(422, "invalid_range", "YYYY-MM-DD 또는 시간대를 포함한 ISO 8601 시각을 입력하십시오.")


BOUND_FORMAT = "YYYY-MM-DD (UTC midnight) or ISO 8601 timestamp with time zone."


@router.get("/decisions", openapi_extra=policy("read"), responses={200: {
    "model": DecisionPage, "content": {"text/csv": {"schema": {"type": "string"}},
                                      "application/x-ndjson": {"schema": {"type": "string"}}}}})
def decisions(project_id: str, request: Request,
              start: str | None = Query(None, description=BOUND_FORMAT + " Inclusive."),
              end: str | None = Query(None, description=BOUND_FORMAT + " Exclusive."),
              after: str = "", limit: int = Query(default=100,ge=1,le=1000),
              format: Literal["json","csv","jsonl"] = "json"):
    project = routes._project(request)
    directory = store.v2_dir(project)
    lower, upper = parse_bound(start), parse_bound(end)
    if lower and upper and lower >= upper:
        raise ApiV2Error(422, "invalid_range", "종료 시각은 시작 시각보다 늦어야 합니다.")
    filters, args = [], []
    for operator, bound in ((">=", lower), ("<", upper)):
        if bound is not None:
            # Existing records may omit fractional seconds when exactly at midnight.
            value = bound.isoformat().replace("+00:00", "")
            filters.append("at " + operator + " ?")
            args.append(value)
    with connection(directory) as db:
        if after:
            cursor = db.execute("select at,id from mes.decisions where id=?",(after,)).fetchone()
            if not cursor:
                raise ApiV2Error(422,"invalid_cursor","결정 ID를 확인하십시오.")
            filters.append("(at,id) > (?,?)")
            args.extend(cursor)
        where = " where " + " and ".join(filters) if filters else ""
        rows = [json.loads(row[0]) for row in db.execute(
            "select body from mes.decisions" + where + " order by at,id limit ?", (*args,limit+1))]
    more = len(rows) > limit
    rows = rows[:limit]
    model_names = {}
    for row in rows:
        row["reasonDetails"] = reason_details(row.get("reasons", []))
        model_id = row["modelId"]
        if not row.get("modelDisplayName"):
            if model_id not in model_names:
                try:
                    model_names[model_id] = model_reference(project, model_id)
                except ApiV2Error:
                    model_names[model_id] = "학습 모델"
            row["modelDisplayName"] = model_names[model_id]
    cursor = rows[-1]["decisionId"] if more else None
    if format == "json":
        return dict(items=rows,nextCursor=cursor)
    headers = {"X-Next-Cursor":cursor or ""}
    if format == "jsonl":
        return Response("".join(json.dumps(row,ensure_ascii=False)+"\n" for row in rows),
                        media_type="application/x-ndjson", headers=headers)
    out = io.StringIO(newline="")
    columns = ("decisionId","time","project","source","modelId","modelVersion","policyVersion","policy",
               "photoHash","name","verdict","reasons","regions","overrideHistory","regionDecisions",
               "decisionSourceRun","publication","discovery","reasonDetails","modelDisplayName")
    writer = csv.writer(out)
    writer.writerow(columns)
    for row in rows:
        values = []
        for col in columns:
            val = row.get(col)
            if isinstance(val,(dict,list)):
                val = json.dumps(val,ensure_ascii=False)
            if isinstance(val,str) and val.startswith(("=","+","-","@","\t","\r")):
                val = "'"+val
            values.append(val)
        writer.writerow(values)
    return Response(out.getvalue().encode("utf-8-sig"), media_type="text/csv", headers=headers)


class Destination(BaseModel):
    url: HttpUrl | None


class WebhookConfigured(BaseModel):
    enabled: bool
    secret: str | None = None


class DeliveryAttempt(BaseModel):
    deliveryId: int
    attemptedAt: str
    attempt: int
    status: int | None
    error: str | None


class WebhookState(BaseModel):
    configuredBy: str | None = None
    enabled: bool
    url: str | None
    pendingCount: int
    attempts: list[DeliveryAttempt]


class DeliveryQueued(BaseModel):
    deliveryId: int


@router.get("/decision-webhook", openapi_extra=policy("read", role="admin"))
def webhook_state(project_id: str, request: Request) -> WebhookState:
    with connection(store.v2_dir(routes._project(request))) as db:
        db.execute("begin")
        hook = db.execute("select url from mes.hook").fetchone()
        actor = db.execute("select actor from mes.hook_actor").fetchone()
        pending = db.execute("select count(*) from mes.outbox").fetchone()[0]
        rows = db.execute("""select outbox_id,at,attempt,http_status,error
                             from mes.delivery_attempts order by id desc limit 20""").fetchall()
    return dict(enabled=bool(hook), configuredBy=actor[0] if hook and actor else None, url=hook[0] if hook and getattr(request.state,"team_actor",{"administrator":True})["administrator"] else None, pendingCount=pending,
                attempts=[dict(deliveryId=oid, attemptedAt=at, attempt=n, status=status, error=error)
                          for oid, at, n, status, error in rows])


@router.post("/decision-webhook/test", status_code=202, openapi_extra=policy("direct", role="admin"))
def test_webhook(project_id: str, request: Request) -> DeliveryQueued:
    payload = json.dumps(dict(type="test", project=project_id, time=datetime.now(timezone.utc).isoformat()))
    with connection(store.v2_dir(routes._project(request))) as db:
        cursor = db.execute("insert into mes.outbox(body) select ? where exists(select 1 from mes.hook)", (payload,))
        if not cursor.rowcount:
            raise ApiV2Error(409, "webhook_disabled", "통보 주소를 먼저 설정하십시오.")
        return {"deliveryId": cursor.lastrowid}


@router.put("/decision-webhook", response_model_exclude_unset=True, openapi_extra=policy("direct", role="admin"))
def configure(project_id: str, request: Request, body: Destination) -> WebhookConfigured:
    directory = store.v2_dir(routes._project(request))
    if body.url:
        try:
            webhook_transport.destination(str(body.url))
        except webhook_transport.DestinationError as exc:
            raise ApiV2Error(422, exc.code, str(exc)) from None
    with connection(directory) as db:
        # An assistant replacement preserves the existing signing key, and
        # binds the change to the destination shown in the approval.
        expected_url = request.headers.get("x-mv-webhook-previous")
        prior_key = None
        if expected_url is not None:
            db.execute("begin immediate")
            previous = db.execute("select url,secret from mes.hook").fetchone()
            if hashlib.sha256((previous[0] if previous else "").encode()).hexdigest() != expected_url:
                raise ApiV2Error(412, "stale_approval", "통보 주소가 바뀌었습니다. 변경할 주소를 다시 확인하십시오.")
            if body.url and previous is None:
                raise ApiV2Error(409, "webhook_disabled", "먼저 관리자 화면에서 통보 주소와 서명 키를 설정하십시오.")
            prior_key = previous[1] if previous else None
        db.execute("insert or replace into mes.hook_actor values(1,?)",(getattr(request.state,"team_actor",{}).get("username","process-token"),))
        db.execute("delete from mes.hook")
        db.execute("delete from mes.outbox")
        db.execute("delete from mes.delivery_attempts")
        if body.url:
            token = prior_key or secrets.token_urlsafe(32)
            db.execute("insert into mes.hook values(1,?,?)",(str(body.url),token))
            return dict(enabled=True) if expected_url is not None else dict(enabled=True,secret=token)
    return dict(enabled=False)


def deliver(directory):
    with connection(directory) as db:
        row = db.execute("""select o.id,o.body,o.attempts,h.url,h.secret from mes.outbox o,
                         mes.hook h where o.due<=? order by o.id limit 1""",(time.time(),)).fetchone()
    if not row:
        return
    oid, body, attempts, url, secret = row
    payload = body.encode()
    sig = hmac.new(secret.encode(),payload,hashlib.sha256).hexdigest()
    timestamp = str(int(time.time()))
    delivery_id = str(oid)
    signed = timestamp.encode() + b"." + delivery_id.encode() + b"." + payload
    headers = {
        "Content-Type": "application/json", "X-Modu-Signature": sig,
        "X-Modu-Timestamp": timestamp, "X-Modu-Delivery-Id": delivery_id,
        "X-Modu-Signature-V2": hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest(),
    }
    status = None
    try:
        status = webhook_transport.post(url, payload, headers)
        error = None if 200 <= status < 300 else "http_error"
    except webhook_transport.DestinationError as exc:
        error = exc.code
    except TransportTimeout:
        error = "timeout"
    except (HTTPError, OSError):
        error = "request_failed"
    with connection(directory) as db:
        db.execute("begin immediate")
        if not db.execute("select 1 from mes.outbox where id=? and attempts=?", (oid, attempts)).fetchone():
            return
        db.execute("""insert into mes.delivery_attempts(outbox_id,at,attempt,http_status,error)
                      values(?,?,?,?,?)""",
                   (oid, datetime.now(timezone.utc).isoformat(), attempts + 1, status, error))
        db.execute("delete from mes.delivery_attempts where id <= (select max(id)-20 from mes.delivery_attempts)")
        if error is None:
            db.execute("delete from mes.outbox where id=?",(oid,))
        else:
            db.execute("update mes.outbox set attempts=attempts+1,due=? where id=?",
                       (time.time()+min(3600,2**min(attempts+1,12)),oid))


def dispatch(app):
    stop = app.state.inspection_shutdown
    def loop():
        while not stop.wait(.25):
            for file in Path(app.state.project_dir).glob("*/v2/" + FILE):
                try:
                    if not file.is_symlink() and not file.parent.parent.is_symlink():
                        from .drift import queue_alerts
                        try:
                            queue_alerts(file.parent)
                        except (OSError, sqlite3.Error, ValueError, KeyError):
                            logging.exception("Drift evidence unavailable")
                        deliver(file.parent)
                except (OSError,sqlite3.Error):
                    logging.exception("Decision delivery ledger unavailable")
    threading.Thread(target=loop,name="InspectionWebhook",daemon=True).start()
