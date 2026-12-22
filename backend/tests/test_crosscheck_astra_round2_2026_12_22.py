"""카드 발급, 마지막 대조, 실제 저장 사이를 나누어 승인 결과를 검증합니다."""

import sqlite3
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

import pytest

from backend.api.v2 import decision_records, inspection, inspection_counts, photo_pages, routes, store
from backend.tests.test_api_v2 import png
from backend.tests.test_assistant_approval_delivery import second_window, submit
from backend.tests.test_assistant_decision_preview import inspection_project  # noqa: F401
from backend.tests.test_assistant_operation_preview import pair  # noqa: F401
from backend.tests.test_api_v2_prelabel import prelabel_project  # noqa: F401
from backend.tests.test_assistant_product_journeys import API, respond, start_journey
from backend.tests.test_crosscheck_verdict import goodbad, project_of
from backend.tests.test_review_claude_astra_fix_2026_12_22 import (
    designation_facts, finish, interleaved, propose, second_check, values,
)
from backend.tests.test_team_assistant import session, wait  # noqa: F401
from backend.tests.test_team_server import login

pytest_plugins = ["backend.tests.test_team_server"]


class Difference(AssertionError):
    """준비 오류나 무관한 실패는 예상 실패로 세지 않습니다."""


def require(condition, evidence):
    if not condition:
        raise Difference(evidence)


def decision(session, args, policy):
    return propose(session, args["project_id"], "review_inspection", jid=args["jid"], pid=args["pid"],
                   body=dict(decision="OK", revision=0, policyRevision=policy))


@pytest.mark.parametrize("change", ["rule", "sampling", "blind"])
def test_late_policy_cannot_release_photo(session, inspection_project, monkeypatch, change):
    app, client = session
    args, path, policy = inspection_project
    base = f"{API}/{args['project_id']}"
    url = base + "/review/settings"
    client.put(url, json=dict(secondCheckPercent=100, secondCheckBlind=True)).raise_for_status()
    rid, card = decision(session, args, policy)
    with second_window(client) as peer:
        def edit():
            if change == "rule":
                peer.patch(base, json=dict(missRateTarget=.01)).raise_for_status()
            else:
                peer.put(url, json=dict(secondCheckPercent=0 if change == "sampling" else 100,
                                        secondCheckBlind=change != "blind")).raise_for_status()

        seen = interleaved(app, monkeypatch, "review_inspection", edit)
        end = finish(client, rid, card, visibleMs=800)
    assert seen == ["review_inspection"]
    saved, = client.get(path + "/photos").json()["items"]
    if end["state"] == "done":
        assert saved["decision"] == "OK"
    require(saved["decision"] is None, (change, saved["decision"], saved.get("secondCheck")))
    assert end["events"][-1]["status"] in (409, 412)


def test_second_review_after_rule_change(session, monkeypatch):
    _, client = session
    project, pid, item = second_check(session, monkeypatch, blind=True)
    before = store.metadata(project)[0].get("passRuleRevision", 0)
    # 두 번째 의견은 도우미가 받지 않습니다(3차 규칙 3). 같은 도구의 담당 해제로 같은 대조를 확인합니다.
    _, refused = propose(session, pid, "review_action", body=dict(item=item, action="decide", verdict="NG"))
    assert refused["type"] == "error" and refused["status"] == 409, refused
    claims = store.metadata(project)[0]["reviewClaims"]
    rid, card = propose(session, pid, "review_action", body=dict(item=item, action="release"))
    with second_window(client) as peer:
        peer.patch(f"{API}/{pid}", json=dict(missRateTarget=.01)).raise_for_status()
    assert store.metadata(project)[0]["passRuleRevision"] > before
    end = finish(client, rid, card)
    saved = store.metadata(project)[0].get("reviewResults", {}).get(item)
    require(not saved, (end["state"], saved and saved["action"]))
    assert store.metadata(project)[0]["reviewClaims"] == claims
    assert end["events"][-1]["status"] in (409, 412)


