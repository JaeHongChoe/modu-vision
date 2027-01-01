"""Original-coordinate semantic masks. A photo and its PNG share one SQLite transaction."""

import base64
import io
import json
import re
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Request, Response
from fastapi.concurrency import run_in_threadpool
from PIL import Image, ImageDraw
from pydantic import BaseModel, ConfigDict, Field
from .response_models import LabelMeDocument, MaskChanged, json_response

from backend.assistant.catalogue import policy
from . import mask_strokes, missed_evidence, store, stored_results
from .errors import ApiV2Error, not_available, not_found

router = APIRouter()


class Stroke(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    kind: Literal["polygon", "brush", "rectangle"]
    cls: str | None
    points: list[tuple[float, float]] = Field(min_length=1, max_length=100000)
    diameter: int = Field(default=1, ge=1, le=2048)


class MaskEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=0)
    reviewed: bool
    base: Literal["empty", "current"] = "empty"
    strokes: list[Stroke] = Field(default_factory=list, max_length=10000)
    pngBase64: str | None = Field(default=None, max_length=32 * 1024**2)
    maskClasses: list[str] | None = Field(default=None, max_length=254)


def render(photo, strokes, labels, base="empty", *, editor=False):
    existing = photo.get("maskClasses", []) if base == "current" else []
    palette = list(
        dict.fromkeys([*existing, *(s.cls for s in strokes if s.cls is not None)])
    )
    if len(palette) > 254 or any(
        s.cls is not None and s.cls not in labels for s in strokes
    ):
        raise ApiV2Error(422, "invalid_mask_class", "마스크의 결함 종류를 확인하십시오.")
    w, h = photo["width"], photo["height"]
    mask = Image.new("L", (w, h))
    if base == "current" and photo.get("maskPng"):
        with Image.open(io.BytesIO(base64.b64decode(photo["maskPng"]))) as previous:
            mask = previous.copy()
    draw = ImageDraw.Draw(mask)
    for s in strokes:
        if any(not (0 <= x <= w and 0 <= y <= h) for x, y in s.points):
            raise ApiV2Error(422, "invalid_mask", "사진 밖의 좌표입니다.")
        points = [(min(w - 1, int(x)), min(h - 1, int(y))) for x, y in s.points]
        fill = palette.index(s.cls) + 1 if s.cls is not None else 0
        if s.kind == "polygon" and len(points) >= 3:
            if editor:
                mask_strokes.polygon(draw, points, fill)
            else:
                # Preserve the existing LabelMe import convention.
                draw.polygon(points, fill)
        elif s.kind == "rectangle" and len(points) == 2:
            xs, ys = zip(*points)
            draw.rectangle((min(xs), min(ys), max(xs), max(ys)), fill)
        elif s.kind == "brush":
            mask_strokes.brush(mask, points, s.diameter, fill)
        else:
            raise ApiV2Error(422, "invalid_mask", "도형의 꼭짓점 수를 확인하십시오.")
    out = io.BytesIO()
    mask.save(out, "PNG")
    hist = mask.histogram()
    photo.update(
        maskPng=base64.b64encode(out.getvalue()).decode("ascii"),
        maskClasses=palette,
        defectPixels={c: hist[i + 1] for i, c in enumerate(palette) if hist[i + 1]},
    )


def class_issue(classes):
    if "background" in classes:
        return "reserved_mask_class", "‘background’는 배경에 쓰는 이름입니다. 사진과 이름표에서 불량 종류 이름을 바꾸십시오."
    if len(classes) > 254:
        return "invalid_mask_class", "학습에 사용할 불량 종류는 254개까지입니다."
    return None


def require_classes(classes):
    issue = class_issue(classes)
    if issue:
        raise ApiV2Error(422, *issue)


def require_training_classes(names, advanced):
    classes = set(names)
    has_defects = bool(classes)
    synthesis = advanced.synthesis if advanced else None
    if synthesis and synthesis.targetClass:
        classes.add(synthesis.targetClass)
    require_classes(classes)
    # A synthetic target name does not provide a pixel mask to copy from.
    if synthesis and synthesis.pasteFraction and not has_defects:
        raise ApiV2Error(
            422, "invalid_training_option",
            "확인한 사진에 붙여넣을 실제 불량 영역이 없습니다. "
            "학습용 불량 사진에 영역을 칠하고 확인하거나 실제 불량을 붙여넣을 확률을 0으로 바꾸십시오.",
        )


