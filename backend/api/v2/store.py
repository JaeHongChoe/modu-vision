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
import re
import threading
import time
import unicodedata
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Callable, Dict, Iterator, List, Optional

from backend.api.v2 import at_rest
from backend.api.v2.errors import ApiV2Error

STATE_VERSION = 1
SPLIT_SEED = 42
PHOTO_ID = re.compile(r"^p_[0-9a-f]{32}$")
MAX_LABEL = 100

_LOCKS: Dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()


class ListedProject(dict):
    """A row of a list below a resolved root, with every component checked for links by the manifest reader."""

    def __init__(self, project, directory):
        super().__init__(project)
        self.directory = directory
        self.folder = directory / "v2"
        self.key = str(self.folder)
        self.storage = None
        self.before = None   # the state of its files before the first of them was read (``at_rest.before_reading``)


def project_lock(project: dict) -> threading.RLock:
    """One lock per project folder, so two projects never wait on each other."""
    key = str(project.directory if isinstance(project, ListedProject) else Path(project["project_dir"]).resolve())
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(key, threading.RLock())


def v2_dir(project: dict) -> Path:
    if isinstance(project, ListedProject):
        return project.folder
    return Path(project["project_dir"]).resolve() / "v2"


def v2_key(project: dict) -> str:
    """``v2_dir`` as text. A list asks it many times of each project."""
    return project.key if isinstance(project, ListedProject) else str(v2_dir(project))


def photos_dir(project: dict) -> Path:
    return v2_dir(project) / "photos"


def unlabeled_dir(project: dict) -> Path:
    return v2_dir(project) / "unlabeled"


def state_file(project: dict) -> Path:
    return v2_dir(project) / "state.json"


def file_there(path):
    """Is this file of an inspection there, as a file? False as well for one in a folder nobody may enter, where
    ``Path.is_file`` raises: one inspection that does not open keeps no list from anybody. (Whether it is a link:
    ``os.path.islink``, which answers in the same way.)"""
    return os.path.isfile(path)


def run_file(root):
    """The same of the inspection's own file. One that is there and does not open is found by the follow-up loop
    (``unstarted.inspections_again``) or by whoever asks ``unstarted.does_not_open``."""
    return file_there(root / "run.sqlite")


def is_v2_project(project_dir: Path) -> bool:
    return os.path.isfile(f"{project_dir}/v2/state.json")


def _empty_state() -> dict:
    from .access import DEFAULT_ROLE
    return {"version": STATE_VERSION, "photos": {}, "jobs": {}, "designationHistory": [], "autoPassPolicyVersion": 1,
            "evaluationFilesNotedAt": datetime.now(timezone.utc).isoformat(),  # model_binding: no model from before
            "teamDefaultRole": DEFAULT_ROLE}


def init_project(project: dict, *, team_default_role: str = "viewer") -> None:
    for folder in (photos_dir(project), unlabeled_dir(project)):
        folder.mkdir(parents=True, exist_ok=True)
    if not state_file(project).is_file():
        (v2_dir(project) / "originals-ready").touch()
        state_file(project).write_text(json.dumps(dict(_empty_state(), teamDefaultRole=team_default_role)), encoding="utf-8")


class State(dict):
    """A project's settings as they were read, and the project's ``v2`` folder. Facts about the project that are kept
    outside its settings are found through it (drift_gate); a plain copy does not have it and finds none."""
    directory: Path | None = None

    def extended(self, **more):
        state = State(self, **more)
        state.directory = self.directory
        return state


def copied(state, **more) -> State:
    """The same settings with other values in some places, of the same project (``State``)."""
    return state.extended(**more) if isinstance(state, State) else State(state, **more)


def read_legacy(project: dict) -> dict:
    path = state_file(project)
    if not path.is_file():
        return _empty_state()
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("version") != STATE_VERSION:
        raise ApiV2Error(409, "state_unreadable", "프로젝트의 사진 기록을 읽을 수 없습니다.")
    return data


def preview_state(project: dict) -> dict:
    """Do not finalize partitions, migrate a legacy catalogue or refresh indexes for a card."""
    from .photo_pages import arranged_connection, metadata, records

    with project_lock(project), arranged_connection(project) as db:
        state, _ = metadata(db)
        return state.extended(photos=records(db, "photos"), jobs=records(db, "jobs"))


