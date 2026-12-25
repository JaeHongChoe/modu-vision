"""Seed the team installation on its host. Each selected project must be new."""

import argparse
import csv
import hashlib
import json
import os
import random
import secrets
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

import requests
import yaml

NAMES = {
    "cashew": ("캐슈너트 양품·불량 분류", "classification"),
    "pooled": ("VisA 12종 양품·불량 분류", "classification"),
    "anomaly": ("전자기판 양품 기준 이상 영역", "anomaly"),
    "boxes": ("부품 불량 위치 검출", "detection"),
    "polygons": ("세라믹 불량 영역 분할", "segmentation"),
    "unfinished": ("캐슈너트 이름표 확인 연습", "classification"),
}


class API:
    def __init__(self, args):
        url = urlsplit(args.url)
        if (
            url.scheme != "https"
            or not url.hostname
            or url.username
            or url.password
            or url.path
            or url.query
            or url.fragment
        ):
            raise ValueError("Supply the installation HTTPS origin")
        self.origin = args.url
        self.http = requests.Session()
        self.http.trust_env = False
        self.http.verify = str(args.install / "tls/server.crt")
        self.http.headers["Origin"] = args.url

    def call(self, method, path, **kwargs):
        r = self.http.request(
            method, self.origin + path, timeout=300, allow_redirects=False, **kwargs
        )
        if not r.ok:
            # Account endpoints can carry credentials. Never log payloads there.
            if path.startswith("/api/session"):
                detail = ""
                if (
                    r.status_code == 422
                    and r.json().get("detail")
                    == "Username must contain 3 to 80 safe characters"
                ):
                    detail = "unsupported_username"
            else:
                detail = (
                    r.json().get("code", "")
                    if "json" in r.headers.get("Content-Type", "")
                    else ""
                )
            raise RuntimeError(f"{method} {path} {r.status_code} {detail}")
        return r.json() if r.content else None


@contextmanager
def login(args, username, password):
    api = API(args)
    try:
        api.call(
            "POST",
            "/api/session/login",
            json=dict(username=username, password=password),
        )
        api.http.headers["X-CSRF-Token"] = api.http.cookies["__Host-mv-csrf"]
        try:
            yield api
        finally:
            api.call("POST", "/api/session/logout")
    finally:
        api.http.close()


def wait(api, base, job):
    while True:
        view = api.call("GET", base + "/jobs/" + job["id"])
        if view["state"] == "done":
            return view
        if view["state"] in ("failed", "cancelled", "stopped"):
            raise RuntimeError(f"Job {job['id']} {view['state']}")
        time.sleep(2)


def visa_data(root, key):
    anomaly = key == "anomaly"
    split = "1cls" if anomaly else "2cls_highshot"
    with (root / f"split_csv/{split}.csv").open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    if key != "pooled":
        rows = [r for r in rows if r["object"] == ("pcb4" if anomaly else "cashew")]
    rng = random.Random(42)
    rng.shuffle(rows)
    train, test = [], []
    counts = {}
    for r in rows:
        target = train if r["split"] == "train" else test
        label = "NG" if r["label"] == "anomaly" else "OK"
        counter = (r["split"], label)
        cap = (400 if label == "NG" else 140) if target is train else 28
        if key == "pooled" and counts.get(counter, 0) >= cap:
            continue
        if anomaly and len(target) >= (100 if target is train else 60):
            continue
        counts[counter] = counts.get(counter, 0) + 1
        p = root / r["image"]
        name = f"{r['object']}-{label}-{p.name}"
        target.append((p, name, label))
    return train, test


