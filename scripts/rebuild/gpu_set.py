"""Train and judge with every model family of an installed product on a GPU server, and compare devices.

The program is the caller of an installation made by ``deploy/install`` (``--install DIR``, with its own data folder
``--data DIR``). It starts that installation's own ``deploy/run``, works through the product's API in team mode and
stops the server again. It starts and collects only: nothing of the product is replaced.

    gpu_set.py photos  --out DIR                 write the synthetic training and judging photos
    gpu_set.py train   --family NAME [--device cpu|cuda]
    gpu_set.py judge   --as gpu|cpu [--families a,b]
    gpu_set.py compare                           verdicts of the same photos, judged on the GPU and on the CPU
    gpu_set.py lease                             queue, cancel, a killed engine and a killed worker, with one GPU
    gpu_set.py nogpu                             what the product says with the devices hidden (uses no GPU)

Run every GPU part through scripts/rebuild/gpu_lane.sh (docs/rebuild/gpu-lane-2026-12-29.md). Results are JSON files
in ``--results DIR``; they stay on the server.
"""
import argparse
from contextlib import contextmanager
import hashlib
import json
import math
import os
from pathlib import Path
import random
import signal
import socket
import statistics
import subprocess
import sys
import time

FAMILIES = {
    # name: (project body, advanced settings; None = the setting the product chooses by itself)
    "quick": (dict(task="classification", variant="goodbad", normalLabel="양품"), None),
    "classifier": (dict(task="classification", variant="goodbad", normalLabel="양품"), dict(model="efficientnet_b0")),
    "patch": (dict(task="classification", variant="goodbad", normalLabel="양품"), dict(model="patch_resnet18", epochs=3)),
    "detection": (dict(task="detection"), None),
    "segmentation": (dict(task="segmentation"), None),
    "oriented": (dict(task="detection"), dict(model="oriented_yolox_tiny", epochs=40)),
    "rfdetr": (dict(task="detection"), dict(model="rfdetr_nano_obb")),
    "anomaly": (dict(task="anomaly"), None),
}
KNOWN = FAMILIES
SIZE = (480, 360)


# ------------------------------------------------------------------ photos

def photo(index, contrast):
    """A textured part with one dark rotated scratch of the given contrast in grey levels (0: a good part)."""
    import cv2
    import numpy as np
    rng = np.random.default_rng(1000 + index)
    w, h = SIZE
    image = np.full((h, w), 150.0) + cv2.GaussianBlur(rng.normal(0, 60, (h, w)), (0, 0), 6) + rng.normal(0, 5, (h, w))
    truth = None
    if contrast:
        long_, short = float(rng.uniform(50, 100)), float(rng.uniform(10, 18))
        angle = float(rng.uniform(-90, 89))
        cx, cy = float(rng.uniform(80, w - 80)), float(rng.uniform(80, h - 80))
        corners = cv2.boxPoints(((cx, cy), (long_, short), angle))
        mask = np.zeros((h, w), np.uint8)
        cv2.fillPoly(mask, [np.round(corners).astype(np.int32)], 255)
        image -= contrast * cv2.GaussianBlur(mask, (0, 0), 1).astype(float) / 255
        truth = dict(cx=cx, cy=cy, width=long_, height=short, angle=angle, corners=corners.tolist())
    grey = np.clip(image, 0, 255).astype(np.uint8)
    return np.dstack([grey, grey, np.clip(grey.astype(int) + 6, 0, 255).astype(np.uint8)]), truth


def make_photos(out, train_bad=90, train_good=50, judge=360):
    import cv2
    rng = random.Random(23)
    rows = []
    for part in ("train", "judge"):
        (out / part).mkdir(parents=True, exist_ok=True)
    plan = [("train", rng.uniform(16, 70)) for _ in range(train_bad)] + [("train", 0)] * train_good
    # Two of three judged photos carry a scratch, most of them faint, so that many scores lie near the pass line.
    plan += [("judge", 0 if i % 3 == 0 else rng.uniform(3, 34)) for i in range(judge)]
    for index, (part, contrast) in enumerate(plan):
        image, truth = photo(index, contrast)
        name = f"p{index:04d}.png"
        cv2.imwrite(str(out / part / name), image)
        rows.append(dict(name=name, part=part, contrast=round(contrast, 2), truth=truth))
    (out / "truth.json").write_text(json.dumps(rows), encoding="utf-8")
    print(len(rows), "photos in", out)


