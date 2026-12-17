"""Report aggregate frame coverage from optional reviewed boxes or a foreground proxy."""
import argparse
import csv
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps


def quantiles(values):
    if not values:
        return None
    return dict(zip(("p10", "median", "p90"), np.percentile(values, (10, 50, 90)).tolist()))


def mask_area(image, margin):
    """Estimate foreground from border-seeded graph cuts on a small thumbnail."""
    frame = np.asarray(image)
    height, width = frame.shape[:2]
    inset = max(1, round(min(height, width) * margin))
    rectangle = (inset, inset, width - 2 * inset, height - 2 * inset)
    if min(rectangle[2:]) < 3:
        return None
    mask = np.zeros((height, width), dtype=np.uint8)
    background = np.zeros((1, 65), dtype=np.float64)
    foreground = np.zeros((1, 65), dtype=np.float64)
    try:
        cv2.grabCut(frame, mask, rectangle, background, foreground, 3, cv2.GC_INIT_WITH_RECT)
    except cv2.error:
        return None
    return float(np.isin(mask, [cv2.GC_FGD, cv2.GC_PR_FGD]).mean())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "images", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--path-column", default="path")
    parser.add_argument("--sample", type=int, default=300)
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--boxes", type=Path,
                        help="Optional TSV with path and reviewed, EXIF-oriented x0,y0,x1,y1 pixel coordinates")
    args = parser.parse_args()
    cv2.setNumThreads(1)
    cv2.setRNGSeed(args.seed)
    with args.manifest.open(newline="", encoding="utf-8") as stream:
        paths = [row[args.path_column] for row in csv.DictReader(stream, delimiter="\t")]
    boxes = {}
    if args.boxes:
        with args.boxes.open(newline="", encoding="utf-8") as stream:
            for row in csv.DictReader(stream, delimiter="\t"):
                key = row[args.path_column]
                if key in boxes:
                    raise ValueError("One reviewed bounding box is required per photo")
                boxes[key] = [float(row[name]) for name in ("x0", "y0", "x1", "y1")]
        if not boxes or not boxes.keys() <= set(paths):
            raise ValueError("Reviewed boxes must match manifest photos")
        selected = list(boxes)
    else:
        if args.sample < 1:
            parser.error("--sample must be positive")
        generator = np.random.default_rng(args.seed)
        selected = [paths[i] for i in generator.choice(len(paths), min(args.sample, len(paths)),
                                                        replace=False)]
    cover, wider_border, differences = [], [], []
    unreadable, proxy_failures = 0, 0
    for path in selected:
        relative = Path(path)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("Manifest paths must be relative to --images")
        try:
            with Image.open(args.images / relative) as source:
                image = ImageOps.exif_transpose(source).convert("RGB")
        except (OSError, ValueError, Image.DecompressionBombError):
            unreadable += 1
            continue
        if args.boxes:
            x0, y0, x1, y1 = boxes[path]
            width, height = image.size
            if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
                raise ValueError("Reviewed boxes must be nonempty and inside the oriented image")
            cover.append((x1 - x0) * (y1 - y0) / (width * height))
            continue
        image.thumbnail((240, 240), Image.Resampling.LANCZOS)
        narrow, wide = mask_area(image, 0.02), mask_area(image, 0.08)
        if narrow is None or wide is None:
            proxy_failures += 1
            continue
        cover.append(narrow)
        wider_border.append(wide)
        differences.append(abs(narrow - wide))
    report = {
        "method": "reviewed_box" if args.boxes else "unvalidated_foreground_proxy",
        "sample": len(selected), "measured": len(cover), "decode_failures": unreadable,
        "proxy_failures": proxy_failures, "frame_fraction": quantiles(cover),
        "zero_fraction_count": sum(area == 0 for area in cover),
        "frame_fraction_8_percent_border": quantiles(wider_border),
        "absolute_change_with_border": quantiles(differences),
    }
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
