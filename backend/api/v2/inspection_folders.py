"""Server-owned folder registrations and safely opened directory handles."""
from contextlib import ExitStack, closing, contextmanager, nullcontext
from contextvars import ContextVar
from datetime import datetime, timezone
import errno
import hashlib
import json
import logging
import os
from pathlib import Path
import sqlite3
import stat
import time
from typing import Annotated
from uuid import uuid4

from .paging import Limit, Offset
from fastapi.routing import APIRoute
from fastapi.exceptions import RequestValidationError
from starlette.concurrency import run_in_threadpool
from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from backend.assistant.catalogue import policy
from backend.engine.job_store import ledger
from .errors import ApiV2Error, not_found
from .folder_labels import FolderLabels


class FolderRoute(APIRoute):
    """Check the interactive session before parsing a change or dispatching to the handler."""
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def change(request):
            if request.method == "GET":
                return await handler(request)
            try:
                user = getattr(request.state, "team_actor", None)
                if not (user and user.get("administrator") and getattr(request.state, "account_session_token", None)):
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


class FolderRegistry(BaseModel):
    items: list[RegisteredFolder]
    roots: list[str]
    allowedFolders: list[AllowedFolder] = Field(default_factory=list)
    orderRevision: str


def absolute(value):
    path = Path(value)
    if not path.is_absolute() or path.anchor != "/" or ".." in path.parts or "\x00" in value:
        raise ApiV2Error(422, "invalid_folder_path", "상위 폴더 이동 없이 절대 경로를 입력하십시오.")
    return path


def fixed_roots(request):
    fixed = []
    for value in os.environ.get("MODU_INSPECTION_ROOTS", "").split(os.pathsep):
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


@contextmanager
def open_directory(value, kind, *, allowed):
    """Open only a path covered by the current registry."""
    path = absolute(value)
    if not any(path.is_relative_to(root) for root in allowed):
        raise ApiV2Error(422, "folder_outside_roots", "허용한 경로 안의 폴더를 선택하십시오. 등록할 수 있는 경로는 관리 → 서버 폴더에서 추가합니다.")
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
            mode = os.R_OK | os.X_OK
            if kind == "output":
                mode |= os.W_OK
            if not os.access(".", mode, dir_fd=fd, effective_ids=True):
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


def overlap(source, dest):
    if source.is_relative_to(dest) or dest.is_relative_to(source):
        raise ApiV2Error(422, "overlapping_folders", "입력 폴더와 판정별 복사 폴더를 분리하십시오.")


def _plain_path(path):
    if path != path.strip():
        raise ApiV2Error(422, "ambiguous_folder_path",
                         "경로 앞뒤의 공백을 확인하십시오. 폴더 이름이 공백으로 끝나면 마지막 공백 뒤에 /를 붙이십시오.")
    if any(ord(ch) < 32 or 127 <= ord(ch) < 160 or ch in "\u2028\u2029" for ch in path):
        raise ApiV2Error(422, "invalid_folder_path", "경로는 제어 문자 없이 한 줄로 입력하십시오.")


# Operating-system trees: an allowed folder may be neither inside one nor contain one (that refuses "/" and "/var").
SYSTEM_TREES = tuple(Path(item) for item in (
    "/proc", "/sys", "/dev", "/etc", "/boot", "/bin", "/sbin", "/lib", "/lib32", "/lib64", "/libx32", "/usr",
    "/run", "/var/run", "/var/lib", "/var/log", "/var/cache", "/var/spool", "/var/mail", "/root", "/snap",
    "/lost+found"))
# Shared top-level folders hold unrelated data: allow a folder inside them, not the folder itself.
TOO_BROAD = frozenset(Path(item) for item in ("/home", "/tmp", "/var", "/var/tmp", "/mnt", "/media", "/opt", "/srv"))
CHECKOUT = Path(__file__).resolve().parents[3]


def _overlaps(first, second):
    return first.is_relative_to(second) or second.is_relative_to(first)


def _protected(request):
    """The product's own data folder (accounts, keys, projects), its installation and the service account's secrets."""
    home = Path.home()
    return [Path(request.app.state.project_dir).resolve().parent, CHECKOUT,
            *(home / name for name in (".ssh", ".config", ".gnupg"))]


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
        return ApiV2Error(422, "allowed_folder_protected",
                          "제품의 데이터 폴더나 설치 폴더, 서비스 계정의 설정 폴더와 겹치는 경로는 허용할 수 없습니다.")
    return None


