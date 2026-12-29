"""Shutdown can fall on either side of admission to a photo or job write."""

from contextlib import closing, contextmanager
import sqlite3
import threading

from fastapi.testclient import TestClient
import pytest

from backend import main
from backend.api.v2 import image_cache, inspection
from backend.tests.test_crosscheck_paths import until
from backend.tests.test_crosscheck_verdict import goodbad, model_pass, stand_in, upload


def service(tmp_path):
    app = main.create_app(project_dir=str(tmp_path / "projects"))
    return TestClient(app, headers={"X-Vision-Token": app.state.api_token})


def scored(root):
    with closing(sqlite3.connect(root / "run.sqlite")) as db:
        count = db.execute("select count(*) from photos where result is not null").fetchone()[0]
        assert db.execute("select coalesce(sum(n),0) from status_counts where processed").fetchone()[0] == count
        return count


def start(api):
    _, base, project = goodbad(api.app, api, "종료 직전 검사")
    run = upload(api, base, ["ng-part.png"])
    return inspection.home(project) / run.rsplit("/", 1)[1]


@pytest.mark.parametrize("write", ["photo", "complete"])
def test_a_write_refused_at_shutdown_is_resumed_at_start(tmp_path, monkeypatch, write):
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "state"))
    paused, resume = threading.Event(), threading.Event()
    answers = []

    def judge(name):
        answers.append(name)
        return model_pass(name)

    stand_in(monkeypatch, judge)
    root = None
    try:
        with service(tmp_path) as api:
            writes = api.app.state.inspection_writes
            store = writes.store

            @contextmanager
            def before_admission(jid, db=None):
                # After inference, the run connection receives the photo. The separate job
                # ledger is written only after that transaction and the final stop check.
                if answers and (db is not None) == (write == "photo"):
                    paused.set()
                    assert resume.wait(30)
                with store(jid, db):
                    yield

            monkeypatch.setattr(writes, "store", before_admission)
            root = start(api)
            assert paused.wait(30), f"{write} never reached the store"
        assert writes.shutdown.is_set()
        assert scored(root) == (0 if write == "photo" else 1)
    finally:
        resume.set()
        if root:
            until(lambda: root not in inspection._workers, 30)
    assert scored(root) == (0 if write == "photo" else 1)
    assert inspection.ledger().get(root.name).state == "running"
    assert answers == ["ng-part.png"]

    # No request for the inspection: only recovery at service start can launch the worker.
    with service(tmp_path):
        until(lambda: inspection.ledger().get(root.name).state == "completed", 30)
        until(lambda: root not in inspection._workers, 30)
        assert scored(root) == 1
        with closing(sqlite3.connect(root / "run.sqlite")) as db:
            assert db.execute("select json_extract(result,'$.verdict') from photos").fetchall() == [("NG",)]
        assert answers == ["ng-part.png"] * (2 if write == "photo" else 1)


@pytest.mark.parametrize("stuck", [False, True], ids=["finishes", "deadline"])
def test_shutdown_waits_only_until_the_deadline_for_an_admitted_write(tmp_path, monkeypatch, caplog, stuck):
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "state"))
    if stuck:
        monkeypatch.setattr(main, "INSPECTION_SHUTDOWN_SECONDS", 0)
    entered, resume = threading.Event(), threading.Event()
    begin = inspection.decision_records.begin_run_write
    worker = []

    def judge(name):
        worker.append(threading.current_thread())
        return model_pass(name)

    def writing(db, root):
        begin(db, root)
        if threading.current_thread() in worker:
            entered.set()
            assert resume.wait(30)

    stand_in(monkeypatch, judge)
    root = None
    try:
        with service(tmp_path) as api:
            writes = api.app.state.inspection_writes
            monkeypatch.setattr(inspection.decision_records, "begin_run_write", writing)
            if not stuck:
                # Release the worker only when shutdown actually waits for its transaction.
                wait = writes._changed.wait

                def waiting(timeout):
                    resume.set()
                    return wait(timeout)

                monkeypatch.setattr(writes._changed, "wait", waiting)
            root = start(api)
            assert entered.wait(30), "the photo transaction never began"
        assert writes.shutdown.is_set()
        assert resume.is_set() == (not stuck)
        assert scored(root) == (0 if stuck else 1)
        warning = f"Inspection {root.name} still writing at the shutdown deadline"
        assert (warning in caplog.text) == stuck
    finally:
        resume.set()
        if root:
            until(lambda: root not in inspection._workers, 30)
    # Even if a stuck disk comes back, no further write may begin.
    assert scored(root) == 1
    assert inspection.ledger().get(root.name).state == "running"


def test_a_prediction_cannot_publish_an_overlay_after_shutdown(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "state"))
    monkeypatch.setattr(main, "INSPECTION_SHUTDOWN_SECONDS", 0)
    entered, resume = threading.Event(), threading.Event()
    path = tmp_path / "overlay.png"

    def judge(name):
        entered.set()
        assert resume.wait(30)
        image_cache.write(path, b"overlay")
        return model_pass(name)

    stand_in(monkeypatch, judge)
    root = None
    try:
        with service(tmp_path) as api:
            root = start(api)
            assert entered.wait(30), "the model never received the photo"
        assert "still writing" not in caplog.text  # prediction alone is not a store
    finally:
        resume.set()
        if root:
            until(lambda: root not in inspection._workers, 30)
    assert not path.exists()
    assert scored(root) == 0
    assert inspection.ledger().get(root.name).state == "running"
    image_cache.write(path, b"other caller")
    assert path.read_bytes() == b"other caller"
