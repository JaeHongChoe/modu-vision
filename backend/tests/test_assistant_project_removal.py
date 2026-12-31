"""Approving removal must cover the separate decision ledger, including late corrections."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api.v2 import decision_records, project_removal, shown
from backend.assistant.approval_delivery import NOT_SHOWN
from backend.tests.photo_shown import look
from backend.tests.test_assistant_decision_preview import inspection_project, pending
from backend.tests.test_assistant_product_journeys import API, BASE, session, wait
from backend.tests.test_crosscheck_verdict import project_of
from backend.tests.test_team_server import ORIGIN, login

pytest_plugins = ["backend.tests.test_team_server"]


def removal(client, rid, event, approve=True):
    response = client.post(f"{BASE}/runs/{rid}/approval", json=dict(requestId=event["requestId"], approve=approve))
    response.raise_for_status()
    return response.json()


def project_path(app, pid):
    return next(Path(app.state.core.state.project_dir).glob(f"*-{pid}"))


def test_two_sessions_can_confirm_only_one_removal(session):
    app, client = session
    pid = client.post(API, json={"name": "중복 승인 확인"}).json()["id"]
    rid, provider, event = pending(session, "delete_project", dict(project_id=pid))
    url = f"{BASE}/runs/{rid}/approval"
    body = dict(requestId=event["requestId"], approve=True)
    peers = [TestClient(app, base_url=ORIGIN) for _ in range(3)]
    for peer in peers:
        peer.headers.update(login(peer, "admin"))
    unseen = peers.pop()
    try:
        # Only a login session that received the whole card may approve it.
        refused = unseen.post(url, json=body)
        assert refused.status_code == 409 and refused.json()["detail"] == NOT_SHOWN, refused.text
        for peer in peers:
            assert peer.get(f"{BASE}/runs/{rid}/events").json()["state"] == "approval"
        with ThreadPoolExecutor(2) as pool:
            replies = list(pool.map(lambda peer: peer.post(url, json=body), peers))
        assert [r.json() for r in replies if r.is_success] == [
            dict(accepted=True, removal=dict(project=pid, complete=True, secondChecks=0, undecided=0, undeliveredCorrections=0, correctionIds=[], correctionMessage=""))]
        assert sum(r.status_code in {404, 409} for r in replies) == 1
        result = wait(client, rid, "done")
        assert [e["approved"] for e in result["events"] if e["type"] == "decision"] == [True]
        assert client.get(f"{API}/{pid}").status_code == 404
        assert provider.calls == ["delete_project"]
    finally:
        for peer in [*peers, unseen]:
            peer.close()


def test_project_removal_shows_archived_runs_and_delivery_counts_before_approval(session, inspection_project):
    app, client = session
    project, path, _ = inspection_project
    pid = project["project_id"]
    client.post(path + "/archive").raise_for_status()
    with decision_records.connection(project_path(app, pid) / "v2") as db:
        db.execute("insert into mes.mail_outbox(body) values(?)", ('{"type":"backup_failed"}',))
        db.execute("insert into mes.failed_alerts values(?,?,?,?,?)",
                   (8, "backup_failed", "{}", "2026-01-01T00:00:00Z", 10))
    rid, _, event = pending(session, "delete_project", {"project_id": pid})
    assert event["target"] == dict(project_id=pid, projectName="판정 점검",
                                   projectCreatedAt=client.get(f"/api/v2/projects/{pid}").json()["createdAt"],
                                   removal=dict(photos=0, excluded=0, models=0, snapshots=0, trainingOriginals=0,
                                                inspections=1, decisions=1, pending=1, failed=1,
                                                secondChecks=0, undecided=1, undeliveredCorrections=0,
                                                correctionIds=[], correctionMessage=""))
    assert removal(client, rid, event, False) == {"accepted": True}
    assert wait(client, rid, "failed")["events"][-1]["status"] == 403
    assert client.get(path).is_success


@pytest.mark.parametrize("change", ["photo", "region", "amendment", "mail", "rename"])
@pytest.mark.parametrize("timing", ["waiting", "dispatch"])
def test_no_project_removal_after_a_concurrent_change(session, inspection_project, monkeypatch, change, timing):
    app, client = session
    target, path, revision = inspection_project
    pid = target["project_id"]
    rid, provider, event = pending(session, "delete_project", dict(project_id=pid))
    runtime = app.state.assistant
    invoke = runtime.invoke

    def concurrent():
        if change == "photo":
            client.post(path + "/photos/1/decision",
                        json=dict(decision="NG", revision=0, policyRevision=revision)).raise_for_status()
        elif change == "region":
            region = client.get(path + "/photos").json()["items"][0]["regionDecisions"][0]
            client.put(path + "/photos/1/regions/0/decision",
                       json=dict(evidenceHash=region["evidenceHash"], decision="confirm")).raise_for_status()
        elif change == "rename":
            client.patch(f"{API}/{pid}", json={"name": "다른 프로젝트 이름"}).raise_for_status()
        else:
            with decision_records.connection(project_path(app, pid) / "v2") as db:
                if change == "amendment":
                    # Correct an existing record in place. Neither its id nor the number of records changed.
                    assert db.execute("update mes.decisions set body=json_set(body,'$.fieldOpenedAt',?)",
                                      ("2026-02-02T12:00:00Z",)).rowcount == 1
                else:
                    db.execute("insert into mes.mail_outbox(body) values(?)", ('{"type":"backup_failed"}',))

    if timing == "dispatch":
        async def competing(run, name, params):
            if name == "delete_project":
                await asyncio.to_thread(concurrent)
            return await invoke(run, name, params)

        monkeypatch.setattr(runtime, "invoke", competing)
    else:
        concurrent()
    assert removal(client, rid, event) == {"accepted": True}
    end = wait(client, rid, "failed", "done")["events"][-1]
    assert end["type"] == "error" and end["status"] == 412, end
    assert end["reason"] == "assistant_removal_changed" and end["tool"] == "delete_project"
    assert provider.calls == ["delete_project"]
    assert client.get(f"{API}/{pid}").is_success
    assert len(client.get(f"{API}/{pid}/decisions").json()["items"]) == 1
    item = client.get(path + "/photos").json()["items"][0]
    if change == "photo":
        assert item["decision"] == "NG", item
    if change == "region":
        assert item["regionDecisions"][0]["decision"] == "confirm", item


def test_a_lock_that_the_server_makes_meanwhile_does_not_refuse_the_removal(session, inspection_project):
    """The first delivery of a project's notices makes its lock file whenever the service gets to it."""
    app, client = session
    pid = inspection_project[0]["project_id"]
    folder = project_path(app, pid) / "v2"
    project = project_of(app.state.core, pid)
    rid, _, event = pending(session, "delete_project", dict(project_id=pid))
    before = project_removal.preview(project).files
    for number, name in enumerate(("alert-delivery.lock", "alert-mail.lock", "inspections/new.lock")):
        (folder / name).write_bytes(b"0" * (number % 2))   # one byte on Windows
    assert project_removal.preview(project).files == before
    kept = folder / "inspections/kept.lock"
    kept.write_text("기록")
    assert project_removal.preview(project).files != before
    kept.unlink()
    assert removal(client, rid, event) == dict(accepted=True, removal=dict(project=pid, complete=True, secondChecks=0, undecided=1, undeliveredCorrections=0, correctionIds=[], correctionMessage=""))
    assert client.get(f"{API}/{pid}").status_code == 404


