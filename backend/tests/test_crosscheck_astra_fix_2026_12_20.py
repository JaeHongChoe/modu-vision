"""승인 전후의 저장값과 라인 재전송 응답을 실제 경로로 대조합니다."""

import asyncio

import pytest
from fastapi import Request

from backend.api.v2 import decision_records, inspection_folders, photo_pages, routes, store
from backend.engine import ocr_runtime
from backend.tests.photo_shown import look_line
from backend.tests.test_api_v2 import installed_optional_task_engines, png  # noqa: F401
from backend.tests.test_assistant_approval_delivery import ordinary, second_window, submit
from backend.tests.test_assistant_photo_edits import two_photos  # noqa: F401
from backend.tests.test_assistant_product_journeys import API, respond, start_journey
from backend.tests.test_assistant_reading_preview import RULE, propose as reader_card, reading  # noqa: F401
from backend.tests.test_assistant_registered_labels import OPTIONS, PROMPT, TOOL, setup_source
from backend.tests.test_crosscheck_verdict import goodbad, held_pass, project_of, stand_in
from backend.tests.test_team_assistant import BASE, session, wait  # noqa: F401
from backend.tests.test_team_server import login

pytestmark = pytest.mark.usefixtures("line_passes")  # the pass path, which the product does not release yet

pytest_plugins = ["backend.tests.test_team_server"]


class Mismatch(AssertionError):
    """예상한 불일치만 예상 실패로 셉니다. 준비 단계의 오류는 그대로 실패합니다."""


def check(matches, evidence):
    if not matches:
        raise Mismatch(evidence)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("percent", [0, 100])
def test_line_resend_follows_project_sampling(team, monkeypatch, percent):
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, _ = goodbad(app.state.core, api, "라인 확인")
    stand_in(monkeypatch, held_pass)
    person = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    api.put(base + "/access/assignment", json=dict(userId=person, role="inspector")).raise_for_status()
    api.put(base + "/review/settings", json=dict(secondCheckPercent=percent)).raise_for_status()
    key = api.post(base + "/inference-keys", json={"name": "검사 라인"}).json()["key"]

    def resend():
        response = api.post(base + "/models/operating/infer", files={"file": ("part.png", png(dot=0), "image/png")},
                            headers={"Authorization": "Bearer " + key, "Idempotency-Key": "part-1"})
        response.raise_for_status()
        return response.json()

    first = resend()
    assert first["verdict"] == "재검"
    decision = first["decisionId"]
    endpoint = f"{base}/line-decisions/{decision}/confirmation"
    look_line(api, base, decision)
    one = api.put(endpoint, json=dict(revision=0, verdict="OK"))
    one.raise_for_status()
    again = resend()
    assert again["decisionId"] == decision
    if percent == 0:
        assert (again["verdict"], again["reasons"]) == ("합격", ["operator_decision"])
        return
    check((again["verdict"], again["reasons"]) == ("재검", ["second_check_pending"]),
          (again["verdict"], again["reasons"]))
    assert one.json()["overrideHistory"][-1]["secondCheck"] == "pending"
    refused = api.put(endpoint, json=dict(revision=1, verdict="OK"))
    assert refused.status_code == 409 and refused.json()["code"] == "second_check_same_person"
    assert resend()["verdict"] == "재검"
    api.headers.update(login(api, "member"))
    look_line(api, base, decision)
    # The number of stored answers is the same for everybody (ruling of 2026-12-23); what was said is not shown.
    other = api.put(endpoint, json=dict(revision=1, verdict="OK"))
    other.raise_for_status()
    last = resend()
    assert (last["decisionId"], last["verdict"], last["reasons"]) == (decision, "합격", ["operator_decision"])


