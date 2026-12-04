"""Preview and atomically apply external labels without dereferencing dataset paths."""
import base64
from collections import Counter
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
import hashlib
import io
import json
import math
import os
import stat
import shutil
import tempfile
import time
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
from typing import Literal
from xml.etree import ElementTree

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
import numpy as np
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, ValidationError
import yaml

from backend.assistant.catalogue import policy
from . import labelme, receiving, routes, segmentation, store
from backend.engine.oriented_geometry import RotatedBox, minimum_box, mask_box
from .errors import ApiV2Error, not_found
from .original_input import require_original
from .response_models import JobResponse

router = APIRouter(prefix="/projects/{project_id}")
Format = Literal["coco", "yolo", "voc", "folders", "labelme", "dota", "yolo_obb"]
STAGE_SECONDS = 30 * 60
STAGE_BYTES = 256 * 1024**2


class LabelImport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    format: Format
    reviewed: bool
    firstCornerAtHead: bool = False
    mapping: dict[str, str | None] = Field(default_factory=dict)
    previewToken: str | None = None
    jobId: str | None = None
    folder: str | None = None


class LabelPreview(BaseModel):
    previewToken: str
    photos: int
    labelsPerClass: dict[str, int]
    unmatchedFiles: list[str]
    boxesOutsideImage: list[str]
    boxesClipped: int
    clippedFiles: list[str]
    boxesDropped: int
    emptyLabels: list[str]
    duplicatePhotos: list[str]
    classCollisions: dict[str, str]


class LabelImportResult(BaseModel):
    preview: LabelPreview
    job: JobResponse | None


def staging_key(request, token):
    actor = getattr(request.state, "team_actor", {}).get("username", "process-token")
    return hashlib.sha256(json.dumps([actor, token]).encode()).hexdigest()


def prune_staging(base, now):
    live = []
    for path in base.iterdir():
        if path.is_symlink() or not path.is_dir():
            continue
        if path.stat().st_mtime + STAGE_SECONDS <= now:
            shutil.rmtree(path)
        else:
            live.append(path)
    return live


def stage_upload(request, project, token, entries, checkpoint):
    base = store.v2_dir(project) / "label-staging"
    base.mkdir(mode=0o700, exist_ok=True)
    target = base / staging_key(request, token)
    live = prune_staging(base, time.time())
    if target in live:
        os.utime(target)
        return
    from .lifecycle import check_space
    check_space(base)
    used = sum(file.stat().st_size for path in live for file in path.iterdir() if file.is_file())
    with tempfile.TemporaryDirectory(dir=base) as scratch:
        pending = Path(scratch) / "files"
        pending.mkdir(mode=0o700)
        paths = []
        for index, (path, upload) in enumerate(entries):
            checkpoint()
            data = read(upload)
            used += len(data)
            if used > STAGE_BYTES:
                raise ApiV2Error(413, "label_staging_full", "미리보기 보관 용량을 초과했습니다.")
            (pending / str(index)).write_bytes(data)
            paths.append(str(path))
        (pending / "paths.json").write_text(json.dumps(paths), encoding="utf-8")
        checkpoint()
        pending.rename(target)


class StagedLabelApply(LabelImport):
    previewToken: str = Field(pattern=r"^[a-f0-9]{64}$")


def apply_staged(request, project, body, jid):
    with store.project_lock(project):
        base = store.v2_dir(project) / "label-staging"
        target = base / staging_key(request, body.previewToken)
        if not base.is_dir() or target not in prune_staging(base, time.time()):
            raise ApiV2Error(409, "preview_expired", "미리보기 업로드를 다시 실행하십시오.")
        paths = json.loads((target / "paths.json").read_text(encoding="utf-8"))
        def entries():
            for index, path in enumerate(paths):
                # The existing planner revisits files, so keep each staged source seekable.
                yield store.safe_relative_path(path), SimpleNamespace(file=StagedFile(target / str(index)))
        result = run(request, project, body, list(entries()), jid)
        shutil.rmtree(target, ignore_errors=True)
        return result


