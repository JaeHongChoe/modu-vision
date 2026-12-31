"""Server-owned folder registrations and safely opened directory handles."""
from contextlib import ExitStack, closing, contextmanager, nullcontext
from contextvars import ContextVar
from datetime import datetime, timezone
import errno
import hashlib
import json
import logging
import os
from pathlib import Path, PurePosixPath
import re
import sqlite3
import stat
import threading
import time
from typing import Annotated, Literal, NamedTuple
import unicodedata
from uuid import uuid4

from .paging import Limit, Offset
from fastapi.routing import APIRoute
from fastapi.exceptions import RequestValidationError
from starlette.concurrency import run_in_threadpool
from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from backend import folder_grants
from backend.assistant.catalogue import policy
from backend.engine.job_store import ledger
from backend.team_upgrade_precheck import SYSTEM_TREES, TOO_BROAD, one_line
from .errors import ApiV2Error, not_found
from .folder_labels import FolderLabels


def may_change(request):
    """Only a signed-in administrator. A script's token and an installation without accounts can only read."""
    user = getattr(request.state, "team_actor", None)
    return bool(user and user.get("administrator") and getattr(request.state, "account_session_token", None))


class FolderRoute(APIRoute):
    """Check the interactive session before parsing a change or dispatching to the handler."""
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def change(request):
            if request.method == "GET":
                return await handler(request)
            try:
                if not may_change(request):
                    raise ApiV2Error(403, "forbidden", "관리자 계정으로 로그인한 뒤 서버 폴더를 변경하십시오.")
                return await handler(request)
            except (ApiV2Error, RequestValidationError) as exc:
                reason = exc.code if isinstance(exc, ApiV2Error) else "invalid_request"
                await run_in_threadpool(refusal, request, reason)
                raise
        return change


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/server/inspection-folders", route_class=FolderRoute)


class FolderName(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=120, pattern=r"^[^/\\\x00-\x1f\x7f]+$")
    outputName: str | None = Field(default=None, min_length=1, max_length=120, pattern=r"^[^/\\\x00-\x1f\x7f]+$")


# Linux paths are exact. Only the display names follow FolderName's whitespace rule.
FolderPath = Annotated[str, StringConstraints(strip_whitespace=False, min_length=1, max_length=4096)]


class FolderRegistration(FolderName):
    input: FolderPath
    output: FolderPath | None = None


class RegisteredFolder(BaseModel):
    id: str
    name: str
    input: str | None
    output: str | None
    outputName: str | None = None
    outputDirectory: str | None = None
    outputMark: Literal["confirmed", "unconfirmed", "missing", "other"] | None = Field(
        None, description="whether the folder under the output path is the registered one; null: it was not opened")
    issues: dict[str, str] = Field(default_factory=dict)
    revision: str | None = None


class AllowedFolder(BaseModel):
    """A folder under which registrations, imports and folder inspections may read."""
    id: str | None = Field(description="null for a folder fixed by the installation (MODU_INSPECTION_ROOTS)")
    path: str
    fixed: bool
    pending: bool = False
    addedBy: str | None = None
    addedAt: str | None = None
    writable: bool = Field(False, description="The service account can also write here (destination folders).")
    issue: str | None = None


class AllowedFolderAddition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: FolderPath
    orderRevision: str | None = Field(default=None, max_length=64)
    pendingId: str | None = Field(default=None, max_length=32)
    # Signed-in administrators enter their password again. Never stored or logged.
    password: str | None = Field(default=None, max_length=1024)


class FolderRelease(BaseModel):
    """Release a registration although withdrawn passes are left in its pass folder."""
    model_config = ConfigDict(extra="forbid")
    # Never stored or logged.
    password: str | None = Field(default=None, max_length=1024)
    statement: str = Field(min_length=1, max_length=1000,
                           description="what was done with the copies: removed or checked by hand")
    copies: str = Field(max_length=64, description="details.copies of the refusal: the copies the administrator saw")


class GrantsReview(BaseModel):
    """The last check whether the folders allowed on this screen were allowed for this data folder."""
    at: str
    result: Literal[folder_grants.RESULTS] = Field(
        description="kept: an upgrade in place. moved: restored or at another path. copied: a copy, or a registry of "
                    "another data folder. unrecorded: an earlier version did not record the data folder.")
    kept: int
    waiting: int = Field(description="put back to waiting, or waiting since before")


class FolderRegistry(BaseModel):
    items: list[RegisteredFolder]
    roots: list[str]
    allowedFolders: list[AllowedFolder] = Field(default_factory=list)
    grantsReview: GrantsReview | None = None
    orderRevision: str
    changeable: bool = Field(description="false: this session can only read; changes need a signed-in administrator")


# The actor of a request without a session (team_server.TeamAccess). No new account can have this name; one of an
# earlier version is told apart by what the record says about the session.
ANONYMOUS = "anonymous"


def absolute(value):
    path = Path(value)
    if not path.is_absolute() or path.anchor != "/" or ".." in path.parts or "\x00" in value:
        raise ApiV2Error(422, "invalid_folder_path", "상위 폴더 이동 없이 절대 경로를 입력하십시오.")
    return path


_fixed = {}  # what the installation's roots were found to be, for the current settings


def fixed_roots(request):
    """Checked at the start and kept: resolving them again inside every registry transaction would let one network
    folder that stopped answering hold up all others. Opening a folder never follows a link put there later."""
    global _fixed
    setting = os.environ.get("MODU_INSPECTION_ROOTS", "")
    key = setting, str(request.app.state.project_dir), str(Path.home()), CHECKOUT, SYSTEM_TREES, TOO_BROAD
    fixed = _fixed.get(key)
    if fixed is None:
        fixed = _checked_roots(request, setting)
        _fixed = {key: fixed}
    return list(fixed)


def _checked_roots(request, setting):
    fixed = []
    for value in setting.split(os.pathsep):
        if not value:
            continue
        _plain_path(value)
        path = absolute(value)
        for candidate in (path, path.resolve(strict=False)):
            if problem := _place_problem(request, candidate):
                raise problem
        if path not in fixed:
            fixed.append(path)
    return fixed


def validate_startup(app):
    try:
        request = Request({"type": "http", "app": app})
        fixed_roots(request)
        if (Path(app.state.project_dir).resolve().parent / "inspection-folders.sqlite").is_file():
            with registry(request, migrate=False) as db:
                roots(request, db)
    except (ApiV2Error, OSError, RuntimeError) as exc:
        raise ValueError(f"설치 설정의 검사 경로(MODU_INSPECTION_ROOTS)를 확인하십시오. {exc}") from exc


def roots(request, db):
    """Only active grants may authorize an open. A narrower installation setting retires a wider grant."""
    fixed = fixed_roots(request)
    active = list(fixed)
    for row in db.execute("select id,path from roots where pending=0 order by path").fetchall():
        path = absolute(row["path"])
        if _place_problem(request, path) or any(other.is_relative_to(path) for other in fixed):
            db.execute("update roots set pending=1 where id=?", (row["id"],))
            audit(db, "installation", "suspend_root", row["id"], previous=dict(path=str(path)))
        else:
            active.append(path)
    return active


def _covered(path, allowed):
    if not any(path.is_relative_to(root) for root in allowed):
        raise ApiV2Error(422, "folder_outside_roots", "허용한 경로 안의 폴더를 선택하십시오. 등록할 수 있는 경로는 관리 → 서버 폴더에서 추가합니다.")


