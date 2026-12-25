"""Run evaluations off-request and persist a pollable receipt when they exceed the wait."""
from concurrent.futures import Future, ThreadPoolExecutor, TimeoutError
from contextlib import closing
import contextvars
import json
import sqlite3
import threading
import uuid

from fastapi.responses import JSONResponse

from . import model_manifests, store
from .errors import not_found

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

    def __init__(self, project, kind, shared):
        self.project, self.shared = project, shared
        self.future, self.guard, self.polling = Future(), threading.Lock(), False
        self.view = dict(id="eval_" + uuid.uuid4().hex, projectId=project["id"], kind=kind,
                         state="running", stage="waiting")

    def __call__(self, fn, args):
        try:
            with self.guard:
                self.view["stage"] = "evaluating"
                if self.polling:
                    _write(self.project, self.view)
            with model_manifests.pin(self.project):
                result = fn(*args)
            self._leave()
            with self.guard:
                if self.polling:
                    _write(self.project, dict(self.view, state="done", stage="done", result=result))
                self.future.set_result(result)
        except Exception as exc:
            self._leave()
            with self.guard:
                try:
                    if self.polling:
                        _write(self.project, dict(self.view, state="failed", stage="failed",
                               code=getattr(exc,"code","evaluation_failed"),
                               error=getattr(exc,"message","평가에 실패했습니다.")))
                finally:
                    self.future.set_exception(exc)

    def _leave(self):
        with _shared_lock:
            if _shared.get(self.shared) is self:
                del _shared[self.shared]

    def answer(self, wait):
        try:
            return self.future.result(timeout=wait)
        except TimeoutError:
            with self.guard:
                if self.future.done():
                    return self.future.result()
                if not self.polling:
                    _write(self.project, self.view)
                    self.polling = True
                return JSONResponse(status_code=202, content=dict(self.view))


_shared, _shared_lock = {}, threading.Lock()


def run(project, kind, fn, *args, shared=None, wait=None):
    """``shared``: who asks for the same evaluation while it runs waits for that one."""
    with _shared_lock:
        work = _shared.get(shared) if shared else None
        if work is None:
            work = _Work(project, kind, shared)
            if shared:
                _shared[shared] = work
            _workers.submit(contextvars.copy_context().run, work, fn, args)
    return work.answer(WAIT_SECONDS if wait is None else wait)


RESULTS_WAIT_SECONDS = 5


def results(request, project, model_id, evaluate):
    """The evaluation of a model with many photos, before its results are read: None when it is there, or the receipt
    of the job that compares the photos with the record of the training and evaluates. No page waits for that."""
    def work():
        evaluate()
        return dict(modelId=model_id)

    done = run(project, "results", work, shared=(project["project_dir"], model_id), wait=RESULTS_WAIT_SECONDS)
    return done if isinstance(done, JSONResponse) else None
