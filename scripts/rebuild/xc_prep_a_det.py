"""Build a YOLO-format folder from the LabelMe polygons of private-a plus some good photos as empty records.
Output stays on the server; arguments give the paths."""
import glob
import json
import os
import random
import sys

from PIL import Image


def main(labelme_root, good_dir, out, n_good=100, seed=1):
    os.makedirs(out + "/images", exist_ok=True)
    os.makedirs(out + "/labels", exist_ok=True)
    classes = {}
    seen = set()
    n = 0
    for sub in ("합친 레이어", "다른 레이어"):
        for jf in sorted(glob.glob(f"{labelme_root}/{sub}/*.json")):
            d = json.load(open(jf, encoding="utf-8"))
            stem = os.path.splitext(os.path.basename(jf))[0]
            img = None
            for ext in (".jpg", ".jpeg", ".png", ".JPG"):
                if os.path.exists(os.path.join(os.path.dirname(jf), stem + ext)):
                    img = os.path.join(os.path.dirname(jf), stem + ext)
                    break
            if img is None or stem in seen:
                continue
            seen.add(stem)
            W, H = d["imageWidth"], d["imageHeight"]
            lines = []
            for s in d["shapes"]:
                pts = s["points"]
                xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                x0, x1, y0, y1 = max(0, min(xs)), min(W, max(xs)), max(0, min(ys)), min(H, max(ys))
                if x1 - x0 < 1 or y1 - y0 < 1:
                    continue
                cid = classes.setdefault(s["label"], len(classes))
                lines.append(f"{cid} {(x0+x1)/2/W:.6f} {(y0+y1)/2/H:.6f} {(x1-x0)/W:.6f} {(y1-y0)/H:.6f}")
            os.symlink(img, f"{out}/images/{stem}.jpg") if not os.path.exists(f"{out}/images/{stem}.jpg") else None
            open(f"{out}/labels/{stem}.txt", "w", encoding="utf-8").write("\n".join(lines) + ("\n" if lines else ""))
            n += 1
    rnd = random.Random(seed)
    goods = sorted(glob.glob(good_dir + "/*"))
    rnd.shuffle(goods)
    for g in goods[:n_good]:
        stem = "good_" + os.path.splitext(os.path.basename(g))[0]
        os.symlink(g, f"{out}/images/{stem}.jpg")
        open(f"{out}/labels/{stem}.txt", "w", encoding="utf-8").write("")
    with open(out + "/data.yaml", "w", encoding="utf-8") as f:
        f.write("names:\n" + "".join(f"  {i}: {c}\n" for c, i in classes.items()))
    print("defect photos", n, "good photos", min(n_good, len(goods)), "classes", classes)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]) if len(sys.argv) > 4 else 100)
