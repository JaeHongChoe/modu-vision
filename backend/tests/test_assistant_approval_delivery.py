"""A complete approval belongs to the session that received it, including any attached files."""

from contextlib import contextmanager
import json
import sqlite3

import httpx
from fastapi import HTTPException
import pytest

from backend.assistant import approval_delivery
from backend.assistant.transcript_preview import Transcript
from backend.assistant.route_policy import APPROVAL_FIELDS
from backend.tests.test_api_v2 import imported, png, train
from backend.tests.test_assistant_product_journeys import API, respond, start_journey
from backend.tests.test_team_assistant import BASE, session, wait  # noqa: F401
from backend.tests.test_team_server import ORIGIN, login

pytest_plugins = ["backend.tests.test_team_server"]


@contextmanager
def second_window(client):
    with httpx.Client(transport=client._transport, base_url=ORIGIN) as peer:
        peer.headers.update(login(peer, "admin"))
        yield peer


def submit(client, rid, card, approve=True):
    return client.post(f"{BASE}/runs/{rid}/approval", json={"requestId": card["requestId"], "approve": approve})


@pytest.mark.parametrize("tool", sorted(APPROVAL_FIELDS))
def test_every_write_requires_fresh_delivery_of_the_complete_individual_card(tool):
    event = dict(type="approval", requestId="first", tool=tool, target={"project_id": "a"},
                 writeValues={"tool": tool, "count": 1, "rows": [{"path": "project_id", "value": "a"}]})
    # A real card of these two always names its verdict. A pass also needs its time on screen, tested elsewhere.
    if tool == "confirm_line":
        event["target"].update(verdict="NG")
    if tool == "review_inspection":
        event["target"].update(decision="NG", closureReason=None, review={"mode": "inspection"})
    run = dict(id="run", session_hash="uploader", pending_event=event)
    attachment = None
    if tool in approval_delivery.ATTACHMENTS:
        attachment = approval_delivery.Attachment(tool, ("사진.png",), None, b"reviewed")
        run["reviewed_upload"] = attachment
    transcript = None
    if tool == "accept":
        event["target"].update(model_id="m", photo_id="p", revision=1, transcriptRegions=1, replacesTranscript=False)
        transcript = Transcript("a", "m", "p", 1, ("가",), None)
        run["reviewed_transcript"] = transcript
        with pytest.raises(HTTPException):
            approval_delivery.Delivery.prepare(3, event, None)
    delivery = approval_delivery.Delivery.prepare(3, event, attachment, transcript)
    with sqlite3.connect(":memory:") as db:
        db.execute("CREATE TABLE events(run_id TEXT, seq INT, event TEXT)")
        db.execute("INSERT INTO events VALUES('run', 3, ?)", (json.dumps(event),))
        for altered in (dict(event, target={}), dict(event, writeValues=None), dict(event, requestId="other")):
            assert delivery.show(run, "uploader", altered) is None
            assert altered["writeValues"] is None
            with pytest.raises(HTTPException, match=approval_delivery.NOT_SHOWN):
                delivery.authorize(db, run, "uploader")
        private = delivery.show(run, "uploader", event)
        if transcript:
            assert private == transcript.summary(event["requestId"])
            run.pop("reviewed_transcript")
            with pytest.raises(HTTPException, match=approval_delivery.CHANGED):
                delivery.authorize(db, run, "uploader")
            run["reviewed_transcript"] = transcript
        else:
            assert bool(private) == bool(attachment)
        delivery.authorize(db, run, "uploader")
        with pytest.raises(HTTPException) as exc:
            delivery.authorize(db, run, "second")
        assert exc.value.status_code == (403 if attachment else 409)
        # A session that saw a previous card in this run has no grant for the next one.
        next_event = dict(event, requestId="next")
        run["pending_event"] = next_event
        db.execute("INSERT INTO events VALUES('run', 5, ?)", (json.dumps(next_event),))
        next_delivery = approval_delivery.Delivery.prepare(5, next_event, attachment, transcript)
        with pytest.raises(HTTPException, match=approval_delivery.NOT_SHOWN):
            next_delivery.authorize(db, run, "uploader")


def stored(app, rid):
    with app.state.assistant.db() as db:
        return [json.loads(raw) for raw, in db.execute("SELECT event FROM events WHERE run_id=? ORDER BY seq", (rid,))]


def no_attachment_names(value):
    # Existing project photographs in a separate list_photos result are not the attached files.
    text = json.dumps(value, ensure_ascii=False)
    assert "먼저.png" not in text and "다음.png" not in text
    assert "첫 묶음/" not in text and "둘째 묶음/" not in text


