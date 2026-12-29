"""Exercise assistant saves and import receipts against a temporary team installation."""

import io
import json

import pytest
from PIL import Image

from backend.tests.test_api_v2 import installed_optional_task_engines, png, save_good_label  # noqa: F401
from backend.tests.test_assistant_product_journeys import API, approve, respond, result, start_journey
from backend.tests.test_team_assistant import BASE, session, wait

pytest_plugins = ["backend.tests.test_team_server"]


@pytest.fixture
def two_photos(session):
    _, client = session
    project = client.post(API, json={"name": "공동 작업"}).json()["id"]
    response = client.post(f"{API}/{project}/imports", files=[
        ("files", ("first.png", png(70))),
        ("files", ("next.png", png(175))),
    ])
    response.raise_for_status()
    photos = client.get(f"{API}/{project}/photos").json()["items"]
    assert [photo["revision"] for photo in photos] == [0, 0]
    return project, [photo["id"] for photo in photos]


def test_assistant_reindex_discloses_counts_and_refuses_a_different_folder(session, two_photos):
    from pathlib import Path

    project, ids = two_photos
    app, client = session
    live = next(Path(app.state.core.state.project_dir).glob(f"*-{project}/v2/unlabeled/*.png"))
    original = live.read_bytes()
    live.unlink()
    rid, _ = start_journey(session, "사진을 재색인하십시오.", [
        ("reindex_photos", dict(project_id=project)),
        ("final", {"text": "사진을 재색인했습니다."}),
    ], project=project)
    event = wait(client, rid, "approval")["events"][-1]
    assert event["target"]["reindex"] == dict(registered=2, indexed=1, added=0, changed=0, missing=1, unchanged=1)
    assert live.name not in json.dumps(event) and event["projectPhotoCount"] == 2
    live.write_bytes(original)
    respond(client, rid, "approval", event, approve=True)
    failed = wait(client, rid, "failed", "done")
    assert failed["state"] == "failed" and failed["events"][-1]["status"] == 412
    assert failed["events"][-1]["reason"] == "assistant_reindex_changed"
    assert set(current(client, project)) == set(ids)

    def receipt(ctx):
        assert result(ctx, "verify_photos") == {"verified": 2}
        assert result(ctx, "reindex_photos") == {"indexed": 2}
        return {"text": "사진 2장을 확인하고 재색인했습니다."}

    rid, _ = start_journey(session, "사진을 확인하고 재색인하십시오.", [
        ("verify_photos", dict(project_id=project)),
        ("reindex_photos", dict(project_id=project)),
        ("final", receipt),
    ], project=project)
    approved = wait(client, rid, "approval")["events"][-1]
    assert approved["target"]["reindex"] == dict(registered=2, indexed=2, added=0, changed=0, missing=0, unchanged=2)
    respond(client, rid, "approval", approved, approve=True)
    assert wait(client, rid, "failed", "done")["state"] == "done"
    assert set(current(client, project)) == set(ids)


@pytest.mark.parametrize("tool", ["verify_photos", "reindex_photos"])
def test_assistant_never_approves_a_photo_folder_it_cannot_check(session, two_photos, tool):
    from pathlib import Path

    project, ids = two_photos
    app, client = session
    assert "preview_photo_reindex" not in app.state.assistant.entries
    live = next(Path(app.state.core.state.project_dir).glob(f"*-{project}/v2/unlabeled/*.png"))
    link = live.with_name("linked.png")
    link.symlink_to(live)
    rid, _ = start_journey(session, "사진 폴더를 확인하십시오.", [
        (tool, dict(project_id=project)),
        ("final", {"text": "확인했습니다."}),
    ], project=project)
    view = wait(client, rid, "approval", "failed", "done")
    assert view["state"] == "failed"
    assert view["events"][-1]["reason"] == "assistant_photo_check_failed"
    assert not any(event["type"] == "approval" for event in view["events"])
    assert link.name not in json.dumps(view)
    link.unlink()
    assert set(current(client, project)) == set(ids)


