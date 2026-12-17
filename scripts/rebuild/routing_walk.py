"""Day-one routing walk: train a good/defect classifier, designate it and inspect a folder through /api/v2.

It reproduces the first-time customer walk of docs/rebuild/fresh-eyes-2026-12-12.md (ranked row 1) and prints only
aggregate routing counts: verdict by truth, review reasons, and the number of defect photos that ended as a pass.
Per-photo rows go to --out (keep it outside the repository).

  python scripts/rebuild/routing_walk.py serve-team --data DIR --port N --cert C --key K   (team server, real engine)
  python scripts/rebuild/routing_walk.py walk URL --good DIR --defect DIR [--team PASSWORD] [--out FILE]

Single mode reads the token from VISION_AI_STUDIO_API_TOKEN. Team mode logs in as the bootstrapped administrator.
"""
import argparse
import json
import os
import sys
import time
import uuid
from collections import Counter
from pathlib import Path

SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp"}


def photos(folder, limit):
    found = sorted(p for p in Path(folder).iterdir() if p.suffix.lower() in SUFFIXES)
    return found[:limit] if limit else found


class Client:
    def __init__(self, url, password=None):
        import requests
        self.url = url.rstrip("/")
        self.http = requests.Session()
        self.http.verify = False
        if password is None:
            self.http.headers["X-Vision-Token"] = os.environ["VISION_AI_STUDIO_API_TOKEN"]
        else:
            import urllib3
            urllib3.disable_warnings()
            self.http.headers["Origin"] = self.url
            r = self.http.post(self.url + "/api/session/login", json=dict(username="admin", password=password))
            r.raise_for_status()
            self.http.headers["X-CSRF-Token"] = self.http.cookies.get("__Host-mv-csrf")

    def call(self, method, path, expect=None, **kwargs):
        r = self.http.request(method, self.url + path, timeout=600, allow_redirects=False, **kwargs)
        if expect is not None and r.status_code == expect:
            return r.json()
        if not 200 <= r.status_code < 300:
            raise RuntimeError(f"{method} {path} {r.status_code} {r.text[:2000]}")
        return r.json() if r.content else None

    def wait(self, base, job, limit=3600):
        for _ in range(limit):
            state = self.call("GET", f"{base}/jobs/{job}")
            if state["state"] in ("done", "failed", "stopped"):
                return state
            time.sleep(2)
        raise TimeoutError(job)


