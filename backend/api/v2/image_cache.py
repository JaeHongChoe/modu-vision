"""Atomic, content-addressed derivatives in the server thumbnail cache."""

import hashlib
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

from backend.api.routes_dataset import THUMBNAIL_CACHE_DIR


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