class StagedFile:
    """Seekable staging source that opens a descriptor only during a read."""

    def __init__(self, path):
        self.path = path
        self.position = 0

    def seek(self, offset, whence=0):
        with self.path.open("rb") as file:
            file.seek(self.position)
            self.position = file.seek(offset, whence)
        return self.position

    def tell(self):
        return self.position

    def read(self, size=-1):
        with self.path.open("rb") as file:
            file.seek(self.position)
            data = file.read(size)
            self.position = file.tell()
        return data


def invalid(path, message="이름표의 형식 또는 사진 크기를 확인하십시오."):
    return ApiV2Error(422, "invalid_labels", message, details={"relativePath": str(path)})


def read(upload):
    upload.file.seek(0)
    data = upload.file.read(routes.MAX_FILE_BYTES + 1)
    if len(data) > routes.MAX_FILE_BYTES:
        raise ValueError("file too large")
    return data


def rle_counts(value, pixels):
    if isinstance(value, list):
        counts = value
    else:
        counts = []
        number = shift = 0
        for char in value:
            code = ord(char) - 48
            if not 0 <= code <= 63 or shift > 35:
                raise ValueError("invalid RLE")
            number |= (code & 31) << shift
            shift += 5
            if code & 32:
                continue
            if code & 16:
                number -= 1 << shift
            counts.append(number + (counts[-2] if len(counts) > 2 else 0))
            number = shift = 0
        if shift:
            raise ValueError("truncated RLE")
    if any(type(n) is not int or n < 0 for n in counts) or sum(counts) != pixels:
        raise ValueError("invalid RLE lengths")
    return counts


def decode_rle(value, size):
    w, h = size
    if value["size"] != [h, w]:
        raise ValueError("RLE size mismatch")
    counts = rle_counts(value["counts"], w * h)
    return np.repeat(np.arange(len(counts), dtype=np.uint8) % 2, counts).reshape((h, w), order="F")


def match_image(path, token, images):
    name = store.safe_relative_path(token)
    for candidate in (path.parent / name, name):
        if candidate in images:
            return candidate
    return None


def coco(path, raw, images, rows, unmatched):
    doc = json.loads(raw)
    if not isinstance(doc, dict) or not {"images", "categories", "annotations"} <= doc.keys():
        unmatched.add(str(path))
        return
    classes = {c["id"]: store.clean_label(c["name"]) for c in doc["categories"]}
    ids = {}
    for item in doc["images"]:
        name = match_image(path, item["file_name"], images)
        if item["id"] in ids or (name is not None and name in rows):
            raise ValueError("duplicate COCO image")
        ids[item["id"]] = name
        if name is None:
            unmatched.add(item["file_name"])
        else:
            if images[name] != (item["width"], item["height"]):
                raise ValueError("image size mismatch")
            rows[name] = []
    for item in doc["annotations"]:
        name = ids[item["image_id"]]
        if name is None:
            continue
        shape = item.get("segmentation")
        if shape and not isinstance(shape, (list, dict)):
            raise ValueError("invalid segmentation")
        polygons = []
        if isinstance(shape, list):
            for poly in shape:
                if len(poly) < 6 or len(poly) % 2:
                    raise ValueError("invalid polygon")
                polygons.append(list(zip(poly[::2], poly[1::2])))
        box = item.get("bbox")
        if box and len(box) == 5:
            cx, cy, w, h, angle = box
            if h > w:
                w, h, angle = h, w, angle + 90
            r = RotatedBox(cx=cx, cy=cy, width=w, height=h, angle=(angle+90)%180-90)
            polygons = [r.corners().tolist()]
            box = None
        rows[name].append((classes[item["category_id"]], box, polygons, shape if isinstance(shape, dict) else None))


def paired(path, images, *, voc_name=None):
    stem = path.with_suffix("")
    candidates = {stem}
    for i, component in enumerate(stem.parts[:-1]):
        if component in ("labels", "Annotations", "labelTxt"):
            replacement = "images" if component in ("labels", "labelTxt") else "JPEGImages"
            candidates.add(PurePosixPath(*stem.parts[:i], replacement, *stem.parts[i + 1:]))
    matches = [p for p in images if p.with_suffix("") in candidates]
    if len(matches) > 1:
        raise ValueError("ambiguous image")
    return matches[0] if matches else (match_image(path, voc_name, images) if voc_name else None)


