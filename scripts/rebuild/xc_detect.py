"""Real-data cross-check: one customer-style detection run through API v2 with YOLO-format labels.

Private paths come from arguments; raw responses stay under --out on the server.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(__file__))
from xc_client import Client  # noqa: E402
from xc_classify import Rec  # noqa: E402


def read_labels(txt):
    out = []
    if os.path.exists(txt):
        for line in open(txt, encoding="utf-8").read().splitlines():
            parts = line.split()
            if len(parts) >= 5:
                out.append((int(parts[0]), *map(float, parts[1:5])))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--images", required=True)
    ap.add_argument("--labels", required=True)
    ap.add_argument("--names-yaml", required=True, help="data.yaml-style file giving class names")
    ap.add_argument("--n-train", type=int, default=0, help="0 = all remaining after hold-out")
    ap.add_argument("--n-train-neg", type=int, default=-1, help="cap on empty-label photos in the training pool (-1 = no cap)")
    ap.add_argument("--hold", type=int, default=100)
    ap.add_argument("--hold-neg", type=int, default=30)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--fold", type=int, default=-1)
    ap.add_argument("--out", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--speed", default="fast")
    ap.add_argument("--stop-after-import", action="store_true")
    ap.add_argument("--exception", action="store_true")
    ap.add_argument("--resume-project", default="")
    ap.add_argument("--resume-job", default="")
    a = ap.parse_args()

    rec = Rec(a.out)
    c = Client()
    rnd = random.Random(a.seed)
    imgs = sorted(glob.glob(a.images + "/*"))
    stems = {Path(p).stem: p for p in imgs}
    lab = {s: read_labels(f"{a.labels}/{s}.txt") for s in stems}
    pos = [s for s in stems if lab[s]]
    neg = [s for s in stems if not lab[s]]
    rnd.shuffle(pos)
    rnd.shuffle(neg)
    hp, hn = a.hold - a.hold_neg, a.hold_neg
    if a.fold >= 0:
        ps, ns = slice(a.fold * hp, (a.fold + 1) * hp), slice(a.fold * hn, (a.fold + 1) * hn)
        hold_pos, pool_pos = pos[ps], pos[:ps.start] + pos[ps.stop:]
        hold_neg, pool_neg = neg[ns], neg[:ns.start] + neg[ns.stop:]
    else:
        hold_pos, pool_pos = pos[:hp], pos[hp:]
        hold_neg, pool_neg = neg[:hn], neg[hn:]
    if a.n_train:
        pool_pos = pool_pos[:a.n_train]
    if a.n_train_neg >= 0:
        pool_neg = pool_neg[:a.n_train_neg]
    info = {"photos": len(stems), "defectPhotos": len(pos), "emptyPhotos": len(neg),
            "trainDefect": len(pool_pos), "trainEmpty": len(pool_neg), "holdDefect": len(hold_pos), "holdEmpty": len(hold_neg),
            "trainBoxes": sum(len(lab[s]) for s in pool_pos), "holdBoxes": sum(len(lab[s]) for s in hold_pos)}
    print(json.dumps(info))
    rec.save("plan", info)
    (rec.out / "truth.json").write_text(json.dumps({os.path.basename(stems[s]): lab[s] for s in hold_pos + hold_neg}), encoding="utf-8")

    if a.resume_job:
        pid = a.resume_project
        j = c.wait_job(pid, a.resume_job, poll=5, timeout=14400)
        rec.save("train-job", j)
        rec.save("train-estimates", getattr(c, "estimates", []))
        print("train state", j.get("state"), j.get("elapsedSeconds"), json.dumps(j.get("failure") or "")[:400])
        if j.get("state") != "done":
            return
        mid = j.get("modelId")
    else:
        with rec.step("create"):
            pr = c.create_project(a.name, "detection")
        pid = pr["id"]
        rec.save("project-created", pr)
        train = pool_pos + pool_neg
        names_file = a.names_yaml
        options = json.dumps({"format": "yolo", "reviewed": True, "reviewEmpty": True})

        def parts_for(stems_):
            ps, ds = [], []
            for s in stems_:
                p = stems[s]
                ps.append(("files", (os.path.basename(p), open(p, "rb").read(), "application/octet-stream")))
                ds.append(("relativePaths", f"images/{os.path.basename(p)}"))
                t = f"{a.labels}/{s}.txt"
                ps.append(("files", (s + ".txt", open(t, "rb").read(), "text/plain")))
                ds.append(("relativePaths", f"images/{s}.txt"))
            ps.append(("files", ("data.yaml", open(names_file, "rb").read(), "text/plain")))
            ds.append(("relativePaths", "data.yaml"))
            return ps, ds

        # the upload route stages at most 256 MiB per project: send size-bounded batches
        batches, cur, size = [], [], 0
        for s_ in train:
            sz = os.path.getsize(stems[s_]) + 4096
            if cur and size + sz > 150 * 1024 * 1024:
                batches.append(cur)
                cur, size = [], 0
            cur.append(s_)
            size += sz
        if cur:
            batches.append(cur)
        batch_log = []
        with rec.step("import"):
            for bi, chunk in enumerate(batches):
                ps, ds = parts_for(chunk)
                r = c.call("POST", f"/api/v2/projects/{pid}/label-imports", params={"options": options}, files=ps, data=ds)
                prev = r.json()
                if r.status_code != 200:
                    print("IMPORT PREVIEW REFUSED", r.status_code, r.text[:500])
                    rec.save("import-preview-refused", {"status": r.status_code, **prev, "batch": bi})
                    return
                token = prev["preview"]["previewToken"]
                body = {"format": "yolo", "reviewed": True, "reviewEmpty": True, "previewToken": token}
                r = c.call("POST", f"/api/v2/projects/{pid}/label-imports/apply", json=body)
                res = r.json()
                if r.status_code >= 400:
                    print("IMPORT APPLY REFUSED", r.status_code, r.text[:500])
                    rec.save("import-apply-refused", {"status": r.status_code, **res, "batch": bi})
                    return
                jid = (res.get("job") or {}).get("id")
                j = c.wait_job(pid, jid, poll=2) if jid else {}
                batch_log.append({"batch": bi, "files": len(chunk), "preview": {k: prev["preview"].get(k) for k in ("photos", "matchedPhotos", "reviewedPhotos", "labelsPerClass", "emptyLabels", "boxesClipped", "boxesDropped", "duplicatePhotos")}, "jobState": j.get("state"), "import": j.get("import")})
        rec.save("import-batches", batch_log)
        ph, page = c.photos(pid)
        rec.save("photos-page", {"counts": page.get("counts"), "n": len(ph)})
        rec.save("project-after-import", c.project(pid))
        if a.stop_after_import:
            return
        rec.save("preflight", c.json("POST", f"/api/v2/projects/{pid}/training/preflight", json={"speed": a.speed}))
        rec.save("catalogue", c.json("GET", f"/api/v2/projects/{pid}/training/catalogue"))
        with rec.step("train"):
            body = {"speed": a.speed}
            r = c.call("POST", f"/api/v2/projects/{pid}/training", json=body)
            if r.status_code == 409 and r.json().get("code") == "confirmation_required":
                # the product asks first: a model trained without an approved pretrained file cannot be designated
                rec.save("train-confirmation-required", r.json())
                body["confirmations"] = r.json()["details"]["required"]
                r = c.call("POST", f"/api/v2/projects/{pid}/training", json=body)
            tj = r.json()
            rec.save("train-start", {"status": r.status_code, **tj})
            if r.status_code >= 400:
                print("TRAIN REFUSED", r.status_code, r.text[:600])
                (rec.out / "times.json").write_text(json.dumps(rec.times), encoding="utf-8")
                return
            j = c.wait_job(pid, tj["id"], poll=5, timeout=14400)
        rec.save("train-job", j)
        rec.save("train-estimates", getattr(c, "estimates", []))
        print("train state", j.get("state"), j.get("elapsedSeconds"), json.dumps(j.get("failure") or "")[:400])
        if j.get("state") != "done":
            return
        mid = j.get("modelId")
    rec.save("models", c.json("GET", f"/api/v2/projects/{pid}/models"))
    with rec.step("results"):
        res = c.json("GET", f"/api/v2/projects/{pid}/models/{mid}/results")
    rec.save("results", res)
    rec.save("designation-preview", c.json("GET", f"/api/v2/projects/{pid}/models/{mid}/designation-preview"))
    with rec.step("designate"):
        r = c.call("PUT", f"/api/v2/projects/{pid}/models/{mid}/active", json={"reason": "cross-check"})
    rec.save("designate", {"status": r.status_code, "body": r.json() if r.content else None})
    rec.save("routing-forecast", c.json("GET", f"/api/v2/projects/{pid}/models/{mid}/routing-forecast"))
    if a.exception:
        ops = c.json("GET", f"/api/v2/projects/{pid}/operations-status")
        body = {"reason": "cross-check: allow automatic pass to measure misses", "allowException": True,
                "expectedModelId": mid, "expectedRevision": ops["passCriterionRevision"],
                "confirmation": "자동 합격 허용", "expectedRuleRevision": ops["passCriterion"].get("ruleRevision", 0),
                "expectedRegionRevision": ops["passCriterion"].get("regionRevision") or 0}
        r = c.call("PUT", f"/api/v2/projects/{pid}/pass-criterion", json=body)
        rec.save("pass-exception", {"status": r.status_code, "body": r.json() if r.content else None})
        print("exception", r.status_code, r.text[:300])
    hold = hold_pos + hold_neg
    with rec.step("inspect"):
        parts = [("files", (os.path.basename(stems[s]), open(stems[s], "rb").read(), "application/octet-stream")) for s in hold]
        r = c.call("POST", f"/api/v2/projects/{pid}/models/{mid}/inspections/upload", files=parts)
        rc = r.json()
        rec.save("inspect-start", {"status": r.status_code, **rc})
        jid = rc.get("id")
        t0 = time.time()
        while time.time() - t0 < 7200:
            st = c.json("GET", f"/api/v2/projects/{pid}/inspections/{jid}")
            if st.get("state") in ("done", "failed", "stopped", "cancelled", "completed"):
                break
            time.sleep(3)
    rec.save("inspect-status", st)
    rec.save("inspect-rows", c.json("GET", f"/api/v2/projects/{pid}/inspections/{jid}/rows", params={"limit": 500}))
    rec.save("inspect-photos", c.json("GET", f"/api/v2/projects/{pid}/inspections/{jid}/photos", params={"limit": 500}))
    csv = c.call("GET", f"/api/v2/projects/{pid}/inspections/{jid}/results.csv")
    (rec.out / "inspect-results.csv").write_bytes(csv.content)
    rec.save("project-final", c.project(pid))
    (rec.out / "times.json").write_text(json.dumps(rec.times), encoding="utf-8")
    (rec.out / "ids.json").write_text(json.dumps({"projectId": pid, "modelId": mid, "inspectionId": jid}), encoding="utf-8")
    print("DONE", json.dumps(rec.times))


if __name__ == "__main__":
    main()
