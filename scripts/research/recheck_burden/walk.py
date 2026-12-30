# Not maintained since 2026-12-26: it sends a pass without having fetched the photo, which the server refuses now. Do not quote its numbers.
"""Walk one unit of the study through the product as a customer does, and record where every photo went and why.

A private server is started in this process on a free local port with its own data folder. Everything goes through
/api/v2: create a good/defect project, import the pool, train with the default settings, read the results and the
workload forecast, designate, inspect batch a, confirm every photo of it by its truth, inspect batch b.
Per-photo rows stay in --out on the server. The summary holds counts only.

  python scripts/research/recheck_burden/walk.py --plan PLAN.json --out DIR [--task classification|anomaly]
      [--layout upload|part-folders|one-folder] [--stored-rule product|pass-line]

--layout how the photos arrive: one browser upload (default), a server folder with one subfolder per part, or a server
folder with all photos side by side. --stored-rule pass-line is a PROTOTYPE that exists only inside this process: the
stored evaluation then counts a defect as missed when it reaches the pass cutoff, and no longer when the model merely
calls it good below the cutoff (that photo goes to a person anyway). The product's own rule is not changed.
"""
import argparse
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
import uuid
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
FINISHED = ("completed", "needs_review", "aborted", "failed", "interrupted", "stopped", "done")
REASON = "재검 부담 측정"


class Server:
    def __init__(self, work):
        import requests
        import uvicorn
        data = work / "data"
        for name, folder in (("VISION_AI_STUDIO_USER_DATA_DIR", "state"), ("MODU_FLOW_TEMPLATE_DIR", "flows"),
                             ("MODU_SPLIT_MANIFEST_DIR", "splits"), ("MODU_THUMBNAIL_CACHE_DIR", "thumbs")):
            os.environ[name] = str(data / folder)
        self.folders = work / "folders"
        self.folders.mkdir(parents=True)
        os.environ.update(MODU_V2_TRAINING_PROFILE="product", MODU_INSPECTION_ROOTS=str(self.folders),
                          VISION_AI_STUDIO_API_TOKEN=uuid.uuid4().hex)
        (data / "web/assets").mkdir(parents=True)
        from backend.team_server import make_app
        self.app = make_app(data, data / "web", "https://bench.test", behind_proxy=True)
        self.data = data
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        self.server = uvicorn.Server(uvicorn.Config(self.app, host="127.0.0.1", port=port, log_level="warning",
                                                    access_log=False, timeout_graceful_shutdown=5))
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        deadline = time.monotonic() + 120
        while not self.server.started:
            if time.monotonic() > deadline or not self.thread.is_alive():
                raise RuntimeError("server did not start")
            time.sleep(.05)
        self.base = f"http://127.0.0.1:{port}/api/v2"
        self.http = requests.Session()
        self.http.headers["X-Vision-Token"] = self.app.state.core.state.api_token

    def call(self, method, path, **kwargs):
        for attempt in range(3):
            try:
                r = self.http.request(method, self.base + path, timeout=1800, **kwargs)
                break
            except OSError:   # an idle keep-alive connection the server closed
                if method != "GET" or attempt == 2:
                    raise
        if r.status_code >= 400:
            raise RuntimeError(f"{method} {path.split('/')[-1]}: {r.status_code} {r.text[:400]}")
        return r.json() if r.content else None

    def wait(self, base, job):
        while True:
            state = self.call("GET", f"{base}/jobs/{job}")
            if state["state"] in ("done", "failed", "stopped"):
                if state["state"] != "done":
                    raise RuntimeError(f"job {state['state']}: {str(state.get('failure') or state.get('message'))[:400]}")
                return state
            time.sleep(1)

    def stop(self):
        self.server.should_exit = True
        self.thread.join(60)


def name_of(row):
    """A neutral, unique file name: the truth never appears in what the product inspects."""
    path, _, sha = row
    return sha[:20] + Path(path).suffix.lower()


