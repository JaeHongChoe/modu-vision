"""Rough time of an anomaly training and inspection from the photo size, shown before the training starts.

An anomaly model judges every photo as a grid of tiles (``tileSize`` squares, ``overlap`` pixels shared). A very large
photo is hundreds of tiles, and both the training and every later inspection pay for each one. The figures come from
measurements on the development server (a GPU shared with other work, so the range is wide); they are a warning, not a
promise. A real training reports its pace once it has run for a few photos (progress_estimate).
"""
from statistics import median

from pydantic import BaseModel

TILE = 256
OVERLAP = 32
# Seconds measured: training = FIXED + SECONDS_PER_TILE per tile of every training photo; inspection per photo.
TRAIN_FIXED = 60.0
TRAIN_SECONDS_PER_TILE = 0.02
INSPECT_FIXED = 1.5
INSPECT_SECONDS_PER_TILE = 0.08
LOW, HIGH = 0.5, 1.5
WARN_TILES = 200
WARN_TRAIN_SECONDS = 20 * 60
WARN_INSPECT_SECONDS = 10


class LargePhotoEstimate(BaseModel):
    photos: int
    medianWidth: int
    medianHeight: int
    tilesPerPhoto: int
    trainingSecondsLow: float
    trainingSecondsHigh: float
    inspectionSecondsPerPhotoLow: float
    inspectionSecondsPerPhotoHigh: float
    warning: str | None = None


def _origins(length, size, overlap):
    last = max(0, length - size)
    return len({*range(0, last, max(1, size - overlap)), last})


def tiles_per_photo(width, height, size=TILE, overlap=OVERLAP, mode=None):
    """Same arithmetic as patchcore_tiles.tiles and anomaly_input.input_policy."""
    if mode in (None, "auto"):
        mode = "combined" if max(width, height) / size > 8 else "whole"
    if mode == "whole":
        return 1
    grid = _origins(height, size, overlap) * _origins(width, size, overlap)
    return grid + (1 if mode == "combined" else 0)


def minutes(seconds):
    return f"{max(1, round(seconds / 60))}분"


def estimate(state, options=None):
    """None unless this is an anomaly project with sized training photos."""
    options = options or {}
    photos = [p for p in state["photos"].values() if p.get("label") and p.get("width") and p.get("height")]
    # An anomaly model learns from the good photos only.
    photos = [p for p in photos if p["label"].casefold() == "good"] or photos
    if not photos:
        return None
    size = options.get("tileSize") or TILE
    overlap = options.get("tileOverlap")
    overlap = OVERLAP if overlap is None else overlap
    width = int(median(p["width"] for p in photos))
    height = int(median(p["height"] for p in photos))
    # The mode follows the median reduction of the training photos, as the fit decides it.
    mode = options.get("inputMode")
    if mode in (None, "auto"):
        mode = "combined" if median(max(p["width"], p["height"]) for p in photos) / size > 8 else "whole"
    tiles = tiles_per_photo(width, height, size, overlap, mode)
    training = TRAIN_FIXED + TRAIN_SECONDS_PER_TILE * tiles * len(photos)
    inspect = INSPECT_FIXED + INSPECT_SECONDS_PER_TILE * tiles
    warning = None
    if tiles >= WARN_TILES or training >= WARN_TRAIN_SECONDS or inspect >= WARN_INSPECT_SECONDS:
        warning = (f"사진 한 장을 약 {tiles:,}개 조각으로 나누어 판정합니다. 학습은 {minutes(training * LOW)}에서 "
                   f"{minutes(training * HIGH)}, 이후 검사는 사진 한 장에 {inspect * LOW:.0f}초에서 {inspect * HIGH:.0f}초가 걸릴 수 있습니다. "
                   "서버가 다른 작업과 나누어 쓰이면 더 길어집니다. 사진을 줄여 다시 가져오면 시간이 크게 줄어듭니다.")
    return LargePhotoEstimate(
        photos=len(photos), medianWidth=width, medianHeight=height, tilesPerPhoto=tiles,
        trainingSecondsLow=round(training * LOW), trainingSecondsHigh=round(training * HIGH),
        inspectionSecondsPerPhotoLow=round(inspect * LOW, 1), inspectionSecondsPerPhotoHigh=round(inspect * HIGH, 1),
        warning=warning).model_dump()
