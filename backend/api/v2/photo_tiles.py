"""Full-resolution tiles of an inspected photo for the one-by-one review viewer.

The review screen shows a reduced picture first and asks for original-resolution tiles only where the
operator zooms in. Raster overlays (segmentation masks, anomaly heat maps, class activation tints) are
painted by the server exactly as in the existing overlay picture; box and region outlines are left to the
browser so they stay one screen pixel wide at every zoom. Nothing here changes the stored photo or the
model input: tiles are display copies in the thumbnail cache.
"""

import io
import json
import threading
from collections import OrderedDict
from typing import Annotated

from fastapi import APIRouter, Path, Query, Request
from fastapi.responses import Response
from PIL import Image, ImageOps
from pydantic import BaseModel

from backend.assistant.catalogue import policy
from backend.assistant.route_policy import EXCLUSIONS
from . import image_cache, inspection, inspection_region, routes, shown, stored_values
from .access import ROUTES
from .errors import ApiV2Error, not_found
from .original_input import INPUT_GUIDANCE, stored_issue

router = APIRouter(prefix="/projects/{project_id}")
# Viewing a photo is a read; register the routes with the access policy here so access.py stays untouched.
ROUTES.update(inspection_photo_view="read", inspection_photo_base="read", inspection_photo_tile="read",
              project_photo_full="read")
# The viewer's display copies are for people looking at the screen; the assistant keeps its photo handles.
EXCLUSIONS.update({name: "작업자가 화면의 사진 보기에서 확대해 확인합니다." for name in (
    "inspection_photo_view", "inspection_photo_base", "inspection_photo_tile", "project_photo_full")})

TILE = 1024
BASE = 2048
_RENDERED = 2
_rendered: "OrderedDict[tuple, Image.Image]" = OrderedDict()
_locks: dict[tuple, threading.Lock] = {}
_guard = threading.Lock()


class PhotoRegion(BaseModel):
    """The inspection region this photo was judged with, in 0..1 of the upright photo. Shapes alone: what somebody
    wrote about them stays in the settings."""

    include: list[inspection_region.RegionShape]
    """Empty: the whole photo but for ``exclude``."""
    exclude: list[inspection_region.RegionShape]


class PhotoView(BaseModel):
    """Original pixel size and tile pyramid of one inspected photo (after EXIF orientation)."""

    width: int
    height: int
    tileSize: int
    maxLevel: int
    baseLongSide: int
    photoContent: str
    """SHA-256 of the stored file. The base picture and the tiles take it as ``content``; a map names its own."""
    region: PhotoRegion | None = None
    """None: the whole photo was inspected, or the region of the day cannot be told."""


Content = Annotated[str | None, Query(pattern="^[0-9a-f]{64}$")]


def levels(width, height):
    level = 0
    while max(width, height) / 2 ** level > TILE:
        level += 1
    return level


# Only the immutable machine result is used to paint overlays. While an operator
# confirms photos, reading it back from run.sqlite can wait behind an exclusive
# disk sync on every keystroke. Never cache decisions, evidence or permissions: whether
# the marks may be painted at all is asked each time (``inspection.paints``).
_predictions: OrderedDict[tuple, str] = OrderedDict()
_PREDICTIONS = 1024
_MAX_RESULT = 16 * 1024


def _identity(root):
    db = (root / "run.sqlite").stat()
    return root, db.st_dev, db.st_ino


def remember_predictions(root, db, rows, items):
    key = _identity(root)
    digests = _recorded_digests(db, [row["id"] for row in rows if row["result"]])
    with _guard:
        _keep_digests(key, digests)
        for row, item in zip(rows, items, strict=True):
            raw = ('{"reason":"legacy_model_inputs"}' if item.get("reason") == "legacy_model_inputs"
                   else row["result"])
            if not raw or len(raw) > _MAX_RESULT:
                continue
            entry = (*key, row["id"])
            _predictions[entry] = raw
            _predictions.move_to_end(entry)
        while len(_predictions) > _PREDICTIONS:
            _predictions.popitem(last=False)


# What a watch recorded as the digest of a photo does not change after the verdict: (digest,), or () where none is recorded.
_digests: OrderedDict[tuple, tuple] = OrderedDict()


def _recorded_digests(db, pids):
    if "digest" not in {row[1] for row in db.execute("pragma table_info(snapshots)")}:
        return dict.fromkeys(pids, ())
    found = {pid: (digest,) for pid, digest in db.execute(
        "select pid,digest from snapshots where pid in (select value from json_each(?))", (json.dumps(pids),))}
    return {pid: found.get(pid, ()) for pid in pids}


