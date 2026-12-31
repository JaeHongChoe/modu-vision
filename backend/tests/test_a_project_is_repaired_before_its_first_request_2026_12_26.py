"""A project that comes onto the disk while the server runs gets the repairs of a start before its first request reads it (R369).

Somebody puts the folder of a project back from an archive that an earlier version wrote. No start and no opened page has
repaired it, and the first request can be any: a photo at a door, a photo of the line, a package. In this project the earlier
name "Fine" of the good label stands on a defect (``test_earlier_good_name_by_a_photo_2026_12_26``, whose site this uses), and
the model learned "Fine" as the good label: it passes a part by a name that is a defect today."""
import json
import os
import shutil
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api.v2 import approval_revision, carried, designation, inspection, store
from backend.engine.getitune_runtime import Classifier
from backend.tests.test_crosscheck_paths import until
from backend.tests.test_crosscheck_verdict import terminal
from backend.tests.test_earlier_good_name_by_a_photo_2026_12_26 import (  # noqa: F401
    GOOD, MODEL, OLD, earlier_version, left_behind, site,
)
from backend.tests.test_team_server import ORIGIN

pytestmark = pytest.mark.usefixtures("opened_release")

ASKED = ("REVIEW", "normal_label_changed")


def open_stores(*folders):
    """The databases below these folders that a thread of the server has open at this moment."""
    held, roots = set(), [os.path.realpath(folder) + os.sep for folder in folders]
    for one in os.listdir("/proc/self/fd"):
        try:
            path = os.readlink("/proc/self/fd/" + one)
        except OSError:   # closed meanwhile
            continue
        if ".sqlite" in path and path.startswith(tuple(roots)):
            held.add(path)
    return held


def put_back(place):
    """The folder goes and comes back as another copy, as from an archive. An archive is no picture of a write under way: the
    rounds of the server write here too, and a store that is moved while one is open leaves its journal in the copy, which
    the old connection then deletes by its path under whoever reads the copy (R790)."""
    until(lambda: not inspection._workers, 60)
    folder = Path(place.project["project_dir"])
    archive, copy = (folder.parent.parent / name for name in ("archive", "copy"))

    def moved():
        if open_stores(folder):
            return False
        folder.rename(archive)   # in one step: a thread of the server can still write a file there
        if open_stores(folder, archive):   # opened between the look and the move
            archive.rename(folder)
            return False
        return True

    until(moved, 60)
    shutil.copytree(archive, copy, symlinks=True)
    copy.rename(folder)      # in one step too: a thread that opens the store of half a project makes a new one in it
    shutil.rmtree(archive, ignore_errors=True)


@pytest.fixture
def place(site, monkeypatch):  # noqa: F811
    made = site(OLD)
    with earlier_version(monkeypatch):
        made.train()
        left_behind(made, OLD)
        made.key = made.api.post(made.base + "/inference-keys", json=dict(name="라인")).raise_for_status().json()["key"]
    monkeypatch.setattr(Classifier, "predict", lambda self, image: (OLD, .99))
    put_back(made)
    assert made.state()["normal_aliases"] == [OLD]   # nobody has repaired it yet
    return made


def finished(place, sent):
    run = f"{place.base}/inspections/{sent.raise_for_status().json()['id']}"
    terminal(place.api, run)
    row, = place.api.get(run + "/photos").raise_for_status().json()["items"]
    return row["verdict"], row["reasonCode"]


def part(place):
    return "part.png", place.picture(), "image/png"


def upload(place):
    return finished(place, place.api.post(f"{place.base}/models/{MODEL}/inspections/upload", files=[("files", part(place))]))


def folder(place):
    (place.inbox / "folder.png").write_bytes(place.picture())
    return finished(place, place.api.post(f"{place.base}/models/{MODEL}/inspections/folder", json=dict(folder="cam")))


def live(place):
    sent = place.api.post(f"{place.base}/models/{MODEL}/inspections/watch", json=dict(folder="cam", quietSeconds=.1))
    run = f"{place.base}/inspections/{sent.raise_for_status().json()['id']}"
    (place.inbox / "live.png").write_bytes(place.picture())
    until(lambda: place.api.get(run).json().get("processed") == 1, 60)
    row, = place.api.get(run + "/photos").json()["items"]
    place.api.post(run + "/cancel")
    until(lambda: not inspection._workers, 60)
    return row["verdict"], row["reasonCode"]