def test_project_manager_cannot_confirm_admin_photo_operations(session, two_photos):
    from backend.tests.test_team_assistant import start
    from backend.tests.test_team_server import login

    app, client = session
    project, ids = two_photos
    uid = next(user["id"] for user in app.state.accounts.users() if user["username"] == "member")
    client.put(f"{API}/{project}/access/assignment", json={"userId": uid, "role": "manager"}).raise_for_status()
    client.headers.update(login(client, "member"))
    assert client.get(f"{API}/{project}").json()["access"]["role"] == "manager"
    for tool in ("verify_photos", "reindex_photos"):
        rid = start(app, client, lambda ctx: (tool, {"project_id": project}), project=project)
        view = wait(client, rid, "approval", "failed")
        error = view["events"][-1]
        assert view["state"] == "failed" and error["status"] == 403
        assert error["reason"] == "assistant_admin_required"
        assert "서버 관리 권한" in error["text"]
        assert not any(event["type"] == "approval" for event in view["events"])
        assert set(current(client, project)) == set(ids)


def edit(project, ids, method, revision=None):
    body = {"label": "재검토"}
    if method == "bulk_move":
        body["ids"] = ids
        if revision is not None:
            body["revisions"] = {pid: revision for pid in ids}
        return method, dict(project_id=project, body=body)
    if revision is not None:
        body["revision"] = revision
    return method, dict(project_id=project, photo_id=ids[-1], body=body)


def current(client, project):
    return {
        row["id"]: (row["label"], row["revision"])
        for row in client.get(f"{API}/{project}/photos").json()["items"]
    }


@pytest.mark.parametrize("method", ["patch_photo", "bulk_move"])
def test_label_save_uses_every_revision_the_assistant_read(session, two_photos, method):
    project, ids = two_photos
    client = session[1]
    response = client.patch(f"{API}/{project}/photos/{ids[-1]}", json=dict(label="확인", revision=0))
    response.raise_for_status()
    rid, _ = start_journey(session, "사진의 이름표를 변경하십시오.", [
        ("list_photos", dict(project_id=project, limit=2)),
        edit(project, ids, method),
        ("final", {"text": "선택한 사진의 이름표를 변경했습니다."}),
    ], project=project)
    # Nothing is saved until a person approves a card that names the photo count and old → new class.
    card = wait(client, rid, "approval")["events"][-1]
    assert current(client, project)[ids[-1]] == ("확인", 1)
    changes = [{"from": "확인", "to": "재검토", "count": 1}]
    if method == "bulk_move":
        changes.insert(0, {"from": None, "to": "재검토", "count": 1})
    assert card["target"]["classChange"] == dict(task="classification", unit="photo", photoCount=len(changes),
                                                 changes=changes, unchanged=0)
    assert card["target"]["label"] == "재검토"
    # AD-5: a bulk change names each of its photos, as a deletion does. A single photo has its own number on the card.
    assert set(card["target"].get("ids", [])) == (set(ids) if method == "bulk_move" else set())
    respond(client, rid, "approval", card, approve=True)
    view = wait(client, rid, "done", "failed")
    assert view["state"] == "done"
    after = current(client, project)
    assert after[ids[-1]] == ("재검토", 2)
    from backend.api.v2 import store
    from backend.tests.test_crosscheck_verdict import project_of

    saved = store.read_state(project_of(session[0].state.core, project))["photos"][ids[-1]]
    assert saved["labelCorrections"][-1]["viaAssistant"] is True
    assert after[ids[0]] == (("재검토", 1) if method == "bulk_move" else (None, 0))


@pytest.mark.parametrize("method", ["patch_photo", "bulk_move"])
@pytest.mark.parametrize("provided", [None, 0], ids=["missing", "guessed"])
def test_no_label_write_to_an_unseen_photo_even_with_a_guessed_revision(session, two_photos, method, provided):
    project, ids = two_photos
    client = session[1]
    rid, _ = start_journey(session, "선택한 사진의 이름표를 바꾸십시오.", [
        edit(project, ids, method, provided),
        ("final", {"text": "확인했습니다."}),
    ], project=project)
    view = wait(client, rid, "done", "failed")
    assert current(client, project) == {pid: (None, 0) for pid in ids}
    assert view["state"] == "failed"
    assert view["events"][-1]["status"] == 409
    assert view["events"][-1]["reason"] == "revision_required"
    assert view["events"][-1]["text"] == "화면을 새로 고쳐 사진을 다시 연 뒤 저장하십시오."


