"""Write synthetic saved evaluations into the browser suite's isolated project store."""
import hashlib
import json
from pathlib import Path
import sys
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.tests.model_fixture import write_model
from backend.api.routes_project import _load_project_unfenced
from backend.api.v2 import routes, store, task_availability
from backend.main import create_app
from backend.tests.stored_answers import classified, found_or_lost, lost_box

MODEL = "job_browser_saved_evaluation"
PEER = "job_92dc0d"
SECOND = "job_2f9c41ab"


def allow_saved_model():
    # There is no trained engine for this fixture. Readiness alone is substituted.
    original = routes._model

    def lookup(request, project, model_id, *, kind=None, require_files=True):
        if model_id in (MODEL, PEER, SECOND):
            return routes.require_model_kind(project, model_id, kind=kind)
        return original(request, project, model_id, kind=kind, require_files=require_files)

    routes._model = lookup


def save_scores(model_dir, scores):
    """Validation scores with the receipt that training writes beside them: every photo was read upright."""
    data = json.dumps(scores).encode()
    (model_dir / "validation_scores.json").write_bytes(data)
    (model_dir / "validation-scores-upright.json").write_text(json.dumps({"sha256": hashlib.sha256(data).hexdigest()}))


def record_files(project, model):
    """The saved evaluation measured the files as they are now, as the record of a finished training says. Call it after
    the last write into the model's folder."""
    from backend.api.v2 import model_binding
    from backend.engine import model_files
    from backend.tests.evaluation_record import with_measured_files

    with_measured_files(project, model)
    with store.edit_job(project, model) as entry:
        if model_binding.EVALUATED in (entry.get("evaluation") or {}):
            entry["evaluation"][model_binding.EVALUATED] = model_files.fingerprint(model_binding.folder(project, model))


def evaluation(method, cohort, model=MODEL):
    defects = int(cohort != "unmeasured")
    misses = int(cohort in ("missed", "legacy", "forbidden"))
    if method in ("detection", "segmentation") and misses and cohort != "forbidden":
        # One miss in four: a model that locates a defect in fewer than 70 % of the defect photos is not designated.
        defects = 4
    total = max(2, defects + 1)
    result = dict(modelId=model, split="val", total=total, correct=total-misses, mistakes=[], usedForSelection=True)
    if method in ("binary", "classes"):
        labels = ["OK", "NG"] if method == "binary" else ["OK", "scratch", "crack"]
        cells = [[0] * len(labels) for _ in labels]
        cells[0][0], cells[1][0], cells[1][1] = 2-defects, misses, defects-misses
        return dict(result, readUpright=True, **classified(labels, cells, "val"))
    if method == "detection":
        return dict(result, totalPhotos=total, defectivePhotos=defects, mistakes=[lost_box("photo-0")] * misses,
                    photosWithMatchedDefect=defects-misses,
                    perClass={"scratch": dict(found=defects-misses, missed=misses, false=0)})
    rows = [dict(photoId=f"photo-{i}", name=f"sample-{i}.png", split="val", score=.1 if i >= defects else .2 if i < misses else .8,
                 defective=i < defects, label="defect" if i < defects else "good",
                 verdict="REVIEW", verdictAtThreshold="NG" if misses <= i < defects else "OK",
                 perClass={}, missedRegions=[], falseRegions=[], originalUrl=None, heatmapUrl=None, polygons=[])
            for i in range(total)]
    if method == "segmentation":
        # The approval gate checks the target counts of every validation photo,
        # including explicit zeroes on good photos, and the recorded split sizes.
        for row in rows:
            target, hit = row["defective"], row["verdictAtThreshold"] == "NG"
            row.update(found_or_lost(target, not hit))
        return dict(result, photos=rows, threshold=.5, splitCounts={"val": len(rows), "test": 0},
                    validationRecall={"photo": {"total": defects, "hit": defects-misses}},
                    perClass={"scratch": dict(found=defects-misses, missed=misses, false=0, pixelIoU=None)}, passEvidence=dict(allowAutomaticPass=False,
                        defectiveValidationPhotos=defects, falsePasses=misses,
                        zeroMissUpper95AtFixedThreshold=None))
    counts = dict(good=2-defects, defects=defects, missedDefects=misses, flaggedGood=0, processingFailures=0)
    return dict(result, threshold=.5, photos=rows, independent=dict.fromkeys(counts, 0), calibrationAtThreshold=counts,
                calibration=dict(counts, threshold=.5, warning=None),
                independentParts=dict(dict.fromkeys(counts, 0), missRateUpper95=None), reason=None, autoOkOverride=None)


