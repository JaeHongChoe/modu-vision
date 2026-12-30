"""Exact original pixel values under the viewer's pointer.

The zooming viewer shows a reduced or JPEG-encoded picture, so the values a browser could read from the screen
are not the stored values. These routes return lossless PNG blocks of the upright original (EXIF orientation
applied, the same frame as boxes, masks and the coordinate readout). The browser reads the block under the
pointer once and keeps it, so moving the pointer does not ask the server again within one block.

Grey photos come back as one-channel blocks and are reported as one value; anything else is read the way the
product reads photos for training and judging (converted to 8-bit RGB). Nothing here changes the stored photo.
"""

import io
import json
import threading
from collections import OrderedDict

from fastapi import APIRouter, Path, Request
from fastapi.responses import Response
from PIL import Image, ImageOps

from backend.assistant.catalogue import policy
from backend.assistant.route_policy import EXCLUSIONS
from . import image_cache, photo_tiles
from .access import ROUTES
from .errors import ApiV2Error, not_found

router = APIRouter(prefix="/projects/{project_id}")
ROUTES.update(project_photo_pixels="read", inspection_photo_pixels="read")
EXCLUSIONS.update({name: "작업자가 화면의 사진 보기에서 포인터 아래 픽셀 값을 읽습니다." for name in (
    "project_photo_pixels", "inspection_photo_pixels")})

BLOCK = 256
_GREY = {"1", "L", "LA", "I", "I;16", "I;16B", "I;16L", "I;16N", "F"}
_KEPT = 2
_decoded: "OrderedDict[tuple, tuple[Image.Image, str]]" = OrderedDict()
_locks: dict[tuple, threading.Lock] = {}
_guard = threading.Lock()


def upright(path):
    """The photo as the viewer shows it: EXIF orientation applied; grey stays one channel. A path or a stream."""
    try:
        with Image.open(path) as source:
            grey = source.mode in _GREY
            image = ImageOps.exif_transpose(source).convert("RGB")
    except (ValueError, OSError, Image.DecompressionBombError):
        raise ApiV2Error(422, "unreadable", "사진을 열 수 없습니다.") from None
    if grey:
        return image.getchannel(0), "gray"
    return image, "rgb"


def _cached(key, path):
    with _guard:
        if key in _decoded:
            _decoded.move_to_end(key)
            return _decoded[key]
        lock = _locks.setdefault(key, threading.Lock())
    with lock:
        with _guard:
            if key in _decoded:
                return _decoded[key]
        value = upright(path() if callable(path) else path)
        with _guard:
            _decoded[key] = value
            _decoded.move_to_end(key)
            while len(_decoded) > _KEPT:
                _decoded.popitem(last=False)
            _locks.pop(key, None)
        return value


def block_png(image, bx, by):
    """One lossless block (clipped at the photo edge), or None when the block lies outside the photo."""
    width, height = image.size
    left, top = bx * BLOCK, by * BLOCK
    if left >= width or top >= height:
        return None
    out = io.BytesIO()
    image.crop((left, top, min(width, left + BLOCK), min(height, top + BLOCK))).save(
        out, "PNG", compress_level=1)
    return out.getvalue()


def _respond(key, path, bx, by, etag=None, headers=None):
    image, kind = _cached(key, path)
    data = block_png(image, bx, by)
    if data is None:
        raise not_found("픽셀 블록")
    headers = {
        **(headers or {"Cache-Control": "private, max-age=3600"}),
        "X-Pixel-Format": kind,
        "X-Pixel-Size": f"{image.width}x{image.height}",
    }
    if etag:
        headers["ETag"] = etag
    return Response(data, media_type="image/png", headers=headers)


@router.get(
    "/photos/{photo_id}/pixels/{bx}/{by}.png",
    response_class=Response,
    responses={200: {"content": {"image/png": {}}}},
    openapi_extra=policy("read"),
)
def project_photo_pixels(project_id: str, photo_id: str, request: Request,
                         bx: int = Path(ge=0, le=4096), by: int = Path(ge=0, le=4096)):
    """Original pixel values of one project photo, BLOCK × BLOCK at a time."""
    from . import model_manifests, photo_pages, routes, store

    project = routes._project(request)
    with store.project_lock(project), photo_pages.connection(project) as db:
        row = db.execute("SELECT body FROM photos WHERE id=?", (photo_id,)).fetchone()
    if not row:
        raise not_found("사진")
    photo = json.loads(row[0])
    etag = f'"{photo["sha256"]}-px-{bx}-{by}"'
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag, "Cache-Control": "private, max-age=3600"})
    try:
        path = model_manifests.preserve(project, photo)
    except FileNotFoundError:
        raise ApiV2Error(409, "photo_integrity", "원본 사진을 찾을 수 없습니다.") from None
    return _respond(("photo", photo["sha256"]), path, bx, by, etag)


@router.get(
    "/inspections/{jid}/photos/{pid}/pixels/{bx}/{by}.png",
    response_class=Response,
    responses={200: {"content": {"image/png": {}}}},
    openapi_extra=policy("read"),
)
def inspection_photo_pixels(project_id: str, jid: str, pid: int, request: Request,
                            bx: int = Path(ge=0, le=4096), by: int = Path(ge=0, le=4096),
                            content: photo_tiles.Content = None):
    """Original pixel values of one inspected photo (the stored input, never the painted overlay)."""
    root, item = photo_tiles._row(request, jid, pid)
    path = root / str(item["id"])
    now = image_cache.judged(root, item, content)
    return _respond(("inspection", str(root), int(item["id"]), now), lambda: io.BytesIO(image_cache.read_as(path, now)),
                    bx, by, headers=image_cache.headers(now, content))
