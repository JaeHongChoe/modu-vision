"""Native-resolution dense ONNX maps and connected inspection candidates."""

import base64
import hashlib
from io import BytesIO
from itertools import batched
import numpy as np
from PIL import Image, ImageOps
from scipy import ndimage

MEAN = np.array([0.485, 0.456, 0.406], np.float32)
STD = np.array([0.229, 0.224, 0.225], np.float32)


def photo(path):
    with Image.open(path) as im:
        return np.asarray(ImageOps.exif_transpose(im).convert("RGB"))


def origins(length, size, stride):
    end = max(0, length - size)
    return [*range(0, end, stride), end]


def crop(rgb, x, y, size):
    a = rgb[y : y + size, x : x + size]
    if a.shape[:2] != (size, size):
        a = np.pad(
            a, ((0, size - a.shape[0]), (0, size - a.shape[1]), (0, 0)), mode="edge"
        )
    return a


def normalize(a):
    return ((a.astype(np.float32) / 255 - MEAN) / STD).transpose(0, 3, 1, 2)


def topk(values, k):
    flat = values.reshape(-1)
    k = min(k, len(flat))
    return float(np.partition(flat, -k)[-k:].mean())


def scan(rgb, meta, forward):
    h, w = rgb.shape[:2]
    size, stride, cell = (meta[k] for k in ("patchSize", "stride", "cellSize"))
    ys, xs = origins(h, size, stride), origins(w, size, stride)
    scores = np.full(((h + cell - 1) // cell, (w + cell - 1) // cell), -1, np.float32)
    tiles = []
    for batch in batched(((x, y) for y in ys for x in xs), 16):
        values = np.asarray(
            forward(normalize(np.stack([crop(rgb, x, y, size) for x, y in batch])))
        )
        if (
            values.ndim != 4
            or values.shape[:2] != (len(batch), 1)
            or not np.isfinite(values).all()
            or values.min() < 0
            or values.max() > 1
        ):
            raise ValueError("Invalid dense output")
        for (x, y), m in zip(batch, values[:, 0]):
            # Sample each global cell at its visible centre using the tile-local grid.
            x0, x1 = x // cell, min(scores.shape[1], (x + size + cell - 1) // cell)
            y0, y1 = y // cell, min(scores.shape[0], (y + size + cell - 1) // cell)
            xc = np.minimum(np.arange(x0, x1) * cell + cell // 2, w - 1) - x
            yc = np.minimum(np.arange(y0, y1) * cell + cell // 2, h - 1) - y
            okx = (xc >= 0) & (xc < size)
            oky = (yc >= 0) & (yc < size)
            ix = np.where(okx)[0]
            iy = np.where(oky)[0]
            if not len(ix) or not len(iy):
                continue
            block = m[np.ix_(yc[iy] * m.shape[0] // size, xc[ix] * m.shape[1] // size)]
            dest = scores[y0 + iy[0] : y0 + iy[-1] + 1, x0 + ix[0] : x0 + ix[-1] + 1]
            np.maximum(dest, block, out=dest)
            tiles.append([x, y, min(size, w - x), min(size, h - y), topk(block, 3)])
    if np.any(scores < 0):
        raise ValueError("Incomplete coverage")
    return scores, tiles, topk(scores, 3)


def components(scores, threshold, cell, width, height):
    ids, n = ndimage.label(scores >= threshold, np.ones((3, 3)))
    out = []
    for i, (ys, xs) in enumerate(ndimage.find_objects(ids), 1):
        mask = ids[ys, xs] == i
        x, y = xs.start * cell, ys.start * cell
        w, h = min(width, xs.stop * cell) - x, min(height, ys.stop * cell) - y
        widths = np.minimum(cell, w - np.arange(mask.shape[1]) * cell)
        heights = np.minimum(cell, h - np.arange(mask.shape[0]) * cell)
        out.append(
            dict(
                x=x,
                y=y,
                width=w,
                height=h,
                area=int(heights @ mask @ widths),
                geometryScoreHash=hashlib.sha256(mask.tobytes() + scores[ys, xs][mask].tobytes()).hexdigest(),
                peakScore=float(scores[ys, xs][mask].max()),
            )
        )
    return out, ids


def tint(image, grid, width, height, cell):
    alpha = grid.transform(
        image.size,
        Image.Transform.EXTENT,
        (0, 0, width / cell, height / cell),
        Image.Resampling.NEAREST,
    )
    image.paste((255, 40, 0), mask=alpha.point(lambda s: s * 0.55))


def inspect_dense(source, meta, forward, overlay):
    rgb = photo(source)
    h, w = rgb.shape[:2]
    scores, tiles, peak = scan(rgb, meta, forward)
    threshold = meta["threshold"]
    hits, _ = components(scores, threshold, meta["cellSize"], w, h)
    decision = peak >= threshold
    result = dict(
        width=w,
        height=h,
        score=peak,
        scoreMap=tiles,
        candidates=hits,
        threshold=threshold,
        verdict="NG" if decision else "REVIEW",
        verdictAtThreshold="NG" if decision else "OK",
        reason=None if decision else "automatic_pass_suspended",
    )
    grid = Image.fromarray((scores * 255).round().astype("uint8"))
    buf = BytesIO()
    grid.save(buf, "PNG")
    result["denseScoreMap"] = dict(
        cellSize=meta["cellSize"], png=base64.b64encode(buf.getvalue()).decode()
    )
    if meta["task"] == "classification":
        (normal,) = meta["normalClasses"]
        (defect,) = [c for c in meta["classes"] if c != normal]
        result.update(
            prediction=defect if decision else normal,
            confidence=peak if decision else 1 - peak,
        )
    result["regions" if meta["task"] == "segmentation" else "boxes"] = [
        dict(
            cls="defect",
            x=b["x"],
            y=b["y"],
            w=b["width"],
            h=b["height"],
            confidence=b["peakScore"],
            area=b["area"],
        )
        for b in hits
    ]
    if overlay:
        thumb = Image.fromarray(rgb)
        thumb.thumbnail((768, 768))
        tint(thumb, grid, w, h, meta["cellSize"])
        buf = BytesIO()
        thumb.save(buf, "JPEG")
        result["heatmapOverlay"] = (
            "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
        )
        if meta["task"] == "segmentation":
            result["overlayUrl"] = result["heatmapOverlay"]
    return result
