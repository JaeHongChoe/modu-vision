import csv as csv_reader
import io
import json
import threading
import time
from datetime import datetime
from urllib.parse import unquote
from zoneinfo import ZoneInfo

import pytest

from backend.api.v2 import inspection
from backend.tests.photo_shown import look
from backend.tests.folder_admin import admin_client
from backend.tests.test_api_v2 import create, png, server


def terminal(api, run):
    for _ in range(200):
        data = api.get(run).json()
        if data["state"] in ("completed", "aborted", "failed"):
            return data
        time.sleep(0.02)
    raise AssertionError(data)


@pytest.fixture(scope="module")
def sorting_folders(tmp_path_factory):
    # This module shares one server. Its legacy folder configuration is imported only once.
    tmp_path = tmp_path_factory.mktemp("sorting")
    source = tmp_path / "input"
    source.mkdir()
    for name in ("high.png", "low.png"):
        (source / name).write_bytes(png())
    (source / "link.png").symlink_to(tmp_path / "private.png")
    (tmp_path / "private.png").write_bytes(png())
    config = tmp_path / "folders.json"
    config.write_text(
        json.dumps(
            {"input": {"camera": str(source)}, "output": {"out": str(tmp_path)}}
        ),
        encoding="utf-8",
    )
    return tmp_path


@pytest.mark.parametrize("trial", [False, True])
def test_sorting_folder_recovery_and_copy(server, sorting_folders, monkeypatch, trial):
    if not trial:
        monkeypatch.setattr(inspection.model_kind, "active_model", lambda *_: "test")
    _, api = server
    base = "/api/v2/projects/" + create(api)
    api.post(base + "/labels", json={"name": "나사"}).raise_for_status()
    tmp_path = sorting_folders
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(tmp_path / "folders.json"))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(sorting_folders))
    choices = api.get(base + "/inspection-folders").json()
    assert set(choices.pop("inputMarks")) == {"camera"}
    assert set(choices.pop("outputMarks")) == {"out"}
    assert choices == {
        "input": ["camera"],
        "inputs": [dict(name="camera", path=str(tmp_path / "input"), unreadable=False, training=False, output=False)],
        "output": ["out"],
        "outputNames": {},
    }
    def model(request, project, model_id, **kwargs):
        if not trial:
            with inspection.store.transaction(project) as state:
                state["activeModelId"] = model_id

    monkeypatch.setattr(inspection.routes, "_model", model)

    def predict(request, project, model, data, name, **kwargs):
        return dict(
            prediction="나사",
            confidence=0.2 if name == "low.png" else 1.0,
            verdict=None,
        )

    monkeypatch.setattr(inspection.routes, "_predict", predict)
    # Simulate death after the receipt has been durably submitted, before a worker starts.
    with monkeypatch.context() as patch:
        patch.setattr(inspection, "launch", lambda *args: None)
        submission = api.post(
            base + "/models/test/inspections/folder", json={"folder": "camera"}
        )
        assert submission.status_code == 202, submission.text
    run = base + "/inspections/" + submission.json()["id"]
    summary = terminal(api, run)
    assert summary["mode"] == "sorting" and summary["counts"] == {"나사": 1}
    assert summary["reviewCount"] == 1 and summary["processed"] == summary["total"] == 2
    review_page = api.get(run + "/photos?verdict=REVIEW").json()
    (low,) = review_page["items"]
    # 첫 쪽은 목록 전체의 장수를 싣고, 다음 쪽은 싣지 않는다
    assert review_page["total"] == 1
    first = api.get(run + "/photos", params={"limit": 1}).json()
    assert first["total"] == 2 and first["nextCursor"] is not None
    assert api.get(run + "/photos", params={"limit": 1, "after": first["nextCursor"]}).json()["total"] is None
    assert api.get(run + "/photos", params={"order": "defect", "limit": 1}).json()["total"] == 2
    assert low["reason"] == "low_confidence"
    assert summary["displayName"].startswith("폴더 검사 · camera · ")
    assert submission.json()["displayName"] == summary["displayName"]
    home = api.get("/api/v2/home").json()["items"]
    card = next(item for item in home if item["projectId"] == base.rsplit("/", 1)[-1])
    assert (card["stage"], card["nextAction"], card["reviewCount"], card["awaitingReviewCount"]) == (
        "inspection", "review_inspection", 1, 1)
    assert card["latestRun"]["id"] == card["reviewRunId"] == summary["id"]
    assert card["reviewRun"] == card["latestRun"]
    assert card["reviewRun"]["trial"] == trial
    assert card["reviewRun"]["reviewCount"] == summary["reviewCount"]
    assert card["trialReviewCount"] == int(trial)
    (task,) = [item for item in api.get(base + "/review").json()["items"] if item["kind"] == "inspection"]
    assert task["run"] == summary["id"]
    assert task.get("trial", False) == trial
    assert card["task"] == "classification"
    params = {"start": summary["createdAt"][:10]}
    records = api.get(base + "/decisions", params=params).json()["items"]
    high_record = next(item for item in records if item["name"] == "high.png")
    assert high_record["verdict"] == "분류 · 나사"
    assert high_record["reasons"] == ["sorted_by_model"]
    low_record = next(item for item in records if item["name"] == "low.png")
    assert low_record["verdict"] == "재검"
    pending = base + "/decision-search?verdict=재검"
    assert [item["name"] for item in api.get(pending).json()["items"]] == ["low.png"]
    assert api.get(base + "/operation-trends").json()["totals"]["total"] == 0
    assert low_record["reasonDetails"] == [{"code": low["reason"], "message": low["reasonMessage"]}]
    assert api.get(base + "/decisions", params={"end": params["start"]}).json()["items"] == []
    project_name = api.get(base).json()["name"]
    stamp = summary["displayName"].rsplit(" · ", 1)[-1].replace(" ", "_").replace(":", "")
    # 사람이 여는 결과 파일과 복사 폴더는 식별자 대신 프로젝트·검사 시각·검사 이름으로 부른다
    exported = api.get(run + "/results.csv")
    disposition = exported.headers["content-disposition"]
    assert f'filename="{summary["id"]}.csv"' in disposition  # ASCII만 받는 프로그램의 대체 이름
    readable = unquote(disposition.split("filename*=UTF-8''", 1)[1])
    assert summary["trial"] is trial
    mark = "비운영 검사 · 현장 판정 아님"
    prefix = mark + "_" if trial else ""
    assert readable == f"{prefix}{project_name}_{stamp}_폴더 검사 camera_검사 결과.csv"
    for result in (exported, api.get(base + "/decisions?format=csv")):
        rows = list(csv_reader.DictReader(io.StringIO(result.content.decode("utf-8-sig"))))
        assert len(rows) == 2
        assert all(row.get("검사 구분", "") == (mark if trial else "") for row in rows)
    records = api.get(base + "/decisions?format=jsonl").text.splitlines()
    assert len(records) == 2 and all(bool(json.loads(row).get("trial")) == trial for row in records)
    copied = api.post(run + "/copy", json={"folder": "out"}).json()
    assert copied["snapshot"].startswith(f"{prefix}{project_name}_{stamp}_폴더 검사 camera_복사 ")
    assert summary["id"] not in copied["snapshot"]
    assert copied["copied"] == {"나사": 1, "재검": 1}
    assert sorted(p.name for p in (tmp_path / copied["snapshot"]).iterdir()) == [
        "나사",
        "재검",
    ]
    files = sorted(p.name for p in (tmp_path / copied["snapshot"]).glob("*/*.png"))
    assert files == [prefix + "1-high.png", prefix + "2-low.png"]
    again = api.post(run + "/copy", json={"folder": "out"}).json()
    assert again["snapshot"] != copied["snapshot"]  # 같은 초에 다시 복사해도 덮어쓰지 않는다
    look(api, run, 2)
    review = api.post(run + "/photos/2/decision", json={"decision": "나사"})
    review.raise_for_status()
    # Both the filename and the sheet follow the site even for a remote browser.
    for time_zone in ("Asia/Seoul", "UTC"):
        monkeypatch.setenv("MV_TIMEZONE", time_zone)
        zone = ZoneInfo(time_zone)
        exported = api.get(run + "/results.csv", params={"timeZone": "Europe/Berlin"})
        filename = unquote(exported.headers["content-disposition"].split("filename*=UTF-8''", 1)[1])
        wall_time = datetime.fromisoformat(summary["createdAt"]).astimezone(zone).strftime("%Y-%m-%d_%H%M")
        assert filename == f"{prefix}{project_name}_{wall_time}_폴더 검사 camera_검사 결과.csv"
        reviewed_at = datetime.fromisoformat(review.json()["reviewedAt"]).astimezone(zone).strftime("%Y-%m-%d %H:%M")
        rows = list(csv_reader.DictReader(io.StringIO(exported.content.decode("utf-8-sig"))))
        assert [row[f"검토 시각({time_zone})"] for row in rows] == ["", reviewed_at]
    assert api.get(run).json()["counts"] == {"나사": 2}
    assert api.get(pending).json()["items"] == []
    assert all(item["verdict"] == "분류 · 나사" for item in api.get(base + "/decisions").json()["items"])
    assert not any(item["kind"] == "inspection" for item in api.get(base + "/review").json()["items"])
    other = "/api/v2/projects/" + create(api)
    assert api.get(other + "/inspections/" + submission.json()["id"]).status_code == 404


