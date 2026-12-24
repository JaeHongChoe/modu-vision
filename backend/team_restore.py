"""Offline backup and root binding for the team server's installation-owned stores."""

import argparse
from datetime import datetime, timezone
from contextlib import closing, contextmanager
import hashlib
import io
import json
import os
from pathlib import Path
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

MANIFEST = ".team-backup.json"
# Present from the first byte of a restore until its last check passes. A server refuses to start on a folder
# that has it, and a new restore to the same folder removes the cut attempt first.
INCOMPLETE = ".team-restore-incomplete"
# A complete and compared restore that waits for the administrator's answer about pretrained weights. It keeps
# INCOMPLETE, so no server starts on it, and names the archive that the same command may continue with.
AWAITING = ".team-restore-awaiting.json"
# Secrets stay with the installation, never in a backup: secret files named by the service environment, the
# conventional secrets folder, any PEM private key (the TLS key lives in the data folder by default), and the
# secret columns of these stores. Restore lists what has to be entered again.
SECRET_FILE_ENV = ("MODU_SMTP_PASSWORD_FILE", "MODU_OIDC_CLIENT_SECRET_FILE")
SECRET_STORES = {
    "assistant/assistant.sqlite": (("settings", "update settings set secret=null where secret is not null"),
                                   ("local_secret", "delete from local_secret")),
    "line-decisions.sqlite": (("hook", "delete from hook"), ("hook_actor", "delete from hook_actor")),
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
SKIP = {"backups", "tmp", "admin-password", MANIFEST}
# Personal assistant subscription credentials, one folder per member (see assistant/subscription_sandbox.py).
SUBSCRIPTIONS = "assistant-subscriptions"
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


@contextmanager
def data_lock(root, *, busy=None, wait=0.0, waiting=None):
    """Exclusive installation lock, held through service shutdown or archiving.

    ``wait`` seconds: a server that was just stopped can still hold the lock while it shuts down.
    A caller that may follow a stop (backup) waits that long, saying so once, before giving up.
    """
    import fcntl

    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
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
        if folder.is_symlink() or path.is_symlink():
            raise OSError("백업 기록으로 연결된 파일은 읽을 수 없습니다.")
        info = path.stat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > 1024 * 1024:
            raise ValueError("백업 기록 파일을 읽을 수 없습니다.")
        with path.open("rb") as stream:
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


def migrate(root, old, restore=False):
    new = str(root)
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
                project, original, project, None, None, {}, use_version_source=True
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
            ):
                continue
            if path.suffix in {".sqlite", ".sqlite3", ".db"} and old != new:
                rebind_db(path, old, new)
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
                    value, Path(old) / project.relative_to(root), project, None, None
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
            project_archive._rebind_training_version_aliases(project, previous)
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
            new_scope = hashlib.sha256(f"{v2}:{folder.name}".encode()).hexdigest()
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
        if restore:
            with closing(sqlite3.connect(folders)) as db, db:
                # External paths belong to the target installation. Report them without probing the filesystem.
                for name, source, target in db.execute("select name,input,output from folders"):
                    for folder in (source, target):
                        if folder:
                            print(f"재확인 필요 · {name} · {folder}")
                if db.execute("select 1 from sqlite_schema where type='table' and name='roots'").fetchone():
                    if "pending" not in {row[1] for row in db.execute("pragma table_info(roots)")}:
                        db.execute("alter table roots add column pending integer not null default 0")
                    if db.execute("update roots set pending=1").rowcount:
                        print("승인 대기 · 관리 → 서버 폴더에서 복원한 경로를 확인하고 비밀번호로 다시 승인하십시오.")
    registry = root / "projects/.context.sqlite3"
    if registry.exists():
        with closing(sqlite3.connect(registry)) as db, db:
            tables = {r[0] for r in db.execute("select name from sqlite_schema where type='table'")}
            for table in ("project_locations", "projects"):
                if table not in tables:
                    continue
                for row, location in db.execute(f"select rowid,path from {table}").fetchall():
                    directory = Path(location)
                    if directory.parent == root / "projects":
                        db.execute(f"update {table} set path=? where rowid=?", (directory.name, row))
    if restore:
        settle(root)
    if not (root / BINDING).exists() or old != new:
        write_json(root / BINDING, {"root": new})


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
                if p.suffix.lower()
                in {".pt", ".pth", ".onnx", ".bin", ".xml", ".safetensors", ".ckpt", ".npz"}
            ]
            if models[key] and (folder / "recipe.json").is_file():
                files.append(folder / "recipe.json")
            if not files:
                raise ValueError(f"모델 파일 누락 · {pid} · {key}")
            hashes.update({str(p.relative_to(path.parent)): digest(p) for p in files})
        decisions = path.parent / "v2/line-decisions.sqlite"
        count = 0
        if decisions.is_symlink():
            raise ValueError("결정 기록 저장소는 바로 가기를 사용할 수 없습니다.")
        if decisions.exists():
            with closing(sqlite3.connect(decisions.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                count = db.execute("select count(*) from decisions").fetchone()[0]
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


def _mark_restored(root):
    """No record of the backup is raised to a pass here before a person has decided it, and every new notice stands above
    what the original server can have sent (``restored_passes``)."""
    from backend.api.v2 import record_recovery, restored_passes

    for path in sorted(_decision_stores(root)):
        if path.is_symlink() or not path.is_file():
            continue
        try:
            with closing(sqlite3.connect(path)) as db, db:
                record_recovery.as_text(db, path.parent)
                if {"id", "body"} <= {row[1] for row in db.execute("pragma table_info(decisions)")}:
                    restored_passes.mark(db, sorted((path.parent / "inspections").glob("*/run.sqlite")))
        except sqlite3.Error as exc:
            raise ValueError("재확인 필요 · 백업에 있던 판정을 표시하지 못했습니다.") from exc


NUMBERS_AHEAD = 10_000_000   # delivery numbers between the last one of the backup and the first one after the restore


def _renumber_notices(root):
    """New notices get numbers that the original server cannot have used after this backup was made.

    A receiver ignores a project and delivery number it has seen before. A restored server that counted on from the
    backup would repeat the numbers of the days since then, and those verdicts would be dropped without a word. The clock
    alone does not say how far to go: it can be behind the one the last numbers were made with."""
    for path in sorted(_decision_stores(root)):
        if path.is_symlink() or not path.is_file():
            continue
        try:
            with closing(sqlite3.connect(path)) as db, db:
                tables = {row[0] for row in db.execute("select name from sqlite_master where type='table'")}
                if not {"hook", "outbox", "sqlite_sequence"} <= tables or not db.execute("select 1 from hook").fetchone():
                    continue
                row = db.execute("select seq from sqlite_sequence where name='outbox'").fetchone()
                number = max((row[0] if row else 0) + NUMBERS_AHEAD, int(time.time()))
                db.execute("delete from sqlite_sequence where name='outbox'")
                db.execute("insert into sqlite_sequence(name,seq) values('outbox',?)", (number,))
        except sqlite3.Error as exc:
            raise ValueError("재확인 필요 · 판정 통보 번호를 갱신하지 못했습니다.") from exc


def _tell_again(root):
    """What a receiver was told after this backup is not known here (``notice_follow``).

    A record that it was last told as no pass is told again: it can have been told a pass since. One that it was told
    as a pass is not: the newer revision would overwrite a reject that it got since. A notice that waits as no pass gets
    a revision above everything the original server has sent, or the receiver would drop it as an older one. Every other
    waiting notice is marked, one that cannot be read too: what it says is known when it leaves, and as the pass it was it
    keeps its number (``decision_records._waited_pass``). The class of a sorting inspection is treated as a pass
    (``restored_passes.releases``). Not marked is one whose last attempt said that the part is no
    pass: that number has said something else. One that an earlier version queued without a number gets the lowest."""
    from backend.api.v2.decision_records import RESTORED

    passes = "('합격','OK')"

    def no_pass(verdict):
        return f"coalesce({verdict},'') not in {passes} and coalesce({verdict},'') not like '분류 · %'"

    for path in sorted(_decision_stores(root)):
        if path.is_symlink() or not path.is_file():
            continue
        try:
            with closing(sqlite3.connect(path)) as db, db:
                tables = {row[0] for row in db.execute("select name from sqlite_master where type='table'")}
                columns = {row[1] for row in db.execute("pragma table_info(outbox)")}
                otherwise = []
                if "notice_told" in tables and "sent" in columns:
                    otherwise = db.execute(f"""select o.id from outbox o join notice_told t on t.queued=o.id where t.sure=0
                        and {no_pass("t.verdict")} and o.sent is not null and o.sent<>?""", (RESTORED,)).fetchall()
                if "notice_told" in tables:
                    db.execute(f"update notice_told set sure=0 where verdict not in {passes}")
                    db.execute(f"""update notice_told set sure=1 where verdict in {passes}
                                   and coalesce(queued,0) not in (select id from outbox)""")
                if not {"outbox", "restored_revision"} <= tables:
                    continue
                lowest, = db.execute("select floor from restored_revision").fetchone()
                for column in ("revision integer", "sent text"):   # an outbox of an earlier version
                    if column.split()[0] not in columns:
                        db.execute(f"alter table outbox add column {column}")
                db.execute("create table if not exists decision_revisions(id text primary key, revision integer not null)")
                notices = """(select id as oid,json_extract(body,'$.decisionId') as decision
                              from (select id,case when json_valid(body) then body end as body from outbox)
                              where json_extract(body,'$.type') is null and json_extract(body,'$.decisionId') is not null)"""
                db.execute(f"""update outbox set revision=1 where revision is null and id in (
                    select max(oid) from {notices} where decision not in (select id from decision_revisions) group by decision)""")
                # Only for those: one that has a number and no decision is a damaged one (``unread_notices``).
                db.execute(f"""insert or ignore into decision_revisions select decision,1 from {notices}
                               where oid in (select id from outbox where revision=1)""")
                db.execute("""update outbox set sent=? where case when json_valid(body)
                              then json_extract(body,'$.type') end is null""", (RESTORED,))
                db.executemany("update outbox set sent='' where id=?", otherwise)
                waiting = db.execute(f"""select n.oid,r.rowid,r.revision from (select id as oid,revision,
                        case when json_valid(body) then body end as body from outbox) n
                    join decision_revisions r on r.id=json_extract(n.body,'$.decisionId') and r.revision=n.revision
                    join decisions d on d.id=r.id
                    where json_extract(n.body,'$.type') is null
                    and {no_pass("json_extract(n.body,'$.verdict')")}
                    and {no_pass("case when json_valid(d.body) then json_extract(d.body,'$.verdict') end")}
                    """).fetchall()
                for oid, row, revision in waiting:
                    revision = max(revision + 1, lowest)
                    db.execute("update decision_revisions set revision=? where rowid=?", (revision, row))
                    db.execute("update outbox set revision=? where id=?", (revision, oid))
        except sqlite3.Error as exc:
            raise ValueError("재확인 필요 · 다시 보낼 판정 통보를 기록하지 못했습니다.") from exc


def _now():
    return datetime.fromtimestamp(time.time(), timezone.utc)


def _shown_time(moment):
    return moment.astimezone().strftime("%Y-%m-%d %H:%M:%S (UTC%z)")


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


def _newer_decisions(snapshot_at):
    """What nobody can see in the restored data: the decisions made after the backup."""
    try:
        since = f"이 백업은 {_shown_time(datetime.fromisoformat(snapshot_at))}의 기록입니다."
    except (TypeError, ValueError, OverflowError):
        since = "이 백업에는 기준 시각이 기록되어 있지 않습니다. 백업 파일을 만든 시각을 기준으로 삼으십시오."
    return (f"확인 필요 · {since} 그 뒤에 내린 판정은 불합격을 포함해 이 서버에 없습니다. 판정 통보나 라인 응답을 받는 시스템에 "
            "그 뒤의 판정이 남아 있으면 그 판정이 더 새로운 것입니다. 그때부터 판정한 부품은 그 시스템의 기록으로 확인하십시오. "
            "그 부품의 사진은 이 서버에서 검사를 시작하기 전에 입력 폴더 밖으로 옮기고, 다시 올리거나 라인에서 다시 보내지 마십시오. "
            "이 서버에서 합격으로 나와도 그 시스템의 불합격은 그대로 유효합니다. "
            "복원한 뒤 입력 폴더마다 처음 검사를 시작할 때 이미 들어 있던 사진은 모두 사람의 확인을 기다립니다. "
            "그 뒤에 복사하거나 이름을 바꿔 넣은 사진 파일은 새 사진으로 보고 판정과 통보를 합니다. "
            f"이 서버의 시각은 {_shown_time(_now())}입니다. 실제 시각과 다르면 서비스를 시작하지 말고, 시각을 맞춘 뒤 새 폴더에 다시 복원하십시오.")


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


def _review_pretrained(root, archive_sha256, original, acknowledged):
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
        write_json(root / AWAITING, {"archiveSha256": archive_sha256, "original": original}, durable=True)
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


_PEM_BEGIN = re.compile(rb"-----BEGIN ((?:[A-Z0-9-]+ )*PRIVATE KEY)-----$")
_PEM_NEWLINE = re.compile(rb"[\r\n]|\\[rn]")  # Also scan JSON-escaped values in stored records.


def _private_key(path):
    # Both boundaries can be embedded in a binary store. Match the same key type
    # around at least one nonblank body line, without buffering the entire file.
    footer = None
    body = False
    pending = b""
    with path.open("rb") as stream:
        while chunk := stream.read(1 << 20):
            data = pending + chunk
            if not footer and b"-----BEGIN " not in data:
                pending = data[-len(b"-----BEGIN "):]
                continue
            lines = _PEM_NEWLINE.split(data)
            pending = lines.pop()
            for line in lines:
                header = _PEM_BEGIN.search(line.rstrip())
                if header:
                    footer = b"-----END " + header[1] + b"-----"
                    body = False
                elif footer and line.lstrip().startswith(b"-----END "):
                    if body and line.lstrip().startswith(footer):
                        return True
                    footer = None
                elif footer and line.strip():
                    body = True
            # An END line need not have a trailing newline. Keep enough of an
            # unfinished line for a split header, even after a long binary prefix.
            if footer and body and pending.lstrip().startswith(footer):
                return True
            if len(pending) > 256:
                if footer and pending[:-256].strip():
                    body = True
                pending = pending[-256:]
    return False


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
                    removed += target.execute(statement).rowcount
            target.commit()
            target.execute("vacuum into ?", (str(copy),))
        yield copy, removed


def _archive_tree(tar, root, folder, prefix):
    """Record exclusions and hash only the redacted copies of the decision stores."""
    withheld = []
    decision_files = {}
    named = set()
    for variable in SECRET_FILE_ENV:
        value = os.environ.get(variable, "").strip()
        if value:
            named.add(Path(value).resolve())
    _check_protected_links(root, named)
    for directory, dirs, files in os.walk(root, onerror=_scan_error):
        here = Path(directory)
        relative_dir = here.relative_to(root)
        if relative_dir == Path("."):
            dirs[:] = sorted(d for d in dirs if d not in SKIP and d != "secrets")
            for d in ("secrets",):
                if (root / d).is_dir():
                    withheld.append({"kind": "secret_folder", "path": d})
        else:
            tar.add(here, arcname=str(relative_dir), recursive=False)
            dirs.sort()
            if relative_dir == Path("assistant") and SUBSCRIPTIONS in dirs:
                # Each member's personal assistant subscription sign-in (refresh tokens) stays with that member.
                dirs.remove(SUBSCRIPTIONS)
                withheld.append({"kind": "secret_folder", "path": f"assistant/{SUBSCRIPTIONS}"})
        for child in dirs:
            linked = here / child
            if linked.is_symlink():
                tar.add(linked, arcname=str(linked.relative_to(root)), recursive=False)
        # An interrupted checkpoint may leave only the journal. Never archive its old pages.
        orphaned = set()
        for name in sorted(files):
            if relative_dir == Path(".") and name in SKIP:
                continue
            path = here / name
            relative = str(relative_dir / name) if relative_dir != Path(".") else name
            sidecar = next((relative.removesuffix(suffix) for suffix in ("-wal", "-shm", "-journal")
                            if relative.endswith(suffix) and _secret_store(relative.removesuffix(suffix))), None)
            if sidecar:
                if not (root / sidecar).exists() and sidecar not in orphaned:
                    withheld.append({"kind": "secret_rows", "path": sidecar})
                    orphaned.add(sidecar)
                continue
            if not path.is_symlink() and path.resolve() in named:
                if name == "line-decisions.sqlite" and _secret_store(relative):
                    raise ValueError("결정 기록 저장소와 비밀 파일의 위치가 같습니다. 설정을 확인하십시오.")
                withheld.append({"kind": "secret_file", "path": relative})
                continue
            statements = _secret_store(relative)
            if statements and path.is_file() and not path.is_symlink():
                with _scrubbed_copy(path, statements, folder, prefix) as (copy, removed):
                    if _private_key(copy):
                        raise ValueError(f"설정 저장소 {relative}에 개인 키가 남아 있습니다. 내용을 점검한 뒤 다시 백업하십시오.")
                    if name == "line-decisions.sqlite":
                        decision_files[relative] = digest(copy)
                    info = tar.gettarinfo(str(copy), arcname=relative)
                    info.mode, info.mtime = path.stat().st_mode & 0o7777, int(path.stat().st_mtime)
                    with copy.open("rb") as stream:
                        tar.addfile(info, stream)
                if removed:
                    withheld.append({"kind": "secret_rows", "path": relative})
                continue
            if not path.is_symlink() and path.is_file() and _private_key(path):
                if path.suffix.lower() in {".db", ".sqlite", ".sqlite3"} or relative_dir.parts[:1] in {
                    ("projects",), ("weights",),
                }:
                    raise ValueError(f"보관할 파일 {relative}에 개인 키가 있습니다. 내용을 점검한 뒤 다시 백업하십시오.")
                withheld.append({"kind": "private_key", "path": relative})
                continue
            tar.add(path, arcname=relative, recursive=False)
    return withheld, decision_files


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
    write_json(receipt, {"attempt": attempt}, durable=True)
    return f".backup-{attempt}-", receipt


def _backup_stage(name, prefix):
    # Only our temporary suffixes, never arbitrary user archives sharing the installation prefix.
    return name.startswith(prefix) and re.fullmatch(r"[a-z0-9_]{8}(?:\.sqlite(?:-journal|-wal|-shm)?)?",
                                                  name[len(prefix):]) is not None


def _decision_stores(root):
    projects = root / "projects"
    if projects.is_symlink():
        raise ValueError("프로젝트 폴더는 바로 가기를 사용할 수 없습니다.")
    yield root / "line-decisions.sqlite"
    if projects.is_dir():
        for project in projects.iterdir():
            if project.is_dir():
                if project.is_symlink() or (project / "v2").is_symlink():
                    raise ValueError("결정 기록 저장소의 폴더는 바로 가기를 사용할 수 없습니다.")
                yield project / "v2" / "line-decisions.sqlite"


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


def backup(root, archive, kind="manual", *, started=None):
    if any(os.path.lexists(root / mark) for mark in (INCOMPLETE, AWAITING)):
        raise ValueError("복원이 끝나지 않은 폴더입니다. 복원을 완료한 뒤 백업하십시오.")
    binding = root / BINDING
    if binding.is_symlink():
        raise ValueError("데이터 위치 기록 파일은 바로 가기를 사용할 수 없습니다.")
    if binding.exists() and old_root(root) != str(root.resolve()):
        raise ValueError(MIGRATE_REQUIRED)
    started = started or datetime.now(timezone.utc)
    clock = time.monotonic()
    if archive.is_relative_to(root) and not archive.is_relative_to(root / "backups"):
        raise ValueError("백업 파일은 데이터 외부 또는 backups 안에 저장하십시오.")
    if archive.parent == root / "backups" and archive.name in {
        BACKUP_HISTORY, BACKUP_STATUS, RESTORE_STATUS, "last-scheduled-failure", "upgrade.lock",
    }:
        raise ValueError("백업 기록과 다른 파일 이름을 지정하십시오.")
    if archive.exists():
        raise ValueError("백업 파일이 이미 있습니다. 다른 이름을 지정하십시오.")
    # Persist the start before taking inventory. Forced termination can't run a signal handler.
    record_backup(root, dict(result="unconfirmed", kind=kind, startedAt=started.isoformat()))
    snapshot_at = datetime.now(timezone.utc).isoformat()
    expected = inventory(root)
    accounts = account_summary(root)
    receivers, outside = _receivers(root), _outside_cache(root)
    # Publish the final name only after the archive is closed. A racing writer
    # cannot replace an existing backup. The partial file is named after this installation: a backup cut by a power
    # failure leaves one behind, and the next backup of the same installation (under the same data lock) removes it.
    prefix, receipt = _begin_staging(root, archive)
    with tempfile.NamedTemporaryFile(dir=archive.parent, prefix=prefix, delete=False) as out:
        stage = Path(out.name)
        try:
            with tarfile.open(fileobj=out, mode="w:gz", compresslevel=1) as tar:
                withheld, decision_files = _archive_tree(tar, root, archive.parent, prefix)
                check_members(tar.members)
                data = json.dumps(
                    dict(
                        version=1,
                        root=str(root),
                        snapshot_at=snapshot_at,
                        decision_files=decision_files,
                        projects=expected,
                        weights=weights(root),
                        model_files=model_files(root),
                        withheld=withheld,
                        receivers=receivers,
                        pretrained_outside=outside,
                        accounts=accounts,
                    )
                ).encode()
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
        archive=archive.name,
        **totals(expected),
    )
    write_json(_backup_folder(root) / BACKUP_STATUS, record, durable=True)
    record_backup(root, record)
    if outside:
        print(f"재확인 필요 · 사전 학습 가중치 폴더 {outside} 항목은 데이터 폴더 밖에 있어 백업에 포함하지 않았습니다. "
              "이 폴더를 따로 보관하십시오. 복원한 서버에 이 폴더가 없으면 그 가중치로 학습한 운영 모델의 지정이 해제됩니다.")
    return record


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
            os.link(path, folder / f"history-unreadable-{time.time_ns()}.json", follow_symlinks=False)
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
        write_json(path, [record, *history][:BACKUP_HISTORY_LIMIT], durable=True)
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


def _record_restore(root, archive_sha256, actual, model_files_checked=None, reset_items=None, *, photos_verified=None,
                    snapshot_at=None, decisions_verified=False):
    verified = model_files_checked is not None
    counts = totals(actual)
    latest, undated = _decision_times(root, counts["decisions"]) if decisions_verified else (None, None)
    receipt = dict(finishedAt=datetime.now(timezone.utc).isoformat(), verified=verified,
                   archiveSha256=archive_sha256, snapshotAt=snapshot_at, decisionFilesVerified=decisions_verified,
                   latestDecisionAt=latest, undatedDecisions=undated,
                   modelFiles=model_files_checked, photosVerified=photos_verified,
                   resetItems=reset_items, **counts)
    write_json(_backup_folder(root) / RESTORE_STATUS, receipt, durable=True)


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
        f"판정 {record['decisions']:,}건 · 소요 {human_duration(record['durationSeconds'])}"
    )


