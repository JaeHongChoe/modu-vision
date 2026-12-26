"""Is this one photo like the photos the model was validated on? Pure functions, the same for every model type.

NOT CONNECTED YET (step 1 of docs/rebuild/photo-hold-design-2026-12-22.md): nothing in the product calls this module.

A photo is described by its brightness, contrast and sharpness (the drift watch's measures) and by the coarse layout
of a reduced picture: 8x8 mean colours and 8x8 cells of edge directions. Its score is the largest of three distances
to stored good photos, each in units of what those photos show among themselves. No weights are needed.

Two sets of good photos, and they must not share a photo. The comparison set alone fixes the scoring function: centre,
spread and scales. The threshold set fixes the threshold and nothing else; nobody may look at it to choose the model,
the preprocessing, the region or this method. Only then does ``rank`` say what it says.

What it cannot do is as important: it is no defect detector, and a model whose good photos all look different from
each other has no photo that looks unfamiliar. ``build`` measures that (``self_test``) and says so. Nor does it tell
two nearly alike part numbers apart, whatever the self test says.

``check`` answers whether anything here speaks against an automatic pass. It is silent only for a measured score at or
below the threshold of a sound basis that passed its self test. Whatever is missing, unknown or cannot be computed has
a reason of its own, and every reason means no automatic pass.
"""
import base64
import io
import json
import math
from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageFilter, ImageOps, ImageStat

from . import region_geometry

VERSION = 1
WORK = 512                # every photo is described from a copy with this long side
NEAREST = 3               # and fewer comparison photos than this are no comparison
SHARE_PERCENT = 1
MIN_THRESHOLD = 30        # photos needed to set the threshold
SELF_TEST_LIMIT = .5
"""The share of its own changed photos a model must recognise as unfamiliar. Chosen after seeing 26 products, so it is
not confirmed on new data. The measured counts are kept with the model (``Basis.self_test``): that is what a later
look at this limit needs."""

# Why there is no automatic pass. The first two are about the photo itself, the others about what could not be asked.
UNFAMILIAR, SELF_TEST = "unfamiliar_photo", "photo_self_test_failed"
NO_BASIS, FEW_REFERENCE, FEW_THRESHOLD = "photo_basis_missing", "photo_comparison_too_few", "photo_threshold_too_few"
OUTDATED, DAMAGED, OTHER_REGION = "photo_basis_outdated", "photo_basis_damaged", "photo_region_differs"
UNREADABLE, NOT_FINITE, FAILED = "photo_unreadable", "photo_value_not_finite", "photo_check_failed"


@dataclass(frozen=True)
class Refusal:
    """No basis, and why."""
    reason: str


# ---------------------------------------------------------------- one photo

@dataclass(frozen=True)
class Look:
    """What is kept of photos: one row each. No picture, but the 8x8 colours are a very coarse one."""
    stats: np.ndarray     # brightness, contrast, sharpness
    colour: np.ndarray    # 8x8 mean colours, 0 to 1
    edges: np.ndarray     # 8x8 cells of 8 edge directions, square roots of shares
    region: str = region_geometry.WHOLE_PHOTO    # digest of the inspection region it was masked with


def load(source):
    """An upright RGB copy with a long side of at most ``WORK`` and the photo's own number of pixels."""
    with Image.open(source) as image:
        size = image.width * image.height
        image.draft("RGB", (WORK, WORK))
        image = ImageOps.exif_transpose(image).convert("RGB")
        image.thumbnail((WORK, WORK), Image.Resampling.BILINEAR)
        return np.asarray(image), size


def stats(image):
    """``drift.image_stats`` without the photo size, on an open image."""
    small = image.copy()
    small.thumbnail((128, 128))
    gray = small.convert("L")
    if min(gray.size) < 3:
        raise ValueError("the photo is too narrow to be described")
    edges = gray.filter(ImageFilter.FIND_EDGES).crop((1, 1, gray.width - 1, gray.height - 1))
    stat = ImageStat.Stat(gray)
    return stat.mean[0], stat.stddev[0], ImageStat.Stat(edges).var[0]


