"""Train and check one GetiTune image classifier on synthetic images."""

import argparse
import os
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parent
os.environ.setdefault("PRETRAINED_WEIGHTS_CACHE_DIR", str(ROOT / ".cache" / "weights"))
os.environ.setdefault("MPLCONFIGDIR", str(ROOT / ".cache" / "matplotlib"))

import numpy as np
import onnxruntime as ort
import torch
from datumaro.experimental import Dataset, Sample
from datumaro.experimental.categories import LabelCategories
from datumaro.experimental.export_import import export_dataset
from datumaro.experimental.fields import Subset, image_path_field, label_field, subset_field
from getitune.engine import create_engine
from getitune.types.export import ExportFormat
from lightning.pytorch import Callback, seed_everything
from PIL import Image

LABELS = ("red", "blue")
SIZE = 224
MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)[:, None, None]
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)[:, None, None]


class ClassificationRow(Sample):
    image: str = image_path_field()
    label: int = label_field()
    subset: Subset = subset_field()


def make_dataset(run_dir):
    rng = np.random.default_rng(472)
    source = run_dir / "source"
    source.mkdir()
    dataset = Dataset(ClassificationRow, categories={"label": LabelCategories(labels=LABELS)})
    held_out = []
    for subset, count in [(Subset.TRAINING, 16), (Subset.VALIDATION, 4), (Subset.TESTING, 4)]:
        for label, name in enumerate(LABELS):
            for index in range(count):
                pixels = rng.integers(15, 75, (SIZE, SIZE, 3), dtype=np.uint8)
                pixels[:, :, label * 2] += 130
                offset = int(rng.integers(32, 104))
                pixels[offset:offset + 64, offset:offset + 64, 1] += 130
                path = source / f"{subset.name.lower()}-{name}-{index:02d}.png"
                Image.fromarray(pixels).save(path)
                dataset.append(ClassificationRow(image=str(path), label=label, subset=subset))
                if subset == Subset.TESTING:
                    held_out.append((path, label))
    export_dataset(dataset, run_dir / "dataset")
    return held_out


class Progress(Callback):
    def on_train_epoch_end(self, trainer, pl_module):
        print(f"train_epoch={trainer.current_epoch + 1} global_step={trainer.global_step}", flush=True)

    def on_validation_epoch_end(self, trainer, pl_module):
        if not trainer.sanity_checking:
            print(f"validation_epoch={trainer.current_epoch + 1} global_step={trainer.global_step}", flush=True)


class NormalizePrediction(Callback):
    def on_predict_batch_start(self, trainer, pl_module, batch, batch_idx, dataloader_idx=0):
        # The 0.4.0 recipe normalizes validation/test in a callback with no predict hook.
        mean = batch.images.new_tensor(MEAN)
        std = batch.images.new_tensor(STD)
        batch.images = (batch.images - mean) / std


