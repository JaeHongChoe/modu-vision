"""Duplicate cleanup checks the same pairs a person reviewed on screen."""

from pathlib import Path

import pytest

from backend.api.v2.store import class_folder
from backend.tests.test_api_v2 import create, png, server


def add(api, path, label, *dots):
    response = api.post(path + "/imports", data={"label": label} if label else {},
                        files=[("files", ("photo.png", png(dot=dot), "image/png")) for dot in dots])
    assert response.status_code == 202, response.text
    return response.json()["keptPhotoIds"]


def copies(api, path):
    return api.get(path + "/photos", params={"duplicate": True}).json()["items"]


def plan(pairs):
    return dict(ids=[p["id"] for p in pairs],
                duplicateChecks={p["id"]: p["duplicateOriginal"]["stamp"] for p in pairs})


@pytest.mark.parametrize("task", ["classification", "anomaly"])
def test_cleanup_needs_an_explicit_choice_to_resolve_one_disagreement(server, task):
    _, api = server
    path = "/api/v2/projects/" + create(api, task=task)
    first, second = add(api, path, "good", 1, 2)
    matching, = add(api, path, "good", 1)
    only_defect, = add(api, path, "defect", 2)
    rows = copies(api, path)
    assert [r["duplicateOf"] for r in rows] == [first, second]
    assert rows[-1]["duplicateOriginal"]["label"] == "good"
    response = api.post(path + "/photos/delete", json=plan(rows))
    assert response.status_code == 409 and response.json()["code"] == "duplicate_labels"
    assert api.post(path + "/photos/delete", json=dict(plan(rows), resolveDuplicate=True)).status_code == 409
    assert api.get(path + "/photos/counts").json()["counts"]["total"] == 4
    one = dict(plan(rows[1:]), resolveDuplicate=True)
    assert api.post(path + "/photos/delete", json=dict(one, ids=[first])).status_code == 409
    api.post(path + "/photos/delete", json=dict(one, ids=[second])).raise_for_status()
    result = api.post(path + "/photos/delete", json=plan(rows[:1]))
    assert result.json()["deleted"] == [matching]
    assert {p["id"]: p["label"] for p in api.get(path + "/photos").json()["items"]} == {
        first: "good", only_defect: "defect",
    }


def test_unknown_first_cannot_discard_the_only_defect_label(server):
    _, api = server
    path = "/api/v2/projects/" + create(api, task="anomaly")
    unknown, = add(api, path, None, 44)
    defect, = add(api, path, "defect", 44)
    body = plan(copies(api, path))
    assert api.post(path + "/photos/delete", json=body).status_code == 409
    body["resolveDuplicate"] = True
    assert api.post(path + "/photos/delete", json=body).status_code == 409
    result = api.post(path + "/photos/delete", json=dict(body, ids=[unknown]))
    assert result.json()["deleted"] == [unknown]
    assert api.get(path + "/photos").json()["items"][0]["id"] == defect


@pytest.mark.parametrize("change", ["copy", "original", "tag", "bytes", "missing", "unrelated"])
def test_cleanup_rechecks_the_full_batch_before_removing_anything(server, change):
    app, api = server
    project = create(api)
    path = "/api/v2/projects/" + project
    first, other, unique = add(api, path, "OK", 1, 2, 3)
    duplicate, last = add(api, path, "OK", 1, 2)
    rows = copies(api, path)
    body = plan(rows)
    assert body["ids"] == [duplicate, last]
    if change == "tag":
        api.post(path + "/photo-organize/apply",
                 json={"selection": {"ids": [last]}, "addTags": ["보관"]}).raise_for_status()
        assert copies(api, path)[-1]["duplicateOriginal"]["protected"] is True
    elif change in ("copy", "original"):
        target = last if change == "copy" else other
        for label in ("NG", "OK"):
            photo = next(p for p in api.get(path + "/photos").json()["items"] if p["id"] == target)
            api.post(path + "/photos/move", json={
                "ids": [target], "label": label, "revisions": {target: photo["revision"]},
            }).raise_for_status()
    elif change == "bytes":
        folder, = Path(app.state.project_dir).glob(f"*-{project}/v2/photos/{class_folder('OK')}")
        (folder / rows[-1]["duplicateOriginal"]["name"]).write_bytes(png(dot=20))
    elif change == "unrelated":
        body["ids"][-1] = unique
    else:
        del body["duplicateChecks"][last]
    result = api.post(path + "/photos/delete", json=body)
    assert result.status_code == 409
    assert result.json()["code"] == ("photo_integrity" if change == "bytes" else "duplicate_changed")
    assert {p["id"] for p in api.get(path + "/photos").json()["items"]} == {
        first, other, unique, duplicate, last,
    }