def read_state(project: dict, *, few=False) -> dict:
    """``few``: for a save that changes a few photos. They are read when they are asked for (``photo_rows.Photos``)."""
    from .photo_pages import connection, metadata, records, finish_partitions
    with project_lock(project), connection(project) as db:
        state, _ = metadata(db)
        finish_partitions(db,project,state)
        photos = None if few else records(db,"photos")
        state = state.extended(photos=photos, jobs=records(db,"jobs"))
    if few:
        state["photos"] = _few(project, state)
    return state


def _few(project, state):
    from . import photo_pages, photo_rows, read_form
    with photo_pages.connection(project) as db:
        if read_form.active():
            return photo_pages.records(db, "photos")
        return photo_rows.Photos(project, db, state.get(photo_pages.REVISION) or 0)


def write_state(project: dict, state: dict) -> None:
    from . import read_form
    from .photo_pages import connection, replace
    read_form.require_write()
    with project_lock(project), connection(project) as db:
        replace(db,project,state)


# A local caller can require a final read under the project lock. No guard can grant access.
check_before_update: ContextVar[Callable[[dict, dict], None] | None] = ContextVar("check_before_update", default=None)


def require_approved(project: dict, state: dict | None = None) -> None:
    """The final check of an approval, under the project lock and before anything is stored."""
    check = check_before_update.get()
    if check is not None:
        check(project, state if state is not None else preview_state(project))


def _next_state(project: dict, few=False) -> dict:
    """The state a change starts from. The splits that an import left open are arranged in a private copy here and
    stored together with the change. A change that is refused stores neither."""
    from .photo_pages import connection, metadata, records
    with connection(project) as db:
        state, _ = metadata(db)
        if not state.get("partitionsPending"):
            state = state.extended(photos=None if few else records(db, "photos"), jobs=records(db, "jobs"))
    if "jobs" in state:
        return state.extended(photos=_few(project, state)) if few else state
    # The copy counted its own writes. The change is stored over the revision that the catalogue has.
    return preview_state(project).extended(stateRevision=state.get("stateRevision", 0))


@contextmanager
def transaction(project: dict, *, few=False) -> Iterator[dict]:
    """Read-modify-write of the project's state under its lock; written only when the block succeeds. ``few`` as in
    ``read_state``."""
    from . import read_form
    read_form.require_write()
    with project_lock(project):
        state = _next_state(project, few)
        require_approved(project, state)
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


def photo_labels(counts):
    """Labels with at least one photo, from the same catalogue snapshot as the settings."""
    labels = next((counts[key] for key in ("reviewedBoxesPerClass", "photosPerClass", "labels")
                   if key in counts), None)
    if labels is None and "calibrationGood" in counts and "defects" in counts:
        # Anomaly projects have two fixed roles and no class vocabulary to extend.
        # The first read can finish assigning validation parts. Neither
        # partition counts nor a change of split creates a new defect class.
        return []
    if not isinstance(labels, dict) or any(type(n) is not int or n < 0 for n in labels.values()):
        return None
    return sorted(name for name, count in labels.items() if count)


def without_photos(settings: dict, counts: dict) -> dict:
    """The state of a project from its settings and counts alone (``metadata``): every label of today, and no photo."""
    from .model_description import catalogue_labels
    return copied(settings, photos={}, photoLabels=photo_labels(counts),
                  labels=[*dict.fromkeys([*catalogue_labels(settings), *(counts.get("labels") or {})])])


def all_labels(state: dict) -> List[str]:
    """Labels with photos plus labels created empty (state["labels"]); an empty label has no folder, so the engine
    never sees a class without photos."""
    from .model_description import catalogue_labels
    photos = state["photos"]
    used = photos.labels() if hasattr(photos, "labels") else {p["label"] for p in photos.values() if p["label"]}
    names = used | set(catalogue_labels(state))
    return sorted(names, key=lambda name: (name.casefold(), name))   # two that differ in capitals only: always in one order


def search_text(text: str) -> str:
    """Normalize only comparisons. Keep the original photo name and part number in every receipt."""
    return unicodedata.normalize("NFC", text)


def register_search(db):
    # Older catalogs and decision records can use either spelling. Do not rename their files.
    db.create_function("search_nfc", 1, lambda text: search_text(text) if text else text, deterministic=True)


def label_key(name: str) -> str:
    """The one answer to "the same name": names with equal keys are one name, whatever their Unicode form or case. Every
    comparison of label names uses it, but for ``role_key``. File names, classes and model records keep the original
    text."""
    return search_text(name).casefold()


