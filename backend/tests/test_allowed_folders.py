"""Allowed server folders: an administrator adds and removes them without restarting the server.

Every rule goes through the one registry and approved-folder check that registrations, folder inspection and
label import already use (backend/api/v2/inspection_folders.py).
"""
import asyncio
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest

from backend.api.v2 import inspection, inspection_folders
from backend.tests.folder_admin import admin_client, grant
from backend.tests.test_api_v2 import create, png, server
from backend.tests.test_inspection_runs import terminal

REGISTRY = "/api/v2/server/inspection-folders"
ROOTS = REGISTRY + "/roots"


@pytest.fixture
def site(server, tmp_path, monkeypatch):
    """The data folder and the shared folders are siblings, so a shared folder is never inside the data folder."""
    app, api = server
    data = tmp_path / "data"
    (data / "projects").mkdir(parents=True)
    monkeypatch.setattr(app.state, "project_dir", str(data / "projects"))
    monkeypatch.delenv("MODU_INSPECTION_ROOTS", raising=False)
    monkeypatch.delenv("MODU_INSPECTION_FOLDERS", raising=False)
    shares = tmp_path / "shares"
    (shares / "line" / "in").mkdir(parents=True)
    (shares / "line" / "out").mkdir()
    return app, admin_client(app), data, shares


def audit_rows(data):
    with closing(sqlite3.connect(data / "inspection-folders.sqlite")) as db:
        return db.execute("select at, actor, event, folder_id, previous, current from audit "
                          "where event in ('allow_root','remove_root') order by rowid").fetchall()


def test_a_folder_allowed_on_the_screen_applies_to_the_next_request_without_restart(site, monkeypatch):
    app, api, data, shares = site
    line = shares / "line"
    refused = api.post(REGISTRY, json=dict(name="2라인", input=str(line / "in")))
    assert refused.status_code == 422 and refused.json()["code"] == "folder_outside_roots"
    assert api.get(REGISTRY).json()["allowedFolders"] == []

    added = grant(api, line)
    assert added.status_code == 201, added.text
    folder = added.json()
    assert folder["path"] == str(line) and not folder["fixed"] and folder["writable"]
    assert folder["addedBy"] == "admin" and folder["addedAt"].endswith("+00:00")
    listed = api.get(REGISTRY).json()
    assert listed["roots"] == [str(line)]
    assert listed["allowedFolders"] == [dict(folder, issue=None)]

    # Registration and a folder inspection read through the same check, in the same server process.
    api.post(REGISTRY, json=dict(name="2라인", input=str(line / "in"), output=str(line / "out"))).raise_for_status()
    (line / "in" / "a.png").write_bytes(png())
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)
    monkeypatch.setattr(inspection.routes, "_predict", lambda *args, **kwargs: dict(
        prediction="종류", confidence=1.0, verdict=None))
    base = "/api/v2/projects/" + create(api)
    submission = api.post(base + "/models/test/inspections/folder", json={"folder": "2라인"})
    assert submission.status_code in (200, 202), submission.text
    assert terminal(api, base + "/inspections/" + submission.json()["id"])["state"] == "completed"

    (at, actor, event, identifier, previous, current), = audit_rows(data)
    assert (actor, event, identifier, json.loads(current)["path"]) == ("admin", "allow_root", folder["id"], str(line))


def test_folders_fixed_by_configuration_stay_and_cannot_be_removed(site, monkeypatch):
    _, api, _, shares = site
    fixed = shares / "fixed"
    fixed.mkdir()
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(fixed))
    added = grant(api, shares / "line").json()
    listed = api.get(REGISTRY).json()
    assert [(row["path"], row["fixed"], row["id"]) for row in listed["allowedFolders"]] == [
        (str(fixed), True, None), (str(shares / "line"), False, added["id"])]
    assert listed["roots"] == [str(fixed), str(shares / "line")]
    for identifier in ("None", "fixed", str(fixed)):
        assert api.delete(f"{ROOTS}/{identifier}").status_code == 404
    assert api.get(REGISTRY).json()["allowedFolders"][0]["path"] == str(fixed)


def refusal(api, path):
    reply = grant(api, path)
    assert reply.status_code in (409, 422), reply.text
    return reply.json()["code"]