def test_classification_mode_matches_the_inspection_with_renamed_and_recorded_normal_labels(tmp_path, monkeypatch):
    from backend.engine.class_semantics import class_semantics_record

    monkeypatch.setattr(inspection, "trusted_job_dir", lambda *a, **kw: tmp_path)
    project = {"task": "classification", "models_dir": tmp_path}
    names = ["원형", "사각형"]
    state = {"normal_label": None, "photoLabels": []}
    monkeypatch.setattr(inspection.store, "metadata", lambda _: (state, {"labels": {}}))
    from backend.tests.model_fixture import write_model
    path = tmp_path / "model" / "model_meta.json"

    def check(expected):
        assert inspection.classification_mode(project, "model", state) == expected
        assert inspection.freeze_policy(project, "model", defer=True)["mode"] == expected

    assert inspection.classification_mode(project, "model", state) is None
    # An earlier format has no record of its classes: that alone takes no pass from a model.
    assert not inspection.lacks_one_good_class(project, dict(state, normal_label=names[0], labels=names), model_id="model")
    write_model(path.parent, classes=names)
    check("sorting")
    state.update(normal_label="원판", normal_aliases=["원형"])
    check("inspection")
    state.update(normal_label="삼각형", normal_aliases=[])
    check("inspection")   # R367: a model without the good class is no sorter; each photo goes to a person
    roles = class_semantics_record(names, {"원형": "normal"}, "classification")
    write_model(path.parent, classes=names, class_semantics=roles)
    # A saved normal role cannot authorize a pass for an unrelated current label.
    check("inspection")
    assert inspection.lacks_one_good_class(project, state, model_id="model")
    state.pop("normal_label")
    check("inspection")  # A legacy project with no role policy retains the model's saved role.
    state.update(normal_label=None, explicit_roles=True)
    check("sorting")
    state.update(normal_label="원판", normal_aliases=["원형"])
    check("inspection")
    path.write_text("{")
    assert inspection.classification_mode(project, "model", state) is None
    with pytest.raises(inspection.model_description.Unread):
        inspection.freeze_policy(project, "model", defer=True)


def test_home_opens_operating_inspections_before_newer_trial_work():
    from backend.api.v2.home_summary import review_queue

    trial = dict(trial=True, reviewCount=5)
    field = dict(trial=False, reviewCount=2)
    old = dict(reviewCount=1)
    assert review_queue([trial, field, old, trial]) == (field, 10)
    assert review_queue([trial, old]) == (old, 5)
    assert review_queue([trial]) == (trial, 5)
    assert review_queue([dict(reviewCount=0)]) == (None, 0)


def test_long_korean_copy_keeps_number_extension_and_both_local_times(server, tmp_path, monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    _, api = server
    base = "/api/v2/projects/" + create(api)
    source = tmp_path / "input"
    source.mkdir()
    folder = "입고" * 50
    original = "한" * 83 + "01.jpg"
    (source / original).write_bytes(png())
    output = tmp_path / "output"
    output.mkdir()
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(tmp_path))
    registry = "/api/v2/server/inspection-folders"
    registration = admin_client(api.app).post(registry, json={"name": folder, "input": str(source), "output": str(output)})
    registration.raise_for_status()
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)
    monkeypatch.setattr(inspection.routes, "_predict", lambda *args, **kwargs: dict(
        prediction="검사", confidence=0.1, verdict=None))
    submission = api.post(base + "/models/test/inspections/folder", json={"folder": folder})
    submission.raise_for_status()
    run = base + "/inspections/" + submission.json()["id"]
    summary = terminal(api, run)
    assert summary["reviewCount"] == 1
    # A server's own local time can agree with at most one of these two clocks.
    for name in ("Asia/Seoul", "UTC"):
        zone = ZoneInfo(name)
        stamp = datetime.fromisoformat(summary["createdAt"]).astimezone(zone).strftime("%Y-%m-%d_%H%M")
        monkeypatch.setenv("MV_TIMEZONE", name)
        headers = {"x-modu-timezone": "Europe/Berlin"}
        before = datetime.now(zone).replace(microsecond=0)
        result = api.post(run + "/copy", json={"folder": folder}, headers=headers)
        result.raise_for_status()
        snapshot = result.json()["snapshot"]
        after = datetime.now(zone)
        assert stamp + "_폴더 검사 입고" in snapshot and "…" in snapshot
        assert len(snapshot.encode()) <= 255
        copied_at = datetime.strptime(snapshot.rsplit("_복사 ", 1)[1], "%Y-%m-%d_%H%M%S").replace(tzinfo=zone)
        assert before <= copied_at <= after
        photo, = (output / snapshot / "재검").iterdir()
        trial = "비운영 검사 · 현장 판정 아님_"
        assert snapshot.startswith(trial)
        size = (255 - len((trial + "1-.jpg").encode())) // len("한".encode())
        assert photo.name == trial + "1-" + "한" * size + ".jpg"
        assert photo.read_bytes() == (source / original).read_bytes()
        csv = api.get(run + "/results.csv", headers=headers)
        filename = unquote(csv.headers["content-disposition"].split("filename*=UTF-8''", 1)[1])
        assert len(filename.encode()) <= 255 and stamp in filename
        assert original in csv.text
    admin_client(api.app).delete(registry + "/" + registration.json()["id"]).raise_for_status()


