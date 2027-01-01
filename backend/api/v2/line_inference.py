"""Synchronous production-line decisions with bounded admission and a fresh runtime per request."""
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from contextlib import contextmanager, nullcontext
import contextvars
import copy
import functools
from datetime import datetime, timezone
import hashlib
import json
import logging
import sqlite3
from pathlib import Path
import threading
import time
import uuid
from typing import Annotated, Literal, NamedTuple

from .paging import Limit, Offset
from fastapi.responses import Response
from fastapi import APIRouter, File, Header, Query, Request, UploadFile
from PIL import Image
from pydantic import BaseModel, Field, StringConstraints, field_validator

from backend import line_timing
from backend.assistant.catalogue import policy
from backend.kept_line_photos import mark_image_writes, unverified_photo, which_kept
from . import calibration, decision_records, designation, drift_gate, drift_watch, evaluation_newness, field_evidence, field_reviews, history_entries, inspection, inspection_region, line_answers, line_commissioning, line_flights, line_keys, line_originals, line_photo, line_stops, localization_gate, model_binding, pass_invariant, pass_releases, pass_stops, review_claims, routes, shown, store, stored_values, verdicts
from . import carried as repeats, seen_values
from .errors import ApiV2Error, not_found
from .decision_reasons import DecisionReason, reason_details
from .decision_records import CarriedDecision, SourceDecisionChanged
from .display_names import model_reference

router = APIRouter(prefix="/projects/{project_id}", route_class=line_photo.LineRoute)
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="line-inspection")
_slot = threading.BoundedSemaphore(1)
_resuming = threading.Lock()
_PROCESS_INSTANCE = uuid.uuid4().hex
# Refusals answered as HTTP errors (never recorded as a 재검 decision): the request itself is not acceptable.
REFUSALS = ("derived_image", "synthetic", "unsupported_model", "model_not_designated")
SAME_PHOTO_OTHER_PART = "same_photo_other_part"   # a person's verdict is not carried to a named part
# One person passed a line photo that the two-person confirmation selected; it waits for a different person.
SECOND_CHECK_PENDING = "second_check_pending"
# No pass while a hold or a person's reject of the project is waiting to be written (``line_stops``), or when what holds
# automatic pass could only be read after the request's own time.
STOP_UNCONFIRMED = "stop_unconfirmed"


class ChangedAfterFirstReply(BaseModel):
    """A resend is answered with the record's current decision. This says what the first reply was."""
    firstVerdict: str
    firstReasons: list[str]
    changedAt: str | None = None


class LineAnswer(BaseModel):
    """What a line is told of its request, first and on a resend: nothing that people did on the record
    (``decision_records.for_line``). ``carriedDecision``, ``sourceDecisionChanged`` and ``regionDecisions`` are empty there."""
    fieldAssignment: dict | None = None
    rejectSample: dict | None = None
    approximatePart: bool | None = None
    # 이 요청 키로 서버가 저장한 부품 번호. 처음 응답과 재전송의 응답에 똑같이 담긴다. 보내지 않았으면 null.
    # 호출한 쪽은 자신이 보낸 번호와 같은지 확인한 뒤에만 합격을 쓴다.
    partId: str | None = None
    # "unproven" when the request carried ``capture``: it is never answered a pass.
    capture: str | None = None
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
    decisionSourceRun: str | None = None
    carriedDecision: CarriedDecision | None = None
    sourceDecisionChanged: SourceDecisionChanged | None = None
    regionDecisions: list[dict] = []
    changedAfterFirstReply: ChangedAfterFirstReply | None = None


class LineDecision(LineAnswer):
    """The record as people read it, with its history. ``verdict`` is the current one, as in every list (``pass_stops``)."""
    passCopyWarning: str | None = None
    correctionWarning: str | None = None
    handoutStop: DecisionReason | None = None
    recordedVerdict: str | None = None
    overrideHistory: list[dict]

    @field_validator("overrideHistory", mode="before")
    @classmethod
    def _shown(cls, value):
        # An earlier version's entry that cannot be read is answered as such (X10); the record keeps it.
        return decision_records.shown_history(value) if isinstance(value, list) else value


class LineConfirmed(LineDecision):
    """The record after a person's decision, with the number to send for the next one."""
    revision: int
    # Fields of an accepted reject that this version does not store, by name. Empty: everything that was sent is stored.
    notStored: list[str] = []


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
    line_keys.require_line()
    routes._project(request)
    return line_keys.issue(request.app.state.project_dir, project_id, inspection.actor(request), body.name, body.monitor)


@router.put("/inference-keys/{kid}", openapi_extra=policy("destructive", KeySettings))
def configure_inference_key(project_id: str, kid: str, request: Request, body: KeySettings) -> KeySettings:
    line_keys.require_line()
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
    if spec["mode"] == "sorting" or inspection.lacks_one_good_class(
            project, spec["policyState"], model_id=model_id, meta=getattr(runtime, "metadata", None) or getattr(runtime, "meta", None)):
        raise ApiV2Error(409, "line_model_mode", "양품과 불량을 판정하는 운영 모델을 지정하십시오.")
    if spec["policy"] is None:
        raise ValueError("policy_unavailable")
    return dict(spec, modelFingerprint=files.digest, modelFiles=files), runtime, identity


@router.post("/inference-keys/{kid}/resume", response_model=bool, openapi_extra=policy("direct"))
def resume_inference_key(project_id: str, kid: str, request: Request, expectedError: int | None = None):
    line_keys.require_line()
    project = routes._project(request)
    folder = request.app.state.project_dir
    # Read before the look at the requests in flight: an error found after this point is newer than what the person
    # who resumes has seen, and stays.
    seen = line_keys.error_number(folder, kid) if expectedError is None else expectedError
    if line_flights.in_flight(kid):
        raise ApiV2Error(409, "inference_busy", "이 라인 키의 검사가 진행 중입니다. 잠시 후 다시 시도하십시오.")
    state = store.metadata(project)[0]
    admission, model = inspection.watch_designation(state), state.get("activeModelId")
    if not model:
        raise ApiV2Error(409, "model_not_designated", "운영 모델을 먼저 지정하십시오.")
    # The model is loaded without the project lock and without the line evaluation's place: another line goes on
    # meanwhile. One resume at a time keeps it at one more model in memory.
    with _resuming:
        try:
            prepare_line_model(request, project, model)
        except (OSError, RuntimeError, ValueError, KeyError) as exc:
            raise ApiV2Error(409, "model_unavailable", "운영 모델의 판정 기준과 저장 파일을 확인하십시오.") from exc
    with store.project_lock(project):
        state = store.metadata(project)[0]
        _require_line_role(state)
        if inspection.watch_designation(state) != admission:
            raise ApiV2Error(409, "model_not_designated", "확인하는 동안 운영 모델이 바뀌었습니다. 다시 재개하십시오.")
        if not line_keys.resume(folder, project_id, kid, inspection.actor(request), seen=seen, expected=expectedError):
            raise not_found("라인 키")
    return True


# What ``evaluate`` calls with a reject of the model before it looks up anything else, inside the evaluation's own context.
_rejected: contextvars.ContextVar = contextvars.ContextVar("line_reject", default=None)


def evaluate(request, project, model_id, data, name):
    from backend.engine import model_files
    root = Path(project["models_dir"]) / model_id
    model_binding.finish_evaluation(project, model_id)
    stamp = inspection.carry.runtime_stamp(root)
    spec, runtime, identity = prepare_line_model(request, project, model_id)
    files = spec.pop("modelFiles", None)
    state = spec["policyState"]
    facts = spec["policy"]
    # Before the model judges: nothing stands between its reject and the write of it, and the reject is kept with its
    # picture (``keep_reject``). The comparison below uses the same reading.
    pixels = _pixels(data)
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
            # The same reasons as folder and live inspection.
            verdict, reason = "REVIEW", inspection.pass_hold(facts) or "pass_candidate_held"
    from .field_evidence import model_answer, photo_score, score_valid
    valid, passed = score_valid(result, spec), model_answer(result, spec)
    # What the model itself said, whatever people said of the same picture, and the files that judged it, also where only a
    # reject or a re-check came of it (model_binding.pass_stop).
    said = dict(modelFingerprint=spec.get("modelFingerprint"),
                modelWouldPass=passed,
                **({"prediction": result["prediction"]} if isinstance(result.get("prediction"), str) else {}),
                fieldPhotoScore=photo_score(result, spec) if valid else None, fieldScoreValid=valid,
                wouldPass=passed if valid else None, modelVerdict=result.get("verdict"),
                score=result.get("confidence", result.get("score")), **{k: result[k] for k in ("alignment", "upright") if k in result},
                modelVersion=facts["modelCreatedAt"], policy=facts, policyVersion=inspection.carry.digest(facts),
                regions=result.get("boxes") or result.get("regions") or result.get("candidates") or [])
    if result.get("verdict") == "NG" and (keep := _rejected.get()) is not None:
        keep(dict(said, verdict=inspection.LABEL["NG"], reasons=["NG"], linePixels=pixels, photoPixels=pixels))
    if stamp is None or inspection.carry.runtime_stamp(root) != stamp:
        # The model files or the accelerated runtime changed while this photo was judged. No identity is recorded,
        # and only a reject stands: it is the answer of the files that were compared.
        identity = None
        same = model_binding.unchanged(project, model_id)  # noted in the project record whatever this photo's verdict is
        said["filesUnproven"] = not same
        if verdict == "OK":
            verdict, reason = "REVIEW", "changed_evidence" if same else model_binding.REASON
    region_decisions = []
    source_run = carried = check = None
    directory = inspection.home(project)
    if not result.get("processingError"):
        # Also in a project that only answers the line: what people said on the same picture, in an
        # inspection or on another line record, holds this answer too (``repeats.standing``).
        repeats.ensure(project)
        deleted = inspection.deleted_run_ids(store.metadata(project)[0])
        previous = (inspection.carry.history(directory / ".line", spec["createdAt"], deleted=deleted)
                    if directory.is_dir() else {})
        details = inspection.carry.evidence(data, spec, result, identity, **({"pixels": pixels} if pixels else {}))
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
    return dict(said, inputStats=measurement(data), decisionSourceRun=source_run, carriedDecision=carried,
                carriedCheck=check if carried else None, linePixels=pixels, photoPixels=pixels, regionDecisions=region_decisions,
                verdict=inspection.LABEL[verdict], reasons=[reason or verdict])


