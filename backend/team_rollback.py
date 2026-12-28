"""What deploy/rollback has to decide: may this backup come back, and what comes with it from the present data folder.

A backup holds no private key and no secret file. After the return they come from the data folder that is there now. The
certificate in the backup and the key in that folder must be a pair, or HTTPS stays closed: when the certificate was
renewed after the backup and the earlier key is gone, the return is refused before anything stops.

What was recorded after the backup is not in it, and no tool can merge it. ``newer`` counts it, so that the person who
runs the return knows what will only be in the folder set aside. It also names every permission and every setting of the
verdicts that differs from the backup (upgrade_changes.py): a line key revoked since then would open the line again.
``record`` keeps that list with the returned data.

    python -m backend.team_rollback check DATA ARCHIVE WORK [--keep-current-certificate]
    python -m backend.team_rollback newer DATA WORK SAVED   what was created or changed since the backup, and where it is
                                                            kept; exit 3 when a later call finds another change
    python -m backend.team_rollback record DATA WORK SAVED RELEASE PREVIOUS NAME   writes backups/last-return.json
    python -m backend.team_rollback usable                  exit 1 when the installed Python cannot run a restore
    python -m backend.team_rollback stopped DATA            waits until the server has let go of the folder
    python -m backend.team_rollback aside DATA SAVED WORK   empties a data folder that is a mount point into SAVED
    python -m backend.team_rollback restored DATA ARCHIVE   exit 0 when DATA already is this backup, restored whole
    python -m backend.team_rollback verify DATA WORK        exit 1 unless every pair can serve HTTPS
    python -m backend.team_rollback serving UNIT            exit 1 when the started server does not answer
"""
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import ssl
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request

from backend import product_version, service_environment, team_restore, upgrade_changes
from backend.key_material import belong_together, certificate
from backend.team_contents import beside_the_data, is_project

PLAN = "plan.json"
NAMES = "names"
STORES = "stores"
PRESENT = "present"
COUNTED = "newer.json"
ASIDE = "aside"
KINDS = ("photos", "models", "decisions")
MOVING = b"set aside in progress\n"
START_SECONDS = 180


def _sha256(content):
    return hashlib.sha256(content).hexdigest()


# The stores that name every photo, model and decision of a project, and everything upgrade_changes.py compares except
# whether a live inspection runs. A sidecar can hold the last rows.
SHARED = (upgrade_changes.ACCOUNTS, upgrade_changes.FOLDERS, upgrade_changes.KEYS, upgrade_changes.ASSISTANT)
_STORE = re.compile(rf"(({'|'.join(map(re.escape, SHARED))})|projects/[^/]+/v2/(catalog|line-decisions)\.sqlite)"
                    r"(-wal|-shm|-journal)?|projects/[^/]+/(project|models/[^/]+/acceleration)\.json")
# A project record may name the roles of its members itself; the accounts store is where this release keeps them.
upgrade_changes.SETTINGS.setdefault("members", "프로젝트 구성원의 역할")
upgrade_changes.ENTRIES.setdefault("setting:members", upgrade_changes.SETTINGS["members"])


def read_archive(archive, stores):
    """(manifest or None, {name: content} of the small files that may be certificates, size of all files). Reads the
    archive to its end and puts the stores of the projects into the folder ``stores``."""
    manifest, found, size = None, {}, 0
    try:
        with tarfile.open(archive) as tar:
            for item in tar:
                name = item.name.removeprefix("./")
                if not item.isfile():
                    continue
                size += item.size
                if _STORE.fullmatch(name):
                    (stores / name).parent.mkdir(parents=True, exist_ok=True)
                    with tar.extractfile(item) as source, open(stores / name, "wb") as target:
                        shutil.copyfileobj(source, target)
                elif name == team_restore.MANIFEST:
                    manifest = json.loads(tar.extractfile(item).read())
                elif item.size <= 1 << 20 and Path(name).parts[0] not in team_restore._WITHOUT_CERTIFICATES:
                    found[name] = tar.extractfile(item).read()
    except (tarfile.TarError, OSError, EOFError, ValueError, IndexError) as exc:
        raise ValueError(f"백업 파일을 끝까지 읽을 수 없습니다. 다른 백업을 지정하십시오. {archive.name}") from exc
    if manifest is not None and manifest.get("version") not in team_restore.READABLE:
        raise ValueError("지원하지 않는 형식의 백업입니다.")
    return manifest, found, size


