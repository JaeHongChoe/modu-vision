"""Line key settings and revocation apply to the equipment the operator reviewed."""

import asyncio
import re

import pytest

from backend.api.v2 import line_keys
from backend.tests.test_assistant_decision_preview import pending
from backend.tests.test_assistant_product_journeys import API, respond, session, start_journey, wait

pytestmark = pytest.mark.usefixtures("opened_release")

pytest_plugins = ["backend.tests.test_team_server"]
HEADER = "X-Modu-Line-Key-Revision"
TOOL = "revoke_inference_key"


@pytest.fixture
def issued(session):
    _, client = session
    pid = client.post(API, json={"name": "라인 확인"}).json()["id"]
    path = f"{API}/{pid}/inference-keys"
    kid = client.post(path, json={"name": "측면 카메라", "monitor": True}).json()["id"]
    return {"project_id": pid, "kid": kid}, path


def current(client, path):
    row, = client.get(path).json()["items"]
    return row


@pytest.mark.parametrize("change", ["rename", "monitor", "revoke", "invalid", "other"])
def test_two_operators_review_the_same_key_before_saving_or_revoking(session, issued, change):
    _, client = session
    args, path = issued
    route = path + "/" + args["kid"]
    before = current(client, path)
    assert "key" not in before and "digest" not in before
    assert re.fullmatch("[a-f0-9]{64}", before["revision"])
    headers = {HEADER: before["revision"]}
    if change == "revoke":
        client.delete(route, headers=headers).raise_for_status()
    elif change == "invalid":
        headers = {HEADER: ""}
    elif change == "other":
        other = client.post(API, json={"name": "별도 프로젝트"}).json()["id"]
        second = f"{API}/{other}/inference-keys"
        client.post(second, json={"name": before["name"], "monitor": True}).raise_for_status()
        headers = {HEADER: current(client, second)["revision"]}
    else:
        updated = {"name": "다른 장비" if change == "rename" else before["name"], "monitor": change != "monitor"}
        client.put(route, headers=headers, json=updated).raise_for_status()
    after = current(client, path)
    assert after["revision"] != headers[HEADER]
    for reply in (client.put(route, headers=headers, json={"name": "이전 설정"}), client.delete(route, headers=headers)):
        assert reply.status_code == 412 and reply.json()["code"] == "line_key_changed"
    assert current(client, path) == after
    if not after["revoked"]:
        client.delete(route, headers={HEADER: after["revision"]}).raise_for_status()
        assert current(client, path)["revoked"] is True


def test_equipment_name_must_be_readable_on_one_line(session, issued):
    _, client = session
    args, path = issued
    route = path + "/" + args["kid"]
    before = current(client, path)
    headers = {HEADER: before["revision"]}
    for name in ("\u115f\u1160", "\u3164", "\u034f", "\u2800", "\uffa0", "\u0300", "\u200b", "\u2060",
                 "장비\n하부", "장비\t하부", "장비\u2028하부", "장비\u2029하부", "장비\u202e하부"):
        body = {"name": name, "monitor": False}
        assert client.post(path, json=body).status_code == 422
        assert client.put(route, headers=headers, json=body).status_code == 422
        assert current(client, path) == before
    body = {"name": "측면 카메라 e\u0301", "monitor": True}
    client.put(route, headers=headers, json=body).raise_for_status()
    assert current(client, path)["name"] == body["name"]


def test_legacy_blank_name_keeps_identity_and_can_be_repaired(session, issued):
    app, client = session
    args, path = issued
    kid = args["kid"]
    folder = app.state.core.state.project_dir
    old = current(client, path)
    with line_keys.connect(folder) as db:
        db.execute("update key_settings set name=? where id=?", ("\u3164", kid))
    blank = current(client, path)
    assert blank["name"] is None and blank["id"] == old["id"] and blank["monitor"] is True
    assert blank["revision"] != old["revision"]
    assert line_keys.review(folder, args["project_id"], kid)["name"] is None
    status = client.get(f"{API}/{args['project_id']}/operations-status").json()
    assert status["lineKeys"][0]["displayName"] == kid[:8]
    route = path + "/" + kid
    assert client.delete(route, headers={HEADER: old["revision"]}).status_code == 412
    body = {"name": "우측 카메라", "monitor": True}
    client.put(route, headers={HEADER: blank["revision"]}, json=body).raise_for_status()
    assert current(client, path)["name"] == body["name"]
    assert client.delete(route, headers={HEADER: blank["revision"]}).status_code == 412