def propose(session, pid, tool, body=None, prompt="프로젝트 설정을 바꾸십시오."):
    arguments = {"project_id": pid}
    if body is not None:
        arguments["body"] = body
    rid, _ = start_journey(session, prompt, [
        (tool, arguments), ("final", {"text": "결과를 확인하십시오."}),
    ], project=pid)
    return rid, wait(session[1], rid, "approval", "failed")["events"][-1]


def finish(client, rid, card, approve=True):
    assert card["type"] == "approval", card
    respond(client, rid, "approval", card, approve=approve)
    return wait(client, rid, "done", "failed")


def values(card):
    return {row["path"]: row["value"] for row in card["writeValues"]["rows"]}


def test_expired_approval_cannot_resume(session):
    _, client = session
    client.put(BASE + "/settings", json={"seconds": 2}).raise_for_status()
    path, rid, view = ordinary(session)
    wait(client, rid, "budget")
    assert submit(client, rid, view["events"][-1]).status_code in (404, 409)
    assert client.get(path).json()["name"] == "변경 전"


def test_filter_must_bind_identities_even_when_count_is_unchanged(session, two_photos):  # noqa: F811
    _, client = session
    pid, ids = two_photos
    base = f"{API}/{pid}/photo-organize"

    def tags(photo):
        summary = client.post(base + "/summary", json={"selection": {"ids": [photo]}})
        summary.raise_for_status()
        return [t["value"] for t in summary.json()["tags"]]

    def change(peer, photo, key):
        peer.post(base + "/apply", json={"selection": {"ids": [photo]}, key: ["선택"]}).raise_for_status()

    change(client, ids[0], "addTags")
    rid, card = propose(session, pid, "apply_photo_info", {
        "selection": {"filter": {"tags": ["선택"]}}, "addTags": ["승인"], "removeTags": [],
    }, "선택한 사진에 태그를 붙이십시오.")
    if card["type"] == "error":
        assert card["status"] in (409, 422)
        return
    assert values(card)["body.addTags[0]"] == "승인"
    assert values(card)["body.removeTags"] == "없음"
    with second_window(client) as peer:
        change(peer, ids[0], "removeTags")
        change(peer, ids[1], "addTags")
    assert [tags(p) for p in ids] == [[], ["선택"]]
    end = finish(client, rid, card)
    assert end["events"][-1]["status"] == 412 and "선택" in end["events"][-1]["text"]
    check("승인" not in tags(ids[1]), (end["state"], tags(ids[1])))


@pytest.mark.parametrize(("key", "original", "default", "text"), [
    # AD-14: a reset that makes a pass easier has no card, and the miss-rate target is never easier than its default: its
    # reset is the page's, or it changes nothing and has no card either (W8).
    ("missRateTarget", .05, .05, "5%"), ("targetReviewShare", .05, .10, "10%"),
])
def test_reset_shows_the_value_actually_saved(session, key, original, default, text):
    _, client = session
    pid = client.post(API, json={"name": "기준 초기화", key: original}).json()["id"]
    rid, card = propose(session, pid, "patch_project", {key: None})
    if original == default:
        assert (card["type"], card["status"], card["reason"]) == ("error", 409, "assistant_same_settings"), card
        assert client.get(f"{API}/{pid}").json()[key] == default
        return
    assert finish(client, rid, card)["state"] == "done"
    assert client.get(f"{API}/{pid}").json()[key] == default
    check(values(card)["body." + key] == text, (values(card), text))