def ordinary(session):
    _, client = session
    project = client.post(API, json={"name": "변경 전"}).json()["id"]
    rid, _ = start_journey(session, "프로젝트 이름을 변경 후로 바꾸십시오.", [
        ("patch_project", dict(project_id=project, body={"name": "변경 후"})),
        ("final", {"text": "완료했습니다."}),
    ], project=project)
    view = wait(client, rid, "approval")
    return f"{API}/{project}", rid, view


def test_another_session_must_receive_this_whole_card_before_approving(session):  # noqa: F811
    app, client = session
    path, rid, view = ordinary(session)
    card = view["events"][-1]
    with second_window(client) as peer:
        empty = peer.get(f"{BASE}/runs/{rid}/events", params={"after": view["cursor"]}).json()
        assert not empty["events"]
        unseen = submit(peer, rid, card)
        assert unseen.status_code == 409 and "승인 내용" in unseen.text
        assert not any(e["type"] == "decision" for e in stored(app, rid))
        assert client.get(path).json()["name"] == "변경 전"
        received = wait(peer, rid, "approval")
        assert received["events"][-1] == card
        submit(peer, rid, card).raise_for_status()
    assert wait(client, rid, "done", "failed")["state"] == "done"
    assert client.get(path).json()["name"] == "변경 후"


def test_a_card_shown_before_a_restart_cannot_be_approved_after_it(session):  # noqa: F811
    """Which session received a card is kept in memory only. A restart loses it, and nothing may then count as seen."""
    from backend.assistant.runtime import Runtime

    app, client = session
    path, rid, view = ordinary(session)
    card, runtime = view["events"][-1], app.state.assistant
    assert runtime.tasks[rid]["pending_delivery"].sessions  # this session received the card
    before = runtime.tasks.pop(rid)  # what the memory loses
    try:
        assert not Runtime(runtime.core, runtime.folder).tasks  # what the start does with the stored runs
        after = client.get(f"{BASE}/runs/{rid}/events").json()
        assert after["state"] == "interrupted" and after["events"][-1]["type"] == "final"
        refused = submit(client, rid, card)
        assert refused.status_code in (404, 409), refused.text
        assert not any(e["type"] == "decision" for e in stored(app, rid))
        assert client.get(path).json()["name"] == "변경 전"
        # The same work asked again brings a new card, and that one has to be received before it is approved.
        _, again, asked = ordinary(session)
        fresh = asked["events"][-1]
        assert fresh["requestId"] != card["requestId"]
        with second_window(client) as peer:
            assert submit(peer, again, dict(fresh, requestId=card["requestId"])).status_code == 409
            assert submit(peer, again, fresh).status_code == 409
    finally:
        runtime.tasks[rid] = before


@pytest.mark.parametrize("missing", ["target", "writeValues", "row"])
def test_a_changed_stored_card_cannot_be_approved_even_from_the_original_window(session, missing):  # noqa: F811
    app, client = session
    path, rid, view = ordinary(session)
    card = view["events"][-1]
    changed = stored(app, rid)[-1]
    if missing == "row":
        changed["writeValues"]["rows"].pop()
    else:
        changed.pop(missing)
    with app.state.assistant.db() as db:
        db.execute("UPDATE events SET event=? WHERE run_id=? AND seq=?", (json.dumps(changed), rid, view["cursor"]))
        db.commit()
    reread = client.get(f"{BASE}/runs/{rid}/events")
    assert reread.status_code == 200
    assert reread.json()["events"][-1].get("writeValues") is None
    assert submit(client, rid, card).status_code == 412
    assert not any(e["type"] == "decision" for e in stored(app, rid))
    submit(client, rid, card, False).raise_for_status()
    assert wait(client, rid, "failed")["state"] == "failed"
    assert client.get(path).json()["name"] == "변경 전"


def with_files(session, tool):
    app, client = session
    project = client.post(API, json={"name": "첨부 확인"}).json()["id"]
    path = f"{API}/{project}"
    args = dict(project_id=project)
    files = [("files", ("먼저.png", png(81))), ("files", ("다음.png", png(133)))]
    if tool == "import_photos":
        files += [("relativePaths", (None, name)) for name in ("첫 묶음/먼저.png", "둘째 묶음/다음.png")]
    else:
        imported(client, project)
        args.update(model_id=train(client, project)["modelId"], bundleId="교대 전")
    upload = client.post(BASE + "/uploads", params={"project": project, "purpose": tool}, files=files)
    upload.raise_for_status()
    handle = upload.json()["handle"]
    outputs = []

    def finish(ctx):
        outputs.append(json.dumps(ctx, ensure_ascii=False))
        return {"text": "완료했습니다."}

    rid, _ = start_journey(session, "첨부한 두 사진을 처리해 주십시오.", [
        (tool, dict(args, handle=handle)), ("final", finish),
    ], project=project, handles=[handle])
    view = wait(client, rid, "approval", "failed")
    assert view["state"] == "approval"
    return path, rid, view, handle, outputs


