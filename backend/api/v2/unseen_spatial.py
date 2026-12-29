"""One original at a time. Store the marks separately from the numbers shown by a preview."""
import base64
from io import BytesIO

import numpy as np
from PIL import Image, ImageOps
from pydantic import BaseModel

from backend.engine import getitune_detection, oriented_metrics, segmentation_runtime
from backend.engine.oriented_geometry import RotatedBox, minimum_box
from . import inspection_region, label_names, localization_gate, region_geometry as geometry, store, verdict
from .model_manifests import digest_bytes, encoded

TASKS = ("detection", "segmentation")


class UnseenMark(BaseModel):
    cls: str
    x: float
    y: float
    w: float
    h: float
    rotated: RotatedBox | None = None
    area: int | None = None
    confidence: float | None = None


class UnseenDrawing(BaseModel):
    width: int
    height: int
    truth: list[UnseenMark]
    missed: list[UnseenMark]
    found: list[UnseenMark]
    wrong: list[UnseenMark]
    mask: str | None = None
    predicted: str | None = None


def vocabulary(task, state, meta):
    names = meta["classes"][1:] if task == "segmentation" else meta["classes"]
    return {name: label_names.present(state, name, state["labels"]) for name in names}


def annotation(task, photo):
    """A content key, independent of box IDs, authors and storage folders. No mask decoding here."""
    boxes = [[b[k] for k in ("cls", "x", "y", "w", "h")] + [b.get("rotated")]
             for b in photo.get("boxes") or ()] if task == "detection" else []
    return digest_bytes(encoded([photo["width"], photo["height"], boxes, photo.get("maskClasses"),
                                 photo.get("maskPng"), photo.get("defectPixels")]))


def exclusion(task, photo):
    kind = "boxes" if task == "detection" else "defectPixels"
    if not photo.get(kind) and (photo.get("importedImageLabels") or photo.get("label") not in (None, "", "good")):
        return "class_only"
    if photo.get("reviewed") is not True or photo.get("pendingLabel"):
        return "unconfirmed_marks"
    if (not isinstance(photo.get(kind), list if task == "detection" else dict)
            or task == "segmentation" and (not photo.get("maskPng") or not isinstance(photo.get("maskClasses"), list))):
        return "incomplete_marks"
    return None


def names(task, photo):
    if task == "detection":
        return {box["cls"] for box in photo["boxes"]}
    return set(photo["defectPixels"])


def _drawing(image, truth, marks, matches, decision, **layers):
    found = set(matches.values())
    missed = [i for i in range(len(truth)) if i not in found]
    return dict(answer=decision, places=len(truth), missed=missed), dict(
        width=image.width, height=image.height, truth=truth, missed=[truth[i] for i in missed],
        found=[b for j, b in enumerate(marks) if j in matches],
        wrong=[b for j, b in enumerate(marks) if j not in matches], **layers)


def _turned(box):
    if box.get("rotated"):
        return box
    x, y, w, h = (box[k] for k in "xywh")
    rect = minimum_box([(x, y), (x+w, y), (x+w, y+h), (x, y+h)])
    return dict(box, rotated=rect.model_dump())


