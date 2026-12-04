"""Historical whole-tile baseline for reproducing the first comparison."""

import hashlib
import json
import os
from collections import Counter
from itertools import batched
from pathlib import Path
import sys
import threading

import numpy as np
import timm
import torch
from PIL import Image
from safetensors.torch import load_file
from scipy.ndimage import find_objects, label

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend/engine"))
from patch_inspection import label_tile
from patchcore_tiles import tiles

HASHES = {
    "resnet18": "80c49dee3da4822c009c5a7fe591e9223c5a2cfcf95a4067ca4dfb5a7b89c612",
    "resnet34": "829a220f9529d2b1ffdc8719d3273463001e0daf411eaf1916865d9db62c0ed2",
}


def regions_for(task, target, classes, size):
    if task == "classification":
        return []
    regions = []
    if task == "segmentation":
        with Image.open(target) as image:
            if image.size != size:
                raise ValueError("Mask size mismatch")
            mask = np.asarray(image)
        for index in np.unique(mask):
            if index == 0:
                continue
            components, _ = label(mask == index, np.ones((3, 3)))
            for component, (ys, xs) in enumerate(find_objects(components), 1):
                pixels = components[ys, xs] == component
                bounds = (xs.start, ys.start, xs.stop, ys.stop)
                regions.append(
                    (
                        None if index == 255 else classes[index],
                        bounds,
                        pixels,
                        int(pixels.sum()),
                    )
                )
    else:
        for x, y, right, bottom, index in target:
            left, top = max(0, int(x)), max(0, int(y))
            right, bottom = (
                min(size[0], int(np.ceil(right))),
                min(size[1], int(np.ceil(bottom))),
            )
            if left < right and top < bottom:
                regions.append(
                    (
                        classes[index],
                        (left, top, right, bottom),
                        None,
                        (right - left) * (bottom - top),
                    )
                )
    return regions


def fit(recipe, root):
    opts = recipe["advanced"]
    model_name = opts["model"].removeprefix("patch_")
    weights = Path(os.environ["MODU_ANOMALY_WEIGHTS"]).with_name(
        model_name + ".a1.safetensors"
    )
    if hashlib.sha256(weights.read_bytes()).hexdigest() != HASHES[model_name]:
        raise ValueError("Invalid weight digest")
    torch.manual_seed(opts.get("seed", 42))
    torch.set_num_threads(4)
    device = "cuda:0" if recipe["device"].startswith("cuda") else "cpu"
    encoder = timm.create_model(model_name)
    encoder.load_state_dict(load_file(str(weights)))
    encoder.reset_classifier(0)
    encoder.eval().requires_grad_(False).to(device)
    size, stride = opts["patchSize"], opts["stride"]
    head = torch.nn.Linear(encoder.num_features, 1).to(device)
    optimizer = torch.optim.AdamW(head.parameters(), lr=0.003)
    positives, negatives, bags, held = [], [], [], []
    good_negatives = []
    provenance = []
    task = recipe["task"]
    for row in recipe["rows"]:
        path, target, split = row[:3]
        if split != "train" and split != "val":
            continue
        with Image.open(path) as image:
            regions = regions_for(task, target, recipe["classes"], image.size)
        features, targets = [], []
        for batch in batched(tiles(path, size, size - stride), 16):
            with torch.no_grad():
                data = torch.from_numpy(np.stack([v for _, v in batch])).to(device)
                features.append(encoder(data).cpu())
            for rect, _ in batch:
                labels, touched = label_tile(rect, regions)
                targets.append(1 if labels else -1 if touched else 0)
                if labels and split == "train":
                    provenance.append([Path(path).name, list(rect[:4]), labels])
        f = torch.cat(features)
        target_ids = torch.tensor(targets)
        defect = (
            target not in recipe.get("normal_classes", [])
            if task == "classification"
            else any(r[0] is not None for r in regions)
        )
        if split == "val":
            held.append((f, defect))
        elif task == "classification" and defect:
            bags.append(f)
        else:
            positives.append(f[target_ids == 1])
            background = f[target_ids == 0]
            negatives.append(background)
            if not defect:
                good_negatives.append(background)
    if not negatives:
        raise ValueError("Missing negative training patches")
    neg = torch.cat(negatives).to(device)
    pos = torch.cat(positives).to(device)
    if not len(neg) or not (len(pos) or bags):
        raise ValueError("Both positive and negative training evidence are required")
    hard_pool = torch.cat(good_negatives).to(device) if good_negatives else neg
    if not len(hard_pool):
        hard_pool = neg
    for epoch in range(opts["epochs"]):
        selected = [pos]
        with torch.no_grad():
            for bag in bags:
                f = bag.to(device)
                selected.append(f[head(f).flatten().topk(min(3, len(f))).indices])
        p = torch.cat(selected)
        hard = hard_pool[
            head(hard_pool)
            .detach()
            .flatten()
            .topk(min(len(hard_pool), max(1, len(p) // 2)))
            .indices
        ]
        n = torch.cat((hard, neg[torch.randint(len(neg), (len(p) - len(hard),))]))
        data = torch.cat((p, n))
        labels = torch.cat((torch.ones(len(p)), torch.zeros(len(n)))).to(device)
        for batch in torch.randperm(len(data)).split(64):
            loss = torch.nn.functional.binary_cross_entropy_with_logits(
                head(data[batch]).flatten(), labels[batch]
            )
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
        print(
            "MODU_STEP " + json.dumps([epoch, opts["epochs"], loss.item(), epoch]),
            flush=True,
        )
    graph = torch.nn.Sequential(encoder, head, torch.nn.Sigmoid()).eval()
    with torch.no_grad():
        peaks = [float(head(f.to(device)).sigmoid().max()) for f, d in held if d]
        threshold = min([0.5, *peaks])
        torch.onnx.export(
            graph,
            torch.zeros(1, 3, size, size, device=device),
            str(root / "patch.onnx"),
            input_names=["tiles"],
            output_names=["scores"],
            dynamic_axes={"tiles": {0: "batch"}, "scores": {0: "batch"}},
            opset_version=17,
            dynamo=False,
        )
    meta = dict(
        engine="patch",
        recipe=opts["model"],
        task=task,
        patchSize=size,
        stride=stride,
        threshold=threshold,
        classes=recipe["classes"],
        normalClasses=recipe.get("normal_classes", []),
        weightsSha256=HASHES[model_name],
        device=device,
        engineVersion=timm.__version__,
        pretrained=True,
        pretrained_source="https://huggingface.co/timm/" + model_name + ".a1_in1k",
        input_size=[size, size],
        mean=[0.485, 0.456, 0.406],
        std=[0.229, 0.224, 0.225],
        trainingOptions=opts,
        trainingPhotosBySplit=dict(Counter(r[2] for r in recipe["rows"])),
    )
    (root / "model_meta.json").write_text(json.dumps(meta), encoding="utf-8")
    (root / "patch-labels.json").write_text(
        json.dumps(provenance, ensure_ascii=False), encoding="utf-8"
    )
