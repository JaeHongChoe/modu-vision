"""One live inspection per input folder, whoever starts the second one and whenever; and a start that waits for its
project does not hold the folder registry meanwhile."""
from concurrent.futures import ThreadPoolExecutor
import json
import subprocess
import sys
import time

from fastapi import Request
import pytest

from backend.api.v2 import inspection, inspection_folders as folders, store
from backend.tests.test_crosscheck_allowed_folders_2026_12_20 import (  # noqa: F401
    allow, isolated, local, register,
)
from backend.tests.test_crosscheck_verdict import goodbad, model_pass, stand_in
from backend.tests.test_review_claude_allowed_folders_2026_12_22 import REPO

BODY = dict(folder="검사")

# Another server program on the same data. It ends as a killed one does: without any shutdown.
OTHER = """
import os, sys
from pathlib import Path
from backend.api.v2 import inspection
from backend.tests.test_crosscheck_allowed_folders_2026_12_20 import client_for
data, route, case = sys.argv[1:]
inspection.routes._model = lambda *args, **kwargs: {}
inspection.launch = lambda *args: None
if case == "ends before it writes":
    inspection.freeze_policy = lambda *args, **kwargs: (print("ENDED", flush=True), os._exit(0))
reply = client_for(Path(data)).post(route, json=dict(folder="검사"))
print(reply.status_code, reply.json().get("code"), flush=True)
os._exit(0)
"""


@pytest.fixture
def floor(local, monkeypatch):  # noqa: F811
    api, data, share = local
    allow(api, share)
    registration = register(api, share).rsplit("/", 1)[1]
    stand_in(monkeypatch, model_pass)
    monkeypatch.setattr(inspection, "launch", lambda *args: None)
    lines = [goodbad(api.app.core, api, name)[1:] for name in ("1라인", "2라인")]
    return api, data, registration, [(base + "/models/model/inspections/", project) for base, project in lines]


def other(data, route, case="starts"):
    done = subprocess.run([sys.executable, "-c", OTHER, str(data), route + "watch", case], cwd=REPO,
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-3000:]
    return done.stdout.split()


def jobs():
    return [json.loads(job["spec_json"]) for job in inspection.ledger().active("inspection")]


def unfinished(project):
    root = inspection.home(project)
    return [path.name for path in root.iterdir() if path.name.startswith(".")] if root.exists() else []


def refused(reply):
    return reply.status_code == 409 and reply.json()["code"] == "watch_input_in_use"


@pytest.mark.parametrize("kind", ["folder", "watch"])
def test_a_start_waits_for_its_project_without_the_registry(floor, kind):
    """The order of the locks. An import holds its project and opens the registry inside: a start that held the
    registry while it waits for the project would stop both, and every other folder with them."""
    api, _, registration, ((route, project), (second, _)) = floor
    request = Request(dict(type="http", app=api.app.core))
    with ThreadPoolExecutor(2) as pool:
        with store.project_lock(project):
            starting = pool.submit(api.post, route + kind, json=BODY)
            deadline = time.monotonic() + 15
            while not folders._current_claims(request) and time.monotonic() < deadline:
                time.sleep(.02)
            time.sleep(1)       # it has looked at the folder and waits for the project now
            assert not starting.done() and not jobs()
            began = time.monotonic()
            with folders.registry(request) as db:       # what ``record_import`` does
                assert db.execute("select count(*) from folders").fetchone()[0] == 1
            assert time.monotonic() - began < 5
            if kind == "watch":
                # The first one is not in the ledger yet. The second project is free, and is answered at once.
                assert refused(pool.submit(api.post, second + "watch", json=BODY).result(10))
        reply = starting.result(30)
    assert reply.status_code == 202, reply.text
    assert [spec["folderId"] for spec in jobs()] == [registration]


def test_another_program_that_was_faster_is_seen_when_the_job_is_written(floor, monkeypatch):
    api, data, _, ((route, project), (second, _)) = floor
    freeze, answers = inspection.freeze_policy, []

    def meanwhile(*args, **kwargs):
        # This start has looked and found no other watch; its job is not written.
        answers.append(other(data, second))
        return freeze(*args, **kwargs)

    monkeypatch.setattr(inspection, "freeze_policy", meanwhile)
    reply = api.post(route + "watch", json=BODY)
    assert answers == [["202", "None"]]
    assert refused(reply), reply.text
    assert len(jobs()) == 1 and not unfinished(project)


def test_another_program_waits_until_the_job_is_written(floor, monkeypatch):
    """The other way round: it comes while this one is writing."""
    api, data, _, ((route, _), (second, _)) = floor
    book = inspection.ledger()
    submit = type(book).submit
    with ThreadPoolExecutor(1) as pool:
        waiting = []

        def slow(self, *args, **kwargs):
            waiting.append(pool.submit(other, data, second))
            time.sleep(8)       # long enough for the other program to start and to look
            assert not waiting[0].done()
            return submit(self, *args, **kwargs)

        monkeypatch.setattr(type(book), "submit", slow)
        reply = api.post(route + "watch", json=BODY)
        assert reply.status_code == 202, reply.text
        assert waiting[0].result() == ["409", "watch_input_in_use"]
    assert len(jobs()) == 1


def test_a_watch_of_an_ended_program_still_holds_its_folder(floor):
    api, data, _, ((route, _), (second, _)) = floor
    assert other(data, second) == ["202", "None"]
    assert refused(api.post(route + "watch", json=BODY))
    assert len(jobs()) == 1


def test_a_program_that_ended_before_its_job_was_written_leaves_the_folder_free(floor):
    api, data, _, ((route, _), (second, _)) = floor
    assert other(data, second, "ends before it writes") == ["ENDED"]
    assert api.post(route + "watch", json=BODY).status_code == 202
    assert len(jobs()) == 1
