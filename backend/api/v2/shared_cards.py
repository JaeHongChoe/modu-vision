"""What the first page says of one project, computed once for all who ask, and kept while nothing changes.

**Shared.** For one project and one set of rights at most one computation runs. Who comes meanwhile waits for its end and
takes its answer when it holds for them too. Otherwise one of those who waited computes next.

**One way out.** Whatever is given to somebody who did not compute it goes through ``_leaves``, a kept answer as well as one
that was still being computed when they came. It is given on when all of this is true at that moment:

- *Rights.* It was computed for exactly the rights that the receiver has now. An answer that also depends on who asks says so
  while it is computed (``personal``) and is given to nobody else.
- *Inputs.* Nothing that it was read from was written while it was computed, and all of it is now as it was then. The state of
  the files was taken before the first of them was read (``at_rest.before_reading``) and once more after the last. The
  settings that say who may do what are one of these files, so an answer during which the rights changed stays with whoever
  computed it.
- *Time.* An answer carries the earliest moment at which the clock alone changes it, and nothing leaves at or after that
  moment: a time of day (``until``), and the end of what a look of the change watch speaks for (``watched``).
- *Not kept.* An answer that rests on something no file says (``not_kept``) goes only to those who asked before its
  computation began.

What cannot be said for certain is not given on. Computing for oneself is always allowed, and what comes of it leaves when it was
read under the rights that the person has now (``Page._read_under``): a role that lasted only for the reading gives nothing. So
whoever writes has nothing to announce: the state of the files says it, whichever thread, process or program wrote.

A kept answer is computed again after ``CHECK_AGAIN`` nevertheless, because the check of the models' files that is part of it
also reads their contents again after a while (``stored_results.SECONDS``).

**Not without a limit.** ``computing_until`` and ``waiting_until`` belong to the page: later than that nothing is begun or
waited for, and the project is named as not counted (``NotInTime``). When the client of a page is gone (``record_wait.gone``)
its computation ends at the next project (``Gone``).

**One walk.** Pages of one person that ask the same at the same time take one answer (``one_answer``), and no more than
``WALKS`` pages go through the projects at the same time: threads that only look at files would keep each other waiting. A
page carries the rights and the moments of all its projects and leaves by the same way.

**A project whose files are busy.** An inspection that stores without a pause leaves a page few moments to read them. Such a
project is not unreadable, so its figures of a moment ago are shown together with the time at which they were read
(``Page.figures``). Only figures of a reading that succeeded are, for the same rights, inside of the time that the clock
leaves them, and for no longer than ``LATEST_SECONDS``, asked once more when the page leaves (``_Note.in_time``). They belong to
the project that they were read from and not to its place: a folder that was put there meanwhile has none of them (``_whose``,
``gone``). Meanwhile readers of their own (``_read_on``)
read the next ones and wait for the files as no page can. A file that is lost or damaged ends this at once for all pages, also
for one that has chosen such figures and has not left yet (``damaged``). Nothing but the pages asks here: no
verdict, notice or answer to a line comes from these figures.

오늘 is computed the same way. Where somebody claimed an item, spoke or was asked for a second word, its rows differ from
person to person, and the reader says so at that place (``personal``). It has a walk of its own, for which neither home nor
the list of projects waits (``today_walk``)."""
import json
import os
import random
import sqlite3
import threading
import time
from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone

from starlette.concurrency import run_in_threadpool
from starlette.responses import Response

from backend.engine.job_state import ACTIVE

from . import at_rest, record_wait
from .errors import ApiV2Error, page_not_in_time

