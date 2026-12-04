"""Read LabelMe JSON sidecars paired with images in a browser folder upload."""

import json
import math
from collections import Counter
from pathlib import PurePosixPath

from PIL import Image

from backend.api.v2 import store
from backend.api.v2.errors import ApiV2Error


def annotations(entries, max_bytes, *, clip_on_import=False):
    files = dict(entries)
    path_counts = Counter(path for path, _ in entries)
    paired = {}
    consumed = set()
    for path, upload in entries:
        if path.suffix.lower() != ".json" or path.name.startswith("."):
            continue
        try:
            raw = upload.file.read(max_bytes + 1)
            if len(raw) > max_bytes:
                raise ValueError
            data = json.loads(raw)
            if not isinstance(data, dict) or "shapes" not in data:
                continue
            name = store.safe_relative_path(data["imagePath"]).name
            image = path.parent / name
            if image not in files:
                # Export folders may rename both files without updating imagePath.
                matches = [p for p in files if p.parent == path.parent and p.stem == path.stem
                           and p.suffix.lower() == PurePosixPath(name).suffix.lower()]
                if len(matches) != 1:
                    raise ValueError
                image = matches[0]
            if image in paired or path_counts[image] != 1:
                raise ValueError
            stream = files[image].file
            stream.seek(0)
            with Image.open(stream) as im:
                width, height = im.size
                if im.getexif().get(274, 1) != 1:
                    raise ValueError
            if (width, height) != (data["imageWidth"], data["imageHeight"]):
                raise ValueError
            shapes = data["shapes"]
            if not isinstance(shapes, list) or len(shapes) > 10000:
                raise ValueError
            boxes, original = [], []
            for index, shape in enumerate(shapes):
                kind, points = shape.get("shape_type", "polygon"), shape["points"]
                if not ((kind == "polygon" and len(points) >= 3) or
                        (kind == "rectangle" and len(points) == 2)):
                    raise ValueError
                for x, y in points:
                    if not (math.isfinite(x) and math.isfinite(y) and (clip_on_import or (0 <= x <= width and 0 <= y <= height))):
                        raise ValueError
                xs, ys = zip(*points)
                w, h = max(xs) - min(xs), max(ys) - min(ys)
                if not clip_on_import and (w <= 0 or h <= 0):
                    raise ValueError
                cls = store.clean_label(shape["label"])
                boxes.append(dict(id=f"labelme-{index}", cls=cls, x=min(xs), y=min(ys), w=w, h=h))
                original.append(dict(label=cls, shape_type=kind, points=points))
            consumed.add(path)
            paired[image] = dict(reviewed=True, boxes=boxes, labelmeShapes=original)
        except ApiV2Error as exc:
            if exc.code == "invalid_label":
                raise
            raise ApiV2Error(422, "invalid_labelme", "LabelMe 사진과 좌표를 확인하십시오.", details={"relativePath": path.as_posix()}) from exc
        except (AttributeError, OSError, KeyError, ValueError, TypeError, OverflowError,
                Image.DecompressionBombError) as exc:
            raise ApiV2Error(422, "invalid_labelme", "LabelMe 사진과 좌표를 확인하십시오.", details={"relativePath": path.as_posix()}) from exc
    return paired, consumed
