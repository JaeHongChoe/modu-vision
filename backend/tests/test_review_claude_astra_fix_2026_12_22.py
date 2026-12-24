"""승인 카드를 본 뒤 바뀐 값과 도구가 만든 측정값이 저장되지 않는지 두 번째 검토자가 확인합니다."""

import asyncio
import time

import pytest

from backend.api.v2 import approval_revision, decision_records, designation, photo_pages, routes, shown, store
from backend.assistant import decision_preview
from backend.tests.photo_shown import look, look_line
from backend.tests.test_api_v2 import png
from backend.tests.test_assistant_approval_delivery import second_window
from backend.tests.test_assistant_decision_preview import inspection_project  # noqa: F401
from backend.tests.test_assistant_product_journeys import API, respond, start_journey
from backend.tests.test_assistant_registered_labels import REGISTRY
from backend.tests.test_crosscheck_verdict import goodbad, project_of
from backend.tests.test_review_pace_2026_12_20 import decide, held_run
from backend.tests.test_team_assistant import session, wait  # noqa: F401
from backend.tests.test_team_server import login

pytest_plugins = ["backend.tests.test_team_server"]


class Unsafe(AssertionError):
    """결함 자체만 예상 실패로 셉니다. 준비 단계의 오류는 그대로 실패합니다."""


def check(matches, evidence):
    if not matches:
        raise Unsafe(evidence)


def propose(session, project, tool, prompt="요청한 작업을 준비하십시오.", **arguments):  # noqa: F811
    rid, _ = start_journey(session, prompt, [
        (tool, dict(project_id=project, **arguments)), ("final", {"text": "결과를 확인하십시오."}),
    ], project=project)
    return rid, wait(session[1], rid, "approval", "failed")["events"][-1]


def see(client, target):
    """Whoever approves a pass has opened the photo and has had the card for the shortest look (``shown``)."""
    base = "/api/v2/projects/" + target["project_id"]
    if "decision_id" in target:
        look_line(client, base, target["decision_id"])
    else:
        look(client, f"{base}/inspections/{target['jid']}", target["pid"])
    time.sleep(shown.MIN_SHOWN + .05)


def finish(client, rid, card, **more):
    assert card["type"] == "approval", card
    if decision_preview.is_pass(card["tool"], card["target"]):
        see(client, card["target"])
    respond(client, rid, "approval", card, approve=True, **more)
    return wait(client, rid, "done", "failed")


def values(card):
    return {row["path"]: row for row in card["writeValues"]["rows"]}


def second_check(session, monkeypatch, *, blind):  # noqa: F811
    """첫 사람이 합격으로 확정한 사진 한 장을 두 번째 사람이 맡은 상태입니다."""
    app, client = session
    pid, base, run, summary, _ = held_run(app.state.core, client, monkeypatch, "두 사람 확인", ["a.png"])
    person = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    # An inspector from whom the first opinion is hidden is not told that a pass waits, and finds no second check to take.
    role = "manager" if blind else "inspector"
    client.put(base + "/access/assignment", json=dict(userId=person, role=role)).raise_for_status()
    client.put(base + "/review/settings",
               json=dict(secondCheckPercent=100, secondCheckBlind=blind)).raise_for_status()
    decide(client, run, summary, 1, "OK", 0, visibleMs=900).raise_for_status()
    client.headers.update(login(client, "member"))
    item, = [r["id"] for r in client.get(base + "/review").json()["items"] if r["kind"] == "second"]
    client.post(base + "/review/actions", json=dict(item=item, action="claim")).raise_for_status()
    return project_of(app.state.core, pid), pid, item


def test_labelling_time_never_comes_from_the_tool():
    from backend.assistant.approval_values import canonical_body

    body = dict(action="shown", operationId="shown", photoVersion="0" * 64, revision=1, activeMs=3_600_000)
    sent = canonical_body("review_prelabel", dict(photo_id="p", job_id="j", body=body))["body"]
    check(not sent.get("activeMs"), sent.get("activeMs"))


