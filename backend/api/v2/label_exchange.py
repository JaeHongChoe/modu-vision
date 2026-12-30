"""Preview and atomically apply external labels without dereferencing dataset paths."""
import base64
from collections import Counter
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
import hashlib
import io
import json
import logging
import math
import os
import re
import stat
import shutil
import tempfile
import threading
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
from backend.engine import plain_yaml
from . import inspection_folders, label_names, labelme, read_form, receiving, routes, segmentation, store
from backend.engine.oriented_geometry import RotatedBox, minimum_box, mask_box
from .errors import ApiV2Error
from .original_input import require_original
from .response_models import JobResponse
from . import duplicate_labels, label_pairing, label_quality, label_requests, review_claims

router = APIRouter(prefix="/projects/{project_id}")
Format = Literal["coco", "yolo", "voc", "folders", "labelme", "dota", "yolo_obb"]
STAGE_SECONDS = 30 * 60
STAGE_BYTES = 256 * 1024**2
MASK_PIXELS_PER_PHOTO = 3_600_000_000  # 300 full-size masks on a 4,000 by 3,000 photo.
FAULTY_LISTED = 50
FOLDERS_LISTED = 200
FOLDER_ENTRIES = 2000


class LabelImport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    format: Format
    reviewed: bool
    # An empty record alone does not prove that the operator checked the photo for defects.
    reviewEmpty: bool = False
    # A photo the project already has gets the labels (attach), is left out (skip) or comes in a second time (add).
    duplicatePolicy: Literal["skip", "add", "attach"] = "attach"
    # Only with attach: labels from the files take the place of the labels a photo of the project already has.
    replaceExisting: bool = False
    # Labels a person confirmed are replaced only with this second choice as well.
    replaceConfirmed: bool = False
    # YOLO label files with a line that cannot be read, and their photos, stay out. Without it nothing is imported.
    leaveOutFaulty: bool = False
    firstCornerAtHead: bool = False
    mapping: dict[str, str | None] = Field(default_factory=dict)
    expectedNormalLabel: str | None = None
    previewToken: str | None = None
    jobId: str | None = None
    folder: str | None = None
    folderMark: str | None = None


class FaultyLine(BaseModel):
    file: str
    line: int
    reason: Literal["encoding", "class_number", "unknown_class", "value_count", "number", "corner_count"]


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
    # An export of this product: how its records were paired (exportedName, originalName, content, project).
    pairedBy: dict[str, int] = Field(default_factory=dict)
    changedPhotos: list[str] = Field(default_factory=list)
    ambiguousPhotos: list[str] = Field(default_factory=list)
    # Confirmed without a defect where the labels come from, and photos nobody had confirmed there.
    confirmedEmpty: list[str] = Field(default_factory=list)
    # Every photo the files know and draw nothing on. Only a record of this product says "confirmed without a defect".
    photosWithoutMarks: int = 0
    sourceUnconfirmed: list[str] = Field(default_factory=list)
    # Without a mark, and a record of this product says that nobody had confirmed them: no choice confirms them here.
    unconfirmedEmpty: list[str] = Field(default_factory=list)
    authorsKept: int = 0
    # Photos that are in the project already (the same file or the same pixels) and what attach does with them.
    existingPhotos: int = 0
    newPhotos: int = 0
    attachedPhotos: int = 0
    keptConfirmed: list[str] = Field(default_factory=list)
    keptUnconfirmed: list[str] = Field(default_factory=list)
    replacedPhotos: list[str] = Field(default_factory=list)
    replacedConfirmed: int = 0
    # Among replacedPhotos: the marks are deleted and the photo is stored as confirmed without a defect.
    clearedPhotos: list[str] = Field(default_factory=list)
    protectedPhotos: dict[str, str] = Field(default_factory=dict)
    repeatedPhotos: list[str] = Field(default_factory=list)
    # Names the project does not have, each waiting for "new" or "the same as".
    projectLabels: list[str] = Field(default_factory=list)
    newLabels: list[str] = Field(default_factory=list)
    faultyLines: list[FaultyLine] = Field(default_factory=list)
    faultyTotal: int = 0
    faultyFiles: int = 0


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


_staging_locks = {}


def staging_lock(project):
    """Keep a staged upload from expiring or being applied twice while its masks are drawn off the project lock."""
    return _staging_locks.setdefault(str(store.v2_dir(project)), threading.Lock())


def apply_staged(request, project, body, jid):
    with staging_lock(project):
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


def rle_runs(value, size):
    """The marked pixels of a mask as runs, counted down one column after the other: (first pixels, lengths)."""
    w, h = size
    if value["size"] != [h, w]:
        raise ValueError("RLE size mismatch")
    counts = np.asarray(rle_counts(value["counts"], w * h), dtype=np.int64)
    marked = counts[1::2] > 0
    return (np.cumsum(counts) - counts)[1::2][marked], counts[1::2][marked]


