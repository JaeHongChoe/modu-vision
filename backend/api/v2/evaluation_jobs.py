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


def run(project, kind, fn, *args):
    future = Future()
    guard = threading.Lock()
    polling = False
    view = dict(id="eval_" + uuid.uuid4().hex, projectId=project["id"], kind=kind,
                state="running", stage="waiting")

    def work():
        try:
            with guard:
                view["stage"] = "evaluating"
                if polling:
                    _write(project, view)
            with model_manifests.pin(project):
                result = fn(*args)
            with guard:
                if polling:
                    _write(project, dict(view, state="done", stage="done", result=result))
                future.set_result(result)
        except Exception as exc:
            with guard:
                try:
                    if polling:
                        _write(project, dict(view, state="failed", stage="failed",
                               code=getattr(exc,"code","evaluation_failed"),
                               error=getattr(exc,"message","평가에 실패했습니다.")))
                finally:
                    future.set_exception(exc)

    _workers.submit(contextvars.copy_context().run, work)
    try:
        return future.result(timeout=WAIT_SECONDS)
    except TimeoutError:
        with guard:
            if future.done():
                return future.result()
            _write(project, view)
            polling = True
            return JSONResponse(status_code=202, content=view)
