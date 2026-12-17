"""Project-scoped, cached classification display hints."""

import base64
import io
import json
import logging
from pathlib import Path

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import FileResponse
from PIL import Image, ImageOps

from backend.assistant.catalogue import policy
from backend.engine.class_activation import camera_map, tint
from backend.engine.getitune_runtime import classifier

from . import image_cache, routes, store
from .errors import ApiV2Error, not_found

router = APIRouter(prefix="/projects/{project_id}/models/{model_id}")
LABEL = "모델이 참고한 위치 · 판정 참고용"
IMAGE = {200: {"content": {"image/jpeg": {}}}}


def _base(project, model_id):
    return f"/api/v2/projects/{project['id']}/models/{model_id}/explanations"


def _model(project, model_id):
    if project["task"] == "classification":
        return classifier(model_id, Path(project["models_dir"]))
    return None


def supported(model):
    if model is None:
        return False
    path = model.root / "classifier-cam.onnx"
    return not path.is_symlink() and path.is_file()


def _members(project, model, entry):
    root = Path(entry.get("frozenSource") or store.photos_dir(project)).resolve()
    mapping = entry.get("photos", {})
    manifest = model.root / "getitune-input.json"
    if manifest.is_symlink() or not manifest.is_file():
        return {}
    members = {}
    for filename, _, split in json.loads(manifest.read_text(encoding="utf-8"))["rows"]:
        path = Path(filename)
        if split in ("val", "test") and path.is_relative_to(root):
            if pid := mapping.get(path.relative_to(root).as_posix()):
                members[pid] = split
    return members


def result_photos(project, model, model_id, state):
    if not supported(model):
        return None
    rows = []
    for pid, split in _members(project, model, state["jobs"][model_id]).items():
        if photo := state["photos"].get(pid):
            rows.append(dict(
                photoId=pid, name=photo.get("name", photo["file"]), split=split,
                originalUrl=f"/api/v2/projects/{project['id']}/photos/{pid}/original",
                heatmapUrl=f"{_base(project, model_id)}/photos/{pid}", heatmapLabel=LABEL,
            ))
    return rows


def _grid(model, source, target=None):
    try:
        return camera_map(model, source, target)[1]
    except Exception:
        logging.getLogger(__name__).exception("Classifier explanation unavailable")
        return None


def inspection_grid(project, model_id, data, predicted, runtime):
    if project["task"] != "classification" or not predicted:
        return None
    model = runtime or _model(project, model_id)
    if not supported(model):
        return None
    with Image.open(io.BytesIO(data)) as source:
        grid = _grid(model, source, predicted)
    return grid.tolist() if grid is not None else None


def _jpeg(image):
    stream = io.BytesIO()
    image.save(stream, "JPEG", quality=92)
    return stream.getvalue()


def _unavailable():
    return ApiV2Error(422, "explanation_unavailable", "이 사진의 판정 근거를 표시할 수 없습니다.")


@router.get("/explanations/photos/{photo_id}", response_class=Response, responses=IMAGE,
            openapi_extra=policy("read"))
def result_heatmap(project_id: str, model_id: str, photo_id: str, request: Request,
                   size: int = Query(2048, ge=32, le=2560)):
    project = routes._project(request)
    entry = routes._model(request, project, model_id, kind="inspection")
    model = _model(project, model_id)
    if not supported(model):
        raise _unavailable()
    if photo_id not in _members(project, model, entry):
        raise not_found("검증·시험 사진")
    from . import model_manifests
    photo = routes._photo(project, model_manifests.model_state(project, model_id), photo_id)
    path = (model_manifests.object_path(project, photo["sha256"]) if entry.get("manifestDigest")
            else store.photo_path(project, photo))

    def render():
        try:
            if (path.is_symlink() or not path.resolve().is_relative_to(Path(project["project_dir"]).resolve())
                    or store.sha256_file(path) != photo["sha256"]):
                raise not_found("원본 사진")
            with Image.open(path) as source:
                grid = _grid(model, source)
                if grid is None:
                    raise _unavailable()
                image = ImageOps.exif_transpose(source).convert("RGB")
                image.thumbnail((size, size))
                return _jpeg(tint(image, grid))
        except OSError:
            raise not_found("원본 사진") from None

    key = f"reciprocam:v1:{project_id}:{model_id}:{photo['sha256']}:{size}"
    return Response(image_cache.cached(key, render), media_type="image/jpeg",
                    headers={"Cache-Control": "private"})


def _display_scope(project, model_id):
    return project["task"] + "-display-" + model_id


def single(project, model_id, data, target, *, inline=False):
    """Render the submitted photo without adding it to the project's training data."""
    model = _model(project, model_id) if target else None
    with Image.open(io.BytesIO(data)) as source:
        grid = _grid(model, source, target) if supported(model) else None
        image = ImageOps.exif_transpose(source).convert("RGB")
        width, height = image.size
        image.info.clear()
        image.thumbnail((2048, 2048))
    scope = _display_scope(project, model_id)
    base = _base(project, model_id) + "/uploads/"

    def url(preview):
        if inline:
            result = io.BytesIO()
            preview.save(result, "PNG")
            return "data:image/png;base64," + base64.b64encode(result.getvalue()).decode("ascii")
        return base + image_cache.save_mask(store.v2_dir(project), scope, preview)

    output = dict(originalUrl=url(image), width=width, height=height)
    if grid is not None:
        output.update(heatmapUrl=url(tint(image, grid)), heatmapLabel=LABEL)
    return output


@router.get("/explanations/uploads/{key}", response_class=Response,
            responses={200: {"content": {"image/png": {}}}}, openapi_extra=policy("read"))
def uploaded_preview(project_id: str, model_id: str, key: str, request: Request):
    project = routes._project(request)
    routes._model(request, project, model_id, kind="ocr" if project["task"] == "text_reading" else "inspection")
    if project["task"] not in ("classification", "detection", "segmentation", "anomaly", "text_reading"):
        raise _unavailable()
    try:
        cached = image_cache.mask_path(store.v2_dir(project), _display_scope(project, model_id), key)
    except ValueError:
        raise not_found("판정 사진") from None
    if cached.is_symlink() or not cached.is_file():
        raise not_found("판정 사진")
    return FileResponse(cached, media_type="image/png", headers={"Cache-Control": "private"})
