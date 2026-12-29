"""Identical photos that carry different class names block a training start.

The same bytes under two names ("OK" and "NG") teach the model nothing, and the one that is wrong hides a defect as
good. So does the same picture saved again (identical pixels in a different file): a photo imported now also carries
the hash of its decoded pixels (``pixelSha256``), and equal pixels count as the same photo. Two photos are the same
picture when their file hashes are equal or their pixel hashes are: a photo stored without a pixel hash (an earlier
version, the re-index, the sample project) is still recognized by its bytes, and the missing hashes are filled in
in the background (``fill_pixel_hashes``). The pixels are the upright ones, the picture a person and a model see, so a
photo that carries an orientation (EXIF) and its copy saved upright without one are the same picture. Hashes stored
before that rule described the pixels as stored; for photos that carry an orientation the upright hash is added once
per project beside the photo records (``uprightPixels``), and the records themselves stay as they are. A copy that was
resized, cropped or compressed again has other pixels and is not recognized (a similar photo is a different photo here).
The photo list marks such copies (``duplicateOf``); the duplicate screen lets a person keep one of each pair.
"""
import hashlib
import io
import logging
import threading
from collections import defaultdict
from pathlib import Path

from pydantic import BaseModel

from .errors import ApiV2Error

LISTED = 20
UPRIGHT = "uprightPixels"


class DuplicateGroup(BaseModel):
    photos: list[str]
    labels: list[str]


class DuplicateConflicts(BaseModel):
    """Shown by the pre-start check; a training start with any of these is refused (409 ``conflicting_duplicates``)."""
    count: int
    groups: list[DuplicateGroup]
    reviewPath: str


def pixel_digest(image):
    """Hash of the upright decoded pixels, independent of the file format and of how the file was compressed."""
    from PIL import ImageOps

    rgb = ImageOps.exif_transpose(image).convert("RGB")
    return hashlib.blake2b(f"{rgb.size[0]}x{rgb.size[1]}".encode() + rgb.tobytes(), digest_size=20).hexdigest()


def picture(state, photo, digest=None):
    """The pixels the model sees. Earlier rows keep their original hash for the input record."""
    upright = state and state.get(UPRIGHT)
    if upright and (hashes := upright.get("hashes")):
        return hashes.get(digest or photo.get("sha256")) or photo.get("pixelSha256")
    return photo.get("pixelSha256")


def same_pictures(state):
    """[[photo id, ...]] in the order photos were added: photos with equal file bytes or equal pixels (either one is
    enough, so a photo without a pixel hash is still matched by its bytes). Only groups of two or more are listed."""
    ordered = sorted(state["photos"].items(), key=lambda item: (item[1].get("added_at", 0), item[0]))
    parent = {pid: pid for pid, _ in ordered}

    def find(pid):
        while parent[pid] != pid:
            parent[pid] = parent[parent[pid]]
            pid = parent[pid]
        return pid

    seen = {}
    for pid, photo in ordered:
        for kind, digest in (("file", photo.get("sha256")), ("pixels", picture(state, photo))):
            if digest:
                other = seen.setdefault((kind, digest), pid)
                if other != pid:
                    parent[find(pid)] = find(other)
    members = defaultdict(list)
    for pid, _ in ordered:
        members[find(pid)].append(pid)
    return [ids for ids in members.values() if len(ids) > 1]


def copies(state):
    """{photo id: id of the first photo with identical bytes or identical pixels}."""
    return {pid: ids[0] for ids in same_pictures(state) for pid in ids[1:]}


def review_path(project_id):
    return f"/p/{project_id}/data?duplicates=1"


def groups(state):
    """[{photos: [name, ...], labels: [name, ...]}] of the same picture under different non-empty labels."""
    result = []
    for ids in same_pictures(state):
        photos = [state["photos"][pid] for pid in ids if state["photos"][pid].get("label")]
        labels = {p["label"] for p in photos}
        if len(labels) > 1:
            result.append(dict(photos=[p.get("name") or p.get("file") for p in photos], labels=sorted(labels)))
    return result


def conflicts(project, state):
    """The pre-start check's view of the same conflicts, or None."""
    if project["task"] not in ("classification", "anomaly"):
        return None
    found = groups(state)
    if not found:
        return None
    return dict(count=len(found), groups=found[:LISTED], reviewPath=review_path(project["id"]))


def require_none(project, state):
    if project["task"] not in ("classification", "anomaly"):
        return
    found = groups(state)
    if found:
        raise ApiV2Error(
            409, "conflicting_duplicates",
            f"같은 사진이 서로 다른 이름표로 {len(found)}건 들어 있어 학습을 시작할 수 없습니다. "
            "중복 사진 화면에서 남길 사진을 정한 뒤 다시 시작하십시오.",
            details=dict(count=len(found), groups=found[:LISTED], reviewPath=review_path(project["id"])))


