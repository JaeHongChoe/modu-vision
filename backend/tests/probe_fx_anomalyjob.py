"""Temporary: how repeatable the trainings of two cases are on a hosted machine. Not part of the hand-in."""
import hashlib
import json
import os
from pathlib import Path
import sys
import time


def say(*parts):
    print("RESULT", *parts, flush=True)


def machine():
    text = Path("/proc/cpuinfo").read_text()
    name = next(l.split(":")[1].strip() for l in text.splitlines() if l.startswith("model name"))
    flags = next(l for l in text.splitlines() if l.startswith("flags")).split()
    memory = Path("/proc/meminfo").read_text().split()[1]
    say("machine", name, "cores", os.cpu_count(), "avx512f", "avx512f" in flags, "vnni", "avx512_vnni" in flags, "memKB", memory)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()[:10] if path.is_file() else None


def left(folder):
    """What the trainings below this folder answered on their validation photos: numbers and answers only."""
    for job in sorted(Path(folder).rglob("models/job_*")):
        for name in ("patch-results.json", "segmentation-results.json"):
            if (job / name).is_file():
                rows = [r for r in json.loads((job / name).read_text()) if r["split"] == "val"]
                say(name, digest(job / "patch.onnx") or digest(job / "segmenter.onnx"), "val",
                    [["defect" if r["defective"] else "good", round(r["score"], 4), r.get("verdictAtThreshold") or r.get("verdict")] for r in rows])
        log = job / "local_worker.log"
        if log.is_file():
            for line in log.read_text(errors="replace").splitlines():
                if "tells nothing apart" in line or "No round kept" in line:
                    say("log", line.split("apart:")[-1][-200:])


def boxes(folder, times):
    """A project of its own for every training."""
    for number in range(times):
        one = Path(folder) / str(number)
        one.mkdir(parents=True)
        _boxes(one, 1, number)


def _boxes(folder, times, project):
    from backend.tests.test_api_v2 import create
    from backend.tests.test_getitune_journey import live_daemon
    from backend.tests.training_end import told
    import io
    from PIL import Image
    import numpy as np

    def photo(i, defect):
        x0, y0 = 40 + (i % 5) * 6, 30 + (i % 4) * 4
        y, x = np.mgrid[0:96, 0:160]
        n = (x * 7 + y * 11 + i * 13) % 12
        disc = np.hypot(x - 80, y - 48) < 40
        im = np.where(disc[..., None], np.stack([150 + n, 155 + n, 157 + n], -1), np.stack([224 + n, 225 + n, 223 + n], -1))
        if defect:
            im[y0:y0 + 14, x0:x0 + 40] = (55, 43, 40)
        out = io.BytesIO()
        Image.fromarray(im.astype(np.uint8)).save(out, "PNG")
        return out.getvalue(), dict(x=x0, y=y0, w=40, h=14)

    def wait(api, base, job):
        while True:
            view = api.get(f"{base}/jobs/{job}").json()
            if view["state"] in ("done", "failed", "stopped"):
                return view
            time.sleep(1)

    with live_daemon(Path(folder)) as start:
        api, _ = start()
        pid = create(api, "probe", "detection")
        base = f"/api/v2/projects/{pid}"
        api.post(base + "/labels", json=dict(name="긁힘")).raise_for_status()
        made = {f"part-{i:03d}.png": photo(i, i < 112) for i in range(160)}
        names = list(made)
        for s in range(0, 160, 40):
            job = api.post(base + "/imports", files=[("files", (n, made[n][0], "image/png")) for n in names[s:s + 40]])
            job.raise_for_status()
            assert wait(api, base, job.json()["id"])["state"] == "done"
        for row in api.get(base + "/photos?limit=500").json()["items"]:
            i = int(row["name"][5:8])
            api.put(f"{base}/photos/{row['id']}/annotation", json=dict(revision=row["revision"], reviewed=True, boxes=(
                [dict(id=f"b-{i}", cls="긁힘", **made[row["name"]][1])] if i < 112 else []))).raise_for_status()
        for number in range(times):
            began = time.monotonic()
            job = api.post(base + "/training", json=dict(speed="fast", confirmations=["pretrained_required"]))
            job.raise_for_status()
            job = job.json()["id"]
            view = wait(api, base, job)
            seconds = round(time.monotonic() - began)
            root, = Path(folder).glob(f"projects/*/models/{job}")
            recipe = json.loads((root / "getitune-input.json").read_text())
            say("project", project, "training", number, view["state"], seconds, "s", "splits", view.get("splitCounts"), "weights", digest(root / "training.safetensors"),
                "epochs", recipe["epochs"], "seed", (recipe.get("advanced") or {}).get("seed"))
            meta = json.loads((root / "model_meta.json").read_text()) if (root / "model_meta.json").is_file() else {}
            say("  epochsRun", meta.get("epochsRun"), "confidence", meta.get("confidence"), "val", {k: round(v, 3) for k, v in (meta.get("validation_metrics") or {}).items() if "map" in k or "mar" in k or "f1" in k.lower()})
            for line in (root / "local_worker.log").read_text(errors="replace").splitlines():
                if "tells nothing apart" in line:
                    say("  log", line.split("apart:")[-1][-200:])
            order = [(Path(r[0]).name, r[2]) for r in recipe["rows"]]
            say("  order of the photos", hashlib.sha256(json.dumps([r[4] for r in recipe["rows"]]).encode()).hexdigest()[:10],
                "check failed", (root / "learning-check-failed").exists(), "rows", len(order))
            for name in root.glob("*.json"):
                try:
                    kept = json.loads(name.read_text())
                except ValueError:
                    continue
                kept = kept.get("validation") and kept or kept if isinstance(kept, dict) else {}
                if "validationScores" in kept and "confidenceThreshold" in kept:
                    say("  ", name.name, "cutoff", kept["confidenceThreshold"], "placed", (kept.get("validation") or kept).get("photosWithMatchedDefect"),
                        "defect", [[r[1] and round(r[1], 4), r[2] and round(r[2], 4)] for r in kept["validationScores"] if r[0]][:6],
                        "good", [[r[1] and round(r[1], 4), r[2] and round(r[2], 4)] for r in kept["validationScores"] if not r[0]][:8])
            for line in (root / "local_worker.log").read_text(errors="replace").splitlines():
                if "could not be checked" in line or "Error:" in line:
                    say("  log", line.rsplit("/", 1)[-1][-200:])
            if view["state"] != "done":
                say("  " + told(view))
                continue
            path = f"{base}/models/{job}/prelabel-calibration"
            for _ in range(60):  # the measurement of the new model holds the project for a moment
                asked = api.post(base + "/prelabel-jobs", json=dict(modelId=job, budget=None))
                if asked.status_code != 409:
                    break
                time.sleep(2)
            for _ in range(300):
                answer = api.get(path).json()
                if answer.get("status") == "ready" or asked.status_code >= 400:
                    break
                time.sleep(1)
            say("  budgets", asked.status_code, answer.get("status"), [[b["budget"], b["threshold"], b["pointingRecall"]] for b in answer.get("budgets", [])])


