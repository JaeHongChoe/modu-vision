"""While a request to check a label is open, nothing outside it changes the label or the marks of its photo (S355)."""
import pytest

from backend.api.v2 import label_drafts, model_manifests, store
from backend.assistant.photo_edits import class_change_preview
from backend.tests.test_api_v2 import anomaly_engine_installed, photos, server, wait  # noqa: F401
from backend.tests.test_api_v2_prelabel import prelabel_project, submit  # noqa: F401
from backend.tests.test_label_quality import photo_bytes
from backend.tests.test_label_requests import (  # noqa: F401
    act, as_user, ask, corrections, marked, missed, one, save,
)
from backend.tests.test_team_server import login, team  # noqa: F401

OPEN = "이 사진의 이름표 확인 요청이 열려 있습니다. 요청을 먼저 결정하십시오."


def held(reply, message=OPEN):
    assert reply.status_code == 409, reply.text
    assert (reply.json()["code"], reply.json()["message"]) == ("label_request_open", message)


def truth(project, photo_id):
    return model_manifests.truth(store.read_state(project)["photos"][photo_id])


@pytest.fixture
def ordinary(missed):
    """A request on a defect that no model missed: only the open request protects its label."""
    app, client, pid, base, project, photo = missed
    other = next(p for p in photos(client, pid)["items"] if p["label"] == "NG" and p["id"] != photo["id"])
    client.post(base + "/labels", json={"name": "긁힘"}).raise_for_status()
    request, = ask(client, base, other, dict(kind="label", label="OK")).json()["items"]
    assert request["missed"] is False
    return app, client, pid, base, project, one(client, base, other["id"]), request


@pytest.mark.parametrize("who", ["admin", "member"])
@pytest.mark.parametrize("label", ["OK", "긁힘", None])
def test_a_photo_with_an_open_request_moves_nowhere(ordinary, who, label):
    _, client, pid, base, project, photo, request = ordinary
    as_user(client, who)
    before = truth(project, photo["id"])
    held(client.patch(f"{base}/photos/{photo['id']}", json=dict(label=label, revision=photo["revision"])))
    free = next(p for p in photos(client, pid)["items"] if p["label"] == "OK")
    chosen = {p["id"]: p["revision"] for p in (photo, free)}
    held(client.post(base + "/photos/move", json=dict(ids=[photo["id"]], label=label, revisions=chosen)))
    held(client.post(base + "/photos/move", json=dict(ids=list(chosen), label=label, revisions=chosen)),
         f"고른 사진 가운데 1장의 이름표 확인 요청이 열려 있습니다 ({photo['name']}). 요청을 먼저 결정하십시오.")
    # None of the photos of a refused move changed, and the request still waits.
    assert truth(project, photo["id"]) == before and one(client, base, free["id"])["label"] == "OK"
    assert client.get(base + "/label-requests").json()["items"][0]["state"] == "open"
    # The photo is free again once the request is taken back.
    as_user(client, "admin")
    client.post(f"{base}/label-requests/{request['id']}/withdraw", json={}).raise_for_status()
    client.patch(f"{base}/photos/{photo['id']}", json=dict(label=label, revision=photo["revision"])).raise_for_status()


def test_moving_many_still_names_the_missed_photos_so_that_the_others_can_go(missed):
    _, client, pid, base, _, photo = missed
    ask(client, base, photo, dict(kind="label", label="OK")).raise_for_status()
    other = next(p for p in photos(client, pid)["items"] if p["label"] == "NG" and p["id"] != photo["id"])
    chosen = {p["id"]: p["revision"] for p in (photo, other)}
    move = lambda ids: client.post(base + "/photos/move", json=dict(ids=ids, label="OK", revisions=chosen))  # noqa: E731
    refused = move(list(chosen))
    assert (refused.status_code, refused.json()["code"]) == (409, "label_confirmation_required")
    assert refused.json()["details"]["photoIds"] == [photo["id"]]
    held(move([photo["id"]]))
    move([other["id"]]).raise_for_status()


def test_the_person_who_claimed_it_answers_and_does_not_edit(ordinary):
    _, client, _, base, project, photo, request = ordinary
    as_user(client, "member")
    item = "correction/" + request["id"]
    act(client, base, item, "claim").raise_for_status()
    held(client.patch(f"{base}/photos/{photo['id']}", json=dict(label="긁힘", revision=photo["revision"])))
    act(client, base, item, "agree", note="확대해 보니 반사광입니다.").raise_for_status()
    assert store.read_state(project)["photos"][photo["id"]]["label"] == "OK"


