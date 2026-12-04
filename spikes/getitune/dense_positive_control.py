"""Overfit labelled training images and score the exported models on the same pixels."""
import argparse
import json
import os
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image

from backend.engine.getitune_detection import Detector
from backend.engine.segmentation_runtime import Segmenter, compare


def main(pretrained=False, letter=None, only=None, rate=None):
    replay = Path(os.environ["TMPDIR"]) / "dense-replay"
    for source in sorted(replay.glob("projects/*/models/*/getitune-input.json")):
        recipe = json.loads(source.read_text(encoding="utf-8"))
        task = recipe["task"]
        if len(recipe["rows"]) < 50 or recipe.get("validation_only") or pretrained and task != "detection" or only and task != only:
            continue
        project = source.parents[2]
        root = source.parent.with_name("job_" + (letter or ("e" if pretrained else "f")) * 32)
        root.mkdir()
        # Select the largest foreground instance on training images only.
        candidates = [r for r in recipe["rows"] if r[2] == "train"]
        def area(row):
            if task == "detection":
                return max(((x2-x1)*(y2-y1) for x1,y1,x2,y2,_ in row[1]), default=0)
            with Image.open(row[1]) as mask:
                return np.count_nonzero(np.asarray(mask))

        row = max(candidates, key=area)
        recipe.update(rows=[[*row[:2], split, *row[3:]] for split in ["train"]*8+["val"]],
                      epochs=150, advanced=dict(patience=150, seed=42, augmentation="none"))
        if pretrained:
            recipe["pretrained"] = True
            recipe["advanced"]["learningRate"] = .001
        if rate:
            recipe["advanced"]["learningRate"] = rate
        path = root / source.name
        path.write_text(json.dumps(recipe), encoding="utf-8")
        with (root / "fit.log").open("wb") as log:
            subprocess.run([os.environ["MODU_GETITUNE_PYTHON"], "-I", "backend/engine/getitune_fit.py", str(path)],
                           stdout=log, stderr=subprocess.STDOUT, check=True)
        if task == "detection":
            detector = Detector(dict(project_dir=str(project),models_dir=str(root.parent)), root.name)
            result = detector.evaluate()["perClass"]
        else:
            runtime = Segmenter(root)
            with Image.open(row[0]) as image, Image.open(row[1]) as mask:
                pred, conf = runtime.run(image)
                result = compare(np.asarray(mask), pred, recipe["classes"], conf)["perClass"]
        print(task, {k:sum(v[k] for v in result.values()) for k in ("found","missed","false")}, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pretrained", action="store_true")
    parser.add_argument("--letter", help="one letter for a new job folder, so earlier controls are kept")
    parser.add_argument("--task", choices=["detection", "segmentation"])
    parser.add_argument("--learning-rate", type=float)
    args = parser.parse_args()
    main(args.pretrained, args.letter, args.task, args.learning_rate)
