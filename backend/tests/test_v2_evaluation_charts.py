"""Score distribution and threshold preview (GET .../models/{id}/evaluation-charts).

Models are seeded as saved files only (no engine): the classifier's validation scores, the detector's saved
evaluation, and the training recipe's validation rows. Counts must equal verdict.py at every threshold.
"""
import hashlib
import json
import os
import random
from pathlib import Path

import pytest

from backend.tests.model_fixture import write_model
from backend.api.routes_project import _load_project_unfenced
from backend.api.v2 import routes, store, verdict
from backend.tests.stored_answers import classified, lost_box
from backend.tests.evaluation_record import with_measured_files
from backend.tests.test_api_v2 import create, no_server_paths, server  # noqa: F401

# The counts of a pass by the model alone, which this release does not open; without them: test_release_lock_answers.py.
pytestmark = pytest.mark.usefixtures("opened_release")

MODEL = "job_charts_fixture"
PIDS = [f"p_{i:032x}" for i in range(1, 400)]
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "threshold_preview.json"


@pytest.fixture
def seeded(server, monkeypatch):
    app, api = server
    original = routes._model

    def lookup(request, project, model_id, *, kind=None, require_files=True):
        if model_id == MODEL:
            return routes.require_model_kind(project, model_id, kind=kind)
        return original(request, project, model_id, kind=kind, require_files=require_files)

    monkeypatch.setattr(routes, "_model", lookup)

    def project_of(project_id):
        folder, = Path(app.state.project_dir).glob(f"*-{project_id}")
        return _load_project_unfenced(folder)

    return app, api, project_of


CLASSIFICATION_ROWS = [  # truth, prediction, confidence
    ("OK", "OK", .95), ("OK", "OK", .70), ("OK", "OK", .55), ("OK", "NG", .80),
    ("NG", "OK", .72), ("NG", "NG", .90), ("NG", "NG", .50),
]


def seed_classifier(project, meta, scores=CLASSIFICATION_ROWS):
    root = Path(project["models_dir"]) / MODEL
    write_model(root, **meta)
    data = json.dumps([list(r) for r in scores]).encode()
    (root / "validation_scores.json").write_bytes(data)
    # These figures were measured on upright photos, as training writes them now.
    (root / "validation-scores-upright.json").write_text(json.dumps({"sha256": hashlib.sha256(data).hexdigest()}))
    source = store.photos_dir(project)
    files = [str(source / f"{truth}/photo-{i}.png") for i, (truth, _, _) in enumerate(scores)]
    rows = [[path, truth, "val"] for path, (truth, _, _) in zip(files, scores)]
    (root / "getitune-input.json").write_text(json.dumps({"rows": [["train.png", "OK", "train"], *rows]}))
    prediction_rows = [dict(photoId=PIDS[i], name=f"photo-{i}.png", truth=t, prediction=p, confidence=c)
                       for i, (t, p, c) in enumerate(CLASSIFICATION_ROWS)]
    with store.transaction(project) as state:
        state.update(normal_label="OK", labels=["NG", "OK"])
        store.add_job(state, MODEL, "training", last_state="done", frozenSource=str(source),
                      photos={f"{truth}/photo-{i}.png": PIDS[i] for i, (truth, _, _) in enumerate(scores)},
                      evaluation=dict(split="test", readUpright=True, predictionRows=prediction_rows,
                                      mistakes=[row for row in prediction_rows if row["truth"] != row["prediction"]],
                                      confusion=dict(labels=["NG", "OK"], cells=[[2, 1], [1, 3]])))
    with_measured_files(project, MODEL)


def without_a_good_label(project):
    """A project from before the good label was recorded: the names that the product knows as good count, and the server chooses the
    pass line of a model without a record of its own. With a good label such a model passes nothing (R373)."""
    with store.transaction(project) as state:
        for key in ("normal_label", "explicit_roles", "variant"):
            state.pop(key, None)


def charts(api, project_id):
    response = api.get(f"/api/v2/projects/{project_id}/models/{MODEL}/evaluation-charts")
    assert response.status_code == 200, response.text
    return response.json()


def point(preview, threshold):
    return next(p for p in preview["sweep"] if p["threshold"] == threshold)


