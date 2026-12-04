"""Server-only paired enhancement measurements. Emits aggregates, never photo paths or text."""

import argparse
from collections import defaultdict
import io
import json
from pathlib import Path
import random
from time import perf_counter

import cv2
import numpy as np
import onnxruntime as ort
from PIL import Image, ImageDraw, ImageOps
import torch

from backend.api.v2.enhancement_options import EnhancementRecipe
from backend.api.v2.verdict import detection_pass_evidence, detection_verdict, validation_policy, verdict
from backend.engine.enhancement_assets import check_weights
from backend.engine.enhancement_portable import apply, tiled
from backend.engine.enhancement_train import degrade, scores, train
from backend.engine.getitune_portable import classify, detect, iou
from backend.engine import ocr_runtime
from scripts.rebuild.ocr_benchmark import sample as code_sample


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def session(path):
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    return ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])


class TorchSession:
    def __init__(self, model):
        self.model = model.eval().cuda()

    @torch.inference_mode()
    def run(self, _, values):
        return [self.model(torch.from_numpy(values["image"]).cuda()).cpu().numpy()]


def generated(number):
    rng = np.random.default_rng(number)
    y, x = np.indices((112, 160))
    rgb = np.clip(120 + 40*np.sin((x+rng.integers(50))/30)
                  + 35*np.cos((y+x)/40), 0, 255).astype(np.uint8)
    im = Image.fromarray(rgb).convert("RGB")
    draw = ImageDraw.Draw(im)
    for _ in range(7):
        left, top = (int(v) for v in rng.integers([0, 0], [125, 90]))
        draw.rectangle((left, top, left+int(rng.integers(2, 35)), top+int(rng.integers(2, 24))),
                       outline=tuple(int(v) for v in rng.integers(20, 235, 3)), width=2)
    draw.line((31, 110, 130, 36), fill=(81, 29, 50), width=1)
    return np.asarray(im)


def research_recipes(learned, restored):
    settings = [("denoise", {}), ("deblur", {}), ("clahe", {}),
                ("flat_field", {"referenceGrid": [145, 150, 146, 155, 168, 154, 140, 151, 142]}),
                ("illumination", {}), ("sharpen", {}), ("bicubic", {}), ("lanczos", {}),
                ("realesrnet", {}), ("restoration", {"modelId": "job_enhance_" + "0"*32})]
    return {"original": lambda im: im, **{
        name: lambda im, spec=EnhancementRecipe(name=name, method=name, **opts).resolved(), run={
            "realesrnet": learned, "restoration": restored}.get(name): apply(im, spec, run)
        for name, opts in settings}}


def degrade_settings(**kw):
    return dict(dict(blurSigma=0., noiseSigma=0., light=1., downscale=1), **kw)


def generated_trial(recipes):
    out = {}
    for degradation, options in [
        ("blur", degrade_settings(blurSigma=1.2)), ("noise", degrade_settings(noiseSigma=8)),
        ("low_light", degrade_settings(light=.55)), ("downscale", degrade_settings(downscale=2)),
    ]:
        for name, apply_recipe in recipes.items():
            metrics = defaultdict(float)
            for i in range(100, 112):
                truth = generated(i)
                image = degrade(truth, options, i)
                start = perf_counter()
                result = apply_recipe(image)
                elapsed = (perf_counter() - start)*1000
                if result.shape != truth.shape:
                    result = cv2.resize(result, truth.shape[:2][::-1], interpolation=cv2.INTER_AREA)
                for key, value in scores(result, truth).items():
                    metrics[key] += value/12
                metrics["meanMs"] += elapsed/12
            out[f"{degradation}/{name}"] = metrics
    return out


def image(path, max_side):
    with Image.open(path) as original:
        rgb = ImageOps.exif_transpose(original).convert("RGB")
    rgb.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    return np.asarray(rgb)


def select(rows, n, seed):
    rng = random.Random(seed)
    return rng.sample(rows, min(n, len(rows)))


