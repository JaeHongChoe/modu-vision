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


def seal_legacy_photo(project, photo):
    source = store.photo_path(project, photo)
    root = store.v2_dir(project)
    if (not source.is_file() or not source.is_relative_to(root) or source.resolve() != source
            or not source.resolve().is_relative_to(root)):
        raise ApiV2Error(409, "photo_integrity", "학습에 사용한 원본 사진을 확인할 수 없습니다.")
    sealed = dict(photo, sha256=store.sha256_file(source))
    preserve(project, sealed, source=source)
    return sealed


def freeze(project, state, options, *, edit_baseline=None):
    snapshot = {key: state[key] for key in ("photos", "labels", "normal_label", "normal_aliases", "explicit_roles",
                "review_threshold", "missRateTarget", "targetReviewShare", "customSplit", "enhancementRecipe", "fieldHoldout",
                "directionEnabled", "variant", "autoOkOverride", "passRuleRevision", "fieldFrozenAt", "labelRenames")
                if key in state}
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
    from .field_evidence import excluded_inputs, prior_field_inputs
    parent = ((options.get("config_overrides") or {}).get("advanced") or {}).get("warmStart")
    if parent:
        hashes, groups, known = excluded_inputs(project, parent)
        manifest["inheritedInputs"] = dict(modelId=parent, known=known,
                                           hashes=sorted(hashes), groups=sorted(groups))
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


def _training_input(photo):
    # A later reader recognizing an unsupported format is not a file or label edit. Neither is the mark that a model
    # missed this photo.
    if "inputIssue" not in photo and "recordedMiss" not in photo:
        return photo
    return {key: value for key, value in photo.items() if key not in ("inputIssue", "recordedMiss")}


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
            current = {pid: digest_bytes(encoded(_training_input(photo))) for pid, photo in current.items()}
            edited = sorted(pid for pid in current.keys() & frozen.keys() if current[pid] != frozen[pid])
        else:
            frozen = manifest["state"]["photos"]
            edited = []
            split_only = 0
            for pid in current.keys() & frozen.keys():
                before = _training_input(frozen[pid])
                after = _training_input(current[pid])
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
