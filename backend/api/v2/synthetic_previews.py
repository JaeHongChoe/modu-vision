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
from . import splits, store
from .errors import ApiV2Error, not_found
from .synthesis_options import Synthesis
from .training_options import apply_split
from .verdict import project_normal_classes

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


def _check_task(project):
    if project["task"] not in ("classification", "segmentation", "detection"):
        raise ApiV2Error(
            422, "unsupported_task", "이 프로젝트는 합성 미리보기를 지원하지 않습니다."
        )


def _training_ids(project, state):
    # A previously held-out photo remains protected even if reassignment now says train.
    previous_held = {
        pid for pid, p in state["photos"].items() if p.get("split") in ("val", "test")
    }
    if stored := splits.chosen(project["task"], state):
        assigned = apply_split(project, state, **stored)
    else:
        assigned = splits.assign(project["task"], state["photos"], splits.record(state),
                                 sticky=project["task"] == "classification", state=state)

    return {pid for pid, split in assigned.items() if split == "train"} - previous_held


def _normal_classes(project, state):
    if project["task"] != "classification":
        return None
    return project_normal_classes(store.all_labels(state), state)


def _confirmed_good(photo, normal):
    if normal is not None:
        return photo.get("label") in normal
    return bool(photo.get("reviewed") and not (photo.get("defectPixels") or photo.get("boxes")))


def _split_inputs(db, state):
    """Use the same grouping inputs as generation without loading masks or job results."""
    state["jobs"] = {
        jid: {"kind": kind, "inputReference": reference}
        for jid, kind, reference in db.execute(
            "SELECT id,json_extract(body,'$.kind'),json_extract(body,'$.inputReference') FROM jobs")
    }
    state["photos"] = {}
    for pid, label, split, digest, detail in db.execute(
        """SELECT id, label, split, digest,
                  json_extract(body,'$.file','$.groupKey','$.reviewed','$.boxes','$.defectPixels','$.pixelSha256')
           FROM photos ORDER BY added,id"""
    ):
        name, group, reviewed, boxes, pixels, content = json.loads(detail)
        state["photos"][pid] = dict(
            file=name, label=label, split=split, sha256=digest, pixelSha256=content, groupKey=group,
            reviewed=reviewed, boxes=boxes or [], defectPixels=pixels or {},
        )


def source_page(project, actor, body):
    """Eligible first. Keep protected good photos visible, with selection disabled."""
    from . import access, missed_evidence, photo_pages, photo_tags

    with store.project_lock(project), photo_pages.connection(project) as db:
        state, _ = photo_pages.metadata(db)
        access.require_action(access.role(state, actor), "operate")
        _check_task(project)
        if body.bins or body.bin is not None:
            raise ApiV2Error(422, "invalid_request", "합성 원본은 이름표 칸별로 나누지 않습니다.")
        if body.cursor and not re.fullmatch("[0-9]{1,18}", body.cursor):
            raise ApiV2Error(422, "invalid_request", "다음 사진 목록의 시작 위치를 확인하십시오.")
        offset = int(body.cursor or 0)
        photo_tags.ensure(db)
        sql, args = photo_tags.joined(photo_tags.where(db, body.filter, project["task"]))
        evidence = missed_evidence.load(project, dict(state, jobs=photo_pages.records(db, "jobs")), db)
        _split_inputs(db, state)
        matched = {row[0] for row in db.execute(f"SELECT p.id FROM photos p{sql}", args)} if sql else None

    photos = state["photos"]
    normal = _normal_classes(project, state)
    good = [pid for pid, photo in photos.items()
            if missed_evidence.good_example(photo, _confirmed_good(photo, normal), evidence.of(pid, photo))]
    training = _training_ids(project, state) if good else set()
    ids = [pid for pid in good if matched is None or pid in matched]
    ids.sort(key=lambda pid: pid not in training)
    end = offset + body.limit
    return dict(
        total=len(photos), matched=len(ids),
        ids=ids if body.withIds else None,
        labels=[photos[pid]["label"] for pid in ids] if body.withIds else None,
        items=[dict(id=pid, name=photos[pid]["file"], available=pid in training) for pid in ids[offset:end]],
        nextCursor=str(end) if body.limit and end < len(ids) else None,
        synthetic=dict(good=len(good), available=sum(pid in training for pid in ids),
                       normalRequired=normal is not None and not normal),
    )


def _marked_preview(image, mask):
    """Keep the stamp in the PNG, off the changed pixels whenever a corner is clear."""
    w, h = image.size
    side = max(w, h)
    if side < 256:
        scale = (256 + side - 1) // side
        preview = image.resize((w * scale, h * scale), Image.Resampling.NEAREST)
    elif side > 960:
        size = (max(1, round(w * 960 / side)), max(1, round(h * 960 / side)))
        preview = image.resize(size, Image.Resampling.LANCZOS, reducing_gap=2)
    else:
        preview = image.copy()

    mark = Image.new("RGB", (66, 20), "black")
    ImageDraw.Draw(mark).text((4, 3), "SYNTHETIC", fill="white")
    pw, ph = preview.size
    if pw < mark.width:
        mark = mark.transpose(Image.Transpose.ROTATE_90)
    mark.thumbnail((pw, ph))
    dx, dy = pw - mark.width, ph - mark.height
    # Score the original mask so a narrow defect cannot disappear in a thumbnail.
    def covered(at):
        x, y = at
        return np.count_nonzero(mask[
            y * h // ph:((y + mark.height) * h + ph - 1) // ph,
            x * w // pw:((x + mark.width) * w + pw - 1) // pw,
        ])

    preview.paste(mark, min(((0, 0), (dx, 0), (0, dy), (dx, dy)), key=covered))
    return preview


def generate(project, body):
    from . import missed_evidence
    from .routes import _photo
    from .lifecycle import check_space

    _check_task(project)
    state = store.read_state(project)
    task = project["task"]
    training = _training_ids(project, state)

    def training_photo(pid):
        p = _photo(project, state, pid)
        if pid not in training:
            raise ApiV2Error(422, "held_out_photo", "학습 분할의 사진만 선택하십시오.")
        return p

    p = training_photo(body.photoId)
    if not missed_evidence.good_example(p, _confirmed_good(p, _normal_classes(project, state)),
                                        missed_evidence.load(project, state).of(body.photoId, p)):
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
        _marked_preview(im, mask).save(folder / "preview.png", pnginfo=provenance)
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