AT_ONCE = 4               # computations of different projects at the same time, in the whole service
KEEP = 8000               # answers
CHECK_AGAIN = 60., 120.   # seconds, drawn for each answer, so that they do not all come due for one page
WALKS = 2                 # pages that go through all projects at the same time
GIVE_WAY = .5             # seconds after it was asked for in which a page lets those go first that have to be answered sooner
ROUNDS = 3                # times that a page is computed when what it rests on ends while it is
LATEST_SECONDS = 10.      # so old the figures of a project whose files are busy may be, from the beginning of their reading
LEAVING = .5              # of these the last is for the way out: the answer is still to be written and sent
READ_SECONDS = 8.         # so long a reader of such a project tries
BRIEFLY = .3              # so long a page waits for the files of a project of which it has such figures
READERS = 2               # projects that are read so at the same time
LOOK = .25                # a waiting page looks this often whether its client is still there

_guard = threading.Condition()
_kept = OrderedDict()     # (kind and project, rights, person or None) -> _Answer
_running = {}             # the same -> _Answer
_meant = {}               # (project, person) -> (settings, account, the rights that they give)
_personal = set()         # (kind and project, rights) whose answer was one person's when it was computed last
_turns = threading.BoundedSemaphore(AT_ONCE)
_walks = threading.BoundedSemaphore(WALKS)
today_walk = threading.BoundedSemaphore(1)
_ahead = 0                # answers that are computed or wait now and go before the others (``one_answer``)
_latest = OrderedDict()   # the same as ``_kept`` -> _Answer: the last reading that succeeded, whatever was written since
_read_at = {}             # kind and project -> when (monotonic) the newest of these was read
_busy = {}                # kind and project -> until when (monotonic) its files count as busy
_wanted = OrderedDict()   # the same as ``_running`` -> what a reader reads next (``_read_on``)
_readers = set()          # what they are reading now
_unread = {}              # kind and project of these -> (why a page could not read it, did a page wait for the reader in vain)
_reading = 0              # how many of them there are
_answers = {}             # (application, route and part of the list, person) -> _Answer
_kinds = set()            # the kinds of answers there are
_ended = OrderedDict()               # project folder -> when (monotonic) all figures of it that were read before came to nothing
_number = 0
_note = ContextVar("shared_card", default=None)


class NotInTime(Exception):
    """The page has no time left for this project. Nothing is said about its numbers."""


class Gone(ApiV2Error):
    """Nobody waits for the answer any more."""

    def __init__(self):
        super().__init__(503, "client_gone", "요청한 화면이 닫혀 계산을 중지했습니다.")


def _spare():
    """So much of ``LATEST_SECONDS`` has to be left of the figures that the page takes now."""
    note = _note.get()
    return note.spare if note else 0.


class _Note:
    """What an answer rests on beside the files: of one project, or of a page together with all its projects."""

    def __init__(self, keep=True):
        self.keep, self.personal, self.cautious = keep, False, False
        self.began, self.until, self.looks = time.time(), float("inf"), set()
        self.taken = []   # of a page: (project, what asks for the rights in this project, what they were)
        self.folder, self.under = None, []   # of a project: the settings of who may do what, each time they were read
        self.earlier, self.spare = [], 0.    # of a page: the figures of a moment ago in it (``_spare``)

    def bounded(self):
        """Are the figures of a moment ago that the page shows still young enough, and is nothing known against them?"""
        if not self.earlier:
            return True
        return all(_whose(project) == answer.whose for project, answer in self.earlier) and self.young(LEAVING)

    def young(self, spare=0.):
        # An answer chosen by a page can already be displaced from _latest when damage is found.
        with _guard:
            now = time.monotonic()
            return all(not answer.dropped and now < answer.at + LATEST_SECONDS - spare
                       and answer.at > _ended.get(str(project["project_dir"]), 0)
                       for project, answer in self.earlier)

    def in_time(self):
        """Does the clock still say what it said when this was computed? One that was set back does not lengthen it."""
        from . import drift_gate

        return (self.bounded() and self.began <= time.time() < self.until
                and all(drift_gate.vouches(*look) == spoke for look, spoke in self.looks))

    def add(self, project, asks, rights):
        self.taken.append((project, asks, rights))

    def rights(self):
        return [rights for _, _, rights in self.taken]

    def rights_now(self):
        """All rights held at the turn between the sweeps, also for a waiter. A change and back counts as a change.
        The settings row has its own revision. Opening or checkpointing the catalogue is not a change of settings."""
        revisions, rights = [], []
        try:
            for project, asks, _ in self.taken:
                revisions.append(_revision(project))
                rights.append(_or_nothing(asks))
            for (project, _, _), before in zip(self.taken, revisions):
                if before != _revision(project):
                    return None
            return rights
        except (ApiV2Error, sqlite3.Error, OSError):
            return None


