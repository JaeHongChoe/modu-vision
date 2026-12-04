"""Synchronous production-line decisions with bounded admission and a warm runtime."""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, TimeoutError
import contextvars
from datetime import datetime, timezone
import hashlib
import json
import re
from pathlib import Path
import threading
import uuid
from typing import Annotated, Literal

from .paging import Limit, Offset
from fastapi.responses import Response
from fastapi import APIRouter, File, Header, Query, Request, UploadFile
from pydantic import BaseModel

from backend.assistant.catalogue import policy
from . import decision_records, inspection, line_keys, routes, store
from .errors import ApiV2Error, not_found
from .decision_reasons import DecisionReason
from .decision_records import CarriedDecision
from .display_names import model_reference
from .original_input import require_original_bytes

router = APIRouter(prefix="/projects/{project_id}")
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="line-inspection")
_slot = threading.BoundedSemaphore(1)
_warm = OrderedDict()
_MAX_WARM_PROJECTS = 2


class LineDecision(BaseModel):
    fieldAssignment: dict | None = None
    decisionId: str
    time: str
    project: str
    source: str
    name: str
    photoHash: str | None
    modelId: str
    modelVersion: str | None
    modelDisplayName: str | None = None
    policyVersion: str | None
    policy: dict | None
    verdict: str
    reasons: list[str]
    reasonDetails: list[DecisionReason] = []
    regions: list[dict]
    alignment: dict | None = None
    upright: dict | None = None
    overrideHistory: list[dict]
    decisionSourceRun: str | None = None
    carriedDecision: CarriedDecision | None = None
    regionDecisions: list[dict] = []


class KeyIssued(BaseModel):
    id: str
    key: str


class KeyRevoked(BaseModel):
    revoked: bool


class KeySummary(BaseModel):
    id: str
    createdBy: str | None
    createdAt: str | None
    scope: Literal["line_inference"]
    lastUsedAt: str | None
    useCount: int
    revoked: bool


class KeyList(BaseModel):
    items: list[KeySummary]


@router.get("/inference-keys", openapi_extra=policy("read", role="admin"))
def list_inference_keys(project_id: str, request: Request, limit: Limit = 100, offset: Offset = 0) -> KeyList:
    routes._project(request)
    return {"items": line_keys.list_keys(request.app.state.project_dir, project_id, limit, offset)}


@router.post("/inference-keys", openapi_extra=policy("direct", role="admin"))
def create_inference_key(project_id: str, request: Request) -> KeyIssued:
    routes._project(request)
    return line_keys.issue(request.app.state.project_dir, project_id, inspection.actor(request))


@router.delete("/inference-keys/{kid}", openapi_extra=policy("destructive", role="admin"))
def revoke_inference_key(project_id: str, kid: str, request: Request) -> KeyRevoked:
    routes._project(request)
    if not line_keys.revoke(request.app.state.project_dir, project_id, kid, inspection.actor(request)):
        raise not_found("API 키")
    return {"revoked": True}


def evaluate(request, project, model_id, data, name):
    from backend.engine.patch_runtime import load
    routes._model(request, project, model_id, kind="inspection")
    root = Path(project["models_dir"]) / model_id
    entry = store.job_entry(project, model_id)
    key = (root, entry["created_at"])
    if key not in _warm:
        for previous in list(_warm):
            if previous[0].parent == root.parent:
                del _warm[previous]
        if len(_warm) >= _MAX_WARM_PROJECTS:
            _warm.popitem(last=False)
        runtime = load(root)
        if runtime is None:
            if project["task"] == "classification":
                runtime = inspection.classifier(model_id, root.parent)
            elif project["task"] == "detection":
                runtime = inspection.Detector(project, model_id)
            elif project["task"] == "segmentation":
                from backend.engine.segmentation_runtime import Segmenter
                runtime = Segmenter(root)
        _warm[key] = runtime, inspection.carry.runtime_identity(root)
    _warm.move_to_end(key)
    runtime, identity = _warm[key]
    spec = inspection.freeze_policy(project, model_id)
    state = spec["policyState"]
    facts = spec["policy"]
    if facts is None:
        raise ValueError("policy_unavailable")
    result = routes._predict(request, project, model_id, data, name, policy_state=state, runtime=runtime)
    verdict = result.get("verdict")
    reason = result.get("processingError") or result.get("reason")
    if result.get("processingError") or verdict not in inspection.LABEL:
        verdict = "REVIEW"
        reason = reason or "no_verdict"
    if verdict == "OK":
        if facts.get("automaticPassSuspended") is not False or state.get("autoOkOverride") != store.read_state(project).get("autoOkOverride"):
            verdict, reason = "REVIEW", "automatic_pass_suspended"
    region_decisions = []
    source_run = carried = None
    directory = inspection.home(project)
    if directory.is_dir() and not result.get("processingError"):
        previous = inspection.carry.history(directory / ".line", spec["createdAt"])
        details = inspection.carry.evidence(data, spec, result, identity)
        matches = [previous[k] for k in (("pixels", details["pixels"]), ("name", name)) if k in previous]
        if matches:
            _, source, old, choice, reviewer, reviewed_at = max(matches, key=lambda entry: entry[0])
            inherited = inspection.carry.inherit(details, (old, choice), source)
            if details["needsReview"]:
                verdict, reason = "REVIEW", "changed_evidence"
            elif inherited in inspection.LABEL:
                verdict, reason = inherited, "operator_decision"
            source_run = details.get("sourceRun")
            if source_run and inherited in inspection.LABEL:
                carried = dict(sourceRun=source_run, decision=inherited, reviewer=reviewer, reviewedAt=reviewed_at)
            region_decisions = details["regions"]
    from .drift import measurement
    from .field_evidence import score_valid
    return dict(fieldScoreValid=score_valid(result, spec), wouldPass=inspection.held_model_good(result, spec) or result.get("verdict") == "OK", inputStats=measurement(data), modelVerdict=result.get("verdict"), score=result.get("confidence",result.get("score")), **{k:result[k] for k in ("alignment","upright") if k in result},decisionSourceRun=source_run, carriedDecision=carried, regionDecisions=region_decisions,modelVersion=facts["modelCreatedAt"], policy=facts, policyVersion=inspection.carry.digest(facts),
                verdict=inspection.LABEL[verdict], reasons=[reason or verdict],
                regions=result.get("boxes") or result.get("regions") or result.get("candidates") or [])