def test_classification_pre_hold_counts_are_shared_across_surfaces(seeded):
    """Two defects called good, one over the saved cutoff, none passed after the hold."""
    from backend.tests.test_api_v2_reports import files
    _, api, project_of = seeded
    pid = create(api, "합격 기준과 오분류", "classification")
    project = project_of(pid)
    validation = [("OK", "OK", .99), ("NG", "OK", .53), ("NG", "OK", .92), ("NG", "NG", .85)]
    test = [("OK", "OK", .88), ("NG", "OK", .53), ("NG", "OK", .94), ("NG", "NG", .9)]
    seed_classifier(project, {"classes": ["NG", "OK"], "passGate": {"cutoff": .8739, "normalClass": "OK"}}, validation)
    with store.transaction(project) as state:
        entry = state["jobs"][MODEL]
        entry["splitCounts"] = dict(train=12, val=4, test=4)
        entry["evaluation"] = dict(classified(["NG", "OK"], [[1, 2], [0, 1]]), usedForSelection=False, readUpright=True,
                                    predictionRows=[dict(photoId=PIDS[10+i], name=f"test-{i}.png", truth=t,
                                                         prediction=p, confidence=c) for i, (t, p, c) in enumerate(test)])
        entry["frozenResults"] = dict(modelId=MODEL, split="test", total=4, correct=2,
                                      confusion=entry["evaluation"]["confusion"], mistakes=entry["evaluation"]["mistakes"],
                                      validationPolicy=dict(counts=dict(missed=0)))
        store.add_job(state, "search", "search", last_state="done",
                      candidates=[dict(jobId=MODEL, validation=dict(total=4, wrong=2, missed=2))])
    base = f"/api/v2/projects/{pid}"
    path = base + f"/models/{MODEL}"

    def check(expected_val, expected_test):
        result = api.get(path + "/results").json()
        val = result["validationPolicy"]["counts"]["missed"]
        held_out = result["evaluationFacts"]["missed"]
        assert (val, held_out) == (expected_val, expected_test)
        assert result["evaluationFacts"]["misclassifiedDefects"] == 2
        assert result["validationPolicy"]["reviewAllNormal"] is True
        assert result["validationPolicy"]["heldCounts"]["missed"] == 0
        listing = api.get(base + "/models").json()["items"][0]["metrics"]
        assert listing["val"]["missed"] == val and listing["val"]["wrong"] == 2
        assert listing["test"]["missed"] == held_out and listing["test"]["wrong"] == 2
        assert listing["val"]["misclassifiedDefects"] == listing["test"]["misclassifiedDefects"] == 2
        preview = charts(api, pid)["preview"]
        current = point(preview, preview["currentThreshold"])
        assert current["opened"]["missed"] == val
        assert current["test"]["missed"] == held_out
        assert point(preview, .93)["opened"]["missed"] == 0
        assert point(preview, .93)["test"]["missed"] == 1
        dialog = api.get(path + "/designation-preview").json()
        assert dialog["candidateTraining"]["validationMissed"] == val
        assert dialog["candidateTest"]["missed"] == dialog["candidate"]["missed"] == held_out
        assert dialog["reasonRequired"] and dialog["passCriterion"]["rule"] == "held"
        assert dialog["passCriterion"]["facts"]["missed"] == held_out
        assert dialog["passCriterion"]["facts"]["misclassifiedDefects"] == 2
        # Read the report tables rendered for screen, print and workbook.
        html, _, sheets = files(api, api.post(path + "/reports"), expected_missed=held_out, expected_class_errors=2)
        raw = 'kpi t-fail"><p class="k-label">불량을 양품으로 오분류</p><p class="k-value">2장'
        assert html.index(raw) < html.index('k-label">놓친 불량')
        assert sheets.index("불량을 양품으로 오분류") < sheets.index("놓친 불량")
        if not held_out:
            assert 'kpi t-review"><p class="k-label">놓친 불량' in html
            for report in (html, sheets):
                assert "오분류한 불량을 모두 재검으로 보냅니다." in report
        assert f'k-label">놓친 불량</p><p class="k-value">{held_out}장' in html
        assert f"검증에서 놓친 불량 {val}장" in html and f"검증에서 놓친 불량 {val}장" in sheets
        for report in (html, sheets):
            assert f"불량을 양품으로 오분류 2장 · 검증에서 놓친 불량 {val}장" in report
        return result

    check(1, 1)
    for threshold, expected in ((.93, 1), (.95, 0)):
        etag = api.get(base).headers["etag"]
        api.patch(base, json={"reviewThreshold": threshold}, headers={"If-Match": etag}).raise_for_status()
        check(0, expected)
    assert api.put(path + "/active", json={}).status_code == 422
    api.put(path + "/active", json={"reason": "오분류 사진을 계속 확인합니다."}).raise_for_status()
    history = api.get(base + "/designations").json()["items"][0]
    assert history["validation"]["missed"] == history["training"]["validationMissed"] == 0
    assert history["training"]["validationMisclassifiedDefects"] == 2
    assert history["passCriterion"]["rule"] == "held"