def imported(photo, annotation, labels):
    require_classes({box["cls"] for box in annotation["boxes"]})
    strokes = []
    for shape, box in zip(
        annotation["labelmeShapes"], annotation["boxes"], strict=True
    ):
        strokes.append(
            Stroke(kind=shape["shape_type"], cls=box["cls"], points=shape["points"])
        )
    render(photo, strokes, labels)
    photo["reviewed"] = True


def active_classes(totals):
    return {name for name, n in totals.items() if n}


def readiness(reviewed, totals):
    active = active_classes(totals)
    issue = class_issue(active)
    if not issue and (reviewed < 10 or not active):
        issue = "not_enough_masks", "사진 10장 이상을 확인하고 불량 영역을 표시하십시오."
    return dict(
        ready=not issue,
        code=issue[0] if issue else None,
        reason=issue[1] if issue else None,
        warnings=[dict(cls=c, count=n) for c, n in totals.items() if n < 15],
    )


def counts(state):
    if hasattr(state["photos"], "scan"):
        from . import input_answers
        sums = input_answers.sums(state["photos"])
        totals = {c: sums["done:" + c] for c in state.get("labels", [])}
        return dict(total=sums["total"], roleCounts=dict(good=sums["reviewed"] - sums["defect"], defect=sums["defect"],
                                                         unreviewed=sums["total"] - sums["reviewed"]),
                    reviewed=sums["reviewed"], photosPerClass=totals, **{s: sums["split:" + s] for s in ("train", "val", "test")},
                    **readiness(sums["reviewed"], totals))
    photos = state["photos"].values()
    checked = [p for p in photos if p.get("reviewed")]
    totals = {
        c: sum(c in p.get("defectPixels", {}) for p in checked)
        for c in state.get("labels", [])
    }
    defects = sum(bool(p.get("defectPixels")) for p in checked)
    return dict(
        total=len(photos),
        roleCounts=dict(good=len(checked) - defects, defect=defects, unreviewed=len(photos) - len(checked)),
        reviewed=len(checked),
        photosPerClass=totals,
        **{
            s: sum(p.get("split") == s for p in checked)
            for s in ("train", "val", "test")
        },
        **readiness(len(checked), totals),
    )


def view(project, pid, photo):
    url = f"/api/v2/projects/{project['id']}/photos/{pid}"
    return dict(
        originalUrl=url + "/original",
        maskUrl=url + "/mask",
        labelMeUrl=url + "/mask/labelme",
        maskClasses=photo.get("maskClasses", []),
        # The palette may retain classes after their last pixel was erased.
        **({"defectPixels": photo["defectPixels"]} if "defectPixels" in photo else {}),
        **{k: photo[k] for k in ("width", "height", "revision", "reviewed")},
    )


def project_for(request):
    from .routes import _project

    project = _project(request)
    if project["task"] != "segmentation":
        raise not_available("영역 분할")
    return project


@router.put(
    "/projects/{project_id}/photos/{photo_id}/mask",
    responses=json_response(MaskChanged),
    openapi_extra=policy("write", MaskEdit),
)
async def put_mask(project_id: str, photo_id: str, request: Request):
    from .routes import _body, _photo, _refuse_while_busy, _input_changes

    project = project_for(request)
    body = await _body(request, MaskEdit)

    def save():
        with store.transaction(project, few=True) as state:
            _refuse_while_busy(request, project, "마스크를 수정", photo_edit=True)
            from .access import check_photo_claim
            check_photo_claim(request, state, photo_id)
            from .label_requests import identity, refuse_open
            refuse_open(state, [photo_id], identity(request))
            photo = _photo(project, state, photo_id)
            if photo["revision"] != body.revision:
                raise ApiV2Error(409, "revision_conflict", "최신 마스크를 다시 여십시오.")
            before = dict(photo)
            from .legacy_inputs import require_readable
            require_readable(photo)
            if body.pngBase64 is not None or body.maskClasses is not None:
                if body.strokes or body.base != "empty":
                    raise ApiV2Error(422, "invalid_mask", "PNG와 그리기 명령을 따로 보내십시오.")
                replace_png(photo, body.pngBase64, body.maskClasses, state.get("labels", []))
            else:
                render(photo, body.strokes, state.get("labels", []), body.base, editor=True)
            # Eraser strokes can empty the mask during autosave. A good photo
            # needs explicit confirmation without strokes, or a restored snapshot.
            reviewed = body.reviewed and (not body.strokes or bool(photo["defectPixels"]))
            photo.update(revision=body.revision + 1, reviewed=reviewed)
            if reviewed:
                from .label_requests import identity, refuse_missed_to_good
                refuse_missed_to_good(project, state, {photo_id: before}, {photo_id: photo}, user=identity(request))
                import time
                photo["reviewedAt"] = time.time()
                photo.pop("pendingLabel", None)
                photo["reviewedBy"] = getattr(request.state, "team_actor", {}).get("username", "process-token")
            else:
                from .label_requests import keep_found_misses
                keep_found_misses(project, dict(state, photos={photo_id: before}), [photo_id], into=state)
                photo.pop("reviewedBy", None)
                photo.pop("reviewedAt", None)
            return dict(inputChanges=_input_changes(project, state), photo=view(project, photo_id, photo), counts=counts(state))

    return await run_in_threadpool(save)


