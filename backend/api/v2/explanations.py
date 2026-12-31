"""Project-scoped, cached maps of where a classification model looked. Display only.

A map is computed on request (never while inspecting), cached by model, photo content and explained class, and bounded
in time and memory. It never changes a verdict, a score, the review queue or automatic pass: nothing here writes to a
project, a run or a decision. A photo without a map gets a plain reason with HTTP 200 rather than an error.
"""

import base64
from collections import OrderedDict
from contextlib import closing
import hashlib
import io
import json
import logging
import os
import sqlite3
from pathlib import Path
import threading
from typing import Annotated, NamedTuple

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import FileResponse
from PIL import Image, ImageOps

from backend.assistant.catalogue import policy
from backend.engine import linear_head_map, model_files
from backend.engine.class_activation import CAM, GRAPH, Unavailable, bounded, check_deadline, explain, method, overlay, tint
from backend.engine.getitune_runtime import Classifier, classifier
from backend.engine.model_files import file_digest as _digest  # noqa: F401 (the tests of the second review ask it)

from backend.assistant.route_policy import EXCLUSIONS
from . import image_cache, access, explanation_access, model_binding, response_models as output, routes, store, stored_results, stored_values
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
Content = Annotated[str | None, Query(pattern="^[0-9a-f]{64}$")]
PNG = {200: {"content": {"image/png": {}}}}
VERSION = "v6"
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
    # For somebody who may be the second person and is not told that a first one has answered: the same before and after that.
    "undecided": "이 사진의 판정이 끝나면 볼 수 있습니다.",
    "blind_sample": "같은 사진이 표본 확인을 기다립니다. 그 사진의 판정을 확정하면 볼 수 있습니다.",
    model_binding.REASON: "검사한 뒤에 모델 파일이 바뀌어 표시할 수 없습니다.",
    "photo_changed": "검사한 뒤에 보관된 사진이 바뀌어 표시할 수 없습니다.",
    "unrecorded": "검사할 때의 모델 파일 기록이 없어 표시할 수 없습니다. 사진을 다시 검사하면 볼 수 있습니다.",
    "answer_changed": "다시 평가한 판정이 저장된 판정과 달라 표시할 수 없습니다.",
}
# What an evaluation says instead: its photos are evaluated again, not inspected again.
EVALUATED = {
    "not_evaluated": "이 사진은 이번 평가 대상에 포함되지 않았습니다.",
    "model_missing": "평가한 모델을 찾을 수 없어 표시할 수 없습니다.",
    model_binding.REASON: "평가한 뒤에 모델 파일이 바뀌어 표시할 수 없습니다. 다시 평가하면 볼 수 있습니다.",
    "photo_changed": "평가한 뒤에 사진이 바뀌어 표시할 수 없습니다.",
    "unrecorded": "평가할 때의 모델 파일 기록이 없어 표시할 수 없습니다. 다시 평가하면 볼 수 있습니다.",
}
# A retry can succeed; every other reason is a property of the stored model and photo.
TRANSIENT = {"time_limit", "busy", "failed"}
WITHHELD = {"second_check", "undecided", "blind_sample", model_binding.REASON, "photo_changed", "unrecorded", "answer_changed"}
_known = OrderedDict()
_known_guard = threading.Lock()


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


def _same_model(project, model_id, noted):
    """The model files are still the ones the answer was recorded with (``model_binding``)."""
    if not noted:
        raise Unavailable("unrecorded")
    if not model_binding.matches(project, model_id, noted):
        raise Unavailable(model_binding.REASON)