def test_the_normal_reference_check_holds_the_photo_too(team):  # noqa: F811
    _, client = team
    as_user(client, "admin")
    with anomaly_engine_installed():
        pid = client.post("/api/v2/projects", json={"name": "정상 참조", "task": "anomaly"}).json()["id"]
    base = f"/api/v2/projects/{pid}"
    job = client.post(base + "/imports", files={"files": ("part.png", photo_bytes(80, 60))}).json()["id"]
    assert wait(client, pid, job)["state"] == "done"
    photo, = photos(client, pid)["items"]
    client.patch(f"{base}/photos/{photo['id']}",
                 json=dict(label="defect", revision=photo["revision"])).raise_for_status()
    photo = one(client, base, photo["id"])
    ask(client, base, photo, dict(kind="label", label="good")).raise_for_status()
    for label in ("good", None):
        held(client.patch(f"{base}/photos/{photo['id']}", json=dict(label=label, revision=photo["revision"])))
    # A part key is no label.
    client.patch(f"{base}/photos/{photo['id']}",
                 json=dict(groupKey="A", revision=photo["revision"])).raise_for_status()


@pytest.mark.parametrize("task", ["detection", "segmentation"])
@pytest.mark.parametrize("kind", ["no_defect", "revise"])
def test_marks_stay_as_they_are_for_everybody(team, task, kind):  # noqa: F811
    app, client = team
    _, base, project, photo_id = marked(app, client, task)
    now = one(client, base, photo_id)
    request, = ask(client, base, now, dict(kind=kind)).json()["items"]
    before = truth(project, photo_id)
    for who in ("admin", "member"):
        as_user(client, who)
        for reviewed in (True, False):
            held(save(client, base, task, photo_id, now["revision"], True, reviewed=reviewed))
            held(save(client, base, task, photo_id, now["revision"], False, reviewed=reviewed))
    act(client, base, "correction/" + request["id"], "claim").raise_for_status()
    mine = save(client, base, task, photo_id, now["revision"], True)
    if kind == "revise":   # correcting the marks is what was asked of the person who claimed it
        mine.raise_for_status()
    else:
        held(mine)
        assert truth(project, photo_id) == before
    as_user(client, "admin")
    other = save(client, base, task, photo_id, one(client, base, photo_id)["revision"], True)
    assert other.status_code == 409 and other.json()["code"] == "claimed"


def test_the_second_check_returns_no_label_under_an_open_request(ordinary):
    _, client, _, base, project, photo, _ = ordinary
    with store.transaction(project) as state:   # a label somebody confirmed on the screen
        state["photos"][photo["id"]].update(reviewedBy="admin", reviewedAt="2026-12-24T00:00:00+00:00")
    as_user(client, "admin")
    client.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    as_user(client, "member")
    item = next(i["id"] for i in client.get(base + "/review", params={"limit": 200}).json()["items"]
                if i["kind"] == "second" and i["photoId"] == photo["id"])
    act(client, base, item, "claim").raise_for_status()
    client.post(base + "/review/label-check", json={"item": item, "label": "긁힘"}).raise_for_status()
    held(act(client, base, item, "disagree", reasons=["wrong_class"]))
    assert store.read_state(project)["photos"][photo["id"]]["label"] == "NG"
    act(client, base, item, "agree", note="같은 불량입니다.").raise_for_status()


def test_an_accepted_draft_and_an_accepted_proposal_do_not_change_the_marks(team):  # noqa: F811
    app, client = team
    _, base, project, photo_id = marked(app, client, "detection")
    photo = store.read_state(project)["photos"][photo_id]
    ask(client, base, one(client, base, photo_id), dict(kind="no_defect")).raise_for_status()
    draft = label_drafts.new_draft("scratch", [120, 60, 20, 20], .9, "examples")
    label_drafts.save_drafts(project, dict(photo, id=photo_id), [draft])
    before = truth(project, photo_id)
    decide = dict(items=[dict(photoId=photo_id, revision=photo["revision"], accept=[draft["id"]])])
    answer = client.post(base + "/label-drafts/decide", json=decide).raise_for_status().json()
    assert answer == dict(photos=[], conflicts=[dict(photoId=photo_id, code="label_request_open", message=OPEN)])
    with store.transaction(project) as state:
        state["photos"][photo_id]["smartProposal"] = dict(
            id="p1", revision=photo["revision"], digest=photo["sha256"], tightBox=[120, 60, 20, 20])
    url = f"{base}/photos/{photo_id}/smart-proposal/p1"
    held(client.post(url, json=dict(action="accept", label="scratch")))
    assert truth(project, photo_id) == before
    # Throwing either away changes no label.
    client.post(url, json=dict(action="reject")).raise_for_status()
    decide["items"][0].update(accept=[], reject=[draft["id"]])
    assert client.post(base + "/label-drafts/decide", json=decide).json()["photos"][0]["rejected"] == 1


