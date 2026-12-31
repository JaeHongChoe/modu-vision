"""Atomic, content-addressed derivatives in the server thumbnail cache."""

import hashlib
import os
import re
import threading
import time
from pathlib import Path
from tempfile import NamedTemporaryFile

from backend.api.routes_dataset import THUMBNAIL_CACHE_DIR
from .inspection_writes import prediction_write
from .errors import ApiV2Error

CHANGED = "사진 파일이 바뀌었습니다. 사진을 다시 여십시오."
NOT_JUDGED = "저장된 파일이 검사한 사진과 달라 표시할 수 없습니다."
UNPROVEN = "저장된 파일이 검사한 사진인지 확인할 수 없어 표시하지 않습니다."
UNREADABLE = "이미지를 열 수 없습니다."
GONE = "서버에 보관한 사진 파일이 없습니다."
_contents = {}
_guard = threading.Lock()


def content_id(path):
    """The SHA-256 of a stored photo: part of the key of everything drawn from it.

    Read again only when the file may have changed: a write always moves the change time, and a file written within
    the last seconds could be written once more at the same one. Windows keeps no change time, so it reads always."""
    try:
        info = path.stat()
        stamp = info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns
        settled = os.name != "nt" and info.st_ctime_ns < time.time_ns() - 5 * 10 ** 9
        with _guard:
            found = _contents.get(str(path))
        if settled and found and found[0] == stamp:
            return found[1]
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
    except FileNotFoundError:
        raise ApiV2Error(422, "unreadable", GONE) from None
    except OSError:
        raise ApiV2Error(422, "unreadable", UNREADABLE) from None
    if settled:
        with _guard:
            if len(_contents) >= 8192:
                _contents.clear()
            _contents[str(path)] = stamp, digest
    return digest


def _seen(path):
    """``content_id`` of a file that was read before and did not change since. None: only reading it would tell."""
    try:
        info = path.stat()
    except OSError:
        return None
    with _guard:
        found = _contents.get(str(path))
    return found[1] if found and found[0] == (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns) else None


def pinned(path, content):
    """``content_id``, refused when the caller asks for another content than the file has now."""
    now = content_id(path)
    if content and content != now:
        raise ApiV2Error(409, "photo_changed", CHANGED)
    return now


def judged(root, item, content):
    """``pinned`` for a photo of an inspection, which keeps the digest of the bytes that were judged. A file with other bytes
    is not that photo, whether the caller asks for a content or not. The bytes themselves: ``judged_bytes`` with the answer."""
    from . import photo_tiles
    now = pinned(root / str(item["id"]), content)
    _only_judged(photo_tiles.recorded_digest(root, item["id"]), now)
    return now


class Unproven(ApiV2Error):
    """Nothing says which bytes were judged, or two records disagree. The file itself may be the photo."""

    def __init__(self):
        super().__init__(409, "photo_changed", UNPROVEN)


def judged_bytes(root, pid, db=None, *, content=None):
    """THE ONE HAND that gives out the bytes of a judged photo: for a picture, a copy, a report, an explanation. What was
    compared with the records is what the caller gets, so nobody opens the path again. 409 when they are not the judged ones
    (``Unproven``: nobody can tell), or not the ones that ``content`` names. FileNotFoundError: there is no file.
    ``db``: the open inspection of the caller."""
    from . import photo_tiles
    recorded = photo_tiles.recorded_digest(root, pid, db)
    data = (root / str(pid)).read_bytes()
    now = hashlib.sha256(data).hexdigest()
    _only_judged(recorded, now)
    if content and content != now:
        raise ApiV2Error(409, "photo_changed", CHANGED)
    return data


def refusals(root, pids, db, *, read=True):
    """{photo: what ``judged_bytes`` would raise, or None}. For a list: a file is read again only when it may have changed.
    ``read=False``: no file is read. One with other bytes is found once somebody has opened the photo and was refused."""
    from . import photo_tiles
    found = {}
    for pid, recorded in photo_tiles.recorded_digests(db, root, pids).items():
        path, found[pid] = root / str(pid), None
        try:
            if not path.is_file():
                raise FileNotFoundError(path)
            now = content_id(path) if read else _seen(path)
            if now or recorded == photo_tiles.NONE_MATCHES:
                _only_judged(recorded, now)
        except (ApiV2Error, OSError) as exc:
            found[pid] = exc
    return found


