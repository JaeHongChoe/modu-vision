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
import json
import logging
import threading
import time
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
SETTLED_SHARE = 20   # Of the time of the filling, at most one part in so many goes into looking at the whole project again.


def _keep_pixels(project, state, found):
    """Write the hashes of one chunk into the rows of its photos and read nothing else. Gives how many were written, and
    whether one of them is the picture of another photo as well. The triggers of the catalogue write down which photos these
    were, so every later save compares them, also one that comes before ``settle``."""
    from . import photo_pages, store
    pixels = photo_pages.PIXELS
    with store.project_lock(project), photo_pages.connection(project) as db:
        rows = []
        for pid, body in db.execute("SELECT id,body FROM photos WHERE id IN (SELECT value FROM json_each(?))", (json.dumps([*found]),)):
            photo = json.loads(body)
            digest, pixel = found[pid]
            if photo.get("sha256") == digest and not photo.get("pixelSha256"):
                photo["pixelSha256"] = pixel
                rows.append((json.dumps(photo), pid))
        db.executemany("UPDATE photos SET body=? WHERE id=?", rows)
        added = [found[pid][1] for _, pid in rows]
        tied = not {*added}.isdisjoint(((state.get(UPRIGHT) or {}).get("hashes") or {}).values()) or db.execute(
            f"SELECT 1 FROM photos WHERE {pixels} IN (SELECT value FROM json_each(?)) GROUP BY {pixels} HAVING count(*)>1 LIMIT 1",
            (json.dumps(added),)).fetchone() is not None
    return len(rows), tied


def _recorded(project, pid, digest):
    """The row of this photo, or None when it is gone or has another content. Under the project's lock the file lies where the
    row says: a move holds that lock until the catalogue has the new place."""
    from . import photo_pages
    with photo_pages.connection(project) as db:
        row = db.execute("SELECT body FROM photos WHERE id=?", (pid,)).fetchone()
    photo = json.loads(row[0]) if row else {}
    return photo if photo.get("sha256") == digest else None


def _content(project, pid, digest, path):
    """The bytes of this photo, or None when its file is not the recorded one. A new label moves the file, and the name is
    free for another photo then, so the place is read again under the lock, however often the photo was moved."""
    from . import model_manifests, store
    try:
        if model_manifests.digest_bytes(data := path.read_bytes()) == digest:
            return data
    except FileNotFoundError:
        pass
    with store.project_lock(project):
        if (photo := _recorded(project, pid, digest)) is None:
            return None
        data = store.photo_path(project, photo).read_bytes()
    return data if model_manifests.digest_bytes(data) == digest else None


def _begin_filling(project):
    """Written before the first hash, and taken away by the save that looked at the whole project: a start that finds it
    knows that the one before was cut off between the two."""
    from . import photo_pages, store
    with store.project_lock(project), photo_pages.connection(project) as db:
        state, _ = photo_pages.metadata(db)
        state.setdefault(UPRIGHT, dict(hashes={}, checked=False))["unsettled"] = True
        photo_pages.next_revision(db, state)
        db.execute("UPDATE meta SET body=?", (json.dumps({k: v for k, v in state.items() if k != "photoLabels"}),))