@pytest.mark.parametrize("case,code", [
    ("relative", "invalid_folder_path"),
    ("parent step", "invalid_folder_path"),
    ("surrounding space", "ambiguous_folder_path"),
    ("control character", "invalid_folder_path"),
    ("missing", "folder_missing"),
    ("file", "not_a_folder"),
    ("system", "allowed_folder_system"),
    ("system inside", "allowed_folder_system"),
    ("whole disk", "allowed_folder_system"),
    ("shared top level", "allowed_folder_too_broad"),
    ("data folder", "allowed_folder_protected"),
    ("inside data folder", "allowed_folder_protected"),
    ("contains data folder", "allowed_folder_protected"),
    ("installation", "allowed_folder_protected"),
])
def test_unsafe_or_unusable_folders_are_refused(site, case, code):
    _, api, data, shares = site
    (shares / "note.txt").write_text("x")
    path = {
        "relative": "shares/line",
        "parent step": f"{shares}/line/../line",
        "surrounding space": f" {shares / 'line'}",
        "control character": f"{shares}/li\x01ne",
        "missing": str(shares / "없음"),
        "file": str(shares / "note.txt"),
        "system": "/etc",
        "system inside": "/usr/share",
        "whole disk": "/",
        "shared top level": "/tmp",
        "data folder": str(data),
        "inside data folder": str(data / "projects"),
        "contains data folder": str(data.parent),
        "installation": str(inspection_folders.CHECKOUT / "backend"),
    }[case]
    assert refusal(api, path) == code
    assert api.get(REGISTRY).json()["allowedFolders"] == []


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads every folder")
def test_a_folder_the_service_account_cannot_read_is_refused(site):
    _, api, _, shares = site
    closed = shares / "closed"
    closed.mkdir(mode=0o000)
    try:
        assert refusal(api, str(closed)) == "folder_permission"
    finally:
        closed.chmod(0o700)


def test_overlap_cannot_widen_a_narrower_permission(site, monkeypatch):
    _, api, _, shares = site
    fixed = shares / "fixed" / "incoming"
    fixed.mkdir(parents=True)
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(fixed))
    (fixed / "sub").mkdir()
    # Containing a fixed folder would widen it; a folder inside it is already allowed.
    assert refusal(api, str(shares / "fixed")) == "allowed_folder_widens"
    assert refusal(api, str(fixed / "sub")) == "allowed_folder_covered"
    assert refusal(api, str(fixed)) == "allowed_folder_covered"
    line = shares / "line"
    grant(api, line).raise_for_status()
    assert refusal(api, str(line)) == "allowed_folder_covered"
    assert refusal(api, str(line / "in")) == "allowed_folder_covered"
    assert refusal(api, str(shares)) == "allowed_folder_widens"
    assert [row["path"] for row in api.get(REGISTRY).json()["allowedFolders"]] == [str(fixed), str(line)]


def test_a_path_through_a_link_is_stored_resolved(site):
    _, api, _, shares = site
    (shares / "alias").symlink_to(shares / "line", target_is_directory=True)
    added = grant(api, shares / "alias")
    assert added.status_code == 201 and added.json()["path"] == str(shares / "line")
    # The resolved path is what is allowed: the link itself is not a way in.
    reply = api.post(REGISTRY, json=dict(name="별칭", input=str(shares / "alias" / "in")))
    assert reply.status_code == 422 and reply.json()["code"] == "folder_outside_roots"


@pytest.mark.parametrize("swapped", ["allowed folder", "registered folder"])
def test_a_link_swapped_in_after_registration_is_refused_at_every_use(site, monkeypatch, tmp_path, swapped):
    _, api, data, shares = site
    line = shares / "line"
    grant(api, line).raise_for_status()
    api.post(REGISTRY, json=dict(name="2라인", input=str(line / "in"))).raise_for_status()
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / "in").mkdir(parents=True)
    (elsewhere / "in" / "secret.png").write_bytes(png())
    if swapped == "allowed folder":
        line.rename(shares / "line-old")
        line.symlink_to(elsewhere, target_is_directory=True)
    else:
        (line / "in").rename(line / "in-old")
        (line / "in").symlink_to(elsewhere / "in", target_is_directory=True)
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)
    base = "/api/v2/projects/" + create(api)
    reply = api.post(base + "/models/test/inspections/folder", json={"folder": "2라인"})
    assert reply.status_code == 422 and reply.json()["code"] == "folder_symlink", reply.text
    listed = api.get(REGISTRY).json()
    assert "심볼릭 링크" in listed["items"][0]["issues"]["input"]
    issue = listed["allowedFolders"][0]["issue"]
    assert (issue is not None) == (swapped == "allowed folder")
    # Nothing from the link target was read or copied into the data folder.
    assert not [name for _, _, names in os.walk(data) for name in names if name == "secret.png"]


class Ledger:
    def __init__(self, jobs):
        self.jobs = jobs

    def active(self, kind=None):
        return self.jobs


