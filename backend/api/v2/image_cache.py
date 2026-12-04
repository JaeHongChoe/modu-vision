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


def save_mask(project_root, model_id, image):
    import io
    from PIL import Image

    image.thumbnail((2560, 2560), Image.Resampling.NEAREST)
    out = io.BytesIO()
    image.save(out, "PNG")
    data = out.getvalue()
    key = hashlib.sha256(data).hexdigest()
    path = mask_path(project_root, model_id, key)
    if not path.is_file():
        write(path, data)
    return key