@line_timing.holds_slot
def _evaluate(request, project, model_id, data, name, keep):
    """``evaluate``, and a reject is written (``keep``) before anybody waits for it or has stopped waiting: as soon as the
    model has said it (``_rejected``), and again with what the comparison with earlier photos added."""
    from . import evaluation_jobs
    _rejected.set(keep)
    with evaluation_jobs.for_line():
        scored = evaluate(request, project, model_id, data, name)
    if keep is not None and line_answers.is_reject(scored):
        keep(scored)
    return scored


def _photo_arrived(folder, key_id, model_id, received_at):
    """The input status of the line, best effort: a status that cannot be written never stands between the line and its
    answer, a stored one least of all. The operation status says so until one is written again (``line_keys.unrecorded``)."""
    try:
        line_keys.record_photo(folder, key_id, model_id, received_at)
        line_keys.unrecorded.pop(key_id, None)
    except (OSError, sqlite3.Error):
        line_keys.unrecorded[key_id] = received_at
        logging.exception("The arrival of a line photo could not be noted")


def _note_error(folder, key_id, at, message):
    """What stops this line, or that nothing does, for the operation screen. A store that cannot be written decides no
    answer: the photo has its verdict."""
    try:
        line_keys.set_error(folder, key_id, at, message)
    except (OSError, sqlite3.Error):
        logging.exception("The state of a line could not be noted")


def _pixels(data):
    """The identity of the picture in these bytes (``carried.line_pixels``), or None when they cannot be read."""
    return line_answers.picture(data)


def _only_key(folder, project_id, key_id):
    """Is this the only line key the project ever had? When that cannot be read, no."""
    try:
        return line_keys.only_key(folder, project_id, key_id)
    except (OSError, sqlite3.Error):
        return False


def contradicted(project, db, data, name, line=None):
    """Does a person's decision on this same photo stand against a pass: in an inspection of it, a repeat of
    it, or another line record of it (``line`` is the record asking)? A pass that waits for its second person
    is no decision yet: it stands against the pass as well."""
    pixels = _pixels(data)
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
    first = stored_values.record(first)
    with decision_records.connection(store.v2_dir(project)) as db:
        row = db.execute("select body from mes.decisions where id=?", (first["decisionId"],)).fetchone()
    if row is None:
        if first["verdict"] == "합격":
            # The pass cannot be compared with its record any more.
            raise ApiV2Error(409, "decision_record_missing",
                             "이 요청의 결정 기록을 찾을 수 없습니다. 새 요청 키로 사진을 제출하십시오.")
        return first
    original = json.loads(row[0])
    current = stored_values.record(original)
    if stored_values.marks(current) or stored_values.marks(first) or current["verdict"] != original.get("verdict"):
        if first["verdict"] == "불합격":
            current["verdict"] = "불합격"
            current["reasons"] = list(dict.fromkeys([*current["reasons"], *first["reasons"]]))
        elif stored_values.marks(first) and current["verdict"] == "합격":
            current.update(verdict="재검", reasons=[stored_values.UNREADABLE])
        current["reasonDetails"] = reason_details(current["reasons"])
        return current
    history = current.get("overrideHistory") or []
    if (current.get("answerState") == line_answers.UNCONFIRMED and not history and first["verdict"] == "합격"
            and line_answers.is_open(first["decisionId"])):
        return first  # this is the first answer: its record is a pass only once it was handed over
    told = line_answers.first_answer(first)
    if current.get("verdict") == "합격" or _reads_differently(current, told):
        # What stands on the record is derived again now, whatever verdict is stored: a record that an earlier version
        # stored is answered as people read it. A pass is answered only when what stands, from its history and the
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
            if line_answers.keep_first(stored, told):
                db.execute("update mes.decisions set body=? where id=?",
                           (json.dumps(stored, ensure_ascii=False), stored["decisionId"]))
                field_evidence.recount_record(db, stored)   # its first answer may have been a reject
            against = False
            if stored.get("verdict") == "합격":
                own = not stored.get("carriedDecision") and (
                    stored.get("humanVerdict") is None
                    or bool((verdicts.line(stored)["standing"]["decision"] or {}).get("confirms")))
                against = own and contradicted(project, db, data, name, line=stored.get("decisionId"))
                if against:
                    # The line was told to pass this part and a person has rejected the same photo: the record
                    # waits for a person, with the photo, and the project is told.
                    repeats.keep_line_photo(db, stored, data)
            if stored.get("verdict") == "합격" or _reads_differently(stored, told):
                repeats.settle_line(db, project, stored, deleted=lambda: inspection.deleted_run_ids(state),
                                    contradicted=against)
            current, history = stored_values.record(stored), stored.get("overrideHistory") or []
    if (current.get("sourceDecisionChanged") or {}).get("carriedDecision") and not history:
        # The pass this request was answered with repeated a person's decision that has since changed. The
        # record waits for a person; the line is told to send the photo again.
        raise ApiV2Error(409, "source_decision_changed",
                         "이어받은 판정의 원래 판정이 바뀌었습니다. 새 요청 키로 사진을 제출하십시오.")
    reasons = current.get("reasons") or []
    verdict = current.get("verdict")
    # The body is the record as it stands; the copy of the first answer only says what was answered then.
    if verdict == "합격" and told is None and line_answers.PASS_RELEASED:
        # Nobody knows what the line was told first. It may have been a reject, and then the part stays rejected.
        return _resend_not_passed(dict(current, overrideHistory=history), STOP_UNCONFIRMED)
    now = dict(current, reasons=reasons, reasonDetails=reason_details(reasons, current.get("fieldAssignment"), current),
               overrideHistory=history, regionDecisions=current.get("regionDecisions") or [])
    if first.get("partId") and not now.get("partId"):
        now["partId"] = first["partId"]  # kept with the request key by a version whose records did not say it
    if not history and verdict == first["verdict"]:
        return now
    return dict(now, changedAfterFirstReply=dict(firstVerdict=first["verdict"], firstReasons=first.get("reasons") or [],
                                            changedAt=history[-1].get("at") if history and isinstance(history[-1], dict)
                                            else None))


def _reads_differently(record, told):
    """Does a record that is stored as no pass derive to another verdict than the stored one (``verdicts.line``)? Without the
    ledger, on a copy. A pass is not taken from here: no resend makes a stored re-check or reject one."""
    if not record or record.get("verdict") == "합격":
        return False
    copy = json.loads(json.dumps(record))
    line_answers.keep_first(copy, told)
    repeats.freeze_line(copy)
    return verdicts.line(copy)["verdict"] not in ("합격", record.get("verdict"))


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


class Intake(NamedTuple):
    """What was read once, when the photo of a record arrived, and stored with the record: every later question is asked
    with this and never with the present request or the present state. A NEW FACT OF THE ARRIVAL IS A NEW FIELD HERE, without
    a default. What the drift watch read then stands in the record as ``intake`` (``drift_watch.intake``): an inspected photo
    keeps the same, and one question asks for both (``pass_stops``, ``change_watch``)."""
    received_at: float
    line_key: str   # the input the photo came from
    model: str


def intake(record):
    """The intake of a stored record, or None when the record does not say all of it: then nobody can tell, which is a stop."""
    line, model = (record.get("lineKey") or {}).get("id"), record.get("modelId")
    if not (line and model and record.get("time")):
        return None
    return Intake(datetime.fromisoformat(record["time"]).timestamp(), line, model)


def _too_late(deadline):
    """Is the time the device had left for this part over? Never, when it did not say (``remainingMs``)."""
    return deadline is not None and time.monotonic() >= deadline


_not_passed = line_answers.not_passed


def _never_answered(project, item, reason, *, commissioning=None):
    """The pass is on record as unconfirmed and is not given to the line: the answer and the record are a re-check."""
    _not_passed(item, reason)
    item["reasonDetails"] = reason_details(item["reasons"], item.get("fieldAssignment"), item)
    if commissioning is None:
        line_answers.withhold(item["decisionId"], reason)
        return item
    try:
        with decision_records.connection(store.v2_dir(project)) as db:
            line_commissioning.record(db, item, commissioning)
    except Exception:
        logging.exception("A commissioning pass that was not given to the line is still on record")
    return item


def automatic_pass_held(project, state, record, ledger):
    """The entry ``line`` of ``pass_stops.CONDITIONS``: why a fresh request for this photo could not pass by itself any more
    (the gates ``record_line`` puts before the model's own pass), or None. Nothing is written. What depends on the input the
    photo came from is asked with ``intake(record).line_key`` (``current_controls``)."""
    record = stored_values.record(record)
    if stored_values.marks(record):
        return stored_values.UNREADABLE
    model = record["modelId"]
    config = (record.get("policy") or {}).get("fieldConfig")
    if config:
        config = dict(localization_gate.with_refusal(project, field_evidence.current_controls(
                          config, state, stream=drift_watch.stream_of(record), enforce_designation=True)),
                      inputsKnown=field_evidence.excluded_inputs(project, model)[2])
        gate = field_evidence.permission(config, field_evidence.read(ledger, config["key"]))
        if field_evidence.held_on_evidence(gate):   # the release lock is the last entry of ``pass_stops.CONDITIONS``
            return gate["reason"] if gate["reason"] in field_evidence.AUTHORITY_REASONS else "pass_candidate_held"
    criterion = designation.model_criterion(project, state, model, designation.stored_pass_facts(project, state, model))
    # (What the drift watch holds is the answer of the next entry, ``change_watch``.)
    if not drift_watch.held_by_watch(criterion) and (reason := designation.held_reason(criterion)):
        return reason
    return inspection_region.CHANGED_REASON if inspection_region.held(project, model, state) else None


# The numbers a record keeps of what it was judged by, and the reason when one is no longer the project's.
_NUMBERS = (("normalRevision", "normal_label_changed"), ("passRuleRevision", "pass_rule_changed"),
            ("regionRevision", inspection_region.CHANGED_REASON))


