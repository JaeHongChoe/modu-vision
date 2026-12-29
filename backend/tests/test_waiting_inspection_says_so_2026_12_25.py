"""S491, R320: an inspection that cannot store its results for a moment says so on its page and on the operation page, the
model does not judge the same photo in every round meanwhile, and the log has it once and then ever more rarely.

And one photo is indexed without a look at the whole inspection."""
import errno
import logging
import os
import sqlite3

import pytest

from backend.api.v2 import carried, decision_records, inspection, store, unstarted
from backend.tests.drift_seed import WATCH_OFF
from backend.tests.test_crosscheck_paths import until
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_inspection_waits_for_its_file_2026_12_25 import begun, whole  # noqa: F401  (begun: fixture)
from backend.tests.test_older_inspection_file_2026_12_25 import older  # noqa: F401  (fixture)
from backend.tests.test_one_project_stops_no_start_2026_12_23 import plant  # noqa: F401  (fixture)
from backend.tests.test_record_recovery_2026_12_23 import answer
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

LOG = "cannot store its results now"


def locked(older, monkeypatch):  # noqa: F811
    """Another program writes in the file for a while. Returns how it ends."""
    holder = sqlite3.connect(older.file, timeout=30, check_same_thread=False, isolation_level=None)
    holder.execute("begin immediate")
    return lambda: (holder.execute("rollback"), holder.close())


def full(older, monkeypatch):  # noqa: F811
    on, real = [True], decision_records.begin_run_write

    def begin(db, root, *args, **kwargs):
        if on and root == older.root:
            raise sqlite3.OperationalError("database or disk is full")
        return real(db, root, *args, **kwargs)

    monkeypatch.setattr(decision_records, "begin_run_write", begin)
    return on.clear


def told(older):  # noqa: F811
    """What the page of the inspection and the operation page say of it."""
    here = older.client.get(older.run).raise_for_status().json()
    all_of_them = older.client.get(older.part.base + "/operations-status").raise_for_status().json()["waitingInspections"]
    return here.get("waitsForFile"), all_of_them


def at_home(older):  # noqa: F811
    """Does the first page say of the project that an inspection waits?"""
    project, = [item for item in older.client.get("/api/v2/home").raise_for_status().json()["items"]
                if older.part.base.endswith("/" + item["projectId"])]
    return project["waitsToStore"]


@pytest.fixture
def rounds(monkeypatch):
    """Every start of a worker of an inspection, with a short wait between two of them."""
    monkeypatch.setattr(inspection, "STOP_RETRY_SECONDS", .2)
    started, real = [], inspection.work

    def work(request, project, root):
        started.append(root)
        return real(request, project, root)

    monkeypatch.setattr(inspection, "work", work)
    return started


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("happens", (locked, full))
def test_it_says_that_it_waits_and_judges_nothing_for_nothing(begun, rounds, monkeypatch, caplog, happens):  # noqa: F811
    over = happens(begun, monkeypatch)
    try:
        begun.model.go.set()
        until(lambda: told(begun)[0], 90)
        here, listed = told(begun)
        assert here["reason"] == happens.__name__ and here["message"] == unstarted.WAITS[happens.__name__]
        assert listed == [dict(here, inspections=[begun.name])]
        first, judged = len(rounds), list(begun.model.judged)
        until(lambda: len(rounds) >= first + (2 if happens is locked else 6), 150)   # a busy file is waited for in each
        assert begun.model.judged == judged and judged.count("two.png") == 1
        assert told(begun) == (here, listed) and begun.state() == "running"   # since the same moment
        assert at_home(begun) is True
        assert caplog.text.count(LOG) == 1 and "Inspection worker failed" not in caplog.text
    finally:
        over()
    whole(begun)
    assert begun.model.judged[len(judged):] == ["two.png", "three.png", "four.png"]
    assert told(begun) == (None, []) and caplog.text.count("can store its results again") == 1
    assert at_home(begun) is None


@pytest.mark.usefixtures("opened_release")
def test_a_stop_that_cannot_be_stored_says_so_too(begun, rounds, monkeypatch, caplog):  # noqa: F811
    """The person stops a live inspection while the disk is full: the stop goes on when there is room."""
    begun.model.go.set()
    whole(begun)
    begun.live(admitted=False)
    begun.model.stand_at("three.png")
    begun.drop("three.png", 150)
    until(lambda: "three.png" in begun.model.judged[-1:], 30)
    over = full(begun, monkeypatch)
    try:
        begun.client.post(begun.run + "/cancel").raise_for_status()
        begun.model.go.set()
        until(lambda: told(begun)[0], 60)
        assert told(begun)[0]["reason"] == "full" and begun.state() == "stopping"
        assert "The photos waiting at the stop were not recorded" not in caplog.text and caplog.text.count(LOG) == 1
    finally:
        over()
    until(lambda: begun.state() == "aborted", 60)
    assert told(begun) == (None, [])


@pytest.mark.usefixtures("opened_release")
def test_a_live_inspection_that_stops_for_it_gives_the_true_reason(older, monkeypatch):  # noqa: F811
    """It does not wait: it stops until a person starts it again, as at every other error."""
    older.live(admitted=False)
    older.model.stand_at("three.png")
    older.drop("three.png", 150)
    until(lambda: older.model.judged[-1:] == ["three.png"], 30)
    over = full(older, monkeypatch)
    older.model.go.set()
    until(lambda: older.client.get(older.run).json()["state"] == "failed", 30)
    page = older.client.get(older.run).json()
    assert page["stopReason"] == unstarted.STOPPED and told(older) == (None, [])
    listed, = older.client.get(older.part.base + "/operations-status").json()["watches"]
    assert listed["stopReason"] == unstarted.STOPPED
    over()
    older.client.post(older.run + "/watch/resume").raise_for_status()
    until(lambda: len(older.rows()) == 3 and older.rows()[2][2] == "OK", 60)