@pytest.mark.parametrize("method", ["patch_photo", "bulk_move"])
@pytest.mark.parametrize("provided", [None, 0, 1], ids=["missing", "read", "guessed-new"])
def test_stale_label_edit_never_retries_with_the_other_persons_revision(session, two_photos, method, provided):
    project, ids = two_photos
    client = session[1]
    rid, _ = start_journey(session, "확인 후 이름표를 바꾸십시오.", [
        ("list_photos", dict(project_id=project, limit=2)),
        ("ask_user", {"text": "계속하시겠습니까?"}),
        edit(project, ids, method, provided),
        ("final", {"text": "확인했습니다."}),
    ], project=project)
    question = wait(client, rid, "question")["events"][-1]
    client.patch(f"{API}/{project}/photos/{ids[-1]}", json=dict(label="다른 판정", revision=0)).raise_for_status()
    respond(client, rid, "answer", question, answer="계속하십시오.")
    view = wait(client, rid, "failed", "done")
    assert current(client, project) == {ids[0]: (None, 0), ids[-1]: ("다른 판정", 1)}
    assert view["state"] == "failed"
    assert view["events"][-1]["status"] == 409
    assert view["events"][-1]["reason"] == "revision_conflict"
    assert view["events"][-1]["text"] == "다른 곳에서 먼저 바뀌었습니다. 최신 내용을 다시 불러온 뒤 확인하고 다시 시도하십시오."


def test_import_receipt_only_sends_counts_to_the_assistant(session):
    _, client = session
    project = client.post(API, json={"name": "가져오기"}).json()["id"]
    image = io.BytesIO()
    Image.new("RGB", (16, 16)).save(image, "GIF")
    names = ["usable.png", "rejected-format.png", "not-readable.png"]
    upload = client.post(BASE + "/uploads?purpose=import_photos&project=" + project, files=[
        ("files", (names[0], png())),
        ("files", (names[1], image.getvalue())),
        ("files", (names[2], b"broken")),
    ])
    upload.raise_for_status()
    handle = upload.json()["handle"]
    outputs = []

    def finish(ctx):
        outputs.append(json.dumps(ctx, ensure_ascii=False))
        return {"text": "한 장을 가져왔습니다. 두 파일은 가져오지 않았습니다."}

    rid, _ = start_journey(session, "첨부한 사진을 가져오십시오.", [
        ("import_photos", dict(project_id=project, handle=handle)),
        ("final", finish),
    ], project=project, handles=[handle])
    card = wait(client, rid, "approval")["events"][-1]
    # The card counts the attached files; nothing is imported before the person approves (security review RV-8).
    assert card["tool"] == "import_photos"
    assert card["target"]["writeChange"]["lines"][0] == "첨부한 사진 3장을 프로젝트에 넣습니다."
    assert all(name not in json.dumps(card, ensure_ascii=False) for name in names)
    assert len(current(client, project)) == 0
    respond(client, rid, "approval", card, approve=True)
    view = wait(client, rid, "done")
    assert len(outputs) == 1 and all(name not in outputs[0] for name in names)
    raw = result(json.loads(outputs[0]), "import_photos")
    receipt = {"added": 1, "skippedCount": 2, "unsupportedFormatCount": 1}
    assert receipt.items() <= raw.items()
    assert any(receipt.items() <= event.get("result", {}).items() for event in view["events"])
    assert len(current(client, project)) == 1


