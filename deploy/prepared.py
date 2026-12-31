"""Data-disk admission before installation, service start or maintenance. Standard library only, even before install."""
import argparse
from contextlib import closing
import errno
import hashlib
import json
import os
from pathlib import Path
import shlex
import sqlite3
import subprocess
import sys
import tempfile


class DataFolderError(ValueError):
    """The configured installation cannot be used. Exit 78 identifies the configuration problem on each service retry."""


SETUP = ("폴더를 다시 놓거나 복원하기 전에 deploy/teamctl stop으로 서비스를 중지하십시오. "
         "처음 설치할 때만 deploy/install 또는 deploy/offline/start --init-only로 설치를 완료하십시오.")


def missing_folder(root):
    return DataFolderError(f"데이터 폴더 ‘{root}’를 찾을 수 없습니다. 디스크가 연결되고 마운트되었는지, "
                           f"폴더를 다른 위치로 옮겼는지, 서비스 설정의 폴더 경로가 맞는지 확인하십시오. {SETUP}")


def unprepared_folder(root):
    return DataFolderError(f"데이터 폴더 ‘{root}’에 설치가 완료된 기록이 없습니다. "
                           "데이터 디스크가 마운트되지 않았거나 설치가 끝나지 않았을 수 있습니다. "
                           f"디스크 연결과 서비스 설정의 폴더 경로를 확인하십시오. {SETUP}")


def _values(path, key):
    try:
        with path.open(encoding="utf-8") as lines:
            for line in lines:
                name, sep, value = line.partition("=")
                if sep and name.strip() == key:
                    yield value.strip()
    except FileNotFoundError:
        return


# The commands enter the installation checkout before calling this module, including the standalone upgrade.
RECEIPT = Path(".team-backend/.installed-data")


def _remembered(root):
    try:
        return RECEIPT.read_text(encoding="utf-8").removesuffix("\n") == str(root)
    except FileNotFoundError:
        return False


def _remember(root, *, starting):
    if not RECEIPT.parent.is_dir() or _remembered(root):
        return
    try:
        out = tempfile.NamedTemporaryFile(dir=RECEIPT.parent, delete=False, mode="w", encoding="utf-8")
        try:
            with out:
                out.write(f"{root}\n")
            os.replace(out.name, RECEIPT)
        finally:
            Path(out.name).unlink(missing_ok=True)
    except OSError as exc:
        # A service with ProtectHome or a container may have a read-only checkout.
        if not starting or exc.errno not in (errno.EROFS, errno.EACCES):
            raise DataFolderError(f"데이터 폴더 ‘{root}’의 경로를 저장할 수 없습니다. 설치 폴더의 쓰기 권한을 확인하십시오.") from exc
        print(f"설치 폴더가 읽기 전용이어서 데이터 폴더 ‘{root}’의 경로를 저장하지 못했습니다. 서비스 설정을 확인하십시오.", file=sys.stderr)


def _registered(root, *, service_only=False):
    """Read the paths written by install-service. The first writable path is data, the rest are inspection roots."""
    if not service_only and _remembered(root):
        return True
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    settings = {config / "modu-team/env"}
    if extra := os.environ.get("MODU_SERVICE_ENV"):
        settings.add(Path(extra))
    units = ("modu-team.service", "modu-team-backup.service")
    for name in units[:1] if service_only else units:
        unit = config / "systemd/user" / name
        for value in _values(unit, "Environment"):
            for token in shlex.split(value):
                if token.startswith("MV_DATA=") and Path(token[8:]).resolve() == root:
                    return True
        for value in _values(unit, "ReadWritePaths"):
            paths = shlex.split(value)
            if paths and Path(paths[0].lstrip("-").replace("%h", str(Path.home()))).resolve() == root:
                return True
        for value in _values(unit, "EnvironmentFile"):
            settings.add(Path(value.lstrip("-").strip("\"'").replace("%h", str(Path.home()))))
    for path in settings:
        for value in _values(path, "MV_DATA"):
            if value and Path(value.strip("\"'")).resolve() == root:
                return True
    return False


