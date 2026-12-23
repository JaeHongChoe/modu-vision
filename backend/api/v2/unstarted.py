"""One project the server cannot start or cannot read, beside all the others that go on.

Three things are kept here, for this process only: a project whose start raised, a project whose settings cannot be read,
and the inspections of a project whose file cannot be opened. The first two give no pass (``pass_stops.settings_read``), so
the pass files leave the pass folder and the receivers of notices are told, as for settings that are lost. A request of
such a project is refused with the sentence that says who has to do what; ``operations-status`` and the first page answer
with it. The follow-up loop starts the project as soon as it can be read again: no restart is needed."""
from __future__ import annotations

import json
import logging
import secrets
import sqlite3
import threading
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from . import pass_stops, store
from .errors import ApiV2Error

SETTINGS, START, INSPECTIONS = "project_settings_unreadable", "project_not_started", "inspections_unreadable"
RESTORE = "합격은 모두 재검으로 표시하고 합격 폴더의 사본은 재검 폴더로 옮깁니다. "
MESSAGES = {
    SETTINGS: "프로젝트 설정을 읽을 수 없습니다. " + RESTORE + "관리자가 백업에서 프로젝트 설정을 복원해야 합니다.",
    START: "서버가 이 프로젝트를 시작하지 못했습니다. " + RESTORE
           + "관리자가 서버 로그에서 원인을 확인하고 백업에서 프로젝트를 복원해야 합니다.",
    INSPECTIONS: "파일을 읽을 수 없는 검사가 {count}건 있습니다. 이 검사는 다시 시작하지 않으며 이 검사의 합격은 재검으로 표시합니다. "
                 "관리자가 백업에서 검사 파일을 복원해야 합니다.",
}
UNREADABLE = (sqlite3.Error, ValueError, TypeError, AttributeError, KeyError)
_PASSING = ("locked", "busy", "disk is full", "unable to open", "disk i/o", "readonly", "read-only")
_ROLE_KEYS = ("projectRoles", "projectOwner", "created_by", "accessMode", "teamDefaultRole")

_guard = threading.Lock()
_starts = {}        # project store -> dict(project=, at=, error=): its start raised
_since = {}         # project store -> when a request first found its settings unreadable
_inspections = {}   # project store -> {inspection: when its file was found unreadable}
_looked = {}        # that file -> its time and size when the follow-up loop read it last: it is read again when it changes
_failing = {}       # (project store, step of a loop) -> what it raised last (``logged``)
_roles = {}         # project store -> the settings that say who has which role, as they were read last
_marks = {}         # project store -> ``StoppedProject.noticeKey``


class StoppedProject(BaseModel):
    """``projectId`` and ``name`` are null for a reader of whom nobody can say now whether they work in the project.
    ``noticeKey``: the same for one project on every page of the first page's answer, so that it is told once. It is
    drawn at random when the project is first told of after a start of the service, and is made of nothing of it."""
    noticeKey: str
    projectId: str | None
    name: str | None
    since: str | None
    reason: Literal["project_settings_unreadable", "project_not_started", "inspections_unreadable"]
    message: str
    inspections: list[str]


def _now():
    return datetime.now(timezone.utc).isoformat()


def _key(project):
    return str(store.v2_dir(project))


def passing(exc):
    """A busy file or a disk that does not answer now: the next request can find it well. Anything else is damage."""
    return isinstance(exc, sqlite3.OperationalError) and any(word in str(exc).lower() for word in _PASSING)


# ---------------------------------------------------------------- the settings, as every request needs them first

def settings(project):
    """The settings of the project, or ``ApiV2Error(503, SETTINGS)`` when what is stored are none."""
    from .photo_pages import connection, metadata

    key = _key(project)
    try:
        with connection(project) as db:
            state, _ = metadata(db)
        if not isinstance(state, dict):
            raise ValueError("The settings of a project are an object")
    except UNREADABLE as exc:
        if passing(exc):
            raise
        with _guard:
            since = _since.setdefault(key, _now())
        pass_stops.settings_read(project)   # the log says it once
        raise ApiV2Error(503, SETTINGS, MESSAGES[SETTINGS], details=dict(since=since)) from exc
    with _guard:
        _since.pop(key, None)
        _roles[key] = {name: state[name] for name in _ROLE_KEYS if name in state}
    return state


def _role(project, actor):
    """``(known, role)``: what the settings said when they were read last. An administrator needs none."""
    from .access import role

    if not actor or actor["administrator"]:
        return True, "admin"
    with _guard:
        kept = _roles.get(_key(project))
    return kept is not None, role(kept, actor) if kept is not None else None