def test_classification_preview_matches_the_server_rule_at_every_threshold(seeded):
    app, api, project_of = seeded
    project_id = create(api, "분포", "classification")
    seed_classifier(project_of(project_id), {"classes": ["NG", "OK"]})
    without_a_good_label(project_of(project_id))
    body = charts(api, project_id)
    no_server_paths(body, app)
    preview = body["preview"]
    # One defect passes at the default 0.6 with confidence 0.72, so the server cutoff sits just above it.
    assert (preview["task"], preview["stricter"], preview["source"]) == ("classification", "higher", "server")
    assert preview["currentThreshold"] == pytest.approx(.7201)
    assert preview["adjustable"] is True and preview["fixedReason"] is None
    assert preview["automaticPassHeld"] is True
    assert preview["zeroMissThreshold"] == pytest.approx(.7201)
    for p in preview["sweep"]:
        t = p["threshold"]
        defect = .6 if t == preview["currentThreshold"] else t
        for key, held in (("opened", False), ("held", True)):
            expected = verdict.validation_counts(CLASSIFICATION_ROWS, {"OK"}, t, defect, held)
            assert p[key] == {k: expected[k] for k in p[key]}, (t, key)
    assert point(preview, .6)["opened"]["missed"] == 1
    assert point(preview, preview["currentThreshold"])["opened"]["missed"] == 0
    # Raising the threshold never adds a missed defect.
    missed = [p["opened"]["missed"] for p in preview["sweep"]]
    assert missed == sorted(missed, reverse=True)
    rows = preview["photos"]
    assert [r["photoId"] for r in rows] == PIDS[:7]
    assert [(r["truth"], r["predicted"], r["score"], r["defective"]) for r in rows] == [
        (t, p, c, t != "OK") for t, p, c in CLASSIFICATION_ROWS]
    assert body["photos"][PIDS[0]] == dict(
        name="photo-0.png", thumbnailUrl=f"/api/v2/projects/{project_id}/photos/{PIDS[0]}/thumbnail",
        previewUrl=f"/api/v2/projects/{project_id}/photos/{PIDS[0]}/preview")


@pytest.mark.parametrize("moved", ["the list", "the list and the folder"])
def test_the_preview_keeps_its_photos_after_a_move_of_the_server(seeded, moved):
    """The lists name the place of another server; behind the data folder the path is the same (``training_files``)."""
    _, api, project_of = seeded
    project_id = create(api, "옮긴 서버", "classification")
    project = project_of(project_id)
    seed_classifier(project, {"classes": ["NG", "OK"]})
    before = charts(api, project_id)["preview"]["photos"]
    assert [row["photoId"] for row in before] == PIDS[:7]
    here, there = str(store.v2_dir(project)), "/srv/earlier/projects/part/v2"
    file = Path(project["models_dir"]) / MODEL / "getitune-input.json"
    file.write_text(file.read_text().replace(json.dumps(here)[1:-1], there))
    assert there in file.read_text()
    if moved == "the list and the folder":
        with store.edit_job(project, MODEL) as entry:
            entry["frozenSource"] = entry["frozenSource"].replace(here, there)
    assert charts(api, project_id)["preview"]["photos"] == before


@pytest.mark.parametrize("problem", ["selection", "missing", "duplicate", "invalid", "partial", "matrix"])
def test_threshold_preview_never_invents_a_test_result(seeded, problem):
    _, api, project_of = seeded
    pid = create(api, "시험 근거 확인", "classification")
    project = project_of(pid)
    seed_classifier(project, {"classes": ["NG", "OK"]})
    with store.edit_job(project, MODEL) as entry:
        evaluation = entry["evaluation"]
        rows = evaluation["predictionRows"]
        if problem == "selection":
            evaluation["usedForSelection"] = True
        elif problem == "missing":
            evaluation.pop("predictionRows")
        elif problem == "duplicate":
            rows[1]["photoId"] = rows[0]["photoId"]
        elif problem == "invalid":
            rows[0]["confidence"] = None
        elif problem == "partial":
            entry["splitCounts"] = {"test": len(rows) + 1}
        else:
            evaluation["confusion"]["cells"][0][0] += 1
    preview = charts(api, pid)["preview"]
    assert all(p["test"] is None for p in preview["sweep"])
    assert point(preview, .6)["opened"]["missed"] == 1


