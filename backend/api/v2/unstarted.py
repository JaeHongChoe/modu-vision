"""One project the server cannot start or cannot read, beside all the others that go on.

Kept here, for this process only: a project that is not started (its start raised, its comparison fails, or its decision
ledger cannot be read), a project whose settings cannot be read, and the inspections of a project whose file cannot be read.
The first two give no pass (``pass_stops.settings_read``), so the pass files leave the pass folder and the receivers of
notices are told, as for settings that are lost. A request of such a project is refused with the sentence that says who has
to do what; ``operations-status`` and the first page answer with it. The follow-up loop starts the project as soon as it can
be read again: no restart is needed.

Three kinds of failure of a file are told apart. ``passing``: it is well and somebody uses it now, which is waited for as
long as it lasts. ``closed``: it is there and does not open; the loop waits one round (``ROUNDS``). Anything else is damage
and counts at once."""
from __future__ import annotations

import errno
import itertools
import json
import logging
import os
import secrets
import sqlite3
import stat
import threading
import time
from contextlib import closing, contextmanager, suppress
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from . import at_rest, record_wait, shared_cards
from . import pass_stops, store
from .errors import ApiV2Error, record_in_use

SETTINGS, START, INSPECTIONS = "project_settings_unreadable", "project_not_started", "inspections_unreadable"
SUMMARY = "project_summary_unavailable"   # the first page could not read it now: nothing is said of its records
FILE = "record_file_unreadable"
RESTORE = "합격은 모두 재검으로 표시하고 합격 폴더의 사본은 재검 폴더로 옮깁니다. "
MESSAGES = {
    SETTINGS: "프로젝트 설정을 읽을 수 없습니다. " + RESTORE + "관리자가 백업에서 프로젝트 설정을 복원해야 합니다.",
    START: "서버가 이 프로젝트를 시작하지 못했습니다. " + RESTORE
           + "관리자가 서버 로그에서 원인을 확인하고 백업에서 프로젝트를 복원해야 합니다.",
    INSPECTIONS: "파일을 읽을 수 없는 검사가 {count}건 있습니다. 파일을 다시 읽을 수 있을 때까지 이 검사의 합격은 재검으로 표시합니다. "
                 "진행 중이던 검사는 그때 자동으로 이어지며, 중지 사유가 표시된 실시간 검사만 다시 시작하십시오. 관리자가 파일의 "
                 "권한을 확인하거나 백업에서 검사 파일을 복원해야 합니다.",
    SUMMARY: "이 프로젝트의 요약을 지금 읽을 수 없습니다. 잠시 후 자동으로 다시 시도합니다. 계속되면 관리자가 서버 로그에서 "
             "원인을 확인하십시오.",
}
# In the place of ``MESSAGES[START]`` while the decision ledger cannot be read. The address of the receivers, and what they
# were told, are tables of that very file: no correction can be sent before it is back, and a person has to know that.
LEDGER = ("판정 기록 파일을 읽을 수 없어 이 프로젝트의 판정을 중지했습니다. " + RESTORE
          + "사본은 검사에 남은 기록으로 찾으므로 합격 폴더를 직접 확인하십시오. 통보 주소도 같은 파일에 있어 이미 통보한 합격을 "
          "재검으로 정정하는 통보를 보내지 못합니다. 파일을 복원할 때까지 통보받은 곳에는 이전 합격이 그대로 남으니 담당자가 "
          "라인에 직접 알려야 합니다. 관리자가 백업에서 프로젝트를 복원해야 합니다.")
# An inspection that cannot store what it judges now (``wait``). By what SQLite says of it: "locked" and "busy", or a full disk.
WAITS = dict(
    locked="다른 프로그램이 검사 파일을 사용하고 있어 결과를 저장하지 못합니다. 남은 사진은 판정하지 않고 기다리며, 저장할 수 있게 되면 "
           "자동으로 이어서 처리합니다. 계속되면 관리자가 서버에서 이 파일을 사용하는 프로그램을 확인하십시오.",
    full="서버의 저장 공간이 부족하여 검사 결과를 저장하지 못합니다. 남은 사진은 판정하지 않고 기다리며, 저장할 수 있게 되면 "
         "자동으로 이어서 처리합니다. 관리자가 서버의 저장 공간을 확보해야 합니다.")
# And a live inspection, which stops at an error and says why until a person starts it again (``watch_error``).
STOPPED = ("다른 프로그램이 검사 파일을 사용하고 있거나 서버의 저장 공간이 부족하여 검사 결과를 저장하지 못했습니다. 서버의 저장 공간과 "
           "이 파일을 사용하는 프로그램을 확인하십시오.")