@contextmanager
def open_directory(value, kind, *, allowed, own):
    """Open only a path covered by the current registry, and never one of the product's ``own`` folders
    (``own_folders``) under whatever name."""
    path = absolute(value)
    _covered(path, allowed)
    # Open every component without following links. Use the resulting fd for
    # scanning/copying so replacement of a path after validation cannot redirect I/O.
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    traverse = getattr(os, "O_PATH", os.O_RDONLY) | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open("/", traverse if path.parts[1:] else flags)
    try:
        try:
            for index, part in enumerate(path.parts[1:], 2):
                try:
                    next_fd = os.open(part, flags if index == len(path.parts) else traverse, dir_fd=fd)
                except OSError as exc:
                    if exc.errno in (errno.ENOTDIR, errno.ELOOP):
                        if stat.S_ISLNK(os.stat(part, dir_fd=fd, follow_symlinks=False).st_mode):
                            raise ApiV2Error(422, "folder_symlink", "심볼릭 링크 없이 실제 폴더 경로를 입력하십시오.") from exc
                    raise
                os.close(fd)
                fd = next_fd
                if own.holds(fd) or index == len(path.parts) and _directory(os.fstat(fd)) in own.above:
                    raise _own_place()
            mode = os.R_OK | os.X_OK
            if kind == "output":
                mode |= os.W_OK
            if not os.access(".", mode, dir_fd=fd, effective_ids=True):
                if kind == "output" and os.fstatvfs(fd).f_flag & os.ST_RDONLY:
                    raise OSError(errno.EROFS, "read-only output")
                raise PermissionError
        except FileNotFoundError as exc:
            raise ApiV2Error(422, "folder_missing", "서버에 해당 폴더가 없습니다.") from exc
        except NotADirectoryError as exc:
            raise ApiV2Error(422, "not_a_folder", "경로가 폴더를 가리켜야 합니다.") from exc
        except PermissionError as exc:
            action = "읽고 쓸" if kind == "output" else "읽을"
            raise ApiV2Error(422, "folder_permission", f"서버 서비스 계정에 폴더를 {action} 권한이 필요합니다.") from exc
        except OSError as exc:
            raise ApiV2Error(422, "folder_unavailable", "서버에서 폴더를 열 수 없습니다.") from exc
        yield path, fd
    finally:
        os.close(fd)


# A file in every registered output folder. The path of a share that is not mounted is an empty folder, another drive can
# be connected there, and a share has another device number with every connection: only something in the folder tells it.
MARK = "modu-vision-folder.txt"
_MARK_TEXT = ("이 폴더는 모두비전에 등록된 판정별 복사 폴더입니다. 서버가 이 파일로 폴더를 확인하므로 지우거나 옮기지 마십시오.\n"
              "id: {}\n")
_MARK_ID = re.compile(rb"^id: ([0-9a-f]{32})\r?$", re.MULTILINE)
CONFIRMED, UNCONFIRMED, MARK_MISSING, OTHER_FOLDER = "confirmed", "unconfirmed", "missing", "other"
MARK_ISSUES = {
    UNCONFIRMED: "이전 버전에서 등록한 판정별 복사 폴더입니다. 공유 폴더가 연결되어 있는지 확인한 뒤 '복사 폴더 확인'을 누르십시오. "
                 "확인하기 전에는 이 폴더에 사본을 새로 넣지 않습니다.",
    MARK_MISSING: f"판정별 복사 폴더에 서버가 넣은 확인 파일({MARK})이 없습니다. 공유 폴더 연결이 끊어졌거나 파일이 지워졌을 수 있습니다. "
                  "등록한 폴더가 맞으면 '복사 폴더 확인'을 누르십시오. 확인하기 전에는 이 폴더에 사본을 새로 넣지 않습니다.",
    OTHER_FOLDER: "판정별 복사 폴더의 경로에 등록한 폴더가 아닌 다른 폴더가 연결되어 있습니다. 원래 폴더를 다시 연결하십시오. "
                  "이 폴더를 쓰려면 등록을 해제한 뒤 다시 등록하십시오.",
}


