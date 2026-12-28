"""학습이 막 끝난 뒤의 첫 승인은 한 번에 실행됩니다 (R170).

학습이 끝났다는 사실은 작업을 보통으로 조회할 때 저장됩니다. 도우미의 읽기는 아무것도 저장하지 않으므로 첫 카드는
저장된 기록이 아직 학습 중일 때 만들어지고, 승인한 호출이 그 기록을 스스로 마칩니다. 그것은 사람이 확인한 뒤에 바뀐
설정이 아닙니다. 이 파일의 시험은 카드와 승인 사이에 화면의 경로를 부르지 않습니다."""

import pytest

from backend.api.v2 import approval_revision, store
from backend.tests.test_api_v2 import imported, png, save_good_label
from backend.tests.test_assistant_approval_delivery import second_window
from backend.tests.test_assistant_product_journeys import API, approve, respond, result, start_journey
from backend.tests.test_crosscheck_verdict import project_of
from backend.tests.test_team_assistant import BASE, session, wait  # noqa: F401

pytest_plugins = ["backend.tests.test_team_server"]


def first_card(session, tool):  # noqa: F811
    """도우미가 학습을 마친 바로 다음의 카드. 저장된 기록은 아직 학습 중입니다."""
    app, client = session
    pid = client.post(API, json={"name": "학습 직후"}).json()["id"]
    imported(client, pid, per_label=20)
    save_good_label(client, f"{API}/{pid}", "OK").raise_for_status()
    handles, more = [], {}
    if tool == "inspect_uploaded":
        staged = client.post(BASE + "/uploads", params={"project": pid, "purpose": tool},
                             files=[("files", ("새 사진.png", png(dot=901), "image/png"))])
        staged.raise_for_status()
        handles = [staged.json()["handle"]]
        more = {"handle": handles[0]}
    rid, _ = start_journey(session, "모델을 학습한 뒤 이어서 진행하십시오.", [
        ("start_training", dict(project_id=pid, body={"speed": "fast"})),
        (tool, lambda ctx: dict(project_id=pid, model_id=result(ctx, "get_job")["modelId"], **more)),
        ("final", {"text": "결과를 확인하십시오."}),
    ], project=pid, handles=handles)
    approve(client, rid, "start_training", project_id=pid)
    view = wait(client, rid, "approval", "failed")
    card = view["events"][-1]
    assert card["type"] == "approval" and card["tool"] == tool, card
    project = project_of(app.state.core, pid)
    entry = store.job_entry(project, card["target"]["model_id"])
    # The server writes the end of the training down by itself, before the card or after it.
    assert entry["last_state"] in ("queued", "running", "done"), entry["last_state"]
    return client, pid, project, rid, card


@pytest.mark.parametrize("tool", ["inspect_uploaded", "reevaluate"])
def test_first_card_after_a_training_is_approved_once(session, tool):  # noqa: F811
    client, pid, project, rid, card = first_card(session, tool)
    respond(client, rid, "approval", card, approve=True)
    view = wait(client, rid, "done", "failed")
    assert view["state"] == "done", view["events"][-1]
    assert store.job_entry(project, card["target"]["model_id"])["last_state"] == "done"
    if tool == "inspect_uploaded":
        run, = client.get(f"{API}/{pid}/inspections").json()["items"]
        assert run["modelId"] == card["target"]["model_id"] and run["state"] == "completed"


def test_a_changed_rule_still_refuses_the_first_card(session):  # noqa: F811
    client, pid, _, rid, card = first_card(session, "inspect_uploaded")
    with second_window(client) as peer:
        peer.patch(f"{API}/{pid}", json={"missRateTarget": .01}).raise_for_status()
    respond(client, rid, "approval", card, approve=True)
    end = wait(client, rid, "done", "failed")
    assert end["state"] == "failed" and end["events"][-1]["status"] == 412, end["events"][-1]
    assert client.get(f"{API}/{pid}/inspections").json()["items"] == []


def _state(**job):
    return {"photos": {}, "activeModelId": "job_old", "missRateTarget": .02, "jobs": {
        "job_old": {"kind": "training", "last_state": "done"},
        "job_new": {"kind": "training", "manifestDigest": "a", "last_state": "running", **job}}}


@pytest.mark.parametrize("tool", ["inspect_uploaded", "inspect_folder", "start_watch", "reevaluate"])
def test_only_the_end_of_the_training_is_left_out(tool):
    with approval_revision.scope(tool, {"model_id": "job_new"}):
        card = approval_revision.revision(_state())
        assert approval_revision.revision(_state(last_state="done")) == card
        for changed in (_state(last_state="failed"), _state(last_state="stopped"), _state(last_state="stopping"),
                        _state(last_state="done", deletedAt="2026-12-24"), _state(last_state="done", manifestDigest="b"),
                        {**_state(last_state="done"), "missRateTarget": .01},
                        {**_state(last_state="done"), "activeModelId": "job_new"}):
            assert approval_revision.revision(changed) != card
        done = approval_revision.revision(_state(last_state="done"))
        assert approval_revision.revision(_state(last_state="failed")) != done


def test_stopping_a_job_still_tells_a_running_one_from_a_finished_one():
    with approval_revision.scope("cancel_job", {"job_id": "job_new"}):
        assert approval_revision.revision(_state()) != approval_revision.revision(_state(last_state="done"))
