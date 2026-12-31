"""Train a cell classifier using region annotations or top-k image bags."""

import copy
import hashlib
import json
import os
from collections import Counter
from itertools import batched
from pathlib import Path
from tempfile import TemporaryFile

import numpy as np
import timm
import torch
from torch import nn
from torch.nn import functional as F
from PIL import Image
from scipy import ndimage
from dense_backbones import BACKBONES
from dense_patch import photo, crop, normalize, origins, scan
from native_threads import allowed_threads


class Encoder(nn.Module):
    def __init__(self, name, size, weights):
        super().__init__()
        self.vit = name.startswith("vit")
        self.grid = max(1, round(size / 14)) if self.vit else size // 16
        if self.vit:
            self.net = timm.create_model(
                name,
                pretrained=True,
                pretrained_cfg_overlay={"file": str(weights)},
                img_size=self.grid * 14,
                num_classes=0,
            )
            self.dim = self.net.num_features
        else:
            self.net = timm.create_model(
                name,
                features_only=True,
                out_indices=(2, 3),
                pretrained=True,
                pretrained_cfg_overlay={"file": str(weights)},
            )
            self.dim = sum(self.net.feature_info.channels())

    def forward(self, x):
        if self.vit:
            x = F.interpolate(
                x,
                (self.grid * 14, self.grid * 14),
                mode="bilinear",
                align_corners=False,
            )
            tokens = self.net.forward_features(x)[:, self.net.num_prefix_tokens :]
            return tokens.transpose(1, 2).reshape(
                x.shape[0], self.dim, self.grid, self.grid
            )
        fine, coarse = self.net(x)
        return torch.cat((F.max_pool2d(fine, 2), coarse), dim=1)

    def thaw(self, n):
        blocks = list(self.net.blocks if self.vit else self.net.layer3.children())
        for block in blocks[-n:]:
            block.requires_grad_(True)


class DenseModel(nn.Module):
    def __init__(self, encoder):
        super().__init__()
        self.encoder = encoder
        self.head = nn.Sequential(
            nn.Linear(encoder.dim, 96), nn.LayerNorm(96), nn.GELU(), nn.Linear(96, 1)
        )

    def forward(self, x):
        embeddings = self.encoder(x).permute(0, 2, 3, 1)
        return self.head(embeddings).permute(0, 3, 1, 2).sigmoid()


def annotations(recipe, target, shape):
    task = recipe["task"]
    if task == "classification":
        return None, target not in recipe["normal_classes"]
    if task == "segmentation":
        with Image.open(target) as im:
            mask = np.asarray(im)
        if mask.shape != shape:
            raise ValueError("Annotation dimensions differ")
    else:
        mask = np.zeros(shape, np.uint8)
        for x, y, r, b, idx in target:
            mask[max(0, int(y)) : int(np.ceil(b)), max(0, int(x)) : int(np.ceil(r))] = (
                idx + 1
            )
    return mask, bool(((mask > 0) & (mask < 255)).any())