def read_mark(fd):
    """The id that this folder has, or None: it has no such file, or a damaged one."""
    try:
        file = os.open(MARK, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    except FileNotFoundError:
        return None
    with os.fdopen(file, "rb") as stream:
        found = _MARK_ID.search(stream.read(4096)) if stat.S_ISREG(os.fstat(file).st_mode) else None
    return found[1].decode() if found else None


def write_mark(fd, identifier=None):
    """Give the folder its id, unless it has one: that is never replaced. Returns the id it has now."""
    def existing():
        try:
            os.stat(MARK, dir_fd=fd, follow_symlinks=False)
        except FileNotFoundError:
            return None
        try:
            found = read_mark(fd)
        except OSError:
            found = None
        if not found:
            raise ApiV2Error(409, "folder_mark_taken", f"이 폴더에 서버가 만들지 않은 '{MARK}' 파일이 있습니다. "
                             "파일을 다른 이름으로 옮긴 뒤 다시 시도하십시오.", details={"file": MARK})
        if identifier and found != identifier:
            raise ApiV2Error(409, "copy_folder_other", MARK_ISSUES[OTHER_FOLDER])
        return found

    if found := existing():
        return found
    value = identifier or uuid4().hex

    def create(name):
        file = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644, dir_fd=fd)
        opened = os.fstat(file)
        try:
            with os.fdopen(file, "wb") as stream:
                stream.write(_MARK_TEXT.format(value).encode())
                stream.flush()
                os.fsync(stream.fileno())
        except BaseException:
            if os.path.samestat(opened, os.stat(name, dir_fd=fd, follow_symlinks=False)):
                os.unlink(name, dir_fd=fd)
            raise

    stage = "." + uuid4().hex
    create(stage)
    try:
        try:
            os.link(stage, MARK, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
        except OSError:
            try:
                create(MARK)
            except FileExistsError:
                if found := existing():
                    return found
                raise
    finally:
        os.unlink(stage, dir_fd=fd)
    return value


def _marks(db, row):
    """The id recorded for the output folder of a registration, and those of other registrations of the same path."""
    own = db.execute("select mark from output_marks where folder_id=?", (row["id"],)).fetchone()
    same = {mark for mark, in db.execute("""select m.mark from output_marks m join folders f on f.id=m.folder_id
                                            where f.output=? and f.id!=?""", (row["output"], row["id"]))}
    return own[0] if own else None, same


def _mark_state(marks, fd):
    """``CONFIRMED``, or why nothing new may be put there. A registration of an earlier version has no id on record
    (``UNCONFIRMED``): it is confirmed when another registration of the same path has the id that lies there, when the
    folder holds a copy that is on record (``live_copies``), or by an administrator (``confirm_output_folder``)."""
    recorded, same = marks
    try:
        found = read_mark(fd)
    except OSError:
        found = None
    if recorded is None:
        return CONFIRMED if found in same else UNCONFIRMED
    return CONFIRMED if found == recorded else MARK_MISSING if found is None else OTHER_FOLDER


def keep_mark(request, identifier, mark):
    """The registration has this folder from now on. One that has an id already keeps it."""
    with registry(request) as db:
        db.execute("insert or ignore into output_marks select id,? from folders where id=?", (mark, identifier))


class FolderNotConfirmed(ApiV2Error):
    """``mark``: what the mark of the output folder says (``_mark_state``). Nothing new is put there."""

    def __init__(self, mark):
        super().__init__(409, "copy_folder_" + mark, MARK_ISSUES[mark])
        self.mark = mark


def confirmed(opened):
    """For new copies: raise unless ``opened`` is the registered output folder."""
    if opened.mark != CONFIRMED:
        raise FolderNotConfirmed(opened.mark)


def still_marked(opened, fd):
    """Right before a file becomes visible in ``opened``: its mark is read once more, through ``fd``, the handle that the
    rename uses. Raises as ``confirmed`` does when it says something else than when the folder was opened."""
    now = _mark_state(opened.marks, fd)
    if now != opened.mark:
        raise FolderNotConfirmed(now)


def overlap(source, dest):
    if source.is_relative_to(dest) or dest.is_relative_to(source):
        raise ApiV2Error(422, "overlapping_folders", "입력 폴더와 판정별 복사 폴더를 분리하십시오.")


def separate_registrations(db, source, dest):
    """No input inside a registered output and no output inside a registered input, whoever registered it.

    Copies written there would be inspected as new photos, and expired copies are deleted from output folders.
    """
    for row in db.execute("select name, input, output from folders order by name").fetchall():
        for path, other, own_kind, other_kind in ((source, row["output"], "입력", "출력"), (dest, row["input"], "출력", "입력")):
            if path and other and (path.is_relative_to(other) or Path(other).is_relative_to(path)):
                raise ApiV2Error(422, "overlapping_folders",
                                 f"{own_kind} 폴더가 이미 등록한 ‘{row['name']}’의 {other_kind} 폴더와 겹칩니다. "
                                 "서로 포함하지 않는 폴더를 고르십시오.")


def _plain_path(path):
    if path != path.strip():
        raise ApiV2Error(422, "ambiguous_folder_path",
                         "경로 앞뒤의 공백을 확인하십시오. 폴더 이름이 공백으로 끝나면 마지막 공백 뒤에 /를 붙이십시오.")
    if not one_line(path):
        raise ApiV2Error(422, "invalid_folder_path", "경로는 제어 문자 없이 한 줄로 입력하십시오.")


CHECKOUT = Path(__file__).resolve().parents[3]


def _overlaps(first, second):
    return first.is_relative_to(second) or second.is_relative_to(first)


def _protected(request):
    """The product's own data folder (accounts, keys, projects), its installation and the service account's secrets."""
    home = Path.home()
    return [Path(request.app.state.project_dir).resolve().parent, CHECKOUT,
            *(home / name for name in (".ssh", ".config", ".gnupg"))]


def _directory(info):
    return info.st_dev, info.st_ino


class _Mount(NamedTuple):
    device: str
    root: PurePosixPath   # the folder of that file system which is mounted
    point: PurePosixPath  # where


def _mounts():
    """Linux: every mount by its number. Empty where the system does not say."""
    def path(value):
        return PurePosixPath(re.sub(r"\\([0-7]{3})", lambda code: chr(int(code[1], 8)), value))

    try:
        lines = Path("/proc/self/mountinfo").read_text(encoding="utf-8", errors="surrogateescape").split("\n")
    except OSError:
        return {}
    found = {}
    for line in filter(None, lines):
        number, _, device, root, point = line.split(" ")[:5]
        found[number] = _Mount(device, path(root), path(point))
    return found


def _origin(fd, mounts):
    """Where an open folder is inside its own file system: (device, path), or None. Two mounts of one folder have
    different paths and the same origin."""
    try:
        details = Path(f"/proc/self/fdinfo/{fd}").read_text(encoding="ascii")
        mount = mounts[re.search(r"^mnt_id:\s*(\d+)", details, re.M)[1]]
        return mount.device, mount.root / PurePosixPath(os.readlink(f"/proc/self/fd/{fd}")).relative_to(mount.point)
    except (OSError, ValueError, KeyError, TypeError):
        return None


class _Own:
    """The product's own folders (``_protected``) and the folders above them, by identity.

    A path says nothing about a second mount of the same folder, or about another spelling on a file system that
    ignores case. A folder at any depth inside them can be mounted by itself, and its parents are not visible from
    there: the system says which part of a file system is mounted, and the folder at that place inside the product's
    own folder is compared by identity."""

    def __init__(self, request):
        self.inside, self.above, self.mounts, self.places = set(), set(), _mounts(), []
        places = [place.resolve() for place in _protected(request)]
        with ExitStack() as stack:
            try:
                children = [Path(item.path) for item in stack.enter_context(os.scandir(places[0]))
                            if item.is_dir(follow_symlinks=False)]
            except FileNotFoundError:
                children = []
        for found, folders in ((self.inside, places + children), (self.above, {up for own in places for up in own.parents})):
            for folder in folders:
                try:
                    found.add(_directory(os.stat(folder)))
                except OSError:
                    continue  # not every service account has these folders
        # A part of the product's folders can be a file system of its own.
        places += [Path(mount.point) for mount in self.mounts.values()
                   if any(Path(mount.point).is_relative_to(place) for place in places)]
        for place in dict.fromkeys(places) if self.mounts else ():
            try:
                fd = os.open(place, getattr(os, "O_PATH", os.O_RDONLY) | os.O_DIRECTORY)
            except OSError:
                continue
            try:
                if origin := _origin(fd, self.mounts):
                    self.places.append((place, *origin))
            finally:
                os.close(fd)

    def holds(self, fd):
        """Is this open folder one of the product's own, or anywhere inside one?"""
        directory = _directory(os.fstat(fd))
        if directory in self.inside:
            return True
        origin = _origin(fd, self.mounts) if self.places else None
        if origin is None:
            return False
        for place, device, root in self.places:
            if origin[0] == device and origin[1].is_relative_to(root):
                try:
                    if _directory(os.stat(place / origin[1].relative_to(root))) == directory:
                        return True
                except OSError:
                    continue  # another export of a network share can have the same place
        return False

    def refuse(self, fd):
        """For every folder on the way through a registered input: something can be mounted below it."""
        if self.holds(fd):
            raise ApiV2Error(422, "folder_holds_product_data",
                             "입력 폴더의 하위 폴더로 제품의 데이터 폴더나 설치 폴더, 서비스 계정의 설정 폴더가 연결되어 있습니다. "
                             "연결을 해제한 뒤 다시 시도하십시오.")


def own_folders(request):
    return _Own(request)


def _own_place():
    return ApiV2Error(422, "allowed_folder_protected",
                      "제품의 데이터 폴더나 설치 폴더, 서비스 계정의 설정 폴더와 겹치는 경로는 허용할 수 없습니다.")


def _resolved(path):
    try:
        return Path(os.path.realpath(path, strict=True))
    except FileNotFoundError as exc:
        raise ApiV2Error(422, "folder_missing", "서버에 해당 폴더가 없습니다.") from exc
    except OSError as exc:
        raise ApiV2Error(422, "folder_unavailable", "서버에서 폴더를 열 수 없습니다.") from exc


def _place_problem(request, path):
    if any(_overlaps(path, tree) for tree in SYSTEM_TREES):
        return ApiV2Error(422, "allowed_folder_system",
                          "운영체제 폴더이거나 운영체제 폴더를 포함하는 경로는 허용할 수 없습니다.")
    if path in TOO_BROAD:
        return ApiV2Error(422, "allowed_folder_too_broad",
                          "여러 용도로 함께 쓰는 최상위 폴더는 허용할 수 없습니다. 그 안의 검사용 폴더를 지정하십시오.")
    if any(_overlaps(path, own.resolve()) for own in _protected(request)):
        return _own_place()
    return None


def _root_state(path, own):
    """Checked again at every listing: a folder replaced by a link, removed or made unreadable shows its issue."""
    try:
        with open_directory(str(path), "input", allowed=[path], own=own) as (_, fd):
            return dict(writable=os.access(".", os.R_OK | os.W_OK | os.X_OK, dir_fd=fd, effective_ids=True),
                        issue=None)
    except ApiV2Error as exc:
        return dict(writable=False, issue=exc.message)


def check_allowed_folder(request, value, *, allowed, pending, registered, waiting):
    """Every rule for a folder an administrator allows. Returns the resolved path and whether it is writable.

    Touches the disk, so it works on what the registry said and runs outside its transaction."""
    _plain_path(value)
    absolute(value)
    path = _resolved(value)
    if problem := _place_problem(request, path):
        raise problem
    # Opened component by component without following links: a link swapped in after resolving is refused here.
    with open_directory(str(path), "input", allowed=[path], own=own_folders(request)) as (_, fd):
        writable = os.access(".", os.R_OK | os.W_OK | os.X_OK, dir_fd=fd, effective_ids=True)
    for other in allowed:
        for current in {other, Path(os.path.realpath(other))}:
            if path.is_relative_to(current):
                raise ApiV2Error(409, "allowed_folder_covered",
                                 f"이미 허용한 경로 '{other}' 안에 있습니다. 따로 허용할 필요가 없습니다.",
                                 details={"allowedFolder": str(other)})
            if current.is_relative_to(path):
                raise ApiV2Error(409, "allowed_folder_widens",
                                 f"허용한 경로 '{other}'를 포함하므로 허용 범위를 넓히게 됩니다. "
                                 "그 경로와 겹치지 않는 폴더를 지정하십시오.",
                                 details={"allowedFolder": str(other)})
    if pending:
        if str(path) != pending["path"] or str(absolute(value)) != pending["path"]:
            raise ApiV2Error(409, "folder_changed", "승인할 경로가 바뀌었습니다. 실제 경로를 확인하십시오.")
    else:
        if any(path in Path(item).parents for item in registered):
            raise ApiV2Error(409, "allowed_folder_widens", "등록한 폴더의 상위 경로를 허용할 수 없습니다.")
        if any(Path(item).is_relative_to(path) for item in waiting):
            raise ApiV2Error(409, "approval_required", "승인 대기 중인 경로를 확인한 뒤 다시 승인하십시오.")
    return path, writable


def reauthenticate(request, password):
    """A signed-in administrator proves the password again. Wrong answers count towards the sign-in lockout."""
    actor = getattr(request.state, "team_actor", None)
    accounts = getattr(request.state, "team_accounts", None) or getattr(request.app.state, "team_accounts", None)
    if not actor or not actor.get("administrator") or accounts is None:
        raise ApiV2Error(403, "forbidden", "관리자 계정으로 로그인하십시오.")
    if not password:
        raise ApiV2Error(403, "reauthentication_required", "본인 확인을 위해 비밀번호를 다시 입력하십시오.")
    from backend.credential_admission import client_address
    from backend.engine.shared_accounts import AccountError, SessionUnavailable
    from backend.team_server import device_marker

    peer = client_address(request, getattr(request.app.state, "team_behind_proxy", False),
                          Path(request.app.state.project_dir).resolve().parent)
    try:
        accounts.verify_password(actor["id"], password, peer, device_marker(request, actor["username"]))
    except SessionUnavailable as exc:
        raise ApiV2Error(401, "unauthorized", "로그인이 끝났습니다. 다시 로그인하십시오.") from exc
    except AccountError as exc:
        if exc.code == "rate_limited":
            raise ApiV2Error(429, "rate_limited", "비밀번호를 여러 번 틀렸습니다. 잠시 뒤 다시 시도하십시오.",
                             details={"retryAfter": exc.details.get("retryAfter")}) from exc
        raise ApiV2Error(403, "reauthentication_failed", "비밀번호가 맞지 않습니다. 다시 입력하십시오.") from exc


def still_administrator(request):
    """At the moment of saving. The work before it can take long, and the account can be disabled or signed out in
    the meantime."""
    from backend.engine.shared_accounts import SessionUnavailable

    accounts = getattr(request.state, "team_accounts", None) or getattr(request.app.state, "team_accounts", None)
    token = getattr(request.state, "account_session_token", None)
    if accounts is None or not token:
        raise ApiV2Error(403, "forbidden", "관리자 계정으로 로그인하십시오.")
    try:
        account = accounts.cookie_session(token)
    except SessionUnavailable as exc:
        raise ApiV2Error(401, "unauthorized", "로그인이 끝났습니다. 다시 로그인하십시오.") from exc
    if not account.get("administrator"):
        raise ApiV2Error(403, "forbidden", "관리자 계정으로 로그인하십시오.")


@contextmanager
def folder_claim(request):
    """Serialize the claim with removals without creating or migrating the catalog."""
    path = Path(request.app.state.project_dir).resolve().parent / "inspection-folders.sqlite"
    if not path.exists():
        # No persisted registrations can be removed yet. The worker checks the live
        # grant and registration after publishing the claim, before opening a file.
        yield
        return
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=30)) as db, db:
        db.execute("begin immediate")
        yield


