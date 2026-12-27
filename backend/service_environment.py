"""What the installed service is set to, for commands started without its environment.

The first use is the secret files the settings name (mail password, single sign-on client secret). A backup must leave
these files out however it is started. The timer starts it with the service environment; an administrator's shell and
deploy/upgrade do not have it. So the names come from this process *and* from the service itself. Only the settings
named here are looked at, and the secret files themselves are never opened.

When it cannot be known what the service is set to, there is no answer: ``Undetermined`` is raised and the backup stops.
An installation without the service (deploy/run, a container) says so with MODU_SERVICE_ENV=/dev/null.

Standard library only: deploy/upgrade also runs this file from the new release with the Python of the old one.

    python service_environment.py backup-alert DATA    a notice when the overdue-backup alert is off
    python service_environment.py left-out DATA        the files in DATA that no backup holds, one path below DATA per line
"""

import glob
import os
from pathlib import Path
import pwd
import re
import subprocess
import sys

SECRET_FILE_ENV = {"MODU_SMTP_PASSWORD_FILE": "mail", "MODU_OIDC_CLIENT_SECRET_FILE": "sso"}
BACKUP_ALERT = "MODU_BACKUP_MAX_AGE_SECONDS"
NO_SERVICE = "서비스 없이 쓰는 설치라면 MODU_SERVICE_ENV=/dev/null을 지정하십시오."


class Undetermined(ValueError):
    """The settings of the service are not known, so neither are the files a backup must leave out."""


def parse(text):
    """[(name, value)] of an EnvironmentFile, by the rules of the service manager (systemd, src/basic/env-file.c).

    Unquoted: a backslash keeps the next character and joins lines, blanks at the end are dropped. Single quotes:
    literal. Double quotes: a backslash escapes only ``" \\ ` $`` and joins lines. A quoted part may be followed by
    more. An open quote at the end of the file is refused here; the service manager would take the rest of the file.
    """
    found, key, value, blanks = [], "", "", ""
    state = "line"
    for char in text + "\n":
        newline = char in "\n\r"
        if state == "line":
            if char in "#;":
                state = "comment"
            elif char not in " \t\n\r":
                state, key = "key", char
        elif state == "key":
            if newline:
                state = "line"  # no '=' in this line: ignored
            elif char == "=":
                state, value, blanks = "before", "", ""
            else:
                key += char
        elif state in ("before", "value"):
            if newline:
                found.append((key.rstrip(" \t"), value))
                state = "line"
            elif char == "\\":
                state, value, blanks = "escape", value + blanks, ""
            elif state == "before" and char in "'\"":
                state = char
            elif char in " \t":
                blanks += char if state == "value" else ""
            else:
                state, value, blanks = "value", value + blanks + char, ""
        elif state == "escape":
            state = "value"
            value += "" if newline else char
        elif state == "'":
            if char == "'":
                state = "before"
            else:
                value += char
        elif state == '"':
            if char == '"':
                state = "before"
            elif char == "\\":
                state = 'escape "'
            else:
                value += char
        elif state == 'escape "':
            state = '"'
            value += char if char in '"\\`$' else "" if char == "\n" else "\\" + char
        elif state == "comment":
            state = "comment escape" if char == "\\" else "line" if newline else state
        elif state == "comment escape":
            # Before version 254 the line after such a comment was part of it. Reading it as a setting is the safe side:
            # one more name to leave out of a backup.
            state = "line" if newline else "comment"
    if state in ("'", '"', 'escape "'):
        raise Undetermined("서비스 환경 파일에서 따옴표가 닫히지 않아 백업에서 뺄 비밀 파일을 확인하지 못했습니다.")
    if state == "value":  # the last character of the file was a backslash
        found.append((key.rstrip(" \t"), value))
    return found


