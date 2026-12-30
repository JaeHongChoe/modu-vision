"""Offline backup and root binding for the team server's installation-owned stores."""

import argparse
from datetime import datetime, timezone
from contextlib import closing, contextmanager
import errno
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import signal
import sqlite3
import stat
import tarfile
import tempfile
import sys
import time
from types import SimpleNamespace
from urllib.parse import quote

from backend import data_names, folder_grants, line_records, restore_notices, site_time
from backend.restore_notices import _decision_stores, _mark_restored as _mark_restored, _tell_again as _tell_again
from backend.key_material import private_key as _private_key
from backend.kept_line_photos import DIGEST as LINE_PHOTO, FOLDERS as LINE_FOLDERS
from backend import restored_access, service_environment
from backend.team_contents import beside_the_data
from backend.upgrade_return import mount_points

MANIFEST = ".team-backup.json"
# 2: names the version that wrote it. Releases from before that read only 1, so they refuse it instead of dropping
# what they do not know; this release reads both.
FORMAT = 2
READABLE = (1, FORMAT)
# Present from the first byte of a restore until its last check passes. A server refuses to start on a folder
# that has it, and a new restore to the same folder removes the cut attempt first.
INCOMPLETE = ".team-restore-incomplete"
# A complete and compared restore that waits for the administrator's answer about pretrained weights. It keeps
# INCOMPLETE, so no server starts on it, and names the archive that the same command may continue with.
AWAITING = ".team-restore-awaiting.json"
# Secrets stay with the installation, never in a backup: secret files named by the service environment and that file
# itself (backend/service_environment.py), the conventional secrets folder, any private key (backend/key_material.py;
# the TLS key lives in the data folder by default), and the secret columns of these stores. Restore ends by listing what
# has to be entered again.
SECRET_STORES = {
    "assistant/assistant.sqlite": (("settings", "update settings set secret=null where secret is not null"),
                                   ("local_secret", "delete from local_secret")),
    "line-decisions.sqlite": (("hook", "delete from hook"), ("hook_actor", "delete from hook_actor")),
    # Not a secret, but an archive unpacked by hand must not bring back a permission either.
    "inspection-folders.sqlite": (("roots", folder_grants.suspend),),
    # It holds no secret. The drift watch writes it several times a second, so it is copied through SQLite as well: its
    # journal is gone before it could be read, and the file alone could be caught in the middle of a write.
    "drift-watch.sqlite": (),
}
BACKUP_STATUS = "last-success.json"
BACKUP_HISTORY = "history.json"
RESTORE_STATUS = "last-restore.json"
BACKUP_HISTORY_LIMIT = 50
BACKUP_KINDS = ("manual", "scheduled", "upgrade")
BINDING = ".team-data-root.json"
MIGRATE_REQUIRED = (
    "기록된 데이터 위치와 현재 위치가 다릅니다. 서비스를 중지하고 MV_DATA가 새 데이터 폴더를 가리키는지 확인한 뒤 "
    '설치 폴더에서 .team-backend/bin/python -m backend.team_restore migrate "$MV_DATA"를 실행하고 다시 백업하십시오.'
)
GRANTS_WAITING = dict(
    kept="승인 대기 · 이전부터 승인을 기다리는 경로가 있습니다. ",
    moved="승인 대기 · 복원했거나 위치가 바뀐 데이터입니다. ",
    copied="승인 대기 · 허용 경로를 승인한 데이터 폴더가 아닙니다. ",
    unrecorded="승인 대기 · 이전 버전이 허용 경로와 함께 데이터 폴더를 기록하지 않았습니다. ",
)
SKIP = {"backups", "tmp", "admin-password", MANIFEST}  # and everything beside_the_data
# Personal assistant subscription credentials, one folder per member (see assistant/subscription_sandbox.py).
SUBSCRIPTIONS = "assistant-subscriptions"
# A model file is written under one of these names first and then renamed. A detached training goes on while the server
# is stopped for a backup. Such a file, or a work folder of that name, belongs to no model yet: in the folders of the
# models and of the installed weights it is neither copied nor listed (_in_flight).
IN_FLIGHT = re.compile(r".+\.tmp(?:_\d+_\d+)?|bound-checkpoint-[a-z0-9_]{8}\.pt|tmp[a-z0-9_]{8}")
IN_FLIGHT_HEATMAP = re.compile(r"[0-9a-f]{32}")
MODEL_SUFFIXES = {".pt", ".pth", ".onnx", ".bin", ".xml", ".safetensors", ".ckpt", ".npz"}
# How often a file that changes while it is copied is copied, and the seconds between two copies.
COPY_TRIES, COPY_PAUSE = 3, 1.0
CLOCK_STEP_NS = 20_000_000
ACTIVE = {
    "launching",
    "started",
    "accepted",
    "preparing",
    "queued",
    "running",
    "stopping",
    "detached",
    "disconnected",
}


class DataFolderError(ValueError):
    """The configured data disk is missing or has no installation."""


SETUP = "처음 설치할 때만 deploy/install 또는 deploy/offline/start --init-only로 설치를 완료하십시오."


def missing_folder(root):
    return DataFolderError(f"데이터 폴더 ‘{root}’를 찾을 수 없습니다. 디스크가 연결되고 마운트되었는지, "
                           f"폴더를 다른 위치로 옮겼는지, 서비스 설정의 폴더 경로가 맞는지 확인하십시오. {SETUP}")


def unprepared_folder(root):
    return DataFolderError(f"데이터 폴더 ‘{root}’에 설치가 완료된 기록이 없습니다. "
                           "데이터 디스크가 마운트되지 않았거나 설치가 끝나지 않았을 수 있습니다. "
                           f"디스크 연결과 서비스 설정의 폴더 경로를 확인하십시오. {SETUP}")


def require_accounts(root):
    # init writes the location and creates the database before it has a first administrator.
    data_names.own_store(root, "accounts/accounts.sqlite")
    summary = account_summary(root)
    if not summary or not summary["accounts"]:
        raise unprepared_folder(root)


@contextmanager
def data_lock(root, *, busy=None, wait=0.0, waiting=None):
    """Exclusive installation lock, held through service shutdown or archiving.

    ``wait`` seconds: a server that was just stopped can still hold the lock while it shuts down.
    A caller that may follow a stop (backup) waits that long, saying so once, before giving up.
    """
    import fcntl

    try:
        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    except (FileNotFoundError, NotADirectoryError) as exc:
        raise missing_folder(root) from exc
    try:
        deadline = time.monotonic() + max(0.0, wait)
        told = False
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError as exc:
                if time.monotonic() >= deadline:
                    raise ValueError(
                        busy or "팀 서버 또는 백업이 실행 중입니다. 서비스를 중지하고 다시 실행하십시오."
                    ) from exc
                if waiting and not told:
                    print(waiting, file=sys.stderr, flush=True)
                    told = True
                time.sleep(min(0.5, max(0.0, deadline - time.monotonic())))
        yield
    finally:
        os.close(fd)


# A stopped server releases the installation lock only when its shutdown finishes (a few seconds
# after `deploy/teamctl stop` returns). A backup started in that window waits instead of failing.
BACKUP_LOCK_WAIT = 30.0
BACKUP_BUSY = ("팀 서버가 실행 중이거나 아직 종료되는 중이거나, 다른 백업·복원이 실행 중입니다. "
               "deploy/teamctl status로 서비스가 완전히 멈춘 것을 확인한 뒤 다시 실행하십시오.")
BACKUP_WAITING = "팀 서버가 종료되는 중이면 끝날 때까지 기다립니다 (최대 {}초)."


def backup_lock_wait():
    try:
        value = float(os.environ.get("MV_BACKUP_LOCK_WAIT", BACKUP_LOCK_WAIT))
    except ValueError:
        return BACKUP_LOCK_WAIT
    return value if 0 <= value <= 600 else BACKUP_LOCK_WAIT


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _sync_directory(folder):
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_json(path, value, *, durable=False):
    stream = tempfile.NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8", delete=False)
    temp = Path(stream.name)
    try:
        with stream:
            json.dump(value, stream, ensure_ascii=False)
            if durable:
                stream.flush()
                os.fsync(stream.fileno())
        os.replace(temp, path)
        if durable:
            _sync_directory(path.parent)
    finally:
        temp.unlink(missing_ok=True)


def _backup_folder(root):
    folder = root / "backups"
    if folder.is_symlink():
        raise OSError("백업 기록 폴더는 바로 가기를 사용할 수 없습니다.")
    if not folder.exists():
        folder.mkdir(mode=0o700, exist_ok=True)
        _sync_directory(root)
    return folder


def read_backup_metadata(root, name):
    """An absent record is normal. A broken record or link must not look like an empty history."""
    folder = root / "backups"
    path = folder / name
    try:
        for item in folder, path:
            if item.is_symlink():
                raise data_names.foreign(item, data_names.LINK)
        info = path.stat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > 1024 * 1024:
            raise ValueError("백업 기록 파일을 읽을 수 없습니다.")
        with data_names.opened(root, Path("backups") / name) as stream:
            value = json.load(stream)
    except FileNotFoundError:
        return None
    if value is None:
        raise ValueError("백업 기록 파일이 비어 있습니다.")
    return value


PATH_FIELDS = {
    "source",
    "input",
    "output",
    "folder",
    "root",
    "project_key",
    "path",
    "paths",
    "file",
    "files",
    "file_paths",
    "frozenSource",
    "cell_samples",
    "high",
    "low",
    "checkpoint",
    "tuned",
    "enhancement_graph",
    "pretrained_checkpoint",
    "imagePath",
    "maskPath",
}


def path_field(key):
    return key in PATH_FIELDS or key.lower().endswith(("_path", "_dir", "_root", "path", "directory"))


def translate(value, old, new, field="path"):
    if isinstance(value, str) and path_field(field) and (value == old or value.startswith(old + "/")):
        return new + value[len(old) :]
    if isinstance(value, list):
        return [translate(item, old, new, field) for item in value]
    if isinstance(value, dict):
        changed = {
            key: translate(item, old, new, field if field == "cell_samples" else key)
            for key, item in value.items()
        }
        # Older datasets stored the thumbnail as a URL alongside the absolute file path.
        # Only rebuild a generated URL for this exact file. Leave other strings and links alone.
        path, url = value.get("file_path"), value.get("thumbnail_url")
        if isinstance(path, str) and isinstance(url, str) and changed["file_path"] != path:
            prefix = "/api/dataset/thumbnail/"
            for name in (Path(path).name, "preview"):
                if url in (f"{prefix}{name}?file_path={path}", f"{prefix}{quote(name)}?file_path={quote(path)}"):
                    changed["thumbnail_url"] = f"{prefix}{quote(name)}?file_path={quote(changed['file_path'])}"
                    break
        return changed
    return value


def identifier(name):
    return '"' + name.replace('"', '""') + '"'


def row_key(db, t, columns):
    """Columns that identify one row: rowid, or the primary key of a table created WITHOUT ROWID."""
    try:
        db.execute(f"select rowid from {t} limit 0")
    except sqlite3.OperationalError:
        return [identifier(c[1]) for c in sorted((c for c in columns if c[5]), key=lambda c: c[5])]
    return ["rowid"]


UNDECODED = re.compile("[\ud800-\udfff]")   # bytes that are no UTF-8, read with ``surrogateescape``


def rebind_db(path, old, new):
    # Store text and embedded JSON separately. Bind values to avoid interpreting paths as SQL.
    # In a decision ledger a row that cannot be read stays as it is: the first start sets it aside (``record_recovery``).
    ledger = path.name == "line-decisions.sqlite"
    with closing(sqlite3.connect(path)) as db, db:
        if ledger:
            db.text_factory = lambda raw: raw.decode(errors="surrogateescape")
        tables = db.execute(
            "select name from sqlite_master where type='table' and name not like 'sqlite_%'"
        ).fetchall()
        encoded_root = json.dumps(old, ensure_ascii=True)[1:-1]
        for (table,) in tables:
            if table in ("missed_defects", "missed_truths"):
                continue  # An append-only record without paths; the tables refuse updates.
            t = identifier(table)
            columns = db.execute(f"pragma table_info({t})").fetchall()
            key = row_key(db, t, columns)
            where = " and ".join(f"{k}=?" for k in key)
            for column in columns:
                c = identifier(column[1])
                if column[1] in {"name", "description", "label", "secret", "password_hash"}:
                    continue
                # Read every match first: a path may be part of the key that the update changes.
                rows = db.execute(
                    f"select {','.join(key)},{c} from {t} where typeof({c})='text' "
                    f"and (instr({c},?)>0 or instr({c},?)>0)",
                    (old, encoded_root),
                ).fetchall()
                for *row, value in rows:
                    if value.startswith(("{", "[")):
                        try:
                            payload = json.loads(value)
                            changed = translate(payload, old, new)
                        except RecursionError:
                            if not ledger:
                                raise
                            continue
                        except ValueError:
                            continue
                        if changed == payload:
                            continue
                        updated = json.dumps(changed, ensure_ascii=False)
                    else:
                        updated = translate(value, old, new, column[1])
                    if ledger and any(isinstance(part, str) and UNDECODED.search(part) for part in (*row, updated)):
                        continue
                    if updated != value:
                        db.execute(f"update {t} set {c}=? where {where}", (updated, *row))
                        if table == "jobs" and column[1] == "spec_json" and path.name == "ledger.sqlite3":
                            from backend.engine.job_store import spec_digest

                            db.execute(
                                f"update jobs set spec_sha256=? where {where}", (spec_digest(changed), *row)
                            )


