"""Original-pixel annotations for the location editor."""

from pydantic import BaseModel, ConfigDict, Field

from backend.api.v2.errors import ApiV2Error
from . import splits


from backend.engine.oriented_geometry import RotatedBox


class Box(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    id: str = Field(min_length=1, max_length=100)
    cls: str
    rotated: RotatedBox | None = None
    x: float = Field(ge=0)
    y: float = Field(ge=0)
    w: float = Field(gt=0)
    h: float = Field(gt=0)


class Annotation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=0)
    reviewed: bool
    boxes: list[Box] = Field(max_length=10000)


def counts(state):
    classes = dict.fromkeys(state.get("labels", []), 0)
    verified = dict.fromkeys(classes, 0)
    if hasattr(state["photos"], "scan"):
        from . import input_answers
        sums = input_answers.sums(state["photos"])
        for name, n in sums.items():
            kind, _, cls = name.partition(":")
            if kind in ("all", "done"):
                (classes if kind == "all" else verified)[cls] += n
        return dict(total=sums["total"], reviewed=sums["reviewed"], boxesPerClass=classes, reviewedBoxesPerClass=verified,
                    train=sums["split:train"], val=sums["split:val"], **readiness_counts(sums["reviewed"], verified))
    photos = state["photos"].values()
    reviewed = sum(p.get("reviewed", False) for p in photos)
    for photo in photos:
        for box in photo.get("boxes", []):
            classes[box["cls"]] += 1
            if photo.get("reviewed"):
                verified[box["cls"]] += 1
    return dict(
        total=len(photos),
        reviewed=reviewed,
        boxesPerClass=classes,
        reviewedBoxesPerClass=verified,
        train=sum(p.get("reviewed") and p.get("split") == "train" for p in photos),
        val=sum(p.get("reviewed") and p.get("split") == "val" for p in photos),
        **readiness_counts(reviewed, verified),
    )


def check_revision(photo, revision):
    if photo.get("revision", 0) != revision:
        raise ApiV2Error(
            409,
            "revision_conflict",
            "다른 편집자가 사진을 수정했습니다. 사진을 다시 여십시오.",
        )


def _place(box):
    return {k: box[k] for k in ("cls", "x", "y", "w", "h")}


def _drafted(box, accepted):
    """The stored box still is the draft that a person accepted: same kind, position and size, not turned."""
    was = accepted.get(box["id"])
    return (was is not None and "rotated" not in box and was["cls"] == box["cls"]
            and all(abs(was[k] - box[k]) <= 1e-3 for k in ("x", "y", "w", "h")))


def accept_drafts(photo, boxes, at):
    """Adds accepted drafts as boxes. The trail keeps what each one was: an undone acceptance is no longer counted,
    and a redone one is a draft again."""
    rows = [dict(b.model_dump(exclude_none=True), origin="draft") for b in boxes]
    photo.setdefault("boxes", []).extend(rows)
    trail = photo.get("labelDrafts") or {}
    photo["labelDrafts"] = dict(trail, accepted=trail.get("accepted", 0) + len(rows), at=at,
                                boxes={**trail.get("boxes", {}), **{row["id"]: _place(row) for row in rows}})


def follow_drafts(photo, old, saved):
    """``origin: "draft"`` stays on a box until a person changes it; the count of accepted drafts follows an undo."""
    trail = photo.get("labelDrafts") or {}
    if not trail.get("boxes"):
        return
    # The box in the store wins over the trail: a kind renamed since the acceptance is no change by a person.
    accepted = {**trail["boxes"], **{i: _place(box) for i, box in old.items() if box.get("origin") == "draft"}}
    for box in saved:
        if _drafted(box, accepted):
            box["origin"] = "draft"
        elif box.get("origin") == "draft":
            del box["origin"]
    change = sum(box["id"] in accepted for box in saved) - sum(i in accepted for i in old)
    photo["labelDrafts"] = dict(trail, boxes=accepted, accepted=max(0, trail.get("accepted", 0) + change))