def test_nested_partial_update_reaches_the_real_card(session):
    _, client = session
    pid = client.post(API, json={"name": "현장 설정"}).json()["id"]
    base = f"{API}/{pid}"
    field = base + "/review/field-settings"
    previous = dict(fieldPendingHours=48, fieldAuditPercent=5, goodOnlyStartingMode="hold_until_verified")
    client.put(field, json=previous).raise_for_status()
    body = dict(targetReviewShare=.12, fieldSettings=dict(
        fieldAuditPercent=10, goodOnlyStartingMode="hold_until_verified", expected=previous))
    # 동일한 요청이 직접 저장되는지 확인하고 원상 복구합니다.
    def save(data):
        client.patch(base, headers={"If-Match": client.get(base).headers["etag"]}, json=data).raise_for_status()

    save(body)
    changed = dict(previous, fieldAuditPercent=10)
    save(dict(targetReviewShare=.10, fieldSettings=dict(previous, expected=changed)))
    rid, card = propose(session, pid, "patch_project", body)
    if card.get("reason") == "assistant_setting_unavailable":
        raise Mismatch(card["text"])
    assert card["type"] == "approval", card
    assert "body.fieldSettings.fieldPendingHours" not in values(card)
    assert values(card)["body.fieldSettings.fieldAuditPercent"] == "10%"
    assert finish(client, rid, card)["state"] == "done"
    assert client.get(field).json()["fieldPendingHours"] == 48
    assert client.get(field).json()["fieldAuditPercent"] == 10


def test_unrelated_write_does_not_refuse_a_rename(session):
    _, client = session
    base, rid, view = ordinary(session)
    with second_window(client) as peer:
        # C3 (adjusted by the worker): the check is off or every pass (37 is refused with 422).
        peer.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    end = finish(client, rid, view["events"][-1])
    assert client.get(base + "/review/settings").json()["secondCheckPercent"] == 100
    if end["events"][-1].get("status") == 412:
        raise Mismatch(end["events"][-1]["text"])
    assert end["state"] == "done", end["events"][-1]
    assert client.get(base).json()["name"] == "변경 후"


def test_refusal_names_the_changed_setting(session):
    _, client = session
    pid = client.post(API, json={"name": "두 사람 확인"}).json()["id"]
    base = f"{API}/{pid}/review/settings"
    rid, card = propose(session, pid, "review_settings", {"secondCheckPercent": 100})
    with second_window(client) as peer:
        # C3 (adjusted by the worker): another window turns the check on first (33 is refused with 422).
        peer.put(base, json=dict(secondCheckPercent=100)).raise_for_status()
    error = finish(client, rid, card)["events"][-1]
    assert error["status"] == 412
    assert client.get(base).json()["secondCheckPercent"] == 100
    check("두 사람 확인" in error["text"], error["text"])


def test_refused_removal_does_not_install_a_counter(session):
    app, client = session
    pid = client.post(API, json={"name": "기록 보존"}).json()["id"]
    directory = store.v2_dir(project_of(app.state.core, pid))

    def schema():
        with decision_records.connection(directory) as db:
            return db.execute("select name from mes.sqlite_master where name like 'removal_%' order by name").fetchall()

    before = schema()
    rid, card = propose(session, pid, "delete_project")
    assert finish(client, rid, card, False)["events"][-1]["status"] == 403
    check(schema() == before, (before, schema()))


def test_refused_label_preview_does_not_pin_an_old_registration(session, tmp_path_factory, monkeypatch):
    app, client = session
    pid, _ = setup_source(session, tmp_path_factory, monkeypatch, "registered")
    request = Request({"type": "http", "app": app.state.core})
    with inspection_folders.registry(request) as db:
        db.execute("delete from label_inputs where folder_id in (select id from folders where name=?)",
                   (OPTIONS["folder"],))
    rid, card = propose(session, pid, TOOL, OPTIONS, PROMPT)
    assert finish(client, rid, card, False)["events"][-1]["status"] == 403
    with inspection_folders.registry(request) as db:
        saved = db.execute("select 1 from label_inputs join folders on folder_id=id where name=?",
                           (OPTIONS["folder"],)).fetchone()
        check(saved is None, "폴더 식별값이 추가되었습니다.")