def old_root(root):
    binding = root / BINDING
    if binding.exists():
        return json.loads(binding.read_bytes())["root"]
    roots = set()
    for path in (root / "projects").glob("*/project.json"):
        origin = Path(json.loads(path.read_bytes())["project_dir"])
        if origin.parent.name == "projects" and origin.name == path.parent.name:
            roots.add(str(origin.parent.parent))
    if len(roots) > 1:
        raise ValueError("프로젝트 원래 위치가 일치하지 않습니다.")
    return roots.pop() if roots else str(root)


def _unreadable_store(root, path):
    """Name the project by the end of its folder, as project_manifests does, and the file inside it."""
    parts = path.relative_to(root).parts
    if parts[0] == "projects" and len(parts) > 2:
        suffix = re.search(r"[0-9a-f]{8}$", parts[1])
        return f"재확인 필요 · 프로젝트 {suffix.group() if suffix else parts[1]} · 저장소를 읽을 수 없습니다 · {'/'.join(parts[2:])}"
    return f"재확인 필요 · 저장소를 읽을 수 없습니다 · {'/'.join(parts)}"


def migrate(root, old, restore=False, place=None):
    """``place``: where the folder will lie when somebody moves it afterwards (return_from_backup.py)."""
    from backend.engine.model_files import is_setting

    place = place or root
    new = str(place)
    if old != new and (not Path(old).is_absolute() or old == "/"):
        raise ValueError("잘못된 원본 데이터 경로")
    versions = {}
    immutable = []
    if old != new:
        from backend.engine import project_archive

        for manifest in (root / "projects").glob("*/project.json"):
            project = manifest.parent
            original = Path(old) / project.relative_to(root)
            immutable.extend(project_archive._immutable_package_roots(project))
            versions[project] = project_archive._rebind_versions(
                project, original, place / project.relative_to(root), None, None, {}, use_version_source=True
            )
    specs = {}
    dataset_keys = {}
    stores = (
        ("state", "projects", "splits", "flows", "accounts", "assistant") if old != new or restore else ()
    )
    for name in stores:
        directory = root / name
        for path in directory.rglob("*"):
            parts = path.relative_to(directory).parts
            if (
                path.is_symlink()
                or not path.is_file()
                or any(
                    part in parts
                    for part in ("originals", "manifests", "versions", ".retention", ".migrations")
                )
                or any(path.is_relative_to(folder) for folder in immutable)
                or name == "projects" and is_setting(parts[1:])
            ):
                continue
            if path.suffix in {".sqlite", ".sqlite3", ".db"} and old != new:
                try:
                    rebind_db(path, old, new)
                except sqlite3.DatabaseError as exc:
                    if isinstance(exc, sqlite3.OperationalError):
                        raise  # a full disk or a lock says nothing about the file
                    raise ValueError(_unreadable_store(root, path)) from exc
            if path.suffix != ".json" or (old == new and not restore):
                continue
            journal = (
                path.name in {"local_job.json", "remote_job.json", "job_receipt.json"}
                or name == "state"
                and parts[0] in {"local_jobs", "remote_jobs"}
            )
            if old == new and not journal:
                continue
            raw = path.read_bytes()
            if old.encode() not in raw and not journal and b"\\u" not in raw:
                continue
            value = json.loads(raw)
            if isinstance(value, dict) and "evidence_sha256" in value and path.parent.name == "evaluations":
                project = path.parents[2]
                updated = project_archive._rebind_evaluation(
                    value, Path(old) / project.relative_to(root), place / project.relative_to(root), None, None
                )
            else:
                updated = translate(value, old, new)
            if restore and journal and isinstance(updated, dict) and updated.get("status") in ACTIVE:
                updated = dict(
                    updated, status="interrupted", owner_pid=None, worker_pid=None, worker_exit_confirmed=True
                )
            if updated != value:
                write_json(path, updated)
                if path.name == "local_spec.json":
                    specs[path.parent] = hashlib.sha256(raw).hexdigest(), digest(path)
            if (
                isinstance(updated, dict)
                and old != new
                and updated.get("folder_path") != value.get("folder_path")
            ):
                key = hashlib.sha256(value["folder_path"].encode()).hexdigest()
                dataset_keys[key[:16]] = hashlib.sha256(updated["folder_path"].encode()).hexdigest()[:16]
                if key in path.name:
                    path.rename(
                        path.with_name(
                            path.name.replace(
                                key, hashlib.sha256(updated["folder_path"].encode()).hexdigest()
                            )
                        )
                    )
    for project, previous in versions.items():
        if previous:
            project_archive._rebind_training_version_aliases(project, previous, keep=is_setting,
                                                             final_target=place / project.relative_to(root))
    for folder, (before, after) in specs.items():
        for path in [folder / name for name in ("local_job.json", "status.json", "terminal_status.json")] + [
            root / "state/local_jobs" / (folder.name + ".json")
        ]:
            if path.exists():
                payload = json.loads(path.read_bytes())
                if payload.get("spec_sha256") == before:
                    write_json(path, dict(payload, spec_sha256=after))
    for project in versions:
        for folder in (project / "models").glob("*"):
            v2 = project / "v2"
            previous = Path(old) / v2.relative_to(root)
            old_scope = hashlib.sha256(f"{previous}:{folder.name}".encode()).hexdigest()
            new_scope = hashlib.sha256(f"{place / v2.relative_to(root)}:{folder.name}".encode()).hexdigest()
            for cache in (root / "thumbs").glob(f"v2-{old_scope}-*.png"):
                cache.rename(cache.with_name(cache.name.replace(old_scope, new_scope, 1)))
    for parent in (root / "projects").rglob("by_dataset") if dataset_keys else ():
        for folder in parent.iterdir():
            if folder.name in dataset_keys:
                folder.rename(parent / dataset_keys[folder.name])
    folders = root / "inspection-folders.sqlite"
    if folders.exists():
        if old != new:
            rebind_db(folders, old, new)
        with closing(sqlite3.connect(folders)) as db, db:
            # The registry knows its own data folder: an upgrade in place keeps the permissions. A raw copy at the same
            # path is another folder, and a path that changed is one too.
            folder_grants.schema(db)
            review = folder_grants.check(db, root, moved=restore or old != new, always=True)
            suspended = review and review["result"] != "kept"
            if suspended or restore or old != new:
                # External paths belong to the target installation. Report them without probing the filesystem.
                for name, source, target in db.execute("select name,input,output from folders"):
                    for folder in (source, target):
                        if folder:
                            print(f"재확인 필요 · {name} · {folder}")
        if review:
            print(f"허용 경로 · 유지 {review['kept']:,}개 · 승인 대기 {review['waiting']:,}개")
        if review and review["waiting"]:
            print(GRANTS_WAITING[review["result"]] + "관리 → 서버 폴더에서 허용 경로를 확인하고 비밀번호로 다시 승인하십시오. "
                  "승인하기 전에는 그 경로의 폴더로 검사할 수 없습니다.")
    registry = root / "projects/.context.sqlite3"
    if registry.exists():
        with closing(sqlite3.connect(registry)) as db, db:
            tables = {r[0] for r in db.execute("select name from sqlite_schema where type='table'")}
            for table in ("project_locations", "projects"):
                if table not in tables:
                    continue
                for row, location in db.execute(f"select rowid,path from {table}").fetchall():
                    directory = Path(location)
                    if directory.parent == place / "projects":
                        db.execute(f"update {table} set path=? where rowid=?", (directory.name, row))
    if restore:
        settle(root)
        _ask_for_the_copy_period(root)
    if not (root / BINDING).exists() or old != new:
        write_json(root / BINDING, {"root": new})


def _ask_for_the_copy_period(root):
    from backend.api.v2 import copy_records, inspection_retention

    inspection_retention.ask_again(root)
    if (root / copy_records.FILE).exists():
        print("재확인 필요 · 검사 출력 사본 보관 기한 · 관리 → 저장 공간에서 보관 기한을 다시 저장할 때까지 사본을 자동으로 지우지 않습니다.")


def settle(root):
    from backend.engine.job_store import JobStore

    ledger = root / "state/jobs/ledger.sqlite3"
    if ledger.exists():
        store = JobStore(ledger)
        with closing(sqlite3.connect(ledger)) as db:
            for job, revision, state in db.execute("select id,revision,state from jobs").fetchall():
                if state in ACTIVE:
                    store.transition(job, revision, "interrupt", {"reason": "backup_restored"})
                    print(f"작업 중단 처리 · {job}")
    for catalog in (root / "projects").glob("*/v2/catalog.sqlite"):
        with closing(sqlite3.connect(catalog)) as db, db:
            # A server that was stopped while it created the project leaves the file without its tables (photo_pages.create).
            if not db.execute("select 1 from sqlite_master where type='table' and name='jobs'").fetchone():
                print(f"재확인 필요 · 프로젝트 {catalog.parent.parent.name} · 사진 목록에 작업 기록이 없어 중단 처리할 작업이 없습니다.")
                continue
            for job, body in db.execute("select id,body from jobs where active=1").fetchall():
                data = json.loads(body)
                data.update(
                    last_state="failed",
                    error="백업 복원으로 작업이 중단되었습니다.",
                    preparing=False,
                    finalized=True,
                )
                db.execute("update jobs set body=?,active=0,pending=0 where id=?", (json.dumps(data), job))
    leases = root / "state/resource_leases.sqlite3"
    if leases.exists():
        with closing(sqlite3.connect(leases)) as db, db:
            print(f"장치 예약 해제 · {db.execute('delete from leases').rowcount}건")