def _keep_digests(key, digests):
    for pid, digest in digests.items():
        _digests[(*key, pid)] = digest
        _digests.move_to_end((*key, pid))
    while len(_digests) > _PREDICTIONS:
        _digests.popitem(last=False)


def recorded_digest(root, item):
    """(digest,) of the photo when it was secured, () where the inspection recorded none. Like the prediction, a listed
    photo is told without a read of the file, which can wait behind a writer."""
    key, pid = _identity(root), item["id"]
    with _guard:
        if (*key, pid) in _digests:
            return _digests[(*key, pid)]
    with inspection.connection(root) as db:
        found = _recorded_digests(db, [pid])
    if item.get("verdict"):   # before the verdict the photo can still be given up
        with _guard:
            _keep_digests(key, found)
    return found[pid]


def _row(request, jid, pid):
    root = inspection.context(request, jid)
    return root, display_item(root, pid)


def display_item(root, pid):
    key = (*_identity(root), pid)
    with _guard:
        raw = _predictions.get(key)
    if raw is None:
        with inspection.connection(root) as db:
            item = inspection.photo(db, pid)
            inspection.inspection_counts.ensure(root)
            item = inspection.checked_result(item, inspection.carry.read(db, pid) or {})
    else:
        item = dict(json.loads(raw), id=pid)
    if item.get("reason") == "too_large":
        raise ApiV2Error(422, "unreadable", "이미지를 열 수 없습니다.")
    code = item.get("processingError") or stored_issue(root / str(pid))
    if code in INPUT_GUIDANCE:
        raise ApiV2Error(422, code, INPUT_GUIDANCE[code])
    return item


# A region never changes under its digest, so each run is read once for each region (see ``_predictions``).
_regions: OrderedDict[tuple, PhotoRegion] = OrderedDict()
_REGIONS = 256


def _region(root, item):
    recorded = item.get("inspectionRegion")
    digest = recorded.get("digest") if isinstance(recorded, dict) else None
    if not isinstance(digest, str) or digest == inspection_region.digest_of(None):
        return None
    key = (*_identity(root), digest)
    with _guard:
        if key in _regions:
            return _regions[key]
    try:
        with inspection.connection(root) as db:
            region = inspection.scored_region(
                inspection.photo_recipe(db, stored_values.run_spec(db), item["id"]), item)
    except (ValueError, TypeError):
        return None   # nobody can read the settings of this inspection: its photo is shown all the same
    if region is None:
        return None
    drawn = inspection_region.geometry.canonical(region)
    found = PhotoRegion(**{name: [dict(kind=shape["kind"], points=shape["points"]) for shape in drawn[name]]
                           for name in ("include", "exclude")})
    with _guard:
        _regions[key] = found
        while len(_regions) > _REGIONS:
            _regions.popitem(last=False)
    return found


def _size(data):
    try:
        with Image.open(data) as source:
            width, height = source.size
            if source.getexif().get(0x0112) in (5, 6, 7, 8):
                width, height = height, width
            return width, height
    except (ValueError, OSError, Image.DecompressionBombError):
        raise ApiV2Error(422, "unreadable", "이미지를 열 수 없습니다.") from None


def _render(root, item, overlay, content):
    """The whole photo at original resolution, raster overlays painted, outlines left out. Only from the file whose
    SHA-256 is ``content``."""
    key = (str(root), int(item["id"]), content, bool(overlay))
    with _guard:
        if key in _rendered:
            _rendered.move_to_end(key)
            return _rendered[key]
        lock = _locks.setdefault(key, threading.Lock())
    with lock:
        with _guard:
            if key in _rendered:
                return _rendered[key]
        original = image_cache.read_as(root / str(item["id"]), content)
        if overlay:
            data = inspection.render_image(root, item, max(_size(io.BytesIO(original))), True, outlines=False, data=original)
            with Image.open(io.BytesIO(data)) as painted:
                image = painted.convert("RGB")
        else:
            try:
                with Image.open(io.BytesIO(original)) as source:
                    image = ImageOps.exif_transpose(source).convert("RGB")
            except (ValueError, OSError, Image.DecompressionBombError):
                raise ApiV2Error(422, "unreadable", "이미지를 열 수 없습니다.") from None
        with _guard:
            _rendered[key] = image
            _rendered.move_to_end(key)
            while len(_rendered) > _RENDERED:
                _rendered.popitem(last=False)
            _locks.pop(key, None)
        return image


def _jpeg(image, quality=90):
    out = io.BytesIO()
    image.save(out, "JPEG", quality=quality, subsampling=0)
    return out.getvalue()