CHANGED = ("백업한 뒤 HTTPS 인증서가 바뀌었습니다. 백업의 인증서 {certificate}와 짝이 맞는 개인 키가 지금 데이터 폴더에 없어 "
           "되돌리지 않았습니다. 이전 개인 키를 {key}에 다시 두고 실행하거나, 지금 쓰는 인증서와 개인 키를 그대로 쓰려면 "
           "--keep-current-certificate를 붙여 다시 실행하십시오.")


def _pairs(data, manifest, members, keep):
    """The pairs that will be in place after the return: [(certificate, key or None, certificate from the backup?)]."""
    current = team_restore.tls_pairs(data)
    if keep:
        if not any(pair["key"] for pair in current or ()):
            raise ValueError("지금 데이터 폴더에서 짝이 맞는 HTTPS 인증서와 개인 키를 찾지 못했습니다. 되돌리지 않았습니다.")
        return [(pair["certificate"], pair["key"], False) for pair in current]
    if manifest is not None and manifest.get("tls") is not None:
        recorded = manifest["tls"]
    elif current is None:
        raise ValueError("데이터 폴더에 파일이 너무 많아 HTTPS 인증서와 개인 키의 짝을 확인하지 못했습니다. 되돌리지 않았습니다.")
    else:
        # An earlier backup did not record its pairs. Its certificates are in it; the key that belongs to one is looked
        # for among all private keys that are there now.
        _, present = team_restore._certificates_and_keys(data)
        with tempfile.TemporaryDirectory() as folder:
            scratch = Path(folder) / "file"
            recorded = []
            for name, content in members.items():
                scratch.write_bytes(content)
                if certificate(scratch):
                    key = team_restore.key_of(scratch, present, data / name)
                    recorded.append(dict(certificate=name, sha256=_sha256(content), key=key and str(key.relative_to(data))))
        archived = {pair["certificate"] for pair in recorded}
        recorded += [pair for pair in current if pair["key"] and pair["certificate"] not in archived]
    found = []
    for pair in recorded:
        path, key = pair["certificate"], pair["key"]
        kept = data / path
        same = kept.is_file() and _sha256(kept.read_bytes()) == pair["sha256"]
        in_backup = path in members and _sha256(members[path]) == pair["sha256"]
        refusal = ValueError(CHANGED.format(certificate=path, key=key or "원래 위치"))
        if not same and not in_backup:
            raise refusal
        if key is None:
            # The key lies outside the data folder. As long as the certificate is the same, so is its key.
            if not same:
                raise refusal
            continue
        with tempfile.TemporaryDirectory() as folder:
            expected = kept
            if not same:
                expected = Path(folder) / "certificate"
                expected.write_bytes(members[path])
            if not (data / key).is_file() or not belong_together(expected, data / key):
                raise refusal
        found.append((path, key, in_backup))
    return found


def _secret_names(data, manifest):
    """Paths in the data folder that the backup left out on purpose and that the installation needs again."""
    names = ["secrets"]
    for item in manifest.get("withheld", ()) if manifest else ():
        if item.get("kind") in ("secret_file", "secret_folder", "private_key"):
            names.append(item["path"])
    try:
        found, environment = service_environment.secret_files(data)
        names += [name for path in [path for _, path in found] + environment
                  if (name := service_environment.inside(data, path))]
    except service_environment.Undetermined as exc:
        print(f"확인 필요 · {exc}", file=sys.stderr)
    # Personal sign-ins to assistant subscriptions never come back with a backup (see team_restore).
    return [name for name in names if not Path(name).is_absolute() and ".." not in Path(name).parts
            and team_restore.SUBSCRIPTIONS not in Path(name).parts]


def _check_product(manifest, previous):
    """The restore of a return runs with the tools of the newer release. The release that will open the data is the
    earlier one, and it must not get data of a release newer than itself. ``previous``: its commit and commit time."""
    wrote = (manifest or {}).get("product")
    if not wrote or not previous:
        return  # made before backups named their release
    revision, at = previous.split()
    here = dict(version=wrote.get("version"), revision=revision,
                committedAt=datetime.fromtimestamp(int(at), timezone.utc).isoformat())
    newer = product_version.newer(wrote, here)
    if newer:
        raise ValueError(f"이 백업은 되돌아갈 버전보다 새로운 제품 버전 {product_version.name(wrote)}의 데이터입니다. 되돌아갈 "
                         f"버전은 커밋 {revision[:12]}입니다. 업그레이드하기 전에 만든 백업을 지정하십시오. 되돌리지 않았습니다.")
    if newer is None:
        print("확인 필요 · 백업을 만든 제품의 커밋을 알 수 없어 되돌아갈 버전보다 새로운 데이터인지 확인하지 못했습니다. "
              "업그레이드하기 전에 만든 백업인지 확인하십시오.", file=sys.stderr)