def update(photo, body, classes):
    check_revision(photo, body.revision)
    validate_boxes(photo, body.boxes, classes)
    old = {box["id"]: box for box in photo["boxes"]}
    saved = []
    for box in body.boxes:
        item = old.get(box.id, {}).copy()
        # Legacy editors omit rotation. Keep it while its envelope is unchanged.
        if "rotated" in box.model_fields_set or any(item.get(k) != getattr(box,k) for k in ("x","y","w","h")):
            item.pop("rotated", None)
        item.update(box.model_dump(exclude_none=True))
        saved.append(item)
    follow_drafts(photo, old, saved)
    photo.update(
        revision=body.revision + 1,
        reviewed=body.reviewed,
        boxes=saved,
    )


def validate_boxes(photo, boxes, classes):
    if len({b.id for b in boxes}) != len(boxes):
        raise ApiV2Error(422, "invalid_box", "박스 ID가 중복됩니다.")
    for box in boxes:
        if box.rotated:
            envelope = box.rotated.envelope()
            if any(abs(a-b) > 1e-3 for a,b in zip(envelope, (box.x,box.y,box.w,box.h))):
                raise ApiV2Error(422, "invalid_box", "회전 박스와 외접 박스 좌표가 일치해야 합니다.")
        if (
            box.cls not in classes
            or box.x + box.w > photo["width"]
            or box.y + box.h > photo["height"]
        ):
            raise ApiV2Error(422, "invalid_box", "박스의 종류 또는 좌표를 확인하십시오.")


def duplicate_split_warning(db, pid, photo):
    return bool(photo.get("split") and db.execute(
        "SELECT 1 FROM photos WHERE digest=? AND split<>? AND id<>? LIMIT 1",
        (photo["sha256"], photo["split"], pid),
    ).fetchone())


def large_box_warnings(photo, boxes):
    return [dict(code="large_box", boxId=box["id"], areaFraction=area)
            for box in boxes
            if (area := box["w"] * box["h"] / (photo["width"] * photo["height"])) >= .7]


def require_ready(counts):
    if not counts["ready"]:
        raise ApiV2Error(422, counts["code"], counts["reason"])


def readiness_counts(reviewed, totals):
    code, reason = None, None
    if reviewed < 10:
        code, reason = (
            "not_enough_reviewed",
            "학습하려면 사진을 10장 이상 확인해야 합니다.",
        )
    elif not any(totals.values()):
        code, reason = (
            "no_defect_boxes",
            "학습하려면 확인한 사진에 불량 박스가 하나 이상 필요합니다.",
        )
    return dict(
        ready=code is None,
        reason=reason,
        code=code,
        warnings=[dict(cls=k, count=n) for k, n in totals.items() if n < 15],
    )


def signature(state):
    import hashlib
    import json

    rows = [
        (pid, p["revision"], p["sha256"]) for pid, p in sorted(state["photos"].items())
        if not (p.get("recordedMiss") or {}).get("carried")
    ]
    return hashlib.sha256(
        json.dumps([rows, sorted(state.get("labels", []))]).encode()
    ).hexdigest()


def split_signature(assigned):
    import hashlib
    import json
    return hashlib.sha256(json.dumps(assigned, sort_keys=True).encode()).hexdigest()


def assign_splits(photos, assigned=None, *, masks=False, kept=None, groups=None, ratios=None, seed=splits.SEED):
    """Write the split of the reviewed ``photos`` [(id, photo), ...]: the given one, or the default of ``splits``.

    ``kept`` is the record of earlier trainings, ``groups`` the picture and part groups of the whole project."""
    if assigned is None:
        checked = {pid: dict(photo, reviewed=True) for pid, photo in photos}
        task = "segmentation" if masks else "detection"
        assigned = splits.assign(task, checked, kept or {}, groups=groups, ratios=ratios, seed=seed)
    for pid, photo in photos:
        photo["split"] = assigned[pid]


def assign_state(state, photos, assigned=None, *, masks=False):
    """``assign_splits`` with the record and the groups of the project the photos belong to."""
    if assigned is None:
        custom = splits.chosen("segmentation" if masks else "detection", state)
        assign_splits(photos, masks=masks, kept=splits.record(state),
                      groups=splits.part_groups(state["photos"], state), **(custom or {}))
    else:
        assign_splits(photos, assigned)


