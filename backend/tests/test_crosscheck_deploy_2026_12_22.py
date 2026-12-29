"""Independent deployment checks. Only synthetic data, service doubles and temporary checkouts."""
import json
import logging
import os
import secrets
import shutil
import ssl
import subprocess
import sys
import tarfile
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import pytest

from backend import backup_schedule, disk_space, service_environment, team_restore
from backend.api.v2 import (copy_records, inspection, inspection_retention as retention, lifecycle, operations_status,
                            server_setup)
from backend.tests import test_acceptance_rollback_2026_12_22 as rollback
from backend.tests import test_backup_secrets_by_hand_2026_12_22 as manual
from backend.tests.test_backup_secrets_by_hand_2026_12_22 import site, upgrade  # noqa: F401
from backend.tests.test_copy_retention_2026_12_22 import LATER, Installation, live, run_loop  # noqa: F401

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux deployment")
REPO = Path(__file__).resolve().parents[2]


class Mismatch(AssertionError):
    """A setup failure must not count as reproducing a finding."""


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("MODU_INSPECTION_COPY_RETENTION_DAYS", "2")
    monkeypatch.setenv("MODU_SERVICE_ENV", os.devnull)
    monkeypatch.setenv("TMPDIR", str(tmp_path))


@contextmanager
def directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        yield fd
    finally:
        os.close(fd)


def installed(root, name="보관함"):
    """The server whose registered output folder is ``root``. One data folder for all outputs of a test."""
    server = Installation(Path(os.environ["TMPDIR"]) / "server data" / "projects")
    (server.data / "projects").mkdir(parents=True, exist_ok=True)
    if name not in {row["name"] for row in server.folders()}:
        server.register(name, output=root)
    return server


def in_force(server):
    """The period was set before the copies were written: it applies to no earlier copy (ruling on retention)."""
    server.in_force()
    return server


def publish(root, *, recorded=True, name="작업_복사 2026-12-01_120000"):
    """A batch of one copy, written and recorded as the product does. Earlier releases wrote no record."""
    folder = root / name
    category = folder / "종류"
    category.mkdir(parents=True)
    src = root / "original"
    src.write_bytes(b"source")
    with directory(root) as fd, directory(category) as dest:
        written = inspection.copy_file(src, dest, "1-photo.jpg")
        if recorded:
            installed(root).records("보관함", fd).wrote(
                [(f"{name}/종류/1-photo.jpg", written)],
                [(name, folder.stat().st_ino), (f"{name}/종류", category.stat().st_ino)])
    return category / "1-photo.jpg"


def sweep(root, cutoff=LATER, name="보관함"):
    return installed(root, name).sweep(name, cutoff)


@pytest.mark.parametrize("where", ["old-batch", "same-batch", "pass", "reject", "review", "old-category"])
def test_preserved_copy_in_a_personal_folder(tmp_path, live, where):
    """D1. A copy that a person made stays, whatever its name, folder and marks. The server's own copy goes."""
    if where in {"old-batch", "same-batch", "old-category"}:
        src = publish(tmp_path)
        parent = tmp_path / "보관_복사 2026-12-01_120000" if where == "old-batch" else src.parents[1]
        dst = parent / "개인" / src.name if where != "same-batch" else src.with_name("2-photo.jpg")
        remove = lambda: sweep(tmp_path)  # noqa: E731
    else:
        installation, root, _ = live
        src = next(root.glob("분류 · 나사/*"))
        dst = root / {"pass": "합격", "reject": "불합격", "review": "재검"}[where] / src.name
        remove = installation.sweep
    dst.parent.mkdir(parents=True, exist_ok=True)
    os.setxattr(src, retention.EARLIER_MARK, b"1")
    shutil.copy2(src, dst)
    assert os.getxattr(dst, retention.EARLIER_MARK)
    remove()
    assert dst.exists() and not src.exists()


def test_move_marked_batch_between_outputs(tmp_path):
    """D2. A batch moved to another registered output stays there, also when the same registration is checked again."""
    src = publish(tmp_path)
    other = tmp_path / "other"
    other.mkdir()
    kept = src.parents[1].rename(other / "보관")
    assert not sweep(other, name="다른 출력").removed and not sweep(tmp_path).removed
    assert (kept / src.parent.name / src.name).exists()


@pytest.mark.parametrize("kept", ["nothing", "size and time"])
def test_new_contents_in_old_file(tmp_path, kept):
    """D3. New contents in an old file stay, even when size, modification time and file number are those on record."""
    photo = publish(tmp_path)
    before = photo.stat()
    if kept == "nothing":
        photo.write_bytes(b"new capture")
    else:
        photo.write_bytes(b"edited")
        os.utime(photo, ns=(before.st_atime_ns, before.st_mtime_ns))
        assert (photo.stat().st_size, photo.stat().st_mtime_ns, photo.stat().st_ino) == (
            before.st_size, before.st_mtime_ns, before.st_ino)
    contents = photo.read_bytes()
    report = sweep(tmp_path)
    assert photo.read_bytes() == contents and not report.removed and report.left["changed"] == 1


