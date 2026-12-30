"""A project whose automatic training finished, with the durations measured on the development server.

``--first-only`` records only its first candidate, as when a search was stopped after it."""
import json
import os
from pathlib import Path
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.api.v2 import durations, routes, store
from backend.main import create_app

from .evaluation_charts_fixture import classification, project_of
from .evaluation_fixture import MODEL

SECONDS = (34.8, 754.4)  # the quick default candidate, then the fine-tuned one


def seed(project_dir, first_only=False):
    app = create_app(project_dir=project_dir)
    api = TestClient(app, headers={"X-Vision-Token": app.state.api_token})
    try:
        pid = classification(api, project_dir, caught=True, suffix=" (후보 시간)")
    finally:
        api.close()
    project = project_of(project_dir, pid)
    now = time.time()
    with store.transaction(project) as state:
        state["jobs"][MODEL]["searchId"] = "search_finished"
        candidates = [dict(options=options, jobId=job, state="done", progress=dict(state="done", stage="done", elapsedSeconds=s))
                      for job, options, s in zip((MODEL, "job_second"), ({}, dict(augmentation="strong")), SECONDS)]
        store.add_job(state, "search_finished", "search", last_state="done", created_at=now - 900, finished_at=now,
                      automatic=True, runs=2, maxRuns=2, selectedModelId=MODEL, candidates=candidates)
    # Same device setting and training profile as the browser server (web/e2e-http/global-setup.ts).
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        project_dir=Path(project_dir), device_preference="cpu", v2_training_profile="product")))
    # The conditions are the ones the product asks for: every candidate that an automatic training would run now.
    asked = []

    def ask(request, project_id, basis, device=None):
        asked.append(basis)
        return dict(estimatedSeconds=0, basis=None)

    # Match the two installed files simulated for timing projects in receiver_backend.
    with (patch.dict(os.environ, MODU_GETITUNE_PRETRAINED="0",
                     PRETRAINED_WEIGHTS_CACHE_DIR=str(Path(project_dir).parent / "fixture-weights")),
          patch.object(durations, "estimate", ask), patch.object(routes, "_scratch_facts", return_value=None)):
        routes._automatic_estimate(request, project, 2)
    first, second = asked
    durations.record(request, pid, "job_first_" + pid, first, SECONDS[0])
    if not first_only:
        durations.record(request, pid, "job_second_" + pid, second, SECONDS[1])
    return pid


if __name__ == "__main__":
    print(json.dumps({"project": seed(sys.argv[1], "--first-only" in sys.argv[2:])}))
