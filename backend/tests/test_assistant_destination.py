"""A changed assistant destination must not receive a draft approved for another one."""

import json
import re
import secrets
import threading

import pytest

from backend.assistant.api import CONNECTION_HEADER
from backend.assistant.provider import FakeProvider
from backend.tests.test_api_v2 import png
from backend.tests.test_assistant_local_provider import configure, no_external, stub  # noqa: F401
from backend.tests.test_team_assistant import BASE, session, start, wait  # noqa: F401

pytest_plugins = ["backend.tests.test_team_server"]


def revision(client):
    response = client.get(BASE + "/status")
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    value = response.headers[CONNECTION_HEADER]
    assert re.fullmatch("[0-9a-f]{64}", value)
    return value


def upload(client):
    result = client.post(BASE + "/uploads?purpose=import_photos", files={"files": ("확인.png", png(), "image/png")})
    assert result.status_code == 200
    return result.json()["handle"]


@pytest.mark.parametrize("change", ["provider", "endpoint", "model", "filenames", "credential"])
def test_changed_connection_cannot_receive_a_draft(session, stub, no_external, change):
    app, client = session
    url, rows = stub
    assert configure(client, url).is_success
    initial = revision(client)
    assert initial == revision(client)
    assert client.get(BASE + "/status").headers["X-Modu-Assistant-Filenames"] == "redacted"
    body = dict(message="진행 상황을 확인하십시오.", expectedConnection=initial, handles=[upload(client)])
    if change == "provider":
        assert client.put(BASE + "/settings", json={"provider": "openai"}).is_success
    elif change == "endpoint":
        assert configure(client, url + "/other").is_success
    elif change == "model":
        assert configure(client, url, "stub-notools").is_success
    elif change == "filenames":
        assert configure(client, url, allow_filenames=True).is_success
        assert client.get(BASE + "/status").headers["X-Modu-Assistant-Filenames"] == "allowed"
    else:
        assert client.put(BASE + "/settings", json=dict(
            provider="local", local_url=url, local_model="stub-tools", local_key=secrets.token_hex(16),
        )).is_success
    assert revision(client) != initial
    refused = client.post(BASE + "/runs", json=body)
    assert refused.status_code == 412 and "연결" in refused.text
    assert client.get(BASE + "/runs").json() == []
    with app.state.assistant.db() as db:
        assert db.execute("select run_id from uploads").fetchall() == [(None,)]
    assert not rows()
    # The same attachment can be sent once after the person confirms the new destination.
    app.state.assistant.provider = FakeProvider(lambda _: ("final", {"text": "설정을 확인하십시오."}))
    result = client.post(BASE + "/runs", json=dict(body, expectedConnection=revision(client)))
    assert result.status_code == 202
    wait(client, result.json()["id"], "done")


@pytest.mark.parametrize("pause", ["approval", "question", "files"])
def test_pending_run_keeps_its_destination_and_allows_a_safe_stop(session, stub, no_external, pause):
    app, client = session
    url, rows = stub
    assert configure(client, url).is_success
    initial = revision(client)
    project = client.post("/api/v2/projects", json={"name": "설정 확인"}).json()["id"]
    tool = {
        "approval": ("delete_project", {"project_id": project}),
        "question": ("ask_user", {"text": "계속하시겠습니까?"}),
        "files": ("request_files", {"purpose": "import_photos"}),
    }[pause]
    rid = start(app, client, lambda _: tool, project=project, expectedConnection=initial)
    request = wait(client, rid, pause)["events"][-1]["requestId"]
    path = f"{BASE}/runs/{rid}"
    assert client.put(BASE + "/settings", json={"provider": "openai"}).is_success
    assert revision(client) != initial
    assert client.get(path + "/events").headers[CONNECTION_HEADER] == initial
    if pause == "approval":
        name, data = "approval", dict(approve=True)
    elif pause == "question":
        name, data = "answer", dict(answer="계속하십시오.")
    else:
        name, data = "files", dict(handles=[upload(client)])
    refused = client.post(path + "/" + name, json=dict(data, requestId=request))
    assert refused.status_code == 412
    still = client.get(path + "/events").json()
    assert still["state"] == pause and still["events"][-1]["requestId"] == request
    if pause == "approval":
        assert client.post(path + "/approval", json=dict(requestId=request, approve=False)).is_success
        assert wait(client, rid, "failed")["events"][-1]["status"] == 403
    else:
        assert client.post(path + "/cancel").is_success
        wait(client, rid, "cancelled")
    assert client.get("/api/v2/projects/" + project).is_success
    assert not rows()


