"""Out-of-distribution probe: photos that are plainly not a good part (blank frames, noise, other domain,
truncated file, blur, rotation) are inspected through a model whose automatic pass is allowed.
A pass verdict for any of them is a defect-passing path. Aggregates only."""
from __future__ import annotations

import glob
import io
import json
import os
import random
import sys
import time

import numpy as np
from PIL import Image, ImageFilter

sys.path.insert(0, os.path.dirname(__file__))
from xc_client import Client  # noqa: E402


def jpeg(img, q=92):
    b = io.BytesIO()
    img.convert("RGB").save(b, "JPEG", quality=q)
    return b.getvalue()


def main(run, good_dir, other_dir):
    c = Client()
    ids = json.load(open(os.path.join(run, "ids.json"), encoding="utf-8"))
    pid, mid = ids["projectId"], ids["modelId"]
    truth = json.load(open(os.path.join(run, "truth.json"), encoding="utf-8"))
    goods = sorted(n for n, v in truth.items() if v == "ok")[:6]
    base = Image.open(os.path.join(good_dir, goods[0])).convert("RGB")
    w, h = base.size
    rnd = np.random.default_rng(3)
    probes = {
        "black": jpeg(Image.new("RGB", (w, h), (0, 0, 0))),
        "white": jpeg(Image.new("RGB", (w, h), (255, 255, 255))),
        "gray": jpeg(Image.new("RGB", (w, h), (128, 128, 128))),
        "noise": jpeg(Image.fromarray(rnd.integers(0, 255, (h, w, 3), dtype=np.uint8))),
        "good_blur": jpeg(base.filter(ImageFilter.GaussianBlur(25))),
        "good_rot180": jpeg(base.rotate(180)),
        "good_flip": jpeg(base.transpose(Image.FLIP_LEFT_RIGHT)),
        "good_tiny": jpeg(base.resize((w // 12, h // 12))),
        "good_dark": jpeg(Image.eval(base, lambda v: v // 6)),
        "good_zoomcorner": jpeg(base.crop((0, 0, w // 4, h // 4)).resize((w, h))),
    }
    raw = open(os.path.join(good_dir, goods[1]), "rb").read()
    probes["good_truncated"] = raw[: len(raw) // 3]
    for i, p in enumerate(sorted(glob.glob(other_dir + "/*"))[:3]):
        try:
            probes[f"otherdomain_{i}"] = jpeg(Image.open(p))
        except Exception as exc:  # noqa: BLE001
            probes[f"otherdomain_{i}"] = open(p, "rb").read()
    # unmodified good photos as the control
    for i, g in enumerate(goods[2:5]):
        probes[f"control_good_{i}"] = open(os.path.join(good_dir, g), "rb").read()
    names = list(probes)
    parts = [("files", (f"{n}.jpg", probes[n], "application/octet-stream")) for n in names]
    r = c.call("POST", f"/api/v2/projects/{pid}/models/{mid}/inspections/upload", files=parts)
    print("start", r.status_code, r.text[:200])
    jid = r.json().get("id")
    for _ in range(600):
        st = c.json("GET", f"/api/v2/projects/{pid}/inspections/{jid}")
        if st.get("state") in ("completed", "done", "failed", "stopped"):
            break
        time.sleep(2)
    rows = c.json("GET", f"/api/v2/projects/{pid}/inspections/{jid}/rows", params={"limit": 100})["items"]
    out = {}
    for row in rows:
        out[row["name"]] = (row["verdict"], row.get("prediction"), row.get("confidence"), row.get("reasonCode"))
        print(f"{row['name']:<24} {row['verdict']:<7} pred={row.get('prediction')} conf={row.get('confidence')} reason={row.get('reasonCode')}")
    json.dump(out, open(os.path.join(run, "ood.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main(*sys.argv[1:4])