UNREADABLE = (sqlite3.Error, ValueError, TypeError, AttributeError, KeyError)
_CLOSED = ("unable to open", "disk i/o", "readonly", "read-only")   # it is there and does not open (rights, a folder in its place)
ROUNDS = 2                # in how many rounds of the loop in a row a file did not open before it counts as unreadable
BUSY_SECONDS = 10         # so long at most a pass stands that cannot be asked, because somebody writes its inspection
BUSY_LOOKS = 3            # and not before so many looks in a row met a writer
LOOK_APART = 1            # seconds: looks that are closer together are one
BUSY_FORGOTTEN = 600      # after so many seconds without a look nobody asks about the photo any more (``forget_photos``)
ROOM_BYTES = 1 << 20      # what has to fit beside an inspection file before a full disk counts as over (``require_room``)
CORRECTION_SECONDS = 60   # how long a project whose ledger is back waits at most for the corrections of its told passes
SAY_AGAIN_SECONDS = 600    # after this a wait that goes on is in the log again, then after twice as long, and so on
CHECK_SECONDS = 60        # not oftener than this is a whole ledger read for damage (``look_at_ledger``)
_ROLE_KEYS = ("projectRoles", "projectOwner", "created_by", "accessMode", "teamDefaultRole", "stateRevision")

_guard = threading.Lock()
_starts = {}        # project store -> dict(project=, at=, error=): its start raised
_since = {}         # project store -> when a request first found its settings unreadable
_inspections = {}   # project store -> {inspection: when its file was found unreadable}
_looked = {}        # that file -> its time and size when the follow-up loop read it last: it is read again when it changes
_waiting = {}       # project store -> {inspection: [since when its file does not open, in how many rounds]}
_busy = {}          # project store -> {(inspection, photo): ``Met``}
_looks = itertools.count(1)
_unwritten = {}     # project store -> {inspection: dict(since=, reason=, say=, pause=): it cannot store what it judges (``wait``)}
_nameless = {}      # project store -> in how many rounds its ``project.json`` could not be read (``project_of``)
_ledgers = {}       # project store -> dict(rounds=, stamp=): its decision ledger cannot be read
_suspects = {}      # project store -> when its whole ledger is read next, because something in the project met damage
_checked = {}       # project store -> when that was allowed again after the last time
_corrected = {}     # project store -> until when its start waits for the corrections of the passes that were told
_summary_faults = {}
_resume = {}        # project store -> inspections whose start failed without evidence of damage
_omitted = {}       # project store -> inspections the list could not summarize
_failing = {}       # (project store, step of a loop) -> what it raised last (``logged``)
_roles = {}         # project store -> the settings that say who has which role, as they were read last
_read = {}          # project store -> the state of the catalogue (``catalogue_state``) in which they were read
_marks = {}         # project store -> ``StoppedProject.noticeKey``


class StoppedProject(BaseModel):
    """``projectId`` and ``name`` are null for a reader of whom nobody can say now whether they work in the project.
    ``noticeKey``: the same for one project on every page of the first page's answer, so that it is told once. It is
    drawn at random when the project is first told of after a start of the service, and is made of nothing of it."""
    noticeKey: str
    projectId: str | None
    name: str | None
    since: str | None
    reason: Literal["project_settings_unreadable", "project_not_started", "inspections_unreadable",
                    "project_summary_unavailable"]
    message: str
    inspections: list[str]


class InspectionWaits(BaseModel):
    """An inspection cannot store what it judges now: another program has its file (``locked``) or the disk is ``full``."""
    since: str
    reason: Literal["locked", "full"]
    message: str


class WaitingInspections(InspectionWaits):
    """All that wait for the same reason, since the first of them began to."""
    inspections: list[str]


def _now():
    return datetime.now(timezone.utc).isoformat()


def _key(project):
    return store.v2_key(project)


def passing(exc):
    """A busy file or a full disk: the next request can find it well."""
    return record_wait.busy(exc) or isinstance(exc, sqlite3.OperationalError) and "disk is full" in str(exc).lower()


def closed(exc):
    """The file is there and does not open."""
    return isinstance(exc, sqlite3.OperationalError) and any(word in str(exc).lower() for word in _CLOSED)


def damage(exc):
    """What SQLite says of a file it cannot read. (A constraint, a missing table and the like are faults of a statement.)"""
    return type(exc) is sqlite3.DatabaseError or closed(exc)


# ---------------------------------------------------------------- the settings, as every request needs them first

SETTLED = 2 * 10**9   # so long (ns) after its last change the state of a file names one content


def catalogue_state(project):
    """What tells one content of the project's catalogue from another, asked before it is read. None: it changed just now, or is not there."""
    at, found = time.time_ns(), at_rest.store_mark(_key(project) + "/catalog.sqlite")
    return found if found and at_rest.settled(found, at, SETTLED) else None


def roles(project):
    """The settings that ``access.role`` asks: what was read of them last while the catalogue has not changed, else ``settings``. A
    list over all projects asks this of each and opens none of them for it."""
    key, now = _key(project), catalogue_state(project)
    with _guard:
        kept = _roles.get(key) if now and _read.get(key) == now else None
    if kept is not None:
        shared_cards.settings_read(key, kept)
        return kept
    # A concurrent reader may finish an earlier reading after ours. Return the settings of this read.
    state = settings(project)
    return {name: state[name] for name in _ROLE_KEYS if name in state}


def settings(project):
    """The settings of the project, or ``ApiV2Error(503, SETTINGS)`` when what is stored are none."""
    from .photo_pages import connection, metadata

    key, seen = _key(project), catalogue_state(project)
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
        _roles[key], _read[key] = {name: state[name] for name in _ROLE_KEYS if name in state}, seen
    return state