@contextmanager
def registry(request, *, migrate=True, preview=False):
    path = Path(request.app.state.project_dir).resolve().parent / "inspection-folders.sqlite"
    from .approval_revision import previewing
    # The registry is small. Apply schema upgrades and legacy configuration to a private
    # in-memory copy during review, even on the very first request of an installation.
    readonly = preview or previewing.get()
    with closing(sqlite3.connect(":memory:" if readonly else path, timeout=30)) as db, db:
        if readonly and path.exists():
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=30)) as source:
                source.backup(db)
        db.row_factory = sqlite3.Row
        db.execute("begin immediate")
        first = not db.execute("select 1 from sqlite_schema where name='folders'").fetchone()
        db.execute("""create table if not exists folders(id text primary key, name text unique,
                   input text, output text, legacy integer not null)""")
        if "outputName" not in {col["name"] for col in db.execute("pragma table_info(folders)")}:
            db.execute("alter table folders add column outputName text")
        db.execute("create table if not exists label_inputs(folder_id text primary key, identity text not null)")
        db.execute("create table if not exists output_marks(folder_id text primary key, mark text not null)")   # ``MARK``
        # A finished inspection keeps the name its copies were sorted under.
        db.execute("create table if not exists former_names(name text not null, folder_id text not null, at real not null)")
        db.execute("create table if not exists migration(id integer primary key)")
        # Which folders the photos of a project were imported from, by the identity of the folder. Imports before
        # ``training_recorded.at`` were not recorded. Every import opens this registry, so a new one has missed none.
        db.execute("""create table if not exists training_inputs(project text not null, identity text not null,
                   at real not null, primary key(project, identity))""")
        db.execute("create table if not exists training_recorded(id integer primary key, at real not null)")
        db.execute("insert or ignore into training_recorded values(1,?)", (0 if first else time.time(),))
        db.execute("""create table if not exists audit(at real, actor text, event text,
                   folder_id text, previous text, current text)""")
        db.execute("""create table if not exists roots(id text primary key, path text unique not null,
                   at real not null, actor text not null)""")
        if "pending" not in {col["name"] for col in db.execute("pragma table_info(roots)")}:
            db.execute("alter table roots add column pending integer not null default 0")
        # The revision must outlive audit retention and distinguish even an empty list after revocation.
        db.execute("create table if not exists folder_version(id integer primary key, revision text not null)")
        db.execute("insert or ignore into folder_version values(1,?)", (uuid4().hex,))
        folder_grants.schema(db)
        folder_grants.check(db, path.parent)
        legacy = migrate and os.getenv("MODU_INSPECTION_FOLDERS")
        if legacy and not db.execute("select 1 from migration").fetchone():
            try:
                config = json.loads(Path(legacy).read_text(encoding="utf-8"))
                inputs, outputs = [config.get(kind, {}) for kind in ("input", "output")]
                if any(not isinstance(items, dict) or
                       any(not isinstance(value, str) for value in items.values()) for items in (inputs, outputs)):
                    raise ValueError("Invalid folder registry")
            except (OSError, ValueError, AttributeError) as exc:
                raise ApiV2Error(503, "folder_migration_failed", "기존 서버 폴더 설정을 읽을 수 없습니다.") from exc
            for name in sorted(inputs.keys() | outputs.keys()):
                # The first actual migration must identify the same legacy registration as
                # its in-memory preview. Newly registered folders retain random identities.
                fields = [name, inputs.get(name), outputs.get(name)]
                identifier = hashlib.sha256(json.dumps(fields).encode("ascii")).hexdigest()[:32]
                row = dict(id=identifier, name=name, input=inputs.get(name), output=outputs.get(name))
                db.execute("insert into folders(id,name,input,output,legacy) values(:id,:name,:input,:output,1)", row)
                if row["input"]:
                    try:
                        with open_directory(row["input"], "input", allowed=roots(request, db),
                                            own=own_folders(request)) as (_, fd):
                            db.execute("insert into label_inputs values(?, ?)", (row["id"], _identity(fd)))
                    except ApiV2Error:
                        # Existing inaccessible registrations must remain visible for repair.
                        pass
                audit(db, "installation", "migrate", row["id"], current=row)
            db.execute("insert into migration values(1)")
        yield db


# Kept separately, so that refused requests, which anyone on the network can send, never push out a change.
_SIGNED_IN = f"""coalesce(json_extract("current",'$.signedIn'),actor<>'{ANONYMOUS}')"""
KEPT = (("event<>'refused'", 100_000),
        (f"event='refused' and {_SIGNED_IN}", 10_000),
        (f"event='refused' and not {_SIGNED_IN}", 1_000))
NAME_KEPT = 120  # as long as a name can be registered now; the settings file of an earlier version had no limit


def _kept(value):
    if not isinstance(value, dict):
        return value
    limits = dict(name=NAME_KEPT, outputName=NAME_KEPT)
    return {key: item[:limits.get(key, 4096)] if isinstance(item, str) else item for key, item in value.items()}


def folder_id(db, name):
    """The registration that has this name now. The name can go to another folder later; this id cannot."""
    row = db.execute("select id from folders where name=?", (name,)).fetchone()
    return row and row[0]