@pytest.mark.usefixtures("opened_release")
def test_a_live_inspection_whose_file_is_busy_waits(older, rounds, monkeypatch):  # noqa: F811
    """Not even that it stops can be stored. It went on before too, but only when somebody looked at it."""
    older.live(admitted=False)
    older.model.stand_at("three.png")
    older.drop("three.png", 150)
    until(lambda: older.model.judged[-1:] == ["three.png"], 30)
    over = locked(older, monkeypatch)
    try:
        older.model.go.set()
        until(lambda: unstarted.waits(older.part.project, older.name), 90)
        here, listed = told(older)
        assert here["reason"] == "locked" and listed == [dict(here, inspections=[older.name])] and older.state() == "running"
    finally:
        over()
    until(lambda: older.rows()[-1][1:3] == ("three.png", "OK"), 60)
    until(lambda: told(older) == (None, []), 30)
    assert older.model.judged.count("three.png") == 2


def test_the_log_has_it_once_and_then_ever_more_rarely(begun, monkeypatch, caplog):  # noqa: F811
    project, now = begun.part.project, [1000.]
    monkeypatch.setattr(unstarted.time, "monotonic", lambda: now[0])
    said = []
    try:
        for _ in range(6 * 60 * 6):   # six hours, every ten seconds
            before = len(caplog.records)
            unstarted.wait(project, "a" * 32, sqlite3.OperationalError("database is locked"))
            said += [now[0] - 1000.] if any(row.name == unstarted.__name__ for row in caplog.records[before:]) else []
            now[0] += 10
        assert said == [0, 600, 1800, 4200, 9000, 18600]
        before = len(caplog.records)
        unstarted.wait(project, "a" * 32, sqlite3.OperationalError("database or disk is full"))   # another reason is news
        assert any(row.levelno == logging.ERROR for row in caplog.records[before:])
        assert unstarted.waits(project, "a" * 32)["reason"] == "full"
    finally:
        monkeypatch.undo()
        unstarted.waited(project, "a" * 32)
        begun.model.go.set()


@pytest.mark.parametrize("number, raises", ((errno.ENOSPC, True), (errno.EACCES, False)), ids=("no room", "no right"))
def test_there_is_room_before_a_photo_is_judged_again(tmp_path, monkeypatch, number, raises):
    def fsync(_):
        raise OSError(number, os.strerror(number))

    unstarted.require_room(tmp_path)
    monkeypatch.setattr(os, "fsync", fsync)
    if raises:
        with pytest.raises(sqlite3.OperationalError, match="disk is full"):
            unstarted.require_room(tmp_path)
    else:   # says nothing about room: the store itself will tell
        unstarted.require_room(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.usefixtures("opened_release")
def test_one_photo_is_read_without_the_others(begun):  # noqa: F811
    begun.model.go.set()
    whole(begun)
    for pid in (1, 3):
        answer(begun.client, begun.run, "NG", pid).raise_for_status()
    assert carried.idle(30)
    with inspection.connection(begun.root) as db:
        decision_records.attach(db, store.v2_dir(begun.part.project))
        every = carried._scan(db, begun.name)
        asked = []
        db.set_trace_callback(asked.append)
        found = {pid: carried._scan(db, begun.name, only=pid) for pid in (1, 2, 3)}
        db.set_trace_callback(None)
    assert [row[1] for row in every[0]] == [1, 3]
    assert {pid: scan[0] for pid, scan in found.items()} == {pid: [row for row in every[0] if row[1] == pid] for pid in found}
    over_all = [sql for sql in asked if "distinct pid" in sql.lower() or "left join main.evidence" in sql.lower()]
    assert not over_all, over_all


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("live", [False, True])
def test_catalogue_upgrade_waits_without_repeating_a_photo(older, live, monkeypatch):
    from contextlib import closing
    from backend.api.v2 import photo_pages
    from backend.api.v2.errors import record_in_use

    monkeypatch.setattr(photo_pages, "WAIT_SECONDS", 1)
    monkeypatch.setattr(inspection, "STOP_RETRY_SECONDS", .1)
    # The change watch is not what this case asks about: it holds passes while the file that it reads is in use.
    with store.transaction(older.part.project) as state:
        state.update(**WATCH_OFF)
    name = "three.png" if live else "two.png"
    if live:
        older.live(admitted=False)
    older.model.stand_at(name)
    if live:
        older.drop(name, 150)
    else:
        older.upload()
    until(lambda: name in older.model.judged, 30)
    project = older.part.project
    with closing(sqlite3.connect(store.v2_dir(project) / "catalog.sqlite")) as db:
        with store.project_lock(project):
            db.execute("drop index photo_input_issues")
            db.execute("begin immediate")
            db.execute("""create index photo_input_issues on photos(added,id)
                          where json_extract(body,'$.inputIssue') is not null""")
        try:
            older.model.go.set()
            until(lambda: unstarted.waits(project, older.name), 30)
            response = older.client.get(older.part.base + "/photos")
            assert response.status_code == 503 and response.headers["retry-after"] == "5"
            assert response.json()["code"] == "record_file_in_use"
            assert response.json()["message"] == record_in_use().message
            assert older.state() == "running"
        finally:
            db.commit()
    if live:
        until(lambda: len(older.rows()) == 3 and older.rows()[2][2] == "OK", 30)
        assert older.record(3)["name"] == name
        assert older.state() == "running"
    else:
        whole(older)
    assert older.model.judged.count(name) == 1
