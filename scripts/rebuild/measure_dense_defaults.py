"""Measure the one-button detection and segmentation defaults on public sets through a running backend.

    prepare OUT                          write the fixed pools (training candidates and held-out test photos)
    run URL OUT --set S --size N --label L --project-dir D
                                         create a project over HTTP, import N photos with LabelMe sidecars,
                                         press the default training ({"speed": "fast"}, the baseline of every
                                         automatic search), read the result screen numbers and judge the
                                         held-out test photos with the product runtime at the product cut-off
    report OUT...                        print the Markdown tables (the last finished run per set, size and label);
                                         the second table: found boxes, false alarms per photo and passed
                                         defect photos when the cut-off is each value of SWEEP

Sets (all CC BY 4.0, see docs/rebuild/detection-quality-defaults.md):
    pcb-ind   PCB-IND v4 COCO boxes, 300x300 AOI patches, eight defect kinds
    visa-pcb  VisA pcb1-pcb4, one box per connected defect mask region, about 1.4k x 1k photos
    dagm      DAGM 2007 classes 1-6, the box around each weak ellipse mask, 512x512 grey textures
    visa-seg  VisA cashew, chewinggum, fryum, pipe_fryum masks for segmentation

Only aggregate numbers leave the server. The run writes one JSON line per run to OUT/runs.jsonl.
"""
import argparse
import csv
import io
import json
import os
import random
import time
import uuid
from pathlib import Path

import numpy as np
import requests
from PIL import Image

PUBLIC = Path(os.environ.get("MV_PUBLIC_DATA", "/nonexistent"))
SEED = 41
TEST_PHOTOS = 160
SWEEP = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6)
DEFECT_SHARE = 0.75


