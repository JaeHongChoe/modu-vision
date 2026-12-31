"""Names in the data folder, for the tools that run outside the service.

The service may write in the data folder and nowhere else. An upgrade, a return, a backup, a restore and the installation
run outside that isolation. So whatever lies under a name there is a claim of the service: a link can lead a tool to any
file of the account, a second name (hard link) shares its content with a file elsewhere, a pipe lets a reader wait for ever.

    folder, write, write_json, opened, read, remove, lock    for the names that only the tools use (backups, .before-upgrade,
                 server-settings). Every folder is opened from the one above it and held, so a link is refused also when it
                 appears meanwhile. A file is written under a new name and takes the place of whatever lay there.
    own_store    before a database is changed where it lies: a file of the data folder and of nothing else.
    look_over    before a tool changes the data: every name that one of its steps would open.

The data folder itself is what the administrator named: it may be a link or a mounted volume. So may a folder in it be a
mounted volume. ``deploy/data-names`` does the same for the scripts. The tools of a return carry this file, so it uses the
standard library only.
"""

from contextlib import contextmanager
import errno
import json
import os
from pathlib import Path
import re
import secrets
import stat
import time

LINK = "바로 가기라서"
SECOND = "다른 이름으로도 연결된 파일(하드 링크)이라서"
SPECIAL = "일반 파일이 아니라서"
PLACE = "폴더가 아니라서"
SIDECARS = ("", "-wal", "-shm", "-journal")
STORES = (".sqlite", ".sqlite3", ".db")
OPENED = (".json", ".jsonl", ".txt", ".yaml", ".yml")   # with STORES: what a tool opens by name
HOLDING = {"projects", "accounts", "assistant", "state", "server-settings", "splits", "flows"}   # databases and settings
_FOLDER = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
_FILE = getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)


class Foreign(OSError):
    """The message names what lies there and is for the administrator. Nothing was changed."""


def foreign(path, why):
    what = {LINK: "가리키는 곳을 확인하고 바로 가기를 지운 뒤 다시 실행하십시오. 다른 디스크는 그 위치에 마운트해서 쓰십시오.",
            SECOND: "같은 파일의 다른 이름을 찾아 확인하고(find / -samefile), 이 이름을 복사본으로 바꾼 뒤 다시 실행하십시오."}.get(
        why, "누가 만들었는지 확인하고 지우거나 옮긴 뒤 다시 실행하십시오.")
    return Foreign(f"데이터 폴더 안의 항목이 {why} 중단했습니다: {path}\n  {what}")


def _parts(name):
    parts = Path(name).parts
    if Path(name).is_absolute() or ".." in parts:
        raise ValueError(f"데이터 폴더 안의 이름이 아닙니다: {name}")
    return parts


@contextmanager
def folder(root, name="", *, make=False):
    """The folder ``name`` below ``root``, held open. ``make``: with the folders that are missing."""
    if make:
        Path(root).mkdir(parents=True, exist_ok=True)
    here, path = os.open(root, os.O_RDONLY | os.O_DIRECTORY), Path(root)
    try:
        for part in _parts(name):
            path = path / part
            if make:
                try:
                    os.mkdir(part, 0o700, dir_fd=here)
                except FileExistsError:
                    pass
            try:
                following = os.open(part, _FOLDER, dir_fd=here)
            except OSError as exc:
                if exc.errno not in (errno.ELOOP, errno.ENOTDIR):
                    raise
                linked = stat.S_ISLNK(os.stat(part, dir_fd=here, follow_symlinks=False).st_mode)
                raise foreign(path, LINK if linked else PLACE) from exc
            os.close(here)
            here = following
        yield here
    finally:
        os.close(here)


def _split(name):
    *above, last = _parts(name)
    return Path(*above), last


def write(root, name, content, *, mode=0o600, times=None, make=False):
    """``content`` (bytes, or a stream of them) under ``name``, whole or not at all. What lay there before is replaced and
    never opened. ``times``: (access, change) in seconds."""
    above, last = _split(name)
    scratch = f".{last}.{secrets.token_hex(8)}.tmp"
    with folder(root, above, make=make) as here:
        try:
            if stat.S_ISDIR(os.stat(last, dir_fd=here, follow_symlinks=False).st_mode):
                raise foreign(Path(root) / name, SPECIAL)
        except FileNotFoundError:
            pass
        try:
            fd = os.open(scratch, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _FILE, 0o600, dir_fd=here)
            with os.fdopen(fd, "wb") as stream:
                if isinstance(content, bytes):
                    stream.write(content)
                else:
                    while block := content.read(1024 * 1024):
                        stream.write(block)
                stream.flush()
                os.fchmod(fd, mode)
                if times:
                    os.utime(fd, times)
                os.fsync(fd)
            os.replace(scratch, last, src_dir_fd=here, dst_dir_fd=here)
        except BaseException:
            try:
                os.unlink(scratch, dir_fd=here)
            except OSError:
                pass
            raise
        os.fsync(here)


def write_json(root, name, value, **options):
    write(root, name, json.dumps(value, ensure_ascii=False, allow_nan=False).encode(), **options)


def _regular(fd, path):
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        raise foreign(path, SPECIAL)


def _open(root, name, flags, *mode):
    above, last = _split(name)
    path = Path(root) / name
    with folder(root, above) as here:
        try:
            fd = os.open(last, flags | _FILE, *mode, dir_fd=here)
        except OSError as exc:
            if exc.errno == errno.ELOOP:
                raise foreign(path, LINK) from exc
            if exc.errno in (errno.ENXIO, errno.EISDIR):   # a socket, a folder
                raise foreign(path, SPECIAL) from exc
            raise
    try:
        _regular(fd, path)
    except BaseException:
        os.close(fd)
        raise
    return fd


