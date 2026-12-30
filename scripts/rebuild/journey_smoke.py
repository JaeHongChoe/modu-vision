"""Run against an isolated backend.main daemon. See docs/rebuild/api-journey.md (old routes) and
docs/rebuild/api-v2.md (--v2)."""
import argparse
import hashlib
import io
import json
import os
import sys
import time
import uuid
import zipfile
from pathlib import Path

import requests
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend import release_gate


def check(condition, message):
    if not condition:
        raise RuntimeError(str(message))


def dataset(probe=False):
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as z:
        for label in (["new"] if probe else ["NG", "OK"]):
            for i in range(1 if probe else 8):
                # Identical class distributions deliberately exercise wrong-photo review.
                shade = 170 if probe else 20 + 10 * i
                img = Image.new("RGB", (64, 64), (shade, 120, 60))
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                z.writestr(f"{label}/{label}-{i}.png", buf.getvalue())
    return archive.getvalue()


class Journey:
    def __init__(self, url):
        self.url = url.rstrip("/")
        self.http = requests.Session()
        self.http.headers["X-Vision-Token"] = os.environ["VISION_AI_STUDIO_API_TOKEN"]

    def call(self, method, path, **kwargs):
        started = time.monotonic()
        r = self.http.request(method, self.url + path, timeout=120, allow_redirects=False, **kwargs)
        print(f"{method} {r.request.path_url} {r.status_code} {time.monotonic()-started:.3f}s", flush=True)
        check(200 <= r.status_code < 300, r.text[:4000])
        return r.json()

    def upload(self, data):
        path = "/api/artifacts/uploads"
        u = self.call("POST", path, json=dict(kind="source", size_bytes=len(data),
                      sha256=hashlib.sha256(data).hexdigest()))["upload"]
        path += "/" + u["id"]
        self.call("PUT", path, params={"offset": 0}, data=data,
                  headers={"Content-Type": "application/octet-stream"})
        ref = self.call("POST", path + "/complete")["artifact_ref"]
        path = "/api/dataset/imports"
        job = self.call("POST", path + "/archive", json=dict(artifact=ref, task="classification"))
        for _ in range(60):
            job = self.call("GET", path + "/" + job["job_id"])
            if job["state"] == "completed":
                return job["source"]["root"]
            check(job["state"] in {"accepted", "running", "queued"}, job)
            time.sleep(1)
        raise TimeoutError(job)

    def train(self, source, cancel=False):
        cfg = dict(backbone="resnet18", pretrained=False, image_size=64, batch_size=4,
                   num_workers=0, epochs=100 if cancel else 1)
        job = self.call("POST", "/api/training/start", json=dict(dataset_path=source,
                        task="classification", preset="fast", device="cpu", config_overrides=cfg))
        jid = job["job_id"]
        sent = False
        for _ in range(120):
            s = self.call("GET", "/api/training/status", params=dict(job_id=jid))
            print(" ", s["status"], "epoch", s["current_epoch"])
            if cancel and not sent and s["status"] == "running" and s["current_epoch"] >= 1:
                self.call("POST", "/api/training/stop", json=dict(job_id=jid))
                sent = True
            if s["status"] in {"completed", "aborted", "cancelled", "stopped", "failed"}:
                break
            time.sleep(2)
        if not cancel:
            check(s["status"] == "completed", s)
            return jid
        check(sent and s["status"] in {"aborted", "cancelled", "stopped"}, s)
        for _ in range(15):
            rows = self.call("GET", "/api/training/jobs")["jobs"]
            proof = next(r["observation"]["cancel"] for r in rows if r["job_id"] == jid)
            if proof["complete"] and proof["exit_confirmed"] and proof["reservation_released"]:
                print("cancel", json.dumps(proof))
                return
            time.sleep(1)
        raise RuntimeError(proof)

    def run(self):
        health = self.call("GET", "/health")
        check(health["device"] == "cpu", health)
        p = self.call("POST", "/api/project/create", json=dict(name="journey-" + uuid.uuid4().hex[:8]))
        self.http.headers["X-Vision-Project"] = p["id"]
        ctx = self.call("GET", "/api/context")["project_context"]
        check(ctx["project_id"] == p["id"], ctx)
        self.http.headers["X-Vision-Context"] = json.dumps(ctx)
        src = self.upload(dataset())
        self.call("PUT", "/api/project/update", json=dict(source_dataset_dir=src))
        split = self.call("POST", "/api/dataset/split", json=dict(folder_path=src, task="classification",
                                                                  train_ratio=0.75, seed=42))
        rows = self.call("GET", "/api/dataset/images", params=dict(folder_path=src, task="classification"))["items"]
        val = {r["file_path"] for r in rows if r["split"] == "val"}
        print("split", split["split"])
        check(len(rows) == 16 and len(val) == 4 and {r["label"] for r in rows} == {"OK", "NG"}, rows)
        jid = self.train(src)
        result = self.call("GET", "/api/evaluation/results", params=dict(job_id=jid, source_dataset_path=src))
        preds = result["test_predictions"]
        check(result["job_id"] == jid and result["metrics"]["evaluated_split"] == "val", result["metrics"])
        check(len(preds) == len(val) and {r["file_path"] for r in preds} == val, preds)
        print("validation", sum(r["is_correct"] for r in preds), "/", len(preds), "correct")
        print("validation errors", [(r["file_name"], r["ground_truth"], r["predicted_class"]) for r in preds if not r["is_correct"]])
        probe = self.upload(dataset(probe=True))
        template = self.call("GET", "/api/flowchart/templates/single-segmentation",
                             params=dict(inspection_task="classification", job_id=jid))
        result = self.call("POST", "/api/flowchart/run", json=dict(pipeline=template,
                           image_path=str(Path(probe) / "new/new-0.png"), image_id="new-0",
                           execution_target="local", device="cpu"))
        labels = [crop["predicted_class"] for crop in result["crops"]]
        check(len(labels) == 1 and labels[0] in {"NG", "OK"}, labels)
        print("prediction", labels[0], "verdict", result["final_verdict"], "device", result["execution_device"])
        check(result["execution_device"] == "cpu", list(result))
        self.train(src, cancel=True)


