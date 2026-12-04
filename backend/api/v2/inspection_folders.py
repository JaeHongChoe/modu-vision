"""Server-owned folder registrations and safely opened directory handles."""
from contextlib import closing, contextmanager
import errno
import json
import os
from pathlib import Path
import sqlite3
import stat
import time
from uuid import uuid4

from .paging import Limit, Offset
from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from backend.assistant.catalogue import policy
from backend.engine.job_store import ledger
from .errors import ApiV2Error, not_found

router = APIRouter(prefix="/server/inspection-folders")


class FolderName(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=120, pattern=r"^[^/\\\x00-\x1f\x7f]+$")


class FolderRegistration(FolderName):
    input: str = Field(min_length=1, max_length=4096)
    output: str | None = Field(default=None, min_length=1, max_length=4096)


class RegisteredFolder(BaseModel):
    id: str
    name: str
    input: str | None
    output: str | None
    issues: dict[str, str] = Field(default_factory=dict)


class FolderRegistry(BaseModel):
    items: list[RegisteredFolder]
    roots: list[str]


def absolute(value):
    path = Path(value)
    if not path.is_absolute() or path.anchor != "/" or ".." in path.parts or "\x00" in value:
        raise ApiV2Error(422, "invalid_folder_path", "상위 폴더 이동 없이 절대 경로를 입력하십시오.")
    return path


def roots():
    return [absolute(item) for item in os.environ.get("MODU_INSPECTION_ROOTS", "").split(os.pathsep) if item]


@contextmanager
def open_directory(value, kind, *, legacy=False):
    path = absolute(value)
    allowed = roots()
    if not any(path.is_relative_to(root) for root in allowed) and not (legacy and not allowed):
        raise ApiV2Error(422, "folder_outside_roots", "설치 설정에서 허용한 경로 안의 폴더를 선택하십시오.")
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
        raise ApiV2Error(422, "overlapping_folders", "입력과 출력 폴더를 분리하십시오.")


@contextmanager
def registry(request):
    path = Path(request.app.state.project_dir).resolve().parent / "inspection-folders.sqlite"
    with closing(sqlite3.connect(path, timeout=30)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("begin immediate")
        db.execute("""create table if not exists folders(id text primary key, name text unique,
                   input text, output text, legacy integer not null)""")
        db.execute("create table if not exists migration(id integer primary key)")
        db.execute("""create table if not exists audit(at real, actor text, event text,
                   folder_id text, previous text, current text)""")
        legacy = os.getenv("MODU_INSPECTION_FOLDERS")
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
                row = dict(id=uuid4().hex, name=name, input=inputs.get(name), output=outputs.get(name))
                db.execute("insert into folders values(:id,:name,:input,:output,1)", row)
                audit(db, "installation", "migrate", row["id"], current=row)
            db.execute("insert into migration values(1)")
        yield db


def audit(db, actor, event, identifier, previous=None, current=None):
    entry = db.execute("insert into audit values(?,?,?,?,?,?)",
               (time.time(), actor, event, identifier, json.dumps(previous), json.dumps(current)))
    db.execute("delete from audit where rowid<=?", (entry.lastrowid-100000,))


def actor(request):
    return getattr(request.state, "team_actor", {}).get("username", "process-token")


def _row(db, identifier):
    result = db.execute("select * from folders where id=?", (identifier,)).fetchone()
    if result is None:
        raise not_found("등록 폴더")
    return dict(result)


def _unused(request, name):
    project_root = Path(request.app.state.project_dir).resolve()
    for job in ledger().active("inspection"):
        if Path(job["project_key"]).resolve().parent != project_root:
            continue
        spec = json.loads(job["spec_json"])
        if (options := spec.get("watch")) and name in (spec.get("folder"), options.get("copyTo")):
            raise ApiV2Error(409, "folder_in_use", "이 폴더를 사용하는 실시간 검사를 먼저 중지하십시오.")


def _available_name(db, name, identifier=""):
    if db.execute("select 1 from folders where name=? and id!=?", (name, identifier)).fetchone():
        raise ApiV2Error(409, "folder_name_taken", "같은 이름의 등록 폴더가 있습니다.")


@contextmanager
def registered(request, kind, name, *, db=None):
    if db is None:
        with registry(request) as catalog:
            row = catalog.execute("select * from folders where name=?", (name,)).fetchone()
    else:
        row = db.execute("select * from folders where name=?", (name,)).fetchone()
    if row is None or row[kind] is None:
        raise not_found("등록 폴더")
    with open_directory(row[kind], kind, legacy=bool(row["legacy"])) as opened:
        yield opened


@router.get("", openapi_extra=policy("read", role="admin"))
def list_registered_folders(request: Request, limit: Limit = 100, offset: Offset = 0) -> FolderRegistry:
    with registry(request) as db:
        rows = [dict(row) for row in db.execute("select * from folders order by name limit ? offset ?", (limit,offset))]
    for row in rows:
        issues = {}
        for kind in ("input", "output"):
            if row[kind] is None:
                continue
            try:
                with open_directory(row[kind], kind, legacy=bool(row["legacy"])):
                    pass
            except ApiV2Error as exc:
                issues[kind] = exc.message
        row["issues"] = issues
    return {"items": rows, "roots": [str(path) for path in roots()]}


@router.post("", status_code=201, openapi_extra=policy("direct", FolderRegistration, role="admin"))
def add_registered_folder(request: Request, body: FolderRegistration) -> RegisteredFolder:
    with open_directory(body.input, "input") as (source, _):
        dest = None
        if body.output is not None:
            with open_directory(body.output, "output") as (dest, _):
                overlap(source, dest)
    row = dict(id=uuid4().hex, name=body.name, input=str(source), output=str(dest) if dest else None)
    with registry(request) as db:
        _available_name(db, body.name)
        db.execute("insert into folders values(:id,:name,:input,:output,0)", row)
        audit(db, actor(request), "add", row["id"], current=row)
    return row


@router.patch("/{identifier}", openapi_extra=policy("direct", FolderName, role="admin"))
def rename_registered_folder(identifier: str, request: Request, body: FolderName) -> RegisteredFolder:
    with registry(request) as db:
        before = _row(db, identifier)
        if body.name == before["name"]:
            return before
        _available_name(db, body.name, identifier)
        _unused(request, before["name"])
        after = dict(before, name=body.name)
        db.execute("update folders set name=? where id=?", (body.name, identifier))
        audit(db, actor(request), "rename", identifier, before, after)
    return after


@router.delete("/{identifier}", status_code=204, openapi_extra=policy("direct", role="admin"))
def remove_registered_folder(identifier: str, request: Request):
    with registry(request) as db:
        before = _row(db, identifier)
        _unused(request, before["name"])
        db.execute("delete from folders where id=?", (identifier,))
        audit(db, actor(request), "remove", identifier, before)
    return Response(status_code=204)