def _revision(project):
    from . import photo_pages, store, unstarted

    # Replacing a catalogue can bring back an earlier revision number. The unchanged, settled file and WAL let
    # roles() reuse the settings without opening it. Otherwise it reads the stored row, even within one clock tick.
    file = os.stat(store.v2_key(project) + "/catalog.sqlite")
    return file.st_dev, file.st_ino, unstarted.roles(project).get(photo_pages.REVISION, 0)


def named(project, actor, settings):
    """The page also names projects without their figures. Include their rights in the same final check."""
    if page := _note.get():
        page.add(project, lambda: _rights(actor, project), _as_text(settings, actor))


def _as_text(settings, actor):
    from . import access

    return json.dumps([bool(actor), access.effective_access(settings, actor)], sort_keys=True)


def settings_read(directory, settings):
    """The settings of the project in this folder were read (``photo_pages.metadata``, ``unstarted.roles``). The answer that is
    computed of it now rests on what they say of who may do what."""
    from . import unstarted

    if (note := _note.get()) and note.folder and directory and os.path.basename(os.path.dirname(directory)) == note.folder:
        found = {name: settings[name] for name in unstarted._ROLE_KEYS if name in settings}
        if found not in note.under:
            note.under.append(found)


def _rights(actor, project):
    """What this person may do in the project, as one text: answers are shared between those who have the same."""
    from . import store, unstarted

    # ``roles`` gives the same object for as long as the settings are the same. Then they mean the same for this person.
    settings, key = unstarted.roles(project), (store.v2_key(project), (actor or {}).get("username"))
    kept = _meant.get(key)
    if kept and kept[0] is settings and kept[1] == actor:
        return kept[2]
    rights = _as_text(settings, actor)
    if len(_meant) >= KEEP:
        _meant.clear()
    _meant[key] = settings, dict(actor) if actor else actor, rights
    return rights


def _or_nothing(asks):
    try:
        return asks()
    except (ApiV2Error, sqlite3.Error, OSError):
        return None   # like no rights that anything was computed for


class _Answer:
    """One computation and what came of it, for everybody to whom it may be given (``_leaves``)."""

    def __init__(self, number, rights, person, marks=None):
        self.number, self.rights, self.person, self.marks = number, rights, person, marks
        self.done, self.value, self.error, self.page = False, None, None, None
        self.whole = False   # nothing that it was read from was written meanwhile
        self.whose, self.dropped = None, False   # ``_whose``; it is known to say nothing of the project any more
        self.at = time.monotonic()
        self.note = _Note()
        self.again = time.monotonic() + random.uniform(*CHECK_AGAIN)


def _leaves(answer, arrived, rights, person, marks=None):
    """The one way out: may this answer be given to somebody who asked as number ``arrived`` and has these rights now?
    ``marks``: the state now of all that it was read from."""
    note = answer.note
    return (answer.whole and answer.rights == rights and answer.marks == marks and note.in_time()
            and (answer.person == person or not note.personal)
            and (answer.number > arrived or note.keep and time.monotonic() < answer.again))


def not_kept():
    """The answer that is computed now rests on something that no file says."""
    if note := _note.get():
        note.keep = False


def cautious():
    """A file was busy, so the answer that is computed now says less than is known of the project."""
    not_kept()
    if note := _note.get():
        note.cautious = True


