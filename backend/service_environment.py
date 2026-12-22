"""What the installed service is set to, for commands started without its environment.

The first use is the secret files the settings name (mail password, single sign-on client secret). A backup must leave these files out however it is started. The timer starts it with the service environment; an
administrator's shell and deploy/upgrade do not have it. So the names come from this process *and* from the service
itself. Only the settings named here are looked at, and the secret files themselves are never opened.

deploy/upgrade also asks here what is installed, so that the next release is installed for the same device and with the
same optional engines.

Standard library only: deploy/upgrade pipes this file from the new release into the Python of the old one.

    python service_environment.py env DATA              VARIABLE=/path lines an older release's backup understands
    python service_environment.py exclude DATA          ./path lines for tar
    python service_environment.py verify DATA ARCHIVE   exit 1 when the archive holds one of the files
    python service_environment.py backup-alert DATA           a notice when the overdue-backup alert is off
    python service_environment.py upgrade DATA CHECKOUT       NAME=value lines the upgrade and its checks run with
    python service_environment.py installed DATA CHECKOUT     exit 1 when the installer recorded another composition
"""

import hashlib
import os
from pathlib import Path
import pwd
import re
import shlex
import subprocess
import sys

SECRET_FILE_ENV = {"MODU_SMTP_PASSWORD_FILE": "mail", "MODU_OIDC_CLIENT_SECRET_FILE": "sso"}
BACKUP_ALERT = "MODU_BACKUP_MAX_AGE_SECONDS"
# What the installer, the check before an upgrade and the receiver check read from their environment. The service leaves
# the first two unset on purpose when it uses the defaults: a value of the administrator's shell must not replace that.
OWN = ("PRETRAINED_WEIGHTS_CACHE_DIR", "MODU_WEBHOOK_ALLOWLIST")
DEVICES = ("CUDA_VISIBLE_DEVICES", "MV_INSPECTION_DEVICE")
# deploy/install records "device:0:1:..." with the options in this order.
RECEIPT = Path(".team-backend") / ".installed-options"
OPTIONS = {"ANOMALY": ".team-anomaly", "RFDETR_OBB": ".team-rfdetr-obb", "OCR_TRAIN": ".team-ocr-train",
           "ENHANCEMENT": ".team-enhancement", "OCR": None, "OCR_SERVER": None}
NEED_CUDA = ("ANOMALY", "RFDETR_OBB")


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
    return [(name, value) for name, value in found + _assigned(root) if name in names and value]


def _pairs(lines):
    for line in lines:
        name, _, value = line.partition("=")
        value = value.strip()
        if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1].strip()
        yield name.strip(), value


def _assigned(root, own=False):
    """(name, value) of every line the service's own settings hold, in order. own: only of a service of this data folder."""
    files, assignments = _service_files(root)
    found = []
    for lines in [assignments, *(_assignments(path) for path in dict.fromkeys(files))]:
        pairs = list(_pairs(lines))
        elsewhere = dict(pairs).get("MV_DATA")
        if not (own and elsewhere and Path(elsewhere).resolve() != Path(root).resolve()):
            found += pairs
    return found


def service_settings(root, names):
    """{name: value} the service sets, the last one in force. An empty value counts: it can switch a device off."""
    return {name: value for name, value in _assigned(root, own=True) if name in names}


def _receipt(checkout):
    """(device, {option: installed}) as deploy/install recorded it, or None when there is no record this file can read."""
    try:
        device, *flags = (checkout / RECEIPT).read_text(encoding="utf-8").strip().split(":")
    except (FileNotFoundError, NotADirectoryError):
        return None
    return (device, {name: flag == "1" for name, flag in zip(OPTIONS, flags)}) if len(flags) == len(OPTIONS) else None


def _fetched(root, checkout, option):
    """Whether the installer's own file of this option lies in the data folder. A file somebody else put there is not."""
    listed = checkout / "deploy" / "optional-weights.tsv"
    for line in listed.read_text(encoding="utf-8").splitlines() if listed.is_file() else ():
        group, target, digest, *_ = line.split("\t")
        path = Path(root) / "weights" / target
        if group == f"MV_ENABLE_{option}":
            if not path.is_file():
                return False
            with path.open("rb") as stream:
                return hashlib.file_digest(stream, "sha256").hexdigest() == digest
    return False