def registrations(directory):
    """Every change of a registration's name as ``(time, id, name)``, oldest first; None: removed. ``directory``: the
    ``v2`` folder of a project. Read without creating or changing the registry."""
    path = directory.resolve().parents[2] / "inspection-folders.sqlite"
    if not path.is_file():
        return []
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=30)) as db:
        if not db.execute("select 1 from sqlite_master where name='audit'").fetchone():
            return []
        return [(at, identifier, (json.loads(current or "null") or {}).get("name")) for at, identifier, current in db.execute(
            "select at,folder_id,current from audit where event in ('add','migrate','rename','remove') order by rowid")]


def audit(db, actor, event, identifier, previous=None, current=None):
    if event != "refused":
        db.execute("update folder_version set revision=? where id=1", (uuid4().hex,))
    db.execute('insert into audit(at,actor,event,folder_id,previous,"current") values(?,?,?,?,?,?)',
               (time.time(), actor, event, identifier, json.dumps(_kept(previous)), json.dumps(_kept(current))))
    for kind, keep in KEPT:
        db.execute(f"""delete from audit where {kind} and rowid<=(
                       select rowid from audit where {kind} order by rowid desc limit 1 offset ?)""", (keep,))


def actor(request):
    return getattr(request.state, "team_actor", {}).get("username", "process-token")


_strangers = {}  # projects folder -> when a refusal without a session was recorded last, and how many came since
_strangers_guard = threading.Lock()
STRANGER_SECONDS = 60


def _stranger(request):
    """Anyone on the network can send these without end. One row a minute says so; the others only count, before the
    registry is opened, so that they neither fill it nor hold its write lock. None: no row for this one."""
    key, now = str(request.app.state.project_dir), time.monotonic()
    with _strangers_guard:
        at, since = _strangers.get(key, (None, 0))
        if at is not None and now - at < STRANGER_SECONDS:
            _strangers[key] = (at, since + 1)
            return None
        _strangers[key] = (now, 0)
        return since


def refusal(request, reason):
    # Separate transaction after rollback. Never persist submitted fields or credentials. The address is the
    # caller's text: keep its beginning.
    anonymous, unrecorded = getattr(request.state, "folder_anonymous", False), 0
    if anonymous and (unrecorded := _stranger(request)) is None:
        return
    identifier = request.path_params.get("identifier")
    with registry(request, migrate=False) as db:
        audit(db, getattr(request.state, "folder_actor", actor(request)), "refused", identifier and identifier[:64],
              current=dict(method=request.method, path=request.url.path[:120], reason=reason,
                           signedIn=not anonymous, **({"unrecordedBefore": unrecorded} if unrecorded else {})))


def _revision(db, allowed):
    revision = db.execute("select revision from folder_version where id=1").fetchone()[0]
    grants = [tuple(row) for row in db.execute("select id,path,pending from roots order by path")]
    return hashlib.sha256(json.dumps([revision, list(map(str, allowed)), grants]).encode()).hexdigest()


def _row(db, identifier):
    result = db.execute("select * from folders where id=?", (identifier,)).fetchone()
    if result is None:
        raise not_found("등록 폴더")
    return dict(result)


# Work on a registered folder that the job ledger does not show: an inspection whose start is still being admitted,
# and sorted copies being written, moved or cleared.
_claims = {}
_claims_guard = threading.Lock()


# A look at a folder (a listing, a registration being checked, an assistant's preview) ends in a moment. A change
# waits for it this long before it is refused, and a folder that does not answer is not held for longer than the limit.
LOOK_SECONDS, LOOK_LIMIT = 2, 20


@contextmanager
def _claim(request, names, use, paths=()):
    key = object()
    claim = dict(use, names=frozenset(names), paths=tuple(map(Path, paths)),
                 root=Path(request.app.state.project_dir).resolve(), since=time.monotonic())
    with _claims_guard:
        _claims[key] = claim
    try:
        yield claim
    finally:
        with _claims_guard:
            del _claims[key]


def _looking(request, names=(), paths=()):
    return _claim(request, names, dict(project=None, watch=False, checking=True, limit=LOOK_LIMIT), paths)


def _current_claims(request):
    # Work with a time limit (``limit``: the move of a withdrawn pass, a look) that is over it waits for a folder that
    # does not answer, perhaps for ever: it does not hold the registration, and it looks at the registration again
    # before it goes on.
    now, root = time.monotonic(), Path(request.app.state.project_dir).resolve()
    with _claims_guard:
        return [dict(claim) for claim in _claims.values()
                if claim["root"] == root and now - claim["since"] <= claim.get("limit", now)]


def _after_looks(change):
    """Make a change of the registry. When only someone's look at the folder is in the way, wait for its end."""
    deadline = time.monotonic() + LOOK_SECONDS
    while True:
        try:
            return change()
        except ApiV2Error as exc:
            runs = (exc.details or {}).get("inspections")
            if not runs or not all(run.get("checking") for run in runs) or time.monotonic() >= deadline:
                raise
        time.sleep(.05)


def _uses(request, names):
    from . import receiving
    project_root = Path(request.app.state.project_dir).resolve()
    # Before the ledger: a claim is given up only after its job is there.
    claims = [(claim, folder) for claim in _current_claims(request) for folder in sorted(names & claim["names"])]
    runs = []
    known = set()
    for job in ledger().active("inspection"):
        if Path(job["project_key"]).resolve().parent != project_root:
            continue
        from . import stored_values
        spec = stored_values.recipe(json.loads(job["spec_json"]))
        options = spec.get("watch") or {}
        used = sorted({spec.get("folder"), options.get("copyTo")} & names)
        if used:
            runs.append(dict(project=_project_name(job["project_key"]), watch=bool(options), folders=used))
            known.update((Path(job["project_key"]).resolve(), folder) for folder in used)
    for project, folder in receiving.folder_imports():
        if folder in names and Path(project).resolve().parent == project_root:
            runs.append(dict(project=_project_name(project), watch=False, folders=[folder], importing=True))
            known.add((Path(project).resolve(), folder))
    for claim, folder in claims:
        # Clearing old copies and looking at a folder belong to no project.
        project = Path(claim["project"]).resolve() if claim["project"] else None
        if (project, folder) not in known:
            known.add((project, folder))
            runs.append(dict({key: claim[key] for key in ("importing", "copying", "checking") if key in claim},
                             watch=claim["watch"], project=_project_name(project) if project else "", folders=[folder]))
    return runs


def _usage_text(runs):
    def describe(run):
        kind = ("이름표 가져오기" if run.get("importing") else "검사 사본 처리" if run.get("copying")
                else "폴더 상태 확인" if run.get("checking")
                else "실시간 검사" if run["watch"] else "폴더 검사")
        owner = f"프로젝트 '{run['project']}'의 " if run["project"] else ""
        return f"{owner}{kind}({', '.join(run['folders'])})"
    return "대기 중이거나 실행 중인 작업은 " + ", ".join(map(describe, runs)) + "입니다."


def _unused(request, name):
    if runs := _uses(request, {name}):
        raise ApiV2Error(409, "folder_in_use", _usage_text(runs) + " 작업이 끝난 뒤 다시 시도하십시오.",
                         details={"folders": [name], "inspections": runs})


# Local callers can bind a human approval to the exact registration and opened directory.
# An HTTP header alone cannot establish, change or remove this condition.
approved_folders: ContextVar[dict[str, str] | None] = ContextVar("approved_folders", default=None)


def folder_mark(row, kind):
    """Only the registration and the path for this use. The display names may change."""
    return hashlib.sha256(json.dumps([row["id"], row[kind]]).encode("ascii")).hexdigest()


def check_folder(row, kind, expected):
    if expected is not None and (not row or row[kind] is None or folder_mark(row, kind) != expected):
        raise ApiV2Error(409, "folder_changed", "등록 정보가 바뀌었으므로 폴더를 다시 선택하십시오.")


def directory_revision(row, kind, fd):
    opened = os.fstat(fd)
    fields = (_registration_revision(dict(row)), kind, opened.st_dev, opened.st_ino)
    return hashlib.sha256(json.dumps(fields).encode("ascii")).hexdigest()


def _directory_mark(fd):
    return hashlib.sha256(_identity(fd).encode()).hexdigest()[:24]


def _identity(fd):
    opened = os.fstat(fd)
    return f"{opened.st_dev}:{opened.st_ino}"