def role_key(name: str) -> str:
    """Which spellings have the good role: the recorded ones, without regard to case. Narrower than ``label_key``: two
    labels of an old project can differ in their Unicode form only, and an update must never give the good role to the
    one that the operator did not approve. A label that comes back in another form keeps the old one among its earlier
    names, so its models are read as before."""
    return name.casefold()


def same_label(one: str, other: str) -> bool:
    return label_key(one) == label_key(other)


def named(names, name: str) -> Optional[str]:
    """The one of ``names`` that is ``name``. Two labels of an old project can look the same: the one with exactly this
    spelling goes first."""
    return name if name in names else next((other for other in names if same_label(other, name)), None)


def looks_like(one: str, other: str) -> bool:
    return one.casefold() == other.casefold() or label_key(one) == label_key(other)


def distinct_labels(names):
    """Never choose between two existing labels which look identical on the board."""
    index = {}
    for name in names:
        if index.setdefault(label_key(name), name) != name:
            raise ApiV2Error(422, "ambiguous_label",
                             "같게 보이는 이름표가 있습니다. 사진과 이름표에서 한쪽의 이름을 바꾸거나, "
                             "사진이 없는 쪽을 삭제하십시오.")
    return index


def find_label(state: dict, label: str) -> Optional[str]:
    """Exact references must still address each old label separately for repair."""
    names = all_labels(state)
    if label in names:
        return label
    key = label_key(label)
    matches = [name for name in names if same_label(name, label)]
    return distinct_labels(matches).get(key)


def canonical_label(state: dict, label: str) -> str:
    from .label_names import folded
    return folded(state, label)


def normal_label(state: dict) -> Optional[str]:
    """The label recorded as normal / good, in the spelling of the existing label when there is one."""
    recorded = state.get("normal_label")
    if not recorded:
        return None
    labels = all_labels(state)   # of two that differ in their capitals only, the one that was named
    return recorded if recorded in labels else next((name for name in labels if role_key(name) == role_key(recorded)), recorded)


def explicit_roles(state: dict) -> bool:
    """Older web projects recorded their kind but did not store a separate role policy."""
    return state.get("explicit_roles", state.get("variant") in ("goodbad", "kinds"))


def normal_names(state: dict) -> Optional[List[str]]:
    """None means sorting was chosen. Only legacy projects with no role policy return an empty list."""
    current = normal_label(state)
    if current:
        from .label_names import good_aliases
        return [current, *good_aliases(state)]
    return None if explicit_roles(state) else []


CRITERION_EVENTS = "criterionEvents"


def criterion_event(state: dict, kind: str, actor: str) -> None:
    """Record when a part of the criterion in use was changed (evaluation_sheets.py counts only later evidence).

    A change back is one more event. Without an operating model nothing is judged by the setting yet, and its
    designation is an event of its own."""
    from datetime import datetime, timezone
    if state.get("activeModelId"):
        state[CRITERION_EVENTS] = [*state.get(CRITERION_EVENTS, []), dict(
            kind=kind, at=datetime.now(timezone.utc).isoformat(), actor=actor)][-200:]


def invalidate_normal_role(state: dict, actor: str) -> None:
    """A return to an old role must not revive its approval or a pending automatic pass."""
    criterion_event(state, "normal_label", actor)
    state["normalRevision"] = state.get("normalRevision", 0) + 1
    invalidate_pass_exceptions(state, actor, "양품 이름표가 바뀌어 자동 합격 예외를 해제했습니다.",
                               changed_rule=bool(state.get("normal_label") or state["normalRevision"] > 1))


def invalidate_pass_exceptions(state: dict, actor: str, reason: str, *, changed_rule=True, at=None, origin=None) -> None:
    """Expire outstanding approvals and drafts inside the transaction that changes the decision rule."""
    from datetime import datetime, timezone

    if changed_rule:
        # A -> B -> A must still reject the approval dialog opened before B.
        state["passRuleRevision"] = state.get("passRuleRevision", 0) + 1
    approvals = [state.pop(key, None) or {} for key in ("autoPassException", "autoOkOverride")]
    legacy = state.pop("legacyUnverifiedPass", None)
    if legacy or any(item.get("enabled") for item in approvals):
        state.setdefault("passCriterionHistory", []).append(dict(
            at=at or datetime.now(timezone.utc).isoformat(), actor=actor, modelId=state.get("activeModelId"),
            reason=reason, allowException=False, **({"origin": origin} if origin else {})))