def opened(root, name):
    """A file, open for reading. FileNotFoundError when there is none."""
    return os.fdopen(_open(root, name, os.O_RDONLY), "rb")


def read(root, name):
    with opened(root, name) as stream:
        return stream.read()


def web_manifest(folder):
    """The project files a backup requires, also checked before a comparison offers approval."""
    marks = ("state.json", "catalog.sqlite", "catalog.sqlite-wal", "catalog.sqlite-journal",
             "photos", "unlabeled", "manifests", "originals", "originals-ready")
    v2 = folder / "v2"
    if folder.is_symlink() or v2.is_symlink():
        raise ValueError("프로젝트 폴더는 바로 가기를 사용할 수 없습니다.")
    if not any((v2 / name).exists() or (v2 / name).is_symlink() for name in marks):
        # Desktop-only projects are still included in the archive.
        return None
    manifest, state = folder / "project.json", v2 / "state.json"
    if manifest.is_symlink() or state.is_symlink():
        raise ValueError("프로젝트 정보와 상태 파일은 바로 가기를 사용할 수 없습니다.")
    if not manifest.is_file() or not state.is_file():
        suffix = re.search(r"[0-9a-f]{8}$", folder.name)
        target = f"프로젝트 {suffix.group()} · " if suffix else ""
        raise ValueError(f"재확인 필요 · {target}프로젝트 정보 또는 상태 파일 누락")
    return manifest


PROJECT_ID = r"^[A-Za-z0-9_.:-]{1,128}$"
PROJECT_UNREADABLE = "재확인 필요 · 프로젝트 정보 또는 등록 위치를 확인할 수 없습니다."


def project_info(root, path, *, registered=True):
    """Read the identity before the backup opens the registry. The preflight must never register a project."""
    try:
        project = json.loads(read(root, path.relative_to(root)))
        if not isinstance(project, dict) or not isinstance(project.get("id"), str):
            raise ValueError
        if registered and not re.fullmatch(PROJECT_ID, project["id"]):
            raise ValueError
        return project
    except (ValueError, OSError, RecursionError) as exc:
        raise ValueError(PROJECT_UNREADABLE) from exc


def lock(root, name):
    """The open lock file. Whoever holds it writes nothing into it."""
    above, _ = _split(name)
    with folder(root, above, make=True):
        pass
    return os.fdopen(_open(root, name, os.O_RDWR | os.O_CREAT, 0o600), "rb+", buffering=0)


def remove(root, name):
    """Take the name away, and never what a link leads to."""
    above, last = _split(name)
    try:
        with folder(root, above) as here:
            os.unlink(last, dir_fd=here)
    except FileNotFoundError:
        pass


# ---------- what is changed where it lies ----------

def _inside(path, roots):
    where = Path(os.path.realpath(path))
    return any(where.is_relative_to(root) for root in roots)


def _own(path, roots, store):
    """Refuse what a tool may not open under this name. A link that stays in the data folder is ordinary."""
    try:
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode):
            if store and not _inside(path, roots):
                raise foreign(path, LINK)
            info = path.stat()
        if stat.S_ISDIR(info.st_mode) and not store:
            return
        if not stat.S_ISREG(info.st_mode):
            raise foreign(path, SPECIAL)
        if store and info.st_nlink > 1:
            time.sleep(.5)   # a file that is being put in its place has two names for a moment
            if path.stat().st_nlink > 1:
                raise foreign(path, SECOND)
    except FileNotFoundError:
        pass


def _roots(root, also=()):
    return [Path(os.path.realpath(place)) for place in (root, *also)]


def own_store(root, name):
    """Before a database is changed where it lies: a file of this folder, with its journals, that has no second name."""
    path, roots = Path(root) / name, _roots(root)
    if not _inside(path.parent, roots):
        raise foreign(path.parent, LINK)
    for suffix in SIDECARS:
        _own(path.with_name(path.name + suffix), roots, True)
    return path


def _is_store(name):
    for suffix in (*SIDECARS[1:], ".new"):   # .new: a ledger that is being made (restore_notices)
        name = name.removesuffix(suffix)
    return Path(name).suffix in STORES


def look_over(root, *, leave=(), also=()):
    """Every name below ``root`` that a step of an upgrade or a return would open. No database may lead out of the data
    folder, share its content with another name or be a pipe, no settings file may be a pipe, and no folder that holds
    them (HOLDING, a project, its ``v2``) may lead out. ``leave``: names at the top that no step touches. ``also``: where
    a link may lead as well."""
    root, roots = Path(root), _roots(root, also)

    def holds(parts):
        return parts[0] in HOLDING and (len(parts) == 1 or parts[0] == "projects" and
                                        (len(parts) == 2 or len(parts) == 3 and parts[2] == "v2"))

    def visit(place, above):
        with os.scandir(place) as found:
            names = sorted(found, key=lambda entry: entry.name)
        for entry in names:
            path, parts = Path(entry.path), (*above, entry.name)
            if not above and entry.name in leave:
                continue
            if entry.is_symlink() and holds(parts) and not _inside(path, roots):
                raise foreign(path, LINK)
            if entry.is_dir(follow_symlinks=False):
                if entry.name != "originals":   # photos only, and very many
                    visit(path, parts)
            elif (store := _is_store(entry.name)) or path.suffix in OPENED:
                _own(path, roots, store)
    visit(root, ())
