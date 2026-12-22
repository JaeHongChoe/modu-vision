"""A first-time user who never names the good class: what do training, designation and inspection do?"""
import glob
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(__file__))
from xc_client import Client  # noqa: E402


def main(good, bad):
    c = Client()
    rnd = random.Random(5)
    g = sorted(glob.glob(good + "/*")); b = sorted(glob.glob(bad + "/*"))
    rnd.shuffle(g)
    tr = [(p, "typeA/" + os.path.basename(p)) for p in g[:80]] + [(p, "typeB/" + os.path.basename(p)) for p in b[:16]]
    ho = g[80:90] + b[16:22]
    pr = c.create_project("xc-nonormal", "classification")  # normalLabel not given
    pid = pr["id"]
    print("project normalLabel:", pr.get("normalLabel"), "| classificationMode:", pr.get("classificationMode"))
    j = c.import_files(pid, tr)[0]
    j = c.wait_job(pid, j["id"])
    proj = c.project(pid)
    print("after import normalLabel:", proj.get("normalLabel"), "required:", proj.get("normalLabelRequired"), "mode:", proj.get("classificationMode"), "labels:", proj.get("labels"))
    r = c.call("POST", f"/api/v2/projects/{pid}/training", json={"speed": "fast"})
    print("train", r.status_code, r.text[:200])
    j = c.wait_job(pid, r.json()["id"])
    mid = j["modelId"]
    res = c.json("GET", f"/api/v2/projects/{pid}/models/{mid}/results")
    print("results keys:", [k for k in res if k not in ("mistakes",)][:30])
    print("validationPolicy:", json.dumps(res.get("validationPolicy"))[:300])
    r = c.call("PUT", f"/api/v2/projects/{pid}/models/{mid}/active", json={"reason": "cross-check"})
    print("designate", r.status_code, r.text[:300])
    parts = [("files", (os.path.basename(p), open(p, "rb").read(), "application/octet-stream")) for p in ho]
    r = c.call("POST", f"/api/v2/projects/{pid}/models/{mid}/inspections/upload", files=parts)
    print("inspect", r.status_code, r.text[:300])
    if r.status_code < 300:
        import time
        jid = r.json()["id"]
        for _ in range(100):
            st = c.json("GET", f"/api/v2/projects/{pid}/inspections/{jid}")
            if st.get("state") in ("completed", "done", "failed"): break
            time.sleep(2)
        print("counts", st.get("counts"), "mode", st.get("mode"))
        rows = c.json("GET", f"/api/v2/projects/{pid}/inspections/{jid}/rows", params={"limit": 50})["items"]
        print([(r["name"][:8], r.get("verdict"), r.get("prediction"), r.get("confidence")) for r in rows][:16])
    r = c.call("POST", f"/api/v2/projects/{pid}/models/{mid}/predict", files={"file": ("x.jpg", open(ho[0], "rb").read())})
    print("predict", r.status_code, r.text[:300])


if __name__ == "__main__":
    main(*sys.argv[1:3])