def inventory(root):
    from backend.contracts.context import ContextRegistry
    from backend import team_photo_inventory
    from fastapi import HTTPException

    projects = root / "projects"
    if not projects.is_dir():
        raise ValueError("프로젝트 저장소가 없습니다.")
    if projects.is_symlink():
        raise ValueError("프로젝트 폴더는 바로 가기를 사용할 수 없습니다.")
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(project_dir=str(projects))))
    registry = ContextRegistry(projects)
    result = {}
    for path in team_photo_inventory.project_manifests(projects):
        try:
            recorded = json.loads(path.read_bytes())
            pid = recorded["id"]
            project = registry.local_project(pid, request)
        except (ValueError, TypeError, KeyError, AttributeError, OSError, HTTPException) as exc:
            raise ValueError("재확인 필요 · 프로젝트 정보 또는 등록 위치를 확인할 수 없습니다.") from exc
        # Older installations may only record the original data root in project.json.
        if recorded.get("project_dir") and Path(recorded["project_dir"]) != path.parent:
            raise ValueError(MIGRATE_REQUIRED)
        if Path(project["project_dir"]) != path.parent:
            raise ValueError(f"프로젝트 위치 불일치 · {pid}")
        photo_count, label_count, photo_hash, models, access = team_photo_inventory.inspect(project)
        hashes = {}
        for key in models:
            folder = path.parent / "models" / key
            files = [
                p
                for p in folder.rglob("*")
                if p.suffix.lower() in MODEL_SUFFIXES
            ]
            if models[key] and (folder / "recipe.json").is_file():
                files.append(folder / "recipe.json")
            if not files:
                raise ValueError(f"모델 파일 누락 · {pid} · {key}")
            for p in files:
                try:
                    hashes[str(p.relative_to(path.parent))] = digest(p)
                except FileNotFoundError:
                    if p.is_symlink():
                        raise
                    # Gone meanwhile. This equals no recorded value; a backup takes the values of its copy instead.
                    hashes[str(p.relative_to(path.parent))] = None
        decisions = path.parent / "v2/line-decisions.sqlite"
        count = 0
        if decisions.is_symlink():
            raise ValueError("결정 기록 저장소는 바로 가기를 사용할 수 없습니다.")
        if decisions.exists():
            try:
                with closing(sqlite3.connect(decisions.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                    if lacking := _without_decisions(db, decisions):
                        print(f"결정 기록 없음 · 프로젝트 {pid} · {lacking} 판정을 0건으로 셉니다. 이 프로젝트에 라인 판정이나 "
                              "확정한 기록이 있었다면 이전 백업의 결정 기록과 대조하십시오.")
                    else:
                        count = db.execute("select count(*) from decisions").fetchone()[0]
            except sqlite3.Error as exc:
                raise ValueError(f"재확인 필요 · 프로젝트 {pid} · 결정 기록 저장소를 읽을 수 없습니다.") from exc
        result[pid] = dict(
            photos=photo_count,
            photoInventory=photo_hash,
            labels=label_count,
            models=len(models),
            decisions=count,
            hashes=hashes,
            access=access,
        )
    return result


def _without_decisions(db, path):
    """What a ledger holds that has no table of decisions: a server that stopped between making the file and its first
    commit leaves one. The product opens it as an empty ledger. None for every other ledger."""
    tables = {row[0] for row in db.execute("select name from sqlite_master where type='table'")}
    if "decisions" in tables:
        return None
    if tables:
        return "결정 기록 저장소에 결정의 표가 없습니다."
    return "결정 기록 저장소에 표가 하나도 없습니다." if path.stat().st_size else "결정 기록 저장소가 빈 파일(0바이트)입니다."


# Rows that decide who can sign in and with what authority. Sessions, audit and pending sign-ins are not included.
ACCOUNT_TABLES = (
    ("users", ("id", "username", "administrator", "disabled", "salt", "password_hash", "must_change_password")),
    ("members", ("project_id", "user_id", "role")),
    ("legacy_admin_grants", ("project_id", "user_id")),
    ("external_identities", ("provider", "issuer", "subject", "user_id")),
    ("sso_accounts", ("user_id", "approved", "password_login")),
)


def account_summary(root):
    """Account count, enabled administrators and one hash over the account and role rows, or None without a store."""
    path = root / "accounts" / "accounts.sqlite"
    if path.is_symlink():
        raise ValueError("계정 저장소는 바로 가기를 사용할 수 없습니다.")
    if not path.is_file():
        return None
    content = hashlib.sha256()
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            tables = {row[0] for row in db.execute("select name from sqlite_master where type='table'")}
            for table, wanted in ACCOUNT_TABLES:
                if table not in tables:
                    continue
                present = {row[1] for row in db.execute(f"pragma table_info({table})")}
                columns = [column for column in wanted if column in present]
                rows = db.execute(f"select {','.join(columns)} from {table} order by {','.join(columns)}").fetchall()
                content.update(json.dumps([table, columns, rows], ensure_ascii=False).encode() + b"\n")
            users = (db.execute("select username, administrator, disabled from users order by username").fetchall()
                     if "users" in tables else [])
    except sqlite3.Error as exc:
        raise ValueError("재확인 필요 · 계정 저장소를 읽을 수 없습니다.") from exc
    return dict(accounts=len(users), administrators=[name for name, admin, off in users if admin and not off],
                sha256=content.hexdigest())


SUBSCRIPTION_NOTICE = ("재설정 필요 · 이전 백업에 들어 있던 개인 도우미 구독 연결(assistant/" + SUBSCRIPTIONS + ")을 "
                       "복원하지 않고 지웠습니다. 개인 구독을 쓰던 구성원은 각자 도우미 설정에서 개인 구독에 다시 로그인하십시오.")
SIGN_IN_NOTICE = ("로그인 초기화 · 백업에 있던 로그인 세션과 진행 중이던 사내 계정 로그인을 모두 지웠습니다. "
                  "복원한 서버에서는 모든 사람이 다시 로그인해야 합니다.")


def _drop_subscriptions(root):
    """Personal subscription credentials never come back from an archive, whatever its age (security review RV-6).

    Archives made before 2026-12-17 still contain them; new archives leave them out."""
    folder = root / "assistant" / SUBSCRIPTIONS
    if not os.path.lexists(folder):
        return False
    if folder.is_symlink() or not folder.is_dir():
        folder.unlink()
    else:
        shutil.rmtree(folder)
    return True


def _end_sign_ins(root):
    """Sessions never survive a restore (security review RV-7): every session row, every sign-in in progress and every
    recorded wrong password is removed, so a session row planted in an archive opens nothing."""
    path = root / "accounts" / "accounts.sqlite"
    if path.is_symlink() or not path.is_file():
        return
    try:
        with closing(sqlite3.connect(path)) as db:
            tables = {row[0] for row in db.execute("select name from sqlite_master where type='table'")}
            for table in ("sessions", "oidc_pending", "sso_pending", "login_failures", "failures"):
                if table in tables:
                    db.execute(f"delete from {table}")
            db.commit()
            db.execute("pragma wal_checkpoint(truncate)")
    except sqlite3.Error as exc:
        raise ValueError("재확인 필요 · 계정 저장소의 로그인 세션을 지우지 못했습니다.") from exc


def _distrust_derived(root):
    """Nothing derived from the inspections is trusted from an archive (carried.rebuild).

    Each project's ledger notes which state of every inspection it follows. Those notes are removed, so the
    first start reads every inspection again and writes the index of standing decisions, the decision
    records, the trends and the totals from them."""
    for path in sorted((root / "projects").glob("*/v2/line-decisions.sqlite")):
        if path.is_symlink() or path.parent.is_symlink() or path.parent.parent.is_symlink() or not path.is_file():
            continue
        try:
            with closing(sqlite3.connect(path)) as db:
                if db.execute("select 1 from sqlite_master where name='carry_runs'").fetchone():
                    db.execute("delete from carry_runs")
                    db.commit()
        except sqlite3.Error as exc:
            raise ValueError("재확인 필요 · 결정 기록 저장소를 다시 읽도록 표시하지 못했습니다.") from exc


def _receivers(root):
    """The decision stores that have a notification receiver: the fact alone, never its address or signing secret."""
    found = []
    for path in sorted(_decision_stores(root)):
        if path.is_symlink() or not path.is_file():
            continue
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            if (db.execute("select 1 from sqlite_master where type='table' and name='hook'").fetchone()
                    and db.execute("select 1 from hook").fetchone()):
                found.append(str(path.relative_to(root)))
    return found


def _hold_notifications(root, manifest):
    """A project that notified a receiver keeps its notices until the receiver is registered again.

    The hook row without an address stands for "a receiver existed": every writer queues for a project with a hook
    row, and nothing is sent without an address (decision_records). Returns the stores that now wait."""
    names = manifest.get("receivers")
    if names is None:
        # Backups made before the list only say that connection details were removed. A receiver that was already
        # switched off leaves the same trace; the administrator ends that state on the webhook screen.
        names = [item.get("path") for item in manifest.get("withheld") or [] if item.get("kind") == "secret_rows"]
    held = []
    for path in sorted(_decision_stores(root)):
        relative = str(path.relative_to(root))
        if relative not in names or path.is_symlink() or not path.is_file():
            continue
        try:
            with closing(sqlite3.connect(path)) as db, db:
                if not {"id", "url", "secret"} <= {row[1] for row in db.execute("pragma table_info(hook)")}:
                    continue
                db.execute("insert or ignore into hook(id,url,secret) values(1,null,null)")
                if "held" in {row[1] for row in db.execute("pragma table_info(outbox)")}:
                    # "The project cannot be read" was found out on the original server. This one asks when it sends.
                    db.execute("update outbox set held=0 where held>0")
        except sqlite3.Error as exc:
            raise ValueError("재확인 필요 · 판정 통보 대기 상태를 기록하지 못했습니다.") from exc
        held.append(relative)
    return held


def _now():
    return datetime.fromtimestamp(time.time(), timezone.utc)


def _shown_time(moment):
    return site_time.text(moment, seconds=True, offset=True)


def _check_clock(manifest, acknowledged):
    """A clock that is before the time of the backup is wrong, or was when the backup was made. The notices after a restore
    are numbered from it, so an administrator looks first. ``acknowledged``: they know that the time of the backup is the
    wrong one. A time that cannot be read is refused with the comparison of the archive, and an old archive has none.
    (Nothing of the server is imported here: that makes the state folder in the place that has to be empty.)"""
    try:
        taken = datetime.fromisoformat(json.loads(manifest)["snapshot_at"])
        earlier = _now() < taken
    except (ValueError, OverflowError, KeyError, TypeError):
        return
    if earlier and not acknowledged:
        raise ValueError(f"이 서버의 시각 {_shown_time(_now())}이 백업을 만든 시각 {_shown_time(taken)}보다 이릅니다. 서버의 시각을 "
                         "맞춘 뒤 다시 복원하십시오. 백업을 만든 시각이 잘못 기록된 것을 확인했으면 --ack-earlier-clock 옵션을 붙여 "
                         "다시 실행하십시오.")


def _newer_decisions(snapshot_at, *, for_return=False):
    """What nobody can see in the restored data: the decisions made after the backup."""
    try:
        since = f"이 백업은 {_shown_time(datetime.fromisoformat(snapshot_at))}의 기록입니다."
    except (TypeError, ValueError, OverflowError):
        since = "이 백업에는 기준 시각이 기록되어 있지 않습니다. 백업 파일을 만든 시각을 기준으로 삼으십시오."
    advice = (f"확인 필요 · {since} 그 뒤에 내린 판정은 불합격을 포함해 이 서버에 없습니다. 판정 통보나 라인 응답을 받는 시스템에 "
            "그 뒤의 판정이 남아 있으면 그 판정이 더 새로운 것입니다. 그때부터 판정한 부품은 그 시스템의 기록으로 확인하십시오. "
            "그 부품의 사진은 이 서버에서 검사를 시작하기 전에 입력 폴더 밖으로 옮기고, 다시 올리거나 라인에서 다시 보내지 마십시오. "
            "이 서버에서 합격으로 나와도 그 시스템의 불합격은 그대로 유효합니다. "
            "복원한 뒤 입력 폴더마다 처음 검사를 시작할 때 이미 들어 있던 사진은 모두 사람의 확인을 기다립니다. "
            "그 뒤에 복사하거나 이름을 바꿔 넣은 사진 파일은 새 사진으로 보고 판정과 통보를 합니다.")
    return advice if for_return else advice + " " + restore_notices.clock_notice(_shown_time(_now()))


PRETRAINED_CACHE = "PRETRAINED_WEIGHTS_CACHE_DIR"


def pretrained_cache(root):
    """The pretrained weight folder the service reads: named by its environment file, else by this process."""
    named = os.environ.get("MODU_SERVICE_ENV", "").strip()
    config = Path(os.environ.get("XDG_CONFIG_HOME", "").strip() or Path.home() / ".config")
    settings = {}
    try:
        for line in Path(named or config / "modu-team" / "env").read_text(encoding="utf-8").splitlines():
            key, equals, value = line.strip().partition("=")
            if equals and not key.startswith(("#", ";")):
                settings[key.strip()] = value.strip().strip("\"'")
    except (OSError, UnicodeDecodeError):
        pass  # no service here: deploy/run, a container
    value = settings.get(PRETRAINED_CACHE) or os.environ.get(PRETRAINED_CACHE)
    if not value:
        return root / "state" / "getitune-weights"
    cache, served = Path(value), settings.get("MV_DATA")
    if served and cache.is_relative_to(served):
        return root / cache.relative_to(served)  # the service will read it below the folder it is given
    return cache


def _outside_cache(root):
    """The pretrained weight folder when it holds files and lies outside the data folder, else None."""
    cache = pretrained_cache(root)
    if cache.resolve().is_relative_to(root.resolve()):
        return None
    try:
        return str(cache) if any(cache.iterdir()) else None
    except OSError:
        return None


class PretrainedReview(Exception):
    """The restore is complete, but the first start would take the designation of these models away."""


def _review_pretrained(root, archive_sha256, original, acknowledged, notices=()):
    """The check deploy/upgrade makes, at the end of a restore: which operating models lose their designation?"""
    from backend.team_upgrade_precheck import affected

    cache = pretrained_cache(root)
    if original:
        print(f"재확인 필요 · 원래 서버의 사전 학습 가중치 폴더 {original} 항목은 데이터 폴더 밖에 있어 백업에 없습니다. "
              f"이 서버는 {cache} 폴더를 읽습니다.")
    try:
        models = [(directory.name, model) for directory, model in affected(root, cache)]
    except (OSError, ValueError, KeyError, TypeError, AttributeError, sqlite3.Error):
        print("재확인 필요 · 첫 시작에서 지정이 해제될 운영 모델을 확인하지 못했습니다. 시작한 뒤 운영 모델 지정을 확인하십시오.")
        models = []
    if models and not acknowledged:
        write_json(root / AWAITING, {"archiveSha256": archive_sha256, "original": original, "notices": notices}, durable=True)
        lines = ["복원 보류 · 데이터는 모두 복원했지만 사전 학습 가중치의 승인 기록이 없습니다. 이대로 시작하면 아래 모델의 "
                 "운영 모델 지정이 해제되고, 다시 지정할 때까지 검사가 멈춥니다."]
        lines += [f"  지정 해제 예정 | {folder} | {model}" for folder, model in models]
        lines += ["다음 중 하나를 고른 뒤 같은 백업 파일로 다시 실행하십시오. 데이터를 다시 풀지 않고 이어서 끝냅니다.",
                  f"  1. {'원래 서버의 ' + original if original else '원래 서버의 사전 학습 가중치'} 폴더를 {cache} 위치에 복사합니다.",
                  "  2. 지정 해제를 받아들입니다. deploy/restore 다음에 --ack-pretrained-removal을 붙이고, "
                  "시작한 뒤 모델을 검토해 운영 모델을 다시 지정합니다.",
                  "그때까지 이 데이터 폴더로는 서버가 시작되지 않습니다."]
        raise PretrainedReview("\n".join(lines))
    for folder, model in models:
        print(f"첫 시작에서 운영 모델 지정 해제 | {folder} | {model}")
    (root / AWAITING).unlink(missing_ok=True)


def _awaiting(root, archive):
    """The restore of this same archive that only waits for the answer, or None."""
    path = root / AWAITING
    if not _interrupted(root, root) or path.is_symlink() or not path.is_file():
        return None
    try:
        waiting = json.loads(path.read_bytes())
        return waiting if waiting["archiveSha256"] == digest(archive) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _administrators(summary):
    names = summary["administrators"] if summary else []
    return ", ".join(names) if names else "없음"


def model_files(root):
    return {
        str(path.relative_to(root)): digest(path)
        for folder in (root / "projects").glob("*/models")
        for path in folder.rglob("*")
        if path.is_file()
    }


def weights(root):
    return {
        str(path.relative_to(root)): digest(path) for path in (root / "weights").rglob("*") if path.is_file()
    }


def _model_store(parts):
    """Whether a path below these parts belongs to the models or the installed weights, which the manifest lists."""
    return parts[:1] == ("weights",) or (parts[:1] == ("projects",) and parts[2:3] == ("models",))


def _in_flight(relative):
    return _model_store(relative.parts[:-1]) and bool(
        IN_FLIGHT.fullmatch(relative.name)
        or (relative.parent.name == "heatmaps" and IN_FLIGHT_HEATMAP.fullmatch(relative.name)))


def _file_state(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


class _Copied:
    """What went into the archive for the models and the weights: the SHA-256 of the bytes as they were copied."""

    def __init__(self, root):
        self.files, self.links = {}, {}
        # Files elsewhere that a model or the weights only name, by a hard or a symbolic link.
        self.linked = set()
        for folder in (root / "weights", *(root / "projects").glob("*/models")):
            for path in folder.rglob("*"):
                try:
                    info = path.lstat()
                    if stat.S_ISLNK(info.st_mode) or info.st_nlink > 1:
                        info = path.stat()
                        self.linked.add((info.st_dev, info.st_ino))
                except OSError:  # gone, or a link to nothing
                    continue

    def add(self, tar, path, relative):
        """Copy one file. False when it holds a private key, and then it is not in the archive.

        A file that changed meanwhile is copied again, and the last copy of a name is the one that is restored."""
        for attempt in range(COPY_TRIES):
            if attempt:
                time.sleep(COPY_PAUSE)
            try:
                stream = open(path, "rb", opener=lambda name, flags: os.open(name, flags | os.O_NOFOLLOW))
            except OSError as exc:
                if exc.errno in (errno.ENOENT, errno.ELOOP):
                    continue
                raise
            with stream:
                before = os.fstat(stream.fileno())
                if 0 <= time.time_ns() - before.st_ctime_ns < CLOCK_STEP_NS:
                    # Another write within the same step of the disk's clock would leave the same times behind.
                    time.sleep(CLOCK_STEP_NS / 1e9)
                    if _file_state(before) != _file_state(os.fstat(stream.fileno())):
                        continue
                try:
                    if _private_key(path):
                        if attempt:
                            raise ValueError(f"백업하는 동안 파일에 개인 키가 들어왔습니다 · {relative} · 내용을 점검한 뒤 "
                                             "다시 백업하십시오.")
                        return False
                except FileNotFoundError:
                    continue
                info = tar.gettarinfo(arcname=relative, fileobj=stream)
                if info.islnk() and not attempt and not _is_store(relative):
                    # Another name of a file that is in the archive: restored as that copy, whatever happened since.
                    tar.addfile(info)
                    if _model_store(Path(relative).parts):
                        self.links[relative] = info.linkname
                    return True
                info.type, info.linkname, info.size = tarfile.REGTYPE, "", os.fstat(stream.fileno()).st_size
                read = _Hashed(stream, padded=True)
                tar.addfile(info, read)
            try:
                same = _file_state(before) == _file_state(path.lstat())
            except FileNotFoundError:
                same = False
            if same:
                if _is_store(relative) or _model_store(Path(relative).parts) or (before.st_dev, before.st_ino) in self.linked:
                    self.files[relative] = read.sha256.hexdigest()
                return True
        advice = ("진행 중인 학습이 끝난 뒤 다시 백업하십시오." if _model_store(Path(relative).parts)
                  else "파일을 변경하는 작업이 끝난 뒤 다시 백업하십시오.")
        raise ValueError(f"백업하는 동안 파일이 계속 바뀌거나 없어졌습니다 · {relative} · {COPY_TRIES}번 시도했지만 내용이 "
                         f"확정되지 않았습니다. {advice}")

    def link(self, root, path, relative):
        """A symbolic link of a model. The manifest has the file it leads to, as a restored folder will show it."""
        if _model_store(Path(relative).parts) and path.is_file():
            self.links[relative] = os.path.relpath(path.resolve(), root.resolve())

    def manifest(self, root):
        for folder in (root / "weights", *(root / "projects").glob("*/models")):
            if folder.is_symlink():
                raise ValueError(f"모델 폴더는 바로 가기를 사용할 수 없습니다 · {folder.relative_to(root)}")
        files = {name: value for name, value in self.files.items() if _model_store(Path(name).parts)}
        for name, target in self.links.items():
            while target in self.links:
                target = self.links[target]
            if target not in self.files:
                raise ValueError(f"모델 파일이 가리키는 파일이 백업에 없습니다 · {name} · 파일 연결을 확인한 뒤 다시 "
                                 "백업하십시오.")
            files[name] = self.files[target]
        installed = {name: files.pop(name) for name in list(files) if Path(name).parts[0] == "weights"}
        return dict(weights=installed, model_files=files)


def _hashes_as_copied(root, projects, files):
    """The model files of each project that ``inventory`` counts, with the values of the copy instead of its own."""
    from backend import team_photo_inventory

    held = {}
    for name, value in files.items():
        _, folder, rest = name.split("/", 2)
        held.setdefault(folder, {})[rest] = value
    for path in team_photo_inventory.project_manifests(root / "projects"):
        project = projects.get(json.loads(path.read_bytes())["id"])
        if project is None:
            continue
        listed = project["hashes"]
        models = {Path(name).parts[1] for name in listed}
        project["hashes"] = {
            name: value for name, value in held.get(path.parent.name, {}).items()
            if Path(name).parts[1] in models and (name in listed or Path(name).suffix.lower() in MODEL_SUFFIXES)}
        for key in sorted(models - {Path(name).parts[1] for name in project["hashes"]}):
            raise ValueError(f"모델 파일 누락 · {path.parent.name} · {key}")


# Folders the product fills with photos, models and jobs. A server certificate is looked for everywhere else.
_WITHOUT_CERTIFICATES = {"projects", "state", "flows", "splits", "thumbs", "cache", "weights", "assistant", "accounts",
                         "backups", "tmp"}


def _certificates_and_keys(root):
    """([certificate files], [private key files]) outside the product's own folders, or None: too many files to look at."""
    from backend.key_material import belong_together, certificate, private_key

    certificates, keys, seen = [], [], 0
    for directory, dirs, files in os.walk(root):
        here = Path(directory)
        depth = len(here.relative_to(root).parts)
        if not depth:
            dirs[:] = [name for name in dirs if name not in _WITHOUT_CERTIFICATES and not beside_the_data(name)]
        dirs[:] = sorted(dirs) if depth < 4 else []
        for name in sorted(files):
            path = here / name
            seen += 1
            if seen > 10_000:  # somebody's archive of files; what was not looked at is not reported as absent
                return None
            try:
                if path.is_symlink() or not path.is_file() or path.stat().st_size > 1 << 20:
                    continue
                if private_key(path):
                    keys.append(path)
                    if belong_together(path, path):  # certificate and key in one file
                        certificates.append(path)
                elif certificate(path):
                    certificates.append(path)
            except OSError:
                continue
    return certificates, keys


def key_of(certificate, keys, place):
    """The private key that belongs to a certificate whose place is ``place``: in the same file, beside it, elsewhere."""
    from backend.key_material import belong_together

    beside = sorted(keys, key=lambda key: (key != place, key.parent != place.parent, key))
    return next((key for key in beside if belong_together(certificate, key)), None)


def tls_pairs(root):
    """[{certificate, sha256, key}] of the HTTPS certificates in the data folder, each with the private key that
    belongs to it (None: the key lies elsewhere). None when the folder holds too many files to look at. A return to
    this backup has to bring back certificate and key as this pair. The key itself never leaves the installation."""
    found = _certificates_and_keys(root)
    if found is None:
        return None
    certificates, keys = found
    pairs = []
    for path in certificates:
        key = key_of(path, keys, path)
        pairs.append({"certificate": str(path.relative_to(root)), "sha256": digest(path),
                      "key": key and str(key.relative_to(root))})
    return pairs


def _secret_store(relative):
    if relative in SECRET_STORES:
        return SECRET_STORES[relative]
    parts = Path(relative).parts
    if len(parts) == 4 and parts[0] == "projects" and parts[2] == "v2" and parts[3] in SECRET_STORES:
        return SECRET_STORES[parts[3]]
    return None


@contextmanager
def _scrubbed_copy(path, statements, folder, prefix):
    """Only the vacuumed, redacted database gets a name in the backup folder.
    An empty SQLite filename is a private temporary store removed on close, including process death.
    Use the installation's staging prefix so a later backup can recover after a hard interruption.
    """
    from backend.engine.sqlite_wal import use_rollback_journal

    with tempfile.NamedTemporaryFile(dir=folder, prefix=prefix, suffix=".sqlite") as output:
        copy = Path(output.name)
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as source, \
                closing(sqlite3.connect("")) as target:
            source.backup(target)
            use_rollback_journal(target)
            target.execute("pragma secure_delete=on")
            tables = {row[0] for row in target.execute("select name from sqlite_master where type='table'")}
            removed = 0
            for table, statement in statements:
                if table in tables:
                    if callable(statement):
                        statement(target)  # changes rows without withholding any
                    else:
                        removed += target.execute(statement).rowcount
            target.commit()
            target.execute("vacuum into ?", (str(copy),))
        yield copy, removed


@contextmanager
def _snapshot(path, folder, prefix):
    """A committed image including the WAL. VACUUM would renumber implicit row IDs."""
    from backend.engine.sqlite_wal import use_rollback_journal

    with tempfile.NamedTemporaryFile(dir=folder, prefix=prefix, suffix=".sqlite") as output:
        copy = Path(output.name)
        try:
            # A read-only handle can leave an empty WAL and shared index on a closed store.
            # Let SQLite close its journal normally, but allow no application writes to the source.
            with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True)) as source, \
                    closing(sqlite3.connect(copy)) as target:
                source.execute("pragma query_only=on")
                source.backup(target)
                use_rollback_journal(target)
        except sqlite3.DatabaseError as exc:
            if getattr(exc, "sqlite_errorcode", None) not in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB):
                raise
            copy = None
        finally:
            # A full disk can interrupt the journal-mode switch. Both private handles have closed.
            for suffix in ("-shm", "-wal", "-journal"):
                Path(output.name + suffix).unlink(missing_ok=True)
        yield copy


