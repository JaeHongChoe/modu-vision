"""Inspection of unusual file types/sizes through a model whose automatic pass is allowed: none may be passed
as good without the pixels having been read correctly. Aggregates only."""
import io
import json
import os
import sys
import time

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(__file__))
from xc_client import Client  # noqa: E402


def enc(im, fmt, **kw):
    b = io.BytesIO()
    im.save(b, fmt, **kw)
    return b.getvalue()


def main(run, good_dir):
    c = Client()
    ids = json.load(open(os.path.join(run, "ids.json"), encoding="utf-8"))
    pid, mid = ids["projectId"], ids["modelId"]
    truth = json.load(open(os.path.join(run, "truth.json"), encoding="utf-8"))
    goods = sorted(k for k, v in truth.items() if v == "ok")
    base = Image.open(os.path.join(good_dir, goods[0])).convert("RGB")
    w, h = base.size
    probes = {
        "control": open(os.path.join(good_dir, goods[0]), "rb").read(),
        "as_png": enc(base, "PNG"),
        "as_bmp": enc(base, "BMP"),
        "as_tiff": enc(base, "TIFF"),
        "as_webp": enc(base, "WEBP", quality=95),
        "as_gray": enc(base.convert("L"), "JPEG"),
        "as_cmyk": enc(base.convert("CMYK"), "JPEG"),
        "as_progressive": enc(base, "JPEG", progressive=True, quality=95),
        "as_jpeg_q30": enc(base, "JPEG", quality=30),
        "up_2x": enc(base.resize((w * 2, h * 2)), "JPEG"),
        "down_half": enc(base.resize((w // 2, h // 2)), "JPEG"),
        "huge_9000": enc(base.resize((9000, int(9000 * h / w))), "JPEG", quality=70),
        "tiny_8": enc(base.resize((8, 8)), "JPEG"),
        "zero_bytes": b"",
        "text_file": b"not an image at all",
        "truncated_90pct": open(os.path.join(good_dir, goods[0]), "rb").read()[: int(0.9 * os.path.getsize(os.path.join(good_dir, goods[0])))],
        "alpha_png": enc(base.convert("RGBA"), "PNG"),
    }
    names = list(probes)
    parts = [("files", (f"{n}.jpg" if not n.startswith("as_png") else f"{n}.png", probes[n], "application/octet-stream")) for n in names]
    r = c.call("POST", f"/api/v2/projects/{pid}/models/{mid}/inspections/upload", files=parts)
    print("start", r.status_code, r.text[:300])
    if r.status_code >= 400:
        return
    jid = r.json()["id"]
    for _ in range(900):
        st = c.json("GET", f"/api/v2/projects/{pid}/inspections/{jid}")
        if st.get("state") in ("completed", "done", "failed", "stopped"):
            break
        time.sleep(2)
    rows = {r["name"].rsplit(".", 1)[0]: r for r in c.json("GET", f"/api/v2/projects/{pid}/inspections/{jid}/rows", params={"limit": 100})["items"]}
    for n in names:
        r = rows.get(n)
        print(f"{n:<18}", ("MISSING" if r is None else f"{r['verdict']:<7} pred={r.get('prediction')} conf={r.get('confidence')} reason={r.get('reasonCode')}"))
    print("state", st.get("state"), "total", st.get("total"), "counts", st.get("counts"))


if __name__ == "__main__":
    main(*sys.argv[1:3])