def seed(project_dir, method, second=False, *, cohorts=("missed", "zero", "unmeasured", "legacy")):
    # The saved evaluation replaces training, so the optional anomaly engine is not needed to make the project.
    task_availability.anomaly_installed = lambda: True
    app = create_app(project_dir=project_dir)
    task = "classification" if method in ("binary", "classes") else method
    api = TestClient(app, headers={"X-Vision-Token": app.state.api_token})
    ids = {}
    for cohort in cohorts:
        variant = {"binary": "goodbad", "classes": "kinds"}.get(method)
        # The running server may open the new project first: a project's lock holds inside one process, so one of the two
        # is answered 409 project_changed, and a creation can be asked for again.
        for _ in range(5):
            response = api.post("/api/v2/projects", json={"name": f"평가 기록 {method} {cohort} {uuid4().hex[:8]}",
                                                         "task": task, "variant": variant})
            if response.status_code != 409 or "project_changed" not in response.text:
                break
        assert response.status_code == 201, (response.status_code, response.text)
        project_id = response.json()["id"]
        folder, = Path(project_dir).glob(f"*-{project_id}")
        project = _load_project_unfenced(folder)

        def dense(model):
            from backend.tests.test_operating_model import seed_approved_dense_fixture
            seed_approved_dense_fixture(project, model, Path(project_dir).parent / "fixture-weights")
            root = Path(project["models_dir"]) / model
            write_model(root, method, **json.loads((root / "model_meta.json").read_text()))

        if second and method in ("detection", "segmentation"):
            # A second finished model with the same saved evaluation, for tests that change the operating model.
            dense(SECOND)
            with store.transaction(project) as state:
                store.add_job(state, SECOND, "training", last_state="done",
                              frozenResults=evaluation(method, cohort, SECOND))
            record_files(project, SECOND)
        model_dir = Path(project["models_dir"]) / MODEL
        if method in ("detection", "segmentation"):
            dense(MODEL)
        result = evaluation(method, cohort)
        if method in ("binary", "classes"):
            # Policy reads the saved classes and validation scores without running inference.
            write_model(model_dir, classes=result["confusion"]["labels"], passGate=dict(cutoff=.6, normalClass="OK"))
            # Replay the same cohort as the saved confusion matrix at the active criterion.
            scores = [["OK", "OK", .95], ["NG", "OK", 1.]]
            if cohort == "zero":
                scores[1] = ["NG", "NG", .95]
            elif cohort == "unmeasured":
                scores[1] = ["OK", "OK", .91]
            save_scores(model_dir, scores)
        if method == "anomaly":
            write_model(model_dir, "anomaly")
            (model_dir / "anomaly-results.json").write_text(json.dumps(result["photos"]), encoding="utf-8")
        key = "resultSummary" if cohort == "legacy" else "frozenResults"
        with store.transaction(project) as state:
            if method in ("binary", "classes"):
                state.update(normal_label="OK", labels=list(result["confusion"]["labels"]))
            if method == "anomaly":
                state["review_threshold"] = result["threshold"]
            summary = {key: result}
            if method == "anomaly" and cohort == "unmeasured":
                from backend.api.v2 import model_manifests
                from backend.tests.test_api_v2 import png

                pixels = png()
                digest = model_manifests.digest_bytes(pixels)
                original = model_manifests.object_path(project, digest)
                original.parent.mkdir(parents=True, exist_ok=True)
                original.write_bytes(pixels)
                frozen = {"photos": {"training-photo": {"sha256": digest, "label": "good", "split": "train"}}}
                summary["manifestDigest"] = model_manifests.freeze(project, frozen, {})
                state["goodOnlyStartingMode"] = "pass_while_unverified"
            store.add_job(state, MODEL, "training", last_state="done", **summary)
        record_files(project, MODEL)
        ids[cohort] = project_id
    api.close()
    return ids


def seed_prior_approval(project_dir):
    from backend.api.v2 import designation

    pid = seed(project_dir, "binary")["legacy"]
    folder, = Path(project_dir).glob(f"*-{pid}")
    project = _load_project_unfenced(folder)
    with store.transaction(project) as state:
        state.pop(designation.HISTORY, None)
        state["activeModelId"] = MODEL
        state["autoPassException"] = dict(modelId=MODEL, enabled=True, reason="이전 버전의 서면 예외")
    designation.migrate(project)
    designation.initialize_pass_policy(project)
    designation.initialize_pass_policy(project)
    return pid


