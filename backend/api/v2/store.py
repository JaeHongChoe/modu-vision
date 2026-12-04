"""Per-project state of the /api/v2 facade.

A v2 project keeps photo identities and classes in its catalogue:

    <project_dir>/v2/photos/<key>/<file>     labeled photos in opaque class folders
    <project_dir>/v2/unlabeled/<file>        photos without a label (outside the source, so never trained on)
    <project_dir>/v2/catalog.sqlite          photos, splits, digests, jobs and request receipts
    <project_dir>/v2/state.json              v2 marker and migration source for older projects

Photo IDs stay stable through label changes. Existing catalogues retain their legacy folders until files move.
Frozen training inputs carry a folder-to-class map and saved split manifest for the classification loader.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import re
import threading
import time
import unicodedata
import uuid
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from typing import Dict, Iterator, List, Optional

from backend.api.v2.errors import ApiV2Error

STATE_VERSION = 1
SPLIT_SEED = 42
PHOTO_ID = re.compile(r"^p_[0-9a-f]{32}$")
MAX_LABEL = 100

_LOCKS: Dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()


def project_lock(project: dict) -> threading.RLock:
    """One lock per project folder, so two projects never wait on each other."""
    key = str(Path(project["project_dir"]).resolve())
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(key, threading.RLock())


def v2_dir(project: dict) -> Path:
    return Path(project["project_dir"]).resolve() / "v2"


def photos_dir(project: dict) -> Path:
    return v2_dir(project) / "photos"


def unlabeled_dir(project: dict) -> Path:
    return v2_dir(project) / "unlabeled"


def state_file(project: dict) -> Path:
    return v2_dir(project) / "state.json"


def is_v2_project(project_dir: Path) -> bool:
    return (Path(project_dir) / "v2" / "state.json").is_file()


def _empty_state() -> dict:
    return {"version": STATE_VERSION, "photos": {}, "jobs": {}}


def init_project(project: dict) -> None:
    for folder in (photos_dir(project), unlabeled_dir(project)):
        folder.mkdir(parents=True, exist_ok=True)
    if not state_file(project).is_file():
        (v2_dir(project) / "originals-ready").touch()
        state_file(project).write_text(json.dumps(_empty_state()), encoding="utf-8")


def read_legacy(project: dict) -> dict:
    path = state_file(project)
    if not path.is_file():
        return _empty_state()
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("version") != STATE_VERSION:
        raise ApiV2Error(409, "state_unreadable", "프로젝트의 사진 기록을 읽을 수 없습니다.")
    return data


def read_state(project: dict) -> dict:
    from .photo_pages import connection, metadata, records, finish_partitions
    with project_lock(project), connection(project) as db:
        state, _ = metadata(db)
        finish_partitions(db,project,state)
        return dict(state, photos=records(db,"photos"), jobs=records(db,"jobs"))


def write_state(project: dict, state: dict) -> None:
    from .photo_pages import connection, replace
    with project_lock(project), connection(project) as db:
        replace(db,project,state)


@contextmanager
def transaction(project: dict) -> Iterator[dict]:
    """Read-modify-write of the project's state under its lock; written only when the block succeeds."""
    with project_lock(project):
        state = read_state(project)
        yield state
        write_state(project, state)


# ---------------------------------------------------------------- labels and files

def clean_label(name: object) -> str:
    """User-provided text, independent of the project's storage layout."""
    if (not isinstance(name, str) or not 1 <= len(name.strip()) <= MAX_LABEL
            or any(unicodedata.category(ch) in {"Cc", "Cs"} for ch in name)):
        # Escape malformed Unicode scalars so the refusal itself remains serializable.
        detail = name.encode("utf-8", errors="backslashreplace").decode("utf-8") if isinstance(name, str) else None
        raise ApiV2Error(422, "invalid_label", f"이름표는 제어 문자 없이 1~{MAX_LABEL}자로 입력하십시오.",
                         details={"label": detail})
    return name.strip()


def class_folder(label):
    """Opaque folder key for new files. Legacy photo records retain their original layout."""
    return "class-" + hashlib.sha512(label.encode("utf-8")).hexdigest()


def photo_folder(photo):
    return photo.get("storageFolder") or photo["label"]


def all_labels(state: dict) -> List[str]:
    """Labels with photos plus labels created empty (state["labels"]); an empty label has no folder, so the engine
    never sees a class without photos."""
    names = {p["label"] for p in state["photos"].values() if p["label"]} | set(state.get("labels", []))
    return sorted(names, key=str.casefold)


def find_label(state: dict, label: str) -> Optional[str]:
    """The existing spelling of a label, compared without case for compatibility with previously saved labels."""
    return next((name for name in all_labels(state) if name.casefold() == label.casefold()), None)


def canonical_label(state: dict, label: str) -> str:
    return find_label(state, label) or label


def normal_label(state: dict) -> Optional[str]:
    """The label recorded as normal / good, in the spelling of the existing label when there is one."""
    recorded = state.get("normal_label")
    if not recorded:
        return None
    return find_label(state, recorded) or recorded