def test_second_check_page_ignores_verdict_and_keeps_position_after_agreement(server, sorting_folders, monkeypatch):
    _, api = server
    base = "/api/v2/projects/" + create(api)
    review = base + "/review"
    api.put(review + "/settings", json={"secondCheckPercent": 100, "secondCheckBlind": False}).raise_for_status()
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(sorting_folders / "folders.json"))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(sorting_folders))
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)
    spec = dict(task="classification", mode="inspection", modelId="test", classes=["OK", "NG"],
                policyState={}, policy={"normalLabel": "OK"}, folder=None)
    monkeypatch.setattr(inspection, "freeze_policy", lambda *a, **k: spec.copy())
    monkeypatch.setattr(inspection, "run_policy", lambda *a: spec["policy"])
    monkeypatch.setattr(inspection.routes, "_predict", lambda *a, **k: dict(prediction="OK", verdict="REVIEW"))
    second_person = inspection.actor
    monkeypatch.setattr(inspection, "actor", lambda request: "first")
    submission = api.post(base + "/models/test/inspections/upload",
                          files=[("files", (f"{i}.png", png(), "image/png")) for i in range(7)])
    submission.raise_for_status()
    run = base + "/inspections/" + submission.json()["id"]
    status = terminal(api, run)
    assert status["reviewCount"] == 7
    look(api, run, 1, 3, 7)
    for pid in (1, 3, 4, 6, 7):
        api.post(run + f"/photos/{pid}/decision", json=dict(
            decision="OK" if pid % 2 else "NG", revision=0, policyRevision=status["policyRevision"])).raise_for_status()

    url = run + "/photos?awaitingSecond=true&limit=2"
    for query in ("&verdict=OK", "&changedAfter=0", "&order=defect", "&current=true"):
        assert api.get(url + query).status_code == 422
    first = api.get(url).json()
    assert first["total"] == 5 and first["nextCursor"] == 3
    assert [row["id"] for row in first["items"]] == [1, 3]
    assert first["pendingBefore"] == 0
    assert api.get(run + "/photos?before=4").status_code == 422
    assert api.get(url + "&before=4&after=1").status_code == 422
    monkeypatch.setattr(inspection, "actor", second_person)
    look(api, run, 1, 3)
    item = next(row["id"] for row in api.get(review).json()["items"]
                if row["kind"] == "second" and row["photoId"] == "3")
    for action in ("claim", "agree"):
        api.post(review + "/actions", json=dict(item=item, action=action)).raise_for_status()
    page = api.get(url + "&after=3").json()
    assert [row["id"] for row in page["items"]] == [4, 6] and page["nextCursor"] == 6
    assert page["pendingBefore"] == 1 and page["total"] == 4
    prev = api.get(url + "&before=4").json()
    assert [row["id"] for row in prev["items"]] == [1] and prev["nextCursor"] == 1
    assert prev["pendingBefore"] == 0
    middle = api.get(url + "&before=7").json()
    assert [row["id"] for row in middle["items"]] == [4, 6] and middle["nextCursor"] == 6
    assert middle["pendingBefore"] == 1 and middle["total"] == 4
    end = api.get(url + "&after=6").json()
    assert [row["id"] for row in end["items"]] == [7] and end["nextCursor"] is None
    latest = api.get(url.replace("limit=2", "limit=10")).json()
    assert [row["id"] for row in latest["items"]] == [1, 4, 6, 7]
    assert all(row["secondCheck"] == "pending" for row in latest["items"])
    # The whole first page has been checked in another window. Keep the current
    # photos in view but do not offer an earlier page showing the very same rows.
    first_item = next(row["id"] for row in api.get(review).json()["items"]
                      if row["kind"] == "second" and row["photoId"] == "1")
    for action in ("claim", "agree"):
        api.post(review + "/actions", json=dict(item=first_item, action=action)).raise_for_status()
    now_first = api.get(url + "&after=3").json()
    assert [row["id"] for row in now_first["items"]] == [4, 6]
    assert now_first["pendingBefore"] == 0 and now_first["total"] == 3
    api.put(review + "/settings", json={"secondCheckPercent": 0}).raise_for_status()
    # C3 (adjusted by the worker): the check is off or every pass, and turning it off is a recorded manager's act
    # after which one person's pass is final. Before the cut the three drawn decisions kept waiting here.
    still = api.get(url).json()
    assert still["items"] == [] and still["nextCursor"] is None and still["total"] == 0


@pytest.mark.parametrize("kind", ["__proto__", "OK", "NG", "REVIEW"])
def test_second_check_belongs_only_to_the_current_human_sorting_decision(server, sorting_folders, monkeypatch, kind):
    _, api = server
    created = api.post("/api/v2/projects", json={"name": "종류 분류", "variant": "kinds"})
    created.raise_for_status()
    base = "/api/v2/projects/" + created.json()["id"]
    api.post(base + "/labels", json={"name": kind}).raise_for_status()
    review = base + "/review"
    api.put(review + "/settings", json={"secondCheckPercent": 100, "secondCheckBlind": False}).raise_for_status()
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(sorting_folders / "folders.json"))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(sorting_folders))
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)
    monkeypatch.setattr(inspection.routes, "_predict", lambda *a, **k: dict(prediction=kind, confidence=1., verdict=None))
    second_person = inspection.actor
    monkeypatch.setattr(inspection, "actor", lambda request: "first")
    submission = api.post(base + "/models/test/inspections/upload", files=[
        ("files", ("kind.png", png(), "image/png")),
    ])
    submission.raise_for_status()
    run = base + "/inspections/" + submission.json()["id"]
    assert terminal(api, run)["mode"] == "sorting"
    url = run + "/photos/1/decision"
    policy = api.get(run).json()["policyRevision"]
    decide = {"decision": kind, "override": True, "policyRevision": policy}

    def second():
        return [r for r in api.get(review).json()["items"] if r["kind"] == "second"]

    assert not second()
    look(api, run, 1)
    api.post(url, json={**decide, "revision": 0}).raise_for_status()
    original, = second()
    actions = review + "/actions"
    api.post(actions, json={"item": original["id"], "action": "claim"}).raise_for_status()
    api.delete(url, params={"revision": 1, "policyRevision": policy}).raise_for_status()
    assert not second()
    for action in ("agree", "disagree", "claim"):
        assert api.post(actions, json={"item": original["id"], "action": action}).status_code == 404
    confirmed = api.post(url, json={**decide, "revision": 2})
    confirmed.raise_for_status()
    assert confirmed.json()["secondCheck"] == "pending"
    current, = second()
    assert current["id"] != original["id"]
    assert current["sorting"] and current["decision"] == kind
    before = api.get(run).json()
    assert before["secondCheckVersion"] == 0
    assert before["secondChecks"] == dict(pending=1, agreed=0, disagreed=0, unmatched=0)
    assert api.get(base + "/inspections").json()["items"][0]["secondChecks"] == before["secondChecks"]
    monkeypatch.setattr(inspection, "actor", second_person)
    look(api, run, 1)
    for action in ("claim", "agree"):
        api.post(actions, json={"item": current["id"], "action": action}).raise_for_status()
        after = api.get(run).json()
        assert after["secondCheckVersion"] == (1 if action == "agree" else 0)
        assert after["decisionVersion"] == before["decisionVersion"]
        assert after["secondChecks"] == dict(
            pending=int(action == "claim"), agreed=int(action == "agree"), disagreed=0, unmatched=0)
        for path in ("/photos", "/rows?changedAfter=1"):
            photo, = api.get(run + path).json()["items"]
            assert photo["secondCheck"] == ("agreed" if action == "agree" else "pending")
            assert photo["decision"] == kind and "firstReviewer" not in photo
        row, = csv_reader.DictReader(io.StringIO(api.get(run + "/results.csv").content.decode("utf-8-sig")))
        check, shown, reviewed = list(row)[-3:]    # the time with its zone is the last column of the file
        assert (check, shown) == ("두 사람 확인", "첫 확인자의 이름과 의견 표시 여부") and reviewed.startswith("검토 시각(")
        assert (row[check], row[shown]) == (("동의", "표시했거나 확인할 수 없음") if action == "agree" else ("대기", ""))
    assert not second()