def folder_drop(probe=False):
    """The same 16 PNGs as dataset(), as a browser folder drop: files with their relative paths."""
    with zipfile.ZipFile(io.BytesIO(dataset(probe))) as z:
        return [(name, z.read(name)) for name in sorted(z.namelist())]


class JourneyV2(Journey):
    """Run the product classification journey on a CPU server with MODU_GETITUNE_PYTHON configured."""

    def call(self, method, path, expect=None, **kwargs):
        started = time.monotonic()
        r = self.http.request(method, self.url + path, timeout=120, allow_redirects=False, **kwargs)
        print(f"{method} {r.request.path_url} {r.status_code} {time.monotonic()-started:.3f}s", flush=True)
        if expect is not None:
            check(r.status_code == expect, r.text[:4000])
            return r.json()
        check(200 <= r.status_code < 300, r.text[:4000])
        return r.json() if r.content else None

    def wait(self, base, job_id, until=("done", "failed", "stopped"), condition=None, limit=300):
        for _ in range(limit):
            job = self.call("GET", f"{base}/jobs/{job_id}")
            print(" ", job["kind"], job["state"], job.get("stage"), "epoch", job.get("epoch"),
                  "elapsed", job.get("elapsedSeconds"))
            if job["state"] in until or (condition and condition(job)):
                return job
            time.sleep(1)
        raise TimeoutError(job)

    def run(self):
        health = self.call("GET", "/health")
        p = self.call("POST", "/api/v2/projects", json=dict(name="journey-" + uuid.uuid4().hex[:8], variant="goodbad",
                                                             normalLabel="OK"))
        check(p["variant"] == "goodbad" and p["normalLabel"] == "OK" and p["reviewThreshold"] == 0.6, p)
        base = f"/api/v2/projects/{p['id']}"
        drop = folder_drop()
        upload = dict(files=[("files", (Path(name).name, data, "image/png")) for name, data in drop],
                      data={"relativePaths": [name for name, _ in drop]}, headers={"Idempotency-Key": "drop-" + p["id"]})
        job = self.call("POST", f"{base}/imports", **upload)
        resent = self.call("POST", f"{base}/imports", **upload)  # a resend of the same request adds nothing
        print("resend", resent["id"] == job["id"], "idempotentReplay", resent["idempotentReplay"])
        check(resent["id"] == job["id"] and resent["idempotentReplay"], resent)
        check(self.wait(base, job["id"])["state"] == "done", job)
        photos = self.call("GET", f"{base}/photos")
        print("counts", json.dumps(photos["counts"], ensure_ascii=False))
        rows = photos["items"]
        check(len(rows) == 16 and {r["label"] for r in rows} == {"OK", "NG"}, rows)
        # No server path: the only slash-led strings are the facade's own URLs.
        check(all(not isinstance(v, str) or "/" not in v or v.startswith("/api/v2/") for r in rows for v in r.values()), rows)
        moved = self.call("PATCH", f"{base}/photos/{rows[0]['id']}", json=dict(label="NG"))
        check(moved["photo"]["label"] == "NG", moved)
        self.call("PATCH", f"{base}/photos/{rows[0]['id']}", json=dict(label="OK"))
        thumb = self.http.get(self.url + rows[0]["thumbnailUrl"], timeout=30)
        print("thumbnail", thumb.status_code, thumb.headers.get("content-type"), len(thumb.content), "bytes")
        started = self.call("POST", f"{base}/training", json=dict(speed="fast"))
        done = self.wait(base, started["id"])
        check(done["state"] == "done" and done["device"] == "cpu", done)
        print("times", done["startedAt"], done["finishedAt"], done["elapsedSeconds"], "s")
        result = self.call("GET", f"{base}/models/{done['modelId']}/results")
        print("results", result["split"], "usedForSelection", result["usedForSelection"],
              result["correct"], "/", result["total"], "correct")
        print("mistakes", [(m["name"], m["truth"], m["prediction"], m["confidence"]) for m in result["mistakes"]])
        val = {r["id"] for r in self.call("GET", f"{base}/photos")["items"] if r["split"] == "val"}
        check(result["total"] == len(val) and all(m["photo"]["id"] in val for m in result["mistakes"]), result)
        name, data = folder_drop(probe=True)[0]
        judged = self.call("POST", f"{base}/models/{done['modelId']}/predict", files={"file": (Path(name).name, data, "image/png")})
        print("line", release_gate.line(), "automatic pass", release_gate.automatic_pass())
        print("prediction", judged["prediction"], "confidence", judged["confidence"], "verdict", judged["verdict"],
              "reason", judged.get("reason"))
        expected = "REVIEW" if judged["confidence"] < 0.6 else ("OK" if judged["prediction"] == "OK" else "NG")
        # A single prediction is independent of the line switch. Even an open release needs
        # enough independent test defects, which this small training set cannot supply.
        if expected == "OK" and (not release_gate.automatic_pass() or judged.get("reason") == "pass_candidate_held"):
            expected = "REVIEW"
            check(judged.get("reason") == "pass_candidate_held", judged)
        check(judged["verdict"] == expected, judged)
        # A pass is never made easier by a change of the project; a stricter value is stored.
        self.call("PATCH", base, json=dict(reviewThreshold=0), expect=422)
        self.call("PATCH", base, json=dict(reviewThreshold=1))
        judged = self.call("POST", f"{base}/models/{done['modelId']}/predict", files={"file": (Path(name).name, data, "image/png")})
        print("reviewThreshold 1: prediction", judged["prediction"], "verdict", judged["verdict"])
        check(judged["verdict"] == "REVIEW" or judged["confidence"] >= 1, judged)
        second = self.call("POST", f"{base}/training", json=dict(speed="precise"))
        self.wait(base, second["id"], condition=lambda j: j["state"] == "running" and (j.get("epoch") or 0) >= 1)
        self.call("POST", f"{base}/training", json={}, expect=409)
        stopping = self.call("POST", f"{base}/jobs/{second['id']}/cancel")
        print("cancel requested", stopping["state"], json.dumps(stopping["cancel"]))
        check(stopping["state"] == "stopping", stopping)
        final = self.wait(base, second["id"])
        print("cancel", final["state"], json.dumps(final["cancel"]))
        check(final["state"] == "stopped" and final["cancel"]["exitConfirmed"] and final["cancel"]["reservationReleased"], final)
        self.call("GET", f"/api/v2/projects/{p['id']}/models/{second['id']}/results", expect=409)
        self.call("GET", "/api/v2/projects/00000000/photos", expect=404)
        self.three_kinds()

    def three_kinds(self):
        """A three-label project with no normal class: predict answers the top label and verdict null. The drop has
        a wrapper folder with a stray .DS_Store and memo beside the label folders."""
        p = self.call("POST", "/api/v2/projects", json=dict(name="kinds-" + uuid.uuid4().hex[:8], variant="kinds"))
        base = f"/api/v2/projects/{p['id']}"
        files, paths = [], []
        for k, label in enumerate(("나사", "너트", "와셔")):
            for i in range(4):
                img = Image.new("RGB", (64, 64), (60 + 60 * k, 120, 60 + 10 * i))
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                files.append(("files", (f"{label}-{i}.png", buf.getvalue(), "image/png")))
                paths.append(f"부품/{label}/{label}-{i}.png")
        files += [("files", (".DS_Store", b"\0", "application/octet-stream")), ("files", ("memo.txt", b"memo", "text/plain"))]
        paths += ["부품/.DS_Store", "부품/memo.txt"]
        job = self.call("POST", f"{base}/imports", files=files, data={"relativePaths": paths})
        print("skipped", job["import"]["skipped"])
        self.wait(base, job["id"])
        counts = self.call("GET", f"{base}/photos")["counts"]
        print("counts", json.dumps(counts, ensure_ascii=False))
        check(counts["labels"] == {"나사": 4, "너트": 4, "와셔": 4}, counts)
        self.call("POST", f"{base}/labels", json=dict(name="볼트"))
        self.call("DELETE", f"{base}/labels/" + requests.utils.quote("볼트"))
        done = self.wait(base, self.call("POST", f"{base}/training", json={})["id"])
        check(done["state"] == "done", done)
        result = self.call("GET", f"{base}/models/{done['modelId']}/results")
        print("results", result["correct"], "/", result["total"], "correct", "stale", result["stale"])
        judged = self.call("POST", f"{base}/models/{done['modelId']}/predict",
                           files={"file": ("new.png", files[0][1][1], "image/png")})
        print("prediction", judged["prediction"], "confidence", judged["confidence"], "verdict", judged["verdict"])
        check(judged["prediction"] in {"나사", "너트", "와셔"} and judged["verdict"] is None, judged)
        renamed = self.call("PATCH", base, json=dict(name="부품 종류"))
        check(renamed["name"] == "부품 종류", renamed)
        removed = self.call("DELETE", base)
        print("deleted", json.dumps(removed, ensure_ascii=False))
        check(removed["complete"] and not removed["recoverable"] and removed["removed"]["photos"] == 12, removed)
        self.call("GET", base, expect=404)