def test_usage_does_not_change_the_reviewed_equipment(session, issued):
    app, client = session
    args, path = issued
    revision = current(client, path)["revision"]
    with line_keys.connect(app.state.core.state.project_dir) as db:
        line_keys.audit(db, args["kid"], args["project_id"], "200", "line")
    assert current(client, path)["useCount"] == 1
    client.delete(path + "/" + args["kid"], headers={HEADER: revision}).raise_for_status()
    assert current(client, path)["revoked"] is True


@pytest.mark.parametrize("change", ["rename", "monitor", "revoke"])
@pytest.mark.parametrize("timing", ["waiting", "dispatch"])
def test_assistant_keeps_the_original_approval_through_the_line_key_transaction(
        session, issued, monkeypatch, timing, change):
    app, client = session
    args, path = issued
    rid, provider, request = pending(session, TOOL, args)
    assert request["recoverable"] is False
    assert request["target"] == dict(args, projectName="라인 확인",
                                     lineKey=dict(name="측면 카메라", monitor=True, revoked=False))
    route = path + "/" + args["kid"]

    def concurrent():
        if change == "revoke":
            client.delete(route).raise_for_status()
        else:
            client.put(route, json=dict(name="다른 장비" if change == "rename" else "측면 카메라",
                                       monitor=change != "monitor")).raise_for_status()

    if timing == "dispatch":
        runtime = app.state.assistant
        invoke = runtime.invoke

        async def competing(run, name, params):
            if name == TOOL:
                await asyncio.to_thread(concurrent)
            return await invoke(run, name, params)

        monkeypatch.setattr(runtime, "invoke", competing)
    else:
        concurrent()
    respond(client, rid, "approval", request, approve=True)
    end = wait(client, rid, "failed", "done")["events"][-1]
    assert end["type"] == "error" and end["status"] == 412
    assert end["reason"] == "assistant_key_changed" and end["tool"] == TOOL
    assert provider.calls == [TOOL]
    assert current(client, path)["revoked"] is (change == "revoke")
    with line_keys.connect(app.state.core.state.project_dir) as db:
        assert db.execute("select count(*) from audit where key_id=? and event='revoked'",
                          (args["kid"],)).fetchone()[0] == (1 if change == "revoke" else 0)


@pytest.mark.parametrize("choice", ["revoked", "absent", "invalid", "number", "another_project"])
def test_assistant_refuses_unavailable_keys_without_a_prompt(session, issued, choice):
    _, client = session
    args, path = issued
    if choice == "revoked":
        client.delete(path + "/" + args["kid"]).raise_for_status()
    elif choice == "another_project":
        args["project_id"] = client.post(API, json={"name": "다른 장비"}).json()["id"]
    else:
        args["kid"] = {"absent": "0" * 32, "invalid": args["kid"][:8], "number": 1}[choice]
    rid, _ = start_journey(session, "지정한 라인 키를 회수하십시오.", [(TOOL, args)], project=args["project_id"])
    result = wait(client, rid, "approval", "failed")
    assert not any(row["type"] == "approval" for row in result["events"])
    assert result["events"][-1]["reason"] == "assistant_key_unavailable"
    assert current(client, path)["revoked"] is (choice == "revoked")


def test_assistant_reviews_older_keys_and_keeps_equipment_names_out_of_provider_history(session, issued):
    app, client = session
    args, path = issued
    for index in range(101):
        line_keys.issue(app.state.core.state.project_dir, args["project_id"], "test", f"추가 장비 {index}")
    assert args["kid"] not in {item["id"] for item in client.get(path).json()["items"]}

    def receipt(ctx):
        assert "측면 카메라" not in str(ctx) and "revision" not in ctx["history"][-1]["result"]
        assert ctx["history"][-1]["result"] == dict(id=args["kid"], revoked=True)
        return {"text": "키를 회수했습니다."}

    rid, provider = start_journey(session, "이 장비의 키를 회수하십시오.",
                                  [(TOOL, args), ("final", receipt)], project=args["project_id"])
    request = wait(client, rid, "approval", "failed")["events"][-1]
    assert request["target"]["lineKey"]["name"] == "측면 카메라"
    respond(client, rid, "approval", request, approve=True)
    result = wait(client, rid, "done", "failed")
    assert result["state"] == "done" and provider.calls == [TOOL, "final"]
    receipt, = [row["result"] for row in result["events"] if row["type"] == "result"
                and row["operationId"].startswith(TOOL + "_")]
    assert receipt == dict(id=args["kid"], revoked=True)
    items = client.get(path + "?offset=100").json()["items"]
    assert [key["id"] for key in items if key["revoked"]] == [args["kid"]]
