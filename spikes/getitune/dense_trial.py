"""Fit one training/validation-only candidate from an isolated replay installation."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

import numpy as np
from PIL import Image

from backend.engine.getitune_detection import Detector
from backend.engine.segmentation_runtime import Segmenter, compare


def run(args):
    sources = Path(os.environ["TMPDIR"]).glob("dense-replay/projects/*/models/*/getitune-input.json")
    for path in sorted(sources, key=lambda p: p.stat().st_mtime_ns):
        recipe = json.loads(path.read_text(encoding="utf-8"))
        if recipe["task"] == args.task and len(recipe["rows"]) >= 50:
            break
    else:
        raise ValueError("Replay installation missing")
    root = path.parent.with_name("job_" + hashlib.sha256(str(args).encode()).hexdigest()[:32])
    root.mkdir()
    recipe["rows"] = [r for r in recipe["rows"] if r[2] in ("train","val")]
    recipe.update(epochs=args.epochs, validation_only=True, pretrained=args.pretrained)
    if args.pretrained:
        cache = Path(os.environ["PRETRAINED_WEIGHTS_CACHE_DIR"]) / "yolox_tiny_8x8.pth"
        if args.task != "detection" or hashlib.sha256(cache.read_bytes()).hexdigest() != "4ff3b67e005a6356a5794f5fbc42b133e077aa30ddcb0449b2153cfd953a0030":
            raise ValueError("Unsupported weight artifact")
    recipe["advanced"] = dict(patience=args.patience, seed=args.seed)
    if args.lr:
        recipe["advanced"]["learningRate"] = args.lr
    if args.tile:
        recipe.update(tileSize=args.tile,tileOverlap=args.tile//4)
    out = root / path.name
    out.write_text(json.dumps(recipe),encoding="utf-8")
    with (root/"fit.log").open("wb") as log:
        subprocess.run([os.environ["MODU_GETITUNE_PYTHON"], "-I","backend/engine/getitune_fit.py",str(out)],stdout=log,stderr=subprocess.STDOUT,check=True)
    if args.task=="detection":
        result=Detector(dict(project_dir=str(path.parents[2]),models_dir=str(root.parent)),root.name).evaluate()
        values=result["perClass"].values()
        matched=result["photosWithMatchedDefect"]
    else:
        model=Segmenter(root)
        values=[]
        matched=0
        for image,mask,split,*_ in recipe["rows"]:
            if split!="val":
                continue
            with Image.open(image) as im, Image.open(mask) as truth:
                pred,confidence=model.run(im)
                rows=compare(np.asarray(truth),pred,recipe["classes"],confidence)["perClass"].values()
                matched+=any(r["found"] for r in rows)
                values.extend(rows)
    print(args.task,"matchedPhotos",matched,{k:sum(v[k] for v in values) for k in ("found","missed","false")},flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("task",choices=["detection","segmentation"])
    parser.add_argument("--epochs",type=int,required=True)
    parser.add_argument("--patience",type=int,default=10)
    parser.add_argument("--lr",type=float)
    parser.add_argument("--seed",type=int,default=42)
    parser.add_argument("--tile",type=int)
    parser.add_argument("--pretrained",action="store_true")
    run(parser.parse_args())