def _role(project, actor):
    """``(known, role)``: the role when the notice is written. An administrator needs none."""
    from .access import role

    if not actor or actor["administrator"]:
        return True, "admin"
    try:
        state = settings(project)
        assigned = role(state, actor)
        if assigned:
            shared_cards.named(project, actor, state)
        return True, assigned
    except (ApiV2Error, *UNREADABLE):
        # Never identify a stopped project by the role a reader used to have.
        return False, None


def notice(project, reason, actor, unread=()):
    """``StoppedProject`` for this reader, or None: they have no role in the project. ``unread``: ``(inspection, since)`` of those
    that the last comparison could not read (``record_recovery.unread``), beside the ones whose file is found damaged now."""
    key, (known, assigned) = _key(project), _role(project, actor)
    if known and not assigned:
        return None
    with _guard:
        if reason == START and _starts.get(key, {}).get("busy"):
            reason = SUMMARY   # a retry, never advice to restore a healthy file
        runs = sorted({**dict(unread), **_inspections.get(key, {})}.items(), key=lambda item: item[1]) if reason == INSPECTIONS else []
        mark = _marks.setdefault(key, secrets.token_hex(8))
        since = (_starts[key]["at"] if reason == START and key in _starts else runs[0][1] if runs else _since.get(key))
    return StoppedProject(noticeKey=mark, projectId=project.get("id") if known else None, name=_name(project) if known else None,
                          since=pass_stops.unread_since(project) or since, reason=reason,
                          message=LEDGER if reason == START and ledger_lost(project) else MESSAGES[reason].format(count=len(runs)),
                          inspections=[run for run, _ in runs])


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


def removal_read(request):
    """Only the assistant's catalogue preview needs these reads to reach the
    removal card. Never use a request header as authority for this exception."""
    from . import approval_revision
    return (approval_revision.removal_preview()
            and request.scope["route"].name in ("get_project", "list_photos"))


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
    if reason == START and started.get("busy"):
        raise record_in_use()
    # Only whole-project removal can proceed without this ledger. Return the real
    # settings so access.enforce still checks the caller's role on both routes.
    route = request.scope["route"].name
    from . import carried
    if (reason == START and (ledger_lost(project) or carried.comparison_failed(project))
            and (removal_read(request) or route == "delete_project" or route == "removal_holds" and "run" not in request.query_params
                 and request.query_params.get("includeProject", "").lower() == "true")):
        return state
    if route in open_routes:
        request.state.project_stopped = stopped
        return None
    raise ApiV2Error(503, reason, stopped.message, details=stopped.model_dump(exclude_none=True))


# ---------------------------------------------------------------- the start of one project

def forget(app):
    """A start of the service begins: nothing of an earlier one in this process counts."""
    root = Path(app.state.project_dir).resolve()
    with _guard:
        for known in (_resume, _omitted, _summary_faults, _starts, _since, _inspections, _waiting, _busy, _unwritten, _nameless,
                      _ledgers, _suspects, _checked, _corrected, _roles, _read, _marks):
            for key in [key for key in known if Path(key).resolve().is_relative_to(root)]:
                known.pop(key)
        for key in [key for key in _failing if Path(key[0]).resolve().is_relative_to(root)]:
            _failing.pop(key)
    pass_stops.forget(root)


def failed(directory, project, exc):
    """What the start of this project raised: it is in the log once, and no pass of the project stands from here on."""
    from . import ledger_mark, live_copies

    directory = Path(directory)
    project = dict(project or dict(id=directory.name.rsplit("-", 1)[-1], task=None), project_dir=str(directory))
    key, said = _key(project), f"{type(exc).__name__}: {exc}"
    with _guard:
        if isinstance(exc, ledger_mark.EmptyLedger):
            _ledgers.setdefault(key, dict(rounds=ROUNDS, stamp=None, damaged=True))
        before = _starts.get(key)
        _starts[key] = dict(project=project, at=before["at"] if before else _now(), error=said,
                            busy=record_wait.busy(exc), listed=bool(before and before["listed"]))
    if not before or before["error"] != said:
        logging.getLogger(__name__).error("The project %s (%s) could not be started: every other project goes on",
                                          _name(project), project["id"], exc_info=exc)
    suspect(key, exc)
    pass_stops.not_started(key)
    pass_stops.begun(key)
    pass_stops.settings_round(project, start=True)
    live_copies.starting(project)


def project_of(directory):
    """For the follow-up loop: the project of this folder as its ``project.json`` says it. From the second round in a row in
    which that cannot be read the project counts as not started, as at a start (``failed``)."""
    key = str(directory / "v2")
    try:
        kept = json.loads((directory / "project.json").read_text(encoding="utf-8"))
        project = dict(id=kept["id"], task=kept["task"], project_dir=str(directory))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        with _guard:
            rounds = _nameless[key] = _nameless.get(key, 0) + 1
        if rounds >= ROUNDS:
            failed(directory, None, exc)
        raise
    with _guard:
        _nameless.pop(key, None)
    return project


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


