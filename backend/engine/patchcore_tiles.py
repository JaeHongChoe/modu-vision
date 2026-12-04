"""Shared native-resolution tiling and score-map coordinates for fitting and judging."""

import numpy as np
from PIL import Image, ImageOps


def normalize(crop):
    data = (np.asarray(crop, dtype=np.float32) / 255 - np.float32([.485, .456, .406])) / np.float32([.229, .224, .225])
    return data.transpose(2, 0, 1)


def tiles(source, size, overlap, grayscale=False, *, sample_rng=None, mode="tile"):
    if mode not in ("tile", "whole", "combined"):
        raise ValueError("Unknown anomaly input mode")
    with Image.open(source) as opened:
        image = ImageOps.exif_transpose(opened)
        if grayscale:
            image = image.convert("L")
        image = image.convert("RGB")
        if mode in ("whole", "combined"):
            width, height = image.size
            yield (0, 0, width, height, width, height), normalize(image.resize((size, size), Image.Resampling.BILINEAR))
            if mode == "whole":
                return
        rgb = np.asarray(image)
    height, width = rgb.shape[:2]

    def origins(length):
        last = max(0, length - size)
        return sorted({*range(0, last, size - overlap), last})

    ys, xs = origins(height), origins(width)
    if sample_rng is not None:
        ys, xs = [sample_rng.choice(ys)], [sample_rng.choice(xs)]
    for y in ys:
        for x in xs:
            crop = rgb[y : y + size, x : x + size]
            h, w = crop.shape[:2]
            crop = np.pad(crop, ((0, size - h), (0, size - w), (0, 0)), mode="edge")
            yield (x, y, w, h, width, height), normalize(crop)


def score_map(source, config, forward):
    result = None
    mode = config.get("inputMode", "tile")
    for index, ((x, y, w, h, width, height), tile) in enumerate(tiles(
        source, config["tileSize"], config["overlap"], config.get("grayscale", False), mode=mode
    )):
        if result is None:
            result = np.zeros((height, width), np.float32)
        grid = forward(tile[None])[0, 0]
        if not np.isfinite(grid).all():
            raise ValueError("Non-finite anomaly map")
        if index == 0 and mode in ("whole", "combined"):
            patch = np.asarray(Image.fromarray(grid.astype(np.float32)).resize((w, h), Image.Resampling.BILINEAR))
        else:
            patch = grid[:h, :w]
        dest = result[y : y + h, x : x + w]
        np.maximum(dest, patch, out=dest)
    if not np.isfinite(result).all():
        raise ValueError("Non-finite anomaly map")
    return result / (1 + result)
