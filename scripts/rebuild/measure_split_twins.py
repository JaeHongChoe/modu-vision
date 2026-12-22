"""How many test photos of the default split have a look-alike among the training photos, per task.

A look-alike is what the field check already treats as one part: a 64-bit difference hash at most 4 bits away
(``field_evidence.fingerprint``). The split does not group look-alikes, so this only reports; it changes nothing.
Prints aggregate numbers, never a file name.

    python scripts/rebuild/measure_split_twins.py --folders NAME GOOD_DIR BAD_DIR --yolo NAME IMAGES LABELS --jsonl NAME ROOT
"""
import argparse
import hashlib
import io
import json
import multiprocessing
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.api.v2 import anomaly, detection, store  # noqa: E402
from backend.api.v2.duplicate_labels import pixel_digest  # noqa: E402
from backend.api.v2.field_evidence import fingerprint  # noqa: E402

SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff"}
NEAR = 4


def photos(folder):
    return sorted(p for p in Path(folder).rglob("*") if p.suffix.lower() in SUFFIXES)


def from_folders(good, bad):
    return [(p, False) for p in photos(good)] + [(p, True) for p in photos(bad)]


def from_yolo(images, labels):
    return [(p, bool((Path(labels) / (p.stem + ".txt")).read_text(encoding="utf-8").strip())) for p in photos(images)]


def from_jsonl(root):
    root, rows = Path(root), {}
    for source in [root / "additional.jsonl", *sorted(root.glob("**/inputs/*.jsonl"))]:
        if source.is_file():
            for line in source.read_text(encoding="utf-8").splitlines():
                record = json.loads(line)
                rows[root / record["image_path"].lstrip("/")] = record["cohort"] not in ("ok", "extra_good")
    return sorted(rows.items())


def read(row):
    path, defect = row
    data = Path(path).read_bytes()
    with Image.open(io.BytesIO(data)) as image:
        pixels = pixel_digest(image)
    return hashlib.sha256(data).hexdigest(), pixels, int(fingerprint(data), 16), defect


def split(task, rows):
    state = dict(photos={}, jobs={}, labels=["defect"])
    for i, (sha, pixels, _, defect) in enumerate(rows):
        photo = dict(name=f"{i}", file=f"{i}", sha256=sha, pixelSha256=pixels, added_at=float(i), split=None, label=None)
        if task in ("classification", "anomaly"):
            photo["label"] = "defect" if defect else "good"
        else:
            photo.update(reviewed=True, boxes=[dict(cls="defect", x=1, y=1, w=4, h=4)] if defect else [],
                         defectPixels={"defect": 16} if defect else {})
        state["photos"][f"p{i:06}"] = photo
    if task == "classification":
        store.assign_splits(state)
        return [p["split"] for p in state["photos"].values()]
    if task == "anomaly":
        parts = anomaly.partitions(state["photos"], {})
        return [parts.get(pid) for pid in state["photos"]]
    detection.assign_state(state, list(state["photos"].items()), masks=task == "segmentation")
    return [p["split"] for p in state["photos"].values()]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folders", nargs=3, action="append", default=[], metavar=("NAME", "GOOD", "BAD"))
    parser.add_argument("--yolo", nargs=3, action="append", default=[], metavar=("NAME", "IMAGES", "LABELS"))
    parser.add_argument("--jsonl", nargs=2, action="append", default=[], metavar=("NAME", "ROOT"))
    parser.add_argument("--processes", type=int, default=4)
    args = parser.parse_args()
    sets = [(n, from_folders(a, b)) for n, a, b in args.folders]
    sets += [(n, from_yolo(a, b)) for n, a, b in args.yolo] + [(n, from_jsonl(root)) for n, root in args.jsonl]
    print("set\ttask\tphotos\ttrain\tval\ttest\ttest with a training look-alike\tof them defects / test defects", flush=True)
    with multiprocessing.Pool(args.processes) as pool:
        for name, listed in sets:
            rows = pool.map(read, listed, chunksize=8)
            for task in ("classification", "anomaly", "detection", "segmentation"):
                sides = split(task, rows)
                learned = {row[2] for row, side in zip(rows, sides) if side == "train"}
                test = [row for row, side in zip(rows, sides) if side == "test"]
                near = [row for row in test if any((row[2] ^ other).bit_count() <= NEAR for other in learned)]
                share = f"{len(near)} ({100 * len(near) / len(test):.1f}%)" if test else "no test part"
                print(name, task, len(rows), *(sides.count(s) for s in ("train", "val", "test")), share,
                      f"{sum(r[3] for r in near)} / {sum(r[3] for r in test)}", sep="\t", flush=True)


if __name__ == "__main__":
    main()
