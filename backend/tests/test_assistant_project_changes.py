"""Check the final write against the same project that was shown in the assistant approval."""
import pytest

from backend.tests.test_team_assistant import BASE, session, start, wait

pytest_plugins = ["backend.tests.test_team_server"]
API = "/api/v2/projects"


def launch(app, client, project, update):
    def provider(ctx):
        if any(item.get("tool") == "patch_project" for item in ctx["history"]):
            return "final", {"text": "프로젝트 설정을 확인하십시오."}
        return "patch_project", {"project_id": project, "body": update}
    return start(app, client, provider, project=project)


def decide(client, rid, approve=True):
    event = wait(client, rid, "approval")["events"][-1]
    client.post(f"{BASE}/runs/{rid}/approval", json={
        "requestId": event["requestId"], "approve": approve,
    }).raise_for_status()
    return wait(client, rid, "failed", "done")


@pytest.mark.parametrize("field,first,other", [
    ("name", "검사 준비", "먼저 바꾼 이름"),
    ("targetReviewShare", 0.15, 0.25),
])
def test_assistant_project_write_rechecks_approved_snapshot_inside_the_lock(
        session, monkeypatch, field, first, other):
    from backend.api.v2 import routes
    app, client = session
    project = client.post(API, json={"name": "변경 전"}).json()["id"]
    url = f"{API}/{project}"
    rid = launch(app, client, project, {field: first})
    wait(client, rid, "approval")
    original = routes._patch_project
    changed = []

    def competing(request, current, body, response):
        from fastapi import Response

        if not changed:
            changed.append(True)
            original(request, current, routes.ProjectPatchBody(**{field: other}), Response())
        return original(request, current, body, response)

    monkeypatch.setattr(routes, "_patch_project", competing)
    finished = decide(client, rid)
    assert changed
    assert client.get(url).json()[field] == other
    assert finished["state"] == "failed"
    assert finished["events"][-1]["status"] == 412


def test_project_approval_shows_only_the_requested_settings_and_honors_a_decline(session):
    app, client = session
    original = {"name": "검사 준비", "missRateTarget": 0.02, "targetReviewShare": 0.15,
                "directionEnabled": True, "normalLabel": "양품", "variant": "양불"}
    project = client.post(API, json=original).json()["id"]
    update = {"name": "  검사 완료  ", "targetReviewShare": 0.3, "normalLabel": None, "directionEnabled": False}
    rid = launch(app, client, project, update)
    event = wait(client, rid, "approval")["events"][-1]
    assert event["target"] == {
        "project_id": project, "projectName": original["name"], **update, "name": "검사 완료",
        "previousProject": {key: original[key] for key in update},
    }
    assert decide(client, rid, False)["state"] == "failed"
    after = client.get(f"{API}/{project}").json()
    assert {key: after[key] for key in original} == original


@pytest.mark.parametrize("update", [
    {"name": "   "}, {"projectName": "다른 이름"}, {"previousProject": {}},
    {"targetReviewShare": 1.1}, {"normalLabel": ["양품"]}, {"directionEnabled": "yes"}, {},
])
def test_invalid_project_changes_never_reach_approval(session, update):
    app, client = session
    project = client.post(API, json={"name": "확인 전"}).json()["id"]
    rid = launch(app, client, project, update)
    result = wait(client, rid, "approval", "failed")
    assert result["state"] == "failed" and result["events"][-1]["status"] == 422
    assert not any(item["type"] == "approval" for item in result["events"])
    assert client.get(f"{API}/{project}").json()["name"] == "확인 전"


def test_assistant_mixed_project_rejection_preserves_the_old_name(session):
    app, client = session
    project = client.post(API, json={"name": "원래 이름"}).json()["id"]
    rid = launch(app, client, project, {"name": "제안한 이름", "normalLabel": "등록되지 않은 양품"})
    response = wait(client, rid, "approval", "failed")
    finished = decide(client, rid) if response["state"] == "approval" else response
    assert finished["state"] == "failed"
    assert client.get(f"{API}/{project}").json()["name"] == "원래 이름"


