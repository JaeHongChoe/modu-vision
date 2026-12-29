import json
import sqlite3
from contextlib import closing

from fastapi.testclient import TestClient

from backend.tests.test_api_v2 import installed_optional_task_engines
from backend.tests.test_team_server import ORIGIN, login, team


def test_folder_registration_permissions_and_paths(team, tmp_path, tmp_path_factory, monkeypatch):
    app, admin = team
    auth = login(admin, "admin")
    member = TestClient(app, base_url=ORIGIN)
    member_auth = login(member, "member")
    root = tmp_path_factory.mktemp("allowed") / "share"
    source = root / "images"
    source.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    (root / "link").symlink_to(outside, target_is_directory=True)
    legacy = tmp_path / "legacy.json"
    legacy.write_text(json.dumps({"input": {"old": str(source)}}), encoding="utf-8")
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(legacy))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(root))
    path = "/api/v2/server/inspection-folders"
    assert member.get(path).status_code == 403
    assert member.post(path, headers=member_auth, json={"name": "new", "input": str(source)}).status_code == 403
    initial = admin.get(path).json()
    old = initial["items"][0]
    assert len(initial["orderRevision"]) == 64
    assert initial["orderRevision"] == admin.get(path, params={"offset": 1}).json()["orderRevision"]
    assert old["name"] == "old"
    reviewed = {**member_auth, "X-Modu-Folder-Revision": old["revision"]}
    entry = f"{path}/{old['id']}"
    assert member.patch(entry, headers=reviewed, json={"name": "변경"}).status_code == 403
    assert member.delete(entry, headers=reviewed).status_code == 403
    for bad in (outside, root / "link", source / ".." / ".." / "outside"):
        response = admin.post(path, headers=auth, json={"name": "bad", "input": str(bad)})
        assert response.status_code == 422
    response = admin.post(path, headers=auth, json={"name": "bad", "input": str(root / "missing")})
    assert response.json()["code"] == "folder_missing"
    source.chmod(0)
    try:
        response = admin.post(path, headers=auth, json={"name": "bad", "input": str(source)})
        assert response.json()["code"] == "folder_permission"
    finally:
        source.chmod(0o700)
    output = root / "sorted"
    output.mkdir()
    added = admin.post(path, headers=auth, json={
        "name": "new", "input": str(source), "output": str(output), "outputName": "판정 보관",
    })
    assert added.status_code == 201, added.text
    first = admin.get(path, params={"limit": 1}).json()
    assert first["orderRevision"] != initial["orderRevision"]
    assert first["items"][0]["name"] == "new"
    assert first["orderRevision"] == admin.get(path, params={"offset": 1}).json()["orderRevision"]
    assert admin.patch(f"{path}/{old['id']}", headers=auth, json={"name": "renamed"}).is_success
    renamed = admin.get(path, params={"offset": 1}).json()
    assert renamed["orderRevision"] != first["orderRevision"]
    assert admin.delete(f"{path}/{old['id']}", headers=auth).status_code == 204
    assert [row["name"] for row in admin.get(path).json()["items"]] == ["new"]
    last = admin.get(path, params={"offset": 1}).json()
    assert not last["items"]
    assert last["orderRevision"] != renamed["orderRevision"]
    assert source.is_dir()
    with closing(sqlite3.connect(tmp_path / "inspection-folders.sqlite")) as db:
        assert db.execute("select event,actor from audit order by rowid").fetchall() == [
            ("refused", "member"), ("migrate", "installation"), ("refused", "member"), ("refused", "member"),
            *[("refused", "admin")] * 5, ("add", "admin"), ("rename", "admin"), ("remove", "admin")]
    source.rename(root / "moved")
    source.symlink_to(outside, target_is_directory=True)
    assert "input" in admin.get(path).json()["items"][0]["issues"]
    assert admin.get(path).json()["orderRevision"] == last["orderRevision"]
    project = admin.post("/api/v2/projects", headers=auth, json={"name": "Camera"}).json()["id"]
    folders = admin.get(f"/api/v2/projects/{project}/inspection-folders").json()
    # A link has taken the place of the folder, so the folder itself cannot be opened.
    assert folders.pop("inputs") == [dict(name="new", path=str(source), unreadable=True, training=False, output=True)]
    incoming, outgoing = folders.pop("inputMarks"), folders.pop("outputMarks")
    assert incoming.keys() == outgoing.keys() == {"new"}
    assert len(incoming["new"]) == len(outgoing["new"]) == 64
    assert incoming["new"] != outgoing["new"]
    assert folders == {"input": ["new"], "output": ["new"], "outputNames": {"new": "판정 보관"}}
    assert admin.patch(f"{path}/{added.json()['id']}", headers=auth, json={"name": "new"}).json()["outputName"] == "판정 보관"
    run = f"/api/v2/projects/{project}/models/unused/inspections/watch"
    assert admin.post(run, headers=auth, json={"folder": "new"}).json()["code"] == "folder_symlink"


