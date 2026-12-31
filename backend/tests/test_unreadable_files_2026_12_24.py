"""A file of one project that is there and cannot be read: who is told, which files move, and what everybody else still sees.

The application is started for real, with two projects (``plant``)."""
import json
import os
import re
import sqlite3
import threading
import time
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.api.v2 import (carried, decision_records, field_evidence, held_now, inspection, lifecycle, live_copies, notice_follow,
                            operations_status, photo_pages, store, unstarted)
from backend.tests.test_acceptance_route_matrix import served
from backend.tests.test_carried_decisions import photo, run_id
from backend.tests.test_copy_folders_follow_2026_12_23 import PASS, REVIEW
from backend.tests.test_crosscheck_paths import shade, until
from backend.tests.test_crosscheck_verdict import (  # noqa: F401  (stored_evaluation_pass: autouse fixture)
    allow_exception, model_pass, stand_in, stored_evaluation_pass,
)
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_one_project_stops_no_start_2026_12_23 import plant  # noqa: F401  (fixture)
from backend.tests.test_record_recovery_2026_12_23 import answer
from backend.tests.test_team_server import ORIGIN, PASSWORD, login, team  # noqa: F401  (fixture)
from backend.tests.test_unreadable_evidence_2026_12_23 import inspect, words
from backend.tests.test_waiting_pass_outputs_2026_12_22 import Receiver

may_read_everything = pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() == 0, reason="rights stop nobody here")


@pytest.fixture
def told(plant, monkeypatch):  # noqa: F811
    """The receiver of the first project holds 합격 of its photo."""
    receiver = Receiver(monkeypatch, plant.odd.project)
    for word in ("NG", "OK"):
        answer(plant.client, plant.odd.run, word).raise_for_status()
        until(lambda: receiver.verdicts(plant.odd.run)[-1:] == [{"NG": "불합격", "OK": PASS}[word]], 30)
    until(lambda: plant.folder(plant.odd) == PASS, 30)
    return receiver


def stopped_now(plant, part):  # noqa: F811
    said = plant.client.get(part.base + "/operations-status")
    return said.json()["stopped"] if said.status_code == 200 else said.text


# ---------------------------------------------------------------- a told pass, whatever stopped the project

def no_json(file):
    file.write_bytes(b"{")


def keys_missing(file):
    file.write_text(json.dumps(dict(name="Odd")), encoding="utf-8")


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("damage", (no_json, keys_missing, "recover_staging"))
def test_a_receiver_hears_of_a_project_that_never_came_to_its_comparison(plant, told, monkeypatch, damage):  # noqa: F811
    odd, broken = plant.odd, [True]
    file = odd.settings.parent.parent / "project.json"
    kept, before, real = file.read_bytes(), len(told.verdicts(odd.run)), inspection.recover_staging
    if damage == "recover_staging":
        def raises(project):
            if broken and project["project_dir"] == odd.project["project_dir"]:
                raise RuntimeError("something nobody thought of")
            return real(project)

        monkeypatch.setattr(inspection, "recover_staging", raises)
        plant.restarted(lambda: None)
    else:
        plant.restarted(lambda: damage(file))
    until(lambda: plant.folder(odd) == REVIEW and told.verdicts(odd.run)[before:], 30)
    said = next(notice for notice in reversed(told.sent) if notice.get("decisionId") == run_id(odd.run) + "-1")
    assert said["project"] == odd.project["id"]
    time.sleep(2)   # some more rounds
    assert told.verdicts(odd.run)[before:] == [REVIEW]
    assert [one["projectId"] for one in plant.client.get("/api/v2/home").raise_for_status().json()["stoppedProjects"]] == [odd.project["id"]]
    broken.clear()
    file.write_bytes(kept)
    until(lambda: plant.folder(odd) == PASS and told.verdicts(odd.run)[before:] == [REVIEW, PASS], 30)
    plant.works(odd)
    plant.works(plant.other)


# ---------------------------------------------------------------- an inspection file that does not open

def no_right(file):
    mode = file.stat().st_mode
    file.chmod(0)
    return lambda: file.chmod(mode)


def a_folder(file):
    kept = file.with_name("kept.sqlite")
    file.rename(kept)
    file.mkdir()

    def back():
        file.rmdir()
        kept.rename(file)
    return back


def closed_place(file):
    mode = file.parent.stat().st_mode
    file.parent.chmod(0)
    return lambda: file.parent.chmod(mode)


WAYS = [pytest.param(no_right, marks=may_read_everything), a_folder, pytest.param(closed_place, marks=may_read_everything)]


@pytest.fixture
def by_hand(plant, monkeypatch):  # noqa: F811
    """The rounds of the follow-up loop are made by the test, for the first project."""
    real = unstarted.inspections_again
    gate = SimpleNamespace(open=False)
    retry = live_copies.retry_waiting
    key = store.v2_dir(plant.odd.project)

    def mine(project):
        return store.v2_dir(project) == key

    monkeypatch.setattr(unstarted, "inspections_again", lambda app, project: None if mine(project) and not gate.open else real(app, project))
    monkeypatch.setattr(live_copies, "retry_waiting", lambda project: 0 if mine(project) and not gate.open else retry(project))
    time.sleep(1)   # the round that is under way

    def one():
        real(plant.app.state.core, plant.odd.project)
        live_copies._retry_at.pop(str(key), None)
        live_copies._compare_at.pop(str(key), None)
        retry(plant.odd.project)

    return SimpleNamespace(round=one, gate=gate)


