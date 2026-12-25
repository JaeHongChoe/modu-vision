"""Real-data cross-check: one customer-style classification run through API v2.

Everything private stays on the server: raw responses are written under --out;
only aggregate numbers are printed. Paths come from arguments (no defaults).
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(__file__))
from xc_client import Client  # noqa: E402


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def unique(paths):
    seen, out = {}, []
    for p in paths:
        d = sha(p)
        if d in seen:
            continue
        seen[d] = p
        out.append(p)
    return out, len(paths) - len(out)


class Rec:
    def __init__(self, out):
        self.out = Path(out)
        self.out.mkdir(parents=True, exist_ok=True)
        self.n = 0
        self.times = {}

    def save(self, name, obj):
        self.n += 1
        (self.out / f"{self.n:02d}-{name}.json").write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")

    def step(self, name):
        rec = self

        class _S:
            def __enter__(s):
                s.t = time.time()
                print(f"[{name}] ...", flush=True)

            def __exit__(s, *a):
                rec.times[name] = round(time.time() - s.t, 2)
                print(f"[{name}] {rec.times[name]}s", flush=True)

        return _S()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--good", required=True)
    ap.add_argument("--bad", required=True)
    ap.add_argument("--n-good", type=int, default=0, help="0 = all remaining after hold-out")
    ap.add_argument("--n-bad", type=int, default=0)
    ap.add_argument("--hold-good", type=int, default=60)
    ap.add_argument("--hold-bad", type=int, default=8)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--speed", default="fast")
    ap.add_argument("--task", default="classification")
    ap.add_argument("--fold", type=int, default=-1, help="disjoint hold-out slice index (hold sizes per slice)")
    ap.add_argument("--exception", action="store_true", help="after designation allow automatic pass (manager exception)")
    ap.add_argument("--no-predict-tally", action="store_true")
    ap.add_argument("--skip-def", action="store_true", help="with --exception: inspect only after the exception (same photos twice are inherited as review)")
    a = ap.parse_args()

    rec = Rec(a.out)
    c = Client()
    rnd = random.Random(a.seed)
    good, dg = unique(sorted(glob.glob(a.good + "/*")))
    bad, db = unique(sorted(glob.glob(a.bad + "/*")))
    # a photo whose bytes equal a defective photo must not stay a good example
    bad_hashes = {sha(p) for p in bad}
    good = [p for p in good if sha(p) not in bad_hashes]
    rnd.shuffle(good)
    rnd.shuffle(bad)
    if a.fold >= 0:
        gs, bs = slice(a.fold * a.hold_good, (a.fold + 1) * a.hold_good), slice(a.fold * a.hold_bad, (a.fold + 1) * a.hold_bad)
        hold_g, pool_g = good[gs], good[:gs.start] + good[gs.stop:]
        hold_b, pool_b = bad[bs], bad[:bs.start] + bad[bs.stop:]
    else:
        hold_g, pool_g = good[:a.hold_good], good[a.hold_good:]
        hold_b, pool_b = bad[:a.hold_bad], bad[a.hold_bad:]
    if a.n_good:
        pool_g = pool_g[:a.n_good]
    if a.n_bad < 0:
        pool_b = []
    elif a.n_bad:
        pool_b = pool_b[:a.n_bad]
    info = {"uniqueGood": len(good), "uniqueBad": len(bad), "dupGoodRemoved": dg, "dupBadRemoved": db,
            "trainGood": len(pool_g), "trainBad": len(pool_b), "holdGood": len(hold_g), "holdBad": len(hold_b)}
    print(json.dumps(info))
    rec.save("plan", info)
    GL, BL = ("good", "defect") if a.task == "anomaly" else ("ok", "ng")
    truth = {os.path.basename(p): "ok" for p in hold_g}
    truth.update({os.path.basename(p): "ng" for p in hold_b})
    local = {os.path.basename(p): p for p in good + bad}
    (rec.out / "truth.json").write_text(json.dumps(truth), encoding="utf-8")

    with rec.step("create"):
        pr = c.create_project(a.name, a.task, **({"normalLabel": "ok"} if a.task == "classification" else {}))
    pid = pr["id"]
    rec.save("project-created", pr)
    files = [(p, f"{GL}/{os.path.basename(p)}") for p in pool_g] + [(p, f"{BL}/{os.path.basename(p)}") for p in pool_b]
    with rec.step("import"):
        jobs = c.import_files(pid, files)
        j = c.wait_job(pid, jobs[0]["id"])
    rec.save("import-job", {k: v for k, v in j.items() if k not in ("keptPhotoIds", "receivedPaths")})
    ph, page = c.photos(pid)
    rec.save("photos-page", {"counts": page.get("counts"), "dup": page.get("duplicateCount"),
                             "n": len(ph), "splits": {s: sum(1 for x in ph if x["split"] == s) for s in ("train", "val", "test")}})
    rec.save("project-after-import", c.project(pid))
    rec.save("preflight", c.json("POST", f"/api/v2/projects/{pid}/training/preflight", json={"speed": a.speed}))
    rec.save("estimate", c.json("GET", f"/api/v2/projects/{pid}/training/estimate", params={"speed": a.speed}))
    with rec.step("train"):
        r = c.call("POST", f"/api/v2/projects/{pid}/training", json={"speed": a.speed})
        tj = r.json()
        rec.save("train-start", {"status": r.status_code, **tj})
        if r.status_code >= 400:
            print("TRAIN REFUSED", r.status_code, r.text[:400])
            (rec.out / "times.json").write_text(json.dumps(rec.times), encoding="utf-8")
            return
        j = c.wait_job(pid, tj["id"], poll=3)
    rec.save("train-job", j)
    rec.save("train-estimates", getattr(c, "estimates", []))
    print("train state", j.get("state"), j.get("elapsedSeconds"), (j.get("failure") or ""))
    if j.get("state") != "done":
        (rec.out / "times.json").write_text(json.dumps(rec.times), encoding="utf-8")
        return
    mid = j.get("modelId")
    models = c.json("GET", f"/api/v2/projects/{pid}/models")
    rec.save("models", models)
    with rec.step("results"):
        res = c.json("GET", f"/api/v2/projects/{pid}/models/{mid}/results")
    rec.save("results", res)
    prev = c.json("GET", f"/api/v2/projects/{pid}/models/{mid}/designation-preview")
    rec.save("designation-preview", prev)
    with rec.step("designate"):
        r = c.call("PUT", f"/api/v2/projects/{pid}/models/{mid}/active", json={"reason": "cross-check"})
    rec.save("designate", {"status": r.status_code, "body": r.json() if r.content else None})
    rec.save("designations", c.json("GET", f"/api/v2/projects/{pid}/designations"))
    rec.save("project-after-designate", c.project(pid))
    if not a.no_predict_tally:
        with rec.step("predict-tally"):
            tally = []
            for sp in ("val", "test"):
                phs, _ = c.photos(pid, split=sp)
                for x in phs:
                    pth = local.get(x["name"])
                    with open(pth, "rb") as fh:
                        rr = c.json("POST", f"/api/v2/projects/{pid}/models/{mid}/predict", files={"file": (x["name"], fh.read())})
                    tally.append({"name": x["name"], "split": sp, "label": x["label"], **{k: rr.get(k) for k in ("prediction", "confidence", "verdict", "heldModelGood", "reasonCode")}})
        rec.save("predict-tally", tally)
    rec.save("routing-forecast", c.json("GET", f"/api/v2/projects/{pid}/models/{mid}/routing-forecast"))
    rec.save("calibration", c.json("GET", f"/api/v2/projects/{pid}/models/{mid}/calibration"))
    hold = hold_g + hold_b

    def do_inspect(tag):
        with rec.step("inspect-" + tag):
            parts = [("files", (os.path.basename(p), open(p, "rb").read(), "application/octet-stream")) for p in hold]
            r = c.call("POST", f"/api/v2/projects/{pid}/models/{mid}/inspections/upload", files=parts)
            rc = r.json()
            rec.save(f"inspect-start-{tag}", {"status": r.status_code, **rc})
            jid_ = rc.get("id")
            t0 = time.time()
            while time.time() - t0 < 3600:
                st_ = c.json("GET", f"/api/v2/projects/{pid}/inspections/{jid_}")
                if st_.get("state") in ("done", "failed", "stopped", "cancelled", "completed"):
                    break
                time.sleep(2)
        rec.save(f"inspect-status-{tag}", st_)
        rec.save(f"inspect-rows-{tag}", c.json("GET", f"/api/v2/projects/{pid}/inspections/{jid_}/rows", params={"limit": 500}))
        rec.save(f"inspect-photos-{tag}", c.json("GET", f"/api/v2/projects/{pid}/inspections/{jid_}/photos", params={"limit": 500}))
        csv_ = c.call("GET", f"/api/v2/projects/{pid}/inspections/{jid_}/results.csv")
        (rec.out / f"inspect-results-{tag}.csv").write_bytes(csv_.content)
        return jid_

    jid = None if a.skip_def and a.exception else do_inspect("def")
    if a.exception:
        ops = c.json("GET", f"/api/v2/projects/{pid}/operations-status")
        body = {"reason": "cross-check: allow automatic pass to measure misses", "allowException": True,
                "expectedModelId": mid, "expectedRevision": ops["passCriterionRevision"],
                "confirmation": "자동 합격 허용", "expectedRuleRevision": ops["passCriterion"].get("ruleRevision", 0),
                "expectedRegionRevision": ops["passCriterion"].get("regionRevision") or 0}
        r = c.call("PUT", f"/api/v2/projects/{pid}/pass-criterion", json=body)
        rec.save("pass-exception", {"status": r.status_code, "body": r.json() if r.content else None})
        print("exception", r.status_code, r.text[:200])
        jid = do_inspect("exc")
    rec.save("decision-summary", c.json("GET", f"/api/v2/projects/{pid}/decision-summary"))
    rec.save("operations-status", c.json("GET", f"/api/v2/projects/{pid}/operations-status"))
    rec.save("project-final", c.project(pid))
    rec.save("http-log", c.log)
    (rec.out / "times.json").write_text(json.dumps(rec.times), encoding="utf-8")
    (rec.out / "ids.json").write_text(json.dumps({"projectId": pid, "modelId": mid, "inspectionId": jid}), encoding="utf-8")
    print("DONE", json.dumps(rec.times))


if __name__ == "__main__":
    main()
