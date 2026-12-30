"""Shared by the isolated trainer and backend ONNX inference."""

import hashlib
import json
from pathlib import Path
import re

import numpy as np
from PIL import Image


def windows(size, tile, overlap=None):
    if overlap is not None:
        if __package__:
            from .inspection_tiles import windows as overlapping
        else:
            from inspection_tiles import windows as overlapping
        yield from overlapping(size, tile, overlap)
        return
    w, h = size
    if not tile:
        yield (0, 0, w, h)
        return
    for y in range(0, h, tile):
        for x in range(0, w, tile):
            yield (x, y, min(w, x + tile), min(h, y + tile))


def tile_geometry(recipe, size):
    tile = recipe["tileSize"]
    overlap = recipe.get("tileOverlap")
    if recipe.get("autoTile") and tile:
        from math import ceil
        # Keep every pixel within the same 64-window limit as manual tiling.
        def count(length):
            return 1 + ceil(max(0, length - tile) / (tile - overlap))
        while count(size[0]) * count(size[1]) > 64:
            tile *= 2
            overlap = tile // 4
    return tile, overlap


class MissingInput(ValueError):
    """A picture or a mask that the list of a training input names is not in that input's folder."""


def read_samples(folder):
    """The rows and the classes of a segmentation training input, each file taken by its name inside ``folder``.

    An input stays as it was written when the server moves, and earlier versions wrote full paths into its rows. The
    front part of such a path is a place, never a proof: at that place another server may keep other pictures under the
    same names."""
    folder = Path(folder)
    samples = json.loads((folder / "samples.json").read_text(encoding="utf-8"))
    rows = []
    for image, mask, *rest in samples["rows"]:
        files = [folder / re.split(r"[\\/]", name)[-1] for name in (image, mask)]
        for file in files:
            if file.is_symlink() or not file.is_file():
                raise MissingInput(f"학습 입력 폴더에 사진 파일이 없어 학습을 시작하지 않았습니다: {file.name}")
        rows.append([*map(str, files), *rest])
    return dict(samples, rows=rows)


def measure(rows):
    """Measure thin components at candidate full-frame resolutions on training masks only."""
    from scipy.ndimage import find_objects, label

    widths = []
    for _, path, split, *_ in rows:
        if split != "train":
            continue
        with Image.open(path) as im:
            mask = np.asarray(im)
            for value in np.unique(mask):
                if value:
                    for y, x in find_objects(label(mask == value)[0]):
                        widths.append(
                            min(
                                (x.stop - x.start) / im.width,
                                (y.stop - y.start) / im.height,
                            )
                        )
    if not widths:
        raise ValueError("학습 마스크에 결함 픽셀이 없습니다.")
    lower = float(np.percentile(widths, 10))
    size = 256 if lower * 256 >= 4 else 512
    return dict(
        input_size=size,
        tileSize=size if lower * size < 4 else 0,
        shortEdgeP10At256=lower * 256,
        shortEdgeP10At512=lower * 512,
    )


def components(mask, classes, confidence=None, *, fingerprint=False):
    from scipy import ndimage

    labels = np.zeros(mask.shape, np.int32)
    rows = []
    for index, cls in enumerate(classes[1:], 1):
        ids, n = ndimage.label(mask == index, structure=np.ones((3, 3)))
        if not n:
            continue
        offset = len(rows)
        active = ids > 0
        labels[active] = ids[active] + offset
        areas = np.bincount(ids.ravel())
        peaks = (
            ndimage.maximum(confidence, ids, np.arange(1, n + 1))
            if confidence is not None
            else None
        )
        for i, (y, x) in enumerate(ndimage.find_objects(ids), 1):
            region = dict(
                cls=cls,
                x=x.start,
                y=y.start,
                w=x.stop - x.start,
                h=y.stop - y.start,
                area=int(areas[i]),
            )
            if peaks is not None:
                region["confidence"] = float(peaks[i - 1])
                if fingerprint:
                    area = ids[y, x] == i
                    region["geometryScoreHash"] = hashlib.sha256(
                        area.tobytes() + confidence[y, x][area].tobytes()
                    ).hexdigest()
            rows.append(region)
    return labels, rows


def run_mask(session, meta, im, *, background_cutoff=None):
    size = tuple(meta["input_size"])
    mask = np.zeros((im.height, im.width), np.uint8)
    confidence = np.zeros(mask.shape, np.float32)
    tile_size, overlap = tile_geometry(meta, im.size)
    priority = np.full(mask.shape, -1, np.int16) if overlap is not None else None
    for box in windows(im.size, tile_size, overlap):
        tile = im.crop(box).convert("RGB").resize(size, Image.Resampling.BILINEAR)
        arr = np.asarray(tile, dtype=np.float32) / 255
        arr = (arr - np.float32(meta["mean"])) / np.float32(meta["std"])
        probabilities = session.run(
            None, {session.get_inputs()[0].name: arr.transpose(2, 0, 1)[None]}
        )[0][0]
        if not np.isfinite(probabilities).all():
            raise ValueError("Invalid segmentation probabilities")
        x, y, r, b = box
        shape = (r - x, b - y)
        if background_cutoff is not None:
            # Diagnostic decoder: compare the strongest foreground class with a fixed floor.
            probabilities[0] = background_cutoff
        labels = Image.fromarray(
            probabilities.argmax(0).astype(np.uint8)
        ).resize(shape, Image.Resampling.NEAREST)
        scores = Image.fromarray(probabilities.max(0)).resize(
            shape, Image.Resampling.NEAREST
        )
        if priority is None:
            mask[y:b, x:r] = labels
            confidence[y:b, x:r] = scores
        else:
            # Use the view with most context at each seam.
            yy, xx = np.ogrid[:b-y, :r-x]
            distance = np.minimum(np.minimum(xx, r-x-1-xx), np.minimum(yy, b-y-1-yy))
            region = priority[y:b, x:r]
            select = distance > region
            np.copyto(region, distance, where=select, casting="unsafe")
            np.copyto(mask[y:b, x:r], np.asarray(labels), where=select)
            np.copyto(confidence[y:b, x:r], np.asarray(scores), where=select)
    return mask, confidence