def _check_label_input(projects, path, opened, saved):
    if path.is_relative_to(projects) or projects.is_relative_to(path):
        raise ApiV2Error(422, "folder_project_data", "이름표를 가져오려면 프로젝트 저장 경로와 분리된 입력 폴더를 선택하십시오.")
    if saved is not None and saved != opened:
        raise ApiV2Error(412, "folder_changed", "등록한 입력 폴더가 바뀌었습니다. 이름표를 가져오려면 경로를 확인하고 다시 등록하십시오.")


def record_import(request, project, options, jid):
    """Photos of this project now come from this folder. Called while the import still claims the registration, after
    ``label_input`` has compared the opened folder with its saved identity; also when the import raised after it had
    stored its photos. The stored job tells how many it added. Never changes how the import ends."""
    from . import store
    if request is None:
        return      # an upload
    try:
        try:
            if not store.job_entry(project, jid).get("added"):
                return      # no photo was added, as by labels for photos the project had
        except ApiV2Error as exc:
            if exc.status == 404 and exc.code == "not_found":
                return      # a preview, or an import that stored nothing
            raise
        with registry(request) as db:
            db.execute("""insert or ignore into training_inputs select ?, l.identity, ? from label_inputs l
                       join folders f on f.id=l.folder_id where f.name=?""", (project["id"], time.time(), options.folder))
    except (ApiV2Error, OSError, sqlite3.Error):
        logger.exception("The folder of a finished import could not be recorded")


@contextmanager
def label_input(request, project, name, *, preview=False, mark=None):
    """Open the same scoped source for a direct import or either assistant approval.

    Take the registration, displayed name and descriptor together. Keep the descriptor, not the
    registry transaction, while scanning files. A project directory is never a shared input.
    """
    from . import access, store

    actor = getattr(request.state, "team_actor", None)
    access.require_action(access.role(store.metadata(project)[0], actor), access.ROUTES["import_labels_folder"])
    projects = Path(request.app.state.project_dir).resolve()
    use = dict(project=project["project_dir"], watch=False, importing=True)
    with registered(request, "input", name, preview=preview, use=use, mark=mark) as (path, fd):
        with registry(request, preview=preview) as db:
            row = db.execute("select * from folders where name=?", (name,)).fetchone()
            if row is None:
                raise not_found("등록 폴더")
            if "name" in FolderLabels(db).issues(row):
                raise ApiV2Error(409, "folder_ambiguous", "서버 폴더를 이름으로 구별할 수 없습니다. 관리자에게 이름 변경을 요청하십시오.")
            # Registrations made before directory identities were recorded bind on first use.
            identity = _identity(fd)
            if not preview:
                db.execute("insert or ignore into label_inputs values(?, ?)", (row["id"], identity))
            saved = db.execute("select identity from label_inputs where folder_id=?", (row["id"],)).fetchone()
            _check_label_input(projects, path, identity, saved[0] if saved else None)
            revision = directory_revision(row, "input", fd)
        yield fd, revision


class OpenedFolder(tuple):
    """(path, descriptor), the id of the registration it was opened for, and of an output folder whether it is the
    registered one (``_mark_state``)."""
    registration = None
    mark = None
    marks = None   # what the mark is compared with (``_marks``)


@contextmanager
def registered(request, kind, name, *, db=None, preview=False, use=None, former=False, reserve=(), mark=None, output_mark=None):
    """Open a registered folder. Work that the job ledger does not show passes ``use`` (its project and kind).
    ``former`` also accepts a name the registration had before it was renamed. ``reserve``: further (kind, name) the
    same work opens next. They are looked up and held together with this one, so that no other folder can take such
    a name while this one is being opened.

    The registry transaction ends before the folder is touched. It locks the whole installation, and a network folder
    that does not answer must hold up only its own work. ``use`` is published inside that transaction: a removal
    either finds it and is refused, or was there first and the folder is not opened.
    """
    with ExitStack() as opened_dirs:
        with registry(request, preview=preview) if db is None else nullcontext(db) as catalog:
            row = catalog.execute("select * from folders where name=?", (name,)).fetchone()
            if row is None and former:
                row = catalog.execute("select f.* from folders f join former_names n on n.folder_id=f.id where n.name=? "
                                      "order by n.at desc limit 1", (name,)).fetchone()
            check_folder(row, kind, mark)
            if row is None or row[kind] is None:
                raise not_found("등록 폴더")
            for other_kind, other in reserve:
                reserved = catalog.execute("select * from folders where name=?", (other,)).fetchone()
                check_folder(reserved, other_kind, output_mark)
                if not reserved or reserved[other_kind] is None:
                    raise not_found("등록 폴더")
            allowed = roots(request, catalog)
            marks = _marks(catalog, row) if kind == "output" else None
            if use is not None:
                opened_dirs.enter_context(_claim(request, {row["name"], *(other for _, other in reserve)}, use))
        opened = OpenedFolder(opened_dirs.enter_context(open_directory(row[kind], kind, allowed=allowed,
                                                                      own=own_folders(request))))
        opened.registration = row["id"]
        if marks is not None:
            opened.marks, opened.mark = marks, _mark_state(marks, opened[1])
            if opened.mark == CONFIRMED and marks[0] is None and db is None and not preview:
                keep_mark(request, row["id"], read_mark(opened[1]))
        expected = approved_folders.get()
        if expected is not None and expected.get(kind) != directory_revision(row, kind, opened[1]):
            raise ApiV2Error(412, "folder_changed", "승인한 서버 폴더가 바뀌었습니다. 등록 정보를 다시 확인하십시오.")
        yield opened


def whereabouts(db, name, at=None, identifier=None):
    """The registration whose folder received the copies of a watch: its id, the name it has now, and its output path.
    The name is None when that registration was released.

    ``identifier`` is the registration recorded with the copy. Earlier versions recorded only the ``name`` the watch
    used and when it started (``at``). A name can be given to another folder later, so the history of the
    registrations decides then. Without a history entry (or without a time) the name is looked up as ``registered``
    does. A folder registered again at the same output path is that folder."""
    entry = identifier and (identifier,)
    known = name[:NAME_KEPT]  # as the history has it
    if entry is None and at is not None:
        entry = db.execute(
            """select folder_id from audit where event in ('add','migrate','rename') and json_extract("current",'$.name')=?
               and at<=? order by rowid desc limit 1""", (known, at)).fetchone()
    if entry is None:
        entry = (db.execute("select id from folders where name=?", (name,)).fetchone()
                 or db.execute("select f.id from folders f join former_names n on n.folder_id=f.id where n.name=? "
                               "order by n.at desc limit 1", (name,)).fetchone()
                 or db.execute("""select folder_id from audit where event in ('remove','rename')
                                  and json_extract(previous,'$.name')=? order by rowid desc limit 1""", (known,)).fetchone())
    if entry is None:
        return dict(id=None, name=None, output=None)
    row = db.execute("select name,output from folders where id=?", (entry[0],)).fetchone()
    if row is not None:
        return dict(id=entry[0], name=row["name"] if row["output"] else None, output=row["output"])
    gone = db.execute("select previous from audit where event='remove' and folder_id=? order by rowid desc limit 1",
                      (entry[0],)).fetchone()
    if gone is None and identifier:
        # A registry without its history says nothing about a release. What is opened under the name is compared
        # with the recorded folder (live_copies).
        return dict(id=None, name=None, output=None)
    output = json.loads(gone[0]).get("output") if gone else None
    again = output and db.execute("select id,name from folders where output=?", (output,)).fetchone()
    if again:
        return dict(id=again["id"], name=again["name"], output=output)
    return dict(id=entry[0], name=None, output=output)


def _registration_revision(row):
    # Filesystem availability can change between reads without changing this registration.
    fields = [row.get(key) for key in ("id", "name", "input", "output", "outputName")]
    return hashlib.sha256(json.dumps(fields).encode("ascii")).hexdigest()


def _check_registration_revision(request, row):
    expected = request.headers.get("X-Modu-Folder-Revision")
    if expected is not None and expected != _registration_revision(row):
        raise ApiV2Error(409, "folder_changed", "다른 곳에서 서버 폴더 등록을 바꿨습니다. 목록을 다시 확인하십시오.")