# Only recurring work with a matching success signal belongs here. Log labels can contain
# file names and identifiers. Never return them, or the text of the exception, to the page.
_STEPS = {
    "Alert mail ledger unavailable": "메일 통보 기록",
    "Drift watch unavailable": "운영 변화 감지",
    "Decision index not filled": "이전 결정 기록 정리",
    "Drift evidence unavailable": "운영 변화 집계",
    "Decision delivery ledger unavailable": "판정 통보 기록",
    "Inspection input status unavailable": "검사 입력 확인",
    "Decision follow-up failed": "판정 후속 처리",
    "What the receiver holds could not be compared with the records": "통보한 판정 대조",
    "The files of ended passes could not leave the pass folder first": "합격 사본 이동",
    "The inspections of the project cannot be resumed yet": "검사 재개",
}


class BackgroundFailure(BaseModel):
    step: str
    since: str
    cause: str


def _cause(exc):
    if record_wait.busy(exc):
        return "다른 작업이 기록 파일을 사용하고 있습니다."
    if getattr(exc, "errno", None) == errno.ENOSPC or passing(exc):
        return "서버의 저장 공간이 부족합니다."
    if (isinstance(exc, PermissionError) or getattr(exc, "errno", None) == errno.EROFS
            or isinstance(exc, sqlite3.Error) and any(word in str(exc).lower() for word in ("readonly", "read-only"))):
        return "기록 파일에 쓸 수 없습니다. 파일 권한을 확인하십시오."
    if isinstance(exc, (OSError, sqlite3.Error)):
        return "기록 파일을 읽거나 저장할 수 없습니다."
    if isinstance(exc, (ValueError, TypeError, KeyError)):
        return "저장된 기록을 해석할 수 없습니다."
    return "작업을 마치지 못했습니다. 관리자가 서버 로그를 확인해야 합니다."


def background_failures(project):
    """The mail ledger itself may be unwritable. Read the running server's log state directly."""
    directory = _key(project)
    with _guard:
        return sorted((BackgroundFailure(step=_STEPS[what], since=since, cause=cause)
                       for (folder, what), (_, since, _, cause) in _failing.items()
                       if folder == directory and what in _STEPS), key=lambda item: (item.since, item.step))


@contextmanager
def logged(directory, what):
    """One step of a loop that comes back every few moments, for one project (``directory``: its store). What it raises
    ends the step and no other. Log changes immediately and an ongoing failure once a day."""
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
        now = time.monotonic()
        before, since, next_log, _ = _failing.get(key, (None, None, 0, None))
        tell = before != said or now >= next_log
        if tell:
            since = since or _now()
            _failing[key] = said, since, now + 86400, _cause(exc)
    record_wait.remember(directory, exc)
    suspect(key[0], exc)
    if tell:
        logging.getLogger(__name__).error("%s (%s), since %s", what, Path(directory).parent.name.rsplit("-", 1)[-1],
                                          since, exc_info=exc)


def step_failed(directory, what):
    """Did this step raise when it was made last?"""
    with _guard:
        return any((name, what) in _failing for name in {str(directory), str(Path(directory).resolve())})


def held(directory, *, include_busy=True):
    """The project of this folder when its start raised, else None."""
    with _guard:
        entry = _starts.get(str(Path(directory) / "v2"))
    return entry["project"] if entry and (include_busy or not entry.get("busy")) else None


def failing(directory):
    """Did a step of a loop raise for this project when it was made last? Only the step itself can take that back (``works``), so
    no loop rests on the project until then: the page of the operation would go on naming a fault that has ended."""
    with _guard:
        return any(key == str(directory) for key, _ in _failing)


def known(directory):
    """What only the memory of the service says of this project and no file of it (``at_rest.by_heart``). ``directory``: its
    ``v2`` folder."""
    key = str(directory)
    with _guard:
        started, ledger = _starts.get(key), _ledgers.get(key)
        return (started and (started["at"], bool(started.get("busy"))), _since.get(key), bool(ledger and ledger["rounds"] >= ROUNDS),
                *(tuple(sorted(kept.get(key, ()))) for kept in (_inspections, _waiting, _unwritten, _omitted)))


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
        if _starts[key].get("again") or key in _ledgers:
            return False   # the comparison of this start still goes on in its own thread, or there is no ledger to compare
    try:
        settings(_load_project_unfenced(Path(directory)))
        if not _told(Path(key)):
            return False
    except Exception:   # nothing changed: the log has it from the start
        return False
    with _guard:
        _starts[key]["again"] = True   # ``failed`` writes a new entry
    carried.begin_again(held(directory))
    inspection.start_project(app, Path(directory))
    return held(directory) is None


# ---------------------------------------------------------------- the decision ledger

def suspect(directory, exc):
    """Something in this project met damage and cannot say in which file: the loop reads the whole ledger once for it."""
    if isinstance(exc, sqlite3.Error) and damage(exc):
        shared_cards.damaged(Path(directory).parent)
        with _guard:
            _suspects.setdefault(str(directory), _checked.get(str(directory), 0))


def ledger_lost(project):
    """The decision ledger of the project cannot be read, and the project is not started for it."""
    with _guard:
        return _ledgers.get(_key(project), {}).get("rounds", 0) >= ROUNDS