def test_confusion_cells_list_their_photos_and_refuse_a_mismatch(seeded):
    _, api, project_of = seeded
    project_id = create(api, "행렬", "classification")
    project = project_of(project_id)
    seed_classifier(project, {"classes": ["NG", "OK"]})
    confusion = charts(api, project_id)["confusion"]
    assert confusion["split"] == "test" and confusion["labels"] == ["NG", "OK"]
    assert confusion["cells"][1][0] == {"count": 1, "photoIds": [PIDS[3]]}
    assert confusion["cells"][0][1] == {"count": 1, "photoIds": [PIDS[4]]}
    assert confusion["cells"][1][1]["photoIds"] == PIDS[:3]
    with store.edit_job(project, MODEL) as entry:
        entry["evaluation"]["confusion"]["cells"] = [[3, 0], [1, 3]]
    assert charts(api, project_id)["confusion"] is None


def test_training_cutoff_can_only_be_made_stricter(seeded):
    _, api, project_of = seeded
    project_id = create(api, "학습 기준", "classification")
    seed_classifier(project_of(project_id), {"classes": ["NG", "OK"],
                                             "passGate": {"cutoff": .91, "normalClass": "OK"}})
    preview = charts(api, project_id)["preview"]
    assert (preview["source"], preview["adjustable"], preview["fixedReason"]) == ("training", True, None)
    assert preview["currentThreshold"] == pytest.approx(.91)
    assert preview["defectThreshold"] == pytest.approx(.6)
    expected = verdict.validation_counts(CLASSIFICATION_ROWS, {"OK"}, .5, .6, False)
    assert point(preview, .5)["opened"]["missed"] == expected["missed"] == 1
    # Looser than the training cutoff is refused; stricter is saved and becomes the project's cutoff.
    etag = api.get(f"/api/v2/projects/{project_id}").headers["etag"]
    looser = api.patch(f"/api/v2/projects/{project_id}", json={"reviewThreshold": .8}, headers={"If-Match": etag})
    assert (looser.status_code, looser.json()["code"]) == (422, "looser_than_training")
    saved = api.patch(f"/api/v2/projects/{project_id}", json={"reviewThreshold": .95}, headers={"If-Match": etag})
    assert saved.status_code == 200
    preview = charts(api, project_id)["preview"]
    assert (preview["source"], preview["adjustable"]) == ("project", True)
    assert preview["currentThreshold"] == pytest.approx(.95)
    # What a reset would leave in force: the results page and the project give the same value (AD-13).
    project = api.get(f"/api/v2/projects/{project_id}").json()
    assert (project["reviewThreshold"], project["defaultReviewThreshold"]) == (
        preview["currentThreshold"], preview["selectedThreshold"])
    assert preview["selectedThreshold"] == pytest.approx(.91)
    assert preview["currentDefectThreshold"] == pytest.approx(.6)


def test_preview_tracks_day_one_cutoffs_reject_holds_and_region_changes(seeded):
    _, api, project_of = seeded
    pid = create(api, "첫날 기준과 점수 분포", "classification")
    project = project_of(pid)
    seed_classifier(project, {"classes": ["NG", "OK"], "passGate": {"cutoff": .91, "normalClass": "OK"}})
    with store.transaction(project) as state:
        state["calibrations"] = {MODEL: dict(passCutoff=.94, rejectCutoff=.88, automaticReject=True)}
    preview = charts(api, pid)["preview"]
    assert preview["source"] == "calibration" and preview["currentThreshold"] == .94
    assert preview["defectThreshold"] == preview["currentDefectThreshold"] == .88
    assert not preview.get("previousRegion") and not preview.get("automaticRejectHeld")
    for step in preview["sweep"]:
        for name, held in (("opened", False), ("held", True)):
            expected = verdict.validation_counts(CLASSIFICATION_ROWS, {"OK"}, step["threshold"], .88, held)
            assert step[name] == {k: expected[k] for k in step[name]}

    with store.transaction(project) as state:
        state["calibrations"][MODEL]["automaticReject"] = False
        state["inspectionRegion"] = dict(revision=1, include=[], outside="review", exclude=[
            dict(kind="rect", points=[[.6, .6], [1, 1]], handling="mask", reason="고정물")])
    preview = charts(api, pid)["preview"]
    assert preview["previousRegion"] and preview["automaticRejectHeld"]
    for step in preview["sweep"]:
        assert step["held"]["review"] == len(CLASSIFICATION_ROWS)
        for counts in (step["opened"], step["held"]):
            assert counts["rejected"] == 0
            assert counts["reviewDefect"] == counts["defects"] - counts["missed"]
            assert counts["review"] == counts["reviewDefect"] + counts["reviewGood"]