def training_tiles(rgb, mask, defect, size, stride, rng):
    h, w = rgb.shape[:2]
    xs, ys = origins(w, size, stride), origins(h, size, stride)
    positions = [(x, y) for y in ys for x in xs]
    if mask is None and defect:
        # MIL searches every tile in a defect bag.
        return positions
    selected = {
        positions[i]
        for i in rng.choice(len(positions), min(12, len(positions)), replace=False)
    }
    if mask is not None and defect:
        ids, n = ndimage.label((mask > 0) & (mask < 255), np.ones((3, 3)))
        for ys, xs in ndimage.find_objects(ids):
            for _ in range(3):
                cx = rng.integers(xs.start, xs.stop)
                cy = rng.integers(ys.start, ys.stop)
                x = np.clip(
                    cx - rng.integers(size // 4, 3 * size // 4), 0, max(0, w - size)
                )
                y = np.clip(
                    cy - rng.integers(size // 4, 3 * size // 4), 0, max(0, h - size)
                )
                selected.add((int(x), int(y)))
    return sorted(selected)


def cell_targets(mask, grid):
    labels = torch.as_tensor(np.stack(mask)).unsqueeze(1)
    active = (labels > 0) & (labels < 255)
    fraction = F.adaptive_avg_pool2d(active.float(), (grid, grid))
    any_label = F.adaptive_max_pool2d((labels > 0).float(), (grid, grid))
    # Retain thin defects with four foreground pixels in a typical 16x16 cell.
    return torch.where(
        fraction >= 0.015, 1, torch.where(any_label > 0, -1, 0)
    ).flatten()


def prepare(recipe, model, device, rng, root):
    opts = recipe["advanced"]
    size = opts["patchSize"]
    grid = model.encoder.grid
    pools = {
        s: {"pos": [], "neg": [], "good": [], "bags": []} for s in ("train", "val")
    }
    from synthetic_defects import (
        count_regions,
        donors,
        training_sample as synthetic_sample,
        synthesis_unavailable,
        tile_roi,
    )

    policy = opts.get("synthesis")
    pool = donors(recipe, policy, rng) if policy else []
    counts = Counter(realDefectPhotos=0, syntheticDefects=0, pastedDefects=0)

    def encode(images):
        with torch.no_grad():
            x = torch.from_numpy(normalize(np.stack(images))).to(device)
            return model.encoder(x).permute(0, 2, 3, 1).reshape(-1, model.encoder.dim).cpu()

    def add_cells(split, features, masks, batch_size, good):
        y = cell_targets(masks, grid)
        if (y == 1).any():
            pools[split]["pos"].append(features[y == 1])
        neg = features[y == 0]
        if len(neg):
            # A bounded reservoir per tile batch, re-ranked each epoch.
            n = min(len(neg), 64 * batch_size)
            sample = neg[torch.randperm(len(neg))[:n]]
            pools[split]["neg"].append(sample)
            if good:
                pools[split]["good"].append(sample)

    def generate(image, roi):
        sampled = synthetic_sample(image, policy, rng, pool, roi)
        if sampled is None:
            return None
        generated, exact, pasted = sampled
        # Ignore changes too small to contribute even one positive training cell.
        if not (cell_targets([exact], grid) == 1).any():
            return None
        counts["pastedDefects"] += pasted
        counts["syntheticDefects"] += 1
        return generated, exact

    records = []
    raw = []
    attempted = False
    fallback = None
    for path, target, split, *_ in recipe["rows"]:
        if split not in pools:
            continue
        rgb = photo(path)
        mask, defect = annotations(recipe, target, rgb.shape[:2])
        if split == "train" and policy and defect:
            if policy["mode"] == "syntheticOnly" or rng.random() >= policy.get(
                "realFraction", 1
            ):
                continue
            counts["realDefectPhotos"] += 1
            if mask is not None:
                counts["realDefectRegions"] += count_regions(mask)
            else:
                counts["realDefectPhotosWithoutRegions"] += 1
        if split == "train" and policy and not defect:
            counts["goodPhotos"] += 1
        positions = training_tiles(rgb, mask, defect, size, opts["stride"], rng)
        bag = None
        offset = 0
        if mask is None and defect:
            # Unlinked file: a bag from a 45 MP photo can exceed a GB.
            # Sequential mining needs only one feature batch resident on GPU.
            with TemporaryFile(dir=root) as scratch:
                bag = np.memmap(
                    scratch,
                    dtype=np.float16,
                    mode="w+",
                    shape=(len(positions) * grid * grid, model.encoder.dim),
                )
        for batch in batched(positions, 16):
            images = []
            masks = []
            for x, y in batch:
                image = crop(rgb, x, y, size)
                label = (
                    np.zeros((size, size), np.uint8)
                    if mask is None
                    else np.pad(
                        mask[y : y + size, x : x + size],
                        (
                            (0, max(0, y + size - mask.shape[0])),
                            (0, max(0, x + size - mask.shape[1])),
                        ),
                        constant_values=255,
                    )
                )
                if split == "train" and rng.random() < 0.5:
                    # Photometric jitter preserves the region coordinates.
                    image = np.clip(
                        image.astype(np.float32) * rng.uniform(0.92, 1.08)
                        + rng.uniform(-4, 4),
                        0,
                        255,
                    ).astype(np.uint8)
                images.append(image)
                masks.append(label)
                if split == "train" and policy and not defect:
                    ratio = policy.get("syntheticPerGood", 1)
                    w, h = rgb.shape[1], rgb.shape[0]
                    roi = tile_roi(
                        policy, (w, h), (x, y, min(w, x + size), min(h, y + size))
                    )
                    if (
                        min(roi[2] - roi[0], roi[3] - roi[1])
                        < policy.get("size", [8, 48])[0]
                    ):
                        ratio = 0
                    if ratio > 0 and not attempted and fallback is None:
                        # One bounded copy, never a view retaining a full-size photo.
                        fallback = image.copy(), roi
                    for _ in range(int(ratio) + int(rng.random() < ratio % 1)):
                        attempted = True
                        fallback = None
                        sampled = generate(image, roi)
                        if sampled is not None:
                            images.append(sampled[0])
                            masks.append(sampled[1])
                if (
                    split == "train"
                    and mask is not None
                    and np.any((label > 0) & (label < 255))
                ):
                    classes = (
                        recipe["classes"]
                        if recipe["task"] == "segmentation"
                        else ["background", *recipe["classes"]]
                    )
                    records.append(
                        [
                            Path(path).name,
                            [x, y, size, size],
                            [classes[i] for i in np.unique(label) if 0 < i < 255],
                        ]
                    )
                if (
                    split == "train"
                    and opts.get("unfreezeBlocks")
                    and not (mask is None and defect)
                ):
                    if len(raw) < 512:
                        raw.append((image.copy(), label.copy()))
            f = encode(images)
            if mask is None and defect:
                bag[offset : offset + len(f)] = f.numpy()
                offset += len(f)
            else:
                add_cells(split, f, masks, len(batch), not defect)
        if bag is not None:
            pools[split]["bags"].append(torch.from_numpy(bag))
    # Fractional draws may all miss on small datasets. Only use an eligible
    # training tile, and never substitute a new one for a failed generation.
    if not attempted and fallback is not None:
        sampled = generate(*fallback)
        if sampled is not None:
            image, exact = sampled
            add_cells("train", encode([image]), [exact], 1, True)
    (root / "patch-labels.json").write_text(
        json.dumps(records, ensure_ascii=False), encoding="utf-8"
    )
    for pool in pools.values():
        for key in ("pos", "neg", "good"):
            pool[key] = (
                torch.cat(pool[key]) if pool[key] else torch.empty(0, model.encoder.dim)
            )
    if policy and not counts["syntheticDefects"]:
        synthesis_unavailable("synthesis_empty")
    return pools, raw, dict(counts)


def examples(pool, head, device, train):
    with torch.no_grad():
        positive = [pool["pos"]]
        for bag in pool["bags"]:
            scores = torch.cat(
                [head(b.float().to(device)).flatten().cpu() for b in bag.split(8192)]
            )
            positive.append(bag[scores.topk(min(8, len(bag))).indices].float())
        p = torch.cat(positive)
        n = pool["neg"]
        if not len(p) or not len(n):
            return None
        if train:
            p = p[torch.randint(len(p), (min(4096, max(128, len(p))),))]
            source = pool["good"] if len(pool["good"]) else n
            sampled = source[
                torch.randperm(len(source))[: min(len(source), len(p) * 12)]
            ].to(device)
            hard = sampled[
                head(sampled).flatten().topk(min(len(sampled), len(p) // 2)).indices
            ].cpu()
            n = torch.cat([hard, n[torch.randint(len(n), (len(p) - len(hard),))]])
        else:
            n = n[:8192]
        return p.to(device), n.to(device)


def fit(recipe, root):
    opts = recipe["advanced"]
    torch.manual_seed(opts.get("seed", 42))
    rng = np.random.default_rng(opts.get("seed", 42))
    torch.set_num_threads(allowed_threads(4))
    device = "cuda:0" if recipe["device"].startswith("cuda") else "cpu"
    name, file, sha = BACKBONES[opts["model"]]
    weights = Path(os.environ["MODU_ANOMALY_WEIGHTS"]).with_name(file)
    with weights.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != sha:
            raise ValueError("Invalid backbone digest")
    size = opts["patchSize"]
    model = DenseModel(Encoder(name, size, weights)).to(device).eval()
    model.encoder.requires_grad_(False)
    pools, raw, synthesis_counts = prepare(recipe, model, device, rng, root)
    optim = torch.optim.AdamW(model.head.parameters(), lr=0.001)
    best = float("inf")
    saved = None
    wait = 0
    for epoch in range(opts["epochs"]):
        pair = examples(pools["train"], model.head, device, True)
        if pair is None:
            raise ValueError("Positive and negative training locations are required")
        p, n = pair
        data = torch.cat((p, n))
        y = torch.cat((torch.ones(len(p)), torch.zeros(len(n)))).to(device)
        losses = []
        for ids in torch.randperm(len(data)).split(128):
            loss = F.binary_cross_entropy_with_logits(
                model.head(data[ids]).flatten(), y[ids]
            )
            optim.zero_grad()
            loss.backward()
            optim.step()
            losses.append(float(loss.detach()))
        with torch.no_grad():
            val = examples(pools["val"], model.head, device, False)
            if val is not None:
                vp, vn = val
                value = float(
                    (
                        F.softplus(-model.head(vp)).mean()
                        + F.softplus(model.head(vn)).mean()
                    )
                    / 2
                )
            else:
                value = float(loss.detach())
        if value < best - 0.0001:
            best = value
            saved = copy.deepcopy(model.head.state_dict())
            wait = 0
        else:
            wait += 1
        print(
            "MODU_STEP " + json.dumps([epoch, opts["epochs"], value, epoch]), flush=True
        )
        # The training curve: mean training loss and, with validation locations, the validation loss.
        print("MODU_EPOCH " + json.dumps(dict(
            epoch=epoch + 1, epochs=opts["epochs"],
            trainLoss=sum(losses) / len(losses) if losses else None,
            valLoss=value if val is not None else None, metrics={})), flush=True)
        if val is not None and wait >= opts.get("patience", 6):
            break
    model.head.load_state_dict(saved)
    fine_tune_steps = 0
    if (
        not opts.get("synthesis")
        and opts.get("unfreezeBlocks")
        and recipe["task"] == "classification"
    ):
        with torch.no_grad():
            for path, target, split, *_ in recipe["rows"]:
                if split != "train" or target in recipe["normal_classes"]:
                    continue
                rgb = photo(path)
                _, tiles, _ = scan(
                    rgb,
                    {
                        "patchSize": size,
                        "stride": opts["stride"],
                        "cellSize": round(size / model.encoder.grid),
                    },
                    lambda b: model(torch.from_numpy(b).to(device)).cpu().numpy(),
                )
                x, y, *_ = max(tiles, key=lambda tile: tile[-1])
                raw.append((crop(rgb, x, y, size).copy(), None))
    if raw and opts.get("unfreezeBlocks"):
        model.encoder.thaw(opts["unfreezeBlocks"])
        opt = torch.optim.AdamW(
            [p for p in model.parameters() if p.requires_grad], lr=0.00001
        )
        for batch in batched(rng.permutation(len(raw)), 8):
            image, labels = zip(*(raw[i] for i in batch))
            pred = model(
                torch.from_numpy(normalize(np.stack(image))).to(device)
            ).flatten(1)
            terms = []
            dense = [j for j, label in enumerate(labels) if label is not None]
            if dense:
                y = cell_targets([labels[j] for j in dense], model.encoder.grid).to(
                    device
                )
                prob = pred[dense].flatten()
                pos, neg = prob[y == 1], prob[y == 0]
                if len(pos):
                    terms.append(-pos.clamp_min(1e-7).log().mean())
                if len(neg):
                    terms.append(-(1 - neg).clamp_min(1e-7).log().mean())
            for j, label in enumerate(labels):
                if label is None:
                    terms.append(-pred[j].topk(3).values.clamp_min(1e-7).log().mean())
            if terms:
                opt.zero_grad()
                torch.stack(terms).mean().backward()
                opt.step()
                fine_tune_steps += 1
    meta = dict(
        engine="patch",
        recipe=opts["model"],
        task=recipe["task"],
        patchSize=size,
        stride=opts["stride"],
        cellSize=round(size / model.encoder.grid),
        classes=recipe["classes"],
        normalClasses=recipe.get("normal_classes", []),
        pretrained=True,
        pretrained_source="https://huggingface.co/timm/" + name,
        weightsSha256=sha,
        device=device,
        input_size=[size, size],
        trainingOptions=opts,
        synthesisCounts=synthesis_counts,
        epochsRun=epoch + 1,
        fineTuneSteps=fine_tune_steps,
        trainingPhotosBySplit=dict(Counter(r[2] for r in recipe["rows"])),
    )
    model.eval()
    with torch.no_grad():

        def forward(batch):
            return model(torch.from_numpy(batch).to(device)).cpu().numpy()

        val = []
        for path, target, split, *_ in recipe["rows"]:
            if split != "val":
                continue
            rgb = photo(path)
            _, d = annotations(recipe, target, rgb.shape[:2])
            _, _, score = scan(rgb, meta, forward)
            val.append([bool(d), score])
        scores = [s for d, s in val if d]
        good = [s for d, s in val if not d]
        threshold = min([0.5, *scores]) if not good or not scores else min(scores)
        if scores and good and max(good) < min(scores):
            threshold = (max(good) + min(scores)) / 2
        meta.update(threshold=max(1e-7, threshold - 1e-6), validationScores=val)
        torch.onnx.export(
            model,
            torch.zeros(1, 3, size, size, device=device),
            str(root / "patch.onnx"),
            input_names=["tiles"],
            output_names=["scores"],
            dynamic_axes={"tiles": {0: "batch"}, "scores": {0: "batch"}},
            opset_version=17,
            dynamo=False,
        )
    (root / "model_meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return model, meta