@pytest.mark.parametrize("kind", ["NG", "불합격 마감"])
def test_sorting_keeps_a_failed_photo_closure_separate_from_a_category(server, sorting_folders, monkeypatch, kind):
    _, api = server
    base = "/api/v2/projects/" + create(api)
    api.post(base + "/labels", json={"name": kind}).raise_for_status()
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(sorting_folders / "folders.json"))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(sorting_folders))
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)
    def predict(request, project, model, data, name, **kwargs):
        if name == "unknown.png":
            raise ValueError("unreadable")
        return dict(prediction=kind, confidence=1.0, verdict=None)

    monkeypatch.setattr(inspection.routes, "_predict", predict)
    submission = api.post(base + "/models/test/inspections/upload", files=[
        ("files", ("kind.png", png(), "image/png")),
        ("files", ("unknown.png", b"unreadable", "image/png")),
    ])
    assert submission.status_code == 202, submission.text
    run = base + "/inspections/" + submission.json()["id"]
    status = terminal(api, run)
    assert status["mode"] == "sorting" and status["counts"] == {kind: 1}
    assert status["reviewCount"] == 1 and status["closedFailureCount"] == 0
    original, = api.get(run + "/photos?verdict=REVIEW").json()["items"]
    url = run + f"/photos/{original['id']}/decision"
    guard = {"revision": original["decisionRevision"], "policyRevision": status["policyRevision"]}
    for _ in range(2):
        closed = api.post(url, json={**guard, "decision": "NG", "closureReason": "다시 촬영합니다."})
        assert closed.is_success, closed.text
        status = api.get(run).json()
        assert status["reviewCount"] == 0 and status["closedFailureCount"] == 1
        assert status["counts"]["NG"] == (2 if kind == "NG" else 1)
        copied = api.post(run + "/copy", json={"folder": "out"}).json()
        assert copied["copied"] == {"분류 · " + kind: 1, "불합격 마감": 1}
        guard["revision"] = closed.json()["decisionRevision"]
        undone = api.delete(url, params=guard)
        assert undone.is_success, undone.text
        guard["revision"] = undone.json()["decisionRevision"]
        status = api.get(run).json()
        assert status["closedFailureCount"] == 0 and status["reviewCount"] == 1
        assert status["counts"] == {kind: 1}
        for endpoint in ("/decisions", "/decision-search?q=unknown"):
            records = api.get(base + endpoint).json()["items"]
            failed, = [row for row in records if row["name"] == "unknown.png"]
            assert failed["sorting"] is True and failed["verdict"] == "재검"
            close, undo = failed["overrideHistory"][-2:]
            assert close["decision"] == "NG" and close["closureReason"] == "다시 촬영합니다."
            assert undo["event"] == "undo" and undo["decision"] is None


def test_unreadable_photo_closes_as_rejected_with_audit_reason(server, monkeypatch):
    _, api = server
    base = "/api/v2/projects/" + create(api)
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)
    submission = api.post(base + "/models/test/inspections/upload",
                          files={"files": ("unreadable.png", b"unreadable", "image/png")})
    assert submission.status_code == 202, submission.text
    run = base + "/inspections/" + submission.json()["id"]
    summary = terminal(api, run)
    assert summary["reviewCount"] == 1
    original, = api.get(run + "/photos").json()["items"]
    body = {"revision": original["decisionRevision"], "policyRevision": summary["policyRevision"],
            "closureReason": "장비에서 파일을 다시 받기로 했습니다."}
    url = run + "/photos/1/decision"
    assert api.post(url, json={**body, "decision": "OK"}).status_code == 422
    closed = api.post(url, json={**body, "decision": "NG"})
    assert closed.is_success, closed.text
    assert closed.json()["closureReason"] == body["closureReason"]
    summary = api.get(run).json()
    assert summary["reviewCount"] == 0 and summary["counts"] == {"NG": 1}
    assert api.get(run + "/photos?current=true&verdict=NG").json()["items"][0]["closureReason"] == body["closureReason"]
    assert not api.get(run + "/photos?current=true&verdict=REVIEW").json()["items"]
    records = api.get(base + "/decisions", params={"start": summary["createdAt"][:10]}).json()["items"]
    record, = records
    event, = record["overrideHistory"]
    assert record["verdict"] == "불합격" and event["closureReason"] == body["closureReason"]
    home = next(item for item in api.get("/api/v2/home").json()["items"] if item["projectId"] == base.rsplit("/", 1)[-1])
    assert home["awaitingReviewCount"] == 0


def test_inspection_upload_limit_accepts_five_thousand_photos(server, monkeypatch):
    _, api = server
    path = "/api/v2/projects/" + create(api) + "/models/test/inspections/upload"
    photo = png()
    batch = [("files", (f"{i}.png", photo, "image/png")) for i in range(5001)]
    seen = []

    def collect(request, project, model_id, sources, **kwargs):
        seen.extend((name, stream.read()) for name, stream in sources)
        return dict(id="batch", mode="inspection", modelId=model_id, trial=True)

    monkeypatch.setattr(inspection, "start", collect)
    accepted = api.post(path, files=batch[:-1])
    assert accepted.status_code == 202, accepted.text
    assert seen == [(f"{i}.png", photo) for i in range(5000)]
    rejected = api.post(path, files=batch)
    assert rejected.status_code == 413, rejected.text
    assert rejected.json()["code"] == "too_large"
    assert "5,000장" in rejected.json()["message"]
    assert len(seen) == 5000


def test_inspection_upload_limit_counts_photo_bytes_and_bounds_multipart(server, monkeypatch):
    _, api = server
    path = "/api/v2/projects/" + create(api) + "/models/test/inspections/upload"
    photo = png()
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)
    monkeypatch.setattr(inspection, "MAX_INSPECTION_BYTES", 2 * len(photo) - 1)
    files = [("files", ("x.png", photo, "image/png"))] * 2
    rejected = api.post(path, files=files)
    assert rejected.status_code == 413, rejected.text
    assert "4 GiB" in rejected.json()["message"]
    monkeypatch.setattr(inspection, "MAX_MULTIPART_OVERHEAD", 1)
    oversized = api.post(path, files=files[:1])
    assert oversized.status_code == 413, oversized.text
    assert oversized.json() == rejected.json()


def test_stop_before_first_photo_does_not_publish_an_empty_copy(server, sorting_folders, monkeypatch):
    _, api = server
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(sorting_folders / "folders.json"))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(sorting_folders))
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)
    monkeypatch.setattr(inspection, "launch", lambda *args: None)
    base = "/api/v2/projects/" + create(api)
    submission = api.post(base + "/models/test/inspections/upload", files=[("files", ("x.png", png()))])
    assert submission.status_code == 202
    run = base + "/inspections/" + submission.json()["id"]
    final = api.post(run + "/cancel").json()
    assert final["state"] == "aborted" and final["processed"] == 0 and final["total"] == 1
    before = set(sorting_folders.iterdir())
    refused = api.post(run + "/copy", json={"folder": "out"})
    assert refused.status_code == 409 and refused.json()["code"] == "no_results_to_copy"
    assert set(sorting_folders.iterdir()) == before


def test_cancel_inflight_photo(server, sorting_folders, monkeypatch):
    _, api = server
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(sorting_folders / "folders.json"))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(sorting_folders))
    base = "/api/v2/projects/" + create(api)
    entered = threading.Event()
    release = threading.Event()
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)

    def predict(*args, **kwargs):
        entered.set()
        assert release.wait(10)
        return dict(prediction="nut", confidence=0.8, verdict=None)

    monkeypatch.setattr(inspection.routes, "_predict", predict)
    submission = api.post(
        base + "/models/test/inspections/upload",
        files=[("files", ("x.png", png()))] * 3,
    )
    run = base + "/inspections/" + submission.json()["id"]
    try:
        assert entered.wait(5)
        current = api.get(run + "/results.csv")
        assert "검사 중_" in unquote(current.headers["content-disposition"])
        assert api.delete(base).status_code == 409
        assert api.post(run + "/cancel").json()["state"] == "stopping"
    finally:
        release.set()
    final = terminal(api, run)
    assert final["state"] == "aborted" and final["processed"] == 1
    exported = api.get(run + "/results.csv")
    assert len(list(csv_reader.DictReader(io.StringIO(exported.content.decode("utf-8-sig"))))) == 1
    prefix = "비운영 검사 · 현장 판정 아님_미처리 2장_"
    assert prefix in unquote(exported.headers["content-disposition"])
    copied = api.post(run + "/copy", json={"folder": "out"})
    assert copied.status_code == 200 and copied.json()["snapshot"].startswith(prefix)
    assert sum(copied.json()["copied"].values()) == 1