def regions(mask):
    """Connected defect regions of a 0/positive mask as (x0, y0, x1, y1, polygon)."""
    import cv2

    binary = (np.asarray(mask) > 0).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(binary, connectivity=8)
    out = []
    for index in range(1, count):
        x, y, w, h, area = stats[index]
        if w < 2 or h < 2:
            continue
        contours, _ = cv2.findContours((labels == index).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        contour = max(contours, key=cv2.contourArea)
        epsilon = 0.002 * cv2.arcLength(contour, True)
        points = cv2.approxPolyDP(contour, epsilon, True).reshape(-1, 2).astype(float).tolist()
        out.append((float(x), float(y), float(x + w), float(y + h), points))
    return out


def visa_rows(objects, split):
    root = PUBLIC / "visa"
    with (root / "split_csv" / "2cls_highshot.csv").open(encoding="utf-8") as stream:
        rows = [r for r in csv.DictReader(stream) if r["object"] in objects and r["split"] == split]
    return [dict(image=str(root / r["image"]), mask=str(root / r["mask"]) if r.get("mask") else None,
                 defect=r["label"] == "anomaly", group=r["object"]) for r in rows]


def pool_visa(objects, segmentation):
    def item(row):
        shapes = []
        if row["defect"]:
            with Image.open(row["mask"]) as mask:
                for x0, y0, x1, y1, polygon in regions(mask):
                    if segmentation:
                        if len(polygon) >= 3:
                            shapes.append(dict(label="결함", shape_type="polygon", points=polygon))
                    else:
                        shapes.append(dict(label="결함", shape_type="rectangle", points=[[x0, y0], [x1, y1]]))
        return dict(image=row["image"], mask=row["mask"], defect=row["defect"], shapes=shapes)

    return [item(r) for r in visa_rows(objects, "train")], [item(r) for r in visa_rows(objects, "test")]


def pool_pcb_ind():
    root = PUBLIC / "pcb-ind" / "COCO"

    def split(name):
        data = json.loads((root / "annotations" / f"{name}.json").read_text(encoding="utf-8"))
        kinds = {c["id"]: c["name"] for c in data["categories"]}
        boxes = {}
        for a in data["annotations"]:
            x, y, w, h = a["bbox"]
            if w > 0 and h > 0:
                boxes.setdefault(a["image_id"], []).append(
                    dict(label=kinds[a["category_id"]], shape_type="rectangle", points=[[x, y], [x + w, y + h]]))
        def path(i):
            direct = root / i["file_name"]
            return direct if direct.is_file() else root / "images" / name / i["file_name"]

        return [dict(image=str(path(i)), mask=None, defect=bool(boxes.get(i["id"])),
                     shapes=boxes.get(i["id"], [])) for i in data["images"]]

    return split("train"), split("test")


def pool_dagm():
    def split(name):
        items = []
        for k in range(1, 7):
            folder = PUBLIC / "dagm" / f"Class{k}" / name
            for image in sorted(folder.glob("*.PNG")):
                mask = folder / "Label" / f"{image.stem}_label.PNG"
                shapes = []
                if mask.is_file():
                    with Image.open(mask) as m:
                        for x0, y0, x1, y1, _ in regions(m):
                            shapes.append(dict(label="결함", shape_type="rectangle", points=[[x0, y0], [x1, y1]]))
                items.append(dict(image=str(image), mask=str(mask) if mask.is_file() else None,
                                  defect=bool(shapes), shapes=shapes))
        return items

    return split("Train"), split("Test")


SETS = {
    "pcb-ind": ("detection", pool_pcb_ind),
    "visa-pcb": ("detection", lambda: pool_visa({"pcb1", "pcb2", "pcb3", "pcb4"}, False)),
    "dagm": ("detection", pool_dagm),
    "visa-seg": ("segmentation", lambda: pool_visa({"cashew", "chewinggum", "fryum", "pipe_fryum"}, True)),
}


def balanced(items, count, rng, natural=False):
    """Defect photos first up to three quarters, then photos without defects; PCB-IND keeps its own mix."""
    items = list(items)
    rng.shuffle(items)
    if natural:
        return items[:count]
    defects = [i for i in items if i["defect"]]
    goods = [i for i in items if not i["defect"]]
    take = min(len(defects), round(count * DEFECT_SHARE))
    chosen = defects[:take] + goods[:count - take]
    if len(chosen) < count:
        chosen += defects[take:take + count - len(chosen)]
    return chosen


def prepare(out):
    out.mkdir(parents=True, exist_ok=True)
    for name, (task, build) in SETS.items():
        train, test = build()
        rng = random.Random(SEED)
        natural = name == "pcb-ind"
        test = balanced(test, TEST_PHOTOS, rng, natural)
        # Nested sizes: a larger project keeps every photo of the smaller one.
        order = balanced(train, min(len(train), 500), random.Random(SEED), natural)
        (out / f"pool-{name}.json").write_text(json.dumps(dict(task=task, train=order, test=test)), encoding="utf-8")
        print(name, task, "train pool", len(order), "defects", sum(i["defect"] for i in order),
              "test", len(test), "defects", sum(i["defect"] for i in test))


class Client:
    def __init__(self, url):
        self.url = url.rstrip("/")
        self.http = requests.Session()
        self.http.headers["X-Vision-Token"] = os.environ["VISION_AI_STUDIO_API_TOKEN"]

    def call(self, method, path, **kwargs):
        for attempt in range(5):
            try:
                r = self.http.request(method, self.url + path, timeout=600, **kwargs)
                break
            except requests.ConnectionError:
                # The server closes idle keep-alive connections; polling simply asks again.
                if method != "GET" or attempt == 4:
                    raise
                time.sleep(2)
        if not 200 <= r.status_code < 300:
            raise RuntimeError(f"{method} {path} {r.status_code} {r.text[:2000]}")
        return r.json() if r.content else None

    def wait(self, base, job_id, limit_seconds):
        started = time.monotonic()
        while time.monotonic() - started < limit_seconds:
            job = self.call("GET", f"{base}/jobs/{job_id}")
            if job["state"] in ("done", "failed", "stopped"):
                return job
            time.sleep(5)
        raise TimeoutError(job_id)


def sidecar(name, width, height, shapes):
    return json.dumps(dict(version="5.0.1", flags={}, shapes=[dict(s, group_id=None, flags={}) for s in shapes],
                           imagePath=name, imageData=None, imageWidth=width, imageHeight=height)).encode()


def evaluate_test(task, root, test, cutoff):
    """Judge held-out photos with the product runtime and the product cut-off."""
    from backend.api.v2.verdict import detection_verdict
    from backend.engine.getitune_portable import iou

    found = missed = false = 0
    defect_photos = passed_defects = good_photos = flagged_goods = located = 0
    seconds = []
    # Box counts and verdicts at other cut-offs, to see what the product's F1 cut-off costs in recall.
    sweep = {c: dict(found=0, false=0, passedDefectPhotos=0, flaggedGoodPhotos=0) for c in SWEEP}
    if task == "detection":
        from backend.engine.getitune_detection import Detector
        meta = json.loads((root / "model_meta.json").read_text(encoding="utf-8"))
        detector = Detector.__new__(Detector)
        detector.root, detector.meta, detector.project = root, meta, {}
        for item in test:
            with Image.open(item["image"]) as im:
                started = time.monotonic()
                boxes = detector.predict(im.convert("RGB") if im.mode not in ("RGB",) else im)
                seconds.append(time.monotonic() - started)
            truth = [(s["label"], [*s["points"][0], *s["points"][1]]) for s in item["shapes"]]
            kept = [b for b in boxes if b["confidence"] >= cutoff]
            remaining = list(truth)
            hits = 0
            for b in sorted(kept, key=lambda b: -b["confidence"]):
                same = [t for t in remaining if t[0] == b["cls"]]
                if same:
                    overlap = iou(np.array([b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"]]),
                                  np.array([t[1] for t in same]))
                    if overlap.max() >= 0.5:
                        remaining.remove(same[int(overlap.argmax())])
                        hits += 1
                        continue
                false += 1
            found += hits
            missed += len(remaining)
            for c, row in sweep.items():
                hit, wrong = match(boxes, truth, c)
                row["found"] += hit
                row["false"] += wrong
                judged = detection_verdict(boxes, c)
                row["passedDefectPhotos"] += bool(item["defect"]) and judged == "OK"
                row["flaggedGoodPhotos"] += (not item["defect"]) and judged != "OK"
            verdict = detection_verdict(boxes, cutoff)
            if item["defect"]:
                defect_photos += 1
                passed_defects += verdict == "OK"
                located += hits > 0
            else:
                good_photos += 1
                flagged_goods += verdict != "OK"
    else:
        from backend.engine.segmentation_runtime import Segmenter, compare
        model = Segmenter(root)
        classes = model.meta["classes"]
        index = classes.index("결함")
        for item in test:
            with Image.open(item["image"]) as im:
                started = time.monotonic()
                pred, confidence = model.run(im.convert("RGB"))
                seconds.append(time.monotonic() - started)
            if item["mask"]:
                with Image.open(item["mask"]) as m:
                    truth = (np.asarray(m.convert("L")) > 0).astype(np.uint8) * index
            else:
                truth = np.zeros(pred.shape, np.uint8)
            row = compare(truth, pred, classes, confidence)
            counts = row["perClass"].get("결함", dict(found=0, missed=0, false=0))
            found += counts["found"]
            missed += counts["missed"]
            false += sum(c["false"] for c in row["perClass"].values())
            verdict = detection_verdict([dict(confidence=row["score"])] if row["score"] else [], cutoff)
            if item["defect"]:
                defect_photos += 1
                passed_defects += verdict == "OK"
                located += counts["found"] > 0
            else:
                good_photos += 1
                flagged_goods += verdict != "OK"
    return dict(found=found, missed=missed, recall=found / (found + missed) if found + missed else None,
                falsePerPhoto=false / len(test), defectPhotos=defect_photos, locatedDefectPhotos=located,
                passedDefectPhotos=passed_defects, goodPhotos=good_photos, flaggedGoodPhotos=flagged_goods,
                cutoff=cutoff, secondsPerPhoto=float(np.median(seconds)) if seconds else None,
                sweep={str(c): row for c, row in sweep.items()} if task == "detection" else None)


def match(boxes, truth, cutoff):
    """Greedy one-to-one matching at IoU 0.5 and the same class, as in evaluate_test."""
    from backend.engine.getitune_portable import iou

    remaining = list(truth)
    hits = wrong = 0
    for b in sorted((b for b in boxes if b["confidence"] >= cutoff), key=lambda b: -b["confidence"]):
        same = [t for t in remaining if t[0] == b["cls"]]
        if same:
            overlap = iou(np.array([b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"]]), np.array([t[1] for t in same]))
            if overlap.max() >= 0.5:
                remaining.remove(same[int(overlap.argmax())])
                hits += 1
                continue
        wrong += 1
    return hits, wrong


def run(args):
    pool = json.loads((args.out / f"pool-{args.set}.json").read_text(encoding="utf-8"))
    task = pool["task"]
    items = pool["train"][:args.size]
    client = Client(args.url)
    project = client.call("POST", "/api/v2/projects", json=dict(name=f"{args.set}-{args.size}-{args.label}-{uuid.uuid4().hex[:6]}", task=task))
    base = "/api/v2/projects/" + project["id"]
    for start in range(0, len(items), 40):
        files, paths = [], []
        for offset, item in enumerate(items[start:start + 40]):
            number = start + offset
            suffix = Path(item["image"]).suffix.lower()
            name = f"p{number:04d}{suffix}"
            data = Path(item["image"]).read_bytes()
            with Image.open(io.BytesIO(data)) as im:
                width, height = im.size
            files.append(("files", (name, data, "application/octet-stream")))
            paths.append(f"set/{name}")
            files.append(("files", (f"p{number:04d}.json", sidecar(name, width, height, item["shapes"]), "application/json")))
            paths.append(f"set/p{number:04d}.json")
        job = client.call("POST", base + "/imports", files=files, data={"relativePaths": paths})
        done = client.wait(base, job["id"], 900)
        if done["state"] != "done":
            raise RuntimeError(done)
    if args.import_only:
        # Leave the labelled project for training from the browser (manual verification).
        print(json.dumps(dict(projectId=project["id"], photos=len(items))), flush=True)
        return
    started = time.monotonic()
    job = client.call("POST", base + "/training", json=dict(speed="fast"))
    job = client.wait(base, job["id"], 4 * 3600)
    wall = time.monotonic() - started
    record = dict(set=args.set, task=task, size=args.size, label=args.label, state=job["state"],
                  elapsedSeconds=job.get("elapsedSeconds"), wallSeconds=wall)
    if job["state"] == "done":
        model_id = job["modelId"]
        roots = list(Path(args.project_dir).glob(f"**/models/{model_id}/model_meta.json"))
        root = roots[0].parent
        meta = json.loads((root / "model_meta.json").read_text(encoding="utf-8"))
        options = meta.get("trainingOptions", {})
        record.update(model=meta.get("recipe"), inputSize=meta.get("input_size"), tileSize=meta.get("tileSize"),
                      tileOverlap=meta.get("tileOverlap"), epochsPlanned=options.get("epochs"),
                      epochsRun=options.get("epochsRun"), pretrained=meta.get("pretrained"),
                      peakReservedBytes=meta.get("peak_reserved_bytes"), timeBudgetReached=options.get("timeBudgetReached"),
                      sizingReason=(options.get("inputSizePolicy") or {}).get("reason"),
                      automaticSetting=meta.get("automaticSetting"))
        result = client.call("GET", f"{base}/models/{model_id}/results")
        if task == "detection":
            counts = result["perClass"].values()
            found = sum(c["found"] for c in counts)
            missed = sum(c["missed"] for c in counts)
            cutoff = result["confidenceThreshold"]
            record["validation"] = dict(found=found, missed=missed, false=sum(c["false"] for c in counts),
                                        photos=result["totalPhotos"], defectPhotos=result["defectivePhotos"],
                                        locatedPhotos=result["photosWithMatchedDefect"], cutoff=cutoff)
        else:
            totals = result.get("perClass", {})
            found = sum(c.get("found", 0) for c in totals.values())
            missed = sum(c.get("missed", 0) for c in totals.values())
            cutoff = result.get("threshold", 0.6)
            record["validation"] = dict(found=found, missed=missed, false=sum(c.get("false", 0) for c in totals.values()),
                                        split=result.get("split"), cutoff=cutoff)
        record["test"] = evaluate_test(task, root, pool["test"], cutoff)
    else:
        record["error"] = job.get("error")
    client.call("DELETE", base)
    with (args.out / "runs.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(json.dumps(record, ensure_ascii=False), flush=True)


LABELS = {"before": 0, "after": 1, "after-s": 2, "after2": 3}
# Column names in the results document. The segmentation "after" run had the learning rate only
# (before the GPU step budget); "after2" is the final segmentation default.
NAMES = {"before": "전", "after": "후", "after-s": "후-S", "after2": "후"}


def name(r):
    if r["task"] == "segmentation" and r["label"] == "after":
        return "중간(학습률만)"
    return NAMES.get(r["label"], r["label"])


def report(outs):
    latest = {}
    for out in outs:
        for line in (out / "runs.jsonl").read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                key = (r["set"], r["size"], r["label"])
                if r["state"] == "done" or key not in latest:
                    latest[key] = r
    rows = list(latest.values())
    print("| 자료 | 장수 | 설정 | 모델·입력·타일 | 시험 재현율 | 사진당 오검 | 불량 사진 통과 | 양품 표시 | 검증 재현율 | 학습 시간 | GPU 메모리 |")
    print("|---|---:|---|---|---:|---:|---:|---:|---:|---:|---:|")
    for r in sorted(rows, key=lambda r: (r["set"], r["size"], LABELS.get(r["label"], 9))):
        if r["state"] != "done":
            print(f"| {r['set']} | {r['size']} | {name(r)} | {r['state']} | | | | | | | |")
            continue
        t, v = r["test"], r["validation"]
        size = r["inputSize"][0] if r.get("inputSize") else "?"
        tile = f"/{r['tileSize']}" if r.get("tileSize") else ""
        memory = f"{r['peakReservedBytes'] / 1024**3:.1f} GiB" if r.get("peakReservedBytes") else "—"
        vrec = v["found"] / (v["found"] + v["missed"]) if v["found"] + v["missed"] else 0
        print(f"| {r['set']} | {r['size']} | {name(r)} | {r.get('model')} {size}{tile} | "
              f"{t['found']}/{t['found'] + t['missed']} ({(t['recall'] or 0):.0%}) | {t['falsePerPhoto']:.2f} | "
              f"{t['passedDefectPhotos']}/{t['defectPhotos']} | {t['flaggedGoodPhotos']}/{t['goodPhotos']} | "
              f"{v['found']}/{v['found'] + v['missed']} ({vrec:.0%}) | {r['elapsedSeconds'] or r['wallSeconds']:.0f}초 | {memory} |")
    sweeps = [r for r in rows if r["state"] == "done" and (r["test"].get("sweep"))]
    if sweeps:
        print()
        print("| 자료 | 장수 | 설정 | 제품 기준 | " + " | ".join(f"기준 {c}" for c in SWEEP) + " |")
        print("|---|---:|---|---:|" + "---:|" * len(SWEEP))
        for r in sorted(sweeps, key=lambda r: (r["set"], r["size"], LABELS.get(r["label"], 9))):
            t = r["test"]
            total = t["found"] + t["missed"]
            cells = [f"{c['found']}/{total} · {c['false'] / (t['goodPhotos'] + t['defectPhotos']):.2f} · {c['passedDefectPhotos']}"
                     for c in t["sweep"].values()]
            print(f"| {r['set']} | {r['size']} | {name(r)} | {t['cutoff']:.2f} | " + " | ".join(cells) + " |")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("out", type=Path)
    p = sub.add_parser("run")
    p.add_argument("url")
    p.add_argument("out", type=Path)
    p.add_argument("--set", choices=list(SETS), required=True)
    p.add_argument("--size", type=int, required=True)
    p.add_argument("--label", required=True)
    p.add_argument("--project-dir", required=True)
    p.add_argument("--import-only", action="store_true", help="import the labelled photos and keep the project untrained")
    p = sub.add_parser("report")
    p.add_argument("out", type=Path, nargs="+")
    args = parser.parse_args()
    {"prepare": lambda: prepare(args.out), "run": lambda: run(args), "report": lambda: report(args.out)}[args.command]()