def test_routing_forecast_answers_for_a_saved_classifier(seeded, monkeypatch):
    _, api, project_of = seeded
    project_id = create(api, "재검 예상", "classification")
    project = project_of(project_id)
    seed_classifier(project, {"classes": ["NG", "OK"], "passGate": {"cutoff": .91, "normalClass": "OK"}})
    unknown = api.get(f"/api/v2/projects/{project_id}/models/{MODEL}/routing-forecast").json()
    # Without a manifest the report does not know the serving policy, and neither does the forecast.
    assert unknown["evaluation"] is None and unknown["daily"] is None and unknown["stored"] is not None
    # A digest alone is insufficient. With no traceable inputs the corrective action is withheld.
    from backend.api.v2 import model_manifests
    verified = model_manifests.model_state

    def with_manifest(project, model_id):
        state = verified(project, model_id)
        state["jobs"][model_id] = dict(state["jobs"][model_id], manifestDigest="sha256:" + "0" * 64)
        return state

    with monkeypatch.context() as patch:
        patch.setattr(model_manifests, "model_state", with_manifest)
        held = api.get(f"/api/v2/projects/{project_id}/models/{MODEL}/routing-forecast").json()
        assert held["held"] and held["holdReason"] == "unverifiable_inputs"
        assert held["fastest"] == []

    # Freeze the actual source files before checking the forecast for a verifiable training run.
    from backend.tests.test_api_v2 import png
    with store.transaction(project) as state:
        state["labels"] = ["NG", "OK"]
        for i, (truth, _, _) in enumerate(CLASSIFICATION_ROWS):
            name = f"photo-{i}.png"
            data = png(dot=i)
            photo = dict(file=name, name=name, label=truth, added_at=i + 1, split="test",
                         sha256=model_manifests.digest_bytes(data))
            path = store.photo_path(project, photo)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            state["photos"][PIDS[i]] = photo
        state["jobs"][MODEL]["manifestDigest"] = model_manifests.freeze(project, state, {})
    response = api.get(f"/api/v2/projects/{project_id}/models/{MODEL}/routing-forecast")
    assert response.status_code == 200, response.text
    body = response.json()
    counts = body["evaluation"]
    assert body["held"] is True and counts["passed"] == 0
    assert counts["photos"] == counts["passed"] + counts["rejected"] + counts["review"]
    assert body["daily"]["source"] == "example" and body["daily"]["photos"] == 1000
    assert body["daily"]["toPerson"] == round(1000 * counts["personShare"])
    assert body["stored"]["met"] is False and "add_defects_and_retrain" in body["fastest"]

    # The same operating shift covers two local dates and one UTC date.
    from datetime import datetime, timedelta, timezone
    from backend.api.v2 import decision_records
    shift = (datetime.now(timezone.utc) - timedelta(days=2)).replace(hour=15, minute=0, second=0, microsecond=0)
    with decision_records.connection(store.v2_dir(project)) as db:
        for i in range(4):
            moment = (shift + timedelta(minutes=i - 2)).isoformat()
            decision_records.save(db, dict(decisionId=f"line-{i}", source="api", time=moment, verdict="합격",
                                           modelId=MODEL, modelVerdict="OK", name=f"part-{i}.png"))
    for server_zone, days, photos in (("Asia/Seoul", 2, 2), ("UTC", 1, 4)):
        monkeypatch.setenv("TZ", server_zone)
        for browser_zone in ("UTC", "Asia/Seoul"):
            response = api.get(f"/api/v2/projects/{project_id}/models/{MODEL}/routing-forecast",
                               headers={"X-Modu-Timezone": browser_zone})
            assert response.status_code == 200, response.text
            daily = response.json()["daily"]
            assert (daily["source"], daily["days"], daily["photos"]) == ("recent", days, photos)