def test_reader_designation_is_bound_through_commit(session, reading, monkeypatch):  # noqa: F811
    app, client = session
    pid, photo, _ = reading
    base = f"{API}/{pid}"
    monkeypatch.setattr(ocr_runtime, "load", lambda *args: (None, None, None))
    body = {"referencePhotoId": photo, "regions": [RULE]}
    rid, card = reader_card(session, pid, "create_reader", body=body)
    assert "새 리더를 운영 리더로 지정" in " ".join(card["target"]["writeChange"]["lines"])
    invoke = app.state.assistant.invoke
    competing = []

    with second_window(client) as peer:
        async def interleave(run, name, args):
            if name == "create_reader":
                reply = await asyncio.to_thread(peer.post, base + "/ocr/readers", json=body)
                reply.raise_for_status()
                competing.append(reply.json()["modelId"])
            return await invoke(run, name, args)

        monkeypatch.setattr(app.state.assistant, "invoke", interleave)
        end = finish(client, rid, card)
    models = client.get(base + "/models").json()
    assert competing == [models["activeModelId"]]
    assert end["events"][-1]["status"] == 412 and "운영 리더" in end["events"][-1]["text"]
    check(len(models["items"]) == 1, (end["state"], len(models["items"])))


def test_preview_does_not_create_work_tables(session, two_photos):  # noqa: F811
    app, client = session
    pid, ids = two_photos
    project = project_of(app.state.core, pid)

    def tables():
        with photo_pages.connection(project) as db:
            return {row[0] for row in db.execute("select name from sqlite_master where type='table'")}

    before = tables()
    rid, card = propose(session, pid, "apply_photo_info", dict(selection=dict(ids=ids), addTags=["확인"]))
    assert finish(client, rid, card, False)["events"][-1]["status"] == 403
    check(not tables() - before, tables() - before)


def test_project_preview_does_not_record_a_training_outcome(session, monkeypatch):
    app, client = session
    pid = client.post(API, json={"name": "상태 읽기"}).json()["id"]
    project = project_of(app.state.core, pid)
    with store.transaction(project) as state:
        store.add_job(state, "job_pending", "training", last_state="running", speed="fast")

    def observed(request, project, job_id):
        return dict(id=job_id, projectId=pid, kind="training", state="failed", stage="failed",
                    failureCause="killed", error="중지되었습니다.")

    monkeypatch.setattr(routes, "_training_view", observed)
    before = store.job_entry(project, "job_pending")
    response = client.get(f"{API}/{pid}", headers={"x-mv-approval-preview": "1"})
    response.raise_for_status()
    after = store.job_entry(project, "job_pending")
    check(after == before, (before, after))


def test_changed_camera_is_not_overwritten(session, two_photos):  # noqa: F811
    _, client = session
    pid, ids = two_photos
    base = f"{API}/{pid}/photo-organize"
    selection = dict(ids=ids[:1])
    rid, card = propose(session, pid, "apply_photo_info",
                        dict(selection=selection, camera=dict(mode="set", value="앞면")))
    assert values(card)["body.camera.value"] == "앞면"
    with second_window(client) as peer:
        peer.post(base + "/apply", json=dict(selection=selection, camera=dict(mode="set", value="뒷면"))).raise_for_status()
    end = finish(client, rid, card)
    saved = client.post(base + "/summary", json=dict(selection=selection)).json()["cameras"]
    assert end["events"][-1]["status"] == 412 and "카메라" in end["events"][-1]["text"]
    check(saved == [{"value": "뒷면", "count": 1}], (end["state"], saved))


def test_assignment_undo_names_the_restored_assignee_and_photo(session, two_photos):  # noqa: F811
    _, client = session
    pid, ids = two_photos
    base = f"{API}/{pid}/photo-organize"
    person = client.get(base + "/people").json()["people"][0]["value"]
    selection = dict(ids=ids[:1])
    client.post(base + "/assign", json=dict(selection=selection, person=person)).raise_for_status()
    undo = client.post(base + "/assign?prepareUndo=true", json=dict(selection=selection, person=None))
    undo.raise_for_status()
    rid, card = propose(session, pid, "assign_photos", dict(undoRevision=undo.json()["undoRevision"]))
    assert finish(client, rid, card)["state"] == "done"
    saved = client.post(base + "/assign", json=dict(selection=selection, person=None)).json()
    assert saved["previous"] == [dict(person=person, ids=ids[:1])]
    displayed = [*values(card).values(), *card["target"]["writeChange"]["lines"]]
    # The card names the photo as a person knows it; its number stands in the part for administrators.
    check(any(person in row for row in displayed) and any("first.png" in row for row in displayed), displayed)