def test_designation_round_trip_invalidates_decision(session, inspection_project, monkeypatch):
    app, client = session
    args, path, policy = inspection_project
    pid = args["project_id"]
    project = project_of(app.state.core, pid)
    models = ("job_bcad1234", "job_cdef5678")
    with store.transaction(project) as state:
        for model in models:
            store.add_job(state, model, "training", last_state="done")
    designation_facts(monkeypatch, dict(defects=20, missed=0))
    with second_window(client) as peer:
        def activate(model):
            peer.put(f"{API}/{pid}/models/{model}/active", json=dict(reason="평가 확인")).raise_for_status()

        activate(models[0])
        rid, card = decision(session, args, policy)
        activate(models[1])
        activate(models[0])
    history = store.metadata(project)[0]["designationHistory"]
    assert [entry["modelId"] for entry in history] == [*models, models[0]]
    end = finish(client, rid, card, visibleMs=800)
    saved, = client.get(path + "/photos").json()["items"]
    require(saved["decision"] is None, (end["state"], saved["decision"]))
    assert end["events"][-1]["status"] in (409, 412)


def test_current_rule_is_usable_after_model_hold(session, inspection_project):
    app, client = session
    args, path, old = inspection_project
    project = project_of(app.state.core, args["project_id"])
    with inspection.connection(inspection.home(project) / args["jid"]) as db:
        inspection_counts._hold(db, 1, None, False, modelInputIssue=True)
    latest = client.get(path).json()["policyRevision"]
    assert latest != old
    attempts = []
    for _ in range(2):
        rid, card = decision(session, args, latest)
        if card["type"] == "approval":
            assert finish(client, rid, card, visibleMs=800)["state"] == "done"
            return
        assert card["status"] == 412, card
        attempts.append(card["text"])
    client.post(path + "/photos/1/decision", json=dict(decision="OK", revision=0, policyRevision=latest,
                                                       visibleMs=800)).raise_for_status()
    raise Difference(attempts)


@pytest.mark.parametrize("when", ["before_recheck", "after_recheck"])
def test_designation_evidence_saved_as_reviewed(session, monkeypatch, when):
    app, client = session
    pid, _, project = goodbad(app.state.core, client, "지정 근거")
    with store.transaction(project) as state:
        store.add_job(state, "model_b", "training", last_state="done")
    facts = dict(defects=20, total=40, missed=0, split="val")
    designation_facts(monkeypatch, facts)
    rid, card = propose(session, pid, "activate_model", model_id="model_b", body=dict(reason="평가 확인"))
    shown = card["target"]["writeChange"]["lines"]
    assert any("놓친 불량 0장" in line for line in shown)
    if when == "before_recheck":
        facts.update(total=120, split="test")
    else:
        seen = interleaved(app, monkeypatch, "activate_model", lambda: facts.update(missed=7))
    end = finish(client, rid, card)
    if when == "after_recheck":
        assert seen == ["activate_model"]
    state = store.read_state(project)
    if state["activeModelId"] == "model_b":
        assert state["designationHistory"][-1]["validation"] == facts
        raise Difference((shown, facts))
    assert state["activeModelId"] == "model" and end["events"][-1]["status"] in (409, 412)


def detector(session):
    app, client = session
    pid = client.post(API, json=dict(name="검출 기준", task="detection", reviewThreshold=.9)).json()["id"]
    project = project_of(app.state.core, pid)
    with store.transaction(project) as state:
        store.add_job(state, "job_bcad1234", "training", last_state="done")
        state["activeModelId"] = "job_bcad1234"
    return pid, project