def normal_names(state: dict) -> List[str]:
    """The recorded normal label and the earlier names it had (a model trained before a rename keeps its classes)."""
    current = normal_label(state)
    return [current, *state.get("normal_aliases", [])] if current else []


def set_normal_label(state: dict, label: Optional[str]) -> None:
    state["normal_label"] = label
    state["normal_aliases"] = []


def review_threshold(state: dict) -> float:
    from backend.api.v2.verdict import DEFAULT_REVIEW_THRESHOLD
    value = state.get("review_threshold")
    return DEFAULT_REVIEW_THRESHOLD if value is None else float(value)


def label_taken(state: dict, name: str) -> None:
    """A label (re)named to an old name of the normal label is a different label now: drop that alias."""
    state["normal_aliases"] = [a for a in state.get("normal_aliases", []) if a.casefold() != name.casefold()]


def rename_label(project: dict, state: dict, old: str, new: str) -> None:
    """Update the label and move existing files through the catalogue's recovery journal."""
    from .moves import apply
    selected = [pid for pid, photo in state["photos"].items() if photo["label"] == old]
    was_normal = normal_label(state) == old
    state["labels"] = [new if name == old else name for name in state.get("labels", [])]
    label_taken(state, new)
    if was_normal:
        aliases = [a for a in [old, *state.get("normal_aliases", [])] if a.casefold() != new.casefold()]
        state["normal_label"], state["normal_aliases"] = new, list(dict.fromkeys(aliases))
    apply(project, state, selected, new, keep_old_labels=False)


def delete_photo(project: dict, state: dict, photo_id: str) -> None:
    photo = state["photos"].pop(photo_id)
    state.setdefault("photoTombstones", {})[photo_id] = photo["sha256"]
    path = photo_path(project, photo)
    from . import original_transfer, model_manifests
    pending = any(j.get("preparing") and j.get("last_state") in ("queued","running","stopping")
                  for j in state["jobs"].values())
    if (pending and not original_transfer.marker(project).is_file() and path.is_file()
            and not model_manifests.object_path(project,photo["sha256"]).exists()):
        retired = v2_dir(project) / ".retired-originals" / photo["sha256"]
        retired.parent.mkdir(exist_ok=True)
        os.replace(path,retired)
    else:
        path.unlink(missing_ok=True)
    folder = path.parent
    if folder not in (unlabeled_dir(project), photos_dir(project)) and folder.is_dir() and not any(folder.iterdir()):
        folder.rmdir()
        # the label stays listed (as an empty label) until it is deleted explicitly
        if photo["label"] and photo["label"] not in state.setdefault("labels", []):
            state["labels"].append(photo["label"])


def photo_path(project: dict, photo: dict) -> Path:
    if project.get("task") in ("detection","segmentation"):
        return photos_dir(project) / photo["file"]
    return (photos_dir(project) / photo_folder(photo) / photo["file"]) if photo["label"] else (unlabeled_dir(project) / photo["file"])


def free_file_name(folder: Path, name: str, taken: set) -> str:
    stem, suffix = os.path.splitext(name)
    candidate, index = name, 1
    while candidate.casefold() in taken or (folder / candidate).exists():
        index += 1
        candidate = f"{stem}-{index}{suffix}"
    taken.add(candidate.casefold())
    return candidate


def new_photo_id() -> str:
    return "p_" + uuid.uuid4().hex


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def move_photo(project: dict, state: dict, photo_id: str, label: Optional[str]) -> dict:
    """Move one photo to another label folder (or to unlabeled); its id and split stay."""
    photo = state["photos"][photo_id]
    if photo["label"] == label:
        return photo
    source = photo_path(project, photo)
    target_folder = photos_dir(project) / class_folder(label) if label else unlabeled_dir(project)
    old_label = photo["label"]
    target_folder.mkdir(parents=True, exist_ok=True)
    taken = {p.name.casefold() for p in target_folder.iterdir()}
    name = free_file_name(target_folder, photo["file"], taken)
    os.replace(source, target_folder / name)
    old_folder = source.parent
    photo.update(label=label, file=name, storageFolder=class_folder(label) if label else None)
    if label is None:
        photo["split"] = None
    if old_folder != unlabeled_dir(project) and old_folder.is_dir() and not any(old_folder.iterdir()):
        old_folder.rmdir()  # an empty folder would still be read as a class with no photos
        if old_label not in state.setdefault("labels", []):
            state["labels"].append(old_label)  # the label stays, empty, until it is deleted
    return photo


# ---------------------------------------------------------------- split

