"""A missed defect becomes good only when a different person confirms the request. Everything before that is refused."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.api.v2 import approval_revision, label_requests, model_manifests, review_claims, routes, store, training_options
from backend.assistant.photo_edits import class_change_preview
from backend.assistant.write_preview import preview as write_preview
from backend.tests.test_api_v2 import create, imported, move_photos, photos, png, server, wait  # noqa: F401
from backend.tests.test_crosscheck_verdict import goodbad, project_of
from backend.tests.model_fixture import write_model
from backend.tests.test_label_quality import photo_bytes
from backend.tests.test_team_server import PASSWORD, login, team  # noqa: F401

REASON = "원본을 확대하여 반사광임을 확인했습니다."


def act(client, base, item, action, **extra):
    return client.post(base + "/review/actions", json=dict(item=item, action=action, **extra))


def as_user(client, name):
    client.headers.update(login(client, name))


def ask(client, base, photo, proposal, reason=REASON):
    return client.post(base + "/label-requests", json=dict(
        photos=[dict(photoId=photo["id"], revision=photo["revision"])], proposal=proposal, reason=reason))


def corrections(client, base):
    return [i for i in client.get(base + "/review").json()["items"] if i["kind"] == "correction"]


def one(client, base, photo_id):
    return next(p for p in client.get(base + "/photos", params={"limit": 200}).json()["items"] if p["id"] == photo_id)


def give_role(app, client, base, role, name="member"):
    user = next(u["id"] for u in app.state.accounts.users() if u["username"] == name)
    client.put(base + "/access/assignment", json={"userId": user, "role": role}).raise_for_status()


def record_miss(project, photo_id, *, prediction="OK", truth="NG"):
    with store.transaction(project) as state:
        state["jobs"]["model"]["frozenResults"] = dict(
            modelId="model", split="test", total=1, correct=0,
            mistakes=[dict(photo=dict(id=photo_id), photoId=photo_id, truth=truth, prediction=prediction)])


@pytest.fixture
def missed(team):
    """A team classification project in which the model passed one defective photo."""
    app, client = team
    as_user(client, "admin")
    pid, base, project = goodbad(app.state.core, client, "확인 요청")
    imported(client, pid, per_label=4)
    give_role(app, client, base, "labeller")
    photo = next(p for p in photos(client, pid)["items"] if p["label"] == "NG")
    record_miss(project, photo["id"])
    return app, client, pid, base, project, photo


def test_the_person_who_asks_cannot_confirm_and_a_second_person_can(missed):
    _, client, _, base, project, photo = missed
    made = ask(client, base, photo, dict(kind="label", label="OK"))
    assert made.status_code == 201, made.text
    request, = made.json()["items"]
    assert request["state"] == "open" and request["missed"] and request["evaluatedLabel"] == "NG"
    assert request["original"]["label"] == "NG" and request["requestedBy"] == "admin" and request["mine"]
    # Asking changes neither the label nor its revision: evaluations keep the original label.
    assert {k: one(client, base, photo["id"])[k] for k in ("label", "revision")} == {
        k: photo[k] for k in ("label", "revision")}

    item = "correction/" + request["id"]
    assert not corrections(client, base)
    for action in ("claim", "agree", "disagree"):
        refused = act(client, base, item, action, note="혼자 확정")
        assert refused.status_code == 404, (action, refused.text)
    assert one(client, base, photo["id"])["label"] == "NG"

    as_user(client, "member")
    queued, = corrections(client, base)
    assert queued["id"] == item and queued["flaggedBy"] == "admin" and queued["reason"] == REASON
    assert queued["correction"]["original"]["label"] == "NG" and queued["correction"]["proposal"]["label"] == "OK"
    assert queued["correction"]["missed"] is True
    unclaimed = act(client, base, item, "agree")
    assert unclaimed.status_code == 409 and one(client, base, photo["id"])["label"] == "NG"
    act(client, base, item, "claim").raise_for_status()
    act(client, base, item, "agree", note="확대해 보니 반사광입니다.").raise_for_status()

    changed = store.read_state(project)["photos"][photo["id"]]
    assert changed["label"] == "OK" and changed["reviewedBy"] == "member"
    event, = changed["labelCorrections"]
    assert event["previous"] == "NG" and event["label"] == "OK" and event["reason"] == REASON
    assert (event["requestedBy"], event["confirmedBy"], event["requestId"]) == ("admin", "member", request["id"])
    listed, = client.get(base + "/label-requests").json()["items"]
    assert listed["state"] == "confirmed" and listed["decidedBy"] == "member"
    kept = client.get(f"{base}/label-requests/{request['id']}").json()["originalRecord"]
    assert kept["label"] == "NG" and kept["split"] == store.read_state(project)["photos"][photo["id"]]["split"]
    assert "labelRequests" not in changed and not store.read_state(project)["labelRequests"]


def test_status_of_one_photo_offers_the_proposals_and_the_latest_request(missed):
    _, client, pid, base, _, photo = missed
    url = base + "/label-requests/photo/" + photo["id"]
    before = client.get(url).json()
    assert before["current"]["label"] == "NG" and before["missed"] and not before["unconfirmed"]
    assert before["proposals"] == [dict(kind="label", label="OK")] and before["request"] is None
    request, = ask(client, base, photo, before["proposals"][0]).json()["items"]
    assert client.get(url).json()["request"] == request | dict(canWithdraw=True)
    client.post(f"{base}/label-requests/{request['id']}/withdraw", json={}).raise_for_status()
    assert client.get(url).json()["request"]["state"] == "withdrawn"
    good = next(p for p in photos(client, pid)["items"] if p["label"] == "OK")
    client.patch(f"{base}/photos/{good['id']}", json=dict(label=None, revision=good["revision"])).raise_for_status()
    assert client.get(base + "/label-requests/photo/" + good["id"]).json()["unconfirmed"]


def test_only_a_claiming_colleague_edits_a_photo_under_confirmation(missed):
    _, client, _, base, _, photo = missed
    request, = ask(client, base, photo, dict(kind="label", label="OK")).json()["items"]
    as_user(client, "member")
    act(client, base, "correction/" + request["id"], "claim").raise_for_status()
    as_user(client, "admin")
    blocked = client.patch(f"{base}/photos/{photo['id']}", json=dict(label=None, revision=photo["revision"]))
    assert blocked.status_code == 409 and blocked.json()["code"] == "claimed"


@pytest.mark.parametrize("first,second", [("admin", "admin"), ("admin", " admin "), ("", "member"), ("  ", "member"),
                                          (None, "member"), ("admin", ""), ("admin", None)])
def test_only_two_different_named_people_make_a_confirmation(first, second):
    """The settlement's reading of two people holds for a label request too."""
    assert not review_claims.may_confirm(first, second)
    assert review_claims.may_confirm("admin", "member")