@pytest.mark.parametrize("way", WAYS)
def test_an_inspection_file_that_does_not_open_is_waited_for_one_round(plant, told, by_hand, way):  # noqa: F811
    odd, name = plant.odd, run_id(plant.odd.run)
    before = len(told.verdicts(odd.run))
    back = way(inspection.home(odd.project) / name / "run.sqlite")
    try:
        by_hand.round()
        assert plant.folder(odd) == PASS and told.verdicts(odd.run)[before:] == []
        assert stopped_now(plant, odd) is None
        by_hand.round()
        assert plant.folder(odd) == REVIEW
        said, home = plant.stopped(odd, unstarted.INSPECTIONS)
        assert said["inspections"] == [name] and {item["name"] for item in home["items"]} == {"Odd", "Other"}
        listing = plant.client.get(odd.base + "/inspections").raise_for_status().json()
        assert listing["unreadable"] == [name] and all(row["id"] != name for row in listing["items"])
        records = plant.client.get(odd.base + "/decisions?limit=50").raise_for_status().json()["items"]
        assert next(row for row in records if row["decisionId"] == name + "-1")["verdict"] == REVIEW
        until(lambda: told.verdicts(odd.run)[before:] == [REVIEW], 30)
        for path in ("", "/inspections", "/operations-status", "/review", "/decisions?limit=5", "/photos", "/review?summary=true"):
            assert plant.client.get(odd.base + path).status_code == 200, path
        for path in (odd.run, odd.run + "/photos"):
            answered = plant.client.get(path)
            assert (answered.status_code, answered.json()["code"]) == (503, unstarted.FILE) and "관리자" in answered.json()["message"]
        plant.works(plant.other)
    finally:
        back()
    by_hand.gate.open = True
    until(lambda: stopped_now(plant, odd) is None and plant.folder(odd) == PASS, 30)
    until(lambda: told.verdicts(odd.run)[before:] == [REVIEW, PASS], 30)
    plant.works(odd)


def test_a_file_that_opens_in_the_next_round_moves_nothing(plant, told, by_hand):  # noqa: F811
    odd, before = plant.odd, len(told.verdicts(plant.odd.run))
    back = a_folder(inspection.home(odd.project) / run_id(odd.run) / "run.sqlite")
    by_hand.round()
    back()
    for _ in range(3):
        by_hand.round()
        assert plant.folder(odd) == PASS and stopped_now(plant, odd) is None
    assert told.verdicts(odd.run)[before:] == []
    by_hand.gate.open = True
    plant.works(odd)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("way", WAYS)
def test_what_waits_in_an_inspection_that_does_not_open_is_held_in_a_new_one_and_on_the_line(plant, monkeypatch, way):  # noqa: F811
    """J3-13: nobody decided the photo, so nothing but that inspection and the ledger knows of it. The model would pass it now."""
    odd, client = plant.odd, plant.client
    run, _ = inspect(client, odd.base, ("waits.png", 150))
    assert words(client, odd.base, run) == [REVIEW]
    stand_in(monkeypatch, model_pass)
    allow_exception(client, odd.base).raise_for_status()
    key = client.post(odd.base + "/inference-keys", json=dict(name="line")).raise_for_status().json()["key"]

    def line(request, name, value):
        answered = client.post(odd.base + "/models/operating/infer", files=dict(file=(name, shade(value), "image/png")), headers={
            "Authorization": "Bearer " + key, "Idempotency-Key": request}).raise_for_status().json()
        return answered["verdict"], "changed_evidence" in answered["reasons"]

    def new(name, value):
        return words(client, odd.base, inspect(client, odd.base, (name, value))[0])

    assert new("free.png", 90) == [PASS] and not line("free", "line.png", 95)[1]   # nothing holds these
    back = way(inspection.home(odd.project) / run_id(run) / "run.sqlite")
    try:
        assert line("picture", "renamed.png", 150) == line("name", "waits.png", 70) == (REVIEW, True)
        assert new("renamed.png", 150) == [REVIEW] and new("waits.png", 75) == [REVIEW]
        until(lambda: isinstance(stopped_now(plant, odd), dict), 30)
        assert plant.stopped(odd, unstarted.INSPECTIONS)[0]["inspections"] == [run_id(run)]
    finally:
        back()
    until(lambda: stopped_now(plant, odd) is None, 30)


