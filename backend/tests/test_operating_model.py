"""운영 모델 contract: explicit designation, its append-only history, migration, permissions and the operation block."""
from __future__ import annotations

import json
import time

import pytest

from backend.tests.drift_seed import WATCH_OFF, baseline
from backend.tests.model_fixture import write_model
from backend.api.v2 import designation, drift_watch, missed_evidence, photo_pages, store
from backend.tests.stored_answers import classified, found_or_lost, lost_box
from backend.tests.test_api_v2 import save_good_label, create, imported, png, server, train, wait  # noqa: F401  (fixtures)
from backend.tests.test_stored_misses_2026_12_24 import assert_changed_good, change_good, uncounted
from backend.tests.evaluation_record import with_measured_files
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)


def _project(app, pid):
    from backend.api.routes_project import _load_project_unfenced
    from pathlib import Path
    folder = next(Path(app.state.project_dir).glob(f"*-{pid}"))
    return _load_project_unfenced(folder)



@pytest.fixture
def defect_evidence(monkeypatch):
    """A stored evaluation that holds a few defect photos and no miss: the exception dialog refuses an evaluation
    without any defect photo, and these tests are about what happens after a manager saw real evidence."""
    monkeypatch.setattr(designation, "stored_pass_facts", lambda *args, **kw: dict(
        split="val", total=8, defects=4, missed=0, overcalls=0, missedLocations=None))


def stand_in_weights(project, model_id, name="best_model.pt"):
    """A model of these tests is never opened, but a designation names the files it accepts: it needs one."""
    from pathlib import Path
    folder = Path(project["models_dir"]) / model_id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(b"stand-in weights of " + model_id.encode())


def judged_by(project, model_id):
    """What a hand-made record of a pass says about the operating model that gave it, as the product stores it.

    A pass that does not name these files is a stop by itself (``model_files`` of ``pass_stops``), so a test about
    another rule names them."""
    from backend.api.v2 import model_binding
    files = model_binding.load(project, model_id)
    return dict(modelFingerprint=files.digest,
                designationRevision=len(designation.history(store.metadata(project)[0])))


def named_files(project, model_id):
    """``judged_by`` for a stand-in of the line's evaluation: a model that is never opened gets a file to name."""
    from pathlib import Path
    folder = Path(project["models_dir"]) / model_id
    if not (folder.is_dir() and any(folder.iterdir())):
        stand_in_weights(project, model_id)
    return judged_by(project, model_id)


def mark_designated(project_dir, pid, model_id):
    """For tests that stand in a fake model id: record it as the designated operating model."""
    from backend.api.routes_project import _load_project_unfenced
    from pathlib import Path
    project = _load_project_unfenced(next(Path(project_dir).glob(f"*-{pid}")))
    designation.migrate(project)
    with photo_pages.connection(project) as db:
        meta, _ = photo_pages.metadata(db)
        meta["activeModelId"] = model_id
        meta[drift_watch.REFERENCE] = baseline(model_id)   # the route makes one from the stored evaluation
        meta[designation.HISTORY] = [*meta.get(designation.HISTORY, []), dict(
            id="test", at="2026-12-08T00:00:00+00:00", actor="test", origin="designation", modelId=model_id)]
        db.execute("UPDATE meta SET body=? WHERE id=1", (json.dumps(meta),))


def _forget_contract(project):
    """Make the project look like one saved before the explicit contract (no history key, nothing designated)."""
    with photo_pages.connection(project) as db:
        meta, _ = photo_pages.metadata(db)
        meta.pop(designation.HISTORY, None)
        meta.pop("activeModelId", None)
        db.execute("UPDATE meta SET body=? WHERE id=1", (json.dumps(meta),))


def _train_pair(server):
    app, api = server
    pid = create(api, "운영 모델")
    imported(api, pid)
    first = train(api, pid)["modelId"]
    second = train(api, pid)["modelId"]
    return app, api, pid, first, second


@pytest.fixture(scope="module")
def two_models(server):  # noqa: F811
    return _train_pair(server)


def _spatial_pair(server, cache=None, monkeypatch=None):
    """A segmentation project with two finished models that stand in for trained ones. The manager exception exists
    only for the spatial types (a classification candidate that is not shown to miss rarely is always held), so the
    tests of the exception dialog work on this project; training a real spatial model is not needed for them."""
    from pathlib import Path

    app, api = server
    pid = create(api, "공간 운영 모델", "segmentation")
    project = _project(app, pid)
    models = ["job_spatial_a", "job_spatial_b"]
    for model in models:
        stand_in_weights(project, model)
    with store.transaction(project) as state:
        for model in models:
            store.add_job(state, model, "training", last_state="done")
    for model in models:
        seed_approved_dense_fixture(project, model, cache, monkeypatch)
    return app, api, pid, *models


@pytest.fixture
def two_spatial_models(server, monkeypatch, tmp_path):  # noqa: F811
    from backend.api.v2 import routes

    # The stand-in models have no training receipt in this installation; designation reads the saved state of the job.
    monkeypatch.setattr(routes, "_job_state_view", lambda request, project, job_id, entry, **kw: dict(
        id=job_id, projectId=project["id"], kind="training", state="done", stage="done"))
    return _spatial_pair(server, tmp_path / "weights", monkeypatch)


def _designate(api, pid, model, reason="검증 결과를 확인함", expected=...):
    body = {"reason": reason}
    if expected is not ...:
        body["expectedActiveModelId"] = expected
    return api.put(f"/api/v2/projects/{pid}/models/{model}/active", json=body)


def test_new_project_designates_nothing_implicitly_and_records_each_designation(server, monkeypatch):  # noqa: F811
    # Other tests explicitly designate models on the shared project.
    app, api, pid, first, second = _train_pair(server)
    base = f"/api/v2/projects/{pid}"
    view = api.get(base).json()
    assert view["activeModelId"] is None and view["latestModelId"] == second
    assert api.get(base + "/designations").json() == {"activeModelId": None, "previousModelId": None, "items": []}

    preview = api.get(base + f"/models/{first}/designation-preview").json()
    assert preview["currentModelId"] is None and not preview["alreadyDesignated"] and not preview["rollback"]
    # The smoke model cannot separate the classes: it misses validation defects or has none to compare.
    facts = preview["candidate"]
    expected = "no_defect_comparison" if not facts or not facts["defects"] else (
        "missed_defects" if facts["missed"] else None)
    assert preview["warning"] == expected and preview["reasonRequired"] == (expected is not None)
    if preview["reasonRequired"]:
        refused = api.put(base + f"/models/{first}/active", json={"reason": "  "})
        assert refused.status_code == 422 and refused.json()["code"] == "reason_required"
        assert api.get(base).json()["activeModelId"] is None
    stale = _designate(api, pid, first, expected=second)
    assert stale.status_code == 409 and stale.json()["code"] == "designation_changed"

    done = _designate(api, pid, first, expected=None)
    assert done.status_code == 200, done.text
    assert done.json()["activeModelId"] == first and done.json()["entry"]["origin"] == "designation"
    from types import SimpleNamespace
    from backend.api.v2 import inspection

    project = _project(app, pid)
    with store.transaction(project) as state:
        previous_normal = state.get("normal_label")
        state["normal_label"] = "OK"
    try:
        with monkeypatch.context() as patch:
            model = SimpleNamespace(metadata={"classes": ["OK", "NG"]}, validation_scores=lambda: None)
            patch.setattr(inspection, "classifier", lambda *_: model)
            card = next(item for item in api.get("/api/v2/home").json()["items"] if item["projectId"] == pid)
        assert card["automaticPassHeld"] is True
    finally:
        with store.transaction(project) as state:
            state["normal_label"] = previous_normal
    again = _designate(api, pid, first)
    assert again.status_code == 409 and again.json()["code"] == "already_designated"

    with store.transaction(_project(app, pid)) as state:
        state["autoOkOverride"] = {"modelId": first, "enabled": True}
    assert _designate(api, pid, second, reason="다시 학습한 모델로 교체").status_code == 200
    # Rollback to the previous model is the same action with the same record.
    back = api.get(base + f"/models/{first}/designation-preview").json()
    assert back["rollback"] and back["currentModelId"] == second
    assert _designate(api, pid, first, reason="교체 뒤 재검이 늘어 되돌림", expected=second).status_code == 200

    record = api.get(base + "/designations").json()
    assert record["activeModelId"] == first and record["previousModelId"] == second
    rows = record["items"]
    assert [r["origin"] for r in rows] == ["rollback", "designation", "designation"]
    assert [(r["modelId"], r["previousModelId"]) for r in rows] == [(first, second), (second, first), (first, None)]
    assert not store.metadata(_project(app, pid))[0].get("autoOkOverride")
    assert rows[0]["reason"] == "교체 뒤 재검이 늘어 되돌림" and rows[0]["actor"]
    assert all(r["at"] and r["modelDisplayName"] for r in rows)
    assert rows[2]["validation"] == facts and rows[2]["warning"] == expected

    # Training again never moves the operating model.
    third = train(api, pid)["modelId"]
    assert api.get(base).json()["activeModelId"] == first and api.get(base).json()["latestModelId"] == third
    # The history is stored with the project data (catalogue metadata).
    state, _ = store.metadata(_project(app, pid))
    assert [e["modelId"] for e in state[designation.HISTORY]] == [first, second, first]


def test_recorded_test_photo_uses_separates_selection_and_test():
    from backend.api.v2.training_options import recorded_test_photo_uses

    scores = {"selection": {"split": "val"}, "unknown": None}
    entry = {"comparisonScores": scores}
    assert recorded_test_photo_uses(entry) == []
    scores["pair"] = {"split": "test"}
    scores["another"] = {"split": "test"}
    entry["testPhotosUsedForEnhancement"] = True
    assert recorded_test_photo_uses(entry) == ["comparison", "enhancement"]


