"""One inspection with an inspection region and five photos, for the one-by-one review: two photos of the same picture
that wait for a person, and three that the model rejected. Every file lies on its side and is shown upright by its EXIF
mark. Only inference is substituted.

  python -m web.e2e-http.review_walk_fixture PROJECTS
"""
from contextlib import nullcontext
import io
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch
from uuid import uuid4

REGION = dict(kind="rect", points=[[.1, .2], [.6, .9]])


def picture(shade):
    from PIL import Image, ImageDraw

    # Upright 400 x 600: a dark plate exactly where the region lies.
    upright = Image.new("RGB", (400, 600), (210, 210, shade))
    ImageDraw.Draw(upright).rectangle((40, 120, 239, 539), fill=(40, 40, 40))
    out, exif = io.BytesIO(), Image.Exif()
    exif[0x0112] = 6
    upright.transpose(Image.Transpose.ROTATE_90).save(out, "JPEG", quality=95, exif=exif)
    return out.getvalue()


def seed(directory):
    root = Path(directory).parent
    os.environ.update(VISION_AI_STUDIO_USER_DATA_DIR=str(root / "data"), MODU_FLOW_TEMPLATE_DIR=str(root / "flow"),
                      MODU_SPLIT_MANIFEST_DIR=str(root / "splits"), MODU_THUMBNAIL_CACHE_DIR=str(root / "thumb"))
    os.environ.pop("VISION_RESOURCE_LEASE_DB", None)
    from fastapi.testclient import TestClient
    from backend.main import create_app
    from backend.api.v2 import routes, store
    from backend.tests.model_fixture import write_model
    from backend.tests.test_api_v2 import create
    from backend.tests.test_crosscheck_verdict import terminal
    from .evaluation_charts_fixture import project_of
    from .evaluation_fixture import MODEL

    app = create_app(project_dir=directory)
    # The browser's server already holds this folder, and one folder has one server (backend/server_lock.py): this short
    # second one only writes what the test starts from.
    with patch("backend.server_lock.only_server", lambda folder: nullcontext()), TestClient(
            app, headers={"X-Vision-Token": app.state.api_token}) as api:
        pid = create(api, "이어서 확인 " + uuid4().hex[:8], "detection")
        base = f"/api/v2/projects/{pid}"
        project = project_of(directory, pid)
        write_model(Path(project["models_dir"]) / MODEL, "patch", task="detection")
        with store.transaction(project) as state:
            store.add_job(state, MODEL, "training", last_state="done")
            state["activeModelId"] = MODEL   # an inspection by another model is a trial: no pass of it is compared
        api.put(base + "/inspection-region", json=dict(expectedRevision=0, include=[REGION])).raise_for_status()

        def predict(request, project, model, data, name, **kwargs):
            asks = name.startswith("same")
            return dict(modelId=model, name=name, prediction=None if asks else "NG", threshold=.5, width=400, height=600,
                        verdict="REVIEW" if asks else "NG", reason="low_confidence" if asks else None,
                        confidence=.4 if asks else .9,
                        boxes=[dict(cls="defect", x=100, y=200, w=20, h=20, confidence=.4 if asks else .9)])
        files = [("files", (name, picture(shade), "image/jpeg")) for name, shade in (
            ("same-1.jpg", 100), ("same-2.jpg", 100), ("reject-1.jpg", 120), ("reject-2.jpg", 140), ("reject-3.jpg", 160))]
        with patch.object(routes, "_model", return_value=None), \
                patch.object(routes, "require_model_kind", return_value={}), \
                patch.object(routes, "_predict_model", side_effect=predict):
            sent = api.post(base + f"/models/{MODEL}/inspections/upload", files=files)
            assert sent.status_code == 202, sent.text
            run = sent.json()["id"]
            assert terminal(api, base + "/inspections/" + run)["state"] in ("completed", "needs_review")
        rows = api.get(base + "/inspections/" + run + "/photos").json()["items"]
        assert [row["verdict"] for row in rows] == ["REVIEW"] * 2 + ["NG"] * 3, rows
    return dict(project=pid, run=run)


if __name__ == "__main__":
    print(json.dumps(seed(*sys.argv[1:])))