def rle_box(value, size):
    """[x, y, width, height] around the marked pixels, or None for a mask without one."""
    starts, lengths = rle_runs(value, size)
    if not len(starts):
        return None
    (left, top), (right, bottom) = np.divmod(starts, size[1]), np.divmod(starts + lengths - 1, size[1])
    whole = (left != right).any()   # a run goes over the foot of its column into the next one
    y, end = (0, size[1] - 1) if whole else (int(top.min()), int(bottom.max()))
    return [int(left[0]), y, int(right[-1] - left[0]) + 1, end - y + 1]


def decode_rle(value, size):
    """(first column, picture) of the columns that hold the marked pixels of a mask.

    It has a byte for every pixel, and some characters of a file can stand for a whole photo. So the labels of a photo are
    kept as they were read, and only the one that is being drawn is opened."""
    starts, lengths = rle_runs(value, size)
    left, right = starts[0] // size[1], (starts[-1] + lengths[-1] - 1) // size[1]
    begins = starts - left * size[1]
    counts = np.zeros(2 * len(starts) + 1, dtype=np.int64)   # as in the file, but for these columns alone
    counts[1::2] = lengths
    counts[2::2] = -(begins + lengths)
    counts[:-1:2] += begins
    counts[-1] += (right - left + 1) * size[1]
    marks = np.zeros(len(counts), dtype=np.uint8)
    marks[1::2] = 1
    return int(left), np.repeat(marks, counts).reshape((size[1], -1), order="F")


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


def category_names(path, pairs):
    names = {}
    for number, name in pairs:
        if number in names and names[number] != name:
            raise name_conflict(path, f"종류 번호 {number}에 ‘{names[number]}’와 ‘{name}’이 함께 있습니다.")
        names[number] = name
    return names


def coco(path, raw, images, rows, unmatched):
    doc = json.loads(raw)
    if not isinstance(doc, dict) or not {"images", "categories", "annotations"} <= doc.keys():
        unmatched.add(str(path))
        return
    classes = category_names(path, ((c["id"], c["name"]) for c in doc["categories"]))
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


def name_conflict(path, message):
    return ApiV2Error(422, "invalid_labels", f"‘{path}’ {message} 이름을 확인하십시오.",
                      details={"relativePath": str(path), "reason": "name_conflict"})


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
    by_file = matches[0] if matches else None
    named = match_image(path, voc_name, images) if voc_name else None
    # An unresolved inner name must not attach this XML to a remote folder by stem alone.
    if not by_file and (not voc_name or named) and isinstance(images, Images):
        by_file = images.unique("by_stem", lambda p: p.stem.casefold(), stem.name.casefold())
    if by_file and named and by_file != named:
        raise name_conflict(path, f"파일 이름은 ‘{by_file}’, XML 내용은 ‘{named}’ 사진을 가리킵니다.")
    return by_file or named


def names_for_yolo(entries):
    yaml_paths = [p for p in entries if p.name in ("data.yaml", "data.yml")]
    classes_paths = [p for p in entries if p.name == "classes.txt"]
    selected = yaml_paths or classes_paths
    if len(selected) != 1:
        raise invalid("classes.txt", "classes.txt 또는 data.yaml 한 개가 필요합니다.")
    path = selected[0]
    raw = read(entries[path])
    if len(raw) > plain_yaml.LARGEST:
        raise invalid(path, "종류 이름 파일은 256 KiB까지 가져올 수 있습니다.")
    raw = raw.decode("utf-8-sig")
    if yaml_paths:
        # SafeLoader normally drops duplicate mapping keys before we can check them.
        class CheckedLoader(plain_yaml.Loader):
            def construct_mapping(self, node, deep=False):
                self.flatten_mapping(node)
                return category_names(path, self.construct_pairs(node, deep=True))

        try:
            names = yaml.load(raw, Loader=CheckedLoader)["names"]
        except plain_yaml.Refers:
            raise invalid(path, "종류 이름 파일에 다른 줄을 참조하는 표기(&, *, <<)가 있습니다. 이름을 그대로 적어 다시 가져오십시오.") from None
        if isinstance(names, dict):
            names = category_names(path, ((int(index), name) for index, name in names.items()))
        elif isinstance(names, list):
            names = dict(enumerate(names))
        else:
            raise ValueError("invalid YOLO names")
    else:
        names = dict(enumerate(raw.replace("\r\n", "\n").removesuffix("\n").split("\n")))
    if yaml_paths:
        for other in classes_paths:
            text = read(entries[other]).decode("utf-8-sig").replace("\r\n", "\n").removesuffix("\n")
            category_names(other, [*names.items(), *enumerate(text.split("\n"))])
    return names, set(selected + classes_paths)