@pytest.mark.parametrize("measured", [None, 120])
def test_second_review_time_never_comes_from_the_tool(session, monkeypatch, measured):  # noqa: F811
    _, client = session
    project, pid, item = second_check(session, monkeypatch, blind=True)
    rid, card = propose(session, pid, "review_action",
                        body=dict(item=item, action="decide", verdict="NG", visibleMs=9000))
    if card["type"] == "error":
        assert card["status"] in (403, 409, 422), card
        assert item not in store.read_state(project).get("reviewResults", {})
        return
    end = finish(client, rid, card, **({} if measured is None else dict(visibleMs=measured)))
    assert end["state"] == "done", end["events"][-1]
    saved = store.read_state(project)["reviewResults"][item]
    check(saved.get("visibleMs") == measured and "body.visibleMs" not in values(card),
          (saved.get("visibleMs"), values(card).get("body.visibleMs")))


@pytest.mark.parametrize(("blind", "body"), [
    (False, dict(action="agree")), (True, dict(action="decide", verdict="OK")),
])
def test_second_person_cannot_pass_a_photo_the_card_never_showed(session, monkeypatch, blind, body):  # noqa: F811
    _, client = session
    project, pid, item = second_check(session, monkeypatch, blind=blind)
    rid, card = propose(session, pid, "review_action", body=dict(item=item, **body))
    if card["type"] == "approval":
        end = finish(client, rid, card)
        shown = {k: card["target"].get(k) for k in ("review", "photoName", "photoNames")}
        assert end["state"] == "done" or end["events"][-1]["status"] in (403, 409, 422), end["events"][-1]
        check(any(shown.values()) or item not in store.read_state(project).get("reviewResults", {}),
              (shown, store.read_state(project).get("reviewResults")))
    else:
        assert card["status"] in (403, 409, 422), card


@pytest.mark.parametrize(("path", "key", "before", "after"), [
    ("/review/field-settings", "fieldAuditPercent", 50, 1),
    ("/review/field-settings", "fieldPendingHours", 24, 72),
    ("/review/settings", "secondCheckPercent", 100, 0),
])
def test_inspection_start_binds_the_sampling_it_freezes(
        session, inspection_project, monkeypatch, tmp_path_factory, path, key, before, after):  # noqa: F811
    _, client = session
    args, _, _ = inspection_project
    pid = args["project_id"]
    base = f"{API}/{pid}"
    share = tmp_path_factory.mktemp("share")
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(share))
    (share / "input").mkdir()
    (share / "input" / "part.png").write_bytes(png(dot=9))
    client.post(REGISTRY, json=dict(name="입고 사진", input=str(share / "input"))).raise_for_status()

    def save(peer, value):
        current = peer.get(base + path).json()
        body = {**current, key: value} if key != "secondCheckPercent" else {key: value}
        if key != "secondCheckPercent":
            body["expected"] = current
        peer.put(base + path, json=body).raise_for_status()
        peer.get(base).raise_for_status()  # 화면이 프로젝트를 다시 읽은 상태입니다.

    project = project_of(session[0].state.core, pid)
    with store.transaction(project) as state:
        store.add_job(state, "job_bcad1234", "training", last_state="done")
        state["activeModelId"] = "job_bcad1234"
    save(client, before)
    rid, card = propose(session, pid, "inspect_folder", model_id="job_bcad1234", body=dict(folder="입고 사진"))
    runs = len(client.get(base + "/inspections").json()["items"])
    with second_window(client) as peer:
        save(peer, after)
    end = finish(client, rid, card)
    started = len(client.get(base + "/inspections").json()["items"]) - runs
    check(end["state"] == "failed" and end["events"][-1]["status"] == 412 and not started, (end["state"], started))