def names_for_yolo(entries):
    yaml_paths = [p for p in entries if p.name in ("data.yaml", "data.yml")]
    classes_paths = [p for p in entries if p.name == "classes.txt"]
    selected = yaml_paths or classes_paths
    if len(selected) != 1:
        raise invalid("classes.txt", "classes.txt 또는 data.yaml 한 개가 필요합니다.")
    path = selected[0]
    raw = read(entries[path]).decode("utf-8-sig")
    if yaml_paths:
        names = yaml.safe_load(raw)["names"]
        if isinstance(names, dict):
            names = {int(index): name for index, name in names.items()}
        elif isinstance(names, list):
            names = dict(enumerate(names))
        else:
            raise ValueError("invalid YOLO names")
    else:
        names = dict(enumerate(raw.replace("\r\n", "\n").removesuffix("\n").split("\n")))
    return {i: store.clean_label(name) for i, name in names.items()}, set(selected + classes_paths)


def yolo(raw, names, size):
    w, h = size
    for line in raw.decode("utf-8-sig").splitlines():
        if not line.strip():
            continue
        cls, *values = line.split()
        cls = names[int(cls)]
        values = [float(v) for v in values]
        if len(values) == 4:
            x, y, bw, bh = values
            yield cls, [(x-bw/2)*w, (y-bh/2)*h, bw*w, bh*h], [], None
        elif len(values) >= 6 and len(values) % 2 == 0:
            yield cls, None, [[(x*w, y*h) for x, y in zip(values[::2], values[1::2])]], None
        else:
            raise ValueError("invalid YOLO label")


def voc(doc, size):
    if doc.find("size") is not None and (int(doc.findtext("size/width")), int(doc.findtext("size/height"))) != size:
        raise ValueError("image size mismatch")
    for obj in doc.findall("object"):
        x, y, right, bottom = [float(obj.findtext(f"bndbox/{key}")) for key in ("xmin", "ymin", "xmax", "ymax")]
        yield obj.findtext("name"), [x - 1, y - 1, right - x + 1, bottom - y + 1], [], None


def load_rows(entries, images, format):
    rows, unmatched, consumed = {}, set(), set()
    if format == "folders":
        for (path, _), (cls, _, _) in zip(entries.items(), routes._plan(list(entries.items()), None)):
            if path in images and cls:
                rows[path] = [(cls, None, [], None)]
    elif format == "labelme":
        for upload in entries.values():
            upload.file.seek(0)
        labels, consumed = labelme.annotations(list(entries.items()), routes.MAX_FILE_BYTES, clip_on_import=True)
        for path, data in labels.items():
            rows[path] = [(b["cls"], [b[k] for k in ("x","y","w","h")],
                           [s["points"]] if s["shape_type"] == "polygon" else [], None)
                          for b, s in zip(data["boxes"], data["labelmeShapes"], strict=True)]
    else:
        names = {}
        current = PurePosixPath("classes.txt")
        try:
            if format in ("yolo", "yolo_obb"):
                names, consumed = names_for_yolo(entries)
            for current, upload in entries.items():
                if format == "yolo" and current.name == "photos.json":
                    manifest = json.loads(read(upload))
                    if isinstance(manifest, list):
                        for record in manifest:
                            if not isinstance(record, dict) or "classId" not in record:
                                continue
                            name = match_image(current, record["file_name"], images)
                            if name is not None:
                                if name in rows:
                                    raise ValueError("multiple labels for one photo")
                                rows[name] = [(names[record["classId"]], None, [], None)]
                        consumed.add(current)
                    continue
                if current in consumed or current.suffix.lower() != {"coco": ".json", "voc": ".xml", "yolo": ".txt", "yolo_obb": ".txt", "dota": ".txt"}[format]:
                    continue
                raw = read(upload)
                consumed.add(current)
                if format == "coco":
                    coco(current, raw, images, rows, unmatched)
                    continue
                doc = ElementTree.fromstring(raw) if format == "voc" else None
                if doc is not None and doc.tag != "annotation":
                    raise ValueError("invalid VOC root")
                name = paired(current, images, voc_name=doc.findtext("filename") if doc is not None else None)
                if name is None:
                    unmatched.add(str(current))
                elif name in rows:
                    raise ValueError("multiple labels for one photo")
                elif format == "dota":
                    rows[name] = []
                    for line in raw.decode("utf-8-sig").splitlines():
                        if not line.strip() or line.startswith(("imagesource:", "gsd:")):
                            continue
                        values = line.split()
                        if len(values) not in (9,10):
                            raise ValueError("invalid DOTA row")
                        points = np.asarray(values[:8], dtype=float).reshape(4,2).tolist()
                        rows[name].append((values[8], None, [points], None))
                else:
                    rows[name] = list(voc(doc, images[name]) if doc is not None else yolo(raw, names, images[name]))
                    if format == "yolo_obb" and any(len(poly) != 1 or len(poly[0]) != 4 for _,_,poly,_ in rows[name]):
                        raise ValueError("YOLO OBB requires four corners")
        except (ValueError, KeyError, TypeError, OverflowError, AttributeError, ElementTree.ParseError, yaml.YAMLError) as exc:
            raise invalid(current) from exc
    unmatched.update(str(p) for p in entries if p not in consumed and p not in rows)
    return rows, unmatched


