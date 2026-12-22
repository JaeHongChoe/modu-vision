"""What deploy/rollback has to decide: may this backup come back, and what comes with it from the present data folder.

A backup holds no private key and no secret file. After the return they come from the data folder that is there now. The
certificate in the backup and the key in that folder must be a pair, or HTTPS stays closed: when the certificate was
renewed after the backup and the earlier key is gone, the return is refused before anything stops.

    python -m backend.team_rollback check DATA ARCHIVE WORK [--keep-current-certificate]
    python -m backend.team_rollback usable                  exit 1 when the installed Python cannot run a restore
    python -m backend.team_rollback stopped DATA            waits until the server has let go of the folder
    python -m backend.team_rollback restored DATA ARCHIVE   exit 0 when DATA already is this backup, restored whole
    python -m backend.team_rollback verify DATA WORK        exit 1 unless every pair can serve HTTPS
    python -m backend.team_rollback serving UNIT            exit 1 when the started server does not answer
"""
import hashlib
import json
from pathlib import Path
import re
import ssl
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request

from backend import service_environment, team_restore
from backend.key_material import belong_together, certificate

PLAN = "plan.json"
NAMES = "names"
START_SECONDS = 180


def _sha256(content):
    return hashlib.sha256(content).hexdigest()


def read_archive(archive, wanted=()):
    """(manifest or None, {name: content} of small members that ``wanted`` accepts). Reads the archive to its end."""
    manifest, found = None, {}
    try:
        with tarfile.open(archive) as tar:
            for item in tar:
                name = item.name.removeprefix("./")
                if not item.isfile():
                    continue
                if name == team_restore.MANIFEST:
                    manifest = json.loads(tar.extractfile(item).read())
                elif item.size <= 1 << 20 and Path(name).parts[0] not in team_restore._WITHOUT_CERTIFICATES:
                    found[name] = tar.extractfile(item).read()
    except (tarfile.TarError, OSError, EOFError, ValueError, IndexError) as exc:
        raise ValueError(f"백업 파일을 끝까지 읽을 수 없습니다. 다른 백업을 지정하십시오. {archive.name}") from exc
    if manifest is not None and manifest.get("version") != 1:
        raise ValueError("지원하지 않는 형식의 백업입니다.")
    return manifest, found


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


def check(data, archive, work, keep=False):
    if (data / team_restore.INCOMPLETE).exists():
        raise ValueError("복원이 끝나지 않은 데이터 폴더입니다. 복원을 먼저 마치십시오.")
    manifest, members = read_archive(archive)
    pairs = _pairs(data, manifest, members, keep)
    names = _secret_names(data, manifest)
    names += [name for path, key, in_backup in pairs for name in (key, None if in_backup else path) if name]
    names = list(dict.fromkeys(names))
    for name in names:
        if name != "secrets" and not (data / name).exists():
            print(f"확인 필요 · 백업에서 제외한 {name} 항목이 지금 데이터 폴더에도 없습니다. 서비스를 시작하기 전에 준비하십시오.",
                  file=sys.stderr)
    (work / NAMES).write_bytes(b"".join(name.encode() + b"\0" for name in names))
    (work / PLAN).write_text(json.dumps([[path, key] for path, key, _ in pairs if key], ensure_ascii=False), encoding="utf-8")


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
                               timeout=10).stdout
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
        check(Path(data), Path(archive), Path(work), "--keep-current-certificate" in options)
    elif action == "usable":
        team_restore.usable()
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
