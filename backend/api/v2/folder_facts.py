"""What a person needs to know about a registered input folder before an inspection: whether it can be opened, whether
the training photos came from it, how many photos it holds, and which copy folder belongs to it."""
from contextlib import closing
from datetime import datetime, timezone
from functools import wraps
import json
import os
from pathlib import Path
import sqlite3
from threading import Event, Lock, Thread
import time

from pydantic import BaseModel, Field

from backend.engine.job_store import ledger
from . import inspection_folders as folders
from .errors import ApiV2Error, not_found


class InspectionInput(BaseModel):
    name: str
    path: str | None = Field(description="null for everybody but administrators")
    unreadable: bool = Field(description="The folder cannot be opened now.")
    training: bool | None = Field(description="Photos of this project were imported from this folder; null if not known")
    output: bool = Field(description="This registration also has a folder for copies.")


class InspectionInputPhotos(BaseModel):
    photos: int | None = Field(description="Supported files now, sub-folders included; null if not counted, never 0 for that")
    photosMore: bool = Field(description="Counting stopped at its limit of files or of time; there may be more.")
    countedAt: str
    unreadable: bool = Field(description="The folder or a sub-folder cannot be opened now.")


# A folder on a network drive that does not answer must not hold up the page or the registry. The answers below are
# read on their own thread and waited for this long; a question that is still open is joined, never asked twice.
ANSWER_SECONDS = 2.0
COUNT_PHOTOS = 5_000
COUNT_SECONDS = 2.0
_asked: dict[tuple, "_Question"] = {}
_asked_lock = Lock()


class _Question:
    def __init__(self, path, allowed, suffixes=None):
        self.path, self.allowed, self.suffixes = path, allowed, suffixes
        self.done = Event()
        self.identity = None      # of the opened folder
        self.failed = False       # the folder, or one inside it, could not be opened or read
        self.photos, self.more = 0, False

    def answer(self):
        until = time.monotonic() + COUNT_SECONDS
        try:
            with folders.open_directory(self.path, "input", allowed=self.allowed) as (_, fd):
                self.identity = folders._identity(fd)
                for photo in _entries(fd, self.suffixes) if self.suffixes else ():
                    if time.monotonic() >= until or photo and self.photos == COUNT_PHOTOS:
                        self.more = True
                        break
                    self.photos += photo
        except (ApiV2Error, OSError):
            self.failed = True


def _entries(fd, suffixes):
    """One value for every entry below this folder, true for a photo: the files ``inspection.folder_sources`` reads."""
    below = []
    with os.scandir(fd) as entries:
        for entry in entries:
            if entry.is_dir(follow_symlinks=False):
                below.append(entry.name)
            yield Path(entry.name).suffix.lower() in suffixes and entry.is_file(follow_symlinks=False)
    for name in below:
        try:
            inside = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
        except FileNotFoundError:
            continue    # removed since the listing, as in a folder that a line empties
        try:
            yield from _entries(inside, suffixes)
        finally:
            os.close(inside)


def _ask(path, allowed, suffixes=None):
    key = (path, suffixes is not None)

    def run():
        try:
            question.answer()
        finally:
            with _asked_lock:
                del _asked[key]
            question.done.set()

    with _asked_lock:
        if key in _asked:
            return _asked[key]
        question = _asked[key] = _Question(path, allowed, suffixes)
        Thread(target=run, name="server-folder", daemon=True).start()
    return question


def inputs(request, project, rows):
    """What a person needs to know about each input folder before choosing it. Nothing is counted here."""
    from .server_setup import _is_admin
    rows = [row for row in rows if row["input"] is not None]
    if not rows:
        return []
    with folders.registry(request) as db:
        allowed = folders.roots(request, db)
        saved = dict(db.execute("select folder_id, identity from label_inputs"))
        imported = {item[0] for item in db.execute("select identity from training_inputs where project=?", (project["id"],))}
        recorded = db.execute("select at from training_recorded").fetchone()[0]
    # Without a record, "not imported" is known only for a project that is younger than the records.
    unrecorded = False if _created(project) >= recorded else None
    questions = [_ask(row["input"], allowed) for row in rows]
    until = time.monotonic() + ANSWER_SECONDS
    result = []
    for row, question in zip(rows, questions):
        opened = question.done.wait(max(0, until - time.monotonic())) and not question.failed
        now, before = question.identity if opened else None, saved.get(row["id"])
        if (now or before) in imported:
            training = True
        elif not (now or before) or now and before and now != before:
            training = None     # never opened, or another folder is at the path since the registration
        else:
            training = unrecorded
        result.append(dict(name=row["name"], path=row["input"] if _is_admin(request) else None,
                           unreadable=not opened, training=training, output=row["output"] is not None))
    return result


def _created(project):
    try:
        value = project.get("created_at")
        return value if isinstance(value, (int, float)) else datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError):
        return 0


def count_photos(request, name, suffixes):
    """The number of photos in one input folder now, up to a limit of files and of time."""
    with folders.registry(request) as db:
        row = db.execute("select input from folders where name=?", (name,)).fetchone()
        if row is None or row["input"] is None:
            raise not_found("등록 폴더")
        allowed = folders.roots(request, db)
    question = _ask(row["input"], allowed, suffixes)
    finished = question.done.wait(COUNT_SECONDS + 0.5)
    photos, more = question.photos, question.more or not finished
    # A folder that has not even been opened after this time counts as one that cannot be opened now.
    unreadable = question.failed or question.identity is None
    if unreadable:
        photos, more = None, False
    return dict(photos=photos or (None if more else photos), photosMore=more, unreadable=unreadable,
                countedAt=datetime.now(timezone.utc).isoformat())


def own_output(request, spec):
    """The registration whose copy folder belongs to the input folder an inspection really read, or None when the
    server cannot tell. Compared by the identity of the folder: a name can be given to another folder."""
    identity = spec.get("folderIdentity") or spec.get("watchFolderIdentity")
    path = Path(request.app.state.project_dir).resolve().parent / "inspection-folders.sqlite"
    if not identity or not path.is_file():
        return None
    try:
        # Read on every status poll, so without the write lock that ``registry`` takes.
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
            names = [row[0] for row in db.execute(
                "select f.name from folders f join label_inputs l on l.folder_id=f.id "
                "where f.output is not null and l.identity=?", (":".join(map(str, identity)),))]
    except sqlite3.OperationalError:
        return None
    if len(names) == 1:
        return names[0]
    return spec.get("folder") if spec.get("folder") in names else None


def with_own_output(route):
    """Every answer of one inspection's status names its copy folder: a screen keeps the last answer it got, also the
    one to a stop or a pause. The run file drops the identity after the intake; the job ledger keeps it."""
    @wraps(route)
    def answer(*, jid, request, **values):
        summary = route(jid=jid, request=request, **values)
        return dict(summary, ownOutput=own_output(request, json.loads(ledger().record(jid)["spec_json"])))
    return answer
