"""Inspection region rules shared by the server and the exported model package.

A region is drawn once per project in photo coordinates normalised to 0..1 on the upright photo
(after the EXIF rotation). It has inspection areas (empty means the whole photo), exclusion areas,
and one handling for everything outside the inspection areas. Each place outside the inspection
areas is handled in one of two ways:

``review``  the model still sees the pixels; a finding that lies only there sends the photo to a
            person (REVIEW) instead of failing or passing it. This is the default: a defect outside
            the region is never silently ignored.
``mask``    the pixels are painted a fixed neutral grey before the model sees them, in training,
            evaluation, inspection, line requests and the package alike. The model cannot report a
            defect there; this needs a written reason when the region is saved.

This module depends only on numpy and Pillow so that ``predict.py`` in a package can import it.
"""
import hashlib
import json
from io import BytesIO

import numpy as np
from PIL import Image, ImageDraw, ImageOps

VERSION = 1
FILL = (128, 128, 128)
INSPECT, REVIEW, MASK = 0, 1, 2
HANDLING = ("review", "mask")
MAX_SHAPES = 16
MAX_POINTS = 64
OUTSIDE_REASON = "outside_inspection_region"


def _point(value):
    if (not isinstance(value, (list, tuple)) or len(value) != 2
            or any(type(n) not in (int, float) or n != n or not 0 <= n <= 1 for n in value)):
        raise ValueError("Region points are [x, y] pairs from 0 to 1")
    return [round(float(value[0]), 6), round(float(value[1]), 6)]


def _shape(value, *, exclusion):
    if not isinstance(value, dict):
        raise ValueError("Region shape must be an object")
    kind = value.get("kind")
    points = [_point(p) for p in value.get("points") or []]
    if kind == "rect":
        if len(points) != 2:
            raise ValueError("A rectangle has two corner points")
        (x1, y1), (x2, y2) = points
        points = [[min(x1, x2), min(y1, y2)], [max(x1, x2), max(y1, y2)]]
        if points[1][0] - points[0][0] <= 0 or points[1][1] - points[0][1] <= 0:
            raise ValueError("A rectangle needs width and height")
    elif kind == "polygon":
        if not 3 <= len(points) <= MAX_POINTS:
            raise ValueError(f"A polygon has 3 to {MAX_POINTS} points")
    else:
        raise ValueError("Region shapes are rect or polygon")
    shape = {"kind": kind, "points": points}
    if exclusion:
        handling = value.get("handling", "review")
        if handling not in HANDLING:
            raise ValueError("Exclusion handling is review or mask")
        shape["handling"] = handling
    return shape


def canonical(region):
    """The geometry and handling that decide verdicts. Names and reasons are not part of it."""
    region = region or {}
    include = region.get("include") or []
    exclude = region.get("exclude") or []
    if len(include) > MAX_SHAPES or len(exclude) > MAX_SHAPES:
        raise ValueError(f"At most {MAX_SHAPES} shapes of each kind")
    outside = region.get("outside", "review")
    if outside not in HANDLING:
        raise ValueError("Outside handling is review or mask")
    return {"version": VERSION,
            "include": [_shape(s, exclusion=False) for s in include],
            "outside": outside if include else "review",
            "exclude": [_shape(s, exclusion=True) for s in exclude]}