def _root_state(path):
    """Checked again at every listing: a folder replaced by a link, removed or made unreadable shows its issue."""
    try:
        with open_directory(str(path), "input", allowed=[path]) as (_, fd):
            return dict(writable=os.access(".", os.R_OK | os.W_OK | os.X_OK, dir_fd=fd, effective_ids=True),
                        issue=None)
    except ApiV2Error as exc:
        return dict(writable=False, issue=exc.message)


def check_allowed_folder(request, db, value, allowed, pending):
    """Every rule for a folder an administrator allows. Returns the resolved path and whether it is writable."""
    _plain_path(value)
    absolute(value)
    path = _resolved(value)
    if problem := _place_problem(request, path):
        raise problem
    # Opened component by component without following links: a link swapped in after resolving is refused here.
    with open_directory(str(path), "input", allowed=[path]) as (_, fd):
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
        for item in db.execute("select input,output from folders"):
            if any(registered and path in Path(registered).parents for registered in item):
                raise ApiV2Error(409, "allowed_folder_widens", "등록한 폴더의 상위 경로를 허용할 수 없습니다.")
        for item in db.execute("select path from roots where pending=1"):
            if Path(item["path"]).is_relative_to(path):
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
                        with open_directory(row["input"], "input", allowed=roots(request, db)) as (_, fd):
                            db.execute("insert into label_inputs values(?, ?)", (row["id"], _identity(fd)))
                    except ApiV2Error:
                        # Existing inaccessible registrations must remain visible for repair.
                        pass
                audit(db, "installation", "migrate", row["id"], current=row)
            db.execute("insert into migration values(1)")
        yield db


def audit(db, actor, event, identifier, previous=None, current=None):
    if event != "refused":
        db.execute("update folder_version set revision=? where id=1", (uuid4().hex,))
    entry = db.execute("insert into audit values(?,?,?,?,?,?)",
               (time.time(), actor, event, identifier, json.dumps(previous), json.dumps(current)))
    db.execute("delete from audit where rowid<=?", (entry.lastrowid-100000,))


def actor(request):
    return getattr(request.state, "team_actor", {}).get("username", "process-token")


def refusal(request, reason):
    # Separate transaction after rollback. Never persist submitted fields or credentials.
    with registry(request, migrate=False) as db:
        audit(db, getattr(request.state, "folder_actor", actor(request)), "refused", request.path_params.get("identifier"),
              current=dict(method=request.method, path=request.url.path, reason=reason))


def _revision(db, allowed):
    revision = db.execute("select revision from folder_version where id=1").fetchone()[0]
    grants = [tuple(row) for row in db.execute("select id,path,pending from roots order by path")]
    return hashlib.sha256(json.dumps([revision, list(map(str, allowed)), grants]).encode()).hexdigest()


def _row(db, identifier):
    result = db.execute("select * from folders where id=?", (identifier,)).fetchone()
    if result is None:
        raise not_found("등록 폴더")
    return dict(result)


def _uses(request, names):
    from . import receiving
    project_root = Path(request.app.state.project_dir).resolve()
    runs = []
    for job in ledger().active("inspection"):
        if Path(job["project_key"]).resolve().parent != project_root:
            continue
        spec = json.loads(job["spec_json"])
        options = spec.get("watch") or {}
        used = sorted({spec.get("folder"), options.get("copyTo")} & names)
        if used:
            runs.append(dict(project=_project_name(job["project_key"]), watch=bool(options), folders=used))
    for project, folder in receiving.folder_imports():
        if folder in names and Path(project).resolve().parent == project_root:
            runs.append(dict(project=_project_name(project), watch=False, folders=[folder], importing=True))
    return runs


def _usage_text(runs):
    def describe(run):
        kind = "이름표 가져오기" if run.get("importing") else "실시간 검사" if run["watch"] else "폴더 검사"
        return f"프로젝트 '{run['project']}'의 {kind}({', '.join(run['folders'])})"
    return "대기 중이거나 실행 중인 작업은 " + ", ".join(map(describe, runs)) + "입니다."


def _unused(request, name):
    if runs := _uses(request, {name}):
        raise ApiV2Error(409, "folder_in_use", _usage_text(runs) + " 작업이 끝난 뒤 다시 시도하십시오.",
                         details={"folders": [name], "inspections": runs})


# Local callers can bind a human approval to the exact registration and opened directory.
# An HTTP header alone cannot establish, change or remove this condition.
approved_folders: ContextVar[dict[str, str] | None] = ContextVar("approved_folders", default=None)


