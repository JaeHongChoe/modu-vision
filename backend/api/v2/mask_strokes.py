"""Rasterize completed editor strokes exactly as web/src/domain/mask.ts does."""

import math
from functools import lru_cache
from itertools import pairwise

from PIL import Image, ImageDraw


@lru_cache(maxsize=16)
def _tip(diameter):
    # Even widths are centred between pixels. In doubled coordinates the
    # squared radius includes the quarter-pixel allowance of the editor.
    tip = Image.new("1", (diameter, diameter))
    draw = ImageDraw.Draw(tip)
    for y in range(diameter):
        dy = 2 * y - diameter + 1
        reach = math.isqrt(diameter**2 + 1 - dy**2)
        left = (diameter - reach) // 2
        draw.line((left, y, diameter - 1 - left, y), fill=1)
    return tip


def _centres(points, diameter):
    yield points[0]
    step = max(1, diameter / 4)
    for (x, y), (u, v) in pairwise(points):
        dx, dy = u - x, v - y
        steps = max(1, math.ceil(math.sqrt(dx**2 + dy**2) / step))
        # JS Math.round rounds a half towards positive infinity.
        for i in range(1, steps + 1):
            yield math.floor(x + dx * i / steps + 0.5), math.floor(y + dy * i / steps + 0.5)


def brush(mask, points, diameter, fill):
    tip = _tip(diameter)
    offset = diameter // 2
    for x, y in _centres(points, diameter):
        mask.paste(fill, (x - offset, y - offset, x - offset + diameter, y - offset + diameter), tip)


def polygon(draw, points, fill):
    # Intersect the edges with each row's pixel centres, then include the
    # one-pixel outline. Only visit edges that cross the current row.
    closed = [*points, points[0]]
    starts = {}
    for (x, y), (u, v) in pairwise(closed):
        if y != v:
            starts.setdefault(min(y, v), []).append((x, y, u, v))
    active = []
    for row in range(min(y for _, y in points), max(y for _, y in points)):
        active = [edge for edge in active if row < max(edge[1], edge[3])]
        active.extend(starts.get(row, ()))
        xs = sorted(math.floor(x + (row + 0.5 - y) * (u - x) / (v - y) + 0.5)
                    for x, y, u, v in active)
        for left, right in zip(xs[::2], xs[1::2]):
            draw.line((left, row, right, row), fill=fill)
    for x, y in _centres(closed, 1):
        draw.point((x, y), fill=fill)
