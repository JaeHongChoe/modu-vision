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
import re
import stat
import shutil
import tempfile
import time
import unicodedata
from functools import cache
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
from . import inspection_folders, labelme, read_form, receiving, routes, segmentation, store
from backend.engine.oriented_geometry import RotatedBox, minimum_box, mask_box
from .errors import ApiV2Error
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
    # An empty record alone does not prove that the operator checked the photo for defects.
    reviewEmpty: bool = False
    # Existing integrations add every photo. The browser requests skip unless the user opts in.
    duplicatePolicy: Literal["skip", "add", "attach"] = "add"
    firstCornerAtHead: bool = False
    mapping: dict[str, str | None] = Field(default_factory=dict)
    previewToken: str | None = None
    jobId: str | None = None
    folder: str | None = None


class LabelPreview(BaseModel):
    previewToken: str
    photos: int
    # Photos that a label file, record or class folder was found for (the rest come in without labels).
    matchedPhotos: int = 0
    eligiblePhotos: int = 0
    eligibleMatches: int = 0
    canAttach: bool = False
    sourceLabelsPerClass: dict[str, int] = Field(default_factory=dict)
    sourceFingerprint: str = ""
    reviewedPhotos: int = 0
    emptyRecords: list[str] = Field(default_factory=list)
    omittedPhotos: list[str] = Field(default_factory=list)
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


def valid_review(path, now):
    return not path.is_symlink() and path.is_file() and path.stat().st_mtime + STAGE_SECONDS > now


@cache
def _previewed():
    return tempfile.TemporaryDirectory(prefix="modu-label-preview-")


def staging(project):
    """Where a preview keeps its files until the labels are applied. A preview by the assistant leaves the project as it
    was, so its files wait in a private folder of this server process and are gone when it ends."""
    return Path(_previewed().name) / project["id"] if read_form.active() else store.v2_dir(project) / "label-staging"


def stage_upload(request, project, report, entries, checkpoint):
    base = staging(project)
    base.mkdir(mode=0o700, exist_ok=True)
    # One private source per actor, project and set of path/content hashes. Each
    # preview still expires separately and run() checks its options and project state.
    target = base / staging_key(request, "files:" + report.sourceFingerprint)
    review = "review-" + staging_key(request, report.previewToken)
    now = time.time()
    live = prune_staging(base, now)
    if target in live:
        checkpoint()
        for proof in target.glob("review-*"):
            if not valid_review(proof, now):
                proof.unlink()
        (target / review).touch()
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
            data = read(upload, path)
            used += len(data)
            if used > STAGE_BYTES:
                raise ApiV2Error(413, "label_staging_full", "이 프로젝트의 미리보기 임시 보관 한도(256 MiB)를 넘습니다.")
            (pending / str(index)).write_bytes(data)
            paths.append(str(path))
        (pending / "paths.json").write_text(json.dumps(paths), encoding="utf-8")
        checkpoint()
        (pending / review).touch()
        pending.rename(target)


class StagedLabelApply(LabelImport):
    previewToken: str = Field(pattern=r"^[a-f0-9]{64}$")


def apply_staged(request, project, body, jid):
    with store.project_lock(project):
        key = staging_key(request, body.previewToken)
        now = time.time()
        with read_form.collecting():
            previewed = staging(project)
        live = [path for base in (previewed, staging(project)) if base.is_dir() for path in prune_staging(base, now)]
        # A preview made before an upgrade uses the preview key for the directory.
        target = next((path for path in live if path.name == key or valid_review(path / ("review-" + key), now)), None)
        if target is None:
            raise ApiV2Error(409, "preview_expired", "미리보기 업로드를 다시 실행하십시오.")
        paths = json.loads((target / "paths.json").read_text(encoding="utf-8"))
        def entries():
            for index, path in enumerate(paths):
                # The existing planner revisits files, so keep each staged source seekable.
                yield store.safe_relative_path(path), SimpleNamespace(file=SeekableSource(target / str(index)))
        result = run(request, project, body, list(entries()), jid)
        shutil.rmtree(target, ignore_errors=True)
        return result