def until(at):
    """The answer that is computed now becomes another one at this time (``time.time``)."""
    if note := _note.get():
        note.until = min(note.until, at)


def personal():
    """The answer that is computed now depends on who asks."""
    if note := _note.get():
        note.personal = True


def watched(directory, number, at):
    """The answer that is computed now rests on what this look of the change watch speaks for (``drift_gate.vouches``)."""
    from . import drift_gate

    if note := _note.get():
        look = directory, number, at
        note.looks.add((look, drift_gate.vouches(*look)))


@contextmanager
def _in_turn(ahead, limit):
    """Pages that ask at the same moment share one processor. The list of projects has half the time of the other two, so for
    ``GIVE_WAY`` these begin after it."""
    global _ahead

    with _guard:
        if ahead:
            _ahead += 1
        else:
            until = min(record_wait.began() + GIVE_WAY, limit)
            while _ahead and (left := until - time.monotonic()) > 0 and not record_wait.gone():
                _guard.wait(min(left, LOOK))
    try:
        yield
    finally:
        if ahead:
            with _guard:
                _ahead -= 1
                _guard.notify_all()


class _Rendered(Response):
    """Only the three pages carrying earlier figures need a last look after rendering the body."""
    media_type = "application/json"

    def __init__(self, body, note, retry):
        super().__init__(body)
        self.note, self.retry = note, retry

    async def __call__(self, scope, receive, send):
        if await run_in_threadpool(self.note.bounded) and self.note.young():
            return await super().__call__(scope, receive, send)
        # Use the last walk, which takes no earlier figures. Its body cannot need another retry.
        fresh = await run_in_threadpool(self.retry)
        return await fresh(scope, receive, send)


def one_answer(request, question, wait, compute, walks=_walks, ahead=False, render=None):
    """``compute()``, once for all requests of one person that ask the same ``question`` meanwhile. An answer that was begun
    before a request came is not given to it: what was written before the request has to be in it. So who comes while one is
    computed waits for its end, and the first of them computes for all of them. ``wait``: how long after it was asked for a
    page waits for others at most. Then it goes on by itself. ``ahead``: ``_in_turn``."""
    def last_walk():
        request.state.left_out = []
        with _in_turn(ahead, record_wait.began() + wait):
            value = _one_answer(request, question, wait, compute, walks, [], last=True)
        return Response(render(value), media_type="application/json")

    chosen = []
    with _in_turn(ahead, record_wait.began() + wait):
        value = _one_answer(request, question, wait, compute, walks, chosen)
    if render and chosen[0].earlier:
        return _Rendered(render(value), chosen[0], last_walk)
    return value


def _one_answer(request, question, wait, compute, walks, chosen, last=False):
    global _number

    actor = getattr(request.state, "team_actor", None)
    person = json.dumps(actor, sort_keys=True, default=str)
    key = id(request.app), question, person
    me, limit = record_wait.current(), record_wait.began() + wait
    with _guard:
        _number += 1
        arrived = _number
    while True:
        with _guard:
            if (work := _answers.get(key)) is None or time.monotonic() >= limit:
                _number += 1
                mine = _Answer(_number, None, person)
                mine.page = me
                _answers.setdefault(key, mine)
                break
            if work.number > arrived and me and work.page:
                work.page.shared.append(me)   # it goes on for this page also when its own client leaves
            while not work.done and time.monotonic() < limit:
                _guard.wait(LOOK)
                if record_wait.gone():
                    raise Gone
        # The first half says it without asking for the rights in all projects: an answer of a page is never kept.
        if (work.done and work.number > arrived and not (last and work.note.earlier)
                and _leaves(work, arrived, work.note.rights_now(), person)):
            if work.error is not None:
                raise work.error
            chosen.append(work.note)
            return work.value
    walking = walks.acquire(timeout=max(0, limit - time.monotonic()))
    try:
        taken = 0.
        for left in reversed(range(1 if last else ROUNDS)):
            began = time.monotonic()
            mine.note = _Note(keep=False)
            # Figures that this page would keep for too long are read again, and the last time it takes none of a moment ago.
            mine.note.spare = LEAVING + taken if left else float("inf")
            token = _note.set(mine.note)
            try:
                mine.value = compute()
            finally:
                _note.reset(token)
                mine.rights = mine.note.rights()
            mine.whole = True
            if _leaves(mine, arrived, mine.note.rights_now(), person):
                chosen.append(mine.note)
                return mine.value
            # The rights in a project changed, or its moment came, or figures of a moment ago became too old, while the page
            # went through the others.
            mine.whole, taken = False, time.monotonic() - began
            request.state.left_out = []
        raise page_not_in_time()
    except BaseException as exc:
        mine.error, mine.whole = exc, not isinstance(exc, Gone)
        raise
    finally:
        if walking:
            walks.release()
        with _guard:
            mine.done = True
            if _answers.get(key) is mine:
                del _answers[key]
            _guard.notify_all()