def test_list_separates_external_test_use_from_the_frozen_training_metrics(server):
    _, api = server
    pid = create(api, "따로 둔 사진 사용")
    imported(api, pid, per_label=32)
    base = f"/api/v2/projects/{pid}"
    save_good_label(api, base, "OK").raise_for_status()
    ids = [train(api, pid)["modelId"] for _ in range(2)]

    def items():
        return {m["id"]: m for m in api.get(base + "/models").json()["items"]}

    before = items()
    assert len(before) == 2
    assert all(not item.get("testPhotoUses") for item in before.values())
    pair = api.post(base + "/models/compare", json={"models": ids})
    assert pair.status_code == 200, pair.text
    assert pair.json()["split"] == "test"
    assert all(item["testPhotoUses"] == ["comparison"] for item in items().values())
    audited = api.post(base + f"/models/{ids[1]}/enhancement/audit",
                       json=dict(name="조명 보정", method="illumination", gamma=.7))
    # The smoke profile has no paired ONNX runtimes. An unsuccessful audit must not be recorded.
    assert audited.status_code == 409, audited.text
    assert audited.json()["code"] == "enhancement_audit_failed"
    final = items()
    assert all(item["testPhotoUses"] == ["comparison"] for item in final.values())
    for mid in ids:
        assert final[mid]["metrics"] == before[mid]["metrics"]
        assert final[mid]["manifestDigest"] == before[mid]["manifestDigest"]
    assert api.get(base).json()["activeModelId"] is None


def test_designation_retains_the_classification_mode_when_a_role_changes(server, monkeypatch):
    app, api = server
    pid = create(api, "운영 분류 기록")
    imported(api, pid, labels=("원형", "사각형"))
    base = f"/api/v2/projects/{pid}"
    first = train(api, pid)["modelId"]
    second = train(api, pid)["modelId"]
    preview = api.get(base + f"/models/{first}/designation-preview").json()
    assert preview["classificationMode"] == "sorting"
    assert preview["reasonRequired"] and preview["warning"] == "no_defect_comparison"
    refused = _designate(api, pid, first, reason="")
    assert refused.status_code == 422 and refused.json()["code"] == "reason_required"
    entry = _designate(api, pid, first).json()["entry"]
    assert entry["classificationMode"] == "sorting"

    def home_card():
        return next(row for row in api.get("/api/v2/home").json()["items"] if row["projectId"] == pid)

    sorting_card = home_card()
    assert sorting_card["automaticPassHeld"] is None
    assert sorting_card["passCriterion"] is None
    assert sorting_card["passAuthority"] is None
    candidate_path = base + f"/models/{second}"
    before_edit = api.get(candidate_path + "/designation-preview").json()
    original_preview = designation._preview

    def change_role(*args):
        result = original_preview(*args)
        with store.transaction(_project(app, pid)) as state:
            store.set_normal_label(state, "원형")
        return result

    with monkeypatch.context() as patch:
        patch.setattr(designation, "_preview", change_role)
        changed = _designate(api, pid, second)
        assert changed.status_code == 409 and changed.json()["code"] == "designation_changed"
        assert api.get(base).json()["activeModelId"] == first
    def submit(view):
        return api.put(candidate_path + "/active", json=dict(
            reason="화면에서 확인한 기준", expectedActiveModelId=first,
            expectedNormalRevision=view["normalRevision"],
            expectedRegionRevision=view["regionRevision"]))

    stale = submit(before_edit)
    assert stale.status_code == 409 and stale.json()["code"] == "designation_changed"
    assert stale.json()["details"]["setting"] == "normal"
    after_role = api.get(candidate_path + "/designation-preview").json()
    assert after_role["normalRevision"] > before_edit["normalRevision"]
    assert after_role["regionRevision"] == 0
    saved = api.put(base + "/inspection-region", json=dict(
        expectedRevision=0, exclude=[dict(kind="rect", points=[[0.75, 0.75], [1, 1]], handling="review")]))
    assert saved.status_code == 200
    stale = submit(after_role)
    assert stale.status_code == 409 and stale.json()["code"] == "region_changed"
    assert api.get(base).json()["activeModelId"] == first
    assert len(api.get(base + "/designations").json()["items"]) == 1
    refreshed = api.get(candidate_path + "/designation-preview").json()
    assert refreshed["regionRevision"] == 1
    assert submit(refreshed).json()["entry"]["classificationMode"] == "inspection"
    history = api.get(base + "/designations").json()["items"]
    assert [item["classificationMode"] for item in history] == ["inspection", "sorting"]
    assert home_card()["automaticPassHeld"] is True
    assert history[1]["warning"] == "no_defect_comparison"
    # The model list describes training. Assigning a normal role later only changes how the model is used.
    items = api.get(base + "/models").json()["items"]
    assert {item["id"]: item["recordedClassificationMode"] for item in items} == {first: "sorting", second: "sorting"}
    assert {item["id"]: item["currentClassificationMode"] for item in items} == {
        first: "inspection", second: "inspection"}
    state, _ = store.metadata(_project(app, pid))
    assert [record["classificationMode"] for record in state[designation.HISTORY]] == ["sorting", "inspection"]


def test_rollback_preview_warns_about_the_original_field_stop_without_a_forecast(server):
    from backend.api.v2 import decision_records

    app, api = server
    pid = create(api, "운영 재확인")
    imported(api, pid)
    base = f"/api/v2/projects/{pid}"
    save_good_label(api, base, "OK").raise_for_status()
    first = train(api, pid)["modelId"]
    second = train(api, pid)["modelId"]
    path = base + f"/models/{first}/designation-preview"
    assert api.get(path).json().get("holdReason") is None
    _designate(api, pid, first).raise_for_status()
    _designate(api, pid, second).raise_for_status()
    assert api.get(path).json()["holdReason"] == "redesignation_confirmation_required"
    key = json.dumps([first, .9, "OK", "prospective-v2"])
    directory = store.v2_dir(_project(app, pid))
    with decision_records.connection(directory) as db:
        db.execute("insert into mes.field_summary(key,body) values(?,?)", (key, json.dumps(
            dict(observedPassMiss=True, missed=0, unmeasuredPassMiss=True))))
    preview = api.get(path).json()
    assert preview["rollback"] and preview["holdReason"] == "unmeasured_pass_miss"
    assert api.get(base + f"/models/{second}/designation-preview").json()["holdReason"] is None
    with decision_records.connection(directory) as db:
        db.execute("delete from mes.field_summary where key=?", (key,))
    assert api.get(path).json()["holdReason"] == "redesignation_confirmation_required"


def test_older_project_is_migrated_once_with_its_effective_model(two_models):
    app, api, pid, first, second = two_models
    other = create(api, "이전 프로젝트")
    imported(api, other)
    latest = train(api, other)["modelId"]
    project = _project(app, other)
    _forget_contract(project)
    # Reading the project designates nothing. Bringing it in (or starting the server) does.
    assert api.get(f"/api/v2/projects/{other}").json()["activeModelId"] is None
    assert api.get(f"/api/v2/projects/{other}/designations").json()["items"] == []
    assert designation.migrate(project) is True
    view = api.get(f"/api/v2/projects/{other}").json()
    assert view["activeModelId"] == latest
    items = api.get(f"/api/v2/projects/{other}/designations").json()["items"]
    assert len(items) == 1 and items[0]["origin"] == "migration" and items[0]["modelId"] == latest
    assert items[0]["actor"] == "server" and items[0]["reason"] is None
    assert designation.migrate(project) is False
    assert len(api.get(f"/api/v2/projects/{other}/designations").json()["items"]) == 1


def test_older_designated_project_keeps_its_model_and_empty_one_stays_empty(two_models, tmp_path):
    app, api, pid, first, second = two_models
    project = _project(app, pid)
    with photo_pages.connection(project) as db:
        meta, _ = photo_pages.metadata(db)
        saved = dict(meta)
        meta.pop(designation.HISTORY)
        meta["activeModelId"] = second
        db.execute("UPDATE meta SET body=? WHERE id=1", (json.dumps(meta),))
    try:
        assert designation.migrate(project)
        state, _ = store.metadata(project)
        assert state["activeModelId"] == second and state[designation.HISTORY][0]["modelId"] == second
    finally:
        with photo_pages.connection(project) as db:
            # R6-4 (adjusted by the worker): a body from an older read is refused, so the saved state goes back at the
            # revision that stands now.
            current, _ = photo_pages.metadata(db)
            saved[photo_pages.REVISION] = current.get(photo_pages.REVISION, 0)
            db.execute("UPDATE meta SET body=? WHERE id=1", (json.dumps(saved),))
    empty = create(api, "빈 프로젝트")
    _forget_contract(_project(app, empty))
    assert api.get(f"/api/v2/projects/{empty}/designations").json()["items"] == []


def test_startup_migrates_every_older_project(tmp_path):
    from fastapi.testclient import TestClient
    from backend.main import create_app
    app = create_app(project_dir=str(tmp_path / "projects"))
    api = TestClient(app, headers={"X-Vision-Token": app.state.api_token})
    pid = create(api)
    project = _project(app, pid)
    _forget_contract(project)
    designation.migrate_all(app)
    state, _ = store.metadata(project)
    assert state[designation.HISTORY] == []


@pytest.mark.usefixtures("opened_release")
def test_watch_and_line_refuse_a_model_never_designated(two_models, monkeypatch, tmp_path):
    import os
    from contextlib import contextmanager
    from backend.api.v2 import inspection
    app, api, pid, first, second = two_models

    @contextmanager
    def registered(*args, **kwargs):
        fd = os.open(tmp_path, os.O_RDONLY)
        try:
            yield inspection.registry.OpenedFolder((tmp_path, fd))
        finally:
            os.close(fd)

    @contextmanager
    def registry(*args, **kwargs):
        yield None

    # The folder registration is checked first and is not what this test is about.
    monkeypatch.setattr(inspection.registry, "registered", registered)
    monkeypatch.setattr(inspection.registry, "registry", registry)
    monkeypatch.setattr(inspection.registry, "folder_id", lambda *_: None)
    base = f"/api/v2/projects/{pid}"
    if api.get(base).json()["activeModelId"] != second:
        _designate(api, pid, second).raise_for_status()
    _designate(api, pid, first).raise_for_status()
    never = train(api, pid)["modelId"]
    refused = api.post(base + f"/models/{never}/inspections/watch", json={"folder": "camera", "quietSeconds": .1})
    assert refused.status_code == 409 and refused.json()["code"] == "model_not_designated"
    assert "운영 모델" in refused.json()["message"] and "운영 → 모델" in refused.json()["message"]

    # Line requests: the team listener authenticates the line key; here the route is called with that state.
    from io import BytesIO
    from fastapi import Request, UploadFile
    from backend.api.v2 import line_inference as line
    from backend.api.v2.errors import ApiV2Error
    request = Request(dict(type="http", app=app, path_params={"project_id": pid}))
    request.state.scoped_project = _project(app, pid)
    request.state.line_key_id = "test"
    with pytest.raises(ApiV2Error) as caught:
        line.infer(pid, never, request, UploadFile(BytesIO(png()), filename="a.png"), 30)
    assert caught.value.status == 409 and caught.value.code == "model_not_designated"
    assert not [d for d in api.get(base + "/decisions").json()["items"] if d["modelId"] == never]
    with pytest.raises(ApiV2Error) as former:
        line.infer(pid, second, request, UploadFile(BytesIO(png()), filename="a.png"), 30, "same-key")
    assert former.value.status == 409
    assert former.value.details["activeModelId"] == first
    assert former.value.details["activeModelDisplayName"] in former.value.message
    before = api.get(base + "/decisions").json()["items"]
    switched = line.infer(pid, "operating", request, UploadFile(BytesIO(png()), filename="a.png"), 30, "same-key")
    assert switched["modelId"] == first
    replay = line.infer(pid, "operating", request, UploadFile(BytesIO(png()), filename="a.png"), 30, "same-key")
    assert replay["decisionId"] == switched["decisionId"]
    assert len(api.get(base + "/decisions").json()["items"]) == len(before) + 1
    refused = api.post(base + f"/models/{second}/inspections/watch", json={"folder": "camera"})
    assert refused.status_code == 409