class SeekableSource:
    """Keep descriptors bounded even when a folder contains thousands of sources."""

    def __init__(self, path):
        self.path = path
        self.position = 0

    def open_binary(self):
        return self.path.open("rb")

    def seek(self, offset, whence=0):
        with self.open_binary() as file:
            file.seek(self.position)
            self.position = file.seek(offset, whence)
        return self.position

    def tell(self):
        return self.position

    def read(self, size=-1):
        with self.open_binary() as file:
            file.seek(self.position)
            data = file.read(size)
            self.position = file.tell()
        return data


def invalid(path, message="이름표의 형식 또는 사진 크기를 확인하십시오."):
    return ApiV2Error(422, "invalid_labels", message, details={"relativePath": str(path)})


FOREIGN_LABEL = "이 형식은 지원하지 않습니다. 해당 도구에서 COCO 또는 YOLO로 내보낸 뒤 그 파일을 가져오십시오."
STUDIO_VALUES = ("rectanglelabels", "polygonlabels", "brushlabels", "keypointlabels", "ellipselabels", "polylinelabels")


def looks_like_label_studio(value):
    """A Label Studio JSON or JSON-MIN export: tasks with annotation results, or rows of its value keys."""
    for task in value if isinstance(value, list) else [value]:
        if not isinstance(task, dict):
            continue
        for key in ("annotations", "completions", "predictions"):
            if isinstance(task.get(key), list) and any(
                    isinstance(row, dict) and isinstance(row.get("result"), list) for row in task[key]):
                return True
        if any(isinstance(rows, list) and any(isinstance(row, dict) and any(k in row for k in STUDIO_VALUES)
                                                for row in rows) for rows in task.values()):
            return True
    return False


def label_xml(raw):
    """No label format declares entities. One declared text, repeated, makes a small file fill the memory. The parser
    also reads UTF-16; every other encoding it accepts writes these characters as ASCII does."""
    text = raw.replace(b"\0", b"") if b"\0" in raw else raw
    if b"<!DOCTYPE" in text or b"<!ENTITY" in text:
        raise ValueError("label XML with a document type")
    return ElementTree.fromstring(raw)


def looks_like_cvat(raw):
    try:
        root = label_xml(raw)
    except ElementTree.ParseError:
        return False
    return root.tag == "annotations" and any(child.tag in ("version", "meta", "image", "track") for child in root)


def refuse_foreign(path, raw):
    """Label Studio and CVAT files are refused in every format, so they never pass as photos without labels."""
    suffix = path.suffix.lower()
    if suffix == ".json" and (b'"result"' in raw or b'labels"' in raw):
        try:
            foreign = looks_like_label_studio(json.loads(raw))
        except (ValueError, RecursionError):
            foreign = False
    else:
        foreign = suffix == ".xml" and b"<annotations" in raw and looks_like_cvat(raw)
    if foreign:
        raise ApiV2Error(422, "invalid_labels", FOREIGN_LABEL,
                         details={"relativePath": str(path), "reason": "unsupported_format"})


def comparable_label(name):
    """Folded only to find look-alike spellings. Stored and listed names keep the exact spelling."""
    return unicodedata.normalize("NFKC", name).strip().casefold()


def read(upload, path=None):
    upload.file.seek(0)
    data = upload.file.read(routes.MAX_FILE_BYTES + 1)
    if len(data) > routes.MAX_FILE_BYTES:
        if path is not None:
            raise ApiV2Error(422, "invalid_labels", "사진과 이름표 파일은 각각 50 MiB까지 가져올 수 있습니다.",
                             details={"relativePath": str(path), "reason": "file_too_large"})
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


class Images(dict):
    """Uploaded photos (relative path -> size) with lazy indexes by file name and by stem for name-only matching."""

    def _index(self, attr, key):
        index = self.__dict__.get(attr)
        if index is None or index[0] != len(self):
            groups = {}
            for p in self:
                groups.setdefault(key(p), []).append(p)
            index = self.__dict__[attr] = (len(self), groups)
        return index[1]

    def unique(self, attr, key, value):
        found = self._index(attr, key).get(value, ())
        return found[0] if len(found) == 1 else None


