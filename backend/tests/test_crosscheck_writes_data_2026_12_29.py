"""One manager, two browser tabs. Only generated pictures, through the team HTTP routes."""

from pathlib import Path

import pytest

from backend.tests.test_api_v2 import create, imported, photos, relabel, save_good_label
from backend.tests.test_team_server import login, team  # noqa: F401


@pytest.fixture
def board(team):
    _, api = team
    api.headers.update(login(api, "member"))
    project = create(api)
    imported(api, project, per_label=2)
    rows = photos(api, project)["items"]
    return api, project, f"/api/v2/projects/{project}", [p for p in rows if p["label"] == "OK"]


def changed(api, project, original):
    saved = relabel(api, project, original, "NG")
    saved.raise_for_status()
    current = saved.json()["photo"]
    assert current["label"] == "NG" and current["revision"] > original["revision"]
    return current


@pytest.mark.parametrize("count", [1, 2])
def test_removal_after_relabel(board, count):
    api, project, path, rows = board
    ids = [p["id"] for p in rows[:count]]
    assert len(ids) == count
    changed(api, project, rows[0])
    result = (api.delete(path + "/photos/" + ids[0], params={"revision": rows[0]["revision"]}) if count == 1
              else api.post(path + "/photos/delete", json=selection(rows[:count])))
    left = {p["id"]: p["label"] for p in photos(api, project)["items"]}
    assert set(ids) <= left.keys() and left[ids[0]] == "NG" and result.status_code == 409, (result.text, left)


def test_delete_renamed_project(board):
    api, project, path, rows = board
    old = api.get(path).json()["name"]
    api.get(path + "/removal-holds").raise_for_status()
    name = old + " 수정"
    assert api.patch(path, json={"name": name}).json()["name"] == name
    changed(api, project, rows[0])
    result = api.delete(path, params={"expectedName": old})
    current = api.get(path)
    assert result.status_code == 409 and current.is_success and current.json()["name"] == name, result.text


def test_purge_a_new_exclusion(board):
    api, project, path, rows = board
    pid = rows[0]["id"]
    selection = {"ids": [pid]}
    api.post(path + "/photos/exclude", json=selection).raise_for_status()
    listing = path + "/photos/excluded"
    before = api.get(listing).json()["items"]
    assert len(before) == 1
    api.post(path + "/photos/restore", json=selection).raise_for_status()
    restored = next(p for p in photos(api, project)["items"] if p["id"] == pid)
    changed(api, project, restored)
    api.post(path + "/photos/exclude", json=selection).raise_for_status()
    result = api.post(listing + "/delete", json={"ids": [pid], "revisions": {pid: before[0]["revision"]}})
    left = api.get(listing).json()["total"]
    assert left == 1 and result.status_code == 409, (result.text, left)


def test_destination_is_now_good(board):
    api, project, path, rows = board
    save_good_label(api, path, "OK").raise_for_status()
    target = "별도"
    api.post(path + "/labels", json={"name": target}).raise_for_status()
    assert api.get(path).json()["normalLabel"] == "OK"
    row = next(p for p in photos(api, project)["items"] if p["id"] == rows[0]["id"])
    pid = row["id"]
    move = {"expectedNormal": False, "ids": [pid], "revisions": {pid: row["revision"]}, "label": target}
    save_good_label(api, path, target).raise_for_status()
    assert api.get(path).json()["normalLabel"] == target
    result = api.post(path + "/photos/move", json=move)
    assigned = next(p["label"] for p in photos(api, project)["items"] if p["id"] == pid)
    assert result.status_code == 409 and result.json()["code"] == "label_role_changed" and assigned == row["label"], (result.status_code, assigned)


def test_delayed_defect_size(board):
    api, _, path, _ = board
    url = path + "/smallest-defect"
    assert api.put(url, json={"pixels": 8}).json()["stated"] == 8
    assert api.get(url).json()["stated"] == 8
    assert api.put(url, json={"pixels": 2}).json()["stated"] == 2
    result = api.put(url, json={"pixels": 16, "expectedPixels": 8})
    current = api.get(url).json()["stated"]
    assert result.is_error and current == 2, (result.status_code, current)


