"""Review and verify exact duplicates before removing copies from the photo board."""

import hashlib
import json

from . import access, photo_pages, store
from .errors import ApiV2Error


def requested(state):
    """A photo another person is asked to check must not disappear as a spare copy."""
    from .label_requests import photo_of, request_ids  # Also of a request that cannot be interpreted otherwise.
    return {photo_of(state["labelRequests"][identifier]) for identifier in request_ids(state)} - {None}


def _organized(db, ids):
    """These records are keyed by photo id. Equal pixels do not make them interchangeable."""
    ids = list(ids)
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    found = set()
    for start in range(0, len(ids), 500):
        batch = ids[start:start + 500]
        marks = ",".join("?" for _ in batch)
        for table, condition in (("photo_tags", ""), ("photo_assign", ""),
                                 ("photo_info", " AND source IS NOT 'exif'")):
            if table in tables:
                found.update(row[0] for row in db.execute(
                    f"SELECT id FROM {table} WHERE id IN ({marks}){condition}", batch))
    return found


def _info(first_id, first, copy_id, copy, protected):
    # The stamp covers both labels, even when one is absent, and both photo revisions.
    stamp = hashlib.sha256(json.dumps([first_id, first, copy_id, copy], sort_keys=True).encode()).hexdigest()
    separate = any(p.get(k) for p in (first, copy) for k in (
        "labelmeShapes", "pendingLabel", "importedImageLabels", "smartProposal", "smartSeed", "groupKey",
    ))
    return dict(name=first["file"], label=first["label"], stamp=stamp,
                protected=separate or first_id in protected or copy_id in protected)


def review_page(db, state, photos, duplicates):
    """Include the first file even when the user has not loaded its bin or page."""
    copies = {pid: duplicates[pid] for pid in photos if pid in duplicates}
    if not copies:
        return {}
    originals = set(copies.values())
    marks = ",".join("?" for _ in originals)
    rows = db.execute(f"SELECT id,json_set(body,'$.split',split) FROM photos WHERE id IN ({marks})",
                      list(originals))
    first = {pid: json.loads(body) for pid, body in rows}
    protected = _organized(db, originals | copies.keys()) | state.get("expertFlags", {}).keys() | requested(state)
    return {pid: _info(other, first[other], pid, photos[pid], protected) for pid, other in copies.items()}


def verify(request, project, state, ids, checks, resolve):
    """Check the exact reviewed pairs under the project lock, before deleting even one file."""
    from .routes import _duplicates

    changed = ApiV2Error(409, "duplicate_changed", "사진이나 이름표가 바뀌었습니다. 중복 사진을 다시 확인하십시오.")
    if (project["task"] not in ("classification", "anomaly") or not checks or len(checks) != len(ids)
            or (resolve and len(ids) != 1) or (not resolve and set(checks) != set(ids))):
        raise changed
    first = _duplicates(state)
    if not checks.keys() <= first.keys():
        raise changed
    checked = set(checks) | {first[pid] for pid in checks}
    if resolve and ids[0] not in checked:
        raise changed
    with photo_pages.connection(project) as db:
        protected = _organized(db, checked) | state.get("expertFlags", {}).keys() | requested(state)
    photos = state["photos"]
    for pid, stamp in checks.items():
        other = first[pid]
        info = _info(other, photos[other], pid, photos[pid], protected)
        if info["stamp"] != stamp or info["protected"]:
            raise changed
        if resolve and not photos[pid if ids[0] == other else other]["label"]:
            raise changed
        if info["label"] != photos[pid]["label"] and not resolve:
            raise ApiV2Error(409, "duplicate_labels", "서로 다른 이름표가 있습니다. 남길 사진을 한 쌍씩 정하십시오.")
    for pid in checked:
        access.check_photo_claim(request, state, pid)
        photo = photos[pid]
        path = store.photo_path(project, photo)
        try:
            intact = (not path.is_symlink() and not path.parent.is_symlink() and path.is_file()
                      and store.sha256_file(path) == photo["sha256"])
        except OSError:
            intact = False
        if not intact:
            raise ApiV2Error(409, "photo_integrity", "중복 사진 원본의 내용을 확인할 수 없습니다.")