def basis_changed(project, state, record):
    """The entry ``line_basis``: what this pass was judged by was changed since. By the numbers, so a change that was changed
    back counts too. A value of the arrival or a number the record does not have was never compared: nobody can tell."""
    arrival = intake(record)
    if arrival is None:
        return STOP_UNCONFIRMED
    now = dict(normalRevision=state.get("normalRevision", 0), passRuleRevision=state.get("passRuleRevision", 0),
               regionRevision=_region_revision(state))
    for name, reason in _NUMBERS:
        if name == "normalRevision" and project["task"] != "classification":
            continue
        if record.get(name) is None:
            return STOP_UNCONFIRMED
        if record[name] != now[name]:
            return reason
    if arrival.model != state.get("activeModelId"):
        return "model_not_designated"
    since = designation.reentry_at(state, arrival.model)
    return field_evidence.REENTRY_REASON if since is not None and arrival.received_at < since else None


def automatic_pass_stop(project, state, record):
    """MAY THIS STORED PASS OF A LINE BE HANDED TO THE LINE NOW? None, or the one reason code of the re-check it is instead.
    It only asks ``pass_stops``, the one list of every exit, and keeps no condition of its own: a new question is an entry
    of ``pass_stops.CONDITIONS``. ``record`` is the WHOLE record of the ledger: the model, the policy, the numbers of what
    it was judged by and its intake (``Intake``) are read from it, never from the request that asks. ``to_line``: a pass a
    person gave is also stopped by a change since the photo arrived, once the line asks for it.

    What cannot be told is a reason too, never "nothing in the way". It says nothing about the request that asks (its
    deadline, how long it waited), and changes no record: the caller that gives the re-check to a line calls
    ``line_answers.keep_refusal``."""
    try:
        with decision_records.connection(store.v2_dir(project)) as db:
            if (record.get("policy") or {}).get("fieldConfig") and record.get("humanVerdict") is None:
                field_reviews.ensure_current(db, project, state)
            return pass_stops.Stops(project, state, db).reason(record, to_line=True)
    except Exception:
        logging.exception("Whether a stored line pass still stands could not be told")
        return pass_stops.UNREADABLE


def _pass_refused(project, answer, *, data, name, deadline):
    """May this request be answered with this recorded pass? THE LAST LOOK, the same for the first answer and for a resend:
    None, or the reason code of the re-check. ``current_answer`` first, and this only when its result is a pass. Both are
    needed; nothing may return between them."""
    # A resend is judged on the record of the ledger. The record of a first answer is no pass yet (``line_answers.opened``):
    # that answer itself is what is about to be handed out.
    with decision_records.connection(store.v2_dir(project)) as db:
        row = db.execute("select body from mes.decisions where id=?", (answer["decisionId"],)).fetchone()
    record = stored_values.record(json.loads(row[0])) if row else {}
    if stored_values.marks(record):
        return stored_values.UNREADABLE
    if record.get("verdict") != "합격":
        record = answer
    elif verdicts.capture_unproven(answer):
        record = dict(record, **{verdicts.CAPTURE_FIELD: answer[verdicts.CAPTURE_FIELD]})  # this resend is the first to say so
    if stopped := automatic_pass_stop(project, store.metadata(project)[0], record):
        return stopped
    # The bytes and the name of this very request. Also for a pass a person gave this record: a fresh request is held by a
    # reject of the same picture anywhere else. What stands on the record is not changed here.
    with decision_records.connection(store.v2_dir(project)) as db:
        against = contradicted(project, db, data, name, line=answer["decisionId"])
    if against:
        return verdicts.CONFLICT
    return "timeout" if _too_late(deadline) else None


def handed_out(answer):
    """THE EXIT: what a line is told. Every answer of the route goes through here, the first one, a resend, one that repeats
    a person's decision and one that people settled, and none carries a pass in this release (``line_answers.PASS_RELEASED``).
    The record is not touched: a pass people settled stays one in lists, files, counts and notices. A new photo does not
    come this far as a pass (``record_line`` holds the candidate for a person first)."""
    shown = stored_values.record(answer)
    if stored_values.marks(shown) or shown["verdict"] != answer.get("verdict") or isinstance(answer.get("reasons"), str):
        answer = dict(shown, reasonDetails=reason_details(shown["reasons"], shown.get("fieldAssignment")))
    if line_answers.PASS_RELEASED or answer["verdict"] != "합격":
        return answer
    return _resend_not_passed(answer, line_answers.PASS_NOT_RELEASED)


def _resend_not_passed(replay, reason, record=None):
    """This resend gets no pass. ``changedAfterFirstReply`` tells the caller what the first answer said: it may have
    reached the line. ``fieldAssignment`` is the ledger's (``record``: as it stands after the refusal)."""
    first = replay.get("changedAfterFirstReply") or dict(firstVerdict=replay["verdict"],
                                                         firstReasons=stored_values.reason_codes(replay.get("reasons")), changedAt=None)
    given = (record or replay).get("fieldAssignment")
    answer = _not_passed(dict(replay), reason)
    return dict(answer, reasonDetails=reason_details(answer["reasons"], given), changedAfterFirstReply=first,
                **({"fieldAssignment": given} if given is not None else {}))


class SettingsUnreadable(Exception):
    """The project's settings cannot be read now, so nobody can say what holds a pass."""


def _settings(project):
    try:
        return store.metadata(project)[0]
    except Exception as exc:
        raise SettingsUnreadable from exc


@line_timing.settles
def _record_unread(project, item, key, data):
    """A line answer while the project's settings cannot be read: never a pass and never an error. The record is written
    without them; a re-check of the model keeps its reason and a reject stays a reject."""
    if item["verdict"] == "합격":
        _not_passed(item, STOP_UNCONFIRMED)
    for name in ("carriedCheck", "linePixels", "wouldPass", "fieldPhotoScore", "fieldScoreValid", "filesUnproven"):
        item.pop(name, None)
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("begin immediate")
        line_answers.take(db, item)
        if repeats.keep_line_photo(db, item, data):
            item["fieldImageAvailable"] = True
        decision_records.save(db, item)
        if key is not None:
            db.execute("update mes.line_requests set decision=? where key=?", (json.dumps(item), key))


def _region_revision(state):
    """The number of the inspection region in force: 0 while nobody has drawn one."""
    return (state.get(inspection_region.KEY) or {}).get("revision", 0)


@line_timing.settles
def record_line(project, item, key=None, **request):
    """Record the answer (``_record_line``). When the input closes between the judgement and its commit, nothing of it
    is stored and it is judged again: the line gets one answer, after the commit. The arrival is read once: a second
    judgement does not make the photo a new one."""
    scored = copy.deepcopy(item)
    if "arrived" not in request:
        request["arrived"] = drift_watch.arrival(_settings(project))
    while True:
        try:
            return _record_line(project, item, key, **request)
        except drift_gate.Shut:
            line_answers.close(item.get("decisionId"))   # its record was not written
            item.clear()
            item.update(copy.deepcopy(scored))