def test_copy_names_missing_originals_and_never_publishes_empty_folder(server, sorting_folders, monkeypatch):
    app, api = server
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(sorting_folders / "folders.json"))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(sorting_folders))
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)
    monkeypatch.setattr(inspection.routes, "_predict", lambda *args, **kwargs: dict(
        prediction="nut", confidence=1.0, verdict=None))
    pid = create(api)
    base = "/api/v2/projects/" + pid
    submitted = api.post(base + "/models/test/inspections/upload",
                         files=[("files", (f"{i}.png", png(i + 10))) for i in range(2)])
    assert submitted.status_code == 202
    jid = submitted.json()["id"]
    run = base + "/inspections/" + jid
    assert terminal(api, run)["processed"] == 2
    root = next(app.state.project_dir.glob(f"*-{pid}")) / "v2" / "inspections" / jid
    (root / "2").unlink()
    partial = api.post(run + "/copy", json={"folder": "out"})
    assert partial.status_code == 200
    assert partial.json()["snapshot"].startswith("비운영 검사 · 현장 판정 아님_원본 없음 1장_")
    assert sum(partial.json()["copied"].values()) == 1
    (root / "1").unlink()
    before = set(sorting_folders.iterdir())
    refused = api.post(run + "/copy", json={"folder": "out"})
    assert refused.status_code == 409 and refused.json()["code"] == "copy_originals_missing"
    assert set(sorting_folders.iterdir()) == before


def test_legacy_status_counts_track_evidence_and_do_not_read_photo_rows(tmp_path):
    import sqlite3
    from backend.api.v2 import inspection_counts

    with inspection.connection(tmp_path) as db:
        db.execute("CREATE TABLE photos(id INTEGER PRIMARY KEY, result TEXT, decision TEXT)")
        db.executemany("INSERT INTO photos VALUES(?,?,NULL)", [(i, '{"verdict":"OK"}') for i in range(100)])
    inspection_counts.ensure(tmp_path)
    with inspection.connection(tmp_path) as db:
        db.execute("""INSERT INTO evidence VALUES(0,'{"needsReview":true}')""")
        db.execute("""INSERT OR REPLACE INTO evidence VALUES(1,'{"needsReview":true}')""")
        db.execute("""INSERT OR REPLACE INTO evidence VALUES(1,'{"needsReview":false}')""")
        db.execute("UPDATE photos SET decision='NG' WHERE id=1")
        db.execute("DELETE FROM photos WHERE id=2")
        db.execute("INSERT INTO photos VALUES(100,NULL,NULL)")
        def forbid_scan(action, table, column, database, trigger):
            if action == sqlite3.SQLITE_READ and table in ("photos", "evidence", "status_items"):
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK
        db.set_authorizer(forbid_scan)
        total, blocked, buckets = inspection_counts.read(db)
        assert total == 100 and blocked == 1
        assert {(r["bucket"], r["pending"]):r["n"] for r in buckets} == {
            ("OK", 0):97, ("NG", 0):1, ("REVIEW",1):1}


def test_existing_status_database_adds_an_index_for_reject_suspension_once(tmp_path):
    from backend.api.v2 import inspection_counts
    with inspection.connection(tmp_path) as db:
        db.execute("CREATE TABLE photos(id INTEGER PRIMARY KEY, result TEXT, decision TEXT)")
        inspection_counts.initialize(db)
        db.execute("DROP INDEX held_reject_ids")
        db.executemany("INSERT INTO photos VALUES(?,?,NULL)",
                       [(i, json.dumps(dict(verdict="REVIEW", reason="reject_sample" if i else "reject_suspended")))
                        for i in range(100)])
    inspection_counts.ensure(tmp_path)
    inspection_counts.ensure(tmp_path)
    with inspection.connection(tmp_path) as db:
        assert inspection_counts.held_reject_count(db) == 1
        called = []
        db.set_trace_callback(called.append)
        db.execute("UPDATE photos SET decision='NG' WHERE id=0")
        assert inspection_counts.held_reject_count(db) == 1
        plan = db.execute("EXPLAIN QUERY PLAN " + called[-1]).fetchall()
        assert any("held_reject_ids" in row[-1] for row in plan)


def test_segmentation_review_reason_distinguishes_a_hold_from_a_score_in_the_band(server, monkeypatch):
    _, api = server
    base = "/api/v2/projects/" + create(api, task="segmentation")
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)
    spec = dict(task="segmentation", mode="inspection", modelId="test", classes=["OK", "NG"],
                policyState={}, policy={"reviewThreshold": .6, "automaticPassSuspended": True},
                holdCountRecorded=True, folder=None)
    monkeypatch.setattr(inspection, "freeze_policy", lambda *args, **kwargs: spec.copy())
    monkeypatch.setattr(inspection, "run_policy", lambda *args: spec["policy"])

    def predict(request, project, model, data, name, **kwargs):
        return dict(verdict="REVIEW", verdictAtThreshold="OK" if name == "held.png" else "REVIEW",
                    regions=[], threshold=.6)

    monkeypatch.setattr(inspection.routes, "_predict", predict)
    # The faked prediction is the engine: the stand-in model has no folder that could be opened before the first photo.
    monkeypatch.setattr(inspection, "open_runtime", lambda *_: None)
    submission = api.post(base + "/models/test/inspections/upload",
                          files=[("files", (name, png())) for name in ("held.png", "band.png")])
    submission.raise_for_status()
    run = base + "/inspections/" + submission.json()["id"]
    summary = terminal(api, run)
    assert summary["heldGoodReviewCount"] == 1 and summary["reviewCount"] == 2
    rows = {item["name"]: item for item in api.get(run + "/photos").json()["items"]}
    for name, reason in (("held.png", "pass_candidate_held"), ("band.png", "low_confidence")):
        assert rows[name]["reason"] == rows[name]["reasonCode"] == reason
        assert rows[name]["verdict"] == "REVIEW" and rows[name]["decision"] is None


def test_legacy_hold_preserves_specific_reasons_and_the_original_event():
    result = dict(verdict="REVIEW", verdictAtThreshold="OK", reason="low_confidence", heldModelGood=True)
    row = dict(result=json.dumps(result), decision=None)
    assert inspection.values(row)["reason"] == "pass_candidate_held"
    assert json.loads(row["result"]) == result
    for variant in (dict(heldModelGood=False), dict(verdictAtThreshold="REVIEW"),
                    dict(sampleOf="OK"), dict(processingError="unreadable"),
                    dict(reason="audit_sample"), dict(reason="trial_run"), dict(reason="model_not_designated")):
        original = dict(result, **variant)
        actual = inspection.values(dict(row, result=json.dumps(original)))
        assert actual["reason"] == original["reason"] and actual["verdict"] == "REVIEW"