def test_a_run_does_not_own_every_copy_in_its_class(live):
    """D4. A copy of another inspection in the same class folder stays when this server has no record of it."""
    installation, root, _ = live
    photo = next(root.glob("분류 · 나사/*"))
    own = photo.with_name("b" * 32 + "-9-preserved.jpg")
    shutil.copy2(photo, own)
    installation.sweep()
    assert not photo.exists() and own.exists()


def test_first_sweep_reports_count_and_output_without_filenames(tmp_path, monkeypatch, caplog):
    """D5. The first check already says how many copies it deleted and in which output, without a photo's name."""
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    photo = publish(allowed)
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(allowed))
    monkeypatch.setattr(retention.time, "time", lambda: 2**33)
    with caplog.at_level(logging.INFO):
        run_loop(in_force(installed(allowed)), monkeypatch)
    assert not photo.exists()
    told, = (record.getMessage() for record in caplog.records if "검사 사본 정리" in record.getMessage())
    assert "보관함" in told and "지운 사본 1장" in told
    assert photo.name not in caplog.text


def test_batch_with_class_prefix(tmp_path):
    """D6. A batch of a project whose name looks like a live class folder is removed too."""
    base = inspection.display_names.run_export_name("분류 · 작업", {"folder": "입력"})
    with directory(tmp_path) as fd:
        name = inspection.copy_folder_name(fd, base)
    photo = publish(tmp_path, name=name)
    assert sweep(tmp_path).removed == 1 and not photo.exists() and not (tmp_path / name).exists()


def test_period_off_staging_links_and_restart(tmp_path):
    unrecorded = publish(tmp_path, recorded=False)
    stage = publish(tmp_path, recorded=False, name=".stage")  # a batch is recorded once it has its name
    (tmp_path / "합격").symlink_to(stage.parent, target_is_directory=True)
    (tmp_path / "별칭_복사 2026-12-01_120000").symlink_to(stage.parents[1], target_is_directory=True)
    fresh = publish(tmp_path, name="작업")
    sweep(tmp_path, time.time() - 86400)
    assert fresh.exists()
    sweep(tmp_path)
    sweep(tmp_path)
    assert unrecorded.exists() and stage.exists() and not fresh.exists()


def test_a_recorded_path_that_now_leads_through_a_link_is_not_followed(tmp_path):
    photo = publish(tmp_path)
    kept = photo.parents[1].rename(tmp_path / "옮긴 폴더")
    photo.parents[1].symlink_to(kept, target_is_directory=True)
    report = sweep(tmp_path)
    assert photo.exists() and not report.removed and report.left["changed"] == 1


def test_interrupted_after_last_unlink(tmp_path):
    """D7. A check stopped after the last file still removes the empty batch folder the next time."""
    photo = publish(tmp_path)
    photo.unlink()
    sweep(tmp_path)
    assert not photo.parents[1].exists()


def contains(archive, marker):
    with tarfile.open(archive) as tar:
        return any(marker in tar.extractfile(item).read() for item in tar if item.isfile())


def manifest(archive):
    with tarfile.open(archive) as tar:
        return json.loads(tar.extractfile(team_restore.MANIFEST).read())


def generated_key(fmt):
    return subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-outform", fmt],
                          capture_output=True, check=True).stdout


@pytest.mark.parametrize("which", ["explicit", "unit", "broken-link"])
def test_missing_required_env_refuses_backup(site, tmp_path, which):
    data, env, settings = site
    missing = tmp_path / "unavailable"
    if which == "broken-link":
        settings.rename(tmp_path / "kept")
        settings.symlink_to(missing)
    else:
        settings.unlink()
        env["MODU_SERVICE_ENV" if which == "explicit" else "UNIT_ENV"] = str(missing)
    archive = tmp_path / "backup.tar.gz"
    result = manual.run([REPO / "deploy/backup", archive], env)
    if result.returncode == 0 and manual.leaked(archive):
        raise Mismatch("Backup completed with synthetic credentials")
    assert result.returncode and not archive.exists()


@pytest.mark.parametrize("quote", ["unquoted-space", "double-quoted-quote"])
def test_escaped_filename(site, tmp_path, quote):
    data, env, settings = site
    mail = (data / "settings/mail").rename(data / ('메일 암호' if quote == "unquoted-space" else '메일"암호'))
    value = str(mail).replace(" ", "\\ ") if quote == "unquoted-space" else '"' + str(mail).replace('"', '\\"') + '"'
    settings.write_text(f"MODU_SMTP_PASSWORD_FILE={value}\nMODU_OIDC_CLIENT_SECRET_FILE={data}/sso-client\n")
    env["MODU_SERVICE_ENV"] = str(settings)
    archive = tmp_path / "backup.tar.gz"
    assert manual.run([REPO / "deploy/backup", archive], env).returncode == 0
    if manual.leaked(archive):
        raise Mismatch("Archived a file named by the unit")