def yolo_faults(raw, names, corners):
    """[(line number, what is wrong)] of a YOLO file. Line 0 stands for the whole file."""
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return [(0, "encoding")]
    faults = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        cls, *values = line.split()
        try:
            known = int(cls) in names
        except ValueError:
            faults.append((number, "class_number"))
            continue
        try:
            finite = all(math.isfinite(float(v)) for v in values)
        except ValueError:
            finite = False
        if not known:
            faults.append((number, "unknown_class"))
        elif not finite:
            faults.append((number, "number"))
        elif len(values) != 4 and (len(values) < 6 or len(values) % 2):
            faults.append((number, "value_count"))
        elif corners and len(values) != 8:
            faults.append((number, "corner_count"))
    return faults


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


def load_rows(entries, images, format, faulty=None):
    """``faulty`` collects (file, line, reason, photo) of YOLO files that cannot be read instead of refusing the first."""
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
                if faulty is not None and format in ("yolo", "yolo_obb") and (
                        faults := yolo_faults(raw, names, format == "yolo_obb")):
                    faulty.extend((str(current), line, reason, name) for line, reason in faults)
                    continue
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
        except (ValueError, KeyError, TypeError, OverflowError, AttributeError, RecursionError, ElementTree.ParseError,
                yaml.YAMLError) as exc:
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


def photo_labels(task, size, mapped, reviewed, source, actor, ordered_head=False, *, origin=None, authors=(),
                 checkpoint=lambda: None):
    """``origin`` says who imported the labels, when and with which receipt; ``authors`` holds, per label, who drew it
    where the file names an account of this installation. The importing person is never the author."""
    data = dict(labelSource=source, reviewed=reviewed)
    if reviewed:
        # The person who vouched for the labels, without a time: the two-person check needs a first person.
        data["reviewedBy"] = actor
    classes = list(dict.fromkeys(cls for cls, *_ in mapped))
    if origin:
        data["importOrigin"] = dict(origin, labels=classes)
    drawn = dict(origin="import", importedBy=origin["by"], importedAt=origin["at"], importId=origin["receipt"]) if origin else {}
    if task == "classification":
        if len(classes) > 1:
            raise ApiV2Error(422, "multiple_image_labels", "분류 사진당 하나의 이름표가 필요합니다. 이름을 합치거나 건너뛰십시오.")
        data["label" if reviewed else "pendingLabel"] = classes[0] if classes else None
        return data
    data["boxes"] = [
        dict(id=f"import-{i}", cls=cls, **dict(zip(("x","y","w","h"), box)),
             **drawn, **((authors[i] or {}) if i < len(authors) else {}))
        for i, (cls, box, _, _) in enumerate(mapped) if box is not None
    ]
    if task == "detection":
        by_id = {b["id"]: b for b in data["boxes"]}
        for i, (_, _, polygons, rle) in enumerate(mapped):
            checkpoint()
            rotated = None
            if polygons:
                rotated = minimum_box([p for poly in polygons for p in poly],
                                      directed=source in ("dota", "yolo_obb") and ordered_head)
            elif rle is not None:
                left, marked = decode_rle(rle, size)
                rotated = mask_box(marked, left)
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
        for cls, box, polygons, rle in mapped:
            checkpoint()
            if rle is not None:
                left, marked = decode_rle(rle, size)
                mask[:, left:left + marked.shape[1]][marked != 0] = classes.index(cls) + 1
            elif box is not None:
                x,y,bw,bh = box
                strokes = [
                    segmentation.Stroke(kind="polygon", cls=cls, points=poly) for poly in polygons
                ] or [segmentation.Stroke(kind="rectangle", cls=cls, points=[(x,y),(x+bw,y+bh)])]
                segmentation.render(photo, strokes, classes)
                with Image.open(io.BytesIO(base64.b64decode(photo["maskPng"]))) as image:
                    mask[np.asarray(image) != 0] = classes.index(cls) + 1
        out = io.BytesIO()
        Image.fromarray(mask).save(out, "PNG")
        photo.update(data)
        segmentation.replace_png(photo, base64.b64encode(out.getvalue()).decode("ascii"), classes, classes)
        data.update({k: photo[k] for k in ("maskPng","maskClasses","defectPixels")})
        if mapped and not data["defectPixels"]:
            data["reviewed"] = False
            data.pop("reviewedBy", None)
    return data


def half_done(added, waiting):
    return (f"새 사진 {added:,}장은 추가했지만 이미 있는 사진 {waiting:,}장의 이름표는 저장하지 못했으니, "
            "같은 자료로 미리보기부터 다시 실행해 나머지를 저장하십시오.")