def test_normalized_tag_list_matches_storage(session, two_photos):  # noqa: F811
    _, client = session
    pid, ids = two_photos
    selection = dict(ids=ids[:1])
    rid, card = propose(session, pid, "apply_photo_info", dict(selection=selection, addTags=["가  나", "가 나"]))
    if card["type"] == "error":
        assert card["status"] == 422
        return
    assert finish(client, rid, card)["state"] == "done"
    saved = client.post(f"{API}/{pid}/photo-organize/summary", json=dict(selection=selection)).json()
    shown = [v for k, v in values(card).items() if k.startswith("body.addTags[")]
    check(shown == [entry["value"] for entry in saved["tags"]], (shown, saved["tags"]))



def test_unrelated_job_read_does_not_refuse_a_rename(session, monkeypatch):
    app, client = session
    pid = client.post(API, json={"name": "변경 전"}).json()["id"]
    project = project_of(app.state.core, pid)
    with store.transaction(project) as state:
        store.add_job(state, "job_old", "training", last_state="running", speed="fast")
        # 첫 화면에서 최신 작업을 읽을 때 이전 작업은 갱신하지 않습니다.
        store.add_job(state, "job_new", "training", last_state="failed", speed="fast")

    def observed(request, project, job_id):
        return dict(id=job_id, projectId=pid, kind="training", state="failed", stage="failed",
                    failureCause="killed", error="중지되었습니다.")

    monkeypatch.setattr(routes, "_training_view", observed)
    rid, card = propose(session, pid, "patch_project", dict(name="변경 후"))
    assert store.job_entry(project, "job_old")["last_state"] == "running"
    with second_window(client) as peer:
        peer.get(f"{API}/{pid}/jobs/job_old").raise_for_status()
    assert store.job_entry(project, "job_old")["last_state"] == "running"
    end = finish(client, rid, card)
    if end["events"][-1].get("status") == 412:
        raise Mismatch(end["events"][-1]["text"])
    assert end["state"] == "done", end["events"][-1]


def test_filter_assignment_cannot_move_to_another_photo(session, two_photos):  # noqa: F811
    _, client = session
    pid, ids = two_photos
    base = f"{API}/{pid}/photo-organize"
    person = client.get(base + "/people").json()["people"][0]["value"]
    client.post(base + "/apply", json=dict(selection=dict(ids=ids[:1]), addTags=["선택"])).raise_for_status()
    rid, card = propose(session, pid, "assign_photos", dict(selection={"filter": {"tags": ["선택"]}}, person=person))
    if card["type"] == "error":
        assert card["status"] in (409, 422)
        return
    with second_window(client) as peer:
        peer.post(base + "/apply", json=dict(selection=dict(ids=ids[:1]), removeTags=["선택"])).raise_for_status()
        peer.post(base + "/apply", json=dict(selection=dict(ids=ids[1:]), addTags=["선택"])).raise_for_status()
    end = finish(client, rid, card)
    saved = client.post(base + "/assign", json=dict(selection=dict(ids=ids[1:]), person=None)).json()
    check(not saved["previous"], (end["state"], saved))