def synthetic(folder, times):
    """The case of the synthetic training: as it is (every picture shows the square), and with good photos that show none."""
    import io
    from PIL import Image
    from backend.tests.test_api_v2 import create, wait
    from backend.tests.test_api_v2_segmentation import sample
    from backend.tests.test_getitune_journey import live_daemon

    def files(clean):
        found = []
        for i in range(20):
            image, ann = sample(i)
            if i % 2:
                body = json.loads(ann[1][1])
                body["shapes"] = []
                ann = ("files", (ann[1][0], json.dumps(body), "application/json"))
                if clean:
                    out = io.BytesIO()
                    Image.new("RGB", (96, 96), (20 + i, 25, 25)).save(out, "PNG")
                    image = ("files", (image[1][0], out.getvalue(), "image/png"))
            found.extend((image, ann))
        return found

    with live_daemon(Path(folder)) as start:
        api, _ = start()
        for model, mode in (("patch_resnet18", "syntheticOnly"), ("segnext_t", "mixed")):
            for name, clean, epochs, again in (("as-is", False, 1, 2), ("clean", True, 1, 1), ("clean", True, 8, 1), ("as-is", False, 8, 1)):
                for number in range(times):
                    pid = create(api, f"{model} {name} {epochs} {number}", "segmentation")
                    base = f"/api/v2/projects/{pid}"
                    job = api.post(base + "/imports", files=files(clean))
                    assert wait(api, pid, job.json()["id"])["state"] == "done"
                    for _ in range(again):
                        began = time.monotonic()
                        job = api.post(base + "/training", json=dict(confirmations=["pretrained_required"], advanced=dict(
                            model=model, epochs=epochs, synthesis=dict(mode=mode, targetClass="pit", pasteFraction=float(mode == "mixed")))))
                        job.raise_for_status()
                        view = wait(api, pid, job.json()["id"], timeout=600)
                        root, = Path(folder).glob(f"projects/*/models/{job.json()['id']}")
                        rows = []
                        for result in ("patch-results.json", "segmentation-results.json"):
                            if (root / result).is_file():
                                rows = [r for r in json.loads((root / result).read_text()) if r["split"] == "val"]
                        recipe = json.loads((root / "getitune-input.json").read_text())
                        say(model, name, "epochs", epochs, "project", number, view["state"], (view.get("failure") or {}).get("code"),
                            round(time.monotonic() - began), "s order", hashlib.sha256(json.dumps([r[4] for r in recipe["rows"]]).encode()).hexdigest()[:6],
                            "model", digest(root / "training.safetensors") or digest(root / "patch.onnx"),
                            "defect", [round(r["score"], 3) for r in rows if r["defective"]], "good", [round(r["score"], 3) for r in rows if not r["defective"]])


if __name__ == "__main__":
    machine()
    if sys.argv[1] == "left":
        left(sys.argv[2])
    elif sys.argv[1] == "boxes":
        boxes(sys.argv[2], int(sys.argv[3]))
    elif sys.argv[1] == "synthetic":
        synthetic(sys.argv[2], int(sys.argv[3]))
