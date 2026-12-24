"""An operator approves the exact draft, not just a picture and a revision number."""

import json

import pytest

from backend.api.v2 import ocr_family
from backend.engine import ocr_runtime
from backend.tests.test_api_v2 import installed_optional_task_engines, png, wait as wait_job  # noqa: F401
from backend.tests.test_assistant_approval_delivery import second_window, stored, submit
from backend.tests.test_assistant_product_journeys import API, start_journey
from backend.tests.test_team_assistant import BASE, session, wait  # noqa: F401

pytest_plugins = ["backend.tests.test_team_server"]

BEFORE = ["이전확정문자", "02210번"]   # no text that an id or a digest in the stored run can hold by chance
DRAFT = ["임시저장문자", " 03320 "]


@pytest.fixture
def reader(session, installed_optional_task_engines, monkeypatch):  # noqa: F811
    _, client = session
    monkeypatch.setattr(ocr_runtime, "load", lambda *args: (None, None, None))
    project = client.post(API, json={"name": "전사 확인", "task": "text_reading"}).json()["id"]
    base = f"{API}/{project}"
    upload = client.post(base + "/imports", files=[("files", ("ocr.png", png()))])
    upload.raise_for_status()
    assert wait_job(client, project, upload.json()["id"])["state"] == "done"
    photo = client.get(base + "/photos").json()["items"][0]["id"]
    saved = client.post(base + "/ocr/readers", json={
        "referencePhotoId": photo, "regions": [{"box": [0, 0, 32, 16]}, {"box": [0, 16, 32, 32]}],
    })
    saved.raise_for_status()
    model = saved.json()["modelId"]
    path = f"{base}/models/{model}/photos/{photo}/transcript"
    client.put(path, json={"texts": BEFORE, "revision": 0}).raise_for_status()
    client.post(path + "/accept", json={"revision": 1}).raise_for_status()
    client.put(path, json={"texts": DRAFT, "revision": 2}).raise_for_status()
    return path, dict(project_id=project, model_id=model, photo_id=photo)


def propose(session, reader, revision=3):
    _, client = session
    _, target = reader
    payloads = []

    def finish(ctx):
        payloads.append(ctx)
        return {"text": "전사를 확정했습니다."}

    rid, _ = start_journey(session, "첫 사진에서 현재 리더의 전사를 확정하십시오.", [
        ("accept_ocr_transcript", dict(**target, body={"revision": revision})),
        ("final", finish),
    ], project=target["project_id"])
    return rid, wait(client, rid, "approval", "failed"), payloads


def no_transcript_text(data):
    raw = json.dumps(data, ensure_ascii=False)
    for text in [*BEFORE, *DRAFT]:
        assert text not in raw


def test_only_the_complete_live_card_reveals_the_draft_and_grants_approval(session, reader):  # noqa: F811
    app, client = session
    path, target = reader
    rid, view, payloads = propose(session, reader)
    assert view["state"] == "approval"
    card = view["events"][-1]
    assert card["operationTitle"] == "문자 전사 확정"
    assert view["pendingTranscript"] == dict(
        requestId=card["requestId"], projectId=target["project_id"], modelId=target["model_id"],
        photoId=target["photo_id"], revision=3, texts=DRAFT, accepted=BEFORE,
    )
    no_transcript_text(view["events"])
    no_transcript_text(stored(app, rid))
    with second_window(client) as peer:
        empty = peer.get(f"{BASE}/runs/{rid}/events", params={"after": view["cursor"]}).json()
        assert not empty["events"] and "pendingTranscript" not in empty
        assert submit(peer, rid, card).status_code == 409
        received = peer.get(f"{BASE}/runs/{rid}/events")
        assert received.headers["cache-control"] == "no-store"
        assert received.json()["pendingTranscript"] == view["pendingTranscript"]
        submit(peer, rid, card).raise_for_status()
    history = wait(client, rid, "done", "failed")
    assert history["state"] == "done"
    assert "pendingTranscript" not in history and payloads
    no_transcript_text([history, stored(app, rid), payloads])
    assert client.get(path).json() == dict(revision=4, draft=None, accepted=DRAFT)


@pytest.mark.parametrize("when", ["before_card", "after_card", "before_dispatch", "in_transaction", "decline"])
def test_never_accept_an_unseen_draft(session, reader, monkeypatch, when):  # noqa: F811
    app, client = session
    path, target = reader
    rid, view, _ = propose(session, reader, revision=2 if when == "before_card" else 3)
    if when == "before_card":
        assert view["state"] == "failed"
        assert not any(e["type"] == "approval" for e in view["events"])
    else:
        assert view["state"] == "approval" and view["pendingTranscript"]["texts"] == DRAFT
        if when == "after_card":
            client.put(path, json={"revision": 3, "texts": ["수정문자", "0242"]}).raise_for_status()
        if when == "before_dispatch":
            invoke = app.state.assistant.invoke

            async def remove_review(run, name, args):
                if name == "accept":
                    run.pop("reviewed_transcript")
                return await invoke(run, name, args)

            monkeypatch.setattr(app.state.assistant, "invoke", remove_review)
        if when == "in_transaction":
            # Same revision, different content between the final read and the transaction.
            original = ocr_family.transcript_context

            def changed(request, *args):
                records = original(request, *args)
                if request.method == "POST":
                    records[target["model_id"]]["draft"] = ["다른문자", "0242"]
                return records

            monkeypatch.setattr(ocr_family, "transcript_context", changed)
        submit(client, rid, view["events"][-1], when != "decline").raise_for_status()
        ended = wait(client, rid, "failed", "done")
        assert "pendingTranscript" not in ended and ended["state"] == "failed"
        if when in {"before_dispatch", "in_transaction"}:
            assert ended["events"][-1]["reason"] == "assistant_transcript_changed"
    no_transcript_text(stored(app, rid))
    record = client.get(path).json()
    assert record["accepted"] == BEFORE
    assert record["draft"] == (["수정문자", "0242"] if when == "after_card" else DRAFT)