def attach_after_import(request, project, jid, payload, targets, imported):
    """The new photos are stored and committed. Until the labels of the photos that were there are stored as well, the
    job says so, photo by photo (``labels_not_stored``): whoever reads it after a failure, a cut connection or a
    server that stopped here knows what is missing."""
    added = imported["import"]["added"]
    message = half_done(added, len(targets))
    try:
        with store.edit_job(project, jid) as entry:
            entry.update(attached=0, error=message, skipped=[
                *entry["skipped"], *({"name": str(path), "reason": "labels_not_stored"} for path in targets)])
        return attach_labels(request, project, jid, payload, targets, imported=imported)
    except Exception as exc:
        entry = store.job_entry(project, jid)
        if entry.get("attached") == len(targets):
            raise  # Everything is stored; only the answer could not be made.
        logging.getLogger(__name__).exception("Labels of photos already in the project were not stored")
        raise ApiV2Error(500, "label_import_incomplete", message,
                         details={"added": added, "attached": 0, "remaining": len(targets)}) from exc


def attach_labels(request, project, jid, payload, targets, *, imported):
    """Label the photos the project has. The checks were made under the same project lock, before any photo was added."""
    started = time.time_ns()
    if imported is None:
        receiving.advance(project, jid, "committing", "indexing")
    state = store.read_state(project)
    if imported is None:
        store.add_job(state, jid, "import", added=0, skipped=[], kept=[], receivedPaths=[], attached=len(targets),
                      finalized=True, last_state="done", started_ns=started, finished_ns=time.time_ns())
    else:
        state["jobs"][jid].update(attached=len(targets), skipped=imported["import"]["skipped"])
        state["jobs"][jid].pop("error", None)
    label_names.add(project, state, sorted({
        cls for annotation in payload.values()
        for cls in [*(box["cls"] for box in annotation.get("boxes", [])), *annotation.get("maskClasses", [])]
        if cls not in state.get("labels", [])}), source="file")
    label_pairing.attach(request, project, state, payload, targets)
    return {**(imported or {**routes._job_view(request, project, jid, state["jobs"][jid]), "idempotentReplay": False}),
            "inputChanges": routes._input_changes(project, state)}


def check_mask_pixels(task, path, size, mapped):
    """Count one photo-sized drawing per mask, including boxes and polygons painted for segmentation."""
    if task == "segmentation":
        count = sum(rle is not None or box is not None for _, box, _, rle in mapped)
    elif task == "detection":
        count = sum(rle is not None and not polygons for _, _, polygons, rle in mapped)
    else:
        return
    pixels = size[0] * size[1]
    if count * pixels > MASK_PIXELS_PER_PHOTO:
        raise ApiV2Error(422, "mask_pixel_limit",
                         f"‘{path}’ 사진의 마스크 합계가 한도({MASK_PIXELS_PER_PHOTO:,}화소)를 넘습니다. "
                         f"이 사진은 마스크를 {MASK_PIXELS_PER_PHOTO // pixels:,}개까지 가져올 수 있습니다.",
                         details={"relativePath": str(path), "limitPixels": MASK_PIXELS_PER_PHOTO})