def test_model_without_a_training_cutoff_is_shown_but_not_adjustable(seeded):
    _, api, project_of = seeded
    project_id = create(api, "학습 기준 없음", "classification")
    seed_classifier(project_of(project_id), {"classes": ["NG", "OK"],
                                             "passGate": {"cutoff": None, "normalClass": "OK",
                                                          "reason": "no_training_pass_cutoff"}})
    preview = charts(api, project_id)["preview"]
    assert (preview["adjustable"], preview["fixedReason"]) == (False, "training_cutoff")


def test_missing_normal_label_and_scores_are_named(seeded):
    _, api, project_of = seeded
    project_id = create(api, "종류", "classification")
    project = project_of(project_id)
    seed_classifier(project, {"classes": ["NG", "OK"]})
    meta = Path(project["models_dir"]) / MODEL / "model_meta.json"
    # Sorting by kind: no class is normal by name and the project names none.
    write_model(meta.parent, classes=["볼트", "너트"])
    with store.transaction(project) as state:
        state["normal_label"] = None
    body = charts(api, project_id)
    assert body["preview"] is None and body["previewUnavailable"] == "no_normal_label"
    assert body["confusion"] is not None
    write_model(meta.parent)
    with store.transaction(project) as state:
        state["normal_label"] = "OK"
    (Path(project["models_dir"]) / MODEL / "validation_scores.json").unlink()
    assert charts(api, project_id)["previewUnavailable"] == "no_validation_scores"


def test_saving_goes_through_project_settings_with_its_revision(seeded):
    _, api, project_of = seeded
    project_id = create(api, "저장", "classification")
    seed_classifier(project_of(project_id), {"classes": ["NG", "OK"]})
    etag = api.get(f"/api/v2/projects/{project_id}").headers["etag"]
    stale = api.patch(f"/api/v2/projects/{project_id}", json={"reviewThreshold": .8}, headers={"If-Match": '"old"'})
    assert (stale.status_code, stale.json()["code"]) == (409, "policy_changed")
    saved = api.patch(f"/api/v2/projects/{project_id}", json={"reviewThreshold": .8}, headers={"If-Match": etag})
    assert saved.status_code == 200, saved.text
    preview = charts(api, project_id)["preview"]
    assert (preview["source"], preview["currentThreshold"], preview["currentDefectThreshold"]) == ("project", .8, .8)
    assert point(preview, .8)["opened"]["missed"] == 0


DETECTION_SCORES = [[True, .80, None], [True, .37, None], [False, .45, None], [False, None, None]]


def seed_detector(project, scores=DETECTION_SCORES):
    """A detector whose stored evaluation tells the same in its scores, its counts and its rows. One defect was not found."""
    defects = sum(defective for defective, _, _ in scores)
    root = Path(project["models_dir"]) / MODEL
    root.mkdir(parents=True)
    write_model(root, "detection")
    box = [1, 1, 5, 5, 0]
    rows = [[f"/x/{i}.png", [box] if defective else [], "val", PIDS[i], f"plate-{i}.png"]
            for i, (defective, _, _) in enumerate(scores)]
    (root / "getitune-input.json").write_text(json.dumps({"rows": [["/x/t.png", [box], "train", PIDS[7], "t.png"], *rows]}))
    (root / "detection_evaluation.json").write_text(json.dumps(dict(
        split="val", usedForSelection=True, perClass={"scratch": dict(found=defects - 1, missed=1, false=0)},
        mistakes=[lost_box(next(row[3] for row in rows if row[1]))],
        boxLimit=100, truncatedPhotos=0, countsComplete=True, defectivePhotos=defects, validationScores=scores,
        photosWithMatchedDefect=defects - 1, totalPhotos=len(scores), inclusiveCutoff=True, confidenceThreshold=.5, defaultThreshold=.5,
        iouThreshold=.5, evaluatedAt="2026-12-12T00:00:00+00:00")))
    with store.transaction(project) as state:
        store.add_job(state, MODEL, "training", last_state="done")