def test_clear_replaced_recipe(board):
    api, _, path, _ = board
    url = path + "/enhancement/recipe"
    recipe = {"method": "illumination", "name": "밝기", "gamma": 0.5}
    api.put(url, json={"recipe": recipe}).raise_for_status()
    shown = api.get(url).json()["recipe"]
    assert shown["gamma"] == 0.5
    replacement = dict(recipe, name="수정", gamma=0.7)
    assert api.put(url, json={"recipe": replacement}).json()["recipe"]["gamma"] == 0.7
    result = api.put(url, json={"recipe": None, "expectedRecipe": shown})
    current = api.get(url).json()["recipe"]
    assert result.is_error and current and current["gamma"] == 0.7, (result.status_code, current)


def test_delete_revised_orphan(board):
    api, _, path, _ = board
    cls = "흠"
    book = path + "/defect-book"
    endpoint = book + "/classes/" + cls

    def retire(text):
        api.post(path + "/labels", json={"name": cls}).raise_for_status()
        version = api.get(book).json()["version"]
        api.put(endpoint, json={"definition": text, "expectedVersion": version}).raise_for_status()
        api.delete(path + "/labels", params={"label": cls}).raise_for_status()
        assert api.get(book).json()["orphans"][0]["definition"] == text

    retire("기존 정의")
    before = api.get(book).json()["version"]
    retire("새 정의")
    result = api.delete(endpoint, params={"expectedVersion": before})
    current = api.get(book).json()["orphans"]
    assert result.status_code == 409 and current and current[0]["definition"] == "새 정의", (result.status_code, current)
    api.delete(endpoint, params={"expectedVersion": api.get(book).json()["version"]}).raise_for_status()
    retire("다시 작성")
    api.delete(endpoint).raise_for_status()


def test_undo_old_exclusion(board):
    api, project, path, rows = board
    pid = rows[0]["id"]
    selection = {"ids": [pid]}
    first = api.post(path + "/photos/exclude", json=selection).json()
    api.post(path + "/photos/restore", json=selection).raise_for_status()
    restored = next(p for p in photos(api, project)["items"] if p["id"] == pid)
    changed(api, project, restored)
    api.post(path + "/photos/exclude", json=selection).raise_for_status()
    result = api.post(path + "/photos/restore", json={"ids": first["excluded"], "revisions": first["revisions"]})
    current = api.get(path + "/photos/excluded").json()["items"]
    assert result.status_code == 409 and current and current[0]["label"] == "NG", (result.text, current)


def test_delayed_project_name(board):
    api, _, path, _ = board
    original = api.get(path).json()["name"]
    first = original + " 새 이름"
    assert api.patch(path, json={"name": first}).json()["name"] == first
    result = api.patch(path, json={"name": original + " 지연", "expectedName": original})
    current = api.get(path).json()["name"]
    assert result.is_error and current == first, (result.status_code, current)


def test_class_name_with_slash(board):
    api, _, path, _ = board
    cls = "가/나"
    api.post(path + "/labels", json={"name": cls}).raise_for_status()
    book = path + "/defect-book"
    before = api.get(book).json()
    assert cls in [item["cls"] for item in before["classes"]]
    result = api.put(book + "/classes", params={"cls": cls},
                     json={"definition": "길게 난 흠", "criteria": "", "expectedVersion": before["version"]})
    current = next(item for item in api.get(book).json()["classes"] if item["cls"] == cls)
    assert result.is_success and current["definition"] == "길게 난 흠", (result.status_code, result.text)


@pytest.fixture
def stored_model(board, team, monkeypatch):
    from backend.api.routes_project import _load_project_unfenced
    from backend.api.v2 import routes, store
    from backend.tests.test_acceleration import tiny_classifier

    api, pid, path, _ = board
    app, _ = team
    project = _load_project_unfenced(next(app.state.core.state.project_dir.glob("*-" + pid)))
    model = "job_probe"
    root = Path(project["models_dir"]) / model
    root.mkdir()
    tiny_classifier(root)
    with store.transaction(project) as state:
        store.add_job(state, model, "training", last_state="done", evaluation={"total": 8})
    monkeypatch.setattr(routes, "_training_view", lambda *args: {"state": "done", "stage": "done"})
    return api, path + "/models/" + model, root


