"""Direct TestClient measurement including persisted v2 proposals and precompute progress."""

import argparse
import json
import tempfile
import time
from pathlib import Path
from statistics import median
from fastapi.testclient import TestClient

from backend.main import create_app
from backend.tests.test_api_v2 import create, wait


def run(image, box):
    with tempfile.TemporaryDirectory() as folder:
        app = create_app(project_dir=str(Path(folder) / "projects"))
        with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
            pid = create(api, "스마트 라벨 실측", "detection")
            root = f"/api/v2/projects/{pid}"
            files = [("files", (image.name, image.read_bytes(), "image/jpeg"))]
            r = api.post(root + "/imports", files=files)
            r.raise_for_status()
            wait(api, pid, r.json()["id"])
            (photo,) = api.get(root + "/photos").json()["items"]
            r = api.post(root + "/smart-embedding-jobs")
            r.raise_for_status()
            jid = r.json()["id"]
            for _ in range(600):
                job = api.get(root + "/smart-embedding-jobs/" + jid).json()
                if job["state"] != "running":
                    break
                time.sleep(0.2)
            assert job["state"] == "done" and job["completed"] == 1, job
            x, y, r, b = box
            url = root + "/photos/" + photo["id"] + "/smart-proposal"
            stats = {}
            for name, body in [
                ("box", {"box": box}),
                ("point", {"positive": [[(x + r) / 2, (y + b) / 2]]}),
                ("tile", {"positive": [[(x + r) / 2, (y + b) / 2]], "tile": True}),
            ]:
                times = []
                for _ in range(6):
                    start = time.perf_counter()
                    response = api.post(url, json=body)
                    response.raise_for_status()
                    times.append(1000 * (time.perf_counter() - start))
                stats[name] = round(median(times[1:]), 1)
            result = api.post(
                url + "/" + response.json()["id"], json={"action": "reject"}
            )
            result.raise_for_status()
            assert api.get(url).json() is None
            print(
                json.dumps(
                    dict(
                        size=[photo["width"], photo["height"]],
                        medianHTTPms=stats,
                        precompute=job["state"],
                    )
                )
            )
    from backend.api.v2.smartlabel import shutdown

    shutdown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("image", type=Path)
    parser.add_argument("--box", type=float, nargs=4, required=True)
    args = parser.parse_args()
    run(args.image, args.box)