def unique_name(images, name):
    """The one uploaded photo with this file name (case-insensitive), or None when there is none or several."""
    if isinstance(images, Images):
        return images.unique("by_name", lambda p: p.name.casefold(), name.casefold())
    found = [p for p in images if p.name.casefold() == name.casefold()]
    return found[0] if len(found) == 1 else None


def match_image(path, token, images):
    """The uploaded photo a label record names.

    Other tools write the photo's path as they saw it on their own disk (another folder, an absolute path, Windows
    separators), so after the exact relative path this falls back to the file name alone when exactly one uploaded
    photo has it. The fallback only compares against the uploaded photos and never touches the file system.
    """
    try:
        name = store.safe_relative_path(token)
    except ApiV2Error:
        name = None
    if name is not None:
        for candidate in (path.parent / name, name):
            if candidate in images:
                return candidate
    if not isinstance(token, str):
        return None
    base = token.replace("\\", "/").rsplit("/", 1)[-1]
    if base in ("", ".", ".."):
        return None
    return unique_name(images, base)


def coco(path, raw, images, rows, unmatched):
    doc = json.loads(raw)
    if not isinstance(doc, dict) or not {"images", "categories", "annotations"} <= doc.keys():
        unmatched.add(str(path))
        return
    classes = {c["id"]: c["name"] for c in doc["categories"]}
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
    if matches:
        return matches[0]
    if voc_name:
        return match_image(path, voc_name, images)
    # A label file in an unrelated folder: pair it with the one photo of the same stem, if there is exactly one.
    if isinstance(images, Images):
        return images.unique("by_stem", lambda p: p.stem.casefold(), stem.name.casefold())
    return None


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
    return {i: name for i, name in names.items()}, set(selected + classes_paths)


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
                doc = label_xml(raw) if format == "voc" else None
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
    # A photo without a label is reported once, as an empty label (plan()), not again here as an unmatched file.
    unmatched.update(str(p) for p in entries if p not in consumed and p not in rows and p not in images)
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
        if mapped and not data["defectPixels"]:
            data["reviewed"] = False
            data.pop("reviewedBy", None)
    return data


def attachment_targets(request, project, state, images, hashes, rows, incoming, prior, checkpoint):
    """Offer a label-only operation when the entire set maps one-to-one to untouched originals."""
    if (project["task"] not in ("detection", "segmentation") or not images
            or any(p not in rows or prior[hashes[p]] != 1 or incoming[hashes[p]] != 1 for p in images)):
        return {}
    from . import access, prelabel

    actor = getattr(request.state, "team_actor", None)
    by_digest = {p.get("sha256"): pid for pid, p in state["photos"].items()}
    targets = {}
    for path, size in images.items():
        checkpoint()
        digest = hashes[path]
        pid = by_digest[digest]
        photo = state["photos"][pid]
        if (photo.get("name") != path.name or (photo.get("width"), photo.get("height")) != size
                or photo.get("revision") != 0 or photo.get("reviewed") is not False
                or any(photo.get(k) for k in ("label", "labelSource", "split", "boxes", "maskPng", "maskClasses",
                                              "importedImageLabels", "pendingLabel", "reviewedBy", "reviewedAt",
                                              "smartProposal", "smartSeed"))
                or pid in state.get("expertFlags", {}) or digest in state.get("fieldHoldout", {})
                or not access.can_delete_photo(state, actor, photo)):
            return {}
        try:
            access.check_photo_claim(request, state, pid)
            prelabel.require_separate_confirmation(project, state, pid)
            original = store.photo_path(project, photo)
            if (original.is_symlink() or original.parent.is_symlink() or not original.is_file()
                    or store.sha256_file(original) != digest):
                return {}
        except (ApiV2Error, OSError):
            return {}
        targets[path] = pid
    return targets


def attach_labels(request, project, state, jid, payload, targets):
    """Commit under the same project lock as the repeated preview. No existing photo is an import undo target."""
    started = time.time_ns()
    routes._refuse_while_busy(request, project, "이름표를 추가", allow_uploads=True)
    for path, annotation in payload.items():
        photo = state["photos"][targets[path]]
        photo.update(annotation, revision=photo["revision"] + 1)
        if annotation["reviewed"]:
            photo["reviewedAt"] = time.time()
        routes.register_imported_classes(state, annotation)
    receiving.advance(project, jid, "committing", "indexing")
    store.add_job(state, jid, "import", added=0, skipped=[], kept=[], receivedPaths=[], attached=len(targets),
                  finalized=True, last_state="done", started_ns=started, finished_ns=time.time_ns())
    store.write_state(project, state)
    return {**routes._job_view(request, project, jid, state["jobs"][jid]),
            "idempotentReplay": False, "inputChanges": routes._input_changes(project, state)}