class DirectedPolygons(list):
    """Explicit optional head flags from our export manifest."""
    direction = None


def restore_directions(entries, images, rows):
    for path, upload in entries.items():
        if path.name != "photos.json":
            continue
        records = json.loads(read(upload))
        if not isinstance(records,list):
            continue
        for record in records:
            if not isinstance(record,dict) or "boxDirections" not in record:
                continue
            name = match_image(path, record["file_name"], images)
            if name not in rows:
                continue
            directions = record["boxDirections"]
            if not isinstance(directions,list) or len(directions)!=len(rows[name]):
                raise invalid(path)
            rebuilt = []
            for (cls,box,polygons,mask),d in zip(rows[name],directions):
                if d is not None and type(d) is not bool:
                    raise invalid(path)
                flagged = DirectedPolygons(polygons)
                flagged.direction = d
                rebuilt.append((cls,box,flagged,mask))
            rows[name] = rebuilt


def bounds(box, polygons, size):
    from backend.engine.data_workbench import _clip_polygon

    width, height = size
    clipped = False
    fitted = []
    for polygon in polygons:
        if any(not (math.isfinite(x) and math.isfinite(y)) for x, y in polygon):
            raise ValueError("non-finite polygon")
        if any(not (0 <= x <= width and 0 <= y <= height) for x, y in polygon):
            clipped = True
            polygon = _clip_polygon(polygon, (0, 0, width, height))
        if len(polygon) >= 3 and abs(sum(
            x1 * y2 - x2 * y1
            for (x1, y1), (x2, y2) in zip(polygon, polygon[1:] + polygon[:1])
        )) > 1e-7:
            fitted.append(polygon)
    if polygons and not fitted:
        raise ValueError("polygon outside or degenerate")
    if box is None and fitted:
        xs, ys = zip(*(point for polygon in fitted for point in polygon))
        box = [min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)]
    if box is not None:
        x, y, bw, bh = box
        if not all(math.isfinite(value) for value in (x, y, bw, bh, x + bw, y + bh)):
            raise ValueError("non-finite box")
        left, top, right, bottom = max(0, x), max(0, y), min(width, x + bw), min(height, y + bh)
        if right - left <= 1e-7 or bottom - top <= 1e-7:
            raise ValueError("box outside or degenerate")
        clipped |= max(abs(x - left), abs(y - top), abs(x + bw - right), abs(y + bh - bottom)) > 1e-7
        box = [left, top, right - left, bottom - top]
    return box, fitted if clipped else polygons, clipped