def restore_legacy(root, archive_sha256, *, acknowledged=False):
    # Manual tar archives used a top-level data directory. Upgrade archives used ".".
    if not (root / "projects").is_dir():
        children = [path for path in root.iterdir() if path.name != INCOMPLETE]
        if len(children) != 1 or not (children[0] / "projects").is_dir():
            raise ValueError("팀 데이터 저장소를 찾을 수 없습니다.")
        wrapper = children[0]
        with tempfile.TemporaryDirectory(dir=root) as temp:
            inner = Path(temp) / "data"
            wrapper.rename(inner)
            for child in inner.iterdir():
                child.rename(root / child.name)
    migrate(root, old_root(root), restore=True)
    dropped = _drop_subscriptions(root)
    _end_sign_ins(root)
    _distrust_derived(root)
    _mark_restored(root)
    _renumber_notices(root)
    _tell_again(root)
    actual = inventory(root)
    _record_restore(root, archive_sha256, actual)
    print(*_unreadable_records(root), _newer_decisions(None), sep="\n")
    print("재확인 필요 · 구형 백업에는 수량과 해시 비교 기준이 없습니다. 사진, 모델, 판정, 계정과 권한을 비교하지 않았습니다.")
    print(SIGN_IN_NOTICE)
    if dropped:
        print(SUBSCRIPTION_NOTICE)
    print(f"관리자 계정 · {_administrators(account_summary(root))} · 원래 서버의 관리자와 같은지 확인하십시오.")
    for pid, item in actual.items():
        print(
            f"{pid} 열림 · 사진 {item['photos']} · 이름표 {item['labels']} · 모델 {item['models']} · 판정 {item['decisions']}"
        )
    _review_pretrained(root, archive_sha256, None, acknowledged)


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
    "tls": "개인 키 {path} 파일은 백업에서 제외했습니다. 원래 서버의 키를 같은 위치에 다시 두십시오.",
    "service": "비밀 파일 또는 폴더 {path} 항목을 제외했습니다. 서비스 설정에서 지정한 위치에 필요한 파일을 두십시오.",
    "assistant": "{path}에서 도우미 키를 제외했습니다. 도우미 설정에서 키를 다시 저장하고 연결을 시험하십시오.",
    "subscription": "{path}의 개인 도우미 구독 연결을 제외했습니다. 개인 구독을 쓰던 구성원은 각자 도우미 설정에서 개인 구독을 다시 연결해야 합니다.",
    "webhook": "{path}에서 판정 통보 주소와 서명 암호를 제외했습니다. 주소를 다시 저장하고 새 서명 암호를 수신 시스템에 등록한 뒤 ‘시험 전송’을 눌러 시험 통보가 수신 서버에 도착했는지 확인하십시오.",
}