def compare_inspection(recipes, dataset, infer, max_side):
    out = {name: defaultdict(float) for name in recipes}
    for path, truth, model in dataset:
        im = image(path, max_side)
        for name, recipe in recipes.items():
            start = perf_counter()
            processed = recipe(im)
            decision, missed_boxes, false_boxes = infer(processed, truth, model)
            elapsed = (perf_counter() - start)*1000
            counts = out[name]
            ng = bool(truth)
            counts["photos"] += 1
            counts["defective"] += ng
            counts["missed"] += ng and decision == "OK"
            counts["falseRejects"] += not ng and decision == "NG"
            counts["review"] += decision == "REVIEW"
            counts["missedBoxes"] += missed_boxes
            counts["falseBoxes"] += false_boxes
            counts["meanMs"] += elapsed / len(dataset)
    return out


def ceramic(args, recipes):
    folder = args.ceramic_model
    meta = read_json(folder / "model_meta.json")
    source = args.data / "private-a/classification"
    graph = session(folder / "classifier.onnx")
    normals = {c for c in meta["classes"] if c.lower() == "ok"}
    val = read_json(folder / "validation_scores.json")
    operating = validation_policy(val, normals, None)
    rows = read_json(folder / "getitune-input.json")["rows"]
    cohorts = {
        split: [(source / label / Path(path).name, label not in normals, None)
                for path, label, rest in rows if rest == split]
        for split in ("val", "test")
    }

    def infer(im, truth, ignored):
        label, confidence = classify(graph, meta, Image.fromarray(im))
        cutoff = operating["effectiveThreshold" if label in normals else "effectiveDefectThreshold"]
        decision = verdict(label, round(confidence, 4), normals, cutoff)
        if decision == "OK" and operating["reviewAllNormal"]:
            decision = "REVIEW"
        return decision, 0, 0

    return {split: compare_inspection(recipes, select([r for r in rows if not r[1]], 12, 31) +
                                      [r for r in rows if r[1]], infer, args.max_side)
            for split, rows in cohorts.items()}


def robot(args, recipes):
    source = args.data / "private-b/robot"
    folds = source.with_name("robot_folds")
    models, cohort = [], []
    for fold in range(4):
        folder = args.robot_models / f"fold{fold}"
        meta = read_json(folder / "model_meta.json")
        graph = session(folder / "detector.onnx")
        threshold = meta["confidence"]
        floor = min(threshold, max(.3, threshold - .2))
        positive = [Path(p) for p, truth, subset, *_ in read_json(folder / "getitune-input.json")["rows"]
                    if truth and subset == "val"]
        scores = [max((r["confidence"] for r in detect(graph, meta, Image.fromarray(image(p, 8192)), floor)[0]),
                      default=0) for p in positive]
        evidence = detection_pass_evidence(scores, threshold)
        models.append((graph, meta, threshold, floor, evidence["allowAutomaticPass"]))
        rows = []
        for original in (folds / f"fold{fold}_holdout.txt").read_text(encoding="utf-8").splitlines():
            path = source / "images" / Path(original).name
            label = source / "labels" / (path.stem + ".txt")
            if not label.exists():
                raise ValueError("Missing holdout label")
            boxes = []
            for line in label.read_text(encoding="utf-8").splitlines():
                cls, x, y, w, h = map(float, line.split())
                boxes.append([x-w/2, y-h/2, x+w/2, y+h/2, 0 if len(meta["classes"]) == 1 else int(cls)])
            rows.append((path, boxes, fold))
        cohort += select([r for r in rows if r[1]], 12, 51 + fold)
        cohort += select([r for r in rows if not r[1]], 8, 87 + fold)

    def infer(processed, truth, model):
        graph, meta, threshold, floor, pass_allowed = models[model]
        boxes, overflow = detect(graph, meta, Image.fromarray(processed), floor)
        verdict = "REVIEW" if overflow is not None else detection_verdict(boxes, threshold)
        if verdict == "OK" and not pass_allowed:
            verdict = "REVIEW"
        h, w = processed.shape[:2]
        pending = list(truth)
        false = 0
        for b in boxes:
            if b["confidence"] < threshold:
                continue
            candidates = [t for t in pending if meta["classes"][t[4]] == b["cls"]]
            if candidates:
                overlap = iou(np.array([b["x"]/w, b["y"]/h, (b["x"]+b["w"])/w, (b["y"]+b["h"])/h]),
                              np.array(candidates)[:, :4])
                if max(overlap) >= .3:
                    pending.remove(candidates[overlap.argmax()])
                    continue
            false += 1
        return verdict, len(pending), false

    return compare_inspection(recipes, cohort, infer, args.max_side)


