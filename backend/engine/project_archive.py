"""Verified, self-contained project backups restored into a fresh workspace."""

from __future__ import annotations

from contextlib import closing, ExitStack
import hashlib
import json
import os
import re
import shutil
import sqlite3
import secrets
import socket
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any, Iterable
from zipfile import ZIP_STORED, ZipFile, BadZipFile, LargeZipFile


MAX_SOURCE_BYTES = 2 * 1024**3
MAX_TOTAL_BYTES = 4 * 1024**3
MAX_FILES = 100_000
_CHUNK = 1024 * 1024
_PROJECT_COORDINATION_FILES = {
    'migration_admission.lock',
    '.retention/runtime_lifecycle.lock',
    'runtime_service/runtime_lifecycle.lock',
}


class ArchiveError(ValueError):
    def __init__(self, message: str, status_code: int = 422):
        super().__init__(message)
        self.status_code = status_code


def _files(root: Path, excluded_root: Path | None = None, *, skip_sqlite_journals: bool = False) -> Iterable[Path]:
    for directory, folders, files in os.walk(root, followlinks=False):
        parent = Path(directory)
        for name in folders:
            if (parent / name).is_symlink():
                raise ArchiveError("Project or source contains a symbolic link")
        if excluded_root is not None:
            folders[:] = [name for name in folders if parent / name != excluded_root]
        folders.sort()
        for name in sorted(files):
            if name.startswith('.annotation-atomic-'):
                continue  # Private publication backups are not project artifacts.
            path = parent / name
            if path == root / 'v2' / 'photo-orientation.jsonl':
                continue  # Grows while the photos of older models are checked. A restored project is checked again.
            if path.is_symlink():
                raise ArchiveError("Project or source contains an unsupported file or symbolic link")
            if skip_sqlite_journals and name.endswith(("-wal", "-shm")) and _sqlite_file(path.with_name(name[:-4])):
                continue
            if not path.is_file():
                raise ArchiveError("Project or source contains an unsupported file or symbolic link")
            yield path