def test_reset_with_model_specific_threshold(session, monkeypatch):
    _, client = session
    pid, project = detector(session)
    folder = Path(project["models_dir"]) / "job_bcad1234"
    folder.mkdir()
    (folder / "model_meta.json").write_text('{"confidence": 0.25}', encoding="utf-8")
    monkeypatch.setattr(routes, "_evaluate", lambda *args: dict(validationScores=[], defaultThreshold=.25))
    rid, card = propose(session, pid, "patch_project", body=dict(reviewThreshold=None))
    row = values(card)["body.reviewThreshold"]
    end = finish(client, rid, card)
    assert end["state"] == "done", end["events"][-1]
    actual = client.get(f"{API}/{pid}").json()["reviewThreshold"]
    assert actual == .25 and store.metadata(project)[0]["review_threshold"] is None
    require(row["value"] == str(actual), (row, actual))


def test_get_project_tool_is_read_only(session):
    _, client = session
    pid, project = detector(session)

    def units():
        with decision_records.preview_connection(store.v2_dir(project)) as db:
            return db.execute("select count(*) from mes.field_units").fetchone()[0]

    assert units() == 0
    rid, provider = start_journey(session, "프로젝트 상태를 확인하십시오.", [
        ("get_project", dict(project_id=pid)), ("final", dict(text="확인했습니다.")),
    ], project=pid)
    assert wait(client, rid, "done", "failed")["state"] == "done"
    assert provider.calls == ["get_project", "final"]
    require(units() == 0, units())


def test_inspection_card_cannot_migrate_ledger(session, inspection_project):
    app, client = session
    args, _, policy = inspection_project
    directory = store.v2_dir(project_of(app.state.core, args["project_id"]))
    # 전송 작업도 0.25초마다 기록을 열어 빠진 색인을 만듭니다. 멈춘 뒤 카드가 한 일만 봅니다.
    app.state.core.state.inspection_shutdown.set()
    for worker in app.state.core.state.inspection_threads:
        worker.join(10)
        assert not worker.is_alive()
    with decision_records.connection(directory) as db:
        db.execute("drop index mes.decision_time")

    def indexed():
        # 카드가 쓰는 연결은 임시 사본에서 색인을 채웁니다. 저장된 파일을 직접 봅니다.
        with closing(sqlite3.connect(f"{(directory / decision_records.FILE).as_uri()}?mode=ro", uri=True)) as db:
            return bool(db.execute("select 1 from sqlite_master where name='decision_time'").fetchone())

    assert not indexed()
    rid, card = decision(session, args, policy)
    assert card["type"] == "approval", card
    changed = indexed()
    respond(client, rid, "approval", card, approve=False)
    require(not changed, "decision_time")


def test_first_catalogue_reader_cannot_observe_partial_schema(tmp_path, monkeypatch):
    project = dict(project_dir=str(tmp_path), task="classification")
    store.init_project(project)
    ready, resume = Event(), Event()
    connect = sqlite3.connect

    def pause_before_photos(query):
        if query.strip().startswith("CREATE TABLE IF NOT EXISTS photos"):
            ready.set()
            resume.wait(timeout=15)

    def opening(*args, **kwargs):
        db = connect(*args, **kwargs)
        if not ready.is_set():
            db.set_trace_callback(pause_before_photos)
        return db

    monkeypatch.setattr(sqlite3, "connect", opening)
    problem = None
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(store.metadata, project)
        try:
            assert ready.wait(timeout=5)
            with connect(tmp_path / "v2" / "catalog.sqlite") as db:
                tables = {row[0] for row in db.execute("select name from sqlite_master where type='table'")}
            if "meta" in tables and "photos" not in tables:
                try:
                    store.read_state(project)
                except sqlite3.OperationalError as exc:
                    assert str(exc) == "no such table: photos"
                    problem = str(exc)
        finally:
            resume.set()
        first.result(timeout=10)
    assert store.read_state(project)["photos"] == {}
    require(problem is None, (tables, problem))