def assign_splits(state: dict) -> bool:
    """Give every labeled photo without a split one, per label and deterministic; existing assignments stay.

    The server chooses the ratios: below 30 labeled photos, 75% train and 25% validation (no separate test set, so
    results are measured on the validation split that also selected the checkpoint); from 30 photos, 70/15/15.
    Returns whether anything changed."""
    labeled = [pid for pid, p in state["photos"].items() if p["label"]]
    with_test = len(labeled) >= 30
    ratios = {"train": 0.70, "val": 0.15, "test": 0.15} if with_test else {"train": 0.75, "val": 0.25, "test": 0.0}
    changed = False
    by_label: Dict[str, List[str]] = {}
    for pid in sorted(labeled):
        by_label.setdefault(state["photos"][pid]["label"], []).append(pid)
    # Previously assigned photos retain their split. Route identical bytes to the
    # same split on future imports, even if a user gives a duplicate another label.
    prior = {}
    for pid in sorted(labeled):
        photo = state["photos"][pid]
        if photo.get("sha256") and photo.get("split") in ratios:
            prior.setdefault(photo["sha256"], photo["split"])
    for label, ids in sorted(by_label.items()):
        pending = [pid for pid in ids if state["photos"][pid].get("split") not in ("train", "val", "test")]
        if not pending:
            continue
        random.Random(f"{SPLIT_SEED}:{label}").shuffle(pending)
        counts = {name: sum(state["photos"][pid].get("split") == name for pid in ids) for name in ratios}
        for pid in pending:
            total = sum(counts.values()) + 1
            # The split furthest below its share takes the photo; validation first so a small label gets one.
            order = ["val", "test", "train"]
            best = max((name for name in order if ratios[name] > 0),
                       key=lambda name: (ratios[name] * total - counts[name], -order.index(name)))
            digest = state["photos"][pid].get("sha256")
            if digest:
                best = prior.setdefault(digest, best)
            state["photos"][pid]["split"] = best
            counts[best] += 1
            changed = True
    return changed


def write_split_manifest(project: dict, state: dict, source=None) -> None:
    """Write the engine's saved split for the source: exactly the labeled photos, as the loader requires."""
    from backend.api.routes_dataset import _write_split_manifest
    assignments = {f"{photo_folder(p)}/{p['file']}": p["split"] for p in state["photos"].values()
                   if p["label"] and p.get("split") in ("train", "val", "test")}
    _write_split_manifest(source or photos_dir(project), assignments, (state.get("customSplit") or {}).get("seed", SPLIT_SEED))


# ---------------------------------------------------------------- jobs

def add_job(state: dict, job_id: str, kind: str, **extra) -> None:
    state["jobs"][job_id] = {"kind": kind, "created_at": time.time(), **extra}


def job_entry(project: dict, job_id: str) -> dict:
    """The job if it was started for this project through v2; any other id is 404."""
    if not isinstance(job_id, str) or len(job_id) > 128:
        raise ApiV2Error(404, "not_found", "작업을 이 프로젝트에서 찾을 수 없습니다.")
    from .photo_pages import connection
    with connection(project) as db:
        row = db.execute("SELECT body FROM jobs WHERE id=?", (job_id,)).fetchone()
    entry = json.loads(row[0]) if row else None
    if entry is None:
        raise ApiV2Error(404, "not_found", "작업을 이 프로젝트에서 찾을 수 없습니다.")
    return entry


def safe_relative_path(raw: object) -> PurePosixPath:
    """A client-supplied relative path: no absolute paths, drive letters, '..', empty or hidden components."""
    if not isinstance(raw, str) or not raw or len(raw) > 1024 or "\0" in raw:
        raise ApiV2Error(422, "invalid_path", "파일 경로가 올바르지 않습니다.")
    path = PurePosixPath(raw.replace("\\", "/"))
    parts = path.parts
    if any(unicodedata.category(char) in {"Cc", "Cs"} for char in raw):
        raise ApiV2Error(422, "invalid_path", "제어 문자가 들어간 파일 이름은 사용할 수 없습니다.")
    # Leave room for the collision suffix when storing repeated filenames.
    if any(len(part.encode("utf-8")) > 240 for part in parts):
        raise ApiV2Error(422, "invalid_path", "파일 또는 폴더 이름은 UTF-8 240바이트 이하여야 합니다.")
    if path.is_absolute() or not parts or any(part in ("", ".", "..") or ":" in part for part in parts):
        raise ApiV2Error(422, "invalid_path", f"상대 경로만 보낼 수 있습니다: {raw[:80]!r}")
    return path


@contextmanager
def edit_job(project, jid):
    from . import photo_pages
    with project_lock(project), photo_pages.connection(project) as db:
        entry = job_entry(project,jid)
        yield entry
        db.execute("DELETE FROM jobs WHERE id=?", (jid,))
        photo_pages.insert_jobs(db,{jid:entry})


def metadata(project):
    from . import photo_pages
    with photo_pages.connection(project) as db:
        return photo_pages.metadata(db)


def snapshot_state(project):
    """Read one committed catalog version for a background evaluation."""
    from . import photo_pages
    with photo_pages.connection(project) as db:
        db.execute("BEGIN")
        state, _ = photo_pages.metadata(db)
        return dict(state,photos=photo_pages.records(db,"photos"),jobs=photo_pages.records(db,"jobs"))