def test_environment_with_private_setting_inside_data(site, tmp_path):
    data, env, settings = site
    inside = settings.rename(data / "service.env")
    marker = secrets.token_hex(24)
    with inside.open("a") as stream:
        stream.write(f"PRIVATE_SETTING={marker}\n")
    archive = tmp_path / "backup.tar.gz"
    result = manual.run([REPO / "deploy/backup", archive], dict(env, MODU_SERVICE_ENV=str(inside)))
    if marker in result.stdout + result.stderr:
        raise Mismatch("A private setting was printed")
    if result.returncode == 0 and contains(archive, marker.encode()):
        raise Mismatch("A private service setting entered the archive")


@pytest.mark.parametrize("place", ["signing.der", "cache/signing.der"])
def test_binary_key(site, tmp_path, place):
    """S4. In a folder of the product as well as among files the product does not know."""
    data, env, _ = site
    marker = generated_key("DER")
    (data / "cache").mkdir()
    (data / place).write_bytes(marker)
    archive = tmp_path / "backup.tar.gz"
    result = manual.run([REPO / "deploy/backup", archive], env)
    assert result.returncode == 0, result.stderr
    if contains(archive, marker):
        raise Mismatch("Archived a binary private key")
    listed = [item["path"] for item in manifest(archive)["withheld"]]
    assert (place in listed) == place.startswith("cache/")


@pytest.mark.parametrize("legacy,kind", [
    (legacy, kind) for legacy in ["no-wrapper", "old-wrapper"]
    for kind in ["renamed-pem", "embedded-pem", "secrets", "database"]
])
def test_upgrade_archive_contains_no_private_material(site, upgrade, legacy, kind):
    data, _, _ = site
    if kind == "database":
        marker = manual.ASSISTANT.encode()
    elif kind == "secrets":
        (data / "secrets").mkdir()
        marker = secrets.token_bytes(48)
        (data / "secrets" / "note").write_bytes(marker)
    else:
        marker = generated_key("PEM")
        if kind == "embedded-pem":
            marker = json.dumps(marker.decode()).encode()
        (data / "settings" / "opaque").write_bytes(marker)
        (data / "cache").mkdir()
        (data / "cache" / "opaque").write_bytes(marker)
    done, calls, archives = upgrade(manual.OLD_BACKUP if legacy == "old-wrapper" else None)
    assert calls == ["stop", "start"]
    if archives and contains(archives[0], marker):
        raise Mismatch("The upgrade published private material")
    assert done.returncode == 0 and len(archives) == 1, done.stderr


def test_current_backup_handles_link_quoted_path_and_pem(site, tmp_path):
    data, env, settings = site
    mail = (data / "settings/mail").rename(data / "메일 암호")
    alias = tmp_path / "다른 위치"
    alias.symlink_to(mail)
    settings.write_text(f"MODU_SMTP_PASSWORD_FILE='{alias}'\nMODU_OIDC_CLIENT_SECRET_FILE={data}/sso-client\n")
    key = generated_key("PEM")
    (data / "renamed").write_bytes(key)
    (data / "settings" / "config.json").write_text(json.dumps({"item": key.decode()}))
    archive = tmp_path / "backup.tar.gz"
    assert manual.run([REPO / "deploy/backup", archive], env).returncode == 0
    assert not manual.leaked(archive)
    with tarfile.open(archive) as tar:
        assert not {"renamed", "settings/config.json"}.intersection(tar.getnames())


def test_nonkey_example_does_not_remove_an_entire_file(site, tmp_path):
    data, env, _ = site
    note = data / "cache" / "run-notes.txt"
    note.parent.mkdir()
    note.write_text("보관할 기록\n-----BEGIN PRIVATE KEY-----\n예시입니다\n-----END PRIVATE KEY-----\n")
    archive = tmp_path / "backup.tar.gz"
    result = manual.run([REPO / "deploy/backup", archive], env)
    assert result.returncode == 0, result.stderr
    with tarfile.open(archive) as tar:
        if "cache/run-notes.txt" not in tar.getnames():
            raise Mismatch("An ordinary document was withheld")


def test_unknown_files_are_skipped_and_counted(site, tmp_path):
    """Ruling 4. What the product cannot name stays out; the result says how many files and which."""
    data, env, _ = site
    (data / "직접 둔 자료").mkdir()
    for name in ("직접 둔 자료/1", "직접 둔 자료/2", "note.txt"):
        (data / name).write_text("x")
    archive = tmp_path / "backup.tar.gz"
    result = manual.run([REPO / "deploy/backup", archive], env)
    assert result.returncode == 0, result.stderr
    assert "직접 둔 자료/" in result.stdout and "note.txt" in result.stdout
    skipped = manifest(archive)["skipped"]
    assert {"직접 둔 자료/", "note.txt"} <= set(skipped["names"])
    with tarfile.open(archive) as tar:
        assert not {"note.txt", "직접 둔 자료/1"} & set(tar.getnames())
    status = team_restore.read_backup_metadata(data, team_restore.BACKUP_STATUS)
    assert status["skippedFiles"] == skipped["files"] >= 3