def directory_revision(row, kind, fd):
    opened = os.fstat(fd)
    fields = (_registration_revision(dict(row)), kind, opened.st_dev, opened.st_ino)
    return hashlib.sha256(json.dumps(fields).encode("ascii")).hexdigest()


def _identity(fd):
    opened = os.fstat(fd)
    return f"{opened.st_dev}:{opened.st_ino}"


def _check_label_input(projects, path, opened, saved):
    if path.is_relative_to(projects) or projects.is_relative_to(path):
        raise ApiV2Error(422, "folder_project_data", "이름표를 가져오려면 프로젝트 저장 경로와 분리된 입력 폴더를 선택하십시오.")
    if saved is not None and saved != opened:
        raise ApiV2Error(412, "folder_changed", "등록한 입력 폴더가 바뀌었습니다. 이름표를 가져오려면 경로를 확인하고 다시 등록하십시오.")


def folder_id(db, name):
    """The registration that has this name now. The name can go to another folder later; this id cannot."""
    row = db.execute("select id from folders where name=?", (name,)).fetchone()
    return row and row[0]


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
        except ApiV2Error:
            return      # a preview, or an import that stored nothing
        with registry(request) as db:
            db.execute("""insert or ignore into training_inputs select ?, l.identity, ? from label_inputs l
                       join folders f on f.id=l.folder_id where f.name=?""", (project["id"], time.time(), options.folder))
    except (ApiV2Error, OSError, sqlite3.Error):
        logger.exception("The folder of a finished import could not be recorded")


@contextmanager
def label_input(request, project, name, *, preview=False):
    """Open the same scoped source for a direct import or either assistant approval.

    Take the registration, displayed name and descriptor together. Keep the descriptor, not the
    registry transaction, while scanning files. A project directory is never a shared input.
    """
    from . import access, store

    actor = getattr(request.state, "team_actor", None)
    access.require_action(access.role(store.metadata(project)[0], actor), access.ROUTES["import_labels_folder"])
    projects = Path(request.app.state.project_dir).resolve()
    with ExitStack() as stack:
        with registry(request, preview=preview) as db:
            path, fd = stack.enter_context(registered(request, "input", name, db=db))
            row = db.execute("select * from folders where name=?", (name,)).fetchone()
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


@contextmanager
def registered(request, kind, name, *, db=None):
    # Acquire the descriptor before releasing the registry snapshot. A long scan must not hold the write lock.
    with ExitStack() as opened_dirs:
        with registry(request) if db is None else nullcontext(db) as catalog:
            row = catalog.execute("select * from folders where name=?", (name,)).fetchone()
            if row is None or row[kind] is None:
                raise not_found("등록 폴더")
            opened = opened_dirs.enter_context(open_directory(row[kind], kind, allowed=roots(request, catalog)))
        expected = approved_folders.get()
        if expected is not None and expected.get(kind) != directory_revision(row, kind, opened[1]):
            raise ApiV2Error(412, "folder_changed", "승인한 서버 폴더가 바뀌었습니다. 등록 정보를 다시 확인하십시오.")
        yield opened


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
    with registry(request) as db:
        paths = roots(request, db)
        allowed = [str(path) for path in paths]
        added = [dict(row) for row in db.execute("select * from roots order by path")]
        rows = [dict(row) for row in db.execute(
            "select f.*, l.identity from folders f left join label_inputs l on l.folder_id=f.id "
            "order by f.name limit ? offset ?", (limit, offset))]
        if rows:
            labels = FolderLabels(db)
        # Include the revision even for an empty final page after a concurrent removal.
        revision = _revision(db, paths)
    for row in rows:
        saved = row.pop("identity")
        issues = labels.issues(row)
        for kind in ("input", "output"):
            if row[kind] is None:
                continue
            try:
                with open_directory(row[kind], kind, allowed=paths) as (path, fd):
                    if kind == "input":
                        _check_label_input(projects, path, _identity(fd), saved)
            except ApiV2Error as exc:
                issues[kind] = exc.message
        row["issues"] = issues
        row["revision"] = _registration_revision(row)
    folders = [dict(_root_state(path), id=None, path=str(path), fixed=True) for path in fixed_roots(request)]
    folders += [dict({} if row["pending"] else _root_state(Path(row["path"])),
                     pending=bool(row["pending"]), id=row["id"], path=row["path"], fixed=False, addedBy=row["actor"],
                     addedAt=datetime.fromtimestamp(row["at"], timezone.utc).isoformat()) for row in added]
    return {"items": rows, "roots": allowed, "allowedFolders": folders, "orderRevision": revision}


