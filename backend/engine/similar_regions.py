"""Find regions that look like a labelled example, and turn a box into an outline.

No model weights: normalised cross-correlation (OpenCV ``matchTemplate``) over a small set of scales and,
optionally, quarter turns; GrabCut for the outline when no segmentation engine is installed. The results are
drafts for a person to accept, never labels.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence

import cv2
import numpy as np
from PIL import Image, ImageOps

# Templates are matched at a resolution where their shorter side is about this many pixels (never enlarged).
WORK_SIDE = 28
# The search photo is never reduced below the factor that keeps a 6 px template detail.
MIN_FACTOR = 1 / 16
SCALES_SAME_PHOTO = (1.0,)
SCALES_OTHER_PHOTO = (0.85, 1.0, 1.18)
SENSITIVITY = {"high": 0.55, "normal": 0.68, "low": 0.8}
MAX_RESULTS = 60
FLAT_STD = 4.0
MAX_PIXELS = 65_000_000


class FlatTemplate(ValueError):
    """The example has no texture to match (a uniform patch matches everywhere)."""


@dataclass(frozen=True)
class Example:
    """A labelled region: its pixels (grey) and, for areas, its outline mask in the same crop."""

    patch: np.ndarray
    mask: np.ndarray | None = None


@dataclass(frozen=True)
class Match:
    x: int
    y: int
    w: int
    h: int
    score: float
    turns: int
    scale: float
    example: int


def load_grey(path) -> np.ndarray:
    """The photo as the product shows it (EXIF orientation applied), 8-bit grey."""
    with Image.open(path) as raw:
        if raw.width * raw.height > MAX_PIXELS:
            raise ValueError("사진 크기 제한을 초과했습니다.")
        image = ImageOps.exif_transpose(raw)
        return np.asarray(image.convert("L"))


def load_rgb(path) -> np.ndarray:
    with Image.open(path) as raw:
        if raw.width * raw.height > MAX_PIXELS:
            raise ValueError("사진 크기 제한을 초과했습니다.")
        return np.asarray(ImageOps.exif_transpose(raw).convert("RGB"))


def example_from(grey: np.ndarray, box: Sequence[int], mask: np.ndarray | None = None) -> Example:
    x, y, w, h = (int(v) for v in box)
    patch = grey[y : y + h, x : x + w]
    if patch.size == 0 or min(patch.shape) < 3:
        raise FlatTemplate("영역이 너무 작습니다.")
    if float(patch.std()) < FLAT_STD:
        raise FlatTemplate("무늬가 없는 영역입니다.")
    crop = None if mask is None else mask[y : y + h, x : x + w].astype(bool)
    return Example(np.ascontiguousarray(patch), crop)


def _iou(a, b) -> float:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    ix = max(0, min(ax + aw, bx + bw) - max(ax, bx))
    iy = max(0, min(ay + ah, by + bh) - max(ay, by))
    inter = ix * iy
    union = aw * ah + bw * bh - inter
    return inter / union if union else 0.0


def _covered(a, b) -> float:
    """Share of box a inside box b."""
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    ix = max(0, min(ax + aw, bx + bw) - max(ax, bx))
    iy = max(0, min(ay + ah, by + bh) - max(ay, by))
    return ix * iy / (aw * ah) if aw * ah else 0.0


def _peaks(response: np.ndarray, threshold: float, size: tuple[int, int], limit: int):
    """Local maxima above the threshold, at least half a template apart."""
    kw = max(3, (size[0] // 2) | 1)
    kh = max(3, (size[1] // 2) | 1)
    dilated = cv2.dilate(response, cv2.getStructuringElement(cv2.MORPH_RECT, (kw, kh)))
    ys, xs = np.nonzero((response >= threshold) & (response >= dilated - 1e-6))
    if len(xs) > limit:
        order = np.argsort(response[ys, xs])[::-1][:limit]
        ys, xs = ys[order], xs[order]
    return [(int(x), int(y), float(response[y, x])) for y, x in zip(ys, xs)]


def find_similar(
    grey: np.ndarray,
    examples: Sequence[Example],
    *,
    sensitivity: str = "normal",
    turns: bool = False,
    same_photo: bool = False,
    exclude: Iterable[Sequence[float]] = (),
    limit: int = MAX_RESULTS,
) -> list[Match]:
    """Regions of ``grey`` that correlate with any example, strongest first, without overlaps.

    ``exclude`` boxes (already labelled, or the example itself) are skipped when a match lies mostly inside one.
    """
    threshold = SENSITIVITY[sensitivity]
    scales = SCALES_SAME_PHOTO if same_photo else SCALES_OTHER_PHOTO
    height, width = grey.shape
    candidates: list[Match] = []
    for index, example in enumerate(examples):
        short = min(example.patch.shape)
        factor = max(MIN_FACTOR, min(1.0, WORK_SIDE / short))
        small = (
            grey
            if factor == 1.0
            else cv2.resize(grey, (max(1, round(width * factor)), max(1, round(height * factor))), interpolation=cv2.INTER_AREA)
        )
        for quarter in range(4 if turns else 1):
            rotated = np.rot90(example.patch, -quarter) if quarter else example.patch
            for scale in scales:
                k = factor * scale
                tw = max(3, round(rotated.shape[1] * k))
                th = max(3, round(rotated.shape[0] * k))
                if tw >= small.shape[1] or th >= small.shape[0]:
                    continue
                template = cv2.resize(rotated, (tw, th), interpolation=cv2.INTER_AREA)
                if float(template.std()) < FLAT_STD / 2:
                    continue
                response = cv2.matchTemplate(small, template, cv2.TM_CCOEFF_NORMED)
                np.nan_to_num(response, copy=False)
                for px, py, score in _peaks(response, threshold, (tw, th), limit * 8):
                    x = round(px / factor)
                    y = round(py / factor)
                    w = min(width - x, round(tw / factor))
                    h = min(height - y, round(th / factor))
                    if w > 0 and h > 0:
                        candidates.append(Match(x, y, w, h, score, quarter, scale, index))
    candidates.sort(key=lambda m: m.score, reverse=True)
    blocked = [tuple(b) for b in exclude]
    kept: list[Match] = []
    for match in candidates:
        box = (match.x, match.y, match.w, match.h)
        if any(_covered(box, b) >= 0.5 or _iou(box, b) >= 0.3 for b in blocked):
            continue
        if any(_iou(box, (k.x, k.y, k.w, k.h)) >= 0.3 for k in kept):
            continue
        kept.append(match)
        if len(kept) >= limit:
            break
    return kept


def placed_mask(example: Example, match: Match) -> np.ndarray | None:
    """The example's outline moved onto a match (same turn and size as the match)."""
    if example.mask is None:
        return None
    mask = np.rot90(example.mask, -match.turns) if match.turns else example.mask
    resized = cv2.resize(mask.astype(np.uint8), (match.w, match.h), interpolation=cv2.INTER_NEAREST)
    return resized.astype(bool)