def test_review_order_across_pages_and_held_load(server, monkeypatch):
    _, api = server
    base = "/api/v2/projects/" + create(api)
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)
    spec = dict(task="classification", mode="inspection", modelId="test", classes=["OK", "NG"],
                policyState={}, policy={"normalLabel": "OK", "automaticPassSuspended": True},
                holdCountRecorded=True, folder=None)
    monkeypatch.setattr(inspection, "freeze_policy", lambda *args, **kwargs: spec.copy())
    monkeypatch.setattr(inspection, "run_policy", lambda *args: spec["policy"])
    rows = [("OK", .99), ("NG", .8), ("NG", None), ("NG", .8)]
    def predict(request, project, model, data, name, **kwargs):
        label, confidence = rows[int(name[0])]
        return dict(prediction=label, confidence=confidence, verdict="REVIEW", heldModelGood=label=="OK")
    monkeypatch.setattr(inspection.routes, "_predict", predict)
    submission = api.post(base + "/models/test/inspections/upload",
                          files=[("files", (f"{i}.png", png())) for i in range(4)])
    submission.raise_for_status()
    run = base + "/inspections/" + submission.json()["id"]
    summary = terminal(api, run)
    assert summary["automaticPassHeld"] and summary["heldGoodReviewCount"] == 1
    assert summary["decisionVersion"] == 0
    assert api.get(run + "/photos?changedAfter=0").json() == {"items": [], "nextCursor": None, "total": None}
    page = api.get(run + "/rows?order=defect&limit=2").json()
    tail = api.get(run + f"/rows?order=defect&limit=2&after={page['nextCursor']}").json()
    ordered = page["items"] + tail["items"]
    assert [r["id"] for r in ordered] == [3, 2, 4, 1]
    assert ordered[0]["defectScore"] is None and ordered[1]["defectScore"] == .8
    queue = api.get(base + "/review").json()["items"]
    assert [int(r["photoId"]) for r in queue] == [3, 2, 4, 1]
    api.post(run + "/photos/1/decision", json={"decision": "NG"}).raise_for_status()
    assert api.get(run).json()["heldGoodReviewCount"] == 1
    # An already reviewed row does not belong to the pending list, even when it is a hold.
    for order, expected in (("id", [2, 3, 4]), ("defect", [3, 2, 4])):
        url = run + f"/photos?current=true&order={order}&verdict=REVIEW&limit=2"
        first = api.get(url).json()
        second = api.get(url + f"&after={first['nextCursor']}").json()
        assert first["total"] == 3 and second["total"] is None and second["nextCursor"] is None
        assert [row["id"] for row in first["items"] + second["items"]] == expected
    look(api, run, 2)
    api.post(run + "/photos/2/decision", json={"decision": "OK"}).raise_for_status()
    final = api.get(run).json()
    for order in ("id", "defect"):
        for verdict, ids in (("OK", {2}), ("NG", {1}), ("REVIEW", {3, 4})):
            data = api.get(run + f"/rows?current=true&order={order}&verdict={verdict}").json()
            assert data["total"] == (final["reviewCount"] if verdict == "REVIEW" else final["counts"][verdict])
            assert {row["id"] for row in data["items"]} == ids
            assert all(row["verdict"] == "REVIEW" for row in data["items"])
        assert api.get(run + f"/photos?order={order}&verdict=REVIEW").json()["total"] == 4
    assert final["decisionVersion"] == 2
    # Reversing and restoring a decision between two reads leaves the same totals.
    path = run + "/photos/2/decision"
    undone = api.delete(path, params={"revision": 1, "policyRevision": final["policyRevision"]})
    undone.raise_for_status()
    assert api.get(run).json()["decisionVersion"] == 3
    api.post(path, json={"decision": "OK", "revision": undone.json()["decisionRevision"],
                         "policyRevision": final["policyRevision"]}).raise_for_status()
    latest = api.get(run).json()
    assert latest["decisionVersion"] == 4 and latest["counts"] == final["counts"]
    url = run + "/rows?changedAfter=0&limit=1"
    changed = api.get(url).json()
    assert changed["nextCursor"] == 1 and [r["id"] for r in changed["items"]] == [1]
    tail = api.get(url + "&after=1").json()
    assert tail["nextCursor"] is None and len(tail["items"]) == 1
    changed = api.get(run + "/photos?changedAfter=2").json()
    assert changed["items"] == tail["items"]
    assert [(r["id"], r["decision"], r["decisionRevision"]) for r in changed["items"]] == [(2, "OK", 3)]
    assert api.get(run + "/photos?changedAfter=4").json()["items"] == []
    for option in ("current=true", "order=defect", "verdict=REVIEW"):
        assert api.get(url + "&" + option).status_code == 422


def test_blind_audit_uses_photo_number_even_across_review_pages(server, monkeypatch):
    from backend.api.v2 import decision_records, store
    from backend.tests.test_operating_model import _project

    app, api = server
    pid = create(api)
    project = _project(app, pid)
    base = "/api/v2/projects/" + pid
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)
    spec = dict(task="classification", mode="inspection", modelId="test", classes=["OK", "NG"],
                policyState={}, policy={"normalLabel": "OK"}, holdCountRecorded=True, folder=None)
    monkeypatch.setattr(inspection, "freeze_policy", lambda *args, **kwargs: spec.copy())
    monkeypatch.setattr(inspection, "run_policy", lambda *args: spec["policy"])

    def predict(request, project, model, data, name, **kwargs):
        return dict(prediction="NG", confidence=[.6, .8, .95, .9][int(name[0])], verdict="REVIEW")

    monkeypatch.setattr(inspection.routes, "_predict", predict)
    submission = api.post(base + "/models/test/inspections/upload",
                          files=[("files", (f"{i}.png", png())) for i in range(4)])
    submission.raise_for_status()
    jid = submission.json()["id"]
    run = base + "/inspections/" + jid
    assert terminal(api, run)["state"] == "completed"
    # An existing inspection already has scores saved in both stores. Never sort an audit by them.
    with inspection.connection(inspection.home(project) / jid) as db, db:
        db.execute("""UPDATE photos SET result=json_set(result,'$.fieldAssignment',json('{"stream":"audit"}'))
                      WHERE id IN (1,3)""")
    with decision_records.connection(store.v2_dir(project)) as db, db:
        db.execute("""UPDATE mes.decisions SET body=json_set(body,'$.fieldAssignment',json('{"stream":"audit"}'))
                      WHERE json_extract(body,'$.rowId') IN (1,3)""")
    url = run + "/photos?current=true&order=defect&verdict=REVIEW&limit=1"
    ids = []
    after = 0
    for _ in range(4):
        page = api.get(url + f"&after={after}").json()
        ids.append(page["items"][0]["id"])
        after = page["nextCursor"]
    assert ids == [1, 3, 4, 2] and after is None
    queue = api.get(base + "/review").json()["items"]
    assert [int(r["photoId"]) for r in queue] == ids
    assert all(r.get("defectScore") is None for r in queue[:2])
    assert queue[2]["defectScore"] == .9


@pytest.mark.parametrize("change", ["hold", "verdict"])
def test_copy_discards_an_in_progress_snapshot_if_review_changes(monkeypatch, tmp_path, change):
    from backend.tests.test_polish_safety import receipt, snapshot

    receipt(tmp_path)
    saved_copy = inspection.copy_file
    changed = False

    def review_during_copy(*args):
        nonlocal changed
        saved_copy(*args)
        with inspection.connection(tmp_path) as db:
            if change == "hold":
                db.execute("insert into evidence values(1,?)", (json.dumps(dict(needsReview=True)),))
            else:
                db.execute("update photos set decision='NG' where id=1")
        changed = True

    monkeypatch.setattr(inspection, "copy_file", review_during_copy)
    with pytest.raises(inspection.ApiV2Error) as error:
        snapshot(tmp_path)
    assert changed
    assert error.value.code == "copy_results_changed"
    assert not any(path.is_dir() for path in tmp_path.iterdir())
    monkeypatch.setattr(inspection, "copy_file", saved_copy)
    if change == "verdict":
        assert snapshot(tmp_path)["copied"] == {"불합격": 1}
    else:
        with pytest.raises(inspection.ApiV2Error) as error:
            snapshot(tmp_path)
        assert error.value.code == "needs_review"