def ocr(args, recipes):
    root = args.ocr
    rule = dict(length=9, pattern="@@-######")
    out = {}
    threshold = None
    for name, apply_recipe in recipes.items():
        old = dict(size=[320, 72], automatic=False, regions=[dict(box=[0, 0, 320, 72], rule=rule)], threshold=None)
        before, after, times = [], [], []
        for i in range(72):
            truth, data = code_sample(i)
            with Image.open(io.BytesIO(data)) as im:
                pixels = np.asarray(im.convert("RGB"))
            pixels = degrade(pixels, degrade_settings(blurSigma=.7, light=.78, noiseSigma=3), i)
            start = perf_counter()
            processed = Image.fromarray(apply_recipe(pixels))
            buf = io.BytesIO()
            processed.save(buf, "PNG")
            read_recipe = dict(old, size=list(processed.size),
                               regions=[dict(box=[0, 0, *processed.size], rule=rule)])
            result = ocr_runtime.predict(buf.getvalue(), read_recipe, root)["readings"][0]
            times.append((perf_counter() - start)*1000)
            row = (result["text"] == truth, result)
            (before if i < 24 else after).append(row)
        if threshold is None:
            threshold = max([.9, *[r["confidence"] for match, r in before if not match]])
        automatic = [(match, ocr_runtime.satisfies(r["text"], rule) and r["confidence"] > threshold)
                     for match, r in after]
        # No altered OCR output can be auto-passed by this trial. Track the separate
        # hypothetical score/pattern decision to expose a regression before enabling it.
        wrong = sum(not match and bool(ok) for match, ok in automatic)
        passed = sum(bool(ok) for _, ok in automatic)
        out[name] = dict(exact=sum(match for match, _ in after), total=len(after), threshold=threshold,
                         candidatePass=passed, candidateWrongPass=wrong,
                         passed=passed if name=="original" else 0, wrongPass=wrong if name=="original" else 0,
                         meanMs=float(np.mean(times[24:])))
    return out


def main():
    parser = argparse.ArgumentParser()
    for name in ("weights", "onnx", "data", "ceramic-model", "robot-models", "ocr", "out"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--max-side", type=int, default=768)
    args = parser.parse_args()
    if torch.cuda.device_count() != 1:
        raise ValueError("Expose exactly one physical GPU.")
    args.out.mkdir(parents=True, exist_ok=True)
    from kornia.models.rrdbnet import RRDBNet
    from safetensors.torch import load_file

    check_weights(args.weights)
    torch.set_num_threads(4)
    cv2.setNumThreads(2)
    model = RRDBNet(3, 3)
    model.load_state_dict(load_file(args.weights), strict=True)
    gpu = TorchSession(model)
    sample = generated(42)[:47, :65].copy()
    start = perf_counter()
    cpu_output = tiled(sample, session(args.onnx), 4, tile=32, halo=16)
    print(dict(GPU=torch.cuda.get_device_name(0), ONNXParityMaxAbs=int(np.max(
        np.abs(cpu_output.astype(int) - tiled(sample, gpu, 4, tile=32, halo=16).astype(int)))),
        cpuParityMs=round((perf_counter()-start)*1000, 1)), flush=True)
    pairs = []
    options = dict(epochs=4, learningRate=.001, seed=42,
                   degradation=degrade_settings(blurSigma=1.2, noiseSigma=5., light=.65, downscale=2))
    for i in range(48):
        target = args.out / f"generated-{i}.png"
        Image.fromarray(generated(i)).save(target)
        pairs.append(dict(high=str(target), highPhotoId=str(i), lowPhotoId=None, low=None, seed=i,
                          split="train" if i < 32 else "val" if i < 40 else "test"))
    manifest = args.out / "pairs.json"
    manifest.write_text(json.dumps(dict(options=options, pairs=pairs)), encoding="utf-8")
    train(manifest, "cuda:0")
    recipes = research_recipes(gpu, session(args.out / "enhancement.onnx"))
    for name, run in [("generated", lambda: generated_trial(recipes)),
                      ("ceramic", lambda: ceramic(args, recipes)),
                      ("robot", lambda: robot(args, recipes)),
                      ("ocr", lambda: ocr(args, recipes))]:
        result = run()
        (args.out / f"{name}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(name, json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