@pytest.mark.parametrize("overflow", [.3, .5])
def test_partial_detector_cannot_claim_zero_misses_even_if_all_locations_match(seeded, overflow):
    from backend.api.v2 import designation, localization_gate, training_options

    _, api, project_of = seeded
    project = project_of(create(api, "검출 한도", "detection"))
    scores = [[True, .9, overflow]] + [[True, .9, None]] * 29
    seed_detector(project, scores)
    root = Path(project["models_dir"]) / MODEL
    evaluation = json.loads((root / "detection_evaluation.json").read_text())
    evaluation.update(defectivePhotos=30, photosWithMatchedDefect=30, totalPhotos=30,
                      perClass={"scratch": dict(found=30, missed=0, false=0)})
    result = routes._detection_results(project, MODEL, store.read_state(project), evaluation)
    assert result["countsComplete"] is False and result["truncatedPhotos"] == 1
    assert result["passEvidence"]["allowAutomaticPass"] is False
    assert result["passEvidence"]["falsePasses"] is None
    assert result["validationPolicy"]["passEvidence"]["zeroMissUpper95AtFixedThreshold"] is None
    assert "박스 수" in result["qualityWarnings"][0]["message"]
    assert localization_gate.detection_counts(evaluation) == {}
    assert localization_gate.validation_recall("detection", result, evaluation["perClass"]) is None
    assert designation.summarize(project, {}, result) is None
    before = dict(total=30, missed=0, missedLocations=0, falseRejects=0)
    metric = training_options.detector_history({"frozenResults": result}, root, before)
    assert metric == dict(total=30, missed=None, missedLocations=None, falseRejects=None, failed=1)
    assert before["missed"] == 0

    evaluation['validationScores'][0][2] = .299
    full = routes._detection_results(project, MODEL, store.read_state(project), evaluation)
    assert full["countsComplete"] is True and full["truncatedPhotos"] == 0
    assert localization_gate.detection_counts(evaluation) == evaluation["perClass"]
    facts = designation.summarize(project, {}, full)
    assert facts["missed"] == facts["missedLocations"] == 0 and facts["overcalls"] is None
    assert training_options.detector_history({"frozenResults": full}, root, before)["falseRejects"] is None
    assert training_options.detector_history({"frozenResults": full}, root, dict(before, failed=2))["missed"] is None


def test_detection_preview_is_stricter_downwards(seeded):
    app, api, project_of = seeded
    project_id = create(api, "검출", "detection")
    seed_detector(project_of(project_id))
    body = charts(api, project_id)
    no_server_paths(body, app)
    preview = body["preview"]
    assert (preview["task"], preview["stricter"], preview["source"], preview["adjustable"]) == (
        "detection", "lower", "server", True)
    assert preview["currentThreshold"] == .5 and body["confusion"] is None
    rows = [tuple(r) for r in DETECTION_SCORES]
    for p in preview["sweep"]:
        for key, held in (("opened", False), ("held", True)):
            expected = verdict.detection_validation_policy(rows, p["threshold"], suspend=held)["counts"]
            assert p[key] == {k: expected[k] for k in p[key]}
    at_current = point(preview, .5)
    assert (at_current["opened"]["missed"], at_current["opened"]["review"], at_current["held"]["review"]) == (0, 2, 3)
    assert point(preview, .7)["opened"]["missed"] == 1
    assert preview["zeroMissThreshold"] == .57
    assert [r["photoId"] for r in preview["photos"]] == PIDS[:4]
    assert preview["photos"][3]["score"] is None and preview["photos"][0]["defective"] is True
    assert body["photos"][PIDS[1]]["name"] == "plate-1.png"
    # With a stored threshold of its own the project says the same default. Its evaluation at that threshold was kept.
    folder = Path(project_of(project_id)["models_dir"]) / MODEL
    kept = json.loads((folder / "detection_evaluation.json").read_text(encoding="utf-8"))
    (folder / "detection_evaluation_override.json").write_text(
        json.dumps(dict(kept, confidenceThreshold=.7, inclusiveCutoff=True)), encoding="utf-8")
    with store.transaction(project_of(project_id)) as state:
        state["review_threshold"] = .7
    project = api.get(f"/api/v2/projects/{project_id}").json()
    assert (project["reviewThreshold"], project["defaultReviewThreshold"]) == (.7, preview["selectedThreshold"])


def test_other_tasks_are_refused(seeded):
    _, api, _ = seeded
    project_id = create(api, "분할", "segmentation")
    response = api.get(f"/api/v2/projects/{project_id}/models/{MODEL}/evaluation-charts")
    assert (response.status_code, response.json()["code"]) == (422, "unsupported_task")