def test_provider_switch_while_waiting_for_a_reply_stops_before_the_next_action(session, stub, no_external):
    app, client = session
    url, rows = stub
    assert configure(client, url).is_success
    called, release = threading.Event(), threading.Event()

    class SlowReply:
        async def turn(self, context, tools, limit):
            import asyncio

            called.set()
            assert await asyncio.to_thread(release.wait, 10)
            return ("list_projects", {}), 1

    app.state.assistant.provider = SlowReply()
    result = client.post(BASE + "/runs", json=dict(message="목록을 확인하십시오.", expectedConnection=revision(client)))
    assert result.status_code == 202
    try:
        assert called.wait(5)
        assert client.put(BASE + "/settings", json={"provider": "openai"}).is_success
    finally:
        release.set()
    record = wait(client, result.json()["id"], "failed")
    assert record["events"][-1]["reason"] == "assistant_destination_changed"
    assert not [event for event in record["events"] if event["type"] == "call"]
    assert url not in json.dumps(record)
    assert not rows()


SETTINGS_REVISION = "X-Modu-Assistant-Settings-Revision"


def saved_settings(response):
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    tag = response.headers[SETTINGS_REVISION]
    assert re.fullmatch("[0-9a-f]{64}", tag)
    return {SETTINGS_REVISION: tag}


def test_old_settings_cannot_restore_filename_sharing_or_test_another_model(session, stub, no_external):
    _, client = session
    url, requests = stub
    path = BASE + "/settings"
    assert configure(client, url, allow_filenames=True).is_success
    before = client.get(path)
    old = saved_settings(before)
    assert old[SETTINGS_REVISION] != revision(client)
    latest = saved_settings(configure(client, url, "stub-notools"))
    assert latest != old
    stale = dict(before.json(), steps=19)
    assert client.put(path, headers=old, json=stale).status_code == 412
    assert client.post(path + "/test", headers=old).status_code == 412
    assert not requests()
    current = client.get(path)
    assert saved_settings(current) == latest
    assert current.json()["allow_filenames"] is False and current.json()["steps"] == 24
    assert current.json()["local_model"] == "stub-notools" and current.json()["local_tools"] is None
    updated = saved_settings(client.put(path, headers=latest, json=dict(current.json(), steps=19)))
    assert updated != latest and client.get(path).json()["steps"] == 19
    probe = client.post(path + "/test", headers=updated)
    assert probe.json()["toolCalling"] is False and requests()
    tested = saved_settings(probe)
    assert updated != tested == saved_settings(client.get(path))
    removed = saved_settings(client.delete(path + "/key?provider=local", headers=tested))
    assert removed != tested
    assert removed == saved_settings(client.get(path))
    assert client.get(path).json()["local_key_set"] is False


