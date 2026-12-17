"""Stored runs spanning several pages, with a partial automatic search on each end."""
import json
import sys
import time

from fastapi.testclient import TestClient

from backend.api.v2 import store, training_curves
from backend.main import create_app

from .evaluation_charts_fixture import classification, project_of
from .evaluation_fixture import MODEL


def seed(project_dir):
    app = create_app(project_dir=project_dir)
    api = TestClient(app, headers={"X-Vision-Token": app.state.api_token})
    try:
        pid = classification(api, project_dir)
    finally:
        api.close()
    project = project_of(project_dir, pid)
    now = time.time()
    with store.transaction(project) as state:
        state["jobs"][MODEL]["searchId"] = "search_001"
        for i in range(1, 53):
            # Two recorded starts in the same minute, with the same kind, state and duration.
            start = now - 180 * (2 if i == 3 else i)
            if i not in (1, 52):
                store.add_job(state, f"job_historical_{i}", "training", last_state="stopped",
                              created_at=start, started_ns=int(start * 1e9), finished_ns=int((start + 30) * 1e9))
                continue
            model = MODEL if i == 1 else "job_prior_selected"
            candidates = [
                dict(options={}, jobId=model, state="done"),
                dict(options=dict(model="efficientnet_b3", inputSize=320),
                     jobId="job_prior_failed" if i == 52 else None,
                     state="failed", error="CUDA out of memory"),
            ]
            store.add_job(state, f"search_{i:03}", "search", last_state="done", created_at=start,
                          finished_at=start + 98, automatic=True, runs=2, maxRuns=2, selectedModelId=model,
                          candidates=candidates)
    # A retained curve with very small values and an unavailable metric from an older engine.
    training_curves.observe(project, "job_prior_selected", {
        "status": "completed", "total_epochs": 2,
        "loss_history": [
            {"epoch": 1, "train_loss": 0.3, "metrics": {"val/accuracy": 0.00004}},
            {"epoch": 2, "train_loss": 0.000001, "metrics": {
                "val/accuracy": 0.99996, "val/precision": -1, "missed": 1.5, "rejected": -1,
            }},
        ],
    })
    training_curves.observe(project, "job_prior_failed", {
        "status": "failed", "total_epochs": 6,
        "loss_history": [
            {"epoch": 1, "train_loss": 0.4},
            {"epoch": 2, "train_loss": 0.2},
            {"epoch": 3, "train_loss": 0.1, "metrics": {"val/accuracy": 0.75}},
        ],
    })
    return pid


if __name__ == "__main__":
    print(json.dumps({"project": seed(sys.argv[1])}))