def reserve(project, key, fingerprint):
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("create table if not exists mes.line_requests(key text primary key, fingerprint text, decision text)")
        db.execute("begin immediate")
        row = db.execute("select fingerprint,decision from mes.line_requests where key=?", (key,)).fetchone()
        if row is None:
            db.execute("insert into mes.line_requests values(?,?,null)", (key, fingerprint))
            return None
        if row[0] != fingerprint:
            raise ApiV2Error(409, "idempotency_conflict", "같은 키로 다른 검사 요청을 보냈습니다.")
        if row[1] is None:
            raise ApiV2Error(503, "decision_pending", "이 키의 검사가 아직 확정되지 않았습니다.")
        return json.loads(row[1])


def record_line(project, item, key=None, *, group=None, data=None):
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("begin immediate")
        config = (item.get("policy") or {}).get("fieldConfig")
        if config and data and item.pop("fieldScoreValid", False) and item.get("modelVerdict") in inspection.LABEL:
            from . import field_evidence
            hashes, groups, known = field_evidence.excluded_inputs(project, item["modelId"])
            config = field_evidence.current_controls(config, store.metadata(project)[0])
            assignment = field_evidence.assign(db, config, item["photoHash"], group, "line",
                field_evidence.fingerprint(data), not known or item["photoHash"] in hashes or group in groups,
                bool(item.pop("wouldPass", False)))
            item["fieldAssignment"] = assignment
            if assignment["stream"] == "audit":
                # The random audit sample is reviewed by a person even when an
                # earlier decision exists; that review is recorded on its own.
                item.update(verdict="재검", reasons=["field_confirmation"], decisionSourceRun=None, carriedDecision=None)
            elif assignment["suspended"] and not item.get("decisionSourceRun"):
                item.update(verdict="재검", reasons=["field_confirmation"])
            assignment["automaticPass"] = item["verdict"] == "합격" and not item.get("decisionSourceRun")
            if item["verdict"] == "재검":
                db.execute("create table if not exists mes.field_images(digest text primary key, data blob not null)")
                db.execute("insert or ignore into mes.field_images values(?,?)", (item["photoHash"], data))
                item["fieldImageAvailable"] = True
        decision_records.save(db, item)
        if key is not None:
            db.execute("update mes.line_requests set decision=? where key=?", (json.dumps(item), key))



