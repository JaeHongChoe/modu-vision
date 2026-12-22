"""Project-scoped, cached maps of where a classification model looked. Display only.

A map is computed on request (never while inspecting), cached by model, photo content and explained class, and bounded
in time and memory. It never changes a verdict, a score, the review queue or automatic pass: nothing here writes to a
project, a run or a decision. A photo without a map gets a plain reason with HTTP 200 rather than an error.
"""

import base64
from collections import OrderedDict
from contextlib import closing
from functools import partial
import hashlib
import io
import json
import logging
import os
import sqlite3
from pathlib import Path
import threading
import time

from fastapi import APIRouter, Request, Response
from fastapi.responses import FileResponse
from PIL import Image, ImageOps

from backend.assistant.catalogue import policy
from backend.engine.class_activation import Unavailable, bounded, check_deadline, explain, method, overlay, tint
from backend.engine.getitune_runtime import classifier

from backend.assistant.route_policy import EXCLUSIONS
from . import access, explanation_access, image_cache, response_models as output, routes, store
from .access import ROUTES
from .errors import ApiV2Error, not_found
from .verdict import project_normal_classes

router = APIRouter(prefix="/projects/{project_id}/models/{model_id}")
inspection_router = APIRouter(prefix="/projects/{project_id}")
ROUTES.update(result_map="read", inspection_explanation="read", inspection_map="read")
EXCLUSIONS.update(
    result_map="작업자가 결과 화면에서 모델이 본 곳의 지도 그림을 겹쳐 봅니다.",
    inspection_explanation="검사자가 재검 화면에서 모델이 본 곳의 지도를 켭니다.",
    inspection_map="검사자가 재검 화면에서 모델이 본 곳의 지도 그림을 겹쳐 봅니다.",
)
LABEL = "모델이 참고한 위치 · 판정 참고용"
PNG = {200: {"content": {"image/png": {}}}}
VERSION = "v3"
REASONS = {  # the same sentences as the screen (web/src/messages.explanation.ts)
    "unsupported_model": "이 모델은 모델이 본 곳을 표시하지 않습니다.",
    "model_missing": "검사에 쓴 모델을 찾을 수 없어 표시할 수 없습니다.",
    "no_prediction": "판정하지 못한 사진은 표시할 수 없습니다.",
    "unreadable": "사진을 열 수 없어 표시할 수 없습니다.",
    "no_evidence": "이 사진에는 판정 쪽으로 뚜렷하게 기여한 곳이 없습니다.",
    "time_limit": "제한 시간 안에 계산하지 못했습니다. 다시 켜면 한 번 더 시도합니다.",
    "busy": "다른 사진을 계산하는 중입니다. 잠시 뒤 다시 켜십시오.",
    "failed": "이 사진은 표시할 수 없습니다.",
    "second_check": "두 사람 확인이 끝나면 볼 수 있습니다.",
    "model_changed": "검사한 뒤에 모델 파일이 바뀌어 표시할 수 없습니다.",
    "photo_changed": "검사한 뒤에 보관된 사진이 바뀌어 표시할 수 없습니다.",
    "unrecorded": "검사할 때의 모델 파일 기록이 없어 표시할 수 없습니다. 사진을 다시 검사하면 볼 수 있습니다.",
}
# A retry can succeed; every other reason is a property of the stored model and photo.
TRANSIENT = {"time_limit", "busy", "failed"}
WITHHELD = {"second_check", "model_changed", "photo_changed", "unrecorded"}
_known = OrderedDict()
_known_guard = threading.Lock()
_digests = OrderedDict()
_digests_guard = threading.Lock()


def seconds():
    """Response deadline for one map, including input loading and PNG encoding."""
    try:
        value = float(os.environ.get("MODU_EXPLANATION_SECONDS", "5"))
    except ValueError:
        value = 5.0
    return min(30.0, max(.1, value))


def _base(project, model_id):
    return f"/api/v2/projects/{project['id']}/models/{model_id}/explanations"


def _model(project, model_id):
    if project["task"] == "classification":
        return classifier(model_id, Path(project["models_dir"]))
    return None


def supported(model):
    return method(model) is not None