def photo_labels(task, size, mapped, reviewed, source, actor, ordered_head=False):
    data = dict(labelSource=source, reviewed=reviewed)
    if reviewed:
        data["reviewedBy"] = actor
    classes = list(dict.fromkeys(cls for cls, *_ in mapped))
    if task == "classification":
        if len(classes) > 1:
            raise ApiV2Error(422, "multiple_image_labels", "분류 사진당 하나의 이름표가 필요합니다. 이름을 합치거나 건너뛰십시오.")
        data["label" if reviewed else "pendingLabel"] = classes[0] if classes else None
        return data
    data["boxes"] = [
        dict(id=f"import-{i}", cls=cls, **dict(zip(("x","y","w","h"), box)),
             createdBy=actor, createdAt=datetime.now(timezone.utc).isoformat())
        for i, (cls, box, _, _) in enumerate(mapped) if box is not None
    ]
    if task == "detection":
        by_id = {b["id"]: b for b in data["boxes"]}
        for i, (_, _, polygons, bitmap) in enumerate(mapped):
            rotated = None
            if polygons:
                rotated = minimum_box([p for poly in polygons for p in poly],
                                      directed=source in ("dota", "yolo_obb") and ordered_head)
            elif bitmap is not None:
                rotated = mask_box(bitmap)
            if rotated and isinstance(polygons, DirectedPolygons):
                rotated = RotatedBox(**dict(rotated.model_dump(),direction=polygons.direction))
            if rotated:
                item = by_id[f"import-{i}"]
                item["rotated"] = rotated.model_dump(exclude_none=True)
                item.update(zip(("x","y","w","h"), rotated.envelope()))
    if any(box is None for _, box, _, _ in mapped):
        data.update(importedImageLabels=classes, reviewed=False)
        data.pop("reviewedBy", None)
    if task == "segmentation":
        w, h = size
        photo = dict(width=w,height=h)
        if len(classes) > 254:
            raise ApiV2Error(422, "invalid_mask_class", "마스크에 사용할 결함 종류가 너무 많습니다.")
        mask = np.zeros((h,w), dtype=np.uint8)
        for cls, box, polygons, bitmap in mapped:
            if bitmap is None and box is not None:
                x,y,bw,bh = box
                strokes = [
                    segmentation.Stroke(kind="polygon", cls=cls, points=poly) for poly in polygons
                ] or [segmentation.Stroke(kind="rectangle", cls=cls, points=[(x,y),(x+bw,y+bh)])]
                segmentation.render(photo, strokes, classes)
                with Image.open(io.BytesIO(base64.b64decode(photo["maskPng"]))) as image:
                    bitmap = np.asarray(image)
            if bitmap is not None:
                mask[bitmap != 0] = classes.index(cls) + 1
        out = io.BytesIO()
        Image.fromarray(mask).save(out, "PNG")
        photo.update(data)
        segmentation.replace_png(photo, base64.b64encode(out.getvalue()).decode("ascii"), classes, classes)
        data.update({k: photo[k] for k in ("maskPng","maskClasses","defectPixels")})
    return data