def test_notice_uses_service_not_invoking_shell(tmp_path, monkeypatch):
    settings = tmp_path / "env"
    # Without a value the server reports two missed runs, so only 0 turns the alert off.
    settings.write_text("MODU_BACKUP_MAX_AGE_SECONDS=0\n")
    monkeypatch.setenv("MODU_SERVICE_ENV", str(settings))
    monkeypatch.setenv("MODU_BACKUP_MAX_AGE_SECONDS", "93600")
    if not service_environment.backup_alert_notice(tmp_path):
        raise Mismatch("No warning although the unit clears the value")


def test_upgrade_warns_before_first_sweep(site, upgrade):
    with site[2].open("a") as stream:
        stream.write("MODU_INSPECTION_COPY_RETENTION_DAYS=2\n")
    result, calls, _ = upgrade(manual.OLD_BACKUP)
    assert result.returncode == 0 and calls == ["stop", "start"]
    if "사본" not in result.stdout.partition("Stopping team service")[0] + result.stderr:
        raise Mismatch("No retention warning")


def test_literal_misconfiguration(site, tmp_path):
    data, env, settings = site
    marker = secrets.token_hex(24)
    settings.write_text(f"MODU_SMTP_PASSWORD_FILE={marker}\nMODU_OIDC_CLIENT_SECRET_FILE={data}/sso-client\n")
    archive = tmp_path / "backup.tar.gz"
    done = manual.run([REPO / "deploy/backup", archive], env)
    assert done.returncode == 1 and "MODU_SMTP_PASSWORD_FILE" in done.stderr and not archive.exists()
    if marker in done.stdout + done.stderr:
        raise Mismatch("The literal was printed")


@pytest.fixture
def installation(tmp_path):
    root = tmp_path / "시험 설치"
    root.mkdir()
    machine = rollback.Site(root)
    try:
        yield machine
    finally:
        if machine.pid.exists():
            machine.run("deploy/teamctl", "stop", check=False)


def test_refusal_starts_previous_https_installation(installation):
    s = installation
    target = s.release("backend/team_contents.py", "def beside_the_data(name):\n    return False\n\n\n"
                       "def written_by_product(*_):\n    raise ValueError('no list')\n")
    s.run("deploy/teamctl", "start")
    assert s.health() == 200
    refused = rollback.upgrade(s, target, check=False)
    assert refused.returncode == 1 and "The backup before the upgrade failed" in refused.stderr
    assert s.calls() == ["start", "stop", "start"] and s.head() == s.previous
    assert not list((s.data / "backups").rglob("*.tar.gz"))
    assert not list((s.data / "backups").glob(".backup-*"))
    assert s.health() == 200


def test_rollback_key_in_custom_directory(installation):
    s = installation
    (s.data / "tls").rename(s.data / "인증 자료")
    rollback.script(s.checkout / "deploy/teamctl", rollback.TEAMCTL.replace("/tls/", "/인증 자료/"))
    s.previous = s.commit()
    rollback.long_ago(s)
    s.run("deploy/teamctl", "start")
    assert s.health() == 200
    result = rollback.follow(s)[-1]
    assert result.returncode == 0 and s.head() == s.previous, result.stderr
    if not (s.data / "인증 자료/server.key").exists():
        raise Mismatch("Rollback reported success but HTTPS did not start")
    assert s.health() == 200 and "되돌리고 서비스를 시작했습니다" in result.stdout


def from_backup(s, archive, *options, **extra):
    """The first of the two steps with the option of the document, then the command it prints."""
    first = s.run("deploy/upgrade", "--return", "--from-backup", archive.name, *options, s.checkout,
                  s.checkout / "deploy/teamctl", check=False, **extra)
    command = [line.strip() for line in first.stdout.splitlines() if line.startswith("  MV_DATA=")]
    return [first, *(rollback.follow(s, command[0], **extra) if first.returncode == 3 else [])]


@pytest.mark.parametrize("recorded", [True, False], ids=["", "backup of an earlier release"])
def test_rollback_after_certificate_rotation(installation, recorded):
    """R2. The pair of the backup or a refusal with nothing changed; the present pair only when it is asked for."""
    s = installation
    archive = rollback.long_ago(s)
    if not recorded:
        without_record(archive, "tls")
    earlier = (s.data / "tls/server.key").read_bytes()
    for name in ("server.crt", "server.key"):
        (s.data / "tls" / name).unlink()
    s.run("deploy/self-signed-cert", "--name", "localhost")
    renewed = {name: (s.data / "tls" / name).read_bytes() for name in ("server.crt", "server.key")}
    assert renewed["server.crt"] != s.certificate
    s.run("deploy/teamctl", "start")
    before, release = s.calls(), s.head()

    refused, = from_backup(s, archive)
    assert refused.returncode == 1 and "--keep-current-certificate" in refused.stderr
    assert s.calls() == before and (s.data / "new only").exists()
    assert not list(s.data.parent.glob("team data.*")) and not (s.data / ".before-upgrade").exists()

    kept = from_backup(s, archive, "--keep-current-certificate")[-1]
    assert kept.returncode == 0, kept.stderr
    assert {name: (s.data / "tls" / name).read_bytes() for name in renewed} == renewed
    s.certificate = renewed["server.crt"]
    assert s.health() == 200 and not (s.data / "new only").exists()

    # With the earlier key back in its place the pair of the backup returns.
    saved, = s.data.parent.glob("team data.after-upgrade-*")
    s.run("deploy/teamctl", "stop")
    (s.data / "backups").rename(saved / "backups")
    s.data.rename(s.data.parent / "first return")
    saved.rename(s.data)
    s.run("git", "checkout", "-q", "--detach", release)
    (s.data / "tls/server.key").write_bytes(earlier)
    assert from_backup(s, archive)[-1].returncode == 0
    ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(s.data / "tls/server.crt", s.data / "tls/server.key")
    assert (s.data / "tls/server.key").read_bytes() == earlier


