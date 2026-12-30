"""Human-reviewed SAM proposals for detection and semantic segmentation."""

import atexit
import base64
import hashlib
import io
import json
import os
import subprocess
import threading
import time
import uuid
from concurrent.futures import Future
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Request
from PIL import Image
from .one_press import Receipt
from pydantic import BaseModel, ConfigDict, Field

from backend.assistant.catalogue import policy
from backend.engine.process_isolation import session_isolation
from . import detection, photo_pages, routes, segmentation, store
from .errors import ApiV2Error, not_found

router = APIRouter(prefix="/projects/{project_id}")
_lock = threading.Lock()
_process = None
# One request takes no longer than this, the wait for the request before it included.
LIMIT_S = 120
_ran_out = 0  # how many requests the engine left without an answer for the whole limit


def shutdown():
    global _process
    if _process is not None:
        _process.kill()
        _process.wait()
        _process = None


atexit.register(shutdown)


def unavailable():
    return ApiV2Error(503, "smartlabel_unavailable", "스마트 라벨링 엔진을 확인하십시오.")


def _exchange(process, payload, reply):
    # A pipe may block both before the first byte and after a partial line.
    # Keep this request tied to its own child even if it is replaced.
    try:
        process.stdin.write(json.dumps(payload) + "\n")
        process.stdin.flush()
        line = process.stdout.readline()
        if not line.endswith("\n"):
            raise ValueError("Incomplete smart labeling reply")
        reply.set_result(json.loads(line))
    except Exception as exc:
        reply.set_exception(exc)


def infer(payload):
    global _process, _ran_out
    until, seen = time.monotonic() + LIMIT_S, _ran_out
    if not _lock.acquire(timeout=max(0, until - time.monotonic())):
        raise unavailable()
    try:
        if _ran_out != seen or time.monotonic() >= until:
            # The request before this one ran into the limit: the engine does not answer.
            raise unavailable()
        try:
            if _process is None or _process.poll() is not None:
                _process = subprocess.Popen(
                    [
                        os.environ["MODU_SMARTLABEL_PYTHON"],
                        "-u",
                        "-m",
                        "backend.engine.smartlabel.worker",
                    ],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    cwd=Path(__file__).resolve().parents[3],
                    **session_isolation(),
                )
            reply = Future()
            threading.Thread(target=_exchange, args=(_process, payload, reply), daemon=True).start()
            data = reply.result(timeout=max(0, until - time.monotonic()))
            if not isinstance(data, dict) or "error" in data:
                raise ValueError("Smart labeling worker failed")
        except (KeyError, OSError, ValueError) as exc:
            if isinstance(exc, TimeoutError):
                _ran_out += 1
            shutdown()
            raise unavailable() from exc
    finally:
        _lock.release()
    if data.get("empty") is True:
        raise ApiV2Error(422, "no_proposal", "표시할 영역이 없습니다.")
    return data


