"""Project-local immutable originals and canonical training inputs."""

from contextlib import closing, contextmanager
from collections import Counter, OrderedDict
from weakref import WeakValueDictionary
from typing import NamedTuple
import threading
import errno
import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
from pathlib import Path

from backend.engine import training_files
from . import store
from .errors import ApiV2Error


# What a staged classification input holds. It is part of the manifest, so an input staged before photos were turned
# upright has another digest and is never reused, and a model can say which pixels it was trained on.
PIXELS = "inputPixels"
UPRIGHT = "upright"
UPRIGHT_COPIES = "upright"

_pins = Counter()
_pin_lock = threading.Lock()


@contextmanager
def pin(project):
    key = project["project_dir"]
    with store.project_lock(project), _pin_lock:
        _pins[key] += 1
    try:
        yield
    finally:
        with _pin_lock:
            _pins[key] -= 1
            if not _pins[key]:
                del _pins[key]


def pinned(project):
    with _pin_lock:
        return bool(_pins[project["project_dir"]])


def digest_bytes(data):
    return hashlib.sha256(data).hexdigest()


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def object_path(project, digest):
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ApiV2Error(409, "photo_integrity", "사진 해시를 확인하십시오.")
    return store.v2_dir(project) / "originals" / digest[:2] / digest


def preserve(project, photo, *, source=None):
    """Clone the live inode where supported. Out-of-band writes must never alter an original."""
    dest = object_path(project, photo["sha256"])
    if dest.is_file():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    source = source or store.photo_path(project, photo)
    with tempfile.NamedTemporaryFile(dir=dest.parent) as tmp, source.open("rb") as stream:
        try:
            import fcntl
            fcntl.ioctl(tmp.fileno(), 0x40049409, stream.fileno())  # Linux FICLONE
        except ImportError:
            shutil.copyfileobj(stream, tmp)
        except OSError as exc:
            if exc.errno not in (errno.ENOTSUP, errno.ENOTTY, errno.EXDEV, errno.EINVAL, errno.ENOSYS):
                raise
            shutil.copyfileobj(stream, tmp)
        tmp.flush()
        if store.sha256_file(Path(tmp.name)) != photo["sha256"]:
            raise ApiV2Error(409, "photo_integrity", "저장된 해시와 원본 사진이 다릅니다.")
        os.fsync(tmp.fileno())
        try:
            os.link(tmp.name, dest)
        except FileExistsError:
            pass  # A concurrent writer published the same verified digest.
    return dest


def upright_copy(original):
    """The file a training input holds for a sealed original: the original itself, or for a photo that carries an
    orientation (EXIF) one lossless upright copy without it, shared by every training input that needs it."""
    from PIL import Image, ImageOps

    from .evaluation_orientation import turned

    original = Path(original)
    dest = original.parents[2] / UPRIGHT_COPIES / original.parent.name / original.name
    if dest.is_file():
        return dest
    try:
        if not turned(original):
            return original
        with Image.open(original) as opened:
            image = ImageOps.exif_transpose(opened).convert("RGB")
    except (OSError, SyntaxError):
        return original  # Not an image that can be read here: training reports it, as before.
    dest.parent.mkdir(parents=True, exist_ok=True)
    # A new image carries neither the orientation nor any other metadata of the original.
    image.info.clear()
    with tempfile.NamedTemporaryFile(dir=dest.parent) as tmp:
        image.save(tmp, format="PNG", compress_level=1)
        tmp.flush()
        os.fsync(tmp.fileno())
        try:
            os.link(tmp.name, dest)
        except FileExistsError:
            pass  # A concurrent training wrote the same copy.
    return dest


def seal_legacy_photo(project, photo):
    source = store.photo_path(project, photo)
    root = store.v2_dir(project)
    if (not source.is_file() or not source.is_relative_to(root) or source.resolve() != source
            or not source.resolve().is_relative_to(root)):
        raise ApiV2Error(409, "photo_integrity", "학습에 사용한 원본 사진을 확인할 수 없습니다.")
    sealed = dict(photo, sha256=store.sha256_file(source))
    preserve(project, sealed, source=source)
    return sealed


def learned_inputs(project, state, parent):
    """The train and validation rows of a warm start, including ancestors of older manifests.

    The older inherited hashes and groups alone include test inputs and give no side. Follow the model references
    where possible. An unreadable record contributes no extra restrictions, just as for a model without a manifest.
    """
    from .duplicate_labels import picture

    seen, rows = set(), {}
    while parent and parent not in seen:
        seen.add(parent)
        job = state.get("jobs", {}).get(parent) or {}
        if not (digest := job.get("manifestDigest")):
            break
        try:
            manifest = read(project, digest)
            frozen = manifest["state"]
            inherited = manifest.get("inheritedInputs") or {}
            for photo in (*frozen["photos"].values(), *inherited.get("learned", ())):
                if photo.get("split") not in ("train", "val"):
                    continue
                # The current project's upright hashes are applied when grouping these rows with live ones.
                pixel = picture(frozen, photo)
                row = dict(sha256=photo.get("sha256"), pixelSha256=pixel, groupKey=photo.get("groupKey"),
                           split=photo["split"])
                rows[tuple(row.values())] = row
            parent = inherited.get("modelId") or (
                ((manifest.get("options") or {}).get("config_overrides") or {}).get("advanced") or {}).get("warmStart")
        except (ApiV2Error, OSError, ValueError, KeyError, TypeError, AttributeError):
            break
    return list(rows.values())


