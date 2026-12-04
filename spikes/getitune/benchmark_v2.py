"""Run from the repository root as python -m spikes.getitune.benchmark_v2."""
import argparse
import io
import json
import os
from pathlib import Path
import time

from PIL import Image, ImageDraw
from backend.tests.test_api_v2 import create, wait
from backend.tests.test_getitune_journey import live_daemon


def image(index):
    canvas = Image.new("RGB", (640, 640), (48 + index % 80, 60, 64))
    draw = ImageDraw.Draw(canvas)
    x, y = 80 + index * 7 % 360, 80 + index * 11 % 360
    draw.rectangle((x, y, x + 96, y + 96), fill="red" if index % 2 else "blue")
    canvas.putpixel((0, 0), (index >> 8, index % 256, 0))
    stream = io.BytesIO()
    canvas.save(stream, "PNG")
    return stream.getvalue(), dict(id="one", cls="mark", x=x, y=y, w=96, h=96)


def prepare(api, task, count):
    project = create(api, f"{task}-{count}", task)
    base = f"/api/v2/projects/{project}"
    if task == "detection":
        api.post(base + "/labels", json={"name": "mark"}).raise_for_status()
    for offset in range(0, count, 100):
        files, paths = [], []
        for i in range(offset, min(offset + 100, count)):
            name = f"{i}.png"
            files.append(("files", (name, image(i)[0], "image/png")))
            paths.append(f"data/{'red' if i % 2 else 'blue'}/{name}")
        res = api.post(base + "/imports", files=files, data={"relativePaths": paths} if task == "classification" else {})
        res.raise_for_status()
        assert wait(api, project, res.json()["id"])["state"] == "done"
    counts = api.get(base + "/photos").json()["counts"]
    assert counts["total"] == count, counts
    if task == "detection":
        for photo in api.get(base + "/photos?limit=500").json()["items"]:
            i = int(Path(photo["name"]).stem)
            api.put(base + "/photos/" + photo["id"] + "/annotation",
                    json=dict(revision=0, reviewed=True, boxes=[image(i)[1]])).raise_for_status()
    return project


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("device")
    parser.add_argument("task")
    parser.add_argument("count", type=int)
    parser.add_argument("speeds", nargs="+")
    args = parser.parse_args()
    args.root.mkdir(parents=True, exist_ok=True)
    for key, folder in [("MODU_FLOW_TEMPLATE_DIR", "flows"), ("MODU_SPLIT_MANIFEST_DIR", "splits"),
                        ("MODU_THUMBNAIL_CACHE_DIR", "thumbnails")]:
        os.environ[key] = str(args.root / folder)
    os.environ.pop("VISION_RESOURCE_LEASE_DB", None)
    with live_daemon(args.root) as start:
        api, _ = start(args.device, os.getenv("MODU_GETITUNE_PRETRAINED", "0"))
        project_file = args.root / "project"
        if not project_file.exists():
            project_file.write_text(prepare(api, args.task, args.count), encoding="utf-8")
        project = project_file.read_text(encoding="utf-8")
        base = f"/api/v2/projects/{project}"
        for speed in args.speeds:
            begin = time.monotonic()
            response = api.post(base + "/training", json={"speed": speed})
            assert response.status_code == 202, response.text
            job = response.json()["id"]
            status = wait(api, project, job, timeout=14400)
            elapsed = time.monotonic() - begin
            assert status["state"] == "done", status
            model = base + "/models/" + job
            result = api.get(model + "/results")
            result.raise_for_status()
            prediction = api.post(model + "/predict", files={"file": ("unseen.png", image(1111)[0], "image/png")})
            prediction.raise_for_status()
            path, = args.root.glob(f"projects/*/models/{job}/model_meta.json")
            record = dict(device=args.device, task=args.task, count=args.count, speed=speed,
                          seconds=round(elapsed, 1), metadata=json.loads(path.read_text()),
                          result=result.json(), prediction=prediction.json())
            with (args.root / "results.jsonl").open("a", encoding="utf-8") as out:
                out.write(json.dumps(record) + "\n")
            print(args.device, args.task, args.count, speed, elapsed, flush=True)


if __name__ == "__main__":
    main()
