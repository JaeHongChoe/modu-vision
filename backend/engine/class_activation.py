"""GetiTune ReciproCAM rendered independently of the product verdict."""

import numpy as np
from PIL import Image, ImageOps


def class_map(maps, index, count):
    if maps.ndim != 4 or maps.shape[:2] != (1, count) or not 0 <= index < count:
        return None
    grid = maps[0, index]
    if not grid.size or not np.isfinite(grid).all():
        return None
    low, high = float(grid.min()), float(grid.max())
    if high <= low:
        return None
    return np.rint(255 * (grid.astype(np.float32) - low) / (high - low)).astype(np.uint8)


def camera_map(model, source, target=None):
    session = model.cam_session
    image = ImageOps.exif_transpose(source).convert("RGB")
    if model.enhancement is not None:
        image = model.enhancement(image)
    meta = model.metadata
    resized = image.resize(tuple(meta["input_size"]), Image.Resampling.BILINEAR)
    pixels = np.asarray(resized, dtype=np.float32) / 255
    pixels = (pixels - np.float32(meta["mean"])) / np.float32(meta["std"])
    logits, maps = session.run(
        ["logits", "saliency_map"],
        {session.get_inputs()[0].name: pixels.transpose(2, 0, 1)[None]},
    )
    classes = meta["classes"]
    index = classes.index(target) if target is not None else int(logits[0].argmax())
    return classes[index], class_map(maps, index, len(classes))


def tint(image, grid):
    opacity = Image.fromarray(np.asarray(grid, dtype=np.uint8)).resize(
        image.size, Image.Resampling.BILINEAR
    ).point(lambda value: round(value * 0.65))
    return Image.composite(Image.new("RGB", image.size, (255, 60, 12)), image, opacity)