def plan(entries, state, task, options, actor, checkpoint, *, project_id=None):
    indexed, images, hashes = {}, {}, {}
    label_bytes = 0
    for path, upload in entries:
        checkpoint()
        if path in indexed:
            raise invalid(path, "상대 경로가 중복되었습니다.")
        indexed[path] = upload
        try:
            raw = read(upload)
            hashes[path] = hashlib.sha256(raw).hexdigest()
            if routes._importable_name(path.name) and not any(p.startswith(".") for p in path.parts):
                with Image.open(io.BytesIO(raw)) as image:
                    require_original(image)
                    w,h = image.size
                    if image.getexif().get(274, 1) != 1:
                        if options.format not in ("folders",):
                            raise ValueError("orientation must be normalized")
                        if image.getexif().get(274) in (5,6,7,8):
                            w,h = h,w
                    image.load()
                images[path] = (w,h)
            elif path.suffix.lower() in (".json", ".txt", ".xml", ".yaml", ".yml"):
                # Parse exactly the annotation bytes included in the preview fingerprint.
                label_bytes += len(raw)
                if label_bytes > STAGE_BYTES:
                    raise ApiV2Error(413, "too_large", "이름표 자료가 너무 큽니다.")
                indexed[path] = SimpleNamespace(file=io.BytesIO(raw))
        except (ValueError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
            raise invalid(path) from exc
    rows, unmatched = load_rows(indexed, images, options.format)
    if state.get("directionEnabled") and options.format in ("coco","labelme","dota","yolo_obb"):
        try:
            restore_directions(indexed, images, rows)
        except (KeyError,TypeError,ValueError) as exc:
            raise invalid("photos.json") from exc
    prior = {p.get("sha256") for p in state["photos"].values()}
    project_names = {c.casefold(): c for c in store.all_labels(state)}
    names = project_names.copy()
    collisions, outside, clipped_files, empty, duplicates = {}, Counter(), Counter(), [], []
    payload, totals = {}, Counter()
    for path, size in images.items():
        checkpoint()
        mapped = []
        for source, box, polygons, rle in rows.get(path, []):
            source = store.clean_label(source)
            target = options.mapping.get(source, source)
            if source.casefold() in project_names:
                collisions[source] = project_names[source.casefold()]
            if target is None:
                continue
            target = store.clean_label(target)
            if target.casefold() in project_names:
                collisions[source] = project_names[target.casefold()]
            target = names.setdefault(target.casefold(), target)
            try:
                bitmap = decode_rle(rle, size) if rle is not None else None
                if box is None and bitmap is not None and bitmap.any():
                    yy, xx = bitmap.nonzero()
                    box = [int(xx.min()), int(yy.min()), int(xx.max()-xx.min()+1), int(yy.max()-yy.min()+1)]
                box, polygons, clipped = bounds(box, polygons, size)
                if bitmap is not None and not bitmap.any():
                    outside[str(path)] += 1
                    continue
            except (ValueError, TypeError, KeyError, OverflowError) as exc:
                if rle is not None:
                    raise invalid(path) from exc
                outside[str(path)] += 1
                continue
            if clipped:
                clipped_files[str(path)] += 1
                if task == "detection":
                    polygons = []  # A clipped polygon cannot retain its original oriented rectangle.
            totals[target] += 1
            mapped.append((target, box, polygons, bitmap))
        if not mapped:
            empty.append(str(path))
        if hashes[path] in prior:
            duplicates.append(str(path))
        prior.add(hashes[path])
        try:
            payload[path] = photo_labels(task, size, mapped, options.reviewed and path in rows and str(path) not in outside,
                                         options.format, actor, options.firstCornerAtHead and state.get("directionEnabled", False))
        except ValueError as exc:
            raise invalid(path) from exc
        except ApiV2Error as exc:
            if exc.code != "multiple_image_labels" or options.previewToken is not None:
                raise
            unmatched.add(str(path))
            payload[path] = photo_labels(task, size, [], False, options.format, actor, options.firstCornerAtHead and state.get("directionEnabled", False))
    token = hashlib.sha256(json.dumps({
        "projectId": project_id,
        "directionEnabled": state.get("directionEnabled",False),
        "inputs": sorted((str(p), digest) for p,digest in hashes.items()),
        "options": options.model_dump(exclude={"previewToken","jobId"}),
        "project": sorted((p.get("sha256") or "", p.get("label") or "") for p in state["photos"].values()),
        "labels": sorted(store.all_labels(state)),
    }, sort_keys=True).encode()).hexdigest()
    report = LabelPreview(previewToken=token, photos=len(images), labelsPerClass=dict(totals),
                          unmatchedFiles=sorted(unmatched), boxesOutsideImage=sorted(outside),
                          boxesClipped=sum(clipped_files.values()), clippedFiles=sorted(clipped_files),
                          boxesDropped=sum(outside.values()),
                          emptyLabels=sorted(empty), duplicatePhotos=sorted(duplicates), classCollisions=collisions)
    return payload, hashes, report


@contextmanager
def server_entries(folder):
    config = os.environ.get("MODU_INSPECTION_FOLDERS")
    registered = json.loads(Path(config).read_text(encoding="utf-8")).get("input", {}) if config else {}
    root = registered.get(folder)
    if not root or not Path(root).is_absolute() or not Path(root).is_dir():
        raise not_found("등록 폴더")
    with ExitStack() as stack:
        entries = []
        root = Path(root).resolve()
        for directory, dirs, files, fd in os.fwalk(root, follow_symlinks=False):
            dirs[:] = sorted(d for d in dirs if not d.startswith("."))
            for name in sorted(files):
                if name.startswith("."):
                    continue
                relative = store.safe_relative_path(str(Path(directory, name).relative_to(root)))
                try:
                    handle = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
                except OSError:
                    continue
                stream = stack.enter_context(os.fdopen(handle, "rb"))
                if not stat.S_ISREG(os.fstat(handle).st_mode):
                    stream.close()
                    continue
                entries.append((relative, SimpleNamespace(file=stream)))
                if len(entries) > routes.MAX_FILES:
                    raise ApiV2Error(413, "too_many_files", "파일이 너무 많습니다.")
        yield entries


def run(request, project, options, entries, jid, *, stage=False):
    receiving.advance(project,jid,"indexing","queued")

    def checkpoint():
        receiving.advance(project,jid,"indexing","indexing")

    with store.project_lock(project):
        payload, hashes, report = plan(entries, store.read_state(project), project["task"], options,
                                       getattr(request.state, "team_actor", {}).get("username", "process-token"),
                                       checkpoint, project_id=project["id"])
        if options.previewToken is None:
            if stage:
                stage_upload(request, project, report.previewToken, entries, checkpoint)
            return {"preview": report.model_dump(), "job": None}
        if options.previewToken != report.previewToken:
            raise ApiV2Error(409, "preview_changed", "사진, 이름표 또는 프로젝트가 바뀌었습니다. 다시 미리보기를 실행하십시오.")
        receiving.advance(project,jid,"queued","indexing")
        accepted = [(p, upload) for p, upload in entries if p in payload]
        result = routes._import(request, project, accepted, None, None, jid, exchange=(payload, hashes))
        return {"preview": report.model_dump(), "job": result}


@router.post("/label-imports/folder", responses={200: {"model": LabelImportResult}}, openapi_extra=policy("write", LabelImport))
async def import_labels_folder(project_id: str, request: Request, body: LabelImport):
    project = routes._project(request)
    if not body.folder:
        raise ApiV2Error(422, "invalid_request", "등록 폴더 이름이 필요합니다.")

    def from_folder(jid):
        with server_entries(body.folder) as entries:
            return run(request, project, body, entries, jid)

    return await execute(project, body, "queued", lambda jid: run_in_threadpool(from_folder, jid))


@router.post("/label-imports", responses={200: {"model": LabelImportResult}}, openapi_extra=policy("upload", upload="files"))
async def import_labels(project_id: str, request: Request, options: str):
    project = routes._project(request)
    try:
        body = LabelImport.model_validate_json(options)
    except ValidationError as exc:
        raise ApiV2Error(422, "invalid_request", "options에 format과 reviewed를 지정하십시오.") from exc
    if body.folder:
        raise ApiV2Error(422, "invalid_request", "등록 폴더에는 folder 경로를 사용하십시오.")

    async def from_upload(jid):
        return await routes._receive_files(request, project, None, jid,
                                           handler=lambda entries: run(request, project, body, entries, jid, stage=True))

    return await execute(project, body, "receiving", from_upload)


@router.post("/label-imports/apply", responses={200: {"model": LabelImportResult}},
             openapi_extra=policy("write", StagedLabelApply))
async def import_staged_labels(project_id: str, request: Request, body: StagedLabelApply):
    project = routes._project(request)
    if body.folder:
        raise ApiV2Error(422, "invalid_request", "등록 폴더에는 folder 경로를 사용하십시오.")
    return await execute(project, body, "queued",
                         lambda jid: run_in_threadpool(apply_staged, request, project, body, jid))


async def execute(project, options, stage, operation):
    if project["task"] not in ("classification","detection","segmentation"):
        raise ApiV2Error(422, "unsupported_task", "분류, 검출, 영역 표시 프로젝트에서만 이름표를 가져올 수 있습니다.")
    jid = options.jobId or receiving.reserve(project)["id"]
    receiving.advance(project,jid,stage,"waiting")
    try:
        result = await operation(jid)
    except BaseException:
        if receiving.view(project, jid):
            receiving.finish(project,jid,False)
        raise
    receiving.finish(project,jid,True)
    return result