def check(data, archive, work, keep=False, previous=None):
    if (data / team_restore.INCOMPLETE).exists():
        raise ValueError("복원이 끝나지 않은 데이터 폴더입니다. 복원을 먼저 마치십시오.")
    shutil.rmtree(work / STORES, ignore_errors=True)
    (work / STORES).mkdir()
    manifest, members, size = read_archive(archive, work / STORES)
    _check_product(manifest, previous)
    free = shutil.disk_usage(data).free
    if size > free:
        raise ValueError(f"백업을 풀 공간이 부족합니다. {team_restore.human_size(size)}가 필요하고 "
                         f"{team_restore.human_size(free)}가 남아 있습니다. 되돌리지 않았습니다.")
    projects = (manifest or {}).get("projects", {}).values()
    (work / COUNTED).write_text(json.dumps(dict(
        snapshot=(manifest or {}).get("snapshot_at"),
        expected=manifest and {kind: sum(item.get(kind, 0) for item in projects) for kind in KINDS})), encoding="utf-8")
    pairs = _pairs(data, manifest, members, keep)
    names = _secret_names(data, manifest)
    names += [name for path, key, in_backup in pairs for name in (key, None if in_backup else path) if name]
    names = list(dict.fromkeys(names))
    for name in names:  # they come out of the archive, and deploy/rollback copies to these places
        if Path(name).is_absolute() or ".." in Path(name).parts or not Path(name).parts:
            raise ValueError(f"백업에 데이터 폴더 밖을 가리키는 항목이 있어 되돌리지 않았습니다. {upgrade_changes.plain(name)}")
    for name in names:
        if name != "secrets" and not (data / name).exists():
            print(f"확인 필요 · 백업에서 제외한 {name} 항목이 지금 데이터 폴더에도 없습니다. 서비스를 시작하기 전에 준비하십시오.",
                  file=sys.stderr)
    (work / NAMES).write_bytes(b"".join(name.encode() + b"\0" for name in names))
    (work / PLAN).write_text(json.dumps([[path, key] for path, key, _ in pairs if key], ensure_ascii=False), encoding="utf-8")


def _reading(path):
    """Address of a store for reading without a trace. A closed store in write-ahead mode would get a new journal."""
    with open(path, "rb") as stream:
        ahead = stream.read(20)[18:20] == b"\2\2"
    closed = ahead and not path.with_name(path.name + "-wal").exists()
    return path.resolve().as_uri() + ("?immutable=1" if closed else "?mode=ro")


def _identifiers(root):
    """{kind: {(project folder, id)}} of the photos, finished models and decisions; None for a kind that cannot be read."""
    found = {kind: set() for kind in KINDS}
    questions = dict(photos=("catalog.sqlite", "select id from photos"), models=("catalog.sqlite", "select id,body from jobs"),
                     decisions=("line-decisions.sqlite", "select id from decisions"))
    for v2 in sorted((root / "projects").glob("*/v2")):
        for kind, (store, question) in questions.items():
            path = v2 / store
            if not path.exists() or found[kind] is None:
                continue
            try:
                with closing(sqlite3.connect(_reading(path), uri=True, timeout=30)) as db:
                    for key, *body in db.execute(question):
                        job = json.loads(body[0]) if body else None
                        if not job or (job.get("kind") == "training" and job.get("last_state") == "done"
                                       and not job.get("deletedAt")):
                            found[kind].add((v2.parent.name, key))
            except (sqlite3.Error, OSError, ValueError, AttributeError):
                found[kind] = None
    return found


def _present(data, target):
    """The files of the comparison as they are now, each store in one consistent state and without a trace in ``data``."""
    shutil.rmtree(target, ignore_errors=True)
    names = list(SHARED)
    for project in sorted((data / "projects").glob("*")):
        if project.is_dir() and not project.is_symlink() and is_project(project):
            inside = project.relative_to(data)
            names += [inside / "project.json", inside / "v2/catalog.sqlite", inside / "v2/line-decisions.sqlite"]
            names += [path.relative_to(data) for path in project.glob("models/*/acceleration.json")]
            (target / inside).mkdir(parents=True)
    for name in names:
        source, copy = data / name, target / name
        if not os.path.lexists(source):
            continue
        copy.parent.mkdir(parents=True, exist_ok=True)
        try:
            if source.is_symlink() or not source.is_file():
                raise OSError("not a file")
            if source.suffix == ".json":
                shutil.copyfile(source, copy)
                continue
            with closing(sqlite3.connect(_reading(source), uri=True, timeout=30)) as now, \
                    closing(sqlite3.connect(copy)) as then:
                now.backup(then)
        except (OSError, sqlite3.Error):
            copy.write_bytes(b"unreadable")  # there, but not to be compared: upgrade_changes says so