def _record_line(project, item, key=None, *, group=None, data=None, part_id=None, received_at=None,
                 admission=None, normal_revision=None, rule_revision=None, commissioning=None, region_revision,
                 wait_limit, deadline, answering, arrived):
    """``answering``: a line waits for this answer. A pass is then stored as unconfirmed until it was handed over, and the
    caller must say what became of it (``line_answers``). ``commissioning``: the run of an open commissioning window. The answer is derived exactly as below,
    without audit sampling, then every production write of this request is rolled back and the answer is
    kept in the commissioning records only. ``wait_limit``: the seconds this record may wait for the project
    and its ledger and still be a pass; what holds the pass is known only after that wait. ``deadline`` (monotonic): the moment
    from which the part's own time is over and the answer is no pass."""
    started = time.monotonic()
    # Publish the decision before a competing designation, or recheck under its new authority.
    check = item.pop("carriedCheck", None)
    pixels, unproven = item.pop("linePixels", None), item.pop("filesUnproven", False)
    directory = store.v2_dir(project)
    with (store.project_lock(project), drift_gate.commit(directory) as gate,
          decision_records.connection(directory) as db):
        db.execute("begin immediate")
        state = _settings(project)
        read_late = wait_limit is not None and time.monotonic() - started > wait_limit
        passed = False   # by the model alone, before any hold of this record
        original = still_carried(db, state, item, check) if item.get("carriedDecision") else None
        held_now = False
        repeats.linked(db, data, pixels)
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
        drift_held = drift_watch.hold_since_arrival(state, item["modelId"], arrived)
        stream = drift_watch.stream_of(item)
        item["intake"] = drift_watch.intake(item["modelId"], stream, arrived)
        drift_reason = field_evidence.DRIFT_HOLD if drift_held else drift_watch.unwatched(
            state, item["modelId"], stream, ledger=db)

        def last_look():
            if item["verdict"] == "합격" and not drift_reason and gate.shut(lambda held: drift_watch.closed(
                    state, item["modelId"], stream, arrived, ledger=db, gate=held)):
                raise drift_gate.Shut
        reentry = designation.reentry_at(state, item["modelId"])
        config = (item.get("policy") or {}).get("fieldConfig")
        crossed = bool(admission and inspection.watch_designation(state) != admission)
        role_changed = normal_revision is not None and normal_revision != state.get("normalRevision", 0)
        rule_changed = rule_revision is not None and rule_revision != state.get("passRuleRevision", 0)
        # By its number, as the criteria: a region changed and changed back while the photo was scored counts too.
        region_changed = region_revision is not None and region_revision != _region_revision(state)
        # A scored line review needs a photo even when this model has no field sampling policy.
        # Timeouts and failed inputs must never become entries that can be accepted here.
        keep_for_review = held_now or bool(item.get("fieldScoreValid") and item.get("modelVerdict") in inspection.LABEL)
        if (not crossed and not role_changed and not rule_changed and not region_changed and config and data and item.pop("fieldScoreValid", False) and type(item.get("wouldPass")) is bool
                and item.get("modelVerdict") in inspection.LABEL):
            hashes, groups, known = field_evidence.excluded_inputs(project, item["modelId"])
            config = field_evidence.current_controls(config, state, enforce_designation=True, stream=stream)
            config["inputsKnown"] = known
            config["driftHeld"] = drift_held or config.get("driftHeld", False)
            field_evidence.sync_reviews(db, state)
            assignment = field_evidence.assign(db, config, item["photoHash"], group, "line",
                field_evidence.fingerprint(data), not known or item["photoHash"] in hashes or group in groups,
                item.pop("wouldPass"), photo_score=item.pop("fieldPhotoScore", item.get("score")),
                approximate=part_id is None, received_at=received_at, rejected=item.get("modelVerdict") == "NG",
                audit=commissioning is None, unproven=unproven or model_binding.stopped(project, item["modelId"], state))
            passed = bool(assignment.get("automaticPass"))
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
        if (not config and commissioning is None and data and not crossed and not role_changed
                and not rule_changed and not region_changed):
            from . import reject_samples
            reject_samples.line(item, db, state, received_at)
        # Non-field models can finish scoring after another model was designated.
        if (state.get("activeModelId") != item["modelId"] and item["verdict"] == "합격"
                and not item.get("decisionSourceRun")):
            item.update(verdict="재검", reasons=["model_not_designated"])
            if "fieldAssignment" in item:
                item["fieldAssignment"]["automaticPass"] = False
        # A candidate that only the release lock holds is asked too: the reason of the evaluation or the region goes first.
        if (item["verdict"] == "합격" or item["reasons"] == ["pass_candidate_held"] and field_evidence.held_by_release_only(
                item.get("fieldAssignment") or {})) and not item.get("decisionSourceRun"):
            facts = designation.stored_pass_facts(project, state, item["modelId"])
            criterion = designation.model_criterion(project, state, item["modelId"], facts)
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
                reason = designation.held_reason(criterion) or inspection_region.CHANGED_REASON
                field_evidence.hold_new_label(item.get("fieldAssignment"), reason)
                item.update(verdict="재검", reasons=[reason])
                if "fieldAssignment" in item:
                    item["fieldAssignment"]["automaticPass"] = False
                keep_for_review = True
        if ((item["verdict"] == "합격" or item["reasons"] in [[reason] for reason in pass_invariant.LACKS_EVIDENCE]) and not item.get("decisionSourceRun")
                and state.get("activeModelId") == item["modelId"]
                and pass_stops.learning_unchecked(project, item["modelId"])):
            # As ``inspection.hold_pass``: the reason that evidence cannot end goes first.
            item.update(verdict="재검", reasons=[pass_stops.LEARNING_UNCHECKED])
            if "fieldAssignment" in item:
                item["fieldAssignment"]["automaticPass"] = False
            keep_for_review = True
        if inspection.carry.deleted_source(state.get("archivedInspections"), item.get("decisionSourceRun"),
                                           item.get("regionDecisions") or ()):
            item.update(verdict="재검", reasons=["changed_evidence"], decisionSourceRun=None, carriedDecision=None,
                        regionDecisions=[])
            if "fieldAssignment" in item:
                item["fieldAssignment"]["automaticPass"] = False
        if role_changed or ((crossed or rule_changed or region_changed) and item["verdict"] != "불합격"):
            # A reject stands when the operating model, the rule or the region changes mid-request.
            reason = ("normal_label_changed" if role_changed else "model_not_designated" if crossed
                      else "pass_rule_changed" if rule_changed else inspection_region.CHANGED_REASON)
            item.update(verdict="재검", reasons=[reason], decisionSourceRun=None, carriedDecision=None)
            if "fieldAssignment" in item:
                item["fieldAssignment"]["automaticPass"] = False
        # Nothing passes while something is hidden from the model, not even a repeated decision.
        region_hidden = (inspection_region.hidden(state)
                         or ((item.get("policy") or {}).get("inspectionRegion") or {}).get("masked"))
        # (``inspection.hold_for_drift``: a candidate that something else holds keeps that reason while only the input is closed.)
        first = next(iter(item["reasons"]), None)
        if (drift_reason or region_hidden) and (
                item["verdict"] == "합격" or first in (inspection_region.HIDDEN_REASON, *field_evidence.DRIFT_REASONS)
                or first in ("pass_candidate_held", inspection_region.CHANGED_REASON, pass_stops.LEARNING_UNCHECKED) and (
                    region_hidden or drift_held
                    or drift_watch.held_by_watch((item.get("policy") or {}).get("passCriterion")))):
            item.update(verdict="재검", reasons=[inspection_region.HIDDEN_REASON if region_hidden else drift_reason],
                        decisionSourceRun=None,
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
        if item["verdict"] == "합격" and commissioning is None and not line_answers.PASS_RELEASED:
            # Before every other question about handing a pass out: the candidate waits for a person (``handed_out``).
            _not_passed(item, line_answers.PASS_NOT_RELEASED)
            keep_for_review = True
        if item["verdict"] == "합격" and verdicts.capture_unproven(item):
            # Whatever made it a pass. The model's own answer stays with the record and its evidence (``not_passed``).
            _not_passed(item, line_answers.CAPTURE_UNPROVEN)
            keep_for_review = True
        if item["verdict"] == "합격" and (read_late or line_stops.waiting(project)):
            _not_passed(item, STOP_UNCONFIRMED)
            keep_for_review = True
        if item["verdict"] == "합격" and _too_late(deadline):
            _not_passed(item, "timeout")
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
        if commissioning is None and line_answers.take(db, item):
            keep_for_review = True  # the model's reject came after the answer (a timeout) and is part of the record
        if keep_for_review and item["verdict"] == "재검" and data and item.get("photoHash"):
            item["fieldImageAvailable"] = True  # line_originals.keep, below, once the decision is committed
        if normal_revision is not None:
            item["normalRevision"] = normal_revision
        if rule_revision is not None:
            item["passRuleRevision"] = rule_revision
        if region_revision is not None:
            item["regionRevision"] = region_revision
        if commissioning is not None:
            # Nothing of a commissioning request enters production history: no decision, unit, photo,
            # statistic or notification. Only the answer is kept, as a commissioning record.
            db.rollback()
            last_look()
            line_commissioning.record(db, item, commissioning)
            return
        if passed and item["verdict"] != "합격" and not item["fieldAssignment"].get("automaticPass"):
            # The model passed it, and the answer is none: a hold above took the pass back (재검), or the answer repeats a
            # person's reject of the same picture (불합격). A defect found in the part is a miss of that pass (``withheld``).
            item["fieldAssignment"]["passWithheld"] = True
        stored, later = item, {}
        carries = bool(original and item.get("carriedDecision") and item["verdict"] == "합격")
        if item["verdict"] == "합격" and answering:
            # Until the line has its answer the record is a re-check, for every reader (``line_answers``).
            stored = line_answers.opened(project, item, key=key, data=data, original=original if carries else None,
                                         check=check if carries else None)
            later = dict(notice_after=line_answers.NOTICE_SECONDS)
            item["reasonDetails"] = reason_details(item["reasons"], item.get("fieldAssignment"), item)
        if drift_held and not drift_watch.held(state, item["modelId"]):
            drift_watch.note(db, directory, item["decisionId"], stream=stream, aside=True)
        notice = decision_records.save(db, stored, **later)
        if stored is not item:
            line_answers.noticed(item["decisionId"], notice)
        repeats.line_pixels(db, item, pixels)
        if carries and stored is item:
            repeats.record_line_copy(db, item, original, check, data)
        if key is not None:
            # A resend is answered from this copy. Keep what is needed to compare a repeated decision again.
            cached = dict(item, carriedCheck=check) if carries and stored is item else stored
            db.execute("update mes.line_requests set decision=? where key=?", (json.dumps(cached), key))
        last_look()
    # Outside the decision: it never raises, and the answer does not wait for the photo to reach the disk.
    line_originals.at(project, directory)
    line_originals.keep(project, item, data)


@router.post("/models/{model_id}/infer", response_model=LineAnswer, openapi_extra=policy("direct", upload="file"))
def infer(project_id: str, model_id: str, request: Request, file: UploadFile = File(...),
          timeoutSeconds: Annotated[float, Query(gt=0, le=30)] = 5,
          idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
          bundleId: Annotated[str | None, Query(min_length=1, max_length=128)] = None,
          partId: Annotated[str | None, Query(min_length=1, max_length=128)] = None,
          commissioningRun: Annotated[str | None, Query(pattern=r"^[0-9a-f]{16}$")] = None,
          remainingMs: Annotated[int | None, Query(ge=0, le=86_400_000, description=(
              "이 요청을 보낸 시점에 이 부품에 남은 시간(ms). 서버가 받은 때부터 줄여 세며, 다 지나면 합격으로 답하지 않습니다."))] = None,
          capture: Annotated[str | None, Query(description=(
              "사진이 이 부품의 촬영인지 장비가 증명할 수 있는지. 보낼 값은 unproven이며, 이 항목이 있으면 값과 관계없이 "
              "합격으로 답하지 않습니다."))] = None):
    line_keys.require_line()
    if not getattr(request.state, "line_key_id", None):
        raise ApiV2Error(401, "key_required", "라인 키가 필요합니다.")
    # Not part of the fingerprint: a resend has less time left and is still the same request.
    received = getattr(request.state, "line_received_monotonic", None)
    limit = timeoutSeconds if remainingMs is None else min(timeoutSeconds, remainingMs / 1000)
    deadline = (time.monotonic() if received is None else received) + limit
    with line_flights.request(request.state.line_key_id):  # until the answer; a resume of this key waits for it
        try:
            answer = _infer(project_id, model_id, request, file, timeoutSeconds, idempotency_key, bundleId, partId,
                            commissioningRun, deadline, capture is not None)
        except BaseException as exc:
            # A refusal is an answer; what the server could not do is none, and ends as a re-check (``line_answers._unanswered``).
            _release(request, exc.code if isinstance(exc, ApiV2Error) and exc.status < 500 else None)
            raise
    # Commissioning is a trial apart from production.
    answer = answer if commissioningRun is not None else handed_out(answer)
    if answer["verdict"] == "합격" and getattr(request.state, "line_hand_over", False):
        request.state.line_answer = answer["decisionId"], deadline

        def timeout():
            late = request.state.late_line_answer()
            return LineAnswer.model_validate(decision_records.for_line(late)).model_dump(mode="json")

        request.state.line_timeout = timeout
    return decision_records.for_line(answer)


def _release(request, refused=None):
    """The request ends without an answer, whatever the reason: its key is free for the same request (``release_request``)."""
    held = getattr(request.state, "line_request", None)
    if held is None:
        return
    request.state.line_request = None
    try:
        line_answers.release_request(*held, refused)
    except Exception:
        logging.exception("A line request key could not be released")


def _infer(project_id, model_id, request, file, timeoutSeconds, idempotency_key, bundleId, partId, commissioningRun,
           deadline, unproven):
    project = routes._project(request)
    requested_model = model_id
    key_id = request.state.line_key_id
    key_folder = Path(project["project_dir"]).parent
    commissioning, sent_key = None, idempotency_key
    if commissioningRun is not None:
        with decision_records.connection(store.v2_dir(project)) as db:
            open_now = line_commissioning.live(db, commissioningRun, key_id)
        if not open_now:
            return _commissioning_closed(project, project_id, model_id, file, partId, commissioningRun)
        commissioning = commissioningRun
        # A commissioning request is never a production request: no request key is reserved or replayed.
        idempotency_key = None
    with store.project_lock(project):
        # Removal may have finished while this request waited. Do not try
        # to create a fresh ledger for a project that no longer exists.
        try:
            Path(project["project_dir"]).stat()
        except FileNotFoundError:
            raise ApiV2Error(404, "not_found", "프로젝트를 찾을 수 없습니다.") from None
        try:
            state, unread = _settings(project), False
        except SettingsUnreadable:
            logging.exception("The settings of a project could not be read for a line request")
            state, unread = {}, True  # a resend is answered from its record, a new photo with a re-check
        else:
            # An old successful request key must not bypass the upgrade stop.
            _require_line_role(state)
        admission = inspection.watch_designation(state)
        arrived = drift_watch.arrival(state)  # this request's arrival, for the drift hold
        rule_revision, region_revision = state.get("passRuleRevision", 0), _region_revision(state)
        normal_revision = state.get("normalRevision", 0) if project["task"] == "classification" else None
        former = None
        if model_id != "operating" and model_id != admission[0] and any(
            row["modelId"] == model_id for row in designation.history(state)
        ):
            try:
                designation.require_designated(project, model_id, "line")
            except ApiV2Error as refused_model:
                if idempotency_key is None:
                    raise
                former = refused_model  # a new request is refused below; a resend is answered from its record
        follows_designation = model_id == "operating" or model_id == admission[0]
        if follows_designation and not unread:
            if admission[0] is None:
                former = ApiV2Error(409, "model_not_designated", "운영 모델을 지정한 뒤 사진을 다시 보내십시오.")
                if idempotency_key is None:
                    raise former
            else:
                model_id = admission[0]
    # A photo sent without a name is named after its request, so that two of them are not one name in the lists.
    name = Path(file.filename or "").name or (sent_key if sent_key and line_photo.REQUEST_KEY.fullmatch(sent_key) else "photo")
    arrival = getattr(request.state, "line_received_at", None)
    received = datetime.fromtimestamp(arrival, timezone.utc) if arrival is not None else datetime.now(timezone.utc)
    item = dict(decisionId=uuid.uuid4().hex, time=received.isoformat(), project=project_id,
                source="api", modelId=model_id, modelVersion=None, policyVersion=None, policy=None,
                name=name, photoHash=None, verdict="재검", reasons=["processing_failed"], regions=[], overrideHistory=[])
    # Which line sent this record: the key's number and the equipment name it had at this moment. A person who
    # must find the part of a record without a photo starts there. Records of earlier versions have none.
    item["lineKey"] = dict(id=key_id, name=line_keys.key_name(key_folder, key_id))
    item["designationRevision"] = admission[1]  # stored with the decision, like the model files (model_binding.pass_stop)
    if unproven:
        item["capture"] = "unproven"  # no value is a proof in this release
    data = None
    recorded = reserved = unnamed = False  # ``unnamed``: nobody could find this request again, so it is only refused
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
        # A request that can be found again always leaves a record: what cannot be judged is a re-check with its reason.
        refused, recorded = None, line_photo.can_be_found(partId, sent_key)  # a commissioning request answers as production
        if recorded:
            refused = getattr(request.state, "line_refused", None) or line_photo.refusal(data, routes.MAX_FILE_BYTES)
        else:
            unnamed = True
            line_photo.require_photo(data, routes.MAX_FILE_BYTES)
            unnamed = False
        if data and len(data) <= routes.MAX_FILE_BYTES:
            # Before anything else can fail: whatever becomes of this request, it can be compared with what the device sent.
            item["photoHash"] = hashlib.sha256(data).hexdigest()
        if data and (refused or len(data) <= routes.MAX_FILE_BYTES) and commissioning is None and former is None:
            _photo_arrived(key_folder, key_id, model_id, received.timestamp())
        if idempotency_key is not None and not line_photo.REQUEST_KEY.fullmatch(idempotency_key):
            if not partId:
                raise ApiV2Error(422, "invalid_key", "요청 키 형식을 확인하세요.")
            refused, idempotency_key = refused or "invalid_request_key", None  # nothing a resend could be found by
        if idempotency_key is not None:
            identity = [requested_model, name, hashlib.sha256(data).hexdigest(), timeoutSeconds]
            if bundleId:
                identity.append(bundleId)
            if partId:
                identity.append({"partId": partId})
            fingerprint = json.dumps(identity)
            taken = line_answers.take_request(project, idempotency_key, fingerprint, key_id, owner=_PROCESS_INSTANCE,
                                              decision_id=item["decisionId"], unproven=unproven,
                                              arrived=dict(item, approximatePart=partId is None, **({"partId": partId} if partId else {})),
                                              only_key=lambda: _only_key(key_folder, project_id, key_id))
            replay = taken.answer
            if replay is not None:
                if line_answers.is_open(replay["decisionId"]):
                    raise ApiV2Error(503, "decision_pending", "이 키의 검사가 아직 확정되지 않았습니다.",
                                     details=dict(decisionId=replay["decisionId"]))
                if taken.unproven and not replay.get("capture"):
                    # The same request, now with what the device knows of its photo.
                    line_answers.mark_unproven(project, idempotency_key, replay["decisionId"], data=data)
                    replay["capture"] = "unproven"
                replay.pop("carriedCheck", None)
                # The part number is part of what this key was reserved with (the fingerprint compared
                # above), so the one sent now is the one stored: a record kept without it still says it.
                if partId and not replay.get("partId"):
                    replay["partId"] = partId
                try:
                    replay = current_answer(project, replay, data=data, name=name)
                except ApiV2Error as gone:
                    if gone.code != "source_decision_changed":
                        raise
                    return _resend_not_passed(replay, gone.code)  # the record was taken back just now, or before
                except Exception:
                    logging.exception("The record of a resend could not be compared again")
                    # Only a pass can have become too lenient; the copy kept with the key says every other answer.
                    if replay["verdict"] == "합격" and line_answers.PASS_RELEASED:
                        return _resend_not_passed(replay, STOP_UNCONFIRMED)
                    return replay
                if replay["verdict"] == "합격" and line_answers.PASS_RELEASED:  # when not, ``handed_out`` answers
                    stopped = _pass_refused(project, replay, data=data, name=name, deadline=deadline)
                    if stopped:
                        # Kept for every reason, also for a hold that ends later (a label that is gone again): a key never
                        # gets a better answer than the one it was given. A new photo has a new key.
                        kept = line_answers.keep_refusal(project, replay["decisionId"], stopped, data=data)
                        return _resend_not_passed(replay, stopped, kept)
                    def late_resend():
                        kept = line_answers.keep_refusal(project, replay["decisionId"], "timeout", data=data)
                        return _resend_not_passed(replay, "timeout", kept)

                    request.state.late_line_answer = late_resend
                return replay
            reserved, request.state.line_request = True, (project, idempotency_key)
            item["decisionId"] = taken.decision_id
            if taken.unproven:
                unproven, item["capture"] = True, "unproven"
        if former is not None:
            raise former
        rejected = line_answers.found(project, idempotency_key) if reserved else None
        if rejected is not None:
            # The model has rejected this photo already and the record could not be written. It is not evaluated again.
            item = dict(rejected, **({"capture": "unproven"} if unproven else {}))
            if not item.get("linePixels"):
                item["linePixels"] = _pixels(data)  # the process ended before the picture was compared
        elif unread:
            item.update(reasons=[refused or STOP_UNCONFIRMED])
        elif refused:
            if not follows_designation:
                try:
                    routes.require_model_kind(project, model_id, kind="inspection")
                    designation.require_designated(project, model_id, "line")
                except ApiV2Error as other:
                    if other.code in REFUSALS:
                        raise
            item.update(reasons=[refused])
        elif len(data) > routes.MAX_FILE_BYTES:
            item.update(reasons=["too_large"])
        else:
            routes.require_model_kind(project, model_id, kind="inspection")
            if not follows_designation:
                designation.require_designated(project, model_id, "line")
            if _too_late(deadline):
                item.update(reasons=["timeout"])  # nobody waits for this answer; the evaluation stays free for others
            elif _slot.acquire(blocking=False):
                keep = None
                if commissioning is None:
                    known = dict(item, approximatePart=partId is None, **({"partId": partId} if partId else {}))
                    keep = functools.partial(line_answers.keep_reject, project, known, line_key=key_id, data=data,
                                             key=idempotency_key, fingerprint=fingerprint if reserved else None)
                try:
                    future = _executor.submit(contextvars.copy_context().run, _evaluate, request, project, model_id, data,
                                              name, keep)
                except BaseException:
                    _slot.release()
                    raise
                # Here, and not when the request ends: the slot belongs to the evaluation. A request that hangs after its
                # photo was scored must not keep every other line at ``inference_busy``.
                future.add_done_callback(lambda unused, slot=_slot: slot.release())
                line_flights.evaluating(future, key_id, project_id)
                scored = future.result(timeout=max(0., deadline - time.monotonic()))
                unscored = dict(item)
                item.update(scored)
                if recorded and (item.get("reasons") or [None])[0] in pass_invariant.FAILURES and line_photo.broken(data):
                    failed("unreadable")
                if commissioning is None:
                    _note_error(key_folder, key_id, received.timestamp(), None)
            else:
                item.update(reasons=["inference_busy"])
    except TimeoutError:
        if idempotency_key is not None and not reserved:
            raise
        failed("timeout")
    except ApiV2Error as exc:
        if commissioning is None and follows_designation and exc.code in ("unsupported_model", "model_deleted", "model_not_ready",
                                               "training_history_unavailable", "engine_error", "line_model_mode", "not_found"):
            _note_error(key_folder, key_id, received.timestamp(), exc.message)
        if unnamed or (idempotency_key is not None and not reserved) or exc.code in REFUSALS:
            raise
        failed(exc.code)
    except Exception:
        if idempotency_key is not None and not reserved:
            raise
        photo_broken = bool(recorded and data and line_photo.broken(data))
        failed("unreadable" if photo_broken else "processing_failed")
        if commissioning is None and follows_designation and not photo_broken:
            _note_error(key_folder, key_id, received.timestamp(), "운영 모델을 불러올 수 없습니다.")
    try:
        item["modelDisplayName"] = model_reference(project, model_id)
    except Exception:  # a name decides no answer
        item["modelDisplayName"] = "학습 모델"
    item["approximatePart"] = partId is None
    if partId:
        item["partId"] = partId
    try:
        try:
            if unread and commissioning is None:
                raise SettingsUnreadable
            record_line(project, item, idempotency_key, group=partId or bundleId, data=data, part_id=partId,
                        received_at=received.timestamp(), admission=admission if follows_designation else None,
                        normal_revision=normal_revision, rule_revision=rule_revision, commissioning=commissioning,
                        region_revision=region_revision, wait_limit=None, deadline=deadline, answering=True,
                        arrived=arrived)
        except SettingsUnreadable:
            if commissioning is not None:
                raise
            _record_unread(project, item, idempotency_key, data)
    except Exception as exc:
        # The record's transaction did not commit (a locked ledger, for one): nothing of this answer is kept, so
        # no verdict is given. The request key is released (``infer``), so the same request sent again is decided again.
        line_answers.close(item["decisionId"])
        if isinstance(exc, ApiV2Error):
            raise
        logging.exception("A line decision could not be recorded")
        raise ApiV2Error(503, "decision_pending",
                         "판정을 기록하지 못했습니다. 같은 요청 키와 사진으로 다시 보내십시오.",
                         details=dict(decisionId=item["decisionId"]) if reserved else None) from exc
    if data and item.get("photoHash") and commissioning is None:
        evaluation_newness.note(project, data)  # the record is kept; read by a thread of its own, after the answer
    if item["verdict"] != "합격":
        return item
    if commissioning is not None:
        stopped = STOP_UNCONFIRMED if line_stops.waiting(project) else "timeout" if _too_late(deadline) else None
        request.state.late_line_answer = lambda: _never_answered(project, item, "timeout", commissioning=commissioning)
        return _never_answered(project, item, stopped, commissioning=commissioning) if stopped else item
    # Between the record's commit and this answer a person may have decided the record or the same picture, and what holds
    # automatic pass may have changed. The first answer is derived exactly as a resend would be: the record as it stands,
    # then ``_pass_refused``. A pass is answered only when both could be read; when not, the record stays what it was
    # written as (``line_answers.opened``), and the answer says the same.
    answer = item
    try:
        answer = current_answer(project, item, data=data, name=name)
        stopped = None
        if answer["verdict"] == "합격":
            stopped = _pass_refused(project, answer, data=data, name=name, deadline=deadline)
    except Exception as failure:
        if isinstance(failure, ApiV2Error) and failure.code == "source_decision_changed":
            stopped = failure.code  # taken back between the commit and this look
        else:
            logging.exception("A line pass could not be compared again before its answer")
            stopped = line_answers.NOT_DELIVERED
    if stopped:
        return _never_answered(project, dict(answer), stopped)
    if answer["verdict"] != "합격":
        line_answers.withhold(item["decisionId"], None)
    elif getattr(request.state, "line_hand_over", False):
        request.state.late_line_answer = lambda: _never_answered(project, dict(answer), "timeout")
    else:
        line_answers.finish(item["decisionId"], True)  # called without the HTTP route: returning is the hand-over
    return answer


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
    line_keys.require_line()
    if not getattr(request.state, "line_key_id", None):
        raise ApiV2Error(401, "key_required", "라인 키가 필요합니다.")
    project = routes._project(request)
    key_id = request.state.line_key_id
    name = line_keys.key_name(Path(project["project_dir"]).parent, key_id)
    with decision_records.connection(store.v2_dir(project)) as db:
        return line_commissioning.change(db, key_id, name, body.run, body.seconds)


class NotDelivered(BaseModel):
    """The device says that a pass it was answered did not arrive where it counts."""
    requestKey: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9._:-]{1,128}$")]
    decisionId: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    # The controller did not take the result; the part's own time was over; the line computer restarted in between; the
    # device cannot prove that the photo is this part's.
    reason: Literal["plc_not_accepted", "deadline_passed", "restart", "capture_unproven"]