def upgrade_normal_roles(project_dir):
    """Recreate pre-role-policy catalogues for both paths through the real migration."""
    from backend.api.v2 import designation
    from backend.tests.test_api_v2 import imported

    ids = seed(project_dir, "binary")
    app = create_app(project_dir=project_dir)
    api = TestClient(app, headers={"X-Vision-Token": app.state.api_token})
    for key, labels in [("legacy", ("OK", "NG", "양품")), ("zero", ("OK", "NG"))]:
        pid = ids[key]
        folder, = Path(project_dir).glob(f"*-{pid}")
        project = _load_project_unfenced(folder)
        with store.transaction(project) as state:
            state["labels"] = list(labels)  # The labels of its photos are older than the evaluation that names them.
        imported(api, pid, labels=labels, per_label=3)
        with store.transaction(project) as state:
            for field in ("explicit_roles", "normalRevision", "normalLabelCleared", designation.HISTORY):
                state.pop(field, None)
            state.update(activeModelId=MODEL, normal_label=None, normal_aliases=[])
        designation.migrate(project)
        assert not designation.migrate(project)
    reread = ids["missed"]
    imported(api, reread, labels=("OK", "NG"), per_label=6, root="")
    folder, = Path(project_dir).glob(f"*-{reread}")
    project = _load_project_unfenced(folder)
    with store.transaction(project) as state:
        state.update(activeModelId=MODEL, labels=["NG"], explicit_roles=True)
    good = next(p for p in state["photos"].values() if p["label"] == "OK")
    store.photo_path(project, good).parent.rename(store.photos_dir(project) / "변경")
    api.post(f"/api/v2/projects/{reread}/photos/reindex").raise_for_status()
    assert store.read_state(project)["normalLabelRequired"]
    api.close()
    return dict(pending=ids["legacy"], recorded=ids["zero"], reread=reread)


def seed_unread_results(project_dir, method="binary"):
    """One stored row is damaged: how many defects the model passed is unknown."""
    pid = seed(project_dir, method)["zero" if method in ("anomaly", "segmentation") else "missed"]
    folder, = Path(project_dir).glob(f"*-{pid}")
    project = _load_project_unfenced(folder)
    with store.edit_job(project, MODEL) as entry:
        if method == "anomaly":  # The page still shows the defect of the test that it can read as detected.
            result = entry["frozenResults"]
            photos = result["photos"]
            photos += [dict(photos[0], photoId="test-0", name="test-0.png", split="test"), None]
            result["independent"] = dict(result["independent"], defects=1)
            (Path(project["models_dir"]) / MODEL / "anomaly-results.json").write_text(json.dumps(photos), encoding="utf-8")
        elif method == "segmentation":
            entry["frozenResults"]["photos"].append(None)
        else:
            entry["frozenResults"]["mistakes"] = [None]
    return pid


def seed_unread_detector(project_dir, damage):
    """A detector that found every defect, or all but two (``missed``). One part of its stored results is damaged after the
    first look at them."""
    from backend.tests.stored_result_models import finish, pictures
    from backend.tests.test_api_v2 import create

    app = create_app(project_dir=project_dir)
    api = TestClient(app, headers={"X-Vision-Token": app.state.api_token})
    pid = create(api, f"읽을 수 없는 평가 {damage} {uuid4().hex[:8]}", "detection")
    folder, = Path(project_dir).glob(f"*-{pid}")
    project = _load_project_unfenced(folder)
    finish(project, "detection", MODEL, pictures(project, "detection"), 2 if damage == "missed" else 0,
           Path(project_dir).parent / "fixture-weights", None)
    allow_saved_model()
    api.get(f"/api/v2/projects/{pid}/models/{MODEL}/results").raise_for_status()
    api.close()
    with store.edit_job(project, MODEL) as entry:
        if damage in ("list", "missed"):  # The file of the detector is whole, its frozen copy is not.
            entry["frozenResults"]["mistakes"] = [None]
        elif damage == "classes":
            entry["frozenResults"]["perClass"] = 5
        elif damage == "later":
            entry["evaluations"] = [5]
    if damage == "file":
        path = Path(project["models_dir"]) / MODEL / "detection_evaluation.json"
        path.write_text(json.dumps(dict(json.loads(path.read_text(encoding="utf-8")), perClass=5)), encoding="utf-8")
    return pid


if __name__ == "__main__":
    if sys.argv[2] == "normal-roles":
        print(json.dumps(upgrade_normal_roles(sys.argv[1])))
    elif sys.argv[2] == "operating-segmentation":
        from backend.tests.test_operating_model import mark_designated
        pid = seed(sys.argv[1], "segmentation", cohorts=("zero",))["zero"]
        folder, = Path(sys.argv[1]).glob(f"*-{pid}")
        project = _load_project_unfenced(folder)
        path = Path(project["models_dir"]) / MODEL / "segmentation-results.json"
        path.write_text(json.dumps(evaluation("segmentation", "zero")["photos"]))
        record_files(project, MODEL)
        mark_designated(sys.argv[1], pid, MODEL)
        print(pid)
    elif sys.argv[2] == "no-location":
        print(seed(sys.argv[1], "segmentation", cohorts=("forbidden",))["forbidden"])
    elif sys.argv[2] == "prior-approval":
        print(seed_prior_approval(sys.argv[1]))
    elif sys.argv[2] == "unread-detector":
        print(seed_unread_detector(*sys.argv[1:2], *sys.argv[3:]))
    elif sys.argv[2] == "unread-results":
        print(seed_unread_results(sys.argv[1], *sys.argv[3:]))
    else:
        print(json.dumps(seed(sys.argv[1], sys.argv[2], "--second" in sys.argv)))
