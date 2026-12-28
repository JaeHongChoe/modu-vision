"""Run evaluations off-request and persist a pollable receipt when they exceed the wait.

An evaluation compares its photos with the record of the training first, which takes tens of milliseconds a photo. No
request of a page waits for that with many photos. Whoever needs a missing evaluation asks ``evaluated``, and only that
function decides: a page gets ``NotKnownYet`` with the one job that makes the evaluation, everyone else makes it at
once. What a reader does with ``NotKnownYet``:

- It only shows a state (``only_looking``): it says that the state is not known, and after a job that failed that the
  passes are held, until an evaluation is there.
- A list (``listed_files``) leaves even a small one to the job. While it does not know the files of a model yet, it
  starts none.
- A person waits for the answer (``answered``): five seconds, then the receipt of the job.
- Every other page: the receipt of the job, from the handler of ``errors``.
- A thread behind a page is no page (``behind_the_page``) or waits for the job (``after_its_job``).
"""
from concurrent import futures
from concurrent.futures import Future, ThreadPoolExecutor, TimeoutError
from contextlib import closing, contextmanager
import contextvars
import json
import logging
import sqlite3
import threading
import time
from typing import Literal
import uuid

from fastapi.responses import JSONResponse
from pydantic import BaseModel

from . import record_wait
from . import listed_files, model_manifests, store
from .approval_revision import previewing
from .errors import NotKnownYet, not_found


class EvaluationPending(BaseModel):
    id: str
    projectId: str
    kind: Literal["comparison","reevaluation","results"]
    state: Literal["running"]
    stage: Literal["waiting", "evaluating"]
    modelId: str | None = None


WAIT_SECONDS = 20
_workers = ThreadPoolExecutor(max_workers=4, thread_name_prefix="model-evaluation")
_instance = uuid.uuid4().hex


def _write(project, payload):
    with closing(sqlite3.connect(store.v2_dir(project) / "evaluation-jobs.sqlite")) as db:
        db.execute("CREATE TABLE IF NOT EXISTS receipts(id TEXT PRIMARY KEY, body TEXT)")
        db.execute("INSERT OR REPLACE INTO receipts VALUES(?,?)",
                   (payload["id"], json.dumps(dict(payload, instance=_instance))))
        db.commit()


def status(project, jid):
    path = store.v2_dir(project) / "evaluation-jobs.sqlite"
    if not path.is_file():
        raise not_found("작업")
    with closing(sqlite3.connect(path)) as db:
        row = db.execute("SELECT body FROM receipts WHERE id=?", (jid,)).fetchone()
    if not row:
        raise not_found("작업")
    view = json.loads(row[0])
    if view.pop("instance") != _instance and view["state"] == "running":
        view.update(state="failed", stage="failed", error="서버가 다시 시작되었습니다.")
    return view


class _Work:
    """One evaluation. It gets a receipt as soon as someone stops waiting for it."""

    def __init__(self, project, kind, shared, ended=None):
        self.project, self.shared, self.ended = project, shared, ended
        self.future, self.guard, self.polling = Future(), threading.Lock(), False
        self.view = dict(id="eval_" + uuid.uuid4().hex, projectId=project["id"], kind=kind,
                         state="running", stage="waiting")

    def __call__(self, fn, args):
        # The context is a copy of the one that asked: this is neither its page nor its preview of the assistant.
        _page.set(None)
        listed_files.leave()
        record_wait.background()
        previewing.set(False)
        try:
            with self.guard:
                self.view["stage"] = "evaluating"
                if self.polling:
                    _write(self.project, self.view)
            with model_manifests.pin(self.project):
                result = fn(*args)
            self._leave(None)
            with self.guard:
                if self.polling:
                    _write(self.project, dict(self.view, state="done", stage="done", result=result))
                self.future.set_result(result)
        except Exception as exc:
            logging.getLogger(__name__).exception("Evaluation %s failed", self.view["id"])
            self._leave(exc)
            with self.guard:
                try:
                    if self.polling:
                        _write(self.project, dict(self.view, state="failed", stage="failed",
                               code=getattr(exc,"code","evaluation_failed"),
                               error=getattr(exc,"message","평가에 실패했습니다.")))
                finally:
                    self.future.set_exception(exc)

    def _leave(self, exc):
        ended, self.ended = self.ended, None   # once, also when the receipt of a finished job cannot be written
        if ended:
            ended()
        with _shared_lock:
            if _shared.get(self.shared) is self:
                del _shared[self.shared]
                _failed.pop(self.shared, None)
                if exc is not None:
                    _failed[self.shared] = exc, time.monotonic()

    def answer(self, wait):
        try:
            return self.future.result(timeout=wait)
        except TimeoutError:
            with self.guard:
                if self.future.done():
                    return self.future.result()
                return self._receipt()

    def _receipt(self):
        if not self.polling:
            _write(self.project, self.view)
            self.polling = True
        return JSONResponse(status_code=202, content=dict(self.view))

    def receipt(self):
        """The job as an answer, also when it ended meanwhile: whoever gets it asks again."""
        with self.guard:
            if self.future.done() and not self.polling:
                _write(self.project, dict(self.view, state="done", stage="done", result={}))
                return JSONResponse(status_code=202, content=dict(self.view))
            return self._receipt()