def criterion(state, model_id):
    """The live settings that determine pass and reject limits with this model's immutable scores. ``targetReviewShare``
    is none of them: it takes effect with the next training, and a model keeps the share it was trained with."""
    calibration = (state.get("calibrations") or {}).get(model_id) or {}
    return dict(review_threshold=state.get("review_threshold"), missRateTarget=store.miss_rate_target(state),
                autoOkOverride=state.get("autoOkOverride"),
                calibrations={model_id: {k: calibration[k] for k in ("passCutoff", "rejectCutoff") if k in calibration}}
                if calibration else {})


def freeze(project, state, options, *, edit_baseline=None):
    snapshot = {key: state[key] for key in ("photos", "labels", "normal_label", "normal_aliases", "explicit_roles",
                "review_threshold", "missRateTarget", "targetReviewShare", "customSplit", "enhancementRecipe", "fieldHoldout",
                "directionEnabled", "variant", "uprightPixels", "autoOkOverride", "passRuleRevision", "fieldFrozenAt", "labelRenames")
                if key in state}
    if options.get("evaluationOf") and state.get("calibrations"):
        snapshot["calibrations"] = state["calibrations"]
    from .inspection_region import APPLIED, applied, place_photo
    if applied(state):
        snapshot[APPLIED] = applied(state)
    from .missed_evidence import flag
    if state.get("labelRequests"):
        # Marks being corrected for an open request are not truth until a second person confirms them.
        from .label_requests import original_photos
        snapshot["photos"] = original_photos(project, state)
    photos = snapshot["photos"]
    from .legacy_inputs import training_guard
    training_guard(sum(bool(photo.get("inputIssue")) for photo in photos.values()))
    if any(not photo.get("sha256") for photo in photos.values()):
        photos = {pid: photo if photo.get("sha256") or flag(photo, "unreadable") else seal_legacy_photo(project, photo)
                  for pid, photo in photos.items()}
        snapshot["photos"] = photos
    manifest = dict(version=1, task=project["task"], state=snapshot, options=options)
    if project["task"] == "classification":
        manifest[PIXELS] = UPRIGHT
    from .field_evidence import excluded_inputs, prior_field_inputs
    parent = ((options.get("config_overrides") or {}).get("advanced") or {}).get("warmStart")
    if parent:
        hashes, groups, known = excluded_inputs(project, parent)
        manifest["inheritedInputs"] = dict(modelId=parent, known=known,
                                           hashes=sorted(hashes), groups=sorted(groups),
                                           learned=learned_inputs(project, state, parent))
    reused = prior_field_inputs(project, photos.values())
    if reused:
        manifest["priorFieldEvidence"] = reused
    if edit_baseline is not None:
        manifest["editBaseline"] = {pid: digest_bytes(encoded(photo)) for pid, photo in edit_baseline.items()}
    data = encoded(manifest)
    digest = digest_bytes(data)
    root = store.v2_dir(project) / "manifests" / digest
    if root.is_dir():
        return digest
    root.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".stage-", dir=root.parent))
    try:
        folders = {}
        for photo in photos.values():
            if flag(photo, "unreadable"):
                continue  # A recorded miss without its picture is counted as a miss, not read.
            original = preserve(project, photo)
            # A recorded miss that left the project is evaluated, never learned from.
            if project["task"] == "classification" and photo.get("label") and not flag(photo, "carried"):
                folder = store.photo_folder(photo)
                dest = stage / "photos" / folder / photo["file"]
                if photo.get("storageFolder"):
                    folders[folder] = photo["label"]
                dest.parent.mkdir(parents=True, exist_ok=True)
                place_photo(original, dest, snapshot.get(APPLIED))
        if folders:
            (stage / "photos" / ".class-names.json").write_bytes(encoded(folders))
        (stage / "manifest.json").write_bytes(data)
        try:
            os.rename(stage, root)
        except OSError as exc:
            if exc.errno not in (errno.EEXIST, errno.ENOTEMPTY):
                raise
            read(project, digest)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    return digest


def original(project, photo):
    """The bytes of the kept original, or None: it is not there, or it is not the photo with this digest."""
    path = object_path(project, photo["sha256"])
    if path.resolve() != path or not path.is_file():
        return None
    data = path.read_bytes()
    return data if digest_bytes(data) == photo["sha256"] else None


_painted = {}  # both files of a painted copy with their stamps, and what it was painted with -> the answer


