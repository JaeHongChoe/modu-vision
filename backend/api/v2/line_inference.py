"""Synchronous production-line decisions with bounded admission and a fresh runtime per request."""
from concurrent.futures import ThreadPoolExecutor, TimeoutError
import contextvars
from datetime import datetime, timezone
import hashlib
import json
import logging
import re
import sqlite3
from pathlib import Path
import threading
import time
import uuid
from typing import Annotated, Literal

from .paging import Limit, Offset
from fastapi.responses import Response
from fastapi import APIRouter, File, Header, Query, Request, UploadFile
from PIL import Image
from pydantic import BaseModel, Field, StringConstraints, field_validator

from backend.assistant.catalogue import policy
from . import calibration, decision_records, designation, drift_watch, field_evidence, inspection, inspection_region, line_commissioning, line_keys, model_binding, pass_invariant, review_claims, routes, store, verdicts
from . import carried as repeats
from .errors import ApiV2Error, not_found
from .decision_reasons import DecisionReason, reason_details
from .decision_records import CarriedDecision, SourceDecisionChanged
from .display_names import model_reference
from .original_input import require_original_bytes

router = APIRouter(prefix="/projects/{project_id}")
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="line-inspection")
_slot = threading.BoundedSemaphore(1)
_held = {"since": None}  # when the worker was last taken; None while it is free
# Twice the longest wait a request may ask for (timeoutSeconds): nobody waits for that photo any more.
STUCK_SECONDS = 60
STUCK = ("라인 검사 작업이 1분 넘게 끝나지 않아 들어오는 사진을 모두 재검으로 보냅니다. "
         "서버 관리자에게 서비스 재시작을 요청하십시오.")
_PROCESS_INSTANCE = uuid.uuid4().hex
log = logging.getLogger(__name__)
# Refusals answered as HTTP errors (never recorded as a 재검 decision): the request itself is not acceptable.
REFUSALS = ("derived_image", "synthetic", "unsupported_model", "model_not_designated")
SAME_PHOTO_OTHER_PART = "same_photo_other_part"   # a person's verdict is not carried to a named part
# A pass recorded, but the comparison before its first answer could not be made: the answer is re-check.
UNCONFIRMED_ANSWER = "answer_unconfirmed"
# One person passed a line photo that the two-person confirmation selected; it waits for a different person.
SECOND_CHECK_PENDING = "second_check_pending"


class ChangedAfterFirstReply(BaseModel):
    """A resend is answered with the record's current decision. This says what the first reply was."""
    firstVerdict: str
    firstReasons: list[str]
    changedAt: str | None = None


class LineDecision(BaseModel):
    fieldAssignment: dict | None = None
    approximatePart: bool | None = None
    # 이 요청 키로 서버가 저장한 부품 번호. 처음 응답과 재전송의 응답에 똑같이 담긴다. 보내지 않았으면 null.
    # 호출한 쪽은 자신이 보낸 번호와 같은지 확인한 뒤에만 합격을 쓴다.
    partId: str | None = None
    # The commissioning run this request named: recorded apart from production (line_commissioning).
    commissioningRun: str | None = None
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
    sourceDecisionChanged: SourceDecisionChanged | None = None
    regionDecisions: list[dict] = []
    changedAfterFirstReply: ChangedAfterFirstReply | None = None

    @field_validator("overrideHistory", mode="before")
    @classmethod
    def _shown(cls, value):
        # An earlier version's entry that cannot be read is answered as such (X10); the record keeps it.
        return decision_records.shown_history(value) if isinstance(value, list) else value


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
        raise ApiV2Error(409, "line_model_mode", "‘사진과 이름표’에서 양품 이름표를 지정한 뒤 라인 검사를 시작하십시오.")


def _take():
    if not _slot.acquire(blocking=False):
        return False
    _held["since"] = time.monotonic()
    return True


def _release(slot):
    _held["since"] = None
    slot.release()


def _stuck():
    """Read by the status of every line (operations_status), so people see it without another photo arriving."""
    since = _held["since"]
    return since is not None and time.monotonic() - since >= STUCK_SECONDS


def _line_status(*args):
    """Note a line's error, or that it works again. This is kept in another store than the decision: failing to write
    it never changes the verdict or the reason of a photo, and never keeps its decision from being recorded."""
    try:
        line_keys.set_error(*args)
    except sqlite3.Error:
        log.warning("Line status was not written", exc_info=True)


def prepare_line_model(request, project, model_id):
    from backend.engine import model_files
    _require_line_role(store.metadata(project)[0])
    routes._model(request, project, model_id, kind="inspection")
    root = Path(project["models_dir"]) / model_id
    if "created_at" not in store.job_entry(project, model_id):
        raise ValueError("training_history_unavailable")
    # A job can keep its creation time while its files change. What is compared here is what judges the photo.
    # The kind of the model, its criterion and the evaluation the criterion rests on come from the same read.
    files = model_binding.load(project, model_id)
    with model_files.using(files):
        runtime = model_files.bind(inspection.open_runtime(project, model_id), files)
        identity = inspection.carry.runtime_identity(root, files)
        spec = inspection.freeze_policy(project, model_id)
    if spec["mode"] == "sorting":
        raise ApiV2Error(409, "line_model_mode", "양품과 불량을 판정하는 운영 모델을 지정하십시오.")
    if spec["policy"] is None:
        raise ValueError("policy_unavailable")
    return dict(spec, modelFingerprint=files.digest, modelFiles=files), runtime, identity


@router.post("/inference-keys/{kid}/resume", response_model=bool, openapi_extra=policy("direct"))
def resume_inference_key(project_id: str, kid: str, request: Request):
    project = routes._project(request)
    if not _take():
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
        _release(_slot)
    return True