def test_assistant_reports_storage_pressure_without_calling_the_save_again(session, two_photos, monkeypatch):
    from backend.api.v2 import routes
    from backend.api.v2.errors import ApiV2Error

    project, ids = two_photos
    calls = []

    def full(*args, existing_label_only, reason, part_key):
        assert reason is None and "groupKey" not in part_key.model_fields_set
        assert existing_label_only is False
        calls.append(True)
        raise ApiV2Error(507, "disk_nearly_full", "비공개 정보")

    monkeypatch.setattr(routes, "_patch_photo", full)
    rid, _ = start_journey(session, "이름표를 변경하십시오.", [
        ("list_photos", dict(project_id=project, limit=2)),
        edit(project, ids[:1], "patch_photo", 0),
        ("final", {"text": "확인했습니다."}),
    ], project=project)
    approve(session[1], rid, "patch_photo", photo_id=ids[0])
    view = wait(session[1], rid, "failed")
    assert calls == [True]
    assert current(session[1], project) == {pid: (None, 0) for pid in ids}
    assert "비공개 정보" not in json.dumps(view, ensure_ascii=False)
    assert view["events"][-1]["status"] == 507
    assert view["events"][-1]["reason"] == "disk_nearly_full"
    assert "저장 공간" in view["events"][-1]["text"]


@pytest.mark.parametrize("guarded", [False, True])
@pytest.mark.parametrize("task", ["anomaly", "classification"])
def test_changing_only_a_group_key_preserves_labels(session, installed_optional_task_engines, task, guarded):  # noqa: F811
    _, client = session
    project = client.post(API, json={"name": "묶음", "task": task}).json()["id"]
    client.post(f"{API}/{project}/imports", files=[("files", ("sample.png", png()))]).raise_for_status()
    pid = next(iter(current(client, project)))
    label = "defect" if task == "anomaly" else "모서리"
    photo_url = f"{API}/{project}/photos/{pid}"
    client.patch(photo_url, json={"label": label, "revision": 0}).raise_for_status()
    body = {"groupKey": "묶음"}
    if guarded:
        body["expectedGroupKey"] = None
    if task == "anomaly":
        body["revision"] = 1
    rid, _ = start_journey(session, "사진의 부품 키를 바꾸십시오.", [
        ("list_photos", dict(project_id=project, limit=1)),
        ("patch_photo", dict(project_id=project, photo_id=pid, body=body)),
        ("final", {"text": "부품 키를 변경했습니다."}),
    ], project=project)
    card = wait(client, rid, "approval")["events"][-1]
    # The card says the class stays as it is.
    assert card["target"]["classChange"]["changes"] == [] and card["target"]["groupKey"] == "묶음"
    respond(client, rid, "approval", card, approve=True)
    assert wait(client, rid, "done", "failed")["state"] == "done"
    photo = client.get(f"{API}/{project}/photos").json()["items"][0]
    assert photo["groupKey"] == "묶음" and photo["label"] == label and photo["revision"] == 1


@pytest.mark.parametrize("body", [{}, {"revision": 1}])
def test_absent_label_never_means_clear_it(session, two_photos, body):
    _, client = session
    project, ids = two_photos
    client.patch(f"{API}/{project}/photos/{ids[0]}", json={"label": "선택", "revision": 0}).raise_for_status()
    rid, _ = start_journey(session, "사진을 확인하십시오.", [
        ("patch_photo", dict(project_id=project, photo_id=ids[0], body=body)),
        ("final", {"text": "확인했습니다."}),
    ], project=project)
    view = wait(client, rid, "done", "failed")
    assert view["state"] == "failed"
    assert view["events"][-1]["status"] == 422
    assert current(client, project)[ids[0]] == ("선택", 1)