def private_data(root, key):
    records = []
    if key == "boxes":
        for p in sorted((root / "robot/images").glob("*.jpg")):
            ann = root / "robot/labels" / (p.stem + ".txt")
            if ann.is_file() and ann.stat().st_size:
                records.append((p, ann))
    else:
        seen = set()
        for ann in sorted((root / "labelme").rglob("*.json")):
            doc = json.loads(ann.read_text(encoding="utf-8-sig"))
            p = ann.parent / Path(doc["imagePath"]).name
            if p.exists() and any(
                s.get("shape_type") == "polygon" for s in doc["shapes"]
            ):
                digest = hashlib.sha256(p.read_bytes()).digest()
                if digest not in seen:
                    records.append((p, ann))
                    seen.add(digest)
    random.Random(42).shuffle(records)
    return records[12:92], [
        (p, f"photo-{i:04}{p.suffix}", None) for i, (p, _) in enumerate(records[:12])
    ]


def upload(api, base, key, records, root):
    for offset in range(0, len(records), 12):
        files, paths = [], []

        def add(name, data):
            paths.append(name)
            files.append(("files", (Path(name).name, data)))

        private = key in ("boxes", "polygons")
        if key == "boxes":
            # Preserve source class indices. Some source names contain characters
            # that the product rejects even before its mapping preview.
            names = yaml.safe_load((root / "robot.yaml").read_text(encoding="utf-8"))[
                "names"
            ]
            indices = (
                range(len(names))
                if isinstance(names, list)
                else sorted(map(int, names))
            )
            add(
                "data.yaml",
                yaml.safe_dump({"names": {i: f"결함 {i+1}" for i in indices}}).encode(),
            )
        for i, row in enumerate(records[offset : offset + 12], offset):
            if private:
                p, ann = row
                name = f"photo-{i:04}{p.suffix}"
                add(name, p.read_bytes())
                if key == "boxes":
                    add(Path(name).stem + ".txt", ann.read_bytes())
                else:
                    doc = json.loads(ann.read_text(encoding="utf-8-sig"))
                    doc.update(imagePath=name, imageData=None)
                    add(Path(name).stem + ".json", json.dumps(doc).encode())
            else:
                p, name, label = row
                add(
                    (
                        f"data/{label}/{name}"
                        if key not in ("anomaly", "unfinished")
                        else name
                    ),
                    p.read_bytes(),
                )
        data = dict(relativePaths=paths)
        if private:
            opts = dict(format="yolo" if key == "boxes" else "labelme", reviewed=True)
            preview = api.call(
                "POST",
                base + "/label-imports",
                params=dict(options=json.dumps(opts)),
                files=files,
                data=data,
            )["preview"]
            job = api.call(
                "POST",
                base + "/label-imports/apply",
                json=dict(opts, previewToken=preview["previewToken"]),
            )["job"]
        else:
            if key == "anomaly":
                data["label"] = "good"
            job = api.call("POST", base + "/imports", files=files, data=data)
        wait(api, base, job)


def review(args, admin, base, run, truth):
    username = "검사자-시연"
    password = secrets.token_urlsafe(30)
    try:
        admin.call(
            "POST",
            "/api/session/users",
            json=dict(username=username, password=password),
        )
    except RuntimeError as error:
        if "POST /api/session/users 422 unsupported_username" not in str(error):
            raise
        username = "inspector-demo"
        admin.call(
            "POST",
            "/api/session/users",
            json=dict(username=username, password=password),
        )
    with login(args, username, password) as reviewer:
        queue = reviewer.call("GET", base + "/review")["items"]
        photos = reviewer.call(
            "GET", base + f"/inspections/{run['id']}/photos?limit=500"
        )["items"]
        for item in [r for r in queue if r["kind"] == "inspection"][:4]:
            photo = next(p for p in photos if str(p["id"]) == str(item["photoId"]))
            reviewer.call(
                "POST",
                base + "/review/actions",
                json=dict(item=item["id"], action="claim"),
            )
            # The server takes a pass only for a photo it sent to this account 0.4 s or more ago.
            reviewer.http.get(
                f"{reviewer.origin}{base}/inspections/{run['id']}/photos/{photo['id']}/image",
                timeout=300,
            ).raise_for_status()
            time.sleep(0.5)
            reviewer.call(
                "POST",
                base + f"/inspections/{run['id']}/photos/{photo['id']}/decision",
                json=dict(
                    decision=truth[photo["name"]],
                    revision=photo["decisionRevision"],
                    policyRevision=run["policyRevision"],
                ),
            )