def _without_secrets(root):
    """Leave out what no backup holds. A restore lists it as something to enter again; here it would look like a change."""
    stores = [path for path in root.rglob("*.sqlite") if team_restore._secret_store(str(path.relative_to(root)))]
    for path in stores:
        try:
            with closing(sqlite3.connect(path)) as db, db:
                tables = upgrade_changes.tables(db)
                for table, statement in team_restore._secret_store(str(path.relative_to(root))):
                    if table in tables:
                        db.execute(statement)
        except sqlite3.Error:
            pass  # the comparison names a store that cannot be read


def _undone(data, work):
    _present(data, work / PRESENT)
    for root in (work / PRESENT, work / STORES):
        _without_secrets(root)
    return upgrade_changes.compare(work / PRESENT, work / STORES)


def newer(data, work, saved):
    """Say what will only be in the folder set aside and which changes the return undoes. A later call says only what is
    new since the last one. True when such a call names another change: nobody has agreed to that one."""
    recorded = json.loads((work / COUNTED).read_text(encoding="utf-8"))
    now, then = _identifiers(data), _identifiers(work / STORES)
    for kind, count in (recorded["expected"] or {}).items():
        if then[kind] is not None and len(then[kind]) != count:  # a backup in an older form; do not guess
            then[kind] = None
    counts = {kind: None if now[kind] is None or then[kind] is None else len(now[kind] - then[kind]) for kind in now}
    undone = [dict(row, text=upgrade_changes.sentence(row)) for row in _undone(data, work)]
    again = "counts" in recorded
    told = {row["text"] for row in recorded.get("undone", ())}
    fresh = [row for row in undone if row["text"] not in told]
    (work / COUNTED).write_text(json.dumps({**recorded, "counts": counts, "undone": undone}, ensure_ascii=False),
                                encoding="utf-8")

    def shown(kind, name, unit):
        return f"{name} 수를 읽지 못함" if counts[kind] is None else f"{name} {counts[kind]:,}{unit}"

    listed = " · ".join([shown("photos", "사진", "장"), shown("models", "모델", "개"), shown("decisions", "판정", "건")])
    if not again:
        print(f"백업 기준 시각 · {recorded['snapshot'] or '기록 없음'}")
        print(f"백업한 뒤에 새로 만든 자료 · {listed}")
        print("이 자료와 백업한 뒤에 바꾼 이름표, 설정, 계정은 되돌린 서버에 없습니다. 되돌린 자료와 자동으로 합칠 수 없습니다.")
    elif recorded["counts"] != counts:
        print(f"서비스를 멈춘 뒤 다시 센 결과 · {listed}")
    for kind, title in (
            (upgrade_changes.CHANGED, "백업한 뒤에 바꾼 다음 권한과 설정이 백업할 때의 내용으로 돌아갑니다. 거둔 권한은 다시 생깁니다."),
            (upgrade_changes.UNREAD, "다음 항목은 비교하지 못했습니다. 되돌린 뒤 화면에서 직접 확인하십시오.")):
        rows = [row for row in fresh if row["kind"] == kind]
        if rows:
            print("서비스를 멈춘 뒤에 새로 확인한 내용입니다. " * again + title)
            for row in rows:
                print(f"- {row['text']}")
    if not again:
        if not undone:
            print("비교한 권한과 설정에는 백업한 뒤에 바뀐 내용이 없습니다.")
        print("실시간 검사의 시작과 중지 상태, 백업에 넣지 않는 비밀 값은 비교하지 않았습니다.")
        print(f"현재 데이터 전체를 다음 폴더에 보존합니다 · {saved}")
    return again and bool(fresh)


def record(data, work, saved, release, previous, name):
    """Keep with the returned data what the return undid. Whoever works with it later was not there when it was said."""
    counted = json.loads((work / COUNTED).read_text(encoding="utf-8"))
    folder = data / "backups"
    folder.mkdir(exist_ok=True)
    team_restore.write_json(folder / team_restore.RETURN_STATUS, dict(
        finishedAt=datetime.now(timezone.utc).isoformat(timespec="seconds"), release=release, previous=previous, backup=name,
        snapshotAt=counted["snapshot"], setAside=str(saved), created=counted["counts"], undone=counted["undone"],
        notCompared=["live", "secrets"]), durable=True)


