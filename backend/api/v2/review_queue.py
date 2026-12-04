"""Review assignments derived from the current photo and inspection records."""
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import sqlite3
from itertools import groupby, islice
from typing import Literal

from .paging import Limit, Offset
from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from backend.assistant.catalogue import policy
from . import access, decision_records, display_names, inspection, photo_pages, prelabel, review_claims, routes, store
from .errors import ApiV2Error

router = APIRouter(prefix="/projects/{project_id}/review")
KINDS = {"photo":"label", "proposal":"label", "inspection":"inspect", "blocked":"inspect",
         "expert":"manage", "line":"inspect"}


class ClaimView(BaseModel):
    claimedBy: str | None
    claimedAt: datetime | None
    claimExpiresAt: datetime | None


class ReviewItem(ClaimView):
    id: str
    kind: Literal["line", "photo", "proposal", "inspection", "blocked", "expert", "second"]
    photoId: str | None = None
    photoName: str | None = None
    originalUrl: str | None = None
    revision: int | None = None
    runDisplayName: str | None = None
    jobId: str | None = None
    run: str | None = None
    source: Literal["photo", "inspection"] | None = None
    firstReviewer: str | None = None
    decision: str | None = None
    reason: str | None = None
    defectScore: float | None = None
    flaggedBy: str | None = None
    at: str | None = None


class ReviewQueueView(BaseModel):
    items: list[ReviewItem]
    counts: dict[str, int]


class ReviewActionView(ClaimView):
    item: str


class Settings(BaseModel):
    secondCheckPercent: int = Field(ge=0, le=100)


class FieldSettings(BaseModel):
    fieldAuditPercent: int = Field(ge=1, le=100)
    goodOnlyStartingMode: Literal["pass_while_unverified", "hold_until_verified"]


class ReviewSettingsView(Settings):
    missRateTarget: float | None = None
    validationPolicy: dict | None = None


class Action(BaseModel):
    item: str = Field(max_length=256)
    action: Literal["claim","release","resolve","agree","disagree","takeover"]
    note: str = Field(default="", max_length=1000)


class Flag(BaseModel):
    photoId: str
    reason: str = Field(min_length=1, max_length=1000)


def now():
    return datetime.now(timezone.utc).isoformat()


def identity(request):
    return getattr(request.state,"team_actor",{}).get("username","process-token")


