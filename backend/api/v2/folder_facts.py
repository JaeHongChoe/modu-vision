"""What a person needs to know about a registered input folder before an inspection: whether it can be opened, whether
the training photos came from it, how many photos it holds, and which copy folder belongs to it."""
from contextlib import closing
from datetime import datetime, timezone
from functools import wraps
import json
import logging
import os
from pathlib import Path
import sqlite3
from threading import Event, Lock, Thread
import time

from pydantic import BaseModel, Field

from backend.engine.job_store import ledger
from . import inspection_folders as folders
from .errors import ApiV2Error, not_found

logger = logging.getLogger(__name__)


class InspectionInput(BaseModel):
    name: str
    path: str | None = Field(description="null for everybody but administrators")
    unreadable: bool = Field(description="The folder cannot be opened now.")
    training: bool | None = Field(description="Photos of this project were imported from this folder; null if not known")
    output: bool = Field(description="This registration also has a folder for copies.")


class InspectionInputPhotos(BaseModel):
    photos: int | None = Field(description="Supported files now, sub-folders included; null if not counted, never 0 for that")
    photosMore: bool = Field(description="Counting stopped at its limit of files or of time; there may be more. "
                                         "Together with unreadable: the folder did not answer in time.")
    tooMany: bool = Field(description="Counted more photos than one folder inspection accepts. Never true for a guess.")
    countedAt: str
    unreadable: bool = Field(description="The folder or a sub-folder cannot be opened now.")


# A folder on a network drive that does not answer must not hold up the page. The answers below are read on their own
# thread and waited for this long. A question that is still open is joined while it is new; an older one is left to
# itself and asked anew, so that a drive that works again answers at once. A thread that hangs in the drive cannot be
# ended: beyond OPEN_QUESTIONS of them for one folder nothing new is started until one of them returns.
ANSWER_SECONDS = 2.0
COUNT_PHOTOS = 5_000    # what one folder inspection accepts: ``inspection.MAX_INSPECTION_FILES``
COUNT_SECONDS = 2.0
JOIN_SECONDS = 5.0
OPEN_QUESTIONS = 6
_asked: dict[str, list["_Question"]] = {}
_asked_lock = Lock()


class _Question:
    def __init__(self, path, allowed, own, suffixes=None, marks=None):
        self.path, self.allowed, self.own, self.suffixes, self.marks = path, allowed, own, suffixes, marks
        self.at = time.monotonic()
        self.done = Event()
        self.identity = None      # of the opened folder
        self.mark = None          # of an output folder (``marks``): ``inspection_folders._mark_state``
        self.failed = True        # until the folder was opened; again if it, or one inside it, could not be read
        self.photos, self.more = 0, False
        self.beyond = False       # a photo beyond COUNT_PHOTOS was seen; not set when the time ran out

    def answer(self):
        try:
            kind = "input" if self.marks is None else "output"
            with folders.open_directory(self.path, kind, allowed=self.allowed, own=self.own) as (_, fd):
                self.identity = folders._identity(fd)
                if self.marks is not None:
                    self.mark = folders._mark_state(self.marks, fd)
                self.failed = False
                until = time.monotonic() + COUNT_SECONDS
                for photo in _entries(fd, self.suffixes, self.own.refuse) if self.suffixes else ():
                    self.beyond = photo and self.photos == COUNT_PHOTOS
                    if self.beyond or time.monotonic() >= until:
                        self.more = True
                        break
                    self.photos += photo
        except Exception as exc:  # noqa: BLE001 - whatever it is, nobody may take this folder for an open one
            self.failed = True
            if not isinstance(exc, (ApiV2Error, OSError)):
                _report(exc, "A server folder could not be read.")


def _entries(fd, suffixes, check):
    """One value for every entry below this folder, true for a photo: the files ``inspection.folder_sources`` reads.
    ``check`` refuses a folder as it does there."""
    check(fd)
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
            yield from _entries(inside, suffixes, check)
        finally:
            os.close(inside)


