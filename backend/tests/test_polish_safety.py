"""Independent safety review. Run explicitly with pytest; assertions specify the safe outcome."""
import csv
import io
import json
import os

from backend.api.v2 import decision_records, field_evidence, inspection, inspection_counts, inspection_region
from backend.api.v2.errors import ApiV2Error
from backend.tests.test_field_evidence import confirm, inspect
from backend.tests.test_inspection_region import LEFT_HALF, png
from backend.tests.test_api_v2 import server


def test_lowering_minimum_from_stale_region_must_not_open_saved_gate(server, monkeypatch):
    from backend.api.v2 import designation, store
    from backend.tests.test_api_v2 import create
    from backend.tests.test_operating_model import _project, mark_designated
    from backend.tests.test_inspection_region import put
    app, api = server
    pid = create(api, "기준 판 동시 변경")
    project = _project(app, pid)
    model = "job_region_minimum"
    base = f"/api/v2/projects/{pid}"
    with store.transaction(project) as state:
        store.add_job(state, model, "training", last_state="done")
    mark_designated(app.state.project_dir, pid, model)
    monkeypatch.setattr(designation, "stored_pass_facts", lambda *_: dict(split="test", defects=1, missed=0))
    assert put(api, base, 0, include=[LEFT_HALF], outside="mask", outsideReason="확인").is_success
    assert put(api, base, 1).is_success
    assert designation.operating_criterion(project,store.metadata(project)[0],model)["rule"] == "held"
    # The minimum never goes below 30: it is raised first, so that the change under test is a relaxation.
    api.put(base+"/pass-criterion",json=dict(
        expectedRevision=api.get(base + "/operations-status").json()["passCriterionRevision"],
        expectedModelId=model, minimumDefects=90, reason="먼저 높임")).raise_for_status()
    result = api.put(base+"/pass-criterion",json=dict(
        expectedRevision=api.get(base + "/operations-status").json()["passCriterionRevision"], confirmation="기준 완화",
        expectedModelId=model, expectedRegionRevision=1, minimumDefects=40, reason="가린 범위에 대한 결정"))
    assert result.status_code == 409, (result.status_code, result.json())


def test_undo_is_not_another_persons_first_verdict(server):
    from backend.tests.test_api_v2 import create
    from backend.tests.test_operating_model import _project
    from backend.api.v2 import store
    app, api = server
    pid = create(api, "두 사람 확인 이력")
    project = _project(app, pid)
    with store.transaction(project) as state:
        state["secondCheckPercent"] = 100
    directory = store.v2_dir(project)
    root = directory / "inspections" / ("a" * 32)
    root.mkdir(parents=True)
    receipt(root, "sorting", result=dict(verdict=None, prediction="원형"))
    with inspection.connection(root) as db:
        db.execute("update run set spec=?", (json.dumps(dict(mode="sorting",displayName="분류 검사")),))
    with decision_records.connection(directory) as db:
        at = "2026-01-01T00:00:00Z"
        decision_records.save(db, dict(
            decisionId=root.name+"-1", runId=root.name, rowId=1, source="run", modelId="m",
            time=at, verdict="재검", reasons=["no_verdict"], prediction="원형",
            humanVerdict=None, modelVerdict=None, overrideHistory=[
                dict(at=at, event="decision", decision="사각형", revision=1, actor="first"),
                dict(at=at, event="undo", decision=None, revision=2, actor="first")]))
    items = api.get(f"/api/v2/projects/{pid}/review").json()["items"]
    assert not [r for r in items if r["kind"]=="second" and r.get("decision") is None], items


def test_calibration_must_use_most_recent_confirmation_not_intake(tmp_path):
    from backend.api.v2 import calibration
    with decision_records.connection(tmp_path) as db:
        for i, when, truth in ((2, 3, "OK"), (1, 4, "NG")):
            decision_records.save(db, dict(
                decisionId=str(i), modelId="m", time=f"2026-01-01T00:0{i}:00Z", photoHash="same",
                humanVerdict=truth, modelVerdict="REVIEW", prediction="good", score=.999,
                overrideHistory=[dict(at=f"2026-01-01T00:0{when}:00Z", decision=truth)]))
        if hasattr(calibration, "_same_region"):
            rows, _ = calibration.confirmed_rows(db, "m", {"good"}, {})
        else:  # Baseline contract
            rows = calibration.confirmed_rows(db, "m", {"good"})
        assert rows[0]["truth"] == "NG", rows