def forget():
    with _guard:
        for known in (_kept, _latest, _read_at, _busy, _wanted, _unread, _ended):
            known.clear()
        _personal.clear()
        _meant.clear()


def _for_now(exc):
    """Can the next reading succeed without anybody doing anything? Not of a file that is lost, damaged or cannot be opened."""
    return isinstance(exc, NotInTime) or record_wait.busy(exc) or isinstance(exc, ApiV2Error) and exc.code in (
        "records_preparing", "page_not_in_time", "settings_changing", "record_file_in_use")


def _read_on():
    """A reader: the busy projects that the pages want to show, one after the other. It ends when none is left."""
    global _reading

    while True:
        with _guard:
            key = next((key for key in _wanted if key not in _readers), None)
            if key is None:
                _reading -= 1
                return
            request, kind, project, read = _wanted.pop(key)
            _readers.add(key)
        failed = None
        try:
            _read_once(request, kind, project, read)
        except BaseException as exc:   # whoever waits hears of it, and a page asks for itself then
            failed = exc
        with _guard:
            _readers.discard(key)
            if not any(other[0] == key[0] for other in (*_wanted, *_readers)):
                _unread.pop(key[0], None)
            if failed and not _for_now(failed):
                damaged(project["project_dir"])
            _guard.notify_all()


def damaged(folder):
    """Nothing that was read of the project in this folder before now is shown any more, on whichever page: a file of it was
    found lost or damaged, or the project is another one."""
    with _guard:
        now = time.monotonic()
        while _ended and next(iter(_ended.values())) <= now - LATEST_SECONDS:
            _ended.popitem(last=False)
        places = {str(folder), os.path.realpath(folder)}   # whoever finds the damage may name the folder by another way to it
        for place in places:
            _ended[place] = now
            _ended.move_to_end(place)
        for what in [_place(kind, place) for kind in _kinds for place in places]:
            _busy.pop(what, None)
            if _read_at.pop(what, None) is not None:
                for key in [key for key in _latest if key[0] == what]:
                    _latest.pop(key).dropped = True


def gone(folder):
    """A list did not find the project where it was. What comes to this place later is another one, or an earlier state of it."""
    if any(_place(kind, folder) in _read_at for kind in tuple(_kinds)):
        damaged(folder)


def _place(kind, folder):
    return json.dumps([kind, str(folder)])


def _whose(project):
    """What tells the project in this folder from another one that is put there, though it may bear the same number."""
    from . import store

    directory = store.v2_dir(project)
    try:
        found = [os.stat(path) for path in (project["project_dir"], directory, directory / "catalog.sqlite")]
    except OSError:
        return object()   # like no other, not even like itself a moment ago
    return project["id"], *((one.st_dev, one.st_ino) for one in found)