def check_members(tar):
    """Refuse an archive entry a backup never writes: absolute or parent paths, devices, FIFOs, outside links. Returns the
    text of the manifest (None: an old archive), which is the last entry and is read here on the way."""
    from pathlib import PurePosixPath

    manifest = None
    for item in tar:
        name = PurePosixPath(item.name)
        if INCOMPLETE in name.parts or AWAITING in name.parts:
            raise ValueError("백업 파일에 복원 중단 표시가 들어 있어 복원할 수 없습니다.")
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


def _mounted(folder):
    """Also for a volume on the same file system as its parent, which os.path.ismount cannot tell from a folder."""
    if os.path.ismount(folder):
        return True
    name = os.path.realpath(folder)
    for character in "\\ \t\n":
        name = name.replace(character, f"\\{ord(character):03o}")
    try:
        mounts = Path("/proc/self/mountinfo").read_text(encoding="utf-8", errors="surrogateescape")
    except OSError:
        return False
    return any(line.split(" ")[4] == name for line in mounts.splitlines())


def _clear_stage(folder):
    # The service never opens this retired name. Keep the marker until its data is gone so the next
    # attempt can recognize a second interruption, too.
    for child in folder.iterdir():
        if child.name == INCOMPLETE:
            continue
        if not child.is_symlink() and child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()
    (folder / INCOMPLETE).unlink()
    if not _mounted(folder):
        folder.rmdir()


