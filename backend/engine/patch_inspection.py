"""Native-coordinate patch scores, binary candidates and portable ONNX decoding."""

import base64
import hashlib
import struct
from io import BytesIO
from itertools import batched

import numpy as np
from PIL import Image, ImageDraw, ImageOps

if __package__:
    from .patchcore_tiles import tiles
else:
    from patchcore_tiles import tiles


def label_tile(rect, regions):
    """Intersect the tile with compact component masks or exact rectangles."""
    x, y, w, h = rect[:4]
    names = set()
    touched = False
    for name, (left, top, right, bottom), pixels, area in regions:
        x0, y0 = max(x, left), max(y, top)
        x1, y1 = min(x + w, right), min(y + h, bottom)
        if x0 >= x1 or y0 >= y1:
            continue
        overlap = (
            (x1 - x0) * (y1 - y0)
            if pixels is None
            else np.count_nonzero(pixels[y0 - top : y1 - top, x0 - left : x1 - left])
        )
        if overlap:
            touched = True
            if name is not None and overlap * 2 >= min(area, w * h):
                names.add(name)
    return sorted(names), touched


def candidates(records, threshold):
    # Group adjacent positive grid cells, measuring the union of their footprints.
    xs = sorted({r[0] for r in records})
    ys = sorted({r[1] for r in records})
    xi, yi = {x: i for i, x in enumerate(xs)}, {y: i for i, y in enumerate(ys)}
    cells = {
        (xi[x], yi[y]): (x, y, w, h, s) for x, y, w, h, s in records if s >= threshold
    }
    found = []
    while cells:
        coord, first = cells.popitem()
        todo, group = [coord], [first]
        while todo:
            i, j = todo.pop()
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    key = i + dx, j + dy
                    if key in cells:
                        group.append(cells.pop(key))
                        todo.append(key)
        left, top = min(r[0] for r in group), min(r[1] for r in group)
        right, bottom = (
            max(x + w for x, y, w, h, s in group),
            max(y + h for x, y, w, h, s in group),
        )
        footprint = Image.new("1", (right - left, bottom - top))
        draw = ImageDraw.Draw(footprint)
        for x, y, w, h, _ in group:
            draw.rectangle(
                (x - left, y - top, x + w - left - 1, y + h - top - 1), fill=1
            )
        found.append(
            dict(
                x=left,
                y=top,
                width=right - left,
                height=bottom - top,
                area=footprint.histogram()[1],
                geometryScoreHash=hashlib.sha256(b"".join(struct.pack(">4Id", *r) for r in sorted(group))).hexdigest(),
                peakScore=max(r[4] for r in group),
            )
        )
    return sorted(found, key=lambda r: -r["peakScore"])


def tint_heatmap(thumb, records, width, height):
    tint = Image.new("L", thumb.size)
    draw = ImageDraw.Draw(tint)
    for x, y, w, h, s in sorted(records, key=lambda r: r[4]):
        draw.rectangle(
            (
                x * thumb.width / width,
                y * thumb.height / height,
                (x + w) * thumb.width / width,
                (y + h) * thumb.height / height,
            ),
            fill=round(130 * s),
        )
    thumb.paste((255, 40, 0), mask=tint)


def inspect(source, meta, forward, overlay=True):
    size, stride = meta["patchSize"], meta["stride"]
    records = []
    try:
        if meta.get("cellSize"):
            if __package__:
                from .dense_patch import inspect_dense
            else:
                from dense_patch import inspect_dense
            return inspect_dense(source,meta,forward,overlay)
        for batch in batched(tiles(source, size, size - stride), 16):
            values = np.asarray(forward(np.stack([tile for _, tile in batch]))).reshape(
                -1
            )
            if len(values) != len(batch) or not np.all(
                np.isfinite(values) & (values >= 0) & (values <= 1)
            ):
                raise ValueError("Invalid tile scores")
            for (rect, _), score in zip(batch, values):
                width, height = rect[4:]
                records.append([*rect[:4], float(score)])
        peak = max(r[4] for r in records)
        hits = candidates(records, meta["threshold"])
        result = dict(
            width=width,
            height=height,
            score=peak,
            scoreMap=records,
            candidates=hits,
            verdict="NG" if hits else "REVIEW",
            reason=None if hits else "automatic_pass_suspended",
        )
        result["threshold"] = meta["threshold"]
        result["verdictAtThreshold"] = "NG" if hits else "OK"
        task = meta.get("task")
        if task == "classification":
            (normal,) = meta["normalClasses"]
            (defect,) = [name for name in meta["classes"] if name != normal]
            result.update(
                prediction=defect if hits else normal,
                confidence=peak if hits else 1 - peak,
            )
        geometry = [
            dict(
                cls="defect",
                x=b["x"],
                y=b["y"],
                w=b["width"],
                h=b["height"],
                area=b["area"],
                confidence=b["peakScore"],
            )
            for b in hits
        ]
        result["regions" if task == "segmentation" else "boxes"] = geometry
        if overlay:
            if hasattr(source, "seek"):
                source.seek(0)
            with Image.open(source) as opened:
                thumb = ImageOps.exif_transpose(opened).convert("RGB")
            thumb.thumbnail((768, 768))
            tint_heatmap(thumb, records, width, height)
            buf = BytesIO()
            thumb.save(buf, "JPEG")
            result["heatmapOverlay"] = (
                "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
            )
            if task == "segmentation":
                result["overlayUrl"] = result["heatmapOverlay"]
        return result
    except Exception:
        return dict(
            score=None,
            scoreMap=[],
            candidates=[],
            verdict="REVIEW",
            reason="processing_failed",
        )
