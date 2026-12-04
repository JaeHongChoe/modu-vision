"""Offline backup and root binding for the team server's installation-owned stores."""

import argparse
from contextlib import closing
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tarfile
import tempfile
from types import SimpleNamespace

MANIFEST = ".team-backup.json"
BINDING = ".team-data-root.json"
SKIP = {"backups", "tmp", "admin-password", MANIFEST}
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


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_json(path, value):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8", delete=False) as stream:
        json.dump(value, stream, ensure_ascii=False)
    os.replace(stream.name, path)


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
        return {
            key: translate(item, old, new, field if field == "cell_samples" else key)
            for key, item in value.items()
        }
    return value


def identifier(name):
    return '"' + name.replace('"', '""') + '"'


def rebind_db(path, old, new):
    # Store text and embedded JSON separately. Bind values to avoid interpreting paths as SQL.
    with closing(sqlite3.connect(path)) as db, db:
        tables = db.execute(
            "select name from sqlite_master where type='table' and name not like 'sqlite_%'"
        ).fetchall()
        for (table,) in tables:
            if table == "status_counts":  # Numeric counters indexed WITHOUT ROWID.
                continue
            t = identifier(table)
            for column in db.execute(f"pragma table_info({t})").fetchall():
                c = identifier(column[1])
                if column[1] in {"name", "description", "label", "secret", "password_hash"}:
                    continue
                encoded_root = json.dumps(old, ensure_ascii=True)[1:-1]
                rows = db.execute(
                    f"select rowid,{c} from {t} where typeof({c})='text' "
                    f"and (instr({c},?)>0 or instr({c},?)>0)",
                    (old, encoded_root),
                )
                for row, value in rows:
                    if value.startswith(("{", "[")):
                        try:
                            payload = json.loads(value)
                        except ValueError:
                            continue
                        changed = translate(payload, old, new)
                        if changed == payload:
                            continue
                        updated = json.dumps(changed, ensure_ascii=False)
                    else:
                        updated = translate(value, old, new, column[1])
                    if updated != value:
                        db.execute(f"update {t} set {c}=? where rowid=?", (updated, row))
                        if table == "jobs" and column[1] == "spec_json" and path.name == "ledger.sqlite3":
                            from backend.engine.job_store import spec_digest

                            db.execute(
                                "update jobs set spec_sha256=? where rowid=?", (spec_digest(changed), row)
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
        with closing(sqlite3.connect(folders)) as db:
            for name, source, target in db.execute("select name,input,output from folders"):
                for folder in (source, target):
                    if folder and not Path(folder).is_dir():
                        print(f"재확인 필요 · {name} · {folder}")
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
    from backend.api.v2 import store

    projects = root / "projects"
    if not projects.is_dir():
        raise ValueError("프로젝트 저장소가 없습니다.")
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(project_dir=str(projects))))
    registry = ContextRegistry(projects)
    result = {}
    for path in sorted(projects.glob("*/project.json")):
        # Team project counts cover the same v2 projects the browser can open.
        # A desktop-only project is still included in the archived files.
        if not store.is_v2_project(path.parent):
            continue
        pid = json.loads(path.read_bytes())["id"]
        project = registry.local_project(pid, request)
        if Path(project["project_dir"]) != path.parent:
            raise ValueError(f"프로젝트 위치 불일치 · {pid}")
        state = store.read_state(project)
        for photo in state["photos"].values():
            if not store.photo_path(project, photo).is_file():
                raise ValueError(f"사진 누락 · {pid} · {photo['file']}")
        models = [
            key
            for key, j in state["jobs"].items()
            if j["kind"] == "training" and j.get("last_state") == "done" and not j.get("deletedAt")
        ]
        hashes = {}
        for key in models:
            folder = path.parent / "models" / key
            files = [
                p
                for p in folder.rglob("*")
                if p.suffix.lower()
                in {".pt", ".pth", ".onnx", ".bin", ".xml", ".safetensors", ".ckpt", ".npz"}
            ]
            if state["jobs"][key].get("ocr") and (folder / "recipe.json").is_file():
                files.append(folder / "recipe.json")
            if not files:
                raise ValueError(f"모델 파일 누락 · {pid} · {key}")
            hashes.update({str(p.relative_to(path.parent)): digest(p) for p in files})
        decisions = path.parent / "v2/line-decisions.sqlite"
        count = 0
        if decisions.exists():
            with closing(sqlite3.connect(decisions)) as db:
                count = db.execute("select count(*) from decisions").fetchone()[0]
        result[pid] = dict(
            photos=len(state["photos"]),
            labels=len(state.get("labels", []))
            if project["task"] != "classification"
            else len(store.all_labels(state)),
            models=len(models),
            decisions=count,
            hashes=hashes,
        )
    return result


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