def test_home_respects_membership_and_drafts_are_private(team, installed_optional_task_engines):
    app, admin = team
    auth = login(admin, "admin")
    project = admin.post("/api/v2/projects", headers=auth,
                         json={"name": "Reader", "task": "text_reading"}).json()["id"]
    member = TestClient(app, base_url=ORIGIN)
    member_auth = login(member, "member")
    home = "/api/v2/home"
    assert member.get(home).json()["items"][0]["projectId"] == project
    assert admin.get(home).json()["items"][0]["stage"] == "photos"
    accounts = app.state.accounts
    users = {user["username"]: user["id"] for user in accounts.users()}
    access = f"/api/v2/projects/{project}/access"
    assert admin.put(access, headers=auth, json={"mode":"assigned","losingAccess":[users["member"]]}).is_success
    assert member.get(home).json()["items"] == []
    assert admin.put(access+"/assignment",headers=auth,json={"userId":users["member"],"role":"viewer"}).is_success
    assert member.get(home).json()["items"][0]["projectId"] == project
    path = f"/api/v2/projects/{project}/ocr/region-draft"
    draft = {"regions": [{"id": "region-1", "box": [0, 0, 20, 20], "rule": {}}]}
    assert member.put(path, headers=member_auth, json={"revision": None, "draft": draft}).status_code == 403
    assert admin.put(access+"/assignment",headers=auth,json={"userId":users["member"],"role":"labeller"}).is_success
    saved = admin.put(path, headers=auth, json={"revision": None, "draft": draft})
    assert saved.status_code == 200, saved.text
    assert admin.get(path).json()["draft"]["regions"][0]["box"] == [0, 0, 20, 20]
    assert member.get(path).json()["draft"] is None
    assert admin.put(path, headers=auth, json={"revision": None, "draft": draft}).status_code == 409
    from backend.api.v2 import region_drafts
    from unittest.mock import patch
    with patch.object(region_drafts, "_now", return_value=10**12):
        assert admin.get(path).json()["draft"] is None
        assert admin.put(path, headers=auth, json={"revision": saved.json()["revision"], "draft": draft}).status_code == 409


def test_home_lists_box_and_region_projects_that_have_photos_but_no_labels(team):
    """A detection or segmentation project with unreviewed photos must not break the team's home."""
    import time

    from backend.tests.test_api_v2 import png

    app, admin = team
    auth = login(admin, "admin")
    for task in ("detection", "segmentation"):
        project = admin.post("/api/v2/projects", headers=auth, json={"name": task, "task": task}).json()["id"]
        base = f"/api/v2/projects/{project}"
        job = admin.post(base + "/imports", headers=auth, files=[("files", ("a.png", png(), "image/png"))])
        assert job.status_code in (200, 201, 202), job.text
        for _ in range(100):
            if admin.get(base).json().get("photoCount", 0) or admin.get(base + "/photos").json().get("items"):
                break
            time.sleep(0.05)
    home = admin.get("/api/v2/home")
    assert home.status_code == 200, home.text
    stages = {item["name"]: item["stage"] for item in home.json()["items"]}
    assert stages["detection"] == "labels" and stages["segmentation"] == "labels"