@router.post("", status_code=201, openapi_extra=policy("direct", FolderRegistration, role="admin"))
def add_registered_folder(request: Request, body: FolderRegistration) -> RegisteredFolder:
    for path in (body.input, body.output):
        if path is not None:
            _plain_path(path)
    # Checked in the registry transaction, so an allowed folder cannot be removed between check and insert.
    with registry(request) as db:
        allowed = roots(request, db)
        with open_directory(body.input, "input", allowed=allowed) as (source, source_fd):
            identity = _identity(source_fd)
            dest = None
            if body.output is not None:
                with open_directory(body.output, "output", allowed=allowed) as (dest, _):
                    overlap(source, dest)
        row = dict(id=uuid4().hex, name=body.name, input=str(source), output=str(dest) if dest else None,
                   outputName=body.outputName if dest else None)
        FolderLabels(db).check(row)
        db.execute("insert into folders(id,name,input,output,legacy,outputName) values(:id,:name,:input,:output,0,:outputName)", row)
        db.execute("insert into label_inputs values(?, ?)", (row["id"], identity))
        audit(db, actor(request), "add", row["id"], current=row)
    return dict(row, revision=_registration_revision(row))


@router.patch("/{identifier}", openapi_extra=policy("direct", FolderName, role="admin"))
def rename_registered_folder(identifier: str, request: Request, body: FolderName) -> RegisteredFolder:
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
        db.execute("update folders set name=?, outputName=? where id=?",
                   (after["name"], after["outputName"], identifier))
        audit(db, actor(request), "rename", identifier, before, after)
    return dict(after, revision=_registration_revision(after))


@router.delete("/{identifier}", status_code=204, openapi_extra=policy("direct", role="admin"))
def remove_registered_folder(identifier: str, request: Request):
    with registry(request) as db:
        before = _row(db, identifier)
        _check_registration_revision(request, before)
        _unused(request, before["name"])
        db.execute("delete from folders where id=?", (identifier,))
        db.execute("delete from label_inputs where folder_id=?", (identifier,))
        audit(db, actor(request), "remove", identifier, before)
    return Response(status_code=204)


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
    with registry(request) as db:
        allowed = roots(request, db)
        if body.orderRevision != _revision(db, allowed):
            raise ApiV2Error(409, "folder_list_changed", "허용 경로 목록을 다시 확인한 뒤 추가하십시오.")
        pending = None
        if body.pendingId is not None:
            pending = db.execute("select * from roots where id=? and pending=1", (body.pendingId,)).fetchone()
            if pending is None:
                raise not_found("승인 대기 경로")
        path, writable = check_allowed_folder(request, db, body.path, allowed, pending)
        if pending:
            db.execute("delete from roots where id=?", (body.pendingId,))
        row = dict(id=uuid4().hex, path=str(path), at=time.time(), actor=actor(request))
        db.execute("insert into roots(id,path,at,actor) values(:id,:path,:at,:actor)", row)
        audit(db, row["actor"], "allow_root", row["id"], current=dict(path=row["path"], entered=body.path, approved=body.pendingId))
    return dict(id=row["id"], path=row["path"], fixed=False, addedBy=row["actor"], writable=writable,
                addedAt=datetime.fromtimestamp(row["at"], timezone.utc).isoformat())


@router.delete("/roots/{identifier}", status_code=204, openapi_extra=policy("direct", role="admin"))
def remove_allowed_folder(identifier: str, request: Request):
    with registry(request) as db:
        row = db.execute("select * from roots where id=?", (identifier,)).fetchone()
        if row is None:
            raise ApiV2Error(404, "not_found", "허용한 경로를 찾을 수 없습니다. 설치 설정으로 정한 경로는 해제할 수 없습니다.")
        folders, runs = _root_users(request, db, Path(row["path"]))
        if folders:
            names = ", ".join(f"'{name}'" for name in folders)
            text = f"이 경로를 쓰는 등록 폴더가 있어 허용을 해제하지 않았습니다. 등록 폴더: {names}."
            if runs:
                text += " " + _usage_text(runs) + " 작업이 끝나면 등록을 해제한 뒤 다시 시도하십시오."
            else:
                text += " 등록 폴더를 먼저 해제한 뒤 다시 시도하십시오."
            raise ApiV2Error(409, "allowed_folder_in_use", text, details={"folders": folders, "inspections": runs})
        db.execute("delete from roots where id=?", (identifier,))
        audit(db, actor(request), "remove_root", identifier, previous=dict(path=row["path"]))
    return Response(status_code=204)