def _ask(path, allowed, own, suffixes=None, marks=None):
    with _asked_lock:
        waiting = _asked.get(path, [])
        same = [question for question in waiting if (question.suffixes is None) == (suffixes is None)
                and question.marks == marks]
        if same and (time.monotonic() - same[-1].at < JOIN_SECONDS or len(waiting) >= OPEN_QUESTIONS):
            return same[-1]
        question = _Question(path, allowed, own, suffixes, marks)
        if len(waiting) >= OPEN_QUESTIONS:
            return question     # not asked, so it is never answered
        _asked[path] = [*waiting, question]

    def forget():
        with _asked_lock:
            left = [other for other in _asked[path] if other is not question]
            if left:
                _asked[path] = left
            else:
                del _asked[path]

    def run():
        try:
            question.answer()
        finally:
            forget()
            question.done.set()

    try:
        Thread(target=run, name="server-folder", daemon=True).start()
    except RuntimeError as exc:     # the process has no thread left
        forget()
        _report(exc, "A server folder could not be asked.")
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
    own = folders.own_folders(request)
    questions = [_ask(row["input"], allowed, own) for row in rows]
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


def output_holds(request, rows):
    """Ask every output folder whether it is the registered one. Returns what waits for the answers: ``{name: why nothing new
    is put into it now}``; a folder that cannot be opened, or does not answer in time, is among them."""
    rows = [row for row in rows if row["output"] is not None]
    if not rows:
        return dict
    with folders.registry(request) as db:
        allowed = folders.roots(request, db)
        marks = {row["id"]: folders._marks(db, row) for row in rows}
    own = folders.own_folders(request)
    questions = [_ask(row["output"], allowed, own, marks=marks[row["id"]]) for row in rows]
    until = time.monotonic() + ANSWER_SECONDS

    def answers():
        found = {}
        for row, question in zip(rows, questions):
            opened = question.done.wait(max(0, until - time.monotonic())) and not question.failed
            if not opened or question.mark != folders.CONFIRMED:
                found[row["name"]] = question.mark if opened else "no_answer"
        return found
    return answers


def _created(project):
    try:
        value = project.get("created_at")
        return value if isinstance(value, (int, float)) else datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError):
        return 0


def count_photos(request, name, suffixes, mark=None):
    """The number of photos in one input folder now, up to a limit of files and of time."""
    with folders.registry(request) as db:
        row = db.execute("select id,input from folders where name=?", (name,)).fetchone()
        folders.check_folder(row, "input", mark)
        if row is None or row["input"] is None:
            raise not_found("등록 폴더")
        allowed = folders.roots(request, db)
    question = _ask(row["input"], allowed, folders.own_folders(request), suffixes)
    finished = question.done.wait(COUNT_SECONDS + 0.5)
    photos, more, unreadable = question.photos, question.more or not finished, question.failed
    if unreadable:
        photos, more = None, not finished
    return dict(photos=photos or (None if more else photos), photosMore=more, unreadable=unreadable,
                tooMany=finished and question.beyond and not unreadable,
                countedAt=datetime.now(timezone.utc).isoformat())


def own_output(request, spec):
    """The registration of the input folder an inspection was started with, if it still has a copy folder. By the id of
    the registration: a name is given to another folder, and a file system gives the number of a removed folder to the
    next one. None for an inspection that was started before the id was kept."""
    path = Path(request.app.state.project_dir).resolve().parent / "inspection-folders.sqlite"
    if not spec.get("folderId") or not path.is_file():
        return None
    # Read on every status poll, so without the write lock that ``registry`` takes and without a long wait for one.
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
        db.row_factory = sqlite3.Row
        row = db.execute("select id,name,output from folders where id=? and output is not null", (spec["folderId"],)).fetchone()
    return (row["name"], folders.folder_mark(row, "output")) if row else None


def with_own_output(route):
    """Every answer of one inspection's status names its copy folder: a screen keeps the last answer it got, also the
    one to a stop or a pause. The id of the registration is read from the job ledger, including a new registration on resume.

    The route has done its work before the lookup starts. So no failure of the lookup may replace its answer: a person
    whose stop was carried out would read an error and stop again. The route's own errors pass unchanged."""
    @wraps(route)
    def answer(*, jid, request, **values):
        summary = route(jid=jid, request=request, **values)
        try:
            from . import stored_values
            own = own_output(request, stored_values.recipe(json.loads(ledger().record(jid)["spec_json"])))
        except Exception as exc:  # noqa: BLE001 - an addition to the answer, never its condition
            own = None
            _report(exc, "The copy folder of an inspection could not be looked up; the answer goes out without it.")
        return dict(summary, ownOutput=own and own[0], ownOutputMark=own and own[1])
    return answer


_reported: set[tuple[type, str]] = set()


def _report(exc, what):
    """Once for every cause: a screen asks for the status every second."""
    cause = type(exc), str(exc)
    with _asked_lock:
        if cause in _reported:
            return
        if len(_reported) >= 100:
            _reported.clear()
        _reported.add(cause)
    logger.warning(what, exc_info=exc)