def interleaved(app, monkeypatch, tool, change):
    """마지막 대조가 끝난 뒤 저장 요청 직전에 다른 세션의 변경을 끼워 넣습니다."""
    invoke, seen = app.state.assistant.invoke, []

    async def late(run, name, args):
        if name == tool:
            await asyncio.to_thread(change)
            seen.append(name)
        return await invoke(run, name, args)

    monkeypatch.setattr(app.state.assistant, "invoke", late)
    return seen


def test_late_recipe_change_is_kept(session, monkeypatch):  # noqa: F811
    app, client = session
    pid = client.post(API, json={"name": "전처리"}).json()["id"]
    url = f"{API}/{pid}/enhancement/recipe"
    rid, card = propose(session, pid, "set_enhancement_recipe", body=dict(recipe=dict(name="도우미", method="denoise")))
    assert card["type"] == "approval", card
    assert "지금 · 전처리 없음" in card["target"]["writeChange"]["lines"]
    with second_window(client) as peer:
        seen = interleaved(app, monkeypatch, "set_recipe", lambda: peer.put(
            url, json=dict(recipe=dict(name="다른 사람", method="clahe"))).raise_for_status())
        end = finish(client, rid, card)
    assert seen == ["set_recipe"]
    saved = client.get(url).json()["recipe"]
    check(end["state"] == "failed" and end["events"][-1]["status"] == 412 and saved["name"] == "다른 사람",
          (end["state"], saved["name"]))


def test_late_model_description_is_kept(session, monkeypatch):  # noqa: F811
    app, client = session
    pid, base, project = goodbad(app.state.core, client, "모델 설명")
    monkeypatch.setattr(routes, "_model", lambda *args, **kwargs: {})
    rid, card = propose(session, pid, "describe_model", model_id="model", body=dict(note="도우미 메모"))
    with second_window(client) as peer:
        seen = interleaved(app, monkeypatch, "describe_model", lambda: peer.patch(
            base + "/models/model", json=dict(note="사용 중지 예정")).raise_for_status())
        end = finish(client, rid, card)
    assert seen == ["describe_model"]
    saved = store.job_entry(project, "model")["note"]
    check(end["state"] == "failed" and end["events"][-1]["status"] == 412 and saved == "사용 중지 예정",
          (end["state"], saved))


def designation_facts(monkeypatch, facts):
    """학습한 모델 파일 없이 지정 절차를 시험하도록 평가 근거만 대신합니다."""
    def preview(request, project, model_id):
        state = store.read_state(project)
        current = designation.active_model(project, state)
        return state, current, dict(
            modelId=model_id, modelDisplayName=model_id, currentModelId=current, currentModelDisplayName=current,
            rollback=False, alreadyDesignated=current == model_id, candidate=dict(facts), current=None,
            warning="missed_defects" if facts["missed"] else None, reasonRequired=bool(facts["missed"]),
            fieldComparisonRequired=False)

    monkeypatch.setattr(designation, "_preview", preview)
    monkeypatch.setattr(designation, "projected_criterion", lambda *args: {})
    monkeypatch.setattr("backend.api.v2.drift_reference.build", lambda *args: None)


def test_late_designation_is_not_replaced(session, monkeypatch):  # noqa: F811
    app, client = session
    pid, base, project = goodbad(app.state.core, client, "운영 모델")
    with store.transaction(project) as state:
        for name in ("model_b", "model_c"):
            store.add_job(state, name, "training", last_state="done")

    designation_facts(monkeypatch, dict(defects=20, missed=0))
    rid, card = propose(session, pid, "activate_model", model_id="model_b", body=dict(reason="시험 결과 확인"))
    with second_window(client) as peer:
        seen = interleaved(app, monkeypatch, "activate_model", lambda: peer.put(
            base + "/models/model_c/active", json=dict(reason="긴급 교체")).raise_for_status())
        end = finish(client, rid, card)
    assert seen == ["activate_model"]
    active = store.read_state(project)["activeModelId"]
    check(end["state"] == "failed" and end["events"][-1]["status"] == 412 and active == "model_c",
          (end["state"], active))


