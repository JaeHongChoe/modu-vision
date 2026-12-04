"""Server-only robot probe of one-button training and the proposal review API."""

import argparse
import json
import os
from pathlib import Path

from backend.api.v2 import prelabel_metrics, store
from backend.tests.test_api_v2 import create, wait
from backend.tests.test_getitune_journey import live_daemon
from spikes.private_b_detection.run import photos, read_json


def run(data, evidence, work):
    rows = photos(data / "robot", read_json(data / "robot" / "meta.json"))
    scratch = []
    for path in sorted((evidence / "robot-tiny1-640").glob("fold*/pred-fold*.json")):
        for row in read_json(path):
            boxes = [dict(x=x, y=y, w=r-x, h=b-y, confidence=score)
                     for x, y, r, b, score in row["predictions"]]
            scratch.append((row["truth"], boxes, row["overflow"]))
    assert len(scratch) == 667
    replay = prelabel_metrics.calibrate(scratch)["budgets"][1]
    print("OOF replay", json.dumps(replay), flush=True)
    assert abs(replay["pointingRecall"] - 0.578) < 0.005

    with live_daemon(work) as start:
        api, _ = start("cuda:0", pretrained="1")
        project_id = create(api, "robot-proposal-probe", "detection")
        base = f"/api/v2/projects/{project_id}"
        root, = (work / "projects").glob(f"*-{project_id}")
        project = read_json(root / "project.json")
        with store.transaction(project) as state:
            state["labels"] = ["defect"]
            for i, row in enumerate(sorted(rows.values(), key=lambda image: (image.group, image.path))):
                pid = f"p_{i:032x}"
                file_name = str(i) + row.path.suffix
                os.link(row.path, store.photos_dir(project) / file_name)
                boxes = [dict(id=str(j), cls="defect", x=x, y=y, w=r-x, h=b-y)
                         for j, (x, y, r, b, _) in enumerate(row.boxes)]
                state["photos"][pid] = dict(name=file_name, file=file_name, label=None, split=None,
                    width=row.width, height=row.height, sha256=row.digest, added_at=i, groupKey=row.group,
                    revision=0, reviewed=True, boxes=boxes)
            store.add_job(state, "seed", "import", finalized=True, last_state="done", revision=1)
        response = api.post(base + "/training", json={})
        assert response.status_code == 202, response.text
        jid = response.json()["id"]
        active = wait(api, project_id, jid, timeout=240,
                      condition=lambda state: state["stage"] == "training")
        print("one-button training accepted", active["state"], active["stage"], flush=True)
        try:
            done = wait(api, project_id, jid, timeout=650)
        finally:
            if api.get(base + f"/jobs/{jid}").json()["state"] in ("running", "queued"):
                api.post(base + f"/jobs/{jid}/cancel").raise_for_status()
                wait(api, project_id, jid, timeout=90)
        assert done["state"] == "done", done
        model = api.get(base + "/models").json()["items"][0]
        sizing = model["trainingOptions"]["inputSizePolicy"]
        print("actual input-size policy", json.dumps(sizing), flush=True)
        assert sizing["inputSize"] == 640 and sizing["reason"] == "small_boxes"
        response = api.post(base + "/prelabel-jobs", json={"modelId": jid})
        assert response.status_code == 202, response.text
        report = wait(api, project_id, response.json()["id"], timeout=400)
        assert report["state"] == "done", report
        calibration = report["calibration"]
        print("fresh calibration", json.dumps(calibration["budgets"][1]),
              "photos", calibration["validationPhotos"], "truth", calibration["truthBoxes"], flush=True)
        photo_id, = [pid for pid, photo in store.read_state(project)["photos"].items()
                     if photo["split"] == "val"][:1]
        response = api.post(base + "/prelabel-jobs", json={"modelId": jid, "budget": 3, "photoIds": [photo_id]})
        assert response.status_code == 202, response.text
        assert wait(api, project_id, response.json()["id"])["state"] == "done"
        batch = api.get(base + f"/photos/{photo_id}/prelabel").json()["batch"]
        assert batch["threshold"] == calibration["budgets"][1]["threshold"]
        print("proposal job", len(batch["proposals"]), "boxes", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("data", "evidence", "work"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    args.work.mkdir(parents=True, exist_ok=False, mode=0o700)
    run(args.data, args.evidence, args.work)
