"""Build server-only approximate groups for the expanded private-a comparison."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.fft import dctn
from scipy.sparse.csgraph import connected_components
import torch
from torchvision.models import resnet18, ResNet18_Weights


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def build(good, annotations, weights):
    photos = {}
    roles = {}
    for name in sorted(good.glob("*.jpg")):
        key = digest(name)
        photos[key] = name
        roles[key] = "good"
    for ann in sorted(annotations.rglob("*.json")):
        doc = json.loads(ann.read_text(encoding="utf-8-sig"))
        filename = ann.parent / Path(doc["imagePath"]).name
        if filename.is_file() and any(
            s.get("shape_type") == "polygon" for s in doc["shapes"]
        ):
            key = digest(filename)
            if roles.get(key) == "good":
                raise ValueError("Conflicting roles for identical image bytes")
            photos[key] = filename
            roles[key] = "defect"
    model = resnet18(weights=None)
    model.load_state_dict(torch.load(weights, map_location="cpu", weights_only=True))
    model.fc = torch.nn.Identity()
    model.eval()
    preprocess = ResNet18_Weights.IMAGENET1K_V1.transforms()
    keys = sorted(photos)
    vectors, hashes = [], []
    with torch.inference_mode():
        for offset in range(0, len(keys), 16):
            batch = []
            for key in keys[offset : offset + 16]:
                with Image.open(photos[key]) as image:
                    pixels = image.convert("L").resize(
                        (32, 32), Image.Resampling.LANCZOS
                    )
                    low = dctn(np.asarray(pixels, dtype=float), norm="ortho")[:8, :8]
                    hashes.append((low > np.median(low)).ravel())
                    batch.append(preprocess(image.convert("RGB")))
            vectors.append(
                torch.nn.functional.normalize(model(torch.stack(batch))).numpy()
            )
    features = np.concatenate(vectors)
    adjacent = features @ features.T >= 0.995
    signatures = np.array(hashes)
    for i, signature in enumerate(signatures):
        adjacent[i] |= np.count_nonzero(signature != signatures, axis=1) <= 4
    _, groups = connected_components(adjacent, directed=False)
    return {
        k: dict(group=int(g), role=roles[k], path=str(photos[k]))
        for k, g in zip(keys, groups, strict=True)
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for arg in ("good", "annotations", "weights", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    args = parser.parse_args()
    torch.set_num_threads(2)
    records = build(args.good, args.annotations, args.weights)
    args.output.write_text(json.dumps(records))
    print(
        "unique photos",
        len(records),
        "approximate groups",
        len({r["group"] for r in records.values()}),
    )