def test_remove_renamed_model(stored_model):
    api, url, root = stored_model
    old = "임시"
    assert api.patch(url, json={"name": old, "expectedName": None}).json()["name"] == old
    update = api.patch(url, json={"name": "보존", "expectedName": old, "note": "검증용", "expectedNote": None})
    assert update.json()["name"] == "보존"
    graph = root / "classifier.onnx"
    assert graph.is_file()
    result = api.delete(url, params={"expectedName": old, "expectedNote": ""})
    assert graph.is_file() and result.status_code == 409, (result.status_code, result.text)


def test_interrupted_create_then_retry(board, monkeypatch):
    import errno

    from backend.api.v2 import store

    api, _, _, _ = board
    endpoint = "/api/v2/projects"
    spec = {"name": "새 검사", "task": "classification", "variant": "goodbad"}
    written = []
    real = store.write_state

    def full(project, state):
        if project["name"] == spec["name"] and state.get("variant") == spec["variant"]:
            written.append(project["id"])
            raise OSError(errno.ENOSPC, "full")
        return real(project, state)

    with monkeypatch.context() as failure:
        failure.setattr(store, "write_state", full)
        failure.setattr(api._transport, "raise_server_exceptions", False)
        interrupted = api.post(endpoint, json=spec)
    assert written and interrupted.is_error
    again = api.post(endpoint, json=spec)
    current = [p for p in api.get(endpoint).json()["items"] if p["name"] == spec["name"]]
    assert again.is_success and [p["id"] for p in current] == [again.json()["id"]], (
        interrupted.status_code, again.status_code, [(p["id"], p.get("variant")) for p in current]
    )


def test_check_receipt_write_failure(stored_model, monkeypatch):
    import sqlite3

    from backend.api.v2 import acceleration

    api, url, _ = stored_model
    monkeypatch.setattr(acceleration, "_running", {})
    monkeypatch.setenv("MODU_PATCH_ORT_DEVICE", "cpu")
    monkeypatch.setattr(api._transport, "raise_server_exceptions", False)
    attempts = []

    def no_space(project, report):
        attempts.append(report["id"])
        raise sqlite3.OperationalError("database or disk is full")

    monkeypatch.setattr(acceleration, "_save", no_space)
    url += "/acceleration/checks"
    first = api.post(url, json={"runtime": "openvino"})
    assert attempts and first.status_code == 503, (first.status_code, first.text)
    retry = api.post(url, json={"runtime": "openvino"})
    assert len(attempts) == 2 and not acceleration._running, (first.status_code, retry.status_code, retry.text)


def test_purge_unlink_failure(board, team, monkeypatch):
    import errno

    app, _ = team
    api, project, path, rows = board
    selection = {"ids": [rows[0]["id"]]}
    api.post(path + "/photos/exclude", json=selection).raise_for_status()
    folder = next(app.state.core.state.project_dir.glob("*-" + project)) / "v2" / "excluded"
    original, = folder.iterdir()
    real = Path.unlink
    attempts = []

    def busy(file, *args, **kwargs):
        if file == original:
            attempts.append(file)
            raise OSError(errno.EBUSY, "busy")
        return real(file, *args, **kwargs)

    url = path + "/photos/excluded/delete"
    with monkeypatch.context() as failure:
        failure.setattr(Path, "unlink", busy)
        failure.setattr(api._transport, "raise_server_exceptions", False)
        first = api.post(url, json=selection)
    assert attempts and first.is_error
    left = api.get(path + "/photos/excluded").json()["total"]
    retry = api.post(url, json=selection)
    assert left == 1 and retry.is_success and not original.exists(), (first.status_code, left, retry.status_code)


def selection(rows):
    return {"ids": [p["id"] for p in rows], "revisions": {p["id"]: p["revision"] for p in rows}}


@pytest.mark.parametrize("action", ["delete", "exclude"])
def test_selected_and_legacy(board, action):
    api, project, path, rows = board
    url = path + "/photos/" + action
    old = selection(rows)
    changed(api, project, rows[0])
    assert api.post(url, json=old).status_code == 409
    api.post(url, json=selection(rows[1:])).raise_for_status()
    api.post(url, json={"ids": [rows[0]["id"]]}).raise_for_status()


@pytest.mark.parametrize("action", ["restore", "excluded/delete"])
def test_current_exclusion_or_legacy(board, action):
    api, _, path, rows = board
    base = path + "/photos/"
    first = api.post(base + "exclude", json=selection(rows)).json()
    listed = api.get(base + "excluded").json()["items"]
    assert selection(listed)["revisions"] == first["revisions"] == selection(rows)["revisions"]
    api.post(base + action, json=selection(listed[:1])).raise_for_status()
    api.post(base + action, json={"ids": [listed[1]["id"]]}).raise_for_status()