def outline(mask: np.ndarray, offset: tuple[int, int] = (0, 0)) -> list[list[tuple[float, float]]]:
    """Outer outlines of a binary mask as polygons in photo pixels (at least three points each)."""
    contours, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    polygons = []
    for contour in contours:
        approx = cv2.approxPolyDP(contour, 1.0, True).reshape(-1, 2)
        if len(approx) < 3:
            x, y, w, h = cv2.boundingRect(contour)
            approx = np.array([[x, y], [x + w, y], [x + w, y + h], [x, y + h]])
        polygons.append([(float(px + offset[0]), float(py + offset[1])) for px, py in approx])
    return polygons


def grabcut_outline(rgb: np.ndarray, box: Sequence[int], iterations: int = 4) -> np.ndarray:
    """Foreground of ``box`` by GrabCut (OpenCV), as a mask of the box size; the whole box when it fails."""
    x, y, w, h = (int(v) for v in box)
    height, width = rgb.shape[:2]
    margin = max(4, round(0.15 * max(w, h)))
    left, top = max(0, x - margin), max(0, y - margin)
    right, bottom = min(width, x + w + margin), min(height, y + h + margin)
    crop = np.ascontiguousarray(rgb[top:bottom, left:right, ::-1])
    rect = (x - left, y - top, w, h)
    fallback = np.ones((h, w), bool)
    if w < 4 or h < 4 or crop.shape[0] < 8 or crop.shape[1] < 8:
        return fallback
    mask = np.zeros(crop.shape[:2], np.uint8)
    bgd = np.zeros((1, 65), np.float64)
    fgd = np.zeros((1, 65), np.float64)
    try:
        cv2.grabCut(crop, mask, rect, bgd, fgd, iterations, cv2.GC_INIT_WITH_RECT)
    except cv2.error:
        return fallback
    fg = np.isin(mask, (cv2.GC_FGD, cv2.GC_PR_FGD))[rect[1] : rect[1] + h, rect[0] : rect[0] + w]
    count, labels, stats, _ = cv2.connectedComponentsWithStats(fg.astype(np.uint8), 8)
    if count <= 1:
        return fallback
    largest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    area = int(stats[largest, cv2.CC_STAT_AREA])
    # Too small to be the object in the box (GrabCut lost it): keep the box, the person corrects it.
    if area < 0.08 * w * h:
        return fallback
    return labels == largest
