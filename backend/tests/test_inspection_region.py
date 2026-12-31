"""Inspection region (ROI) and exclusion areas (wave 2, package 2-A).

The region must give the model the same pixels in training, evaluation, inspection, line requests and
the package; a finding outside the region may never pass silently; and a region change after designation
holds automatic passes until the operating model is re-evaluated with the new region.
"""
import io
import json
import time
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from backend.tests.model_fixture import write_model
from backend.api.v2 import inspection, inspection_region, model_manifests, region_geometry as geometry, routes, store
from backend.tests.test_api_v2 import (create, imported, installed_optional_task_engines, photos,  # noqa: F401
                                       server, wait, wait_for_model_timings)
from backend.tests.test_getitune_journey import daemon  # noqa: F401
from backend.tests.test_operating_model import defect_evidence  # noqa: F401
from backend.tests.training_end import require_done

FILL = list(geometry.FILL)
LEFT_HALF = {"kind": "rect", "points": [[0, 0], [0.5, 1]]}
CORNER = {"kind": "rect", "points": [[0.75, 0.75], [1, 1]]}


def png(width=80, height=40, color=(200, 30, 30)):
    out = io.BytesIO()
    Image.new("RGB", (width, height), color).save(out, "PNG")
    return out.getvalue()


def rgb_of(data):
    return np.asarray(Image.open(io.BytesIO(data)).convert("RGB"))


# ---------------------------------------------------------------- geometry

def test_canonical_rules_and_digest_ignore_names_and_reasons():
    region = dict(include=[LEFT_HALF], outside="mask",
                  exclude=[dict(CORNER, handling="mask", name="날짜 인쇄", reason="매번 다름")])
    renamed = dict(region, exclude=[dict(CORNER, handling="mask", name="다른 이름", reason="다른 사유")])
    assert geometry.digest(region) == geometry.digest(renamed)
    assert geometry.digest(region) != geometry.digest(dict(region, outside="review"))
    assert geometry.WHOLE_PHOTO == geometry.digest({}) == geometry.digest(dict(outside="mask"))
    # Without inspection areas nothing is outside, so the outside handling has no effect.
    assert geometry.canonical(dict(outside="mask"))["outside"] == "review"
    for bad in ([{"kind": "rect", "points": [[0, 0], [0, 1]]}],
                [{"kind": "polygon", "points": [[0, 0], [1, 1]]}],
                [{"kind": "rect", "points": [[0, 0], [1.2, 1]]}],
                [{"kind": "circle", "points": [[0, 0], [1, 1]]}]):
        with pytest.raises(ValueError):
            geometry.canonical(dict(include=bad))


def test_raster_codes_and_review_wins_over_mask():
    region = dict(include=[LEFT_HALF], outside="review",
                  exclude=[dict(CORNER, handling="mask"), {"kind": "rect", "points": [[0.8, 0.8], [1, 1]],
                                                            "handling": "review"},
                           {"kind": "rect", "points": [[0, 0], [0.25, 0.25]], "handling": "mask"}])
    codes = geometry.raster(region, 100, 100)
    assert codes[50, 10] == geometry.INSPECT
    assert codes[50, 60] == geometry.REVIEW      # outside the inspection area
    assert codes[78, 78] == geometry.MASK        # masked exclusion
    assert codes[90, 90] == geometry.REVIEW      # review exclusion over a masked one
    assert codes[10, 10] == geometry.MASK        # exclusion inside the inspection area
    assert not geometry.has_mask(dict(include=[LEFT_HALF]))
    assert geometry.has_mask(dict(include=[LEFT_HALF], outside="mask"))


def test_mask_paints_only_masked_pixels_on_the_upright_photo():
    source = Image.new("RGB", (60, 20), (10, 200, 10))
    exif = Image.Exif()
    exif[0x0112] = 6  # stored landscape, shown portrait 20 x 60
    out = io.BytesIO()
    source.save(out, "JPEG", quality=95, exif=exif)
    region = dict(include=[{"kind": "rect", "points": [[0, 0], [1, 0.5]]}], outside="mask")
    pixels = rgb_of(geometry.masked_bytes(out.getvalue(), region))
    assert pixels.shape == (60, 20, 3)
    assert (pixels[45:, :] == FILL).all()
    assert abs(int(pixels[10, 10, 1]) - 200) < 8
    data = png()
    assert geometry.masked_bytes(data, dict(include=[LEFT_HALF])) is data  # review only: untouched


def result(boxes, verdict="NG", threshold=0.5, width=100, height=100):
    return dict(verdict=verdict, boxes=boxes, threshold=threshold, width=width, height=height)


def box(x, y, w=10, h=10, confidence=0.9):
    return dict(cls="defect", x=x, y=y, w=w, h=h, confidence=confidence)


def test_findings_outside_the_region_go_to_review_never_to_pass():
    region = dict(include=[LEFT_HALF], exclude=[dict(CORNER, handling="review")])
    outside = geometry.apply(result([box(70, 10)]), region, revision=3)
    assert outside["verdict"] == "REVIEW" and outside["reason"] == geometry.OUTSIDE_REASON
    assert outside["inspectionRegion"]["outsideFindings"] == [0] and outside["inspectionRegion"]["revision"] == 3
    excluded = geometry.apply(result([box(80, 80)]), region)
    assert excluded["verdict"] == "REVIEW"
    inside = geometry.apply(result([box(70, 10), box(10, 10)]), region)
    assert inside["verdict"] == "NG"
    straddling = geometry.apply(result([box(45, 10)]), region)
    assert straddling["verdict"] == "NG"  # partly inside counts as inside
    weak_inside = geometry.apply(result([box(70, 10), box(10, 10, confidence=0.3)]), region)
    assert weak_inside["verdict"] == "REVIEW"  # only the outside finding fails the photo
    passing = geometry.apply(result([], verdict="OK"), region)
    assert passing["verdict"] == "OK"
    review = geometry.apply(result([box(10, 10, confidence=0.4)], verdict="REVIEW"), region)
    assert review["verdict"] == "REVIEW" and "reason" not in review
    whole = geometry.apply(result([box(70, 10)]), {})
    assert whole["verdict"] == "NG" and "inspectionRegion" not in whole
    # Anomaly regions carry no confidence and are placed on the score map's own grid.
    anomaly = geometry.apply(dict(verdict="NG", regions=[dict(x=150, y=5, w=4, h=4)], width=200, height=50,
                                  threshold=0.4), region)
    assert anomaly["verdict"] == "REVIEW"


