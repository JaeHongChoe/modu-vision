"""2차 교차 검토에서 나온 지적을 고치며 더한 시험입니다. 지적마다의 재현 시험은 test_crosscheck_astra_round2에 있습니다."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

import pytest

from backend.api.v2 import (
    approval_revision, decision_records, designation, inspection, model_version, photo_pages, store,
)
from backend.api.v2.errors import ApiV2Error
from backend.tests.test_assistant_approval_delivery import second_window
from backend.tests.test_assistant_decision_preview import inspection_project  # noqa: F401
from backend.tests.test_assistant_product_journeys import API, start_journey
from backend.tests.test_crosscheck_astra_round2_2026_12_22 import detector, imported_good
from backend.tests.test_crosscheck_verdict import goodbad, project_of
from backend.tests.test_review_claude_astra_fix_2026_12_22 import designation_facts, finish, interleaved, propose
from backend.tests.test_review_pace_2026_12_20 import decide, held_run
from backend.tests.test_team_assistant import session, wait  # noqa: F401

pytest_plugins = ["backend.tests.test_team_server"]


def waiting(client, base):
    row, = client.get(base + "/decisions").json()["items"]
    return row.get("secondCheck")


def test_settings_card_counts_the_decisions_that_already_wait(session, monkeypatch):  # noqa: F811
    app, client = session
    pid, base, run, summary, _ = held_run(app.state.core, client, monkeypatch, "대기 건수", ["a.png"])
    client.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    rid, card = propose(session, pid, "review_settings", body=dict(secondCheckPercent=0))
    assert card["target"]["waitingChecks"] == dict(inspections=0, labels=0)
    assert finish(client, rid, card)["state"] == "done"
    client.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    # 카드를 요청한 사람 자신의 판정도 두 번째 사람을 기다리므로 건수에 들어갑니다.
    decide(client, run, summary, 1, "OK", 0, visibleMs=900).raise_for_status()
    rid, card = propose(session, pid, "review_settings", body=dict(secondCheckPercent=0))
    assert card["target"]["waitingChecks"] == dict(inspections=1, labels=0)


def test_settings_are_refused_when_a_decision_starts_to_wait_at_the_write(session, monkeypatch):  # noqa: F811
    app, client = session
    pid, base, run, summary, _ = held_run(app.state.core, client, monkeypatch, "저장 직전 대기", ["a.png"])
    client.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    rid, card = propose(session, pid, "review_settings", body=dict(secondCheckPercent=0))
    with second_window(client) as peer:
        seen = interleaved(app, monkeypatch, "review_settings", lambda: decide(
            peer, run, summary, 1, "OK", 0, visibleMs=900).raise_for_status())
        end = finish(client, rid, card)
    assert seen == ["review_settings"] and end["events"][-1]["status"] == 412
    assert "두 사람 확인을 기다리는 판정" in end["events"][-1]["text"]
    assert waiting(client, base) == "pending"


def test_turning_the_check_off_releases_exactly_what_the_card_said(session, monkeypatch):  # noqa: F811
    """C3: 두 사람 확인은 꺼짐 또는 모든 합격입니다. 낮춘 비율에서 계속 기다리는 판정은 없으므로, 끄면 풀리는 건수를 카드가
    먼저 말하고, 담당자의 조치로 기록하며, 다시 켜면 같은 합격이 다시 기다립니다."""
    app, client = session
    pid, base, run, summary, _ = held_run(app.state.core, client, monkeypatch, "대기 유지", ["a.png"])
    client.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    decide(client, run, summary, 1, "OK", 0, visibleMs=900).raise_for_status()
    assert waiting(client, base) == "pending"
    rid, card = propose(session, pid, "review_settings", body=dict(secondCheckPercent=0))
    assert card["target"]["waitingChecks"]["inspections"] == 1
    assert finish(client, rid, card)["state"] == "done"
    row, = client.get(base + "/decisions").json()["items"]
    assert row.get("secondCheck") is None and row["verdict"] == "합격" and row["humanVerdict"] == "OK"
    last = store.metadata(project_of(app.state.core, pid))[0]["accessHistory"][-1]
    assert (last["event"], last["previous"], last["current"]) == ("second_check_percent", 100, 0)
    rid, card = propose(session, pid, "review_settings", body=dict(secondCheckPercent=100))
    assert card["target"]["waitingChecks"]["inspections"] == 0 and card["target"]["checkChange"]["added"] == 1
    assert finish(client, rid, card)["state"] == "done"
    row, = client.get(base + "/decisions").json()["items"]
    assert (row["secondCheck"], row["verdict"], row["recordedVerdict"]) == ("pending", "재검", "합격")


@pytest.mark.parametrize("percent", [1, 50, 99])
def test_no_card_for_a_share_of_the_passes(session, percent):  # noqa: F811
    """C3: 설정 화면이 받지 않는 중간 비율은 도우미도 카드로 만들지 않습니다."""
    _, client = session
    pid = client.post(API, json=dict(name="중간 비율")).json()["id"]
    _, card = propose(session, pid, "review_settings", body=dict(secondCheckPercent=percent))
    assert (card["type"], card["status"]) == ("error", 422) and "0%" in card["text"], card


def test_each_waiting_decision_is_checked_by_its_own_approval(session, inspection_project):  # noqa: F811
    """같은 사람의 두 요청이 잠금을 함께 기다리면 먼저 얻은 요청이 둘 다 저장합니다. 대조는 각자의 것이어야 합니다."""
    app, _ = session
    args, _, _ = inspection_project
    project = project_of(app.state.core, args["project_id"])
    root = inspection.home(project) / args["jid"]
    seen, held, release = [], Event(), Event()

    def hold():
        with store.project_lock(project):
            held.set()
            release.wait(timeout=10)

    def write(name):
        token = decision_records.check_before_save.set(name)
        try:
            return inspection._commit_review(
                project, root, "검사자", lambda db: seen.append((name, decision_records.check_before_save.get())))
        finally:
            decision_records.check_before_save.reset(token)

    with ThreadPoolExecutor(max_workers=3) as pool:
        holder = pool.submit(hold)
        assert held.wait(timeout=5)
        writes = [pool.submit(write, name) for name in ("첫 승인", "둘째 승인")]
        for _ in range(200):
            if len(inspection._waiting_reviews.get((root, "검사자"), ())) == 2:
                break
            release.wait(timeout=.02)
        release.set()
        for job in (holder, *writes):
            job.result(timeout=10)
    assert sorted(seen) == [("둘째 승인", "둘째 승인"), ("첫 승인", "첫 승인")]


@pytest.mark.parametrize("change", ["records", "file"])
def test_same_counts_from_other_photos_or_another_file_are_not_the_reviewed_evaluation(
        session, monkeypatch, change):  # noqa: F811
    app, client = session
    pid, _, project = goodbad(app.state.core, client, "사진별 결과")
    folder = Path(project["models_dir"]) / "model_b"
    folder.mkdir()
    (folder / "model.onnx").write_bytes(b"first")
    with store.transaction(project) as state:
        store.add_job(state, "model_b", "training", last_state="done",
                      frozenResults=dict(photos=[dict(id="p1", verdictAtThreshold="NG")]))
    designation_facts(monkeypatch, dict(defects=20, total=40, missed=0, split="val"))
    rid, card = propose(session, pid, "activate_model", model_id="model_b", body=dict(reason="평가 확인"))

    def edit():
        if change == "file":
            (folder / "model.onnx").write_bytes(b"another file")
        else:
            with store.edit_job(project, "model_b") as entry:
                entry["frozenResults"]["photos"][0]["id"] = "p2"

    seen = interleaved(app, monkeypatch, "activate_model", edit)
    end = finish(client, rid, card)
    assert seen == ["activate_model"] and end["events"][-1]["status"] == 412, end["events"][-1]
    assert "모델 파일" in end["events"][-1]["text"]
    assert store.read_state(project)["activeModelId"] == "model"


def test_a_started_inspection_is_bound_to_the_model_file(tmp_path):
    project = dict(models_dir=str(tmp_path))
    folder = tmp_path / "job_abc12345"
    folder.mkdir()
    (folder / "model.onnx").write_bytes(b"first")
    (folder / "results.json").write_text("{}")
    reviewed = model_version.version(project, "job_abc12345")
    with model_version.guard(reviewed):
        (folder / "results.json").write_text('{"photos": 1}')   # 결과 파일은 판정을 바꾸지 않습니다.
        model_version.require(project, "job_abc12345")
        (folder / "model.onnx").write_bytes(b"second")
        with pytest.raises(ApiV2Error) as refused:
            model_version.require(project, "job_abc12345")
    assert refused.value.status == 412
    model_version.require(project, "job_abc12345")   # 승인 없이 화면에서 시작한 요청은 그대로입니다.


def test_reads_never_designate_and_bringing_a_project_in_does(session, monkeypatch):  # noqa: F811
    from backend.api.routes_project import _reconcile_pass_policy

    _, client = session
    pid, project = detector(session)
    with store.transaction(project) as state:
        state.pop("designationHistory")
        state.pop("activeModelId")
    base = f"{API}/{pid}"
    monkeypatch.setattr("backend.api.v2.routes._model", lambda *args, **kwargs: {})
    monkeypatch.setattr(designation, "validation_facts", lambda *args: dict(defects=20, missed=0))
    for path in ("", "/designations", "/models/job_bcad1234/designation-preview"):
        view = client.get(base + path)
        view.raise_for_status()
        assert view.json().get("activeModelId") is None and view.json().get("currentModelId") is None
    with pytest.raises(ApiV2Error) as refused:
        designation.require_designated(project, "job_bcad1234", "line")
    assert refused.value.code == "model_not_designated"
    assert "designationHistory" not in store.metadata(project)[0]
    _reconcile_pass_policy(project)   # 폴더를 열거나 복원할 때 부르는 정리입니다.
    record, = client.get(base + "/designations").json()["items"]
    assert record["origin"] == "migration" and client.get(base).json()["activeModelId"] == "job_bcad1234"


def test_opening_an_older_project_on_the_local_host_records_its_designations(tmp_path):
    import json

    from backend.tests.test_local_web_projects import native_fixture

    app, _, client = native_fixture(tmp_path)
    made = client.post("/api/project/create", json={"name": "이전 버전"}).json()
    project = {key: made[key] for key in ("id", "task", "project_dir", "models_dir")}
    folder = Path(project["project_dir"]) / "v2"
    folder.mkdir(exist_ok=True)
    (folder / "state.json").write_text(json.dumps(dict(version=store.STATE_VERSION, photos={}, jobs={})), encoding="utf-8")
    assert "designationHistory" not in store.metadata(project)[0]
    app.state.local_host.paths.add(project["project_dir"])
    client.post("/api/local-host/projects/open", json={"project_dir": project["project_dir"]}).raise_for_status()
    assert store.metadata(project)[0]["designationHistory"] == []


def test_photo_list_question_does_not_arrange_the_import(session):  # noqa: F811
    _, client = session
    pid, project, _ = imported_good(session)
    rid, provider = start_journey(session, "사진 목록을 확인하십시오.", [
        ("list_photos", dict(project_id=pid, limit=10)), ("final", dict(text="확인했습니다.")),
    ], project=pid)
    assert wait(client, rid, "done", "failed")["state"] == "done"
    assert provider.calls == ["list_photos", "final"]
    assert store.metadata(project)[0]["partitionsPending"]


@pytest.mark.parametrize(("tool", "body"), [
    ("apply_photo_info", dict(addTags=["검증"])), ("assign_photos", dict(person="admin")),
])
def test_selection_by_condition_after_import_is_saved_as_reviewed(session, tool, body):  # noqa: F811
    _, client = session
    pid, project, expected = imported_good(session)
    rid, card = propose(session, pid, tool, body=dict(selection=dict(filter=dict(labelState="labeled")), **body))
    assert card["type"] == "approval", card
    assert store.metadata(project)[0]["partitionsPending"]
    end = finish(client, rid, card)
    assert end["state"] == "done", end["events"][-1]
    table = "photo_tags" if tool == "apply_photo_info" else "photo_assign"
    with photo_pages.preview_connection(project) as db:
        assert {row[0] for row in db.execute(f"select id from {table}")} == set(expected)
    assert expected == {key: p["split"] for key, p in store.read_state(project)["photos"].items()}


def test_an_interrupted_catalogue_is_finished_and_a_card_reads_the_records_behind_it(tmp_path):
    """이전 버전이 표를 하나만 만들고 멈춘 파일입니다."""
    project = dict(project_dir=str(tmp_path), task="classification")
    store.init_project(project)
    path = store.v2_dir(project) / "catalog.sqlite"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE meta(id INTEGER PRIMARY KEY, body TEXT, counts TEXT)")
    before = path.read_bytes()
    with approval_revision.scope("overview", {}, preview=True):
        assert store.read_state(project)["photos"] == {}
    assert path.read_bytes() == before
    assert store.read_state(project)["photos"] == {}
    with photo_pages.preview_connection(project) as db:
        assert photo_pages.created(db)


@pytest.mark.parametrize("tool", ["review_inspection", "undo_inspection"])
def test_waiting_photo_is_changed_by_its_first_person_or_the_second_check_only(session, monkeypatch, tool):  # noqa: F811
    app, client = session
    pid, base, run, summary, _ = held_run(app.state.core, client, monkeypatch, "두 번째 의견", ["a.png"])
    client.put(base + "/review/settings", json=dict(secondCheckPercent=100, secondCheckBlind=False)).raise_for_status()
    first = decide(client, run, summary, 1, "NG", 0, visibleMs=700)
    first.raise_for_status()
    args = dict(jid=run.split("/")[-1], pid=1)
    if tool == "review_inspection":
        args["body"] = dict(decision="OK", override=True, revision=1, policyRevision=summary["policyRevision"])
    else:
        args.update(revision=1, policyRevision=summary["policyRevision"])
    # 처음 판정한 사람은 자신의 판정을 고칠 수 있습니다.
    _, card = propose(session, pid, tool, **args)
    assert card["type"] == "approval", card
    from backend.tests.test_team_server import login
    member = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    client.put(base + "/access/assignment", json=dict(userId=member, role="manager")).raise_for_status()
    client.headers.update(login(client, "member"))
    _, card = propose(session, pid, tool, **args)
    assert card["type"] == "error" and card["status"] == 409, card
    assert card["text"] == ("두 번째 확인은 검토 화면에서 사진을 직접 보고 하십시오. "
                            "도우미는 두 번째 확인 대상 사진의 판정을 기록하지 않습니다.")


def test_a_card_for_a_run_not_yet_checked_reads_it_as_it_is(session, inspection_project):  # noqa: F811
    """이전 버전의 검사에는 모델 보류 색인이 없습니다. 카드는 오류를 내거나 색인을 만들지 않습니다."""
    app, client = session
    target, _, policy = inspection_project
    root = inspection.receipt(project_of(app.state.core, target["project_id"]), target["jid"])
    with inspection.connection(root) as db:
        db.execute("drop index if exists invalidated_model_ids")
    rid, card = propose(session, target["project_id"], "review_inspection", jid=target["jid"], pid=target["pid"],
                        body=dict(decision="NG", revision=0, policyRevision=policy))
    assert card["type"] == "approval", card
    with inspection.preview_connection(root) as db:
        assert not db.execute("select 1 from sqlite_master where name='invalidated_model_ids'").fetchone()
    finish(client, rid, card)