@router.get("/inspections/{jid}/photos/{pid}/view", openapi_extra=policy("read"))
def inspection_photo_view(project_id: str, jid: str, pid: int, request: Request) -> PhotoView:
    root, item = _row(request, jid, pid)
    path = root / str(item["id"])
    content = image_cache.judged(root, item, None)
    width, height = _size(path)
    return PhotoView(photoContent=content, width=width, height=height, tileSize=TILE, maxLevel=levels(width, height),
                     baseLongSide=min(BASE, max(width, height)), region=_region(root, item))


@router.get(
    "/inspections/{jid}/photos/{pid}/view/base.jpg",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}}}},
    openapi_extra=policy("read"),
)
def inspection_photo_base(project_id: str, jid: str, pid: int, request: Request, overlay: bool = False,
                          content: Content = None):
    root, item = _row(request, jid, pid)
    now = image_cache.judged(root, item, content)
    overlay = overlay and inspection.paints(request, root, item)

    def render():
        image = _render(root, item, overlay, now).copy()
        image.thumbnail((BASE, BASE))
        return _jpeg(image)

    key = f"inspection-view-444/{project_id}/{jid}/{pid}-{now}-base-{int(overlay)}"
    return shown.photo_response(request, routes._project(request), shown.inspected(jid, pid),
                                image_cache.cached(key, render), content=now)


@router.get(
    "/inspections/{jid}/photos/{pid}/view/{level}/{col}/{row}.jpg",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}}}},
    openapi_extra=policy("read"),
)
def inspection_photo_tile(
    project_id: str,
    jid: str,
    pid: int,
    request: Request,
    level: int = Path(ge=0, le=16),
    col: int = Path(ge=0),
    row: int = Path(ge=0),
    overlay: bool = Query(False),
    content: Content = None,
):
    root, item = _row(request, jid, pid)
    path = root / str(item["id"])
    now = image_cache.judged(root, item, content)
    overlay = overlay and inspection.paints(request, root, item)
    width, height = _size(path)
    span = TILE * 2 ** level
    if level > levels(width, height) or col * span >= width or row * span >= height:
        raise not_found("사진 조각")

    def render():
        image = _render(root, item, overlay, now)
        box = (col * span, row * span, min(width, (col + 1) * span), min(height, (row + 1) * span))
        tile = image.crop(box)
        if level:
            tile = tile.reduce(2 ** level)
        return _jpeg(tile)

    key = f"inspection-view-444/{project_id}/{jid}/{pid}-{now}-{level}-{col}-{row}-{int(overlay)}"
    return Response(image_cache.cached(key, render), media_type="image/jpeg", headers=image_cache.headers(now, content))


@router.get(
    "/photos/{photo_id}/full.jpg",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}}}},
    openapi_extra=policy("read"),
)
def project_photo_full(project_id: str, photo_id: str, request: Request):
    """A project photo at original resolution for the zooming viewer.

    A JPEG without an EXIF rotation is served byte for byte; anything else is turned upright and encoded
    once at quality 95 without chroma subsampling, then kept in the thumbnail cache.
    """
    import json

    from . import model_manifests, photo_pages, routes, store

    project = routes._project(request)
    with store.project_lock(project), photo_pages.connection(project) as db:
        row = db.execute("SELECT body FROM photos WHERE id=?", (photo_id,)).fetchone()
    if not row:
        raise not_found("사진")
    photo = json.loads(row[0])
    from .legacy_inputs import require_readable
    require_readable(photo)
    etag = f'"{photo["sha256"]}-full"'
    headers = {"ETag": etag, "Cache-Control": "private, max-age=3600"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    try:
        path = model_manifests.preserve(project, photo)
    except FileNotFoundError:
        raise ApiV2Error(409, "photo_integrity", "원본 사진을 찾을 수 없습니다.") from None

    try:
        with Image.open(path) as source:
            upright = source.format == "JPEG" and source.mode in ("RGB", "L") \
                and source.getexif().get(0x0112) in (None, 1)
    except (OSError, ValueError, Image.DecompressionBombError):
        raise ApiV2Error(422, "unreadable", "사진을 열 수 없습니다.") from None
    if upright:
        # Already upright JPEG: serve the original bytes, no cache copy.
        return Response(path.read_bytes(), media_type="image/jpeg", headers=headers)

    def render():
        try:
            with Image.open(path) as source:
                image = ImageOps.exif_transpose(source).convert("RGB")
        except (OSError, ValueError, Image.DecompressionBombError):
            raise ApiV2Error(422, "unreadable", "사진을 열 수 없습니다.") from None
        out = io.BytesIO()
        image.save(out, "JPEG", quality=95, subsampling=0)
        return out.getvalue()

    data = image_cache.cached(f"photo-full:{photo['sha256']}", render)
    return Response(data, media_type="image/jpeg", headers=headers)