@pytest.mark.parametrize("provider,field", [("openai", "key"), ("local", "local_key")])
def test_previous_settings_cannot_remove_a_replaced_key(session, stub, no_external, provider, field):
    _, client = session
    url, requests = stub
    path = BASE + "/settings"
    both = dict(provider=provider, local_url=url, local_model="stub-tools")
    first, second = secrets.token_hex(17), secrets.token_hex(17)
    original = saved_settings(client.put(path, json={**both, field: first}))
    before = client.get(path)
    new = saved_settings(client.put(path, json={**both, field: second}, headers=original))
    after = client.get(path)
    assert before.json() == after.json()
    assert second not in after.text and second not in str(after.headers)
    assert original != new == saved_settings(after)
    remove = path + "/key?provider=" + provider
    for stale in [original, {SETTINGS_REVISION: ""}, {SETTINGS_REVISION: revision(client)}]:
        assert client.delete(remove, headers=stale).status_code == 412
        assert client.post(path + "/test", headers=stale).status_code == 412
        assert client.put(path, headers=stale, json=both).status_code == 412
        assert saved_settings(client.get(path)) == new
    assert not requests()
    deleted = saved_settings(client.delete(remove, headers=new))
    assert new != deleted == saved_settings(client.get(path))


def test_settings_revision_is_checked_after_waiting_for_the_address(session, stub, no_external, monkeypatch):
    from backend.assistant import api

    app, client = session
    url, requests = stub
    path = BASE + "/settings"
    assert configure(client, url, allow_filenames=True).is_success
    old = client.get(path)
    allowed = api.check_url

    async def change_during_check(address):
        with app.state.assistant.db() as db:
            db.execute("UPDATE settings SET config=json_set(config,'$.allow_filenames',json('false'))")
            db.commit()
        return await allowed(address)

    monkeypatch.setattr(api, "check_url", change_during_check)
    result = client.put(path, headers=saved_settings(old), json=dict(old.json(), steps=19))
    assert result.status_code == 412
    current = client.get(path).json()
    assert current["allow_filenames"] is False and current["steps"] == 24
    assert not requests()


@pytest.mark.parametrize("provider", ["local", "openai"])
def test_new_address_cannot_inherit_an_unconfirmed_local_key(session, stub, no_external, provider):
    _, client = session
    url, requests = stub
    path = BASE + "/settings"
    assert configure(client, url).is_success
    before = client.get(path)
    headers = saved_settings(before)
    change = dict(provider=provider, local_url=url + "/other", local_model="stub-tools")
    for extra, submitted in [({}, headers), ({"reuse_local_key": True}, {}), ({"local_key": ""}, headers)]:
        refused = client.put(path, json=dict(change, **extra), headers=submitted)
        assert refused.status_code == 422
        assert refused.json()["code"] == "assistant_local_key_confirm"
        assert saved_settings(client.get(path)) == headers
        assert client.get(path).json() == before.json()
    assert client.put(path, json=dict(change, reuse_local_key="true"), headers=headers).status_code == 422
    assert not requests()


def test_local_key_reuse_requires_the_reviewed_settings_even_after_a_provider_switch(session, stub, no_external):
    _, client = session
    url, requests = stub
    path = BASE + "/settings"
    original = saved_settings(configure(client, url))
    saved = saved_settings(client.put(path, json=dict(provider="openai"), headers=original))
    before = client.get(path).json()
    assert before["local_key_set"] and before["local_url"] is None
    moved = dict(provider="local", local_url=url + "/other", local_model="stub-tools")
    assert client.put(path, json=moved, headers=saved).status_code == 422
    confirm = dict(moved, reuse_local_key=True)
    assert client.put(path, json=confirm, headers=original).status_code == 412
    assert client.get(path).json() == before
    approved = client.put(path, json=confirm, headers=saved)
    assert "reuse_local_key" not in approved.json()
    assert saved_settings(approved) == saved_settings(client.get(path))
    after = client.get(path).json()
    assert after["local_url"] == moved["local_url"] and after["local_key_set"]
    assert "reuse_local_key" not in after
    assert not requests()


def test_same_address_replacement_or_explicit_removal_need_no_move_confirmation(session, stub, no_external):
    _, client = session
    url, requests = stub
    path = BASE + "/settings"
    headers = saved_settings(configure(client, url))
    selected = dict(provider="local", local_url=url + "/", local_model="stub-notools")
    changed_model = saved_settings(client.put(path, json=selected, headers=headers))
    assert client.get(path).json()["local_key_set"]
    moved = dict(selected, local_url=url + "/other", local_key=secrets.token_hex(18))
    replaced = saved_settings(client.put(path, json=moved, headers=changed_model))
    assert client.get(path).json()["local_url"] == moved["local_url"]
    cleared = saved_settings(client.delete(path + "/key?provider=local", headers=replaced))
    assert client.put(path, json=selected, headers=cleared).is_success
    assert client.get(path).json()["local_key_set"] is False
    assert not requests()


