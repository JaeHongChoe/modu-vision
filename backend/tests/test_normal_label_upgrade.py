"""The upgrade preserves a single implicit good role and requires a choice if it is uncertain."""
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys

import pytest
from fastapi import Request, UploadFile

from backend import team_upgrade_precheck
from backend.api.v2 import designation, inspection, line_inference, line_keys, routes, store, verdict
from backend.api.v2.errors import ApiV2Error
from backend.engine import getitune_runtime
from backend.tests.test_api_v2 import save_good_label, server
from backend.tests.test_day_one_routing import FakeClassifier, _held_project, _image, _inspect

# The stops of a model's own pass are the subject: with the value closed they would hold for the lock alone.
pytestmark = pytest.mark.usefixtures("opened_release")


def older_project(server, monkeypatch, labels):
    app, api, pid, project = _held_project(server, monkeypatch, "classification")
    folder = Path(project["models_dir"]) / "model"
    folder.mkdir(parents=True, exist_ok=True)
    fake = FakeClassifier(folder, {80: (labels[0], .9999), 90: (labels[-1], .99)})
    fake.metadata["classes"] = labels
    (folder / "model_meta.json").write_text(json.dumps(fake.metadata))
    (folder / "job_receipt.json").write_text(json.dumps({"status": "completed"}))
    monkeypatch.setattr(getitune_runtime, "classifier", lambda *a, **k: fake)
    monkeypatch.setattr(inspection, "classifier", lambda *a, **k: fake)
    with store.transaction(project) as state:
        state.update(variant="goodbad", normal_label=None, labels=labels, normal_aliases=[])
        for key in ("explicit_roles", "normalRevision", "normalLabelCleared"):
            state.pop(key, None)
    return app, api, f"/api/v2/projects/{pid}", project, fake


def test_upgrade_makes_the_one_existing_good_name_explicit_exactly_once(server, monkeypatch):
    app, api, base, project, fake = older_project(server, monkeypatch, ["good", "defect"])
    old = dict(store.read_state(project), explicit_roles=False)
    before = [routes._predict_model(None, project, "model", _image(i), "check.png", policy_state=old, runtime=fake)
              for i in (80, 90)]
    assert before[0]["verdict"] == "REVIEW" and before[0]["heldModelGood"] and before[1]["verdict"] == "NG"
    for _ in range(2):
        designation.migrate_all(app)
        state = store.read_state(project)
        assert state["normal_label"] == "good" and state["explicit_roles"] is True
        assert not state.get("normalLabelRequired") and state.get("normalRevision", 0) == 0
        assert state["activeModelId"] == "model"
        assert api.get(base).json()["classificationMode"] == "inspection"
        assert not api.get(base + "/operations-status").json()["normalLabelRequired"]
        event, = api.get(base + "/designations").json()["passCriterionHistory"]
        assert event["origin"] == "upgrade" and event["actor"] == "server" and event["modelId"] == "model"
        assert "갱신" in event["reason"] and "good" in event["reason"]
        assert inspection.freeze_policy(project, "model")["mode"] == "inspection"
        after = [routes._predict_model(None, project, "model", _image(i), "check.png", policy_state=state, runtime=fake)
                 for i in (80, 90)]
        assert before == after
        assert verdict.verdict("good", 1, verdict.project_normal_classes(["good", "defect"], state)) == "OK"