def imported_good(session):
    app, client = session
    pid = client.post(API, json=dict(name="분할 확인", task="anomaly")).json()["id"]
    client.post(f"{API}/{pid}/imports", files=[
        ("files", (f"{i}.png", png(dot=i), "image/png")) for i in range(6)], data=dict(label="good")).raise_for_status()
    project = project_of(app.state.core, pid)
    assert store.metadata(project)[0]["partitionsPending"]
    expected = {key: p["split"] for key, p in store.preview_state(project)["photos"].items()}
    assert set(expected.values()) == {"train", "val", "test"}
    with photo_pages.preview_connection(project) as db:
        assert dict(db.execute("select id,split from photos")) != expected
    return pid, project, expected


def test_first_exclusion_after_import(session):
    _, client = session
    pid, project, expected = imported_good(session)
    selected = next(key for key, split in expected.items() if split == "val")
    rid, card = propose(session, pid, "exclude_photos", body=dict(ids=[selected]))
    assert store.metadata(project)[0]["partitionsPending"]
    end = finish(client, rid, card)
    if end["state"] == "failed":
        assert end["events"][-1]["status"] == 412, end["events"][-1]
        assert selected in store.read_state(project)["photos"]
        raise Difference(end["events"][-1]["text"])
    assert selected not in store.read_state(project)["photos"]


def test_snapshot_after_import(session):
    _, client = session
    pid, project, expected = imported_good(session)
    rid, card = propose(session, pid, "create_snapshot", body=dict(name="분할 보관"))
    assert finish(client, rid, card)["state"] == "done"
    with photo_pages.preview_connection(project) as db:
        saved = dict(db.execute("select id, split from snapshot_photos"))
    assert saved.keys() == expected.keys()
    assert expected == {key: p["split"] for key, p in store.read_state(project)["photos"].items()}
    require(saved == expected, (list(saved.values()), list(expected.values())))


def test_pending_check_created_after_settings_card(session, monkeypatch):
    from backend.tests.test_review_pace_2026_12_20 import decide, held_run

    app, client = session
    pid, base, run, summary, _ = held_run(app.state.core, client, monkeypatch, "두 사람 확인", ["a.png"])
    client.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    rid, card = propose(session, pid, "review_settings", body=dict(secondCheckPercent=0))
    assert card["target"]["previousSettings"]["secondCheckPercent"] == 100

    def recorded():
        row, = client.get(base + "/decisions").json()["items"]
        return row

    with second_window(client) as peer:
        decide(peer, run, summary, 1, "OK", 0, visibleMs=900).raise_for_status()
    assert recorded()["secondCheck"] == "pending"
    end = finish(client, rid, card)
    result = recorded()
    assert result["humanVerdict"] == "OK" and len(result["overrideHistory"]) == 1
    require(result.get("secondCheck") == "pending", (end["state"], result.get("secondCheck"), result["verdict"]))


def test_removal_includes_excluded_originals(session):
    app, client = session
    pid = client.post(API, json=dict(name="삭제 범위")).json()["id"]
    base = f"{API}/{pid}"
    client.post(base + "/imports", files=[("files", ("a.png", png(), "image/png"))]).raise_for_status()
    photo, = client.get(base + "/photos").json()["items"]
    rid, card = propose(session, pid, "exclude_photos", body=dict(ids=[photo["id"]]))
    assert finish(client, rid, card)["state"] == "done"
    project = project_of(app.state.core, pid)
    with photo_pages.preview_connection(project) as db:
        assert db.execute("select count(*) from excluded_photos").fetchone()[0] == 1
    rid, card = propose(session, pid, "delete_project")
    assert card["type"] == "approval", card
    assert submit(client, rid, card).json()["removal"]["complete"]
    assert client.get(base).status_code == 404
    require(card["projectPhotoCount"] == 1 or card["target"]["removal"].get("excluded") == 1,
            (card["projectPhotoCount"], card["target"]["removal"]))


