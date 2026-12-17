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
from pydantic import BaseModel, StringConstraints

from backend.assistant.catalogue import policy
from . import calibration, decision_records, designation, field_evidence, inspection, inspection_region, line_keys, review_claims, routes, store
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
_PROCESS_INSTANCE = uuid.uuid4().hex
# Refusals answered as HTTP errors (never recorded as a 재검 decision): the request itself is not acceptable.
REFUSALS = ("derived_image", "synthetic", "unsupported_model", "model_not_designated")


class LineDecision(BaseModel):
    fieldAssignment: dict | None = None
    approximatePart: bool | None = None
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


class KeySettings(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    monitor: bool = False


class KeyIssued(BaseModel):
    id: str
    key: str


class KeyRevoked(BaseModel):
    revoked: bool


class KeySummary(BaseModel):
    id: str
    createdBy: str | None
    createdAt: str | None
    name: str | None = None
    monitor: bool = False
    scope: Literal["line_inference"]
    lastUsedAt: str | None
    useCount: int
    revoked: bool
    revision: str


class KeyList(BaseModel):
    items: list[KeySummary]


@router.get("/inference-keys", openapi_extra=policy("read"))
def list_inference_keys(project_id: str, request: Request, limit: Limit = 100, offset: Offset = 0) -> KeyList:
    routes._project(request)
    return {"items": line_keys.list_keys(request.app.state.project_dir, project_id, limit, offset)}


@router.post("/inference-keys", openapi_extra=policy("direct", KeySettings))
def create_inference_key(project_id: str, request: Request, body: KeySettings) -> KeyIssued:
    routes._project(request)
    return line_keys.issue(request.app.state.project_dir, project_id, inspection.actor(request), body.name, body.monitor)


@router.put("/inference-keys/{kid}", openapi_extra=policy("destructive", KeySettings))
def configure_inference_key(project_id: str, kid: str, request: Request, body: KeySettings) -> KeySettings:
    routes._project(request)
    if not line_keys.configure(request.app.state.project_dir, project_id, kid, inspection.actor(request),
                               body.name, body.monitor, expected=request.headers.get(line_keys.KEY_REVISION)):
        raise not_found("라인 키")
    return body


@router.delete("/inference-keys/{kid}", openapi_extra=policy("destructive"))
def revoke_inference_key(project_id: str, kid: str, request: Request) -> KeyRevoked:
    routes._project(request)
    if not line_keys.revoke(request.app.state.project_dir, project_id, kid, inspection.actor(request),
                            expected=request.headers.get(line_keys.KEY_REVISION)):
        raise not_found("API 키")
    return {"revoked": True}


def _require_line_role(state):
    if state.get("normalLabelRequired"):
        raise ApiV2Error(409, "line_model_mode", "‘사진과 이름표’에서 정상 이름표를 지정한 뒤 라인 검사를 시작하십시오.")


def prepare_line_model(request, project, model_id):
    from backend.engine.patch_runtime import load
    _require_line_role(store.metadata(project)[0])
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
    if spec["mode"] == "sorting":
        raise ApiV2Error(409, "line_model_mode", "양품과 불량을 판정하는 운영 모델을 지정하십시오.")
    if spec["policy"] is None:
        raise ValueError("policy_unavailable")
    return spec, runtime, identity


@router.post("/inference-keys/{kid}/resume", response_model=bool, openapi_extra=policy("direct"))
def resume_inference_key(project_id: str, kid: str, request: Request):
    project = routes._project(request)
    if not _slot.acquire(blocking=False):
        raise ApiV2Error(409, "inference_busy", "라인 검사가 진행 중입니다. 잠시 후 다시 시도하십시오.")
    try:
        with store.project_lock(project):
            model = store.metadata(project)[0].get("activeModelId")
            if not model:
                raise ApiV2Error(409, "model_not_designated", "운영 모델을 먼저 지정하십시오.")
            try:
                prepare_line_model(request, project, model)
            except (OSError, RuntimeError, ValueError, KeyError) as exc:
                raise ApiV2Error(409, "model_unavailable", "운영 모델의 판정 기준과 저장 파일을 확인하십시오.") from exc
            if not line_keys.resume(request.app.state.project_dir, project_id, kid, inspection.actor(request)):
                raise not_found("라인 키")
    finally:
        _slot.release()
    return True


def evaluate(request, project, model_id, data, name):
    spec, runtime, identity = prepare_line_model(request, project, model_id)
    state = spec["policyState"]
    facts = spec["policy"]
    result = routes._predict(request, project, model_id, data, name, policy_state=state, runtime=runtime)
    verdict = result.get("verdict")
    from .anomaly import review_reason
    reason = result.get("processingError") or review_reason(result)
    if result.get("processingError") or verdict not in inspection.LABEL:
        verdict = "REVIEW"
        reason = reason or "no_verdict"
    if verdict == "OK":
        if facts.get("automaticPassSuspended") is not False or state.get("autoOkOverride") != store.read_state(project).get("autoOkOverride"):
            # The same reasons as folder and live inspection: a held pass criterion names the photo a held pass
            # candidate; the region reason is given only when the region alone holds the pass.
            region_only = facts.get("regionHeld") and (facts.get("passCriterion") or {}).get("rule") != "held"
            verdict, reason = "REVIEW", "inspection_region_changed" if region_only else "pass_candidate_held"
    region_decisions = []
    source_run = carried = None
    directory = inspection.home(project)
    if directory.is_dir() and not result.get("processingError"):
        previous = inspection.carry.history(directory / ".line", spec["createdAt"],
                                            deleted=inspection.deleted_run_ids(store.metadata(project)[0]))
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
    from .field_evidence import photo_score, score_valid, would_pass
    valid = score_valid(result, spec)
    return dict(modelWouldPass=bool(result.get("verdict") == "OK" or result.get("heldModelGood")) and not result.get("processingError"),
                **({"prediction": result["prediction"]} if isinstance(result.get("prediction"), str) else {}),
                fieldPhotoScore=photo_score(result, spec) if valid else None, fieldScoreValid=valid,
                wouldPass=would_pass(result, spec) if valid else None, inputStats=measurement(data), modelVerdict=result.get("verdict"), score=result.get("confidence",result.get("score")), **{k:result[k] for k in ("alignment","upright") if k in result},decisionSourceRun=source_run, carriedDecision=carried, regionDecisions=region_decisions,modelVersion=facts["modelCreatedAt"], policy=facts, policyVersion=inspection.carry.digest(facts),
                verdict=inspection.LABEL[verdict], reasons=[reason or verdict],
                regions=result.get("boxes") or result.get("regions") or result.get("candidates") or [])


def reserve(project, key, fingerprint):
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("begin immediate")
        db.execute("""create table if not exists mes.line_requests(
                   key text primary key, fingerprint text, decision text, owner text)""")
        if all(column[1] != "owner" for column in db.execute("pragma mes.table_info(line_requests)")):
            db.execute("alter table mes.line_requests add column owner text")
        row = db.execute("select fingerprint,decision,owner from mes.line_requests where key=?", (key,)).fetchone()
        if row is None:
            db.execute("insert into mes.line_requests values(?,?,null,?)", (key, fingerprint, _PROCESS_INSTANCE))
            return None
        if row[0] != fingerprint:
            raise ApiV2Error(409, "idempotency_conflict", "같은 키로 다른 검사 요청을 보냈습니다.")
        if row[1] is not None:
            return json.loads(row[1])
        if row[2] == _PROCESS_INSTANCE:
            raise ApiV2Error(503, "decision_pending", "이 키의 검사가 아직 확정되지 않았습니다.")
        # The team installation owns its data lock for the service lifetime.
        db.execute("update mes.line_requests set owner=? where key=?", (_PROCESS_INSTANCE, key))
        return None


def record_line(project, item, key=None, *, group=None, data=None, part_id=None, received_at=None,
                admission=None, normal_revision=None, rule_revision=None):
    # Publish the decision before a competing designation, or recheck under its new authority.
    with store.project_lock(project), decision_records.connection(store.v2_dir(project)) as db:
        db.execute("begin immediate")
        state = store.metadata(project)[0]
        reentry = designation.reentry_at(state, item["modelId"])
        config = (item.get("policy") or {}).get("fieldConfig")
        crossed = bool(admission and inspection.watch_designation(state) != admission)
        role_changed = normal_revision is not None and normal_revision != state.get("normalRevision", 0)
        rule_changed = rule_revision is not None and rule_revision != state.get("passRuleRevision", 0)
        # A scored line review needs a photo even when this model has no field sampling policy.
        # Timeouts and failed inputs must never become entries that can be accepted here.
        keep_for_review = bool(item.get("fieldScoreValid") and item.get("modelVerdict") in inspection.LABEL)
        if (not crossed and not role_changed and not rule_changed and config and data and item.pop("fieldScoreValid", False) and type(item.get("wouldPass")) is bool
                and item.get("modelVerdict") in inspection.LABEL):
            hashes, groups, known = field_evidence.excluded_inputs(project, item["modelId"])
            config = field_evidence.current_controls(config, state, enforce_designation=True)
            config["inputsKnown"] = known
            field_evidence.sync_reviews(db, state)
            assignment = field_evidence.assign(db, config, item["photoHash"], group, "line",
                field_evidence.fingerprint(data), not known or item["photoHash"] in hashes or group in groups,
                item.pop("wouldPass"), photo_score=item.pop("fieldPhotoScore", item.get("score")),
                approximate=part_id is None, received_at=received_at, rejected=item.get("modelVerdict") == "NG")
            item["fieldAssignment"] = assignment
            item["policy"] = dict(item["policy"], fieldConfig=config, automaticPassSuspended=assignment["suspended"],
                                  fieldReason=assignment["reason"], reentryEvidence=assignment.get("reentryEvidence"),
                                  passAuthority=assignment["passAuthority"],
                                  verified=assignment["passAuthority"] == "verified")
            item["policyVersion"] = inspection.carry.digest(item["policy"])
            # The same routing as folder and live inspection (field_evidence.route).
            routed = field_evidence.route(item["modelVerdict"], assignment) or {}
            own = (item.get("reasons") or [None])[0]
            reason = routed.get("reason") or (own if own not in (None, "OK", "NG", "REVIEW") else "low_confidence")
            if field_evidence.requires_new_review(assignment) or routed.get("reason") == "reject_sample":
                # The random audit sample is reviewed by a person even when an
                # earlier decision exists; that review is recorded on its own.
                item.update(verdict="재검", reasons=[reason], decisionSourceRun=None, carriedDecision=None)
            elif routed.get("verdict") == "REVIEW" and not item.get("decisionSourceRun"):
                item.update(verdict="재검", reasons=[reason])
            assignment["automaticPass"] = item["verdict"] == "합격" and not item.get("decisionSourceRun")
        elif (config or reentry is not None) and item["verdict"] == "합격" and not item.get("decisionSourceRun"):
            item.update(verdict="재검", reasons=[field_evidence.REENTRY_REASON if reentry is not None else "pass_candidate_held"])
        if item["verdict"] == "불합격" and not item.get("decisionSourceRun"):
            # Automatic rejection held for this model (calibration.py): the reject goes to a person.
            held = dict(verdict=item.get("modelVerdict"))
            if calibration.hold_reject(held, db, state, item["modelId"]):
                item.update(verdict="재검", reasons=["reject_suspended"])
                keep_for_review = True
        # Non-field models can finish scoring after another model was designated.
        if (state.get("activeModelId") != item["modelId"] and item["verdict"] == "합격"
                and not item.get("decisionSourceRun")):
            item.update(verdict="재검", reasons=["model_not_designated"])
            if "fieldAssignment" in item:
                item["fieldAssignment"]["automaticPass"] = False
        if item["verdict"] == "합격" and not item.get("decisionSourceRun"):
            facts = designation.stored_pass_facts(project, state, item["modelId"])
            criterion = designation.pass_criterion(state, item["modelId"], facts)
            # A change between inference and the decision commit can supersede even a verified score.
            policy = item.get("policy") or {}
            frozen = (policy.get("inspectionRegion") or {}).get("digest", inspection_region.digest_of(None))
            region_held = (frozen != inspection_region.digest_of(state.get(inspection_region.KEY))
                           or inspection_region.held(project, item["modelId"], state))
            if policy:
                policy["passCriterion"] = criterion
                if region_held:
                    policy["regionHeld"] = True
                if criterion["rule"] == "held" or region_held:
                    policy["automaticPassSuspended"] = True
                item["policyVersion"] = inspection.carry.digest(policy)
            if criterion["rule"] == "held" or region_held:
                reason = "pass_candidate_held" if criterion["rule"] == "held" else inspection_region.CHANGED_REASON
                item.update(verdict="재검", reasons=[reason])
                if "fieldAssignment" in item:
                    item["fieldAssignment"]["automaticPass"] = False
                keep_for_review = True
        if inspection.carry.deleted_source(state.get("archivedInspections"), item.get("decisionSourceRun"),
                                           item.get("regionDecisions") or ()):
            item.update(verdict="재검", reasons=["changed_evidence"], decisionSourceRun=None, carriedDecision=None,
                        regionDecisions=[])
            if "fieldAssignment" in item:
                item["fieldAssignment"]["automaticPass"] = False
        if role_changed or ((crossed or rule_changed) and item["verdict"] != "불합격"):
            # A reject stands when the operating model or rule changes mid-request.
            reason = "normal_label_changed" if role_changed else ("model_not_designated" if crossed else "pass_rule_changed")
            item.update(verdict="재검", reasons=[reason], decisionSourceRun=None, carriedDecision=None)
            if "fieldAssignment" in item:
                item["fieldAssignment"]["automaticPass"] = False
        if keep_for_review and item["verdict"] == "재검" and data and item.get("photoHash"):
            db.execute("create table if not exists mes.field_images(digest text primary key, data blob not null)")
            db.execute("insert or ignore into mes.field_images values(?,?)", (item["photoHash"], data))
            item["fieldImageAvailable"] = True
        if normal_revision is not None:
            item["normalRevision"] = normal_revision
        if rule_revision is not None:
            item["passRuleRevision"] = rule_revision
        decision_records.save(db, item)
        if key is not None:
            db.execute("update mes.line_requests set decision=? where key=?", (json.dumps(item), key))



@router.post("/models/{model_id}/infer", response_model=LineDecision, openapi_extra=policy("direct", upload="file"))
def infer(project_id: str, model_id: str, request: Request, file: UploadFile = File(...),
          timeoutSeconds: float = Query(default=5, gt=0, le=30),
          idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
          bundleId: Annotated[str | None, Query(min_length=1, max_length=128)] = None,
          partId: Annotated[str | None, Query(min_length=1, max_length=128)] = None):
    if not getattr(request.state, "line_key_id", None):
        raise ApiV2Error(401, "key_required", "라인 키가 필요합니다.")
    project = routes._project(request)
    requested_model = model_id
    key_id = request.state.line_key_id
    key_folder = Path(project["project_dir"]).parent
    with store.project_lock(project):
        state = store.metadata(project)[0]
        # An old successful request key must not bypass the upgrade stop.
        _require_line_role(state)
        admission = inspection.watch_designation(state)
        rule_revision = state.get("passRuleRevision", 0)
        normal_revision = state.get("normalRevision", 0) if project["task"] == "classification" else None
        if model_id != "operating" and model_id != admission[0] and any(
            row["modelId"] == model_id for row in designation.history(state)
        ):
            designation.require_designated(project, model_id, "line")
        follows_designation = model_id == "operating" or model_id == admission[0]
        if follows_designation:
            if admission[0] is None:
                raise ApiV2Error(409, "model_not_designated", "운영 모델을 지정한 뒤 사진을 다시 보내십시오.")
            model_id = admission[0]
    name = Path(file.filename or "photo").name
    arrival = getattr(request.state, "line_received_at", None)
    received = datetime.fromtimestamp(arrival, timezone.utc) if arrival is not None else datetime.now(timezone.utc)
    item = dict(decisionId=uuid.uuid4().hex, time=received.isoformat(), project=project_id,
                source="api", modelId=model_id, modelVersion=None, policyVersion=None, policy=None,
                name=name, photoHash=None, verdict="재검", reasons=["processing_failed"], regions=[], overrideHistory=[])
    data = None
    reserved = False
    try:
        data = file.file.read(routes.MAX_FILE_BYTES + 1)
        require_original_bytes(data)
        if data and len(data) <= routes.MAX_FILE_BYTES:
            line_keys.record_photo(key_folder, key_id, model_id, received.timestamp())
        if idempotency_key is not None:
            if not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", idempotency_key):
                raise ApiV2Error(422, "invalid_key", "요청 키 형식을 확인하세요.")
            if len(data) > routes.MAX_FILE_BYTES:
                raise ApiV2Error(413, "too_large", "사진이 너무 큽니다.")
            identity = [requested_model, name, hashlib.sha256(data).hexdigest(), timeoutSeconds]
            if bundleId:
                identity.append(bundleId)
            if partId:
                identity.append({"partId": partId})
            fingerprint = json.dumps(identity)
            replay = reserve(project, idempotency_key, fingerprint)
            if replay is not None:
                if (normal_revision is not None and replay["verdict"] == "합격"
                        and replay.get("normalRevision", 0) != store.metadata(project)[0].get("normalRevision", 0)):
                    raise ApiV2Error(409, "normal_label_changed", "정상 이름표가 바뀌었습니다. 새 요청 키로 사진을 제출하십시오.")
                if (replay["verdict"] == "합격"
                        and replay.get("passRuleRevision", 0) != store.metadata(project)[0].get("passRuleRevision", 0)):
                    raise ApiV2Error(409, "pass_rule_changed", "판정 기준이 바뀌었습니다. 새 요청 키로 사진을 제출하십시오.")
                if replay["verdict"] == "합격" and not replay.get("decisionSourceRun"):
                    current_state = store.metadata(project)[0]
                    designation.require_designated(project, replay["modelId"], "line")
                    since = designation.reentry_at(current_state, replay["modelId"])
                    if since is not None and datetime.fromisoformat(replay["time"]).timestamp() < since:
                        # The original record remains available in the ledger.
                        reason = field_evidence.REENTRY_REASON
                        raise ApiV2Error(409, reason, "운영 모델을 다시 지정했습니다. 새 요청 키로 사진을 제출하십시오.")
                return replay
            reserved = True
        if len(data) > routes.MAX_FILE_BYTES:
            item.update(reasons=["too_large"])
        else:
            item["photoHash"] = hashlib.sha256(data).hexdigest()
            routes.require_model_kind(project, model_id, kind="inspection")
            if not follows_designation:
                designation.require_designated(project, model_id, "line")
            if _slot.acquire(blocking=False):
                try:
                    future = _executor.submit(contextvars.copy_context().run, evaluate, request, project, model_id, data, name)
                except BaseException:
                    _slot.release()
                    raise
                future.add_done_callback(lambda unused: _slot.release())
                item.update(future.result(timeout=timeoutSeconds))
                line_keys.set_error(key_folder, key_id, received.timestamp(), None)

            else:
                item.update(reasons=["inference_busy"])
    except TimeoutError:
        if idempotency_key is not None and not reserved:
            raise
        item.update(reasons=["timeout"])
    except ApiV2Error as exc:
        if follows_designation and exc.code in ("unsupported_model", "model_deleted", "model_not_ready",
                                               "training_history_unavailable", "engine_error", "line_model_mode", "not_found"):
            line_keys.set_error(key_folder, key_id, received.timestamp(), exc.message)
        if reserved and exc.code in REFUSALS:
            with decision_records.connection(store.v2_dir(project)) as db:
                db.execute("delete from mes.line_requests where key=? and decision is null", (idempotency_key,))
        if (idempotency_key is not None and not reserved) or exc.code in REFUSALS:
            raise
        item.update(reasons=[exc.code])
    except Exception:
        if idempotency_key is not None and not reserved:
            raise
        item.update(reasons=["processing_failed"])
        if follows_designation:
            line_keys.set_error(key_folder, key_id, received.timestamp(), "운영 모델을 불러올 수 없습니다.")
    try:
        item["modelDisplayName"] = model_reference(project, model_id)
    except ApiV2Error:
        item["modelDisplayName"] = "학습 모델"
    item["approximatePart"] = partId is None
    if partId:
        item["partId"] = partId
    record_line(project, item, idempotency_key, group=partId or bundleId, data=data, part_id=partId, received_at=received.timestamp(),
                admission=admission if follows_designation else None, normal_revision=normal_revision, rule_revision=rule_revision)
    return item


def _review_bytes(db, item):
    """Bind the photo being shown or confirmed to the exact retained input."""
    from io import BytesIO
    from PIL import Image
    from .original_input import require_original

    digest = item.get("photoHash")
    if (not digest or not item.get("fieldImageAvailable") or
            not db.execute("select 1 from mes.sqlite_master where name='field_images'").fetchone()):
        raise not_found("현장 검사 사진")
    row = db.execute("select data from mes.field_images where digest=?", (digest,)).fetchone()
    if not row:
        raise not_found("현장 검사 사진")
    data = row[0]
    if not isinstance(data, bytes) or hashlib.sha256(data).hexdigest() != digest:
        raise ApiV2Error(409, "review_origin_changed", "검사 당시의 사진과 다릅니다. 원본을 다시 확인하십시오.")
    try:
        with Image.open(BytesIO(data)) as image:
            require_original(image)
            image.verify()
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
        raise ApiV2Error(409, "review_origin_missing", "검사 사진을 읽을 수 없습니다. 원본을 다시 확인하십시오.") from exc
    return data


class LineConfirmation(BaseModel):
    expectedClaim: review_claims.ClaimGuard = None
    revision: int
    verdict: Literal["OK", "NG"] | None


@router.put("/line-decisions/{decision_id}/confirmation", openapi_extra=policy("write", LineConfirmation))
def confirm_line(project_id: str, decision_id: str, body: LineConfirmation, request: Request) -> LineDecision:
    project = routes._project(request)
    with store.project_lock(project), decision_records.connection(store.v2_dir(project)) as db:
        state = store.metadata(project)[0]
        claim = review_claims.active_claim(state, f"line/{decision_id}")
        review_claims.require_expected(claim, inspection.actor(request), body.expectedClaim)
        if claim.get("owner") not in (None, inspection.actor(request)):
            raise ApiV2Error(409, "claimed", "다른 사람이 검토 중입니다.")
        db.execute("begin immediate")
        row = db.execute("select body from mes.decisions where id=?", (decision_id,)).fetchone()
        item = json.loads(row[0]) if row else {}
        if item.get("source") != "api" or not (item.get("fieldAssignment") or item.get("fieldImageAvailable")):
            raise not_found("현장 검사")
        previous = item.get("humanVerdict")
        history = item["overrideHistory"]
        if len(history) != body.revision or previous == body.verdict:
            raise ApiV2Error(409, "revision_conflict", "최신 판정을 다시 확인하십시오.")
        if item.get("fieldImageAvailable") and body.verdict is not None:
            _review_bytes(db, item)
        if not history:
            item["initialVerdict"] = item["verdict"]
            item["initialReasons"] = item["reasons"]
        history.append(dict(actor=inspection.actor(request), at=datetime.now(timezone.utc).isoformat(),
                            revision=len(history)+1, decision=body.verdict, previous=previous))
        item.update(humanVerdict=body.verdict, verdict=inspection.LABEL[body.verdict] if body.verdict else item["initialVerdict"],
                    reasons=["operator_decision"] if body.verdict else item["initialReasons"], decisionSourceRun=None, carriedDecision=None)
        decision_records.save(db, item, field_state=state)
        return item


@router.get("/line-decisions/{decision_id}/photo", response_class=Response, responses={200: {"content": {"image/png": {}}}}, openapi_extra=policy("read"))
def line_review_photo(project_id: str, decision_id: str, request: Request):
    from io import BytesIO
    from PIL import Image, ImageOps
    from .access import role
    project = routes._project(request)
    view_only = role(store.metadata(project)[0], getattr(request.state, "team_actor", None)) == "viewer"
    with decision_records.connection(store.v2_dir(project)) as db:
        row = db.execute("select body from mes.decisions where id=?", (decision_id,)).fetchone()
        item = json.loads(row[0]) if row else {}
        if item.get("source") != "api":
            raise not_found("현장 검사 사진")
        data = _review_bytes(db, item)
    out = BytesIO()
    with Image.open(BytesIO(data)) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
        if view_only:
            image.thumbnail((2048, 2048))
        image.save(out, format="PNG")
    return Response(out.getvalue(), media_type="image/png", headers={"Cache-Control": "no-store"})