def plan(entries, state, project, options, request, checkpoint, *, folder_revision=None):
    task = project["task"]
    actor = getattr(request.state, "team_actor", {}).get("username", "process-token")
    indexed, images, hashes = {}, Images(), {}
    label_bytes = 0
    for path, upload in entries:
        checkpoint()
        if path in indexed:
            raise invalid(path, "상대 경로가 중복되었습니다.")
        indexed[path] = upload
        try:
            raw = read(upload, path)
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
                    raise ApiV2Error(413, "too_large", "이름표 파일 합계가 256 MiB를 넘습니다.",
                                     details={"scope": "labels", "limitBytes": STAGE_BYTES})
                refuse_foreign(path, raw)
                indexed[path] = SimpleNamespace(file=io.BytesIO(raw))
        except (ValueError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
            raise invalid(path) from exc
    rows, unmatched = load_rows(indexed, images, options.format)
    if state.get("directionEnabled") and options.format in ("coco","labelme","dota","yolo_obb"):
        try:
            restore_directions(indexed, images, rows)
        except (KeyError,TypeError,ValueError) as exc:
            raise invalid("photos.json") from exc
    prior = Counter(p.get("sha256") for p in state["photos"].values())
    incoming = Counter(hashes[p] for p in images)
    targets = attachment_targets(request, project, state, images, hashes, rows, incoming, prior, checkpoint)
    if options.duplicatePolicy == "attach" and not targets:
        raise ApiV2Error(409, "preview_changed", "기존 사진과 이름표 상태를 확인한 뒤 다시 미리보기를 실행하십시오.")
    source_counts = Counter()
    project_labels = set(store.all_labels(state))
    project_names = {comparable_label(c): c for c in project_labels}
    names = project_names.copy()
    collisions, outside, clipped_files, empty, duplicates = {}, Counter(), Counter(), [], []
    payload, totals = {}, Counter()
    empty_records, omitted_photos = [], []
    ignored = {path for path in images if options.duplicatePolicy == "skip"
               and (prior[hashes[path]] or incoming[hashes[path]] > 1)}
    # Every spelling that would end up in the project, folded to find look-alikes (LF-1, LF-2).
    # A file's spelling is compared before its spaces are stripped; a mapped label counts by its new name.
    spellings = {}
    for name in project_labels:
        spellings.setdefault(comparable_label(name), set()).add(name)
    for path in images:
        for source, *_ in rows.get(path, []):
            if not isinstance(source, str):
                raise invalid(path)
            store.clean_label(source)  # Also on skipped duplicates: the preview lists every spelling.
            kept = options.mapping.get(source, source)
            if kept is not None and path not in ignored:
                kept = kept if source not in options.mapping else store.clean_label(kept)
                spellings.setdefault(comparable_label(kept), set()).add(kept)
    for path, size in images.items():
        checkpoint()
        # Repeated input bytes can have contradictory annotations. Do not silently choose the first file.
        duplicate = prior[hashes[path]] or incoming[hashes[path]] > 1
        if duplicate:
            duplicates.append(str(path))
        ignore = path in ignored
        mapped = []
        skipped_label = lookalike = False
        for source, box, polygons, rle in rows.get(path, []):
            if not isinstance(source, str):
                raise invalid(path)
            source_counts[source] += 1
            if ignore:
                continue
            if source not in options.mapping:
                key = comparable_label(source)
                others = sorted(spellings[key] - {source})
                if source in project_labels:
                    collisions[source] = target = source  # Exactly the same name stays one class.
                elif others:
                    # Never merged without a mapping: the preview lists it and applying is refused.
                    collisions[source] = project_names.get(key, others[0])
                    lookalike = True
                    continue
                else:
                    target = names.setdefault(key, store.clean_label(source))
            else:
                target = options.mapping[source]
                if target is None:
                    skipped_label = True
                    continue
                target = store.clean_label(target)
                key = comparable_label(target)
                if target not in project_labels:
                    if key in project_names:
                        collisions[source] = project_names[key]
                    target = names.setdefault(key, target)
                else:
                    collisions[source] = target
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
        if ignore:
            continue
        if not mapped and not lookalike:
            empty.append(str(path))
        # Skipping a class can remove a real defect. Even a partially retained annotation
        # must be checked again. Only classification may select one of several labels.
        if task == "classification":
            complete = bool(mapped)
        else:
            if path in rows and not rows[path]:
                empty_records.append(str(path))
            if skipped_label:
                omitted_photos.append(str(path))
            complete = not skipped_label and (bool(mapped) or options.reviewEmpty)
        reviewed = options.reviewed and complete and path in rows and str(path) not in outside
        try:
            payload[path] = photo_labels(task, size, mapped, reviewed, options.format, actor,
                                         options.firstCornerAtHead and state.get("directionEnabled", False))
        except ValueError as exc:
            raise invalid(path) from exc
        except ApiV2Error as exc:
            if exc.code != "multiple_image_labels" or options.previewToken is not None:
                raise
            unmatched.add(str(path))
            payload[path] = photo_labels(task, size, [], False, options.format, actor, options.firstCornerAtHead and state.get("directionEnabled", False))
    fingerprint = hashlib.sha256(json.dumps(sorted((str(p), digest) for p, digest in hashes.items())).encode()).hexdigest()
    token = hashlib.sha256(json.dumps({
        "projectId": project["id"],
        **({"folderRevision": folder_revision} if folder_revision else {}),
        "directionEnabled": state.get("directionEnabled",False),
        "inputs": fingerprint,
        "targets": sorted((str(p), pid) for p, pid in targets.items()) if options.duplicatePolicy == "attach" else [],
        "options": options.model_dump(exclude={"previewToken","jobId"}),
        "project": sorted((p.get("sha256") or "", p.get("label") or "") for p in state["photos"].values()),
        "labels": sorted(store.all_labels(state)),
    }, sort_keys=True).encode()).hexdigest()
    report = LabelPreview(previewToken=token, photos=len(images), matchedPhotos=sum(p in rows for p in images),
                          eligiblePhotos=len(payload), eligibleMatches=sum(p in rows for p in payload),
                          sourceLabelsPerClass=dict(source_counts), canAttach=bool(targets), sourceFingerprint=fingerprint,
                          reviewedPhotos=sum(item["reviewed"] for item in payload.values()),
                          emptyRecords=sorted(empty_records), omittedPhotos=sorted(omitted_photos),
                          labelsPerClass=dict(totals),
                          unmatchedFiles=sorted(unmatched), boxesOutsideImage=sorted(outside),
                          boxesClipped=sum(clipped_files.values()), clippedFiles=sorted(clipped_files),
                          boxesDropped=sum(outside.values()),
                          emptyLabels=sorted(empty), duplicatePhotos=sorted(duplicates), classCollisions=collisions)
    return payload, hashes, report, targets


def visible_spaces(name):
    return re.sub(r"\s", "·", name)


def unmapped_lookalikes(options, report):
    """Spellings the preview listed as look-alikes that this request has not mapped."""
    pending = [f"‘{visible_spaces(source)}’ {report.sourceLabelsPerClass.get(source, 0)}개"
               for source, existing in sorted(report.classCollisions.items())
               if source != existing and source not in options.mapping]
    if pending:
        raise ApiV2Error(422, "label_spellings", "같게 보이는 이름표가 있어 가져오지 않았습니다. "
                         "각 철자의 새 이름을 정하거나 건너뛴 뒤 미리보기를 다시 실행하십시오. " + ", ".join(pending))


class RegisteredSource(SeekableSource):
    def __init__(self, root_fd, path):
        super().__init__(path)
        self.root_fd = root_fd

    @contextmanager
    def open_binary(self):
        # Keep every lookup anchored to the approved directory, including reads
        # for the final digest check after scanning the folder.
        with ExitStack() as stack:
            parent = self.root_fd
            try:
                for part in self.path.parts[:-1]:
                    parent = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
                    stack.callback(os.close, parent)
                fd = os.open(self.path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
                stream = stack.enter_context(os.fdopen(fd, "rb"))
                if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                    raise invalid(self.path)
            except OSError as exc:
                raise ApiV2Error(409, "preview_changed", "입력 폴더의 자료를 다시 확인하십시오.") from exc
            yield stream


@contextmanager
def server_entries(request, project, folder, *, preview=False):
    def unavailable(exc):
        raise ApiV2Error(422, "folder_unavailable", "서버에서 폴더와 파일을 모두 읽을 수 없습니다.") from exc

    with inspection_folders.label_input(request, project, folder, preview=preview) as (root_fd, revision):
        entries = []
        own = inspection_folders.own_folders(request)
        for directory, dirs, files, fd in os.fwalk(".", dir_fd=root_fd, follow_symlinks=False, onerror=unavailable):
            own.refuse(fd)
            dirs[:] = sorted(d for d in dirs if not d.startswith("."))
            for name in sorted(files):
                if name.startswith("."):
                    continue
                try:
                    if not stat.S_ISREG(os.stat(name, dir_fd=fd, follow_symlinks=False).st_mode):
                        continue
                except OSError as exc:
                    unavailable(exc)
                path = Path(directory) / name
                relative = store.safe_relative_path(str(path))
                entries.append((relative, SimpleNamespace(file=RegisteredSource(root_fd, path))))
                if len(entries) > routes.MAX_FILES:
                    raise ApiV2Error(413, "too_many_files", "파일이 너무 많습니다.")
        yield entries, revision


def run(request, project, options, entries, jid, *, stage=False, folder_revision=None):
    receiving.advance(project,jid,"indexing","queued")

    def checkpoint():
        receiving.advance(project,jid,"indexing","indexing")

    with store.project_lock(project):
        state = store.read_state(project)
        payload, hashes, report, targets = plan(entries, state, project, options, request, checkpoint,
                                                folder_revision=folder_revision)
        if options.previewToken is None:
            if stage:
                stage_upload(request, project, report, entries, checkpoint)
            return {"preview": report.model_dump(), "job": None}
        if options.previewToken != report.previewToken:
            raise ApiV2Error(409, "preview_changed", "사진, 이름표 또는 프로젝트가 바뀌었습니다. 다시 미리보기를 실행하십시오.")
        unmapped_lookalikes(options, report)
        if not payload and report.duplicatePhotos:
            raise ApiV2Error(409, "duplicates_only", "중복 사진을 제외하면 가져올 사진이 없습니다.")
        if project["task"] == "segmentation":
            # Allow preview so the operator can map a reserved source name to a usable one.
            segmentation.require_classes(report.labelsPerClass)
        if options.duplicatePolicy == "attach":
            result = attach_labels(request, project, state, jid, payload, targets)
        else:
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
        with server_entries(request, project, body.folder, preview=body.previewToken is None) as (entries, revision):
            return run(request, project, body, entries, jid, folder_revision=revision)

    return await execute(project, body, "queued", lambda jid: run_in_threadpool(from_folder, jid),
                         folder_request=request)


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


def require_label_task(project):
    if project["task"] not in ("classification","detection","segmentation"):
        raise ApiV2Error(422, "unsupported_task", "분류, 검출, 영역 표시 프로젝트에서만 이름표를 가져올 수 있습니다.")


async def execute(project, options, stage, operation, *, folder_request=None):
    require_label_task(project)
    jid = options.jobId or receiving.reserve(project)["id"]
    if folder_request is not None:
        def enqueue():
            # Publish the folder claim before the worker can queue behind another request.
            with inspection_folders.folder_claim(folder_request):
                receiving.advance(project, jid, stage, "waiting", folder=options.folder)
        await run_in_threadpool(enqueue)
    else:
        receiving.advance(project, jid, stage, "waiting")
    try:
        try:
            result = await operation(jid)
        finally:    # also after an error that came when the photos were stored
            await run_in_threadpool(inspection_folders.record_import, folder_request, project, options, jid)
    except BaseException:
        if receiving.view(project, jid):
            receiving.finish(project,jid,False)
        raise
    receiving.finish(project,jid,True)
    return result