def test_inspection_start_rechecks_the_settings_seen_before_upload(two_models):
    _, api, pid, first, second = two_models
    base = f"/api/v2/projects/{pid}"
    if api.get(base).json()["activeModelId"] != first:
        _designate(api, pid, first).raise_for_status()
    before = api.get(base)
    preview = {"x-mv-approval-preview": "1"}
    reviewed = api.get(base, headers=preview).headers["etag"]
    assert reviewed != before.headers["etag"]
    _designate(api, pid, second).raise_for_status()
    submitted = [i["id"] for i in api.get(base + "/inspections").json()["items"]]
    path = base + f"/models/{first}/inspections/upload"
    files = [("files", ("a.png", png(), "image/png"))]
    refused = api.post(path, files=files, headers={"If-Match": before.headers["etag"]})
    assert refused.status_code == 409 and refused.json()["code"] == "inspection_policy_changed"
    stale = api.post(path, files=files, headers={**preview, "If-Match": reviewed})
    assert stale.status_code == 409 and stale.json()["code"] == "inspection_policy_changed"
    assert [i["id"] for i in api.get(base + "/inspections").json()["items"]] == submitted

    # The operator can still deliberately run the old model as a trial after seeing the new designation.
    refreshed = api.get(base)
    # A current policy alone cannot replace the approval of the entire project.
    partial = api.post(path, files=files, headers={**preview, "If-Match": refreshed.headers["etag"]})
    assert partial.status_code == 409 and partial.json()["code"] == "inspection_policy_changed"
    assert [i["id"] for i in api.get(base + "/inspections").json()["items"]] == submitted
    accepted = api.post(path, files=files, headers={"If-Match": refreshed.headers["etag"]})
    assert accepted.status_code == 202 and accepted.json()["trial"] is True
    url = base + "/inspections/" + accepted.json()["id"]
    deadline = time.monotonic() + 90
    while (status := api.get(url).json())["state"] in ("accepted", "running"):
        assert time.monotonic() < deadline
        time.sleep(.1)
    assert status["modelId"] == first and status["trial"] is True and status["processed"] == 1


def test_one_off_inspection_with_another_model_is_a_trial_without_field_evidence(two_models):
    app, api, pid, first, second = two_models
    base = f"/api/v2/projects/{pid}"
    if api.get(base).json()["activeModelId"] != first:
        _designate(api, pid, first).raise_for_status()
    assert api.get(base).json()["activeModelId"] == first
    files = [("files", (f"p{i}.png", png(dot=i), "image/png")) for i in range(4)]
    trial = api.post(base + f"/models/{second}/inspections/upload", files=files)
    assert trial.status_code == 202, trial.text
    assert trial.json()["trial"] is True
    run = base + "/inspections/" + trial.json()["id"]
    deadline = time.monotonic() + 120
    while api.get(run).json()["state"] in ("accepted", "running", "queued"):
        assert time.monotonic() < deadline
        time.sleep(.3)
    assert api.get(run).json()["trial"] is True
    rows = api.get(run + "/photos").json()["items"]
    assert rows and all(r.get("verdict") != "OK" for r in rows)
    records = [d for d in api.get(base + "/decisions").json()["items"] if d.get("runId") == trial.json()["id"]
               or d["decisionId"].startswith(trial.json()["id"])]
    assert records and all(d.get("trial") is True and not d.get("fieldAssignment") for d in records)
    operating = api.post(base + f"/models/{first}/inspections/upload", files=files[:1])
    assert operating.json()["trial"] is False


def test_only_admin_and_project_owner_may_designate(team, monkeypatch):  # noqa: F811
    app, client = team
    admin = login(client, "admin")
    path = "/api/v2/projects/" + client.post("/api/v2/projects", headers=admin,
                                             json={"name": "운영", "task": "classification"}).json()["id"]
    uid = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    monkeypatch.setattr(designation, "_preview", lambda request, project, model: (
        {}, None, dict(modelId=model, modelDisplayName=None, currentModelId=None, currentModelDisplayName=None,
                       alreadyDesignated=False, current=None, fieldComparisonRequired=False,
                       reasonRequired=False, rollback=False, candidate=None, warning=None)))
    model = "/models/candidate"
    for role in (None, "labeller", "inspector", "viewer", "manager"):
        admin = login(client, "admin")
        assert client.put(path + "/access/assignment", headers=admin, json={"userId": uid, "role": role}).is_success
        member = login(client, "member")
        history = client.get(path + "/designations", headers=member)
        assert history.status_code == 200 and history.json()["items"] == []
        preview = client.get(path + model + "/designation-preview", headers=member)
        assert preview.status_code == 200
        revision = client.get(path + "/operations-status", headers=member).json()["passCriterionRevision"]
        denied = client.put(path + "/pass-criterion", headers=member,
                            json=dict(expectedModelId=None, minimumDefects=1, reason="권한 확인",
                                      expectedRevision=revision, confirmation="기준 완화"))
        assert denied.status_code == 403, (role, denied.text)
        attempt = client.put(path + model + "/active", headers=member, json={"reason": "x"})
        assert attempt.status_code == 403 and attempt.json()["code"] == "designation_forbidden", (role, attempt.text)

    owned = client.post("/api/v2/projects", headers=member, json={"name": "소유 프로젝트"}).json()["id"]
    for pid in (owned, path.rsplit("/", 1)[1]):
        stand_in_weights(_project(app.state.core, pid), "candidate")
    assert client.put(f"/api/v2/projects/{owned}" + model + "/active", headers=member).status_code == 200
    admin = login(client, "admin")
    assert client.put(path + model + "/active", headers=admin).status_code == 200


def test_patch_designation_warns_about_defects_hidden_by_review_gate():
    row = dict(defective=True, verdict="REVIEW", verdictAtThreshold="OK")
    result = dict(family="patch", split="val", missed=0, photos=[row])
    facts = designation.summarize({"task": "detection"}, {}, result)
    assert facts["defects"] == facts["missed"] == 1
    assert designation.warning_for(facts) == "missed_defects"
    del row["verdictAtThreshold"]
    assert designation.warning_for(designation.summarize({"task": "detection"}, {}, result)) == "no_defect_comparison"


def test_threshold_change_evaluates_the_operating_detector(server, monkeypatch):
    from backend.api.v2 import routes
    app, api = server
    pid = create(api, "검출 기준", "detection")
    project = _project(app, pid)
    with store.transaction(project) as state:
        for index, model in enumerate(("operating", "candidate")):
            store.add_job(state, model, "training", created_at=index, last_state="done")
        state["activeModelId"] = "operating"
    seen = []
    def evaluate(request, project, model_id, threshold):
        seen.append((model_id, threshold))
        return dict(validationScores=[], defaultThreshold=.4, perClass={})
    monkeypatch.setattr(routes, "_evaluate", evaluate)
    response = api.patch(f"/api/v2/projects/{pid}", json={"reviewThreshold": .3})
    assert response.status_code == 200, response.text
    assert seen == [("operating", .3)]



@pytest.mark.parametrize("error", ["write", "invalid", "range", "incomplete"])
@pytest.mark.usefixtures("defect_evidence")
def test_failed_detection_threshold_keeps_old_rule_and_approval(server, monkeypatch, error):
    from backend.api.v2 import routes
    from backend.api.v2.errors import ApiV2Error

    app, api = server
    pid = create(api, "검출 기준", "detection")
    project = _project(app, pid)
    base = f"/api/v2/projects/{pid}"
    with store.transaction(project) as state:
        store.add_job(state, "operating", "training", last_state="done")
        state["activeModelId"] = "operating"
        state["review_threshold"] = .6
    api.put(base + "/pass-criterion", json=dict(expectedModelId="operating", minimumDefects=60,
                                                expectedRevision=api.get(base + "/operations-status").json()["passCriterionRevision"],
                                                reason="현재 기준을 대조했습니다.")).raise_for_status()
    before = api.get(base)
    old = store.metadata(project)[0]

    def fail(*args):
        if error == "write":
            raise ApiV2Error(502, "engine_error", "내부 평가 파일 이름")
        if error == "range":
            return dict(validationScores=[[True, 1.5, None]], defaultThreshold=.6, perClass={})
        if error == "incomplete":
            return dict(validationScores=[], totalPhotos=1, defaultThreshold=.6, perClass={})
        return dict(validationScores=[["잘못된 점수"]], defaultThreshold=.6, perClass={})

    monkeypatch.setattr(routes, "_evaluate", fail)
    answer = api.patch(base, headers={"If-Match": before.headers["etag"]},
                       json=dict(name="다른 이름", reviewThreshold=.59))
    assert answer.status_code == 502 and answer.json()["code"] == "threshold_evaluation_failed"
    assert "내부 평가 파일 이름" not in answer.text
    after = api.get(base)
    assert after.headers["etag"] == before.headers["etag"]
    assert after.json()["name"] == before.json()["name"]
    current = store.metadata(project)[0]
    for key in ("review_threshold", "passRuleRevision", "passCriterionHistory", "autoPassMinimumDefects", "audit"):
        assert old.get(key) == current.get(key)
    assert current["autoPassMinimumDefects"] == 60