def look_at_ledger(directory):
    """In each round of the follow-up loop: can the decision ledger of this project (``directory``: its store) be opened,
    and read as a whole where something met damage (``suspect``)? A project whose ledger cannot is not started, whatever it
    was doing, and starts again as soon as it can. A ledger that is not there is another case: it is made again
    (``decision_records.exchanged``)."""
    from . import decision_records, ledger_mark

    key, file = str(directory), directory / decision_records.FILE
    if not os.path.lexists(file):
        with _guard:
            _ledgers.pop(key, None)
        if (directory / ledger_mark.FILE).is_file():
            from . import carried
            carried.ledger_exchanged(directory)
        return
    with _guard:
        kept, at = _ledgers.get(key), _suspects.get(key)
    stamp = _stamp(file)
    if kept and kept["stamp"] == stamp and kept["damaged"]:
        return   # the very bytes that were found damaged
    whole, began = kept is not None or at is not None and time.monotonic() >= at, time.monotonic()
    try:
        if not os.path.isfile(file):
            raise sqlite3.OperationalError("unable to open database file")
        if not (os.access(file, os.R_OK | os.W_OK) and os.access(directory, os.W_OK | os.X_OK)):
            raise sqlite3.OperationalError("attempt to write a readonly database")
        with closing(sqlite3.connect(file.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            table = db.execute("select 1 from sqlite_master where type='table' limit 1").fetchone()
            ledger_mark.require_tables(directory, table)
            if whole and (found := db.execute("pragma quick_check(1)").fetchone()[0]) != "ok":
                raise sqlite3.DatabaseError(found)
    except sqlite3.Error as exc:
        if passing(exc):
            return
        damaged = not closed(exc)
        with _guard:
            _suspects.pop(key, None)
            found = _ledgers[key] = dict(rounds=ROUNDS if damaged else (kept or {}).get("rounds", 0) + 1, stamp=stamp, damaged=damaged)
        shared_cards.damaged(directory.parent)
        if found["rounds"] >= ROUNDS and not held(directory.parent):
            try:
                from backend.api.routes_project import _load_project_unfenced

                project = _load_project_unfenced(directory.parent)
            except Exception:   # it is named by its folder then
                project = None
            failed(directory.parent, project, exc)
        return
    with _guard:
        if whole:
            _suspects.pop(key, None)
            _checked[key] = time.monotonic() + max(CHECK_SECONDS, 20 * (time.monotonic() - began))
        if _ledgers.pop(key, {}).get("rounds", 0) >= ROUNDS:
            _corrected[key] = time.monotonic() + CORRECTION_SECONDS


def _stamp(file):
    """The ledger and what belongs to it, as they lie there. (A change of the rights changes only the time of the entry.)"""
    return at_rest.store_mark(file), at_rest.mark(f"{file}-journal")


def _told(directory):
    """The ledger is back, and with it the address of the receivers: the corrections that could not be sent leave before the
    project gives a pass again. Not for longer than ``CORRECTION_SECONDS``, whatever the receiver answers."""
    from . import notice_follow

    with _guard:
        until = _corrected.get(str(directory))
    if until and time.monotonic() < until and not notice_follow.corrected(directory):
        return False
    with _guard:
        _corrected.pop(str(directory), None)
    return True


# ---------------------------------------------------------------- one inspection whose file cannot be read

def retry_resume(project, run):
    with _guard:
        _resume.setdefault(_key(project), set()).add(run)


def omitted(project, run):
    with _guard:
        _omitted.setdefault(_key(project), set()).add(run)


def omitted_count(project):
    with _guard:
        return len(_omitted.get(_key(project), ()))


def summary_read(project, run):
    if _summary_faults or _omitted:
        with _guard:
            key = _key(project)
            _summary_faults.get(key, {}).pop(run, None)
            _omitted.get(key, set()).discard(run)


def _readable_rows(db):
    """The same check before naming damage and before withdrawing the notice.
    Only read all the rows after a fault. Unprocessed photos have no result."""
    row = db.execute("select spec from run").fetchone()
    if not row or not isinstance(json.loads(row[0]), dict):
        return False
    for table, column in (("photos", "result"), ("evidence", "details"),
                          ("status_items", "bucket"), ("status_counts", "bucket")):
        if column not in {row[1] for row in db.execute(f"pragma table_info({table})")}:
            continue  # Older inspections do not have every table.
        query = f"select 1 from {table} where {column} is not null and not json_valid({column}) limit 1"
        if db.execute(query).fetchone():
            return False
    return True


def _broken_rows(project, run):
    """A failure in the calculation says nothing about the file. Check the stored data itself."""
    path = store.v2_dir(project) / "inspections" / run / "run.sqlite"
    try:
        if path.is_symlink() or path.parent.is_symlink() or not path.is_file():
            return False
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0)) as db:
            return not _readable_rows(db)
    except (ValueError, TypeError, RecursionError):
        return True
    except (OSError, sqlite3.Error) as exc:
        return damage(exc)


