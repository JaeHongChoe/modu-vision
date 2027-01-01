"""One project that cannot be started or read stops no other, and says why (``unstarted``).

The application is started for real (``with client``), with two projects. Each has a photo a person passed, whose file is in
the pass folder, and a watch that ran when the service stopped."""
import json
import logging
import os
import sqlite3
import sys
import threading
import time
import traceback
from collections import Counter
from contextlib import closing
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.api.v2 import carried, decision_records, drift_watch, inspection, live_copies, pass_stops, store, unstarted
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_copy_folders_follow_2026_12_23 import PASS, REVIEW
from backend.tests.test_crosscheck_paths import shade, until
from backend.tests.test_crosscheck_verdict import (  # noqa: F401  (stored_evaluation_pass: autouse fixture)
    allow_exception, decide, goodbad, held_pass, model_pass, stand_in, stored_evaluation_pass, terminal,
)
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart, infer
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_record_recovery_2026_12_23 import answer
from backend.tests.test_team_server import ORIGIN, PASSWORD, login, team  # noqa: F401  (fixture)
from backend.tests.test_unreadable_evidence_2026_12_23 import inspect, words
from backend.tests.test_verdict_enumeration import _copy, _people, _put_back
from backend.tests.test_waiting_pass_outputs_2026_12_22 import Receiver

MEMORY = ((carried, ("_built", "_dirty", "_stale", "_behind", "_checking", "_failed", "_without_settings")),
          (live_copies, ("_starting", "_retry_at", "_compare_at", "_waiting", "_unseen", "_corrected", "_unread_runs", "_open_since",
                         "_closed", "_withheld")),
          (pass_stops, ("_unread", "_said", "_not_started", "_beginning")), (decision_records, ("_sure",)))