class NotDeliveredResult(BaseModel):
    """What the record says after the call. Never a pass."""
    decisionId: str
    verdict: str
    reasons: list[str]


@router.post("/line-answers/not-delivered", openapi_extra=policy("direct", NotDelivered))
def line_answer_not_delivered(project_id: str, body: NotDelivered, request: Request) -> NotDeliveredResult:
    """A stored pass becomes a re-check (``not_delivered``) because it did not reach the controller in time (line key only)."""
    line_keys.require_line()
    if not getattr(request.state, "line_key_id", None):
        raise ApiV2Error(401, "key_required", "라인 키가 필요합니다.")
    project = routes._project(request)
    key_id = request.state.line_key_id
    with store.project_lock(project), decision_records.connection(store.v2_dir(project)) as db:
        db.execute("begin immediate")
        known = db.execute("select 1 from mes.sqlite_master where name='line_requests'").fetchone()
        columns = {row[1] for row in db.execute("pragma mes.table_info(line_requests)")} if known else set()
        row = db.execute(f"select decision,{'line_key' if 'line_key' in columns else 'null'} from mes.line_requests "
                         "where key=?", (body.requestKey,)).fetchone() if known else None
        if row is None:
            raise not_found("요청 키")
        first = json.loads(row[0]) if row[0] is not None else {}
        owner = row[1] or (first.get("lineKey") or {}).get("id")
        if owner != key_id and (owner is not None or not _only_key(Path(project["project_dir"]).parent, project_id, key_id)):
            raise ApiV2Error(409, "idempotency_conflict", "다른 라인 키가 사용한 요청 키입니다.")
        if not first:
            raise ApiV2Error(503, "decision_pending", "이 키의 검사가 아직 확정되지 않았습니다.")
        if first["decisionId"] != body.decisionId:
            raise ApiV2Error(409, "decision_mismatch", "이 요청 키의 판정 번호가 아닙니다. 응답의 decisionId를 확인하십시오.")
        stored = db.execute("select body from mes.decisions where id=?", (body.decisionId,)).fetchone()
        if stored is None:
            raise ApiV2Error(409, "decision_record_missing", "이 요청의 결정 기록을 찾을 수 없습니다.")
        item = json.loads(stored[0])
        line_answers.withdraw(db, project, item, body.reason, key=body.requestKey)
        shown = stored_values.record(item)
        return dict(decisionId=shown["decisionId"], verdict=shown["verdict"], reasons=shown["reasons"])