def test_a_renamed_label_is_named_as_a_label_when_an_approval_no_longer_fits(missed):
    """A rename is also recorded in ``labelRenames``: the refusal names labels, not an unknown project setting."""
    _, client, _, base, project, _ = missed
    seen = approval_revision.revision(store.read_state(project))
    client.patch(base + "/labels", params={"label": "NG"}, json={"name": "긁힘"}).raise_for_status()
    state = store.read_state(project)
    assert state["labelRenames"] == [["NG", "긁힘"]]
    names = approval_revision.changed(seen, approval_revision.revision(state))
    assert "이름표" in names and "그 밖의 프로젝트 설정" not in names


def test_keeping_the_original_needs_a_note_and_changes_nothing(missed):
    _, client, _, base, _, photo = missed
    request, = ask(client, base, photo, dict(kind="label", label="OK")).json()["items"]
    item = "correction/" + request["id"]
    as_user(client, "member")
    act(client, base, item, "claim").raise_for_status()
    refused = act(client, base, item, "disagree", note=" ")
    assert refused.status_code == 422 and refused.json()["code"] == "correction_reason_required"
    act(client, base, item, "disagree", note="긁힘이 보입니다.").raise_for_status()
    now = one(client, base, photo["id"])
    assert (now["label"], now["revision"]) == ("NG", photo["revision"])
    listed, = client.get(base + "/label-requests", params={"state": "decided"}).json()["items"]
    assert (listed["state"], listed["note"], listed["decidedBy"]) == ("kept", "긁힘이 보입니다.", "member")
    assert client.get(base + "/label-requests", params={"state": "open"}).json()["total"] == 0


def test_single_user_request_stays_open(server):
    app, api = server
    pid, base, project = goodbad(app, api, "혼자 쓰는 설치")
    imported(api, pid, per_label=4, offset=300)
    photo = next(p for p in photos(api, pid)["items"] if p["label"] == "NG")
    record_miss(project, photo["id"])
    request, = ask(api, base, photo, dict(kind="label", label="OK")).json()["items"]
    for action in ("claim", "agree", "resolve", "takeover"):
        assert not act(api, base, "correction/" + request["id"], action).is_success
    assert not corrections(api, base)
    page = api.get(base + "/label-requests").json()
    assert page["totals"] == dict(open=1, confirmed=0, kept=0, withdrawn=0, outdated=0)
    assert one(api, base, photo["id"])["label"] == "NG"


@pytest.mark.parametrize("path", ["patch", "patch_with_reason", "bulk", "cleared_first"])
def test_direct_change_of_a_missed_defect_is_refused(server, path):
    app, api = server
    pid, base, project = goodbad(app, api, "직접 변경 " + path)
    imported(api, pid, per_label=4, offset=400)
    photo = next(p for p in photos(api, pid)["items"] if p["label"] == "NG")
    record_miss(project, photo["id"])
    url = f"{base}/photos/{photo['id']}"
    before = "NG"
    if path == "bulk":
        reply = move_photos(api, pid, [photo["id"]], "OK")
    elif path == "cleared_first":
        api.patch(url, json=dict(label=None, revision=photo["revision"])).raise_for_status()
        before = None
        reply = api.patch(url, json=dict(label="OK", revision=photo["revision"] + 1, reason=REASON))
    else:
        reply = api.patch(url, json=dict(label="OK", revision=photo["revision"],
                                         **({"reason": REASON} if path == "patch_with_reason" else {})))
    assert reply.status_code == 409 and reply.json()["code"] == "label_confirmation_required", reply.text
    assert reply.json()["details"] == {"photoIds": [photo["id"]]}
    assert store.read_state(project)["photos"][photo["id"]]["label"] == before
    if before is None:
        # The way out of a cleared label is the same request, and it still says what the evaluation counted.
        request, = ask(api, base, dict(photo, revision=photo["revision"] + 1), dict(kind="label", label="OK")).json()["items"]
        assert request["missed"] and request["original"]["label"] is None and request["evaluatedLabel"] == "NG"


