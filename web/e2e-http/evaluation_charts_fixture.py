"""Seed saved models with validation scores for the threshold preview, without training.

The classification project imports real photos, so thumbnails and the lightbox load from the server.
The detection model has no detector file to run: changing its threshold re-runs the detector, so it is only previewed.
The model id matches evaluation_fixture.MODEL, whose readiness substitution the browser backend installs.
"""
import json
from pathlib import Path
import sys
import time
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.tests.model_fixture import write_model
from backend.api.routes_project import _load_project_unfenced
from backend.api.v2 import model_manifests, routes, store
from backend.engine import model_files
from backend.main import create_app

from .evaluation_fixture import MODEL, PEER, record_files, save_scores

# Per label, in import order: (prediction, confidence). Two defects pass at 0.6; one good photo is rejected.
SCORES = {
    "OK": [("OK", .97), ("OK", .93), ("OK", .90), ("OK", .88), ("OK", .85), ("OK", .80), ("OK", .72), ("NG", .70)],
    "NG": [("NG", .99), ("NG", .95), ("NG", .90), ("NG", .85), ("NG", .80), ("NG", .66), ("OK", .74), ("OK", .62)],
}
# The same evaluation when every defect is caught: the manager exception is refused for an evaluation that missed one.
CAUGHT = {"OK": SCORES["OK"], "NG": SCORES["NG"][:5] + [("NG", .66), ("NG", .74), ("NG", .62)]}
# Detection: (defective, highest box confidence or None, highest box beyond the box limit or None).
DETECTION = [(True, .82, None), (True, .64, None), (True, .41, None), (True, .35, None), (False, None, None),
             (False, .22, None), (False, .48, None), (False, None, None), (False, .12, None), (True, .91, None)]


def project_of(project_dir, project_id):
    folder, = Path(project_dir).glob(f"*-{project_id}")
    return _load_project_unfenced(folder)


def classification(api, project_dir, caught=False, *, held_out=False, paired=False, legacy=False, suffix=""):
    from backend.tests.test_api_v2 import folder_drop

    response = api.post("/api/v2/projects", json={"name": f"판정 기준 분류 {uuid4().hex[:8]}{suffix}",
                                                 "task": "classification", "variant": "goodbad"})
    response.raise_for_status()
    project_id = response.json()["id"]
    size = 16 if held_out else 8
    files, data = folder_drop(labels=("OK", "NG"), per_label=size, root="data")
    response = api.post(f"/api/v2/projects/{project_id}/imports", files=files, data=data)
    response.raise_for_status()
    job = response.json()["id"]
    for _ in range(600):
        if api.get(f"/api/v2/projects/{project_id}/jobs/{job}").json()["state"] in ("done", "failed", "stopped"):
            break
        time.sleep(.2)
    project = project_of(project_dir, project_id)
    state = store.read_state(project)
    source = store.photos_dir(project).resolve()
    scores_by_label = CAUGHT if caught else SCORES
    by_label = {label: sorted((dict(p, id=pid) for pid, p in state["photos"].items() if p["label"] == label),
                              key=lambda p: p["file"]) for label in scores_by_label}
    assert all(len(by_label[label]) == size for label in scores_by_label), "import did not finish"
    rows, val, mapping, predictions = [], [], {}, []
    for label, scores in scores_by_label.items():
        for photo, (prediction, confidence) in zip(by_label[label], scores):
            path = store.photo_path(project, photo).resolve()
            mapping[path.relative_to(source).as_posix()] = photo["id"]
            val.append([str(path), label, "val"])
            rows.append([label, prediction, confidence])
            predictions.append(dict(photoId=photo["id"], name=photo["file"], truth=label,
                                    prediction=prediction, confidence=confidence))
    labels = ["NG", "OK"]
    cells = [[sum(1 for r in rows if r[0] == t and r[1] == p) for p in labels] for t in labels]
    root = Path(project["models_dir"]) / MODEL
    # As a training of now writes it: without it such a model passes nothing. The line lies above both defects that it calls good.
    meta = {"classes": labels, "passGate": {"cutoff": .8739 if held_out else .7401, "normalClass": "OK"}}
    if held_out:
        rows[-2][2], rows[-1][2] = .92, .53
    write_model(root, **meta)
    save_scores(root, rows)
    (root / "getitune-input.json").write_text(json.dumps({"rows": val}))
    correct = sum(cells[i][i] for i in range(len(labels)))
    result = dict(modelId=MODEL, split="val", total=len(rows), correct=correct, mistakes=[], usedForSelection=True,
                  confusion=dict(labels=labels, cells=cells), readUpright=True)
    if held_out:
        test = []
        for item in predictions:
            label = item["truth"]
            photo = by_label[label][8 + len(test) % 8]
            path = store.photo_path(project, photo).resolve()
            mapping[path.relative_to(source).as_posix()] = photo["id"]
            test.append(dict(item, photoId=photo["id"], name=photo["file"]))
        test[-2]["confidence"], test[-1]["confidence"] = .94, .53
        predictions = test
        result.update(split="test", usedForSelection=False)
    result["mistakes"] = [
        dict(row, photo=routes._photo_view(project, state, row["photoId"]),
             summary=f"정답 {row['truth']}, 모델 판정 {row['prediction']} (확신도 {row['confidence']:.0%})")
        for row in predictions if row["truth"] != row["prediction"]]
    with store.transaction(project) as current:
        current["normal_label"] = "OK"
        # The forecast replays the current inspection policy on these exact validation photos.
        # Keep the evaluation inputs and normal role, as a current training job does.
        test_ids = {row["photoId"] for row in predictions} if held_out else set()
        frozen = dict(current, photos={pid: dict(photo, split="test" if pid in test_ids else "val")
                                       for pid, photo in current["photos"].items()})
        store.add_job(current, MODEL, "training", last_state="done", frozenSource=str(source), photos=mapping,
                      manifestDigest=model_manifests.freeze(project, frozen, {}),
                      frozenResults=result, splitCounts=dict(val=len(val), test=len(test_ids), train=0),
                      evaluation=dict(split=result["split"], usedForSelection=not held_out,
                                      total=len(rows), correct=correct, predictionRows=predictions, readUpright=True,
                                      modelFiles=model_files.fingerprint(root),
                                      mistakes=result["mistakes"],
                                      confusion=dict(labels=labels, cells=cells)))
        if paired:
            # Identical saved answers should still expose mistakes when neither verdict differs.
            from shutil import copytree

            from backend.api.v2.training_options import split_digest

            assert held_out
            copytree(root, root.with_name(PEER))
            current["review_threshold"] = 1.0
            if not legacy:
                current["jobs"][MODEL]["splitDigest"] = split_digest(frozen)
            current["jobs"][PEER] = dict(current["jobs"][MODEL], frozenResults=dict(result, modelId=PEER))
    for model in (MODEL, PEER) if paired else (MODEL,):
        record_files(project, model)
    return project_id