def _mask_for_read(request, photo_id, expected_revision):
    """Keep the indexed pixels paired with the names in the photo response."""
    from .routes import _photo

    project = project_for(request)
    photo = _photo(project, store.read_state(project), photo_id)
    if expected_revision is not None and photo["revision"] != expected_revision:
        raise ApiV2Error(409, "revision_conflict", "다른 곳에서 마스크를 수정했습니다. 다시 불러오십시오.")
    return photo


@router.get(
    "/projects/{project_id}/photos/{photo_id}/mask",
    response_class=Response,
    responses={200: {"content": {"image/png": {}}}},
    openapi_extra=policy("read"),
)
def get_mask(project_id: str, photo_id: str, request: Request, expectedRevision: int | None = None):
    photo = _mask_for_read(request, photo_id, expectedRevision)
    if "maskPng" not in photo:
        render(photo, [], [])
    return mask_response(photo)


def mask_response(photo):
    return Response(
        base64.b64decode(photo["maskPng"]),
        media_type="image/png",
        headers={"Cache-Control": "private, no-store"},
    )


def replace_png(photo, encoded, classes, labels):
    if classes is None or len(set(classes)) != len(classes) or set(classes) - set(labels):
        raise ApiV2Error(422, "invalid_mask_class", "마스크의 결함 종류를 확인하십시오.")
    try:
        with Image.open(io.BytesIO(base64.b64decode(encoded or "", validate=True))) as image:
            if (image.format != "PNG" or image.mode not in ("L", "P")
                    or image.size != (photo["width"], photo["height"])
                    or getattr(image, "is_animated", False)):
                raise ValueError
            # Keep palette indices, independent of the palette's display colors.
            mask = Image.frombytes("L", image.size, image.tobytes())
            histogram = mask.histogram()
            if any(histogram[len(classes) + 1:]):
                raise ValueError
            output = io.BytesIO()
            mask.save(output, "PNG")
    except (ValueError, OSError, Image.DecompressionBombError):
        raise ApiV2Error(422, "invalid_mask", "사진과 같은 크기의 인덱스 PNG를 보내십시오.") from None
    photo.update(maskPng=base64.b64encode(output.getvalue()).decode("ascii"),
                 maskClasses=classes,
                 defectPixels={cls: histogram[i] for i, cls in enumerate(classes, 1) if histogram[i]})


@router.get(
    "/projects/{project_id}/photos/{photo_id}/mask/labelme",
    responses=json_response(LabelMeDocument),
    openapi_extra=policy("read"),
)
def mask_labelme(project_id: str, photo_id: str, request: Request, expectedRevision: int | None = None):
    photo = _mask_for_read(request, photo_id, expectedRevision)
    if not photo.get("reviewed"):
        raise ApiV2Error(409, "mask_unreviewed", "사진의 영역 표시를 먼저 확인하십시오.")
    return labelme_document(photo, photo["file"])