def frozen_difference(project, photo, path, region, *, upright=False, staged=False):
    """Whether the frozen file at ``path`` is the photo that its manifest names: None, or what is not as it was,
    "photo" or "original". ``region``: the one of that manifest (``APPLIED``), never the project's of today.

    A manifest holds the digests of the originals. Without a masking region the file is a second name of one, so its
    bytes are compared. With one it is a painted copy: the kept original is painted again, and what the evaluation
    reads from the file has to be the same picture, pixel for pixel. ``upright``: the writer of this input stored the
    photo turned upright, so it is a copy without a masking region as well."""
    from io import BytesIO
    from PIL import Image
    from .inspection_region import geometry, masked_photo

    if staged and (not region or not geometry.has_mask(region)):
        # Only tagged originals are staged as copies. A replacement of an unturned photo still fails by digest.
        from .evaluation_orientation import turned
        try:
            if store.sha256_file(path) == photo["sha256"]:
                # A tagged original substituted for an upright input has the right digest but the wrong pixels.
                return "photo" if turned(path) else None
            upright = turned(object_path(project, photo["sha256"]))
        except (OSError, ValueError, SyntaxError):
            return "photo"
    if not upright and (not region or not geometry.has_mask(region)):
        try:
            return None if store.sha256_file(path) == photo["sha256"] else "photo"
        except OSError:
            return "photo"
    # Painting again takes tens of milliseconds a photo: the answer is kept while this server runs, until the manifest
    # names another photo or region, the folder is another one, or one of the two files is not the same file any more.
    source = object_path(project, photo["sha256"])
    key = str(path), _stamp(path), str(source), _stamp(source), encoded(region)
    if key in _painted:
        return _painted[key]
    if len(_painted) > 50_000:
        _painted.clear()
    data = original(project, photo)
    if data is None:
        return "original"
    painted = masked_photo(BytesIO(data), region)
    try:
        with Image.open(path) as image:
            same = (image.getexif().get(0x0112, 1) == 1 and (image.mode, image.size) == (painted.mode, painted.size)
                    and image.tobytes() == painted.tobytes())
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        same = False
    _painted[key] = None if same else "photo"
    return _painted[key]


def recorded_photos(project, model_id):
    """The photos of the frozen manifest that the project record of this model names, and the region they were frozen
    with, or None when it names none: a model from before the manifests.

    Only reads: the process of a training asks as well."""
    from .inspection_region import APPLIED
    catalog = store.v2_dir(project) / "catalog.sqlite"
    if not catalog.is_file():
        return None
    try:
        with closing(sqlite3.connect(catalog.as_uri() + "?mode=ro", uri=True, timeout=30)) as db:
            row = db.execute("SELECT body FROM jobs WHERE id=?", (model_id,)).fetchone()
        digest = json.loads(row[0]).get("manifestDigest") if row else None
        if not digest:
            return None
        manifest = read(project, digest)
        state = manifest["state"]
        return state["photos"], state.get(APPLIED), manifest.get(PIXELS) == UPRIGHT
    except (ApiV2Error, OSError, ValueError, KeyError, sqlite3.Error):
        raise training_files.UnreadableRecord(
            "학습 입력 기록이 없거나 손상되어 평가하지 않았습니다. 다시 학습하십시오.") from None


MANY = 100     # a painted copy takes about 40 ms, so this many take 4 s
_refused = {}  # (project folder, model, the photos it evaluates) -> the files of the one that was refused, and why


def compared(project, entry):
    """How many photos may have to be compared for an evaluation of this model. A page waits for ``MANY`` at most."""
    try:
        photos = read(project, entry["manifestDigest"])["state"]["photos"].values()
        return sum(bool(photo.get("split")) for photo in photos)
    except (ApiV2Error, OSError, ValueError, KeyError, TypeError, AttributeError):
        return 0   # the evaluation itself says what is wrong with the record


def prove(project, model_id, pictures, listed=None):
    """Compare every picture that an evaluation is about to read with the record of the training, before the first is
    given to the model. The first one that is not the photo of the training ends it by name (``ChangedPicture``).

    ``pictures``: (file, photo id, name) as the list of the model holds them, an id of None for a list without ids.
    ``listed``: the digests of that list by file. They are all there is for a model from before the manifests, and a
    picture without any digest cannot be compared: such a model is evaluated as before."""
    # An evaluation is refused for its own photos only: the calibration of the pre-labels reads the training photos too.
    key = str(project["project_dir"]), model_id, digest_bytes(encoded([str(path) for path, *_ in pictures]))
    if key in _refused:
        seen, changed = _refused[key]
        if seen == {file: _stamp(file) for file in seen}:
            error = training_files.ChangedPicture(*changed)
            error.inputs = tuple(seen)
            raise error
        _refused.pop(key, None)
    known = recorded_photos(project, model_id)
    photos, region, staged = known or ({}, None, False)
    by_file = {(store.photo_folder(photo), photo["file"]): photo for photo in photos.values() if photo.get("label")}
    listed = listed or {}
    for path, pid, name in pictures:
        path = Path(path)
        written = listed.get(str(path))
        if known is None:
            photo = dict(sha256=written, name=name)
            if written is None:
                continue
        else:
            photo = photos.get(pid) if pid else by_file.get(path.parts[-2:])
        name = (photo or {}).get("name") or name
        if photo is None or not path.is_file():
            _refuse(key, name, "photo", path)
        # A segmentation input holds every photo upright, a detection input those with a turned original: the list
        # then names the digest of the turned copy.
        upright = project["task"] == "segmentation" or (
            project["task"] == "detection" and written not in (None, photo["sha256"]))
        try:
            changed = frozen_difference(project, photo, path, region, upright=upright, staged=staged)
        except (ValueError, TypeError, KeyError, AttributeError):
            raise training_files.UnreadableRecord(UNREADABLE_REGION) from None
        if changed:
            _refuse(key, name, changed, path, object_path(project, photo["sha256"]))


def _stamp(path):
    try:
        found = Path(path).stat()
    except OSError:
        return None
    return found.st_dev, found.st_ino, found.st_size, found.st_mtime_ns, found.st_ctime_ns