def entries(project, state, request, *, photos=None):
    actor = identity(request)
    role = access.role(state, getattr(request.state,"team_actor",None))
    percent = state.get("secondCheckPercent",0)
    def row(kind, identifier, **fields):
        return dict(id=f"{kind}/{identifier}",kind=kind,**fields)
    def second(kind, identifier, first, value, revision, **fields):
        if not first or first == actor or not percent:
            return
        key = f"{kind}/{identifier}/{revision}"
        if int(hashlib.sha256(key.encode()).hexdigest(),16) % 100 >= percent:
            return
        item = row("second",key,firstReviewer=first,decision=value,source=kind,**fields)
        if item["id"] not in state.get("reviewResults",{}):
            yield item
    run_names = {}
    def inspections():
        with decision_records.connection(store.v2_dir(project)) as db:
            # Earlier ledger rows only recorded scores while automatic pass was held.
            # Recover their ranking from the original result and frozen run policy.
            db.execute("CREATE TEMP TABLE legacy_ranks(id TEXT PRIMARY KEY, run TEXT, pid INTEGER, score REAL)")
            legacy = db.execute("""SELECT id FROM mes.decisions WHERE json_extract(body,'$.source') IN ('run','watch')
                                   AND json_extract(body,'$.rowId') IS NULL
                                   AND (json_extract(body,'$.verdict')='재검' OR json_array_length(body,'$.overrideHistory')>0)
                                   ORDER BY id""")
            for run_id, members in groupby((record[0] for record in legacy), key=lambda did: did.rsplit("-", 1)[0]):
                root = inspection.home(project) / run_id
                path = root / "run.sqlite"
                if not path.is_file() or root.is_symlink() or path.is_symlink():
                    continue
                with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as old:
                    spec = json.loads(old.execute("SELECT spec FROM run").fetchone()[0])
                    for did in members:
                        pid = int(did.rsplit("-", 1)[1])
                        saved = old.execute("SELECT result FROM photos WHERE id=?", (pid,)).fetchone()
                        score = inspection.defect_score(json.loads(saved[0]), spec) if saved and saved[0] else None
                        db.execute("INSERT INTO legacy_ranks VALUES(?,?,?,?)", (did, run_id, pid, score))
            for (body,) in db.execute("""select body from mes.decisions where json_extract(body,'$.source')='api'
                                      and json_extract(body,'$.fieldImageAvailable')=1
                                      and json_extract(body,'$.verdict')='재검' order by at,id"""):
                d = json.loads(body)
                did = d["decisionId"]
                yield row("line", did, photoName=d["name"], revision=len(d["overrideHistory"]),
                          originalUrl=f"/api/v2/projects/{project['id']}/line-decisions/{did}/photo")
            records = db.execute("""SELECT body, CASE WHEN l.id IS NULL THEN json_extract(body,'$.defectScore')
                                                     ELSE l.score END AS score
                FROM mes.decisions d LEFT JOIN legacy_ranks l ON d.id=l.id
                WHERE json_extract(body,'$.source') != 'api' AND (json_extract(body,'$.verdict')='재검'
                      OR json_array_length(body,'$.overrideHistory')>0)
                ORDER BY score DESC NULLS FIRST, coalesce(l.run,json_extract(body,'$.runId')),
                         coalesce(l.pid,json_extract(body,'$.rowId')), d.id""")
            for body, score in records:
                d=json.loads(body)
                if d["source"] == "api":
                    continue
                did=d["decisionId"]
                run,pid=did.rsplit("-",1)
                root = inspection.home(project) / run
                if not (root / pid).is_file() or not (d["verdict"] == "재검" or d["overrideHistory"]):
                    continue
                if run not in run_names:
                    path = root / "run.sqlite"
                    run_names[run] = None
                    if path.is_file() and not (root.is_symlink() or path.is_symlink()):
                        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as run_db:
                            spec = json.loads(run_db.execute("select spec from run").fetchone()[0])
                        run_names[run] = spec.get("displayName") or display_names.run_name(spec)
                fields = dict(run=run, runDisplayName=run_names[run], photoId=pid, photoName=d.get("name"),
                              defectScore=score)
                if d["verdict"] == "재검":
                    yield row("blocked" if "changed_evidence" in d["reasons"] else "inspection", did, **fields)
                else:
                    event=d["overrideHistory"][-1]
                    yield from second("inspection", did, event["actor"], event["decision"], event["revision"], **fields)
    def pending():
        yield from inspections()
        for pid,p in (state["photos"].items() if photos is None else photos):
            reviewed = p.get("reviewed") if "reviewed" in p else bool(p.get("label"))
            fields = dict(photoId=pid, photoName=p.get("file"))
            if not reviewed or p.get("pendingLabel"):
                yield row("photo", pid, **fields)
            else:
                yield from second("photo",pid,p.get("reviewedBy"),p.get("label") or "confirmed",p.get("revision",0), **fields)
            if pid in state.get("expertFlags",{}):
                yield row("expert", pid, **fields, **state["expertFlags"][pid])
        with prelabel.connection(project) as db:
            for pid, name in db.execute("""select distinct b.photo, json_extract(p.body, '$.file')
                                           from prelabel_batches b join photos p on p.id=b.photo"""):
                batches = prelabel.batches_for(db,pid)
                if batches and not batches[0].get("confirmedAt"):
                    yield row("proposal", pid, photoId=pid, photoName=name, jobId=batches[0]["jobId"])
    observed_at = review_claims.utc_now()
    for item in pending():
        category = KINDS[item.get("source",item["kind"])]
        if role == "admin" or role in access.ALLOWED[category]:
            yield {**item, **review_claims.claim_fields(
                review_claims.active_claim(state, item["id"], observed_at))}


@router.get("", response_model=ReviewQueueView, response_model_exclude_unset=True,
            openapi_extra=policy("read"))
def review_queue(project_id:str, request:Request, limit: Limit = 100, offset: Offset = 0,
                 includeClaimed: bool = False) -> dict:
    project=routes._project(request)
    with photo_pages.connection(project) as db:
        state, _ = photo_pages.metadata(db)
        if includeClaimed and access.role(state, getattr(request.state, "team_actor", None)) not in ("admin", "manager"):
            raise ApiV2Error(403, "forbidden", "다른 사람이 맡은 항목은 담당자만 조회할 수 있습니다.")
        photos = ((pid, json.loads(body)) for pid, body in db.execute("select id,body from photos order by rowid"))
        available = (r for r in entries(project, state, request, photos=photos)
                     if includeClaimed or r["claimedBy"] in (None,identity(request)))
        items = list(islice(available, offset, offset + limit))
    return dict(items=items,counts=dict(Counter(r["kind"] for r in items)))


@router.get("/settings", response_model_exclude_none=True, openapi_extra=policy("read"))
def get_review_settings(project_id: str, request: Request) -> ReviewSettingsView:
    project = routes._project(request)
    state = store.read_state(project)
    facts = routes._roles(project, state) if project["task"] in ("anomaly","classification") else {}
    return ReviewSettingsView(secondCheckPercent=state.get("secondCheckPercent", 0),
                              missRateTarget=facts.get("missRateTarget") if facts.get("validationPolicy") else None,
                              validationPolicy=facts.get("validationPolicy"))


@router.put("/settings",openapi_extra=policy("write",Settings))
def review_settings(project_id:str,request:Request,body:Settings) -> Settings:
    with store.transaction(routes._project(request)) as state:
        if access.role(state, getattr(request.state, "team_actor", None)) not in ("admin", "manager"):
            raise ApiV2Error(403, "forbidden", "관리 담당자만 표본 비율을 변경할 수 있습니다.")
        access.audit(state, request, "second_check_percent", previous=state.get("secondCheckPercent", 0),
                     current=body.secondCheckPercent)
        state.update(body.model_dump())
    return body


