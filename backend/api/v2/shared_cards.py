"""What the first page says of one project, computed once for all who ask, and kept while nothing changes.

**Shared.** For one project and one set of rights at most one computation runs. Who comes meanwhile takes its answer when it
began after they asked, or from the very files that they see now; otherwise they wait for its end, and one of them computes
for all of them. So a page always holds what was written before it was asked for.

**Rights.** What a person may see decides which answer it is (``rights``). An answer that also depends on who asks says so
while it is computed (``personal``) and is given to nobody else.

**Kept.** An answer is kept together with the state of every file it was read from, of the jobs of the project and of the few
things that the service only knows by heart (``at_rest.everything``, ``about``). Each question compares that state first, in this
one place, so whatever writes makes the answer void, and no writer has to think of it. Time alone voids nothing. An answer that
time or something without a file can change is not kept (``not_kept``), or no longer than the moment at which it changes
(``until``). A kept answer is computed again after ``CHECK_AGAIN`` nevertheless, because the check of the models' files that is
part of it also reads their contents again after a while (``stored_results.SECONDS``).

**Not without a limit.** ``computing_until`` and ``waiting_until`` belong to the page: later than that nothing is begun or
waited for, and the project is named as not counted (``NotInTime``). When the client of a page is gone (``record_wait.gone``)
its computation ends at the next project (``Gone``).

**One walk.** Pages of one person that ask the same at the same time take one answer (``one_answer``), and no more than
``WALKS`` pages go through the projects at the same time: threads that only look at files would keep each other waiting."""
import json
import random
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
LOOK = .25                # a waiting page looks this often whether its client is still there

_guard = threading.Condition()
_kept = OrderedDict()     # (kind, project, rights, person or None) -> _Answer
_running = {}             # the same -> _Work
_personal = set()         # (kind, project, rights) whose answer was one person's when it was computed last
_turns = threading.BoundedSemaphore(AT_ONCE)
_walks = threading.BoundedSemaphore(WALKS)
_answers = {}             # (application, route, person, part of the list) -> _Work
_number = 0
_note = ContextVar("shared_card", default=None)


class NotInTime(Exception):
    """The page has no time left for this project. Nothing is said about its numbers."""


class Gone(ApiV2Error):
    """Nobody waits for the answer any more."""

    def __init__(self):
        super().__init__(503, "client_gone", "요청한 화면이 닫혀 계산을 중지했습니다.")


class _Note:
    def __init__(self):
        self.keep, self.until, self.personal, self.watch = True, float("inf"), False, False


class _Work:
    """One computation, for everybody who can take its answer."""

    def __init__(self, number, marks, still, person):
        self.number, self.marks, self.still, self.person = number, marks, still, person
        self.done, self.value, self.error, self.personal, self.page = False, None, None, False, None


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


def watched():
    """The answer that is computed now rests on a look of the change watch, which speaks for a few seconds only."""
    if note := _note.get():
        note.watch = True


def one_answer(request, question, wait, compute):
    """``compute()``, once for all requests of one person that ask the same ``question`` meanwhile. An answer that was begun
    before a request came is not given to it: what was written before the request has to be in it. So who comes while one is
    computed waits for its end, and the first of them computes for all of them. ``wait``: how long after it was asked for a
    page waits for others at most. Then it goes on by itself."""
    global _number

    actor = getattr(request.state, "team_actor", None)
    key = id(request.app), question, json.dumps(actor, sort_keys=True, default=str)
    me, limit = record_wait.current(), record_wait.began() + wait
    with _guard:
        _number += 1
        arrived = _number
        while (work := _answers.get(key)) is not None and time.monotonic() < limit:
            takes = work.number > arrived
            if takes and me and work.page:
                work.page.shared.append(me)   # it goes on for this page also when its own client leaves
            while not work.done and time.monotonic() < limit:
                _guard.wait(LOOK)
                if record_wait.gone():
                    raise Gone
            if takes and work.done and not isinstance(work.error, Gone):
                if work.error is not None:
                    raise work.error
                return work.value
        _number += 1
        mine = _Work(_number, None, False, None)
        mine.page = me
        _answers.setdefault(key, mine)
    walks = _walks.acquire(timeout=max(0, limit - time.monotonic()))
    try:
        mine.value = compute()
        return mine.value
    except BaseException as exc:
        mine.error = exc
        raise
    finally:
        if walks:
            _walks.release()
        with _guard:
            mine.done = True
            if _answers.get(key) is mine:
                del _answers[key]
            _guard.notify_all()