def test_detection_threshold_reads_selected_evaluation_once_before_save(server, monkeypatch):
    from pathlib import Path
    from backend.engine.getitune_detection import Detector

    app, api = server
    pid = create(api, "검출 기준", "detection")
    project = _project(app, pid)
    root = Path(project["models_dir"]) / "job_operating"
    write_model(root, "detection", confidence=.6)   # as the evaluation says; .59 is the stricter one
    for name in ("getitune-input.json", "detection_evaluation.json"):
        (root / name).write_text("{}", encoding="utf-8")
    with store.transaction(project) as state:
        store.add_job(state, "job_operating", "training", last_state="done")
        state["activeModelId"] = "job_operating"

    evaluated_at = []

    def saved(self, threshold):
        evaluated_at.append(store.metadata(project)[0].get("review_threshold"))
        return dict(validationScores=[[True, .9, None], [False, None, None]], defaultThreshold=.6,
                    confidenceThreshold=threshold, totalPhotos=2, perClass={})

    monkeypatch.setattr(Detector, "saved_evaluation", saved)
    response = api.patch(f"/api/v2/projects/{pid}", json={"reviewThreshold": .59})
    assert response.status_code == 200, response.text
    assert evaluated_at == [None]
    policy = response.json()["validationPolicy"]
    assert policy["effectiveThreshold"] == .59
    assert policy["counts"]["total"] == 2 and policy["counts"]["reviewGood"] == 1
    assert policy["passEvidence"]["allowAutomaticPass"] is False
    assert store.metadata(project)[0]["review_threshold"] == .59


def test_every_view_names_a_model_with_the_same_display_name_and_short_number(two_models):
    """모델 목록, 지정 확인, 지정 이력, 결과가 같은 표시 이름을 쓰고, 이름에 내부 식별자가 없다."""
    from backend.api.v2.display_names import model_number

    app, api, pid, first, second = two_models
    base = f"/api/v2/projects/{pid}"
    if not api.get(base + "/designations").json()["items"]:
        _designate(api, pid, first).raise_for_status()
    listed = {item["id"]: item["displayName"] for item in api.get(base + "/models").json()["items"]}
    for model in (first, second):
        name = listed[model]
        assert name and model not in name and "job_" not in name
        preview = api.get(base + f"/models/{model}/designation-preview").json()
        assert preview["modelDisplayName"] == name
        assert api.get(base + f"/models/{model}/results").json()["modelDisplayName"] == name
        number = model_number(model)
        assert len(number) == 6 and model.removeprefix("job_").startswith(number)
    for row in api.get(base + "/designations").json()["items"]:
        assert row["modelDisplayName"] == listed[row["modelId"]]
        if row["previousModelId"]:
            assert row["previousModelDisplayName"] == listed[row["previousModelId"]]


def test_short_model_number_skips_the_job_prefixes():
    from backend.api.v2.display_names import model_number

    assert model_number("job_" + "ab12cd" + "0" * 26) == "ab12cd"
    assert model_number("job_ocr_" + "fe98" + "0" * 28) == "fe9800"
    assert model_number("job_enhance_" + "0a1b2c" + "0" * 26) == "0a1b2c"
    assert model_number(None) is None



@pytest.mark.parametrize("task", ["detection", "segmentation"])
def test_scratch_model_cannot_be_designated(server, monkeypatch, task):
    from pathlib import Path
    from backend.api.v2 import routes

    app, api = server
    pid = create(api, task=task)
    project = _project(app, pid)
    model = "scratch"
    root = Path(project["models_dir"]) / model
    root.mkdir(parents=True)
    from backend.tests.model_fixture import write_model
    write_model(root, task, pretrainedWeights=dict(used=False, reason="file_missing"))
    with store.transaction(project) as state:
        store.add_job(state, model, "training", last_state="done")
    monkeypatch.setattr(routes, "_model", lambda *args, **kwargs: {})
    monkeypatch.setattr(designation, "validation_facts", lambda *args: None)
    path = f"/api/v2/projects/{pid}/models/{model}"
    preview = api.get(path + "/designation-preview")
    assert preview.json()["pretrainedRequired"] is True
    refused = api.put(path + "/active", json={"reason": "시험"})
    assert refused.status_code == 409 and refused.json()["code"] == "pretrained_required"
    assert api.get(f"/api/v2/projects/{pid}/designations").json()["items"] == []


@pytest.mark.parametrize("role", ["viewer", "labeller"])
def test_automatic_overturn_requires_inspection_permission(team, role):
    app, client = team
    admin = login(client, "admin")
    pid = client.post("/api/v2/projects", headers=admin, json={"name": "판정 권한"}).json()["id"]
    base = f"/api/v2/projects/{pid}"
    member = next(person for person in app.state.accounts.users() if person["username"] == "member")
    client.put(base + "/access/assignment", headers=admin, json={"userId": member["id"], "role": role}).raise_for_status()
    response = client.post(base + "/inspections/test/photos/1/decision", headers=login(client, "member"),
                           json={"decision": "OK", "revision": 0, "policyRevision": "0"*64, "override": True})
    assert response.status_code == 403


@pytest.mark.parametrize("task", ["classification", "anomaly"])
def test_scratch_file_requirement_is_specific_to_dense_models(tmp_path, task):
    root = tmp_path / "candidate"
    root.mkdir()
    (root / "model_meta.json").write_text(json.dumps({"pretrainedWeights": {"used": False}}))
    assert not designation.needs_pretrained_file({"task": task, "models_dir": tmp_path}, root.name)


@pytest.fixture(scope="module")
def judged(server):  # noqa: F811
    app, api = server
    pid = create(api, "놓친 불량 표시")
    imported(api, pid)
    assert save_good_label(api, f"/api/v2/projects/{pid}", "OK").status_code == 200
    model = train(api, pid)["modelId"]
    assert api.get(f"/api/v2/projects/{pid}/models/{model}/results").status_code == 200
    return app, api, pid, model


def test_model_list_reports_the_missed_defects_shown_when_designating(judged):
    app, api, pid, model = judged
    base = f"/api/v2/projects/{pid}"
    # Record two defective evaluation photos the model called good.
    with store.transaction(_project(app, pid)) as state:
        entry = state["jobs"][model]
        for key in ("frozenResults", "evaluation"):
            if entry.get(key):
                labels = entry[key]["confusion"]["labels"]
                good, bad = labels.index("OK"), labels.index("NG")
                cells = [[0, 0], [0, 0]]
                cells[good][good], cells[bad][good], cells[bad][bad] = 3, 2, 1
                entry[key].update(classified(labels, cells, entry[key]["split"]))
    preview = api.get(base + f"/models/{model}/designation-preview").json()
    facts = preview["candidate"]
    assert facts["defects"] == 3 and facts["missed"] == 2 and preview["warning"] == "missed_defects"
    listed = next(item for item in api.get(base + "/models").json()["items"] if item["id"] == model)
    assert listed["metrics"][facts["split"]]["missed"] == 2
    if preview["candidateTest"]:
        assert preview["candidateTest"]["missed"] == listed["metrics"]["test"]["missed"] == 2


def test_missed_defect_on_held_out_photos_requires_a_reason(judged, monkeypatch):
    from backend.api.v2 import training_options

    app, api, pid, model = judged
    base = f"/api/v2/projects/{pid}/models/{model}"
    monkeypatch.setattr(designation, "validation_facts",
                        lambda *args: dict(split="val", total=8, defects=4, missed=0, overcalls=0))
    monkeypatch.setattr(training_options, "recorded_test_facts",
                        lambda *args: dict(split="test", total=6, defects=3, missed=1, overcalls=None))
    preview = api.get(base + "/designation-preview").json()
    assert preview["candidate"]["missed"] == 0 and preview["candidateTest"]["missed"] == 1
    assert preview["warning"] == "missed_defects" and preview["reasonRequired"]
    refused = api.put(base + "/active", json={})
    assert refused.status_code == 422 and refused.json()["code"] == "reason_required"
    assert api.get(f"/api/v2/projects/{pid}").json()["activeModelId"] is None
    assert api.put(base + "/active", json={"reason": "시험 사진의 놓친 불량을 확인함"}).status_code == 200


@pytest.mark.parametrize("task,result", [
    ("classification", {"confusion": {"labels": ["OK", "NG"], "cells": [[5, 0], [0, 0]]}}),
    ("detection", {"defectivePhotos": 0, "photosWithMatchedDefect": 0}),
    ("segmentation", {"validationRecall": {"photo": {"total": 0, "hit": 0}}}),
    ("anomaly", {"photos": [{"label": "good", "score": 0.1, "split": "test"}]}),
    ("anomaly", {"photos": [{"label": "defect", "score": 0.9, "split": "test"}]}),
    ("text_reading", {}),
    ("image_enhancement", {}),
])
def test_missing_defect_evidence_is_unmeasured(task, result):
    assert designation.summarize({"task": task}, {}, result) is None



def test_designation_preview_separates_photo_counts_from_defect_evidence():
    def row(pid, split, defective, score, verdict):
        return dict(photoId=pid, split=split, score=score, defective=defective, verdictAtThreshold=verdict,
                    perClass={"pit": dict(found=int(defective), missed=0)})

    state = {"jobs": {"m": {"splitCounts": {"val": 2, "test": 2}}}}
    project = {"task": "segmentation"}
    rows = [row("a", "val", False, .9, "NG"), row("b", "val", False, .5, "REVIEW"),
            row("c", "test", True, .9, "NG"), row("d", "test", False, .1, "OK")]
    result = dict(photos=rows, threshold=.6, validationRecall={"photo": {"total": 0, "hit": 0}})
    assert designation._preview_photo_counts(project, state, "m", result) == [
        dict(split="test", total=2, defects=1, overcalls=0),
        dict(split="val", total=2, defects=0, overcalls=1),
    ]
    candidate = designation.summarize(project, state, result)
    assert candidate is None and designation.warning_for(candidate) == "no_defect_comparison"
    for damaged in (rows[:-1], [rows[0], *rows[:-1]], [dict(rows[0], score=None), *rows[1:]],
                    [dict(rows[0], score=.1), *rows[1:]], [dict(rows[0], defective=True), *rows[1:]]):
        assert not designation._preview_photo_counts(project, state, "m", dict(result, photos=damaged))