def plan(entries, state, project, options, request, checkpoint, *, lock_for_commit, folder_revision=None, jid=None):
    task = project["task"]
    actor = getattr(request.state, "team_actor", {}).get("username", "process-token")
    indexed, images, hashes, pixels = {}, Images(), {}, {}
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
                    pixels[path] = duplicate_labels.pixel_digest(image)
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
    records, manifests = ({}, set()) if options.format == "folders" else label_pairing.own_records(indexed, read)
    pairing = label_pairing.pair(records, manifests, images, hashes, state)
    offered = label_pairing.offer(pairing, records, indexed, images, with_files=options.format == "labelme")
    faulty = []
    rows, unmatched = load_rows(offered, images, options.format, faulty)
    if state.get("directionEnabled") and options.format in ("coco","labelme","dota","yolo_obb"):
        try:
            restore_directions(indexed, images, rows)
        except (KeyError,TypeError,ValueError) as exc:
            raise invalid("photos.json") from exc
    faulty_photos = {name for *_, name in faulty if name is not None}
    label_pairing.settle(pairing, images, rows, unmatched, faulty_photos)
    for path, pid in pairing.stored.items():
        hashes[path] = state["photos"][pid]["sha256"]
    # The same photo twice in the files: equal bytes or equal pixels, the rule of duplicate_labels.
    incoming = Counter(pixels[p] for p in images if p in pixels)
    copies = {}
    for path in images:
        if path in pixels and incoming[pixels[path]] > 1:
            copies.setdefault(pixels[path], []).append(path)
    repeated = set()
    for paths in copies.values():
        # With one and the same label the first one stands for all. Otherwise nobody can say which label is right.
        same = all(repr(rows.get(p)) == repr(rows.get(paths[0])) for p in paths)
        repeated.update(paths[1:] if same else paths)
    stored = label_pairing.Stored(project, state)
    already = {p: [pairing.stored[p]] if p in pairing.stored else stored.same(hashes[p], pixels[p], images[p]) for p in images}
    already = {p: ids for p, ids in already.items() if ids}
    targets, doubtful = {}, set()
    for path, ids in already.items():
        if len(ids) > 1:
            named = ([i for i in ids if i == pairing.records.get(path, {}).get("photoId")]
                     or [i for i in ids if path.name in (state["photos"][i].get("name"), state["photos"][i]["file"])])
            ids = named if len(named) == 1 else ids
        if len(ids) == 1:
            targets[path] = ids[0]
        else:
            doubtful.add(path)
    claimed = Counter(pid for p, pid in targets.items() if p not in repeated)
    doubtful.update(p for p, pid in targets.items() if claimed[pid] > 1 and p not in repeated)
    doubtful &= rows.keys()
    kept, unconfirmed, replaced, cleared, protected = set(), set(), set(), set(), {}
    empty_records, confirmed_empty, unconfirmed_empty = [], [], []

    def without_marks(path):
        """The list a photo without a mark belongs to, and whether this import confirms it without a defect.

        Only a record of this product says that somebody had confirmed it, or that nobody had. For a file of another
        tool the person says so with a choice of their own (reviewEmpty)."""
        record = pairing.records.get(path, {})
        if record.get("confirmedEmpty") is True:
            return confirmed_empty, options.reviewed
        if record.get("reviewed") is False:
            return unconfirmed_empty, False
        return empty_records, options.reviewed and options.reviewEmpty

    for path in [p for p in targets if p in doubtful | repeated | faulty_photos or p not in rows]:
        del targets[path]
    # Somebody asked a second person about these labels. An import neither answers a request nor makes it outdated.
    asked = {pid for pid, requests in label_requests.by_photo(state).items() if pid in state["photos"]
             and any(not label_requests.outdated(request, state["photos"][pid]) for _, request in requests)}
    for path, pid in list(targets.items()):
        checkpoint()
        photo = state["photos"][pid]
        bare = not rows[path]
        listed, confirms = without_marks(path) if bare and task != "classification" else (None, False)
        confirmed = not review_claims.needs_label(photo, task)
        # A second person who sent the label back said something too, also when the photo has no mark now.
        marked = (label_pairing.has_marks(photo, task)
                  or label_quality.active_rejection(state, pid, photo) is not None)
        if confirmed or marked:
            # A record without a mark takes nothing away. The one exception is a confirmation "without a defect" that
            # this product wrote, and that only with the choices that replace a label.
            replaces = not bare or marked and confirms and listed is confirmed_empty
            if not replaces or not options.replaceExisting or confirmed and not options.replaceConfirmed:
                (kept if confirmed else unconfirmed).add(path)
                del targets[path]
                continue
            replaced.add(path)
            if bare:
                cleared.add(path)
        elif bare and not confirms:
            # The photo of the project has no label and stays unconfirmed. The preview counts it all the same.
            if listed is not None and options.duplicatePolicy == "attach":
                listed.append(str(path))
            del targets[path]
            continue
        if reason := "label_request" if pid in asked else label_pairing.refusal(request, project, state, pid):
            protected[str(path)] = reason
            replaced.discard(path)
            del targets[path]
    attachable = bool(targets)
    if options.duplicatePolicy != "attach":
        targets = {}
    known_accounts, now = label_pairing.accounts(request), datetime.now(timezone.utc).isoformat()
    source_counts = Counter()
    project_labels = set(store.all_labels(state))
    project_names = {comparable_label(c): c for c in project_labels}
    names = project_names.copy()
    collisions, outside, clipped_files, empty, duplicates = {}, Counter(), Counter(), [], []
    payload, totals = {}, Counter()
    omitted_photos, source_unconfirmed, new_names, authors_kept = [], [], set(), 0
    copied = {path for paths in copies.values() for path in paths}
    ignored = faulty_photos | (
        (set(already) | copied) if options.duplicatePolicy == "skip" else
        ((set(already) - set(targets)) | repeated) if options.duplicatePolicy == "attach" else set(pairing.stored))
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
            becomes = options.mapping.get(source, source)
            if becomes is not None and path not in ignored:
                becomes = becomes if source not in options.mapping else store.clean_label(becomes)
                spellings.setdefault(comparable_label(becomes), set()).add(becomes)
    added = {}  # What each photo of the project adds to the numbers below.

    def leave(path):
        """The photo stays as it is after all: take back what its file added to the preview."""
        nonlocal authors_kept
        marks, people = added[path]
        totals.subtract(marks)
        authors_kept -= people
        name = str(path)
        for listed in (empty_records, confirmed_empty, unconfirmed_empty, omitted_photos, source_unconfirmed, empty):
            if name in listed:
                listed.remove(name)
        outside.pop(name, None)
        clipped_files.pop(name, None)
        replaced.discard(path)
        cleared.discard(path)
        del targets[path], payload[path]

    pending = []
    for path, size in images.items():
        checkpoint()
        # Repeated input bytes can have contradictory annotations. Do not silently choose the first file.
        if path in already or path in copied:
            duplicates.append(str(path))
        ignore = path in ignored
        mapped, authors = [], []
        skipped_label = lookalike = False
        record = pairing.records.get(path, {})
        drawn_by = label_pairing.box_authors(record, rows.get(path, []), known_accounts, now)
        for author, (source, box, polygons, rle) in zip(drawn_by, rows.get(path, []), strict=True):
            checkpoint()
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
                    if project_labels:
                        new_names.add(source)  # The project has kinds: a person says "new" or "the same as".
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
                around = rle_box(rle, size) if rle is not None else None
                box, polygons, clipped = bounds(around if box is None else box, polygons, size)
                if rle is not None and around is None:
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
            mapped.append((target, box, polygons, rle))
            authors.append(author)
        if ignore:
            continue
        if path in targets and not mapped and rows[path] and not lookalike:
            # Every mark was skipped or lies outside the photo: the photo of the project stays as it is.
            if skipped_label:
                omitted_photos.append(str(path))
            del targets[path]
            replaced.discard(path)
            continue
        if not mapped and not lookalike:
            empty.append(str(path))
        # Skipping a class can remove a real defect. Even a partially retained annotation
        # must be checked again. Only classification may select one of several labels.
        if task == "classification":
            complete = bool(mapped)
        else:
            confirms = False
            if path in rows and not rows[path]:
                listed, confirms = without_marks(path)
                listed.append(str(path))
            if skipped_label:
                omitted_photos.append(str(path))
            complete = not skipped_label and (bool(mapped) or confirms)
        if mapped and record.get("reviewed") is False and options.reviewed:
            source_unconfirmed.append(str(path))
            complete = False  # The export says that nobody had confirmed these labels.
        reviewed = options.reviewed and complete and path in rows and str(path) not in outside
        origin = label_pairing.origin(record, known_accounts, actor, now, jid, options.format)
        people = sum(author is not None for author in authors)
        authors_kept += people
        added[path] = [cls for cls, *_ in mapped], people
        check_mask_pixels(task, path, size, mapped)
        pending.append((path, size, mapped, reviewed, origin, authors))

    # No photo is drawn until every photo in the import fits.
    for path, size, mapped, reviewed, origin, authors in pending:
        checkpoint()
        try:
            payload[path] = photo_labels(task, size, mapped, reviewed, options.format, actor,
                                         options.firstCornerAtHead and state.get("directionEnabled", False),
                                         origin=origin, authors=authors, checkpoint=checkpoint)
        except ValueError as exc:
            raise invalid(path) from exc
        except ApiV2Error as exc:
            if exc.code != "multiple_image_labels" or options.previewToken is not None:
                raise
            unmatched.add(str(path))
            payload[path] = photo_labels(task, size, [], False, options.format, actor, options.firstCornerAtHead and state.get("directionEnabled", False), origin=origin)
        if path in replaced and path not in cleared and not label_pairing.has_marks(payload[path], task):
            # The marks of the file are too small to leave a pixel: they take the place of nothing.
            (unconfirmed if review_claims.needs_label(state["photos"][targets[path]], task) else kept).add(path)
            leave(path)
    lock_for_commit()
    # A defect that a model missed is taken away only by two people, whatever is ticked here.
    for path in label_pairing.takes_a_miss_away(project, state, payload, targets):
        protected[str(path)] = "missed_defect"
        leave(path)
    fingerprint = hashlib.sha256(json.dumps(sorted((str(p), hashes[p]) for p in indexed)).encode()).hexdigest()
    token = hashlib.sha256(json.dumps({
        "projectId": project["id"],
        **({"folderRevision": folder_revision} if folder_revision else {}),
        "directionEnabled": state.get("directionEnabled",False),
        "inputs": fingerprint,
        # Every photo of the project that these files concern, as it was shown.
        "existing": sorted((str(p), pid, state["photos"][pid].get("revision", 0), p in targets)
                           for p, ids in already.items() for pid in ids),
        "protected": sorted(protected.items()),
        "options": options.model_dump(exclude={"previewToken","jobId","expectedNormalLabel"}),
        "project": sorted((p.get("sha256") or "", p.get("label") or "") for p in state["photos"].values()),
        "labels": sorted(store.all_labels(state)),
    }, sort_keys=True).encode()).hexdigest()
    report = LabelPreview(previewToken=token, photos=len(images), matchedPhotos=sum(p in rows for p in images),
                          eligiblePhotos=len(payload), eligibleMatches=sum(p in rows for p in payload),
                          sourceLabelsPerClass=dict(source_counts), canAttach=attachable, sourceFingerprint=fingerprint,
                          reviewedPhotos=sum(item["reviewed"] for item in payload.values()),
                          emptyRecords=sorted(empty_records), omittedPhotos=sorted(omitted_photos),
                          labelsPerClass={name: n for name, n in totals.items() if n},
                          unmatchedFiles=sorted(unmatched), boxesOutsideImage=sorted(outside),
                          boxesClipped=sum(clipped_files.values()), clippedFiles=sorted(clipped_files),
                          boxesDropped=sum(outside.values()),
                          emptyLabels=sorted(empty), duplicatePhotos=sorted(duplicates), classCollisions=collisions,
                          pairedBy=dict(pairing.how), changedPhotos=sorted(pairing.changed),
                          ambiguousPhotos=sorted([*pairing.ambiguous, *map(str, doubtful - repeated)]),
                          photosWithoutMarks=sum(p in rows and not rows[p] for p in images) if task != "classification" else 0,
                          confirmedEmpty=sorted(confirmed_empty), sourceUnconfirmed=sorted(source_unconfirmed),
                          unconfirmedEmpty=sorted(unconfirmed_empty),
                          authorsKept=authors_kept, existingPhotos=len(already),
                          newPhotos=len(payload.keys() - targets.keys()), attachedPhotos=len(targets),
                          keptConfirmed=sorted(map(str, kept)), keptUnconfirmed=sorted(map(str, unconfirmed)),
                          replacedPhotos=sorted(str(p) for p in replaced if p in targets),
                          replacedConfirmed=sum(not review_claims.needs_label(state["photos"][targets[p]], task)
                                                for p in replaced if p in targets),
                          clearedPhotos=sorted(str(p) for p in cleared if p in targets),
                          protectedPhotos=protected, repeatedPhotos=sorted(map(str, repeated)),
                          projectLabels=sorted(project_labels, key=str.casefold), newLabels=sorted(new_names),
                          faultyLines=[FaultyLine(file=file, line=line, reason=reason)
                                       for file, line, reason, _ in faulty[:FAULTY_LISTED]],
                          faultyTotal=len(faulty), faultyFiles=len({file for file, *_ in faulty}))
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