def leaves_good_role_behind(state: dict, label: str) -> bool:
    """``label`` goes, and it only looks like the recorded good label, which no label of today carries: the role would stay on a
    name that nobody has, for whichever label takes it next."""
    recorded = state.get("normal_label")
    return bool(recorded) and normal_label(state) not in all_labels(state) and looks_like(recorded, label)


def ask_for_good_label(state: dict, reason: str, *, actor="server", origin=None) -> None:
    """The good role ends without another one, and nothing passes until a person names the good label."""
    from datetime import datetime, timezone
    criterion_event(state, "normal_label", actor)
    state.update(explicit_roles=True, normal_label=None, normal_aliases=[], normalLabelRequired=True,
                 normalRevision=state.get("normalRevision", 0) + 1)
    invalidate_pass_exceptions(state, actor, "양품 이름표를 확인할 수 없어 자동 합격 예외를 해제했습니다.", origin=origin)
    state.setdefault("passCriterionHistory", []).append(dict(
        at=datetime.now(timezone.utc).isoformat(), actor=actor, modelId=state.get("activeModelId"), normalLabel=None,
        reason=reason, **({"origin": origin} if origin else {})))


def end_missing_role(project: dict, state: dict, labels, trained, *, origin=None, before=None) -> bool:
    """The good label is in no list and on no photo (``labels``): its role ends. Without a training (``trained()``) nobody can
    tell: the good label of a new project is chosen before any label is there. ``before``: called while the role stands."""
    good = state.get("normal_label")
    if (project["task"] != "classification" or not good
            or good.casefold() in {label.casefold() for label in labels} or not trained()):
        return False
    if before:
        before()
    ask_for_good_label(
        state, f"양품 이름표(‘{good}’)가 사진과 이름표 목록에 없어 양품 지정을 해제하고 자동 합격과 라인 검사를 중지했습니다.", origin=origin)
    return True


def label_taken(state: dict, name: str) -> None:
    """Another label has this name, or had it: it is no earlier name of the good label any more, in no capitals."""
    from .label_names import end
    aliases = state.get("normal_aliases") or []
    ended = [alias for alias in aliases if role_key(alias) == role_key(name)]
    if ended:
        end(state, ended)
        state["normal_aliases"] = [alias for alias in aliases if alias not in ended]
        invalidate_normal_role(state, "server")


def set_normal_label(state: dict, label: Optional[str], *, actor="server") -> None:
    if label == state.get("normal_label") and explicit_roles(state):
        return  # Re-saving the current choice must preserve its earlier names.
    if state.get("activeModelId") or label != state.get("normal_label") or state.get("normal_aliases"):
        invalidate_normal_role(state, actor)
    from . import label_names
    label_names.keep_aliases(state)
    if label:
        state.pop("normalLabelRequired", None)
    state["normal_label"] = label
    state["normal_aliases"] = label_names.earlier_names(state, label)
    state["normal_aliases"] = label_names.good_aliases(state)


DEFAULT_MISS_RATE_TARGET = .05


def miss_rate_target(state: dict) -> float:
    """The miss-rate target in force: the project's own, but never looser than the shipped default.

    A manager may tighten it freely. A looser value (stored by an earlier version) is not honored: it would open
    automatic pass on less evidence than the default asks for."""
    value = state.get("missRateTarget")
    return DEFAULT_MISS_RATE_TARGET if value is None else min(float(value), DEFAULT_MISS_RATE_TARGET)


def require_target_within_default(value) -> None:
    """Refuse a miss-rate target looser than the shipped default, for everyone."""
    if value is not None and value > DEFAULT_MISS_RATE_TARGET + 1e-12:
        raise ApiV2Error(422, "miss_rate_target_too_loose",
                         f"불량을 놓칠 수 있는 비율의 목표는 기본값({DEFAULT_MISS_RATE_TARGET:.0%})보다 느슨하게 정할 수 없습니다. "
                         f"{DEFAULT_MISS_RATE_TARGET:.0%} 이하의 값을 입력하십시오.",
                         details={"maximum": DEFAULT_MISS_RATE_TARGET})


def review_threshold(state: dict) -> float:
    from backend.api.v2.verdict import DEFAULT_REVIEW_THRESHOLD
    value = state.get("review_threshold")
    return DEFAULT_REVIEW_THRESHOLD if value is None else float(value)


