"""Synthetic photos whose defect position is known, for checking where a classifier's map points."""
import numpy as np
from PIL import Image, ImageDraw, ImageFilter


def photo(rng, size, defect, marker=False, radius=None):
    """A textured part photo. ``defect`` puts a dark spot at a random place; ``marker`` a bright corner tab.

    Returns the image and the defect's bounding box in pixels (or None).
    """
    low = rng.normal(0, 1, (8, 8))
    base = np.asarray(Image.fromarray(np.uint8(np.clip(128 + 18 * low, 0, 255))).resize(
        (size, size), Image.Resampling.BICUBIC), dtype=np.float32)
    texture = base + rng.normal(0, 6, (size, size))
    image = Image.fromarray(np.uint8(np.clip(texture, 0, 255))).convert("RGB")
    draw = ImageDraw.Draw(image)
    box = None
    if defect:
        r = radius or max(3, size // 14)
        x = int(rng.integers(r + size // 16, size - r - size // 16))
        y = int(rng.integers(r + size // 16, size - r - size // 16))
        tone = int(rng.integers(20, 50))
        draw.ellipse((x - r, y - r, x + r, y + r), fill=(tone, tone, tone + 10))
        box = (x - r, y - r, x + r, y + r)
    if marker:
        draw.rectangle(marker_box(size), fill=(235, 235, 235))
    return image.filter(ImageFilter.GaussianBlur(.6)), box


def marker_box(size):
    side = size // 8
    return (size - side - 2, 2, size - 3, side + 1)


def peak_hit(grid, box, size):
    """The pointing game (Zhang et al., 2016) with a tolerance of one map cell.

    The map points at the centre of its strongest cell (first maximum, without smoothing). It is a hit when that point lies inside the
    defect box enlarged by one cell on every side. Chance is the share of the photo covered by that enlarged box,
    the hit rate of a point placed at random.
    """
    rows, cols = grid.shape
    width, height = size
    cell_w, cell_h = width / cols, height / rows
    i, j = np.unravel_index(int(np.argmax(grid)), grid.shape)
    x, y = (j + .5) * cell_w, (i + .5) * cell_h
    x0, y0, x1, y1 = box
    x0, x1 = max(0., x0 - cell_w), min(float(width), x1 + cell_w)
    y0, y1 = max(0., y0 - cell_h), min(float(height), y1 + cell_h)
    return bool(x0 <= x <= x1 and y0 <= y <= y1), (x1 - x0) * (y1 - y0) / (width * height)