def aside(data, saved, work):
    """Move everything in a mounted data folder into ``saved``, a folder inside it. os.rename never copies: the data
    stays on its own file system. Until all of it has moved a marker keeps a server from starting on what is left."""
    marker = data / team_restore.INCOMPLETE
    if not (work / ASIDE).exists():
        saved.mkdir(mode=0o700, exist_ok=True)
        if not marker.exists():
            with marker.open("xb") as stream:
                stream.write(MOVING)
                stream.flush()
                os.fsync(stream.fileno())
        for entry in sorted(data.iterdir()):
            if entry.name == marker.name or beside_the_data(entry.name):
                continue
            if os.path.lexists(saved / entry.name):
                raise ValueError(f"보존할 폴더에 같은 이름이 이미 있습니다. 두 항목을 대조하십시오. {saved / entry.name}")
            os.rename(entry, saved / entry.name)
        for folder in (saved, data):
            team_restore._sync_directory(folder)
        with open(work / ASIDE, "wb") as stream:
            os.fsync(stream.fileno())
        team_restore._sync_directory(work)
    if marker.is_file() and marker.read_bytes() == MOVING:
        marker.unlink()


def stopped(data):
    with team_restore.data_lock(data, busy="서비스가 아직 종료되지 않아 데이터 폴더를 옮기지 않았습니다.", wait=30):
        pass


def restored(data, archive):
    if not data.is_dir() or (data / team_restore.INCOMPLETE).exists():
        return False
    receipt = team_restore.read_backup_metadata(data, team_restore.RESTORE_STATUS)
    return bool(receipt) and receipt.get("archiveSha256") == team_restore.digest(archive)


def verify(data, work):
    for path, key in json.loads((work / PLAN).read_text(encoding="utf-8")):
        if not belong_together(data / path, data / key):
            raise ValueError(f"가져온 HTTPS 인증서 {path}와 개인 키 {key}의 짝이 맞지 않습니다.")


def serving(unit, seconds=START_SECONDS):
    """Ask /health of the server the unit describes. A unit that is active may still fail to open its port."""
    try:
        shown = subprocess.run(["systemctl", "--user", "show", unit, "-p", "ExecStart"], capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        shown = ""
    port = re.search(r"--port[ =](\d+)", shown)
    if not port:
        print("확인 필요 · 서비스의 포트를 알 수 없어 서버가 응답하는지 확인하지 못했습니다. /health를 직접 확인하십시오.")
        return
    host = re.search(r"--host[ =]([^\s;]+)", shown)
    host = host[1].strip("[]") if host and host[1].strip("[]") not in ("0.0.0.0", "::") else "127.0.0.1"
    scheme = "https" if "--cert" in shown else "http"
    # Only whether it answers over HTTPS: the name in the certificate is not that of the loopback address.
    context = ssl.create_default_context()
    context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=context))
    address = f"{scheme}://{f'[{host}]' if ':' in host else host}:{port[1]}/health"
    deadline = time.monotonic() + seconds
    while True:
        try:
            with opener.open(address, timeout=5) as reply:
                if reply.status == 200:
                    print("서버 응답 확인 · /health")
                    return
        except (OSError, urllib.error.URLError):
            pass
        if time.monotonic() >= deadline:
            raise ValueError(f"서비스를 시작했지만 서버가 {seconds}초 안에 응답하지 않습니다. 서비스 로그를 확인하십시오.")
        time.sleep(1)


def main(action, *arguments):
    if action == "check":
        data, archive, work, *options = arguments
        previous = next((option.removeprefix("--previous=") for option in options if option.startswith("--previous=")), None)
        check(Path(data), Path(archive), Path(work), "--keep-current-certificate" in options, previous)
    elif action == "usable":
        team_restore.usable()
    elif action == "newer":
        return 3 if newer(*map(Path, arguments)) else 0
    elif action == "record":
        data, work, saved, *what = arguments
        record(Path(data), Path(work), Path(saved), *what)
    elif action == "aside":
        aside(*map(Path, arguments))
    elif action == "stopped":
        stopped(Path(arguments[0]))
    elif action == "restored":
        return 0 if restored(*map(Path, arguments)) else 1
    elif action == "verify":
        verify(*map(Path, arguments))
    elif action == "serving":
        serving(arguments[0])
    else:
        raise ValueError(__doc__)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(*sys.argv[1:]))
    except (OSError, ValueError, ImportError) as exc:
        print(exc, file=sys.stderr)
        sys.exit(1)