class Skipped:
    """Entries in the data folder that the product did not write. They stay out of the backup and are named in its result."""

    def __init__(self):
        self.files, self.names = 0, []

    def add(self, path, name):
        folder = not path.is_symlink() and path.is_dir()
        self.files += sum(len(files) for _, _, files in os.walk(path)) if folder else 1
        self.names.append(name + "/" if folder else name)

    def told(self):
        return dict(files=self.files, entries=len(self.names), names=self.names[:SKIPPED_NAMES])


SKIPPED_NAMES = 50


def _archive_tree(tar, root, folder, prefix, settings):
    """Pack what the product writes (backend/team_contents.py). Record exclusions, and the hash of every store as
    archived. Redacted stores are hashed as redacted. ``settings``: what service_environment.secret_files found."""
    from backend.key_material import private_key
    from backend.service_environment import SECRET_FILE_ENV, inside
    from backend.team_contents import written_by_product

    found, environment = settings
    named = {path for _, path in found} | set(environment)
    # Recorded even when the file lies outside the data folder: a restore has to ask for it either way.
    withheld = [{"kind": "secret_file", "path": inside(root, path) or str(path), "secret": SECRET_FILE_ENV[variable]}
                for variable, path in found]
    withheld += [{"kind": "secret_file", "path": name} for path in environment if (name := inside(root, path))]
    decision_files, stores, skipped = {}, {}, Skipped()
    left, changed, copied = {}, {}, _Copied(root)
    _check_protected_links(root, named)

    def known(here, relative_dir, names):
        kept = []
        for name in sorted(names):
            relative = PurePosixPath(relative_dir.as_posix(), name)
            if written_by_product(root, relative):
                kept.append(name)
            elif (here / name).resolve() not in named:
                skipped.add(here / name, str(relative))
        return kept

    for directory, dirs, files in os.walk(root, onerror=_scan_error):
        here = Path(directory)
        relative_dir = here.relative_to(root)
        line_photos = (relative_dir.parts[:1] == ("projects",) and relative_dir.parts[2:3] == ("v2",)
                       and relative_dir.parts[3:] in ((name,) for name in LINE_FOLDERS.values()))
        if line_photos:
            # Photos of passed parts, kept for a few days. They would lengthen every backup, and with it the time the
            # line gets no answer. One that a person decided or took back is not among them (line_originals).
            from backend.api.v2.line_originals import left_out
            if here.parent not in left:
                left[here.parent] = left_out(here.parent)
            files = set(files) - left[here.parent]
        if relative_dir == Path("."):
            dirs[:] = [d for d in dirs if d not in SKIP and d != "secrets" and not beside_the_data(d)]
            files = [name for name in files if name not in SKIP]
            for d in ("secrets",):
                if (root / d).is_dir():
                    withheld.append({"kind": "secret_folder", "path": d})
        else:
            tar.add(here, arcname=str(relative_dir), recursive=False)
            dirs[:] = sorted(d for d in dirs if not _in_flight(relative_dir / d))
            if relative_dir == Path("assistant") and SUBSCRIPTIONS in dirs:
                # Each member's personal assistant subscription sign-in (refresh tokens) stays with that member.
                dirs.remove(SUBSCRIPTIONS)
                withheld.append({"kind": "secret_folder", "path": f"assistant/{SUBSCRIPTIONS}"})
        dirs[:] = known(here, relative_dir, dirs)
        for child in dirs:
            linked = here / child
            if linked.is_symlink():
                tar.add(linked, arcname=str(linked.relative_to(root)), recursive=False)
        # An interrupted checkpoint may leave only the journal. Never archive its old pages.
        orphaned, snapshots = set(), set()
        for name in known(here, relative_dir, files):
            path = here / name
            relative = str(relative_dir / name) if relative_dir != Path(".") else name
            # Sorted names put the main file first. Never look up a transient journal after its snapshot.
            if any(name.endswith(suffix) and name.removesuffix(suffix) in snapshots
                   for suffix in ("-wal", "-shm", "-journal")):
                continue
            # A commit across attached databases also creates a short-lived SQLite super-journal.
            if snapshots and "-mj" in name:
                store, _, nonce = name.rpartition("-mj")
                if store in snapshots and re.fullmatch(r"[0-9A-Fa-f]{6}9[0-9A-Fa-f]{2}", nonce):
                    continue
            if _in_flight(Path(relative)):
                continue
            sidecar = next((relative.removesuffix(suffix) for suffix in ("-wal", "-shm", "-journal")
                            if relative.endswith(suffix) and _secret_store(relative.removesuffix(suffix)) is not None), None)
            if sidecar:
                if _secret_store(sidecar) and not (root / sidecar).exists() and sidecar not in orphaned:
                    withheld.append({"kind": "secret_rows", "path": sidecar})
                    orphaned.add(sidecar)
                continue
            if not path.is_symlink() and path.resolve() in named:
                if name == "line-decisions.sqlite" and _secret_store(relative):
                    raise ValueError("결정 기록 저장소와 비밀 파일의 위치가 같습니다. 설정을 확인하십시오.")
                continue
            statements = _secret_store(relative)
            if statements is not None and path.is_file() and not path.is_symlink():
                with _scrubbed_copy(path, statements, folder, prefix) as (copy, removed):
                    if private_key(copy):
                        raise ValueError(f"설정 저장소 {relative}에 개인 키가 남아 있습니다. 내용을 점검한 뒤 다시 백업하십시오.")
                    stores[relative] = digest(copy)
                    if name == "line-decisions.sqlite":
                        decision_files[relative] = stores[relative]
                    info = tar.gettarinfo(str(copy), arcname=relative)
                    info.mode, info.mtime = path.stat().st_mode & 0o7777, int(path.stat().st_mtime)
                    with copy.open("rb") as stream:
                        tar.addfile(info, stream)
                if removed:
                    withheld.append({"kind": "secret_rows", "path": relative})
                continue
            line_photo = (line_photos and LINE_PHOTO.fullmatch(name) and path.is_file() and not path.is_symlink())
            if line_photo and not _private_key(path):
                with path.open("rb") as stream:
                    read = _Hashed(stream)
                    tar.addfile(tar.gettarinfo(arcname=relative, fileobj=stream), read)
                if read.sha256.hexdigest() != name:
                    changed.setdefault(here.parent, set()).add(name)
                continue
            try:
                kind = path.lstat().st_mode
            except FileNotFoundError:  # asked once: ``copied.add`` waits for it to come back, or names it
                kind = stat.S_IFREG
            if not stat.S_ISREG(kind):
                tar.add(path, arcname=relative, recursive=False)
                copied.link(root, path, relative)
                continue
            if relative.endswith(STORE_SUFFIXES):
                with _snapshot(path, folder, prefix) as copy:
                    if copy is not None:
                        if private_key(copy):
                            raise ValueError(f"보관할 파일 {relative}에 개인 키가 있습니다. 내용을 점검한 뒤 다시 백업하십시오.")
                        info = tar.gettarinfo(str(copy), arcname=relative)
                        source = path.stat()
                        info.mode, info.mtime = source.st_mode & 0o7777, int(source.st_mtime)
                        with copy.open("rb") as stream:
                            read = _Hashed(stream)
                            tar.addfile(info, read)
                        stores[relative] = copied.files[relative] = read.sha256.hexdigest()
                        snapshots.add(name)
                        continue
                    print(f"재확인 필요 · {relative} 저장소를 읽지 못해 일반 파일로 백업합니다.", file=sys.stderr)
            if line_photo or not copied.add(tar, path, relative):
                if path.suffix.lower() in {".db", ".sqlite", ".sqlite3"} or relative_dir.parts[:1] in {
                    ("projects",), ("weights",),
                }:
                    raise ValueError(f"보관할 파일 {relative}에 개인 키가 있습니다. 내용을 점검한 뒤 다시 백업하십시오.")
                withheld.append({"kind": "private_key", "path": relative})
                continue
            if _is_store(relative) and not path.is_symlink():
                stores[relative] = copied.files[relative]
    pairs = tls_pairs(root)
    listed = {item["path"] for item in withheld}
    # The key of a certificate in a folder of the administrator's own is asked for as well.
    withheld += [{"kind": "private_key", "path": path} for path in dict.fromkeys(pair["key"] for pair in pairs or ())
                 if path and path not in listed and not path.startswith("secrets/")]
    return withheld, decision_files, stores, skipped.told(), pairs, changed, copied