def test_a_photo_that_somebody_opens_meanwhile_does_not_refuse_the_removal(session, inspection_project):
    """The server notes which photo it sent to whom. That is no record of the project (``shown``)."""
    app, client = session
    target, path, _ = inspection_project
    pid = target["project_id"]
    rid, _, event = pending(session, "delete_project", dict(project_id=pid))
    look(client, path, 1)
    assert (project_path(app, pid) / "v2" / shown.FILE).is_file()
    assert removal(client, rid, event) == dict(accepted=True, removal=dict(project=pid, complete=True, secondChecks=0, undecided=1, undeliveredCorrections=0, correctionIds=[], correctionMessage=""))
    assert client.get(f"{API}/{pid}").status_code == 404


@pytest.mark.parametrize("leftover", [False, True])
def test_only_confirmed_removal_returns_a_minimal_receipt(session, inspection_project, monkeypatch, leftover):
    import shutil

    app, client = session
    pid = inspection_project[0]["project_id"]
    rid, provider, event = pending(session, "delete_project", dict(project_id=pid))
    real = shutil.rmtree
    if leftover:
        def keep_removed(path, *args, **kwargs):
            if not Path(path).name.startswith(f".deleted-{pid}-"):
                return real(path, *args, **kwargs)

        monkeypatch.setattr(shutil, "rmtree", keep_removed)
    assert removal(client, rid, event) == dict(accepted=True, removal=dict(project=pid, complete=not leftover, secondChecks=0, undecided=1, undeliveredCorrections=0, correctionIds=[], correctionMessage=""))
    assert client.get(f"{API}/{pid}").status_code == 404
    view = wait(client, rid, "done")
    assert provider.calls == ["delete_project"]
    assert ("파일이 남았습니다" if leftover else "프로젝트를 삭제했습니다") in view["events"][-1]["text"]
    assert client.post(f"{BASE}/runs/{rid}/approval",
                       json=dict(requestId=event["requestId"], approve=True)).status_code >= 400
