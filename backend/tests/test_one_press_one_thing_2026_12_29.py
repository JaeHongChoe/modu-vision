"""Exercise the HTTP boundaries, saving real receipts, with inspection dispatch held for deterministic races."""
from concurrent.futures import ThreadPoolExecutor
from importlib import import_module
import json
from pathlib import Path
import threading
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.api.routes_project import _load_project_unfenced
from backend.api.v2 import evaluation_jobs, inspection, routes
from backend.main import create_app
from backend.tests.test_api_v2 import png, wait
from backend.tests.test_operating_model import mark_designated
from backend.tests.test_photo_hold_gap_2026_12_22 import red_mark_classifier

ACTS = ["project", "evaluations", "folder", "watch", "upload"]


def client(directory):
    app = create_app(project_dir=str(directory))

    @app.middleware("http")
    async def test_account(request, call_next):
        who = request.headers.get("test-actor")
        if who:
            request.state.team_actor = dict(id=who, username=who, administrator=True)
        return await call_next(request)

    return TestClient(app, headers={"X-Vision-Token": app.state.api_token})


@pytest.fixture(scope="module")
def saved(tmp_path_factory):
    fixture = import_module("web.e2e-http.model_use_fixture")
    directory = tmp_path_factory.mktemp("once") / "projects"
    pid = fixture.seed(str(directory), 6, 9, 0, 0)
    project = _load_project_unfenced(next(directory.glob("*-" + pid)))
    red_mark_classifier(Path(project["models_dir"]) / fixture.MODEL)
    fixture.record_files(project, fixture.MODEL)
    mark_designated(directory, pid, fixture.MODEL)
    source = tmp_path_factory.mktemp("camera")
    (source / "part.png").write_bytes(png())
    config = source.parent / "once-folders.json"
    config.write_text(json.dumps({"input": {"camera": str(source)}}))
    return directory, pid, fixture.MODEL, config


@pytest.fixture
def submit(saved, monkeypatch):
    directory, pid, model, config = saved
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(config.parent))
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
    monkeypatch.setattr(inspection, "launch", lambda *_: None)
    api = client(directory)
    base = "/api/v2/projects"
    scope = base + "/" + pid
    runs = set()

    def press(kind, key, *, changed=False, other=False, restart=False, refused=False):
        headers = {"Idempotency-Key": key} if key else {}
        if other:
            headers["test-actor"] = "second"
        path = scope + "/models/" + ("absent" if refused else model)
        options = {}
        if kind == "project":
            path = base
            options["json"] = {"name": " " if refused else "변경" if changed else "신규"}
        elif kind == "evaluations":
            path += "/evaluations" + ("?expectedRegionRevision=17" if changed else "")
        else:
            path += "/inspections/" + kind
            if kind == "upload":
                options["files"] = [("files", ("a.png", png(80 if changed else 100), "image/png"))]
            else:
                options["json"] = {"folder": "other" if changed else "camera"}
        response = (client(directory) if restart else api).post(path, headers=headers, **options)
        if refused:
            assert response.status_code in (404, 409, 422), response.text
            return
        if changed:
            assert response.status_code == 409 and response.json()["code"] == "idempotency_conflict", response.text
            return
        assert response.status_code in (201, 202), response.text
        view = response.json()
        if kind in ("watch", "folder", "upload"):
            runs.add(view["id"])
        return view

    def finish():
        for jid in runs:
            inspection.transition(jid, "fail")
        runs.clear()

    press.finish, press.api, press.scope = finish, api, scope
    yield press
    finish()


@pytest.mark.parametrize("kind", ACTS)
@pytest.mark.parametrize("case", ["repeat", "race", "restart", "conflict", "account", "no_key", "refused"])
def test_once(submit, kind, case):
    key = None if case == "no_key" else uuid4().hex
    if case == "race":
        gate = threading.Barrier(2)

        def start(_):
            gate.wait(timeout=10)
            return submit(kind, key)

        with ThreadPoolExecutor(2) as workers:
            first, second = workers.map(start, range(2))
        assert first["id"] == second["id"]
        assert sum(bool(row.get("idempotentReplay")) for row in [first, second]) == 1
        return
    if case == "refused":
        submit(kind, key, refused=True)
    first = submit(kind, key)
    if case == "conflict":
        submit(kind, key, changed=True)
        return
    if case in ("account", "no_key", "restart"):
        submit.finish()
    second = submit(kind, key, restart=case == "restart", other=case == "account")
    if case in ("account", "no_key"):
        assert first["id"] != second["id"]
        if key:
            assert submit(kind, key)["id"] == first["id"]
    else:
        assert first["id"] == second["id"]
        assert second["idempotentReplay"]


def test_query_before_resending(submit):
    key = uuid4().hex
    path = submit.scope + "/inspections?idempotencyKey=" + key
    assert submit.api.get(path).json()["items"] == []
    receipt = submit("upload", key)
    assert submit.api.get(path, headers={"test-actor": "second"}).json()["items"] == []
    found, = submit.api.get(path).json()["items"]
    assert found["id"] == receipt["id"]


def test_pending_then_done(submit, monkeypatch, saved):
    monkeypatch.setattr(evaluation_jobs, "WAIT_SECONDS", 0)
    key = uuid4().hex
    release = threading.Event()
    run = routes._reevaluate

    def slow(*args):
        assert release.wait(15)
        return run(*args)

    monkeypatch.setattr(routes, "_reevaluate", slow)
    try:
        first = submit("evaluations", key)
        assert first["state"] == "running"
        assert submit("evaluations", key)["id"] == first["id"]
    finally:
        release.set()
    done = wait(submit.api, saved[1], first["id"])
    assert submit("evaluations", key, restart=True)["id"] == done["result"]["id"]