def compare(onnx_path, model, batches, held_out, label_names):
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    session = ort.InferenceSession(str(onnx_path), sess_options=options, providers=["CPUExecutionProvider"])
    model_input = session.get_inputs()[0]
    print(f"ONNX input={model_input.name!r} {model_input.shape} {model_input.type} "
          f"output={session.get_outputs()[0].name!r} providers={session.get_providers()}")
    references = torch.cat([torch.stack(batch.scores) for batch in batches]).cpu().numpy()
    reference_inputs = torch.cat([batch.images for batch in batches]).cpu().numpy()
    max_logit_error = max_probability_error = correct = agreements = 0
    for (path, truth), reference, reference_input in zip(held_out, references, reference_inputs, strict=True):
        with Image.open(path) as image:
            rgb = np.asarray(image.convert("RGB"), dtype=np.float32).transpose(2, 0, 1)
        # The dataset already has the recipe's 224x224 dimensions.
        model_input_array = (rgb / np.float32(255) - MEAN) / STD
        np.testing.assert_allclose(model_input_array, reference_input, rtol=1e-5, atol=1e-6)
        (output,) = session.run(None, {model_input.name: model_input_array[None]})
        with torch.inference_mode():
            torch_logits = model.forward_for_tracing(torch.from_numpy(reference_input[None])).cpu().numpy()[0]
        exp_scores = np.exp(output[0] - output[0].max())
        probability = exp_scores / exp_scores.sum()
        logit_error = float(np.max(np.abs(output[0] - torch_logits)))
        probability_error = float(np.max(np.abs(probability - reference)))
        max_logit_error = max(max_logit_error, logit_error)
        max_probability_error = max(max_probability_error, probability_error)
        got, expected = int(probability.argmax()), int(reference.argmax())
        correct += got == truth
        agreements += got == expected
        print(f"{path.name} truth={LABELS[truth]} torch={label_names[expected]} "
              f"ort={label_names[got]} torch_prob={reference.tolist()} ort_prob={probability.tolist()}")
        np.testing.assert_allclose(output[0], torch_logits, rtol=1e-4, atol=1e-5)
        np.testing.assert_allclose(probability, reference, rtol=1e-4, atol=1e-5)
    print(f"agreement={agreements}/{len(held_out)} "
          f"accuracy={correct}/{len(held_out)} max_abs_logit_error={max_logit_error:.3g} "
          f"max_abs_probability_error={max_probability_error:.3g}")
    if agreements != len(held_out):
        raise RuntimeError("ONNX Runtime and GetiTune predicted different classes")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_name", help="New directory name under runs/")
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--pretrained", action="store_true")
    args = parser.parse_args()
    if args.run_name in {"", ".", ".."} or Path(args.run_name).name != args.run_name:
        parser.error("run_name must be a single directory name")
    if args.epochs < 1:
        parser.error("--epochs must be positive")

    run_dir = ROOT / "runs" / args.run_name
    run_dir.mkdir(parents=True)
    start = perf_counter()
    held_out = make_dataset(run_dir)
    torch.set_num_threads(4)
    seed_everything(472, workers=True)
    overrides = {
        f"data.{split}_subset.{key}": value
        for split in ("train", "val", "test")
        for key, value in {"batch_size": 8, "num_workers": 0}.items()
    }
    engine = create_engine(
        model="efficientnet_b0",
        task="MULTI_CLASS_CLS",
        data=run_dir / "dataset",
        work_dir=run_dir / "training",
        device="cpu",
        **{"model.init_args.pretrained": str(args.pretrained).lower(), **overrides},
    )
    label_names = list(engine.datamodule.label_info.label_names)
    if label_names != list(LABELS):
        raise RuntimeError(f"Unexpected label order: {label_names}")
    print(f"setup_s={perf_counter() - start:.2f} pretrained={args.pretrained} torch={torch.__version__}")
    callbacks = [*(engine.trainer_params.get("callbacks") or []), Progress()]
    start = perf_counter()
    metrics = engine.train(
        max_epochs=args.epochs, seed=472, precision="32-true",
        callbacks=callbacks,
    )
    checkpoint = Path(engine.checkpoint)
    print(f"train_s={perf_counter() - start:.2f} checkpoint={checkpoint} "
          f"bytes={checkpoint.stat().st_size} metrics={metrics}")
    start = perf_counter()
    predictions = engine.predict(checkpoint=checkpoint, callbacks=[NormalizePrediction()])
    print(f"predict_s={perf_counter() - start:.2f}")
    start = perf_counter()
    onnx_path = engine.export(checkpoint=checkpoint, export_format=ExportFormat.ONNX)
    print(f"export_s={perf_counter() - start:.2f} onnx={onnx_path} bytes={onnx_path.stat().st_size}")
    start = perf_counter()
    compare(onnx_path, engine.model, predictions, held_out, label_names)
    print(f"ort_compare_s={perf_counter() - start:.2f}")


if __name__ == "__main__":
    main()
