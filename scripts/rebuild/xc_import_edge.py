"""Import edge cases a customer's camera folder contains: what does the product accept, skip, or silently change?"""
import io
import json
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(__file__))
from xc_client import Client  # noqa: E402


def img(w=640, h=480, mode="RGB", seed=0, fmt="JPEG", **kw):
    rnd = np.random.default_rng(seed)
    a = rnd.integers(0, 255, (h, w, 3 if mode in ("RGB", "CMYK") else 1), dtype=np.uint8)
    if mode == "I;16":
        im = Image.fromarray((a[..., 0].astype(np.uint16) * 257)).convert("I;16") if False else Image.fromarray(a[..., 0]).convert("I")
        im = im.point(lambda v: v * 257)
    else:
        im = Image.fromarray(a if mode in ("RGB",) else a[..., 0]).convert(mode)
    b = io.BytesIO()
    im.save(b, fmt, **kw)
    return b.getvalue()


def main(good_dir):
    c = Client()
    pr = c.create_project("xc-import-edge", "classification", normalLabel="ok")
    pid = pr["id"]
    real = sorted(os.listdir(good_dir))[:2]
    r0 = open(os.path.join(good_dir, real[0]), "rb").read()
    cases = {
        "ok/plain.jpg": img(seed=1),
        "ok/truncated.jpg": r0[: len(r0) // 2],
        "ok/zero.jpg": b"",
        "ok/not_an_image.jpg": b"hello this is text",
        "ok/cmyk.jpg": img(mode="CMYK", seed=2),
        "ok/gray.jpg": img(mode="L", seed=3),
        "ok/plain.png": img(seed=4, fmt="PNG"),
        "ok/progressive.jpg": img(seed=5, progressive=True),
        "ok/upper.JPG": img(seed=6),
        "ok/한글 이름.jpg": img(seed=7),
        "ok/tiny.jpg": img(w=8, h=8, seed=8),
        "ok/huge_flat.jpg": img(w=9000, h=6000, seed=9, quality=20),
        "ok/dup_a.jpg": r0,
        "ng/dup_conflict.jpg": r0,   # same bytes labelled the other class
        "ng/plain.jpg": img(seed=11),
        "ok/webp.webp": img(seed=12, fmt="WEBP"),
        "ok/bmp.bmp": img(seed=13, fmt="BMP"),
        "ok/tiff.tif": img(seed=14, fmt="TIFF"),
    }
    # exif rotated
    im = Image.open(os.path.join(good_dir, real[1])).convert("RGB")
    ex = Image.Exif()
    ex[0x0112] = 6
    b = io.BytesIO()
    im.save(b, "JPEG", exif=ex)
    cases["ok/exif_rot6.jpg"] = b.getvalue()
    items = list(cases.items())
    parts = [("files", (p.split("/")[-1], data, "application/octet-stream")) for p, data in items]
    data = [("relativePaths", p) for p, _ in items]
    r = c.call("POST", f"/api/v2/projects/{pid}/imports", files=parts, data=data)
    print("status", r.status_code, r.text[:200])
    job = r.json()
    j = c.wait_job(pid, job["id"])
    print("job state", j.get("state"), "import", json.dumps(j.get("import"), ensure_ascii=False)[:1500])
    ph, page = c.photos(pid)
    print("counts", page.get("counts"), "dups", page.get("duplicateCount"))
    for p in ph:
        print(" ", p["name"], p["label"], p.get("width"), p.get("height"), p.get("duplicate"))
    c.delete_project(pid)


if __name__ == "__main__":
    main(sys.argv[1])
