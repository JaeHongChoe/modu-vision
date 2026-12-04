"""Transfer accepted prompts after a class-specific validation budget check."""

import base64
import io

import numpy as np
from fastapi import Request
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field

from backend.assistant.catalogue import policy
from . import routes, smartlabel as smart, store
from .errors import ApiV2Error
from .prelabel_metrics import MIN_PHOTOS, MIN_DEFECT_PHOTOS


class SmartTransfer(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    seeds: list[str] = Field(min_length=1, max_length=8)
    target: str
    falsePerPhoto: float = Field(ge=0, le=1)


class SmartTransferResult(BaseModel):
    proposal: smart.SmartProposal | None
    validationPhotos: int
    falsePerPhoto: float
    threshold: float | None
    label: str


def signature(data):
    return np.asarray(smart.infer(dict(data, signature=True))["signature"])


def transfer(project, photo, seeds):
    data = smart.payload(project, photo)
    vector = signature(data)
    similarity, example = max(
        ((float(vector @ v), i) for i, (v, _) in enumerate(seeds))
    )
    box = seeds[example][1] * np.array([*data["size"], *data["size"]])
    prompts = smart.prompt_data(smart.Prompt(box=tuple(box)), photo)
    try:
        proposal = smart.infer(dict(data, **prompts))
    except ApiV2Error as exc:
        if exc.code == "no_proposal":
            return None, 0.0
        raise
    return proposal, similarity * proposal["score"]


def class_mask(photo, label):
    if label not in photo.get("maskClasses", []):
        return None
    with Image.open(io.BytesIO(base64.b64decode(photo["maskPng"]))) as image:
        return np.asarray(image) == photo["maskClasses"].index(label) + 1


def valid_overlap(proposal, truth):
    if truth is None or proposal is None:
        return False
    with Image.open(io.BytesIO(base64.b64decode(proposal["maskPng"]))) as image:
        mask = np.asarray(image, dtype=bool)
    # Match a single connected component, including all excess proposed pixels in its union.
    import cv2

    n, components, stats, _ = cv2.connectedComponentsWithStats(
        truth.astype(np.uint8), 8
    )
    intersection = np.bincount(components[mask], minlength=n)[1:]
    union = mask.sum() + stats[1:, cv2.CC_STAT_AREA] - intersection
    return bool(np.any(intersection >= 0.5 * union))


@smart.router.post("/smart-propagation", openapi_extra=policy("direct"))
def propagate_smart_prompt(
    project_id: str, request: Request, body: SmartTransfer
) -> SmartTransferResult:
    project = smart.project_for(request)
    if project["task"] != "segmentation":
        raise ApiV2Error(422, "invalid_task", "영역 분할 프로젝트를 선택하십시오.")
    photos = store.read_state(project)["photos"]
    target = routes._photo(project, {"photos": photos}, body.target)
    if (
        target.get("reviewed")
        or target.get("split") in ("val", "test")
        or target.get("smartProposal")
    ):
        raise ApiV2Error(
            409, "target_unavailable", "검증·시험 밖의 미검수 사진을 선택하십시오."
        )
    seeds = []
    label = None
    excluded = {target["sha256"]}
    for pid in body.seeds:
        photo = routes._photo(project, {"photos": photos}, pid)
        seed = photo.get("smartSeed", {})
        if (
            photo.get("split") in ("val", "test")
            or photo["sha256"] in excluded
            or (
                seed.get("revision") != photo["revision"]
                and seed.get("maskVersion") != smart.mask_version(photo)
            )
            or seed.get("digest") != photo["sha256"]
            or (label is not None and seed["label"] != label)
        ):
            raise ApiV2Error(
                409, "invalid_seed", "같은 종류의 독립된 채택 마스크를 선택하십시오."
            )
        label = seed["label"]
        excluded.add(photo["sha256"])
        x, y, w, h = seed["box"]
        dims = np.tile([photo["width"], photo["height"]], 2)
        seeds.append(
            (
                signature(smart.payload(project, photo)),
                np.array([x, y, x + w, y + h]) / dims,
            )
        )
    excluded.update(p["sha256"] for p in photos.values() if p.get("split") == "train")
    validation = []
    for p in photos.values():
        if (
            p.get("split") == "val"
            and p.get("reviewed")
            and p["sha256"] not in excluded
        ):
            validation.append(p)
            excluded.add(p["sha256"])
    if (
        len(validation) < MIN_PHOTOS
        or sum(p.get("defectPixels", {}).get(label, 0) > 0 for p in validation)
        < MIN_DEFECT_PHOTOS
    ):
        raise ApiV2Error(
            409,
            "insufficient_validation",
            "독립 검증 사진 20장과 해당 결함 사진 5장이 필요합니다.",
        )
    scores = []
    for p in validation:
        proposal, score = transfer(project, p, seeds)
        if proposal:
            scores.append((score, valid_overlap(proposal, class_mask(p, label))))
    cutoff = None
    false_count = 0
    for score in sorted({s for s, _ in scores}, reverse=True):
        count = sum(not good for s, good in scores if s >= score)
        if count / len(validation) > body.falsePerPhoto:
            break
        cutoff, false_count = score, count
    result = None
    if cutoff is not None:
        candidate, score = transfer(project, target, seeds)
        if candidate and score >= cutoff:
            with store.transaction(project) as state:
                fresh = routes._photo(project, state, body.target)
                if fresh != target or any(
                    state["photos"].get(pid) != photos[pid] for pid in body.seeds
                ):
                    raise ApiV2Error(
                        409,
                        "revision_conflict",
                        "사진과 기준 마스크를 다시 확인하십시오.",
                    )
                result = dict(
                    candidate,
                    id=smart.uuid.uuid4().hex,
                    digest=fresh["sha256"],
                    revision=fresh["revision"],
                )
                fresh["smartProposal"] = result
    return dict(
        proposal=result,
        validationPhotos=len(validation),
        falsePerPhoto=false_count / len(validation),
        threshold=cutoff,
        label=label,
    )
