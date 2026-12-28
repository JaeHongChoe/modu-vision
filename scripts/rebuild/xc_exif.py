"""Does inspection treat EXIF orientation the way import/training does?  Same scene, two files: upright pixels
without a tag, and rotated pixels with an Orientation tag that restores the upright view. Aggregates only."""
import io
import json
import os
import sys

from PIL import Image

sys.path.insert(0, os.path.dirname(__file__))
from xc_client import Client  # noqa: E402


def main(run, good_dir, n=6):
    c = Client()
    ids = json.load(open(os.path.join(run, "ids.json"), encoding="utf-8"))
    pid, mid = ids["projectId"], ids["modelId"]
    truth = json.load(open(os.path.join(run, "truth.json"), encoding="utf-8"))
    goods = sorted(k for k, v in truth.items() if v == "ok")[:n]
    for tag, rot, code in (("orient6", Image.ROTATE_90, 6), ("orient3", Image.ROTATE_180, 3)):
        diffs = []
        for g in goods:
            im = Image.open(os.path.join(good_dir, g)).convert("RGB")
            b = io.BytesIO()
            im.save(b, "JPEG", quality=95)
            plain = b.getvalue()
            # orientation 6 means: rotate 90 deg clockwise to display -> store pixels rotated 90 deg counter-clockwise
            stored = im.transpose(Image.ROTATE_90 if code == 6 else Image.ROTATE_180)
            ex = Image.Exif()
            ex[0x0112] = code
            b2 = io.BytesIO()
            stored.save(b2, "JPEG", quality=95, exif=ex)
            tagged = b2.getvalue()
            ra = c.json("POST", f"/api/v2/projects/{pid}/models/{mid}/predict", files={"file": ("a.jpg", plain)})
            rb = c.json("POST", f"/api/v2/projects/{pid}/models/{mid}/predict", files={"file": ("b.jpg", tagged)})
            diffs.append((ra.get("prediction"), ra.get("confidence"), rb.get("prediction"), rb.get("confidence")))
        print(tag, diffs)


if __name__ == "__main__":
    main(*sys.argv[1:3])