def unanswered(options, report):
    """What the preview asked and this request does not answer. Nothing is stored before the answer."""
    if report.faultyTotal and not options.leaveOutFaulty:
        first = report.faultyLines[0]
        raise ApiV2Error(422, "invalid_labels", f"읽을 수 없는 줄이 {report.faultyTotal}개 있어 가져오지 않았습니다. "
                         "파일을 고치거나, 그 파일과 사진을 빼고 다시 미리 보십시오.",
                         details={"relativePath": first.file, "line": first.line, "faultyFiles": report.faultyFiles})
    unmapped_lookalikes(options, report)
    if report.newLabels:
        names = ", ".join(f"‘{visible_spaces(name)}’" for name in report.newLabels[:20])
        raise ApiV2Error(422, "label_names", "이 프로젝트에 없는 이름이 있어 가져오지 않았습니다. 새 종류인지, 있는 종류와 같은지 "
                         "정한 뒤 다시 미리 보십시오. " + names, details={"labels": report.newLabels})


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
def server_entries(request, project, folder, *, preview=False, mark=None):
    def unavailable(exc):
        raise ApiV2Error(422, "folder_unavailable", "서버에서 폴더와 파일을 모두 읽을 수 없습니다.") from exc

    with inspection_folders.label_input(request, project, folder, preview=preview, mark=mark) as (root_fd, revision):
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

    with ExitStack() as locks:
        if stage and options.previewToken is None:
            locks.enter_context(staging_lock(project))
        with store.project_lock(project):
            state = store.read_state(project)
            mark = store.catalogue_mark(project)

        def lock_for_commit():
            # Parsing and painting use the snapshot. Check it again before consulting the missed-defect
            # record and keep the lock from there through the last write, including attached labels.
            locks.enter_context(store.project_lock(project))
            checkpoint()
            if mark != store.catalogue_mark(project) or (mark is None and options.previewToken is not None):
                raise ApiV2Error(409, "preview_changed", "프로젝트가 바뀌었습니다. 다시 미리보기를 실행하십시오.")

        payload, hashes, report, targets = plan(entries, state, project, options, request, checkpoint,
                                                lock_for_commit=lock_for_commit, folder_revision=folder_revision, jid=jid)
        if options.previewToken is None:
            if stage:
                stage_upload(request, project, report, entries, checkpoint)
            return {"preview": report.model_dump(), "job": None}
        if project["task"] == "classification" and "expectedNormalLabel" in options.model_fields_set:
            routes.check_import_roles(state, report.labelsPerClass, options.expectedNormalLabel or "")
        if options.previewToken != report.previewToken:
            raise ApiV2Error(409, "preview_changed", "사진, 이름표 또는 프로젝트가 바뀌었습니다. 다시 미리보기를 실행하십시오.")
        unanswered(options, report)
        if not payload and report.duplicatePhotos:
            raise ApiV2Error(409, "duplicates_only", "중복 사진을 제외하면 가져올 사진이 없습니다." if options.duplicatePolicy == "skip"
                             else "이미 있는 사진을 제외하면 가져올 사진이나 이름표가 없습니다.")
        if project["task"] == "segmentation":
            # Allow preview so the operator can map a reserved source name to a usable one.
            segmentation.require_classes(report.labelsPerClass)
        if targets:
            # Check the attached labels before committing any new photos in the same import.
            label_names.refuse_source(project, state, sorted(report.labelsPerClass.keys() - store.all_labels(state)), "file")
            routes._refuse_while_busy(request, project, "이름표를 저장", allow_uploads=True, photo_edit=True)
            if report.labelsPerClass.keys() - store.all_labels(state):
                routes._refuse_while_busy(request, project, "이름표를 추가", allow_uploads=True)
        result = None
        if len(targets) < len(payload) or not targets:
            receiving.advance(project,jid,"queued","indexing")
            accepted = [(p, upload) for p, upload in entries if p in payload and p not in targets]
            result = routes._import(request, project, accepted, None, None, jid, exchange=(payload, hashes))
        if targets:
            result = (attach_labels(request, project, jid, payload, targets, imported=None) if result is None
                      else attach_after_import(request, project, jid, payload, targets, result))
        return {"preview": report.model_dump(), "job": result}