@router.get("", openapi_extra=policy("read", role="admin"))
def list_registered_folders(request: Request, limit: Limit = 100, offset: Offset = 0) -> FolderRegistry:
    projects = Path(request.app.state.project_dir).resolve()
    own = own_folders(request)
    with ExitStack() as looks:
        with registry(request) as db:
            paths = roots(request, db)
            allowed = [str(path) for path in paths]
            added = [dict(row) for row in db.execute("select * from roots order by path")]
            rows = [dict(row) for row in db.execute(
                "select f.*, l.identity from folders f left join label_inputs l on l.folder_id=f.id "
                "order by f.name limit ? offset ?", (limit, offset))]
            marks = {row["id"]: _marks(db, row) for row in rows}
            if rows:
                labels = FolderLabels(db)
            # Include the revision even for an empty final page after a concurrent removal.
            revision = _revision(db, paths)
            fixed = fixed_roots(request)
            review = folder_grants.last(db)
            # A release waits for this look, or was there first and its folder is not in the list.
            look = looks.enter_context(_looking(request, {row["name"] for row in rows}, paths))

        def held(row=None, root=None):
            """Still held before the next folder is opened? One that answered late can have used up the time."""
            if time.monotonic() - look["since"] <= LOOK_LIMIT / 2:
                return True
            with registry(request) as db:
                still = (db.execute("select 1 from folders where id=? and name=?", (row["id"], row["name"])).fetchone()
                         if row else root in roots(request, db))
                if still:
                    look["since"] = time.monotonic()
                return bool(still)

        gone = "목록을 읽는 동안 등록이나 허용이 바뀌었습니다. 상태를 새로 고치십시오."
        for row in rows:
            saved = row.pop("identity")
            issues = labels.issues(row)
            for kind in ("input", "output"):
                if row[kind] is None:
                    continue
                if not held(row=row):
                    issues[kind] = gone
                    continue
                try:
                    with open_directory(row[kind], kind, allowed=paths, own=own) as (path, fd):
                        if kind == "input":
                            _check_label_input(projects, path, _identity(fd), saved)
                        else:
                            row["outputDirectory"] = _directory_mark(fd)
                            row["outputMark"] = _mark_state(marks[row["id"]], fd)
                            if row["outputMark"] != CONFIRMED:
                                issues[kind] = MARK_ISSUES[row["outputMark"]]
                except ApiV2Error as exc:
                    issues[kind] = exc.message
            row["issues"] = issues
            row["revision"] = _registration_revision(row)

        def state(path):
            return _root_state(path, own) if held(root=path) else dict(writable=False, issue=gone)

        folders = [dict(state(path), id=None, path=str(path), fixed=True) for path in fixed]
        folders += [dict({} if row["pending"] else state(Path(row["path"])),
                         pending=bool(row["pending"]), id=row["id"], path=row["path"], fixed=False, addedBy=row["actor"],
                         addedAt=datetime.fromtimestamp(row["at"], timezone.utc).isoformat()) for row in added]
    return {"items": rows, "roots": allowed, "allowedFolders": folders, "orderRevision": revision,
            "grantsReview": review, "changeable": may_change(request)}


@router.post("", status_code=201, openapi_extra=policy("direct", FolderRegistration, role="admin"))
def add_registered_folder(request: Request, body: FolderRegistration) -> RegisteredFolder:
    for path in (body.input, body.output):
        if path is not None:
            _plain_path(path)
    wanted = [path for path in (body.input, body.output) if path is not None]
    # Opened outside the registry transaction: a folder that does not answer must not hold up the others.
    own = own_folders(request)
    with ExitStack() as looks:
        with registry(request) as db:
            allowed = roots(request, db)
            for path in wanted:
                _covered(absolute(path), allowed)
            looks.enter_context(_looking(request, paths=wanted))
        with open_directory(body.input, "input", allowed=allowed, own=own) as (source, source_fd):
            identity = _identity(source_fd)
            dest = mark = None
            if body.output is not None:
                with registry(request) as db:  # the input can have answered late
                    allowed = roots(request, db)
                    FolderLabels(db).check(dict(body.model_dump(), id=""))   # nothing is written for one that is refused
                with open_directory(body.output, "output", allowed=allowed, own=own) as (dest, dest_fd):
                    overlap(source, dest)
                    try:
                        mark = write_mark(dest_fd)
                    except OSError as exc:
                        raise ApiV2Error(422, "folder_unavailable", "판정별 복사 폴더에 파일을 쓸 수 없습니다.") from exc
    with registry(request) as db:
        still_administrator(request)
        # An allowed folder can have been removed in between. Decided in the transaction that inserts.
        allowed = roots(request, db)
        for path in (source, dest):
            if path is not None:
                _covered(path, allowed)
        separate_registrations(db, source, dest)
        row = dict(id=uuid4().hex, name=body.name, input=str(source), output=str(dest) if dest else None,
                   outputName=body.outputName if dest else None)
        FolderLabels(db).check(row)
        db.execute("insert into folders(id,name,input,output,legacy,outputName) values(:id,:name,:input,:output,0,:outputName)", row)
        db.execute("insert into label_inputs values(?, ?)", (row["id"], identity))
        if mark:
            db.execute("insert into output_marks values(?, ?)", (row["id"], mark))
        audit(db, actor(request), "add", row["id"], current=row)
    return dict(row, revision=_registration_revision(row), outputMark=CONFIRMED if mark else None)


@router.patch("/{identifier}", openapi_extra=policy("direct", FolderName, role="admin"))
def rename_registered_folder(identifier: str, request: Request, body: FolderName) -> RegisteredFolder:
    return _after_looks(lambda: _rename(identifier, request, body))


def _rename(identifier, request, body):
    with registry(request) as db:
        before = _row(db, identifier)
        _check_registration_revision(request, before)
        output_name = body.outputName if "outputName" in body.model_fields_set else before["outputName"]
        after = dict(before, name=body.name, outputName=output_name if before["output"] else None)
        if after == before:
            return dict(before, revision=_registration_revision(before))
        FolderLabels(db, exclude=identifier).check(after, before)
        if body.name != before["name"]:
            _unused(request, before["name"])
            db.execute("insert into former_names(name,folder_id,at) values(?,?,?)", (before["name"], identifier, time.time()))
        db.execute("update folders set name=?, outputName=? where id=?",
                   (after["name"], after["outputName"], identifier))
        audit(db, actor(request), "rename", identifier, before, after)
    return dict(after, revision=_registration_revision(after))


@router.post("/{identifier}/confirm-output", openapi_extra=policy("direct", role="admin"))
def confirm_output_folder(identifier: str, request: Request, expectedDirectory: str | None = None) -> RegisteredFolder:
    """An administrator says that the folder under the output path is the registered one: it gets its mark, or the one on
    record back. A folder with the mark of another one is not confirmed, that is another registration."""
    from . import live_copies

    with ExitStack() as looks:
        with registry(request) as db:
            row = _row(db, identifier)
            _check_registration_revision(request, row)
            if row["output"] is None:
                raise not_found("판정별 복사 폴더")
            allowed, marks = roots(request, db), _marks(db, row)
            looks.enter_context(_looking(request, {row["name"]}))
        with open_directory(row["output"], "output", allowed=allowed, own=own_folders(request)) as (_, fd):
            directory = _directory_mark(fd)
            if expectedDirectory is not None and expectedDirectory != directory:
                raise ApiV2Error(409, "folder_changed", "연결된 복사 폴더가 바뀌었으므로 경로를 다시 확인하십시오.",
                                 details={"outputDirectory": directory})
            before = _mark_state(marks, fd)
            if before == OTHER_FOLDER:
                raise ApiV2Error(409, "copy_folder_other", MARK_ISSUES[OTHER_FOLDER])
            try:
                mark = write_mark(fd, marks[0])
            except OSError as exc:
                raise ApiV2Error(422, "folder_unavailable", "판정별 복사 폴더에 파일을 쓸 수 없습니다.") from exc
    with registry(request) as db:
        still_administrator(request)
        current = _row(db, identifier)
        if current != row:
            raise ApiV2Error(409, "folder_changed", "다른 곳에서 서버 폴더 등록을 바꿨습니다. 목록을 다시 확인하십시오.")
        if before != CONFIRMED or marks[0] is None:
            db.execute("insert or ignore into output_marks values(?, ?)", (identifier, mark))
            audit(db, actor(request), "confirm", identifier, row, dict(row, outputMark=before))
        same = [name for name, in db.execute("select name from folders where output=?", (row["output"],))]
    live_copies.confirmed(same)
    return dict(row, revision=_registration_revision(row), outputMark=CONFIRMED)