def _refuse(key, name, changed, *files):
    """Kept until one of the files is another one: a line asks for a missing evaluation with every photo."""
    if len(_refused) > 1_000:
        _refused.clear()
    _refused[key] = {file: _stamp(file) for file in files}, (name, changed)
    error = training_files.ChangedPicture(name, changed)
    error.inputs = files
    raise error


UNREADABLE_REGION = "학습 입력 기록의 검사 영역을 읽을 수 없어 평가하지 않았습니다. 다시 학습하십시오."


def prove_inputs(model_id, task, pictures, listed=None):
    """``prove`` for an engine that was given files only. The project is the one that holds them; files of no project
    have no record."""
    folder = training_files.project_of(pictures[0][0]) if pictures else None
    if folder:
        prove(dict(project_dir=str(folder), task=task), model_id, pictures, listed)


def prove_originals(project, photos):
    """For an evaluation that reads the kept originals: each has to be the photo with its digest. One that is not there
    is left to the evaluation, which counts it as not measured."""
    for photo in photos:
        if object_path(project, photo["sha256"]).is_file() and original(project, photo) is None:
            raise refusal(training_files.ChangedPicture(photo.get("name") or photo["file"], "original"))


def refusal(exc):
    """The answer to a request whose evaluation ended with a ``MissingPicture``."""
    error = ApiV2Error(409, exc.code, str(exc), details=exc.details)
    error.inputs = getattr(exc, "inputs", ())
    return error


@contextmanager
def refusing():
    """An evaluation inside a request: one that cannot measure the photos of the training answers with the reason."""
    try:
        yield
    except training_files.MissingPicture as exc:
        raise refusal(exc) from None


def directory(project, digest):
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ApiV2Error(409, "manifest_integrity", "학습 입력 기록을 확인하십시오.")
    return store.v2_dir(project) / "manifests" / digest


def read(project, digest):
    data = (directory(project, digest) / "manifest.json").read_bytes()
    if digest_bytes(data) != digest:
        raise ApiV2Error(409, "manifest_integrity", "학습 입력 기록이 손상되었습니다.")
    return json.loads(data)


def model_state(project, model):
    job = store.job_entry(project, model)
    digest = job.get("manifestDigest")
    manifest = read(project, digest) if digest and not job.get("deletedAt") else {"state": {"photos": {}}}
    inherited = manifest.get("inheritedInputs")
    options = manifest.get("options") or {}
    if inherited is None and ((options.get("config_overrides") or {}).get("advanced") or {}).get("warmStart"):
        inherited = {"known": False}
    return dict(manifest["state"], jobs={model: job}, priorFieldEvidence=manifest.get("priorFieldEvidence", []),
                inheritedInputs=inherited)


def evaluation_labels(project, digest, result):
    """Bind the displayed truth to the same input record as the saved evaluation."""
    if not digest:
        return result
    boxes = project["task"] == "detection"
    key = "mistakes" if boxes else "photos"
    rows = result.get(key)
    if not rows:
        return result
    photos = read(project, digest)["state"]["photos"]
    displayed = []
    for row in rows:
        source = photos.get(row["photoId"])
        if boxes:
            truth = None if source is None else [
                {k: b[k] for k in ("id", "cls", "x", "y", "w", "h", "rotated") if k in b}
                for b in source.get("boxes", [])
            ]
            displayed.append(dict(row, truthBoxes=truth))
        else:
            # The PNG indexes this photo's palette, which need not be the model's ordered classes.
            palette = source.get("maskClasses", []) if source and source.get("maskPng") else None
            displayed.append(dict(row, truthMaskClasses=palette))
    return {**result, key: displayed, "manifestDigest": digest}


def can_reevaluate(project, entry):
    digest = entry.get("manifestDigest")
    if not digest or entry.get("enhancementFit"):
        return False
    counts = entry.get("splitCounts") or {}
    if "test" in counts:
        return (counts["test"] or 0) > 0
    # Older manifests and OCR training may have a frozen test cohort without a summary.
    try:
        photos = read(project, digest)["state"]["photos"]
    except (ApiV2Error, OSError):
        return False
    return any(photo.get("split") == "test" for photo in photos.values())


def _name(value):
    return store.label_key(value) if isinstance(value, str) else value


def _shapes(value):
    if not isinstance(value, list):
        return value
    return [dict(shape, label=_name(shape["label"])) if isinstance(shape, dict) and "label" in shape else shape
            for shape in value]


def _names_of_marks(photo):
    """Normalize only the comparison copy. The project and the frozen answers keep the original spelling."""
    marks = {k: photo[k] for k in ("label", "boxes", "maskClasses", "reviewed", "defectPixels") if k in photo}
    if marks.get("label"):
        marks["label"] = _name(marks["label"])
    if marks.get("boxes"):
        marks["boxes"] = [dict(box, cls=_name(box["cls"])) if "cls" in box else box for box in marks["boxes"]]
    if marks.get("maskClasses"):
        marks["maskClasses"] = [_name(name) for name in marks["maskClasses"]]
    if isinstance(marks.get("defectPixels"), dict):
        marks["defectPixels"] = {_name(name): count for name, count in marks["defectPixels"].items()}
    return marks