def test_a_renamed_defect_label_retires_the_former_good_name(server):
    app, api = server
    pid, base, project = goodbad(app, api, "옛 양품 이름")
    imported(api, pid, per_label=4, offset=500)
    api.patch(base + "/labels", params={"label": "OK"}, json={"name": "양품"}).raise_for_status()
    refused = api.patch(base + "/labels", params={"label": "NG"}, json={"name": "OK"})
    assert refused.status_code == 409 and refused.json()["code"] == "label_name_used"
    assert {p["label"] for p in store.read_state(project)["photos"].values()} == {"양품", "NG"}


def test_other_labels_still_change_directly(missed):
    _, client, pid, base, _, photo = missed
    good = next(p for p in photos(client, pid)["items"] if p["label"] == "OK")
    client.patch(f"{base}/photos/{good['id']}", json=dict(label="NG", revision=good["revision"])).raise_for_status()
    other = next(p for p in photos(client, pid)["items"] if p["label"] == "NG" and p["id"] != photo["id"]
                 and p["id"] != good["id"])
    client.patch(f"{base}/photos/{other['id']}", json=dict(label="OK", revision=other["revision"])).raise_for_status()


def test_request_refusals(missed):
    app, client, pid, base, _, photo = missed
    good = next(p for p in photos(client, pid)["items"] if p["label"] == "OK")
    for reason in ("", " 가 "):
        short = ask(client, base, photo, dict(kind="label", label="OK"), reason)
        assert short.status_code == 422 and short.json()["code"] == "correction_reason_required"
    for proposal, code in [(dict(kind="label", label="NG"), "proposal_unchanged"), (dict(kind="no_defect"), "invalid_proposal"),
                           (dict(kind="label", label="없음"), "label_missing"), (dict(kind="label"), "invalid_proposal")]:
        assert ask(client, base, photo, proposal).json()["code"] == code, proposal
    assert ask(client, base, dict(photo, revision=photo["revision"] + 1),
               dict(kind="label", label="OK")).json()["code"] == "revision_conflict"
    ask(client, base, photo, dict(kind="label", label="OK")).raise_for_status()
    assert ask(client, base, photo, dict(kind="label", label="OK")).json()["code"] == "label_request_open"
    # One refused photo refuses the whole set.
    both = client.post(base + "/label-requests", json=dict(
        photos=[dict(photoId=p["id"], revision=p["revision"]) for p in (good, photo)],
        proposal=dict(kind="label", label="NG"), reason=REASON))
    assert not both.is_success and client.get(base + "/label-requests").json()["total"] == 1
    # An inspector may ask but neither sees nor confirms label work; a viewer may only read.
    give_role(app, client, base, "inspector")
    as_user(client, "member")
    asked = ask(client, base, good, dict(kind="label", label="NG"))
    assert asked.status_code == 201, asked.text
    assert not corrections(client, base)
    as_user(client, "admin")
    give_role(app, client, base, "viewer")
    as_user(client, "member")
    assert ask(client, base, good, dict(kind="label", label="NG")).status_code == 403
    assert client.get(base + "/label-requests").json()["total"] == 2


def moved_on(project, photo_id):
    """The label changed under an open request, as servers before 2026-12-24 allowed: only the revision tells."""
    with store.transaction(project) as state:
        photo = state["photos"][photo_id]
        photo["revision"] = photo.get("revision", 0) + 1


def test_an_edit_after_the_request_makes_it_outdated(missed):
    _, client, _, base, project, photo = missed
    request, = ask(client, base, photo, dict(kind="label", label="OK")).json()["items"]
    item = "correction/" + request["id"]
    url = f"{base}/photos/{photo['id']}"
    client.post(base + "/labels", json={"name": "긁힘"}).raise_for_status()
    refused = client.patch(url, json=dict(label="긁힘", revision=photo["revision"]))
    assert refused.status_code == 409 and refused.json()["code"] == "label_request_open"
    moved_on(project, photo["id"])
    as_user(client, "member")
    assert not corrections(client, base)
    assert act(client, base, item, "claim").status_code == 404
    page = client.get(base + "/label-requests").json()
    assert page["items"][0]["state"] == "outdated" and page["totals"]["open"] == 0
    # A new request replaces it, and the old one stays in the record.
    again = ask(client, base, one(client, base, photo["id"]), dict(kind="label", label="OK"))
    assert again.status_code == 201, again.text
    states = [r["state"] for r in client.get(base + "/label-requests").json()["items"]]
    assert sorted(states) == ["open", "outdated"]


