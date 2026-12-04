"""Project-local immutable originals and canonical training inputs."""

from contextlib import contextmanager
from collections import Counter
import threading
import errno
import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path

from . import store
from .errors import ApiV2Error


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


def freeze(project, state, options, *, edit_baseline=None):
    snapshot = {key: state[key] for key in ("photos", "labels", "normal_label", "normal_aliases",
                "review_threshold", "missRateTarget", "targetReviewShare", "customSplit", "enhancementRecipe", "fieldHoldout",
                "directionEnabled", "variant", "autoOkOverride", "fieldFrozenAt") if key in state}
    manifest = dict(version=1, task=project["task"], state=snapshot, options=options)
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
        for photo in state["photos"].values():
            original = preserve(project, photo)
            if project["task"] == "classification" and photo.get("label"):
                folder = store.photo_folder(photo)
                dest = stage / "photos" / folder / photo["file"]
                if photo.get("storageFolder"):
                    folders[folder] = photo["label"]
                dest.parent.mkdir(parents=True, exist_ok=True)
                os.link(original, dest)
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
    inputs = read(project, digest)["state"] if digest and not job.get("deletedAt") else {"photos": {}}
    return dict(inputs, jobs={model: job})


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


def truth(photo):
    """Comparable semantic annotation components, excluding reviewer and revision metadata."""
    fields = ("label", "maskClasses", "maskPng", "labelmeShapes", "acceptedText")
    parts = [encoded([key, photo[key]]) for key in fields if photo.get(key) is not None]
    for box in photo.get("boxes", []):
        parts.append(encoded({key: box[key] for key in ("cls", "x", "y", "w", "h", "rotated") if key in box}))
    return sorted(parts)


def referenced(state):
    for job in state["jobs"].values():
        if job.get("kind") == "search" and job.get("last_state") in ("done", "stopped", "failed"):
            continue
        if not job.get("deletedAt") and job.get("manifestDigest"):
            yield job["manifestDigest"]
            yield from (e["manifestDigest"] for e in job.get("evaluations", []))


def collect(project, state, protected_source=None):
    """Only called under the project lock, after deletion has committed."""
    if pinned(project) or any(j.get("preparing") and j.get("last_state") in ("queued","running","stopping") for j in state["jobs"].values()):
        return  # Snapshot and its objects are pinned until preparation settles.
    keep = set(referenced(state))
    live = {p["sha256"] for p in state["photos"].values()}
    for digest in keep:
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
        if path.name not in live:
            path.unlink(missing_ok=True)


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
        if "editBaseline" in manifest:
            frozen = manifest["editBaseline"]
            current = {pid: digest_bytes(encoded(photo)) for pid, photo in current.items()}
        else:
            frozen = manifest["state"]["photos"]
        added = sorted(current.keys() - frozen.keys())
        removed = sorted(frozen.keys() - current.keys())
        edited = sorted(pid for pid in current.keys() & frozen.keys() if current[pid] != frozen[pid])
        result.append(dict(modelId=model, manifestDigest=ref, running=running,
                           active=model == active, added=added, removed=removed, edited=edited,
                           count=len(added) + len(removed) + len(edited)))
    return result
