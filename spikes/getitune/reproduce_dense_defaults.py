"""Replay the demo's dense label imports and one-button training in an isolated installation."""
import json
import os
from pathlib import Path

from backend.tests.test_getitune_journey import live_daemon
from scripts.rebuild.seed_demo import private_data, upload, wait


class LocalAPI:
    def __init__(self, client):
        self.client = client

    def call(self, method, path, **kwargs):
        response = self.client.request(method, path, **kwargs)
        response.raise_for_status()
        return response.json()


def main():
    work = Path(os.environ["TMPDIR"]) / "dense-replay"
    work.mkdir(exist_ok=False)
    datasets = Path(os.environ["DENSE_DATASETS"])
    with live_daemon(work) as start:
        client, _ = start("cuda", pretrained="0")
        api = LocalAPI(client)
        for key, task, source in (("boxes", "detection", "private-b"),
                                  ("polygons", "segmentation", "private-a")):
            root = datasets / source
            rows, _ = private_data(root, key)
            project = api.call("POST", "/api/v2/projects", json=dict(name=task, task=task))
            base = "/api/v2/projects/" + project["id"]
            upload(api, base, key, rows, root)
            job = wait(api, base, api.call("POST", base + "/training", json={}))
            results = api.call("GET", base + "/models/" + job["modelId"] + "/results")
            (work / (task + ".json")).write_text(json.dumps(results), encoding="utf-8")
            if task == "detection":
                print(task, job["elapsedSeconds"], results["photosWithMatchedDefect"],
                      "/", results["defectivePhotos"], "matched photos", flush=True)
            else:
                for split in ("val", "test"):
                    values = [v for r in results["photos"] if r["split"] == split
                              for v in r["perClass"].values()]
                    print(task, job["elapsedSeconds"], split,
                          {k: sum(v[k] for v in values) for k in ("found", "missed", "false")},
                          flush=True)


if __name__ == "__main__":
    main()