def test_only_the_asker_or_a_manager_withdraws(missed):
    app, client, _, base, _, photo = missed
    app.state.accounts.create_user("third", PASSWORD)
    as_user(client, "admin")
    give_role(app, client, base, "labeller", "third")
    as_user(client, "member")
    request, = ask(client, base, photo, dict(kind="label", label="OK")).json()["items"]
    url = f"{base}/label-requests/{request['id']}/withdraw"
    as_user(client, "third")
    assert client.post(url, json={}).status_code == 403
    assert len(corrections(client, base)) == 1
    as_user(client, "member")
    assert client.post(url, json={"note": "다시 확인하겠습니다."}).json()["state"] == "withdrawn"
    assert client.post(url, json={}).status_code == 404
    as_user(client, "admin")
    assert not corrections(client, base)


# ---------------------------------------------------------------- boxes, masks, normal reference

def marked(app, client, task):
    """One reviewed defective photo in a detection or segmentation project, saved by the admin."""
    as_user(client, "admin")
    pid = client.post("/api/v2/projects", json={"name": "표시 " + task, "task": task}).json()["id"]
    base = f"/api/v2/projects/{pid}"
    client.post(base + "/labels", json={"name": "scratch"}).raise_for_status()
    job = client.post(base + "/imports", files={"files": ("part.png", photo_bytes(200, 100))})
    if job.status_code == 202:
        assert wait(client, pid, job.json()["id"])["state"] == "done"
    give_role(app, client, base, "labeller")
    photo, = client.get(base + "/photos").json()["items"]
    save(client, base, task, photo["id"], 0, True)
    project = project_of(app.state.core, pid)
    with store.transaction(project) as state:
        store.add_job(state, "model", "training", last_state="done")
        row = dict(photoId=photo["id"], name="part.png")
        state["jobs"]["model"]["frozenResults"] = dict(
            mistakes=[dict(row, missed=[dict(x=10, y=10, w=40, h=20)], false=[])]) if task == "detection" else dict(
            photos=[dict(row, defective=True, verdictAtThreshold="OK", verdict="REVIEW")])
    return pid, base, project, photo["id"]


def save(client, base, task, photo_id, revision, defect, reviewed=True):
    if task == "detection":
        boxes = [dict(id="a", cls="scratch", x=10, y=10, w=40, h=20)] if defect else []
        reply = client.put(f"{base}/photos/{photo_id}/annotation",
                           json=dict(revision=revision, reviewed=reviewed, boxes=boxes))
    else:
        strokes = [dict(kind="polygon", cls="scratch", points=[[10, 10], [50, 10], [50, 40]])] if defect else []
        reply = client.put(f"{base}/photos/{photo_id}/mask",
                           json=dict(revision=revision, reviewed=reviewed, strokes=strokes, base="empty"))
    return reply


def marks(project, photo_id):
    photo = store.read_state(project)["photos"][photo_id]
    return bool(photo.get("boxes") or photo.get("defectPixels")), photo["reviewed"], photo["revision"]


@pytest.mark.parametrize("task", ["detection", "segmentation"])
def test_missed_marks_are_cleared_only_by_a_second_person(team, task):
    app, client = team
    pid, base, project, photo_id = marked(app, client, task)
    revision = one(client, base, photo_id)["revision"]
    refused = save(client, base, task, photo_id, revision, False)
    assert refused.status_code == 409 and refused.json()["code"] == "label_confirmation_required", refused.text
    assert marks(project, photo_id) == (True, True, revision)
    # Clearing the marks without confirming is ordinary editing; confirming the empty photo is the refused step.
    save(client, base, task, photo_id, revision, False, reviewed=False).raise_for_status()
    assert save(client, base, task, photo_id, revision + 1, False).json()["code"] == "label_confirmation_required"
    save(client, base, task, photo_id, revision + 1, True).raise_for_status()

    request, = ask(client, base, one(client, base, photo_id), dict(kind="no_defect")).json()["items"]
    assert request["original"]["classes"].keys() == {"scratch"}
    item = "correction/" + request["id"]
    as_user(client, "member")
    act(client, base, item, "claim").raise_for_status()
    act(client, base, item, "agree", note="반사광입니다.").raise_for_status()
    assert marks(project, photo_id) == (False, True, revision + 3)
    original = client.get(f"{base}/label-requests/{request['id']}").json()["originalRecord"]
    assert original["boxes"][0]["x"] == 10 if task == "detection" else original["defectPixels"]["scratch"] > 0
    if task == "segmentation":
        mask = client.get(f"{base}/photos/{photo_id}/mask")
        assert mask.status_code == 200 and mask.headers["content-type"] == "image/png"


def test_marks_to_correct_are_finished_by_the_second_person(team):
    app, client = team
    _, base, project, photo_id = marked(app, client, "detection")
    request, = ask(client, base, one(client, base, photo_id), dict(kind="revise")).json()["items"]
    item = "correction/" + request["id"]
    as_user(client, "member")
    act(client, base, item, "claim").raise_for_status()
    early = act(client, base, item, "agree")
    assert early.status_code == 409 and early.json()["code"] == "label_request_unchanged"
    revision = one(client, base, photo_id)["revision"]
    # The second person may move the box, but may not decide alone that the missed photo has no defect.
    assert save(client, base, "detection", photo_id, revision, False).json()["code"] == "label_confirmation_required"
    moved = dict(id="a", cls="scratch", x=30, y=10, w=40, h=20)
    client.put(f"{base}/photos/{photo_id}/annotation",
               json=dict(revision=revision, reviewed=True, boxes=[moved])).raise_for_status()
    changed = act(client, base, item, "disagree", note="그대로 둡니다.")
    assert changed.status_code == 409 and changed.json()["code"] == "label_request_changed"
    act(client, base, item, "agree").raise_for_status()
    event = store.read_state(project)["photos"][photo_id]["labelCorrections"][-1]
    assert (event["requestedBy"], event["confirmedBy"]) == ("admin", "member")