def labelme_document(photo, filename):
    width, height = photo["width"], photo["height"]
    shapes = []
    if photo.get("defectPixels"):
        from itertools import groupby

        with Image.open(io.BytesIO(base64.b64decode(photo["maskPng"]))) as mask:
            # Merge identical row spans vertically. Subpixel extents keep
            # single-pixel runs valid in LabelMe and v2's inclusive rasterizer.
            active = {}
            for y in range(height + 1):
                spans = set()
                if y < height:
                    x = 0
                    for value, group in groupby(mask.crop((0, y, width, y + 1)).getdata()):
                        end = x + sum(1 for _ in group)
                        if value:
                            spans.add((x, end, value))
                        x = end
                for x0, x1, value in sorted(active.keys() - spans):
                    shapes.append(dict(label=photo["maskClasses"][value - 1], shape_type="rectangle",
                                       points=[[x0, active.pop((x0, x1, value))],
                                               [x1 - 0.5, y - 0.5]], group_id=None, flags={}))
                    if len(shapes) > 10000:
                        raise ApiV2Error(422, "labelme_too_complex", "PNG 마스크로 내려받으십시오.")
                for span in spans:
                    active.setdefault(span, y)
    return dict(version="5.0.0", flags={}, shapes=shapes, imagePath=filename,
                imageData=None, imageWidth=width, imageHeight=height)


def snapshot(project, state, assigned=None, synthetic_class=None):
    from .inspection_region import masked_photo
    from .model_manifests import preserve
    import tempfile
    import shutil
    from .detection import assign_state, signature, split_signature

    # The evaluation worker scopes mask overlays to the parent of this dataset.
    # The number is the form of the folder: one written before the order below is not taken again (R795).
    root = store.v2_dir(project) / ("model-input-segmentation-v2-" + signature(state) + ("-" + split_signature(assigned) if assigned else ""))
    # What the photos hold orders the input, not their ids: those are new with every upload (R795).
    reviewed = {pid: p for pid, p in state["photos"].items() if p.get("reviewed")}
    checked = [(pid, reviewed[pid]) for pid in store.draw_order(reviewed)]
    classes = sorted({c for _, p in checked for c in p["defectPixels"]})
    if synthetic_class:
        import hashlib
        classes = sorted(set(classes) | {synthetic_class})
        root = root.with_name(root.name+"-"+hashlib.sha256(synthetic_class.encode("utf-8")).hexdigest()[:20])
    require_classes(classes)
    assign_state(state, checked, assigned, masks=True)
    if not any(p["split"] == "val" for _, p in checked):
        raise ApiV2Error(422, "not_enough_groups", "학습과 별도로 검증할 사진 묶음이 필요합니다.")
    if assigned is None:
        root = root.with_name(root.name + "-" + split_signature({pid: p["split"] for pid, p in checked}))
    if root.exists():
        return root
    tmp = Path(tempfile.mkdtemp(dir=root.parent))
    try:
        rows = []
        for pid, p in checked:
            masked_photo(preserve(project, p)).save(tmp / (pid + ".png"))
            with Image.open(io.BytesIO(base64.b64decode(p["maskPng"]))) as mask:
                lut = [0] * 256
                for i, c in enumerate(p["maskClasses"]):
                    if c in classes:
                        lut[i + 1] = classes.index(c) + 1
                mask.point(lut).save(tmp / (pid + "-mask.png"))
            # Names inside this folder: it is read where the project lies then (segmentation_geometry.read_samples).
            rows.append([pid + ".png", pid + "-mask.png", p["split"], pid, p["name"]])
        (tmp / "samples.json").write_text(
            json.dumps(dict(rows=rows, classes=["background", *classes])),
            encoding="utf-8",
        )
        tmp.rename(root)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return root


def samples(source):
    """The input a training is about to read. One whose files are not all there starts no training."""
    from backend.engine.segmentation_geometry import MissingInput, read_samples

    try:
        return read_samples(source)
    except MissingInput as exc:
        raise ApiV2Error(409, "training_input_missing", str(exc)) from None


def model_root(project, model_id):
    from backend.engine.checkpoint_paths import trusted_job_dir

    root = trusted_job_dir(model_id, project_models_dir=project["models_dir"])
    from .model_manifests import refusing
    from . import model_description
    model_description.require(project, model_id)
    from .training_options import finish_evidence
    with refusing():
        finish_evidence(project, root, "segmentation")
    if not root or not (root / "segmentation-results.json").is_file():
        raise not_found("영역 분할 모델")
    return root


