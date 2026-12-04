"""Check the publisher's VisA manifests against the downloaded files."""

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path


def audit(root, manifest, *, check_masks=False):
    counts = Counter()
    images = {}
    checked_masks = 0
    splits = defaultdict(set)
    for row in csv.DictReader(manifest.read_text(encoding="utf-8").splitlines()):
        category, split, label = (row[key] for key in ("object", "split", "label"))
        image = root / row["image"]
        if image in images or not image.resolve().is_relative_to(root.resolve()):
            raise ValueError(f"Invalid or duplicate image path: {image}")
        if split not in ("train", "test") or label not in ("normal", "anomaly"):
            raise ValueError(f"Unexpected labels: {row}")
        if label == "anomaly":
            mask = (root / row["mask"]).resolve()
            if not mask.is_relative_to(root.resolve()) or not mask.is_file():
                raise ValueError(f"Missing or external mask: {image}")
            if check_masks:
                from PIL import Image
                with Image.open(image) as source, Image.open(mask) as truth:
                    if source.size != truth.size or truth.getbbox() is None:
                        raise ValueError(f"Incorrect dimensions or empty anomaly mask: {image}")
                checked_masks += 1
        elif row["mask"]:
            raise ValueError(f"Unexpected mask for a normal photo: {image}")
        digest = hashlib.sha256(image.read_bytes()).hexdigest()
        images[image] = digest
        splits[digest].add(split)
        counts[category, split, label] += 1
    return dict(images=len(images), uniqueImages=len(splits), checkedMasks=checked_masks,
                crossSplitDuplicates=sum(len(group) > 1 for group in splits.values()),
                counts={"/".join(key): n for key, n in sorted(counts.items())})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--check-masks", action="store_true")
    args = parser.parse_args()
    print(json.dumps(audit(args.root, args.manifest, check_masks=args.check_masks), indent=2))