@pytest.mark.parametrize("task", ["detection", "segmentation"])
def test_marks_saved_for_a_request_count_only_after_the_second_person_confirms(team, monkeypatch, task):
    app, client = team
    _, base, project, photo_id = marked(app, client, task)
    write_model(Path(project["models_dir"]) / "model", task)
    with store.transaction(project) as state:
        state["photos"][photo_id]["split"] = "test"
        state["jobs"]["model"]["manifestDigest"] = model_manifests.freeze(project, state, {})
    monkeypatch.setattr(routes, "_model", lambda *a, **kw: store.job_entry(project, "model"))
    monkeypatch.setattr(training_options, "_score", lambda *a, **kw: dict(models=[None]))
    asked = SimpleNamespace(headers={}, state=SimpleNamespace())

    def evaluated():
        report = routes._reevaluate(asked, project, "model")
        photo = model_manifests.read(project, report["manifestDigest"])["state"]["photos"][photo_id]
        return report["labelChanges"], model_manifests.truth(photo)

    original = model_manifests.truth(store.read_state(project)["photos"][photo_id])
    request, = ask(client, base, one(client, base, photo_id), dict(kind="revise")).json()["items"]
    as_user(client, "member")
    act(client, base, "correction/" + request["id"], "claim").raise_for_status()
    revision = one(client, base, photo_id)["revision"]
    if task == "detection":
        saved = client.put(f"{base}/photos/{photo_id}/annotation", json=dict(revision=revision, reviewed=True, boxes=[
            dict(id="a", cls="scratch", x=90, y=50, w=40, h=20)]))
    else:
        saved = client.put(f"{base}/photos/{photo_id}/mask", json=dict(revision=revision, reviewed=True, base="empty", strokes=[
            dict(kind="polygon", cls="scratch", points=[[90, 50], [130, 50], [130, 80]])]))
    saved.raise_for_status()
    corrected = model_manifests.truth(store.read_state(project)["photos"][photo_id])
    assert corrected != original

    changes, used = evaluated()
    assert used == original and (changes["changed"], changes["openRequests"]) == (0, 1)
    act(client, base, "correction/" + request["id"], "agree", note="불량의 위치를 바로잡았습니다.").raise_for_status()
    changes, used = evaluated()
    assert used == corrected and (changes["changed"], changes["openRequests"]) == (1, 0)
    assert changes["people"] == [dict(changedBy="admin", confirmedBy="member", count=1)]


def test_normal_reference_check_refuses_the_direct_change_too(team):
    app, client = team
    as_user(client, "admin")
    pid = create(client, "정상 참조", "anomaly")
    base = f"/api/v2/projects/{pid}"
    client.post(base + "/imports", files={"files": ("part.png", photo_bytes(80, 60))}).raise_for_status()
    for _ in range(100):
        if client.get(base + "/photos").json()["items"]:
            break
    photo, = client.get(base + "/photos").json()["items"]
    url = f"{base}/photos/{photo['id']}"
    client.patch(url, json=dict(label="defect", revision=photo["revision"])).raise_for_status()
    project = project_of(app.state.core, pid)
    with store.transaction(project) as state:
        store.add_job(state, "model", "training", last_state="done")
        state["jobs"]["model"]["evaluations"] = [dict(metrics=dict(photos=[dict(photoId=photo["id"], missed=True)]))]
    revision = one(client, base, photo["id"])["revision"]
    refused = client.patch(url, json=dict(label="good", revision=revision, reason=REASON))
    assert refused.status_code == 409 and refused.json()["code"] == "label_confirmation_required"
    assert move_photos(client, pid, [photo["id"]], "good").json()["code"] == "label_confirmation_required"
    assert one(client, base, photo["id"])["label"] == "defect"


def test_miss_shown_with_a_changed_detection_cutoff_counts(tmp_path):
    project = dict(project_dir=str(tmp_path), models_dir=str(tmp_path / "models"), task="detection")
    folder = tmp_path / "models" / "m"
    folder.mkdir(parents=True)
    (tmp_path / "v2").mkdir()
    state = dict(store._empty_state(), labels=["scratch"], jobs={"m": dict(kind="training", frozenResults=dict(mistakes=[]))}, photos={
        pid: dict(file=pid + ".png", sha256=pid * 64, label=None, reviewed=True, revision=1, added_at=1.0,
                  boxes=[dict(id="1", cls="scratch", x=0, y=0, w=10, h=10)]) for pid in "ab"})
    store.write_state(project, state)
    assert not label_requests.missed_in_evaluations(project, state, ["a"])
    (folder / "detection_evaluation_override.json").write_text(json.dumps(
        dict(mistakes=[dict(photoId="a", missed=[{}], false=[]), dict(photoId="b", missed=[], false=[{}])])))
    assert label_requests.missed_in_evaluations(project, state, ["a", "b"]).keys() == {"a"}


