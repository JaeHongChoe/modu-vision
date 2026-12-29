"""Synthetic inspected photos in the browser server's isolated store. Only inference is substituted."""
from contextlib import nullcontext
import io
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch
from uuid import uuid4


def seed(directory, kind="timing"):
    root = Path(directory).parent
    os.environ.update(VISION_AI_STUDIO_USER_DATA_DIR=str(root / "data"), MODU_FLOW_TEMPLATE_DIR=str(root / "flow"),
                      MODU_SPLIT_MANIFEST_DIR=str(root / "splits"), MODU_THUMBNAIL_CACHE_DIR=str(root / "thumb"))
    os.environ.pop("VISION_RESOURCE_LEASE_DB", None)
    from fastapi.testclient import TestClient
    from PIL import Image, ImageDraw
    from backend.main import create_app
    from backend.api.v2 import image_cache, routes, store
    from backend.tests.model_fixture import write_model
    from .evaluation_fixture import MODEL, evaluation
    from backend.tests.test_api_v2 import create
    from .evaluation_charts_fixture import project_of
    from backend.tests.test_crosscheck_verdict import goodbad, held_pass, terminal

    app = create_app(project_dir=directory)
    # The browser's server already holds this folder, and one folder has one server (backend/server_lock.py): this short
    # second one only writes what the test starts from.
    with patch("backend.server_lock.only_server", lambda folder: nullcontext()), TestClient(
            app, headers={"X-Vision-Token": app.state.api_token}) as api:
        model_id = "model" if kind == "timing" else MODEL
        name = "원본 확인 " + uuid4().hex[:8]
        if kind == "timing":
            pid, base, project = goodbad(app, api, name)
        else:
            pid = create(api, name, "detection" if kind == "patch" else kind)
            base = f"/api/v2/projects/{pid}"
            project = project_of(directory, pid)
            model_dir = Path(project["models_dir"]) / model_id
            write_model(model_dir, kind, **({"task": "detection"} if kind == "patch" else {}))
            if kind == "anomaly":
                result = evaluation("anomaly", "zero", model_id)
                (model_dir / "anomaly-results.json").write_text(json.dumps(result["photos"]))
            with store.transaction(project) as state:
                store.add_job(state, model_id, "training", last_state="done",
                              **(dict(frozenResults=result) if kind == "anomaly" else {}))

        def predict(request, project, model, data, name, **kwargs):
            if kind == "timing":
                return held_pass(name)
            hit = name != "sample-3.png"
            result = dict(verdict="REVIEW", modelId=model, score=.9 if hit else .3, threshold=.5,
                          width=2304, height=1152)
            region = dict(x=1092, y=516, w=120, h=120)
            if kind == "patch":
                candidate = dict(x=1092, y=516, width=120, height=120, area=14400, peakScore=.9)
                result.update(candidates=[candidate] if hit else [], scoreMap=[[1092, 516, 120, 120, result["score"]]])
            else:
                anomaly = kind == "anomaly"
                mask = Image.new("RGBA", (2304, 1152), (0, 145, 255, 76) if anomaly else (0, 0, 0, 0))
                if hit:
                    mask.paste((255, 0, 0, 200) if anomaly else (97, 53, 191, 155), (1092, 516, 1212, 636))
                key = image_cache.save_mask(store.v2_dir(project), model, mask)
                suffix = "heatmaps" if anomaly else "overlays"
                result["heatmapUrl" if anomaly else "overlayUrl"] = f"{base}/models/{model}/{suffix}/{key}"
                result["regions"] = [dict(region, confidence=.9)] if hit else []
            return result
        files = []
        for i in range(4):
            image = Image.new("RGB", (2304, 576), (145 + i, 146, 151))
            if kind != "timing":
                image = Image.new("RGB", (2304, 1152), (65 + i, 69, 77))
                draw = ImageDraw.Draw(image)
                draw.rounded_rectangle((190, 116, 2114, 1036), 106, fill="#babfbe", outline="#828886", width=14)
                for x in (324, 1980):
                    for y in (256, 896):
                        draw.ellipse((x-44, y-44, x+44, y+44), fill="#444949", outline="#dadfdf", width=6)
                if i != 3:
                    draw.line((1146, 570, 1158, 582), fill="#929898", width=5)
            out = io.BytesIO()
            image.save(out, "PNG")
            files.append(("files", (f"sample-{i}.png", out.getvalue(), "image/png")))
        with patch.object(routes, "_model", return_value={}), patch.object(
                routes, "_predict", side_effect=predict):
            sent = api.post(base + f"/models/{model_id}/inspections/upload", files=files)
            assert sent.status_code == 202, sent.text
            run = sent.json()["id"]
            assert terminal(api, base + "/inspections/" + run)["state"] in ("completed", "needs_review")
            rows = api.get(base + "/inspections/" + run + "/photos").json()["items"]
            assert not rows[0].get("processingError"), rows[0].get("processingError")
    return dict(project=pid, run=run)


if __name__ == "__main__":
    print(json.dumps(seed(*sys.argv[1:])))