def parts_of(rows):
    return [("files", (name_of(row), Path(row[0]).read_bytes(), "application/octet-stream")) for row in rows]


def create(server, task, pool):
    goods, bad = ("good", "defect")
    body = dict(name="recheck-" + uuid.uuid4().hex[:6], task=task)
    if task == "classification":
        body.update(variant="goodbad", normalLabel=goods)
    project = server.call("POST", "/projects", json=body)["id"]
    base = f"/projects/{project}"
    size = 25 if any(Path(r[0]).stat().st_size > 4e6 for r in pool[:5]) else 100
    for start in range(0, len(pool), size):
        chunk = pool[start:start + size]
        data = [("relativePaths", f"{goods if row[1] == 'good' else bad}/{name_of(row)}") for row in chunk]
        job = server.call("POST", f"{base}/imports", files=parts_of(chunk), data=data,
                          headers={"Idempotency-Key": f"{project}-{start}"})
        server.wait(base, job["id"])
    return project, base


def photo_rows(server, base, run):
    rows, after = [], 0
    while True:
        page = server.call("GET", f"{base}/inspections/{run}/photos", params=dict(after=after, limit=500))
        rows += page["items"]
        if not page.get("nextCursor"):
            return rows
        after = page["nextCursor"]


def inspect(server, base, model, rows, *, folder=None):
    """Upload the photos (or point the product at a server folder) and wait for the inspection to finish."""
    began = time.monotonic()
    if folder is None:
        run = server.call("POST", f"{base}/models/{model}/inspections/upload", files=parts_of(rows))
    else:
        run = server.call("POST", f"{base}/models/{model}/inspections/folder", json=dict(folder=str(folder)))
    while True:
        status = server.call("GET", f"{base}/inspections/{run['id']}")
        if status.get("state") in FINISHED:
            break
        time.sleep(1)
    return run["id"], status, photo_rows(server, base, run["id"]), round(time.monotonic() - began)


def uploads(rows, limit=60e6, photos=500):
    """One browser upload has a size limit; a larger batch arrives as several."""
    chunk, size = [], 0
    for row in rows:
        n = Path(row[0]).stat().st_size
        if chunk and (size + n > limit or len(chunk) == photos):
            yield chunk
            chunk, size = [], 0
        chunk.append(row)
        size += n
    yield chunk


def ledger(server, project):
    """The evidence units as the product counts them, read from its decision ledger."""
    import sqlite3
    from backend.api.v2 import decision_records
    found = [p for p in server.data.rglob(decision_records.FILE) if project in str(p)]
    if not found:
        return []
    with sqlite3.connect(f"file:{found[0]}?mode=ro", uri=True) as db:
        return [json.loads(body) for body, in db.execute("select body from decisions order by at,id")]


def administrator(server):
    """The first administrator of this throwaway server, signed in as the settings screen does."""
    import secrets
    from fastapi.testclient import TestClient
    from backend.team_server import COOKIE, SessionPolicy, TeamAccess
    accounts, password = server.app.state.core.state.team_accounts, secrets.token_urlsafe(24)
    accounts.bootstrap("admin", password)
    session = accounts.login("admin", password, transport="cookie")
    core, origin = server.app.state.core, "https://bench.test"
    client = TestClient(TeamAccess(core, core, accounts, origin, SessionPolicy.from_environment()), base_url=origin,
                        headers={"Origin": origin, "X-CSRF-Token": session["csrf_token"]})
    client.cookies.set(COOKIE, session["token"])
    return client


def lay_out(server, name, rows, layout):
    """Copy a batch below the inspection root and register it. Folder names carry an arbitrary number, never the truth."""
    root = server.folders / name
    for row in rows:
        target = root / (f"part-{name_of(row)[:12]}" if layout == "part-folders" else ".") / name_of(row)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(row[0], target)
    server.admin = getattr(server, "admin", None) or administrator(server)
    r = server.admin.post("/api/v2/server/inspection-folders", json=dict(name=name, input=str(root)))
    if r.status_code != 201:
        raise RuntimeError(f"folder registration: {r.status_code} {r.text[:300]}")
    return name