def inspection_unreadable(project, run, exc):
    """Somebody could not read the file of this inspection. One that is there and does not open (``closed``) is waited for
    one round of the loop (``inspections_again``); a damaged one is unreadable at once."""
    if not damage(exc) and not _broken_rows(project, run):
        now, reason = time.monotonic(), (type(exc), str(exc))
        with _guard:
            faults = _summary_faults.setdefault(_key(project), {})
            previous, due, pause = faults.get(run, (None, 0, 0))
            if previous == reason and now < due:
                return False
            pause = SAY_AGAIN_SECONDS if previous != reason else pause * 2
            faults[run] = reason, now + pause, pause
        logging.getLogger(__name__).error("Cannot calculate the status of inspection %s: %s", run, exc, exc_info=exc)
        return False
    if closed(exc):
        with _guard:
            if run not in _inspections.get(_key(project), {}):
                _waiting.setdefault(_key(project), {}).setdefault(run, [_now(), 0, exc])
        return True
    _unreadable(project, run, exc, _now())
    return True


def _unreadable(project, run, exc, since):
    with _guard:
        _waiting.get(_key(project), {}).pop(run, None)
        _omitted.get(_key(project), set()).discard(run)
        runs = _inspections.setdefault(_key(project), {})
        new = run not in runs
        runs.setdefault(run, since)
    if new:
        from . import live_copies
        live_copies.starting(project)
        logging.getLogger(__name__).error("The file of inspection %s cannot be read: every other one goes on", run, exc_info=exc)


def unreadable(project, run):
    with _guard:
        return run in _inspections.get(_key(project), {})


def unreadable_inspections(project):
    with _guard:
        return dict(_inspections.get(_key(project), {}))


def waited_for(project, run):
    """The file of this inspection does not open, and the round it is waited for is not over: nothing is concluded yet."""
    with _guard:
        return run in _waiting.get(_key(project), {})


class Met(list):
    """What is known of a photo whose inspection somebody was writing: when the first of the looks in a row was, how many
    they were, when the last was. ``look``: the number of the newest of all looks that met a writer (``look``), and
    ``answered``: when the file was first read after that one. ``over``: the pass ended at the limit."""
    answered, look, over = None, 0, False


def look():
    """The number of a look at a file, taken before it is opened. Of two looks the one with the higher number began later:
    a clock can give both the same time."""
    return next(_looks)


def busy(project, run, pid):
    """Somebody writes the file of this inspection at this moment (``record_wait.busy``: a lock that a later try can outlast,
    never a file that is lost, damaged or does not open), so that the pass of this photo cannot be compared with it. True:
    that says nothing about the pass, and it is asked again. False: ``BUSY_LOOKS`` looks at this photo in a row met a writer,
    the first of them ``BUSY_SECONDS`` ago or longer, and a pass that nobody can confirm for so long is a re-check. Looks
    that are closer together than ``LOOK_APART`` can have met the same write and count as one. Two that lie far apart met
    two writers, whatever was between them."""
    now = time.monotonic()
    with _guard:
        kept = _busy.setdefault(_key(project), {}).setdefault((run, pid), Met([now, 0, None]))
        kept.look, kept.answered = look(), None
        if kept[2] is None or now - kept[2] >= LOOK_APART:
            kept[1], kept[2] = kept[1] + 1, now
        kept.over = kept.over or kept[1] >= BUSY_LOOKS and now - kept[0] >= BUSY_SECONDS
        return not kept.over


def busy_photos(project):
    """The identifiers of the photos whose last look met a writer. They are looked at again in every round of the loop, also after
    the limit: the copy and the receivers are asked about one after the other, and each has to see that the pass ended and when
    the file is free again."""
    with _guard:
        return [f"{run}-{pid}" for run, pid in _busy.get(_key(project), {})]


def forget_photos(project):
    """After a round looked at them: the photos whose record is gone or says no pass any more, and those that no look has met
    for ``BUSY_FORGOTTEN`` seconds, because neither a copy nor a receiver holds their pass."""
    from . import decision_records, stored_values

    key, now = _key(project), time.monotonic()
    with _guard:
        known = {f"{run}-{pid}": (run, pid) for run, pid in _busy.get(key, {})}
    if not known:
        return
    with decision_records.connection(store.v2_dir(project)) as db:
        passes = {identifier for identifier, verdict in db.execute(
            """select id,case when json_valid(body) then json_extract(body,'$.verdict') end from mes.decisions
               where id in (select value from json_each(?))""", (json.dumps(list(known)),)) if verdict in stored_values.PASS}
    with _guard:
        kept = _busy.get(key, {})
        for identifier, photo in known.items():
            if photo in kept and (identifier not in passes or now - kept[photo][2] >= BUSY_FORGOTTEN):
                kept.pop(photo)


def removed(project):
    """The project is deleted: nobody looks at its photos any more."""
    with _guard:
        _busy.pop(_key(project), None)


def file_answered(project, run, number):
    """The file of this inspection was read by the look with this ``number`` (``look``). It says nothing of a writer that a
    later look met, however late it is told."""
    now = time.monotonic()
    with _guard:
        for (one, _), kept in _busy.get(_key(project), {}).items():
            if one == run and number > kept.look and kept.answered is None:
                kept.answered = now


def _free(kept):
    """Whether nobody waits for this file any more. A pass that ended because its file was busy comes back only after the file
    answered for ``BUSY_SECONDS`` without a look that met a writer: a file that is written again and again takes a pass back once
    and gives it once, however often it is free in between."""
    return kept.answered is not None and (not kept.over or time.monotonic() - kept.answered >= BUSY_SECONDS)