def _check_accounts(root, path):
    """Inspect the real store without creating one, including when its first account was never saved."""
    if not path.resolve().is_relative_to(root):
        raise ValueError(f"데이터 폴더 ‘{root}’의 계정 저장소가 폴더 밖을 가리킵니다. 바로 가기를 지운 뒤 다시 실행하십시오.")
    if not path.is_file():
        raise DataFolderError(f"데이터 폴더 ‘{root}’의 계정 저장소가 일반 파일이 아닙니다. 설치 경로를 확인하십시오.")
    if path.stat().st_nlink > 1:
        raise ValueError(f"데이터 폴더 ‘{root}’의 계정 저장소에 하드 링크가 있습니다. 다른 이름을 지운 뒤 다시 실행하십시오.")
    if not os.access(path, os.R_OK):
        raise DataFolderError(f"데이터 폴더 ‘{root}’의 계정 파일을 읽을 수 없습니다. 서비스 계정의 읽기 권한을 확인하십시오.")
    if not os.access(path, os.W_OK) or not os.access(path.parent, os.W_OK):
        raise DataFolderError(f"데이터 폴더 ‘{root}’의 계정 저장소에 쓸 수 없습니다. 파일과 상위 폴더의 쓰기 권한을 확인하십시오.")
    # SQLite can modify these names while recovering a write interrupted by a power loss.
    path = path.resolve()
    for suffix in ("-journal", "-wal", "-shm"):
        side = path.with_name(path.name + suffix)
        if os.path.lexists(side) and (side.is_symlink() or not side.is_file() or side.stat().st_nlink > 1
                                     or not os.access(side, os.R_OK | os.W_OK)):
            raise _recovery_error(root)
    try:
        # The first read recovers a hot rollback journal. mode=rw can never create a missing database.
        with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=1)) as db:
            db.execute("PRAGMA schema_version").fetchone()
            _check_header(root, path)
            if db.execute("PRAGMA quick_check(1)").fetchone() != ("ok",):
                raise sqlite3.DatabaseError()
            if not db.execute("SELECT id, username, salt, password_hash, administrator, disabled FROM users LIMIT 1").fetchone():
                raise DataFolderError(f"데이터 폴더 ‘{root}’의 계정 저장소에 계정이 없습니다. 원래 디스크와 백업을 확인하십시오.")
    except sqlite3.Error as exc:
        if getattr(exc, "sqlite_errorcode", None) in (5, 6) or "locked" in str(exc):
            raise ValueError(f"데이터 폴더 ‘{root}’의 계정 저장소를 다른 작업이 사용 중입니다. 작업이 끝난 뒤 다시 시도하십시오.") from exc
        if path.with_name(path.name + "-journal").exists():
            raise _recovery_error(root) from exc
        _check_header(root, path)
        raise DataFolderError(f"데이터 폴더 ‘{root}’의 계정 저장소가 손상되었거나 구조가 다릅니다. 백업을 확인하고 복원하십시오.") from exc


def _recovery_error(root):
    return DataFolderError(f"데이터 폴더 ‘{root}’의 계정 저장소를 복구할 수 없습니다. 디스크 상태와 계정 파일 및 저널의 읽기·쓰기 권한을 확인하십시오.")


def _check_header(root, path):
    size = path.stat().st_size
    if not size:
        raise DataFolderError(f"데이터 폴더 ‘{root}’의 계정 파일이 비어 있습니다. 원래 디스크와 백업의 계정 파일을 확인하십시오.")
    with path.open("rb") as store:
        header = store.read(100)
    if not header.startswith(b"SQLite format 3\0"):
        raise DataFolderError(f"데이터 폴더 ‘{root}’의 계정 파일 형식이 올바르지 않습니다. 원래 계정 저장소의 위치를 확인하십시오.")
    page = int.from_bytes(header[16:18], "big")
    page = 65536 if page == 1 else page
    if len(header) < 100 or not page or size % page:
        raise DataFolderError(f"데이터 폴더 ‘{root}’의 계정 파일이 일부만 남아 있습니다. 디스크를 점검하고 온전한 백업에서 복원하십시오.")


