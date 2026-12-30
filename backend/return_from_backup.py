"""Make the copy a return needs from the backup of an upgrade, once the copy that upgrade kept is gone.

There is one return (upgrade_return.py, deploy/upgrade --return) and it puts back DATA/.before-upgrade. An upgrade fills
that folder; it is discarded after some days. This builds the same folder out of the backup made before the upgrade, while
the service still runs, and touches neither its data nor the installed release. Whatever can be refused is refused here.
The list of losses, the consent, the exchange and the start afterwards are the ones of every return.

A backup holds no private key and no secret file. They come from the data folder that is there now. The certificate in the
backup and the key in that folder must be a pair, or HTTPS stays closed: when the certificate was renewed after the backup
and the earlier key is gone, nothing is made.

    python -m backend.return_from_backup list DATA CHECKOUT                      the backups made before upgrades, newest first
    python -m backend.return_from_backup prepare DATA CHECKOUT BACKUP TOOLS [--keep-current-certificate]
"""
from contextlib import redirect_stdout
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile

from backend import data_names, product_version, service_environment, site_time, team_restore, upgrade_changes, upgrade_return
from backend.backup_schedule import UPGRADE_NAME
from backend.key_material import belong_together, certificate


def _sha256(content):
    return hashlib.sha256(content).hexdigest()


def read_archive(archive):
    """(manifest or None, {name: content} of the small files that may be certificates, size of all files). Reads the
    archive to its end."""
    manifest, found, size = None, {}, 0
    try:
        with tarfile.open(archive) as tar:
            for item in tar:
                name = item.name.removeprefix("./")
                if not item.isfile():
                    continue
                size += item.size
                if name == team_restore.MANIFEST:
                    manifest = json.loads(tar.extractfile(item).read())
                elif item.size <= 1 << 20 and Path(name).parts[0] not in team_restore._WITHOUT_CERTIFICATES:
                    found[name] = tar.extractfile(item).read()
    except (tarfile.TarError, OSError, EOFError, ValueError, IndexError) as exc:
        raise ValueError(f"백업 파일을 끝까지 읽을 수 없습니다. 다른 백업을 지정하십시오. {archive.name}") from exc
    if manifest is not None and manifest.get("version") not in team_restore.READABLE:
        raise ValueError("지원하지 않는 형식의 백업입니다.")
    return manifest, found, size


# ---------- which release ----------

def _product(checkout, revision):
    """The release of this commit in the repository of the installation, or None."""
    try:
        told, at = upgrade_return._git(checkout, "show", "-s", "--format=%H %ct", f"{revision}^{{commit}}").split()
    except (OSError, ValueError, subprocess.CalledProcessError):
        return None
    return dict(revision=told, committedAt=datetime.fromtimestamp(int(at), timezone.utc).isoformat())


def previous_release(checkout, name, manifest):
    """The commit whose data the backup holds. Its name says it, and since backups name their release its content does.
    An older release must not get the data of a newer one: it would neither know its records nor its limits."""
    wrote = (manifest or {}).get("product") or {}
    named = UPGRADE_NAME.fullmatch(name)
    revision = named[2] if named else wrote.get("revision")
    if not revision:
        raise ValueError("백업에 제품의 커밋이 없어 되돌아갈 버전을 알 수 없습니다. 업그레이드하기 전에 만든 백업을 지정하십시오.")
    release = _product(checkout, revision)
    if release is None:
        raise ValueError(f"백업의 커밋 {revision[:12]}이(가) 설치 폴더의 저장소에 없습니다. git fetch로 받은 뒤 다시 실행하십시오.")
    if wrote and wrote.get("revision") != release["revision"]:
        newer = product_version.newer(wrote, dict(release, version=wrote.get("version")))
        if newer:
            raise ValueError(
                f"이 백업은 되돌아갈 버전보다 새로운 제품 버전 {product_version.name(wrote)}의 데이터입니다. 되돌아갈 버전은 커밋 "
                f"{revision[:12]}입니다. 업그레이드하기 전에 만든 백업을 지정하십시오.")
        if newer is None:
            print("확인 필요 · 백업을 만든 제품의 커밋을 알 수 없어 되돌아갈 버전보다 새로운 데이터인지 확인하지 못했습니다. "
                  "업그레이드하기 전에 만든 백업인지 확인하십시오.", file=sys.stderr)
    return release["revision"]