class _Hashed:
    """A file that is hashed while it is copied: it is not read a second time for it.

    ``padded``: a file that got shorter is filled up to the size its entry already has, so that the archive stays
    whole and the file can be copied again."""

    def __init__(self, stream, *, padded=False):
        self.stream, self.sha256, self.padded = stream, hashlib.sha256(), padded

    def read(self, size=-1):
        data = self.stream.read(size)
        if self.padded and size > 0:
            data = data.ljust(size, b"\0")
        self.sha256.update(data)
        return data


def _begin_staging(root, archive):
    """A similar name is not ownership. Remember a fresh random prefix inside the installation
    *before* creating the first file. Only a cut backup to this same destination can leave it behind.
    """
    destination = hashlib.sha256(os.fsencode(archive.parent.resolve())).hexdigest()
    receipt = _backup_folder(root) / f".staging-{destination}.json"
    if archive == receipt:
        raise ValueError("백업 기록과 다른 파일 이름을 지정하십시오.")
    previous = read_backup_metadata(root, receipt.name)
    if previous is not None:
        if not isinstance(previous, dict) or not re.fullmatch(r"[a-f0-9]{32}", str(previous.get("attempt", ""))):
            raise ValueError("중단된 백업의 임시 파일 기록을 확인하십시오.")
        prefix = f".backup-{previous['attempt']}-"
        for stale in archive.parent.glob(prefix + "*"):
            if _backup_stage(stale.name, prefix) and not stale.is_symlink() and stale.is_file():
                stale.unlink(missing_ok=True)
    attempt = os.urandom(16).hex()
    data_names.write_json(root, Path("backups") / receipt.name, {"attempt": attempt})
    return f".backup-{attempt}-", receipt


def _backup_stage(name, prefix):
    # Only our temporary suffixes, never arbitrary user archives sharing the installation prefix.
    return name.startswith(prefix) and re.fullmatch(r"[a-z0-9_]{8}(?:\.sqlite(?:-journal|-wal|-shm)?)?",
                                                  name[len(prefix):]) is not None


def _verify_decision_files(root, manifest):
    # Match the full set before opening SQLite. A sidecar could change a checked file on first read.
    if "decision_files" not in manifest and "snapshot_at" not in manifest:
        return False
    actual = {}
    for store in _decision_stores(root):
        if store.is_symlink():
            raise ValueError("재확인 필요 · 결정 기록 저장소는 바로 가기를 사용할 수 없습니다.")
        for suffix in ("-wal", "-shm", "-journal"):
            sidecar = store.with_name(store.name + suffix)
            if sidecar.is_symlink() or sidecar.exists():
                raise ValueError("재확인 필요 · 백업에 결정 기록의 임시 파일이 있습니다.")
        if store.exists():
            if not store.is_file() or store.stat().st_nlink != 1:
                raise ValueError("재확인 필요 · 결정 기록 파일의 연결을 확인하십시오.")
            actual[str(store.relative_to(root))] = digest(store)
    if actual != manifest.get("decision_files"):
        raise ValueError("재확인 필요 · 복원한 결정 기록 파일 SHA-256 불일치")
    return True


STORE_SUFFIXES = (".sqlite", ".sqlite3", ".db")


def _is_store(relative):
    """Every SQLite store, with the log it may have left: inspection receipts, audit records, settings, job ledger.
    By suffix and not by name, so that a store added later is compared without anyone remembering this list."""
    return re.sub(r"-(?:wal|shm|journal)$", "", relative).endswith(STORE_SUFFIXES)


def _altered_store(root, manifest):
    """The first store that is missing, changed or added since the backup, compared before anything opens one.
    None: the backup is from before backups listed their stores. Empty: all of them are the archived ones."""
    if "stores" not in manifest:
        if manifest["version"] >= 2:
            raise ValueError("재확인 필요 · 백업에 있어야 할 기록 저장소 목록이 없습니다. 손상되었거나 바뀐 백업입니다.")
        return None
    actual = {}
    for directory, folders, files in os.walk(root, onerror=_scan_error):
        if Path(directory) == root:
            # In a mounted data folder the data a return set aside lies beside what is restored. No archive holds it.
            folders[:] = [name for name in folders if not beside_the_data(name)]
        for name in files:
            path = Path(directory, name)
            relative = str(path.relative_to(root))
            if _is_store(relative) and not path.is_symlink():
                actual[relative] = digest(path)
    expected = manifest["stores"]
    return next((name for name in sorted(actual.keys() | expected.keys()) if actual.get(name) != expected.get(name)), "")


def _check_product(manifest):
    """Refuse the backup of a newer version. Returns False for one that is not newer, None when it cannot be told."""
    from backend import product_version

    wrote, here = manifest.get("product"), product_version.current()
    if wrote is None and manifest["version"] < FORMAT:
        return False  # made before backups named their version, so by an older one
    newer = product_version.newer(wrote, here)
    if newer:
        raise ValueError(
            f"이 백업은 제품 버전 {product_version.name(wrote)}에서 만들었고 이 서버의 제품은 그보다 이전 버전 "
            f"{product_version.name(here)}입니다. 이전 버전으로 복원하면 새 버전이 추가한 기록과 제한이 적용되지 않습니다. "
            "백업을 만든 버전이나 그 이후 버전을 설치한 뒤 복원하십시오.")
    return newer


def _check_protected_links(root, named):
    # Check before opening the archive for data. A second name for a secret store would otherwise
    # bypass redaction, even if it sorted before the store's usual name.
    secrets = root / "secrets"
    protected = [root / "admin-password", secrets, *named]
    if not secrets.is_symlink() and secrets.is_dir():
        for directory, dirs, files in os.walk(secrets, onerror=_scan_error):
            protected.extend(Path(directory) / name for name in dirs + files)
    # A redirected parent would expose the store under the target's unrecognized name.
    # Also check locations that only have WAL or journal files left.
    stores = [root / "assistant" / "assistant.sqlite", *_decision_stores(root)]
    for store in stores:
        parent = store.parent
        while parent != root:
            if parent.is_symlink():
                raise ValueError("연결 정보 저장소의 폴더가 바로 가기입니다. 원래 폴더를 확인하십시오.")
            parent = parent.parent
        for suffix in ("", "-wal", "-shm", "-journal"):
            path = store.with_name(store.name + suffix)
            if path.is_symlink():
                raise ValueError("백업할 연결 정보 저장소가 바로 가기입니다. 원래 저장소를 확인하십시오.")
            protected.append(path)
    for path in protected:
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) and path.resolve().is_relative_to(root.resolve()):
            raise ValueError("비밀 파일이나 폴더가 백업 대상 안의 바로 가기입니다. 원래 위치를 확인하십시오.")
        if stat.S_ISREG(info.st_mode) and info.st_nlink > 1:
            raise ValueError("연결 정보 저장소나 비밀 파일에 다른 이름이 연결되어 있습니다. 파일 연결을 확인하십시오.")


def _scan_error(error):
    # os.walk otherwise silently skips an unreadable directory.
    raise error


class _ArchiveFile:
    """Hashes the archive while it is written, and gives up before it takes the space the server needs."""
    CHECK = 64 * 1024**2

    def __init__(self, out, root):
        self.out, self.root, self.sha256, self.unchecked = out, root, hashlib.sha256(), self.CHECK

    def write(self, data):
        self.unchecked += len(data)
        if self.unchecked >= self.CHECK:
            self.unchecked = 0
            _keep_room(self.root, Path(self.out.name).parent)
        self.sha256.update(data)
        return self.out.write(data)

    def flush(self):
        self.out.flush()


def _keep_room(root, folder, needed=0):
    """A backup on the data's own file system must leave what the server needs to accept photos and sign-ins."""
    from backend import disk_space

    if folder.stat().st_dev != root.stat().st_dev:
        return
    _, free, minimum = disk_space.capacity(root)
    if free - needed < minimum:
        expected = f"백업에 필요한 공간 약 {human_size(needed)}, " if needed else ""
        raise ValueError(f"디스크 여유 공간이 부족하여 백업을 중단했습니다. {expected}여유 공간 {human_size(free)}이며 서버가 "
                         f"{human_size(minimum)}를 항상 남겨 둡니다. 공간을 확보하거나 다른 디스크에 백업하십시오.")


def usable():
    """Can the installed Python run this release's backup and restore? Raises ImportError when a package is missing."""
    try:
        from backend import key_material, team_contents, team_photo_inventory  # noqa: F401
        from backend.api.v2 import operation_trends, original_verification  # noqa: F401
        from backend.contracts import context  # noqa: F401
        from backend.engine import project_archive, sqlite_wal  # noqa: F401
    except ImportError as exc:
        raise ImportError(f"지금 설치된 실행 환경에서 백업·복원 도구를 실행할 수 없습니다. 설치가 끝난 상태인지 확인하십시오. {exc}") from exc


