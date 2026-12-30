"""A backup holds neither the mail password nor the single sign-on secret, however it is started.

The service environment names the two files. Before 2026-12-22 a backup left them out only when that environment was
loaded: the timer had it, an administrator's shell and deploy/upgrade did not. Here nothing hands the two variables to
the command. The real deploy scripts run as an administrator starts them, against a service environment file on disk.
"""
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux deploy scripts")

REPO = Path(__file__).resolve().parents[2]
MAIL, SSO, ASSISTANT, TLS = "mail-relay-secret", "single-sign-on-secret", "assistant-api-key", "tlskeybody"
SYSTEMCTL = """#!/bin/sh
echo "$*" >> "$SYSTEMCTL_LOG"
case "$*" in
    *EnvironmentFiles*) echo "EnvironmentFiles=$UNIT_ENV (ignore_errors=no)";;
    *ActiveState*) echo inactive;;
esac
"""


def script(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


@pytest.fixture
def site(tmp_path):
    """(data folder, environment of an administrator's shell, service environment file)."""
    data, home = tmp_path / "data", tmp_path / "home"
    (data / "projects").mkdir(parents=True)
    from backend.tests.prepared_installation import prepare
    prepare(data)
    (data / "settings").mkdir()
    (data / "settings" / "mail").write_text(MAIL)
    (data / "sso-client").write_text(SSO)
    (data / "tls").mkdir()
    (data / "tls" / "server.key").write_text(f"-----BEGIN PRIVATE KEY-----\n{TLS}\n-----END PRIVATE KEY-----\n")
    (data / "tls" / "server.crt").write_text("certificate")
    (data / "assistant").mkdir()
    with sqlite3.connect(data / "assistant" / "assistant.sqlite") as db:
        db.execute("create table settings(secret text)")
        db.execute("insert into settings values (?)", (ASSISTANT,))
    service = home / ".config" / "modu-team" / "env"
    service.parent.mkdir(parents=True)
    service.write_text(f'MV_DATA={data}\n# comment\nMODU_SMTP_PASSWORD_FILE="{data}/settings/mail"\n'
                       f"MODU_OIDC_CLIENT_SECRET_FILE={data}/sso-client\n")
    script(tmp_path / "bin" / "systemctl", SYSTEMCTL)
    env = {"PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}", "HOME": str(home), "LANG": "C.UTF-8",
           "MV_DATA": str(data), "VISION_AI_PYTHON": sys.executable, "SYSTEMCTL_LOG": str(tmp_path / "systemctl.log"),
           "UNIT_ENV": str(service), "GIT_CONFIG_GLOBAL": os.devnull}
    return data, env, service


def leaked(archive):
    found = []
    with tarfile.open(archive) as tar:
        for item in tar:
            content = tar.extractfile(item).read() if item.isfile() else b""
            found += [(secret, item.name) for secret in (MAIL, SSO) if secret.encode() in content]
    return found


def run(args, env, **options):
    return subprocess.run([str(arg) for arg in args], env=env, capture_output=True, text=True, timeout=120, **options)


@pytest.mark.parametrize("start", ["by hand", "stopping the service", "by the timer"])
def test_a_backup_leaves_out_the_mail_and_sign_on_secrets(site, tmp_path, start):
    data, env, _ = site
    archive = tmp_path / "backup.tar.gz"
    if start == "by the timer":
        done = run([REPO / "deploy" / "backup-scheduled"], env)
        archive = next((data / "backups" / "scheduled").glob("*.tar.gz"), None)
    else:
        options = ["--stop-service"] if start == "stopping the service" else []
        done = run([REPO / "deploy" / "backup", *options, archive], env)
    assert done.returncode == 0, done.stderr
    assert not leaked(archive)


def test_a_unit_with_its_own_environment_file_is_asked_too(site, tmp_path):
    data, env, service = site
    elsewhere = tmp_path / "vision.env"
    service.rename(elsewhere)
    archive = tmp_path / "backup.tar.gz"
    done = run([REPO / "deploy" / "backup", archive], {**env, "UNIT_ENV": str(elsewhere)})
    assert done.returncode == 0, done.stderr
    assert not leaked(archive)


def test_no_backup_is_made_when_the_service_settings_cannot_be_read(site, tmp_path):
    _, env, service = site
    service.unlink()
    service.mkdir()  # unreadable for every account, root included
    archive = tmp_path / "backup.tar.gz"
    done = run([REPO / "deploy" / "backup", archive], env)
    assert done.returncode == 1 and "서비스 환경 파일을 읽을 수 없어" in done.stderr
    assert not archive.exists()


def test_a_restore_ends_with_what_has_to_be_entered_again(site, tmp_path):
    data, env, service = site
    outside = tmp_path / "outside-mail"
    outside.write_text(MAIL)
    service.write_text(service.read_text().replace(f"{data}/settings/mail", str(outside)))
    archive = tmp_path / "backup.tar.gz"
    assert run([REPO / "deploy" / "backup", archive], env).returncode == 0
    done = run([REPO / "deploy" / "restore", archive], {**env, "MV_DATA": str(tmp_path / "restored")})
    assert done.returncode == 0, done.stderr
    before, _, after = done.stdout.partition("복원 완료 · ")
    assert after and "재설정 필요" not in before
    for expected in ("개인 키 tls/server.key", "도우미 키", f"메일 중계 서버 암호({outside})",
                     "클라이언트 암호(sso-client)", "서비스 환경 파일"):
        assert expected in after, (expected, after)


def test_a_restore_without_a_record_of_the_secrets_says_so_at_the_end(site, tmp_path):
    data, env, _ = site
    archive = tmp_path / "old.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        tar.add(data, arcname=".")
    done = run([REPO / "deploy" / "restore", archive], {**env, "MV_DATA": str(tmp_path / "restored")})
    assert done.returncode == 0, done.stderr
    after = done.stdout.partition("복원 완료 · ")[2]
    assert "HTTPS 개인 키, 도우미 키, 메일 중계 서버 암호" in after, done.stdout


# deploy/backup of an installed older release: it leaves out what its own environment names, or knows nothing of it.
# An upgrade runs neither of them.
OLD_BACKUP = """#!/usr/bin/env bash
set -eu
tar -C "$MV_DATA" --exclude=./backups --exclude="./${MODU_SMTP_PASSWORD_FILE#"$MV_DATA/"}" \\
    --exclude="./${MODU_OIDC_CLIENT_SECRET_FILE#"$MV_DATA/"}" -czf "$1" .
"""
OLDEST_BACKUP = """#!/usr/bin/env bash
set -eu
tar -C "$MV_DATA" --exclude=./backups -czf "$1" .
"""


@pytest.fixture
def upgrade(site, tmp_path):
    """Run the real deploy/upgrade on a small checkout whose installed release has the given deploy/backup."""
    data, env, _ = site
    checkout, tools = tmp_path / "checkout", tmp_path / "bin"
    script(tools / "uv", "#!/bin/sh\nexit 0\n")
    script(tools / "npm", "#!/bin/sh\nexit 0\n")
    script(tools / "node", "#!/bin/sh\necho 24\n")
    script(tmp_path / "teamctl", f'#!/bin/sh\necho "$1" >> "{tmp_path}/teamctl.log"\n')
    git = ["git", "-C", checkout, "-c", "user.name=test", "-c", "user.email=test@invalid"]

    def commit():
        for command in (["add", "-A"], ["commit", "-q", "-m", "release"]):
            done = run([*git, *command], env)
            assert done.returncode == 0, done.stderr
        return run([*git, "rev-parse", "HEAD"], env).stdout.strip()

    def start(old_backup, install="#!/bin/sh\nexit 0\n", wrap=()):
        script(checkout / "deploy" / "install", "#!/bin/sh\nexit 0\n")
        (checkout / ".gitignore").write_text(".team-backend\n")
        if old_backup:
            script(checkout / "deploy" / "backup", old_backup)
        run(["git", "init", "-q", checkout], env)
        previous = commit()
        shutil.copy2(REPO / "deploy" / "RELEASE", checkout / "deploy" / "RELEASE")
        shutil.copytree(REPO / "backend", checkout / "backend", ignore=shutil.ignore_patterns("tests", "__pycache__"))
        script(checkout / "deploy" / "install", install)
        shutil.copy2(REPO / "deploy" / "RELEASE", checkout / "deploy")
        shutil.copy2(REPO / "deploy/prepared.py", checkout / "deploy")
        release = commit()
        assert run([*git, "checkout", "-q", "--detach", previous], env).returncode == 0
        # The new tool runs before checkout. Its version must travel with it even while the installed
        # release has no version file.
        script(checkout / ".team-backend" / "bin" / "python",
               f'#!/bin/sh\nif [ "$1" = -P ]; then test -s "${{PYTHONPATH%%:*}}/deploy/RELEASE" || exit 77; fi\n'
               f'exec "{sys.executable}" "$@"\n')
        done = run([*wrap, REPO / "deploy" / "upgrade", checkout, tmp_path / "teamctl", release],
                   {**env, "MV_UPGRADE_START_WAIT": "0"})  # the controller here starts nothing
        calls = tmp_path / "teamctl.log"
        return done, calls.read_text().split() if calls.exists() else [], list((data / "backups").glob("*.tar.gz"))

    return start


@pytest.mark.parametrize("old_backup", [OLD_BACKUP, OLDEST_BACKUP, None],
                         ids=["older release", "release that knows no secrets", "release without deploy/backup"])
def test_the_backup_before_an_upgrade_leaves_them_out(upgrade, old_backup):
    done, service, archives = upgrade(old_backup)
    assert done.returncode == 0, done.stderr
    assert service == ["stop", "start"] and len(archives) == 1
    assert not leaked(archives[0])


@pytest.mark.parametrize("setting,told", [
    ("", False), ("MODU_BACKUP_MAX_AGE_SECONDS=0\n", True), ("MODU_BACKUP_MAX_AGE_SECONDS=93600\n", False)])
def test_an_upgrade_says_when_the_overdue_backup_alert_is_off_and_changes_nothing(upgrade, site, setting, told):
    service = site[2]
    service.write_text(service.read_text() + setting)
    before = service.read_bytes()
    done, _, _ = upgrade(OLD_BACKUP)
    assert done.returncode == 0, done.stderr
    last = done.stdout.splitlines()[-1]
    assert ("백업 기한 초과 알림이 꺼져 있습니다" in last and "MODU_BACKUP_MAX_AGE_SECONDS=93600" in last) == told, done.stdout
    assert service.read_bytes() == before


def fail_the_backup(data):
    """The check before the stop passes, the backup itself does not: a store in the data folder is no database."""
    (data / "assistant/assistant.sqlite").write_bytes(b"not a database" * 100)


def test_a_failed_backup_leaves_nothing_behind_and_starts_the_service_again(upgrade, site):
    fail_the_backup(site[0])
    done, service, archives = upgrade(OLDEST_BACKUP)
    assert done.returncode == 1 and "The backup before the upgrade failed" in done.stderr
    assert service == ["stop", "start"] and not archives
    assert not [path for path in (site[0] / "backups").iterdir() if path.name.startswith(".backup-")]