def renamed_aliases(state: dict, old: str, new: str) -> list[str]:
    """The earlier names of the renamed good label, both for the preview and for the commit."""
    return list(dict.fromkeys(a for a in [old, *state.get("normal_aliases", [])] if role_key(a) != role_key(new)))


def rename_label(project: dict, state: dict, old: str, new: str) -> None:
    """Update the label and move existing files through the catalogue's recovery journal."""
    from .moves import apply
    selected = [pid for pid, photo in state["photos"].items() if photo["label"] == old]
    was_normal = normal_label(state) == old
    if not was_normal and leaves_good_role_behind(state, old):
        ask_for_good_label(state, f"양품 이름표(‘{state['normal_label']}’)와 같게 보이는 이름표의 이름이 바뀌어 양품 지정을 해제하고 "
                                  "자동 합격과 라인 검사를 중지했습니다.")
    state["labels"] = [new if name == old else name for name in state.get("labels", [])]
    if was_normal:
        criterion_event(state, "normal_label", "server")
        state["normal_label"], state["normal_aliases"] = new, renamed_aliases(state, old, new)
    apply(project, state, selected, new, keep_old_labels=False)


def delete_photo(project: dict, state: dict, photo_id: str) -> None:
    """Drop the photo from ``state``; its file goes after the catalogue commit (call inside ``moves.journaled``)."""
    photo = state["photos"].pop(photo_id)
    state.setdefault("photoTombstones", {})[photo_id] = photo["sha256"]
    path = photo_path(project, photo)
    from . import original_transfer, model_manifests, moves
    pending = any(j.get("preparing") and j.get("last_state") in ("queued","running","stopping")
                  for j in state["jobs"].values())
    retired = None
    if (pending and not original_transfer.marker(project).is_file() and path.is_file()
            and not model_manifests.object_path(project,photo["sha256"]).exists()):
        retired = v2_dir(project) / ".retired-originals" / photo["sha256"]
    folder = path.parent
    if (folder not in (unlabeled_dir(project), photos_dir(project)) and folder.is_dir()
            and not any(p != path and not moves.deleting(project, p) for p in folder.iterdir())):
        # the label stays listed (as an empty label) until it is deleted explicitly
        if photo["label"] and photo["label"] not in state.setdefault("labels", []):
            state["labels"].append(photo["label"])
    moves.defer_delete(project, photo_id, path, retired)


def photo_path(project: dict, photo: dict) -> Path:
    if project.get("task") in ("detection","segmentation"):
        return photos_dir(project) / photo["file"]
    return (photos_dir(project) / photo_folder(photo) / photo["file"]) if photo["label"] else (unlabeled_dir(project) / photo["file"])


def names_in(folder: Path) -> set:
    """The names in a folder, without regard to case."""
    return {name.casefold() for name in os.listdir(folder)}


def empty(folder: Path) -> bool:
    with os.scandir(folder) as entries:
        return next(entries, None) is None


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
    name = free_file_name(target_folder, photo["file"], names_in(target_folder))
    from . import moves
    moves.record(project, photo_id, source, target_folder / name)
    os.replace(source, target_folder / name)
    old_folder = source.parent
    photo.update(label=label, file=name, storageFolder=class_folder(label) if label else None)
    if label is None:
        photo["split"] = None
    if old_folder != unlabeled_dir(project) and old_folder.is_dir() and empty(old_folder):
        old_folder.rmdir()  # an empty folder would still be read as a class with no photos
        if old_label not in state.setdefault("labels", []):
            state["labels"].append(old_label)  # the label stays, empty, until it is deleted
    return photo


# ---------------------------------------------------------------- split

def draw_order(photos: dict, ids=None) -> List[str]:
    """Photo ids in the order that a draw starts from: by what the photos hold, then by their file names.

    An id is new with every upload. Ordered by it, the same photos would be divided differently each time and give
    another model (R188)."""
    return sorted(photos if ids is None else ids,
                  key=lambda pid: (photos[pid].get("sha256") or "", photos[pid].get("file") or "", pid))