@router.post("/label-imports/folder", responses={200: {"model": LabelImportResult}}, openapi_extra=policy("write", LabelImport))
async def import_labels_folder(project_id: str, request: Request, body: LabelImport):
    project = routes._project(request)
    if not body.folder:
        raise ApiV2Error(422, "invalid_request", "등록 폴더 이름이 필요합니다.")

    if body.folderMark is not None:
        # Reject a stale choice before reserving an import. Check again under the claim when opening it.
        def check_choice():
            with inspection_folders.registry(request, preview=True) as db:
                row = db.execute("select * from folders where name=?", (body.folder,)).fetchone()
                inspection_folders.check_folder(row, "input", body.folderMark)
        await run_in_threadpool(check_choice)

    def from_folder(jid):
        with server_entries(request, project, body.folder, preview=body.previewToken is None,
                            mark=body.folderMark) as (entries, revision):
            try:
                return run(request, project, body, entries, jid, folder_revision=revision)
            finally:
                # Keep the folder claim, but release the project lock before opening the registry.
                inspection_folders.record_import(request, project, body, jid)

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


class LabelFolder(BaseModel):
    name: str
    # Folders directly inside it, which a classification import reads as kinds. null: the folder cannot be read now.
    subfolders: int | None
    # Photos directly inside it: a folder of photos without a label.
    photos: bool = False
    # Not every entry was looked at.
    more: bool = False