def fill_pixel_hashes(project, stop=None):
    """Give every photo stored without a pixel hash the hash of its decoded pixels, and every photo that carries an
    orientation its upright hash (once per project). Returns how many were filled.

    The hash is read from the stored file, and only when that file still has the recorded file hash (a changed file
    keeps its record as it is). It is written in small batches under the project lock, never while reading files, and
    a second run has nothing left to do.

    A batch writes its own photos. What rests on all photos (the comparison with the training inputs, the independent
    evidence, the parts, the number of copies) is asked by a whole save: once at the end, and before that when a batch shows
    that a photo is the picture of another one, because that can take evidence away from a pass. Such a save waits until the
    work since the last one took ``SETTLED_SHARE`` times as long, so the time grows with the photos and not with their square."""
    from PIL import Image

    from . import store

    if not store.is_v2_project(Path(project["project_dir"])):
        return 0
    state = store.read_state(project)
    todo = [(pid, photo["sha256"], store.photo_path(project, photo)) for pid, photo in state["photos"].items()
            if photo.get("sha256") and not photo.get("pixelSha256") and photo.get("file")]
    # Photos hashed before the upright rule. The marker is set only when every one of them could be answered.
    checked = (state.get(UPRIGHT) or {}).get("checked", False)
    stored = {} if checked else {photo["sha256"]: pid for pid, photo in state["photos"].items()
                                 if photo.get("sha256") and photo.get("pixelSha256") and photo.get("file")}
    filled, unsettled = 0, (state.get(UPRIGHT) or {}).get("unsettled", False)

    def settle(hashes=None, complete=None):
        with store.transaction(project) as current:
            kept = current.setdefault(UPRIGHT, dict(hashes={}, checked=False))
            kept.pop("unsettled", None)
            kept["hashes"].update(hashes or {})
            if complete is not None:
                kept["checked"] = complete
            if project["task"] == "anomaly" and (unsettled or hashes):
                current["partitionsPending"] = True

    begun, waiting, rests, since = unsettled, False, 0., time.monotonic()
    for start in range(0, len(todo), FILL_BATCH):
        found = {}
        for pid, digest, path in todo[start:start + FILL_BATCH]:
            if stop is not None and stop.is_set():
                break
            try:
                if (data := _content(project, pid, digest, path)) is None:
                    continue
                with Image.open(io.BytesIO(data)) as image:
                    image.load()
                    found[pid] = (digest, pixel_digest(image))
            except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
                continue
        if found:
            if not begun:
                _begin_filling(project)
                begun = True
            written, tied = _keep_pixels(project, state, found)
            filled, unsettled, waiting = filled + written, True, waiting or tied
        if stop is not None and stop.is_set():
            return filled   # the next start goes on, and looks at the whole project then
        if waiting and time.monotonic() - since >= SETTLED_SHARE * rests:
            asked = time.monotonic()
            settle()
            since, waiting, unsettled, begun = time.monotonic(), False, False, False
            rests = since - asked
    if not checked:
        hashes, complete = _upright_hashes(project, stored, stop)
        if unsettled or hashes or complete:
            settle(hashes, complete)
        filled += len(hashes)
    elif unsettled:
        settle()
    elif not filled and project["task"] == "anomaly" and state[UPRIGHT].get("hashes"):
        # Projects checked by an earlier release still have the old part index.
        from . import photo_pages, splits
        with photo_pages.connection(project) as db:
            parts = dict(db.execute("SELECT id,gid FROM parts"))
        if any(len({parts.get(pid) for pid in ids}) > 1 for ids in splits.part_groups(state["photos"], state)):
            with store.transaction(project) as current:
                current["partitionsPending"] = True
    return filled


def _upright_hashes(project, stored, stop):
    """Read the header of each photo once and decode only those that carry an orientation. ``({file: pixels}, every one of
    them could be answered)``. The header is read under the project's lock: outside it another photo can have the name by now,
    and its "not turned" would answer for this one."""
    from PIL import Image

    from . import store
    from .evaluation_orientation import turned

    known = (store.metadata(project)[0].get(UPRIGHT) or {}).get("hashes") or {}
    found, complete = {}, True
    for digest, pid in stored.items():
        if stop is not None and stop.is_set():
            complete = False
            break
        if digest in known:
            continue
        try:
            with store.project_lock(project):
                if (photo := _recorded(project, pid, digest)) is None:
                    raise ValueError("the photo is not there any more")
                look = turned(path := store.photo_path(project, photo))
            if look:
                if (data := _content(project, pid, digest, path)) is None:
                    raise ValueError("the file is not the recorded one")
                if turned(data):
                    with Image.open(io.BytesIO(data)) as image:
                        found[digest] = pixel_digest(image)
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            complete = False
    return found, complete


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
