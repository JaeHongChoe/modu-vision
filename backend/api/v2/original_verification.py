"""Integrity checks of the originals backing a project, including retained evaluations."""

import hashlib
import json
import os
import re
import stat

from . import model_manifests, store
from .errors import ApiV2Error, storage_full


class OriginalIntegrityError(ValueError):
    """A known project's missing or inconsistent photo, separate from catalogue errors."""

    def __init__(self, project_id, reason):
        self.project_id = project_id
        super().__init__(f"재확인 필요 · 프로젝트 {project_id} · {reason}")


def digest_file(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def check_original(project, content, checked, *, required):
    if content in checked:
        return True
    pid = project["id"]
    path = model_manifests.object_path(project, content)
    if path.is_symlink() or path.resolve() != path:
        raise OriginalIntegrityError(pid, "사진 원본 경로 불일치")
    if not path.exists():
        if required:
            raise OriginalIntegrityError(pid, "사진 원본 누락")
        return False
    if not path.is_file() or digest_file(path) != content:
        raise OriginalIntegrityError(pid, "사진 원본 SHA-256 불일치")
    checked.add(content)
    return True


def check_manifests(project, manifests, checked):
    from .missed_evidence import flag
    # A deleted or relabelled photo can still be the sole input to a retained evaluation.
    for digest in sorted(manifests):
        if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError(f"재확인 필요 · 프로젝트 {project['id']} · 학습 입력 기록 불일치")
        path = model_manifests.directory(project, digest) / "manifest.json"
        if path.is_symlink() or path.resolve() != path or not path.is_file():
            raise ValueError(f"재확인 필요 · 프로젝트 {project['id']} · 학습 입력 기록 누락 또는 경로 불일치")
        for photo in model_manifests.read(project, digest)["state"]["photos"].values():
            # A recorded miss whose picture was already lost is stated as such in the evaluation itself.
            if not flag(photo, "unreadable"):
                check_original(project, photo["sha256"], checked, required=True)


def disk_photos(project):
    """Enumerate both managed roots in full. A skipped subtree must never count as a deletion."""
    from backend.engine.dataset_loaders import SUPPORTED_IMAGE_EXTENSIONS

    pending = [store.unlabeled_dir(project), store.photos_dir(project)]
    try:
        while pending:
            folder = pending.pop()
            if not stat.S_ISDIR(folder.lstat().st_mode):
                raise OSError("unavailable photo folder")
            # Path.rglob and os.walk without an error handler can hide directory read failures.
            with os.scandir(folder) as entries:
                for entry in entries:
                    path = folder / entry.name
                    mode = entry.stat(follow_symlinks=False).st_mode
                    if stat.S_ISLNK(mode):
                        raise ApiV2Error(409, "photo_folder_link",
                                         "사진 폴더의 바로 가기(심볼릭 링크)를 제거한 뒤 다시 확인하십시오.")
                    if stat.S_ISDIR(mode):
                        pending.append(path)
                    elif path.suffix.lower() in SUPPORTED_IMAGE_EXTENSIONS:
                        if not stat.S_ISREG(mode):
                            raise OSError("unavailable photo")
                        yield path, store.sha256_file(path)
    except OSError as exc:
        if storage_full(exc):
            raise
        raise ApiV2Error(409, "photo_folder_unavailable",
                         "사진 폴더 전체를 읽을 수 없어 색인을 변경하지 않았습니다. "
                         "서버의 폴더 위치와 읽기 권한을 확인한 뒤 다시 시도하십시오.") from exc


def reindex_snapshot(project, state, state_revision):
    """Bind the reviewed numbers to every path and digest, including unregistered files."""
    from backend.api import routes_project as projects

    root = store.v2_dir(project)
    name = projects._load_project(root.parent)["name"]
    old = {store.photo_path(project, photo): (pid, photo) for pid, photo in state["photos"].items()}
    if len(old) != len(state["photos"]) or any(
        not re.fullmatch(r"[0-9a-f]{64}", str(photo.get("sha256"))) for _, photo in old.values()
    ):
        raise ApiV2Error(409, "photo_digest_unknown",
                         "사진의 경로나 해시 기록으로 기존 사진을 구별할 수 없습니다. 정상 백업과 대조하십시오.")
    files = dict(disk_photos(project))
    contents = sorted((path.relative_to(root).as_posix(), digest) for path, digest in files.items())
    revision = hashlib.sha256(json.dumps([project["id"], name, project["task"], state_revision, contents]).encode()).hexdigest()
    common = files.keys() & old.keys()
    matching = sum(files[path] == old[path][1]["sha256"] for path in common)
    preview = dict(projectName=name, revision=revision, registered=len(old), indexed=len(files),
                   unchanged=matching, changed=len(common) - matching,
                   added=len(files) - len(common), missing=len(old) - len(common))
    return preview, old, files


def reindex_changed():
    raise ApiV2Error(412, "photo_index_changed",
                     "확인한 뒤 사진 폴더나 프로젝트가 바뀌어 색인을 변경하지 않았습니다. "
                     "사진과 백업을 대조하고 재색인을 다시 선택하십시오.")


def verify_storage(project, state, *, reindex=False):
    """Verify the administrator's photo folder. Only a confirmed reindex can fill a missing copy."""
    checked = set()
    missing = set()
    try:
        for photo in state["photos"].values():
            digest = photo["sha256"]
            if check_original(project, digest, checked, required=False):
                continue
            if reindex:
                # preserve() validates the new copy against the live digest. Never overwrite an
                # existing original, even when it disagrees with the current editable file.
                model_manifests.preserve(project, photo)
                check_original(project, digest, checked, required=True)
            else:
                missing.add(digest)
        # Missing originals for current, already verified photos have a recovery path. An older
        # training input that no longer has a live copy needs a known-good backup instead.
        check_manifests(project, set(model_manifests.referenced(state)), checked | missing)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, ApiV2Error) as exc:
        if storage_full(exc):
            raise
        raise ApiV2Error(409, "stored_original_integrity",
                         "보관한 원본이나 학습 입력 기록을 확인할 수 없습니다. "
                         "사진과 백업을 보존하고 정상 백업을 별도 위치에 복원해 대조하십시오.") from exc
    if missing:
        if not (store.v2_dir(project) / "originals-ready").is_file():
            raise ApiV2Error(409, "original_transfer_pending",
                             "보관한 원본이 아직 준비되지 않았습니다. 원본 보관이 끝난 뒤 다시 확인하십시오.")
        raise ApiV2Error(409, "stored_original_missing",
                         "현재 사진은 색인과 같지만 보관한 원본이 빠졌습니다. "
                         "사진과 백업을 대조한 뒤 재색인하면 같은 사진으로 빠진 원본을 다시 보관합니다.")