@pytest.mark.parametrize("task", ["anomaly", "detection", "segmentation", "classification"])
def test_good_only_designation_preview_requires_complete_current_rows(task):
    project = {"task": task}
    state = {"jobs": {"m": {"splitCounts": {"val": 2}}}, "normal_label": "OK", "photos": {}}
    rows = [dict(photoId=pid, split="val", label="good", truth="OK", defective=False, score=score,
                 verdictAtThreshold=verdict)
            for pid, score, verdict in [("a", .2, "OK"), ("b", .5, "NG")]]
    result = dict(split="val", threshold=.5, photos=rows, total=2)
    if task != "anomaly":
        result["family"] = "patch"
    if task == "classification":
        result["confusion"] = {"labels": ["OK", "NG"], "cells": [[1, 1], [0, 0]]}
    assert designation._preview_photo_counts(project, state, "m", result) == [
        dict(split="val", total=2, defects=0, overcalls=1)]
    assert designation.summarize(project, state, result) is None
    for changes in (dict(score=None), dict(score=True), dict(score=float("nan")), dict(photoId="b"),
                    dict(verdictAtThreshold="NG"), dict(split=None)):
        broken = dict(result, photos=[dict(rows[0], **changes), rows[1]])
        assert not designation._preview_photo_counts(project, state, "m", broken)
    for changes in (dict(inputFormatBlocked=True), dict(countsComplete=False), dict(photos=rows[:1])):
        assert not designation._preview_photo_counts(project, state, "m", dict(result, **changes))
    if task == "classification":
        assert not designation._preview_photo_counts(project, dict(state, normal_label="NG"), "m", result)


@pytest.mark.parametrize("misses", [0, 1])
def test_recorded_defect_counts_use_the_same_unit_across_tasks(misses):
    row = {"split": "test", "score": 0.2, "label": "defect", "defective": True,
           "verdictAtThreshold": "OK" if misses else "NG"}
    cases = [
        ("classification", {"confusion": {"labels": ["OK", "NG"], "cells": [[3, 0], [misses, 1 - misses]]}}),
        ("detection", {"defectivePhotos": 1, "photosWithMatchedDefect": 1 - misses}),
        ("segmentation", {"validationRecall": {"photo": {"total": 1, "hit": 1 - misses}}}),
        ("anomaly", {"photos": [row]}),
        ("detection", {"family": "patch", "split": "test", "photos": [row]}),
    ]
    for task, result in cases:
        facts = designation.summarize({"task": task}, {}, result)
        assert (facts["defects"], facts["missed"]) == (1, misses)


@pytest.mark.parametrize("kind", ["binary", "classes", "detection", "segmentation", "anomaly"])
@pytest.mark.parametrize("cohort", ["caught", "missed", "no_defects", "legacy"])
def test_frozen_evaluation_across_model_views(server, monkeypatch, kind, cohort):
    """Read saved evaluation formats through the API without running inference."""
    from pathlib import Path
    from backend.api.v2 import routes
    from backend.tests.test_api_v2_reports import files

    app, api = server
    task = "classification" if kind in ("binary", "classes") else kind
    pid = create(api, task=task)
    project = _project(app, pid)
    model = "job_recorded"
    stand_in_weights(project, model)
    defects = int(cohort != "no_defects")
    misses = int(cohort in ("missed", "legacy"))
    result = dict(modelId=model, task=task, split="val", total=2)
    if task == "classification":
        names = ["OK", "NG"] if kind == "binary" else ["OK", "scratch", "crack"]
        cells = [[0 for _ in names] for _ in names]
        cells[0][0], cells[1][0], cells[1][1] = 2 - defects, misses, defects - misses
        result.update(classified(names, cells, "val"), readUpright=True)
    elif task == "detection":
        result.update(totalPhotos=2, defectivePhotos=defects, photosWithMatchedDefect=defects-misses,
                      mistakes=[lost_box("a")] * misses)
    else:
        result["photos"] = [
            dict(photoId="a", name="a.png", split="val", score=0.8, defective=bool(defects),
                 label="defect" if defects else "good", verdict="REVIEW",
                 verdictAtThreshold="OK" if misses else "NG"),
            dict(photoId="b", name="b.png", split="val", score=0.1, defective=False,
                 label="good", verdict="REVIEW", verdictAtThreshold="OK"),
        ]
        if task == "segmentation":
            result["validationRecall"] = {"photo": {"total": defects, "hit": defects-misses}}
            for row in result["photos"]:
                row.update(found_or_lost(row["defective"], misses))
    with store.transaction(project) as state:
        source = "resultSummary" if cohort == "legacy" else "frozenResults"
        store.add_job(state, model, "training", last_state="done", **{source: result})
    if task in ("detection", "segmentation"):
        seed_approved_dense_fixture(project, model, Path(project["project_dir"]) / "test-weights", monkeypatch)
    with_measured_files(project, model)
    # Only model readiness consults the engine. The stored evaluation and all
    # five views, including the downloaded CSV, use the normal project stores.
    monkeypatch.setattr(routes, "_model", lambda *args, **kwargs: {})
    base = f"/api/v2/projects/{pid}"
    path = base + f"/models/{model}"
    listed = api.get(base + "/models").json()["items"][0]
    assert (listed["metrics"]["val"] or {}).get("missed") == (misses if defects else None)
    response = api.get(path + "/results")
    response.raise_for_status()
    facts = response.json()["evaluationFacts"]
    assert (facts["missed"] if facts else None) == (misses if defects else None)
    assert api.get(path + "/designation-preview").json()["candidate"] == facts
    designation_reply = api.put(path + "/active", json={"reason": "평가 결과 확인"})
    if task == "segmentation" and misses:
        assert response.json()["inspectionRefusal"]["reason"] == "few_located"
        assert designation_reply.status_code == 409 and designation_reply.json()["code"] == "model_may_not_inspect"
        assert api.get(base + "/designations").json()["items"] == []
    else:
        designation_reply.raise_for_status()
        assert api.get(base + "/designations").json()["items"][0]["validation"] == facts
    files(api, api.post(path + "/reports"), expected_missed=misses if defects else "미측정")


@pytest.mark.parametrize(("defects", "missed", "rule"), [
    (None, None, "held"),
    (29, 0, "held"),
    (30, 1, "held"),
    (30, 0, "stored_evaluation"),
])
def test_stored_automatic_pass_criterion(defects, missed, rule):
    facts = None if defects is None else {"split": "test", "defects": defects, "missed": missed}
    state = {"photoLabels": [], "activeModelId": "current", **WATCH_OFF}
    assert designation.pass_criterion(state, "current", facts)["rule"] == rule
    assert designation.pass_criterion(state, "former", facts)["rule"] == "held"


def test_stored_segmentation_uses_the_frozen_photo_verdicts_and_matches(server):
    """The wire response adds validationRecall after freezing the per-photo evaluation."""
    from pathlib import Path

    app, api = server
    pid = create(api, task="segmentation")
    project = _project(app, pid)
    model = "job_recorded_masks"
    stand_in_weights(project, model)
    with store.transaction(project) as state:
        store.add_job(state, model, "training", last_state="done")
        state["activeModelId"] = model
    with_measured_files(project, model)
    endpoint = f"/api/v2/projects/{pid}/pass-criterion"

    def photo(i, split="val", *, defect=True, found=True, passed=False):
        return dict(photoId=f"{split}-{i}", split=split, defective=defect, score=.1 if passed else .9,
                    verdictAtThreshold="OK" if passed else "NG", verdict="REVIEW" if passed else "NG",
                    perClass={"pit": dict(found=int(defect and found), missed=int(defect and not found))})

    def criterion(rows, counts=None):
        sizes = counts or {split: sum(p["split"] == split for p in rows) for split in ("val", "test")}
        with store.edit_job(project, model) as entry:
            entry.update(splitCounts=sizes, frozenResults=dict(modelId=model, threshold=.6, photos=rows,
                                                               split="test" if sizes["test"] else "val"))
        status = api.get(f"/api/v2/projects/{pid}/operations-status").json()
        response = api.put(endpoint, json=dict(expectedModelId=model, minimumDefects=30, reason="영역 검증 확인",
                                               expectedRevision=status["passCriterionRevision"]))
        response.raise_for_status()
        return response.json()

    val = [photo(i) for i in range(30)]
    good = [photo(i + 30, defect=False, passed=True) for i in range(10)]
    small = criterion(val[:14] + good)
    assert small["rule"] == "held"
    assert small["facts"] == dict(split="val", total=24, defects=14, missed=0, missedLocations=0,
                                  misclassifiedDefects=None, overcalls=None, selectionMissed=None, heldOutDefects=None,
                                  criterion=None, units=None, leftOut=None, leftOutNames=None)
    assert criterion(val[:29] + good)["rule"] == "held"
    assert criterion(val[:15] + [photo(i, "test") for i in range(15)])["rule"] == "held"
    # Thirty validation defects chose the model and certify nothing; thirty test defects do.
    chosen = criterion(val + good)
    assert chosen["facts"]["defects"] == 30 and chosen["certification"]["reason"] == "validation_only" and chosen["rule"] == "held"
    test = [photo(i, "test") for i in range(32)]
    enough = criterion(val[:5] + test[:30])
    assert enough["facts"]["split"] == "test" and enough["facts"]["defects"] == 30 and enough["rule"] == "stored_evaluation"
    # A photo that passes has no area at the criterion either, so its place counts as not found as well.
    for failure, missed, lost in [({"passed": True}, 1, 1), ({"found": False}, 0, 1)]:
        for split, other in [("val", test), ("test", val)]:
            held = criterion([photo(0, split, **failure)] + other)
            assert held["rule"] == "held"
            facts = held["facts"]
            # The shown counts are those of the test photos. A miss in validation is carried beside them and closes the pass.
            shown = (0, 0, 1) if split == "val" else (missed, lost, None)
            assert (facts["split"], facts["missed"], facts["missedLocations"], facts["selectionMissed"]) == ("test", *shown)
            assert held["certification"]["reason"] == "missed"
    for broken in [dict(val[0], defective=None), dict(val[0], verdictAtThreshold=None), dict(val[0], score=.12),
                   dict(val[0], perClass={}), dict(val[0], perClass={"pit": dict(found=-1, missed=0)}),
                   dict(val[0], perClass={"pit": dict(found=0, missed=0)}), dict(val[0], photoId=val[1]["photoId"])]:
        unknown = criterion([broken, *val[1:], *test])
        assert unknown["rule"] == "held" and unknown["facts"] is None
    assert criterion(val, {"val": 31, "test": 0})["rule"] == "held"