_shared, _shared_lock = {}, threading.Lock()
# What was evaluated -> why it ended, and when. A page that asks every few seconds starts it again once a minute.
_failed = {}
AGAIN_SECONDS, ASKED_AGAIN_SECONDS = 60, 5


def run(project, kind, fn, *args, wait=None, ended=None):
    """``ended`` is called before anybody learns that the job is over, also when it failed before ``fn`` began."""
    work = _Work(project, kind, None, ended)
    _workers.submit(contextvars.copy_context().run, work, fn, args)
    return work.answer(WAIT_SECONDS if wait is None else wait)


def results(project, model_id, shared, make):
    """The job that makes this evaluation: the one that runs, or a new one. Under ``_shared_lock``."""
    if work := _shared.get(shared):
        return work

    def keep():
        make()
        return dict(modelId=model_id)

    work = _shared[shared] = _Work(project, "results", shared)
    work.view["modelId"] = model_id   # a page that asked for two models gets two jobs, one after the other
    _workers.submit(contextvars.copy_context().run, work, keep, ())
    return work


# ---------------------------------------------------------------- who asks

class _Page:
    """A request of a page. ``photos``: the photos of the evaluations it made itself, which are few in all."""

    def __init__(self, looking=False):
        self.photos, self.looking, self.waiting = 0, looking, False


_page = contextvars.ContextVar("page_request", default=None)


