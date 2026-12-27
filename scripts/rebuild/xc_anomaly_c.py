"""Private-c style run: good photos only (large photos, several views per part), anomaly task.
Hold-out is by lot (folder) so no part appears on both sides. Prints aggregates only."""
from __future__ import annotations

import argparse
import glob
import json
import os
import random
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, os.path.dirname(__file__))
from xc_client import Client  # noqa: E402
from xc_classify import Rec  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True, help="folder with <date>/<product>/<lot>/<photo>.jpg")
    ap.add_argument("--hold-lots", type=int, default=8)
    ap.add_argument("--n-train", type=int, default=0)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--import-only", action="store_true")
    ap.add_argument("--exception", action="store_true")
    ap.add_argument("--skip-def", action="store_true")
    a = ap.parse_args()
    rec = Rec(a.out)
    c = Client()
    rnd = random.Random(a.seed)
    lots = defaultdict(list)
    for p in glob.glob(a.root + "/**/*.jpg", recursive=True):
        lots[str(Path(p).parent)].append(p)
    keys = sorted(lots)
    rnd.shuffle(keys)
    hold_keys, train_keys = keys[:a.hold_lots], keys[a.hold_lots:]
    hold = [p for k in hold_keys for p in sorted(lots[k])]
    train = [p for k in train_keys for p in sorted(lots[k])]
    if a.n_train:
        train = train[:a.n_train]
    info = {"photos": sum(len(v) for v in lots.values()), "lots": len(lots), "trainPhotos": len(train), "holdPhotos": len(hold),
            "holdLots": len(hold_keys), "bytesTrainMiB": round(sum(os.path.getsize(p) for p in train) / 2**20)}
    print(json.dumps(info))
    rec.save("plan", info)
    # unique name per photo (folder-qualified) so the held-out rows can be matched back
    nm = lambda p: "_".join(Path(p).parts[-3:])
    (rec.out / "truth.json").write_text(json.dumps({nm(p): "ok" for p in hold}), encoding="utf-8")
    with rec.step("create"):
        pr = c.create_project(a.name, "anomaly")
    pid = pr["id"]
    files = [(p, f"good/{nm(p)}") for p in train]
    with rec.step("import"):
        jobs, t0 = [], time.time()
        # batches below the single-request limit
        batch, size = [], 0
        for f in files:
            sz = os.path.getsize(f[0])
            if batch and size + sz > 150 * 2**20:
                jobs.append(c.import_files(pid, batch)[0])
                batch, size = [], 0
            batch.append(f)
            size += sz
        if batch:
            jobs.append(c.import_files(pid, batch)[0])
        res = []
        for j in jobs:
            if j.get("_status", 200) >= 400:
                print("IMPORT REFUSED", j)
                rec.save("import-refused", jobs)
                return
            res.append(c.wait_job(pid, j["id"]))
    rec.save("import-jobs", [{k: v for k, v in j.items() if k not in ("keptPhotoIds", "receivedPaths")} for j in res])
    ph, page = c.photos(pid)
    rec.save("photos-page", {"counts": page.get("counts"), "n": len(ph), "dup": page.get("duplicateCount")})
    if a.import_only:
        return
    rec.save("preflight", c.json("POST", f"/api/v2/projects/{pid}/training/preflight", json={"speed": "fast"}))
    with rec.step("train"):
        r = c.call("POST", f"/api/v2/projects/{pid}/training", json={"speed": "fast"})
        tj = r.json()
        rec.save("train-start", {"status": r.status_code, **tj})
        if r.status_code >= 400:
            print("TRAIN REFUSED", r.status_code, r.text[:500])
            return
        j = c.wait_job(pid, tj["id"], poll=5, timeout=14400)
    rec.save("train-job", j)
    rec.save("train-estimates", getattr(c, "estimates", []))
    print("train", j.get("state"), j.get("elapsedSeconds"), json.dumps(j.get("failure") or "")[:300])
    if j.get("state") != "done":
        return
    mid = j["modelId"]
    rec.save("models", c.json("GET", f"/api/v2/projects/{pid}/models"))
    res_ = c.json("GET", f"/api/v2/projects/{pid}/models/{mid}/results")
    rec.save("results", res_)
    rec.save("designation-preview", c.json("GET", f"/api/v2/projects/{pid}/models/{mid}/designation-preview"))
    r = c.call("PUT", f"/api/v2/projects/{pid}/models/{mid}/active", json={"reason": "cross-check"})
    rec.save("designate", {"status": r.status_code, "body": r.json() if r.content else None})
    rec.save("routing-forecast", c.json("GET", f"/api/v2/projects/{pid}/models/{mid}/routing-forecast"))

    def do_inspect(tag):
        with rec.step("inspect-" + tag):
            parts = [("files", (nm(p), open(p, "rb").read(), "application/octet-stream")) for p in hold]
            r = c.call("POST", f"/api/v2/projects/{pid}/models/{mid}/inspections/upload", files=parts)
            rc = r.json()
            rec.save(f"inspect-start-{tag}", {"status": r.status_code, **rc})
            if r.status_code >= 400:
                return None
            jid_ = rc["id"]
            t0 = time.time()
            while time.time() - t0 < 7200:
                st_ = c.json("GET", f"/api/v2/projects/{pid}/inspections/{jid_}")
                if st_.get("state") in ("done", "failed", "stopped", "cancelled", "completed"):
                    break
                time.sleep(3)
        rec.save(f"inspect-status-{tag}", st_)
        rec.save(f"inspect-rows-{tag}", c.json("GET", f"/api/v2/projects/{pid}/inspections/{jid_}/rows", params={"limit": 500}))
        rec.save(f"inspect-photos-{tag}", c.json("GET", f"/api/v2/projects/{pid}/inspections/{jid_}/photos", params={"limit": 500}))
        csv_ = c.call("GET", f"/api/v2/projects/{pid}/inspections/{jid_}/results.csv")
        (rec.out / f"inspect-results-{tag}.csv").write_bytes(csv_.content)
        return jid_

    jid = None if a.skip_def and a.exception else do_inspect("def")
    if a.exception:
        ops = c.json("GET", f"/api/v2/projects/{pid}/operations-status")
        body = {"reason": "cross-check: allow automatic pass to measure over-rejection", "allowException": True,
                "expectedModelId": mid, "expectedRevision": ops["passCriterionRevision"],
                "confirmation": "자동 합격 허용", "expectedRuleRevision": ops["passCriterion"].get("ruleRevision", 0),
                "expectedRegionRevision": ops["passCriterion"].get("regionRevision") or 0}
        r = c.call("PUT", f"/api/v2/projects/{pid}/pass-criterion", json=body)
        rec.save("pass-exception", {"status": r.status_code, "body": r.json() if r.content else None})
        print("exception", r.status_code, r.text[:200])
        jid = do_inspect("exc")
    (rec.out / "times.json").write_text(json.dumps(rec.times), encoding="utf-8")
    (rec.out / "ids.json").write_text(json.dumps({"projectId": pid, "modelId": mid, "inspectionId": jid}), encoding="utf-8")
    print("DONE", json.dumps(rec.times))


if __name__ == "__main__":
    main()