def not_busy(project, run, pid):
    """The photo could be asked. If its file is free (``_free``), the next writer is another one."""
    with _guard:
        known = _busy.get(_key(project), {})
        if (kept := known.get((run, pid))) is not None and _free(kept):
            known.pop((run, pid))


def unsteady(project, run, pid):
    """The pass of this photo ended because its file was busy, and the file does not answer for long enough yet."""
    with _guard:
        kept = _busy.get(_key(project), {}).get((run, pid))
        return kept is not None and kept.over and not _free(kept)


def inspection_gone(project, run):
    """The inspection is deleted: there is no file to wait for any more."""
    with _guard:
        known = _busy.get(_key(project), {})
        for photo in [photo for photo in known if photo[0] == run]:
            known.pop(photo)


def no_pass(project, run, pid):
    """The photo is no pass any more, whatever its file says: nobody waits for that."""
    with _guard:
        _busy.get(_key(project), {}).pop((run, pid), None)


def wait(project, run, exc):
    """The worker of this inspection could not store what it judged: the file is busy or the disk is full (``passing``). It
    tries again every few seconds, however long that lasts. The inspection says so meanwhile (``waits``), and the log has
    it once, then after ``SAY_AGAIN_SECONDS`` and each time after twice as long."""
    now, reason = time.monotonic(), "full" if "full" in str(exc).lower() else "locked"
    with _guard:
        kept = _unwritten.setdefault(_key(project), {}).setdefault(run, dict(since=_now(), reason=None, say=now, pause=SAY_AGAIN_SECONDS))
        new, kept["reason"] = kept["reason"] != reason, reason
        again = not new and now >= kept["say"]
        if new or again:
            kept["pause"] = SAY_AGAIN_SECONDS if new else 2 * kept["pause"]
            kept["say"] = now + kept["pause"]
    if new:
        logging.getLogger(__name__).error("The inspection %s cannot store its results now and waits", run, exc_info=exc)
    elif again:
        logging.getLogger(__name__).error("The inspection %s still cannot store its results, since %s: %s", run, kept["since"], exc)


def waited(project, run):
    """It waits no longer: its worker ended, or stored something (``stored``)."""
    with _guard:
        return _unwritten.get(_key(project), {}).pop(run, None)


def stored(project, run):
    if kept := waited(project, run):
        logging.getLogger(__name__).warning("The inspection %s can store its results again. It had waited since %s", run, kept["since"])


def waits(project, run=None):
    """``{inspection: dict(since, reason, message)}`` of those that cannot store their results now, or the one of ``run``."""
    with _guard:
        found = {name: dict(since=kept["since"], reason=kept["reason"], message=WAITS[kept["reason"]])
                 for name, kept in _unwritten.get(_key(project), {}).items()}
    return found if run is None else found.get(run)


def waiting(project):
    """``WaitingInspections`` of the project, for its operation status."""
    found = {}
    for run, kept in sorted(waits(project).items(), key=lambda item: item[1]["since"]):
        found.setdefault(kept["reason"], dict(kept, inspections=[]))["inspections"].append(run)
    return list(found.values())


def require_room(root):
    """Before the model judges a photo again for an inspection that waits: does the folder take a file as large as what is
    stored for one? SQLite's words, whatever says no."""
    probe = root / ".room"
    try:
        with probe.open("wb") as file:
            file.write(bytes(ROOM_BYTES))
            file.flush()
            os.fsync(file.fileno())
    except OSError as exc:
        if exc.errno in (errno.ENOSPC, errno.EDQUOT):
            raise sqlite3.OperationalError("database or disk is full") from exc
    finally:
        with suppress(OSError):
            probe.unlink(missing_ok=True)


def does_not_open(root):
    """Why the file of this inspection does not open, asked without opening it, or None. One that is not there is lost,
    which is another case (``record_recovery.UNAVAILABLE``)."""
    try:
        mode = (root / "run.sqlite").lstat().st_mode
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError as exc:
        return sqlite3.OperationalError(f"unable to open database file ({type(exc).__name__})")
    if stat.S_ISLNK(mode) or stat.S_ISREG(mode) and os.access(root / "run.sqlite", os.R_OK):
        return None
    return sqlite3.OperationalError("unable to open database file")


def shut(root, exc):
    """Why the worker of this inspection ended with ``exc``, when that is only a file that does not open or takes no writes
    now, or None. An error of the drive while it writes is no such thing: the file opens, and an inspection that went on
    would meet it in every round, together with the comparison of the whole project."""
    if passing(exc) or closed(exc) and "disk i/o" not in str(exc).lower():
        return exc
    return does_not_open(root)


def file_error(exc):
    """The answer of a request that met a file which is damaged or does not open (``errors.install_error_handlers``)."""
    return ApiV2Error(503, FILE, "기록 파일을 읽을 수 없습니다. 관리자가 파일의 권한을 확인하거나 백업에서 복원해야 합니다.")


def require_opening(root):
    """An inspection whose file is there and does not open is not one that does not exist."""
    if exc := does_not_open(root):
        raise file_error(exc) from exc