def test_resume_purge_after_unlink(board, monkeypatch):
    from backend.api.v2 import moves
    api, _, path, rows = board
    body = {"ids": [rows[0]["id"]]}
    api.post(path + "/photos/exclude", json=body).raise_for_status()
    with monkeypatch.context() as failure:
        failure.setattr(api._transport, "raise_server_exceptions", False)
        failure.setattr(moves, "_finish_purge", lambda *_: 1 / 0)
        assert api.post(path + "/photos/excluded/delete", json=body).is_error
    assert api.get(path + "/photos/excluded").json()["total"] == 0


def test_patch_destination_and_legacy(board):
    api, project, path, rows = board
    save_good_label(api, path, "NG").raise_for_status()
    row = next(p for p in photos(api, project)["items"] if p["id"] == rows[0]["id"])
    url = path + "/photos/" + row["id"]
    body = {"revision": row["revision"], "label": "NG"}
    assert api.patch(url, json=dict(body, expectedNormal=False)).status_code == 409
    api.patch(url, json=dict(body, expectedNormal=True)).raise_for_status()
    api.patch(url, json=dict(body, revision=row["revision"] + 1, label="OK")).raise_for_status()


def test_unset_stale_and_already_saved_settings(board):
    api, _, path, _ = board
    for route, field, key, value, other in (
        ("/smallest-defect", "pixels", "expectedPixels", 7, 10),
        ("/label-quality/settings", "agreementThreshold", "expectedAgreementThreshold", 0.74, 0.84),
        ("/enhancement/recipe", "recipe", "expectedRecipe", {"method": "illumination", "name": "밝기"}, None),
    ):
        url = path + route
        api.put(url, json={field: value}).raise_for_status()
        api.put(url, json={field: value, key: None}).raise_for_status()
        assert api.put(url, json={field: other, key: None}).status_code == 409
        seen = api.put(url, json={field: value}).json()[field] if field != "pixels" else value
        api.put(url, json={field: other, key: seen}).raise_for_status()
    before = api.get(path).json()
    body = {"name": "변경", "expectedName": before["name"], "variant": "종류", "expectedVariant": before.get("variant")}
    for _ in range(2):
        api.patch(path, json=body).raise_for_status()
    assert api.patch(path, json=dict(body, variant="새 유형")).status_code == 409


def test_project_removal_only_shown_values(board):
    import json
    api, project, path, rows = board
    seen = api.get(path + "/removal-holds?includeProject=true").json()
    params = dict(expectedName=seen["name"], expectedPhotos=4, expectedModels=0, expectedHolds=json.dumps(seen["holds"]))
    for key, value in (("expectedPhotos", 3), ("expectedModels", 1), ("expectedHolds", "{}")):
        assert api.delete(path, params={**params, key: value}).status_code == 409
    changed(api, project, rows[0])
    api.delete(path, params=params).raise_for_status()
    api.delete("/api/v2/projects/" + create(api)).raise_for_status()


@pytest.mark.parametrize("legacy", [False, True])
def test_delete_model_description(stored_model, legacy):
    api, url, root = stored_model
    api.patch(url, json={"note": "메모"}).raise_for_status()
    assert api.delete(url, params={"expectedNote": ""}).status_code == 409
    api.delete(url, params={} if legacy else {"expectedName": "", "expectedNote": "메모"}).raise_for_status()
    assert not (root / "classifier.onnx").exists()


def test_reference_and_removal_by_class_query(board):
    api, _, path, rows = board
    cls = "흠/자국"
    api.post(path + "/labels", json={"name": cls}).raise_for_status()
    url = path + "/defect-book/classes"
    api.post(url + "/references", params={"cls": cls},
             json={"photoId": rows[0]["id"], "kind": "borderline"}).raise_for_status()
    api.delete(path + "/labels", params={"label": cls}).raise_for_status()
    api.delete(url, params={"cls": cls}).raise_for_status()


