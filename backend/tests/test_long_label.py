"""An ordinary label request can meet a watch numbering a single new line verdict."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock

from backend.api.v2 import drift_watch, store
from backend.tests.test_card_ends_no_model_hold_2026_12_29 import Held, NEW, site  # noqa: F401


def test_label_while_numbering(site, opened_release, line_passes, monkeypatch):  # noqa: F811
    # Run the first look ourselves after the line has answered.
    monkeypatch.setattr(drift_watch, "tick", lambda *args, **kwargs: None)
    held = Held(site, monkeypatch)
    folder = store.v2_dir(held.project)
    began, resume = Event(), Event()
    lock = Lock()

    class Turn:
        def __enter__(self):
            lock.acquire()

        def __exit__(self, *args):
            lock.release()

        def locked(self):
            return lock.locked()

        def acquire(self, **kwargs):
            resume.set()  # Only when this request actually waits.
            return lock.acquire(**kwargs)

        def release(self):
            lock.release()

    ordered = drift_watch.ordered

    def suspended(db, directory):
        assert db.execute("select count(*) from mes.decisions").fetchone()[0] == 1
        began.set()
        assert resume.wait(10)
        ordered(db, directory)

    monkeypatch.setitem(drift_watch._numbering, str(folder), Turn())
    monkeypatch.setattr(drift_watch, "ordered", suspended)
    with ThreadPoolExecutor(1) as pool:
        job = pool.submit(drift_watch.number, folder)
        try:
            assert began.wait(10)
            response = held.api.post(held.base + "/labels", json=dict(name=NEW))
            assert response.status_code == 201, response.text
            assert resume.is_set()
        finally:
            resume.set()
            job.result(10)
    assert store.read_state(held.project)["labels"].count(NEW) == 1
