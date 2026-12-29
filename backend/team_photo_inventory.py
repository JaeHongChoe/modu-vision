"""Inspect offline project data without opening a live (auto-migrating) photo catalogue."""

from contextlib import closing, contextmanager
import hashlib
import json
import re
import sqlite3

from backend.api.v2 import model_manifests, original_verification, photo_pages, store
from backend.api.v2.errors import ApiV2Error


def project_manifests(projects):
    """A damaged web project must not disappear from an otherwise successful backup."""
    marks = ("state.json", "catalog.sqlite", "catalog.sqlite-wal", "catalog.sqlite-journal",
             "photos", "unlabeled", "manifests", "originals", "originals-ready")
    for folder in sorted(projects.iterdir()):
        if not folder.is_dir():
            continue
        v2 = folder / "v2"
        if folder.is_symlink() or v2.is_symlink():
            raise ValueError("프로젝트 폴더는 바로 가기를 사용할 수 없습니다.")
        if not any((v2 / name).exists() or (v2 / name).is_symlink() for name in marks):
            # Desktop-only projects are still included in the archive.
            continue
        manifest, state = folder / "project.json", v2 / "state.json"
        if manifest.is_symlink() or state.is_symlink():
            raise ValueError("프로젝트 정보와 상태 파일은 바로 가기를 사용할 수 없습니다.")
        if not manifest.is_file() or not state.is_file():
            suffix = re.search(r"[0-9a-f]{8}$", folder.name)
            target = f"프로젝트 {suffix.group()} · " if suffix else ""
            raise ValueError(f"재확인 필요 · {target}프로젝트 정보 또는 상태 파일 누락")
        yield manifest


def _legacy(db, project):
    """Read a genuinely unmigrated catalogue in memory. Do not recreate a missing one on disk."""
    pid = project["id"]
    v2 = store.v2_dir(project)
    state = store.read_legacy(project)
    registered = {store.photo_path(project, photo) for photo in state["photos"].values()}
    roots = (store.photos_dir(project), store.unlabeled_dir(project))
    if (any(v2.glob("catalog.sqlite-*"))
            or (not registered and any(path.is_file() for path in (v2 / "originals").rglob("*")))
            or any(path not in registered for root in roots for path in root.rglob("*") if path.is_file())
            or (not state["jobs"] and any(root.is_dir() and any(root.iterdir())
                                          for root in (v2 / "manifests", v2.parent / "models")))):
        raise ValueError(f"재확인 필요 · 프로젝트 {pid} · 사진 목록 누락")
    db.executescript(photo_pages.SCHEMA)
    photo_pages.replace(db, project, state)
    db.commit()


def access_digest(state):
    """Who may open the project and with which role: access mode, team default role, individual roles, owner."""
    access = dict(mode=state.get("accessMode", "team"), defaultRole=state.get("teamDefaultRole"),
                  roles=state.get("projectRoles", {}), owner=state.get("projectOwner", state.get("created_by")))
    return hashlib.sha256(json.dumps(access, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


@contextmanager
def _catalogue(project):
    path = store.v2_dir(project) / "catalog.sqlite"
    if path.is_symlink():
        raise ValueError("사진 목록은 바로 가기를 사용할 수 없습니다.")
    exists = path.exists()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro" if exists else ":memory:", uri=True)) as db:
        if exists:
            # The marker still has to identify a readable project after moving the installation.
            store.read_legacy(project)
        else:
            _legacy(db, project)
        db.execute("begin")
        # A server that was stopped while it created the project leaves the file without its tables (photo_pages.create).
        there = db.execute("select 1 from sqlite_master where type='table' and name='meta'").fetchone()
        if not there or db.execute("select id from meta").fetchmany(2) != [(1,)]:
            raise ValueError(f"재확인 필요 · 프로젝트 {project['id']} · 사진 목록 정보 누락")
        yield db


def _photos(db, project, labels, checked, inventory):
    pid = project["id"]
    ready = (store.v2_dir(project) / "originals-ready").is_file()
    failures = {}
    if ready and db.execute("select 1 from sqlite_master where type='table' and name='original_transfer'").fetchone():
        transfer = db.execute("select errors from original_transfer where id=1").fetchone()
        if transfer:
            failures = json.loads(transfer[0])
            if not isinstance(failures, dict):
                raise ValueError(f"재확인 필요 · 프로젝트 {pid} · 사진 원본 보관 기록 불일치")

    count = 0
    roots = (store.photos_dir(project), store.unlabeled_dir(project))
    for key, label, split, filename, recorded, raw in db.execute(
        "select id,label,split,filename,digest,body from photos order by id"
    ):
        photo = json.loads(raw)
        if label != photo["label"] or filename != photo["file"].casefold() or recorded != photo.get("sha256"):
            raise ValueError(f"재확인 필요 · 프로젝트 {pid} · 사진 목록 정보 불일치")
        live = store.photo_path(project, photo)
        if (not any(live.is_relative_to(root) for root in roots)
                or live.is_symlink() or live.resolve() != live or not live.is_file()):
            raise original_verification.OriginalIntegrityError(pid, "사진 누락 또는 경로 불일치")
        content = original_verification.digest_file(live)
        if recorded is not None and recorded != content:
            raise original_verification.OriginalIntegrityError(pid, "사진 SHA-256 불일치")
        # Earlier installations can still be copying originals. Pin presence as well as content,
        # without finishing a transfer or inventing a copy during the backup.
        present = original_verification.check_original(
            project, content, checked, required=bool(recorded) and ready and key not in failures
        )
        # The split column is authoritative even when the cached body predates a repartition.
        identity = [key, photo["file"], photo.get("storageFolder"), label, split, photo.get("reviewed"), content, present]
        inventory.update(model_manifests.encoded(identity))
        for part in model_manifests.truth(photo, stored=True):
            inventory.update(part)
        if project["task"] == "classification" and label:
            labels.add(label)
        count += 1
    return count


def _models(db, project, checked, inventory):
    models, manifests = {}, set()
    for key, raw in db.execute("select id,body from jobs order by id"):
        job = json.loads(raw)
        references = list(model_manifests.referenced({"jobs": {key: job}}))
        manifests.update(references)
        if job["kind"] == "training" and not job.get("deletedAt"):
            if references:
                inventory.update(model_manifests.encoded([key, references]))
            if job.get("last_state") == "done":
                models[key] = bool(job.get("ocr"))
    original_verification.check_manifests(project, manifests, checked)
    return models


def inspect(project):
    """Return counts, a single content digest and the model file checks still to perform."""
    try:
        with _catalogue(project) as db:
            state, counts = photo_pages.metadata(db)
            labels = set(state.get("labels", []))
            inventory = hashlib.sha256()
            checked = set()
            total = _photos(db, project, labels, checked, inventory)
            if type(counts.get("total")) is not int or total != counts["total"]:
                raise ValueError(f"재확인 필요 · 프로젝트 {project['id']} · 사진 목록 수량 불일치")
            models = _models(db, project, checked, inventory)
            label_count = len(labels) if project["task"] == "classification" else len(state.get("labels", []))
            return total, label_count, inventory.hexdigest(), models, access_digest(state)
    except (sqlite3.Error, OSError, KeyError, TypeError, AttributeError, json.JSONDecodeError, ApiV2Error) as exc:
        raise ValueError(f"재확인 필요 · 프로젝트 {project['id']} · 사진 목록이나 학습 입력 기록을 읽을 수 없습니다.") from exc