def pass_line_rule():
    """Prototype of the stored rule on what would really have passed. Lives in this process only."""
    from backend.api.v2 import designation
    designation.has_misses = lambda facts: bool(facts and (facts.get("missed") or facts.get("missedLocations")))


def truth_of(rows):
    return {name_of(r): r[1] for r in rows}


def counts(rows, truth):
    base = lambda name: name.rsplit("/", 1)[-1]   # noqa: E731
    table = Counter((truth[base(r["name"])], r.get("verdict")) for r in rows)
    reasons = Counter((truth[base(r["name"])], r.get("reasonCode") or r.get("reason") or "none")
                      for r in rows if r.get("verdict") != "OK")
    n = lambda t, v: table[(t, v)]   # noqa: E731
    review = n("good", "REVIEW") + n("defect", "REVIEW")
    return dict(photos=len(rows), good=sum(v for (t, _), v in table.items() if t == "good"),
                defects=sum(v for (t, _), v in table.items() if t == "defect"),
                goodPassed=n("good", "OK"), goodReview=n("good", "REVIEW"), goodRejected=n("good", "NG"),
                defectPassed=n("defect", "OK"), defectReview=n("defect", "REVIEW"), defectRejected=n("defect", "NG"),
                review=review, reasons={f"{t}|{r}": v for (t, r), v in sorted(reasons.items())},
                withoutReason=sum(v for (_, r), v in reasons.items() if r == "none" and True))


def confirm(server, base, run, status, rows, truth):
    """One person confirms every photo of the batch, in arrival order, by its truth."""
    for r in rows:
        body = dict(decision="OK" if truth[r["name"].rsplit("/", 1)[-1]] == "good" else "NG")
        if r.get("verdict") != "REVIEW":
            body.update(override=True, revision=r.get("decisionRevision", 1), policyRevision=status.get("policyRevision"))
        server.call("POST", f"{base}/inspections/{run}/photos/{r['id']}/decision", json=body)


def evidence(server, base, model, project, truth):
    """What the product counted after the confirmations, next to the parts a person actually confirmed."""
    from backend.api.v2 import field_evidence
    forecast = server.call("GET", f"{base}/models/{model}/routing-forecast")
    rows = [r for r in ledger(server, project) if (r.get("fieldAssignment") or {}).get("key") and r.get("humanVerdict")]
    out = dict(stored=forecast.get("stored"), field=forecast.get("field"), held=forecast.get("held"),
               holdReason=forecast.get("holdReason"), fastest=forecast.get("fastest"))
    if rows:
        units = field_evidence.unified_bundles(rows)
        defects = [r for r in rows if r["humanVerdict"] == "NG"]
        merged = Counter(units[r["fieldAssignment"]["bundle"]] for r in defects)
        truths = {}
        for r in rows:
            truths.setdefault(units[r["fieldAssignment"]["bundle"]], set()).add(r["humanVerdict"])
        out.update(confirmedPhotos=len(rows), confirmedDefectPhotos=len(defects), defectUnits=len(merged),
                   largestDefectUnit=max(merged.values(), default=0), units=len(truths),
                   unitsWithBothTruths=sum(len(v) > 1 for v in truths.values()))
    return out


def model_view(server, base, model):
    result = server.call("GET", f"{base}/models/{model}/results")
    policy = result.get("validationPolicy") or {}
    keep = ("effectiveThreshold", "effectiveDefectThreshold", "reason", "independentDefects", "independentMisses",
            "missRateUpper95", "counts", "trainingCutoff", "reviewAllNormal")
    return dict(split=result.get("split"), total=result.get("total"), correct=result.get("correct"),
                family=result.get("family"), confusion=(result.get("confusion") or {}).get("cells"),
                facts=result.get("evaluationFacts"), policy={k: policy.get(k) for k in keep if k in policy})


