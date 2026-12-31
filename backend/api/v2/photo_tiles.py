"""Full-resolution tiles of an inspected photo for the one-by-one review viewer.

The review screen shows a reduced picture first and asks for original-resolution tiles only where the
operator zooms in. Raster overlays (segmentation masks, anomaly heat maps, class activation tints) are
painted by the server exactly as in the existing overlay picture; box and region outlines are left to the
browser so they stay one screen pixel wide at every zoom. Nothing here changes the stored photo or the
model input: tiles are display copies in the thumbnail cache.
"""

import io
import json
import sqlite3
import threading
import time
from collections import OrderedDict
from contextlib import closing
from typing import Annotated

from fastapi import APIRouter, Path, Query, Request
from fastapi.responses import Response
from PIL import Image, ImageOps
from pydantic import BaseModel

from backend.assistant.catalogue import policy
from backend.assistant.route_policy import EXCLUSIONS
from . import decision_records, image_cache, inspection, inspection_region, read_form, record_wait, routes, shown, stored_values
from .access import ROUTES
from .errors import ApiV2Error, not_found
from .inspection_evidence import DIGEST, RECORDS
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
    """The inspection file as it is now. What is remembered of it belongs to this state: after any write into it, by whom and
    in whatever way (a decision, a backup restored into the open file), it is read again. No file handle is opened here:
    closing one would end the locks that SQLite holds on the file for this process."""
    def state(path):
        try:
            info = path.stat()
        except FileNotFoundError:
            return None
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns

    path = root / "run.sqlite"
    path.stat()
    return root, state(path), state(root / "run.sqlite-wal")


# The clock of a file system moves in steps of up to this long: two writes within one step leave the same times.
_STEP_NS = 20_000_000


def _settled(root):
    """``_identity``, asked when a later write can no longer leave the same one. None where the times cannot tell (a clock
    that was set back): nothing is remembered then."""
    for _ in range(3):
        key = _identity(root)
        age = time.time_ns() - max(max(state[3:]) for state in key[1:] if state)
        if age >= _STEP_NS:
            return key
        if age < 0:
            return None
        time.sleep((_STEP_NS - age) / 1e9)
    return None


def at_rest(root):
    """``_settled`` without the wait: None while the last write is that young, or without a file."""
    try:
        key = _identity(root)
    except OSError:
        return None
    return key if time.time_ns() - max(max(state[3:]) for state in key[1:] if state) >= _STEP_NS else None


def remember_predictions(root, db, rows, items):
    """``items``: what the caller was told of ``rows``. Only results that the file has in its present state are remembered.
    ``db`` cannot say that: its transaction can have begun before the last write, and the file can have been exchanged
    under it. They are read through a connection that was opened after the look at the file."""
    key = _settled(root)
    if key is None:
        return
    pids = [row["id"] for row in rows if row["result"]]
    try:
        with inspection.connection(root, timeout=1) as own:
            digests = recorded_digests(own, root, pids)
            results = dict(own.execute("""select id,case when length(result)<=? then result end from photos
                                          where id in (select value from json_each(?))""",
                                       (_MAX_RESULT, json.dumps(pids))).fetchall())
    except sqlite3.OperationalError:   # it is being written: the next page remembers them
        return
    if _identity(root) != key:
        return
    with _guard:
        _remember(_digests, _with_records(root, key), digests)
        _remember(_predictions, key, {
            item["id"]: LEGACY if item.get("reason") == "legacy_model_inputs" else results.get(item["id"])
            for item in items if item["id"] in results and (
                results[item["id"]] or item.get("reason") == "legacy_model_inputs")})


LEGACY = '{"reason":"legacy_model_inputs"}'


def _remember(memory, key, found):
    for pid, value in found.items():
        memory[(*key, pid)] = value
        memory.move_to_end((*key, pid))
    while len(memory) > _PREDICTIONS:
        memory.popitem(last=False)


# The digest each photo was judged from (``recorded_digests``), as the files told it in the state it is remembered with.
_digests: OrderedDict[tuple, str | None] = OrderedDict()

# No file is known to be the photo.
NONE_MATCHES = ""
# Every release since the first one with digests has also written this into the settings of an inspection. Neither published
# version did (2026-12-04, 2026-12-17). The second one wrote ``designationRevision``, which therefore says nothing here.
_SINCE = ("receivedAt",)


def _records_file(root):
    return root.parent.parent / decision_records.FILE


def _with_records(root, key):
    """The state that a digest is remembered with: the inspection, and which file the decision records are. Every decision
    writes into that one and none changes the digest of a photo, but another file can stand there (a restore)."""
    try:
        info = _records_file(root).stat()
        return *key, info.st_dev, info.st_ino
    except OSError:
        return *key, None, None


def _in_records(db, root, pids):
    """{photo: the digest that its decision record names}, or None when the records cannot be read."""
    wanted = json.dumps([f"{root.name}-{pid}" for pid in pids])
    ask = """select id,case when json_valid(body) then json_extract(body,'$.photoHash') end from {}decisions
             where id in (select value from json_each(?))"""
    try:
        if any(row[1] == "mes" for row in db.execute("pragma database_list")):
            rows = db.execute(ask.format("mes."), (wanted,)).fetchall()
        elif not (path := _records_file(root)).is_file():
            return {}
        else:
            wait = record_wait.seconds(path.parent, 30)
            with closing(read_form.open_file(path, timeout=wait) if read_form.active() else sqlite3.connect(
                    path.resolve().as_uri() + "?mode=ro", uri=True, timeout=wait)) as own:
                rows = own.execute(ask.format(""), (wanted,)).fetchall()
    except sqlite3.Error as exc:
        if record_wait.busy(exc):
            raise
        return None
    return {int(key.rpartition("-")[2]): value for key, value in rows if value is not None}