def test_unapproved_cutoff_preserves_the_old_name_and_policy(session, monkeypatch):
    from backend.api.v2 import routes
    from backend.api.v2.errors import ApiV2Error

    def reject_policy(project, state, threshold):
        raise ApiV2Error(422, "looser_than_training", "더 엄격한 값을 고르십시오.")

    app, client = session
    project = client.post(API, json={"name": "변경 전", "reviewThreshold": 0.9}).json()["id"]
    monkeypatch.setattr(routes, "_refuse_looser_than_training", reject_policy)
    # AD-7: what the server refuses is not offered for approval. The run says why and names the page of the results.
    rid = launch(app, client, project, {"name": "변경 후", "reviewThreshold": 0.8})
    end = wait(client, rid, "approval", "failed")["events"][-1]
    assert (end["type"], end["reason"], end["text"], end["place"]) == (
        "error", "assistant_own_page", "더 엄격한 값을 고르십시오.", {"screen": "result"}), end
    refused = client.patch(f"{API}/{project}", json={"name": "변경 후", "reviewThreshold": 0.8})
    assert (refused.status_code, refused.json()["code"]) == (422, "looser_than_training")
    saved = client.get(f"{API}/{project}").json()
    assert saved["name"] == "변경 전" and saved["reviewThreshold"] == 0.9


@pytest.mark.parametrize("name", ["없는 이름표", "  ", "잘못된\n이름표"])
def test_missing_normal_label_is_explained_before_approval_and_preserves_the_name(session, name):
    app, client = session
    project = client.post(API, json={"name": "원래 이름"}).json()["id"]
    rid = launch(app, client, project, {"name": "제안한 이름", "normalLabel": name})
    result = wait(client, rid, "approval", "failed")
    assert result["state"] == "failed"
    assert not any(event["type"] == "approval" for event in result["events"])
    assert result["events"][-1]["reason"] == "assistant_normal_label_missing"
    assert result["events"][-1]["status"] == 422
    assert "양품 이름표" in result["events"][-1]["text"]
    assert client.get(f"{API}/{project}").json()["name"] == "원래 이름"


def test_normal_label_approval_uses_the_exact_existing_spelling(session):
    app, client = session
    project = client.post(API, json={"name": "표기 확인"}).json()["id"]
    url = f"{API}/{project}"
    client.post(url + "/labels", json={"name": "정상/Ok"}).raise_for_status()
    rid = launch(app, client, project, {"normalLabel": "  정상/ok "})
    event = wait(client, rid, "approval")["events"][-1]
    assert event["target"]["normalLabel"] == "정상/Ok"
    assert decide(client, rid)["state"] == "done"
    assert client.get(url).json()["normalLabel"] == "정상/Ok"


@pytest.mark.parametrize("update", [
    {"missRateTarget": 0.02},
    {"targetReviewShare": 0.4},
    {"normalLabel": None},
    {"reviewThreshold": 0.9},
])
def test_an_operator_cannot_be_asked_to_approve_project_management_settings(session, update):
    from backend.tests.test_team_server import login

    app, client = session
    project = client.post(API, json={"name": "변경 전", "teamDefaultRole": "team"}).json()["id"]
    client.headers.update(login(client, "member"))
    url = f"{API}/{project}"
    before = client.get(url).json()
    assert before["access"]["role"] == "team"
    rid = launch(app, client, project, {**update, "name": "변경 후"})
    result = wait(client, rid, "approval", "failed")
    assert result["state"] == "failed"
    assert not any(event["type"] == "approval" for event in result["events"])
    assert result["events"][-1]["status"] == 403
    assert "담당자" in result["events"][-1]["text"]
    assert client.get(url).json() == before


def test_an_operator_can_still_rename_a_project_after_review(session):
    from backend.tests.test_team_server import login

    app, client = session
    project = client.post(API, json={"name": "변경 전", "teamDefaultRole": "team"}).json()["id"]
    client.headers.update(login(client, "member"))
    rid = launch(app, client, project, {"name": "변경 후"})
    assert decide(client, rid)["state"] == "done"
    assert client.get(f"{API}/{project}").json()["name"] == "변경 후"


def test_no_approval_for_a_project_setting_that_cannot_be_reviewed(session):
    app, client = session
    project = client.post(API, json={"name": "검출 검사", "task": "detection"}).json()["id"]
    before = client.get(f"{API}/{project}").json()
    assert "targetReviewShare" not in before
    rid = launch(app, client, project, {"name": "변경 후", "targetReviewShare": 0.15})
    result = wait(client, rid, "approval", "failed")
    assert result["state"] == "failed"
    assert result["events"][-1]["status"] == 422
    assert "현재 프로젝트" in result["events"][-1]["text"]
    assert not any(event["type"] == "approval" for event in result["events"])
    assert client.get(f"{API}/{project}").json() == before
