"""Interrupt the assistant event store before a decision, attachment or ending is committed."""

from contextlib import contextmanager
import errno
import json
import sqlite3
import time

import pytest

from backend.assistant.provider import FakeProvider
from backend.tests.test_api_v2 import png
from backend.tests.test_team_assistant import BASE, session, start, wait

pytest_plugins = ["backend.tests.test_team_server"]
API = "/api/v2/projects"


@contextmanager
def storage_failure(runtime, *kinds):
    # Fail on the event insertion rather than at the start of the route, after any upload bindings.
    database = runtime.db
    failures = []

    @contextmanager
    def faulty():
        with database() as db:
            class Connection:
                def __getattr__(self, name):
                    return getattr(db, name)

                def execute(self, sql, parameters=()):
                    if sql.strip().startswith("INSERT INTO events"):
                        kind = json.loads(parameters[-1])["type"]
                        if kind in kinds:
                            failures.append(kind)
                            exc = sqlite3.OperationalError("실제 경로를 출력하지 마십시오.")
                            exc.sqlite_errorcode = sqlite3.SQLITE_FULL
                            raise exc
                    return db.execute(sql, parameters)

            yield Connection()

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(runtime, "db", faulty)
        yield failures


def check_space(response):
    assert response.status_code == 507
    assert response.json()["code"] == "disk_nearly_full"
    assert "실제 경로" not in response.text


@pytest.mark.parametrize("field", ["message", "answer"])
def test_blank_assistant_input_does_not_start_or_continue_a_run(session, field):
    app, client = session
    runtime = app.state.assistant
    prompts = ["\u3164\u2800", "\u0301", "   ", "\u200b", "중단\x07확인"]
    if field == "message":
        runtime.provider = FakeProvider(lambda ctx: ("final", {"text": "요청을 확인했습니다."}))
        with runtime.db() as db:
            before = db.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
        for value in prompts:
            assert client.post(BASE + "/runs", json={"message": value}).status_code == 422
        with runtime.db() as db:
            assert db.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == before
        return

    def ask(ctx):
        if any("answer" in entry for entry in ctx["history"]):
            return "final", {"text": "답변을 받았습니다."}
        return "ask_user", {"text": "계속 진행하시겠습니까?"}

    rid = start(app, client, ask)
    pending = wait(client, rid, "question")
    request_id = pending["events"][-1]["requestId"]
    url = f"{BASE}/runs/{rid}/answer"
    for value in prompts:
        response = client.post(url, json={"requestId": request_id, "answer": value})
        assert response.status_code == 422
        assert not runtime.tasks[rid]["wait"].done()
        assert client.get(f"{BASE}/runs/{rid}/events").json() == pending
    answer = "🟡 변경하지 말고\n조회만 하십시오."
    assert client.post(url, json={"requestId": request_id, "answer": answer}).is_success
    events = wait(client, rid, "done")["events"]
    assert [event["answer"] for event in events if event["type"] == "answer"] == [answer]


def test_answer_is_not_delivered_until_recorded(session):
    app, client = session
    runtime = app.state.assistant

    def ask(ctx):
        if any("answer" in entry for entry in ctx["history"]):
            return "final", {"text": "답변을 받았습니다."}
        return "ask_user", {"text": "계속 진행하시겠습니까?"}

    rid = start(app, client, ask)
    question = wait(client, rid, "question")
    body = {"requestId": question["events"][-1]["requestId"], "answer": "계속하십시오."}
    url = f"{BASE}/runs/{rid}/answer"
    with storage_failure(runtime, "answer") as failures:
        check_space(client.post(url, json=body))
        assert failures == ["answer"]
    assert not runtime.tasks[rid]["wait"].done()
    assert client.get(f"{BASE}/runs/{rid}/events").json() == question
    client.post(url, json=body).raise_for_status()
    finished = wait(client, rid, "done")
    assert [e["type"] for e in finished["events"]].count("answer") == 1