def test_anomaly_regions_match_the_server_overlay():
    from backend.engine.patchcore_runtime import render
    scores = np.zeros((40, 60), np.float32)
    scores[5:9, 50:55] = 0.9
    scores[30:33, 2:4] = 0.7
    _, server_regions = render(scores, 0.5)
    strip = [{k: r[k] for k in ("x", "y", "w", "h", "pixels")} for r in server_regions]
    assert geometry.anomaly_regions(scores, 0.5) == strip


# ---------------------------------------------------------------- stored region and routes

def put(api, base, revision, **body):
    return api.put(base + "/inspection-region", json=dict(expectedRevision=revision, **body))


def test_region_is_versioned_needs_reasons_and_refuses_stale_edits(server):
    _, api = server
    base = "/api/v2/projects/" + create(api, "영역 분류")
    state = api.get(base + "/inspection-region").json()
    assert state["supported"] and state["canEdit"] and state["region"]["revision"] == 0
    assert state["region"]["whole"] and state["region"]["digest"] == geometry.WHOLE_PHOTO
    refused = put(api, base, 0, include=[LEFT_HALF], outside="mask")
    assert refused.status_code == 422 and refused.json()["code"] == "reason_required"
    refused = put(api, base, 0, exclude=[dict(CORNER, handling="mask")])
    assert refused.status_code == 422 and refused.json()["code"] == "reason_required"
    bad = put(api, base, 0, include=[{"kind": "polygon", "points": [[0, 0], [1, 1]]}])
    assert bad.status_code == 422
    saved = put(api, base, 0, include=[LEFT_HALF], outside="mask", outsideReason="지그와 배경",
                exclude=[dict(CORNER, handling="review", name="날짜 인쇄", reason="무시됨")], note="첫 영역")
    assert saved.status_code == 200, saved.text
    view = saved.json()
    assert view["region"]["revision"] == 1 and view["region"]["masked"] and not view["region"]["whole"]
    assert view["region"]["exclude"][0]["name"] == "날짜 인쇄"
    assert view["region"]["exclude"][0]["reason"] is None  # reasons are kept only for masked areas
    assert view["history"][0]["revision"] == 1 and view["history"][0]["note"] == "첫 영역"
    stale = put(api, base, 0, include=[])
    assert stale.status_code == 409 and stale.json()["code"] == "region_changed"
    same = put(api, base, 1, include=[LEFT_HALF], outside="mask", outsideReason="지그와 배경",
               exclude=[dict(CORNER, handling="review", name="날짜 인쇄")])
    assert same.json()["region"]["revision"] == 1  # nothing changed, no new revision
    cleared = put(api, base, 1)
    assert cleared.json()["region"]["revision"] == 2 and cleared.json()["region"]["whole"]
    assert [h["revision"] for h in cleared.json()["history"]] == [2, 1]


def test_text_reading_has_no_region(server, installed_optional_task_engines):
    _, api = server
    base = "/api/v2/projects/" + create(api, "문자", task="text_reading")
    assert api.get(base + "/inspection-region").json()["supported"] is False
    assert put(api, base, 0, include=[LEFT_HALF]).status_code == 422


def test_preview_is_what_the_model_sees(server):
    _, api = server
    pid = create(api, "영역 미리 보기")
    imported(api, pid, per_label=2)
    base = f"/api/v2/projects/{pid}"
    photo = photos(api, pid)["items"][0]
    assert put(api, base, 0, include=[LEFT_HALF], outside="mask", outsideReason="배경").status_code == 200
    url = base + f"/photos/{photo['id']}/region-preview.jpg"
    stale = api.get(url + "?revision=0")
    assert stale.status_code == 409 and stale.json()["code"] == "region_changed"
    shown = api.get(url)
    assert api.get(url + "?revision=1").content == shown.content
    assert shown.status_code == 200 and shown.headers["content-type"] == "image/jpeg"
    pixels = rgb_of(shown.content).astype(int)
    assert np.abs(pixels[:, -8:] - FILL).max() <= 6
    assert np.abs(pixels[:, :8] - FILL).max() > 20


def test_labelled_defects_may_not_be_masked(server):
    _, api = server
    pid = create(api, "영역 검출", task="detection")
    base = f"/api/v2/projects/{pid}"
    files = [("files", (f"p{i}.png", png(100, 100), "image/png")) for i in range(2)]
    assert wait(api, pid, api.post(base + "/imports", files=files).json()["id"])["state"] == "done"
    photo = photos(api, pid)["items"][0]
    api.post(base + "/labels", json={"name": "scratch"}).raise_for_status()
    saved = api.put(base + f"/photos/{photo['id']}/annotation", json=dict(
        revision=photo.get("revision", 0), reviewed=True,
        boxes=[dict(id="b1", cls="scratch", x=80, y=80, w=10, h=10)]))
    assert saved.status_code == 200, saved.text
    refused = put(api, base, 0, exclude=[dict(CORNER, handling="mask", reason="날짜 인쇄")])
    assert refused.status_code == 409 and refused.json()["code"] == "labels_in_masked_area"
    assert refused.json()["details"] == [photo["id"]]
    # Sending the same area to review keeps the label usable.
    assert put(api, base, 0, exclude=[dict(CORNER, handling="review")]).status_code == 200
    state = api.get(base + "/inspection-region").json()
    assert state["labelConflictCount"] == 0


