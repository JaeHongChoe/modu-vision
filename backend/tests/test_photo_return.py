"""A returning editor checks the catalogue without enumerating photo rows."""
from backend.api.v2 import label_order
from backend.tests.test_api_v2 import create, imported, server  # noqa: F401


def test_photo_revision_changes_after_import_without_recounting(server, monkeypatch):
    _, api = server
    project = create(api)
    url = f"/api/v2/projects/{project}/photos/counts"
    header = "x-mv-photo-revision"
    old = api.get(url).headers[header]
    imported(api, project, per_label=1)
    current = api.get(url).headers[header]
    assert current != old
    monkeypatch.setattr(label_order, "view", lambda *_: 1 / 0)
    for _ in range(2):
        check = api.get(url, headers={"Prefer": "return=minimal"})
        assert check.status_code == 204 and not check.content
        assert check.headers[header] == current