@pytest.mark.parametrize("tool", ["import_photos", "inspect_uploaded"])
def test_only_the_upload_window_can_see_and_approve_the_list_but_another_can_decline(session, tool):  # noqa: F811
    app, client = session
    path, rid, view, _, _ = with_files(session, tool)
    card = view["events"][-1]
    names = (["첫 묶음/먼저.png", "둘째 묶음/다음.png"] if tool == "import_photos" else ["먼저.png", "다음.png"])
    assert view["pendingFiles"] == {"requestId": card["requestId"], "tool": tool, "count": 2, "names": names}
    assert ".png" not in json.dumps(card)
    no_attachment_names(view["events"])
    no_attachment_names(stored(app, rid))
    reread = client.get(f"{BASE}/runs/{rid}/events")
    assert "no-store" in reread.headers["cache-control"]
    assert reread.json()["pendingFiles"] == view["pendingFiles"]
    assert not client.get(f"{BASE}/runs/{rid}/events?after={view['cursor']}").json().get("pendingFiles")
    with second_window(client) as peer:
        other = wait(peer, rid, "approval")
        assert other["events"][-1]["requestId"] == card["requestId"]
        assert not other.get("pendingFiles")
        no_attachment_names(other)
        denied = submit(peer, rid, card)
        assert denied.status_code == 403 and "파일을 첨부한 창" in denied.text
        assert not any(e["type"] == "decision" for e in stored(app, rid))
        submit(peer, rid, card, False).raise_for_status()
    finished = wait(client, rid, "failed")
    assert not finished.get("pendingFiles")
    no_attachment_names(finished)
    no_attachment_names(stored(app, rid))
    assert not client.get(path + ("/photos" if tool == "import_photos" else "/inspections")).json()["items"]


@pytest.mark.parametrize("tool", ["import_photos", "inspect_uploaded"])
@pytest.mark.parametrize("mutation", ["none", "bytes", "rename", "add", "remove", "mime"])
def test_attachment_dispatch_requires_exact_reviewed_multipart_bytes(session, monkeypatch, tool, mutation):  # noqa: F811
    app, client = session
    path, rid, view, handle, outputs = with_files(session, tool)
    runtime = app.state.assistant
    invoke = runtime.invoke
    called = []

    async def interfere(run, name, args):
        if name == tool:
            # The final read has completed. Swap the bytes as close as possible to dispatch.
            with runtime.db() as db:
                mime, data = db.execute("SELECT mime,content FROM uploads WHERE id=?", (handle,)).fetchone()
                if mutation == "bytes":
                    data = data.replace(png(81), png(82))
                if mutation == "rename":
                    data = data.replace("먼저".encode(), "다른".encode())
                if mutation in {"add", "remove"}:
                    boundary = b"--" + mime.split("boundary=", 1)[1].encode()
                    _, first, rest = data.split(boundary, 2)
                    data = (boundary + first) * (2 if mutation == "add" else 0) + boundary + rest
                if mutation == "mime":
                    mime += "; charset=utf-8"
                db.execute("UPDATE uploads SET mime=?,content=? WHERE id=?", (mime, data, handle))
                db.commit()
            try:
                return await invoke(run, name, args)
            finally:
                called.append(bool(run.get("operation_requested")))
        return await invoke(run, name, args)

    monkeypatch.setattr(runtime, "invoke", interfere)
    respond(client, rid, "approval", view["events"][-1], approve=True)
    result = wait(client, rid, "done", "failed")
    assert called == [mutation == "none"]
    assert not result.get("pendingFiles")
    no_attachment_names(stored(app, rid))
    saved = client.get(path + ("/photos" if tool == "import_photos" else "/inspections")).json()["items"]
    if mutation == "none":
        assert result["state"] == "done" and len(saved) == (2 if tool == "import_photos" else 1)
        assert len(outputs) == 1 and ".png" not in outputs[0]
    else:
        assert result["state"] == "failed" and result["events"][-1]["status"] == 412
        assert not outputs and not saved


@pytest.mark.parametrize("read_first", [False, True])
def test_ended_login_never_records_an_approval(session, read_first):  # noqa: F811
    app, client = session
    path, rid, view = ordinary(session)
    card = view["events"][-1]
    with second_window(client) as peer:
        assert wait(peer, rid, "approval")["events"][-1] == card
        client.post("/api/session/logout").raise_for_status()
        if read_first:
            page = peer.get(f"{BASE}/runs/{rid}/events").json()
            assert page["state"] == "failed"
            assert page["events"][-1]["status"] == 401
        assert submit(peer, rid, card).status_code in (404, 409)
        assert wait(peer, rid, "failed")["events"][-1]["status"] == 401
        assert not any(event["type"] == "decision" for event in stored(app, rid))
        assert peer.get(path).json()["name"] == "변경 전"