def _good_in_force(state, labels):
    """The named good label. A project of an earlier version may name none: then those of ``labels`` that the verdicts take for good."""
    from backend.team_upgrade_precheck import implicit_goodbad
    if state.get("normal_label") or store.explicit_roles(state) and not implicit_goodbad(state):
        return [state["normal_label"]] if state.get("normal_label") else []
    from .verdict import normal_classes
    return sorted(normal_classes(labels, [], None))


def _good_keys(state, names):
    if names == []:
        names = _good_in_force(state, store.all_labels(state))
    return [_name(name) for name in names] if names is not None else None


def truth(photo, *, stored=False):
    """Comparable semantic annotation components, excluding reviewer and revision metadata. ``stored``: with the names
    as they are written, for the digest that a restore compares with the one an earlier version wrote into the backup."""
    if not stored:
        photo = {**photo, **_names_of_marks(photo), "labelmeShapes": _shapes(photo.get("labelmeShapes"))}
    fields = ("label", "maskClasses", "maskPng", "labelmeShapes", "acceptedText")
    parts = [encoded([key, photo[key]]) for key in fields if photo.get(key) is not None]
    for box in photo.get("boxes", []):
        parts.append(encoded({key: box[key] for key in ("cls", "x", "y", "w", "h", "rotated") if key in box}))
    return sorted(parts)


def reevaluation_inputs(project, job, cohort, live, evidence):
    """The test photos that a new evaluation would receive, including recorded misses."""
    from . import missed_evidence
    from .label_requests import original_photos
    current = original_photos(project, live)
    by_content = {}
    for photo_id, photo in current.items():
        by_content.setdefault(photo.get("sha256"), photo_id)
    included, excluded, counterpart = {}, {}, {}
    for pid, original in cohort.items():
        photo = current.get(pid)
        if record := evidence.of(pid, original):
            # Whatever happened to the photo since, a recorded miss stays in the cohort and is a defect.
            if photo is None or photo.get("sha256") != original["sha256"]:
                other = by_content.get(original["sha256"])
                photo = current[other] if other else None
            counterpart[pid] = photo
            included[pid] = dict(missed_evidence.counted(project, live, record, pid, photo), split="test")
        elif photo is None:
            excluded[pid] = "replaced" if pid in live.get("replacedPhotos", {}) else "removed"
        elif photo["sha256"] != original["sha256"]:
            excluded[pid] = "replaced"
        elif job.get("ocrTune") and not photo.get("ocrTranscripts", {}).get(job["parent"], {}).get("accepted"):
            excluded[pid] = "unlabelled"
        elif not job.get("ocrTune") and not (photo.get("reviewed") or photo.get("label")):
            excluded[pid] = "unlabelled"
        else:
            included[pid] = dict(photo, split="test")
            counterpart[pid] = photo
    return included, excluded, counterpart


def _marks(photo, memo=None):
    """Keep no masks, transcripts or shape documents. A live value is hashed once per write."""
    marks = _names_of_marks(photo)
    for key in ("maskPng", "labelmeShapes", "acceptedText"):
        value = photo.get(key)
        if value is None:
            continue
        if memo is not None and (key, id(value)) in memo:
            marks[key] = memo[key, id(value)][1]
        else:
            marks[key] = digest_bytes(encoded(_shapes(value) if key == "labelmeShapes" else value))
            if memo is not None:
                # Keep the original alive for the duration of this write, including replacement evidence.
                memo[key, id(value)] = value, marks[key]
    return marks


def _compared_rows(rows, memo=None):
    result = {}
    for pid, photo in rows.items():
        marks = _marks(photo, memo)
        result[pid] = hashlib.sha256(encoded([photo.get("sha256"), marks.get("reviewed"), marks.get("defectPixels"),
                                              [part.decode() for part in truth(marks)]])).digest()
    return result


def compare_later(project, state, db, memo):
    """Check complete later measurements when the catalogue changes, never by opening photos on a list."""
    from . import missed_evidence
    evidence = None
    for job in state["jobs"].values():
        if job.get("deletedAt") or not job.get("manifestDigest") or not isinstance(job.get("evaluations"), list):
            continue
        for item in job["evaluations"]:
            if (not isinstance(item, dict) or item.get("partial") is not False or not item.get("readUpright")
                    or item.get("trainingManifestDigest") != job["manifestDigest"] or not item.get("modelFiles")
                    or not isinstance(item.get("manifestDigest"), str)):
                continue
            try:
                trained = _projection(project, job["manifestDigest"])
                measured = _projection(project, item["manifestDigest"])
                if not measured.measured or (project["task"] == "classification" and
                                             measured.normal_names != _good_keys(state, store.normal_names(state))):
                    continue
                if evidence is None:
                    evidence = missed_evidence.load(project, state, db, stored=True)
                included, excluded, _ = reevaluation_inputs(project, job, trained.test, state, evidence)
                if (included and excluded == item.get("exclusions") and item.get("evaluated") == len(included)
                        and all(p.get("sha256") for p in included.values())
                        and _compared_rows(included, memo) == measured.measured):
                    state["evaluationInputs"][item["manifestDigest"]] = dict(
                        region=measured.region, criterion=criterion(measured.settings, item["modelId"]))
            except (ApiV2Error, OSError, ValueError, KeyError, TypeError, AttributeError):
                continue