def _members(entry, evaluation=None):
    """Only photos with stored predictions. Automatic fits omit the held-out set from their recipe."""
    evaluation = evaluation or entry.get("evaluation") or {}
    split = evaluation.get("split")
    if split not in ("val", "test") or (
            split == "test" and entry.get("validationOnly") and not evaluation.get("heldOut")):
        return {}
    owned = set((entry.get("photos") or {}).values())
    return {row["photoId"]: (split, row.get("prediction"))
            for row in evaluation.get("predictionRows") or evaluation.get("mistakes") or []
            if row.get("photoId") in owned}


def result_photos(project, model, model_id, state, *, evaluation=None):
    if not supported(model):
        return None
    rows = []
    normal = project_normal_classes(model.metadata["classes"], state)
    for pid, (split, answer) in _members(state["jobs"][model_id], evaluation).items():
        if photo := state["photos"].get(pid):
            rows.append(dict(
                photoId=pid, name=photo.get("name", photo["file"]), split=split,
                originalUrl=f"/api/v2/projects/{project['id']}/photos/{pid}/original",
                explanationUrl=f"{_base(project, model_id)}/photos/{pid}", heatmapLabel=LABEL,
                answeredGood=answer in normal if normal else None,
            ))
    return rows


def _remember(key, reason):
    with _known_guard:
        _known[key] = reason
        while len(_known) > 1024:
            _known.popitem(last=False)


def _digest(path):
    """The digest of a model file, read again only when the file may have changed.

    A write cannot leave the change time as it was, even when size and modification time are put back. A file changed
    within the last seconds is always read, because its next change could carry the same time. Windows keeps no change
    time, so files are always read there."""
    def stamp():
        found = path.stat()
        return found.st_dev, found.st_ino, found.st_size, found.st_mtime_ns, found.st_ctime_ns

    before = stamp()
    settled = os.name != "nt" and 0 < before[4] < time.time_ns() - 5 * 10 ** 9
    if settled:
        with _digests_guard:
            if (kept := _digests.get(str(path))) and kept[0] == before:
                return kept[1]
    digest = store.sha256_file(path)
    if settled and stamp() == before:
        with _digests_guard:
            _digests[str(path)] = before, digest
            _digests.move_to_end(str(path))
            while len(_digests) > 64:
                _digests.popitem(last=False)
    return digest


MODEL_FILES = ("classifier.onnx", "classifier-cam.onnx", "enhancement.onnx", "model_meta.json")


def model_record(root):
    """One digest of the files a map is computed from. An inspection records it, and a map of that inspection is
    drawn only while it is still the same. None when the model has no readable graph.

    Program files and library versions are left out: an upgrade of the product changes neither the model nor what
    it answered."""
    files = {}
    try:
        for name in MODEL_FILES:
            path = Path(root) / name
            if path.is_symlink():
                return None
            if path.is_file():
                files[name] = _digest(path)
    except OSError:
        return None
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest() if MODEL_FILES[0] in files else None


def _weights(model):
    names = ["classifier.onnx", "model_meta.json"]
    if method(model) == "reciprocam":
        names.append("classifier-cam.onnx")
    if (model.metadata.get("enhancement") or {}).get("graphSha256"):
        names.append("enhancement.onnx")
    digests = {}
    for name in names:
        path = model.root / name
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 512 * 1024 ** 2:
            raise Unavailable("model_missing")
        digests[name] = _digest(path)
    return digests