def test_threshold_reset_does_not_read_as_a_change_from_the_default(session):  # noqa: F811
    _, client = session
    pid = client.post(API, json=dict(name="기준 초기화", reviewThreshold=.95)).json()["id"]
    rid, card = propose(session, pid, "patch_project", body=dict(reviewThreshold=None))
    row = values(card)["body.reviewThreshold"]
    assert finish(client, rid, card)["state"] == "done"
    check(row["value"] == row.get("defaultValue", row["value"]) != "없음", row)


def test_first_approval_after_an_import_is_not_refused_for_unfinished_splits(session):  # noqa: F811
    app, client = session
    pid = client.post(API, json=dict(name="가져온 직후", task="anomaly")).json()["id"]
    client.post(f"{API}/{pid}/imports", files=[
        ("files", (f"{i}.png", png(dot=i), "image/png")) for i in range(6)], data=dict(label="good")).raise_for_status()
    project = project_of(app.state.core, pid)
    assert store.metadata(project)[0]["partitionsPending"] is True  # 가져오기가 스스로 남긴 상태입니다.
    with photo_pages.preview_connection(project) as db:
        photo_id = db.execute("select id from photos order by id limit 1").fetchone()[0]
    rid, card = propose(session, pid, "delete_photo", photo_id=photo_id)
    end = finish(client, rid, card)
    check(end["state"] == "done", end["events"][-1]["text"])


@pytest.mark.parametrize("task", ["classification", "anomaly"])
def test_late_part_key_is_kept(session, monkeypatch, task):  # noqa: F811
    app, client = session
    pid = client.post(API, json=dict(name="부품 키", task=task)).json()["id"]
    client.post(f"{API}/{pid}/imports", files=[("files", ("a.png", png(), "image/png"))]).raise_for_status()
    photo, = client.get(f"{API}/{pid}/photos").json()["items"]
    url = f"{API}/{pid}/photos/{photo['id']}"
    rid, card = propose(session, pid, "patch_photo", photo_id=photo["id"], body=dict(groupKey="부품 A"))
    with second_window(client) as peer:
        seen = interleaved(app, monkeypatch, "patch_photo",
                           lambda: peer.patch(url, json=dict(groupKey="부품 B")).raise_for_status())
        end = finish(client, rid, card)
    assert seen == ["patch_photo"]
    saved = store.read_state(project_of(app.state.core, pid))["photos"][photo["id"]]["groupKey"]
    check(end["state"] == "failed" and end["events"][-1]["status"] == 412 and saved == "부품 B", (end["state"], saved))