def test_the_loop_itself_names_an_inspection_whose_disk_answers_with_an_error(plant, told, by_hand, monkeypatch):  # noqa: F811
    odd, connect, broken = plant.odd, sqlite3.connect, [True]
    name = run_id(odd.run)

    def failing(path, *args, **kwargs):
        if broken and f"{name}/run.sqlite" in str(path):
            raise sqlite3.OperationalError("disk I/O error")
        return connect(path, *args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", failing)
    for _ in range(4):   # one meets it, one waits, one concludes: no request asks for the file in between
        by_hand.round()
    assert list(unstarted.unreadable_inspections(odd.project)) == [name] and plant.folder(odd) == REVIEW
    assert plant.stopped(odd, unstarted.INSPECTIONS)[0]["inspections"] == [name]
    broken.clear()
    by_hand.gate.open = True
    until(lambda: stopped_now(plant, odd) is None and plant.folder(odd) == PASS, 30)


def test_a_return_waits_for_an_inspection_that_does_not_open(plant, told, by_hand):  # noqa: F811
    """J3-13: the folder is closed for a moment between two rounds, so nothing but the return itself meets it."""
    odd = plant.odd
    again, _ = inspect(plant.client, odd.base, ("again.png", 201))   # the picture the person passed in the first inspection
    back = a_folder(inspection.home(odd.project) / run_id(odd.run) / "run.sqlite")
    try:
        answer(plant.client, again, "NG").raise_for_status()
        assert carried.idle(30)
        with decision_records.connection(store.v2_dir(odd.project)) as db:
            queued = db.execute("select run,pid from mes.carry_pending").fetchall()
        assert [tuple(row) for row in queued] == [(run_id(odd.run), 1)]
    finally:
        back()
    plant.client.delete(again + "/photos/1/decision", params=dict(   # the reject is taken back: the pass is asked again all the same
        revision=photo(plant.client, again)["decisionRevision"],
        policyRevision=plant.client.get(again).json()["policyRevision"])).raise_for_status()
    carried.flush(odd.project, force=True)
    row, = plant.client.get(odd.run + "/photos").raise_for_status().json()["items"]
    assert row["decision"] in (None, "REVIEW"), row
    by_hand.gate.open = True


@pytest.mark.parametrize("lost", (False, True), ids=("the inspection alone", "the project file as well"))
@pytest.mark.parametrize("live", (True, False), ids=("a live inspection", "an inspection the stop left unfinished"))
def test_an_inspection_whose_file_opens_again_after_a_start_goes_on(plant, monkeypatch, live, lost):  # noqa: F811
    """R218: nobody does anything for it. ``lost``: the project file says no more than which project it is for some rounds,
    when the inspection is back: the inspection waits for that too, and is not closed as failed."""
    odd, client, backs, judged, stopped, stored = plant.odd, plant.client, [], [], [], []
    names = ("one.png", "two.png", "three.png")

    def answer_of(name):
        judged.append(name)
        if name == names[1] and not stopped:   # the service stops while the model looks at the second photo
            stopped.append(plant.app.state.core.state.inspection_shutdown.wait(30))
        return dict(prediction="OK", confidence=.99, verdict="REVIEW", heldModelGood=True)

    def records():
        with decision_records.connection(store.v2_dir(odd.project)) as db:
            return db.execute("select id from mes.decisions where id like ? order by id", (name + "-%",)).fetchall()

    if live:
        run = odd.watch
    else:
        stand_in(monkeypatch, answer_of)
        sent = client.post(odd.base + "/models/model/inspections/upload",
                           files=[("files", (one, shade(100 + 10 * at), "image/png")) for at, one in enumerate(names)])
        run = odd.base + "/inspections/" + sent.raise_for_status().json()["id"]
        until(lambda: judged == [*names[:2]], 30)
    name, manifest = run_id(run), odd.settings.parent.parent / "project.json"
    file = inspection.home(odd.project) / name / "run.sqlite"

    def results():
        with closing(sqlite3.connect(file)) as db:
            return [row[0] for row in db.execute("select result from photos order by id")]

    def between():
        stored.extend(results())
        backs.append(a_folder(file))

    plant.restarted(between)
    kept = manifest.read_bytes()
    try:
        until(lambda: name in unstarted.unreadable_inspections(odd.project), 60)
        shown = plant.stopped(odd, unstarted.INSPECTIONS)[0]
        assert shown["inspections"] == [name] and client.get(run).status_code == 503
        if live:   # it comes while the file cannot be read
            (plant.place / "cam1" / "meanwhile.png").write_bytes(shade(90))
        # What the model says of a photo after the stop began is not kept: that photo is still to be judged.
        assert live or stopped == [True] and judged == [*names[:2]] and [one is None for one in stored] == [False, True, True]
        assert inspection.ledger().get(name).state == "running"
        if lost:
            manifest.write_text(json.dumps({key: json.loads(kept)[key] for key in ("id", "task")}), encoding="utf-8")
    finally:
        backs[0]()
    if lost:
        time.sleep(3)   # some rounds
        saw = dict(unreadable=list(unstarted.unreadable_inspections(odd.project)), state=inspection.ledger().get(name).state)
        manifest.write_bytes(kept)
        assert saw == dict(unreadable=[name], state="running")
    until(lambda: name not in unstarted.unreadable_inspections(odd.project), 60)
    # A list of the inspections would start the worker by itself: none is asked for before this inspection went on.
    until(lambda: len(results()) == (2 if live else 3) and None not in results(), 30)
    assert results()[0] == stored[0]   # judged before the stop, and not again
    if live:
        plant.sees(odd, "later")
        assert client.get(run).json().get("stopReason") is None and len(records()) == 3
    else:
        until(lambda: inspection.ledger().get(name).state == "completed", 30)
        assert judged == [*names[:2], *names[1:]] and len(records()) == 3 and client.get(run).json()["processed"] == 3
    assert stopped_now(plant, odd) is None


@pytest.mark.parametrize("words, waits", (
    ("database is locked", True), ("database table is busy", True), ("database or disk is full", True),
    ("unable to open database file", False), ("disk I/O error", False), ("attempt to write a readonly database", False)))
def test_what_is_waited_for_without_end(words, waits):
    exc = sqlite3.OperationalError(words)
    assert unstarted.passing(exc) is waits and unstarted.closed(exc) is not waits and unstarted.damage(exc) is not waits
    assert not unstarted.damage(sqlite3.IntegrityError("x")) and unstarted.damage(sqlite3.DatabaseError("malformed"))


# ---------------------------------------------------------------- one project keeps no page from everybody

def ledger_of(part):
    return store.v2_dir(part.project) / decision_records.FILE


@contextmanager
def nobody_writes(file):
    """The service runs and writes its ledger all the time. Bytes that change in the middle of a commit of it leave a file
    that is damaged for good, on a slow disk every few times, whatever the test puts back."""
    with closing(sqlite3.connect(file, timeout=60, isolation_level=None)) as db:
        db.execute("begin exclusive")
        yield
        db.execute("rollback")   # this connection wrote nothing


def damaged_ledger(part):
    """Its pages are other bytes. The heading stays, so that it opens.
    It is given back in the same file, which is never empty meanwhile. A running server that opens an empty one finds a valid
    ledger without tables, lays them out, and may start the project without the list of its copied files. And a live
    inspection keeps the file open: after a rename it would still read the damaged one, and stop at its next photo."""
    file = ledger_of(part)
    with nobody_writes(file):
        kept = file.read_bytes()
        with file.open("r+b") as out:   # in place, as damage comes
            out.seek(4096)
            out.write(b"\xff" * (len(kept) - 4096))

    def back():
        with nobody_writes(file):
            for more in file.parent.glob(file.name + "-*"):
                more.unlink()
            with file.open("r+b") as out:
                out.write(kept)
                out.truncate()
    return back


def closed_inspection(part):
    return a_folder(inspection.home(part.project) / run_id(part.run) / "run.sqlite")


def closed_catalogue(part):
    return a_folder(part.settings)


FORMS = {"ledger": damaged_ledger, "inspection": closed_inspection, "catalogue": closed_catalogue}


@pytest.fixture
def member(plant):  # noqa: F811
    """Works in the second project only."""
    user = plant.app.state.accounts.create_user("neighbour", PASSWORD)
    with store.transaction(plant.odd.project) as state:
        state["accessMode"] = "assigned"   # nobody has a role in it whom nobody gave one
    plant.client.put(plant.other.base + "/access/assignment", json=dict(userId=user["id"], role="inspector")).raise_for_status()
    plant.client.get(plant.odd.base).raise_for_status()   # the server has read who works there, as after every change of it
    client = TestClient(plant.app, base_url=ORIGIN)
    client.headers.update(login(client, "neighbour"))
    yield client
    client.close()


def pages(plant, member, form):  # noqa: F811
    """Home, the project list and the operation status, for an administrator and for somebody of the other project."""
    odd, other = plant.odd, plant.other
    home = [client.get("/api/v2/home") for client in (plant.client, member)]
    lists = [client.get("/api/v2/projects") for client in (plant.client, member)]
    state = plant.client.get(odd.base + "/operations-status")
    states = [client.get(other.base + "/operations-status") for client in (plant.client, member)]
    for answered in (*home, *lists, state, *states):
        assert answered.status_code == 200, (answered.url, answered.text)
    assert all(answered.json()["stopped"] is None for answered in states)
    for answered in (*home, *lists):
        assert other.project["id"] in {item.get("projectId") or item["id"] for item in answered.json()["items"]}
    said = state.json()["stopped"]
    reason = {"ledger": unstarted.START, "inspection": unstarted.INSPECTIONS, "catalogue": unstarted.SETTINGS}[form]
    assert (said["reason"], said["name"], said["projectId"]) == (reason, "Odd", odd.project["id"]) and said["since"]
    assert said in home[0].json()["stoppedProjects"]
    return said, home[1].json()["stoppedProjects"]


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("while_running", (False, True), ids=("at a start", "while it runs"))
@pytest.mark.parametrize("form", FORMS)
def test_one_project_keeps_no_page_from_everybody(plant, told, member, form, while_running):  # noqa: F811
    odd, before, backs = plant.odd, len(told.verdicts(plant.odd.run)), []
    if while_running:
        backs.append(FORMS[form](odd))
        for client in (plant.client, member):   # at once, before any round of the loop
            home = client.get("/api/v2/home")
            assert home.status_code == 200 and "Other" in [item["name"] for item in home.json()["items"]], home.text
            assert client.get("/api/v2/projects").status_code == 200
    else:
        plant.restarted(lambda: backs.append(FORMS[form](odd)))
    try:
        until(lambda: isinstance(stopped_now(plant, odd), dict), 60)
        until(lambda: plant.folder(odd) == REVIEW, 60)
        said, others = pages(plant, member, form)
        # Whoever is known to have no part in the project hears nothing of it; of whom nobody can say it, no name is told.
        assert "Odd" not in json.dumps(others, ensure_ascii=False) and all(one["projectId"] is None for one in others)
        if form == "ledger":
            assert re.search("통보.*보내지 못합니다.*이전 합격이 그대로 남으니", said["message"])
            plant.refused(odd, unstarted.START)
            assert told.verdicts(odd.run)[before:] == []   # its address is in the ledger
        else:
            until(lambda: told.verdicts(odd.run)[before:] == [REVIEW], 30)
        plant.works(plant.other)
    finally:
        for back in backs:
            back()
    until(lambda: stopped_now(plant, odd) is None and plant.folder(odd) == PASS, 60)
    if while_running and plant.client.get(odd.watch).json().get("stopReason"):
        # Its live inspection asked for the file in that time: it stopped, says so, and a person continues it, as before.
        plant.client.post(odd.watch + "/watch/resume").raise_for_status()
    plant.works(odd)
    until(lambda: told.verdicts(odd.run)[before:] == [REVIEW, PASS], 30)
    assert plant.client.get("/api/v2/home").json()["stoppedProjects"] == []


def test_a_file_that_cannot_be_moved_is_shown_as_lying_there(plant, monkeypatch):  # noqa: F811
    """The ledger is damaged and the output folder does not take the file: the receipt says where it lies."""
    odd, real, broken = plant.odd, live_copies._into, [True]

    def refuses(parent, name, places, target):
        if broken and name in {path.name for path in odd.copy.rglob("*.png")}:
            raise PermissionError("no")
        return real(parent, name, places, target)

    monkeypatch.setattr(live_copies, "_into", refuses)
    back = damaged_ledger(odd)
    shown = []

    def waiting():
        shown[:] = (plant.client.get(odd.base + "/operations-status").json().get("passCopyIssues") or {}).get("items", [])
        return shown

    until(waiting, 60)
    assert [(one["run"], one["photoId"], one["place"], one["target"], one["state"]) for one in shown] == [
        (run_id(odd.run), 1, PASS, REVIEW, "waiting")] and shown[0]["at"]
    assert plant.folder(odd) == PASS
    broken.clear()
    until(lambda: plant.folder(odd) == REVIEW and not waiting(), 30)
    back()
    until(lambda: plant.folder(odd) == PASS, 60)


def test_the_corrections_leave_before_any_new_pass_when_the_ledger_is_back(plant, told, monkeypatch):  # noqa: F811
    """While the corrections go out the project answers nothing, so nobody can pass a part."""
    odd, before, seen = plant.odd, len(told.sent), []
    back = damaged_ledger(odd)
    until(lambda: isinstance(stopped_now(plant, odd), dict), 60)
    until(lambda: plant.folder(odd) == REVIEW, 60)
    real = inspection.start_project

    def started(app, directory, waiting=None):
        if str(directory) == str(odd.project["project_dir"]):
            seen.append([notice["verdict"] for notice in told.sent[before:] if "verdict" in notice])
        return real(app, directory, waiting)

    monkeypatch.setattr(inspection, "start_project", started)
    back()
    until(lambda: stopped_now(plant, odd) is None, 60)
    until(lambda: told.verdicts(odd.run)[-1] == PASS, 30)
    assert seen and all(said and set(said) == {REVIEW} for said in seen), seen
    words = [notice["verdict"] for notice in told.sent[before:] if "verdict" in notice]
    assert words.index(PASS) > max(n for n, word in enumerate(words) if word == REVIEW and n < len(seen[0]))


def test_a_receiver_that_answers_nothing_does_not_keep_the_project_from_starting(plant, told, monkeypatch):  # noqa: F811
    monkeypatch.setattr(unstarted, "CORRECTION_SECONDS", 3)
    odd = plant.odd
    back = damaged_ledger(odd)
    until(lambda: isinstance(stopped_now(plant, odd), dict), 60)
    monkeypatch.setattr(decision_records, "deliver", lambda directory: False)
    back()
    until(lambda: stopped_now(plant, odd) is None and plant.folder(odd) == PASS, 60)


def test_a_comparison_that_fails_twice_while_the_server_runs_stops_the_project(plant, monkeypatch):  # noqa: F811
    odd, broken, real = plant.odd, [True], carried.rebuild

    def raises(project, **values):
        if broken and store.v2_dir(project) == store.v2_dir(odd.project):
            raise RuntimeError("something nobody thought of")
        return real(project, **values)

    monkeypatch.setattr(carried, "rebuild", raises)
    carried.ask_again(store.v2_dir(odd.project), "test")
    home = plant.client.get("/api/v2/home")
    assert home.status_code == 200 and "Other" in [item["name"] for item in home.json()["items"]], home.text
    until(lambda: isinstance(stopped_now(plant, odd), dict) and stopped_now(plant, odd)["reason"] == unstarted.START, 30)
    until(lambda: plant.folder(odd) == REVIEW, 30)
    plant.works(plant.other)
    broken.clear()
    until(lambda: stopped_now(plant, odd) is None and plant.folder(odd) == PASS, 30)
    plant.works(odd)


def test_an_older_ledger_that_names_another_folder_than_the_receipt_is_brought_together(plant):  # noqa: F811
    """The files left the pass folder by their receipts, the service stopped, and only then the ledger was put back: its list
    still has them in the pass folder."""
    odd = plant.odd
    back = damaged_ledger(odd)
    until(lambda: plant.folder(odd) == REVIEW, 60)
    plant.restarted(back)
    until(lambda: plant.folder(odd) == PASS, 60)
    plant.works(odd)


def test_a_project_file_that_breaks_while_the_server_runs_stops_the_project(plant, told):  # noqa: F811
    odd, before = plant.odd, len(told.verdicts(plant.odd.run))
    file = odd.settings.parent.parent / "project.json"
    kept = file.read_bytes()
    file.write_bytes(b"{")
    until(lambda: plant.folder(odd) == REVIEW and told.verdicts(odd.run)[before:] == [REVIEW], 60)
    assert [one["projectId"] for one in plant.client.get("/api/v2/home").raise_for_status().json()["stoppedProjects"]] == [odd.project["id"]]
    file.write_bytes(kept)
    until(lambda: plant.folder(odd) == PASS and told.verdicts(odd.run)[before:] == [REVIEW, PASS], 60)
    plant.works(odd)


# ---------------------------------------------------------------- the first page cannot read a project that is well

def of(plant, value):  # noqa: F811
    """Is this argument of the first project (its project, its store, or a file in it)?"""
    return plant.odd.project["project_dir"] in str(value.get("project_dir") if isinstance(value, dict) else value)


NO_DAMAGE = {
    "a busy catalogue": (photo_pages, "connection", sqlite3.OperationalError("database is locked")),
    "a full disk": (field_evidence, "pending_archives", sqlite3.OperationalError("database or disk is full")),
    "a folder of the installation": (operations_status, "status", PermissionError(13, "Permission denied", "/backups")),
    "a fault of the program": (operations_status, "status", TypeError("unsupported operand")),
    "another fault of the program": (operations_status, "status", RuntimeError("something nobody thought of")),
    "an index out of range": (operations_status, "status", IndexError("list index out of range")),
}


def not_now(plant, ends):  # noqa: F811
    """The first page while one project cannot be summarized, and after that."""
    for _ in range(2):
        home = plant.client.get("/api/v2/home").raise_for_status().json()
        assert [item["name"] for item in home["items"]] == ["Other"]
        said, = home["stoppedProjects"]
        assert (said["reason"], said["name"], said["message"]) == (unstarted.SUMMARY, "Odd", unstarted.MESSAGES[unstarted.SUMMARY])
        assert not re.search("합격|사본|백업|복원", said["message"]) and said["inspections"] == []
    causes = [record for record in plant.caplog.records if "goes on without a project" in record.getMessage()]
    assert len(causes) == 1 and causes[0].exc_info   # the log has the cause, once
    ends()

    def whole():
        home = plant.client.get("/api/v2/home").raise_for_status().json()
        return {item["name"] for item in home["items"]} == {"Odd", "Other"} and home["stoppedProjects"] == []
    # For five seconds after "database is locked" a page tries the file without waiting (``record_wait.remember``): something
    # written behind the answers at that moment leaves the project out once more.
    until(whole, 30)
    # A copy leaves the pass folder while its inspection cannot be read, after a second or two. How long this lasts here depends on
    # how long the pages wait for the file. It returns by itself.
    until(lambda: plant.folder(plant.odd) == PASS, 30)


@pytest.mark.parametrize("what", NO_DAMAGE)
def test_nobody_is_told_to_restore_a_project_that_only_could_not_be_summarized(plant, monkeypatch, what):  # noqa: F811
    module, name, exc = NO_DAMAGE[what]
    real, broken = getattr(module, name), [True]

    def raises(project, *args, **kwargs):
        if broken and of(plant, project):
            raise exc
        return real(project, *args, **kwargs)

    plant.caplog.clear()
    monkeypatch.setattr(module, name, raises)
    not_now(plant, broken.clear)


def test_a_locked_inspection_file_is_no_damaged_project(plant, monkeypatch):  # noqa: F811
    connect = sqlite3.connect
    monkeypatch.setattr(sqlite3, "connect", lambda path, *args, **kwargs: connect(path, *args, **dict(kwargs, timeout=.2)))
    plant.caplog.clear()
    held = connect(inspection.home(plant.odd.project) / run_id(plant.odd.run) / "run.sqlite", isolation_level=None)
    held.execute("pragma locking_mode=exclusive")
    held.execute("begin exclusive")
    held.execute("update run set spec=spec")

    def ends():
        held.execute("rollback")
        held.close()
    not_now(plant, ends)


@contextmanager
def being_written(plant, monkeypatch):  # noqa: F811
    """Another connection writes the inspection file of the first project. Nobody waits long for it."""
    connect = sqlite3.connect
    writer = connect(inspection.home(plant.odd.project) / run_id(plant.odd.run) / "run.sqlite", isolation_level=None)
    with monkeypatch.context() as patch:
        patch.setattr(sqlite3, "connect", lambda path, *args, **kwargs: connect(
            path, *args, **(dict(kwargs, timeout=.2) if "run.sqlite" in str(path) else kwargs)))
        writer.execute("begin exclusive")
        try:
            yield
        finally:
            writer.execute("rollback")
            writer.close()


@contextmanager
def no_other_look(plant, monkeypatch):  # noqa: F811
    """The comparison of what the receivers hold looks at the photo as well. Here only the case looks."""
    came = []
    with monkeypatch.context() as patch:
        patch.setattr(notice_follow, "follow", came.append)
        until(lambda: store.v2_dir(plant.odd.project) in came, 30)   # so the look that was under way is over
        yield


def an_hour_later(project):
    """As if the looks that met a writer until now had been an hour ago."""
    for kept in unstarted._busy[str(store.v2_dir(project))].values():
        kept[0] -= 3600
        kept[2] -= 3600


def test_a_file_that_is_being_written_ends_no_pass_until_that_lasts(plant, told, by_hand, monkeypatch):  # noqa: F811
    """R800: the copy lay in the review folder for as long as somebody wrote the inspection. Two looks that met a writer,
    an hour apart, are two writers. The third in a row says that nobody can confirm the pass."""
    odd, before = plant.odd, len(told.verdicts(plant.odd.run))
    monkeypatch.setattr(unstarted, "LOOK_APART", 60)   # a round can take longer than a second here
    with being_written(plant, monkeypatch):
        with no_other_look(plant, monkeypatch):
            for _ in range(2):
                by_hand.round()
                by_hand.round()   # at once: the same writer
                assert plant.folder(odd) == PASS
                (first, looks, last), = unstarted._busy[str(store.v2_dir(odd.project))].values()
                an_hour_later(odd.project)
            assert looks == 2 and told.verdicts(odd.run)[before:] == []
            by_hand.round()
            assert plant.folder(odd) == REVIEW
        until(lambda: told.verdicts(odd.run)[before:] == [REVIEW], 30)
    by_hand.gate.open = True
    until(lambda: plant.folder(odd) == PASS and told.verdicts(odd.run)[before:] == [REVIEW, PASS], 30)
    plant.works(odd)


def test_a_notice_waits_while_the_inspection_is_being_written(plant, told, monkeypatch):  # noqa: F811
    """R797: the receiver heard first that the file of the inspection is lost, and that a backup is to be restored."""
    directory, identifier = store.v2_dir(plant.odd.project), run_id(plant.odd.run) + "-1"
    with decision_records.connection(directory) as db:
        notice = json.loads(db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()[0])
    monkeypatch.setattr(live_copies, "retry_waiting", lambda project: 0)
    with no_other_look(plant, monkeypatch):
        with being_written(plant, monkeypatch):
            for _ in range(2):
                assert decision_records._published(directory, notice) is None
                an_hour_later(plant.odd.project)
        assert decision_records._published(directory, notice)["verdict"] == PASS
        assert not unstarted._busy.get(str(directory))   # that look found the file free: the next writer is another one
        with being_written(plant, monkeypatch):
            for _ in range(2):
                assert decision_records._published(directory, notice) is None
                an_hour_later(plant.odd.project)
            late = decision_records._published(directory, notice)
            assert (late["verdict"], late["reasons"]) == (REVIEW, ["inspection_unavailable"])


def test_the_limit_of_a_busy_file_is_not_started_again_by_a_retry(plant, told, by_hand, monkeypatch):  # noqa: F811
    """Each look meets a writer, and between the looks nobody writes."""
    odd, before, looks = plant.odd, len(told.verdicts(plant.odd.run)), 0
    monkeypatch.setattr(unstarted, "BUSY_SECONDS", 3)
    with no_other_look(plant, monkeypatch):
        began = time.monotonic()
        while plant.folder(odd) == PASS:
            assert time.monotonic() - began < 30
            with being_written(plant, monkeypatch):
                by_hand.round()
            looks += 1
            time.sleep(.3)
    assert time.monotonic() - began >= 3 and looks > 2
    by_hand.gate.open = True
    until(lambda: plant.folder(odd) == PASS and told.verdicts(odd.run)[-1:] == [PASS], 30)
    assert told.verdicts(odd.run)[before:] in ([], [REVIEW, PASS])   # the receiver may have been asked for in a pause


def test_a_photo_met_while_it_was_written_is_looked_at_in_every_round(plant, told, by_hand, monkeypatch):  # noqa: F811
    """The passes of a large project are compared in turns that can lie far apart. One that could not be asked does not wait
    for its turn: how long it stands unconfirmed does not depend on the size of the project."""
    odd, key = plant.odd, str(store.v2_dir(plant.odd.project))
    with no_other_look(plant, monkeypatch), being_written(plant, monkeypatch):
        by_hand.round()
        assert plant.folder(odd) == PASS and unstarted.busy_photos(odd.project) == [run_id(odd.run) + "-1"]
        for looks in (2, 3):
            an_hour_later(odd.project)
            live_copies._met_a_writer(odd.project)
            assert [kept[1] for kept in unstarted._busy[key].values()] == [looks]
    by_hand.gate.open = True
    until(lambda: plant.folder(odd) == PASS and not unstarted.busy_photos(odd.project), 30)


LOST = {"no file": lambda file: file.unlink(), "no database": lambda file: file.write_bytes(b"no database" * 1000)}


@pytest.mark.parametrize("old", (False, True), ids=("", "an old record of the model"))
@pytest.mark.parametrize("what", LOST)
def test_a_lost_or_damaged_file_is_not_taken_for_a_busy_one(plant, told, monkeypatch, what, old):  # noqa: F811
    """An old record of the model does not say what judged it, so the file is opened for that already (BF2)."""
    directory, identifier = store.v2_dir(plant.odd.project), run_id(plant.odd.run) + "-1"
    with decision_records.connection(directory) as db:
        if old:
            assert db.execute("""update mes.decisions set body=json_remove(json_set(body,'$.humanVerdict',null),'$.passBasis')
                                 where id=?""", (identifier,)).rowcount == 1
        notice = json.loads(db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()[0])
    LOST[what](inspection.home(plant.odd.project) / run_id(plant.odd.run) / "run.sqlite")
    said = decision_records._published(directory, notice)
    assert (said["verdict"], said["reasons"]) == (REVIEW, ["inspection_unavailable"]) and not unstarted._busy.get(str(directory))


def test_the_log_has_what_a_comparison_raised_after_the_start_stopped_waiting_for_it(plant, monkeypatch):  # noqa: F811
    go = threading.Event()

    def ensure(project, **kwargs):
        assert go.wait(30)
        raise RuntimeError("the comparison of a project without inspections")

    with monkeypatch.context() as patch:
        patch.setattr(carried, "ensure", ensure)
        thread = carried.start_check(plant.odd.project, wait=.05)
        plant.caplog.clear()
        go.set()
        thread.join(30)
    said, = [record for record in plant.caplog.records if "comparison" in record.getMessage()]
    assert said.exc_info[1] is thread.failure


# ---------------------------------------------------------------- every list and summary, for everybody

def everywhere(part, model, neighbour):
    """The addresses of every list and summary of this project, with what the screens ask of them."""
    now = datetime.now(timezone.utc)
    day = f"start={(now - timedelta(days=1)).isoformat()}&end={(now + timedelta(days=1)).isoformat()}".replace("+", "%2B")
    routes = {part.base + path.partition("{project_id}")[2] for method, path, _ in served(part.app)
              if method == "GET" and re.fullmatch(r"/api/v2/projects/\{project_id\}[^{]*", path)}
    assert {part.base + path for path in ("/review", "/inspections", "/operations-status", "/decisions", "/operation-trends",
                                          "/operation-day", "/decision-search", "/disk-usage", "/review/disagreements")} <= routes
    review = [f"/review?limit=100&{one}" for one in (
        "summary=true", "summary=true&includeOtherProjects=true", "includeClaimed=true", "summary=true&kind=second&source=inspection",
        *("kind=" + kind for kind in ("inspection", "blocked", "second", "line", "photo", "expert", "proposal")))]
    more = ("/decision-summary?" + day, "/decision-search?verdict=합격", "/decision-search?verdict=재검", "/decision-search?q=part",
            "/review/settings/raise?percent=0", f"/models/{model}/calibration", f"/models/{model}/designation-preview")
    return ["/api/v2/home", "/api/v2/projects", neighbour, *(neighbour + path for path in ("/photos", "/rows", "/results.csv")),
            *sorted(routes), *(part.base + path for path in (*review, *more))]


@pytest.mark.parametrize("way", WAYS)
def test_an_inspection_that_does_not_open_keeps_no_list_from_anybody(plant, member, way):  # noqa: F811
    """Three photos of one inspection: one waits, a person rejected one and passed one. Whoever could read a list goes on
    reading it, the photos are a pass in none, and the inspection is named."""
    odd, client = plant.odd, plant.client
    odd.app = plant.app
    run, _ = inspect(client, odd.base, ("waits.png", 150), ("reject.png", 165), ("pass.png", 180))
    percent(client, odd.base, 100)
    answer(client, run, "NG", 2).raise_for_status()
    answer(client, run, "OK", 3).raise_for_status()
    user = next(one["id"] for one in plant.app.state.accounts.users() if one["username"] == "neighbour")
    name, model = run_id(run), json.loads(spec_of(odd.project, run))["modelId"]
    readers = {}
    for role in ("admin", "manager", "inspector", "viewer"):
        if role != "admin":
            client.put(odd.base + "/access/assignment", json=dict(userId=user, role=role)).raise_for_status()
        who = client if role == "admin" else member
        readers[role] = {path: who.get(path).status_code for path in everywhere(odd, model, odd.run)}
        assert not [path for path, code in readers[role].items() if code >= 500], readers[role]
        assert 200 in readers[role].values()

    def waiting():
        rows = client.get(odd.base + "/review?limit=100").raise_for_status().json()["items"]
        return sorted(row["id"] for row in rows if row.get("run") == name)

    listed = waiting()
    assert f"inspection/{name}-1" in listed, listed
    back = way(inspection.home(odd.project) / name / "run.sqlite")
    try:
        for role in readers:
            if role != "admin":
                client.put(odd.base + "/access/assignment", json=dict(userId=user, role=role)).raise_for_status()
            who = client if role == "admin" else member
            for path, before in readers[role].items():
                answered = who.get(path)
                assert answered.status_code == before, (role, path, answered.text[:300])
            for path in ("/review?limit=100", "/review?limit=100&includeClaimed=true"):
                rows = who.get(odd.base + path)
                assert rows.status_code != 200 or not [row for row in rows.json()["items"] if row.get("run") == name], path
        book = {row["decisionId"]: row["verdict"] for row in client.get(odd.base + "/decisions?limit=100").json()["items"]}
        assert [book[f"{name}-{pid}"] for pid in (1, 2, 3)] == [REVIEW, "불합격", REVIEW]
        found = client.get(odd.base + "/decision-search?verdict=합격").json()["items"]
        assert not [row for row in found if row["decisionId"].startswith(name)]
        assert name in lifecycle.references(odd.project, store.read_state(odd.project), "another-model")
        until(lambda: isinstance(stopped_now(plant, odd), dict), 30)
        said, home = plant.stopped(odd, unstarted.INSPECTIONS)
        assert said["inspections"] == [name] and {item["name"] for item in home["items"]} == {"Odd", "Other"}
    finally:
        back()
    until(lambda: stopped_now(plant, odd) is None, 30)
    assert waiting() == listed
    assert name not in lifecycle.references(odd.project, store.read_state(odd.project), "another-model")


def spec_of(project, run):
    with inspection.connection(inspection.home(project) / run_id(run)) as db:
        return db.execute("select spec from run").fetchone()[0]


def test_a_fault_in_status_is_an_unknown_summary_and_never_a_restore(plant, monkeypatch, caplog):
    odd, status = plant.odd, inspection.status
    name = run_id(odd.run)

    def broken(root, *args, **kwargs):
        if root.name == name:
            raise TypeError("summary arithmetic")
        return status(root, *args, **kwargs)

    monkeypatch.setattr(inspection, "status", broken)
    caplog.clear()
    for _ in range(2):
        page = plant.client.get("/api/v2/home").raise_for_status().json()
        assert not unstarted.unreadable_inspections(odd.project)
        assert {i["name"] for i in page["items"]} == {"Other"}
        assert [i["reason"] for i in page["stoppedProjects"]] == [unstarted.SUMMARY]
    assert len([r for r in caplog.records if name in r.getMessage() and r.exc_info]) == 1

    clock = unstarted.time.monotonic() + 1
    monkeypatch.setattr(unstarted, "time", SimpleNamespace(monotonic=lambda: clock))
    for count in [2, 2, 3]:
        clock += unstarted.SAY_AGAIN_SECONDS
        assert not unstarted.inspection_unreadable(odd.project, name, TypeError("summary arithmetic"))
        assert len([r for r in caplog.records if name in r.getMessage() and r.exc_info]) == count


@pytest.mark.parametrize("failure", [sqlite3.OperationalError("database is locked"), TypeError("resume")],
                         ids=["locked", "calculation"])
def test_start_retries_a_live_inspection_without_a_restore_notice(plant, by_hand, monkeypatch, failure):
    odd = plant.odd
    root = inspection.home(odd.project) / run_id(odd.watch)
    original, resume = inspection.connection, inspection.resume_inspections
    attempts = []

    def fail_once(folder, *args, **kwargs):
        if folder == root:
            attempts.append(folder)
            if len(attempts) == 1:
                raise failure
        return original(folder, *args, **kwargs)

    def at_start(*args, **kwargs):
        with monkeypatch.context() as patch:
            patch.setattr(inspection, "connection", fail_once)
            return resume(*args, **kwargs)

    monkeypatch.setattr(inspection, "resume_inspections", at_start)
    plant.restarted(lambda: None)
    assert attempts == [root] and root not in inspection._workers
    assert not unstarted.unreadable_inspections(odd.project)
    by_hand.round()
    assert root in inspection._workers
    assert stopped_now(plant, odd) is None
    assert not plant.client.get("/api/v2/home").raise_for_status().json()["stoppedProjects"]
    plant.sees(odd, "again")


@pytest.mark.parametrize("table,column", [("photos", "result"), ("evidence", "details"),
                                           ("status_counts", "bucket")])
def test_truncated_photo_stays_unreadable_across_rounds(plant, by_hand, table, column):
    odd, name = plant.odd, run_id(plant.odd.run)
    file = inspection.home(odd.project) / name / "run.sqlite"
    with closing(sqlite3.connect(file)) as db, db:
        db.execute("begin immediate")
        # As damage leaves it, without the indexes and triggers that refuse malformed JSON.
        for kind, key in db.execute("""select type,name from sqlite_master where tbl_name=?
                                       and type in ('index','trigger') and sql is not null""", (table,)).fetchall():
            db.execute(f'drop {kind} "{key}"')
        assert db.execute(f"update {table} set {column}=substr({column},1,length({column})/2)").rowcount == 1
    for turn in range(3):
        if turn:
            by_hand.round()
            assert name in unstarted.unreadable_inspections(odd.project)
        home = plant.client.get("/api/v2/home").raise_for_status().json()
        assert [s["inspections"] for s in home["stoppedProjects"]] == [[name]]
        assert next(p for p in home["items"] if p["name"] == "Odd")["latestRun"]["id"] == run_id(odd.watch)
        rows = plant.client.get(odd.base + "/decisions").raise_for_status().json()["items"]
        assert next(r for r in rows if r["decisionId"] == name + "-1")["verdict"] != PASS
    assert plant.folder(odd) == REVIEW


def test_the_operation_page_counts_a_run_the_list_could_not_summarize(plant, monkeypatch):
    odd, real = plant.odd, inspection.status
    name = run_id(odd.run)

    def broken(root, *args, **kwargs):
        if root.name == name:
            raise TypeError("list calculation")
        return real(root, *args, **kwargs)

    for method, count in [(broken, 1), (broken, 1), (real, 0)]:
        monkeypatch.setattr(inspection, "status", method)
        listing = plant.client.get(odd.base + "/inspections").raise_for_status().json()
        assert listing.get("unreadable", []) == ([name] if count else [])
        items = listing["items"]
        assert (name not in {i["id"] for i in items}) == bool(count)
        page = plant.client.get(odd.base + "/operations-status").raise_for_status().json()
        assert page["stopped"] is None and page["omittedInspectionCount"] == count


def test_inspection_pages_count_unreadable_rows_without_opening_skipped_runs(monkeypatch, tmp_path):
    ids = [f"{n:032x}" for n in range(120)]
    broken = {ids[4], ids[89]}
    opened = []
    jobs = sqlite3.connect(":memory:")
    jobs.execute("create table jobs(id,kind,project_key,created_ns,spec_json)")
    jobs.executemany("insert into jobs values(?,'inspection','p',?,'{}')", [(jid, -n) for n, jid in enumerate(ids)])

    def read(root, **_):
        opened.append(root.name)
        if root.name in broken:
            raise sqlite3.DatabaseError("damaged receipt")
        return {"id": root.name}

    monkeypatch.setattr(inspection, "ledger", lambda: SimpleNamespace(_connect=lambda: jobs))
    monkeypatch.setattr(inspection, "home", lambda _: tmp_path)
    monkeypatch.setattr(inspection, "launch", lambda *_: None)
    monkeypatch.setattr(inspection, "status", read)
    monkeypatch.setattr(inspection, "actor", lambda _: None)
    monkeypatch.setattr(inspection, "_status_for_reader", lambda row, *_: row)
    monkeypatch.setattr(inspection.display_names, "display_zone", lambda _: None)
    monkeypatch.setattr(held_now, "read", lambda *_, **__: held_now.Held())
    monkeypatch.setattr(store, "run_file", lambda _: True)
    monkeypatch.setattr(unstarted, "summary_read", lambda *_: None)
    monkeypatch.setattr(unstarted, "inspection_unreadable", lambda *_: True)
    seen = []
    with closing(jobs):
        for offset in (0, 50, 100):
            opened.clear()
            page = inspection._inspection_page({"project_dir": "p"}, SimpleNamespace(state=SimpleNamespace()),
                                               {}, "available", None, 50, len(seen), held_now.Moment({"project_dir": "p"}, {}))
            assert opened == ids[offset:offset + 50]
            assert set(page.get("unreadable", [])) == broken.intersection(opened)
            seen.extend(row["id"] for row in page["items"])
            seen.extend(page.get("unreadable", []))
    assert sorted(seen) == ids
