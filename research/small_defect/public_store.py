"""Adapt the locked public normalized boxes to the existing COCO reader."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

from PIL import Image, ImageOps


def digest(path):
    checksum = hashlib.sha256()
    with path.open("rb") as source:
        for data in iter(lambda: source.read(1 << 20), b""):
            checksum.update(data)
    return checksum.hexdigest()


def materialize(rows, cache, store, fold):
    folder = store / "images" / fold
    folder.mkdir(parents=True, exist_ok=True)
    images, annotations = [], []
    for index, row in enumerate(rows, 1):
        source = cache.resolve() / row["sha256"]
        if digest(source) != row["sha256"]:
            raise ValueError("Public image content does not match the locked manifest")
        name = f"{index}.png"
        target = folder / name
        if not target.exists():
            with Image.open(source) as original:
                oriented = ImageOps.exif_transpose(original)
                if tuple(row["size"]) != oriented.size:
                    raise ValueError("Public photo geometry differs from the locked manifest")
                if original.getexif().get(274, 1) == 1:
                    target.symlink_to(source)
                else:
                    temporary = target.with_suffix(".partial")
                    oriented.save(temporary, format="PNG")
                    temporary.replace(target)
        width, height = row["size"]
        images.append({"id": index, "file_name": name, "width": width, "height": height})
        for x, y, right, bottom in row["boxes"]:
            bbox = [x * width, y * height, (right - x) * width, (bottom - y) * height]
            annotations.append({"image_id": index, "category_id": 1, "bbox": bbox})
    (store / f"annotations_{fold}.json").write_text(
        json.dumps({"images": images, "annotations": annotations,
                    "categories": [{"id": 1, "name": "defect"}]}), encoding="utf-8",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "cache", "store"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--release", type=Path)
    parser.add_argument("--duct-tag")
    args = parser.parse_args()
    files = json.loads((args.manifest / "DATA_LOCK.json").read_text(encoding="utf-8"))["files"]
    if "rows.json" not in files or digest(args.manifest / "rows.json") != files["rows.json"]:
        raise ValueError("Public fold does not match the data lock")
    rows = json.loads((args.manifest / "rows.json").read_text(encoding="utf-8"))
    if len({row["sha256"] for row in rows}) != len(rows):
        raise ValueError("Public fold contains duplicate photos")
    if args.release:
        frozen = subprocess.check_output(["git", "show", f"HEAD:{args.release}"])
        if frozen != args.release.read_bytes() or not args.duct_tag:
            raise ValueError("A committed public release and duct tag are required")
        test = [row for row in rows if row["role"] == "test"]
        if len(test) != 913 or sum(len(row["boxes"]) for row in test) != 346:
            raise ValueError("Public test denominators differ from the registration")
        groups = {str(i): "duct" if row["product"] == args.duct_tag else "pipe"
                  for i, row in enumerate(test, 1)}
        if list(groups.values()).count("duct") != 402:
            raise ValueError("Public duct cohort differs from the registration")
        materialize(test, args.cache, args.store, "test")
        (args.store / "test-groups.json").write_text(json.dumps(groups), encoding="utf-8")
        return
    for role, fold, count in (("train", "train", 331), ("cal", "val", 181)):
        selected = [row for row in rows if row["role"] == role]
        if len(selected) != count:
            raise ValueError("Unexpected public development denominator")
        materialize(selected, args.cache, args.store, fold)
    (args.store / "order_41.json").write_text(json.dumps(list(range(1, 332))), encoding="utf-8")


if __name__ == "__main__":
    main()