def layout(image):
    """8x8 mean colours (192 values) and 8x8 cells of 8 unsigned edge directions (512 values).

    Grey values and directions are decided in whole numbers: most edges of a part are exactly horizontal or vertical,
    and there the last digit of a floating-point sum, which differs between processors, would choose the direction."""
    small = np.asarray(image.resize((128, 128), Image.Resampling.BILINEAR), dtype=np.int64)
    colour = small.reshape(8, 16, 8, 16, 3).mean((1, 3)) / 255
    gray = small @ np.array([299, 587, 114])
    gx, gy = np.zeros_like(gray), np.zeros_like(gray)
    gx[:, 1:-1], gy[1:-1] = gray[:, 2:] - gray[:, :-2], gray[2:] - gray[:-2]
    # The half turn from 0 to 180 degrees, then the quarter, then the eighths of 22.5 degrees within it.
    turn = (gy < 0) | ((gy == 0) & (gx < 0))
    x, y = np.where(turn, -gx, gx), np.where(turn, -gy, gy)
    second = (x <= 0) & (y > 0)
    x, y = np.where(second, y, x), np.where(second, -x, y)
    slope = math.sqrt(2) - 1
    direction = 4 * second + (y > slope * x) + ((y >= x) & (y > 0)) + (slope * y > x)
    cell = (np.arange(128) // 16)[:, None] * 8 + (np.arange(128) // 16)[None, :]
    cells = np.bincount((cell * 8 + direction).ravel(), np.hypot(gx, gy).ravel() / 1000, 512).reshape(64, 8)
    # Square root of the share of each direction, weighted by how much edge the cell holds.
    cells = np.sqrt(cells / (cells.sum() + 1e-6))
    return colour.ravel().astype(np.float32), cells.ravel().astype(np.float32)


def describe(pixels, region=None):
    """``region``: an inspection region (region_geometry); what it masks is painted grey, as it is for the model."""
    image = Image.fromarray(region_geometry.mask_rgb(pixels, region))
    colour, edges = layout(image)
    return Look(np.float64([stats(image)]), colour[None], edges[None], region_geometry.digest(region))


def look(data, region=None):
    """The description of one photo, or None when it cannot be read. None is never a pass (``check``).

    The one way from a photo to its description, for the stored photos and for every photo judged later: ``data`` is
    the photo as it was received, never a copy masked or turned before, and ``region`` the inspection region."""
    try:
        return describe(load(io.BytesIO(data))[0], region)
    except Exception:  # a broken file can raise almost anything in a decoder; every such photo is not described
        return None


def join(looks):
    looks = list(looks)
    if len({one.region for one in looks}) != 1:
        raise ValueError("photos of different inspection regions")
    return Look(*(np.concatenate([getattr(one, part) for one in looks]) for part in ("stats", "colour", "edges")),
                looks[0].region)


# ---------------------------------------------------------------- the four changes of the self test

def move(pixels, matrix):
    import cv2
    return cv2.warpAffine(pixels, np.float32(matrix), pixels.shape[1::-1], borderMode=cv2.BORDER_REPLICATE)


def gain(pixels, factor):
    return np.clip(pixels.astype(np.float32) * factor, 0, 255).astype(np.uint8)


def blur(pixels, share):
    import cv2
    return cv2.GaussianBlur(pixels, (0, 0), share * max(pixels.shape))


def cover(pixels, share):
    """A dark, soft-edged spot on the lens over about ``share`` of the photo, off centre."""
    h, w = pixels.shape[:2]
    radius = math.sqrt(share * h * w / math.pi)
    yy, xx = np.mgrid[:h, :w]
    distance = np.hypot(xx - w * .34, yy - h * .36)
    alpha = np.clip((radius * 1.1 - distance) / (radius * .2), 0, 1)[..., None]
    return (pixels * (1 - alpha) + 25 * alpha).astype(np.uint8)


CHANGES = {
    "blur-strong": lambda p: blur(p, .015),
    "dark-strong": lambda p: gain(p, .6),
    "shift-strong": lambda p: move(p, [[1, 0, .15 * p.shape[1]], [0, 1, .10 * p.shape[0]]]),
    "cover-20%": lambda p: cover(p, .20),
}


def changed(data, region=None):
    """{change: description} of one good photo, for the self test; {} when the photo cannot be read. The picture is
    changed under the inspection region, which stays where it is."""
    try:
        pixels = load(io.BytesIO(data))[0]
        return {name: describe(change(pixels), region) for name, change in CHANGES.items()}
    except Exception:  # as in ``look``: ``build`` then counts the photo as not recognised
        return {}


# ---------------------------------------------------------------- the scoring function, from the comparison set alone

def nearest(reference, x=None):
    """Mean distance of each row of ``x`` to its nearest reference rows; without ``x``, of each reference row to the
    others."""
    reference = np.asarray(reference, dtype=np.float64)
    alone = x is None
    x = reference if alone else np.asarray(x, dtype=np.float64)
    squared = (x * x).sum(1)[:, None] + (reference * reference).sum(1)[None] - 2 * x @ reference.T
    if alone:
        np.fill_diagonal(squared, np.inf)
    k = min(NEAREST, len(reference) - alone)
    return np.sqrt(np.maximum(np.partition(squared, k - 1, axis=1)[:, :k], 0)).mean(1)


def location(stats):
    """Centre and spread of the logarithms of the three measures."""
    logs = np.log1p(stats)
    return np.median(logs, 0), np.maximum(np.percentile(logs, 75, 0) - np.percentile(logs, 25, 0), 1e-3)


def deviation(stats, centre, spread):
    return (np.abs(np.log1p(stats) - centre) / spread).max(1)


def unit(distances):
    return max(float(np.median(distances)), 1e-6)


def scales(stats, colour, edges):
    """What each distance is measured in: its median within the comparison set, every photo left out of its own."""
    own = [deviation(stats[i:i + 1], *location(np.delete(stats, i, 0)))[0] for i in range(len(stats))]
    return dict(stats=unit(own), colour=unit(nearest(colour)), edges=unit(nearest(edges)))


# ---------------------------------------------------------------- the threshold, from the threshold set alone

def rank(m):
    """Which of m scores, counted from the largest, is the threshold: max(1, floor(.01 (m + 1))).

    If the scoring function was fixed without these m photos and a new photo is exchangeable with them, the new one is
    strictly over the threshold with probability rank / (m + 1), less with equal scores. That is an average over
    threshold sets, 1 in 31 for m = 30 and at most 1% only from m = 99 on. It is no promise for one installed model,
    whose own rate may be higher, nor for photos of another day or lot."""
    return max(1, SHARE_PERCENT * (m + 1) // 100)


def threshold(scores):
    """The ``rank``-th largest score. Equal scores all lie at the threshold, not over it."""
    scores = np.sort(np.asarray(scores, dtype=np.float64))
    if len(scores) < MIN_THRESHOLD:
        raise ValueError(f"at least {MIN_THRESHOLD} photos are needed for a threshold")
    if not np.isfinite(scores).all():
        raise FloatingPointError("a photo of the threshold set has no score")
    return float(scores[-rank(len(scores))])


# ---------------------------------------------------------------- what is stored with a model

@dataclass(frozen=True)
class Basis:
    """What is stored with a model to check single photos. The two arrays are very coarse pictures of good photos:
    they stay in this file and go into no policy, assignment, answer or notice."""
    version: int
    region: str                # digest of the inspection region every photo here was described with
    colour: np.ndarray         # of the comparison photos, 16 bit
    edges: np.ndarray
    centre: np.ndarray         # of the logarithms of the three measures of the comparison photos
    spread: np.ndarray
    scale: dict                # {part: ``unit``}
    threshold: float
    threshold_photos: int
    self_test: dict = field(default_factory=dict)      # {change: {"caught": n, "photos": n}}

    @property
    def self_test_share(self):
        """The measured share of changed photos recognised, or None when there was none to try."""
        photos = sum(line["photos"] for line in self.self_test.values())
        return sum(line["caught"] for line in self.self_test.values()) / photos if photos else None

    @property
    def reliable(self):
        """Every kind of change was tried, and the model recognised enough of them."""
        share = self.self_test_share
        return (share is not None and share >= SELF_TEST_LIMIT
                and all(self.self_test.get(name, {}).get("photos", 0) > 0 for name in CHANGES))


def scores(basis, x):
    """One score for every row of ``x``: the largest of its scaled distances."""
    return np.maximum.reduce([deviation(x.stats, basis.centre, basis.spread) / basis.scale["stats"],
                              nearest(basis.colour, x.colour) / basis.scale["colour"],
                              nearest(basis.edges, x.edges) / basis.scale["edges"]])


SHAPES = dict(colour=192, edges=512)


def dump(basis):
    """The stored form. Raises ValueError for a number that is not finite."""
    arrays = {key: base64.b64encode(getattr(basis, key).astype("<f2").tobytes()).decode() for key in SHAPES}
    return json.dumps(dict(
        version=basis.version, region=basis.region, **arrays, centre=basis.centre.tolist(),
        spread=basis.spread.tolist(), scale=basis.scale, threshold=basis.threshold,
        thresholdPhotos=basis.threshold_photos, selfTest=basis.self_test), sort_keys=True, allow_nan=False).encode()


def restore(data):
    """The basis of ``dump``, or a Refusal when anything about it is not as ``build`` left it."""
    try:
        raw = json.loads(data)
        if raw["version"] != VERSION:
            return Refusal(OUTDATED)
        arrays = {key: np.frombuffer(base64.b64decode(raw[key], validate=True), "<f2").reshape(-1, width)
                  for key, width in SHAPES.items()}
        centre, spread = np.float64(raw["centre"]), np.float64(raw["spread"])
        scale = {key: float(raw["scale"][key]) for key in ("stats", "colour", "edges")}
        limit, photos, tried = raw["threshold"], raw["thresholdPhotos"], raw["selfTest"]
        sound = (len(arrays["colour"]) == len(arrays["edges"]) >= NEAREST and centre.shape == spread.shape == (3,)
                 and all(np.isfinite(v).all() for v in (*arrays.values(), centre, spread, [*scale.values()]))
                 and min(*spread, *scale.values()) > 0 and within(0, limit)
                 and type(photos) is int and photos >= MIN_THRESHOLD and isinstance(raw["region"], str)
                 and all(type(line["caught"]) is type(line["photos"]) is int and 0 <= line["caught"] <= line["photos"]
                         for line in tried.values()))
        if sound:
            return Basis(VERSION, raw["region"], **arrays, centre=centre, spread=spread, scale=scale,
                         threshold=float(limit), threshold_photos=photos, self_test=tried)
    except (ArithmeticError, AttributeError, LookupError, TypeError, ValueError):
        pass
    return Refusal(DAMAGED)


def build(comparison, threshold_set, changes):
    """The basis of a model as it reads back from storage, or a Refusal.

    ``comparison``: descriptions of good training photos; ``threshold_set``: of good photos the model did not train
    on, none of them in ``comparison``; ``changes``: ``changed`` of some of the latter. A photo that could not be
    described is not left out quietly: the caller decides which photos count, and says so."""
    comparison, threshold_set = list(comparison), list(threshold_set)
    if any(one is None for one in comparison + threshold_set):
        return Refusal(UNREADABLE)
    if len(comparison) < NEAREST:
        return Refusal(FEW_REFERENCE)
    if len(threshold_set) < MIN_THRESHOLD:
        return Refusal(FEW_THRESHOLD)
    if len({one.region for one in comparison + threshold_set}) != 1:
        return Refusal(OTHER_REGION)
    try:
        known, fresh = join(comparison), join(threshold_set)
        if not all(np.isfinite(getattr(photos, part)).all()
                   for photos in (known, fresh) for part in ("stats", "colour", "edges")):
            return Refusal(NOT_FINITE)
        colour, edges = known.colour.astype("<f2"), known.edges.astype("<f2")      # computed with what is stored
        centre, spread = location(known.stats)
        fixed = Basis(VERSION, known.region, colour, edges, centre, spread, scales(known.stats, colour, edges),
                      math.nan, len(fresh.stats))
        limit = threshold(scores(fixed, fresh))
        tried = {}
        for name in CHANGES:
            rows = [photo[name] for photo in changes if name in photo]
            caught = int((scores(fixed, join(rows)) > limit).sum()) if rows else 0
            tried[name] = dict(caught=caught, photos=len(changes))     # one that could not be made was not recognised
        stored = restore(dump(Basis(**{**vars(fixed), "threshold": limit, "self_test": tried})))
        if isinstance(stored, Basis) and (stored.scale != fixed.scale or threshold(scores(stored, fresh)) != limit):
            return Refusal(DAMAGED)
        return stored
    except FloatingPointError:
        return Refusal(NOT_FINITE)
    except (ArithmeticError, AttributeError, LookupError, TypeError, ValueError):
        return Refusal(FAILED)


# ---------------------------------------------------------------- the answer

@dataclass(frozen=True)
class Answer:
    """Everything that speaks against an automatic pass of this photo; nothing does only when ``reasons`` is empty."""
    reasons: tuple = (NO_BASIS,)
    score: float | None = None

    @property
    def familiar(self):
        return self.reasons == ()


def within(score, limit):
    """Whether a score is at or below the threshold. A missing or impossible number on either side is not."""
    return all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in (score, limit)) \
        and score <= limit


def check(basis, photo):
    """May this photo pass by itself as far as its familiarity goes? ``basis``: from ``restore``; ``photo``: ``look``
    of the photo with the inspection region in force."""
    if not isinstance(basis, Basis):
        return Answer((basis.reason if isinstance(basis, Refusal) else NO_BASIS,))
    if basis.version != VERSION:
        return Answer((OUTDATED,))
    untested = () if basis.reliable else (SELF_TEST,)
    if photo is None:
        return Answer((UNREADABLE, *untested))
    try:
        if photo.region != basis.region:
            return Answer((OTHER_REGION, *untested))
        score = float(scores(basis, photo)[0])
        if not (math.isfinite(score) and math.isfinite(basis.threshold)):
            return Answer((NOT_FINITE, *untested))
    except (ArithmeticError, AttributeError, LookupError, TypeError, ValueError):
        return Answer((FAILED, *untested))
    return Answer(untested if within(score, basis.threshold) else (UNFAMILIAR, *untested), score)