def notice(project, reason, actor):
    """``StoppedProject`` for this reader, or None: they have no role in the project."""
    key, (known, assigned) = _key(project), _role(project, actor)
    if known and not assigned:
        return None
    with _guard:
        runs = sorted(_inspections.get(key, {}).items(), key=lambda item: item[1]) if reason == INSPECTIONS else []
        mark = _marks.setdefault(key, secrets.token_hex(8))
        since = (_starts[key]["at"] if reason == START and key in _starts else runs[0][1] if runs else _since.get(key))
    return StoppedProject(noticeKey=mark, projectId=project.get("id") if known else None, name=_name(project) if known else None,
                          since=pass_stops.unread_since(project) or since, reason=reason,
                          message=MESSAGES[reason].format(count=len(runs)), inspections=[run for run, _ in runs])


def _name(project):
    return project.get("name") or Path(project["project_dir"]).name.rsplit("-", 1)[0]


def why(project):
    """``START`` or ``SETTINGS`` while the project answers nothing, else None."""
    with _guard:
        started = _starts.get(_key(project))
    try:
        settings(project)
    except ApiV2Error as exc:
        if exc.code == SETTINGS:
            return SETTINGS
        raise
    return START if started else None


def admitted(request, project, actor, open_routes):
    """For ``access.enforce``: the settings, or a refusal. None on one of the ``open_routes``, which answer with
    ``request.state.project_stopped``."""
    with _guard:
        started = _starts.get(_key(project))
    try:
        state, reason = settings(project), START if started else None
    except ApiV2Error as exc:
        if exc.code != SETTINGS:
            raise
        state, reason = None, SETTINGS
    if reason is None:
        return state
    stopped = notice(project, reason, actor)
    if stopped is None:
        raise ApiV2Error(404, "not_found", "프로젝트를 찾을 수 없습니다.")
    if request.scope["route"].name in open_routes:
        request.state.project_stopped = stopped
        return None
    raise ApiV2Error(503, reason, stopped.message, details=stopped.model_dump(exclude_none=True))


# ---------------------------------------------------------------- the start of one project

def forget(app):
    """A start of the service begins: nothing of an earlier one in this process counts."""
    root = Path(app.state.project_dir).resolve()
    with _guard:
        for known in (_starts, _since, _inspections, _roles, _marks):
            for key in [key for key in known if Path(key).resolve().is_relative_to(root)]:
                known.pop(key)
        for key in [key for key in _failing if Path(key[0]).resolve().is_relative_to(root)]:
            _failing.pop(key)
    pass_stops.forget(root)


def failed(directory, project, exc):
    """What the start of this project raised: it is in the log once, and no pass of the project stands from here on."""
    from . import live_copies

    directory = Path(directory)
    project = dict(project or dict(id=directory.name.rsplit("-", 1)[-1], task=None), project_dir=str(directory))
    key, said = _key(project), f"{type(exc).__name__}: {exc}"
    with _guard:
        before = _starts.get(key)
        _starts[key] = dict(project=project, at=before["at"] if before else _now(), error=said, listed=bool(before and before["listed"]))
    if not before or before["error"] != said:
        logging.getLogger(__name__).error("The project %s (%s) could not be started: every other project goes on",
                                          _name(project), project["id"], exc_info=exc)
    pass_stops.not_started(key)
    pass_stops.begun(key)
    pass_stops.settings_round(project, start=True)
    live_copies.starting(project)


def started(project):
    """The last step of a start is made (``inspection.start_project``). Only now a project whose start had raised counts as
    started: it answers again, its passes stand, and its files go back to the pass folder."""
    from . import live_copies

    key = _key(project)
    with _guard:
        entry = _starts.pop(key, None)
    pass_stops.started(key)
    pass_stops.begun(key)
    live_copies.begun(project, again=entry is not None)
    if entry:
        logging.getLogger(__name__).warning("The project %s (%s) is started now", _name(project), project["id"])


@contextmanager
def logged(directory, what):
    """One step of a loop that comes back every few moments, for one project (``directory``: its store). What it raises
    ends the step and no other; it is in the log once, and again when it is another failure or the step had worked."""
    try:
        yield
    except Exception as exc:
        say(directory, what, exc)
    else:
        works(directory, what)


def works(directory, what):
    with _guard:
        _failing.pop((str(directory), what), None)


