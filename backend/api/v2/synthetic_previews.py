"""Synthetic previews live outside all real-photo, label and split inventories."""

import base64
import io
import json
import re
import tempfile
from pathlib import Path
from uuid import uuid4

import numpy as np
from fastapi import APIRouter, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from PIL import Image, ImageDraw, ImageOps, PngImagePlugin
from pydantic import BaseModel, ConfigDict, Field

from backend.assistant.catalogue import policy
from backend.engine.synthetic_defects import sample, tile_roi
from . import store
from .errors import ApiV2Error, not_found
from .synthesis_options import Synthesis
from .training_options import apply_split
from .verdict import normal_classes

router = APIRouter()


class Preview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    photoId: str
    options: Synthesis
    seed: int = Field(default=42, ge=0, le=2147483647)
    roi: list[int] | None = Field(default=None, min_length=4, max_length=4)
    donorId: str | None = None
    donorClass: str | None = None


class SyntheticPreviewResponse(BaseModel):
    id: str
    synthetic: bool
    label: str
    sourcePhotoId: str
    pasted: bool
    previewUrl: str
    maskUrl: str
    imageUrl: str
    settings: Preview


def generate(project, body):
    from .routes import _photo
    from .lifecycle import check_space

    state = store.read_state(project)
    task = project["task"]
    if task not in ("classification", "segmentation", "detection"):
        raise ApiV2Error(
            422, "unsupported_task", "이 프로젝트는 합성 미리보기를 지원하지 않습니다."
        )
    count = sum(
        bool(p.get("label") or p.get("reviewed")) for p in state["photos"].values()
    )
    split = state.get("customSplit") or dict(
        ratios=[0.7, 0.15, 0.15] if count >= 30 else [0.75, 0.25, 0], seed=42
    )
    previous_held = {
        pid for pid, p in state["photos"].items() if p.get("split") in ("val", "test")
    }
    assigned = apply_split(project, state, **split)

    def training_photo(pid):
        p = _photo(project, state, pid)
        if assigned.get(pid) != "train" or pid in previous_held:
            raise ApiV2Error(422, "held_out_photo", "학습 분할의 사진만 선택하십시오.")
        return p

    p = training_photo(body.photoId)
    if task == "classification":
        good = p.get("label") in normal_classes(
            store.all_labels(state), store.normal_names(state), None
        )
    else:
        good = p.get("reviewed") and not (p.get("defectPixels") or p.get("boxes"))
    if not good:
        raise ApiV2Error(422, "good_photo_required", "검토된 양품을 선택하십시오.")
    pool = []
    opts = body.options.model_dump()
    if body.donorId:
        if opts["mode"] != "mixed" or task != "segmentation":
            raise ApiV2Error(
                422, "invalid_donor", "붙여넣기는 혼합 모드의 분할 이름표가 필요합니다."
            )
        donor = training_photo(body.donorId)
        if not donor.get("reviewed") or body.donorClass not in donor.get(
            "defectPixels", {}
        ):
            raise ApiV2Error(
                422, "invalid_donor", "기증 사진의 검토된 결함 영역을 선택하십시오."
            )
        with Image.open(io.BytesIO(base64.b64decode(donor["maskPng"]))) as im:
            mask = np.asarray(im) == donor["maskClasses"].index(body.donorClass) + 1
        with Image.open(store.photo_path(project, donor)) as im:
            pool.append(
                (np.asarray(ImageOps.exif_transpose(im).convert("RGB")), mask, 1)
            )
        opts["pasteFraction"] = 1
    elif opts["pasteFraction"]:
        raise ApiV2Error(422, "invalid_donor", "기증 사진을 선택하십시오.")
    check_space(project["project_dir"])
    with Image.open(store.photo_path(project, p)) as im:
        rgb = np.asarray(ImageOps.exif_transpose(im).convert("RGB"))
    try:
        h, w = rgb.shape[:2]
        roi = tile_roi(opts, (w, h), (0, 0, w, h)) if body.roi is None else body.roi
        out, mask, pasted = sample(
            rgb, opts, np.random.default_rng(body.seed), pool, roi
        )
    except ValueError as exc:
        raise ApiV2Error(422, "invalid_synthesis", str(exc)) from exc
    root = store.v2_dir(project) / "synthetic-previews"
    if root.is_symlink():
        raise not_found("합성 사진")
    root.mkdir(exist_ok=True)
    key = uuid4().hex
    url = f"/api/v2/projects/{project['id']}/synthetic/{key}"
    record = dict(
        id=key,
        synthetic=True,
        label="합성",
        sourcePhotoId=body.photoId,
        pasted=pasted,
        previewUrl=url + "/preview",
        maskUrl=url + "/mask",
        imageUrl=url + "/image",
        settings=body.model_dump(),
    )
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        folder = Path(tmp) / "sample"
        folder.mkdir()
        im = Image.fromarray(out)
        provenance = PngImagePlugin.PngInfo()
        provenance.add_text("modu.synthetic", key)
        im.save(folder / "image.png", pnginfo=provenance)
        Image.fromarray(mask * 255).save(folder / "mask.png", pnginfo=provenance)
        im.thumbnail((960, 960))
        draw = ImageDraw.Draw(im)
        draw.rectangle((0, 0, 82, 19), fill="black")
        draw.text((4, 3), "SYNTHETIC", fill="white")
        im.save(folder / "preview.png", pnginfo=provenance)
        (folder / "record.json").write_text(json.dumps(record), encoding="utf-8")
        folder.rename(root / key)
    return record


@router.post("/projects/{project_id}/synthetic", responses={200: {"model": SyntheticPreviewResponse}},
             openapi_extra=policy("write", Preview))
async def generate_synthetic_preview(project_id: str, request: Request):
    from .routes import _body, _project

    return await run_in_threadpool(
        generate, _project(request), await _body(request, Preview)
    )


@router.get(
    "/projects/{project_id}/synthetic/{sample_id}/{asset}",
    summary="합성 미리보기·원본·마스크 읽기",
    response_class=Response,
    responses={200: {"content": {"image/png": {}}}},
    openapi_extra=policy("read"),
)
def synthetic_asset(project_id: str, sample_id: str, asset: str, request: Request):
    from .routes import _project

    if not re.fullmatch("[0-9a-f]{32}", sample_id) or asset not in (
        "preview",
        "mask",
        "image",
    ):
        raise not_found("합성 사진")
    root = store.v2_dir(_project(request))
    path = root / "synthetic-previews" / sample_id / (asset + ".png")
    if path.resolve() != path.absolute() or not path.is_file():
        raise not_found("합성 사진")
    return FileResponse(
        path,
        media_type="image/png",
        filename=f"synthetic-{sample_id}-{asset}.png",
        content_disposition_type="inline",
    )