class _Cohort(NamedTuple):
    rows: dict
    signature: str
    start: int
    explicit: bool
    good: list
    labels: list
    region: str
    test: dict
    measured: dict | None
    normal_names: list | None
    settings: dict
    trained: object


def test_photo_ids(project, digest):
    """IDs only, from the same cached training manifest used to check the evaluation inputs."""
    return _projection(project, digest).test.keys()


def _projection(project, digest):
    stamp = _stamp(directory(project, digest) / "manifest.json")
    return _cohort(str(Path(project["project_dir"]).resolve()), digest, stamp)


# Cache by the cost of all records together. Equal marks can outlive any one record,
# but have no independent lifetime after eviction.
_ROW_LIMIT = 400_000
_cohorts = OrderedDict()
_shared_rows = WeakValueDictionary()
_cohort_lock = threading.Lock()


class _Row:
    __slots__ = ("sha", "marks", "carried", "test", "__weakref__")

    def __init__(self, sha, marks, carried, test):
        self.sha, self.marks, self.carried, self.test = sha, marks, carried, test


def _cohort(project_dir, digest, stamp):
    key = project_dir, digest, stamp
    with _cohort_lock:
        if key in _cohorts:
            _cohorts.move_to_end(key)
            return _cohorts[key]
    cohort = _read_cohort(project_dir, digest)
    with _cohort_lock:
        _cohorts[key] = cohort
        total = sum(max(1, len(c.rows), len(c.measured or {})) for c in _cohorts.values())
        while total > _ROW_LIMIT:
            _, old = _cohorts.popitem(last=False)
            total -= max(1, len(old.rows), len(old.measured or {}))
    return cohort


def _read_cohort(project_dir, digest):
    """A compact projection of an immutable input. The stamp also detects damage or replacement."""
    from . import evidence_units, inspection_region, missed_evidence
    from .model_description import catalogue_labels

    manifest = read({"project_dir": project_dir}, digest)
    frozen = manifest["state"]
    measured = (manifest.get("options") or {}).get("evaluationOf")
    rows, test, signatures = {}, {}, {}
    # An old project could have two distinct classes with the same comparison key.
    # Follow their exact spelling through renames before comparing today's labels.
    spelled = {row["label"] for row in frozen["photos"].values() if row.get("label")}
    twins = len({_name(label) for label in spelled}) != len(spelled)
    labels = sorted(spelled.union(catalogue_labels(frozen)))   # those without a photo too, as ``store.all_labels``
    for pid, original in (() if measured else frozen["photos"].items()):
        if original.get("split") not in ("val", "test"):
            continue
        identity = None
        if original.get("split") == "test":
            identity = {key: original.get(key) for key, _ in missed_evidence.PICTURE_KEYS}
        old = missed_evidence.present(original)
        marks = _marks(old) if old is not None else None
        if twins and marks and old.get("label"):
            marks["originalLabel"] = old["label"]
        sha = original.get("sha256")
        carried = missed_evidence.flag(original, "carried")
        signature = signatures[pid] = digest_bytes(encoded([sha, marks, carried, identity]))
        with _cohort_lock:
            row = _shared_rows.get(signature)
            if row is None:
                row = _shared_rows[signature] = _Row(sha, marks, carried, identity)
        rows[pid] = row
        if identity is not None:
            test[pid] = row.test
    return _Cohort(rows, digest_bytes(encoded(signatures)), len(frozen.get("labelRenames") or ()),
                   store.explicit_roles(frozen), _good_in_force(frozen, labels), labels,
                   inspection_region.digest_of(frozen.get(inspection_region.APPLIED)), test,
                   _compared_rows(frozen["photos"]) if measured else None,
                   _good_keys(frozen, store.normal_names(frozen)) if measured else None,
                   {k: v for k, v in frozen.items() if k in ("review_threshold", "missRateTarget", "autoOkOverride",
                                                             "calibrations")} if measured else {},
                   None if measured else evidence_units.Trained(manifest))


def _same_marks(old, photo, spatial):
    """Most catalogue writes keep the exact annotation. Ignore reordered boxes and reviewer metadata too."""
    if spatial and (old.get("reviewed") != photo.get("reviewed")
                    or old.get("defectPixels") != photo.get("defectPixels")):
        return False
    return (old.get("label") == photo.get("label") and old.get("boxes") == photo.get("boxes")
            and old.get("maskClasses") == photo.get("maskClasses") and old.get("maskPng") == photo.get("maskPng")
            and old.get("labelmeShapes") == photo.get("labelmeShapes")
            and old.get("acceptedText") == photo.get("acceptedText")) or truth(old) == truth(photo)


