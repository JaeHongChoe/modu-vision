"""Field decisions stay proposals until an operator confirms ground truth."""
import hashlib
import json
from pathlib import Path
import time

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from starlette.datastructures import UploadFile

from backend.assistant.catalogue import policy
from . import decision_records, evaluation_jobs, inspection, model_manifests, photo_pages, receiving, response_models, routes, store
from .errors import ApiV2Error

router = APIRouter(prefix="/projects/{project_id}/field")


class Send(BaseModel):
    decisionId: str
    flagged: bool = False


class Freeze(BaseModel):
    decisionIds: list[str] = Field(min_length=1,max_length=500)


class FieldEvent(BaseModel):
    run: str
    decisionId: str
    decision: str | None
    modelDecision: str | None
    reviewer: str | None
    reviewedAt: str | None
    sentBy: str
    flagged: bool
    sentAt: float | None = None


class FieldCandidate(BaseModel):
    photoId: str
    proposedLabel: str | None
    provenance: list[FieldEvent]


class FieldSummary(BaseModel):
    activeModelId: str | None
    since: float | None
    byDecision: dict[str, int]
    byAgreement: dict[str, int]
    byDecisionAgreement: dict[str, dict[str, int]] = Field(default_factory=dict)
    confirmed: int
    suggestRetraining: bool
    reasons: list[str]


class HoldoutSize(BaseModel):
    count: int


class FieldPrediction(BaseModel):
    decisionId: str
    truth: str
    predictions: dict[str, str | None]


class FieldComparison(BaseModel):
    activeModelId: str
    candidateId: str
    items: list[FieldPrediction]
    correct: dict[str, int]


def record(project, did):
    with decision_records.connection(store.v2_dir(project)) as db:
        row = db.execute("select body from mes.decisions where id=?", (did,)).fetchone()
    if not row:
        raise ApiV2Error(404,"unknown_decision","판정 기록을 찾을 수 없습니다.")
    d=json.loads(row[0])
    if d["source"] == "api":
        raise ApiV2Error(409,"original_unavailable","라인 API는 원본을 보관하지 않습니다.")
    run,pid=did.rsplit("-",1)
    root=inspection.receipt(project,run)
    with inspection.connection(root) as db:
        photo=inspection.photo(db,int(pid))
    file=root/str(int(pid))
    if not file.is_file() or file.is_symlink() or store.sha256_file(file)!=d["photoHash"]:
        raise ApiV2Error(409,"original_unavailable","기록과 일치하는 원본을 찾을 수 없습니다.")
    return d,photo,file


@router.post("/candidates",openapi_extra=policy("write",Send))
def send_candidate(project_id:str, request:Request, body:Send) -> FieldCandidate:
    project=routes._project(request)
    d,photo,file=record(project,body.decisionId)
    if not body.flagged and not (photo.get("reviewer") and photo.get("verdict") in ("NG","REVIEW")):
        raise ApiV2Error(409,"human_review_required","사람의 판정이나 검토 표시가 필요합니다.")
    proposed=photo.get("decision") or photo.get("verdict") or photo.get("prediction")
    actor=inspection.actor(request)
    event=dict(run=file.parent.name,decisionId=d["decisionId"],decision=proposed,modelDecision=photo.get("verdict"),
               reviewer=photo.get("reviewer"),reviewedAt=photo.get("reviewedAt"),sentBy=actor,flagged=body.flagged)
    with store.project_lock(project):
        state=store.read_state(project)
        digest=d["photoHash"]
        if digest in state.get("fieldHoldout",{}):
            raise ApiV2Error(409,"reserved_holdout","고정 평가 사진은 학습에 사용할 수 없습니다.")
        pid=next((k for k,p in state["photos"].items() if p.get("sha256")==digest),None)
        if not pid:
            jid=receiving.reserve(project)["id"]
            receiving.advance(project,jid,"queued","waiting")
            name=Path(d["name"]).name
            try:
                with file.open("rb") as stream:
                    job=routes._import(request,project,[(Path(name),UploadFile(stream,filename=name))],None,None,jid)
                pid=job["keptPhotoIds"][0]
            except BaseException:
                receiving.finish(project,jid,False)
                raise
            else:
                receiving.finish(project,jid,True)
        with store.transaction(project) as state:
            item=state.setdefault("fieldCandidates",{}).setdefault(digest,dict(photoId=pid,events=[],sentAt=time.time()))
            item["photoId"]=pid
            if not any(all(previous.get(k) == v for k, v in event.items()) for previous in item["events"]):
                item["events"].append({**event, "sentAt": time.time()})
            p=state["photos"][pid]
            if not p.get("label") and not p.get("reviewed"):
                p.update(pendingLabel=proposed,labelSource="field")
            return dict(photoId=pid,proposedLabel=proposed,provenance=item["events"])


