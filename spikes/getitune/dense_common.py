"""Shared synthetic data and execution helpers for the two spatial-task spikes."""

import argparse
from pathlib import Path
from shutil import copyfile
from time import perf_counter

from smoke import (
    MEAN, ROOT, STD, NormalizePrediction, Progress, create_engine, np, ort,
    seed_everything, torch,
)
import onnx
from getitune.types.export import ExportFormat
from PIL import Image

FOREGROUND = ("pit", "scratch")


def examples(run_dir, size):
    from datumaro.experimental.fields import Subset

    source = run_dir / "source"
    source.mkdir()
    rng = np.random.default_rng(472)
    for subset, count in [(Subset.TRAINING, 32), (Subset.VALIDATION, 8), (Subset.TESTING, 8)]:
        for index in range(count):
            pixels = rng.integers(45, 85, (size, size, 3), dtype=np.uint8)
            mask = np.zeros((size, size), dtype=np.uint8)
            boxes, labels = [], []
            for label in ([index % 2] if index % 4 < 2 else [0, 1]):
                left = int(rng.integers(size // 16, size // 4)) + label * (size // 2)
                top = int(rng.integers(size // 8, 2 * size // 3))
                width, height = [(size // 5, size // 5), (size // 4, size // 10)][label]
                pixels[top:top + height, left:left + width] = [(220, 65, 50), (60, 200, 240)][label]
                mask[top:top + height, left:left + width] = label + 1
                boxes.append((left, top, left + width, top + height))
                labels.append(label)
            path = source / f"{subset.name.lower()}-{index:02d}.png"
            Image.fromarray(pixels).save(path)
            yield path, subset, boxes, labels, mask


def infer(session, path, reference_input):
    with Image.open(path) as image:
        rgb = np.asarray(image.convert("RGB"), dtype=np.float32).transpose(2, 0, 1)
    model_input = (rgb / np.float32(255) - MEAN) / STD
    np.testing.assert_allclose(model_input, reference_input.cpu().numpy(), rtol=1e-5, atol=1e-6)
    return session.run(None, {session.get_inputs()[0].name: model_input[None]})


def run(description, model, task, size, label_names, make_dataset, compare):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("run_name", help="New directory under runs/")
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--pretrained", action="store_true")
    args = parser.parse_args()
    if args.run_name in {"", ".", ".."} or ROOT.joinpath(args.run_name).name != args.run_name:
        parser.error("run_name must be a single directory name")
    if args.epochs < 1:
        parser.error("--epochs must be positive")
    run_dir = ROOT / "runs" / args.run_name
    run_dir.mkdir(parents=True)
    total_start = start = perf_counter()
    held_out = make_dataset(run_dir, size)
    torch.set_num_threads(4)
    seed_everything(472, workers=True)
    overrides = {
        f"data.{split}_subset.{key}": value
        for split in ("train", "val", "test")
        for key, value in {"batch_size": 1 if split == "test" else 4, "num_workers": 0}.items()
    }
    engine = create_engine(
        model=model, task=task, data=run_dir / "dataset", work_dir=run_dir / "training",
        device="cpu",
        **{"model.init_args.pretrained": str(args.pretrained).lower(), **overrides},
    )
    assert tuple(engine.datamodule.input_size) == (size, size), engine.datamodule.input_size
    assert tuple(engine.datamodule.label_info.label_names) == label_names, engine.datamodule.label_info
    print(f"setup_s={perf_counter() - start:.2f} pretrained={args.pretrained} input={size} torch={torch.__version__}")
    callbacks = [*(engine.trainer_params.get("callbacks") or []), Progress()]
    start = perf_counter()
    metrics = engine.train(max_epochs=args.epochs, seed=472, precision="32-true", callbacks=callbacks)
    checkpoint = Path(engine.checkpoint)
    print(f"train_s={perf_counter() - start:.2f} checkpoint={checkpoint.name} "
          f"bytes={checkpoint.stat().st_size} metrics={metrics}")
    start = perf_counter()
    predictions = engine.predict(checkpoint=checkpoint, callbacks=[NormalizePrediction()])
    print(f"predict_s={perf_counter() - start:.2f}")
    start = perf_counter()
    export_path = engine.export(checkpoint=checkpoint, export_format=ExportFormat.ONNX)
    portable_dir = run_dir / "portable"
    portable_dir.mkdir()
    onnx_path = copyfile(export_path, portable_dir / export_path.name)
    graph = onnx.load(onnx_path, load_external_data=False)
    onnx.checker.check_model(str(onnx_path))
    print(f"export_s={perf_counter() - start:.2f} onnx_bytes={onnx_path.stat().st_size} "
          f"opsets={[(op.domain, op.version) for op in graph.opset_import]} "
          f"graph_nms={any(node.op_type == 'NonMaxSuppression' for node in graph.graph.node)}")
    start = perf_counter()
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    session = ort.InferenceSession(str(onnx_path), sess_options=options, providers=["CPUExecutionProvider"])
    for kind, tensors in [("input", session.get_inputs()), ("output", session.get_outputs())]:
        print(f"ONNX {kind}={[(tensor.name, tensor.shape, tensor.type) for tensor in tensors]}")
    compare(engine, session, predictions, held_out)
    print(f"ort_compare_s={perf_counter() - start:.2f} total_s={perf_counter() - total_start:.2f}")
