"""Never ask someone to approve a write the selected task or installation cannot perform."""

import pytest

from backend.assistant.tool_help import PROVIDER_NAMES
from backend.tests.test_api_v2 import installed_optional_task_engines  # noqa: F401
from backend.tests.test_assistant_product_journeys import API, respond, start_journey
from backend.tests.test_team_assistant import session, wait  # noqa: F401

pytest_plugins = ["backend.tests.test_team_server"]


READER = {"referencePhotoId": "p", "regions": [{"box": [0, 0, 24, 24], "rule": {"length": 2}}]}
PAIRS = {"pairs": [{"highPhotoId": str(i), "scene": str(i)} for i in range(6)], "degradation": {}}
SCALE = {"name": "두 배 확대", "method": "bicubic"}


@pytest.mark.parametrize(("task", "tool", "options", "reason"), [
    ("detection", "put_region_draft", {"body": {"revision": None, "draft": {"regions": []}}}, "reading_task"),
    ("detection", "delete_region_draft", {"revision": "1" * 32}, "reading_task"),
    ("classification", "create_reader", {"body": READER}, "reading_task"),
    ("classification", "fine_tune", {"model_id": "m", "body": {"epochs": 2}}, "reading_task"),
    ("classification", "accept", {"model_id": "m", "photo_id": "p", "body": {"revision": 1}}, "reading_task"),
    ("classification", "paired_training", {"body": PAIRS}, "restoration_engine"),
    ("anomaly", "paired_training", {"body": PAIRS}, "restoration_task"),
    ("anomaly", "set_recipe", {"body": {"recipe": None}}, "recipe_task"),
    ("anomaly", "audit_enhancement", {"model_id": "m", "body": SCALE}, "recipe_task"),
    ("detection", "set_recipe", {"body": {"recipe": SCALE}}, "recipe_size"),
    ("segmentation", "audit_enhancement", {"model_id": "m", "body": SCALE}, "recipe_size"),
])
def test_unavailable_operation_stops_before_approval(session, monkeypatch, installed_optional_task_engines,  # noqa: F811
                                                     task, tool, options, reason):
    monkeypatch.delenv("MODU_ENHANCEMENT_PYTHON", raising=False)
    _, client = session
    project = client.post(API, json={"name": "작업 대상", "task": task}).json()["id"]
    rid, _ = start_journey(session, "이 프로젝트에서 선택한 작업을 실행하십시오.", [
        (PROVIDER_NAMES.get(tool, tool), {"project_id": project, **options}),
    ], project=project)
    view = wait(client, rid, "failed", "approval")
    assert view["state"] == "failed"
    assert all(event["type"] != "approval" for event in view["events"])
    assert view["events"][-1]["reason"] == "assistant_" + reason
    assert view["events"][-1]["tool"] == tool


@pytest.mark.parametrize(("tool", "options", "reason"), [
    ("create_reader", {"body": {**READER, "detector": "server"}}, "reading_engine"),
    ("fine_tune", {"model_id": "m", "body": {"epochs": 2}}, "reading_training"),
])
def test_reader_checks_the_requested_engine(session, monkeypatch, installed_optional_task_engines,  # noqa: F811
                                            tool, options, reason):
    monkeypatch.delenv("MODU_OCR_TRAIN_PYTHON", raising=False)
    _, client = session
    project = client.post(API, json={"name": "문자 확인", "task": "text_reading"}).json()["id"]
    rid, _ = start_journey(session, "문자 읽기 모델을 만드십시오.", [
        (PROVIDER_NAMES[tool], {"project_id": project, **options}),
    ], project=project)
    view = wait(client, rid, "failed", "approval")
    assert view["state"] == "failed"
    assert all(event["type"] != "approval" for event in view["events"])
    assert view["events"][-1]["reason"] == "assistant_" + reason


def test_preview_rechecks_training_engine_after_approval(session, monkeypatch, installed_optional_task_engines):  # noqa: F811
    _, client = session
    project = client.post(API, json={"name": "사진 복원"}).json()["id"]
    rid, _ = start_journey(session, "사진 여섯 장으로 복원을 학습하십시오.", [
        ("paired_training", {"project_id": project, "body": PAIRS}),
    ], project=project)
    card = wait(client, rid, "approval")["events"][-1]
    assert card["tool"] == "paired_training"
    monkeypatch.delenv("MODU_ENHANCEMENT_PYTHON")
    respond(client, rid, "approval", card, approve=True)
    view = wait(client, rid, "failed")
    assert view["events"][-1]["reason"] == "assistant_restoration_engine"
    assert client.get(f"{API}/{project}").json()["latestJob"] is None