@router.get("/field-settings", openapi_extra=policy("read"))
def get_field_settings(project_id: str, request: Request) -> FieldSettings:
    from . import field_evidence
    state, _ = store.metadata(routes._project(request))
    return FieldSettings(fieldAuditPercent=state.get("fieldAuditPercent", field_evidence.DEFAULT_AUDIT_PERCENT),
                         goodOnlyStartingMode=state.get("goodOnlyStartingMode", field_evidence.DEFAULT_GOOD_ONLY_MODE))


@router.put("/field-settings", openapi_extra=policy("write", FieldSettings))
def field_settings(project_id: str, request: Request, body: FieldSettings) -> FieldSettings:
    with store.transaction(routes._project(request)) as state:
        if access.role(state, getattr(request.state, "team_actor", None)) not in ("admin", "manager"):
            raise ApiV2Error(403, "forbidden", "관리 담당자만 자동 합격 기준을 변경할 수 있습니다.")
        access.audit(state, request, "field_settings", previous={k:state.get(k) for k in body.model_fields_set},
                     current=body.model_dump())
        state.update(body.model_dump())
    return body


@router.post("/flag",openapi_extra=policy("write",Flag))
def flag_expert(project_id:str, request:Request, body:Flag) -> dict:
    project=routes._project(request)
    with store.transaction(project) as state:
        routes._photo(project,state,body.photoId)
        flag=dict(reason=body.reason,flaggedBy=identity(request),at=now())
        state.setdefault("expertFlags",{})[body.photoId]=flag
    return flag


@router.get("/disagreements",openapi_extra=policy("read"))
def disagreements(project_id:str, request:Request, limit: Limit = 100, offset: Offset = 0) -> dict:
    with photo_pages.connection(routes._project(request)) as db:
        rows = db.execute("""select r.value from meta, json_each(meta.body,'$.reviewResults') r
                           where json_extract(r.value,'$.action')='disagree' limit ? offset ?""", (limit, offset))
        return {"items": [json.loads(body) for (body,) in rows]}


@router.post("/actions", response_model=ReviewActionView, openapi_extra=policy("write", Action))
def review_action(project_id:str,request:Request,body:Action) -> dict:
    project=routes._project(request)
    user=identity(request)
    with store.transaction(project) as state:
        claims=state.setdefault("reviewClaims",{})
        at = review_claims.utc_now()
        claim = review_claims.active_claim(state, body.item, at)
        owner = claim.get("owner")
        takeover = body.action == "takeover"
        if takeover and access.role(state, getattr(request.state, "team_actor", None)) not in ("admin", "manager"):
            raise ApiV2Error(403, "forbidden", "담당자만 맡은 사람을 변경할 수 있습니다.")
        release = body.action == "release"
        if release and owner and owner != user:
            if access.role(state, getattr(request.state, "team_actor", None)) not in ("admin", "manager"):
                raise ApiV2Error(403, "claim_release_forbidden", "담당자만 다른 사람의 검토 배정을 해제할 수 있습니다.")
            access.audit(state, request, "review_release", item=body.item, previousOwner=owner,
                         previousClaimedAt=claim["at"], note=body.note)
        if not (takeover or release) and owner and owner!=user:
            raise ApiV2Error(409,"claimed","다른 사람이 검토 중입니다.")
        if release and owner:
            del claims[body.item]
        else:
            row=next((r for r in entries(project,state,request) if r["id"]==body.item),None)
            if not row:
                raise ApiV2Error(404,"not_found","검토 항목을 찾을 수 없습니다.")
            if takeover:
                if owner in (None, user):
                    raise ApiV2Error(409, "invalid_review", "다른 사람이 맡은 항목을 선택하십시오.")
                access.audit(state, request, "review_takeover", item=body.item,
                             previousOwner=owner, previousClaimedAt=claim["at"], note=body.note)
                claims[body.item] = {"owner": user, "at": at.isoformat()}
            elif body.action=="claim":
                claims[body.item] = claim or {"owner": user, "at": at.isoformat()}
            elif owner==user and ((row["kind"]=="second" and body.action in ("agree","disagree"))
                                    or (row["kind"]=="expert" and body.action=="resolve")):
                if row["kind"] == "second" and row.get("source") == "inspection" and body.action == "disagree":
                    run, pid = row["run"], int(row["photoId"])
                    did = f"{run}-{pid}"
                    with decision_records.connection(store.v2_dir(project)) as db:
                        saved = db.execute("select body from mes.decisions where id=?", (did,)).fetchone()
                    if saved and json.loads(saved[0]).get("fieldAssignment"):
                        inspection.change_decision(request, project_id, run, pid, None,
                                                   int(body.item.rsplit("/", 1)[1]), None, override=True)
                state.setdefault("reviewResults",{})[body.item]={**row,**body.model_dump(),"who":user,"at":now()}
                if row["kind"]=="expert":
                    del state["expertFlags"][row["photoId"]]
                del claims[body.item]
            else:
                raise ApiV2Error(409,"invalid_review","항목을 맡고 해당 검토 작업을 선택하십시오.")
    return {"item": body.item, **review_claims.claim_fields(claims.get(body.item, {}))}
