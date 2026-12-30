"""Regressions found while running the product like a customer on real data (cross-check, realdata)."""
import pytest

from backend.tests.test_api_v2 import create, png, server, wait  # noqa: F401  (server is a module fixture)


def _drop(api, project, entries):
    """entries: (label, file name, bytes)"""
    files = [("files", (name, data, "image/png")) for _, name, data in entries]
    paths = [f"data/{label}/{name}" for label, name, _ in entries]
    response = api.post(f"/api/v2/projects/{project}/imports", files=files, data={"relativePaths": paths})
    assert response.status_code == 202, response.text
    assert wait(api, project, response.json()["id"])["state"] == "done"


def test_training_refused_while_one_photo_carries_two_class_names(server):
    _, api = server
    project = create(api, "모순 이름표")
    entries = [("OK", f"ok-{i}.png", png(dot=i)) for i in range(10)]
    entries += [("NG", f"ng-{i}.png", png(dot=100 + i)) for i in range(5)]
    entries.append(("OK", "ng-copy.png", png(dot=100)))  # same bytes as ng-0.png, named under OK
    _drop(api, project, entries)
    photos = api.get(f"/api/v2/projects/{project}/photos").json()
    assert any(p.get("duplicateOf") for p in photos["items"]), photos
    for path, kwargs in (("/training/preflight", dict(json={"speed": "fast"})), ("/training", dict(json={"speed": "fast"}))):
        response = api.post(f"/api/v2/projects/{project}{path}", **kwargs)
        assert response.status_code == 409, (path, response.status_code, response.text)
        error = response.json()
        assert error["code"] == "conflicting_duplicates"
        assert error["details"]["count"] == 1
        assert sorted(error["details"]["groups"][0]["labels"]) == ["NG", "OK"]
        assert error["details"]["reviewPath"] == f"/p/{project}/data?duplicates=1"
    assert api.get(f"/api/v2/projects/{project}").json()["latestJob"] is None