def _returning(root):
    """An interrupted upgrade return can have moved the live accounts away already.

    Only its own command may resume it. The return tool verifies the complete record and tools before moving data.
    """
    marker = root / ".team-restore-incomplete"
    kept = root / ".before-upgrade"
    record = kept / "return.json"
    if any(p.is_symlink() for p in (marker, kept, record)) or not marker.is_file() or not record.is_file():
        return False
    try:
        if marker.read_bytes() != b"set aside in progress\n":
            return False
        data = record.read_bytes()
        seal = json.loads(Path(".team-previous/seal.json").read_bytes())
        facts = json.loads(data)
        return (hashlib.sha256(data).hexdigest() in seal["record"] and facts["phase"] == "returning"
                and facts["checkout"] == str(Path.cwd()))
    except (OSError, ValueError, KeyError, TypeError):
        return False


def require_stopped(root):
    """Only the service configured for this destination can race a restore on the next retry."""
    try:
        if not _registered(root.resolve(), service_only=True):
            return
        answer = subprocess.run(["systemctl", "--user", "show", os.environ.get("MV_TEAM_UNIT") or "modu-team.service",
                                 "-p", "ActiveState", "--value"], capture_output=True, text=True, timeout=15)
        if answer.returncode == 0 and answer.stdout.strip() in ("inactive", "failed"):
            return
    except (OSError, ValueError, subprocess.TimeoutExpired):
        answer = None
    if answer is None or answer.returncode:
        raise DataFolderError(f"이 터미널에서는 데이터 폴더 ‘{root}’에 등록된 서비스의 상태를 확인할 수 없습니다. "
                              "서비스 계정의 로그인 세션이 없을 수 있습니다. 서비스 계정으로 직접 로그인한 뒤 서비스를 중지하고 "
                              "디스크를 확인하십시오. 이 경로에 새로 복원할 때만 --new-installation을 지정하십시오.")
    raise DataFolderError(f"deploy/teamctl stop으로 데이터 폴더 ‘{root}’에 등록된 서비스를 중지하고 "
                          "디스크의 마운트 상태를 확인한 뒤 이 경로에 새로 복원할 때만 --new-installation을 지정하십시오.")


def _returned(root, facts):
    """Did the return come to its end? An earlier release does not write it down: there everything it kept has left the copy."""
    if "finished" in facts:
        return facts["finished"] is True
    names = facts.get("entries") or []
    return bool(names) and not any(os.path.lexists(root / ".before-upgrade/data" / name) for name in names)


