"""A comparison is allowed to open a frozen test set only after the reviewer sees its scope."""

import pytest
from fastapi import HTTPException

from backend.api.v2 import model_manifests, store
from backend.assistant.comparison_preview import NOT_COMPARABLE, preview_comparison
from backend.assistant.tool_help import PROVIDER_NAMES
from backend.tests.learnable_photos import SMALL_RECIPE, imported_learnable
from backend.tests.test_api_v2 import wait as wait_job
from backend.tests.test_assistant_product_journeys import API, product_session, respond, start_journey  # noqa: F401
from backend.tests.test_team_assistant import session, wait  # noqa: F401

pytest_plugins = ["backend.tests.test_team_server"]


@pytest.fixture
def recorded(tmp_path, monkeypatch):
    project = {"project_dir": str(tmp_path), "task": "classification"}
    entries = {mid: {"kind": "training", "last_state": "done", "manifestDigest": mid}
               for mid in ("job_101010", "job_202020")}
    photos = {mid: {"first": {"split": "val", "sha256": "one"}} for mid in entries}
    monkeypatch.setattr(store, "metadata", lambda _: ({}, None))
    monkeypatch.setattr(store, "job_entry", lambda _, mid: entries[mid])
    monkeypatch.setattr(model_manifests, "read", lambda _, digest: {"state": {"photos": photos[digest]}})
    return project, entries, photos


def test_validation_fallback_and_mismatched_snapshots(recorded):
    project, entries, photos = recorded
    user = {"administrator": True}
    card = preview_comparison(project, user, list(entries))
    assert card["comparisonSplit"] == "val"
    assert "검증 사진 1장" in " ".join(card["writeChange"]["lines"])
    photos["job_101010"]["first"]["sha256"] = "different"
    with pytest.raises(HTTPException) as exc:
        preview_comparison(project, user, list(entries))
    assert exc.value.detail == NOT_COMPARABLE
    photos["job_101010"]["first"] = {"split": "test", "sha256": "one"}
    with pytest.raises(HTTPException) as exc:
        preview_comparison(project, user, list(entries))
    assert exc.value.detail == NOT_COMPARABLE


def test_parent_reader_uses_childs_recorded_test_cohort(recorded):
    project, entries, photos = recorded
    project["task"] = "text_reading"
    entries["job_101010"].update(ocr=True, manifestDigest=None)
    entries["job_202020"].update(ocrTune=True, parent="job_101010")
    photos["job_202020"]["second"] = {"split": "test", "sha256": "two"}
    card = preview_comparison(project, {"administrator": True}, list(entries))
    assert card["comparisonSplit"] == "test"
    assert "시험 사진 1장의 저장된 문자 읽기 성적" in " ".join(card["writeChange"]["lines"])


def test_the_summary_keeps_the_two_parts_of_the_photos_for_a_person():
    from backend.assistant.runtime import Runtime

    first = dict(modelId="job_101010", total=8, missed=0, falseRejects=0, review=7, modelReview=2, heldPasses=5)
    second = dict(modelId="job_202020", total=8, missed=0, falseRejects=0, review=1, modelReview=1, heldPasses=0)
    said = object.__new__(Runtime).compact({"labels": {}}, {"split": "test", "total": 8, "models": [first, second]})
    assert [[row[key] for key in ("review", "modelReview", "heldPasses")] for row in said["models"]] == [[7, 2, 5], [1, 1, 0]]