@pytest.mark.parametrize("approve", [True, False])
def test_unrecorded_decision_cannot_grant_or_resume(session, approve):
    app, client = session
    runtime = app.state.assistant
    project = client.post(API, json={"name": "변경 전"}).json()["id"]

    def change(ctx):
        if any(row.get("tool") == "patch_project" for row in ctx["history"]):
            return "final", {"text": "변경했습니다."}
        return "patch_project", {"project_id": project, "body": {"name": "변경 후"}}

    rid = start(app, client, change, project=project)
    pending = wait(client, rid, "approval")
    url = f"{BASE}/runs/{rid}/approval"
    decision = {"requestId": pending["events"][-1]["requestId"], "approve": approve}
    with storage_failure(runtime, "decision") as failures:
        check_space(client.post(url, json=decision))
        assert failures == ["decision"]
    assert not runtime.tasks[rid].get("grant") and not runtime.tasks[rid]["wait"].done()
    assert client.get(f"{BASE}/runs/{rid}/events").json() == pending
    assert client.get(f"{API}/{project}").json()["name"] == "변경 전"
    client.post(url, json=decision).raise_for_status()
    final = wait(client, rid, "done" if approve else "failed")
    assert [e["approved"] for e in final["events"] if e["type"] == "decision"] == [approve]
    assert client.get(f"{API}/{project}").json()["name"] == ("변경 후" if approve else "변경 전")


@pytest.mark.parametrize("when", ["plan", "attached"])
def test_unrecorded_event_does_not_consume_an_upload(session, when):
    app, client = session
    runtime = app.state.assistant

    def attach(ctx):
        if ctx["handles"]:
            return "final", {"text": "파일을 받았습니다."}
        return "request_files", {"purpose": "import_photos"}

    runtime.provider = FakeProvider(attach)
    handle = client.post(BASE + "/uploads?purpose=import_photos",
                         files={"files": ("photo.png", png())}).json()["handle"]
    body = {"handles": [handle]}
    url = BASE + "/runs"
    if when == "plan":
        body["message"] = "첨부 파일을 확인하십시오."
    else:
        rid = start(app, client, attach)
        event = wait(client, rid, "files")["events"][-1]
        url += f"/{rid}/files"
        body["requestId"] = event["requestId"]
    with storage_failure(runtime, when) as failures:
        check_space(client.post(url, json=body))
        assert failures == [when]
    with runtime.db() as db:
        assert db.execute("SELECT run_id FROM uploads WHERE id=?", (handle,)).fetchone() == (None,)
    if when == "plan":
        assert not runtime.tasks
    else:
        assert not runtime.tasks[rid]["wait"].done()
        assert not runtime.tasks[rid]["handles"]
    retry = client.post(url, json=body)
    retry.raise_for_status()
    view = wait(client, retry.json()["id"] if when == "plan" else rid, "done")
    assert [e["type"] for e in view["events"]].count(when) == 1


def test_missing_final_event_never_looks_running_and_does_not_replay(session):
    app, client = session
    runtime = app.state.assistant
    calls = []

    def respond(ctx):
        calls.append(True)
        return "final", {"text": "요청을 확인했습니다."}

    with storage_failure(runtime, "final", "error") as failures:
        rid = start(app, client, respond)
        until = time.monotonic() + 5
        while rid in runtime.tasks and time.monotonic() < until:
            time.sleep(0.01)
        assert rid not in runtime.tasks and "final" in failures
        current = client.get(f"{BASE}/runs/{rid}/events")
        check_space(current)
        assert failures[-1] == "error"
        check_space(client.get(BASE + "/runs"))
        assert calls == [True]
    # Another request after space is available must not cause the original action to run twice.
    events = client.get(f"{BASE}/runs/{rid}/events").json()
    assert events["state"] == "failed"
    assert events["events"][-1]["reason"] == "disk_nearly_full"
    assert events["events"][-1]["status"] == 507
    assert "실제 경로" not in str(events)
    assert client.get(f"{BASE}/runs/{rid}/events?after={events['cursor']}").json()["events"] == []
    assert client.get(BASE + "/runs").json()[0]["state"] == "failed"
    other = start(app, client, lambda ctx: ("final", {"text": "다른 요청을 확인했습니다."}))
    wait(client, other, "done")
    with runtime.db() as db:
        assert db.execute("SELECT state FROM runs WHERE id=?", (rid,)).fetchone() == ("failed",)
        assert db.execute("SELECT count(*) FROM events WHERE run_id=? AND json_extract(event,'$.type')='error'",
                          (rid,)).fetchone() == (1,)
    assert calls == [True]


@pytest.mark.parametrize("path", ["/runs", "/settings", "/usage"])
def test_assistant_store_no_space_is_a_507_on_reads(session, monkeypatch, path):
    app, client = session

    def full():
        raise OSError(errno.ENOSPC, "실제 경로를 출력하지 마십시오.")

    monkeypatch.setattr(app.state.assistant, "db", full)
    check_space(client.get(BASE + path))