def slim(rows, truth):
    out = []
    for r in rows:
        a = r.get("fieldAssignment") or {}
        out.append(dict(name=r["name"], truth=truth[r["name"].rsplit("/", 1)[-1]], verdict=r.get("verdict"),
                        reason=r.get("reasonCode") or r.get("reason"), prediction=r.get("prediction"),
                        confidence=r.get("confidence"), score=r.get("score"), wouldPass=a.get("wouldPass"),
                        stream=a.get("stream"), verdictAtThreshold=r.get("verdictAtThreshold")))
    return out


def walk(args):
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    # Good and defective parts arrive mixed, in the order of their content hash.
    parts = {k: v if k == "pool" else sorted(v, key=lambda r: r[2]) for k, v in plan["parts"].items()}
    truth = {k: v for rows in parts.values() for k, v in truth_of(rows).items()}
    args.out.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="recheck-"))
    report = dict(unit=plan["unit"], task=args.task, layout=args.layout, storedRule=args.stored_rule, head=os.environ.get("RECHECK_HEAD"),
                  sizes={k: dict(Counter(r[1] for r in v)) for k, v in parts.items()}, seconds={})
    kept = {}
    server = Server(work)
    if args.stored_rule == "pass-line":
        pass_line_rule()

    def batch(name):
        folder = None if args.layout == "upload" else lay_out(server, name, parts[name], args.layout)
        return inspect(server, base, model, parts[name], folder=folder)
    try:
        clock = time.monotonic()

        def lap(name):
            nonlocal clock
            report["seconds"][name] = round(time.monotonic() - clock)
            clock = time.monotonic()
        project, base = create(server, args.task, parts["pool"])
        lap("import")
        done = server.wait(base, server.call("POST", f"{base}/training", json={})["id"])
        lap("train")
        model = done["modelId"]
        report["model"] = model_view(server, base, model)
        preview = server.call("GET", f"{base}/models/{model}/designation-preview")
        server.call("PUT", f"{base}/models/{model}/active",
                    json=dict(reason=REASON) if preview.get("reasonRequired") else {})
        forecast = server.call("GET", f"{base}/models/{model}/routing-forecast")
        report["forecast"] = dict(evaluation=forecast.get("evaluation"), daily=forecast.get("daily"),
                                  stored=forecast.get("stored"), field=forecast.get("field"),
                                  defectPhotosToAdd=forecast.get("defectPhotosToAdd"))
        lap("designate")
        if parts["a"]:
            run, status, rows, _ = batch("a")
            lap("inspect-a")
            report["a"] = counts(rows, truth)
            kept["a"] = slim(rows, truth)
            confirm(server, base, run, status, rows, truth)
            lap("confirm-a")
            report["evidence"] = evidence(server, base, model, project, truth)
        rows = []
        for chunk in uploads(parts["b"]) if args.layout == "upload" else [parts["b"]]:
            _, _, found, _ = inspect(server, base, model, chunk) if args.layout == "upload" else batch("b")
            rows += found
        lap("inspect-b")
        report["b"] = counts(rows, truth)
        kept["b"] = slim(rows, truth)
    finally:
        server.stop()
        shutil.rmtree(work, ignore_errors=True)
    stem = "-".join([plan["unit"], args.task] + [v for v in (args.layout, args.stored_rule) if v not in ("upload", "product")])
    (args.out / f"{stem}-rows.json").write_text(json.dumps(kept), encoding="utf-8")
    (args.out / f"{stem}.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--task", choices=("classification", "anomaly"), default="classification")
    parser.add_argument("--layout", choices=("upload", "part-folders", "one-folder"), default="upload")
    parser.add_argument("--stored-rule", choices=("product", "pass-line"), default="product")
    walk(parser.parse_args())
