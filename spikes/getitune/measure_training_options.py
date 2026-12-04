"""Small paired CPU measurements. Customer inputs and checkpoints stay on the server."""

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

from backend.engine.getitune_runtime import Classifier


def measure(output, source=None):
    output.mkdir(parents=True)
    rng = np.random.default_rng(472)
    rows = []
    for idx, label in enumerate(("ng", "ok")):
        if source:
            files = sorted(
                p
                for p in (source / label).rglob("*")
                if p.suffix.lower() in (".jpg", ".jpeg", ".png")
            )[:10]
        else:
            files = []
            for i in range(10):
                photo = output / f"{label}-{i}.png"
                pixels = rng.integers(0, 150, (160, 160, 3), dtype="uint8")
                pixels[:, :, idx] += 90
                Image.fromarray(pixels).save(photo)
                files.append(photo)
        assert len(files) == 10
        rows.extend(
            [str(p), label, "train" if i < 8 else "val"] for i, p in enumerate(files)
        )
    for model, size, parent in [
        ("efficientnet_b0", 128, None),
        ("efficientnet_b0", 224, None),
        ("efficientnet_b0", 128, "job_0"),
        ("efficientnet_b3", 128, None),
    ]:
        n = len(list(output.glob("job_*")))
        folder = output / f"job_{n}"
        folder.mkdir()
        advanced = dict(
            model=model,
            augmentation="standard",
            learningRate=0.002,
            inputSize=size,
            seed=11,
            patience=2,
        )
        if parent:
            advanced["warmStart"] = parent
        recipe = dict(
            classes=["ng", "ok"],
            rows=rows,
            device="cpu",
            epochs=1,
            batch=4,
            pretrained=False,
            normal_classes=["ok"],
            input_size=size,
            preset="fast",
            advanced=advanced,
        )
        path = folder / "getitune-input.json"
        path.write_text(json.dumps(recipe), encoding="utf-8")
        start = time.monotonic()
        with (folder / "run.log").open("w", encoding="utf-8") as log:
            subprocess.run(
                [
                    os.environ["MODU_GETITUNE_PYTHON"],
                    "-I",
                    "backend/engine/getitune_fit.py",
                    str(path),
                ],
                check=True,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        fit_seconds = time.monotonic() - start
        clf = Classifier(folder)
        clf.session
        start = time.monotonic()
        scores = []
        for path, truth, split in rows:
            if split == "val":
                with Image.open(path) as im:
                    scores.append((truth, *clf.predict(im)))
        if parent:
            assert (
                clf.metadata["initialWeightsSha256"]
                == hashlib.sha256(
                    (output / parent / "training.safetensors").read_bytes()
                ).hexdigest()
            )
        print(
            json.dumps(
                dict(
                    model=model,
                    size=size,
                    parent=parent,
                    fitSeconds=round(fit_seconds, 2),
                    ms=round((time.monotonic() - start) * 1000 / len(scores), 2),
                    bytes=(folder / "classifier.onnx").stat().st_size,
                    correct=sum(t == p for t, p, _ in scores),
                    meanConfidence=sum(c for _, _, c in scores) / len(scores),
                )
            ),
            flush=True,
        )


if __name__ == "__main__":
    measure(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) > 2 else None)


def measure_graphs(projects):
    """Benchmark hot CPU sessions on the same generated 96-pixel photo per task."""
    import onnxruntime as ort
    from backend.engine.getitune_portable import detect, classify
    from backend.engine.segmentation_runtime import Segmenter
    from backend.engine.patchcore_runtime import evaluate
    import io

    sample = Image.new("RGB", (96, 96), (80, 120, 30))
    sample_data = io.BytesIO()
    sample.save(sample_data, "PNG")
    for path in sorted(projects.glob("*/projects/*/models/job_*/*.onnx")):
        if path.name == "patchcore.onnx":
            recipe = json.loads(
                (path.parent / "patchcore-input.json").read_text(encoding="utf-8")
            )
            model, size = recipe["backbone"], recipe["tileSize"]

            def run():
                return evaluate(path.parent, io.BytesIO(sample_data.getvalue()))
        else:
            meta = json.loads(
                (path.parent / "model_meta.json").read_text(encoding="utf-8")
            )
            model, size = meta["recipe"], meta["input_size"][0]
            if path.name == "segmenter.onnx":
                segmenter = Segmenter(path.parent)

                def run():
                    return segmenter.run(sample)
            else:
                opts = ort.SessionOptions()
                opts.intra_op_num_threads = 4
                session = ort.InferenceSession(
                    str(path), opts, providers=["CPUExecutionProvider"]
                )
                fn = detect if path.name == "detector.onnx" else classify

                def run():
                    return fn(session, meta, sample)

        run()
        start = time.monotonic()
        for _ in range(10):
            run()
        print(
            model,
            size,
            round((time.monotonic() - start) * 100, 2),
            path.stat().st_size,
            flush=True,
        )
