"""One-factor PatchCore comparisons on the preregistered training-only proxy."""

import csv
from contextlib import redirect_stdout
import json
import os
from pathlib import Path
import random
import sys
import time

import numpy as np
from PIL import Image
from sklearn.metrics import roc_auc_score
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend/engine"))
from patchcore_fit import fit
from patchcore_tiles import normalize


def pairs(paths):
    rng = random.Random(42)
    for path in paths:
        with Image.open(path) as im:
            size = im.size
            good = im.convert("RGB").resize((512, 512), Image.Resampling.BILINEAR)
        width = rng.randint(8, 32)
        x, y, u, v = (rng.randrange(512 - width) for _ in range(4))
        defect = good.copy()
        defect.paste(good.crop((x, y, x + width, y + width)), (u, v))
        yield torch.from_numpy(np.stack([normalize(good), normalize(defect)])), size


@torch.inference_mode()
def run(root, out, spatial_control=False):
    out.touch(exist_ok=False)
    with (root / "split_csv/1cls.csv").open(encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["split"] == "train"]
    assert all(r["label"] == "normal" for r in rows)
    torch.set_num_threads(2)
    for category in sorted({r["object"] for r in rows}):
        paths = sorted(root / r["image"] for r in rows if r["object"] == category)
        random.Random(42).shuffle(paths)
        inputs = list(pairs(paths[96:144]))
        for seed in range(41, 46):
            for scale in (1,) if spatial_control else (1, 2):
                while os.getloadavg()[0] > 40:
                    time.sleep(30)
                np.random.seed(seed)
                torch.manual_seed(seed)
                with open(os.devnull, "w", encoding="utf-8") as sink, redirect_stdout(sink):
                    model = fit(
                        paths[:96],
                        "cuda",
                        512,
                        32,
                        backbone="wide_resnet50_2",
                        seed=seed,
                        mode="whole",
                        samples_per_tile=256 * scale,
                        bank_size=1536 * scale,
                        candidate_limit=6144 * scale,
                    ).model
                scores = []
                for batch, size in inputs:
                    batch = batch.cuda()
                    model.num_neighbors = 1
                    base = model(batch)
                    maxima = [
                        np.asarray(Image.fromarray(m).resize(size, Image.Resampling.BILINEAR)).max()
                        for m in base.anomaly_map[:, 0].cpu().numpy()
                    ]
                    model.num_neighbors = 9
                    weighted = model(batch).pred_score.cpu().numpy()
                    scores.extend(zip(maxima, base.pred_score.cpu().numpy(), weighted, strict=True))
                auc = roc_auc_score
                y = [0, 1] * len(inputs)
                result = dict(
                    category=category,
                    seed=seed,
                    budget=scale,
                    spatialPooling=not spatial_control,
                    auc=[auc(y, s) for s in zip(*scores)],
                )
                with out.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(result) + "\n")
                del model


if __name__ == "__main__":
    control = "--without-pooling" in sys.argv[3:]
    if control:
        # Replace the constructor in this isolated benchmark process only.
        import patchcore_fit

        class WithoutPooling(patchcore_fit.PatchcoreModel):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.feature_pooler = torch.nn.Identity()

        patchcore_fit.PatchcoreModel = WithoutPooling
    run(Path(sys.argv[1]), Path(sys.argv[2]), control)