def _read(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 128 * 1024 ** 2:
        raise Unavailable("unreadable")
    return path.read_bytes()


def _png(key, model, data, target, *, project=None, region=None, evaluation=False):
    """Allow direct callers to use the same admission, including decode and encoding."""
    try:
        return bounded(lambda: _render(key, model, data, target, project, region, evaluation), seconds())
    except Unavailable as exc:
        return None, str(exc), None


def _render(key, model, data, target, project, region, evaluation):
    from . import region_geometry
    weights = _weights(model)
    model.map_digests = weights
    digest = hashlib.sha256(data).hexdigest()
    identity = [VERSION, key, weights, model.metadata, target, digest, region, evaluation]
    key = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    root = store.v2_dir(project) if project else model.root
    model_id = model.root.name
    path = image_cache.map_path(root, model_id, key)
    with _known_guard:
        known = _known.get(key)
    if known:
        return None, known, None

    def validate():
        check_deadline()
        if project:
            _ready(project, model_id)
        if _weights(model) != weights:
            raise Unavailable("model_missing")
        check_deadline()

    if path.is_file():
        data = _read(path)
        validate()
        return data, None, None
    check_deadline()
    try:
        with Image.open(io.BytesIO(data)) as source:
            if source.width * source.height > 50_000_000:
                raise Unavailable("unreadable")
            # An older unmasked evaluation read stored pixels without applying EXIF. Only rotate its
            # finished grid for the browser. Training masks and enhancement already work upright.
            raw = evaluation and not (region and region_geometry.has_mask(region)) and not model.enhancement
            orientation = source.getexif().get(274, 1) if raw else 1
            if raw:
                image = source.convert("RGB")
                image.info.clear()
            else:
                image = ImageOps.exif_transpose(source)
                if region and region_geometry.has_mask(region):
                    image = region_geometry.mask_image(image.convert("RGB"), region)
            size = image.size
            outcome = explain(model, image, target, seconds=seconds())
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise Unavailable("unreadable") from None
    if outcome.grid is None:
        validate()
        if outcome.reason not in TRANSIENT:
            _remember(key, outcome.reason)
        return None, outcome.reason, outcome
    grid = outcome.grid
    if orientation in range(2, 9):
        layer = Image.fromarray(grid)
        layer.getexif()[274] = orientation
        grid = ImageOps.exif_transpose(layer)
        if orientation >= 5:
            size = size[::-1]
    check_deadline()
    png = overlay(grid, size)
    validate()
    image_cache.write_map(path, png)
    try:
        validate()
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return png, None, outcome


def _ready(project, model_id, kind="inspection"):
    entry = routes.require_model_kind(project, model_id, kind=kind)
    if entry.get("deletedAt") or entry.get("last_state") != "done":
        raise Unavailable("model_missing")
    return entry


def _load(project, model_id):
    try:
        model = _model(project, model_id)
    except (OSError, ValueError):
        raise Unavailable("model_missing") from None
    if model is None:
        raise Unavailable("model_missing")
    if not supported(model):
        raise Unavailable("unsupported_model")
    return model


def _result_source(project, model_id, photo_id):
    from . import inspection_region, model_manifests
    entry = _ready(project, model_id)
    model = _load(project, model_id)
    member = _members(entry).get(photo_id)
    if not member or not member[1]:
        raise Unavailable("no_prediction")
    state = model_manifests.model_state(project, model_id)
    photo = state["photos"].get(photo_id)
    if not photo:
        raise Unavailable("unreadable")
    path = model_manifests.object_path(project, photo["sha256"])
    if not path.resolve().is_relative_to(Path(project["project_dir"]).resolve()):
        raise Unavailable("unreadable")
    data = _read(path)
    if hashlib.sha256(data).hexdigest() != photo["sha256"]:
        raise Unavailable("unreadable")
    return model, data, member[1], state.get(inspection_region.APPLIED)


def _inspection_source(project, jid, pid, archives, reader):
    from . import inspection, inspection_region
    from .original_input import stored_issue
    # Before the run's snapshot: a decision or an opinion saved in between leaves the photo waiting, never open.
    state = store.metadata(project)[0]
    root = inspection.receipt(project, jid, archives=archives, read_only=True)
    inspection.registered_job(project, jid)
    with closing(sqlite3.connect((root / "run.sqlite").as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        if not inspection.inspection_counts.ready(db):
            raise Unavailable("no_prediction")
        row = db.execute("SELECT * FROM photos WHERE id=?", (pid,)).fetchone()
        if not row or not row["result"]:
            raise Unavailable("no_prediction")
        if explanation_access.awaiting_second(db, state, jid, reader, [pid]):
            raise Unavailable("second_check")
        details = inspection.carry.read(db, pid) or {}
        item = inspection.checked_result(inspection.values(row), details)
        spec = inspection.photo_recipe(db, json.loads(db.execute("SELECT spec FROM run").fetchone()[0]), pid)
    if project["task"] != "classification" or {"candidates", "scoreMap", "denseScoreMap"} & item.keys():
        raise Unavailable("unsupported_model")
    if (inspection.failed(item) or not item.get("prediction")
            or (item.get("fieldAssignment") or {}).get("stream") == "audit"):
        raise Unavailable("no_prediction")
    model_id = spec.get("modelId")
    if not model_id:
        raise Unavailable("model_missing")
    try:
        _ready(project, model_id)
    except ApiV2Error:
        raise Unavailable("model_missing") from None
    path = root / str(pid)
    if stored_issue(path):
        raise Unavailable("unreadable")
    region = inspection.scored_region(spec, item)
    if not region and (item.get("inspectionRegion") or (spec.get("policyState") or {}).get(inspection_region.KEY)):
        raise Unavailable("unreadable")
    folder = Path(project["models_dir"]) / model_id
    if details.get("mapModel") and (current := model_record(folder)) and current != details["mapModel"]:
        raise Unavailable("model_changed")  # before anything of the other file is read
    model, data = _load(project, model_id), _read(path)

    def check():
        explanation_access.require_recorded(details, model_record(folder), data)
        # The row itself is asked in its own run: that holds even where the ledger's index is behind.
        explanation_access.require_free(project, reader, data, row=(jid, pid))

    return model, data, item["prediction"], region, check


def _inspected(jid, pid, request):
    from .inspection import actor
    return lambda project: _inspection_source(project, jid, pid, request.state.inspection_archives, actor(request))


def _evaluated(model_id, photo_id, request):
    from .inspection import actor

    def source(project):
        model, data, target, region = _result_source(project, model_id, photo_id)
        return model, data, target, region, partial(explanation_access.require_free, project, actor(request), data)
    return source


def _answer(request, source, url, *, evaluation=False, picture=False):
    def compute():
        project = routes._project(request, read_only=True)
        model, data, target, region, check = source(project)
        check()
        # An evaluation from before photos were read upright everywhere explains the pixels it read.
        stored = evaluation and not (store.job_entry(project, model.root.name).get("evaluation") or {}).get("readUpright")
        png, reason, outcome = _png([project["id"], model.root.name, method(model)], model, data, target,
                                    project=project, region=region, evaluation=stored)
        return png, reason, outcome, method(model), target, check

    png = outcome = name = target = None
    try:
        png, reason, outcome, name, target, check = bounded(compute, seconds())
        if png is not None:
            # Drawing takes time. A first decision, a change of the viewer's role or a replaced file in the
            # meantime counts: what the answer rests on is asked once more right before it is sent.
            access.enforce(request)
            check()
    except ApiV2Error as exc:
        if exc.status in (401, 403, 404):
            raise
        png, reason = None, "failed"
    except Unavailable as exc:
        png, reason = None, str(exc)
    except Exception:
        logging.getLogger(__name__).exception("Classification map unavailable")
        png, reason = None, "failed"
    if picture:
        if png is None:
            raise ApiV2Error(422, "explanation_unavailable", REASONS[reason])
        return Response(png, media_type="image/png", headers={"Cache-Control": "private, no-store"})
    if reason in WITHHELD:
        name = target = outcome = None  # the refusal says nothing about the photo or the model's answer
    return dict(available=png is not None, mapUrl=url if png is not None else None, method=name, target=target,
                label=LABEL, reasonCode=reason, reason=REASONS.get(reason) if reason else None,
                milliseconds=outcome.milliseconds if outcome else None)


@router.get("/explanations/photos/{photo_id}", response_model=output.ExplanationResponse,
            openapi_extra=policy("read"))
def result_heatmap(project_id: str, model_id: str, photo_id: str, request: Request):
    """Where the model looked for its call on one validation or test photo."""
    return _answer(request, _evaluated(model_id, photo_id, request),
                   f"/api/v2/projects/{project_id}/models/{model_id}/explanations/photos/{photo_id}/map.png",
                   evaluation=True)


@router.get("/explanations/photos/{photo_id}/map.png", response_class=Response, responses=PNG,
            openapi_extra=policy("read"))
def result_map(project_id: str, model_id: str, photo_id: str, request: Request):
    return _answer(request, _evaluated(model_id, photo_id, request), None, evaluation=True, picture=True)


@inspection_router.get("/inspections/{jid}/photos/{pid}/explanation", response_model=output.ExplanationResponse,
                       openapi_extra=policy("read"))
def inspection_explanation(project_id: str, jid: str, pid: int, request: Request):
    """Where the model looked for the call it made on this inspected photo."""
    return _answer(request, _inspected(jid, pid, request),
                   f"/api/v2/projects/{project_id}/inspections/{jid}/photos/{pid}/explanation.png")


@inspection_router.get("/inspections/{jid}/photos/{pid}/explanation.png", response_class=Response, responses=PNG,
                       openapi_extra=policy("read"))
def inspection_map(project_id: str, jid: str, pid: int, request: Request):
    return _answer(request, _inspected(jid, pid, request), None, picture=True)


def _display_scope(project, model_id):
    return project["task"] + "-display-" + model_id


def single(project, model_id, data, target, *, inline=False):
    """Render the submitted photo without adding it to the project's training data."""
    if project["task"] != "classification" or not target:
        return _preview(project, model_id, data, None, inline)
    try:
        return bounded(lambda: _preview(project, model_id, data, target, inline), seconds())
    except Unavailable as exc:
        return dict(explanationReason=REASONS[str(exc)])
    except Exception:
        logging.getLogger(__name__).exception("Classification preview unavailable")
        return dict(explanationReason=REASONS["failed"])


PREVIEW = "modu-preview"  # what a stored preview shows, kept inside its PNG


def _preview(project, model_id, data, target, inline):
    model = _model(project, model_id) if target else None
    if model:
        from . import inspection_region
        region = inspection_region.for_prediction(project)
    with Image.open(io.BytesIO(data)) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
        pixels = image
        if model and region and inspection_region.geometry.has_mask(region):
            pixels = inspection_region.geometry.mask_image(image, region)
        outcome = explain(model, pixels, target, seconds=seconds()) if supported(model) else None
        grid = outcome.grid if outcome else None
        width, height = image.size
        image.info.clear()
        image.thumbnail((2048, 2048))
    scope = _display_scope(project, model_id)
    base = _base(project, model_id) + "/uploads/"

    def url(preview, kind):
        if inline:
            result = io.BytesIO()
            preview.save(result, "PNG")
            return "data:image/png;base64," + base64.b64encode(result.getvalue()).decode("ascii")
        # A map of this picture must stay hidden while a record with the same picture waits for its second person,
        # also at this address: the file says which picture it was drawn from.
        record = json.dumps(dict(kind=kind, picture=explanation_access.picture(data),
                                 file=hashlib.sha256(data).hexdigest())) if target else None
        return base + image_cache.save_mask(store.v2_dir(project), scope, preview, record=record and {PREVIEW: record})

    output = dict(originalUrl=url(image, "photo"), width=width, height=height)
    if grid is not None:
        output.update(heatmapUrl=url(tint(image, grid), "map"), heatmapLabel=LABEL)
    elif outcome and outcome.reason:
        output["explanationReason"] = REASONS[outcome.reason]
    return output


@router.get("/explanations/uploads/{key}", response_class=Response,
            responses={200: {"content": {"image/png": {}}}}, openapi_extra=policy("read"))
def uploaded_preview(project_id: str, model_id: str, key: str, request: Request):
    project = routes._project(request, read_only=True)
    kind = "ocr" if project["task"] == "text_reading" else "inspection"
    entry = routes.require_model_kind(project, model_id, kind=kind)
    if entry.get("deletedAt"):
        raise ApiV2Error(410, "model_deleted", "저장 파일이 삭제된 모델입니다.")
    if entry.get("last_state") != "done":
        raise ApiV2Error(409, "model_not_ready", "학습이 끝난 모델만 쓸 수 있습니다.")
    if project["task"] not in ("classification", "detection", "segmentation", "anomaly", "text_reading"):
        raise ApiV2Error(422, "explanation_unavailable", "이 사진의 판정 근거를 표시할 수 없습니다.")
    try:
        cached = image_cache.mask_path(store.v2_dir(project), _display_scope(project, model_id), key)
    except ValueError:
        raise not_found("판정 사진") from None
    if cached.is_symlink() or not cached.is_file():
        raise not_found("판정 사진")
    if project["task"] != "classification":
        return FileResponse(cached, media_type="image/png", headers={"Cache-Control": "private"})
    _require_free_preview(project, request, cached)
    return FileResponse(cached, media_type="image/png", headers={"Cache-Control": "private, no-store"})


def _require_free_preview(project, request, path):
    from .inspection import actor
    with Image.open(path) as image:
        image.load()
        record = json.loads(image.info.get(PREVIEW) or "null")
    if record and record["kind"] == "photo":
        return
    if record:
        waiting = explanation_access.waiting_rows(project, store.metadata(project)[0], actor(request),
                                                  record["picture"], file=record["file"])
    else:  # saved by an earlier version, which did not write down whether it is a map and of which photo
        waiting = explanation_access.two_person_check_in_use(project)
    if waiting:
        raise ApiV2Error(422, "explanation_unavailable", REASONS["second_check"])
