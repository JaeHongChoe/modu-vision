"""Assistant receipts and cancellation for optional smart-label feature jobs."""

from threading import Event
import time

from fastapi import HTTPException
import pytest

from backend.api.v2 import label_drafts, smartlabel
from backend.assistant import task_preview
from backend.tests.test_api_v2 import png, wait as wait_job
from backend.tests.test_assistant_product_journeys import API, respond, start_journey
from backend.tests.test_team_assistant import session, wait  # noqa: F401

pytest_plugins = ["backend.tests.test_team_server"]


@pytest.mark.parametrize("tool", ["start_embeddings", "create_smart_proposal", "propagate_smart_prompt"])
def test_smart_writes_check_the_selected_task_and_optional_engine(monkeypatch, tool):
    monkeypatch.setattr(label_drafts, "sam_installed", lambda: False)
    with pytest.raises(HTTPException, match="불량 위치 검출"):
        task_preview.check(tool, "classification", {})
    with pytest.raises(HTTPException, match="스마트 라벨"):
        task_preview.check(tool, "detection", {})
    monkeypatch.setattr(label_drafts, "sam_installed", lambda: True)
    task_preview.check(tool, "segmentation", {})


def ask(session, project, tool, **args):
    prompt = {
        "start_embeddings": "이 프로젝트의 스마트 라벨 특징을 계산해 주십시오.",
        "cancel_embeddings": "특징 계산을 중지해 주십시오.",
        "embedding_status": "특징 계산의 진행 상태를 확인해 주십시오.",
    }[tool]
    steps = [(tool, dict(project_id=project, **args)), ("final", {"text": "작업 기록을 확인하십시오."})]
    rid, _ = start_journey(session, prompt, steps, project=project)
    return rid, wait(session[1], rid, "approval", "failed", "done")


def test_uninstalled_or_removed_engine_never_gets_a_write(session, monkeypatch):  # noqa: F811
    _, client = session
    project = client.post(API, json=dict(name="스마트 라벨 준비", task="detection")).json()["id"]
    monkeypatch.setattr(label_drafts, "sam_installed", lambda: False)
    _, refused = ask(session, project, "start_embeddings")
    assert refused["state"] == "failed" and refused["events"][-1]["reason"] == "assistant_smart_engine"
    assert all(e["type"] != "approval" for e in refused["events"])
    monkeypatch.setattr(label_drafts, "sam_installed", lambda: True)
    rid, pending = ask(session, project, "start_embeddings")
    assert pending["state"] == "approval"
    monkeypatch.setattr(label_drafts, "sam_installed", lambda: False)
    respond(client, rid, "approval", pending["events"][-1], approve=True)
    view = wait(client, rid, "failed")
    assert view["events"][-1]["reason"] == "assistant_smart_engine"
    assert all(e["type"] != "call" or not e.get("operationId", "").startswith("start_embeddings_") for e in view["events"])


@pytest.mark.parametrize("stop", ["before", "after", "cancel"])
def test_live_counts_and_stop_are_scoped_to_the_same_pending_job(session, monkeypatch, stop):  # noqa: F811
    _, client = session
    project = client.post(API, json=dict(name="특징 계산", task="detection")).json()["id"]
    base = f"{API}/{project}"
    response = client.post(base + "/imports", files=[("files", (f"{i}.png", png(dot=i))) for i in range(2)])
    assert wait_job(client, project, response.json()["id"])["state"] == "done"
    monkeypatch.setattr(label_drafts, "sam_installed", lambda: True)
    entered, release = Event(), Event()

    def infer(_):
        entered.set()
        assert release.wait(15)
        return {"ready": True}

    monkeypatch.setattr(smartlabel, "infer", infer)
    try:
        rid, pending = ask(session, project, "start_embeddings")
        card = pending["events"][-1]
        assert "사진 2장" in card["target"]["writeChange"]["lines"][0]
        respond(client, rid, "approval", card, approve=True)
        view = wait(client, rid, "done")
        assert entered.wait(5)
        receipt = next(e for e in view["events"] if e["type"] == "result" and e.get("operationId", "").startswith("start_embeddings_"))
        job = receipt["result"]
        assert "접수" in receipt["text"] and "마쳤습니다" not in receipt["text"]
        assert (job["state"], job["completed"], job["total"]) == ("running", 0, 2)
        jid = job["id"]
        path = base + "/smart-embedding-jobs/" + jid

        def finish(state):
            release.set()
            for _ in range(100):
                if client.get(path).json()["state"] == state:
                    return
                time.sleep(.02)
            pytest.fail(f"feature job did not reach {state}")

        if stop == "before":
            finish("done")
        rid, view = ask(session, project, "cancel_embeddings", jid=jid)
        if stop == "before":
            assert view["state"] == "failed" and view["events"][-1]["reason"] == "assistant_embedding_inactive"
            return
        assert view["state"] == "approval"
        card = view["events"][-1]
        assert "2장" in card["target"]["writeChange"]["lines"][0]
        # The value has the word of that line, and the number is there for the technical details alone.
        row = next(row for row in card["writeValues"]["rows"] if row["path"] == "jid")
        assert row["value"] == "특징 계산" and row["id"] == jid and row["value"] in card["target"]["writeChange"]["lines"][0]
        if stop == "after":
            finish("done")
        respond(client, rid, "approval", card, approve=True)
        if stop == "after":
            assert wait(client, rid, "failed")["events"][-1]["reason"] == "assistant_embedding_inactive"
        else:
            receipt = wait(client, rid, "done")
            assert any("중지 요청을 접수" in e["text"] for e in receipt["events"] if e["type"] == "result")
            finish("stopped")
        _, status = ask(session, project, "embedding_status", jid=jid)
        result = next(e["result"] for e in status["events"] if e["type"] == "result" and e.get("operationId", "").startswith("embedding_status_"))
        assert result == client.get(path).json()
    finally:
        release.set()