def test_training_copy_masks_images_and_keeps_other_files(tmp_path):
    project = dict(project_dir=str(tmp_path), task="detection")
    (tmp_path / "v2").mkdir()
    source = tmp_path / "v2" / "family-inputs" / "detection-v3-x"
    (source / "images" / "train").mkdir(parents=True)
    (source / "images" / "train" / "a.jpg").write_bytes(png(40, 40))
    (source / "annotations_train.json").write_text('{"images": []}', encoding="utf-8")
    region = dict(include=[LEFT_HALF], outside="mask", outsideReason="배경", revision=1)
    state = dict(photos={}, inspectionRegion=region)
    copy = inspection_region.training_source(project, state, source)
    assert copy != source and copy.parent == source.parent
    pixels = rgb_of((copy / "images" / "train" / "a.jpg").read_bytes())
    assert (pixels[:, 30] == FILL).all() and (pixels[:, 5] == [200, 30, 30]).all()
    assert (copy / "annotations_train.json").read_text(encoding="utf-8") == '{"images": []}'
    assert inspection_region.training_source(project, state, source) == copy  # reused
    review_only = dict(state, inspectionRegion=dict(include=[LEFT_HALF]))
    assert inspection_region.training_source(project, review_only, source) == source


# ---------------------------------------------------------------- prediction hook

def finished(api, run):
    for _ in range(500):
        data = api.get(run).json()
        if data["state"] in ("completed", "aborted", "failed"):
            return data
        time.sleep(0.02)
    raise AssertionError(data)


def test_inspection_masks_the_model_input_and_sends_outside_findings_to_review(server, monkeypatch):
    _, api = server
    pid = create(api, "영역 검사")
    base = f"/api/v2/projects/{pid}"
    assert put(api, base, 0, include=[LEFT_HALF], outside="mask", outsideReason="배경").status_code == 200
    seen = []

    def model(request, project, model_id, data, name, **kwargs):
        # The shared server may still be finishing inspections for earlier projects.
        if project["id"] == pid:
            seen.append(rgb_of(data))
        x = 70 if name.startswith("out") else 10
        return dict(modelId=model_id, name=name, prediction="NG", confidence=0.99, verdict="NG",
                    boxes=[box(x, 10)], width=100, height=100, threshold=0.5)

    wait_for_model_timings()
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)
    monkeypatch.setattr(routes, "require_model_kind", lambda *args, **kwargs: {})
    monkeypatch.setattr(routes, "_predict_model", model)
    submission = api.post(base + "/models/test/inspections/upload", files=[
        ("files", ("outside.png", png(100, 100), "image/png")),
        ("files", ("inside.png", png(100, 100), "image/png"))])
    assert submission.status_code == 202, submission.text
    run = base + "/inspections/" + submission.json()["id"]
    assert finished(api, run)["state"] == "completed"
    assert len(seen) == 2 and all((p[:, 60:] == FILL).all() and (p[:, :40] == [200, 30, 30]).all() for p in seen)
    rows = {row["name"]: row for row in api.get(run + "/photos").json()["items"]}
    assert rows["outside.png"]["verdict"] == "REVIEW" and rows["outside.png"]["reason"] == geometry.OUTSIDE_REASON
    assert rows["inside.png"]["verdict"] == "NG"
    applied = api.get(run).json()["appliedRegion"]
    assert applied["revision"] == 1 and applied["masked"] and not applied["whole"]
    assert put(api, base, 1).is_success
    row = api.get(run + "/photos").json()["items"][0]
    assert row["appliedRegion"] == applied
    # The original remains visible. A separate reconstruction uses the admission rule after it changes.
    original = rgb_of(api.get(row["previewUrl"]).content)
    preview = rgb_of(api.get(row["modelInputUrl"]).content)
    assert original[50, 75, 0] > 185 and preview[50, 20, 0] > 185
    assert np.all(np.abs(preview[50, 75].astype(int) - FILL) <= 3)
    assert api.get(row["modelInputUrl"] + "&overlay=true").status_code == 422
    assert np.array_equal(original, rgb_of(api.get(row["previewUrl"]).content))


@pytest.mark.usefixtures("opened_release")
def test_run_holds_passes_when_the_model_was_not_evaluated_with_the_region(server, monkeypatch):
    from backend.tests.test_operating_model import _project
    app, api = server
    pid = create(api, "영역 보류")
    root = Path(_project(app, pid)["models_dir"]) / "test"
    write_model(root)
    base = f"/api/v2/projects/{pid}"
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)
    monkeypatch.setattr(routes, "require_model_kind", lambda *args, **kwargs: {})
    monkeypatch.setattr(routes, "_predict_model", lambda request, project, model_id, data, name, **kw: dict(
        modelId=model_id, name=name, prediction="OK", confidence=0.99, verdict="OK"))
    # The operating model "test" has stored pass evidence; only the region decides here.
    monkeypatch.setattr(inspection, "is_trial", lambda *args: False)
    monkeypatch.setattr(inspection, "crossed_designation", lambda *args: False)
    monkeypatch.setattr(inspection.designation, "stored_pass_facts", lambda *args: None)
    monkeypatch.setattr(inspection.designation, "pass_criterion",
                        lambda *args, **known: dict(rule="stored_evaluation", facts=None, minimumDefects=30, reason=None,
                                                   certification=dict(met=True, cohort="test", reason=None, notice=None)))
    # Without a criterion that can be read nothing of a model passes, whatever its region says.
    monkeypatch.setattr(inspection, "policy_view", lambda *args: dict(
        reviewThreshold=.8, normalLabel="OK", automaticPassSuspended=False, passCriterion=dict(rule="stored_evaluation")))
    evaluated = {}
    monkeypatch.setattr(inspection_region, "held", lambda project, model_id, state:
                        inspection_region.digest_of(state.get(inspection_region.KEY)) not in evaluated)

    def inspect_once():
        submission = api.post(base + "/models/test/inspections/upload",
                              files=[("files", ("good.png", png(), "image/png"))])
        assert submission.status_code == 202, submission.text
        run = base + "/inspections/" + submission.json()["id"]
        assert finished(api, run)["state"] == "completed"
        return api.get(run + "/photos").json()["items"][0]

    evaluated[geometry.WHOLE_PHOTO] = 0
    assert inspect_once()["verdict"] == "OK"
    assert put(api, base, 0, include=[LEFT_HALF]).status_code == 200
    held = inspect_once()
    assert held["verdict"] == "REVIEW" and held["reason"] == inspection_region.CHANGED_REASON
    evaluated[api.get(base + "/inspection-region").json()["region"]["digest"]] = 1
    assert inspect_once()["verdict"] == "OK"


