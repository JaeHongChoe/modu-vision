"""Reading-region drafts on a single-user server (r3-editor): kept on the server so a reload or another PC sees them."""

from unittest.mock import patch

from backend.api.v2 import region_drafts
from backend.tests.test_api_v2 import create, installed_optional_task_engines, server  # noqa: F401  (fixtures)


def test_single_user_server_keeps_the_reading_draft(server, installed_optional_task_engines):  # noqa: F811
    _, api = server
    project = create(api, "읽기 초안", "text_reading")
    path = f"/api/v2/projects/{project}/ocr/region-draft"
    assert api.get(path).json() == {"revision": None, "draft": None, "expiresAt": None}
    draft = {
        "referencePhotoId": "p1",
        "regions": [{"id": "r1", "box": [4, 6, 120, 40], "rule": {"pattern": "KA-######"}}],
        "calibration": [{"photoId": "p1", "texts": ["KA-387600"]}],
        "detector": "server",
    }
    saved = api.put(path, json={"revision": None, "draft": draft})
    assert saved.status_code == 200, saved.text
    first = saved.json()
    # Another tab or PC reads the same draft and must name the revision it started from.
    again = api.get(path).json()
    rule = {k: v for k, v in again["draft"]["regions"][0]["rule"].items() if v is not None}
    assert rule == {"pattern": "KA-######"}
    assert again["draft"]["detector"] == "server" and again["revision"] == first["revision"]
    moved = {**draft, "regions": [{"id": "r1", "box": [8, 6, 124, 40], "rule": {}}]}
    second = api.put(path, json={"revision": first["revision"], "draft": moved})
    assert second.status_code == 200
    stale = api.put(path, json={"revision": first["revision"], "draft": draft})
    assert stale.status_code == 409 and stale.json()["code"] == "revision_conflict"
    # Empty rule fields are refused, so the editor sends only filled ones.
    empty = {**draft, "regions": [{"id": "r1", "box": [4, 6, 120, 40], "rule": {"expected": ""}}]}
    assert api.put(path, json={"revision": second.json()["revision"], "draft": empty}).status_code == 422
    # Drafts expire after 30 days of no change.
    with patch.object(region_drafts, "_now", return_value=10**12):
        assert api.get(path).json()["draft"] is None


def test_region_draft_is_only_for_reading_projects(server):  # noqa: F811
    _, api = server
    project = create(api, "검출", "detection")
    assert api.get(f"/api/v2/projects/{project}/ocr/region-draft").status_code == 404