@pytest.mark.parametrize("field,changed", [
    ("reviewThreshold", .8), ("missRateTarget", .02), ("targetReviewShare", .2),
])
@pytest.mark.usefixtures("defect_evidence")
def test_a_criterion_draft_is_good_only_for_the_rule_it_was_made_under(server, field, changed):
    """A draft that relaxes the criterion is bound to the rule revision it was reviewed under. A change of the rule
    expires it, and a round trip back to the old value must not revive it. No draft can ask for an exception: none
    exists in any model type."""
    from pathlib import Path

    app, api = server
    pid = create(api, task="segmentation")
    base, model = f"/api/v2/projects/{pid}", "job_scoped"
    project = _project(app, pid)
    stand_in_weights(project, model)
    with store.transaction(project) as state:
        store.add_job(state, model, "training", last_state="done")
        state["review_threshold"] = .6
    mark_designated(app.state.project_dir, pid, model)
    field_path = base + "/review/field-settings"
    setting = api.get(field_path).json()
    before = dict(reviewThreshold=.6, missRateTarget=.05, targetReviewShare=.1, **setting)[field]

    def edit(value):
        result = (api.put(field_path, json=dict(setting, **{field: value}, expected=api.get(field_path).json())) if field in setting
                  else api.patch(base, json={field: value}))
        result.raise_for_status()

    endpoint = base + "/pass-criterion"
    # The minimum never goes below 30: the relaxation under test is a step down from a minimum raised first.
    api.put(endpoint, json=dict(expectedModelId=model, minimumDefects=90, reason="먼저 높임",
                                expectedRevision=api.get(base + "/operations-status").json()["passCriterionRevision"])
            ).raise_for_status()
    draft = dict(expectedModelId=model, minimumDefects=40, reason="현재 판정 조건을 확인했습니다.",
                 expectedRevision=api.get(base + "/operations-status").json()["passCriterionRevision"],
                 expectedRuleRevision=0, confirmation="기준 완화")
    exception = dict(draft, minimumDefects=None, allowException=True, confirmation="자동 합격 허용")
    refused = api.put(endpoint, json=exception)
    assert refused.status_code == 409 and refused.json()["code"] == "exception_unavailable"

    edit(before)                                                   # the same value: the rule did not change
    assert store.metadata(project)[0].get("passRuleRevision", 0) == 0
    edit(changed)
    assert store.metadata(project)[0].get("passRuleRevision", 0) > 0
    for stale in (draft, dict(draft, expectedRuleRevision=0)):
        denied = api.put(endpoint, json=stale)
        assert denied.status_code == 409 and denied.json()["code"] == "policy_changed"
    edit(before)                                                   # back to the old value: still a different rule
    assert api.put(endpoint, json=draft).status_code == 409
    current = api.get(base + "/operations-status").json()
    view = current["passCriterion"]
    assert view["ruleRevision"] > 0 and not view["exceptionEnabled"] and view["exceptionAvailable"] is False
    fresh = dict(draft, expectedRuleRevision=view["ruleRevision"], expectedRevision=current["passCriterionRevision"])
    api.put(endpoint, json=fresh).raise_for_status()
    after = api.get(base + "/operations-status").json()["passCriterion"]
    assert after["minimumDefects"] == 40 and not after["exceptionEnabled"]
    assert "autoPassException" not in store.metadata(project)[0]


def test_explicit_target_save_still_clears_early_release(server):
    app, api = server
    pid = create(api, task="anomaly")
    project = _project(app, pid)
    with store.transaction(project) as state:
        state["missRateTarget"] = .05
        state["autoOkOverride"] = dict(enabled=True, modelId="job_before", writtenReason="확인했습니다.")
    api.patch(f"/api/v2/projects/{pid}", json={"missRateTarget": .05}).raise_for_status()
    assert not store.metadata(project)[0].get("autoOkOverride")


def test_existing_unscoped_manager_release_expires_once_on_startup(server):
    app, api = server
    pid = create(api, task="segmentation")
    project = _project(app, pid)
    with store.transaction(project) as state:
        state["activeModelId"] = "job_before"
        state["autoPassPolicyVersion"] = 1
        state["autoPassException"] = dict(enabled=True, modelId="job_before", reason="기존 승인")
    designation.initialize_pass_policy(project)
    designation.initialize_pass_policy(project)
    saved = store.metadata(project)[0]
    assert not saved.get("autoPassException")
    assert len(saved["passCriterionHistory"]) == 1
    assert saved["passCriterionHistory"][0]["allowException"] is False
    assert "판정 기준" in saved["passCriterionHistory"][0]["reason"]
    assert saved["passCriterionHistory"][0]["origin"] == "upgrade"


@pytest.mark.usefixtures("defect_evidence")
def test_automatic_pass_changes_require_reason_and_are_logged(two_spatial_models):
    app, api, pid, first, _ = two_spatial_models
    base = f"/api/v2/projects/{pid}"
    if api.get(base).json()["activeModelId"] != first:
        _designate(api, pid, first).raise_for_status()
    endpoint = base + "/pass-criterion"
    status = api.get(base + "/operations-status").json()
    # The minimum never goes below 30: raise it first, then relax it.
    api.put(endpoint, json=dict(expectedModelId=first, expectedRevision=status["passCriterionRevision"],
                                minimumDefects=90, reason="먼저 높임")).raise_for_status()
    status = api.get(base + "/operations-status").json()
    fields = dict(expectedModelId=first, expectedRevision=status["passCriterionRevision"], minimumDefects=40,
                  confirmation="기준 완화")
    assert api.put(endpoint, json=dict(fields, reason=" ")).status_code == 422
    assert api.put(endpoint, json=dict(fields, reason="검토함", minimumDefects=0)).status_code == 422
    assert api.put(endpoint, json=dict(fields, reason="검토함", expectedModelId=None)).status_code == 409
    for invalid in (1.5, True, "30"):
        assert api.put(endpoint, json=dict(fields, reason="검토함", minimumDefects=invalid)).status_code == 422
    assert api.put(endpoint, json=fields).status_code == 422
    assert api.put(endpoint, json=dict(fields, reason="검토함", confirmation=None)).status_code == 422
    changed = api.put(endpoint, json=dict(fields, reason="검토함"))
    assert changed.is_success, changed.text
    history = api.get(base + "/designations").json()["passCriterionHistory"]
    assert history[-1]["reason"] == "검토함" and history[-1]["minimumDefects"] == 40
    assert store.metadata(_project(app, pid))[0]["autoPassMinimumDefects"] == 40


@pytest.mark.parametrize("task", ["binary", "classes", "anomaly", "detection", "segmentation"])
def test_designation_requires_current_evaluation(server, task):
    from pathlib import Path

    app, api = server
    pid = create(api, task="classification" if task in ("binary", "classes") else task)
    project = _project(app, pid)
    model = "job_evidence"
    (Path(project["models_dir"]) / model).mkdir(parents=True)
    with store.transaction(project) as state:
        store.add_job(state, model, "training", last_state="done")
        state["activeModelId"] = model
        state.update(normal_label="OK", labels=["OK", "NG", "a", "b"] if task in ("binary", "classes") else [])
        state[designation.HISTORY] = [dict(modelId=model, validation=dict(split="test", defects=31, missed=0))]
    with_measured_files(project, model)
    base = f"/api/v2/projects/{pid}"

    def compare(reason):
        revision = api.get(base + "/operations-status").json()["passCriterionRevision"]
        return api.put(base + "/pass-criterion",
                       json=dict(expectedModelId=model, minimumDefects=30, reason=reason, expectedRevision=revision))

    for count, missed, expected in [(29, 0, "held"), (30, 0, "stored_evaluation"),
                                    (31, 0, "stored_evaluation"), (31, 1, "held"), (0, 0, "held")]:
        if task in ("binary", "classes"):
            names = ["OK", "NG"] if task == "binary" else ["OK", "a", "b"]
            cells = [[0] * len(names) for _ in names]
            cells[1][:2] = [missed, count - missed]
            result = dict(classified(names, cells), split="test", readUpright=True)
        elif task == "anomaly":
            result = dict(photos=[dict(photoId=f"p{i}", split="test", label="defect", score=0.8,
                                       verdictAtThreshold="OK" if i < missed else "NG") for i in range(count)])
        elif task == "detection":
            result = dict(split="test", defectivePhotos=count, photosWithMatchedDefect=count - missed, mistakes=[lost_box("p")] * missed)
        else:
            result = dict(split="test", threshold=.5, splitCounts=dict(val=0, test=count),
                          validationRecall=dict(photo=dict(total=count, hit=count - missed)), photos=[
                dict(photoId=f"p{i}", split="test", score=0.1 if i < missed else 0.8,
                     verdictAtThreshold="OK" if i < missed else "NG", **found_or_lost(True, i < missed)) for i in range(count)])
        with store.transaction(project) as state:
            if count:
                state["jobs"][model]["resultSummary"] = result
            else:
                del state["jobs"][model]["resultSummary"]
        response = compare("저장 평가 확인")
        response.raise_for_status()
        assert response.json()["rule"] == expected, (task, count, missed, response.json())
        if count == 31 and not missed:
            if task in ("anomaly", "segmentation"):
                invalid = dict(split="test", label="defect", defective="false", score=None, verdictAtThreshold="NG")
                with store.edit_job(project, model) as entry:
                    entry["resultSummary"] = dict(photos=[invalid] * count)
                unmeasured = compare("미측정 확인")
                unmeasured.raise_for_status()
                assert unmeasured.json()["rule"] == "held"
                if task == "anomaly":
                    good = dict(photoId="p", split="test", label="defect", score=.9, verdictAtThreshold="NG")
                    missed_val = dict(good, split="val", score=.1, verdictAtThreshold="OK")
                    with store.edit_job(project, model) as entry:
                        entry["resultSummary"] = dict(photos=[good] * count + [missed_val])
                    mixed = compare("검증 미검 확인")
                    mixed.raise_for_status()
                    assert mixed.json()["rule"] == "held"
                with store.edit_job(project, model) as entry:
                    entry["resultSummary"] = result
            with store.edit_job(project, model) as entry:
                entry["evaluations"] = [dict(metrics=dict(total=80, missed=1))]
            changed = compare("재평가 확인")
            changed.raise_for_status()
            assert changed.json()["rule"] == "held"
            with store.edit_job(project, model) as entry:
                entry.pop("evaluations")
                entry["frozenResults"] = {}
            empty = compare("빈 평가 확인")
            empty.raise_for_status()
            assert empty.json()["rule"] == "held"
            with store.edit_job(project, model) as entry:
                entry.pop("frozenResults")