def files_rest(seconds=30):
    """A stop of the service ends its process. Here the threads that move copies outlast it, and one can still store what it did
    in the file of an inspection: a file that is exchanged meanwhile would be damaged. One that hangs is not waited for longer."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        movers = {thread.ident for thread in threading.enumerate() if thread.name.startswith("pass-copy")}
        frames = [frame for ident, frame in sys._current_frames().items() if ident in movers]
        busy = any(step.f_globals.get("__name__") == live_copies.__name__ for frame in frames for step, _ in traceback.walk_stack(frame))
        if not busy and live_copies._mover._work_queue.empty() and live_copies._settlement._work_queue.empty():
            return
        time.sleep(.02)


class Plant:
    def __init__(self, client, app, place, caplog):
        self.client, self.app, self.place, self.caplog, self.parts = client, app, place, caplog, {}

    def add(self, name, number, monkeypatch):
        _, base, project = goodbad(self.app.state.core, self.client, name)
        _people(self.app, self.client, base, monkeypatch)["member"].close()
        sent = self.client.post(base + "/models/model/inspections/upload",
                                files=[("files", (f"part{number}.png", shade(200 + number), "image/png"))]).raise_for_status()
        run = base + "/inspections/" + sent.json()["id"]
        summary = terminal(self.client, run)
        assert decide(self.client, run, summary, 1, "OK", 0, visibleMs=700).status_code == 200
        out = self.place / "out"
        known = set(out.iterdir())
        self.client.post(run + "/copy", json={"folder": "sorted"}).raise_for_status()
        copy, = {path for path in out.iterdir() if path.is_dir() and not path.name.startswith(".")} - known
        watch = self.client.post(base + "/models/model/inspections/watch",
                                 json={"folder": f"cam{number}", "quietSeconds": .1}).raise_for_status()
        part = self.parts[name] = SimpleNamespace(
            name=name, number=number, base=base, project=project, run=run, copy=copy, watch=f"{base}/inspections/{watch.json()['id']}",
            settings=store.v2_dir(project) / "catalog.sqlite")
        self.sees(part, "first")
        assert self.folder(part) == PASS
        return part

    def sees(self, part, name):
        """The watch of this project takes a new photo of its folder."""
        before = self.client.get(part.watch).raise_for_status().json()["processed"]
        (self.place / f"cam{part.number}" / f"{name}.png").write_bytes(shade(40 + 20 * before + part.number))
        until(lambda: self.client.get(part.watch).json()["processed"] > before, 30)

    def folder(self, part):
        """Where the copy lies. The folders are listed one after the other, so a copy that is renamed from one into the other
        meanwhile can be in neither list, or in both: it is asked again then."""
        for _ in range(20):
            found = [path.parent.name for path in part.copy.rglob("*.png") if not path.name.startswith(".")]
            if len(found) == 1:
                return found[0]
            time.sleep(.05)
        raise AssertionError(found)

    def restarted(self, between):
        """The service stops, ``between`` happens to the files, and it starts with nothing in memory."""
        self.client.__exit__(None, None, None)
        until(lambda: not inspection._workers, 30)
        files_rest()
        between()
        for module, names in MEMORY:
            for name in names:
                getattr(module, name).clear()
        self.caplog.clear()
        self.client.__enter__()

    def works(self, part, name="after"):
        """The pages of this project answer, its pass stands in the pass folder and its watch goes on."""
        for path in ("", "/inspections", "/operations-status", "/review", "/decisions?limit=5", "/photos"):
            answer = self.client.get(part.base + path)
            assert answer.status_code == 200, (path, answer.text)
        assert self.client.get(part.base + "/operations-status").json()["stopped"] is None
        row, = self.client.get(part.run + "/photos").json()["items"]
        assert row["decision"] == "OK" and not row.get("handoutStop"), row
        assert self.folder(part) == PASS
        self.sees(part, name)

    def stopped(self, part, reason, client=None):
        """What the operation page and the first page say of it."""
        client = client or self.client
        shown = client.get(part.base + "/operations-status")
        assert shown.status_code == 200, shown.text
        said, home = shown.json()["stopped"], client.get("/api/v2/home").raise_for_status().json()
        assert said and said["reason"] == reason and said["since"] and "관리자" in said["message"] and "백업" in said["message"]
        assert said in home["stoppedProjects"]
        return said, home

    def refused(self, part, code):
        for path in ("", "/inspections", "/review", "/decisions", "/photos"):
            answer = self.client.get(part.base + path)
            assert (answer.status_code, answer.json()["code"]) == (503, code), (path, answer.text)
            assert "관리자" in answer.json()["message"]


@pytest.fixture
def plant(team, tmp_path_factory, monkeypatch, caplog):  # noqa: F811
    app, client = team
    place = tmp_path_factory.mktemp("folders")
    for name in ("cam1", "cam2", "out"):
        (place / name).mkdir()
    config = place / "folders.json"
    config.write_text(json.dumps({"input": {name: str(place / name) for name in ("cam1", "cam2")},
                                  "output": {"sorted": str(place / "out")}}), encoding="utf-8")
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", ":".join(str(place / name) for name in ("cam1", "cam2", "out")))
    stand_in(monkeypatch, held_pass)
    monkeypatch.setattr(inspection, "load_watch_model", lambda request, project, recipe: object())
    monkeypatch.setattr(carried, "RETRY_SECONDS", .5)
    monkeypatch.setattr(live_copies, "RETRY_SECONDS", .5)
    client.__enter__()
    try:
        client.headers.update(login(client, "admin"))
        plant = Plant(client, app, place, caplog)
        plant.odd, plant.other = plant.add("Odd", 1, monkeypatch), plant.add("Other", 2, monkeypatch)
        yield plant
    finally:
        client.__exit__(None, None, None)
        until(lambda: not inspection._workers, 30)


def settings_are(part, body):
    """As damage leaves them: without the triggers and indexes of the table, which would refuse this content. In one
    transaction: a running server that opens the settings between two of these steps makes the triggers again."""
    with closing(sqlite3.connect(part.settings, timeout=30)) as db, db:
        db.execute("begin immediate")
        for kind, name in db.execute("""select type,name from sqlite_master where tbl_name='meta' and sql is not null
                                        and type in ('trigger','index')""").fetchall():
            db.execute(f'drop {kind} "{name}"')
        db.execute("update meta set body=?", (body,))


def no_json(part):
    settings_are(part, "{")


def no_object(part):
    settings_are(part, "[]")


def no_database(part):
    for file in part.settings.parent.glob("catalog.sqlite-*"):
        file.unlink()
    part.settings.write_bytes(b"\xff" * 4096 + part.settings.read_bytes()[4096:])


def files_of(part):
    return {file: file.read_bytes() for file in part.settings.parent.glob("catalog.sqlite*")}


def put_back(part, files):
    """With one rename for each file. Deleted first and written again, the settings are missing for a moment: a running server
    that looks then makes empty ones, its live inspection finds no operating model, and they can end up over the backup."""
    for file in part.settings.parent.glob("catalog.sqlite-*"):
        file.unlink()
    for file, data in files.items():
        beside = file.with_name(".kept-" + file.name)
        beside.write_bytes(data)
        os.replace(beside, file)


@pytest.mark.parametrize("damage", (no_json, no_object, no_database))
def test_a_project_whose_settings_cannot_be_read_stops_no_start(plant, damage):
    odd, other, kept = plant.odd, plant.other, {}

    def damaged():
        kept.update(files_of(odd))
        damage(odd)

    plant.restarted(damaged)
    plant.works(other)
    until(lambda: plant.folder(odd) == REVIEW, 30)
    said, home = plant.stopped(odd, unstarted.SETTINGS)
    assert (said["projectId"], said["name"]) == (odd.project["id"], "Odd") and "재검 폴더" in said["message"]
    assert [item["name"] for item in home["items"]] == ["Other"]
    plant.refused(odd, unstarted.SETTINGS)
    told = [record for record in plant.caplog.records if "could not be started" in record.getMessage()]
    assert len(told) == 1 and odd.project["id"] in told[0].getMessage() and told[0].levelno == logging.ERROR
    # The backup is put back while the server runs: nobody has to start it again.
    put_back(odd, kept)
    until(lambda: plant.client.get(odd.base + "/operations-status").json()["stopped"] is None, 30)
    until(lambda: plant.folder(odd) == PASS, 30)
    plant.works(odd)
    assert plant.client.get("/api/v2/home").json()["stoppedProjects"] == []


def test_a_project_file_that_is_no_json_stops_no_start_either(plant):
    """Nobody can open such a project. The first page names it, and its files leave the pass folder all the same."""
    odd, other = plant.odd, plant.other
    file = odd.settings.parent.parent / "project.json"
    kept = file.read_bytes()
    plant.restarted(lambda: file.write_bytes(b"{"))
    plant.works(other)
    until(lambda: plant.folder(odd) == REVIEW, 30)
    said, = plant.client.get("/api/v2/home").raise_for_status().json()["stoppedProjects"]
    assert (said["projectId"], said["reason"]) == (odd.project["id"], unstarted.START)
    file.write_bytes(kept)
    until(lambda: plant.client.get("/api/v2/home").json()["stoppedProjects"] == [], 30)
    until(lambda: plant.folder(odd) == PASS, 30)
    plant.works(odd)


def test_a_ledger_that_is_no_database_gives_no_record_and_no_pass_and_stops_no_start(plant):
    """The release that answers no line asks every ledger for line records (``line_records``). This one cannot say: its project
    is held alone."""
    odd, other, kept = plant.odd, plant.other, {}
    ledger = odd.settings.parent / decision_records.FILE

    def damaged():
        kept.update({file: file.read_bytes() for file in ledger.parent.glob(ledger.name + "*")})
        for file in kept:
            file.unlink()
        ledger.write_bytes(b"no database at all " * 400)

    plant.restarted(damaged)
    plant.works(other)
    until(lambda: plant.folder(odd) == REVIEW, 30)
    for path in ("/decisions", "/decision-search?verdict=합격", "/inspections", "/photos", odd.run.removeprefix(odd.base) + "/photos"):
        answer = plant.client.get(odd.base + path)
        said = {item.get("verdict") for item in answer.json().get("items", [])} | {
            item.get("decision") for item in answer.json().get("items", [])}
        assert not said & {PASS, "OK"}, (path, answer.status_code, answer.text)
    assert ledger.read_bytes() == b"no database at all " * 400


def test_settings_that_become_unreadable_while_the_server_runs_are_told(plant):
    odd, other, kept = plant.odd, plant.other, _copy(plant.odd.settings)
    no_json(odd)
    said, home = plant.stopped(odd, unstarted.SETTINGS)
    assert said["name"] == "Odd" and [item["name"] for item in home["items"]] == ["Other"]
    plant.refused(odd, unstarted.SETTINGS)
    until(lambda: plant.folder(odd) == REVIEW, 30)
    plant.works(other)
    _put_back(kept, odd.settings)
    until(lambda: plant.client.get(odd.base + "/operations-status").json()["stopped"] is None, 30)
    until(lambda: plant.folder(odd) == PASS, 30)


@pytest.mark.parametrize("damage", (no_json, no_object))
def test_what_a_loop_meets_again_in_every_round_is_in_the_log_once(plant, monkeypatch, damage):
    """The loops of the sender, the change watch, the mail and the follow-up come back every moment. Each says once for a
    project what it cannot do, and says it again when it has worked in between."""
    rounds, tick = [], drift_watch.tick

    def counted(directory):
        rounds.append(directory)
        return tick(directory)

    def said():
        return Counter((record.getMessage(), str(record.exc_info[1])) for record in plant.caplog.records if record.exc_info)

    monkeypatch.setattr(drift_watch, "tick", counted)
    kept, seen = _copy(plant.odd.settings), []
    for _ in range(2):
        plant.caplog.clear()
        damage(plant.odd)
        rounds.clear()
        until(lambda: rounds.count(store.v2_dir(plant.odd.project)) >= 12, 60)
        seen.append(said())
        assert any("Drift watch unavailable" in line for line, _ in seen[-1]) and set(seen[-1].values()) == {1}, seen[-1]
        _put_back(kept, plant.odd.settings)
        rounds.clear()
        until(lambda: rounds.count(store.v2_dir(plant.odd.project)) >= 3, 60)
    plant.works(plant.other)


def test_daily_repeat_keeps_first_failure(monkeypatch, tmp_path, caplog):
    from types import SimpleNamespace
    now = 0
    monkeypatch.setattr(unstarted, "time", SimpleNamespace(monotonic=lambda: now))
    monkeypatch.setattr(unstarted, "_now", lambda: str(now))
    for now in (0, 1, 86399, 86400, 86401, 172800):
        unstarted.say(tmp_path, "step", ValueError("same"))
    assert sum("since 0" in record.message for record in caplog.records) == 3
    unstarted.works(tmp_path, "step")


def test_who_is_not_known_to_work_in_the_project_reads_no_name(plant, monkeypatch):
    from backend.api.v2 import operations_status
    monkeypatch.setattr(operations_status, "_copies_of_stopped", lambda _: pytest.fail("anonymous project"))
    odd = plant.odd
    plant.restarted(lambda: no_json(odd))
    plant.client.headers.update(login(plant.client, "member"))
    said, home = plant.stopped(odd, unstarted.SETTINGS)
    assert said["name"] is None and said["projectId"] is None and "Odd" not in json.dumps(home, ensure_ascii=False)
    assert plant.client.get(odd.base + "/operations-status/pass-copies?offset=20").raise_for_status().json() is None


def test_an_inspection_file_that_cannot_be_opened_stops_only_itself(plant):
    odd, other = plant.odd, plant.other
    file = inspection.home(odd.project) / run_id(odd.run) / "run.sqlite"
    kept = {}

    def damaged():
        kept[file] = file.read_bytes()
        for more in file.parent.glob("run.sqlite-*"):
            more.unlink()
        file.write_bytes(b"\xff" * len(kept[file]))

    plant.restarted(damaged)
    plant.works(other)
    until(lambda: plant.folder(odd) == REVIEW, 30)
    said, home = plant.stopped(odd, unstarted.INSPECTIONS)
    assert said["inspections"] == [run_id(odd.run)] and {item["name"] for item in home["items"]} == {"Odd", "Other"}
    listed = plant.client.get(odd.base + "/inspections").raise_for_status().json()["items"]
    assert [row["id"] for row in listed] == [run_id(odd.watch)]
    plant.sees(odd, "after")   # the other inspection of the same project went on
    file.write_bytes(kept[file])
    until(lambda: plant.client.get(odd.base + "/operations-status").json()["stopped"] is None, 30)
    until(lambda: plant.folder(odd) == PASS, 30)
    assert len(plant.client.get(odd.base + "/inspections").json()["items"]) == 2


def test_an_installation_ledger_without_the_rows_of_a_project_stops_no_start(plant):
    odd, other = plant.odd, plant.other

    def rows_gone():
        with inspection.ledger()._connect() as db:
            db.execute("pragma foreign_keys=off")
            for table, column in (("events", "job_id"), ("jobs", "id")):
                if db.execute("select 1 from sqlite_master where name=?", (table,)).fetchone():
                    db.execute(f"delete from {table} where {column} in (select id from jobs where project_key=?)",
                               (odd.project["project_dir"],))
            db.commit()

    plant.restarted(rows_gone)
    plant.works(other)
    assert plant.client.get(odd.base).raise_for_status().json()["unlinkedInspections"] == 2
    assert plant.client.get(odd.base + "/operations-status").status_code == 200
    assert {item["name"] for item in plant.client.get("/api/v2/home").raise_for_status().json()["items"]} == {"Odd", "Other"}


@pytest.mark.parametrize("raises", ("recover_staging", "resume_inspections"))
def test_whatever_one_project_raises_holds_its_passes_until_it_starts(plant, monkeypatch, raises):
    odd, other, real = plant.odd, plant.other, getattr(inspection, raises)
    broken = [True]

    def odd_one_raises(*args):
        if broken and args[-1]["project_dir"] == odd.project["project_dir"]:
            raise RuntimeError("something nobody thought of")
        return real(*args)

    monkeypatch.setattr(inspection, raises, odd_one_raises)
    plant.restarted(lambda: None)
    plant.works(other)
    until(lambda: plant.folder(odd) == REVIEW, 30)
    plant.stopped(odd, unstarted.START)
    plant.refused(odd, unstarted.START)
    time.sleep(1.2)   # some more rounds: the log says it once
    assert len([1 for record in plant.caplog.records if "could not be started" in record.getMessage()]) == 1
    broken.clear()
    until(lambda: plant.client.get(odd.base + "/operations-status").json()["stopped"] is None, 30)
    until(lambda: plant.folder(odd) == PASS, 30)
    plant.works(odd)


def test_no_pass_leaves_in_any_round_before_the_last_step_of_the_start(plant, monkeypatch):
    """The step that raises comes after the comparison, which finds the pass standing in every round. The folder and the
    receiver are watched from the first failure on, through a second start of the service as well."""
    odd, broken, rounds, moves = plant.odd, [True], [], []
    receiver = Receiver(monkeypatch, odd.project)
    for word in ("NG", "OK"):
        answer(plant.client, odd.run, word).raise_for_status()
        until(lambda: receiver.verdicts(odd.run)[-1:] == [{"NG": "불합격", "OK": "합격"}[word]], 30)
    until(lambda: plant.folder(odd) == PASS, 30)
    rename, resume = live_copies._rename, inspection.resume_inspections

    def moved(name, source, new, dest, file=None):
        result = rename(name, source, new, dest, file)
        # A call without an open file recurses with it. Count a landed file
        # once, by its destination directory in this project's output.
        if file is not None:
            for path in odd.copy.rglob("*.png"):
                if path.name == new and os.path.samestat(path.parent.stat(), os.fstat(dest)):
                    moves.append(path.parent.name)
        return result

    def raises(app, request, project):
        if broken and project["project_dir"] == odd.project["project_dir"]:
            rounds.append((list(moves), receiver.verdicts(odd.run), plant.folder(odd)))
            raise RuntimeError("the last step of a start")
        return resume(app, request, project)

    monkeypatch.setattr(live_copies, "_rename", moved)
    monkeypatch.setattr(inspection, "resume_inspections", raises)
    before = len(receiver.verdicts(odd.run))
    for _ in range(2):
        plant.restarted(lambda: None)
        begin = len(rounds)
        until(lambda: len(rounds) >= begin + 3, 60)
        # ``moved`` notes a file after it has moved, so the folder alone does not say that the note is written.
        until(lambda: moves and plant.folder(odd) == REVIEW and receiver.verdicts(odd.run)[-1] == "재검", 30)
        plant.refused(odd, unstarted.START)
    plant.works(plant.other)
    assert set(moves) == {REVIEW} and receiver.verdicts(odd.run)[before:] == ["재검"], (moves, rounds)
    broken.clear()
    until(lambda: len(moves) > 1 and plant.folder(odd) == PASS and receiver.verdicts(odd.run)[-1] == "합격", 30)
    assert moves == [REVIEW, PASS] and receiver.verdicts(odd.run)[before:] == ["재검", "합격"]
    plant.works(odd)


def pages_of_home(client, limit):
    """Every page of the first page's answer, read as the client reads it (``web/src/api/http/client.ts``, ``pages``): a
    page that used fewer places than its limit is the last one."""
    out, offset = [], 0
    while True:
        page = client.get("/api/v2/home", params=dict(limit=limit, offset=offset)).raise_for_status().json()
        out.append(page)
        if page["places"] != limit:
            return out
        offset += page["places"]


@pytest.mark.parametrize("damage", ("start", "settings"))
def test_a_project_that_did_not_start_takes_no_other_off_the_first_page(plant, monkeypatch, damage):
    """The project that raises is among the first of the list, which begins with the newest."""
    more = [plant.client.post("/api/v2/projects", json=dict(name=f"More {n}", task="classification")).raise_for_status().json()["id"]
            for n in range(4)]
    listed = [item["projectId"] for item in plant.client.get("/api/v2/home").json()["items"]]
    assert set(listed) == {*more, plant.odd.project["id"], plant.other.project["id"]} and listed[1] == more[2]
    place, = (folder for folder in store.v2_dir(plant.odd.project).parent.parent.iterdir() if folder.name.endswith(more[2]))
    real = carried.start_check

    def raises(project, **values):   # a step that every project takes, one without an inspection as well
        if project["id"] == more[2]:
            raise RuntimeError("something nobody thought of")
        return real(project, **values)

    if damage == "start":
        monkeypatch.setattr(carried, "start_check", raises)
        plant.restarted(lambda: None)
    else:
        plant.restarted(lambda: no_json(SimpleNamespace(settings=place / "v2" / "catalog.sqlite")))
    listed.remove(more[2])
    for limit in (1, 2, 3, 5, 100):
        pages = pages_of_home(plant.client, limit)
        assert [item["projectId"] for page in pages for item in page["items"]] == listed, limit
        assert more[2] in {said["projectId"] for page in pages for said in page["stoppedProjects"]}, limit


def test_a_stopped_project_is_one_notice_for_every_reader_on_every_page(plant, monkeypatch):
    """More projects than a page holds, read as the screen reads them (``web/src/api/http/siteHttp.ts``, ``getHome``: a
    notice counts once for its ``noticeKey``), by an administrator, a manager, two inspectors and a viewer."""
    sent = [plant.client.post("/api/v2/projects", json=dict(name=f"More {n}", task="classification")) for n in range(104)]
    newest = sent[-1].raise_for_status().json()["id"]
    place, = (folder for folder in store.v2_dir(plant.odd.project).parent.parent.iterdir() if folder.name.endswith(newest))
    first, second = SimpleNamespace(settings=place / "v2" / "catalog.sqlite"), plant.odd   # the page each is on
    readers = {"admin": plant.client}
    for name, role in (("boss", "manager"), ("one", "inspector"), ("two", "inspector"), ("guest", "viewer")):
        user = plant.app.state.accounts.create_user(name, PASSWORD)
        for project in (newest, plant.odd.project["id"]):
            plant.client.put(f"/api/v2/projects/{project}/access/assignment",
                             json=dict(userId=user["id"], role=role)).raise_for_status()
        readers[name] = TestClient(plant.app, base_url=ORIGIN)
        readers[name].headers.update(login(readers[name], name))
    everyone = {part.project["id"] for part in (plant.odd, plant.other)} | {one.json()["id"] for one in sent}
    mine = {newest: "More 103", plant.odd.project["id"]: "Odd"}

    def read(client):
        end = time.monotonic() + 60
        until(lambda: client.get("/api/v2/home", params=dict(limit=100, offset=100)).status_code == 200, 60)
        while True:
            try:
                pages = pages_of_home(client, 100)
                break
            except httpx.HTTPStatusError as exc:
                # Startup writes can change the settings revision during all three walks of the first page.
                # Ask again as the screen does. Only a complete response can supply a notice.
                if (exc.response.status_code != 503 or exc.response.json().get("code") != "page_not_in_time"
                        or time.monotonic() + 5 >= end):
                    raise
                time.sleep(5)
        assert len(pages) == 2
        items = [item["projectId"] for page in pages for item in page["items"]]
        assert len(items) == len(set(items))
        return set(items), [{said["noticeKey"]: said for said in page["stoppedProjects"]} for page in pages]

    def back(project):   # (while it comes back between two pages, the later projects move on by one place)
        try:
            return project in {item["projectId"] for page in pages_of_home(plant.client, 100) for item in page["items"]}
        except httpx.HTTPStatusError:   # its records are being compared
            return False

    def told(stopped, reason):
        for name, client in readers.items():
            items, pages = read(client)
            assert items == everyone - set(stopped), name
            notices = {**pages[0], **pages[1]}
            assert len(notices) == len(stopped), (name, pages)
            assert {said["reason"] for page in pages for said in page.values()} == ({reason} if stopped else set())
            assert len({said["message"] for said in notices.values()}) == min(len(stopped), 1)
            known = name == "admin" or reason == unstarted.START   # its settings, which say who works in it, can be read
            assert {said["projectId"] for said in notices.values()} == (set(stopped) if known else {None} if stopped else set())
            text = json.dumps(list(notices.values()), ensure_ascii=False)
            assert known or not any(word in text for pair in mine.items() for word in pair), text

    try:
        told((), None)
        kept = {id(part): files_of(part) for part in (first, second)}
        plant.restarted(lambda: [no_json(part) for part in (first, second)])
        told(tuple(mine), unstarted.SETTINGS)
        put_back(first, kept[id(first)])
        until(lambda: back(newest), 60)
        told((plant.odd.project["id"],), unstarted.SETTINGS)
        put_back(second, kept[id(second)])
        until(lambda: back(plant.odd.project["id"]), 60)
        told((), None)

        real = carried.start_check
        with monkeypatch.context() as broken:
            def raises(project, **values):
                if project["id"] == plant.odd.project["id"]:
                    raise RuntimeError("something nobody thought of")
                return real(project, **values)
            broken.setattr(carried, "start_check", raises)
            plant.restarted(lambda: None)
            told((plant.odd.project["id"],), unstarted.START)
        until(lambda: back(plant.odd.project["id"]), 60)
        told((), None)
    finally:
        for name, client in readers.items():
            if name != "admin":
                client.close()


def _damage(project, run, how):
    file = inspection.home(project) / run_id(run) / "run.sqlite"
    with closing(sqlite3.connect(file)) as db:
        db.execute("pragma wal_checkpoint(truncate)")
    kept = file.read_bytes()
    for more in file.parent.glob("run.sqlite-*"):
        more.unlink()
    file.write_bytes(b"\xff" * len(kept) if how == "whole" else kept[:4096] + b"\xff" * (len(kept) - 4096))


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("damage", ("whole", "pages"))
def test_a_damaged_inspection_holds_by_its_records_and_stops_no_new_one(reviewers, monkeypatch, caplog, damage):
    """The person's reject and the open photo of the damaged inspection still hold their pictures and names, in a new
    inspection and on the line. What it never saw is judged as ever."""
    api, other, base, project = reviewers
    run, summary = inspect(api, base, ("rejected.png", 0), ("open.png", 60))   # the model leaves both open
    decide(other, run, summary, 1, "NG", 0, visibleMs=700).raise_for_status()
    allow_exception(api, base)
    stand_in(monkeypatch, model_pass)
    passed, summary = inspect(api, base, ("passed.png", 120))
    decide(other, passed, summary, 1, "OK", 0, visibleMs=700, override=True).raise_for_status()
    assert words(api, base, inspect(api, base, ("passed.png", 120))[0]) == ["합격"]
    for one in (run, passed):
        _damage(project, one, damage)
    sent = (("rejected.png", 0), ("open.png", 60), ("rejected.png", 90), ("open.png", 150), ("new.png", 200))
    for _ in range(2):
        new, summary = inspect(api, base, *sent)
        assert (summary["state"], words(api, base, new)) == ("needs_review", ["재검"] * 4 + ["합격"]), summary
        assert set(api.get(base + "/operations-status").json()["stopped"]["inspections"]) == {run_id(run), run_id(passed)}
        _restart(project)
    assert infer(api, base)("line", name="rejected.png")["verdict"] != "합격"
    # The model gives the same picture the same pass, and nobody can read now whether the person's word on it stands.
    assert words(api, base, inspect(api, base, ("passed.png", 120))[0]) == ["재검"]
    for one in (run, passed):
        told = [record for record in caplog.records if run_id(one) in record.getMessage() and "every other one" in record.getMessage()]
        assert len(told) == 1