# ------------------------------------------------------------------ server

@contextmanager
def server(args, *, device="cuda", inspection="auto", visible=None, log="service", extra=None):
    """The installation's own ``deploy/run`` with the variables of its service environment file."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    if subprocess.check_output(["ss", "-Hltn", "sport", "=", f":{port}"]).strip():
        raise RuntimeError("port already in use")
    if visible is None:
        visible = (subprocess.check_output(["nvidia-smi", "--query-gpu=uuid", "--format=csv,noheader"],
                                                   text=True, encoding="utf-8", errors="replace").split()[0]) if device == "cuda" else ""
    keep = ("HOME", "USER", "LOGNAME", "PATH", "LANG", "TMPDIR", "LD_LIBRARY_PATH", "OMP_NUM_THREADS", "MKL_NUM_THREADS",
            "OPENBLAS_NUM_THREADS", "HF_HUB_OFFLINE", "VISION_AI_STUDIO_USER_DATA_DIR", "MODU_FLOW_TEMPLATE_DIR",
            "MODU_SPLIT_MANIFEST_DIR", "MODU_THUMBNAIL_CACHE_DIR")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    hooks = args.results / "threads"
    hooks.mkdir(exist_ok=True)
    (hooks / "sitecustomize.py").write_bytes(Path(__file__).with_name("gpu_threads.py").read_bytes())
    env.update(PYTHONPATH=str(hooks), MV_DATA=str(args.data), MV_DEVICE=device, MV_TIMEZONE="Asia/Seoul", CUDA_VISIBLE_DEVICES=visible,
               PRETRAINED_WEIGHTS_CACHE_DIR=str(args.data / "state/getitune-weights"),
               MODU_INSPECTION_ROOTS=str(args.photos), PYTHONDONTWRITEBYTECODE="1", **(extra or {}))
    if inspection == "cpu":
        env["MV_INSPECTION_DEVICE"] = "cpu"
    origin = f"https://localhost:{port}"
    path = args.results / f"{log}.log"
    with path.open("w", encoding="utf-8") as stream:
        child = subprocess.Popen(
            ["deploy/run", "--host", "127.0.0.1", "--port", str(port), "--origin", origin,
             "--cert", str(args.data / "tls/server.crt"), "--key", str(args.data / "tls/server.key")],
            cwd=args.install, env=env, stdout=stream, stderr=subprocess.STDOUT)
    try:
        import requests
        for _ in range(240):
            if child.poll() is not None:
                raise SystemExit("server ended: " + path.read_text(encoding="utf-8")[-3000:])
            try:
                if requests.get(origin + "/health", verify=str(args.data / "tls/server.crt"), timeout=2).ok:
                    break
            except requests.RequestException:
                time.sleep(.25)
        for line in path.read_text(encoding="utf-8").splitlines():
            if "검사 판정" in line or "조치" in line:
                print("SERVER", line, flush=True)
        args.server_pid = child.pid
        yield origin
    finally:
        child.send_signal(signal.SIGTERM)
        try:
            child.wait(90)
        except subprocess.TimeoutExpired:
            print("SERVER did not stop within 90 s, pid", child.pid)
            child.kill()
            child.wait()


def client(args, origin):
    sys.path.insert(0, str(args.install))
    from scripts.rebuild.installed_smoke import Smoke
    import requests
    api = Smoke.__new__(Smoke)
    api.origin, api.http = origin, requests.Session()
    api.http.trust_env = False
    api.http.verify = str(args.data / "tls/server.crt")
    api.http.headers["Origin"] = origin
    api.call("POST", "/api/session/login", json=dict(username="admin", password=os.environ["GPU_SET_SECRET"]))
    api.http.headers["X-CSRF-Token"] = api.http.cookies["__Host-mv-csrf"]
    api.device, api.device_checked = None, None
    return api


def compute_apps():
    return subprocess.run(["nvidia-smi", "--query-compute-apps=pid,gpu_uuid,used_memory", "--format=csv,noheader"],
                          capture_output=True, text=True, encoding="utf-8", errors="replace").stdout.strip().splitlines()


def leases(api):
    found = api.v2("GET", "/server/gpus")
    return [dict(index=d["index"], logicalIndex=d["logicalIndex"], name=d["name"], heldBy=d["heldBy"],
                 freeMiB=d["freeMiB"], externalProcess=d["externalProcess"]) for d in found["devices"]]


# ------------------------------------------------------------------ training

def fill(args, api, family, base):
    rows = [r for r in json.loads((args.photos / "truth.json").read_text(encoding="utf-8")) if r["part"] == "train"]
    body, _ = KNOWN[family]
    read = lambda r: (args.photos / "train" / r["name"]).read_bytes()  # noqa: E731
    if body["task"] == "classification":
        api.import_photos(base, [(r["name"], read(r), "image/png") for r in rows],
                          [f"사진/{'불량' if r['truth'] else '양품'}/{r['name']}" for r in rows])
    elif body["task"] == "anomaly":
        for label, bad in (("good", False), ("defect", True)):
            api.import_photos(base, [(r["name"], read(r), "image/png") for r in rows if bool(r["truth"]) == bad],
                              data=dict(label=label))
    elif body["task"] == "segmentation":
        files = []
        for r in rows:
            files.append((r["name"], read(r), "image/png"))
            shapes = [dict(label="긁힘", shape_type="polygon", points=r["truth"]["corners"])] if r["truth"] else []
            files.append((Path(r["name"]).stem + ".json", json.dumps(dict(
                imagePath=r["name"], imageWidth=SIZE[0], imageHeight=SIZE[1], shapes=shapes)).encode(), "application/json"))
        api.import_photos(base, files)
    else:
        from backend.engine.oriented_geometry import minimum_box
        api.v2("POST", base + "/labels", json={"name": "긁힘"})
        api.import_photos(base, [(r["name"], read(r), "image/png") for r in rows])
        known = {r["name"]: r for r in rows}
        for item in everything(api, base + "/photos"):
            truth, boxes = known[item["name"]]["truth"], []
            if truth:
                turned = minimum_box(truth["corners"])
                x, y, w, h = map(float, turned.envelope())
                boxes = [dict(id="b0", cls="긁힘", x=x, y=y, w=w, h=h)]
                if family in ("oriented", "rfdetr"):
                    boxes[0]["rotated"] = turned.model_dump()
            api.v2("PUT", f"{base}/photos/{item['id']}/annotation", json=dict(revision=0, reviewed=True, boxes=boxes))


def everything(api, path, limit=200, cursor="cursor"):
    rows, after = [], None
    while True:
        page = api.v2("GET", path, params={"limit": limit, **({cursor: after} if after else {})})
        rows += page["items"]
        after = page.get("nextCursor")
        if not after:
            return rows


def follow(api, base, job, seconds=3600, until=None):
    """Poll a training like the training screen does; keep every change with the lease and the GPU processes."""
    begin, seen, last = time.monotonic(), [], None
    while True:
        state = api.v2("GET", f"{base}/jobs/{job}")
        key = tuple(state.get(k) for k in ("state", "stage", "engineStage", "device", "queueReason", "waitReason"))
        if key != last:
            last = key
            seen.append(dict(at=round(time.monotonic() - begin, 1), state=state["state"], stage=state.get("stage"),
                             engineStage=state.get("engineStage"), device=state.get("device"), step=state.get("step"),
                             waiting=state.get("waitReason") or state.get("queueReason"), leases=leases(api), apps=compute_apps()))
        if state["state"] in ("done", "failed", "stopped") or until and until(state):
            return state, seen
        if time.monotonic() - begin > seconds:
            raise SystemExit(f"training did not end in {seconds} s: {state}")
        time.sleep(.5)


def new_project(args, api, family, suffix=""):
    body, advanced = KNOWN[family]
    project = api.v2("POST", "/projects", json=dict(name=f"GPU 확인 {family}{suffix} {int(time.time())}", **body))["id"]
    base = f"/projects/{project}"
    fill(args, api, family, base)
    return base, {"speed": "fast", **({"advanced": advanced} if advanced else {})}


def meta_of(args, job):
    path = next(iter(args.data.rglob(f"{job}/model_meta.json")), None)
    if not path:
        return {}
    meta = json.loads(path.read_text(encoding="utf-8"))
    names = ("engine", "recipe", "model", "backbone", "device", "training_device", "visible_gpu_count", "gpu_name", "epochs",
             "peak_reserved_bytes", "peak_allocated_bytes", "input_size", "automaticSetting", "trainingDevice")
    return {k: meta[k] for k in names if k in meta}


def train(args):
    out = args.results / f"train-{args.family}{'' if args.device == 'cuda' else '-cpu'}.json"
    with server(args, device=args.device, inspection="auto" if args.device == "cuda" else "cpu",
                log=f"service-{out.stem}") as origin:
        api = client(args, origin)
        api.register_pretrained(args.pretrained)
        if args.family == "rfdetr":  # the approval an administrator records; earlier versions know none for this file
            weights = args.data / "weights/rfdetr/LibreRFDETRn-obb.pt"
            answer = subprocess.run(["deploy/register-pretrained", hashlib.sha256(weights.read_bytes()).hexdigest(),
                                     "--licence-note", "시험 서버의 GPU 확인용 기록입니다."], cwd=args.install,
                                    env=dict(os.environ, MV_DATA=str(args.data)), capture_output=True, text=True, encoding="utf-8", errors="replace")
            print("PRETRAINED rfdetr_nano_obb register-pretrained exit", answer.returncode, answer.stderr.strip()[-200:], flush=True)
        base, options = new_project(args, api, args.family)
        preflight = api.v2("POST", base + "/training/preflight", json=options)
        if (preflight.get("designationBlocker") or {}).get("code") == "pretrained_required":
            options["confirmations"] = ["pretrained_required"]
        started = time.monotonic()
        job = api.v2("POST", base + "/training", json=options)["id"]
        final, seen = follow(api, base, job)
        seconds = round(time.monotonic() - started, 1)
        record = dict(family=args.family, base=base, job=job, seconds=seconds, state=final["state"], final=final,
                      preflight={k: preflight.get(k) for k in ("device", "status", "memory", "initialization")},
                      seen=seen, meta=meta_of(args, job))
        if final["state"] == "done":
            model = record["model"] = final.get("modelId") or job
            reply = api.v2("GET", f"{base}/models/{model}/results")
            if reply.get("state") == "running" and reply["id"].startswith("eval_"):
                receipt = api.wait(base + "/jobs/" + reply["id"], ("done",))
                reply = receipt.get("result") or api.v2("GET", f"{base}/models/{model}/results")
            record["results"] = reply
            try:
                api.v2("PUT", f"{base}/models/{model}/active", json=dict(reason="GPU 확인용 시험 모델입니다."))
                record["designated"] = True
            except Exception as error:
                record["designated"] = str(error)
        after = time.monotonic()
        while time.monotonic() - after < 20 and any(d["heldBy"] for d in leases(api)):
            time.sleep(.5)
        record["after"] = dict(leases=leases(api), apps=compute_apps())
        out.write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
    shown = {k: record.get(k) for k in ("family", "state", "seconds", "preflight", "meta", "designated", "after")}
    print("TRAINED", json.dumps(shown, ensure_ascii=False), flush=True)
    for row in seen:
        print("  ", row["at"], row["state"], row["stage"], row["engineStage"], row["device"], row["waiting"],
              [d["index"] for d in row["leases"] if d["heldBy"]], row["apps"], flush=True)
    if final["state"] != "done":
        print(json.dumps(final, ensure_ascii=False)[:2000])
    return 0 if final["state"] == "done" else 1


# ------------------------------------------------------------------ judging

def judge(args):
    refused = 0
    with server(args, inspection="auto" if args.place == "gpu" else "cpu", log=f"service-judge-{args.place}") as origin:
        api = client(args, origin)
        folders = api.v2("GET", "/server/inspection-folders")["items"]
        if not any(f["name"] == "judge" for f in folders):
            api.v2("POST", "/server/inspection-folders", json=dict(name="judge", input=str(args.photos / "judge")))
        for family in args.families.split(",") if args.families else FAMILIES:
            source = args.results / f"train-{family}.json"
            made = json.loads(source.read_text(encoding="utf-8")) if source.is_file() else {}
            if "model" not in made:
                print("JUDGED", family, "has no trained model", flush=True)
                refused += 1
                continue
            try:
                judge_family(args, api, family, made["base"], made["model"])
            except Exception as error:  # one refused family must not cost the others their result
                refused += 1
                print("JUDGED", family, args.place, "refused:", str(error)[:500], flush=True)
    return 1 if refused else 0


def judge_family(args, api, family, base, model):
    shown = api.v2("GET", f"{base}/models/{model}/acceleration").get("inspection")
    device = (shown or {}).get("device")
    if (args.place == "gpu" and not str(device).startswith("cuda:")) or (args.place == "cpu" and device != "cpu"):
        raise RuntimeError(f"inspection device mismatch: {shown}")
    started = time.monotonic()
    run = api.v2("POST", f"{base}/models/{model}/inspections/folder", json=dict(folder="judge"))["id"]
    final = api.wait(f"{base}/inspections/{run}", ("completed", "needs_review"), what="inspection", every=.25)
    seconds = time.monotonic() - started
    apps = compute_apps()
    rows = everything(api, f"{base}/inspections/{run}/photos", limit=500, cursor="after")
    if len(rows) != 360 or len({r["name"] for r in rows}) != 360:
        raise ValueError("incomplete folder inspection")
    counts = {v: sum(r.get("verdict") == v for r in rows) for v in ("OK", "NG", "REVIEW")}
    record = dict(family=family, run=run, seconds=seconds, final=final, rows=rows, device=shown, apps=apps)
    target = args.results / f"judge-{family}-{args.place}.json"
    target.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    print("JUDGED", family, args.place, f"{len(rows)} photos {seconds:.1f} s = {1000 * seconds / max(1, len(rows)):.0f} ms",
          counts, "apps", apps, flush=True)
    record["timing"] = timing = api.v2("POST", f"{base}/models/{model}/timing")["timing"]
    target.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    print("TIMING", family, args.place, timing["device"]["name"], timing["medianMs"], "ms p95", timing["p95Ms"], flush=True)


def scores(row):
    boxes = row.get("boxes") or row.get("regions") or []
    top = max((b.get("confidence") or b.get("score") or 0 for b in boxes), default=None)
    return dict(verdict=row.get("verdict"), atLine=row.get("verdictAtThreshold"), good=row.get("heldModelGood"), reason=row.get("reason") or row.get("reasonCode"), score=row.get("score"),
                confidence=row.get("confidence"), prediction=row.get("prediction"), boxes=len(boxes), top=top)


def compare(args):
    worst = 0
    for family, other in [(f, "cpu") for f in FAMILIES] + [(f, "busy") for f in FAMILIES]:
        paths = [args.results / f"judge-{family}-{place}.json" for place in ("gpu", other)]
        if not all(p.is_file() for p in paths):
            if other == "cpu":
                worst += 1
                print("COMPARED", family, "not judged on both devices")
            continue
        pair = [json.loads(p.read_text(encoding="utf-8")) for p in paths]
        if not pair[0]["device"]["device"].startswith("cuda:") or pair[1]["device"]["device"] != "cpu":
            raise RuntimeError(f"{family}: need real GPU and CPU inspections")
        gpu, cpu = ({r["name"]: scores(r) for r in record["rows"]} for record in pair)
        differences, deltas = [], []
        for name in sorted(set(gpu) | set(cpu)):
            a, b = gpu.get(name), cpu.get(name)
            if a is None or b is None or any(a[k] != b[k] for k in ("verdict", "atLine", "good", "reason", "prediction", "boxes")):
                differences.append((name, a, b))
            for key in ("score", "confidence", "top"):
                if a and b and None not in (a[key], b[key]) and (key != "confidence" or a["prediction"] == b["prediction"]):
                    deltas.append(abs(a[key] - b[key]))
                    break
        changed = [d for d in differences if not d[1] or not d[2] or any(d[1][k] != d[2][k] for k in ("verdict", "atLine", "good"))]
        worst += len(changed)
        print("COMPARED", family, "gpu with", other, len(gpu), "photos, verdict or verdict at the pass line differs:", len(changed), "other fields differ:",
              len(differences) - len(changed), "largest score difference:", f"{max(deltas, default=math.nan):.3g}",
              "median:", f"{statistics.median(deltas) if deltas else math.nan:.3g}", flush=True)
        for name, a, b in changed + [d for d in differences if d not in changed][:20]:
            print("  ", name, "GPU", a, other.upper(), b)
    return 1 if worst else 0


# ------------------------------------------------------------------ lease, release and the missing GPU

def start(api, base):
    """The product's own detection training: about three minutes on a GPU, long enough to end it half way."""
    return api.v2("POST", base + "/training", json=dict(speed="fast"))["id"]


