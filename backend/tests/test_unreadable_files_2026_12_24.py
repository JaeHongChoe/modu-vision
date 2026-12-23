"""A file of one project that is there and cannot be read: who is told, which files move, and what everybody else still sees.

The application is started for real, with two projects (``plant``)."""
import json
import os
import re
import sqlite3
import time
from contextlib import closing
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.api.v2 import carried, decision_records, inspection, live_copies, store, unstarted
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_copy_folders_follow_2026_12_23 import PASS, REVIEW
from backend.tests.test_crosscheck_paths import until
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_one_project_stops_no_start_2026_12_23 import plant  # noqa: F401  (fixture)
from backend.tests.test_record_recovery_2026_12_23 import answer
from backend.tests.test_team_server import ORIGIN, PASSWORD, login, team  # noqa: F401  (fixture)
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
        real(plant.app, plant.odd.project)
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


def damaged_ledger(part):
    """Its pages are other bytes. The heading stays, so that it opens."""
    file = ledger_of(part)
    with closing(sqlite3.connect(file)) as db:
        db.execute("pragma wal_checkpoint(truncate)")
    kept = file.read_bytes()
    with file.open("r+b") as out:   # in place, as damage comes
        out.seek(4096)
        out.write(b"\xff" * (len(kept) - 4096))

    def back():
        for more in file.parent.glob(file.name + "-*"):
            more.unlink()
        file.write_bytes(kept)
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
    if form == "catalogue" and while_running:
        # Its live inspection reads the settings all the time: it stopped, says so, and a person continues it, as before.
        assert plant.client.get(odd.watch).json()["stopReason"]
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
            seen.append([notice["verdict"] for notice in told.sent[before:]])
        return real(app, directory, waiting)

    monkeypatch.setattr(inspection, "start_project", started)
    back()
    until(lambda: stopped_now(plant, odd) is None, 60)
    until(lambda: told.verdicts(odd.run)[-1] == PASS, 30)
    assert seen and all(said and set(said) == {REVIEW} for said in seen), seen
    words = [notice["verdict"] for notice in told.sent[before:]]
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