class PageRequests:
    """Every GET of the product is a request of a page: it changes nothing, so its answer may be a job."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/api/v2/"):
            return await self.app(scope, receive, send)
        from . import label_names
        with label_names.one_reading():
            if scope["method"] != "GET":
                return await self.app(scope, receive, send)
            token = _page.set(_Page())
            try:
                with record_wait.reading(scope):
                    await self.app(scope, receive, send)
            finally:
                _page.reset(token)


@contextmanager
def only_looking():
    """For a reader that shows the state of a project beside other things, in the answer to a change as well. It gets
    ``NotKnownYet`` for an evaluation that failed, too, with the error in ``failed``."""
    page = _Page(looking=True)
    if asked := _page.get():
        page.photos = asked.photos
    token = _page.set(page)
    try:
        yield
    finally:
        _page.reset(token)
        if asked:
            asked.photos = page.photos


def for_a_page():
    return _page.get() is not None


def behind_the_page():
    """The context for a thread that a request starts and does not wait for. It is no page: an inspection that a look
    at its page starts again makes the evaluation it needs."""
    context = contextvars.copy_context()
    context.run(_page.set, None)
    context.run(listed_files.leave)
    context.run(record_wait.background)
    return context


def after_its_job(read):
    """What ``read`` returns, for work behind a page that must not evaluate beside the job of the pages: it starts or
    joins that job and waits for its end."""
    token = _page.set(_Page())
    try:
        try:
            return read()
        except NotKnownYet as pending:
            futures.wait([pending.work.future])
            return read()
    finally:
        _page.reset(token)


RESULTS_WAIT_SECONDS = 5


def answered(read):
    """The answer to a person who waits for this evaluation: what ``read`` returns, or the receipt of the job when it
    is not there after five seconds. A failure is what ``read`` makes of it."""
    if page := _page.get():
        page.waiting = True
    try:
        return read()
    except NotKnownYet as pending:
        try:
            answer = pending.work.answer(RESULTS_WAIT_SECONDS)
        except Exception:
            answer = None   # kept in ``_failed``: ``read`` meets it where the evaluation would have failed
        return answer if isinstance(answer, JSONResponse) else read()


def in_a_job(project, model_id):
    """Whether an evaluation that is missing would not be made for this request itself."""
    page = _page.get()
    return page is not None and page.photos + model_manifests.compared(
        project, store.job_entry(project, model_id)) > model_manifests.MANY


def evaluated(project, model_id, what, have, make, *, job=None):
    """The stored evaluation of a model, or what ``make`` returns. The one place that decides who makes it.

    ``have``: reads the stored one, None when there is none. ``make``: makes and stores it, so that ``have`` finds it.
    ``what``: which evaluation of the model it is, with the thresholds for one that depends on them. ``job``: what the
    job does when the answer to a page needs more than this one."""
    found = have()
    if found is not None:
        return found
    page = _page.get()
    if page is None:
        if listed_files.active():
            raise NotKnownYet(None)
        return make()
    entry = store.job_entry(project, model_id)
    photos = model_manifests.compared(project, entry)
    if page.photos + photos <= model_manifests.MANY and not listed_files.active():   # a list runs no model itself
        page.photos += photos
        return make()
    shared = str(project["project_dir"]), model_id, entry.get("manifestDigest"), what
    with _shared_lock:
        found = have()   # a job may have ended since the first look
        if found is not None:
            return found
        failed, at = _failed.get(shared, (None, 0))
        if failed and time.monotonic() - at < (ASKED_AGAIN_SECONDS if page.waiting else AGAIN_SECONDS):
            if page.looking:
                raise NotKnownYet(None, failed)
            raise failed
        raise NotKnownYet(results(project, model_id, shared, job or make), failed if page.looking else None)


# ---------------------------------------------------------------- evaluations that belong to no file of the model

def basis(project, model_id):
    """What an evaluation rests on. Changes with the record of the training and with every file of the model."""
    from . import model_binding
    from backend.engine import model_files
    held = model_files.bundle(model_binding.folder(project, model_id))
    files = held.digest if held is not None else model_binding.fingerprint(project, model_id)
    return files and json.dumps([store.job_entry(project, model_id).get("manifestDigest"), files])


def kept(project, model_id, threshold):
    """An evaluation that ``keep`` stored for the model as its files are now, or None."""
    path = store.v2_dir(project) / "evaluation-jobs.sqlite"
    if not path.is_file():
        return None
    with closing(sqlite3.connect(path)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='kept'").fetchone():
            return None
        row = db.execute("SELECT basis, body FROM kept WHERE model=? AND threshold=?", (model_id, threshold)).fetchone()
    if not row:
        return None
    now = basis(project, model_id)
    if now is None and listed_files.active():
        from . import model_binding
        if listed_files.awaited(model_binding.folder(project, model_id)):
            raise NotKnownYet(None)   # neither "none" nor a reason to evaluate again
    if row[0] == now:
        from . import stored_results
        return stored_results.kept_detector(project, row[1], threshold)
    return None


def keep(project, model_id, threshold, evaluation, noted):
    """Store an evaluation that must not become a file of the model: its identity is recorded without one.

    ``noted``: the ``basis`` from before the evaluation read the first file of the model. An evaluation whose model
    changed meanwhile belongs to neither and is not stored."""
    if not noted or noted != basis(project, model_id):
        return
    with closing(sqlite3.connect(store.v2_dir(project) / "evaluation-jobs.sqlite")) as db:
        db.execute("CREATE TABLE IF NOT EXISTS kept(model TEXT, threshold REAL, basis TEXT, body TEXT, "
                   "PRIMARY KEY(model, threshold))")
        db.execute("DELETE FROM kept WHERE model=? AND basis<>?", (model_id, noted))
        db.execute("INSERT OR REPLACE INTO kept VALUES(?,?,?,?)", (model_id, threshold, noted, json.dumps(evaluation)))
        db.commit()


def forget(project, model_id):
    """The files of this model are deleted."""
    path = store.v2_dir(project) / "evaluation-jobs.sqlite"
    if path.is_file():
        with closing(sqlite3.connect(path)) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='kept'").fetchone():
                db.execute("DELETE FROM kept WHERE model=?", (model_id,))
                db.commit()
