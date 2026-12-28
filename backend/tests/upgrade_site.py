"""Fill the scratch installation of an upgrade test through the installed release's own API.

Run with that installation's Python and code: ``upgrade_site.py DATA``. One anomaly project gets a small operating
model whose score rises with the brightness of the photo, and one inspection of six photos: three dark ones the model
would pass and three bright ones it rejects. Prints {"project", "model", "run"}.
"""
import hashlib
import io
import json
import os
import sys
import time
from pathlib import Path

DARK, BRIGHT = (10, 20, 30), (225, 235, 245)
MODEL = "job_upgrade"


def graph(size=32):
    from onnx import TensorProto, helper

    body = helper.make_graph(
        [helper.make_node("ReduceMean", ["tiles"], ["m"], axes=[1, 2, 3], keepdims=0),
         helper.make_node("Sigmoid", ["m"], ["s"])], "patch",
        [helper.make_tensor_value_info("tiles", TensorProto.FLOAT, ["n", 3, size, size])],
        [helper.make_tensor_value_info("s", TensorProto.FLOAT, ["n"])])
    model = helper.make_model(body, opset_imports=[helper.make_opsetid("", 13)])
    model.ir_version = 8
    return model.SerializeToString()


def photo(level):
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (64, 48), (level, level, level)).save(out, "PNG")
    return out.getvalue()


def finished_training(data, project, folder):
    """The record a finished training leaves: a model without one is refused after a restart."""
    root = folder.resolve()
    spec = json.dumps(dict(protocol_version=1, job_id=MODEL, task="anomaly", preset="fast", dataset_path=str(root),
                           output_dir=str(root), lease_path=None, project_root=str(Path(project["project_dir"]).resolve())))
    (root / "local_spec.json").write_text(spec)
    journal = data / "state" / "local_jobs" / f"{MODEL}.json"
    journal.parent.mkdir(parents=True, exist_ok=True)
    journal.write_text(json.dumps(dict(job_id=MODEL, output_dir=str(root), spec_path=str(root / "local_spec.json"),
                                       spec_sha256=hashlib.sha256(spec.encode()).hexdigest(), status="completed",
                                       worker_exit_confirmed=True, worker_exit_code=0)))


def main(data):
    for variable, folder in (("VISION_AI_STUDIO_USER_DATA_DIR", "state"), ("MODU_FLOW_TEMPLATE_DIR", "flows"),
                             ("MODU_SPLIT_MANIFEST_DIR", "splits"), ("MODU_THUMBNAIL_CACHE_DIR", "thumbs")):
        os.environ[variable] = str(data / folder)
    from unittest.mock import patch

    from fastapi.testclient import TestClient
    from backend.api.routes_training import training_job_manager
    from backend.engine.local_training_worker import recover_local_jobs
    from backend.api.routes_project import _load_project_unfenced
    from backend.api.v2 import store
    from backend.main import create_app

    app = create_app(project_dir=str(data / "projects"))
    app.state.device_preference = "cpu"
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        # The fixture is an installation that already trained a synthetic model. Neither release trains here.
        with patch("backend.api.v2.task_availability.anomaly_installed", return_value=True):
            reply = api.post("/api/v2/projects", json={"name": "합성 이상", "task": "anomaly"})
        reply.raise_for_status()
        project = reply.json()["id"]
        loaded = _load_project_unfenced(next((data / "projects").glob(f"*-{project}")))
        folder = Path(loaded["models_dir"]) / MODEL
        folder.mkdir(parents=True)
        (folder / "patch.onnx").write_bytes(graph())
        (folder / "model_meta.json").write_text(json.dumps(
            {"engine": "patch", "task": "anomaly", "classes": ["NG", "OK"], "input_size": [32, 32],
             "patchSize": 32, "stride": 24, "threshold": .52}))
        with store.transaction(loaded) as state:
            store.add_job(state, MODEL, "training", last_state="done")
            state["activeModelId"] = MODEL
            state["designationHistory"] = [dict(id="t", at="2026-12-01T00:00:00+00:00", actor="test",
                                                origin="designation", modelId=MODEL)]
        finished_training(data, loaded, folder)
        recover_local_jobs(training_job_manager, job_id=MODEL)
        base = f"/api/v2/projects/{project}"
        files = [("files", (f"{index}.png", photo(level), "image/png"))
                 for index, level in enumerate((*DARK, *BRIGHT))]
        reply = api.post(f"{base}/models/{MODEL}/inspections/upload", files=files)
        assert reply.status_code == 202, reply.text
        run = reply.json()["id"]
        for _ in range(600):
            state = api.get(f"{base}/inspections/{run}").json()["state"]
            if state in ("completed", "aborted", "failed", "needs_review"):
                break
            time.sleep(.1)
        rows = api.get(f"{base}/inspections/{run}/photos").json()["items"]
        assert len(rows) == 6, rows
        print(json.dumps(dict(project=project, model=MODEL, run=run,
                              verdicts=[row["verdict"] for row in rows])))


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
