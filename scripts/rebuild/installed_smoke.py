"""Customer journey on an installed product: run by scripts/rebuild/installed_smoke.sh against a server that the
documented install command built in a fresh folder. Not for the development layout.

For every inspection method (good/defect, type classification, detection, segmentation, anomaly) it imports
generated photos, trains briefly, reads the evaluation, designates the operating model, inspects new photos and
makes the field inspection report. Detection and segmentation first register the approved pretrained files through
the administrator route (chunked upload, licence note, server-side SHA-256) and the smoke fails unless training
really started from them: designation of a detection or segmentation model needs a pretrained start.

Usage: python -m scripts.rebuild.installed_smoke ORIGIN DATA --pretrained DIR [--only goodbad,detection,...]
The administrator password is read from DATA/admin-password (mode 600, written by the shell wrapper).
"""

import argparse
import hashlib
import io
import json
import os
import time
import uuid
from pathlib import Path

import requests
from PIL import Image, ImageDraw

METHODS = ("goodbad", "kinds", "detection", "segmentation", "anomaly")
RECIPES = {"detection": ("yolox_tiny", "yolox_tiny_8x8.pth"),
           "segmentation": ("segnext_t", "mscan_t_20230227-119e8c9f.pth")}
SIZE = (192, 128)
LICENCE_NOTE = "설치본 연기 시험: 게시자의 원본 파일(전체 SHA-256 대조). 시험 서버 전용."


class Failed(RuntimeError):
    pass


def photo(index, kind):
    """A bright part on a grey belt; defects are dark marks at slightly different places."""
    image = Image.new("RGB", SIZE, (118 + index % 7, 121, 126))
    draw = ImageDraw.Draw(image)
    cx, cy = 96 + (index % 5) * 3, 64 + (index % 3) * 2
    draw.ellipse((cx - 52, cy - 40, cx + 52, cy + 40), fill=(214, 210, 198))
    box = None
    x, y = cx - 30 + (index % 4) * 6, cy - 12 + (index % 3) * 4
    if kind in ("defect", "scratch"):
        box = (x, y, x + 34, y + 9)
        draw.rectangle(box, fill=(40, 38, 36))
    elif kind == "dent":
        box = (x, y - 6, x + 22, y + 16)
        draw.ellipse(box, fill=(70, 60, 52))
    elif kind == "stain":
        box = (x, y, x + 26, y + 20)
        draw.polygon([(x, y + 20), (x + 13, y), (x + 26, y + 20)], fill=(150, 90, 40))
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue(), box