def boxes(image, photo, predictions, cutoff, region):
    if any(not np.isfinite(b["confidence"]) for b in predictions):
        raise ValueError("invalid confidence")
    truth = photo["boxes"]
    outcome = geometry.apply(dict(boxes=predictions, width=image.width, height=image.height,
                                  threshold=cutoff, verdict=verdict.detection_verdict(predictions, cutoff)), region)
    marks = [b for b in predictions if b["confidence"] >= cutoff]
    visible = None
    if not geometry.is_whole(region):
        grid = geometry.raster(region, *image.size)
        truth = [b for b in truth if geometry._inside(grid, b, 1, 1)]
        if photo["boxes"] and not truth:
            raise OutsideRegion()
        # Two partly visible boxes can still overlap only in an excluded strip.
        def visible(i, j):
            a, b = truth[i], marks[j]
            x, y = max(a["x"], b["x"]), max(a["y"], b["y"])
            w = min(a["x"] + a["w"], b["x"] + b["w"]) - x
            h = min(a["y"] + a["h"], b["y"] + b["h"]) - y
            return w > 0 and h > 0 and geometry._inside(grid, dict(x=x, y=y, w=w, h=h), 1, 1)

    if any(b.get("rotated") for b in (*truth, *marks)):
        matches = oriented_metrics.strict_matches([_turned(b) for b in truth], [_turned(b) for b in marks], visible)
    else:
        classes = list(dict.fromkeys(b["cls"] for b in truth))
        ids = {name: i for i, name in enumerate(classes)}
        rows = [[b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"], ids[b["cls"]]] for b in truth]
        matches = getitune_detection.box_matches(rows, marks, classes, cutoff, visible=visible)
    return _drawing(image, truth, marks, matches, outcome["verdict"])


class OutsideRegion(Exception):
    """An entirely excluded defect cannot turn into a good example."""


def _png(image):
    stream = BytesIO()
    image.save(stream, "PNG")
    return base64.b64encode(stream.getvalue()).decode("ascii")


def areas(image, photo, pred, confidence, classes, cutoff, region):
    with Image.open(BytesIO(base64.b64decode(photo["maskPng"]))) as mask:
        if mask.size != image.size or mask.mode != "L":
            raise ValueError("mask")
        lut = [0] * 256
        for i, name in enumerate(photo["maskClasses"], 1):
            if name in classes:
                lut[i] = classes.index(name)
        if any(n and not lut[i] for i, n in enumerate(mask.histogram()) if i):
            raise ValueError("unknown class")
        truth = np.array(mask.point(lut))
    pixels = np.bincount(truth.ravel(), minlength=len(classes))
    if {name: int(pixels[i]) for i, name in enumerate(classes[1:], 1) if pixels[i]} != photo["defectPixels"]:
        raise ValueError("mask count")
    outside = False
    if not geometry.is_whole(region):
        hidden = geometry.raster(region, *image.size) != geometry.INSPECT
        truth[hidden] = 0
        if photo["defectPixels"] and not truth.any():
            raise OutsideRegion()
        hidden_scores = confidence[(pred > 0) & hidden]
        if hidden_scores.size:
            outside = verdict.detection_verdict([dict(confidence=float(hidden_scores.max()))], cutoff) != "OK"
        pred = pred.copy()
        pred[hidden] = 0
    # Match all components first. Filtering before matching can assign the same target to another region.
    links = {}
    row = segmentation_runtime.compare(truth, pred, classes, confidence, correspondence=links)
    raw, _ = segmentation_runtime.decision(row["score"], cutoff, dict(allowAutomaticPass=False))
    saved = dict(threshold=cutoff, photos=[dict(row, split="test", verdictAtThreshold=raw)])
    counted = localization_gate.counted_at(saved, cutoff)["photos"][0]
    decision = counted["verdictAtThreshold"]
    if outside and decision != "NG":
        decision = "REVIEW"
    regions = links["regions"]
    keep = [i for i, r in enumerate(regions) if r["confidence"] >= cutoff]
    matches = {j: links["matches"][i] for j, i in enumerate(keep) if i in links["matches"]}
    if len(matches) != sum(c["found"] for c in counted["perClass"].values()):
        raise ValueError("inconsistent region counts")
    # The same visible regions supply the pixels and the boxes. Preserve holes and low-scoring pixels
    # inside a retained region; the evaluator thresholds its peak rather than the individual pixels.
    visible = np.zeros(len(regions) + 1, dtype=bool)
    visible[np.asarray(keep, dtype=int) + 1] = True
    overlay = np.where(visible[links["componentIds"]], pred, 0)
    return _drawing(image, links["targets"], [regions[i] for i in keep], matches, decision,
                    mask=_png(Image.fromarray(truth)), predicted=_png(segmentation_runtime.overlay(overlay, classes)))


def measure(task, state, runtime, photo, data, mapping):
    region = state.get(inspection_region.KEY)
    with Image.open(BytesIO(data)) as opened:
        image = ImageOps.exif_transpose(opened).convert("RGB")
    if image.size != (photo["width"], photo["height"]):
        raise ValueError("photo size")
    if geometry.has_mask(region):
        image = geometry.mask_image(image, region)
    if task == "detection":
        cutoff = verdict.detection_threshold(runtime.meta, state.get("review_threshold"))
        predictions = runtime.predict(image)
        if localization_gate.limited_photos(dict(confidenceThreshold=cutoff,
                validationScores=[[False, None, runtime.overflow_score]])):
            raise ValueError("box limit")
        return boxes(image, photo, [dict(b, cls=mapping[b["cls"]]) for b in predictions], cutoff, region)
    pred, confidence = runtime.run(image)
    # A rename or different palette order must not change the identity of a missed component.
    original = [mapping[c] for c in runtime.meta["classes"][1:]]
    classes = ["background", *sorted(original)]
    if original != classes[1:]:
        pred = np.array([0, *(classes.index(c) for c in original)], np.uint8)[pred]
    return areas(image, photo, pred, confidence, classes, store.review_threshold(state), region)
