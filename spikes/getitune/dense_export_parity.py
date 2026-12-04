"""Compare GetiTune's own prediction with the exported ONNX prediction on the same photos.

Usage: $MODU_GETITUNE_PYTHON -I spikes/getitune/dense_export_parity.py <job dir> [<job dir> ...]
Run from the repository root. Prints aggregate counts only; photo names stay on the server.
"""
import json
import sys
import tempfile
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path.cwd()))
from datumaro.experimental import Dataset, Sample  # noqa: E402
from datumaro.experimental.categories import LabelCategories  # noqa: E402
from datumaro.experimental.export_import import export_dataset  # noqa: E402
from datumaro.experimental.fields import Subset, bbox_field, image_path_field, label_field, subset_field  # noqa: E402
import polars as pl  # noqa: E402
from getitune.engine import create_engine  # noqa: E402
from PIL import Image  # noqa: E402
from safetensors.torch import load_file  # noqa: E402

from backend.engine.getitune_portable import detect_window, iou  # noqa: E402


class DetectionRow(Sample):
    image: str = image_path_field()
    bboxes: np.ndarray = bbox_field(pl.Float32())
    label: np.ndarray = label_field(pl.UInt16(), is_list=True)
    subset: Subset = subset_field()


def match(predicted, truth, classes):
    """Same rule as the product evaluator: same class, one-to-one, IoU >= 0.5."""
    remaining = list(truth)
    found = false = 0
    for cls, xyxy in predicted:
        candidates = [t for t in remaining if classes[int(t[4])] == cls]
        if candidates:
            overlap = iou(np.asarray(xyxy), np.asarray(candidates)[:, :4])
            if overlap.max() >= 0.5:
                remaining.remove(candidates[int(overlap.argmax())])
                found += 1
                continue
        false += 1
    return found, len(remaining), false