def evaluate(request, project, model_id, data, name):
    from backend.engine import model_files
    root = Path(project["models_dir"]) / model_id
    model_binding.finish_evaluation(project, model_id)
    stamp = inspection.carry.runtime_stamp(root)
    spec, runtime, identity = prepare_line_model(request, project, model_id)
    files = spec.pop("modelFiles", None)
    state = spec["policyState"]
    facts = spec["policy"]
    with model_files.using(files):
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
    if stamp is None or inspection.carry.runtime_stamp(root) != stamp:
        # The model files or the accelerated runtime changed while this photo was judged. No identity is recorded,
        # and only a reject stands: it is the answer of the files that were compared.
        identity = None
        same = model_binding.unchanged(project, model_id)  # noted in the project record whatever this photo's verdict is
        if verdict == "OK":
            verdict, reason = "REVIEW", "changed_evidence" if same else model_binding.REASON
    region_decisions = []
    source_run = carried = check = pixels = None
    directory = inspection.home(project)
    if not result.get("processingError"):
        # Also in a project that only answers the line: what people said on the same picture, in an
        # inspection or on another line record, holds this answer too (``repeats.standing``).
        repeats.ensure(project)
        deleted = inspection.deleted_run_ids(store.metadata(project)[0])
        previous = (inspection.carry.history(directory / ".line", spec["createdAt"], deleted=deleted)
                    if directory.is_dir() else {})
        details = inspection.carry.evidence(data, spec, result, identity)
        pixels = details["pixels"]
        matches = [previous[k] for k in (("pixels", details["pixels"]), ("name", name)) if k in previous]
        if matches:
            # Holds and reviewed regions follow the earlier inspection.
            _, source, old, _, _, _ = max(matches, key=lambda entry: entry[0])
            inspection.carry.inherit(details, (old, None), source)
        # The decision is repeated only while every person's current decision on these pixels agrees.
        check = dict(pixels=details["pixels"], fingerprint=details["fingerprint"], name=name)
        with decision_records.connection(store.v2_dir(project)) as db:
            word = repeats.standing(db, deleted=deleted, trial=False, sorting=False,
                                    state=store.metadata(project)[0], **check)
        inherited = repeats.apply(project, details, word)
        if details["needsReview"]:
            verdict, reason = "REVIEW", "changed_evidence"
        elif inherited and inherited[0] in inspection.LABEL:
            verdict, reason = inherited[0], "operator_decision"
            source_run = details.get("sourceRun")
            carried = dict(sourceRun=source_run, decision=inherited[0], reviewer=inherited[1], reviewedAt=inherited[2])
        if matches or word["kind"]:
            region_decisions = details["regions"]
    if pixels is None:
        # Taken here once: whoever asks later for this picture compares this and decodes no stored photo.
        try:
            pixels = inspection.carry.pixel_identity(data)
        except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
            pass
    from .drift import measurement
    from .field_evidence import photo_score, score_valid, would_pass
    valid = score_valid(result, spec)
    # The files that judged this photo, also where only a reject or a re-check came of it (model_binding.pass_stop).
    return dict(modelFingerprint=spec.get("modelFingerprint"), photoPixels=pixels, modelWouldPass=bool(result.get("verdict") == "OK" or result.get("heldModelGood")) and not result.get("processingError"),
                **({"prediction": result["prediction"]} if isinstance(result.get("prediction"), str) else {}),
                fieldPhotoScore=photo_score(result, spec) if valid else None, fieldScoreValid=valid,
                wouldPass=would_pass(result, spec) if valid else None, inputStats=measurement(data), modelVerdict=result.get("verdict"), score=result.get("confidence",result.get("score")), **{k:result[k] for k in ("alignment","upright") if k in result},decisionSourceRun=source_run, carriedDecision=carried, carriedCheck=check if carried else None, linePixels=pixels, regionDecisions=region_decisions,modelVersion=facts["modelCreatedAt"], policy=facts, policyVersion=inspection.carry.digest(facts),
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


def contradicted(project, db, data, name, line=None):
    """Does a person's decision on this same photo stand against a pass: in an inspection of it, a repeat of
    it, or another line record of it (``line`` is the record asking)? A pass that waits for its second person
    is no decision yet: it stands against the pass as well."""
    try:
        pixels = inspection.carry.pixel_identity(data) if data else None
    except (OSError, SyntaxError, ValueError):
        pixels = None
    if not pixels and name is None:
        return False
    repeats.ensure(project)
    state = store.metadata(project)[0]
    word = repeats.standing(db, pixels, name, trial=False, sorting=False, line=line, state=state,
                            deleted=inspection.deleted_run_ids(state))
    return verdicts.against_pass(word)


def current_answer(project, first, *, data=None, name=None):
    """What the record of an already answered request says now.

    Safety wins over idempotency: once a person has decided the record, a resend with the same request key
    gets that decision, never the first reply as if nothing had happened, and is told that it changed.

    When that person takes their own decision back, the record's automatic decision answers again. An
    automatic pass does so only while nobody who decided this photo in an inspection says otherwise:
    with such a decision standing, the resend is answered as a review, and the record itself stops being
    a pass at that moment (it waits for a person and the project is told, like any withdrawn line pass).
    """
    with decision_records.connection(store.v2_dir(project)) as db:
        row = db.execute("select body from mes.decisions where id=?", (first["decisionId"],)).fetchone()
    if row is None:
        if first["verdict"] == "합격":
            # The pass cannot be compared with its record any more.
            raise ApiV2Error(409, "decision_record_missing",
                             "이 요청의 결정 기록을 찾을 수 없습니다. 새 요청 키로 사진을 제출하십시오.")
        return first
    current = json.loads(row[0])
    history = current.get("overrideHistory") or []
    if current.get("verdict") == "합격":
        # A pass is answered only when what stands on the record, derived again now from its history and the
        # current facts, is a pass: what a repeat repeated still stands, and the model's own pass is not
        # contradicted by a person's decision on the same photo. A new request for this photo would be held
        # by such a decision; a resend is not answered more leniently.
        repeats.ensure(project)  # before the ledger is reserved below
        with store.project_lock(project), decision_records.connection(store.v2_dir(project)) as db:
            db.execute("begin immediate")
            state = store.metadata(project)[0]
            row = db.execute("select body from mes.decisions where id=?", (first["decisionId"],)).fetchone()
            stored = json.loads(row[0]) if row else {}
            if data and stored.get("decisionId"):
                # The request key binds these bytes to the record: a record stored before its picture was
                # kept with it learns it now, so that a person's later word on it reaches the same picture
                # sent under any other key (``repeats.line_word``).
                try:
                    repeats.line_pixels(db, stored, inspection.carry.pixel_identity(data))
                except (OSError, SyntaxError, ValueError):
                    pass
            if stored.get("verdict") == "합격":
                own = not stored.get("carriedDecision") and (
                    stored.get("humanVerdict") is None
                    or bool((verdicts.line(stored)["standing"]["decision"] or {}).get("confirms")))
                against = own and contradicted(project, db, data, name, line=stored.get("decisionId"))
                if against:
                    # The line was told to pass this part and a person has rejected the same photo: the record
                    # waits for a person, with the photo, and the project is told.
                    repeats.keep_line_photo(db, stored, data)
                repeats.settle_line(db, project, stored, deleted=lambda: inspection.deleted_run_ids(state),
                                    contradicted=against)
            current, history = stored, stored.get("overrideHistory") or []
    if (current.get("sourceDecisionChanged") or {}).get("carriedDecision") and not history:
        # The pass this request was answered with repeated a person's decision that has since changed. The
        # record waits for a person; the line is told to send the photo again.
        raise ApiV2Error(409, "source_decision_changed",
                         "이어받은 판정의 원래 판정이 바뀌었습니다. 새 요청 키로 사진을 제출하십시오.")
    reasons = current.get("reasons") or []
    verdict = current.get("verdict")
    unchanged = not history and verdict == first["verdict"]
    if unchanged:
        return first
    return dict(first, verdict=verdict, reasons=reasons,
                reasonDetails=reason_details(reasons, current.get("fieldAssignment")), overrideHistory=history,
                decisionSourceRun=current.get("decisionSourceRun"), carriedDecision=current.get("carriedDecision"),
                regionDecisions=current.get("regionDecisions") or [],
                changedAfterFirstReply=dict(firstVerdict=first["verdict"], firstReasons=first.get("reasons") or [],
                                            changedAt=history[-1].get("at") if history and isinstance(history[-1], dict)
                                            else None))


def automatic_pass_held(project, state, model_id, policy):
    """Why a new request scored by this model would not pass automatically now, or None: the stored evaluation no
    longer allows an automatic pass (``designation.pass_criterion``), or the inspection region changed or is held.
    These are the questions ``record_line`` asks of a new request; a resend of the model's own pass asks them too,
    so that it never passes where a new request for the same photo would be held."""
    criterion = designation.pass_criterion(state, model_id, designation.stored_pass_facts(project, state, model_id))
    if criterion["rule"] == "held":
        return "pass_candidate_held"
    frozen = ((policy or {}).get("inspectionRegion") or {}).get("digest", inspection_region.digest_of(None))
    if (frozen != inspection_region.digest_of(state.get(inspection_region.KEY))
            or inspection_region.held(project, model_id, state)):
        return inspection_region.CHANGED_REASON
    return None


def still_carried(db, state, item, check):
    """Does everyone who decided this photo still say what this answer repeats? Returns the decision it repeats."""
    if not check:
        return None
    word = repeats.standing(db, deleted=inspection.deleted_run_ids(state), trial=False, sorting=False, state=state,
                            **check)
    if (word["kind"] == "carry" and word["decision"] == item["carriedDecision"]["decision"]
            and word["row"]["run"] == item["carriedDecision"]["sourceRun"]):
        return word["row"]
    return None


def record_line(project, item, key=None, *, group=None, data=None, part_id=None, received_at=None,
                admission=None, normal_revision=None, rule_revision=None, commissioning=None):
    """``commissioning``: the run of an open commissioning window. The answer is derived exactly as below,
    without audit sampling, then every production write of this request is rolled back and the answer is
    kept in the commissioning records only."""
    # Publish the decision before a competing designation, or recheck under its new authority.
    check = item.pop("carriedCheck", None)
    pixels = item.pop("linePixels", None)
    with store.project_lock(project), decision_records.connection(store.v2_dir(project)) as db:
        db.execute("begin immediate")
        state = store.metadata(project)[0]
        original = still_carried(db, state, item, check) if item.get("carriedDecision") else None
        held_now = False
        if item.get("carriedDecision") and not original:
            # The original was changed or contradicted while this photo was being scored.
            item.update(verdict="재검", reasons=["changed_evidence"], decisionSourceRun=None, carriedDecision=None,
                        regionDecisions=[])
            check = None
        elif item["verdict"] == "합격" and not item.get("carriedDecision") and pixels:
            # The model's own pass, compared again in the transaction that records it: a person's reject (or
            # a pass waiting for its second person, or a line record waiting for a person) saved on the same
            # picture since the photo was scored holds it, as it would have held it then.
            word = repeats.standing(db, pixels, item.get("name"), trial=False, sorting=False, state=state,
                                    deleted=inspection.deleted_run_ids(state))
            if verdicts.against_pass(word):
                item.update(verdict="재검", reasons=["changed_evidence"], regionDecisions=[])
                held_now = True
        drift_held = drift_watch.overlaps(state, item["modelId"], received_at)
        reentry = designation.reentry_at(state, item["modelId"])
        config = (item.get("policy") or {}).get("fieldConfig")
        crossed = bool(admission and inspection.watch_designation(state) != admission)
        role_changed = normal_revision is not None and normal_revision != state.get("normalRevision", 0)
        rule_changed = rule_revision is not None and rule_revision != state.get("passRuleRevision", 0)
        # A scored line review needs a photo even when this model has no field sampling policy.
        # Timeouts and failed inputs must never become entries that can be accepted here.
        keep_for_review = held_now or bool(item.get("fieldScoreValid") and item.get("modelVerdict") in inspection.LABEL)
        if (not crossed and not role_changed and not rule_changed and config and data and item.pop("fieldScoreValid", False) and type(item.get("wouldPass")) is bool
                and item.get("modelVerdict") in inspection.LABEL):
            hashes, groups, known = field_evidence.excluded_inputs(project, item["modelId"])
            config = field_evidence.current_controls(config, state, enforce_designation=True)
            config["inputsKnown"] = known
            config["driftHeld"] = drift_held or config.get("driftHeld", False)
            field_evidence.sync_reviews(db, state)
            assignment = field_evidence.assign(db, config, item["photoHash"], group, "line",
                field_evidence.fingerprint(data), not known or item["photoHash"] in hashes or group in groups,
                item.pop("wouldPass"), photo_score=item.pop("fieldPhotoScore", item.get("score")),
                approximate=part_id is None, received_at=received_at, rejected=item.get("modelVerdict") == "NG",
                audit=commissioning is None)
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
        if drift_held and (item["verdict"] == "합격" or item["reasons"] == ["pass_candidate_held"]):
            item.update(verdict="재검", reasons=[field_evidence.DRIFT_HOLD], decisionSourceRun=None,
                        carriedDecision=None, regionDecisions=[])
            if "fieldAssignment" in item:
                item["fieldAssignment"]["automaticPass"] = False
            keep_for_review = True
        if part_id is not None and item.get("carriedDecision"):
            # A person decided this picture for another part (an inspected photo has no part number). On the
            # line a person's verdict is never given to a part it was not made for: the same picture arriving
            # for a named part is itself a sign of a stuck or repeating camera, so a person checks the part.
            item.update(verdict="재검", reasons=[SAME_PHOTO_OTHER_PART], decisionSourceRun=None,
                        carriedDecision=None, regionDecisions=[])
            if "fieldAssignment" in item:
                item["fieldAssignment"]["automaticPass"] = False
            keep_for_review = True
        was_pass = item["verdict"] == "합격"
        pass_invariant.enforce_line(item, project["task"])
        if was_pass and item["verdict"] == "재검" and item.get("carriedDecision"):
            # The invariant took back a pass that repeated a person's decision: like the carried-decision rule's own
            # withdrawal (above), the answer then repeats nothing and waits for a person.
            item.update(decisionSourceRun=None, carriedDecision=None, regionDecisions=[])
        if item["verdict"] == "재검":
            keep_for_review = keep_for_review or (item.get("reasons") or [None])[0] in (
                pass_invariant.HELD, model_binding.REASON)
        if keep_for_review and item["verdict"] == "재검" and data and item.get("photoHash"):
            db.execute("create table if not exists mes.field_images(digest text primary key, data blob not null)")
            mark_image_writes(db)
            db.execute("insert or ignore into mes.field_images values(?,?)", (item["photoHash"], data))
            item["fieldImageAvailable"] = True
        if normal_revision is not None:
            item["normalRevision"] = normal_revision
        if rule_revision is not None:
            item["passRuleRevision"] = rule_revision
        if commissioning is not None:
            # Nothing of a commissioning request enters production history: no decision, unit, photo,
            # statistic or notification. Only the answer is kept, as a commissioning record.
            db.rollback()
            line_commissioning.record(db, item, commissioning)
            return
        decision_records.save(db, item)
        repeats.line_pixels(db, item, pixels)
        if original and item.get("carriedDecision") and item["verdict"] == "합격":
            # The part goes on because of a person's decision. Should that decision change, this record is
            # found again: it stops counting as a pass and a person is asked to check the part.
            repeats.record_line_copy(db, item, original, check, data)
        if key is not None:
            # A resend is answered from this copy. Keep what is needed to compare a repeated decision again.
            cached = dict(item, carriedCheck=check) if check and item.get("carriedDecision") else item
            db.execute("update mes.line_requests set decision=? where key=?", (json.dumps(cached), key))



@router.post("/models/{model_id}/infer", response_model=LineDecision, openapi_extra=policy("direct", upload="file"))
def infer(project_id: str, model_id: str, request: Request, file: UploadFile = File(...),
          timeoutSeconds: float = Query(default=5, gt=0, le=30),
          idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
          bundleId: Annotated[str | None, Query(min_length=1, max_length=128)] = None,
          partId: Annotated[str | None, Query(min_length=1, max_length=128)] = None,
          commissioningRun: Annotated[str | None, Query(pattern=r"^[0-9a-f]{16}$")] = None):
    if not getattr(request.state, "line_key_id", None):
        raise ApiV2Error(401, "key_required", "라인 키가 필요합니다.")
    project = routes._project(request)
    requested_model = model_id
    key_id = request.state.line_key_id
    key_folder = Path(project["project_dir"]).parent
    commissioning = None
    if commissioningRun is not None:
        with decision_records.connection(store.v2_dir(project)) as db:
            open_now = line_commissioning.live(db, commissioningRun, key_id)
        if not open_now:
            return _commissioning_closed(project, project_id, model_id, file, partId, commissioningRun)
        commissioning = commissioningRun
        # A commissioning request is never a production request: no request key is reserved or replayed.
        idempotency_key = None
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
    # Which line sent this record: the key's number and the equipment name it had at this moment. A person who
    # must find the part of a record without a photo starts there. Records of earlier versions have none.
    item["lineKey"] = dict(id=key_id, name=line_keys.key_name(key_folder, key_id))
    item["designationRevision"] = admission[1]  # stored with the decision, like the model files (model_binding.pass_stop)
    data = None
    reserved = False
    future = None
    unscored = None

    def failed(reason):
        # Any failure after scoring and before the answer is recorded answers re-check, never the scored
        # verdict: the item is put back as it was before scoring, with the failure as its reason.
        if unscored is not None:
            item.clear()
            item.update(unscored)
        item.update(verdict="재검", reasons=[reason])

    try:
        data = file.file.read(routes.MAX_FILE_BYTES + 1)
        require_original_bytes(data)
        if data and len(data) <= routes.MAX_FILE_BYTES and commissioning is None:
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
                check = replay.pop("carriedCheck", None)
                # The part number is part of what this key was reserved with (the fingerprint compared
                # above), so the one sent now is the one stored: a record kept without it still says it.
                if partId and not replay.get("partId"):
                    replay["partId"] = partId
                replay = current_answer(project, replay, data=data, name=name)
                if replay["verdict"] == "합격" and replay.get("carriedDecision"):
                    with decision_records.connection(store.v2_dir(project)) as db:
                        kept = still_carried(db, store.metadata(project)[0], replay, check)
                    if not kept:
                        raise ApiV2Error(409, "source_decision_changed",
                                         "이어받은 판정의 원래 판정이 바뀌었습니다. 새 요청 키로 사진을 제출하십시오.")
                if (normal_revision is not None and replay["verdict"] == "합격"
                        and replay.get("normalRevision", 0) != store.metadata(project)[0].get("normalRevision", 0)):
                    raise ApiV2Error(409, "normal_label_changed", "양품 이름표가 바뀌었습니다. 새 요청 키로 사진을 제출하십시오.")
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
                if replay["verdict"] == "합격" and drift_watch.overlaps(
                        store.metadata(project)[0], replay["modelId"], received.timestamp()):
                    raise ApiV2Error(409, "drift_hold", "변화 감지로 자동 합격을 보류했습니다. 새 요청 키로 사진을 제출하십시오.")
                if (replay["verdict"] == "합격" and not replay.get("decisionSourceRun")
                        and not replay.get("overrideHistory")):
                    # The model's own pass is repeated only while a new request could still pass automatically.
                    held = automatic_pass_held(project, store.metadata(project)[0], replay["modelId"],
                                               replay.get("policy"))
                    if held:
                        raise ApiV2Error(409, held, "자동 합격 근거가 바뀌었습니다. 새 요청 키로 사진을 제출하십시오.")
                return replay
            reserved = True
        if len(data) > routes.MAX_FILE_BYTES:
            item.update(reasons=["too_large"])
        else:
            item["photoHash"] = hashlib.sha256(data).hexdigest()
            routes.require_model_kind(project, model_id, kind="inspection")
            if not follows_designation:
                designation.require_designated(project, model_id, "line")
            if _take():
                try:
                    future = _executor.submit(contextvars.copy_context().run, evaluate, request, project, model_id, data, name)
                except BaseException:
                    _release(_slot)
                    raise
                scored = future.result(timeout=timeoutSeconds)
                unscored = dict(item)
                item.update(scored)
                if commissioning is None:
                    _line_status(key_folder, key_id, received.timestamp(), None)

            else:
                item.update(reasons=["inference_busy"])
    except TimeoutError:
        if idempotency_key is not None and not reserved:
            raise
        failed("timeout")
    except ApiV2Error as exc:
        if commissioning is None and follows_designation and exc.code in ("unsupported_model", "model_deleted", "model_not_ready",
                                               "training_history_unavailable", "engine_error", "line_model_mode", "not_found"):
            _line_status(key_folder, key_id, received.timestamp(), exc.message)
        if reserved and exc.code in REFUSALS:
            with decision_records.connection(store.v2_dir(project)) as db:
                db.execute("delete from mes.line_requests where key=? and decision is null", (idempotency_key,))
        if (idempotency_key is not None and not reserved) or exc.code in REFUSALS:
            raise
        failed(exc.code)
    except Exception:
        if idempotency_key is not None and not reserved:
            raise
        failed("processing_failed")
        if commissioning is None and follows_designation:
            _line_status(key_folder, key_id, received.timestamp(), "운영 모델을 불러올 수 없습니다.")
    finally:
        # Resume must wait for the error write as well as the worker. After a timeout
        # the worker may still be evaluating, so only release on actual completion.
        if future is not None:
            future.add_done_callback(lambda unused, slot=_slot: _release(slot))
    try:
        item["modelDisplayName"] = model_reference(project, model_id)
    except ApiV2Error:
        item["modelDisplayName"] = "학습 모델"
    item["approximatePart"] = partId is None
    if partId:
        item["partId"] = partId
    try:
        record_line(project, item, idempotency_key, group=partId or bundleId, data=data, part_id=partId,
                    received_at=received.timestamp(), admission=admission if follows_designation else None,
                    normal_revision=normal_revision, rule_revision=rule_revision, commissioning=commissioning)
    except Exception as exc:
        # The record's transaction did not commit (a locked ledger, for one): nothing of this answer is kept, so
        # no verdict is given. The request key is released, so the same request sent again is decided again
        # instead of waiting on this process for good.
        if reserved:
            try:
                with decision_records.connection(store.v2_dir(project)) as db:
                    db.execute("delete from mes.line_requests where key=? and decision is null", (idempotency_key,))
            except Exception:
                logging.exception("A line request key could not be released")
        if isinstance(exc, ApiV2Error):
            raise
        logging.exception("A line decision could not be recorded")
        raise ApiV2Error(503, "decision_pending",
                         "판정을 기록하지 못했습니다. 같은 요청 키와 사진으로 다시 보내십시오.") from exc
    if item["verdict"] == "합격" and commissioning is None:
        # Between the record's commit and this answer a person may have decided the record, or the same picture
        # in an inspection or another line record. The first answer is derived exactly as a resend of this
        # request would be (``current_answer``: the record as it stands, and a person's decision on the same
        # picture anywhere). A pass is answered only when that comparison could be made: when it cannot (a
        # locked or unreadable ledger), the answer is re-check, never the pass from memory.
        try:
            answer = current_answer(project, item, data=data, name=name)
        except ApiV2Error:
            raise
        except Exception:
            logging.exception("A line pass could not be compared again before its answer")
            return dict(item, verdict="재검", reasons=[UNCONFIRMED_ANSWER],
                        reasonDetails=reason_details([UNCONFIRMED_ANSWER], item.get("fieldAssignment")),
                        decisionSourceRun=None, carriedDecision=None, regionDecisions=[])
        # Checks that only a pass needs before it leaves (a stop, an expiry) go here, on ``answer``.
        return answer
    return item


def _commissioning_closed(project, project_id, model_id, file, part_id, run):
    """A request that names a commissioning run outside its window: 재검, recorded apart from production."""
    data = file.file.read(routes.MAX_FILE_BYTES + 1)
    item = dict(decisionId=uuid.uuid4().hex, time=datetime.now(timezone.utc).isoformat(), project=project_id,
                source="api", modelId=model_id, modelVersion=None, policyVersion=None, policy=None,
                name=Path(file.filename or "photo").name, photoHash=hashlib.sha256(data).hexdigest(),
                verdict="재검", reasons=[line_commissioning.CLOSED_REASON], regions=[], overrideHistory=[],
                approximatePart=part_id is None)
    if part_id:
        item["partId"] = part_id
    item["reasonDetails"] = reason_details(item["reasons"])
    with decision_records.connection(store.v2_dir(project)) as db:
        line_commissioning.record(db, item, run)
    return item


@router.post("/line-commissioning", openapi_extra=policy("direct", line_commissioning.WindowRequest))
def line_commissioning_window(project_id: str, body: line_commissioning.WindowRequest,
                              request: Request) -> line_commissioning.Window:
    """Open, renew or close this line key's commissioning window (line key only)."""
    if not getattr(request.state, "line_key_id", None):
        raise ApiV2Error(401, "key_required", "라인 키가 필요합니다.")
    project = routes._project(request)
    key_id = request.state.line_key_id
    name = line_keys.key_name(Path(project["project_dir"]).parent, key_id)
    with decision_records.connection(store.v2_dir(project)) as db:
        return line_commissioning.change(db, key_id, name, body.run, body.seconds)


_readable = set()  # (ledger file, digest, mark of its last write) of the kept photos this process has read and decoded once
_readable_guard = threading.Lock()


def _photo_fault(data, digest):
    """None when ``data`` is the photo that was judged and it can be decoded, else the refusal."""
    from io import BytesIO
    from PIL import Image
    from .original_input import require_original

    if not isinstance(data, bytes) or hashlib.sha256(data).hexdigest() != digest:
        return ApiV2Error(409, "review_origin_changed", "검사 당시의 사진과 다릅니다. 원본을 다시 확인하십시오.")
    try:
        with Image.open(BytesIO(data)) as image:
            require_original(image)
            image.verify()
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        return ApiV2Error(409, "review_origin_missing", "검사 사진을 읽을 수 없습니다. 원본을 다시 확인하십시오.")
    return None


def _ledger(db):
    return next((row[2] for row in db.execute("pragma database_list").fetchall() if row[1] == "mes"), None)


def mark_image_writes(db):
    """Let the ledger give a kept photo a new mark in every transaction that writes it or gives its name to other
    bytes, whoever writes. Photos kept before get their first mark here, so none stays without one."""
    if db.execute("select 1 from mes.sqlite_master where name='field_image_rewritten'").fetchall():
        return
    own = not db.in_transaction
    db.execute("create table if not exists mes.field_image_writes(digest text primary key, n integer not null)")
    db.execute("drop trigger if exists mes.field_image_updated")  # it did not see a change of the name alone
    db.execute("""insert or ignore into mes.field_image_writes(digest,n) select digest,random() from mes.field_images
                  where digest is not null""")
    for event, name in (("insert", "field_image_added"), ("update of digest,data", "field_image_rewritten")):
        db.execute(f"""create trigger if not exists mes.{name} after {event} on field_images begin
            insert into field_image_writes values(new.digest,random())
            on conflict(digest) do update set n=excluded.n; end""")
    if own:
        db.commit()


def _review_bytes(db, item):
    """Bind the photo being shown or confirmed to the exact retained input."""
    digest = item.get("photoHash")
    if (not digest or not item.get("fieldImageAvailable") or
            not db.execute("select 1 from mes.sqlite_master where name='field_images'").fetchone()):
        raise not_found("현장 검사 사진")
    row = db.execute("select data from mes.field_images where digest=?", (digest,)).fetchone()
    if not row:
        raise not_found("현장 검사 사진")
    data = row[0]
    fault = _photo_fault(data, digest)
    if fault:
        raise fault
    return data


def unreadable_photos(db, digests):
    """Which of the kept line photos named by ``digests`` cannot be shown or compared any more (gone, not
    the bytes that were judged, or not decodable): the same answer as ``_review_bytes``, for the review
    queue. A photo that was read once is read again only after another write of it, which the ledger marks
    (a replaced photo can have the same length); one that fails is read every time.
    Every statement is read to its end, so the ledger can be detached afterwards."""
    ledger = _ledger(db)
    has_images = bool(db.execute("select 1 from mes.sqlite_master where name='field_images'").fetchall())
    bad = set()
    counted = has_images
    if has_images:
        try:
            mark_image_writes(db)
        except sqlite3.OperationalError:
            counted = False  # the ledger is busy or read-only: read every photo this time
    for digest in digests:
        key = None
        if counted and digest:
            writes = db.execute("select n from mes.field_image_writes where digest=?", (digest,)).fetchall()
            # No mark on either side says nothing about the bytes: such a photo is read every time.
            key = (ledger, digest, writes[0][0]) if writes else None
            with _readable_guard:
                known = key is not None and key in _readable
            if known and db.execute("select 1 from mes.field_images where digest=?", (digest,)).fetchall():
                continue
        rows = (db.execute("select data from mes.field_images where digest=?", (digest,)).fetchall()
                if has_images and digest else [])
        if not rows or _photo_fault(rows[0][0], digest):
            bad.add(digest)
        elif key:
            with _readable_guard:
                _readable.add(key)
    return bad


def decision_basis(db, item):
    """``(basis, unreadable)``: what a person decides this record on right now.

    As ``confirmation_basis``, except that a kept photo which cannot be read any more is no photo to decide
    on: the record is then decided like one whose photo was not kept (``part``), and ``unreadable`` says why."""
    basis = confirmation_basis(item)
    if basis == "photo":
        try:
            _review_bytes(db, item)
        except ApiV2Error:
            return "part", True
    return basis, False


class LineConfirmation(BaseModel):
    expectedClaim: review_claims.ClaimGuard = None
    revision: int
    verdict: Literal["OK", "NG"] | None
    # A pass on a record whose photo was not kept: the person states that the part itself was checked,
    # and how. Both are required for such a pass and are stored with the decision.
    partChecked: bool = False
    note: str = Field(default="", max_length=1000)
    # How long the photo (or the part-check form of a record without one) was on screen before the decision (ms).
    visibleMs: int | None = Field(default=None, ge=0, le=86_400_000)


def confirmation_basis(item):
    """Can a person decide this line record, and on what. The one rule of the confirmation route, the
    review queue and the assistant.

    ``photo``: the photo the line sent was kept. It is shown, and its bytes are compared with the record
    before a decision is taken. ``part``: no photo was kept, and the record is an automatic answer with
    its field assignment or a withdrawn pass. The part itself is checked: a reject is recorded as it is, a
    pass needs the person's statement and note. ``None``: nothing a person can decide (a request that was
    never scored, another kind of record)."""
    if not isinstance(item, dict) or item.get("source") != "api":
        return None
    if item.get("fieldImageAvailable") is True:
        return "photo"
    if any(isinstance(item.get(key), dict) and item[key] for key in ("fieldAssignment", "sourceDecisionChanged")):
        return "part"
    return None


# The same rule over the stored records, for the queue (compared with the function above by a test).
BASIS_SQL = """CASE WHEN json_extract(body,'$.source') IS NOT 'api' THEN NULL
    WHEN json_type(body,'$.fieldImageAvailable')='true' THEN 'photo'
    WHEN (json_type(body,'$.fieldAssignment')='object' AND json_extract(body,'$.fieldAssignment')<>'{}')
      OR (json_type(body,'$.sourceDecisionChanged')='object' AND json_extract(body,'$.sourceDecisionChanged')<>'{}')
    THEN 'part' END"""
PART_CHECK = "사진이 보관되지 않은 기록입니다. 부품을 직접 확인했음을 표시하고 확인한 내용을 입력하십시오."
PART_CHECK_UNREADABLE = "보관한 사진을 읽을 수 없는 기록입니다. 부품을 직접 확인했음을 표시하고 확인한 내용을 입력하십시오."


def line_action(item, user, verdict, *, percent=0, decision_id=None, checked=False, note="", unreadable=False):
    """The entry a person's confirmation (``verdict``) or undo (None) appends to a line record's history,
    by the rules of ``verdicts``: an undo takes back the user's own action, or disputes someone else's; a
    different person's opinion on a pass that waits for a second person agrees with it or disputes it.
    ``item`` is only read. Raises the route's 409 when the action is not allowed."""
    item = dict(item, overrideHistory=list(item.get("overrideHistory") or []))
    repeats.keep_line_base(item)
    repeats.freeze_line(item)
    history = item["overrideHistory"]
    standing = verdicts.line(item)["standing"]
    pending = standing["decision"] if standing["kind"] == "pending" else None
    previous = item.get("humanVerdict")
    if previous is None and pending is not None:
        previous = pending["verdict"]
    event = dict(actor=user, at=datetime.now(timezone.utc).isoformat(), revision=len(history) + 1,
                 decision=verdict, previous=previous)
    if verdict is None:
        found = verdicts.undo_action(standing, user)
        if found is None and standing["kind"] == "legacy" and (standing["by"].get("state") or {}).get("humanVerdict"):
            # What an earlier version left: taking it back is a disagreement with it.
            found = verdicts.DISAGREE, standing["by"]["rev"]
            disputed = standing["by"]["state"]["humanVerdict"]
        else:
            disputed = (standing["top"] or {}).get("verdict")
        if found is None:
            raise ApiV2Error(409, "revision_conflict", "최신 판정을 다시 확인하십시오.")
        act = dict(kind=found[0], target=found[1])
        if found[0] == verdicts.DISAGREE:
            # Someone else's decision is not taken back: the record says it is a disagreement with it.
            act.update(verdict=disputed, via="undo")
            event.update(event="disagreement", act=act)
        else:
            event.update(event="undo", act=act)
        return event
    second = pending is not None and user != pending.get("actor")
    if pending is None and previous == verdict:
        raise ApiV2Error(409, "revision_conflict", "최신 판정을 다시 확인하십시오.")
    if pending is not None and not second and verdict == pending["verdict"]:
        # The same person can never supply both confirmations.
        raise ApiV2Error(409, "second_check_same_person",
                         "이미 판정한 사진입니다. 두 사람 확인 대상이므로 다른 사람이 확인해야 합니다.")
    if checked:
        event.update(partChecked=True, note=note)
    if unreadable:
        event["photoUnreadable"] = True  # decided without the photo: it could not be read
    kind, target, disputed = verdicts.decide_action(standing, user, verdict)
    if pending is None and kind == verdicts.DISAGREE:
        # Rule 2 of ``verdicts``: someone else's reject stands. This pass does not settle it; it is recorded
        # as a disagreement with it and the record waits, with both decisions shown, until the reject's own
        # author changes it or a manager settles it.
        event.update(event="disagreement", decision=None, opinion=verdict,
                     act=dict(kind=verdicts.DISAGREE, target=target, verdict=disputed, via="decide"))
        return event
    if second and verdict == pending["verdict"]:
        # A different person confirms: the pass stands from now on, as the decision of both.
        event.update(previous=None, secondCheck="agreed", firstReviewer=pending.get("actor"),
                     act=dict(kind=verdicts.AGREE, target=pending["rev"], verdict=verdict))
    elif second:
        # A different person says otherwise. Neither opinion decides the part: the record waits, as a
        # review, until a person settles it. The pass that waited keeps its place in the history.
        event.update(event="disagreement", decision=None, opinion=verdict, secondCheck="disagreed",
                     firstReviewer=pending.get("actor"),
                     act=dict(kind=verdicts.DISAGREE, target=pending["rev"], verdict=pending["verdict"], via="second"))
    else:
        # The same sampling as for inspection photos, drawn now, on the revision this decision makes. A
        # reject takes effect at once. A pass over an answer that already was a pass adds nothing to wait
        # for. A record that was drawn once stays drawn, whatever the sampling percentage is now (B4): taking
        # the pass back and passing again is no second draw, and lowering the percentage does not undraw it.
        drawn = any(isinstance(entry, dict) and entry.get("secondCheck") for entry in history)
        waits = bool(verdict == "OK" and item.get("verdict") != "합격"
                     and (drawn or (percent and review_claims.second_key("line", decision_id, event["revision"],
                                                                         percent))))
        if waits:
            event["secondCheck"] = "pending"
        event["act"] = dict(kind=verdicts.DECIDE, verdict=verdict, pending=waits)
        if (verdict == "OK" and not waits and item.get("verdict") == "합격" and not item.get("carriedDecision")
                and item.get("humanVerdict") is None):
            # The person confirms the model's own pass the line was given. Like that pass, the confirmation
            # gives way to a person's reject of the same picture elsewhere (``verdicts.line``).
            event["act"]["confirms"] = True
    return event


def undo_records(item, user):
    """What an undo by ``user`` would record on a line record: ``undo`` for their own decision,
    ``disagreement`` for anyone else's (it is not taken back), None when there is nothing to undo."""
    try:
        event = line_action(item, user, None)
    except ApiV2Error:
        return None
    return "disagreement" if event.get("event") == "disagreement" else "undo"


def after_undo(item, user):
    """What taking back the person's decision on a line record leaves (``OK``, ``NG``, ``REVIEW`` or the
    first answer), by the derivation the undo itself applies, as far as the record itself tells. The undo
    also compares a first pass with what people say about the photo now and can only be stricter."""
    try:
        event = line_action(item, user, None)
    except ApiV2Error:
        return {"합격": "OK", "불합격": "NG"}.get(item.get("verdict"), "REVIEW")
    after = dict(item, overrideHistory=list(item.get("overrideHistory") or []) + [event])
    repeats.keep_line_base(after)
    out = verdicts.line(after)
    if out["humanVerdict"] is not None:
        return out["humanVerdict"]
    return {"합격": "OK", "불합격": "NG"}.get(out["verdict"], "REVIEW")


@router.put("/line-decisions/{decision_id}/confirmation", openapi_extra=policy("write", LineConfirmation))
def confirm_line(project_id: str, decision_id: str, body: LineConfirmation, request: Request) -> LineDecision:
    project = routes._project(request)
    repeats.ensure(project)  # before the ledger is reserved below
    with store.project_lock(project), decision_records.connection(store.v2_dir(project)) as db:
        state = store.metadata(project)[0]
        claim = review_claims.active_claim(state, f"line/{decision_id}")
        review_claims.require_expected(claim, inspection.actor(request), body.expectedClaim)
        if claim.get("owner") not in (None, inspection.actor(request)):
            raise ApiV2Error(409, "claimed", "다른 사람이 검토 중입니다.")
        db.execute("begin immediate")
        row = db.execute("select body from mes.decisions where id=?", (decision_id,)).fetchone()
        item = json.loads(row[0]) if row else {}
        # A withdrawn pass can be decided even when its photo was not kept: the part itself was checked.
        basis = confirmation_basis(item)
        if basis is None:
            raise not_found("현장 검사")
        history = item["overrideHistory"]
        user = inspection.actor(request)
        if len(history) != body.revision:
            raise ApiV2Error(409, "revision_conflict", "최신 판정을 다시 확인하십시오.")
        inspection.refuse_hasty_pass(body.visibleMs, body.verdict == "OK")
        unreadable = False
        if basis == "photo" and body.verdict is not None:
            # The kept photo is compared with the record before a decision is taken. One that cannot be read
            # any more is no photo to decide on: the record is decided like one whose photo was not kept.
            basis, unreadable = decision_basis(db, item)
        # Nobody saw a photo of this part. Turning it into a pass says that the part itself was checked, and
        # how. Confirming a pass the line was already given makes nothing more lenient and needs no statement.
        checked = basis == "part" and body.verdict == "OK" and bool(body.partChecked and body.note.strip())
        event = line_action(item, user, body.verdict, percent=review_claims.percent(state),
                            decision_id=decision_id, checked=checked, note=body.note.strip(), unreadable=unreadable)
        if basis == "part" and body.verdict == "OK" and item.get("verdict") != "합격" and not checked:
            raise ApiV2Error(422, "part_check_required", PART_CHECK_UNREADABLE if unreadable else PART_CHECK)
        # Every action is appended to the record's history and what stands is derived from the whole history
        # and the current facts (``verdicts.line``). Nothing is restored from a saved earlier state.
        repeats.keep_line_base(item)
        repeats.freeze_line(item)
        was_pass = item.get("verdict") == "합격"
        if body.visibleMs is not None and body.verdict is not None:
            event["visibleMs"] = body.visibleMs   # appended with the action, never changed afterwards
        history.append(event)
        out, returned = repeats.derive_line(db, item, deleted=lambda: inspection.deleted_run_ids(state),
                                            task=project.get("task"))
        if body.verdict is None:
            event["decision"] = item.get("humanVerdict")   # what stands after it, as screens and reports show
            if out["standing"]["kind"] == "decided":
                standing = out["standing"]["decision"]
                event["restored"] = dict(actor=standing.get("actor"), at=standing.get("at"))
        repeats.store_line(db, project, item, out, alert=returned is not None, was_pass=was_pass)
        if getattr(request.state, "review_reader", None):
            for change in history:
                if isinstance(change, dict):
                    change.pop("visibleMs", None)
        return item


class LineSettlement(BaseModel):
    """A manager's settlement of a disagreement on a line record (``verdicts`` rule 2): the decision that
    stands from now on and why, both kept in the record's history."""
    revision: int = Field(ge=1)
    verdict: Literal["OK", "NG"]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


@router.put("/line-decisions/{decision_id}/settlement", openapi_extra=policy("write", LineSettlement))
def settle_line(project_id: str, decision_id: str, body: LineSettlement, request: Request) -> LineDecision:
    """A manager settles a disagreement on a line record (이견 정리) with a decision and a written reason."""
    project = routes._project(request)
    repeats.ensure(project)  # before the ledger is reserved below
    with store.project_lock(project), decision_records.connection(store.v2_dir(project)) as db:
        state = store.metadata(project)[0]
        db.execute("begin immediate")
        row = db.execute("select body from mes.decisions where id=?", (decision_id,)).fetchone()
        item = json.loads(row[0]) if row else {}
        if confirmation_basis(item) is None:
            raise not_found("현장 검사")
        history = item["overrideHistory"]
        if len(history) != body.revision:
            raise ApiV2Error(409, "revision_conflict", "최신 판정을 다시 확인하십시오.")
        repeats.keep_line_base(item)
        repeats.freeze_line(item)
        standing = verdicts.line(item)["standing"]
        if not verdicts.unsettled(standing):
            raise ApiV2Error(409, "nothing_to_settle", "정리할 이견이 없습니다. 최신 판정을 다시 확인하십시오.")
        disputed = (standing["by"] or {}).get("verdict") if standing["kind"] == "disputed" else item.get("humanVerdict")
        event = dict(actor=inspection.actor(request), at=datetime.now(timezone.utc).isoformat(),
                     revision=len(history) + 1, event="settlement", decision=body.verdict, previous=disputed,
                     reason=body.reason, act=dict(kind=verdicts.SETTLE, verdict=body.verdict))
        was_pass = item.get("verdict") == "합격"
        history.append(event)
        out, returned = repeats.derive_line(db, item, deleted=lambda: inspection.deleted_run_ids(state),
                                            task=project.get("task"))
        repeats.store_line(db, project, item, out, alert=returned is not None, was_pass=was_pass)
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