def assign_splits(state: dict) -> bool:
    """Give every labeled photo without a split one, deterministically; see ``splits`` for the rules.

    A default draw keeps the split a photo has. Custom shares redraw photos that no training used yet.
    One that an earlier training recorded elsewhere is left as it is found, so that
    the training start can say so. Returns whether anything changed."""
    from . import splits

    custom = splits.chosen("classification", state)
    photos = state["photos"]
    if hasattr(photos, "linked"):
        moved, _ = splits.drawn("classification", state, sticky=not custom, **(custom or dict(seed=SPLIT_SEED)))
        kept = splits.record(state) if moved else {}
        photos.load(moved)
        moved = {pid: side for pid, side in moved.items() if side and not (
            photos[pid].get("split") in splits.SPLITS and photos[pid].get("sha256") in kept)}
        for pid, side in moved.items():
            photos[pid]["split"] = side
        return bool(moved)
    kept = splits.record(state)
    changed = False
    assigned = splits.assign("classification", state["photos"], kept, state=state, sticky=not custom,
                             **(custom or dict(seed=SPLIT_SEED)))
    for pid, split in assigned.items():
        photo = state["photos"][pid]
        if photo.get("split") in splits.SPLITS and photo.get("sha256") in kept:
            continue
        if photo.get("split") != split:
            photo["split"] = split
            changed = True
    return changed


def write_split_manifest(project: dict, state: dict, source=None) -> None:
    """Write the engine's saved split for the source: exactly the labeled photos, as the loader requires."""
    from backend.api.routes_dataset import _write_split_manifest
    photos = state["photos"]
    if hasattr(photos, "files"):
        assignments = {f"{folder}/{file}": split for folder, file, split in photos.files()}
    else:
        assignments = {f"{photo_folder(p)}/{p['file']}": p["split"] for p in photos.values()
                       if p["label"] and p.get("split") in ("train", "val", "test")}
    _write_split_manifest(source or photos_dir(project), assignments, (state.get("customSplit") or {}).get("seed", SPLIT_SEED))


# ---------------------------------------------------------------- jobs

def add_job(state: dict, job_id: str, kind: str, **extra) -> None:
    state["jobs"][job_id] = {"kind": kind, "created_at": time.time(), **extra}


class JobRow(dict):
    """The row of a job. ``mark`` says which state of the catalogue it was read from, and ``damaged`` which of its results
    are, once they were checked (``stored_results``). A copy made with ``dict`` knows neither."""
    mark = damaged = None


def catalogue_mark(project: dict):
    """What the catalogue is now. SQLite counts every commit in the header of the file, once it stands there."""
    path = v2_dir(project) / "catalog.sqlite"
    try:
        found = at_rest.store_mark(path)
        with path.open("rb") as stream:
            return found and (*found, stream.read(28)[24:])
    except OSError:
        return None


_readings: ContextVar[dict | None] = ContextVar("job_readings", default=None)


@contextmanager
def one_reading() -> Iterator[None]:
    """Within it ``job_entry`` reads and parses the row of a job once, until something is committed to the catalogue. With
    many kept comparisons one reading takes long. Whoever is given the row does not write into its parts."""
    token = _readings.set({})
    try:
        yield
    finally:
        _readings.reset(token)


def job_entry(project: dict, job_id: str) -> dict:
    """The job if it was started for this project through v2; any other id is 404."""
    if not isinstance(job_id, str) or len(job_id) > 128:
        raise ApiV2Error(404, "not_found", "작업을 이 프로젝트에서 찾을 수 없습니다.")
    from . import read_form
    from .photo_pages import connection
    mark = None if read_form.active() or read_form.collects() else catalogue_mark(project)  # Before the row, so a later commit is never missed.
    kept, key = _readings.get(), (str(project["project_dir"]), job_id)
    if kept is not None and mark and key in kept and kept[key].mark == mark:
        entry = JobRow(kept[key])
        entry.mark = mark
        return entry   # nothing is collected here: there would be no mark
    with connection(project) as db:
        row = db.execute("SELECT body FROM jobs WHERE id=?", (job_id,)).fetchone()
    entry = json.loads(row[0]) if row else None
    if entry is None:
        raise ApiV2Error(404, "not_found", "작업을 이 프로젝트에서 찾을 수 없습니다.")
    entry = JobRow(entry)
    entry.mark = mark
    if kept is not None and mark:
        kept[key] = entry
        entry = JobRow(entry)
        entry.mark = mark
    return read_form.as_recorded(job_id, entry)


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
    from . import photo_pages, read_form
    read_form.require_write()
    with project_lock(project), photo_pages.connection(project) as db:
        entry = dict(job_entry(project,jid))
        yield entry
        db.execute("DELETE FROM jobs WHERE id=?", (jid,))
        photo_pages.insert_jobs(db,{jid:entry},project)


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
        return state.extended(photos=photo_pages.records(db,"photos"),jobs=photo_pages.records(db,"jobs"))