@pytest.mark.parametrize("tool", ["activate_model", "set_recipe", "describe_model", "patch_photo"])
def test_competing_owner_write_survives_admin_approval(session, monkeypatch, tool):
    app, client = session
    pid, base, project = goodbad(app.state.core, client, "동시 변경")
    member = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    client.put(base + "/access/owner", json=dict(userId=member)).raise_for_status()
    if tool == "activate_model":
        with store.transaction(project) as state:
            for model in ("model_b", "model_c"):
                store.add_job(state, model, "training", last_state="done")
        designation_facts(monkeypatch, dict(defects=20, missed=0))
        rid, card = propose(session, pid, tool, model_id="model_b", body=dict(reason="평가 확인"))
        request = ("PUT", "/models/model_c/active", dict(reason="재지정"))
    elif tool == "set_recipe":
        rid, card = propose(session, pid, "set_enhancement_recipe", body=dict(recipe=dict(name="기존", method="denoise")))
        request = ("PUT", "/enhancement/recipe", dict(recipe=dict(name="변경", method="clahe")))
    elif tool == "describe_model":
        monkeypatch.setattr(routes, "_model", lambda *args, **kwargs: {})
        rid, card = propose(session, pid, tool, model_id="model", body=dict(note="기존"))
        request = ("PATCH", "/models/model", dict(note="변경"))
    else:
        client.post(base + "/imports", files=[("files", ("a.png", png(), "image/png"))]).raise_for_status()
        photo, = client.get(base + "/photos").json()["items"]
        rid, card = propose(session, pid, tool, photo_id=photo["id"], body=dict(groupKey="기존"))
        request = ("PATCH", "/photos/" + photo["id"], dict(groupKey="변경"))
    with second_window(client) as peer:
        peer.headers.update(login(peer, "member"))
        assert peer.get(base).json()["access"]["role"] == "manager"
        method, url, payload = request
        seen = interleaved(app, monkeypatch, tool, lambda: peer.request(method, base + url, json=payload).raise_for_status())
        end = finish(client, rid, card)
    assert seen == [tool] and end["events"][-1]["status"] == 412, end["events"][-1]
    state = store.read_state(project)
    if tool == "activate_model":
        assert state["activeModelId"] == "model_c"
    elif tool == "set_recipe":
        assert state["enhancementRecipe"]["name"] == "변경"
    elif tool == "describe_model":
        assert state["jobs"]["model"]["note"] == "변경"
    else:
        assert state["photos"][photo["id"]]["groupKey"] == "변경"


def test_two_tabs_and_replay_only_apply_once(session):
    _, client = session
    pid = client.post(API, json=dict(name="두 창")).json()["id"]
    rid, card = propose(session, pid, "review_settings", body=dict(secondCheckPercent=100))
    with second_window(client) as peer:
        assert submit(peer, rid, card).status_code == 409
        assert wait(peer, rid, "approval")["events"][-1] == card
        assert finish(peer, rid, card)["state"] == "done"
        for window in (client, peer):
            assert submit(window, rid, card).status_code in (404, 409)
    assert client.get(f"{API}/{pid}/review/settings").json()["secondCheckPercent"] == 100


def test_restart_interrupts_pending_card(session, tmp_path):
    from backend.assistant.runtime import Runtime

    app, client = session
    pid = client.post(API, json=dict(name="다시 시작")).json()["id"]
    rid, card = propose(session, pid, "review_settings", body=dict(secondCheckPercent=100))
    assert card["type"] == "approval"
    # 대기 상태의 실행과 사건만 복사하여 재기동 경로를 독립적으로 엽니다.
    runtime = app.state.assistant
    folder = tmp_path / "restart"
    copy = Runtime(runtime.core, folder)
    with runtime.db() as source, copy.db() as dest:
        dest.executemany("insert into runs values(?,?,?,?,?)", source.execute("select * from runs where id=?", (rid,)))
        dest.executemany("insert into events values(?,?,?)", source.execute("select * from events where run_id=?", (rid,)))
        dest.commit()
    restarted = Runtime(runtime.core, folder)
    with restarted.db() as db:
        assert db.execute("select state from runs where id=?", (rid,)).fetchone() == ("interrupted",)
    assert rid not in restarted.tasks
    respond(client, rid, "approval", card, approve=False)
    assert client.get(f"{API}/{pid}/review/settings").json()["secondCheckPercent"] == 0