def test_only_the_job_status_read_resumes_after_storage_recovers(session, monkeypatch):
    from backend.api.v2 import receiving
    from backend.api.v2.errors import ApiV2Error

    app, client = session
    project = client.post(API, json={"name": "상태 조회"}).json()["id"]
    saved = client.post(f"{API}/{project}/imports", files=[("files", ("photo.png", png()))])
    saved.raise_for_status()
    job_id = saved.json()["id"]
    read = receiving.view
    attempts = []
    events = []
    emit = app.state.assistant.event

    def record(run, kind, text, **info):
        if kind == "progress":
            events.append(info["result"])
        emit(run, kind, text, **info)

    def status(context, job):
        if job == job_id:
            attempts.append(job)
            if len(attempts) == 1:
                raise ApiV2Error(507, "disk_nearly_full", "저장 공간 부족")
        return read(context, job)

    monkeypatch.setattr(app.state.assistant, "event", record)
    monkeypatch.setattr(receiving, "view", status)
    rid, _ = start_journey(session, "가져오기 상태를 확인하십시오.", [
        ("get_job", dict(project_id=project, job_id=job_id)),
        ("final", {"text": "가져오기 상태를 확인했습니다."}),
    ], project=project)
    view = wait(client, rid, "done", "failed")
    assert view["state"] == "done" and attempts == [job_id, job_id]
    assert events[0] == {"id": job_id, "readProblem": "disk_nearly_full"}
    assert events[1]["state"] == "done" and events[1]["added"] == 1
    assert [row["result"] for row in view["events"] if row["type"] == "progress"] == [events[1]]
    assert len(current(client, project)) == 1


@pytest.mark.parametrize("method", ["patch_photo", "bulk_move"])
def test_a_declined_class_change_saves_nothing(session, two_photos, method):
    project, ids = two_photos
    client = session[1]
    rid, _ = start_journey(session, "사진의 이름표를 변경하십시오.", [
        ("list_photos", dict(project_id=project, limit=2)),
        edit(project, ids, method),
        ("final", {"text": "변경하지 않았습니다."}),
    ], project=project)
    card = wait(client, rid, "approval")["events"][-1]
    respond(client, rid, "approval", card, approve=False)
    view = wait(client, rid, "done", "failed")
    assert view["state"] == "failed" and view["events"][-1]["status"] == 403
    assert current(client, project) == {pid: (None, 0) for pid in ids}


@pytest.mark.parametrize("concurrent", [True, False])
def test_a_detection_box_class_change_waits_for_approval(session, concurrent):
    _, client = session
    project = client.post(API, json={"name": "박스", "task": "detection"}).json()["id"]
    client.post(f"{API}/{project}/labels", json={"name": "긁힘"}).raise_for_status()
    client.post(f"{API}/{project}/labels", json={"name": "찍힘"}).raise_for_status()
    client.post(f"{API}/{project}/imports", files=[("files", ("part.png", png()))]).raise_for_status()
    pid = next(iter(current(client, project)))
    box = dict(id="b1", cls="긁힘", x=1, y=1, w=4, h=4)
    client.put(f"{API}/{project}/photos/{pid}/annotation",
               json=dict(revision=0, reviewed=False, boxes=[box])).raise_for_status()
    def boxes():
        return client.get(f"{API}/{project}/photos").json()["items"][0]

    rid, _ = start_journey(session, "박스의 분류를 찍힘으로 바꾸십시오.", [
        ("put_annotation", dict(project_id=project, photo_id=pid,
                                body=dict(revision=boxes()["revision"], reviewed=False, boxes=[dict(box, cls="찍힘")]))),
        ("final", {"text": "박스를 저장했습니다."}),
    ], project=project)
    card = wait(client, rid, "approval")["events"][-1]
    assert card["target"]["classChange"] == dict(task="detection", unit="box", photoCount=1, boxCount=1,
                                                 changes=[{"from": "긁힘", "to": "찍힘", "count": 1}], unchanged=0,
                                                 moved=[])
    assert card["target"]["drawing"]["name"] == boxes()["name"]
    assert card["target"]["drawing"]["marks"] == [
        dict(cls="찍힘", points=[[1, 1], [5, 1], [5, 5], [1, 5]])]
    assert [b["cls"] for b in boxes()["boxes"]] == ["긁힘"]
    if concurrent:
        client.put(f"{API}/{project}/photos/{pid}/annotation",
                   json=dict(revision=boxes()["revision"], reviewed=False, boxes=[])).raise_for_status()
        respond(client, rid, "approval", card, approve=True)
        assert wait(client, rid, "done", "failed")["state"] == "failed"
        assert boxes()["boxes"] == []
        return
    respond(client, rid, "approval", card, approve=True)
    assert wait(client, rid, "done", "failed")["state"] == "done"
    assert [b["cls"] for b in boxes()["boxes"]] == ["찍힘"]