def ready_to_back_up(root):
    """Everything a backup refuses for, without writing anything. Returns what has to stay out."""
    if any(os.path.lexists(root / mark) for mark in (INCOMPLETE, AWAITING)):
        raise ValueError("복원이 끝나지 않은 폴더입니다. 복원을 완료한 뒤 백업하십시오.")
    binding = root / BINDING
    if binding.is_symlink():
        raise ValueError("데이터 위치 기록 파일은 바로 가기를 사용할 수 없습니다.")
    if binding.exists() and old_root(root) != str(root.resolve()):
        raise ValueError(MIGRATE_REQUIRED)
    settings = service_environment.secret_files(root)  # raises when what has to stay out is not known
    _check_protected_links(root, {path for _, path in settings[0]} | set(settings[1]))
    return settings


def backup(root, archive, kind="manual", *, started=None, requested_by=None):
    settings = ready_to_back_up(root)
    started = started or datetime.now(timezone.utc)
    clock = time.monotonic()
    if archive.is_relative_to(root) and not archive.is_relative_to(root / "backups"):
        raise ValueError("백업 파일은 데이터 외부 또는 backups 안에 저장하십시오.")
    if archive.parent == root / "backups" and archive.name in {
        BACKUP_HISTORY, BACKUP_STATUS, RESTORE_STATUS, "last-scheduled-failure", "schedule-started", "upgrade.lock",
        "requested.json", "last-drill.json", "last-upgrade-check.json",
    }:
        raise ValueError("백업 기록과 다른 파일 이름을 지정하십시오.")
    if archive.exists():
        raise ValueError("백업 파일이 이미 있습니다. 다른 이름을 지정하십시오.")
    if archive.parent == root / "backups":
        _backup_folder(root)  # a first backup, including the documented container command
    _keep_room(root, archive.parent)
    # Persist the start before taking inventory. Forced termination can't run a signal handler.
    record_backup(root, dict(result="unconfirmed", kind=kind, startedAt=started.isoformat()))
    snapshot_at = datetime.now(timezone.utc).isoformat()
    expected = inventory(root)
    accounts = account_summary(root)
    receivers, outside = _receivers(root), _outside_cache(root)
    # Publish the final name only after the archive is closed. A racing writer
    # cannot replace an existing backup. The partial file is named after this installation: a backup cut by a power
    # failure leaves one behind, and the next backup of the same installation (under the same data lock) removes it.
    from backend import product_version

    prefix, receipt = _begin_staging(root, archive)
    with tempfile.NamedTemporaryFile(dir=archive.parent, prefix=prefix, delete=False) as out:
        stage = Path(out.name)
        try:
            written = _ArchiveFile(out, root)
            with tarfile.open(fileobj=written, mode="w:gz", compresslevel=1) as tar:
                withheld, decision_files, stores, skipped, pairs, changed, copied = _archive_tree(tar, root, archive.parent, prefix, settings)
                check_members(tar.members)
                hashed = copied.manifest(root)
                _hashes_as_copied(root, expected, hashed["model_files"])
                data = json.dumps(
                    dict(
                        version=FORMAT,
                        # Before an upgrade the tool of the new release runs in the installation of the earlier one.
                        # The data is that of the earlier one, and to that one it has to be able to return.
                        product=product_version.of(Path.cwd()) if kind == "upgrade" else product_version.current(),
                        root=str(root),
                        snapshot_at=snapshot_at,
                        decision_files=decision_files,
                        stores=stores,
                        projects=expected,
                        **hashed,
                        withheld=withheld,
                        receivers=receivers,
                        pretrained_outside=outside,
                        accounts=accounts,
                        skipped=skipped,
                        tls=pairs,
                    )
                ).encode()
                content = sum(member.size for member in tar.members if member.isfile())
                item = tarfile.TarInfo(MANIFEST)
                item.size = len(data)
                tar.addfile(item, io.BytesIO(data))
            out.flush()
            os.fsync(out.fileno())
            os.link(stage, archive)
            _sync_directory(archive.parent)
        finally:
            stage.unlink()
            receipt.unlink()
    finished = datetime.now(timezone.utc)
    record = dict(
        result="succeeded",
        kind=kind,
        startedAt=started.isoformat(),
        finishedAt=finished.isoformat(),
        durationSeconds=round(time.monotonic() - clock, 1),
        sizeBytes=archive.stat().st_size,
        contentBytes=content,
        archive=archive.name,
        warnings=lost_line_photos(root, changed),
        archiveSha256=written.sha256.hexdigest(),
        skippedFiles=skipped["files"],
        **totals(expected),
    )
    if requested_by:
        record["requestedBy"] = requested_by
    data_names.write_json(root, Path(_backup_folder(root).name) / BACKUP_STATUS, record)
    record_backup(root, record)
    if outside:
        print(f"재확인 필요 · 사전 학습 가중치 폴더 {outside} 항목은 데이터 폴더 밖에 있어 백업에 포함하지 않았습니다. "
              "이 폴더를 따로 보관하십시오. 복원한 서버에 이 폴더가 없으면 그 가중치로 학습한 운영 모델의 지정이 해제됩니다.")
    return dict(record, skipped=skipped)


