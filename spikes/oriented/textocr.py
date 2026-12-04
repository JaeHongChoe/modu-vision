"""Build a deterministic CC BY Open Images subset of the TextOCR validation split."""
import csv
import json
from pathlib import Path
import sys
from urllib.request import urlretrieve

import numpy as np
from PIL import Image
from backend.engine.oriented_geometry import minimum_box


def prepare(root):
    data = json.loads((root/"val.json").read_text(encoding="utf-8"))
    with (root/"photos.csv").open(encoding="utf-8", newline="") as file:
        records = sorted((r for r in csv.DictReader(file) if r["ImageID"] in data["imgs"]
                          and r["License"].rstrip("/") == "https://creativecommons.org/licenses/by/2.0"
                          and r["Rotation"] in ("0", "0.0")), key=lambda r: r["ImageID"])
    rows, labels, manifest = [], {}, []
    for record in records:
        image_id = record["ImageID"]
        dims = data["imgs"][image_id]
        path = root / f"{image_id}.jpg"
        urlretrieve(f"https://s3.amazonaws.com/open-images-dataset/train/{image_id}.jpg", path)
        with Image.open(path) as image:
            scale = np.array(image.size) / [dims["width"], dims["height"]]
        if abs(scale[0]/scale[1]-1) > .005:
            continue
        annotations = []
        for key in data["imgToAnns"][image_id]:
            ann = data["anns"][key]
            points = np.array(ann["points"]).reshape(-1, 2)*scale
            if len(points) < 3:
                continue
            box = minimum_box(points)
            if len(points) == 4 and ann["utf8_string"] != "." and box.width > 1.05 * box.height:
                theta = np.deg2rad(box.angle)
                edge = points[1]-points[0]
                proj = edge @ [np.cos(theta), np.sin(theta)]
                if abs(proj) > .9 * np.linalg.norm(edge):
                    box.direction = bool(proj > 0)
            annotations.append(dict(category_id=1, rotated=box.model_dump(), bbox=box.envelope()))
        labels[str(path)] = annotations
        rows.append([str(path), [], "test", image_id, path.name])
        manifest.append(record)
        if len(rows) == 24:
            break
    if len(rows) != 24:
        raise ValueError("Incomplete validation subset")
    (root/"attribution.json").write_text(json.dumps(manifest), encoding="utf-8")
    (root/"getitune-input.json").write_text(json.dumps(dict(classes=["word"], rows=rows, orientedLabels=labels)), encoding="utf-8")


if __name__ == "__main__":
    prepare(Path(sys.argv[1]).resolve())