# (ledger file, digest, mark of its last write, size) of the kept photos this process has read and decoded once
_readable = set()
_broken = set()   # the same keys, of files that were read and are not the photo that was judged or cannot be decoded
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
        with Image.open(BytesIO(data)) as image:  # verify() accepts a JPEG that stops in the middle
            image.draft("L", (1, 1))
            image.load()
    except (OSError, SyntaxError, ValueError, EOFError, Image.DecompressionBombError):
        return ApiV2Error(409, "review_origin_missing", "검사 사진을 읽을 수 없습니다. 원본을 다시 확인하십시오.")
    return None


def _ledger(db):
    return next((row[2] for row in db.execute("pragma database_list").fetchall() if row[1] == "mes"), None)


_looked = contextvars.ContextVar("line_photos_looked_at", default=None)


@contextmanager
def looked_at(project, decision_id):
    """Read the photo of this line record now, before the caller takes the project's lock. Inside, whoever asks
    whether it can be shown (``decision_basis``, ``check_photo``) gets that answer: a line request never waits for
    the lock while a photo is being read."""
    found = {}
    with decision_records.connection(store.v2_dir(project)) as db:
        row = db.execute("select body from mes.decisions where id=?", (decision_id,)).fetchone()
        item = json.loads(row[0]) if row else {}
        if item.get("source") == "api" and item.get("photoHash"):
            try:
                _review_bytes(db, dict(item, fieldImageAvailable=True))
                found[item["photoHash"]] = None
            except ApiV2Error as fault:
                found[item["photoHash"]] = fault
    token = _looked.set(found)
    try:
        yield
    finally:
        _looked.reset(token)


@contextmanager
def without_photos():
    """For code that holds the project's lock and does not need to know which photos can be shown."""
    token = _looked.set({})
    try:
        yield
    finally:
        _looked.reset(token)


def check_photo(db, item):
    """Raises when the photo of this record cannot be shown or is not the one that was judged."""
    looked = _looked.get()
    if looked is None:
        _review_bytes(db, item)
    elif (fault := looked.get(item.get("photoHash"), not_found("현장 검사 사진"))) is not None:
        raise fault


def _review_bytes(db, item):
    """Bind the photo being shown or confirmed to the exact retained input."""
    digest = item.get("photoHash")
    if not digest or not item.get("fieldImageAvailable"):
        raise not_found("현장 검사 사진")
    data = unverified_photo(db, digest)
    if data is None:
        raise not_found("현장 검사 사진")
    fault = _photo_fault(data, digest)
    if fault:
        with _readable_guard:
            # The list is told too: it stops offering this record as one with a photo.
            _readable.difference_update({key for key in _readable if key[1] == digest})
        raise fault
    return data


def photos_gone(db, digests):
    """``(gone, broken)`` of these kept line photos, without reading one: what a list of thousands can ask. ``broken``: still
    there, and ``unreadable_photos`` has read this very file before and could not show it. Another write of it is another file."""
    if _looked.get() is not None:
        return unreadable_photos(db, digests), set()
    ledger, kept = _ledger(db), which_kept(db, digests)
    with _readable_guard:
        broken = {digest for digest, photo in kept.items() if (ledger, digest, photo.mark, photo.size) in _broken}
    return set(digests) - kept.keys(), broken


