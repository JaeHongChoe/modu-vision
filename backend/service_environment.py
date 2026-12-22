"""What the installed service is set to, for commands started without its environment.

The first use is the secret files the settings name (mail password, single sign-on client secret). A backup must leave these files out however it is started. The timer starts it with the service environment; an
administrator's shell and deploy/upgrade do not have it. So the names come from this process *and* from the service
itself. Only the settings named here are looked at, and the secret files themselves are never opened.

Standard library only: deploy/upgrade pipes this file from the new release into the Python of the old one.

    python service_environment.py env DATA              VARIABLE=/path lines an older release's backup understands
    python service_environment.py exclude DATA          ./path lines for tar
    python service_environment.py verify DATA ARCHIVE   exit 1 when the archive holds one of the files
    python service_environment.py backup-alert DATA           a notice when the overdue-backup alert is off
"""

import os
from pathlib import Path
import pwd
import shlex
import subprocess
import sys

SECRET_FILE_ENV = {"MODU_SMTP_PASSWORD_FILE": "mail", "MODU_OIDC_CLIENT_SECRET_FILE": "sso"}
BACKUP_ALERT = "MODU_BACKUP_MAX_AGE_SECONDS"


def _service_files(root):
    """(environment files, assignments) of the service. MODU_SERVICE_ENV names the file when it is not the usual one."""
    named = os.environ.get("MODU_SERVICE_ENV", "").strip()
    if named:
        return [Path(named)], []
    config = os.environ.get("XDG_CONFIG_HOME", "").strip() or Path.home() / ".config"
    files, assignments = [Path(config) / "modu-team" / "env"], []
    try:
        # Someone else, root included, may start the backup of the service account's data folder.
        files.append(Path(pwd.getpwuid(Path(root).stat().st_uid).pw_dir) / ".config" / "modu-team" / "env")
    except (KeyError, OSError):
        pass
    unit = os.environ.get("MV_TEAM_UNIT", "").strip() or "modu-team.service"
    try:
        shown = subprocess.run(["systemctl", "--user", "show", unit, "-p", "EnvironmentFiles", "-p", "Environment"],
                               capture_output=True, encoding="utf-8", errors="surrogateescape", timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return files, assignments  # no user service manager here: the usual file still counts
    for line in shown.stdout.splitlines() if shown.returncode == 0 else ():
        kind, _, value = line.partition("=")
        if kind == "EnvironmentFiles" and value:
            files.append(Path(value.rpartition(" (ignore_errors=")[0] or value))
        elif kind == "Environment":
            try:
                assignments += shlex.split(value)
            except ValueError:
                assignments += value.split()
    return files, assignments


def _assignments(path):
    try:
        text = path.read_bytes().decode("utf-8", errors="surrogateescape")
    except FileNotFoundError:
        return []
    except OSError as exc:
        raise ValueError(f"서비스 환경 파일을 읽을 수 없어 백업에서 뺄 비밀 파일을 확인하지 못했습니다. "
                         f"파일의 권한을 확인하십시오. {path}") from exc
    lines = text.replace("\\\r\n", "").replace("\\\n", "").splitlines()
    return [line.strip() for line in lines if line.strip()[:1] not in ("", "#", ";")]


def _settings(root, names):
    """Every (name, value) found, the service's own last."""
    found = [(name, os.environ.get(name, "")) for name in names]
    files, assignments = _service_files(root)
    for line in assignments + [line for path in dict.fromkeys(files) for line in _assignments(path)]:
        name, _, value = line.partition("=")
        value = value.strip()
        if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1].strip()
        found.append((name.strip(), value))
    return [(name, value) for name, value in found if name in names and value]


def secret_files(root):
    """[(variable, resolved path)]. Every value found counts, not only the one in force."""
    return list(dict.fromkeys((name, Path(value).resolve()) for name, value in _settings(root, SECRET_FILE_ENV)))


def backup_alert_notice(root):
    value = dict(_settings(root, [BACKUP_ALERT])).get(BACKUP_ALERT, "").strip()
    if not value or value.isdecimal() and int(value) > 0:
        return ""  # without a setting the server reports two missed runs
    return ("백업 기한 초과 알림이 꺼져 있습니다. 백업이 며칠째 없어도 알리지 않습니다. 켜려면 서비스 환경 파일"
            f"(기본 위치 ~/.config/modu-team/env)에 {BACKUP_ALERT}=93600을 적고 "
            "deploy/teamctl restart로 서비스를 다시 시작하십시오. 하루 한 번 백업에 두 시간의 여유를 둔 값입니다.")


def inside(root, path):
    """The file's place in the data folder, or None when it lies elsewhere."""
    root = Path(root).resolve()
    return path.relative_to(root).as_posix() if path != root and path.is_relative_to(root) else None


def main(action, root, archive=None):
    if action == "backup-alert":
        print(backup_alert_notice(root))
        return 0
    found = secret_files(root)
    if action == "env":
        for name, path in dict(found).items():
            print(f"{name}={path}")
        return 0
    held = sorted({name for _, path in found if (name := inside(root, path))})
    if action == "exclude":
        print("\n".join(f"./{name}" for name in ["secrets", *held]))
        return 0
    import tarfile

    with tarfile.open(archive) as tar:
        names = {name.removeprefix("./") for name in tar.getnames()}
    leaked = [name for name in held if name in names]
    if leaked:
        print("백업에 비밀 파일이 들어 있어 백업 파일을 지웁니다. 비밀 파일을 데이터 폴더 밖으로 옮기고 서비스 환경 파일의 "
              f"경로를 고친 뒤 다시 실행하십시오. {', '.join(leaked)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(*sys.argv[1:]))
    except ValueError as exc:
        print(exc, file=sys.stderr)
        sys.exit(1)