def test_removing_a_folder_in_use_is_refused_with_what_uses_it(site, monkeypatch):
    app, api, data, shares = site
    line = shares / "line"
    added = grant(api, line).json()
    api.post(REGISTRY, json=dict(name="2라인", input=str(line / "in"), output=str(line / "out"))).raise_for_status()
    pid = create(api, name="외관 검사")
    project_dir, = (data / "projects").glob(f"*-{pid}")
    monkeypatch.setattr(inspection_folders, "ledger", lambda: Ledger([dict(
        project_key=str(project_dir), spec_json=json.dumps(dict(folder="2라인", watch=dict(copyTo="2라인"))))]))
    refused = api.delete(f"{ROOTS}/{added['id']}")
    assert refused.status_code == 409 and refused.json()["code"] == "allowed_folder_in_use"
    assert refused.json()["details"] == dict(
        folders=["2라인"], inspections=[dict(project="외관 검사", watch=True, folders=["2라인"])])
    assert "'2라인'" in refused.json()["message"] and "외관 검사" in refused.json()["message"]
    assert "실시간 검사" in refused.json()["message"]
    assert api.get(REGISTRY).json()["roots"] == [str(line)]

    # Without the running watch the registration alone still uses the folder.
    monkeypatch.setattr(inspection_folders, "ledger", lambda: Ledger([]))
    refused = api.delete(f"{ROOTS}/{added['id']}")
    assert refused.status_code == 409 and refused.json()["details"] == dict(folders=["2라인"], inspections=[])
    registration = api.get(REGISTRY).json()["items"][0]
    api.delete(f"{REGISTRY}/{registration['id']}").raise_for_status()
    assert api.delete(f"{ROOTS}/{added['id']}").status_code == 204
    assert api.get(REGISTRY).json()["allowedFolders"] == []
    # The next registration under the removed folder is refused at once.
    reply = api.post(REGISTRY, json=dict(name="2라인", input=str(line / "in")))
    assert reply.status_code == 422 and reply.json()["code"] == "folder_outside_roots"
    assert [row[2] for row in audit_rows(data)] == ["allow_root", "remove_root"]
    assert json.loads(audit_rows(data)[1][4]) == dict(path=str(line))


# --- team installation: roles, re-authentication, the assistant ---------------------------------------------------

from backend.tests.test_team_server import ORIGIN, PASSWORD, login, team  # noqa: E402


@pytest.fixture
def shared(tmp_path_factory, monkeypatch):
    monkeypatch.delenv("MODU_INSPECTION_ROOTS", raising=False)
    monkeypatch.delenv("MODU_INSPECTION_FOLDERS", raising=False)
    folder = tmp_path_factory.mktemp("shared") / "line"
    folder.mkdir()
    return folder


def test_only_an_administrator_who_enters_the_password_again_adds_a_folder(team, shared):
    app, client = team
    member = TestClient(app, base_url=ORIGIN)
    member_headers = login(member, "member")
    for reply in (member.post(ROOTS, json=dict(path=str(shared), password=PASSWORD), headers=member_headers),
                  member.delete(f"{ROOTS}/anything", headers=member_headers)):
        assert reply.status_code == 403 and reply.json()["code"] == "forbidden"
    headers = login(client, "admin")
    missing = client.post(ROOTS, json=dict(path=str(shared)), headers=headers)
    assert missing.status_code == 403 and missing.json()["code"] == "reauthentication_required"
    wrong = client.post(ROOTS, json=dict(path=str(shared), password="not-the-password"), headers=headers)
    assert wrong.status_code == 403 and wrong.json()["code"] == "reauthentication_failed"
    assert client.get(REGISTRY).json()["allowedFolders"] == []
    # The re-entered password is checked before the path: a wrong password learns nothing about the server's files.
    probe = client.post(ROOTS, json=dict(path="/없는/폴더", password="not-the-password"), headers=headers)
    assert probe.json()["code"] == "reauthentication_failed"
    added = client.post(ROOTS, json=dict(path=str(shared), password=PASSWORD,
                                         orderRevision=client.get(REGISTRY).json()["orderRevision"]), headers=headers)
    assert added.status_code == 201, added.text
    assert added.json()["addedBy"] == "admin"
    assert member.get(REGISTRY).status_code == 403
    # Removal needs the administrator role but no password: it only narrows what the server reads.
    refused = member.delete(f"{ROOTS}/{added.json()['id']}", headers=member_headers)
    assert refused.status_code == 403
    assert client.delete(f"{ROOTS}/{added.json()['id']}", headers=headers).status_code == 204
    events = [(row[1], row[2]) for row in audit_rows(Path(app.state.team_data))]
    assert events == [("admin", "allow_root"), ("admin", "remove_root")]
    assert all(row[0] > 0 for row in audit_rows(Path(app.state.team_data)))
    assert PASSWORD not in (Path(app.state.team_data) / "inspection-folders.sqlite").read_bytes().decode("latin-1")


