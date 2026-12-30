"""Stored evaluations with the figures of docs/rebuild/crosscheck-nightjoins-2026-12-30.md. No training or inference."""
import json
from contextlib import nullcontext
from pathlib import Path
import sys
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.api.routes_project import _load_project_unfenced
from backend.api.v2 import model_manifests, store, task_availability, training_options
from backend.main import create_app
from backend.tests.model_fixture import write_model
from backend.tests.stored_result_models import DEFECTS, pictures
from .evaluation_fixture import MODEL, PEER, SECOND, record_files, save_scores

# The names that the browser's server accepts without a trained engine (evaluation_fixture.allow_saved_model).
COMPARED = (MODEL, PEER, SECOND)


def new(directory, name, task, variant=None):
    task_availability.anomaly_installed = lambda: True
    app = create_app(project_dir=directory)
    # The browser's server already holds this folder. This short second one only writes what the test starts from.
    with patch("backend.server_lock.only_server", lambda folder: nullcontext()), TestClient(
            app, headers={"X-Vision-Token": app.state.api_token}) as api:
        result = api.post("/api/v2/projects", json=dict(name=f"{name} {uuid4().hex[:8]}", task=task, variant=variant))
        result.raise_for_status()
        pid = result.json()["id"]
    folder, = Path(directory).glob(f"*-{pid}")
    return pid, _load_project_unfenced(folder)


def comparison(directory):
    """N1. Five good and five defective photos. Two models pass one defect, the third rejects every photo."""
    pid, project = new(directory, "세 모델 비교", "classification", "goodbad")
    ids = pictures(project, "classification")
    bad, good = ids[:5], ids[DEFECTS:DEFECTS + 5]
    with store.transaction(project) as state:
        for key in ids:
            if key not in bad + good:
                state["photos"][key]["split"] = "train"
        digest, split = model_manifests.freeze(project, state, {}), training_options.split_digest(state)
        for number, model in enumerate(COMPARED):
            passed = [] if model == COMPARED[2] else [bad[number]]
            rows = []
            for key in bad + good:
                photo = state["photos"][key]
                answer = "OK" if key in passed or (key in good and model != COMPARED[2]) else "NG"
                rows.append(dict(photoId=key, name=photo["name"], truth=photo["label"], prediction=answer, confidence=.99))
            wrong = [dict(row, summary="시험 사진입니다.") for row in rows if row["truth"] != row["prediction"]]
            called = sum(row["prediction"] == "NG" for row in rows if row["truth"] == "OK")
            root = Path(project["models_dir"]) / model
            write_model(root, classes=["OK", "NG"], passGate=dict(cutoff=.6, normalClass="OK"))
            save_scores(root, [["OK", "OK", .99], ["NG", "NG", .99]])
            store.add_job(state, model, "training", last_state="done", manifestDigest=digest, splitDigest=split,
                          splitCounts=dict(train=len(ids) - 10, val=0, test=10), evaluation=dict(
                              split="test", usedForSelection=False, readUpright=True, total=10, correct=10 - len(wrong),
                              predictionRows=rows, mistakes=wrong, evaluatedAt="2026-12-12T00:00:00+00:00",
                              confusion=dict(labels=["OK", "NG"], cells=[[5 - called, called], [len(passed), 5 - len(passed)]])))
    for model in COMPARED:
        record_files(project, model)
    return pid


def designated(directory):
    """N3 and N4. The first of these models is the operating model, without an inspection."""
    from backend.tests.test_operating_model import mark_designated

    pid = comparison(directory)
    mark_designated(directory, pid, COMPARED[0])
    return pid


def anomaly(directory):
    """N9. Ten test photos with five defects and ten validation photos with two. The model passes one defect of each."""
    pid, project = new(directory, "시험과 검증", "anomaly")
    ids = pictures(project, "anomaly", with_test=True)[:20]
    rows = []
    with store.transaction(project) as state:
        for key in [key for key in state["photos"] if key not in ids]:
            state["photos"][key]["split"] = "train"
        for number, key in enumerate(ids):
            split, place = ("test", number) if number < 10 else ("val", number - 10)
            defects = 5 if split == "test" else 2
            defective = place < defects
            high = 0 < place < defects or (split == "val" and place == defects)
            photo = state["photos"][key]
            before = store.photo_path(project, photo)
            photo.update(split=split, label="defect" if defective else "good")
            path = store.photo_path(project, photo)  # the folder of a photo is named after its label
            if path != before:
                path.parent.mkdir(parents=True, exist_ok=True)
                before.rename(path)
            rows.append(dict(photoId=key, name=photo["name"], label=photo["label"], split=split, groupKey=None,
                             partId=None, score=.9 if high else .1, polygons=[]))
        state["review_threshold"] = .5
        root = Path(project["models_dir"]) / MODEL
        # Models of this policy follow the cut-off a person set. Newer ones take it from their own validation defects.
        write_model(root, "anomaly", anomalyPolicyVersion=2)
        (root / "anomaly-results.json").write_text(json.dumps(rows), encoding="utf-8")
        store.add_job(state, MODEL, "training", last_state="done", splitCounts=dict(train=0, val=10, test=10),
                      manifestDigest=model_manifests.freeze(project, state, {}))
    record_files(project, MODEL)
    return pid


if __name__ == "__main__":
    print(json.dumps(dict(id=dict(comparison=comparison, designated=designated, anomaly=anomaly)[sys.argv[2]](sys.argv[1]))))