def training_geometry(photos):
    images, annotations = [], []
    for index, photo in enumerate(photos):
        if photo.get("split") != "train":
            continue
        images.append(dict(id=index, width=photo["width"], height=photo["height"]))
        annotations.extend(dict(image_id=index, bbox=[box[k] for k in ("x", "y", "w", "h")])
                           for box in photo["boxes"])
    return dict(images=images, annotations=annotations)


def snapshot(project, state, assigned=None):
    """Immutable COCO split shared by jobs with the same annotations."""
    import json
    import os
    import tempfile
    import shutil
    from pathlib import Path
    from PIL import Image
    from backend.api.v2 import store

    from .inspection_region import masked_photo
    from .model_manifests import preserve
    from .prelabel import check_training_reviews

    check_training_reviews(project, state)
    # What the photos hold orders the input, not their ids: those are new with every upload (R795).
    reviewed = {pid: p for pid, p in state["photos"].items() if p["reviewed"]}
    photos = [(pid, reviewed[pid]) for pid in store.draw_order(reviewed)]
    classes = sorted({b["cls"] for _, p in photos for b in p["boxes"]})
    assign_state(state, photos, assigned)
    actual = {pid: p["split"] for pid, p in photos}
    inputs = store.v2_dir(project) / "family-inputs"
    inputs.mkdir(exist_ok=True)
    root = inputs / ("detection-v5-" + signature(state) + "-" + split_signature(actual))
    if root.is_dir():
        return root
    temp = Path(tempfile.mkdtemp(dir=root.parent))
    try:
        # A test part is written whenever the project has one: the finished detector is measured on it.
        for split in ("train", "val", *(["test"] if "test" in actual.values() else [])):
            folder = temp / "images" / split
            folder.mkdir(parents=True)
            rows, annotations = [], []
            for pid, p in photos:
                if p["split"] != split:
                    continue
                source = preserve(project, p)
                name = pid + Path(p["file"]).suffix
                with Image.open(source) as im:
                    if im.getexif().get(274, 1) != 1:
                        name = pid + ".png"
                        masked_photo(source).save(folder / name)
                        digest = store.sha256_file(folder / name)
                    else:
                        digest = p["sha256"]
                        try:
                            os.link(source, folder / name)
                        except OSError:
                            shutil.copyfile(source, folder / name)
                rows.append(
                    dict(
                        id=len(rows) + 1,
                        file_name=name,
                        width=p["width"],
                        height=p["height"],
                        photoId=pid,
                        originalName=p["name"],
                        snapshotDigest=digest,
                    )
                )
                for b in p["boxes"]:
                    annotations.append(
                        dict(
                            id=len(annotations) + 1,
                            image_id=len(rows),
                            category_id=classes.index(b["cls"]) + 1,
                            bbox=[b[k] for k in ("x", "y", "w", "h")],
                            area=b["w"] * b["h"],
                            iscrowd=0,
                            **({"rotated": b["rotated"]} if b.get("rotated") else {}),
                        )
                    )
            payload = dict(
                images=rows,
                annotations=annotations,
                categories=[dict(id=i + 1, name=c) for i, c in enumerate(classes)],
            )
            (temp / f"annotations_{split}.json").write_text(
                json.dumps(payload), encoding="utf-8"
            )
        os.replace(temp, root)
    finally:
        if temp.exists():
            shutil.rmtree(temp)
    return root



def require_rotated_labels(photos):
    trainable = False
    for photo in photos:
        for box in photo["boxes"]:
            r = box.get("rotated")
            if not r:
                raise ApiV2Error(422,"missing_rotated_box","검수한 사진의 모든 박스에 회전 이름표가 필요합니다.")
            if photo.get("split")=="train" and r["width"] > 1.05*r["height"]:
                trainable = True
    if not trainable:
        raise ApiV2Error(422,"missing_axis","길쭉한 부품의 회전 이름표가 학습 분할에 필요합니다.")
