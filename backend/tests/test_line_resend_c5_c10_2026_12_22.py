"""C5 and C10 of the cross-checks of the inspection time, shown on this branch.

The four reproductions are copied: ``test_status_write_does_not_prevent_replay`` and ``test_region_changed_after_pass`` from
``test_crosscheck_perf_round2_2026_12_22.py`` (branch rc-perf-1), ``test_replay_on_activity_update_error`` and
``test_replay_after_excluding_part_of_photo`` from ``test_crosscheck_perf_round3_2026_12_22.py`` (branch xg-perf-3), with the
fixture and helpers they need. Their expected-failure marks are gone. Both C10 tests accepted a 409; by the ruling in force a
resend is answered 200 with a re-check and one reason, so that branch now asks for exactly this answer. Added to C5: the
failed activity write is reported in the operation status. Added to C10: the stop does not rewrite the first answer."""
from concurrent.futures import ThreadPoolExecutor
import io
import json
import sqlite3
import threading
import time

import pytest

from backend.api.v2 import inspection_region, line_inference as line, line_keys, operations_status, store
from backend.tests.test_api_v2 import create, png, server  # noqa: F401
from backend.tests.test_operating_model import _project, named_files

pytestmark = pytest.mark.usefixtures("line_passes")  # the pass path, which the product does not release yet

REJECT = dict(verdict="불합격", modelVerdict="NG", reasons=["NG"], score=.99)


class Difference(AssertionError):
    pass


def require(condition, message):
    if not condition:
        raise Difference(message)


@pytest.fixture
def station(server, monkeypatch):  # noqa: F811
    """One monitored line key on a project with an operating model, and a way to send a photo with it."""
    from fastapi import Request, UploadFile
    app, api = server
    pid = create(api)
    project = _project(app, pid)
    with store.transaction(project) as state:
        store.add_job(state, "m", "training", last_state="done")
        state.update(activeModelId="m", designationHistory=[dict(modelId="m")])
    folder = app.state.project_dir
    kid = line_keys.issue(folder, pid, "admin", "검사", monitor=True)["id"]

    class Station:
        def __init__(self):
            self.project, self.pid, self.kid, self.folder = project, pid, kid, folder

        def request(self):
            request = Request(dict(type="http", app=app, path_params={"project_id": pid}))
            request.state.scoped_project = project
            request.state.line_key_id = kid
            request.state.line_received_at = time.time()
            return request

        def send(self, part, *, timeout=10, key=None):
            return line.infer(pid, "operating", self.request(), UploadFile(io.BytesIO(png()), filename="p.png"),
                              timeoutSeconds=timeout, partId=part, idempotency_key=key)

        def ledger(self):
            from backend.api.v2 import decision_records
            with decision_records.connection(store.v2_dir(project)) as db:
                return [json.loads(body) for (body,) in db.execute("select body from mes.decisions")]

        def reported(self):
            """What the operation status says about the activity of this line."""
            row, = operations_status.status(project)["lineKeys"]
            assert row["state"] == "running" and row["stopReason"] is None, row
            return row["activityIssue"]

    with ThreadPoolExecutor(1) as pool:
        monkeypatch.setattr(line, "_executor", pool)
        monkeypatch.setattr(line, "_slot", threading.BoundedSemaphore(1))
        yield Station()


def allow_initial_pass(monkeypatch):
    # Supply only the prediction and evidence. Keep the publication and replay logic intact.
    monkeypatch.setattr(line.designation, "stored_pass_facts", lambda *_: dict(
        split="test", total=1000, defects=500, missed=0, overcalls=0, missedLocations=None))
    monkeypatch.setattr(line, "evaluate", lambda request, project, model_id, *_: dict(
        verdict="합격", reasons=["OK"], modelVerdict="OK", score=.99,
        policy=dict(inspectionRegion=inspection_region.record(None)), **named_files(project, model_id)))