def detection(api, project_dir, limited=False):
    from backend.tests.stored_answers import lost_box

    scores = list(DETECTION)
    if limited:
        scores[0] = (True, .82, .70)
    response = api.post("/api/v2/projects", json={"name": f"판정 기준 검출 {uuid4().hex[:8]}", "task": "detection"})
    response.raise_for_status()
    project_id = response.json()["id"]
    project = project_of(project_dir, project_id)
    root = Path(project["models_dir"]) / MODEL
    root.mkdir(parents=True)
    write_model(root, "detection")
    box = [1, 1, 5, 5, 0]
    rows = [[f"plate-{i}.png", [box] if defective else [], "val", f"plate-{i}", f"plate-{i}.png"]
            for i, (defective, _, _) in enumerate(DETECTION)]
    (root / "getitune-input.json").write_text(json.dumps({"rows": rows}))
    defects = sum(1 for d, _, _ in DETECTION if d)
    found = sum(1 for d, s, _ in DETECTION if d and s is not None and s >= .5)
    per_class = {"scratch": dict(found=found, missed=defects - found, false=0)}
    mistakes = [lost_box(f"plate-{i}") for i, (d, s, _) in enumerate(DETECTION) if d and (s is None or s < .5)]
    (root / "detection_evaluation.json").write_text(json.dumps(dict(
        split="val", usedForSelection=True, perClass=per_class, mistakes=mistakes, boxLimit=1 if limited else 100,
        truncatedPhotos=int(limited), countsComplete=not limited,
        defectivePhotos=defects, validationScores=[list(r) for r in scores],
        photosWithMatchedDefect=found, totalPhotos=len(DETECTION), inclusiveCutoff=True, confidenceThreshold=.5,
        defaultThreshold=.5, iouThreshold=.5, evaluatedAt="2026-12-12T00:00:00+00:00")))
    result = dict(modelId=MODEL, split="val", total=len(DETECTION), correct=len(DETECTION), mistakes=mistakes,
                  usedForSelection=True, totalPhotos=len(DETECTION), defectivePhotos=defects,
                  photosWithMatchedDefect=found, perClass=per_class)
    with store.transaction(project) as current:
        store.add_job(current, MODEL, "training", last_state="done", frozenResults=result)
    record_files(project, MODEL)
    return project_id


def seed(project_dir, *, limited=False, held_out=False, paired=False, legacy=False, caught=False):
    app = create_app(project_dir=project_dir)
    api = TestClient(app, headers={"X-Vision-Token": app.state.api_token})
    try:
        if caught:
            return dict(classification=classification(api, project_dir, True))
        if held_out:
            return dict(classification=classification(api, project_dir, held_out=True, paired=paired, legacy=legacy))
        return dict(classification=classification(api, project_dir), detection=detection(api, project_dir, limited))
    finally:
        api.close()


if __name__ == "__main__":
    print(json.dumps(seed(sys.argv[1], limited='--limit' in sys.argv[2:], held_out='--test' in sys.argv[2:],
                          paired='--paired' in sys.argv[2:], legacy='--legacy' in sys.argv[2:],
                          caught='--caught' in sys.argv[2:])))