@pytest.mark.parametrize("interrupt", [False, True])
def test_overlapping_review_commits_verify_every_revision_and_keep_both_ledgers_atomic(
    monkeypatch, tmp_path, interrupt,
):
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import contextmanager
    from types import SimpleNamespace

    from backend.api.v2 import decision_records, shown
    from backend.api.v2.errors import ApiV2Error
    from backend.tests.test_polish_safety import receipt

    project = {"project_dir": tmp_path, "task": "classification"}
    root = inspection.home(project) / ("a" * 32)
    root.mkdir(parents=True)
    receipt(root, result=dict(verdict="REVIEW"))
    spec = dict(mode="inspection", modelId="m")
    policy = inspection.policy_revision(root.name, spec)
    connect = inspection.connection
    with connect(root) as db:
        db.execute("update run set spec=?", (json.dumps(spec),))
        db.executemany("insert into photos values(?,?,?,NULL,NULL,NULL)",
                       [(i, f"{i}.png", '{"verdict":"REVIEW"}') for i in (2, 3, 4)])
    inspection.store.metadata(project)   # the answer to a pass reads the catalogue, which would take the lock to make it
    requests = [(1, "NG", policy), (1, "NG", policy), (2, "NG", "stale"), (3, "OK", policy), (4, "NG", policy)]
    # The photo to pass was opened, a second ago.
    shown.record(project, "담당", shown.inspected(root.name, 3), time.monotonic() - 1)
    barrier = threading.Barrier(len(requests))
    lock = inspection.store.project_lock(project)
    groups = []
    ready = []
    ensure = inspection.inspection_counts.ensure
    acquired = threading.local()

    def check_ready(path):
        # A schema read before joining the group can block on the previous disk sync.
        ready.append((path, getattr(acquired, "inside", False)))
        ensure(path)

    class Turn:
        def __init__(self, _):
            self.queued = False

        def __enter__(self):
            assert self.acquire(timeout=10)

        def __exit__(self, *args):
            self.release()

        def acquire(self, *, timeout):
            # A caller can check for its peer's answer more than once.
            if not self.queued:
                barrier.wait(timeout=10)
                self.queued = True
            acquired.inside = lock.acquire(timeout=timeout)
            return acquired.inside

        def release(self):
            acquired.inside = False
            lock.release()

    @contextmanager
    def commit(path, **options):
        groups.append(path)
        with connect(path, **options) as db:
            yield db
            if interrupt:
                raise OSError("interrupted during save")

    monkeypatch.setattr(inspection.store, "project_lock", Turn)
    monkeypatch.setattr(inspection.inspection_counts, "ensure", check_ready)
    monkeypatch.setattr(inspection.routes, "_project", lambda request: project)
    monkeypatch.setattr(inspection, "context", lambda request, jid: root)
    monkeypatch.setattr(inspection, "connection", commit)

    def confirm(i):
        pid, value, revision = requests[i]
        name = "담당" if i < 4 else "확인"
        request = SimpleNamespace(state=SimpleNamespace(team_actor=dict(username=name)))
        try:
            response = inspection.change_decision(request, "p", root.name, pid, value, 0, revision)
            return response["decision"]
        except ApiV2Error as e:
            return e.code
        except OSError:
            return "interrupted"

    with ThreadPoolExecutor(max_workers=len(requests)) as workers:
        answers = list(workers.map(confirm, range(len(requests))))
    assert groups == [root, root]  # same run, two reviewers
    assert ready == [(root, True), (root, True)]
    assert not any(path == root for path, _ in inspection._waiting_reviews)
    with connect(root) as db, decision_records.connection(root.parent.parent) as audit:
        rows = list(map(tuple, db.execute("select id,decision,reviewer from photos where decision is not null order by id")))
        records = [json.loads(r[0]) for r in audit.execute("select body from mes.decisions order by id")]
        if interrupt:
            assert answers == ["interrupted"] * len(requests)
            assert rows == records == []
            return
        assert sorted(answers[:2]) == ["NG", "revision_conflict"]
        # The pass is recorded; the answer says re-check, because this fragment of a project has no settings to read.
        assert answers[2:] == ["policy_changed", "REVIEW", "NG"]
        assert rows == [(1, "NG", "담당"), (3, "OK", "담당"), (4, "NG", "확인")]
        assert [(v["rowId"], v["humanVerdict"], v["overrideHistory"][0]["actor"]) for v in records] == rows
        assert all(len(v["overrideHistory"]) == 1 for v in records)


def _repeat_run(api, base, *pixels):
    """Submit the same pixels under separate names, as a folder inspection can do."""
    from backend.tests.test_crosscheck_verdict import terminal as ready

    files = [("files", (f"repeat-{i}.png", png(dot=dot), "image/png")) for i, dot in enumerate(pixels, 1)]
    sent = api.post(base + "/models/model/inspections/upload", files=files)
    assert sent.status_code == 202, sent.text
    run = base + "/inspections/" + sent.json()["id"]
    state = ready(api, run)
    assert state["state"] in ("completed", "needs_review")
    return run, state