def _retire_interrupted(root):
    # Never unlink a restore marker while a partially deleted installation is at the service path.
    with data_lock(root):
        if not _interrupted(root, root):
            raise ValueError("복원 중단 표시를 확인하지 못했습니다. 기존 폴더를 보존하고 새 경로를 지정하십시오.")
        if _mounted(root):
            _clear_stage(root)  # a volume cannot be renamed; the marker goes last here, too
            return
        retired = Path(tempfile.mkdtemp(dir=root.parent, prefix=_restore_prefix(root)))
        os.replace(root, retired)
        _sync_directory(root.parent)
        _clear_stage(retired)


def _mark_restore(root, folder):
    with (folder / INCOMPLETE).open("xb") as stream:
        stream.write(_restore_mark(root, folder))
        stream.flush()
        os.fsync(stream.fileno())
    _sync_directory(folder)


def _empty_volume(root):
    """A container's data folder is a mounted volume: it exists before anything is restored into it."""
    return _mounted(root) and not any(root.iterdir())


def begin_restore(root):
    """Publish a private, marked folder in a single directory operation with the parent locked."""
    if root.is_symlink():
        raise ValueError("복원 대상에 바로 가기를 사용할 수 없습니다.")
    if root.exists():
        if (root / INCOMPLETE).is_file():
            _retire_interrupted(root)
        elif not _empty_volume(root):
            raise ValueError("복원 대상이 이미 있습니다. 아직 없는 새 데이터 경로를 지정하십시오.")
        if _mounted(root):
            os.chmod(root, 0o700)
            _mark_restore(root, root)
            return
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