def compare_inputs(project, state, db=None):
    """Compare each distinct validation/test cohort once on a catalogue write, never on the line.

    A rename follows the same class. Unconfirmed edits still have their original marks.
    No model file or photo is opened. Only the digest and annotations of a named photo count.
    Which of its test photos are independent evidence is asked at the same time (``evidence_units``).
    """
    from . import evidence_units, missed_evidence
    digests = {job["manifestDigest"] for job in state["jobs"].values()
               if job.get("kind") == "training" and not job.get("deletedAt")
               and isinstance(job.get("manifestDigest"), str)}
    if not digests:
        state.pop("evaluationInputs", None)
        state.pop(evidence_units.KEY, None)
        return
    photos = state["photos"]
    if state.get("labelRequests"):
        from .label_requests import original_photos
        photos = original_photos(project, state)
    names = store.all_labels(state)

    hashes = {p.get("sha256") for p in photos.values()}
    spatial = project["task"] in ("detection", "segmentation")
    compared, memo = {}, {}
    renamed_state = dict(state, labelRenames=[(_name(old), _name(new)) for old, new in state.get("labelRenames") or ()])
    compared_names = [_name(name) for name in names]

    def matches(digest):
        try:
            cohort = _projection(project, digest)
            start, region = cohort.start, cohort.region
            if project["task"] == "classification" and (cohort.explicit or state.get("normal_label") or store.explicit_roles(state)):
                good, labels = ([missed_evidence.present_name(state, name, names, renames=start) for name in found]
                                for found in (cohort.good, cohort.labels))
                if {_name(name) for name in good} != {_name(name) for name in _good_in_force(state, labels)}:
                    return dict(change="good", photos=0)
            key = (cohort.signature, start)
            if key in compared:
                return compared[key] or region
            gone = exchanged = labels = unread = 0
            renaming = len(state.get("labelRenames") or ()) != start
            for pid, row in cohort.rows.items():
                sha, old, carried = row.sha, row.marks, row.carried
                photo = photos.get(pid)
                if carried:
                    if photo is not None or not sha or sha in hashes:
                        exchanged += 1
                    continue
                if not photo:
                    gone += 1
                    continue
                if not sha or not photo.get("sha256"):
                    unread += 1
                    continue
                if sha != photo["sha256"]:
                    exchanged += 1
                    continue
                if old is None:
                    if missed_evidence.confirmed(project, photo):
                        labels += 1
                    continue
                if renaming and "originalLabel" in old:
                    old = dict(old, label=_name(missed_evidence.present_name(state, old["originalLabel"], names, renames=start)))
                elif renaming:
                    old = missed_evidence.renamed(renamed_state, dict(old, renames=start), compared_names)
                if not _same_marks(old, _marks(photo, memo), spatial):
                    labels += 1
            for reason, n in (("unreadable", unread), ("gone", gone), ("photos", exchanged), ("labels", labels)):
                if n:
                    compared[key] = dict(change=reason, photos=n)
                    return compared[key]
            compared[key] = None
            # A region edit can update settings alone. The live digest is compared on each reading.
            return region
        except (ApiV2Error, OSError, ValueError, KeyError, TypeError, AttributeError):
            return dict(change="unreadable", photos=0)

    state["evaluationInputs"] = {digest: matches(digest) for digest in digests}
    evidence_units.compare(project, state, digests, lambda digest: _projection(project, digest).trained, db)
    compare_later(project, state, db, memo)


def check_catalogue(project, db, meta, jobs):
    """Bring an earlier catalogue or a newly registered training up to date.

    A training can have started from a snapshot older than the last edit, so
    compare it with the catalogue being committed, not its own input.
    """
    from . import evidence_units, photo_pages
    if project["task"] not in ("classification", "anomaly", "detection", "segmentation"):
        return
    answers, units = ({} if not isinstance(meta.get(key), dict) else meta[key] for key in ("evaluationInputs", evidence_units.KEY))
    missing = {mid: job for mid, job in jobs.items() if job.get("kind") == "training" and not job.get("deletedAt")
               and isinstance(job.get("manifestDigest"), str) and not (job["manifestDigest"] in answers and job["manifestDigest"] in units)}
    if missing:
        snapshot = dict(meta, jobs=missing, photos=photo_pages.records(db, "photos"))
        compare_inputs(project, snapshot, db)
        meta["evaluationInputs"] = {**answers, **snapshot["evaluationInputs"]}
        meta[evidence_units.KEY] = {**units, **snapshot[evidence_units.KEY]}


def input_change(state, entry):
    """Return one specific, counted difference, or no change."""
    from . import inspection_region
    digest = entry.get("manifestDigest")
    if not digest:
        return None
    answers = state.get("evaluationInputs")
    answer = answers.get(digest) if isinstance(answers, dict) else None
    if isinstance(answer, dict) and answer.get("change") in ("good", "gone", "photos", "labels", "unreadable"):
        return dict(change=answer["change"], photos=answer.get("photos", 0))
    if entry.get("trainingManifestDigest"):
        if not isinstance(answer, dict) or not answer.get("criterion") or not entry.get("modelId"):
            return dict(change="unreadable", photos=0)
        if answer.get("region") == inspection_region.digest_of(state.get(inspection_region.KEY)):
            if answer["criterion"] != criterion(state, entry["modelId"]):
                return dict(change="criterion", photos=0)
        answer = answer.get("region")
    if not isinstance(answer, str):
        return dict(change="unreadable", photos=0)
    if answer != inspection_region.digest_of(state.get(inspection_region.KEY)):
        return dict(change="region", photos=0)
    return None


def inputs_changed(state, entry):
    return input_change(state, entry) is not None


def referenced(state):
    for job in state["jobs"].values():
        if job.get("kind") == "search" and job.get("last_state") in ("done", "stopped", "failed"):
            continue
        if not job.get("deletedAt") and job.get("manifestDigest"):
            yield job["manifestDigest"]
            # A later evaluation that cannot be read names no input. ``collect`` keeps every input of such a model.
            yield from (digest for digest in _evaluation_inputs(job) if digest)