def shown_bytes(root, pid, content):
    """``judged_bytes`` for a picture that is drawn from ``content``."""
    try:
        return judged_bytes(root, pid, content=content)
    except OSError:
        raise ApiV2Error(422, "unreadable", UNREADABLE) from None


def _only_judged(recorded, now):
    from .photo_tiles import NONE_MATCHES
    if recorded == NONE_MATCHES:
        raise Unproven()
    if recorded is not None and recorded != now:   # None: from before the digest was recorded, shown as before
        raise ApiV2Error(409, "photo_changed", NOT_JUDGED)


def headers(content, wanted):
    """An address that names the content can be kept; any other one is asked again, so a replaced photo is noticed."""
    return {"Cache-Control": "private, max-age=3600" if wanted else "private, no-cache", "X-Photo-Content": content}


def cached(key, render):
    digest = hashlib.sha256(key.encode()).hexdigest()
    path = THUMBNAIL_CACHE_DIR / f"v2-{digest}.jpg"
    try:
        return path.read_bytes()
    except FileNotFoundError:
        data = render()
        write(path, data)
        return data


def write(path, data):
    with prediction_write():
        _write(path, data)


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(data)
            file.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def mask_path(project_root, model_id, key):
    if not re.fullmatch("[a-f0-9]{64}", key):
        raise ValueError("Invalid mask digest")
    scope = hashlib.sha256(f"{project_root.resolve()}:{model_id}".encode()).hexdigest()
    return THUMBNAIL_CACHE_DIR / f"v2-{scope}-{key}.png"


MASK_LIMIT = (2560, 2560)


def save_mask(project_root, model_id, image, *, record=None):
    """``record``: text entries kept inside the PNG, so that they live and are deleted with it."""
    import io
    from PIL import Image, PngImagePlugin

    info = PngImagePlugin.PngInfo() if record else None
    for key, value in (record or {}).items():
        info.add_text(key, value)

    image.thumbnail(MASK_LIMIT, Image.Resampling.NEAREST)
    out = io.BytesIO()
    image.save(out, "PNG", pnginfo=info)
    return _store_mask(project_root, model_id, out.getvalue())


def save_encoded_mask(project_root, model_id, png, size):
    """save_mask for an overlay this process just encoded with ``Image.fromarray(...).save(out, "PNG")``.

    Decoding such a PNG and encoding it again with the same settings gives the same bytes, so when no reduction is
    needed the bytes are stored as they are: the same file and key as save_mask, without the second encoding."""
    if size[0] > MASK_LIMIT[0] or size[1] > MASK_LIMIT[1]:
        import io
        from PIL import Image

        with Image.open(io.BytesIO(png)) as image:
            return save_mask(project_root, model_id, image)
    return _store_mask(project_root, model_id, png)


def _store_mask(project_root, model_id, data):
    key = hashlib.sha256(data).hexdigest()
    path = mask_path(project_root, model_id, key)
    if not path.is_file() or path.read_bytes() != data:
        write(path, data)
    return key


def read_intact(path, key):
    """The bytes of a stored map, or None when they are gone or are no longer the ones its key names.

    ``key`` is the start of the SHA-256 of the map. A changed map is not shown; the next photo that draws the same
    map stores it again."""
    if path.is_symlink() or not path.is_file():
        return None
    data = path.read_bytes()
    return data if hashlib.sha256(data).hexdigest().startswith(key) else None


# One global budget for classification maps. The first hash matches model_cache_files.
MAP_COUNT = 1024
MAP_BYTES = 64 * 1024 * 1024


def map_path(root, model_id, key):
    digest = hashlib.sha256(key.encode()).hexdigest()
    return mask_path(root, model_id, digest).with_suffix(".map.png")


def write_map(path, data):
    if len(data) > MAP_BYTES or MAP_COUNT < 1:
        raise OSError("map exceeds cache budget")
    files = []
    size = len(data)
    for other in path.parent.glob("v2-*.map.png"):
        if other == path or other.is_symlink():
            continue
        try:
            stat = other.stat()
        except FileNotFoundError:
            continue
        size += stat.st_size
        files.append((stat.st_mtime_ns, other, stat.st_size))
    count = len(files) + 1
    for _, other, length in sorted(files):
        if count <= MAP_COUNT and size <= MAP_BYTES:
            break
        other.unlink(missing_ok=True)
        count -= 1
        size -= length
    write(path, data)