# ---------------------------------------------------------------- evaluations before and after

def test_reevaluation_is_a_new_result_that_says_who_changed_what(missed, monkeypatch):
    app, client, pid, base, project, photo = missed
    with store.transaction(project) as state:
        for row in state["photos"].values():
            row["split"] = "test"
        digest = model_manifests.freeze(project, state, {})
        state["jobs"]["model"]["manifestDigest"] = digest
    monkeypatch.setattr(routes, "_model", lambda *a, **kw: store.job_entry(project, "model"))
    monkeypatch.setattr(training_options, "_score", lambda *a, **kw: dict(models=[None]))
    asked = SimpleNamespace(headers={}, state=SimpleNamespace())

    request, = ask(client, base, photo, dict(kind="label", label="OK")).json()["items"]
    waiting = routes._reevaluate(asked, project, "model")
    assert waiting["labelChanges"] == dict(since="training", sinceEvaluationId=None, compared=8, changed=0, toGood=0,
                                           toDefect=0, renamed=0, people=[], openRequests=1, returned=0)
    evaluated = model_manifests.read(project, waiting["manifestDigest"])["state"]["photos"]
    assert evaluated[photo["id"]]["label"] == "NG"  # the original label until somebody confirms

    as_user(client, "member")
    act(client, base, "correction/" + request["id"], "claim").raise_for_status()
    act(client, base, "correction/" + request["id"], "agree", note="확대해 보니 반사광입니다.").raise_for_status()
    good = next(p for p in photos(client, pid)["items"] if p["label"] == "OK" and p["id"] != photo["id"])
    client.patch(f"{base}/photos/{good['id']}", json=dict(label="NG", revision=good["revision"])).raise_for_status()
    before = json.loads(json.dumps(store.job_entry(project, "model")["evaluations"][0]))
    frozen = store.job_entry(project, "model")["frozenResults"]
    after = routes._reevaluate(asked, project, "model")
    changes = after["labelChanges"]
    assert changes["since"] == "evaluation" and changes["sinceEvaluationId"] == waiting["id"]
    assert (changes["compared"], changes["changed"], changes["toGood"], changes["toDefect"]) == (8, 2, 1, 1)
    assert sorted(changes["people"], key=lambda p: str(p["confirmedBy"])) == [
        dict(changedBy="member", confirmedBy=None, count=1), dict(changedBy="admin", confirmedBy="member", count=1)]
    assert changes["openRequests"] == 0
    entry = store.job_entry(project, "model")
    assert entry["evaluations"][0] == before and entry["frozenResults"] == frozen and len(entry["evaluations"]) == 2

    as_user(client, "admin")
    client.patch(base + "/labels", params={"label": "NG"}, json={"name": "불량"}).raise_for_status()
    renamed = routes._reevaluate(asked, project, "model")["labelChanges"]
    assert renamed["changed"] == 0 and renamed["renamed"] == 4 and renamed["people"] == []
    history = client.get(f"{base}/models/model/evaluations").json()
    assert [h["labelChanges"]["changed"] for h in history] == [0, 2, 0]


def test_old_reevaluation_records_say_that_changes_were_not_recorded(missed):
    _, client, _, base, project, _ = missed
    with store.transaction(project) as state:
        state["jobs"]["model"]["evaluations"] = [dict(
            id="old", modelId="model", manifestDigest="a" * 64, trainingManifestDigest="b" * 64, label="다시 평가",
            evaluatedAt=1, evaluatedBy="admin", originalTotal=1, evaluated=1, excluded=0, exclusions={}, coverage=1,
            partial=False, rankingAllowed=True, metrics=None)]
    row, = client.get(f"{base}/models/model/evaluations").json()
    assert row["labelChanges"] is None


def test_segmentation_answers_with_only_good_photos_can_be_reevaluated():
    from backend.api.v2.inspection_region import evaluation_answers
    state = dict(photos=dict(a=dict(defectPixels={}), b=dict(defectPixels={"scratch": 4}), c={}))
    assert evaluation_answers("segmentation", state).defective == {"b"}


# ---------------------------------------------------------------- the assistant

@pytest.mark.parametrize("tool", ["patch_photo", "bulk_move"])
def test_assistant_card_refuses_the_direct_change(missed, tool):
    from fastapi import HTTPException
    app, client, pid, base, project, photo = missed
    user = next(u for u in app.state.accounts.users() if u["username"] == "admin")
    body = dict(label="OK", reason=REASON)
    args = dict(project_id=pid, photo_id=photo["id"], body=dict(body, revision=photo["revision"]))
    if tool == "bulk_move":
        args = dict(project_id=pid, body=dict(body, ids=[photo["id"]], revisions={photo["id"]: photo["revision"]}))
    with pytest.raises(HTTPException) as refused:
        class_change_preview(app.state.core, user, tool, args)
    assert refused.value.status_code == 409 and "다른 사람" in refused.value.detail


