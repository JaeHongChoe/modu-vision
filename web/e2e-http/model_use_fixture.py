"""Stored test predictions and validation scores. No training or inference."""
import json
from contextlib import nullcontext
from pathlib import Path
import sys
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.api.routes_project import _load_project_unfenced
from backend.api.v2 import model_manifests, store
from backend.main import create_app
from backend.tests.model_fixture import write_model
from backend.tests.stored_result_models import DEFECTS, pictures
from .evaluation_fixture import MODEL, record_files, save_scores


def seed(directory, good, defects, missed, rejected):
    app = create_app(project_dir=directory)
    # The browser's server already holds this folder, and one folder has one server (backend/server_lock.py): this short
    # second one only writes what the test starts from.
    with patch("backend.server_lock.only_server", lambda folder: nullcontext()), TestClient(
            app, headers={"X-Vision-Token": app.state.api_token}) as api:
        result = api.post("/api/v2/projects", json=dict(name=f"검사 평가 {uuid4().hex[:8]}",
                                                       task="classification", variant="goodbad"))
        result.raise_for_status()
        pid = result.json()["id"]
    folder, = Path(directory).glob(f"*-{pid}")
    project = _load_project_unfenced(folder)
    ids = pictures(project, "classification")
    root = Path(project["models_dir"]) / MODEL
    write_model(root, classes=["OK", "NG"], passGate=dict(cutoff=.6, normalClass="OK"))
    save_scores(root, [["OK", "OK", .99], ["NG", "NG", .99]])
    with store.transaction(project) as state:
        selected = ids[:defects] + ids[DEFECTS:DEFECTS+good]
        rows = []
        for key in ids:
            photo = state["photos"][key]
            if key not in selected:
                photo["split"] = "train"
                continue
            bad = photo["label"] == "NG"
            pred = ("OK" if key in ids[:missed] else "NG") if bad else (
                "NG" if key in ids[DEFECTS:DEFECTS+rejected] else "OK")
            rows.append(dict(photoId=key, name=photo["name"], truth=photo["label"], prediction=pred, confidence=.99))
        mistakes = [dict(r, summary="시험 사진입니다.") for r in rows if r["truth"] != r["prediction"]]
        evaluation = dict(split="test", usedForSelection=False, total=len(rows), correct=len(rows)-len(mistakes),
                          readUpright=True, predictionRows=rows, mistakes=mistakes, evaluatedAt="2026-12-12T00:00:00+00:00",
                          confusion=dict(labels=["OK", "NG"], cells=[[good-rejected, rejected], [missed, defects-missed]]))
        store.add_job(state, MODEL, "training", last_state="done", evaluation=evaluation,
                      splitCounts=dict(train=len(ids)-len(rows), val=0, test=len(rows)),
                      manifestDigest=model_manifests.freeze(project, state, {}))
    record_files(project, MODEL)
    return pid


if __name__ == "__main__":
    print(json.dumps({code: seed(sys.argv[1], *args) for code, args in {
        "not_usable": (6, 5, 0, 6), "misses": (6, 5, 1, 0), "too_few": (2, 1, 0, 1), "usable": (6, 9, 0, 0)
    }.items()}))
