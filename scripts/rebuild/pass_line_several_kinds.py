"""The pass line of the fast classifier against several kinds of defect, before and after 2026-12-29.

Drawn solder joints: 283 good, 38 with a lump of solder, 19 with a damaged outline, and an own test set of 200, 100 and 100.
Report: docs/rebuild/pass-line-for-several-kinds-2026-12-29.md. Runs on the processor with the installed pretrained file.

    pass_line_several_kinds.py draw --out DIR [--seed N]           the photos of one seed, one folder for each label
    pass_line_several_kinds.py table --out DIR --before ENGINE     three seeds with the engine folder of before and of now
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

GOOD, LUMP, DAMAGE = "양품", "납땜 뭉침", "외형 손상"
TRAIN, TEST = {GOOD: 283, LUMP: 38, DAMAGE: 19}, {GOOD: 200, LUMP: 100, DAMAGE: 100}
HERE = Path(__file__).resolve().parents[2]


def joint(rng, kind):
    """A pad with a joint of solder. The defects start small, so that some are hard to tell from a good joint."""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter
    size = 256
    image = Image.new("RGB", (size, size), tuple(int(v) for v in rng.normal((38, 92, 58), 5).clip(0, 255)))
    draw = ImageDraw.Draw(image)
    x, y = size / 2 + rng.normal(0, 7), size / 2 + rng.normal(0, 7)
    radius = 62 + rng.normal(0, 3)
    draw.ellipse([x - radius, y - radius, x + radius, y + radius], fill=(176, 132, 62))
    angles = np.linspace(0, 2 * np.pi, 72, endpoint=False)
    outline = radius * .74 + rng.normal(0, 1.1, 72)
    if kind == DAMAGE:
        centre, width, depth = rng.uniform(0, 2 * np.pi), rng.uniform(.12, .5), rng.uniform(7, 30)
        away = np.abs(np.angle(np.exp(1j * (angles - centre))))
        outline -= depth * np.exp(-(away / width) ** 2)
    draw.polygon([(x + r * np.cos(a), y + r * np.sin(a)) for a, r in zip(angles, outline)], fill=(168, 172, 178))
    if kind == LUMP:
        a, far, r = rng.uniform(0, 2 * np.pi), radius * rng.uniform(.45, .95), rng.uniform(6, 20)
        cx, cy = x + far * np.cos(a), y + far * np.sin(a)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(188, 192, 198))
        draw.ellipse([cx - r * .4, cy - r * .5, cx, cy - r * .1], fill=(236, 238, 242))
    draw.ellipse([x - 13, y - 13, x + 13, y + 13], fill=(96, 98, 104))
    glint = rng.uniform(0, 2 * np.pi)
    draw.ellipse([x + 26 * np.cos(glint) - 5, y + 26 * np.sin(glint) - 5, x + 26 * np.cos(glint) + 5, y + 26 * np.sin(glint) + 5],
                 fill=(230, 232, 236))
    image = image.filter(ImageFilter.GaussianBlur(float(rng.uniform(.6, 1.6))))
    pixels = np.asarray(image, dtype=np.float32) * rng.uniform(.85, 1.15) + rng.normal(0, 5, (size, size, 3))
    return Image.fromarray(pixels.clip(0, 255).astype(np.uint8))


def drawn(folder, counts, seed):
    import numpy as np
    rng, rows = np.random.default_rng(seed), []
    for label, count in counts.items():
        (folder / label).mkdir(parents=True, exist_ok=True)
        for i in range(count):
            path = folder / label / f"{label}-{i:03d}.png"
            if not path.is_file():
                joint(rng, label).save(path)
            rows.append([str(path), label])
    return rows


FIT = """
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import torch
import frozen_classifier_fit as fit
kept, extract, encoders = {}, fit.extract, []
torch.onnx.export = lambda predictor, *args, **options: kept.update(head=predictor[1])
fit.extract = lambda encoder, paths, device: encoders.append(encoder) or extract(encoder, paths, device)
fit.fit(Path(sys.argv[2]))
features = torch.from_numpy(extract(encoders[0], json.loads(Path(sys.argv[3]).read_text()), "cpu"))
with torch.inference_mode():
    print(json.dumps(torch.softmax(kept["head"](features), 1).tolist()))
"""


def fitted(folder, engine, rows, classes, tests):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "recipe.json").write_text(json.dumps(dict(rows=rows, classes=classes, normal_classes=[GOOD], device="cpu",
                                                        frozenBackbone="resnet18")), encoding="utf-8")
    (folder / "tests.json").write_text(json.dumps(tests), encoding="utf-8")
    ran = subprocess.run([os.environ["MODU_ANOMALY_PYTHON"], "-c", FIT, str(engine), str(folder / "recipe.json"), str(folder / "tests.json")],
                         check=True, capture_output=True, text=True, env=dict(os.environ, CUDA_VISIBLE_DEVICES=""))
    return json.loads((folder / "model_meta.json").read_text(encoding="utf-8")), json.loads(ran.stdout.splitlines()[-1])


def told(meta, shares, truths, classes):
    """What the product says of the test photos: a good photo passes at the line, a kind is rejected from 0.60."""
    line, good = meta["passGate"]["cutoff"], classes.index(GOOD)
    called = [max(range(len(classes)), key=row.__getitem__) for row in shares]
    passes = [top == good and line is not None and row[good] >= line for top, row in zip(called, shares)]
    rejects = [top != good and row[top] >= .6 for top, row in zip(called, shares)]
    defects = [i for i, truth in enumerate(truths) if truth != GOOD]
    goods = [i for i, truth in enumerate(truths) if truth == GOOD]
    return dict(line=line, calledGood=sum(called[i] == good for i in defects), missed=sum(passes[i] for i in defects),
                review=sum(not p and not r for p, r in zip(passes, rejects)), goodNotPassed=sum(not passes[i] for i in goods),
                defects=len(defects), goods=len(goods))


def seed_row(out, before, seed):
    folder = out / f"seed{seed}"
    train, test = drawn(folder / "train", TRAIN, seed), drawn(folder / "test", TEST, 1000 + seed)
    classes, answer = sorted(TRAIN), {}
    rows = [[path, label, "train"] for path, label in train]
    tests, truths = [path for path, _ in test], [label for _, label in test]
    for name, engine in (("before", before), ("now", HERE / "backend" / "engine")):
        meta, shares = fitted(folder / name, engine, rows, classes, tests)
        answer[name] = told(meta, shares, truths, classes)
    # Two labels: the same photos and the same record, apart from the seconds of the training.
    two = [[path, GOOD if label == GOOD else "불량", split] for path, label, split in rows]
    records = [fitted(folder / f"two-{name}", engine, two, ["불량", GOOD], tests)
               for name, engine in (("before", before), ("now", HERE / "backend" / "engine"))]
    for meta, _ in records:
        meta["trainingOptions"].pop("trainingSeconds")
    answer["twoLabelsTheSame"] = records[0] == records[1]
    answer["twoLabelsLine"] = records[1][0]["passGate"]
    answer["twoLabels"] = told(*records[1], [GOOD if label == GOOD else "불량" for label in truths], ["불량", GOOD])
    return dict(seed=seed, **answer)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("step", choices=("draw", "table"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--before", type=Path)
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()
    if args.step == "draw":
        print(len(drawn(args.out, TRAIN, args.seed)))
        return
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(3) as pool:
        for row in pool.map(lambda seed: seed_row(args.out, args.before, seed), (1, 2, 3)):
            print(json.dumps(row, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    sys.exit(main())