def forget():
    with _guard:
        _kept.clear()
        _personal.clear()


class Page:
    """What one request asks of all its projects, read once for all of them."""

    def __init__(self, request, kind, seconds, wait):
        from backend import release_gate
        from backend.engine.training_recipes import dense_cache

        began = record_wait.began()
        self.request, self.kind = request, kind
        self.computing_until, self.waiting_until = began + seconds, began + wait
        actor = getattr(request.state, "team_actor", None)
        self.actor, self.person = actor, (actor or {}).get("username", "process-token")
        self.jobs = at_rest.jobs()
        self.shut = not release_gate.automatic_pass() and not release_gate.line()
        self.common = at_rest.tree(dense_cache()), self.shut

    def _rights(self, project):
        from . import access, unstarted

        return json.dumps([bool(self.actor), access.effective_access(unstarted.roles(project), self.actor)], sort_keys=True)

    def _marks(self, project):
        from . import drift_watch, listed_use, routes, store

        directory, at = store.v2_dir(project), at_rest.now()
        files = at_rest.everything(directory)
        return (files, self.jobs.get(project["project_dir"], ()), self.common,
                len(routes.unlinked_inspections(self.request, project)), listed_use.changes(project),
                drift_watch.speaks(directory), at_rest.by_heart(directory)), at_rest.settled(files, at)

    def ask(self, project, compute):
        """``(answer, whether it was computed for this very request)``."""
        global _number

        rights = json.dumps([self.kind, str(project["project_dir"])]), self._rights(project)
        marks, still = self._marks(project)
        with _guard:
            _number += 1
            arrived = _number
        while True:
            check(self)
            with _guard:
                key = *rights, self.person if rights in _personal else None
                if (kept := _kept.get(key)) and kept.valid(marks):
                    _kept.move_to_end(key)
                    return kept.value, False
                work = _running.get(key)
                if work is None:
                    if time.monotonic() >= self.computing_until:
                        raise NotInTime
                    _number += 1
                    work = _running[key] = _Work(_number, marks, still, self.person)
                    mine = True
                else:
                    mine = False
                    takes = work.number > arrived or still and work.marks == marks
                    while not work.done:
                        if time.monotonic() >= self.waiting_until:
                            raise NotInTime
                        _guard.wait(LOOK)
                        if record_wait.gone():
                            raise Gone
                    if takes and not (work.personal and work.person != self.person) and not isinstance(
                            work.error, (NotInTime, Gone)):
                        if work.error is not None:
                            raise work.error
                        return work.value, False
            if mine:
                return self._compute(project, compute, key, rights, work), True
            # It began before this page asked, or it speaks to somebody else: one of those who waited computes next.
            marks, still = self._marks(project)

    def _compute(self, project, compute, key, rights, work):
        note = _Note()
        token = _note.set(note)
        turn = False
        try:
            while not (turn := _turns.acquire(timeout=LOOK)):
                check(self)
                if time.monotonic() >= self.computing_until:
                    raise NotInTime
            work.value = compute()
            work.personal = note.personal
        except BaseException as exc:
            work.error = exc
            raise
        finally:
            _note.reset(token)
            if turn:
                _turns.release()
            keep = (work.error is None and note.keep and self.shut and work.still
                    and not (note.watch and not work.marks[-1]) and not any(
                        state in ACTIVE for _, state in work.marks[1]))
            with _guard:
                (_personal.add if note.personal else _personal.discard)(rights)
                place = *rights, self.person if note.personal else None
                _kept.pop(place, None)
                if keep:
                    _kept[place] = _Answer(work.marks, work.value, note.until)
                    while len(_kept) > KEEP:
                        _kept.popitem(last=False)
                work.done = True
                if _running.get(key) is work:
                    del _running[key]
                _guard.notify_all()
        return work.value


class _Answer:
    def __init__(self, marks, value, changes):
        self.marks, self.value, self.changes, self.at = marks, value, changes, time.time()
        self.again = time.monotonic() + random.uniform(*CHECK_AGAIN)

    def valid(self, marks):
        # A clock that was set back does not lengthen the time for which the answer stands.
        return self.marks == marks and self.at <= time.time() < self.changes and time.monotonic() < self.again


def check(page):
    if record_wait.gone():
        raise Gone
