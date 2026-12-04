"""Train SegNeXt-Tiny on synthetic masks and compare GetiTune with ONNX Runtime."""

from datumaro.experimental import Dataset, Sample
from datumaro.experimental.categories import MaskCategories
from datumaro.experimental.export_import import export_dataset
from datumaro.experimental.fields import Subset, image_path_field, mask_field, subset_field

from dense_common import FOREGROUND, examples, infer, np, run, torch

LABELS = ("background", *FOREGROUND)


class SegmentationRow(Sample):
    image: str = image_path_field()
    masks: np.ndarray = mask_field(channels_first=True, has_channels_dim=True)
    subset: Subset = subset_field()


def make_dataset(run_dir, size):
    categories = MaskCategories.generate(size=len(LABELS), labels=list(LABELS))
    dataset = Dataset(SegmentationRow, categories={"masks": categories})
    held_out = []
    for path, subset, _, _, mask in examples(run_dir, size):
        dataset.append(SegmentationRow(image=str(path), masks=mask[None], subset=subset))
        if subset == Subset.TESTING:
            held_out.append((path, mask))
    export_dataset(dataset, run_dir / "dataset")
    return held_out


def compare(engine, session, predictions, held_out):
    matched = total = 0
    max_error = 0.0
    intersection = np.zeros(len(LABELS), dtype=int)
    union = np.zeros(len(LABELS), dtype=int)
    for batch, (path, truth) in zip(predictions, held_out, strict=True):
        (probabilities,) = infer(session, path, batch.images[0])
        with torch.inference_mode():
            reference_probabilities = engine.model.forward_for_tracing(batch.images).cpu().numpy()
        np.testing.assert_allclose(probabilities, reference_probabilities, atol=2e-5, rtol=1e-4)
        max_error = max(max_error, float(np.max(np.abs(probabilities - reference_probabilities))))
        mask = probabilities[0].argmax(axis=0)
        reference = batch.masks[0].cpu().numpy().squeeze(0)
        same = int(np.count_nonzero(mask == reference))
        total += mask.size
        matched += same
        for label in range(len(LABELS)):
            intersection[label] += np.count_nonzero((mask == label) & (truth == label))
            union[label] += np.count_nonzero((mask == label) | (truth == label))
        print(f"{path.name} pixel_agreement={same}/{mask.size} "
              f"predicted_pixels={np.bincount(mask.ravel(), minlength=len(LABELS)).tolist()}")
    print(f"pixel_agreement={matched}/{total} max_probability_error={max_error:.3g} "
          f"truth_IoU={dict(zip(LABELS, (intersection / union).round(4).tolist(), strict=True))}")
    if matched / total < 0.9999:
        raise RuntimeError("GetiTune and ORT masks have less than 99.99% pixel agreement")


if __name__ == "__main__":
    run(__doc__, "segnext_t", "SEMANTIC_SEGMENTATION", 512, LABELS, make_dataset, compare)