# ---------- certificates and secret files ----------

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


def _bring(data, copy, name):
    """One file or folder as it is now, links as links. Neither its source nor its place may lead out of the data."""
    source, target = data / name, copy / name
    if not os.path.lexists(source):
        return False
    for path, top in ((source, data), (target, copy)):
        if not path.parent.resolve().is_relative_to(top):
            raise ValueError(f"데이터 폴더 밖을 가리키는 항목이 있어 되돌리지 않았습니다. {upgrade_changes.plain(name)}")
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_dir() and not target.is_symlink():
        shutil.rmtree(target)
    else:
        target.unlink(missing_ok=True)
    if source.is_dir() and not source.is_symlink():
        shutil.copytree(source, target, symlinks=True)
    else:
        shutil.copy2(source, target, follow_symlinks=False)
    return True


# ---------- the copy ----------

def prepare(data, checkout, name, tools, keep_certificate=False):
    """Fill DATA/.before-upgrade from the backup. Returns the commit it belongs to and what has to be done afterwards."""
    archive = data / "backups" / name
    if Path(name).name != name or archive.is_symlink() or not archive.is_file():
        raise ValueError(f"백업 파일이 없습니다: {archive}")
    team_restore.usable()
    if (data / team_restore.INCOMPLETE).exists():
        raise ValueError("복원이 끝나지 않은 데이터 폴더입니다. 복원을 먼저 마치십시오.")
    if upgrade_return.verify(data, checkout) is not None:
        raise ValueError("업그레이드할 때 만든 되돌리기용 사본이 있습니다. --from-backup 없이 되돌리십시오. 백업으로 되돌리려면 먼저 "
                         "--discard-previous로 사본을 지우십시오.")
    upgrade_return.refuse_mounts(data)
    upgrade_return.refuse_foreign(data)
    manifest, members, size = read_archive(archive)
    installed = upgrade_return._git(checkout, "rev-parse", "HEAD")
    previous = previous_release(checkout, name, manifest)
    if previous == installed:
        raise ValueError(f"백업의 버전 {previous[:12]}이(가) 지금 설치된 버전입니다. 버전은 그대로 두고 데이터만 되돌리려면 "
                         "docs/deploy.md의 복원 순서를 따르십시오.")
    upgrade_return.discard(data, checkout, opened_only=True)  # what an earlier attempt left
    free = shutil.disk_usage(data).free
    if size + upgrade_return.SPARE > free:
        raise ValueError(f"백업을 풀 공간이 부족합니다. {team_restore.human_size(size + upgrade_return.SPARE)}가 필요하고 "
                         f"{team_restore.human_size(free)}가 남아 있습니다.")
    pairs = _pairs(data, manifest, members, keep_certificate)
    names = _secret_names(data, manifest)
    names += [part for path, key, in_backup in pairs for part in (key, None if in_backup else path) if part]
    names = list(dict.fromkeys(names))
    for part in names:  # they come out of the archive
        if Path(part).is_absolute() or ".." in Path(part).parts or not Path(part).parts:
            raise ValueError(f"백업에 데이터 폴더 밖을 가리키는 항목이 있어 되돌리지 않았습니다. {upgrade_changes.plain(part)}")
    kept, code = data / upgrade_return.KEPT, checkout / upgrade_return.RUNTIMES
    try:
        upgrade_return._hide(checkout)
        code.mkdir(mode=0o700)
        kept.mkdir(mode=0o700)
        told = _fill(data, kept / "data", archive, manifest, names, pairs)
        data_names.write(data, Path(upgrade_return.KEPT) / upgrade_return.LINKS, b"")
        # The exchange replaces no runtime, deploy/install of the earlier release does. This one runs the tools meanwhile.
        with (code / upgrade_return.LINKS).open("w", encoding="utf-8") as links:
            upgrade_return._keep_tree(checkout / ".team-backend", code / ".team-backend", checkout, links, runtime=True)
        shutil.copytree(tools, code / upgrade_return.TOOLS, ignore=shutil.ignore_patterns("__pycache__"))
        os.sync()
        upgrade_return.write_record(data, checkout, dict(
            version=1, previous=previous, branch=None, next=installed, checkout=str(checkout), archive=str(archive),
            keptAt=upgrade_return.now(), phase="opened", openedAt=upgrade_return.now(), entries=upgrade_return.entries(
                kept / "data"), runtimes=[], web=False, install=True, told=told,
            decisions=upgrade_return.decision_counts(kept / "data")),
            tools=upgrade_return._tools(code / upgrade_return.TOOLS), links=upgrade_return._digest(kept / upgrade_return.LINKS))
    except BaseException:
        upgrade_return.discard(data, checkout, opened_only=True)
        raise
    return previous, told


