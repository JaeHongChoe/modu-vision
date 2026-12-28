"""Acceptance review: the device is lost in the middle of a training and in the middle of an inspection.

The development server runs these on the CPU, so the loss is made the way a lost GPU shows itself to the product:
from a point inside the run, every model forward pass raises the CUDA runtime error and keeps raising it (a lost
device does not come back inside the same process). In the training this happens in the real training child
process (a ``sitecustomize`` that only the training child loads installs the hook); in the inspection it happens in
the server process that runs the model.

Expected: the training ends failed with the device named as the cause, no model is offered from it, the photos
are untouched and the next training (device back) runs to the end. The inspection judges no photo from a failed
forward pass: the photos after the loss are held for review with the engine reason, each has its decision record,
and the next inspection (device back) judges every photo.
"""
import json
import os
import time

import pytest
from fastapi.testclient import TestClient

from backend.tests.test_api_v2 import create, imported, png, wait

LOST = "CUDA error: unspecified launch failure (the device was lost)"
SITE = f'''
import os
if os.environ.get("MV_TEST_GPU_LOSS_AFTER") and os.environ.get("MODU_VISION_LOCAL_WORKER_TOKEN"):
    import torch
    calls = [0]
    def lost(module, args):
        calls[0] += 1
        if calls[0] > int(os.environ["MV_TEST_GPU_LOSS_AFTER"]):
            raise RuntimeError({LOST!r})
    torch.nn.modules.module.register_module_forward_pre_hook(lost)
'''


@pytest.fixture
def api(tmp_path):
    from backend.main import create_app

    app = create_app(project_dir=str(tmp_path / "projects"))
    app.state.device_preference = "cpu"
    app.state.v2_training_profile = "smoke"
    return TestClient(app, headers={"X-Vision-Token": app.state.api_token})


def photo_state(api, project):
    items = api.get(f"/api/v2/projects/{project}/photos", params={"limit": 500}).json()["items"]
    return {row["id"]: (row["label"], row["revision"]) for row in items}


def test_gpu_lost_mid_training_fails_the_run_with_the_device_as_cause_and_frees_it(api, tmp_path, monkeypatch):
    project = create(api, "장치 손실 학습")
    imported(api, project)
    before = photo_state(api, project)
    site = tmp_path / "site"
    site.mkdir()
    (site / "sitecustomize.py").write_text(SITE, encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(filter(None, [str(site), os.environ.get("PYTHONPATH")])))
    monkeypatch.setenv("MV_TEST_GPU_LOSS_AFTER", "100")  # about the second training batch of the small network
    started = api.post(f"/api/v2/projects/{project}/training", json={"speed": "fast"})
    assert started.status_code == 202, started.text
    job = started.json()["id"]
    view = wait(api, project, job, timeout=300)
    assert view["state"] == "failed", view
    row = next(run for run in api.get(f"/api/v2/projects/{project}/trainings").json()["items"] if run["id"] == job)
    assert row["failure"]["code"] == "gpu_unavailable", row
    assert "device was lost" in (row["failure"]["detail"] or ""), row  # the loss came from inside the run
    assert row["modelId"] is None
    assert job not in [m["id"] for m in api.get(f"/api/v2/projects/{project}/models").json()["items"]]
    assert photo_state(api, project) == before
    monkeypatch.delenv("MV_TEST_GPU_LOSS_AFTER")
    again = api.post(f"/api/v2/projects/{project}/training", json={"speed": "fast"})
    assert again.status_code == 202, again.text
    assert wait(api, project, again.json()["id"], timeout=300)["state"] == "done"


def ended(api, base, run):
    for _ in range(1200):
        view = api.get(f"{base}/inspections/{run}").json()
        if view["state"] in ("aborted", "completed", "failed", "needs_review"):
            return view
        time.sleep(0.1)
    raise AssertionError(view)


def test_gpu_lost_mid_inspection_judges_no_photo_from_a_failed_pass(api, tmp_path, tmp_path_factory, monkeypatch):
    import torch

    project = create(api, "장치 손실 검사")
    imported(api, project)
    base = f"/api/v2/projects/{project}"
    started = api.post(f"{base}/training", json={"speed": "fast"})
    model = started.json()["id"]
    assert wait(api, project, model, timeout=300)["state"] == "done"
    camera = tmp_path_factory.mktemp("share") / "camera"
    camera.mkdir()
    for index in range(4):
        (camera / f"line-{index}.png").write_bytes(png(dot=700 + index * 41))
    config = tmp_path / "folders.json"
    config.write_text(json.dumps({"input": {"camera": str(camera)}, "output": {}}), encoding="utf-8")
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(camera))
    # The device is lost when the second photo's prediction starts: from then on every forward pass of the real
    # model raises the CUDA error (the first photo, its explanation map included, runs on a working device).
    from backend.api.v2 import inspection

    original, predictions, lost = inspection.routes._predict, [0], [False]

    def predict(*args, **kwargs):
        # Only the inspection's own photos count: the model's timing measurement also predicts in the background.
        name = args[4] if len(args) > 4 else kwargs.get("name", "")
        if str(name).startswith("line-"):
            predictions[0] += 1
            lost[0] = lost[0] or predictions[0] >= 2
        return original(*args, **kwargs)

    def forward(module, args):
        if lost[0]:
            raise RuntimeError(LOST)

    monkeypatch.setattr(inspection.routes, "_predict", predict)
    hook = torch.nn.modules.module.register_module_forward_pre_hook(forward)
    try:
        submitted = api.post(f"{base}/models/{model}/inspections/folder", json={"folder": "camera"})
        assert submitted.status_code == 202, submitted.text
        run = submitted.json()["id"]
        view = ended(api, base, run)
    finally:
        hook.remove()
        monkeypatch.setattr(inspection.routes, "_predict", original)
    assert predictions[0] == 4, predictions
    assert view["processed"] == view["total"] == 4, view
    photos = api.get(f"{base}/inspections/{run}/photos", params={"limit": 100}).json()["items"]
    judged = [p for p in photos if p.get("prediction") is not None]
    held = [p for p in photos if p.get("prediction") is None]
    assert len(judged) == 1 and len(held) == 3, photos
    assert all(p["verdict"] == "REVIEW" and p["decision"] is None for p in held), held
    assert all(p.get("reason") == "engine_error" for p in held), held
    records = {r["rowId"]: r for r in api.get(f"{base}/decisions", params={"limit": 1000}).json()["items"]
               if r["runId"] == run}
    assert sorted(records) == sorted(p["id"] for p in photos)
    assert all(records[p["id"]]["modelVerdict"] == "REVIEW" and not records[p["id"]].get("humanVerdict")
               for p in held)
    again = api.post(f"{base}/models/{model}/inspections/folder", json={"folder": "camera"})
    assert again.status_code == 202, again.text
    run2 = again.json()["id"]
    assert ended(api, base, run2)["processed"] == 4
    photos2 = api.get(f"{base}/inspections/{run2}/photos", params={"limit": 100}).json()["items"]
    assert all(p.get("prediction") is not None for p in photos2), photos2