def digest(region):
    data = json.dumps(canonical(region), sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(data).hexdigest()


WHOLE_PHOTO = digest(None)


def is_whole(region):
    rule = canonical(region)
    return not rule["include"] and not rule["exclude"]


def has_mask(region):
    rule = canonical(region)
    return (bool(rule["include"]) and rule["outside"] == "mask") or any(
        s["handling"] == "mask" for s in rule["exclude"])


def _pixels(shape, width, height):
    points = [(x * width, y * height) for x, y in shape["points"]]
    if shape["kind"] == "rect":
        (x1, y1), (x2, y2) = points
        points = [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]
    return points


def raster(region, width, height):
    """One code per pixel: 0 inspected, 1 sent to review, 2 masked."""
    rule = canonical(region)
    outside = MASK if rule["outside"] == "mask" else REVIEW
    canvas = Image.new("L", (int(width), int(height)), outside if rule["include"] else INSPECT)
    draw = ImageDraw.Draw(canvas)
    for shape in rule["include"]:
        draw.polygon(_pixels(shape, width, height), fill=INSPECT)
    # Review wins over mask where exclusions overlap: the model keeps seeing those pixels.
    for handling in ("mask", "review"):
        for shape in rule["exclude"]:
            if shape["handling"] == handling:
                draw.polygon(_pixels(shape, width, height), fill=MASK if handling == "mask" else REVIEW)
    return np.asarray(canvas)


def mask_rgb(rgb, region):
    """Paint masked pixels neutral grey. Other pixels are untouched."""
    if not has_mask(region):
        return rgb
    rgb = np.asarray(rgb)
    codes = raster(region, rgb.shape[1], rgb.shape[0])
    out = rgb.copy()
    out[codes == MASK] = FILL
    return out


def mask_image(image, region):
    """An upright RGB PIL image with masked pixels painted grey."""
    if not has_mask(region):
        return image
    return Image.fromarray(mask_rgb(np.asarray(image.convert("RGB")), region))


def masked_bytes(data, region):
    """Photo bytes as the model sees them: upright, masked, lossless PNG. Unchanged without a mask."""
    if not has_mask(region):
        return data
    with Image.open(BytesIO(data)) as opened:
        image = ImageOps.exif_transpose(opened).convert("RGB")
    out = BytesIO()
    mask_image(image, region).save(out, format="PNG")
    return out.getvalue()


def _inside(codes, finding, sx, sy):
    try:
        x, y, w, h = (float(finding[k]) for k in ("x", "y", "w", "h"))
    except (KeyError, TypeError, ValueError):
        return True  # Without a position the finding cannot be placed outside.
    height, width = codes.shape
    x1 = max(0, min(width - 1, int(np.floor(x * sx))))
    y1 = max(0, min(height - 1, int(np.floor(y * sy))))
    x2 = max(x1 + 1, min(width, int(np.ceil((x + max(w, 0)) * sx))))
    y2 = max(y1 + 1, min(height, int(np.ceil((y + max(h, 0)) * sy))))
    # Any inspected pixel under the finding keeps it inside: partly inside counts as inside.
    return bool((codes[y1:y2, x1:x2] == INSPECT).any())


def anomaly_regions(scores, threshold):
    """Connected areas at or above the threshold, as the server's anomaly overlay finds them."""
    mask = (np.asarray(scores) >= threshold).astype("uint8")
    try:
        import cv2
    except ImportError:
        ys, xs = np.nonzero(mask)
        # Without OpenCV one box around every flagged pixel: it can only keep a failure inside.
        return [] if not len(xs) else [dict(x=int(xs.min()), y=int(ys.min()), w=int(xs.max() - xs.min() + 1),
                                            h=int(ys.max() - ys.min() + 1), pixels=int(len(xs)))]
    _, _, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    return [dict(x=int(x), y=int(y), w=int(w), h=int(h), pixels=int(n)) for x, y, w, h, n in stats[1:]]


def findings(result):
    return result.get("boxes") or result.get("regions") or result.get("candidates") or []


def apply(result, region, *, revision=None):
    """Apply the region to one model result in place and return it.

    A result that fails only because of findings outside the inspection areas becomes REVIEW with
    ``outside_inspection_region``. Nothing is ever turned into a pass.
    """
    rule = canonical(region)
    if not rule["include"] and not rule["exclude"]:
        return result
    items = findings(result)
    width, height = result.get("width"), result.get("height")
    outside = []
    if items and width and height:
        scale = 1.0
        long_side = max(width, height)
        if long_side > 2048:
            scale = 2048 / long_side  # A coarser grid is enough to place findings.
        grid_w, grid_h = max(1, round(width * scale)), max(1, round(height * scale))
        codes = raster(rule, grid_w, grid_h)
        outside = [i for i, item in enumerate(items) if not _inside(codes, item, grid_w / width, grid_h / height)]
    threshold = result.get("threshold")

    def decisive(item):
        confidence = item.get("confidence")
        return threshold is None or confidence is None or confidence >= threshold

    failing = [i for i, item in enumerate(items) if decisive(item)]
    result["inspectionRegion"] = dict(digest=digest(rule), revision=revision,
                                      outsideFindings=outside, insideFindings=len(items) - len(outside))
    if result.get("verdict") == "NG" and failing and all(i in outside for i in failing):
        result.update(verdict="REVIEW", reason=OUTSIDE_REASON, heldModelGood=False)
    return result