@pytest.mark.parametrize("field", ["local_key", "key"])
def test_invalid_keys_cannot_replace_working_assistant_settings(session, stub, no_external, field):
    _, client = session
    path = BASE + "/settings"
    url, requests = stub
    assert configure(client, url, key=secrets.token_hex(16)).is_success
    before = client.get(path)
    headers = saved_settings(before)
    for broken in [" ", " word", "word ", "word\r\n", "a\tb", "a\x00b", "word\u200b", "한글"]:
        result = client.put(path, headers=headers, json={**before.json(), field: broken, "steps": 11})
        assert result.status_code == 422 and result.json()["code"] == "assistant_key_format"
        if "word" in broken:
            assert "word" not in result.text
        assert saved_settings(client.get(path)) == headers
    assert saved_settings(client.put(path, headers=headers, json={**before.json(), field: ""})) == headers
    assert client.get(path).json() == before.json()
    assert not requests()


def test_only_admin_sees_key_sources_and_switching_fallback_invalidates_removal(session, stub, no_external, monkeypatch):
    from backend.assistant.api import KEY_ENV

    _, client = session
    path = BASE + "/settings"
    url, requests = stub
    first, shared, second = (secrets.token_hex(17) for _ in range(3))
    monkeypatch.setenv(KEY_ENV, first)
    assert configure(client, url, key=shared).is_success
    before = client.get(path)
    headers = saved_settings(before)
    states = ["stored_key_status", "environment_key_status", "local_key_status"]
    assert all(before.json()[field] == "present" for field in states)
    assert not set(states).intersection(client.get(BASE + "/status").json())
    assert all(value not in before.text for value in (first, shared))
    monkeypatch.setenv(KEY_ENV, second)
    after = client.get(path)
    assert after.json() == before.json() and second not in after.text
    assert saved_settings(after) != headers
    assert client.delete(path + "/key?provider=openai", headers=headers).status_code == 412
    removed = client.delete(path + "/key?provider=openai", headers=saved_settings(after))
    assert removed.json() == {"configured": True}
    latest = client.get(path)
    assert saved_settings(latest) == saved_settings(removed)
    assert [latest.json()[field] for field in states] == ["missing", "present", "present"]
    assert latest.json()["provider"] == "local"
    assert client.get(BASE + "/status").json()["provider"] == "local"
    assert not requests()


@pytest.mark.parametrize("source", ["stored", "environment", "local"])
def test_previous_invalid_assistant_key_is_not_sent_or_reported_ready(session, stub, no_external, source, monkeypatch):
    from backend.assistant.api import KEY_ENV

    app, client = session
    url, requests = stub
    path = BASE + "/settings"
    invalid = secrets.token_hex(16) + "\u200b"
    if source == "local":
        assert configure(client, url).is_success
        with app.state.assistant.db() as db:
            db.execute("UPDATE local_secret SET secret=?", (invalid,))
            db.commit()
    elif source == "stored":
        assert client.put(path, json={"key": secrets.token_hex(16)}).is_success
        with app.state.assistant.db() as db:
            db.execute("UPDATE settings SET secret=?", (invalid,))
            db.commit()
    else:
        monkeypatch.setenv(KEY_ENV, invalid)
    view = client.get(path)
    assert view.json()[source + "_key_status"] == "invalid"
    assert view.json()["configured"] is False and invalid[:32] not in view.text
    assert client.get(BASE + "/status").json()["configured"] is False
    probe = client.post(path + "/test", headers=saved_settings(view))
    assert probe.status_code == 502 and probe.json()["code"] == "assistant_key_format"
    assert invalid[:32] not in probe.text
    assert client.post(BASE + "/runs", json={"message": "연결을 확인하십시오."}).status_code == 503
    assert client.get(BASE + "/runs").json() == []
    assert not requests()