def _fill(data, copy, archive, manifest, names, pairs):
    with redirect_stdout(io.StringIO()) as said:
        team_restore.restore(copy, archive, for_return=True)
    brought = [name for name in names if _bring(data, copy, name)]
    for path, key, _ in pairs:
        if not belong_together(copy / path, copy / key):
            raise ValueError(f"가져온 HTTPS 인증서 {path}와 개인 키 {key}의 짝이 맞지 않습니다.")
    # What the installer found out about this machine, not what the backup says.
    for name in ("state/runtime-install.json", "state/inspection-device.json"):
        _bring(data, copy, name)
    team_restore.migrate(copy, str(copy), place=data)
    checks, _, rest = said.getvalue().partition(team_restore.RESTORED)
    lines = [line for line in checks.splitlines() if line.startswith(("승인 대기", "재확인 필요"))] + rest.splitlines()
    unnecessary = [team_restore.WITHHELD_NOTICE[kind].format(path=name) for name in brought for kind in
                   team_restore.WITHHELD_NOTICE]
    told = [line for line in lines if line and line != team_restore.REENTER_OUTSIDE
            and not any(line.endswith(notice) for notice in unnecessary)]
    if told and told[-1] == team_restore.REENTER:
        told.pop()
    told += [f"확인 필요 · 백업에서 제외한 {name} 항목이 지금 데이터 폴더에도 없습니다. 서비스를 시작하기 전에 준비하십시오."
             for name in names if name != "secrets" and name not in brought]
    return ["되돌린 뒤 검사 화면에서 실시간 검사를 다시 시작하십시오.", *told]


def available(data, checkout):
    """[(file name, time of the backup, commit)] of the backups a return can use, newest first."""
    installed = upgrade_return._git(checkout, "rev-parse", "HEAD")
    folder = data / "backups"
    found = [(path.name, name[1], name[2]) for path in folder.iterdir() if (name := UPGRADE_NAME.fullmatch(path.name))
             and path.is_file() and not path.is_symlink() and not installed.startswith(name[2])]
    return sorted(found, reverse=True)


def main(action, data, checkout, *rest):
    data, checkout = Path(data).resolve(), Path(checkout).resolve()
    if action == "list":
        for name, at, revision in available(data, checkout):
            if "--display" not in rest:
                print(name, at, revision)
                continue
            try:
                instant = datetime.strptime(at, "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc)
                shown = site_time.text(instant, seconds=True, offset=True)
            except (ValueError, OverflowError):
                shown = "시각 확인 불가"
            print(name, revision, shown)
        return
    name, tools, *options = rest
    previous, told = prepare(data, checkout, name, Path(tools), "--keep-current-certificate" in options)
    print(f"백업에서 되돌리기용 사본을 만들었습니다. 되돌아갈 버전: {previous}")
    print("\n".join(told))


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main(*sys.argv[1:])
    except (OSError, ValueError, ImportError, upgrade_return.Refused, sqlite3.Error,
            subprocess.CalledProcessError) as exc:
        print(exc, file=sys.stderr)
        sys.exit(1)