class LabelFolders(BaseModel):
    items: list[LabelFolder]


def folder_contents(root_fd):
    """One level of a registered folder. A link is not followed, not even to say what is behind it."""
    subfolders, photos, more = 0, False, False
    with os.scandir(root_fd) as entries:
        for seen, entry in enumerate(entries):
            if seen >= FOLDER_ENTRIES:
                more = True
                break
            if entry.name.startswith("."):
                continue
            if entry.is_dir(follow_symlinks=False):
                subfolders += 1
            elif not photos and routes._importable_name(entry.name) and entry.is_file(follow_symlinks=False):
                photos = True
    return dict(subfolders=subfolders, photos=photos, more=more)


@router.get("/label-imports/folders", openapi_extra=policy("read"))
def label_import_folders(project_id: str, request: Request) -> LabelFolders:
    """Which registered folders hold folders that could be kinds (one level, at most 2,000 entries each)."""
    project = routes._project(request)
    require_label_task(project)
    with inspection_folders.registry(request, preview=True) as db:
        names = [row["name"] for row in db.execute(
            "select name from folders where input is not null order by name limit ?", (FOLDERS_LISTED,))]
    items = []
    for name in names:
        try:
            with inspection_folders.label_input(request, project, name, preview=True) as (root_fd, _):
                items.append(dict(name=name, **folder_contents(root_fd)))
        except (ApiV2Error, OSError) as exc:
            if getattr(exc, "status", None) == 403:
                raise
            items.append(dict(name=name, subfolders=None))
    return dict(items=items)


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
        result = await operation(jid)
    except BaseException as exc:
        if receiving.view(project, jid):
            receiving.finish(project, jid, getattr(exc, "code", None) == "label_import_incomplete")
        raise
    receiving.finish(project,jid,True)
    return result