def _assignments(path, *, required=True):
    """[(name, value)] of one file, or None for an absent file that may be absent."""
    try:
        text = path.read_bytes().decode("utf-8")
    except FileNotFoundError as exc:
        if not required and not path.is_symlink():
            return None
        raise Undetermined(f"서비스 환경 파일이 없어 백업에서 뺄 비밀 파일을 확인하지 못했습니다. {path}") from exc
    except OSError as exc:
        raise Undetermined(f"서비스 환경 파일을 읽을 수 없어 백업에서 뺄 비밀 파일을 확인하지 못했습니다. "
                           f"파일의 권한을 확인하십시오. {path}") from exc
    except UnicodeDecodeError as exc:
        raise Undetermined(f"서비스 환경 파일이 UTF-8이 아니어서 읽을 수 없습니다. {path}") from exc
    if "\0" in text:
        raise Undetermined(f"서비스 환경 파일에 쓸 수 없는 문자가 있습니다. {path}")
    try:
        return parse(text)
    except Undetermined as exc:
        raise Undetermined(f"{exc} {path}") from exc


_SHOWN = re.compile(r"""\$'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)"|([^\s"'\\$][^\s"'\\]*)""", re.S)
_ESCAPE = re.compile(r"\\(?:x([0-9a-fA-F]{2})|([0-7]{3})|(.))", re.S)
_NAMED_ESCAPES = {"a": "\a", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t", "v": "\v", "s": " "}


def _shown_assignments(text):
    """[(name, value)] of Environment= as ``systemctl show`` prints it: NAME=value, "NAME=a b" or $'NAME=a\\'b'."""
    found, at = [], 0
    while at < len(text):
        if text[at].isspace():
            at += 1
            continue
        match = _SHOWN.match(text, at)
        if not match or match.end() < len(text) and not text[match.end()].isspace():
            raise Undetermined("서비스에 직접 적은 Environment= 설정을 해석하지 못했습니다. "
                               "비밀 파일의 경로는 서비스 환경 파일로 옮기십시오.")
        at = match.end()
        posix, quoted, plain = match.groups()
        if posix is not None:
            item = _ESCAPE.sub(lambda m: chr(int(m[1], 16)) if m[1] else chr(int(m[2], 8)) if m[2]
                               else _NAMED_ESCAPES.get(m[3], m[3]), posix)
        else:
            item = plain if quoted is None else re.sub(r'\\(["\\`$])', r"\1", quoted)
        name, equals, value = item.partition("=")
        if equals:
            found.append((name, value))
    return found


def _unit(name):
    """(environment files as (path, required), Environment= assignments) of the installed unit, or None without one."""
    try:
        shown = subprocess.run(["systemctl", "--user", "show", name, "-p", "EnvironmentFiles", "-p", "Environment"],
                               capture_output=True, encoding="utf-8", errors="surrogateescape", timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None  # no user service manager here
    if shown.returncode:
        return None
    files, assignments = [], []
    for line in shown.stdout.splitlines():
        kind, _, value = line.partition("=")
        if kind == "EnvironmentFiles" and value:
            path, mark, ignored = value.rpartition(" (ignore_errors=")
            required = not (mark and ignored.startswith("yes"))
            path = path if mark else value
            if glob.has_magic(path):
                # The service manager reads every file that matches at the start of the service.
                found = sorted(glob.glob(path))
                if required and not found:
                    raise Undetermined(f"서비스 환경 파일이 없어 백업에서 뺄 비밀 파일을 확인하지 못했습니다. {path}")
                files += [(Path(item), True) for item in found]
            else:
                files.append((Path(path), required))
        elif kind == "Environment":
            assignments += _shown_assignments(value)
    return (files, assignments) if files or assignments else None


class Settings:
    """``service``: what the service runs with, [(name, value)], the last one in force. ``other``: every further value
    found, for example in the usual file when the unit names another one. ``files``: the environment files read."""

    def __init__(self, root):
        self.service, self.other, self.files = [], [], []
        named = os.environ.get("MODU_SERVICE_ENV", "").strip()
        if named:
            self._read(Path(named), self.service)
        else:
            self._installed(Path(root))
        self.other += [(name, value) for name, value in os.environ.items()]

    def _read(self, path, into, *, required=True):
        found = _assignments(path, required=required)
        if found is not None:
            self.files.append(path)
            into += found
        return found is not None

    def _installed(self, root):
        config = os.environ.get("XDG_CONFIG_HOME", "").strip() or Path.home() / ".config"
        usual = [Path(config) / "modu-team" / "env"]
        try:
            # Someone else, root included, may start the backup of the service account's data folder.
            usual.append(Path(pwd.getpwuid(root.stat().st_uid).pw_dir) / ".config" / "modu-team" / "env")
        except (KeyError, OSError):
            pass
        unit = _unit(os.environ.get("MV_TEAM_UNIT", "").strip() or "modu-team.service")
        if unit:
            files, assignments = unit
            self.service += assignments
            for path, required in files:
                self._read(path, self.service, required=required)
        into = self.other if unit else self.service
        found = [self._read(path, into, required=False) for path in dict.fromkeys(usual) if path not in self.files]
        if not unit and not any(found):
            raise Undetermined(f"서비스 환경 파일을 찾지 못해 백업에서 뺄 비밀 파일을 확인하지 못했습니다. {usual[-1]} "
                               f"다른 위치에 있으면 MODU_SERVICE_ENV에 그 경로를 지정하십시오. {NO_SERVICE}")

    def value(self, name):
        """The value in force, or None. This process counts only where no service is set up: a container, deploy/run."""
        return dict(self.service or self.other).get(name)


def _existing_file(value):
    try:
        path = Path(value).resolve()
        return path if path.is_file() else None
    except (OSError, ValueError, RuntimeError):
        return None


def secret_files(root):
    """([(variable, resolved path)], environment files). Files named by a value no longer in force count as well.

    A setting in force that leads to no file is not a location: the value may be the secret itself, typed in the wrong
    place. It is reported by the name of the variable and never repeated.
    """
    settings = Settings(root)
    found = []
    for variable in SECRET_FILE_ENV:
        value = settings.value(variable) or os.environ.get(variable)
        if value and not _existing_file(value):
            raise Undetermined(f"서비스 환경의 {variable} 설정이 가리키는 파일이 없습니다. 비밀 값이 아니라 비밀 값을 저장한 "
                               "파일의 절대 경로를 적었는지 확인하고, 파일을 만들거나 쓰지 않는 설정을 지운 뒤 다시 실행하십시오.")
        values = [item for name, item in settings.other + settings.service if name == variable and item]
        found += [(variable, path) for item in values if (path := _existing_file(item))]
    return list(dict.fromkeys(found)), list(dict.fromkeys(path.resolve() for path in settings.files))


def backup_alert_notice(root):
    try:
        value = Settings(root).value(BACKUP_ALERT)
    except Undetermined:
        value = os.environ.get(BACKUP_ALERT)  # started by the service itself, or an installation without one
    value = (value or "").strip()
    if not value or value.isdecimal() and int(value) > 0:
        return ""  # without a setting the server reports two missed runs
    return ("백업 기한 초과 알림이 꺼져 있습니다. 백업이 며칠째 없어도 알리지 않습니다. 켜려면 서비스 환경 파일"
            f"(기본 위치 ~/.config/modu-team/env)에 {BACKUP_ALERT}=93600을 적고 "
            "deploy/teamctl restart로 서비스를 다시 시작하십시오. 하루 한 번 백업에 두 시간의 여유를 둔 값입니다.")


def inside(root, path):
    """The file's place in the data folder, or None when it lies elsewhere."""
    root = Path(root).resolve()
    return path.relative_to(root).as_posix() if path != root and path.is_relative_to(root) else None


def left_out(root):
    """The secret files and environment files in the data folder, and the folder for such files."""
    found, environment = secret_files(root)
    return ["secrets", *dict.fromkeys(name for path in [path for _, path in found] + environment
                                      if (name := inside(root, path)))]


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("backup-alert", "left-out"):
        sys.exit("사용법: service_environment.py backup-alert|left-out DATA")
    if sys.argv[1] == "backup-alert":
        print(backup_alert_notice(sys.argv[2]))
    else:
        try:
            print("\n".join(left_out(sys.argv[2])))
        except Undetermined as exc:
            sys.exit(str(exc))