def test_repeated_wrong_passwords_draw_on_the_sign_in_lockout(team, shared):
    _, client = team
    headers = login(client, "admin")
    codes = [client.post(ROOTS, json=dict(path=str(shared), password="wrong-password-%d" % i), headers=headers)
             .json()["code"] for i in range(12)]
    assert codes[0] == "reauthentication_failed" and codes[-1] == "rate_limited"


def test_the_assistant_cannot_add_or_remove_an_allowed_folder(server, tmp_path):
    from backend.assistant.catalogue import catalogue, operation_coverage
    from backend.assistant.runtime import Runtime

    app, _ = server
    spec = app.openapi()
    entries = catalogue(spec)
    assert "add_allowed_folder" not in entries and "remove_allowed_folder" not in entries
    coverage = {name: policy for name, _, _, _, policy in operation_coverage(spec)}
    for name in ("add_allowed_folder", "remove_allowed_folder"):
        assert coverage[name]["exposed"] is False and coverage[name]["reason"]
        assert coverage[name]["action"] == "admin"
    runtime = Runtime(app, tmp_path / "runtime")
    run = dict(history=[], intent=None)
    for name, args in (("add_allowed_folder", dict(body=dict(path=str(tmp_path)))),
                       ("remove_allowed_folder", dict(identifier="x"))):
        with pytest.raises(HTTPException) as refused:
            asyncio.run(runtime.action(run, name, args))
        assert refused.value.status_code in (403, 422)


def test_a_running_watch_continues_while_other_folders_change_and_holds_its_own(tmp_path, monkeypatch):
    import time
    from backend.main import create_app
    from backend.tests.test_operating_model import mark_designated
    from io import BytesIO
    from PIL import Image

    def jpeg(colour):
        buffer = BytesIO()
        Image.new("RGB", (120, 100), colour).save(buffer, "JPEG")
        return buffer.getvalue()

    monkeypatch.delenv("MODU_INSPECTION_ROOTS", raising=False)
    monkeypatch.delenv("MODU_INSPECTION_FOLDERS", raising=False)
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "state"))
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)
    monkeypatch.setattr(inspection, "classifier", lambda *args: object())
    calls = []

    def predict(request, project, model, data, name, **kwargs):
        calls.append(name)
        return dict(prediction="x", confidence=1, verdict="NG")
    monkeypatch.setattr(inspection.routes, "_predict", predict)
    camera, other = tmp_path / "shares" / "camera", tmp_path / "shares" / "other"
    camera.mkdir(parents=True)
    other.mkdir()

    def until(predicate):
        deadline = time.monotonic() + 20
        while not predicate():
            assert time.monotonic() < deadline
            time.sleep(.05)

    app = create_app(project_dir=str(tmp_path / "data" / "projects"))
    with admin_client(app) as api:
        held = grant(api, camera).json()
        api.post(REGISTRY, json=dict(name="카메라", input=str(camera))).raise_for_status()
        pid = create(api, name="외관 검사")
        mark_designated(tmp_path / "data" / "projects", pid, "test")
        base = "/api/v2/projects/" + pid
        started = api.post(base + "/models/test/inspections/watch", json={"folder": "카메라", "quietSeconds": .1})
        started.raise_for_status()
        run = base + "/inspections/" + started.json()["id"]
        (camera / "first.jpg").write_bytes(jpeg("black"))
        until(lambda: api.get(run).json()["processed"] == 1)

        # Another folder comes and goes while the watch runs; the watch keeps reading its own.
        added = grant(api, other)
        assert added.status_code == 201
        assert api.delete(f"{ROOTS}/{added.json()['id']}").status_code == 204
        (camera / "second.jpg").write_bytes(jpeg("white"))
        until(lambda: api.get(run).json()["processed"] == 2)
        assert api.get(run).json()["state"] == "running"

        refused = api.delete(f"{ROOTS}/{held['id']}")
        assert refused.status_code == 409 and refused.json()["code"] == "allowed_folder_in_use"
        assert refused.json()["details"]["inspections"] == [dict(project="외관 검사", watch=True, folders=["카메라"])]
        assert "프로젝트 '외관 검사'의 실시간 검사(카메라)" in refused.json()["message"]
        api.post(run + "/cancel").raise_for_status()
        until(lambda: api.get(run).json()["state"] not in ("running", "paused", "stopping"))
    until(lambda: not inspection._workers)
    assert calls == ["first.jpg", "second.jpg"]