def unreadable_photos(db, digests):
    """Which of the kept line photos named by ``digests`` cannot be shown or compared any more (gone, not
    the bytes that were judged, or not decodable): the same answer as ``_review_bytes``, for the review
    queue. A photo that was read once is read again only after another write of it (a replaced photo can have the same
    length); one that fails is read every time. The store that holds the photo says whether it was written again: a file
    beside the ledger by its own mark (``Kept.mark``), a photo in the ledger by the number the ledger gives each write.
    Every statement is read to its end, so the ledger can be detached afterwards."""
    if _looked.get() is not None:
        return {digest for digest in digests if _looked.get().get(digest) is not None}
    ledger = _ledger(db)
    kept = which_kept(db, digests)
    stored, writes = [digest for digest, photo in kept.items() if photo.mark[0] == "ledger"], {}
    if stored:
        try:
            mark_image_writes(db)
            writes = dict(db.execute("select digest,n from mes.field_image_writes where digest in "
                                     "(select value from json_each(?))", (json.dumps(stored),)).fetchall())
        except sqlite3.OperationalError:
            pass  # the ledger is busy or read-only: read every photo of it this time
    bad = set()
    for digest in digests:
        photo, key = kept.get(digest), None
        if photo is not None:
            mark = writes.get(digest) if photo.mark[0] == "ledger" else photo.mark
            # No mark says nothing about the bytes: such a photo is read every time.
            key = (ledger, digest, mark, photo.size) if mark is not None else None
            with _readable_guard:
                if key is not None and key in _readable:
                    continue
        data = unverified_photo(db, digest) if photo is not None else None   # None: it cannot be read this time
        if data is None or _photo_fault(data, digest):
            bad.add(digest)
            if data is not None and photo.mark[0] not in ("ledger", "arriving"):
                with _readable_guard:
                    _broken.add(key)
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
            check_photo(db, item)
        except ApiV2Error:
            return "part", True
    return basis, False


class LineConfirmation(BaseModel):
    expectedClaim: review_claims.ClaimGuard = None
    revision: int
    verdict: Literal["OK", "NG"] | None
    # A pass without the photo (it was not kept, or it cannot be read any more): the person states that the part itself
    # was checked, and how. Both are required for such a pass and are stored with the decision.
    partChecked: bool = False
    note: str = Field(default="", max_length=1000)
    # How long the photo (or the part-check form of a record without one) was on screen before the decision (ms).
    # A pass reported under ``inspection.MIN_VISIBLE_MS`` is refused. Absent means unmeasured and is not refused.
    visibleMs: int | None = Field(default=None, ge=0, le=86_400_000)
    # What was on the screen at the press. It decides nothing (``seen_values``).
    seen: seen_values.Hidden = None


def confirmation_basis(item):
    """Can a person decide this line record, and on what. The one rule of the confirmation route, the
    review queue and the assistant.

    ``photo``: the photo the line sent was kept. It is shown, and its bytes are compared with the record
    before a decision is taken. ``part``: no photo was kept, and the record is an automatic answer with
    its field assignment (one that is there in whatever form: a damaged one is no reason to ask nobody) or a withdrawn pass. The part itself is checked: a reject is recorded as it is, a
    pass needs the person's statement and note. The same for a pass that was not handed over. ``None``: nothing a
    person can decide (a request that was never scored, another kind of record). That a photo is stored does not say
    that it was scored: both are asked."""
    if not isinstance(item, dict) or item.get("source") != "api":
        return None
    returned = item.get("sourceDecisionChanged")
    answered = item.get("fieldAssignment") is not None or isinstance(returned, dict) and bool(returned)
    if item.get("fieldImageAvailable") is True and (answered or item.get("modelVerdict") is not None):
        return "photo"
    if answered or item.get("answerState") in (line_answers.UNCONFIRMED, line_answers.NOT_DELIVERED):
        return "part"
    return None


# The same rule over the stored records, for the queue (compared with the function above by a test).
_ANSWERED_SQL = """(coalesce(json_type(body,'$.fieldAssignment'),'null')<>'null'
      OR (json_type(body,'$.sourceDecisionChanged')='object' AND json_extract(body,'$.sourceDecisionChanged')<>'{}'))"""
BASIS_SQL = f"""CASE WHEN json_extract(body,'$.source') IS NOT 'api' THEN NULL
    WHEN json_type(body,'$.fieldImageAvailable')='true'
     AND (coalesce({_ANSWERED_SQL},0) OR json_extract(body,'$.modelVerdict') IS NOT NULL) THEN 'photo'
    WHEN coalesce({_ANSWERED_SQL},0) OR json_extract(body,'$.answerState') IN ('unconfirmed','not_delivered')
    THEN 'part' END"""