def test_grouped_rejection_returns_every_copy_before_the_next_stale_pass_can_commit(server, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from types import SimpleNamespace

    from backend.api.v2 import carried, decision_records, store
    from backend.tests.test_crosscheck_verdict import decide, goodbad, held_pass, stand_in

    app, api = server
    _, base, project = goodbad(app, api, "연속 확정과 같은 사진")
    stand_in(monkeypatch, held_pass)
    first, summary = _repeat_run(api, base, 1)
    decide(api, first, summary, 1, "OK", 0).raise_for_status()
    run, summary = _repeat_run(api, base, 1, 1, 2, 3)
    other, _ = _repeat_run(api, base, 1, 1)
    # C1 (adjusted by the worker): no pass is carried, so the copies this test returned no longer exist. The new
    # safe outcome is asserted here: the later inspections repeat nothing and wait for a person; the grouped
    # decisions below then run on photos that each start at revision 0, and no stale pass can exist to commit.
    assert [row["decision"] for row in api.get(run + "/photos").json()["items"]] == [None, None, None, None]
    assert api.get(other).json()["counts"].get("OK", 0) == 0

    # All four callers have read the same revisions before the first write starts.
    # Record the exact admission order without a fixed delay or a mock decision.
    joined = [threading.Event() for _ in range(4)]

    class Group(list):
        def append(self, entry):
            super().append(entry)
            joined[len(self) - 1].set()

    root = inspection.home(project) / summary["id"]
    key = root, inspection.actor(SimpleNamespace(state=SimpleNamespace()))
    monkeypatch.setitem(inspection._waiting_reviews, key, Group())
    writes = [(1, "NG", 0), (2, "OK", 0), (3, "NG", 0), (4, "OK", 0)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        pending = []
        with store.project_lock(project):
            for ready, args in zip(joined, writes, strict=True):
                pending.append(pool.submit(decide, api, run, summary, *args))
                assert ready.wait(10)
        answers = [task.result() for task in pending]

    assert [answer.status_code for answer in answers] == [200, 200, 200, 200], [a.text for a in answers]
    assert key not in inspection._waiting_reviews
    assert carried.idle(30)
    with decision_records.connection(store.v2_dir(project)) as db:
        assert not db.execute("select 1 from mes.carry_pending").fetchall()
        bodies = [json.loads(body) for body, in db.execute("select body from mes.decisions")]
        assert not any(item.get("carriedDecision") for item in bodies), bodies
    rows = api.get(run + "/photos").json()["items"]
    # The second photo shows the same picture as the first, whose reject was saved before it: that pass does not leave.
    assert [r["decision"] for r in rows] == ["NG", "REVIEW", "NG", "OK"]
    assert rows[1]["recordedVerdict"] == "OK" and rows[1]["handoutStop"]["code"] == "conflicting_decisions"
    # The other inspection of the same picture repeats neither the pass nor the reject made after it was read.
    assert [r["decision"] for r in api.get(other + "/photos").json()["items"]] == [None, None]
    assert api.get(other).json()["counts"].get("OK", 0) == 0


@pytest.mark.parametrize("disagreement", [False, True])
def test_today_groups_returned_copies_and_opens_the_first_reviewable_photo(server, monkeypatch, disagreement):
    from backend.tests.test_crosscheck_verdict import decide, disagree, goodbad, held_pass, stand_in

    app, api = server
    pid, base, _ = goodbad(app, api, "되돌아온 사진의 첫 확인")
    stand_in(monkeypatch, held_pass)
    first, summary = _repeat_run(api, base, 5)
    with monkeypatch.context() as person:
        person.setattr(inspection, "actor", lambda request: "첫 확인")
        decide(api, first, summary, 1, "OK", 0).raise_for_status()
    second, _ = _repeat_run(api, base, 5, 5)
    third, _ = _repeat_run(api, base, 5)
    # C1 (adjusted by the worker): no pass is carried, so there are no copies to return and group. The test keeps
    # its steps and asserts the new safe outcome: the later inspections repeat nothing and wait for a person.
    assert [api.get(path).json()["counts"].get("OK", 0) for path in (second, third)] == [0, 0]
    if disagreement:
        # Turning the check on asks a second person about the first person's pass (C3).
        api.put(base + "/review/settings", json={"secondCheckPercent": 100, "secondCheckBlind": False}).raise_for_status()
    another = create(api, "다른 프로젝트에서 읽는 오늘")
    today = "/review?summary=true&includeOtherProjects=true"
    # Nothing was repeated, so turning the check on returns nothing in the other inspections.
    assert (api.get(base + today).json()["counts"].get("blocked") or 0) == 0
    if disagreement:
        disagree(api, base)
    else:
        decide(api, first, summary, 1, "NG", 1, override=True).raise_for_status()

    # Only the first photo can be returned (by the disagreement); the later inspections' photos wait for a person
    # in the queue as they did from the start, never as a pass, and another project reads the same list.
    other = api.get(f"/api/v2/projects/{another}" + today).json()
    assert pid not in other["unavailable"]
    primary = api.get(base + today).json()
    assert primary["items"] == other["otherProjects"][pid]
    assert (primary["counts"].get("blocked") or 0) == (1 if disagreement else 0)
    queue = {(r.get("run"), str(r.get("photoId"))) for r in api.get(base + "/review", params=dict(limit=500)).json()["items"]
             if r["kind"] in ("inspection", "blocked")}
    later = {(path.split("/")[-1], str(i)) for path, count in ((second, 2), (third, 1)) for i in range(1, count + 1)}
    assert later <= queue, (later, queue)
    for path in (second, third):
        rows = api.get(path + "/photos").json()["items"]
        assert all(r["decision"] is None and not r.get("decisionSourceRun") for r in rows), rows
        assert api.get(path).json()["counts"].get("OK", 0) == 0
    if disagreement:
        assert api.get(first + "/photos").json()["items"][0]["returnedForDisagreement"]


@pytest.mark.parametrize("legacy", [False, True])
def test_review_queue_does_not_block_inspection_commit_while_reading_run(tmp_path, monkeypatch, legacy):
    import sqlite3
    from types import SimpleNamespace

    from backend.api.v2 import decision_records, review_queue, store

    project = {"id": "p", "project_dir": tmp_path}
    directory = store.v2_dir(project)
    root = inspection.home(project) / ("a" * 32)
    root.mkdir(parents=True)
    with inspection.connection(root) as db, decision_records.connection(directory) as records:
        db.execute("create table run (spec text)")
        db.execute("insert into run values (?)", (json.dumps(dict(task="anomaly", displayName="진행 중", trial=True)),))
        db.execute("create table photos (id integer primary key, result text)")
        for pid in range(1, 5):
            (root / str(pid)).touch()
            db.execute("insert into photos values (?,?)", (pid, json.dumps({"score": pid / 10})))
            item = dict(decisionId=f"{root.name}-{pid}", source="run", name=f"{pid}.png", verdict="재검",
                        time="2026-01-01T00:00:00Z", reasons=[], overrideHistory=[])
            if not legacy:
                item.update(runId=root.name, rowId=pid, defectScore=pid / 10)
            decision_records.save(records, item)

    connect = sqlite3.connect
    commits = []

    with inspection.connection(root) as worker:
        worker.execute("pragma busy_timeout=0")

        def commit():
            decision_records.begin_run_write(worker, root)
            worker.execute("update photos set result=result where id=1")
            worker.execute("update mes.decisions set body=body where id=?", (f"{root.name}-1",))
            worker.commit()
            commits.append(True)

        def read_run(path, *args, **kwargs):
            if str(path).startswith((root / "run.sqlite").as_uri()):
                # A writer needs both files just before the reader opens the run.
                commit()
            return connect(path, *args, **kwargs)

        monkeypatch.setattr(sqlite3, "connect", read_run)
        request = SimpleNamespace(state=SimpleNamespace())
        queue = review_queue.entries(project, {"photos": {}}, request)
        try:
            first = next(queue)
            assert commits
            assert first["runDisplayName"] == "진행 중" and first["trial"]
            assert first["photoId"] == "4" and first["defectScore"] == .4
            commit()  # A partial page may keep its generator alive.
            assert next(queue)["photoId"] == "3"
        finally:
            queue.close()


def test_review_snapshot_preserves_blind_order_and_only_checks_valid_latest_decisions(server):
    from backend.api.v2 import decision_records, store
    from backend.tests.test_operating_model import _project

    app, api = server
    project_id = create(api)
    project = _project(app, project_id)
    with store.transaction(project) as state:
        state["secondCheckPercent"] = 100
    root = inspection.home(project) / ("b" * 32)
    root.mkdir(parents=True)
    event = dict(event="decision", actor="first", decision="NG", revision=2)
    with inspection.connection(root) as db, decision_records.connection(store.v2_dir(project)) as ledger:
        db.execute("create table run (spec text)")
        db.execute("insert into run values (?)", (json.dumps({"displayName": "두 번째 확인"}),))
        for pid, history in enumerate([[], [], [event, "incomplete"], [dict(event, revision=1), event]], 1):
            (root / str(pid)).touch()
            item = dict(decisionId=f"{root.name}-{pid}", runId=root.name, rowId=pid, source="run",
                        name=f"{pid}.png", verdict="불합격" if history else "재검", humanVerdict="NG" if history else None,
                        time="2026-01-01T00:00:00Z", reasons=[], overrideHistory=history,
                        fieldAssignment={"stream": "audit"} if pid == 1 else None, defectScore=pid / 10)
            ledger.execute("insert into mes.decisions values (?,?,?)", (item["decisionId"], item["time"], json.dumps(item)))

    queue = api.get(f"/api/v2/projects/{project_id}/review").json()["items"]
    assert [(item["kind"], item["photoId"], item["defectScore"]) for item in queue] == [
        ("inspection", "1", None), ("second", "4", .4), ("inspection", "2", .2)
    ]
    # The second check is blind by default: the first decision is not sent with the item.
    assert "decision" not in queue[1] and queue[1]["blind"] and queue[1]["id"].endswith("/2")


@pytest.mark.parametrize("percent", [0, 100])
def test_historical_correction_without_a_run_does_not_hide_open_review(server, percent):
    from backend.api.v2 import decision_records, store
    from backend.tests.test_operating_model import _project

    app, api = server
    project_id = create(api)
    project = _project(app, project_id)
    with store.transaction(project) as state:
        state["secondCheckPercent"] = percent
    root = inspection.home(project) / ("e" * 32)
    root.mkdir(parents=True)
    with inspection.connection(root) as db, decision_records.connection(store.v2_dir(project)) as ledger:
        db.execute("create table run (spec text)")
        db.execute("insert into run values (?)", (json.dumps({"displayName": "확인할 검사"}),))
        common = dict(source="run", name="part.png", time="2026-01-01T00:00:00Z", reasons=[])
        decision_records.save(ledger, dict(common, decisionId="historical", verdict="불합격", humanVerdict="NG",
                                           overrideHistory=[{"at": common["time"], "decision": "NG"}]))
        for pid, event in enumerate([None, dict(event="decision", actor="first", decision="NG", revision=1)], 1):
            (root / str(pid)).touch()
            decision_records.save(ledger, dict(common, decisionId=f"{root.name}-{pid}", runId=root.name, rowId=pid,
                                               verdict="불합격" if event else "재검", humanVerdict="NG" if event else None,
                                               overrideHistory=[event] if event else []))
    response = api.get(f"/api/v2/projects/{project_id}/review")
    response.raise_for_status()
    assert [(row["kind"], row["photoId"]) for row in response.json()["items"]] == (
        [("inspection", "1"), ("second", "2")] if percent else [("inspection", "1")])


def test_open_review_with_unresolvable_origin_is_not_reported_complete(server):
    from backend.api.v2 import decision_records, store
    from backend.tests.test_operating_model import _project

    app, api = server
    project_id = create(api)
    project = _project(app, project_id)
    with decision_records.connection(store.v2_dir(project)) as ledger:
        decision_records.save(ledger, dict(source="run", name="part.png", time="2026-01-01T00:00:00Z",
                                           reasons=[], decisionId="unresolved", verdict="재검", overrideHistory=[]))
    response = api.get(f"/api/v2/projects/{project_id}/review")
    assert response.status_code == 409 and response.json()["code"] == "review_origin_missing"