def _withdrawn_copies(code, copies, text):
    projects = ", ".join(f"'{name}'" for name in sorted({row["project"] for row in copies}))
    from .live_copies import listed

    return ApiV2Error(409, code, text + (f" 프로젝트: {projects}." if projects else ""),
                      details={"count": len(copies), "items": copies, "copies": listed(copies)})


def _release(identifier, request, override=None):
    """Release a registration. While a withdrawn pass may still be in its pass folder that is refused, unless an
    administrator states that exactly the copies shown were dealt with by hand."""
    from . import live_copies

    with registry(request) as db:
        before = _row(db, identifier)
        names = {before["name"]} | {row[0] for row in db.execute(
            """select name from former_names where folder_id=? union select json_extract(previous,'$.name') from audit
               where event='rename' and folder_id=?""", (identifier, identifier))}
    # Read outside the registry transaction, which locks the whole installation. A pass withdrawn from here on
    # finds the folder released and is reported by the project itself.
    found = live_copies.left_in(Path(request.app.state.project_dir).resolve(), sorted(names))
    with registry(request) as db:
        if override is not None:
            still_administrator(request)
        current = _row(db, identifier)
        _check_registration_revision(request, current)
        if current != before:
            raise ApiV2Error(409, "folder_changed", "다른 곳에서 서버 폴더 등록을 바꿨습니다. 목록을 다시 확인하십시오.")
        _unused(request, before["name"])
        places, left, owners = {}, [], {}
        for row, key, owner in found:
            if key not in places:
                places[key] = whereabouts(db, *key)["id"]
            if places[key] == identifier:
                left.append(row)
                owners[owner["project_dir"]] = owner
        if override is None and left:
            raise _withdrawn_copies("withdrawn_copies_remain", left, (
                f"합격 판정을 거둔 사진 {len(left):,}장의 사본이 이 폴더의 합격 폴더에 남아 있을 수 있어 "
                "등록을 해제하지 않았습니다. 다음 공정은 합격 폴더의 파일을 양품으로 읽습니다."))
        if override is not None and live_copies.listed(left) != override.copies:
            raise _withdrawn_copies("withdrawn_copies_changed", left,
                                    "합격 폴더에 남은 사본의 목록이 바뀌었습니다. 목록을 다시 확인하십시오.")
        db.execute("delete from folders where id=?", (identifier,))
        db.execute("delete from label_inputs where folder_id=?", (identifier,))
        db.execute("delete from output_marks where folder_id=?", (identifier,))
        db.execute("delete from former_names where folder_id=?", (identifier,))
        audit(db, actor(request), "remove", identifier, before, None if override is None else dict(
            statement=override.statement.strip(), withdrawnCopies=left))
    for owner in owners.values():
        # The projects go on showing these copies until someone records there that each was removed.
        live_copies.settle(owner, retry=True)
    return Response(status_code=204)


@router.delete("/{identifier}", status_code=204, openapi_extra=policy("direct", role="admin"))
def remove_registered_folder(identifier: str, request: Request):
    return _after_looks(lambda: _release(identifier, request))


@router.post("/{identifier}/release", status_code=204, openapi_extra=policy("direct", FolderRelease, role="admin"))
def release_registered_folder(identifier: str, request: Request, body: FolderRelease):
    reauthenticate(request, body.password)
    if not any(unicodedata.category(ch)[0] in "LN" for ch in body.statement):
        raise ApiV2Error(422, "statement_required", "합격 폴더에 남은 사본을 어떻게 처리했는지 입력하십시오.")
    return _after_looks(lambda: _release(identifier, request, body))


def _project_name(project_key):
    try:
        return json.loads((Path(project_key) / "project.json").read_text(encoding="utf-8"))["name"]
    except (OSError, ValueError, KeyError, TypeError):
        return Path(project_key).name


def _root_users(request, db, root):
    """What would lose its folder: registrations inside ``root`` and the running inspections that read or copy there."""
    folders = sorted(row["name"] for row in db.execute("select name, input, output from folders")
                     if any(row[kind] and Path(row[kind]).is_relative_to(root) for kind in ("input", "output")))
    return folders, _uses(request, set(folders))


@router.post("/roots", status_code=201, openapi_extra=policy("direct", AllowedFolderAddition, role="admin"))
def add_allowed_folder(request: Request, body: AllowedFolderAddition) -> AllowedFolder:
    reauthenticate(request, body.password)
    def unchanged(db):
        allowed = roots(request, db)
        if body.orderRevision != _revision(db, allowed):
            raise ApiV2Error(409, "folder_list_changed", "허용 경로 목록을 다시 확인한 뒤 추가하십시오.")
        return allowed

    with registry(request) as db:
        allowed = unchanged(db)
        pending = None
        if body.pendingId is not None:
            pending = db.execute("select * from roots where id=? and pending=1", (body.pendingId,)).fetchone()
            if pending is None:
                raise not_found("승인 대기 경로")
        registered = [path for row in db.execute("select input,output from folders") for path in row if path]
        waiting = [row["path"] for row in db.execute("select path from roots where pending=1")]
    path, writable = check_allowed_folder(request, body.path, allowed=allowed, pending=pending, registered=registered,
                                          waiting=waiting)
    with registry(request) as db:
        still_administrator(request)
        unchanged(db)  # every change of the list or of a registration changes the revision
        if pending:
            db.execute("delete from roots where id=?", (body.pendingId,))
        row = dict(id=uuid4().hex, path=str(path), at=time.time(), actor=actor(request))
        db.execute("insert into roots(id,path,at,actor) values(:id,:path,:at,:actor)", row)
        audit(db, row["actor"], "allow_root", row["id"], current=dict(path=row["path"], entered=body.path, approved=body.pendingId))
    return dict(id=row["id"], path=row["path"], fixed=False, addedBy=row["actor"], writable=writable,
                addedAt=datetime.fromtimestamp(row["at"], timezone.utc).isoformat())


@router.delete("/roots/{identifier}", status_code=204, openapi_extra=policy("direct", role="admin"))
def remove_allowed_folder(identifier: str, request: Request):
    return _after_looks(lambda: _remove_allowed(identifier, request))


def _remove_allowed(identifier, request):
    with registry(request) as db:
        row = db.execute("select * from roots where id=?", (identifier,)).fetchone()
        if row is None:
            raise ApiV2Error(404, "not_found", "허용한 경로를 찾을 수 없습니다. 설치 설정으로 정한 경로는 해제할 수 없습니다.")
        folders, runs = _root_users(request, db, Path(row["path"]))
        runs = [run for run in runs if not run.get("checking")]
        if folders:
            names = ", ".join(f"'{name}'" for name in folders)
            text = f"이 경로를 쓰는 등록 폴더가 있어 허용을 해제하지 않았습니다. 등록 폴더: {names}."
            if runs:
                text += " " + _usage_text(runs) + " 작업이 끝나면 등록을 해제한 뒤 다시 시도하십시오."
            else:
                text += " 등록 폴더를 먼저 해제한 뒤 다시 시도하십시오."
            raise ApiV2Error(409, "allowed_folder_in_use", text, details={"folders": folders, "inspections": runs})
        if any(path.is_relative_to(row["path"]) for claim in _current_claims(request) for path in claim["paths"]):
            looks = [dict(project="", watch=False, folders=[], checking=True)]
            raise ApiV2Error(409, "allowed_folder_in_use",
                             "이 경로 안의 폴더 상태를 확인하는 요청이 끝나지 않아 허용을 해제하지 않았습니다. 잠시 뒤 다시 시도하십시오.",
                             details={"folders": [], "inspections": looks})
        db.execute("delete from roots where id=?", (identifier,))
        audit(db, actor(request), "remove_root", identifier, previous=dict(path=row["path"]))
    return Response(status_code=204)
