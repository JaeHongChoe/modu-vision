"""OCR settings in approvals must describe the same reader or private draft as the editor."""

import json

import pytest

from backend.assistant.tool_help import PROVIDER_NAMES
from backend.engine import ocr_runtime
from backend.tests.test_api_v2 import installed_optional_task_engines, png, wait as wait_job  # noqa: F401
from backend.tests.test_assistant_product_journeys import API, respond, start_journey
from backend.tests.test_team_assistant import session, wait  # noqa: F401

pytest_plugins = ["backend.tests.test_team_server"]

RULE = {"box": [2, 4, 29, 31], "rule": {"pattern": "@@##"}}


@pytest.fixture
def reading(session, installed_optional_task_engines):  # noqa: F811
    _, client = session
    created = client.post(API, json={"name": "문자 영역", "task": "text_reading"})
    created.raise_for_status()
    project = created.json()["id"]
    base = f"{API}/{project}"
    upload = client.post(base + "/imports", files=[("files", ("mark.png", png()))])
    upload.raise_for_status()
    assert wait_job(client, project, upload.json()["id"])["state"] == "done"
    photo = client.get(base + "/photos").json()["items"][0]["id"]
    return project, photo, base + "/ocr/region-draft"


def propose(session, project, tool, **options):
    _, client = session
    rid, _ = start_journey(session, {
        "create_reader": "첫 사진에서 영역 하나로 리더를 만드십시오.",
        "put_region_draft": "첫 사진에서 영역 하나로 초안을 저장하십시오.",
        "delete_region_draft": "제 문자 영역 초안을 삭제하십시오.",
    }[tool], [
        (PROVIDER_NAMES.get(tool, tool), {"project_id": project, **options}),
        ("final", {"text": "요청한 작업을 마쳤습니다."}),
    ], project=project)
    reply = wait(client, rid, "approval", "failed")
    return rid, reply["events"][-1]


def assert_editor_values(card, root, photo):
    rows = {r["path"]: r for r in card["writeValues"]["rows"]}
    for index, (name, number) in enumerate(zip(("왼쪽", "위", "오른쪽", "아래"), RULE["box"])):
        item = rows[f"{root}.regions[0].box[{index}]"]
        assert name in item["label"] and "픽셀" in item["label"] and item["value"] == str(number)
    shown = rows[root + ".referencePhotoId"]
    assert shown["id"] == photo and shown["value"].endswith(".png") and photo not in shown["value"]
    assert shown["label"].endswith("참조 사진")
    for key in ("detector", "recognizer"):
        row = rows[f"{root}.{key}"]
        assert row["value"] == row["defaultValue"] == "모바일(한국어)"
    assert "영상 보정" in rows[root + ".enhanced"]["label"]
    assert "영역 자동 검출" in rows[root + ".automatic"]["label"]
    assert rows[root + ".calibration"]["value"] == "없음"


@pytest.mark.parametrize("tool", ["put_region_draft", "delete_region_draft"])
@pytest.mark.parametrize("change", ["confirm", "before_card", "after_card"])
def test_review_private_draft_before_replacing_or_removing_it(session, reading, tool, change):  # noqa: F811
    _, client = session
    project, photo, url = reading
    draft = dict(referencePhotoId=photo, regions=[dict(RULE, id="first")])
    existing = dict(draft, calibration=[{"photoId": photo, "texts": ["숨겨야 할 기존 정답"]}])
    before = client.put(url, json=dict(revision=None, draft=existing)).json()
    revision = before["revision"]
    if change == "before_card":
        revision = "0" * 32
    options = dict(body=dict(draft=draft, revision=revision)) if tool == "put_region_draft" else dict(revision=revision)
    rid, card = propose(session, project, tool, **options)
    if change == "before_card":
        assert card["type"] == "error" and card["reason"] == "assistant_reading_draft_changed"
        assert client.get(url).json() == before
        return
    assert card["type"] == "approval"
    lines = " ".join(card["target"]["writeChange"]["lines"])
    assert "이 계정" in lines and "영역 1개" in lines and "정답 사진 1장" in lines
    assert "숨겨야 할 기존 정답" not in json.dumps(card, ensure_ascii=False)
    if tool == "put_region_draft":
        assert_editor_values(card, "body.draft", photo)
        assert "정답 사진 0장" in lines and "기존 정답" in lines
    else:
        assert "삭제" in lines
    if change == "after_card":
        newer = client.put(url, json=dict(revision=revision, draft=dict(draft, enhanced=False))).json()
    respond(client, rid, "approval", card, approve=True)
    end = wait(client, rid, "failed", "done")
    actual = client.get(url).json()
    if change == "after_card":
        assert end["state"] == "failed" and end["events"][-1]["reason"] == "assistant_reading_draft_changed"
        assert actual == newer
    else:
        assert end["state"] == "done" and actual["revision"] != before["revision"]
        if tool == "put_region_draft":
            assert actual["draft"]["calibration"] == [] and actual["draft"]["regions"][0]["box"] == RULE["box"]
        else:
            assert actual["draft"] is None


def test_reader_card_explains_which_reader_will_be_in_use(session, reading, monkeypatch):  # noqa: F811
    monkeypatch.setattr(ocr_runtime, "load", lambda *args: (None, None, None))
    _, client = session
    project, photo, _ = reading
    first = None
    for number in (1, 2):
        rid, card = propose(session, project, "create_reader", body={"referencePhotoId": photo, "regions": [RULE]})
        assert card["type"] == "approval"
        assert_editor_values(card, "body", photo)
        lines = " ".join(card["target"]["writeChange"]["lines"])
        if number == 1:
            assert "새 리더를 운영 리더로 지정" in lines
        else:
            # One reader is in use at a time, so the sentence needs no number to say which.
            assert "지금 운영 리더의 지정은 유지됩니다." in lines and first.removeprefix("job_ocr_")[:6] not in lines
            assert any("현재 운영 모델" in line for line in card["target"]["modelLines"])
        respond(client, rid, "approval", card, approve=True)
        assert wait(client, rid, "done", "failed")["state"] == "done"
        models = client.get(f"{API}/{project}/models").json()
        first = first or models["activeModelId"]
        assert len(models["items"]) == number and first and models["activeModelId"] == first
