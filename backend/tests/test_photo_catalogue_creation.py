"""A new project's photo catalogue appears whole: another connection finds all of its tables or none of them."""
import json
import sqlite3
import threading
from contextlib import closing

import pytest

from backend.api.v2 import photo_pages, store

STATEMENTS = [text.strip() for text in photo_pages.SCHEMA.split(";") if text.strip()]
TRIGGERS = {"meta_stale", "meta_revision"}  # every write of the project state is checked by them
PHOTO = dict(added_at=1.0, label=None, split=None, sha256="0" * 64, file="a.png", original_filename="a.png")


def new_project(folder, photos=()):
    project = dict(id="abcd1234", task="classification", project_dir=str(folder), classes=["ok", "ng"])
    store.init_project(project)
    if photos:
        path = store.state_file(project)
        state = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps(dict(state, photos={pid: PHOTO for pid in photos})), encoding="utf-8")
    return project


def half_made(folder, statements):
    project = new_project(folder, ["p_1"])
    with closing(sqlite3.connect(store.v2_dir(project) / "catalog.sqlite")) as db:
        for statement in STATEMENTS[:statements]:
            db.execute(statement)
    return project


def opened(project):
    with photo_pages.connection(project) as db:
        photo_pages.metadata(db)
        return sorted(photo_pages.records(db, "photos")), sorted(photo_pages.records(db, "jobs"))


def names(project):
    with closing(sqlite3.connect(store.v2_dir(project) / "catalog.sqlite")) as db:
        return {name for name, in db.execute("select name from sqlite_master where name not like 'sqlite_%'")}


class Lock:
    """The project's lock, which also says when a thread has to wait for it."""

    def __init__(self, waits):
        self.lock, self.waits = threading.RLock(), waits

    def __enter__(self):
        if not self.lock.acquire(blocking=False):
            self.waits()
            self.lock.acquire()

    def __exit__(self, *_):
        self.lock.release()


def open_twice(project, monkeypatch, step):
    """Open the project; when the first connection reaches statement `step`, open it a second time.

    The first goes on only once the second has finished or waits for the project's lock, so the order never depends
    on time. Returns what the second connection got, or None when the first has fewer statements.
    """
    settled, result, second = threading.Event(), [], []

    def other():
        try:
            result.append(opened(project))
        except Exception as error:
            result.append(error)
        settled.set()

    def reached(_):
        count[0] += 1
        if count[0] == step:
            second.append(threading.Thread(target=other, daemon=True))
            second[0].start()
            assert settled.wait(60)

    def connect(*args, **kw):
        db = real(*args, **kw)
        if threading.current_thread() is first:
            db.set_trace_callback(reached)
        return db

    count, first, real, lock = [0], threading.current_thread(), sqlite3.connect, Lock(settled.set)
    with monkeypatch.context() as patch:
        patch.setattr(store, "project_lock", lambda _: lock)
        patch.setattr(sqlite3, "connect", connect)
        opened(project)
        if not second:
            return None
        second[0].join(60)
        assert not second[0].is_alive()
    return result[0]


def test_a_second_connection_never_reads_a_missing_table(tmp_path, monkeypatch):
    seen = {}
    step = 1
    while (got := open_twice(new_project(tmp_path / str(step), ["p_1"]), monkeypatch, step)) is not None:
        seen[step] = got
        step += 1
    assert len(seen) > len(STATEMENTS)
    assert {step: got for step, got in seen.items() if got != (["p_1"], [])} == {}


@pytest.mark.parametrize("made", range(len(STATEMENTS) + 1))
def test_a_catalogue_left_half_made_is_completed_when_the_project_is_opened(tmp_path, made):
    """What a process that stopped between two statements left behind in earlier versions."""
    project = half_made(tmp_path, made)
    assert opened(project) == (["p_1"], [])
    assert TRIGGERS | {text.split("(")[0].split(" ON ")[0].split()[-1] for text in STATEMENTS} <= names(project)


@pytest.mark.parametrize("made", [1, len(STATEMENTS)])
def test_a_card_that_may_not_write_refuses_a_half_made_catalogue(tmp_path, made):
    project = half_made(tmp_path, made)
    with pytest.raises(store.ApiV2Error) as refused, photo_pages.preview_connection(project) as db:
        photo_pages.metadata(db)
    assert refused.value.code == "catalog_unavailable"


def test_completing_a_catalogue_keeps_the_photos_it_already_holds(tmp_path):
    project = new_project(tmp_path, ["p_1"])
    opened(project)
    with closing(sqlite3.connect(store.v2_dir(project) / "catalog.sqlite")) as db, db:
        db.executescript("drop index pending_jobs; drop trigger meta_stale; drop trigger meta_revision;")
        photo_pages.insert_photos(db, dict(p_2=PHOTO))
    assert opened(project) == (["p_1", "p_2"], [])
    assert {"pending_jobs", *TRIGGERS} <= names(project)


def test_a_creation_that_fails_leaves_nothing_behind(tmp_path, monkeypatch):
    project = new_project(tmp_path, ["p_1"])

    def stop(*_):
        raise sqlite3.OperationalError("disk I/O error")

    with monkeypatch.context() as patch:
        patch.setattr(photo_pages, "write_metadata", stop)
        with pytest.raises(sqlite3.OperationalError):
            opened(project)
    assert names(project) == set()
    assert opened(project) == (["p_1"], [])