def test_comparison_names_the_holdout_before_opening_it(product_session):  # noqa: F811
    _, client = product_session
    project = client.post(API, json={"name": "비교", "task": "classification", "normalLabel": "OK"}).json()["id"]
    base = f"{API}/{project}"
    imported_learnable(client, project)
    # Named: from nothing the automatic training has one candidate, and a comparison needs two models (R283).
    search = client.post(base + "/training/search", json=dict(maxRuns=2, candidates=[
        dict(SMALL_RECIPE, augmentation=augmentation) for augmentation in ("none", "standard")]))
    search.raise_for_status()
    ranked = wait_job(client, project, search.json()["id"])
    assert ranked["state"] == "done" and ranked["split"] == "val"
    models = [entry["modelId"] for entry in ranked["models"]]
    assert len(models) == 2
    # Automatic names include the minute. The two sequential trainings may cross its boundary.
    for mid in models:
        client.patch(f"{base}/models/{mid}", json={"name": "검사 후보"}).raise_for_status()

    def inventory():
        return client.get(base + "/models").json()["items"]

    before = inventory()
    count = before[0]["splitCounts"]["test"]

    def unopened():
        return all(not item["testPhotoUses"] and not item["metrics"]["test"] for item in inventory())

    assert count and unopened()
    rid, _ = start_journey(product_session, "프로젝트 사진 수만 알려 주십시오.", [
        ("final", {"text": "사진 32장입니다."}),
    ], project=project)
    summary = wait(client, rid, "done", "failed")
    assert summary["state"] == "done" and unopened()
    assert not any(event.get("operationId", "").startswith("model_results_") for event in summary["events"])

    def request(prompt, ids):
        rid, _ = start_journey(product_session, prompt, [
            (PROVIDER_NAMES.get("compare_models", "compare_models"),
             {"project_id": project, "body": {"models": ids}}),
            ("final", {"text": "두 모델을 비교했습니다."}),
        ], project=project)
        reply = wait(client, rid, "approval", "failed")
        return rid, reply["events"][-1]

    rid, card = request("두 후보를 비교해 주십시오.", models)
    assert card["type"] == "approval"
    lines = " ".join(card["target"]["writeChange"]["lines"])
    assert f"시험 사진 {count}장" in lines and "독립적인 최종 성능 근거" in lines
    # The card puts the model descriptions above the lines about the holdout.
    targets = card["target"]["modelLines"]
    assert len(targets) == len(models)
    for mid, line in zip(models, targets, strict=True):
        assert "검사 후보" in line and "학습 시작" in line
        assert f"모델 번호 {mid.removeprefix('job_')[:6]}" in line
    assert unopened()
    respond(client, rid, "approval", card, approve=False)
    assert unopened()
    for message, ids, reason in (
        ("검증 사진으로 두 모델을 비교하십시오.", models, "assistant_validation_only"),
        ("시험 사진을 사용하지 말고 비교하십시오.", models, "assistant_validation_only"),
        ("두 모델을 비교하십시오.", [models[0]] * 2, "assistant_not_comparable"),
        ("두 모델을 비교하십시오.", [models[0], "job_missing"], "assistant_not_comparable"),
    ):
        _, blocked = request(message, ids)
        assert blocked["type"] == "error" and blocked["reason"] == reason
    assert unopened()

    rid, card = request("따로 둔 시험 사진으로 두 후보를 비교하십시오.", models)
    respond(client, rid, "approval", card, approve=True)
    completed = wait(client, rid, "done", "failed")
    assert completed["state"] == "done"
    result, = (event["result"] for event in completed["events"]
               if event["type"] == "result" and event["operationId"].startswith("compare_models_"))
    assert [item["modelId"] for item in result["models"]] == models
    assert "photos" not in result
    for item in result["models"]:
        assert "photos" not in item
        assert 0 < item["defects"] <= item["total"] == count
        assert 0 <= item["missed"] <= item["misclassifiedDefects"] <= item["defects"]
        assert item["misclassifiedDefects"] <= item["wrong"]
    assert all(item["testPhotoUses"] == ["comparison"] for item in inventory())
    rid, card = request("같은 모델을 다시 비교하십시오.", models)
    assert "이미" in " ".join(card["target"]["writeChange"]["lines"])
    respond(client, rid, "approval", card, approve=False)


def test_a_long_run_of_blanks_costs_no_more_than_its_length():
    """S3-3과 같은 형태의 정규식입니다. 사용자의 말을 이벤트 루프에서 대조하므로 비용이 길이에 비례해야 합니다."""
    import time

    from backend.assistant import comparison_preview, project_creation

    words = {word: [word + " " * 3900 + "x"] for word in ("검증", "시험", "미검률", "팀 전체", "기본 역할")}
    words["따옴표"] = ["‘" * 3900]
    access = dict(projectName="검사", mode="team", previousMode="assigned", defaultRole=None, nextDefaultRole="viewer")
    started = time.thread_time()
    for said in words.values():
        assert not comparison_preview.requests_validation(said)
        assert project_creation.prepare(dict(name="검사", missRateTarget=.02), said).get("missRateTarget") is None
        with pytest.raises(HTTPException):
            project_creation.require_access_request("set_access", access, said)
    assert time.thread_time() - started < .1
    assert comparison_preview.requests_validation(["검증" + " " * 3900 + "사진만 비교하십시오."])


def test_unwatched_training_can_be_compared_and_described(product_session):  # noqa: F811
    from backend.tests.test_crosscheck_paths import until
    from backend.tests.test_operating_model import _project

    app, client = product_session
    pid = client.post(API, json={"name": "학습 기록 확인", "task": "classification", "normalLabel": "OK"}).json()["id"]
    imported_learnable(client, pid)
    project = _project(app.state.core, pid)
    models = []
    # Use the same holdout for two distinct training recipes. Nobody opens a job or model page.
    for augmentation in ("none", "standard"):
        started = client.post(f"{API}/{pid}/training", json={
            "speed": "fast", "advanced": dict(SMALL_RECIPE, augmentation=augmentation)})
        started.raise_for_status()
        mid = started.json()["id"]
        until(lambda mid=mid: store.job_entry(project, mid)["last_state"] in ("done", "failed"), 420)
        assert store.job_entry(project, mid)["last_state"] == "done"
        models.append(mid)
    assert preview_comparison(project, {"administrator": True}, models)["comparisonSplit"] == "test"

    args = dict(project_id=pid, model_id=mid, body=dict(name="점검한 모델"))
    rid, _ = start_journey(product_session, "두 번째 모델의 이름을 점검한 모델로 바꾸십시오.", [
        (PROVIDER_NAMES.get("describe_model", "describe_model"), args),
        ("final", {"text": "모델 이름을 바꾸었습니다."}),
    ], project=pid)
    card = wait(client, rid, "approval", "failed")["events"][-1]
    assert card["type"] == "approval", card
    before = store.job_entry(project, mid)
    client.get(f"{API}/{pid}/jobs/{mid}").raise_for_status()
    assert store.job_entry(project, mid) == before
    respond(client, rid, "approval", card, approve=True)
    final = wait(client, rid, "done", "failed")
    assert final["state"] == "done", final["events"][-1]
    assert store.job_entry(project, mid)["displayName"] == "점검한 모델"
