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

What cannot be said for certain is not given on. Computing for oneself is always allowed. So whoever writes has nothing to
announce: the state of the files says it, whichever thread, process or program wrote.

A kept answer is computed again after ``CHECK_AGAIN`` nevertheless, because the check of the models' files that is part of it
also reads their contents again after a while (``stored_results.SECONDS``).

**Not without a limit.** ``computing_until`` and ``waiting_until`` belong to the page: later than that nothing is begun or
waited for, and the project is named as not counted (``NotInTime``). When the client of a page is gone (``record_wait.gone``)
its computation ends at the next project (``Gone``).

**One walk.** Pages of one person that ask the same at the same time take one answer (``one_answer``), and no more than
``WALKS`` pages go through the projects at the same time: threads that only look at files would keep each other waiting. A
page carries the rights and the moments of all its projects and leaves by the same way.

오늘 is computed the same way. Where somebody claimed an item, spoke or was asked for a second word, its rows differ from
person to person, and the reader says so at that place (``personal``). It has a walk of its own, for which neither home nor
the list of projects waits (``today_walk``)."""
import json
import random
import sqlite3
import threading
import time
from collections import OrderedDict
from contextvars import ContextVar

from backend.engine.job_state import ACTIVE

from . import at_rest, record_wait
from .errors import ApiV2Error

AT_ONCE = 4               # computations of different projects at the same time, in the whole service
KEEP = 8000               # answers
CHECK_AGAIN = 60., 120.   # seconds, drawn for each answer, so that they do not all come due for one page
WALKS = 2                 # pages that go through all projects at the same time
ROUNDS = 3                # times that a page is computed when what it rests on ends while it is
LOOK = .25                # a waiting page looks this often whether its client is still there

_guard = threading.Condition()
_kept = OrderedDict()     # (kind and project, rights, person or None) -> _Answer
_running = {}             # the same -> _Answer
_meant = {}               # (project, person) -> (settings, account, the rights that they give)
_personal = set()         # (kind and project, rights) whose answer was one person's when it was computed last
_turns = threading.BoundedSemaphore(AT_ONCE)
_walks = threading.BoundedSemaphore(WALKS)
today_walk = threading.BoundedSemaphore(1)
_answers = {}             # (application, route and part of the list, person) -> _Answer
_number = 0
_note = ContextVar("shared_card", default=None)


class NotInTime(Exception):
    """The page has no time left for this project. Nothing is said about its numbers."""


class Gone(ApiV2Error):
    """Nobody waits for the answer any more."""

    def __init__(self):
        super().__init__(503, "client_gone", "요청한 화면이 닫혀 계산을 중지했습니다.")


class _Note:
    """What an answer rests on beside the files: of one project, or of a page together with all its projects."""

    def __init__(self, keep=True):
        self.keep, self.personal = keep, False
        self.began, self.until, self.looks = time.time(), float("inf"), set()
        self.taken = []   # of a page: (what asks for the rights in this project, what they were)
        self.asking, self.asked = threading.Lock(), (0., None)

    def in_time(self):
        """Does the clock still say what it said when this was computed? One that was set back does not lengthen it."""
        from . import drift_gate

        return self.began <= time.time() < self.until and all(drift_gate.vouches(*look) == spoke for look, spoke in self.looks)

    def add(self, note, asks, rights):
        self.until, self.looks = min(self.until, note.until), self.looks | note.looks
        self.taken.append((asks, rights))

    def rights(self):
        return [rights for _, rights in self.taken]

    def rights_now(self):
        """The same as they are now. Who asks takes what somebody else is told who began to ask after them, never before."""
        came = time.monotonic()
        with self.asking:
            if self.asked[1] is None or self.asked[0] < came:
                self.asked = time.monotonic(), [_or_nothing(asks) for asks, _ in self.taken]
            return self.asked[1]


def _rights(actor, project):
    from . import access, store, unstarted

    # ``roles`` gives the same object for as long as the settings are the same. Then they mean the same for this person.
    settings, key = unstarted.roles(project), (store.v2_key(project), (actor or {}).get("username"))
    kept = _meant.get(key)
    if kept and kept[0] is settings and kept[1] == actor:
        return kept[2]
    rights = json.dumps([bool(actor), access.effective_access(settings, actor)], sort_keys=True)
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


def one_answer(request, question, wait, compute, walks=_walks):
    """``compute()``, once for all requests of one person that ask the same ``question`` meanwhile. An answer that was begun
    before a request came is not given to it: what was written before the request has to be in it. So who comes while one is
    computed waits for its end, and the first of them computes for all of them. ``wait``: how long after it was asked for a
    page waits for others at most. Then it goes on by itself."""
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
        if work.done and work.number > arrived and _leaves(work, arrived, work.note.rights_now(), person):
            if work.error is not None:
                raise work.error
            return work.value
    walking = walks.acquire(timeout=max(0, limit - time.monotonic()))
    try:
        for _ in range(ROUNDS):
            mine.note = _Note(keep=False)
            token = _note.set(mine.note)
            try:
                mine.value = compute()
            finally:
                _note.reset(token)
                mine.rights = mine.note.rights()
            mine.whole = True
            if _leaves(mine, arrived, mine.note.rights_now(), person):
                return mine.value
            # The rights in a project changed, or its moment came, while the page went through the others.
            mine.whole = False
            request.state.left_out = []
        from .held_now import PREPARING
        raise ApiV2Error(503, "records_preparing", PREPARING)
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
        _kept.clear()
        _personal.clear()
        _meant.clear()


class Page:
    """What one request asks of all its projects, read once for all of them."""

    def __init__(self, request, kind, seconds, wait):
        from backend import release_gate

        began = record_wait.began()
        self.request, self.kind = request, kind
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

    def ask(self, project, compute):
        """``(answer, whether it was computed for this very request)``."""
        global _number

        from . import store

        what, directory = json.dumps([self.kind, str(project["project_dir"])]), store.v2_dir(project)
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
                offered = _running.get(key)
                if offered is None:
                    if time.monotonic() >= self.computing_until:
                        raise NotInTime
                    _number += 1
                    mine = _running[key] = _Answer(_number, rights, self.person, first)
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
                self._compute(project, compute, key, mine, before)
                if self._rights(project) == rights:   # else they were changed meanwhile: it is computed for the new ones
                    self._taken(project, mine)
                    return mine.value, True
            files = at_rest.everything(directory)
            self._of_the_server()

    def _taken(self, project, answer):
        if page := _note.get():
            page.add(answer.note, lambda: self._rights(project), answer.rights)

    def _compute(self, project, compute, key, mine, before):
        """The answer for whoever asks here, whatever happens meanwhile. Others get it by ``_leaves`` alone."""
        from . import store

        note = mine.note
        token = _note.set(note)
        turn = False
        try:
            with record_wait.before_inspections(store.v2_dir(project)):
                while not (turn := _turns.acquire(timeout=LOOK)):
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
            with _guard:
                (_personal.add if note.personal else _personal.discard)((what, rights))
                place = what, rights, self.person if note.personal else None
                _kept.pop(place, None)
                if mine.whole and note.keep:
                    _kept[place] = mine
                    while len(_kept) > KEEP:
                        _kept.popitem(last=False)
                mine.done = True
                if _running.get(key) is mine:
                    del _running[key]
                _guard.notify_all()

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