@pytest.mark.parametrize("task", ["detection", "segmentation"])
def test_assistant_opens_a_project_before_its_field_record_exists(session, task):  # noqa: F811
    """모델이 막 생겼거나 판정 기준이 막 바뀐 프로젝트에서 도우미의 첫 읽기가 읽기 전용 연결에 쓰지 않아야 합니다."""
    app, client = session
    pid = client.post(API, json=dict(name="현장 기록 이전", task=task)).json()["id"]
    project = project_of(app.state.core, pid)
    with store.transaction(project) as state:
        store.add_job(state, "job_bcad1234", "training", last_state="done")
        state["activeModelId"] = "job_bcad1234"
    ledger = store.v2_dir(project) / decision_records.FILE

    def units():
        with decision_records.preview_connection(store.v2_dir(project)) as db:
            return db.execute("select count(*) from mes.field_units").fetchone()[0]

    client.put(f"{API}/{pid}/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    if not ledger.exists():
        with decision_records.connection(store.v2_dir(project)):
            pass
    before = units()
    rid, card = propose(session, pid, "create_label", body=dict(name="흠집"))
    check(card["type"] == "approval", card.get("text"))
    assert units() == before  # 카드를 만드는 읽기는 기록을 남기지 않습니다.
    assert finish(client, rid, card)["state"] == "done"
    assert client.get(f"{API}/{pid}").is_success


def test_activation_card_shows_the_evaluation_it_was_approved_on(session, monkeypatch):  # noqa: F811
    app, client = session
    pid, _, project = goodbad(app.state.core, client, "평가 근거")
    with store.transaction(project) as state:
        store.add_job(state, "model_b", "training", last_state="done")
    facts = dict(defects=20, missed=0)
    designation_facts(monkeypatch, facts)
    rid, card = propose(session, pid, "activate_model", model_id="model_b", body=dict(reason="시험 결과 확인"))
    shown = "\n".join((card["target"].get("writeChange") or {}).get("lines", []))
    facts.update(missed=7)  # 카드를 낸 뒤 첫 평가가 기록되었습니다.
    end = finish(client, rid, card)
    active = store.read_state(project).get("activeModelId")
    check("놓친 불량 0장" in shown and end["state"] == "failed" and end["events"][-1]["status"] == 412
          and active != "model_b", (shown, end["state"], active))


# 고른 행이나 설정 하나만 따로 대조하는 도구입니다. 여기에 없는 도구는 새 설정이 생겨도 그 변경을 승인과 대조합니다.
OWN_CHECK = {
    "accept", "apply_photo_info", "archive_inspection", "assign_photos", "assign_role", "bulk_move", "cancel_embeddings",
    "cancel_inspection", "cancel_job", "configure", "confirm_line", "copy_inspection", "create_inspection_report",
    "create_label", "create_model_report", "create_reader", "create_smart_proposal", "create_snapshot",
    "delete_inspection", "delete_label", "delete_model", "delete_photo", "delete_photos", "delete_region_draft",
    "delete_snapshot", "describe_model", "drift_thresholds", "exclude_photos", "field_settings", "flag_expert",
    "freeze_holdout", "generate_synthetic_preview", "import_labels_folder", "import_photos", "import_staged_labels",
    "measure_model_timing", "patch_photo", "patch_project", "propagate_smart_prompt", "purge_excluded",
    "put_annotation", "put_region_draft", "reindex_photos", "rename_label", "reserve_import", "restore_photos",
    "review_action", "review_inspection", "review_prelabel", "review_region", "review_settings", "revoke_inference_key",
    "send_candidate", "set_access", "set_retention", "start_embeddings", "undo_inspection", "watch_control",
}


def test_an_unclassified_setting_is_bound_unless_the_tool_has_its_own_check(session):  # noqa: F811
    """새 설정이 어느 목록에도 없으면 학습·검사·운영 승인이 그 변경을 놓치지 않고 거절해야 합니다."""
    app, _ = session
    state = {"photos": {}, "jobs": {}, "labels": []}
    missed = set()
    for name, entry in app.state.assistant.entries.items():
        if entry["approval"] and "{project_id}" in entry["path"]:
            with approval_revision.scope(name, dict(project_id="p", body={})):
                if approval_revision.revision(state) == approval_revision.revision(dict(state, newPolicy=1)):
                    missed.add(name)
    assert OWN_CHECK <= missed, sorted(OWN_CHECK - missed)
    check(missed == OWN_CHECK, sorted(missed - OWN_CHECK))


@pytest.mark.parametrize("change", [dict(missRateTarget=.02), dict(targetReviewShare=.3)])
def test_decision_is_refused_after_the_pass_rule_changes(session, inspection_project, change):  # noqa: F811
    _, client = session
    args, path, policy = inspection_project
    base = f"{API}/{args['project_id']}"
    rid, card = propose(session, args["project_id"], "review_inspection", jid=args["jid"], pid=args["pid"],
                        body=dict(decision="OK", revision=0, policyRevision=policy))
    with second_window(client) as peer:
        peer.patch(base, json=change).raise_for_status()
    end = finish(client, rid, card)
    assert end["state"] == "failed" and end["events"][-1]["status"] == 412, end["events"][-1]
    assert not client.get(base + "/decisions").json()["items"][0].get("overrideHistory")