def test_declining_designation_cannot_install_a_model(session, monkeypatch):
    from backend.api.v2 import designation

    app, client = session
    pid = client.post(API, json=dict(name="이전 지정", task="detection")).json()["id"]
    project = project_of(app.state.core, pid)
    with store.transaction(project) as state:
        state.pop("designationHistory")
        for model in ("job_abc12345", "job_def23456"):
            store.add_job(state, model, "training", last_state="done")
    monkeypatch.setattr(routes, "_model", lambda *args: {})
    monkeypatch.setattr(designation, "validation_facts", lambda *args: dict(defects=20, missed=0))
    assert not store.metadata(project)[0].get("activeModelId")
    rid, card = propose(session, pid, "activate_model", model_id="job_abc12345", body=dict(reason="평가 확인"))
    assert card["type"] == "approval", card
    respond(client, rid, "approval", card, approve=False)
    assert wait(client, rid, "failed")["events"][-1]["status"] == 403
    state = store.metadata(project)[0]
    if state.get("activeModelId"):
        assert state["designationHistory"][-1]["origin"] == "migration"
        raise Difference(state["activeModelId"])


def test_held_out_split_is_not_called_validation():
    from backend.api.v2 import designation
    from backend.assistant.designation_preview import lines

    facts = designation.summarize(dict(task="anomaly"), {}, dict(photos=[
        dict(split="val", label="defect", score=.9, verdictAtThreshold="NG"),
        dict(split="test", label="defect", score=.1, verdictAtThreshold="OK"),
    ]))
    assert facts["split"] == "test" and facts["missed"] == 1
    view = designation.DesignationPreview(
        modelId="job_abc12345", modelDisplayName="지정 후보", currentModelId=None, currentModelDisplayName=None,
        rollback=False, alreadyDesignated=False, candidate=facts, current=None, warning="missed_defects",
        reasonRequired=True, fieldComparisonRequired=False)
    shown = lines(view)
    require(any("시험" in line and "놓친 불량 1장" in line for line in shown)
            and not any("검증" in line and "놓친 불량 1장" in line for line in shown), shown)


def test_blind_rejection_names_the_action(session, monkeypatch):
    _, client = session
    project, pid, item = second_check(session, monkeypatch, blind=True)
    # 두 번째 의견은 도우미가 받지 않습니다(3차 규칙 3). 거절 문구와 남은 동작의 이름을 확인합니다.
    _, refused = propose(session, pid, "review_action", body=dict(item=item, action="decide", verdict="NG"))
    assert refused["type"] == "error" and refused["status"] == 409, refused
    require(not any(word in refused["text"] for word in ("decide", "NG", "disagree")), refused["text"])
    assert not store.metadata(project)[0].get("reviewResults", {}).get(item)
    rid, card = propose(session, pid, "review_action", body=dict(item=item, action="release"))
    action = values(card)["body.action"]["value"]
    require(action != "release", action)
    assert finish(client, rid, card)["state"] == "done"


@pytest.mark.parametrize("role", ["team", "manager", "inspector", "labeller", "viewer"])
def test_no_second_agreement_by_role(session, monkeypatch, role):
    app, client = session
    project, pid, item = second_check(session, monkeypatch, blind=False)
    member = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    with second_window(client) as peer:
        if role == "team":
            peer.put(f"{API}/{pid}/access", json=dict(mode="team", defaultRole="team")).raise_for_status()
        peer.put(f"{API}/{pid}/access/assignment",
                 json=dict(userId=member, role=None if role == "team" else role)).raise_for_status()
    assert client.get(f"{API}/{pid}").json()["access"]["role"] == role
    from backend.tests.test_team_assistant import start
    rid = start(app, client, lambda ctx: ("review_action", dict(project_id=pid, body=dict(item=item, action="agree"))),
                project=pid)
    result = wait(client, rid, "failed", "approval")["events"][-1]
    assert result["type"] == "error" and result["status"] in (403, 409), result
    assert item not in store.metadata(project)[0].get("reviewResults", {})
    assert "submit_label_check" not in app.state.assistant.entries