def walk(args):
    client = Client(args.url, args.team)
    good, defect = photos(args.good, args.good_count), photos(args.defect, args.defect_count)
    truth = {p.name: "OK" for p in good} | {p.name: "NG" for p in defect}
    report = dict(mode="team" if args.team else "single", photos=len(truth), good=len(good), defects=len(defect))
    if args.project:
        project, model = args.project, args.model
        base = f"/api/v2/projects/{project}"
    else:
        created = client.call("POST", "/api/v2/projects", json=dict(
            name="routing-walk-" + uuid.uuid4().hex[:6], variant="goodbad", normalLabel="good"))
        project = created["id"]
        base = f"/api/v2/projects/{project}"
        listed = [("good", p) for p in good] + [("defect", p) for p in defect]
        for start in range(0, len(listed), 50):
            chunk = listed[start:start + 50]
            files = [("files", (p.name, p.read_bytes(), "image/jpeg")) for _, p in chunk]
            job = client.call("POST", f"{base}/imports", files=files,
                              data={"relativePaths": [f"{label}/{p.name}" for label, p in chunk]},
                              headers={"Idempotency-Key": f"walk-{project}-{start}"})
            assert client.wait(base, job["id"])["state"] == "done", job
        began = time.monotonic()
        done = client.wait(base, client.call("POST", f"{base}/training", json={})["id"])
        assert done["state"] == "done", done
        report["trainingSeconds"] = round(time.monotonic() - began)
        model = done["modelId"]
    report["project"], report["model"] = project, model
    result = client.call("GET", f"{base}/models/{model}/results")
    policy = result.get("validationPolicy") or {}
    report["evaluation"] = dict(split=result.get("split"), total=result.get("total"), correct=result.get("correct"),
                                effectiveThreshold=policy.get("effectiveThreshold"),
                                effectiveDefectThreshold=policy.get("effectiveDefectThreshold"),
                                reason=policy.get("reason"), counts=policy.get("counts"),
                                reviewAllNormal=policy.get("reviewAllNormal"))
    preview = client.call("GET", f"{base}/models/{model}/designation-preview")
    if not preview.get("alreadyDesignated") and not args.run:
        body = dict(reason="일일 판정 경로 점검") if preview.get("reasonRequired") else {}
        client.call("PUT", f"{base}/models/{model}/active", json=body)
    try:
        report["forecast"] = client.call("GET", f"{base}/models/{model}/routing-forecast")
    except Exception as exc:  # a server from before the forecast existed
        report["forecast"] = f"unavailable: {exc}"
    began = time.monotonic()
    if args.run:
        run = dict(id=args.run)
    else:
        files = [("files", (p.name, p.read_bytes(), "image/jpeg")) for p in good + defect]
        run = client.call("POST", f"{base}/models/{model}/inspections/upload", files=files)
    while True:
        status = client.call("GET", f"{base}/inspections/{run['id']}")
        if status.get("state") in ("completed", "needs_review", "aborted", "failed", "stopped"):
            break
        time.sleep(2)
    report["inspectionSeconds"] = round(time.monotonic() - began)
    rows, after = [], 0
    while True:
        page = client.call("GET", f"{base}/inspections/{run['id']}/photos", params=dict(after=after, limit=500))
        rows += page["items"]
        if not page.get("nextCursor"):
            break
        after = page["nextCursor"]
    table = Counter((truth.get(r["name"]), r.get("verdict")) for r in rows)
    report["inspection"] = dict(
        state=status.get("state"), rows=len(rows),
        verdicts=dict(Counter(r.get("verdict") for r in rows)),
        byTruth={f"{t}->{v}": n for (t, v), n in sorted(table.items(), key=str)},
        reasons=dict(Counter(r.get("reasonCode") for r in rows if r.get("verdict") == "REVIEW")),
        defectPassed=sum(truth.get(r["name"]) == "NG" and r.get("verdict") == "OK" for r in rows),
        confidentDefectReview=sum(r.get("verdict") == "REVIEW" and r.get("prediction") == "defect"
                                  and (r.get("confidence") or 0) >= .995 for r in rows),
        rejectedByTruth=dict(Counter(truth.get(r["name"]) for r in rows if r.get("verdict") == "NG")))
    if args.out:
        Path(args.out).write_text("\n".join(json.dumps(dict(name=r["name"], truth=truth.get(r["name"]),
            verdict=r.get("verdict"), reason=r.get("reasonCode"), prediction=r.get("prediction"),
            confidence=r.get("confidence")), ensure_ascii=False) for r in rows), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=1))


def serve_team(args):
    import uvicorn
    data = Path(args.data).resolve()
    for name, folder in [("VISION_AI_STUDIO_USER_DATA_DIR", "state"), ("MODU_FLOW_TEMPLATE_DIR", "flows"),
                         ("MODU_SPLIT_MANIFEST_DIR", "splits"), ("MODU_THUMBNAIL_CACHE_DIR", "thumbs")]:
        os.environ[name] = str(data / folder)
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from backend.team_server import make_app
    origin = f"https://localhost:{args.port}"
    app = make_app(data, Path(args.dist).resolve() if args.dist else data / "dist", origin, args.device)
    try:
        app.state.accounts.bootstrap("admin", args.password)
    except Exception as exc:  # already bootstrapped on a reused data folder
        print("bootstrap skipped:", exc, flush=True)
    uvicorn.run(app, host="127.0.0.1", port=args.port, ssl_certfile=args.cert, ssl_keyfile=args.key, access_log=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    w = sub.add_parser("walk")
    w.add_argument("url")
    w.add_argument("--good", required=True)
    w.add_argument("--defect", required=True)
    w.add_argument("--good-count", type=int, default=250)
    w.add_argument("--defect-count", type=int, default=100)
    w.add_argument("--team", metavar="PASSWORD")
    w.add_argument("--project")
    w.add_argument("--model")
    w.add_argument("--run", help="read an inspection that already ran instead of starting one")
    w.add_argument("--out")
    s = sub.add_parser("serve-team")
    s.add_argument("--data", required=True)
    s.add_argument("--dist")
    s.add_argument("--port", type=int, required=True)
    s.add_argument("--cert", required=True)
    s.add_argument("--key", required=True)
    s.add_argument("--device", default="cpu", help="training device preference, e.g. cuda")
    s.add_argument("--password", default=os.environ.get("MV_WALK_PASSWORD", "fixture-password-123"))
    args = parser.parse_args()
    (walk if args.command == "walk" else serve_team)(args)