def inspections_again(app, project):
    """In each round of the follow-up loop. An inspection whose file does not open is waited for once, and counts as
    unreadable from the second round on: its pass files leave the pass folder. One whose file can be read again is compared
    with the ledger and resumes like at a start, and its pass files go back when their passes stand. Its worker needs the
    whole record of the project, as ``inspection.start_project`` loads it: while that cannot be loaded the inspection waits."""
    from backend.api.routes_project import _load_project_unfenced

    from . import carried, inspection, live_copies

    key, home, back, whole = _key(project), inspection.home(project), [], None
    met = {root.name: exc for root in (home.glob("[!.]*") if home.is_dir() and not home.is_symlink() else ())
           if not root.is_symlink() and (exc := does_not_open(root))}
    with _guard:
        known, waiting = set(_inspections.get(key, {})), {run: kept[2] for run, kept in _waiting.get(key, {}).items()}
    if new := {run: exc for run, exc in met.items() if run not in known and run not in waiting}:
        try:
            deleted = inspection.deleted_run_ids(settings(project))
        except (ApiV2Error, *UNREADABLE):
            deleted = ()
        for run, exc in new.items():
            if run not in deleted:
                inspection_unreadable(project, run, exc)
    with _guard:
        retry = _resume.get(key, set()) - known - set(waiting) - set(met)
    if known or waiting or retry:
        with logged(key, "The inspections of the project cannot be resumed yet"):
            loaded = _load_project_unfenced(Path(project["project_dir"]))
            settings(loaded)
            whole = loaded
    for run in known | set(waiting):
        if whole and run not in met and _reads_again(home / run, closed_before=run in waiting):
            back.append(run)
    late = {}
    with _guard:
        for run, kept in _waiting.get(key, {}).items():
            if run not in back:
                kept[1] += 1
                if kept[1] >= ROUNDS:
                    late[run] = kept
    for run, (since, _, exc) in late.items():
        _unreadable(project, run, exc, since)
    if whole and (back or retry):
        taken = []
        with _guard:
            _resume.get(key, set()).difference_update(retry, back)
            for run in back:
                taken += [(known, run, known[key].pop(run)) for known in (_inspections, _waiting) if run in known.get(key, {})]
                _looked.pop(str(home / run), None)
        try:
            for run in back:
                carried.ask_again(store.v2_dir(project), run)
            request = inspection.project_request(app, whole)
            if back:
                live_copies.starting(project)
                inspection.resume_inspections(app, request, whole)
            else:
                inspection.resume_inspections(app, request, whole, only=retry)
        except Exception:
            with _guard:   # nobody else would try again: the next round does
                _resume.setdefault(key, set()).update(retry)
                for known, run, kept in taken:
                    known.setdefault(key, {}).setdefault(run, kept)
            raise


def _reads_again(root, *, closed_before):
    """Is the file of this inspection well now? The whole of it is read only when it changed since the last time, or had
    not opened then."""
    file = root / "run.sqlite"
    try:
        if root.is_dir():
            file.stat()
            now = at_rest.store_mark(file)
            if (not (os.access(file, os.R_OK | os.W_OK) and os.access(root, os.W_OK | os.X_OK))
                    or _looked.get(str(root)) == now and not closed_before):
                return False
            _looked[str(root)] = now
            with closing(sqlite3.connect(file.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                return _readable_rows(db) and db.execute("pragma quick_check(1)").fetchone()[0] == "ok"
        return True   # it is gone altogether
    except (OSError, RecursionError, *UNREADABLE) as exc:
        if isinstance(exc, sqlite3.Error) and (closed(exc) or passing(exc)):
            _looked.pop(str(root), None)   # nothing was read of it: the next round tries again
        return False


# ---------------------------------------------------------------- the first page

def leave_out(request, project):
    """A list goes on without this project, which cannot be answered for now: ``listed`` names it. That it is stopped, and
    that somebody has to restore it, is said only of one that is (``why``). Anything else (a busy file, a full disk, a
    fault of the program) says nothing of its records: whoever put a backup over them would lose what people decided."""
    request.state.left_out = [*getattr(request.state, "left_out", ()), project]


def _reason(project):
    try:
        return why(project) or SUMMARY
    except Exception:   # its settings are busy: a start that raised is known without them
        return START if held(project["project_dir"]) else SUMMARY


def listed(request, seen):
    """The notices of the first page: every project that a list leaves out, and those of ``seen`` with an inspection that
    cannot be read. A project whose start raised is on every page of the answer, also on one that ends before its place in
    the list: its settings are read here, so that each page gives the same reason and knows the same readers."""
    actor = getattr(request.state, "team_actor", None)
    out = {_key(project): (project, _reason(project)) for project in getattr(request.state, "left_out", ())}
    root = str(Path(request.app.state.project_dir).resolve())
    with _guard:
        stopped = {key: entry["project"] for key, entry in _starts.items() if str(Path(key).resolve().parent.parent) == root}
    for key, project in stopped.items():
        if key not in out:
            reason = _reason(project)
            out[key] = (project, START if reason == SUMMARY else reason)
    for project in seen:
        if unreadable_inspections(project):
            out.setdefault(_key(project), (project, INSPECTIONS))
    return [found for project, reason in out.values() if (found := notice(project, reason, actor))]
