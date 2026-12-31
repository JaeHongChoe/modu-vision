"""What the first pages after a start show, computed while the server starts.

After a start nothing is kept. The first pages would compute the projects themselves, each of them for as long as a page may,
and every other request would wait for the processor meanwhile. So one thread begins with it as soon as a project has had
its own start (``inspection.start_project``), and asks as the pages do (``shared_cards.Page``): what it finds leaves by the
same way, for the same rights, and only while nothing was written since.

It goes over the projects once. Whatever changes later is computed for the page that asks. No page and no start waits for
this thread, and a project that cannot be read here is told by the page that meets it."""
import heapq
import logging
import threading
import time
from collections import deque
from itertools import count

from . import at_rest

WAIT = at_rest.SETTLED / 1e9 + .5   # seconds after a start wrote in the project: before, nobody could keep the answer
AGAIN = 1.                          # after so long a project is asked again that was not at rest (``_at_rest``)
TRIES = 20                          # and so many times
READ_SECONDS = 2.                   # so long the files of one project are waited for


KINDS = "projects", "home", "today"


class FirstFigures:
    def __init__(self, app):
        self.app, self.stop = app, app.state.inspection_shutdown
        self.due, self.more, self.number = [], threading.Condition(), count()
        self.later = deque(), deque()   # (project, kinds, people): what waits until no project is due
        self.whole = False              # every project has had its start

    def add(self, directory, tries=TRIES, wait=WAIT):
        with self.more:
            heapq.heappush(self.due, (time.monotonic() + wait, next(self.number), directory, tries))
            self.more.notify()

    def end(self):
        with self.more:
            self.whole = True
            self.more.notify()

    def _next(self):
        """``(project, kinds, people, tries)``: a project that is due, else what was put off, None when nothing is left or the
        service stops."""
        while not self.stop.is_set():
            with self.more:
                wait = self.due[0][0] - time.monotonic() if self.due else .5
                if self.due and wait <= 0:
                    _, _, directory, tries = heapq.heappop(self.due)
                    return directory, KINDS[:1], None, tries
                for waiting in self.later:
                    if waiting:
                        return *waiting.popleft(), 0
                if not self.due and self.whole:
                    return None
                self.more.wait(min(wait, .5))
        return None

    def run(self):
        accounts = getattr(self.app.state, "team_accounts", None)
        while one := self._next():
            directory, kinds, people, tries = one
            try:
                if tries and not self._at_rest(directory):
                    self.add(directory, tries - 1, AGAIN)
                    continue
                if people is None:
                    # The list has the shortest time to answer, so it comes first for every project, and who may see
                    # everything before those who have other rights.
                    people = accounts.users(enabled_only=True) if accounts else [None]
                    people.sort(key=lambda person: not person or not person["administrator"])
                    self.later[0].append((directory, KINDS[1:], people[:1]))
                    self.later[1].append((directory, KINDS, people[1:]))
                    people = people[:1]
                self._read(directory, kinds, people)
            except Exception:
                logging.getLogger(__name__).debug("No first figures of %s", directory.name, exc_info=True)

    @staticmethod
    def _at_rest(directory):
        """Can an answer be kept that is computed now? What the change watch says of the project is part of it, and it speaks
        for a project from its second look on, which finds the ledger as the first one left it."""
        from . import drift_watch

        at, folder = at_rest.now(), directory / "v2"
        return at_rest.settled(at_rest.records(folder), at) and (
            drift_watch.speaks(folder) or not (folder / at_rest.LEDGER).exists())

    def _read(self, directory, kinds, people):
        from backend.api.routes_project import _load_project_unfenced
        from starlette.requests import Request

        from . import evaluation_jobs, home_summary, paging, record_wait, review_queue, routes, shared_cards, store

        done = set()
        for actor in people:
            if self.stop.is_set():
                return
            with evaluation_jobs.as_a_page(), store.one_reading(), record_wait.patiently(directory / "v2", READ_SECONDS):
                project = paging.listed(_load_project_unfenced(directory, listed=True))
                rights = shared_cards._rights(actor, project)
                if rights in done:
                    continue
                done.add(rights)
                request = Request(dict(type="http", method="GET", path="", query_string=b"", app=self.app, headers=[], path_params={},
                                       state=dict(team_actor=actor, team_accounts=self.app.state.team_accounts) if actor else {}))
                reads = dict(projects=lambda: routes._list_card(request, project, actor),
                             home=lambda: home_summary.card(project, actor),
                             today=lambda: review_queue.today_card(request, project))
                for kind in kinds:
                    page = shared_cards.Page(request, kind, READ_SECONDS, READ_SECONDS)
                    page.patient = True
                    try:
                        page.ask(project, reads[kind])
                    except Exception:   # the page that meets the project says what is wrong with it
                        logging.getLogger(__name__).debug("No first figures of %s (%s)", directory.name, kind, exc_info=True)


def begin(app):
    """Called before the projects are started. ``add`` each of them after its start, and ``end`` after the last."""
    from .decision_records import background

    figures = FirstFigures(app)
    thread = threading.Thread(target=figures.run, name="FirstFigures", daemon=True)
    thread.start()
    background(app, thread)
    return figures