def seed(args, api, key):
    name, task = NAMES[key]
    projects = api.call("GET", "/api/v2/projects")["items"]
    if any(p["name"] == name for p in projects):
        raise ValueError("Project already exists: " + name)
    root = (
        args.private_b
        if key == "boxes"
        else args.private_a if key == "polygons" else args.visa
    )
    private = key in ("boxes", "polygons")
    train, test = private_data(root, key) if private else visa_data(root, key)
    if key == "unfinished":
        train = train[:8]
    config = dict(name=name, task=task)
    if task == "classification":
        config.update(variant="goodbad", normalLabel="OK")
    project = api.call("POST", "/api/v2/projects", json=config)
    base = "/api/v2/projects/" + project["id"]
    if key == "anomaly":
        api.call("PUT", base + "/review/field-settings",
                 json=dict(fieldAuditPercent=5, goodOnlyStartingMode="hold_until_verified"))
    upload(api, base, key, train, root)
    if key == "unfinished":
        photos = api.call("GET", base + "/photos")["items"]
        lookup = {name: label for _, name, label in train}
        for p in photos[:3]:
            api.call(
                "PATCH", base + "/photos/" + p["id"], json=dict(label=lookup[p["name"]])
            )
        return
    print(key, "train", len(train), flush=True)
    job = wait(api, base, api.call("POST", base + "/training", json={}))
    model = base + "/models/" + job["modelId"]
    result = api.call("GET", model + "/results")
    print(
        key,
        job["modelId"],
        job.get("elapsedSeconds"),
        {
            k: result[k]
            for k in ("correct", "total", "totalPhotos", "meanIoU", "map50")
            if k in result
        },
        flush=True,
    )
    inspect(args, api, base, model, key, name, test)


def inspect(args, api, base, model, key, name, test):
    folder = args.folders / key
    folder.mkdir(parents=True, exist_ok=True)
    expected = {filename for _, filename, _ in test}
    if any(path.name not in expected for path in folder.iterdir()):
        raise ValueError("Inspection folder contains other files")
    for p, filename, _ in test:
        dest = folder / filename
        if not dest.exists():
            os.link(p, dest)
        elif not dest.samefile(p):
            raise ValueError("Inspection folder contains a conflicting file")
    registry = "/api/v2/server/inspection-folders"
    try:
        api.call("POST", registry, json=dict(name=name, input=str(folder.resolve())))
    except RuntimeError as error:
        if "folder_outside_roots" not in str(error):
            raise
        print(error, flush=True)
        run = api.call(
            "POST",
            model + "/inspections/upload",
            files=[("files", (n, p.read_bytes())) for p, n, _ in test],
        )
    else:
        run = api.call("POST", model + "/inspections/folder", json=dict(folder=name))
    while True:
        run = api.call("GET", base + "/inspections/" + run["id"])
        if run["state"] not in ("accepted", "running", "queued"):
            break
        time.sleep(3)
    print(key, run["state"], run["processed"], run["counts"], flush=True)
    if run["state"] != "completed" or run["processed"] != len(test):
        raise RuntimeError("Inspection did not process the entire held-out set")
    if key == "cashew":
        review(args, api, base, run, {filename: label for _, filename, label in test})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    for arg in ("install", "visa", "private-b", "private-a", "folders"):
        parser.add_argument("--" + arg, type=Path, required=True)
    parser.add_argument("projects", nargs="+", choices=NAMES)
    args = parser.parse_args()
    with login(
        args,
        "admin",
        (args.install / "admin-password").read_text(encoding="utf-8").strip(),
    ) as api:
        for key in args.projects:
            seed(args, api, key)


if __name__ == "__main__":
    main()