def results(project, model_id, policy_state=None, held=None):
    """``held`` (``model_files.ModelFiles``): take the evaluation and the recipe from the files that judge the photo."""
    from backend.engine import model_files
    with model_files.using(held):
        return _results(project, model_id, policy_state)


def _results(project, model_id, policy_state):
    from backend.engine.segmentation_runtime import assessment
    from .detection import signature

    root = model_root(project, model_id)
    rows = stored_results.file(project, model_id, "segmentation-results.json")
    from .image_cache import mask_path

    state = store.read_state(project) if policy_state is None else policy_state
    for row in rows:
        key = row.pop("predictionKey", None)
        row["predictionUrl"] = (
            f"/api/v2/projects/{project['id']}/models/{model_id}/overlays/{key}"
            if key and mask_path(store.v2_dir(project), model_id, key).is_file() else None
        )
        for field in ("height", "width", "maskClasses", "foundRegions"):
            row.setdefault(field, None)
    meta = stored_results.described(project, model_id, "model_meta.json")
    from .localization_gate import policy
    gate = policy(project, model_id, state, dict(photos=rows))
    return dict(
        modelId=model_id,
        fieldConfig=gate.get("fieldConfig"), reason=gate.get("reason"), verified=gate.get("verified"),
        synthesis=meta.get("trainingOptions",{}).get("synthesis"),
        synthesisCounts=meta.get("synthesisCounts"),
        stale=policy_state is None and signature(state) != state["jobs"][model_id]["signature"],
        **assessment(rows, store.review_threshold(state), suspend=gate["reviewAllNormal"]),
    )


def predict(project, model_id, rgb, name, policy_state=None, runtime=None):
    from backend.engine.segmentation_runtime import Segmenter, components, decision

    root = model_root(project, model_id)
    runtime = runtime or Segmenter(root)
    mask, confidence = runtime.run(Image.fromarray(rgb))
    _, regions = components(mask, runtime.meta["classes"], confidence, fingerprint=True)
    files = getattr(runtime, "files", None)
    facts = missed_evidence.or_unknown(project, model_id, lambda: results(project, model_id, policy_state, *([files] if files is not None else []))) or dict(
        threshold=store.review_threshold(store.read_state(project) if policy_state is None else policy_state),
        passEvidence=dict(allowAutomaticPass=False))
    raw, verdict = decision(
        max((r["confidence"] for r in regions), default=0.0),
        facts["threshold"],
        facts["passEvidence"],
    )
    from backend.engine.segmentation_runtime import overlay
    from .image_cache import save_mask

    key = save_mask(store.v2_dir(project), model_id, overlay(mask, runtime.meta["classes"]))
    url = f"/api/v2/projects/{project['id']}/models/{model_id}/overlays/{key}"
    return dict(
        modelId=model_id,
        name=name,
        width=mask.shape[1],
        height=mask.shape[0],
        regions=regions,
        threshold=facts["threshold"],
        verdictAtThreshold=raw,
        verdict=verdict,
        overlayUrl=url,
    )


@router.get(
    "/projects/{project_id}/models/{model_id}/overlays/{key}",
    response_class=Response,
    responses={200: {"content": {"image/png": {}}}},
    openapi_extra=policy("read"),
)
def mask_overlay(project_id: str, model_id: str, key: str, request: Request):
    from .routes import _model

    project = project_for(request)
    _model(request, project, model_id)
    if not re.fullmatch("[a-f0-9]{64}", key):
        raise not_found("오버레이")
    from .image_cache import mask_path, read_intact

    root = model_root(project, model_id)
    path = mask_path(store.v2_dir(project), model_id, key)
    if not path.is_file():
        # Already recorded prediction URLs from older runs remain usable.
        path = root / (key + ".overlay.png")
        if path.is_file() and not path.is_symlink():
            from .image_cache import save_mask

            with Image.open(path) as previous:
                bounded = save_mask(store.v2_dir(project), model_id, previous)
            path = mask_path(store.v2_dir(project), model_id, bounded)
    data = read_intact(path, path.stem.rsplit("-", 1)[-1])
    if not data:
        raise not_found("오버레이")
    return Response(data, media_type="image/png", headers={"Cache-Control": "private"})