def change_region(station):
    with store.transaction(station.project) as state:
        store.invalidate_pass_exceptions(state, "test", "영역 변경", changed_rule=False)
        state[inspection_region.KEY] = dict(inspection_region.empty(1),
           include=[dict(kind="rect", points=[[0, 0], [.5, 1]])])


def refused_and_not_rewritten(station, replay):
    """200 with a re-check and one reason; the first answer stays in the ledger, with what the line was told beside it."""
    require((replay["verdict"], replay["reasons"]) == ("재검", [inspection_region.CHANGED_REASON]), str(replay["reasons"]))
    kept, = [row for row in station.ledger() if row["decisionId"] == replay["decisionId"]]
    require(kept["verdict"] == "합격", "the stop rewrote the first answer")
    require(kept["passStopped"]["reason"] == inspection_region.CHANGED_REASON, str(kept.get("passStopped")))


@pytest.mark.usefixtures("opened_release")
def test_status_write_does_not_prevent_replay(station, monkeypatch):
    monkeypatch.setattr(line, "evaluate", lambda *_: dict(REJECT))
    first = station.send("a", key="retry")
    assert first["verdict"] == "불합격"
    require(station.reported() is None, "reported before anything failed")
    with line_keys.connect(station.folder) as db:
        db.execute("""create trigger full_activity before insert on key_input
                      begin select raise(abort, 'activity unavailable'); end""")
    try:
        try:
            again = station.send("a", key="retry")
        except sqlite3.IntegrityError as error:
            assert "activity unavailable" in str(error)
            assert station.ledger()[0]["verdict"] == "불합격"
            raise Difference("cannot retrieve the committed reject") from error
        require(again["decisionId"] == first["decisionId"] and again["verdict"] == "불합격", str(again))
        require(station.reported() == operations_status.UNRECORDED_MESSAGE, str(station.reported()))
    finally:
        with line_keys.connect(station.folder) as db:
            db.execute("drop trigger full_activity")
    station.send("a", key="retry")
    require(station.reported() is None, "still reported after the activity was written again")


@pytest.mark.usefixtures("opened_release")
def test_replay_on_activity_update_error(station, monkeypatch):
    monkeypatch.setattr(line, "evaluate", lambda *_: dict(REJECT))
    first = station.send("a", key="retry")
    assert first["verdict"] == "불합격"
    with line_keys.connect(station.folder) as db:
        db.execute("""create trigger no_refresh before update on key_input
                      begin select raise(abort, 'cannot refresh'); end""")
    try:
        try:
            answer = station.send("a", key="retry")
        except sqlite3.IntegrityError as exc:
            assert "cannot refresh" in str(exc) and station.ledger()[0]["verdict"] == "불합격"
            answer = {}
        require(answer.get("decisionId") == first["decisionId"] and answer.get("verdict") == "불합격", str(answer))
        require(station.reported() == operations_status.UNRECORDED_MESSAGE, str(station.reported()))
    finally:
        with line_keys.connect(station.folder) as db:
            db.execute("drop trigger no_refresh")


@pytest.mark.usefixtures("opened_release")
def test_region_changed_after_pass(station, monkeypatch):
    allow_initial_pass(monkeypatch)
    assert station.send("a", key="original")["verdict"] == "합격"
    change_region(station)
    assert station.send("a", key="new")["verdict"] == "재검"
    refused_and_not_rewritten(station, station.send("a", key="original"))


@pytest.mark.usefixtures("opened_release")
def test_replay_after_excluding_part_of_photo(station, monkeypatch):
    allow_initial_pass(monkeypatch)
    assert station.send("a", key="original")["verdict"] == "합격"
    with store.transaction(station.project) as state:
        store.invalidate_pass_exceptions(state, "test", "영역 변경", changed_rule=False)
        state[inspection_region.KEY] = dict(inspection_region.empty(1),
            exclude=[dict(kind="rect", points=[[.2, .2], [.4, .4]])])
    assert station.send("a", key="new")["verdict"] == "재검"
    refused_and_not_rewritten(station, station.send("a", key="original"))