@pytest.mark.parametrize("method", ["patch_photo", "bulk_move", "ask_label_confirmation"])
def test_assistant_missed_defect_goes_to_a_second_person(session, two_photos, method):
    """No card offers the direct change, whatever reason the request holds: the run ends with the way to the page
    (``own_page.missed_defects``). Nor is there a card for asking the second person: the page takes the reason (AD-15)."""
    from backend.api.v2 import store
    from backend.tests.test_crosscheck_verdict import project_of

    app, client = session
    project, ids = two_photos
    base = f"{API}/{project}"
    for pid, label in zip(ids, ["OK", "NG"]):
        client.patch(f"{base}/photos/{pid}", json=dict(label=label, revision=0)).raise_for_status()
    save_good_label(client, base, "OK").raise_for_status()
    directory = project_of(app.state.core, project)
    with store.transaction(directory) as state:
        store.add_job(state, "model", "training", last_state="done", validationOnly=True)
        state["jobs"]["model"]["frozenResults"] = dict(
            mistakes=[dict(photo=dict(id=ids[-1]), prediction="OK", truth="NG")])
    reason = "원본에서 조명 반사를 확인했습니다."
    if method == "ask_label_confirmation":
        target = dict(project_id=project, body=dict(photos=[dict(photoId=ids[-1], revision=1)],
                                                    proposal=dict(kind="label", label="OK"), reason=reason))
    else:
        _, target = edit(project, ids, method)
        target["body"].update(label="OK", reason=reason)
    rid, _ = start_journey(session, "사진의 이름표를 변경하십시오. " + reason, [
        ("list_photos", dict(project_id=project, limit=2)),
        (method, target),
        ("final", {"text": "처리했습니다."}),
    ], project=project)
    view = wait(client, rid, "failed", "approval", "done")
    assert current(client, project)[ids[-1]] == ("NG", 1)
    end = view["events"][-1]
    asks = method == "ask_label_confirmation"
    assert view["state"] == "failed" and (end["status"], end["reason"]) == (
        409, "assistant_own_page" if asks else "assistant_missed_defect"), end
    assert ("직접 요청하십시오" if asks else "다른 사람") in end["text"] and reason not in end["text"]
    assert end["place"]["screen"] == "data" and ids[-1] in end["place"]["photos"]
    assert not any(event["type"] == "approval" for event in view["events"])
    after = store.read_state(directory)
    assert not after["photos"][ids[-1]].get("labelCorrections") and not after.get("labelRequests")


def test_bound_exclusion_thumbnails_keep_the_project_access_check(session, two_photos):
    from contextlib import closing
    from fastapi.testclient import TestClient
    from backend.tests.test_team_server import ORIGIN, login

    app, client = session
    project, ids = two_photos
    base = f"{API}/{project}"
    member = next(person for person in app.state.accounts.users() if person["username"] == "member")
    client.put(base + "/access", json=dict(mode="assigned", losingAccess=[member["id"]])).raise_for_status()
    rid, _ = start_journey(session, "두 사진을 학습에서 빼십시오.", [
        ("exclude_photos", dict(project_id=project, body={"ids": ids})),
        ("final", {"text": "제외했습니다."}),
    ], project=project)
    event = wait(client, rid, "approval", "failed")["events"][-1]
    photos = event["target"]["cardPhotos"]
    assert [p["id"] for p in photos] == sorted(ids)
    assert all(p["label"] == "이름표 없음" for p in photos)
    url = base + "/photos/" + photos[0]["id"] + "/thumbnail"
    assert client.get(url).is_success
    with closing(TestClient(app, base_url=ORIGIN)) as peer:
        peer.headers.update(login(peer, "member"))
        assert peer.get(url).status_code in (403, 404)
        assert peer.get(f"{BASE}/runs/{rid}/events").status_code == 404
    respond(client, rid, "approval", event, approve=False)
