"""Run evaluations off-request and persist a pollable receipt when they exceed the wait.

An evaluation compares its photos with the record of the training first, which takes tens of milliseconds a photo. No
request of a page waits for that with many photos. Whoever needs a missing evaluation asks ``evaluated``, and only that
function decides: a page gets ``NotKnownYet`` with the one job that makes the evaluation, everyone else makes it at
once. The assistant measures for itself and keeps it in memory only. What a reader does with ``NotKnownYet``:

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
import hashlib
import itertools
import json
import logging
import sqlite3
import threading
import time
from typing import Literal
import uuid

from fastapi.responses import JSONResponse
from .one_press import Receipt
from pydantic import BaseModel

from . import record_wait
from . import listed_files, model_manifests, store
from .approval_revision import previewing
from .errors import ApiV2Error, NotKnownYet, not_found


class EvaluationPending(Receipt):
    id: str
    projectId: str
    kind: Literal["comparison","reevaluation","results","sheet"]
    state: Literal["running", "failed"]   # failed: only the repetition of a request whose job failed
    stage: Literal["waiting", "evaluating", "failed"]
    code: str | None = None
    error: str | None = None
    modelId: str | None = None
    progress: dict[str, int] | None = None


WAIT_SECONDS = 20
_workers = ThreadPoolExecutor(max_workers=4, thread_name_prefix="model-evaluation")
_instance = uuid.uuid4().hex


def _write(project, payload):
    with closing(sqlite3.connect(store.v2_dir(project) / "evaluation-jobs.sqlite")) as db:
        db.execute("CREATE TABLE IF NOT EXISTS receipts(id TEXT PRIMARY KEY, body TEXT)")
        db.execute("INSERT OR REPLACE INTO receipts VALUES(?,?)",
                   (payload["id"], json.dumps(dict(payload, instance=_instance))))
        # REPLACE assigns a fresh rowid on completion. Keep the latest 200 and all live work.
        db.execute("""DELETE FROM receipts WHERE rowid NOT IN
                      (SELECT rowid FROM receipts ORDER BY rowid DESC LIMIT 200)
                      AND CASE WHEN json_valid(CAST(body AS blob)) THEN
                          json_extract(body, '$.state') != 'running' OR json_extract(body, '$.instance') != ?
                      ELSE 1 END""", (_instance,))
        db.commit()


def asked_now(project):
    """The labels, photos and settings of this moment. They belong to what is asked: a request whose answer got lost is
    answered by what it calculated, and after a correction the same press is another question (R567)."""
    from . import approval_revision, one_press, photo_pages
    photos = hashlib.sha256()
    with photo_pages.connection(project) as db:
        db.execute("BEGIN")
        state, _ = photo_pages.metadata(db)
        for row in db.execute("""SELECT id,label,split,json_extract(body,'$.revision','$.sha256','$.groupKey','$.reviewed')
                                 FROM photos ORDER BY id"""):
            photos.update(repr(row).encode())
    return one_press.digest([photos.hexdigest(), approval_revision.measured(state)])


def comparison(request, project, kind, inputs, begin, now=lambda: None, models=()):
    """``now``: what the question is about beside its ``inputs``. ``models``: whose answer it is."""
    from . import one_press
    fields = one_press.stamp(request, kind, inputs)
    if not fields:
        return begin(None)
    with one_press.admission(fields["requestDigest"]):
        receipt = (one_press.digest([fields["requestDigest"], now()]), fields["inputDigest"])
        saved = previous(project, *receipt, models)
        return saved if saved is not None else begin(receipt)


def require_models(project, models):
    """A kept answer about a model is none any more when the model was deleted since. A deleted model keeps its row; an id
    without one was never a model that anybody deleted."""
    for mid in models:
        try:
            gone = store.job_entry(project, mid).get("deletedAt")
        except ApiV2Error as exc:
            if exc.status != 404:
                raise
            gone = False
        if gone:
            raise ApiV2Error(410, "request_item_deleted", "이 요청으로 평가한 모델이 삭제되어 평가 결과가 없습니다.")


def previous(project, number, fingerprint, models=()):
    from . import one_press
    try:
        view = status(project, "eval_" + number[:32], internal=True)
    except ApiV2Error as exc:
        if exc.status == 404:
            return None
        raise
    one_press.check(view.pop("inputDigest", None), fingerprint)
    require_models(project, models)
    if view["state"] == "done":
        return dict(view["result"], idempotentReplay=True)
    told = dict(id=view["id"], projectId=view["projectId"], kind=view["kind"], state="running", stage="waiting")
    if view["state"] == "failed":   # also one that a restart ended (``status``)
        told.update(state="failed", stage="failed", code=view.get("code", "evaluation_failed"),
                    error=view.get("error", "평가에 실패했습니다."))
    return JSONResponse(status_code=202, content=dict(told, idempotentReplay=True))


def status(project, jid, *, internal=False):
    path = store.v2_dir(project) / "evaluation-jobs.sqlite"
    if not path.is_file():
        raise not_found("작업")
    with closing(sqlite3.connect(path)) as db:
        row = db.execute("SELECT body FROM receipts WHERE id=?", (jid,)).fetchone()
    if not row:
        raise not_found("작업")
    view = json.loads(row[0])
    if not internal:
        view.pop("inputDigest", None)
    if view.pop("instance") != _instance and view["state"] == "running":
        view.update(state="failed", stage="failed", error="서버가 다시 시작되었습니다.")
    elif view["state"] == "running" and view["kind"] == "sheet":
        # A live count need not be fsynced every few hundred records. The
        # persisted receipt is enough to detect a restart and holds the final count.
        with _shared_lock:
            for work in _shared.values():
                if work.view["id"] == jid:
                    view["progress"] = work.view["progress"]
                    break
    return view


class Replaced(ApiV2Error):
    """A question about a sheet that gave way to a newer one of the same project."""


class _Work:
    """One evaluation. It gets a receipt as soon as someone stops waiting for it."""

    def __init__(self, project, kind, shared, ended=None):
        self.project, self.shared, self.ended = project, shared, ended
        self.future, self.guard, self.polling = Future(), threading.Lock(), False
        self.view = dict(id="eval_" + uuid.uuid4().hex, projectId=project["id"], kind=kind,
                         state="running", stage="waiting")

        self.fingerprint = None

    def _save(self, view):
        if self.fingerprint:
            view = dict(view, inputDigest=self.fingerprint)
        if isinstance(view.get("result"), BaseModel):
            view = dict(view, result=view["result"].model_dump(mode="json"))
        _write(self.project, view)

    def __call__(self, fn, args):
        # The context is a copy of the one that asked: this is neither its page nor its preview of the assistant.
        _page.set(None)
        _line.set(False)
        listed_files.leave()
        record_wait.background()
        previewing.set(False)
        try:
            with self.guard:
                self.view["stage"] = "evaluating"
                if self.polling:
                    self._save(self.view)
            with model_manifests.pin(self.project):
                result = fn(*args)
            self._leave(None)
            with self.guard:
                if self.polling or self.fingerprint:
                    self._save(dict(self.view, state="done", stage="done", result=result))
                self.future.set_result(result)
        except Exception as exc:
            if self.view["kind"] != "sheet" or not isinstance(exc, ApiV2Error):
                logging.getLogger(__name__).exception("Evaluation %s failed", self.view["id"])
            self._leave(exc)
            with self.guard:
                try:
                    if self.polling:
                        self._save(dict(self.view, state="failed", stage="failed",
                               code=getattr(exc,"code","evaluation_failed"),
                               error=getattr(exc,"message","평가에 실패했습니다.")))
                finally:
                    self.future.set_exception(exc)

    def _leave(self, exc):
        global _left
        ended, self.ended = self.ended, None   # once, also when the receipt of a finished job cannot be written
        if ended:
            ended()
        with _shared_lock:
            if _shared.get(self.shared) is self:
                del _shared[self.shared]
                _left += 1
                _failed.pop(self.shared, None)
                if self.view["kind"] != "sheet" and exc is not None and getattr(exc, "code", None) != "evaluation_files_changed":
                    _remember(self.project, self.shared, exc)

    def answer(self, wait):
        try:
            try:
                return self.future.result(timeout=wait)
            except TimeoutError:
                with self.guard:
                    if self.future.done():
                        return self.future.result()
                    return self._receipt()
        except Replaced:
            if wait is None or not self.polling:
                raise
            return JSONResponse(status_code=202, content=dict(self.view))   # the job says why it ended (``status``)

    def give_way(self):
        """A newer question of the project took its place before it began. Nothing was read for it."""
        error = Replaced(409, "evaluation_sheet_replaced", "같은 프로젝트에서 나중에 요청한 평가표를 먼저 계산합니다. "
                                                           "잠시 후 다시 요청하십시오.")
        with self.guard:
            try:
                _write(self.project, dict(self.view, state="failed", stage="failed", code=error.code, error=error.message))
                self.polling = True
            except (OSError, sqlite3.Error):
                logging.getLogger(__name__).exception("Evaluation %s has no receipt", self.view["id"])
            finally:
                self.future.set_exception(error)

    def _receipt(self):
        if not self.polling:
            self._save(self.view)
            self.polling = True
        return JSONResponse(status_code=202, content=dict(self.view))

    def receipt(self):
        """The job as an answer, also when it ended meanwhile: whoever gets it asks again."""
        with self.guard:
            if self.future.done() and not self.polling:
                self._save(dict(self.view, state="done", stage="done", result={}))
                return JSONResponse(status_code=202, content=dict(self.view))
            return self._receipt()


_shared, _shared_lock = {}, threading.Lock()
_left = 0   # how many jobs ended, under ``_shared_lock``: whoever read before the last of them looks again (``evaluated``)
# Failed results use the same keys as the requests that share them. A missing
# input cannot heal on a timer. Only its stamp, its model, or an explicit request
# can warrant another try. A transient engine failure can be retried later.
_failed = {}
AGAIN_SECONDS, ASKED_AGAIN_SECONDS = 60, 5


def _failure_marks(project, model_id, error):
    from .model_binding import folder
    root = folder(project, model_id)
    paths = (*getattr(error, "inputs", ()), root / "getitune-input.json", root / "test-source.json",
             root / "patchcore-input.json")
    try:
        marks = listed_files._marks(root)[0]
    except (ValueError, OSError, RuntimeError):
        marks = None
    return marks, tuple(model_manifests._stamp(path) for path in paths)


def _remember(project, key, exc):
    # Never hold the traceback of an inference (or the model in its locals).
    try:
        error = type(exc).__new__(type(exc))
        error.args = exc.args
        error.__dict__.update(vars(exc))
    except TypeError:
        error = RuntimeError(str(exc))
    if len(_failed) >= 1024:
        _failed.pop(next(iter(_failed)))
    _failed[key] = error, time.monotonic(), _failure_marks(project, key[1], error)


def _failure(project, key, page):
    record = _failed.get(key)
    if not record:
        return None
    error, at, marks = record
    if marks != _failure_marks(project, key[1], error):
        _failed.pop(key, None)
        return None
    waiting = page and page.waiting
    fixed = getattr(error, "code", None) in ("photo_integrity", "manifest_integrity", "evaluation_input_missing")
    delay = ASKED_AGAIN_SECONDS if waiting else float("inf") if fixed else AGAIN_SECONDS
    if time.monotonic() - at < delay:
        if page and page.looking:
            raise NotKnownYet(None, error)
        # Re-raising a single retained exception would accumulate traceback frames.
        clone = type(error).__new__(type(error))
        clone.args = error.args
        clone.__dict__.update(vars(error))
        raise clone
    return error


def run(project, kind, fn, *args, wait=None, ended=None, receipt=None):
    """``ended`` is called before anybody learns that the job is over, also when it failed before ``fn`` began."""
    work = _Work(project, kind, None, ended)
    if receipt:
        work.view["id"] = "eval_" + receipt[0][:32]
        work.fingerprint = receipt[1]
    try:
        _workers.submit(contextvars.copy_context().run, work, fn, args)
    except Exception as exc:
        work._leave(exc)
        raise ApiV2Error(503, "evaluation_start_failed", "평가를 시작하지 못했으니 다시 시도하십시오.") from exc
    return work.answer(WAIT_SECONDS if wait is None else wait)


# The ledger scan has one slot across projects. It never occupies an evaluator
# that a measurement or a line might need. A project has at most one question that
# runs and one that waits, and the project whose last turn is longest ago is next:
# whoever changes the period many times waits for that alone. Saving a sheet uses
# the numbers of its preview and never stands here.
_sheet_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="evaluation-sheet")
_waiting_sheets, _sheet_turns, _turns = {}, {}, itertools.count(1)   # by project, under ``_shared_lock``


def _next_sheet():
    with _shared_lock:
        project = min(_waiting_sheets, key=lambda name: _sheet_turns.get(name, 0))   # the earlier question of two
        work, context, make, arguments = _waiting_sheets.pop(project)
        _sheet_turns[project] = next(_turns)
    context.run(work, make, arguments)


def sheet(project, question, make, wait):
    key, earlier = ("sheet", question), None
    with _shared_lock:
        work = _shared.get(key)
        if work is None:
            work = _Work(project, "sheet", key)
            work.view["progress"] = {"read": 0}

            def progress(count):
                work.view["progress"] = {"read": count}

            if waits := _waiting_sheets.get(project["id"]):
                earlier = waits[0]
                _shared.pop(earlier.shared, None)
            else:
                _sheet_worker.submit(_next_sheet)
            _waiting_sheets[project["id"]] = work, contextvars.copy_context(), make, (work.view["id"], progress)
            _shared[key] = work
    if earlier:
        earlier.give_way()
    return work.answer(wait)


def results(project, model_id, shared, make):
    """The job that makes this evaluation: the one that runs, or a new one. Under ``_shared_lock``."""
    if work := _shared.get(shared):
        return work

    def keep():
        make()
        return dict(modelId=model_id)

    work = _Work(project, "results", shared)
    work.view["modelId"] = model_id   # a page that asked for two models gets two jobs, one after the other
    _workers.submit(contextvars.copy_context().run, work, keep, ())
    _shared[shared] = work
    return work


# ---------------------------------------------------------------- who asks

class _Page:
    """A request of a page. ``photos``: the photos of the evaluations it made itself, which are few in all."""

    def __init__(self, looking=False):
        self.photos, self.looking, self.waiting = 0, looking, False


_page = contextvars.ContextVar("page_request", default=None)
_line = contextvars.ContextVar("line_measurement", default=False)


@contextmanager
def for_line():
    """A line uses the recorded measurement, and never occupies its single slot to obtain one."""
    token = _line.set(True)
    try:
        yield
    finally:
        _line.reset(token)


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
                with record_wait.reading(scope) as page:
                    await page.answer(self.app, scope, receive, send)
            finally:
                _page.reset(token)


@contextmanager
def as_a_page():
    """For a thread of its own that reads what the pages show: it changes nothing and leaves an evaluation to a job, as they do."""
    from backend.api import read_requests

    from . import label_names
    reading, token = read_requests._reading.set(True), _page.set(_Page())
    try:
        with label_names.one_reading():
            yield
    finally:
        _page.reset(token)
        read_requests._reading.reset(reading)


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
        except Exception as exc:
            if getattr(exc, "code", None) == "evaluation_files_changed":
                raise
            answer = None   # kept in ``_failed``: ``read`` meets it where the evaluation would have failed
        return answer if isinstance(answer, JSONResponse) else read()


def in_a_job(project, model_id):
    """Whether an evaluation that is missing would not be made for this request itself."""
    page = _page.get()
    return page is not None and page.photos + model_manifests.compared(
        project, store.job_entry(project, model_id)) > model_manifests.MANY


def evaluated(project, model_id, what, have, make, *, job=None, together=None, aside=None):
    """The stored evaluation of a model, or what ``make`` returns. The one place that decides who makes it.

    ``have``: reads the stored one, None when there is none. ``make``: makes and stores it, so that ``have`` finds it.
    ``what``: which evaluation of the model it is, with the thresholds for one that depends on them. ``job``: what the
    job does when the answer to a page needs more than this one. ``aside``: makes it and stores nothing. A card or a tool of
    the assistant changes nothing and starts nothing (``read_form``), so it gets that one."""
    left = _left
    found = have()
    if found is not None:
        return found
    page = _page.get()
    if page is None and listed_files.active():
        raise NotKnownYet(None)
    if aside is not None and previewing.get():
        if listed_files.active() or page and page.looking and in_a_job(project, model_id):
            raise NotKnownYet(None)   # it only shows a state, under a lock
        return aside()
    if page is None and (together is None or not project.get("id")):
        return make()
    entry = store.job_entry(project, model_id)
    base = str(project["project_dir"]), model_id, entry.get("manifestDigest")
    if together and _line.get():
        # The same worker and failure as a page, even for one evaluation photo.
        # A synchronous measurement already running has the individual key.
        with _shared_lock:
            each, group = (*base, what), (*base, together)
            # (A job that ended since ``have`` was asked has stored it: the next photo of the line finds it.)
            if each not in _shared and group not in _shared and left == _left:
                try:
                    _failure(project, each, _Page(looking=True))
                    _failure(project, group, _Page(looking=True))
                except NotKnownYet:
                    pass
                else:
                    results(project, model_id, group, job or make)
        return dict(countsComplete=False, confidenceThreshold=what, inclusiveCutoff=True, perClass={})
    photos = model_manifests.compared(project, entry) if page else 0
    locked = store.project_lock(project)._is_owned()
    if page and (listed_files.active() or page.photos + photos > model_manifests.MANY or (together and locked)):
        shared = (*base, together or what)
        while True:
            with _shared_lock:
                if shared in _shared or left == _left:
                    failed = _failure(project, shared, page)
                    if page.waiting:
                        for each in together or (what,):
                            _failed.pop((*base, each), None)
                    raise NotKnownYet(results(project, model_id, shared, job or make), failed if page.looking else None)
                left = _left
            # The job can have ended between the look above and this lock: it is not made a second time. (Not looked at under
            # the lock: reading an evaluation can wait for a project whose request waits for this lock.)
            found = have()
            if found is not None:
                return found
    if page:
        page.photos += photos
    if together is None:
        return make()

    # A worker for the page can make two thresholds. Join the individual
    # measurement here even for a small page or a single inspection.
    key = (*base, what)
    with _shared_lock:
        _failure(project, key, page)
        current = _shared.get(key)
        if current is None:
            work = _shared[key] = _Work(project, "results", key)
    if current is not None:
        if locked:
            # Its publisher may be waiting for this very project lock.
            from backend.engine.training_files import MissingPicture
            raise MissingPicture("평가가 끝나지 않았습니다. 잠시 후 다시 시도하십시오.")
        current.future.result()
        found = have()
        if found is None:
            from backend.engine import model_files
            raise model_files.changed_during_evaluation()
        return found
    try:
        found = have()
        result = found if found is not None else make()
    except BaseException as exc:
        work.future.set_exception(exc)
        work._leave(exc if isinstance(exc, Exception) else None)
        raise
    work.future.set_result(result)
    work._leave(None)
    return result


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
        from backend.engine import model_files
        raise model_files.changed_during_evaluation()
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