@pytest.mark.parametrize("provider", ["local", "openai"])
def test_invalid_local_address_cannot_replace_saved_settings_or_key(session, stub, no_external, provider):
    _, client = session
    path = BASE + "/settings"
    url, requests = stub
    assert configure(client, url).is_success
    before = client.get(path)
    revision = saved_settings(before)
    base = url.rsplit(":", 1)[0]
    for invalid in [
        base + ":0/v1", base + ":/v1", base + ":65536/v1", url + "?", url + "#",
        url + "/a\u200bb", url + "/a\x07b", url + "/a\u202eb", url + "/./nested", url + "/../nested",
    ]:
        body = dict(provider=provider, local_url=invalid, local_model="stub-tools", local_key=secrets.token_hex(16))
        refused = client.put(path, json=body, headers=revision)
        assert refused.status_code == 422 and refused.json()["code"] == "assistant_local_url"
        assert saved_settings(client.get(path)) == revision
    assert client.get(path).json() == before.json()
    assert configure(client, url + "/현장").is_success
    assert not requests()


def test_old_unusable_address_can_be_repaired_without_contacting_it(session, stub, no_external):
    app, client = session
    url, requests = stub
    path = BASE + "/settings"
    assert configure(client, url).is_success
    legacy = url + "/a\x07b"
    with app.state.assistant.db() as db:
        db.execute("UPDATE settings SET config=json_set(config,'$.local_url',?)", (legacy,))
        db.commit()
    before = client.get(path)
    headers = saved_settings(before)
    assert before.json()["configured"] is False and before.json()["local_key_set"]
    assert client.get(BASE + "/status").json()["configured"] is False
    trial = client.post(path + "/test", headers=headers)
    assert trial.status_code == 502 and trial.json()["code"] == "assistant_local_url"
    assert client.post(BASE + "/runs", json={"message": "설정을 확인하십시오."}).status_code == 503
    assert client.get(BASE + "/runs").json() == []
    other = dict(before.json(), provider="openai")
    for change in [{"local_key": secrets.token_hex(16)}, {"local_url": legacy + "x"}]:
        assert client.put(path, json={**other, **change}, headers=headers).status_code == 422
        assert saved_settings(client.get(path)) == headers
    updated = saved_settings(client.put(path, json=other, headers=headers))
    view = client.get(path).json()
    assert view["provider"] == "openai" and view["local_url"] == legacy and view["local_key_set"]
    local = dict(view, provider="local", local_url=url)
    assert client.put(path, json=local, headers=updated).json()["code"] == "assistant_local_key_confirm"
    assert not requests()
    restored = saved_settings(client.put(path, json=dict(local, reuse_local_key=True), headers=updated))
    assert client.get(path).json()["configured"] is True
    assert client.post(path + "/test", headers=restored).json()["toolCalling"] is True
    assert requests()


def test_invalid_site_certificate_does_not_discard_the_stored_model_or_key(session, stub, no_external):
    _, client = session
    path = BASE + "/settings"
    url, requests = stub
    headers = saved_settings(configure(client, url))
    before = client.get(path).json()
    for item in ["입력", "x\x00y", "x\u200by", "incomplete"]:
        pem = f"-----BEGIN CERTIFICATE-----\n{item}\n-----END CERTIFICATE-----"
        changed = dict(before, local_url=url.replace("http:", "https:"), local_ca=pem, local_key=secrets.token_hex(16))
        refused = client.put(path, json=changed, headers=headers)
        assert refused.status_code == 422
        assert refused.json()["code"] == "assistant_local_ca" and "인증서" in refused.json()["message"]
        assert pem not in refused.text
        current = client.get(path)
        assert saved_settings(current) == headers and current.json() == before
    assert not requests()
