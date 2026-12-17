"""Deletion requests must be reviewable before the assistant can ask anyone to act."""
import json

import pytest

from backend.tests.test_api_v2 import create, imported, photos, relabel
from backend.tests.test_assistant_project_changes import decide
from backend.tests.test_team_assistant import session, start, wait
from backend.tests.test_team_server import login

pytest_plugins = ["backend.tests.test_team_server"]


def launch(app, client, project, tool, **parameters):
    def request(ctx):
        if any(event.get("tool") == tool for event in ctx["history"]):
            return "final", {"text": "사진 목록을 확인하십시오."}
        return tool, {"project_id": project, **parameters}

    return start(app, client, request, project=project)


def test_names_outside_the_first_page_are_local_and_part_of_the_approval(session):
    app, client = session
    pid = create(client)
    imported(client, pid, per_label=65)
    rows = photos(client, pid, limit=500)["items"]
    assert len(rows) == 130
    selected = [rows[-1], rows[0]]
    ids = [p["id"] for p in selected]
    rid = launch(app, client, pid, "delete_photos", body={"ids": ids})
    event = wait(client, rid, "approval")["events"][-1]
    assert event["recoverable"] is False and event["projectPhotoCount"] == 130
    assert event["target"]["ids"] == ids
    assert event["target"]["photoNames"] == {p["id"]: p["name"] for p in selected}
    runtime = app.state.assistant
    context = json.dumps(runtime.provider_context(runtime.tasks[rid]), ensure_ascii=False)
    assert all(p["name"] not in context for p in rows)
    decide(client, rid, False)
    assert photos(client, pid, limit=500)["items"] == rows


def test_ambiguous_or_absent_deletion_never_requests_approval(session):
    app, client = session
    pid = create(client)
    imported(client, pid, per_label=1)
    rows = photos(client, pid)["items"]
    first = rows[0]["id"]
    missing = "p_" + "4" * 32
    for params in (
        {"ids": []}, {"ids": first}, {"ids": [first, first]}, {"ids": [first, missing]},
        {"ids": [first], "photoNames": {first: "목록과 다른 이름"}},
    ):
        rid = launch(app, client, pid, "delete_photos", body=params)
        events = wait(client, rid, "approval", "failed")["events"]
        assert events[-1]["status"] == 422
        assert events[-1]["reason"] == "assistant_deletion_unavailable"
        assert not any(e["type"] == "approval" for e in events)
    assert photos(client, pid)["items"] == rows


@pytest.mark.parametrize("mine", [False, True])
def test_single_photo_requires_ownership_before_showing_an_approval(session, mine):
    app, client = session
    pid = create(client)
    uid = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    client.put(f"/api/v2/projects/{pid}/access/assignment", json={"userId": uid, "role": "labeller"}).raise_for_status()
    if mine:
        client.headers.update(login(client, "member"))
    imported(client, pid, per_label=1)
    if not mine:
        client.headers.update(login(client, "member"))
    rows = photos(client, pid)["items"]
    row, other = rows
    rid = launch(app, client, pid, "delete_photo", photo_id=row["id"])
    events = wait(client, rid, "approval", "failed")["events"]
    if mine:
        assert events[-1]["type"] == "approval"
        assert events[-1]["target"]["photoNames"] == {row["id"]: row["name"]}
        assert decide(client, rid)["state"] == "done"
        assert [item["id"] for item in photos(client, pid)["items"]] == [other["id"]]
    else:
        assert events[-1]["status"] == 403
        assert not any(e["type"] == "approval" for e in events)
        assert photos(client, pid)["items"] == rows


def test_single_photo_approval_stops_if_the_label_changed(session):
    app, client = session
    pid = create(client)
    imported(client, pid, per_label=1)
    first, other = photos(client, pid)["items"]
    rid = launch(app, client, pid, "delete_photo", photo_id=first["id"])
    event = wait(client, rid, "approval")["events"][-1]
    assert event["target"]["photoNames"] == {first["id"]: first["name"]}
    relabel(client, pid, first, other["label"]).raise_for_status()
    outcome = decide(client, rid)
    assert outcome["state"] == "failed"
    assert outcome["events"][-1]["status"] == 412
    assert {item["id"] for item in photos(client, pid)["items"]} == {first["id"], other["id"]}