PART_CHECK = "사진이 보관되지 않은 기록입니다. 부품을 직접 확인했음을 표시하고 확인한 내용을 입력하십시오."
PART_CHECK_NOT_AVAILABLE = "이 기록에는 부품 직접 확인을 남길 수 없습니다."
PART_CHECK_KEPT, PART_CHECK_UNCHANGED = " 판정은 재검으로 유지됩니다.", " 판정은 바뀌지 않았습니다."
SETTLE_PART = "사진이 보관되지 않은 기록입니다. 합격으로 정리하려면 부품을 직접 확인했음을 표시하고 확인한 내용을 사유에 입력하십시오."
SETTLE_UNREADABLE = "보관한 사진을 읽을 수 없는 기록입니다. 합격으로 정리하려면 부품을 직접 확인했음을 표시하고 확인한 내용을 사유에 입력하십시오."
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
    # A pass that is held since its sample assignment says nothing: a good ends that (``carried.store_line``), whoever gives it.
    # Without a kept photo that good is the last word of a pass, whatever a line was told since: there is nothing to say again.
    said = verdict == "OK" and decision_records.good_without_sample(item)
    held = decision_records.sample_unreadable(item) and not said
    if pending is None and previous == verdict and (said or line_answers.refusal(item) is None and not (verdict == "OK" and held)):
        # Said already. A pass that a line was refused since is a re-check now, and is given anew.
        raise ApiV2Error(409, "revision_conflict", "최신 판정을 다시 확인하십시오.")
    if pending is not None and not second and verdict == pending["verdict"]:
        # The same person can never supply both confirmations.
        raise ApiV2Error(409, "second_check_same_person",
                         "이미 판정한 사진입니다. 두 사람 확인 대상이므로 다른 사람이 확인해야 합니다.")
    if checked:
        event.update(partChecked=True, note=note)
    if unreadable:
        event["photoUnreadable"] = True  # decided without the photo: it could not be read
    if verdict == "OK" and verdicts.rejected_first(item):
        # The line was answered 불합격 and rejected the part (``verdicts`` rule 9): a good opinion, no verdict. It waits for
        # nobody, and the part is inspected again with a new request.
        event.update(event="disagreement", decision=None, opinion="OK",
                     act=dict(kind=verdicts.DISAGREE, verdict="NG", via="decide"))
        return event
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
        # One that is held as above, with its photo kept, is a re-check that this pass ends: it is drawn like any other. (Of a
        # part without a photo nobody can be the second person, and its good makes no pass.)
        rests = held and confirmation_basis(item) == "photo" and not unreadable
        waits = bool(verdict == "OK" and (item.get("verdict") != "합격" or rests)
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
    if out["humanVerdict"] is not None and not (out["humanVerdict"] == "OK" and out["verdict"] == "재검"):
        return out["humanVerdict"]
    return {"합격": "OK", "불합격": "NG"}.get(out["verdict"], "REVIEW")


def needs_statement(project, state, db, item, basis, restored=False):
    """Does a person's good on this record need the statement that the part itself was checked? Nobody saw a photo of this
    part, and the good turns it into a pass. Confirming a pass the line was already given makes nothing more lenient and
    needs none, as long as every reader is told that pass now: one that is held is a re-check, and the good ends it."""
    return basis == "part" and (restored or not decision_records.passes_for_everybody(project, state, db, item))


class LinePassBasis(BaseModel):
    """``statement``: a person's good on this record needs the statement that the part itself was checked, and how. Else it
    rests on the kept photo, or it confirms a pass that stands for everybody (``needs_statement``)."""
    statement: bool


@router.get("/line-decisions/{decision_id}/pass-basis", openapi_extra=policy("read"))
def line_pass_basis(project_id: str, decision_id: str, request: Request) -> LinePassBasis:
    """What a good on this record rests on now, for the page that asks for the statement. The same is asked again when the
    good is stored (``confirm_line``)."""
    from . import restored_passes

    project = routes._project(request)
    with looked_at(project, decision_id), decision_records.connection(store.v2_dir(project)) as db:
        row = db.execute("select body from mes.decisions where id=?", (decision_id,)).fetchone()
        item = json.loads(row[0]) if row else {}
        restored = item.get("source") == "api" and restored_passes.held(db, decision_id)
        basis = decision_basis(db, item)[0] or ("part" if restored else None)
        if basis is None:
            raise not_found("현장 검사")
        return LinePassBasis(statement=needs_statement(project, store.metadata(project)[0], db, item, basis, restored))


def part_check_not_available(item):
    return ApiV2Error(422, "part_check_not_available", PART_CHECK_NOT_AVAILABLE + (
        PART_CHECK_KEPT if item.get("verdict") == "재검" else PART_CHECK_UNCHANGED))


@router.put("/line-decisions/{decision_id}/confirmation", openapi_extra=policy("write", LineConfirmation))
@line_keys.for_the_line
@line_stops.announces(lambda given: given["body"].verdict != "OK")
def confirm_line(project_id: str, decision_id: str, body: LineConfirmation, request: Request) -> LineConfirmed:
    project = routes._project(request)
    repeats.ensure(project)  # before the ledger is reserved below

    def apply(db, state):
        row = db.execute("select body from mes.decisions where id=?", (decision_id,)).fetchone()
        item = json.loads(row[0]) if row else {}
        if body.verdict == "OK" and item and stored_values.marks(stored_values.record(item)):
            raise ApiV2Error(409, stored_values.UNREADABLE, stored_values.MESSAGE)
        # A withdrawn pass can be decided even when its photo was not kept: the part itself was checked.
        from . import restored_passes
        restored = item.get("source") == "api" and restored_passes.held(db, decision_id)
        basis = confirmation_basis(item) or ("part" if restored else None)
        if basis is None:
            raise not_found("현장 검사")
        history = item["overrideHistory"]
        waiting = item.get("lineSecondCheck") or {}
        second = waiting.get("state") == "pending" and waiting.get("first") != user
        from .access import blind_reader, unaware
        actor = getattr(request.state, "team_actor", None)
        blind = blind_reader(project, state, actor)
        if body.revision != len(history):
            raise ApiV2Error(409, "revision_conflict", "최신 판정을 다시 확인하십시오.")
        inspection.refuse_hasty_pass(body.visibleMs, body.verdict == "OK")   # with a photo as well as with a statement
        # A statement is never dropped in silence: stored, or refused. A reject is taken whatever comes with it, and the
        # answer names the fields that were not stored (``notStored``).
        note = body.note.strip()
        stated = bool(body.partChecked and note)
        sent = [name for name, value in (("partChecked", body.partChecked), ("note", note)) if value]
        if sent and body.verdict is None:
            raise part_check_not_available(item)   # asked before the next one, which only a waiting pass gets
        if blind and second and body.verdict is None:
            # This account is not told that there is a decision to take back: the answer of an undecided record.
            raise ApiV2Error(409, "revision_conflict", "최신 판정을 다시 확인하십시오.")
        unreadable = False
        if basis == "photo" and body.verdict is not None:
            # The kept photo was compared with the record just now (``looked_at``). One that cannot be read
            # any more is no photo to decide on: the record is decided like one whose photo was not kept.
            basis, unreadable = decision_basis(db, item)
        asked = body.verdict == "OK" and needs_statement(project, state, db, item, basis, restored)
        if sent and body.verdict == "OK" and not asked and not (basis == "part" and stated):
            raise part_check_not_available(item)   # with a photo to decide on, and an incomplete one that nobody asked for
        # A pass on a kept photo rests on that photo, sent to this account. Without one it rests on the statement, which
        # the first person can give while the project takes it. The second person has only the photo.
        if body.verdict == "OK" and basis == "photo":
            shown.require(project, user, shown.line(decision_id))
        elif body.verdict == "OK" and stated:
            shown.require_part(state, second=second)
        checked = basis == "part" and body.verdict == "OK" and stated
        event = line_action(item, user, body.verdict, percent=review_claims.percent(state),
                            decision_id=decision_id, checked=checked, note=note, unreadable=unreadable)
        if event.get("secondCheck") in ("agreed", "disagreed"):
            said = [entry for entry in history if isinstance(entry, dict)]
            # An entry nobody can read could name anybody: what was displayed before cannot be said then.
            event["firstOpinionHidden"] = all(
                history_entries.of_line(entry, place) for place, entry in enumerate(history, 1)) and unaware(state, actor, next(
                    (entry for entry in reversed(said) if entry.get("actor") == waiting.get("first")), {}), said)
        if asked and not checked:
            if not shown.part_check_allowed(state):
                raise ApiV2Error(422, "part_check_off", shown.PART_OFF)
            raise ApiV2Error(422, "part_check_required", PART_CHECK_UNREADABLE if unreadable else PART_CHECK)
        # Every action is appended to the record's history and what stands is derived from the whole history
        # and the current facts (``verdicts.line``). Nothing is restored from a saved earlier state.
        repeats.keep_line_base(item)
        repeats.freeze_line(item)
        was_pass = item.get("verdict") == "합격"
        if body.visibleMs is not None and body.verdict is not None:
            event["visibleMs"] = body.visibleMs   # appended with the action, never changed afterwards
        if body.seen is not None and body.verdict is not None:
            event["seen"] = body.seen.model_dump()
        event.update(shown.by_assistant(request))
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
                    change.pop("seen", None)
        return event, dict(_told_a_person(request, project, state, db, item), revision=len(history),
                           notStored=sent if body.verdict == "NG" else [])

    # A question alone writes nowhere (``pass_releases.trial``).
    user = inspection.actor(request)
    pass_releases.require_countable(project)
    # A card has looked at the photo before it took the lock that it asks this under.
    with (nullcontext() if pass_releases.only_asked() else
          looked_at(project, decision_id) if body.verdict is not None else without_photos(),
          store.project_lock(project), (pass_releases.trial(project) if pass_releases.only_asked()
                                        else decision_records.connection(store.v2_dir(project))) as db):
        state = store.metadata(project)[0]
        claim = review_claims.active_claim(state, f"line/{decision_id}")
        require = review_claims.require_for_undo if body.verdict is None else review_claims.require_expected
        require(claim, user, body.expectedClaim)
        if claim.get("owner") not in (None, user):
            raise ApiV2Error(409, "claimed", "다른 사람이 검토 중입니다.")
        if not db.in_transaction:
            db.execute("begin immediate")
        event, answer = pass_releases.checked(project, db, lambda: apply(db, state), own=[decision_id])
    inspection.after_decision(project)
    if event.get("event") != "undo":   # after one's own undo the record is undecided again: a claim taken for it stays
        _claim_ends(project, state, decision_id, user)
    return answer


def _claim_ends(project, state, decision_id, user):
    """The decision is stored. The claim taken for it ends with it, so that the next person can take the record at once."""
    try:
        review_claims.end_claims(project, state, [f"line/{decision_id}"], user)
    except (ApiV2Error, sqlite3.Error, OSError):
        # The answer has to say that the decision is stored. The claim ends by itself later.
        logging.getLogger(__name__).warning("A claim could not be ended after its decision", exc_info=True)


def _told_a_person(request, project, state, db, item):
    """The answer to a person's decision on a line record: what stands now, as every list says it. After a good opinion on a
    part the line was told to reject, also why the verdict stays (ruling of 2026-12-22)."""
    from . import display_names, report_tables

    told = decision_records.stands_now(project, state, db, item)
    last = item["overrideHistory"][-1]
    if verdicts.rejected_first(item) and "OK" in (last.get("opinion"), last.get("decision")):
        who = report_tables.report_person(request)(last["actor"])
        told["reasonDetails"] = [*told["reasonDetails"], dict(code="first_answer_rejected", message=(
            f"사람 의견: 양품 ({who}, {display_names.local_timestamp(last['at'], display_names.display_zone(request))}). 라인에 불합격으로 답한 부품이므로 "
            "판정은 불합격입니다. 부품을 다시 쓰려면 새 요청으로 다시 검사하십시오."))]
    answer = decision_records.as_sent(told)
    if warning := getattr(db, "withdraw_warning", None):
        answer["passCopyWarning"] = warning
    if warning := getattr(db, "correction_warning", None):
        answer["correctionWarning"] = warning
    return answer


class LineSettlement(BaseModel):
    """A manager's settlement of a disagreement on a line record (``verdicts`` rule 2): the decision that
    stands from now on and why, both kept in the record's history."""
    revision: int = Field(ge=1)
    verdict: Literal["OK", "NG"]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    # As good without a photo that can be shown: the manager states that the part itself was checked. How, says ``reason``.
    partChecked: bool = False
    visibleMs: int | None = Field(default=None, ge=0, le=86_400_000)   # as in ``LineConfirmation``
    seen: seen_values.Hidden = None


@router.put("/line-decisions/{decision_id}/settlement", openapi_extra=policy("write", LineSettlement))
@line_keys.for_the_line
@line_stops.announces(lambda given: given["body"].verdict != "OK")
def settle_line(project_id: str, decision_id: str, body: LineSettlement, request: Request) -> LineDecision:
    """A manager settles a disagreement on a line record (이견 정리) with a decision and a written reason. A settlement as good
    asks what a decision as good asks (``confirm_line``): the kept photo, sent to this account, or without one the statement
    that the part itself was checked, where the project takes it. One as defect needs neither."""
    project = routes._project(request)
    repeats.ensure(project)  # before the ledger is reserved below
    good = body.verdict == "OK"
    with looked_at(project, decision_id) if good else without_photos(), store.project_lock(project), decision_records.connection(store.v2_dir(project)) as db:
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
        user = inspection.actor(request)
        if good and stored_values.marks(stored_values.record(item)):
            raise ApiV2Error(409, stored_values.UNREADABLE, stored_values.MESSAGE)
        inspection.refuse_hasty_pass(body.visibleMs, good)
        rests = {}
        if good:
            basis, unreadable = decision_basis(db, item)
            if basis == "photo":
                if body.partChecked:
                    raise part_check_not_available(item)
                shown.require(project, user, shown.line(decision_id))
            else:
                shown.require_part(state, second=False)
                if not body.partChecked:
                    raise ApiV2Error(422, "part_check_required", SETTLE_UNREADABLE if unreadable else SETTLE_PART)
                rests = dict(partChecked=True, note=body.reason, **({"photoUnreadable": True} if unreadable else {}))
        disputed = (standing["by"] or {}).get("verdict") if standing["kind"] == "disputed" else item.get("humanVerdict")
        if body.visibleMs is not None:
            rests["visibleMs"] = body.visibleMs
        if body.seen is not None:
            rests["seen"] = body.seen.model_dump()
        event = dict(actor=user, at=datetime.now(timezone.utc).isoformat(),
                     revision=len(history) + 1, event="settlement", decision=body.verdict, previous=disputed,
                     reason=body.reason, act=dict(kind=verdicts.SETTLE, verdict=body.verdict), **rests)
        was_pass = item.get("verdict") == "합격"
        history.append(event)
        out, returned = repeats.derive_line(db, item, deleted=lambda: inspection.deleted_run_ids(state),
                                            task=project.get("task"))
        repeats.store_line(db, project, item, out, alert=returned is not None, was_pass=was_pass)
        answer = _told_a_person(request, project, state, db, item)
    inspection.after_decision(project)
    _claim_ends(project, state, decision_id, event["actor"])
    return answer


@router.get("/line-decisions/{decision_id}/photo", response_class=Response, responses={200: {"content": {"image/png": {}}}}, openapi_extra=policy("read"))
def line_review_photo(project_id: str, decision_id: str, request: Request):
    line_keys.require_line()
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
        # Any line photo that was kept can be looked at, also one that nobody can or has to decide.
        data = _review_bytes(db, dict(item, fieldImageAvailable=True))
    out = BytesIO()
    with Image.open(BytesIO(data)) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
        if view_only:
            image.thumbnail((2048, 2048))
        image.save(out, format="PNG")
    return shown.sent_response(request, project, shown.line(decision_id), out.getvalue(), media_type="image/png",
                               headers={"Cache-Control": "no-store"})