@pytest.mark.parametrize(("rule", "description"), [
    ("stored_evaluation", "저장 평가 기준 충족"),
    ("manager_exception", "담당자 서면 예외 허용"),
    ("legacy_allowance", "기존 명시적 허용 유지"),
    ("held", "기준 미충족 · 합격 후보 재검"),
])
def test_report_identifies_pass_rule(rule, description):
    from backend.api.v2.report_tables import policy_rows

    rows = policy_rows({"passCriterion": {"rule": rule}}, str)
    assert ["자동 합격 기준", description] in rows


@pytest.mark.parametrize("task", ["detection", "segmentation"])
def test_team_weight_registration_and_upgrade(server, tmp_path, monkeypatch, task):
    import hashlib
    import shutil
    import subprocess
    import sys
    from pathlib import Path

    from backend import team_pretrained, team_upgrade_precheck
    from backend.api.v2 import decision_records, operations_status, routes
    from backend.engine import training_recipes

    app, api = server
    pid = create(api, task=task)
    project = _project(app, pid)
    base = f"/api/v2/projects/{pid}"
    model = "job_approval"
    folder = Path(project["models_dir"]) / model
    stand_in_weights(project, model)
    cache = tmp_path / "cache"
    cache.mkdir()
    sample = b"synthetic weight fixture"
    digest = hashlib.sha256(sample).hexdigest()
    monkeypatch.delenv("MODU_REQUIRE_DENSE_REGISTRATION", raising=False)
    monkeypatch.setenv("PRETRAINED_WEIGHTS_CACHE_DIR", str(cache))
    recipe = {"detection": "yolox_tiny", "segmentation": "segnext_t"}[task]
    monkeypatch.setitem(training_recipes.PINNED_WEIGHTS, recipe, ("fixture.bin", digest))
    (cache / "fixture.bin").write_bytes(sample)
    assert training_recipes.weight_state(recipe, cache) == "missing"
    (folder / "model_meta.json").write_text(json.dumps(dict(pretrained=True, initialWeightsSha256=digest)))
    with store.transaction(project) as state:
        store.add_job(state, model, "training", last_state="done", frozenResults=dict(modelId=model, task=task))
    monkeypatch.setattr(routes, "_model", lambda *a, **kw: {})
    refused = _designate(api, pid, model)
    assert refused.status_code == 409 and refused.json().get("code") == "pretrained_required"
    for value, note in ((digest[:32], "검토 완료"), (digest, " ")):
        monkeypatch.setattr(sys, "argv", ["register", value, "--licence-note", note])
        with pytest.raises(SystemExit):
            team_pretrained.main()
        assert not team_upgrade_precheck.weight_approved(cache, digest)
    monkeypatch.setattr(sys, "argv", ["register", digest, "--licence-note", "합성 파일 사용 조건 확인"])
    team_pretrained.main()
    assert training_recipes.weight_state(recipe, cache) == "verified"
    # An upgrade copies the data of a stopped service: no background check may write while the folder is copied.
    monkeypatch.setattr("backend.api.v2.session_reuse.schedule", lambda *args: None)
    _designate(api, pid, model).raise_for_status()
    before = store.read_state(project)
    (cache / f"{digest}.approval.json").unlink()
    copy = tmp_path / "upgrade"
    target = copy / "projects" / Path(project["project_dir"]).name
    shutil.copytree(project["project_dir"], target)
    for args, code in (([], 3), (["--ack-pretrained-removal"], 0)):
        command = [sys.executable, "-m", "backend.team_upgrade_precheck", str(copy), *args]
        result = subprocess.run(command, capture_output=True, text=True)
        assert result.returncode == code and model in result.stderr
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("insert into mes.hook values(1,'local-fixture','fixture')")
    monkeypatch.setattr(app.state, "team_accounts", object(), raising=False)
    for _ in range(2):
        designation.migrate_all(app)
        operations_status.queue_alerts(project)
    after = store.read_state(project)
    assert not after.get("activeModelId")
    assert after["jobs"][model] == before["jobs"][model]
    assert after[designation.HISTORY] == before[designation.HISTORY]
    assert api.get(base + "/operations-status").json()["designationRemoval"] == designation.UPGRADE_REMOVAL
    with decision_records.connection(store.v2_dir(project)) as db:
        assert db.execute("select count(*) from mes.outbox where json_extract(body,'$.type')='designation_removed'").fetchone() == (1,)


@pytest.mark.usefixtures("defect_evidence")
def test_a_reviewed_criterion_change_checks_the_whole_criterion_and_its_history(two_spatial_models):
    # A relaxation is reviewed against the whole criterion and its history: any later write, including a change away
    # and back (A -> B -> A) or another designation, makes an earlier review stale.
    app, api, pid, first, second = two_spatial_models
    base = f"/api/v2/projects/{pid}"
    if api.get(base).json()["activeModelId"] != first:
        _designate(api, pid, first).raise_for_status()
    endpoint = base + "/pass-criterion"

    def status():
        data = api.get(base + "/operations-status").json()
        return dict(data["passCriterion"], reviewed=data["passCriterionRevision"])

    def change(when, **values):
        word = values.pop("confirmation", None) or (
            "기준 완화" if values.get("minimumDefects", when["minimumDefects"]) < when["minimumDefects"] else None)
        return api.put(endpoint, headers={"If-Match": when.get("approvalRevision", '"prior"')},
                       json=dict(expectedModelId=first, expectedRuleRevision=when["ruleRevision"],
                                 expectedRevision=when["reviewed"], confirmation=word,
                                 reason="이 기준에서만 확인했습니다.", **values))

    def refused(when):
        before = status()
        response = change(when, minimumDefects=when["minimumDefects"] + 10)
        assert response.status_code == 409 and response.json()["code"] == "criterion_changed", response.text
        assert before == status()

    old = status()
    assert old["minimumDefects"] == 30 and not old["exceptionEnabled"]
    change(old, minimumDefects=40).raise_for_status()
    refused(old)
    change(status(), minimumDefects=old["minimumDefects"]).raise_for_status()
    refused(old)                                      # back at 30, but not the criterion that was reviewed
    reenter = status()
    _designate(api, pid, second).raise_for_status()
    _designate(api, pid, first).raise_for_status()
    refused(reenter)
    # An exception cannot be asked for on any review.
    answer = change(status(), allowException=True, confirmation="자동 합격 허용")
    assert answer.status_code == 409 and answer.json()["code"] == "exception_unavailable"


@pytest.mark.usefixtures("defect_evidence")
def test_criterion_history_does_not_invent_withdrawals_or_changes(server):
    app, api = server
    pid = create(api, task="segmentation")
    base = f"/api/v2/projects/{pid}"
    project = _project(app, pid)
    model = "job_unchanged"
    with store.transaction(project) as state:
        store.add_job(state, model, "training", last_state="done")
        state["activeModelId"] = model

    def change(**updates):
        revision = api.get(base + "/operations-status").json()["passCriterionRevision"]
        response = api.put(base + "/pass-criterion", json=dict(
            expectedRevision=revision, confirmation=None,
            expectedModelId=model, reason="현재 조건을 확인했습니다.", **updates))
        response.raise_for_status()
        return response.json()

    def history():
        return api.get(base + "/designations").json().get("passCriterionHistory", [])

    original = api.get(base + "/operations-status").json()["passCriterion"]
    assert original.pop("minimumDefectsExact") is None
    assert not original["exceptionEnabled"] and original["minimumDefects"] == 30
    assert change(allowException=False) == original
    assert change(minimumDefects=30) == original
    assert history() == []
    assert change(allowException=False, minimumDefects=45)["minimumDefects"] == 45
    assert [(row["minimumDefects"], row.get("allowException")) for row in history()] == [(45, None)]
    assert change(allowException=False, minimumDefects=45)["minimumDefects"] == 45
    assert len(history()) == 1
    # A release an earlier version stored is withdrawn by an explicit request, once, and recorded as such.
    with store.transaction(project) as state:
        state["autoOkOverride"] = dict(modelId=model, enabled=True, writtenReason="검토 완료")
    assert not change(allowException=False)["exceptionEnabled"]
    assert len(history()) == 2 and history()[-1]["allowException"] is False
    assert not store.metadata(project)[0].get("autoOkOverride")
    change(allowException=False)
    assert len(history()) == 2


def test_project_criterion_never_grants_an_anomaly_exception_whatever_the_field_counts_say(server, monkeypatch):
    """The exception does not exist for anomaly detection, so no field count can open it (it used to be re-checked here)."""
    from backend.api.v2 import routes

    app, api = server
    pid = create(api, task="anomaly")
    base = f"/api/v2/projects/{pid}"
    project = _project(app, pid)
    model = "job_review"
    with store.transaction(project) as state:
        store.add_job(state, model, "training", last_state="done")
        state["activeModelId"] = model

    facts = dict(reason="miss_bound_exceeded", threshold=.42, missRateTarget=.05,
                 missRateUpper95=None, independentMisses=0, independentDefects=0, fieldEvidence={})
    monkeypatch.setattr(routes, "_anomaly_data", lambda *args: (None, [], dict(facts)))
    monkeypatch.setattr(routes, "_job_view", lambda *args: {"state": "done"})

    def grant():
        policy = api.get(base).json()["validationPolicy"]
        revision = api.get(base + "/operations-status").json()["passCriterionRevision"]
        return api.put(base + "/pass-criterion", headers={"If-Match": policy["passCriterion"]["approvalRevision"]},
                       json=dict(expectedModelId=model, expectedReleaseRevision=policy["releaseRevision"],
                                 expectedRevision=revision, confirmation="자동 합격 허용",
                                 allowException=True, reason="현장 확인 결과를 대조했습니다."))

    for update in (dict(), dict(independentDefects=2, missRateUpper95=.78), dict(independentDefects=500, missRateUpper95=.006)):
        facts.update(update)
        answer = grant()
        assert answer.status_code == 409 and answer.json()["code"] == "exception_unavailable", answer.text
    assert not store.metadata(project)[0].get("autoPassException")
    assert not api.get(base + "/designations").json().get("passCriterionHistory")