def fixture_cases():
    """Many ties on the 0.01 grid, missing scores and box-limit overflow, so the web rule meets every edge."""
    rng = random.Random(20261212)
    grid = lambda: round(rng.random(), 2)  # noqa: E731
    classification = []
    for _ in range(150):
        truth = rng.choice(["OK", "OK", "NG"])
        predicted = truth if rng.random() < .75 else ("NG" if truth == "OK" else "OK")
        classification.append((truth, predicted, grid() if rng.random() < .8 else round(rng.random(), 4)))
    detection = []
    for _ in range(150):
        score = None if rng.random() < .15 else grid() if rng.random() < .8 else round(rng.random(), 4)
        overflow = grid() if rng.random() < .05 else None
        detection.append([rng.random() < .4, score, overflow])
    return classification, detection


def test_web_fixture_is_the_servers_answer(seeded):
    """web/src/domain/thresholdPreview.test.ts replays fixtures/threshold_preview.json.

    The fixture must stay the server's own output.
    Regenerate with MV_WRITE_PREVIEW_FIXTURE=1 after changing the counting rule."""
    _, api, project_of = seeded
    classification, detection = fixture_cases()
    previews = {}
    for name, task, seed in (
        ("classificationProject", "classification", lambda p: seed_classifier(p, {"classes": ["NG", "OK"]}, classification)),
        ("classificationTraining", "classification", lambda p: seed_classifier(
            p, {"classes": ["NG", "OK"], "passGate": {"cutoff": .8317, "normalClass": "OK"}}, classification)),
        ("detection", "detection", lambda p: seed_detector(p, detection)),
    ):
        project_id = create(api, name, task)
        if name == "classificationProject":   # before the model: over its own threshold this one would be looser
            etag = api.get(f"/api/v2/projects/{project_id}").headers["etag"]
            assert api.patch(f"/api/v2/projects/{project_id}", json={"reviewThreshold": .77},
                             headers={"If-Match": etag}).status_code == 200
        seed(project_of(project_id))
        if name == "classificationProject":
            without_a_good_label(project_of(project_id))
        previews[name] = charts(api, project_id)["preview"]
    text = json.dumps(previews, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
    if os.environ.get("MV_WRITE_PREVIEW_FIXTURE") == "1":
        FIXTURE.write_text(text, encoding="utf-8")
    assert json.loads(FIXTURE.read_text(encoding="utf-8")) == json.loads(text)


def test_search_does_not_keep_a_zero_from_an_unreadable_detector(seeded):
    from backend.api.v2 import search_jobs

    _, api, project_of = seeded
    project = project_of(create(api, "검출 후보", "detection"))
    seed_detector(project)
    row = dict(jobId=MODEL, validation=dict(total=len(DETECTION_SCORES), falseRejects=0, missed=1))
    assert search_jobs._candidate_view(row, project)["validation"] == row["validation"]
    (Path(project["models_dir"]) / MODEL / "detection_evaluation.json").write_text("{")
    assert search_jobs._candidate_view(row, project)["validation"] is None
    assert row["validation"]["falseRejects"] == 0


def test_preview_names_the_model_when_the_project_has_a_good_label(seeded):
    _, api, project_of = seeded
    pid = create(api, "새 양품", "classification")
    project = project_of(pid)
    seed_classifier(project, {"classes": ["NG", "OK"]})
    with store.transaction(project) as state:
        state.update(labels=["NG", "OK", "새 양품"], normal_label="새 양품")
    assert charts(api, pid)["previewUnavailable"] == "normal_label_changed"


@pytest.mark.parametrize("gate", [None, {"normalClass": "NG", "cutoff": .95}])
def test_preview_fixed_for_a_foreign_good_label(seeded, gate):
    _, api, project_of = seeded
    pid = create(api, "학습 기록", "classification")
    seed_classifier(project_of(pid), {"classes": ["NG", "OK"], **({"passGate": gate} if gate else {})})
    preview = charts(api, pid)["preview"]
    assert not preview["adjustable"] and preview["fixedReason"] == "normal_label_changed"


def test_preview_review_share_is_still_named(seeded):
    _, api, project_of = seeded
    pid = create(api, "모두 재검", "classification")
    project = project_of(pid)
    seed_classifier(project, {"classes": ["NG", "OK"], "targetReviewShare": 1})
    without_a_good_label(project)
    assert charts(api, pid)["preview"]["fixedReason"] == "review_all_normal"