FILL_BATCH = 100


def fill_pixel_hashes(project, stop=None):
    """Give every photo stored without a pixel hash the hash of its decoded pixels, and every photo that carries an
    orientation its upright hash (once per project). Returns how many were filled.

    The hash is read from the stored file, and only when that file still has the recorded file hash (a changed file
    keeps its record as it is). It is written in small batches under the project lock, never while reading files, and
    a second run has nothing left to do."""
    from PIL import Image

    from . import model_manifests, store

    if not store.is_v2_project(Path(project["project_dir"])):
        return 0
    state = store.read_state(project)
    todo = [(pid, photo["sha256"], store.photo_path(project, photo)) for pid, photo in state["photos"].items()
            if photo.get("sha256") and not photo.get("pixelSha256") and photo.get("file")]
    # Photos hashed before the upright rule. The marker is set only when every one of them could be answered.
    checked = (state.get(UPRIGHT) or {}).get("checked", False)
    stored = {} if checked else {photo["sha256"]: store.photo_path(project, photo) for photo in state["photos"].values()
                                 if photo.get("sha256") and photo.get("pixelSha256") and photo.get("file")}
    filled = 0
    for start in range(0, len(todo), FILL_BATCH):
        found = {}
        for pid, digest, path in todo[start:start + FILL_BATCH]:
            if stop is not None and stop.is_set():
                break
            try:
                data = path.read_bytes()
                if model_manifests.digest_bytes(data) != digest:
                    continue
                with Image.open(io.BytesIO(data)) as image:
                    image.load()
                    found[pid] = (digest, pixel_digest(image))
            except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
                continue
        if found:
            with store.transaction(project) as current:
                for pid, (digest, pixel) in found.items():
                    photo = current["photos"].get(pid)
                    if photo and photo.get("sha256") == digest and not photo.get("pixelSha256"):
                        photo["pixelSha256"] = pixel
                        filled += 1
                if project["task"] == "anomaly":
                    current["partitionsPending"] = True
        if stop is not None and stop.is_set():
            break
    if not checked:
        filled += _add_upright_hashes(project, stored, stop)
    elif not filled and project["task"] == "anomaly" and state[UPRIGHT].get("hashes"):
        # Projects checked by an earlier release still have the old part index.
        from . import photo_pages, splits
        with photo_pages.connection(project) as db:
            parts = dict(db.execute("SELECT id,gid FROM parts"))
        if any(len({parts.get(pid) for pid in ids}) > 1 for ids in splits.part_groups(state["photos"], state)):
            with store.transaction(project) as current:
                current["partitionsPending"] = True
    return filled


def _add_upright_hashes(project, stored, stop):
    """Read the header of each photo once and decode only those that carry an orientation."""
    from PIL import Image

    from . import model_manifests, store
    from .evaluation_orientation import turned

    known = (store.metadata(project)[0].get(UPRIGHT) or {}).get("hashes") or {}
    found, complete = {}, True
    for digest, path in stored.items():
        if stop is not None and stop.is_set():
            complete = False
            break
        if digest in known:
            continue
        try:
            if turned(path):
                data = path.read_bytes()
                if model_manifests.digest_bytes(data) != digest:
                    raise ValueError("the file is not the recorded one")
                with Image.open(io.BytesIO(data)) as image:
                    found[digest] = pixel_digest(image)
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            complete = False
    if found or complete:
        with store.transaction(project) as current:
            kept = current.setdefault(UPRIGHT, dict(hashes={}, checked=False))
            kept["hashes"].update(found)
            if found and project["task"] == "anomaly":
                current["partitionsPending"] = True
            kept["checked"] = complete
    return len(found)


def start_filling(app):
    """After a start: one pass over every project, away from the request path."""
    from backend.api.routes_project import _load_project_unfenced

    from . import decision_records, store

    stop = app.state.inspection_shutdown

    def run():
        for directory in sorted(Path(app.state.project_dir).glob("*")):
            if stop.is_set():
                return
            if directory.is_symlink() or not store.is_v2_project(directory):
                continue
            try:
                fill_pixel_hashes(_load_project_unfenced(directory), stop)
            except Exception:
                logging.getLogger(__name__).exception("Pixel hashes were not filled for %s", directory.name)

    thread = threading.Thread(target=run, name="PixelHashFill", daemon=True)
    thread.start()
    decision_records.background(app, thread)
    return thread