class Prompt(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    positive: list[tuple[float, float]] = Field(default_factory=list, max_length=32)
    negative: list[tuple[float, float]] = Field(default_factory=list, max_length=32)
    box: tuple[float, float, float, float] | None = None
    refineClass: str | None = None
    refine: bool = False
    tile: bool = False


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["accept", "reject"]
    label: str | None = None


class SmartProposal(Receipt):
    id: str
    revision: int
    digest: str
    maskPng: str
    polygons: list[list[tuple[float, float]]]
    tightBox: tuple[int, int, int, int]
    rotatedBox: list[tuple[float, float]]
    score: float
    # Kinds of the areas already on the photo that lie under the proposal: accepting it replaces them there.
    replaces: list[str] = []


class SmartDecisionResult(BaseModel):
    revision: int


class SmartEmbeddingJob(Receipt):
    id: str
    state: Literal["running", "done", "stopped", "failed"]
    completed: int
    total: int


def project_for(request):
    project = routes._project(request)
    if project["task"] not in ("segmentation", "detection"):
        raise ApiV2Error(422, "invalid_task", "위치 또는 영역 프로젝트를 선택하십시오.")
    return project


def payload(project, photo):
    path = store.photo_path(project, photo)
    if store.sha256_file(path) != photo["sha256"]:
        raise ApiV2Error(409, "photo_integrity", "사진을 다시 색인하십시오.")
    return dict(
        path=str(path), digest=photo["sha256"], size=[photo["width"], photo["height"]]
    )


def prompt_data(body, photo):
    width, height = photo["width"], photo["height"]
    coords = body.positive + body.negative
    labels = [1] * len(body.positive) + [0] * len(body.negative)
    if any(not (0 <= x < width and 0 <= y < height) for x, y in coords):
        raise ApiV2Error(422, "invalid_prompt", "사진 안에 점을 지정하십시오.")
    if body.box:
        x, y, r, b = body.box
        if not (0 <= x < r <= width and 0 <= y < b <= height):
            raise ApiV2Error(422, "invalid_prompt", "상자 좌표를 확인하십시오.")
        coords.extend([(x, y), (r, b)])
        labels.extend([2, 3])
    pending = photo.get("smartProposal", {})
    previous = (
        pending.get("maskPng") if pending.get("revision") == photo["revision"] else None
    )
    if body.refineClass:
        if not body.refine or body.refineClass not in photo.get("maskClasses", []):
            raise ApiV2Error(
                422, "invalid_prompt", "수정할 마스크 종류를 확인하십시오."
            )
        idx = photo["maskClasses"].index(body.refineClass) + 1
        with Image.open(io.BytesIO(base64.b64decode(photo["maskPng"]))) as current:
            selected = current.point(lambda value: 255 if value == idx else 0, "1")
            output = io.BytesIO()
            selected.save(output, "PNG")
            previous = base64.b64encode(output.getvalue()).decode("ascii")
    if (
        not coords
        or (not body.positive and not body.box and not body.refine)
        or (body.refine and not previous)
    ):
        raise ApiV2Error(
            422, "invalid_prompt", "시작점, 상자 또는 수정할 마스크를 지정하십시오."
        )
    crop = None
    if body.tile:
        xs, ys = zip(*coords)
        left = max(0, min(int((min(xs) + max(xs)) / 2) - 512, width - 1024))
        top = max(0, min(int((min(ys) + max(ys)) / 2) - 512, height - 1024))
        crop = [left, top, min(width, left + 1024), min(height, top + 1024)]
        if min(xs) < left or min(ys) < top or max(xs) > crop[2] or max(ys) > crop[3]:
            raise ApiV2Error(422, "invalid_prompt", "점들이 한 타일 밖에 있습니다.")
    return dict(
        coords=coords,
        labels=labels,
        crop=crop,
        previous=previous if body.refine else None,
    )


def one_photo(db, photo_id):
    row = db.execute("SELECT body FROM photos WHERE id=?", (photo_id,)).fetchone()
    if row is None:
        raise not_found("사진")
    return json.loads(row[0])


def shown(photo):
    """The proposal as a person sees it, with the kinds it lies over."""
    proposal = photo.get("smartProposal")
    if not proposal or not photo.get("maskPng") or not proposal["maskPng"]:
        return proposal
    with (
        Image.open(io.BytesIO(base64.b64decode(photo["maskPng"]))) as mask,
        Image.open(io.BytesIO(base64.b64decode(proposal["maskPng"]))) as area,
    ):
        under = mask.histogram(area.convert("L"))
    classes = photo.get("maskClasses", [])
    return dict(proposal, replaces=[name for i, name in enumerate(classes, 1) if under[i]])


def mask_version(photo):
    return hashlib.sha256(photo.get("maskPng", "").encode("ascii")).hexdigest()


@router.post("/photos/{photo_id}/smart-proposal", openapi_extra=policy("direct"))
def create_smart_proposal(
    project_id: str, photo_id: str, request: Request, body: Prompt
) -> SmartProposal:
    from . import one_press
    project = project_for(request)
    fields = one_press.stamp(request, "proposal", body.model_dump(mode="json"))
    with one_press.admission(fields.get("requestDigest")):
        return _propose(project, photo_id, body, fields)


def _propose(project, photo_id, body, fields):
    from . import one_press
    with store.project_lock(project), photo_pages.connection(project) as db:
        photo = one_photo(db, photo_id)
        saved = photo.get("smartProposal", {})
        if fields and saved.get("requestDigest") == fields["requestDigest"]:
            one_press.check(saved["inputDigest"], fields["inputDigest"])
            return dict(shown(photo), idempotentReplay=True)
        pending_id = photo.get("smartProposal", {}).get("id")
        rev = photo["revision"]
        inputs = payload(project, photo)
        prompts = prompt_data(body, photo)
    result = infer({**inputs, **prompts})
    with store.project_lock(project), photo_pages.connection(project) as db:
        photo = one_photo(db, photo_id)
        if (
            photo["revision"] != rev
            or photo["sha256"] != inputs["digest"]
            or photo.get("smartProposal", {}).get("id") != pending_id
        ):
            raise ApiV2Error(409, "revision_conflict", "사진을 다시 여십시오.")
        photo["smartProposal"] = dict(
            result,
            refineClass=body.refineClass
            or (
                photo.get("smartProposal", {}).get("refineClass")
                if body.refine
                else None
            ),
            id=uuid.uuid4().hex,
            revision=rev,
            digest=inputs["digest"],
            **fields,
        )
        db.execute("UPDATE photos SET body=? WHERE id=?", (json.dumps(photo), photo_id))
        return shown(photo)


@router.get("/photos/{photo_id}/smart-proposal", openapi_extra=policy("direct"))
def get_smart_proposal(
    project_id: str, photo_id: str, request: Request
) -> SmartProposal | None:
    project = project_for(request)
    with store.project_lock(project), photo_pages.connection(project) as db:
        return shown(one_photo(db, photo_id))


@router.post(
    "/photos/{photo_id}/smart-proposal/{proposal_id}", openapi_extra=policy("direct")
)
def review_smart_proposal(
    project_id: str, photo_id: str, proposal_id: str, request: Request, body: Decision
) -> SmartDecisionResult:
    project = project_for(request)
    with store.transaction(project) as state:
        photo = routes._photo(project, state, photo_id)
        proposal = photo.get("smartProposal")
        if not proposal or proposal["id"] != proposal_id:
            raise not_found("제안")
        if body.action == "accept":
            routes._refuse_while_busy(request, project, "라벨을 수정", photo_edit=True)
            from .label_requests import identity, refuse_open
            refuse_open(state, [photo_id], identity(request))
            payload(project, photo)
            if (
                proposal["revision"] != photo["revision"]
                or proposal["digest"] != photo["sha256"]
            ):
                raise ApiV2Error(409, "revision_conflict", "새 제안을 생성하십시오.")
            if body.label not in state["labels"]:
                if body.label:
                    from . import label_names
                    label_names.refuse_other(project, state, [body.label])
                raise ApiV2Error(422, "invalid_label", "결함 이름을 선택하십시오.")
            if project["task"] == "detection":
                x, y, w, h = proposal["tightBox"]
                box = detection.Box(id=proposal_id, cls=body.label, x=x, y=y, w=w, h=h)
                detection.validate_boxes(photo, [box], state["labels"])
                photo.setdefault("boxes", []).append(box.model_dump(exclude_none=True))
            else:
                classes = list(photo.get("maskClasses", []))
                if body.label not in classes:
                    classes.append(body.label)
                if len(classes) > 254:
                    raise ApiV2Error(422, "invalid_mask_class", "종류 수 제한입니다.")
                mask = Image.new("L", (photo["width"], photo["height"]))
                if photo.get("maskPng"):
                    mask = Image.open(
                        io.BytesIO(base64.b64decode(photo["maskPng"]))
                    ).copy()
                if proposal.get("refineClass"):
                    if body.label != proposal["refineClass"]:
                        raise ApiV2Error(
                            422, "invalid_label", "수정 중인 종류를 선택하십시오."
                        )
                    old = classes.index(body.label) + 1
                    mask = mask.point(lambda value: 0 if value == old else value)
                area = Image.open(
                    io.BytesIO(base64.b64decode(proposal["maskPng"]))
                ).convert("1")
                mask.paste(classes.index(body.label) + 1, mask=area)
                buf = io.BytesIO()
                mask.save(buf, "PNG")
                segmentation.replace_png(
                    photo,
                    base64.b64encode(buf.getvalue()).decode("ascii"),
                    classes,
                    state["labels"],
                )
            photo.update(revision=photo["revision"] + 1, reviewed=False)
            photo.pop("reviewedBy", None)
            photo["smartSeed"] = dict(
                maskVersion=mask_version(photo),
                label=body.label,
                box=proposal["tightBox"],
                revision=photo["revision"],
                digest=photo["sha256"],
            )
        del photo["smartProposal"]
        return {"revision": photo["revision"]}


_jobs_lock = threading.Lock()
_jobs = {}


def precompute(project, jid, photos, cancel):
    try:
        for photo in photos:
            if cancel.is_set():
                break
            infer(dict(payload(project, photo), embed=True))
            with _jobs_lock:
                _jobs[jid]["completed"] += 1
        status = "stopped" if cancel.is_set() else "done"
    except (ApiV2Error, OSError):
        status = "failed"
    with _jobs_lock:
        _jobs[jid]["state"] = status


def job_view(entry):
    return {k: entry[k] for k in ("id", "state", "completed", "total")}


@router.post("/smart-embedding-jobs", status_code=202, openapi_extra=policy("write"))
def start_embeddings(project_id: str, request: Request) -> SmartEmbeddingJob:
    from . import one_press
    project = project_for(request)
    key = one_press.number(request, "embeddings")
    photos = store.read_state(project)["photos"]
    rows = [
        {k: p[k] for k in ("width", "height", "sha256", "file") if k in p}
        for p in photos.values()
    ]
    with _jobs_lock:
        if key:
            for entry in _jobs.values():
                if entry["project"] == project_id and entry.get("requestDigest") == key:
                    return dict(job_view(entry), idempotentReplay=True)
        if any(j["state"] == "running" for j in _jobs.values()):
            raise ApiV2Error(409, "job_active", "임베딩 작업이 진행 중입니다.")
        if len(_jobs) >= 64:
            del _jobs[next(iter(_jobs))]
        from backend.member_allowances import thread_slot
        with thread_slot() as wrap:
            jid = uuid.uuid4().hex
            cancel = threading.Event()
            entry = dict(
                id=jid,
                project=project_id,
                requestDigest=key,
                state="running",
                completed=0,
                total=len(rows),
                cancel=cancel,
            )
            _jobs[jid] = entry
            try:
                threading.Thread(
                    target=wrap(precompute), args=(project, jid, rows, cancel), daemon=True
                ).start()
            except Exception as exc:
                _jobs.pop(jid, None)
                raise ApiV2Error(503, "embedding_start_failed", "임베딩 작업을 시작하지 못했으니 다시 시도하십시오.") from exc
            return job_view(entry)


def job_entry(project_id, jid):
    if jid not in _jobs or _jobs[jid]["project"] != project_id:
        raise not_found("임베딩 작업")
    return _jobs[jid]


@router.get("/smart-embedding-jobs/{jid}", openapi_extra=policy("read"))
def embedding_status(project_id: str, jid: str, request: Request) -> SmartEmbeddingJob:
    project_for(request)
    with _jobs_lock:
        return job_view(job_entry(project_id, jid))


@router.post("/smart-embedding-jobs/{jid}/cancel", openapi_extra=policy("write"))
def cancel_embeddings(project_id: str, jid: str, request: Request) -> SmartEmbeddingJob:
    project_for(request)
    with _jobs_lock:
        entry = job_entry(project_id, jid)
        if entry["state"] != "running":
            raise ApiV2Error(409, "job_finished", "이미 끝난 작업입니다.")
        entry["cancel"].set()
        return job_view(entry)