@pytest.mark.parametrize("task", ["classification", "detection", "segmentation", "anomaly",
                                  "text_reading", "image_enhancement"])
def test_sampling_and_unknown_state_are_bound_for_each_start(task):
    from backend.api.v2 import approval_revision

    state = dict(task=task, photos={}, jobs={}, labels=[])
    for tool in ("inspect_folder", "inspect_uploaded", "start_watch", "activate_model"):
        with approval_revision.scope(tool, dict(model_id="job_abc12345", body={})):
            baseline = approval_revision.revision(state)
            for key in ("fieldAuditPercent", "fieldPendingHours", "goodOnlyStartingMode", "secondCheckPercent",
                        "directionEnabled", "passRuleRevision", "activeModelId", "futurePolicy"):
                assert baseline != approval_revision.revision(dict(state, **{key: 1})), (tool, key)


def test_same_display_names_still_identify_both_models(session, monkeypatch):
    from backend.api.v2 import designation

    _, client = session
    pid, project = detector(session)
    with store.transaction(project) as state:
        state["jobs"]["job_bcad1234"]["displayName"] = "표면 검사"
        store.add_job(state, "job_abc12345", "training", last_state="done", displayName="표면 검사")
    monkeypatch.setattr(routes, "_model", lambda *args: {})
    monkeypatch.setattr(designation, "validation_facts", lambda *args: dict(defects=20, missed=0))
    rid, card = propose(session, pid, "activate_model", model_id="job_abc12345", body=dict(reason="평가 확인"))
    assert card["type"] == "approval", card
    lines = card["target"]["writeChange"]["lines"]
    assert values(card)["model_id"]["value"] == "job_abc12345"
    respond(client, rid, "approval", card, approve=False)
    require("bcad12" in str(card["target"]) and "abc123" in str(lines), lines)


def test_legacy_trial_does_not_become_operating_inspection(session, inspection_project, pair):
    app, client = session
    args, _, _ = inspection_project
    pid = args["project_id"]
    base = f"{API}/{pid}"
    project = project_of(app.state.core, pid)
    with store.transaction(project) as state:
        state.pop("designationHistory")
        store.add_job(state, "job_bcad1234", "training", last_state="done")
    folder, _ = pair
    (Path(folder["input"]) / "part.png").write_bytes(png(dot=7))
    rid, card = propose(session, pid, "inspect_folder", model_id="job_bcad1234", body=dict(folder=folder["name"]))
    assert card["type"] == "approval", card
    if not card["target"]["trial"]:
        assert store.metadata(project)[0].get("activeModelId") == "job_bcad1234"
        respond(client, rid, "approval", card, approve=False)
        return
    end = finish(client, rid, card)
    if end["state"] == "failed":
        assert end["events"][-1]["status"] in (409, 412), end["events"][-1]
        return
    result, = [r for r in client.get(base + "/inspections").json()["items"] if r["id"] != args["jid"]]
    actual = client.get(base + "/inspections/" + result["id"]).json()
    require(actual.get("trial") is True, (card["target"]["trial"], actual.get("trial")))


@pytest.fixture
def server(session):
    """기존 사전 표시 시험의 합성 모델을 팀 요청에서 사용합니다."""
    app, client = session
    return app.state.core, client