def test_confirmation_between_calibration_preview_check_and_write(server, tmp_path, monkeypatch):
    from backend.api.v2 import calibration, store
    from backend.tests.test_day_one_calibration import _classifier_project, _seed_confirmed, _approval
    _, api, pid, project = _classifier_project(server, monkeypatch, tmp_path)
    url = f"/api/v2/projects/{pid}/models/model/calibration"
    _seed_confirmed(project, "model")
    initial = api.get(url).json()
    original = calibration.proposal
    def concurrent(*args, **kwargs):
        shown = original(*args, **kwargs)
        monkeypatch.setattr(calibration, "proposal", original)
        # A folder review writes its ledger in a separate transaction (change_decision).
        with decision_records.connection(store.v2_dir(project)) as db:
            at = "2026-01-01T00:00:00Z"
            decision_records.save(db, dict(
                decisionId="late", modelId="model", time=at, photoHash="late", humanVerdict="NG",
                modelVerdict="REVIEW", prediction="good", score=.999,
                overrideHistory=[dict(at=at, decision="NG")]))
        return shown
    monkeypatch.setattr(calibration, "proposal", concurrent)
    response = api.post(url, json=_approval(initial, "동시 확인"))
    assert response.status_code == 409, (response.status_code, response.json().get("current"),
                                         response.json().get("proposed"))


def test_failed_defect_prediction_is_not_a_complete_reassessment(tmp_path, monkeypatch):
    from backend.api.v2 import model_manifests, model_timing, routes, training_options
    project = dict(task="anomaly", project_dir=tmp_path, models_dir=tmp_path)
    region = dict(include=[LEFT_HALF], outside="mask", revision=1)
    photo = dict(name="a.png", split="test", sha256="digest", label="defect")
    state = dict(photos={"a": photo}, inspectionRegion=region, jobs={"m": {}})
    source = tmp_path / "a.png"
    source.write_bytes(png())
    monkeypatch.setattr(model_manifests, "object_path", lambda *_: source)
    monkeypatch.setattr(model_timing, "record_comparison", lambda *_: None)
    monkeypatch.setattr(training_options, "finish_evidence", lambda *_: None)
    monkeypatch.setattr(routes, "_predict", lambda *a, **kw: dict(
        score=None, regions=[], verdict="REVIEW", processingError="processing_failed"))
    metrics = training_options._score(None, project, ["m"], "test", state)["models"][0]
    monkeypatch.setattr(inspection_region, "_manifest_region", lambda *_: (inspection_region.digest_of(region), 1))
    report = dict(originalTotal=1, evaluated=1, manifestDigest="evaluation", metrics=metrics)
    summary, hold = inspection_region.assessment(project, state, {"evaluations": [report]})
    assert hold, (metrics, summary)


def test_unreadable_latest_record_cannot_resurrect_older_approval(tmp_path, monkeypatch):
    region = dict(include=[LEFT_HALF], outside="mask", revision=1)
    state = dict(inspectionRegion=region)
    def manifest(directory, digest):
        return (inspection_region.digest_of(region), 1) if digest == "older" else None
    monkeypatch.setattr(inspection_region, "_manifest_region", manifest)
    old = dict(originalTotal=10, evaluated=10, manifestDigest="older", metrics=dict(missed=0))
    new = dict(old, manifestDigest="unreadable", metrics=dict(missed=1))
    result = inspection_region.assessment(dict(project_dir=tmp_path), state, dict(evaluations=[old,new]))
    assert result[1], result


def test_compare_after_normal_rename_counts_raw_pass_as_miss(tmp_path, monkeypatch):
    from backend.api.v2 import training_options
    from backend.engine import getitune_runtime
    project = dict(task="classification", models_dir=tmp_path)
    evaluation = dict(split="test", readUpright=True, confusion=dict(labels=["원형","흠"]),
                      predictionRows=[dict(photoId="a",prediction="원형",confidence=.99)])
    state = dict(normal_label="원판", normal_aliases=["원형"], labels=["원판","흠"],
                 jobs={"m":dict(evaluation=evaluation)}, photos={"a":dict(label="흠", split="test")})
    monkeypatch.setattr(inspection_region, "same_as_training", lambda *_: True)
    monkeypatch.setattr(getitune_runtime, "classifier", lambda *_: None)
    metrics = training_options._score(None, project, ["m"], "test", state)["models"][0]
    assert metrics["photos"][0]["modelVerdict"] == "OK"
    assert metrics["missed"] == 1 and metrics["photos"][0]["missed"], metrics