@router.post("/models/{model_id}/infer", response_model=LineDecision, openapi_extra=policy("direct", upload="file"))
def infer(project_id: str, model_id: str, request: Request, file: UploadFile = File(...),
          timeoutSeconds: float = Query(default=5, gt=0, le=30),
          idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
          bundleId: Annotated[str | None, Query(min_length=1, max_length=128)] = None):
    if not getattr(request.state, "line_key_id", None):
        raise ApiV2Error(401, "key_required", "검사 API 키가 필요합니다.")
    project = routes._project(request)
    name = Path(file.filename or "photo").name
    item = dict(decisionId=uuid.uuid4().hex, time=datetime.now(timezone.utc).isoformat(), project=project_id,
                source="api", modelId=model_id, modelVersion=None, policyVersion=None, policy=None,
                name=name, photoHash=None, verdict="재검", reasons=["processing_failed"], regions=[], overrideHistory=[])
    data = None
    reserved = False
    try:
        data = file.file.read(routes.MAX_FILE_BYTES + 1)
        require_original_bytes(data)
        if idempotency_key is not None:
            if not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", idempotency_key):
                raise ApiV2Error(422, "invalid_key", "요청 키 형식을 확인하세요.")
            if len(data) > routes.MAX_FILE_BYTES:
                raise ApiV2Error(413, "too_large", "사진이 너무 큽니다.")
            identity = [model_id, name, hashlib.sha256(data).hexdigest(), timeoutSeconds]
            if bundleId:
                identity.append(bundleId)
            fingerprint = json.dumps(identity)
            replay = reserve(project, idempotency_key, fingerprint)
            if replay is not None:
                return replay
            reserved = True
        if len(data) > routes.MAX_FILE_BYTES:
            item.update(reasons=["too_large"])
        else:
            item["photoHash"] = hashlib.sha256(data).hexdigest()
            routes.require_model_kind(project, model_id, kind="inspection")
            if _slot.acquire(blocking=False):
                try:
                    future = _executor.submit(contextvars.copy_context().run, evaluate, request, project, model_id, data, name)
                except BaseException:
                    _slot.release()
                    raise
                future.add_done_callback(lambda unused: _slot.release())
                item.update(future.result(timeout=timeoutSeconds))
            else:
                item.update(reasons=["inference_busy"])
    except TimeoutError:
        if idempotency_key is not None and not reserved:
            raise
        item.update(reasons=["timeout"])
    except ApiV2Error as exc:
        if reserved and exc.code in ("derived_image", "synthetic", "unsupported_model"):
            with decision_records.connection(store.v2_dir(project)) as db:
                db.execute("delete from mes.line_requests where key=? and decision is null", (idempotency_key,))
        if (idempotency_key is not None and not reserved) or exc.code in ("derived_image", "synthetic", "unsupported_model"):
            raise
        item.update(reasons=[exc.code])
    except Exception:
        if idempotency_key is not None and not reserved:
            raise
        item.update(reasons=["processing_failed"])
    try:
        item["modelDisplayName"] = model_reference(project, model_id)
    except ApiV2Error:
        item["modelDisplayName"] = "학습 모델"
    record_line(project, item, idempotency_key, group=bundleId or idempotency_key, data=data)
    return item


class LineConfirmation(BaseModel):
    revision: int
    verdict: Literal["OK", "NG"] | None


@router.put("/line-decisions/{decision_id}/confirmation", openapi_extra=policy("write", LineConfirmation))
def confirm_line(project_id: str, decision_id: str, body: LineConfirmation, request: Request) -> LineDecision:
    project = routes._project(request)
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("begin immediate")
        row = db.execute("select body from mes.decisions where id=?", (decision_id,)).fetchone()
        item = json.loads(row[0]) if row else {}
        if item.get("source") != "api" or not item.get("fieldAssignment"):
            raise not_found("현장 검사")
        previous = item.get("humanVerdict")
        history = item["overrideHistory"]
        if len(history) != body.revision or previous == body.verdict:
            raise ApiV2Error(409, "revision_conflict", "최신 판정을 다시 확인하십시오.")
        if not history:
            item["initialVerdict"] = item["verdict"]
            item["initialReasons"] = item["reasons"]
        history.append(dict(actor=inspection.actor(request), at=datetime.now(timezone.utc).isoformat(),
                            revision=len(history)+1, decision=body.verdict, previous=previous))
        item.update(humanVerdict=body.verdict, verdict=inspection.LABEL[body.verdict] if body.verdict else item["initialVerdict"],
                    reasons=["operator_decision"] if body.verdict else item["initialReasons"], decisionSourceRun=None, carriedDecision=None)
        decision_records.save(db, item, field_state=store.metadata(project)[0])
        return item


@router.get("/line-decisions/{decision_id}/photo", response_class=Response, responses={200: {"content": {"image/png": {}}}}, openapi_extra=policy("read"))
def line_review_photo(project_id: str, decision_id: str, request: Request):
    from io import BytesIO
    from PIL import Image, ImageOps
    with decision_records.connection(store.v2_dir(routes._project(request))) as db:
        if not db.execute("select 1 from mes.sqlite_master where name='field_images'").fetchone():
            raise not_found("현장 검사 사진")
        row = db.execute("""select i.data from mes.decisions d join mes.field_images i
                            on i.digest=json_extract(d.body,'$.photoHash') where d.id=?
                            and json_extract(d.body,'$.fieldImageAvailable')=1""", (decision_id,)).fetchone()
    if not row:
        raise not_found("현장 검사 사진")
    out = BytesIO()
    with Image.open(BytesIO(row[0])) as source:
        ImageOps.exif_transpose(source).convert("RGB").save(out, format="PNG")
    return Response(out.getvalue(), media_type="image/png")
