"""Reference per-photo inspection times for the manual (docs/manual/limits.md).

Starts an isolated backend daemon in a temporary folder, trains each task's product default model on synthetic photos
(fast speed, no pretrained weights: the architecture, input size and runtime decide the time, not the quality), lets
the server measure the model after training (backend/api/v2/model_timing.py) and measures it once more explicitly.
Prints one JSON line per task and a Markdown table. Only aggregate numbers leave this script; the synthetic photos stay
in the temporary folder, which is removed at the end.

  MODU_GETITUNE_PYTHON=... MODU_ANOMALY_PYTHON=... MODU_ANOMALY_WEIGHTS=... \
    python scripts/rebuild/measure_model_timing.py [--device cpu|cuda:N] [--width 1280 --height 960]
"""
from __future__ import annotations

import argparse
import io
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import time
import uuid

import numpy as np
from PIL import Image, ImageDraw
import requests

ROOT = Path(__file__).resolve().parents[2]


class Client(requests.Session):
    base = ""

    def request(self, method, url, **kwargs):
        kwargs.setdefault("timeout", 120)
        return super().request(method, self.base + url, **kwargs)


def start(folder: Path, device: str, train_device: str) -> tuple[Client, subprocess.Popen]:
    token = uuid.uuid4().hex
    env = dict(os.environ, VISION_AI_STUDIO_API_TOKEN=token, VISION_AI_STUDIO_USER_DATA_DIR=str(folder / "data"),
               MODU_V2_TRAINING_PROFILE="product", MODU_GETITUNE_PRETRAINED="0", MODU_PATCH_ORT_DEVICE=device)
    log = folder / "server.log"
    with log.open("wb") as output:
        child = subprocess.Popen([sys.executable, "-m", "backend.main", "--project-dir", str(folder / "projects"),
                                  "--port", "0", "--device", train_device], cwd=ROOT, env=env, stdout=output,
                                 stderr=subprocess.STDOUT)
    for _ in range(480):
        text = log.read_text(encoding="utf-8", errors="replace")
        if child.poll() is not None:
            raise RuntimeError(text[-4000:])
        if "Application startup complete" in text:
            port = next(line.split("=")[1] for line in text.splitlines() if line.startswith("VISION_AI_STUDIO_PORT="))
            client = Client()
            client.base = f"http://127.0.0.1:{port}/api/v2"
            client.headers["X-Vision-Token"] = token
            return client, child
        time.sleep(0.25)
    child.terminate()
    raise RuntimeError("server did not start")


def photo(width: int, height: int, seed: int, mark: list[tuple[int, int]] | None = None) -> Image.Image:
    """A textured synthetic part photo (noise and gradients, so decoding costs what a camera JPEG costs)."""
    rng = np.random.default_rng(seed)
    base = np.linspace(60, 160, width, dtype=np.float32)[None, :, None].repeat(height, 0).repeat(3, 2)
    pixels = np.clip(base + rng.normal(0, 18, (height, width, 3)), 0, 255).astype(np.uint8)
    image = Image.fromarray(pixels)
    if mark:
        ImageDraw.Draw(image).polygon(mark, fill=(220, 40, 30))
    return image


def jpeg(image: Image.Image) -> bytes:
    out = io.BytesIO()
    image.save(out, "JPEG", quality=90)
    return out.getvalue()


def box(width: int, height: int, seed: int) -> tuple[int, int, int, int]:
    rnd = random.Random(seed)
    w, h = width // 8, height // 8
    return rnd.randrange(0, width - w), rnd.randrange(0, height - h), w, h


def wait(api: Client, project: str, job: str, timeout: float = 3600) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        view = api.get(f"/projects/{project}/jobs/{job}").json()
        if view.get("state") in ("done", "failed", "stopped"):
            return view
        time.sleep(2)
    raise TimeoutError(job)


def create(api: Client, name: str, task: str) -> str:
    response = api.post("/projects", json={"name": name, "task": task})
    response.raise_for_status()
    return response.json()["id"]


def imported(api: Client, project: str, files, data=None) -> None:
    response = api.post(f"/projects/{project}/imports", files=files, data=data or {})
    response.raise_for_status()
    assert wait(api, project, response.json()["id"])["state"] == "done"


def classification(api: Client, size, labels: list[str], per_label: int) -> str:
    project = create(api, f"분류 {len(labels)}", "classification")
    files, paths = [], []
    for li, label in enumerate(labels):
        for i in range(per_label):
            seed = li * 1000 + i
            x, y, w, h = box(*size, seed)
            mark = [(x, y), (x + w, y), (x + w, y + h)] if li else None
            files.append(("files", (f"{label}-{i}.jpg", jpeg(photo(*size, seed, mark)), "image/jpeg")))
            paths.append(f"data/{label}/{label}-{i}.jpg")
    imported(api, project, files, {"relativePaths": paths})
    if len(labels) == 2:
        seen = api.get(f"/projects/{project}").headers["etag"]
        api.patch(f"/projects/{project}", headers={"If-Match": seen},
                  json={"normalLabel": labels[0]}).raise_for_status()
    return project


