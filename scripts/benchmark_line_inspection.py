"""Measure authenticated line calls and folder-watch backlog on copies of trained fixtures."""
import argparse
import io
import json
import os
from pathlib import Path
import shutil
import statistics
import time
from unittest.mock import patch

import numpy as np
from PIL import Image
from fastapi.testclient import TestClient

from backend.team_server import make_app
from backend.api.v2 import line_keys


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("artifacts", type=Path, nargs="+", help="ONNX graph in a model directory of a saved v2 project")
    parser.add_argument("--work", type=Path, required=True, help="unused temporary directory")
    args = parser.parse_args()
    args.work.mkdir()
    projects = args.work / "projects"
    projects.mkdir()
    images = []
    for i in range(12):
        a = np.random.default_rng(i).integers(0, 256, (768,1024,3), dtype=np.uint8)
        dest = io.BytesIO()
        Image.fromarray(a).save(dest, "JPEG", quality=85)
        images.append(dest.getvalue())
    folders = args.work / "folders.json"
    os.environ["MODU_INSPECTION_FOLDERS"] = str(folders)
    (args.work / "web" / "assets").mkdir(parents=True)
    app = make_app(args.work, args.work / "web", "https://bench.test")
    # The copies have exported model files and project catalogs. Their original
    # training ledger belongs to the fixture installation.
    with TestClient(app,base_url="https://bench.test") as api, patch(
        "backend.api.v2.routes._training_view", return_value={"state":"done"}):
        seen = set()
        for graph in args.artifacts:
            if graph.name in seen:
                continue
            seen.add(graph.name)
            project = graph.parents[2]
            target = projects / project.name
            if not target.exists():
                shutil.copytree(project,target,ignore=shutil.ignore_patterns("inspections","line-decisions.sqlite"))
            pid = json.loads((target / "project.json").read_text(encoding="utf-8"))["id"]
            mid = graph.parent.name
            base = f"/api/v2/projects/{pid}"
            admin = {"X-Vision-Token":app.state.core.state.api_token}
            key = line_keys.issue(projects,pid,"benchmark")
            line = {"Authorization":"Bearer "+key["key"]}
            times = []
            for i, data in enumerate(images):
                then = time.perf_counter()
                r = api.post(base+f"/models/{mid}/infer?timeoutSeconds=30",headers=line,
                             files={"file":(f"{i}.jpg",data,"image/jpeg")})
                r.raise_for_status()
                item = r.json()
                if not item["policyVersion"] or item["reasons"][0] in ("processing_failed","engine_error"):
                    raise RuntimeError(item)
                if i:
                    times.append(time.perf_counter()-then)
            folder = args.work / graph.stem
            folder.mkdir()
            folders.write_text(json.dumps({"input":{"bench":str(folder)}}),encoding="utf-8")
            response = api.post(base+f"/models/{mid}/inspections/watch",headers=admin,
                                json={"folder":"bench","quietSeconds":0.1})
            response.raise_for_status()
            run = base+"/inspections/"+response.json()["id"]
            then = time.perf_counter()
            for i, data in enumerate(images):
                (folder/f"{i}.jpg").write_bytes(data)
            while True:
                status = api.get(run,headers=admin).json()
                if status["processed"] == len(images):
                    break
                if time.perf_counter() - then > 120 or status["state"] == "failed":
                    raise RuntimeError(status)
                time.sleep(.05)
            elapsed = time.perf_counter()-then
            api.post(run+"/cancel",headers=admin).raise_for_status()
            rows = api.get(run+"/photos",headers=admin).json()["items"]
            if any(row.get("processingError") for row in rows):
                raise RuntimeError([(r["name"],r.get("processingError")) for r in rows])
            print(graph.name, "photos/s",round(len(images)/elapsed,2),"p50_ms",round(statistics.median(times)*1000,1),
                  "p95_ms",round(float(np.percentile(times,95))*1000,1), flush=True)


if __name__ == "__main__":
    main()