def without_record(archive, *names, **changed):
    """Write the archive again with a manifest that lacks ``names`` and has ``changed``."""
    import io

    again = archive.with_name("again")
    with tarfile.open(archive) as source, tarfile.open(again, "w:gz") as target:
        for item in source:
            content = source.extractfile(item).read() if item.isfile() else None
            if item.name == team_restore.MANIFEST:
                record = {key: value for key, value in json.loads(content).items() if key not in names}
                content = json.dumps({**record, **changed}).encode()
                item.size = len(content)
            target.addfile(item, io.BytesIO(content) if content is not None else None)
    again.replace(archive)


def double_commands(s):
    """Every outside step can be made to fail. No server runs behind this service control."""
    rollback.script(s.checkout / "deploy/teamctl", '#!/bin/sh\necho "$1" >> "$SERVICE_LOG"\n[ "$1" != "$FAIL" ]\n')
    rollback.script(s.checkout / "deploy/install", '#!/bin/sh\n[ "$FAIL" != install ]\n')
    s.previous = s.commit()
    rollback.script(s.checkout.parent / "bin/git", '#!/bin/sh\n'
                    'if [ "$1" = checkout ] && [ "$FAIL" = git ]; then exit 12; fi\nexec /usr/bin/git "$@"\n')


STEPS = {"mv": ("upgrade_return.py", "        os.rename(source, live / name)\n"),
         "cp": ("return_from_backup.py", "    source, target = data / name, copy / name\n")}