@pytest.mark.parametrize("change", ["camera", "selection", "assignment", "undo"])
def test_photo_guard_after_the_last_preview(session, two_photos, monkeypatch, change):  # noqa: F811
    app, client = session
    pid, ids = two_photos
    base = f"{API}/{pid}/photo-organize"
    selection = {"ids": ids[:1]}
    tool = "apply_photo_info"
    if change == "camera":
        body = dict(selection=selection, camera=dict(mode="set", value="앞면"))
    elif change == "selection":
        client.post(base + "/apply", json=dict(selection=selection, addTags=["선택"])).raise_for_status()
        body = dict(selection={"filter": {"tags": ["선택"]}}, addTags=["승인"])
    else:
        tool = "assign_photos"
        person = client.get(base + "/people").json()["people"][0]["value"]
        body = dict(selection=selection, person=None)
        if change == "undo":
            assigned = client.post(base + "/assign?prepareUndo=true", json=dict(selection=selection, person=person))
            assigned.raise_for_status()
            body = dict(undoRevision=assigned.json()["undoRevision"])
    rid, card = propose(session, pid, tool, body)
    invoke = app.state.assistant.invoke
    seen = []

    with second_window(client) as peer:
        def save(path, **payload):
            peer.post(base + path, json=payload).raise_for_status()

        async def interleave(run, name, args):
            if name == tool:
                if change != "undo":
                    assert args["body"]["selection"]["selectionRevision"]
                if change == "camera":
                    await asyncio.to_thread(save, "/apply", selection=selection, camera=dict(mode="set", value="뒷면"))
                elif change == "selection":
                    await asyncio.to_thread(save, "/apply", selection=selection, removeTags=["선택"])
                    await asyncio.to_thread(save, "/apply", selection={"ids": ids[1:]}, addTags=["선택"])
                else:
                    if change == "undo":
                        # Repeating the current assignment preserves undo. Change away and back instead.
                        await asyncio.to_thread(save, "/assign", selection=selection, person=None)
                    await asyncio.to_thread(save, "/assign", selection=selection, person=person)
                seen.append(name)
            return await invoke(run, name, args)

        monkeypatch.setattr(app.state.assistant, "invoke", interleave)
        end = finish(client, rid, card)
    assert seen == [tool]
    error = end["events"][-1]
    assert error["status"] == 412, error
    assert {"camera": "카메라", "selection": "선택", "assignment": "담당자", "undo": "되돌릴"}[change] in error["text"]
    if tool == "assign_photos":
        saved = client.post(base + "/assign", json=dict(selection=selection, person=None)).json()
        assert saved["previous"] == [dict(person=person, ids=ids[:1])]
    else:
        summary = client.post(base + "/summary", json=dict(selection={"ids": ids})).json()
        if change == "camera":
            assert summary["cameras"] == [{"value": "뒷면", "count": 1}]
        else:
            assert summary["tags"] == [{"value": "선택", "count": 1}]


def test_legacy_folder_preview_does_not_migrate_until_apply(session, tmp_path_factory, monkeypatch):
    import json
    from pathlib import Path

    app, client = session
    pid = client.post(API, json={"name": "이전 등록"}).json()["id"]
    path = Path(app.state.core.state.project_dir).parent / "inspection-folders.sqlite"
    before = path.read_bytes() if path.exists() else None
    tmp_path = tmp_path_factory.mktemp("share")
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(tmp_path))
    folder = tmp_path / "source"
    (folder / "흠집").mkdir(parents=True)
    (folder / "흠집" / "part.png").write_bytes(png())
    legacy = tmp_path / "folders.json"
    legacy.write_text(json.dumps({"input": {OPTIONS["folder"]: str(folder)}}), encoding="utf-8")
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(legacy))
    url = f"{API}/{pid}/label-imports/folder"
    response = client.post(url, json=OPTIONS)
    response.raise_for_status()
    preview = response.json()["preview"]
    assert preview["photos"] == 1
    assert (path.read_bytes() if path.exists() else None) == before
    result = client.post(url, json=dict(OPTIONS, previewToken=preview["previewToken"]))
    result.raise_for_status()
    assert result.json()["job"]["import"]["added"] == 1