def _read_once(request, kind, project, read):
    from . import evaluation_jobs, paging, store

    with evaluation_jobs.as_a_page(), record_wait.patiently(store.v2_dir(project), READ_SECONDS):
        while True:
            page = Page(request, kind, READ_SECONDS, READ_SECONDS)
            page.patient = True
            again = paging.listed(project)
            try:
                page.ask(again, lambda again=again: read(again))
                if page.mine is None or page.mine.whole:
                    with _guard:
                        _busy.pop(page._what(project), None)   # nobody writes any more
                    return
                if not page.mine.note.cautious:
                    with _guard:
                        _busy[page._what(project)] = time.monotonic() + LATEST_SECONDS / 2
                    return
            except Exception as exc:
                if not _for_now(exc) or time.monotonic() >= page.computing_until:
                    raise
            if time.monotonic() >= page.computing_until:
                raise NotInTime
            time.sleep(LOOK)


class Page:
    """What one request asks of all its projects, read once for all of them."""

    patient = False   # it takes none of the ``AT_ONCE`` places: a reader of its own, no request
    mine = None       # what was computed for it last

    def __init__(self, request, kind, seconds, wait):
        from backend import release_gate

        began = record_wait.began()
        self.request, self.kind = request, kind
        _kinds.add(kind)
        self.computing_until, self.waiting_until = began + seconds, began + wait
        actor = getattr(request.state, "team_actor", None)
        self.actor, self.person = actor, (actor or {}).get("username", "process-token")
        self.shut = not release_gate.automatic_pass() and not release_gate.line()
        self._of_the_server()

    def _of_the_server(self):
        from backend.engine.training_recipes import dense_cache

        at = at_rest.now()
        self.jobs, self.common = at_rest.jobs(), at_rest.tree(dense_cache())
        self.still = at_rest.settled(self.common, at)

    def _rights(self, project):
        return _rights(self.actor, project)

    def _marks(self, project, files):
        """The state of all that an answer is read from. ``files``: ``at_rest.everything``."""
        from . import drift_watch, listed_use, routes, store

        directory = store.v2_dir(project)
        return (files, self.jobs.get(project["project_dir"], ()), self.common, self.shut,
                len(routes.unlinked_inspections(self.request, project)), listed_use.changes(project),
                drift_watch.speaks(directory), at_rest.by_heart(directory))

    def _what(self, project):
        return _place(self.kind, project["project_dir"])

    def figures(self, project, read):
        """``(answer, whether it was computed for this very request, when it was read)``. The last is None for figures of this
        moment and a time (ISO) for those of a project whose files are busy. ``read(project)`` computes them."""
        from . import store

        what, directory, now = self._what(project), store.v2_dir(project), time.monotonic
        in_vain = None   # why it could not be read, when a page waited for the reader of now in vain
        if _busy.get(what, 0) > now() or self._being_read(what):
            if found := self._of_late(project, what):
                self._want(project, read, what)
                return self._told(project, found)
            if (why := _unread.get(what)) and why[1]:
                in_vain = why[0]

        def computed():
            if in_vain:
                record_wait.at_most(directory, 0)   # one look whether the file is free now, and no wait
            elif self._of_late(project, what):   # no page waits long for figures of now when there are some of a moment ago
                record_wait.at_most(directory, BRIEFLY)
            return read(project)
        try:
            return *self.ask(project, computed, beside=bool(in_vain)), None
        except Gone:   # the client left, which says nothing of the project
            raise
        except Exception as exc:
            if not _for_now(exc):
                damaged(project["project_dir"])
                raise
            if in_vain and not self._of_late(project, what):
                raise in_vain if isinstance(exc, NotInTime) else exc
            found = self._of_late(project, what)
            if record_wait.busy(exc) or found and not isinstance(exc, NotInTime):
                with _guard:
                    _busy[what] = now() + LATEST_SECONDS / 2
                    if not found:
                        _unread.setdefault(what, (exc, False))
                self._want(project, read, what)
                if not found:
                    # Nobody read it for a while. The reader gets through where this page did not.
                    with record_wait.before_inspections(directory), _guard:
                        while now() < self.waiting_until and self._being_read(what):
                            _guard.wait(LOOK)
                            check(self)
            if not (found := self._of_late(project, what)):
                with _guard:
                    why = _unread.get(what)
                    if why:
                        _unread[what] = why[0], True
                if why and isinstance(exc, NotInTime):
                    raise why[0]   # the time went by beside a reader who does not get through: it is not being prepared
                raise
            return self._told(project, found)

    @staticmethod
    def _being_read(what):
        if not _wanted and not _readers:
            return False
        with _guard:
            return any(key[0] == what for key in (*_wanted, *_readers))

    def _of_late(self, project, what):
        """The last figures of it that this page may show although something was written since, or None."""
        oldest = LATEST_SECONDS - _spare()
        if time.monotonic() - _read_at.get(what, -LATEST_SECONDS) >= oldest:
            return None   # nobody has any, without asking for the rights
        rights, whose = self._rights(project), _whose(project)
        with _guard:
            found = [answer for person in {None, self.person} if (answer := _latest.get((what, rights, person)))
                     and time.monotonic() - answer.at < oldest and answer.whose == whose and answer.note.in_time()]
        return max(found, key=lambda answer: answer.at, default=None)

    def _told(self, project, answer):
        self._taken(project, answer)
        if page := _note.get():
            page.earlier.append((project, answer))
        return answer.value, False, datetime.fromtimestamp(answer.note.began, timezone.utc).isoformat()

    def _want(self, project, read, what):
        global _reading

        place = what, self._rights(project)
        with _guard:
            key = *place, self.person if place in _personal else None
            if key in _wanted or key in _readers:
                return
            _wanted[key] = self.request, self.kind, project, read
            if _reading < READERS:
                _reading += 1
                threading.Thread(target=_read_on, daemon=True, name="busy-projects").start()

    def ask(self, project, compute, beside=False):
        """``(answer, whether it was computed for this very request)``. ``beside``: a reader is at it and does not get through, so
        this page does not wait for it."""
        global _number

        from . import store

        what, directory = self._what(project), store.v2_dir(project)
        # A list has read the manifest of the project already, and says what the files were before that.
        before = getattr(project, "before", None) or at_rest.before_reading(directory)
        files, offered = before[1], None
        with _guard:
            _number += 1
            arrived = _number
        while True:
            check(self)
            rights = self._rights(project)
            marks = self._marks(project, files)
            # What is computed here may rest on the manifest that the list read before all of this.
            first = marks if files is before[1] else self._marks(project, before[1])
            place = what, rights
            with _guard:
                key = *place, self.person if place in _personal else None
                for answer in (offered, _kept.get(key)):
                    if answer and _leaves(answer, arrived, rights, self.person, marks):
                        if key in _kept:
                            _kept.move_to_end(key)
                        self._taken(project, answer)
                        if answer.error is not None:
                            raise answer.error
                        return answer.value, False
                running = (*place, ("beside a reader", key[2])) if beside else key
                offered = _running.get(running)
                if offered is None:
                    if time.monotonic() >= self.computing_until:
                        raise NotInTime
                    _number += 1
                    mine = _running[running] = _Answer(_number, rights, self.person, first)
                else:
                    # Waiting for somebody else's computation is no wait for a file of this project.
                    with record_wait.before_inspections(directory):
                        while not offered.done:
                            if time.monotonic() >= self.waiting_until:
                                raise NotInTime
                            _guard.wait(LOOK)
                            if record_wait.gone():
                                raise Gone
            if offered is None:
                self._compute(project, compute, running, mine, before)
                # Else they were changed meanwhile, if only for a moment: it is computed for those of now.
                if self._rights(project) == rights and self._read_under(mine.note, rights):
                    self._taken(project, mine)
                    return mine.value, True
            files = at_rest.everything(directory)
            self._of_the_server()

    def alone(self, project, compute):
        """``compute()`` for this request alone, when there is no time to share. It leaves by the same rule for the rights."""
        for _ in range(ROUNDS):
            check(self)
            rights = self._rights(project)
            mine = _Answer(0, rights, self.person)
            mine.note.folder = os.path.basename(str(project["project_dir"]))
            token = _note.set(mine.note)
            try:
                value = compute()
            finally:
                _note.reset(token)
            if self._rights(project) == rights and self._read_under(mine.note, rights):
                self._taken(project, mine)
                return value
        raise NotInTime

    def _read_under(self, note, rights):
        """Did the settings give this person these rights each time that they were read for the answer?"""
        return all(_as_text(settings, self.actor) == rights for settings in note.under)

    def _taken(self, project, answer):
        if page := _note.get():
            page.until = min(page.until, answer.note.until)
            page.looks.update(answer.note.looks)
            page.add(project, lambda: self._rights(project), answer.rights)

    def _compute(self, project, compute, key, mine, before):
        """The answer for whoever asks here, whatever happens meanwhile. Others get it by ``_leaves`` alone."""
        from . import store

        note, self.mine = mine.note, mine
        note.folder, mine.whose = os.path.basename(str(project["project_dir"])), _whose(project)
        token = _note.set(note)
        turn = False
        try:
            with record_wait.before_inspections(store.v2_dir(project)):
                while not self.patient and not (turn := _turns.acquire(timeout=LOOK)):
                    check(self)
                    if time.monotonic() >= self.computing_until:
                        raise NotInTime
            mine.value = compute()
        except BaseException as exc:
            mine.error, note.keep = exc, False
            raise
        finally:
            _note.reset(token)
            if turn:
                _turns.release()
            if not self.shut or any(state in ACTIVE for _, state in mine.marks[1]):
                note.keep = False
            mine.whole = not isinstance(mine.error, (NotInTime, Gone)) and self._unwritten(project, mine, before)
            what, rights, _ = key
            read = (mine.error is None and mine.value is not None and not note.cautious and self._same_rights(project, before)
                    and mine.whose == _whose(project))
            with _guard:
                (_personal.add if note.personal else _personal.discard)((what, rights))
                place = what, rights, self.person if note.personal else None
                _kept.pop(place, None)
                if mine.whole and note.keep:
                    _kept[place] = mine
                    while len(_kept) > KEEP:
                        _kept.popitem(last=False)
                if read and mine.at > _ended.get(str(project["project_dir"]), 0):
                    _latest.pop(place, None)
                    _latest[place], _read_at[what] = mine, max(mine.at, _read_at.get(what, 0))
                    while len(_latest) > KEEP:
                        _latest.popitem(last=False)
                mine.done = True
                if _running.get(key) is mine:
                    del _running[key]
                _guard.notify_all()

    def _same_rights(self, project, before):
        """Were the settings that say who may do what the same from before the first reading until now, beyond a doubt?"""
        from . import store

        at, files = before
        file, settings = f"{store.v2_dir(project)}/catalog.sqlite", files[0][1]
        return bool(settings) and at_rest.settled(settings, at) and at_rest.store_mark(file) == settings

    def _unwritten(self, project, mine, before):
        """Is everything that was read as it was before the first reading, and can its state tell (``at_rest.settled``)?"""
        from . import store

        at, files = before
        if not (self.still and at_rest.settled(files, at)):
            return False
        try:
            self._of_the_server()
            return self.still and mine.marks == self._marks(project, at_rest.everything(store.v2_dir(project)))
        except Exception:   # whatever it is: it cannot be said, and those who wait have to hear that the computation is over
            return False


def check(page=None):
    if record_wait.gone():
        raise Gone