def test_assistant_card_refuses_an_empty_annotation_of_a_missed_photo(team):
    from fastapi import HTTPException
    app, client = team
    pid, base, _, photo_id = marked(app, client, "detection")
    user = next(u for u in app.state.accounts.users() if u["username"] == "admin")
    revision = one(client, base, photo_id)["revision"]
    args = dict(project_id=pid, photo_id=photo_id, body=dict(revision=revision, reviewed=True, boxes=[]))
    with pytest.raises(HTTPException) as refused:
        class_change_preview(app.state.core, user, "put_annotation", args)
    assert refused.value.status_code == 409
    args["body"]["reviewed"] = False
    assert class_change_preview(app.state.core, user, "put_annotation", args)["classChange"]["boxCount"] == 0


def test_assistant_leads_a_request_to_its_page_and_refuses_it_by_the_same_rules(missed):
    """AD-15: the second person reads the reason as the words of who asks. The assistant names the page and stores nothing.
    What the route would refuse has the route's words and no page."""
    from fastapi import HTTPException

    from backend.assistant import own_page
    app, client, pid, base, project, photo = missed
    user = next(u for u in app.state.accounts.users() if u["username"] == "admin")
    good = next(p for p in photos(client, pid)["items"] if p["label"] == "OK")

    def led(row, label, reason=REASON):
        body = dict(photos=[dict(photoId=row["id"], revision=row["revision"])], proposal=dict(kind="label", label=label))
        with pytest.raises(HTTPException) as refused:
            write_preview(app.state.core, user, "ask_label_confirmation",
                          dict(project_id=pid, body=dict(body, reason=reason) if reason is not None else body))
        assert REASON not in refused.value.detail
        return refused.value

    for reason in (REASON, "", None):   # it is not the person's, so nothing depends on it
        end = led(photo, "OK", reason)
        assert isinstance(end, own_page.OwnPage) and end.place == dict(screen="data", photos=[photo["id"]])
        assert "사진과 이름표" in end.detail and "직접 요청하십시오" in end.detail
    # The page of the photos asks only about a missed defect that is moved to the good label.
    end = led(good, "NG")
    assert isinstance(end, own_page.OwnPage) and end.place == dict(screen="result") and "결과 확인" in end.detail
    # A change to the label it has, an earlier version of the photo, and a request that already waits.
    unchanged, stale = led(good, "OK"), led(dict(photo, revision=photo["revision"] + 1), "OK")
    assert not store.read_state(project).get("labelRequests")
    made = ask(client, base, photo, dict(kind="label", label="OK")).raise_for_status().json()["items"]
    waiting = led(photo, "OK")
    for end, status in ((unchanged, 422), (stale, 409), (waiting, 409)):
        assert not isinstance(end, own_page.OwnPage) and end.status_code == status, end.detail
    assert "이미 있습니다" in waiting.detail
    assert list(store.read_state(project)["labelRequests"]) == [made[0]["id"]]
    assert one(client, base, photo["id"])["label"] == "NG"


def test_assistant_never_decides_a_request():
    from backend.assistant.photo_edits import decides_label_request
    for action in ("agree", "disagree", "resolve", "decide"):
        assert decides_label_request(dict(item="correction/abc", action=action))
    assert not decides_label_request(dict(item="correction/abc", action="claim"))
    assert not decides_label_request(dict(item="second/photo/abc/1", action="agree"))


# ---------------------------------------------------------------- one request that cannot be interpreted

NO_TEXT = b'{"id":"\xff"}'  # one byte that is not UTF-8: SQLite refuses to return such a text


def damage(project, identifier, change, *, copy=None):
    """Change the open record in the catalogue, and with ``copy`` the text of the complete copy in its table."""
    from contextlib import closing
    import sqlite3
    with closing(sqlite3.connect(store.v2_dir(project) / "catalog.sqlite")) as db, db:
        meta = json.loads(db.execute("SELECT body FROM meta").fetchone()[0])
        if identifier in meta["labelRequests"]:
            meta["labelRequests"][identifier] = change(meta["labelRequests"][identifier])
        db.execute("UPDATE meta SET body=?", (json.dumps(meta),))
        if copy is not None:
            db.execute("UPDATE label_requests SET body=CAST(? AS TEXT) WHERE id=?", (copy, identifier))