@pytest.mark.parametrize("labels", [("good", "OK", "defect"), ("A", "B")])
def test_unresolved_role_stops_line_and_never_inherits_a_pass_until_chosen(server, monkeypatch, labels):
    app, api, base, project, fake = older_project(server, monkeypatch, list(labels))
    pid = project["id"]
    line_keys.issue(app.state.project_dir, pid, "admin", "검사 입력")
    with store.transaction(project) as state:
        state["autoPassException"] = dict(modelId="model", enabled=True, reason="기존 운영", ruleRevision=0)
    designation.migrate_all(app)
    designation.migrate_all(app)
    state = store.read_state(project)
    assert state["normalLabelRequired"] and not state.get("normal_label")
    assert state.get("normalRevision") == 1 and not state.get("autoPassException")
    assert not verdict.project_normal_classes(labels, state)
    view = api.get(base).json()
    assert view["normalLabelRequired"] and view["classificationMode"] == "inspection"
    status = api.get(base + "/operations-status").json()
    assert status["normalLabelRequired"] and status["activeModelId"] == "model"
    assert status["passCriterion"]["rule"] == "held"
    source, = status["lineKeys"]
    assert source["state"] == "stopped" and not source["canResume"] and "양품 이름표" in source["stopReason"]
    approval = dict(expectedModelId="model", allowException=True, reason="예외 신청",
                    expectedRevision=status["passCriterionRevision"],
                    expectedRuleRevision=state["passRuleRevision"], confirmation="자동 합격 예외 허용")
    refused = api.put(base + "/pass-criterion", json=approval)
    # A classification project has no exception at all now (it is refused before the label is looked at); the
    # point of this test is that an unresolved role never carries or gets an exception.
    assert refused.status_code == 409 and refused.json()["code"] in ("normal_label_required",
                                                                     "exception_miss_bound_exceeded")
    recipe = inspection.freeze_policy(project, "model")
    assert recipe["mode"] == "inspection" and recipe["policy"]["automaticPassSuspended"]
    result = routes._predict(None, project, "model", _image(80), "check.png", runtime=fake)
    assert result["verdict"] == "REVIEW" and result["reason"] == "normal_label_required"
    # Even a predictor that returns a pass directly cannot bypass the transaction check.
    with monkeypatch.context() as stale:
        stale.setattr(routes, "_predict", lambda *a, **kw: dict(prediction=labels[0], confidence=1, verdict="OK"))
        photo = _inspect(api, pid, [("new.png", _image(80))])["new.png"]
    assert photo["verdict"] == "REVIEW" and photo["reasonCode"] == "normal_label_required"
    assert not photo.get("decision") and not photo.get("fieldAssignment")
    request = Request(dict(type="http", app=app, path_params={"project_id": pid}))
    request.state.scoped_project = project
    request.state.line_key_id = "test"
    with pytest.raises(ApiV2Error) as refused:
        line_inference.infer(pid, "operating", request, UploadFile(BytesIO(_image(80)), filename="check.png"),
                             5, idempotency_key="previous")
    assert refused.value.status == 409 and refused.value.code == "line_model_mode"
    with pytest.raises(ApiV2Error) as refused:
        line_inference.prepare_line_model(request, project, "model")
    assert refused.value.code == "line_model_mode"
    save_good_label(api, base, labels[0]).raise_for_status()
    designation.migrate_all(app)
    resolved = api.get(base + "/operations-status").json()
    assert not resolved["normalLabelRequired"] and resolved["lineKeys"][0]["state"] == "running"
    assert api.get(base).json()["normalLabel"] == labels[0]
    assert inspection.crossed_normal_role(store.metadata(project)[0], recipe)
    assert not store.read_state(project).get("autoPassException")
    assert line_inference.prepare_line_model(request, project, "model")[0]["mode"] == "inspection"


@pytest.mark.parametrize("choice", [dict(variant="kinds"), dict(explicit_roles=True), dict(normalLabelCleared=True),
                                    dict(normalRevision=2), dict(normal_label="defect")])
def test_upgrade_preserves_explicit_sorting_roles_and_user_choices(tmp_path, choice):
    project = dict(project_dir=str(tmp_path), task="classification")
    store.init_project(project)
    with store.transaction(project) as state:
        state.update(variant="goodbad", labels=["good", "defect"])
        state.update(choice)
    before = store.read_state(project)
    assert not designation.migrate(project)
    assert store.read_state(project) == before


def test_standalone_precheck_finds_legacy_goodbad_in_both_catalogues_without_writing(tmp_path):
    for name in ("one", "two", "kinds", "cleared", "assigned"):
        folder = tmp_path / "projects" / name
        folder.mkdir(parents=True)
        (folder / "project.json").write_text(json.dumps({"task": "classification"}))
        project = dict(project_dir=str(folder), task="classification")
        store.init_project(project)
        meta = dict(store.read_legacy(project), variant="kinds" if name == "kinds" else "goodbad",
                    normal_label="OK" if name == "assigned" else None, normalLabelCleared=name == "cleared")
        if name == "one":
            store.state_file(project).write_text(json.dumps(meta))
        else:
            store.write_state(project, meta)
    files = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    script = Path(team_upgrade_precheck.__file__).read_text(encoding="utf-8")
    result = subprocess.run([sys.executable, "-I", "-", str(tmp_path)], input=script, capture_output=True,
                            text=True, timeout=20)
    assert result.returncode == 0
    lines = [line for line in result.stderr.splitlines() if "양품 이름표" in line]
    assert len(lines) == 2 and "one" in lines[0] and "two" in lines[1]
    assert all("재검" in line and "라인" in line for line in lines)
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == files


def test_upgrade_cannot_change_the_old_models_normal_class(tmp_path):
    project = dict(project_dir=str(tmp_path), task="classification", models_dir=str(tmp_path / "models"))
    store.init_project(project)
    folder = Path(project["models_dir"]) / "job_older"
    folder.mkdir(parents=True)
    (folder / "job_receipt.json").write_text(json.dumps({"status": "completed"}))
    (folder / "model_meta.json").write_text(json.dumps({"classes": ["good", "NG"]}))
    with store.transaction(project) as state:
        state.update(variant="goodbad", activeModelId="job_older", labels=["OK", "NG"])
    assert designation.migrate(project)
    pending = store.read_state(project)
    assert pending["normalLabelRequired"] and not pending.get("normal_label")
    # A later change of the catalogue is not an operator's approval.
    with store.transaction(project) as state:
        state["labels"] = ["good", "NG"]
    assert not designation.migrate(project)
    assert store.read_state(project)["normalLabelRequired"]