def say(directory, what, exc):
    """``logged`` for a step that does more than end when it raises (and ``works`` when it does not)."""
    key, said = (str(directory), what), f"{type(exc).__name__}: {exc}"
    with _guard:
        before, _failing[key] = _failing.get(key), said
    if before != said:
        logging.getLogger(__name__).error("%s (%s)", what, Path(directory).parent.name.rsplit("-", 1)[-1], exc_info=exc)


def held(directory):
    """The project of this folder when its start raised, else None."""
    with _guard:
        entry = _starts.get(str(Path(directory) / "v2"))
    return entry and entry["project"]


def unlisted(project):
    """Once for a project whose start raised: its pass files that only the receipts of its inspections know are still to
    be put into the list (``live_copies.list_receipts``), which an ordinary start does with the settings."""
    with _guard:
        entry = _starts.get(_key(project))
        if not entry or entry["listed"]:
            return False
        entry["listed"] = True
        return True


def start_again(app, directory):
    """In each round of the follow-up loop, for a project whose start raised. Returns whether it is started now. Until the
    last step is made it counts as not started, whatever the steps before it compared."""
    from . import carried, inspection

    from backend.api.routes_project import _load_project_unfenced

    key = str(Path(directory) / "v2")
    with _guard:
        if _starts[key].get("again"):
            return False   # the comparison of this start still goes on in its own thread
    try:
        settings(_load_project_unfenced(Path(directory)))
    except Exception:   # nothing changed: the log has it from the start
        return False
    with _guard:
        _starts[key]["again"] = True   # ``failed`` writes a new entry
    carried.begin_again(held(directory))
    inspection.start_project(app, Path(directory))
    return held(directory) is None


# ---------------------------------------------------------------- one inspection whose file cannot be opened

def inspection_unreadable(project, run, exc):
    with _guard:
        runs = _inspections.setdefault(_key(project), {})
        new = run not in runs
        runs.setdefault(run, _now())
    if new:
        logging.getLogger(__name__).error("The file of inspection %s cannot be read: every other one goes on", run, exc_info=exc)


def unreadable_inspections(project):
    with _guard:
        return dict(_inspections.get(_key(project), {}))


def inspections_again(app, project):
    """In each round of the follow-up loop: an inspection whose file can be read again is compared with the ledger and
    resumes like at a start, and its pass files go back when their passes stand."""
    from . import carried, inspection, live_copies

    back = []
    for run in unreadable_inspections(project):
        root = inspection.home(project) / run
        try:
            if root.is_dir():
                file = (root / "run.sqlite").stat()
                if _looked.get(str(root)) == (now := (file.st_mtime_ns, file.st_size, file.st_ino)):
                    continue
                _looked[str(root)] = now
                with closing(sqlite3.connect((root / "run.sqlite").resolve().as_uri() + "?mode=ro", uri=True)) as db:
                    json.loads(db.execute("select spec from run").fetchone()[0])
                    if db.execute("pragma quick_check(1)").fetchone()[0] != "ok":
                        continue
        except (OSError, *UNREADABLE):
            continue
        back.append(run)
    if back:
        with _guard:
            runs = _inspections.get(_key(project), {})
            for run in back:
                runs.pop(run, None)
                _looked.pop(str(inspection.home(project) / run), None)
        for run in back:
            carried.ask_again(store.v2_dir(project), run)
        live_copies.starting(project)
        inspection.resume_inspections(app, inspection.project_request(app, project), project)


# ---------------------------------------------------------------- the first page

def listed(request, seen):
    """The notices of the first page: every project that a list leaves out, and those of ``seen`` with an inspection that
    cannot be read. A project whose start raised is on every page of the answer, also on one that ends before its place in
    the list: its settings are read here, so that each page gives the same reason and knows the same readers."""
    actor = getattr(request.state, "team_actor", None)
    out = {_key(project): (project, SETTINGS) for project in getattr(request.state, "left_out", ())}
    root = str(Path(request.app.state.project_dir).resolve())
    with _guard:
        held = {key: entry["project"] for key, entry in _starts.items() if str(Path(key).resolve().parent.parent) == root}
    for key, project in held.items():
        if key not in out:
            try:
                out[key] = (project, why(project) or START)
            except UNREADABLE:   # its file is busy
                out[key] = (project, START)
    for project in seen:
        if unreadable_inspections(project):
            out.setdefault(_key(project), (project, INSPECTIONS))
    return [found for project, reason in out.values() if (found := notice(project, reason, actor))]