@router.get("",openapi_extra=policy("read"))
def field_summary(project_id:str,request:Request) -> FieldSummary:
    from collections import Counter
    project=routes._project(request)
    state=store.read_state(project)
    active=routes.active_model(project,state)
    since=state["jobs"].get(active,{}).get("created_at")
    candidates = state.get("fieldCandidates", {}).values()
    decisions=Counter()
    disagreement=Counter()
    by_decision_agreement = {}
    confirmed=0
    for c in candidates:
        e=c["events"][-1]
        photo=state["photos"].get(c["photoId"],{})
        sent_at=e.get("sentAt", c["sentAt"])
        reviewed_at = photo.get("reviewedAt")
        if not isinstance(reviewed_at, (int,float)):
            reviewed_at = 0
        if since is not None and max(sent_at, reviewed_at) <= since:
            continue
        decision = e["decision"] or "unknown"
        agreement = ("unknown" if not e["reviewer"] or e["modelDecision"] is None else
                     "agree" if e["decision"] == e["modelDecision"] else "disagree")
        decisions[decision] += 1
        disagreement[agreement] += 1
        by_decision_agreement.setdefault(decision, dict(agree=0, disagree=0, unknown=0))[agreement] += 1
        if photo.get("reviewedBy") and (photo.get("label") or photo.get("reviewed")):
            confirmed += int(since is None or reviewed_at > since)
    return dict(activeModelId=active,since=since,byDecision=dict(decisions),byAgreement=dict(disagreement),
                byDecisionAgreement=by_decision_agreement, confirmed=confirmed,suggestRetraining=confirmed>=10,reasons=["confirmed_field_photos_at_least_10"] if confirmed>=10 else [])


@router.post("/holdout",openapi_extra=policy("write",Freeze))
def freeze_holdout(project_id:str,request:Request,body:Freeze) -> HoldoutSize:
    project=routes._project(request)
    with store.transaction(project) as state:
        if state.get("fieldHoldout"):
            raise ApiV2Error(409,"already_frozen","평가 사진이 이미 고정되었습니다.")
        excluded=set(state.get("frozenTrainingSplits",{}))|{p.get("sha256") for p in state["photos"].values()}
        frozen={}
        folder=store.v2_dir(project)/"field-holdout"
        folder.mkdir(exist_ok=True)
        for did in body.decisionIds:
            d,p,file=record(project,did)
            digest=d["photoHash"]
            if digest in excluded or not p.get("reviewer") or p.get("decision") not in ("OK","NG"):
                raise ApiV2Error(409,"invalid_holdout","학습 데이터와 겹치거나 사람의 합격·불합격 판정이 없습니다.")
            if digest in frozen and frozen[digest]["decision"]!=p["decision"]:
                raise ApiV2Error(409,"conflicting_truth","동일 사진의 판정이 다릅니다.")
            frozen[digest]=dict(decision=p["decision"],decisionId=did,name=d["name"],reviewer=p["reviewer"])
        for digest,item in frozen.items():
            _,_,src=record(project,item["decisionId"])
            data=src.read_bytes()
            if hashlib.sha256(data).hexdigest()!=digest:
                raise ApiV2Error(409,"original_changed","평가 원본이 변경되었습니다.")
            (folder/digest).write_bytes(data)
        state.update(fieldHoldout=frozen,fieldFrozenAt=time.time())
    return {"count":len(frozen)}


@router.post("/compare/{model_id}", responses=response_models.json_response(response_models.EvaluationPending, 202),
             openapi_extra=policy("write"))
def compare_field(project_id: str, model_id: str, request: Request) -> FieldComparison:
    project = routes._project(request)
    return evaluation_jobs.run(project, "comparison", compare_holdout, request, project, model_id)


def compare_holdout(request, project, model_id):
    with photo_pages.connection(project) as db:
        db.execute("BEGIN")
        state, _ = photo_pages.metadata(db)
        rows = db.execute("SELECT id,body FROM jobs WHERE id IN (?,?)", (state.get("activeModelId"), model_id))
        state["jobs"] = {jid: json.loads(body) for jid, body in rows}
    active = routes.active_model(project, state)
    previous = state.get("fieldComparisons", {}).get(model_id)
    if previous and previous["activeModelId"] == active:
        return previous
    routes._model(request, project, model_id)
    policies = {mid: model_manifests.model_state(project, mid) for mid in (active, model_id) if mid}
    candidate = state["jobs"].get(model_id, {})
    frozen = policies[model_id].get("fieldHoldout", {}) if candidate.get("manifestDigest") else {}
    if (not frozen or not active or not state["jobs"][active].get("manifestDigest") or model_id == active
            or candidate["created_at"] <= policies[model_id].get("fieldFrozenAt", 0)):
        raise ApiV2Error(409, "comparison_unavailable", "고정 평가셋과 이후 학습한 후보 모델 및 사용 중인 모델이 필요합니다.")
    rows = []
    for digest, item in frozen.items():
        data = (store.v2_dir(project) / "field-holdout" / digest).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ApiV2Error(409, "original_changed", "평가 원본이 변경되었습니다.")
        scores = {mid: routes._predict(request, project, mid, data, item["name"],
                                       policy_state=policies[mid]).get("verdict") for mid in (active, model_id)}
        rows.append(dict(decisionId=item["decisionId"], truth=item["decision"], predictions=scores))
    report = dict(activeModelId=active, candidateId=model_id, items=rows,
                  correct={mid: sum(r["truth"] == r["predictions"][mid] for r in rows) for mid in (active, model_id)})
    with store.project_lock(project), photo_pages.connection(project) as db:
        fresh, _ = photo_pages.metadata(db)
        if fresh.get("activeModelId") == active:
            fresh.setdefault("fieldComparisons", {})[model_id] = report
            db.execute("UPDATE meta SET body=?", (json.dumps(fresh),))
    return report