def test_report_replay_cannot_invert_live_normal_role(tmp_path, monkeypatch):
    from backend.api.v2 import report_tables
    from backend.engine import getitune_runtime
    monkeypatch.setattr(getitune_runtime, "classifier", lambda *_: None)
    project = dict(task="classification", models_dir=tmp_path)
    state = dict(normal_label="원형", labels=["원형","사각형"], photos={})
    result = dict(confusion=dict(labels=state["labels"]))
    row = dict(truth="원형", prediction="원형", confidence=.95)
    entry = dict(evaluation=dict(predictionRows=[row]))
    current = dict(normalLabel="사각형", reviewThreshold=.8, defectThreshold=.6,
                   automaticPassSuspended=True)
    records, known = report_tables.rows_for_model(project, "m", result, entry, state, current)
    assert not known or records[0]["verdict"] == "NG", records


def test_same_geometry_cannot_forget_a_confirmed_pass_miss(tmp_path):
    facts = dict(threshold=.8, missRateUpper95=None, reason="miss_bound_exceeded")
    state = dict(activeModelId="m", fieldAuditPercent=100)
    exception = dict(modelId="m", enabled=True, reason="예외 사유", writtenReason="예외 사유")
    before = field_evidence.configuration("m", facts, dict(state, autoPassException=exception))
    with decision_records.connection(tmp_path) as db:
        confirm(db, inspect(db, before, "001", passed=True), "NG")
        assert field_evidence.permission(before, field_evidence.read(db, before["key"]))["reviewAllNormal"]
        # Change to a mask, then return to the original whole photo. The owner reapplies the exception.
        whole = inspection_region.empty(revision=2)
        restored = dict(state, inspectionRegion=whole, autoPassException=dict(
            exception, regionDigest=inspection_region.digest_of(whole)))
        after = field_evidence.configuration("m", facts, restored)
        gate = field_evidence.permission(after, field_evidence.read(db, after["key"]))
        assert gate["reviewAllNormal"], gate


def test_missing_model_record_cannot_clear_region_hold(tmp_path, monkeypatch):
    def missing(*args):
        raise ApiV2Error(404, "not_found", "기록 없음")
    monkeypatch.setattr(inspection_region.store, "job_entry", missing)
    project = dict(task="detection", project_dir=tmp_path)
    state = dict(inspectionRegion=inspection_region.empty(revision=2))
    if hasattr(inspection_region, "pass_context"):
        assert inspection_region.pass_context(project, "m", state)["regionHold"]
    assert inspection_region.held(project, "m", state)


def receipt(root, mode="inspection", *, blocked=False, result=None):
    with inspection.connection(root) as db:
        db.execute("create table run(spec)")
        db.execute("insert into run values(?)", (json.dumps(dict(mode=mode,createdAt="2026-01-01T00:00:00Z",folder=None)),))
        db.execute("create table photos(id integer primary key,name,result,decision,reviewer,reviewedAt)")
        inspection_counts.initialize(db)
        db.execute("insert into photos values(1,'a.png',?,NULL,NULL,NULL)",
                   (json.dumps(result or dict(verdict="OK")),))
        if blocked:
            db.execute("insert into evidence values(1,?)", (json.dumps(dict(needsReview=True)),))
            assert inspection_counts.read(db)[1] == 1
    (root / "1").write_bytes(b"sample")


def exported(root):
    return next(csv.DictReader(io.StringIO(b"".join(inspection.csv_chunks(root)).decode("utf-8-sig"))))


def test_export_must_identify_changed_evidence(tmp_path):
    receipt(tmp_path, blocked=True)
    row = exported(tmp_path)
    assert "재검" in str(row), row


def test_sorting_csv_cannot_present_a_class_as_automatic_pass(tmp_path):
    receipt(tmp_path, "sorting", result=dict(verdict=None, prediction="합격"))
    row = exported(tmp_path)
    assert row.get("자동 판정") != "합격", row


def snapshot(root):
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        if hasattr(inspection.display_names, "export_scope"):
            return inspection.sorted_copy(root,"out",fd,project_name="검사",unprocessed=0)
        return inspection.sorted_copy(root, "run", "out", fd)
    finally:
        os.close(fd)


def test_undo_after_copy_preflight_must_not_publish_a_blocked_pass(tmp_path):
    receipt(tmp_path)
    with inspection.connection(tmp_path) as db:
        assert inspection_counts.read(db)[1] == 0
        # On undo the previously resolved evidence becomes blocked again.
        db.execute("insert into evidence values(1,?)", (json.dumps(dict(needsReview=True)),))
    try:
        copied = snapshot(tmp_path)
    except ApiV2Error:
        return
    assert not copied["copied"].get("합격"), copied


def test_missing_reject_must_not_publish_a_partial_copy(tmp_path):
    receipt(tmp_path, result=dict(verdict="NG"))
    (tmp_path / "1").unlink()
    try:
        copied = snapshot(tmp_path)
    except ApiV2Error:
        return
    assert False, copied