@pytest.mark.parametrize("step", ["archive", "damaged archive", "restore", "cp", "git", "mv", "install", "start"])
def test_rollback_failures_keep_a_recoverable_copy(installation, step):
    """Whatever fails: the data of the newer release is whole, and the same commands end in the earlier one."""
    s = installation
    double_commands(s)
    if step in STEPS:
        helper, at = STEPS[step]
        text = (s.checkout / "backend" / helper).read_text()
        assert text.count(at) == 1
        indent = at[:len(at) - len(at.lstrip())]
        (s.checkout / "backend" / helper).write_text(
            text.replace(at, f"{indent}if os.environ.get('FAIL') == {step!r}: raise OSError('no space left')\n{at}"))
        s.previous = s.commit()
    archive = rollback.long_ago(s)
    new, whole = s.head(), archive.read_bytes()
    if step == "archive":
        archive.unlink()
    elif step == "damaged archive":
        archive.write_bytes(whole[:len(whole) // 2])
    elif step == "restore":
        # Readable to the end, but not what it says it holds: found only when the restored data is compared.
        without_record(archive, projects={"missing": dict(photos=1)})
    result = from_backup(s, archive, FAIL=step, MV_UPGRADE_START_WAIT="0")[-1]
    assert result.returncode not in (0, 3) and result.stderr.strip()
    saved = list(s.data.parent.glob("team data.after-upgrade-*"))
    if step in {"archive", "damaged archive", "restore", "cp"}:  # refused while the service runs, and nothing is left
        assert s.head() == new and not s.log.exists() and not saved and (s.data / "new only").exists()
        assert not (s.data / ".before-upgrade").exists() and not (s.checkout / ".team-previous").exists()
    elif step == "git":
        assert s.head() == new and not saved and (s.data / "new only").exists()
        assert (s.data / team_restore.INCOMPLETE).exists()
    else:
        assert s.head() == s.previous and len(saved) == 1
        assert (s.data / team_restore.INCOMPLETE).exists() == (step == "mv")
        assert (saved[0] / "new only").exists() or (s.data / "new only").exists()
    archive.write_bytes(whole)
    done = rollback.follow(s, None if s.head() == new and not s.log.exists() else
                           f'"{s.checkout}/.team-previous/tools/upgrade" --return "$PWD" "$PWD/deploy/teamctl"',
                           MV_UPGRADE_START_WAIT="0")[-1]
    assert done.returncode == 0, (done.stdout, done.stderr)
    assert s.head() == s.previous and not (s.data / "new only").exists()
    assert (s.data / "tls/server.key").read_bytes() == s.key and s.calls()[-1] == "start"
    kept, = s.data.parent.glob("team data.after-upgrade-*")
    assert (kept / "new only").exists() and not (s.data / ".before-upgrade").exists()


def test_retry_after_older_install_failed(installation):
    """R3. The release that comes back has neither this script nor its helpers."""
    s = installation
    double_commands(s)
    names = ["deploy/upgrade", "backend/return_from_backup.py", "backend/upgrade_return.py", "backend/key_material.py",
             "backend/service_environment.py", "backend/product_version.py"]
    contents = {name: (s.checkout / name).read_bytes() for name in names}
    for name in names:
        (s.checkout / name).unlink()
    s.previous = s.commit()
    for name, content in contents.items():
        rollback.script(s.checkout / name, content.decode())
    rollback.long_ago(s)
    failed = rollback.follow(s, FAIL="install", steps=3, MV_UPGRADE_START_WAIT="0")[-1]
    assert failed.returncode == 1 and s.head() == s.previous and not (s.checkout / names[0]).exists()
    command = [line for line in failed.stderr.splitlines() if line.startswith("  MV_DATA=")][0].strip()
    retry, = rollback.follow(s, command, MV_UPGRADE_START_WAIT="0")
    assert retry.returncode == 0, retry.stderr
    assert not (s.data / "new only").exists() and (s.data / "tls/server.key").exists()


def test_rollback_ends_with_an_error_when_the_server_does_not_answer(installation):
    """The service control reports a start that worked; the server behind it never opens its port."""
    s = installation
    double_commands(s)
    rollback.long_ago(s)
    done = rollback.follow(s, steps=3, MV_UPGRADE_START_WAIT="2")[-1]
    assert done.returncode == 1 and "서비스의 시작을 확인하지 못했습니다" in done.stderr
    assert "서비스를 시작했습니다" not in done.stdout


def test_documented_external_upgrade_command_propagates_exit_code(installation):
    import re

    s = installation
    rollback.script(s.checkout / "deploy/upgrade", "#!/bin/sh\nexit 3\n")
    release = s.commit()
    text = (REPO / "docs/deploy.md").read_text()
    block, = [b for b in re.findall(r"\x60{3}bash\n(.*?)\x60{3}", text, re.S) if "upgrade_tool=$(mktemp)" in b]
    result = s.run("bash", "-c", block, check=False, MV_RELEASE=release)
    if result.returncode == 0:
        raise Mismatch("An upgrade that explicitly refused was reported as successful")
    assert result.returncode == 3


def test_backup_volume_capacity(tmp_path, monkeypatch):
    folder = tmp_path / "backups"
    folder.mkdir()
    (folder / "backup.tar.gz").write_bytes(bytes(100))
    monkeypatch.setattr(disk_space, "capacity", lambda p: (10000, 50 if Path(p) == folder else 9000, 25))
    if server_setup.backup_files(tmp_path).nextFits:
        raise Mismatch("Only the data filesystem was checked")


def test_partial_total_is_unknown(tmp_path):
    if os.geteuid() == 0:
        pytest.skip("Permission check requires a regular account")
    folder = tmp_path / "backups/scheduled"
    folder.mkdir(parents=True)
    (folder / "backup.tar.gz").write_bytes(bytes(100))
    folder.chmod(0)
    try:
        assert not os.access(folder, os.R_OK)
        total = server_setup.backup_files(tmp_path)
    finally:
        folder.chmod(0o700)
    if total is not None:
        raise Mismatch("A partial scan looked complete")


def test_clock_correction_after_backup(tmp_path, monkeypatch):
    folder = tmp_path / "backups"
    folder.mkdir()
    now = time.time()
    later = datetime.fromtimestamp(now + 10 * 86400, timezone.utc)
    (folder / team_restore.BACKUP_STATUS).write_text(json.dumps(dict(finishedAt=later.isoformat())))
    (folder / "last-scheduled-failure").touch()
    monkeypatch.setenv("MODU_BACKUP_MAX_AGE_SECONDS", "93600")
    issues = operations_status.storage_issues(tmp_path, now + 93601)
    if not set(issues) & {"backup_failed", "backup_overdue"}:
        raise Mismatch("Neither warning was raised")


@pytest.mark.parametrize("named_by", ["the last success", "the copy a return needs", "a record that cannot be read"])
def test_a_clean_up_never_deletes_the_upgrade_backup_that_is_still_needed(tmp_path, named_by):
    """The clock was set back: the newest backup has the oldest name, and three others were made before upgrades."""
    folder = tmp_path / "backups"
    folder.mkdir()
    names = [f"2026120{day}T000000Z-0123456789ab-abcdef01.tar.gz" for day in range(1, 6)]
    for name in names:
        # Only a backup that opens and is on record as a success counts among those that are kept.
        with tarfile.open(folder / name, "w:gz") as tar:
            tar.addfile(tarfile.TarInfo("snapshot"))
        team_restore.record_backup(tmp_path, dict(result="succeeded", kind="upgrade", archive=name,
                                                  sizeBytes=(folder / name).stat().st_size))
    assert backup_schedule.upgrades_to_remove(tmp_path) == [names[1], names[0]]
    if named_by == "the last success":
        (folder / team_restore.BACKUP_STATUS).write_text(json.dumps(dict(archive=names[0], sizeBytes=2**62)))
    elif named_by == "the copy a return needs":
        (tmp_path / ".before-upgrade").mkdir()
        (tmp_path / ".before-upgrade/return.json").write_text(json.dumps(dict(archive=str(folder / names[0]))))
    else:
        (folder / team_restore.BACKUP_STATUS).write_text("{")
    left = [names[1]] if named_by != "a record that cannot be read" else []
    assert backup_schedule.upgrades_to_remove(tmp_path) == left
    if left:
        (folder / "scheduled").mkdir()
        # Before a backup, when there is no room for it.
        assert backup_schedule.rotate(tmp_path, 7, None) == [folder / names[1]]
        assert sorted(path.name for path in folder.glob("*.tar.gz")) == [names[0], *names[2:]]


def test_partial_legacy_backup(tmp_path, monkeypatch):
    folder = tmp_path / "backups/scheduled"
    folder.mkdir(parents=True)
    (folder / "20261221T123456123456789Z.tar.gz").write_bytes(b"partial")
    monkeypatch.setenv("MODU_BACKUP_MAX_AGE_SECONDS", "93600")
    if "backup_overdue" not in operations_status.storage_issues(tmp_path, time.time()):
        raise Mismatch("A truncated legacy archive stopped the overdue alert")


def test_upgrade_receipt_matches_real_archive(installation):
    s = installation
    double_commands(s)
    target = s.release("deploy/install", "#!/bin/sh\nexit 0\n")
    # The stand-in installs nothing that serves; how long an upgrade waits for the server is not what is seen here.
    result = rollback.upgrade(s, target, MV_UPGRADE_START_WAIT="0")
    assert "Verified pre-upgrade backup" in result.stdout
    status = team_restore.read_backup_metadata(s.data, team_restore.BACKUP_STATUS)
    archive, = (s.data / "backups").glob("*.tar.gz")
    if archive.name != status["archive"]:
        raise Mismatch("The receipt cannot identify the saved archive")


def test_many_backups_and_exact_reserve(tmp_path, monkeypatch):
    folder = tmp_path / "backups"
    folder.mkdir()
    for n in range(2048):
        (folder / f"{n}.tar.gz").write_bytes(b"1234")
    for free in (103, 104):
        monkeypatch.setattr(disk_space, "capacity", lambda p: (10000, free, 100))
        view = server_setup.backup_files(tmp_path)
        assert view.count == view.keptCount == 2048
        assert view.bytes == view.keptBytes == 8192
        assert view.nextFits == (free == 104)


@pytest.mark.parametrize("registered", ["now", "by an earlier release", "through another path"])
def test_registered_input_inside_other_output(tmp_path, monkeypatch, registered):
    """D8. Refused now. Where an earlier release accepted it, nothing inside the input folder is deleted."""
    from backend.api.v2 import inspection_folders as folders

    output, other = tmp_path / "allowed/output", tmp_path / "allowed/other"
    for folder in (output, other):
        folder.mkdir(parents=True)
    photo = publish(output)
    beside = publish(output, name="다른 작업")
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(other.parent))
    server = installed(output)
    if registered == "now":
        server.sign_in()
        with pytest.raises(folders.ApiV2Error) as refused:
            folders.add_registered_folder(server.request, folders.FolderRegistration(name="입력", input=str(photo.parent)))
        assert refused.value.code == "overlapping_folders" and "보관함" in refused.value.message
        return
    path = photo.parent
    if registered == "through another path":
        # The same folder under another name, as a bind mount would show it.
        path = tmp_path / "alias"
        path.symlink_to(photo.parent, target_is_directory=True)
    server.register("입력", input=path)
    monkeypatch.setattr(retention.time, "time", lambda: 2**33)
    run_loop(in_force(server), monkeypatch)
    assert photo.exists() and not beside.exists()
    report = next(item for item in copy_records.copy_reports(server.request).items if item.name == "보관함")
    assert report.left == {"input": 1} and report.removed == 1


def test_uncertain_copy_after_ten_ordinary_files(tmp_path):
    """D9. Every file is looked at, so a marked copy among many ordinary ones is counted."""
    own = tmp_path / "직접 보관"
    own.mkdir()
    for i in range(11):
        (own / str(i)).touch()
    with os.scandir(own) as entries:
        last = list(entries)[-1]
    os.setxattr(last.path, retention.EARLIER_MARK, b"1")
    assert installed(tmp_path).survey() == (1, [own.name], True)


def test_new_capture_published_during_cleanup(tmp_path, monkeypatch):
    """D10. A photo published under the name between the check and the delete survives."""
    photo = publish(tmp_path)
    new = tmp_path / "new"
    new.write_bytes(b"new capture")
    unlink, unlinked = os.unlink, []

    def publish_then_unlink(name, **options):
        if not unlinked:
            new.replace(photo)
        unlinked.append(name)
        return unlink(name, **options)

    with monkeypatch.context() as patch:
        patch.setattr(retention.os, "unlink", publish_then_unlink)
        assert sweep(tmp_path).removed == 1
    assert unlinked and photo.read_bytes() == b"new capture"


def test_clock_change_preserves_the_last_scheduled_backup(site):
    data, env, _ = site
    folder = data / "backups/scheduled"
    folder.mkdir(parents=True)
    previous = folder / "20991221T123456123456789Z.tar.gz"
    assert manual.run([REPO / "deploy/backup", previous], env).returncode == 0
    done = manual.run([REPO / "deploy/backup-scheduled"], dict(env, MV_BACKUP_KEEP="1"))
    assert done.returncode == 0
    status = team_restore.read_backup_metadata(data, team_restore.BACKUP_STATUS)
    assert status["kind"] == "scheduled" and status["archive"] != previous.name
    if not (folder / status["archive"]).exists():
        raise Mismatch("The latest backup was deleted")


def test_two_unprotected_names_do_not_change_copy_mark(tmp_path):
    import unicodedata

    for name in ("Saved", "saved", "개인", unicodedata.normalize("NFD", "개인")):
        (tmp_path / name).mkdir()
    src = publish(tmp_path)
    os.setxattr(src, retention.EARLIER_MARK, b"1")
    for folder in list(tmp_path.iterdir()):
        if folder.is_dir() and folder != src.parents[1] and folder.name != "server data":
            shutil.copy2(src, folder / src.name)
    assert sweep(tmp_path).removed == 1
    count, folders, complete = installed(tmp_path).survey()
    assert (count, len(folders), complete) == (4, 4, True)
    assert len(list(tmp_path.glob("*/1-photo.jpg"))) == 4


def test_relative_setting_with_normal_working_directory(site, tmp_path):
    data, env, settings = site
    settings.write_text(f"MODU_SMTP_PASSWORD_FILE={os.path.relpath(data / 'settings/mail', REPO)}\n"
                        f"MODU_OIDC_CLIENT_SECRET_FILE={data}/sso-client\n")
    archive = tmp_path / "backup.tar.gz"
    assert manual.run([REPO / "deploy/backup", archive], env, cwd=tmp_path).returncode == 0
    assert not manual.leaked(archive)


def test_refusal_cleans_up_before_restart(site, tmp_path, upgrade):
    # The service double observes only presence, never contents, during the restart.
    controller = tmp_path / "teamctl"
    manual.script(controller, """#!/bin/sh
echo "$1" >> "$SYSTEMCTL_LOG.controller"
if [ "$1" = start ]; then
  for file in "$MV_DATA"/backups/.backup-* "$MV_DATA"/backups/*.tar.gz; do
    if [ -s "$file" ]; then touch "$MV_DATA/seen-at-restart"; fi
  done
fi
exit 0
""".replace("$SYSTEMCTL_LOG.controller", str(tmp_path / "teamctl.log")))
    manual.fail_the_backup(site[0])
    done, calls, archives = upgrade(manual.OLDEST_BACKUP)
    assert done.returncode == 1 and calls == ["stop", "start"] and not archives
    assert "The backup before the upgrade failed" in done.stderr
    if (site[0] / "seen-at-restart").exists():
        raise Mismatch("A rejected temporary archive survived until restart")


def test_preflight_refuses_before_stop(installation):
    s = installation
    (s.checkout / "backend/service_environment.py").unlink()
    target = s.commit()
    s.run("git", "checkout", "-q", "--detach", s.previous)
    refused = rollback.upgrade(s, target, check=False)
    assert refused.returncode == 1 and "service_environment.py" in refused.stderr
    assert not s.log.exists() and s.head() == s.previous
    target = s.release("deploy/install", "#!/bin/sh\nexit 23\n")
    refused = rollback.upgrade(s, target, check=False, MODU_SERVICE_ENV=str(s.data))
    assert refused.returncode == 1 and "서비스 환경 파일을 읽을 수 없어" in refused.stderr
    assert not s.log.exists() and s.head() == s.previous


def test_alert_rearms_when_issue_clears(tmp_path, monkeypatch):
    from backend.api.v2 import alert_mail, alert_retries, decision_records

    monkeypatch.setattr(operations_status.store, "v2_dir", lambda _: tmp_path)
    project = dict(id="sample")
    current = dict(watches=[], lineKeys=[], storageIssues=["backup_overdue"])
    monkeypatch.setattr(operations_status, "status", lambda *a, **kw: current)
    monkeypatch.setattr(alert_mail, "queue", lambda *a: None)
    monkeypatch.setattr(alert_retries, "webhook_enabled", lambda _: True)
    with decision_records.connection(tmp_path):
        pass
    for now, active in enumerate([True, True, False, True], start=1):
        current["storageIssues"] = ["backup_overdue"] if active else []
        operations_status.queue_alerts(project, now=now)
    with decision_records.connection(tmp_path) as db:
        rows = db.execute("select body from mes.outbox").fetchall()
    assert [json.loads(row[0])["type"] for row in rows] == ["backup_overdue"] * 2
