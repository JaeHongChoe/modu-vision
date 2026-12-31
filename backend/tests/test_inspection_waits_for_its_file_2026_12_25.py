"""R278: an inspection whose file does not open is neither started nor failed. It goes on when the file is back.

The application is started for real, with two projects (``plant``)."""
import json
import sqlite3
from contextlib import closing

import pytest

from backend.api.v2 import carried, decision_records, inspection, inspection_counts, store, unstarted
from backend.tests.test_copy_folders_follow_2026_12_23 import PASS
from backend.tests.test_crosscheck_paths import until
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_older_inspection_file_2026_12_25 import NAMES, older  # noqa: F401  (fixture)
from backend.tests.test_one_project_stops_no_start_2026_12_23 import plant  # noqa: F401  (fixture)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)
from backend.tests.test_unreadable_files_2026_12_24 import a_folder, may_read_everything, no_right, stopped_now

either_way = pytest.mark.parametrize("way", (pytest.param(no_right, marks=may_read_everything), a_folder))


def away(older):  # noqa: F811
    return older.name in unstarted.unreadable_inspections(older.part.project)


def ended(older):  # noqa: F811
    return older.root not in inspection._workers


def stays(older):  # noqa: F811
    """No worker is at it, and it is still an inspection that runs."""
    until(lambda: ended(older), 30)
    assert older.state() == "running"


def whole(older):  # noqa: F811
    """Every photo has one verdict and one record, at every exit."""
    until(lambda: older.state() == "completed", 60)
    assert carried.idle(30)
    until(lambda: stopped_now(older.plant, older.part) is None, 30)
    assert [row[:3] for row in older.rows()] == [(at + 1, name, "OK") for at, name in enumerate(NAMES)]
    with decision_records.connection(store.v2_dir(older.part.project)) as db:
        records = [json.loads(body)["verdict"] for body, in db.execute(
            "select body from mes.decisions where id>=? and id<?", (older.name + "-", older.name + "."))]
    assert records == [PASS] * len(NAMES)
    assert older.client.get(older.run).json()["counts"] == {"OK": len(NAMES)}


@pytest.fixture
def begun(older):  # noqa: F811
    """The model looks at photo 2 of 4."""
    older.model.stand_at("two.png")
    older.upload()
    until(lambda: "two.png" in older.model.judged, 30)
    return older


@pytest.mark.usefixtures("opened_release")
@either_way
@pytest.mark.parametrize("look", ("", "/photos", "the list"), ids=("page", "photos", "list"))
def test_a_look_at_it_does_not_fail_it(begun, look, way):
    back = []
    begun.plant.restarted(lambda: back.append(way(begun.file)))
    try:
        until(lambda: away(begun), 60)
        before, path = len(begun.model.judged), begun.part.base + "/inspections" if look == "the list" else begun.run + look
        for _ in range(3):
            assert begun.client.get(path).status_code == (200 if look == "the list" else 503)
            stays(begun)
        said, _ = begun.plant.stopped(begun.part, unstarted.INSPECTIONS)
        assert said["inspections"] == [begun.name] and len(begun.model.judged) == before
    finally:
        back[0]()
    whole(begun)
    assert begun.model.judged[before:] == ["two.png", "three.png", "four.png"]   # each once: photo 2 had no verdict yet


@pytest.mark.usefixtures("opened_release")
@either_way
def test_the_file_goes_while_a_photo_is_judged(begun, way):
    back = way(begun.file)
    try:
        begun.model.go.set()
        if way is a_folder:   # without the right to read it the worker goes on: it has the file open
            stays(begun)
            until(lambda: away(begun), 60)
            begun.plant.stopped(begun.part, unstarted.INSPECTIONS)
            stays(begun)
        else:
            until(lambda: ended(begun), 30)
    finally:
        back()
    whole(begun)


@pytest.mark.usefixtures("opened_release")
@either_way
def test_the_file_goes_when_the_worker_starts(older, monkeypatch, way):  # noqa: F811
    back, real = [], inspection_counts.ensure

    def ensure(root):
        if not back:
            back.append(way(root / "run.sqlite"))
        return real(root)

    monkeypatch.setattr(inspection_counts, "ensure", ensure)
    older.upload()
    until(lambda: back, 30)
    try:
        stays(older)
        until(lambda: away(older), 60)
    finally:
        back[0]()
    whole(older)
    assert older.model.judged == list(NAMES)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("says", ("database is locked", "attempt to write a readonly database", "database or disk is full"))
def test_a_file_that_takes_no_writes_for_a_moment(older, monkeypatch, says):  # noqa: F811
    monkeypatch.setattr(inspection, "STOP_RETRY_SECONDS", .5)
    raised, real = [], inspection_counts.ensure

    def ensure(root):
        if len(raised) < 2:
            raised.append(root)
            raise sqlite3.OperationalError(says)
        return real(root)

    monkeypatch.setattr(inspection_counts, "ensure", ensure)
    older.upload()
    whole(older)
    assert len(raised) == 2 and older.model.judged == list(NAMES)


@pytest.mark.parametrize("error", (sqlite3.DatabaseError("database disk image is malformed"),
                                   sqlite3.OperationalError("disk I/O error")), ids=("damaged", "the drive"))
def test_an_error_of_a_file_that_opens_still_fails_the_inspection(older, monkeypatch, error):  # noqa: F811
    def ensure(root):
        raise error

    monkeypatch.setattr(inspection_counts, "ensure", ensure)
    older.upload()
    until(lambda: older.state() == "failed", 30)


def test_a_resume_that_raises_is_tried_again(older, monkeypatch):  # noqa: F811
    """The list is opened by nobody."""
    older.live(admitted=False)
    back, raised, real = [], [], inspection.resume_inspections
    older.plant.restarted(lambda: back.append(a_folder(older.file)))
    until(lambda: away(older), 60)

    def once(app, request, project):
        if not raised and project["project_dir"] == older.part.project["project_dir"]:
            raised.append(1)
            raise sqlite3.OperationalError("database is locked")
        return real(app, request, project)

    monkeypatch.setattr(inspection, "resume_inspections", once)
    older.drop("three.png", 150)
    back[0]()
    until(lambda: raised, 60)
    until(lambda: len(older.rows()) == 3 and older.rows()[2][2], 60)
    until(lambda: stopped_now(older.plant, older.part) is None, 30)
    with closing(sqlite3.connect(older.file)) as db:
        assert db.execute("select count(*) from photos").fetchone() == (3,)