def _evaluation_inputs(job):
    """The input of each later evaluation of a model, None for one that cannot be read."""
    evaluations = job.get("evaluations") or []
    for item in evaluations if isinstance(evaluations, list) else [None]:
        digest = item.get("manifestDigest") if isinstance(item, dict) else None
        yield digest if isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest) else None


def _inputs_of_unread(project, state):
    """Every input that a model was evaluated on later, if one of these evaluations does not say which one it used."""
    root = store.v2_dir(project) / "manifests"
    unread = {job["manifestDigest"] for job in state["jobs"].values() if job.get("manifestDigest") and not job.get("deletedAt")
              and any(not digest or not (root / digest).is_dir() for digest in _evaluation_inputs(job))}
    if not unread:
        return
    for folder in root.glob("*"):
        try:
            source = read(project, folder.name)["options"].get("evaluationOf")
        except (ApiV2Error, OSError, AttributeError, KeyError, TypeError, ValueError):
            continue
        if source in unread:
            yield folder.name


def collect(project, state, protected_source=None):
    """Only called under the project lock, after deletion has committed."""
    if pinned(project) or any(j.get("preparing") and j.get("last_state") in ("queued","running","stopping") for j in state["jobs"].values()):
        return  # Snapshot and its objects are pinned until preparation settles.
    later = {digest for job in state["jobs"].values() for digest in _evaluation_inputs(job)}
    keep = {*referenced(state), *_inputs_of_unread(project, state)}
    from .missed_evidence import hashes
    recorded = hashes(project)
    live = {p["sha256"] for p in state["photos"].values()} | (recorded or set())
    for digest in keep:
        if digest in later and not directory(project, digest).is_dir():
            continue  # A damaged evaluation. Its photos are those of the training, which is kept.
        live.update(p["sha256"] for p in read(project, digest)["state"]["photos"].values())
    root = store.v2_dir(project)
    sources = {job.get("frozenSource") for job in state["jobs"].values() if not job.get("deletedAt")}
    if protected_source is not None:
        sources.add(str(protected_source))
    family_dirs = [*(root / "family-inputs").glob("*"), *root.glob("model-input-segmentation-*")]
    for folder in family_dirs:
        if str(folder) not in sources and folder.is_dir():
            shutil.rmtree(folder)
    for folder in (root / "manifests").glob("*"):
        if folder.name not in keep and folder.is_dir():
            shutil.rmtree(folder)
    for path in (root / "originals").glob("*/*"):
        if recorded is not None and path.name not in live:
            path.unlink(missing_ok=True)
    for path in (root / UPRIGHT_COPIES).glob("*/*"):
        if path.stat().st_nlink < 2:  # No kept training input holds it any more.
            path.unlink(missing_ok=True)


def _training_input(photo):
    # A later reader recognizing an unsupported format is not a file or label edit. Neither is the mark that a model
    # missed this photo.
    if "inputIssue" not in photo and "recordedMiss" not in photo:
        return photo
    return {key: value for key, value in photo.items() if key not in ("inputIssue", "recordedMiss")}


def _matches_baseline(photo, digest):
    photo = _training_input(photo)
    if digest_bytes(encoded(photo)) == digest:
        return True
    # Duplicate checks can add a pixel digest after training. Require the exact
    # old record (including the source digest) without just that new field.
    return bool(photo.get("sha256") and photo.get("pixelSha256")
                and digest_bytes(encoded({k: v for k, v in photo.items() if k != "pixelSha256"})) == digest)


def changes(project, state, active):
    result = []
    for model, job in state["jobs"].items():
        running = job.get("kind") == "training" and job.get("last_state", "queued") in ("queued", "starting", "running", "stopping")
        ref = job.get("manifestDigest") or job.get("inputReference")
        if not (running or model == active) or not ref:
            continue
        if job.get("manifestDigest"):
            manifest = read(project, ref)
        else:
            from .training_preparation import recorded
            manifest = {"state": recorded(project, ref)}
        current = state["photos"]
        # Hash-only baselines cannot identify the changed field. Preserve the full
        # edited list, even when only the training/evaluation assignment changed.
        split_only = None
        if "editBaseline" in manifest:
            frozen = manifest["editBaseline"]
            edited = sorted(pid for pid in current.keys() & frozen.keys()
                            if not _matches_baseline(current[pid], frozen[pid]))
        else:
            frozen = manifest["state"]["photos"]
            edited = []
            split_only = 0
            for pid in current.keys() & frozen.keys():
                before = _training_input(frozen[pid])
                after = _training_input(current[pid])
                if ("pixelSha256" not in before and after.get("pixelSha256")
                        and before.get("sha256") and before["sha256"] == after.get("sha256")):
                    after = {k: v for k, v in after.items() if k != "pixelSha256"}
                if after == before:
                    continue
                edited.append(pid)
                if {**after, "split": None} == {**before, "split": None}:
                    split_only += 1
            edited.sort()
        added = sorted(current.keys() - frozen.keys())
        from .missed_evidence import flag
        removed = sorted(pid for pid in frozen.keys() - current.keys()
                         if not ("editBaseline" not in manifest and flag(frozen[pid], "carried")))
        result.append(dict(modelId=model, manifestDigest=ref, running=running,
                           active=model == active, added=added, removed=removed, edited=edited,
                           splitOnlyCount=split_only, count=len(added) + len(removed) + len(edited)))
    return result
