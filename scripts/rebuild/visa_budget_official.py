"""Locked paired test: share frozen embeddings across both budgets and all five seeds."""

import argparse
import csv
import json
import os
from pathlib import Path
import time

import numpy as np
from PIL import Image
from sklearn.metrics import roc_auc_score
import torch

from backend.engine.patchcore_fit import fit
from backend.engine.patchcore_tiles import tiles


def sampled_indices(count, scale, seed):
    # Replay the product sampler, retaining coordinates until features are available.
    gen = torch.Generator().manual_seed(seed)
    limit = scale * 16384
    keys, coords = [], []
    stored = 0
    for i in range(count):
        ix = torch.randperm(4096, generator=gen)[: scale * 256]
        coords.append(ix + i * 4096)
        keys.append(torch.rand(len(ix), generator=gen))
        stored += len(ix)
        if stored >= 2 * limit:
            priority, indices = torch.cat(keys).topk(limit)
            coords = [torch.cat(coords)[indices]]
            keys = [priority]
            stored = limit
    return torch.cat(coords)[torch.cat(keys).topk(limit).indices]


def tensor(path):
    coords, tile = next(tiles(path, 512, 32, mode="whole"))
    return torch.from_numpy(tile[None]).cuda(), coords[4:]


def embedding(model, batch):
    feats = model.feature_extractor(batch)
    pooled = {name: model.feature_pooler(f) for name, f in feats.items()}
    grid = model.generate_embedding(pooled)
    return model.reshape_embedding(grid)


def cohorts(data, ceramic):
    recipes = data / "quality-runs/quality-defaults-20261203"
    if ceramic:
        base = recipes / "final-private/private-a/patchcore_auto"
        for config in sorted(base.glob("*/patchcore-input.json")):
            cfg = json.loads(config.read_text(encoding="utf-8"))
            saved = json.loads(config.with_name("score-rows.json").read_text(encoding="utf-8"))
            held = [(Path(r["photoId"]), r["label"] == "defect") for r in saved if r["split"] == "test"]
            assert set(cfg["paths"]).isdisjoint(str(path) for path, _ in held)
            yield config.parent.name, cfg, held
        return
    visa = data / "datasets/public/visa"
    with (visa / "split_csv/1cls.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for config in sorted((recipes / "final-ad").glob("*/patchcore_auto/patchcore-input.json")):
        cat = config.parents[1].name
        cfg = json.loads(config.read_text(encoding="utf-8"))
        allowed = {str(visa / r["image"]) for r in rows if r["split"] == "train" and r["object"] == cat}
        assert set(cfg["paths"]) <= allowed
        held = [
            (visa / r["image"], r["label"] == "anomaly")
            for r in rows
            if r["object"] == cat and r["split"] == "test"
        ]
        yield cat, cfg, held


@torch.inference_mode()
def run(ceramic):
    data = Path(os.environ["MV_DATA"])
    folder = data / "quality-runs/quality-followup-20261203"
    out = folder / ("ceramic-budget.jsonl" if ceramic else "official.jsonl")
    out.touch(exist_ok=False)
    torch.set_num_threads(2)
    for cat, cfg, held in cohorts(data, ceramic):
        while os.getloadavg()[0] > 40:
            time.sleep(30)
        assert (cfg["tileSize"], cfg["bankLimit"], cfg["candidateLimit"]) == (512, 4096, 16384)
        paths = cfg["paths"]
        candidates = {}
        fetch = {}
        states = {}
        for seed in range(41, 46):
            torch.manual_seed(seed)
            model = fit(paths[:1], "cuda", 512, 32, backbone="wide_resnet50_2", mode="whole").model
            states[seed] = (torch.get_rng_state(), torch.cuda.get_rng_state())
            for scale in (1, 2):
                coords = sampled_indices(len(paths), scale, seed)
                order = coords.argsort()
                bounds = torch.searchsorted(coords[order], torch.arange(len(paths) + 1) * 4096).tolist()
                fetch[seed, scale] = (order, coords % 4096, bounds)
                candidates[seed, scale] = torch.empty(len(coords), 1536)
        for i, path in enumerate(paths):
            features = embedding(model, tensor(path)[0]).cpu()
            for key, (order, indices, bounds) in fetch.items():
                dest = order[bounds[i] : bounds[i + 1]]
                candidates[key][dest] = features[indices[dest]]
        banks = {}
        for (seed, scale), c in candidates.items():
            cpu, gpu = states[seed]
            torch.set_rng_state(cpu)
            torch.cuda.set_rng_state(gpu)
            model.embedding_store = [c.cuda()]
            model.subsample_embedding(0.25)
            banks[seed, scale] = model.memory_bank
        del candidates
        scores = {key: [] for key in banks}
        for path, _ in held:
            batch, size = tensor(path)
            features = embedding(model, batch)
            for key, bank in banks.items():
                model.memory_bank = bank
                dist, _ = model.nearest_neighbors(features, n_neighbors=1)
                grid = model.anomaly_map_generator(dist.reshape(1, 1, 64, 64), (512, 512))[0, 0].cpu().numpy()
                peak = np.asarray(Image.fromarray(grid).resize(size, Image.Resampling.BILINEAR)).max()
                scores[key].append(float(peak / (1 + peak)))
        labels = [label for _, label in held]
        with out.open("a", encoding="utf-8") as f:
            for (seed, scale), s in scores.items():
                f.write(
                    json.dumps(dict(category=cat, seed=seed, budget=scale, auc=roc_auc_score(labels, s)))
                    + "\n"
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ceramic", action="store_true")
    run(parser.parse_args().ceramic)