def _unfinished(root, starting, restore, resume_return):
    """The earlier installation may be between two moves. Only a matching sealed return can continue."""
    marker = (root / ".team-restore-incomplete").exists()
    if marker and resume_return and _returning(root):
        return True
    if marker or starting:
        try:
            facts = json.loads((root / ".before-upgrade/return.json").read_bytes())
            phase, over = facts["phase"], _returned(root, facts)
            earlier = phase == "returning" and "asked" not in facts or "installing" not in facts and not facts.get("openedAt")
        except (OSError, ValueError, TypeError, KeyError):
            phase = None
        # P2: no service starts while the record says that a return is under way, whether the marker is there or not.
        if (starting and phase == "switching") or (phase == "returning" and (
                starting and (marker or not over) or marker and _returning(root))):
            checkout, said = shlex.quote(str(Path.cwd())), ""
            tool = f"{checkout}/.team-previous/tools/upgrade"
            if earlier:   # the kept tool is of an earlier form (upgrade_return.begun_earlier): the one that runs, or that of this file's release
                kept = Path.cwd() / ".team-previous/running/upgrade"   # the tool that began to return, with its programs
                tool = str(kept) if phase == "returning" and kept.is_file() else (
                    os.environ.get("MV_RETURN_TOOL") or f"{Path.cwd()}/deploy/upgrade")
                tool = shlex.join([tool] if os.access(tool, os.X_OK) else ["bash", tool])
                said = ("이 업그레이드나 되돌리기는 앞선 버전의 도구로 시작했습니다. 설치 폴더에 보관된 그 도구는 그 뒤에 남은 기록을 보여 주지 않고 "
                        "되돌리므로 실행하지 마십시오. ")
            raise ValueError(f"끝나지 않은 업그레이드 또는 되돌리기가 있습니다. {said}다음 명령으로 deploy/upgrade --return을 실행하십시오.\n"
                             f"  MV_DATA={shlex.quote(str(root))} {tool} --return {checkout} {checkout}/deploy/teamctl")
    if marker and not restore:
        raise DataFolderError(f"데이터 폴더 ‘{root}’의 복원이 끝나지 않았습니다. 같은 백업과 경로로 복원을 다시 실행하십시오.")
    return marker   # begin_restore validates an interrupted restore's marker before resuming.


def require_prepared(root, *, prepare=False, new_installation=False, remember=False, starting=False, restore=False,
                     resume_return=False):
    """The first installation and restore may create a destination. A present store is never a new installation."""
    root = Path(root).resolve()
    path = root / "accounts/accounts.sqlite"
    try:
        if root.is_dir() and not os.access(root, os.W_OK | os.X_OK):
            raise DataFolderError(f"데이터 폴더 ‘{root}’에 쓸 수 없어 계정 저장소를 복구할 수 없습니다. 디스크가 읽기 전용인지, 서비스 계정에 쓰기 권한이 있는지 확인하십시오.")
        if _unfinished(root, starting, restore, resume_return):
            return
        if os.path.lexists(path):
            _check_accounts(root, path)
            if remember:
                _remember(root, starting=starting)
            return
    except OSError as exc:
        raise DataFolderError(f"데이터 폴더 ‘{root}’의 계정 저장소를 읽을 수 없습니다. 디스크와 접근 권한을 확인하십시오.") from exc
    if prepare or restore:
        try:
            if new_installation or not _registered(root):
                return
        except (OSError, ValueError) as exc:
            raise DataFolderError(f"데이터 폴더 ‘{root}’의 설치 등록 여부를 확인할 수 없습니다. 서비스 설정을 확인하십시오.") from exc
        action = ("이 경로에 새로 복원할 때만 복원 명령에" if restore else
                  "이 경로에 새로 설치할 때만 첫 설치 명령에")
        raise DataFolderError(f"데이터 폴더 ‘{root}’에 설치가 등록되어 있습니다. 디스크가 연결되지 않았을 수 있습니다. "
                              f"마운트 상태와 서비스 설정의 경로를 확인하십시오. {action} --new-installation을 붙여 다시 실행하십시오.")
    raise unprepared_folder(root) if root.is_dir() else missing_folder(root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--restore", action="store_true")
    parser.add_argument("--resume-return", action="store_true")
    parser.add_argument("--new-installation", action="store_true")
    parser.add_argument("--remember", action="store_true")
    parser.add_argument("--starting", action="store_true")
    args = parser.parse_args()
    try:
        if args.restore:
            require_stopped(args.root)
        require_prepared(args.root, prepare=args.prepare, new_installation=args.new_installation,
                         remember=args.remember, starting=args.starting, restore=args.restore, resume_return=args.resume_return)
    except DataFolderError as error:
        parser.exit(78, f"{error}\n")
    except ValueError as error:
        parser.exit(1, f"{error}\n")
