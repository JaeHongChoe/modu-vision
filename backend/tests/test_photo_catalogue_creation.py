"""A new project's photo catalogue appears whole: another connection finds all of its tables or none of them."""
import json
import sqlite3
import threading
from contextlib import closing

import pytest

from backend.api.v2 import decision_records, photo_pages, store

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


def telling(event):
    """A connection class that sets `event` when it has to wait for another connection's transaction."""
    class Telling(sqlite3.Connection):
        def executescript(self, script):
            try:
                return super().executescript(script)
            except sqlite3.OperationalError as error:
                if "locked" in str(error):
                    event.set()
                raise

    return Telling


def open_twice(project, monkeypatch, step):
    """Open the project; when the first connection reaches statement `step`, open it a second time.

    The first goes on only once the second has finished or waits for the first's transaction, so the order never
    depends on time. Returns what the second connection got, or None when the first has fewer statements.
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
        if threading.current_thread() is not first:
            return real(*args, factory=telling(settled), **kw)
        db = real(*args, **kw)
        db.set_trace_callback(reached)
        return db

    count, first, real = [0], threading.current_thread(), sqlite3.connect
    with monkeypatch.context() as patch:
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

    def stop(*_, **__):
        raise sqlite3.OperationalError("disk I/O error")

    with monkeypatch.context() as patch:
        patch.setattr(photo_pages, "write_metadata", stop)
        with pytest.raises(sqlite3.OperationalError):
            opened(project)
    assert names(project) == set()
    assert opened(project) == (["p_1"], [])


# ---- the order of locks: the project lock, then the ledger, then the catalogue

OLDER = dict(
    triggers=("classification", "drop trigger meta_stale; drop trigger meta_revision;"),
    inputs=("classification", "drop index photo_input_issues;"),
    boxes=("detection", "update meta set counts=json_remove(counts, '$.reviewedBoxesPerClass');"),
)


def older_project(folder, kind):
    """A project as an earlier version left it: its first open has a step of the upgrade to carry out."""
    task, script = OLDER[kind]
    project = dict(new_project(folder), task=task)
    opened(project)
    with closing(sqlite3.connect(store.v2_dir(project) / "catalog.sqlite")) as db:
        assert db.execute("select counts from meta").fetchone()
        db.executescript(script)
    return project


def ledger(project):
    return decision_records.connection(store.v2_dir(project))


def run_together(*parts):
    """Run each part in a thread of its own; what one of them raised is raised here."""
    failed = []

    def guarded(part):
        try:
            part()
        except BaseException as error:
            failed.append(error)

    threads = [threading.Thread(target=guarded, args=(part,), daemon=True) for part in parts]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    assert not any(thread.is_alive() for thread in threads)
    if failed:
        raise failed[0]


@pytest.mark.parametrize("kind", OLDER)
def test_a_ledger_write_opens_an_older_project_while_another_thread_waits_for_that_ledger(tmp_path, kind):
    """The first open after an upgrade can come from inside a ledger write. The project lock's owner waits for it."""
    project = older_project(tmp_path, kind)
    writing, locked, order = threading.Event(), threading.Event(), []

    def writer():
        with ledger(project) as db:
            db.execute("begin immediate")
            writing.set()
            assert locked.wait(60)
            store.metadata(project)
            order.append("opened")

    def owner():
        assert writing.wait(60)
        with store.project_lock(project):
            locked.set()
            with ledger(project) as db:
                db.execute("begin immediate")
                order.append("ledger")

    run_together(writer, owner)
    assert order == ["opened", "ledger"]


@pytest.mark.parametrize("kind", OLDER)
def test_the_owner_of_the_project_lock_can_wait_for_a_thread_that_opens_an_older_project(tmp_path, kind):
    """An inspection's own upgrade runs in a worker thread and reads the project; requests wait for it (ensure)."""
    project = older_project(tmp_path, kind)
    other = threading.Thread(target=store.metadata, args=(project,), daemon=True)
    with store.project_lock(project):
        other.start()
        other.join(20)
        assert not other.is_alive()


def test_an_upgrade_step_that_another_connection_has_done_is_not_waited_for(tmp_path, monkeypatch):
    """The other connection is past the step, writes the catalogue and waits for the ledger this thread holds."""
    project = older_project(tmp_path, "triggers")
    found_older, upgraded, order = threading.Event(), threading.Event(), []
    real = sqlite3.connect

    class Late(sqlite3.Connection):
        def executescript(self, script):
            if not found_older.is_set():
                found_older.set()
                assert upgraded.wait(60)
            return super().executescript(script)

    def writer():
        with ledger(project) as db:
            db.execute("begin immediate")
            with monkeypatch.context() as patch:
                patch.setattr(sqlite3, "connect", lambda *args, **kw: (
                    real(*args, factory=Late, **kw) if threading.current_thread() is writers[0] else real(*args, **kw)))
                writers.append(threading.current_thread())
                store.metadata(project)
            order.append("opened")

    def owner():
        assert found_older.wait(60)
        with store.project_lock(project), photo_pages.connection(project) as db:
            db.execute("update meta set counts=counts")
            upgraded.set()
            with ledger(project) as records:
                records.execute("begin immediate")
                order.append("ledger")

    writers = []
    run_together(writer, owner)
    assert order == ["opened", "ledger"]