def restore(root, archive, *, acknowledged=False, earlier_clock=False):
    if archive.resolve().is_relative_to(root.resolve()):
        raise ValueError("백업 파일이 복원 대상 안에 있습니다. 백업 파일과 분리된 새 경로에 복원하십시오.")
    # Serialize from admission until publication. A second command cannot distinguish a live restore
    # from a cut one by looking at the marker alone.
    with data_lock(root.parent, busy="같은 상위 폴더에서 다른 작업이 진행 중입니다. 완료 후 다시 확인하십시오."):
        if waiting := _awaiting(root, archive):
            with data_lock(root):
                _review_pretrained(root, waiting["archiveSha256"], waiting.get("original"), acknowledged)
                finish_restore(root)
            return
        # Use one open file for the checks, extraction and the administrator's receipt, even if the path is replaced.
        with archive.open("rb") as source:
            before = os.fstat(source.fileno())
            with tarfile.open(fileobj=source) as tar:
                _check_clock(check_members(tar), earlier_clock)   # nothing is changed before
            source.seek(0)
            _restore_locked(root, source, before, acknowledged=acknowledged)


def _restore_locked(root, source, before, *, acknowledged=False):
    begin_restore(root)
    try:
        with tarfile.open(fileobj=source) as tar:
            tar.extractall(root, filter="data")
        source.seek(0)
        archive_sha256 = hashlib.file_digest(source, "sha256").hexdigest()
        after = os.fstat(source.fileno())
        if (before.st_size, before.st_ctime_ns) != (after.st_size, after.st_ctime_ns):
            raise ValueError("복원 중 백업 파일이 바뀌었습니다. 파일을 대조한 뒤 다시 복원하십시오.")
        if not (root / MANIFEST).exists():
            restore_legacy(root, archive_sha256, acknowledged=acknowledged)
            finish_restore(root)
            return
        manifest = json.loads((root / MANIFEST).read_bytes())
        if manifest["version"] != 1:
            raise ValueError("지원하지 않는 백업 버전")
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
        migrate(root, manifest["root"], restore=True)
        dropped = _drop_subscriptions(root)
        _end_sign_ins(root)
        _distrust_derived(root)
        waiting = _hold_notifications(root, manifest)
        _mark_restored(root)
        _renumber_notices(root)
        _tell_again(root)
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
        not_compared = ["표시 이름", "감사 기록", "작업 원장", "도우미 대화 기록", "썸네일 등 다시 만드는 파일",
                        "백업에서 제외한 비밀 항목"]
        if compared_accounts:
            compared += ["계정 수·관리자·비밀번호 해시·사내 계정 연결", "프로젝트 접근 설정과 역할"]
        else:
            not_compared = ["계정과 관리자", "프로젝트 접근 설정과 역할", *not_compared]
        print(f"비교한 항목 · {', '.join(compared)}")
        print(f"비교하지 않은 항목 · {', '.join(not_compared)}")
        excluded = manifest.get("withheld")
        for item in excluded or []:
            print("재설정 필요 · " + WITHHELD_NOTICE[_reset_item(item)].format(path=item.get("path")))
        if waiting:
            print(f"판정 통보 보관 · 프로젝트 {len(waiting)}개의 새 통보는 주소와 서명 암호를 다시 등록할 때까지 보내지 않고 "
                  "보관하며, 등록하면 차례로 보냅니다. 더 이상 통보하지 않는 프로젝트는 판정 통보 화면에서 통보를 끝내십시오.")
        print(*_unreadable_records(root), _newer_decisions(snapshot_at), sep="\n")
        print(SIGN_IN_NOTICE)
        if dropped:
            print(SUBSCRIPTION_NOTICE)
        categories = sorted({_reset_item(item) for item in excluded}) if excluded is not None else None
        if dropped and categories is not None and "subscription" not in categories:
            categories = sorted({*categories, "subscription"})
        (root / MANIFEST).unlink()
        photos_verified = None
        if sum(p["photos"] for p in actual.values()):
            photos_verified = all("photoInventory" in p for p in manifest["projects"].values() if p["photos"])
            print("사진 목록과 파일 해시 일치" if photos_verified else "사진 목록의 해시 기록이 없습니다. 사진을 원본과 대조하십시오.")
        if sum(p["decisions"] for p in actual.values()):
            print("결정 기록 파일 해시 일치" if decisions_verified else "결정 기록 파일의 해시 기록이 없습니다. 원본과 대조하십시오.")
        _record_restore(root, archive_sha256, actual, len(manifest["model_files"]), categories,
                        photos_verified=photos_verified, snapshot_at=snapshot_at, decisions_verified=decisions_verified)
        _review_pretrained(root, archive_sha256, manifest.get("pretrained_outside"), acknowledged)
        finish_restore(root)
    except PretrainedReview:
        raise  # complete and compared: kept, marked, for the administrator's answer
    except BaseException:
        if _interrupted(root, root):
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
    parser.add_argument("action", choices=["backup", "restore", "migrate"])
    parser.add_argument("root", type=Path)
    parser.add_argument("archive", type=Path, nargs="?")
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
        if args.action == "migrate":
            with data_lock(root):
                migrate(root, old_root(root))
        else:
            if not args.archive:
                parser.error("백업 파일을 지정하십시오.")
            typed = Path(os.path.abspath(args.archive))
            archive = typed.resolve()
            if args.action == "backup":
                started = datetime.now(timezone.utc)
                try:
                    if not archive.is_relative_to(root) and any(p.resolve().is_relative_to(root) for p in typed.parents):
                        raise ValueError(f"백업 파일의 경로가 데이터 폴더 안의 바로 가기를 거쳐 폴더 밖으로 나갑니다 · {typed} "
                                         "바로 가기를 지우거나 데이터 폴더 밖의 경로를 직접 지정하십시오.")
                    wait = backup_lock_wait()
                    with data_lock(root, busy=BACKUP_BUSY, wait=wait,
                                   waiting=BACKUP_WAITING.format(int(wait))), interruptible_backup():
                        result = backup(root, archive, args.kind, started=started)
                    print(backup_summary(result))
                except Exception as exc:
                    if root.is_dir() and not (root / INCOMPLETE).exists():
                        try:
                            from backend.api.v2.original_verification import OriginalIntegrityError

                            failure = dict(
                                result="failed", kind=args.kind, startedAt=started.isoformat(),
                                finishedAt=datetime.now(timezone.utc).isoformat(), error=str(exc)[:500],
                            )
                            if isinstance(exc, OriginalIntegrityError):
                                failure["photoProjectId"] = exc.project_id
                            record_backup(root, failure)
                        except OSError:
                            pass
                    raise
            else:
                if root.exists() and not (root / INCOMPLETE).is_file() and not _empty_volume(root):
                    raise ValueError("복원 대상이 이미 있습니다. 아직 없는 새 데이터 경로를 지정하십시오.")
                restore(root, archive, acknowledged=args.ack_pretrained_removal, earlier_clock=args.ack_earlier_clock)
                print("복원 완료 · 서비스 시작 후 관리 화면에서 서버 폴더를 다시 승인하고 검사 화면에서 실시간 검사를 다시 시작하십시오.")
    except PretrainedReview as exc:
        print(exc, file=sys.stderr)
        sys.exit(3)
    except Exception as exc:
        print(f"{'복원' if args.action == 'restore' else '백업·이관'} 실패 · {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