def backup(root, archive):
    expected = inventory(root)
    if archive.is_relative_to(root) and not archive.is_relative_to(root / "backups"):
        raise ValueError("백업 파일은 데이터 외부 또는 backups 안에 저장하십시오.")
    with archive.open("xb") as out:
        try:
            with tarfile.open(fileobj=out, mode="w:gz", compresslevel=1) as tar:
                for child in sorted(root.iterdir()):
                    if child.name not in SKIP:
                        tar.add(child, arcname=child.name)
                data = json.dumps(
                    dict(
                        version=1,
                        root=str(root),
                        projects=expected,
                        weights=weights(root),
                        model_files=model_files(root),
                    )
                ).encode()
                item = tarfile.TarInfo(MANIFEST)
                item.size = len(data)
                tar.addfile(item, io.BytesIO(data))
        except BaseException:
            archive.unlink()
            raise


def restore_legacy(root):
    # Manual tar archives used a top-level data directory. Upgrade archives used ".".
    if not (root / "projects").is_dir():
        children = list(root.iterdir())
        if len(children) != 1 or not (children[0] / "projects").is_dir():
            raise ValueError("팀 데이터 저장소를 찾을 수 없습니다.")
        wrapper = children[0]
        with tempfile.TemporaryDirectory(dir=root.parent) as temp:
            inner = Path(temp) / "data"
            wrapper.rename(inner)
            for child in inner.iterdir():
                child.rename(root / child.name)
    migrate(root, old_root(root), restore=True)
    actual = inventory(root)
    print("재확인 필요 · 구형 백업에는 수량과 해시 비교 기준이 없습니다.")
    for pid, item in actual.items():
        print(
            f"{pid} 열림 · 사진 {item['photos']} · 이름표 {item['labels']} · 모델 {item['models']} · 판정 {item['decisions']}"
        )


def restore(root, archive):
    root.mkdir(mode=0o700)
    try:
        with tarfile.open(archive) as tar:
            tar.extractall(root, filter="data")
        if not (root / MANIFEST).exists():
            restore_legacy(root)
            return
        manifest = json.loads((root / MANIFEST).read_bytes())
        if manifest["version"] != 1:
            raise ValueError("지원하지 않는 백업 버전")
        if model_files(root) != manifest["model_files"]:
            raise ValueError("재확인 필요 · 복원한 모델 파일 SHA-256 불일치")
        migrate(root, manifest["root"], restore=True)
        actual = inventory(root)
        for pid in actual.keys() | manifest["projects"].keys():
            expected = manifest["projects"].get(pid, {})
            found = actual.get(pid, {})
            for field in ("photos", "labels", "models", "decisions", "hashes"):
                if found.get(field) != expected.get(field):
                    raise ValueError(f"재확인 필요 · 프로젝트 {pid} · {field} 불일치")
        if weights(root) != manifest["weights"]:
            raise ValueError("재확인 필요 · 설치 가중치 SHA-256 불일치")
        for pid, item in actual.items():
            print(
                f"{pid} 일치 · 사진 {item['photos']} · 이름표 {item['labels']} · 모델 {item['models']} · 판정 {item['decisions']} · 모델 해시 {len(item['hashes'])}개"
            )
        (root / MANIFEST).unlink()
    except BaseException:
        shutil.rmtree(root)
        raise


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["backup", "restore", "migrate"])
    parser.add_argument("root", type=Path)
    parser.add_argument("archive", type=Path, nargs="?")
    args = parser.parse_args()
    root = args.root.resolve()
    os.umask(0o077)
    os.environ["VISION_AI_STUDIO_USER_DATA_DIR"] = str(root / "state")
    if args.action == "migrate":
        migrate(root, old_root(root))
    else:
        if not args.archive:
            parser.error("백업 파일을 지정하십시오.")
        (backup if args.action == "backup" else restore)(root, args.archive.resolve())


if __name__ == "__main__":
    main()