def _read(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 128 * 1024 ** 2:
        raise Unavailable("unreadable")
    return path.read_bytes()


def _judged(root, pid):
    """The judged photo of an inspection, from the one function that hands out its bytes (``image_cache.judged_bytes``)."""
    from .image_cache import judged_bytes
    path = root / str(pid)
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 128 * 1024 ** 2:
        raise Unavailable("unreadable")
    try:
        return judged_bytes(root, pid)
    except FileNotFoundError:
        raise Unavailable("unreadable") from None
    except ApiV2Error as exc:
        if exc.code != "photo_changed":
            raise
        raise Unavailable("photo_changed") from None


def _png(key, model, data, target, *, project=None, region=None):
    """Allow direct callers to use the same admission, including decode and encoding."""
    try:
        return bounded(lambda: _render(key, model, data, target, project, region), seconds())
    except Unavailable as exc:
        return None, str(exc), None


def _render(key, model, data, target, project, region):
    from . import region_geometry
    noted = getattr(model, "map_identity", None) or model_files.fingerprint(model.root)
    if noted is None:
        raise Unavailable("model_missing")
    # The model by the identity its answer was recorded with, the photo by its content.
    identity = [VERSION, key, noted, target, hashlib.sha256(data).hexdigest(), region]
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
        if not model_files.same(noted, model_files.fingerprint(model.root)):
            raise Unavailable(model_binding.REASON)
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
    check_deadline()
    png = overlay(outcome.grid, size)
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


def _load(project, model_id, noted):
    """The model with the identity ``noted``, and the bytes its map is drawn from.

    The graph is read at most once: the identity is made from the digest of that read, and a graph that is already
    prepared is not read at all. Bytes of other files, also of ones put back meanwhile, never reach the map."""
    try:
        model = _model(project, model_id)
        if model is None:
            # The files that judged the photo are there and are of a family without a map: nothing is missing.
            raise Unavailable("unsupported_model" if model_binding.matches(project, model_id, noted) else "model_missing")
        name = CAM if method(model) == "reciprocam" else GRAPH
        path = model.root / name
        if path.is_symlink() or path.stat().st_size > linear_head_map.MAX_GRAPH:
            raise Unavailable("model_missing")
        digest = model_files.kept_digest(path)
        held = (None, digest) if digest and name == GRAPH and linear_head_map.prepared(digest) else model_files.contents(path)
        _same_model(project, model_id, noted)
        digests = model_files.digests(model.root) or {}
        settings = (model.root / "model_meta.json").read_bytes()
        if (model_files.digest_of(digests) != noted or digests.get(name) != held[1]
                or digests.get("model_meta.json") != hashlib.sha256(settings).hexdigest()):
            raise Unavailable(model_binding.REASON)
        model.metadata = json.loads(settings)
    except (OSError, ValueError):
        raise Unavailable("model_missing") from None
    if not supported(model):
        raise Unavailable("unsupported_model")
    model.map_identity, model.map_graph = noted, (name, *held)
    return model


def _evaluated_with(project, model_id, entry, photo_id):
    """(the stored answer for this photo, the identity of the model that gave it), for the files as they are now.

    The stored evaluation says which files it measured. When it does not, or the files are others by now, a later
    complete evaluation of the present files vouches for the same answer to the same input."""
    from . import evaluation_orientation, inspection_region, model_manifests

    entry = stored_results.row(project, model_id, entry)
    member = _members(entry).get(photo_id)
    if member is None:
        # The reader drops a row without a prediction. Only the frozen split proves the photo was out of scope.
        split = (entry.get("evaluation") or {}).get("split")
        if split in ("val", "test") and (digest := entry.get("manifestDigest")):
            photo = model_manifests.read(project, digest)["state"]["photos"].get(photo_id)
            if not photo or photo.get("split") != split:
                raise Unavailable("not_evaluated")
    if not member or not member[1]:
        raise Unavailable("no_prediction")
    answer, noted = member[1], (entry.get("evaluation") or {}).get(model_binding.EVALUATED)
    if model_binding.matches(project, model_id, noted):
        return answer, noted
    region = None
    for later in reversed(entry.get("evaluations") or []):
        current = later.get(model_binding.EVALUATED)
        if (later.get("partial") or not later.get(evaluation_orientation.READ)
                or not model_binding.matches(project, model_id, current)):
            continue
        if region is None:
            region = inspection_region.digest_of(model_manifests.model_state(project, model_id).get(inspection_region.APPLIED))
        state = model_manifests.read(project, later["manifestDigest"])["state"]
        if inspection_region.digest_of(state.get(inspection_region.APPLIED)) != region:
            continue
        said = next((row.get("prediction") for row in (later.get("metrics") or {}).get("photos") or []
                     if row.get("photoId") == photo_id), None)
        if said == answer:
            return answer, current
        if said:
            raise Unavailable("answer_changed")
    raise Unavailable(model_binding.REASON if noted else "unrecorded")


def _result_source(project, model_id, photo_id, request):
    from . import inspection_region, model_manifests, photo_pages
    entry = _ready(project, model_id)
    if not supported(_model(project, model_id)):
        raise Unavailable("unsupported_model")
    target, noted = _evaluated_with(project, model_id, entry, photo_id)
    model = _load(project, model_id, noted)
    state = model_manifests.model_state(project, model_id)
    photo = state["photos"].get(photo_id)
    if not photo:
        raise Unavailable("unreadable")
    path = model_manifests.object_path(project, photo["sha256"])
    if not path.resolve().is_relative_to(Path(project["project_dir"]).resolve()):
        raise Unavailable("unreadable")

    def current():
        # The screen shows the project's photo of this number. It must be the one that was evaluated.
        with photo_pages.connection(project) as db:
            row = db.execute("SELECT json_extract(body,'$.sha256') FROM photos WHERE id=?", (photo_id,)).fetchone()
        if row and row[0] and row[0] != photo["sha256"]:
            raise Unavailable("photo_changed")
        data = _read(path)
        if hashlib.sha256(data).hexdigest() != photo["sha256"]:
            raise Unavailable("unreadable")
        return data

    def check():
        _same_model(project, model_id, noted)
        explanation_access.require_free(project, request, current())

    return model, current(), target, state.get(inspection_region.APPLIED), check


class _SavedMap(NamedTuple):
    grid: list


def _saved_overlay(grid, data):
    # Published inspections kept the grid for the recorded prediction, in bytes.
    if (not isinstance(grid, list) or not grid or not isinstance(grid[0], list) or not grid[0]
            or any(not isinstance(row, list) or len(row) != len(grid[0])
                   or any(type(x) is not int or not 0 <= x <= 255 for x in row) for row in grid)
            or min(map(min, grid)) != 0 or max(map(max, grid)) != 255):
        raise Unavailable("unreadable")
    with Image.open(io.BytesIO(data)) as source:
        return overlay(grid, ImageOps.exif_transpose(source).size)


def _inspection_source(project, jid, pid, archives, request):
    from . import field_evidence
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
        if explanation_access.unsettled(db, state, jid, request, [pid]):
            raise Unavailable("undecided")
        if explanation_access.awaiting_second(db, state, jid, inspection.actor(request), [pid]):
            raise Unavailable("second_check")
        details = inspection.carry.read(db, pid) or {}
        item = inspection.checked_result(inspection.values(row), details)
        spec = inspection.photo_recipe(db, stored_values.run_spec(db), pid)
    if project["task"] != "classification" or {"candidates", "scoreMap", "denseScoreMap"} & item.keys():
        raise Unavailable("unsupported_model")
    if (inspection.failed(item) or not item.get("prediction")
            or field_evidence.audited(item)):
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
    data = _judged(root, pid)   # the drawing, every check of it and the answer rest on these bytes and no others
    if "classificationCAM" in item and "mapModel" not in details:
        # The old release stored the drawing itself. No inference with today's files.
        def check_saved():
            if not details.get("pixels"):
                raise Unavailable("unrecorded")
            if _judged(root, pid) != data or explanation_access.picture(data) != details["pixels"]:
                raise Unavailable("photo_changed")
            explanation_access.require_free(project, request, data, row=(jid, pid))

        return _SavedMap(item["classificationCAM"]), data, item["prediction"], region, check_saved
    model = _load(project, model_id, details.get("mapModel"))

    def check():
        # A photo replaced meanwhile gets no map, also when nothing recorded which bytes were judged.
        if _judged(root, pid) != data:
            raise Unavailable("photo_changed")
        explanation_access.require_recorded(project, model_id, details, data)
        # The row itself is asked in its own run: that holds even where the ledger's index is behind.
        explanation_access.require_free(project, request, data, row=(jid, pid))

    return model, data, item["prediction"], region, check


def _inspected(jid, pid, request):
    return lambda project: _inspection_source(project, jid, pid, request.state.inspection_archives, request)


def _evaluated(model_id, photo_id, request):
    return lambda project: _result_source(project, model_id, photo_id, request)


def _answer(request, source, url, *, evaluation=False, picture=False, wanted=None):
    def compute():
        project = routes._project(request, read_only=True)
        model, data, target, region, check = source(project)
        check()
        if isinstance(model, _SavedMap):
            return _saved_overlay(model.grid, data), None, None, "reciprocam", target, check, hashlib.sha256(data).hexdigest()
        png, reason, outcome = _png([project["id"], model.root.name, method(model)], model, data, target,
                                    project=project, region=region)
        return png, reason, outcome, method(model), target, check, hashlib.sha256(data).hexdigest()

    sentences = REASONS | EVALUATED if evaluation else REASONS
    png = outcome = name = target = content = None
    try:
        png, reason, outcome, name, target, check, content = bounded(compute, seconds())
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
        if reason == "second_check":
            reason = explanation_access.reason_for(store.metadata(routes._project(request, read_only=True))[0], request, reason)
    except Exception:
        logging.getLogger(__name__).exception("Classification map unavailable")
        png, reason = None, "failed"
    if picture:
        if png is None:
            raise ApiV2Error(422, "explanation_unavailable", sentences[reason])
        if wanted and wanted != content:
            raise ApiV2Error(409, "photo_changed", image_cache.CHANGED)
        return Response(png, media_type="image/png", headers={"Cache-Control": "private, no-store", "X-Photo-Content": content})
    if reason in WITHHELD:
        name = target = outcome = None  # the refusal says nothing about the photo or the model's answer
    return dict(available=png is not None, mapUrl=url if png is not None else None, method=name, target=target,
                label=LABEL, reasonCode=reason, reason=sentences.get(reason) if reason else None,
                photoContent=content if png is not None else None,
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
def result_map(project_id: str, model_id: str, photo_id: str, request: Request, content: Content = None):
    """The map alone. ``content`` names the photo it is laid over: a map of another content is refused."""
    return _answer(request, _evaluated(model_id, photo_id, request), None, evaluation=True, picture=True, wanted=content)


@inspection_router.get("/inspections/{jid}/photos/{pid}/explanation", response_model=output.ExplanationResponse,
                       openapi_extra=policy("read"))
def inspection_explanation(project_id: str, jid: str, pid: int, request: Request):
    """Where the model looked for the call it made on this inspected photo."""
    return _answer(request, _inspected(jid, pid, request),
                   f"/api/v2/projects/{project_id}/inspections/{jid}/photos/{pid}/explanation.png")


@inspection_router.get("/inspections/{jid}/photos/{pid}/explanation.png", response_class=Response, responses=PNG,
                       openapi_extra=policy("read"))
def inspection_map(project_id: str, jid: str, pid: int, request: Request, content: Content = None):
    return _answer(request, _inspected(jid, pid, request), None, picture=True, wanted=content)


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
    # The same loaded model and region as the answer above it (``model_files.using``, ``inspection_region.using``).
    files = model_files.bundle(Path(project["models_dir"]) / model_id) if target else None
    model = None if not target else _model(project, model_id) if files is None else Classifier.held(files) if GRAPH in files else None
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
    with Image.open(path) as image:
        image.load()
        record = json.loads(image.info.get(PREVIEW) or "null")
    if record and record["kind"] == "photo":
        return
    if record:
        waiting = explanation_access.held_by(project, store.metadata(project)[0], request,
                                             record["picture"], file=record["file"])
    else:  # saved by an earlier version, which did not write down whether it is a map and of which photo
        waiting = explanation_access.anything_waits(project)
    if waiting:
        waiting = explanation_access.reason_for(store.metadata(project)[0], request, waiting)
        raise ApiV2Error(422, "explanation_unavailable", REASONS[waiting])