def _digest_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(_CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _source_key(path: Path) -> str:
    return hashlib.sha256(str(path.resolve()).encode("utf-8")).hexdigest()[:16]


def _split_key(path: Path) -> str:
    return hashlib.sha256(str(path.resolve()).encode("utf-8")).hexdigest()


def _safe_member(name: str) -> bool:
    if not isinstance(name, str) or "\\" in name or name.startswith("/"):
        return False
    parts = Path(name).parts
    return len(parts) >= 2 and parts[0] in {"project", "source"} and all(part not in {"", ".", ".."} for part in parts)


def _content_digest(value: dict[str, Any]) -> str:
    unsigned = {key: item for key, item in value.items() if key != "content_digest"}
    canonical = json.dumps(unsigned, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _dataset_fingerprint(project_dir: Path, source_dir: Path, labelset_id: str | None = None, *, source_identity: Path | None = None) -> str:
    """Use the selected labels and split from project-scoped training verification."""
    from backend.engine.dataset_fingerprint import fingerprint_dataset
    from backend.engine.project_labelsets import labelset_root, load_labelsets

    selected_id = labelset_id if labelset_id is not None else load_labelsets(project_dir)["active_id"]
    return fingerprint_dataset(
        source_dir, studio_root=labelset_root(project_dir, selected_id),
        split_manifest=project_dir / "dataset" / "splits" / f"{_split_key(source_identity or source_dir)}.json",
        use_scope=False, _source_identity=source_identity,
    )


def _labelset_dataset_fingerprints(project_dir: Path, source_dir: Path) -> tuple[str, dict[str, str]]:
    from backend.engine.project_labelsets import load_labelsets

    registry = load_labelsets(project_dir)
    return registry["active_id"], {
        row["id"]: _dataset_fingerprint(project_dir, source_dir, row["id"])
        for row in registry["labelsets"]
    }


def _sqlite_file(path: Path) -> bool:
    if path.suffix not in {".sqlite3", ".sqlite", ".db"} or not path.is_file():
        return False
    with path.open("rb") as source:
        return source.read(16) == b"SQLite format 3\x00"


def _sqlite_snapshot(path: Path, directory: Path) -> Path:
    snapshot = directory / f"{uuid.uuid4().hex}.sqlite3"
    source = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=10)
    target = sqlite3.connect(snapshot)
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()
    return snapshot


def create_archive(project: dict[str, Any], destination_dir: Path) -> dict[str, Any]:
    from backend.engine.artifact_retention import ArtifactRetention
    from backend.engine.runtime_process_control import runtime_state_lock
    retention=ArtifactRetention(project['project_dir'])
    try:
        with retention.lock(),ExitStack() as scope:
            runtime=Path(project['project_dir'])/'runtime_service'
            if runtime.is_dir():scope.enter_context(runtime_state_lock(runtime))
            retention.refresh_references(project)
            identifier=retention.begin_backup()
            try:
                result=_create_archive(project,destination_dir,retention_manifest={'backup_id':identifier,'audit_cursor':retention.audit_cursor()})
                result.update(backup_id=identifier,backup_status='archive_verified',restore_status='unverified',archive_sha256=_digest_file(Path(result['archive_path'])))
                retention.finish_backup(identifier,result)
                return result
            except Exception:
                retention.fail_backup(identifier)
                raise
    except ValueError as exc:
        if isinstance(exc,ArchiveError):raise
        raise ArchiveError(str(exc),409) from exc


def _create_archive(project: dict[str, Any], destination_dir: Path, *, retention_manifest=None) -> dict[str, Any]:
    from backend.engine.archive_credentials import check_credentials, portable_service, sanitize_fleet_database
    project_dir = Path(project["project_dir"]).resolve()
    source_text = project.get("source_dataset_dir")
    source_dir = Path(source_text).resolve() if source_text else None
    destination_dir = Path(destination_dir).expanduser().resolve()
    if (destination_dir == project_dir or destination_dir.is_relative_to(project_dir)
            or source_dir is not None and (destination_dir == source_dir or destination_dir.is_relative_to(source_dir))):
        raise ArchiveError("Choose a backup folder outside the project and source dataset")
    if not (project_dir / "project.json").is_file():
        raise ArchiveError("Project manifest is missing")
    if source_dir is not None and not source_dir.is_dir():
        raise ArchiveError("Source dataset is unavailable; backup cannot include it")
    if source_dir is not None and project_dir.is_relative_to(source_dir):
        raise ArchiveError("Source dataset must not contain the project workspace")

    source_active_set, source_fingerprints = (
        _labelset_dataset_fingerprints(project_dir, source_dir) if source_dir else (None, {})
    )
    source_fingerprint = source_fingerprints.get(source_active_set)

    inventory: list[tuple[str, Path, int]] = []
    source_bytes = total_bytes = 0

    def note(prefix, folder, paths):
        nonlocal source_bytes, total_bytes
        for path in paths:
            relative = path.relative_to(folder).as_posix()
            # These are live coordination handles, not restorable data. Windows
            # prohibits reading their locked byte while backup owns the locks.
            # Scope the exclusion to exact project paths: source/user .lock
            # files, and the SQLite snapshot handling, remain unchanged.
            if prefix == 'project' and relative in _PROJECT_COORDINATION_FILES:
                continue
            if prefix == 'project' and relative.startswith('runtime_service/install/'):
                continue  # Host registration can embed secrets; never portable archive data.
            if prefix == 'project' and relative == 'runtime_service/service.json':
                try:
                    portable_service(path)
                except (ValueError, OSError) as exc:
                    raise ArchiveError('Host service record cannot be made portable') from exc
            elif not (prefix == 'project' and relative == 'fleet/agents.sqlite3' and _sqlite_file(path)):
                try:
                    check_credentials(path, f'{prefix}/{relative}')
                except ValueError as exc:
                    raise ArchiveError(str(exc)) from exc
            size = path.stat().st_size
            total_bytes += size
            if prefix == "source":
                source_bytes += size
            if source_bytes > MAX_SOURCE_BYTES or total_bytes > MAX_TOTAL_BYTES:
                raise ArchiveError("Backup exceeds the source or total size limit", 413)
            inventory.append((f"{prefix}/{relative}", path, size))
            if len(inventory) > MAX_FILES:
                raise ArchiveError("Backup exceeds the file count limit", 413)

    for prefix, folder in (("project", project_dir), ("source", source_dir)):
        if folder is not None:
            # Restored source lives inside the workspace. Archive it once under source/.
            note(prefix, folder, _files(folder, excluded_root=source_dir if prefix == "project" else None,
                                        skip_sqlite_journals=prefix == "project"))
    # A folder watch goes on meanwhile. A photo of it moves in one direction: into the intake and its copy (``.spool``), then
    # into a numbered file and its row in run.sqlite, and only then does the copy go. Taken in that same order, with what came
    # since the list was made, the rows and the bytes in the archive belong together: what was handed over in between is in the
    # inspection with its file, and its ticket says so to the intake (``watch_journal``). Neither side waits for the other.
    watches = {path.parent for member, path, _ in inventory if member.startswith("project/") and path.name == "intake.sqlite"
               and (path.parent / "run.sqlite").is_file()}

    def step(path):
        if path.parent.name == ".spool" and path.parent.parent in watches:
            return str(path.parent.parent), 1
        return (str(path.parent), {"intake.sqlite": 0, "run.sqlite": 2}.get(path.name, 3)) if path.parent in watches else ("", 4)

    inventory.sort(key=lambda entry: step(entry[1]))   # stable: every other file stays in its order
    destination_dir.mkdir(parents=True, exist_ok=True)
    archive_name = re.sub(r"[^\w-]+", "_", project["name"]).strip("_") or "project"
    archive = destination_dir / f"{archive_name}-{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}-{uuid.uuid4().hex[:6]}.mvision.zip"
    temporary = destination_dir / f".{archive.name}.{uuid.uuid4().hex}.partial"
    rows = []
    sqlite_staging = Path(tempfile.mkdtemp(prefix=".database-snapshot-", dir=destination_dir))
    try:
        with ZipFile(temporary, "w", compression=ZIP_STORED, allowZip64=True) as output:
            listed = {path for _, path, _ in inventory}
            turn = 0
            while turn < len(inventory):
                member, path, size = inventory[turn]
                turn += 1
                stored, moves = path, step(path)[1]
                if moves == 1:
                    try:   # it can go at any moment
                        path = Path(shutil.copyfile(path, sqlite_staging / uuid.uuid4().hex))
                    except FileNotFoundError:
                        total_bytes -= size
                        continue   # handed over since the intake was read: run.sqlite, read after this, has the photo
                    total_bytes += path.stat().st_size - size
                    size = path.stat().st_size
                if member == 'project/runtime_service/service.json':
                    sanitized = sqlite_staging / 'portable-service.json'
                    sanitized.write_bytes(portable_service(path))
                    total_bytes += sanitized.stat().st_size - size
                    path, size = sanitized, sanitized.stat().st_size
                if member.startswith("project/") and _sqlite_file(path):
                    path = _sqlite_snapshot(path, sqlite_staging)
                    if member == 'project/fleet/agents.sqlite3':
                        sanitize_fleet_database(path)
                    snapshot_size = path.stat().st_size
                    total_bytes += snapshot_size - size
                    size = snapshot_size
                    if total_bytes > MAX_TOTAL_BYTES:
                        raise ArchiveError("Backup exceeds the total size limit", 413)
                    if moves in (0, 2):
                        folder, late, end = stored.parent / ".spool" if moves == 0 else stored.parent, [], len(inventory)
                        if moves == 0 and folder.is_dir() and not folder.is_symlink():
                            late = sorted(folder.iterdir())
                        elif moves == 2:
                            with closing(sqlite3.connect(path)) as conn:
                                late = [folder / str(number) for number, in conn.execute("select id from photos order by id")]
                        note("project", project_dir, [file for file in late if file not in listed and file.is_file()
                                                      and not file.is_symlink()])
                        listed.update(file for _, file, _ in inventory[end:])
                        inventory[turn:] = sorted(inventory[turn:], key=lambda entry: step(entry[1]))
                before = path.stat()
                try:
                    check_credentials(path, member)
                except ValueError as exc:
                    raise ArchiveError(str(exc)) from exc
                output.write(path, member)
                after = path.stat()
                if before.st_size != size or before.st_mtime_ns != after.st_mtime_ns:
                    raise ArchiveError(f"File changed during backup: {member}", 409)
                digest = _digest_file(path)
                final = path.stat()
                if final.st_size != size or final.st_mtime_ns != before.st_mtime_ns:
                    raise ArchiveError(f"File changed during backup: {member}", 409)
                rows.append({"member": member, "size": size, "sha256": digest})
            manifest = {
                "format": "modu-project-backup-v1", "project_id": project["id"],
                "original_project_dir": str(project_dir),
                "original_source_dir": str(source_dir) if source_dir else None,
                "source_dataset_fingerprint": source_fingerprint,
                "source_active_labelset_id": source_active_set,
                "source_dataset_fingerprints_by_labelset": source_fingerprints,
                "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "files": rows,
                "retention":retention_manifest,
                "portability": {'credential_check': 'known-files-json-keys-private-key-and-credential-url-v1',
                                'host_service_credentials_removed': any(member == 'project/runtime_service/service.json' for member, _, _ in inventory),
                                'excluded_host_install': (project_dir / 'runtime_service/install').is_dir()},
                "db_revision":{row['member']:row['sha256'] for row in rows if row['member'].endswith(('.sqlite3','.sqlite','.db'))},
            }
            if (source_dir is not None and _labelset_dataset_fingerprints(project_dir, source_dir)
                    != (source_active_set, source_fingerprints)):
                raise ArchiveError("Source dataset changed during backup", 409)
            output.writestr("backup-manifest.json", json.dumps(manifest, ensure_ascii=False, sort_keys=True))
        os.replace(temporary, archive)
    finally:
        temporary.unlink(missing_ok=True)
        shutil.rmtree(sqlite_staging)
    return {"archive_path": str(archive), "source_included": source_dir is not None,
            "file_count": len(rows), "total_bytes": total_bytes, "source_bytes": source_bytes}


def _rebind_text(value: str, old_project: Path, target: Path,
                 old_source: Path | None, new_source: Path | None) -> str:
    for original, replacement in ((old_source, new_source), (old_project, target)):
        if original is not None and replacement is not None:
            prefix = str(original)
            if value == prefix or value.startswith(prefix + os.sep):
                return str(replacement) + value[len(prefix):]
    return value


def _rebind_value(value: Any, old_project: Path, target: Path,
                  old_source: Path | None, new_source: Path | None) -> Any:
    if isinstance(value, str):
        return _rebind_text(value, old_project, target, old_source, new_source)
    if isinstance(value, list):
        return [_rebind_value(item, old_project, target, old_source, new_source) for item in value]
    if isinstance(value, dict):
        return {key: _rebind_value(item, old_project, target, old_source, new_source)
                for key, item in value.items()}
    return value


def _immutable_package_roots(project_dir: Path) -> list[Path]:
    roots = []
    for manifest in project_dir.rglob("manifest.json"):
        try:
            value = json.loads(manifest.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        if (isinstance(value, dict) and isinstance(value.get("files"), list)
                and "pipeline_id" in value
                and all(isinstance(row, dict) and "path" in row and "sha256" in row for row in value["files"])):
            roots.append(manifest.parent)
    return roots


def _evaluation_digest(value: dict) -> str:
    unsigned = {key: item for key, item in value.items() if key != "evidence_sha256"}
    return hashlib.sha256(json.dumps(unsigned, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def _rebind_evaluation(value: dict, old_project: Path, target: Path,
                       old_source: Path | None, new_source: Path | None) -> dict:
    if _evaluation_digest(value) != value.get("evidence_sha256"):
        raise ArchiveError("Evaluation evidence integrity failure")
    updated = dict(value)
    for key in ("binding", "result"):
        updated[key] = _rebind_value(value[key], old_project, target, old_source, new_source)
    updated.setdefault("original_evidence_sha256", value["evidence_sha256"])
    updated.setdefault("original_binding", value["binding"])
    updated.setdefault("original_evidence", {key: item for key, item in value.items() if key != "evidence_sha256"})
    updated["archive_restorations"] = [*value.get("archive_restorations", []), {
        "previous_evidence_sha256": value["evidence_sha256"], "original_project_dir": str(old_project),
        "restored_project_dir": str(target), "original_source_dir": str(old_source) if old_source else None,
        "restored_source_dir": str(new_source) if new_source else None,
    }]
    updated["evidence_sha256"] = _evaluation_digest(updated)
    return updated


def _rebind_overlay_mask(value: Any, annotation: Path, staging: Path, target: Path,
                         scopes: dict[str, str]) -> Any:
    """Move only a saved raster pointer in its own relocated editable overlay."""
    if not isinstance(value, dict) or not isinstance(value.get("mask_file"), str):
        return value
    parts = annotation.relative_to(staging).parts
    if len(parts) == 4 and parts[:2] == ("annotations", "by_dataset"):
        root = Path("annotations")
    elif (len(parts) == 6 and parts[0] == "labelsets" and parts[2:4] == ("annotations", "by_dataset")
          and re.fullmatch(r"ls_[0-9a-f]{12}", parts[1])):
        root = Path(*parts[:3])
    else:
        return value
    try:
        pointer = Path(value["mask_file"]).relative_to(target / root / "by_dataset")
    except ValueError:
        return value
    # Do not rewrite other scopes, relative paths, hash substrings or arbitrary
    # JSON fields. The annotation itself has already moved to its new scope.
    if (len(pointer.parts) != 3 or pointer.parts[1] != "masks"
            or scopes.get(pointer.parts[0]) != annotation.parent.name):
        return value
    return {**value, "mask_file": str(target / root / "by_dataset" / annotation.parent.name / "masks" / pointer.name)}


def _rebind_json_records(staging: Path, old_project: Path, target: Path,
                         old_source: Path | None, new_source: Path | None,
                         scopes: dict[str, str]) -> None:
    source_roots = _restored_source_roots(staging)
    immutable_roots = _immutable_package_roots(staging)
    annotation_hashes: dict[str, str] = {}
    ledgers: list[Path] = []
    for path in staging.rglob("*.json"):
        # Source files are customer data. Keep their verified bytes intact.
        # Version snapshots need their own hashes, paths and immutable source bytes.
        if (path.is_relative_to(staging / "versions") or path.is_relative_to(staging/'.migrations') or path.is_relative_to(staging/'.retention'/'trash') or path.name == "release_policy.json"
                or path.is_relative_to(staging / "annotation_quality")  # hashed records: rebound below
                or any(path.is_relative_to(root) for root in (*source_roots, *immutable_roots))):
            continue
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if path.parent == staging / "reports" / "evaluations" and "evidence_sha256" in value:
            updated = _rebind_evaluation(value, old_project, target, old_source, new_source)
        else:
            updated = _rebind_value(value, old_project, target, old_source, new_source)
            updated = _rebind_overlay_mask(updated, path, staging, target, scopes)
        if updated != value:
            previous_hash = _digest_file(path)
            path.write_text(json.dumps(updated, ensure_ascii=False, indent=2), encoding="utf-8")
            if "by_dataset" in path.parts and "metadata" not in path.parts:
                annotation_hashes[previous_hash] = _digest_file(path)
        if path.name == "workflow.json" and path.parent.name == "metadata":
            from backend.engine.team_data import invalidate_reviews
            from backend.engine.dataset_metadata import _event
            changed=False
            review_enabled=updated.get('team_data',{}).get('settings',{}).get('review_enabled',False)
            for row in updated.get('images',{}).values():
                team=row.get('team',{})
                if review_enabled or team.get('reviews') or team.get('edit_lease'):
                    invalidate_reviews(row,'project_restored',clear_lease=True)
                    if review_enabled:
                        row['workflow_state']='needs_review';row['reviewer']=None
                    _event(row,'system','team_restore_invalidated',{'reason':'project_restored'})
                    changed=True
            if changed:path.write_text(json.dumps(updated,ensure_ascii=False,indent=2),encoding='utf-8')
            ledgers.append(path)
    for ledger in ledgers:
        _rebind_annotation_hashes(ledger, annotation_hashes)
    # E05's label review profiles and reports carry paths and label hashes inside their hashed bodies.
    from backend.engine.annotation_quality import rebind_store
    try:
        rebind_store(staging / "annotation_quality", lambda value: _rebind_value(value, old_project, target, old_source, new_source),
                     {"original_project_dir": str(old_project), "restored_project_dir": str(target),
                      "original_source_dir": str(old_source) if old_source else None,
                      "restored_source_dir": str(new_source) if new_source else None}, annotation_hashes)
    except ValueError as exc:
        raise ArchiveError(f"Label review record integrity failure: {exc}") from exc


def _rebind_annotation_hashes(path: Path, replacements: dict[str, str]) -> None:
    """Relocation changes path-bearing Studio JSON, without a new review event."""
    if not replacements:
        return
    value = json.loads(path.read_text(encoding="utf-8"))
    changed = False
    for row in value.get("images", {}).values():
        original = row.get("annotation_hash")
        if original in replacements:
            row["annotation_hash"] = replacements[original]
            changed = True
    if changed:
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def _scope_replacements(members: Iterable[str], old_source: Path | None,
                        new_source: Path | None) -> dict[str, str]:
    """Scope identities include every image parent, not only the source root."""
    if old_source is None or new_source is None:
        return {}
    from backend.engine.dataset_loaders import SUPPORTED_IMAGE_EXTENSIONS
    parents = {Path(".")}
    for member in members:
        if member.startswith("source/") and Path(member).suffix.lower() in SUPPORTED_IMAGE_EXTENSIONS:
            parents.add(Path(*Path(member).parts[1:]).parent)
    return {_source_key(old_source / parent): _source_key(new_source / parent) for parent in parents}


def _rebind_scope_path(raw: str, replacements: dict[str, str]) -> str:
    # Hashes are entire path components; never replace a matching substring.
    return str(Path(*(replacements.get(part, part) for part in Path(raw).parts)))


def _rebind_versions(staging: Path, old_project: Path, target: Path,
                     old_source: Path | None, new_source: Path | None,
                     scopes: dict[str, str], *, use_version_source: bool = False) -> dict[str, str]:
    versions = staging / "versions"
    if not versions.is_dir():
        return {}
    digests = {}
    for path in versions.glob("*/manifest.json"):
        manifest = json.loads(path.read_text(encoding="utf-8"))
        if manifest.get("content_digest") != _content_digest(manifest):
            raise ArchiveError("Dataset version manifest digest mismatch")
        if use_version_source:
            old_source = Path(manifest["source_dataset_dir"])
            new_source = target / old_source.relative_to(old_project) if old_source.is_relative_to(old_project) else old_source
            scopes = {_source_key(old_source): _source_key(new_source)}
        digests[manifest["content_digest"]] = str(path.parent.relative_to(staging))
        snapshots: dict[str, Path] = {}
        annotation_hashes: dict[str, str] = {}
        for row in manifest.get("files", []):
            raw = row.get("snapshot_path")
            if not raw:
                continue
            snapshot = path.parent / raw
            if not snapshot.resolve().is_relative_to(path.parent.resolve()) or not snapshot.is_file():
                raise ArchiveError("Dataset version snapshot path is invalid")
            if _digest_file(snapshot) != row.get("sha256"):
                raise ArchiveError("Dataset version snapshot checksum mismatch")
            snapshots[raw] = snapshot
        manifest = _rebind_value(manifest, old_project, target, old_source, new_source)
        if old_source is not None and new_source is not None:
            for row in manifest.get("files", []):
                raw = row.get("source_path")
                origin = row.get("origin")
                if isinstance(raw, str) and origin in {"studio", "studio_scoped"}:
                    row["source_path"] = _rebind_scope_path(raw, scopes)
                elif isinstance(raw, str) and origin == "split":
                    row["source_path"] = _rebind_scope_path(raw, {f'{_split_key(old_source)}.json': f'{_split_key(new_source)}.json'})
                if origin == "studio_scoped":
                    row["relative_path"] = _rebind_scope_path(row["relative_path"], scopes)
                backup = row.get("snapshot_path")
                if not backup:
                    continue
                snapshot = snapshots[backup]
                if origin != "source" and snapshot.suffix.lower() == ".json":
                    before = _digest_file(snapshot)
                    try:
                        value = json.loads(snapshot.read_text(encoding="utf-8"))
                    except ValueError:
                        continue
                    updated = _rebind_value(value, old_project, target, old_source, new_source)
                    if origin in {"studio", "studio_scoped"} and isinstance(row.get("source_path"), str):
                        editable = Path(row["source_path"])
                        if editable.is_relative_to(target):
                            updated = _rebind_overlay_mask(updated, staging / editable.relative_to(target), staging, target, scopes)
                    if updated != value:
                        snapshot.write_text(json.dumps(updated, ensure_ascii=False, indent=2), encoding="utf-8")
                    if origin in {"studio", "studio_scoped"} and "metadata" not in Path(backup).parts:
                        annotation_hashes[before] = _digest_file(snapshot)
            # Snapshot ledgers bind their own historical annotations, not today's.
            for snapshot in snapshots.values():
                if snapshot.name == "workflow.json" and snapshot.parent.name == "metadata":
                    _rebind_annotation_hashes(snapshot, annotation_hashes)
            for row in manifest.get("files", []):
                backup = row.get("snapshot_path")
                if backup:
                    snapshot = snapshots[backup]
                    row["sha256"] = _digest_file(snapshot)
                    row["size_bytes"] = snapshot.stat().st_size
                    if row.get("origin") == "studio_scoped":
                        row["snapshot_path"] = _rebind_scope_path(backup, scopes)
            snapshot_root = path.parent / "labels" / "studio_scoped"
            _rename_scopes(snapshot_root, scopes)
        manifest["content_digest"] = _content_digest(manifest)
        path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        team_receipt=path.parent/'team-data.json'
        if team_receipt.is_file():
            value=json.loads(team_receipt.read_text(encoding='utf-8'))
            updated=_rebind_value(value,old_project,target,old_source,new_source)
            for row in updated.get('eligibility',[]):
                if row.get('annotation_hash') in annotation_hashes:
                    row['annotation_hash']=annotation_hashes[row['annotation_hash']]
            from backend.engine.team_data import _digest
            updated['eligibility_sha256']=_digest(updated.get('eligibility',[]))
            team_receipt.write_text(json.dumps(updated,ensure_ascii=False,indent=2),encoding='utf-8')
    return digests


def _rebind_training_version_aliases(target: Path, previous_digests: dict[str, str], *, final_target: Path | None = None,
                                     keep=lambda parts: False) -> None:
    """Metadata aliases use relocated verified versions; checkpoint bytes stay fixed. ``keep``: files left alone."""
    immutable = _immutable_package_roots(target)
    for path in (target / "models").rglob("*.json"):
        if any(path.is_relative_to(root) for root in immutable) or keep(path.relative_to(target).parts):
            continue
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            continue
        binding = value.get("training_provenance") if isinstance(value, dict) else None
        if not isinstance(binding, dict) or binding.get("manifest_sha256") not in previous_digests:
            continue
        old_digest = binding["manifest_sha256"]
        directory = target / previous_digests[old_digest]
        if Path(binding.get("version_dir", "")).resolve() != ((final_target or target) / previous_digests[old_digest]).resolve():
            raise ArchiveError("Training version alias does not match its bound manifest")
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
        split_rows = [row["sha256"] for row in manifest["files"] if row["origin"] == "split"]
        split_digest = split_rows[0] if len(split_rows) == 1 else hashlib.sha256(json.dumps(
            [{key: row[key] for key in ("origin", "relative_path", "sha256")} for row in manifest["files"]],
            sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        binding.setdefault("archive_restored_from_manifest_sha256", old_digest)
        binding.update(manifest_sha256=manifest["content_digest"], split_sha256=split_digest)
        if binding.get('team_data'):
            from backend.engine.team_data import _digest
            receipt=directory/'team-data.json'
            if not receipt.is_file() or receipt.is_symlink():raise ArchiveError('Team-data training receipt is unavailable')
            binding.setdefault('archive_restored_from_team_data_sha256',binding.get('team_data_sha256'))
            binding['team_data']=json.loads(receipt.read_text(encoding='utf-8'))
            binding['team_data_sha256']=_digest(binding['team_data'])
        if binding.get('family_inputs'):
            for row in binding['family_inputs']:
                pass
            binding['family_inputs_sha256']=hashlib.sha256(json.dumps(binding['family_inputs'],sort_keys=True,separators=(',',':')).encode()).hexdigest()
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def _rename_scopes(root: Path, scopes: dict[str, str]) -> None:
    for old_key, new_key in scopes.items():
        if old_key == new_key:
            continue
        original, replacement = root / old_key, root / new_key
        if original.exists():
            if replacement.exists():
                raise ArchiveError("Restored annotation key collides with an existing set")
            original.rename(replacement)


def _rebind_dataset_state(staging: Path, old_source: Path | None, new_source: Path | None,
                          scopes: dict[str, str]) -> None:
    if old_source is None or new_source is None:
        return
    old_key = _source_key(old_source)
    new_key = _source_key(new_source)
    for original in (staging / "flowcharts").glob(f"pipeline_*_{old_key}.json"):
        replacement = original.with_name(original.name.removesuffix(f"{old_key}.json") + f"{new_key}.json")
        if replacement.exists():
            raise ArchiveError("Restored flow recipe key collides with an existing recipe")
        original.rename(replacement)
    roots = [staging / "annotations"]
    for labelset in (staging / "flowcharts" / "drafts").glob("*"):
        if labelset.is_dir():
            _rename_scopes(labelset, scopes)
    roots.extend(staging.glob("labelsets/ls_*/annotations"))
    for root in roots:
        _rename_scopes(root / "by_dataset", scopes)
    split = staging / "dataset" / "splits" / f"{_split_key(old_source)}.json"
    if split.exists():
        replacement = split.with_name(f"{_split_key(new_source)}.json")
        if replacement.exists():
            raise ArchiveError("Restored split key collides with an existing split")
        try:
            value = json.loads(split.read_text(encoding="utf-8"))
            if isinstance(value, dict) and value.get("folder_path") == str(old_source):
                value["folder_path"] = str(new_source)
                split.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
        except (ValueError, OSError):
            pass
        split.rename(replacement)


def _rebind_json_blob(raw: str | None, old_project: Path, target: Path,
                      old_source: Path | None, new_source: Path | None) -> str | None:
    if raw is None:
        return None
    value = json.loads(raw)
    updated = _rebind_value(value, old_project, target, old_source, new_source)
    return (json.dumps(updated, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            if updated != value else raw)


def _rebind_inspection_history(staging: Path, old_project: Path, target: Path,
                               old_source: Path | None, new_source: Path | None) -> None:
    database = staging / "inspection_history.sqlite3"
    if not database.is_file():
        return
    # SQLite's connection context manages a transaction; closing releases the
    # staging file handle before publication, including when rebinding fails.
    with closing(sqlite3.connect(database)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = OFF")
        run_columns = {row["name"] for row in conn.execute("PRAGMA table_info(runs)")}
        if not {"run_id", "source_folder", "pipeline_json", "pipeline_hash"}.issubset(run_columns):
            raise ArchiveError("Inspection history has an invalid run schema")
        ids: dict[str, str] = {}
        with conn:
            for run in conn.execute("SELECT * FROM runs").fetchall():
                old_id = run["run_id"]
                new_id = str(uuid.uuid4())
                ids[old_id] = new_id
                source_folder = _rebind_text(run["source_folder"], old_project, target, old_source, new_source)
                pipeline_json = _rebind_json_blob(run["pipeline_json"], old_project, target, old_source, new_source)
                fields = {"run_id": new_id, "source_folder": source_folder, "pipeline_json": pipeline_json}
                if pipeline_json != run["pipeline_json"]:
                    fields["pipeline_hash"] = hashlib.sha256(pipeline_json.encode("utf-8")).hexdigest()
                if "model_paths_json" in run_columns:
                    fields["model_paths_json"] = _rebind_json_blob(
                        run["model_paths_json"], old_project, target, old_source, new_source,
                    )
                if "owner_instance" in run_columns:
                    # A copied in-flight run has no worker in the restored project.
                    fields["owner_instance"] = None
                assignments = ", ".join(f"{name} = ?" for name in fields)
                conn.execute(f"UPDATE runs SET {assignments} WHERE run_id = ?", (*fields.values(), old_id))

            row_columns = {row["name"] for row in conn.execute("PRAGMA table_info(rows)")}
            if not {"run_id", "image_path", "image_json"}.issubset(row_columns):
                raise ArchiveError("Inspection history has an invalid image schema")
            for row in conn.execute("SELECT * FROM rows").fetchall():
                fields = {
                    "run_id": ids[row["run_id"]],
                    "image_path": _rebind_text(row["image_path"], old_project, target, old_source, new_source),
                    "image_json": _rebind_json_blob(row["image_json"], old_project, target, old_source, new_source),
                }
                if "result_json" in row_columns:
                    fields["result_json"] = _rebind_json_blob(
                        row["result_json"], old_project, target, old_source, new_source,
                    )
                assignments = ", ".join(f"{name} = ?" for name in fields)
                conn.execute(
                    f"UPDATE rows SET {assignments} WHERE run_id = ? AND image_path = ?",
                    (*fields.values(), row["run_id"], row["image_path"]),
                )

            reviews = {row["name"] for row in conn.execute("PRAGMA table_info(reviews)")}
            if reviews:
                if not {"review_id", "run_id", "image_path"}.issubset(reviews):
                    raise ArchiveError("Inspection history has an invalid review schema")
                for review in conn.execute("SELECT review_id, run_id, image_path FROM reviews").fetchall():
                    conn.execute(
                        "UPDATE reviews SET run_id = ?, image_path = ? WHERE review_id = ?",
                        (ids[review["run_id"]],
                         _rebind_text(review["image_path"], old_project, target, old_source, new_source),
                         review["review_id"]),
                    )


def _rebind_deployments(staging: Path, old_source: Path | None, new_source: Path | None) -> None:
    database = staging / "model_deployments.sqlite3"
    if not database.is_file() or old_source is None or new_source is None:
        return
    with closing(sqlite3.connect(database)) as conn, conn:
        # Preserve policy receipt bytes as historical source-bound evidence. Move
        # only its selection index so an invalidated qualification cannot
        # silently reveal an older human active model after restoration.
        for table in ("revisions", "active_revisions", "policy_active_revisions"):
            columns = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
            if "source_dataset_path" in columns:
                conn.execute(f"UPDATE {table} SET source_dataset_path = ? WHERE source_dataset_path = ?",
                             (str(new_source), str(old_source)))


def _rebind_execution_state(staging: Path, old_project: Path, target: Path,
                            old_source: Path | None, new_source: Path | None) -> None:
    database = staging / "reports" / "comparison_jobs.sqlite3"
    if database.is_file():
        with closing(sqlite3.connect(database)) as conn, conn:
            columns = {row[1] for row in conn.execute("PRAGMA table_info(jobs)")}
            if not {"job_id", "payload", "status"}.issubset(columns):
                raise ArchiveError("Comparison jobs have an invalid schema")
            for identifier, payload, status in conn.execute("SELECT job_id, payload, status FROM jobs").fetchall():
                rebound = _rebind_json_blob(payload, old_project, target, old_source, new_source)
                fields = {"payload": rebound}
                if status in {"queued", "running"}:
                    fields["status"] = "interrupted"
                    if "error" in columns:
                        fields["error"] = "Restored comparison has no worker; rerun the bound models."
                if "owner_pid" in columns:
                    fields["owner_pid"] = None
                assignments = ", ".join(f"{name} = ?" for name in fields)
                conn.execute(f"UPDATE jobs SET {assignments} WHERE job_id = ?", (*fields.values(), identifier))
    databases=[staging/'runtime_service'/'runtime_deployments.sqlite3',*sorted((staging/'fleet').glob('*/runtime_deployments.sqlite3'))]
    for database in databases:
        if not database.is_file():continue
        with closing(sqlite3.connect(database)) as conn, conn:
            for identifier, release, ack in conn.execute("SELECT deployment_id, release, ack FROM deployments").fetchall():
                conn.execute("UPDATE deployments SET release = ?, ack = ? WHERE deployment_id = ?", (
                    _rebind_json_blob(release, old_project, target, old_source, new_source),
                    _rebind_json_blob(ack, old_project, target, old_source, new_source), identifier))
            tables={row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if 'update_operations' in tables:
                for identifier,release,previous,ack,status in conn.execute('SELECT operation_id,release,previous,ack,status FROM update_operations').fetchall():
                    pending=status in ('applying','rolling_back','needs_review','interrupted_without_previous')
                    conn.execute('UPDATE update_operations SET release=?,previous=?,ack=?,status=?,error=CASE WHEN ? THEN ? ELSE error END WHERE operation_id=?',(
                        _rebind_json_blob(release,old_project,target,old_source,new_source),
                        _rebind_json_blob(previous,old_project,target,old_source,new_source) if previous else None,
                        _rebind_json_blob(ack,old_project,target,old_source,new_source) if ack else None,
                        'needs_review' if pending else status,pending,
                        'Restored pending deployment has no worker acknowledgment; review before recovery',identifier))
    database=staging/'fleet'/'agents.sqlite3'
    if database.is_file():
        with closing(sqlite3.connect(database)) as conn,conn:
            tables={row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if 'rollouts' in tables:
                for identifier,payload in conn.execute('SELECT plan_id,payload FROM rollouts').fetchall():
                    conn.execute('UPDATE rollouts SET payload=? WHERE plan_id=?',(_rebind_json_blob(payload,old_project,target,old_source,new_source),identifier))
    service_config = staging / "runtime_service" / "service.json"
    if service_config.is_file():
        value = json.loads(service_config.read_text(encoding="utf-8"))
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        value.update(pid=None, port=port, token=secrets.token_urlsafe(32))
        for key in ('native_label','native_kind','native_registration_path','process_created_at','process_command_sha256'):
            value.pop(key,None)
        service_config.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
        service_config.chmod(0o600)
    # Native files belong to the original host and may contain old secrets/paths.
    install=staging/'runtime_service'/'install'
    if install.is_dir():shutil.rmtree(install)


def _replace_fingerprints(value: Any, replacements: dict[str, str]) -> Any:
    if isinstance(value, str):
        return replacements.get(value, value)
    if isinstance(value, list):
        return [_replace_fingerprints(item, replacements) for item in value]
    if isinstance(value, dict):
        return {key: _replace_fingerprints(item, replacements) for key, item in value.items()}
    return value


def _restored_source_roots(project_dir: Path) -> list[Path]:
    return [path for path in (project_dir / "dataset").glob("restored_source*")
            if path.is_dir() and re.fullmatch(r"restored_source(?:_[0-9]+)?", path.name)]


def _restore_source_location(members: Iterable[str]) -> Path:
    """Keep a retained previous source separate when the active source changes."""
    project_files = {Path(*Path(member).parts[1:]) for member in members if member.startswith("project/")}
    candidate = Path("dataset/restored_source")
    suffix = 2
    while any(path == candidate or path.is_relative_to(candidate) for path in project_files):
        candidate = Path(f"dataset/restored_source_{suffix}")
        suffix += 1
    if any(parent in project_files for parent in candidate.parents if parent != Path(".")):
        raise ArchiveError("Backup project file collides with the source directory")
    return candidate


def _rebind_fingerprint_records(target: Path, source: Path, old_fingerprints: dict[str, str], *, source_identity: Path | None = None) -> None:
    from backend.engine.project_labelsets import load_labelsets

    registry = load_labelsets(target)
    registered_ids = {row["id"] for row in registry["labelsets"]}
    replacements: dict[str, str] = {}
    for set_id, old_fingerprint in old_fingerprints.items():
        if (set_id not in registered_ids or not isinstance(old_fingerprint, str)
                or not re.fullmatch(r"v1:[0-9a-f]{64}", old_fingerprint)):
            raise ArchiveError("Backup contains an invalid label set fingerprint")
        new_fingerprint = _dataset_fingerprint(target, source, set_id, source_identity=source_identity)
        if old_fingerprint in replacements and replacements[old_fingerprint] != new_fingerprint:
            raise ArchiveError("Backup label set fingerprints are ambiguous")
        replacements[old_fingerprint] = new_fingerprint
    source_roots = _restored_source_roots(target)
    immutable_roots = _immutable_package_roots(target)
    for path in target.rglob("*.json"):
        if (path.is_relative_to(target/'.migrations') or path.is_relative_to(target/'.retention'/'trash') or path.name == "release_policy.json" or any(path.is_relative_to(root) for root in (*source_roots, *immutable_roots))
                or path.is_relative_to(target / "versions") and path.name != "manifest.json"):
            continue
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if path.parent == target / "reports" / "evaluations" and "evidence_sha256" in value:
            if _evaluation_digest(value) != value["evidence_sha256"]:
                raise ArchiveError("Restored evaluation evidence integrity failure")
            updated = dict(value)
            for key in ("binding", "result"):
                updated[key] = _replace_fingerprints(value[key], replacements)
            updated["evidence_sha256"] = _evaluation_digest(updated)
        else:
            updated = _replace_fingerprints(value, replacements)
        if updated != value:
            if path.parent.parent == target / "versions" and path.name == "manifest.json":
                updated["content_digest"] = _content_digest(updated)
            path.write_text(json.dumps(updated, ensure_ascii=False, indent=2), encoding="utf-8")

    database = target / "model_deployments.sqlite3"
    if not database.is_file():
        return
    with closing(sqlite3.connect(database)) as conn, conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(revisions)")}
        for column in ("training_dataset_fingerprint", "evaluation_dataset_fingerprint"):
            if column in columns and replacements:
                cases = " ".join("WHEN ? THEN ?" for _ in replacements)
                parameters = [item for pair in replacements.items() for item in pair]
                conn.execute(f"UPDATE revisions SET {column} = CASE {column} {cases} ELSE {column} END", parameters)
        if {"comparison_id", "comparison_sha256"}.issubset(columns):
            for (comparison_id,) in conn.execute("SELECT DISTINCT comparison_id FROM revisions"):
                folder = 'evaluations' if isinstance(comparison_id,str) and comparison_id.startswith('evaluation_') else 'model_comparisons'
                report = target / "reports" / folder / f"{comparison_id}.json"
                if report.is_file():
                    conn.execute("UPDATE revisions SET comparison_sha256 = ? WHERE comparison_id = ?",
                                 (_digest_file(report), comparison_id))


def restore_archive(archive_path: Path, target_dir: Path, *, staging_dir: Path | None = None, before_publish=None, publish=None, retain_staging: bool = False, stage_created=None, progress=None) -> Path:
    archive_path=Path(archive_path).expanduser().resolve()
    if not archive_path.is_file():raise ArchiveError('Backup archive not found',404)
    digest=_digest_file(archive_path)
    target=_restore_archive(archive_path,target_dir,staging_dir=staging_dir,before_publish=before_publish,publish=publish,retain_staging=retain_staging,stage_created=stage_created,progress=progress)
    if _digest_file(archive_path)!=digest:raise ArchiveError('Backup archive changed during restore; installed copy requires review',409)
    return target


def _restore_archive(archive_path: Path, target_dir: Path, *, staging_dir: Path | None = None, before_publish=None, publish=None, retain_staging: bool = False, stage_created=None, progress=None) -> Path:
    archive_path = Path(archive_path).expanduser().resolve()
    target_dir = Path(target_dir).expanduser().resolve()
    if not archive_path.is_file():
        raise ArchiveError("Backup archive not found", 404)
    if target_dir.exists():
        raise ArchiveError("복원할 폴더가 이미 있습니다. 비어 있는 새 위치를 고르세요.", 409)
    target_dir.parent.mkdir(parents=True, exist_ok=True)
    staging = staging_dir or target_dir.parent / f".{target_dir.name}.restore-{uuid.uuid4().hex}"
    if staging.parent != target_dir.parent or staging.exists() or staging.is_symlink():
        raise ArchiveError("Restore staging must be a fresh owned sibling",409)
    installed = completed = False
    archive_digest = _digest_file(archive_path)
    try:
        with ZipFile(archive_path) as source:
            infos = source.infolist()
            names = [info.filename for info in infos]
            if len(names) != len(set(names)) or names.count("backup-manifest.json") != 1:
                raise ArchiveError("Backup has duplicate or missing manifest entries")
            if source.getinfo('backup-manifest.json').file_size > 32*1024*1024:
                raise ArchiveError('Backup manifest exceeds 32 MiB',413)
            manifest = json.loads(source.read("backup-manifest.json"))
            if not isinstance(manifest,dict):raise ArchiveError('Backup manifest must be an object')
            if manifest.get("format") != "modu-project-backup-v1":
                raise ArchiveError("Unsupported backup format")
            rows = manifest.get("files")
            if not isinstance(rows, list) or len(rows) > MAX_FILES:
                raise ArchiveError("Invalid backup file inventory")
            expected = {row["member"]: row for row in rows}
            if len(expected) != len(rows) or set(names) != set(expected) | {"backup-manifest.json"}:
                raise ArchiveError("Backup inventory does not match its files")
            total = sum(int(row["size"]) for row in rows)
            if total > MAX_TOTAL_BYTES or any(not _safe_member(name) for name in expected):
                raise ArchiveError("Backup exceeds limits or contains an unsafe path")
            from backend.line_records import CannotOpen, refuse_archive
            try:
                refuse_archive(source, archive_path.name)
            except CannotOpen as exc:
                raise ArchiveError(str(exc), 409) from exc
            old_project = Path(manifest["original_project_dir"])
            old_source = Path(manifest["original_source_dir"]) if manifest.get("original_source_dir") else None
            if (target_dir == old_project or target_dir.is_relative_to(old_project)
                    or old_source is not None and (target_dir == old_source or target_dir.is_relative_to(old_source))):
                raise ArchiveError("Restore location must be outside the original project and source dataset")
            source_size = sum(int(row["size"]) for row in rows if row["member"].startswith("source/"))
            if source_size > MAX_SOURCE_BYTES:
                raise ArchiveError("Backup source exceeds the size limit", 413)
            source_relative = _restore_source_location(expected) if old_source else None
            new_source = target_dir / source_relative if source_relative is not None else None
            staging.mkdir()
            if stage_created is not None:stage_created(staging)
            if source_relative is not None:
                (staging / source_relative).mkdir(parents=True)
            processed = 0
            for info in infos:
                if info.filename == "backup-manifest.json":
                    continue
                row = expected[info.filename]
                if (info.is_dir() or info.file_size != row["size"]
                        or (info.external_attr >> 16) & 0o170000 == 0o120000):
                    raise ArchiveError("Backup contains an invalid file member")
                relative = Path(*Path(info.filename).parts[1:])
                destination = staging / relative if info.filename.startswith("project/") else staging / source_relative / relative
                if destination.exists():
                    raise ArchiveError("Backup members collide at the restore destination")
                destination.parent.mkdir(parents=True, exist_ok=True)
                digest = hashlib.sha256()
                with source.open(info) as input_file, destination.open("wb") as output:
                    for chunk in iter(lambda: input_file.read(_CHUNK), b""):
                        digest.update(chunk)
                        output.write(chunk)
                if digest.hexdigest() != row["sha256"]:
                    raise ArchiveError(f"Backup checksum mismatch: {info.filename}")
                processed += 1
                if progress is not None:progress(processed,len(rows))
            project_path = staging / "project.json"
            if not project_path.is_file():
                raise ArchiveError("Backup project.json is missing")
            # Legacy v1 archives can contain host service capabilities: sanitize
            # that exact record and remove native install data before activation.
            from backend.engine.archive_credentials import check_credentials, portable_service, sanitize_fleet_database
            service = staging / 'runtime_service/service.json'
            if service.is_file():
                service.write_bytes(portable_service(service))
            install = staging / 'runtime_service/install'
            if install.is_dir():
                shutil.rmtree(install)
            fleet = staging / 'fleet/agents.sqlite3'
            if _sqlite_file(fleet):
                sanitize_fleet_database(fleet)
            for file in _files(staging):
                try:
                    check_credentials(file, file.relative_to(staging).as_posix())
                except ValueError as exc:
                    raise ArchiveError(str(exc)) from exc
            project = json.loads(project_path.read_text(encoding="utf-8"))
            if 'schema_version' in project and (type(project['schema_version']) is not int or project['schema_version']!=1):
                raise ArchiveError('Backup project schema is unsupported')
            if project.get("id") != manifest.get("project_id"):
                raise ArchiveError("Backup project identity mismatch")
            project.update({"project_dir": str(target_dir), "dataset_dir": str(target_dir / "dataset"),
                            "models_dir": str(target_dir / "models"), "reports_dir": str(target_dir / "reports"),
                            "annotations_dir": str(target_dir / "annotations"),
                            "source_dataset_dir": str(new_source) if new_source else None})
            project_path.write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
            scopes = _scope_replacements(expected, old_source, new_source)
            _rebind_dataset_state(staging, old_source, new_source, scopes)
            _rebind_json_records(staging, old_project, target_dir, old_source, new_source, scopes)
            version_digests = _rebind_versions(staging, old_project, target_dir, old_source, new_source, scopes)
            _rebind_inspection_history(staging, old_project, target_dir, old_source, new_source)
            _rebind_deployments(staging, old_source, new_source)
            _rebind_execution_state(staging, old_project, target_dir, old_source, new_source)
        if new_source is not None:
            old_fingerprints = manifest.get("source_dataset_fingerprints_by_labelset")
            if old_fingerprints is not None:
                if not isinstance(old_fingerprints, dict):
                    raise ArchiveError("Backup contains an invalid label set fingerprint map")
            else:
                # Existing v1 backups recorded only the label set active at backup.
                from backend.engine.project_labelsets import load_labelsets
                old_fingerprint = manifest.get("source_dataset_fingerprint")
                active_id = load_labelsets(staging)["active_id"]
                old_fingerprints = ({active_id: old_fingerprint}
                                    if isinstance(old_fingerprint, str) and old_fingerprint.startswith("v1:") else {})
            _rebind_fingerprint_records(staging, staging / new_source.relative_to(target_dir), old_fingerprints, source_identity=new_source)
        _rebind_training_version_aliases(staging, version_digests, final_target=target_dir)
        from backend.engine.image_truth import digest
        for path in (staging/'dataset'/'capture_intake'/'drift').glob('driftref_*.json'):
            record=json.loads(path.read_text(encoding='utf-8'))
            previous=record.pop('record_sha256')
            record.setdefault('archive_restored_from_sha256',previous)
            record['record_sha256']=digest(record)
            path.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
        if _digest_file(archive_path) != archive_digest:
            raise ArchiveError('Backup archive changed during staging',409)
        from backend.engine.artifact_retention import ArtifactRetention
        ArtifactRetention(staging).verified_restore(archive_digest,{'target_dir':str(target_dir),'fresh_path':True,'inventory_verified':True})
        if before_publish is not None:
            before_publish(staging,target_dir)
        if publish is not None:
            publish(staging,target_dir)
        else:
            if target_dir.exists():
                raise ArchiveError("Restore folder was created by another process",409)
            os.replace(staging,target_dir)
        installed = True
        completed = True
        return target_dir
    except InterruptedError:
        raise
    except (OSError, KeyError, TypeError, ValueError, sqlite3.Error,BadZipFile,LargeZipFile,RuntimeError,NotImplementedError) as exc:
        if isinstance(exc, ArchiveError):
            raise
        raise ArchiveError(f"Invalid backup: {exc}") from exc
    finally:
        if staging.exists() and not retain_staging:
            shutil.rmtree(staging,ignore_errors=True)
        if installed and not completed and target_dir.exists() and publish is None:
            shutil.rmtree(target_dir,ignore_errors=True)


def _publish_fresh_directory(staging: Path, target: Path) -> None:
    """Atomic no-replace directory rename; an unrelated empty directory is protected too."""
    import ctypes
    import sys
    if os.name == 'nt':
        try:
            os.rename(staging,target)  # Windows rename refuses an existing destination.
        except OSError as exc:
            raise ArchiveError(f'Restore destination publication refused: {exc}',409) from exc
        return
    library = ctypes.CDLL(None,use_errno=True)
    if sys.platform == 'darwin':
        result = library.renamex_np(os.fsencode(staging),os.fsencode(target),4)  # RENAME_EXCL
    elif sys.platform.startswith('linux') and hasattr(library,'renameat2'):
        result = library.renameat2(-100,os.fsencode(staging),-100,os.fsencode(target),1)  # RENAME_NOREPLACE
    else:
        raise ArchiveError('Atomic fresh-directory publication is unsupported on this platform',409)
    if result:
        error=ctypes.get_errno()
        raise ArchiveError(f'Restore destination publication refused: {os.strerror(error)}',409)