def recorded_digests(db, root, pids):
    """The SHA-256 of the bytes each photo was judged from. Three places can name it: the result, the digest a watch secured
    the photo with, and the decision record. All that there are must agree. ``NONE_MATCHES``: they do not, or what stands there
    is no digest, or the inspection should have one of its own and has none: then no file is known to be the photo. An error
    that ended the judging is no evidence either: the digest is recorded before the model is asked.

    None: the photo was not judged yet, or it was judged before any release recorded a digest and nothing names one: it is
    shown as before. That the mark (``RECORDS``) is missing does not say so, it can have been lost. The settings of such an
    inspection lack what every release since has written into them (``_SINCE``)."""
    chosen = json.dumps(list(pids))
    has = {row[0] for row in db.execute("select name from sqlite_master where type='table'")}
    watched = "digest" in {row[1] for row in db.execute("pragma table_info(snapshots)")}
    secured = dict(db.execute("select pid,digest from snapshots where pid in (select value from json_each(?))",
                              (chosen,)).fetchall()) if watched else {}
    try:
        spec = json.loads(db.execute("select spec from run").fetchone()[0]) if "run" in has else {}
    except (ValueError, TypeError):
        spec = None
    readable = isinstance(spec, dict)
    must = watched or not readable or spec.get(RECORDS) not in (None, False)
    older = readable and not must and not any(name in spec for name in _SINCE)
    records = _in_records(db, root, pids)
    found = dict.fromkeys(pids)
    for pid, valid, said, raw in db.execute(
            f"""select id,json_valid(result),case when json_valid(result) then json_extract(result,'$.{DIGEST}') end,
                case when json_valid(result) then null else cast(result as blob) end
                from photos where result is not null and id in (select value from json_each(?))""", (chosen,)):
        if not valid:   # written before the product refused numbers that JSON does not have: Python reads it
            try:
                said = json.loads(raw).get(DIGEST)
            except (ValueError, TypeError, AttributeError):
                said = None
        own = [value for value in (said, secured.get(pid)) if value is not None]
        elsewhere = (records or {}).get(pid)
        told = {stored_values.sha256(value) for value in (*own, *([] if elsewhere is None else [elsewhere]))}   # None: no digest
        if len(told) == 1 and None not in told and (own or not must):
            found[pid], = told
        elif told or not older or records is None:
            found[pid] = NONE_MATCHES
    for pid, digest in secured.items():   # not judged yet
        if found[pid] is None and digest is not None:
            found[pid] = stored_values.sha256(digest) or NONE_MATCHES
    return found


def recorded_digest(root, pid, db=None):
    """``recorded_digests`` of one photo. ``db``: the open inspection of a caller that acts on the answer. Without it a
    listed photo is told from memory while the file is unchanged, because a read can wait behind a writer."""
    if db is not None:
        return recorded_digests(db, root, [pid])[pid]
    key = _with_records(root, _identity(root))
    with _guard:
        if (*key, pid) in _digests:
            return _digests[(*key, pid)]
    key = _settled(root)
    with inspection.connection(root) as db:   # opened after the look at the file: it reads that state or a later one
        found = recorded_digests(db, root, [pid])
    if key is not None and _identity(root) == key:
        with _guard:
            _remember(_digests, _with_records(root, key), found)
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
            if item.get("reason") == stored_values.UNREADABLE:
                return item   # the page says so; whatever else is wrong in this file is not asked for one picture (Z75)
            inspection.inspection_counts.ensure(root)
            item = inspection.checked_result(item, inspection.carry.read(db, pid) or {})
            remember_predictions(root, db, [dict(id=pid, result=True)], [item])
    else:
        # As the first reading told it: a value of another kind is not handed on.
        item = dict(json.loads(raw) if raw == LEGACY else stored_values.photo_text(raw), id=pid)
    if item.get("reason") == "too_large":
        raise ApiV2Error(422, "unreadable", "이미지를 열 수 없습니다.")
    code = item.get("processingError") or stored_issue(root / str(pid))
    if code in INPUT_GUIDANCE:
        raise ApiV2Error(422, code, INPUT_GUIDANCE[code])
    return item


# A region never changes under its digest, so each run is read once for each region (see ``_predictions``).
_regions: OrderedDict[tuple, PhotoRegion] = OrderedDict()
_REGIONS = 256
_sizes: OrderedDict[str, tuple] = OrderedDict()   # by content, so no file has to be asked twice
_SIZES = 512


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


def _shown_size(root, item, content):
    """The size of the photo whose SHA-256 is ``content``: of the bytes that were compared, not of the path."""
    with _guard:
        if content in _sizes:
            _sizes.move_to_end(content)
            return _sizes[content]
    found = _size(io.BytesIO(image_cache.shown_bytes(root, item["id"], content)))
    with _guard:
        _sizes[content] = found
        while len(_sizes) > _SIZES:
            _sizes.popitem(last=False)
    return found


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
        original = image_cache.shown_bytes(root, item["id"], content)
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
    content = image_cache.judged(root, item, None)
    width, height = _shown_size(root, item, content)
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
    now = image_cache.judged(root, item, content)
    overlay = overlay and inspection.paints(request, root, item)
    width, height = _shown_size(root, item, now)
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