class Smoke:
    def __init__(self, origin, data):
        self.origin = origin.rstrip("/")
        self.http = requests.Session()
        self.http.trust_env = False
        self.http.verify = str(Path(data) / "tls/server.crt")
        self.http.headers["Origin"] = self.origin
        password = (Path(data) / "admin-password").read_text(encoding="utf-8").strip()
        self.call("POST", "/api/session/login", json=dict(username="admin", password=password))
        self.http.headers["X-CSRF-Token"] = self.http.cookies["__Host-mv-csrf"]
        self.device, self.device_checked = None, None
        if not self.call("GET", "/api/session/me")["administrator"]:
            raise Failed("the smoke must log in as the first administrator")

    def call(self, method, path, expect=None, **kwargs):
        url = path if path.startswith("http") else self.origin + path
        response = self.http.request(method, url, timeout=300, **kwargs)
        if expect is not None and response.status_code != expect or expect is None and not response.ok:
            raise Failed(f"{method} {path}: {response.status_code} {response.text[:1500]}")
        kind = response.headers.get("Content-Type", "")
        return response.json() if "json" in kind else response.content

    def v2(self, method, path, **kwargs):
        return self.call(method, "/api/v2" + path, **kwargs)

    def wait(self, path, done, failed=("failed", "stopped", "cancelled"), seconds=1800, what="job", every=2.0):
        deadline = time.monotonic() + seconds
        while True:
            state = self.v2("GET", path)
            if state.get("state") in done:
                return state
            if state.get("state") in failed:
                raise Failed(f"{what} {state.get('state')}: {json.dumps(state, ensure_ascii=False)[:1500]}")
            if time.monotonic() > deadline:
                raise Failed(f"{what} did not finish in {seconds} s: {json.dumps(state, ensure_ascii=False)[:600]}")
            time.sleep(every)

    # ---------------------------------------------------------------- administrator route

    def register_pretrained(self, folder):
        listing = {item["recipe"]: item for item in self.v2("GET", "/server/pretrained")["items"]}
        for recipe, name in RECIPES.values():
            if listing[recipe]["state"] == "approved":
                print("PRETRAINED", recipe, "already approved", flush=True)
                continue
            data = (Path(folder) / name).read_bytes()
            if hashlib.sha256(data).hexdigest() != listing[recipe]["sha256"]:
                raise Failed(f"{name} in {folder} is not the published file (SHA-256 differs)")
            started = time.monotonic()
            upload = self.v2("POST", f"/server/pretrained/{recipe}/uploads", json=dict(fileName=name, sizeBytes=len(data)))
            chunk, offset = upload["chunkBytes"], 0
            while offset < len(data):
                part = data[offset:offset + chunk]
                self.v2("PUT", f"/server/pretrained/uploads/{upload['uploadId']}", params=dict(offset=offset),
                        data=part, headers={"Content-Type": "application/octet-stream"})
                offset += len(part)
            files = self.v2("POST", f"/server/pretrained/uploads/{upload['uploadId']}/complete",
                            json=dict(licenceNote=LICENCE_NOTE))
            item = next(i for i in files["items"] if i["recipe"] == recipe)
            if item["state"] != "approved" or item.get("pendingUpload"):
                raise Failed(f"{recipe} after upload: state {item['state']}, pending {item.get('pendingUpload')}")
            print(f"PRETRAINED {recipe} uploaded and approved in {time.monotonic() - started:.1f} s", flush=True)

    # ---------------------------------------------------------------- one method

    def project(self, method):
        body = dict(name=f"설치본 연기 시험 {method} {uuid.uuid4().hex[:6]}")
        body.update({"goodbad": dict(task="classification", variant="goodbad", normalLabel="양품"),
                     "kinds": dict(task="classification", variant="kinds"),
                     "detection": dict(task="detection"), "segmentation": dict(task="segmentation"),
                     "anomaly": dict(task="anomaly")}[method])
        return self.v2("POST", "/projects", json=body)["id"]

    def import_photos(self, base, files, paths=None, data=None):
        job = self.v2("POST", base + "/imports/reserve", json={})
        form = dict(data or {})
        if paths:
            form["relativePaths"] = paths
        started = self.v2("POST", f"{base}/imports?jobId={job['id']}",
                          files=[("files", (name, content, mime)) for name, content, mime in files], data=form)
        result = self.wait(f"{base}/jobs/{started['id']}", ("done",), what="import", seconds=600)
        return result

    def run(self, method):
        timings = {}
        mark = time.monotonic()

        def step(name):
            nonlocal mark
            now = time.monotonic()
            timings[name] = round(now - mark, 1)
            print(f"STEP {method} {name} {timings[name]} s", flush=True)
            mark = now

        project = self.project(method)
        base = f"/projects/{project}"
        # Projects stay in the throwaway data folder, which the shell wrapper deletes.
        self.prepare(method, base)
        step("import")
        options = {"speed": "fast"}
        if method in ("detection", "segmentation"):
            options["advanced"] = dict(model=RECIPES[method][0], epochs=2, batchSize=2,
                                       inputSize=320 if method == "detection" else 256)
        job = self.v2("POST", base + "/training", json=options)
        done = self.wait(f"{base}/jobs/{job['id']}", ("done",), what="training", seconds=2400)
        model = done.get("modelId") or done.get("bestModelId") or done.get("id")
        if method in ("detection", "segmentation") and done.get("initialization") != "pretrained":
            raise Failed(f"{method} training did not start from the approved pretrained file: "
                         f"{done.get('initialization')} {done.get('initializationWarning')}")
        step("train")
        results = self.v2("GET", f"{base}/models/{model}/results")
        if not isinstance(results, dict) or not results:
            raise Failed("empty evaluation")
        step("evaluate")
        self.v2("PUT", f"{base}/models/{model}/active",
                json=dict(reason="설치본 연기 시험: 생성 사진으로 학습한 시험 모델입니다."))
        step("designate")
        self.check_device(f"{base}/models/{model}/acceleration")
        files = []
        for i in range(8):
            kind = "good" if i % 2 else {"kinds": "dent"}.get(method, "defect")
            files.append(("files", (f"inspect-{i}.png", photo(400 + i, kind)[0], "image/png")))
        started = self.v2("POST", f"{base}/models/{model}/inspections/upload", files=files)
        run = f"{base}/inspections/{started['id']}"
        final = self.wait(run, ("completed", "needs_review"), what="inspection", seconds=900)
        rows = self.v2("GET", run + "/photos")["items"]
        if len(rows) != 8 or any(r.get("verdict") not in ("OK", "NG", "REVIEW") for r in rows):
            raise Failed(f"inspection rows: {[(r.get('name'), r.get('verdict')) for r in rows]}")
        failed = [r for r in rows if r.get("error") or r.get("failure")]
        if failed:
            raise Failed(f"inspection photo errors: {failed[:2]}")
        step("inspect")
        report = self.v2("POST", f"{run}/reports", expect=202)
        job = self.wait(f"{base}/report-jobs/{report['id']}", ("completed",), what="report", seconds=600)
        html = self.v2("GET", f"{base}/report-jobs/{job['id']}/html")
        if b"<html" not in html[:2000].lower():
            raise Failed("report is not HTML")
        step("report")
        verdicts = {v: sum(r["verdict"] == v for r in rows) for v in ("OK", "NG", "REVIEW")}
        print(f"PASS {method} state={final['state']} verdicts={verdicts} timings={timings}", flush=True)
        return base, model

    def measure_folder(self, base, model, path):
        """Times one server-folder inspection (the review's 350-photo measurement) and states device and load."""
        name = "측정 입력"
        self.v2("POST", "/server/inspection-folders", json=dict(name=name, input=str(path)), expect=201)
        count = sum(1 for p in Path(path).rglob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".bmp"))
        load = os.getloadavg()[0]
        started = time.monotonic()
        receipt = self.v2("POST", f"{base}/models/{model}/inspections/folder", json=dict(folder=name), expect=202)
        run = f"{base}/inspections/{receipt['id']}"
        final = self.wait(run, ("completed", "needs_review"), what="folder inspection", seconds=3600, every=0.25)
        seconds = time.monotonic() - started
        total = final.get("total") or count
        if total != count or final.get("processed") != count:
            raise Failed(f"folder inspection judged {final.get('processed')} of {count} photos")
        print(f"MEASURE folder photos={total} seconds={seconds:.1f} perPhoto={seconds / max(total, 1):.3f} "
              f"device={self.device_checked or self.device} load={load:.1f}->{os.getloadavg()[0]:.1f} "
              f"cpus={os.cpu_count()} state={final['state']}", flush=True)

    def check_device(self, path):
        """The running service states where it judges photos; on a GPU install it must be the GPU."""
        if not self.device:
            return
        device = (self.v2("GET", path).get("inspection") or {}).get("device")
        if device is None:
            return  # this model type has no acceleration view
        kind = "cpu" if device == "cpu" else "cuda"
        if kind != self.device:
            raise Failed(f"inspection runs on {device}, expected {self.device}")
        self.device_checked = device

    def prepare(self, method, base):
        if method == "goodbad":
            files, paths = [], []
            for i in range(32):
                kind = "defect" if i % 2 else "good"
                files.append((f"{kind}-{i}.png", photo(i, kind)[0], "image/png"))
                paths.append(f"사진/{'불량' if i % 2 else '양품'}/{kind}-{i}.png")
            self.import_photos(base, files, paths)
        elif method == "kinds":
            files, paths = [], []
            for i in range(36):
                kind = ("scratch", "dent", "stain")[i % 3]
                files.append((f"{kind}-{i}.png", photo(i, kind)[0], "image/png"))
                paths.append(f"사진/{kind}/{kind}-{i}.png")
            self.import_photos(base, files, paths)
        elif method == "detection":
            self.v2("POST", base + "/labels", json={"name": "긁힘"})
            files = [(f"part-{i}.png", photo(i, "defect")[0], "image/png") for i in range(30)]
            self.import_photos(base, files)
            for item in self.v2("GET", base + "/photos")["items"]:
                i = int(item["name"].split("-")[1].split(".")[0])
                x0, y0, x1, y1 = photo(i, "defect")[1]
                self.v2("PUT", f"{base}/photos/{item['id']}/annotation", json=dict(
                    revision=0, reviewed=True, boxes=[dict(x=x0, y=y0, w=x1 - x0, h=y1 - y0, cls="긁힘", id="b0")]))
        elif method == "segmentation":
            files = []
            for i in range(24):
                content, (x0, y0, x1, y1) = photo(i, "defect")
                files.append((f"part-{i}.png", content, "image/png"))
                shape = dict(label="긁힘", shape_type="polygon", points=[[x0, y0], [x1, y0], [x1, y1], [x0, y1]])
                files.append((f"part-{i}.json", json.dumps(dict(imagePath=f"part-{i}.png", imageWidth=SIZE[0],
                              imageHeight=SIZE[1], shapes=[shape])).encode(), "application/json"))
            self.import_photos(base, files)
        elif method == "anomaly":
            good = [(f"good-{i}.png", photo(i, "good")[0], "image/png") for i in range(40)]
            self.import_photos(base, good, data=dict(label="good"))
            bad = [(f"defect-{i}.png", photo(100 + i, "defect")[0], "image/png") for i in range(10)]
            self.import_photos(base, bad, data=dict(label="defect"))
        photos = self.v2("GET", base + "/photos")["items"]
        if not photos:
            raise Failed("import produced no photos")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("origin")
    parser.add_argument("data", type=Path)
    parser.add_argument("--pretrained", type=Path,
                        help="folder holding yolox_tiny_8x8.pth and mscan_t_20230227-119e8c9f.pth")
    parser.add_argument("--only", default=",".join(METHODS))
    parser.add_argument("--measure-folder", type=Path,
                        help="server folder (inside MODU_INSPECTION_ROOTS) to inspect once with the good/defect model")
    parser.add_argument("--device", choices=["cpu", "cuda"],
                        help="fail unless the service judges photos on this kind of device")
    args = parser.parse_args(argv)
    methods = [m for m in args.only.split(",") if m]
    unknown = set(methods) - set(METHODS)
    if unknown:
        parser.error(f"unknown methods: {sorted(unknown)}")
    smoke = Smoke(args.origin, args.data)
    smoke.device = args.device
    failures = []
    if {"detection", "segmentation"} & set(methods):
        try:
            smoke.register_pretrained(args.pretrained)
        except Exception as error:  # Report and still run the methods that do not need the files.
            failures.append(("pretrained", error))
            print("FAIL pretrained", error, flush=True)
    for method in methods:
        try:
            made = smoke.run(method)
        except Exception as error:
            failures.append((method, error))
            print("FAIL", method, str(error)[:3000], flush=True)
            continue
        if method == "goodbad" and args.measure_folder:
            try:
                smoke.measure_folder(*made, args.measure_folder)
            except Exception as error:
                failures.append(("measure", error))
                print("FAIL measure", str(error)[:3000], flush=True)
    if args.device and not smoke.device_checked and len(failures) < len(methods):
        failures.append(("device", "no method reported its inspection device"))
        print("FAIL device no method reported its inspection device", flush=True)
    elif smoke.device_checked:
        print("DEVICE", smoke.device_checked, flush=True)
    print("SUMMARY", "passed" if not failures else "failed: " + ", ".join(m for m, _ in failures), flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
