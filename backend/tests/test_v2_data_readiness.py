from zoneinfo import ZoneInfo

import pytest

from backend.api.v2.display_names import local_timestamp, model_name
from backend.tests.test_api_v2 import create, imported, photos, png, server, wait


def test_classification_keeps_newer_label_after_stale_save(server):
    _, api = server
    project = create(api)
    imported(api, project)
    root = f"/api/v2/projects/{project}/photos"
    photo = photos(api, project)["items"][0]
    saved = api.patch(f"{root}/{photo['id']}", json={"label": "양품", "revision": photo["revision"]})
    assert saved.status_code == 200, saved.text
    revision = saved.json()["photo"]["revision"]
    assert revision == photo["revision"] + 1
    stale = api.patch(f"{root}/{photo['id']}", json={"label": "불량", "revision": photo["revision"]})
    assert stale.status_code == 409 and stale.json()["code"] == "revision_conflict"
    assert "다른 편집자가 사진을 수정했습니다" in stale.json()["message"]
    body = {"label": "불량", "ids": [photo["id"]], "revisions": {photo["id"]: photo["revision"]}}
    assert api.post(f"{root}/move", json=body).status_code == 409
    assert next(p for p in photos(api, project)["items"] if p["id"] == photo["id"])["label"] == "양품"
    body["revisions"][photo["id"]] = revision
    assert api.post(f"{root}/move", json=body).json()["items"][0]["label"] == "불량"


@pytest.mark.parametrize("task", ["anomaly", "segmentation"])
def test_good_only_upload_marks_only_selected_batch(server, task):
    _, api = server
    project = create(api, task, task)
    path = f"/api/v2/projects/{project}/imports"
    for name, label, shade in [("plain.png", None, 40), ("good.png", "good", 80)]:
        result = api.post(path, files=[("files", (name, png(shade), "image/png"))],
                          data={"label": label} if label else None)
        assert result.status_code == 202, result.text
        assert wait(api, project, result.json()["id"])["state"] == "done"
    items = {photo["name"]: photo for photo in photos(api, project)["items"]}
    if task == "anomaly":
        assert items["good.png"]["label"] == "good"
        assert items["plain.png"]["label"] is None
        root = f"/api/v2/projects/{project}/photos"
        revisions = {p["id"]: p["revision"] for p in items.values()}
        good = items["good.png"]["id"]
        assert api.post(root + "/move", json={"ids": [good], "label": "defect", "revisions": revisions}).is_success
        stale = api.post(root + "/move", json={"ids": list(revisions), "label": "good", "revisions": revisions})
        assert stale.status_code == 409
        assert {p["name"]: p["label"] for p in photos(api, project)["items"]} == {
            "plain.png": None, "good.png": "defect"}
    else:
        assert items["good.png"]["reviewed"] is True
        assert items["plain.png"]["reviewed"] is False


@pytest.mark.parametrize("task,variable", [
    ("image_enhancement", "MODU_ENHANCEMENT_PYTHON"),
    ("text_reading", "MODU_OCR_WEIGHTS"),
])
def test_missing_engine_refuses_create_with_capabilities_reason(server, monkeypatch, task, variable):
    _, api = server
    monkeypatch.delenv(variable, raising=False)
    reason = api.get("/api/v2/capabilities").json()["unavailableTasks"][task]
    assert "설치" in reason and "관리자" in reason
    before = api.get("/api/v2/projects").json()
    response = api.post("/api/v2/projects", json={"name": "설치 확인", "task": task})
    assert response.status_code == 409
    assert response.json()["message"] == reason
    assert api.get("/api/v2/projects").json() == before


def test_model_name_and_export_timestamp_use_shared_display_format(monkeypatch):
    monkeypatch.setenv("MV_TIMEZONE", "Asia/Seoul")
    stamp = local_timestamp("2026-12-02T01:02:33Z", ZoneInfo("UTC"))
    assert stamp == "2026-12-02 10:02"
    assert model_name("classification", {"recipe": "frozen_resnet18"}) == "빠른 분류"