def owned(job):
    """Processes of this training, found by the job number in their own command line or environment."""
    found = {}
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            line = (entry / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
        except OSError:
            continue
        if job in line:
            kind = "engine" if "_fit.py" in line else "worker" if "backend.training_cli" in line else "other"
            found.setdefault(kind, []).append(int(entry.name))
    return found


def settle(api, job, seconds=60):
    """Seconds until the lease store holds nothing for the job and no process of it is left."""
    begin = time.monotonic()
    while time.monotonic() - begin < seconds:
        if not owned(job) and not any(job in d["heldBy"] for d in leases(api)):
            return round(time.monotonic() - begin, 1)
        time.sleep(.5)
    return None


def running(state):
    return state["state"] == "running" and state.get("stage") == "training"


def lease(args):
    def say(what, job=None):
        held = {d["index"]: d["heldBy"] for d in leases(api)}
        states = {j[-8:]: (s["state"], s.get("stage"), s.get("device"), s.get("waitReason") or s.get("queueReason"))
                  for j, s in ((j, api.v2("GET", f"{b}/jobs/{j}")) for b, j in jobs)}
        print("LEASE", what, json.dumps(dict(held={k: [j[-8:] for j in v] for k, v in held.items()}, jobs=states,
                                             apps=compute_apps()), ensure_ascii=False), flush=True)

    with server(args, log="service-lease-one") as origin:
        api, jobs = client(args, origin), []
        bases = [new_project(args, api, "detection", f" 예약 {i}")[0] for i in range(2)]
        jobs.append((bases[0], start(api, bases[0])))
        follow(api, *jobs[0], seconds=240, until=running)
        jobs.append((bases[1], start(api, bases[1])))
        say("two trainings asked for, one GPU visible")
        assert api.v2("GET", f"{bases[1]}/jobs/{jobs[1][1]}")["state"] == "queued"
        api.v2("POST", f"{bases[0]}/jobs/{jobs[0][1]}/cancel")
        final, _ = follow(api, *jobs[0], seconds=120)
        delay = settle(api, jobs[0][1])
        print("CANCELLED", final["state"], final.get("cancel"), "free after", delay, "s")
        assert final["state"] == "stopped" and delay is not None
        for kind in ("engine", "worker"):
            if kind == "worker":
                jobs.append((bases[0], start(api, bases[0])))
            base, job = jobs[-1]
            state, _ = follow(api, base, job, seconds=240, until=running)
            assert running(state)
            say("after admission")
            pid, = owned(job)[kind]
            os.kill(pid, signal.SIGKILL)
            final, _ = follow(api, base, job, seconds=240)
            delay = settle(api, job)
            print("ENDED", kind, final["state"], final.get("message"), "free after", delay, "s", flush=True)
            assert delay is not None and final["state"] == "failed"
    return 0


def ocr(args):
    with server(args, log="service-ocr") as origin:
        api = client(args, origin)
        base = "/projects/" + api.v2("POST", "/projects", json=dict(name=f"문자 {int(time.time())}", task="text_reading"))["id"]
        print(api.v2("GET", base + "/training/catalogue")["models"])
        from scripts.rebuild.ocr_benchmark import sample
        rows = {f"{i}.png": sample(i) for i in range(48)}
        api.import_photos(base, [(name, data, "image/png") for name, (_, data) in rows.items()])
        photos = everything(api, base + "/photos")
        config = dict(referencePhotoId=photos[0]["id"], regions=[dict(box=[0, 0, 320, 72], rule=dict(length=9))])
        parent = api.v2("POST", base + "/ocr/readers", json=config)["modelId"]
        model = base + "/models/" + parent
        csv = "photoId,region,text,revision\n" + "".join(
            f"{p['id']},1,{rows[p['name']][0]},0\n" for p in photos)
        api.v2("POST", model + "/ocr/transcripts/import", json={"csv": csv})
        for p in photos:
            api.v2("POST", model + "/photos/" + p["id"] + "/transcript/accept", json={"revision": 1})
        job = api.v2("POST", base + "/training", json={"advanced": {"warmStart": parent, "epochs": 1}})
        print(api.wait(base + "/jobs/" + job["modelId"], ("done",)))


def nogpu(args):
    """What the product says when the GPU is hidden, wrong or not wanted. Uses no GPU."""
    made = next((json.loads(p.read_text(encoding="utf-8")) for p in sorted(args.results.glob("train-quick.json"))), None)
    cases = (("hidden", dict(device="cuda", visible="")), ("wrong", dict(device="cuda", visible="GPU-00000000-0000")),
             ("configured", dict(device="cuda", visible="", extra=dict(MODU_PATCH_ORT_DEVICE="cuda:0"))),
             ("cpu", dict(device="cpu", visible="", inspection="cpu")))
    for name, options in cases:
        with server(args, log=f"service-nogpu-{name}", **options) as origin:
            api = client(args, origin)
            gpus = api.v2("GET", "/server/gpus")
            print("NOGPU", name, "training:", json.dumps(gpus["training"], ensure_ascii=False), "devices:",
                  [(d["index"], d["logicalIndex"]) for d in gpus["devices"]], flush=True)
            base = made["base"]
            estimate = api.v2("GET", base + "/training/estimate")
            print("NOGPU", name, "training screen:", json.dumps(estimate.get("trainingDevice"), ensure_ascii=False))
            for path in ("/training/preflight", "/training"):
                reply = api.http.post(api.origin + "/api/v2" + base + path, json=dict(speed="fast"), timeout=120)
                print("NOGPU", name, path, reply.status_code, reply.text[:500], flush=True)
                if path == "/training" and reply.ok:
                    final, seen = follow(api, base, reply.json()["id"], seconds=900)
                    print("NOGPU", name, "trained:", final["state"], final.get("device"), seen[-1]["at"], "s")
            shown = api.v2("GET", f"{base}/models/{made['model']}/acceleration").get("inspection")
            print("NOGPU", name, "judging:", json.dumps(shown, ensure_ascii=False))
            run = api.v2("POST", f"{base}/models/{made['model']}/inspections/upload", files=[
                ("files", (p.name, p.read_bytes(), "image/png")) for p in sorted((args.photos / "judge").iterdir())[:6]])
            api.wait(f"{base}/inspections/{run['id']}", ("completed", "needs_review"), what="inspection", every=.5)
            rows = api.v2("GET", f"{base}/inspections/{run['id']}/photos")["items"]
            print("NOGPU", name, "judged:", [(r["name"], r["verdict"], r.get("reason")) for r in rows], flush=True)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("photos", "train", "judge", "compare", "lease", "nogpu", "ocr"))
    for name in ("install", "data", "photos", "results", "pretrained"):
        parser.add_argument("--" + name, type=lambda p: Path(p).resolve(), default=None)
    parser.add_argument("--family", choices=KNOWN)
    parser.add_argument("--families", default="")
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cuda")
    parser.add_argument("--as", dest="place", choices=("gpu", "cpu"), default="gpu")
    args = parser.parse_args()
    for name in ("install", "data", "photos", "results", "pretrained"):
        if getattr(args, name) is None:
            value = os.environ.get("GPU_SET_" + name.upper())
            setattr(args, name, Path(value).resolve() if value else None)
    if args.command == "photos":
        return make_photos(args.photos)
    args.results.mkdir(parents=True, exist_ok=True)
    return dict(ocr=ocr, train=train, judge=judge, compare=compare, lease=lease, nogpu=nogpu)[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())
