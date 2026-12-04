"""Train YOLOX-Tiny and compare GetiTune with decoded ONNX Runtime detections."""

import polars as pl
from datumaro.experimental import Dataset, Sample
from datumaro.experimental.categories import LabelCategories
from datumaro.experimental.export_import import export_dataset
from datumaro.experimental.fields import Subset, bbox_field, image_path_field, label_field, subset_field
from scipy.spatial import cKDTree

from dense_common import FOREGROUND, examples, infer, np, run, torch


class DetectionRow(Sample):
    image: str = image_path_field()
    bboxes: np.ndarray = bbox_field(pl.Float32())
    label: np.ndarray = label_field(pl.UInt16(), is_list=True)
    subset: Subset = subset_field()


def make_dataset(run_dir, size):
    dataset = Dataset(DetectionRow, categories={"label": LabelCategories(labels=FOREGROUND)})
    held_out = []
    for path, subset, boxes, labels, _ in examples(run_dir, size):
        dataset.append(DetectionRow(image=str(path), bboxes=np.array(boxes, dtype=np.float32),
                                    label=np.array(labels, dtype=np.uint16), subset=subset))
        if subset == Subset.TESTING:
            held_out.append((path, np.array(boxes, dtype=np.float32), np.array(labels)))
    export_dataset(dataset, run_dir / "dataset")
    return held_out


def iou(box, boxes):
    intersection = np.maximum(np.minimum(box[2:], boxes[:, 2:]) - np.maximum(box[:2], boxes[:, :2]), 0)
    intersection = intersection.prod(axis=1)
    return intersection / ((box[2:] - box[:2]).prod() + (boxes[:, 2:] - boxes[:, :2]).prod(axis=1) - intersection)


def postprocess(boxes, labels, head_floor, confidence, nms_iou):
    """Select scored XYXY detections with greedy per-class NMS."""
    candidates = np.flatnonzero(boxes[:, 4] >= head_floor)
    order = candidates[np.argsort(-boxes[candidates, 4], kind="stable")]
    keep = []
    while order.size:
        first, rest = order[0], order[1:]
        keep.append(first)
        order = rest[(labels[rest] != labels[first]) | (iou(boxes[first, :4], boxes[rest, :4]) <= nms_iou)]
    keep = np.array(keep, dtype=np.int64)
    if confidence:
        keep = keep[boxes[keep, 4] > confidence]
    return boxes[keep], labels[keep]


def compare(engine, session, predictions, held_out):
    head_config = engine.model.model.bbox_head.test_cfg
    head_floor = head_config["score_thr"]
    nms_iou = head_config["nms"]["iou_threshold"]
    confidence = engine.model.best_confidence_threshold
    print(f"score_floor={head_floor} nms_iou={nms_iou} prediction_threshold={confidence}")
    total = total_before_nms = truth_matches = total_truth = low_score_label_diffs = 0
    max_box_error = max_score_error = max_raw_box_error = max_raw_score_error = 0.0
    for batch, (path, truth_boxes, truth_labels) in zip(predictions, held_out, strict=True):
        boxes, labels = infer(session, path, batch.images[0])
        with torch.inference_mode():
            traced_boxes, traced_labels = engine.model.forward_for_tracing(batch.images)
        traced_boxes = traced_boxes.cpu().numpy()
        eligible = np.maximum(boxes[..., 4], traced_boxes[..., 4]) >= head_floor
        label_diffs = labels != traced_labels.cpu().numpy()
        assert not label_diffs[eligible].any(), "Pre-NMS class IDs differed above the head score floor"
        low_score_label_diffs += int(label_diffs.sum())
        # The exponent in box decoding can amplify FP32 differences on low-score grid cells.
        np.testing.assert_allclose(boxes[..., :4], traced_boxes[..., :4], atol=0.05, rtol=1e-5)
        np.testing.assert_allclose(boxes[..., 4], traced_boxes[..., 4], atol=2e-5, rtol=1e-4)
        max_raw_box_error = max(max_raw_box_error, float(np.max(np.abs(boxes[..., :4] - traced_boxes[..., :4]))))
        max_raw_score_error = max(max_raw_score_error, float(np.max(np.abs(boxes[..., 4] - traced_boxes[..., 4]))))
        got, got_labels = postprocess(boxes[0], labels[0], head_floor, confidence, nms_iou)
        reference = batch.bboxes[0].cpu().numpy()
        scores = batch.scores[0].cpu().numpy()
        reference_labels = batch.labels[0].cpu().numpy()
        np.testing.assert_array_equal(np.bincount(got_labels, minlength=2),
                                      np.bincount(reference_labels, minlength=2))
        # Scores close to a tie can change the order without changing the boxes.
        for label in np.unique(got_labels):
            actual = got[got_labels == label]
            expected = reference[reference_labels == label]
            expected_scores = scores[reference_labels == label]
            _, order = cKDTree(expected).query(actual[:, :4])
            assert np.unique(order).size == len(actual), "Expected one-to-one box correspondence"
            np.testing.assert_allclose(actual[:, :4], expected[order], atol=0.002, rtol=1e-5)
            np.testing.assert_allclose(actual[:, 4], expected_scores[order], atol=2e-5, rtol=1e-4)
            max_box_error = max(max_box_error, float(np.max(np.abs(actual[:, :4] - expected[order]))))
            max_score_error = max(max_score_error, float(np.max(np.abs(actual[:, 4] - expected_scores[order]))))
        total += len(got)
        total_before_nms += np.count_nonzero((boxes[0, :, 4] >= head_floor) & (boxes[0, :, 4] > confidence))
        total_truth += len(truth_boxes)
        for truth_box, label in zip(truth_boxes, truth_labels, strict=True):
            truth_matches += bool(np.any(iou(truth_box, got[got_labels == label, :4]) >= 0.5))
        print(f"{path.name} torch={len(reference)} ort={len(got)} raw_max_score={boxes[0, :, 4].max():.6f} "
              f"top_box={got[0].tolist() if len(got) else None}")
    print(f"matched_boxes={total} above_threshold_before_nms={total_before_nms} "
          f"truth_recall_at_iou_0.5={truth_matches}/{total_truth} "
          f"max_box_error_px={max_box_error:.3g} max_score_error={max_score_error:.3g} "
          f"max_raw_box_error_px={max_raw_box_error:.3g} max_raw_score_error={max_raw_score_error:.3g} "
          f"below_floor_label_diffs={low_score_label_diffs}")
    if total == 0:
        print("Only pre-NMS numerical parity was exercised: framework and ORT predictions were both empty.")


if __name__ == "__main__":
    run(__doc__, "yolox_tiny", "DETECTION", 416, FOREGROUND, make_dataset, compare)