def test_prelabel_uses_reviewed_model_version(session, prelabel_project):
    from backend.api.v2 import prelabel

    client, pid, _, project, model, *_ = prelabel_project
    assert not store.metadata(project)[0].get("activeModelId")
    original = prelabel.model_version(prelabel.load_detector(project, model))
    rid, card = propose(session, pid, "start_prelabel", body=dict(modelId=model))
    assert card["type"] == "approval", card
    (Path(project["models_dir"]) / model / "detector.onnx").write_bytes(b"second synthetic model")
    current = prelabel.model_version(prelabel.load_detector(project, model))
    assert current != original
    end = finish(client, rid, card)
    jobs = [job for job in store.read_state(project)["jobs"].values() if job["kind"] == "prelabel"]
    if jobs:
        assert len(jobs) == 1 and jobs[0]["last_state"] == "done"
        require(jobs[0]["modelVersion"] == original, (end["state"], jobs[0]["modelVersion"] == current))
    else:
        assert end["events"][-1]["status"] in (409, 412)


@pytest.mark.parametrize("action", ["agree", "disagree"])
def test_label_after_independent_submission(session, action):
    from backend.tests.test_label_quality import second_item, setup

    app, client = session
    base, photo = setup(app, client, "classification", size=(64, 64))
    pid = base.split("/")[-1]
    client.headers.update(login(client, "member"))
    client.patch(base + "/photos/" + photo["id"], json=dict(label="NG", revision=photo["revision"])).raise_for_status()
    client.headers.update(login(client, "admin"))
    client.post(base + "/labels", json=dict(name="OK")).raise_for_status()
    item = second_item(client, base, client.headers)["id"]
    client.post(base + "/review/label-check",
                json=dict(item=item, label="NG" if action == "agree" else "OK")).raise_for_status()
    body = dict(item=item, action=action)
    if action == "disagree":
        body.update(reasons=["wrong_class"])
    # 두 번째 의견은 도우미가 받지 않습니다(3차 규칙 3). 의견이 다르면 화면의 요청으로 기록합니다.
    _, card = propose(session, pid, "review_action", body=body)
    assert card["type"] == "error" and card["status"] == 409, card
    assert item not in store.metadata(project_of(app.state.core, pid))[0].get("reviewResults", {})
    if action == "disagree":
        client.post(base + "/review/actions", json=body).raise_for_status()
    saved = store.metadata(project_of(app.state.core, pid))[0].get("reviewResults", {}).get(item)
    assert (saved or {}).get("action") == ("disagree" if action == "disagree" else None)


def test_blind_second_override_does_not_pass_rejected_part(session, monkeypatch):
    from backend.tests.test_crosscheck_review_guard_2026_12_20 import assign, records
    from backend.tests.test_review_pace_2026_12_20 import decide, held_run, second_item

    app, client = session
    pid, base, run, summary, _ = held_run(app.state.core, client, monkeypatch, "불합격 확인", ["a.png"])
    assign(app, client, base)
    client.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    decide(client, run, summary, 1, "NG", 0, visibleMs=700).raise_for_status()
    client.headers.update(login(client, "member"))
    item = second_item(client, base)
    assert item["blind"] and "decision" not in item
    client.post(base + "/review/actions", json=dict(item=item["id"], action="claim")).raise_for_status()
    rid, card = propose(session, pid, "review_inspection", jid=run.split("/")[-1], pid=1,
                        body=dict(decision="OK", override=True, revision=1, policyRevision=summary["policyRevision"]))
    if card["type"] == "error":
        assert card["status"] in (403, 409, 422), card
        return
    assert card["target"]["review"]["imageAvailable"]
    end = finish(client, rid, card, visibleMs=800)
    if end["state"] == "failed":
        assert end["events"][-1]["status"] in (403, 409, 412), end["events"][-1]
        return
    with second_window(client) as peer:
        status = peer.get(run).json()
        row, = records(peer.get(run + "/results.csv"))
    require(not status["counts"].get("OK") or row["현재 판정"] != "합격",
            (status["counts"], status.get("secondChecks"), row["현재 판정"]))
