"""Only a verified, active job can be the subject of a stop approval."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from httpx import AsyncClient, ReadError, Response
from fastapi import HTTPException

from backend.assistant import job_preview
from backend.assistant.runtime import approval_target
from backend.tests.test_assistant_product_journeys import API, respond, session, start_journey, wait

pytest_plugins = ["backend.tests.test_team_server"]


@pytest.fixture
def reserved(session):
    _, client = session
    pid = client.post(API, json={"name": "가져오기 중지"}).json()["id"]
    base = f"{API}/{pid}"
    pending = client.post(base + "/imports/reserve", json={})
    pending.raise_for_status()
    job = pending.json()
    assert (job["state"], job["kind"]) == ("queued", "import")
    path = base + "/jobs/" + job["id"]
    try:
        yield dict(project_id=pid, job_id=job["id"]), path
    finally:
        if client.get(path).json()["state"] == "queued":
            client.post(path + "/cancel").raise_for_status()


def request_stop(session, args):
    steps = [("cancel_job", args), ("final", {"text": "작업 기록을 확인하십시오."})]
    rid, provider = start_journey(session, "이 작업을 중지해 주십시오.", steps, project=args["project_id"])
    return rid, provider, wait(session[1], rid, "approval", "failed")


@pytest.mark.parametrize("when", ["active", "stopped-while-waiting"])
def test_stop_approval_matches_the_reserved_import(session, reserved, when):
    _, client = session
    args, path = reserved
    rid, provider, view = request_stop(session, args)
    assert view["state"] == "approval"
    event = view["events"][-1]
    assert event["tool"] == "cancel_job" and event["text"] == "이 작업을 중지하시겠습니까?"
    assert event["target"] == {
        **args, "projectName": "가져오기 중지",
        "job": {"id": args["job_id"], "kind": "import", "state": "queued"},
    }
    # An import is a job like the others: the card says its kind, and the number is there for the technical details alone.
    row = next(row for row in event["writeValues"]["rows"] if row["path"] == "job_id")
    assert row["value"] == "사진 가져오기" and row["id"] == args["job_id"]
    assert client.get(path).json()["state"] == "queued"
    if when == "stopped-while-waiting":
        assert client.post(path + "/cancel").json()["state"] == "stopped"
    respond(client, rid, "approval", event, approve=True)
    end = wait(client, rid, "failed", "done")
    last = end["events"][-1]
    assert client.get(path).json()["state"] == "stopped"
    invoked = [e for e in end["events"] if e.get("operationId", "").startswith("cancel_job_")]
    if when == "active":
        assert end["state"] == "done"
        assert provider.calls == ["cancel_job", "final"]
        assert [e["type"] for e in invoked] == ["call", "result"]
        assert invoked[-1]["result"]["id"] == args["job_id"]
        assert invoked[-1]["result"]["state"] == "stopped"
    else:
        assert end["state"] == "failed" and last["status"] == 412
        assert last["reason"] == "assistant_job_changed"
        assert provider.calls == ["cancel_job"]
        assert not invoked


@pytest.mark.parametrize("case", ["stopped", "missing", "other-project"])
def test_missing_and_finished_jobs_do_not_prompt_for_approval(session, reserved, case):
    _, client = session
    args, path = reserved
    if case == "stopped":
        assert client.post(path + "/cancel").json()["state"] == "stopped"
    elif case == "other-project":
        args["project_id"] = client.post(API, json={"name": "다른 프로젝트"}).json()["id"]
    else:
        args["job_id"] = "unknown"
    _, provider, view = request_stop(session, args)
    assert view["state"] == "failed"
    assert not any(e["type"] == "approval" for e in view["events"])
    assert provider.calls == ["cancel_job"]
    last = view["events"][-1]
    assert last["status"] == 422 and last["reason"] == "assistant_job_unavailable"
    assert last["tool"] == "cancel_job"
    assert client.get(path).json()["state"] == ("stopped" if case == "stopped" else "queued")


@pytest.mark.parametrize("change", [
    {"job_id": 3}, {"job_id": "../other"}, {"job_id": "x" * 101}, {"body": {"job": {"state": "queued"}}},
], ids=["numeric", "path", "too-long", "forged-status"])
def test_stop_approval_rejects_invalid_id_and_injected_preview(change):
    with pytest.raises(HTTPException) as caught:
        approval_target("cancel_job", {"project_id": "p", "job_id": "j", **change})
    assert caught.value.status_code == 422


@pytest.mark.parametrize("issue", ["wrong-job", "malformed", "disconnected", "unavailable"])
def test_a_stop_with_an_unconfirmed_receipt_is_not_retried(session, reserved, monkeypatch, issue):
    _, client = session
    args, path = reserved
    rid, provider, view = request_stop(session, args)
    event = view["events"][-1]
    assert event["type"] == "approval"
    request = AsyncClient.request
    sent = []

    async def incomplete(self, method, url, **kwargs):
        response = await request(self, method, url, **kwargs)
        if method != "POST" or url != path + "/cancel":
            return response
        sent.append(response.json()["state"])
        if issue == "malformed":
            return Response(202, content=b"{")
        if issue == "disconnected":
            raise ReadError("reply lost")
        if issue == "unavailable":
            return Response(503)
        return Response(202, json={**response.json(), "id": "another"})

    monkeypatch.setattr(AsyncClient, "request", incomplete)
    respond(client, rid, "approval", event, approve=True)
    end = wait(client, rid, "failed", "done")
    assert end["state"] == "failed"
    assert sent == ["stopped"] and client.get(path).json()["state"] == "stopped"
    assert provider.calls == ["cancel_job"]
    result, error = end["events"][-2:]
    assert (result["type"], error["type"]) == ("result", "error")
    assert result["text"] == error["text"] == job_preview.UNKNOWN
    assert result["reason"] == error["reason"] == "assistant_job_unknown"
    assert not result.get("result")


def test_job_preview_returns_only_the_identifying_fields():
    stamp = "2026-01-03T04:05:06.999Z"
    record = dict(id="j", kind="training", state="running", projectId="p", createdAt=stamp)
    preview = read(dict(record, createdBy="담당자", error="제공하지 않을 세부 정보", epoch=4))
    assert preview == {"job": {"id": "j", "kind": "training", "state": "running", "createdAt": stamp}}
    assert read(dict(record, epoch=5), **preview) == preview
    assert read(dict(id="j", kind="prelabel", state="running")) == {
        "job": {"id": "j", "kind": "prelabel", "state": "running"},
    }


def read(record, status=200, **target):
    get = AsyncMock(return_value=Response(status, json=record))
    run = {"client": SimpleNamespace(get=get), "project": "p"}
    try:
        return asyncio.run(job_preview.preview(run, API + "/p", dict(job_id="j", **target)))
    finally:
        get.assert_awaited_once_with(API + "/p/jobs/j")


@pytest.mark.parametrize("status", [401, 403, 507])
def test_access_and_disk_warnings_are_not_missing_jobs(status):
    with pytest.raises(HTTPException) as caught:
        read({}, status)
    assert caught.value.status_code == status


@pytest.mark.parametrize("change", [
    dict(id="other"), dict(projectId="other"), dict(kind="comparison"), dict(kind="reevaluation"),
    dict(state="stopping"), dict(state="failed"), dict(state="done"), dict(createdAt="bad"),
    dict(cancel={"requested": True}), dict(cancellation={"requested": True}),
    dict(cancel={"exitConfirmed": True}), dict(cancel={"reservationReleased": True}),
], ids=["id", "project", "comparison", "reevaluation", "stopping", "failed", "done", "time",
        "requested", "requested-prelabel", "exited", "released"])
def test_conflicting_state_cannot_authorize_a_stop(change):
    record = dict(id="j", kind="training", state="running", projectId="p")
    with pytest.raises(HTTPException) as caught:
        read({**record, **change})
    assert caught.value.status_code == 422 and caught.value.detail == job_preview.UNAVAILABLE


@pytest.mark.parametrize("change", [
    dict(id="other"), dict(kind="search"), dict(projectId="other"), dict(state="running"), dict(state="done"),
    dict(state="stopped", cancel={"exitConfirmed": False}),
    dict(state="stopped", cancellation={"reservationReleased": False}),
], ids=["number", "kind", "project", "running", "completed", "worker-active", "still-reserved"])
def test_a_stop_receipt_must_match_the_job_and_confirm_the_request(change):
    job = dict(id="j", kind="training", state="running")
    receipt = {**job, "projectId": "p", "state": "stopping"}
    job_preview.check_receipt(receipt, "p", job)
    with pytest.raises(HTTPException) as caught:
        job_preview.check_receipt({**receipt, **change}, "p", job)
    assert caught.value.status_code == 422 and caught.value.detail == job_preview.UNKNOWN


@pytest.mark.parametrize("status", [401, 403, 507])
def test_a_stop_preserves_the_original_permission_or_storage_refusal(status):
    job_preview.check_error(Response(status))


@pytest.mark.parametrize("status", [404, 409, 412])
def test_a_stop_racing_with_job_completion_is_not_unconfirmed(status):
    with pytest.raises(HTTPException) as caught:
        job_preview.check_error(Response(status, json={"code": "job_finished"}))
    assert caught.value.status_code == 412 and caught.value.detail == job_preview.CHANGED
