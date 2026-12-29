"""Access is decided using the registered folder even when the manifest cannot be loaded."""
import json
from pathlib import Path
from contextlib import nullcontext

import pytest
from fastapi.testclient import TestClient

from backend.api.v2 import scope, store
from backend.engine.migration_guard import maintenance_guard
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_team_server import ORIGIN, PASSWORD, login, team  # noqa: F401


@pytest.mark.parametrize("reader", ["manager", "outside", "local"])
@pytest.mark.parametrize("failure", ["unreadable", "absent", "damaged", "held", "mismatch"])
def test_project_recovers_without_restart(team, server, reader, failure, caplog, monkeypatch):
    if reader == "local":
        core, client = server
    else:
        app, client = team
        core = app.state.core
        client.headers.update(login(client, "member"))
    created = client.post("/api/v2/projects", json={"name": "읽기 확인", "task": "classification"})
    identifier = created.raise_for_status().json()["id"]
    path = "/api/v2/projects/" + identifier
    folder, = core.state.context_registry.registered_folders(identifier)
    if reader == "outside":
        with store.transaction(json.loads((folder / "project.json").read_bytes())) as state:
            state["accessMode"] = "assigned"
        app.state.accounts.create_user("other", PASSWORD)
        client = TestClient(app, base_url=ORIGIN)
        client.headers.update(login(client, "other"))
    expected = 404 if reader == "outside" else 200
    assert client.get(path).status_code == expected
    unknown = client.get("/api/v2/projects/00000000")
    assert unknown.status_code == 404 and unknown.json() == scope.not_found_body()
    manifest = folder / "project.json"
    before = manifest.read_bytes()
    try:
        if failure == "unreadable":
            original = Path.read_text

            def refuse(path, *args, **kwargs):
                if path == manifest:
                    raise PermissionError("unreadable manifest")
                return original(path, *args, **kwargs)

            monkeypatch.setattr(Path, "read_text", refuse)
        if failure == "absent":
            manifest.unlink()
        if failure == "damaged":
            manifest.write_bytes(b"{")
        if failure == "mismatch":
            manifest.write_text(json.dumps({**json.loads(before), "id": "11111111"}), encoding="utf-8")
        with maintenance_guard(folder, exclusive=True) if failure == "held" else nullcontext():
            for _ in range(2):
                reply = client.get(path)
                if reader == "outside":
                    assert reply.status_code == 404 and reply.json() == unknown.json()
                else:
                    assert reply.status_code == 503, reply.text
                    assert reply.json() == {"code": scope.PROJECT_FILE, "message": scope.FILE_MESSAGE}
        errors = [r for r in caplog.records if scope.PROJECT_FILE in r.getMessage()]
        assert len(errors) == (0 if reader == "outside" else 1)
    finally:
        if failure == "unreadable":
            monkeypatch.setattr(Path, "read_text", original)
        manifest.write_bytes(before)
    assert client.get(path).status_code == expected