class JourneyDetection(JourneyV2):
    def run(self):
        project = self.call("POST", "/api/v2/projects", json=dict(name="boxes-"+uuid.uuid4().hex[:8], task="detection"))
        base = "/api/v2/projects/" + project["id"]
        files = []
        for i in range(12):
            image = Image.new("RGB", (321+i, 173), (80+i, 110, 60))
            buf = io.BytesIO()
            image.save(buf, "PNG")
            files.append(("files", (f"sample-{i}.png", buf.getvalue(), "image/png")))
        self.call("POST", base+"/labels", json=dict(name="scratch"))
        job = self.call("POST", base+"/imports", files=files)
        check(self.wait(base, job["id"])["state"] == "done", job)
        for i, p in enumerate(self.call("GET", base+"/photos")["items"]):
            box = dict(id="1", cls="scratch", x=75, y=43, w=44, h=20)
            body = dict(revision=p["revision"], reviewed=True, boxes=[box] if i % 4 else [])
            update = self.call("PUT", base+"/photos/"+p["id"]+"/annotation", json=body)
        print("reviewed", update["counts"]["reviewed"], "boxes", update["counts"]["boxesPerClass"])
        job = self.wait(base, self.call("POST", base+"/training", json={"speed":"fast"})["id"])
        check(job["state"] == "done", job)
        print("training seconds", job["elapsedSeconds"])
        model = base+"/models/"+job["modelId"]
        result = self.call("GET", model+"/results")
        print("evaluation", result["split"], result["perClass"], "photos", result["totalPhotos"])
        for kind in ("missed", "false"):
            example = next(((m["name"], b) for m in result["mistakes"] for b in m[kind]), None)
            print(kind, "example", example)
        judgment = self.call("POST", model+"/predict", files={"file":files[0][1]})
        print("prediction", judgment["verdict"], "boxes", len(judgment["boxes"]))
        precise = self.call("POST", base+"/training", json={"speed":"precise"})
        self.wait(base, precise["id"], condition=lambda job:job["stage"] == "training")
        self.call("POST", base+"/jobs/"+precise["id"]+"/cancel")
        stopped = self.wait(base, precise["id"])
        print("cancel", stopped["state"], stopped["cancel"])
        check(stopped["state"] == "stopped" and stopped["cancel"]["reservationReleased"], stopped)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("--v2", action="store_true", help="run the journey through /api/v2 (docs/rebuild/api-v2.md)")
    parser.add_argument("--detection", action="store_true", help="run the v2 YOLOX detection journey")
    args = parser.parse_args()
    started = time.monotonic()
    (JourneyDetection if args.detection else JourneyV2 if args.v2 else Journey)(args.url).run()
    print(f"PASS {time.monotonic() - started:.2f}s")