def composition(root, checkout, device=None):
    """(device, {option: installed}): what the installation has, whatever the last installer run was told.

    An engine folder stays and stays in use when a later installation did not name it, so the folders count too."""
    recorded, options = _receipt(checkout) or (None, {})
    found = {name: options.get(name, False) or (os.access(checkout / folder / "bin" / "python", os.X_OK) if folder
                                                else _fetched(root, checkout, name)) for name, folder in OPTIONS.items()}
    built = [re.search(r"^cuda\b[^=\n]*=\s*['\"]", path.read_text(encoding="utf-8"), re.M) for path in
             checkout.glob(".team-engine/lib/python3*/site-packages/torch/version.py")]
    gpu = "cuda" in (recorded, device) or any(built) or any(found[name] for name in NEED_CUDA)
    return "cuda" if gpu else "cpu", found


def upgrade_settings(root, checkout):
    """{name: value} for the commands of an upgrade. Refuses a composition that would take something away."""
    known = dict(_assigned(root, own=True))
    settings = {name: known[name] for name in OWN + DEVICES if name in known}
    if known:
        settings.update({name: "" for name in OWN if name not in known})
    device, options = composition(root, checkout, known.get("MV_DEVICE"))
    asked = os.environ.get("MV_DEVICE") or device
    if asked not in ("cpu", "cuda"):
        raise ValueError("학습 장치를 MV_DEVICE=cpu 또는 MV_DEVICE=cuda로 설정하십시오.")
    dropped = ["MV_DEVICE=cpu"] if (asked, device) == ("cpu", "cuda") else []
    settings["MV_DEVICE"] = asked
    for name, installed in options.items():
        said = os.environ.get(f"MV_ENABLE_{name}") or str(int(installed))
        if installed and said != "1":
            dropped.append(f"MV_ENABLE_{name}={said}")
        settings[f"MV_ENABLE_{name}"] = said
    if dropped:
        raise ValueError(f"지금 설치된 구성을 줄이는 설정이 있어 업그레이드를 시작하지 않았습니다: {', '.join(dropped)}. 이 변수를 지우고 "
                         "다시 실행하면 설치된 구성 그대로 새 버전을 설치합니다. 구성을 줄이려면 업그레이드를 마친 뒤 따로 바꾸십시오.")
    if asked != "cuda" and any(settings[f"MV_ENABLE_{name}"] == "1" for name in NEED_CUDA):
        raise ValueError("이상 영역 찾기와 회전 박스 선택 엔진은 MV_DEVICE=cuda에서만 설치할 수 있습니다.")
    return settings


def installed_differs(checkout):
    """What the installer left out although this environment names it, or nothing. Nothing either without a record."""
    recorded = _receipt(checkout)
    if recorded is None:
        return []
    device, options = recorded
    asked = os.environ.get("MV_DEVICE")
    return ([f"MV_DEVICE={asked}"] if asked != device else []) + [
        f"MV_ENABLE_{name}=1" for name, there in options.items() if os.environ.get(f"MV_ENABLE_{name}") == "1" and not there]


def secret_files(root):
    """[(variable, resolved path)]. Every value found counts, not only the one in force."""
    return list(dict.fromkeys((name, Path(value).resolve()) for name, value in _settings(root, SECRET_FILE_ENV)))


def backup_alert_notice(root):
    value = dict(_settings(root, [BACKUP_ALERT])).get(BACKUP_ALERT, "0")
    if value.isdecimal() and int(value) > 0:
        return ""
    return ("백업 기한 초과 알림이 꺼져 있습니다. 백업이 며칠째 없어도 알리지 않습니다. 켜려면 서비스 환경 파일"
            f"(기본 위치 ~/.config/modu-team/env)에 {BACKUP_ALERT}=93600을 적고 "
            "deploy/teamctl restart로 서비스를 다시 시작하십시오. 하루 한 번 백업에 두 시간의 여유를 둔 값입니다.")


def inside(root, path):
    """The file's place in the data folder, or None when it lies elsewhere."""
    root = Path(root).resolve()
    return path.relative_to(root).as_posix() if path != root and path.is_relative_to(root) else None


def main(action, root, place=None):
    if action == "backup-alert":
        print(backup_alert_notice(root))
        return 0
    if action == "upgrade":
        print("\n".join(f"{name}={value}" for name, value in upgrade_settings(root, Path(place)).items()))
        return 0
    if action == "installed":
        if missing := installed_differs(Path(place)):
            print(f"새 버전이 설치된 구성을 그대로 설치하지 않았습니다: {', '.join(missing)}", file=sys.stderr)
        return 1 if missing else 0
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

    with tarfile.open(place) as tar:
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