def single(place):
    """Another ledger lies in the folder: the request is told to come back until it is compared with the inspections."""
    sent = []

    def answered():
        sent.append(place.api.post(f"{place.base}/models/{MODEL}/predict", files=dict(file=part(place))))
        return sent[-1].status_code != 503 or sent[-1].json()["code"] != carried.CHECK_RUNNING
    until(answered, 60)
    said = sent[-1].raise_for_status().json()
    return said["verdict"], said.get("reason")


def line(place):
    equipment = TestClient(place.api.app, base_url=ORIGIN)
    said = equipment.post(f"{place.base}/models/operating/infer", files=dict(file=part(place)),
                          headers=dict(Authorization="Bearer " + place.key)).raise_for_status().json()
    return said["verdict"], *said["reasons"]


@pytest.mark.parametrize("first, answer", [(upload, ASKED), (folder, ASKED), (live, ASKED), (single, ASKED),
                                           (line, ("재검", "line_model_mode"))], ids=lambda value: getattr(value, "__name__", ""))
def test_the_first_request_finds_the_project_repaired(place, first, answer):
    assert first(place) == answer
    state = place.state()
    assert state["normal_aliases"] == [] and store.normal_label(state) == GOOD and not state.get("autoPassException")


def test_the_page_of_the_assistant_shows_the_repaired_project(place):
    """Its reading writes nothing; the repair comes before it, and the revision that it shows still holds afterwards."""
    def ask():
        # Both times as the assistant asks: outside its scope the revision also counts the history of the settings.
        with approval_revision.scope("start_inspection", {}, preview=True):
            answer = place.api.get(place.base, headers={"x-mv-approval-preview": "1"})
        return answer.raise_for_status().headers["etag"]

    shown = ask()
    assert place.state()["normal_aliases"] == []
    place.api.get(place.base).raise_for_status()
    assert ask() == shown


def test_a_repaired_project_costs_a_look_at_one_file(place, monkeypatch):
    """Once for each project: the requests after the first one repair nothing and write nothing, and a start counts as well."""
    made = []
    repair = designation.migrate
    monkeypatch.setattr(designation, "migrate", lambda project: made.append(project["id"]) or repair(project))
    photos = lambda: place.api.get(place.base + "/photos").raise_for_status()  # noqa: E731
    photos()
    assert made == [place.project["id"]]
    before = json.dumps(place.state(), sort_keys=True)
    photos()
    assert len(made) == 1 and json.dumps(place.state(), sort_keys=True) == before
    place.restart()
    made.clear()
    photos()
    assert made == []
    put_back(place)   # another copy again
    photos()
    assert len(made) == 1


def test_a_comparison_that_broke_off_once_is_made_again_without_a_request(place, monkeypatch):
    """The folder is whole again and one reading of its ledger failed: the project says so, and answers later without a
    restart and without anybody asking (R790)."""
    real, calls = carried.record_recovery.set_aside, []

    def breaks_once(*args):
        calls.append(1)
        if len(calls) == 1:
            raise sqlite3.OperationalError("disk I/O error")
        return real(*args)

    place.api.get(place.base + "/photos").raise_for_status()
    monkeypatch.setattr(carried.record_recovery, "set_aside", breaks_once)
    put_back(place)
    refused = place.api.get(place.base + "/photos")
    assert (refused.status_code, refused.json()["code"]) == (503, carried.CHECK_FAILED) and len(calls) == 1
    until(lambda: carried.ready(place.project), 60)   # no request in between
    assert len(calls) == 2
    place.api.get(place.base + "/photos").raise_for_status()


def test_a_repair_that_fails_is_not_taken_as_made(place, monkeypatch):
    repair, calls = designation.migrate, []

    def broken(project):
        calls.append(1)
        if len(calls) == 1:
            raise store.ApiV2Error(503, "catalog_busy", "잠시 후 다시 시도하십시오.")
        return repair(project)
    monkeypatch.setattr(designation, "migrate", broken)
    assert place.api.get(place.base + "/photos").status_code == 503
    assert single(place) == ASKED
