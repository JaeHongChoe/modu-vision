"""Camera pixels to an RGB JPEG the inspection server reads.

Mono8/10/12/16 keep their grey values (scaled to 8 bits with rounding). Bayer 8, 10 and 12
in all four arrangements are demosaiced bilinearly. 10, 12 and 16 bit formats are the
unpacked GenICam layouts: one little-endian 16-bit container per pixel, value in the low
bits. A sample above the format's depth means the camera sends a different layout (for
example a packed format), so the frame is refused rather than guessed.
"""
from __future__ import annotations

from io import BytesIO

import numpy as np

BAYER = {"RG": "RGGB", "GR": "GRBG", "GB": "GBRG", "BG": "BGGR"}
FORMATS = {"Mono8": ("mono", 8), "Mono10": ("mono", 10), "Mono12": ("mono", 12), "Mono16": ("mono", 16),
           "RGB8": ("rgb", 8), "BGR8": ("bgr", 8)}
for _code, _pattern in BAYER.items():
    for _bits in (8, 10, 12, 16):
        FORMATS[f"Bayer{_code}{_bits}"] = (_pattern, _bits)


def _samples(data, width, height, bits, channels=1):
    count = width * height * channels
    if isinstance(data, np.ndarray):
        array = data.reshape(-1)
        if bits == 8 and array.dtype != np.uint8:
            raise ValueError("8-bit format with a wider sample type")
    else:
        array = np.frombuffer(data, dtype=np.uint8 if bits == 8 else "<u2")
    if array.size != count:
        raise ValueError(f"expected {count} samples, got {array.size}")
    if bits not in (8, 16) and int(array.max(initial=0)) >= 1 << bits:
        raise ValueError(f"sample above {bits} bits: the camera sends another pixel layout")
    return array.astype(np.uint32 if bits > 8 else np.uint8)


def _to8(array, bits):
    if bits == 8:
        return array.astype(np.uint8)
    top = (1 << bits) - 1
    return ((array.astype(np.uint64) * 255 + top // 2) // top).astype(np.uint8)


def _shift_sum(plane, offsets):
    padded = np.pad(plane, 1, mode="reflect")
    height, width = plane.shape
    total = np.zeros_like(plane)
    for dy, dx, weight in offsets:
        total += weight * padded[1 + dy:1 + dy + height, 1 + dx:1 + dx + width]
    return total


def demosaic(raw, pattern):
    """Bilinear demosaic of a 2-D mosaic. pattern names the top-left 2x2 cell, e.g. RGGB."""
    if pattern not in BAYER.values():
        raise ValueError("unknown Bayer pattern")
    height, width = raw.shape
    if height < 2 or width < 2:
        raise ValueError("image too small for a Bayer pattern")
    plane = raw.astype(np.float64)
    masks = {c: np.zeros((height, width), dtype=bool) for c in "RGB"}
    for index, colour in enumerate(pattern):
        masks[colour][index // 2::2, index % 2::2] = True
    cross = [(-1, 0, 1.0), (1, 0, 1.0), (0, -1, 1.0), (0, 1, 1.0), (0, 0, 4.0)]
    box = [(dy, dx, (2.0 if 0 in (dy, dx) else 1.0) * (2.0 if (dy, dx) == (0, 0) else 1.0))
           for dy in (-1, 0, 1) for dx in (-1, 0, 1)]
    out = np.empty((height, width, 3), dtype=np.float64)
    for channel, colour in enumerate("RGB"):
        sampled = np.where(masks[colour], plane, 0.0)
        weights = masks[colour].astype(np.float64)
        kernel = cross if colour == "G" else box
        estimate = _shift_sum(sampled, kernel) / np.maximum(_shift_sum(weights, kernel), 1e-9)
        out[..., channel] = np.where(masks[colour], plane, estimate)
    return out


def to_rgb(pixel_format, data, width, height):
    """HxWx3 uint8 array."""
    if pixel_format not in FORMATS:
        raise ValueError(f"unsupported pixel format {pixel_format}")
    kind, bits = FORMATS[pixel_format]
    if kind in ("rgb", "bgr"):
        array = _samples(data, width, height, bits, 3).reshape(height, width, 3)
        return array[..., ::-1].copy() if kind == "bgr" else array
    array = _samples(data, width, height, bits).reshape(height, width)
    if kind == "mono":
        grey = _to8(array, bits)
        return np.repeat(grey[..., None], 3, axis=2)
    rgb = demosaic(array, kind)
    top = (1 << bits) - 1
    return np.clip(np.rint(rgb * 255.0 / top), 0, 255).astype(np.uint8)


def to_jpeg(pixel_format, data, width, height, quality=95):
    from PIL import Image
    out = BytesIO()
    Image.fromarray(to_rgb(pixel_format, data, width, height), "RGB").save(out, format="JPEG", quality=quality)
    return out.getvalue()
