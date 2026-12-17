"""Measure the acceleration equivalence check on a generated dataset (no private photos).

Trains one model of the chosen task on generated photos (textured background; defect photos carry a dark scratch),
then runs the product's equivalence check (backend/api/v2/acceleration.py) for each requested runtime and times
the reference runtime on the same evaluation photos. Prints one JSON line per measurement with aggregate numbers
only. The generated photos are deterministic, so a run in a second environment (for example the GPU build of ONNX
Runtime) trains the same recipe on the same photos in its own new work folder:

    python -m scripts.rebuild.measure_acceleration --work <new folder> --task anomaly --runtime openvino
    MODU_PATCH_ORT_DEVICE=cuda:0 python -m scripts.rebuild.measure_acceleration --work <another new folder> --task anomaly \
        --runtime tensorrt
"""
import argparse
import io
import json
from pathlib import Path
import statistics
import time

import numpy as np
from PIL import Image, ImageDraw


def photo(index, defect, size):
    rng = np.random.default_rng(index)
    width, height = size
    base = rng.normal(128, 12, (height, width, 1)).clip(0, 255).astype(np.uint8).repeat(3, axis=2)
    image = Image.fromarray(base)
    if defect:
        draw = ImageDraw.Draw(image)
        x, y = int(rng.integers(width // 5, width * 4 // 5)), int(rng.integers(height // 5, height * 4 // 5))
        draw.line((x, y, x + width // 8, y + height // 10), fill=(25, 25, 25), width=max(3, width // 200))
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def wait(api, project, job, timeout=3600):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        view = api.get(f"/api/v2/projects/{project}/jobs/{job}").json()
        if view["state"] in ("done", "failed", "stopped"):
            return view
        time.sleep(2)
    raise TimeoutError(job)


def prepare(api, task, good, defect, size):
    project = api.post("/api/v2/projects", json={"name": "가속 측정", "task": task}).json()["id"]
    labels = ("good", "defect") if task == "anomaly" else ("OK", "NG")
    for label, count, flag in ((labels[0], good, False), (labels[1], defect, True)):
        for start in range(0, count, 20):
            files = [("files", (f"{label}-{i}.png", photo(i + (10_000 if flag else 0), flag, size), "image/png"))
                     for i in range(start, min(count, start + 20))]
            response = api.post(f"/api/v2/projects/{project}/imports", files=files, data={"label": label})
            response.raise_for_status()
            assert wait(api, project, response.json()["id"])["state"] == "done"
    started = api.post(f"/api/v2/projects/{project}/training", json={"speed": "fast"})
    started.raise_for_status()
    done = wait(api, project, started.json()["id"])
    assert done["state"] == "done", done
    return dict(project=project, model=done["modelId"], task=task, size=list(size))


def reference_timing(app, facts):
    """Per-photo time of the reference runtime on the evaluation photos, through the same verdict path."""
    from fastapi import Request
    from backend.api.routes_project import _load_project_unfenced
    from backend.api.v2 import acceleration, routes
    from backend.engine import inspection_session
    folder = next(d for d in Path(app.state.project_dir).iterdir()
                  if (d / "project.json").is_file() and _load_project_unfenced(d)["id"] == facts["project"])
    project = _load_project_unfenced(folder)
    request = Request(dict(type="http", app=app, path_params={"project_id": facts["project"]}))
    request.state.scoped_project = project
    _, photos = acceleration._photos(project, facts["model"])
    runtime = acceleration._runtime(project, facts["model"])
    times = []
    for index, item in enumerate(sorted(photos.values(), key=lambda p: p.get("file", ""))):
        data = acceleration._read(project, item)
        started = time.perf_counter()
        with inspection_session.forced("reference"):
            routes._predict(request, project, facts["model"], data, item.get("file", "photo"), runtime=runtime)
        if index:  # the first photo opens the session
            times.append((time.perf_counter() - started) * 1000)
    return dict(photos=len(times), medianMs=round(statistics.median(times), 2) if times else None)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--task", choices=("classification", "anomaly"), default="classification")
    parser.add_argument("--runtime", choices=("openvino", "tensorrt"), action="append", default=[])
    parser.add_argument("--good", type=int, default=60)
    parser.add_argument("--defect", type=int, default=30)
    parser.add_argument("--size", default="1280x960")
    args = parser.parse_args()
    args.work.mkdir(parents=True, exist_ok=False)
    from fastapi.testclient import TestClient
    from backend.engine import inspection_session
    from backend.main import create_app
    app = create_app(project_dir=str(args.work / "projects"))
    app.state.device_preference = "cpu"
    api = TestClient(app, headers={"X-Vision-Token": app.state.api_token})
    facts = prepare(api, args.task, args.good, args.defect, tuple(map(int, args.size.split("x"))))
    base = f"/api/v2/projects/{facts['project']}/models/{facts['model']}/acceleration"
    print(json.dumps(dict(kind="reference", task=facts["task"], runtime=inspection_session.reference_name(),
                          device=inspection_session.reference_device(), versions=inspection_session.versions(),
                          **reference_timing(app, facts)), ensure_ascii=False), flush=True)
    for runtime in args.runtime:
        report = api.post(base + "/checks", json={"runtime": runtime})
        report.raise_for_status()
        report = report.json()
        while report["state"] == "running":
            time.sleep(1)
            report = api.get(base + "/checks/" + report["id"]).json()
        keep = ("runtime", "state", "reasons", "split", "total", "counts", "maxPassShift", "maxAbsShift", "reference",
                "accelerated", "speedup", "referenceRuntime", "referenceDevice", "device", "versions", "photoSize")
        print(json.dumps(dict(kind="check", task=facts["task"], **{k: report.get(k) for k in keep}),
                         ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