# ---------------------------------------------------------------- training, evaluation and the hold (smoke engine)

def test_masked_training_reevaluation_and_designation_hold(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from backend.main import create_app

    app = create_app(project_dir=str(tmp_path / "projects"))
    app.state.device_preference = "cpu"
    app.state.v2_training_profile = "smoke"
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        pid = create(api, "영역 학습")
        imported(api, pid, per_label=20)
        base = f"/api/v2/projects/{pid}"
        first = put(api, base, 0, include=[{"kind": "rect", "points": [[0, 0], [0.5, 1]]}], outside="mask",
                    outsideReason="지그")
        assert first.status_code == 200
        job = api.post(base + "/training", json={})
        assert job.status_code == 202, job.text
        model = wait(api, pid, job.json()["id"])
        require_done(model)
        model_id = model["modelId"]
        folder = next((tmp_path / "projects").glob("*-" + pid))
        project = dict(json.loads((folder / "project.json").read_text(encoding="utf-8")), task="classification")
        entry = store.job_entry(project, model_id)
        manifest = model_manifests.read(project, entry["manifestDigest"])
        assert manifest["state"][inspection_region.APPLIED]["revision"] == 1
        trained = sorted((model_manifests.directory(project, entry["manifestDigest"]) / "photos").rglob("*.png"))
        assert trained and all((rgb_of(p.read_bytes())[:, 40:] == FILL).all() for p in trained)
        # Trained with exactly this region, and still no pass: an area is hidden.
        assert inspection_region.held(project, model_id, store.metadata(project)[0])

        designated = api.put(base + f"/models/{model_id}/active", json=dict(reason="영역 시험"))
        assert designated.status_code == 200, designated.text
        assert designated.json()["entry"]["inspectionRegion"]["revision"] == 1
        status = api.get(base + "/inspection-region").json()["activeModel"]
        assert status["evaluated"] and not status["passesHeld"] and status["evaluatedRevisions"] == [1]

        changed = put(api, base, 1, include=[{"kind": "rect", "points": [[0, 0], [0.6, 1]]}], outside="mask",
                      outsideReason="지그")
        assert changed.status_code == 200
        status = changed.json()["activeModel"]
        assert not status["evaluated"] and status["passesHeld"] and status["canReevaluate"]
        policy = inspection.policy_view(project, model_id, inspection.freeze_policy(project, model_id)["policyState"])
        assert policy["regionHeld"] and policy["automaticPassSuspended"] is not False

        prediction = base + f"/models/{model_id}/routing-forecast"
        held = api.get(prediction).json()
        assert held["held"] and held["regionMismatch"] == "held"
        assert not held.get("daily") and not held.get("evaluation") and not held.get("fieldBatch")

        evaluations = base + f"/models/{model_id}/evaluations"
        stale = api.post(evaluations, params={"expectedRegionRevision": 1})
        assert stale.status_code == 409 and "region_changed" in stale.text
        assert api.get(evaluations).json() == []
        assert api.get(base + "/inspection-region").json()["activeModel"]["passesHeld"]
        report = api.post(base + f"/models/{model_id}/evaluations")
        assert report.status_code == 201, report.text
        evaluation = model_manifests.read(project, report.json()["manifestDigest"])
        assert evaluation["state"][inspection_region.APPLIED]["revision"] == 2
        status = api.get(base + "/inspection-region").json()["activeModel"]
        assert status["evaluated"] and not status["passesHeld"] and status["evaluatedRevisions"] == [1, 2]
        reassessed = api.get(prediction).json()
        assert reassessed["regionMismatch"] == "evaluated"
        # Completion lifts the wait for assessment only. This smoke model has deliberately similar
        # good and bad photos. A measured miss also blocks a new written exception.
        assert reassessed["held"]
        missed = report.json()["metrics"]["missed"]
        assert status["latestEvaluation"]["missed"] == missed
        assert status["latestEvaluation"]["evaluationId"] == report.json()["id"]
        assert reassessed["regionEvaluation"]["evaluationId"] == report.json()["id"]
        missed_page = api.get(f'{evaluations}/{report.json()["id"]}/missed')
        assert missed_page.status_code == 200, missed_page.text
        assert missed_page.json()["total"] == missed
        assert [p["id"] for p in missed_page.json()["items"]] == [
            p["photoId"] for p in report.json()["metrics"]["photos"] if p["missed"]]
        # An area is hidden here: that holds every pass, whatever the reassessment found.
        assert status["approvalBlockedBy"] == reassessed["regionHold"] == inspection_region.HIDDEN_REASON
        assert inspection_region.held(project, model_id, store.metadata(project)[0])
        counts = reassessed["evaluation"]
        assert counts["photos"] == report.json()["evaluated"] > 0
        assert counts["passed"] == 0
        assert reassessed["daily"]["source"] == "example"
        restored = put(api, base, 2, include=[{"kind": "rect", "points": [[0, 0], [0.5, 1]]}], outside="mask",
                       outsideReason="지그")
        assert restored.status_code == 200
        original = api.get(prediction).json()
        assert not original.get("regionMismatch") and original["regionHold"] == inspection_region.HIDDEN_REASON
        assert not original.get("daily") and not original.get("evaluation")
        receipt = inspection.freeze_policy(project, model_id)
        assert receipt["mode"] == "inspection" and receipt["policy"]["normalLabel"] == "OK"
        history = api.get(base + "/designations").json()["items"]
        assert history[0]["inspectionRegion"]["revision"] == 1
        assert json.dumps(history)  # the designation record keeps the region stamp in its response model

        # A second editor can save while the model is scoring. Do not publish that result as the new region.
        from backend.api.v2 import training_options
        original_score = training_options._score

        def change_after_score(*args, **kwargs):
            score = original_score(*args, **kwargs)
            assert put(api, base, 3, include=[CORNER], outside="review").status_code == 200
            return score

        monkeypatch.setattr(training_options, "_score", change_after_score)
        moved = api.post(evaluations, params={"expectedRegionRevision": 3})
        assert moved.status_code == 409 and "region_changed" in moved.text
        assert [item["id"] for item in api.get(evaluations).json()] == [report.json()["id"]]
        assert api.get(base + "/inspection-region").json()["activeModel"]["passesHeld"]

        def change_role_after_score(*args, **kwargs):
            scores = original_score(*args, **kwargs)
            with store.transaction(project) as fresh:
                store.set_normal_label(fresh, "NG")
                fresh["explicit_roles"] = True
            return scores

        monkeypatch.setattr(training_options, "_score", change_role_after_score)
        moved_role = api.post(evaluations, params={"expectedRegionRevision": 4})
        assert moved_role.status_code == 409 and "normal_label_changed" in moved_role.text
        assert [item["id"] for item in api.get(evaluations).json()] == [report.json()["id"]]
        with store.transaction(project) as fresh:
            store.set_normal_label(fresh, "OK")

        from backend.api.v2 import routes
        monkeypatch.setattr(training_options, "_score", original_score)
        monkeypatch.setattr(routes, "_predict", lambda *a, **kw: dict(
            processingError="processing_failed", verdict="REVIEW", confidence=None))
        failure = api.post(evaluations, params={"expectedRegionRevision": 4})
        assert failure.status_code == 201, failure.text
        record = failure.json()
        assert record["partial"] and not record["rankingAllowed"]
        assert record["evaluated"] == record["coverage"] == 0
        assert record["excluded"] == record["originalTotal"] > 0
        assert set(record["exclusions"].values()) == {"processing_failed"}
        assert record["metrics"].get("missed") is None
        active = api.get(base + "/inspection-region").json()["activeModel"]
        assert not active["evaluated"] and active["passesHeld"]
        assert active["latestEvaluation"]["evaluated"] == 0
        assert active["approvalBlockedBy"] == "inspection_region_incomplete"


def test_package_masks_and_applies_the_same_region(daemon, tmp_path):
    """A real PatchCore package: metadata carries the region and predict.py gives the server's verdict."""
    import os
    import subprocess
    import sys
    import zipfile

    from backend.tests.test_api_v2_patchcore import upload

    if (not Path(os.environ.get("MODU_ANOMALY_PYTHON", "")).is_file()
            or not Path(os.environ.get("MODU_ANOMALY_WEIGHTS", "")).is_file()):
        pytest.skip("Isolated Anomalib interpreter and pinned ResNet weights required")
    api, _ = daemon()
    pid = create(api, "영역 묶음", "anomaly")
    base = f"/api/v2/projects/{pid}"
    files = upload(api, pid, 6)
    saved = put(api, base, 0, include=[LEFT_HALF], outside="mask", outsideReason="지그",
                exclude=[dict(CORNER, handling="review", name="인쇄")])
    assert saved.status_code == 200, saved.text
    job = api.post(base + "/training", json={"speed": "fast"})
    assert job.status_code == 202, job.text
    done = wait(api, pid, job.json()["id"], timeout=300)
    require_done(done)
    model = f"{base}/models/{done['modelId']}"
    served = api.post(model + "/predict", files={"file": files[0][1]})
    assert served.status_code == 200, served.text
    served = served.json()
    assert served["inspectionRegion"]["revision"] == 1
    package = api.get(model + "/package")
    assert package.status_code == 200, package.text[:200]
    root = tmp_path / "package"
    with zipfile.ZipFile(io.BytesIO(package.content)) as archive:
        assert "region_geometry.py" in archive.namelist()
        archive.extractall(root)
    meta = json.loads((root / "metadata.json").read_text(encoding="utf-8"))
    region = meta["inspectionRegion"]
    assert region["revision"] == 1 and region["evaluated"] and region["digest"] == served["inspectionRegion"]["digest"]
    assert "opencv-python-headless" in meta["runtimeVersions"]
    assert "region_geometry.py" in (root / "README.txt").read_text(encoding="utf-8")
    (root / "image.png").write_bytes(files[0][1][1])
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    external = json.loads(subprocess.run([sys.executable, "predict.py", "image.png"], cwd=root, env=env,
                                         check=True, capture_output=True, text=True, timeout=120).stdout)
    assert external["verdict"] == served["verdict"]
    assert external["inspectionRegion"] == served["inspectionRegion"]
    # A would-be pass carries heldVerdict, and then both name the hidden area as the reason.
    assert (external.get("reason") == "inspection_region_hidden") == ("heldVerdict" in external["inspectionRegion"])
    assert (served["reason"] == "inspection_region_hidden") == ("heldVerdict" in served["inspectionRegion"])
    # A request for an unchecked runtime must fall back to exactly the same masked CPU decision.
    fallback = json.loads(subprocess.run([sys.executable, "predict.py", "--runtime", "openvino", "image.png"],
                                         cwd=root, env=env, check=True, capture_output=True, text=True,
                                         timeout=120).stdout)
    assert fallback.pop("runtime") == "cpu"
    assert fallback.pop("runtimeFallback") in {"not_installed", "not_checked"}
    assert fallback == external


def test_field_confirmation_and_approval_belong_to_the_scored_area():
    from backend.api.v2 import designation, field_evidence

    policy = dict(missRateUpper95=None, threshold=.92, normalLabel="good")
    exempt = dict(modelId="active", enabled=True, reason="서면 승인", writtenReason="서면 승인")
    original = dict(photoLabels=[], activeModelId="active", autoPassException=exempt)
    area = dict(include=[LEFT_HALF], outside="mask", revision=1)
    changed = dict(original, inspectionRegion=area)
    renamed = dict(changed, inspectionRegion=dict(area, revision=2, outsideReason="고정 지그"))
    restored = dict(changed, inspectionRegion=inspection_region.empty(revision=3))

    def key(state):
        return field_evidence.configuration("active", policy, state)["key"]

    assert len({key(original), key(changed), key(restored)}) == 3
    assert key(changed) == key(renamed)
    # A stored exception is never read, scoped to the area or not.
    assert designation.pass_criterion(original, "active", None)["rule"] == "held"
    for key_name in ("autoPassException", "autoOkOverride"):
        stale = dict(photoLabels=[], activeModelId="active", inspectionRegion=area, **{key_name: exempt})
        assert designation.pass_criterion(stale, "active", None)["rule"] == "held"
        config = field_evidence.configuration("active", policy, stale)
        assert "managerException" not in config and not config.get("override")
    assert designation.pass_criterion(dict(changed, autoPassException=dict(
        exempt, regionDigest=geometry.digest(area))), "active", None)["rule"] == "held"
    legacy = dict(photoLabels=[], inspectionRegion=area, activeModelId="active", legacyUnverifiedPass="active",
                  goodOnlyStartingMode="pass_while_unverified")
    assert designation.pass_criterion(legacy, "active", None)["rule"] == "held"


def _reassessment(model, source, digest, total, evaluated, metrics):
    """A saved evaluation as the result reader and the region approval both read it."""
    return dict(id="region-evaluation", modelId=model, manifestDigest=digest, trainingManifestDigest=source,
                label="영역 평가", evaluatedAt=1., evaluatedBy="server", originalTotal=total, evaluated=evaluated,
                excluded=total - evaluated, exclusions={}, coverage=evaluated / total, partial=evaluated != total,
                rankingAllowed=evaluated == total, metrics=dict(metrics, modelId=model) if metrics else None)


@pytest.mark.usefixtures("defect_evidence")
def test_changed_rule_blocks_a_relaxation_until_the_new_area_is_assessed_and_a_missed_defect_blocks_it(server, monkeypatch):
    from backend.tests.test_operating_model import _project, mark_designated
    app, api = server
    pid = create(api, "영역별 합격 근거", "detection")
    base = f"/api/v2/projects/{pid}"
    project = _project(app, pid)
    model = "job_region_approval"
    with store.transaction(project) as state:
        store.add_job(state, model, "training", last_state="done")
    mark_designated(app.state.project_dir, pid, model)

    def minimum(revision, count=None):
        current = api.get(base + "/operations-status").json()
        criterion = current["passCriterion"]
        count = criterion["minimumDefects"] - 1 if count is None else count
        word = "기준 완화" if count < criterion["minimumDefects"] else None
        return api.put(base + "/pass-criterion", json=dict(
            expectedRevision=current["passCriterionRevision"], confirmation=word,
            expectedModelId=model, expectedRegionRevision=revision, reason="불량 사진 수 확인", minimumDefects=count))

    # An exception is not offered for any area.
    current = api.get(base + "/operations-status").json()
    refused = api.put(base + "/pass-criterion", json=dict(
        expectedRevision=current["passCriterionRevision"], confirmation="자동 합격 허용", expectedModelId=model,
        expectedRegionRevision=0, reason="담당자 확인", allowException=True))
    assert refused.status_code == 409 and refused.json()["code"] == "exception_unavailable"
    # The minimum never goes below 30: it is raised first, so that the changes below are relaxations.
    assert minimum(0, 100).json()["minimumDefects"] == 100
    assert minimum(0, 90).json()["minimumDefects"] == 90
    # Nothing is hidden: a hidden area gives no pass whatever its assessment says (test_region_hidden.py).
    changed = put(api, base, 0, include=[LEFT_HALF], exclude=[dict(CORNER, handling="review", name="인쇄")])
    assert changed.status_code == 200
    assert changed.json()["activeModel"]["approvalBlockedBy"] == "inspection_region_changed"
    history = api.get(base + "/designations").json()["passCriterionHistory"]
    assert minimum(0, 40).json()["code"] == "region_changed"
    assert minimum(1, 40).json()["code"] == "limitation_changed"
    assert api.get(base + "/designations").json()["passCriterionHistory"] == history
    # Tightening must remain available while waiting for a complete assessment.
    assert minimum(1, 120).json()["minimumDefects"] == 120

    target = changed.json()["region"]["digest"]
    monkeypatch.setattr(inspection_region, "_manifest_region", lambda path, digest: (target, 1))

    def reassess(evaluated, missed, reason):
        metrics = dict(missed=missed, falseRejects=2, review=1) if evaluated else None
        with store.edit_job(project, model) as entry:
            entry.setdefault("evaluations", []).append(_reassessment(model, "original", "test", 10, evaluated, metrics))
        active = api.get(base + "/inspection-region").json()["activeModel"]
        assert active["approvalBlockedBy"] == reason
        exported = inspection_region.package_record(project, model)
        assert exported["evaluated"] and exported["approvalBlockedBy"] == reason
        assert exported["latestEvaluation"] == active["latestEvaluation"]
        assert active["latestEvaluation"]["missed"] == missed
        assert active["latestEvaluation"]["evaluated"] == evaluated
        assert inspection_region.held(project, model, store.metadata(project)[0]) is bool(reason)
        assert minimum(1).status_code == (409 if reason else 200)

    reassess(0, None, "inspection_region_incomplete")
    reassess(9, 0, "inspection_region_incomplete")
    reassess(10, 1, "inspection_region_missed")
    reassess(10, 0, None)
    assert minimum(0, 40).status_code == 409
    # A wording correction does not alter the rule or restore an earlier revision's editing authority.
    assert put(api, base, 1, include=[LEFT_HALF],
               exclude=[dict(CORNER, handling="review", name="날짜 인쇄")]).is_success
    assert minimum(1, 40).status_code == 409
    assert put(api, base, 2).is_success
    assert not store.metadata(project)[0].get("autoPassException")
    # No region to ship when the original model was trained on the whole photo.
    assert inspection_region.package_record(project, model) is None
    with store.edit_job(project, model) as entry:
        entry["manifestDigest"] = "trained-masked"
        entry["evaluations"] = []
    exported = inspection_region.package_record(project, model)
    assert exported["revision"] == 3 and not exported["evaluated"]
    assert exported["latestEvaluation"] is None and exported["approvalBlockedBy"] == "inspection_region_changed"


def test_reassessment_requires_readable_scores_and_an_intact_manifest(tmp_path):
    from backend.api.v2 import training_options

    project = dict(project_dir=tmp_path, task="anomaly")
    region = dict(revision=1, include=[LEFT_HALF], outside="mask")
    state = dict(inspectionRegion=region)
    data = model_manifests.encoded(dict(state={inspection_region.APPLIED: region}))
    digest = model_manifests.digest_bytes(data)
    path = model_manifests.directory(project, digest) / "manifest.json"
    path.parent.mkdir(parents=True)
    path.write_bytes(data)
    row = dict(photoId="a", modelVerdict="REVIEW", anomalyScore=.5)
    metrics = dict(total=1, missed=0, review=1, photos=[row])
    report = dict(originalTotal=1, evaluated=1, manifestDigest=digest, metrics=metrics)
    entry = dict(evaluations=[report])

    def status(**changes):
        return inspection_region.assessment(project, state,
            dict(evaluations=[report, dict(report, metrics=dict(metrics, **changes))]))

    assert status()[1] is None
    for changes in (dict(failed=1), dict(total=0), dict(missed=False), dict(missed=-1),
                    dict(photos=[]), dict(photos=[dict(row, anomalyScore=None)]),
                    dict(photos=[dict(row, modelVerdict=None)])):
        assert status(**changes)[1] == "inspection_region_incomplete"
    assert not training_options._scorable("anomaly", dict(verdict="REVIEW", score=float("nan")))
    assert not training_options._scorable("detection", dict(verdict="REVIEW", boxes=[], truncated=True))
    assert not training_options._scorable("segmentation", dict(verdict="REVIEW", regions=[{}]))
    assert not training_options._scorable("classification", dict(prediction="good", confidence=None))
    assert training_options._scorable("detection", dict(verdict="REVIEW", boxes=[]))
    path.write_bytes(b"{}")
    assert inspection_region.assessment(project, state, entry)[1] == "inspection_region_incomplete"
    path.write_bytes(data)
    assert not inspection_region.assessment(project, state, entry)[1]
    path.unlink()
    assert inspection_region.assessment(project, state, entry)[1] == "inspection_region_incomplete"


@pytest.mark.parametrize(("task", "good", "bad"), [
    ("classification", dict(label="원판"), dict(label="흠")),
    ("anomaly", dict(label="good"), dict(label="defect")),
    ("detection", dict(boxes=[]), dict(boxes=[dict(cls="흠")])),
    ("segmentation", dict(defectPixels=0), dict(defectPixels=15)),
])
def test_region_cannot_clear_on_only_good_or_inconsistent_calls(tmp_path, task, good, bad):
    project = dict(project_dir=tmp_path, task=task)
    region = dict(revision=1, include=[LEFT_HALF], outside="mask")
    state = dict(inspectionRegion=region, normal_label="원판", normal_aliases=["원형"])
    role = dict(labels=["원판", "흠"], normal_label="원판", normal_aliases=["원형"])
    row = dict(photoId="a", modelVerdict="NG", score=.94, anomalyScore=.47, missed=False,
               prediction="흠" if task == "classification" else None)

    def write(data):
        blob = model_manifests.encoded(data)
        digest = model_manifests.digest_bytes(blob)
        path = model_manifests.directory(project, digest) / "manifest.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(blob)
        return digest

    original = write(dict(task=task, state=dict(role, photos={"a": dict(bad, split="test")})))

    def status(photo, **call):
        snapshot = dict(role, photos={"a": dict(photo, split="test")}, **{inspection_region.APPLIED: region})
        digest = write(dict(task=task, state=snapshot, options=dict(evaluationOf=original)))
        metrics = dict(total=1, missed=0, review=0, photos=[dict(row, **call)])
        report = dict(originalTotal=1, evaluated=1, manifestDigest=digest, metrics=metrics)
        history = inspection_region.history_record(project, report)
        if photo == good:
            assert history["metrics"]["missed"] is None and not history["rankingAllowed"]
            assert report["metrics"]["missed"] == 0  # the original audit record still exists
        return inspection_region.assessment(project, state, dict(manifestDigest=original, evaluations=[report]))

    assert status(bad)[1] is None
    assert status(bad)[0]["defectPhotos"] == 1
    summary, hold = status(good)
    assert summary.get("defectPhotos") is None
    assert hold == "inspection_region_incomplete" and summary["missed"] is None
    assert status(bad, photoId="other")[1] == "inspection_region_incomplete"
    assert status(bad, photoId="other")[0].get("defectPhotos") is None
    assert status(bad, modelVerdict="OK")[1] == "inspection_region_incomplete"
    if task == "classification":
        assert status(bad, modelVerdict="REVIEW", prediction="원형")[1] == "inspection_region_incomplete"
        assert status(bad, prediction=None)[1] == "inspection_region_incomplete"


def test_region_zero_for_another_normal_label_cannot_clear_approval(tmp_path, monkeypatch):
    from backend.api.v2.errors import ApiV2Error
    from backend.api.v2 import field_evidence

    project = dict(project_dir=tmp_path, models_dir=tmp_path / "models", task="classification")
    state = dict(normal_label="은색", labels=["은색", "구리색"], explicit_roles=True)
    photos = {"p": dict(label="구리색", split="test")}
    entry = dict(manifestDigest="a" * 64)
    answers = inspection_region.evaluation_answers("classification", dict(state, photos=photos),
                                                   entry["manifestDigest"])
    photo = dict(photoId="p", modelVerdict="NG", prediction="구리색", score=.96, missed=False)
    test = _reassessment("m", entry["manifestDigest"], "b" * 64, 1, 1, dict(total=1, missed=0, review=0, photos=[photo]))
    entry["evaluations"] = [test]
    monkeypatch.setattr(store, "job_entry", lambda *_: entry)
    monkeypatch.setattr(store, "metadata", lambda *_: (state, {}))
    monkeypatch.setattr(field_evidence, "check_release", lambda *_: None)
    monkeypatch.setattr(inspection_region, "_manifest_region", lambda path, digest:
                        (geometry.WHOLE_PHOTO, 0, answers if digest == test["manifestDigest"] else None))
    assert inspection_region.assessment(project, state, entry)[1] is None
    renamed = dict(state, normal_label="은빛", normal_aliases=["은색"], labels=["은빛", "구리색"])
    assert inspection_region.assessment(project, renamed, entry)[1] is None
    answers = answers._replace(normal_revision=3)
    assert inspection_region.assessment(project, dict(state, normalRevision=3), entry)[1] is None
    assert inspection_region.assessment(project, dict(state, normalRevision=5), entry)[1] == "inspection_region_normal_changed"
    answers = answers._replace(normal_revision=None)
    state.update(normal_label="구리색")
    context = inspection_region.pass_context(project, "m", state)
    assert context["regionHold"] == "inspection_region_normal_changed"
    assert context["regionEvaluation"] is None
    assert inspection_region.held(project, "m", state)
    exported = inspection_region.package_record(project, "m")
    assert not exported["evaluated"] and exported["latestEvaluation"] is None
    assert exported["approvalBlockedBy"] == context["regionHold"]
    assert test["metrics"]["missed"] == 0  # History retains the count for its own normal class.
    from backend.engine import getitune_runtime

    monkeypatch.setattr(getitune_runtime, "classifier", lambda *_: None)
    with pytest.raises(ApiV2Error) as error:
        inspection_region.check_approval(project, "m", state, 0)
    assert (error.value.status, error.value.code) == (409, "limitation_changed")


def test_same_region_reevaluation_miss_keeps_approval_and_export_on_hold(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from backend.api.v2 import field_evidence
    from backend.api.v2.errors import ApiV2Error
    from backend.engine import getitune_runtime

    project = dict(project_dir=tmp_path, models_dir=tmp_path / "models", task="classification")
    state = dict(normal_label="양품", normal_aliases=[], labels=["양품", "불량"])
    runtime = SimpleNamespace(metadata=dict(classes=state["labels"], passGate=dict(normalClass="양품")))
    monkeypatch.setattr(getitune_runtime, "classifier", lambda *_: runtime)
    entry = dict(manifestDigest="a" * 64)
    photos = {"p": dict(label="불량", split="test")}
    answers = inspection_region.evaluation_answers("classification", dict(state, photos=photos),
                                                   entry["manifestDigest"])
    call = dict(photoId="p", modelVerdict="OK", verdict="REVIEW", prediction="양품", score=.94, missed=True)
    item = _reassessment("m", entry["manifestDigest"], "b" * 64, 1, 1, dict(total=1, missed=1, review=1, photos=[call]))
    entry["evaluations"] = [item]
    monkeypatch.setattr(store, "job_entry", lambda *_: entry)
    monkeypatch.setattr(store, "metadata", lambda *_: (state, {}))
    monkeypatch.setattr(field_evidence, "check_release", lambda *_: None)
    monkeypatch.setattr(inspection_region, "_manifest_region", lambda path, digest:
                        (geometry.WHOLE_PHOTO, 0, answers if digest == item["manifestDigest"] else None))
    context = inspection_region.pass_context(project, "m", state)
    assert context.get("regionHold") == "inspection_region_missed"
    assert inspection_region.held(project, "m", state)
    with pytest.raises(ApiV2Error, match="검사 영역") as error:
        inspection_region.check_approval(project, "m", state, 0)
    assert (error.value.status, error.value.code) == (409, "limitation_changed")
    exported = inspection_region.package_record(project, "m")
    assert exported["revision"] == 0
    assert exported["approvalBlockedBy"] == "inspection_region_missed"
    assert exported["latestEvaluation"]["missed"] == 1
    # The authorization changes solely because the latest evaluation reveals a miss.
    entry["evaluations"] = []
    inspection_region.check_approval(project, "m", state, 0)