@pytest.mark.parametrize("change", [
    lambda r: 7, lambda r: {}, lambda r: dict(r, proposal=None), lambda r: dict(r, original=dict(r["original"], classes=3)),
    lambda r: {k: v for k, v in r.items() if k != "requestedBy"}, lambda r: dict(r, revision=None),
])
def test_a_request_that_cannot_be_read_is_named_and_stops_nothing_else(missed, change):
    _, client, pid, base, project, photo = missed
    other = next(p for p in photos(client, pid)["items"] if p["label"] == "NG" and p["id"] != photo["id"])
    lost, = ask(client, base, photo, dict(kind="label", label="OK")).json()["items"]
    good, = ask(client, base, other, dict(kind="label", label="OK")).json()["items"]
    damage(project, lost["id"], change)
    page = client.get(base + "/label-requests").raise_for_status().json()
    assert [row["id"] for row in page["items"]] == [good["id"]] and [row["id"] for row in page["unreadable"]] == [lost["id"]]
    assert page["total"] == 2 and page["totals"]["open"] == 1
    assert client.get(base + "/label-requests", params=dict(limit=1, offset=1)).json()["items"][0]["id"] == good["id"]
    assert [i["id"] for i in client.get(base + "/label-requests", params={"state": "decided"}).json()["unreadable"]] == []
    # A save, the photo board, an export and the photo itself answer.
    client.post(base + "/labels", json={"name": "third"}).raise_for_status()
    for path in ("/photos", "/label-exports/coco", f"/label-requests/photo/{photo['id']}", "/review"):
        assert client.get(base + path).status_code == 200, path
    as_user(client, "member")
    assert [i["id"] for i in corrections(client, base)] == ["correction/" + good["id"]]
    refused = act(client, base, "correction/" + lost["id"], "claim")
    assert refused.status_code == 404
    act(client, base, "correction/" + good["id"], "claim").raise_for_status()
    act(client, base, "correction/" + good["id"], "agree", note="확대해 보니 반사광입니다.").raise_for_status()
    assert one(client, base, photo["id"])["label"] == "NG" and one(client, base, other["id"])["label"] == "OK"
    # The photo can be asked about again, and that decision ends the request nobody can read.
    again, = ask(client, base, one(client, base, photo["id"]), dict(kind="label", label="OK")).json()["items"]
    as_user(client, "admin")
    for action in ("claim", "agree"):
        act(client, base, "correction/" + again["id"], action, note="확대해 보니 반사광입니다.").raise_for_status()
    assert not store.read_state(project)["labelRequests"]
    assert client.get(base + "/label-requests").json()["unreadable"] == []


@pytest.mark.parametrize("copy", ["{", "[]", NO_TEXT])
def test_a_decided_request_that_cannot_be_read_is_named_in_its_place(missed, copy):
    _, client, _, base, project, photo = missed
    made = []
    for _ in range(3):
        request, = ask(client, base, photo, dict(kind="label", label="OK")).json()["items"]
        client.post(f"{base}/label-requests/{request['id']}/withdraw", json={}).raise_for_status()
        made.append(request["id"])
    damage(project, made[1], None, copy=copy)
    read = [client.get(base + "/label-requests", params=dict(limit=1, offset=n)).raise_for_status().json() for n in range(3)]
    assert [[row["id"] for row in page["items"]] for page in read] == [[made[2]], [], [made[0]]]
    assert [[row["id"] for row in page["unreadable"]] for page in read] == [[], [made[1]], []]
    assert read[1]["unreadable"][0]["photoName"] and read[0]["total"] == 3
    detail = client.get(f"{base}/label-requests/{made[1]}")
    assert detail.status_code == 409 and detail.json()["code"] == "label_request_damaged"


@pytest.mark.parametrize("task", ["detection", "segmentation"])
@pytest.mark.parametrize("copy", [None, "{", NO_TEXT])
def test_marks_saved_for_a_request_that_cannot_be_read_never_count_as_confirmed(team, task, copy):
    app, client = team
    _, base, project, photo_id = marked(app, client, task)
    with store.transaction(project) as state:  # the photo of an ordinary request: no model missed it
        state["jobs"]["model"].pop("frozenResults")
    import sqlite3
    from contextlib import closing
    with closing(sqlite3.connect(store.v2_dir(project) / "catalog.sqlite")) as db, db:
        for name in ("missed_defects", "missed_truths", "missed_scans"):
            db.execute(f"DROP TABLE {name}")
    before = model_manifests.truth(store.read_state(project)["photos"][photo_id])
    request, = ask(client, base, one(client, base, photo_id), dict(kind="revise")).json()["items"]
    as_user(client, "member")
    act(client, base, "correction/" + request["id"], "claim").raise_for_status()
    save(client, base, task, photo_id, one(client, base, photo_id)["revision"], False).raise_for_status()
    as_user(client, "admin")
    damage(project, request["id"], lambda r: dict(photoId=r["photoId"]), copy=copy)
    state = store.read_state(project)
    seen = label_requests.original_photos(project, state)[photo_id]
    if copy is None:  # the copy made with the request still says what was marked
        assert model_manifests.truth(seen) == before and seen["reviewed"]
    else:
        assert seen["reviewed"] is False and not seen["boxes"] and not seen.get("defectPixels")
    assert client.get(base + "/label-exports/coco").status_code == 200


def test_a_previous_evaluation_that_cannot_be_read_stops_no_new_one(missed, monkeypatch):
    _, _, _, _, project, photo = missed
    with store.transaction(project) as state:
        for row in state["photos"].values():
            row["split"] = "test"
        state["jobs"]["model"]["manifestDigest"] = model_manifests.freeze(project, state, {})
        state["jobs"]["model"]["evaluations"] = [dict(id="old", metrics=None)]
    monkeypatch.setattr(routes, "_model", lambda req, project, mid, **kw: store.job_entry(project, mid))
    monkeypatch.setattr(training_options, "_score", lambda *args, **kw: dict(models=[None]))
    report = routes._reevaluate(SimpleNamespace(headers={}, state=SimpleNamespace()), project, "model")
    assert report["labelChanges"] is None and report["recordedMisses"]["total"] == 1