def _names_no_decision(ledger):
    if ledger.is_symlink() or not ledger.is_file():
        return False
    with closing(sqlite3.connect(ledger.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        return _without_decisions(db, ledger) is not None


def lost_line_photos(root, changed=None):
    """Line records waiting for a person, rejected or decided whose photo is gone or is another one now. The copy is
    still complete as a copy, so this is said and does not stop it. ``changed``: what the copying found. Without it
    the photos are read."""
    from backend.api.v2.line_originals import lost

    warnings = []
    homes = {path.parent for name in ("line-decisions.sqlite", *LINE_FOLDERS.values())
             for path in (root / "projects").glob(f"*/v2/{name}")}
    for home in sorted(homes):
        try:
            if _names_no_decision(home / "line-decisions.sqlite"):
                continue  # ``inventory`` has said so: no record here can miss its photo
            missing = lost(home, None if changed is None else changed.get(home, set()))
        except (OSError, sqlite3.Error):
            missing = None
        if missing is None or missing:
            try:
                manifest = json.loads((home.parent / "project.json").read_bytes())
                project = f"{manifest['name']} ({manifest['id']})"
            except (OSError, ValueError, KeyError, TypeError):
                project = home.parent.name
            warnings.append(dict(kind="line_photos_missing", project=project,
                                 count=None if missing is None else len(missing), decisions=(missing or [])[:100]))
    return warnings


def warning_text(item):
    if item["count"] is None:
        return f"재확인 필요 · 프로젝트 {item['project']} · 라인 사진의 보관 기록을 읽지 못해 빠진 사진이 있는지 확인하지 못했습니다."
    rest = item["count"] - len(item["decisions"])
    return (f"재확인 필요 · 프로젝트 {item['project']} · 재검·불합격이거나 사람이 판정한 라인 기록 {item['count']:,}건의 보관한 "
            f"사진이 없거나 검사 당시와 다릅니다. 부품을 직접 확인하십시오. 결정 번호: {', '.join(item['decisions'])}"
            + (f" 외 {rest:,}건" if rest else ""))


def totals(projects):
    return dict(
        projects=len(projects),
        photos=sum(item["photos"] for item in projects.values()),
        models=sum(item["models"] for item in projects.values()),
        decisions=sum(item["decisions"] for item in projects.values()),
    )


def record_backup(root, record):
    """A failed lock attempt can be logged concurrently with the active backup."""
    import fcntl

    folder = _backup_folder(root)
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        path = folder / BACKUP_HISTORY
        try:
            history = read_backup_metadata(root, BACKUP_HISTORY)
            if history is None:
                history = []
            if not isinstance(history, list):
                raise ValueError("백업 기록 목록이 아닙니다.")
        except (ValueError, RecursionError):
            # Keep the original bytes for the administrator and report the discontinuity.
            os.link(path.name, f"history-unreadable-{time.time_ns()}.json", src_dir_fd=fd, dst_dir_fd=fd,
                    follow_symlinks=False)
            record = dict(record, historyGap=True)
            history = []
        if record["result"] != "unconfirmed" and record.get("startedAt"):
            for index, item in enumerate(history):
                if (isinstance(item, dict) and item.get("result") == "unconfirmed"
                        and item.get("startedAt") == record["startedAt"] and item.get("kind") == record["kind"]):
                    if item.get("historyGap"):
                        record = dict(record, historyGap=True)
                    del history[index]
                    break
        data_names.write_json(root, Path(folder.name) / path.name, [record, *history][:BACKUP_HISTORY_LIMIT])
    finally:
        os.close(fd)


def backup_history_info(root):
    try:
        history = read_backup_metadata(root, BACKUP_HISTORY)
    except (OSError, ValueError, RecursionError):
        return [], True
    if history is None:
        return [], False
    if not isinstance(history, list):
        return [], True
    rows = [row for row in history if isinstance(row, dict)]
    return rows, len(rows) != len(history) or any(row.get("historyGap") for row in rows)


def backup_history(root):
    return backup_history_info(root)[0]


NAMED_ROWS = 20   # of one ledger, in the output of a restore


def _decision_times(root, count):
    """First decision times across the same projects and records as the receipt, including trials."""
    from backend import team_photo_inventory
    from backend.api.v2 import record_recovery
    from backend.api.v2.operation_trends import decision_time_utc

    latest, seen, undated = None, 0, 0
    if count:
        for project in team_photo_inventory.project_manifests(root / "projects"):
            store = project.parent / "v2/line-decisions.sqlite"
            if not store.exists():
                continue
            with closing(sqlite3.connect(store.as_uri() + "?mode=ro", uri=True)) as db:
                if _without_decisions(db, store):
                    continue

                record_recovery.as_text(db, store.parent)   # one that is no UTF-8 has no date, like any that cannot be read
                for at, body in db.execute("select at,body from decisions"):
                    seen += 1
                    try:
                        stamp = decision_time_utc(at)
                        if stamp != decision_time_utc(json.loads(body)["time"]):
                            raise ValueError("판정 시각 불일치")
                    except (ValueError, KeyError, TypeError, OverflowError, RecursionError):
                        undated += 1
                        continue
                    if latest is None or stamp > latest:
                        latest = stamp
    if seen != count:
        raise ValueError("재확인 필요 · 복원한 판정 수 불일치")
    return (latest.isoformat() if latest and not undated else None), undated


def _unreadable_records(root):
    """One line for every ledger with rows that cannot be read. They do not hold the restore up: the first start sets each
    aside, and until a person has decided no pass stands on it (``record_recovery``)."""
    from backend.api.v2 import record_recovery

    lines = []
    for store in sorted(_decision_stores(root)):
        if not store.is_file():
            continue
        with closing(sqlite3.connect(store.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            record_recovery.as_text(db, store.parent)
            if not {"id", "body"} <= {row[1] for row in db.execute("pragma table_info(decisions)")}:
                continue
            found = [str(key).removeprefix(record_recovery.NO_TEXT) for key, in db.execute(
                f"select id from decisions where {record_recovery.UNREADABLE} order by rowid")]
        if found:
            place = "공용 결정 기록" if store.parent == root else f"프로젝트 {store.parent.parent.name}"
            more = f" 외 {len(found) - NAMED_ROWS}건" if len(found) > NAMED_ROWS else ""
            lines.append(f"재확인 필요 · {place} · 읽을 수 없는 결정 기록 {len(found)}건 · {', '.join(found[:NAMED_ROWS])}{more} · "
                         "복원은 계속했습니다. 서버를 처음 시작할 때 이 기록을 따로 보관하고, 검사 기록으로 다시 만들 수 없으면 "
                         "재검으로 둡니다. 해당 판정을 확인하십시오.")
    return lines


def _record_restore(root, archive_sha256, actual, model_files_checked=None, reset_items=None, *, access, photos_verified=None,
                    snapshot_at=None, decisions_verified=False, stores_verified=False, newer=False):
    warnings = lost_line_photos(root)
    for item in warnings:
        print(warning_text(item))
    verified = model_files_checked is not None
    counts = totals(actual)
    latest, undated = _decision_times(root, counts["decisions"]) if decisions_verified else (None, None)
    receipt = dict(finishedAt=datetime.now(timezone.utc).isoformat(), verified=verified,
                   archiveSha256=archive_sha256, snapshotAt=snapshot_at, decisionFilesVerified=decisions_verified,
                   latestDecisionAt=latest, undatedDecisions=undated, storesVerified=stores_verified,
                   newerThanServer=newer, access=restored_access.for_receipt(access),
                   modelFiles=model_files_checked, photosVerified=photos_verified,
                   resetItems=reset_items, warnings=warnings, **counts)
    data_names.write_json(root, Path(_backup_folder(root).name) / RESTORE_STATUS, receipt)


def human_size(size):
    # Match the storage page, including round-half-up at display precision.
    if size < 1024:
        return f"{size:,} B"
    if size < 1024**2:
        return f"{(size + 512) // 1024:,} KiB"
    if size < 1024**3 and size >= 10 * 1024**2:
        return f"{(size + 1024**2 // 2) // 1024**2:,} MiB"
    unit, label = (1024**2, "MiB") if size < 1024**3 else (1024**3, "GiB")
    tenths = (size * 10 + unit // 2) // unit
    return f"{tenths // 10:,}.{tenths % 10} {label}"


def human_duration(seconds):
    seconds = max(0, round(seconds))
    minutes, rest = divmod(seconds, 60)
    return f"{minutes}분 {rest}초" if minutes else f"{rest}초"


def backup_summary(record):
    return (
        f"백업 완료 · {record['archive']} · 크기 {human_size(record['sizeBytes'])} · "
        f"프로젝트 {record['projects']:,}개 · 사진 {record['photos']:,}장 · 모델 {record['models']:,}개 · "
        f"판정 {record['decisions']:,}건 · 소요 {human_duration(record['durationSeconds'])}\n"
        f"SHA-256 · {record['archiveSha256']} · 이 값을 백업 파일과 다른 곳에 적어 두고 복원할 때 deploy/restore의 두 번째 값으로 지정하십시오."
    )


def skipped_notice(skipped):
    """Printed after a backup and after a restore. Empty when everything in the data folder was the product's."""
    if not skipped or not skipped.get("entries"):
        return ""
    more = f" 외 {skipped['entries'] - len(skipped['names']):,}개" if skipped["entries"] > len(skipped["names"]) else ""
    return (f"백업에 넣지 않음 · 제품이 만든 자료로 확인되지 않은 파일 {skipped['files']:,}개 · "
            f"{', '.join(skipped['names'])}{more} · 필요한 파일이면 따로 보관하십시오.")


def _can_be_opened(root, for_return):
    """A return gives the data back to the version that made it."""
    if not for_return:
        line_records.refuse(root, line_records.RESTORE)


def restore_legacy(root, archive_sha256, *, acknowledged=False, for_return=False):
    # Manual tar archives used a top-level data directory. Upgrade archives used ".".
    if not (root / "projects").is_dir():
        children = [path for path in root.iterdir() if path.name != INCOMPLETE and not beside_the_data(path.name)]
        if len(children) != 1 or not (children[0] / "projects").is_dir():
            raise ValueError("팀 데이터 저장소를 찾을 수 없습니다.")
        wrapper = children[0]
        with tempfile.TemporaryDirectory(dir=root) as temp:
            inner = Path(temp) / "data"
            wrapper.rename(inner)
            for child in inner.iterdir():
                child.rename(root / child.name)
    _can_be_opened(root, for_return)
    migrate(root, old_root(root), restore=True)
    dropped = _drop_subscriptions(root)
    _end_sign_ins(root)
    _distrust_derived(root)
    if not for_return:  # the service can still issue decisions until the exchange
        restore_notices.apply(root)
    actual = inventory(root)
    access = restored_access.collect(root, None)
    _record_restore(root, archive_sha256, actual, access=access)
    print("재확인 필요 · 구형 백업에는 수량과 해시 비교 기준이 없습니다. 사진, 모델, 판정, 계정과 권한을 비교하지 않았습니다.")
    print(SIGN_IN_NOTICE)
    print(f"관리자 계정 · {_administrators(account_summary(root))} · 원래 서버의 관리자와 같은지 확인하십시오.")
    for pid, item in actual.items():
        print(
            f"{pid} 열림 · 사진 {item['photos']} · 이름표 {item['labels']} · 모델 {item['models']} · 판정 {item['decisions']}"
        )
    notices = [*_unreadable_records(root), _newer_decisions(None, for_return=for_return), *restored_access.told(access), *_reenter(None, dropped)]
    _review_pretrained(root, archive_sha256, None, acknowledged, notices)
    return notices


def _reset_item(item):
    kind = item.get("kind")
    if kind == "secret_rows":
        return "assistant" if item.get("path") == "assistant/assistant.sqlite" else "webhook"
    if kind == "private_key":
        return "tls"
    if item.get("path") == f"assistant/{SUBSCRIPTIONS}":
        return "subscription"
    return "service"


WITHHELD_NOTICE = {
    "mail": "메일 중계 서버 암호({path})를 제외했습니다. 서비스 환경의 MODU_SMTP_PASSWORD_FILE이 가리키는 파일을 다시 만드십시오.",
    "sso": "사내 계정 로그인의 클라이언트 암호({path})를 제외했습니다. 서비스 환경의 MODU_OIDC_CLIENT_SECRET_FILE이 가리키는 파일을 다시 만드십시오.",
    "tls": "개인 키 {path} 파일은 백업에서 제외했습니다. 원래 서버의 키를 같은 위치에 다시 두십시오. HTTPS 인증서의 개인 키가 없으면 서버가 시작하지 않습니다.",
    "service": "비밀 파일 또는 폴더 {path} 항목을 제외했습니다. 서비스 설정에서 지정한 위치에 필요한 파일을 두십시오.",
    "assistant": "{path}에서 도우미 키를 제외했습니다. 도우미 설정에서 키를 다시 저장하고 연결을 시험하십시오.",
    "subscription": "{path}의 개인 도우미 구독 연결을 제외했습니다. 개인 구독을 쓰던 구성원은 각자 도우미 설정에서 개인 구독을 다시 연결해야 합니다.",
    "webhook": "{path}에서 판정 통보 주소와 서명 암호를 제외했습니다. 주소를 다시 저장하고 새 서명 암호를 수신 시스템에 등록한 뒤 ‘시험 전송’을 눌러 시험 통보가 수신 서버에 도착했는지 확인하십시오.",
}


RESTORED = "복원 완료 · 서비스 시작 후 검사 화면에서 실시간 검사를 다시 시작하십시오."
REENTER = "다음은 백업에 들어 있지 않습니다. 서비스를 시작하기 전에 준비하십시오."
REENTER_UNKNOWN = ("재확인 필요 · 이 백업에는 제외한 비밀 항목의 기록이 없습니다. HTTPS 개인 키, 도우미 키, 메일 중계 서버 암호, "
                   "사내 계정 로그인의 클라이언트 암호와 판정 통보 주소가 남아 있는지 확인하고 없으면 다시 준비하십시오.")
REENTER_OUTSIDE = ("별도 준비 · 서비스 환경 파일과 데이터 폴더 밖에 둔 HTTPS 인증서·개인 키는 어느 백업에도 들어 있지 않습니다. "
                   "새 서버로 옮길 때는 따로 준비하십시오.")


def _reenter(withheld, dropped):
    """The last lines of a restore: what the backup did not hold and the administrator has to supply again."""
    yield REENTER
    if withheld is None:
        yield REENTER_UNKNOWN
    for item in withheld or ():
        kind = item.get("secret")
        notice = WITHHELD_NOTICE[kind if kind in ("mail", "sso") else _reset_item(item)]
        yield "재설정 필요 · " + notice.format(path=item.get("path"))
    if dropped:
        yield SUBSCRIPTION_NOTICE
    yield REENTER_OUTSIDE


def check_members(tar):
    """Refuse an archive entry a backup never writes: absolute or parent paths, devices, FIFOs, outside links. Returns the
    text of the manifest (None: an old archive), which is the last entry and is read here on the way."""
    from pathlib import PurePosixPath

    manifest = None
    for item in tar:
        name = PurePosixPath(item.name)
        if INCOMPLETE in name.parts or AWAITING in name.parts:
            raise ValueError("백업 파일에 복원 중단 표시가 들어 있어 복원할 수 없습니다.")
        if name.parts and name.parts[0] != "lost+found" and beside_the_data(name.parts[0]):
            raise ValueError(f"백업 파일에 되돌리기가 보존한 자료가 들어 있어 복원할 수 없습니다 · {item.name[:200]}")
        if name.is_absolute() or ".." in name.parts or not (item.isfile() or item.isdir() or item.issym()
                                                             or item.islnk()):
            raise ValueError(f"백업 파일의 항목을 복원할 수 없습니다 · {item.name[:200]}")
        if item.issym() or item.islnk():
            target = PurePosixPath(item.linkname)
            base = name.parent if item.issym() else PurePosixPath()
            if INCOMPLETE in target.parts or target.is_absolute() or ".." in (base / target).parts:
                raise ValueError(f"백업 파일의 링크가 데이터 폴더 밖을 가리킵니다 · {item.name[:200]}")
        if item.isfile() and name == PurePosixPath(MANIFEST):
            manifest = tar.extractfile(item).read()
    return manifest


def _restore_prefix(root):
    # Use a literal prefix. A path chosen by the administrator is not a glob.
    return ".team-restore-" + hashlib.sha256(os.fsencode(root.resolve())).hexdigest()[:16] + "-"


def _restore_mark(root, folder):
    # Renames preserve the directory identity. A marker copied to another folder is not ours.
    return f"restore in progress\n{_restore_prefix(root)}{folder.stat().st_ino}\n".encode()


def _interrupted(root, folder):
    if folder.is_symlink() or not folder.is_dir():
        return False
    marker = folder / INCOMPLETE
    try:
        info = marker.lstat()
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 128:
        return False
    with os.fdopen(os.open(marker, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
        mark = stream.read(129)
    if mark == _restore_mark(root, folder):
        return True
    # Earlier restores used this exact marker in a private directory at the requested path.
    return folder == root and mark == b"restore in progress\n" and stat.S_IMODE(folder.stat().st_mode) == 0o700


def _empty(folder):
    # Keep the marker until the data is gone so the next attempt can recognize a second interruption, too.
    for child in folder.iterdir():
        if child.name == INCOMPLETE or beside_the_data(child.name):
            continue
        if not child.is_symlink() and child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()
    (folder / INCOMPLETE).unlink()


def _clear_stage(folder):
    # The service never opens this retired name.
    _empty(folder)
    folder.rmdir()


def is_mount(folder):
    return folder.is_dir() and not folder.is_symlink() and (
        os.path.ismount(folder) or str(folder.resolve()) in mount_points())


def _retire_interrupted(root):
    # Never unlink a restore marker while a partially deleted installation is at the service path.
    with data_lock(root):
        if not _interrupted(root, root):
            raise ValueError("복원 중단 표시를 확인하지 못했습니다. 기존 폴더를 보존하고 새 경로를 지정하십시오.")
        if is_mount(root):
            _empty(root)
            return
        retired = Path(tempfile.mkdtemp(dir=root.parent, prefix=_restore_prefix(root)))
        os.replace(root, retired)
        _sync_directory(root.parent)
        _clear_stage(retired)


def _mark_restore(root, folder):
    marker = folder / INCOMPLETE
    with marker.open("xb") as stream:
        stream.write(_restore_mark(root, folder))
        stream.flush()
        os.fsync(stream.fileno())
    _sync_directory(folder)


def begin_restore(root):
    """Publish a private, marked folder in a single directory operation with the parent locked.

    A mount point cannot be replaced by a rename. One without data is marked and filled where it is."""
    if root.is_symlink():
        raise ValueError("복원 대상에 바로 가기를 사용할 수 없습니다.")
    if is_mount(root):
        if (root / INCOMPLETE).is_file():
            _retire_interrupted(root)
        if any(not beside_the_data(child.name) for child in root.iterdir()):
            raise ValueError("복원 대상에 이미 자료가 있습니다. 비어 있는 마운트 폴더나 아직 없는 새 데이터 경로를 지정하십시오.")
        _mark_restore(root, root)
        return
    if root.exists():
        if (root / INCOMPLETE).is_file():
            _retire_interrupted(root)
        else:
            raise ValueError("복원 대상이 이미 있습니다. 아직 없는 새 데이터 경로를 지정하십시오.")
    prefix = _restore_prefix(root)
    for stale in root.parent.iterdir():
        if stale.name.startswith(prefix) and _interrupted(root, stale):
            _clear_stage(stale)
    stage = Path(tempfile.mkdtemp(dir=root.parent, prefix=prefix))
    os.chmod(stage, 0o700)
    _mark_restore(root, stage)
    os.rename(stage, root)
    _sync_directory(root.parent)


def finish_restore(root):
    (root / INCOMPLETE).unlink()
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def restore(root, archive, expected_sha256=None, *, acknowledged=False, earlier_clock=False, for_return=False):
    if expected_sha256 is not None:
        expected_sha256 = expected_sha256.strip().lower()
        if not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
            raise ValueError("SHA-256은 0부터 9와 a부터 f로 된 64자리로 지정하십시오. 백업할 때 출력한 값을 그대로 쓰십시오.")
    inside, target = archive.resolve(), root.resolve()
    if inside.is_relative_to(target) and not beside_the_data(inside.relative_to(target).parts[0]):
        raise ValueError("백업 파일이 복원 대상 안에 있습니다. 백업 파일과 분리된 새 경로에 복원하십시오.")
    # Serialize from admission until publication. A second command cannot distinguish a live restore
    # from a cut one by looking at the marker alone.
    with data_lock(root.parent, busy="같은 상위 폴더에서 다른 작업이 진행 중입니다. 완료 후 다시 확인하십시오."):
        notices = _restore_locked(root, archive, expected_sha256, acknowledged=acknowledged, earlier_clock=earlier_clock, for_return=for_return)
    print(RESTORED)
    for line in notices:
        print(line)


def _restore_locked(root, archive, expected_sha256, *, acknowledged=False, earlier_clock=False, for_return=False):
    if waiting := _awaiting(root, archive):
        if expected_sha256 not in (None, waiting["archiveSha256"]):
            raise ValueError("백업 파일의 SHA-256이 지정한 값과 다릅니다.")
        with data_lock(root):
            _review_pretrained(root, waiting["archiveSha256"], waiting.get("original"), acknowledged)
            finish_restore(root)
        return waiting.get("notices", [])
    begun = False
    try:
        with archive.open("rb") as source:
            before = os.fstat(source.fileno())
            archive_sha256 = hashlib.file_digest(source, "sha256").hexdigest()
            if expected_sha256 not in (None, archive_sha256):
                raise ValueError(f"백업 파일의 SHA-256이 지정한 값과 다릅니다. 파일 {archive_sha256}, 지정한 값 {expected_sha256}. "
                                 "다른 백업이거나 옮기는 동안 바뀐 파일입니다.")
            source.seek(0)
            with tarfile.open(fileobj=source) as tar:
                _check_clock(check_members(tar), earlier_clock)
                begin_restore(root)
                begun = True
                tar.extractall(root, filter="data")
            after = os.fstat(source.fileno())
            if (before.st_size, before.st_ctime_ns) != (after.st_size, after.st_ctime_ns):
                raise ValueError("복원 중 백업 파일이 바뀌었습니다. 파일을 대조한 뒤 다시 복원하십시오.")
        if not (root / MANIFEST).exists():
            notices = restore_legacy(root, archive_sha256, acknowledged=acknowledged, for_return=for_return)
            finish_restore(root)
            return notices
        manifest = json.loads((root / MANIFEST).read_bytes())
        if manifest["version"] not in READABLE:
            raise ValueError("지원하지 않는 백업 버전")
        newer = _check_product(manifest)
        altered = _altered_store(root, manifest)
        if model_files(root) != manifest["model_files"]:
            raise ValueError("재확인 필요 · 복원한 모델 파일 SHA-256 불일치")
        decisions_verified = _verify_decision_files(root, manifest)
        snapshot_at = manifest.get("snapshot_at")
        if decisions_verified:
            from backend.api.v2.operation_trends import decision_time_utc

            try:
                snapshot_at = decision_time_utc(snapshot_at).isoformat()
            except (ValueError, OverflowError) as exc:
                raise ValueError("재확인 필요 · 백업 기준 시각을 확인할 수 없습니다.") from exc
        # Compare the account store as archived, before path translation touches it.
        compared_accounts = "accounts" in manifest  # backups made before the summary existed do not have it
        found_accounts = account_summary(root)
        if compared_accounts and found_accounts != manifest["accounts"]:
            raise ValueError("재확인 필요 · 계정·권한 불일치 · 계정 수, 관리자, 비밀번호 해시 또는 프로젝트 역할이 "
                             "백업할 때와 다릅니다. 백업 파일을 원본과 대조하십시오.")
        if altered:
            raise ValueError(f"재확인 필요 · 기록 저장소 SHA-256 불일치 · {altered}")
        _can_be_opened(root, for_return)
        migrate(root, manifest["root"], restore=True)
        dropped = _drop_subscriptions(root)
        _end_sign_ins(root)
        _distrust_derived(root)
        waiting = _hold_notifications(root, manifest)
        if not for_return:  # the service can still issue decisions until the exchange
            restore_notices.apply(root)
        from backend.api.v2 import drift_gate
        drift_gate.restored(root / "projects", snapshot_at)   # no input passes by itself before new photos were checked
        actual = inventory(root)
        for pid in actual.keys() | manifest["projects"].keys():
            expected = manifest["projects"].get(pid, {})
            found = actual.get(pid, {})
            if "photoInventory" in expected and expected["photoInventory"] != found.get("photoInventory"):
                raise ValueError(f"재확인 필요 · 프로젝트 {pid} · 사진 목록 SHA-256 불일치")
            for field in ("photos", "labels", "models", "decisions", "hashes"):
                if found.get(field) != expected.get(field):
                    raise ValueError(f"재확인 필요 · 프로젝트 {pid} · {field} 불일치")
            if "access" in expected and expected["access"] != found.get("access"):
                raise ValueError(f"재확인 필요 · 프로젝트 {pid} · 접근 설정과 역할 불일치")
        if weights(root) != manifest["weights"]:
            raise ValueError("재확인 필요 · 설치 가중치 SHA-256 불일치")
        for pid, item in actual.items():
            print(
                f"{pid} 일치 · 사진 {item['photos']} · 이름표 {item['labels']} · 모델 {item['models']} · 판정 {item['decisions']} · 모델 해시 {len(item['hashes'])}개"
            )
        if compared_accounts and found_accounts is None:
            print("계정 저장소 없음 · 로그인 없이 쓰는 설치의 백업입니다. 프로젝트 접근 설정과 역할을 비교했습니다.")
        elif compared_accounts:
            print(f"계정과 권한 일치 · 계정 {found_accounts['accounts']}개 · 관리자, 비밀번호 해시, 사내 계정 연결, "
                  "프로젝트 접근 설정과 역할을 비교했습니다.")
        else:
            print("재확인 필요 · 계정·권한 비교 기준이 없는 이전 형식의 백업입니다. 계정, 관리자, 프로젝트 접근 설정과 "
                  "역할은 비교하지 않았습니다.")
        print(f"관리자 계정 · {_administrators(found_accounts)} · 원래 서버의 관리자와 같은지 확인하십시오.")
        compared = ["프로젝트별 사진·이름표·모델·판정 수량", "모델 파일과 설치 가중치 SHA-256"]
        not_compared = ["썸네일 등 다시 만드는 파일", "백업에서 제외한 비밀 항목"]
        recorded = ["검사 기록", "감사 기록", "표시 이름", "작업 원장", "도우미 대화 기록"]
        if altered is None:
            not_compared = [*recorded, *not_compared]
            print("재확인 필요 · 검사 기록과 감사 기록의 비교 기준이 없는 이전 형식의 백업입니다. 원본과 대조하십시오.")
        else:
            compared.append(f"{'·'.join(recorded)} 저장소 {len(manifest['stores'])}개의 SHA-256")
        if newer is None:
            print("재확인 필요 · 백업을 만든 제품과 이 서버의 제품 중 하나의 커밋을 알 수 없어 버전의 앞뒤를 확인하지 못했습니다. "
                  "이 서버가 백업을 만든 서버보다 이전 버전이 아닌지 확인하십시오.")
        if compared_accounts:
            compared += ["계정 수·관리자·비밀번호 해시·사내 계정 연결", "프로젝트 접근 설정과 역할"]
        else:
            not_compared = ["계정과 관리자", "프로젝트 접근 설정과 역할", *not_compared]
        print(f"비교한 항목 · {', '.join(compared)}")
        print(f"비교하지 않은 항목 · {', '.join(not_compared)}")
        excluded = manifest.get("withheld")
        print(SIGN_IN_NOTICE)
        categories = sorted({_reset_item(item) for item in excluded}) if excluded is not None else None
        if dropped and categories is not None and "subscription" not in categories:
            categories = sorted({*categories, "subscription"})
        if notice := skipped_notice(manifest.get("skipped")):
            print(notice)
        (root / MANIFEST).unlink()
        photos_verified = None
        if sum(p["photos"] for p in actual.values()):
            photos_verified = all("photoInventory" in p for p in manifest["projects"].values() if p["photos"])
            print("사진 목록과 파일 해시 일치" if photos_verified else "사진 목록의 해시 기록이 없습니다. 사진을 원본과 대조하십시오.")
        if sum(p["decisions"] for p in actual.values()):
            print("결정 기록 파일 해시 일치" if decisions_verified else "결정 기록 파일의 해시 기록이 없습니다. 원본과 대조하십시오.")
        # Read from the backup's own record even when nothing else in it could be compared.
        access = restored_access.collect(root, manifest.get("snapshot_at"))
        _record_restore(root, archive_sha256, actual, len(manifest["model_files"]), categories, access=access,
                        photos_verified=photos_verified, snapshot_at=snapshot_at, decisions_verified=decisions_verified,
                        stores_verified=altered is not None, newer=newer)
        notices = [*restored_access.told(access), *_reenter(excluded, dropped),
                   *_unreadable_records(root), _newer_decisions(snapshot_at, for_return=for_return)]
        if waiting:
            notices.append(f"판정 통보 보관 · 프로젝트 {len(waiting)}개의 새 통보는 주소와 서명 암호를 다시 등록할 때까지 보내지 않고 "
                           "보관하며, 등록하면 차례로 보냅니다. 더 이상 통보하지 않는 프로젝트는 판정 통보 화면에서 통보를 끝내십시오.")
        _review_pretrained(root, archive_sha256, manifest.get("pretrained_outside"), acknowledged, notices)
        finish_restore(root)
        return notices
    except PretrainedReview:
        raise
    except BaseException:
        if begun and _interrupted(root, root):
            _retire_interrupted(root)
        raise


@contextmanager
def interruptible_backup():
    """Unwind the archive writer on service stop, just as for a keyboard interrupt."""
    def stop(signum, frame):
        raise KeyboardInterrupt

    # Non-interactive launchers can pass SIGINT through as ignored.
    previous = {sig: signal.signal(sig, stop) for sig in (signal.SIGINT, signal.SIGTERM)}
    try:
        yield
    except KeyboardInterrupt:
        raise InterruptedError(
            "백업이 중단되었습니다. 완료 여부를 확인하고 새 파일 이름으로 다시 백업하십시오."
        ) from None
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)


def main():
    parser = argparse.ArgumentParser()
    # check: can this release back up that data folder with this Python? Run by deploy/upgrade before it stops anything.
    parser.add_argument("action", choices=["backup", "restore", "migrate", "check"])
    parser.add_argument("root", type=Path)
    parser.add_argument("archive", type=Path, nargs="?")
    parser.add_argument("sha256", nargs="?", help="restore: the archive's expected SHA-256, as printed by the backup")
    # deploy/backup-scheduled and deploy/upgrade name their runs so the storage screen can tell them apart.
    parser.add_argument("--kind", choices=BACKUP_KINDS, default=os.environ.get("MV_BACKUP_KIND") or "manual")
    parser.add_argument("--ack-pretrained-removal", action="store_true")
    parser.add_argument("--ack-earlier-clock", action="store_true")
    args = parser.parse_args()
    if args.action == "restore" and args.root.is_symlink():
        print("복원 실패 · 복원 대상에 바로 가기를 사용할 수 없습니다.", file=sys.stderr)
        sys.exit(1)
    root = args.root.resolve()
    os.umask(0o077)
    os.environ["VISION_AI_STUDIO_USER_DATA_DIR"] = str(root / "state")
    try:
        if args.action != "restore":
            # Keep older project-only folders eligible for backup and migration.
            if not root.is_dir():
                raise missing_folder(root)
            if not any(root.iterdir()):
                raise unprepared_folder(root)
        if args.action == "check":
            usable()
            ready_to_back_up(root)
        elif args.action == "migrate":
            with data_lock(root):
                data_names.look_over(root, leave=SKIP | {name.name for name in root.iterdir() if beside_the_data(name.name)})
                line_records.refuse(root, line_records.MOVE)
                migrate(root, old_root(root))
        else:
            if not args.archive:
                parser.error("백업 파일을 지정하십시오.")
            typed = Path(os.path.abspath(args.archive))
            archive = typed.resolve()
            if args.action == "backup":
                started = datetime.now(timezone.utc)
                requested_by = None
                if args.kind == "scheduled" and root.is_dir():
                    from backend.backup_schedule import take_request

                    requested_by = take_request(root, started)
                try:
                    if not archive.is_relative_to(root) and any(p.resolve().is_relative_to(root) for p in typed.parents):
                        raise ValueError(f"백업 파일의 경로가 데이터 폴더 안의 바로 가기를 거쳐 폴더 밖으로 나갑니다 · {typed} "
                                         "바로 가기를 지우거나 데이터 폴더 밖의 경로를 직접 지정하십시오.")
                    wait = backup_lock_wait()
                    with data_lock(root, busy=BACKUP_BUSY, wait=wait,
                                   waiting=BACKUP_WAITING.format(int(wait))), interruptible_backup():
                        result = backup(root, archive, args.kind, started=started, requested_by=requested_by)
                    print(backup_summary(result))
                    for item in result["warnings"]:
                        print(warning_text(item))
                    if notice := skipped_notice(result["skipped"]):
                        print(notice)
                except Exception as exc:
                    if root.is_dir() and not (root / INCOMPLETE).exists():
                        try:
                            from backend.api.v2.original_verification import OriginalIntegrityError

                            failure = dict(
                                result="failed", kind=args.kind, startedAt=started.isoformat(),
                                finishedAt=datetime.now(timezone.utc).isoformat(), error=str(exc)[:500],
                            )
                            if requested_by:
                                failure["requestedBy"] = requested_by
                            if isinstance(exc, OriginalIntegrityError):
                                failure["photoProjectId"] = exc.project_id
                            record_backup(root, failure)
                        except OSError:
                            pass
                    raise
            else:
                if root.exists() and not (root / INCOMPLETE).is_file() and not is_mount(root):
                    if root.is_dir() and not any(root.iterdir()):
                        raise unprepared_folder(root)
                    raise ValueError("복원 대상이 이미 있습니다. 아직 없는 새 데이터 경로를 지정하십시오.")
                restore(root, archive, args.sha256, acknowledged=args.ack_pretrained_removal, earlier_clock=args.ack_earlier_clock)
    except PretrainedReview as exc:
        print(exc, file=sys.stderr)
        sys.exit(3)
    except Exception as exc:
        print(f"{'복원' if args.action == 'restore' else '백업·이관'} 실패 · {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