def main(job):
    job = Path(job)
    meta = json.loads((job / "model_meta.json").read_text(encoding="utf-8"))
    recipe = json.loads((job / "getitune-input.json").read_text(encoding="utf-8"))
    classes = meta["classes"]
    rows = [r for r in recipe["rows"] if r[2] == "val"]
    size = meta["input_size"][0]
    with tempfile.TemporaryDirectory() as work:
        work = Path(work)
        dataset = Dataset(DetectionRow, categories={"label": LabelCategories(labels=tuple(classes))})
        for image, truth, *_ in rows:
            boxes = np.array(truth, dtype=np.float32).reshape(-1, 5)
            for subset in (Subset.TRAINING, Subset.VALIDATION, Subset.TESTING):
                dataset.append(DetectionRow(image=image, bboxes=boxes[:, :4], label=boxes[:, 4].astype(np.uint16), subset=subset))
        export_dataset(dataset, work / "dataset")
        settings = {f"data.{s}_subset.{k}": v for s in ("train", "val", "test") for k, v in {"batch_size": 1, "num_workers": 0}.items()}
        engine = create_engine(model=meta["recipe"], task="DETECTION", data=work / "dataset", work_dir=work / "engine", device="cpu",
                               **{"model.init_args.pretrained": "false", "data.input_size": [size, size], **settings})
        if list(engine.datamodule.label_info.label_names) != classes:
            raise SystemExit("class order differs")
        engine.model.load_state_dict(load_file(str(job / "training.safetensors")), strict=True)
        engine.model.eval()
        # The framework's own validation path: its val loader, its GPU normalisation, its post-processing
        # (score floor, NMS, rescale to the original photo). engine.predict skips the GPU normalisation,
        # which GetiTune applies in a callback on train, validation and test batches only.
        datamodule = engine.datamodule
        gpu = engine._build_gpu_augmentation_callback()
        gpu.setup(None, engine.model, "validate")
        framework = []
        with torch.no_grad():
            for batch in datamodule.val_dataloader():
                gpu.on_validation_batch_start(None, engine.model, batch, 0)
                if "--debug" in sys.argv:
                    print("DEBUG val tensor", float(batch.images.min()), float(batch.images.max()), flush=True)
                out = engine.model.forward(batch)
                for boxes, scores, labels in zip(out.bboxes, out.scores, out.labels):
                    framework.append([(classes[int(l)], b.tolist(), float(s)) for b, s, l in zip(boxes, scores, labels)])
        batches = [batch]
        import onnxruntime as ort
        session = ort.InferenceSession(str(job / "detector.onnx"), providers=["CPUExecutionProvider"])
        totals = dict(photos=len(rows), framework=[0, 0, 0], onnx=[0, 0, 0], frameworkBoxes=0, onnxBoxes=0,
                      pairedBoxes=0, pairedIouMin=None, pairedScoreMaxAbs=0.0, rawMaxAbs=None)
        threshold = meta["confidence"]
        for (image, truth, *_), ours in zip(rows, framework):
            truth = [t for t in truth]
            with Image.open(image) as im:
                onnx, _ = detect_window(session, meta, im, 0)
                # Raw parity: same preprocessed tensor through torch (export forward) and ONNX.
                width, height = im.size
                scale = min(size / width, size / height)
                w, h = max(1, round(width * scale)), max(1, round(height * scale))
                pixels = np.full((size, size, 3), meta["pad"], dtype=np.float32)
                pixels[:h, :w] = im.convert("RGB").resize((w, h), Image.Resampling.BILINEAR)
            pixels = ((pixels / 255 - np.float32(meta["mean"])) / np.float32(meta["std"])).transpose(2, 0, 1)[None]
            onnx_raw = session.run(["boxes"], {session.get_inputs()[0].name: pixels})[0][0]
            if "--debug" in sys.argv:
                print("DEBUG framework", [(c, [round(v) for v in b], round(s, 3)) for c, b, s in ours][:10], flush=True)
                print("DEBUG truth", [[round(v) for v in t[:4]] + [classes[int(t[4])]] for t in truth][:10], flush=True)
                print("DEBUG onnx", [(b["cls"], round(b["x"]), round(b["y"]), round(b["x"] + b["w"]), round(b["y"] + b["h"]), round(b["confidence"], 3)) for b in onnx][:10], flush=True)
                im_t = batches[0].images
                print("DEBUG predict tensor", float(im_t.min()), float(im_t.max()), float(im_t.mean()), "ours", float(pixels.min()), float(pixels.max()), float(pixels.mean()), flush=True)
                print("DEBUG image", width, height, "imgs_info", batches[0].imgs_info, flush=True)
                with torch.no_grad():
                    traced = engine.model.forward_for_tracing(torch.from_numpy(pixels))
                print("DEBUG traced", type(traced).__name__, [getattr(t, 'shape', None) for t in (traced if isinstance(traced, (tuple, list)) else [traced])], flush=True)
                t_boxes = (traced[0] if isinstance(traced, (tuple, list)) else traced)[0].numpy()
                n = min(len(t_boxes), len(onnx_raw))
                print("DEBUG raw max abs diff", float(np.abs(t_boxes[:n] - onnx_raw[:n]).max()), "top torch score", float(t_boxes[:, 4].max()), flush=True)
            ours_kept = [(c, b, s) for c, b, s in ours if s > threshold]
            onnx_kept = [(b["cls"], [b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"]], b["confidence"]) for b in onnx if b["confidence"] > threshold]
            for key, kept in (("framework", ours_kept), ("onnx", onnx_kept)):
                f, m, x = match([(c, b) for c, b, _ in kept], truth, classes)
                totals[key] = [a + b for a, b in zip(totals[key], (f, m, x))]
            totals["frameworkBoxes"] += len(ours_kept)
            totals["onnxBoxes"] += len(onnx_kept)
            # Pair each framework box with the best same-class ONNX box.
            for c, b, s in ours_kept:
                same = [(ob, os_) for oc, ob, os_ in onnx_kept if oc == c]
                if not same:
                    continue
                overlaps = iou(np.asarray(b), np.asarray([ob for ob, _ in same]))
                k = int(overlaps.argmax())
                totals["pairedBoxes"] += 1
                totals["pairedIouMin"] = min(totals["pairedIouMin"] or 1.0, float(overlaps[k]))
                totals["pairedScoreMaxAbs"] = max(totals["pairedScoreMaxAbs"], abs(s - same[k][1]))
            totals["onnxRawTopScore"] = float(onnx_raw[:, 4].max())
        print(json.dumps(dict(job=job.name, pretrained=meta.get("pretrained"), learningRate=meta["trainingOptions"]["learningRate"],
                              threshold=threshold, **totals)), flush=True)


if __name__ == "__main__":
    torch.set_num_threads(8)
    for path in [a for a in sys.argv[1:] if not a.startswith("--")]:
        main(path)