@pytest.mark.usefixtures("defect_evidence")
def test_concurrent_criterion_updates_preserve_history(two_spatial_models):
    from concurrent.futures import ThreadPoolExecutor

    app, api, pid, first, second = two_spatial_models
    base = f"/api/v2/projects/{pid}"
    if api.get(base).json()["activeModelId"] != first:
        _designate(api, pid, first).raise_for_status()

    def proposals():
        status = api.get(base + "/operations-status").json()
        assert status["activeModelId"] == first
        basis = dict(expectedModelId=first, expectedRevision=status["passCriterionRevision"])
        return [dict(basis, reason="합격 기준 검토", minimumDefects=31),
                dict(basis, reason="담당자 확인", minimumDefects=32)]

    edits = proposals()
    history = api.get(base + "/designations").json().get("passCriterionHistory", [])
    with ThreadPoolExecutor(2) as pool:
        replies = list(pool.map(lambda edit: api.put(base + "/pass-criterion", json=edit), edits))
    assert sorted(r.status_code for r in replies) == [200, 412]
    stale = next(i for i, r in enumerate(replies) if r.status_code == 412)
    assert replies[stale].json()["code"] == "pass_criterion_changed"
    assert len(api.get(base + "/designations").json()["passCriterionHistory"]) == len(history) + 1
    # A second write must be based on the winning value.
    refreshed = proposals()[stale]
    assert refreshed["expectedRevision"] != edits[stale]["expectedRevision"]
    # Which write wins is a race. A write that lowers what the winner set is a relaxation and says so.
    won = api.get(base + "/operations-status").json()["passCriterion"]["minimumDefects"]
    if refreshed["minimumDefects"] < won:
        refreshed["confirmation"] = "기준 완화"
    replies[stale] = api.put(base + "/pass-criterion", json=refreshed)
    for reply in replies:
        reply.raise_for_status()
    stored = api.get(base + "/designations").json()["passCriterionHistory"]
    assert len(stored) == len(history) + 2
    assert {row["reason"] for row in stored[-2:]} == {"합격 기준 검토", "담당자 확인"}
    before = api.get(base + "/operations-status").json()["passCriterion"]
    assert before["minimumDefects"] == refreshed["minimumDefects"] and not before["exceptionEnabled"]
    _designate(api, pid, second).raise_for_status()
    assert api.get(base + "/operations-status").json()["passCriterion"]["rule"] == "held"
    # No write can ask for an exception.
    status = api.get(base + "/operations-status").json()
    answer = api.put(base + "/pass-criterion", json=dict(
        expectedModelId=second, expectedRevision=status["passCriterionRevision"], allowException=True,
        reason="담당자 확인", confirmation="자동 합격 허용"))
    assert answer.status_code == 409 and answer.json()["code"] == "exception_unavailable"


def seed_approved_dense_fixture(project, model, cache, monkeypatch=None):
    """Model provenance and matching synthetic registration for an evaluation fixture."""
    from hashlib import sha256
    from pathlib import Path

    cache.mkdir(exist_ok=True, parents=True)
    if monkeypatch is not None:
        monkeypatch.setenv("PRETRAINED_WEIGHTS_CACHE_DIR", str(cache))
    digest = sha256(b"synthetic dense fixture").hexdigest()
    (cache / (digest + ".approval.json")).write_text(json.dumps(dict(sha256=digest, licenceNote="합성 시험 파일")))
    meta = Path(project["models_dir"]) / model / "model_meta.json"
    meta.parent.mkdir(parents=True, exist_ok=True)
    meta.write_text(json.dumps(dict(initialWeightsSha256=digest, pretrained=True)))


@pytest.mark.parametrize(("historic", "current"), [(2, 0), (0, 1)])
def test_designation_checks_training_and_current_normal_roles(server, monkeypatch, historic, current):
    from collections import OrderedDict
    from backend.api import routes_evaluation
    from backend.api.v2 import listed_files
    from backend.engine import model_files

    # Supply the engine answers before the server freezes the rows and records the misses.
    # A full test split lets the same photos be evaluated again under the new good label.
    evaluate = routes_evaluation.run_or_load_evaluation

    def measured(**kwargs):
        result = evaluate(**kwargs)
        wrong = {"NG": historic, "OK": current}
        labels = ["NG", "OK"]
        cells = [[0, 0], [0, 0]]
        for row in result["test_predictions"]:
            truth = row["ground_truth"]
            i = labels.index(truth)
            j = 1 - i if wrong[truth] else i
            wrong[truth] -= int(i != j)
            cells[i][j] += 1
            row.update(predicted_class=labels[j], confidence=.99, is_correct=i == j)
        assert not any(wrong.values())
        result["confusion_matrix"] = dict(classes=labels, matrix=cells)
        return result

    monkeypatch.setattr(routes_evaluation, "run_or_load_evaluation", measured)
    app, api = server
    pid = create(api, "지정 전 양품 이름표 변경")
    imported(api, pid, per_label=20)
    base = f"/api/v2/projects/{pid}"
    save_good_label(api, base, "OK").raise_for_status()
    model = train(api, pid)["modelId"]
    path = base + f"/models/{model}"
    first = api.get(path + "/results").raise_for_status().json()
    assert first["split"] == "test"
    total = first["total"]

    # What the training itself recorded as missed stays in the numbers of today until two people settle it (R145).
    project = _project(app, pid)
    original = api.get(path + "/designation-preview").json()["candidateTraining"]
    split = original["evaluation"]["split"]
    assert original["normal"] == ["OK"]
    assert total == sum(p["split"] == "test" for p in store.read_state(project)["photos"].values())
    listed = api.get(base + "/models").json()["items"][0]["metrics"][split]
    assert original["evaluation"]["missed"] == listed["missed"] == historic
    unsettled = missed_evidence.load(project, store.read_state(project)).unsettled()
    change_good(api, base, "NG")
    page = api.get(path + "/results").json()
    assert page["evaluationFacts"]["missed"] == current + len(unsettled)
    preview = api.get(path + "/designation-preview").json()
    item = api.get(base + "/models").json()["items"][0]
    assert item["recordedClassificationMode"] == "inspection"
    assert_changed_good(item, preview, page, total, earlier=historic)
    refused = api.put(path + "/active", json={"reason": "  "})
    assert refused.status_code == 422 and refused.json()["code"] == "reason_required"
    assert api.get(base).json()["activeModelId"] is None
    state = store.read_state(project)
    recorded = designation.classification_training(project, state, model, state["jobs"][model])
    assert recorded == dict(original, designationNormal=["NG"])

    fresh = api.post(path + "/evaluations", json={}).raise_for_status().json()
    assert not fresh["partial"] and fresh["evaluated"] == total > 0
    assert fresh["metrics"]["missed"] == current
    preview = api.get(path + "/designation-preview").json()
    assert preview["candidate"] is not None and preview["candidate"] == preview["candidateTest"]
    assert preview["candidate"]["missed"] == current and preview["candidate"]["total"] == total
    assert preview["candidateTraining"] is None and "candidateReevaluation" not in preview
    assert preview["passCriterion"]["rule"] == "held"
    assert preview["warning"] == "missed_defects" and preview["reasonRequired"]
    refused = api.put(path + "/active", json={"reason": "  "})
    assert refused.status_code == 422 and refused.json()["code"] == "reason_required"
    # A cold list gives no figures while the background reader checks the model.
    monkeypatch.setattr(model_files, "kept_digest", lambda _: None)
    monkeypatch.setattr(listed_files, "_readings", OrderedDict())
    pending = api.get(base + "/models").json()["items"][0]
    assert pending["evaluationRequired"]["checking"] is True
    assert pending["metrics"][split] == uncounted(total, historic)
    listed_files._reader.submit(lambda: None).result(timeout=10)
    item = api.get(base + "/models").json()["items"][0]
    assert item["currentEvaluation"]["id"] == fresh["id"] and item["metrics"]["test"]["missed"] == current
    saved = _designate(api, pid, model, reason="두 기준의 불량 사진 확인")
    assert saved.status_code == 200
    entry = saved.json()["entry"]
    assert "training" not in entry and entry["validation"] == preview["candidate"]
    change_good(api, base, "OK")
    log = api.get(base + "/designations").json()["items"][0]
    assert "training" not in log and log["validation"] == entry["validation"] and log["validation"]["missed"] == current
    assert log["warning"] == "missed_defects" and log["reason"] == "두 기준의 불량 사진 확인"
    save_good_label(api, base, None).raise_for_status()
    item = api.get(base + "/models").json()["items"][0]
    assert item["recordedClassificationMode"] == "inspection"
    assert item["metrics"][split] == uncounted(total, historic)
    assert item["evaluationRequired"]["change"] == "good" and item["evaluationRequired"]["photos"] == 0
    assert designation.classification_training(project, store.read_state(project), model,
                                               store.job_entry(project, model))["evaluation"]["missed"] == historic


def test_search_validation_miss_needs_reason_even_with_clean_test_result(server, monkeypatch):
    from pathlib import Path
    from backend.api.v2 import routes

    app, api = server
    pid = create(api, task="classification")
    project = _project(app, pid)
    model = "job_candidate"
    stand_in_weights(project, model)
    result = dict(modelId=model, task="classification", split="test", total=4, readUpright=True,
                  confusion=dict(labels=["OK", "NG"], cells=[[2, 0], [0, 2]]))
    with store.transaction(project) as state:
        state["labels"] = ["OK", "NG"]
        store.set_normal_label(state, "OK")
        store.add_job(state, model, "training", last_state="done", frozenResults=result, searchId="search")
        store.add_job(state, "search", "search", last_state="done",
                      candidates=[dict(jobId=model, validation=dict(total=6, missed=2))])
    with_measured_files(project, model)
    monkeypatch.setattr(routes, "_model", lambda *args, **kwargs: {})
    base = f"/api/v2/projects/{pid}"
    path = base + f"/models/{model}"
    preview = api.get(path + "/designation-preview").json()
    assert preview["candidate"]["missed"] == 0
    assert preview["candidateTraining"]["validationMissed"] == 2
    assert preview["warning"] == "missed_defects" and preview["reasonRequired"]
    refused = api.put(path + "/active", json={})
    assert refused.status_code == 422 and refused.json()["code"] == "reason_required"
    saved = _designate(api, pid, model, reason="검증에서 놓친 불량 확인")
    assert saved.status_code == 200
    entry = api.get(base + "/designations").json()["items"][0]
    assert entry["training"]["validationMissed"] == 2 and entry["validation"]["missed"] == 0