def test_a_pre_drawn_box_is_not_taken_over_under_an_open_request(prelabel_project):  # noqa: F811
    api, pid, base, project, mid, target, empty, *_ = prelabel_project
    assert wait(api, pid, submit(api, base, modelId=mid))["state"] == "done"
    job = submit(api, base, modelId=mid, budget=3, photoIds=[target["id"], empty["id"]])
    assert wait(api, pid, job)["state"] == "done"
    url = f"{base}/photos/{target['id']}/prelabel"
    seen = api.get(url).json()
    with store.transaction(project) as state:
        state["photos"][target["id"]].update(
            reviewed=True, boxes=[dict(id="seed", cls="pit", x=20, y=20, w=5, h=5)])
    now = one(api, base, target["id"])
    ask(api, base, now, dict(kind="revise")).raise_for_status()
    before = truth(project, target["id"])
    body = dict(revision=now["revision"], photoVersion=target["photoVersion"], operationId="op-1",
                action="accept", proposalId=seen["batch"]["proposals"][1]["id"])
    held(api.post(f"{url}/{job}/review", json=body))
    assert truth(project, target["id"]) == before


@pytest.mark.parametrize("tool", ["patch_photo", "bulk_move", "put_annotation"])
def test_no_card_of_the_assistant_offers_the_change(ordinary, team, tool):  # noqa: F811
    from fastapi import HTTPException
    app, client, pid, base, _, photo, _ = ordinary
    args = dict(project_id=pid, photo_id=photo["id"], body=dict(label="긁힘", revision=photo["revision"]))
    if tool == "bulk_move":
        args = dict(project_id=pid, body=dict(ids=[photo["id"]], label=None, revisions={photo["id"]: photo["revision"]}))
    elif tool == "put_annotation":
        pid, base, _, photo_id = marked(app, client, "detection")
        now = one(client, base, photo_id)
        ask(client, base, now, dict(kind="no_defect")).raise_for_status()
        args = dict(project_id=pid, photo_id=photo_id, body=dict(revision=now["revision"], reviewed=False, boxes=[]))
    user = next(u for u in app.state.accounts.users() if u["username"] == "admin")
    with pytest.raises(HTTPException) as refused:
        class_change_preview(app.state.core, user, tool, args)
    assert (refused.value.status_code, refused.value.detail) == (409, OPEN)


def test_a_renamed_class_and_a_restored_photo_still_wait_for_the_answer(ordinary):
    """Two ordinary steps outdated the request, and the photo was free again."""
    _, client, _, base, _, photo, request = ordinary
    url = f"{base}/photos/{photo['id']}"
    client.patch(base + "/labels", params={"label": "NG"}, json={"name": "찍힘"}).raise_for_status()
    now = one(client, base, photo["id"])
    assert now["label"] == "찍힘" and now["revision"] > photo["revision"]
    held(client.patch(url, json=dict(label="OK", revision=now["revision"])))
    client.post(base + "/photos/exclude", json={"ids": [photo["id"]]}).raise_for_status()
    client.post(base + "/photos/restore", json={"ids": [photo["id"]]}).raise_for_status()
    back = one(client, base, photo["id"])
    assert back["revision"] > now["revision"]
    held(client.patch(url, json=dict(label="OK", revision=back["revision"])))
    assert client.get(f"{base}/label-requests/{request['id']}").json()["state"] == "open"
    as_user(client, "member")
    item, = corrections(client, base)
    act(client, base, item["id"], "claim").raise_for_status()
    act(client, base, item["id"], "agree", note="확대해 보니 반사광입니다.").raise_for_status()
    assert one(client, base, photo["id"])["label"] == "OK"