def detection(api: Client, size, count: int) -> str:
    project = create(api, "검출", "detection")
    api.post(f"/projects/{project}/labels", json={"name": "pit"}).raise_for_status()
    files = [("files", (f"{i}.jpg", jpeg(photo(*size, 5000 + i)), "image/jpeg")) for i in range(count)]
    imported(api, project, files)
    for i, item in enumerate(api.get(f"/projects/{project}/photos").json()["items"]):
        x, y, w, h = box(*size, 7000 + i)
        body = dict(revision=0, reviewed=True, boxes=[dict(id="one", cls="pit", x=x, y=y, w=w, h=h)] if i % 4 else [])
        api.put(f"/projects/{project}/photos/{item['id']}/annotation", json=body).raise_for_status()
    return project


def segmentation(api: Client, size, count: int) -> str:
    project = create(api, "분할", "segmentation")
    files = []
    for i in range(count):
        x, y, w, h = box(*size, 9000 + i)
        points = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
        files.append(("files", (f"{i}.jpg", jpeg(photo(*size, 9000 + i, points)), "image/jpeg")))
        label = dict(imageWidth=size[0], imageHeight=size[1], imagePath=f"{i}.jpg",
                     shapes=[dict(label="pit", points=points, shape_type="polygon")])
        files.append(("files", (f"{i}.json", json.dumps(label), "application/json")))
    imported(api, project, files)
    return project


def anomaly(api: Client, size, count: int) -> str:
    project = create(api, "정상 기준", "anomaly")
    files = [("files", (f"g{i}.jpg", jpeg(photo(*size, 11000 + i)), "image/jpeg")) for i in range(count)]
    imported(api, project, files, {"label": "good"})
    return project


def measured(api: Client, project: str, model: str) -> dict:
    path = f"/projects/{project}/models/{model}/timing"
    deadline = time.monotonic() + 600
    while time.monotonic() < deadline:  # the server measures every new model by itself first
        status = api.get(path).json()
        if not status["measuring"] and (status["timing"] or not status["measurable"]):
            break
        time.sleep(2)
    if not status["measurable"]:
        return dict(status=status)
    again = api.post(path, timeout=300)
    again.raise_for_status()
    return dict(status=again.json(), automatic=status["timing"])


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--device", default="cpu", help="inspection device (MODU_PATCH_ORT_DEVICE)")
    parser.add_argument("--train-device", default="cpu", help="training device (the time is measured on --device)")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=960)
    parser.add_argument("--tasks", default="goodbad,kinds,detection,segmentation,anomaly")
    args = parser.parse_args(argv)
    size = (args.width, args.height)
    makers = {
        "goodbad": lambda api: classification(api, size, ["OK", "NG"], 20),
        "kinds": lambda api: classification(api, size, ["bolt", "nut", "washer"], 14),
        "detection": lambda api: detection(api, size, 40),
        "segmentation": lambda api: segmentation(api, size, 40),
        "anomaly": lambda api: anomaly(api, size, 40),
    }
    rows = []
    with tempfile.TemporaryDirectory(prefix="mv-timing-") as tmp:
        api, child = start(Path(tmp), args.device, args.train_device)
        try:
            for task in args.tasks.split(","):
                project = makers[task](api)
                started = api.post(f"/projects/{project}/training", json={"speed": "fast"})
                if started.status_code != 202:
                    rows.append(dict(task=task, error=started.json().get("code", started.status_code)))
                    print(json.dumps(rows[-1], ensure_ascii=False), flush=True)
                    continue
                done = wait(api, project, started.json()["id"])
                if done["state"] != "done":
                    rows.append(dict(task=task, error=done.get("failureCause") or done.get("error")))
                    print(json.dumps(rows[-1], ensure_ascii=False), flush=True)
                    continue
                model = done.get("modelId") or started.json()["id"]
                recipe = api.get(f"/projects/{project}/models").json()["items"][0].get("model")
                result = measured(api, project, model)
                timing = result["status"].get("timing")
                row = dict(task=task, recipe=recipe, automatic=bool(result.get("automatic")))
                if timing:
                    row.update({k: timing[k] for k in ("medianMs", "p95Ms", "minMs", "maxMs", "photos", "warmup",
                                                       "inputSize", "photoSize", "device", "runtime", "serverLoad")})
                else:
                    row.update(reason=result["status"].get("reason"))
                rows.append(row)
                print(json.dumps(row, ensure_ascii=False), flush=True)
        finally:
            child.terminate()
            child.wait(timeout=60)
    print("\n| 과제 | 기본 모델 | 장치 | 사진 크기 | 모델 입력 | 중앙값 | 95% | 잰 사진 |")
    print("|---|---|---|---|---|---|---|---|")
    for row in rows:
        if "medianMs" not in row:
            print(f"| {row['task']} | {row.get('recipe', '')} | – | – | – | 잴 수 없음 ({row.get('reason') or row.get('error')}) | | |")
            continue
        device = row["device"]
        name = f"{device['kind'].upper()} {device.get('name') or ''}".strip()
        if device.get("threads"):
            name += f" ({device['threads']}스레드)"
        size_text = f"{row['photoSize']['width']}×{row['photoSize']['height']}"
        inputs = "×".join(map(str, row["inputSize"] or [])) or "–"
        print(f"| {row['task']} | {row['recipe']} | {name} | {size_text} | {inputs} | {row['medianMs']:.1f} ms | "
              f"{row['p95Ms']:.1f} ms | {row['photos']}장 |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