def test_project_creation_publishes_initial_settings(board):
    api, _, _, _ = board
    data = dict(name="초기 설정", task="classification", variant="goodbad", normalLabel="양품", directionEnabled=True)
    new = api.post("/api/v2/projects", json=data).json()
    listed = next(p for p in api.get("/api/v2/projects").json()["items"] if p["id"] == new["id"])
    assert all(listed[k] == v for k, v in data.items())


def test_check_thread_does_not_reserve_slot(stored_model, monkeypatch):
    from backend.api.v2 import acceleration
    api, url, _ = stored_model
    monkeypatch.setattr(acceleration, "_running", {})
    monkeypatch.setenv("MODU_PATCH_ORT_DEVICE", "cpu")
    original = acceleration.threading.Thread.start

    def refuse(thread):
        if thread.name == "acceleration-check":
            raise RuntimeError("not started")
        return original(thread)

    monkeypatch.setattr(acceleration.threading.Thread, "start", refuse)
    for _ in range(2):
        response = api.post(url + "/acceleration/checks", json={"runtime": "openvino"})
        assert response.status_code == 503 and response.json()["code"] == "acceleration_start_failed"
        assert not acceleration._running


def test_other_failed_submissions(monkeypatch):
    from backend.api.v2 import evaluation_jobs, label_drafts, smartlabel
    from backend.api.v2.errors import ApiV2Error

    def fail(*args, **kwargs):
        raise RuntimeError("not started")

    project = {"id": "test"}
    monkeypatch.setattr(evaluation_jobs._workers, "submit", fail)
    ended = []
    with pytest.raises(ApiV2Error):
        evaluation_jobs.run(project, "comparison", fail, ended=lambda: ended.append(True))
    assert ended == [True]
    monkeypatch.setattr(label_drafts, "_jobs", {})
    monkeypatch.setattr(label_drafts, "store_job", lambda *_: None)
    monkeypatch.setattr(smartlabel, "_jobs", {})
    monkeypatch.setattr(smartlabel, "project_for", lambda *_: project)
    monkeypatch.setattr(smartlabel.store, "read_state", lambda *_: {"photos": {}})
    monkeypatch.setattr(smartlabel.threading.Thread, "start", fail)
    with pytest.raises(ApiV2Error):
        label_drafts.start_job(project, "examples", 1, fail)
    with pytest.raises(ApiV2Error):
        smartlabel.start_embeddings("test", None)
    assert not label_drafts._jobs and not smartlabel._jobs


def test_photo_and_label_import_role_change(board):
    from backend.tests.test_api_v2 import png
    from backend.tests.test_api_v2_label_exchange import upload

    api, project, path, _ = board
    save_good_label(api, path, "OK").raise_for_status()
    entries = [("NG/sample.png", png(dot=39))]
    options = dict(format="folders", reviewed=True, expectedNormalLabel="OK")
    token = upload(api, project, entries, **options).json()["preview"]["previewToken"]
    save_good_label(api, path, "NG").raise_for_status()
    for result in (
        upload(api, project, entries, **options, previewToken=token),
        api.post(path + "/imports", params={"expectedNormalLabel": "OK"}, data={"label": "NG"},
                 files={"files": ("sample.png", png(dot=40))}),
    ):
        assert result.status_code == 409 and result.json()["code"] == "label_role_changed"
    assert len(photos(api, project)["items"]) == 4
    api.post(path + "/imports", params={"expectedNormalLabel": "NG"}, data={"label": "NG"},
             files={"files": ("sample.png", png(dot=40))}).raise_for_status()


def test_single_delete_current_or_legacy(board):
    api, _, path, rows = board
    for row, checked in zip(rows, [True, False]):
        params = {"revision": row["revision"]} if checked else {}
        api.delete(path + "/photos/" + row["id"], params=params).raise_for_status()


def test_reexclude_without_relabel_refuses_entire_batch(board):
    api, _, path, rows = board
    root = path + "/photos/"
    before = api.post(root + "exclude", json=selection(rows)).json()
    one = {"ids": [rows[0]["id"]]}
    api.post(root + "restore", json=one).raise_for_status()
    after = api.post(root + "exclude", json=one).json()
    assert after["revisions"][rows[0]["id"]] > before["revisions"][rows[0]["id"]]
    for op in ("restore", "excluded/delete"):
        stale = dict(ids=before["excluded"], revisions=before["revisions"])
        assert api.post(root + op, json=stale).status_code == 409
        assert api.get(root + "excluded").json()["total"] == 2
